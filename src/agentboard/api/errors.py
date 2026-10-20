"""Error rendering shared by the REST and MCP faces (DESIGN_ADDENDUM §8 CR-14, CR-9 c, §12).

There is exactly **one** mapping from an exception to a public error, and it works by
**type**, never by message text:

* `agentboard.errors.DomainError` (and every subclass) carries its own `code`,
  `status_code`, `message`, `details` and response `headers`; on REST it propagates to the
  edge's `DomainError` handler in `app.py`, on MCP `error_parts` turns it into the same
  `{code, message, details}` triple.
* `fastapi.HTTPException` (raised by the auth / rate-limit dependencies through
  `security.auth.to_http_exception`) already carries a `{code, message[, details]}` detail.
* `pydantic.ValidationError` (MCP argument models, DTOs built by a tool) is rendered with
  `app.render_validation_errors` — the same renderer REST's validation handler uses, so no
  offending input or `ctx` is ever echoed. A typed input-policy error raised inside a
  validator (`ctx.error`) is unwrapped and rendered as itself, exactly like REST.

Anything else is *not* mapped (`None`): REST turns it into `500 internal_error` at the edge,
MCP into an `internal_error` tool error; the detail is logged server-side only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from fastapi import HTTPException
from pydantic import ValidationError

from agentboard.app import ai_model_error, render_validation_errors
from agentboard.errors import DomainError, InvalidRequest

__all__ = [
    "ErrorParts",
    "WebhookNotFound",
    "error_parts",
    "validation_domain_error",
]


class WebhookNotFound(DomainError):
    """The membership has no webhook (`404 webhook_not_found`). Local to the transport layer
    because the shared error table has no such code."""

    code: ClassVar[str] = "webhook_not_found"
    status_code: ClassVar[int] = 404
    default_message: ClassVar[str] = "No webhook is registered for this membership."


@dataclass(frozen=True, slots=True)
class ErrorParts:
    """The public face of an error: what the §12.3 envelope is built from."""

    status_code: int
    code: str
    message: str
    details: dict[str, Any] | None
    headers: dict[str, str]


def validation_domain_error(exc: ValidationError) -> DomainError:
    """Render a pydantic `ValidationError` as the error a REST validation failure would be:
    the typed input-policy error raised inside a validator when there is one, else
    `422 invalid_request` with the input-free problem list."""
    errors = exc.errors(include_url=False, include_context=True, include_input=False)
    for error in errors:
        ctx = error.get("ctx")
        inner = ctx.get("error") if isinstance(ctx, dict) else None
        if isinstance(inner, DomainError):
            return inner
    typed = ai_model_error(exc.errors(include_url=False, include_context=False, include_input=True))
    if typed is not None:
        return typed
    return InvalidRequest(
        "Request validation failed.", details={"errors": render_validation_errors(errors)}
    )


def error_parts(exc: BaseException) -> ErrorParts | None:
    """Map `exc` to its public error by type, or `None` when it is not one we own."""
    if isinstance(exc, ValidationError):
        exc = validation_domain_error(exc)
    if isinstance(exc, DomainError):
        return ErrorParts(exc.status_code, exc.code, exc.message, exc.details, dict(exc.headers))
    if isinstance(exc, HTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail and "message" in detail:
            raw = detail.get("details")
            details = raw if isinstance(raw, dict) else None
            return ErrorParts(
                exc.status_code,
                str(detail["code"]),
                str(detail["message"]),
                details,
                dict(exc.headers or {}),
            )
        message = str(detail) if detail else "error"
        return ErrorParts(exc.status_code, "error", message, None, dict(exc.headers or {}))
    return None
