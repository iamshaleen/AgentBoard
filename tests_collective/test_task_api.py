"""Native JSON/form task boundaries, escaping and strict inputs."""

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from agents_collective.models import Member, TaskMutation
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_tasks import counts, create, path


@pytest.mark.parametrize(
    "bad",
    [
        dict(dependencies=[]),
        dict(submit="x"),
        dict(actor_id="forged"),
        dict(title=""),
        dict(title="x" * 201),
        dict(description="é" * 4097),
        dict(lease_seconds=59),
        dict(lease_seconds=86401),
        dict(lease_seconds=True),
        dict(idempotency_key="é" * 65),
    ],
)
async def test_invalid_task_inputs_have_no_success_effects(
    agent_world: Any, bad: dict[str, Any]
) -> None:
    w = agent_world
    before = await counts(w)
    fields = dict(title="Valid", idempotency_key="key")
    fields.update(bad)
    result = await w.post(path(w), **fields)
    assert result.status_code == 422, result.text
    after = await counts(w)
    assert after[:3] == before[:3] and after[4] == before[4]


async def test_forms_escaping_viewer_and_csrf(agent_world: Any) -> None:
    w = agent_world
    raw_title = "Peer <script>alert(1)</script>"
    result = await w.b.post(
        path(w),
        data=dict(
            title=raw_title,
            description="<img src=x>",
            csrf_token=w.principal.csrf_token,
            idempotency_key="form",
        ),
        headers={"Origin": w.h.settings.public_base_url},
    )
    assert result.status_code == 303, result.text
    page = await w.b.get(result.headers["location"])
    assert (
        page.status_code == 200 and "<script>" not in page.text and "<img src=x>" not in page.text
    )
    assert "does not execute work" in page.text and "Cancel task" in page.text
    before = await counts(w)
    for headers, fields in (
        ({}, {}),
        ({"Origin": "http://evil.test"}, dict(csrf_token=w.principal.csrf_token)),
    ):
        denied = await w.b.post(
            path(w),
            json=dict(title="Denied", idempotency_key=str(uuid4()), **fields),
            headers=headers,
        )
        assert denied.status_code == 403
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
    listing = await w.b.get(path(w))
    assert listing.status_code == 200
    page = await w.b.get(f"/console/workspaces/{w.wid}/tasks")
    assert page.status_code == 200 and "Create task" not in page.text
    assert (await w.post(path(w), title="No", idempotency_key="viewer")).status_code == 403
    after = await counts(w)
    assert after[:3] == before[:3] and after[4] == before[4]
    async with w.h.factory() as db:
        assert "script" not in (await db.scalar(select(TaskMutation.result)))


async def test_cursor_scoping_and_bounded_pages(agent_world: Any) -> None:
    w = agent_world
    for i in range(3):
        await create(w, title=f"Task {i}")
    first = (await w.b.get(path(w) + "?limit=1")).json()
    assert len(first["items"]) == 1 and first["next_cursor"]
    second = await w.b.get(path(w) + "?limit=1&cursor=" + first["next_cursor"])
    assert (
        second.status_code == 200
        and second.json()["items"][0]["task_id"] != first["items"][0]["task_id"]
    )
    bad = await w.b.get(path(w) + "?limit=2&cursor=" + first["next_cursor"])
    assert bad.status_code == 400
    assert (await w.b.get(path(w) + "?limit=51")).status_code == 400


async def test_cursor_cannot_cross_actor_or_workspace(agent_world: Any) -> None:
    from agents_collective.services import workspace_service
    from tests_collective.test_task_mcp import call, grant

    w = agent_world
    await create(w)
    await create(w)
    cursor = (await w.b.get(path(w) + "?limit=1")).json()["next_cursor"]
    assert cursor
    assert (await grant(w, ["task:read"])).status_code == 200
    denied = await call(w, "task_list", limit=1, cursor=cursor)
    assert denied.json()["result"]["isError"]
    async with w.h.factory() as db:
        other = await workspace_service.create(db, w.actor, w.h.settings, "Other cursor scope")
    wrong = await w.b.get(f"/console/api/workspaces/{other['id']}/tasks?limit=1&cursor={cursor}")
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "invalid_cursor"


