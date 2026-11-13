"""Audit history keyset and authorization across live and retired resources."""

from __future__ import annotations

# ruff: noqa: F811, PLR2004
import re
from datetime import UTC, datetime
from html import unescape
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from agents_collective.models import Audit
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401
from tests_collective.test_tasks import create


def _assert_timeline(page: Any) -> None:
    assert "<ol class='timeline'><li" in page.text
    assert re.search(r"<span class='badge badge--outline'>(Agent|Member|System)</span>", page.text)
    assert re.search(r"<time datetime='[^']+'>[^<]+ UTC</time>", page.text)
    assert re.search(r"<span class='code'>[a-z_.]+</span>", page.text)
    assert "</span></div></div></li>" not in page.text
    _assert_restore(page)


def _assert_restore(page: Any) -> None:
    assert page.text.count("<script src='/console/_workspace-restore.js' defer></script>") == 1
    assert "<style" not in page.text
    assert page.headers["content-security-policy"] == (
        "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
        "script-src 'self'; connect-src 'self'; style-src 'self'"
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
    assert f"href='/console/workspaces/{w.wid}/invites'" not in first.text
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
    from agents_collective.models import Agent, Member, Workspace
    from agents_collective.services import workspace_service
    from agents_collective.services.authz import HumanActor

    app, (owner, peer) = workspace_app
    async with app.state.sessionmaker() as db:
        data = await workspace_service.create(
            db, HumanActor(owner.user_id), app.state.settings, "<b>Scope & name</b>"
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
        _assert_restore(empty)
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
        _assert_timeline(active)
        assert f"/deleted-history/{deleted_task}" in active.text
        assert f"/deleted-history/{live_task}" not in active.text
        retired = await post(
            base + "/delete",
            owner,
            confirmed=True,
            idempotency_key="allowed",
        )
        assert retired.status_code == 303 and retired.headers["location"] == deleted_history
        for key in ("allowed", "already-deleted"):
            replay = await post(base + "/delete", owner, confirmed=True, idempotency_key=key)
            assert replay.status_code == 303 and replay.headers["location"] == deleted_history
        history = await client.get(retired.headers["location"])
        assert history.status_code == 200
        assert history.text.count("<span class='code'>workspace.deleted</span>") == 1
        _assert_timeline(history)
        assert "Workspace deleted" in history.text
        assert f"<span class='mono'>{wid}</span>" in history.text
        assert "Peer-written: </span>&lt;b&gt;Scope &amp; name&lt;/b&gt;</span>" in history.text
        assert f"href='{base}/history'" not in history.text
        assert f"href='{deleted_history}'" in history.text
        assert "href='/console/workspaces'" in history.text
        assert f"href='{deleted_history}/{deleted_task}'" in history.text
        assert (await client.get(f"{deleted_history}/{deleted_task}")).status_code == 200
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
        assert "<span class='code'>task.deleted</span>" not in task_history.text
        first = await client.get(deleted_history + "?limit=1")
        link = re.search(r"<a href='(\?[^']+)'>Next</a>", first.text)
        assert link is not None
        assert (await client.get(task_route + unescape(link.group(1)))).status_code == 400
        assert (await client.get(base)).status_code == 404
        assert wid not in (await client.get("/console/workspaces")).text
        async with app.state.sessionmaker.begin() as db:
            await db.execute(
                update(Workspace).where(Workspace.id == wid).values(secret_scan="suspected")  # noqa: S106
            )
        suppressed = await client.get(deleted_history)
        assert f"<span class='mono'>{wid}</span>" in suppressed.text
        assert "Scope" not in suppressed.text
        client.cookies.set("ac_session", peer.credential)
        assert (await client.get(deleted_history)).status_code == 404
        assert (await client.get(task_route)).status_code == 404


async def test_member_history_projects_only_eligible_targets_before_paging(
    workspace_app: Any,
) -> None:
    import httpx

    from agents_collective.db import utcnow
    from agents_collective.models import Member, User
    from agents_collective.services import workspace_service
    from agents_collective.services.authz import HumanActor

    app, (owner, peer) = workspace_app
    settings = app.state.settings
    actor = HumanActor(owner.user_id)
    async with app.state.sessionmaker() as db:
        wid = (await workspace_service.create(db, actor, settings, "History"))["id"]
        foreign = (await workspace_service.create(db, actor, settings, "Foreign"))["id"]
    mid, foreign_mid, missing_mid = (str(uuid4()) for _ in range(3))
    async with app.state.sessionmaker.begin() as db:
        db.add_all(
            [
                Member(id=mid, workspace_id=wid, user_id=peer.user_id, role="member"),
                Member(id=foreign_mid, workspace_id=foreign, user_id=peer.user_id, role="member"),
            ]
        )
    base = f"/console/workspaces/{wid}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=settings.public_base_url,
        cookies={"ac_session": owner.credential},
    ) as client:
        for _ in range(2):
            result = await client.post(
                f"/console/api/workspaces/{wid}/members/{mid}/role",
                data={"role": "viewer", "csrf_token": owner.csrf_token},
                headers={"Origin": settings.public_base_url, "Accept": "application/json"},
            )
            assert result.status_code == 200
        for _ in range(3):
            assert (await client.get(base)).status_code == 200
        history = await client.get(base + "/history?limit=1")
        assert "Member role changed" in history.text and mid in history.text
        assert "workspace.get" not in history.text and peer.user_id not in history.text

        async with app.state.sessionmaker.begin() as db:
            actions = list(await db.scalars(select(Audit.action).where(Audit.workspace_id == wid)))
            assert actions.count("member.role_changed") == 1
            assert actions.count("workspace.get") == 3
            member = await db.get(Member, mid)
            assert member is not None
            member.revoked_at = utcnow()
            for action, target in (
                ("member.left", foreign_mid),
                ("member.note_changed", missing_mid),
                ("invite.revoked", mid),
            ):
                db.add(
                    Audit(
                        id=str(uuid4()),
                        at=utcnow(),
                        workspace_id=wid,
                        action=action,
                        target=target,
                        origin="console",
                        outcome="success",
                    )
                )
        history = await client.get(base + "/history")
        assert history.text.count("Affected member") == 1 and mid in history.text
        assert foreign_mid not in history.text and missing_mid not in history.text
        async with app.state.sessionmaker.begin() as db:
            user = await db.get(User, peer.user_id)
            assert user is not None
            user.disabled_at = utcnow()
        history = await client.get(base + "/history")
        assert "Member role changed" in history.text and mid not in history.text


async def test_member_role_form_selects_current_role_and_audits_replay(workspace_app: Any) -> None:
    import httpx

    from agents_collective.models import Member
    from agents_collective.services import workspace_service
    from agents_collective.services.authz import HumanActor

    app, (owner, peer) = workspace_app
    async with app.state.sessionmaker() as db:
        wid = (
            await workspace_service.create(
                db, HumanActor(owner.user_id), app.state.settings, "Members"
            )
        )["id"]
    mid = str(uuid4())
    async with app.state.sessionmaker.begin() as db:
        db.add(Member(id=mid, workspace_id=wid, user_id=peer.user_id, role="member"))
    route = f"/console/workspaces/{wid}/members"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=app.state.settings.public_base_url,
        cookies={"ac_session": owner.credential},
    ) as client:
        page = await client.get(route)
        match = re.search(
            rf"<form method='post' action='([^']*members/{mid}/role)'.*?"
            rf"<input type='hidden' name='csrf_token' value='([^']+)'.*?"
            r"<select name='role'>(.*?)</select>",
            page.text,
        )
        assert match is not None
        action, csrf, options = match.groups()
        assert re.search(r"<option selected>member</option>", options)
        headers = {"Origin": app.state.settings.public_base_url}
        changed = await client.post(
            action, data={"role": "viewer", "csrf_token": csrf}, headers=headers
        )
        assert changed.status_code == 303
        result = await client.get(route)
        assert "selected>viewer</option>" in result.text
        history = await client.get(route.replace("/members", "/history"))
        assert history.text.count("Member role changed") == 1
        replay = await client.post(
            action, data={"role": "viewer", "csrf_token": csrf}, headers=headers
        )
        assert replay.status_code == 303
        async with app.state.sessionmaker() as db:
            attempts = list(
                await db.execute(
                    select(Audit.action, Audit.outcome)
                    .where(
                        Audit.workspace_id == wid,
                        Audit.action.in_(("member.role_changed", "member.role")),
                    )
                    .order_by(Audit.action, Audit.outcome)
                )
            )
        assert attempts == [("member.role", "no_change"), ("member.role_changed", "success")]
        history = await client.get(route.replace("/members", "/history"))
        assert history.text.count("Member role changed") == 1


