"""Alembic upgrade, drift against the models, and the revision guard (plan P1.7, P1-T06)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import (
    Column,
    ForeignKeyConstraint,
    Index,
    Table,
    create_engine,
    delete,
    func,
    insert,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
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


_SQLITE_ONLY_CHECKS = {
    "ck_ac_artifact_versions_result_text_storage",
    "ck_ac_reviews_feedback_text_storage",
}


def _model_constraint_names() -> set[str]:
    """Names of every named constraint and index across all tables in `Base.metadata`."""
    names: set[str] = set()
    for table in Base.metadata.sorted_tables:
        names.update(str(c.name) for c in table.constraints if c.name is not None)
        names.update(str(i.name) for i in table.indexes if i.name is not None)
    return names


async def test_constraint_names_match_model_sqlite(file_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(file_engine)
    assert _SQLITE_ONLY_CHECKS.issubset(_model_constraint_names())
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
    assert database_names.isdisjoint(_SQLITE_ONLY_CHECKS)
    missing = _model_constraint_names() - _SQLITE_ONLY_CHECKS - database_names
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
                    action="system.db_check",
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
            ).scalar_one() == "system.db_check"

    await migrate("0008")
    await migrate("0001")
    with pytest.raises(SchemaNotAtHead):
        await check_revision(file_engine)
    await migrate("head")
    async with file_engine.connect() as conn:
        row = (
            await conn.execute(text("SELECT action FROM ac_audit WHERE id=:id"), {"id": audit_id})
        ).scalar_one()
    assert row == "system.db_check"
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
        await db.execute(
            insert(cast(Table, ConsoleSession.__table__)).values(
                id=str(uuid4()),
                user_id=owner,
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                expires_at=now + timedelta(days=1),
            )
        )
        await db.execute(
            insert(cast(Table, LoginPending.__table__)).values(
                id=str(uuid4()),
                browser_token_hash="b" * 64,
                verifier_enc="synthetic",
                return_path="/login",
                expires_at=now + timedelta(minutes=5),
            )
        )
        await db.execute(
            insert(cast(Table, Audit.__table__)).values(
                id=str(uuid4()), at=now, actor_user=owner, action="migration.p2b1"
            )
        )

    async def snapshot() -> dict[str, list[Any]]:
        async with factory() as db:
            return {
                model.__tablename__: list(
                    (await db.execute(select(*_historical_columns(model.__table__)))).all()
                )
                for model in [User, Identity, ConsoleSession, LoginPending, Audit, AuthAdmission]
            }

    before = await snapshot()
    await migrate("0003")
    assert await snapshot() == before
    await migrate("0002", down=True)
    assert await snapshot() == before
    await migrate("0003")
    assert await snapshot() == before
    await _assert_historical_drift(engine, "0003")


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
        await db.execute(
            insert(cast(Table, ConsoleSession.__table__)).values(
                id="preserved-session",
                user_id="preserved-user",
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                expires_at=now + timedelta(days=1),
            )
        )
        await db.execute(
            insert(cast(Table, LoginPending.__table__)).values(
                id="preserved-pending",
                browser_token_hash="b" * 64,
                verifier_enc="synthetic",
                return_path="/login",
                expires_at=now + timedelta(minutes=5),
            )
        )
        await db.execute(
            insert(cast(Table, Audit.__table__)).values(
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
                model.__tablename__: list(
                    (await db.execute(select(*_historical_columns(model.__table__)))).all()
                )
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
    assert head_revision() == "0022"
    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_heads() == ["0022"]
    assert script.get_revision("0022").down_revision == "0021"
    assert script.get_revision("0021").down_revision == "0020"
    assert script.get_revision("0020").down_revision == "0019"
    assert script.get_revision("0019").down_revision == "0018"
    assert script.get_revision("0018").down_revision == "0017"
    assert script.get_revision("0017").down_revision == "0016"
    assert script.get_revision("0016").down_revision == "0015"
    assert script.get_revision("0015").down_revision == "0014"
    assert script.get_revision("0014").down_revision == "0013"
    assert script.get_revision("0013").down_revision == "0012"
    assert script.get_revision("0012").down_revision == "0011"
    assert script.get_revision("0011").down_revision == "0010"
    assert script.get_revision("0010").down_revision == "0009"
    assert script.get_revision("0009").down_revision == "0008"
    assert script.get_revision("0008").down_revision == "0007"
    assert script.get_revision("0007").down_revision == "0006"
    assert script.get_revision("0006").down_revision == "0005"
    assert script.get_revision("0005").down_revision == "0004"
    assert script.get_revision("0004").down_revision == "0003"
    await migrate("0004")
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
    await migrate("0004")
    assert await snapshot() == before
    async with factory() as db:
        assert await db.get(OAuthClient, client.client_id) is not None
    await migrate("0003", down=True)
    assert await current_revision(engine) == "0003"
    assert await snapshot() == before
    assert await tables() == tables_before
    await migrate("0004")
    assert await snapshot() == before
    await _assert_historical_drift(engine, "0004")
    async with factory() as db:
        assert await db.get(OAuthClient, client.client_id) is None
    with pytest.raises(SchemaNotAtHead):
        await check_revision(engine)


async def test_0005_preserves_oauth_clients_and_p2b1_state(  # noqa: PLR0915 (sequential preservation)
    isolated_auth_engine: AsyncEngine,
) -> None:
    from datetime import timedelta

    from mcp.shared.auth import OAuthClientInformationFull
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.auth.oauth_clients import client_to_row
    from agents_collective.models import (
        ApiKey,
        AuthAdmission,
        LoginPending,
        OAuthClient,
        OAuthPendingAuthorization,
    )

    engine = isolated_auth_engine

    async def migrate(revision: str, *, down: bool = False) -> None:
        async with engine.begin() as conn:

            def run(connection: Connection) -> None:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                (command.downgrade if down else command.upgrade)(cfg, revision)

            await conn.run_sync(run)

    await migrate("0004")
    now = utcnow()
    factory = async_sessionmaker(engine)
    async with factory.begin() as db:
        db.add(User(id="preserved-user", display_name="migration"))
        db.add(client_to_row(OAuthClientInformationFull(client_id="preserved-client")))
        await db.flush()
        db.add(
            Identity(
                id="identity",
                user_id="preserved-user",
                issuer="synthetic",
                subject="subject",
                provider="google",
            )
        )
        await db.execute(
            insert(cast(Table, ConsoleSession.__table__)).values(
                id="session",
                user_id="preserved-user",
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                expires_at=now + timedelta(days=1),
            )
        )
        await db.execute(
            insert(cast(Table, LoginPending.__table__)).values(
                id="login",
                browser_token_hash="b" * 64,
                verifier_enc="synthetic",
                return_path="/login",
                expires_at=now + timedelta(seconds=300),
            )
        )
        db.add(
            ApiKey(
                id="key",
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
        await db.execute(
            insert(cast(Table, Audit.__table__)).values(
                id="audit", at=now, actor_user="preserved-user", action="migration.0005"
            )
        )

    async def snapshot() -> dict[str, list[Any]]:
        async with factory() as db:
            return {
                model.__tablename__: list(
                    (await db.execute(select(*_historical_columns(model.__table__)))).all()
                )
                for model in [
                    User,
                    Identity,
                    ConsoleSession,
                    LoginPending,
                    Audit,
                    AuthAdmission,
                    ApiKey,
                    OAuthClient,
                ]
            }

    before = await snapshot()
    await migrate("0005")
    assert await current_revision(engine) == "0005"
    assert await snapshot() == before
    await _assert_historical_drift(engine, "0005")
    with pytest.raises(SchemaNotAtHead):
        await check_revision(engine)
    pending = dict(
        id="pending",
        handle_hash="f" * 64,
        client_id="preserved-client",
        redirect_uri="https://client.example/cb",
        redirect_uri_provided_explicitly=True,
        resource="https://server.example/mcp",
        scope="collective",
        code_challenge="A" * 43,
        state="synthetic-state",
        created_at=now,
        expires_at=now + timedelta(seconds=300),
    )
    invalid_rows: list[dict[str, Any]] = [
        dict(scope="identity"),
        dict(code_challenge="bad"),
        dict(expires_at=now),
        dict(client_id="missing"),
    ]
    for changes in invalid_rows:
        with pytest.raises(IntegrityError):
            async with factory.begin() as db:
                await db.execute(
                    insert(cast(Table, OAuthPendingAuthorization.__table__)).values(
                        **(pending | changes)
                    )
                )
    async with factory.begin() as db:
        await db.execute(insert(cast(Table, OAuthPendingAuthorization.__table__)).values(**pending))
    with pytest.raises(IntegrityError):
        async with factory.begin() as db:
            await db.execute(
                insert(cast(Table, OAuthPendingAuthorization.__table__)).values(
                    **(pending | {"id": "duplicate"})
                )
            )
    await migrate("0004", down=True)
    assert await snapshot() == before
    async with engine.connect() as conn:
        assert "ac_oauth_pending_authorizations" not in await conn.run_sync(
            lambda c: inspect(c).get_table_names()
        )
    await migrate("0005")
    assert await snapshot() == before
    await _assert_historical_drift(engine, "0005")
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthPendingAuthorization)) == 0
    with pytest.raises(SchemaNotAtHead):
        await check_revision(engine)


_M1_AUDIT_COLUMNS = {"workspace_id", "task_id", "outcome", "origin"}


_D_COLUMNS = {
    "ac_login_pending": {"oauth_pending_id", "oauth_browser_nonce_hash"},
    "ac_oauth_pending_authorizations": {
        "browser_nonce_hash",
        "console_session_id",
        "owner_user_id",
    },
}


def _historical_columns(table: Any) -> list[Any]:
    return [
        column
        for column in table.c
        if column.name
        not in _D_COLUMNS.get(table.name, set())
        | {"pending_join_token_hash", "pending_join_expires_at", "join_pending_id"}
        | (_M1_AUDIT_COLUMNS if table.name == "ac_audit" else set())
    ]


def _normalized_drift(value: Any) -> Any:
    """Retain nested Alembic operations and complete changed-object inventories."""
    if isinstance(value, Column):
        return (
            "column",
            value.table.name if value.table is not None else None,
            value.name,
            str(value.type),
            value.nullable,
            tuple(sorted((fk.target_fullname, fk.ondelete) for fk in value.foreign_keys)),
        )
    if isinstance(value, Table):
        return (
            "table",
            value.name,
            tuple(_normalized_drift(c) for c in value.c),
            tuple(sorted(str(c.name) for c in value.constraints)),
        )
    if isinstance(value, Index):
        return (
            "index",
            value.table.name if value.table is not None else None,
            value.name,
            value.unique,
            tuple(c.name for c in value.columns),
        )
    if isinstance(value, ForeignKeyConstraint):
        return (
            "fk",
            value.table.name,
            value.name,
            tuple(c.name for c in value.columns),
            tuple(fk.target_fullname for fk in value.elements),
            value.ondelete,
        )
    if isinstance(value, list | tuple):
        return tuple(_normalized_drift(item) for item in value)
    return value


async def _assert_historical_drift(engine: AsyncEngine, revision: str) -> None:
    missing = {
        "ac_oauth_client_activity",
        "ac_oauth_consents",
        "ac_oauth_authorization_codes",
        "ac_oauth_token_families",
        "ac_oauth_token_pairs",
    }
    if revision in {"0003", "0004"}:
        missing.add("ac_oauth_pending_authorizations")
    if revision == "0003":
        missing.add("ac_oauth_clients")
    if revision == "0007":
        missing = {"ac_oauth_client_activity"}
    if revision == "0008":
        missing = {"ac_workspaces", "ac_members", "ac_events"}
    missing.update({"ac_workspaces", "ac_members", "ac_events"})
    missing.update({"ac_invites", "ac_invite_redemptions", "ac_join_pending"})
    missing.update({"ac_tasks", "ac_task_attempts", "ac_task_mutations", "ac_agent_task_grants"})
    missing.update({"ac_artifact_versions", "ac_reviews"})
    missing.update({"ac_agents", "ac_agent_workspaces", "ac_messaging_grants", "ac_a2a_tasks"})
    missing.update({"ac_a2a_delivery_heads", "ac_a2a_delivery_events", "ac_a2a_listeners"})
    missing.update(
        {
            "ac_deletion_receipts",
            "ac_console_interactive_auth",
            "ac_privacy_exports",
            "ac_erasure_requests",
            "ac_identity_suppression",
        }
    )
    missing.update(
        {
            "ac_audit_tail",
            "ac_audit_intents",
            "ac_audit_checkpoints",
            "ac_audit_checkpoint_delivery",
        }
    )
    expected: list[Any] = [("add_index", index) for index in Audit.__table__.indexes]
    for name, columns in {
        "ac_console_sessions": {"pending_join_token_hash", "pending_join_expires_at"},
        "ac_login_pending": {"join_pending_id"},
        "ac_audit": _M1_AUDIT_COLUMNS,
    }.items():
        table = Base.metadata.tables[name]
        expected.extend(("add_column", None, name, table.c[column]) for column in sorted(columns))
        expected.extend(
            ("add_fk", fk)
            for fk in table.foreign_key_constraints
            if any(c.name in columns for c in fk.columns)
        )
    for name in sorted(missing):
        table = Base.metadata.tables[name]
        expected.append(("add_table", table))
        expected.extend(("add_index", index) for index in table.indexes)
    for name, columns in _D_COLUMNS.items():
        if revision in {"0007", "0008"} or name in missing:
            continue
        table = Base.metadata.tables[name]
        expected.extend(("add_column", None, name, table.c[column]) for column in sorted(columns))
        expected.extend(
            ("add_fk", fk)
            for fk in table.foreign_key_constraints
            if any(c.name in columns for c in fk.columns)
        )
    actual = await _drift(engine)
    assert sorted((_normalized_drift(x) for x in actual), key=repr) == sorted(
        (_normalized_drift(x) for x in expected), key=repr
    )
    # Alembic does not compare CHECKs: assert reflected names separately, excluding
    # ONLY the two explicitly new checks at historical revisions.
    async with engine.connect() as conn:

        def check(connection: Connection) -> None:
            inspector = inspect(connection)
            for table in Base.metadata.sorted_tables:
                if table.name in missing:
                    continue
                expected_checks = {
                    c.name
                    for c in table.constraints
                    if c.__class__.__name__ == "CheckConstraint"
                    and str(c.name)
                    not in {
                        "ck_ac_console_sessions_join_context_pair",
                        "ck_ac_login_pending_join_context_exclusive",
                    }
                    and (
                        revision in {"0007", "0008"}
                        or not str(c.name).endswith(("session_owner_pair", "oauth_context_pair"))
                    )
                }
                assert {
                    c["name"] for c in inspector.get_check_constraints(table.name)
                } == expected_checks

        await conn.run_sync(check)


async def test_0006_preserves_oauth_pending_and_login_state(
    isolated_auth_engine: AsyncEngine,
) -> None:
    from datetime import timedelta

    from sqlalchemy.ext.asyncio import async_sessionmaker

    engine = isolated_auth_engine

    async def migrate(revision: str, *, down: bool = False) -> None:
        async with engine.begin() as conn:

            def run(connection: Connection) -> None:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                (command.downgrade if down else command.upgrade)(cfg, revision)

            await conn.run_sync(run)

    await migrate("0005")
    now = utcnow()
    # Reflect the actual old schema for both seed and snapshot, not current ORM.
    async with engine.begin() as conn:
        metadata = await conn.run_sync(lambda c: _reflect_0005(c))
        await conn.execute(
            insert(metadata.tables["ac_users"]).values(id="migration-owner", created_at=now)
        )
        await conn.execute(
            insert(metadata.tables["ac_console_sessions"]).values(
                id="migration-session",
                user_id="migration-owner",
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                created_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_oauth_clients"]).values(
                client_id="migration-client", client_metadata={}, created_at=now
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_oauth_pending_authorizations"]).values(
                id="migration-intent",
                handle_hash="f" * 64,
                client_id="migration-client",
                redirect_uri="https://client.example/cb",
                redirect_uri_provided_explicitly=True,
                resource="https://server.example/mcp",
                scope="collective",
                code_challenge="A" * 43,
                state="preserved 雪",
                created_at=now,
                expires_at=now + timedelta(seconds=300),
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_login_pending"]).values(
                id="migration-login",
                browser_token_hash="b" * 64,
                verifier_enc="preserve-encrypted",
                return_path="/login",
                created_at=now,
                expires_at=now + timedelta(seconds=300),
            )
        )

    async def snapshot() -> dict[str, list[Any]]:
        async with engine.connect() as conn:
            return {
                name: list((await conn.execute(select(table))).all())
                for name, table in metadata.tables.items()
                if name != "alembic_version"
            }

    before = await snapshot()
    await _revision(engine, "0008")
    assert await current_revision(engine) == "0008"
    assert await snapshot() == before
    await _assert_historical_drift(engine, "0008")
    with pytest.raises(SchemaNotAtHead):
        await check_revision(engine)
    from sqlalchemy import update

    from agents_collective.models import LoginPending, OAuthConsent, OAuthPendingAuthorization

    factory = async_sessionmaker(engine)
    async with factory.begin() as db:
        pending = await db.get(OAuthPendingAuthorization, "migration-intent")
        login = (
            await db.execute(
                select(*[c for c in LoginPending.__table__.c if c.name != "join_pending_id"]).where(
                    LoginPending.id == "migration-login"
                )
            )
        ).one()
        assert pending is not None and login is not None
        assert (
            pending.browser_nonce_hash is None
            and pending.console_session_id is None
            and pending.owner_user_id is None
        )
        assert login.oauth_pending_id is None and login.oauth_browser_nonce_hash is None
        # D continuation fields can be populated and removed without deleting original rows.
        pending.browser_nonce_hash = "n" * 64
        pending.console_session_id = "migration-session"
        pending.owner_user_id = "migration-owner"
        await db.execute(
            update(LoginPending)
            .where(LoginPending.id == "migration-login")
            .values(oauth_pending_id=pending.id, oauth_browser_nonce_hash="n" * 64)
        )
        db.add(
            OAuthConsent(
                id="migration-consent",
                owner_user_id="migration-owner",
                client_id="migration-client",
                console_session_id="migration-session",
                originating_session_id="migration-session",
                resource="https://server.example/mcp",
                scope="collective",
                approved_at=now,
                issuance_expires_at=now + timedelta(seconds=60),
                lifecycle="issued",
            )
        )
    await migrate("0005", down=True)
    assert await snapshot() == before
    await _assert_historical_drift(engine, "0005")
    with pytest.raises(SchemaNotAtHead):
        await check_revision(engine)
    await upgrade_to_head_async(engine)
    assert await snapshot() == before and await _drift(engine) == []
    await check_revision(engine)


def _reflect_0005(connection: Connection) -> Any:
    from sqlalchemy import MetaData

    metadata = MetaData()
    metadata.reflect(connection)
    return metadata


def test_0006_names_do_not_depend_on_postgres_identifier_truncation() -> None:
    from sqlalchemy.dialects.postgresql import dialect

    preparer = dialect().identifier_preparer  # type: ignore[no-untyped-call]
    for name in (
        "ac_oauth_consents",
        "ac_oauth_authorization_codes",
        "ac_oauth_pending_authorizations",
        "ac_login_pending",
    ):
        table = Base.metadata.tables[name]
        for constraint in table.constraints:
            assert constraint.name is not None
            assert preparer.format_constraint(constraint) == constraint.name


def test_0006_postgres_ddl_orders_columns_before_dependent_checks() -> None:
    """PG executes batch operations in order; SQLite rebuild masked this failure."""
    import io

    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    revision = ScriptDirectory.from_config(alembic_config()).get_revision("0006")
    assert revision is not None
    output = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": output, "target_metadata": Base.metadata},
    )
    with Operations.context(context):
        revision.module.upgrade()
    sql = " ".join(output.getvalue().split())
    for table, check, columns in (
        (
            "ac_oauth_pending_authorizations",
            "session_owner_pair",
            ("browser_nonce_hash", "console_session_id", "owner_user_id"),
        ),
        (
            "ac_login_pending",
            "oauth_context_pair",
            ("oauth_pending_id", "oauth_browser_nonce_hash"),
        ),
    ):
        constraint = sql.index(f"ALTER TABLE {table} ADD CONSTRAINT ck_{table}_{check} CHECK")
        for column in columns:
            assert sql.index(f"ALTER TABLE {table} ADD COLUMN {column} ") < constraint
    output.seek(0)
    output.truncate()
    with Operations.context(context):
        revision.module.downgrade()
    sql = " ".join(output.getvalue().split())
    for table, check, columns in (
        (
            "ac_oauth_pending_authorizations",
            "session_owner_pair",
            ("console_session_id", "owner_user_id"),
        ),
        (
            "ac_login_pending",
            "oauth_context_pair",
            ("oauth_pending_id", "oauth_browser_nonce_hash"),
        ),
    ):
        constraint = sql.index(f"ALTER TABLE {table} DROP CONSTRAINT ck_{table}_{check}")
        for column in columns:
            assert constraint < sql.index(f"ALTER TABLE {table} DROP COLUMN {column}")


async def test_0007_preserves_oauth_consent_codes(isolated_auth_engine: AsyncEngine) -> None:
    """Reflect real0006, preserve historical rows and round-trip only disposable stores."""
    from datetime import timedelta

    from sqlalchemy import MetaData

    engine = isolated_auth_engine

    async def migrate(revision: str, *, down: bool = False) -> None:
        async with engine.begin() as conn:

            def run(connection: Connection) -> None:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                (command.downgrade if down else command.upgrade)(cfg, revision)

            await conn.run_sync(run)

    await migrate("0006")
    metadata = MetaData()
    async with engine.begin() as conn:
        await conn.run_sync(metadata.reflect)
        now = utcnow()
        await conn.execute(insert(metadata.tables["ac_users"]).values(id="e-owner", created_at=now))
        await conn.execute(
            insert(metadata.tables["ac_oauth_clients"]).values(
                client_id="e-client", client_metadata={}, created_at=now
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_identities"]).values(
                id="e-identity",
                user_id="e-owner",
                issuer="fixture",
                subject="subject",
                provider="google",
                created_at=now,
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_console_sessions"]).values(
                id="e-session",
                user_id="e-owner",
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="h" * 64,
                csrf_hash="c" * 64,
                created_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_oauth_pending_authorizations"]).values(
                id="e-pending",
                handle_hash="f" * 64,
                client_id="e-client",
                redirect_uri="https://client.example/cb",
                redirect_uri_provided_explicitly=False,
                resource="https://fixture.example/mcp",
                scope="collective",
                code_challenge="A" * 43,
                state="preserve 雪",
                created_at=now,
                expires_at=now + timedelta(seconds=300),
                console_session_id="e-session",
                owner_user_id="e-owner",
                browser_nonce_hash="b" * 64,
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_login_pending"]).values(
                id="e-login",
                browser_token_hash="p" * 64,
                verifier_enc="preserved-ciphertext",
                return_path="/oauth/consent",
                created_at=now,
                expires_at=now + timedelta(seconds=300),
                oauth_pending_id="e-pending",
                oauth_browser_nonce_hash="b" * 64,
            )
        )
        for lifecycle in ("issued", "active", "abandoned", "revoked"):
            terminal = now if lifecycle in ("abandoned", "revoked") else None
            approved = now - timedelta(seconds=60)
            await conn.execute(
                insert(metadata.tables["ac_oauth_consents"]).values(
                    id=lifecycle,
                    owner_user_id="e-owner",
                    client_id="e-client",
                    console_session_id=None,
                    originating_session_id="historical",
                    resource="https://fixture.example/mcp",
                    scope="collective",
                    approved_at=approved,
                    issuance_expires_at=now,
                    lifecycle=lifecycle,
                    activated_at=approved if lifecycle in ("active", "revoked") else None,
                    terminal_at=terminal,
                    revoked_at=now if lifecycle == "revoked" else None,
                )
            )

        await conn.execute(
            insert(metadata.tables["ac_oauth_authorization_codes"]).values(
                id="e-code",
                code_hash="d" * 64,
                consent_id="issued",
                client_id="e-client",
                owner_user_id="e-owner",
                console_session_id="e-session",
                redirect_uri="https://client.example/cb",
                redirect_uri_provided_explicitly=False,
                resource="https://fixture.example/mcp",
                scope="collective",
                code_challenge="A" * 43,
                created_at=now,
                expires_at=now + timedelta(seconds=300),
            )
        )

    async def snapshot() -> dict[str, list[Any]]:
        async with engine.connect() as conn:
            return {
                name: list((await conn.execute(select(table))).all())
                for name, table in metadata.tables.items()
                if name != "alembic_version"
            }

    before = await snapshot()
    await migrate("0007")
    await _assert_historical_drift(engine, "0007")
    assert before == await snapshot()
    await migrate("0006", down=True)
    assert before == await snapshot()
    await migrate("0007")
    await _assert_historical_drift(engine, "0007")
    assert before == await snapshot()


async def test_0008_preserves_held_client_pending(isolated_auth_engine: AsyncEngine) -> None:
    """A referenced0007 client must survive activity backfill without FK cascades."""
    from datetime import timedelta

    from sqlalchemy import MetaData

    engine = isolated_auth_engine
    async with engine.begin() as conn:

        def old_head(connection: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "0007")

        await conn.run_sync(old_head)
        metadata = MetaData()
        await conn.run_sync(metadata.reflect)
        now = utcnow()
        await conn.execute(
            insert(metadata.tables["ac_oauth_clients"]).values(
                client_id="f-held-client", client_metadata={}, created_at=now
            )
        )
        await conn.execute(
            insert(metadata.tables["ac_oauth_pending_authorizations"]).values(
                id="f-held-pending",
                handle_hash="f" * 64,
                client_id="f-held-client",
                redirect_uri="https://client.example/cb",
                redirect_uri_provided_explicitly=False,
                resource="https://fixture.example/mcp",
                scope="collective",
                code_challenge="A" * 43,
                created_at=now,
                expires_at=now + timedelta(seconds=300),
            )
        )
    await upgrade_to_head_async(engine)
    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                select(func.count()).select_from(metadata.tables["ac_oauth_pending_authorizations"])
            )
            == 1
        )
        clients = metadata.tables["ac_oauth_clients"]
        assert await conn.scalar(select(func.count()).select_from(clients)) == 1


async def _revision(engine: AsyncEngine, target: str, *, down: bool = False) -> None:
    async with engine.begin() as conn:

        def run(connection: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = connection
            (command.downgrade if down else command.upgrade)(cfg, target)

        await conn.run_sync(run)


async def _seed_activity_graph(engine: AsyncEngine) -> Any:
    """Revision-reflected0007, including every inbound owner and opaque stored column."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import MetaData

    await _revision(engine, "0007")
    now = datetime(2020, 1, 1, tzinfo=UTC)
    future = utcnow() + timedelta(days=1)
    async with engine.begin() as conn:
        metadata = MetaData()
        await conn.run_sync(metadata.reflect)
        t = metadata.tables
        await conn.execute(insert(t["ac_users"]).values(id="owner-f", created_at=now))
        await conn.execute(
            insert(t["ac_identities"]).values(
                id="identity-f",
                user_id="owner-f",
                issuer="fixture",
                subject="subject-f",
                provider="google",
                created_at=now,
            )
        )
        for n, life in enumerate(("issued", "active", "abandoned", "revoked")):
            cid, sid = f"client-{n}", f"session-{n}"
            browser_bound = life in {"abandoned", "revoked"}
            await conn.execute(
                insert(t["ac_oauth_clients"]).values(
                    client_id=cid, client_metadata={"opaque": ["雪", n]}, created_at=now
                )
            )
            await conn.execute(
                insert(t["ac_console_sessions"]).values(
                    id=sid,
                    user_id="owner-f",
                    token_prefix=f"prefix-{n}",
                    token_hash=str(n) * 64,
                    csrf_hash="c" * 64,
                    created_at=now,
                    expires_at=now + timedelta(days=1) if n % 2 else future,
                    revoked_at=now if n % 2 else None,
                )
            )
            await conn.execute(
                insert(t["ac_api_keys"]).values(
                    id=f"key-{n}",
                    user_id="owner-f",
                    name="fixture",
                    key_prefix=f"pref-{n}",
                    key_hash=str(n) * 64,
                    created_at=now,
                    expires_at=now + timedelta(days=1) if n % 2 else future,
                    revoked_at=now if n % 2 else None,
                )
            )
            await conn.execute(
                insert(t["ac_oauth_pending_authorizations"]).values(
                    id=f"pending-{n}",
                    handle_hash=str(n) * 64,
                    client_id=cid,
                    redirect_uri="https://client.example/cb",
                    redirect_uri_provided_explicitly=bool(n % 2),
                    resource="https://fixture.example/mcp",
                    scope="collective",
                    code_challenge="A" * 43,
                    state="opaque-state-雪",
                    created_at=now,
                    expires_at=future if n % 2 else now + timedelta(seconds=1),
                    console_session_id=sid if browser_bound else None,
                    owner_user_id="owner-f" if browser_bound else None,
                    browser_nonce_hash="b" * 64 if browser_bound else None,
                )
            )
            await conn.execute(
                insert(t["ac_login_pending"]).values(
                    id=f"login-{n}",
                    browser_token_hash=str(n) * 64,
                    verifier_enc="opaque-ciphertext",
                    return_path="/oauth/consent",
                    created_at=now,
                    expires_at=now + timedelta(seconds=300),
                    oauth_pending_id=f"pending-{n}",
                    oauth_browser_nonce_hash="b" * 64,
                )
            )
            approved = now + timedelta(seconds=10)
            issuance_end = now + timedelta(seconds=70)
            terminal = (
                issuance_end
                if life == "abandoned"
                else now + timedelta(seconds=80)
                if life == "revoked"
                else None
            )
            await conn.execute(
                insert(t["ac_oauth_consents"]).values(
                    id=f"consent-{n}",
                    owner_user_id="owner-f",
                    client_id=cid,
                    console_session_id=sid,
                    originating_session_id=sid,
                    resource="https://fixture.example/mcp",
                    scope="collective",
                    approved_at=approved,
                    issuance_expires_at=issuance_end,
                    lifecycle=life,
                    activated_at=approved if life in ("active", "revoked") else None,
                    terminal_at=terminal,
                    revoked_at=terminal if life == "revoked" else None,
                )
            )
            await conn.execute(
                insert(t["ac_oauth_authorization_codes"]).values(
                    id=f"code-{n}",
                    code_hash=str(n) * 64,
                    consent_id=f"consent-{n}",
                    client_id=cid,
                    owner_user_id="owner-f",
                    console_session_id=sid,
                    redirect_uri="https://client.example/cb",
                    redirect_uri_provided_explicitly=bool(n % 2),
                    resource="https://fixture.example/mcp",
                    scope="collective",
                    code_challenge="A" * 43,
                    created_at=approved,
                    expires_at=issuance_end,
                    consumed_at=approved if n % 2 else None,
                )
            )
            if life in ("active", "revoked"):
                issued = now + timedelta(seconds=20)
                await conn.execute(
                    insert(t["ac_oauth_token_families"]).values(
                        id=f"family-{n}",
                        consent_id=f"consent-{n}",
                        owner_user_id="owner-f",
                        client_id=cid,
                        resource="https://fixture.example/mcp",
                        scope="collective",
                        created_at=issued,
                        refresh_expires_at=now + timedelta(days=30),
                        retention_expires_at=now + timedelta(days=31),
                        current_generation=1,
                        revoked_at=terminal,
                    )
                )
                for generation in (0, 1):
                    rotated = issued + timedelta(seconds=5) if generation == 0 else None
                    await conn.execute(
                        insert(t["ac_oauth_token_pairs"]).values(
                            id=f"pair-{n}-{generation}",
                            family_id=f"family-{n}",
                            generation=generation,
                            access_hash=f"{n}{generation}" * 32,
                            refresh_hash=f"{n}{generation}" * 32,
                            created_at=issued + timedelta(seconds=5 * generation),
                            access_expires_at=now + timedelta(hours=1),
                            refresh_expires_at=now + timedelta(days=30),
                            rotated_at=rotated,
                            revoked_at=rotated or terminal,
                            successor_id=f"pair-{n}-1" if rotated else None,
                            successor_enc="opaque-grace-ciphertext" if rotated else None,
                            grace_expires_at=issued + timedelta(seconds=35) if rotated else None,
                        )
                    )
        # More than two backfill batches, no issuance evidence, including an idle registration.
        await conn.execute(
            insert(t["ac_oauth_clients"]),
            [
                dict(client_id=f"plain-{n:03}", client_metadata={}, created_at=now)
                for n in range(205)
            ],
        )
    return metadata


