"""One-use login state and opaque local session services."""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.models import (
    Audit,
    AuthAdmission,
    ConsoleSession,
    Identity,
    LoginPending,
    OAuthPendingAuthorization,
    User,
)
from agents_collective.security.csrf import issue_csrf
from agents_collective.security.tokens import (
    extract_prefix,
    generate_token,
    hash_token,
    verify_token,
)

_CLEANUP_INTERVAL_SECONDS = 60
_MAX_BROWSER_TOKEN_LENGTH = 256
_cleanup_clock = {"last": 0.0}


@dataclass(frozen=True, slots=True)
class PendingLogin:
    browser_token: str
    verifier: str


@dataclass(frozen=True, slots=True)
class ConsolePrincipal:
    user_id: str
    email: str | None
    display_name: str | None
    csrf_token: str
    credential: str
    csrf_hash: str


def _pepper(settings: CollectiveSettings) -> str:
    return settings.token_pepper.get_secret_value()


def _fernet(settings: CollectiveSettings) -> MultiFernet:
    return MultiFernet([Fernet(key.encode()) for key in settings.secret_enc_key])


async def _lock_admission(db: AsyncSession) -> None:
    row = await db.scalar(select(AuthAdmission).where(AuthAdmission.id == 1).with_for_update())
    if row is None:
        raise RuntimeError("auth admission singleton is missing; apply database migrations")


async def cleanup_auth_state(db: AsyncSession, *, now: datetime | None = None) -> tuple[int, int]:
    """Delete at most 100 old pending and 100 old session rows, preserving all live state."""
    current = now or utcnow()
    pending_ids = (
        select(LoginPending.id)
        .where((LoginPending.expires_at <= current) | LoginPending.consumed_at.is_not(None))
        .order_by(LoginPending.expires_at, LoginPending.consumed_at)
        .limit(100)
    )
    session_ids = (
        select(ConsoleSession.id)
        .where((ConsoleSession.expires_at <= current) | ConsoleSession.revoked_at.is_not(None))
        .order_by(ConsoleSession.expires_at, ConsoleSession.revoked_at)
        .limit(100)
    )
    pending_result = await db.execute(delete(LoginPending).where(LoginPending.id.in_(pending_ids)))
    session_result = await db.execute(
        delete(ConsoleSession).where(ConsoleSession.id.in_(session_ids))
    )
    pending_cursor = cast(CursorResult[Any], pending_result)
    session_cursor = cast(CursorResult[Any], session_result)
    return (
        pending_cursor.rowcount or 0,
        session_cursor.rowcount or 0,
    )


async def _maybe_cleanup(db: AsyncSession) -> None:
    now = time.monotonic()
    if now - _cleanup_clock["last"] >= _CLEANUP_INTERVAL_SECONDS:
        await cleanup_auth_state(db)
        _cleanup_clock["last"] = now


async def create_pending(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    *,
    old_browser_token: str | None = None,
    oauth_pending_id: str | None = None,
    oauth_browser_nonce: str | None = None,
    oauth_browser_expires_at: datetime | None = None,
) -> PendingLogin:
    from secrets import token_urlsafe

    browser_token = token_urlsafe(32)
    verifier = token_urlsafe(48)
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        now = utcnow()
        await cleanup_auth_state(db, now=now)
        if oauth_pending_id is not None:
            if oauth_browser_expires_at is None or oauth_browser_expires_at <= utcnow():
                raise Unauthorized("Login flow is invalid.")
            await validate_consent_continuation(db, settings, oauth_pending_id, oauth_browser_nonce)
            if oauth_browser_expires_at <= utcnow():
                raise Unauthorized("Login flow is invalid.")
        elif oauth_browser_nonce is not None:
            raise Unauthorized("Login flow is invalid.")
        if old_browser_token:
            old_hash = hash_token(old_browser_token, pepper=_pepper(settings))
            await db.execute(
                update(LoginPending)
                .where(LoginPending.browser_token_hash == old_hash)
                .values(consumed_at=now)
            )
            await cleanup_auth_state(db, now=now)
        count = await db.scalar(select(func.count()).select_from(LoginPending)) or 0
        if count >= settings.login_pending_max:
            raise CollectiveError(
                "rate_limited",
                429,
                "Login is temporarily at capacity.",
                headers={"Retry-After": "60"},
            )
        db.add(
            LoginPending(
                id=str(uuid.uuid4()),
                browser_token_hash=hash_token(browser_token, pepper=_pepper(settings)),
                verifier_enc=_fernet(settings).encrypt(verifier.encode()).decode(),
                return_path="/oauth/consent" if oauth_pending_id else "/login",
                oauth_pending_id=oauth_pending_id,
                oauth_browser_nonce_hash=(
                    hash_token(oauth_browser_nonce, pepper=_pepper(settings))
                    if oauth_browser_nonce
                    else None
                ),
                created_at=now,
                expires_at=now + timedelta(seconds=settings.login_pending_ttl_seconds),
            )
        )
    return PendingLogin(browser_token, verifier)


