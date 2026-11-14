"""Exercise the managed-role boundary on a disposable PostgreSQL instance."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http import HTTPStatus
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx
import pytest
from alembic import command
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective import admin
from agents_collective import app as app_module
from agents_collective.app import create_app
from agents_collective.audit_sinks import TestFileCheckpointSink
from agents_collective.config import CollectiveSettings
from agents_collective.db import build_engine_from_url
from agents_collective.db_posture import (
    AuditEnqueuePostureError,
    DatabaseRoleError,
    check_runtime_posture,
)
from agents_collective.migrations import alembic_config, upgrade_to_head_async
from agents_collective.models.audit_integrity_guards import (
    drop_audit_integrity_guards,
    install_audit_enqueue_trigger,
)
from agents_collective.models.audit_projection_v1 import (
    ERASURE_ACTIONS,
    PRIVACY_ACTIONS,
    RETENTION_ACTIONS,
)
from agents_collective.services.audit_checkpoint_service import (
    CheckpointTrust,
    publish_once,
    verify_chain,
)

_BOOTSTRAP = Path("ops/collective/postgres_roles.sql")
_ROLES = (
    "collective_owner",
    "collective_runtime",
    "collective_migrator",
    "collective_checkpoint",
    "collective_maintenance",
)
_AUDIT_INSERT = """
    INSERT INTO ac_audit (id, at, action)
    VALUES ('managed-roles-test', CURRENT_TIMESTAMP, 'task.get')