async def _graph_snapshot(engine: AsyncEngine, metadata: Any) -> Any:
    async with engine.connect() as conn:
        data = {
            name: list(
                (await conn.execute(select(table).order_by(*table.primary_key.columns))).all()
            )
            for name, table in sorted(metadata.tables.items())
            if name != "alembic_version"
        }

        def schema(connection: Connection) -> Any:
            inspector = inspect(connection)
            return {
                name: {
                    "columns": [
                        {**column, "type": str(column["type"])}
                        for column in inspector.get_columns(name)
                    ],
                    "pk": inspector.get_pk_constraint(name),
                    "fk": inspector.get_foreign_keys(name),
                    "checks": inspector.get_check_constraints(name),
                    "unique": inspector.get_unique_constraints(name),
                    "indexes": inspector.get_indexes(name),
                }
                for name in sorted(metadata.tables)
                if name != "alembic_version"
            }

        shape = await conn.run_sync(schema)
        if conn.dialect.name == "sqlite":
            assert await conn.scalar(text("PRAGMA foreign_keys")) == 1
            assert (await conn.execute(text("PRAGMA foreign_key_check"))).all() == []
        return data, shape


async def test_0008_populated_graph_roundtrip(isolated_auth_engine: AsyncEngine) -> None:  # noqa: PLR0915 (sequential schema preservation proof)
    from datetime import timedelta

    from agents_collective.db import to_aware_utc
    from agents_collective.models import OAuthClientActivity

    engine = isolated_auth_engine
    metadata = await _seed_activity_graph(engine)
    before = await _graph_snapshot(engine, metadata)
    # Assert reflected inbound edges, not a handpicked child count alone.
    inbound = {
        (table.name, fk.parent.name, fk.column.table.name, fk.ondelete)
        for table in metadata.tables.values()
        for fk in table.foreign_keys
    }
    assert {
        ("ac_oauth_pending_authorizations", "client_id", "ac_oauth_clients", "CASCADE"),
        ("ac_oauth_consents", "client_id", "ac_oauth_clients", "CASCADE"),
        ("ac_oauth_authorization_codes", "client_id", "ac_oauth_clients", "CASCADE"),
        ("ac_oauth_token_families", "client_id", "ac_oauth_clients", "RESTRICT"),
        ("ac_login_pending", "oauth_pending_id", "ac_oauth_pending_authorizations", "CASCADE"),
        ("ac_oauth_token_pairs", "family_id", "ac_oauth_token_families", "CASCADE"),
    } <= inbound
    first = None
    for turn in range(2):
        await _revision(engine, "0008")
        assert await current_revision(engine) == "0008"
        await _assert_historical_drift(engine, "0008")
        assert await _graph_snapshot(engine, metadata) == before
        async with engine.connect() as conn:
            activity = (
                await conn.execute(
                    select(OAuthClientActivity.__table__).order_by(OAuthClientActivity.client_id)
                )
            ).all()
            assert len(activity) == 209  # noqa: PLR2004 (four graph clients and205 backfill rows)
            by_id = {r.client_id: r for r in activity}
            created = to_aware_utc(before[0]["ac_oauth_clients"][0].created_at)
            assert by_id["plain-000"].last_token_issued_at is None
            assert by_id["plain-000"].idle_expires_at == created + timedelta(days=30)
            assert by_id["client-3"].last_token_issued_at == created + timedelta(seconds=25)
            assert by_id["client-3"].idle_expires_at == created + timedelta(seconds=25, days=30)
            if first is None:
                first = activity
            else:
                assert activity == first
        if turn == 0:
            await _revision(engine, "0007", down=True)
            assert await _graph_snapshot(engine, metadata) == before
            async with engine.connect() as conn:
                assert not await conn.run_sync(
                    lambda c: inspect(c).has_table("ac_oauth_client_activity")
                )
    await _revision(engine, "0009")
    assert await _graph_snapshot(engine, metadata) == before
    await upgrade_to_head_async(engine)
    assert await current_revision(engine) == "0022"
    assert await _drift(engine) == []
    at_head = await _graph_snapshot(engine, metadata)
    assert at_head[0] == before[0]
    # New physical connection enforces FK/check/uniqueness after both directions.
    from sqlalchemy.exc import IntegrityError

    async with engine.connect() as one, engine.connect() as two:
        assert one.sync_connection is not None and two.sync_connection is not None
        assert one.sync_connection.connection is not two.sync_connection.connection
        if two.dialect.name == "sqlite":
            assert await two.scalar(text("PRAGMA foreign_keys")) == 1
        await two.rollback()
        for values in [
            dict(
                client_id="orphan", created_at=created, idle_expires_at=created + timedelta(days=30)
            ),
            dict(
                client_id="plain-000",
                created_at=created,
                idle_expires_at=created + timedelta(days=30),
            ),
            dict(client_id="plain-001", created_at=created, idle_expires_at=created),
        ]:
            with pytest.raises(IntegrityError):
                async with two.begin():
                    await two.execute(insert(OAuthClientActivity), values)
    from sqlalchemy import update

    async with engine.connect() as conn:
        for invalid in (
            {"idle_expires_at": created},
            {"last_token_issued_at": created - timedelta(seconds=1)},
        ):
            with pytest.raises(IntegrityError):
                async with conn.begin():
                    await conn.execute(
                        update(OAuthClientActivity)
                        .where(OAuthClientActivity.client_id == "plain-000")
                        .values(**invalid)
                    )
    assert await _graph_snapshot(engine, metadata) == at_head


