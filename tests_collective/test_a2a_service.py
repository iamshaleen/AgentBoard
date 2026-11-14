"""Stored exchanges with two owners; fixtures run on SQLite and disposable PostgreSQL."""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
import pytest_asyncio
from a2a.server.context import ServerCallContext
from a2a.types import (
    CancelTaskRequest,
    GetTaskRequest,
    ListTasksRequest,
    Message,
    Part,
    Role,
    SendMessageConfiguration,
    SendMessageRequest,
)
from a2a.utils.errors import InvalidParamsError, TaskNotCancelableError, TaskNotFoundError
from sqlalchemy import func, select, text

from agents_collective.a2a import mount_a2a
from agents_collective.a2a.handler import CollectiveRequestHandler
from agents_collective.auth.api_keys import issue_api_key
from agents_collective.auth.sessions import verify_console_session_in_transaction
from agents_collective.db import utcnow
from agents_collective.models import (
    A2ADeliveryEvent,
    A2ADeliveryHead,
    A2ATask,
    Audit,
    Event,
    Member,
)
from agents_collective.services import messaging_service
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


@pytest_asyncio.fixture
async def exchange(agent_world: Any) -> Any:
    w = agent_world
    w.h.settings.a2a_enabled = True
    mount_a2a(w.h.app, w.h.app.state.oauth_store)
    async with w.h.browser() as b:
        locator = await w.h.bound(b)
        await w.h.login(b, locator, "second-owner-a2a")
        pair = await token_pair(w.h, b)
        async with w.h.factory.begin() as db:
            principal, _ = await verify_console_session_in_transaction(
                db, w.h.settings, b.cookies.get("ac_session")
            )
            mid = str(uuid4())
            db.add(Member(id=mid, workspace_id=w.wid, user_id=principal.user_id, role="member"))
        access = await w.h.app.state.oauth_store.load_access(pair["access_token"])
        assert access and access.claims
        headers = {"Origin": w.h.settings.public_base_url}
        registered = await b.post(
            "/console/api/agents",
            json={
                "csrf_token": principal.csrf_token,
                "family_id": access.claims["family_id"],
                "name": "Recipient",
            },
            headers=headers,
        )
        assert registered.status_code == 201, registered.text
        bid = registered.json()["id"]
        keys = []
        for aid, uid, member_id, browser, csrf in [
            (w.aid, w.actor.user_id, w.mid, w.b, w.principal.csrf_token),
            (bid, principal.user_id, mid, b, principal.csrf_token),
        ]:
            key = await issue_api_key(w.h.factory, w.h.settings, uid, "Synthetic A2A key")
            keys.append(key.full_key)
            granted = await browser.post(
                f"/console/api/workspaces/{w.wid}/agents/{aid}/messaging/grant",
                json={
                    "csrf_token": csrf,
                    "expected_member_id": member_id,
                    "api_key_id": key.metadata.id,
                },
                headers=headers,
            )
            assert granted.status_code == 200, granted.text
        handler = CollectiveRequestHandler(
            w.h.app.state.oauth_store, w.h.app.state.workspace_limiter
        )
        yield SimpleNamespace(
            w=w,
            b=b,
            bid=bid,
            bmid=mid,
            bprincipal=principal,
            bpair=pair,
            tenant=w.wid + "/" + bid,
            handler=handler,
            a=ServerCallContext(state={"api_key": keys[0]}),
            bcontext=ServerCallContext(state={"api_key": keys[1]}),
            keys=keys,
        )


def request(
    x: Any, text: str = "Harmless request", message_id: str | None = None
) -> SendMessageRequest:
    return SendMessageRequest(
        tenant=x.tenant,
        message=Message(
            message_id=message_id or str(uuid4()), role=Role.ROLE_USER, parts=[Part(text=text)]
        ),
        configuration=SendMessageConfiguration(return_immediately=True),
    )


def response(
    x: Any, task: Any, text: str = "Actual stored reply", message_id: str | None = None
) -> SendMessageRequest:
    return SendMessageRequest(
        tenant=x.tenant,
        message=Message(
            message_id=message_id or str(uuid4()),
            task_id=task.id,
            context_id=task.context_id,
            role=Role.ROLE_AGENT,
            parts=[Part(text=text)],
        ),
    )


