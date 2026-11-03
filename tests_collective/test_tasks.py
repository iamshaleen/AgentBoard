"""Task transitions, exact receipts and bounded storage on synthetic stores."""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, cast
from uuid import uuid4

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
                (await db.scalar(select(func.count()).select_from(model))) or 0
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
    assert await counts(w) == before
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
    assert await counts(w) == before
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
