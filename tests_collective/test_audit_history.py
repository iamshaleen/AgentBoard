"""Audit history keyset and authorization across live and retired resources."""

from __future__ import annotations

# ruff: noqa: F811, PLR2004
import re
from base64 import b64encode
from datetime import UTC, datetime
from hashlib import sha256
from html import unescape
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from agents_collective.models import Audit
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401
from tests_collective.test_tasks import create


def _assert_timeline(page: Any) -> None:
    assert "<ol class='audit-timeline'><li><strong>" in page.text
    assert re.search(
        r"<p>(Agent|Member|System) · <time datetime='[^']+'>[^<]+ UTC</time>", page.text
    )
    style = re.search(r"<style>(.*?)</style>", page.text, re.S)
    assert style is not None and ".audit-timeline li" in style[1]
    digest = b64encode(sha256(style[1].encode()).digest()).decode("ascii")
    assert page.headers["content-security-policy"] == (
        "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        f"; style-src 'sha256-{digest}'"
    )
    assert page.headers["cache-control"] == "no-store"


async def test_history_cursor_binds_scope_and_hides_denial(agent_world: Any) -> None:
    w = agent_world
    task = await create(w)
    await create(w)
    route = f"/console/workspaces/{w.wid}/history"
    first = await w.b.get(route + "?limit=1")
    assert first.status_code == 200
    _assert_timeline(first)
    match = re.search(r"<a href='(\?[^']+)'>Next</a>", first.text)
    assert match is not None
    query = unescape(match.group(1))
    assert (await w.b.get(route + query)).status_code == 200
    assert (await w.b.get(route + query + "x")).status_code == 400
    task_route = f"/console/workspaces/{w.wid}/tasks/{task['task_id']}/history"
    assert (await w.b.get(task_route + query)).status_code == 400
    async with w.h.factory.begin() as db:
        from agents_collective.db import utcnow

        db.add_all(
            Audit(
                id=str(uuid4()),
                at=datetime(2020, 1, day, 3, 4, 5, tzinfo=UTC),
                action="task.deleted",
                workspace_id=w.wid,
                task_id=task["task_id"],
                outcome="success",
                origin="console",
            )
            for day in (1, 2)
        )
        db.add(
            Audit(
                id=str(uuid4()),
                at=utcnow(),
                action="task_get.refused",
                workspace_id=w.wid,
                task_id=task["task_id"],
                outcome="denied",
                origin="rest",
            )
        )
    page = await w.b.get(task_route)
    assert page.status_code == 200 and "task_get.refused" not in page.text
    _assert_timeline(page)
    older = "2020-01-01 03:04:05 UTC"
    newer = "2020-01-02 03:04:05 UTC"
    assert page.text.index(newer) < page.text.index(older)
    assert "datetime='2020-01-02T03:04:05Z'" in page.text
    async with w.h.factory() as db:
        assert await db.scalar(select(Audit.id).where(Audit.action == "task_get.refused"))


async def test_revoked_member_cannot_page_or_read_retired_workspace(  # noqa: PLR0915
    workspace_app: Any,
) -> None:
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

        task_ids = []
        for key in ("one", "two"):
            created = await post(
                f"/console/api/workspaces/{wid}/tasks",
                owner,
                idempotency_key=key,
                title=key,
            )
            assert created.status_code == 200
            task_ids.append(created.json()["task_id"])
        deleted_task, live_task = task_ids
        deleted_history = base + "/deleted-history"
        empty = await client.get(deleted_history)
        assert empty.status_code == 200 and "No deleted tasks in this workspace." in empty.text
        assert "<ol" not in empty.text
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
        deleted = await post(
            base + f"/tasks/{deleted_task}/delete",
            owner,
            confirmed=True,
            idempotency_key="delete-task",
        )
        assert deleted.status_code == 303
        active = await client.get(deleted_history)
        assert active.status_code == 200 and "task.deleted" in active.text
        assert f"/deleted-history/{deleted_task}" in active.text
        assert f"/deleted-history/{live_task}" not in active.text
        retired = await post(
            base + "/delete",
            owner,
            confirmed=True,
            idempotency_key="allowed",
        )
        assert retired.status_code == 303 and retired.headers["location"] == deleted_history
        history = await client.get(retired.headers["location"])
        assert history.status_code == 200 and "workspace.deleted" in history.text
        _assert_timeline(history)
        async with app.state.sessionmaker.begin() as db:
            db.add(
                Audit(
                    id=str(uuid4()),
                    at=utcnow(),
                    action="history.deleted_task",
                    workspace_id=wid,
                    task_id=live_task,
                    outcome="success",
                    origin="console",
                )
            )
        task_route = f"{deleted_history}/{live_task}"
        task_history = await client.get(task_route)
        assert task_history.status_code == 200 and "workspace.deleted" in task_history.text
        _assert_timeline(task_history)
        assert "history.deleted_task" not in task_history.text
        assert "<strong>task.deleted</strong>" not in task_history.text
        first = await client.get(deleted_history + "?limit=1")
        link = re.search(r"<a href='(\?[^']+)'>Next</a>", first.text)
        assert link is not None
        assert (await client.get(task_route + unescape(link.group(1)))).status_code == 400
        assert (await client.get(base)).status_code == 404
        assert wid not in (await client.get("/console/workspaces")).text
        client.cookies.set("ac_session", peer.credential)
        assert (await client.get(deleted_history)).status_code == 404
        assert (await client.get(task_route)).status_code == 404
