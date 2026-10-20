"""T-130: fail-fast schema check, `/healthz` readiness and the 500 request-id link.

The fixture is the user's v1.0 database (`tests/old_schema.py`): every table exists, so
`create_all` happily does nothing, yet 23 columns, 9 indexes, 8 CHECKs and a unique shape are
missing. Before T-130 the server started anyway and every request touching a newer column
answered `500 internal_error`.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from collections.abc import AsyncGenerator, Callable, Iterator
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from agentboard.app import create_app
from agentboard.config import Settings, get_settings
from agentboard.db import Base, build_engine, get_session, init_models, reset_engine_state
from agentboard.models import VerificationLease
from agentboard.schema_check import (
    Drift,
    SchemaDriftError,
    SchemaStatus,
    compare_specs,
    expected_spec,
    find_drift,
    format_drift_message,
    read_actual_spec,
)
from agentboard.wiring import _inspect_schema
from tests.api_harness import build_app, make_client, use_throwaway_db
from tests.drift_expectations import OLD_V1_DRIFT_T236, PRE_18_DRIFT_T236
from tests.old_schema import (
    OLD_V1_DDL,
    create_old_database,
    create_pre_18_database,
)

SettingsFactory = Callable[..., Settings]
_SIGNUP = {"email": "t128@example.test", "password": "correct horse battery staple"}


def _drift_keys(drift: list[Drift]) -> set[tuple[str, str, str]]:
    return {(item.table, item.kind, item.name) for item in drift}


@pytest_asyncio.fixture
async def old_engine(
    tmp_path: Path, settings_factory: SettingsFactory
) -> AsyncGenerator[AsyncEngine, None]:
    """An engine on a file holding the v1.0 schema plus one throwaway agent (the user's DB)."""
    path = create_old_database(tmp_path / "old.db", agents=1)
    engine = build_engine(settings_factory(database_url=f"sqlite+aiosqlite:///{path}"))
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def old_sessionmaker(old_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=old_engine, expire_on_commit=False)


async def _drift_of(engine: AsyncEngine) -> list[Drift]:
    async with engine.connect() as connection:
        return await find_drift(connection)


# --------------------------------------------------------------------------------------
# The checker
# --------------------------------------------------------------------------------------


class TestChecker:
    async def test_fresh_database_has_no_drift(self, file_engine: AsyncEngine) -> None:
        assert await _drift_of(file_engine) == []

    async def test_fresh_in_memory_database_has_no_drift(self, db_engine: AsyncEngine) -> None:
        assert await _drift_of(db_engine) == []

    async def test_an_old_database_gains_the_lease_table_without_drift(
        self, tmp_path: Path, settings_factory: SettingsFactory
    ) -> None:
        """D-A (T-235): the lease table is a new table, so `create_all` (run by `init_models` before
        the strict check) adds it to a database of the previous schema; no reset, no drift."""
        engine = build_engine(
            settings_factory(database_url=f"sqlite+aiosqlite:///{tmp_path / 'pre235.db'}")
        )
        try:
            old_tables = [
                table
                for name, table in Base.metadata.tables.items()
                if name != VerificationLease.__tablename__
            ]
            async with engine.begin() as conn:
                await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old_tables))
            assert _drift_keys(await _drift_of(engine)) == {
                ("verification_leases", "missing_table", "")
            }

            await init_models(engine)

            assert await _drift_of(engine) == []
        finally:
            await engine.dispose()

    async def test_old_v1_schema_reports_exactly_the_known_drift(
        self, old_engine: AsyncEngine
    ) -> None:
        drift = await _drift_of(old_engine)
        # Exactly these 83 differences (76 + the goal-met columns, DESIGN_ADDENDUM 19.7, + T-235,
        # + the T-236 memberships.ai_model column and its CHECK):
        # nothing more
        # (no INTEGER/BIGINT or VARCHAR width noise, no extra-index noise), nothing less.
        assert _drift_keys(drift) == OLD_V1_DRIFT_T236
        assert len(drift) == len(OLD_V1_DRIFT_T236) == 83  # noqa: PLR2004
        assert drift == sorted(drift)  # deterministic order for messages and tests

    async def test_pre_18_schema_is_reported_as_drift(self, tmp_path: Path) -> None:
        """§18.6: a database from before WP-ACCOUNTS (per-agent keys, no `users` table) is drift."""
        path = create_pre_18_database(tmp_path / "pre18.db", agents=2)
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            drift = await _drift_of(engine)
        finally:
            await engine.dispose()
        assert _drift_keys(drift) == PRE_18_DRIFT_T236
        assert len(drift) == len(PRE_18_DRIFT_T236) == 45  # noqa: PLR2004
        assert ("users", "missing_table", "") in _drift_keys(drift)

    async def test_pre_wp_email_database_reports_the_column_and_the_table(
        self, tmp_path: Path
    ) -> None:
        """§18.10.1 (E-12): a database from before WP-EMAIL lacks `users.email_verified_at` and the
        whole `email_tokens` table; both are drift."""
        path = tmp_path / "pre-email.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                await conn.execute(sa.text("DROP TABLE email_tokens"))
                await conn.execute(sa.text("ALTER TABLE users DROP COLUMN email_verified_at"))
            drift = await _drift_of(engine)
        finally:
            await engine.dispose()
        assert _drift_keys(drift) == {
            ("users", "missing_column", "email_verified_at"),
            ("email_tokens", "missing_table", ""),
        }

    async def test_the_checker_never_writes(self, tmp_path: Path) -> None:
        path = create_old_database(tmp_path / "ro.db", agents=1)
        before = path.read_bytes()
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")  # plain: no WAL pragma
        try:
            assert await _drift_of(engine)
        finally:
            await engine.dispose()
        assert path.read_bytes() == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["ro.db"]  # no -wal/-journal left

    async def test_check_text_is_compared_whitespace_and_case_insensitively(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "spacing.db"
        connection = sqlite3.connect(path)
        connection.executescript(
            OLD_V1_DDL.replace(
                "lease_seconds >= 10 AND lease_seconds <= check_interval_seconds",
                "LEASE_SECONDS>=10   and  lease_seconds  <=  check_interval_seconds",
            )
        )
        connection.commit()
        connection.close()
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            drift = await _drift_of(engine)
        finally:
            await engine.dispose()
        assert ("task_queues", "changed_check", "ck_task_queues_lease_range") not in _drift_keys(
            drift
        )
        assert _drift_keys(drift) == OLD_V1_DRIFT_T236

    async def test_a_missing_table_is_reported(self, tmp_path: Path) -> None:
        connection = sqlite3.connect(tmp_path / "partial.db")
        connection.execute("CREATE TABLE agents (id VARCHAR(36) NOT NULL PRIMARY KEY)")
        connection.commit()
        connection.close()
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'partial.db'}")
        try:
            drift = await _drift_of(engine)
        finally:
            await engine.dispose()
        missing = {item.table for item in drift if item.kind == "missing_table"}
        assert missing == set(Base.metadata.tables) - {"agents"}

    async def test_a_changed_check_constraint_is_reported(self, tmp_path: Path) -> None:
        path = tmp_path / "changed.db"
        connection = sqlite3.connect(path)
        # Same DDL, but the interval CHECK says 3600 where the model says 86400.
        connection.executescript(OLD_V1_DDL.replace("<= 86400", "<= 3600", 1))
        connection.commit()
        connection.close()
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            drift = await _drift_of(engine)
        finally:
            await engine.dispose()
        changed = [item for item in drift if item.kind == "changed_check"]
        assert [(item.table, item.name) for item in changed] == [
            ("task_queues", "ck_task_queues_check_interval_range")
        ]
        assert "<=3600" in changed[0].detail
        assert "<=86400" in changed[0].detail

    async def test_the_reported_database_url_hides_the_password(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class _Connection:
            engine = SimpleNamespace(
                url=make_url("postgresql+asyncpg://dba:s3cret-pw@db.example/ab")
            )

        class _Session:
            async def __aenter__(self) -> _Session:
                return self

            async def __aexit__(self, *_exc: object) -> None:
                return None

            async def connection(self) -> _Connection:
                return _Connection()

        async def no_drift(_connection: object) -> list[Drift]:
            return []

        monkeypatch.setattr("agentboard.wiring.find_drift", no_drift)
        rendered, drift = await _inspect_schema(_Session)  # type: ignore[arg-type]
        assert drift == []
        assert "s3cret-pw" not in rendered
        assert rendered == "postgresql+asyncpg://dba:***@db.example/ab"


class TestComparison:
    """`compare_specs` is pure: drive it with hand-edited specs."""

    def _specs(self) -> tuple[Any, Any]:
        dialect = sa.create_mock_engine("sqlite+aiosqlite://", lambda *_a, **_k: None).dialect
        return expected_spec(Base.metadata, dialect), expected_spec(Base.metadata, dialect)

    def test_identical_specs_have_no_drift(self) -> None:
        want, have = self._specs()
        assert compare_specs(want, have) == []

    def test_extra_column_and_nullability_change(self) -> None:
        want, have = self._specs()
        agents = have["agents"]
        columns = dict(agents.columns)
        columns["legacy_flag"] = (False, "INTEGER")
        columns["disabled_reason"] = (False, "VARCHAR(200)")  # the model says nullable
        have["agents"] = dataclasses.replace(agents, columns=columns)
        assert _drift_keys(compare_specs(want, have)) == {
            ("agents", "extra_column", "legacy_flag"),
            ("agents", "nullability_changed", "disabled_reason"),
        }

    def test_primary_key_nullability_is_ignored(self) -> None:
        want, have = self._specs()
        agents = have["agents"]
        columns = dict(agents.columns)
        columns["id"] = (True, "VARCHAR(36)")  # SQLite reports some PK columns as nullable
        have["agents"] = dataclasses.replace(agents, columns=columns)
        assert compare_specs(want, have) == []

    def test_missing_table_unique_and_index_and_extra_unique(self) -> None:
        want, have = self._specs()
        del have["server_heartbeats"]
        queues = have["task_queues"]
        have["task_queues"] = dataclasses.replace(
            queues,
            indexes=queues.indexes - {"ix_task_queues_archived_at"},
            uniques=(queues.uniques - {("product_key", "task_type")}) | {("title",)},
        )
        assert _drift_keys(compare_specs(want, have)) == {
            ("server_heartbeats", "missing_table", ""),
            ("task_queues", "missing_index", "ix_task_queues_archived_at"),
            ("task_queues", "missing_unique", "(product_key, task_type)"),
            ("task_queues", "unexpected_unique", "(title)"),
        }

    def test_extra_tables_and_extra_indexes_are_not_drift(self) -> None:
        want, have = self._specs()
        have["alembic_version"] = dataclasses.replace(
            have["agents"], indexes=frozenset(), uniques=frozenset(), checks={}
        )
        agents = have["agents"]
        have["agents"] = dataclasses.replace(agents, indexes=agents.indexes | {"ix_handmade"})
        assert compare_specs(want, have) == []

    def test_other_dialects_compare_check_names_only(self) -> None:
        pg = sa.create_mock_engine("postgresql+asyncpg://", lambda *_a, **_k: None).dialect
        want = expected_spec(Base.metadata, pg)
        assert all(text is None for table in want.values() for text in table.checks.values())

    async def test_read_actual_spec_skips_absent_tables(self, db_engine: AsyncEngine) -> None:
        async with db_engine.connect() as connection:
            spec = await connection.run_sync(read_actual_spec, ["agents", "no_such_table"])
        assert set(spec) == {"agents"}


class TestMessage:
    def test_message_lists_every_difference_the_database_and_the_remedy(self) -> None:
        drift = [
            Drift("agents", "missing_column", "disabled_at", "column is missing"),
            Drift("task_queues", "missing_index", "ix_x", "index is missing"),
        ]
        message = format_drift_message("sqlite+aiosqlite:///./agentboard.db", drift)
        assert "refuses to start" in message
        assert "sqlite+aiosqlite:///./agentboard.db" in message
        assert "differences (2)" in message
        assert "agents.disabled_at: column is missing" in message
        assert "task_queues.ix_x: index is missing" in message
        assert "python -m agentboard.admin db-reset-dev" in message
        assert "migrations" in message  # the prod remedy
        assert "SCHEMA_CHECK=warn" in message
        assert len(message.splitlines()) > 5  # noqa: PLR2004  # multi-line

    def test_non_strict_message_says_it_is_starting_anyway(self) -> None:
        message = format_drift_message("x", [Drift("a", "k", "n", "d")], refusing=False)
        assert "starting anyway" in message
        assert "refuses to start" not in message

    def test_very_long_lists_are_truncated(self) -> None:
        drift = [Drift("t", "missing_column", f"c{n:03d}", "gone") for n in range(130)]
        message = format_drift_message("x", drift)
        assert "differences (130)" in message
        assert "... and 30 more" in message


# --------------------------------------------------------------------------------------
# Startup
# --------------------------------------------------------------------------------------


@pytest.fixture
def quiet_background(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the tick / delivery worker / maintenance starters; returns what got started."""
    started: list[str] = []

    class _Task:
        async def stop(self) -> None:
            return None

    def fake(name: str) -> Any:
        def start(*_args: Any, **_kwargs: Any) -> _Task:
            started.append(name)
            return _Task()

        return start

    monkeypatch.setattr("agentboard.rotation.tick.start", fake("tick"))
    monkeypatch.setattr("agentboard.webhooks.delivery_worker.start", fake("worker"))
    monkeypatch.setattr("agentboard.maintenance.start", fake("maintenance"))
    return started


@pytest.fixture
def make_app_with_mode(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., FastAPI]]:
    """`make(mode, sessionmaker)` -> the composed app under `SCHEMA_CHECK=mode`."""

    def make(mode: str | None, sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
        if mode is None:
            monkeypatch.delenv("SCHEMA_CHECK", raising=False)
        else:
            monkeypatch.setenv("SCHEMA_CHECK", mode)
        get_settings.cache_clear()
        return build_app(sessionmaker)

    yield make
    get_settings.cache_clear()


class TestStartup:
    async def test_strict_refuses_an_old_schema_with_the_remedy(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[str] = []

        async def spy(*_args: Any, **_kwargs: Any) -> Any:
            calls.append("recovery")

        monkeypatch.setattr("agentboard.wiring.recover_after_downtime", spy)
        app = make_app_with_mode(None, old_sessionmaker)  # strict is the default
        with pytest.raises(SchemaDriftError) as caught:
            async with app.router.lifespan_context(app):
                pytest.fail("the server must not start on a drifted schema")
        message = str(caught.value)
        assert "python -m agentboard.admin db-reset-dev" in message
        assert "agents.disabled_at" in message
        assert "memberships.rotation_key" in message
        assert "differences (83)" in message
        assert "old.db" in message  # the database it looked at
        assert len(caught.value.drift) == 83  # noqa: PLR2004
        # Nothing ran: no DR-2 recovery, no T-116 recompute, no background task.
        assert calls == []
        assert quiet_background == []

    async def test_strict_refusal_is_logged_critical(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        app = make_app_with_mode("strict", old_sessionmaker)
        with pytest.raises(SchemaDriftError):
            async with app.router.lifespan_context(app):
                pass
        lines = [
            json.loads(line)
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        ]
        records = [r for r in lines if r["message"].startswith("schema.drift_detected")]
        assert len(records) == 1
        assert records[0]["level"] == "CRITICAL"
        # Short and structured; the full report travels in the exception (uvicorn prints it).
        assert records[0]["message"] == "schema.drift_detected"
        assert (records[0]["differences"], records[0]["mode"]) == (83, "strict")
        assert "old.db" in records[0]["database"]

    async def test_default_path_creates_missing_tables_then_still_refuses_an_old_file(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        quiet_background: list[str],
    ) -> None:
        """No sessionmaker override: `create_all` runs on the user's file first (it adds only
        missing tables), the check runs after it and refuses."""
        path = create_old_database(tmp_path / "default-path.db", agents=1)
        monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
        monkeypatch.delenv("SCHEMA_CHECK", raising=False)
        get_settings.cache_clear()
        reset_engine_state()
        try:
            app = create_app()
            with pytest.raises(SchemaDriftError, match="agents.disabled_at"):
                async with app.router.lifespan_context(app):
                    pytest.fail("the server must not start on a drifted schema")
        finally:
            monkeypatch.undo()
            get_settings.cache_clear()
            reset_engine_state()
        assert quiet_background == []

    async def test_fresh_database_starts_and_reports_ok(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
    ) -> None:
        app = make_app_with_mode("strict", file_sessionmaker)
        async with app.router.lifespan_context(app), make_client(app) as client:
            assert app.state.schema_status.state == "ok"
            response = await client.get("/healthz")
        assert quiet_background == ["tick", "worker", "maintenance"]
        assert response.status_code == HTTPStatus.OK
        assert response.json()["schema"] == "ok"

    async def test_warn_starts_logs_the_drift_and_healthz_turns_503(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("agentboard.readiness.get_loop_status", dict)
        app = make_app_with_mode("warn", old_sessionmaker)
        async with app.router.lifespan_context(app), make_client(app) as client:
            response = await client.get("/healthz")
        assert quiet_background == ["tick", "worker", "maintenance"]  # it started anyway
        lines = [
            json.loads(line)
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        ]
        records = [r for r in lines if r["message"].startswith("schema.drift_detected")]
        assert len(records) == 1  # logged once, not per request
        assert records[0]["level"] == "CRITICAL"
        assert "agents.disabled_at" in records[0]["message"]
        assert "starting anyway" in records[0]["message"]
        assert app.state.schema_status.state == "drift"
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.json() == {
            "status": "degraded",
            "db": "ok",
            "schema": "drift",
            "loops": {},
            "rate_limit_flood": [],
            "mail_budget_low": [],
        }

    async def test_off_skips_the_check(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("agentboard.readiness.get_loop_status", dict)
        app = make_app_with_mode("off", old_sessionmaker)
        async with app.router.lifespan_context(app), make_client(app) as client:
            response = await client.get("/healthz")
        assert app.state.schema_status == SchemaStatus(mode="off", checked=False, drift=[])
        assert response.status_code == HTTPStatus.OK
        assert response.json()["schema"] == "unchecked"

    async def test_off_names_the_schema_once_when_a_startup_step_hits_a_db_error(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Recovery (forced to fail like a stale schema would) and the T-116 recompute (really
        fails on the old schema: `no such column`) are logged with their traceback and the
        drift summary is added ONCE."""

        async def stale(*_args: Any, **_kwargs: Any) -> Any:
            raise OperationalError("SELECT ...", {}, Exception("no such column: x"))

        monkeypatch.setattr("agentboard.wiring.recover_after_downtime", stale)
        app = make_app_with_mode("off", old_sessionmaker)
        async with app.router.lifespan_context(app):
            pass
        lines = [
            json.loads(line)
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        ]
        failed = [r["message"] for r in lines if r["level"] == "ERROR"]
        assert "rotation.recovery_failed" in failed
        assert "queue.params_recompute_failed" in failed
        suspected = [r for r in lines if r["message"].startswith("schema.drift_suspected")]
        assert len(suspected) == 1
        assert suspected[0]["level"] == "ERROR"
        assert "agents.disabled_at" in suspected[0]["message"]
        assert "differences (83)" in suspected[0]["message"]
        assert "db-reset-dev" in suspected[0]["message"]
        assert suspected[0]["failed_step"] == "rotation.recovery_failed"

    async def test_warn_does_not_repeat_the_drift_report_for_failing_steps(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        quiet_background: list[str],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        app = make_app_with_mode("warn", old_sessionmaker)
        async with app.router.lifespan_context(app):
            pass
        lines = [
            json.loads(line)
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        ]
        assert [r["message"].split("\n")[0] for r in lines if "schema." in r["message"]] == [
            "schema.drift_detected"
        ]


# --------------------------------------------------------------------------------------
# /healthz
# --------------------------------------------------------------------------------------


@pytest_asyncio.fixture
async def health_client(
    db_sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[httpx.AsyncClient, None]:
    monkeypatch.setattr("agentboard.readiness.get_loop_status", dict)
    app = build_app(db_sessionmaker)
    async with make_client(app) as client:
        yield client


class TestHealthz:
    async def test_ok_shape_and_no_auth(self, health_client: httpx.AsyncClient) -> None:
        response = await health_client.get("/healthz")  # no Authorization header
        assert response.status_code == HTTPStatus.OK
        assert response.json() == {
            "status": "ok",
            "db": "ok",
            "schema": "unchecked",
            "loops": {},
            "rate_limit_flood": [],
            "mail_budget_low": [],
        }

    async def test_503_when_the_database_is_unreachable_and_nothing_leaks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("agentboard.readiness.get_loop_status", dict)
        secret_dir = tmp_path / "no-such-dir-s3cret"
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{secret_dir / 'x.db'}", poolclass=NullPool
        )
        app = create_app()

        async def broken() -> AsyncGenerator[AsyncSession, None]:
            async with async_sessionmaker(bind=engine)() as session:
                yield session

        app.dependency_overrides[get_session] = broken
        try:
            async with make_client(app) as client:
                response = await client.get("/healthz")
        finally:
            await engine.dispose()
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.json() == {
            "status": "unavailable",
            "db": "unavailable",
            "schema": "unchecked",
            "loops": {},
            "rate_limit_flood": [],  # static action names only: nothing new can leak
            "mail_budget_low": [],
        }
        assert "s3cret" not in response.text
        assert response.headers["x-request-id"]  # still goes through the edge

    async def test_503_when_a_background_loop_is_in_a_failing_streak(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        failing = {
            "rotation_tick": {
                "state": "failing",
                "consecutive_failures": 7,
                "last_error_class": "OperationalError",
                "last_error_at": "2026-10-01T00:00:00+00:00",
                "last_success_at": None,
            },
            "webhook_worker": {"state": "ok", "consecutive_failures": 0},
        }
        monkeypatch.setattr("agentboard.readiness.get_loop_status", lambda: failing)
        async with make_client(build_app(db_sessionmaker)) as client:
            response = await client.get("/healthz")
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        body = response.json()
        assert (body["status"], body["db"]) == ("degraded", "ok")
        assert body["loops"]["rotation_tick"]["consecutive_failures"] == 7  # noqa: PLR2004

    async def test_a_single_transient_loop_failure_does_not_flip_the_endpoint(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        once = {"rotation_tick": {"state": "failing", "consecutive_failures": 1}}
        monkeypatch.setattr("agentboard.readiness.get_loop_status", lambda: once)
        async with make_client(build_app(db_sessionmaker)) as client:
            response = await client.get("/healthz")
        assert response.status_code == HTTPStatus.OK
        assert response.json()["status"] == "ok"

    async def test_healthz_is_in_the_openapi_schema_with_both_responses(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        app = use_throwaway_db(create_app())
        async with make_client(app) as client:
            document = (await client.get("/openapi.json")).json()
        responses = document["paths"]["/healthz"]["get"]["responses"]
        assert {"200", "503"} <= set(responses)


# --------------------------------------------------------------------------------------
# The 500 envelope <-> log link (T-128 regression)
# --------------------------------------------------------------------------------------


class TestServerErrorTraceability:
    async def test_the_500_request_id_matches_the_logged_unhandled_exception(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The T-128 symptom: `POST /v1/auth/signup` on the stale v1.0 database (only reachable
        with `SCHEMA_CHECK` off/warn, or no lifespan) is a generic 500 whose `request_id` finds the
        traceback (`no such table: users`) in the log."""
        app = make_app_with_mode("off", old_sessionmaker)
        async with make_client(app) as client:
            response = await client.post("/v1/auth/signup", json=_SIGNUP)
        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        error = response.json()["error"]
        assert error["code"] == "internal_error"
        assert "no such table" not in response.text  # generic for the client
        request_id = error["request_id"]
        assert request_id
        assert response.headers["x-request-id"] == request_id
        lines = [
            json.loads(line)
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        ]
        logged = [r for r in lines if r["message"] == "unhandled_exception"]
        assert [r["request_id"] for r in logged] == [request_id]
        assert "no such table: users" in logged[0]["exc_info"]

    async def test_caller_supplied_request_id_is_the_one_logged(
        self,
        old_sessionmaker: async_sessionmaker[AsyncSession],
        make_app_with_mode: Callable[..., FastAPI],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        app = make_app_with_mode("off", old_sessionmaker)
        async with make_client(app) as client:
            response = await client.post(
                "/v1/auth/signup",
                json=_SIGNUP,
                headers={"X-Request-Id": "req_t130_trace_01"},
            )
        assert response.json()["error"]["request_id"] == "req_t130_trace_01"
        lines = [
            json.loads(line)
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        ]
        assert [r["request_id"] for r in lines if r["message"] == "unhandled_exception"] == [
            "req_t130_trace_01"
        ]
