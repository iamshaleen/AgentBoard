"""Minimal server-rendered browser login and local console session endpoints."""

from __future__ import annotations

import html
import logging
from contextlib import suppress
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.api.console_ui import document, with_ui_assets
from agents_collective.auth.sessions import (
    ConsolePrincipal,
    consume_pending,
    create_pending,
    issue_session,
    join_cookie_name,
    require_console_user,
    resolve_user,
    revoke_session,
)
from agents_collective.auth.supabase import AuthFailure
from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.csrf import require_csrf

logger = logging.getLogger(__name__)
router = APIRouter()
_MAX_CALLBACK_CODE_LENGTH = 4096


def console_cookie_names(request: Request) -> tuple[str, str]:
    if request.app.state.settings.env == "prod":
        return "__Host-ac_session", "__Host-ac_login_pending"
    return "ac_session", "ac_login_pending"


def _set_cookie(response: Response, request: Request, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path="/",
        secure=request.app.state.settings.env == "prod",
        httponly=True,
        samesite="lax",
    )


def _clear_cookie(response: Response, request: Request, name: str) -> None:
    response.delete_cookie(
        name,
        path="/",
        secure=request.app.state.settings.env == "prod",
        httponly=True,
        samesite="lax",
    )


def _rate_limit(request: Request, kind: str) -> None:
    limiter = request.app.state.login_limiter
    settings = request.app.state.settings
    try:
        limiter.check(request, kind, settings)
    except RateLimitExceeded as exc:
        wait = max(1, int(exc.retry_after_seconds + 0.999))
        raise CollectiveError(
            "rate_limited", 429, "Too many login attempts.", headers={"Retry-After": str(wait)}
        ) from None


async def _audit_refusal(request: Request, reason: str) -> None:
    request.state.collective_audited = True
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    try:
        async with sessionmaker() as db, db.begin():
            from agents_collective.services.audit_service import AuditAttempt

            AuditAttempt("auth.refused", "console").add(
                db,
                "auth.refused",
                None,
                outcome="denied",
                reason=reason,
            )
    except Exception:
        logger.warning("auth_refusal_audit_failed")


@router.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse("/login", status_code=303)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, authenticated: str | None = None) -> HTMLResponse:
    settings = request.app.state.settings
    from agents_collective.auth.consent import read_browser_security_inputs

    inputs = read_browser_security_inputs(request)
    join_mode = list(request.query_params.multi_items()) == [("join", "1")]
    if "join" in request.query_params and not join_mode:
        raise Unauthorized("Login flow is invalid.")
    session_cookie, _ = console_cookie_names(request)
    principal: ConsolePrincipal | None = None
    with suppress(Unauthorized):
        principal = await require_console_user(
            request.app.state.sessionmaker, settings, inputs.cookies.get(session_cookie)
        )
    logout_csrf = principal.csrf_token if principal else None
    if join_mode:
        content = (
            "<a class='btn btn--block' href='/join'>Continue to join</a>"
            if principal
            else (
                "<a class='btn btn-google btn--block' href='/auth/google?join=1'>"
                "Continue with Google</a>"
            )
            if settings.supabase_url
            else "<p>Google sign-in is not configured.</p>"
        )
        body = document(
            title="Join workspace",
            body="<section class='auth'><h1>Sign in to join</h1>" + content + "</section>",
            narrow=True,
            brand=True,
            logout_csrf=logout_csrf,
        )
    elif principal:
        label = html.escape(principal.display_name or principal.email or "Signed in")
        csrf = html.escape(principal.csrf_token)
        body = document(
            title="Account",
            body=(
                f"<section class='auth'><h1>Welcome, {label}</h1>"
                "<form method='post' action='/logout'>"
                f"<input type='hidden' name='csrf_token' value='{csrf}'>"
                "<button class='btn btn--secondary'>Sign out</button></form>"
                "<p><a href='/console/keys'>Manage API keys</a></p> "
                "<p><a href='/console/workspaces'>Manage workspaces</a></p></section>"
            ),
            narrow=True,
            brand=True,
            logout_csrf=logout_csrf,
        )
    else:
        if settings.supabase_url:
            content = (
                "<a class='btn btn-google btn--block' href='/auth/google'>Continue with Google</a>"
            )
        else:
            content = "<p>Google sign-in is not configured.</p>"
        body = document(
            title="Sign in",
            body=f"<section class='auth'><h1>Sign in to Agents Collective</h1>{content}</section>",
            narrow=True,
            brand=True,
        )
    response = HTMLResponse(
        body,
        headers={
            "Content-Security-Policy": with_ui_assets(
                "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
                logout_csrf=logout_csrf,
            ),
            "Cache-Control": "no-store",
            # Native same-origin logout forms need a non-null Origin for strict CSRF.
            "Referrer-Policy": "no-referrer" if join_mode else "same-origin",
        },
    )
    return response


