"""email_service.py — email-verification and reset-by-email tokens (DESIGN_ADDENDUM §18.10).

Transport-agnostic. The mail worker (`mail.dispatch`) calls the `prepare_*` functions to mint a
token and build the message; the REST routes call `verify_email` and `confirm_password_reset`.

**Tokens.** `abv_<8>_<43>` (verify) / `abr_<8>_<43>` (reset): only the prefix and the peppered
sha256 hash are stored, one use, superseded by a newer token of the same purpose (§18.10.3b lists
every place a token stops being valid; `spend_tokens` is the one helper they all use).

**Hashing discipline (B3).** `confirm_password_reset` reads, ends the transaction, validates and
hashes the new password, and only then writes in one short transaction.

**Secrets.** Tokens, links, addresses and mail bodies never reach a log record: events carry
ids and the keyed `email_hash`.
"""

from __future__ import annotations

import hmac
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import InvalidEmailToken
from agentboard.mail.message import MailMessage
from agentboard.mail.templates import render
from agentboard.models import ConsoleSession, EmailToken, User
from agentboard.security.api_keys import (
    RESET_SCHEME,
    VERIFY_SCHEME,
    extract_key_prefix,
    generate_email_token,
    hash_api_key,
)
from agentboard.security.passwords import email_hash, hash_password, validate_password

__all__ = [
    "PasswordResetResult",
    "confirm_password_reset",
    "mark_verified",
    "prepare_password_changed",
    "prepare_reset",
    "prepare_verify",
    "spend_tokens",
    "verify_email",
]

logger = logging.getLogger("agentboard.email")

#: Bounded retry for the astronomically unlikely `token_prefix` collision (S-7).
_MAX_TOKEN_ATTEMPTS = 5

VERIFY = "verify"
RESET = "reset"
_SCHEME = {VERIFY: VERIFY_SCHEME, RESET: RESET_SCHEME}
_ROUTE_FRAGMENT = {VERIFY: "verify-email", RESET: "reset-password"}


@dataclass(frozen=True, slots=True)
class PasswordResetResult:
    api_key_cleared: bool
    user_id: str


def _moment(now: datetime | None) -> datetime:
    return to_aware_utc(now) if now is not None else utcnow()


