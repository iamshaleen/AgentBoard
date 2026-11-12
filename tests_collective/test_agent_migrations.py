"""Additive 0011 preserves populated 0010 stores and matches both SQL dialects."""

from __future__ import annotations

from typing import Any, cast

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.db import Base, utcnow
from agents_collective.migrations import (
    alembic_config,
    current_revision,
    head_revision,
    upgrade_to_head_async,
)
from agents_collective.models import Agent, AgentWorkspace, Audit, AuditIntent, User


async def test_populated_0010_additive_upgrade(isolated_auth_engine: AsyncEngine) -> None:
    engine = isolated_auth_engine
    audit_at = utcnow()
    async with engine.begin() as conn:

        def old(c: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = c
            command.upgrade(cfg, "0010")

        await conn.run_sync(old)
        await conn.execute(
            insert(User).values(id="preserved", display_name="Synthetic", created_at=utcnow())
        )
        await conn.execute(
            insert(Audit).values(
                id="preserved-audit", at=audit_at, action="auth.login", actor_user="preserved"
            )
        )
        before = (await conn.execute(select(User.__table__))).mappings().all()
    await upgrade_to_head_async(engine)
    assert await current_revision(engine) == head_revision()
    async with engine.connect() as conn:
        assert (await conn.execute(select(User.__table__))).mappings().all() == before
        assert (
            await conn.execute(select(Audit.id, Audit.at, Audit.action, Audit.actor_user))
        ).one() == ("preserved-audit", audit_at, "auth.login", "preserved")
        assert (
            await conn.execute(
                select(
                    AuditIntent.sequence,
                    AuditIntent.audit_id,
                    AuditIntent.action,
                    AuditIntent.origin,
                    AuditIntent.outcome,
                )
            )
        ).one() == (1, "preserved-audit", "auth.login", None, None)
        assert (await conn.execute(select(Agent.id))).all() == []
        assert (await conn.execute(select(AgentWorkspace.agent_id))).all() == []

        def drift(c: Connection) -> list[Any]:
            return cast(list[Any], compare_metadata(MigrationContext.configure(c), Base.metadata))

        assert await conn.run_sync(drift) == []
