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
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, NamedTuple, Protocol

import sqlalchemy as sa

from agentboard.config import Settings
from agentboard.db import to_aware_utc
from agentboard.models.agent import Agent
from agentboard.models.enums import GoalStatus, GoalType, Verification
from agentboard.models.membership import Membership

__all__ = [
    "GoalEvaluation",
    "GoalLike",
    "MemberState",
    "PollInput",
    "UpdateLike",
    "clamp_requested_interval",
    "corroborates",
    "dispute_threshold",
    "effective_params",
    "eligible_filter",
    "evaluate_goal",
    "freshness_seconds",
    "is_eligible",
    "is_reliable",
    "latest_by_platform",
    "miss_updates",
    "poll_after_seconds",
    "publish_success_updates",
    "quarantine_seconds",
    "recheck_due_at",
    "rejoin_allowed_at",
    "reliable_filter",
    "rotation_key",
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


# --- §1 rotation ------------------------------------------------------------------------


def rotation_key(queue_id: str, membership_id: str) -> str:
    """The member's immutable position in the queue's circular order (§1.1).

    `sha256(f"{queue_id}:{membership_id}")[:16]`. The membership id is server-generated
    and fixed per `(queue, agent)` forever, so an agent cannot choose its position.
    """
    return hashlib.sha256(f"{queue_id}:{membership_id}".encode()).hexdigest()[:16]


def is_eligible(m: MemberState, *, agent_disabled: bool, now: datetime) -> bool:
    """Eligible at `now`: active, agent not disabled, not currently quarantined (§1.2)."""
    if not m.active or agent_disabled:
        return False
    until = m.quarantined_until
    return until is None or to_aware_utc(until) <= now


def is_reliable(m: MemberState, *, agent_disabled: bool, now: datetime) -> bool:
    """Reliable: eligible, has published at least once, and no outstanding misses (§1.2)."""
    return (
        is_eligible(m, agent_disabled=agent_disabled, now=now)
        and m.publish_count > 0
        and m.consecutive_misses == 0
    )


def eligible_filter(now: datetime) -> sa.ColumnElement[bool]:
    """SQL mirror of `is_eligible`. The query must join `agents` (`Agent.disabled`)."""
    return sa.and_(
        Membership.active.is_(True),
        Agent.disabled.is_(False),
        sa.or_(Membership.quarantined_until.is_(None), Membership.quarantined_until <= now),
    )


def reliable_filter(now: datetime) -> sa.ColumnElement[bool]:
    """SQL mirror of `is_reliable`. The query must join `agents`."""
    return sa.and_(
        eligible_filter(now),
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
    promo_a = None if a.promo_code is None else a.promo_code.casefold()
    promo_b = None if b.promo_code is None else b.promo_code.casefold()
    return promo_a == promo_b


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


def _classify(goal: GoalLike, update: UpdateLike, *, reader_user_id: str) -> GoalStatus:
    """Outcome for one platform's latest fresh update (§3.6)."""
    if update.disputed_at is not None:
        return GoalStatus.DISPUTED
    shortfall = _candidate_shortfall(goal, update)
    if shortfall is not None:
        return shortfall
    # Candidate-met: needs corroboration by another user, or be the reader's own claim (D-1:
    # "own" means the same account, whichever of its agents published it).
    if update.verification == Verification.CORROBORATED or update.user_id == reader_user_id:
        return GoalStatus.MET
    return GoalStatus.UNVERIFIED


def _evidence_rank(goal: GoalLike, update: UpdateLike) -> tuple[int, float, str]:
    """Tie-break among updates with the same status: cheapest for price goals, then
    newest, then id (deterministic)."""
    price = update.price_minor if update.price_minor is not None else 10**18
    age_key = -to_aware_utc(update.observed_at).timestamp()
    return (price if goal.goal_type == GoalType.PRICE_AT_OR_BELOW else 0, age_key, update.id)


def evaluate_goal(
    goal: GoalLike | None,
    updates: Sequence[UpdateLike],
    *,
    reader_user_id: str,
    now: datetime,
    freshness_seconds: int,
) -> GoalEvaluation:
    """Evaluate one reader's goal over the latest update of each platform (§3.6).

    `goal` is `None` for a non-member reader (`not_a_member`). `updates` may be any
    set of a queue's updates; the latest per platform is taken here and only updates
    with `now - observed_at <= freshness_seconds` are considered. The asymmetry is
    deliberate: an unverified claim can delay a purchase, never trigger one —
    `reached` is `True` only for corroborated evidence or the reader's own account's observation.
    """
    if goal is None:
        return GoalEvaluation(None, GoalStatus.NOT_A_MEMBER, None)
    if goal.goal_type == GoalType.WATCH_ONLY:
        return GoalEvaluation(None, GoalStatus.WATCH_ONLY, None)
    latest = latest_by_platform(updates)
    if not latest:
        return GoalEvaluation(None, GoalStatus.NO_STATUS, None)
    aware_now = to_aware_utc(now)
    fresh = [
        u
        for u in latest
        if (aware_now - to_aware_utc(u.observed_at)).total_seconds() <= freshness_seconds
    ]
    if not fresh:
        return GoalEvaluation(None, GoalStatus.STALE, None)
    outcomes = [(_classify(goal, u, reader_user_id=reader_user_id), u) for u in fresh]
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
