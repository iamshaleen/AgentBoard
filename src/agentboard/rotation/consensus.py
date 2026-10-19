"""Validator seating and re-verification, shared by `services.status_service` (publish) and
`rotation.state_machine` (assignment) - DESIGN_ADDENDUM §18.3.2 step 3 and §18.11.1.

Pure database logic, no commits: everything runs inside the caller's SAVEPOINT. This module sits
below both callers (it imports neither), which is why the snapshot lives here and not in
`status_service`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings
from agentboard.db import to_aware_utc
from agentboard.models import (
    Agent,
    Membership,
    RevealReason,
    SealedUpdate,
    StatusUpdate,
    StatusValidator,
    Verification,
)

logger = logging.getLogger("agentboard.rotation.consensus")

__all__ = [
    "LogRecord",
    "Reverification",
    "has_open_validator",
    "is_open",
    "batch_reveal_reason",
    "mark_debated",
    "register_reveal_waker",
    "offer_slot",
    "reveal_batch",
    "reveal_for_decision",
    "reveal_round",
    "reverify_or_close",
    "round_over_reason",
    "take_deferred",
    "seat_validators",
    "select_validators",
    "wants_reverification",
]


@dataclass(frozen=True, slots=True)
class LogRecord:
    """A log line to emit after the surrounding SAVEPOINT committed."""

    event: str
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Reverification:
    """What `reverify_or_close` did: `started` (a new attempt was seated), or `reason` why the
    debated claim was closed instead (`None` with `started=False`: another writer got there)."""

    started: bool
    reason: str | None
    logs: tuple[LogRecord, ...]


def _rowcount(result: Any) -> int:
    return int(cast(CursorResult[Any], result).rowcount)


def is_open(claim: StatusUpdate) -> bool:
    """A claim that can still take votes: `unverified`/`debated` and not closed (§18.11.1)."""
    return (
        claim.verification in {Verification.UNVERIFIED, Verification.DEBATED}
        and claim.consensus_closed_at is None
    )


def wants_reverification(claim: StatusUpdate) -> bool:
    """Whether the current attempt of `claim` ended in an even split (§18.11.1): open, undecided
    and `consensus_outcome_at_end` says `debated`. Call it only when the attempt is over
    (exhausted, stale or disputed)."""
    return (
        is_open(claim)
        and policy.consensus_outcome_at_end(
            claim.consensus_agree,
            claim.consensus_reject,
            claim.consensus_validators,
            claim.consensus_required,
        )
        == Verification.DEBATED
    )


async def select_validators(
    session: AsyncSession,
    claim: StatusUpdate,
    *,
    offset: str,
    now: datetime,
    settings: Settings,
) -> list[tuple[str, str]]:
    """`(membership_id, user_id)` of the claim's next validators (§18.3.2 step 3): members of the
    queue that are eligible now (verified while the gate is on, SL-8), belong to a user other than
    the proposer and whose goal `claim` meets; the first `K` in circular `(rotation_key, id)` order
    from `offset` (the indexed pattern of `_next_after`, at most two queries)."""
    cap = settings.consensus_max_validators
    base = (
        sa.select(Membership.id, Membership.user_id)
        .join(Agent, Agent.id == Membership.agent_id)
        .where(
            Membership.queue_id == claim.queue_id,
            Membership.user_id != claim.user_id,
            policy.eligible_filter(now, verified_only=settings.email_verification_required),
            policy.goal_met_filter(claim),
        )
        .order_by(Membership.rotation_key, Membership.id)
    )
    chosen = [
        (row[0], row[1])
        for row in (
            await session.execute(base.where(Membership.rotation_key >= offset).limit(cap))
        ).all()
    ]
    if len(chosen) < cap:
        chosen += [
            (row[0], row[1])
            for row in (
                await session.execute(
                    base.where(Membership.rotation_key < offset).limit(cap - len(chosen))
                )
            ).all()
        ]
    return chosen


def seat_validators(
    session: AsyncSession,
    claim_id: str,
    chosen: list[tuple[str, str]],
    *,
    attempt: int,
    now: datetime,
) -> None:
    """Add one `status_validators` row per chosen member (`position` 0..v-1) for `attempt`."""
    for position, (membership_id, user_id) in enumerate(chosen):
        session.add(
            StatusValidator(
                status_update_id=claim_id,
                attempt=attempt,
                membership_id=membership_id,
                user_id=user_id,
                position=position,
                created_at=now,
            )
        )


def _skip_reason(
    claim: StatusUpdate, *, now: datetime, freshness_seconds: int, busy: bool, settings: Settings
) -> str | None:
    if claim.consensus_attempt > settings.consensus_max_reverifications:
        return "no_attempts_left"
    if claim.disputed_at is not None:
        return "disputed"
    age = (now - to_aware_utc(claim.observed_at)).total_seconds()
    if age > min(freshness_seconds, settings.corroboration_window_seconds):
        return "stale"
    if busy:
        return "busy"
    return None


async def reverify_or_close(
    session: AsyncSession,
    claim: StatusUpdate,
    *,
    now: datetime,
    settings: Settings,
    freshness_seconds: int,
    busy: bool,
) -> Reverification:
    """A debated claim (§18.11.1): start its re-verification attempt, or close it as final.

    Start = a fresh snapshot (same candidate rule as the first one, arc offset
    `validator_offset(f"{id}#{attempt}")`, earlier voters not excluded); the old attempt's un-voted
    rows get `skipped_at`, the new rows get `attempt + 1`, and the counters restart at
    `0/0/required(v)`. Otherwise (`no_attempts_left`, `disputed`, `stale`, `busy` - the caller
    says the queue's pointer is taken by a fresher claim - or `no_validators`) the claim is closed:
    `verification = debated`, `consensus_closed_at = now`. Every write is guarded by the attempt
    and `closed IS NULL`, so the first writer wins. The caller sets the queue's round pointer."""
    claim_id = claim.id
    attempt = claim.consensus_attempt
    queue_id = claim.queue_id
    counters = {
        "agree": claim.consensus_agree,
        "reject": claim.consensus_reject,
        "validators": claim.consensus_validators,
        "required": claim.consensus_required,
    }
    decided = LogRecord(
        "status.consensus_decided",
        {
            "queue_id": queue_id,
            "status_update_id": claim_id,
            "outcome": Verification.DEBATED.value,
            "decided_by": None,
            **counters,
        },
    )
    reason = _skip_reason(
        claim, now=now, freshness_seconds=freshness_seconds, busy=busy, settings=settings
    )
    chosen: list[tuple[str, str]] = []
    if reason is None:
        chosen = await select_validators(
            session,
            claim,
            offset=policy.validator_offset(f"{claim_id}#{attempt + 1}"),
            now=now,
            settings=settings,
        )
        if not chosen:
            reason = "no_validators"
    guard = (
        StatusUpdate.id == claim_id,
        StatusUpdate.verification.in_([Verification.UNVERIFIED, Verification.DEBATED]),
        StatusUpdate.consensus_closed_at.is_(None),
        StatusUpdate.consensus_attempt == attempt,
    )
    if reason is not None:
        won = _rowcount(
            await session.execute(
                sa.update(StatusUpdate)
                .where(*guard)
                .values(
                    verification=Verification.DEBATED,
                    consensus_debated_at=now,
                    consensus_closed_at=now,
                )
                .execution_options(synchronize_session=False)
            )
        )
        if won != 1:
            return Reverification(False, None, ())
        # a closed round has nothing left to protect: its sealed answers are shown (T-235, WP-B)
        await reveal_round(
            session,
            claim_id,
            reason=RevealReason.DISPUTED if reason == "disputed" else RevealReason.CLOSED,
            now=now,
        )
        return Reverification(
            False,
            reason,
            (
                decided,
                LogRecord(
                    "status.consensus_reverify_skipped",
                    {
                        "queue_id": queue_id,
                        "status_update_id": claim_id,
                        "attempt": attempt,
                        "reason": reason,
                    },
                ),
            ),
        )
    required = policy.consensus_required(len(chosen), settings)
    won = _rowcount(
        await session.execute(
            sa.update(StatusUpdate)
            .where(*guard, StatusUpdate.disputed_at.is_(None))
            .values(
                verification=Verification.DEBATED,
                consensus_debated_at=now,
                consensus_attempt=attempt + 1,
                consensus_validators=len(chosen),
                consensus_required=required,
                consensus_agree=0,
                consensus_reject=0,
            )
            .execution_options(synchronize_session=False)
        )
    )
    if won != 1:
        return Reverification(False, None, ())
    await session.execute(
        sa.update(StatusValidator)
        .where(
            StatusValidator.status_update_id == claim_id,
            StatusValidator.attempt == attempt,
            StatusValidator.vote.is_(None),
            StatusValidator.skipped_at.is_(None),
        )
        .values(skipped_at=now)
        .execution_options(synchronize_session=False)
    )
    seat_validators(session, claim_id, chosen, attempt=attempt + 1, now=now)
    await session.flush()
    return Reverification(
        True,
        None,
        (
            decided,
            LogRecord(
                "status.consensus_reverify",
                {
                    "queue_id": queue_id,
                    "status_update_id": claim_id,
                    "attempt": attempt + 1,
                    "validators": len(chosen),
                    "required": required,
                },
            ),
        ),
    )


async def has_open_validator(
    session: AsyncSession, claim: StatusUpdate, *, now: datetime, settings: Settings
) -> bool:
    """Whether an eligible validator of the claim's current attempt has neither voted nor been
    skipped."""
    stmt = (
        sa.select(sa.literal(1))
        .select_from(StatusValidator)
        .join(Membership, Membership.id == StatusValidator.membership_id)
        .join(Agent, Agent.id == Membership.agent_id)
        .where(
            StatusValidator.status_update_id == claim.id,
            StatusValidator.attempt == claim.consensus_attempt,
            StatusValidator.vote.is_(None),
            StatusValidator.skipped_at.is_(None),
            policy.eligible_filter(now, verified_only=settings.email_verification_required),
        )
        .limit(1)
    )
    return (await session.execute(stmt)).first() is not None


async def mark_debated(session: AsyncSession, claim: StatusUpdate, *, now: datetime) -> None:
    """A debated claim that has to wait for the round pointer (§18.11.12 item 3) reads `debated`
    already; its attempt is unchanged. Guarded like every consensus write."""
    await session.execute(
        sa.update(StatusUpdate)
        .where(
            StatusUpdate.id == claim.id,
            StatusUpdate.verification.in_([Verification.UNVERIFIED, Verification.DEBATED]),
            StatusUpdate.consensus_closed_at.is_(None),
            StatusUpdate.consensus_attempt == claim.consensus_attempt,
        )
        .values(verification=Verification.DEBATED, consensus_debated_at=now)
        .execution_options(synchronize_session=False)
    )


async def _reload(session: AsyncSession, claim_id: str) -> StatusUpdate | None:
    return (
        await session.execute(
            sa.select(StatusUpdate)
            .where(StatusUpdate.id == claim_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def offer_slot(
    session: AsyncSession,
    current: str | None,
    candidate: StatusUpdate,
    *,
    settings: Settings,
    now: datetime,
    freshness_seconds: int,
) -> tuple[str | None, list[LogRecord]]:
    """Put `candidate` into the one-slot deferred queue (§18.11.12 item 3). Returns the new slot
    value and log records. A debated claim displaces a non-debated one (which then relies on
    passive votes); between two debated claims the newer stays and the other closes `busy`; a
    non-debated candidate never displaces a debated occupant (it is dropped), but replaces a
    non-debated one."""
    logs: list[LogRecord] = []
    occupant = await _reload(session, current) if current is not None else None
    if occupant is None or occupant.id == candidate.id:
        return candidate.id, logs
    candidate_debated = candidate.verification == Verification.DEBATED or wants_reverification(
        candidate
    )
    occupant_debated = occupant.verification == Verification.DEBATED
    if candidate_debated and occupant_debated:
        newer, older = (
            (candidate, occupant)
            if (to_aware_utc(candidate.observed_at), candidate.id)
            > (to_aware_utc(occupant.observed_at), occupant.id)
            else (occupant, candidate)
        )
        closed = await reverify_or_close(
            session,
            older,
            now=now,
            settings=settings,
            freshness_seconds=freshness_seconds,
            busy=True,
        )
        logs.extend(closed.logs)
        return newer.id, logs
    if candidate_debated or not occupant_debated:
        logs.append(_dropped(occupant.id, "displaced"))
        return candidate.id, logs
    logs.append(_dropped(candidate.id, "occupied"))
    return occupant.id, logs


def _dropped(claim_id: str, reason: str) -> LogRecord:
    return LogRecord(
        "rotation.deferred_round_dropped", {"status_update_id": claim_id, "reason": reason}
    )


async def take_deferred(  # noqa: PLR0911  # one drop reason per exit
    session: AsyncSession,
    claim_id: str,
    *,
    now: datetime,
    settings: Settings,
    freshness_seconds: int,
) -> tuple[str | None, list[LogRecord]]:
    """The round pointer just cleared: start the deferred claim's round if it still can (§18.11.12
    item 3). Returns the claim id that now holds the pointer (a debated claim starts its
    re-verification attempt here), or `None` with a `rotation.deferred_round_dropped` record."""
    claim = await _reload(session, claim_id)
    if claim is None:
        return None, [_dropped(claim_id, "pruned")]
    if not is_open(claim):
        return None, [_dropped(claim_id, "decided")]
    if claim.disputed_at is not None:
        return None, [_dropped(claim_id, "disputed")]
    if not policy.round_continues(
        claim,
        now=now,
        freshness_seconds=freshness_seconds,
        window_seconds=settings.corroboration_window_seconds,
    ):
        return None, [_dropped(claim_id, "stale")]
    if await has_open_validator(session, claim, now=now, settings=settings):
        return claim.id, []
    if claim.verification == Verification.DEBATED and wants_reverification(claim):
        outcome = await reverify_or_close(
            session,
            claim,
            now=now,
            settings=settings,
            freshness_seconds=freshness_seconds,
            busy=False,
        )
        return (claim.id if outcome.started else None), list(outcome.logs)
    return None, [_dropped(claim_id, "exhausted")]


# --- sealed batch answers (T-235 WP-B, DESIGN_ADDENDUM §20.11) ------------------------------------
#
# A row published under a parallel verification lease is sealed (`sealed_updates`) from every
# account but its publisher's until its batch is revealed. Reveals only ever set `revealed_at` and
# `reveal_reason` on rows that are still sealed (a conditional UPDATE), so a reveal is idempotent
# and sticky; they run
# inside the caller's SAVEPOINT, with the queue row already locked (INV-13), and are logged
# `status.revealed` when they revealed something.


#: Callables run, synchronously, once after the commit of a transaction that revealed sealed rows
#: (the webhook delivery worker registers its `wake`; `rotation` must not import `webhooks`).
_REVEAL_WAKERS: list[Callable[[], None]] = []
_WAKE_KEY = "reveal_wake_pending"


def register_reveal_waker(waker: Callable[[], None]) -> None:
    """Call `waker` after every commit that revealed sealed rows (idempotent)."""
    if waker not in _REVEAL_WAKERS:
        _REVEAL_WAKERS.append(waker)


def _wake_after_commit(session: AsyncSession) -> None:
    """Arrange for the registered wakers to run **after** the current transaction commits, so a
    woken worker polls only once the reveal is visible; a rolled-back transaction never wakes
    (N-1). The listeners are attached once per session; a flag in `session.info` says whether a
    reveal is pending."""
    sync = session.sync_session
    if _WAKE_KEY not in sync.info:
        sync.info[_WAKE_KEY] = False

        def after_commit(committed: Any) -> None:
            if committed.in_nested_transaction():  # a SAVEPOINT release is not a durable commit
                return
            if committed.info.pop(_WAKE_KEY, False):
                committed.info[_WAKE_KEY] = False
                for waker in list(_REVEAL_WAKERS):
                    waker()

        def after_soft_rollback(rolled: Any, previous: Any) -> None:
            if previous.parent is None:  # the outermost transaction rolled back: nothing revealed
                rolled.info[_WAKE_KEY] = False

        sa.event.listen(sync, "after_commit", after_commit)
        sa.event.listen(sync, "after_soft_rollback", after_soft_rollback)
    sync.info[_WAKE_KEY] = True


def _log_revealed(
    queue_id: str, round_status_id: str | None, count: int, reason: RevealReason
) -> None:
    if count:
        logger.info(
            "status.revealed",
            extra={
                "queue_id": queue_id,
                "round_status_id": round_status_id,
                "count": count,
                "reason": reason.value,
            },
        )


async def reveal_batch(
    session: AsyncSession,
    queue_id: str,
    batch_started_at: datetime,
    *,
    reason: RevealReason,
    now: datetime,
    round_status_id: str | None = None,
) -> int:
    """Reveal every still-sealed row of the batch that started at `batch_started_at`; returns how
    many. All rows of a batch are revealed in one statement, hence in one commit."""
    result = await session.execute(
        sa.update(SealedUpdate)
        .where(
            SealedUpdate.queue_id == queue_id,
            SealedUpdate.batch_started_at == to_aware_utc(batch_started_at),
            SealedUpdate.revealed_at.is_(None),
        )
        .values(revealed_at=now, reveal_reason=reason)
        .execution_options(synchronize_session=False)
    )
    count = _rowcount(result)
    _log_revealed(queue_id, round_status_id, count, reason)
    if count:
        _wake_after_commit(session)
    return count


async def reveal_round(
    session: AsyncSession, claim_id: str, *, reason: RevealReason, now: datetime
) -> int:
    """Reveal every still-sealed row of the round of `claim_id` (any of its batches): the round was
    decided, closed or disputed, so a sealed answer has nothing left to protect."""
    queue_id = (
        await session.execute(sa.select(StatusUpdate.queue_id).where(StatusUpdate.id == claim_id))
    ).scalar_one_or_none()
    result = await session.execute(
        sa.update(SealedUpdate)
        .where(SealedUpdate.round_status_id == claim_id, SealedUpdate.revealed_at.is_(None))
        .values(revealed_at=now, reveal_reason=reason)
        .execution_options(synchronize_session=False)
    )
    count = _rowcount(result)
    if queue_id is not None:
        _log_revealed(queue_id, claim_id, count, reason)
    if count:
        _wake_after_commit(session)
    return count


async def reveal_for_decision(
    session: AsyncSession, claim_id: str, update_ids: list[str], *, now: datetime
) -> int:
    """A claim was decided (RR-3 a): reveal its own round, and the whole batch of every row in
    `update_ids` (the attestation that decided it and the rows it corroborated) that is still
    sealed, so no sealed row is ever the evidence of a goal-met exit that follows in the same
    SAVEPOINT. Returns the number of rows revealed."""
    total = await reveal_round(session, claim_id, reason=RevealReason.DECIDED, now=now)
    if update_ids:
        batches = (
            await session.execute(
                sa.select(
                    SealedUpdate.queue_id,
                    SealedUpdate.batch_started_at,
                    SealedUpdate.round_status_id,
                )
                .where(
                    SealedUpdate.status_update_id.in_(update_ids),
                    SealedUpdate.revealed_at.is_(None),
                )
                .distinct()
            )
        ).all()
        for queue_id, started, round_id in batches:
            total += await reveal_batch(
                session,
                queue_id,
                started,
                reason=RevealReason.DECIDED,
                now=now,
                round_status_id=round_id,
            )
    return total


async def batch_reveal_reason(
    session: AsyncSession, queue_id: str, batch_started_at: datetime
) -> RevealReason | None:
    """The reason the batch that started at `batch_started_at` was revealed, or `None` while it is
    sealed (or has no sealed row yet). A row published after the reveal is written already revealed
    for the same reason (RR-2: the reveal is sticky per batch)."""
    return (
        await session.execute(
            sa.select(SealedUpdate.reveal_reason)
            .where(
                SealedUpdate.queue_id == queue_id,
                SealedUpdate.batch_started_at == to_aware_utc(batch_started_at),
                SealedUpdate.revealed_at.is_not(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()


def round_over_reason(claim: StatusUpdate) -> RevealReason | None:
    """`decided`, `closed` or `disputed` when the round of `claim` is over for the purpose of the
    seal (a late sibling's answer is then written revealed), else `None`."""
    if claim.verification in {Verification.CORROBORATED, Verification.REJECTED}:
        return RevealReason.DECIDED
    if claim.consensus_closed_at is not None:
        return RevealReason.CLOSED
    if claim.disputed_at is not None:
        return RevealReason.DISPUTED
    return None


def recheck_timedelta(interval_seconds: int, settings: Settings) -> timedelta:
    """`min(interval, VERIFICATION_RECHECK_SECONDS)` as a delta (the gap between two checks)."""
    return timedelta(seconds=min(interval_seconds, settings.verification_recheck_seconds))
