"""Alembic upgrade, drift against the models, and the revision guard (plan P1.7, P1-T06)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, delete, func, insert, inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.db import Base, utcnow
from agents_collective.errors import SchemaNotAtHead
from agents_collective.migrations import (
    _upgrade_on_connection,
    alembic_config,
    check_revision,
    current_revision,
    head_revision,
    upgrade_to_head_async,
)
from agents_collective.models import Audit, ConsoleSession, Identity, User


async def _drift(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as conn:
        return await conn.run_sync(
            lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata)
        )


async def test_upgrade_from_async_test(file_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(file_engine)
    assert await current_revision(file_engine) == head_revision()


async def test_upgrade_head_matches_models_sqlite(file_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(file_engine)
    assert await _drift(file_engine) == []


@pytest.mark.postgres
async def test_upgrade_head_matches_models_postgres(pg_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(pg_engine)
    assert await _drift(pg_engine) == []


def _model_constraint_names() -> set[str]:
    """Names of every named constraint and index across all tables in `Base.metadata`."""
    names: set[str] = set()
    for table in Base.metadata.sorted_tables:
        names.update(str(c.name) for c in table.constraints if c.name is not None)
        names.update(str(i.name) for i in table.indexes if i.name is not None)
    return names


async def test_constraint_names_match_model_sqlite(file_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(file_engine)
    async with file_engine.connect() as conn:
        for table in Base.metadata.sorted_tables:
            row = (
                await conn.execute(
                    text("SELECT sql FROM sqlite_master WHERE name = :name"), {"name": table.name}
                )
            ).one()
            ddl = str(row[0])
            for constraint in table.constraints:
                if constraint.name is not None:
                    assert f"CONSTRAINT {constraint.name} " in ddl, (table.name, constraint.name)
            index_rows = (await conn.execute(text(f"PRAGMA index_list('{table.name}')"))).all()
            database_indexes = {str(index_row[1]) for index_row in index_rows}
            for index in table.indexes:
                assert index.name in database_indexes, (table.name, index.name)
        audit_sql = (
            await conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'ac_audit'"))
        ).scalar_one()
    assert "CONSTRAINT pk_ac_audit PRIMARY KEY" in str(audit_sql)


def _database_constraint_names(connection: Connection) -> tuple[set[str], str | None]:
    inspector = inspect(connection)
    names: set[str] = set()
    for table in Base.metadata.sorted_tables:
        pk_name = inspector.get_pk_constraint(table.name)["name"]
        if pk_name is not None:
            names.add(pk_name)
        names.update(str(u["name"]) for u in inspector.get_unique_constraints(table.name))
        names.update(str(c["name"]) for c in inspector.get_check_constraints(table.name))
        names.update(str(f["name"]) for f in inspector.get_foreign_keys(table.name))
        names.update(str(i["name"]) for i in inspector.get_indexes(table.name))
    return names, inspector.get_pk_constraint("ac_audit")["name"]


@pytest.mark.postgres
async def test_constraint_names_match_model_postgres(pg_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(pg_engine)
    async with pg_engine.connect() as conn:
        database_names, audit_pk = await conn.run_sync(_database_constraint_names)
    assert audit_pk == "pk_ac_audit"
    missing = _model_constraint_names() - database_names
    assert not missing, sorted(missing)


async def test_check_revision_refuses_empty_db(file_engine: AsyncEngine) -> None:
    with pytest.raises(SchemaNotAtHead, match="db-upgrade"):
        await check_revision(file_engine)


async def test_upgrade_is_idempotent(file_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(file_engine)
    await upgrade_to_head_async(file_engine)
    assert await current_revision(file_engine) == head_revision()
    await check_revision(file_engine)


async def test_audit_survives_0002_downgrade_and_reupgrade(
    isolated_auth_engine: AsyncEngine,
) -> None:
    file_engine = isolated_auth_engine
    audit_id = "p2a-migration-preservation"
    async with file_engine.begin() as conn:

        def initial(connection: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "0001")

        await conn.run_sync(initial)
    assert await current_revision(file_engine) == "0001"
    async with file_engine.begin() as conn:
        await conn.run_sync(
            lambda connection: connection.execute(
                insert(Audit).values(
                    id=audit_id,
                    at=utcnow(),
                    actor_user=None,
                    actor_agent=None,
                    action="migration.test",
                    target=None,
                    ip_net=None,
                    detail=None,
                )
            )
        )

    async def migrate(revision: str) -> None:
        async with file_engine.begin() as conn:

            def run(connection: Connection) -> None:
                cfg: Config = alembic_config()
                cfg.attributes["connection"] = connection
                command.downgrade(cfg, revision) if revision == "0001" else command.upgrade(
                    cfg, revision
                )

            await conn.run_sync(run)
        async with file_engine.connect() as conn:
            assert (
                await conn.execute(
                    text("SELECT action FROM ac_audit WHERE id=:id"), {"id": audit_id}
                )
            ).scalar_one() == "migration.test"

    await migrate("head")
    await migrate("0001")
    with pytest.raises(SchemaNotAtHead):
        await check_revision(file_engine)
    await migrate("head")
    async with file_engine.connect() as conn:
        row = (
            await conn.execute(text("SELECT action FROM ac_audit WHERE id=:id"), {"id": audit_id})
        ).scalar_one()
    assert row == "migration.test"
    assert await _drift(file_engine) == []
    async with file_engine.connect() as conn:
        assert (await conn.execute(text("SELECT id FROM ac_auth_admission"))).scalar_one() == 1
    # Re-upgraded child tables still enforce cascades, on each real dialect.
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(file_engine)
    async with factory.begin() as db:
        db.add(User(id="cascade-user"))
        await db.flush()
        db.add(
            Identity(
                id="cascade-identity",
                user_id="cascade-user",
                issuer="fixture-issuer",
                subject="fixture-subject",
                provider="google",
            )
        )
        db.add(
            ConsoleSession(
                id="cascade-session",
                user_id="cascade-user",
                token_prefix="fixture",  # noqa: S106 (synthetic cascade-only row)
                token_hash="fixture-hash",  # noqa: S106 (synthetic cascade-only row)
                csrf_hash="fixture-csrf",
                expires_at=utcnow(),
            )
        )
    async with factory.begin() as db:
        await db.execute(delete(User).where(User.id == "cascade-user"))
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Identity)) == 0
        assert await db.scalar(select(func.count()).select_from(ConsoleSession)) == 0


@pytest.mark.postgres
async def test_postgres_schema_and_foreign_key_enforcement(pg_engine: AsyncEngine) -> None:
    from uuid import uuid4

    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.models import Identity

    await upgrade_to_head_async(pg_engine)
    factory = async_sessionmaker(pg_engine)
    async with factory.begin() as db:
        db.add(
            Identity(
                id=str(uuid4()),
                user_id=str(uuid4()),
                issuer="https://project/auth/v1",
                subject=str(uuid4()),
                provider="google",
            )
        )
        with pytest.raises(IntegrityError):
            await db.flush()


def test_env_runs_the_migrations_on_a_synchronous_connection(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'sync.db'}")
    try:
        with engine.begin() as connection:
            _upgrade_on_connection(connection)
        with engine.connect() as connection:
            assert MigrationContext.configure(connection).get_current_revision() == head_revision()
    finally:
        engine.dispose()


def test_offline_mode_is_refused_by_env() -> None:
    with pytest.raises(NotImplementedError, match="offline migrations"):
        command.upgrade(alembic_config(), "head", sql=True)


def test_alembic_config_keeps_a_percent_sign_in_the_url() -> None:
    cfg = alembic_config("sqlite+aiosqlite:///x%.db")
    assert cfg.get_main_option("sqlalchemy.url") == "sqlite+aiosqlite:///x%.db"


async def test_0003_preserves_all_p2a_state_and_admission_singleton(
    isolated_auth_engine: AsyncEngine,
) -> None:
    from datetime import timedelta
    from uuid import uuid4

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.models import AuthAdmission, LoginPending

    engine = isolated_auth_engine

    async def migrate(revision: str, *, down: bool = False) -> None:
        async with engine.begin() as conn:

            def run(connection: Connection) -> None:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                (command.downgrade if down else command.upgrade)(cfg, revision)

            await conn.run_sync(run)

    await migrate("0002")
    owner = str(uuid4())
    now = utcnow()
    factory = async_sessionmaker(engine)
    async with factory.begin() as db:
        db.add(User(id=owner, display_name="migration"))
        await db.flush()
        db.add(
            Identity(
                id=str(uuid4()), user_id=owner, issuer="synthetic", subject=owner, provider="google"
            )
        )
        db.add(
            ConsoleSession(
                id=str(uuid4()),
                user_id=owner,
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                expires_at=now + timedelta(days=1),
            )
        )
        db.add(
            LoginPending(
                id=str(uuid4()),
                browser_token_hash="b" * 64,
                verifier_enc="synthetic",
                return_path="/login",
                expires_at=now + timedelta(minutes=5),
            )
        )
        db.add(Audit(id=str(uuid4()), at=now, actor_user=owner, action="migration.p2b1"))

    async def snapshot() -> dict[str, list[Any]]:
        async with factory() as db:
            return {
                model.__tablename__: list((await db.execute(select(model.__table__))).all())
                for model in [User, Identity, ConsoleSession, LoginPending, Audit, AuthAdmission]
            }

    before = await snapshot()
    await migrate("0003")
    assert await snapshot() == before
    await migrate("0002", down=True)
    assert await snapshot() == before
    await migrate("0003")
    assert await snapshot() == before
    # Historical 0003 is intentionally one additive table behind current head metadata.
    assert [(diff[0], diff[1].name) for diff in await _drift(engine)] == [
        ("add_table", "ac_oauth_clients")
    ]


async def test_0004_preserves_p2b1_state(  # noqa: PLR0915 (one sequential preservation proof)
    isolated_auth_engine: AsyncEngine,
) -> None:
    from datetime import timedelta

    from alembic.script import ScriptDirectory
    from mcp.shared.auth import OAuthClientInformationFull
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.auth.oauth_clients import client_from_row, client_to_row
    from agents_collective.models import ApiKey, AuthAdmission, LoginPending, OAuthClient

    engine = isolated_auth_engine

    async def migrate(revision: str, *, down: bool = False) -> None:
        async with engine.begin() as conn:

            def run(connection: Connection) -> None:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                (command.downgrade if down else command.upgrade)(cfg, revision)

            await conn.run_sync(run)

    await migrate("0003")
    with pytest.raises(SchemaNotAtHead):
        await check_revision(engine)
    now = utcnow()
    factory = async_sessionmaker(engine)
    async with factory.begin() as db:
        db.add(User(id="preserved-user", email="synthetic@example.test", display_name="migration"))
        await db.flush()
        db.add(
            Identity(
                id="preserved-identity",
                user_id="preserved-user",
                issuer="synthetic",
                subject="synthetic-subject",
                provider="google",
            )
        )
        db.add(
            ConsoleSession(
                id="preserved-session",
                user_id="preserved-user",
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                expires_at=now + timedelta(days=1),
            )
        )
        db.add(
            LoginPending(
                id="preserved-pending",
                browser_token_hash="b" * 64,
                verifier_enc="synthetic",
                return_path="/login",
                expires_at=now + timedelta(minutes=5),
            )
        )
        db.add(
            Audit(
                id="preserved-audit", at=now, actor_user="preserved-user", action="migration.p2b2"
            )
        )
        db.add(
            ApiKey(
                id="preserved-key",
                user_id="preserved-user",
                name="synthetic",
                key_prefix="abcdefgh",
                key_hash="a" * 64,
                created_at=now,
                expires_at=now + timedelta(days=1),
                last_used_at=now,
                revoked_at=now,
            )
        )

    async def snapshot() -> dict[str, list[Any]]:
        async with factory() as db:
            return {
                model.__tablename__: list((await db.execute(select(model.__table__))).all())
                for model in [
                    User,
                    Identity,
                    ConsoleSession,
                    LoginPending,
                    Audit,
                    AuthAdmission,
                    ApiKey,
                ]
            }

    async def tables() -> set[str]:
        async with engine.connect() as conn:
            return await conn.run_sync(lambda c: set(inspect(c).get_table_names()))

    before = await snapshot()
    tables_before = await tables()
    assert head_revision() == "0004"
    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_heads() == ["0004"]
    assert script.get_revision("0004").down_revision == "0003"
    await migrate("head")
    assert await current_revision(engine) == "0004"
    assert await snapshot() == before
    assert await tables() == tables_before | {"ac_oauth_clients"}
    client = OAuthClientInformationFull(client_id="preserved-client", client_name="Synthetic 雪")
    async with factory.begin() as db:
        db.add(client_to_row(client))
    async with factory() as db:
        stored = await db.get(OAuthClient, client.client_id)
        assert stored is not None
        assert client_from_row(stored).model_dump(mode="json") == client.model_dump(mode="json")
    await migrate("head")
    assert await snapshot() == before
    async with factory() as db:
        assert await db.get(OAuthClient, client.client_id) is not None
    await migrate("0003", down=True)
    assert await current_revision(engine) == "0003"
    assert await snapshot() == before
    assert await tables() == tables_before
    await migrate("head")
    assert await snapshot() == before
    assert await _drift(engine) == []
    async with factory() as db:
        assert await db.get(OAuthClient, client.client_id) is None
    async with engine.connect() as conn:
        database_names, _ = await conn.run_sync(_database_constraint_names)
    assert _model_constraint_names() <= database_names
    await check_revision(engine)