async def test_member_role_controls_respect_admin_target(workspace_app: Any) -> None:
    import httpx

    from agents_collective.models import Member, User
    from agents_collective.services import workspace_service
    from agents_collective.services.authz import HumanActor

    app, (owner, admin) = workspace_app
    async with app.state.sessionmaker() as db:
        wid = (
            await workspace_service.create(
                db, HumanActor(owner.user_id), app.state.settings, "Member controls"
            )
        )["id"]
    admin_id, target_admin_id, viewer_id = (str(uuid4()) for _ in range(3))
    async with app.state.sessionmaker.begin() as db:
        db.add_all(
            [
                User(id=target_admin_id, email=None, display_name="Other admin"),
                User(id=viewer_id, email=None, display_name="Eligible viewer"),
            ]
        )
        db.add_all(
            [
                Member(id=admin_id, workspace_id=wid, user_id=admin.user_id, role="admin"),
                Member(
                    id=target_admin_id,
                    workspace_id=wid,
                    user_id=target_admin_id,
                    role="admin",
                ),
                Member(id=viewer_id, workspace_id=wid, user_id=viewer_id, role="viewer"),
            ]
        )
    route = f"/console/workspaces/{wid}/members"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=app.state.settings.public_base_url
    ) as client:
        for principal, expected_ids in (
            (owner, sorted((admin_id, target_admin_id, viewer_id))),
            (admin, [viewer_id]),
        ):
            client.cookies.set("ac_session", principal.credential)
            page = await client.get(route)
            role_ids = sorted(
                re.findall(
                    rf"action='/console/api/workspaces/{wid}/members/([^/]+)/role'", page.text
                )
            )
            revoke_ids = sorted(
                re.findall(
                    rf"action='/console/api/workspaces/{wid}/members/([^/]+)/revoke'", page.text
                )
            )
            assert role_ids == expected_ids
            assert revoke_ids == expected_ids


