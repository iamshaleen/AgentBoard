"""Cookie-only owner metadata and natural same-origin CSRF-protected forms."""

from __future__ import annotations

import html
import json
import re
from urllib.parse import parse_qs

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from agents_collective.auth.api_keys import (
    issue_api_key,
    list_api_keys,
    revoke_api_key,
    safe_credential_call,
)
from agents_collective.auth.login import console_cookie_names
from agents_collective.auth.principal import reject_query_credentials
from agents_collective.auth.sessions import ConsolePrincipal, require_console_user
from agents_collective.errors import RateLimited, Unauthorized, ValidationFailed
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.csrf import require_csrf

router = APIRouter()
_MAX_FORM_BYTES = 4096
_HTML_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; form-action 'self'; " "base-uri 'none'; frame-ancestors 'none'"
    ),
}


async def _console_owner(request: Request) -> ConsolePrincipal:
    reject_query_credentials(request)
    try:
        request.app.state.console_key_limiter.check_console_keys(
            request, request.app.state.settings
        )
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    cookie, _ = console_cookie_names(request)
    principal = await safe_credential_call(
        lambda: require_console_user(
            request.app.state.sessionmaker, request.app.state.settings, request.cookies.get(cookie)
        )
    )

    request.state.collective_audit_user = principal.user_id
    return principal


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationFailed()
        result[key] = value
    return result


async def _parse_key_input(  # noqa: PLR0912 (bounded strict representation parser)
    request: Request, *, revoke: bool = False
) -> tuple[dict[str, object], bool]:
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    raw = await request.body()
    if len(raw) > _MAX_FORM_BYTES:
        raise ValidationFailed()
    form = media == "application/x-www-form-urlencoded"
    try:
        text = raw.decode("utf-8", errors="strict")
        if form:
            if re.search(r"%(?![0-9A-Fa-f]{2})", text):
                raise ValidationFailed()
            parsed = parse_qs(
                text,
                keep_blank_values=True,
                strict_parsing=True,
                max_num_fields=4,
                encoding="utf-8",
                errors="strict",
            )
            if any(len(values) != 1 for values in parsed.values()):
                raise ValidationFailed()
            data: object = {key: values[0] for key, values in parsed.items()}
        elif media == "application/json":
            data = json.loads(text, object_pairs_hook=_unique_pairs)
        else:
            raise ValidationFailed()
    except (ValueError, UnicodeError):
        raise ValidationFailed() from None
    if not isinstance(data, dict) or set(data) - (
        {"csrf_token"} if revoke else {"name", "expires_in_days", "csrf_token"}
    ):
        raise ValidationFailed()
    if not revoke and "name" not in data:
        raise ValidationFailed()
    if form and "expires_in_days" in data:
        value = data["expires_in_days"]
        if value == "":
            del data["expires_in_days"]  # an empty optional native form field means omitted
        elif isinstance(value, str) and value.isascii() and value.isdecimal():
            data["expires_in_days"] = int(value)
        else:
            raise ValidationFailed()
    return data, form


def _csrf(request: Request, owner: ConsolePrincipal, data: dict[str, object]) -> None:
    supplied = data.get("csrf_token")
    origins = request.headers.getlist("origin")
    require_csrf(
        supplied if isinstance(supplied, str) else None,
        owner.csrf_hash,
        owner.credential,
        origins[0] if len(origins) == 1 else None,
        request.app.state.settings,
    )


def _page(body: str, *, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html><head><meta charset='utf-8'><title>API keys</title></head>"
        f"<body><main>{body}</main></body></html>",
        status_code=status_code,
        headers=_HTML_HEADERS,
    )


@router.get("/console/keys", response_model=None)
async def keys_page(request: Request) -> Response:
    try:
        owner = await _console_owner(request)
    except Unauthorized:
        return RedirectResponse("/login", status_code=303)
    keys = await list_api_keys(
        request.app.state.sessionmaker, request.app.state.settings, owner.user_id
    )
    csrf = html.escape(owner.csrf_token, quote=True)
    hidden = f"<input type='hidden' name='csrf_token' value='{csrf}'>"
    rows = ""
    for key in keys:
        meta = key.as_dict()
        description = html.escape(json.dumps(meta))
        key_id = html.escape(key.id, quote=True)
        rows += (
            f"<li><pre>{description}</pre><form method='post' "
            f"action='/console/api/api-keys/{key_id}/revoke'>"
            f"{hidden}<button>Revoke</button></form></li>"
        )
    return _page(
        "<h1>API keys</h1><a href='/login'>Account</a><ul>" + rows + "</ul>"
        "<form method='post' action='/console/api/api-keys'>"
        + hidden
        + "<label>Name <input name='name' required maxlength='40'></label>"
        "<label>Lifetime in days <input name='expires_in_days' type='number' min='1' "
        f"max='{request.app.state.settings.api_key_max_ttl_days}'></label>"
        "<button>Create API key</button></form>"
    )


@router.get("/console/api/api-keys")
async def list_keys(request: Request) -> JSONResponse:
    owner = await _console_owner(request)
    keys = await list_api_keys(
        request.app.state.sessionmaker, request.app.state.settings, owner.user_id
    )
    return JSONResponse({"api_keys": [key.as_dict() for key in keys]})


@router.post("/console/api/api-keys", response_model=None)
async def create_key(request: Request) -> Response:
    owner = await _console_owner(request)
    data, form = await _parse_key_input(request)
    _csrf(request, owner, data)
    issued = await issue_api_key(
        request.app.state.sessionmaker,
        request.app.state.settings,
        owner.user_id,
        data["name"],
        expires_in_days=data.get("expires_in_days", ...),
    )
    request.state.collective_audited = True
    if form:
        return _page(
            "<h1>API key created</h1><p>Copy this key now. It is shown once.</p><pre>"
            + html.escape(issued.full_key)
            + "</pre><p>"
            + html.escape(issued.metadata.id)
            + " · "
            + html.escape(issued.metadata.expires_at.isoformat())
            + "</p><a href='/console/keys'>Manage API keys</a>",
            status_code=201,
        )
    return JSONResponse({**issued.metadata.as_dict(), "full_key": issued.full_key}, status_code=201)


@router.post("/console/api/api-keys/{key_id}/revoke", response_model=None)
async def revoke_key(request: Request, key_id: str) -> Response:
    owner = await _console_owner(request)
    data, form = await _parse_key_input(request, revoke=True)
    _csrf(request, owner, data)
    await revoke_api_key(
        request.app.state.sessionmaker, request.app.state.settings, owner.user_id, key_id
    )
    request.state.collective_audited = True
    if form:
        return RedirectResponse("/console/keys", status_code=303)
    return Response(status_code=204)
