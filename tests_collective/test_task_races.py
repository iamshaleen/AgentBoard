"Independent connections and actual serialization on both synthetic " "backends."

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any, cast

import pytest
from sqlalchemy import Table, event, select, text, update

from agents_collective.db import utcnow
from agents_collective.models import ConsoleSession, OAuthTokenPair, Task, Workspace
from agents_collective.services.events import commit_with_events
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_task_mcp import call, grant
from tests_collective.test_tasks import counts, create, path


async def assert_blocked(w: Any, pending: Any, pids: set[int]) -> None:
    if w.h.app.state.engine.dialect.name == "postgresql":

        async def lock_wait() -> None:
            async with w.h.app.state.engine.connect() as conn:
                while True:
                    rows = (
                        (
                            await conn.execute(
                                text(
                                    "SELECT pid FROM pg_stat_activity "
                                    "WHERE wait_event_type = 'Lock'"
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if pids.intersection(rows):
                        return
                    await asyncio.sleep(0.01)

        await asyncio.wait_for(lock_wait(), 3)
    else:
        # gstack-timing-ok: BEGIN IMMEDIATE was observed while another writer holds its lock.
        await asyncio.sleep(0.02)
    assert not pending.done()


@pytest.mark.parametrize("identical", [True, False])
async def test_simultaneous_claim_single_attempt_and_receipt(
    agent_world: Any, identical: bool
) -> None:
    w = agent_world
    t = await create(w)
    before = await counts(w)
    ready = asyncio.Event()

    async def claim(key: str) -> Any:
        await ready.wait()
        return await w.post(path(w, t["task_id"], "claim"), idempotency_key=key)

    one = asyncio.create_task(claim("same"))
    two = asyncio.create_task(claim("same" if identical else "different"))
    ready.set()
    results = await asyncio.gather(one, two)
    assert sorted(r.status_code for r in results) == ([200, 200] if identical else [200, 409])
    if identical:
        assert results[0].json() == results[1].json()
    after = await counts(w)
    assert after[1] == before[1] + 1 and after[2] == before[2] + 1 and after[4] == before[4] + 1


@pytest.mark.parametrize("credential", ["console", "bearer"])
@pytest.mark.parametrize("mode", ["fresh", "replay", "get", "list"])
async def test_credential_expires_during_real_lock_wait(
    agent_world: Any, credential: str, mode: str
) -> None:
    w = agent_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    t = await create(w)
    tid = t["task_id"]
    if credential == "bearer":
        first = await call(w, "task_claim", task_id=tid, idempotency_key="wait", lease_seconds=60)
        assert not first.json()["result"].get("isError"), first.text
    else:
        first = await w.post(path(w, tid, "claim"), idempotency_key="wait", lease_seconds=60)
        assert first.status_code == 200
    # Only the credential crosses its deadline; the lease stays live for 60 seconds.
    deadline = utcnow() + timedelta(seconds=1)
    async with w.h.factory.begin() as db:
        if credential == "console":
            await db.execute(
                update(ConsoleSession)
                .where(ConsoleSession.user_id == w.actor.user_id)
                .values(expires_at=deadline)
            )
        else:
            await db.execute(
                update(OAuthTokenPair)
                .where(
                    OAuthTokenPair.access_hash
                    == w.h.app.state.oauth_store._hash(w.pair["access_token"])
                )
                .values(access_expires_at=deadline)
            )
    before = await counts(w)
    holder = w.h.factory()
    await holder.begin()
    await holder.scalar(select(Workspace).where(Workspace.id == w.wid).with_for_update())
    started = asyncio.Event()
    pids: set[int] = set()
    loop = asyncio.get_running_loop()
    is_pg = holder.bind.dialect.name == "postgresql"

    def observe(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if (is_pg and "ac_workspaces" in statement and "FOR UPDATE" in statement) or (
            not is_pg and statement == "BEGIN IMMEDIATE"
        ):
            if is_pg:
                pids.add(conn.connection.driver_connection.get_server_pid())
            loop.call_soon_threadsafe(started.set)

    event.listen(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)

    async def request() -> Any:
        if mode in {"get", "list"}:
            if credential == "bearer":
                return await call(w, "task_" + mode, **(dict(task_id=tid) if mode == "get" else {}))
            return await w.b.get(path(w, tid if mode == "get" else None))
        key = "wait" if mode == "replay" else "fresh"
        if credential == "bearer":
            return await call(w, "task_claim", task_id=tid, idempotency_key=key, lease_seconds=60)
        return await w.post(path(w, tid, "claim"), idempotency_key=key, lease_seconds=60)

    waiting = asyncio.create_task(request())
    try:
        await asyncio.wait_for(started.wait(), 3)
        await assert_blocked(w, waiting, pids)
        # gstack-timing-ok: intentionally hold the real DB lock across a forced credential deadline.
        await asyncio.sleep(max(0, (deadline - utcnow()).total_seconds()) + 0.05)
        assert not waiting.done()
        await holder.commit()
        result = await asyncio.wait_for(waiting, 5)
        if credential == "console":
            assert result.status_code == 401, result.text
        else:
            assert result.status_code == 401 or result.json()["result"].get("isError"), result.text
        assert "Private task canary" not in result.text
    finally:
        event.remove(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
        await holder.close()
        if not waiting.done():
            await waiting
    after = await counts(w)
    assert after[:3] == before[:3] and after[4] == before[4]


@pytest.mark.parametrize("operation", ["renew", "claim", "replay"])
async def test_post_wait_lease_clock(agent_world: Any, operation: str) -> None:
    w = agent_world
    t = await create(w)
    first = await w.post(path(w, t["task_id"], "claim"), idempotency_key="lease", lease_seconds=60)
    receipt = first.json()
    deadline = utcnow() + timedelta(seconds=0.8)
    async with w.h.factory.begin() as db:
        await db.execute(update(Task).where(Task.id == t["task_id"]).values(expires_at=deadline))
    holder = w.h.factory()
    await holder.begin()
    await holder.scalar(select(Workspace).where(Workspace.id == w.wid).with_for_update())
    entered = asyncio.Event()
    pids: set[int] = set()
    loop = asyncio.get_running_loop()

    def observe(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if statement == "BEGIN IMMEDIATE" or (
            "ac_workspaces" in statement and "FOR UPDATE" in statement
        ):
            if conn.dialect.name == "postgresql":
                pids.add(conn.connection.driver_connection.get_server_pid())
            loop.call_soon_threadsafe(entered.set)

    event.listen(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
    args = dict(idempotency_key="lease" if operation == "replay" else "after", lease_seconds=60)
    if operation == "renew":
        args["attempt_id"] = receipt["attempt_id"]
    waiting = asyncio.create_task(w.post(path(w, t["task_id"], "claim"), **args))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        await assert_blocked(w, waiting, pids)
        # gstack-timing-ok: force lease expiry while a real serialization lock is held.
        await asyncio.sleep(max(0, (deadline - utcnow()).total_seconds()) + 0.05)
        unlocked = utcnow()
        await holder.commit()
        result = await asyncio.wait_for(waiting, 5)
        if operation == "renew":
            assert result.status_code == 409 and result.json()["error"]["code"] == "stale_attempt"
        elif operation == "replay":
            assert result.status_code == 200 and result.json() == receipt
        else:
            from datetime import datetime

            assert (
                result.status_code == 200 and result.json()["attempt_id"] != receipt["attempt_id"]
            )
            assert datetime.fromisoformat(result.json()["expires_at"]) >= unlocked + timedelta(
                seconds=60
            )
    finally:
        event.remove(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
        await holder.close()
        if not waiting.done():
            await waiting


@pytest.mark.parametrize("stage", ["domain", "receipt", "audit", "event", "precommit"])
async def test_failure_rolls_back_all_success_effects(
    agent_world: Any, monkeypatch: Any, stage: str
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from agents_collective.models import Audit

    w = agent_world
    t = await create(w)
    before = await counts(w)
    statements = {
        "domain": "UPDATE ac_tasks",
        "receipt": "INSERT INTO ac_task_mutations",
        "audit": "INSERT INTO ac_audit",
        "event": "INSERT INTO ac_events",
    }
    fired = False

    def fault(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        nonlocal fired
        if not fired and stage != "precommit" and statements[stage] in statement:
            fired = True
            raise RuntimeError("synthetic atomicity failure")

    original_commit = AsyncSession.commit

    async def commit(db: Any) -> None:
        nonlocal fired
        if stage == "precommit" and not fired:
            fired = True
            raise RuntimeError("synthetic atomicity failure")
        await original_commit(db)

    event.listen(w.h.app.state.engine.sync_engine, "after_cursor_execute", fault)
    monkeypatch.setattr(AsyncSession, "commit", commit)
    try:
        with pytest.raises(RuntimeError, match="synthetic atomicity"):
            await w.post(path(w, t["task_id"], "claim"), idempotency_key="rollback")
        assert fired and await counts(w) == (*before[:3], before[3] + 1, before[4])
        async with w.h.factory() as db:
            failure = await db.scalar(
                select(Audit).where(Audit.action == "task.claim", Audit.outcome == "failed")
            )
            assert failure is not None and failure.task_id == t["task_id"]
            assert failure.detail is None
    finally:
        event.remove(w.h.app.state.engine.sync_engine, "after_cursor_execute", fault)
        monkeypatch.setattr(AsyncSession, "commit", original_commit)
    result = await w.post(path(w, t["task_id"], "claim"), idempotency_key="rollback")
    assert result.status_code == 200


@pytest.mark.parametrize(
    ("invalidation", "operation"),
    [
        (invalidation, operation)
        for invalidation in (
            "grant",
            "downgrade",
            "revoke",
            "leave",
            "disable",
            "family",
            "archive",
        )
        for operation in ("claim", "renew", "replay")
    ]
    + [
        (invalidation, operation)
        for invalidation in ("grant", "downgrade", "revoke", "archive")
        for operation in ("submit", "submit_replay")
    ],
)
@pytest.mark.parametrize("first", ["invalidation", "operation"])
async def test_invalidation_serialization_orders(
    agent_world: Any, monkeypatch: Any, invalidation: str, first: str, operation: str
) -> None:
    from agents_collective.services import (
        agent_service,
        member_service,
        task_grant_service,
        task_service,
    )
    from tests_collective.test_task_grants import delegated_workspace
    from tests_collective.test_tasks import submission

    w = agent_world
    owner = await delegated_workspace(w)
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    t = await create(w)
    args = dict(task_id=t["task_id"], idempotency_key="racing", lease_seconds=60)
    tool = "task_submit" if operation.startswith("submit") else "task_claim"
    replay = operation in {"replay", "submit_replay"}
    if operation != "claim":
        prior = await call(w, "task_claim", **args)
        assert not prior.json()["result"].get("isError"), prior.text
        attempt_id = prior.json()["result"]["structuredContent"]["attempt_id"]
        if operation == "renew":
            args.update(idempotency_key="renew", attempt_id=attempt_id)
        if tool == "task_submit":
            args = dict(task_id=t["task_id"], **submission(attempt_id))
            if replay:
                submitted = await call(w, tool, **args)
                assert not submitted.json()["result"].get("isError"), submitted.text
    before = await counts(w)
    locked, proceed = asyncio.Event(), asyncio.Event()
    task_entered = asyncio.Event()
    original_task_finish = commit_with_events
    original_member_finish = commit_with_events
    original_grant_finish = commit_with_events

    async def hold(db: Any) -> None:
        await db.flush()
        locked.set()
        await asyncio.wait_for(proceed.wait(), 5)

    async def task_finish(db: Any, drafts: Any) -> None:
        if first == "operation":
            await hold(db)
        await original_task_finish(db, drafts)

    async def member_finish(db: Any, drafts: Any) -> None:
        if first == "invalidation":
            await hold(db)
        await original_member_finish(db, drafts)

    async def grant_finish(db: Any, drafts: Any) -> None:
        if first == "invalidation":
            await hold(db)
        await original_grant_finish(db, drafts)

    monkeypatch.setattr(task_service, "commit_with_events", task_finish)
    monkeypatch.setattr(member_service, "commit_with_events", member_finish)
    monkeypatch.setattr(task_grant_service, "commit_with_events", grant_finish)

    async def invalidate() -> None:
        async with w.h.factory() as db:
            if invalidation == "grant":
                from agents_collective.auth.api_keys import require_admitted_owner
                from agents_collective.auth.sessions import verify_console_session_in_transaction

                async def fresh() -> None:
                    principal, _ = await verify_console_session_in_transaction(
                        db, w.h.settings, w.b.cookies.get("ac_session")
                    )
                    await require_admitted_owner(db, w.h.settings, principal.user_id)

                await fresh()
                await task_grant_service.revoke(
                    db,
                    w.actor,
                    w.h.settings,
                    w.wid,
                    w.aid,
                    expected_member_id=w.mid,
                    permissions=["task:write"],
                    revalidate=fresh,
                )
            elif invalidation in {"downgrade", "revoke", "leave"}:
                if invalidation == "downgrade":
                    await member_service.set_role(db, owner, w.wid, w.mid, "viewer")
                elif invalidation == "revoke":
                    await member_service.revoke(db, owner, w.wid, w.mid)
                else:
                    await member_service.leave(db, w.actor, w.wid, w.mid)
            else:
                if invalidation == "disable":
                    await agent_service.disable(db, w.actor, w.h.settings, w.aid)
                elif invalidation == "family":
                    store = w.h.app.state.oauth_store
                    found = await store._resolve(db, w.pair["access_token"], locks=True)
                    assert found is not None
                    await store._revoke(db, found[0], found[2], utcnow())
                else:
                    workspace = await db.scalar(
                        select(Workspace).where(Workspace.id == w.wid).with_for_update()
                    )
                    workspace.state = "archived"
                if first == "invalidation":
                    await hold(db)
                await db.commit()

    # Replay is read-only inside the service, so gate its real post-lock auth callback instead.
    if first == "operation" and replay:
        original_mutate = task_service._mutate

        async def gated_mutate(*pos: Any, revalidate: Any, **kw: Any) -> Any:
            checks = 0

            async def fresh() -> None:
                nonlocal checks
                await revalidate()
                checks += 1
                if checks == 2:
                    await hold(pos[0])

            return await original_mutate(*pos, revalidate=fresh, **kw)

        monkeypatch.setattr(task_service, "_mutate", gated_mutate)
    leader = asyncio.create_task(invalidate() if first == "invalidation" else call(w, tool, **args))
    await asyncio.wait_for(locked.wait(), 5)
    follower = asyncio.create_task(
        call(w, tool, **args) if first == "invalidation" else invalidate()
    )
    # Observe a real SQL statement before releasing the first transaction; no mock lock evidence.
    pids: set[int] = set()
    loop = asyncio.get_running_loop()

    def observe(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if statement == "BEGIN IMMEDIATE" or "FOR UPDATE" in statement:
            if conn.dialect.name == "postgresql":
                pids.add(conn.connection.driver_connection.get_server_pid())
            loop.call_soon_threadsafe(task_entered.set)

    event.listen(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
    try:
        await asyncio.wait_for(task_entered.wait(), 3)
        await assert_blocked(w, follower, pids)
        proceed.set()
        a, b = await asyncio.wait_for(asyncio.gather(leader, follower), 5)
        result = b if first == "invalidation" else a
        if first == "invalidation":
            assert result.status_code == 401 or result.json()["result"].get("isError"), result.text
        else:
            assert result.status_code == 200 and not result.json()["result"].get(
                "isError"
            ), result.text
    finally:
        proceed.set()
        event.remove(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
        await asyncio.gather(leader, follower, return_exceptions=True)
    denied = await call(w, tool, **args)
    assert denied.status_code == 401 or denied.json()["result"].get("isError"), denied.text
    after = await counts(w)
    delta = int(first == "operation" and not replay)
    assert after[2] == before[2] + delta
    assert after[1] == before[1] + int(first == "operation" and operation == "claim")


@pytest.mark.parametrize("credential", ["console", "bearer"])
@pytest.mark.parametrize("expired_on_retry", [False, True])
async def test_retry_reacquires_and_revalidates_credentials(
    agent_world: Any, monkeypatch: Any, credential: str, expired_on_retry: bool
) -> None:
    from sqlalchemy.exc import DBAPIError

    from agents_collective.auth import oauth_tokens, sessions

    w = agent_world
    assert (await grant(w, ["task:write"])).status_code == 200
    t = await create(w)
    deadline = utcnow() + timedelta(seconds=60)
    async with w.h.factory.begin() as db:
        if credential == "console":
            await db.execute(
                update(ConsoleSession)
                .where(ConsoleSession.user_id == w.actor.user_id)
                .values(expires_at=deadline)
            )
        else:
            await db.execute(
                update(OAuthTokenPair)
                .where(
                    OAuthTokenPair.access_hash
                    == w.h.app.state.oauth_store._hash(w.pair["access_token"])
                )
                .values(access_expires_at=deadline)
            )
    before = await counts(w)
    attempts = 0

    class Retryable(Exception):
        sqlite_errorcode = 5
        sqlstate = "40001"

    def fault(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        nonlocal attempts
        if "SELECT ac_task_mutations" in statement:
            attempts += 1
            if attempts == 1:
                if expired_on_retry:
                    monkeypatch.setattr(
                        sessions if credential == "console" else oauth_tokens,
                        "utcnow",
                        lambda: deadline + timedelta(seconds=1),
                    )
                raise DBAPIError("synthetic retry", None, Retryable())

    event.listen(w.h.app.state.engine.sync_engine, "before_cursor_execute", fault)
    try:
        if credential == "bearer":
            result = await call(w, "task_claim", task_id=t["task_id"], idempotency_key="retry")
            success = result.status_code == 200 and not result.json()["result"].get("isError")
        else:
            result = await w.post(path(w, t["task_id"], "claim"), idempotency_key="retry")
            success = result.status_code == 200
        assert success is not expired_on_retry, result.text
        assert attempts == (1 if expired_on_retry else 2)
    finally:
        event.remove(w.h.app.state.engine.sync_engine, "before_cursor_execute", fault)
    after = await counts(w)
    assert after[1] == before[1] + int(not expired_on_retry)
    assert after[2] == before[2] + int(not expired_on_retry)
    assert after[4] == before[4] + int(not expired_on_retry)


async def test_differing_payload_same_key_race(agent_world: Any) -> None:
    w = agent_world
    before = await counts(w)
    one, two = await asyncio.gather(
        w.post(path(w), title="First", idempotency_key="collision"),
        w.post(path(w), title="Second", idempotency_key="collision"),
    )
    assert sorted([one.status_code, two.status_code]) == [200, 409]
    failed = one if one.status_code == 409 else two
    assert failed.json()["error"]["code"] == "idempotency_conflict"
    after = await counts(w)
    assert after[0] == before[0] + 1 and after[2] == before[2] + 1 and after[4] == before[4] + 1


@pytest.mark.parametrize("old_operation", ["claim", "release"])
async def test_expired_attempt_cannot_race_reacquisition(
    agent_world: Any, old_operation: str
) -> None:
    w = agent_world
    t = await create(w)
    initial = (await w.post(path(w, t["task_id"], "claim"), idempotency_key="initial")).json()
    async with w.h.factory.begin() as db:
        await db.execute(
            update(Task)
            .where(Task.id == t["task_id"])
            .values(expires_at=utcnow() - timedelta(seconds=1))
        )
    old, new = await asyncio.gather(
        w.post(
            path(w, t["task_id"], old_operation),
            attempt_id=initial["attempt_id"],
            idempotency_key="old",
        ),
        w.post(path(w, t["task_id"], "claim"), idempotency_key="new"),
    )
    assert old.status_code == 409 and old.json()["error"]["code"] == "stale_attempt"
    assert new.status_code == 200 and new.json()["attempt_id"] != initial["attempt_id"]


async def test_renew_release_contention_closes_once(agent_world: Any) -> None:
    from agents_collective.models import TaskAttempt

    w = agent_world
    t = await create(w)
    initial = (await w.post(path(w, t["task_id"], "claim"), idempotency_key="initial")).json()
    renewed, released = await asyncio.gather(
        w.post(
            path(w, t["task_id"], "claim"),
            attempt_id=initial["attempt_id"],
            idempotency_key="renew",
        ),
        w.post(
            path(w, t["task_id"], "release"),
            attempt_id=initial["attempt_id"],
            idempotency_key="release",
        ),
    )
    assert renewed.status_code in (200, 409) and released.status_code == 200
    async with w.h.factory() as db:
        attempt = await db.get(TaskAttempt, initial["attempt_id"])
        task = await db.get(Task, t["task_id"])
        assert attempt.end_reason == "released" and attempt.ended_at is not None
        assert task.state == "open" and task.attempt_id is None


async def test_budget_admission_race_cannot_exceed_receipt_cap(agent_world: Any) -> None:
    from uuid import uuid4

    from sqlalchemy import func, insert

    from agents_collective.models import TaskMutation

    w = agent_world
    a, b = await create(w), await create(w)
    async with w.h.factory() as db:
        prior = await db.scalar(select(TaskMutation))
        template = {c.name: getattr(prior, c.name) for c in TaskMutation.__table__.columns}
    async with w.h.factory.begin() as db:
        await db.execute(
            insert(TaskMutation),
            [
                dict(template, id=str(uuid4()), idempotency_key=f"race-budget-{i}")
                for i in range(9995)
            ],
        )
    one, two = await asyncio.gather(
        w.post(path(w, a["task_id"], "claim"), idempotency_key="a"),
        w.post(path(w, b["task_id"], "claim"), idempotency_key="b"),
    )
    assert sorted([one.status_code, two.status_code]) == [200, 409]
    failed = one if one.status_code == 409 else two
    assert failed.json()["error"]["code"] == "quota_exceeded"
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(TaskMutation)) == 9998


async def test_concurrent_task_grant_cap_admission(agent_world: Any, monkeypatch: Any) -> None:
    from sqlalchemy import func

    from agents_collective.models import AgentTaskGrant, Audit, Event
    from agents_collective.services import task_grant_service
    from tests_collective.test_task_grants import delegated_workspace

    w = agent_world
    for _ in range(9):
        await delegated_workspace(w)
        assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    candidates = []
    for _ in range(2):
        await delegated_workspace(w)
        candidates.append((w.wid, w.mid))
    locked, proceed, entered = asyncio.Event(), asyncio.Event(), asyncio.Event()
    original_finish = commit_with_events

    async def hold_last_slot(db: Any, drafts: Any) -> None:
        if drafts[0].workspace_id == candidates[0][0]:
            await db.flush()
            locked.set()
            await asyncio.wait_for(proceed.wait(), 5)
        await original_finish(db, drafts)

    monkeypatch.setattr(task_grant_service, "commit_with_events", hold_last_slot)

    async def admit(candidate: tuple[str, str]) -> Any:
        wid, mid = candidate
        return await w.post(
            f"/console/api/workspaces/{wid}/agents/{w.aid}/tasks/grant",
            expected_member_id=mid,
            permissions=["task:read", "task:write"],
        )

    leader = asyncio.create_task(admit(candidates[0]))
    await asyncio.wait_for(locked.wait(), 5)
    pids: set[int] = set()
    loop = asyncio.get_running_loop()

    def observe(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if statement == "BEGIN IMMEDIATE" or "FOR UPDATE" in statement:
            if conn.dialect.name == "postgresql":
                pids.add(conn.connection.driver_connection.get_server_pid())
            loop.call_soon_threadsafe(entered.set)

    event.listen(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
    follower = asyncio.create_task(admit(candidates[1]))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        await assert_blocked(w, follower, pids)
        proceed.set()
        one, two = await asyncio.wait_for(asyncio.gather(leader, follower), 5)
        assert one.status_code == 200 and one.json()["changed"] is True, one.text
        assert two.status_code == 409 and two.json()["error"]["code"] == "quota_exceeded", two.text
    finally:
        proceed.set()
        event.remove(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
        await asyncio.gather(leader, follower, return_exceptions=True)
    async with w.h.factory() as db:
        assert (
            await db.scalar(
                select(func.count(func.distinct(AgentTaskGrant.workspace_id))).where(
                    AgentTaskGrant.agent_id == w.aid
                )
            )
            == 10
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AgentTaskGrant)
                .where(AgentTaskGrant.agent_id == w.aid)
            )
            == 20
        )
        assert not (
            await db.scalars(
                select(AgentTaskGrant).where(
                    AgentTaskGrant.agent_id == w.aid,
                    AgentTaskGrant.workspace_id == candidates[1][0],
                )
            )
        ).all()
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(Audit.action == "agent.task_granted", Audit.target == w.aid)
            )
            == 10
        )
        assert (
            await db.scalar(
                select(func.count()).select_from(Event).where(Event.kind == "agent.task_granted")
            )
            == 10
        )


@pytest.mark.parametrize("scenario", ["create", "lazy_expiry"])
@pytest.mark.parametrize("stage", ["domain", "receipt", "audit", "event", "precommit"])
async def test_create_and_lazy_expiry_failure_rollback(
    agent_world: Any, monkeypatch: Any, scenario: str, stage: str
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from agents_collective.models import Audit, Event, TaskAttempt, TaskMutation

    w = agent_world
    tid, old_attempt = None, None
    if scenario == "lazy_expiry":
        task = await create(w)
        tid = task["task_id"]
        claimed = await w.post(path(w, tid, "claim"), idempotency_key="initial")
        assert claimed.status_code == 200, claimed.text
        old_attempt = claimed.json()["attempt_id"]
        async with w.h.factory.begin() as db:
            await db.execute(
                update(Task)
                .where(Task.id == tid)
                .values(expires_at=utcnow() - timedelta(seconds=1))
            )

    async def snapshot() -> list[Any]:
        async with w.h.factory() as db:
            tables = [
                cast(Table, model.__table__)
                for model in (Task, TaskAttempt, TaskMutation, Audit, Event)
            ]
            return [
                list(
                    (
                        await db.execute(select(table).order_by(*table.primary_key.columns))
                    ).mappings()
                )
                for table in tables
            ]

    before = await snapshot()
    before_counts = await counts(w)
    statements = {
        "domain": "INSERT INTO ac_tasks" if scenario == "create" else "UPDATE ac_tasks",
        "receipt": "INSERT INTO ac_task_mutations",
        "audit": "INSERT INTO ac_audit",
        "event": "INSERT INTO ac_events",
    }
    fired = False

    def fault(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        nonlocal fired
        if not fired and stage != "precommit" and statements[stage] in statement:
            fired = True
            raise RuntimeError("synthetic create/expiry rollback")

    original_commit = AsyncSession.commit

    async def commit(db: Any) -> None:
        nonlocal fired
        if stage == "precommit" and not fired:
            fired = True
            raise RuntimeError("synthetic create/expiry rollback")
        await original_commit(db)

    async def mutate() -> Any:
        if scenario == "create":
            return await w.post(
                path(w), title="Rollback creation", idempotency_key="rollback-create"
            )
        return await w.post(path(w, tid, "claim"), idempotency_key="rollback-expiry")

    event.listen(w.h.app.state.engine.sync_engine, "after_cursor_execute", fault)
    monkeypatch.setattr(AsyncSession, "commit", commit)
    try:
        with pytest.raises(RuntimeError, match="synthetic create/expiry rollback"):
            await mutate()
        after_failure = await snapshot()
        assert fired and after_failure[:3] == before[:3] and after_failure[4] == before[4]
        audit_before = {row["id"]: row for row in before[3]}
        audit_after = {row["id"]: row for row in after_failure[3]}
        assert all(audit_after[key] == row for key, row in audit_before.items())
        [failure] = [row for key, row in audit_after.items() if key not in audit_before]
        assert failure["outcome"] == "failed" and failure["detail"] is None
        assert failure["action"] == ("task.create" if scenario == "create" else "task.claim")
        assert failure["task_id"] == tid
        assert await counts(w) == (*before_counts[:3], before_counts[3] + 1, before_counts[4])
    finally:
        event.remove(w.h.app.state.engine.sync_engine, "after_cursor_execute", fault)
        monkeypatch.setattr(AsyncSession, "commit", original_commit)
    # The same key must still execute once; failed creation must release both budget units.
    result = await mutate()
    assert result.status_code == 200, result.text
    after_counts = await counts(w)
    if scenario == "create":
        assert after_counts[0] == before_counts[0] + 1
        assert after_counts[1] == before_counts[1]
        assert after_counts[0] + after_counts[2] == before_counts[0] + before_counts[2] + 2
    else:
        assert result.json()["attempt_id"] != old_attempt
        assert after_counts[0] == before_counts[0] and after_counts[1] == before_counts[1] + 1
        async with w.h.factory() as db:
            old = await db.get(TaskAttempt, old_attempt)
            new = await db.get(TaskAttempt, result.json()["attempt_id"])
            assert old.end_reason == "expired" and old.ended_at is not None
            assert new.end_reason is None and new.ended_at is None
    assert after_counts[2:] == (
        before_counts[2] + 1,
        before_counts[3] + 2,
        before_counts[4] + 1,
    )
    repeated = await mutate()
    assert repeated.status_code == 200 and repeated.json() == result.json()
    assert await counts(w) == after_counts


@pytest.mark.parametrize("competition", ["identical", "different", "cancel", "renew"])
async def test_submit_race_exact_history(agent_world: Any, competition: str) -> None:
    from agents_collective.errors import IdempotencyConflict, StaleAttempt, TaskStateInvalid
    from agents_collective.models import ArtifactVersion, TaskAttempt
    from tests_collective.test_tasks import result_claim, result_service, submission

    w = agent_world
    tid = (await create(w))["task_id"]
    claim = await result_claim(w, tid)
    args = submission(claim["attempt_id"])
    operation, rival = {
        "identical": ("submit", args),
        "different": ("submit", args | {"result": "Other result"}),
        "cancel": ("cancel", {"idempotency_key": "racing-cancel"}),
        "renew": ("claim", {"idempotency_key": "racing-renew", "attempt_id": claim["attempt_id"]}),
    }[competition]
    before = await counts(w)
    outcomes: tuple[dict[str, Any] | BaseException, ...] = await asyncio.gather(
        result_service(w, w.actor, "submit", tid, **args),
        result_service(w, w.actor, operation, tid, **rival),
        return_exceptions=True,
    )
    first, second = outcomes
    if competition == "identical":
        assert isinstance(first, dict) and first == second
    elif competition == "different":
        assert sum(isinstance(v, dict) for v in (first, second)) == 1
        assert sum(isinstance(v, IdempotencyConflict) for v in (first, second)) == 1
    elif competition == "cancel":
        assert isinstance(second, dict) and second["state"] == "cancelled"
        assert isinstance(first, dict | TaskStateInvalid | StaleAttempt)
    else:
        assert isinstance(first, dict) and first["state"] == "submitted"
        assert isinstance(second, dict | TaskStateInvalid)
    after = await counts(w)
    committed = len({v["version"] for v in (first, second) if isinstance(v, dict)})
    assert after[2:] == tuple(n + committed for n in before[2:])
    async with w.h.factory() as db:
        artifacts = (await db.scalars(select(ArtifactVersion))).all()
        task = await db.get(Task, tid)
        attempt = await db.get(TaskAttempt, claim["attempt_id"])
        assert len(artifacts) == int(task.latest_version_no == 1)
        assert attempt.end_reason == ("submitted" if artifacts else "cancelled")


@pytest.mark.parametrize("identical", [True, False])
async def test_concurrent_reviews_one_decision(agent_world: Any, identical: bool) -> None:
    from agents_collective.errors import IdempotencyConflict
    from agents_collective.models import Review
    from tests_collective.test_tasks import (
        decision,
        result_actor,
        result_claim,
        result_service,
        submission,
    )

    w = agent_world
    peer = await result_actor(w)
    tid = (await create(w))["task_id"]
    claim = await result_claim(w, tid)
    await result_service(w, w.actor, "submit", tid, **submission(claim["attempt_id"]))
    args = decision()
    rival = args if identical else args | {"decision": "reject"}
    before = await counts(w)
    outcomes: tuple[dict[str, Any] | BaseException, ...] = await asyncio.gather(
        result_service(w, peer, "review", tid, **args),
        result_service(w, peer, "review", tid, **rival),
        return_exceptions=True,
    )
    first, second = outcomes
    if identical:
        assert isinstance(first, dict) and first == second
    else:
        assert sum(isinstance(v, dict) for v in (first, second)) == 1
        assert sum(isinstance(v, IdempotencyConflict) for v in (first, second)) == 1
    assert (await counts(w))[2:] == tuple(n + 1 for n in before[2:])
    async with w.h.factory() as db:
        reviews = (await db.scalars(select(Review))).all()
        assert len(reviews) == 1
        task = await db.get(Task, tid)
        assert task.state == {"approve": "accepted", "reject": "rejected"}[reviews[0].decision]


async def test_review_rechecks_brief_after_workspace_lock(agent_world: Any) -> None:
    from agents_collective.errors import BriefVersionConflict
    from tests_collective.test_tasks import (
        decision,
        result_actor,
        result_claim,
        result_service,
        submission,
    )

    w = agent_world
    peer = await result_actor(w)
    tid = (await create(w))["task_id"]
    claim = await result_claim(w, tid)
    await result_service(w, w.actor, "submit", tid, **submission(claim["attempt_id"]))
    before = await counts(w)
    waiting = None
    entered = asyncio.Event()
    pids: set[int] = set()
    loop = asyncio.get_running_loop()

    def observe(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if statement == "BEGIN IMMEDIATE" or (
            "ac_workspaces" in statement and "FOR UPDATE" in statement
        ):
            if conn.dialect.name == "postgresql":
                pids.add(conn.connection.driver_connection.get_server_pid())
            loop.call_soon_threadsafe(entered.set)

    async with w.h.factory() as holder:
        await holder.execute(update(Workspace).where(Workspace.id == w.wid).values(brief_version=2))
        event.listen(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
        try:
            waiting = asyncio.create_task(result_service(w, peer, "review", tid, **decision()))
            await asyncio.wait_for(entered.wait(), 3)
            await assert_blocked(w, waiting, pids)
            await holder.commit()
            with pytest.raises(BriefVersionConflict):
                await asyncio.wait_for(waiting, 5)
        finally:
            event.remove(w.h.app.state.engine.sync_engine, "before_cursor_execute", observe)
            if waiting is not None and not waiting.done():
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
    assert await counts(w) == before


@pytest.mark.parametrize("operation", ["submit", "review"])
async def test_result_precommit_rollback_is_atomic(
    agent_world: Any, monkeypatch: Any, operation: str
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from agents_collective.models import (
        ArtifactVersion,
        Audit,
        Event,
        Review,
        TaskAttempt,
        TaskMutation,
    )
    from tests_collective.test_tasks import (
        decision,
        result_actor,
        result_claim,
        result_service,
        submission,
    )

    w = agent_world
    peer = await result_actor(w)
    tid = (await create(w))["task_id"]
    claim = await result_claim(w, tid)
    args = submission(claim["attempt_id"])
    actor = w.actor
    if operation == "review":
        await result_service(w, w.actor, "submit", tid, **args)
        actor, args = peer, decision()

    async def snapshot() -> list[Any]:
        async with w.h.factory() as db:
            tables = [
                cast(Table, model.__table__)
                for model in (
                    Task,
                    TaskAttempt,
                    ArtifactVersion,
                    Review,
                    TaskMutation,
                    Audit,
                    Event,
                )
            ]
            return [
                (await db.execute(select(table).order_by(*table.primary_key.columns))).all()
                for table in tables
            ]

    before = await snapshot()

    async def fail(_: Any) -> None:
        raise RuntimeError("synthetic result precommit failure")

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSession, "commit", fail)
        with pytest.raises(RuntimeError, match="synthetic result precommit failure"):
            await result_service(w, actor, operation, tid, **args)
    assert await snapshot() == before
    success = await result_service(w, actor, operation, tid, **args)
    assert success == await result_service(w, actor, operation, tid, **args)
