"""Serialized coordination leases and bounded historical mutation receipts."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import uuid4

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.api.schemas import TaskCancel, TaskClaim, TaskCreate, TaskRelease
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    ClaimConflict,
    ForbiddenRole,
    IdempotencyConflict,
    QuotaExceeded,
    StaleAttempt,
    TaskStateInvalid,
    ValidationFailed,
    WorkspaceNotFound,
)
from agents_collective.models import Task, TaskAttempt, TaskMutation
from agents_collective.security.secret_scan import require_clean
from agents_collective.services import member_service, workspace_service
from agents_collective.services.authz import AgentActor, HumanActor, require_task_actor
from agents_collective.services.events import EventDraft, commit_with_events
from agents_collective.services.task_grant_service import Revalidate

_PAGE_CAP = 50
_PAGE_WIRE_BYTES = 28000
_RECEIPT_CAP = 10000
_ACTIVE_CAP = 500
_RECEIPT_BYTES = 1024

Actor = HumanActor | AgentActor
_MODELS: dict[str, type[BaseModel]] = {
    "create": TaskCreate,
    "claim": TaskClaim,
    "release": TaskRelease,
    "cancel": TaskCancel,
}


def _agent(actor: Actor) -> str | None:
    return actor.agent_id if isinstance(actor, AgentActor) else None


def _scope(actor: Actor, workspace_id: str) -> HumanActor:
    # Reuse the existing signed cursor with a disjoint actor/workspace domain.
    return HumanActor(
        "task-list:" + workspace_id + ":" + actor.user_id + ":" + (_agent(actor) or "human")
    )


async def _now(db: AsyncSession) -> datetime:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return cast(datetime, await db.scalar(select(func.clock_timestamp())))
    return utcnow()


def _receipt(task: Task, now: datetime, *, effective: bool = False) -> dict[str, Any]:
    expired = (
        effective
        and task.state == "claimed"
        and task.expires_at is not None
        and task.expires_at <= now
    )
    return dict(
        task_id=task.id,
        workspace_id=task.workspace_id,
        state="open" if expired else task.state,
        version=task.version,
        attempt_id=None if expired else task.attempt_id,
        expires_at=task.expires_at.isoformat()
        if task.expires_at is not None and not expired
        else None,
    )


def _out(task: Task, now: datetime) -> dict[str, Any]:
    result = _receipt(task, now, effective=True)
    live = result["state"] == "claimed"
    return dict(
        **result,
        title=task.title,
        description=task.description,
        brief_version=task.brief_version,
        creator_member_id=task.creator_member_id,
        creator_agent_id=task.creator_agent_id,
        claimant_member_id=task.claimant_member_id if live else None,
        claimant_agent_id=task.claimant_agent_id if live else None,
        created_at=task.created_at.isoformat(),
        untrusted_fields=["/title", "/description"],
    )


async def _task(db: AsyncSession, workspace_id: str, task_id: str) -> Task:
    row = await db.scalar(
        select(Task)
        .where(Task.id == member_service.canonical_id(task_id), Task.workspace_id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise WorkspaceNotFound()
    return row


async def get(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    await revalidate()
    await require_task_actor(db, actor, workspace_id, write=False)
    task = await _task(db, workspace_id, task_id)
    await revalidate()
    return _out(task, await _now(db))


async def list_for_workspace(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    limit: int = 20,
    cursor: str | None = None,
    revalidate: Revalidate,
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    if type(limit) is not int or not 1 <= limit <= _PAGE_CAP:
        raise ValidationFailed()
    await revalidate()
    await require_task_actor(db, actor, workspace_id, write=False)
    await revalidate()
    after = workspace_service._decode_cursor(cursor, limit, _scope(actor, workspace_id), settings)
    query = select(Task).where(Task.workspace_id == workspace_id).order_by(Task.id).limit(limit + 1)
    if after is not None:
        query = query.where(Task.id > after)
    rows = (await db.scalars(query.execution_options(populate_existing=True))).all()
    now = await _now(db)
    items: list[dict[str, Any]] = []
    size = 0
    for row in rows[:limit]:
        item = _out(row, now)
        item_size = len(json.dumps(item, ensure_ascii=True).encode())
        if items and size + item_size > _PAGE_WIRE_BYTES:
            break
        items.append(item)
        size += item_size
    returned = len(items)
    return dict(
        items=items,
        next_cursor=workspace_service._cursor(
            rows[returned - 1].id, limit, _scope(actor, workspace_id), settings
        )
        if len(rows) > returned
        else None,
        untrusted_fields=[
            f"/items/{i}/{field}" for i in range(len(items)) for field in ("title", "description")
        ],
    )


async def _capacity(db: AsyncSession, workspace_id: str, operation: str) -> None:
    receipts = (
        await db.scalar(
            select(func.count())
            .select_from(TaskMutation)
            .where(TaskMutation.workspace_id == workspace_id)
        )
        or 0
    )
    active = (
        await db.scalar(
            select(func.count())
            .select_from(Task)
            .where(Task.workspace_id == workspace_id, Task.state != "cancelled")
        )
        or 0
    )
    if operation == "cancel":
        return
    needed = 2 if operation == "create" else 1
    if receipts + active + needed > _RECEIPT_CAP or (
        operation == "create" and active >= _ACTIVE_CAP
    ):
        raise QuotaExceeded()


async def _mutate(  # noqa: PLR0912, PLR0915
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str | None,
    operation: str,
    payload: dict[str, Any],
    *,
    revalidate: Revalidate,
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    task_id = member_service.canonical_id(task_id) if task_id is not None else None
    try:
        normalized = _MODELS[operation].model_validate(payload).model_dump()
    except ValidationError:
        raise ValidationFailed() from None
    if operation == "create":
        require_clean(
            str(payload.get("title", "")) + "\n" + str(payload.get("description", "")),
            normalized["title"] + "\n" + normalized["description"],
        )
    await revalidate()
    workspace, member = await require_task_actor(db, actor, workspace_id, write=True)
    task = await _task(db, workspace_id, task_id) if task_id is not None else None
    attempt = None
    if task is not None and task.attempt_id is not None:
        attempt = await db.get(
            TaskAttempt, task.attempt_id, populate_existing=True, with_for_update=True
        )
    kind, identity = (
        ("agent", actor.agent_id) if isinstance(actor, AgentActor) else ("human", actor.user_id)
    )
    prior = await db.scalar(
        select(TaskMutation)
        .where(
            TaskMutation.workspace_id == workspace_id,
            TaskMutation.operation == operation,
            TaskMutation.member_id == member.id,
            TaskMutation.actor_kind == kind,
            TaskMutation.actor_id == identity,
            TaskMutation.idempotency_key == normalized["idempotency_key"],
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    await revalidate()
    now = await _now(db)
    if (
        operation == "cancel"
        and task is not None
        and task.creator_member_id != member.id
        and member.role not in {"owner", "admin"}
    ):
        raise ForbiddenRole()
    semantic = {k: v for k, v in normalized.items() if k != "idempotency_key"}
    fingerprint = hashlib.sha256(
        json.dumps(
            dict(task_id=task_id, **semantic),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    if prior is not None:
        if prior.request_hash != fingerprint:
            raise IdempotencyConflict()
        return dict(json.loads(prior.result))
    if task is not None and task.state == "cancelled":
        raise TaskStateInvalid()
    await _capacity(db, workspace_id, operation)
    agent_id = _agent(actor)
    ttl = normalized.get("lease_seconds") or settings.claim_ttl_default_seconds
    if operation == "create":
        task = Task(
            id=str(uuid4()),
            workspace_id=workspace_id,
            creator_member_id=member.id,
            creator_agent_id=agent_id,
            title=normalized["title"],
            description=normalized["description"],
            brief_version=workspace.brief_version,
            state="open",
            version=1,
            lease_seconds=ttl,
            created_at=now,
            updated_at=now,
        )
        db.add(task)
        await db.flush()
    else:
        if task is None:
            raise WorkspaceNotFound()
        old_version, old_attempt, old_expiry = task.version, task.attempt_id, task.expires_at
        live = task.state == "claimed" and task.expires_at is not None and task.expires_at > now
        values: dict[str, Any] = dict(version=old_version + 1, updated_at=now)
        supplied = normalized.get("attempt_id")
        owns = (
            live
            and task.attempt_id == supplied
            and task.claimant_member_id == member.id
            and task.claimant_agent_id == agent_id
        )
        if operation == "claim":
            if supplied is not None:
                if not owns or attempt is None or attempt.brief_version != workspace.brief_version:
                    raise StaleAttempt()
                values.update(expires_at=now + timedelta(seconds=ttl), lease_seconds=ttl)
            else:
                if live:
                    raise ClaimConflict()
                if attempt is not None:
                    attempt.ended_at, attempt.end_reason = now, "expired"
                new_id = str(uuid4())
                db.add(
                    TaskAttempt(
                        id=new_id,
                        task_id=task.id,
                        workspace_id=workspace_id,
                        member_id=member.id,
                        agent_id=agent_id,
                        brief_version=workspace.brief_version,
                        lease_seconds=ttl,
                        started_at=now,
                    )
                )
                values.update(
                    state="claimed",
                    attempt_id=new_id,
                    claimant_member_id=member.id,
                    claimant_agent_id=agent_id,
                    expires_at=now + timedelta(seconds=ttl),
                    lease_seconds=ttl,
                )
        else:
            if operation == "release" and not owns:
                raise StaleAttempt()
            if attempt is not None:
                attempt.ended_at, attempt.end_reason = (
                    now,
                    "released" if operation == "release" else "cancelled",
                )
            values.update(
                state="open" if operation == "release" else "cancelled",
                attempt_id=None,
                claimant_member_id=None,
                claimant_agent_id=None,
                expires_at=None,
            )
        changed = await db.execute(
            update(Task)
            .where(
                Task.id == task.id,
                Task.version == old_version,
                Task.attempt_id == old_attempt,
                Task.expires_at == old_expiry,
            )
            .values(**values)
            .returning(Task.id)
        )
        if changed.scalar_one_or_none() is None:
            raise StaleAttempt()
        await db.refresh(task)
    result = _receipt(task, now)
    encoded = json.dumps(result, separators=(",", ":"), ensure_ascii=True)
    if len(encoded.encode()) > _RECEIPT_BYTES:
        raise ValidationFailed()
    db.add(
        TaskMutation(
            id=str(uuid4()),
            workspace_id=workspace_id,
            task_id=task.id,
            operation=operation,
            member_id=member.id,
            user_id=actor.user_id,
            agent_id=agent_id,
            actor_kind=kind,
            actor_id=identity,
            idempotency_key=normalized["idempotency_key"],
            request_hash=fingerprint,
            result=encoded,
            created_at=now,
        )
    )
    refs: dict[str, object] = dict(workspace_id=workspace_id, task_id=task.id)
    if task.attempt_id is not None:
        refs["attempt_id"] = task.attempt_id
    action = "task." + operation
    member_service.audit(db, HumanActor(actor.user_id), action, task.id, refs, actor_agent=agent_id)
    await commit_with_events(
        db, [EventDraft(workspace_id, action, member.id, agent_id, refs, "all", now)]
    )
    return result


async def create(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, None, "create", payload, revalidate=revalidate
    )


async def claim(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "claim", payload, revalidate=revalidate
    )


async def release(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "release", payload, revalidate=revalidate
    )


async def cancel(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "cancel", payload, revalidate=revalidate
    )
