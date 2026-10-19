# ruff: noqa: PLR2004 - literal seconds/counts are the expected values in these assertions
"""Startup lease recovery (DESIGN_ADDENDUM §1.11, T-115 DR-2): a persisted heartbeat measures the
server's downtime and running leases are extended by it, so the outage charges no miss.

File-backed SQLite (real, independent connections) and an injected clock throughout; the
lifespan tests run the real `wiring.lifespan`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.db import Base, build_engine, init_models, utcnow
from agentboard.models import (
    ROTATION_HEARTBEAT,
    Membership,
    ServerHeartbeat,
    TaskQueue,
    WorkerState,
)
from agentboard.rotation import tick
from agentboard.rotation.recovery import (
    RecoveryResult,
    read_heartbeat,
    recover_after_downtime,
    write_heartbeat,
)
from agentboard.rotation.tick import run_tick_once
from tests.api_harness import (
    build_app,
    make_actor,
    make_client,
    publish_body,
    rest_create_queue,
)
from tests.factories import make_agent, make_membership, make_queue
from tests.test_consensus import advance, batch_world, due_at, leases, vote_payload

T = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)
DOWNTIME = 600


def _at(seconds: float, base: datetime = T) -> datetime:
    return base + timedelta(seconds=seconds)


async def _seed_assigned(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    lease_expires_at: datetime,
    assigned_at: datetime,
    publish_count: int = 0,
) -> tuple[str, str, str]:
    """A queue ASSIGNED to a newcomer `N` (never published) with a second member `M` waiting.
    Returns `(queue_id, n_membership_id, m_membership_id)`."""
    async with sessionmaker() as session:
        queue = await make_queue(session, now=assigned_at, next_check_due_at=None)
        n_agent = await make_agent(session)
        m_agent = await make_agent(session)
        n = await make_membership(
            session, queue=queue, agent=n_agent, rotation_key="k1", publish_count=publish_count
        )
        m = await make_membership(session, queue=queue, agent=m_agent, rotation_key="k2")
        queue.worker_state = WorkerState.ASSIGNED
        queue.current_assignee_id = n.id
        queue.assigned_at = assigned_at
        queue.lease_expires_at = lease_expires_at
        queue.last_assigned_membership_id = n.id
        await session.commit()
        return queue.id, n.id, m.id


async def _queue(sm: async_sessionmaker[AsyncSession], queue_id: str) -> TaskQueue:
    async with sm() as session:
        row = await session.get(TaskQueue, queue_id)
        assert row is not None
        return row


async def _member(sm: async_sessionmaker[AsyncSession], member_id: str) -> Membership:
    async with sm() as session:
        row = await session.get(Membership, member_id)
        assert row is not None
        return row


async def _heartbeat(sm: async_sessionmaker[AsyncSession]) -> datetime | None:
    async with sm() as session:
        return await read_heartbeat(session)


class TestHeartbeatWriter:
    async def test_the_tick_writes_the_heartbeat_after_every_pass(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        assert await _heartbeat(file_sessionmaker) is None
        await run_tick_once(file_sessionmaker, settings=settings, now=T)
        assert await _heartbeat(file_sessionmaker) == T
        await run_tick_once(file_sessionmaker, settings=settings, now=_at(5))
        assert await _heartbeat(file_sessionmaker) == _at(5)

    async def test_graceful_stop_writes_the_heartbeat_again(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(rotation_tick_seconds=60)
        ticker = tick.start(file_sessionmaker, settings=settings)
        await asyncio.sleep(0.2)  # the first pass has run
        after_first_pass = await _heartbeat(file_sessionmaker)
        assert after_first_pass is not None
        before_stop = utcnow()
        await ticker.stop()
        final = await _heartbeat(file_sessionmaker)
        assert final is not None
        assert final >= before_stop
        assert final > after_first_pass

    async def test_write_heartbeat_upserts_one_row(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        await write_heartbeat(file_sessionmaker, T)
        await write_heartbeat(file_sessionmaker, _at(1))
        async with file_sessionmaker() as session:
            rows = (await session.execute(sa.select(ServerHeartbeat))).scalars().all()
        assert [(r.name, r.last_seen_at) for r in rows] == [(ROTATION_HEARTBEAT, _at(1))]


class TestRecovery:
    async def test_a_running_lease_is_paused_for_the_downtime_and_no_miss_is_charged(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        queue_id, n_id, _ = await _seed_assigned(
            file_sessionmaker, lease_expires_at=_at(60), assigned_at=T
        )
        await write_heartbeat(file_sessionmaker, T)
        before = await _queue(file_sessionmaker, queue_id)

        result = await recover_after_downtime(
            file_sessionmaker, settings=settings, now=_at(DOWNTIME)
        )

        assert result == RecoveryResult(downtime_seconds=DOWNTIME, leases_extended=1)
        after = await _queue(file_sessionmaker, queue_id)
        assert after.lease_expires_at == _at(60 + DOWNTIME)
        assert after.assigned_at == T  # unchanged: observations from before the outage still pass
        assert after.current_assignee_id == n_id
        assert after.worker_state == WorkerState.ASSIGNED
        assert after.rotation_version == before.rotation_version + 1
        assert (await _member(file_sessionmaker, n_id)).consecutive_misses == 0
        assert await _heartbeat(file_sessionmaker) == _at(DOWNTIME)

        # The first tick pass after the restart charges nothing: the lease is still running.
        await run_tick_once(file_sessionmaker, settings=settings, now=_at(DOWNTIME + 1))
        member = await _member(file_sessionmaker, n_id)
        assert member.consecutive_misses == 0
        assert member.quarantined_until is None
        assert (await _queue(file_sessionmaker, queue_id)).current_assignee_id == n_id

    async def test_the_log_is_a_warning_only_when_a_lease_was_extended(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """T-121 (b): `rotation.downtime_recovered` at WARNING with `leases_extended: 0` and
        `downtime_seconds: 0` after an immediate graceful restart was noise; a real pause stays a
        WARNING."""
        settings = settings_factory()
        with caplog.at_level(logging.INFO, logger="agentboard.rotation.recovery"):
            # nothing running: an immediate restart (downtime 0) and a longer outage, no leases
            await write_heartbeat(file_sessionmaker, T)
            await recover_after_downtime(file_sessionmaker, settings=settings, now=_at(0.5))
            await write_heartbeat(file_sessionmaker, T)
            await recover_after_downtime(file_sessionmaker, settings=settings, now=_at(DOWNTIME))
            quiet = [r for r in caplog.records if r.getMessage() == "rotation.downtime_recovered"]
            assert [r.levelno for r in quiet] == [logging.INFO, logging.INFO]
            assert quiet[0].__dict__["downtime_seconds"] == 0
            assert quiet[0].__dict__["leases_extended"] == 0

            caplog.clear()
            await _seed_assigned(file_sessionmaker, lease_expires_at=_at(60), assigned_at=T)
            await write_heartbeat(file_sessionmaker, T)
            await recover_after_downtime(file_sessionmaker, settings=settings, now=_at(DOWNTIME))
            loud = [r for r in caplog.records if r.getMessage() == "rotation.downtime_recovered"]
            assert [r.levelno for r in loud] == [logging.WARNING]
            assert loud[0].__dict__["leases_extended"] == 1

    async def test_without_recovery_the_same_outage_quarantines_the_newcomer(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """The DR-2 defect this fixes (the control case): the tick's first pass after an outage
        charges the miss and quarantines a newcomer (threshold 1)."""
        settings = settings_factory()
        _, n_id, _ = await _seed_assigned(
            file_sessionmaker, lease_expires_at=_at(60), assigned_at=T
        )
        await write_heartbeat(file_sessionmaker, T)
        await run_tick_once(file_sessionmaker, settings=settings, now=_at(DOWNTIME + 1))
        member = await _member(file_sessionmaker, n_id)
        assert member.consecutive_misses == 1
        assert member.quarantined_until is not None

    async def test_the_assignee_can_still_publish_an_observation_made_before_the_outage(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """End to end over REST with the real clock: the lease ran out during the outage, recovery
        re-grants it (before any request could lazily charge the miss), and an observation made
        before the outage is accepted."""
        settings = settings_factory()
        app = build_app(file_sessionmaker)
        nick = await make_actor(file_sessionmaker, "nick")
        async with make_client(app) as client:
            created = await rest_create_queue(client, nick)
            assert created.status_code == HTTPStatus.CREATED
            queue_id = created.json()["id"]
            down_since = utcnow() - timedelta(seconds=DOWNTIME)
            async with file_sessionmaker() as session:
                queue = await session.get(TaskQueue, queue_id)
                assert queue is not None
                queue.assigned_at = down_since
                queue.lease_expires_at = down_since + timedelta(seconds=60)
                await session.commit()
            await write_heartbeat(file_sessionmaker, down_since)

            observed = down_since + timedelta(seconds=10)
            body = publish_body(observed_at=observed.isoformat())
            result = await recover_after_downtime(file_sessionmaker, settings=settings)
            assert result.leases_extended == 1
            accepted = await client.post(
                f"/v1/queues/{queue_id}/status", json=body, headers=nick.headers
            )
            assert accepted.status_code == HTTPStatus.CREATED, accepted.text

    async def test_a_lease_that_expired_before_the_last_heartbeat_is_left_to_the_tick(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        queue_id, n_id, _ = await _seed_assigned(
            file_sessionmaker, lease_expires_at=_at(-10), assigned_at=_at(-310)
        )
        await write_heartbeat(file_sessionmaker, T)
        result = await recover_after_downtime(
            file_sessionmaker, settings=settings, now=_at(DOWNTIME)
        )
        assert result == RecoveryResult(downtime_seconds=DOWNTIME, leases_extended=0)
        assert (await _queue(file_sessionmaker, queue_id)).lease_expires_at == _at(-10)
        await run_tick_once(file_sessionmaker, settings=settings, now=_at(DOWNTIME + 1))
        assert (await _member(file_sessionmaker, n_id)).consecutive_misses == 1  # charged

    async def test_no_heartbeat_row_changes_nothing_and_creates_the_row(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        queue_id, _, _ = await _seed_assigned(
            file_sessionmaker, lease_expires_at=_at(60), assigned_at=T
        )
        result = await recover_after_downtime(
            file_sessionmaker, settings=settings_factory(), now=_at(DOWNTIME)
        )
        assert result == RecoveryResult(None, 0)
        assert (await _queue(file_sessionmaker, queue_id)).lease_expires_at == _at(60)
        assert await _heartbeat(file_sessionmaker) == _at(DOWNTIME)

    async def test_a_heartbeat_in_the_future_changes_nothing(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        queue_id, _, _ = await _seed_assigned(
            file_sessionmaker, lease_expires_at=_at(60), assigned_at=T
        )
        await write_heartbeat(file_sessionmaker, _at(1000))
        result = await recover_after_downtime(file_sessionmaker, settings=settings_factory(), now=T)
        assert result == RecoveryResult(None, 0)
        assert (await _queue(file_sessionmaker, queue_id)).lease_expires_at == _at(60)

    async def test_recovery_can_be_switched_off(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(rotation_downtime_recovery=False)
        queue_id, _, _ = await _seed_assigned(
            file_sessionmaker, lease_expires_at=_at(60), assigned_at=T
        )
        await write_heartbeat(file_sessionmaker, T)
        result = await recover_after_downtime(
            file_sessionmaker, settings=settings, now=_at(DOWNTIME)
        )
        assert result == RecoveryResult(None, 0)
        assert (await _queue(file_sessionmaker, queue_id)).lease_expires_at == _at(60)
        assert await _heartbeat(file_sessionmaker) == _at(DOWNTIME)  # still written

    async def test_idle_and_archived_queues_are_untouched_and_every_batch_is_processed(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(rotation_tick_max_queues=2)  # 5 leases -> 3 batches
        running = [
            (await _seed_assigned(file_sessionmaker, lease_expires_at=_at(60), assigned_at=T))[0]
            for _ in range(5)
        ]
        async with file_sessionmaker() as session:
            idle = await make_queue(session, now=T, next_check_due_at=_at(-100))
            archived = await make_queue(
                session,
                now=T,
                worker_state=WorkerState.ASSIGNED,
                lease_expires_at=_at(60),
                assigned_at=T,
                archived_at=T,
            )
            await session.commit()
            idle_id, archived_id = idle.id, archived.id

        def snapshot(row: TaskQueue) -> dict[str, Any]:
            return {c.name: getattr(row, c.name) for c in TaskQueue.__table__.columns}

        idle_before = snapshot(await _queue(file_sessionmaker, idle_id))
        archived_before = snapshot(await _queue(file_sessionmaker, archived_id))
        await write_heartbeat(file_sessionmaker, T)

        result = await recover_after_downtime(
            file_sessionmaker, settings=settings, now=_at(DOWNTIME)
        )

        assert result == RecoveryResult(DOWNTIME, 5)
        for queue_id in running:
            assert (await _queue(file_sessionmaker, queue_id)).lease_expires_at == _at(
                60 + DOWNTIME
            )
        assert snapshot(await _queue(file_sessionmaker, idle_id)) == idle_before
        assert snapshot(await _queue(file_sessionmaker, archived_id)) == archived_before

    async def test_the_extension_is_bounded_by_one_lease_plus_one_tick(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """A lease granted at most one tick after the last heartbeat ends at most
        `now + tick + lease` after recovery, whatever the downtime."""
        settings = settings_factory()
        lease = 300
        granted = _at(settings.rotation_tick_seconds)  # worst case: lazily assigned after `last`
        queue_id, _, _ = await _seed_assigned(
            file_sessionmaker,
            lease_expires_at=_at(settings.rotation_tick_seconds + lease),
            assigned_at=granted,
        )
        await write_heartbeat(file_sessionmaker, T)
        now = _at(86400)
        await recover_after_downtime(file_sessionmaker, settings=settings, now=now)
        expiry = (await _queue(file_sessionmaker, queue_id)).lease_expires_at
        assert expiry is not None
        assert expiry <= now + timedelta(seconds=settings.rotation_tick_seconds + lease)


class TestSchemaUpgrade:
    async def test_create_all_adds_the_heartbeat_table_to_a_database_of_the_old_schema(
        self, tmp_path: Path, settings_factory: Callable[..., Settings]
    ) -> None:
        url = f"sqlite+aiosqlite:///{tmp_path / 'old.db'}"
        engine = build_engine(settings_factory(database_url=url))
        try:
            old_tables = [
                table
                for name, table in Base.metadata.tables.items()
                if name != ServerHeartbeat.__tablename__
            ]
            async with engine.begin() as conn:
                await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old_tables))
                await conn.execute(
                    sa.text(
                        "INSERT INTO users (id, email, disabled, created_at) "
                        "VALUES ('u1', 'kept@example.test', 0, '2026-01-01 00:00:00')"
                    )
                )
            async with engine.connect() as conn:
                names = await conn.run_sync(lambda c: sa.inspect(c).get_table_names())
            assert ServerHeartbeat.__tablename__ not in names

            await init_models(engine)  # what startup does

            async with engine.connect() as conn:
                names = await conn.run_sync(lambda c: sa.inspect(c).get_table_names())
                kept = (await conn.execute(sa.text("SELECT email FROM users"))).all()
            assert ServerHeartbeat.__tablename__ in names
            assert [row[0] for row in kept] == ["kept@example.test"]  # existing data untouched
            sessionmaker = async_sessionmaker(bind=engine, expire_on_commit=False)
            await write_heartbeat(sessionmaker, T)
            assert await _heartbeat(sessionmaker) == T
        finally:
            await engine.dispose()


class TestLifespanOrdering:
    async def test_recovery_runs_before_the_tick_starts_and_extends_the_lease(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        down_since = utcnow() - timedelta(seconds=DOWNTIME)
        queue_id, n_id, _ = await _seed_assigned(
            file_sessionmaker,
            lease_expires_at=down_since + timedelta(seconds=60),
            assigned_at=down_since,
        )
        await write_heartbeat(file_sessionmaker, down_since)
        log: list[str] = []

        async def spy_recover(*args: Any, **kwargs: Any) -> RecoveryResult:
            result = await recover_after_downtime(*args, **kwargs)
            log.append("recover")
            return result

        class _Task:
            async def stop(self) -> None:
                log.append("stop:tick")

        def fake_tick_start(*_args: Any, **_kwargs: Any) -> _Task:
            log.append("start:tick")
            return _Task()

        monkeypatch.setattr("agentboard.wiring.recover_after_downtime", spy_recover)
        monkeypatch.setattr("agentboard.rotation.tick.start", fake_tick_start)
        app = build_app(file_sessionmaker)
        async with app.router.lifespan_context(app):
            assert log[:2] == ["recover", "start:tick"]
            lease = (await _queue(file_sessionmaker, queue_id)).lease_expires_at
            assert lease is not None
            assert lease > utcnow() + timedelta(seconds=30)  # was 9+ minutes in the past
            heartbeat = await _heartbeat(file_sessionmaker)
            assert heartbeat is not None
            assert heartbeat > down_since + timedelta(seconds=DOWNTIME - 5)
        assert (await _member(file_sessionmaker, n_id)).consecutive_misses == 0
        assert log[-1] == "stop:tick"

    async def test_recovery_on_a_fresh_database_is_a_no_op_that_writes_the_first_heartbeat(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        assert await _heartbeat(file_sessionmaker) is None
        app = build_app(file_sessionmaker)
        async with app.router.lifespan_context(app):
            assert await _heartbeat(file_sessionmaker) is not None

    async def test_a_failing_recovery_is_logged_and_does_not_block_startup(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        async def broken(*_args: Any, **_kwargs: Any) -> RecoveryResult:
            msg = "database is locked"
            raise RuntimeError(msg)

        monkeypatch.setattr("agentboard.wiring.recover_after_downtime", broken)
        app = build_app(file_sessionmaker)
        async with app.router.lifespan_context(app):
            pass  # the server started anyway
        # (the app's JSON logging owns the root handlers, so read the structured line from stderr)
        assert "rotation.recovery_failed" in capsys.readouterr().err


class TestParallelBatch:
    async def test_a_batch_is_paused_for_the_downtime(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """T-235: the leases of a parallel batch have no deadline of their own; extending the
        queue's `lease_expires_at` pauses them all. No miss is charged and both validators can still
        publish an observation made before the outage."""
        settings = settings_factory(goal_met_auto_leave=False)
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        before = await _queue(file_sessionmaker, world.queue_id)
        await write_heartbeat(file_sessionmaker, due + timedelta(seconds=20))

        result = await recover_after_downtime(
            file_sessionmaker, settings=settings, now=due + timedelta(seconds=20 + DOWNTIME)
        )

        assert result == RecoveryResult(downtime_seconds=DOWNTIME, leases_extended=1)
        after = await _queue(file_sessionmaker, world.queue_id)
        assert before.lease_expires_at is not None
        assert after.lease_expires_at == before.lease_expires_at + timedelta(seconds=DOWNTIME)
        assert after.assigned_at == before.assigned_at  # the batch identity does not move
        assert after.current_assignee_id is None
        assert [state for _, state in await leases(world, claim)] == [None, None]

        tick_at = due + timedelta(seconds=21 + DOWNTIME)
        await run_tick_once(file_sessionmaker, settings=settings, now=tick_at)
        for name in order:
            assert (await world.membership(name)).consecutive_misses == 0

        now = due + timedelta(seconds=30 + DOWNTIME)
        await asyncio.gather(
            world.publish_raw(order[0], now=now, payload=vote_payload(due)),
            world.publish_raw(order[1], now=now, payload=vote_payload(due, observed_after=4)),
        )
        assert (await world.update(claim)).consensus_agree == 2
