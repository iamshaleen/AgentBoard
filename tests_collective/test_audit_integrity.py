"""Audit intents must share their source transaction and preserve a committed prefix."""

from __future__ import annotations

import asyncio

import pytest
from alembic import command
from sqlalchemy import Connection, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.db import Base, utcnow
from agents_collective.migrations import alembic_config, current_revision, upgrade_to_head_async
from agents_collective.models import Audit, AuditIntent, AuditTail, Event
from agents_collective.services.audit_service import AuditAttempt
from agents_collective.services.events import EventDraft, commit_with_events

_SQL = text(
    "INSERT INTO ac_audit (id, at, action, origin, outcome, detail, target) "
    "VALUES (:id, CURRENT_TIMESTAMP, :action, :origin, :outcome, "
    """'{"reason":"private canary"}', 'private target')"""
)


async def _revision(engine: AsyncEngine, revision: str) -> None:
    def migrate(connection: Connection) -> None:
        config = alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, revision)

    async with engine.begin() as connection:
        await connection.run_sync(migrate)


@pytest.mark.parametrize("construction", ["migrated", "metadata"])
async def test_raw_projection_and_atomic_intents(
    isolated_auth_engine: AsyncEngine, construction: str
) -> None:
    engine = isolated_auth_engine
    if construction == "migrated":
        await upgrade_to_head_async(engine)
    else:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.run_sync(Base.metadata.create_all)
    values = dict(action="task.get", origin="rest", outcome="success")
    for invalid in (
        {"action": "task.get-private"},
        {"origin": "rest-private"},
        {"outcome": "success-private"},
    ):
        with pytest.raises(IntegrityError, match="audit metadata outside"):
            async with engine.begin() as connection:
                await connection.execute(_SQL, values | invalid | {"id": "bad"})
    async with engine.connect() as connection:
        await connection.execute(_SQL, values | {"id": "abort"})
        await connection.rollback()
    async with engine.begin() as connection:
        await connection.execute(
            _SQL, [values | {"id": "one"}, values | {"id": "two", "outcome": None}]
        )
    factory = async_sessionmaker(engine)
    await AuditAttempt.operation("task_get", "rest", None, None).failed(
        factory, denied=True, required=True, legacy_operation="task_get", reason="forbidden_role"
    )
    await AuditAttempt.operation("task_get", "rest", None, None).failed(
        factory, denied=False, required=True
    )
    async with factory() as db:
        rows = (await db.scalars(select(AuditIntent).order_by(AuditIntent.sequence))).all()
        assert [(r.sequence, r.action, r.outcome) for r in rows] == [
            (1, "task.get", "success"),
            (2, "task.get", None),
            (3, "task_get.refused", "denied"),
            (4, "task.get", "failed"),
        ]
        assert [r.audit_id for r in rows[:2]] == ["one", "two"]
        assert (await db.get(Audit, "one")).detail == {"reason": "private canary"}
        tail = await db.get(AuditTail, 1)
        assert tail is not None and tail.baseline_through == 0 and tail.last_sequence == len(rows)
    if construction == "metadata":
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)


async def test_legacy_preflight_and_baseline(isolated_auth_engine: AsyncEngine) -> None:
    engine = isolated_auth_engine
    await _revision(engine, "0015")
    values = dict(action="auth.login", origin=None, outcome=None)
    async with engine.begin() as connection:
        await connection.execute(_SQL, values | {"id": "bad", "action": "private raw action"})
    with pytest.raises(RuntimeError, match="outside the approved projection"):
        await upgrade_to_head_async(engine)
    assert await current_revision(engine) == "0015"
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM ac_audit WHERE id = 'bad'"))
        await connection.execute(_SQL, [values | {"id": "z"}, values | {"id": "a"}])
    await upgrade_to_head_async(engine)
    async with async_sessionmaker(engine)() as db:
        rows = (await db.scalars(select(AuditIntent).order_by(AuditIntent.sequence))).all()
        assert [(r.sequence, r.audit_id, r.action) for r in rows] == [
            (1, "a", "auth.login"),
            (2, "z", "auth.login"),
        ]
        tail = await db.get(AuditTail, 1)
        assert tail is not None and tail.baseline_through == tail.last_sequence == len(rows)


async def test_audit_and_outbox_share_commit_order(isolated_auth_engine: AsyncEngine) -> None:
    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory = async_sessionmaker(engine)
    values = dict(action="task.get", origin="console", outcome="success")
    attempting = asyncio.Event()
    pids: dict[str, int] = {}

    async def second() -> None:
        async with factory() as db:
            if engine.dialect.name == "postgresql":
                pids["second"] = (await db.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            attempting.set()
            await db.execute(_SQL, values | {"id": "second"})
            await commit_with_events(
                db, [EventDraft("workspace", "second", None, None, {}, "all", utcnow())]
            )

    async with factory() as first:
        if engine.dialect.name == "postgresql":
            pids["first"] = (await first.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        await first.execute(_SQL, values | {"id": "first"})
        follower = asyncio.create_task(second())
        try:
            await asyncio.wait_for(attempting.wait(), 5)
            if engine.dialect.name == "postgresql":
                async with engine.connect() as probe, asyncio.timeout(5):
                    while pids["first"] not in await probe.scalar(  # noqa: ASYNC110
                        text("SELECT pg_blocking_pids(:pid)"), {"pid": pids["second"]}
                    ):
                        await asyncio.sleep(0.01)
                    assert (await probe.execute(select(AuditIntent.sequence))).all() == []
                    assert (await probe.execute(select(Event.id))).all() == []
            assert not follower.done()
            await commit_with_events(
                first, [EventDraft("workspace", "first", None, None, {}, "all", utcnow())]
            )
            await asyncio.wait_for(follower, 5)
        finally:
            if not follower.done():
                follower.cancel()
                await asyncio.gather(follower, return_exceptions=True)
    async with factory() as db:
        assert list(
            await db.scalars(select(AuditIntent.audit_id).order_by(AuditIntent.sequence))
        ) == [
            "first",
            "second",
        ]
        assert list(await db.scalars(select(Event.kind).order_by(Event.id))) == ["first", "second"]
