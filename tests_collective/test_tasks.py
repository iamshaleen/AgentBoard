"""Task transitions, exact receipts and bounded storage on synthetic stores."""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from agents_collective.db import utcnow
from agents_collective.models import Audit, Event, Member, Task, TaskAttempt, TaskMutation
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


def path(w: Any, task_id: str | None = None, action: str | None = None) -> str:
    result = f"/console/api/workspaces/{w.wid}/tasks"
    if task_id is not None:
        result += "/" + task_id
    return result + "/" + action if action else result


async def create(w: Any, **overrides: Any) -> dict[str, Any]:
    fields = dict(
        idempotency_key=str(uuid4()), title="Peer task", description="Private task canary"
    )
    fields.update(overrides)
    response = await w.post(path(w), **fields)
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json())


async def counts(w: Any) -> tuple[int, ...]:
    async with w.h.factory() as db:
        return tuple(
            [
                (
                    await db.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(
                            Audit.outcome.is_(None) | Audit.outcome.not_in(("no_change", "replay"))
                        )
                        if model is Audit
                        else select(func.count()).select_from(model)
                    )
                )
                or 0
                for model in (Task, TaskAttempt, TaskMutation, Audit, Event)
            ]
        )


async def test_transitions_and_historical_replay(agent_world: Any) -> None:
    w = agent_world
    t = await create(w, idempotency_key="create")
    assert set(t) == {"task_id", "workspace_id", "state", "version", "attempt_id", "expires_at"}
    assert "Private" not in json.dumps(t)
    assert await create(w, idempotency_key="create") == t
    tid = t["task_id"]
    claimed = await w.post(path(w, tid, "claim"), idempotency_key="claim", lease_seconds=60)
    assert claimed.status_code == 200, claimed.text
    c = claimed.json()
    before = await counts(w)
    assert (
        await w.post(path(w, tid, "claim"), idempotency_key="claim", lease_seconds=60)
    ).json() == c
    assert await counts(w) == before
    assert (await w.post(path(w, tid, "claim"), idempotency_key="other")).status_code == 409
    renewed = await w.post(
        path(w, tid, "claim"),
        idempotency_key="renew",
        attempt_id=c["attempt_id"],
        lease_seconds=120,
    )
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["attempt_id"] == c["attempt_id"]
    released = await w.post(
        path(w, tid, "release"), idempotency_key="release", attempt_id=c["attempt_id"]
    )
    assert released.status_code == 200, released.text
    assert (
        await w.post(path(w, tid, "release"), idempotency_key="release", attempt_id=c["attempt_id"])
    ).json() == released.json()
    next_claim = (await w.post(path(w, tid, "claim"), idempotency_key="next")).json()
    assert next_claim["attempt_id"] != c["attempt_id"]
    assert (
        await w.post(path(w, tid, "release"), idempotency_key="stale", attempt_id=c["attempt_id"])
    ).status_code == 409
    cancelled = await w.post(path(w, tid, "cancel"), idempotency_key="cancel")
    assert cancelled.status_code == 200 and cancelled.json()["state"] == "cancelled"
    before = await counts(w)
    assert (
        await w.post(path(w, tid, "cancel"), idempotency_key="cancel")
    ).json() == cancelled.json()
    assert (await w.post(path(w, tid, "cancel"), idempotency_key="terminal")).status_code == 409
    assert await counts(w) == (*before[:3], before[3] + 1, before[4])
    async with w.h.factory() as db:
        attempts = (
            await db.scalars(
                select(TaskAttempt)
                .where(TaskAttempt.task_id == tid)
                .order_by(TaskAttempt.started_at)
            )
        ).all()
        assert [a.end_reason for a in attempts] == ["released", "cancelled"]
        events = (await db.scalars(select(Event).where(Event.kind.like("task.%")))).all()
        assert all("Private" not in json.dumps(e.refs) for e in events)


