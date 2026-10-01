"""SQLite transaction handling in `agentboard.db` (BEGIN IMMEDIATE + explicit-BEGIN pattern).

Regression tests for two engine-level risks (agent-logs/coder-fx-3.md deviation 9,
coder-fx-5.md "retry on SQLite lock"):

- pysqlite's legacy implicit BEGIN only fires before INSERT/UPDATE/DELETE, so a SAVEPOINT
  (`begin_nested()`) issued as the *first* statement of a transaction started its own
  transaction and its RELEASE committed it: rolling back the outer transaction did not undo it.
- a read-then-write transaction that lost the race to another writer failed its lock upgrade
  with `database is locked`.

Concurrency tests use the temp-file engine (`file_engine`/`file_sessionmaker`): the shared
in-memory `StaticPool` engine cannot host concurrent writers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from agentboard.config import Settings
from agentboard.db import build_engine

RACERS = 15
ROUNDS = 5


@pytest.fixture
async def scratch_table(file_engine: AsyncEngine) -> None:
    async with file_engine.begin() as conn:
        await conn.execute(sa.text("CREATE TABLE scratch (id INTEGER PRIMARY KEY, v INTEGER)"))
        await conn.execute(sa.text("INSERT INTO scratch (id, v) VALUES (1, 0)"))


async def _scratch_value(sm: async_sessionmaker[AsyncSession], row_id: int = 1) -> int | None:
    async with sm() as session:
        result = await session.execute(
            sa.text("SELECT v FROM scratch WHERE id = :i"), {"i": row_id}
        )
        return result.scalar_one_or_none()


@pytest.mark.usefixtures("scratch_table")
class TestSavepointAtomicity:
    async def test_savepoint_first_is_undone_by_outer_rollback(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """`begin_nested()` as the very first statement must not commit on RELEASE."""
        async with file_sessionmaker() as session:
            await session.begin()
            async with session.begin_nested():
                await session.execute(sa.text("INSERT INTO scratch (id, v) VALUES (100, 1)"))
            await session.rollback()
        assert await _scratch_value(file_sessionmaker, 100) is None

    async def test_savepoint_after_dml_is_undone_by_outer_rollback(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with file_sessionmaker() as session:
            await session.begin()
            await session.execute(sa.text("UPDATE scratch SET v = 5 WHERE id = 1"))
            async with session.begin_nested():
                await session.execute(sa.text("INSERT INTO scratch (id, v) VALUES (101, 1)"))
            await session.rollback()
        assert await _scratch_value(file_sessionmaker, 101) is None
        assert await _scratch_value(file_sessionmaker, 1) == 0

    async def test_failed_savepoint_rolls_back_only_itself(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with file_sessionmaker() as session, session.begin():
            await session.execute(sa.text("INSERT INTO scratch (id, v) VALUES (102, 1)"))
            with pytest.raises(RuntimeError):
                async with session.begin_nested():
                    await session.execute(sa.text("INSERT INTO scratch (id, v) VALUES (103, 1)"))
                    raise RuntimeError
        assert await _scratch_value(file_sessionmaker, 102) == 1
        assert await _scratch_value(file_sessionmaker, 103) is None


@pytest.mark.usefixtures("scratch_table")
class TestConcurrentReadThenWrite:
    async def _race(
        self, sm: async_sessionmaker[AsyncSession], *, savepoint_first: bool
    ) -> list[BaseException]:
        async def racer() -> None:
            async with sm() as session, session.begin():
                if savepoint_first:
                    async with session.begin_nested():
                        await self._read_then_write(session)
                else:
                    await self._read_then_write(session)

        errors: list[BaseException] = []
        for _ in range(ROUNDS):
            results = await asyncio.gather(
                *(racer() for _ in range(RACERS)), return_exceptions=True
            )
            errors.extend(r for r in results if isinstance(r, BaseException))
        return errors

    @staticmethod
    async def _read_then_write(session: AsyncSession) -> None:
        value = (await session.execute(sa.text("SELECT v FROM scratch WHERE id = 1"))).scalar_one()
        await asyncio.sleep(0)  # let the other racers interleave between the read and the write
        await session.execute(sa.text("UPDATE scratch SET v = :v WHERE id = 1"), {"v": value + 1})

    @pytest.mark.parametrize("savepoint_first", [False, True])
    async def test_racers_never_hit_database_is_locked(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], savepoint_first: bool
    ) -> None:
        errors = await self._race(file_sessionmaker, savepoint_first=savepoint_first)
        assert errors == []
        # Every racer's read saw the previous racer's write (transactions are serialised):
        # no lost update, so the counter equals the number of racers.
        assert await _scratch_value(file_sessionmaker) == RACERS * ROUNDS


class TestSqliteOnlyListeners:
    async def test_sqlite_engine_emits_begin_immediate_and_disables_driver_begin(
        self, file_engine: AsyncEngine
    ) -> None:
        statements: list[str] = []

        @sa.event.listens_for(file_engine.sync_engine, "before_cursor_execute")
        def _record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
            statements.append(statement)

        async with file_engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))
            raw = await conn.get_raw_connection()
            assert raw.driver_connection is not None
            assert raw.driver_connection.isolation_level is None
            assert raw.driver_connection.in_transaction is True
            pragmas = {
                name: (await conn.execute(sa.text(f"PRAGMA {name}"))).scalar_one()
                for name in ("foreign_keys", "busy_timeout", "journal_mode")
            }
        assert statements[0] == "BEGIN IMMEDIATE"
        assert pragmas == {"foreign_keys": 1, "busy_timeout": 5000, "journal_mode": "wal"}

    async def test_postgres_engine_gets_no_sqlite_listeners(
        self, settings_factory: Callable[..., Settings]
    ) -> None:
        url = "postgresql+asyncpg://user:pw@localhost/agentboard"
        bare = create_async_engine(url)  # dialect's own listeners only
        built = build_engine(settings_factory(database_url=url))  # lazy: nothing connects
        try:
            assert built.sync_engine.dialect.name == "postgresql"
            assert len(built.sync_engine.dispatch.begin) == 0
            assert len(built.sync_engine.pool.dispatch.connect) == len(
                bare.sync_engine.pool.dispatch.connect
            )
        finally:
            await built.dispose()
            await bare.dispose()

    async def test_sqlite_engine_has_the_extra_listeners(
        self, settings_factory: Callable[..., Settings], tmp_path: Path
    ) -> None:
        url = f"sqlite+aiosqlite:///{tmp_path / 'listeners.db'}"
        bare = create_async_engine(url)
        built = build_engine(settings_factory(database_url=url))
        try:
            assert len(built.sync_engine.dispatch.begin) == 1
            assert len(bare.sync_engine.dispatch.begin) == 0
            assert len(built.sync_engine.pool.dispatch.connect) == (
                len(bare.sync_engine.pool.dispatch.connect) + 1
            )
        finally:
            await built.dispose()
            await bare.dispose()
