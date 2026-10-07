"""Bearer authentication: API key -> user (+ agent), console session token -> user
(ARCHITECTURE §10.3, §12.1 R1; DESIGN_ADDENDUM §7.3, §18.1.3).

Two credentials, one `Authorization: Bearer` header:

* an **API key** `ab_<prefix>_<secret>` resolves to the **user** (`users.key_prefix` + a
  constant-time hash compare). The calling **agent** is named by the optional header
  `X-AgentBoard-Agent` (default: the user's `default` agent); an unknown valid name is created on
  first use (`security.identity`). A disabled user is `401 invalid_key` (reason `disabled`); a
  disabled agent `403 agent_disabled`.
* a **console session token** `abs_<prefix>_<secret>` (`console_sessions`) resolves to the user
  with `agent = None`. It expires at `expires_at` or after `SESSION_IDLE_SECONDS` without use and
  is revoked by logout, a password change or a user disable.

What each credential may do is one rule, enforced here (`AuthMode`) and exercised over the whole
route table by a test: sessions are accepted on reads and the account routes (`ANY`/`SESSION`),
refused with `403 session_not_allowed` on every board mutation and on `/mcp` (`KEY`), and answered
`401` on the HTML pages (`HTML`); the session-only account routes answer an API key with
`403 session_required`.

Dependencies (all return a `Principal`): `require_principal` (key or session; reads),
`require_agent` (key only, agent non-null; every mutation and every MCP tool),
`require_session` (session only), `require_html_agent` (key only; a session is a plain `401`).
`require_member` / `require_member_read` resolve the caller's active membership on the route's
`queue_id`; the mutation variant also enforces the holder rule (D-2, `409
membership_held_by_other_agent`).

Failed authentication is metered per client IP (SEC-13 b): before the lookup a `peek` on the
caller's failure bucket answers `429 rate_limited` (+`Retry-After`) when it is empty; every
failure (`missing`, `malformed`, `invalid_key`, `disabled`) then consumes one token. Successful
authentication never consumes from that bucket and the 401 bodies are unchanged (uniform, no
timing oracle). Each failure is logged as an `auth.failed` security event carrying the reason,
client IP, route and — only when the presented credential is well formed — its public prefix;
never the credential itself (SEC-7).

Typed exceptions (`MissingCredentials`, `MalformedCredentials`, `InvalidApiKey`,
`UserDisabledError`, all subclasses of `AuthError`) stay in this module: their `401` codes
(`unauthenticated`, `invalid_key`) are auth-specific. The dependencies convert them — and any
`agentboard.errors.DomainError` via `to_http_exception` — into an `HTTPException` whose `detail` is
the §12.3 `{code, message[, details]}` triple, so they work with the composed app (rendered by
`app.py`) and with a bare `FastAPI()` alike.

`require_agent` declares an `HTTPBearer(auto_error=False)` security scheme purely so the OpenAPI
document advertises Bearer auth (SEC-21); the token is still parsed from the `Authorization`
header by `_extract_bearer_token`, which is also what makes the function callable directly as
`require_agent(request, session)` (MCP tool calls).
"""

from __future__ import annotations

import contextlib
import enum
import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid5

import sqlalchemy as sa
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings, get_settings
from agentboard.db import get_session, to_aware_utc, utcnow
from agentboard.errors import (
    AgentDisabled,
    DomainError,
    MembershipHeldByOtherAgent,
    RateLimited,
    SessionNotAllowed,
    SessionRequired,
)
from agentboard.models import Agent, ConsoleSession, Membership, User
from agentboard.security.api_keys import (
    KEY_SCHEME,
    SESSION_SCHEME,
    extract_key_prefix,
    verify_api_key,
)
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
from agentboard.security.identity import (
    AGENT_HEADER,
    DEFAULT_AGENT_NAME,
    agent_by_name,
    get_or_create_agent,
    parse_agent_name,
)

_AUTH_SCHEME = "bearer"
_READ_ONLY_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
#: Namespace of the deterministic ids of transient (unsaved) read-only agents.
_TRANSIENT_AGENT_NS = UUID("6f0f3a52-5b1e-4f3c-9d63-2f5e8c0a7b11")


def _is_transient(agent: Agent) -> bool:
    """`True` for an `Agent` that was built in memory and never added to a session."""
    return bool(sa.inspect(agent).transient)


#: Only prefixes of exactly this shape are ever logged (the prefix is attacker-supplied
#: text until it matches a stored credential).
_LOGGABLE_PREFIX_RE = re.compile(r"[A-Za-z0-9_-]{8}")
#: `console_sessions.last_used_at` is written at most this often per session.
_LAST_USED_WRITE_INTERVAL = timedelta(seconds=300)

