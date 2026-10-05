"""Validator seating and re-verification, shared by `services.status_service` (publish) and
`rotation.state_machine` (assignment) - DESIGN_ADDENDUM §18.3.2 step 3 and §18.11.1.

Pure database logic, no commits: everything runs inside the caller's SAVEPOINT. This module sits
below both callers (it imports neither), which is why the snapshot lives here and not in
`status_service`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings
from agentboard.db import to_aware_utc
from agentboard.models import Agent, Membership, StatusUpdate, StatusValidator, Verification

__all__ = [
    "LogRecord",
    "Reverification",
    "is_open",
    "reverify_or_close",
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


def recheck_timedelta(interval_seconds: int, settings: Settings) -> timedelta:
    """`min(interval, VERIFICATION_RECHECK_SECONDS)` as a delta (the gap between two checks)."""
    return timedelta(seconds=min(interval_seconds, settings.verification_recheck_seconds))
