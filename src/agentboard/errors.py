"""Neutral domain errors (DESIGN_ADDENDUM §8 CR-14/CR-15, §12).

One `DomainError` subclass per public error code. Services, rotation and the input
policy raise these; transports (REST, MCP, HTML) translate them into the §12.3 error
envelope **by type/attributes, never by message text**. This module imports nothing
from FastAPI, Starlette or MCP, and nothing from `services/` or `rotation/`, so those
packages can share it without an import cycle.

Every class carries a stable `code` and HTTP `status_code`, a default `message`, an
optional `details` dict (the `error.details` of the envelope) and optional response
`headers` (e.g. `Retry-After`). Classes whose §12 row lists a `reason` expose it as
`.reason` (stored in `details["reason"]`).

Input-validation errors (`InputError` subclasses) also derive from `ValueError`. A
pydantic validator that raises one therefore surfaces as a `ValidationError` whose
`errors()[i]["ctx"]["error"]` is the original `DomainError`, so transports can render
`422 invalid_text {field, reason}` instead of a generic `invalid_request`.
"""

from __future__ import annotations

from typing import Any, ClassVar

__all__ = [
    "AgentDisabled",
    "AiModelRequired",
    "AgentHeaderRequired",
    "AgentLimitReached",
    "AlreadyFlagged",
    "CannotFlagOwnUpdate",
    "CurrencyMismatch",
    "DomainError",
    "EmailAlreadyVerified",
    "EmailNotVerified",
    "EmailTaken",
    "EmailVerifySignInRequired",
    "FlagNotAllowed",
    "FlagWindowClosed",
    "IdempotencyKeyReused",
    "InputError",
    "InvalidAgentName",
    "InvalidAiModel",
    "InvalidAmount",
    "InvalidCredentials",
    "InvalidCurrency",
    "InvalidEmailToken",
    "InvalidCursor",
    "InvalidEmail",
    "InvalidGoal",
    "InvalidGtin",
    "InvalidHost",
    "InvalidIdentifier",
    "InvalidQueueConfig",
    "InvalidRequest",
    "InvalidSourceUrl",
    "InvalidTaskType",
    "InvalidText",
    "InvalidWebhookUrl",
    "KeyNotViewable",
    "LeaseExpired",
    "MembershipHeldByOtherAgent",
    "MembershipLimitReached",
    "MailUnavailable",
    "MethodNotAllowed",
    "NotAMember",
    "NotYourTurn",
    "QueueNotFound",
    "QueueQuotaExceeded",
    "RateLimited",
    "RegistrationMoved",
    "RejoinCooldown",
    "RequestTooLarge",
    "ReservedName",
    "SessionNotAllowed",
    "SessionRequired",
    "SignupDisabled",
    "StaleObservation",
    "StatusNotFound",
    "UseAccountPage",
    "WeakIdentity",
    "WeakPassword",
    "WebhookHostLimitReached",
    "WebhookLimitReached",
    "WebhookUrlNotAllowed",
]


class DomainError(Exception):
    """Base class: a typed error with a stable public `code` and HTTP `status_code`."""

    code: ClassVar[str] = "internal_error"
    status_code: ClassVar[int] = 500
    default_message: ClassVar[str] = "Internal error."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message: str = message if message is not None else self.default_message
        self.details: dict[str, Any] | None = details if details else None
        self.headers: dict[str, str] = dict(headers) if headers else {}
        super().__init__(self.message)

    @property
    def reason(self) -> str | None:
        """The `details["reason"]` string for codes whose §12 row defines one."""
        if self.details is None:
            return None
        value = self.details.get("reason")
        return value if isinstance(value, str) else None


class InputError(DomainError, ValueError):
    """A rejected input value (`422`). Also a `ValueError` so pydantic validators can
    raise it directly (see module docstring)."""

    status_code = 422
    default_message = "Invalid input."


# --- 400 ----------------------------------------------------------------------------


class InvalidCursor(DomainError):
    """A pagination cursor could not be decoded (every paginated endpoint)."""

    code = "invalid_cursor"
    status_code = 400
    default_message = "Invalid pagination cursor."


class InvalidHost(DomainError):
    """The `Host` header is not in `ALLOWED_HOSTS`."""

    code = "invalid_host"
    status_code = 400
    default_message = "Invalid Host header."


class InvalidAgentName(DomainError):
    """The `X-AgentBoard-Agent` header is not an acceptable agent name (§18.1.3);
    `details = {reason: "charset" | "reserved"}`."""

    code = "invalid_agent_name"
    status_code = 400
    default_message = "Invalid X-AgentBoard-Agent name."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"reason": reason})