_bearer_scheme = HTTPBearer(
    auto_error=False,
    description="AgentBoard API key (`ab_...`) or console session token (`abs_...`).",
)


class AuthMode(enum.Enum):
    """Which credential kinds a dependency accepts (see the module docstring)."""

    #: API key only (mutations, MCP); a session token is `403 session_not_allowed`.
    KEY = "key"
    #: API key or session token (reads, `GET /v1/account`).
    ANY = "any"
    #: Session token only (account key/password routes); an API key is `403 session_required`.
    SESSION = "session"
    #: API key only; a session token is a plain `401` (the HTML pages, unchanged).
    HTML = "html"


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
    """Presented credential does not resolve to any enabled user (unknown prefix, hash
    mismatch, expired/revoked session)."""

    code = "invalid_key"
    reason = "invalid_key"

    def __init__(self, reason: str = "invalid_key") -> None:
        self.reason = reason
        super().__init__("API key is invalid.")


class UserDisabledError(AuthError):
    """Credential is valid but the owning user has been disabled."""

    code = "invalid_key"
    reason = "disabled"

    def __init__(self) -> None:
        super().__init__("This account has been disabled.")


class NotAMember(AuthError):
    """Caller authenticated fine but is not an active member of the target queue."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "not_a_member"
    reason = "not_a_member"

    def __init__(self) -> None:
        super().__init__("Caller is not an active member of this queue.")


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated caller (§18.1.1): a user, the agent it acts as (always set for an API
    key, `None` for a console session) and how it authenticated.

    The plain id fields are captured at construction: `user` / `agent` are ORM rows that a later
    `rollback()` expires, so request code reads ids from here, never from the rows.
    """

    user: User
    agent: Agent | None
    auth_kind: Literal["api_key", "session"]
    user_id: str
    agent_id: str | None
    agent_name: str | None
    #: `users.email_verified_at IS NOT NULL` (§18.10). Required: no code path can build a
    #: principal that may write by accident.
    email_verified: bool
    #: `True` when the request named the agent with `X-AgentBoard-Agent` (S8: deactivate needs it).
    agent_explicit: bool = False
    #: A read by a name that is not a saved agent (T-168): the agent row is not persisted, so its
    #: rate-limit identity must not allocate a bucket of its own (CR-1).
    agent_transient: bool = False
    #: The console session of a session principal.
    session_id: str | None = None
    session_created_at: datetime | None = None

    @property
    def is_session(self) -> bool:
        return self.auth_kind == "session"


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


# --- credential resolution -----------------------------------------------------------------


async def resolve_user(session: AsyncSession, token: str) -> User:
    """Resolve `token` (the raw `ab_<prefix>_<secret>` key, without the `Bearer ` prefix) to an
    enabled `User`, or raise a typed `AuthError`.

    Lookup is by the public `key_prefix` (indexed) followed by a constant-time compare of the
    presented key's hash against the stored `key_hash` (ARCHITECTURE §10.3) — never a direct
    equality/`IN` lookup keyed by the secret itself.
    """
    prefix = extract_key_prefix(token)
    if prefix is None:
        raise MalformedCredentials
    result = await session.execute(select(User).where(User.key_prefix == prefix))
    user = result.scalar_one_or_none()
    settings = get_settings()
    if (
        user is None
        or user.key_hash is None
        or not verify_api_key(token, stored_hash=user.key_hash, pepper=settings.api_key_pepper)
    ):
        raise InvalidApiKey()
    if user.disabled:
        raise UserDisabledError()
    return user


async def resolve_session(
    session: AsyncSession, token: str, *, settings: Settings, now: datetime
) -> tuple[ConsoleSession, User]:
    """Resolve a console session token to `(session row, enabled user)` or raise `InvalidApiKey`
    (unknown / wrong secret / revoked / expired / idle — one uniform 401) or `UserDisabledError`.
    Writes `last_used_at` at most once per 300 s (and commits that write)."""
    prefix = extract_key_prefix(token, scheme=SESSION_SCHEME)
    if prefix is None:
        raise MalformedCredentials
    row = (
        await session.execute(
            select(ConsoleSession, User)
            .join(User, User.id == ConsoleSession.user_id)
            .where(ConsoleSession.token_prefix == prefix)
        )
    ).one_or_none()
    if row is None or not verify_api_key(
        token, stored_hash=row[0].token_hash, pepper=settings.api_key_pepper
    ):
        raise InvalidApiKey()
    console, user = row[0], row[1]
    last_used = to_aware_utc(console.last_used_at)
    if console.revoked_at is not None:
        raise InvalidApiKey("revoked")
    if now >= to_aware_utc(console.expires_at):
        raise InvalidApiKey("expired")
    if now - last_used > timedelta(seconds=settings.session_idle_seconds):
        raise InvalidApiKey("idle")
    if user.disabled:
        raise UserDisabledError()
    if now - last_used >= _LAST_USED_WRITE_INTERVAL:
        await session.execute(
            sa.update(ConsoleSession)
            .where(ConsoleSession.id == console.id)
            .values(last_used_at=now)
        )
        await session.commit()
    return console, user


