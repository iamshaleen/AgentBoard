"Portable receipt identity, byte bounds, scope FKs and immutable task " "history."

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from agents_collective.models import Task, TaskAttempt, TaskMutation
from tests_collective.test_agents import agent_world
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_tasks import create, path


@pytest.mark.parametrize(
    "violation", ["duplicate", "actor", "key_bytes", "receipt_bytes", "workspace"]
)
async def test_receipt_constraints(agent_world: Any, violation: str) -> None:
    w = agent_world
    await create(w)
    async with w.h.factory() as db:
        row = await db.scalar(select(TaskMutation))
        values = {c.name: getattr(row, c.name) for c in TaskMutation.__table__.columns}
    values["id"] = str(uuid4())
    if violation != "duplicate":
        values["idempotency_key"] = "different"
    if violation == "actor":
        values["actor_id"] = str(uuid4())
    elif violation == "key_bytes":
        values["idempotency_key"] = "é" * 65
    elif violation == "receipt_bytes":
        values["result"] = "é" * 513
    elif violation == "workspace":
        values["workspace_id"] = str(uuid4())
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(insert(TaskMutation).values(**values))


async def test_attempt_acquisition_and_closure_are_immutable(agent_world: Any) -> None:
    w = agent_world
    t = await create(w)
    c = (await w.post(path(w, t["task_id"], "claim"), idempotency_key="claim")).json()
    for model, identity, values in (
        (Task, t["task_id"], dict(title="Changed")),
        (TaskAttempt, c["attempt_id"], dict(member_id=str(uuid4()))),
    ):
        with pytest.raises(DBAPIError):
            async with w.h.factory.begin() as db:
                await db.execute(update(model).where(model.id == identity).values(**values))
    assert (
        await w.post(
            path(w, t["task_id"], "release"), attempt_id=c["attempt_id"], idempotency_key="release"
        )
    ).status_code == 200
    with pytest.raises(DBAPIError):
        async with w.h.factory.begin() as db:
            await db.execute(
                update(TaskAttempt)
                .where(TaskAttempt.id == c["attempt_id"])
                .values(end_reason="cancelled")
            )


async def test_attempt_close_requires_reason_and_time(agent_world: Any) -> None:
    from agents_collective.db import utcnow

    w = agent_world
    task = await create(w)
    result = (await w.post(path(w, task["task_id"], "claim"), idempotency_key="attempt")).json()
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(
                update(TaskAttempt)
                .where(TaskAttempt.id == result["attempt_id"])
                .values(ended_at=utcnow(), end_reason=None)
            )


@pytest.fixture(params=["migration", "metadata"])
def history_construction(request: pytest.FixtureRequest) -> str:
    return str(request.param)


# Exercise the real fixture flows after selecting the schema constructor, without mocking guards.
@pytest.fixture
async def history_world(
    history_construction: str,
    isolated_auth_engine: Any,
    key_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    import inspect
    from collections.abc import AsyncIterator, Callable
    from typing import cast

    from alembic import command
    from sqlalchemy import text

    from agents_collective.db import Base
    from agents_collective.migrations import alembic_config

    if history_construction == "metadata":
        async with isolated_auth_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("INSERT INTO ac_auth_admission (id) VALUES (1)"))

            def stamp(sync: Any) -> None:
                config = alembic_config()
                config.attributes["connection"] = sync
                command.stamp(config, "0020")

            await conn.run_sync(stamp)
    flow = cast(Callable[..., AsyncIterator[Any]], inspect.unwrap(mounted_flow))
    world = cast(Callable[..., AsyncIterator[Any]], inspect.unwrap(agent_world))
    async for harness in flow(isolated_auth_engine, key_settings, monkeypatch):
        async for value in world(harness):
            yield value


