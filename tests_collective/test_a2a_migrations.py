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
    A2ADeliveryEvent,
    A2ADeliveryHead,
    A2AListener,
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
    assert await current_revision(engine) == "0022"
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

    # Exercise 0021 separately against an existing exchange, with no synthetic backfill.
    async with engine.begin() as conn:

        def before_journal(c: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = c
            command.downgrade(cfg, "0020")

        await conn.run_sync(before_journal)
        task_id = str(uuid4())
        await conn.execute(
            insert(A2ATask).values(
                id=task_id,
                context_id=str(uuid4()),
                workspace_id=wid,
                sender_agent_id=aid,
                recipient_agent_id=aid,
                sender_member_id=mid,
                recipient_member_id=mid,
                sender_generation=str(uuid4()),
                recipient_generation=str(uuid4()),
                created_at=now,
                updated_at=now,
                expires_at=now + timedelta(days=14),
                state="submitted",
                request_message_id=str(uuid4()),
                request_hash="a" * 64,
                request_payload={"text": "preserved"},
            )
        )
        task_query = select(A2ATask.__table__)
        task_snapshot = (await conn.execute(task_query)).one()

    await upgrade_to_head_async(engine)
    async with engine.connect() as conn:
        assert (await conn.execute(task_query)).one() == task_snapshot
        assert (await conn.execute(select(A2ADeliveryHead.sequence))).all() == []
        assert (await conn.execute(select(A2ADeliveryEvent.sequence))).all() == []
        assert (await conn.execute(select(A2AListener.agent_id))).all() == []
        assert await conn.run_sync(drift) == []


async def test_listener_migration_preserves_journal_and_retained_audit(
    isolated_auth_engine: AsyncEngine,
) -> None:
    import pytest

    from agents_collective.models import Audit

    engine = isolated_auth_engine

    def migrate(conn: Connection, target: str, *, up: bool) -> None:
        cfg = alembic_config()
        cfg.attributes["connection"] = conn
        (command.upgrade if up else command.downgrade)(cfg, target)

    async with engine.begin() as conn:
        await conn.run_sync(migrate, "0021", up=True)
    await upgrade_to_head_async(engine)
    async with engine.begin() as conn:
        assert (await conn.execute(select(A2AListener.agent_id))).all() == []
        await conn.run_sync(migrate, "0021", up=False)
    assert await current_revision(engine) == "0021"
    await upgrade_to_head_async(engine)
    async with engine.begin() as conn:
        await conn.execute(
            insert(Audit).values(
                id=str(uuid4()),
                at=utcnow(),
                action="a2a.listener_acquire",
                origin="a2a",
                outcome="denied",
            )
        )
    with pytest.raises(RuntimeError, match="Cannot discard listener audit vocabulary"):
        async with engine.begin() as conn:
            await conn.run_sync(migrate, "0021", up=False)
    assert await current_revision(engine) == "0022"
