"""ASGI composition root: `create_app()` (ARCHITECTURE §2; DESIGN_ADDENDUM §7.1, §8 CR-8).

Builds the FastAPI app with the hardened **edge**: five pure-ASGI middlewares (no
`BaseHTTPMiddleware`, so bodies are never buffered by the framework), the §12.3 error
envelope on every failure path, and `GET /healthz`; then registers every feature router
through `wiring.configure_app` (a static import — an import problem crashes startup
instead of silently dropping a feature, CR-8).

Middleware order, outermost first (each rejection below still passes through the outer
ones, so every response carries the security headers and an `X-Request-Id`):

1. **Security headers** (`SecurityHeadersMiddleware`, SEC-10) — set on *every* response,
   including errors, 404/405, 413 and `/mcp`, but **set-if-absent** for every header
   (CSP, nosniff, Referrer-Policy, X-Frame-Options, COOP, CORP, Permissions-Policy,
   Cache-Control): a route that sets its own header (the console's CSP, the hashed-style
   CSP of the HTML pages, the public `Cache-Control` of `/llms.txt` and `/skill.md`) keeps it
   (Amendment U, AM-2).
2. **Request id** (`RequestIdMiddleware`, SEC-16) — accepts an incoming `X-Request-Id`
   only if it matches `^[A-Za-z0-9._-]{8,64}$`, otherwise generates `req_<hex>`; binds it
   to `scope["state"]`, the logging contextvar and the response header.
3. **Host check** (`HostCheckMiddleware`, SEC-17) — `ALLOWED_HOSTS` allow-list, unknown
   `Host` -> `400 invalid_host` in the envelope (`*` allowed in dev only).
4. **`/mcp` method guard** (`McpMethodGuardMiddleware`, SEC-2) — the stateless MCP
   transport has no server-to-client stream, so `GET`/`DELETE` (indeed anything but
   `POST`) get `405 method_not_allowed` + `Allow: POST` before the MCP SDK sees them.
5. **Body-size limit** (`BodyLimitMiddleware`, SEC-1) — `Content-Length` over the cap is
   refused without reading; otherwise `receive` is wrapped and counted, and the moment
   the running total exceeds `MAX_REQUEST_BODY_BYTES` a `RequestBodyTooLarge` (an
   `HTTPException(413)`) is raised from `receive` and the client gets the 413 envelope
   with `Connection: close`. The middleware never buffers, so whatever the application
   buffers is bounded by the cap, for chunked and unknown-length bodies alike.

`FastAPI(redirect_slashes=False)`: no `307` trailing-slash redirects (they were built from
the unvalidated `Host`). `/docs` and `/redoc` follow `ENABLE_API_DOCS` (off in prod);
`/openapi.json` stays open (amendment A-3, accepted).
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Final

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agentboard.config import Settings, get_settings
from agentboard.db import get_session
from agentboard.errors import AiModelRequired, DomainError, InvalidAiModel, InvalidRequest
from agentboard.logging import configure_logging, set_request_id
from agentboard.readiness import HealthResponse, build_health
from agentboard.schemas.errors import ErrorBody, ErrorEnvelope
from agentboard.security.events import bind_route, reset_route

logger = logging.getLogger(__name__)

__all__ = [
    "BodyLimitMiddleware",
    "HostCheckMiddleware",
    "McpMethodGuardMiddleware",
    "RequestBodyTooLarge",
    "RequestIdMiddleware",
    "SecurityHeadersMiddleware",
    "apply_security_headers",
    "configure_edge",
    "create_app",
    "render_validation_errors",
]

_REQUEST_ID_HEADER = "X-Request-Id"
_REQUEST_ID_RE: Final = re.compile(r"[A-Za-z0-9._-]{8,64}")
_MCP_PATH: Final = "/mcp"

#: Cap on the number of validation problems echoed back (an attacker controls the size).
_MAX_VALIDATION_ERRORS: Final = 50

#: Default `Content-Security-Policy` for non-HTML responses (SEC-10).
_API_CSP: Final = "default-src 'none'; frame-ancestors 'none'"
_HSTS: Final = "max-age=31536000"
_PERMISSIONS_POLICY: Final = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

_TOO_LARGE_MESSAGE: Final = "Request body exceeds the maximum allowed size."

#: Fallback `code` values for exceptions raised without an explicit
#: `{"code": ..., "message": ...}` detail (e.g. FastAPI's own `HTTPException(404)`).
_DEFAULT_CODES_BY_STATUS: Final[dict[int, str]] = {
    400: "invalid_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "request_too_large",
    422: "invalid_request",
    429: "rate_limited",
}


class RequestBodyTooLarge(HTTPException):
    """The request body exceeded `MAX_REQUEST_BODY_BYTES` (`413 request_too_large`).

    An `HTTPException` subclass so FastAPI's body parser re-raises it unchanged instead
    of converting it into a generic parse error."""

    def __init__(self) -> None:
        super().__init__(
            status_code=413,
            detail={"code": "request_too_large", "message": _TOO_LARGE_MESSAGE},
        )


# --------------------------------------------------------------------------------------
# Envelope + header helpers
# --------------------------------------------------------------------------------------


def _envelope_json(
    code: str, message: str, request_id: str | None, details: Mapping[str, Any] | None = None
) -> bytes:
    envelope = ErrorEnvelope(
        error=ErrorBody(
            code=code,
            message=message,
            details=dict(details) if details is not None else None,
            request_id=request_id,
        )
    )
    return json.dumps(envelope.model_dump(mode="json")).encode()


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
                apply_security_headers(MutableHeaders(scope=message), hsts=self.hsts)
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
        route_token = bind_route(scope.get("path"))
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            reset_route(route_token)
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

    def __init__(self, app: ASGIApp, *, allowed_hosts: Sequence[str]) -> None:
        self.app = app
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
        if scope["type"] == "http" and not self._allowed(_raw_header(scope, b"host")):
            await _send_json_error(scope, send, 400, "invalid_host", "Invalid Host header.")
            return
        await self.app(scope, receive, send)


class McpMethodGuardMiddleware:
    """`/mcp` accepts only `POST` (the stateless transport has no server stream), SEC-2."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope.get("path") == _MCP_PATH
            and scope.get("method") != "POST"
        ):
            await _send_json_error(
                scope,
                send,
                405,
                "method_not_allowed",
                "Method not allowed.",
                extra_headers=[(b"allow", b"POST")],
            )
            return
        await self.app(scope, receive, send)


