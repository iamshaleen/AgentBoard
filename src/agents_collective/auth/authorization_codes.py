"""Caller-owned code redemption transaction; no HTTP exchange or token stub.

The caller must insert all future credentials in this SAME transaction, commit
and close before returning plaintext. The helpers never commit or open sessions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass

from mcp.server.auth.provider import TokenError
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import AnyUrl
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.authorization import _canonical_256, _stored_client
from agents_collective.auth.sessions import _lock_admission
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.models import (
    ConsoleSession,
    Identity,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthConsent,
    User,
)
from agents_collective.security.tokens import hash_token

_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}\Z")


@dataclass(frozen=True, slots=True)
class AuthorizationCodeBinding:
    code_id: str
    consent_id: str
    owner_user_id: str
    client_id: str
    resource: str
    scopes: tuple[str, ...]


def _invalid() -> TokenError:
    return TokenError("invalid_grant", "Invalid authorization grant.")


async def load_authorization_code_in_transaction(
    db: AsyncSession,
    settings: CollectiveSettings,
    *,
    code: str,
    client: OAuthClientInformationFull,
    resource: str,
    redirect_uri: str | None,
    scopes: tuple[str, ...],
    code_verifier: str,
) -> AuthorizationCodeBinding:
    """Revalidate immutable binding and current admission under ordered locks."""
    if (
        not db.in_transaction()
        or not _canonical_256(code)
        or not _VERIFIER.fullmatch(code_verifier)
    ):
        raise _invalid()
    await _lock_admission(db)
    current_client = await _stored_client(
        db,
        await db.scalar(
            select(OAuthClient).where(OAuthClient.client_id == client.client_id).with_for_update()
        ),
    )
    if current_client is None:
        raise _invalid()
    row = await db.scalar(
        select(OAuthAuthorizationCode)
        .where(
            OAuthAuthorizationCode.code_hash
            == hash_token(code, pepper=settings.token_pepper.get_secret_value())
        )
        .with_for_update()
    )
    if row is None:
        raise _invalid()
    consent = await db.scalar(
        select(OAuthConsent).where(OAuthConsent.id == row.consent_id).with_for_update()
    )
    session = await db.scalar(
        select(ConsoleSession).where(ConsoleSession.id == row.console_session_id).with_for_update()
    )
    owner = await db.scalar(select(User).where(User.id == row.owner_user_id).with_for_update())
    identities = (
        await db.scalars(select(Identity).where(Identity.user_id == row.owner_user_id))
    ).all()
    now = utcnow()
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    if (
        row.client_id != current_client.client_id
        or row.resource != resource
        or resource != settings.public_base_url + "/mcp"
        or row.scope != "collective"
        or scopes != ("collective",)
        or not _canonical_256(row.code_challenge)
        or not hmac.compare_digest(row.code_challenge, challenge)
        or (redirect_uri is None and row.redirect_uri_provided_explicitly)
        or (redirect_uri is not None and redirect_uri != row.redirect_uri)
        or row.expires_at <= now
        or row.consumed_at is not None
        or consent is None
        or consent.lifecycle != "issued"
        or consent.revoked_at is not None
        or consent.activated_at is not None
        or consent.issuance_expires_at <= now
        or consent.owner_user_id != row.owner_user_id
        or consent.client_id != row.client_id
        or consent.resource != row.resource
        or consent.scope != row.scope
        or consent.console_session_id != row.console_session_id
        or consent.originating_session_id != row.console_session_id
        or session is None
        or session.user_id != row.owner_user_id
        or session.revoked_at is not None
        or session.expires_at <= now
        or owner is None
        or owner.disabled_at is not None
        or not identities
        or (
            settings.allowed_principals
            and not any(
                f"{i.issuer}/{i.subject}" in settings.allowed_principals for i in identities
            )
        )
    ):
        raise _invalid()
    try:
        selected = current_client.validate_redirect_uri(
            AnyUrl(row.redirect_uri) if row.redirect_uri_provided_explicitly else None
        )
        if str(selected) != row.redirect_uri:
            raise _invalid()
    except ValueError:
        raise _invalid() from None
    return AuthorizationCodeBinding(
        row.id, row.consent_id, row.owner_user_id, row.client_id, row.resource, ("collective",)
    )


async def consume_authorization_code_in_transaction(
    db: AsyncSession,
    settings: CollectiveSettings,
    *,
    code: str,
    client: OAuthClientInformationFull,
    resource: str,
    redirect_uri: str | None,
    scopes: tuple[str, ...],
    code_verifier: str,
) -> AuthorizationCodeBinding:
    binding = await load_authorization_code_in_transaction(
        db,
        settings,
        code=code,
        client=client,
        resource=resource,
        redirect_uri=redirect_uri,
        scopes=scopes,
        code_verifier=code_verifier,
    )
    now = utcnow()
    consumed = await db.execute(
        update(OAuthAuthorizationCode)
        .where(
            OAuthAuthorizationCode.id == binding.code_id,
            OAuthAuthorizationCode.consumed_at.is_(None),
            OAuthAuthorizationCode.expires_at > now,
        )
        .values(consumed_at=now)
    )
    activated = await db.execute(
        update(OAuthConsent)
        .where(
            OAuthConsent.id == binding.consent_id,
            OAuthConsent.lifecycle == "issued",
            OAuthConsent.activated_at.is_(None),
            OAuthConsent.revoked_at.is_(None),
            OAuthConsent.issuance_expires_at > now,
        )
        .values(lifecycle="active", activated_at=now)
    )
    if consumed.rowcount != 1 or activated.rowcount != 1:  # type: ignore[attr-defined]
        # Caller must roll back on any exception; a savepoint is unnecessary because
        # the outer transaction owns all credential insertions and their rollback.
        raise _invalid()
    return binding