async def test_legacy_task_history_uses_exact_shape_and_resolved_scope(agent_world: Any) -> None:
    from uuid import UUID

    from agents_collective.models import Task
    from agents_collective.services import audit_history_service, workspace_service

    w = agent_world
    tid = (await create(w))["task_id"]
    deleted_id = (await create(w))["task_id"]
    settings = w.h.app.state.settings
    async with w.h.factory() as db:
        foreign = (await workspace_service.create(db, w.actor, settings, "Other scope"))["id"]
    foreign_task = await w.post(
        f"/console/api/workspaces/{foreign}/tasks",
        title="Foreign task",
        idempotency_key="foreign-history",
    )
    assert foreign_task.status_code == 200
    current = {"origin": "console", "outcome": "success", "workspace_id": w.wid, "task_id": tid}
    at = datetime(2090, 1, 1, tzinfo=UTC)
    async with w.h.factory.begin() as db:
        deleted = await db.get(Task, deleted_id)
        assert deleted is not None
        deleted.deleted_at = at
        for index, (action, target, fields) in enumerate(
            [
                ("task.claim", tid, {}),
                ("task.review", tid, current),
                ("task.release", deleted_id, {}),
                ("task.cancel", foreign_task.json()["task_id"], {}),
                ("task.cancel", str(uuid4()), {}),
                ("task.cancel", tid, {"origin": "console"}),
                ("task.cancel", tid, {"outcome": "success"}),
                ("task.cancel", tid, {"workspace_id": w.wid}),
                ("task.cancel", tid, {"task_id": tid}),
                ("task.get", tid, current),
                ("task.list", tid, current),
                ("task.deleted", tid, {}),
            ],
            start=1,
        ):
            db.add(
                Audit(
                    id=str(UUID(int=index)),
                    at=at,
                    action=action,
                    target=target,
                    detail={"raw": "private legacy details"},
                    **fields,
                )
            )
    root = f"/console/workspaces/{w.wid}"
    first = await w.b.get(f"{root}/tasks/{tid}/history?limit=1")
    assert first.status_code == 200 and "task.review" in first.text
    next_link = re.search(r"<a href='(\?[^']+)'>Next</a>", first.text)
    assert next_link is not None
    second = await w.b.get(f"{root}/tasks/{tid}/history" + unescape(next_link.group(1)))
    assert second.status_code == 200 and "task.claim" in second.text
    live = await w.b.get(f"{root}/history")
    assert "task.release" not in live.text and "task.claim" in live.text
    assert not any(
        value in live.text
        for value in (
            "task.get",
            "task.list",
            "task.cancel",
            "task.deleted",
            "private legacy details",
        )
    )
    deleted_page = await w.b.get(f"{root}/deleted-history")
    assert (
        "task.release" in deleted_page.text
        and f"/deleted-history/{deleted_id}" in deleted_page.text
    )
    assert "task.claim" not in deleted_page.text
    async with w.h.factory() as db:
        projected = await audit_history_service.list_task_history(
            db, w.actor, settings, w.wid, tid, limit=2, cursor=None
        )
        assert [(row.action, row.task_id) for row in projected.items] == [
            ("task.review", tid),
            ("task.claim", tid),
        ]
        row = await db.get(Audit, str(UUID(int=1)))
        assert row is not None
        assert (row.origin, row.outcome, row.workspace_id, row.task_id) == (None,) * 4


