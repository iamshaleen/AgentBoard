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

import contextlib
import logging
import math
from collections.abc import Awaitable, Callable, Sequence
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from agentboard.config import get_settings
from agentboard.errors import EmailNotVerified, RateLimited
from agentboard.security.auth import (
    Principal,
    require_agent,
    require_html_agent,
    require_principal,
    to_http_exception,
)
from agentboard.security.buckets import (
    EMAIL_TOKEN_ACTION,
    EMAIL_TOKEN_NET32_ACTION,
    EMAIL_TOKEN_NET_ACTION,
    GENERAL_READ_ACTION,
    GENERAL_READ_USER_ACTION,
    KEY_REVEAL_ACTION,
    KEY_ROTATION_ACTION,
    LOGIN_ACTION,
    LOGIN_FAILURE_ACTION,
    LOGIN_FAILURE_EMAIL_ACTION,
    LOGIN_GLOBAL_ACTION,
    LOGIN_NET32_ACTION,
    LOGIN_NET_ACTION,
    LOGIN_OK_ACTION,
    LOGIN_OK_PERIOD_SECONDS,
    PASSWORD_REENTRY_ACTION,
    PASSWORD_REENTRY_USER_ACTION,
    PASSWORD_RESET_ACTION,
    PASSWORD_RESET_EMAIL_ACTION,
    PASSWORD_RESET_GLOBAL_ACTION,
    PASSWORD_RESET_NET32_ACTION,
    PASSWORD_RESET_NET_ACTION,
    SIGNUP_ACTION,
    SIGNUP_GLOBAL_ACTION,
    SIGNUP_NET32_ACTION,
    SIGNUP_NET_ACTION,
    VERIFY_EMAIL_ACTION,
    ActionLimit,
    BucketStore,
    InMemoryBucketStore,
    RateLimitAction,
    RateLimitExceeded,
    action_limit,
    aggregate_net,
    aggregate_net32,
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
    "consume_reset_email",
    "consume_verify_email",
    "enforce_email_token_limit",
    "enforce_password_reset_limit",
    "enforce_signup_limit",
    "flood_actions",
    "get_default_store",
    "mark_login_ok",
    "reserve_login_attempt",
    "refund_key_reveal",
    "refund_key_rotation",
    "refund_verify_email",
    "reserve_key_reveal",
    "reserve_key_rotation",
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
    pairs: Sequence[tuple[str, str]],
    *,
    bucket: str,
    user_id: str | None = None,
    client_ip: str | None = None,
    route: str | None = None,
) -> None:
    """Consume one token from every `(action, key)` pair **before** a password is verified
    (T-166, gate-q D1): a parallel burst cannot all pass a peek while the scrypt runs, because
    each request has already paid. All-or-nothing: if a later bucket is empty the earlier
    reservations are given back and the `429` is raised (the caller is refused, not charged).
    The caller refunds the reservation when the password turns out to be right."""
    taken: list[tuple[str, str]] = []
    for action, key in pairs:
        try:
            _consume_or_429(
                action, key, bucket=bucket, user_id=user_id, client_ip=client_ip, route=route
            )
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


def _ip_pairs(action: str, net_action: str, net32_action: str, ip: str) -> list[tuple[str, str]]:
    """The per-IP bucket of an open route and, for an IPv6 client, its per-/48 and per-/32
    network buckets (§18.11.7, §18.11.12). They are spent together or not at all; the refusal
    names the per-IP bucket."""
    pairs = [(action, f"{action}:{ip}")]
    net = aggregate_net(ip)
    if net is not None:
        pairs.append((net_action, f"{net_action}:{net}"))
    net32 = aggregate_net32(ip)
    if net32 is not None:
        pairs.append((net32_action, f"{net32_action}:{net32}"))
    return pairs


#: The global caps that switch an open route into flood mode when empty (§18.11.12).
_FLOOD_ACTIONS = (LOGIN_GLOBAL_ACTION, PASSWORD_RESET_GLOBAL_ACTION, SIGNUP_GLOBAL_ACTION)
_PRESSURE_PCT = 80
_HOUR = 3600.0


def _global_empty(action: str) -> bool:
    try:
        _peek(action, f"{action}:all")
    except RateLimitExceeded:
        return True
    return False


def flood_actions() -> list[str]:
    """The open-route actions whose global cap is empty right now (`/healthz`)."""
    return sorted(a for a in _FLOOD_ACTIONS if _global_empty(a))


