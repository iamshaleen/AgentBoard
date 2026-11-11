"""Stable error codes, HTTP statuses and the error envelope (plan P1.8).

Every domain failure is a `CollectiveError` subclass with a fixed snake_case `CODE` and `STATUS`.
The REST envelope is `{"error": {"code", "message", "request_id", "details"}}` (plan section 4.9).
Codes are the snake_case of the class name. Codes not spelled out in the plan are derived this way
and recorded as derived in the P1-T04 coder log.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar


class CollectiveError(Exception):
    """Base error: stable machine `code`, HTTP `status`, human `message`, optional `details`."""

    def __init__(
        self,
        code: str,
        status: int,
        message: str,
        details: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message
        self.details: dict[str, object] = dict(details or {})
        #: Extra response headers (e.g. `Retry-After` on a 429).
        self.headers: dict[str, str] = dict(headers or {})


class SchemaNotAtHead(Exception):
    """Raised at startup when the database schema is not at the expected Alembic head."""


class Unauthorized(CollectiveError):
    CODE: ClassVar[str] = "unauthorized"
    STATUS: ClassVar[int] = 401

    def __init__(
        self, message: str = "Authentication required.", details: Mapping[str, object] | None = None
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class WorkspaceNotFound(CollectiveError):
    CODE: ClassVar[str] = "workspace_not_found"
    STATUS: ClassVar[int] = 404

    def __init__(
        self, message: str = "Workspace not found.", details: Mapping[str, object] | None = None
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class AgentNotFound(CollectiveError):
    CODE: ClassVar[str] = "agent_not_found"
    STATUS: ClassVar[int] = 404

    def __init__(self) -> None:
        super().__init__(self.CODE, self.STATUS, "Agent not found.")


class ForbiddenRole(CollectiveError):
    CODE: ClassVar[str] = "forbidden_role"
    STATUS: ClassVar[int] = 403

    def __init__(
        self,
        message: str = "Your role does not allow this action.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class InviteInvalid(CollectiveError):
    CODE: ClassVar[str] = "invite_invalid"
    STATUS: ClassVar[int] = 404

    def __init__(
        self,
        message: str = "Invite is invalid or expired.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class StaleAttempt(CollectiveError):
    CODE: ClassVar[str] = "stale_attempt"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "The claim attempt is no longer current.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class ClaimConflict(CollectiveError):
    CODE: ClassVar[str] = "claim_conflict"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "The task is already claimed.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class VersionConflict(CollectiveError):
    CODE: ClassVar[str] = "version_conflict"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "The base version does not match the latest version.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class VersionSuperseded(CollectiveError):
    CODE: ClassVar[str] = "version_superseded"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "This version has been superseded.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class BriefVersionConflict(CollectiveError):
    CODE: ClassVar[str] = "brief_version_conflict"
    STATUS: ClassVar[int] = 409

    def __init__(self) -> None:
        super().__init__(self.CODE, self.STATUS, "The workspace brief version has changed.")


class IdempotencyConflict(CollectiveError):
    CODE: ClassVar[str] = "idempotency_conflict"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "The idempotency key was already used with different content.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class TaskStateInvalid(CollectiveError):
    CODE: ClassVar[str] = "task_state_invalid"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "The task is not in a state that allows this action.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class QuotaExceeded(CollectiveError):
    CODE: ClassVar[str] = "quota_exceeded"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "A quota has been reached.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class CredentialStoreUnavailable(CollectiveError):
    CODE: ClassVar[str] = "credential_store_unavailable"
    STATUS: ClassVar[int] = 503

    def __init__(self) -> None:
        super().__init__(self.CODE, self.STATUS, "Credential store is temporarily unavailable.")


class RegistrationUnavailable(CollectiveError):
    CODE: ClassVar[str] = "registration_unavailable"
    STATUS: ClassVar[int] = 503

    def __init__(
        self,
        message: str = "Client registration is temporarily unavailable.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class RateLimited(CollectiveError):
    CODE: ClassVar[str] = "rate_limited"
    STATUS: ClassVar[int] = 429

    def __init__(
        self,
        message: str = "Too many requests.",
        details: Mapping[str, object] | None = None,
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        headers = (
            {"Retry-After": str(math.ceil(retry_after_seconds))}
            if retry_after_seconds is not None
            else None
        )
        super().__init__(self.CODE, self.STATUS, message, details, headers)


class InvalidCursor(CollectiveError):
    CODE: ClassVar[str] = "invalid_cursor"
    STATUS: ClassVar[int] = 400

    def __init__(
        self,
        message: str = "The pagination cursor is invalid.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class CursorExpired(CollectiveError):
    CODE: ClassVar[str] = "cursor_expired"
    STATUS: ClassVar[int] = 410

    def __init__(
        self,
        message: str = "The pagination cursor has expired.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class ValidationFailed(CollectiveError):
    CODE: ClassVar[str] = "validation_failed"
    STATUS: ClassVar[int] = 422

    def __init__(
        self,
        message: str = "The request failed validation.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class NotFound(CollectiveError):
    CODE: ClassVar[str] = "not_found"
    STATUS: ClassVar[int] = 404

    def __init__(
        self, message: str = "Not found.", details: Mapping[str, object] | None = None
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class TaskBlocked(CollectiveError):
    CODE: ClassVar[str] = "task_blocked"
    STATUS: ClassVar[int] = 409

    def __init__(
        self,
        message: str = "The task is blocked by unfinished dependencies.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class SecretDetected(CollectiveError):
    CODE: ClassVar[str] = "secret_detected"
    STATUS: ClassVar[int] = 422

    def __init__(
        self,
        message: str = "The content contains a secret and was refused.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


class TokenInQuery(CollectiveError):
    CODE: ClassVar[str] = "token_in_query"
    STATUS: ClassVar[int] = 400

    def __init__(
        self,
        message: str = "Credentials must not be sent in the query string.",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(self.CODE, self.STATUS, message, details)


@dataclass(frozen=True)
class ErrorParts:
    """The code, status, message and details of a `CollectiveError`, ready for an envelope."""

    code: str
    status: int
    message: str
    details: dict[str, object]


def error_parts(exc: BaseException) -> ErrorParts | None:
    """Return the envelope parts for a `CollectiveError`, or None for any other exception."""
    if not isinstance(exc, CollectiveError):
        return None
    return ErrorParts(
        code=exc.code,
        status=exc.status,
        message=exc.message,
        details=dict(exc.details),
    )


def error_envelope(parts: ErrorParts, request_id: str | None) -> dict[str, object]:
    """Build the error envelope `{"error": {"code", "message", "request_id", "details"}}`."""
    return {
        "error": {
            "code": parts.code,
            "message": parts.message,
            "request_id": request_id,
            "details": dict(parts.details),
        }
    }