@pytest.mark.parametrize("stage", ["created", "backfill", "version", "downgrade"])
@pytest.mark.parametrize("cancel", [False, True])
async def test_0008_transactional_fault_rollback_retry(
    isolated_auth_engine: AsyncEngine, stage: str, cancel: bool
) -> None:
    import asyncio

    from sqlalchemy import event

    engine = isolated_auth_engine
    metadata = await _seed_activity_graph(engine)
    if stage == "downgrade":
        await _revision(engine, "0008")
    expected_revision = "0008" if stage == "downgrade" else "0007"
    before = await _graph_snapshot(engine, metadata)
    fired = False
    inserts = 0

    def fault(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: Any
    ) -> None:
        nonlocal fired, inserts
        sql = statement.strip().lower()
        if sql.startswith("insert into ac_oauth_client_activity"):
            inserts += 1
        match = (
            (stage == "created" and sql.startswith("create table ac_oauth_client_activity"))
            or (
                stage == "backfill"
                and inserts == 2  # noqa: PLR2004 (mid-batch failure)
                and sql.startswith("insert into ac_oauth_client_activity")
            )
            or (stage == "version" and sql.startswith("update alembic_version"))
            or (stage == "downgrade" and sql.startswith("drop table ac_oauth_client_activity"))
        )
        if match:
            fired = True
            raise (
                asyncio.CancelledError() if cancel else RuntimeError("synthetic migration failure")
            )

    event.listen(engine.sync_engine, "after_cursor_execute", fault)
    try:
        with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
            await _revision(engine, "0007", down=True) if stage == "downgrade" else await _revision(
                engine, "0008"
            )
    finally:
        event.remove(engine.sync_engine, "after_cursor_execute", fault)
    assert fired
    assert await current_revision(engine) == expected_revision
    assert await _graph_snapshot(engine, metadata) == before
    async with engine.connect() as conn:
        assert await conn.run_sync(lambda c: inspect(c).has_table("ac_oauth_client_activity")) is (
            stage == "downgrade"
        )
    # Reconnect concurrently to prove the failed transaction did not weaken FK enforcement.
    from sqlalchemy.exc import IntegrityError

    pending = metadata.tables["ac_oauth_pending_authorizations"]
    invalid = dict(before[0][pending.name][0]._mapping)
    invalid.update(id="orphan-after-fault", handle_hash="e" * 64, client_id="not-a-parent")
    async with engine.connect() as held, engine.connect() as independent:
        assert held.sync_connection is not independent.sync_connection
        if independent.dialect.name == "sqlite":
            assert await independent.scalar(text("PRAGMA foreign_keys")) == 1
            await independent.rollback()
        with pytest.raises(IntegrityError):
            async with independent.begin():
                await independent.execute(insert(pending).values(**invalid))
    if stage == "downgrade":
        await _assert_historical_drift(engine, "0008")
        await _revision(engine, "0007", down=True)
    await _revision(engine, "0008")
    assert await current_revision(engine) == "0008"
    assert await _graph_snapshot(engine, metadata) == before