async def _resolve_agent(
    session: AsyncSession,
    request: Request,
    user: User,
    settings: Settings,
    *,
    read_only: bool | None = None,
) -> tuple[Agent, bool]:
    """The agent a key-authenticated request acts as, and whether the header named it.

    `read_only=None` derives it from the HTTP method (GET/HEAD/OPTIONS never create an agent);
    MCP passes it explicitly because every MCP request is a POST (T-183). Never a dependency
    parameter (R-2: it would become a client-settable query parameter)."""
    header = request.headers.get(AGENT_HEADER.lower())
    explicit = header is not None and header.strip() != ""
    if explicit and header is not None:
        name = parse_agent_name(header, reserved_prefixes=settings.reserved_name_prefixes)
    else:
        name = DEFAULT_AGENT_NAME
    if read_only if read_only is not None else request.method in _READ_ONLY_METHODS:
        # T-168 (gate-q D4): a read never creates an agent, so a key holder cannot fill the
        # agent cap with junk names via GET. An unknown name acts as a transient, unsaved agent.
        agent = await agent_by_name(session, user_id=user.id, name=name)
        if agent is None:
            # Deterministic, so the same (user, name) is the same transient caller every time
            # (CR-1); `_check_read` additionally folds all transient callers into one bucket.
            agent = Agent(
                id=str(uuid5(_TRANSIENT_AGENT_NS, f"{user.id}:{name}")), user_id=user.id, name=name
            )
        if agent.disabled:
            raise AgentDisabled(agent.name)
        return agent, explicit
    agent, created = await get_or_create_agent(
        session, user_id=user.id, name=name, max_agents=settings.max_agents_per_user
    )
    if created:
        await session.commit()  # persist the new agent whatever the rest of the request does
    if agent.disabled:
        raise AgentDisabled(agent.name)
    return agent, explicit


# --- failed-auth metering ---------------------------------------------------------------------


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


def _loggable_prefix(token: str | None) -> str | None:
    if not token:
        return None
    for scheme in (SESSION_SCHEME, KEY_SCHEME):
        prefix = extract_key_prefix(token, scheme=scheme)
        if prefix is not None:
            return prefix if _LOGGABLE_PREFIX_RE.fullmatch(prefix) else None
    return None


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
    log_event(
        "auth.failed",
        level=logging.WARNING,
        reason=error.reason,
        key_prefix=_loggable_prefix(token),
        client_ip=client_ip,
        route=request.url.path,
    )


# --- the dependencies ----------------------------------------------------------------------------


async def _principal_for_token(
    request: Request,
    session: AsyncSession,
    token: str,
    mode: AuthMode,
    *,
    read_only: bool | None = None,
) -> Principal:
    settings = get_settings()
    if token.startswith(f"{SESSION_SCHEME}_"):
        if mode is AuthMode.HTML:
            # A console session is never valid on the HTML pages (keys only, unchanged); verify
            # nothing, answer like any other bad key.
            raise InvalidApiKey()
        console, user = await resolve_session(session, token, settings=settings, now=utcnow())
        if mode is AuthMode.KEY:
            raise SessionNotAllowed
        return Principal(
            user=user,
            agent=None,
            auth_kind="session",
            user_id=user.id,
            agent_id=None,
            agent_name=None,
            email_verified=user.email_verified_at is not None,
            session_id=console.id,
            session_created_at=to_aware_utc(console.created_at),
        )
    user = await resolve_user(session, token)
    if mode is AuthMode.SESSION:
        raise SessionRequired
    agent, explicit = await _resolve_agent(session, request, user, settings, read_only=read_only)
    return Principal(
        user=user,
        agent=agent,
        auth_kind="api_key",
        user_id=user.id,
        agent_id=agent.id,
        agent_name=agent.name,
        email_verified=user.email_verified_at is not None,
        agent_explicit=explicit,
        agent_transient=_is_transient(agent),
    )


async def authenticate(
    request: Request,
    session: AsyncSession,
    mode: AuthMode,
    *,
    read_only: bool | None = None,
) -> Principal:
    """Resolve the caller for `mode` or raise the `HTTPException` the dependencies raise. Failed
    attempts are rate-limited per client IP and logged (see the module docstring).

    `read_only` (T-183, R-2): `True` resolves the agent without creating it, `None` derives it
    from the HTTP method. Only this plain function takes it (MCP calls it directly); the FastAPI
    dependencies below must never grow such a parameter."""
    client_ip = _client_ip(request)
    _peek_failure_bucket(request, client_ip)
    token: str | None = None
    try:
        token = _extract_bearer_token(request)
        return await _principal_for_token(request, session, token, mode, read_only=read_only)
    except AuthError as exc:
        _record_failure(request, client_ip, exc, token)
        raise to_http_exception(exc) from exc
    except DomainError as exc:  # the caller IS authenticated (agent name / limit / scope errors)
        raise to_http_exception(exc) from exc