def _note_flood(action: str, flooding: bool) -> None:
    store = get_default_store()
    if flooding and action not in store.flooding:
        store.flooding.add(action)
        log_event("rate_limit.flood_mode", level=logging.WARNING, action=action, state="entered")
    elif not flooding and action in store.flooding:
        store.flooding.discard(action)
        log_event("rate_limit.flood_mode", level=logging.WARNING, action=action, state="left")


def _note_pressure(action: str) -> None:
    store = get_default_store()
    used = round(100 * (1.0 - store.remaining_fraction(f"{action}:all")))
    if used >= _PRESSURE_PCT and store.once_per(f"pressure:{action}", _HOUR):
        log_event("rate_limit.global_pressure", level=logging.WARNING, action=action, used_pct=used)


def _reserve_open(
    action: str,
    net_action: str,
    net32_action: str,
    ip: str,
    *,
    bucket: str,
    route: str,
    global_action: str | None = None,
    recognised: bool = False,
) -> bool:
    """Reserve every tier of an open route in one all-or-nothing step (a refusal spends nothing,
    OWASP NEW-2): per IP, /48, /32 and, when given, the global cap. With the global cap empty the
    route is in **flood mode**: a `recognised` request skips that one tier (and still pays the
    others), anything else is refused by it. Returns whether the route is in flood mode."""
    pairs = _ip_pairs(action, net_action, net32_action, ip)
    flooding = False
    if global_action is not None:
        flooding = _global_empty(global_action)
        _note_flood(global_action, flooding)
        if not (flooding and recognised):
            pairs.append((global_action, f"{global_action}:all"))
    _reserve_all(pairs, bucket=bucket, client_ip=ip, route=route)
    if global_action is not None and not flooding:
        _note_pressure(global_action)
    return flooding


def _login_ok_key(email_hash: str) -> str:
    return f"{LOGIN_OK_ACTION}:{email_hash}"


def mark_login_ok(email_hash: str) -> None:
    """A correct password was just presented for this email: remember it for 30 days so flood
    mode still lets the real owner in (only a success creates it)."""
    get_default_store().mark(_login_ok_key(email_hash), period_seconds=LOGIN_OK_PERIOD_SECONDS)


def _is_recognised(email_hash: str | None) -> bool:
    return email_hash is not None and get_default_store().is_marked(_login_ok_key(email_hash))


# --- unauthenticated account routes (per IP) ---------------------------------------------------


async def enforce_signup_limit(request: Request) -> None:
    """Guards `POST /v1/auth/signup`: per IP, /48, /32 and the global cap, all or nothing
    (`details.bucket = "signup"`). In flood mode a sign-up is refused (nothing to recognise)."""
    ip = client_ip_of(request)
    _reserve_open(
        SIGNUP_ACTION,
        SIGNUP_NET_ACTION,
        SIGNUP_NET32_ACTION,
        ip,
        bucket="signup",
        route=request.url.path,
        global_action=SIGNUP_GLOBAL_ACTION,
    )