async def test_0008_impossible_history_rolls_back_without_lifetime_invention(
    isolated_auth_engine: AsyncEngine,
) -> None:
    from datetime import timedelta

    from sqlalchemy import update

    engine = isolated_auth_engine
    metadata = await _seed_activity_graph(engine)
    table = metadata.tables["ac_oauth_clients"]
    async with engine.begin() as conn:
        original = await conn.scalar(
            select(table.c.created_at).where(table.c.client_id == "client-1")
        )
        assert original is not None
        await conn.execute(
            update(table)
            .where(table.c.client_id == "client-1")
            .values(created_at=original + timedelta(days=1))
        )
    before = await _graph_snapshot(engine, metadata)
    with pytest.raises(ValueError, match="Invalid OAuth activity history"):
        await upgrade_to_head_async(engine)
    assert await current_revision(engine) == "0007"
    assert await _graph_snapshot(engine, metadata) == before
    async with engine.begin() as conn:
        assert not await conn.run_sync(lambda c: inspect(c).has_table("ac_oauth_client_activity"))
        await conn.execute(
            update(table).where(table.c.client_id == "client-1").values(created_at=original)
        )
    await upgrade_to_head_async(engine)
    assert await _drift(engine) == []


async def test_0008_independent_connection_lock_release(isolated_auth_engine: AsyncEngine) -> None:
    import asyncio
    from contextlib import suppress

    from sqlalchemy import event

    from agents_collective.models import AuthAdmission

    engine = isolated_auth_engine
    metadata = await _seed_activity_graph(engine)
    before = await _graph_snapshot(engine, metadata)
    entered = asyncio.Event()
    async with engine.connect() as first, engine.connect() as second:

        def observe(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
            if conn is second.sync_connection and (
                statement.startswith("BEGIN IMMEDIATE") or "FOR UPDATE" in statement
            ):
                entered.set()

        event.listen(engine.sync_engine, "before_cursor_execute", observe)

        async def competing() -> None:
            async with second.begin():
                await second.execute(
                    select(AuthAdmission).where(AuthAdmission.id == 1).with_for_update()
                )
                if second.dialect.name == "sqlite":
                    assert await second.scalar(text("PRAGMA foreign_keys")) == 1
                    assert (await second.execute(text("PRAGMA foreign_key_check"))).all() == []

        waiter = None
        try:
            async with first.begin():
                await first.execute(
                    select(AuthAdmission).where(AuthAdmission.id == 1).with_for_update()
                )
                waiter = asyncio.create_task(competing())
                await asyncio.wait_for(entered.wait(), 3)
                assert not waiter.done()
            await asyncio.wait_for(waiter, 3)
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", observe)
            if waiter is not None and not waiter.done():
                waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await waiter
    assert await _graph_snapshot(engine, metadata) == before
    await _revision(engine, "0009")
    assert await _graph_snapshot(engine, metadata) == before
    await upgrade_to_head_async(engine)
    assert (await _graph_snapshot(engine, metadata))[0] == before[0]


# Independent of ORM metadata. One entry per column in physical order.
_M2_COLUMNS = {
    "ac_audit_tail": "id:i epoch:36 last_sequence:b baseline_through:b",
    "ac_audit_intents": (
        "sequence:b audit_id:36 at:t enqueued_at:t action:64 origin:16? outcome:16?"
    ),
    "ac_audit_checkpoints": "first_sequence:b last_sequence:b digest:64 payload:x",
    "ac_audit_checkpoint_delivery": (
        "first_sequence:b state:24 attempts:i lease_token:36? lease_until:t? retry_at:t? "
        "error_code:32? remote_version:64? retention_until:t? verified_at:t?"
    ),
    "ac_console_interactive_auth": "session_id:36 verified_at:t",
    "ac_privacy_exports": "id:36 user_id:36 session_id:36 expires_at:t ciphertext:x",
    "ac_erasure_requests": (
        "id:36 user_id:36 accepted_at:t state:32 status_hash:64 status_expires_at:t"
    ),
    "ac_identity_suppression": "key_id:32 digest:64 expires_at:t",
}
_M2_FKS = {
    "ac_audit_intents": {"audit_id": ("ac_audit", "RESTRICT")},
    "ac_audit_checkpoint_delivery": {"first_sequence": ("ac_audit_checkpoints", "RESTRICT")},
    "ac_console_interactive_auth": {"session_id": ("ac_console_sessions", "CASCADE")},
    "ac_privacy_exports": {
        "user_id": ("ac_users", "CASCADE"),
        "session_id": ("ac_console_sessions", "CASCADE"),
    },
    "ac_erasure_requests": {"user_id": ("ac_users", "RESTRICT")},
}
_M2_UNIQUE = {
    "ac_audit_intents": "audit_id",
    "ac_audit_checkpoints": "last_sequence",
    "ac_privacy_exports": "user_id",
    "ac_erasure_requests": "user_id",
}
_M2_CHECKS = {
    "ac_audit_tail": {
        "singleton": "id=1",
        "bounds": "last_sequence>=baseline_throughandbaseline_through>=0",
    },
    "ac_audit_checkpoints": {"bounds": "last_sequence>=first_sequence"},
    "ac_audit_checkpoint_delivery": {
        "state": "statein'pending','leased','published_unverified','verified','blocked'",
        "attempts": "attempts>=0",
    },
    "ac_erasure_requests": {
        "pending_only": "state='accepted_pending_erasure'",
        "status_expiry": "status_expires_at>accepted_at",
    },
    "ac_identity_suppression": {
        "key_id_length": "lengthkey_idbetween1and32",
        "digest_length": "lengthdigest=64",
    },
}
_M2_RECEIPT_REVISION = 20
_M2_EXPIRY_REVISION = 18
_M2_TABLE_REVISION = {
    "ac_audit_tail": 16,
    "ac_audit_intents": 16,
    "ac_audit_checkpoints": 16,
    "ac_audit_checkpoint_delivery": 16,
    "ac_console_interactive_auth": 17,
    "ac_privacy_exports": 17,
    "ac_erasure_requests": 19,
    "ac_identity_suppression": 19,
}


def _assert_m2_catalog(connection: Connection, revision: int) -> None:
    catalog = inspect(connection)
    dialect = connection.dialect
    postgres = dialect.name == "postgresql"
    types = {
        "i": "INTEGER",
        "b": "BIGINT",
        "t": "TIMESTAMP WITH TIME ZONE" if postgres else "DATETIME",
        "x": "BYTEA" if postgres else "BLOB",
    }
    actual_tables = set(catalog.get_table_names())
    for table, added in _M2_TABLE_REVISION.items():
        if revision < added:
            assert table not in actual_tables
            continue
        columns = _M2_COLUMNS[table]
        if table == "ac_audit_checkpoint_delivery" and revision == _M2_RECEIPT_REVISION:
            columns = columns.replace("remote_version:64?", "remote_version:1024?")
            columns += " sink_identity:80 retention_mode:16?"
        expected = []
        for entry in columns.split():
            name, kind = entry.split(":")
            base_type = kind.removesuffix("?")
            default = "'test_file'" if name == "sink_identity" else None
            expected.append(
                (name, types.get(base_type, f"VARCHAR({base_type})"), kind.endswith("?"), default)
            )
        assert [
            (
                col["name"],
                col["type"].compile(dialect=dialect),
                col["nullable"],
                (col["default"] or "").removesuffix("::character varying") or None,
            )
            for col in catalog.get_columns(table)
        ] == expected
        pk = catalog.get_pk_constraint(table)
        assert pk["name"] == f"pk_{table}"
        assert pk["constrained_columns"] == (
            ["key_id", "digest"] if table == "ac_identity_suppression" else [expected[0][0]]
        )
        foreign_keys = _M2_FKS.get(table, {})
        assert {
            (
                fk["name"],
                tuple(fk["constrained_columns"]),
                fk["referred_table"],
                tuple(fk["referred_columns"]),
                fk["options"].get("ondelete"),
            )
            for fk in catalog.get_foreign_keys(table)
        } == {
            (
                "fk_ac_checkpoint_delivery_batch"
                if target == "ac_audit_checkpoints"
                else f"fk_{table}_{column}_{target}",
                (column,),
                target,
                ("first_sequence" if target == "ac_audit_checkpoints" else "id",),
                action,
            )
            for column, (target, action) in foreign_keys.items()
        }
        unique = _M2_UNIQUE.get(table)
        assert {
            (constraint["name"], tuple(constraint["column_names"]))
            for constraint in catalog.get_unique_constraints(table)
        } == ({(f"uq_{table}_{unique}", (unique,))} if unique else set())
        checks = {}
        for check in catalog.get_check_constraints(table):
            # PostgreSQL deparses IN as ANY(array) and BETWEEN as paired comparisons.
            sql = re.sub(r"::(?:character varying|text)(?:\[\])?", "", check["sqltext"])
            sql = re.sub(r"[\s()\[\]]", "", sql.lower()).replace("=anyarray", "in")
            if sql == "lengthkey_id>=1andlengthkey_id<=32":
                sql = "lengthkey_idbetween1and32"
            checks[check["name"]] = sql
        assert checks == {
            f"ck_{table}_{name}": sql for name, sql in _M2_CHECKS.get(table, {}).items()
        }
        assert {
            (idx["name"], tuple(idx["column_names"]), bool(idx["unique"]))
            for idx in catalog.get_indexes(table)
            if not idx.get("duplicates_constraint")
        } == (
            {
                ("ix_ac_privacy_exports_session_id", ("session_id",), False),
                ("ix_ac_privacy_exports_expires_at", ("expires_at",), False),
            }
            if table == "ac_privacy_exports"
            else set()
        )
    expiry = [
        (idx["column_names"], idx["unique"])
        for idx in catalog.get_indexes("ac_a2a_tasks")
        if idx["name"] == "ix_ac_a2a_tasks_expiry_id"
    ]
    assert expiry == ([(["expires_at", "id"], False)] if revision >= _M2_EXPIRY_REVISION else [])


async def test_m2_frozen_intermediate_catalog_and_actions(
    isolated_auth_engine: AsyncEngine,
) -> None:
    def exercise(connection: Connection) -> None:
        config = alembic_config()
        config.attributes["connection"] = connection
        actions = {
            16: "task.get",
            17: "privacy.view",
            18: "system.retention_sweep",
            19: "privacy.erasure_accepted",
        }
        for rev in range(16, 21):
            command.upgrade(config, f"{rev:04}")
            _assert_m2_catalog(connection, rev)
            for introduced, action in actions.items():
                insert_audit = text(
                    "INSERT INTO ac_audit (id, at, action) VALUES (:id, CURRENT_TIMESTAMP, :action)"
                )
                params = {"id": f"historical-{rev}-{introduced}", "action": action}
                if introduced > rev:
                    with pytest.raises(IntegrityError), connection.begin_nested():
                        connection.execute(insert_audit, params)
                else:
                    with connection.begin_nested() as sample:
                        connection.execute(insert_audit, params)
                        assert (
                            connection.execute(
                                text("SELECT action FROM ac_audit_intents WHERE audit_id = :id"),
                                {"id": params["id"]},
                            ).scalar_one()
                            == action
                        )
                        sample.rollback()
        for rev in range(19, 14, -1):
            command.downgrade(config, f"{rev:04}")
            _assert_m2_catalog(connection, rev)
        assert MigrationContext.configure(connection).get_current_revision() == "0015"
        if connection.dialect.name == "postgresql":
            trigger_query = """
                SELECT 1 FROM pg_catalog.pg_trigger
                WHERE tgrelid = 'ac_audit'::regclass AND tgname = 'ac_audit_enqueue'
            """
        else:
            trigger_query = """
                SELECT 1 FROM sqlite_master
                WHERE type = 'trigger' AND tbl_name = 'ac_audit' AND name = 'ac_audit_enqueue'
            """
        assert connection.exec_driver_sql(trigger_query).first() is None

        command.upgrade(config, "0020")
        _assert_m2_catalog(connection, 20)
        connection.exec_driver_sql(
            "INSERT INTO ac_audit (id, at, action) "
            "VALUES ('after-round-trip', CURRENT_TIMESTAMP, 'task.get')"
        )
        assert connection.exec_driver_sql(
            "SELECT sequence, action FROM ac_audit_intents WHERE audit_id = 'after-round-trip'"
        ).one() == (1, "task.get")

    async with isolated_auth_engine.begin() as conn:
        await conn.run_sync(exercise)


@pytest.mark.parametrize(
    ("revision", "action", "error"),
    [
        ("0016", "task.get", "populated audit integrity queue"),
        ("0017", "privacy.view", "privacy audit vocabulary"),
        ("0018", "system.retention_sweep", "retention audit vocabulary"),
        ("0019", "privacy.erasure_accepted", "erasure audit vocabulary"),
    ],
)
async def test_m2_historical_downgrade_keeps_populated_vocabulary(
    isolated_auth_engine: AsyncEngine, revision: str, action: str, error: str
) -> None:
    def exercise(connection: Connection) -> None:
        config = alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
        connection.execute(
            text(
                "INSERT INTO ac_audit (id, at, action) "
                "VALUES ('historical', CURRENT_TIMESTAMP, :action)"
            ),
            {"action": action},
        )
        with pytest.raises(RuntimeError, match=error), connection.begin_nested():
            command.downgrade(config, f"{int(revision) - 1:04}")
        assert MigrationContext.configure(connection).get_current_revision() == revision
        assert (
            connection.execute(
                text("SELECT action FROM ac_audit_intents WHERE audit_id = 'historical'")
            ).scalar_one()
            == action
        )

    async with isolated_auth_engine.begin() as conn:
        await conn.run_sync(exercise)
