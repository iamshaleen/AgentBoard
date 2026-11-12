"""Private personal export projection and bounded artifact cleanup."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from cryptography.fernet import InvalidToken
from sqlalchemy import String, delete, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.sessions import (
    INTERACTIVE_AUTH_MAX_AGE,
    ConsolePrincipal,
    _fernet,
)
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    CredentialStoreUnavailable,
    QuotaExceeded,
    Unauthorized,
    WorkspaceNotFound,
)
from agents_collective.models import (
    Agent,
    ArtifactVersion,
    ConsoleInteractiveAuth,
    ConsoleSession,
    Member,
    PrivacyExport,
    Review,
    Task,
    Workspace,
)
from agents_collective.services.member_service import canonical_id

_MAX_ROWS = 512
_MAX_BYTES = 128 * 1024
_CLEANUP_LIMIT = 100


def require_enabled(settings: CollectiveSettings) -> None:
    if not settings.personal_export_enabled or settings.env != "dev":
        raise WorkspaceNotFound()


async def require_recent_human(db: AsyncSession, session: ConsoleSession) -> datetime:
    now = utcnow()
    evidence = await db.get(ConsoleInteractiveAuth, session.id)
    if evidence is None or not (
        now - INTERACTIVE_AUTH_MAX_AGE < evidence.verified_at <= min(now, session.created_at)
    ):
        raise Unauthorized("Recent interactive authentication is required.")
    return min(session.expires_at, evidence.verified_at + INTERACTIVE_AUTH_MAX_AGE)


async def _project(db: AsyncSession, user_id: str, cutoff: datetime) -> list[dict[str, Any]]:
    memberships = select(Member.workspace_id).where(
        Member.user_id == user_id, Member.left_at.is_(None), Member.revoked_at.is_(None)
    )
    visible = select(Workspace.id).where(
        Workspace.id.in_(memberships),
        Workspace.deleted_at.is_(None),
        Workspace.state != "deleting",
    )
    active_tasks = select(Task.id).where(Task.workspace_id.in_(visible), Task.deleted_at.is_(None))
    no_state = literal(None, String())
    no_workspace = literal(None, String())
    entries = union_all(
        select(
            literal("workspace"), Workspace.id, Workspace.id, Workspace.state, Workspace.created_at
        ).where(Workspace.id.in_(visible), Workspace.owner_user_id == user_id),
        select(
            literal("membership"), Member.id, Member.workspace_id, Member.role, Member.joined_at
        ).where(
            Member.workspace_id.in_(visible),
            Member.user_id == user_id,
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
        ),
        select(literal("task"), Task.id, Task.workspace_id, Task.state, Task.created_at).where(
            Task.id.in_(active_tasks), Task.owner_user_id == user_id
        ),
        select(
            literal("artifact"),
            ArtifactVersion.id,
            ArtifactVersion.workspace_id,
            no_state,
            ArtifactVersion.created_at,
        ).where(
            ArtifactVersion.task_id.in_(active_tasks),
            ArtifactVersion.author_user_id == user_id,
            ArtifactVersion.tombstoned_at.is_(None),
        ),
        select(
            literal("review"), Review.id, Review.workspace_id, Review.decision, Review.created_at
        ).where(Review.task_id.in_(active_tasks), Review.reviewer_user_id == user_id),
        select(literal("agent"), Agent.id, no_workspace, no_state, Agent.created_at).where(
            Agent.user_id == user_id, Agent.deleted_at.is_(None)
        ),
    ).subquery()
    kind, row_id, workspace, state, at = tuple(entries.c)
    rows = (
        await db.execute(
            select(kind, row_id, workspace, state, at)
            .where(at <= cutoff)
            .order_by(kind, row_id)
            .limit(_MAX_ROWS + 1)
        )
    ).all()
    if len(rows) > _MAX_ROWS:
        raise QuotaExceeded("Personal export exceeds the record limit.")
    return [
        {"kind": k, "id": i, "workspace_id": w, "state": s, "created_at": t.isoformat()}
        for k, i, w, s, t in rows
    ]


async def build_personal_export(
    db: AsyncSession,
    settings: CollectiveSettings,
    principal: ConsolePrincipal,
    session: ConsoleSession,
    expires_at: datetime,
) -> str:
    cutoff = utcnow()
    entries = await _project(db, principal.user_id, cutoff)
    export_id = str(uuid4())
    document = {
        "schema": 1,
        "cutoff": cutoff.isoformat(),
        "profile": {
            "id": principal.user_id,
            "email": principal.email,
            "display_name": principal.display_name,
        },
        "entries": entries,
    }
    bound = json.dumps(
        {"id": export_id, "session": session.id, "document": document},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    if len(bound) > _MAX_BYTES:
        raise QuotaExceeded("Personal export exceeds the byte limit.")
    if expires_at <= utcnow():
        raise Unauthorized("Recent interactive authentication is required.")
    await db.execute(delete(PrivacyExport).where(PrivacyExport.user_id == principal.user_id))
    db.add(
        PrivacyExport(
            id=export_id,
            user_id=principal.user_id,
            session_id=session.id,
            expires_at=expires_at,
            ciphertext=_fernet(settings).encrypt(bound),
        )
    )
    return export_id


async def open_export(
    db: AsyncSession, settings: CollectiveSettings, session: ConsoleSession, export_id: str
) -> bytes:
    row = await db.scalar(
        select(PrivacyExport).where(
            PrivacyExport.id == canonical_id(export_id),
            PrivacyExport.user_id == session.user_id,
            PrivacyExport.session_id == session.id,
            PrivacyExport.expires_at > utcnow(),
        )
    )
    if row is None:
        raise WorkspaceNotFound()
    try:
        bundle = json.loads(_fernet(settings).decrypt(row.ciphertext))
        document = bundle["document"]
        cutoff = datetime.fromisoformat(document["cutoff"])
        if (bundle["id"], bundle["session"], document["profile"]["id"]) != (
            row.id,
            session.id,
            session.user_id,
        ):
            raise ValueError
    except (InvalidToken, ValueError, KeyError, TypeError):
        raise CredentialStoreUnavailable() from None
    current = await _project(db, session.user_id, cutoff)
    allowed = {(r["kind"], r["id"], r["workspace_id"]) for r in current}
    if any((r["kind"], r["id"], r["workspace_id"]) not in allowed for r in document["entries"]):
        raise WorkspaceNotFound()
    if row.expires_at <= utcnow():
        raise WorkspaceNotFound()
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()


async def cleanup_exports(db: AsyncSession, now: datetime) -> int:
    expired = (
        select(PrivacyExport.id)
        .join(ConsoleSession, ConsoleSession.id == PrivacyExport.session_id)
        .where(
            (PrivacyExport.expires_at <= now)
            | (ConsoleSession.expires_at <= now)
            | ConsoleSession.revoked_at.is_not(None)
        )
        .order_by(PrivacyExport.expires_at, PrivacyExport.id)
        .limit(_CLEANUP_LIMIT)
    )
    removed = await db.scalars(
        delete(PrivacyExport).where(PrivacyExport.id.in_(expired)).returning(PrivacyExport.id)
    )
    return len(removed.all())