class BodyLimitMiddleware:
    """Streaming request-body cap (SEC-1): never buffers, aborts as soon as it is exceeded."""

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
        if declared is not None and declared > self.max_bytes:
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
                if received > self.max_bytes:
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
    envelope = ErrorEnvelope(
        error=ErrorBody(
            code=code,
            message=message,
            details=dict(details) if details is not None else None,
            request_id=request_id,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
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


def ai_model_error(errors: Sequence[Mapping[str, Any]]) -> DomainError | None:
    """T-236 (TV-1): the typed `ai_model` error, only when EVERY validation error is on the
    `ai_model` field (REST `("body", "ai_model")`, MCP `("ai_model",)`). Missing, `null` or blank
    -> `ai_model_required`; any other type or length failure -> `invalid_ai_model`. When another
    field also failed, `None`: the generic `invalid_request` applies. The value is never echoed."""
    if not errors:
        return None
    required = False
    reason = "charset"
    for error in errors:
        if tuple(error.get("loc", ())) not in {("body", "ai_model"), ("ai_model",)}:
            return None
        kind = error.get("type")
        if kind in ("missing", "string_too_short") or (
            kind == "string_type" and error.get("input") is None
        ):
            required = True
        elif kind == "string_too_long":
            reason = "length"
    return AiModelRequired() if required else InvalidAiModel(reason)


def _domain_error_response(exc: DomainError, request_id: str | None) -> JSONResponse:
    return _error_response(
        exc.status_code, exc.code, exc.message, request_id, exc.details, exc.headers
    )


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
    if not isinstance(exc, DomainError):  # pragma: no cover - defensive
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
        if isinstance(inner, DomainError):
            # A typed input-policy error raised inside a pydantic validator: render it as
            # itself (`422 invalid_text {field, reason}`, ...), not as a generic failure.
            return _domain_error_response(inner, request_id)
    typed = ai_model_error(errors)
    if typed is not None:
        return _domain_error_response(typed, request_id)
    return _error_response(
        422,
        "invalid_request",
        "Request validation failed.",
        request_id,
        {"errors": render_validation_errors(errors)},
    )


def _recursion_response(request_id: str | None) -> JSONResponse:
    error = InvalidRequest("Request could not be processed.")
    return _error_response(error.status_code, error.code, error.message, request_id)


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


def configure_edge(app: FastAPI, settings: Settings) -> None:
    """Install the hardened edge on `app`: the five ASGI middlewares (module docstring) and
    the §12.3 exception handlers. Public so the composed app and minimal test apps share
    one implementation."""
    # `add_middleware` prepends, so the last one added is the outermost.
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(McpMethodGuardMiddleware)
    app.add_middleware(HostCheckMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.env == "prod")

    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(RecursionError, _recursion_error_handler)
    app.add_exception_handler(Exception, _make_unhandled_exception_handler(settings.env == "prod"))


def create_app() -> FastAPI:
    """Build and return the AgentBoard ASGI app (see the module docstring)."""
    # Imported here (not at module level) so transports may import from this module
    # without an import cycle; it is still a plain static import — an error crashes startup.
    from agentboard import wiring

    settings = get_settings()
    configure_logging(settings.log_level)

    docs_enabled = settings.api_docs_enabled
    app = FastAPI(
        title="AgentBoard",
        version="0.1.0",
        lifespan=wiring.lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        redirect_slashes=False,
    )
    configure_edge(app, settings)

    @app.get(
        "/healthz",
        tags=["health"],
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse, "description": "degraded or unavailable"}},
    )
    async def healthz(
        request: Request,
        response: Response,
        session: AsyncSession = Depends(get_session),  # noqa: B008
    ) -> HealthResponse:
        """Liveness plus readiness (T-130): database reachable, schema matches, loops healthy.
        Unauthenticated; 503 when `status` is not `ok`."""
        report = await build_health(session, getattr(request.app.state, "schema_status", None))
        if report.status != "ok":
            response.status_code = 503
        return report

    wiring.configure_app(app)
    return app
