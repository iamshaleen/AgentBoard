"""Additive0010 preserves the actual old schema, not a future ORM-shaped fixture."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, cast

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, inspect, select

from agents_collective.db import Base, utcnow
from agents_collective.migrations import (
    alembic_config,
    current_revision,
    head_revision,
    upgrade_to_head_async,
)


async def test_0009_upgrade_preserves_old_values_objects_and_nullable_defaults(  # noqa: PLR0915 (preservation proof)
    isolated_auth_engine: Any,
) -> None:
    engine = isolated_auth_engine

    async def revision(target: str, *, down: bool = False) -> None:
        async with engine.begin() as conn:

            def run(connection: Any) -> None:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                (command.downgrade if down else command.upgrade)(cfg, target)

            await conn.run_sync(run)

    await revision("0009")
    metadata = MetaData()
    async with engine.begin() as conn:
        await conn.run_sync(metadata.reflect)
        now = utcnow()
        await conn.execute(
            metadata.tables["ac_users"]
            .insert()
            .values(id="old-owner", display_name="Preserved 雪", created_at=now)
        )
        await conn.execute(
            metadata.tables["ac_workspaces"]
            .insert()
            .values(
                id="old-workspace",
                name="Existing",
                brief="Keep",
                owner_user_id="old-owner",
                created_at=now,
            )
        )
        await conn.execute(
            metadata.tables["ac_members"]
            .insert()
            .values(
                id="old-member",
                user_id="old-owner",
                workspace_id="old-workspace",
                role="owner",
                joined_at=now,
            )
        )
        await conn.execute(
            metadata.tables["ac_console_sessions"]
            .insert()
            .values(
                id="old-session",
                user_id="old-owner",
                token_prefix="abcdefgh",  # noqa: S106 (synthetic preservation row)
                token_hash="t" * 64,
                csrf_hash="c" * 64,
                created_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
        await conn.execute(
            metadata.tables["ac_login_pending"]
            .insert()
            .values(
                id="old-login",
                browser_token_hash="b" * 64,
                verifier_enc="encrypted",
                return_path="/login",
                created_at=now,
                expires_at=now + timedelta(minutes=5),
            )
        )

    async def snapshot() -> dict[str, Any]:
        async with engine.connect() as conn:
            return {
                name: [
                    tuple(row)
                    for row in (
                        await conn.execute(select(table).order_by(*table.primary_key.columns))
                    ).all()
                ]
                for name, table in metadata.tables.items()
                if name != "alembic_version"
            }

    async def objects() -> dict[str, Any]:
        async with engine.connect() as conn:

            def read(connection: Any) -> dict[str, Any]:
                inspector = inspect(connection)

                def normalize(value: Any) -> Any:
                    from sqlalchemy.sql.elements import TextClause

                    if isinstance(value, TextClause):
                        return str(value)
                    if isinstance(value, dict):
                        return {key: normalize(item) for key, item in value.items()}
                    if isinstance(value, list):
                        return [normalize(item) for item in value]
                    return value

                return {
                    name: {
                        kind: normalize(getattr(inspector, kind)(name))
                        for kind in (
                            "get_foreign_keys",
                            "get_indexes",
                            "get_unique_constraints",
                            "get_check_constraints",
                        )
                    }
                    for name in metadata.tables
                    if name != "alembic_version"
                }

            return cast(dict[str, Any], await conn.run_sync(read))

    before, old_objects = await snapshot(), await objects()
    await upgrade_to_head_async(engine)
    assert await current_revision(engine) == head_revision()
    assert await snapshot() == before
    after_objects = await objects()
    for table, kinds in old_objects.items():
        for kind, entries in kinds.items():
            assert all(entry in after_objects[table][kind] for entry in entries), (
                table,
                kind,
                entries,
                after_objects[table][kind],
            )
    async with engine.connect() as conn:
        assert (
            await conn.run_sync(
                lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata)
            )
            == []
        )
        reflected = MetaData()
        await conn.run_sync(reflected.reflect)
        old_session = (await conn.execute(select(reflected.tables["ac_console_sessions"]))).one()
        assert (
            old_session.pending_join_token_hash is None
            and old_session.pending_join_expires_at is None
        )
        assert (
            await conn.execute(select(reflected.tables["ac_login_pending"]))
        ).one().join_pending_id is None

        def checks(connection: Any) -> None:
            inspector = inspect(connection)
            assert "ck_ac_console_sessions_join_context_pair" in {
                c["name"] for c in inspector.get_check_constraints("ac_console_sessions")
            }
            assert "ck_ac_login_pending_join_context_exclusive" in {
                c["name"] for c in inspector.get_check_constraints("ac_login_pending")
            }
            assert any(
                fk["name"] == "fk_ac_login_pending_join_pending"
                and fk["options"]["ondelete"] == "SET NULL"
                for fk in inspector.get_foreign_keys("ac_login_pending")
            )

        await conn.run_sync(checks)
    with pytest.raises(NotImplementedError, match="forward-only"):
        await revision("0009", down=True)
    assert await current_revision(engine) == head_revision() and await snapshot() == before


async def test_new_schema_enforces_context_pair_exclusivity_and_digest_uniqueness(
    key_store: Any,
) -> None:
    import uuid

    from sqlalchemy.exc import IntegrityError

    from agents_collective.models import ConsoleSession, JoinPending, LoginPending

    factory, _settings, owner, _ = key_store
    now = utcnow()
    with pytest.raises(IntegrityError):
        async with factory.begin() as db:
            db.add(
                ConsoleSession(
                    id=str(uuid.uuid4()),
                    user_id=owner,
                    token_prefix="12345678",  # noqa: S106 (synthetic constraint row)
                    token_hash="z" * 64,
                    csrf_hash="c" * 64,
                    created_at=now,
                    expires_at=now + timedelta(days=1),
                    pending_join_token_hash="a" * 64,
                )
            )
            await db.flush()
    async with factory.begin() as db:
        db.add(
            JoinPending(
                id="join-row",
                browser_token_hash="a" * 64,
                invite_token_hash="b" * 64,
                expires_at=now + timedelta(minutes=5),
            )
        )
    with pytest.raises(IntegrityError):
        async with factory.begin() as db:
            db.add(
                JoinPending(
                    id="duplicate",
                    browser_token_hash="a" * 64,
                    invite_token_hash="c" * 64,
                    expires_at=now + timedelta(minutes=5),
                )
            )
            await db.flush()
    with pytest.raises(IntegrityError):
        async with factory.begin() as db:
            db.add(
                LoginPending(
                    id="exclusive",
                    browser_token_hash="d" * 64,
                    verifier_enc="synthetic",
                    return_path="/join",
                    created_at=now,
                    expires_at=now + timedelta(minutes=5),
                    join_pending_id="join-row",
                    oauth_pending_id="nonexistent",
                    oauth_browser_nonce_hash="e" * 64,
                )
            )
            await db.flush()


def test_0010_postgres_ddl_is_additive_and_orders_nullable_columns_before_checks() -> None:
    import io

    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    output = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": output, "target_metadata": Base.metadata},
    )
    revision = ScriptDirectory.from_config(alembic_config()).get_revision("0010")
    assert revision is not None
    with Operations.context(context):
        revision.module.upgrade()
    sql = " ".join(output.getvalue().split())
    assert sql.index("ADD COLUMN pending_join_token_hash") < sql.index(
        "ck_ac_console_sessions_join_context_pair"
    )
    assert (
        "fk_ac_login_pending_join_pending REFERENCES ac_join_pending(id) ON DELETE SET NULL" in sql
    )
    assert "DROP TABLE" not in sql and "DROP COLUMN" not in sql
    assert "UNIQUE (token_hash)" in sql
