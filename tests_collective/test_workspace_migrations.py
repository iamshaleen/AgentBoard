from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.db import utcnow
from agents_collective.migrations import current_revision
from agents_collective.models import Member, Workspace


async def test_migration_0009_creates_workspace_tables(file_engine: AsyncEngine) -> None:
    from alembic import command

    from agents_collective.migrations import alembic_config

    async with file_engine.begin() as connection:

        def old_head(conn: Any) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0009")

        await connection.run_sync(old_head)
    assert await current_revision(file_engine) == "0009"
    async with file_engine.connect() as connection:
        tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
    assert {"ac_workspaces", "ac_members", "ac_events"} <= tables


async def test_active_member_and_owner_uniqueness_and_history(key_store: Any) -> None:
    factory, _settings, user_id, other_id = key_store
    async with factory.begin() as db:
        db.add(Workspace(id="workspace-checks", name="Checks", brief="", owner_user_id=user_id))
        await db.flush()
        db.add(
            Member(
                id="member-owner", workspace_id="workspace-checks", user_id=user_id, role="owner"
            )
        )
    with pytest.raises(IntegrityError):
        async with factory.begin() as db:
            db.add(
                Member(
                    id="member-active-duplicate",
                    workspace_id="workspace-checks",
                    user_id=user_id,
                    role="viewer",
                )
            )
            await db.flush()
    with pytest.raises(IntegrityError):
        async with factory.begin() as db:
            db.add(
                Member(
                    id="member-second-owner",
                    workspace_id="workspace-checks",
                    user_id=other_id,
                    role="owner",
                )
            )
            await db.flush()
    async with factory.begin() as db:
        db.add_all(
            [
                Member(
                    id="member-left-history",
                    workspace_id="workspace-checks",
                    user_id=user_id,
                    role="member",
                    left_at=utcnow(),
                ),
                Member(
                    id="member-revoked-history",
                    workspace_id="workspace-checks",
                    user_id=user_id,
                    role="viewer",
                    revoked_at=utcnow(),
                ),
            ]
        )