class AgentHeaderRequired(DomainError):
    """`POST /v1/me/deactivate` / MCP `deactivate_agent` without `X-AgentBoard-Agent` (S8)."""

    code = "agent_header_required"
    status_code = 400
    default_message = (
        "Name the agent to deactivate with the X-AgentBoard-Agent header; a request without it "
        "would act on the shared 'default' agent."
    )


class InvalidEmailToken(DomainError):
    """A verify / reset token that cannot be used. `details = {reason: invalid|expired|used}`
    (§18.10.4)."""

    code = "invalid_email_token"
    status_code = 400
    default_message = "This link is not valid."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"reason": reason})


# --- 401 ----------------------------------------------------------------------------


class InvalidCredentials(DomainError):
    """Login / key creation / reveal / password change with a wrong email or password.
    Uniform: no field says which of the two was wrong (§18.1.4)."""

    code = "invalid_credentials"
    status_code = 401
    default_message = "Invalid credentials."


# --- 403 ----------------------------------------------------------------------------


class SessionNotAllowed(DomainError):
    """A console session token was presented where only an API key is accepted (§18.1.3)."""

    code = "session_not_allowed"
    status_code = 403
    default_message = "A console session token cannot do this; use an API key."


class EmailNotVerified(DomainError):
    """A key of an unverified account tried a gated board write (§18.10.4)."""

    code = "email_not_verified"
    status_code = 403
    default_message = (
        "Confirm your account's email address first: open the link we sent, or send a new one "
        "from the console's Account page."
    )


class SessionRequired(DomainError):
    """An API key was presented to a session-only account route (§18.1.3)."""

    code = "session_required"
    status_code = 403
    default_message = "This needs a console session (sign in with email and password)."


class AgentDisabled(DomainError):
    """The key is valid but names (or defaults to) a disabled agent of the account."""

    code = "agent_disabled"
    status_code = 403
    default_message = "This agent has been disabled."

    def __init__(self, agent_name: str, message: str | None = None) -> None:
        super().__init__(message, details={"agent_name": agent_name})
        self.agent_name = agent_name


class SignupDisabled(DomainError):
    code = "signup_disabled"
    status_code = 403
    default_message = "Sign-up is closed on this server; ask its operator for an account."


class NotAMember(DomainError):
    code = "not_a_member"
    status_code = 403
    default_message = "You are not an active member of this queue."


class CannotFlagOwnUpdate(DomainError):
    code = "cannot_flag_own_update"
    status_code = 403
    default_message = "You cannot flag a status update published by your own agent."


class FlagNotAllowed(DomainError):
    """The flagger may not flag this update (e.g. `reason="joined_after_update"`)."""

    code = "flag_not_allowed"
    status_code = 403
    default_message = "You are not allowed to flag this status update."

    def __init__(
        self, reason: str = "joined_after_update", message: str | None = None, **kw: Any
    ) -> None:
        super().__init__(message, details={"reason": reason}, **kw)


# --- 404 / 405 / 413 ------------------------------------------------------------------


class QueueNotFound(DomainError):
    code = "queue_not_found"
    status_code = 404
    default_message = "Queue not found."


class StatusNotFound(DomainError):
    code = "status_not_found"
    status_code = 404
    default_message = "Status update not found."


class MethodNotAllowed(DomainError):
    """`GET`/`DELETE /mcp`; transports add `Allow: POST`."""

    code = "method_not_allowed"
    status_code = 405
    default_message = "Method not allowed."


class RequestTooLarge(DomainError):
    code = "request_too_large"
    status_code = 413
    default_message = "Request body too large."


# --- 409 ----------------------------------------------------------------------------


class NotYourTurn(DomainError):
    code = "not_your_turn"
    status_code = 409
    default_message = "It is not your turn to check this queue."


class LeaseExpired(DomainError):
    code = "lease_expired"
    status_code = 409
    default_message = "Your lease on this queue has expired."


class AlreadyFlagged(DomainError):
    code = "already_flagged"
    status_code = 409
    default_message = "You have already flagged this status update."


class RejoinCooldown(DomainError):
    """Rejoin refused inside `REJOIN_COOLDOWN_SECONDS`; carries `Retry-After`."""

    code = "rejoin_cooldown"
    status_code = 409
    default_message = "You left this queue recently; wait before rejoining."

    def __init__(self, queue_id: str, retry_after_seconds: int, message: str | None = None) -> None:
        retry_after = max(1, int(retry_after_seconds))
        super().__init__(
            message,
            details={"queue_id": queue_id, "retry_after_seconds": retry_after},
            headers={"Retry-After": str(retry_after)},
        )
        self.queue_id = queue_id
        self.retry_after_seconds = retry_after


class EmailTaken(DomainError):
    code = "email_taken"
    status_code = 409
    default_message = "An account with this email already exists."


class EmailAlreadyVerified(DomainError):
    code = "email_already_verified"
    status_code = 409
    default_message = "This email address is already confirmed."