async def test_target_attempt_fingerprint_and_expiry(agent_world: Any) -> None:
    w = agent_world
    a, b = await create(w), await create(w)
    first = await w.post(path(w, a["task_id"], "claim"), idempotency_key="same", lease_seconds=60)
    c = first.json()
    before = await counts(w)
    for tid, attempt in ((b["task_id"], None), (a["task_id"], str(uuid4()))):
        args = dict(idempotency_key="same", lease_seconds=60)
        if attempt:
            args["attempt_id"] = attempt
        bad = await w.post(path(w, tid, "claim"), **args)
        assert bad.status_code == 409 and bad.json()["error"]["code"] == "idempotency_conflict"
    after_denials = await counts(w)
    assert after_denials[:3] == before[:3] and after_denials[4] == before[4]
    before = after_denials
    async with w.h.factory.begin() as db:
        await db.execute(
            update(Task)
            .where(Task.id == a["task_id"])
            .values(expires_at=utcnow() - timedelta(seconds=1))
        )
    shown = await w.b.get(path(w, a["task_id"]))
    assert shown.json()["state"] == "open" and shown.json()["attempt_id"] is None
    assert await counts(w) == (*before[:3], before[3] + 1, before[4])
    assert (
        await w.post(path(w, a["task_id"], "claim"), idempotency_key="same", lease_seconds=60)
    ).json() == c
    assert (
        await w.post(
            path(w, a["task_id"], "claim"), idempotency_key="late", attempt_id=c["attempt_id"]
        )
    ).status_code == 409
    new = await w.post(path(w, a["task_id"], "claim"), idempotency_key="reacquire")
    assert new.status_code == 200 and new.json()["attempt_id"] != c["attempt_id"]


async def test_cancel_replay_requires_current_action_authority(agent_world: Any) -> None:
    w = agent_world
    # A distinct synthetic creator makes the current owner a noncreator administrator.
    t = await create(w)
    async with w.h.factory.begin() as db:
        other_user = (
            await db.scalars(select(Member.user_id).where(Member.workspace_id != w.wid))
        ).first()
        if other_user is None:
            from agents_collective.models import User

            other_user = await db.scalar(select(User.id).where(User.id != w.actor.user_id))
        if other_user is None:
            from agents_collective.models import User

            other_user = str(uuid4())
            db.add(User(id=other_user, display_name="Synthetic creator"))
            await db.flush()
        creator = Member(id=str(uuid4()), workspace_id=w.wid, user_id=other_user, role="member")
        db.add(creator)
        await db.flush()
        # Immutable task metadata is intentionally created directly for this synthetic case.
        synthetic = Task(
            id=str(uuid4()),
            workspace_id=w.wid,
            owner_user_id=other_user,
            creator_member_id=creator.id,
            title="Admin cancel",
            description="Canary",
            brief_version=1,
            state="open",
            version=1,
            lease_seconds=60,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(synthetic)
        tid = synthetic.id
    result = await w.post(path(w, tid, "cancel"), idempotency_key="admin")
    assert result.status_code == 200, result.text
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="member"))
    before = await counts(w)
    denied = await w.post(path(w, tid, "cancel"), idempotency_key="admin")
    assert denied.status_code == 403 and "Canary" not in denied.text
    after = await counts(w)
    assert after[:3] == before[:3] and after[4] == before[4]
    # The creator of the original task can still cancel/replay after the same downgrade.
    first = await w.post(path(w, t["task_id"], "cancel"), idempotency_key="creator")
    assert first.status_code == 200
    assert (
        await w.post(path(w, t["task_id"], "cancel"), idempotency_key="creator")
    ).json() == first.json()


async def test_reserved_cancel_capacity_and_replay_at_saturation(agent_world: Any) -> None:
    from sqlalchemy import insert
    from sqlalchemy.exc import IntegrityError

    from agents_collective.auth.api_keys import require_admitted_owner
    from agents_collective.auth.sessions import verify_console_session_in_transaction
    from agents_collective.services import task_service

    w = agent_world
    t = await create(w, idempotency_key="retained")
    async with w.h.factory() as db:
        original = await db.scalar(select(TaskMutation))
        template = {c.name: getattr(original, c.name) for c in TaskMutation.__table__.columns}
    now = utcnow()
    tasks = [
        dict(
            id=str(uuid4()),
            workspace_id=w.wid,
            owner_user_id=w.actor.user_id,
            creator_member_id=w.mid,
            title="Synthetic capacity",
            description="",
            brief_version=1,
            state="open",
            version=1,
            lease_seconds=60,
            created_at=now,
            updated_at=now,
        )
        for _ in range(499)
    ]
    receipts = [
        dict(template, id=str(uuid4()), idempotency_key=f"capacity-{i}") for i in range(9499)
    ]
    async with w.h.factory.begin() as db:
        await db.execute(insert(Task), tasks)
        await db.execute(insert(TaskMutation), receipts)
    before = await counts(w)
    assert before[:3] == (500, 0, 9500)
    with pytest.raises(IntegrityError, match="Task capacity exceeded"):
        async with w.h.factory.begin() as db:
            await db.execute(
                insert(TaskMutation).values(
                    template | {"id": str(uuid4()), "idempotency_key": "outside-cap"}
                )
            )
    for route, fields in ((path(w), dict(title="Full")), (path(w, t["task_id"], "claim"), {})):
        refused = await w.post(route, idempotency_key="full", **fields)
        assert refused.status_code == 409 and refused.json()["error"]["code"] == "quota_exceeded"
    assert await create(w, idempotency_key="retained") == t
    # Exercise all reservations through the real service with real synthetic session freshness.
    for tid in [t["task_id"], *[row["id"] for row in tasks]]:
        async with w.h.factory() as db:

            async def fresh() -> None:
                principal, _ = await verify_console_session_in_transaction(
                    db, w.h.settings, w.b.cookies.get("ac_session")
                )
                await require_admitted_owner(db, w.h.settings, principal.user_id)

            result = await task_service.cancel(
                db,
                w.actor,
                w.h.settings,
                w.wid,
                tid,
                idempotency_key="reserved-" + tid,
                revalidate=fresh,
            )
            assert result["state"] == "cancelled"
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(TaskMutation)) == 10000
        assert (
            await db.scalar(select(func.count()).select_from(Task).where(Task.state != "cancelled"))
            == 0
        )
    terminal_before = await counts(w)
    assert (
        await w.post(path(w, t["task_id"], "cancel"), idempotency_key="new-terminal")
    ).status_code == 409
    terminal_after = await counts(w)
    assert terminal_after[:3] == terminal_before[:3] and terminal_after[4] == terminal_before[4]