async def test_send_pull_reply_retry_history_and_revoke(exchange: Any) -> None:
    x = exchange
    req = request(x)
    before: list[int] = []
    async with x.w.h.factory() as db:
        before = [
            (
                await db.scalar(
                    select(func.count())
                    .select_from(m)
                    .where(Audit.outcome.is_(None) | Audit.outcome.not_in(("no_change", "replay")))
                    if m is Audit
                    else select(func.count()).select_from(m)
                )
            )
            or 0
            for m in (A2ATask, Audit, Event)
        ]
    sent = await x.handler.on_message_send(req, x.a)
    assert sent.status.state == 1
    assert (await x.handler.on_message_send(req, x.a)).id == sent.id
    inbox = await x.handler.on_list_tasks(ListTasksRequest(tenant=x.tenant), x.bcontext)
    assert len(inbox.tasks) == inbox.total_size == 1
    assert not hasattr(inbox.tasks[0], "sender")
    reply = response(x, sent)
    completed = await x.handler.on_message_send(reply, x.bcontext)
    assert completed.artifacts[0].parts[0].text == "Actual stored reply"
    assert (await x.handler.on_message_send(reply, x.bcontext)).id == sent.id
    got = await x.handler.on_get_task(
        GetTaskRequest(tenant=x.tenant, id=sent.id, history_length=0), x.a
    )
    assert not hasattr(got, "sender")
    assert len(got.history) == 0 and got.status.message.parts[0].text == "Actual stored reply"
    async with x.w.h.factory() as db:
        after = [
            (
                await db.scalar(
                    select(func.count())
                    .select_from(m)
                    .where(Audit.outcome.is_(None) | Audit.outcome.not_in(("no_change", "replay")))
                    if m is Audit
                    else select(func.count()).select_from(m)
                )
            )
            or 0
            for m in (A2ATask, Audit, Event)
        ]
        assert after == [before[0] + 1, before[1] + 4, before[2]]
        observed = list(
            await db.scalars(
                select(Audit).where(Audit.action.in_(("a2a.submitted", "a2a.completed", "a2a.get")))
            )
        )
        assert len(observed) == 3 and all(
            row.origin == "a2a"
            and row.actor_agent is not None
            and row.workspace_id == x.w.wid
            and row.detail is None
            for row in observed
        )
    revoked = await x.b.post(
        f"/console/api/workspaces/{x.w.wid}/agents/{x.bid}/messaging/revoke",
        json={"csrf_token": x.bprincipal.csrf_token, "expected_member_id": x.bmid},
        headers={"Origin": x.w.h.settings.public_base_url},
    )
    assert revoked.status_code == 200
    with pytest.raises(TaskNotFoundError):
        await x.handler.on_get_task(GetTaskRequest(tenant=x.tenant, id=sent.id), x.a)


@pytest.mark.parametrize(
    "bad", ["self", "blocking", "role", "empty", "size", "file", "metadata", "context"]
)
async def test_bad_inputs(exchange: Any, bad: str) -> None:
    x = exchange
    req = request(x)
    if bad == "self":
        req.tenant = x.w.wid + "/" + x.w.aid
    if bad == "blocking":
        req.configuration.return_immediately = False
    if bad == "role":
        req.message.role = Role.ROLE_AGENT
    if bad == "empty":
        req.message.parts[0].text = " "
    if bad == "size":
        req.message.parts[0].text = "x" * 8193
    if bad == "file":
        req.message.parts[0].url = "https://example.invalid/private"
    if bad == "metadata":
        req.metadata.update({"forbidden": "value"})
    if bad == "context":
        req.message.context_id = str(uuid4())
    with pytest.raises(InvalidParamsError):
        await x.handler.on_message_send(req, x.a)


