"""One-use login state and opaque local session services."""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.identity_suppression import suppression_expiry
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.models import (
    AuthAdmission,
    ConsoleInteractiveAuth,
    ConsoleSession,
    ErasureRequest,
    Identity,
    JoinPending,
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

if TYPE_CHECKING:
    from agents_collective.services.invite_service import StagedInviteSelection

_CLEANUP_INTERVAL_SECONDS = 60
_MAX_BROWSER_TOKEN_LENGTH = 256
_HANDLE_LENGTH = 43
_HANDLE_BYTES = 32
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


INTERACTIVE_AUTH_MAX_AGE = timedelta(minutes=10)


@dataclass(frozen=True, slots=True)
class VerifiedInteractiveAuth:
    """Internal evidence from a provider adapter that verified an interactive challenge."""

    issuer: str
    subject: str
    verified_at: datetime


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
    live_join = (
        select(JoinPending.id)
        .where(
            JoinPending.id == LoginPending.join_pending_id,
            JoinPending.consumed_at.is_(None),
            JoinPending.expires_at > current,
        )
        .exists()
    )
    pending_ids = (
        select(LoginPending.id)
        .where(
            (LoginPending.expires_at <= current)
            | (LoginPending.consumed_at.is_not(None) & ~live_join)
        )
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
    join_ids = (
        select(JoinPending.id)
        .where(
            (JoinPending.expires_at <= current) | JoinPending.consumed_at.is_not(None),
            ~select(LoginPending.id).where(LoginPending.join_pending_id == JoinPending.id).exists(),
        )
        .order_by(JoinPending.expires_at)
        .limit(100)
    )
    await db.execute(delete(JoinPending).where(JoinPending.id.in_(join_ids)))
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
    join_browser_token: str | None = None,
    join_return: bool = False,
) -> PendingLogin:
    from secrets import token_urlsafe

    browser_token = token_urlsafe(32)
    verifier = token_urlsafe(48)
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        now = utcnow()
        await cleanup_auth_state(db, now=now)
        join_row = None
        if (join_return or join_browser_token is not None) and any(
            value is not None
            for value in (oauth_pending_id, oauth_browser_nonce, oauth_browser_expires_at)
        ):
            raise Unauthorized("Login flow is invalid.")
        if join_browser_token is not None:
            join_row = await _join_pending(db, settings, join_browser_token)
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
                return_path="/join"
                if join_row or join_return
                else "/oauth/consent"
                if oauth_pending_id
                else "/login",
                join_pending_id=join_row.id if join_row else None,
                oauth_pending_id=oauth_pending_id,
                oauth_browser_nonce_hash=(
                    hash_token(oauth_browser_nonce, pepper=_pepper(settings))
                    if oauth_browser_nonce
                    else None
                ),
                created_at=now,
                expires_at=min(
                    now + timedelta(seconds=settings.login_pending_ttl_seconds), join_row.expires_at
                )
                if join_row
                else now + timedelta(seconds=settings.login_pending_ttl_seconds),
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
    join_browser_token: str | None = None,
) -> tuple[str, str, JoinContinuation | None]:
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
        continuation = None
        if row.join_pending_id is not None:
            if (
                return_path != "/join"
                or row.oauth_pending_id is not None
                or row.oauth_browser_nonce_hash is not None
            ):
                raise Unauthorized("Login flow is invalid.")
            await _join_pending(db, settings, join_browser_token, expected_id=row.join_pending_id)
            continuation = JoinContinuation(row.id, row.join_pending_id)
        elif row.oauth_pending_id is not None:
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
        elif return_path not in {"/login", "/join"} or row.oauth_browser_nonce_hash is not None:
            raise Unauthorized("Login flow is invalid.")
        row.consumed_at = now
        encrypted = row.verifier_enc
    try:
        verifier = _fernet(settings).decrypt(encrypted.encode()).decode()
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise Unauthorized("Login flow is invalid.") from exc
    return verifier, return_path, continuation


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
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        now = utcnow()
        expiry = await suppression_expiry(db, settings, issuer, subject)
        if expiry is not None and expiry > now:
            raise Unauthorized("Account is unavailable.")
        if settings.allowed_principals and principal not in settings.allowed_principals:
            raise CollectiveError("forbidden_role", 403, "This account is not allowed.")
        existing = await db.scalar(
            select(Identity).where(Identity.issuer == issuer, Identity.subject == subject)
        )
        user = await db.get(User, existing.user_id, with_for_update=True) if existing else None
        if existing is not None and user is None:
            raise Unauthorized("Account is unavailable.")
        if user is not None and user.disabled_at is not None:
            if expiry is None or not await db.scalar(
                select(ErasureRequest.id).where(ErasureRequest.user_id == user.id)
            ):
                raise Unauthorized("Account is unavailable.")
            user = None
        if user is None:
            user = User(id=str(uuid.uuid4()), created_at=now)
            db.add(user)
            await db.flush()
            if existing is None:
                db.add(
                    Identity(
                        id=str(uuid.uuid4()),
                        user_id=user.id,
                        issuer=issuer,
                        subject=subject,
                        provider="google",
                        created_at=now,
                    )
                )
            else:
                existing.user_id = user.id
        user.email = identity["email"]
        user.display_name = identity["display_name"]
        from agents_collective.services.audit_service import AuditAttempt

        AuditAttempt("auth.login", "console", actor_user=user.id).add(
            db,
            "auth.login",
            user.id,
        )
        await db.flush()
        # Detach-safe small return value, never an ORM object after closing its session.
        return UserSnapshot(user.id, user.email, user.display_name)