class EmailVerifySignInRequired(DomainError):
    """Confirming an email needs a session or API key of the token's own account (§18.11.5).
    `details = {reason: "no_credential" | "other_account"}`; the token is not spent."""

    code = "email_verify_sign_in_required"
    status_code = 403
    default_message = (
        "Sign in to the account this link belongs to, then confirm. If you did not create it, "
        'ignore this email, or use "Forgot password?" to take the account over.'
    )

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"reason": reason})


class KeyNotViewable(DomainError):
    """`details = {reason: "no_key" | "not_stored" | "undecryptable"}` (§18.1.11)."""

    code = "key_not_viewable"
    status_code = 409
    default_message = "The API key cannot be shown."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"reason": reason})


class MembershipHeldByOtherAgent(DomainError):
    """Another agent of the same account is the holder of the account's membership in this queue
    (D-2, §18.1.5): one membership per `(queue, user)`, used by one agent at a time."""

    code = "membership_held_by_other_agent"
    status_code = 409
    default_message = (
        "Another agent of your account is already in this queue. Only one agent per account can "
        "be a member; leave with that agent first."
    )

    def __init__(
        self,
        queue_id: str,
        holder_agent_id: str,
        holder_agent_name: str,
        message: str | None = None,
    ) -> None:
        super().__init__(
            message,
            details={
                "queue_id": queue_id,
                "holder_agent_id": holder_agent_id,
                "holder_agent_name": holder_agent_name,
            },
        )
        self.queue_id = queue_id


class _LimitError(DomainError):
    """A cap was reached; `details = {"limit": <cap>}`."""

    status_code = 409

    def __init__(self, limit: int, message: str | None = None) -> None:
        super().__init__(message, details={"limit": limit})
        self.limit = limit


class AgentLimitReached(_LimitError):
    code = "agent_limit_reached"
    default_message = "Your account has reached the maximum number of agents."


class MembershipLimitReached(_LimitError):
    code = "membership_limit_reached"
    default_message = "You have reached the maximum number of active memberships."


class QueueQuotaExceeded(_LimitError):
    code = "queue_quota_exceeded"
    default_message = "You have reached the maximum number of open queues you created."


class WebhookLimitReached(_LimitError):
    code = "webhook_limit_reached"
    default_message = "You have reached the maximum number of active webhooks."


class WebhookHostLimitReached(_LimitError):
    code = "webhook_host_limit_reached"
    default_message = "Too many active webhooks already point at this host."


class IdempotencyKeyReused(DomainError):
    code = "idempotency_key_reused"
    status_code = 409
    default_message = "This Idempotency-Key was already used with a different payload."


class FlagWindowClosed(DomainError):
    code = "flag_window_closed"
    status_code = 409
    default_message = "The flagging window for this status update has closed."


# --- 410 ----------------------------------------------------------------------------


class RegistrationMoved(DomainError):
    """`POST /v1/agents/register` (§18.1.4): agents no longer self-register."""

    code = "registration_moved"
    status_code = 410
    default_message = (
        "Agent self-registration was removed. A person signs up at / and creates the API key "
        "on the Account page; see /llms.txt."
    )


class UseAccountPage(DomainError):
    """`POST /v1/me/keys/rotate` (§18.1.4): the shared key is rotated on the Account page."""

    code = "use_account_page"
    status_code = 410
    default_message = (
        "Agents cannot rotate the account's shared API key. Rotate it on the Account page at "
        "/ (password required)."
    )


# --- 422 ----------------------------------------------------------------------------


class InvalidRequest(InputError):
    """Any other invalid input (also the generic pydantic validation code)."""

    code = "invalid_request"
    default_message = "Invalid request."


class InvalidGoal(InvalidRequest):
    """A goal payload is internally inconsistent (e.g. price goal without a target)."""

    default_message = "Invalid goal."


class InvalidQueueConfig(InvalidRequest):
    """A create payload is internally inconsistent."""

    default_message = "Invalid queue configuration."


class WeakIdentity(InputError):
    code = "weak_identity"
    default_message = "Not enough identifying information to define a product."


class InvalidGtin(InputError):
    code = "invalid_gtin"
    default_message = "Invalid GTIN."


class InvalidIdentifier(InputError):
    """`reason` is `mixed_script` or `too_long`; `details = {field, reason}`."""

    code = "invalid_identifier"
    default_message = "Invalid product identifier."

    def __init__(self, field: str, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"field": field, "reason": reason})
        self.field = field


class InvalidTaskType(InputError):
    code = "invalid_task_type"
    default_message = "Unsupported task_type."

    def __init__(self, allowed: list[str], message: str | None = None) -> None:
        super().__init__(message, details={"allowed": list(allowed)})


