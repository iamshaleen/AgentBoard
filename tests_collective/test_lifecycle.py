"""Owner-only console retirement and durable transactional effects."""

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from agents_collective.models import Agent, Audit, DeletionReceipt, Event, Member, Task, TaskAttempt
from agents_collective.services import lifecycle_service
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401
from tests_collective.test_task_mcp import call, grant
from tests_collective.test_tasks import create, path


async def test_task_and_workspace_retirement(agent_world: Any) -> None:
    w = agent_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    agent_created = await call(
        w, "task_create", title="Agent-created", idempotency_key="agent-owned"
    )
    tid = agent_created.json()["result"]["structuredContent"]["task_id"]
    other = await create(w, title="Retired with workspace")
    claim = await w.post(path(w, tid, "claim"), idempotency_key="live-claim")
    assert claim.status_code == 200
    attempt_id = claim.json()["attempt_id"]
    route = f"/console/workspaces/{w.wid}/tasks/{tid}/delete"
    deleted = await w.post(route, confirmed=True, idempotency_key="delete-task")
    assert deleted.status_code == 303, deleted.text
    assert (await w.post(route, confirmed=True, idempotency_key="delete-task")).status_code == 303
    conflict = await w.post(
        f"/console/workspaces/{w.wid}/tasks/{other['task_id']}/delete",
        confirmed=True,
        idempotency_key="delete-task",
    )
    assert (
        conflict.status_code == 409 and conflict.json()["error"]["code"] == "idempotency_conflict"
    )
    assert (await w.b.get(path(w, tid))).status_code == 404
    assert (await w.post(path(w, tid, "claim"), idempotency_key="late-claim")).status_code == 404
    history = await w.b.get(deleted.headers["location"])
    assert history.status_code == 200 and "task.deleted" in history.text
    assert "late-claim" not in history.text
    retired = await w.post(
        f"/console/workspaces/{w.wid}/delete", confirmed=True, idempotency_key="delete-workspace"
    )
    assert retired.status_code == 303, retired.text
    assert (await w.b.get(retired.headers["location"])).status_code == 200
    assert (await w.b.get(f"/console/workspaces/{w.wid}")).status_code == 404
    async with w.h.factory() as db:
        task = await db.get(Task, tid)
        assert task.owner_user_id == w.actor.user_id and task.deleted_at is not None
        assert task.attempt_id is None and task.state == "cancelled"
        assert (await db.get(Task, other["task_id"])).deleted_at is not None
        assert (await db.get(TaskAttempt, attempt_id)).end_reason == "cancelled"
        assert await db.scalar(select(func.count()).select_from(DeletionReceipt)) == 2
        assert await db.scalar(select(func.count()).where(Event.kind == "task.deleted")) == 1


async def test_agent_retirement_revokes_family_and_private_outbox(agent_world: Any) -> None:
    w = agent_world
    response = await w.post(
        f"/console/agents/{w.aid}/delete", confirmed=True, idempotency_key="delete-agent"
    )
    assert response.status_code == 303, response.text
    assert await w.h.app.state.oauth_store.load_access(w.pair["access_token"]) is None
    assert w.aid not in (await w.b.get("/console/api/agents")).text
    async with w.h.factory() as db:
        agent = await db.get(Agent, w.aid)
        assert agent.disabled_at is not None and agent.deleted_at is not None
        event = await db.scalar(select(Event).where(Event.kind == "agent.deleted"))
        assert event.workspace_id is None and event.recipient_user_id == w.actor.user_id
        assert event.audience == "owner"