async def _validated_interactive_auth(
    db: AsyncSession,
    user_id: str,
    evidence: VerifiedInteractiveAuth | None,
    now: datetime,
) -> datetime | None:
    if evidence is None:
        return None
    identity = await db.scalar(
        select(Identity.id).where(
            Identity.user_id == user_id,
            Identity.issuer == evidence.issuer,
            Identity.subject == evidence.subject,
        )
    )
    if (
        identity is None
        or evidence.verified_at.utcoffset() is None
        or not now - INTERACTIVE_AUTH_MAX_AGE < evidence.verified_at <= now
    ):
        raise Unauthorized("Interactive authentication is unavailable.")
    return evidence.verified_at


async def issue_session(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    user_id: str,
    *,
    replaced_credential: str | None = None,
    join_continuation: JoinContinuation | None = None,
    join_browser_token: str | None = None,
    verified_interactive_auth: VerifiedInteractiveAuth | None = None,
) -> ConsolePrincipal:
    generated = generate_token("acs", pepper=_pepper(settings))
    csrf = issue_csrf(generated.full_key, settings)
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        await _lock_admission(db)
        if join_continuation is None:
            await cleanup_auth_state(db, now=now)
        user = await db.get(User, user_id)
        if user is None or user.disabled_at is not None:
            raise Unauthorized("Account is unavailable.")
        verified_at = await _validated_interactive_auth(db, user_id, verified_interactive_auth, now)
        join_row = None
        if join_continuation is not None:
            from agents_collective.auth.api_keys import require_admitted_owner

            await require_admitted_owner(db, settings, user_id)
            login_row = await db.get(LoginPending, join_continuation.login_pending_id)
            if (
                login_row is None
                or login_row.consumed_at is None
                or login_row.return_path != "/join"
                or login_row.join_pending_id != join_continuation.join_pending_id
                or login_row.expires_at <= utcnow()
            ):
                raise Unauthorized("Login flow is invalid.")
            join_row = await _join_pending(
                db, settings, join_browser_token, expected_id=join_continuation.join_pending_id
            )
            join_row.consumed_at = utcnow()
        elif join_browser_token is not None:
            raise Unauthorized("Login flow is invalid.")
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
                        clear_join_selection(old)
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
            retired = active.pop(0)
            retired.revoked_at = now
            clear_join_selection(retired)
        session_id = str(uuid.uuid4())
        db.add(
            ConsoleSession(
                id=session_id,
                user_id=user_id,
                token_prefix=generated.key_prefix,
                token_hash=generated.key_hash,
                csrf_hash=hashlib.sha256(csrf.encode()).hexdigest(),
                pending_join_token_hash=join_row.invite_token_hash if join_row else None,
                pending_join_expires_at=join_row.expires_at if join_row else None,
                created_at=now,
                expires_at=now + timedelta(seconds=settings.console_session_ttl_seconds),
            )
        )
        from agents_collective.services.audit_service import AuditAttempt

        AuditAttempt("auth.session_issued", "console", actor_user=user_id).add(
            db,
            "auth.session_issued",
            user_id,
        )
        await db.flush()
        if verified_at is not None:
            db.add(ConsoleInteractiveAuth(session_id=session_id, verified_at=verified_at))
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


async def _find_console_session(
    db: AsyncSession, settings: CollectiveSettings, credential: str | None, *, lock: bool
) -> ConsoleSession:
    if not credential or len(credential) > _MAX_BROWSER_TOKEN_LENGTH:
        raise Unauthorized()
    prefix = extract_prefix(credential, scheme="acs")
    if not prefix:
        raise Unauthorized()
    query = select(ConsoleSession).where(ConsoleSession.token_prefix == prefix)
    if lock:
        query = query.with_for_update()
    rows = (await db.scalars(query.execution_options(populate_existing=True))).all()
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
    return session


async def locate_console_session_user(
    db: AsyncSession, settings: CollectiveSettings, credential: str | None
) -> str:
    """Locate a credential owner for lock planning. This does not authorize the account."""
    return (await _find_console_session(db, settings, credential, lock=False)).user_id


async def verify_console_session_in_transaction(
    db: AsyncSession,
    settings: CollectiveSettings,
    credential: str | None,
    *,
    lock_user: bool = True,
) -> tuple[ConsolePrincipal, ConsoleSession]:
    """Verify real cookie credentials in the caller's transaction; no nested sessions."""
    session = await _find_console_session(db, settings, credential, lock=True)
    if credential is None:
        raise Unauthorized()
    query = select(User).where(User.id == session.user_id).execution_options(populate_existing=True)
    if lock_user:
        query = query.with_for_update()
    user = await db.scalar(query)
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
        clear_join_selection(row)
        from agents_collective.services.audit_service import AuditAttempt

        AuditAttempt("auth.logout", "console", actor_user=principal.user_id).add(
            db,
            "auth.logout",
            principal.user_id,
        )


