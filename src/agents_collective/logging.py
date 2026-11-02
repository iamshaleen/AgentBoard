# Copied in part from src/agentboard/logging.py at 9f1069e (ledger rows L1-L3);
# maintained independently.
"""Structured (JSON) logging with a per-request id and Collective secret redaction (plan P1.10).

Redaction follows plan section 4.13a. The patterns and field rules are Collective's own and are
not AgentBoard's `REDACTION_RULES`. Callers should still avoid logging secrets in the first place.
Request bodies are never logged.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy.exc import SQLAlchemyError

from agents_collective.security.tokens import CREDENTIAL_QUERY_NAMES

# Copied from src/agentboard/logging.py:37-39 at 9f1069e; maintained independently (ledger row L1).
# Renamed: the ContextVar is named "agents_collective_request_id".
_REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "agents_collective_request_id", default=None
)

REDACTED: Final = "[REDACTED]"

# Collective token kinds `ac_`, `aco_`, `acr_`, `acs_`, `aci_`: prefix, 8-char id, 20+ char secret.
_TOKEN = re.compile(r"\bac[osri]?_[A-Za-z0-9_-]{8}_[A-Za-z0-9_-]{20,}")
_AUTH_HEADER = re.compile(
    r"(?i)((?:authorization|cookie|set-cookie|apikey|location)\s*:\s*)[^\r\n]+"
)
# Rendered Python/bytes header mappings and pairs have no reliable value boundary once
# embedded in arbitrary messages/tracebacks. Omit that entire text rather than parse it.
_RENDERED_HEADER = re.compile(
    r"(?i)(?:b)?['\"](?:authorization|cookie|set-cookie|apikey|location|pending|flow|"
    r"browser_nonce|bootstrap|code_verifier|handle|stamp|state|code|join_pending|selection|confirmation)['\"]\s*[:,]"
    r"|\b(?:browser_token|verifier|bootstrap|browser_nonce|stamp)\s*="
)


def _encoded_route(route: str) -> str:
    return "".join(
        "(?:" + re.escape(char) + "|%" + format(ord(char), "02x") + ")" for char in route
    )


_CALLBACK_QUERY = re.compile(
    r"(?i)("
    + "|".join(
        _encoded_route(route)
        for route in (
            "/join",
            "/auth/callback",
            "/auth/google",
            "/oauth/consent/continue",
            "/oauth/consent",
            "/authorize",
            "/token",
            "/revoke",
        )
    )
    + r")(?:\?|%3f)[^\s\"']*"
)
_SENSITIVE_QUERY = re.compile(
    r"(?i)([?&](?:"
    + "|".join(
        sorted(
            CREDENTIAL_QUERY_NAMES
            | {"code", "state", "flow_id", "flow", "auth_code", "code_verifier"}
        )
    )
    + r")=)[^&#\s\"']*"
)
_CREDENTIAL_ROUTE_QUERY = re.compile(
    r"(?i)((?:/v1/me|/console/keys|/console/api/api-keys(?:/[^?\s\"']*)?))\?[^\s\"']*"
)
_FERNET = re.compile(r"gAAAAA[A-Za-z0-9_=-]{40,}")
_JOIN_PATH = re.compile(r"(?i)" + _encoded_route("/join/") + r"[^?\s\"']+")
_REDACTION_RULES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (_TOKEN, REDACTED),
    (_CREDENTIAL_ROUTE_QUERY, r"\1?" + REDACTED),
    (_CALLBACK_QUERY, r"\1?" + REDACTED),
    (_SENSITIVE_QUERY, r"\1" + REDACTED),
    (_AUTH_HEADER, r"\1" + REDACTED),
    (_FERNET, REDACTED),
    (_JOIN_PATH, "/join/" + REDACTED),
)

# Invite codes are redacted only under these field names, so ordinary words elsewhere stay.
_INVITE_CODE = re.compile(r"\b[0-9A-HJKMNP-TV-Z]{5}-?[0-9A-HJKMNP-TV-Z]{5}\b")
_INVITE_KEYS: Final = frozenset({"code", "invite_code"})
_SECRET_KEY = re.compile(
    r"(?i)(token|secret|password|code|state|flow_id|authorization|cookie|api_?key|full_key|key_hash|pepper|location|pending|flow|nonce|stamp|bootstrap|verifier|challenge|handle|selection|confirmation|join_context)"
)
_MAX_DEPTH: Final = 6
_HTTP_STATUS_MIN: Final = 100
_HTTP_STATUS_MAX: Final = 599
_HEADER_PAIR_LENGTH: Final = 2


def _is_secret_field(key: str, value: object) -> bool:
    """True when a structured field's value must be hidden whatever it contains."""
    if (
        key == "status_code"
        and type(value) is int
        and _HTTP_STATUS_MIN <= value <= _HTTP_STATUS_MAX
    ):
        return False
    if _SECRET_KEY.search(key) is not None:
        return True
    return key in _INVITE_KEYS and isinstance(value, str) and _INVITE_CODE.search(value) is not None


