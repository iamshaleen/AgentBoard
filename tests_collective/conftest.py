# Copied from tests/conftest.py at 9f1069e; maintained independently.
"""Collective test fixtures: the repo-root database guard (copied from the AgentBoard suite).

AgentBoard's root `tests/conftest.py` fixtures do not apply here (tests_collective is not under
`tests/`), so the T-133 guard is copied below. It also covers `agents_collective.db`, because the
guard matches every repo-root file ending in `.db`.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from agents_collective import models  # noqa: F401  (registers the ac_* tables on Base.metadata)
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import CollectiveSettings, get_settings
from agents_collective.db import (
    Base,
    _install_sqlite_listeners,
    build_engine_from_url,
    reset_engine_state,
)
from agents_collective.logging import _MANAGED_LOGGERS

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


@pytest.fixture
def collective_settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., CollectiveSettings]:
    """Factory for `CollectiveSettings` that ignores ambient `COLLECTIVE_*` env vars and any
    `.env.collective` file. Overrides are passed as keyword arguments to the model."""

    def make(**overrides: Any) -> CollectiveSettings:
        for key in list(os.environ):
            if key.startswith("COLLECTIVE_") and key != "COLLECTIVE_TEST_DATABASE_URL":
                monkeypatch.delenv(key)
        return CollectiveSettings(_env_file=None, **overrides)

    return make


@pytest.fixture(autouse=True)
def _isolate_collective_configuration(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ordinary tests never consume local env files or developer COLLECTIVE_* values."""
    test_database_url = os.environ.get("COLLECTIVE_TEST_DATABASE_URL")
    for key in list(os.environ):
        if key.startswith("COLLECTIVE_") and key != "COLLECTIVE_TEST_DATABASE_URL":
            monkeypatch.delenv(key)
    monkeypatch.setitem(CollectiveSettings.model_config, "env_file", None)
    get_settings.cache_clear()
    reset_engine_state()
    yield
    get_settings.cache_clear()
    reset_engine_state()
    if test_database_url is not None:
        monkeypatch.setenv("COLLECTIVE_TEST_DATABASE_URL", test_database_url)