async def test_composed_task_controls_reuse_paginated_agent_list(
    agent_world: Any, monkeypatch: Any
) -> None:
    from types import SimpleNamespace

    from agents_collective.models import Agent, User
    from agents_collective.services import agent_service
    from tests_collective.test_task_mcp import grant

    w = agent_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    pair = await token_pair(w.h, w.b)
    access = await w.h.app.state.oauth_store.load_access(pair["access_token"])
    assert access is not None and access.claims
    registered = await w.post(
        "/console/api/agents", family_id=access.claims["family_id"], name="Second controls agent"
    )
    assert registered.status_code == 201
    second = SimpleNamespace(**vars(w))
    second.aid = registered.json()["id"]
    assert (await grant(second, ["task:read"])).status_code == 200
    foreign = str(uuid4())
    async with w.h.factory.begin() as db:
        user = User(id=str(uuid4()), display_name="Foreign controls")
        db.add(user)
        await db.flush()
        db.add(Agent(id=foreign, user_id=user.id, name="Foreign control canary"))
    original = agent_service.list_for_user
    calls = 0

    async def listed(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return await original(*args, **kwargs)

    monkeypatch.setattr(agent_service, "list_for_user", listed)
    first = await w.b.get("/console/api/agents?limit=1")
    assert first.status_code == 200, first.text
    data = first.json()
    assert calls == 1
    assert [item["id"] for item in data["task_controls"]["items"]] == [data["items"][0]["id"]]
    assert data["task_controls"]["items"][0]["task_grants"]
    next_page = await w.b.get("/console/api/agents?limit=1&cursor=" + data["next_cursor"])
    assert next_page.status_code == 200 and calls == 2
    following = next_page.json()
    assert following["items"][0]["id"] != data["items"][0]["id"]
    assert [item["id"] for item in following["task_controls"]["items"]] == [
        following["items"][0]["id"]
    ]
    assert (
        foreign not in first.text + next_page.text
        and "Foreign control canary" not in first.text + next_page.text
    )
    assert (await w.b.get("/console/api/task-grants?limit=1&cursor=malformed")).status_code == 404
    standalone = await w.b.get("/console/api/task-grants?limit=1&cursor=" + data["next_cursor"])
    assert standalone.status_code == 200
    assert standalone.json()["items"] == following["task_controls"]["items"]


async def test_composed_controls_revalidate_original_session(
    agent_world: Any, monkeypatch: Any
) -> None:
    from datetime import timedelta

    from agents_collective.db import utcnow
    from agents_collective.models import ConsoleSession
    from agents_collective.services import agent_service

    w = agent_world
    original = agent_service.list_for_user

    async def expires_after_list(db: Any, *args: Any, **kwargs: Any) -> Any:
        data = await original(db, *args, **kwargs)
        await db.execute(
            update(ConsoleSession)
            .where(ConsoleSession.user_id == w.actor.user_id)
            .values(expires_at=utcnow() - timedelta(seconds=1))
        )
        return data

    monkeypatch.setattr(agent_service, "list_for_user", expires_after_list)
    denied = await w.b.get("/console/api/agents")
    assert denied.status_code == 401 and "My agent" not in denied.text


async def test_standalone_task_controls_share_read_budget_and_preserve_revoke(
    agent_world: Any, monkeypatch: Any
) -> None:
    import time
    from contextlib import AsyncExitStack

    import httpx

    from tests_collective.test_task_mcp import grant

    w = agent_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    frozen = time.monotonic() + 61
    monkeypatch.setattr(time, "monotonic", lambda: frozen)
    async with AsyncExitStack() as stack:
        clients = [
            await stack.enter_async_context(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=w.h.app, client=(ip, 1234)),
                    base_url=w.h.settings.public_base_url,
                    cookies=w.b.cookies,
                )
            )
            for ip in ("198.51.100.11", "203.0.113.11", "192.0.2.11")
        ]
        routes = (
            "/console/api/agents",
            "/console/api/task-grants",
            "/console/api/agent-connections",
        )
        for i in range(120):
            response = await clients[i % 3].get(routes[i % 3])
            assert response.status_code == 200, (i, response.text)
        for route in routes:
            denied = await clients[0].get(route)
            assert denied.status_code == 429 and denied.headers["retry-after"]
    removed = await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke",
        expected_member_id=w.mid,
        permissions=["task:read", "task:write"],
    )
    assert removed.status_code == 200 and removed.json()["changed"] is True
