"""Additive 0012 preserves populated 0011 stores and has exact model/schema parity."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, cast
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.db import Base, utcnow
from agents_collective.migrations import alembic_config, current_revision, upgrade_to_head_async
from agents_collective.models import (
    A2ATask,
    Agent,
    AgentWorkspace,
    ApiKey,
    Identity,
    Member,
    MessagingGrant,
    User,
    Workspace,
)


async def test_populated_0011_preserved(isolated_auth_engine: AsyncEngine) -> None:
    engine = isolated_auth_engine
    uid, iid, wid, mid, aid, kid = (str(uuid4()) for _ in range(6))
    now = utcnow()
    workspace_columns = (
        Workspace.id,
        Workspace.name,
        Workspace.brief,
        Workspace.brief_version,
        Workspace.owner_user_id,
        Workspace.state,
        Workspace.allow_self_review,
        Workspace.secret_scan,
        Workspace.created_at,
        Workspace.archived_at,
        Workspace.purge_after,
    )
    agent_columns = (
        Agent.id,
        Agent.user_id,
        Agent.name,
        Agent.oauth_family_id,
        Agent.created_at,
        Agent.disabled_at,
    )
    preserved = {
        User.__tablename__: select(User.__table__),
        Identity.__tablename__: select(Identity.__table__),
        Workspace.__tablename__: select(*workspace_columns),
        Member.__tablename__: select(Member.__table__),
        Agent.__tablename__: select(*agent_columns),
        AgentWorkspace.__tablename__: select(AgentWorkspace.__table__),
        ApiKey.__tablename__: select(ApiKey.__table__),
    }
    async with engine.begin() as conn:

        def old(c: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = c
            command.upgrade(cfg, "0011")

        await conn.run_sync(old)
        await conn.execute(insert(User).values(id=uid, display_name="Preserved", created_at=now))
        await conn.execute(
            insert(Identity).values(
                id=iid,
                user_id=uid,
                issuer="https://example.invalid/auth/v1",
                subject=uid,
                provider="google",
                created_at=now,
            )
        )
        await conn.execute(
            insert(Workspace).values(
                id=wid, owner_user_id=uid, name="Preserved workspace", created_at=now
            )
        )
        await conn.execute(
            insert(Member).values(
                id=mid, workspace_id=wid, user_id=uid, role="owner", joined_at=now
            )
        )
        await conn.execute(
            insert(Agent).values(id=aid, user_id=uid, name="Preserved registration", created_at=now)
        )
        await conn.execute(
            insert(AgentWorkspace).values(
                agent_id=aid,
                workspace_id=wid,
                member_id=mid,
                permission="workspace:read",
                granted_at=now,
            )
        )
        await conn.execute(
            insert(ApiKey).values(
                id=kid,
                user_id=uid,
                name="Preserved key",
                key_prefix="abcdefgh",
                key_hash="a" * 64,
                created_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
        before = {name: (await conn.execute(query)).all() for name, query in preserved.items()}
    await upgrade_to_head_async(engine)
    assert await current_revision(engine) == "0015"
    async with engine.connect() as conn:
        for name, query in preserved.items():
            assert (await conn.execute(query)).all() == before[name]
        assert (await conn.execute(select(Workspace.deleted_at))).scalars().all() == [None]
        assert (await conn.execute(select(Agent.deleted_at))).scalars().all() == [None]
        assert (await conn.execute(select(MessagingGrant.agent_id))).all() == []
        assert (await conn.execute(select(A2ATask.id))).all() == []

        def drift(c: Connection) -> list[Any]:
            return cast(list[Any], compare_metadata(MigrationContext.configure(c), Base.metadata))

        assert await conn.run_sync(drift) == []