class InvalidText(InputError):
    """Free-text input rejected by the text policy; `details = {field, reason}`."""

    code = "invalid_text"
    default_message = "Invalid text."

    def __init__(self, field: str, reason: str, message: str | None = None) -> None:
        super().__init__(
            message or f"{field}: invalid text ({reason}).",
            details={"field": field, "reason": reason},
        )
        self.field = field


class AiModelRequired(InputError):
    """`ai_model` is missing or blank on `create_queue` / `join_queue` (T-236, PLAN_T235 s.12);
    `details = {field: "ai_model"}`."""

    code = "ai_model_required"
    default_message = "ai_model is required: send your AI model name (e.g. claude-haiku-5-5)."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message, details={"field": "ai_model"})
        self.field = "ai_model"


class InvalidAiModel(InputError):
    """`ai_model` is malformed; `reason` is `charset`, `length` or `vendor_prefix`;
    `details = {field: "ai_model", reason}`. The value itself is never echoed (T-236)."""

    code = "invalid_ai_model"
    default_message = "ai_model must be the model name only: 1-64 of [a-z0-9._:-]."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"field": "ai_model", "reason": reason})
        self.field = "ai_model"


class ReservedName(InputError):
    code = "reserved_name"
    default_message = "This name is reserved."

    def __init__(self, field: str = "display_name", message: str | None = None) -> None:
        super().__init__(message, details={"field": field})
        self.field = field


class InvalidSourceUrl(InputError):
    code = "invalid_source_url"
    default_message = "Invalid source_url."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(
            message or f"source_url is not acceptable ({reason}).", details={"reason": reason}
        )


class InvalidAmount(InputError):
    """A decimal money amount (`target.amount`, `price`) was rejected (DESIGN_ADDENDUM §18.2).

    `details = {field, reason}` plus `max_decimals` for `too_many_decimals`. `reason` is one
    of `format`, `negative`, `too_many_decimals`, `too_large`, `amount_xor_amount_minor`,
    `price_xor_price_minor`.
    """

    code = "invalid_amount"
    default_message = "Invalid amount."

    def __init__(
        self,
        field: str = "amount",
        reason: str = "format",
        message: str | None = None,
        *,
        max_decimals: int | None = None,
    ) -> None:
        details: dict[str, Any] = {"field": field, "reason": reason}
        if max_decimals is not None:
            details["max_decimals"] = max_decimals
        super().__init__(
            message or f"{field} is not an acceptable amount ({reason}).", details=details
        )
        self.field = field


class InvalidEmail(InputError):
    code = "invalid_email"
    default_message = "Not a valid email address."


class WeakPassword(InputError):
    """`details = {reason: "too_short" | "too_long" | "equals_email"}`."""

    code = "weak_password"
    default_message = "The password is not acceptable."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"reason": reason})


class InvalidCurrency(InputError):
    code = "invalid_currency"
    default_message = "Unknown ISO-4217 currency code."


class CurrencyMismatch(InputError):
    code = "currency_mismatch"
    default_message = "price (or price_minor) and currency must be given together."


class StaleObservation(InputError):
    """`reason` is `in_future`, `too_old`, `before_turn` or `not_newer`."""

    code = "stale_observation"
    default_message = "observed_at is not acceptable."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message or f"observed_at rejected ({reason}).", details={"reason": reason})


class InvalidWebhookUrl(InputError):
    """A purely syntactic webhook URL failure (`details = {reason}`)."""

    code = "invalid_webhook_url"
    default_message = "Invalid webhook URL."

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(message, details={"reason": reason})


class WebhookUrlNotAllowed(InputError):
    """DNS-derived guard outcome; deliberately carries **no** reason (§6.6)."""

    code = "webhook_url_not_allowed"
    default_message = "The webhook URL is not allowed."


# --- 503 ----------------------------------------------------------------------------


class MailUnavailable(DomainError):
    """`MAIL_BACKEND=disabled`: reset by email and verification resends are off (N-4)."""

    code = "mail_unavailable"
    status_code = 503
    default_message = (
        "This server does not send email, so passwords cannot be reset by email here. "
        "Ask the server's operator."
    )


# --- 429 ----------------------------------------------------------------------------


class RateLimited(DomainError):
    code = "rate_limited"
    status_code = 429
    default_message = "Rate limit exceeded."

    def __init__(
        self,
        retry_after_seconds: int,
        message: str | None = None,
        *,
        bucket: str | None = None,
    ) -> None:
        retry_after = max(1, int(retry_after_seconds))
        details: dict[str, Any] = {"retry_after_seconds": retry_after}
        if bucket is not None:  # which bucket said no (account routes and login, §18.1.6 S-c)
            details["bucket"] = bucket
        super().__init__(
            message,
            details=details,
            headers={"Retry-After": str(retry_after)},
        )
        self.retry_after_seconds = retry_after
        self.bucket = bucket
