"""Rate-limit FastAPI dependencies and account-route limits (ARCHITECTURE §11; DESIGN_ADDENDUM
§7.3, §7.4, §18.1.6).

Token buckets, one per action class (limits from `agentboard.config.Settings.RATE_LIMIT_*`):

* **per user** (`{action}:{user_id}`): the write actions `create_queue`, `publish`, `flag`,
  `membership` — naming more agents must not multiply them;
* **reads** (`general_read`, S7) per caller — `general_read:{user_id}:{agent_id}` for an API key,
  `general_read:{user_id}:session` for console sessions — **plus** the per-user ceiling
  `general_read_user:{user_id}` consumed by every read of the account, so one polling console tab
  does not eat a bot's reads and 20 agents cannot read 20x;
* **per IP**: `signup`, `login` (every attempt) and the failed-auth bucket of `security.auth`;
* **login failures (B4)**, both peeked before verifying and both keyed by the email hash whether or
  not the email exists: `login_failure:{email_hash}:{ip}` and the looser
  `login_failure_email:{email_hash}`;
* **password re-entry on session routes (B4, S-b)**: wrong passwords on the key/reveal/password
  routes consume `password_reentry:{session_id}` and the per-user ceiling
  `password_reentry_user:{user_id}`; the login buckets are never touched there;
* `key_rotation` / `key_reveal` per user, consumed only by a **correct** password (so a stolen
  session without the password cannot exhaust the victim's rotation allowance).

Every `429` on the account routes and on login carries `details.bucket` (S-c).

The bucket mechanics live in `security.buckets` and are re-exported here, so
`agentboard.security.rate_limit` remains the one import path for callers. Layering, low to high:
(1) `buckets` raise the typed `RateLimitExceeded`; (2) this module's helpers and dependency
factories convert it into `429` + `Retry-After` and log a structured `rate_limit.hit` event
(`action`, `user_id` or `client_ip`; never a key, password or email).
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from agentboard.config import get_settings
from agentboard.errors import RateLimited
from agentboard.security.auth import (
    Principal,
    require_agent,
    require_html_agent,
    require_principal,
    to_http_exception,
)
from agentboard.security.buckets import (
    GENERAL_READ_ACTION,
    GENERAL_READ_USER_ACTION,
    KEY_REVEAL_ACTION,
    KEY_ROTATION_ACTION,
    LOGIN_ACTION,
    LOGIN_FAILURE_ACTION,
    LOGIN_FAILURE_EMAIL_ACTION,
    PASSWORD_REENTRY_ACTION,
    PASSWORD_REENTRY_USER_ACTION,
    SIGNUP_ACTION,
    ActionLimit,
    BucketStore,
    InMemoryBucketStore,
    RateLimitAction,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    get_default_store,
    peek_rate_limit,
    refund_rate_limit,
    resolve_client_ip,
)
from agentboard.security.events import log_event

__all__ = [
    "ActionLimit",
    "BucketStore",
    "InMemoryBucketStore",
    "RateLimitAction",
    "RateLimitExceeded",
    "action_limit",
    "check_rate_limit",
    "client_ip_of",
    "consume_key_reveal",
    "consume_key_rotation",
    "enforce_login_limit",
    "enforce_signup_limit",
    "get_default_store",
    "peek_key_reveal",
    "peek_key_rotation",
    "peek_login_failures",
    "peek_password_reentry",
    "peek_rate_limit",
    "record_login_failure",
    "refund_login_failure",
    "refund_password_reentry",
    "refund_rate_limit",
    "reserve_login_failure",
    "reserve_password_reentry",
    "record_password_reentry_failure",
    "require_html_read",
    "require_rate_limit",
    "resolve_client_ip",
]


def _retry_after(retry_after_seconds: float) -> int:
    return max(1, math.ceil(retry_after_seconds))


def _refusal(exc: RateLimitExceeded, *, bucket: str | None = None) -> HTTPException:
    return to_http_exception(RateLimited(_retry_after(exc.retry_after_seconds), bucket=bucket))


def client_ip_of(request: Request) -> str:
    return resolve_client_ip(request, trusted_proxy_cidrs=get_settings().trusted_proxy_cidrs)


def _consume(action: str, key: str) -> None:
    limit = action_limit(get_settings(), action)
    check_rate_limit(
        get_default_store(),
        key,
        capacity=limit.capacity,
        period_seconds=limit.period_seconds,
    )


def _peek(action: str, key: str) -> None:
    limit = action_limit(get_settings(), action)
    peek_rate_limit(
        get_default_store(),
        key,
        capacity=limit.capacity,
        period_seconds=limit.period_seconds,
    )


def _consume_or_429(
    action: str,
    key: str,
    *,
    bucket: str | None,
    user_id: str | None = None,
    agent_id: str | None = None,
    client_ip: str | None = None,
    route: str | None = None,
) -> None:
    try:
        _consume(action, key)
    except RateLimitExceeded as exc:
        log_event(
            "rate_limit.hit",
            action=action,
            user_id=user_id,
            agent_id=agent_id,
            client_ip=client_ip,
            route=route,
        )
        raise _refusal(exc, bucket=bucket) from exc


def _refund(action: str, key: str) -> None:
    limit = action_limit(get_settings(), action)
    refund_rate_limit(
        get_default_store(),
        key,
        capacity=limit.capacity,
        period_seconds=limit.period_seconds,
    )


def _reserve_all(
    pairs: tuple[tuple[str, str], ...],
    *,
    bucket: str,
    user_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """Consume one token from every `(action, key)` pair **before** a password is verified
    (T-166, gate-q D1): a parallel burst cannot all pass a peek while the scrypt runs, because
    each request has already paid. All-or-nothing: if a later bucket is empty the earlier
    reservations are given back and the `429` is raised (the caller is refused, not charged).
    The caller refunds the reservation when the password turns out to be right."""
    taken: list[tuple[str, str]] = []
    for action, key in pairs:
        try:
            _consume_or_429(action, key, bucket=bucket, user_id=user_id, client_ip=client_ip)
        except HTTPException:
            for done_action, done_key in taken:
                _refund(done_action, done_key)
            raise
        taken.append((action, key))


def _peek_or_429(
    action: str,
    key: str,
    *,
    bucket: str | None,
    user_id: str | None = None,
    client_ip: str | None = None,
    route: str | None = None,
) -> None:
    try:
        _peek(action, key)
    except RateLimitExceeded as exc:
        log_event(
            "rate_limit.hit", action=action, user_id=user_id, client_ip=client_ip, route=route
        )
        raise _refusal(exc, bucket=bucket) from exc


# --- unauthenticated account routes (per IP) ---------------------------------------------------


async def enforce_signup_limit(request: Request) -> None:
    """Guards `POST /v1/auth/signup`: the per-IP `signup` bucket (`details.bucket = "signup"`)."""
    ip = client_ip_of(request)
    _consume_or_429(
        SIGNUP_ACTION,
        f"{SIGNUP_ACTION}:{ip}",
        bucket="signup",
        client_ip=ip,
        route=request.url.path,
    )


async def enforce_login_limit(request: Request) -> None:
    """Guards `POST /v1/auth/login`: the per-IP `login` bucket, every attempt
    (`details.bucket = "login"`)."""
    ip = client_ip_of(request)
    _consume_or_429(
        LOGIN_ACTION, f"{LOGIN_ACTION}:{ip}", bucket="login", client_ip=ip, route=request.url.path
    )


def peek_login_failures(client_ip: str, email_hash: str) -> None:
    """Before verifying: refuse (`429`, `details.bucket = "login_failure"`) when this (email, IP)
    pair or the email as a whole has used up its failure allowance. Known and unknown emails are
    treated identically (B4)."""
    _peek_or_429(
        LOGIN_FAILURE_ACTION,
        f"{LOGIN_FAILURE_ACTION}:{email_hash}:{client_ip}",
        bucket="login_failure",
        client_ip=client_ip,
    )
    _peek_or_429(
        LOGIN_FAILURE_EMAIL_ACTION,
        f"{LOGIN_FAILURE_EMAIL_ACTION}:{email_hash}",
        bucket="login_failure",
        client_ip=client_ip,
    )


def _login_failure_pairs(client_ip: str, email_hash: str) -> tuple[tuple[str, str], ...]:
    return (
        (LOGIN_FAILURE_ACTION, f"{LOGIN_FAILURE_ACTION}:{email_hash}:{client_ip}"),
        (LOGIN_FAILURE_EMAIL_ACTION, f"{LOGIN_FAILURE_EMAIL_ACTION}:{email_hash}"),
    )


def reserve_login_failure(client_ip: str, email_hash: str) -> None:
    """Before verifying a login: spend one token of each failure bucket up front (`429`,
    `details.bucket = "login_failure"` when either is empty). Known and unknown emails are treated
    identically (B4). A correct password calls `refund_login_failure`."""
    _reserve_all(
        _login_failure_pairs(client_ip, email_hash), bucket="login_failure", client_ip=client_ip
    )


def refund_login_failure(client_ip: str, email_hash: str) -> None:
    """The login succeeded: give the reservation back."""
    for action, key in _login_failure_pairs(client_ip, email_hash):
        _refund(action, key)


def record_login_failure(client_ip: str, email_hash: str) -> None:
    """After a failed verification: spend one token of each failure bucket (an already empty
    bucket just stays empty; the next attempt's peek answers 429)."""
    for action, key in (
        (LOGIN_FAILURE_ACTION, f"{LOGIN_FAILURE_ACTION}:{email_hash}:{client_ip}"),
        (LOGIN_FAILURE_EMAIL_ACTION, f"{LOGIN_FAILURE_EMAIL_ACTION}:{email_hash}"),
    ):
        try:
            _consume(action, key)
        except RateLimitExceeded:
            continue


# --- session-authenticated account routes (per session / per user) -------------------------------


def peek_password_reentry(principal: Principal) -> None:
    """Before verifying a password on a session route: refuse (`429`, `details.bucket =
    "password_reentry"`) when the session's bucket or the per-user ceiling is empty."""
    _peek_or_429(
        PASSWORD_REENTRY_ACTION,
        f"{PASSWORD_REENTRY_ACTION}:{principal.session_id}",
        bucket="password_reentry",
        user_id=principal.user_id,
    )
    _peek_or_429(
        PASSWORD_REENTRY_USER_ACTION,
        f"{PASSWORD_REENTRY_USER_ACTION}:{principal.user_id}",
        bucket="password_reentry",
        user_id=principal.user_id,
    )


def _reentry_pairs(principal: Principal) -> tuple[tuple[str, str], ...]:
    return (
        (PASSWORD_REENTRY_ACTION, f"{PASSWORD_REENTRY_ACTION}:{principal.session_id}"),
        (PASSWORD_REENTRY_USER_ACTION, f"{PASSWORD_REENTRY_USER_ACTION}:{principal.user_id}"),
    )


def reserve_password_reentry(principal: Principal) -> None:
    """Before verifying a password on a session route: spend one token of the session and the
    per-user re-entry buckets up front (`429`, `details.bucket = "password_reentry"` when either
    is empty). A correct password calls `refund_password_reentry`."""
    _reserve_all(_reentry_pairs(principal), bucket="password_reentry", user_id=principal.user_id)


def refund_password_reentry(principal: Principal) -> None:
    """The password was right: give the reservation back."""
    for action, key in _reentry_pairs(principal):
        _refund(action, key)


def record_password_reentry_failure(principal: Principal) -> None:
    """After a wrong password on a session route: spend one token of both re-entry buckets."""
    for action, key in (
        (PASSWORD_REENTRY_ACTION, f"{PASSWORD_REENTRY_ACTION}:{principal.session_id}"),
        (PASSWORD_REENTRY_USER_ACTION, f"{PASSWORD_REENTRY_USER_ACTION}:{principal.user_id}"),
    ):
        try:
            _consume(action, key)
        except RateLimitExceeded:
            continue


def peek_key_rotation(principal: Principal) -> None:
    _peek_or_429(
        KEY_ROTATION_ACTION,
        f"{KEY_ROTATION_ACTION}:{principal.user_id}",
        bucket="key_rotation",
        user_id=principal.user_id,
    )


def consume_key_rotation(principal: Principal) -> None:
    _consume_or_429(
        KEY_ROTATION_ACTION,
        f"{KEY_ROTATION_ACTION}:{principal.user_id}",
        bucket="key_rotation",
        user_id=principal.user_id,
    )


def peek_key_reveal(principal: Principal) -> None:
    _peek_or_429(
        KEY_REVEAL_ACTION,
        f"{KEY_REVEAL_ACTION}:{principal.user_id}",
        bucket="key_reveal",
        user_id=principal.user_id,
    )


def consume_key_reveal(principal: Principal) -> None:
    _consume_or_429(
        KEY_REVEAL_ACTION,
        f"{KEY_REVEAL_ACTION}:{principal.user_id}",
        bucket="key_reveal",
        user_id=principal.user_id,
    )


# --- board actions ------------------------------------------------------------------------------


def _check_read(principal: Principal) -> None:
    """Per-caller read bucket plus the per-user ceiling (S7)."""
    caller = principal.agent_id if principal.agent_id is not None else "session"
    _consume_or_429(
        GENERAL_READ_ACTION,
        f"{GENERAL_READ_ACTION}:{principal.user_id}:{caller}",
        bucket=None,
        user_id=principal.user_id,
        agent_id=principal.agent_id,
    )
    _consume_or_429(
        GENERAL_READ_USER_ACTION,
        f"{GENERAL_READ_USER_ACTION}:{principal.user_id}",
        bucket=None,
        user_id=principal.user_id,
    )


def _check_write(action: RateLimitAction, principal: Principal) -> None:
    _consume_or_429(
        action,
        f"{action}:{principal.user_id}",
        bucket=None,
        user_id=principal.user_id,
        agent_id=principal.agent_id,
    )


async def require_html_read(
    principal: Annotated[Principal, Depends(require_html_agent)],
) -> Principal:
    """The HTML pages' read dependency: API key only (a console session is a plain `401`),
    one token of the caller's read bucket and the per-user ceiling."""
    _check_read(principal)
    return principal


def require_rate_limit(action: RateLimitAction) -> Callable[..., Awaitable[Principal]]:
    """Build the dependency that authenticates and rate-limits `action`.

    `general_read` accepts an API key or a console session (`require_principal`) and consumes the
    caller's read bucket and the per-user ceiling; every other action is a board mutation: API
    key only (`require_agent`, a session is `403 session_not_allowed`) and one token of the
    per-**user** `action` bucket. It takes only the resolved principal, so it can also be awaited
    directly (`await require_rate_limit(action)(principal)`) from MCP tool calls; the `route` of
    the refusal event comes from the edge-bound request path.
    """
    if action == GENERAL_READ_ACTION:

        async def _read_dependency(
            principal: Annotated[Principal, Depends(require_principal)],
        ) -> Principal:
            _check_read(principal)
            return principal

        return _read_dependency

    async def _write_dependency(
        principal: Annotated[Principal, Depends(require_agent)],
    ) -> Principal:
        _check_write(action, principal)
        return principal

    return _write_dependency
