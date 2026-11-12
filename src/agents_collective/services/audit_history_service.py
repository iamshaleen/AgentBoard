"""Authorized history projections. Security audit rows never enter these views."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from agents_collective.api.schemas import AuditHistoryItem, AuditHistoryPage
from agents_collective.config import CollectiveSettings
from agents_collective.errors import (
    ForbiddenRole,
    InvalidCursor,
    ValidationFailed,
    WorkspaceNotFound,
)
from agents_collective.models import Audit, Member, Task, User, Workspace
from agents_collective.services import member_service, workspace_service
from agents_collective.services.authz import HumanActor, require_member

_MAX_CURSOR = 512
_MAX_PAGE = 50
_LEGACY_TASK_ACTIONS = (
    "task.create",
    "task.claim",
    "task.release",
    "task.cancel",
    "task.submit",
    "task.review",
)
_MEMBER_TARGET_ACTIONS = {
    "member.role_changed",
    "member.note_changed",
    "member.revoked",
    "member.left",
    "workspace.owner_transferred",
}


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


async def _history(  # noqa: PLR0912, PLR0915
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
    legacy = and_(
        Audit.origin.is_(None),
        Audit.outcome.is_(None),
        Audit.workspace_id.is_(None),
        Audit.task_id.is_(None),
        Audit.action.in_(_LEGACY_TASK_ACTIONS),
    )
    legacy_task = aliased(Task)
    resolved_task_id = func.coalesce(Audit.task_id, legacy_task.id)
    stmt = (
        select(Audit, resolved_task_id)
        .outerjoin(
            legacy_task,
            and_(legacy, legacy_task.id == Audit.target, legacy_task.workspace_id == workspace_id),
        )
        .where(
            or_(
                and_(Audit.workspace_id == workspace_id, Audit.outcome == "success"),
                legacy_task.id.is_not(None),
            ),
            ~Audit.action.startswith("history."),
            Audit.action.not_in(("workspace.get", "task.get", "task.list")),
        )
    )
    if task_id is not None and not (view == "deleted" and retired):
        stmt = stmt.where(resolved_task_id == task_id)
    if view == "deleted":
        if not retired:
            deleted_tasks = select(Task.id).where(
                Task.workspace_id == workspace_id, Task.deleted_at.is_not(None)
            )
            stmt = stmt.where(resolved_task_id.in_(deleted_tasks))
        elif task_id is not None:
            # Workspace retirement has one shared marker, with no per-task fan-out.
            stmt = stmt.where(
                or_(resolved_task_id == task_id, Audit.action == "workspace.deleted"),
            )
    elif view == "workspace":
        deleted_tasks = select(Task.id).where(
            Task.workspace_id == workspace_id, Task.deleted_at.is_not(None)
        )
        stmt = stmt.where(or_(resolved_task_id.is_(None), resolved_task_id.not_in(deleted_tasks)))
    if boundary is not None:
        at, row_id = boundary
        stmt = stmt.where(or_(Audit.at < at, and_(Audit.at == at, Audit.id < row_id)))
    rows = (
        await db.execute(stmt.order_by(Audit.at.desc(), Audit.id.desc()).limit(limit + 1))
    ).all()
    targets = {
        row.target
        for row, _ in rows[:limit]
        if row.action in _MEMBER_TARGET_ACTIONS and row.target is not None
    }
    eligible_members = set()
    if targets:
        eligible_members = set(
            await db.scalars(
                select(Member.id)
                .join(User, User.id == Member.user_id)
                .where(
                    Member.workspace_id == workspace_id,
                    Member.id.in_(targets),
                    User.disabled_at.is_(None),
                )
            )
        )
    items = [
        AuditHistoryItem(
            at=row.at,
            action=row.action,
            task_id=resolved_id,
            affected_member_id=(
                row.target
                if row.action in _MEMBER_TARGET_ACTIONS and row.target in eligible_members
                else None
            ),
            actor="Agent" if row.actor_agent else "Member" if row.actor_user else "System",
        )
        for row, resolved_id in rows[:limit]
    ]
    next_cursor = None
    if len(rows) > limit:
        last, _ = rows[limit - 1]
        payload = json.dumps([last.at.isoformat(), last.id], separators=(",", ":")).encode()
        next_cursor = (
            workspace_service._b64(payload)
            + "."
            + workspace_service._b64(_signature(settings, scope, payload))
        )
    show_retained_name = retired and workspace.secret_scan == "clean"  # noqa: S105
    return AuditHistoryPage(
        items=items,
        next_cursor=next_cursor,
        workspace_retired=retired,
        retained_workspace_name=workspace.name if show_retained_name else None,
    )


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