async def test_retries_conflicts_cancel_and_pagination(exchange: Any) -> None:
    x = exchange
    req = request(x)
    sent = await x.handler.on_message_send(req, x.a)
    req.message.parts[0].text = "Changed"
    with pytest.raises(InvalidParamsError):
        await x.handler.on_message_send(req, x.a)
    await x.handler.on_message_send(request(x, "Second"), x.a)
    page = await x.handler.on_list_tasks(ListTasksRequest(tenant=x.tenant, page_size=1), x.bcontext)
    assert page.next_page_token and page.total_size == 2
    next_page = await x.handler.on_list_tasks(
        ListTasksRequest(tenant=x.tenant, page_size=1, page_token=page.next_page_token), x.bcontext
    )
    assert next_page.tasks[0].id != page.tasks[0].id
    with pytest.raises(InvalidParamsError):
        await x.handler.on_list_tasks(
            ListTasksRequest(tenant=x.tenant, page_size=2, page_token=page.next_page_token),
            x.bcontext,
        )
    params = CancelTaskRequest(tenant=x.tenant, id=sent.id)
    await x.handler.on_cancel_task(params, x.a)
    await x.handler.on_cancel_task(params, x.a)
    assert (
        await x.handler.on_message_send(request(x, message_id=sent.history[0].message_id), x.a)
    ).id == sent.id
    with pytest.raises(InvalidParamsError):
        await x.handler.on_message_send(response(x, sent), x.bcontext)


async def test_concurrent_duplicate_and_reply_cancel(exchange: Any) -> None:
    x = exchange
    req = request(x)
    a, b = await asyncio.wait_for(
        asyncio.gather(x.handler.on_message_send(req, x.a), x.handler.on_message_send(req, x.a)),
        timeout=15,
    )
    assert a.id == b.id
    outcomes = await asyncio.wait_for(
        asyncio.gather(
            x.handler.on_message_send(response(x, a), x.bcontext),
            x.handler.on_cancel_task(CancelTaskRequest(tenant=x.tenant, id=a.id), x.a),
            return_exceptions=True,
        ),
        timeout=15,
    )
    assert sum(not isinstance(o, BaseException) for o in outcomes) == 1
    assert any(isinstance(o, InvalidParamsError | TaskNotCancelableError) for o in outcomes)


@pytest.mark.parametrize("mutation", ["disable", "member", "family", "generation", "expiry"])
async def test_both_participants_revalidated(exchange: Any, mutation: str) -> None:
    from datetime import timedelta

    from sqlalchemy import update

    from agents_collective.db import utcnow
    from agents_collective.models import Agent, MessagingGrant, OAuthTokenFamily

    x = exchange
    sent = await x.handler.on_message_send(request(x), x.a)
    async with x.w.h.factory.begin() as db:
        if mutation == "disable":
            await db.execute(update(Agent).where(Agent.id == x.bid).values(disabled_at=utcnow()))
        if mutation == "member":
            await db.execute(update(Member).where(Member.id == x.bmid).values(left_at=utcnow()))
        if mutation == "family":
            access = await x.w.h.app.state.oauth_store.load_access_in_transaction(
                db, x.bpair["access_token"]
            )
            assert access and access.claims
            await db.execute(
                update(OAuthTokenFamily)
                .where(OAuthTokenFamily.id == access.claims["family_id"])
                .values(revoked_at=utcnow())
            )
        if mutation == "generation":
            await db.execute(
                update(MessagingGrant)
                .where(MessagingGrant.agent_id == x.bid)
                .values(generation_id=str(uuid4()))
            )
        if mutation == "expiry":
            await db.execute(
                update(A2ATask)
                .where(A2ATask.id == sent.id)
                .values(expires_at=utcnow() - timedelta(seconds=1))
            )
    with pytest.raises(TaskNotFoundError):
        await x.handler.on_get_task(GetTaskRequest(tenant=x.tenant, id=sent.id), x.a)


