"""Account REST routes (DESIGN_ADDENDUM §18.1.3, §18.1.4, §18.1.6, §18.1.11): sign-up, login,
logout, the account view, the API key (create / rotate / reveal) and the password.

REST only, deliberately: agents do not manage accounts, so there are no MCP twins.

Auth per route: sign-up and login are open (per-IP buckets); logout, the key routes and the
password route need a **console session** (an API key is `403 session_required`: a leaked key must
not be able to replace itself, read itself back or change the password); `GET /v1/account` takes a
session or a key. Responses that carry a secret (`session.token`, `api_key`) are
`Cache-Control: no-store`.

Rate limiting (see `security.rate_limit`): login consumes the per-IP `login` bucket on every
attempt and reserves a token of each of the two failure buckets (keyed by the **email hash**, known
and unknown emails alike) before verifying, refunding it on success (T-166); wrong passwords on
the key/reveal/password routes consume only the per-session and per-user `password_reentry`
buckets, never the login buckets (B4). Every `429` here carries `details.bucket`.

**Hashing discipline (B3).** The session-authenticated password routes commit the authentication
dependency's transaction before the service verifies a password, so SQLite's write lock is never
held across a scrypt computation.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from agentboard.api.deps import ERROR_RESPONSES, ReadAgent, Session, SessionPrincipal
from agentboard.api.schemas import (
    AccountAgentOut,
    AccountKeyOut,
    AccountOut,
    AccountSessionOut,
    ChangePasswordBody,
    IssuedKeyOut,
    KeyCreatedOut,
    KeyRevealedOut,
    LoginBody,
    LoginOut,
    LogoutBody,
    OkOut,
    PasswordBody,
    SessionOut,
    SignupBody,
    SignupOut,
)
from agentboard.config import get_settings
from agentboard.errors import InvalidCredentials, InvalidEmail
from agentboard.security.auth import Principal
from agentboard.security.events import log_event
from agentboard.security.passwords import email_hash, normalise_email
from agentboard.security.rate_limit import (
    client_ip_of,
    consume_key_reveal,
    consume_key_rotation,
    enforce_login_limit,
    enforce_signup_limit,
    peek_key_reveal,
    peek_key_rotation,
    refund_login_failure,
    refund_password_reentry,
    reserve_login_failure,
    reserve_password_reentry,
)
from agentboard.services import account_service

router = APIRouter(tags=["account"], responses=ERROR_RESPONSES)

_NO_STORE = "no-store"


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = _NO_STORE


def _reentry_failed(principal_user_id: str, route: str) -> None:
    log_event(
        "auth.password_reentry_failed",
        level=logging.WARNING,
        user_id=principal_user_id,
        route=route,
    )


@contextlib.contextmanager
def _password_attempt(principal: Principal, route: str) -> Iterator[None]:
    """Reserve one re-entry token **before** the password is verified (T-166, gate-q D1: a
    parallel burst cannot all pass a peek while scrypt runs). A wrong password keeps the token
    spent; a right one, or an error that is not a credential failure, gives it back."""
    reserve_password_reentry(principal)
    try:
        yield
    except InvalidCredentials:
        _reentry_failed(principal.user_id, route)
        raise
    except BaseException:
        refund_password_reentry(principal)
        raise
    refund_password_reentry(principal)


@router.post(
    "/v1/auth/signup",
    response_model=SignupOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_signup_limit)],
    summary="Create an account (email + password; no email verification in v1)",
    description=(
        "Creates the account and its agent `default`, and returns a console session token. "
        "`create_api_key=true` also creates the account's API key (returned once here; it can be "
        "shown again on the Account page)."
    ),
)
async def signup(body: SignupBody, response: Response, session: Session) -> SignupOut:
    _no_store(response)
    result = await account_service.signup(
        session, email=body.email, password=body.password, create_api_key=body.create_api_key
    )
    key = result.api_key
    return SignupOut(
        user_id=result.user_id,
        email=result.email,
        session=SessionOut(token=result.session.token, expires_at=result.session.expires_at),
        api_key=(
            None
            if key is None
            else IssuedKeyOut(
                api_key=key.api_key, key_prefix=key.key_prefix, created_at=key.created_at
            )
        ),
    )


@router.post(
    "/v1/auth/login",
    response_model=LoginOut,
    dependencies=[Depends(enforce_login_limit)],
    summary="Sign in with email + password (returns a console session token)",
)
async def login(
    body: LoginBody, request: Request, response: Response, session: Session
) -> LoginOut:
    _no_store(response)
    settings = get_settings()
    ip = client_ip_of(request)
    try:
        address = normalise_email(body.email)
    except InvalidEmail:  # still metered under its own hash: no enumeration oracle
        address = body.email.strip().lower()[:254]
    ehash = email_hash(address, pepper=settings.api_key_pepper)
    reserve_login_failure(ip, ehash)  # spent up front; refunded on success (T-166)
    try:
        result = await account_service.login(session, email=body.email, password=body.password)
    except account_service.LoginFailed as exc:
        log_event(
            "auth.login_failed",
            level=logging.WARNING,
            reason=exc.failure_reason,
            client_ip=ip,
            email_hash=ehash,
        )
        raise
    refund_login_failure(ip, ehash)
    return LoginOut(
        user_id=result.user_id,
        email=result.email,
        session=SessionOut(token=result.session.token, expires_at=result.session.expires_at),
    )


@router.post(
    "/v1/auth/logout",
    response_model=OkOut,
    summary="End this console session (all=true: every session of the account)",
)
async def logout(body: LogoutBody, principal: SessionPrincipal, session: Session) -> OkOut:
    assert principal.session_id is not None  # noqa: S101  # SessionPrincipal always has one
    await account_service.logout(
        session,
        user_id=principal.user_id,
        session_id=principal.session_id,
        everywhere=body.all,
    )
    return OkOut()


@router.get(
    "/v1/account",
    response_model=AccountOut,
    summary="The account: email, API key facts (never the key), agents, sign-ins",
)
async def get_account(principal: ReadAgent, session: Session) -> AccountOut:
    view = await account_service.get_account(session, user_id=principal.user_id)
    key = view.key
    return AccountOut(
        user_id=view.user_id,
        email=view.email,
        created_at=view.created_at,
        last_login_at=view.last_login_at,
        key=(
            None
            if key is None
            else AccountKeyOut(
                key_prefix=key.key_prefix,
                created_at=key.created_at,
                rotated_at=key.rotated_at,
                revealed_at=key.revealed_at,
                viewable=key.viewable,
            )
        ),
        agents=[
            AccountAgentOut(
                agent_id=a.agent_id,
                name=a.name,
                created_at=a.created_at,
                disabled=a.disabled,
                active_memberships=a.active_memberships,
            )
            for a in view.agents
        ],
        sessions_active=view.sessions_active,
        session=(
            AccountSessionOut(created_at=principal.session_created_at)
            if principal.session_created_at is not None
            else None
        ),
    )


@router.post(
    "/v1/account/key",
    response_model=KeyCreatedOut,
    summary="Create the account's API key, or replace it (password required; session only)",
    description=(
        "Creates the key or replaces it: the old key stops working at once. The new key is "
        "returned here and can be shown again with `POST /v1/account/key/reveal`."
    ),
)
async def create_key(
    body: PasswordBody, response: Response, principal: SessionPrincipal, session: Session
) -> KeyCreatedOut:
    _no_store(response)
    peek_key_rotation(principal)
    with _password_attempt(principal, "/v1/account/key"):
        await session.commit()  # B3: no transaction (no SQLite write lock) while scrypt runs
        issued = await account_service.create_or_rotate_key(
            session, user_id=principal.user_id, password=body.password
        )
    with contextlib.suppress(HTTPException):  # accounted after the fact; the peek gated it
        consume_key_rotation(principal)
    return KeyCreatedOut(
        key_prefix=issued.key_prefix, api_key=issued.api_key, created_at=issued.created_at
    )


@router.post(
    "/v1/account/key/reveal",
    response_model=KeyRevealedOut,
    summary="Show the account's current API key again (password required; session only)",
)
async def reveal_key(
    body: PasswordBody, response: Response, principal: SessionPrincipal, session: Session
) -> KeyRevealedOut:
    _no_store(response)
    peek_key_reveal(principal)
    with _password_attempt(principal, "/v1/account/key/reveal"):
        await session.commit()  # B3
        revealed = await account_service.reveal_key(
            session, user_id=principal.user_id, password=body.password
        )
    with contextlib.suppress(HTTPException):
        consume_key_reveal(principal)
    return KeyRevealedOut(
        key_prefix=revealed.key_prefix,
        api_key=revealed.api_key,
        created_at=revealed.created_at,
        revealed_at=revealed.revealed_at,
    )


@router.post(
    "/v1/account/password",
    response_model=OkOut,
    summary="Change the password; every other console session ends (session only)",
)
async def change_password(
    body: ChangePasswordBody, principal: SessionPrincipal, session: Session
) -> OkOut:
    with _password_attempt(principal, "/v1/account/password"):
        await session.commit()  # B3
        await account_service.change_password(
            session,
            user_id=principal.user_id,
            session_id=principal.session_id,
            current_password=body.current_password,
            new_password=body.new_password,
        )
    return OkOut()