async def test_create_requires_two_budget_units(agent_world: Any) -> None:
    from sqlalchemy import insert

    w = agent_world
    t = await create(w)
    async with w.h.factory() as db:
        original = await db.scalar(select(TaskMutation))
        template = {c.name: getattr(original, c.name) for c in TaskMutation.__table__.columns}
    async with w.h.factory.begin() as db:
        await db.execute(
            insert(TaskMutation),
            [dict(template, id=str(uuid4()), idempotency_key=f"unit-{i}") for i in range(9997)],
        )
    failed = await w.post(path(w), title="Needs two", idempotency_key="two")
    assert failed.status_code == 409 and failed.json()["error"]["code"] == "quota_exceeded"
    assert (await w.post(path(w, t["task_id"], "claim"), idempotency_key="one")).status_code == 200


async def result_actor(w: Any, *, role: str = "admin") -> Any:
    from agents_collective.models import User
    from agents_collective.services.authz import HumanActor

    actor = HumanActor(str(uuid4()))
    async with w.h.factory.begin() as db:
        db.add(User(id=actor.user_id, display_name="Synthetic peer"))
        await db.flush()
        db.add(Member(id=str(uuid4()), user_id=actor.user_id, workspace_id=w.wid, role=role))
    return actor


async def result_service(
    w: Any, actor: Any, operation: str, task_id: str, **payload: Any
) -> dict[str, Any]:
    from agents_collective.services import task_service

    async def revalidate() -> None:
        pass

    async with w.h.factory() as db:
        return cast(
            dict[str, Any],
            await getattr(task_service, operation)(
                db, actor, w.h.settings, w.wid, task_id, revalidate=revalidate, **payload
            ),
        )


async def result_claim(w: Any, task_id: str, actor: Any = None) -> dict[str, Any]:
    return await result_service(w, actor or w.actor, "claim", task_id, idempotency_key=str(uuid4()))


def submission(attempt_id: str, **overrides: Any) -> dict[str, Any]:
    return (
        dict(
            attempt_id=attempt_id,
            expected_brief_version=1,
            base_version_no=0,
            result="Peer result canary",
            idempotency_key="result-submit",
        )
        | overrides
    )


def decision(**overrides: Any) -> dict[str, Any]:
    return (
        dict(
            expected_version_no=1,
            expected_brief_version=1,
            decision="approve",
            feedback="Review feedback canary",
            idempotency_key="result-review",
        )
        | overrides
    )