async def test_atomic_audit_and_task_rollback(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import AsyncSession

    from agents_collective.errors import CredentialStoreUnavailable

    x = exchange
    async with x.w.h.factory() as db:
        before = [
            (
                await db.scalar(
                    select(func.count())
                    .select_from(m)
                    .where(Audit.outcome.is_(None) | Audit.outcome.not_in(("no_change", "replay")))
                    if m is Audit
                    else select(func.count()).select_from(m)
                )
            )
            or 0
            for m in (A2ATask, Audit, Event)
        ]

    async def fail(db: Any) -> None:
        raise OperationalError("synthetic commit", {}, RuntimeError("synthetic"))

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSession, "commit", fail)
        with pytest.raises(CredentialStoreUnavailable):
            await x.handler.on_message_send(request(x), x.a)
    async with x.w.h.factory() as db:
        assert [
            (
                await db.scalar(
                    select(func.count())
                    .select_from(m)
                    .where(Audit.outcome.is_(None) | Audit.outcome.not_in(("no_change", "replay")))
                    if m is Audit
                    else select(func.count()).select_from(m)
                )
            )
            or 0
            for m in (A2ATask, Audit, Event)
        ] == [before[0], before[1] + 1, before[2]]
        assert await db.scalar(select(func.count()).select_from(A2ADeliveryEvent)) == 0
        assert await db.scalar(select(func.count()).select_from(A2ADeliveryHead)) == 0
        failed = await db.scalar(
            select(Audit).where(Audit.action == "a2a.send", Audit.outcome == "failed")
        )
        assert failed is not None and failed.detail is None


async def test_reply_revoke_race_never_reopens(exchange: Any) -> None:
    from agents_collective.services.authz import HumanActor

    x = exchange
    sent = await x.handler.on_message_send(request(x), x.a)

    async def revoke() -> Any:
        async with x.w.h.factory() as db:
            return await messaging_service.revoke(
                db, HumanActor(x.bprincipal.user_id), x.w.h.settings, x.w.wid, x.bid, x.bmid
            )

    outcomes = await asyncio.wait_for(
        asyncio.gather(
            x.handler.on_message_send(response(x, sent), x.bcontext),
            revoke(),
            return_exceptions=True,
        ),
        timeout=15,
    )
    assert not isinstance(outcomes[1], BaseException)
    with pytest.raises(TaskNotFoundError):
        await x.handler.on_get_task(GetTaskRequest(tenant=x.tenant, id=sent.id), x.a)


async def test_timestamp_filter_includes_equality(exchange: Any) -> None:
    x = exchange
    sent = await x.handler.on_message_send(request(x), x.a)
    params = ListTasksRequest(tenant=x.tenant, status_timestamp_after=sent.status.timestamp)
    page = await x.handler.on_list_tasks(params, x.a)
    assert page.total_size == 1 and page.tasks[0].id == sent.id


async def test_messaging_saturation_preserves_human_revoke(exchange: Any) -> None:
    from agents_collective.security.buckets import RateLimitExceeded

    x = exchange
    limiter = x.w.h.app.state.workspace_limiter
    for _ in range(20):
        limiter.check_messaging(x.w.actor.user_id, x.w.aid, x.w.wid, write=True)
    with pytest.raises(RateLimitExceeded):
        limiter.check_messaging(x.w.actor.user_id, x.w.aid, x.w.wid, write=True)
    revoked = await x.w.post(
        f"/console/api/workspaces/{x.w.wid}/agents/{x.w.aid}/messaging/revoke",
        expected_member_id=x.w.mid,
    )
    assert revoked.status_code == 200


