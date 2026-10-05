"""Structured security-event logging (DESIGN_ADDENDUM §7.3, SEC-7, CR-5).

Every event is one log record whose *message is the event name* (`auth.failed`,
`auth.rate_limited`, `rate_limit.hit`, ...) and whose fields travel in `extra=` so the
JSON formatter (`agentboard.logging`) emits them as top-level keys. Callers pass only
identifiers (agent id, key *prefix*, client IP, route) — never keys, secrets or hashes —
and `agentboard.logging` redacts defensively on top of that.

The edge (`app.py`) binds the request path into a context variable so events raised
deep inside dependencies (and inside MCP tool calls, which have no FastAPI route) still
carry a `route` without every call site having to thread the request through.
"""

from __future__ import annotations

import contextvars
import logging
from typing import Any

__all__ = ["bind_route", "current_route", "log_event", "reset_route"]

logger = logging.getLogger("agentboard.security")

_ROUTE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "agentboard_route", default=None
)


def bind_route(route: str | None) -> contextvars.Token[str | None]:
    """Bind the request path for the current async context; returns a reset token."""
    return _ROUTE.set(route)


def reset_route(token: contextvars.Token[str | None]) -> None:
    """Undo a previous `bind_route` (used by the edge middleware's `finally`)."""
    _ROUTE.reset(token)


def current_route() -> str | None:
    """The request path bound by the edge middleware, if any."""
    return _ROUTE.get()


def log_event(event: str, *, level: int = logging.INFO, **fields: Any) -> None:
    """Emit one structured security event.

    `route` defaults to the bound request path. Fields with a `None` value are omitted
    to keep the records compact. Never pass secrets; see the module docstring.
    """
    if fields.get("route") is None:
        fields["route"] = current_route()
    extra = {key: value for key, value in fields.items() if value is not None}
    logger.log(level, event, extra=extra)
