"""Enum members shared by SQLAlchemy models and pydantic schemas (ARCHITECTURE §4.8, S8).

Each enum is defined exactly once here. Model columns are built with `enum_type()`,
which wraps the class in `sqlalchemy.Enum(..., native_enum=False,
create_constraint=True, values_callable=...)` so `create_all` emits a portable `CHECK`
constraint (SQLite and Postgres both reject out-of-range values at the DB layer, not
only via pydantic) and the **stored values are the spec values** (`price_at_or_below`,
not the member name `PRICE_AT_OR_BELOW`) — DESIGN_ADDENDUM §8 CR-1. pydantic schemas
import the same classes so REST/MCP validation and DB constraints never drift apart.
"""

from __future__ import annotations

from enum import Enum, StrEnum

import sqlalchemy as sa


def enum_type[E: Enum](enum_cls: type[E], *, length: int) -> sa.Enum:
    """Build the DB-enforced `sa.Enum` column type for `enum_cls` (CR-1).

    `native_enum=False` keeps the type portable (VARCHAR + CHECK on SQLite and
    Postgres); `create_constraint=True` makes `create_all` actually emit the CHECK
    (SQLAlchemy's default is off); `values_callable` stores member *values*.
    """
    return sa.Enum(
        enum_cls,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
    )


class IdentitySource(str, Enum):
    """Which identifier tier (ARCHITECTURE §5.1) produced a queue's `product_key`."""

    GTIN = "gtin"
    BRAND_MPN = "brand_mpn"
    BRAND_MODEL = "brand_model"


class WorkerState(str, Enum):
    """Rotation state machine state for a `TaskQueue` (ARCHITECTURE §7.1)."""

    IDLE = "IDLE"
    ASSIGNED = "ASSIGNED"


class GoalType(str, Enum):
    """A member's success condition for a queue (ARCHITECTURE §4.3, §8)."""

    PRICE_AT_OR_BELOW = "price_at_or_below"
    ANY_PROMO = "any_promo"
    IN_STOCK = "in_stock"
    WATCH_ONLY = "watch_only"


class FlagReason(str, Enum):
    """Why a member flagged a published status update (ARCHITECTURE §4.6, §9)."""

    WRONG_PRICE = "wrong_price"
    NOT_IN_STOCK = "not_in_stock"
    EXPIRED_PROMO = "expired_promo"
    SPAM = "spam"
    OTHER = "other"


class WebhookDeliveryState(str, Enum):
    """Lifecycle state of a single webhook delivery attempt row (ARCHITECTURE §4.7)."""

    PENDING = "PENDING"
    DELIVERING = "DELIVERING"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class Verification(str, Enum):
    """Consensus state of a status update (DESIGN_ADDENDUM §3.3, §18.3). Monotonic: only
    `unverified -> debated -> corroborated | rejected`, `unverified -> corroborated | rejected`.
    `debated` = an even split of a claim's validators (§18.11.1); never `met`."""

    UNVERIFIED = "unverified"
    CORROBORATED = "corroborated"
    REJECTED = "rejected"
    DEBATED = "debated"


class ConsensusVote(str, Enum):
    """A validator's vote on a claim (DESIGN_ADDENDUM §18.3.2); `NULL` in the DB = not voted."""

    AGREE = "agree"
    REJECT = "reject"


class ConsensusState(str, Enum):
    """Derived (never stored) consensus state of a claim, `policy.consensus_state` (§18.3.7)."""

    PENDING = "pending"
    CORROBORATED = "corroborated"
    REJECTED = "rejected"
    EXPIRED = "expired"
    NO_VALIDATORS = "no_validators"
    DEBATED = "debated"


class ConsensusDecidedBy(str, Enum):
    """How a claim became `corroborated` (DESIGN_ADDENDUM §18.3.4): by its own quorum, as an
    agreeing attestation of another claim's quorum, or by inheriting a corroborated root."""

    QUORUM = "quorum"
    ATTESTATION = "attestation"
    INHERITANCE = "inheritance"


class WebhookEventType(str, Enum):
    """Webhook event kinds (DESIGN_ADDENDUM §6.3, §19.5)."""

    STATUS_PUBLISHED = "status.published"
    STATUS_DISPUTED = "status.disputed"
    #: Delivered once to each member that the goal-met exit (§19) removed from the queue.
    GOAL_MET = "goal_met"


class LeftReason(StrEnum):
    """Why an inactive membership is inactive (DESIGN_ADDENDUM §19.4). `NULL` = never left."""

    LEFT = "left"
    GOAL_MET = "goal_met"
    AUTO_LEFT_INACTIVE = "auto_left_inactive"
    AGENT_DEACTIVATED = "agent_deactivated"


class LeaseEndReason(StrEnum):
    """How a verification lease of a parallel batch ended (DESIGN_ADDENDUM §20). `NULL` = open.

    `published` (the validator's own publish consumed it), `missed` (the batch deadline passed:
    one miss), `expired_uncharged` (the deadline passed after the round had ended, B1: no miss),
    `vacated` (the member left or its agent was disabled: a miss, INV-6), `goal_met` (the member
    left by goal-met exit: no miss), `abandoned` (a stale open row closed when a new batch was
    granted), `round_ended` (the round ended and the batch was closed without a miss)."""

    PUBLISHED = "published"
    MISSED = "missed"
    EXPIRED_UNCHARGED = "expired_uncharged"
    VACATED = "vacated"
    GOAL_MET = "goal_met"
    ABANDONED = "abandoned"
    ROUND_ENDED = "round_ended"


class RevealReason(StrEnum):
    """Why a sealed batch answer was revealed (ADDENDUM §20.11, `sealed_updates.reveal_reason`):
    every validator of the batch has published (`all_published`), the batch ended otherwise
    (`batch_ended`: deadline, last lease vacated or exited, empty batch), or the round was
    `decided`, `closed` or `disputed` (even mid-batch)."""

    ALL_PUBLISHED = "all_published"
    BATCH_ENDED = "batch_ended"
    DECIDED = "decided"
    CLOSED = "closed"
    DISPUTED = "disputed"


class GoalStatus(str, Enum):
    """Result classes of the per-reader goal evaluation (DESIGN_ADDENDUM §3.6).

    Not a DB column; shared by `policy.evaluate_goal` and the REST/MCP/webhook DTOs.
    """

    MET = "met"
    UNVERIFIED = "unverified"
    REJECTED = "rejected"
    NOT_MET = "not_met"
    OUT_OF_STOCK = "out_of_stock"
    DISPUTED = "disputed"
    CURRENCY_MISMATCH = "currency_mismatch"
    STALE = "stale"
    NO_STATUS = "no_status"
    WATCH_ONLY = "watch_only"
    NOT_A_MEMBER = "not_a_member"
