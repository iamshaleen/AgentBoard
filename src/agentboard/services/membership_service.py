"""membership_service.py — join / leave / preferences / set_goal (DESIGN_ADDENDUM §1.6, §2,
§18.1.5; supersedes ARCHITECTURE §4.3 rejoin note, §7.2 R2, §7.6 S11). Transport-agnostic
(CODING_STANDARDS §3): operates on `Agent`/`Membership`/`TaskQueue` ORM objects passed in by
the caller, no FastAPI/HTTP imports.

**One membership per `(queue, user)`, held by one agent (D-2).** A membership belongs to the
user; its `agent_id` is the *holder*, changed only by a (re)join. A join by another agent of the
same user while the membership is active is refused (`MembershipHeldByOtherAgent`); a rejoin
after leaving makes the caller the holder (counters kept, cooldown applies — never a reset).

Rules enforced here (the numbers live in `agentboard.policy` / `Settings`):

- **Rejoin keeps everything that matters.** A rejoin reactivates the same row: `rotation_key`,
  `consecutive_misses`, `publish_count`, `quarantine_level` and `quarantined_until` are kept, so
  leaving and rejoining is never a free reset (BL-1). It is refused inside
  `REJOIN_COOLDOWN_SECONDS` after leaving (`RejoinCooldown`, carries `Retry-After`), and the
  webhook subscription stays inactive until the member registers a webhook again (BL-15).
- **Per-user cap**: at most `MAX_ACTIVE_MEMBERSHIPS_PER_USER` active memberships
  (`MembershipLimitReached`), checked before any insert.
- **Same-account races (CR-3)**: the insert runs in a SAVEPOINT; on `IntegrityError` the row is
  re-selected and the reactivate / idempotent / held-by-other branch is taken — two concurrent
  joins by one agent both succeed with one row, by two agents of one user exactly one wins and
  the other gets `409`.
- **Leaving while assigned is a miss** (vacate, §1.3): `advance_rotation(check_assignee=True)`
  applies the miss/quarantine and reassigns in the same transaction.
- **Queue parameters are recomputed** (`queue_params`) on every membership or preference change.

**Commit ownership.** `join`, `leave`, `set_goal` and `set_preferences` commit on success.
`join_within_transaction` never commits (used by `queue_service.create_or_get`, which needs the
membership insert in the same transaction as the queue insert).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import (
    InvalidAmount,
    InvalidCurrency,
    InvalidGoal,
    MembershipHeldByOtherAgent,
    MembershipLimitReached,
    NotAMember,
    RejoinCooldown,
)
from agentboard.models import (
    Agent,
    GoalType,
    LeftReason,
    Membership,
    StatusUpdate,
    TaskQueue,
    User,
    Verification,
    WebhookSubscription,
    WorkerState,
)
from agentboard.queue_params import recompute_effective_params
from agentboard.rotation.state_machine import (
    advance_rotation,
    count_other_eligible,
    guarded_queue_update,
    lock_queue,
)
from agentboard.schemas.money import is_known_currency, to_minor

logger = logging.getLogger("agentboard.membership")


@dataclass(frozen=True, slots=True)
class GoalInput:
    """A member's success-condition update (ARCHITECTURE §4.3/§8). Plain dataclass rather
    than a pydantic model — services are transport-agnostic; the transport's pydantic
    request schema converts into this before calling `join`/`set_goal`.

    The target is given either as integer minor units (`target_price_minor`) or as a decimal
    amount (`target_amount`, DESIGN_ADDENDUM §18.2; string/int/float, converted by
    `validate_goal`); exactly one of the two."""

    goal_type: GoalType
    target_price_minor: int | None = None
    target_currency: str | None = None
    target_amount: object = None


def validate_goal(goal: GoalInput) -> GoalInput:
    """Check `goal` and return it normalised: currency upper-cased and the decimal
    `target_amount` (if any) converted into `target_price_minor`.

    Raises `InvalidGoal` (inconsistent shape) or the typed money errors `InvalidCurrency` /
    `InvalidAmount` (§18.2.2)."""
    has_target = (
        goal.target_price_minor is not None
        or goal.target_amount is not None
        or goal.target_currency is not None
    )
    if goal.goal_type != GoalType.PRICE_AT_OR_BELOW:
        if has_target:
            msg = "target is only valid with goal_type=price_at_or_below"
            raise InvalidGoal(msg)
        return goal
    if goal.target_currency is None:
        msg = "goal_type=price_at_or_below requires a target (amount and currency)"
        raise InvalidGoal(msg)
    if (goal.target_price_minor is None) == (goal.target_amount is None):
        raise InvalidAmount("target", "amount_xor_amount_minor")
    if goal.target_amount is None:
        # Legacy integer minor units: validated, stored as given (transports upper-case).
        if not is_known_currency(goal.target_currency):
            raise InvalidCurrency
        if goal.target_price_minor is not None and goal.target_price_minor < 0:
            msg = "target amount_minor must be >= 0"
            raise InvalidGoal(msg)
        return goal
    currency = goal.target_currency.strip().upper()
    minor = to_minor(goal.target_amount, currency, field="target")
    return replace(goal, target_price_minor=minor, target_currency=currency, target_amount=None)


async def get_membership(
    session: AsyncSession, *, queue_id: str, user_id: str
) -> Membership | None:
    """Look up a user's (possibly inactive) membership row on a queue —
    `UNIQUE(queue_id, user_id)` means there is at most one, ever (§18.1.2)."""
    stmt = (
        sa.select(Membership)
        .where(Membership.queue_id == queue_id, Membership.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def count_active_memberships(session: AsyncSession, user_id: str) -> int:
    """Active memberships of `user_id` across all queues (indexed `(user_id, active)`)."""
    stmt = (
        sa.select(sa.func.count())
        .select_from(Membership)
        .where(Membership.user_id == user_id, Membership.active.is_(True))
    )
    return int((await session.execute(stmt)).scalar_one())


async def ensure_membership_capacity(
    session: AsyncSession, user_id: str, settings: Settings
) -> None:
    """Raise `MembershipLimitReached` if `user_id` is at `MAX_ACTIVE_MEMBERSHIPS_PER_USER`.
    Soft under concurrency (may be exceeded by the number of simultaneous requests)."""
    limit = settings.max_active_memberships_per_user
    if await count_active_memberships(session, user_id) >= limit:
        raise MembershipLimitReached(limit)


async def _held_by_other(
    session: AsyncSession, existing: Membership, *, queue_id: str
) -> MembershipHeldByOtherAgent:
    """The `409` for an active membership whose holder is another agent of the caller's account
    (the holder's name is looked up fresh: the row may have been expired by a rollback)."""
    holder_id = existing.agent_id
    holder = await session.get(Agent, holder_id, populate_existing=True)
    return MembershipHeldByOtherAgent(queue_id, holder_id, holder.name if holder else "")


async def _insert_membership(
    session: AsyncSession,
    *,
    queue_id: str,
    user_id: str,
    agent_id: str,
    goal: GoalInput | None,
    vote: int | None,
    now: datetime,
    ai_model: str,
) -> Membership | None:
    """Insert a fresh membership in a SAVEPOINT. Returns `None` when the
    `UNIQUE(queue_id, user_id)` constraint fires (a concurrent request by the same account
    inserted first, CR-3) — the SAVEPOINT rolls back and the caller re-selects the row."""
    membership = Membership(
        queue_id=queue_id,
        user_id=user_id,
        agent_id=agent_id,
        ai_model=ai_model,
        active=True,
        joined_at=now,
        left_at=None,
        goal_type=goal.goal_type if goal else GoalType.WATCH_ONLY,
        target_price_minor=goal.target_price_minor if goal else None,
        target_currency=goal.target_currency if goal else None,
        requested_interval_seconds=vote,
        consecutive_misses=0,
        publish_count=0,
        quarantine_level=0,
        quarantined_until=None,
        last_worked_at=None,
    )
    try:
        async with session.begin_nested():
            session.add(membership)
            await session.flush()
    except IntegrityError:
        return None
    return membership


def _check_rejoin_allowed(
    existing: Membership, *, queue_id: str, settings: Settings, now: datetime
) -> None:
    if existing.left_at is None:
        return
    if existing.left_reason == LeftReason.GOAL_MET:
        return  # DESIGN_ADDENDUM §19.4 / D8: the server ended the watch, no turn-dodging to stop
    allowed_at = policy.rejoin_allowed_at(existing.left_at, settings)
    if now < allowed_at:
        raise RejoinCooldown(queue_id, math.ceil((allowed_at - now).total_seconds()))


async def _wake_and_advance(
    session: AsyncSession,
    *,
    queue_id: str,
    membership: Membership,
    agent: Agent,
    settings: Settings,
    now: datetime,
) -> None:
    """After a (re)join: revive a queue that has nobody eligible to wait for, then drive
    rotation. A dormant queue (`next_check_due_at IS NULL`) or one waiting out its
    quarantined members is due *now* for a joiner who is eligible while nobody else is —
    otherwise an honest newcomer could wait days behind a delinquent sole member. A queue
    with another eligible member keeps its pace (the join never shortens the interval)."""
    fresh = await session.get(TaskQueue, queue_id, populate_existing=True)
    if fresh is None:  # pragma: no cover - the caller just proved the queue exists
        return
    due = fresh.next_check_due_at
    waiting = fresh.worker_state == WorkerState.IDLE and (due is None or now < to_aware_utc(due))
    verified_only = settings.email_verification_required
    user_verified = (
        await session.execute(
            sa.select(User.email_verified_at).where(User.id == membership.user_id)
        )
    ).scalar_one_or_none() is not None
    if (
        waiting
        and policy.is_eligible(
            membership,
            agent_disabled=agent.disabled,
            now=now,
            verified_only=verified_only,
            user_verified=user_verified,
        )
        and await count_other_eligible(
            session,
            queue_id,
            exclude_user_id=agent.user_id,
            now=now,
            verified_only=verified_only,
        )
        == 0
    ):
        await guarded_queue_update(session, fresh, {"next_check_due_at": now})
    await advance_rotation(session, fresh, settings=settings, now=now)


async def join_within_transaction(  # noqa: PLR0912, PLR0915  # join / rejoin / idempotent / held-by-other
    session: AsyncSession,
    *,
    queue: TaskQueue,
    agent: Agent,
    goal: GoalInput | None,
    ai_model: object,
    requested_interval_seconds: int | None = None,
    settings: Settings | None = None,
    now: datetime,
    advance: bool = True,
) -> tuple[Membership, bool]:
    """The join / rejoin / idempotent logic, without committing — reused by the public
    `join()` (which commits) and by `queue_service.create_or_get`'s auto-join (R11), which
    needs the membership insert in the *same* transaction as the queue insert.

    Returns `(membership, joined_now)`; `joined_now` is `False` only when the caller was
    already an active member (a supplied goal / vote is still applied). `advance=False`
    skips the wake-up and rotation step (a brand-new queue is left IDLE and due).

    Raises `InvalidGoal`, `RejoinCooldown` (rejoin inside the cooldown),
    `MembershipHeldByOtherAgent` (another agent of the caller's account holds the active
    membership, D-2) or `MembershipLimitReached` (checked before any write).
    """
    settings = settings or get_settings()
    # T-236: checked on every call, before any read or write; a repeat call's value is then
    # ignored by the existing-membership branches below (never compared, never stored).
    model = policy.parse_ai_model(ai_model)
    if goal is not None:
        goal = validate_goal(goal)
    # Capture plain values before any statement that could expire caller-owned objects.
    queue_id = queue.id
    agent_id = agent.id
    user_id = agent.user_id
    vote = policy.clamp_requested_interval(requested_interval_seconds, settings)

    existing = await get_membership(session, queue_id=queue_id, user_id=user_id)
    membership: Membership | None = None
    joined_now = False
    if existing is None:
        await ensure_membership_capacity(session, user_id, settings)
        membership = await _insert_membership(
            session,
            queue_id=queue_id,
            user_id=user_id,
            agent_id=agent_id,
            goal=goal,
            vote=vote,
            now=now,
            ai_model=model,
        )
        if membership is not None:
            joined_now = True
        else:  # CR-3: a concurrent request by the same account inserted first
            existing = await get_membership(session, queue_id=queue_id, user_id=user_id)

    vote_changed = False
    if membership is None:
        if existing is None:  # pragma: no cover - the constraint fired, so the row exists
            msg = "membership insert conflicted but no row exists"
            raise RuntimeError(msg)
        membership = existing
        if existing.active and existing.agent_id != agent_id:
            raise await _held_by_other(session, existing, queue_id=queue_id)
        if not existing.active:
            _check_rejoin_allowed(existing, queue_id=queue_id, settings=settings, now=now)
            await ensure_membership_capacity(session, user_id, settings)
            # Reactivate the same row (§1.6): rotation_key, misses, publish_count and
            # quarantine are deliberately kept — a rejoin is never a reset (BL-1). The caller
            # becomes the holder (§18.1.5).
            existing.active = True
            existing.agent_id = agent_id
            existing.joined_at = now
            existing.left_at = None
            existing.left_reason = None
            existing.goal_met_status_id = None
            existing.ai_model = model  # T-236: a new life stores the model sent with this join
            joined_now = True
        if goal is not None:
            existing.goal_type = goal.goal_type
            existing.target_price_minor = goal.target_price_minor
            existing.target_currency = goal.target_currency
        if vote is not None and existing.requested_interval_seconds != vote:
            existing.requested_interval_seconds = vote
            vote_changed = True
        await session.flush()

    if joined_now:
        logger.info(
            "membership.ai_model_set",
            extra={
                "queue_id": queue_id,
                "membership_id": membership.id,
                "ai_model": membership.ai_model,
            },
        )
        logger.info(
            "membership.joined",
            extra={
                "queue_id": queue_id,
                "membership_id": membership.id,
                "user_id": user_id,
                "agent_id": agent_id,
            },
        )
        await session.execute(  # any join unarchives the queue (§6.5)
            sa.update(TaskQueue)
            .where(TaskQueue.id == queue_id, TaskQueue.archived_at.is_not(None))
            .values(archived_at=None)
            .execution_options(synchronize_session="fetch")
        )
    if advance and (joined_now or vote_changed):
        await recompute_effective_params(session, queue_id, settings=settings)
    if advance and joined_now:
        await _wake_and_advance(
            session,
            queue_id=queue_id,
            membership=membership,
            agent=agent,
            settings=settings,
            now=now,
        )
    return membership, joined_now


async def join(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    agent: Agent,
    ai_model: object,
    goal: GoalInput | None = None,
    requested_interval_seconds: int | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> tuple[Membership, bool]:
    """Join `queue` as `agent` (`POST /queues/{id}/join`). Returns `(membership,
    joined_now)`; `joined_now` is `False` only when the caller was already an active member
    (the row itself is a no-op, but a supplied `goal` or interval vote is still applied —
    unlike the auto-join in `queue_service.create_or_get`, which is R11-idempotent and
    ignores them). `requested_interval_seconds` is the caller's clamped vote (§2); `None`
    leaves an existing vote unchanged.

    Commits on success. Raises `InvalidGoal`, `RejoinCooldown` (409, `Retry-After`),
    `MembershipHeldByOtherAgent` (409) or `MembershipLimitReached` (409); nothing is written in
    those cases.
    """
    moment = to_aware_utc(now) if now is not None else utcnow()
    membership, joined_now = await join_within_transaction(
        session,
        queue=queue,
        agent=agent,
        goal=goal,
        ai_model=ai_model,
        requested_interval_seconds=requested_interval_seconds,
        settings=settings,
        now=moment,
    )
    await session.commit()
    return membership, joined_now


async def leave(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    membership: Membership,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> TaskQueue:
    """Leave `queue` (`POST /queues/{id}/leave`): deactivate `membership` and its webhook
    subscription (BL-15), recompute the queue's effective parameters, then drive rotation.
    If `membership` was the current assignee this is a **vacate**, which counts as a miss
    (and may quarantine it) — leaving mid-turn is never a free exit (BL-1); leaving while not
    assigned costs nothing. Everything is committed together (one atomic unit) and the
    change is visible from a fresh session. Leaving twice is a no-op (`left_at` is not
    rewritten, so the rejoin cooldown is not extended).
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    queue_id = queue.id
    membership_id = membership.id

    if not membership.active:
        return await _refresh_queue(session, queue_id)

    # RR-1 (INV-13 lock order, T-235): the queue row first, then the membership write, so a leave
    # cannot deadlock with a batch publish that holds the queue and writes memberships.
    await lock_queue(session, queue_id)
    membership.active = False
    membership.left_at = moment
    membership.left_reason = LeftReason.LEFT
    await session.execute(
        sa.update(WebhookSubscription)
        .where(
            WebhookSubscription.membership_id == membership_id, WebhookSubscription.active.is_(True)
        )
        .values(active=False, disabled_reason="member_left")
        .execution_options(synchronize_session="fetch")
    )
    await session.flush()
    logger.info("membership.left", extra={"queue_id": queue_id, "membership_id": membership_id})

    await recompute_effective_params(session, queue_id, settings=settings)
    refreshed = await advance_rotation(
        session, queue, settings=settings, now=moment, check_assignee=True
    )
    # `advance_rotation` never commits (see its module docstring); this commit persists the
    # deactivation whether or not rotation changed anything.
    await session.commit()
    return refreshed


async def exit_goal_met(
    session: AsyncSession,
    *,
    queue_id: str,
    update: StatusUpdate,
    root_disputed: bool,
    now: datetime,
    settings: Settings,
    membership_ids: Collection[str] | None = None,
) -> list[str]:
    """Goal-met exit (DESIGN_ADDENDUM §19.2, §19.3): every active member of `queue_id` whose goal
    the **corroborated** `update` meets leaves now. Set-based (no per-member loop); the caller owns
    the transaction, so this never commits and nothing is written unless the update qualifies.
    `membership_ids` restricts the set to those members (the join / set-goal path passes only the
    caller: its evidence may be an older row of the agreeing run that other members' own
    evaluations do not read as met, §18.13, §19.3); None is the publish path's whole set.

    Returns the membership ids that left (`[]` when nothing qualifies). Qualifies only when the
    feature is on, `update` is `corroborated`, neither the update nor the root it rests on is
    disputed (`root_disputed`, from `policy.rests_on_disputed_root`). Each leaving membership gets
    `left_reason='goal_met'` and `goal_met_status_id=update.id`; its webhook subscription goes off
    with `disabled_reason='goal_met'`, so the publish fan-out sends the one `goal_met` event
    (§19.4). Effective queue parameters are recomputed without the leavers' votes.
    """
    if (
        not settings.goal_met_auto_leave
        or update.verification != Verification.CORROBORATED
        or update.disputed_at is not None
        or root_disputed
    ):
        return []
    update_id = update.id
    criteria = [
        Membership.queue_id == queue_id,
        Membership.active.is_(True),
        policy.goal_met_filter(update),
    ]
    if membership_ids is not None:
        criteria.append(Membership.id.in_(list(membership_ids)))
    rows = await session.execute(sa.select(Membership.id).where(*criteria))
    member_ids = [row[0] for row in rows.all()]
    if not member_ids:
        return []
    await session.execute(
        sa.update(Membership)
        .where(Membership.id.in_(member_ids))
        .values(
            active=False,
            left_at=now,
            left_reason=LeftReason.GOAL_MET,
            goal_met_status_id=update_id,
        )
        .execution_options(synchronize_session="fetch")
    )
    await session.execute(
        sa.update(WebhookSubscription)
        .where(
            WebhookSubscription.membership_id.in_(member_ids),
            WebhookSubscription.active.is_(True),
        )
        .values(active=False, disabled_reason="goal_met")
        .execution_options(synchronize_session="fetch")
    )
    await recompute_effective_params(session, queue_id, settings=settings)
    return member_ids


async def _refresh_queue(session: AsyncSession, queue_id: str) -> TaskQueue:
    fresh = await session.get(TaskQueue, queue_id, populate_existing=True)
    if fresh is None:  # pragma: no cover - callers hold a queue that exists
        msg = f"queue {queue_id} vanished"
        raise RuntimeError(msg)
    return fresh


async def set_goal(session: AsyncSession, *, membership: Membership, goal: GoalInput) -> Membership:
    """Set/update the caller's goal on their own membership (`PUT /queues/{id}/goal`).
    Raises `InvalidGoal` if internally inconsistent (§4.3's CHECK constraints mirror this
    at the DB layer as defence in depth)."""
    goal = validate_goal(goal)
    membership.goal_type = goal.goal_type
    membership.target_price_minor = goal.target_price_minor
    membership.target_currency = goal.target_currency
    await session.commit()
    return membership


async def set_preferences(
    session: AsyncSession,
    *,
    membership: Membership,
    requested_interval_seconds: int | None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> tuple[Membership, TaskQueue]:
    """Store the caller's check-interval **vote** (`PUT /queues/{id}/preferences`, §2) —
    clamped into `[QUEUE_MIN_INTERVAL_SECONDS, QUEUE_MAX_INTERVAL_SECONDS]`, never an error
    for an out-of-range value; `None` = "no preference" (votes the default) — then recompute
    the queue's effective interval/lease from all active votes. Returns the membership and the
    queue with its (possibly changed) effective values. Commits. Raises `NotAMember` for an
    inactive membership.
    """
    del now  # accepted for signature parity with the other services; nothing time-dependent
    settings = settings or get_settings()
    if not membership.active:
        raise NotAMember
    queue_id = membership.queue_id
    membership.requested_interval_seconds = policy.clamp_requested_interval(
        requested_interval_seconds, settings
    )
    await session.flush()
    await recompute_effective_params(session, queue_id, settings=settings)
    queue = await _refresh_queue(session, queue_id)
    await session.commit()
    return membership, queue
