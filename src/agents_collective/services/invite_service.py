"""Once-only invitation credentials and browser-selected explicit human admission."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    CredentialStoreUnavailable,
    InvalidCursor,
    InviteInvalid,
    ValidationFailed,
)
from agents_collective.models import (
    ConsoleSession,
    Invite,
    InviteRedemption,
    Member,
    User,
    Workspace,
)
from agents_collective.security.tokens import generate_token, hash_token, verify_token
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.events import EventDraft, commit_with_events
from agents_collective.services.member_service import audit, canonical_id, clean_note, label
from agents_collective.services.workspace_service import _b64, _iso, _unb64

_MAX_CODE_INPUT = 64
_CODE_LENGTH = 10
_TOKEN_BYTES = 32
_MAX_PAGE_SIZE = 50
_MAX_CURSOR_LENGTH = 512

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_RAW_LINK = re.compile(r"aci_[A-Za-z0-9_-]{8}_[A-Za-z0-9_-]{43}\Z", re.ASCII)


@dataclass(frozen=True, slots=True, repr=False, init=False)
class StagedInviteSelection:
    """Internal server-row context only; HTTP strings/hashes are never this proof type."""

    _session_id: str
    _user_id: str
    _token_hash: str
    _expires_at: datetime

    @classmethod
    def _from_verified_session(cls, row: ConsoleSession) -> StagedInviteSelection:
        if row.pending_join_token_hash is None or row.pending_join_expires_at is None:
            raise InviteInvalid()
        selected = object.__new__(cls)
        for key, value in (
            ("_session_id", row.id),
            ("_user_id", row.user_id),
            ("_token_hash", row.pending_join_token_hash),
            ("_expires_at", row.pending_join_expires_at),
        ):
            object.__setattr__(selected, key, value)
        return selected


def _candidate_link_hash(settings: CollectiveSettings, raw_link: str) -> str:
    if not isinstance(raw_link, str) or not _RAW_LINK.fullmatch(raw_link):
        raise InviteInvalid()
    secret = raw_link[-43:]
    try:
        if len(_unb64(secret)) != _TOKEN_BYTES:
            raise ValueError
    except (ValueError, UnicodeError):
        raise InviteInvalid() from None
    return hash_token(raw_link, pepper=settings.token_pepper.get_secret_value())


def normalize_code(raw_code: str) -> str:
    if not isinstance(raw_code, str) or len(raw_code) > _MAX_CODE_INPUT or not raw_code.isascii():
        raise InviteInvalid()
    value = raw_code.strip().upper()
    if len(value) == _CODE_LENGTH + 1 and value[5] == "-":
        value = value[:5] + value[6:]
    value = value.translate(str.maketrans("OIL", "011"))
    if len(value) != _CODE_LENGTH or any(char not in _ALPHABET for char in value):
        raise InviteInvalid()
    return value


def _code_hmac(settings: CollectiveSettings, normalized: str) -> str:
    return hmac.new(
        settings.token_pepper.get_secret_value().encode(),
        b"collective:invite-code:v1\0" + normalized.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()


async def resolve_raw_link(db: AsyncSession, settings: CollectiveSettings, raw_link: str) -> str:
    candidate = _candidate_link_hash(settings, raw_link)
    row = await db.scalar(select(Invite).where(Invite.token_hash == candidate))
    if row is None or not verify_token(
        raw_link, stored_hash=row.token_hash, pepper=settings.token_pepper.get_secret_value()
    ):
        raise InviteInvalid()
    return row.token_hash


async def resolve_raw_code(db: AsyncSession, settings: CollectiveSettings, raw_code: str) -> str:
    candidate = _code_hmac(settings, normalize_code(raw_code))
    row = await db.scalar(select(Invite).where(Invite.code_hmac == candidate))
    if row is None or not hmac.compare_digest(candidate, row.code_hmac):
        raise InviteInvalid()
    return row.token_hash


async def _resolve_selected(
    db: AsyncSession, actor: HumanActor, selection: StagedInviteSelection, *, lock: bool = False
) -> Invite:
    if (
        not isinstance(selection, StagedInviteSelection)
        or selection._user_id != actor.user_id
        or selection._expires_at <= utcnow()
        or not re.fullmatch(r"[0-9a-f]{64}", selection._token_hash)
    ):
        raise InviteInvalid()
    query = (
        select(Invite)
        .where(Invite.token_hash == selection._token_hash)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    row = await db.scalar(query)
    if row is None or not hmac.compare_digest(selection._token_hash, row.token_hash):
        raise InviteInvalid()
    return row


def _state(row: Invite) -> str:
    if row.revoked_at is not None:
        return "revoked"
    if row.expires_at <= utcnow():
        return "expired"
    return "exhausted" if row.uses >= row.max_uses else "active"


def _metadata(row: Invite) -> dict[str, Any]:
    return {
        "id": row.id,
        "role": row.role,
        "max_uses": row.max_uses,
        "uses": row.uses,
        "expires_at": _iso(row.expires_at),
        "revoked_at": _iso(row.revoked_at) if row.revoked_at else None,
        "created_at": _iso(row.created_at),
        "state": _state(row),
    }


def _collision(exc: IntegrityError) -> bool:
    if isinstance(exc.orig, sqlite3.IntegrityError):
        return exc.orig.args in [
            ("UNIQUE constraint failed: ac_invites.token_prefix",),
            ("UNIQUE constraint failed: ac_invites.code_hmac",),
        ]
    return any(
        getattr(item, "sqlstate", None) == "23505"
        and getattr(item, "constraint_name", None)
        in {"uq_ac_invites_token_prefix", "uq_ac_invites_code_hmac"}
        for item in (exc.orig, getattr(exc.orig, "__cause__", None))
    )


async def create(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    role: str = "member",
    max_uses: int = 1,
    expiry_days: int | None = None,
) -> dict[str, Any]:
    days = settings.invite_default_expiry_days if expiry_days is None else expiry_days
    if (
        role not in {"member", "viewer"}
        or type(max_uses) is not int
        or not 1 <= max_uses <= min(50, settings.invite_max_uses_cap)
        or type(days) is not int
        or not 1 <= days <= min(30, settings.invite_max_expiry_days)
    ):
        raise ValidationFailed()
    _, own = await require_member(
        db, actor, canonical_id(workspace_id), min_role="admin", for_write=True, lock_workspace=True
    )
    for _ in range(3):
        token = generate_token("aci", pepper=settings.token_pepper.get_secret_value())
        code = "".join(secrets.choice(_ALPHABET) for _ in range(10))
        now = utcnow()
        row = Invite(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            created_by_member=own.id,
            role=role,
            token_prefix=token.key_prefix,
            token_hash=token.key_hash,
            code_hmac=_code_hmac(settings, code),
            max_uses=max_uses,
            uses=0,
            expires_at=now + timedelta(days=days),
            created_at=now,
        )
        try:
            async with db.begin_nested():
                db.add(row)
                await db.flush([row])
            break
        except IntegrityError as exc:
            if not _collision(exc):
                raise CredentialStoreUnavailable() from None
    else:
        raise CredentialStoreUnavailable()
    result = {
        **_metadata(row),
        "link": settings.public_base_url + "/join/" + token.full_key,
        "code": code[:5] + "-" + code[5:],
    }
    audit(db, actor, "invite.created", row.id, {"workspace_id": workspace_id})
    await commit_with_events(
        db,
        [
            EventDraft(
                workspace_id,
                "invite.created",
                own.id,
                None,
                {"workspace_id": workspace_id, "invite_id": row.id},
                "admins",
                now,
            )
        ],
    )
    return result


def _cursor_mac(
    settings: CollectiveSettings, actor: HumanActor, workspace_id: str, payload: bytes
) -> bytes:
    return hmac.new(
        settings.token_pepper.get_secret_value().encode(),
        b"collective:invite-list:v1\0"
        + actor.user_id.encode()
        + b"\0"
        + workspace_id.encode()
        + b"\0invite_list\0"
        + payload,
        hashlib.sha256,
    ).digest()


async def list_for_workspace(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    await require_member(db, actor, canonical_id(workspace_id), min_role="admin")
    if type(limit) is not int or not 1 <= limit <= _MAX_PAGE_SIZE:
        raise ValidationFailed()
    after = None
    if cursor is not None:
        try:
            if not cursor.isascii() or len(cursor) > _MAX_CURSOR_LENGTH:
                raise ValueError
            encoded, mac = cursor.split(".")
            payload = _unb64(encoded)
            data = json.loads(payload)
            if (
                not isinstance(data, dict)
                or list(data) != ["v", "last_id", "limit"]
                or type(data["v"]) is not int
                or data["v"] != 1
                or type(data["limit"]) is not int
                or data["limit"] != limit
                or str(uuid.UUID(data["last_id"])) != data["last_id"]
                or json.dumps(data, separators=(",", ":")).encode() != payload
                or not hmac.compare_digest(
                    _unb64(mac), _cursor_mac(settings, actor, workspace_id, payload)
                )
            ):
                raise ValueError
            after = data["last_id"]
        except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
            raise InvalidCursor() from None
    # Select only public columns: list never fetches stored credentials into its result rows.
    columns = [
        Invite.id,
        Invite.role,
        Invite.max_uses,
        Invite.uses,
        Invite.expires_at,
        Invite.revoked_at,
        Invite.created_at,
    ]
    query = (
        select(*columns)
        .where(Invite.workspace_id == workspace_id)
        .order_by(Invite.id)
        .limit(limit + 1)
    )
    if after:
        query = query.where(Invite.id > after)
    rows = (await db.execute(query)).all()
    items = []
    for row in rows[:limit]:
        item = dict(row._mapping)
        item["state"] = (
            "revoked"
            if row.revoked_at
            else "expired"
            if row.expires_at <= utcnow()
            else "exhausted"
            if row.uses >= row.max_uses
            else "active"
        )
        for key in ("expires_at", "revoked_at", "created_at"):
            item[key] = _iso(item[key]) if item[key] else None
        items.append(item)
    next_cursor = None
    if len(rows) > limit:
        payload = json.dumps(
            {"v": 1, "last_id": items[-1]["id"], "limit": limit}, separators=(",", ":")
        ).encode()
        next_cursor = (
            _b64(payload) + "." + _b64(_cursor_mac(settings, actor, workspace_id, payload))
        )
    return {"items": items, "next_cursor": next_cursor, "untrusted_fields": []}


async def revoke(
    db: AsyncSession, actor: HumanActor, workspace_id: str, invite_id: str
) -> dict[str, Any]:
    from agents_collective.errors import WorkspaceNotFound

    _, own = await require_member(
        db, actor, canonical_id(workspace_id), min_role="admin", for_write=True, lock_workspace=True
    )
    row = await db.scalar(
        select(Invite)
        .where(Invite.id == canonical_id(invite_id), Invite.workspace_id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise WorkspaceNotFound()
    result = {"workspace_id": workspace_id, "changed": row.revoked_at is None}
    if row.revoked_at is not None:
        return result
    row.revoked_at = utcnow()
    audit(db, actor, "invite.revoked", row.id, {"workspace_id": workspace_id})
    await commit_with_events(
        db,
        [
            EventDraft(
                workspace_id,
                "invite.revoked",
                own.id,
                None,
                {"workspace_id": workspace_id, "invite_id": row.id},
                "admins",
                utcnow(),
            )
        ],
    )
    return result


def _confirmation(
    settings: CollectiveSettings, selection: StagedInviteSelection, role: str, brief_version: int
) -> str:
    material = json.dumps(
        [
            selection._session_id,
            selection._user_id,
            selection._token_hash,
            role,
            brief_version,
            _iso(selection._expires_at),
        ],
        separators=(",", ":"),
    ).encode()
    return _b64(
        hmac.new(
            settings.token_pepper.get_secret_value().encode(),
            b"collective:invite-confirm:v1\0" + material,
            hashlib.sha256,
        ).digest()
    )


async def preview(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    selection: StagedInviteSelection,
) -> tuple[dict[str, Any], str]:
    row = await _resolve_selected(db, actor, selection)
    workspace = await db.scalar(
        select(Workspace)
        .where(Workspace.id == row.workspace_id)
        .execution_options(populate_existing=True)
    )
    if workspace is None or workspace.state != "active" or _state(row) != "active":
        raise InviteInvalid()
    name = await db.scalar(
        select(User.display_name)
        .join(Member, Member.user_id == User.id)
        .where(Member.id == row.created_by_member)
    )
    display, warning = label(name)
    data = {
        "name": workspace.name,
        "brief": workspace.brief,
        "role": row.role,
        "inviter_label": display,
        "sharing_rules": (
            "Joining shares only this workspace. Private chats, files, tools, credentials, "
            "budgets, approvals and runtime remain separate."
        ),
        "expected_contribution": "Describe how you expect to contribute (optional).",
        "secret_scan": "suspected" if warning or workspace.secret_scan == "suspected" else "clean",  # noqa: S105 (scan label)
        "untrusted_fields": ["/name", "/brief", "/inviter_label"],
    }
    audit(db, actor, "invite.previewed", row.id, {"workspace_id": workspace.id})
    return data, _confirmation(settings, selection, row.role, workspace.brief_version)


async def redeem(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    selection: StagedInviteSelection,
    confirmation: str,
    note: str = "",
) -> dict[str, Any]:
    candidate = await _resolve_selected(db, actor, selection)
    workspace_id = candidate.workspace_id
    workspace = await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = await _resolve_selected(db, actor, selection, lock=True)
    if (
        workspace is None
        or workspace.state != "active"
        or not isinstance(confirmation, str)
        or not hmac.compare_digest(
            confirmation, _confirmation(settings, selection, row.role, workspace.brief_version)
        )
    ):
        raise InviteInvalid()
    history = await db.scalar(
        select(InviteRedemption).where(
            InviteRedemption.invite_id == row.id, InviteRedemption.user_id == actor.user_id
        )
    )
    from agents_collective.services.audit_service import current

    audit_attempt = current(db)
    if audit_attempt is not None:
        audit_attempt.workspace_id = workspace_id
    if history is not None:
        old = await db.scalar(
            select(Member)
            .where(
                Member.id == history.member_id,
                Member.workspace_id == workspace_id,
                Member.user_id == actor.user_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if old is None or old.left_at is not None or old.revoked_at is not None:
            raise InviteInvalid()
        if audit_attempt is not None:
            audit_attempt.unchanged(db, replay=True)
        return {
            "workspace_id": workspace_id,
            "member_id": old.id,
            "already_member": True,
            "changed": False,
        }
    if _state(row) != "active":
        raise InviteInvalid()
    own = await db.scalar(
        select(Member)
        .where(
            Member.workspace_id == workspace_id,
            Member.user_id == actor.user_id,
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if own is not None:
        return {
            "workspace_id": workspace_id,
            "member_id": own.id,
            "already_member": True,
            "changed": False,
        }
    normalized = clean_note(note)
    count = (
        select(func.count())
        .select_from(Member)
        .where(
            Member.workspace_id == workspace_id,
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
        )
        .scalar_subquery()
    )
    now = utcnow()
    guard = await db.scalar(
        update(Invite)
        .where(
            Invite.id == row.id,
            Invite.token_hash == selection._token_hash,
            Invite.uses < Invite.max_uses,
            Invite.revoked_at.is_(None),
            Invite.expires_at > now,
            Workspace.id == workspace_id,
            Workspace.id == Invite.workspace_id,
            Workspace.state == "active",
            count < settings.max_members_per_workspace,
        )
        .values(uses=Invite.uses + 1)
        .returning(Invite.id)
        .execution_options(synchronize_session=False)
    )
    if guard is None or selection._expires_at <= utcnow():
        raise InviteInvalid()
    member_id = str(uuid.uuid4())
    db.add(
        Member(
            id=member_id,
            workspace_id=workspace_id,
            user_id=actor.user_id,
            role=row.role,
            participation_note=normalized,
            joined_at=now,
        )
    )
    await db.flush()
    db.add(
        InviteRedemption(
            id=str(uuid.uuid4()),
            invite_id=row.id,
            user_id=actor.user_id,
            member_id=member_id,
            redeemed_at=now,
        )
    )
    audit(
        db, actor, "invite.accepted", row.id, {"workspace_id": workspace_id, "member_id": member_id}
    )
    await commit_with_events(
        db,
        [
            EventDraft(
                workspace_id,
                "member.joined",
                member_id,
                None,
                {"workspace_id": workspace_id, "member_id": member_id},
                "all",
                now,
            )
        ],
    )
    return {
        "workspace_id": workspace_id,
        "member_id": member_id,
        "already_member": False,
        "changed": True,
    }


async def stage_anonymous_join(
    factory: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    raw_link: str,
    *,
    old_browser_token: str | None = None,
) -> str:
    from agents_collective.auth.sessions import _stage_anonymous_join_in_transaction
    from agents_collective.services.audit_service import AuditAttempt

    async with factory() as db, db.begin():
        handle = await _stage_anonymous_join_in_transaction(
            db, settings, raw_link, old_browser_token=old_browser_token
        )
        AuditAttempt.operation("join_stage", "console", None, None).success(db)
    return handle
