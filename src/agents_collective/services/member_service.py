"""Workspace-serialized membership lifecycle; callers supply fresh admitted humans."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.api_keys import require_admitted_owner
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    ForbiddenRole,
    QuotaExceeded,
    SecretDetected,
    ValidationFailed,
    WorkspaceNotFound,
)
from agents_collective.models import Audit, Member, User, Workspace
from agents_collective.security.secret_scan import require_clean
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.events import EventDraft, commit_with_events
from agents_collective.services.untrusted import peer_text
from agents_collective.services.workspace_service import _iso

_MAX_RAW_NOTE = 32768
_MAX_NOTE = 500


def canonical_id(value: str) -> str:
    try:
        if str(uuid.UUID(value)) == value:
            return value
    except (ValueError, AttributeError, TypeError):
        pass
    raise WorkspaceNotFound()


def clean_note(raw: str) -> str:
    if not isinstance(raw, str) or len(raw) > _MAX_RAW_NOTE:
        raise ValidationFailed()
    normalized = peer_text(raw)
    if len(normalized) > _MAX_NOTE:
        raise ValidationFailed()
    require_clean(raw, normalized)
    return normalized


def label(raw: str | None) -> tuple[str, bool]:
    normalized = peer_text(raw or "", name=True)[:64] or "Workspace member"
    try:
        result = require_clean(raw or "", normalized)
    except SecretDetected:
        return "Workspace member", False
    return normalized, bool(result.warn_ids)


def audit(
    db: AsyncSession,
    actor: HumanActor,
    action: str,
    target: str | None,
    detail: dict[str, object] | None = None,
    *,
    actor_agent: str | None = None,
) -> None:
    from agents_collective.services.audit_service import _id, current

    audit_attempt = current(db)
    if audit_attempt is not None:
        audit_attempt.add(
            db,
            action,
            _id(target),
            workspace=(detail or {}).get("workspace_id"),
            task=(detail or {}).get("task_id"),
        )
        return
    db.add(
        Audit(
            id=str(uuid.uuid4()),
            at=utcnow(),
            actor_user=actor.user_id,
            actor_agent=actor_agent,
            action=action,
            target=target,
            detail=detail,
        )
    )


async def _finish(
    db: AsyncSession,
    actor: HumanActor,
    workspace_id: str,
    member: Member,
    kind: str,
    actor_member: str,
) -> dict[str, Any]:
    refs: dict[str, object] = {"workspace_id": workspace_id, "member_id": member.id}
    audit(db, actor, kind, member.id, refs)
    result = {"workspace_id": workspace_id, "member_id": member.id, "changed": True}
    await commit_with_events(
        db, [EventDraft(workspace_id, kind, actor_member, None, refs, "all", utcnow())]
    )
    return result


async def list_active(db: AsyncSession, actor: HumanActor, workspace_id: str) -> dict[str, Any]:
    _, own = await require_member(db, actor, canonical_id(workspace_id))
    rows = (
        await db.execute(
            select(Member, User.display_name)
            .join(User, User.id == Member.user_id)
            .where(
                Member.workspace_id == workspace_id,
                Member.left_at.is_(None),
                Member.revoked_at.is_(None),
            )
            .order_by(Member.joined_at, Member.id)
            .limit(50)
        )
    ).all()
    items = []
    for member, name in rows:
        display, flagged = label(name)
        normalized = peer_text(member.participation_note)
        result = require_clean("", "")
        # Historical text is untrusted; blocked notes are never silently emitted.
        try:
            result = require_clean(member.participation_note, normalized)
        except SecretDetected:
            normalized, flagged = "", True
        items.append(
            {
                "id": member.id,
                "role": member.role,
                "label": display,
                "participation_note": normalized,
                "joined_at": _iso(member.joined_at),
                "secret_scan": "suspected" if flagged or result.warn_ids else "clean",
                "untrusted_fields": ["/label", "/participation_note"],
            }
        )
    return {
        "items": items,
        "self_member_id": own.id,
        "untrusted_fields": [
            f"/items/{index}/{field}"
            for index in range(len(items))
            for field in ("label", "participation_note")
        ],
    }


async def _members(db: AsyncSession, workspace_id: str, ids: list[str]) -> dict[str, Member]:
    rows = await db.scalars(
        select(Member)
        .where(Member.workspace_id == workspace_id, Member.id.in_(ids))
        .order_by(Member.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {row.id: row for row in rows}


def _active(member: Member | None) -> bool:
    return member is not None and member.left_at is None and member.revoked_at is None


async def set_note(
    db: AsyncSession, actor: HumanActor, workspace_id: str, note: str
) -> dict[str, Any]:
    normalized = clean_note(note)
    _, own = await require_member(
        db, actor, canonical_id(workspace_id), for_write=True, lock_workspace=True
    )
    own = (await _members(db, workspace_id, [own.id]))[own.id]
    if own.participation_note == normalized:
        return {"workspace_id": workspace_id, "member_id": own.id, "changed": False}
    own.participation_note = normalized
    return await _finish(db, actor, workspace_id, own, "member.note_changed", own.id)


async def set_role(
    db: AsyncSession, actor: HumanActor, workspace_id: str, member_id: str, role: str
) -> dict[str, Any]:
    if role not in {"admin", "member", "viewer"}:
        raise ValidationFailed()
    _, own = await require_member(
        db, actor, canonical_id(workspace_id), min_role="admin", for_write=True, lock_workspace=True
    )
    rows = await _members(db, workspace_id, [own.id, canonical_id(member_id)])
    target = rows.get(member_id)
    if target is None or not _active(target):
        raise WorkspaceNotFound()
    if (
        target.id == own.id
        or target.role == "owner"
        or (own.role == "admin" and (target.role not in {"member", "viewer"} or role == "admin"))
    ):
        raise ForbiddenRole()
    if target.role == role:
        return {"workspace_id": workspace_id, "member_id": target.id, "changed": False}
    if role == "viewer":
        from agents_collective.services.task_grant_service import invalidate

        await invalidate(db, member_id=target.id, write_only=True)
    target.role = role
    return await _finish(db, actor, workspace_id, target, "member.role_changed", own.id)


async def revoke(
    db: AsyncSession, actor: HumanActor, workspace_id: str, member_id: str
) -> dict[str, Any]:
    _, own = await require_member(
        db, actor, canonical_id(workspace_id), min_role="admin", for_write=True, lock_workspace=True
    )
    rows = await _members(db, workspace_id, [own.id, canonical_id(member_id)])
    target = rows.get(member_id)
    if target is None or target.left_at is not None:
        raise WorkspaceNotFound()
    if (
        target.id == own.id
        or target.role == "owner"
        or (own.role == "admin" and target.role not in {"member", "viewer"})
    ):
        raise ForbiddenRole()
    if target.revoked_at is not None:
        return {"workspace_id": workspace_id, "member_id": target.id, "changed": False}
    from agents_collective.services.task_grant_service import invalidate

    await invalidate(db, member_id=target.id)
    target.revoked_at, target.revoked_by = utcnow(), own.id
    return await _finish(db, actor, workspace_id, target, "member.revoked", own.id)


async def leave(
    db: AsyncSession, actor: HumanActor, workspace_id: str, expected_member_id: str
) -> dict[str, Any]:
    canonical_id(workspace_id)
    canonical_id(expected_member_id)
    workspace = await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    rows = await _members(db, workspace_id, [expected_member_id])
    own = rows.get(expected_member_id)
    if own is None or own.user_id != actor.user_id or own.revoked_at is not None:
        raise WorkspaceNotFound()
    if own.left_at is not None:
        return {"member_id": own.id, "changed": False}
    if workspace is None or workspace.state != "active":
        raise WorkspaceNotFound()
    if own.role == "owner":
        raise ForbiddenRole()
    from agents_collective.services.task_grant_service import invalidate

    await invalidate(db, member_id=own.id)
    own.left_at = utcnow()
    return await _finish(db, actor, workspace_id, own, "member.left", own.id)


async def _lock_transfer_users(
    db: AsyncSession, actor: HumanActor, workspace_id: str, member_id: str
) -> tuple[str, ...]:
    """Entry requires no User/W locks. Locator carries no eligibility or authority."""
    target_id = await db.scalar(
        select(Member.user_id).where(Member.id == member_id, Member.workspace_id == workspace_id)
    )
    ids = tuple(sorted({actor.user_id, *([target_id] if target_id else [])}))
    for user_id in ids:
        await db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    return ids


async def transfer_owner(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    member_id: str,
    confirmed: bool,
    *,
    locked_users: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Direct callers enter before any User lock; runner passes its ordered preflight IDs."""
    if confirmed is not True:
        raise ValidationFailed()
    canonical_id(workspace_id)
    canonical_id(member_id)
    if locked_users is None:
        locked_users = await _lock_transfer_users(db, actor, workspace_id, member_id)
    await require_admitted_owner(db, settings, actor.user_id)
    workspace, own = await require_member(
        db, actor, workspace_id, min_role="owner", for_write=True, lock_workspace=True
    )
    if workspace.owner_user_id != actor.user_id:
        raise ForbiddenRole()
    rows = await _members(db, workspace_id, [own.id, member_id])
    target = rows.get(member_id)
    if (
        not _active(target)
        or target is None
        or target.id == own.id
        or target.user_id not in locked_users
    ):
        raise WorkspaceNotFound()
    # No new User lock after W, including the implicit owner_user_id FK KEY SHARE.
    try:
        await require_admitted_owner(db, settings, target.user_id)
    except ForbiddenRole:
        raise WorkspaceNotFound() from None
    count = (
        await db.scalar(
            select(func.count())
            .select_from(Workspace)
            .where(Workspace.owner_user_id == target.user_id)
        )
        or 0
    )
    if count >= settings.max_owned_workspaces:
        raise QuotaExceeded()
    own.role = "admin"
    await db.flush([own])
    target.role, workspace.owner_user_id = "owner", target.user_id
    return await _finish(db, actor, workspace_id, target, "workspace.owner_transferred", own.id)
