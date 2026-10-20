# ruff: noqa: PLR2004  # asserting literal status codes and limits is the point of these tests
"""Tests for `agentboard.errors` (DESIGN_ADDENDUM §8 CR-14, §12): every public code has one
typed class with the documented HTTP status, details and headers."""

from __future__ import annotations

import inspect
from collections.abc import Callable

from agentboard import errors
from agentboard.errors import (
    AgentDisabled,
    AgentLimitReached,
    DomainError,
    FlagNotAllowed,
    InputError,
    InvalidAgentName,
    InvalidAiModel,
    InvalidIdentifier,
    InvalidSourceUrl,
    InvalidTaskType,
    InvalidText,
    InvalidWebhookUrl,
    KeyNotViewable,
    MembershipHeldByOtherAgent,
    MembershipLimitReached,
    QueueQuotaExceeded,
    RateLimited,
    RejoinCooldown,
    ReservedName,
    StaleObservation,
    WeakPassword,
    WebhookHostLimitReached,
    WebhookLimitReached,
)

#: code -> HTTP status for every row of DESIGN_ADDENDUM §12 plus the legacy domain codes.
EXPECTED_CODES = {
    # §12 additions/changes
    "invalid_cursor": 400,
    "invalid_host": 400,
    "invalid_agent_name": 400,  # §18.5 (accounts)
    "agent_header_required": 400,
    "invalid_credentials": 401,
    "cannot_flag_own_update": 403,
    "flag_not_allowed": 403,
    "session_not_allowed": 403,
    "session_required": 403,
    "agent_disabled": 403,
    "signup_disabled": 403,
    "method_not_allowed": 405,
    "email_taken": 409,
    "email_not_verified": 403,  # §18.10.4
    "invalid_email_token": 400,
    "email_verify_sign_in_required": 403,  # §18.11.5
    "email_already_verified": 409,
    "mail_unavailable": 503,
    "key_not_viewable": 409,
    "agent_limit_reached": 409,
    "membership_held_by_other_agent": 409,
    "registration_moved": 410,
    "use_account_page": 410,
    "rejoin_cooldown": 409,
    "membership_limit_reached": 409,
    "queue_quota_exceeded": 409,
    "idempotency_key_reused": 409,
    "flag_window_closed": 409,
    "webhook_limit_reached": 409,
    "webhook_host_limit_reached": 409,
    "request_too_large": 413,
    "invalid_task_type": 422,
    "invalid_identifier": 422,
    "ai_model_required": 422,  # T-236
    "invalid_ai_model": 422,  # T-236
    "invalid_text": 422,
    "reserved_name": 422,
    "invalid_source_url": 422,
    "invalid_currency": 422,
    "invalid_amount": 422,  # §18.2 (T-159)
    "invalid_email": 422,
    "weak_password": 422,
    "stale_observation": 422,
    "webhook_url_not_allowed": 422,
    "rate_limited": 429,
    # legacy domain codes (FIX_PLAN FX-1 acceptance criteria)
    "not_a_member": 403,
    "queue_not_found": 404,
    "status_not_found": 404,
    "not_your_turn": 409,
    "lease_expired": 409,
    "already_flagged": 409,
    "weak_identity": 422,
    "invalid_gtin": 422,
    "invalid_request": 422,
    "currency_mismatch": 422,
    "invalid_webhook_url": 422,  # §6.6: purely syntactic webhook URL failures
}
REMOVED_CODES = {
    "webhooks_unavailable",
    "already_a_member",
    "no_assignable_member",
    "ssrf_blocked",
    "webhook_host_unresolvable",
}


def _concrete_classes() -> dict[str, type[DomainError]]:
    found: dict[str, type[DomainError]] = {}
    for _, cls in inspect.getmembers(errors, inspect.isclass):
        if issubclass(cls, DomainError) and cls is not DomainError and cls.code != "internal_error":
            found.setdefault(cls.code, cls)
    return found


def test_every_documented_code_has_a_class_with_the_documented_status() -> None:
    classes = _concrete_classes()
    for code, status in EXPECTED_CODES.items():
        assert code in classes, f"no DomainError for {code}"
        assert classes[code].status_code == status, code


def test_removed_codes_are_absent() -> None:
    assert REMOVED_CODES.isdisjoint(_concrete_classes())


def test_codes_are_unique_across_classes_except_deliberate_subclasses() -> None:
    by_code: dict[str, list[type[DomainError]]] = {}
    for _, cls in inspect.getmembers(errors, inspect.isclass):
        if issubclass(cls, DomainError) and cls.code != "internal_error":
            by_code.setdefault(cls.code, []).append(cls)
    for code, classes in by_code.items():
        # only InvalidGoal / InvalidQueueConfig share `invalid_request` with InvalidRequest
        assert len(classes) == 1 or code == "invalid_request", (code, classes)


