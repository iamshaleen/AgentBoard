"Task consent generation, permanent invalidation and independent " "permissions."

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from agents_collective.db import utcnow
from agents_collective.models import AgentTaskGrant, Member, User, Workspace
from agents_collective.services import member_service, workspace_service
from agents_collective.services.authz import HumanActor
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_task_mcp import call, grant


async def delegated_workspace(w: Any) -> HumanActor:
    owner = HumanActor(str(uuid4()))
    async with w.h.factory.begin() as db:
        db.add(User(id=owner.user_id, display_name="Synthetic owner"))
    async with w.h.factory() as db:
        data = await workspace_service.create(db, owner, w.h.settings, "Delegated synthetic")
    w.wid, w.mid = data["id"], str(uuid4())
    async with w.h.factory.begin() as db:
        db.add(Member(id=w.mid, workspace_id=w.wid, user_id=w.actor.user_id, role="member"))
    return owner


async def rows(w: Any) -> list[Any]:
    async with w.h.factory() as db:
        return list(
            (await db.scalars(select(AgentTaskGrant).where(AgentTaskGrant.agent_id == w.aid))).all()
        )


@pytest.mark.parametrize("invalidation", ["downgrade", "leave", "revoke", "disable", "family"])
async def test_irreversible_task_grant_invalidation(agent_world: Any, invalidation: str) -> None:
    w = agent_world
    owner = await delegated_workspace(w)
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    if invalidation == "downgrade":
        async with w.h.factory() as db:
            await member_service.set_role(db, owner, w.wid, w.mid, "viewer")
        assert [r.permission for r in await rows(w)] == ["task:read"]
        async with w.h.factory() as db:
            await member_service.set_role(db, owner, w.wid, w.mid, "member")
        assert [r.permission for r in await rows(w)] == ["task:read"]
    elif invalidation in {"leave", "revoke"}:
        async with w.h.factory() as db:
            if invalidation == "leave":
                await member_service.leave(db, w.actor, w.wid, w.mid)
            else:
                await member_service.revoke(db, owner, w.wid, w.mid)
        assert not await rows(w)
    elif invalidation == "disable":
        assert (await w.post(f"/console/api/agents/{w.aid}/disable")).status_code == 200
        assert not await rows(w)
    else:
        await w.h.app.state.oauth_store.revoke(w.pair["access_token"], w.h.client.client_id)
        assert not await rows(w)
    denied = await call(w, "task_create", title="Denied", idempotency_key="denied")
    assert denied.status_code == 401 or denied.json()["result"]["isError"]


async def test_stale_revoke_cannot_delete_new_generation(agent_world: Any) -> None:
    w = agent_world
    await delegated_workspace(w)
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    old = w.mid
    # Simulate historical stale rows to exercise removal after membership loss directly.
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == old).values(left_at=utcnow()))
    route = f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke"
    assert (await w.post(route, expected_member_id=old, permissions=["task:read"])).json()[
        "changed"
    ]
    assert [r.permission for r in await rows(w)] == ["task:write"]
    w.mid = str(uuid4())
    async with w.h.factory.begin() as db:
        db.add(Member(id=w.mid, workspace_id=w.wid, user_id=w.actor.user_id, role="member"))
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    before = [(r.permission, r.member_id) for r in await rows(w)]
    stale = await w.post(route, expected_member_id=old, permissions=["task:read", "task:write"])
    assert stale.status_code == 200 and stale.json()["changed"] is False
    assert [(r.permission, r.member_id) for r in await rows(w)] == before
    assert (await w.post(route, permissions=["task:read"])).status_code == 422


