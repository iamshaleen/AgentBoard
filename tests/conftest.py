"""Shared pytest fixtures (CODING_STANDARDS §9): an isolated in-memory SQLite DB per
test, plus an `AsyncSession` bound to it.

Every WP's test suite is expected to use these fixtures (or the `db_engine`/
`db_sessionmaker` building blocks) rather than hitting the process-wide singletons in
`agentboard.db`, so tests never share state or a real file on disk. `StaticPool` keeps
one physical `:memory:` connection alive for the engine's lifetime so every session
sees the same database (a plain in-memory SQLite DB is otherwise per-connection).

Also provided (T6 fix plan, FX-1):

- `settings_factory(**overrides)`: a `Settings` with the production defaults (ambient
  environment variables and any `.env` file are ignored) unless overridden.
- `file_engine` / `file_sessionmaker`: a temp-file SQLite engine (WAL, independent
  connections, no `StaticPool`) for race and commit-boundary tests; open one session per
  simulated caller with `async with file_sessionmaker() as session:` and re-read state
  through a *fresh* session to prove it was really committed.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import AsyncGenerator, Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from agentboard import health
from agentboard.config import Settings
from agentboard.db import build_engine

# Importing `agentboard.models` (not just `agentboard.db`) registers every table on
# `Base.metadata`, which `create_all` needs to see.
from agentboard.models import Base

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DB_SUFFIXES = (".db", ".db-wal", ".db-shm", ".db-journal")


def _repo_root_db_files() -> set[str]:
    return {p.name for p in _REPO_ROOT.iterdir() if p.name.endswith(_DB_SUFFIXES)}


def _sqlite_target(database: object) -> Path | None:
    """The file `sqlite3.connect(database)` would open, or None (in-memory / not a file)."""
    if not isinstance(database, str | bytes | os.PathLike):
        return None
    raw = os.fsdecode(database)
    if raw.startswith("file:"):  # URI form: drop the scheme and any ?query
        raw = unquote(urlparse(raw).path)
    if raw in ("", ":memory:"):
        return None
    return Path(os.path.abspath(raw))  # relative to the CWD, exactly like SQLite does


@pytest.fixture(scope="session", autouse=True)
def _hermetic_repo_root_db_guard() -> Iterator[None]:
    """T-133 - no test may touch a repo-root `*.db` (the developer's live database lives there;
    a test that falls back to the default `sqlite+aiosqlite:///./agentboard.db` would run against
    it, mask real defects, and corrupt the user's data - the T-119 failure mode).

    Two layers, neither of which reads, deletes or modifies those files:

    1. `sqlite3.connect` (what SQLAlchemy/aiosqlite call for every connection) is wrapped for the
       whole session: opening a file directly in the repo root whose name ends in `.db` raises
       at the source (the test fails at the offending line) and is also recorded, so a test that
       swallows the error still fails the run at session end. This keys on what *this* test
       session opened, so the developer's own server modifying its database during a run (mtime
       or size changes) can never cause a false alarm.
    2. A `*.db`, `*.db-wal`, `*.db-shm`, `*.db-journal` file that exists in the repo root at the
       end but not at the start was created during the run (e.g. by a subprocess the wrapper
       cannot see) and fails the run. Pre-existing files are deliberately not compared.
    """
    before = _repo_root_db_files()
    violations: list[str] = []
    real_connect = sqlite3.connect

    def guarded_connect(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        target = _sqlite_target(database)
        if target is not None and target.parent == _REPO_ROOT and target.name.endswith(".db"):
            violations.append(str(target.name))
            raise AssertionError(
                f"test opened the repo-root database {target.name!r}: tests must use an in-memory "
                "engine or a tmp_path database (see tests/conftest.py, T-133)"
            )
        connection: sqlite3.Connection = real_connect(database, *args, **kwargs)
        return connection

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sqlite3, "connect", guarded_connect)
        yield
    created = sorted(_repo_root_db_files() - before)
    problems = []
    if violations:
        problems.append(f"opened repo-root database file(s): {sorted(set(violations))}")
    if created:
        problems.append(f"created repo-root database file(s) during the run: {created}")
    if problems:
        pytest.fail("hermeticity guard (T-133): tests " + "; and ".join(problems), pytrace=False)


@pytest.fixture(autouse=True)
def _reset_loop_health() -> Iterator[None]:
    """`agentboard.health` is process-global state (T-132); isolate it per test."""
    health.reset()
    yield
    health.reset()


@pytest.fixture(scope="module")
def email_features() -> Iterator[None]:
    """Opt-in (T-192): run a whole test module with `EMAIL_FEATURES_ENABLED=true`, the email
    module's §18.10 / §18.11 behaviour. The default is off, so only the modules that test that
    behaviour request it (`pytestmark = pytest.mark.usefixtures("email_features")`). Module scope
    so it is in place before the function-scoped fixtures build settings and apps."""
    from agentboard.config import get_settings

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("EMAIL_FEATURES_ENABLED", "true")
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _pin_parallel_rounds(request: pytest.FixtureRequest) -> Iterator[None]:
    """T-235 (F1 FV-6): a test marked `parallel_rounds` tests the batch / seal faces, so it pins
    both `CONSENSUS_PARALLEL_VERIFICATION` and `CONSENSUS_SEAL_BATCHES` on, whatever the
    environment says (the rest of the suite is flag-agnostic and is re-run with both flags off)."""
    if request.node.get_closest_marker("parallel_rounds") is None:
        yield
        return
    from agentboard.config import get_settings

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CONSENSUS_PARALLEL_VERIFICATION", "true")
        patch.setenv("CONSENSUS_SEAL_BATCHES", "true")
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """A fresh in-memory SQLite engine with all tables created, torn down after the
    test."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_sessionmaker(
    db_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """A session factory bound to `db_engine`, for tests that need more than one
    independent session (e.g. concurrency tests using `asyncio.gather`)."""
    return async_sessionmaker(bind=db_engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def db_session(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    """A single `AsyncSession` for tests that only need one."""
    async with db_sessionmaker() as session:
        yield session


@pytest.fixture
def settings_factory(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Settings]:
    """Build `Settings` with production defaults, ignoring `.env` and ambient env vars (except
    the per-session mail outbox directory, so no test writes `./mail-outbox`)."""
    for name in Settings.model_fields:
        if name not in {"mail_outbox_dir", "email_features_enabled"}:
            monkeypatch.delenv(name.upper(), raising=False)

    def make(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)

    return make


@pytest_asyncio.fixture
async def file_engine(
    tmp_path: Path, settings_factory: Callable[..., Settings]
) -> AsyncGenerator[AsyncEngine, None]:
    """A temp-file SQLite engine (tables created) with genuinely independent connections."""
    settings = settings_factory(database_url=f"sqlite+aiosqlite:///{tmp_path / 'agentboard.db'}")
    engine = build_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def file_sessionmaker(file_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory for `file_engine`; every `async with file_sessionmaker()` is an
    independent connection/transaction (use it for race tests and fresh re-reads)."""
    return async_sessionmaker(bind=file_engine, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def _mail_outbox_in_tmp(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """§18.10.10: the default `MAIL_BACKEND=outbox` writes to a per-session temp directory, never
    to `./mail-outbox` in the repo."""
    from agentboard.config import get_settings  # after the env var is set

    outbox = tmp_path_factory.mktemp("mail-outbox")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MAIL_OUTBOX_DIR", str(outbox))
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()
