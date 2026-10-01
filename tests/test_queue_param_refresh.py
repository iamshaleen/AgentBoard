# ruff: noqa: PLR2004 - literal seconds are the expected derived values in these assertions
"""The server's CURRENT settings are the single source of every queue's effective interval/lease
(DESIGN_ADDENDUM §2, T-116 / DR-3): recomputed for every non-archived queue at server startup, and
the operator CLI never derives them itself (it enqueues the affected queues in
`queue_param_refresh` for the rotation tick, which recomputes them with the server's settings).

File-backed SQLite (real, independent connections) throughout.
"""

from __future__ import annotations

import asyncio
import io
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import admin
from agentboard.config import Settings, get_settings
from agentboard.db import Base, build_engine, init_models, utcnow
from agentboard.models import Membership, QueueParamRefresh, TaskQueue
from agentboard.queue_params import (
    RecomputeResult,
    enqueue_param_refresh,
    process_param_refresh,
    recompute_all_queue_params,
    recompute_effective_params,
)
from agentboard.rotation.recovery import RecoveryResult, recover_after_downtime, write_heartbeat
from agentboard.rotation.tick import run_tick_once
from tests.api_harness import build_app, make_actor, make_client, rest_create_queue
from tests.factories import make_agent, make_membership, make_queue

NOW = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)

#: A different environment from the default one: default vote 1200 s, leases interval // 2.
CHANGED = {"default_check_interval_seconds": 1200, "queue_lease_divisor": 2}


async def _seed(
    sm: async_sessionmaker[AsyncSession],
    votes: list[int | None],
    *,
    interval: int = 900,
    lease: int = 300,
    **queue_fields: Any,
) -> str:
    """A queue with one active member per vote and the given STORED params (a stale cache)."""
    async with sm() as session:
        queue = await make_queue(
            session, now=NOW, check_interval_seconds=interval, lease_seconds=lease, **queue_fields
        )
        for vote in votes:
            agent = await make_agent(session)
            await make_membership(
                session, queue=queue, agent=agent, requested_interval_seconds=vote
            )
        await session.commit()
        return queue.id


async def _params(sm: async_sessionmaker[AsyncSession], queue_id: str) -> tuple[int, int]:
    async with sm() as session:
        row = (
            await session.execute(
                sa.select(TaskQueue.check_interval_seconds, TaskQueue.lease_seconds).where(
                    TaskQueue.id == queue_id
                )
            )
        ).one()
        return row[0], row[1]


async def _refresh_ids(sm: async_sessionmaker[AsyncSession]) -> list[str]:
    async with sm() as session:
        return sorted((await session.execute(sa.select(QueueParamRefresh.queue_id))).scalars())