async def consume_pending(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    browser_token: str | None,
    *,
    oauth_browser_nonce: str | None = None,
    oauth_browser_expires_at: datetime | None = None,
    consent_enabled: bool = False,
) -> tuple[str, str]:
    if not browser_token or len(browser_token) > _MAX_BROWSER_TOKEN_LENGTH:
        raise Unauthorized("Login flow is missing or expired.")
    token_hash = hash_token(browser_token, pepper=_pepper(settings))
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        now = utcnow()
        await cleanup_auth_state(db, now=now)
        row = await db.scalar(
            select(LoginPending)
            .where(LoginPending.browser_token_hash == token_hash)
            .with_for_update()
        )
        now = utcnow()
        if row is None or row.consumed_at is not None or row.expires_at <= now:
            raise Unauthorized("Login flow is missing or expired.")
        return_path = row.return_path
        if row.oauth_pending_id is not None:
            if (
                not consent_enabled
                or return_path != "/oauth/consent"
                or not oauth_browser_nonce
                or oauth_browser_expires_at is None
                or oauth_browser_expires_at <= utcnow()
            ):
                raise Unauthorized("Login flow is invalid.")
            if not verify_token(
                oauth_browser_nonce,
                stored_hash=row.oauth_browser_nonce_hash or "",
                pepper=_pepper(settings),
            ):
                raise Unauthorized("Login flow is invalid.")
            await validate_consent_continuation(
                db, settings, row.oauth_pending_id, oauth_browser_nonce
            )
            if oauth_browser_expires_at <= utcnow():
                raise Unauthorized("Login flow is invalid.")
            return_path = "/oauth/consent?flow=" + row.oauth_pending_id
        elif return_path != "/login" or row.oauth_browser_nonce_hash is not None:
            raise Unauthorized("Login flow is invalid.")
        row.consumed_at = now
        encrypted = row.verifier_enc
    try:
        verifier = _fernet(settings).decrypt(encrypted.encode()).decode()
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise Unauthorized("Login flow is invalid.") from exc
    return verifier, return_path


@dataclass(frozen=True, slots=True)
class UserSnapshot:
    id: str
    email: str | None
    display_name: str | None


async def resolve_user(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    identity: dict[str, str | None],
) -> UserSnapshot:
    issuer, subject = identity.get("issuer"), identity.get("id")
    if not issuer or not subject:
        raise Unauthorized("Identity verification failed.")
    principal = f"{issuer}/{subject}"
    if settings.allowed_principals and principal not in settings.allowed_principals:
        raise CollectiveError("forbidden_role", 403, "This account is not allowed.")
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        existing = await db.scalar(
            select(Identity).where(Identity.issuer == issuer, Identity.subject == subject)
        )
        user: User | None
        if existing is None:
            user = User(
                id=subject,
                email=identity["email"],
                display_name=identity["display_name"],
                created_at=now,
            )
            db.add(user)
            db.add(
                Identity(
                    id=str(uuid.uuid4()),
                    user_id=subject,
                    issuer=issuer,
                    subject=subject,
                    provider="google",
                    created_at=now,
                )
            )
            await db.flush()
        else:
            user = await db.get(User, existing.user_id)
            if user is None:
                raise Unauthorized("Account is unavailable.")
            user.email = identity["email"]
            user.display_name = identity["display_name"]
        if user.disabled_at is not None:
            raise Unauthorized("Account is unavailable.")
        db.add(
            Audit(
                id=str(uuid.uuid4()),
                at=now,
                actor_user=user.id,
                action="auth.login",
                target=user.id,
                detail={"provider": "google"},
            )
        )
        await db.flush()
        # Detach-safe small return value, never an ORM object after closing its session.
        return UserSnapshot(user.id, user.email, user.display_name)


