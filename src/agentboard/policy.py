"""The executable form of DESIGN_ADDENDUM §1-§3: every rotation, parameter and trust
rule, implemented exactly once (§10).

Functions here are **pure**: no I/O, no clock reads (callers pass `now`), no session
access. The two `*_filter` helpers only build SQLAlchemy expressions. Services
(`rotation`, `membership_service`, `status_service`, `flag_service`) call these and
never re-implement a rule inline.

Inputs are duck-typed through small read-only Protocols, so a rule can be exercised
with a plain dataclass in a unit test or with the ORM row in a service.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, NamedTuple, Protocol

import sqlalchemy as sa

from agentboard.config import Settings
from agentboard.db import to_aware_utc
from agentboard.errors import AiModelRequired, InvalidAiModel
from agentboard.models.agent import Agent
from agentboard.models.enums import (
    ConsensusDecidedBy,
    ConsensusState,
    GoalStatus,
    GoalType,
    Verification,
)
from agentboard.models.membership import Membership
from agentboard.models.sealed_update import SealedUpdate
from agentboard.models.status_update import StatusUpdate
from agentboard.models.user import User

__all__ = [
    "GoalEvaluation",
    "GoalLike",
    "MemberState",
    "PollInput",
    "UpdateLike",
    "can_inherit",
    "clamp_requested_interval",
    "consensus_majority",
    "consensus_outcome",
    "consensus_outcome_at_end",
    "consensus_rechecking",
    "consensus_required",
    "consensus_state",
    "consensus_view",
    "corroborates",
    "dispute_threshold",
    "effective_params",
    "eligible_filter",
    "evaluate_goal",
    "freshness_seconds",
    "goal_met_filter",
    "is_eligible",
    "is_reliable",
    "latest_by_platform",
    "miss_updates",
    "needs_agreeing_run",
    "poll_after_seconds",
    "publish_success_updates",
    "quarantine_seconds",
    "recheck_due_at",
    "rejoin_allowed_at",
    "reliable_filter",
    "rests_on_disputed_root",
    "sealed_exists",
    "rotation_key",
    "round_continues",
    "same_value",
    "validator_offset",
    "verification_batch_size",
]

#: Doubling stops mattering long before this (the cap is a config value); it only
#: prevents building astronomically large integers for absurd levels.
_MAX_DOUBLINGS: Final = 40


# --- Protocols -------------------------------------------------------------------------


class MemberState(Protocol):
    """The membership attributes the rotation rules read (a `Membership` satisfies it)."""

    @property
    def active(self) -> bool: ...
    @property
    def consecutive_misses(self) -> int: ...
    @property
    def publish_count(self) -> int: ...
    @property
    def quarantine_level(self) -> int: ...
    @property
    def quarantined_until(self) -> datetime | None: ...


class GoalLike(Protocol):
    """A member's goal (a `Membership` satisfies it)."""

    @property
    def goal_type(self) -> GoalType: ...
    @property
    def target_price_minor(self) -> int | None: ...
    @property
    def target_currency(self) -> str | None: ...


class UpdateLike(Protocol):
    """The status-update attributes the trust rules read (a `StatusUpdate` satisfies it)."""

    @property
    def id(self) -> str: ...
    @property
    def platform(self) -> str: ...
    @property
    def user_id(self) -> str: ...
    @property
    def price_minor(self) -> int | None: ...
    @property
    def currency(self) -> str | None: ...
    @property
    def in_stock(self) -> bool: ...
    @property
    def promo_code(self) -> str | None: ...
    @property
    def observed_at(self) -> datetime: ...
    @property
    def verification(self) -> Verification: ...
    @property
    def disputed_at(self) -> datetime | None: ...
    @property
    def consensus_validators(self) -> int: ...
    @property
    def consensus_decided_by(self) -> ConsensusDecidedBy | None: ...
    @property
    def consensus_root_status_id(self) -> str | None: ...


# --- §1 rotation ------------------------------------------------------------------------


#: T-236: the AI model NAME of a membership (no vendor): trimmed, lower-cased, 1-64 characters.
AI_MODEL_MAX_LENGTH: Final = 64
AI_MODEL_PATTERN: Final = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,63}$")


def parse_ai_model(value: object) -> str:
    """Normalise and check the caller's `ai_model` (PLAN_T235 section 12.2): trim, lower-case,
    then `^[a-z0-9][a-z0-9._:-]{0,63}$`. Missing or blank -> `AiModelRequired`; otherwise a bad
    value -> `InvalidAiModel` with `reason` `vendor_prefix` (a `/`), `length` or `charset`. The
    value is never echoed in the error. Pure: no database access."""
    if value is None:
        raise AiModelRequired
    if not isinstance(value, str):
        raise InvalidAiModel("charset")
    model = value.strip().lower()
    if not model:
        raise AiModelRequired
    if "/" in model:
        raise InvalidAiModel("vendor_prefix")
    if len(model) > AI_MODEL_MAX_LENGTH:
        raise InvalidAiModel("length")
    if AI_MODEL_PATTERN.fullmatch(model) is None:
        raise InvalidAiModel("charset")
    return model


