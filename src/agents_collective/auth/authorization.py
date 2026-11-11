"""Unmounted, anonymous OAuth request binding; never consent, identity or token issuance.

The SDK has already normalized URLs and collapsed repeated raw parameters. A future
public route must review those raw boundaries, browser/CSRF binding, admission and
physical retention. TTL here is logical validity, not a deletion deadline.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import secrets
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from mcp.server.auth.provider import AuthorizationParams, AuthorizeError, RegistrationError
from mcp.shared.auth import InvalidRedirectUriError, InvalidScopeError, OAuthClientInformationFull
from pydantic import AnyUrl
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.client_info import _valid_client_id, collective_client
from agents_collective.auth.oauth_clients import client_from_row
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.models import (
    AuthAdmission,
    OAuthClient,
    OAuthClientActivity,
    OAuthPendingAuthorization,
)
from agents_collective.services.audit_service import AuditAttempt

_PENDING_TTL = 300
_CLIENT_CAP = 20
_GLOBAL_CAP = 1000
_CLEANUP_BUDGET = 50
_STATE_BYTES = 2048
_CAPABILITY_LENGTH = 43
_CAPABILITY_BYTES = 32


@dataclass(frozen=True, slots=True, repr=False)
class BoundAuthorizationRequest:
    client_id: str
    redirect_uri: str
    redirect_uri_provided_explicitly: bool
    resource: str
    scopes: tuple[str, ...]
    code_challenge: str
    state: str | None
    code_challenge_method: str = "S256"


@dataclass(frozen=True, slots=True, repr=False)
class PendingAuthorization:
    handle: str
    request: BoundAuthorizationRequest
    expires_at: datetime


class OAuthAuthorizationStoreUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("OAuth authorization store unavailable.")


def _canonical_256(value: object) -> bool:
    if type(value) is not str or len(value) != _CAPABILITY_LENGTH:
        return False
    try:
        raw = base64.b64decode(value + "=", altchars=b"-_", validate=True)
        return (
            len(raw) == _CAPABILITY_BYTES
            and base64.urlsafe_b64encode(raw).decode().rstrip("=") == value
        )
    except (ValueError, binascii.Error):
        return False


def validate_authorization_request(
    client: OAuthClientInformationFull,
    params: AuthorizationParams,
    settings: CollectiveSettings,
) -> BoundAuthorizationRequest:
    """Copy strict current SDK field shapes; no claim about pre-parsing raw types.

    Challenge shape is opaque. Verifier proof belongs to a future code exchange;
    AuthorizationParams has no method field (the handler enforces/defaults S256).
    """
    scope_error = False
    try:
        policy = collective_client(client)
        # Validate shapes BEFORE any model parsing/coercion of bypassed instances.
        state, resource, challenge = params.state, params.resource, params.code_challenge
        scopes, redirect = params.scopes, params.redirect_uri
        explicit = params.redirect_uri_provided_explicitly
        if (
            type(explicit) is not bool
            or not isinstance(redirect, AnyUrl)
            or (state is not None and type(state) is not str)
            or (resource is not None and type(resource) is not str)
            or not _canonical_256(challenge)
        ):
            raise ValueError
        if scopes is not None and (
            type(scopes) is not list
            or any(type(scope) is not str for scope in scopes)
            or scopes != ["collective"]
        ):
            scope_error = True
            raise ValueError
        if state is not None and (
            len(state.encode("utf-8")) > _STATE_BYTES
            or any(unicodedata.category(char) == "Cc" for char in state)
        ):
            raise ValueError
        selected = policy.validate_redirect_uri(redirect if explicit else None)
        if str(selected) != str(redirect):
            raise ValueError
        expected_resource = settings.public_base_url + "/mcp"
        if resource is not None and resource != expected_resource:
            raise ValueError
        return BoundAuthorizationRequest(
            client_id=policy.client_id,
            redirect_uri=str(selected),
            redirect_uri_provided_explicitly=explicit,
            resource=expected_resource,
            scopes=("collective",),
            code_challenge=challenge,
            state=state,
        )
    except (
        ValueError,
        TypeError,
        AttributeError,
        RegistrationError,
        InvalidRedirectUriError,
        InvalidScopeError,
    ):
        pass
    if scope_error:
        raise AuthorizeError("invalid_scope", "Invalid OAuth scope.")
    raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")


async def _stored_client(
    db: AsyncSession, row: OAuthClient | None
) -> OAuthClientInformationFull | None:
    activity = await db.get(OAuthClientActivity, row.client_id) if row is not None else None
    if (
        row is not None
        and activity is not None
        and activity.created_at == row.created_at
        and activity.idle_expires_at > utcnow()
    ):
        try:
            return collective_client(client_from_row(row))
        except (ValueError, RegistrationError):
            pass
    return None


class OAuthAuthorizationRequests:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], settings: CollectiveSettings
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings

    async def create(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> PendingAuthorization:
        # The supplied object is an id reference only; never trust its metadata.
        client_id = client.client_id
        if not _valid_client_id(client_id):
            raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
        failed = False
        result = None
        now = utcnow()
        try:
            async with self._sessionmaker() as session, session.begin():
                admission = await session.scalar(
                    select(AuthAdmission).where(AuthAdmission.id == 1).with_for_update()
                )
                if admission is None:
                    raise SQLAlchemyError("Missing admission singleton")
                row = await session.scalar(
                    select(OAuthClient).where(OAuthClient.client_id == client_id).with_for_update()
                )
                authoritative = await _stored_client(session, row)
                if authoritative is None or authoritative.client_id != client_id:
                    raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
                bound = validate_authorization_request(authoritative, params, self._settings)
                removed = await self._cleanup(session, now, client_id, _CLIENT_CAP)
                await self._cleanup(session, now, None, _CLEANUP_BUDGET - removed)
                total = await session.scalar(
                    select(func.count()).select_from(OAuthPendingAuthorization)
                )
                per_client = await session.scalar(
                    select(func.count())
                    .select_from(OAuthPendingAuthorization)
                    .where(OAuthPendingAuthorization.client_id == client_id)
                )
                if (total or 0) >= _GLOBAL_CAP or (per_client or 0) >= _CLIENT_CAP:
                    raise AuthorizeError("invalid_request", "OAuth pending request limit reached.")
                handle = secrets.token_urlsafe(_CAPABILITY_BYTES)
                expires = now + timedelta(seconds=_PENDING_TTL)
                session.add(
                    OAuthPendingAuthorization(
                        id=str(uuid4()),
                        handle_hash=_hash(handle),
                        client_id=bound.client_id,
                        redirect_uri=bound.redirect_uri,
                        redirect_uri_provided_explicitly=bound.redirect_uri_provided_explicitly,
                        resource=bound.resource,
                        scope="collective",
                        code_challenge=bound.code_challenge,
                        state=bound.state,
                        created_at=now,
                        expires_at=expires,
                    )
                )
                AuditAttempt("oauth.authorize", "rest").success(session)
                result = PendingAuthorization(handle, bound, expires)
        except (SQLAlchemyError, OSError):
            failed = True
        # Includes transaction exit (commit/rollback) AND session close. No capability
        # is returned until both have succeeded; raw DB exceptions never escape/chained.
        if failed or result is None:
            raise OAuthAuthorizationStoreUnavailable()
        return result

    @staticmethod
    async def sweep_expired_pending_in_transaction(
        db: AsyncSession, now: datetime, limit: int = 50
    ) -> int:
        """Caller owns the transaction and admission lock; pending ownership only."""
        return await OAuthAuthorizationRequests._cleanup(db, now, None, min(limit, 50))

    @staticmethod
    async def _cleanup(
        session: AsyncSession, now: datetime, client_id: str | None, limit: int
    ) -> int:
        query = select(OAuthPendingAuthorization.id).where(
            OAuthPendingAuthorization.expires_at <= now
        )
        if client_id is not None:
            query = query.where(OAuthPendingAuthorization.client_id == client_id)
        ids = list(
            (
                await session.scalars(
                    query.order_by(
                        OAuthPendingAuthorization.expires_at, OAuthPendingAuthorization.id
                    ).limit(limit)
                )
            ).all()
        )
        if ids:
            await session.execute(
                delete(OAuthPendingAuthorization).where(OAuthPendingAuthorization.id.in_(ids))
            )
        return len(ids)

    async def load(self, handle: str) -> BoundAuthorizationRequest | None:
        if not _canonical_256(handle):
            return None
        now = utcnow()
        failed = False
        bound = None
        try:
            async with self._sessionmaker() as session, session.begin():
                row = await session.scalar(
                    select(OAuthPendingAuthorization).where(
                        OAuthPendingAuthorization.handle_hash == _hash(handle),
                        OAuthPendingAuthorization.expires_at > now,
                    )
                )
                if row is not None:
                    client = await _stored_client(
                        session, await session.get(OAuthClient, row.client_id)
                    )
                    if client is not None:
                        bound = self._restore(client, row)
        except (SQLAlchemyError, OSError):
            failed = True
        if failed:
            raise OAuthAuthorizationStoreUnavailable()
        return bound

    def _restore(
        self, client: OAuthClientInformationFull, row: OAuthPendingAuthorization
    ) -> BoundAuthorizationRequest | None:
        try:
            if (
                row.scope != "collective"
                or row.expires_at <= row.created_at
                or type(row.redirect_uri) is not str
                or type(row.resource) is not str
            ):
                return None
            # model_construct avoids quietly coercing corrupt stored fields before validation.
            params = AuthorizationParams.model_construct(
                redirect_uri=AnyUrl(row.redirect_uri),
                redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
                resource=row.resource,
                scopes=[row.scope],
                code_challenge=row.code_challenge,
                state=row.state,
            )
            if str(params.redirect_uri) != row.redirect_uri:
                return None
            return validate_authorization_request(client, params, self._settings)
        except (ValueError, AuthorizeError):
            pass
        return None

    async def discard(self, handle: str) -> None:
        if not _canonical_256(handle):
            return
        failed = False
        try:
            async with self._sessionmaker() as session, session.begin():
                await session.execute(
                    delete(OAuthPendingAuthorization).where(
                        OAuthPendingAuthorization.handle_hash == _hash(handle)
                    )
                )
        except (SQLAlchemyError, OSError):
            failed = True
        if failed:
            raise OAuthAuthorizationStoreUnavailable()


def _hash(handle: str) -> str:
    return hashlib.sha256(handle.encode("ascii")).hexdigest()
