"""Shared-task migration safety and model parity on synthetic stores."""

# ruff: noqa: PLR2004
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text

from agents_collective.db import Base, build_engine_from_url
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
    assert await current_revision(engine) == "0022"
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
    assert await current_revision(engine) == "0022"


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
                owner_user_id=actor.user_id,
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
    assert await current_revision(engine) == "0022"


async def test_metadata_drop_recreate_preserves_guards_and_foreign_key(
    isolated_auth_engine: Any, tmp_path: Path
) -> None:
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
    if engine.dialect.name == "postgresql":
        sqlite = build_engine_from_url(f"sqlite+aiosqlite:///{tmp_path / 'after-postgres.db'}")
        try:
            async with sqlite.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                foreign_keys = await conn.run_sync(
                    lambda sync: sa.inspect(sync).get_foreign_keys("ac_tasks")
                )
                accepted = next(
                    fk for fk in foreign_keys if fk["name"] == "fk_ac_tasks_accepted_artifact"
                )
                assert accepted["referred_table"] == "ac_artifact_versions"
                assert accepted["referred_columns"] == [
                    "id",
                    "task_id",
                    "workspace_id",
                    "brief_version",
                    "version_no",
                ]
        finally:
            await sqlite.dispose()


async def test_0014_round_trip_preserves_coordination(isolated_auth_engine: Any) -> None:
    from sqlalchemy import insert, select
    from sqlalchemy.exc import IntegrityError

    from agents_collective.models import Member, Task, TaskAttempt, TaskMutation, User, Workspace

    engine = isolated_auth_engine
    await migrate(engine, "0013")
    uid, wid, mid, tid, aid, rid = (str(uuid4()) for _ in range(6))
    now = datetime.now(UTC)
    async with engine.begin() as conn:
        await conn.execute(insert(User).values(id=uid, display_name="Synthetic"))
        await conn.execute(insert(Workspace).values(id=wid, owner_user_id=uid, name="Synthetic"))
        await conn.execute(
            insert(Member).values(id=mid, workspace_id=wid, user_id=uid, role="owner")
        )
        await conn.execute(
            sa.text(
                "INSERT INTO ac_tasks "
                "(id, workspace_id, creator_member_id, title, description, brief_version, state, "
                "version, lease_seconds, created_at, updated_at) "
                "VALUES (:tid, :wid, :mid, 'Preserved', '', 1, 'open', 2, 60, :now, :now)"
            ).bindparams(sa.bindparam("now", type_=Task.created_at.type)),
            dict(tid=tid, wid=wid, mid=mid, now=now),
        )
        await conn.execute(
            insert(TaskAttempt).values(
                id=aid,
                task_id=tid,
                workspace_id=wid,
                member_id=mid,
                brief_version=1,
                lease_seconds=60,
                started_at=now,
            )
        )
        await conn.execute(
            sa.update(Task)
            .where(Task.id == tid)
            .values(
                state="claimed",
                attempt_id=aid,
                claimant_member_id=mid,
                expires_at=now,
            )
        )
        await conn.execute(
            insert(TaskMutation).values(
                id=rid,
                task_id=tid,
                workspace_id=wid,
                member_id=mid,
                user_id=uid,
                actor_kind="human",
                actor_id=uid,
                operation="claim",
                idempotency_key="historical",
                request_hash="a" * 64,
                result='{"historical":true}',
                created_at=now,
            )
        )

    async def snapshot() -> list[Any]:
        async with engine.connect() as conn:
            return [
                (await conn.execute(query)).all()
                for query in (
                    select(Task.id, Task.state, Task.version, Task.attempt_id, Task.expires_at),
                    select(TaskAttempt),
                    select(TaskMutation),
                )
            ]

    before = await snapshot()
    for revision in ("0014", "0013", "0014"):
        await migrate(engine, revision, down=revision == "0013")
        assert await current_revision(engine) == revision
        assert await snapshot() == before
        async with engine.connect() as conn:
            if revision == "0014":
                assert await conn.scalar(select(Task.latest_version_no)) == 0
            if conn.dialect.name == "sqlite":
                assert not (await conn.exec_driver_sql("PRAGMA foreign_key_check")).all()
        with pytest.raises(IntegrityError):
            async with engine.begin() as conn:
                await conn.execute(sa.delete(TaskMutation).where(TaskMutation.id == rid))


async def test_0014_refuses_populated_result_downgrade(isolated_auth_engine: Any) -> None:
    from sqlalchemy import insert

    from agents_collective.models import ArtifactVersion, Member, Task, TaskAttempt, User, Workspace

    engine = isolated_auth_engine
    await migrate(engine, "0014")
    uid, wid, mid, tid, aid, vid = (str(uuid4()) for _ in range(6))
    now = datetime.now(UTC)
    async with engine.begin() as conn:
        await conn.execute(insert(User).values(id=uid, display_name="Synthetic"))
        await conn.execute(insert(Workspace).values(id=wid, owner_user_id=uid, name="Synthetic"))
        await conn.execute(
            insert(Member).values(id=mid, workspace_id=wid, user_id=uid, role="owner")
        )
        await conn.execute(
            insert(Task).values(
                id=tid,
                workspace_id=wid,
                creator_member_id=mid,
                title="Retain result",
                description="",
                brief_version=1,
                state="open",
                version=1,
                lease_seconds=60,
                created_at=now,
                updated_at=now,
            )
        )
        await conn.execute(
            insert(TaskAttempt).values(
                id=aid,
                task_id=tid,
                workspace_id=wid,
                member_id=mid,
                brief_version=1,
                lease_seconds=60,
                started_at=now,
                ended_at=now,
                end_reason="submitted",
            )
        )
        await conn.execute(
            insert(ArtifactVersion).values(
                id=vid,
                workspace_id=wid,
                task_id=tid,
                version_no=1,
                attempt_id=aid,
                author_user_id=uid,
                author_member_id=mid,
                brief_version=1,
                result="retained",
                sha256="a" * 64,
                created_at=now,
            )
        )
    with pytest.raises(RuntimeError, match="Cannot discard task result history"):
        await migrate(engine, "0013", down=True)
    assert await current_revision(engine) == "0014"
    async with engine.connect() as conn:
        assert await conn.scalar(sa.select(ArtifactVersion.result)) == "retained"
    async with engine.begin() as conn:
        await conn.execute(
            sa.update(Task)
            .where(Task.id == tid)
            .values(
                state="accepted",
                latest_version_no=1,
                accepted_version_id=vid,
                accepted_brief_version=1,
            )
        )
    await migrate(engine, "0015")
    async with engine.connect() as conn:
        assert (
            await conn.execute(
                sa.select(
                    Task.owner_user_id,
                    Task.state,
                    Task.accepted_version_id,
                )
            )
        ).one() == (uid, "accepted", vid)
        assert await conn.scalar(sa.select(ArtifactVersion.result)) == "retained"
        if conn.dialect.name == "sqlite":
            assert not (await conn.exec_driver_sql("PRAGMA foreign_key_check")).all()
    await migrate(engine, "0014", down=True)
    async with engine.connect() as conn:
        assert await conn.scalar(sa.select(Task.accepted_version_id)) == vid