"""


@pytest.mark.postgres
@pytest.mark.parametrize("populated", [False, True])
async def test_managed_role_boundary(  # noqa: PLR0915
    monkeypatch: pytest.MonkeyPatch, populated: bool, tmp_path: Path
) -> None:
    if os.environ.get("AGENTS_COLLECTIVE_TEST_ROLE_BOOTSTRAP") != "1":
        pytest.skip("explicit disposable-cluster opt-in is required for cluster-wide test roles")
    target = os.environ.get("COLLECTIVE_TEST_DATABASE_URL")
    if not target:
        pytest.skip("COLLECTIVE_TEST_DATABASE_URL is not set")
    url = make_url(target)
    if url.host not in {"127.0.0.1", "::1", "localhost"}:
        pytest.skip("role bootstrap tests require a disposable loopback PostgreSQL instance")
    dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
    schema = f"collective_roles_test_{uuid4().hex}"
    control = await asyncpg.connect(dsn, server_settings={"search_path": schema})
    assert not await control.fetchval(
        "SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = ANY($1::name[]))", list(_ROLES)
    ), "Run role bootstrap tests on a disposable cluster without pre-existing Collective roles"
    await control.execute(f'CREATE SCHEMA "{schema}"')
    password = uuid4().hex
    runtime_url = url.set(username="collective_runtime", password=password).render_as_string(
        hide_password=False
    )
    migrate_url = url.set(username="collective_migrator", password=password).render_as_string(
        hide_password=False
    )
    worker_url = url.set(username="collective_checkpoint", password=password).render_as_string(
        hide_password=False
    )
    runtime = build_engine_from_url(runtime_url)
    migrator = build_engine_from_url(migrate_url)
    legacy = build_engine_from_url(target)
    app = create_app(
        CollectiveSettings(_env_file=None, database_url=runtime_url, enforce_db_roles=True)
    )
    try:
        if populated:
            async with legacy.begin() as connection:
                await connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')

                def upgrade_supplied(sync_connection: object) -> None:
                    cfg = alembic_config()
                    cfg.attributes["connection"] = sync_connection
                    command.upgrade(cfg, "0015")

                await connection.run_sync(upgrade_supplied)
                await connection.exec_driver_sql(_AUDIT_INSERT)
                await connection.exec_driver_sql("GRANT UPDATE (action) ON ac_audit TO PUBLIC")
        await control.execute(_BOOTSTRAP.read_text())
        for role in ("collective_runtime", "collective_migrator"):
            await control.execute(
                f"""ALTER ROLE {role} PASSWORD '{password}';
                    ALTER ROLE {role} SET search_path TO "{schema}";"""
            )
        monkeypatch.setenv("COLLECTIVE_DATABASE_URL", runtime_url)
        monkeypatch.setenv("COLLECTIVE_ENFORCE_DB_ROLES", "true")
        admin.get_settings.cache_clear()

        assert await asyncio.to_thread(admin.main, ["db-upgrade"]) == admin.EXIT_UNREACHABLE
        monkeypatch.setenv("COLLECTIVE_MIGRATION_DATABASE_URL", runtime_url)
        assert await asyncio.to_thread(admin.main, ["db-upgrade"]) == admin.EXIT_UNREACHABLE
        with pytest.raises(DatabaseRoleError):
            await upgrade_to_head_async(runtime)
        with pytest.raises(DatabaseRoleError):
            await asyncio.to_thread(command.upgrade, alembic_config(runtime_url), "head")

        monkeypatch.setenv("COLLECTIVE_MIGRATION_DATABASE_URL", migrate_url)
        assert await asyncio.to_thread(admin.main, ["db-upgrade"]) == admin.EXIT_OK
        assert await asyncio.to_thread(admin.main, ["db-check"]) == admin.EXIT_OK
        await asyncio.to_thread(command.upgrade, alembic_config(migrate_url), "head")
        await upgrade_to_head_async(migrator)
        async with migrator.connect() as connection:
            assert (await connection.exec_driver_sql("SELECT current_user")).scalar_one() == (
                "collective_migrator"
            )
        if not populated:
            async with runtime.begin() as connection:
                await connection.exec_driver_sql(_AUDIT_INSERT)
        async with runtime.connect() as connection:
            for journal_table in (
                "ac_a2a_delivery_heads",
                "ac_a2a_delivery_events",
                "ac_a2a_listeners",
            ):
                for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    assert (
                        await connection.exec_driver_sql(
                            "SELECT has_table_privilege(current_user, $1, $2)",
                            (journal_table, privilege),
                        )
                    ).scalar_one()
            assert (
                await connection.exec_driver_sql(
                    "SELECT action FROM ac_audit WHERE id = 'managed-roles-test'"
                )
            ).scalar_one() == "task.get"
            assert (
                await connection.exec_driver_sql(
                    "SELECT actor_user FROM ac_audit WHERE action = 'system.db_upgrade'"
                )
            ).one() == (None,)
        for statement in (
            "UPDATE ac_audit SET action = 'changed'",
            "DELETE FROM ac_audit",
            "TRUNCATE ac_audit",
            "ALTER TABLE ac_audit ADD COLUMN unsafe integer",
            "ALTER TABLE ac_reviews DISABLE TRIGGER ALL",
            "CREATE TABLE unsafe (id integer)",
            "SET ROLE collective_owner",
            "UPDATE alembic_version SET version_num = 'bogus'",
            "UPDATE ac_audit_tail SET last_sequence = 100",
            "DELETE FROM ac_audit_intents",
            "DELETE FROM ac_audit_checkpoints",
            "UPDATE ac_audit_checkpoint_delivery SET state = 'verified'",
        ):
            with pytest.raises(DBAPIError, match="permission denied|must be owner"):
                async with runtime.begin() as connection:
                    await connection.exec_driver_sql(statement)

        async with runtime.begin() as connection:
            assert (
                await connection.exec_driver_sql("SELECT nextval('ac_events_id_seq')")
            ).scalar_one() > 0
        assert not await control.fetchval(
            "SELECT has_table_privilege('collective_maintenance', 'ac_audit', 'SELECT, INSERT')"
        )
        assert await control.fetchval(
            "SELECT has_column_privilege('collective_checkpoint', 'ac_audit', 'action', 'SELECT')"
        )
        assert not await control.fetchval(
            "SELECT has_column_privilege('collective_checkpoint', 'ac_audit', 'detail', 'SELECT')"
        )

        await control.execute(
            f"""ALTER ROLE collective_checkpoint LOGIN PASSWORD '{password}';
                ALTER ROLE collective_checkpoint SET search_path TO "{schema}";"""
        )
        await _exercise_worker(worker_url, tmp_path, runtime)
        monkeypatch.setenv("COLLECTIVE_ENV", "dev")
        monkeypatch.setenv("COLLECTIVE_RETENTION_DATABASE_URL", runtime_url)
        assert await asyncio.to_thread(admin.main, ["retention-sweep"]) == admin.EXIT_OK
        assert await check_runtime_posture(runtime) == "postgresql_restricted"
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as client,
        ):
            ready = await client.get("/readyz")
            assert ready.json() == {
                "status": "ready",
                "database_posture": "postgresql_restricted",
            }
            for grant, revoke in (
                (
                    "GRANT UPDATE (action) ON ac_audit TO PUBLIC",
                    "REVOKE UPDATE (action) ON ac_audit FROM PUBLIC",
                ),
                (
                    "GRANT collective_owner TO collective_runtime",
                    "REVOKE collective_owner FROM collective_runtime",
                ),
            ):
                await control.execute(grant)
                ready = await client.get("/readyz")
                assert (
                    ready.status_code == HTTPStatus.SERVICE_UNAVAILABLE
                    and ready.json()["reason"] == "database_role_invalid"
                )
                await control.execute(revoke)
        await control.execute("GRANT TRIGGER ON ac_audit TO collective_runtime")
        with pytest.raises(DatabaseRoleError):
            async with app.router.lifespan_context(app):
                pytest.fail("invalid runtime privileges must prevent startup")
    finally:
        admin.get_settings.cache_clear()
        await runtime.dispose()
        await migrator.dispose()
        await legacy.dispose()
        await app.state.engine.dispose()
        await app.state.supabase_auth.close()
        await control.execute(f'DROP SCHEMA "{schema}" CASCADE')
        if await control.fetchval(
            "SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = 'collective_owner')"
        ):
            await control.execute(
                "ALTER DEFAULT PRIVILEGES FOR ROLE collective_owner "
                "GRANT EXECUTE ON FUNCTIONS TO PUBLIC"
            )
            await control.execute(f"DROP ROLE {', '.join(_ROLES)}")
        await control.close()


async def test_sqlite_posture_is_functional_only(tmp_path: Path) -> None:
    app = create_app(
        CollectiveSettings(
            _env_file=None,
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'roles.db'}",
            enforce_db_roles=True,
        )
    )
    await upgrade_to_head_async(app.state.engine)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client,
    ):
        assert (await client.get("/readyz")).json() == {
            "status": "ready",
            "database_posture": "sqlite_functional_only",
        }


async def _exercise_worker(worker_url: str, directory: Path, runtime: AsyncEngine) -> None:
    worker = build_engine_from_url(worker_url)
    try:
        factory = async_sessionmaker(worker)
        signer = Ed25519PrivateKey.generate()
        trust = CheckpointTrust("disposable-key", signer.public_key())
        sink = TestFileCheckpointSink(directory)
        assert await publish_once(factory, sink, trust, signer) == "test_verified"
        head = await verify_chain(factory, sink, trust)
        assert head is not None
        assert (
            await verify_chain(
                async_sessionmaker(runtime), sink, CheckpointTrust(trust.key_id, trust.key, head)
            )
            == head
        )
        for statement in (
            "UPDATE ac_audit SET action = 'task.list'",
            "UPDATE ac_audit_tail SET last_sequence = 100",
            "DELETE FROM ac_audit_intents",
            "UPDATE ac_audit_checkpoints SET digest = 'changed'",
            "UPDATE ac_audit_checkpoint_delivery SET first_sequence = 100",
            "UPDATE ac_audit_checkpoint_delivery SET sink_identity = 'other'",
        ):
            with pytest.raises(DBAPIError, match="permission denied"):
                async with worker.begin() as connection:
                    await connection.exec_driver_sql(statement)
    finally:
        await worker.dispose()


@pytest.mark.postgres
async def test_audit_enqueue_catalog_blocks_readiness_and_startup(
    isolated_auth_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = isolated_auth_engine
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL trigger catalog required")
    await upgrade_to_head_async(engine)
    monkeypatch.setattr(app_module, "build_engine", lambda _: engine)
    started = []

    @asynccontextmanager
    async def oauth_entry(_: object) -> AsyncIterator[None]:
        started.append(True)
        yield

    monkeypatch.setattr(app_module, "oauth_lifespan", oauth_entry)
    settings = CollectiveSettings(_env_file=None)
    for change in (
        "ALTER TABLE ac_audit DISABLE TRIGGER ac_audit_enqueue",
        "ALTER TABLE ac_audit ENABLE REPLICA TRIGGER ac_audit_enqueue",
        """
        CREATE OR REPLACE FUNCTION ac_enqueue_audit() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
        AS $$ BEGIN RETURN NEW; END $$
        """,
    ):
        async with engine.begin() as connection:
            await connection.exec_driver_sql(change)
        app = create_app(settings)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            result = await client.get("/readyz")
        assert result.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert result.json() == {"status": "not_ready", "reason": "audit_enqueue_invalid"}
        with pytest.raises(AuditEnqueuePostureError):
            async with app.router.lifespan_context(app):
                pytest.fail("tampered audit trigger allowed startup")
        assert started == []
        async with engine.begin() as connection:

            def repair(sync: Connection) -> None:
                drop_audit_integrity_guards(sync)
                install_audit_enqueue_trigger(
                    sync, extra_actions=PRIVACY_ACTIONS | RETENTION_ACTIONS | ERASURE_ACTIONS
                )

            await connection.run_sync(repair)
    async with engine.begin() as connection:
        await connection.exec_driver_sql(_AUDIT_INSERT)
        assert (
            await connection.exec_driver_sql("SELECT last_sequence FROM ac_audit_tail WHERE id = 1")
        ).scalar_one() == 1
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client,
    ):
        assert (await client.get("/readyz")).status_code == HTTPStatus.OK
    assert started == [True]
