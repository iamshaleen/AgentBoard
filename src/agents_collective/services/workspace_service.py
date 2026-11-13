"""Workspace create, membership-scoped detail and bounded keyset listing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.api.schemas import WorkspaceCreate
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import InvalidCursor, QuotaExceeded, ValidationFailed
from agents_collective.models import Member, User, Workspace
from agents_collective.security.secret_scan import require_clean
from agents_collective.services.authz import (
    AgentActor,
    HumanActor,
    require_agent_workspace,
    require_member,
)
from agents_collective.services.events import EventDraft, commit_with_events
from agents_collective.services.untrusted import response_with_markers

_CURSOR_DOMAIN = b"collective:workspace-list:v1\0"
_MAX_CURSOR_LENGTH = 512
_MAX_RAW_NAME_CHARS = 1024
_MAX_RAW_BODY_BYTES = 32768
_MAX_PAGE_SIZE = 50


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    raw = value.encode("ascii")
    decoded = base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4))
    if _b64(decoded) != value:
        raise ValueError
    return decoded


def _cursor(last_id: str, limit: int, actor: HumanActor, settings: CollectiveSettings) -> str:
    payload = json.dumps(
        {"v": 1, "last_id": last_id, "limit": limit}, separators=(",", ":")
    ).encode()
    mac = hmac.new(
        settings.token_pepper.get_secret_value().encode(),
        _CURSOR_DOMAIN + actor.user_id.encode("ascii") + b"\0workspace_list\0" + payload,
        hashlib.sha256,
    ).digest()
    return _b64(payload) + "." + _b64(mac)


def _decode_cursor(
    value: str | None, limit: int, actor: HumanActor, settings: CollectiveSettings
) -> str | None:
    if value is None:
        return None
    try:
        if not value.isascii() or len(value) > _MAX_CURSOR_LENGTH:
            raise ValueError
        payload_part, mac_part = value.split(".")
        payload = _unb64(payload_part)
        mac = _unb64(mac_part)
        decoded = json.loads(payload)
        if (
            not isinstance(decoded, dict)
            or list(decoded) != ["v", "last_id", "limit"]
            or type(decoded["v"]) is not int
            or decoded["v"] != 1
            or type(decoded["limit"]) is not int
            or decoded["limit"] != limit
            or not isinstance(decoded["last_id"], str)
            or str(uuid.UUID(decoded["last_id"])) != decoded["last_id"]
            or json.dumps(decoded, separators=(",", ":")).encode() != payload
        ):
            raise ValueError
        expected = hmac.new(
            settings.token_pepper.get_secret_value().encode(),
            _CURSOR_DOMAIN + actor.user_id.encode("ascii") + b"\0workspace_list\0" + payload,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(mac, expected):
            raise ValueError
        return decoded["last_id"]
    except (ValueError, UnicodeError, KeyError, TypeError, json.JSONDecodeError):
        raise InvalidCursor() from None


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


async def create(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    name: str,
    brief: str = "",
) -> dict[str, Any]:
    if (
        not isinstance(name, str)
        or not isinstance(brief, str)
        or len(name) > _MAX_RAW_NAME_CHARS
        or len(brief) > _MAX_RAW_BODY_BYTES
    ):
        raise ValidationFailed()
    try:
        normalized = WorkspaceCreate.model_validate({"name": name, "brief": brief})
    except ValidationError:
        raise ValidationFailed() from None
    scan = require_clean(name + "\n" + brief, normalized.name + "\n" + normalized.brief)
    user = await db.scalar(
        select(User)
        .where(User.id == actor.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or user.disabled_at is not None:
        from agents_collective.errors import Unauthorized

        raise Unauthorized()
    count = (
        await db.scalar(
            select(func.count())
            .select_from(Workspace)
            .where(Workspace.owner_user_id == actor.user_id)
        )
        or 0
    )
    if count >= settings.max_owned_workspaces:
        raise QuotaExceeded()
    now = utcnow()
    workspace_id, member_id = str(uuid.uuid4()), str(uuid.uuid4())
    workspace = Workspace(
        id=workspace_id,
        name=normalized.name,
        brief=normalized.brief,
        brief_version=1,
        owner_user_id=actor.user_id,
        state="active",
        allow_self_review=False,
        secret_scan="suspected" if scan.warn_ids else "clean",
        created_at=now,
    )
    member = Member(
        id=member_id,
        workspace_id=workspace_id,
        user_id=actor.user_id,
        role="owner",
        participation_note="",
        joined_at=now,
    )
    db.add_all([workspace, member])
    await db.flush([workspace])
    from agents_collective.services.member_service import audit

    audit(
        db,
        actor,
        "workspace.created",
        workspace_id,
        {"workspace_id": workspace_id, "member_id": member_id},
    )
    result = response_with_markers(
        {
            "id": workspace_id,
            "name": normalized.name,
            "brief": normalized.brief,
            "brief_version": 1,
            "state": "active",
            "role": "owner",
            "secret_scan": "suspected" if scan.warn_ids else "clean",
            "created_at": _iso(now),
        }
    )
    await commit_with_events(
        db,
        [
            EventDraft(
                workspace_id,
                "workspace.created",
                member_id,
                None,
                {"workspace_id": workspace_id},
                "all",
                now,
            )
        ],
    )
    return result


async def get(db: AsyncSession, actor: HumanActor, workspace_id: str) -> dict[str, Any]:
    workspace_id = _canonical_workspace_id(workspace_id)
    workspace, member = await require_member(db, actor, workspace_id)
    _require_readable(workspace)
    return _workspace_detail(workspace, member.role)


async def get_agent_workspace(
    db: AsyncSession, actor: AgentActor, workspace_id: str
) -> tuple[dict[str, Any], Member]:
    workspace_id = _canonical_workspace_id(workspace_id)
    workspace, member = await require_agent_workspace(
        db, actor, workspace_id, permission="workspace:read"
    )
    _require_readable(workspace)
    return _workspace_detail(workspace), member


def _canonical_workspace_id(workspace_id: str) -> str:
    try:
        canonical = str(uuid.UUID(workspace_id)) == workspace_id
    except (ValueError, AttributeError):
        canonical = False
    if not canonical:
        from agents_collective.errors import WorkspaceNotFound

        raise WorkspaceNotFound()

    return workspace_id


def _require_readable(workspace: Workspace) -> None:
    if workspace.state not in {"active", "archived"}:
        from agents_collective.errors import WorkspaceNotFound

        raise WorkspaceNotFound()


def _workspace_detail(workspace: Workspace, role: str | None = None) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": workspace.id,
        "name": workspace.name,
        "brief": workspace.brief,
        "brief_version": workspace.brief_version,
        "state": workspace.state,
        "secret_scan": workspace.secret_scan,
        "created_at": _iso(workspace.created_at),
    }
    if role is not None:
        fields["role"] = role
    return response_with_markers(fields)


async def list_for_user(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    *,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    if type(limit) is not int or not 1 <= limit <= _MAX_PAGE_SIZE:
        raise ValidationFailed()
    after = _decode_cursor(cursor, limit, actor, settings)
    query = (
        select(Workspace, Member.role)
        .join(Member, Member.workspace_id == Workspace.id)
        .where(
            Member.user_id == actor.user_id,
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
            Workspace.state.in_(("active", "archived")),
        )
        .order_by(Workspace.id)
        .limit(limit + 1)
    )
    if after is not None:
        query = query.where(Workspace.id > after)
    rows = (await db.execute(query)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "id": workspace.id,
            "name": workspace.name,
            "state": workspace.state,
            "role": role,
            "secret_scan": workspace.secret_scan,
            "created_at": _iso(workspace.created_at),
        }
        for workspace, role in rows
    ]
    return {
        "items": items,
        "next_cursor": _cursor(items[-1]["id"], limit, actor, settings) if more and items else None,
        "untrusted_fields": [f"/items/{index}/name" for index in range(len(items))],
    }
