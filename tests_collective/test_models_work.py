"Portable receipt identity, byte bounds, scope FKs and immutable task " "history."

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from agents_collective.models import Task, TaskAttempt, TaskMutation
from tests_collective.test_agents import agent_world
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_tasks import create, path


@pytest.mark.parametrize(
    "violation", ["duplicate", "actor", "key_bytes", "receipt_bytes", "workspace"]
)
async def test_receipt_constraints(agent_world: Any, violation: str) -> None:
    w = agent_world
    await create(w)
    async with w.h.factory() as db:
        row = await db.scalar(select(TaskMutation))
        values = {c.name: getattr(row, c.name) for c in TaskMutation.__table__.columns}
    values["id"] = str(uuid4())
    if violation != "duplicate":
        values["idempotency_key"] = "different"
    if violation == "actor":
        values["actor_id"] = str(uuid4())
    elif violation == "key_bytes":
        values["idempotency_key"] = "é" * 65
    elif violation == "receipt_bytes":
        values["result"] = "é" * 513
    elif violation == "workspace":
        values["workspace_id"] = str(uuid4())
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(insert(TaskMutation).values(**values))


async def test_attempt_acquisition_and_closure_are_immutable(agent_world: Any) -> None:
    w = agent_world
    t = await create(w)
    c = (await w.post(path(w, t["task_id"], "claim"), idempotency_key="claim")).json()
    for model, identity, values in (
        (Task, t["task_id"], dict(title="Changed")),
        (TaskAttempt, c["attempt_id"], dict(member_id=str(uuid4()))),
    ):
        with pytest.raises(DBAPIError):
            async with w.h.factory.begin() as db:
                await db.execute(update(model).where(model.id == identity).values(**values))
    assert (
        await w.post(
            path(w, t["task_id"], "release"), attempt_id=c["attempt_id"], idempotency_key="release"
        )
    ).status_code == 200
    with pytest.raises(DBAPIError):
        async with w.h.factory.begin() as db:
            await db.execute(
                update(TaskAttempt)
                .where(TaskAttempt.id == c["attempt_id"])
                .values(end_reason="cancelled")
            )


async def test_attempt_close_requires_reason_and_time(agent_world: Any) -> None:
    from agents_collective.db import utcnow

    w = agent_world
    task = await create(w)
    result = (await w.post(path(w, task["task_id"], "claim"), idempotency_key="attempt")).json()
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(
                update(TaskAttempt)
                .where(TaskAttempt.id == result["attempt_id"])
                .values(ended_at=utcnow(), end_reason=None)
            )


@pytest.fixture(params=["migration", "metadata"])
def history_construction(request: pytest.FixtureRequest) -> str:
    return str(request.param)


# Exercise the real fixture flows after selecting the schema constructor, without mocking guards.
@pytest.fixture
async def history_world(
    history_construction: str,
    isolated_auth_engine: Any,
    key_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    import inspect
    from collections.abc import AsyncIterator, Callable
    from typing import cast

    from alembic import command
    from sqlalchemy import text

    from agents_collective.db import Base
    from agents_collective.migrations import alembic_config

    if history_construction == "metadata":
        async with isolated_auth_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("INSERT INTO ac_auth_admission (id) VALUES (1)"))

            def stamp(sync: Any) -> None:
                config = alembic_config()
                config.attributes["connection"] = sync
                command.stamp(config, "0013")

            await conn.run_sync(stamp)
    flow = cast(Callable[..., AsyncIterator[Any]], inspect.unwrap(mounted_flow))
    world = cast(Callable[..., AsyncIterator[Any]], inspect.unwrap(agent_world))
    async for harness in flow(isolated_auth_engine, key_settings, monkeypatch):
        async for value in world(harness):
            yield value


