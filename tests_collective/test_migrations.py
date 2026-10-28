"""Alembic upgrade, drift against the models, and the revision guard (plan P1.7, P1-T06)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.db import Base
from agents_collective.errors import SchemaNotAtHead
from agents_collective.migrations import (
    _upgrade_on_connection,
    alembic_config,
    check_revision,
    current_revision,
    head_revision,
    upgrade_to_head_async,
)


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
