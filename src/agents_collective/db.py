"""Async SQLAlchemy 2.0 engine and session plumbing for Agents Collective (plan P1.6).

- `Base` is the declarative base for every `ac_*` table. Its `MetaData` names constraints
  deterministically, so Alembic autogenerate and drift checks see stable names.
- `UTCDateTime` is the only timestamp column type. It stores UTC and returns aware UTC values.
- `build_engine_from_url` installs the SQLite listeners (pragmas, `BEGIN IMMEDIATE`) only for
  SQLite URLs. Other dialects get no listeners.
- `get_engine`, `get_sessionmaker` and `get_session` are cached process-wide accessors.
  `reset_engine_state` clears them (tests and admin tooling).

`check_revision` lives in `agents_collective.migrations`, not here, to avoid an import cycle
(plan section 4.5).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import DateTime, Dialect, MetaData, event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from agents_collective.config import CollectiveSettings, get_settings

_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Shared declarative base for all Collective ORM models."""

    metadata = MetaData(naming_convention=_NAMING_CONVENTION)


# Copied from src/agentboard/db.py:42-130 at 9f1069e; maintained independently (ledger row D1).
def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC `datetime`.

    All timestamp columns store tz-aware UTC values (ARCHITECTURE §4); never use
    naive `datetime.utcnow()`.
    """
    return datetime.now(UTC)


def to_aware_utc(value: datetime) -> datetime:
    """Return `value` as a timezone-aware UTC `datetime` (same instant).

    Aware values are converted with `astimezone(UTC)` (never merely relabelled, which
    was the CR-2 bug); naive values are interpreted as UTC (a naive value can only
    come from a driver that dropped the offset of a UTC value).
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """`DateTime(timezone=True)` that stores UTC and always returns aware UTC.

    - On write, aware values are converted with `astimezone(UTC)`; **naive values are
      rejected** with `ValueError` (no code path may write a naive timestamp).
    - On read, values come back aware UTC on every dialect (SQLite returns naive
      wall-clock values, Postgres aware ones in the session zone).
    """

    impl = DateTime
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(timezone=True)

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            msg = "naive datetime is not allowed; pass a timezone-aware datetime"
            raise ValueError(msg)
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return to_aware_utc(value)


def _install_sqlite_listeners(engine: AsyncEngine) -> None:
    """Attach the SQLite-only connect/begin listeners to `engine` (never call for other dialects).

    Transaction handling follows SQLAlchemy's documented pysqlite/aiosqlite recipe ("Serializable
    isolation / Savepoints / Transactional DDL", https://docs.sqlalchemy.org/en/20/dialects/
    sqlite.html#serializable-isolation-savepoints-transactional-ddl): the driver's legacy
    implicit-BEGIN behaviour is switched off (`isolation_level = None`) and we emit `BEGIN`
    ourselves in the `begin` event. Without this, pysqlite only opens a transaction before
    INSERT/UPDATE/DELETE, so a SAVEPOINT (`session.begin_nested()`) issued as the *first*
    statement starts its own transaction and RELEASE commits it - breaking the atomicity of
    composed units (publish, rotation guards, create-or-get) - and a read-then-write
    transaction can fail its lock upgrade with `database is locked`.

    We emit `BEGIN IMMEDIATE` (not the recipe's plain `BEGIN`) so every transaction takes the
    write lock up front and waits on `busy_timeout` instead of failing on lock upgrade.
    Trade-off: write transactions - and read-only sessions started through the same path -
    are serialised. SQLite is the single-process MVP database (writes are single-writer
    anyway); a Postgres deployment is unaffected because these listeners are not installed
    for any other dialect.
    """

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        # Disable the driver's own BEGIN handling (aiosqlite: set on the adapted connection,
        # which forwards to the underlying sqlite3 connection).
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        # busy_timeout first so the WAL switch below also waits on a busy database.
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    @event.listens_for(engine.sync_engine, "begin")
    def _begin_immediate(conn: Any) -> None:
        conn.exec_driver_sql("BEGIN IMMEDIATE")


def build_engine_from_url(url: str) -> AsyncEngine:
    """Create an async engine for `url`. SQLite URLs also get the connect and begin listeners."""
    engine = create_async_engine(url, hide_parameters=True)
    if engine.sync_engine.dialect.name == "sqlite":
        _install_sqlite_listeners(engine)
    return engine


def build_engine(settings: CollectiveSettings | None = None) -> AsyncEngine:
    """Create the engine for `settings`, or for the process settings when `settings` is None."""
    resolved = settings if settings is not None else get_settings()
    return build_engine_from_url(resolved.database_url)


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    """Return the process-wide engine built from `COLLECTIVE_DATABASE_URL`."""
    return build_engine()


@lru_cache(maxsize=1)
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide sessionmaker bound to `get_engine()`."""
    return async_sessionmaker(get_engine())


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield one session per request. The caller commits."""
    async with get_sessionmaker()() as session:
        yield session


def reset_engine_state() -> None:
    """Forget the cached engine and sessionmaker. Does not dispose the engine."""
    get_sessionmaker.cache_clear()
    get_engine.cache_clear()
