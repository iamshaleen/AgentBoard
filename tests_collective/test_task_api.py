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


@pytest.mark.parametrize("reviewer_owns_workspace", [False, True])
async def test_native_submit_review_forms_and_tombstones(  # noqa: PLR0915
    workspace_app: Any, reviewer_owns_workspace: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from asyncio import gather

    import httpx
    from sqlalchemy.exc import DBAPIError, SQLAlchemyError

    from agents_collective.db import utcnow
    from agents_collective.models import ArtifactVersion, Audit, Review
    from agents_collective.services.audit_service import AuditAttempt
    from tests_collective.test_tasks import decision, submission

    app, (author, reviewer) = workspace_app
    origin = {"Origin": "http://testserver"}
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=origin["Origin"],
            cookies={"ac_session": author.credential},
        ) as a,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=origin["Origin"],
            cookies={"ac_session": reviewer.credential},
        ) as b,
    ):
        owner_client, owner, admin = (
            (b, reviewer, author) if reviewer_owns_workspace else (a, author, reviewer)
        )
        workspace = await owner_client.post(
            "/console/api/workspaces",
            headers=origin,
            json={"name": "Shared", "csrf_token": owner.csrf_token},
        )
        wid = workspace.json()["id"]
        async with app.state.sessionmaker.begin() as db:
            db.add(Member(id=str(uuid4()), workspace_id=wid, user_id=admin.user_id, role="admin"))
        root = f"/console/api/workspaces/{wid}/tasks"
        created = await a.post(
            root,
            headers=origin,
            json={
                "title": "Reviewable",
                "idempotency_key": "create",
                "csrf_token": author.csrf_token,
            },
        )
        tid = created.json()["task_id"]
        detail, page = f"{root}/{tid}", f"/console/workspaces/{wid}/tasks/{tid}"
        claimed = await a.post(
            f"{detail}/claim",
            headers=origin,
            json={
                "idempotency_key": "claim",
                "csrf_token": author.csrf_token,
            },
        )
        aid = claimed.json()["attempt_id"]
        submit_key = f"console-submit:{aid}"
        for _ in range(2):
            rendered = (await a.get(page)).text
            assert f"value='{submit_key}'" in rendered and "Submit result" in rendered
        result = "<script>peer result</script>"
        fields = submission(aid, result=result, idempotency_key=submit_key)
        denied = await a.post(f"{detail}/submit", headers=origin, json=fields)
        assert denied.status_code == 403 and result not in denied.text
        invalid = await a.post(
            f"{detail}/submit",
            headers=origin,
            json=fields
            | {
                "expected_brief_version": "1",
                "csrf_token": author.csrf_token,
            },
        )
        assert invalid.status_code == 422 and result not in invalid.text
        form = {key: str(value) for key, value in fields.items()} | {
            "csrf_token": author.csrf_token
        }
        for _ in range(2):
            sent = await a.post(f"{detail}/submit", headers=origin, data=form)
            assert sent.status_code == 303 and sent.headers["location"] == page
        author_page = (await a.get(page)).text
        assert "Record review" not in author_page and "Submit result" not in author_page
        assert "Untrusted peer result text" in author_page and "&lt;script&gt;" in author_page
        assert result not in author_page
        data = (await b.get(detail)).json()
        artifact = data["latest_artifact"]
        assert (
            artifact["result"] == result and "/latest_artifact/result" in data["untrusted_fields"]
        )
        review_key = f"console-review:{artifact['id']}"
        for _ in range(2):
            rendered = (await b.get(page)).text
            assert f"value='{review_key}'" in rendered and "Record review" in rendered
            assert "name='expected_version_no' value='1'" in rendered
            assert "name='expected_brief_version' value='1'" in rendered

        feedback = "<img src=x>" + "é" * 1018 + " "
        assert len(feedback.encode()) == 2048
        review = decision(feedback=feedback, idempotency_key=review_key)
        for malformed in (
            {"expected_version_no": True},
            {"expected_brief_version": "1"},
            {"decision": "accepted"},
            {"feedback": feedback + "é"},
            {"actor": "override"},
        ):
            refused = await b.post(
                f"{detail}/review",
                headers=origin,
                json=review
                | malformed
                | {
                    "csrf_token": reviewer.csrf_token,
                },
            )
            assert refused.status_code == 422 and feedback not in refused.text
        missing_csrf = await b.post(f"{detail}/review", headers=origin, json=review)
        assert missing_csrf.status_code == 403
        self_review = await a.post(
            f"{detail}/review",
            headers=origin,
            json=review
            | {
                "csrf_token": author.csrf_token,
            },
        )
        assert self_review.status_code == 403
        review_form = {key: str(value) for key, value in review.items()} | {
            "csrf_token": reviewer.csrf_token,
        }
        accepted = await b.post(f"{detail}/review", headers=origin, data=review_form)
        assert accepted.status_code == 303
        data = (await b.get(detail)).json()
        assert data["state"] == "accepted" and data["accepted_version_id"] == artifact["id"]
        saved = data["latest_artifact"]["review"]
        assert saved["feedback"] == feedback
        assert "/latest_artifact/review/feedback" in data["untrusted_fields"]
        rendered = (await b.get(page)).text
        assert "Untrusted peer review feedback" in rendered and "&lt;img src=x&gt;" in rendered
        assert feedback not in rendered and result not in rendered
        listing = await b.get(root)
        assert "latest_artifact" not in listing.text and feedback not in listing.text
        redact_url = f"{page}/review-feedback/redact"
        target = {"review_id": saved["id"]}
        payload = target | {"csrf_token": reviewer.csrf_token}
        assert "Remove review feedback" in rendered
        assert "Remove review feedback" not in (await a.get(page)).text
        assert (await b.post(redact_url, headers=origin, json=target)).status_code == 403
        assert (
            await a.post(
                redact_url, headers=origin, json=target | {"csrf_token": author.csrf_token}
            )
        ).status_code == 403
        other = await a.post(
            root,
            headers=origin,
            json={"title": "Other", "idempotency_key": "other", "csrf_token": author.csrf_token},
        )
        other_page = f"/console/workspaces/{wid}/tasks/{other.json()['task_id']}"
        assert (
            await b.post(f"{other_page}/review-feedback/redact", headers=origin, json=payload)
        ).status_code == 404

        original_add = AuditAttempt.add

        def fail_redaction_audit(audit: AuditAttempt, *args: Any, **kwargs: Any) -> str:
            if (
                audit.action == "task.review_feedback_redacted"
                and kwargs.get("outcome") == "success"
            ):
                raise SQLAlchemyError("synthetic audit failure")
            return original_add(audit, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(AuditAttempt, "add", fail_redaction_audit)
            failed = await b.post(redact_url, headers=origin, json=payload)
        assert failed.status_code == 503 and feedback not in failed.text
        async with app.state.sessionmaker() as db:
            stored = await db.get(Review, saved["id"])
            assert (
                stored is not None and stored.feedback == feedback and stored.tombstoned_at is None
            )

        responses = await gather(
            b.post(redact_url, headers=origin, json=payload),
            b.post(redact_url, headers=origin, json=payload),
        )
        assert [response.status_code for response in responses] == [200, 200]
        assert sorted(response.json()["changed"] for response in responses) == [False, True]
        async with app.state.sessionmaker() as db:
            stored = await db.get(Review, saved["id"])
            assert stored is not None and stored.feedback is None
            assert stored.tombstoned_at is not None and stored.decision == saved["decision"]
            assert stored.reviewer_user_id == reviewer.user_id
            removed_at = stored.tombstoned_at

        repeat = await b.post(redact_url, headers=origin, data=payload)
        assert repeat.status_code == 303 and repeat.headers["location"] == page
        replay = await b.post(
            f"{detail}/review",
            headers=origin,
            json=review | {"csrf_token": reviewer.csrf_token},
        )
        assert replay.status_code == 200 and replay.json()["review_id"] == saved["id"]
        assert "feedback" not in replay.json()
        async with app.state.sessionmaker() as db:
            stored = await db.get(Review, saved["id"])
            assert stored is not None and stored.tombstoned_at == removed_at
            audits = (
                await db.scalars(
                    select(Audit).where(
                        Audit.task_id == tid,
                        Audit.action == "task.review_feedback_redacted",
                    )
                )
            ).all()
            assert sorted(row.outcome for row in audits) == [
                "failed",
                "no_change",
                "no_change",
                "success",
            ]
            assert all(
                row.actor_user == reviewer.user_id
                and row.detail is None
                and row.origin == "console"
                and (row.outcome == "failed" or row.target == saved["id"])
                for row in audits
            )
        for values in (
            {"feedback": "restore"},
            {"tombstoned_at": None},
            {"decision": "reject"},
        ):
            with pytest.raises(DBAPIError):
                async with app.state.sessionmaker.begin() as db:
                    await db.execute(
                        update(Review).where(Review.id == saved["id"]).values(**values)
                    )

        now = utcnow()
        async with app.state.sessionmaker.begin() as db:
            await db.execute(
                update(ArtifactVersion)
                .where(ArtifactVersion.id == artifact["id"])
                .values(result=None, tombstoned_at=now)
            )
        data = (await b.get(detail)).json()
        assert data["latest_artifact"]["tombstoned"] and "result" not in data["latest_artifact"]
        assert data["latest_artifact"]["review"]["tombstoned"]
        assert "feedback" not in data["latest_artifact"]["review"]
        assert data["untrusted_fields"] == ["/title", "/description"]
        rendered = (await b.get(page)).text
        assert "Result text removed" in rendered and "Review feedback removed" in rendered
        assert "peer result" not in rendered and "img src=x" not in rendered
        assert "Remove review feedback" not in rendered


async def test_console_submit_maximum_json_envelope(agent_world: Any) -> None:
    import json

    from tests_collective.test_tasks import result_claim, submission

    w = agent_world
    tid = (await create(w))["task_id"]
    claim = await result_claim(w, tid)
    url = path(w, tid, "submit")
    args = submission(claim["attempt_id"], result="é" * 32769)
    oversized = await w.post(url, **args)
    assert oversized.status_code == 422
    envelope = (
        json.dumps(
            args
            | {
                "result": "REPLACE_RESULT",
                "csrf_token": w.principal.csrf_token,
            }
        )
        .encode()
        .replace(b"REPLACE_RESULT", b"\\u0061" * 65536)
    )
    headers = {"Origin": w.h.settings.public_base_url, "Content-Type": "application/json"}
    result = await w.b.post(url, content=envelope, headers=headers)
    assert result.status_code == 200, result.text
    assert "result" not in result.json() and result.json()["version_no"] == 1
    detail = (await w.b.get(path(w, tid))).json()
    assert detail["latest_artifact"]["result"] == "a" * 65536
    assert (await w.b.post(path(w), content=envelope, headers=headers)).status_code == 413
