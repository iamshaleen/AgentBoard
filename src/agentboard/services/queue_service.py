"""queue_service.py — canonical identity, idempotent get-or-create (ARCHITECTURE §6, FR-4),
browse (§12), exact-match search (§5.2) and idle-queue archiving (DESIGN_ADDENDUM §6.5).
Transport-agnostic (CODING_STANDARDS §3): no FastAPI/HTTP imports.

Governance rules (§2): queue parameters are **derived** from the members, never chosen by the
creator. `check_interval_seconds` is the caller's clamped *vote*; `lease_seconds` is accepted
for backward compatibility and **ignored** (deprecated). A duplicate create by a new member
stores that caller's vote; by an existing member everything is ignored (R11). The title is
the first creator's label, immutable and sanitised by the text policy. A *new* queue is
refused with `QueueQuotaExceeded` once the creator's **account** already owns
`MAX_OPEN_QUEUES_PER_USER` non-archived queues (BL-13, §18.1.6).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.canonical import canonical_key
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import MembershipHeldByOtherAgent, QueueQuotaExceeded
from agentboard.models import Agent, Membership, StatusUpdate, TaskQueue, WorkerState
from agentboard.pagination import decode_cursor, encode_cursor
from agentboard.queue_params import initial_params
from agentboard.schemas.text import validate_queue_title
from agentboard.services.membership_service import (
    GoalInput,
    ensure_membership_capacity,
    get_membership,
    join_within_transaction,
    validate_goal,
)

logger = logging.getLogger("agentboard.queue")

#: Queues examined per round-trip by `archive_idle_queues`.
_ARCHIVE_BATCH = 500


async def _get_by_identity(
    session: AsyncSession, *, task_type: str, product_key: str
) -> TaskQueue | None:
    stmt = sa.select(TaskQueue).where(
        TaskQueue.task_type == task_type, TaskQueue.product_key == product_key
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _ensure_creator_quota(session: AsyncSession, user_id: str, settings: Settings) -> None:
    """A new queue is refused when the user already created `MAX_OPEN_QUEUES_PER_USER`
    non-archived queues (soft under concurrency)."""
    limit = settings.max_open_queues_per_user
    stmt = (
        sa.select(sa.func.count())
        .select_from(TaskQueue)
        .where(TaskQueue.created_by_user_id == user_id, TaskQueue.archived_at.is_(None))
    )
    if int((await session.execute(stmt)).scalar_one()) >= limit:
        raise QueueQuotaExceeded(limit)


async def create_or_get(
    session: AsyncSession,
    *,
    task_type: str,
    title: str,
    identifiers: Mapping[str, str | None],
    creator: Agent,
    ai_model: object,
    check_interval_seconds: int | None = None,
    lease_seconds: int | None = None,
    goal: GoalInput | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> tuple[TaskQueue, bool, Membership, bool]:
    """Idempotent get-or-create (ARCHITECTURE §6, FR-4): compute the canonical identity,
    attempt an INSERT, and on a UNIQUE-constraint conflict roll back and SELECT the existing
    row instead — so concurrent callers racing for the same identity converge on exactly one
    row. Raises `WeakIdentity`/`InvalidGtin` (from `canonical.canonical_key`), `InvalidText`
    (title), `InvalidGoal`, `QueueQuotaExceeded` (new queue, quota reached),
    `MembershipLimitReached`, `RejoinCooldown` or `MembershipHeldByOtherAgent` (another agent of
    the creator's account holds the membership, §18.1.5) *before* anything is written.

    `check_interval_seconds` is the caller's interval **vote** (clamped, §2); `lease_seconds`
    is deprecated and ignored (the lease is derived from the interval). The creator is
    auto-joined in the same transaction (R11): a genuinely new queue always gets the creator
    as its first member; a duplicate create by a non-member (or a former member, subject to
    the rejoin cooldown) joins them with their vote and goal; a duplicate create by an
    **active** member is a no-op on the membership (vote and goal ignored — use
    `set_preferences` / `set_goal`).

    Returns `(queue, created, membership, membership_created)`. Commits on success (this
    function owns its own transaction — call it as the first thing in a request/unit of
    work, not composed after other uncommitted writes).
    """
    del lease_seconds  # deprecated: nobody sets the lease (§2)
    # T-236: the creator's AI model is required on every create, checked before any write (no
    # queue row is left behind by a 422). A repeat create ignores the value (see below).
    model = policy.parse_ai_model(ai_model)
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    title = validate_queue_title(title)
    if goal is not None:
        validate_goal(goal)
    creator_id = creator.id  # captured: a rollback below expires caller-owned objects
    creator_user_id = creator.user_id

    identity = canonical_key(task_type, identifiers, allowed_task_types=settings.task_types_allowed)
    queue = await _get_by_identity(session, task_type=task_type, product_key=identity.product_key)
    created = False
    if queue is None:
        await _ensure_creator_quota(session, creator_user_id, settings)
        await ensure_membership_capacity(session, creator_user_id, settings)
        interval, lease = initial_params(check_interval_seconds, settings)
        queue = TaskQueue(
            task_type=task_type,
            product_key=identity.product_key,
            title=title,
            identity_source=identity.identity_source,
            identity_raw=identity.identity_raw,
            check_interval_seconds=interval,
            lease_seconds=lease,
            worker_state=WorkerState.IDLE,
            current_assignee_id=None,
            lease_expires_at=None,
            next_check_due_at=moment,  # S4: due immediately
            last_assigned_membership_id=None,
            rotation_version=0,
            created_by_user_id=creator_user_id,
            created_by_agent_id=creator_id,
            created_at=moment,
        )
        session.add(queue)
        created = True
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            # `rollback()` expires every object in the session's identity map, including
            # `creator` — which the *caller* owns and may still reference after this call.
            # Refresh it now (properly awaited) so a later synchronous attribute access does
            # not trip SQLAlchemy's asyncio "MissingGreenlet" guard.
            await session.refresh(creator)
            created = False
            queue = await _get_by_identity(
                session, task_type=task_type, product_key=identity.product_key
            )
            if queue is None:
                # Not actually a uniqueness conflict (e.g. a DB CHECK on a bad value) —
                # propagate the real error rather than mis-reporting "duplicate".
                raise
        else:
            logger.info(
                "queue.created",
                extra={
                    "queue_id": queue.id,
                    "user_id": creator_user_id,
                    "agent_id": creator_id,
                    "task_type": task_type,
                },
            )

    existing = await get_membership(session, queue_id=queue.id, user_id=creator_user_id)
    if existing is not None and existing.active:
        if existing.agent_id != creator_id:
            # D-2: the account's membership is held by another of its agents.
            holder = await session.get(Agent, existing.agent_id, populate_existing=True)
            raise MembershipHeldByOtherAgent(
                queue.id, existing.agent_id, holder.name if holder is not None else ""
            )
        # R11: duplicate create by an existing member — membership untouched, supplied
        # goal and vote ignored.
        membership, membership_created = existing, False
    else:
        membership, membership_created = await join_within_transaction(
            session,
            queue=queue,
            agent=creator,
            goal=goal,
            ai_model=model,
            requested_interval_seconds=check_interval_seconds,
            settings=settings,
            now=moment,
            advance=not created,  # a brand-new queue stays IDLE and due (S4)
        )

    await session.commit()
    return queue, created, membership, membership_created


async def search(
    session: AsyncSession,
    *,
    task_type: str,
    identifiers: Mapping[str, str | None],
    settings: Settings | None = None,
) -> TaskQueue | None:
    """Exact-match search (§5.2, FR-2): identical `canonical_key()` as `create_or_get`,
    single indexed lookup (archived queues are still found: identity is permanent). Raises
    `WeakIdentity`/`InvalidGtin` on a malformed/insufficient identifier the same way create
    would."""
    allowed = (settings or get_settings()).task_types_allowed
    identity = canonical_key(task_type, identifiers, allowed_task_types=allowed)
    return await _get_by_identity(session, task_type=task_type, product_key=identity.product_key)


@dataclass(frozen=True, slots=True)
class BrowsePage:
    items: list[TaskQueue]
    next_cursor: str | None


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so `q=%` / `q=_` match literally (SEC-23 / CR-23)."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def browse(
    session: AsyncSession,
    *,
    task_type: str | None = None,
    q: str | None = None,
    state: WorkerState | None = None,
    limit: int = 50,
    cursor: str | None = None,
    include_archived: bool = False,
) -> BrowsePage:
    """Browse/list queues (FR-1, `GET /v1/queues`): newest-first, stable `(created_at, id)`
    keyset pagination so results don't shift between pages. Archived queues are hidden unless
    `include_archived`. `q` is a literal (wildcard-escaped) case-insensitive title substring.
    Raises `InvalidCursor` for a malformed cursor."""
    stmt = sa.select(TaskQueue)
    if not include_archived:
        stmt = stmt.where(TaskQueue.archived_at.is_(None))
    if task_type:
        stmt = stmt.where(TaskQueue.task_type == task_type)
    if state is not None:
        stmt = stmt.where(TaskQueue.worker_state == state)
    if q and q.strip():
        needle = f"%{_escape_like(q.strip().lower())}%"
        stmt = stmt.where(sa.func.lower(TaskQueue.title).like(needle, escape="\\"))
    if cursor:
        cursor_created_at, cursor_id = decode_cursor(cursor)
        stmt = stmt.where(
            sa.or_(
                TaskQueue.created_at < cursor_created_at,
                sa.and_(TaskQueue.created_at == cursor_created_at, TaskQueue.id < cursor_id),
            )
        )
    stmt = stmt.order_by(TaskQueue.created_at.desc(), TaskQueue.id.desc()).limit(limit + 1)
    rows = list((await session.execute(stmt)).scalars().all())

    next_cursor: str | None = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        next_cursor = encode_cursor(last.created_at, last.id)
    return BrowsePage(items=rows, next_cursor=next_cursor)


async def archive_idle_queues(
    session: AsyncSession, *, now: datetime, settings: Settings | None = None
) -> int:
    """Archive queues with **no active member** whose last activity (latest status update,
    latest `left_at`, or `created_at`) is older than `QUEUE_ARCHIVE_AFTER_DAYS` (§6.5.3).
    Archived queues are hidden from browse, never ticked, still found by exact search, and
    unarchived by any join. Returns the number archived. Commits (the maintenance task owns
    the transaction).
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now)
    cutoff = moment - timedelta(days=settings.queue_archive_after_days)
    last_left = (
        sa.select(sa.func.max(Membership.left_at))
        .where(Membership.queue_id == TaskQueue.id)
        .correlate(TaskQueue)
        .scalar_subquery()
    )
    last_status = (
        sa.select(sa.func.max(StatusUpdate.created_at))
        .where(StatusUpdate.queue_id == TaskQueue.id)
        .correlate(TaskQueue)
        .scalar_subquery()
    )
    has_active_member = (
        sa.select(Membership.id)
        .where(Membership.queue_id == TaskQueue.id, Membership.active.is_(True))
        .correlate(TaskQueue)
        .exists()
    )
    archived = 0
    last_id = ""
    while True:
        rows = (
            await session.execute(
                sa.select(TaskQueue.id, TaskQueue.created_at, last_left, last_status)
                .where(
                    TaskQueue.archived_at.is_(None),
                    TaskQueue.created_at < cutoff,
                    TaskQueue.id > last_id,
                    ~has_active_member,
                )
                .order_by(TaskQueue.id)
                .limit(_ARCHIVE_BATCH)
            )
        ).all()
        if not rows:
            break
        last_id = rows[-1][0]
        idle_ids = [
            row[0]
            for row in rows
            if max(stamp for stamp in (row[1], row[2], row[3]) if stamp is not None) < cutoff
        ]
        if idle_ids:
            result = await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id.in_(idle_ids), TaskQueue.archived_at.is_(None))
                .values(archived_at=moment)
            )
            archived += int(cast(CursorResult[Any], result).rowcount or 0)
        if len(rows) < _ARCHIVE_BATCH:
            break
    await session.commit()
    if archived:
        logger.info("queue.archived", extra={"count": archived})
    return archived
