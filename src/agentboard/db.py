"""Async SQLAlchemy 2.0 engine/session plumbing (ARCHITECTURE §1, §4.8).

- `Base` is the single declarative base every model in `models/` inherits from.
- `get_session` is the FastAPI dependency (an async generator yielding an
  `AsyncSession`) that transport code depends on; tests override it via
  `app.dependency_overrides[get_session] = ...`.
- `UTCDateTime` is the only timestamp column type (DESIGN_ADDENDUM §3.1): it stores UTC
  and always returns tz-aware UTC values, so SQLite's offset-dropping `DateTime` can
  never shift an instant and no call site can forget to normalise.
- SQLite pragmas (`foreign_keys`, WAL, `busy_timeout`, `synchronous`) are applied on
  every new DBAPI connection so referential integrity and reasonable concurrency hold
  even though SQLite is a single-writer database. SQLite engines also emit an explicit
  `BEGIN IMMEDIATE` per transaction (see `_install_sqlite_listeners`) so SAVEPOINT-based
  atomic units are truly atomic and write-lock upgrades never fail. Swapping `DATABASE_URL`
  to Postgres changes none of the model code (§4.8).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import DateTime, Dialect, event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from agentboard.config import Settings, get_settings


class Base(DeclarativeBase):
    """Shared declarative base for all AgentBoard ORM models."""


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


def build_engine(settings: Settings | None = None, *, echo: bool = False) -> AsyncEngine:
    """Create a new async engine for `settings.database_url`.

    SQLite connections get the pragmas from ARCHITECTURE §4.8 applied on connect.
    Callers that need a dedicated engine (e.g. tests, or a pooled in-memory SQLite
    engine) should use this directly rather than the process-wide singleton below.
    """
    settings = settings or get_settings()
    engine = create_async_engine(settings.database_url, echo=echo, future=True)

    if engine.sync_engine.dialect.name == "sqlite":
        _install_sqlite_listeners(engine)

    return engine


@lru_cache
def get_engine() -> AsyncEngine:
    """Return the process-wide async engine singleton, building it on first use."""
    return build_engine()


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide session factory singleton."""
    return async_sessionmaker(bind=get_engine(), expire_on_commit=False)


def reset_engine_state() -> None:
    """Clear the process-wide engine/sessionmaker singleton caches.

    Intended for tests/tools that need a fresh engine bound to a different
    `DATABASE_URL` between test modules/processes. Does not `dispose()` the old
    engine — callers that already hold a reference to it should do that themselves
    first if they need a clean shutdown.
    """
    get_sessionmaker.cache_clear()
    get_engine.cache_clear()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a per-request `AsyncSession`.

    Commits are the caller's responsibility (services commit/rollback explicitly per
    CODING_STANDARDS §6); this dependency only guarantees the session is closed.
    """
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        yield session


async def init_models(engine: AsyncEngine | None = None) -> None:
    """Create all tables via `create_all`.

    v1 has no migrations: the schema is created on a fresh database (DESIGN_ADDENDUM
    intro, §8 CR-16); schema changes are applied by recreating the database.
    """
    engine = engine or get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