async def spend_tokens(
    session: AsyncSession,
    user_id: str,
    purpose: str,
    reason: str,
    *,
    now: datetime | None = None,
) -> int:
    """Mark every unspent `purpose` token of `user_id` spent with `reason` (`superseded` |
    `revoked` | `used`). Part of the caller's transaction; never commits. Returns the count."""
    result = await session.execute(
        sa.update(EmailToken)
        .where(
            EmailToken.user_id == user_id,
            EmailToken.purpose == purpose,
            EmailToken.spent_at.is_(None),
        )
        .values(spent_at=_moment(now), spent_reason=reason)
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def _mint(
    session: AsyncSession,
    user_id: str,
    purpose: str,
    *,
    settings: Settings,
    now: datetime,
) -> str:
    """Supersede the user's unspent tokens of `purpose` and insert a fresh one; returns the full
    token (shown only in the mail). Never commits."""
    ttl = (
        settings.email_verify_token_ttl_seconds
        if purpose == VERIFY
        else settings.password_reset_token_ttl_seconds
    )
    await spend_tokens(session, user_id, purpose, "superseded", now=now)
    for _ in range(_MAX_TOKEN_ATTEMPTS):
        generated = generate_email_token(_SCHEME[purpose], pepper=settings.api_key_pepper)
        taken = (
            await session.execute(
                sa.select(EmailToken.id).where(EmailToken.token_prefix == generated.key_prefix)
            )
        ).scalar_one_or_none()
        if taken is not None:
            continue
        session.add(
            EmailToken(
                user_id=user_id,
                purpose=purpose,
                token_prefix=generated.key_prefix,
                token_hash=generated.key_hash,
                created_at=now,
                expires_at=now + timedelta(seconds=ttl),
            )
        )
        await session.flush()
        return generated.full_key
    msg = "could not allocate a unique email token prefix"
    raise RuntimeError(msg)


def _link(settings: Settings, purpose: str, token: str) -> str:
    return f"{settings.effective_public_base_url}/ui/#/{_ROUTE_FRAGMENT[purpose]}?token={token}"


def _skipped(kind: str, reason: str, **fields: object) -> None:
    logger.info("mail.skipped", extra={"kind": kind, "reason": reason, **fields})


# --- the mail worker's side ----------------------------------------------------------------------


async def prepare_verify(
    session: AsyncSession, user_id: str, *, settings: Settings | None = None
) -> MailMessage | None:
    """Mint a verify token and build the mail, or `None` (logged `mail.skipped`) when the user is
    gone, disabled or already verified. Commits the token before returning."""
    settings = settings or get_settings()
    user = (
        await session.execute(
            sa.select(User).where(User.id == user_id).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if user is None:
        _skipped(VERIFY, "unknown_user", user_id=user_id)
        await session.rollback()
        return None
    if user.disabled or user.email_verified_at is not None:
        _skipped(VERIFY, "disabled" if user.disabled else "verified", user_id=user_id)
        await session.rollback()
        return None
    address = user.email
    token = await _mint(session, user_id, VERIFY, settings=settings, now=utcnow())
    await session.commit()
    subject, text = render("verify", link=_link(settings, VERIFY, token), settings=settings)
    return MailMessage(to=address, subject=subject, text=text, kind="verify", user_id=user_id)


async def prepare_reset(
    session: AsyncSession, email: str, *, settings: Settings | None = None
) -> MailMessage | None:
    """Look the user up by (normalised) `email`; mint a reset token and build the mail, or `None`
    for an unknown email, a disabled user or one without a password."""
    settings = settings or get_settings()
    ehash = email_hash(email, pepper=settings.api_key_pepper)
    user = (
        await session.execute(
            sa.select(User).where(User.email == email).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if user is None:
        _skipped(RESET, "unknown_email", email_hash=ehash)
        await session.rollback()
        return None
    if user.disabled or user.password_hash is None:
        _skipped(
            RESET,
            "disabled" if user.disabled else "no_password",
            user_id=user.id,
            email_hash=ehash,
        )
        await session.rollback()
        return None
    user_id = user.id
    token = await _mint(session, user_id, RESET, settings=settings, now=utcnow())
    await session.commit()
    subject, text = render("reset", link=_link(settings, RESET, token), settings=settings)
    return MailMessage(to=email, subject=subject, text=text, kind="reset", user_id=user_id)


async def prepare_password_changed(
    session: AsyncSession, user_id: str, *, settings: Settings | None = None
) -> MailMessage | None:
    """The notice mail (no link, no token); `None` when the user is gone or disabled."""
    settings = settings or get_settings()
    row = (
        await session.execute(sa.select(User.email, User.disabled).where(User.id == user_id))
    ).one_or_none()
    await session.rollback()
    if row is None or row[1]:
        _skipped("password_changed", "unknown_user" if row is None else "disabled", user_id=user_id)
        return None
    subject, text = render("password_changed", settings=settings)
    return MailMessage(
        to=row[0], subject=subject, text=text, kind="password_changed", user_id=user_id
    )


# --- token classification ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Loaded:
    token_id: str
    user_id: str
    spent_reason: str | None
    expires_at: datetime
    email: str
    disabled: bool
    has_password: bool
    email_verified_at: datetime | None


async def _load(session: AsyncSession, token: str, purpose: str, *, settings: Settings) -> _Loaded:
    """The row for `token`, or `InvalidEmailToken("invalid")` (unknown prefix, wrong scheme or
    purpose, hash mismatch)."""
    prefix = extract_key_prefix(token, scheme=_SCHEME[purpose])
    if prefix is None:
        raise InvalidEmailToken("invalid")
    row = (
        await session.execute(
            sa.select(EmailToken, User)
            .join(User, User.id == EmailToken.user_id)
            .where(EmailToken.token_prefix == prefix)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if row is None:
        raise InvalidEmailToken("invalid")
    stored, user = row[0], row[1]
    candidate = hash_api_key(token, pepper=settings.api_key_pepper)
    if stored.purpose != purpose or not hmac.compare_digest(candidate, stored.token_hash):
        raise InvalidEmailToken("invalid")
    return _Loaded(
        token_id=stored.id,
        user_id=user.id,
        spent_reason=stored.spent_reason,
        expires_at=to_aware_utc(stored.expires_at),
        email=user.email,
        disabled=user.disabled,
        has_password=user.password_hash is not None,
        email_verified_at=(
            to_aware_utc(user.email_verified_at) if user.email_verified_at is not None else None
        ),
    )


# --- verify ------------------------------------------------------------------------------------


async def verify_email(
    session: AsyncSession,
    token: str,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> datetime:
    """`POST /v1/auth/verify-email`: spend the token, mark the user verified; returns
    `email_verified_at`. Raises `InvalidEmailToken(reason)`. Commits."""
    settings = settings or get_settings()
    moment = _moment(now)
    for _ in range(2):
        loaded = await _load(session, token, VERIFY, settings=settings)
        if loaded.disabled:
            await session.rollback()
            raise InvalidEmailToken("invalid")
        if loaded.spent_reason == "used" and loaded.email_verified_at is not None:
            await session.rollback()
            return loaded.email_verified_at
        if loaded.spent_reason is not None:
            await session.rollback()
            raise InvalidEmailToken("used")
        if moment >= loaded.expires_at:
            await session.rollback()
            raise InvalidEmailToken("expired")
        spent = await session.execute(
            sa.update(EmailToken)
            .where(EmailToken.id == loaded.token_id, EmailToken.spent_at.is_(None))
            .values(spent_at=moment, spent_reason="used")
        )
        if getattr(spent, "rowcount", 0) != 1:
            await session.rollback()
            continue  # lost a race: re-read and answer by the table
        await session.execute(
            sa.update(User)
            .where(User.id == loaded.user_id)
            .values(email_verified_at=sa.func.coalesce(User.email_verified_at, moment))
        )
        await spend_tokens(session, loaded.user_id, VERIFY, "superseded", now=moment)
        verified_at = (
            await session.execute(
                sa.select(User.email_verified_at).where(User.id == loaded.user_id)
            )
        ).scalar_one()
        await session.commit()
        logger.info("user.email_verified", extra={"user_id": loaded.user_id})
        return to_aware_utc(verified_at or moment)
    raise InvalidEmailToken("used")


# --- reset confirm -------------------------------------------------------------------------------


async def confirm_password_reset(
    session: AsyncSession,
    *,
    token: str,
    new_password: str,
    revoke_api_key: bool = False,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> PasswordResetResult:
    """`POST /v1/auth/password-reset/confirm` (§18.10.3 step 3). Raises `InvalidEmailToken`,
    `WeakPassword`. Commits; the notice mail is the caller's job (`MailJob`)."""
    settings = settings or get_settings()
    moment = _moment(now)
    loaded = await _load(session, token, RESET, settings=settings)
    await session.rollback()  # end the read transaction before any hashing (B3)
    if loaded.disabled or not loaded.has_password:
        raise InvalidEmailToken("invalid")
    if loaded.spent_reason is not None:
        raise InvalidEmailToken("used")
    if moment >= loaded.expires_at:
        raise InvalidEmailToken("expired")
    clean = validate_password(new_password, email=loaded.email)  # the token is not spent
    new_hash = await hash_password(clean)

    spent = await session.execute(
        sa.update(EmailToken)
        .where(
            EmailToken.id == loaded.token_id,
            EmailToken.spent_at.is_(None),
            EmailToken.expires_at > moment,
        )
        .values(spent_at=moment, spent_reason="used")
    )
    if getattr(spent, "rowcount", 0) != 1:
        await session.rollback()
        raise InvalidEmailToken("used")
    user = (
        await session.execute(
            sa.select(User)
            .where(User.id == loaded.user_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if user.disabled or user.password_hash is None:
        await session.rollback()
        raise InvalidEmailToken("invalid")
    was_unverified = user.email_verified_at is None
    user.password_hash = new_hash
    if was_unverified:
        user.email_verified_at = moment
    key_cleared = False
    clear_reason = "reset_unverified" if was_unverified else "reset_requested"
    if (was_unverified or revoke_api_key) and user.key_prefix is not None:
        user.key_prefix = None
        user.key_hash = None
        user.key_enc = None
        user.key_created_at = None
        user.key_rotated_at = None
        user.key_revealed_at = None
        key_cleared = True
        logger.warning("user.key_cleared", extra={"user_id": user.id, "reason": clear_reason})
    user_id = user.id
    await session.execute(
        sa.update(ConsoleSession)
        .where(ConsoleSession.user_id == user_id, ConsoleSession.revoked_at.is_(None))
        .values(revoked_at=moment)
    )
    await spend_tokens(session, user_id, RESET, "superseded", now=moment)
    await spend_tokens(session, user_id, VERIFY, "superseded", now=moment)
    await session.commit()
    logger.info("user.password_reset", extra={"user_id": user_id, "key_cleared": key_cleared})
    return PasswordResetResult(api_key_cleared=key_cleared, user_id=user_id)


async def mark_verified(
    session: AsyncSession, user_id: str, *, now: datetime | None = None
) -> datetime | None:
    """`admin verify-user`: mark the user verified (idempotent) and supersede its verify tokens.
    Returns the (existing or new) `email_verified_at`, or `None` when there is no such user.
    Commits."""
    moment = _moment(now)
    user = await session.get(User, user_id, populate_existing=True)
    if user is None:
        return None
    if user.email_verified_at is None:
        user.email_verified_at = moment
    verified_at = to_aware_utc(user.email_verified_at)
    await spend_tokens(session, user_id, VERIFY, "superseded", now=moment)
    await session.commit()
    logger.info("user.email_verified", extra={"user_id": user_id, "actor": "operator"})
    return verified_at