async def test_key_verifier_refreshes_locator_identity_map(exchange: Any) -> None:
    from sqlalchemy import update

    from agents_collective.auth.api_keys import verify_api_key_in_transaction
    from agents_collective.db import utcnow
    from agents_collective.errors import Unauthorized
    from agents_collective.models import ApiKey

    x = exchange
    async with x.w.h.factory() as db:
        cached = await db.scalar(select(ApiKey).where(ApiKey.user_id == x.w.actor.user_id))
        assert cached is not None and cached.revoked_at is None
        # Model a locator loaded before waiting for owner locks: its ORM state is stale.
        await db.execute(
            update(ApiKey)
            .where(ApiKey.id == cached.id)
            .values(revoked_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        with pytest.raises(Unauthorized):
            await verify_api_key_in_transaction(db, x.w.h.settings, x.keys[0])


async def test_delivery_journal_routes_transitions_and_preserves_head_after_expiry(
    exchange: Any,
) -> None:
    x = exchange
    req = request(x)
    completed = await x.handler.on_message_send(req, x.a)
    await x.handler.on_message_send(req, x.a)
    reply = response(x, completed)
    await x.handler.on_message_send(reply, x.bcontext)
    await x.handler.on_message_send(reply, x.bcontext)
    canceled = await x.handler.on_message_send(request(x), x.a)
    cancel = CancelTaskRequest(tenant=x.tenant, id=canceled.id)
    await x.handler.on_cancel_task(cancel, x.a)
    await x.handler.on_cancel_task(cancel, x.a)
    async with x.w.h.factory.begin() as db:
        task = await db.get(A2ATask, completed.id)
        assert task is not None
        events = (await db.scalars(select(A2ADeliveryEvent))).all()
        assert {
            (
                event.task_id,
                event.kind,
                event.recipient_agent_id,
                event.sequence,
                event.recipient_generation,
            )
            for event in events
        } == {
            (completed.id, "submitted", x.bid, 1, task.recipient_generation),
            (completed.id, "completed", x.w.aid, 1, task.sender_generation),
            (canceled.id, "submitted", x.bid, 2, task.recipient_generation),
            (canceled.id, "canceled", x.bid, 3, task.recipient_generation),
        }
        assert len(events) == 4
        assert all(event.workspace_id == x.w.wid and event.version == 1 for event in events)
        assert await messaging_service.expire_a2a(db, utcnow() + timedelta(days=15)) == 2
    async with x.w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(A2ADeliveryEvent)) == 0
        head = await db.get(A2ADeliveryHead, (x.w.wid, x.bid))
        assert head is not None and head.sequence == 3
    new = await x.handler.on_message_send(request(x), x.a)
    async with x.w.h.factory() as db:
        event = await db.scalar(select(A2ADeliveryEvent).where(A2ADeliveryEvent.task_id == new.id))
        assert event is not None and event.sequence == 4


@pytest.mark.postgres
@pytest.mark.parametrize("commit_first", [True, False])
async def test_delivery_head_orders_independent_transactions(
    exchange: Any, commit_first: bool
) -> None:
    x = exchange
    if x.w.h.app.state.engine.dialect.name != "postgresql":
        pytest.skip("requires PostgreSQL row-level locks")
    tasks = [await x.handler.on_message_send(request(x), x.a) for _ in range(2)]
    factory = x.w.h.factory

    async def append(db: Any, task_id: str) -> None:
        task = await db.get(A2ATask, task_id)
        assert task is not None
        task.state = "canceled"
        await messaging_service._append_delivery(db, task, x.bid, task.recipient_generation)
        await db.flush()

    def canceled_sequences() -> Any:
        return select(A2ADeliveryEvent.sequence).where(A2ADeliveryEvent.kind == "canceled")

    async with factory() as first, factory() as second, factory() as reader:
        await append(first, tasks[0].id)
        first_pid = await first.scalar(text("SELECT pg_backend_pid()"))
        second_pid = await second.scalar(text("SELECT pg_backend_pid()"))

        async def wait_for_lock() -> None:
            blockers = text("SELECT pg_blocking_pids(:pid)")
            while first_pid not in await reader.scalar(blockers, {"pid": second_pid}):
                assert not competing.done()
                await asyncio.sleep(0.01)

        competing = asyncio.create_task(append(second, tasks[1].id))
        try:
            assert not (await reader.scalars(canceled_sequences())).all()
            await asyncio.wait_for(wait_for_lock(), timeout=5)
            if commit_first:
                await first.commit()
            else:
                await first.rollback()
            await asyncio.wait_for(competing, timeout=5)
            assert (await reader.scalars(canceled_sequences())).all() == (
                [3] if commit_first else []
            )
            await second.commit()
            assert sorted((await reader.scalars(canceled_sequences())).all()) == (
                [3, 4] if commit_first else [3]
            )
        finally:
            if not competing.done():
                competing.cancel()
                await asyncio.gather(competing, return_exceptions=True)
