"""Local erasure acceptance. This service disables authority and never scrubs content."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from cryptography.fernet import InvalidToken
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import delete, select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.identity_suppression import record_suppressions
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.sessions import (
    ConsolePrincipal,
    _fernet,
    _lock_admission,
    clear_join_selection,
    locate_console_session_user,
)
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, Unauthorized, WorkspaceNotFound
from agents_collective.models import (
    ApiKey,
    ConsoleSession,
    ErasureRequest,
    Identity,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthConsent,
    OAuthPendingAuthorization,
    OAuthTokenFamily,
    PrivacyExport,
    User,
    Workspace,
)
from agents_collective.security.workspace_inputs import MAX_ERASURE_COOKIE_BYTES
from agents_collective.services.member_service import canonical_id
from agents_collective.services.privacy_service import require_recent_human

COOKIE_PATH = "/console/privacy/erasure"
STATUS_SECONDS = 24 * 60 * 60
_CONFIRM_SECONDS = 10 * 60
_SUPPRESSION_HORIZON = timedelta(days=35)
_PENDING = "accepted_pending_erasure"


class _Challenge(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    request_id: str
    user_id: str
    session_id: str
    secret: str
    issued: int


@dataclass(frozen=True, slots=True)
class PreparedConfirmation:
    request_id: str
    cookie: str


@dataclass(slots=True)
class LockedCredentials:
    user_id: str
    sessions: list[ConsoleSession]
    consents: list[OAuthConsent]


def require_enabled(settings: CollectiveSettings) -> None:
    if not settings.erasure_acceptance_enabled or settings.env != "dev":
        raise WorkspaceNotFound()


async def prepare_confirmation(
    db: AsyncSession, settings: CollectiveSettings, session: ConsoleSession
) -> PreparedConfirmation:
    await require_recent_human(db, session)
    challenge = _Challenge(
        request_id=str(uuid4()),
        user_id=session.user_id,
        session_id=session.id,
        secret=secrets.token_urlsafe(32),
        issued=int(utcnow().timestamp()),
    )
    cookie = (
        _fernet(settings)
        .encrypt(b"erasure-confirm-v1\0" + challenge.model_dump_json().encode())
        .decode()
        .rstrip("=")
    )
    return PreparedConfirmation(challenge.request_id, cookie)


def _challenge(settings: CollectiveSettings, cookie: str | None, *, ttl: int) -> _Challenge:
    if not cookie or len(cookie) > MAX_ERASURE_COOKIE_BYTES:
        raise Unauthorized()
    try:
        encoded = cookie + "=" * (-len(cookie) % 4)
        plaintext = _fernet(settings).decrypt(encoded.encode(), ttl=ttl)
        purpose, separator, body = plaintext.partition(b"\0")
        if not separator or purpose != b"erasure-confirm-v1":
            raise Unauthorized()
        return _Challenge.model_validate_json(body)
    except (InvalidToken, ValidationError, ValueError):
        raise Unauthorized() from None


def _status_hash(challenge: _Challenge) -> str:
    return hashlib.sha256(challenge.secret.encode()).hexdigest()


async def lock_acceptance_credentials(
    db: AsyncSession, settings: CollectiveSettings, credential: str | None
) -> LockedCredentials:
    # OAuth mutations also start with admission. Locate the subject without taking session
    # or user locks so all client locks precede both.
    await _lock_admission(db)
    user_id = await locate_console_session_user(db, settings, credential)
    client_ids = union(
        *(
            select(model.client_id).where(model.owner_user_id == user_id)
            for model in (
                OAuthPendingAuthorization,
                OAuthAuthorizationCode,
                OAuthConsent,
                OAuthTokenFamily,
            )
        )
    )
    await db.execute(
        select(OAuthClient.client_id)
        .where(OAuthClient.client_id.in_(client_ids))
        .order_by(OAuthClient.client_id)
        .with_for_update()
    )
    for model in (OAuthPendingAuthorization, OAuthAuthorizationCode):
        await db.execute(
            select(model.id)
            .where(model.owner_user_id == user_id)
            .order_by(model.id)
            .with_for_update()
        )
    consents = list(
        await db.scalars(
            select(OAuthConsent)
            .where(OAuthConsent.owner_user_id == user_id)
            .order_by(OAuthConsent.id)
            .with_for_update()
        )
    )
    sessions = list(
        await db.scalars(
            select(ConsoleSession)
            .where(ConsoleSession.user_id == user_id)
            .order_by(ConsoleSession.id)
            .with_for_update()
        )
    )
    return LockedCredentials(user_id, sessions, consents)


async def _revoke_credentials(
    db: AsyncSession, store: OAuthTokenStore, locked: LockedCredentials, now: datetime
) -> None:
    user_id = locked.user_id
    families = list(
        await db.scalars(
            select(OAuthTokenFamily)
            .where(OAuthTokenFamily.owner_user_id == user_id)
            .order_by(OAuthTokenFamily.id)
            .with_for_update()
        )
    )
    consents = {row.id: row for row in locked.consents}
    for family in families:
        await store.revoke_retired_family(db, family, consents.get(family.consent_id), now)
    for consent in locked.consents:
        if consent.lifecycle in {"active", "issued"}:
            consent.lifecycle = "revoked"
            consent.revoked_at = now
            consent.terminal_at = now
    for session in locked.sessions:
        session.revoked_at = session.revoked_at or now
        clear_join_selection(session)
    await db.execute(
        update(ApiKey)
        .where(ApiKey.user_id == user_id, ApiKey.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.execute(
        update(OAuthAuthorizationCode)
        .where(
            OAuthAuthorizationCode.owner_user_id == user_id,
            OAuthAuthorizationCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    await db.execute(
        delete(OAuthPendingAuthorization).where(OAuthPendingAuthorization.owner_user_id == user_id)
    )
    await db.execute(delete(PrivacyExport).where(PrivacyExport.user_id == user_id))


async def accept_erasure(
    db: AsyncSession,
    settings: CollectiveSettings,
    store: OAuthTokenStore,
    principal: ConsolePrincipal,
    session: ConsoleSession,
    locked: LockedCredentials,
    cookie: str | None,
) -> str:
    await require_recent_human(db, session)
    challenge = _challenge(settings, cookie, ttl=_CONFIRM_SECONDS)
    if (challenge.user_id, challenge.session_id, locked.user_id) != (
        principal.user_id,
        session.id,
        principal.user_id,
    ):
        raise Unauthorized()
    user = await db.get(User, principal.user_id, with_for_update=True, populate_existing=True)
    if user is None or user.disabled_at is not None:
        raise Unauthorized()
    owned = await db.scalar(
        select(Workspace.id)
        .where(Workspace.owner_user_id == user.id, Workspace.deleted_at.is_(None))
        .order_by(Workspace.id)
        .limit(1)
        .with_for_update()
    )
    if owned is not None:
        raise CollectiveError(
            "erasure_owner_precondition",
            409,
            "Transfer or retire every workspace you own before requesting erasure.",
        )
    identities = list(
        await db.scalars(
            select(Identity)
            .where(Identity.user_id == user.id)
            .order_by(Identity.id)
            .with_for_update()
        )
    )
    now = utcnow()
    await record_suppressions(db, settings, identities, now + _SUPPRESSION_HORIZON)
    user.disabled_at = now
    await _revoke_credentials(db, store, locked, now)
    db.add(
        ErasureRequest(
            id=challenge.request_id,
            user_id=user.id,
            accepted_at=now,
            state=_PENDING,
            status_hash=_status_hash(challenge),
            status_expires_at=datetime.fromtimestamp(challenge.issued + STATUS_SECONDS, UTC),
        )
    )
    return challenge.request_id


async def read_status(
    db: AsyncSession, settings: CollectiveSettings, request_id: str, cookie: str | None
) -> str:
    challenge = _challenge(settings, cookie, ttl=STATUS_SECONDS)
    if challenge.request_id != canonical_id(request_id):
        raise WorkspaceNotFound()
    row = await db.get(ErasureRequest, challenge.request_id)
    if (
        row is None
        or row.user_id != challenge.user_id
        or row.status_expires_at <= utcnow()
        or not hmac.compare_digest(row.status_hash, _status_hash(challenge))
    ):
        raise WorkspaceNotFound()
    return row.state