async def test_result_lifecycle_exact_replay_and_history(agent_world: Any) -> None:
    from hashlib import sha256

    from agents_collective.errors import (
        ClaimConflict,
        ForbiddenRole,
        IdempotencyConflict,
        TaskStateInvalid,
        VersionSuperseded,
    )
    from agents_collective.models import ArtifactVersion, Review

    w = agent_world
    peer = await result_actor(w)
    tid = (await create(w))["task_id"]
    claimed = await result_claim(w, tid)
    args = submission(claimed["attempt_id"])
    first = await result_service(w, w.actor, "submit", tid, **args)
    assert first["state"] == "submitted" and first["attempt_id"] is None
    with pytest.raises(TaskStateInvalid):
        await result_claim(w, tid)
    with pytest.raises(ForbiddenRole):
        await result_service(w, w.actor, "review", tid, **decision())
    changes = decision(decision="request_changes")
    requested = await result_service(w, peer, "review", tid, **changes)
    assert requested["state"] == "changes_requested"
    with pytest.raises(ClaimConflict):
        await result_claim(w, tid, peer)
    next_attempt = await result_claim(w, tid)
    assert next_attempt["attempt_id"] != claimed["attempt_id"]
    second = await result_service(
        w,
        w.actor,
        "submit",
        tid,
        **submission(
            next_attempt["attempt_id"],
            base_version_no=1,
            result="Second result",
            idempotency_key="second-submit",
        ),
    )
    assert second["version_no"] == 2
    with pytest.raises(VersionSuperseded) as error:
        await result_service(w, peer, "review", tid, **decision(idempotency_key="stale"))
    assert error.value.details == {
        "latest_version_no": 2,
        "latest_brief_version": 1,
        "latest_artifact_version_id": second["artifact_version_id"],
    }
    approved = await result_service(
        w, peer, "review", tid, **decision(expected_version_no=2, idempotency_key="approve-second")
    )
    assert approved["state"] == "accepted"
    before = await counts(w)
    assert await result_service(w, peer, "review", tid, **changes) == requested
    assert await result_service(w, w.actor, "submit", tid, **args) == first
    with pytest.raises(IdempotencyConflict):
        await result_service(w, w.actor, "submit", tid, **(args | {"result": "Different"}))
    with pytest.raises(TaskStateInvalid):
        await result_service(w, w.actor, "cancel", tid, idempotency_key="terminal")
    assert await counts(w) == before
    async with w.h.factory() as db:
        task = await db.get(Task, tid)
        artifacts = (
            await db.scalars(select(ArtifactVersion).order_by(ArtifactVersion.version_no))
        ).all()
        reviews = (await db.scalars(select(Review))).all()
        attempts = (await db.scalars(select(TaskAttempt))).all()
        assert (task.accepted_version_id, task.latest_version_no, task.accepted_brief_version) == (
            second["artifact_version_id"],
            2,
            1,
        )
        assert [(a.id, a.result, a.sha256) for a in artifacts] == [
            (
                first["artifact_version_id"],
                args["result"],
                sha256(args["result"].encode()).hexdigest(),
            ),
            (second["artifact_version_id"], "Second result", sha256(b"Second result").hexdigest()),
        ]
        assert {r.decision for r in reviews} == {"request_changes", "approve"}
        assert {a.end_reason for a in attempts} == {"submitted"}
        events = (
            await db.scalars(select(Event).where(Event.kind.in_(["task.submit", "task.review"])))
        ).all()
        audits = (
            await db.scalars(select(Audit).where(Audit.action.in_(["task.submit", "task.review"])))
        ).all()
        receipts = (
            await db.scalars(
                select(TaskMutation).where(TaskMutation.operation.in_(["submit", "review"]))
            )
        ).all()
        for record in [
            *(e.refs for e in events),
            *(a.detail for a in audits),
            *(r.result for r in receipts),
        ]:
            wire = json.dumps(record)
            assert all(
                token not in wire
                for token in (args["result"], changes["feedback"], args["idempotency_key"])
            )
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.user_id == peer.user_id).values(role="member"))
    with pytest.raises(ForbiddenRole):
        await result_service(w, peer, "review", tid, **changes)
    assert await counts(w) == before


async def test_submit_exact_lease_actor_and_versions(agent_world: Any, monkeypatch: Any) -> None:
    from agents_collective.errors import BriefVersionConflict, StaleAttempt, VersionConflict
    from agents_collective.models import Workspace
    from agents_collective.services import task_service
    from tests_collective.test_task_mcp import grant

    w = agent_world
    peer = await result_actor(w)
    assert (await grant(w, ["task:write"])).status_code == 200
    tid = (await create(w))["task_id"]
    original = await result_claim(w, tid)
    args = submission(original["attempt_id"])
    for actor in (peer, w.agent):
        with pytest.raises(StaleAttempt):
            await result_service(w, actor, "submit", tid, **args)
    with pytest.raises(StaleAttempt):
        await result_service(w, w.actor, "submit", tid, **(args | {"attempt_id": str(uuid4())}))
    with pytest.raises(VersionConflict):
        await result_service(w, w.actor, "submit", tid, **(args | {"base_version_no": 1}))
    with pytest.raises(BriefVersionConflict):
        await result_service(w, w.actor, "submit", tid, **(args | {"expected_brief_version": 2}))
    async with w.h.factory.begin() as db:
        await db.execute(update(Workspace).where(Workspace.id == w.wid).values(brief_version=2))
        task = await db.get(Task, tid)
        expiry = task.expires_at
    with pytest.raises(BriefVersionConflict):
        await result_service(w, w.actor, "submit", tid, **(args | {"expected_brief_version": 2}))

    async def at_expiry(_: Any) -> Any:
        return expiry

    monkeypatch.setattr(task_service, "_now", at_expiry)
    with pytest.raises(StaleAttempt):
        await result_service(w, w.actor, "submit", tid, **args)
    current = await result_claim(w, tid)
    with pytest.raises(StaleAttempt):
        await result_service(w, w.actor, "submit", tid, **args)
    submitted = await result_service(
        w,
        w.actor,
        "submit",
        tid,
        **submission(current["attempt_id"], expected_brief_version=2, base_version_no=None),
    )
    assert submitted["brief_version"] == 2


