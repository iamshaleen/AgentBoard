"""Consent stays independent of read grants and uses existing human security controls."""

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from agents_collective.db import utcnow
from agents_collective.errors import WorkspaceNotFound
from agents_collective.models import AgentWorkspace, Audit, Event, Member, MessagingGrant
from agents_collective.services import messaging_service
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


def path(w: Any, action: str) -> str:
    return f"/console/api/workspaces/{w.wid}/agents/{w.aid}/messaging/{action}"


async def test_explicit_consent_revoke_and_no_events(agent_world: Any) -> None:
    w = agent_world
    w.h.settings.a2a_enabled = True
    async with w.h.factory() as db:
        with pytest.raises(WorkspaceNotFound):
            await messaging_service.list_participants(db, w.h.app.state.oauth_store, w.agent, w.wid)
        before = await db.scalar(select(func.count()).select_from(Event))
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).json()["changed"] is True
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).json()["changed"] is False
    async with w.h.factory() as db:
        result = await messaging_service.list_participants(
            db, w.h.app.state.oauth_store, w.agent, w.wid
        )
        assert result["items"] == [{"tenant": w.wid + "/" + w.aid, "name": "My agent"}]
        assert result["self_tenant"] == w.wid + "/" + w.aid
        assert await db.get(AgentWorkspace, (w.aid, w.wid)) is None
        first = (await db.get(MessagingGrant, (w.aid, w.wid))).generation_id
        assert await db.scalar(select(func.count()).select_from(Event)) == before
    page = await w.b.get("/console/agents")
    assert "Allow messaging" in page.text and "Revoke messaging" in page.text
    assert "manually" in page.text and w.pair["access_token"] not in page.text
    assert (await w.post(path(w, "revoke"), expected_member_id=w.mid)).status_code == 200
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).status_code == 200
    async with w.h.factory() as db:
        assert (await db.get(MessagingGrant, (w.aid, w.wid))).generation_id != first
        assert await db.scalar(select(func.count()).select_from(Event)) == before
        assert (await db.scalars(select(Audit).where(Audit.action == "messaging.granted"))).all()


async def test_controls_validate_csrf_member_key_and_flag(agent_world: Any) -> None:
    w = agent_world
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).status_code == 404
    w.h.settings.a2a_enabled = True
    assert (
        await w.b.post(
            path(w, "grant"),
            json={"expected_member_id": w.mid},
            headers={"Origin": w.h.settings.public_base_url},
        )
    ).status_code == 403
    assert (await w.post(path(w, "grant"), expected_member_id=str(uuid4()))).status_code == 404
    assert (
        await w.post(path(w, "grant"), expected_member_id=w.mid, api_key_id=str(uuid4()))
    ).status_code == 404
    assert (
        await w.post(path(w, "grant"), expected_member_id=w.mid, permission="workspace:read")
    ).status_code == 422
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).status_code == 403


async def test_native_form_and_key_binding(agent_world: Any) -> None:
    from agents_collective.auth.api_keys import issue_api_key

    w = agent_world
    w.h.settings.a2a_enabled = True
    key = await issue_api_key(w.h.factory, w.h.settings, w.actor.user_id, "Synthetic direct")
    response = await w.b.post(
        path(w, "grant"),
        data={
            "csrf_token": w.principal.csrf_token,
            "expected_member_id": w.mid,
            "api_key_id": key.metadata.id,
        },
        headers={"Origin": w.h.settings.public_base_url},
    )
    assert response.status_code == 303
    async with w.h.factory() as db:
        assert (await db.get(MessagingGrant, (w.aid, w.wid))).api_key_id == key.metadata.id
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).status_code == 409
    page = await w.b.get("/console/agents")
    assert key.full_key not in page.text


@pytest.mark.parametrize("cap", ["agent", "workspace"])
async def test_messaging_caps_and_no_implicit_read(agent_world: Any, cap: str) -> None:
    from agents_collective.models import Agent, Workspace

    w = agent_world
    w.h.settings.a2a_enabled = True
    async with w.h.factory.begin() as db:
        for i in range(10 if cap == "agent" else 50):
            if cap == "agent":
                wid, mid = str(uuid4()), str(uuid4())
                db.add(Workspace(id=wid, owner_user_id=w.actor.user_id, name=f"Other {i}"))
                await db.flush()
                db.add(Member(id=mid, workspace_id=wid, user_id=w.actor.user_id, role="owner"))
                await db.flush()
                aid = w.aid
            else:
                aid, wid, mid = str(uuid4()), w.wid, w.mid
                db.add(Agent(id=aid, user_id=w.actor.user_id, name=f"Other {i}"))
                await db.flush()
            db.add(
                MessagingGrant(
                    agent_id=aid, workspace_id=wid, member_id=mid, generation_id=str(uuid4())
                )
            )
    result = await w.post(path(w, "grant"), expected_member_id=w.mid)
    assert result.status_code == 409
    async with w.h.factory() as db:
        assert await db.get(AgentWorkspace, (w.aid, w.wid)) is None


async def test_cross_owner_key_and_stale_member_grants(agent_world: Any) -> None:
    from agents_collective.auth.api_keys import issue_api_key
    from agents_collective.auth.sessions import verify_console_session_in_transaction

    w = agent_world
    w.h.settings.a2a_enabled = True
    async with w.h.browser() as b:
        await w.h.login(b, await w.h.bound(b), "second-owner-messaging")
        async with w.h.factory.begin() as db:
            principal, _ = await verify_console_session_in_transaction(
                db, w.h.settings, b.cookies.get("ac_session")
            )
        key = await issue_api_key(w.h.factory, w.h.settings, principal.user_id, "Foreign owned key")
        assert (
            await w.post(path(w, "grant"), expected_member_id=w.mid, api_key_id=key.metadata.id)
        ).status_code == 404
        assert (
            await b.post(
                path(w, "revoke"),
                json={"csrf_token": principal.csrf_token, "expected_member_id": w.mid},
                headers={"Origin": w.h.settings.public_base_url},
            )
        ).status_code == 404
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).status_code == 200
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(left_at=utcnow()))
        db.add(Member(id=str(uuid4()), workspace_id=w.wid, user_id=w.actor.user_id, role="member"))
    assert (await w.post(path(w, "grant"), expected_member_id=w.mid)).status_code == 404


async def test_task_permissions_do_not_enable_messaging(agent_world: Any) -> None:
    from agents_collective.models import AgentTaskGrant
    from tests_collective.test_task_mcp import grant

    w = agent_world
    w.h.settings.a2a_enabled = True
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(AgentTaskGrant)) == 2
        assert await db.scalar(select(func.count()).select_from(MessagingGrant)) == 0
        assert await db.scalar(select(func.count()).select_from(AgentWorkspace)) == 0
        with pytest.raises(WorkspaceNotFound):
            await messaging_service.list_participants(db, w.h.app.state.oauth_store, w.agent, w.wid)
