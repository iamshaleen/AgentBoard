"""Worker rotation state machine (DESIGN_ADDENDUM §1; supersedes ARCHITECTURE §7.2/§7.6).
Pure domain logic over ORM objects passed in by the caller — no FastAPI/HTTP imports
(CODING_STANDARDS §3).

**What decides who works next** (all rules live in `agentboard.policy`; this module only
drives them against the database):

- Members sit on a circle ordered by `(rotation_key, id)`. The key is a server-derived hash
  fixed when the membership row is created and never changed, so leaving and rejoining can
  not move an account (the root cause of BL-1). The cursor is the `(rotation_key, id)` of
  `last_assigned_membership_id`; the next member is found by an indexed `LIMIT 1` query
  (twice at most, for the wrap), never by loading the member list.
- A **miss** (lease expiry) or a **vacate** of the current assignee (leave, self-deactivation,
  operator disable) increments `consecutive_misses` and may quarantine the member
  (`policy.miss_updates`). Nothing but a successful publish by that member clears the counter.
- After a miss/vacate the next turn is a **Recovery** turn: the next *reliable* member after
  the cursor (falling back to any eligible member), so a run of delinquent accounts wastes one
  lease per cycle instead of one each. A pending verification round (§18.3.5) makes the turn a
  **Verification** turn that goes to the next un-voted, un-skipped validator seated on the round's
  claim (reliable ones first), and only while `policy.round_continues` holds (B1); a Verification
  turn does **not** move the cursor (it is an extra turn, see `_reassign`). A verification-turn
  miss counts like any miss but never triggers auto-leave (S6).
- When every member is quarantined nothing is reset: the queue waits until the earliest
  quarantine ends (INV-7).
- **Auto-leave (DR-8):** a lease-expiry miss that takes a member to quarantine level
  `AUTO_LEAVE_QUARANTINE_LEVEL` (default 4; 0 = off) also deactivates that membership (`left_at`
  set, webhook subscription off with `disabled_reason="auto_left_inactive"`) and refreshes the
  queue's params, inside the same SAVEPOINT. Its counters are kept; it may rejoin after the
  cooldown (and is quarantined again at once if still silent). The queue-params helper lives in
  the neutral `agentboard.queue_params` module, so `rotation` still imports nothing from `services`.

**Concurrency (R3).** The queue-row mutation is a `rotation_version`-guarded conditional
UPDATE (`guarded_queue_update`). Every membership write that must be atomic with it (the miss
counters) and the member pick itself run **inside the same SAVEPOINT** (`session.begin_nested()`).
If the guard is lost (`rowcount == 0`) the SAVEPOINT rolls back — undoing the membership
writes too — so a losing racer can never leave a partial or double-counted mutation. This
never touches the caller's outer transaction. On a lost guard the function re-reads fresh
state (`populate_existing=True`; deliberately not `expire_all()`, which would expire
caller-owned objects and trip SQLAlchemy's asyncio `MissingGreenlet` guard) and recomputes, up
to `_MAX_RETRIES` attempts.

**Commit ownership.** `advance_rotation` never issues `commit()`/`rollback()` itself — only
SAVEPOINT begin/rollback for its own attempts. The caller owns the transaction: request
handlers and services (`membership_service`, `agent_service`, `status_service`) commit after
composing it with their own writes; a top-level caller that uses it as its whole unit of work
(`rotation/tick.py`) commits afterwards.

**Fast paths issue no membership query** (every read request calls this function):
IDLE and not yet due (or dormant, i.e. `next_check_due_at IS NULL`), and ASSIGNED within the
lease. Callers that just changed the assignee's eligibility (leave, disable, deactivate) pass
`check_assignee=True` to have the vacate detected immediately instead of at lease expiry.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import QueueNotFound
from agentboard.models import (
    Agent,
    LeftReason,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    Verification,
    WebhookSubscription,
    WorkerState,
)
from agentboard.queue_params import enqueue_param_refresh, recompute_effective_params
from agentboard.rotation import consensus as consensus_rules

__all__ = [
    "advance_rotation",
    "count_other_eligible",
    "guarded_queue_update",
    "predict_next",
    "to_aware_utc",
]

logger = logging.getLogger("agentboard.rotation")

_MAX_RETRIES = 5


class _LostGuard(Exception):
    """Raised inside the SAVEPOINT to force its rollback when the
    `rotation_version` guard is lost (R3)."""


@dataclass(frozen=True, slots=True)
class _Plan:
    """What one `advance_rotation` attempt wants to do, computed from a read of the queue
    (and, for a miss/vacate, the assignee). The member pick happens inside the SAVEPOINT
    (`_reassign`) so it sees the miss/quarantine this plan writes."""

    membership_updates: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: `True` after a miss/vacate: pick the next *reliable* member (Recovery, §1.4).
    recovery: bool = False
    log_event: str = "rotation.assigned"
    log_extra: dict[str, Any] = field(default_factory=dict)
    #: DR-8 auto-leave: `(membership_id, user_id, quarantine_level)` of members whose miss reached
    #: `AUTO_LEAVE_QUARANTINE_LEVEL` (their `active=False, left_at` is already in
    #: `membership_updates`); the SAVEPOINT also drops their webhook subscription and refreshes the
    #: queue's params.
    auto_left: tuple[tuple[str, str, int], ...] = ()
    #: R3: `(claim_id, membership_id)` of the verification seat that missed or vacated its turn;
    #: its `skipped_at` is written in the same SAVEPOINT as the miss counters.
    skip_validator: tuple[str, str] | None = None


async def guarded_queue_update(
    session: AsyncSession, queue: TaskQueue, updates: dict[str, Any]
) -> bool:
    """The `rotation_version`-guarded conditional UPDATE (§7.4): succeeds only if
    `queue.rotation_version` still matches the DB row (nobody else advanced this queue
    since `queue` was last read). Returns whether the guard held. Bumps `rotation_version`
    by 1 on success. Never commits/rolls back — reused as-is by `status_service.publish()`
    for the atomic publish + transition, which needs the identical primitive inside its own
    SAVEPOINT.
    """
    result = await session.execute(
        sa.update(TaskQueue)
        .where(TaskQueue.id == queue.id, TaskQueue.rotation_version == queue.rotation_version)
        .values(**updates, rotation_version=TaskQueue.rotation_version + 1)
        .execution_options(synchronize_session="fetch")
    )
    # `session.execute()` is typed generically as `Result[Any]`, but executing a Core UPDATE
    # always yields a `CursorResult` (which carries `.rowcount`) at runtime; narrow the type
    # rather than losing type-checking on the return.
    return cast(CursorResult[Any], result).rowcount == 1


async def count_other_eligible(
    session: AsyncSession,
    queue_id: str,
    *,
    exclude_user_id: str,
    now: datetime,
    verified_only: bool,
) -> int:
    """Number of members of `queue_id` that are eligible at `now` (active, holder agent not
    disabled, not quarantined — `policy.eligible_filter`) and belong to a user **other
    than** `exclude_user_id` (D-1: a user's own bots are not independent of each other). Used by
    the verification-recheck decision (§3.4) and by the join wake-up rule. One indexed aggregate
    query.
    """
    stmt = (
        sa.select(sa.func.count())
        .select_from(Membership)
        .join(Agent, Agent.id == Membership.agent_id)
        .where(
            Membership.queue_id == queue_id,
            Membership.user_id != exclude_user_id,
            policy.eligible_filter(to_aware_utc(now), verified_only=verified_only),
        )
    )
    return int((await session.execute(stmt)).scalar_one())


async def _get_queue_or_raise(session: AsyncSession, queue_id: str) -> TaskQueue:
    queue = await session.get(TaskQueue, queue_id, populate_existing=True)
    if queue is None:
        raise QueueNotFound(details={"queue_id": queue_id})
    return queue


# --- picking the next member (§1.2, §1.4) -----------------------------------------------


async def _cursor(session: AsyncSession, queue: TaskQueue) -> tuple[str, str] | None:
    """`(rotation_key, id)` of the queue's cursor member, or `None` if never assigned.
    Valid even when that member has left: the key is immutable and rows are never deleted."""
    if queue.last_assigned_membership_id is None:
        return None
    row = (
        await session.execute(
            sa.select(Membership.rotation_key, Membership.id).where(
                Membership.id == queue.last_assigned_membership_id
            )
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1])


async def _next_after(
    session: AsyncSession,
    queue_id: str,
    cursor: tuple[str, str] | None,
    member_filter: sa.ColumnElement[bool],
    *,
    exclude_user_id: str | None,
) -> str | None:
    """First matching member with `(rotation_key, id) > cursor`, else (wrap) the first
    matching member overall — indexed SQL, `LIMIT 1`, two queries at most."""
    base = (
        sa.select(Membership.id)
        .join(Agent, Agent.id == Membership.agent_id)
        .where(Membership.queue_id == queue_id, member_filter)
    )
    if exclude_user_id is not None:
        base = base.where(Membership.user_id != exclude_user_id)
    ordered = base.order_by(Membership.rotation_key, Membership.id).limit(1)
    if cursor is not None:
        key, member_id = cursor
        after = ordered.where(
            sa.or_(
                Membership.rotation_key > key,
                sa.and_(Membership.rotation_key == key, Membership.id > member_id),
            )
        )
        found = (await session.execute(after)).scalar_one_or_none()
        if found is not None:
            return found
    return (await session.execute(ordered)).scalar_one_or_none()


def _idle_updates(due: datetime | None) -> dict[str, Any]:
    return {
        "worker_state": WorkerState.IDLE,
        "current_assignee_id": None,
        "lease_expires_at": None,
        "assigned_at": None,
        "next_check_due_at": due,
    }


def _round_still_open(
    claim: StatusUpdate, queue: TaskQueue, now: datetime, settings: Settings
) -> bool:
    """`policy.round_continues` for `claim` under `queue`'s timings (B1)."""
    return policy.round_continues(
        claim,
        now=now,
        freshness_seconds=policy.freshness_seconds(
            queue.check_interval_seconds, queue.lease_seconds, settings
        ),
        window_seconds=settings.corroboration_window_seconds,
    )


def _round_end_reason(claim: StatusUpdate) -> str:
    """Why a round stopped, for `rotation.verification_skipped` (§18.3.5): `decided`,
    `disputed` or (too old / no seats) `stale`."""
    if claim.verification in {Verification.CORROBORATED, Verification.REJECTED} or (
        claim.consensus_closed_at is not None
    ):
        return "decided"
    if claim.disputed_at is not None:
        return "disputed"
    return "stale"


async def _pick_validator(
    session: AsyncSession,
    claim_id: str,
    attempt: int,
    *,
    now: datetime,
    verified_only: bool,
    exclude_membership_id: str | None = None,
) -> str | None:
    """The membership that gets the next verification turn for `claim_id` (§18.3.5): the first
    validator row of the claim's current `attempt` by `position` with `vote IS NULL AND skipped_at
    IS NULL` whose membership is **reliable**, else the first that is **eligible** (verified while
    the email gate is on, SL-8)."""
    for member_filter in (
        policy.reliable_filter(now, verified_only=verified_only),
        policy.eligible_filter(now, verified_only=verified_only),
    ):
        stmt = (
            sa.select(StatusValidator.membership_id)
            .join(Membership, Membership.id == StatusValidator.membership_id)
            .join(Agent, Agent.id == Membership.agent_id)
            .where(
                StatusValidator.status_update_id == claim_id,
                StatusValidator.attempt == attempt,
                StatusValidator.vote.is_(None),
                StatusValidator.skipped_at.is_(None),
                member_filter,
            )
            .order_by(StatusValidator.position)
            .limit(1)
        )
        if exclude_membership_id is not None:
            stmt = stmt.where(StatusValidator.membership_id != exclude_membership_id)
        found = (await session.execute(stmt)).scalar_one_or_none()
        if found is not None:
            return found
    return None


async def _reassign(  # noqa: PLR0912, PLR0915  # verify / re-verify / regular / dormant / quarantined
    session: AsyncSession,
    queue: TaskQueue,
    plan: _Plan,
    *,
    now: datetime,
    settings: Settings,
) -> tuple[dict[str, Any], str, dict[str, Any], list[consensus_rules.LogRecord]]:
    """Choose the next assignee (Regular / Recovery / Verification, §1.4, §18.3.5) and return
    `(queue_updates, log_event, log_extra)`. Runs inside the SAVEPOINT, after the plan's
    membership writes, so a member that was just quarantined is not eligible any more.

    Verification branch (a round pointer is set): if `policy.round_continues` fails or no
    eligible un-voted, un-skipped validator is left, the pointer is cleared and **nobody is
    assigned** (`rotation.verification_skipped {reason}`, B1) - so no one is charged a miss for
    a round that has ended. Otherwise the next validator by `position` gets the turn. When the
    round's attempt ended with exactly half of the seats agreeing, the claim is first re-verified
    (§18.11.1): a new attempt is seated and its first validator is picked. Returns the extra log
    records of such a re-verification as the fourth item."""
    queue_id = queue.id
    verified_only = settings.email_verification_required
    logs: list[consensus_rules.LogRecord] = []
    pointer = queue.pending_verification_status_id
    claim = (
        await session.get(StatusUpdate, pointer, populate_existing=True)
        if pointer is not None
        else None
    )
    extra_updates: dict[str, Any] = {}
    if pointer is not None and claim is None:
        extra_updates["pending_verification_status_id"] = None  # the claim was pruned
    cursor = await _cursor(session, queue)

    verify_candidate: str | None = None
    skip_reason: str | None = None
    if claim is not None:
        if not _round_still_open(claim, queue, now, settings):
            skip_reason = _round_end_reason(claim)
        else:
            verify_candidate = await _pick_validator(
                session,
                claim.id,
                claim.consensus_attempt,
                now=now,
                verified_only=verified_only,
            )
            if verify_candidate is None:
                skip_reason = "exhausted"
        if verify_candidate is None and consensus_rules.wants_reverification(claim):
            outcome = await consensus_rules.reverify_or_close(
                session,
                claim,
                now=now,
                settings=settings,
                freshness_seconds=policy.freshness_seconds(
                    queue.check_interval_seconds, queue.lease_seconds, settings
                ),
                busy=False,
            )
            logs.extend(outcome.logs)
            if outcome.started:
                claim = await session.get(StatusUpdate, claim.id, populate_existing=True)
                assert claim is not None  # noqa: S101
                verify_candidate = await _pick_validator(
                    session,
                    claim.id,
                    claim.consensus_attempt,
                    now=now,
                    verified_only=verified_only,
                )
                skip_reason = "exhausted"

    base_extra = {**plan.log_extra, "queue_id": queue_id}
    if claim is not None and verify_candidate is None:
        # The round is over (or nobody is left to ask): drop the pointer and wait out the rest of
        # the normal interval. No turn is assigned, hence no miss for a finished round.
        remaining = max(0, queue.check_interval_seconds - settings.verification_recheck_seconds)
        updates = _idle_updates(now + timedelta(seconds=remaining))
        updates["pending_verification_status_id"] = None
        deferred = queue.deferred_round_status_id
        if deferred is not None:
            # §18.11.12 item 3: the pointer cleared; the waiting claim's round starts now
            taken, taken_logs = await consensus_rules.take_deferred(
                session,
                deferred,
                now=now,
                settings=settings,
                freshness_seconds=policy.freshness_seconds(
                    queue.check_interval_seconds, queue.lease_seconds, settings
                ),
            )
            logs.extend(taken_logs)
            updates["deferred_round_status_id"] = None
            if taken is not None:
                updates["pending_verification_status_id"] = taken
                updates["last_round_status_id"] = taken
                updates["next_check_due_at"] = policy.recheck_due_at(
                    now, queue.check_interval_seconds, settings
                )
        return (
            updates,
            "rotation.verification_skipped",
            {**base_extra, "status_update_id": claim.id, "reason": skip_reason},
            logs,
        )

    candidate: str | None = verify_candidate
    verify = verify_candidate is not None
    if candidate is None:
        if plan.recovery:
            candidate = await _next_after(
                session,
                queue_id,
                cursor,
                policy.reliable_filter(now, verified_only=verified_only),
                exclude_user_id=None,
            )
        if candidate is None:
            candidate = await _next_after(
                session,
                queue_id,
                cursor,
                policy.eligible_filter(now, verified_only=verified_only),
                exclude_user_id=None,
            )

    if candidate is not None:
        mode = "verify" if verify else ("recovery" if plan.recovery else "regular")
        updates = {
            "current_assignee_id": candidate,
            "assigned_at": now,
            "lease_expires_at": now + timedelta(seconds=queue.lease_seconds),
            "worker_state": WorkerState.ASSIGNED,
            **extra_updates,
        }
        if not verify:
            # A Verification turn is an *extra* turn: it must not move the cursor. Otherwise
            # the verify jump (next reliable) and the following regular pick (next eligible)
            # can lock into a parity that never reaches unproven members (an honest
            # newcomer starved forever by two or more reliable members; found by the
            # 10-honest + 2-ping-pong simulation).
            updates["last_assigned_membership_id"] = candidate
        extra = {**plan.log_extra, "queue_id": queue_id, "assignee_membership_id": candidate}
        return updates, plan.log_event, {**extra, "mode": mode}, logs

    any_member = (
        await session.execute(
            sa.select(Membership.id)
            .join(Agent, Agent.id == Membership.agent_id)
            .where(
                Membership.queue_id == queue_id,
                Membership.active.is_(True),
                Agent.disabled.is_(False),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if any_member is None:
        # Nobody left to assign: dormant. The tick never selects NULL-due queues; the next
        # join wakes the queue (§1.5).
        return {**_idle_updates(None), **extra_updates}, "rotation.no_members", base_extra, logs

    # Everyone is quarantined: no counter is reset (INV-7); wait for the earliest release.
    earliest = (
        await session.execute(
            sa.select(sa.func.min(Membership.quarantined_until))
            .join(Agent, Agent.id == Membership.agent_id)
            .where(
                Membership.queue_id == queue_id,
                Membership.active.is_(True),
                Agent.disabled.is_(False),
            )
        )
    ).scalar_one_or_none()
    due = max(now, to_aware_utc(earliest)) if earliest is not None else now
    return (
        {**_idle_updates(due), **extra_updates},
        "rotation.no_eligible_member",
        {**base_extra, "quarantined_until": due.isoformat()},
        logs,
    )


# --- planning -------------------------------------------------------------------------------


async def _plan_assigned(
    session: AsyncSession,
    queue: TaskQueue,
    now: datetime,
    settings: Settings,
    *,
    check_assignee: bool,
) -> _Plan | None:
    """ASSIGNED queue: `None` while the assignee is valid and within the lease; otherwise a
    miss (lease expiry) or a vacate (assignee inactive / agent disabled) plus Recovery."""
    expired = queue.lease_expires_at is None or now >= to_aware_utc(queue.lease_expires_at)
    if not expired and not check_assignee:
        return None  # fast path: still within the lease, no membership query
    row = None
    if queue.current_assignee_id is not None:
        row = (
            await session.execute(
                sa.select(Membership, Agent.disabled)
                .join(Agent, Agent.id == Membership.agent_id)
                .where(Membership.id == queue.current_assignee_id)
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
    if row is None:  # inconsistent row (no assignee): reassign without charging anyone
        return _Plan(recovery=True, log_event="rotation.vacated")
    assignee, agent_disabled = row[0], bool(row[1])
    vacated = not assignee.active or agent_disabled
    if not expired and not vacated:
        return None  # assignee still valid and within the lease
    pointer = queue.pending_verification_status_id
    skip = (pointer, assignee.id) if pointer is not None else None
    if pointer is not None and expired and not vacated:
        claim = await session.get(StatusUpdate, pointer, populate_existing=True)
        if claim is not None and not _round_still_open(claim, queue, now, settings):
            # B1/R2: the round ended during the lease (claim disputed or past min(F, W)), so
            # the expiry is not a miss: no counters change, the seat is skipped and `_reassign`
            # clears the pointer. (A vacate always costs the miss, INV-6.)
            return _Plan(
                recovery=True,
                log_event="rotation.lease_expired",
                log_extra={"queue_id": queue.id, "membership_id": assignee.id, "charged": False},
                skip_validator=skip,
            )
    updates = policy.miss_updates(
        assignee, now=now, interval_seconds=queue.check_interval_seconds, settings=settings
    )
    extra: dict[str, Any] = {
        "queue_id": queue.id,
        "membership_id": assignee.id,
        "misses": updates["consecutive_misses"],
    }
    if "quarantined_until" in updates:
        extra["quarantined_until"] = updates["quarantined_until"].isoformat()
    auto_left: tuple[tuple[str, str, int], ...] = ()
    level = updates.get("quarantine_level")
    limit = settings.auto_leave_quarantine_level
    if (
        limit
        and level is not None
        and level >= limit
        and not vacated
        and pointer is None  # S6/R4: a verification-turn miss never auto-leaves
    ):
        # DR-8 (A): a member that keeps being quarantined has stopped running; remove it instead
        # of assigning it again after every release. Counters are kept (a rejoin after the
        # cooldown is not a reset, BL-1).
        updates = {
            **updates,
            "active": False,
            "left_at": now,
            "left_reason": LeftReason.AUTO_LEFT_INACTIVE,
        }
        auto_left = ((assignee.id, assignee.user_id, level),)
    return _Plan(
        membership_updates={assignee.id: updates},
        recovery=True,
        log_event="rotation.vacated" if vacated else "rotation.lease_expired",
        log_extra=extra,
        auto_left=auto_left,
        skip_validator=skip,
    )


async def _compute_plan(
    session: AsyncSession,
    queue: TaskQueue,
    now: datetime,
    settings: Settings,
    *,
    check_assignee: bool = False,
) -> _Plan | None:
    """Decide what (if anything) must happen to `queue` at `now` (§1.5).

    Returns `None` on the fast paths, which issue no membership query.
    """
    if queue.worker_state == WorkerState.ASSIGNED:
        return await _plan_assigned(session, queue, now, settings, check_assignee=check_assignee)
    # IDLE. `next_check_due_at IS NULL` = dormant (no member): nothing to do until a join
    # wakes the queue (join sets it due).
    due = queue.next_check_due_at
    if due is None or now < to_aware_utc(due):
        return None
    return _Plan()


async def _apply_auto_leave(
    session: AsyncSession,
    queue_id: str,
    plan: _Plan,
    *,
    settings: Settings,
    recompute_params: bool,
) -> None:
    """The follow-up of an auto-leave, inside the plan's SAVEPOINT (after the membership is
    deactivated): the member's webhook subscriptions go inactive, as on a normal leave, and the
    queue's effective params are recomputed without its vote (or, for a caller that is not the
    server, enqueued for the server's tick)."""
    await session.execute(
        sa.update(WebhookSubscription)
        .where(
            WebhookSubscription.membership_id.in_([m for m, _, _ in plan.auto_left]),
            WebhookSubscription.active.is_(True),
        )
        .values(active=False, disabled_reason="auto_left_inactive")
        .execution_options(synchronize_session="fetch")
    )
    if recompute_params:
        await recompute_effective_params(session, queue_id, settings=settings)
    else:
        await enqueue_param_refresh(session, [queue_id])


async def _try_apply_plan(
    session: AsyncSession,
    queue: TaskQueue,
    plan: _Plan,
    *,
    now: datetime,
    settings: Settings,
    recompute_params: bool = True,
) -> bool:
    """Apply `plan` inside one SAVEPOINT (§7.4): membership writes, the member pick, then
    the guarded queue UPDATE. A lost guard raises internally to roll back just this
    SAVEPOINT (not the caller's outer transaction) and returns `False`."""
    try:
        async with session.begin_nested():
            for membership_id, changes in plan.membership_updates.items():
                await session.execute(
                    sa.update(Membership)
                    .where(Membership.id == membership_id)
                    .values(**changes)
                    .execution_options(synchronize_session="fetch")
                )
            if plan.skip_validator is not None:
                await session.execute(
                    sa.update(StatusValidator)
                    .where(
                        StatusValidator.status_update_id == plan.skip_validator[0],
                        StatusValidator.membership_id == plan.skip_validator[1],
                        StatusValidator.vote.is_(None),
                        StatusValidator.skipped_at.is_(None),
                    )
                    .values(skipped_at=now)
                    .execution_options(synchronize_session=False)
                )
            if plan.auto_left:
                await _apply_auto_leave(
                    session, queue.id, plan, settings=settings, recompute_params=recompute_params
                )
            queue_updates, log_event, log_extra, extra_logs = await _reassign(
                session, queue, plan, now=now, settings=settings
            )
            if not await guarded_queue_update(session, queue, queue_updates):
                raise _LostGuard
    except _LostGuard:
        return False
    for membership_id, changes in plan.membership_updates.items():
        if plan.log_event == "rotation.vacated":
            logger.info(
                "membership.abandoned",
                extra={"queue_id": queue.id, "membership_id": membership_id},
            )
        if "quarantined_until" in changes:
            logger.warning(
                "rotation.quarantined",
                extra={
                    "queue_id": queue.id,
                    "membership_id": membership_id,
                    "misses": changes["consecutive_misses"],
                    "quarantined_until": changes["quarantined_until"].isoformat(),
                },
            )
    for membership_id, user_id, level in plan.auto_left:
        logger.warning(
            "membership.auto_left",
            extra={
                "queue_id": queue.id,
                "membership_id": membership_id,
                "user_id": user_id,
                "quarantine_level": level,
                "auto_leave_quarantine_level": settings.auto_leave_quarantine_level,
            },
        )
    logger.info(log_event, extra=log_extra)
    for record in extra_logs:
        logger.info(record.event, extra=record.extra)
    return True


async def advance_rotation(
    session: AsyncSession,
    queue: TaskQueue,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
    check_assignee: bool = False,
    recompute_params: bool = True,
) -> TaskQueue:
    """Idempotent rotation driver (§1.5). Computes what (if anything) needs to happen to
    `queue` right now and applies it atomically; a no-op call returns the queue's current
    state without writing anything. Safe to call concurrently on the same queue from
    independent sessions (R3) — see the module docstring for the transaction model.

    `check_assignee=True` makes an ASSIGNED queue verify that its assignee is still active
    and not disabled even within the lease (the vacate rule); pass it right after
    deactivating a membership or disabling an agent. Never commits.

    `recompute_params=False` is for callers that are not the server (the operator CLI): should the
    advance auto-leave a member (DR-8), the queue's params are enqueued in `queue_param_refresh`
    for the server's tick instead of being derived from the caller's settings (T-116).
    """
    settings = settings or get_settings()
    # Normalise `now` as well as DB-sourced values: a caller may pass through a value it read
    # back from the DB itself.
    moment = to_aware_utc(now) if now is not None else utcnow()
    # Capture the id as a plain string *before* touching anything else: `queue` is
    # caller-owned, and `_get_queue_or_raise` (via `populate_existing=True`) may overwrite
    # its attributes in place, after which a synchronous attribute access outside an awaited
    # call would raise SQLAlchemy's asyncio "MissingGreenlet" guard.
    queue_id = queue.id

    current = await _get_queue_or_raise(session, queue_id)

    for _ in range(_MAX_RETRIES):
        plan = await _compute_plan(
            session, current, moment, settings, check_assignee=check_assignee
        )
        if plan is None:
            return current
        applied = await _try_apply_plan(
            session, current, plan, now=moment, settings=settings, recompute_params=recompute_params
        )
        if applied:
            return await _get_queue_or_raise(session, queue_id)
        current = await _get_queue_or_raise(session, queue_id)

    return current


# --- read-only prediction (§18.4) --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Prediction:
    """Who is expected to get the next turn, and of what kind (`worker.next_assignee`)."""

    membership_id: str
    agent_id: str
    agent_name: str
    turn_kind: str  # "regular" | "verification"


async def _prediction_for(
    session: AsyncSession, membership_id: str, turn_kind: str
) -> Prediction | None:
    row = (
        await session.execute(
            sa.select(Agent.id, Agent.name)
            .join(Membership, Membership.agent_id == Agent.id)
            .where(Membership.id == membership_id)
        )
    ).one_or_none()
    if row is None:
        return None
    return Prediction(membership_id, row[0], row[1], turn_kind)


async def predict_next(
    session: AsyncSession,
    queue: TaskQueue,
    now: datetime,
    *,
    settings: Settings | None = None,
) -> Prediction | None:
    """The member expected to be assigned next, from stored state only (read-only, at most three
    indexed queries; a prediction - quarantine, joins and publishes can change it).

    - IDLE with a round pointer: the verification pick **if** `policy.round_continues` holds
      and a validator is left (B1), else the regular pick.
    - IDLE otherwise: the member after the cursor (`_next_after`, eligible members).
    - ASSIGNED on a verification turn: the next validator after the current assignee.
    - ASSIGNED on a regular turn: `None` (depends on the outcome of the turn).
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now)
    verified_only = settings.email_verification_required
    pointer = queue.pending_verification_status_id
    claim = await session.get(StatusUpdate, pointer, populate_existing=True) if pointer else None
    round_open = claim is not None and _round_still_open(claim, queue, moment, settings)
    if queue.worker_state == WorkerState.ASSIGNED:
        if claim is None or not round_open:
            return None
        picked = await _pick_validator(
            session,
            claim.id,
            claim.consensus_attempt,
            now=moment,
            verified_only=verified_only,
            exclude_membership_id=queue.current_assignee_id,
        )
        return None if picked is None else await _prediction_for(session, picked, "verification")
    if queue.next_check_due_at is None:
        return None  # dormant queue: nobody to assign
    picked = None
    if claim is not None and round_open:
        picked = await _pick_validator(
            session, claim.id, claim.consensus_attempt, now=moment, verified_only=verified_only
        )
    if picked is not None:
        return await _prediction_for(session, picked, "verification")
    # No round, or it has ended / has nobody left: the regular pick.
    cursor = await _cursor(session, queue)
    regular = await _next_after(
        session,
        queue.id,
        cursor,
        policy.eligible_filter(moment, verified_only=verified_only),
        exclude_user_id=None,
    )
    return None if regular is None else await _prediction_for(session, regular, "regular")