#: Constructors for the classes whose `__init__` takes required arguments.
SPECIAL_FACTORIES: dict[type[DomainError], Callable[[], DomainError]] = {
    InvalidIdentifier: lambda: InvalidIdentifier("brand", "too_long"),
    InvalidAiModel: lambda: InvalidAiModel("charset"),
    InvalidText: lambda: InvalidText("title", "markup"),
    InvalidSourceUrl: lambda: InvalidSourceUrl("scheme"),
    StaleObservation: lambda: StaleObservation("in_future"),
    InvalidWebhookUrl: lambda: InvalidWebhookUrl("scheme"),
    InvalidTaskType: lambda: InvalidTaskType(["price_watch"]),
    RejoinCooldown: lambda: RejoinCooldown("q1", 5),
    RateLimited: lambda: RateLimited(5),
    MembershipLimitReached: lambda: MembershipLimitReached(100),
    QueueQuotaExceeded: lambda: QueueQuotaExceeded(100),
    WebhookLimitReached: lambda: WebhookLimitReached(100),
    WebhookHostLimitReached: lambda: WebhookHostLimitReached(100),
    AgentLimitReached: lambda: AgentLimitReached(20),
    AgentDisabled: lambda: AgentDisabled("laptop"),
    InvalidAgentName: lambda: InvalidAgentName("charset"),
    KeyNotViewable: lambda: KeyNotViewable("no_key"),
    errors.InvalidEmailToken: lambda: errors.InvalidEmailToken("expired"),
    errors.EmailVerifySignInRequired: lambda: errors.EmailVerifySignInRequired("no_credential"),
    MembershipHeldByOtherAgent: lambda: MembershipHeldByOtherAgent("q1", "a1", "laptop"),
    WeakPassword: lambda: WeakPassword("too_short"),
    errors.InvalidAmount: lambda: errors.InvalidAmount("target", "format"),
}


def test_classes_have_a_message_and_render_it() -> None:
    classes = set(_concrete_classes().values())
    assert len(classes) >= len(EXPECTED_CODES)
    for cls in classes:
        err = SPECIAL_FACTORIES[cls]() if cls in SPECIAL_FACTORIES else cls()
        assert err.message, cls
        assert str(err) == err.message
        assert isinstance(err.code, str)
        assert isinstance(err.headers, dict)
        assert err.status_code == cls.status_code


def test_base_error_defaults_and_custom_message() -> None:
    err = DomainError()
    assert (err.code, err.status_code) == ("internal_error", 500)
    assert err.details is None
    assert err.reason is None
    custom = errors.NotAMember("nope", details={"queue_id": "q1"}, headers={"X-Test": "1"})
    assert custom.message == "nope"
    assert custom.details == {"queue_id": "q1"}
    assert custom.headers == {"X-Test": "1"}


def test_rejoin_cooldown_carries_details_and_retry_after() -> None:
    err = RejoinCooldown("q-1", 421)
    assert err.details == {"queue_id": "q-1", "retry_after_seconds": 421}
    assert err.headers == {"Retry-After": "421"}
    assert RejoinCooldown("q-1", 0).headers == {"Retry-After": "1"}  # never 0 or negative


def test_rate_limited_carries_retry_after() -> None:
    err = RateLimited(12)
    assert err.details == {"retry_after_seconds": 12}
    assert err.headers == {"Retry-After": "12"}
    assert err.retry_after_seconds == 12


def test_rate_limited_names_the_bucket_when_given() -> None:
    """§18.1.6 S-c: account routes and login say which bucket refused."""
    err = RateLimited(7, bucket="password_reentry")
    assert err.details == {"retry_after_seconds": 7, "bucket": "password_reentry"}
    assert err.bucket == "password_reentry"
    assert RateLimited(7).details == {"retry_after_seconds": 7}


def test_account_errors_carry_their_details() -> None:
    assert KeyNotViewable("not_stored").details == {"reason": "not_stored"}
    assert WeakPassword("equals_email").reason == "equals_email"
    assert InvalidAgentName("reserved").reason == "reserved"
    assert AgentDisabled("laptop").details == {"agent_name": "laptop"}
    held = MembershipHeldByOtherAgent("q1", "a1", "laptop")
    assert held.details == {
        "queue_id": "q1",
        "holder_agent_id": "a1",
        "holder_agent_name": "laptop",
    }
    assert AgentLimitReached(20).details == {"limit": 20}


def test_limit_errors_expose_the_limit() -> None:
    for cls in (
        MembershipLimitReached,
        QueueQuotaExceeded,
        WebhookLimitReached,
        WebhookHostLimitReached,
    ):
        err = cls(100)
        assert err.details == {"limit": 100}
        assert err.limit == 100
        assert err.status_code == 409


def test_reason_bearing_errors_expose_reason() -> None:
    assert StaleObservation("before_turn").reason == "before_turn"
    assert StaleObservation("before_turn").details == {"reason": "before_turn"}
    assert InvalidSourceUrl("userinfo").reason == "userinfo"
    assert FlagNotAllowed().details == {"reason": "joined_after_update"}
    assert FlagNotAllowed().reason == "joined_after_update"
    assert InvalidIdentifier("brand", "mixed_script").details == {
        "field": "brand",
        "reason": "mixed_script",
    }
    assert InvalidText("title", "markup").details == {"field": "title", "reason": "markup"}
    assert ReservedName().details == {"field": "display_name"}
    assert InvalidTaskType(["price_watch"]).details == {"allowed": ["price_watch"]}


def test_webhook_url_not_allowed_carries_no_reason() -> None:
    """SEC-15/§6.6: DNS-derived guard outcomes are opaque to the client."""
    err = errors.WebhookUrlNotAllowed()
    assert err.details is None
    assert err.reason is None


def test_input_errors_are_value_errors_so_pydantic_validators_can_raise_them() -> None:
    for cls in (InvalidText, ReservedName, InvalidSourceUrl, errors.WeakIdentity):
        assert issubclass(cls, InputError)
        assert issubclass(cls, ValueError)
        assert issubclass(cls, DomainError)
    assert not issubclass(errors.NotAMember, ValueError)
    assert issubclass(errors.InvalidGoal, errors.InvalidRequest)
    assert issubclass(errors.InvalidQueueConfig, errors.InvalidRequest)


def test_module_does_not_import_transports_or_services() -> None:
    """CR-15: neutral module, so rotation/services can share it without a cycle."""
    source = inspect.getsource(errors)
    for forbidden in ("fastapi", "starlette", "agentboard.services", "agentboard.rotation", "mcp"):
        assert f"import {forbidden}" not in source
        assert f"from {forbidden}" not in source