async def test_failed_outbox_rolls_back_but_records_failure(
    agent_world: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agents_collective.errors import CredentialStoreUnavailable

    w = agent_world
    task = await create(w)

    async def fail(*args: Any) -> None:
        raise CredentialStoreUnavailable()

    monkeypatch.setattr(lifecycle_service, "commit_with_events", fail)
    response = await w.post(
        f"/console/workspaces/{w.wid}/tasks/{task['task_id']}/delete",
        confirmed=True,
        idempotency_key="rollback",
    )
    assert response.status_code == 503, response.text
    async with w.h.factory() as db:
        assert (await db.get(Task, task["task_id"])).deleted_at is None
        assert await db.scalar(select(func.count()).select_from(DeletionReceipt)) == 0
        audit = await db.scalar(select(Audit).where(Audit.action == "task.deleted"))
        assert audit.outcome == "failed"
        assert audit.task_id == task["task_id"]


async def test_workspace_owner_cannot_delete_peers_task(agent_world: Any) -> None:
    from agents_collective.db import utcnow
    from agents_collective.models import User

    w = agent_world
    peer, mid, tid = (str(uuid4()) for _ in range(3))
    async with w.h.factory.begin() as db:
        db.add(User(id=peer, display_name="Peer"))
        await db.flush()
        db.add(Member(id=mid, workspace_id=w.wid, user_id=peer, role="member"))
        await db.flush()
        db.add(
            Task(
                id=tid,
                workspace_id=w.wid,
                owner_user_id=peer,
                creator_member_id=mid,
                title="Private text",
                description="",
                state="open",
                version=1,
                brief_version=1,
                lease_seconds=60,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    denial = await w.post(
        f"/console/workspaces/{w.wid}/tasks/{tid}/delete",
        confirmed=True,
        idempotency_key="non-owner",
    )
    assert denial.status_code == 403 and peer not in denial.text
    history = await w.b.get(f"/console/workspaces/{w.wid}/history")
    assert history.status_code == 200 and "task.deleted" not in history.text
    async with w.h.factory() as db:
        record = await db.scalar(select(Audit).where(Audit.action == "task.deleted"))
        assert record.outcome == "denied" and record.detail is None
        assert (await db.get(Task, tid)).deleted_at is None


async def test_agent_retirement_preserves_human_reclaim(agent_world: Any) -> None:
    from agents_collective.errors import ClaimConflict
    from tests_collective.test_tasks import (
        decision,
        result_actor,
        result_claim,
        result_service,
        submission,
    )

    w = agent_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    reviewer = await result_actor(w)
    task = await create(w)
    tid = task["task_id"]
    first = await result_claim(w, tid, w.agent)
    await result_service(w, w.agent, "submit", tid, **submission(first["attempt_id"]))
    await result_service(w, reviewer, "review", tid, **decision(decision="request_changes"))
    reclaimed = await result_claim(w, tid, w.agent)
    async with w.h.factory() as db:
        row = await db.get(Task, tid)
        reservation = (row.reclaim_member_id, row.reclaim_until)
    response = await w.post(
        f"/console/agents/{w.aid}/delete", confirmed=True, idempotency_key="agent-reclaim"
    )
    assert response.status_code == 303, response.text
    async with w.h.factory() as db:
        row = await db.get(Task, tid)
        assert row.state == "changes_requested" and row.attempt_id is None
        assert (row.reclaim_member_id, row.reclaim_until) == reservation
        attempt = await db.get(TaskAttempt, reclaimed["attempt_id"])
        assert attempt.end_reason == "released" and attempt.ended_at is not None
    with pytest.raises(ClaimConflict):
        await result_claim(w, tid, reviewer)
    human = await result_claim(w, tid)
    assert human["attempt_id"] != reclaimed["attempt_id"]
    denied = await call(w, "task_claim", task_id=tid, idempotency_key="stale", lease_seconds=60)
    assert denied.status_code == 401 or denied.json()["result"]["isError"]


@pytest.mark.parametrize("first", ["sweep", "delete"])
async def test_postgres_admission_serializes_agent_delete_and_sweep(
    agent_world: Any,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
) -> None:
    import asyncio
    from datetime import timedelta

    from sqlalchemy import update

    from agents_collective.api import operations
    from agents_collective.auth import oauth_tokens
    from agents_collective.auth.sessions import _lock_admission
    from agents_collective.db import utcnow
    from agents_collective.models import OAuthTokenFamily

    w = agent_world
    async with w.h.factory.begin() as db:
        if db.bind.dialect.name != "postgresql":
            pytest.skip("PostgreSQL row locks required")
        now = utcnow()
        await db.execute(
            update(OAuthTokenFamily)
            .where(OAuthTokenFamily.id == w.family)
            .values(
                created_at=now - timedelta(seconds=3),
                refresh_expires_at=now - timedelta(seconds=2),
                retention_expires_at=now - timedelta(seconds=1),
            )
        )
    acquired = {name: asyncio.Event() for name in ("sweep", "delete")}
    entered = {name: asyncio.Event() for name in acquired}
    release = asyncio.Event()

    async def lock(db: Any, name: str) -> None:
        entered[name].set()
        await _lock_admission(db)
        acquired[name].set()
        if name == first:
            await release.wait()

    async def lock_for_delete(db: Any) -> None:
        await lock(db, "delete")

    async def lock_for_sweep(db: Any) -> None:
        await lock(db, "sweep")

    monkeypatch.setattr(operations, "_lock_admission", lock_for_delete)
    monkeypatch.setattr(oauth_tokens, "_lock_admission", lock_for_sweep)
    actions = {
        "delete": lambda: w.post(
            f"/console/agents/{w.aid}/delete", confirmed=True, idempotency_key="delete-sweep"
        ),
        "sweep": w.h.app.state.oauth_store.sweep,
    }
    second = "delete" if first == "sweep" else "sweep"
    async with asyncio.timeout(12), asyncio.TaskGroup() as group:
        initial = group.create_task(actions[first]())
        await acquired[first].wait()
        follower = group.create_task(actions[second]())
        await entered[second].wait()
        assert not acquired[second].is_set()
        release.set()
    deleted = initial.result() if first == "delete" else follower.result()
    assert deleted.status_code == 303, deleted.text
    async with w.h.factory() as db:
        assert await db.get(OAuthTokenFamily, w.family) is None
        assert (await db.get(Agent, w.aid)).deleted_at is not None
        assert await db.scalar(select(func.count()).where(Event.kind == "agent.deleted")) == 1
        assert await db.scalar(select(func.count()).where(Audit.action == "agent.deleted")) == 1
        assert await db.scalar(select(func.count()).select_from(DeletionReceipt)) == 1


async def test_concurrent_delete_and_submit_have_one_serial_outcome(agent_world: Any) -> None:
    import asyncio

    from agents_collective.models import ArtifactVersion
    from tests_collective.test_tasks import submission

    w = agent_world
    task = await create(w)
    tid = task["task_id"]
    claim = await w.post(path(w, tid, "claim"), idempotency_key="submit-race-claim")
    aid = claim.json()["attempt_id"]
    ready = asyncio.Event()

    async def retire() -> Any:
        await ready.wait()
        return await w.post(
            f"/console/workspaces/{w.wid}/tasks/{tid}/delete",
            confirmed=True,
            idempotency_key="delete-submit-race",
        )

    async def submit() -> Any:
        await ready.wait()
        return await w.post(path(w, tid, "submit"), **submission(aid))

    async with asyncio.timeout(12), asyncio.TaskGroup() as group:
        deletion = group.create_task(retire())
        result = group.create_task(submit())
        ready.set()
    assert deletion.result().status_code == 303
    assert result.result().status_code in {200, 404}
    async with w.h.factory() as db:
        row = await db.get(Task, tid)
        attempt = await db.get(TaskAttempt, aid)
        assert row.deleted_at is not None and row.attempt_id is None
        count = await db.scalar(select(func.count()).where(ArtifactVersion.task_id == tid))
        if result.result().status_code == 200:
            assert count == 1 and attempt.end_reason == "submitted" and row.state == "submitted"
        else:
            assert count == 0 and attempt.end_reason == "cancelled" and row.state == "cancelled"


@pytest.mark.parametrize("transport", ["console", "mcp"])
async def test_create_replay_cannot_read_retired_task(agent_world: Any, transport: str) -> None:
    from agents_collective.models import TaskMutation

    w = agent_world
    if transport == "mcp":
        assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    payload = {"title": "Retired replay", "idempotency_key": "retired-create"}

    async def make(**fields: Any) -> Any:
        if transport == "console":
            return await w.post(path(w), **fields)
        return await call(w, "task_create", **fields)

    def receipt(response: Any) -> dict[str, Any]:
        data = response.json()
        return data if transport == "console" else data["result"]["structuredContent"]

    original = receipt(await make(**payload))
    assert receipt(await make(**payload)) == original
    tid = original["task_id"]
    route = f"/console/workspaces/{w.wid}/tasks/{tid}/delete"
    for key in ("retire-replay", "retire-replay", "different-delete-key"):
        assert (await w.post(route, confirmed=True, idempotency_key=key)).status_code == 303
    for inputs in (payload, payload | {"title": "Changed retry"}):
        result = await make(**inputs)
        if transport == "console":
            assert (
                result.status_code == 404
                and result.json()["error"]["code"] == "workspace_not_found"
            )
        else:
            assert result.json()["result"]["isError"]
        assert tid not in result.text
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(Task)) == 1
        assert await db.scalar(select(func.count()).select_from(TaskMutation)) == 1
        assert await db.scalar(select(func.count()).where(Event.kind == "task.deleted")) == 1
        outcomes = await db.scalars(select(Audit.outcome).where(Audit.action == "task.deleted"))
        assert sorted(outcomes) == ["no_change", "replay", "success"]
        failed = await db.scalar(select(func.count()).where(Audit.outcome == "denied"))
        assert failed >= 2


async def _controlled_pg_pair(
    w: Any,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
    actions: dict[str, Any],
    gates: list[tuple[Any, str]],
) -> dict[str, Any]:
    import asyncio

    from sqlalchemy import event

    from tests_collective.test_task_races import assert_blocked

    engine = w.h.app.state.engine
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL row locks required")
    acquired, release, entered = asyncio.Event(), asyncio.Event(), asyncio.Event()
    loop = asyncio.get_running_loop()
    pids: set[int] = set()

    def observe(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        if "FOR UPDATE" in statement:
            pids.add(conn.connection.driver_connection.get_server_pid())
            loop.call_soon_threadsafe(entered.set)

    def gate(original: Any) -> Any:
        async def gated(*args: Any, **kwargs: Any) -> Any:
            if asyncio.current_task().get_name() == "m1-leader":
                acquired.set()
                await release.wait()
            return await original(*args, **kwargs)

        return gated

    with monkeypatch.context() as patch:
        for module, name in gates:
            patch.setattr(module, name, gate(getattr(module, name)))
        leader = asyncio.create_task(actions[first](), name="m1-leader")
        follower = None
        try:
            await asyncio.wait_for(acquired.wait(), 8)
            second = next(name for name in actions if name != first)
            event.listen(engine.sync_engine, "before_cursor_execute", observe)
            follower = asyncio.create_task(actions[second](), name="m1-follower")
            await asyncio.wait_for(entered.wait(), 5)
            await assert_blocked(w, follower, pids)
            release.set()
            a, b = await asyncio.wait_for(
                asyncio.gather(leader, follower, return_exceptions=True), 10
            )
            return {first: a, second: b}
        finally:
            release.set()
            if event.contains(engine.sync_engine, "before_cursor_execute", observe):
                event.remove(engine.sync_engine, "before_cursor_execute", observe)
            pending = [task for task in (leader, follower) if task is not None and not task.done()]
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)


@pytest.mark.parametrize("first", ["delete", "compete"])
@pytest.mark.parametrize("competition", ["workspace_grant", "task_grant", "rotation", "redemption"])
async def test_postgres_delete_serializes_competing_action(  # noqa: PLR0912, PLR0915
    agent_world: Any,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
    competition: str,
) -> None:
    from mcp.server.auth.provider import TokenError

    from agents_collective.auth.oauth_tokens import OAuthTokenStore
    from agents_collective.models import AgentTaskGrant, AgentWorkspace, Invite, InviteRedemption
    from agents_collective.services import agent_service, invite_service, task_grant_service
    from tests_collective.test_agents import grant as workspace_grant
    from tests_collective.test_invites import _invite, _preview, _user

    w = agent_world
    if w.h.app.state.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL row locks required")
    gates: list[tuple[Any, str]] = [(lifecycle_service, "commit_with_events")]
    store = w.h.app.state.oauth_store
    if competition == "redemption":
        invited = await _user(w.h.factory, w.h.settings)
        invite = await _invite(w.h.factory, w.h.settings, w.actor.user_id, w.wid, max_uses=2)
        from types import SimpleNamespace

        import httpx

        from agents_collective.auth.sessions import (
            _join_pending,
            create_pending,
            issue_session,
            selection_from_session,
            stage_anonymous_join,
            stage_session_join,
            verify_console_session_in_transaction,
        )
        from agents_collective.errors import Unauthorized
        from agents_collective.models import JoinPending, Workspace
        from agents_collective.security import rate_limit
        from tests_collective.test_isolation_matrix import _policy_snapshot

        now = rate_limit.time.monotonic()
        monkeypatch.setattr(rate_limit, "time", SimpleNamespace(monotonic=lambda: now))

        # Each request locks its own ConsoleSession then User. The shared
        # Workspace serializes invite/member work and retirement cleanup.
        # The event-tail lock is acquired last, inside the shared commit path.
        handle = await stage_anonymous_join(
            w.h.factory, w.h.settings, invite["link"].rsplit("/", 1)[1]
        )
        async with w.h.factory.begin() as db:
            pending_id = (await _join_pending(db, w.h.settings, handle)).id

        principal = await issue_session(w.h.factory, w.h.settings, invited)
        async with w.h.factory.begin() as db:
            verified, session = await verify_console_session_in_transaction(
                db,
                w.h.settings,
                principal.credential,
            )
            await stage_session_join(db, w.h.settings, verified, session, raw_code=invite["code"])
            selection = selection_from_session(w.h.settings, verified, session)
        _, tag = await _preview(w.h.factory, w.h.settings, invited, selection)

        async def redeem(*, verify_denial: bool = False) -> Any:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=w.h.app),
                base_url=w.h.settings.public_base_url,
            ) as client:
                client.cookies.set("ac_session", principal.credential)
                if verify_denial:
                    assert (await client.get("/join")).status_code == 404
                    assert (await client.get(f"/console/api/workspaces/{w.wid}")).status_code == 404
                return await client.post(
                    "/join/accept",
                    json={"csrf_token": principal.csrf_token, "confirmation": tag},
                    headers={"Origin": w.h.settings.public_base_url},
                )

        gates.append((invite_service, "commit_with_events"))
        actions = {
            "delete": lambda: w.post(
                f"/console/workspaces/{w.wid}/delete",
                confirmed=True,
                idempotency_key="delete-race",
            ),
            "compete": redeem,
        }
    else:
        actions = {
            "delete": lambda: w.post(
                f"/console/agents/{w.aid}/delete",
                confirmed=True,
                idempotency_key="delete-race",
            )
        }
        if competition == "rotation":
            async with w.h.factory() as db:
                from agents_collective.models import OAuthTokenFamily

                client_id = (await db.get(OAuthTokenFamily, w.family)).client_id
            # Rotation already holds admission and the family locks when issuing.
            gates.append((store, "_record_issuance"))
            assert isinstance(store, OAuthTokenStore)
            actions["compete"] = lambda: store.rotate_refresh(
                w.pair["refresh_token"],
                client_id,
                resource=w.h.settings.public_base_url + "/mcp",
                scopes=("collective",),
            )
        elif competition == "workspace_grant":
            gates.append((agent_service, "commit_with_events"))
            actions["compete"] = lambda: workspace_grant(w)
        else:
            gates.append((task_grant_service, "commit_with_events"))
            actions["compete"] = lambda: grant(w, ["task:read"])

    result = await _controlled_pg_pair(w, monkeypatch, first, actions, gates)
    assert result["delete"].status_code == 303, result["delete"]
    contender = result["compete"]
    async with w.h.factory() as db:
        if competition == "redemption":
            assert contender.status_code == (200 if first == "compete" else 404)
            assert (await db.get(Invite, invite["id"])).uses == int(first == "compete")
            assert await db.scalar(
                select(func.count()).where(
                    InviteRedemption.invite_id == invite["id"],
                )
            ) == int(first == "compete")
            workspace = await db.get(Workspace, w.wid)
            assert workspace.state == "deleting" and workspace.deleted_at is not None
            pending = await db.get(JoinPending, pending_id)
            assert pending is not None and pending.consumed_at is not None
            membership = await db.scalar(
                select(Member).where(
                    Member.user_id == invited,
                    Member.workspace_id == w.wid,
                )
            )
            redemption = await db.scalar(
                select(InviteRedemption).where(
                    InviteRedemption.invite_id == invite["id"],
                )
            )
            if first == "compete":
                assert membership is not None and redemption is not None
                invite_row = await db.get(Invite, redemption.invite_id)
                assert (invite_row.workspace_id, redemption.user_id, redemption.member_id) == (
                    membership.workspace_id,
                    membership.user_id,
                    membership.id,
                )
                assert membership.left_at is None and membership.revoked_at is None
            else:
                assert membership is redemption is None
            assert await db.scalar(
                select(func.count()).where(
                    Event.workspace_id == w.wid,
                    Event.kind == "member.joined",
                )
            ) == int(first == "compete")
            kind = "workspace.deleted"
        else:
            assert (await db.get(Agent, w.aid)).deleted_at is not None
            for model in (AgentWorkspace, AgentTaskGrant):
                assert await db.scalar(select(func.count()).where(model.agent_id == w.aid)) == 0
            if competition == "rotation":
                if first == "compete":
                    assert await store.load_access(contender.access_token) is None
                else:
                    assert isinstance(contender, TokenError)
            else:
                assert contender.status_code == (200 if first == "compete" else 404)
            kind = "agent.deleted"
        assert await db.scalar(select(func.count()).where(Event.kind == kind)) == 1
        assert (
            await db.scalar(
                select(func.count()).where(
                    Audit.action == kind,
                    Audit.outcome == "success",
                )
            )
            == 1
        )
        assert await db.scalar(select(func.count()).select_from(DeletionReceipt)) == 1

    if competition == "redemption":
        before = await _policy_snapshot(w.h)
        raced_refusals = [
            row
            for row in before["ac_audit"]
            if row["actor_user"] == invited and row["action"] == "invite_redeem.refused"
        ]
        if first == "delete":
            [refusal] = raced_refusals
            assert (refusal["origin"], refusal["outcome"], refusal["detail"]) == (
                "console",
                "denied",
                {"reason": "invite_invalid"},
            )
        else:
            assert raced_refusals == []
        assert (await redeem(verify_denial=True)).status_code == 404
        with pytest.raises(Unauthorized):
            await create_pending(w.h.factory, w.h.settings, join_browser_token=handle)
        after = await _policy_snapshot(w.h)
        assert {k: v for k, v in before.items() if k != "ac_audit"} == {
            k: v for k, v in after.items() if k != "ac_audit"
        }
        old = {row["id"]: row for row in before["ac_audit"]}
        assert all(row == old[row["id"]] for row in after["ac_audit"] if row["id"] in old)
        added = [row for row in after["ac_audit"] if row["id"] not in old]
        # Preview and redemption share one refusal-audit slot per user.
        expected = [("workspace_get.refused", "rest", "workspace_not_found")]
        if first == "compete":
            expected.insert(0, ("invite_preview.refused", "console", "invite_invalid"))
        assert (
            sorted((row["action"], row["origin"], row["detail"]["reason"]) for row in added)
            == expected
        )
        assert all(row["outcome"] == "denied" and row["actor_user"] == invited for row in added)


@pytest.mark.parametrize("first", ["delete", "replay"])
async def test_postgres_retired_create_replay_serializes_with_delete(
    agent_world: Any,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
) -> None:
    from agents_collective.models import TaskMutation
    from agents_collective.services import task_service

    w = agent_world
    if w.h.app.state.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL row locks required")
    args = {"title": "Replay race", "idempotency_key": "create-replay-race"}
    original = (await w.post(path(w), **args)).json()
    tid = original["task_id"]
    actions = {
        "delete": lambda: w.post(
            f"/console/workspaces/{w.wid}/tasks/{tid}/delete",
            confirmed=True,
            idempotency_key="delete-replay-race",
        ),
        "replay": lambda: w.post(path(w), **args),
    }
    outcomes = await _controlled_pg_pair(
        w,
        monkeypatch,
        first,
        actions,
        [(lifecycle_service, "commit_with_events"), (task_service, "_task")],
    )
    assert outcomes["delete"].status_code == 303
    replay = outcomes["replay"]
    if first == "replay":
        assert replay.status_code == 200 and replay.json() == original
    else:
        assert replay.status_code == 404 and tid not in replay.text
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(TaskMutation)) == 1
        assert await db.scalar(select(func.count()).where(Event.kind == "task.deleted")) == 1
