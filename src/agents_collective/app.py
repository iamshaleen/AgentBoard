# Copied from src/agentboard/app.py at 9f1069e (ledger rows A1-A9); maintained independently.
"""Application factory for Agents Collective (plan P1.9, P1-T09).

`create_app(settings)` builds the FastAPI app with the edge middlewares (security headers,
request id, host allow-list, body-size limit), the section 12.3 error envelope on every failure
path, and the health routes `GET /healthz` and `GET /readyz`. Startup refuses a database that is
not at the migration head.

Middleware order, outermost first: security headers, request id, host allow-list, body-size limit.
The edge code is copied from AgentBoard's app module (ledger rows A1-A9) with AgentBoard-only names
substituted as the plan's table says.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from http import HTTPStatus
from typing import Any, Final
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agents_collective.api.account import router as account_router
from agents_collective.api.console_agents import router as console_agents_router
from agents_collective.api.console_erasure import router as console_erasure_router
from agents_collective.api.console_keys import router as console_keys_router
from agents_collective.api.console_members import router as console_members_router
from agents_collective.api.console_privacy import router as console_privacy_router
from agents_collective.api.console_ui import router as console_ui_router
from agents_collective.api.console_ui import with_ui_assets
from agents_collective.api.console_workspaces import router as console_workspaces_router
from agents_collective.api.join import router as join_router
from agents_collective.api.schemas import TASK_SUBMIT_WIRE_BYTES
from agents_collective.auth.login import router as login_router
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.routes import mount_auth, oauth_lifespan
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import CollectiveSettings, get_settings
from agents_collective.db import build_engine
from agents_collective.db_posture import (
    AuditEnqueuePostureError,
    DatabaseRoleError,
    check_audit_enqueue_posture,
    check_runtime_posture,
)
from agents_collective.errors import (
    CollectiveError,
    ErrorParts,
    SchemaNotAtHead,
    ValidationFailed,
    error_envelope,
)
from agents_collective.logging import set_request_id
from agents_collective.mcp_server import mount as mount_mcp
from agents_collective.migrations import check_revision
from agents_collective.security.rate_limit import Limiter
from agents_collective.services.audit_service import mount_http_audit
from agents_collective.services.restore_service import verify_restore

logger = logging.getLogger(__name__)

_REQUEST_ID_HEADER = "X-Request-Id"
_REQUEST_ID_RE: Final = re.compile(r"[A-Za-z0-9._-]{8,64}")

#: Cap on the number of validation problems echoed back (an attacker controls the size).
_MAX_VALIDATION_ERRORS: Final = 50

#: Default `Content-Security-Policy` for non-HTML responses (SEC-10).
_API_CSP: Final = "default-src 'none'; frame-ancestors 'none'"
_HSTS: Final = "max-age=31536000"
_PERMISSIONS_POLICY: Final = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

_TOO_LARGE_MESSAGE: Final = "Request body exceeds the maximum allowed size."
_TASK_SUBMIT_PATH: Final = re.compile(
    r"/console/api/workspaces/[0-9a-f-]{36}/tasks/[0-9a-f-]{36}/submit"
)

#: Fallback `code` values for exceptions raised without an explicit
#: `{"code": ..., "message": ...}` detail (e.g. FastAPI's own `HTTPException(404)`).
_DEFAULT_CODES_BY_STATUS: Final[dict[int, str]] = {
    400: "invalid_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "request_too_large",
    422: "invalid_request",
    429: "rate_limited",
}

#: Edge-only error codes. They are NOT in the P1.8 registry (`errors.py`) and are kept as
#: literals, copied from AgentBoard's edge: the host check (`invalid_host`), the body cap
#: (`request_too_large`), the unhandled-error handler (`internal_error`) and the status fallbacks
#: above (plus `error`).
#: Plan-silent: the planner should decide whether to register them in `errors.py`.
EDGE_ONLY_CODES: Final = frozenset(
    {
        *_DEFAULT_CODES_BY_STATUS.values(),
        "error",
        "invalid_host",
        "request_too_large",
        "internal_error",
    }
    # The 401, 404 and 429 fallbacks are the registered `unauthorized`, `not_found` and
    # `rate_limited` codes (errors.py).
    - {"not_found", "rate_limited", "unauthorized"}
)


class RequestBodyTooLarge(HTTPException):
    """The request body exceeded `MAX_REQUEST_BODY_BYTES` (`413 request_too_large`).

    An `HTTPException` subclass so FastAPI's body parser re-raises it unchanged instead
    of converting it into a generic parse error."""

    def __init__(self) -> None:
        super().__init__(
            status_code=413,
            detail={"code": "request_too_large", "message": _TOO_LARGE_MESSAGE},
        )


def _envelope_json(
    code: str, message: str, request_id: str | None, details: Mapping[str, Any] | None = None
) -> bytes:
    # The envelope has no status field; `error_envelope` does not read `ErrorParts.status`.
    parts = ErrorParts(code=code, status=0, message=message, details=dict(details or {}))
    return json.dumps(error_envelope(parts, request_id)).encode()


def apply_security_headers(headers: MutableHeaders, *, hsts: bool) -> None:
    """Add the security headers to `headers` **only where absent** (Amendment U-5, AM-2).

    Every header below is set-if-absent, so a route that sets its own (the console
    console's strict CSP with Trusted Types and `Cache-Control: no-cache`, the HTML
    pages' hashed-style CSP, `/llms.txt`'s and `/skill.md`'s public cache header) is never
    overwritten.

    `Content-Security-Policy` is only defaulted for non-HTML responses (HTML pages carry
    their own hashed-style CSP); HSTS only when `hsts` (`ENV=prod`).
    """
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Cache-Control", "no-store")
    headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    headers.setdefault("Permissions-Policy", _PERMISSIONS_POLICY)
    if not headers.get("content-type", "").lower().startswith("text/html"):
        headers.setdefault("Content-Security-Policy", _API_CSP)
    if hsts:
        headers.setdefault("Strict-Transport-Security", _HSTS)


def _raw_header(scope: Scope, name: bytes) -> str | None:
    """First value of header `name` (lower-case bytes) from the raw ASGI header list."""
    for key, value in scope.get("headers", ()):
        if key == name:
            return str(value.decode("latin-1"))
    return None


def _request_id_of_scope(scope: Scope) -> str | None:
    state = scope.get("state")
    if isinstance(state, dict):
        value = state.get("request_id")
        return value if isinstance(value, str) else None
    return None


async def _send_json_error(
    scope: Scope,
    send: Send,
    status_code: int,
    code: str,
    message: str,
    *,
    details: Mapping[str, Any] | None = None,
    extra_headers: Sequence[tuple[bytes, bytes]] = (),
) -> None:
    """Send a complete §12.3 error response straight to `send` (no framework involved)."""
    body = _envelope_json(code, message, _request_id_of_scope(scope), details)
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        *extra_headers,
    ]
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


async def _send_too_large(scope: Scope, send: Send) -> None:
    await _send_json_error(
        scope,
        send,
        413,
        "request_too_large",
        _TOO_LARGE_MESSAGE,
        extra_headers=[(b"connection", b"close")],
    )


# --------------------------------------------------------------------------------------
# Pure ASGI middlewares
# --------------------------------------------------------------------------------------


class RestoreGateMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not getattr(
            scope["app"].state, "restore_gate_passed", False
        ):
            await _send_json_error(
                scope,
                send,
                HTTPStatus.SERVICE_UNAVAILABLE,
                "restore_not_verified",
                "Database restore has not been verified.",
                extra_headers=((b"cache-control", b"no-store"),),
            )
            return
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Set-if-absent security headers on every HTTP response (SEC-10, AM-2)."""

    def __init__(self, app: ASGIApp, *, hsts: bool = False) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                headers = MutableHeaders(scope=message)
                apply_security_headers(headers, hsts=self.hsts)
                path = scope.get("path", "")
                is_html = headers.get("content-type", "").lower().startswith("text/html")
                if (
                    path.startswith("/join/")
                    or path == "/join"
                    or (path.startswith("/console/api/workspaces/") and "/invites" in path)
                ):
                    headers["Cache-Control"] = "no-store"
                    headers["Referrer-Policy"] = "no-referrer"
                    policy = (
                        "default-src 'none'; script-src 'self'; connect-src 'self'; "
                        "form-action 'self'; "
                        "base-uri 'none'; frame-ancestors 'none'"
                    )
                    headers["Content-Security-Policy"] = (
                        with_ui_assets(policy) if is_html else policy
                    )
                elif path.startswith("/console/workspaces/") and path.endswith("/invites"):
                    headers["Cache-Control"] = "no-store"
                    policy = (
                        "default-src 'none'; script-src 'self'; connect-src 'self'; "
                        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
                    )
                    headers["Content-Security-Policy"] = (
                        with_ui_assets(policy) if is_html else policy
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RequestIdMiddleware:
    """Validate/generate the request id and bind it for the request's lifetime (SEC-16)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = _raw_header(scope, b"x-request-id")
        if incoming is not None and _REQUEST_ID_RE.fullmatch(incoming):
            request_id = incoming
        else:
            request_id = f"req_{uuid.uuid4().hex}"
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                MutableHeaders(scope=message)[_REQUEST_ID_HEADER] = request_id
            await send(message)

        set_request_id(request_id)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            set_request_id(None)


def _host_without_port(host: str) -> str:
    """The lower-cased hostname of a `Host` header value (port stripped, IPv6 aware)."""
    host = host.strip().lower()
    if host.startswith("["):  # [::1]:8000
        end = host.find("]")
        return host[: end + 1] if end != -1 else host
    name, sep, port = host.rpartition(":")
    return name if sep and port.isdigit() else host


class HostCheckMiddleware:
    """`ALLOWED_HOSTS` allow-list with the envelope (`400 invalid_host`), SEC-17."""

    def __init__(
        self, app: ASGIApp, *, allowed_hosts: Sequence[str], public_base_url: str | None = None
    ) -> None:
        self.app = app
        self.public_host = urlsplit(public_base_url).netloc if public_base_url else None
        self.public_origin = public_base_url
        allowed = [host.strip().lower() for host in allowed_hosts if host.strip()]
        self.allow_any = "*" in allowed
        self.exact = frozenset(host for host in allowed if not host.startswith("*."))
        self.suffixes = tuple(host[1:] for host in allowed if host.startswith("*."))

    def _allowed(self, host_header: str | None) -> bool:
        if self.allow_any:
            return True
        if not host_header:
            return False
        host = _host_without_port(host_header)
        return host in self.exact or host.endswith(self.suffixes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and self.public_host is not None
            and (
                scope.get("path")
                in {
                    "/register",
                    "/authorize",
                    "/token",
                    "/revoke",
                    "/mcp",
                    "/a2a/v1",
                    "/.well-known/agent-card.json",
                }
                or scope.get("path", "").startswith(("/.well-known/oauth-", "/oauth/consent"))
            )
        ):
            hosts = [
                v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == b"host"
            ]
            origins = [
                v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == b"origin"
            ]
            if hosts != [self.public_host]:
                await _send_json_error(scope, send, 400, "invalid_host", "Invalid Host header.")
                return
            if (
                origins
                and origins != [self.public_origin]
                and not scope.get("path", "").startswith("/oauth/consent")
            ):
                # Consent retains D's own fixed local400 rejection contract.
                await _send_json_error(scope, send, 403, "forbidden", "Invalid Origin header.")
                return
        if scope["type"] == "http" and not self._allowed(_raw_header(scope, b"host")):
            await _send_json_error(scope, send, 400, "invalid_host", "Invalid Host header.")
            return
        await self.app(scope, receive, send)


class BodyLimitMiddleware:
    """Streaming request-body cap with bounded classification of larger MCP calls."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    def _declared_length(self, scope: Scope) -> int | None:
        raw = _raw_header(scope, b"content-length")
        if raw is None:
            return None
        try:
            return int(raw)
        except ValueError:
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = self._declared_length(scope)
        path = scope.get("path", "")
        posting = scope.get("method") == "POST"
        mcp_preflight = (
            posting and path == "/mcp" and (declared is None or declared > self.max_bytes)
        )
        limit = (
            max(self.max_bytes, TASK_SUBMIT_WIRE_BYTES)
            if mcp_preflight or (posting and _TASK_SUBMIT_PATH.fullmatch(path))
            else self.max_bytes
        )
        if declared is not None and declared > limit:
            await _send_too_large(scope, send)  # fast path: the body is never read
            return

        received = 0
        exceeded = False
        response_started = False
        suppress_rest = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            if exceeded:
                raise RequestBodyTooLarge
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise RequestBodyTooLarge
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started, suppress_rest
            if suppress_rest:
                return
            if message["type"] == "http.response.start":
                if exceeded and not response_started:
                    # Whatever the application (or a library it called) made of the
                    # aborted read, the client is told the truth: 413.
                    suppress_rest = True
                    response_started = True
                    await _send_too_large(scope, send)
                    return
                response_started = True
            await send(message)

        try:
            if mcp_preflight:
                await self._mcp_request(scope, counting_receive, guarded_send)
            else:
                await self.app(scope, counting_receive, guarded_send)
        except RequestBodyTooLarge:
            if not response_started:
                response_started = True
                await _send_too_large(scope, send)
        except Exception:
            if exceeded and not response_started:
                await _send_too_large(scope, send)  # the abort caused it; the client is at fault
            else:
                raise

    async def _mcp_request(self, scope: Scope, receive: Receive, send: Send) -> None:
        # The SDK buffers JSON too. Inspect only the larger or lengthless MCP bodies
        # so existing tools retain their ingress cap even with chunked requests.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if not message.get("more_body", False):
                break
        if len(body) > self.max_bytes and not _is_mcp_submit(body):
            await _send_too_large(scope, send)
            return
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


def _is_mcp_submit(body: bytearray) -> bool:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError
        return fields

    try:
        envelope = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return False
    if (
        not isinstance(envelope, dict)
        or envelope.get("jsonrpc") != "2.0"
        or envelope.get("method") != "tools/call"
    ):
        return False
    params = envelope.get("params")
    return (
        isinstance(params, dict)
        and params.get("name") == "task_submit"
        and isinstance(params.get("arguments"), dict)
    )


# --------------------------------------------------------------------------------------
# Exception handlers
# --------------------------------------------------------------------------------------


def _request_id_of(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def _error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str | None,
    details: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    parts = ErrorParts(code=code, status=status_code, message=message, details=dict(details or {}))
    return JSONResponse(
        status_code=status_code,
        content=error_envelope(parts, request_id),
        headers=dict(headers) if headers else None,
    )


def render_validation_errors(errors: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The single renderer of pydantic/FastAPI validation problems (SEC-14, CR-9 c).

    Keeps only `loc`, `msg` and `type`: the offending `input`, the `ctx` (which can carry
    the caller's value or an exception object) and the docs `url` are never echoed. At
    most `_MAX_VALIDATION_ERRORS` entries are returned.
    """
    rendered: list[dict[str, Any]] = []
    for error in errors[:_MAX_VALIDATION_ERRORS]:
        loc = error.get("loc", ())
        rendered.append(
            {
                "loc": [part if isinstance(part, int) else str(part) for part in loc],
                "msg": str(error.get("msg", "")),
                "type": str(error.get("type", "")),
            }
        )
    return rendered


def _domain_error_response(exc: CollectiveError, request_id: str | None) -> JSONResponse:
    return _error_response(exc.status, exc.code, exc.message, request_id, exc.details, exc.headers)


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover - defensive
        raise exc
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        code = str(detail["code"])
        message = str(detail["message"])
        raw_details = detail.get("details")
        details = raw_details if isinstance(raw_details, dict) else None
    else:
        code = _DEFAULT_CODES_BY_STATUS.get(exc.status_code, "error")
        message = str(detail) if detail else code
        details = None
    # `exc.headers` (e.g. `Retry-After` on 429, `Allow` on 405) is forwarded (CR-21).
    return _error_response(
        exc.status_code, code, message, _request_id_of(request), details, exc.headers
    )


async def _domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, CollectiveError):  # pragma: no cover - defensive
        raise exc
    return _domain_error_response(exc, _request_id_of(request))


async def _validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover - defensive
        raise exc
    request_id = _request_id_of(request)
    try:
        errors = exc.errors()
    except RecursionError:
        return _recursion_response(request_id)
    for error in errors:
        ctx = error.get("ctx")
        inner = ctx.get("error") if isinstance(ctx, dict) else None
        if isinstance(inner, CollectiveError):
            # A typed domain error raised inside a pydantic validator: render it as itself.
            return _domain_error_response(inner, request_id)
    # Every other validation failure is `validation_failed`.
    return _error_response(
        ValidationFailed.STATUS,
        ValidationFailed.CODE,
        "Request validation failed.",
        request_id,
        {"errors": render_validation_errors(errors)},
    )


def _recursion_response(request_id: str | None) -> JSONResponse:
    error = ValidationFailed("Request could not be processed.")
    return _error_response(error.status, error.code, error.message, request_id)


async def _recursion_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Pathologically nested input (e.g. 5000-level JSON) is a `422`, not a `500` (SEC-14)."""
    return _recursion_response(_request_id_of(request))


def _make_unhandled_exception_handler(hsts: bool) -> Any:
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> Response:
        """`ServerErrorMiddleware` sits outside the user middlewares, so this handler sets
        `X-Request-Id` and the security headers itself (CR-21)."""
        request_id = _request_id_of(request)
        set_request_id(request_id)  # the edge middleware has already unwound its binding
        try:
            logger.error("unhandled_exception", exc_info=exc)
        finally:
            set_request_id(None)
        response = _error_response(
            500, "internal_error", "An unexpected error occurred.", request_id
        )
        if request_id is not None:
            response.headers[_REQUEST_ID_HEADER] = request_id
        apply_security_headers(response.headers, hsts=hsts)
        return response

    return _unhandled_exception_handler


# --------------------------------------------------------------------------------------
# Composition
# --------------------------------------------------------------------------------------


# --------------------------------------------------------------------------------------
# Application factory and readiness
# --------------------------------------------------------------------------------------


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Refuse to start on a database that is not at head; dispose the engine on shutdown."""
    ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    stop = asyncio.Event()
    app.state.restore_gate_passed = False

    async def own_resources() -> None:
        # SDK task-group cancel scopes must enter/exit in one task, including ASGI test hosts.
        try:
            async with AsyncExitStack() as stack:
                stack.push_async_callback(app.state.engine.dispose)
                stack.push_async_callback(app.state.supabase_auth.close)
                await check_revision(app.state.engine)
                await check_audit_enqueue_posture(
                    app.state.engine, managed=app.state.settings.enforce_db_roles
                )
                if app.state.settings.enforce_db_roles:
                    await check_runtime_posture(app.state.engine)
                if app.state.settings.restore_gate_enabled:
                    await verify_restore(app.state.engine, app.state.settings)
                await stack.enter_async_context(oauth_lifespan(app.state.oauth_store))
                sdk_app = app.state.mcp_sdk_app
                await stack.enter_async_context(sdk_app.router.lifespan_context(sdk_app))
                app.state.restore_gate_passed = True
                ready.set_result(None)
                await stop.wait()
        except BaseException as error:
            if not ready.done():
                ready.set_exception(error)
            raise

    owner = asyncio.create_task(own_resources(), name="collective-lifespan")
    try:
        await asyncio.shield(ready)
        yield
    finally:
        app.state.restore_gate_passed = False
        stop.set()
        await owner


async def _readyz(request: Request) -> JSONResponse:
    posture = None
    try:
        await check_revision(request.app.state.engine)
        await check_audit_enqueue_posture(
            request.app.state.engine, managed=request.app.state.settings.enforce_db_roles
        )
        if request.app.state.settings.enforce_db_roles:
            posture = await check_runtime_posture(request.app.state.engine)
    except SchemaNotAtHead:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "schema_not_at_head"},
        )
    except AuditEnqueuePostureError:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "audit_enqueue_invalid"},
        )
    except DatabaseRoleError:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "database_role_invalid"},
        )
    except (OSError, SQLAlchemyError):
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "database_unreachable"},
        )
    payload = {"status": "ready"}
    if posture is not None:
        payload["database_posture"] = posture
    return JSONResponse(payload)


def create_app(settings: CollectiveSettings | None = None) -> FastAPI:
    """Build the Collective ASGI app (see the module docstring for the middleware order)."""
    resolved = settings if settings is not None else get_settings()
    prod = resolved.env == "prod"
    app = FastAPI(
        redirect_slashes=False,
        lifespan=_lifespan,
        docs_url=None if prod else "/docs",
        redoc_url=None if prod else "/redoc",
        openapi_url=None if prod else "/openapi.json",
    )
    app.state.settings = resolved
    app.state.engine = build_engine(resolved)
    app.state.sessionmaker = async_sessionmaker(app.state.engine)
    app.state.supabase_auth = SupabaseAuthClient(resolved)
    app.state.login_limiter = Limiter()
    app.state.api_limiter = Limiter()
    app.state.console_key_limiter = Limiter()
    app.state.workspace_limiter = Limiter()
    app.include_router(account_router)
    app.include_router(console_keys_router)
    app.include_router(console_workspaces_router)
    from agents_collective.api.console_tasks import router as console_tasks_router

    app.include_router(console_tasks_router)
    app.include_router(console_agents_router)
    app.include_router(console_members_router)
    app.include_router(console_privacy_router)
    app.include_router(console_erasure_router)
    app.include_router(console_ui_router)
    app.include_router(join_router)
    app.include_router(login_router)
    store = OAuthTokenStore(app.state.sessionmaker, resolved)
    mount_auth(app, store)
    mount_mcp(app, store)
    if resolved.a2a_enabled:
        from agents_collective.a2a import mount_a2a

        mount_a2a(app, store)
    hsts = prod

    # Starlette wraps the last-added middleware outermost.
    app.add_middleware(BodyLimitMiddleware, max_bytes=resolved.max_request_body_bytes)
    if resolved.restore_gate_enabled:
        app.add_middleware(RestoreGateMiddleware)
    app.add_middleware(
        HostCheckMiddleware,
        allowed_hosts=resolved.allowed_hosts,
        public_base_url=resolved.public_base_url,
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=hsts)

    app.add_exception_handler(CollectiveError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RecursionError, _recursion_error_handler)
    app.add_exception_handler(Exception, _make_unhandled_exception_handler(hsts))

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.get("/readyz")(_readyz)

    mount_http_audit(app)
    return app