class TestStartupRecompute:
    async def test_restart_with_changed_settings_gives_every_queue_the_new_params(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        defaults_only = await _seed(file_sessionmaker, [None, None])  # stored 900 / 300
        voted = await _seed(file_sessionmaker, [300, 300, 3600])  # lower median 300
        new = settings_factory(**CHANGED)
        result = await recompute_all_queue_params(file_sessionmaker, settings=new)
        assert result == RecomputeResult(queues=2, changed=2)
        assert await _params(file_sessionmaker, defaults_only) == (1200, 600)  # default vote 1200
        assert await _params(file_sessionmaker, voted) == (300, 150)  # lease = 300 // 2

    async def test_it_is_idempotent_and_a_no_op_when_the_settings_did_not_change(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        queue_id = await _seed(file_sessionmaker, [None, 1200])  # lower median 900
        same = settings_factory()
        first = await recompute_all_queue_params(file_sessionmaker, settings=same)
        assert first == RecomputeResult(queues=1, changed=0)  # 900/300 already matches
        assert await _params(file_sessionmaker, queue_id) == (900, 300)
        new = settings_factory(**CHANGED)
        assert (await recompute_all_queue_params(file_sessionmaker, settings=new)).changed == 1
        assert (await recompute_all_queue_params(file_sessionmaker, settings=new)).changed == 0

    async def test_archived_and_memberless_queues_keep_their_stored_values(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        archived = await _seed(file_sessionmaker, [None], archived_at=NOW)
        memberless = await _seed(file_sessionmaker, [], next_check_due_at=None)
        live = await _seed(file_sessionmaker, [None])
        result = await recompute_all_queue_params(
            file_sessionmaker, settings=settings_factory(**CHANGED)
        )
        assert result == RecomputeResult(queues=2, changed=1)  # archived queue not even looked at
        assert await _params(file_sessionmaker, archived) == (900, 300)
        assert await _params(file_sessionmaker, memberless) == (900, 300)
        assert await _params(file_sessionmaker, live) == (1200, 600)

    async def test_it_is_batched(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        ids = [await _seed(file_sessionmaker, [None]) for _ in range(5)]
        result = await recompute_all_queue_params(
            file_sessionmaker, settings=settings_factory(**CHANGED), batch_size=2
        )
        assert result == RecomputeResult(queues=5, changed=5)
        assert {await _params(file_sessionmaker, i) for i in ids} == {(1200, 600)}


class TestLifespan:
    async def test_a_restart_with_changed_environment_settings_updates_the_queue_at_startup(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        alice = await make_actor(file_sessionmaker, "alice")
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            created = await rest_create_queue(client, alice)
            queue_id = created.json()["id"]
            detail = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
            assert (detail["check_interval_seconds"], detail["lease_seconds"]) == (900, 300)

        # "restart" with different QUEUE_* settings
        monkeypatch.setenv("DEFAULT_CHECK_INTERVAL_SECONDS", "1200")
        monkeypatch.setenv("QUEUE_LEASE_DIVISOR", "2")
        get_settings.cache_clear()
        try:
            restarted = build_app(file_sessionmaker)
            async with restarted.router.lifespan_context(restarted), make_client(restarted) as c:
                detail = (await c.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
                assert (detail["check_interval_seconds"], detail["lease_seconds"]) == (1200, 600)
        finally:
            monkeypatch.undo()
            get_settings.cache_clear()

    async def test_recompute_runs_after_recovery_and_before_the_tick_and_recovery_stays_correct(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        down_since = utcnow() - timedelta(seconds=600)
        queue_id = await _seed(file_sessionmaker, [None, None])
        async with file_sessionmaker() as session:
            member = (
                await session.execute(
                    sa.select(Membership.id).where(Membership.queue_id == queue_id).limit(1)
                )
            ).scalar_one()
            await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id == queue_id)
                .values(
                    worker_state="ASSIGNED",
                    current_assignee_id=member,
                    assigned_at=down_since,
                    lease_expires_at=down_since + timedelta(seconds=60),
                    next_check_due_at=None,
                )
            )
            await session.commit()
        await write_heartbeat(file_sessionmaker, down_since)
        log: list[str] = []

        async def spy_recover(*args: Any, **kwargs: Any) -> RecoveryResult:
            log.append("recover")
            return await recover_after_downtime(*args, **kwargs)

        async def spy_recompute(*args: Any, **kwargs: Any) -> RecomputeResult:
            log.append("recompute")
            return await recompute_all_queue_params(*args, **kwargs)

        class _Ticker:
            async def stop(self) -> None:
                return None

        def fake_tick_start(*_args: Any, **_kwargs: Any) -> _Ticker:
            log.append("start:tick")
            return _Ticker()

        monkeypatch.setattr("agentboard.wiring.recover_after_downtime", spy_recover)
        monkeypatch.setattr("agentboard.wiring.recompute_all_queue_params", spy_recompute)
        monkeypatch.setattr("agentboard.rotation.tick.start", fake_tick_start)
        monkeypatch.setenv("DEFAULT_CHECK_INTERVAL_SECONDS", "1200")
        get_settings.cache_clear()
        try:
            app = build_app(file_sessionmaker)
            async with app.router.lifespan_context(app):
                assert log[:3] == ["recover", "recompute", "start:tick"]
        finally:
            monkeypatch.undo()
            get_settings.cache_clear()
        # recovery still paused the running lease (charged no miss) ...
        async with file_sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id)
            assert queue is not None
            assert queue.lease_expires_at is not None
            assert queue.lease_expires_at > utcnow() + timedelta(seconds=30)
        # ... and the new params landed
        assert await _params(file_sessionmaker, queue_id) == (1200, 400)

    async def test_a_failing_recompute_is_logged_and_does_not_block_startup(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        async def broken(*_args: Any, **_kwargs: Any) -> RecomputeResult:
            msg = "database is locked"
            raise RuntimeError(msg)

        monkeypatch.setattr("agentboard.wiring.recompute_all_queue_params", broken)
        app = build_app(file_sessionmaker)
        async with app.router.lifespan_context(app):
            pass  # the server started anyway
        assert "queue.params_recompute_failed" in capsys.readouterr().err

    async def test_startup_creates_the_refresh_table_in_a_database_of_the_old_schema(
        self, tmp_path: Path, settings_factory: Callable[..., Settings]
    ) -> None:
        url = f"sqlite+aiosqlite:///{tmp_path / 'old.db'}"
        engine = build_engine(settings_factory(database_url=url))
        try:
            old_tables = [
                table
                for name, table in Base.metadata.tables.items()
                if name != QueueParamRefresh.__tablename__
            ]
            async with engine.begin() as conn:
                await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old_tables))
                await conn.execute(
                    sa.text(
                        "INSERT INTO agents (id, display_name, key_prefix, key_hash, disabled, "
                        "created_at) VALUES ('a1', 'kept', 'pfx', 'h', 0, '2026-01-01 00:00:00')"
                    )
                )
            async with engine.connect() as conn:
                names = await conn.run_sync(lambda c: sa.inspect(c).get_table_names())
            assert QueueParamRefresh.__tablename__ not in names

            await init_models(engine)  # what startup does

            async with engine.connect() as conn:
                names = await conn.run_sync(lambda c: sa.inspect(c).get_table_names())
                kept = (await conn.execute(sa.text("SELECT display_name FROM agents"))).all()
            assert QueueParamRefresh.__tablename__ in names
            assert [row[0] for row in kept] == ["kept"]  # existing data untouched
            sm = async_sessionmaker(bind=engine, expire_on_commit=False)
            queue_id = await _seed(sm, [None])
            async with sm() as session:
                await enqueue_param_refresh(session, [queue_id])
                await session.commit()
            assert await _refresh_ids(sm) == [queue_id]
        finally:
            await engine.dispose()


class TestRefreshTable:
    async def test_enqueue_is_idempotent_one_row_per_queue(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        q1 = await _seed(file_sessionmaker, [None])
        q2 = await _seed(file_sessionmaker, [None])
        for _ in range(3):
            async with file_sessionmaker() as session:
                await enqueue_param_refresh(session, [q1, q2, q1])
                await session.commit()
        assert await _refresh_ids(file_sessionmaker) == sorted([q1, q2])

    async def test_the_tick_drains_the_table_with_the_servers_settings_and_is_idempotent(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        queue_id = await _seed(file_sessionmaker, [None, None])  # stored 900 / 300
        async with file_sessionmaker() as session:
            await enqueue_param_refresh(session, [queue_id])
            await session.commit()
        server = settings_factory(**CHANGED)
        await run_tick_once(file_sessionmaker, settings=server, now=NOW)
        assert await _params(file_sessionmaker, queue_id) == (1200, 600)
        assert await _refresh_ids(file_sessionmaker) == []
        await run_tick_once(file_sessionmaker, settings=server, now=NOW)  # nothing left: no-op
        assert await _params(file_sessionmaker, queue_id) == (1200, 600)
        assert await process_param_refresh(file_sessionmaker, settings=server) == 0

    async def test_a_refresh_for_a_queue_that_no_longer_exists_or_is_empty_is_just_drained(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        empty = await _seed(file_sessionmaker, [], next_check_due_at=None)
        async with file_sessionmaker() as session:
            await enqueue_param_refresh(session, [empty, "no-such-queue"])
            await session.commit()
        drained = await process_param_refresh(file_sessionmaker, settings=settings_factory())
        assert drained == 2
        assert await _refresh_ids(file_sessionmaker) == []
        assert await _params(file_sessionmaker, empty) == (900, 300)

    async def test_a_failing_recompute_keeps_the_row_and_never_breaks_the_tick(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        queue_id = await _seed(file_sessionmaker, [None])
        async with file_sessionmaker() as session:
            await enqueue_param_refresh(session, [queue_id])
            await session.commit()

        async def broken(*_args: Any, **_kwargs: Any) -> None:
            msg = "boom"
            raise RuntimeError(msg)

        monkeypatch.setattr("agentboard.queue_params.recompute_effective_params", broken)
        await run_tick_once(file_sessionmaker, settings=settings_factory(**CHANGED), now=NOW)
        assert await _refresh_ids(file_sessionmaker) == [queue_id]  # retried on the next pass
        monkeypatch.undo()
        await run_tick_once(file_sessionmaker, settings=settings_factory(**CHANGED), now=NOW)
        assert await _refresh_ids(file_sessionmaker) == []
        assert await _params(file_sessionmaker, queue_id) == (1200, 600)

    async def test_a_failing_drain_never_breaks_the_tick(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """A due queue is still advanced when the refresh table cannot be drained."""
        async with file_sessionmaker() as session:
            queue = await make_queue(session, now=NOW)  # due now, no member: goes dormant
            await session.commit()
            queue_id = queue.id

        async def broken(*_args: Any, **_kwargs: Any) -> int:
            msg = "database is locked"
            raise RuntimeError(msg)

        monkeypatch.setattr("agentboard.rotation.tick.process_param_refresh", broken)
        processed = await run_tick_once(file_sessionmaker, settings=settings_factory(), now=NOW)
        assert processed == 1
        assert "rotation.param_refresh_failed" in capsys.readouterr().err
        async with file_sessionmaker() as session:
            row = await session.get(TaskQueue, queue_id)
            assert row is not None
            assert row.next_check_due_at is None  # advanced: no member -> dormant


class TestCliDoesNotComputeQueueParams:
    async def _world(self, sm: async_sessionmaker[AsyncSession]) -> tuple[str, str, str]:
        """A queue with votes 300 / 1200 / 3600 (stored 1200 / 400 from the SERVER's defaults);
        returns `(queue_id, agent_id_of_the_300_voter, agent_id_of_the_1200_voter)`."""
        async with sm() as session:
            queue = await make_queue(
                session, now=NOW, check_interval_seconds=1200, lease_seconds=400
            )
            agents = []
            for vote in (300, 1200, 3600):
                agent = await make_agent(session)
                await make_membership(
                    session, queue=queue, agent=agent, requested_interval_seconds=vote
                )
                agents.append(agent.id)
            await session.commit()
            return queue.id, agents[0], agents[1]

    async def test_disable_with_a_different_environment_leaves_the_servers_values_in_place(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """Before T-116 the CLI's own settings (here a 600 s interval cap) were persisted
        (1200 -> 600); now the stored values stay the server's until its tick recomputes."""
        queue_id, voter_300, _ = await self._world(file_sessionmaker)
        cli_env = settings_factory(
            default_check_interval_seconds=300, queue_max_interval_seconds=600
        )
        out = io.StringIO()
        code = await admin.run(
            ["disable-agent", voter_300, "--reason", "probe"],
            sessionmaker=file_sessionmaker,
            out=out,
            operator="ops",
            settings=cli_env,
        )
        assert code == admin.EXIT_OK
        assert await _params(file_sessionmaker, queue_id) == (1200, 400)  # NOT the CLI's 600 / 200
        assert await _refresh_ids(file_sessionmaker) == [queue_id]

        server = settings_factory()  # the server's environment
        await run_tick_once(file_sessionmaker, settings=server, now=NOW)
        # lower median of the remaining votes [1200, 3600], computed with the server's clamps
        assert await _params(file_sessionmaker, queue_id) == (1200, 400)
        assert await _refresh_ids(file_sessionmaker) == []

    async def test_the_tick_applies_the_servers_settings_not_the_clis(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        queue_id, voter_300, _ = await self._world(file_sessionmaker)
        cli_env = settings_factory(
            default_check_interval_seconds=300, queue_max_interval_seconds=600
        )
        code = await admin.run(
            ["disable-agent", voter_300, "--reason", "probe"],
            sessionmaker=file_sessionmaker,
            out=io.StringIO(),
            operator="ops",
            settings=cli_env,
        )
        assert code == admin.EXIT_OK
        server = settings_factory(queue_lease_divisor=2)  # differs from the CLI AND the defaults
        await run_tick_once(file_sessionmaker, settings=server, now=NOW)
        assert await _params(file_sessionmaker, queue_id) == (1200, 600)

    async def test_enable_agent_enqueues_nothing(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        _, voter_300, _ = await self._world(file_sessionmaker)
        for command in ("disable-agent", "enable-agent"):
            await admin.run(
                [command, voter_300, "--reason", "x"],
                sessionmaker=file_sessionmaker,
                out=io.StringIO(),
                operator="ops",
                settings=settings_factory(),
            )
        assert len(await _refresh_ids(file_sessionmaker)) == 1  # only the disable's queue

    async def test_the_real_cli_process_with_another_environment_persists_nothing_of_its_own(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        tmp_path: Path,
    ) -> None:
        queue_id, voter_300, _ = await self._world(file_sessionmaker)
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() not in {name.upper() for name in Settings.model_fields}
        }
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{tmp_path / 'agentboard.db'}"
        env.update(
            DEFAULT_CHECK_INTERVAL_SECONDS="300",
            QUEUE_MAX_INTERVAL_SECONDS="600",
            QUEUE_MAX_LEASE_SECONDS="100",
        )
        result = await asyncio.to_thread(
            subprocess.run,  # fixed argv, no shell
            [sys.executable, "-m", "agentboard.admin", "disable-agent", voter_300, "--reason", "p"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env=env,
        )
        assert result.returncode == 0, result.stderr
        assert "QUEUE_" not in result.stderr
        assert await _params(file_sessionmaker, queue_id) == (1200, 400)
        assert await _refresh_ids(file_sessionmaker) == [queue_id]
        await run_tick_once(file_sessionmaker, settings=settings_factory(), now=NOW)
        assert await _params(file_sessionmaker, queue_id) == (1200, 400)
        assert await _refresh_ids(file_sessionmaker) == []


class TestInProcessEventsStillRecompute:
    async def test_recompute_effective_params_is_the_same_rule_from_both_import_paths(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        from agentboard.services import queue_params as legacy

        assert legacy.recompute_effective_params is recompute_effective_params
        queue_id = await _seed(file_sessionmaker, [None])
        async with file_sessionmaker() as session:
            assert await recompute_effective_params(
                session, queue_id, settings=settings_factory(**CHANGED)
            ) == (1200, 600)
            await session.commit()
        assert await _params(file_sessionmaker, queue_id) == (1200, 600)
