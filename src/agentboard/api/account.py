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

from agentboard.api.deps import ERROR_RESPONSES, Mail, ReadAgent, Session, SessionPrincipal
from agentboard.api.schemas import (
    AccountAgentOut,
    AccountKeyOut,
    AccountOut,
    AccountSessionOut,
    ChangePasswordBody,
    EmailTokenInfoOut,
    EmailTokenInspectBody,
    IssuedKeyOut,
    KeyCreatedOut,
    KeyRevealedOut,
    LoginBody,
    LoginOut,
    LogoutBody,
    OkOut,
    PasswordBody,
    PasswordResetConfirmBody,
    PasswordResetOut,
    PasswordResetRequestBody,
    ResendVerificationBody,
    SessionOut,
    SignupBody,
    SignupOut,
    VerifyEmailBody,
    VerifyEmailOut,
)
from agentboard.config import get_settings
from agentboard.errors import (
    DomainError,
    EmailAlreadyVerified,
    InvalidCredentials,
    InvalidEmail,
    MailUnavailable,
)
from agentboard.mail.dispatch import MailJob
from agentboard.security.auth import Principal, optional_credential_user_id
from agentboard.security.events import log_event
from agentboard.security.passwords import email_hash, normalise_email
from agentboard.security.rate_limit import (
    client_ip_of,
    consume_reset_email,
    consume_verify_email,
    enforce_email_token_limit,
    enforce_password_reset_limit,
    enforce_signup_limit,
    mark_login_ok,
    refund_key_reveal,
    refund_key_rotation,
    refund_login_failure,
    refund_password_reentry,
    refund_verify_email,
    reserve_key_reveal,
    reserve_key_rotation,
    reserve_login_attempt,
    reserve_login_failure,
    reserve_password_reentry,
)
from agentboard.services import account_service, email_service

