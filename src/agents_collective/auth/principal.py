"""Bearer-only local API identity. Browser and upstream credentials never substitute."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote_plus

from fastapi import Request
from mcp.server.auth.provider import AccessToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.api_keys import require_admitted_owner, verify_api_key
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.errors import RateLimited, TokenInQuery, Unauthorized, WorkspaceNotFound
from agents_collective.models import Agent, User
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.tokens import CREDENTIAL_QUERY_NAMES
from agents_collective.services.authz import AgentActor

_MAX_AUTHORIZATION_LENGTH = 256
_AUTHORIZATION_PARTS = 2


@dataclass(frozen=True, slots=True)
class ApiPrincipal:
    user_id: str
    credential_id: str
    credential_name: str
    permissions: tuple[str, ...] = ("identity:read",)


def reject_query_credentials(request: Request) -> None:
    raw = request.scope.get("query_string", b"").decode("latin-1")
    for item in raw.split("&"):
        name = unquote_plus(item.partition("=")[0]).casefold()
        if name in CREDENTIAL_QUERY_NAMES:
            raise TokenInQuery()


async def principal_from_request(request: Request) -> ApiPrincipal:
    reject_query_credentials(request)
    settings = request.app.state.settings
    limiter = request.app.state.api_limiter
    try:
        limiter.check_api_auth(request, settings)
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    values = request.headers.getlist("authorization")
    value = values[0] if len(values) == 1 else ""
    parts = value.split(" ")
    if (
        len(value) > _MAX_AUTHORIZATION_LENGTH
        or len(parts) != _AUTHORIZATION_PARTS
        or parts[0].lower() != "bearer"
        or not parts[1]
    ):
        error = Unauthorized()
        error.headers["WWW-Authenticate"] = "Bearer"
        raise error
    try:
        verified = await verify_api_key(request.app.state.sessionmaker, settings, parts[1])
    except Unauthorized:
        error = Unauthorized()
        error.headers["WWW-Authenticate"] = "Bearer"
        raise error from None
    try:
        limiter.check_api_read(verified.credential_id, settings)
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    return ApiPrincipal(verified.user_id, verified.credential_id, verified.credential_name)


async def resolve_active_owned_agent(
    db: AsyncSession, store: OAuthTokenStore, token: AccessToken | None
) -> tuple[Agent | None, str]:
    """SDK context is a locator; only a second store check after the owner lock authorizes."""
    if token is None or not token.subject:
        raise Unauthorized()
    await db.scalar(
        select(User)
        .where(User.id == token.subject)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    fresh = await store.load_access_in_transaction(db, token.token)
    if (
        fresh is None
        or fresh.subject != token.subject
        or fresh.client_id != token.client_id
        or fresh.resource != token.resource
        or fresh.scopes != token.scopes
        or fresh.claims != token.claims
        or not fresh.claims
    ):
        raise Unauthorized()
    await require_admitted_owner(db, store.settings, fresh.subject or "")
    family_id = fresh.claims.get("family_id")
    if not isinstance(family_id, str):
        raise Unauthorized()
    agent = await db.scalar(
        select(Agent)
        .where(
            Agent.user_id == fresh.subject,
            Agent.oauth_family_id == family_id,
            Agent.disabled_at.is_(None),
        )
        .execution_options(populate_existing=True)
    )
    return agent, family_id


async def principal_from_access_token(
    db: AsyncSession, store: OAuthTokenStore, token: AccessToken | None
) -> AgentActor:
    agent, family_id = await resolve_active_owned_agent(db, store, token)
    if agent is None:
        raise WorkspaceNotFound()
    return AgentActor(agent.user_id, agent.id, family_id)
