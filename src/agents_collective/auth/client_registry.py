"""Public-client registry owning commit, cleanup and safe failure boundaries."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from mcp.server.auth.provider import RegistrationError
from mcp.shared.auth import OAuthClientInformationFull
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.authorization import OAuthAuthorizationRequests, _stored_client
from agents_collective.auth.client_info import (
    _valid_client_id,
    collective_client,
    validate_registration_client,
)
from agents_collective.auth.oauth_clients import client_from_row, client_to_row
from agents_collective.auth.sessions import _lock_admission
from agents_collective.db import utcnow
from agents_collective.models.oauth import (
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthClientActivity,
    OAuthConsent,
    OAuthPendingAuthorization,
    OAuthTokenFamily,
)
from agents_collective.services.audit_service import AuditAttempt

_ACTIVE_CAP = 10000
_RETAINED_CAP = 20000


class OAuthClientStoreUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("OAuth client store unavailable.")


def _duplicate_client_id(error: IntegrityError) -> bool:
    original = error.orig
    if original is None:
        return False
    if isinstance(original, sqlite3.IntegrityError):
        return (
            getattr(original, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY
            and str(original) == "UNIQUE constraint failed: ac_oauth_clients.client_id"
        )
    # asyncpg's SQLAlchemy wrapper carries constraint diagnostics on its cause.
    for candidate in (original, original.__cause__):
        if (
            getattr(candidate, "sqlstate", None) == "23505"
            and getattr(candidate, "constraint_name", None) == "pk_ac_oauth_clients"
        ):
            return True
    return False


class OAuthClientRegistry:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        validate_registration_client(client_info)
        row = client_to_row(client_info)
        duplicate = False
        failed = False
        try:
            async with self._sessionmaker() as session, session.begin():
                await _lock_admission(session)
                now = utcnow()
                await OAuthAuthorizationRequests.sweep_expired_pending_in_transaction(session, now)
                await self.sweep_in_transaction(session, now)
                missing = await session.scalar(
                    select(OAuthClient.client_id)
                    .where(
                        ~exists(
                            select(OAuthClientActivity.client_id).where(
                                OAuthClientActivity.client_id == OAuthClient.client_id
                            )
                        )
                    )
                    .limit(1)
                )
                if missing is not None:
                    raise OAuthClientStoreUnavailable()
                active = await session.scalar(
                    select(func.count())
                    .select_from(OAuthClient)
                    .join(OAuthClientActivity)
                    .where(OAuthClientActivity.idle_expires_at > now)
                )
                total = await session.scalar(select(func.count()).select_from(OAuthClient))
                if (active or 0) >= _ACTIVE_CAP or (total or 0) >= _RETAINED_CAP:
                    raise OAuthClientStoreUnavailable()
                row.created_at = now
                session.add(row)
                await session.flush()
                session.add(
                    OAuthClientActivity(
                        client_id=row.client_id,
                        created_at=now,
                        last_token_issued_at=None,
                        idle_expires_at=now + timedelta(days=30),
                    )
                )
                AuditAttempt("oauth.register", "rest").success(session)
                await session.flush()
        except IntegrityError as error:
            duplicate = _duplicate_client_id(error)
            failed = True
        except (SQLAlchemyError, OSError):
            failed = True
        if duplicate:
            raise RegistrationError("invalid_client_metadata", "Invalid OAuth client metadata.")
        if failed:
            raise OAuthClientStoreUnavailable()

    @staticmethod
    async def sweep_in_transaction(db: AsyncSession, now: datetime, limit: int = 50) -> int:
        """Admission held. Exclude every FK owner BEFORE the bounded ordered selection."""
        query = (
            select(OAuthClient)
            .join(OAuthClientActivity)
            .where(OAuthClientActivity.idle_expires_at <= now)
        )
        for owner in (
            OAuthPendingAuthorization,
            OAuthAuthorizationCode,
            OAuthConsent,
            OAuthTokenFamily,
        ):
            query = query.where(
                ~exists(select(owner.client_id).where(owner.client_id == OAuthClient.client_id))
            )
        rows = (
            await db.scalars(
                query.order_by(OAuthClientActivity.idle_expires_at, OAuthClient.client_id)
                .limit(min(limit, 50))
                .with_for_update(of=OAuthClient)
            )
        ).all()
        for row in rows:
            await db.delete(row)
        return len(rows)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return await self._get_client(client_id, retained=False)

    async def get_retained_client_for_revocation(
        self, client_id: str
    ) -> OAuthClientInformationFull | None:
        return await self._get_client(client_id, retained=True)

    async def _get_client(
        self, client_id: str, *, retained: bool
    ) -> OAuthClientInformationFull | None:
        if not _valid_client_id(client_id):
            return None
        failed = False
        client: OAuthClientInformationFull | None = None
        try:
            async with self._sessionmaker() as session, session.begin():
                row = await session.get(OAuthClient, client_id)
                if retained and row is not None:
                    try:
                        client = collective_client(client_from_row(row))
                    except (ValueError, RegistrationError):
                        client = None
                elif not retained:
                    client = await _stored_client(session, row)
        except (SQLAlchemyError, OSError):
            failed = True
        if failed:
            raise OAuthClientStoreUnavailable()
        return client
