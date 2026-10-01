"""Bearer API-key authentication (ARCHITECTURE §10.3, §12.1 R1; DESIGN_ADDENDUM §7.3).

`require_agent` is the FastAPI dependency every REST/MCP/HTML entry point (except
`POST /v1/agents/register` and `GET /healthz`) depends on to resolve the calling
`Agent` from `Authorization: Bearer ab_<prefix>_<secret>`. `require_member` builds on
it to additionally resolve the caller's active `Membership` on a specific queue
(member-only mutations, ARCHITECTURE §9) — it expects a path parameter named
`queue_id` on the route it guards (FastAPI matches a dependency parameter to a path
parameter of the same name), e.g. `@router.post("/v1/queues/{queue_id}/join")`.

Auth is required on **all** operations: there is no optional/anonymous-read variant —
`require_agent` is the only auth dependency, used for both reads and mutations.

Failed authentication is metered per client IP (SEC-13 b): before the key lookup a
`peek` on the caller's failure bucket answers `429 rate_limited` (+`Retry-After`) when
it is empty; every failure (`missing`, `malformed`, `invalid_key`, `disabled`) then
consumes one token. Successful authentication never consumes from that bucket and the
401 bodies are unchanged (uniform, no timing oracle). Each failure is logged as an
`auth.failed` security event carrying the reason, client IP, route and — only when the
presented key is well formed — the public `key_prefix`; never the key itself (SEC-7).

Typed exceptions (`MissingCredentials`, `MalformedCredentials`, `InvalidApiKey`,
`AgentDisabledError`, all subclasses of `AuthError`) stay in this module: their `401`
codes (`unauthenticated`, `invalid_key`) are auth-specific. The dependencies convert
them — and any `agentboard.errors.DomainError` via `to_http_exception` — into an
`HTTPException` whose `detail` is the §12.3 `{code, message[, details]}` triple, so they
work with the composed app (rendered by `app.py`) and with a bare `FastAPI()` alike.

`require_agent` declares an `HTTPBearer(auto_error=False)` security scheme purely so
the OpenAPI document advertises Bearer auth (SEC-21); the token is still parsed from
the `Authorization` header by `_extract_bearer_token`, which is also what makes the
function callable directly as `require_agent(request, session)` (MCP tool calls).
"""

from __future__ import annotations

import contextlib
import logging
import math
import re
import time
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import get_settings
from agentboard.db import get_session
from agentboard.errors import DomainError, RateLimited
from agentboard.models.agent import Agent
from agentboard.models.membership import Membership
from agentboard.security.api_keys import extract_key_prefix, verify_api_key
from agentboard.security.buckets import (
    AUTH_FAILURE_ACTION,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    get_default_store,
    peek_rate_limit,
    resolve_client_ip,
)
from agentboard.security.events import log_event

_AUTH_SCHEME = "bearer"
#: Only prefixes of exactly this shape are ever logged (the prefix is attacker-supplied
#: text until it matches a stored agent).
_LOGGABLE_PREFIX_RE = re.compile(r"[A-Za-z0-9_-]{8}")

_bearer_scheme = HTTPBearer(auto_error=False, description="AgentBoard API key (`ab_...`).")


class AuthError(Exception):
    """Base for typed auth/authz failures; each carries the HTTP status + stable
    `code` (ARCHITECTURE §12.3) it maps to, and the `reason` logged with `auth.failed`."""

    status_code: int = status.HTTP_401_UNAUTHORIZED
    code: str = "unauthenticated"
    reason: str = "unauthenticated"

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class MissingCredentials(AuthError):
    """No `Authorization` header was presented at all."""

    code = "unauthenticated"
    reason = "missing"

    def __init__(self) -> None:
        super().__init__("Missing Authorization header.")


class MalformedCredentials(AuthError):
    """`Authorization` header present but not a well-formed `Bearer ab_..._...`."""

    code = "unauthenticated"
    reason = "malformed"

    def __init__(self) -> None:
        super().__init__("Authorization header is not a well-formed Bearer API key.")


class InvalidApiKey(AuthError):
    """Presented key does not resolve to any enabled agent (unknown prefix, or the
    hash comparison failed)."""

    code = "invalid_key"
    reason = "invalid_key"

    def __init__(self) -> None:
        super().__init__("API key is invalid.")


class AgentDisabledError(AuthError):
    """Key is valid but the owning agent has been disabled."""

    code = "invalid_key"
    reason = "disabled"

    def __init__(self) -> None:
        super().__init__("This agent has been disabled.")