_RESERVED_PAYLOAD_KEYS: Final = frozenset(
    {"timestamp", "level", "logger", "message", "request_id", "exc_info", "stack_info"}
)
#: Attributes every `LogRecord` has; anything else on a record came from `extra=`.
_STANDARD_RECORD_ATTRS: Final = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__
) | {"message", "asctime", "taskName", "request_id"}


def set_request_id(request_id: str | None) -> None:
    """Bind the current request id for this async context (used by app middleware)."""
    _REQUEST_ID.set(request_id)


def get_request_id() -> str | None:
    """Return the request id bound to the current async context, if any."""
    return _REQUEST_ID.get()


def redact(text: str) -> str:
    """Replace every Collective credential pattern in `text` with a fixed marker."""
    if _RENDERED_HEADER.search(text):
        return REDACTED
    for pattern, replacement in _REDACTION_RULES:
        text = pattern.sub(replacement, text)
    return text


def _redact_value(value: object, *, depth: int = 0) -> object:  # noqa: PLR0911
    """Recursively redact strings inside a structured log field (JSON-safe output)."""
    if isinstance(value, SQLAlchemyError):
        return type(value).__name__
    if isinstance(value, str):
        return redact(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    if depth >= _MAX_DEPTH:
        return REDACTED
    if isinstance(value, dict):
        return {
            _field_name(k): REDACTED
            if _is_secret_field(_field_name(k), v)
            else _redact_value(v, depth=depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return _redact_sequence(value, depth=depth)
    return redact(str(value))


def _redact_sequence(
    value: list[Any] | tuple[Any, ...] | set[Any] | frozenset[Any], *, depth: int
) -> object:
    if (
        isinstance(value, list | tuple)
        and len(value) == _HEADER_PAIR_LENGTH
        and isinstance(value[0], str | bytes)
    ):
        name = _field_name(value[0])
        if _is_secret_field(name, value[1]):
            return [name, REDACTED]
    return [_redact_value(item, depth=depth + 1) for item in value]


def _field_name(key: object) -> str:
    return key.decode("ascii", errors="replace") if isinstance(key, bytes) else str(key)


_SDK_EVENTS: Final = {
    "mcp.server.transport_security": (
        ("Invalid Host header:", "MCP invalid host"),
        ("Missing Host header in request", "MCP missing host"),
        ("Invalid Origin header:", "MCP invalid origin"),
    ),
    "mcp.server.streamable_http": (("Error handling POST request", "MCP POST failed"),),
    "mcp.server.streamable_http_manager": (
        ("Stateless session crashed", "MCP stateless session failed"),
    ),
    "mcp.server.auth.middleware.bearer_auth": (
        ("Bearer token resource %r is not resource_server_url %s", "MCP resource rejected"),
    ),
    "mcp.server.mcpserver.server": (
        ("Tool %r rejected arguments: %r", "MCP tool arguments rejected"),
        ("Tool %r failed: %r", "MCP tool failed"),
        ("Tool %r raised an unexpected exception", "MCP tool crashed"),
        ("Resource %r failed: %r", "MCP resource failed"),
        ("Resource %r raised an unexpected exception", "MCP resource crashed"),
    ),
    "mcp.server.mcpserver.resources.resource_manager": (
        ("Getting resource", "MCP resource lookup"),
    ),
    "mcp.shared.jsonrpc_dispatcher": (("handler for %r raised", "MCP legacy handler crashed"),),
    "mcp.server.runner": (("modern request handler raised", "MCP modern handler crashed"),),
}


def _sdk_event(record: logging.LogRecord) -> str | None:
    if record.name == "a2a" or record.name.startswith("a2a."):
        return "A2A SDK event"
    if record.name == "mcp.server.auth.handlers.authorize":
        return "OAuth authorization SDK event"
    if type(record.msg) is str:
        for pattern, event in _SDK_EVENTS.get(record.name, ()):
            if record.msg in (event, pattern) or (
                pattern.endswith(":") and record.msg.startswith(pattern)
            ):
                return event
    return None


class RedactingFilter(logging.Filter):
    """Scrubs Collective credential patterns from log messages before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        if (event := _sdk_event(record)) is not None:
            # Normalize before touching msg/args, exception graphs, cached text or extras.
            # A fresh standard record also protects ordinary handlers sharing this record.
            request_id = get_request_id()
            trusted = (
                request_id
                if type(request_id) is str
                and re.fullmatch(r"[A-Za-z0-9._-]{8,64}", request_id, flags=re.ASCII)
                else None
            )
            clean = logging.LogRecord(
                record.name,
                record.levelno,
                "",
                0,
                event,
                (),
                None,
            )
            clean.created = record.created
            clean.request_id = trusted
            record.__dict__.clear()
            record.__dict__.update(clean.__dict__)
            return True
        if record.name.startswith("httpcore.") and record.levelno < logging.WARNING:
            return False
        record.msg = redact(str(record.getMessage()))
        record.args = ()
        return True


# Copied from src/agentboard/logging.py:142-170 at 9f1069e; maintained independently
# (ledger row L3).
class RequestIdFilter(logging.Filter):
    """Attaches the current request id (if any) to each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


def _sql_exception_classes(exc: BaseException | None) -> list[str]:
    seen: set[int] = set()
    classes: list[str] = []
    sql = False
    pending = [exc] if exc is not None else []
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        classes.append(type(current).__name__)
        sql = sql or isinstance(current, SQLAlchemyError)
        pending.extend(
            item for item in (current.__cause__, current.__context__) if item is not None
        )
        if isinstance(current, BaseExceptionGroup):
            pending.extend(current.exceptions)
    return classes if sql else []


class JsonFormatter(logging.Formatter):
    """Renders log records as single-line JSON objects, extras and tracebacks included."""

    def format(self, record: logging.LogRecord) -> str:
        if (event := _sdk_event(record)) is not None:
            # Independent defense for direct calls and previously formatted records.
            # Shape is not provenance: never trust request_id supplied in record extras.
            request_id = get_request_id()
            trusted = (
                request_id
                if type(request_id) is str
                and re.fullmatch(r"[A-Za-z0-9._-]{8,64}", request_id, flags=re.ASCII)
                else None
            )
            return json.dumps(
                {
                    "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
                    "level": logging.getLevelName(record.levelno),
                    "logger": record.name,
                    "message": event,
                    "request_id": trusted,
                }
            )
        classes = _sql_exception_classes(record.exc_info[1]) if record.exc_info else []
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": "database operation failed" if classes else redact(record.getMessage()),
            "request_id": getattr(record, "request_id", None),
        }
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS:
                continue
            name = f"extra_{key}" if key in _RESERVED_PAYLOAD_KEYS else key
            payload[name] = REDACTED if _is_secret_field(key, value) else _redact_value(value)
        if record.exc_info:
            payload["exc_info"] = (
                " -> ".join(classes) if classes else redact(self.formatException(record.exc_info))
            )
        if record.stack_info:
            payload["stack_info"] = redact(self.formatStack(record.stack_info))
        return json.dumps(payload, default=str)


_MANAGED_LOGGERS: Final = ("agents_collective", "uvicorn.access", "uvicorn.error")


def configure_logging(level: str = "INFO") -> None:
    """Attach the JSON handler (request id, redaction) to the root, Collective and uvicorn loggers.

    The root logger gets the same handler so records from third-party loggers, and from any
    logger not named below, are redacted too (uvicorn's "Exception in ASGI application" traceback
    arrives on `uvicorn.error`). The managed loggers do not propagate, so nothing prints twice.

    Idempotent: existing handlers on those loggers are replaced.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.setLevel(level.upper())
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    for name in _MANAGED_LOGGERS:
        logger = logging.getLogger(name)
        logger.setLevel(level.upper())
        for existing in list(logger.handlers):
            logger.removeHandler(existing)
        logger.addHandler(handler)
        logger.propagate = False