def reserve_login_attempt(request: Request, email_hash: str) -> None:
    """Called by the login route once the email is known: every tier of `login`, all or nothing
    (`details.bucket = "login"`). With the global cap empty only an email that signed in within
    30 days gets through."""
    ip = client_ip_of(request)
    _reserve_open(
        LOGIN_ACTION,
        LOGIN_NET_ACTION,
        LOGIN_NET32_ACTION,
        ip,
        bucket="login",
        route=request.url.path,
        global_action=LOGIN_GLOBAL_ACTION,
        recognised=_is_recognised(email_hash),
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


# --- email verification and reset (§18.10.7) -----------------------------------------------------


async def enforce_password_reset_limit(request: Request, email_hash: str | None) -> bool:
    """Guards `POST /v1/auth/password-reset`: every tier, all or nothing (`details.bucket =
    "password_reset"`). Never a 429 for the global cap (the answer must stay identical): with it
    empty the request is **shed** instead. Returns `True` when the caller must send no mail
    (flood mode and the email has no recent sign-in)."""
    ip = client_ip_of(request)
    recognised = _is_recognised(email_hash)
    flooding = _reserve_open(
        PASSWORD_RESET_ACTION,
        PASSWORD_RESET_NET_ACTION,
        PASSWORD_RESET_NET32_ACTION,
        ip,
        bucket="password_reset",
        route=request.url.path,
        global_action=PASSWORD_RESET_GLOBAL_ACTION,
        recognised=True,
    )
    return flooding and not recognised


async def enforce_email_token_limit(request: Request) -> None:
    """Guards verify and reset-confirm: the per-IP `email_token` bucket, every attempt
    (`details.bucket = "email_token"`)."""
    ip = client_ip_of(request)
    _reserve_all(
        _ip_pairs(EMAIL_TOKEN_ACTION, EMAIL_TOKEN_NET_ACTION, EMAIL_TOKEN_NET32_ACTION, ip),
        bucket="email_token",
        client_ip=ip,
        route=request.url.path,
    )


def consume_verify_email(user_id: str) -> None:
    """One token of the per-user `verify_email` bucket (`429`, bucket `verify_email`)."""
    _consume_or_429(
        VERIFY_EMAIL_ACTION,
        f"{VERIFY_EMAIL_ACTION}:{user_id}",
        bucket="verify_email",
        user_id=user_id,
    )


def refund_verify_email(user_id: str) -> None:
    """Give the user's verification-mail token back (the mail was dropped or suppressed)."""
    _refund(VERIFY_EMAIL_ACTION, f"{VERIFY_EMAIL_ACTION}:{user_id}")


def consume_reset_email(email_hash: str) -> bool:
    """One token of the per-email `password_reset_email` bucket, keyed by the email hash for known
    and unknown addresses alike. `False` when it is empty (the caller answers 202 anyway and
    sends nothing; never a 429, so the requester learns nothing)."""
    try:
        _consume(PASSWORD_RESET_EMAIL_ACTION, f"{PASSWORD_RESET_EMAIL_ACTION}:{email_hash}")
    except RateLimitExceeded:
        return False
    return True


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


def reserve_key_rotation(principal: Principal) -> None:
    """Spend one token of the per-user `key_rotation` cap **before** the password is verified
    (CR-9: a parallel burst cannot all pass a peek). The route refunds it on any failure."""
    _consume_or_429(
        KEY_ROTATION_ACTION,
        f"{KEY_ROTATION_ACTION}:{principal.user_id}",
        bucket="key_rotation",
        user_id=principal.user_id,
    )


def refund_key_rotation(principal: Principal) -> None:
    _refund(KEY_ROTATION_ACTION, f"{KEY_ROTATION_ACTION}:{principal.user_id}")


def reserve_key_reveal(principal: Principal) -> None:
    """As `reserve_key_rotation`, for the per-user `key_reveal` cap."""
    _consume_or_429(
        KEY_REVEAL_ACTION,
        f"{KEY_REVEAL_ACTION}:{principal.user_id}",
        bucket="key_reveal",
        user_id=principal.user_id,
    )


def refund_key_reveal(principal: Principal) -> None:
    _refund(KEY_REVEAL_ACTION, f"{KEY_REVEAL_ACTION}:{principal.user_id}")


# --- board actions ------------------------------------------------------------------------------


def _check_read(principal: Principal) -> None:
    """Per-caller read bucket plus the per-user ceiling (S7)."""
    if principal.agent_transient:
        caller = "transient"  # one shared bucket: unknown names allocate nothing of their own
    else:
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


def _refuse_unverified(principal: Principal) -> HTTPException:
    """The E-3 refusal: spend one token of the caller's read buckets (S-3; best effort, an empty
    bucket never turns it into a 429, N-2) and answer `403 email_not_verified`."""
    with contextlib.suppress(HTTPException):
        _check_read(principal)
    log_event(
        "authz.denied",
        level=logging.INFO,
        code=EmailNotVerified.code,
        user_id=principal.user_id,
        agent_id=principal.agent_id,
    )
    return to_http_exception(EmailNotVerified())


def require_rate_limit(
    action: RateLimitAction, *, unverified_ok: bool = False
) -> Callable[..., Awaitable[Principal]]:
    """Build the dependency that authenticates and rate-limits `action`.

    `general_read` accepts an API key or a console session (`require_principal`) and consumes the
    caller's read bucket and the per-user ceiling; every other action is a board mutation: API
    key only (`require_agent`, a session is `403 session_not_allowed`) and one token of the
    per-**user** `action` bucket. It takes only the resolved principal, so it can also be awaited
    directly (`await require_rate_limit(action)(principal)`) from MCP tool calls; the `route` of
    the refusal event comes from the edge-bound request path.

    **The email gate (E-3, §18.10.3)** lives in the body of the write dependency, the one path
    every REST mutation and every MCP write tool takes: authentication (a session still gets
    `403 session_not_allowed`), then the gate (`403 email_not_verified` while
    `EMAIL_VERIFICATION_REQUIRED` and the account is unverified), then the write bucket.
    `unverified_ok=True` is for the two back-outs only (leave, webhook remove).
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
        if (
            not unverified_ok
            and not principal.email_verified
            and get_settings().email_verification_required
        ):
            raise _refuse_unverified(principal)
        _check_write(action, principal)
        return principal

    return _write_dependency