async def test_mounted_task_mutations_keep_history_attribution_and_exclude_replays(
    agent_world: Any,
) -> None:
    from tests_collective.test_task_mcp import call, grant
    from tests_collective.test_tasks import path

    w = agent_world
    form = {
        "title": "History from the console",
        "idempotency_key": "history-console",
        "csrf_token": w.principal.csrf_token,
    }
    headers = {"Origin": w.h.settings.public_base_url}
    created = await w.b.post(path(w), data=form, headers=headers)
    replayed = await w.b.post(path(w), data=form, headers=headers)
    assert created.status_code == replayed.status_code == 303
    assert created.headers["location"] == replayed.headers["location"]
    tid = created.headers["location"].rsplit("/", 1)[1]
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    args = {"task_id": tid, "idempotency_key": "history-mcp"}
    claim = await call(w, "task_claim", **args)
    assert not claim.json()["result"].get("isError"), claim.text
    replay = await call(w, "task_claim", **args)
    assert (
        replay.json()["result"]["structuredContent"] == claim.json()["result"]["structuredContent"]
    )
    assert (await w.b.get(path(w, tid))).status_code == 200
    assert not (await call(w, "task_list")).json()["result"].get("isError")
    page = await w.b.get(f"/console/workspaces/{w.wid}/tasks/{tid}/history?limit=2")
    assert page.status_code == 200
    assert page.text.count("task.create") == page.text.count("task.claim") == 1
    assert "task.get" not in page.text and "task.list" not in page.text
    assert ">Next</a>" not in page.text
    async with w.h.factory() as db:
        rows = await db.scalars(
            select(Audit).where(
                Audit.target == tid, Audit.action.in_(("task.create", "task.claim"))
            )
        )
        assert sorted(
            (row.action, row.origin, row.outcome, row.workspace_id, row.task_id) for row in rows
        ) == [
            ("task.claim", "mcp", "replay", w.wid, tid),
            ("task.claim", "mcp", "success", w.wid, tid),
            ("task.create", "console", "replay", w.wid, tid),
            ("task.create", "console", "success", w.wid, tid),
        ]
