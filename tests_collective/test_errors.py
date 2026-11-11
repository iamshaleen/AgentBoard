"""Error classes, envelope and code uniqueness (plan P1.8, P1-T04)."""

from __future__ import annotations

from typing import Any

from agents_collective import errors
from agents_collective.errors import (
    CollectiveError,
    NotFound,
    RateLimited,
    error_envelope,
    error_parts,
)

# Subclass name, code, HTTP status. Codes not spelled out in the plan are the snake_case of the
# class name (see the module docstring of agents_collective.errors).
_EXPECTED: tuple[tuple[str, str, int], ...] = (
    ("Unauthorized", "unauthorized", 401),
    ("WorkspaceNotFound", "workspace_not_found", 404),
    ("AgentNotFound", "agent_not_found", 404),
    ("ForbiddenRole", "forbidden_role", 403),
    ("InviteInvalid", "invite_invalid", 404),
    ("StaleAttempt", "stale_attempt", 409),
    ("ClaimConflict", "claim_conflict", 409),
    ("VersionConflict", "version_conflict", 409),
    ("VersionSuperseded", "version_superseded", 409),
    ("BriefVersionConflict", "brief_version_conflict", 409),
    ("IdempotencyConflict", "idempotency_conflict", 409),
    ("TaskStateInvalid", "task_state_invalid", 409),
    ("QuotaExceeded", "quota_exceeded", 409),
    ("RegistrationUnavailable", "registration_unavailable", 503),
    ("CredentialStoreUnavailable", "credential_store_unavailable", 503),
    ("RateLimited", "rate_limited", 429),
    ("InvalidCursor", "invalid_cursor", 400),
    ("CursorExpired", "cursor_expired", 410),
    ("ValidationFailed", "validation_failed", 422),
    ("NotFound", "not_found", 404),
    ("TaskBlocked", "task_blocked", 409),
    ("SecretDetected", "secret_detected", 422),
    ("TokenInQuery", "token_in_query", 400),
)


def _all_subclasses(cls: type[CollectiveError]) -> set[type[CollectiveError]]:
    found: set[type[CollectiveError]] = set()
    for sub in cls.__subclasses__():
        found.add(sub)
        found |= _all_subclasses(sub)
    return found


def test_every_subclass_has_code_and_status() -> None:
    subclasses: dict[str, Any] = {cls.__name__: cls for cls in _all_subclasses(CollectiveError)}
    assert set(subclasses) == {name for name, _, _ in _EXPECTED}
    for name, code, status in _EXPECTED:
        cls = subclasses[name]
        assert code == cls.CODE, name
        assert status == cls.STATUS, name
        instance = cls()
        assert instance.code == code, name
        assert instance.status == status, name
        assert instance.message, name
        assert getattr(errors, name) is cls


def test_envelope_shape() -> None:
    exc = NotFound("No such task.", details={"task_id": "t-1"})
    parts = error_parts(exc)
    assert parts is not None
    assert error_envelope(parts, "req-123") == {
        "error": {
            "code": "not_found",
            "message": "No such task.",
            "request_id": "req-123",
            "details": {"task_id": "t-1"},
        }
    }
    assert error_envelope(parts, None) == {
        "error": {
            "code": "not_found",
            "message": "No such task.",
            "request_id": None,
            "details": {"task_id": "t-1"},
        }
    }


def test_unknown_exception_has_no_parts() -> None:
    assert error_parts(ValueError("boom")) is None
    assert error_parts(RuntimeError()) is None


def test_codes_are_unique() -> None:
    codes = [code for _, code, _ in _EXPECTED]
    assert len(codes) == len(set(codes))
    assert len(_EXPECTED) == len(_all_subclasses(CollectiveError))


def test_rate_limited_carries_retry_after() -> None:
    assert RateLimited(retry_after_seconds=2.1).headers == {"Retry-After": "3"}
    assert RateLimited(retry_after_seconds=3).headers == {"Retry-After": "3"}
    assert RateLimited().headers == {}
    assert NotFound().headers == {}
