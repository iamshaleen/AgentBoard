"""Database plumbing: UTC timestamps, SQLite-only listeners, naming convention (plan P1.6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, select
from sqlalchemy.dialects import sqlite
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from agents_collective.config import get_settings
from agents_collective.db import (
    Base,
    UTCDateTime,
    build_engine,
    build_engine_from_url,
    get_engine,
    get_session,
    reset_engine_state,
    to_aware_utc,
    utcnow,
)

# A probe table on its own MetaData, so it never reaches Base.metadata (migrations and drift
# checks in later tasks must not see it).
_PROBE_METADATA = MetaData()
_PROBE = Table(
    "ac_probe_t05",
    _PROBE_METADATA,
    Column("id", Integer, primary_key=True),
    Column("at", UTCDateTime(), nullable=False),
)
_AWARE = datetime(2026, 10, 28, 15, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))


async def _round_trip(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(_PROBE_METADATA.create_all)
    try:
        async with engine.begin() as conn:
            await conn.execute(_PROBE.insert().values(id=1, at=_AWARE))
        async with engine.connect() as conn:
            stored = (await conn.execute(select(_PROBE.c.at).where(_PROBE.c.id == 1))).scalar_one()
        assert stored == _AWARE
        assert stored.utcoffset() == timedelta(0)
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(_PROBE_METADATA.drop_all)


def test_naive_datetime_is_refused() -> None:
    with pytest.raises(ValueError, match="naive"):
        UTCDateTime().process_bind_param(datetime(2026, 10, 28, 15, 30), sqlite.dialect())


async def test_aware_round_trip_sqlite(file_engine: AsyncEngine) -> None:
    await _round_trip(file_engine)


@pytest.mark.postgres
async def test_aware_round_trip_postgres(pg_engine: AsyncEngine) -> None:
    await _round_trip(pg_engine)


async def test_begin_immediate_only_on_sqlite() -> None:
    sqlite_engine = build_engine_from_url("sqlite+aiosqlite:///:memory:")
    other_engine = build_engine_from_url("postgresql+asyncpg://user:pw@127.0.0.1:1/collective")
    try:
        # The SQLite begin listener is attached only to SQLite engines (no connection is made).
        assert bool(sqlite_engine.sync_engine.dispatch.begin)
        assert not bool(other_engine.sync_engine.dispatch.begin)
    finally:
        await sqlite_engine.dispose()
        await other_engine.dispose()


def test_naming_convention_is_set() -> None:
    assert dict(Base.metadata.naming_convention) == {
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }


# --- Coverage follow-up (P1-T08/T11 gate): see the tests below.


def test_utcnow_is_timezone_aware_utc() -> None:
    now = utcnow()
    assert now.utcoffset() == timedelta(0)


def test_to_aware_utc_reads_naive_values_as_utc() -> None:
    assert to_aware_utc(datetime(2026, 1, 1, 12)) == datetime(2026, 1, 1, 12, tzinfo=UTC)


def test_to_aware_utc_converts_an_aware_value_to_the_same_instant() -> None:
    local = datetime(2026, 1, 1, 17, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    converted = to_aware_utc(local)
    assert converted == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert converted.utcoffset() == timedelta(0)


def test_utc_datetime_passes_none_through_both_ways() -> None:
    column_type = UTCDateTime()
    dialect = sqlite.dialect()
    assert column_type.process_bind_param(None, dialect) is None
    assert column_type.process_result_value(None, dialect) is None


def test_build_engine_defaults_to_the_settings_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("COLLECTIVE_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'd.db'}")
    get_settings.cache_clear()
    engine = build_engine()
    assert str(engine.url).endswith("d.db")


async def test_get_session_yields_a_session_on_the_process_engine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("COLLECTIVE_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'g.db'}")
    get_settings.cache_clear()
    reset_engine_state()
    try:
        assert str(get_engine().url).endswith("g.db")
        generator = get_session()
        session = await generator.__anext__()
        assert isinstance(session, AsyncSession)
        await generator.aclose()
    finally:
        reset_engine_state()


async def test_engine_hides_bound_parameters_even_on_real_driver_failure(tmp_path: Path) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    from agents_collective.db import build_engine_from_url

    engine = build_engine_from_url(f"sqlite+aiosqlite:///{tmp_path / 'hidden.db'}")
    marker = "synthetic-parameter-hash-" + "a" * 64
    try:
        assert engine.sync_engine.hide_parameters is True
        with pytest.raises(SQLAlchemyError) as raised:
            async with engine.begin() as conn:
                await conn.execute(
                    text("SELECT * FROM missing WHERE key_hash=:hash"), {"hash": marker}
                )
        assert marker not in str(raised.value)
    finally:
        await engine.dispose()
