"""Audit history keyset and authorization across live and retired resources."""

from __future__ import annotations

# ruff: noqa: F811, PLR2004
import re
from html import unescape
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from agents_collective.models import Audit
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401
from tests_collective.test_tasks import create


async def test_history_cursor_binds_scope_and_hides_denial(agent_world: Any) -> None:
    w = agent_world
    task = await create(w)
    await create(w)
    route = f"/console/workspaces/{w.wid}/history"
    first = await w.b.get(route + "?limit=1")
    assert first.status_code == 200
    match = re.search(r"<a href='(\?[^']+)'>Next</a>", first.text)
    assert match is not None
    query = unescape(match.group(1))
    assert (await w.b.get(route + query)).status_code == 200
    assert (await w.b.get(route + query + "x")).status_code == 400
    task_route = f"/console/workspaces/{w.wid}/tasks/{task['task_id']}/history"
    assert (await w.b.get(task_route + query)).status_code == 400
    async with w.h.factory.begin() as db:
        from agents_collective.db import utcnow

        db.add(
            Audit(
                id=str(uuid4()),
                at=utcnow(),
                action="private_denial_canary",
                workspace_id=w.wid,
                task_id=task["task_id"],
                outcome="denied",
                origin="rest",
            )
        )
    page = await w.b.get(task_route)
    assert page.status_code == 200 and "private_denial_canary" not in page.text
    assert page.headers["cache-control"] == "no-store"
    async with w.h.factory() as db:
        assert await db.scalar(select(Audit.id).where(Audit.action == "private_denial_canary"))


async def test_revoked_member_cannot_page_or_read_retired_workspace(workspace_app: Any) -> None:
    import httpx
    from sqlalchemy import update

    from agents_collective.db import utcnow
    from agents_collective.models import Agent, Member
    from agents_collective.services import workspace_service
    from agents_collective.services.authz import HumanActor

    app, (owner, peer) = workspace_app
    async with app.state.sessionmaker() as db:
        data = await workspace_service.create(
            db, HumanActor(owner.user_id), app.state.settings, "Scope"
        )
    wid, mid, aid = data["id"], str(uuid4()), str(uuid4())
    async with app.state.sessionmaker.begin() as db:
        db.add(Member(id=mid, workspace_id=wid, user_id=peer.user_id, role="admin"))
        db.add(Agent(id=aid, user_id=owner.user_id, name="Private registration"))
    base = f"/console/workspaces/{wid}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=app.state.settings.public_base_url,
    ) as client:

        async def post(path: str, principal: Any, **data: Any) -> Any:
            client.cookies.set("ac_session", principal.credential)
            return await client.post(
                path,
                json={"csrf_token": principal.csrf_token, **data},
                headers={"Origin": app.state.settings.public_base_url},
            )

        for key in ("one", "two"):
            assert (
                await post(
                    f"/console/api/workspaces/{wid}/tasks",
                    owner,
                    idempotency_key=key,
                    title=key,
                )
            ).status_code == 200
        assert (
            await post(
                base + "/delete",
                peer,
                confirmed=True,
                idempotency_key="denied",
            )
        ).status_code == 403
        assert (
            await post(
                f"/console/agents/{aid}/delete",
                peer,
                confirmed=True,
                idempotency_key="denied",
            )
        ).status_code == 404
        first = await client.get(base + "/history?limit=1")
        link = re.search(r"<a href='(\?[^']+)'>Next</a>", first.text)
        assert first.status_code == 200 and link is not None
        async with app.state.sessionmaker.begin() as db:
            await db.execute(update(Member).where(Member.id == mid).values(revoked_at=utcnow()))
        assert (await client.get(base + "/history" + unescape(link.group(1)))).status_code == 404
        assert (
            await post(
                base + "/delete",
                owner,
                confirmed=True,
                idempotency_key="allowed",
            )
        ).status_code == 303
        assert (await client.get(base + "/deleted-history")).status_code == 200
        client.cookies.set("ac_session", peer.credential)
        assert (await client.get(base + "/deleted-history")).status_code == 404
