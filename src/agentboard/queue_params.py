"""Queue parameter governance (DESIGN_ADDENDUM §2; closes BL-2 / SEC-5 / CR-4; T-116 DR-3).

`task_queues.check_interval_seconds` and `lease_seconds` hold the **effective** values,
derived from the active members' votes and the server's settings and recomputed (a plain UPDATE,
not the rotation guard) on every join, rejoin, leave, preference change, deactivation and
auto-leave, in the caller's transaction. Nobody sets the lease: it is derived from the interval.
A single member — a squatting creator included — is one vote, and the median makes one vote
unable to move the interval.

**The server's current settings are the single source** (T-116). The stored values are a cache of
`f(votes, server settings)`, kept correct three ways:

* in-process membership events recompute the queue they touch (the server's own settings);
* at server startup `recompute_all_queue_params` recomputes every non-archived queue, so a
  restart with changed `QUEUE_*` settings takes effect on every queue at once;
* a process that is not the server (the operator CLI) never computes: it calls
  `enqueue_param_refresh`, and the rotation tick's `process_param_refresh` recomputes those
  queues with the server's settings.

The rule itself (`policy.effective_params`) is shared with the pure-rule tests; here the median
is found in SQL (count + `ORDER BY ... LIMIT 1 OFFSET`) so the cost of a join does not grow with
a Sybil crowd's Python-side work. This module is neutral (it imports only `policy`, `config` and
`models`) so that `rotation` and `services` can both use it without an import cycle.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import policy
from agentboard.config import Settings, get_settings
from agentboard.db import utcnow
from agentboard.models import Membership, QueueParamRefresh, TaskQueue

__all__ = [
    "RecomputeResult",
    "enqueue_param_refresh",
    "initial_params",
    "process_param_refresh",
    "recompute_all_queue_params",
    "recompute_effective_params",
]

logger = logging.getLogger("agentboard.queue_params")


def initial_params(requested_interval_seconds: int | None, settings: Settings) -> tuple[int, int]:
    """`(interval, lease)` for a brand-new queue with one member casting this vote."""
    return policy.effective_params(
        [policy.clamp_requested_interval(requested_interval_seconds, settings)], settings
    )


async def _lower_median_vote(
    session: AsyncSession, queue_id: str, settings: Settings
) -> int | None:
    """Lower median of the active members' votes (`NULL` counts as the default), or `None`
    when the queue has no active member."""
    vote = sa.func.coalesce(
        Membership.requested_interval_seconds, settings.default_check_interval_seconds
    )
    active = (Membership.queue_id == queue_id, Membership.active.is_(True))
    count = int(
        (
            await session.execute(sa.select(sa.func.count()).select_from(Membership).where(*active))
        ).scalar_one()
    )
    if count == 0:
        return None
    return int(
        (
            await session.execute(
                sa.select(vote).where(*active).order_by(vote).limit(1).offset((count - 1) // 2)
            )
        ).scalar_one()
    )


async def recompute_effective_params(
    session: AsyncSession, queue_id: str, *, settings: Settings | None = None
) -> tuple[int, int] | None:
    """Recompute and store the queue's effective `(interval, lease)` from its active
    members' votes (§2). Returns the new values, or `None` (queue left unchanged) when it has
    no active member. Does not commit; a new interval takes effect at the next publish and a
    new lease at the next assignment (`next_check_due_at` is always server-computed).
    """
    settings = settings or get_settings()
    median = await _lower_median_vote(session, queue_id, settings)
    if median is None:
        return None
    interval, lease = policy.effective_params([median], settings)
    result = await session.execute(
        sa.update(TaskQueue)
        .where(
            TaskQueue.id == queue_id,
            sa.or_(
                TaskQueue.check_interval_seconds != interval,
                TaskQueue.lease_seconds != lease,
            ),
        )
        .values(check_interval_seconds=interval, lease_seconds=lease)
        .execution_options(synchronize_session="fetch")
    )
    if cast(CursorResult[Any], result).rowcount:
        logger.info(
            "queue.params_changed",
            extra={
                "queue_id": queue_id,
                "check_interval_seconds": interval,
                "lease_seconds": lease,
            },
        )
    return interval, lease


@dataclass(frozen=True)
class RecomputeResult:
    """What a batch recompute did: queues looked at and queues whose stored values changed."""

    queues: int
    changed: int


async def recompute_all_queue_params(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    batch_size: int | None = None,
) -> RecomputeResult:
    """Recompute every non-archived queue's effective interval/lease with `settings` (the
    server's current settings). Called once at startup (`wiring.lifespan`, after the DR-2 lease
    recovery, before the tick). Batched: one short transaction per `batch_size` queues (default
    `ROTATION_TICK_MAX_QUEUES`), keyset-paged by id. Idempotent; queues without an active member
    keep their stored values. Lease *deadlines* already running are not touched: a changed lease
    applies to the next assignment and a changed interval to the next publish.
    """
    settings = settings or get_settings()
    limit = batch_size or settings.rotation_tick_max_queues
    seen = changed = 0
    after_id = ""
    while True:
        async with sessionmaker() as session:
            rows = (
                await session.execute(
                    sa.select(
                        TaskQueue.id, TaskQueue.check_interval_seconds, TaskQueue.lease_seconds
                    )
                    .where(TaskQueue.id > after_id, TaskQueue.archived_at.is_(None))
                    .order_by(TaskQueue.id)
                    .limit(limit)
                )
            ).all()
            for queue_id, interval, lease in rows:
                new = await recompute_effective_params(session, queue_id, settings=settings)
                changed += int(new is not None and new != (interval, lease))
            await session.commit()
        seen += len(rows)
        if len(rows) < limit:
            break
        after_id = rows[-1][0]
    return RecomputeResult(queues=seen, changed=changed)


async def enqueue_param_refresh(session: AsyncSession, queue_ids: Iterable[str]) -> None:
    """Ask the server to recompute these queues' effective params (used by a process that must
    not compute them itself: the operator CLI). Idempotent: one row per queue; a repeat request
    refreshes `requested_at`. Does not commit."""
    moment = utcnow()
    for queue_id in sorted(set(queue_ids)):
        touched = await session.execute(
            sa.update(QueueParamRefresh)
            .where(QueueParamRefresh.queue_id == queue_id)
            .values(requested_at=moment)
        )
        if cast(CursorResult[Any], touched).rowcount:
            continue
        try:
            async with session.begin_nested():
                session.add(QueueParamRefresh(queue_id=queue_id, requested_at=moment))
        except IntegrityError:  # a concurrent enqueue inserted first: the request is recorded
            continue


async def process_param_refresh(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    limit: int | None = None,
) -> int:
    """Drain `queue_param_refresh`: recompute each listed queue with the server's `settings` and
    delete its row (only if it was not re-requested meanwhile). Each queue has its own
    transaction, so one failure is logged and left for the next pass. Returns the rows drained.
    Called at the start of every rotation tick pass (`rotation.tick.run_tick_once`)."""
    settings = settings or get_settings()
    async with sessionmaker() as session:
        pending = (
            await session.execute(
                sa.select(QueueParamRefresh.queue_id, QueueParamRefresh.requested_at)
                .order_by(QueueParamRefresh.requested_at, QueueParamRefresh.queue_id)
                .limit(limit or settings.rotation_tick_max_queues)
            )
        ).all()
    drained = 0
    for queue_id, requested_at in pending:
        async with sessionmaker() as session:
            try:
                await recompute_effective_params(session, queue_id, settings=settings)
                deleted = await session.execute(
                    sa.delete(QueueParamRefresh).where(
                        QueueParamRefresh.queue_id == queue_id,
                        QueueParamRefresh.requested_at == requested_at,
                    )
                )
                await session.commit()
                drained += cast(CursorResult[Any], deleted).rowcount
            except Exception:
                logger.exception("queue.param_refresh_failed", extra={"queue_id": queue_id})
                await session.rollback()
    return drained