async def test_viewer_read_only_and_archived_grant_refusal(agent_world: Any) -> None:
    w = agent_world
    await delegated_workspace(w)
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
    assert (await grant(w, ["task:write"])).status_code == 403
    assert (await grant(w, ["task:read"])).status_code == 200
    assert not (await call(w, "task_list")).json()["result"].get("isError")
    assert (await call(w, "task_create", title="Denied", idempotency_key="x")).json()["result"][
        "isError"
    ]
    async with w.h.factory.begin() as db:
        await db.execute(update(Workspace).where(Workspace.id == w.wid).values(state="archived"))
    assert (await grant(w, ["task:read"])).status_code == 404
    assert not (await call(w, "task_list")).json()["result"].get("isError")


async def test_viewer_console_hides_task_write_but_keeps_grant_revoke(agent_world: Any) -> None:
    w = agent_world
    owner = await delegated_workspace(w)
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    async with w.h.factory() as db:
        await member_service.set_role(db, owner, w.wid, w.mid, "viewer")
    page = await w.b.get("/console/agents")
    assert page.status_code == 200
    grant_form = page.text.split(
        f"action='/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/grant'", 1
    )[1].split("</form>", 1)[0]
    assert "name='task_read'" in grant_form
    assert "name='task_write'" not in grant_form
    assert "Granted task:read" in page.text
    assert "Revoke task:read" in page.text


async def test_task_workspace_cap_and_unconditional_removal(agent_world: Any) -> None:
    w = agent_world
    first = None
    for _ in range(10):
        await delegated_workspace(w)
        assert (await grant(w, ["task:read", "task:write"])).status_code == 200
        first = first or (w.wid, w.mid)
    await delegated_workspace(w)
    refused = await grant(w, ["task:read"])
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "quota_exceeded"
    assert first
    revoked = await w.post(
        f"/console/api/workspaces/{first[0]}/agents/{w.aid}/tasks/revoke",
        expected_member_id=first[1],
        permissions=["task:read", "task:write"],
    )
    assert revoked.status_code == 200 and revoked.json()["changed"]
    assert (await grant(w, ["task:read"])).status_code == 200


async def test_saturated_task_budget_does_not_block_grant_revoke(agent_world: Any) -> None:
    from sqlalchemy import func, insert

    from agents_collective.models import Task, TaskMutation
    from tests_collective.test_tasks import counts, create, path

    w = agent_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    task = await create(w)
    async with w.h.factory() as db:
        receipt = await db.scalar(select(TaskMutation))
        template = {
            column.name: getattr(receipt, column.name) for column in TaskMutation.__table__.columns
        }
    now = utcnow()
    async with w.h.factory.begin() as db:
        await db.execute(
            insert(Task),
            [
                dict(
                    id=str(uuid4()),
                    workspace_id=w.wid,
                    owner_user_id=w.actor.user_id,
                    creator_member_id=w.mid,
                    title="Saturated synthetic task",
                    description="",
                    brief_version=1,
                    state="open",
                    version=1,
                    lease_seconds=60,
                    created_at=now,
                    updated_at=now,
                )
                for _ in range(499)
            ],
        )
        await db.execute(
            insert(TaskMutation),
            [
                dict(
                    template,
                    id=str(uuid4()),
                    idempotency_key=f"saturated-revoke-{i}",
                )
                for i in range(9499)
            ],
        )
    before = await counts(w)
    assert before[:3] == (500, 0, 9500)
    refused = await w.post(path(w, task["task_id"], "claim"), idempotency_key="full")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "quota_exceeded"
    route = f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke"
    revoked = await w.post(route, expected_member_id=w.mid, permissions=["task:read", "task:write"])
    assert revoked.status_code == 200 and revoked.json()["changed"] is True, revoked.text
    assert not await rows(w)
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(TaskMutation)) == 9500
        assert (
            await db.scalar(select(func.count()).select_from(Task).where(Task.state != "cancelled"))
            == 500
        )
    after = await counts(w)
    assert after[:3] == before[:3] and after[4] == before[4] + 1
    repeat = await w.post(route, expected_member_id=w.mid, permissions=["task:read", "task:write"])
    assert repeat.status_code == 200 and repeat.json()["changed"] is False
    assert await counts(w) == after
