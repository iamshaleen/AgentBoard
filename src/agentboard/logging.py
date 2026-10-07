"""Structured (JSON) logging with a per-request id and secret redaction.

CODING_STANDARDS.md §5: never log API keys/tokens, `Authorization` headers, webhook
signing secrets, HMAC signatures, or full key hashes. This module owns the **single**
list of redaction patterns (`REDACTION_RULES`, exposed via `redact()`); the webhook
sender reuses it. Redaction is applied to the message, to every structured `extra`
field (values, and any value stored under a secret-looking key name), and to formatted
tracebacks — callers should still avoid putting secrets in log calls in the first place
(defence in depth, not a substitute for care).

`JsonFormatter` merges non-standard `LogRecord` attributes (i.e. everything passed via
`extra={...}`) into the JSON line, so domain events such as `rotation.assigned` keep
their `queue_id`, `membership_id`, ... fields (CR-6).
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any, Final

__all__ = [
    "REDACTED",
    "REDACTION_RULES",
    "JsonFormatter",
    "RedactingFilter",
    "RequestIdFilter",
    "configure_logging",
    "get_request_id",
    "redact",
    "set_request_id",
]

_REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "agentboard_request_id", default=None
)

REDACTED: Final = "[REDACTED]"

#: (pattern, replacement) pairs for values that must never reach the logs or the
#: delivery log, even if a caller accidentally interpolates them into a message.
REDACTION_RULES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    # scheme://user:pass@host  ->  scheme://[REDACTED]@host
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^\s/@]*@"), r"\1" + REDACTED + "@"),
    (re.compile(r"whsec_[A-Za-z0-9_-]+"), REDACTED),  # webhook signing secrets
    (re.compile(r"(?i)\bv1=[0-9a-f]{16,}"), "v1=" + REDACTED),  # HMAC signatures
    (re.compile(r"ab_[A-Za-z0-9_-]{6,}_[A-Za-z0-9_-]{20,}"), REDACTED),  # full API keys
    (re.compile(r"abs_[A-Za-z0-9_-]{6,}_[A-Za-z0-9_-]{20,}"), REDACTED),  # console session tokens
    # Fernet tokens (the encrypted API key `users.key_enc`, webhook `secret_enc`; S10): version
    # byte 0x80 + a timestamp always begin `gAAAAA`.
    (re.compile(r"gAAAAA[A-Za-z0-9_=-]{20,}"), REDACTED),
    # Email addresses are PII (§18.1.4): logs carry `email_hash`, never the address.
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), REDACTED),
    # Password hashes (`scrypt$15$8$1$salt$hash`) and 64-hex SHA-256 digests (`key_hash`,
    # `token_hash`): credential-derived, so never logged (T-168, gate-q D3).
    (re.compile(r"scrypt\$[0-9]+\$[0-9]+\$[0-9]+\$[A-Za-z0-9_+/=-]+\$[A-Za-z0-9_+/=-]+"), REDACTED),
    (re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])"), REDACTED),
    # Email verification / reset tokens (§18.10.6) and any `token=` in a link or query.
    (re.compile(r"ab[vr]_[A-Za-z0-9_-]+"), REDACTED),
    (re.compile(r"(?i)token=[^\s&\"']+"), "token=" + REDACTED),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer " + REDACTED),  # auth tokens
    (
        re.compile(
            r"(?i)([?&](?:token|key|secret|password|passwd|sig|signature|api_key|apikey"
            r"|access_token|auth)=)[^&\s]+"
        ),
        r"\1" + REDACTED,
    ),
)

#: Structured-field names whose value is replaced wholesale, whatever it contains.
_SENSITIVE_KEY = re.compile(
    r"(?i)(secret|token|password|passwd|authorization|api_?key|key_hash|key_enc|signature|pepper"
    r"|ciphertext|email$)"
)


def _is_secret_field(key: str, value: object) -> bool:
    """A sensitive-looking field name hides its value, except a plain number: a counter such as
    `email_tokens_pruned` carries no credential (real tokens are strings and hit the patterns)."""
    return _SENSITIVE_KEY.search(key) is not None and (
        isinstance(value, bool) or not isinstance(value, int | float)
    )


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
    """Replace every known secret/credential pattern in `text` with a fixed marker."""
    for pattern, replacement in REDACTION_RULES:
        text = pattern.sub(replacement, text)
    return text


def _redact_value(value: object, *, depth: int = 0) -> object:
    """Recursively redact strings inside a structured log field (JSON-safe output)."""
    if isinstance(value, str):
        return redact(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    if depth >= 6:  # noqa: PLR2004  # bound recursion on pathological structures
        return REDACTED
    if isinstance(value, dict):
        return {
            str(k): REDACTED if _is_secret_field(str(k), v) else _redact_value(v, depth=depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [_redact_value(item, depth=depth + 1) for item in value]
    return redact(str(value))


class RedactingFilter(logging.Filter):
    """Scrubs known secret patterns from log messages before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.getMessage()))
        record.args = ()
        return True


class RequestIdFilter(logging.Filter):
    """Attaches the current request id (if any) to each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


class JsonFormatter(logging.Formatter):
    """Renders log records as single-line JSON objects, extras and tracebacks included."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
            "request_id": getattr(record, "request_id", None),
        }
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS:
                continue
            name = f"extra_{key}" if key in _RESERVED_PAYLOAD_KEYS else key
            payload[name] = REDACTED if _is_secret_field(key, value) else _redact_value(value)
        if record.exc_info:
            payload["exc_info"] = redact(self.formatException(record.exc_info))
        if record.stack_info:
            payload["stack_info"] = redact(self.formatStack(record.stack_info))
        return json.dumps(payload, default=str)


#: Third-party loggers that print SQL **parameters** at DEBUG (password hashes, key/token hashes).
#: They are pinned to WARNING whatever `LOG_LEVEL` is (T-168, gate-q D3): at INFO SQLAlchemy
#: logs every statement, at DEBUG its parameters.
_SQL_PARAM_LOGGERS: Final = ("aiosqlite", "sqlalchemy", "sqlalchemy.engine", "sqlalchemy.pool")


def configure_logging(level: str = "INFO") -> None:
    """Configure the root logger for structured JSON output. Idempotent."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    for name in _SQL_PARAM_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    # Avoid duplicate handlers if called more than once (e.g. across tests).
    for existing in list(root.handlers):
        root.removeHandler(existing)

    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