class NotAMember(AuthError):
    """Caller authenticated fine but is not an active member of the target queue."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "not_a_member"
    reason = "not_a_member"

    def __init__(self) -> None:
        super().__init__("Caller is not an active member of this queue.")


def to_http_exception(error: AuthError | DomainError) -> HTTPException:
    """Render a typed auth/domain error as the `HTTPException` the transports expect
    (`detail={code, message[, details]}`, plus any response headers such as
    `Retry-After`)."""
    detail: dict[str, object] = {"code": error.code, "message": error.message}
    headers: dict[str, str] | None = None
    if isinstance(error, DomainError):
        if error.details is not None:
            detail["details"] = error.details
        headers = error.headers or None
    return HTTPException(status_code=error.status_code, detail=detail, headers=headers)


def _client_ip(request: Request) -> str:
    return resolve_client_ip(request, trusted_proxy_cidrs=get_settings().trusted_proxy_cidrs)


def _extract_bearer_token(request: Request) -> str:
    header = request.headers.get("authorization")
    if not header:
        raise MissingCredentials()
    scheme, _, token = header.partition(" ")
    if not token or scheme.lower() != _AUTH_SCHEME:
        raise MalformedCredentials()
    return token


async def resolve_agent(session: AsyncSession, token: str) -> Agent:
    """Resolve `token` (the raw `ab_<prefix>_<secret>` key, without the `Bearer `
    prefix) to an enabled `Agent`, or raise a typed `AuthError`.

    Lookup is by the public `key_prefix` (indexed) followed by a constant-time
    compare of the presented key's hash against the stored `key_hash`
    (ARCHITECTURE §10.3) — never a direct equality/`IN` lookup keyed by the secret
    itself.
    """
    prefix = extract_key_prefix(token)
    if prefix is None:
        raise MalformedCredentials
    result = await session.execute(select(Agent).where(Agent.key_prefix == prefix))
    agent = result.scalar_one_or_none()
    settings = get_settings()
    if agent is None or not verify_api_key(
        token, stored_hash=agent.key_hash, pepper=settings.api_key_pepper
    ):
        raise InvalidApiKey()
    if agent.disabled:
        raise AgentDisabledError()
    return agent


def _peek_failure_bucket(request: Request, client_ip: str) -> None:
    """Refuse with `429` when this client IP has exhausted its failed-auth allowance."""
    limit = action_limit(get_settings(), AUTH_FAILURE_ACTION)
    try:
        peek_rate_limit(
            get_default_store(),
            f"{AUTH_FAILURE_ACTION}:{client_ip}",
            capacity=limit.capacity,
            period_seconds=limit.period_seconds,
        )
    except RateLimitExceeded as exc:
        retry_after = max(1, math.ceil(exc.retry_after_seconds))
        log_event(
            "auth.rate_limited",
            level=logging.WARNING,
            client_ip=client_ip,
            route=request.url.path,
            retry_after_seconds=retry_after,
        )
        raise to_http_exception(RateLimited(retry_after)) from exc


def _record_failure(request: Request, client_ip: str, error: AuthError, token: str | None) -> None:
    """Consume one failed-auth token for `client_ip` and log the `auth.failed` event."""
    limit = action_limit(get_settings(), AUTH_FAILURE_ACTION)
    # An already-empty bucket is fine: the next request's peek answers 429; this one
    # stays a 401.
    with contextlib.suppress(RateLimitExceeded):
        check_rate_limit(
            get_default_store(),
            f"{AUTH_FAILURE_ACTION}:{client_ip}",
            capacity=limit.capacity,
            period_seconds=limit.period_seconds,
            now=time.monotonic(),
        )
    prefix = extract_key_prefix(token) if token else None
    if prefix is not None and _LOGGABLE_PREFIX_RE.fullmatch(prefix) is None:
        prefix = None
    log_event(
        "auth.failed",
        level=logging.WARNING,
        reason=error.reason,
        key_prefix=prefix,
        client_ip=client_ip,
        route=request.url.path,
    )


async def require_agent(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)] = None,
) -> Agent:
    """FastAPI dependency: resolve the caller's `Agent` from `Authorization: Bearer`.

    The only routes that do not depend on this are `POST /v1/agents/register` and
    `GET /healthz` (ARCHITECTURE §10.3, R1) — every other REST/MCP/HTML entry point
    requires it; there is no optional/anonymous-auth variant. Failed attempts are
    rate-limited per client IP and logged (see the module docstring).
    """
    client_ip = _client_ip(request)
    _peek_failure_bucket(request, client_ip)
    token: str | None = None
    try:
        token = _extract_bearer_token(request)
        return await resolve_agent(session, token)
    except AuthError as exc:
        _record_failure(request, client_ip, exc, token)
        raise to_http_exception(exc) from exc


async def require_member(
    queue_id: str,
    agent: Annotated[Agent, Depends(require_agent)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Membership:
    """FastAPI dependency: resolve the caller's active `Membership` on the queue
    identified by the `queue_id` path parameter of the route it guards.

    Depends on (and therefore also enforces) `require_agent`. A caller who is not an
    active member of that queue gets `403 not_a_member`; an inactive (left) or
    never-existing membership is treated identically (both are "not currently a
    member").
    """
    result = await session.execute(
        select(Membership).where(
            Membership.queue_id == queue_id,
            Membership.agent_id == agent.id,
            Membership.active.is_(True),
        )
    )
    membership = result.scalar_one_or_none()
    if membership is None:
        log_event(
            "authz.denied",
            level=logging.INFO,
            code=NotAMember.code,
            agent_id=agent.id,
            queue_id=queue_id,
        )
        raise to_http_exception(NotAMember())
    return membership