@pytest.fixture(autouse=True)
def _deny_unexpected_auth_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default app adapters use a deny-all transport in tests; network tests inject mocks."""
    original = SupabaseAuthClient.__init__

    def blocked(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("unexpected external Supabase Auth request in unit tests")

    def isolated(
        self: SupabaseAuthClient,
        settings: CollectiveSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        original(
            self,
            settings,
            transport=transport or httpx.MockTransport(blocked),
            client=client,
        )

    monkeypatch.setattr(SupabaseAuthClient, "__init__", isolated)


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """`configure_logging` rewires the root and managed loggers; put them back after every test so
    no later test (or `caplog`) sees a JSON handler or `propagate=False` left behind."""
    loggers = [logging.getLogger(), *(logging.getLogger(name) for name in _MANAGED_LOGGERS)]
    saved = [(lg, list(lg.handlers), lg.level, lg.propagate) for lg in loggers]
    yield
    for lg, handlers, level, propagate in saved:
        lg.handlers = handlers
        lg.setLevel(level)
        lg.propagate = propagate


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def memory_engine() -> AsyncIterator[AsyncEngine]:
    """In-memory SQLite engine (one shared connection), with the SQLite listeners and all tables."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    _install_sqlite_listeners(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.exec_driver_sql("INSERT INTO ac_auth_admission (id) VALUES (1)")
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def file_engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    """Empty SQLite file engine under `tmp_path` (never the repo root). Tests upgrade it."""
    engine = build_engine_from_url(f"sqlite+aiosqlite:///{tmp_path / 'collective.db'}")
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def pg_engine() -> AsyncIterator[AsyncEngine]:
    """Postgres engine from `COLLECTIVE_TEST_DATABASE_URL`; skips the test when it is unset."""
    url = os.environ.get("COLLECTIVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("COLLECTIVE_TEST_DATABASE_URL is not set")
    engine = build_engine_from_url(url)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
async def isolated_auth_engine(
    request: pytest.FixtureRequest, tmp_path: Path
) -> AsyncIterator[AsyncEngine]:
    """Empty per-test store, including a private PG schema for destructive migration tests."""
    if request.param == "sqlite":
        engine = build_engine_from_url(f"sqlite+aiosqlite:///{tmp_path / 'auth.db'}")
        try:
            yield engine
        finally:
            await engine.dispose()
        return
    url = os.environ.get("COLLECTIVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("COLLECTIVE_TEST_DATABASE_URL is not set")
    # Name is generated here, never supplied by a developer or derived from a URL.
    schema = "p2a_test_" + uuid.uuid4().hex
    owner = build_engine_from_url(url)
    async with owner.begin() as conn:
        await conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    try:
        yield engine
    finally:
        await engine.dispose()
        async with owner.begin() as conn:
            await conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        await owner.dispose()


@pytest.fixture
def key_settings(collective_settings: Callable[..., CollectiveSettings]) -> CollectiveSettings:
    from cryptography.fernet import Fernet

    return collective_settings(
        supabase_url="https://aaaaaaaaaaaaaaaaaaaa.supabase.co",
        supabase_publishable_key="sb_publishable_synthetic",
        token_pepper="synthetic-pepper-not-private-" * 2,
        secret_enc_key=[Fernet.generate_key().decode()],
    )


@pytest_asyncio.fixture
async def key_store(
    isolated_auth_engine: AsyncEngine, key_settings: CollectiveSettings
) -> AsyncIterator[tuple[Any, CollectiveSettings, str, str]]:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.auth.sessions import resolve_user
    from agents_collective.migrations import upgrade_to_head_async

    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    owners = []
    for _ in range(2):
        owner = str(uuid.uuid4())
        user = await resolve_user(
            factory,
            key_settings,
            {
                "issuer": key_settings.supabase_url + "/auth/v1",
                "id": owner,
                "email": None,
                "display_name": "Synthetic owner",
            },
        )
        owners.append(user.id)
    yield factory, key_settings, owners[0], owners[1]


@pytest_asyncio.fixture
async def key_app(tmp_path: Path, key_settings: CollectiveSettings) -> AsyncIterator[Any]:
    from agents_collective.app import create_app
    from agents_collective.auth.sessions import issue_session, resolve_user
    from agents_collective.migrations import upgrade_to_head_async

    settings = key_settings.model_copy(
        update={
            "database_url": f"sqlite+aiosqlite:///{tmp_path / 'keys.db'}",
            "public_base_url": "http://testserver",
        }
    )
    app = create_app(settings)
    await upgrade_to_head_async(app.state.engine)
    owners = []
    async with app.router.lifespan_context(app):
        for _ in range(2):
            user = await resolve_user(
                app.state.sessionmaker,
                settings,
                {
                    "issuer": settings.supabase_url + "/auth/v1",
                    "id": str(uuid.uuid4()),
                    "email": None,
                    "display_name": "Synthetic owner",
                },
            )
            owners.append(await issue_session(app.state.sessionmaker, settings, user.id))
        yield app, owners


@pytest_asyncio.fixture
async def workspace_app(
    isolated_auth_engine: AsyncEngine,
    key_settings: CollectiveSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Any]:
    """Workspace-only real ASGI composition on each migrated backend; old key_app is untouched."""
    import agents_collective.app as app_module
    from agents_collective.auth.sessions import issue_session, resolve_user
    from agents_collective.migrations import upgrade_to_head_async

    settings = key_settings.model_copy(update={"public_base_url": "http://testserver"})
    monkeypatch.setattr(app_module, "build_engine", lambda _settings: isolated_auth_engine)
    app = app_module.create_app(settings)
    await upgrade_to_head_async(isolated_auth_engine)
    owners = []
    async with app.router.lifespan_context(app):
        for _ in range(2):
            user = await resolve_user(
                app.state.sessionmaker,
                settings,
                {
                    "issuer": settings.supabase_url + "/auth/v1",
                    "id": str(uuid.uuid4()),
                    "email": None,
                    "display_name": "Synthetic owner",
                },
            )
            owners.append(await issue_session(app.state.sessionmaker, settings, user.id))
        yield app, owners