@pytest.mark.parametrize("target", ["attempt", "receipt", "task", "workspace", "member", "agent"])
async def test_retained_history_rejects_delete(history_world: Any, target: str) -> None:
    from sqlalchemy import delete

    from agents_collective.db import utcnow
    from agents_collective.models import Agent, Member, Workspace
    from tests_collective.test_task_mcp import call, grant
    from tests_collective.test_tasks import counts

    w = history_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    task = await create(w, idempotency_key="durable-history")
    claim = await w.post(path(w, task["task_id"], "claim"), idempotency_key="history-claim")
    attempt_id = claim.json()["attempt_id"]
    assert (
        await w.post(
            path(w, task["task_id"], "release"),
            attempt_id=attempt_id,
            idempotency_key="history-release",
        )
    ).status_code == 200
    agent_task = await call(
        w, "task_create", title="Agent retained history", idempotency_key="agent-history"
    )
    assert not agent_task.json()["result"].get("isError"), agent_task.text
    childless = str(uuid4())
    async with w.h.factory.begin() as db:
        db.add(
            Task(
                id=childless,
                workspace_id=w.wid,
                creator_member_id=w.mid,
                title="No child history",
                description="",
                brief_version=1,
                state="open",
                version=1,
                lease_seconds=60,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    statements = {
        "attempt": delete(TaskAttempt).where(TaskAttempt.id == attempt_id),
        "receipt": delete(TaskMutation).where(
            TaskMutation.task_id == task["task_id"], TaskMutation.operation == "create"
        ),
        "task": delete(Task).where(Task.id == childless),
        "workspace": delete(Workspace).where(Workspace.id == w.wid),
        "member": delete(Member).where(Member.id == w.mid),
        "agent": delete(Agent).where(Agent.id == w.aid),
    }
    before = await counts(w)
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(statements[target])
    assert await counts(w) == before
    async with w.h.factory() as db:
        attempt = await db.get(TaskAttempt, attempt_id)
        assert (
            attempt is not None
            and attempt.end_reason == "released"
            and attempt.ended_at is not None
        )
        acquired = attempt.started_at
    assert await create(w, idempotency_key="durable-history") == task
    assert await counts(w) == before
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(
                update(TaskAttempt)
                .where(TaskAttempt.id == attempt_id)
                .values(started_at=acquired.replace(year=acquired.year + 1))
            )
    revoked = await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke",
        expected_member_id=w.mid,
        permissions=["task:read", "task:write"],
    )
    assert revoked.status_code == 200 and revoked.json()["changed"] is True


@pytest.mark.parametrize("retained", ["task", "attempt", "receipt", "consent"])
async def test_populated_history_downgrade_preserves_data_and_guards(
    history_world: Any, retained: str
) -> None:
    from typing import cast

    from sqlalchemy import Table, delete

    from agents_collective.db import utcnow
    from agents_collective.migrations import current_revision
    from agents_collective.models import AgentTaskGrant
    from tests_collective.test_task_mcp import grant
    from tests_collective.test_task_migrations import migrate

    w = history_world
    task_id, attempt_id = str(uuid4()), str(uuid4())
    if retained == "consent":
        assert (await grant(w, ["task:read"])).status_code == 200
    elif retained == "receipt":
        task_id = (await create(w, idempotency_key="downgrade-history"))["task_id"]
    else:
        async with w.h.factory.begin() as db:
            db.add(
                Task(
                    id=task_id,
                    workspace_id=w.wid,
                    creator_member_id=w.mid,
                    title="Retained downgrade fixture",
                    description="",
                    brief_version=1,
                    state="open",
                    version=1,
                    lease_seconds=60,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
            await db.flush()
            if retained == "attempt":
                db.add(
                    TaskAttempt(
                        id=attempt_id,
                        task_id=task_id,
                        workspace_id=w.wid,
                        member_id=w.mid,
                        brief_version=1,
                        lease_seconds=60,
                        started_at=utcnow(),
                    )
                )
    tables = [
        cast(Table, model.__table__) for model in (Task, TaskAttempt, TaskMutation, AgentTaskGrant)
    ]

    async def snapshot() -> list[Any]:
        async with w.h.factory() as db:
            return [
                list(
                    (
                        await db.execute(select(table).order_by(*table.primary_key.columns))
                    ).mappings()
                )
                for table in tables
            ]

    before = await snapshot()
    with pytest.raises(RuntimeError, match="Cannot discard"):
        await migrate(w.h.app.state.engine, "0012", down=True)
    assert await current_revision(w.h.app.state.engine) == "0013"
    assert await snapshot() == before
    if retained == "consent":
        removed = await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke",
            expected_member_id=w.mid,
            permissions=["task:read"],
        )
        assert removed.status_code == 200 and removed.json()["changed"]
    else:
        statements = {
            "task": delete(Task).where(Task.id == task_id),
            "attempt": delete(TaskAttempt).where(TaskAttempt.id == attempt_id),
            "receipt": delete(TaskMutation).where(TaskMutation.task_id == task_id),
        }
        with pytest.raises(IntegrityError):
            async with w.h.factory.begin() as db:
                await db.execute(statements[retained])
        assert await snapshot() == before