async def test_reclaim_boundary_and_terminal_reservation(
    agent_world: Any, monkeypatch: Any
) -> None:
    from agents_collective.errors import ClaimConflict, QuotaExceeded
    from agents_collective.services import task_service

    w = agent_world
    peer = await result_actor(w)
    tid = (await create(w))["task_id"]
    attempt = await result_claim(w, tid)
    await result_service(w, w.actor, "submit", tid, **submission(attempt["attempt_id"]))
    await result_service(w, peer, "review", tid, **decision(decision="request_changes"))
    async with w.h.factory() as db:
        deadline = (await db.get(Task, tid)).reclaim_until

    now = deadline - timedelta(microseconds=1)

    async def clock(_: Any) -> Any:
        return now

    monkeypatch.setattr(task_service, "_now", clock)
    owner_retry = await result_claim(w, tid)
    released = await result_service(
        w,
        w.actor,
        "release",
        tid,
        idempotency_key="reclaim-release",
        attempt_id=owner_retry["attempt_id"],
    )
    assert released["state"] == "changes_requested"
    detail = await result_service(w, peer, "get", tid)
    assert detail["state"] == "changes_requested" and not detail["console_actions"]["claim"]
    with pytest.raises(ClaimConflict):
        await result_claim(w, tid, peer)
    now = deadline
    detail = await result_service(w, peer, "get", tid)
    assert detail["state"] == "open" and detail["console_actions"]["claim"]
    peer_attempt = await result_claim(w, tid, peer)
    await result_service(
        w,
        peer,
        "submit",
        tid,
        **submission(peer_attempt["attempt_id"], base_version_no=1, idempotency_key="peer-submit"),
    )
    monkeypatch.setattr(task_service, "_ACTIVE_CAP", 1)
    from agents_collective.services.authz import HumanActor

    async def fresh() -> None:
        pass

    async def create_under_cap(actor: HumanActor) -> dict[str, Any]:
        async with w.h.factory() as db:
            return await task_service.create(
                db,
                actor,
                w.h.settings,
                w.wid,
                title="After terminal",
                idempotency_key="post-terminal",
                revalidate=fresh,
            )

    with pytest.raises(QuotaExceeded):
        await create_under_cap(w.actor)
    rejected = await result_service(
        w,
        w.actor,
        "review",
        tid,
        **decision(expected_version_no=2, decision="reject"),
    )
    assert rejected["state"] == "rejected"
    assert (await create_under_cap(w.actor))["state"] == "open"


async def test_agent_author_cannot_review_after_membership_generation_changes(
    agent_world: Any,
) -> None:
    from agents_collective.errors import ForbiddenRole, StaleAttempt
    from tests_collective.test_task_mcp import grant

    w = agent_world
    tid = (await create(w))["task_id"]
    other = (await create(w))["task_id"]
    assert (await grant(w, ["task:write"])).status_code == 200
    claimed = await result_claim(w, tid, w.agent)
    human_claim = await result_claim(w, other)
    submitted = await result_service(w, w.agent, "submit", tid, **submission(claimed["attempt_id"]))
    assert submitted["state"] == "submitted"
    with pytest.raises(ForbiddenRole):
        await result_service(w, w.agent, "review", tid, **decision())
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(left_at=utcnow()))
        db.add(Member(id=str(uuid4()), user_id=w.actor.user_id, workspace_id=w.wid, role="owner"))
    with pytest.raises(ForbiddenRole):
        await result_service(w, w.actor, "review", tid, **decision())
    with pytest.raises(StaleAttempt):
        await result_service(w, w.actor, "submit", other, **submission(human_claim["attempt_id"]))
