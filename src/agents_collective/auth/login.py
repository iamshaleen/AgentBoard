"""Minimal server-rendered browser login and local console session endpoints."""

from __future__ import annotations

import html
import logging
from contextlib import suppress
from urllib.parse import parse_qs
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.sessions import (
    ConsolePrincipal,
    consume_pending,
    create_pending,
    issue_session,
    require_console_user,
    resolve_user,
    revoke_session,
)
from agents_collective.auth.supabase import AuthFailure
from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.models import Audit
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
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    try:
        async with sessionmaker() as db, db.begin():
            db.add(
                Audit(
                    id=str(uuid4()),
                    at=utcnow(),
                    actor_user=None,
                    action="auth.refused",
                    target=None,
                    detail={"reason": reason[:64]},
                )
            )
    except Exception:
        logger.warning("auth_refusal_audit_failed")


@router.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse("/login", status_code=303)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, authenticated: str | None = None) -> HTMLResponse:
    settings = request.app.state.settings
    session_cookie, _ = console_cookie_names(request)
    principal: ConsolePrincipal | None = None
    with suppress(Unauthorized):
        principal = await require_console_user(
            request.app.state.sessionmaker, settings, request.cookies.get(session_cookie)
        )
    if principal:
        label = html.escape(principal.display_name or principal.email or "Signed in")
        csrf = html.escape(principal.csrf_token)
        body = (
            f"<!doctype html><html><head><meta charset='utf-8'><title>Collective</title></head>"
            f"<body><main><h1>Welcome, {label}</h1><form method='post' action='/logout'>"
            f"<input type='hidden' name='csrf_token' value='{csrf}'>"
            "<button>Sign out</button></form><a href='/console/keys'>Manage API keys</a>"
            "</main></body></html>"
        )
    else:
        if settings.supabase_url:
            content = "<a href='/auth/google'>Continue with Google</a>"
        else:
            content = "<p>Google sign-in is not configured.</p>"
        body = (
            "<!doctype html><html><head><meta charset='utf-8'><title>Sign in</title></head>"
            f"<body><main><h1>Sign in to Collective</h1>{content}</main></body></html>"
        )
    response = HTMLResponse(
        body,
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'none'; form-action 'self'; "
                "base-uri 'none'; frame-ancestors 'none'"
            ),
            "Cache-Control": "no-store",
            # Native same-origin logout forms need a non-null Origin for strict CSRF.
            "Referrer-Policy": "same-origin",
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
    pending = await create_pending(
        request.app.state.sessionmaker,
        settings,
        old_browser_token=request.cookies.get(pending_cookie),
    )
    response = RedirectResponse(
        request.app.state.supabase_auth.authorize_url(pending.verifier), status_code=302
    )
    _set_cookie(
        response, request, pending_cookie, pending.browser_token, settings.login_pending_ttl_seconds
    )
    return response


@router.get("/auth/callback")
async def google_callback(
    request: Request, code: str | None = None, error: str | None = None
) -> Response:
    _rate_limit(request, "callback")
    settings = request.app.state.settings
    session_cookie, pending_cookie = console_cookie_names(request)
    browser_token = request.cookies.get(pending_cookie)
    try:
        if error or not code or len(code) > _MAX_CALLBACK_CODE_LENGTH:
            raise AuthFailure("provider denied or malformed callback")
        verifier, return_path = await consume_pending(
            request.app.state.sessionmaker, settings, browser_token
        )
        access_token = await request.app.state.supabase_auth.exchange_code(code, verifier)
        identity = await request.app.state.supabase_auth.get_user(access_token)
        user = await resolve_user(request.app.state.sessionmaker, settings, identity)
        previous_session = request.cookies.get(session_cookie)
        principal = await issue_session(
            request.app.state.sessionmaker, settings, user.id, replaced_credential=previous_session
        )
    except (AuthFailure, Unauthorized, CollectiveError) as exc:
        await _audit_refusal(request, type(exc).__name__)
        if isinstance(exc, AuthFailure):
            logger.warning("hosted_login_upstream_failure", extra={"status_code": exc.status_code})
        response = RedirectResponse("/login?error=sign_in_failed", status_code=303)
        _clear_cookie(response, request, pending_cookie)
        return response
    except Exception:
        await _audit_refusal(request, "provider_error")
        logger.warning("hosted_login_failed")
        response = RedirectResponse("/login?error=sign_in_failed", status_code=303)
        _clear_cookie(response, request, pending_cookie)
        return response
    response = RedirectResponse(return_path + "?authenticated=1", status_code=303)
    _set_cookie(
        response,
        request,
        session_cookie,
        principal.credential,
        settings.console_session_ttl_seconds,
    )
    _clear_cookie(response, request, pending_cookie)
    return response


@router.get("/auth/me")
async def auth_me(request: Request) -> JSONResponse:
    session_cookie, _ = console_cookie_names(request)
    principal = await require_console_user(
        request.app.state.sessionmaker,
        request.app.state.settings,
        request.cookies.get(session_cookie),
    )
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
    response = Response(status_code=204)
    _clear_cookie(response, request, session_cookie)
    return response