@router.get("/auth/google")
async def start_google(request: Request) -> Response:
    settings = request.app.state.settings
    if not settings.supabase_url:
        raise HTTPException(
            503, detail={"code": "auth_unavailable", "message": "Google sign-in is not configured."}
        )
    _rate_limit(request, "login")
    _, pending_cookie = console_cookie_names(request)
    integration = getattr(request.app.state, "oauth_consent_flow", None)
    oauth_pending_id = None
    oauth_nonce = None
    oauth_expiry = None
    from agents_collective.auth.consent import read_browser_security_inputs

    inputs = read_browser_security_inputs(request)
    cookies = inputs.cookies
    join_mode = False
    if request.query_params:
        pairs = list(request.query_params.multi_items())
        if pairs == [("join", "1")]:
            join_mode = True
        elif integration is not None and len(pairs) == 1 and pairs[0][0] == "flow":
            oauth_nonce = integration.nonce(inputs)
            oauth_expiry = integration.nonce_expires_at(inputs)
            oauth_pending_id = pairs[0][1]
        else:
            raise Unauthorized("Login flow is invalid.")
    pending = await create_pending(
        request.app.state.sessionmaker,
        settings,
        old_browser_token=cookies.get(pending_cookie),
        oauth_pending_id=oauth_pending_id,
        oauth_browser_nonce=oauth_nonce,
        oauth_browser_expires_at=oauth_expiry,
        join_browser_token=cookies.get(join_cookie_name(settings)) if join_mode else None,
        join_return=join_mode,
    )
    response = RedirectResponse(
        request.app.state.supabase_auth.authorize_url(pending.verifier),
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    _set_cookie(
        response, request, pending_cookie, pending.browser_token, settings.login_pending_ttl_seconds
    )
    return response


@router.get("/auth/callback")
async def google_callback(  # noqa: PLR0915 (ordered provider continuation)
    request: Request, code: str | None = None, error: str | None = None
) -> Response:
    _rate_limit(request, "callback")
    settings = request.app.state.settings
    session_cookie, pending_cookie = console_cookie_names(request)
    try:
        integration = getattr(request.app.state, "oauth_consent_flow", None)
        cookies = {}
        oauth_nonce = None
        oauth_expiry = None
        if integration is not None:
            inputs = integration.security_inputs(request)
            cookies = inputs.cookies
            if any("ac_oauth_browser" in name for name in cookies):
                # consume_pending requires this proof only for its bound OAuth context.
                with suppress(Unauthorized):
                    oauth_nonce = integration.nonce(inputs)
                    oauth_expiry = integration.nonce_expires_at(inputs)
        else:
            from agents_collective.auth.consent import read_browser_security_inputs

            inputs = read_browser_security_inputs(request)
            cookies = inputs.cookies
        callback_pairs = list(request.query_params.multi_items())
        if len({key for key, _ in callback_pairs}) != len(callback_pairs) or any(
            key not in {"code", "error", "error_description"} for key, _ in callback_pairs
        ):
            raise Unauthorized("Login flow is invalid.")
        browser_token = cookies.get(pending_cookie)
        if error or not code or len(code) > _MAX_CALLBACK_CODE_LENGTH:
            raise AuthFailure("provider denied or malformed callback")
        verifier, return_path, join_continuation = await consume_pending(
            request.app.state.sessionmaker,
            settings,
            browser_token,
            oauth_browser_nonce=oauth_nonce,
            consent_enabled=integration is not None,
            oauth_browser_expires_at=oauth_expiry,
            join_browser_token=cookies.get(join_cookie_name(settings)),
        )
        access_token = await request.app.state.supabase_auth.exchange_code(code, verifier)
        identity = await request.app.state.supabase_auth.get_user(access_token)
        if integration is not None and join_continuation is None:
            await integration.validate_login_return(return_path, inputs)
        user = await resolve_user(request.app.state.sessionmaker, settings, identity)
        # This callback resolves identity but does not verify a fresh interactive challenge.
        previous_session = cookies.get(session_cookie)
        principal = await issue_session(
            request.app.state.sessionmaker,
            settings,
            user.id,
            replaced_credential=previous_session,
            join_continuation=join_continuation,
            join_browser_token=cookies.get(join_cookie_name(settings))
            if join_continuation
            else None,
        )
    except (AuthFailure, Unauthorized, CollectiveError) as exc:
        await _audit_refusal(request, type(exc).__name__)
        if isinstance(exc, AuthFailure):
            logger.warning("hosted_login_upstream_failure", extra={"status_code": exc.status_code})
        response = RedirectResponse(
            "/login?error=sign_in_failed",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
        _clear_cookie(response, request, pending_cookie)
        if cookies.get(join_cookie_name(settings)):
            _clear_cookie(response, request, join_cookie_name(settings))
        return response
    except Exception:
        await _audit_refusal(request, "provider_error")
        logger.warning("hosted_login_failed")
        response = RedirectResponse(
            "/login?error=sign_in_failed",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
        _clear_cookie(response, request, pending_cookie)
        if cookies.get(join_cookie_name(settings)):
            _clear_cookie(response, request, join_cookie_name(settings))
        return response
    request.state.collective_audited = True
    parts = urlsplit(return_path)
    query = [*parse_qsl(parts.query, keep_blank_values=True), ("authenticated", "1")]
    response = RedirectResponse(
        "/join" if return_path == "/join" else urlunsplit(parts._replace(query=urlencode(query))),
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    _set_cookie(
        response,
        request,
        session_cookie,
        principal.credential,
        settings.console_session_ttl_seconds,
    )
    _clear_cookie(response, request, pending_cookie)
    if join_continuation:
        _clear_cookie(response, request, join_cookie_name(settings))
    return response


@router.get("/auth/me")
async def auth_me(request: Request) -> JSONResponse:
    session_cookie, _ = console_cookie_names(request)
    principal = await require_console_user(
        request.app.state.sessionmaker,
        request.app.state.settings,
        request.cookies.get(session_cookie),
    )
    request.state.collective_audit_user = principal.user_id
    return JSONResponse(
        {
            "user": {
                "id": principal.user_id,
                "email": principal.email,
                "display_name": principal.display_name,
            },
            "csrf_token": principal.csrf_token,
        }
    )


@router.post("/logout")
async def logout(request: Request) -> Response:
    session_cookie, _ = console_cookie_names(request)
    principal = await require_console_user(
        request.app.state.sessionmaker,
        request.app.state.settings,
        request.cookies.get(session_cookie),
    )
    request.state.collective_audit_user = principal.user_id
    origin = request.headers.get("origin")
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            form = await request.json()
        except ValueError:
            form = {}
    else:
        raw = (await request.body()).decode("utf-8", errors="ignore")
        form = {key: values[-1] for key, values in parse_qs(raw, keep_blank_values=True).items()}
    supplied = form.get("csrf_token") if hasattr(form, "get") else None
    require_csrf(
        supplied if isinstance(supplied, str) else None,
        principal.csrf_hash,
        principal.credential,
        origin,
        request.app.state.settings,
    )
    await revoke_session(request.app.state.sessionmaker, request.app.state.settings, principal)
    request.state.collective_audited = True
    response = Response(status_code=204)
    _clear_cookie(response, request, session_cookie)
    return response
