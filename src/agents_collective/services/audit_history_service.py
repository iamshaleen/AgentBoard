"""Authorized history projections. Security audit rows never enter these views."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.api.schemas import AuditHistoryItem, AuditHistoryPage
from agents_collective.config import CollectiveSettings
from agents_collective.errors import (
    ForbiddenRole,
    InvalidCursor,
    ValidationFailed,
    WorkspaceNotFound,
)
from agents_collective.models import Audit, Task, Workspace
from agents_collective.services import member_service, workspace_service
from agents_collective.services.authz import HumanActor, require_member

_MAX_CURSOR = 512
_MAX_PAGE = 50


def _signature(settings: CollectiveSettings, scope: bytes, payload: bytes) -> bytes:
    return hmac.digest(
        settings.token_pepper.get_secret_value().encode(),
        b"collective-audit-history-v1\0" + scope + b"\0" + payload,
        hashlib.sha256,
    )


def _after(
    settings: CollectiveSettings, scope: bytes, cursor: str | None
) -> tuple[datetime, str] | None:
    if cursor is None:
        return None
    try:
        if not cursor.isascii() or len(cursor) > _MAX_CURSOR:
            raise ValueError
        encoded, signature = cursor.split(".")
        payload = workspace_service._unb64(encoded)
        mac = workspace_service._unb64(signature)
        if not hmac.compare_digest(mac, _signature(settings, scope, payload)):
            raise ValueError
        at, row_id = json.loads(payload)
        parsed = datetime.fromisoformat(at)
        if parsed.tzinfo is None:
            raise ValueError
        return parsed, member_service.canonical_id(row_id)
    except (ValueError, TypeError, UnicodeError, WorkspaceNotFound):
        raise InvalidCursor() from None


async def _history(  # noqa: PLR0912
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    view: Literal["workspace", "task", "deleted"],
    task_id: str | None = None,
    limit: int = 20,
    cursor: str | None = None,
) -> AuditHistoryPage:
    if not isinstance(actor, HumanActor):
        raise ForbiddenRole()
    if not 1 <= limit <= _MAX_PAGE:
        raise ValidationFailed()
    workspace_id = member_service.canonical_id(workspace_id)
    workspace = await db.get(Workspace, workspace_id, populate_existing=True, with_for_update=True)
    if workspace is None:
        raise WorkspaceNotFound()
    retired = workspace.deleted_at is not None
    if retired:
        if view != "deleted" or workspace.owner_user_id != actor.user_id:
            raise WorkspaceNotFound()
        generation = "retained-owner"
    else:
        _, membership = await require_member(db, actor, workspace.id)
        generation = membership.id
    if task_id is not None:
        task_id = member_service.canonical_id(task_id)
        task = await db.scalar(
            select(Task).where(Task.id == task_id, Task.workspace_id == workspace_id)
        )
        if task is None or (task.deleted_at is not None) != (view == "deleted"):
            raise WorkspaceNotFound()
    scope = json.dumps([actor.user_id, generation, workspace_id, task_id, view, limit]).encode()
    boundary = _after(settings, scope, cursor)
    stmt = select(Audit).where(
        Audit.workspace_id == workspace_id,
        Audit.outcome == "success",
        ~Audit.action.startswith("history."),
    )
    if task_id is not None:
        stmt = stmt.where(Audit.task_id == task_id)
    if view == "deleted":
        if not retired:
            deleted_tasks = select(Task.id).where(
                Task.workspace_id == workspace_id, Task.deleted_at.is_not(None)
            )
            stmt = stmt.where(Audit.task_id.in_(deleted_tasks))
        elif task_id is not None:
            # Workspace retirement has one shared marker, with no per-task fan-out.
            stmt = select(Audit).where(
                Audit.workspace_id == workspace_id,
                Audit.outcome == "success",
                or_(Audit.task_id == task_id, Audit.action == "workspace.deleted"),
            )
    elif view == "workspace":
        deleted_tasks = select(Task.id).where(
            Task.workspace_id == workspace_id, Task.deleted_at.is_not(None)
        )
        stmt = stmt.where(or_(Audit.task_id.is_(None), Audit.task_id.not_in(deleted_tasks)))
    if boundary is not None:
        at, row_id = boundary
        stmt = stmt.where(or_(Audit.at < at, and_(Audit.at == at, Audit.id < row_id)))
    rows = list(await db.scalars(stmt.order_by(Audit.at.desc(), Audit.id.desc()).limit(limit + 1)))
    items = [
        AuditHistoryItem(
            at=row.at,
            action=row.action,
            task_id=row.task_id,
            actor="Agent" if row.actor_agent else "Member" if row.actor_user else "System",
        )
        for row in rows[:limit]
    ]
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        payload = json.dumps([last.at.isoformat(), last.id], separators=(",", ":")).encode()
        next_cursor = (
            workspace_service._b64(payload)
            + "."
            + workspace_service._b64(_signature(settings, scope, payload))
        )
    return AuditHistoryPage(items=items, next_cursor=next_cursor)


async def list_workspace_history(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    limit: int,
    cursor: str | None,
) -> AuditHistoryPage:
    return await _history(
        db, actor, settings, workspace_id, view="workspace", limit=limit, cursor=cursor
    )


async def list_task_history(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    limit: int,
    cursor: str | None,
) -> AuditHistoryPage:
    return await _history(
        db, actor, settings, workspace_id, view="task", task_id=task_id, limit=limit, cursor=cursor
    )


async def list_deleted_history(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    task_id: str | None,
    limit: int,
    cursor: str | None,
) -> AuditHistoryPage:
    return await _history(
        db,
        actor,
        settings,
        workspace_id,
        view="deleted",
        task_id=task_id,
        limit=limit,
        cursor=cursor,
    )