router = APIRouter(tags=["account"], responses=ERROR_RESPONSES)
#: The email module's routes (verify, resend, reset, token inspect): registered by `wiring` only
#: when `EMAIL_FEATURES_ENABLED` (T-192); with it off they do not exist (404, not in OpenAPI).
email_router = APIRouter(tags=["account"], responses=ERROR_RESPONSES)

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
    spent; a right one, or an error that is known not to be a credential failure, gives it back.
    Anything else (a cancelled request whose scrypt thread is still checking the guess, an
    unexpected exception) keeps it spent: the guess may have been wrong (CR-3)."""
    reserve_password_reentry(principal)
    try:
        yield
    except account_service.PasswordChanged:
        # A reset or password change committed between the verify and the write (B-1): not a
        # wrong password, so the reservation is given back.
        log_event(
            "auth.password_reentry_failed",
            level=logging.WARNING,
            user_id=principal.user_id,
            route=route,
            reason="changed",
        )
        refund_password_reentry(principal)
        raise
    except InvalidCredentials:
        _reentry_failed(principal.user_id, route)
        raise
    except (DomainError, HTTPException):  # WeakPassword, KeyNotViewable, a 429 from an inner cap
        refund_password_reentry(principal)
        raise
    refund_password_reentry(principal)


@router.post(
    "/v1/auth/signup",
    response_model=SignupOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_signup_limit)],
    summary="Create an account (email + password); a confirmation link is mailed",
    description=(
        "Creates the account and its agent `default`, and returns a console session token. "
        "`create_api_key=true` also creates the account's API key (returned once here; it can be "
        "shown again on the Account page)."
    ),
)
async def signup(body: SignupBody, response: Response, session: Session, mail: Mail) -> SignupOut:
    _no_store(response)
    result = await account_service.signup(
        session, email=body.email, password=body.password, create_api_key=body.create_api_key
    )
    settings = get_settings()
    if settings.email_features_enabled and settings.mail_backend != "disabled":
        # CR-7 / T-192: with the email module off or no mailer there is nothing to send
        mail.enqueue(MailJob(kind="verify", user_id=result.user_id))
        with contextlib.suppress(HTTPException):  # a full bucket cannot happen on a new user
            consume_verify_email(result.user_id)
    key = result.api_key
    return SignupOut(
        email_verified_at=None,
        email_verification_required=get_settings().email_verification_required,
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
    reserve_login_attempt(request, ehash)  # every tier, all or nothing; flood mode: marker only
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
        if exc.failure_reason == "changed":  # the password was right; a reset won the race
            refund_login_failure(ip, ehash)
        raise
    refund_login_failure(ip, ehash)
    mark_login_ok(ehash)  # recognised in flood mode for 30 days (§18.11.12)
    return LoginOut(
        user_id=result.user_id,
        email=result.email,
        session=SessionOut(token=result.session.token, expires_at=result.session.expires_at),
        email_verified_at=result.email_verified_at,
        email_verification_required=settings.email_verification_required,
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
        email_verified_at=view.email_verified_at,
        email_verification_required=get_settings().email_verification_required,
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
    with _password_attempt(principal, "/v1/account/key"):
        # CR-9: the hourly cap is paid up front (after the re-entry reservation, so wrong-password
        # floods are cut by that bucket first) and refunded on any failure, so a parallel burst
        # cannot exceed it. Never refunded on cancellation: the rotation may have committed.
        reserve_key_rotation(principal)
        try:
            await session.commit()  # B3: no transaction (no SQLite write lock) while scrypt runs
            issued = await account_service.create_or_rotate_key(
                session,
                user_id=principal.user_id,
                password=body.password,
                session_id=principal.session_id,
            )
        except Exception:
            refund_key_rotation(principal)
            raise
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
    with _password_attempt(principal, "/v1/account/key/reveal"):
        reserve_key_reveal(principal)  # CR-9 (see create_key)
        try:
            await session.commit()  # B3
            revealed = await account_service.reveal_key(
                session,
                user_id=principal.user_id,
                password=body.password,
                session_id=principal.session_id,
            )
        except Exception:
            refund_key_reveal(principal)
            raise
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
    body: ChangePasswordBody, principal: SessionPrincipal, session: Session, mail: Mail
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
    if get_settings().email_features_enabled:  # no notice mail while the module is off (T-192)
        mail.enqueue(MailJob(kind="password_changed", user_id=principal.user_id))
    return OkOut()


@email_router.post(
    "/v1/auth/verify-email",
    response_model=VerifyEmailOut,
    dependencies=[Depends(enforce_email_token_limit)],
    summary="Confirm an email address with the token from the mailed link",
)
async def verify_email(
    body: VerifyEmailBody, request: Request, response: Response, session: Session
) -> VerifyEmailOut:
    _no_store(response)

    async def credential() -> str | None:
        return await optional_credential_user_id(request, session)

    verified_at = await email_service.verify_email(
        session, body.token, credential_user_id=credential
    )
    return VerifyEmailOut(email_verified_at=verified_at)


@email_router.post(
    "/v1/auth/email-token/inspect",
    response_model=EmailTokenInfoOut,
    dependencies=[Depends(enforce_email_token_limit)],
    summary="Which account a mailed verify / reset link belongs to (writes nothing)",
)
async def inspect_email_token(
    body: EmailTokenInspectBody, response: Response, session: Session
) -> EmailTokenInfoOut:
    _no_store(response)
    info = await email_service.inspect_email_token(session, body.token)
    return EmailTokenInfoOut(
        purpose=info.purpose,
        email=info.email,
        expires_at=info.expires_at,
        already_confirmed=info.already_confirmed,
    )


@email_router.post(
    "/v1/account/email/resend-verification",
    response_model=OkOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send the confirmation mail again (session only)",
)
async def resend_verification(
    principal: SessionPrincipal,
    mail: Mail,
    body: ResendVerificationBody | None = None,
) -> OkOut:
    del body
    if get_settings().mail_backend == "disabled":
        raise MailUnavailable
    if principal.email_verified:
        raise EmailAlreadyVerified
    consume_verify_email(principal.user_id)
    if not mail.enqueue(MailJob(kind="verify", user_id=principal.user_id)):
        refund_verify_email(principal.user_id)  # CR-11: a dropped job costs no quota
    return OkOut()


@email_router.post(
    "/v1/auth/password-reset",
    response_model=OkOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ask for a password-reset mail (always 202; never says whether the account exists)",
)
async def request_password_reset(
    body: PasswordResetRequestBody, request: Request, mail: Mail
) -> OkOut:
    settings = get_settings()
    if settings.mail_backend == "disabled":
        raise MailUnavailable  # identical for every email: no enumeration (N-4)
    try:
        address: str | None = normalise_email(body.email)
        ehash: str | None = email_hash(address or "", pepper=settings.api_key_pepper)
    except InvalidEmail:
        address, ehash = None, None
    shed = await enforce_password_reset_limit(request, ehash)
    if address is None or ehash is None:
        raise InvalidEmail  # 422; says nothing about accounts
    if shed:  # flood mode, no recent sign-in: the identical 202, no mail (§18.11.12)
        log_event(
            "mail.suppressed", level=logging.INFO, kind="reset", email_hash=ehash, reason="flood"
        )
        return OkOut()
    if not consume_reset_email(ehash):
        log_event(
            "mail.suppressed", level=logging.INFO, kind="reset", email_hash=ehash, reason="rate"
        )
        return OkOut()
    mail.enqueue(MailJob(kind="reset", email=address))  # no database access on this path
    return OkOut()


@email_router.post(
    "/v1/auth/password-reset/confirm",
    response_model=PasswordResetOut,
    dependencies=[Depends(enforce_email_token_limit)],
    summary="Set a new password with the token from the reset mail",
)
async def confirm_password_reset(
    body: PasswordResetConfirmBody, response: Response, session: Session, mail: Mail
) -> PasswordResetOut:
    _no_store(response)
    result = await email_service.confirm_password_reset(
        session,
        token=body.token,
        new_password=body.new_password,
        revoke_api_key=body.revoke_api_key,
    )
    mail.enqueue(MailJob(kind="password_changed", user_id=result.user_id))
    return PasswordResetOut(api_key_cleared=result.api_key_cleared)