def rotation_key(queue_id: str, membership_id: str) -> str:
    """The member's immutable position in the queue's circular order (§1.1).

    `sha256(f"{queue_id}:{membership_id}")[:16]`. The membership id is server-generated
    and fixed per `(queue, agent)` forever, so an agent cannot choose its position.
    """
    return hashlib.sha256(f"{queue_id}:{membership_id}".encode()).hexdigest()[:16]


def is_eligible(
    m: MemberState,
    *,
    agent_disabled: bool,
    now: datetime,
    verified_only: bool,
    user_verified: bool,
) -> bool:
    """Eligible at `now`: active, agent not disabled, not currently quarantined (§1.2) and, while
    the email gate is on (`verified_only`, SL-8 §18.11.4), held by a verified user."""
    if not m.active or agent_disabled:
        return False
    if verified_only and not user_verified:
        return False
    until = m.quarantined_until
    return until is None or to_aware_utc(until) <= now


def is_reliable(
    m: MemberState,
    *,
    agent_disabled: bool,
    now: datetime,
    verified_only: bool,
    user_verified: bool,
) -> bool:
    """Reliable: eligible, has published at least once, and no outstanding misses (§1.2)."""
    return (
        is_eligible(
            m,
            agent_disabled=agent_disabled,
            now=now,
            verified_only=verified_only,
            user_verified=user_verified,
        )
        and m.publish_count > 0
        and m.consecutive_misses == 0
    )


def eligible_filter(now: datetime, *, verified_only: bool) -> sa.ColumnElement[bool]:
    """SQL mirror of `is_eligible`. The query must join `agents` (`Agent.disabled`).

    `verified_only` is **required** (SL-8, §18.11.4): every caller passes
    `settings.email_verification_required`; when true the holder's user must have confirmed an
    email, so unverified members get no seats, turns or flag-quorum count."""
    base = sa.and_(
        Membership.active.is_(True),
        Agent.disabled.is_(False),
        sa.or_(Membership.quarantined_until.is_(None), Membership.quarantined_until <= now),
    )
    if not verified_only:
        return base
    return sa.and_(
        base,
        Membership.user_id.in_(sa.select(User.id).where(User.email_verified_at.is_not(None))),
    )


def reliable_filter(now: datetime, *, verified_only: bool) -> sa.ColumnElement[bool]:
    """SQL mirror of `is_reliable`. The query must join `agents`."""
    return sa.and_(
        eligible_filter(now, verified_only=verified_only),
        Membership.publish_count > 0,
        Membership.consecutive_misses == 0,
    )


def quarantine_seconds(level: int, interval_seconds: int, settings: Settings) -> int:
    """Quarantine length for the `level`-th quarantine (1-based): doubling, capped (§1.3).

    `min(QUARANTINE_MAX, max(QUARANTINE_BASE, interval) * 2**(level-1))`.
    """
    if level < 1:
        msg = "quarantine level is 1-based"
        raise ValueError(msg)
    base = max(settings.quarantine_base_seconds, interval_seconds)
    scaled = base << min(level - 1, _MAX_DOUBLINGS)
    return min(settings.quarantine_max_seconds, scaled)


def miss_updates(
    m: MemberState, *, now: datetime, interval_seconds: int, settings: Settings
) -> dict[str, Any]:
    """Membership column updates for one **miss** (lease expiry or vacate while assigned).

    Increments `consecutive_misses`; when the threshold (`NEWCOMER_MAX_MISSES` for a
    member who never published, else `MAX_CONSECUTIVE_MISSES`) is reached, also enters
    quarantine: `quarantine_level += 1`, `quarantined_until = now + quarantine_seconds`.
    Misses are never decayed by anyone else's activity, so a released member that
    misses again is quarantined again immediately with double the duration (§1.3).
    The caller applies the result inside the guarded SAVEPOINT (R3).
    """
    misses = m.consecutive_misses + 1
    threshold = (
        settings.newcomer_max_misses if m.publish_count == 0 else settings.max_consecutive_misses
    )
    updates: dict[str, Any] = {"consecutive_misses": misses}
    if misses >= threshold:
        level = m.quarantine_level + 1
        updates["quarantine_level"] = level
        updates["quarantined_until"] = now + timedelta(
            seconds=quarantine_seconds(level, interval_seconds, settings)
        )
    return updates


