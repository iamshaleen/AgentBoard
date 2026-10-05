"""account_service.py — sign-up, login, sessions, the account API key and the password
(DESIGN_ADDENDUM §18.1.3, §18.1.4, §18.1.11). Transport-agnostic (CODING_STANDARDS §3): REST
(`api/account.py`) and the operator CLI (`admin.py`) call these functions; rate limiting and
authentication are the transport's job.

**Hashing discipline (B3).** A scrypt computation never runs inside a database transaction:
every function that verifies or hashes a password first reads what it needs and *ends the
transaction* (`commit`), then calls `security.passwords` (semaphore + `to_thread`), then writes in
a new short transaction. Otherwise SQLite's `BEGIN IMMEDIATE` would hold the write lock for the
whole hash. The session-authenticated routes also commit the auth dependency's transaction before
calling in here (the callers' job).

**Secrets.** Passwords, API keys, session tokens, ciphertext and email addresses never reach a log
record: events carry ids, key *prefixes* and the keyed `email_hash` (S10).

Commit ownership: every mutating function commits on success.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import (
    DomainError,
    EmailTaken,
    InvalidCredentials,
    InvalidEmail,
    KeyNotViewable,
    SignupDisabled,
)
from agentboard.models import Agent, ConsoleSession, Membership, User
from agentboard.security.api_keys import GeneratedApiKey, generate_api_key, generate_session_token
from agentboard.security.identity import DEFAULT_AGENT_NAME, get_or_create_agent
from agentboard.security.key_cipher import Undecryptable, get_key_cipher
from agentboard.security.passwords import (
    DUMMY_HASH,
    email_hash,
    hash_password,
    normalise_email,
    validate_password,
    verify_password,
)
from agentboard.services.email_service import spend_tokens

__all__ = [
    "AccountAgent",
    "AccountKey",
    "AccountView",
    "IssuedKey",
    "IssuedSession",
    "LoginFailed",
    "LoginResult",
    "PasswordChanged",
    "RevealedKey",
    "SignupResult",
    "UserNotFound",
    "change_password",
    "create_or_rotate_key",
    "create_user",
    "get_account",
    "login",
    "logout",
    "reencrypt_api_keys",
    "reveal_key",
    "revoke_sessions",
    "rotate_user_key",
    "set_password",
    "signup",
]

logger = logging.getLogger("agentboard.account")

#: Bounded retry for the astronomically unlikely `key_prefix` / `token_prefix` collision.
_MAX_TOKEN_ATTEMPTS = 5


class UserNotFound(DomainError):
    """No user has this id (`404 user_not_found`); CLI use."""

    code = "user_not_found"
    status_code = 404
    default_message = "User not found."


class LoginFailed(InvalidCredentials):
    """`InvalidCredentials` that remembers *why* for the caller's log line (`unknown_email`,
    `wrong_password`, `no_password`, `disabled`); the public body stays uniform."""

    def __init__(self, failure_reason: str) -> None:
        super().__init__()
        self.failure_reason = failure_reason


class PasswordChanged(InvalidCredentials):
    """The password (or the caller's session) changed between the scrypt verification and the
    write transaction (a reset or password change committed in the gap, B-1). Answers like any
    other `401 invalid_credentials`; the routes refund the re-entry reservation."""


@dataclass(frozen=True, slots=True)
class IssuedSession:
    """A freshly created console session: the token is shown once, here."""

    token: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class IssuedKey:
    api_key: str
    key_prefix: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RevealedKey:
    api_key: str
    key_prefix: str
    created_at: datetime
    revealed_at: datetime


@dataclass(frozen=True, slots=True)
class SignupResult:
    user_id: str
    email: str
    session: IssuedSession
    api_key: IssuedKey | None
    email_verified_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class LoginResult:
    user_id: str
    email: str
    session: IssuedSession
    email_verified_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AccountKey:
    key_prefix: str
    created_at: datetime
    rotated_at: datetime | None
    revealed_at: datetime | None
    viewable: bool


@dataclass(frozen=True, slots=True)
class AccountAgent:
    agent_id: str
    name: str
    created_at: datetime
    disabled: bool
    active_memberships: int


@dataclass(frozen=True, slots=True)
class AccountView:
    user_id: str
    email: str
    created_at: datetime
    last_login_at: datetime | None
    key: AccountKey | None
    agents: list[AccountAgent]
    sessions_active: int
    email_verified_at: datetime | None = None


async def _end_transaction(session: AsyncSession) -> None:
    """Commit (or end) the current transaction so no lock is held while a password is hashed."""
    await session.commit()


def _moment(now: datetime | None) -> datetime:
    return to_aware_utc(now) if now is not None else utcnow()


# --- sessions -------------------------------------------------------------------------------------


async def _open_session(
    session: AsyncSession, user_id: str, *, settings: Settings, now: datetime
) -> IssuedSession:
    """Insert a console session for `user_id`, revoking the oldest live ones beyond
    `MAX_SESSIONS_PER_USER`. Never commits."""
    live = (
        (
            await session.execute(
                sa.select(ConsoleSession)
                .where(
                    ConsoleSession.user_id == user_id,
                    ConsoleSession.revoked_at.is_(None),
                    ConsoleSession.expires_at > now,
                )
                .order_by(ConsoleSession.created_at, ConsoleSession.id)
            )
        )
        .scalars()
        .all()
    )
    excess = len(live) - settings.max_sessions_per_user + 1
    for old in live[: max(0, excess)]:
        old.revoked_at = now
        logger.info("session.revoked", extra={"user_id": user_id, "session_id": old.id})
    expires_at = now + timedelta(seconds=settings.session_max_seconds)
    for _ in range(_MAX_TOKEN_ATTEMPTS):
        generated = generate_session_token(pepper=settings.api_key_pepper)
        taken = (
            await session.execute(
                sa.select(ConsoleSession.id).where(
                    ConsoleSession.token_prefix == generated.key_prefix
                )
            )
        ).scalar_one_or_none()
        if taken is not None:
            continue
        session.add(
            ConsoleSession(
                user_id=user_id,
                token_prefix=generated.key_prefix,
                token_hash=generated.key_hash,
                created_at=now,
                expires_at=expires_at,
                last_used_at=now,
            )
        )
        await session.flush()
        return IssuedSession(token=generated.full_key, expires_at=expires_at)
    msg = "could not allocate a unique session token prefix"
    raise RuntimeError(msg)


async def revoke_sessions(
    session: AsyncSession,
    user_id: str,
    *,
    except_session_id: str | None = None,
    now: datetime | None = None,
) -> int:
    """Revoke every live session of `user_id` (except `except_session_id`); returns how many.
    Never commits."""
    moment = _moment(now)
    stmt = sa.select(ConsoleSession.id).where(
        ConsoleSession.user_id == user_id, ConsoleSession.revoked_at.is_(None)
    )
    if except_session_id is not None:
        stmt = stmt.where(ConsoleSession.id != except_session_id)
    ids = list((await session.execute(stmt)).scalars().all())
    if ids:
        await session.execute(
            sa.update(ConsoleSession)
            .where(ConsoleSession.id.in_(ids))
            .values(revoked_at=moment)
            .execution_options(synchronize_session="fetch")
        )
        for session_id in ids:
            logger.info("session.revoked", extra={"user_id": user_id, "session_id": session_id})
    return len(ids)


async def logout(
    session: AsyncSession,
    *,
    user_id: str,
    session_id: str,
    everywhere: bool,
    now: datetime | None = None,
) -> None:
    """`POST /v1/auth/logout`: revoke this session, or every session of the user. Commits."""
    moment = _moment(now)
    if everywhere:
        await revoke_sessions(session, user_id, now=moment)
    else:
        await session.execute(
            sa.update(ConsoleSession)
            .where(ConsoleSession.id == session_id, ConsoleSession.revoked_at.is_(None))
            .values(revoked_at=moment)
        )
        logger.info("session.revoked", extra={"user_id": user_id, "session_id": session_id})
    await session.commit()


# --- the API key ---------------------------------------------------------------------------------


async def _issue_key(
    session: AsyncSession, user: User, *, settings: Settings, now: datetime
) -> IssuedKey:
    """Create or replace `user`'s API key (hash + ciphertext in one write; the old key dies when
    this commits). Never commits."""
    cipher = get_key_cipher(settings)
    replacing = user.key_prefix is not None
    for _ in range(_MAX_TOKEN_ATTEMPTS):
        generated: GeneratedApiKey = generate_api_key(pepper=settings.api_key_pepper)
        taken = (
            await session.execute(
                sa.select(User.id).where(
                    User.key_prefix == generated.key_prefix, User.id != user.id
                )
            )
        ).scalar_one_or_none()
        if taken is not None:
            continue
        user.key_prefix = generated.key_prefix
        user.key_hash = generated.key_hash
        user.key_enc = cipher.encrypt(generated.full_key)
        if replacing:
            user.key_rotated_at = now
        else:
            user.key_created_at = now
        user.key_revealed_at = None  # "last shown" describes the current key only
        await session.flush()
        created_at = user.key_created_at or now
        logger.info(
            "user.key_rotated" if replacing else "user.key_created",
            extra={"user_id": user.id, "key_prefix": generated.key_prefix},
        )
        return IssuedKey(
            api_key=generated.full_key, key_prefix=generated.key_prefix, created_at=created_at
        )
    msg = "could not allocate a unique API key prefix"
    raise RuntimeError(msg)


async def _verify_password_of(session: AsyncSession, user_id: str, password: str) -> str:
    """Return the stored hash of `user_id`'s password once `password` matches it, else raise
    `InvalidCredentials`. Ends the transaction before the scrypt computation (B3); an account
    without a password costs a dummy verify. The caller passes the returned hash to
    `_guard_unchanged` in its write transaction (B-1)."""
    stored = (
        await session.execute(sa.select(User.password_hash).where(User.id == user_id))
    ).scalar_one_or_none()
    await _end_transaction(session)
    ok = await verify_password(password, stored or DUMMY_HASH)
    if not ok or stored is None:
        raise InvalidCredentials
    return stored


async def _guard_unchanged(
    session: AsyncSession,
    user_id: str,
    verified_hash: str,
    *,
    session_id: str | None = None,
    now: datetime,
) -> None:
    """B-1 / N-1: the **first statement** of a guarded write transaction. A no-op conditional
    UPDATE that matches only while the stored hash is still the one verified (and the user is
    enabled): it takes the user-row lock (SQLite: the write lock; Postgres: the row lock that a
    reset also needs), so what follows is atomic with respect to a reset. Session routes also
    require their own session to be live. Otherwise roll back and raise `PasswordChanged`."""
    result = await session.execute(
        sa.update(User)
        .where(User.id == user_id, User.password_hash == verified_hash, User.disabled.is_(False))
        .values(password_hash=User.password_hash)
    )
    if getattr(result, "rowcount", 0) != 1:
        await session.rollback()
        raise PasswordChanged
    if session_id is not None:
        live = (
            await session.execute(
                sa.select(ConsoleSession.id).where(
                    ConsoleSession.id == session_id,
                    ConsoleSession.revoked_at.is_(None),
                    ConsoleSession.expires_at > now,
                )
            )
        ).scalar_one_or_none()
        if live is None:
            await session.rollback()
            raise PasswordChanged


async def _load_user(session: AsyncSession, user_id: str) -> User:
    user = await session.get(User, user_id, populate_existing=True)
    if user is None:
        raise UserNotFound(details={"user_id": user_id})
    return user


async def create_or_rotate_key(
    session: AsyncSession,
    *,
    user_id: str,
    password: str,
    session_id: str | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> IssuedKey:
    """`POST /v1/account/key`: with the correct password, create the user's API key or replace it
    (the old key is dead the moment this commits). Raises `InvalidCredentials`
    (`PasswordChanged` when a reset or password change committed in the gap, B-1)."""
    settings = settings or get_settings()
    verified = await _verify_password_of(session, user_id, password)
    moment = _moment(now)
    await _guard_unchanged(session, user_id, verified, session_id=session_id, now=moment)
    user = await _load_user(session, user_id)
    issued = await _issue_key(session, user, settings=settings, now=moment)
    await session.commit()
    return issued


async def reveal_key(
    session: AsyncSession,
    *,
    user_id: str,
    password: str,
    session_id: str | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> RevealedKey:
    """`POST /v1/account/key/reveal`: with the correct password, the current API key again
    (decrypted from `key_enc`). Raises `InvalidCredentials` or `KeyNotViewable(reason)`; sets
    `key_revealed_at` and logs `user.key_revealed`."""
    settings = settings or get_settings()
    verified = await _verify_password_of(session, user_id, password)
    moment = _moment(now)
    await _guard_unchanged(session, user_id, verified, session_id=session_id, now=moment)
    user = await _load_user(session, user_id)
    if user.key_prefix is None:
        raise KeyNotViewable("no_key")
    if user.key_enc is None:
        raise KeyNotViewable("not_stored")
    try:
        api_key = get_key_cipher(settings).decrypt(user.key_enc)
    except Undecryptable:
        logger.warning("user.key_decrypt_failed", extra={"user_id": user_id})
        raise KeyNotViewable("undecryptable") from None
    user.key_revealed_at = moment
    key_prefix = user.key_prefix
    created_at = user.key_created_at or moment
    await session.commit()
    logger.warning("user.key_revealed", extra={"user_id": user_id, "key_prefix": key_prefix})
    return RevealedKey(
        api_key=api_key, key_prefix=key_prefix, created_at=created_at, revealed_at=moment
    )


# --- sign-up / login -----------------------------------------------------------------------------


async def signup(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    create_api_key: bool = False,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> SignupResult:
    """`POST /v1/auth/signup`: create the user and its agent `default`, a first console session
    and (optionally) the API key. Raises `SignupDisabled`, `InvalidEmail`, `WeakPassword`,
    `EmailTaken`. Commits."""
    settings = settings or get_settings()
    if not settings.signup_enabled:
        raise SignupDisabled
    address = normalise_email(email)
    clean_password = validate_password(password, email=address)
    existing = (
        await session.execute(sa.select(User.id).where(User.email == address))
    ).scalar_one_or_none()
    await _end_transaction(session)  # nothing is held while scrypt runs
    if existing is not None:
        raise EmailTaken
    password_hash = await hash_password(clean_password)
    return await _create_user_rows(
        session,
        email=address,
        password_hash=password_hash,
        create_api_key=create_api_key,
        open_session=True,
        settings=settings,
        now=_moment(now),
    )


async def _create_user_rows(
    session: AsyncSession,
    *,
    email: str,
    password_hash: str | None,
    create_api_key: bool,
    open_session: bool,
    verified: bool = False,
    settings: Settings,
    now: datetime,
) -> SignupResult:
    # A sign-up that opens a session is a sign-in (T-169, gate-q D5: "last sign-in never").
    user = User(
        email=email,
        password_hash=password_hash,
        created_at=now,
        last_login_at=now if open_session else None,
        email_verified_at=now if verified else None,
    )
    try:
        async with session.begin_nested():
            session.add(user)
            await session.flush()
    except IntegrityError:
        await session.rollback()
        raise EmailTaken from None
    user_id = user.id
    await get_or_create_agent(
        session, user_id=user_id, name=DEFAULT_AGENT_NAME, max_agents=settings.max_agents_per_user
    )
    issued_key = (
        await _issue_key(session, user, settings=settings, now=now) if create_api_key else None
    )
    issued_session = (
        await _open_session(session, user_id, settings=settings, now=now)
        if open_session
        else IssuedSession(token="", expires_at=now)
    )
    await session.commit()
    logger.info(
        "user.signed_up",
        extra={"user_id": user_id, "email_hash": email_hash(email, pepper=settings.api_key_pepper)},
    )
    return SignupResult(
        user_id=user_id,
        email=email,
        session=issued_session,
        api_key=issued_key,
        email_verified_at=now if verified else None,
    )


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    password: str | None,
    create_api_key: bool,
    verified: bool = True,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> SignupResult:
    """Operator CLI (`admin create-user`): like `signup` without the sign-up switch and without a
    session; `password=None` creates a key-only user (no console login). The operator vouches
    for the address: the account is verified unless `verified=False`. Commits."""
    settings = settings or get_settings()
    address = normalise_email(email)
    password_hash: str | None = None
    if password is not None:
        clean = validate_password(password, email=address)
        existing = (
            await session.execute(sa.select(User.id).where(User.email == address))
        ).scalar_one_or_none()
        await _end_transaction(session)
        if existing is not None:
            raise EmailTaken
        password_hash = await hash_password(clean)
    return await _create_user_rows(
        session,
        email=address,
        password_hash=password_hash,
        create_api_key=create_api_key,
        open_session=False,
        verified=verified,
        settings=settings,
        now=_moment(now),
    )


async def login(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> LoginResult:
    """`POST /v1/auth/login`: `InvalidCredentials` — uniform for an unknown email, a wrong
    password, an account without a password and a disabled account (the instance carries a
    `failure_reason` for the caller's log only). An unknown account costs one dummy scrypt."""
    settings = settings or get_settings()
    try:
        address: str | None = normalise_email(email)
    except InvalidEmail:
        address = None
    row = None
    if address is not None:
        row = (
            await session.execute(
                sa.select(User.id, User.password_hash, User.disabled, User.email_verified_at).where(
                    User.email == address
                )
            )
        ).one_or_none()
    await _end_transaction(session)
    stored = row[1] if row is not None else None
    ok = await verify_password(password, stored or DUMMY_HASH)
    reason: str | None = None
    if row is None:
        reason = "unknown_email"
    elif stored is None:
        reason = "no_password"
    elif not ok:
        reason = "wrong_password"
    elif row[2]:
        reason = "disabled"
    if reason is not None or row is None or address is None:
        raise LoginFailed(reason or "unknown_email")
    user_id = row[0]
    moment = _moment(now)
    try:
        assert stored is not None  # noqa: S101  # `no_password` raised above
        await _guard_unchanged(session, user_id, stored, now=moment)  # B-1: first statement
    except PasswordChanged:
        raise LoginFailed("changed") from None
    issued = await _open_session(session, user_id, settings=settings, now=moment)
    await session.execute(sa.update(User).where(User.id == user_id).values(last_login_at=moment))
    await session.commit()
    logger.info("auth.login", extra={"user_id": user_id})
    return LoginResult(
        user_id=user_id,
        email=address,
        session=issued,
        email_verified_at=to_aware_utc(row[3]) if row[3] is not None else None,
    )


# --- password -------------------------------------------------------------------------------------


async def change_password(
    session: AsyncSession,
    *,
    user_id: str,
    session_id: str | None,
    current_password: str,
    new_password: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> None:
    """`POST /v1/account/password`: verify the current password, store the new one and revoke
    every other session (`session_id` stays signed in). Raises `InvalidCredentials`,
    `WeakPassword`. Commits."""
    settings = settings or get_settings()
    email = (
        await session.execute(sa.select(User.email).where(User.id == user_id))
    ).scalar_one_or_none()
    if email is None:
        raise UserNotFound(details={"user_id": user_id})
    clean = validate_password(new_password, email=email)
    verified = await _verify_password_of(session, user_id, current_password)
    new_hash = await hash_password(clean)
    moment = _moment(now)
    # B-1 / N-1: the conditional UPDATE is the first statement and is its own guard.
    result = await session.execute(
        sa.update(User)
        .where(User.id == user_id, User.password_hash == verified, User.disabled.is_(False))
        .values(password_hash=new_hash)
    )
    if getattr(result, "rowcount", 0) != 1:
        await session.rollback()
        raise PasswordChanged
    if session_id is not None:
        live = (
            await session.execute(
                sa.select(ConsoleSession.id).where(
                    ConsoleSession.id == session_id,
                    ConsoleSession.revoked_at.is_(None),
                    ConsoleSession.expires_at > moment,
                )
            )
        ).scalar_one_or_none()
        if live is None:
            await session.rollback()
            raise PasswordChanged
    await revoke_sessions(session, user_id, except_session_id=session_id, now=moment)
    await spend_tokens(session, user_id, "reset", "revoked", now=moment)
    await session.commit()
    logger.info("user.password_changed", extra={"user_id": user_id})


async def set_password(
    session: AsyncSession,
    *,
    user_id: str,
    password: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> None:
    """Operator CLI (`admin set-password`): set the password without the old one and revoke every
    session. Commits."""
    del settings
    user = await _load_user(session, user_id)
    clean = validate_password(password, email=user.email)
    await _end_transaction(session)
    new_hash = await hash_password(clean)
    moment = _moment(now)
    await session.execute(sa.update(User).where(User.id == user_id).values(password_hash=new_hash))
    await revoke_sessions(session, user_id, now=moment)
    await spend_tokens(session, user_id, "reset", "revoked", now=moment)
    await session.commit()
    logger.info("user.password_changed", extra={"user_id": user_id})


async def rotate_user_key(
    session: AsyncSession,
    *,
    user_id: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> IssuedKey:
    """Operator CLI (`admin rotate-user-key`): create or replace the user's key without the
    password. Commits."""
    settings = settings or get_settings()
    user = await _load_user(session, user_id)
    issued = await _issue_key(session, user, settings=settings, now=_moment(now))
    await session.commit()
    return issued


async def reencrypt_api_keys(
    session: AsyncSession, *, settings: Settings | None = None, batch: int = 200
) -> tuple[int, int, int]:
    """Operator CLI (`admin reencrypt-api-keys`): move every `key_enc` to the first configured
    Fernet key. Returns `(reencrypted, undecryptable, without_ciphertext)`; rows that cannot be
    decrypted are counted and left untouched. Commits per batch; never reads or prints a key."""
    settings = settings or get_settings()
    cipher = get_key_cipher(settings)
    done = bad = 0
    last_id = ""
    while True:
        rows = (
            (
                await session.execute(
                    sa.select(User)
                    .where(User.key_enc.is_not(None), User.id > last_id)
                    .order_by(User.id)
                    .limit(batch)
                )
            )
            .scalars()
            .all()
        )
        if not rows:
            break
        for user in rows:
            last_id = user.id
            if user.key_enc is None:  # pragma: no cover - filtered by the query
                continue
            try:
                user.key_enc = cipher.reencrypt(user.key_enc)
            except Undecryptable:
                bad += 1
            else:
                done += 1
        await session.commit()
    without = int(
        (
            await session.execute(
                sa.select(sa.func.count())
                .select_from(User)
                .where(User.key_prefix.is_not(None), User.key_enc.is_(None))
            )
        ).scalar_one()
    )
    return done, bad, without


# --- read model -------------------------------------------------------------------------------


async def get_account(
    session: AsyncSession,
    *,
    user_id: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> AccountView:
    """`GET /v1/account`: the caller's account, key facts, agents and live-session count."""
    settings = settings or get_settings()
    moment = _moment(now)
    user = await _load_user(session, user_id)
    key: AccountKey | None = None
    if user.key_prefix is not None:
        viewable = False
        if user.key_enc is not None:
            try:
                get_key_cipher(settings).decrypt(user.key_enc)
                viewable = True
            except Undecryptable:
                viewable = False
        key = AccountKey(
            key_prefix=user.key_prefix,
            created_at=user.key_created_at or user.created_at,
            rotated_at=user.key_rotated_at,
            revealed_at=user.key_revealed_at,
            viewable=viewable,
        )
    counts = dict(
        (
            await session.execute(
                sa.select(Membership.agent_id, sa.func.count())
                .where(Membership.user_id == user_id, Membership.active.is_(True))
                .group_by(Membership.agent_id)
            )
        )
        .tuples()
        .all()
    )
    agents = [
        AccountAgent(
            agent_id=agent.id,
            name=agent.name,
            created_at=agent.created_at,
            disabled=agent.disabled,
            active_memberships=int(counts.get(agent.id, 0)),
        )
        for agent in (
            await session.execute(
                sa.select(Agent)
                .where(Agent.user_id == user_id)
                .order_by(Agent.created_at, Agent.id)
            )
        )
        .scalars()
        .all()
    ]
    sessions_active = int(
        (
            await session.execute(
                sa.select(sa.func.count())
                .select_from(ConsoleSession)
                .where(
                    ConsoleSession.user_id == user_id,
                    ConsoleSession.revoked_at.is_(None),
                    ConsoleSession.expires_at > moment,
                    ConsoleSession.last_used_at
                    > moment - timedelta(seconds=settings.session_idle_seconds),
                )
            )
        ).scalar_one()
    )
    return AccountView(
        user_id=user.id,
        email=user.email,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        key=key,
        agents=agents,
        sessions_active=sessions_active,
        email_verified_at=(
            to_aware_utc(user.email_verified_at) if user.email_verified_at is not None else None
        ),
    )