async def optional_credential_user_id(request: Request, session: AsyncSession) -> str | None:
    """The user id behind an `Authorization: Bearer` header (console session **or** API key), or
    `None` when the request carries no header (§18.11.5: verify-email on an open route). A bad
    credential is the normal `401` and a failed-auth meter hit, like everywhere else."""
    if not request.headers.get("authorization"):
        return None
    client_ip = _client_ip(request)
    _peek_failure_bucket(request, client_ip)
    token: str | None = None
    try:
        token = _extract_bearer_token(request)
        if token.startswith(f"{SESSION_SCHEME}_"):
            _, user = await resolve_session(session, token, settings=get_settings(), now=utcnow())
        else:
            user = await resolve_user(session, token)
        return user.id
    except AuthError as exc:
        _record_failure(request, client_ip, exc, token)
        raise to_http_exception(exc) from exc


async def require_principal(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)] = None,
) -> Principal:
    """FastAPI dependency: the caller, authenticated with an API key **or** a console session
    token (reads and `GET /v1/account`)."""
    return await authenticate(request, session, AuthMode.ANY)


async def require_agent(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)] = None,
) -> Principal:
    """FastAPI dependency: the caller, authenticated with an **API key** (`principal.agent` is
    never `None`). Used by every board mutation and every MCP tool; a session token is
    `403 session_not_allowed`.

    The only routes that do not authenticate are `GET /healthz`, `POST /v1/agents/register`
    (answers `410`), `POST /v1/auth/signup`, `POST /v1/auth/login` and the static ones listed in
    DESIGN_ADDENDUM §7.0 — there is no optional/anonymous-auth variant."""
    return await authenticate(request, session, AuthMode.KEY)


async def require_session(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)] = None,
) -> Principal:
    """FastAPI dependency: the caller, authenticated with a console **session token** (an API
    key is `403 session_required`)."""
    return await authenticate(request, session, AuthMode.SESSION)


async def require_html_agent(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)] = None,
) -> Principal:
    """FastAPI dependency for the HTML pages: API key only; a session token is a `401`."""
    return await authenticate(request, session, AuthMode.HTML)


# --- membership ---------------------------------------------------------------------------------


async def _active_membership(
    session: AsyncSession, queue_id: str, user_id: str
) -> Membership | None:
    result = await session.execute(
        select(Membership)
        .where(
            Membership.queue_id == queue_id,
            Membership.user_id == user_id,
            Membership.active.is_(True),
        )
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def resolve_membership(
    session: AsyncSession, queue_id: str, principal: Principal, *, mutation: bool
) -> Membership:
    """The caller's **active** membership on `queue_id` (one per user, §18.1.5), or
    `403 not_a_member` (an inactive or never-existing membership is treated identically).

    `mutation=True` additionally requires that the caller is the holder agent: another agent of
    the same account gets `409 membership_held_by_other_agent` (D-2). Reads (and console
    sessions) skip the holder check.
    """
    membership = await _active_membership(session, queue_id, principal.user_id)
    if membership is None:
        log_event(
            "authz.denied",
            level=logging.INFO,
            code=NotAMember.code,
            user_id=principal.user_id,
            queue_id=queue_id,
        )
        raise to_http_exception(NotAMember())
    if mutation and membership.agent_id != principal.agent_id:
        holder = await session.get(Agent, membership.agent_id, populate_existing=True)
        log_event(
            "authz.denied",
            level=logging.INFO,
            code=MembershipHeldByOtherAgent.code,
            user_id=principal.user_id,
            agent_id=principal.agent_id,
            queue_id=queue_id,
        )
        raise MembershipHeldByOtherAgent(
            queue_id, membership.agent_id, holder.name if holder is not None else ""
        )
    return membership


async def require_member(
    queue_id: str,
    principal: Annotated[Principal, Depends(require_agent)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Membership:
    """FastAPI dependency (mutations): the caller's active `Membership` on the queue named by the
    `queue_id` path parameter, held by the calling agent (`409` otherwise). Depends on (and
    therefore also enforces) `require_agent`."""
    return await resolve_membership(session, queue_id, principal, mutation=True)


async def require_member_read(
    queue_id: str,
    principal: Annotated[Principal, Depends(require_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Membership:
    """FastAPI dependency (reads): like `require_member` for an API key **or** a session, without
    the holder check."""
    return await resolve_membership(session, queue_id, principal, mutation=False)
