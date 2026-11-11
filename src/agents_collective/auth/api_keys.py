"""One admitted-owner credential policy shared by operator, browser and bearer adapters."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, union_all, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.sessions import _lock_admission
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    CredentialStoreUnavailable,
    ForbiddenRole,
    QuotaExceeded,
    Unauthorized,
    ValidationFailed,
)
from agents_collective.models import ApiKey, Identity, User
from agents_collective.security.tokens import extract_prefix, generate_token, verify_token

logger = logging.getLogger(__name__)
_RETAINED_CAP = 100
_CLEANUP_BATCH = 50
_PREFIX_ATTEMPTS = 3
_LAST_USE_SECONDS = 60
_MIN_PEPPER_LENGTH = 32
_MAX_NAME_LENGTH = 40
_MAX_TOKEN_LENGTH = 256


@dataclass(frozen=True, slots=True)
class KeyMetadata:
    id: str
    name: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
        }


@dataclass(frozen=True, slots=True, repr=False)
class IssuedApiKey:
    metadata: KeyMetadata
    full_key: str


@dataclass(frozen=True, slots=True)
class VerifiedApiKey:
    user_id: str
    credential_id: str
    credential_name: str


def _metadata(row: ApiKey) -> KeyMetadata:
    return KeyMetadata(
        row.id, row.name, row.created_at, row.expires_at, row.last_used_at, row.revoked_at
    )


async def safe_credential_call[T](work: Callable[[], Awaitable[T]]) -> T:
    """Include commit, rollback, session close and adapter resource disposal in the boundary.

    Raise outside the except suite so the new error has neither cause nor context.
    Never interpolate the driver error, statement, parameters or URL into diagnostics.
    """
    try:
        return await work()
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("credential_store_failed", extra={"failure_class": type(exc).__name__})
    raise CredentialStoreUnavailable()


async def _run_credential_db[T](
    sessionmaker: async_sessionmaker[AsyncSession], work: Callable[[AsyncSession], Awaitable[T]]
) -> T:
    async def run() -> T:
        async with sessionmaker() as db, db.begin():
            return await work(db)

    return await safe_credential_call(run)


async def require_admitted_owner(
    db: AsyncSession, settings: CollectiveSettings, user_id: str, *, lock: bool = False
) -> User:
    """Exact current configured-project Google UUID admission, never email/metadata matching."""
    if (
        not settings.supabase_url
        or len(settings.token_pepper.get_secret_value()) < _MIN_PEPPER_LENGTH
    ):
        raise ForbiddenRole()
    query = select(User).where(User.id == user_id)
    if lock:
        query = query.with_for_update()
    owner = await db.scalar(query)
    if owner is None or owner.disabled_at is not None:
        raise ForbiddenRole()
    issuer = settings.supabase_url + "/auth/v1"
    identities = await db.scalars(
        select(Identity).where(
            Identity.user_id == user_id, Identity.issuer == issuer, Identity.provider == "google"
        )
    )
    for identity in identities:
        try:
            canonical = str(UUID(identity.subject)) == identity.subject
        except ValueError:
            canonical = False
        if canonical and (
            not settings.allowed_principals
            or f"{issuer}/{identity.subject}" in settings.allowed_principals
        ):
            return owner
    raise ForbiddenRole()


def _is_prefix_conflict(exc: IntegrityError) -> bool:
    original = exc.orig
    if isinstance(original, sqlite3.IntegrityError):
        return original.args == ("UNIQUE constraint failed: ac_api_keys.key_prefix",)
    # asyncpg's adapter exposes SQLSTATE, with the actual constraint on its cause.
    for diagnostic in (original, getattr(original, "__cause__", None)):
        if (
            getattr(diagnostic, "sqlstate", None) == "23505"
            and getattr(diagnostic, "constraint_name", None) == "uq_ac_api_keys_key_prefix"
        ):
            return True
    return False


async def cleanup_api_keys(
    db: AsyncSession, user_id: str, now: datetime, *, settings: CollectiveSettings
) -> None:
    """Called only under admission -> owner locks, within a successful mutation transaction."""
    cutoff = now - timedelta(days=settings.api_key_retention_days)
    revoked = select(ApiKey.id, ApiKey.revoked_at.label("terminal_at")).where(
        ApiKey.user_id == user_id, ApiKey.revoked_at <= cutoff
    )
    expired = select(ApiKey.id, ApiKey.expires_at.label("terminal_at")).where(
        ApiKey.user_id == user_id, ApiKey.expires_at <= cutoff
    )
    candidates = union_all(revoked, expired).subquery()
    ids = (
        select(candidates.c.id)
        .group_by(candidates.c.id)
        .order_by(func.min(candidates.c.terminal_at), candidates.c.id)
        .limit(_CLEANUP_BATCH)
    )
    await db.execute(delete(ApiKey).where(ApiKey.user_id == user_id, ApiKey.id.in_(ids)))


def _audit(db: AsyncSession, user_id: str, key_id: str, action: str) -> None:
    from agents_collective.services.audit_service import AuditAttempt

    AuditAttempt(action, "credential", actor_user=user_id).add(db, action, key_id)


async def issue_api_key(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    user_id: str,
    name: object,
    *,
    expires_in_days: object = ...,
) -> IssuedApiKey:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= _MAX_NAME_LENGTH:
        raise ValidationFailed()
    ttl = settings.api_key_default_ttl_days if expires_in_days is ... else expires_in_days
    if type(ttl) is not int or not 1 <= ttl <= settings.api_key_max_ttl_days:
        raise ValidationFailed()
    label = name.strip()

    async def work(db: AsyncSession) -> IssuedApiKey:
        await _lock_admission(db)
        await require_admitted_owner(db, settings, user_id, lock=True)
        now = utcnow()
        await cleanup_api_keys(db, user_id, now, settings=settings)
        active = (
            await db.scalar(
                select(func.count())
                .select_from(ApiKey)
                .where(
                    ApiKey.user_id == user_id, ApiKey.revoked_at.is_(None), ApiKey.expires_at > now
                )
            )
            or 0
        )
        total = (
            await db.scalar(
                select(func.count()).select_from(ApiKey).where(ApiKey.user_id == user_id)
            )
            or 0
        )
        if active >= settings.api_keys_per_user_max or total >= _RETAINED_CAP:
            raise QuotaExceeded()
        for _ in range(_PREFIX_ATTEMPTS):
            generated = generate_token("ac", pepper=settings.token_pepper.get_secret_value())
            row = ApiKey(
                id=str(uuid4()),
                user_id=user_id,
                name=label,
                key_prefix=generated.key_prefix,
                key_hash=generated.key_hash,
                created_at=now,
                expires_at=now + timedelta(days=ttl),
            )
            try:
                async with db.begin_nested():
                    db.add(row)
                    await db.flush()
            except IntegrityError as exc:
                if not _is_prefix_conflict(exc):
                    raise
            else:
                _audit(db, user_id, row.id, "api_key.created")
                await db.flush()
                return IssuedApiKey(_metadata(row), generated.full_key)
        raise CredentialStoreUnavailable()

    return await _run_credential_db(sessionmaker, work)


async def list_api_keys(
    sessionmaker: async_sessionmaker[AsyncSession], settings: CollectiveSettings, user_id: str
) -> list[KeyMetadata]:
    async def work(db: AsyncSession) -> list[KeyMetadata]:
        await require_admitted_owner(db, settings, user_id)
        rows = await db.scalars(
            select(ApiKey)
            .where(ApiKey.user_id == user_id)
            .order_by(ApiKey.created_at, ApiKey.id)
            .limit(_RETAINED_CAP)
        )
        return [_metadata(row) for row in rows]

    return await _run_credential_db(sessionmaker, work)


async def revoke_api_key(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    user_id: str,
    key_id: str,
) -> None:
    async def work(db: AsyncSession) -> None:
        await _lock_admission(db)
        await require_admitted_owner(db, settings, user_id, lock=True)
        row = await db.scalar(
            select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user_id).with_for_update()
        )
        if row is None or row.revoked_at is not None:
            return
        now = utcnow()
        row.revoked_at = now
        _audit(db, user_id, row.id, "api_key.revoked")
        await db.flush()
        await cleanup_api_keys(db, user_id, now, settings=settings)

    await _run_credential_db(sessionmaker, work)


async def verify_api_key_in_transaction(
    db: AsyncSession, settings: CollectiveSettings, candidate: str
) -> VerifiedApiKey:
    prefix = extract_prefix(candidate, scheme="ac") if len(candidate) <= _MAX_TOKEN_LENGTH else None
    if not prefix:
        raise Unauthorized()
    now = utcnow()
    row = await db.scalar(
        select(ApiKey).where(ApiKey.key_prefix == prefix).execution_options(populate_existing=True)
    )
    if row is None or not verify_token(
        candidate, stored_hash=row.key_hash, pepper=settings.token_pepper.get_secret_value()
    ):
        raise Unauthorized()
    if row.revoked_at is not None or now >= row.expires_at:
        raise Unauthorized()
    try:
        await require_admitted_owner(db, settings, row.user_id)
    except ForbiddenRole:
        raise Unauthorized() from None
    principal = VerifiedApiKey(row.user_id, row.id, row.name)
    await db.execute(
        update(ApiKey)
        .where(
            ApiKey.id == row.id,
            ApiKey.revoked_at.is_(None),
            ApiKey.expires_at > now,
            (
                ApiKey.last_used_at.is_(None)
                | (ApiKey.last_used_at <= now - timedelta(seconds=_LAST_USE_SECONDS))
            ),
        )
        .values(last_used_at=now)
    )
    return principal


async def verify_api_key(
    sessionmaker: async_sessionmaker[AsyncSession], settings: CollectiveSettings, candidate: str
) -> VerifiedApiKey:
    async def work(db: AsyncSession) -> VerifiedApiKey:
        return await verify_api_key_in_transaction(db, settings, candidate)

    return await _run_credential_db(sessionmaker, work)