@dataclass(frozen=True, slots=True, repr=False)
class JoinContinuation:
    login_pending_id: str
    join_pending_id: str


def join_cookie_name(settings: CollectiveSettings) -> str:
    return ("__Host-" if settings.env == "prod" else "") + "ac_join_pending"


async def _join_pending(
    db: AsyncSession,
    settings: CollectiveSettings,
    raw_handle: str | None,
    *,
    expected_id: str | None = None,
) -> JoinPending:
    from agents_collective.services.workspace_service import _unb64

    try:
        if (
            not raw_handle
            or len(raw_handle) != _HANDLE_LENGTH
            or len(_unb64(raw_handle)) != _HANDLE_BYTES
        ):
            raise ValueError
    except (ValueError, UnicodeError):
        raise Unauthorized("Login flow is invalid.") from None
    row = await db.scalar(
        select(JoinPending)
        .where(JoinPending.browser_token_hash == hash_token(raw_handle, pepper=_pepper(settings)))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        row is None
        or row.consumed_at is not None
        or row.expires_at <= utcnow()
        or (expected_id is not None and row.id != expected_id)
        or not verify_token(
            raw_handle, stored_hash=row.browser_token_hash, pepper=_pepper(settings)
        )
    ):
        raise Unauthorized("Login flow is invalid.")
    return row


async def stage_anonymous_join(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    raw_link: str,
    *,
    old_browser_token: str | None = None,
) -> str:
    from agents_collective.services.invite_service import stage_anonymous_join as stage

    return await stage(sessionmaker, settings, raw_link, old_browser_token=old_browser_token)


async def _stage_anonymous_join_in_transaction(
    db: AsyncSession,
    settings: CollectiveSettings,
    raw_link: str,
    *,
    old_browser_token: str | None = None,
) -> str:
    from secrets import token_urlsafe

    from agents_collective.services.invite_service import _candidate_link_hash

    candidate = _candidate_link_hash(settings, raw_link)
    handle = token_urlsafe(32)
    await _lock_admission(db)
    await cleanup_auth_state(db)
    if old_browser_token and len(old_browser_token) <= _MAX_BROWSER_TOKEN_LENGTH:
        await db.execute(
            update(JoinPending)
            .where(
                JoinPending.browser_token_hash
                == hash_token(old_browser_token, pepper=_pepper(settings))
            )
            .values(consumed_at=utcnow())
        )
    count = (
        await db.scalar(
            select(func.count())
            .select_from(JoinPending)
            .where(JoinPending.consumed_at.is_(None), JoinPending.expires_at > utcnow())
        )
        or 0
    )
    if count >= min(1000, settings.login_pending_max):
        raise CollectiveError(
            "rate_limited",
            429,
            "Join is temporarily at capacity.",
            headers={"Retry-After": "60"},
        )
    now = utcnow()
    db.add(
        JoinPending(
            id=str(uuid.uuid4()),
            browser_token_hash=hash_token(handle, pepper=_pepper(settings)),
            invite_token_hash=candidate,
            created_at=now,
            expires_at=now + timedelta(seconds=300),
        )
    )
    return handle


def selection_from_session(
    settings: CollectiveSettings, principal: ConsolePrincipal, row: ConsoleSession
) -> StagedInviteSelection:
    from agents_collective.errors import InviteInvalid
    from agents_collective.services.invite_service import StagedInviteSelection

    if (
        row.user_id != principal.user_id
        or row.revoked_at is not None
        or row.expires_at <= utcnow()
        or not verify_token(
            principal.credential, stored_hash=row.token_hash, pepper=_pepper(settings)
        )
        or row.pending_join_token_hash is None
        or row.pending_join_expires_at is None
        or row.pending_join_expires_at <= utcnow()
    ):
        raise InviteInvalid()
    return StagedInviteSelection._from_verified_session(row)


async def stage_session_join(
    db: AsyncSession,
    settings: CollectiveSettings,
    principal: ConsolePrincipal,
    row: ConsoleSession,
    *,
    raw_link: str | None = None,
    raw_code: str | None = None,
) -> None:
    from agents_collective.services.invite_service import resolve_raw_code, resolve_raw_link

    if (
        row.user_id != principal.user_id
        or row.revoked_at is not None
        or row.expires_at <= utcnow()
        or not verify_token(
            principal.credential, stored_hash=row.token_hash, pepper=_pepper(settings)
        )
    ):
        raise Unauthorized()
    if (raw_link is None) == (raw_code is None):
        raise Unauthorized()
    candidate = (
        await resolve_raw_link(db, settings, raw_link)
        if raw_link is not None
        else await resolve_raw_code(db, settings, cast(str, raw_code))
    )
    row.pending_join_token_hash = candidate
    row.pending_join_expires_at = utcnow() + timedelta(seconds=300)


def clear_join_selection(row: ConsoleSession) -> None:
    row.pending_join_token_hash = None
    row.pending_join_expires_at = None