async def issue_session(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    user_id: str,
    *,
    replaced_credential: str | None = None,
) -> ConsolePrincipal:
    generated = generate_token("acs", pepper=_pepper(settings))
    csrf = issue_csrf(generated.full_key, settings)
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        await cleanup_auth_state(db, now=now)
        user = await db.get(User, user_id)
        if user is None or user.disabled_at is not None:
            raise Unauthorized("Account is unavailable.")
        if replaced_credential:
            old_prefix = extract_prefix(replaced_credential, scheme="acs")
            if old_prefix:
                old_rows = (
                    await db.scalars(
                        select(ConsoleSession)
                        .where(
                            ConsoleSession.token_prefix == old_prefix,
                            ConsoleSession.revoked_at.is_(None),
                        )
                        .with_for_update()
                    )
                ).all()
                for old in old_rows:
                    if verify_token(
                        replaced_credential, stored_hash=old.token_hash, pepper=_pepper(settings)
                    ):
                        old.revoked_at = now
        active = list(
            (
                await db.scalars(
                    select(ConsoleSession)
                    .where(
                        ConsoleSession.user_id == user_id,
                        ConsoleSession.revoked_at.is_(None),
                        ConsoleSession.expires_at > now,
                    )
                    .order_by(ConsoleSession.created_at)
                    .with_for_update()
                )
            ).all()
        )
        while len(active) >= settings.console_sessions_per_user_max:
            active.pop(0).revoked_at = now
        db.add(
            ConsoleSession(
                id=str(uuid.uuid4()),
                user_id=user_id,
                token_prefix=generated.key_prefix,
                token_hash=generated.key_hash,
                csrf_hash=hashlib.sha256(csrf.encode()).hexdigest(),
                created_at=now,
                expires_at=now + timedelta(seconds=settings.console_session_ttl_seconds),
            )
        )
        db.add(
            Audit(
                id=str(uuid.uuid4()),
                at=now,
                actor_user=user_id,
                action="auth.session_issued",
                target=user_id,
                detail={"provider": "google"},
            )
        )
        await db.flush()
        email, name = user.email, user.display_name
    return ConsolePrincipal(
        user_id, email, name, csrf, generated.full_key, hashlib.sha256(csrf.encode()).hexdigest()
    )


async def require_console_user(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    credential: str | None,
) -> ConsolePrincipal:
    async with sessionmaker() as db, db.begin():
        if time.monotonic() - _cleanup_clock["last"] >= _CLEANUP_INTERVAL_SECONDS:
            await _lock_admission(db)
            await _maybe_cleanup(db)
        principal, _ = await verify_console_session_in_transaction(db, settings, credential)
        return principal


async def verify_console_session_in_transaction(
    db: AsyncSession,
    settings: CollectiveSettings,
    credential: str | None,
) -> tuple[ConsolePrincipal, ConsoleSession]:
    """Verify real cookie credentials in the caller's transaction; no nested sessions."""
    if not credential or len(credential) > _MAX_BROWSER_TOKEN_LENGTH:
        raise Unauthorized()
    prefix = extract_prefix(credential, scheme="acs")
    if not prefix:
        raise Unauthorized()
    rows = (
        await db.scalars(
            select(ConsoleSession).where(ConsoleSession.token_prefix == prefix).with_for_update()
        )
    ).all()
    session = next(
        (
            row
            for row in rows
            if verify_token(credential, stored_hash=row.token_hash, pepper=_pepper(settings))
        ),
        None,
    )
    now = utcnow()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise Unauthorized()
    user = await db.scalar(select(User).where(User.id == session.user_id).with_for_update())
    if user is None or user.disabled_at is not None or session.expires_at <= utcnow():
        raise Unauthorized()
    csrf = issue_csrf(credential, settings)
    return ConsolePrincipal(
        user.id, user.email, user.display_name, csrf, credential, session.csrf_hash
    ), session


async def validate_consent_continuation(
    db: AsyncSession,
    settings: CollectiveSettings,
    pending_id: str,
    nonce: str | None,
) -> OAuthPendingAuthorization:
    """Caller holds admission; never authorizes consent or changes an existing binding."""
    row = await db.scalar(
        select(OAuthPendingAuthorization)
        .where(OAuthPendingAuthorization.id == pending_id)
        .with_for_update()
    )
    if (
        row is None
        or row.expires_at <= utcnow()
        or not nonce
        or not row.browser_nonce_hash
        or not verify_token(nonce, stored_hash=row.browser_nonce_hash, pepper=_pepper(settings))
    ):
        raise Unauthorized("Login flow is invalid.")
    return row


async def revoke_session(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    principal: ConsolePrincipal,
) -> None:
    now = utcnow()
    prefix = extract_prefix(principal.credential, scheme="acs")
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        await _maybe_cleanup(db)
        rows = (
            await db.scalars(
                select(ConsoleSession)
                .where(ConsoleSession.token_prefix == prefix)
                .with_for_update()
            )
        ).all()
        row = next(
            (
                candidate
                for candidate in rows
                if verify_token(
                    principal.credential, stored_hash=candidate.token_hash, pepper=_pepper(settings)
                )
            ),
            None,
        )
        if row is None or row.revoked_at is not None or row.expires_at <= now:
            raise Unauthorized()
        row.revoked_at = now
        db.add(
            Audit(
                id=str(uuid.uuid4()),
                at=now,
                actor_user=principal.user_id,
                action="auth.logout",
                target=principal.user_id,
                detail={"provider": "google"},
            )
        )