def publish_success_updates(m: MemberState, *, now: datetime) -> dict[str, Any]:
    """Membership column updates for a **successful publish** (§1.3).

    Resets misses, counts the publish, steps the quarantine level down (floor 0) and
    clears any quarantine. The only thing that rehabilitates a member.
    """
    return {
        "consecutive_misses": 0,
        "publish_count": m.publish_count + 1,
        "quarantine_level": max(0, m.quarantine_level - 1),
        "quarantined_until": None,
        "last_worked_at": now,
    }


def rejoin_allowed_at(left_at: datetime, settings: Settings) -> datetime:
    """Earliest instant a member who left at `left_at` may rejoin (§1.6)."""
    return to_aware_utc(left_at) + timedelta(seconds=settings.rejoin_cooldown_seconds)


# --- §1 turn signal (GET /v1/me, MCP whoami; T-115 DR-1) ----------------------------------

#: Upper bound of `poll_after_seconds`, and its value for an agent with no active membership.
POLL_AFTER_MAX_SECONDS: Final = 300


class PollInput(NamedTuple):
    """What `poll_after_seconds` needs from one membership."""

    active: bool
    quarantined_until: datetime | None
    lease_seconds: int


def poll_after_seconds(
    memberships: Sequence[PollInput], *, now: datetime, settings: Settings
) -> int:
    """How long an agent may wait before it polls `GET /v1/me` again without missing a turn.

    About a third of the shortest lease among its active memberships (the agent learns of a
    turn at most `poll + one rotation tick` after the assignment, which leaves two thirds of a
    lease minus a tick for the check), never less than the rotation tick and never more than
    300 s. A quarantined membership cannot be assigned before its release, so it contributes
    the time until release instead. No active membership: 300 s. A hint, not a limit.
    """
    tick = settings.rotation_tick_seconds
    candidates: list[int] = []
    for m in memberships:
        if not m.active:
            continue
        until = to_aware_utc(m.quarantined_until) if m.quarantined_until is not None else None
        if until is not None and until > now:
            candidates.append(math.ceil((until - now).total_seconds()))
        else:
            candidates.append(m.lease_seconds // 3)
    result = min(candidates) if candidates else POLL_AFTER_MAX_SECONDS
    return _clamp(result, tick, POLL_AFTER_MAX_SECONDS)


# --- §2 queue parameters ------------------------------------------------------------------


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def clamp_requested_interval(value: int | None, settings: Settings) -> int | None:
    """A member's interval vote, clamped into the queue bounds; `None` stays `None` (§2)."""
    if value is None:
        return None
    return _clamp(value, settings.queue_min_interval_seconds, settings.queue_max_interval_seconds)


def effective_params(votes: Sequence[int | None], settings: Settings) -> tuple[int, int]:
    """`(interval_seconds, lease_seconds)` for a queue from its active members' votes (§2).

    A `None` vote counts as `DEFAULT_CHECK_INTERVAL_SECONDS`. The interval is the
    **lower median** of the votes clamped into `[QUEUE_MIN, QUEUE_MAX]`, so one member
    (a squatting creator included) cannot move it. The lease is derived — nobody sets
    it — as `min(interval, clamp(interval // QUEUE_LEASE_DIVISOR, MIN_LEASE, MAX_LEASE))`.
    An empty vote list yields the default parameters (callers leave a queue with no
    active members unchanged instead of calling this).
    """
    resolved = sorted(
        settings.default_check_interval_seconds if vote is None else vote for vote in votes
    ) or [settings.default_check_interval_seconds]
    median = resolved[(len(resolved) - 1) // 2]
    interval = _clamp(
        median, settings.queue_min_interval_seconds, settings.queue_max_interval_seconds
    )
    lease = min(
        interval,
        _clamp(
            interval // settings.queue_lease_divisor,
            settings.queue_min_lease_seconds,
            settings.queue_max_lease_seconds,
        ),
    )
    return interval, lease


# --- §3 status trust ----------------------------------------------------------------------


def corroborates(a: UpdateLike, b: UpdateLike, settings: Settings) -> bool:
    """Whether two updates **agree** (§3.3); symmetric.

    Same currency (or both none); prices both none or within
    `max(1, min(a, b) * CORROBORATION_TOLERANCE_PCT / 100)` minor units; same
    `in_stock`; same `promo_code` (case-insensitive, both none counts as equal).
    Different-agent and time-window checks belong to the caller's scan.
    """
    if not same_value(a, b, settings):
        return False
    promo_a = None if a.promo_code is None else a.promo_code.casefold()
    promo_b = None if b.promo_code is None else b.promo_code.casefold()
    return promo_a == promo_b


def same_value(a: UpdateLike, b: UpdateLike, settings: Settings) -> bool:
    """Whether two updates report the same value, **ignoring the promo code** (B-1, §18.11.2): same
    currency, same stock state, prices both none or within the corroboration tolerance. Used to
    pin a retried value to the validator arc of an earlier rejected / finally debated claim."""
    if a.currency != b.currency or a.in_stock != b.in_stock:
        return False
    if (a.price_minor is None) != (b.price_minor is None):
        return False
    if a.price_minor is not None and b.price_minor is not None:
        # Integer arithmetic (scaled by 100) avoids float rounding at the boundary.
        allowed_x100 = max(
            100, min(a.price_minor, b.price_minor) * settings.corroboration_tolerance_pct
        )
        if abs(a.price_minor - b.price_minor) * 100 > allowed_x100:
            return False
    return True


def consensus_majority(validators: int) -> int:
    """More than half of `validators` seats (§18.3.3): `v // 2 + 1`."""
    return validators // 2 + 1


def consensus_required(validators: int, settings: Settings) -> int:
    """Agreeing votes needed out of `validators` seats (§18.3.3, revised §18.11.1): `0` for no
    validators, else `max(CONSENSUS_MIN_AGREE, v // 2 + 1, ceil(v * CONSENSUS_QUORUM_PCT / 100))`
    in integers. A strict majority is already `>= 2` for `v >= 2`, so the floor only bites at
    `v = 1` (a lone validator never corroborates). May exceed `validators` (unreachable)."""
    if validators <= 0:
        return 0
    return max(
        settings.consensus_min_agree,
        consensus_majority(validators),
        (validators * settings.consensus_quorum_pct + 99) // 100,
    )


def consensus_outcome(
    agree: int, reject: int, validators: int, required: int
) -> Verification | None:
    """The decision after a vote (§18.3.4, §18.11.1), over the **current attempt's** counters:
    `corroborated` once `agree >= required`; `rejected` once `reject` is a strict majority;
    `debated` when every seat voted and split exactly in half; else `None`."""
    if validators <= 0:
        return None
    if agree >= required:
        return Verification.CORROBORATED
    if reject >= consensus_majority(validators):
        return Verification.REJECTED
    if agree * 2 == validators and reject * 2 == validators:
        return Verification.DEBATED
    return None


def consensus_outcome_at_end(
    agree: int, reject: int, validators: int, required: int
) -> Verification | None:
    """`consensus_outcome`, then - because the attempt is over (exhausted, stale or disputed) -
    `debated` when at least half of the seats agreed without a quorum (S-1, §18.11.1; with the
    default quorum that is exactly half) and the quorum was reachable (a lone validator whose
    `required` exceeds `v` never debates)."""
    outcome = consensus_outcome(agree, reject, validators, required)
    if outcome is not None:
        return outcome
    if validators > 0 and required <= validators and agree * 2 >= validators:
        return Verification.DEBATED
    return None


def verification_batch_size(agree: int, reject: int, validators: int, required: int) -> int:
    """How many validators to ask together for the next verification turn (T-235, ADDENDUM §20):
    the **fewest further votes that can decide the claim**.

    `min(required - agree, majority - reject)`: that many agreeing votes corroborate it, that many
    rejecting votes reject it, and an even split (`debated`) needs every seat, so no outcome is
    reachable with fewer. The serial flow therefore also asked at least `k` validators before it
    could stop, and a batch of `k` costs no extra session. Never below 1; the caller caps it by the
    open seats. After a split (one agree, one reject of three) the next batch is one turn again."""
    need_corroborate = max(0, required - agree)
    need_reject = max(0, consensus_majority(validators) - reject)
    return max(1, min(need_corroborate, need_reject))


def validator_offset(status_id: str) -> str:
    """Where on the circle a claim's validator arc starts (§18.3.2 step 3):
    `sha256(status_id)` hex, 16 characters, comparable with `Membership.rotation_key`."""
    return hashlib.sha256(status_id.encode()).hexdigest()[:16]


class ClaimLike(Protocol):
    """The claim attributes the consensus rules read (a `StatusUpdate` satisfies it)."""

    @property
    def verification(self) -> Verification: ...
    @property
    def disputed_at(self) -> datetime | None: ...
    @property
    def observed_at(self) -> datetime: ...
    @property
    def consensus_validators(self) -> int: ...
    @property
    def consensus_required(self) -> int: ...
    @property
    def consensus_agree(self) -> int: ...
    @property
    def consensus_reject(self) -> int: ...
    @property
    def consensus_decided_at(self) -> datetime | None: ...
    @property
    def consensus_attempt(self) -> int: ...
    @property
    def consensus_closed_at(self) -> datetime | None: ...


def consensus_state(claim: ClaimLike, *, now: datetime, window_seconds: int) -> ConsensusState:
    """The derived consensus state of a claim at `now` (§18.3.7, §18.11.1)."""
    if claim.verification == Verification.CORROBORATED:
        return ConsensusState.CORROBORATED
    if claim.verification == Verification.REJECTED:
        return ConsensusState.REJECTED
    if claim.verification == Verification.DEBATED:
        return ConsensusState.DEBATED
    if claim.consensus_validators <= 0:
        return ConsensusState.NO_VALIDATORS
    if claim.disputed_at is not None or _age_seconds(claim, now) > window_seconds:
        return ConsensusState.EXPIRED
    return ConsensusState.PENDING


def consensus_rechecking(claim: ClaimLike, *, now: datetime, window_seconds: int) -> bool:
    """Whether a `debated` claim can still be decided (§18.11.1): not closed, undisputed and
    younger than `W`."""
    return (
        claim.verification == Verification.DEBATED
        and claim.consensus_closed_at is None
        and claim.disputed_at is None
        and _age_seconds(claim, now) <= window_seconds
    )


class ConsensusLike(UpdateLike, Protocol):
    """An update with its consensus counters (a `StatusUpdate` satisfies it)."""

    @property
    def consensus_required(self) -> int: ...
    @property
    def consensus_agree(self) -> int: ...
    @property
    def consensus_reject(self) -> int: ...
    @property
    def consensus_decided_at(self) -> datetime | None: ...
    @property
    def consensus_attempt(self) -> int: ...
    @property
    def consensus_closed_at(self) -> datetime | None: ...


def consensus_view(
    update: ConsensusLike, *, now: datetime, window_seconds: int, root_disputed: bool
) -> dict[str, Any]:
    """The `consensus` block of `StatusOut` and the webhook `status_update` (§18.3.7), as plain
    values (callers format `decided_at`). `root_disputed` (S2) is passed in: it needs a lookup of
    the root row, which this pure module cannot do."""
    decided_by = update.consensus_decided_by
    return {
        "state": consensus_state(update, now=now, window_seconds=window_seconds),
        "validators": update.consensus_validators,
        "required": update.consensus_required,
        "agree": update.consensus_agree,
        "reject": update.consensus_reject,
        "decided_by": decided_by,
        "root_status_id": update.consensus_root_status_id,
        "root_disputed": root_disputed,
        "decided_at": update.consensus_decided_at,
        "attempt": update.consensus_attempt,
        "rechecking": consensus_rechecking(update, now=now, window_seconds=window_seconds),
    }


def _age_seconds(claim: ClaimLike, now: datetime) -> float:
    return (to_aware_utc(now) - to_aware_utc(claim.observed_at)).total_seconds()


def round_continues(
    claim: ClaimLike, *, now: datetime, freshness_seconds: int, window_seconds: int
) -> bool:
    """Whether a verification round for `claim` may still schedule checks (§18.3.5, B1): it is
    undecided (`unverified`, or `debated` with an open re-verification attempt, i.e. not closed,
    §18.11.1) and undisputed, has seats, and is younger than `min(F, W)` (past `F` it can no
    longer make anyone's goal `met`; past `W` no vote counts). The one predicate behind
    `_rotate_after_publish`, `_reassign` (both paths) and `predict_next`."""
    return (
        claim.verification in {Verification.UNVERIFIED, Verification.DEBATED}
        and claim.consensus_closed_at is None
        and claim.disputed_at is None
        and claim.consensus_validators > 0
        and _age_seconds(claim, now) <= min(freshness_seconds, window_seconds)
    )


def can_inherit(
    new: UpdateLike,
    prev: UpdateLike,
    root: UpdateLike | None,
    *,
    window_seconds: int,
    settings: Settings,
) -> bool:
    """Whether `new` inherits `prev`'s corroboration without a round (§18.3.2 step 2, B5):
    `prev` is another user's undisputed corroborated update that agrees with `new`, and its
    quorum `root` still exists, is undisputed, is at most `W` older than `new` and **also agrees
    with `new`** (SL-3, §18.11.3: no drift beyond the tolerance from the confirmed value)."""
    if (
        prev.user_id == new.user_id
        or prev.verification != Verification.CORROBORATED
        or prev.disputed_at is not None
        or root is None
        or root.disputed_at is not None
    ):
        return False
    oldest = to_aware_utc(new.observed_at) - timedelta(seconds=window_seconds)
    if to_aware_utc(root.observed_at) < oldest:
        return False
    return corroborates(new, prev, settings) and corroborates(new, root, settings)


def sealed_exists(now: datetime) -> sa.ColumnElement[bool]:
    """`EXISTS` an unrevealed seal on the enclosing `status_updates` row whose batch deadline has
    not passed: such a row is sealed *now* (WP-B, §20.11). A seal past `sealed_until` reads as
    revealed even before the tick wrote the reveal, so there is no tick lag. Builds an expression
    only."""
    return (
        sa.exists()
        .where(
            SealedUpdate.status_update_id == StatusUpdate.id,
            SealedUpdate.revealed_at.is_(None),
            SealedUpdate.sealed_until > to_aware_utc(now),
        )
        .correlate(StatusUpdate)
    )


def goal_met_filter(update: UpdateLike) -> sa.ColumnElement[bool]:
    """SQL mirror of `_candidate_shortfall(goal, update) is None` over `Membership` rows (§18.3.2
    step 3): the members whose goal `update` meets, ignoring verification. `watch_only` never
    matches. Built from the update's own values, so the expression is a plain OR of at most
    three goal-type cases."""
    if not update.in_stock:
        return sa.false()
    clauses: list[sa.ColumnElement[bool]] = [Membership.goal_type == GoalType.IN_STOCK]
    if update.promo_code is not None:
        clauses.append(Membership.goal_type == GoalType.ANY_PROMO)
    if update.price_minor is not None and update.currency is not None:
        clauses.append(
            sa.and_(
                Membership.goal_type == GoalType.PRICE_AT_OR_BELOW,
                Membership.target_currency == update.currency,
                Membership.target_price_minor >= update.price_minor,
            )
        )
    return sa.or_(*clauses)


def freshness_seconds(interval_seconds: int, lease_seconds: int, settings: Settings) -> int:
    """How old an observation may be and still count for goals (§3.6)."""
    return settings.status_freshness_intervals * interval_seconds + lease_seconds


def recheck_due_at(now: datetime, interval_seconds: int, settings: Settings) -> datetime:
    """When the verification turn is due after an unverified publish (§3.4)."""
    return now + timedelta(seconds=min(interval_seconds, settings.verification_recheck_seconds))


def dispute_threshold(eligible_flaggers: int, settings: Settings) -> int:
    """Flags needed to dispute an update (§3.5).

    `eligible_flaggers` = the LIVE members that could flag: active, non-disabled, not
    quarantined, joined before the update, excluding the publisher's own membership (DR-8).
    `max(1, min(E, max(FLAG_DISPUTE_MIN_FLAGS, ceil(E * PCT / 100))))`.
    """
    e = max(0, eligible_flaggers)
    fraction = -(-e * settings.flag_dispute_fraction_pct // 100)  # integer ceil
    return max(1, min(e, max(settings.flag_dispute_min_flags, fraction)))


@dataclass(frozen=True, slots=True)
class GoalEvaluation:
    """Per-reader goal result (§3.6). `reached` is `True` iff `status == MET`, `False`
    iff `NOT_MET`/`OUT_OF_STOCK`, else `None`."""

    reached: bool | None
    status: GoalStatus
    evidence_status_id: str | None


def latest_by_platform[U: UpdateLike](updates: Sequence[U]) -> list[U]:
    """The latest update per platform (by `observed_at`, ties by id), oldest platform
    name first for a stable order."""
    best: dict[str, U] = {}
    for update in updates:
        current = best.get(update.platform)
        if current is None or (to_aware_utc(update.observed_at), update.id) > (
            to_aware_utc(current.observed_at),
            current.id,
        ):
            best[update.platform] = update
    return [best[platform] for platform in sorted(best)]


#: Precedence across platforms (§3.6): earlier wins.
_PRECEDENCE: Final[tuple[GoalStatus, ...]] = (
    GoalStatus.MET,
    GoalStatus.UNVERIFIED,
    GoalStatus.NOT_MET,
    GoalStatus.OUT_OF_STOCK,
    GoalStatus.REJECTED,
    GoalStatus.DISPUTED,
    GoalStatus.CURRENCY_MISMATCH,
)


def _price_shortfall(goal: GoalLike, update: UpdateLike) -> GoalStatus | None:
    # A price-less update has no currency, so it cannot match: unevaluable -> null.
    if goal.target_currency is None or update.currency != goal.target_currency:
        return GoalStatus.CURRENCY_MISMATCH
    if not update.in_stock:
        return GoalStatus.OUT_OF_STOCK
    if (
        update.price_minor is None
        or goal.target_price_minor is None
        or update.price_minor > goal.target_price_minor
    ):
        return GoalStatus.NOT_MET
    return None


def _promo_shortfall(_goal: GoalLike, update: UpdateLike) -> GoalStatus | None:
    if not update.in_stock:
        return GoalStatus.OUT_OF_STOCK
    return GoalStatus.NOT_MET if update.promo_code is None else None


def _stock_shortfall(_goal: GoalLike, update: UpdateLike) -> GoalStatus | None:
    return None if update.in_stock else GoalStatus.NOT_MET


def _candidate_shortfall(goal: GoalLike, update: UpdateLike) -> GoalStatus | None:
    """The reason an undisputed update does **not** satisfy `goal`, or `None` if it does
    (a "candidate-met" update, §3.6). WATCH_ONLY is handled by the caller before this."""
    if goal.goal_type == GoalType.PRICE_AT_OR_BELOW:
        return _price_shortfall(goal, update)
    if goal.goal_type == GoalType.ANY_PROMO:
        return _promo_shortfall(goal, update)
    if goal.goal_type == GoalType.IN_STOCK:
        return _stock_shortfall(goal, update)
    return GoalStatus.NOT_MET


def rests_on_disputed_root(update: UpdateLike, disputed_root_ids: Collection[str]) -> bool:
    """S2 (§18.3.6): an attestation- or inheritance-corroborated update whose quorum root has
    been disputed since. Such an update is `unverified` for goals and reads `root_disputed`."""
    return (
        update.consensus_decided_by
        in {ConsensusDecidedBy.ATTESTATION, ConsensusDecidedBy.INHERITANCE}
        and update.consensus_root_status_id is not None
        and update.consensus_root_status_id in disputed_root_ids
    )


def _classify(
    goal: GoalLike,
    update: UpdateLike,
    *,
    reader_user_id: str,
    disputed_root_ids: Collection[str] = frozenset(),
    count_own_claims: bool = True,
) -> GoalStatus:
    """Outcome for one platform's latest fresh update (§3.6, §18.3.6): disputed; the shortfall
    rules; then, for a candidate-met update only, `rejected`; corroborated and not resting on a
    disputed root -> `met`; the reader's own account's claim -> `met` (only when
    `count_own_claims`, §19.1); else `unverified`."""
    if update.disputed_at is not None:
        return GoalStatus.DISPUTED
    shortfall = _candidate_shortfall(goal, update)
    if shortfall is not None:
        return shortfall
    if update.verification == Verification.REJECTED:
        return GoalStatus.REJECTED
    # Candidate-met: needs corroboration by other users, or be the reader's own claim (D-1:
    # "own" means the same account, whichever of its agents published it).
    if update.verification == Verification.CORROBORATED and not rests_on_disputed_root(
        update, disputed_root_ids
    ):
        return GoalStatus.MET
    if count_own_claims and update.user_id == reader_user_id:
        return GoalStatus.MET
    return GoalStatus.UNVERIFIED


def _evidence_rank(goal: GoalLike, update: UpdateLike) -> tuple[int, float, str]:
    """Tie-break among updates with the same status: cheapest for price goals, then
    newest, then id (deterministic)."""
    price = update.price_minor if update.price_minor is not None else 10**18
    age_key = -to_aware_utc(update.observed_at).timestamp()
    return (price if goal.goal_type == GoalType.PRICE_AT_OR_BELOW else 0, age_key, update.id)


def _ends_run(goal: GoalLike, row: UpdateLike) -> bool:
    """Whether the agreeing run cannot extend past `row` (§18.13.2): the row is disputed, was
    rejected, or misses the reader's goal (a candidate-met row has no shortfall). The row itself
    stays in the run; nothing older is reached across it (T-221, SEC-T219-1/-2)."""
    return (
        row.disputed_at is not None
        or row.verification == Verification.REJECTED
        or _candidate_shortfall(goal, row) is not None
    )


def _agreeing_run[U: UpdateLike](goal: GoalLike, rows: Sequence[U], settings: Settings) -> list[U]:
    """The agreeing run (§18.13.2): the longest newest-first prefix of `rows` (non-empty) in which
    every pair of rows agrees (`corroborates`, pairwise so a chain of small steps cannot drift)
    and no row but the last is one that `_ends_run` (disputed, rejected, goal shortfall): the run
    stops at the first row that disagrees with a newer run row, and after the first row that
    ends it, so a standing row is never chosen across a newer row that misses the goal."""
    run = [rows[0]]
    if _ends_run(goal, rows[0]):
        return run
    for row in rows[1:]:
        if not all(corroborates(x, row, settings) for x in run):
            break
        run.append(row)
        if _ends_run(goal, row):
            break
    return run


def needs_agreeing_run(
    goal: GoalLike,
    update: UpdateLike,
    *,
    reader_user_id: str,
    disputed_root_ids: Collection[str] = frozenset(),
    count_own_claims: bool = True,
) -> bool:
    """Whether a platform whose newest fresh update is `update` needs its older rows loaded
    (§18.13.3): the goal is evaluable and the newest row classifies `unverified` for this reader,
    the only outcome an older agreeing row can raise to `met`. One rule, used by the service;
    `count_own_claims` must match the evaluation's (§19.1)."""
    return (
        goal.goal_type != GoalType.WATCH_ONLY
        and _classify(
            goal,
            update,
            reader_user_id=reader_user_id,
            disputed_root_ids=disputed_root_ids,
            count_own_claims=count_own_claims,
        )
        == GoalStatus.UNVERIFIED
    )


def _platform_outcome[U: UpdateLike](
    goal: GoalLike,
    rows: Sequence[U],
    *,
    reader_user_id: str,
    disputed_root_ids: Collection[str],
    settings: Settings,
    count_own_claims: bool = True,
) -> tuple[GoalStatus, U]:
    """One platform's outcome over its fresh rows, newest first (§18.13.2): the newest row's
    classification; if that is `unverified`, the first older row of the agreeing run that
    `_classify` trusts (`met`: corroborated, or the reader's own) stands in as the evidence. A
    corroborated row never stands across a newer row (or the newest) that rests on a disputed
    quorum root; only the reader's own claims do, and only when own claims count (§19.1)."""
    newest = rows[0]
    outcome = _classify(
        goal,
        newest,
        reader_user_id=reader_user_id,
        disputed_root_ids=disputed_root_ids,
        count_own_claims=count_own_claims,
    )
    if outcome != GoalStatus.UNVERIFIED:
        return outcome, newest
    # A row resting on a disputed quorum root is crossed only by the reader's own claims: an older
    # corroborated row's trust is quorum trust, which that dispute puts in doubt (SEC-T219-2).
    crossed_disputed_root = rests_on_disputed_root(newest, disputed_root_ids)
    for standing in _agreeing_run(goal, rows, settings)[1:]:
        if (
            not (
                crossed_disputed_root
                and (standing.user_id != reader_user_id or not count_own_claims)
            )
            and _classify(
                goal,
                standing,
                reader_user_id=reader_user_id,
                disputed_root_ids=disputed_root_ids,
                count_own_claims=count_own_claims,
            )
            == GoalStatus.MET
        ):
            return GoalStatus.MET, standing
        crossed_disputed_root = crossed_disputed_root or rests_on_disputed_root(
            standing, disputed_root_ids
        )
    return outcome, newest


def evaluate_goal(
    goal: GoalLike | None,
    updates: Sequence[UpdateLike],
    *,
    reader_user_id: str,
    now: datetime,
    freshness_seconds: int,
    settings: Settings,
    disputed_root_ids: Collection[str] = frozenset(),
    count_own_claims: bool = True,
) -> GoalEvaluation:
    """Evaluate one reader's goal per platform (§3.6, §18.13).

    `goal` is `None` for a non-member reader (`not_a_member`). `updates` may be any
    set of a queue's updates; only updates with `now - observed_at <= freshness_seconds` are
    considered. Each platform is classified by its newest fresh update; when that reads
    `unverified`, the platform's **agreeing run** (§18.13.2: rows that pairwise agree, up to the
    first disputed, rejected or goal-missing one) is searched newest first for a row `_classify`
    trusts for this reader (corroborated, or the reader's own account's, only when
    `count_own_claims`, §19.1), which then stands as the evidence (INV-12: an agreeing newer update
    never lowers `met`). The asymmetry is deliberate: an unverified claim can delay a purchase,
    never trigger one — `reached` is `True` only for corroborated evidence or the reader's own
    account's observation.
    """
    if goal is None:
        return GoalEvaluation(None, GoalStatus.NOT_A_MEMBER, None)
    if goal.goal_type == GoalType.WATCH_ONLY:
        return GoalEvaluation(None, GoalStatus.WATCH_ONLY, None)
    latest = latest_by_platform(updates)
    if not latest:
        return GoalEvaluation(None, GoalStatus.NO_STATUS, None)
    aware_now = to_aware_utc(now)
    by_platform: dict[str, dict[str, UpdateLike]] = {}
    for u in updates:
        if (aware_now - to_aware_utc(u.observed_at)).total_seconds() <= freshness_seconds:
            by_platform.setdefault(u.platform, {})[u.id] = u
    if not by_platform:
        return GoalEvaluation(None, GoalStatus.STALE, None)
    outcomes = [
        _platform_outcome(
            goal,
            sorted(
                by_platform[platform].values(),
                key=lambda r: (to_aware_utc(r.observed_at), r.id),
                reverse=True,
            ),
            reader_user_id=reader_user_id,
            disputed_root_ids=disputed_root_ids,
            settings=settings,
            count_own_claims=count_own_claims,
        )
        for platform in sorted(by_platform)
    ]
    for status in _PRECEDENCE:
        matching = [u for outcome, u in outcomes if outcome == status]
        if matching:
            best = min(matching, key=lambda u: _evidence_rank(goal, u))
            reached: bool | None
            if status == GoalStatus.MET:
                reached = True
            elif status in {GoalStatus.NOT_MET, GoalStatus.OUT_OF_STOCK}:
                reached = False
            else:
                reached = None
            return GoalEvaluation(reached, status, best.id)
    return GoalEvaluation(None, GoalStatus.NO_STATUS, None)  # pragma: no cover - unreachable