@pytest.mark.parametrize("target", ["attempt", "receipt", "task", "workspace", "member", "agent"])
async def test_retained_history_rejects_delete(history_world: Any, target: str) -> None:
    from sqlalchemy import delete

    from agents_collective.db import utcnow
    from agents_collective.models import Agent, Member, Workspace
    from tests_collective.test_task_mcp import call, grant
    from tests_collective.test_tasks import counts

    w = history_world
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    task = await create(w, idempotency_key="durable-history")
    claim = await w.post(path(w, task["task_id"], "claim"), idempotency_key="history-claim")
    attempt_id = claim.json()["attempt_id"]
    assert (
        await w.post(
            path(w, task["task_id"], "release"),
            attempt_id=attempt_id,
            idempotency_key="history-release",
        )
    ).status_code == 200
    agent_task = await call(
        w, "task_create", title="Agent retained history", idempotency_key="agent-history"
    )
    assert not agent_task.json()["result"].get("isError"), agent_task.text
    childless = str(uuid4())
    async with w.h.factory.begin() as db:
        db.add(
            Task(
                id=childless,
                workspace_id=w.wid,
                owner_user_id=w.actor.user_id,
                creator_member_id=w.mid,
                title="No child history",
                description="",
                brief_version=1,
                state="open",
                version=1,
                lease_seconds=60,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    statements = {
        "attempt": delete(TaskAttempt).where(TaskAttempt.id == attempt_id),
        "receipt": delete(TaskMutation).where(
            TaskMutation.task_id == task["task_id"], TaskMutation.operation == "create"
        ),
        "task": delete(Task).where(Task.id == childless),
        "workspace": delete(Workspace).where(Workspace.id == w.wid),
        "member": delete(Member).where(Member.id == w.mid),
        "agent": delete(Agent).where(Agent.id == w.aid),
    }
    before = await counts(w)
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(statements[target])
    assert await counts(w) == before
    async with w.h.factory() as db:
        attempt = await db.get(TaskAttempt, attempt_id)
        assert (
            attempt is not None
            and attempt.end_reason == "released"
            and attempt.ended_at is not None
        )
        acquired = attempt.started_at
    assert await create(w, idempotency_key="durable-history") == task
    assert await counts(w) == before
    with pytest.raises(IntegrityError):
        async with w.h.factory.begin() as db:
            await db.execute(
                update(TaskAttempt)
                .where(TaskAttempt.id == attempt_id)
                .values(started_at=acquired.replace(year=acquired.year + 1))
            )
    revoked = await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke",
        expected_member_id=w.mid,
        permissions=["task:read", "task:write"],
    )
    assert revoked.status_code == 200 and revoked.json()["changed"] is True


@pytest.mark.parametrize("retained", ["task", "attempt", "receipt", "consent"])
async def test_populated_history_downgrade_preserves_data_and_guards(
    history_world: Any, retained: str
) -> None:
    from typing import cast

    from sqlalchemy import Table, delete

    from agents_collective.db import utcnow
    from agents_collective.migrations import current_revision
    from agents_collective.models import AgentTaskGrant
    from tests_collective.test_task_mcp import grant
    from tests_collective.test_task_migrations import migrate

    w = history_world
    task_id, attempt_id = str(uuid4()), str(uuid4())
    if retained == "consent":
        assert (await grant(w, ["task:read"])).status_code == 200
    elif retained == "receipt":
        task_id = (await create(w, idempotency_key="downgrade-history"))["task_id"]
    else:
        async with w.h.factory.begin() as db:
            db.add(
                Task(
                    id=task_id,
                    workspace_id=w.wid,
                    owner_user_id=w.actor.user_id,
                    creator_member_id=w.mid,
                    title="Retained downgrade fixture",
                    description="",
                    brief_version=1,
                    state="open",
                    version=1,
                    lease_seconds=60,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
            await db.flush()
            if retained == "attempt":
                db.add(
                    TaskAttempt(
                        id=attempt_id,
                        task_id=task_id,
                        workspace_id=w.wid,
                        member_id=w.mid,
                        brief_version=1,
                        lease_seconds=60,
                        started_at=utcnow(),
                    )
                )
    tables = [
        cast(Table, model.__table__) for model in (Task, TaskAttempt, TaskMutation, AgentTaskGrant)
    ]

    async def snapshot() -> list[Any]:
        async with w.h.factory() as db:
            return [
                list(
                    (
                        await db.execute(select(table).order_by(*table.primary_key.columns))
                    ).mappings()
                )
                for table in tables
            ]

    before = await snapshot()
    with pytest.raises(RuntimeError, match="Cannot discard"):
        await migrate(w.h.app.state.engine, "0012", down=True)
    assert await current_revision(w.h.app.state.engine) == "0020"
    assert await snapshot() == before
    if retained == "consent":
        removed = await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke",
            expected_member_id=w.mid,
            permissions=["task:read"],
        )
        assert removed.status_code == 200 and removed.json()["changed"]
    else:
        statements = {
            "task": delete(Task).where(Task.id == task_id),
            "attempt": delete(TaskAttempt).where(TaskAttempt.id == attempt_id),
            "receipt": delete(TaskMutation).where(TaskMutation.task_id == task_id),
        }
        with pytest.raises(IntegrityError):
            async with w.h.factory.begin() as db:
                await db.execute(statements[retained])
        assert await snapshot() == before


@pytest.mark.parametrize("check", ["history", "binary-result", "binary-feedback", "replacement"])
async def test_result_storage_guards(history_world: Any, check: str) -> None:  # noqa: PLR0915
    from hashlib import sha256

    from sqlalchemy import delete

    from agents_collective.db import utcnow
    from agents_collective.models import ArtifactVersion, Member, Review, User

    w = history_world
    if check != "history" and w.h.app.state.engine.dialect.name != "sqlite":
        pytest.skip("SQLite storage-class and conflict-policy checks")
    task_id = (await create(w, idempotency_key="result-task"))["task_id"]
    other_task = (await create(w, idempotency_key="other-result-task"))["task_id"]
    attempt = (await w.post(path(w, task_id, "claim"), idempotency_key="result-claim")).json()
    other_attempt = (
        await w.post(path(w, other_task, "claim"), idempotency_key="other-result-claim")
    ).json()
    author_id, reviewer_id, reviewer_member = str(uuid4()), str(uuid4()), str(uuid4())
    async with w.h.factory.begin() as db:
        author_id = await db.scalar(select(Member.user_id).where(Member.id == w.mid))
        db.add(User(id=reviewer_id, display_name="Synthetic reviewer"))
        await db.flush()
        db.add(Member(id=reviewer_member, workspace_id=w.wid, user_id=reviewer_id, role="admin"))

    now = utcnow()
    result = "é" * 32767 + r"\x"
    digest = sha256(result.encode()).hexdigest()
    artifact = dict(
        id=str(uuid4()),
        workspace_id=w.wid,
        task_id=task_id,
        version_no=1,
        attempt_id=attempt["attempt_id"],
        author_user_id=author_id,
        author_member_id=w.mid,
        brief_version=1,
        result=result,
        sha256=digest,
        created_at=now,
    )
    review = dict(
        id=str(uuid4()),
        workspace_id=w.wid,
        task_id=task_id,
        artifact_version_id=artifact["id"],
        reviewer_user_id=reviewer_id,
        reviewer_member_id=reviewer_member,
        decision="approve",
        feedback="é" * 1024,
        created_at=now,
    )

    async def invalid(statement: Any, match: str | None = None) -> None:
        with pytest.raises(IntegrityError, match=match):
            async with w.h.factory.begin() as db:
                await db.execute(statement)

    await invalid(insert(ArtifactVersion).values(artifact))
    async with w.h.factory.begin() as db:
        await db.execute(
            update(TaskAttempt)
            .where(TaskAttempt.id.in_([attempt["attempt_id"], other_attempt["attempt_id"]]))
            .values(ended_at=now, end_reason="submitted")
        )
    await invalid(insert(ArtifactVersion).values(artifact | {"version_no": 2}))
    await invalid(insert(ArtifactVersion).values(artifact | {"result": result + "é"}))
    await invalid(insert(ArtifactVersion).values(artifact | {"task_id": other_task}))
    await invalid(insert(ArtifactVersion).values(artifact | {"brief_version": 2}))
    await invalid(insert(ArtifactVersion).values(artifact | {"author_user_id": reviewer_id}))
    await invalid(insert(ArtifactVersion).values(artifact | {"result": None, "tombstoned_at": now}))
    if check == "binary-result":
        await invalid(insert(ArtifactVersion).values(artifact | {"result": b"\xff"}))
    other_artifact_id = str(uuid4())
    async with w.h.factory.begin() as db:
        for values in (
            artifact,
            artifact
            | {
                "id": other_artifact_id,
                "task_id": other_task,
                "attempt_id": other_attempt["attempt_id"],
            },
        ):
            await db.execute(insert(ArtifactVersion).values(values))
            await db.execute(
                update(Task)
                .where(Task.id == values["task_id"])
                .values(
                    state="submitted",
                    latest_version_no=1,
                    attempt_id=None,
                    claimant_member_id=None,
                    claimant_agent_id=None,
                    expires_at=None,
                )
            )
    await invalid(insert(ArtifactVersion).values(artifact | {"id": str(uuid4()), "version_no": 2}))
    await invalid(insert(Review).values(review | {"feedback": review["feedback"] + "é"}))
    if check == "binary-feedback":
        await invalid(insert(Review).values(review | {"feedback": b"\xff"}))
    await invalid(insert(Review).values(review | {"task_id": other_task}))
    await invalid(
        insert(Review).values(review | {"reviewer_user_id": author_id, "reviewer_member_id": w.mid})
    )
    accepted = dict(
        state="accepted",
        accepted_version_id=artifact["id"],
        accepted_brief_version=1,
    )
    await invalid(update(Task).where(Task.id == other_task).values(**accepted))
    await invalid(
        update(Task).where(Task.id == task_id).values(accepted | {"accepted_brief_version": 2})
    )
    async with w.h.factory.begin() as db:
        await db.execute(insert(Review).values(review))
        await db.execute(update(Task).where(Task.id == task_id).values(**accepted))
    await invalid(insert(Review).values(review | {"id": str(uuid4())}))

    async def reject_replacements() -> None:
        new_attempt_id = str(uuid4())
        async with w.h.factory.begin() as db:
            await db.execute(
                insert(TaskAttempt).values(
                    id=new_attempt_id,
                    task_id=other_task,
                    workspace_id=w.wid,
                    member_id=w.mid,
                    brief_version=1,
                    lease_seconds=60,
                    started_at=now,
                    ended_at=now,
                    end_reason="submitted",
                )
            )
        for model, values in (
            (Review, review | {"decision": "reject", "id": str(uuid4())}),
            (
                Review,
                review
                | {
                    "decision": "reject",
                    "task_id": other_task,
                    "artifact_version_id": other_artifact_id,
                },
            ),
            (ArtifactVersion, artifact | {"id": str(uuid4())}),
            (ArtifactVersion, artifact | {"id": str(uuid4()), "version_no": 2}),
            (
                ArtifactVersion,
                artifact
                | {
                    "id": other_artifact_id,
                    "task_id": other_task,
                    "attempt_id": new_attempt_id,
                    "version_no": 2,
                },
            ),
        ):
            await invalid(
                insert(model).prefix_with("OR REPLACE").values(values),
                match="Invalid task association",
            )

    if check == "replacement":
        await reject_replacements()
    for model, values, field, metadata_edit in (
        (ArtifactVersion, artifact, "result", {"sha256": "0" * 64}),
        (Review, review, "feedback", {"decision": "reject"}),
    ):
        row = update(model).where(model.id == values["id"])
        await invalid(row.values({field: "rewritten"}))
        await invalid(row.values({field: None}))
        await invalid(row.values({field: None, "tombstoned_at": now} | metadata_edit))
        await invalid(delete(model).where(model.id == values["id"]))
        async with w.h.factory.begin() as db:
            await db.execute(row.values({field: None, "tombstoned_at": now}))
        await invalid(row.values({field: values[field], "tombstoned_at": None}))
        await invalid(row.values(tombstoned_at=now))

    if check == "replacement":
        await reject_replacements()
    async with w.h.factory() as db:
        task = await db.get(Task, task_id)
        stored = await db.get(ArtifactVersion, artifact["id"])
        decision = await db.get(Review, review["id"])
        assert (task.accepted_version_id, task.latest_version_no, task.accepted_brief_version) == (
            stored.id,
            stored.version_no,
            stored.brief_version,
        )
        assert (stored.result, stored.tombstoned_at, stored.sha256) == (None, now, digest)
        assert (decision.feedback, decision.tombstoned_at, decision.decision) == (
            None,
            now,
            "approve",
        )


async def test_result_receipt_key_scopes(history_world: Any) -> None:
    w = history_world
    first = await create(w, idempotency_key="first-task")
    second = await create(w, idempotency_key="second-task")
    async with w.h.factory.begin() as db:
        receipt = await db.scalar(
            select(TaskMutation).where(TaskMutation.task_id == first["task_id"])
        )
        values = {c.name: getattr(receipt, c.name) for c in TaskMutation.__table__.columns}
        values.update(operation="submit", idempotency_key="submit")
        for task in (first, second):
            await db.execute(
                insert(TaskMutation).values(
                    values | {"id": str(uuid4()), "task_id": task["task_id"]}
                )
            )
    for operation, task in (("submit", second), ("create", second)):
        with pytest.raises(IntegrityError):
            async with w.h.factory.begin() as db:
                await db.execute(
                    insert(TaskMutation).values(
                        values
                        | {
                            "id": str(uuid4()),
                            "task_id": task["task_id"],
                            "operation": operation,
                            "idempotency_key": "submit" if operation == "submit" else "first-task",
                        }
                    )
                )


async def test_task_owner_matches_creator_scope_and_is_immutable(history_world: Any) -> None:
    from agents_collective.db import utcnow
    from agents_collective.models import Member, User, Workspace

    w = history_world
    other, other_workspace, other_member = (str(uuid4()) for _ in range(3))
    async with w.h.factory.begin() as db:
        db.add(User(id=other, display_name="Other owner"))
        await db.flush()
        db.add(Workspace(id=other_workspace, name="Other scope", owner_user_id=other))
        await db.flush()
        db.add(Member(id=other_member, user_id=other, workspace_id=other_workspace, role="owner"))
    values = dict(
        workspace_id=w.wid,
        creator_member_id=w.mid,
        title="Owner guard",
        description="",
        state="open",
        version=1,
        brief_version=1,
        lease_seconds=60,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    for supplied in (
        dict(values, owner_user_id=other),
        dict(values, owner_user_id=other, creator_member_id=other_member),
    ):
        with pytest.raises(IntegrityError):
            async with w.h.factory.begin() as db:
                db.add(Task(id=str(uuid4()), **supplied))
    task_id = str(uuid4())
    async with w.h.factory.begin() as db:
        db.add(Task(id=task_id, owner_user_id=w.actor.user_id, **values))
    for change in (
        dict(owner_user_id=other),
        dict(creator_member_id=other_member),
        dict(workspace_id=other_workspace),
    ):
        with pytest.raises(IntegrityError):
            async with w.h.factory.begin() as db:
                await db.execute(update(Task).where(Task.id == task_id).values(**change))


async def test_sqlite_task_replacement_cannot_change_owner_or_remove_tombstone(
    history_world: Any,
) -> None:
    from sqlalchemy import insert, select, text

    from agents_collective.db import utcnow
    from agents_collective.models import Member, User

    w = history_world
    engine = w.h.app.state.engine
    if engine.dialect.name != "sqlite":
        pytest.skip("SQLite REPLACE guard")
    owner, member, live_id, retired_id = (str(uuid4()) for _ in range(4))
    now = utcnow()
    values = {
        "workspace_id": w.wid,
        "creator_member_id": w.mid,
        "owner_user_id": w.actor.user_id,
        "title": "Retained task",
        "description": "",
        "state": "open",
        "version": 1,
        "brief_version": 1,
        "lease_seconds": 60,
        "created_at": now,
        "updated_at": now,
    }
    async with w.h.factory.begin() as db:
        db.add(User(id=owner, display_name="Another owner"))
        await db.flush()
        db.add(Member(id=member, workspace_id=w.wid, user_id=owner, role="member"))
        await db.flush()
        await db.execute(insert(Task).values(id=live_id, **values))
        await db.execute(insert(Task).values(id=retired_id, **values))
        await db.execute(update(Task).where(Task.id == retired_id).values(deleted_at=now))

    # Use a distinct physical connection. With recursive triggers disabled,
    # SQLite does not run the DELETE trigger for INSERT OR REPLACE.
    async with engine.connect() as original, engine.connect() as replacement:
        assert original.sync_connection.connection is not replacement.sync_connection.connection
        await replacement.exec_driver_sql("PRAGMA recursive_triggers = OFF")
        assert await replacement.scalar(text("PRAGMA recursive_triggers")) == 0
        await replacement.rollback()
        for attempted in (
            values | {"id": live_id, "owner_user_id": owner, "creator_member_id": member},
            values | {"id": retired_id, "deleted_at": None},
        ):
            with pytest.raises(IntegrityError, match="Invalid task association"):
                async with replacement.begin():
                    await replacement.execute(
                        insert(Task).prefix_with("OR REPLACE").values(attempted)
                    )
        for tid, change in (
            (live_id, {"owner_user_id": owner, "creator_member_id": member}),
            (retired_id, {"deleted_at": None}),
        ):
            with pytest.raises(IntegrityError, match="Immutable task history"):
                async with replacement.begin():
                    await replacement.execute(update(Task).where(Task.id == tid).values(**change))
        projection = select(Task.owner_user_id, Task.creator_member_id, Task.deleted_at)
        for tid, expected in ((live_id, None), (retired_id, now)):
            assert (await replacement.execute(projection.where(Task.id == tid))).one() == (
                w.actor.user_id,
                w.mid,
                expected,
            )
