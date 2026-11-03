"""0013 synthetic upgrade/downgrade safety and exact model parity."""

# ruff: noqa: PLR2004
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text

from agents_collective.db import Base
from agents_collective.migrations import alembic_config, current_revision, upgrade_to_head_async


async def migrate(engine: Any, revision: str, *, down: bool = False) -> None:
    async with engine.begin() as conn:

        def run(sync: Any) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = sync
            (command.downgrade if down else command.upgrade)(cfg, revision)

        await conn.run_sync(run)


async def test_0012_preserved_empty_downgrade_and_parity(isolated_auth_engine: Any) -> None:
    engine = isolated_auth_engine
    await migrate(engine, "0012")
    uid = str(uuid4())
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO ac_users (id, display_name, created_at) VALUES (:id, "
                "'Synthetic', :now)"
            ),
            dict(id=uid, now=datetime.now(UTC)),
        )
        before = (await conn.execute(text("SELECT id, display_name FROM ac_users"))).all()
    await upgrade_to_head_async(engine)
    assert await current_revision(engine) == "0013"
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT id, display_name FROM ac_users"))).all() == before
        for table in ("ac_tasks", "ac_task_attempts", "ac_task_mutations", "ac_agent_task_grants"):
            assert (
                await conn.execute(sa.select(sa.func.count()).select_from(sa.table(table)))
            ).scalar() == 0
        drift = await conn.run_sync(
            lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata)
        )
        assert drift == []
    await migrate(engine, "0012", down=True)
    assert await current_revision(engine) == "0012"
    await upgrade_to_head_async(engine)
    assert await current_revision(engine) == "0013"


async def test_populated_task_downgrade_refused(isolated_auth_engine: Any) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.config import CollectiveSettings
    from agents_collective.models import User
    from agents_collective.services import workspace_service
    from agents_collective.services.authz import HumanActor

    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory = async_sessionmaker(engine)
    actor = HumanActor(str(uuid4()))
    async with factory.begin() as db:
        db.add(User(id=actor.user_id, display_name="Synthetic"))
    settings = CollectiveSettings(_env_file=None)
    async with factory() as db:
        wid = (await workspace_service.create(db, actor, settings, "Synthetic"))["id"]
    # Direct persistence is sufficient here: this test checks migration data loss, not authority.
    from sqlalchemy import select

    from agents_collective.db import utcnow
    from agents_collective.models import Member, Task

    async with factory.begin() as db:
        mid = await db.scalar(select(Member.id).where(Member.workspace_id == wid))
        db.add(
            Task(
                id=str(uuid4()),
                workspace_id=wid,
                creator_member_id=mid,
                title="Retain",
                description="",
                brief_version=1,
                state="open",
                version=1,
                lease_seconds=60,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    with pytest.raises(RuntimeError, match="Cannot discard"):
        await migrate(engine, "0012", down=True)
    assert await current_revision(engine) == "0013"


async def test_metadata_empty_drop_recreate_cleans_task_guards(isolated_auth_engine: Any) -> None:
    engine = isolated_auth_engine
    for _ in range(2):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(Base.metadata.drop_all)
            if conn.dialect.name == "postgresql":
                assert not (
                    await conn.execute(
                        text(
                            "SELECT proname FROM pg_proc JOIN pg_namespace n ON n.oid=pronamespace "
                            "WHERE n.nspname=current_schema() AND "
                            "(proname='ac_task_guard' OR proname LIKE 'ac_task%_scope' "
                            "OR proname='ac_agent_task_grants_scope')"
                        )
                    )
                ).all()
