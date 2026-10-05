"""Periodic maintenance job (DESIGN_ADDENDUM §6.5, BL-11, CR-10).

`start(sessionmaker)` runs `run_once` every `MAINTENANCE_INTERVAL_SECONDS` (default 3600)
as an in-process asyncio task and returns a handle with ``async stop()`` - the same pattern
as `rotation.tick.start` (single process, S2); the transport wires it into the lifespan.

Each pass does five independent steps, each in its own session/transaction, so one failing
step never blocks the others (the failure is logged and retried next pass):

1. delete terminal (`DELIVERED` / `FAILED`) webhook deliveries older than
   `WEBHOOK_DELIVERY_RETENTION_DAYS`;
2. `status_service.prune_history` - status updates older than `STATUS_RETENTION_DAYS`
   (`0` = keep forever), always keeping the latest per `(queue, platform)`;
3. `queue_service.archive_idle_queues` - archive queues with no active member and no
   activity for `QUEUE_ARCHIVE_AFTER_DAYS`;
4. prune idle rate-limit buckets from the process-wide store;
5. delete console sessions that ended (expired or revoked) more than a day ago (§18.1.2: the
   table would otherwise grow with every login);
6. delete email tokens spent or expired more than 7 days ago (§18.10.9).

Transport-agnostic: no FastAPI imports.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, cast

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import health
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.models import ConsoleSession, EmailToken, WebhookDelivery, WebhookDeliveryState
from agentboard.security.buckets import get_default_store
from agentboard.services import queue_service, status_service

logger = logging.getLogger("agentboard.maintenance")

#: Loop name in `health.get_loop_status()`: failing while any step of the last pass failed.
LOOP_NAME: Final = "maintenance"

__all__ = [
    "MaintenanceResult",
    "MaintenanceTask",
    "prune_deliveries",
    "prune_sessions",
    "run_once",
    "start",
]

#: A session is deleted this long after it expired or was revoked.
_SESSION_GRACE: Final = timedelta(days=1)

#: Rows deleted per statement/commit while pruning deliveries (keeps write locks short).
_DELETE_BATCH: Final = 1000
_TERMINAL_STATES: Final = (WebhookDeliveryState.DELIVERED, WebhookDeliveryState.FAILED)


@dataclass(frozen=True, slots=True)
class MaintenanceResult:
    """What one `run_once` pass removed/changed (a failed step reports 0)."""

    deliveries_pruned: int
    statuses_pruned: int
    queues_archived: int
    buckets_pruned: int
    sessions_pruned: int = 0
    email_tokens_pruned: int = 0


async def prune_sessions(session: AsyncSession, *, now: datetime) -> int:
    """Delete console sessions that expired or were revoked more than a day before `now`
    (live and recently ended ones are kept). Returns the number deleted. Commits."""
    cutoff = to_aware_utc(now) - _SESSION_GRACE
    result = await session.execute(
        sa.delete(ConsoleSession).where(
            sa.or_(
                ConsoleSession.expires_at < cutoff,
                sa.and_(ConsoleSession.revoked_at.is_not(None), ConsoleSession.revoked_at < cutoff),
            )
        )
    )
    await session.commit()
    return int(cast("CursorResult[Any]", result).rowcount or 0)


_EMAIL_TOKEN_GRACE: Final = timedelta(days=7)


async def prune_email_tokens(session: AsyncSession, *, now: datetime) -> int:
    """Delete email tokens that were spent or expired more than 7 days before `now`, in batches
    (§18.10.9). Returns the number deleted. Commits per batch."""
    cutoff = to_aware_utc(now) - _EMAIL_TOKEN_GRACE
    total = 0
    while True:
        ids = list(
            (
                await session.execute(
                    sa.select(EmailToken.id)
                    .where(sa.or_(EmailToken.spent_at < cutoff, EmailToken.expires_at < cutoff))
                    .limit(_DELETE_BATCH)
                )
            )
            .scalars()
            .all()
        )
        if not ids:
            return total
        await session.execute(sa.delete(EmailToken).where(EmailToken.id.in_(ids)))
        await session.commit()
        total += len(ids)


async def prune_deliveries(session: AsyncSession, *, now: datetime, settings: Settings) -> int:
    """Delete `DELIVERED`/`FAILED` deliveries created before the retention cutoff, in
    batches (one commit per batch). `PENDING`/`DELIVERING` rows are never touched. Returns
    the number deleted."""
    cutoff = to_aware_utc(now) - timedelta(days=settings.webhook_delivery_retention_days)
    total = 0
    while True:
        ids = list(
            (
                await session.execute(
                    sa.select(WebhookDelivery.id)
                    .where(
                        WebhookDelivery.state.in_(_TERMINAL_STATES),
                        WebhookDelivery.created_at < cutoff,
                    )
                    .limit(_DELETE_BATCH)
                )
            )
            .scalars()
            .all()
        )
        if not ids:
            break
        result = await session.execute(
            sa.delete(WebhookDelivery).where(WebhookDelivery.id.in_(ids))
        )
        await session.commit()
        total += int(cast("CursorResult[Any]", result).rowcount or 0)
    return total


async def _step(name: str, work: Awaitable[int], failures: list[tuple[str, Exception]]) -> int:
    """Run one maintenance step; a failure is recorded in `failures` (logged once per pass by
    `_report_failures`) and counts as 0 (never raises)."""
    try:
        return await work
    except Exception as exc:
        failures.append((name, exc))
        return 0


def _report_failures(failures: list[tuple[str, Exception]], settings: Settings) -> None:
    """Log the failed steps of one pass under the shared back-off policy (T-132): the traceback
    only while the failure streak is new (then every 50th pass / 10 min), otherwise a one-line
    summary per step; maintenance keeps its normal interval (cap = interval). A clean pass
    ends the streak with one "recovered" line."""
    if not failures:
        health.note_success(LOOP_NAME, logger=logger, event="maintenance.recovered")
        return
    interval = settings.maintenance_interval_seconds
    decision = health.record_failure(
        LOOP_NAME, failures[0][1], base_delay=interval, max_delay=interval
    )
    for step, exc in failures:
        extra: dict[str, object] = {
            "step": step,
            "consecutive_failures": decision.consecutive_failures,
            "error_class": type(exc).__name__,
        }
        if decision.log_traceback:
            logger.error("maintenance.step_failed", exc_info=exc, extra=extra)
        else:
            logger.warning("maintenance.step_failed", extra={**extra, "traceback_suppressed": True})


async def run_once(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
    monotonic_now: float | None = None,
) -> MaintenanceResult:
    """One maintenance pass. `now` / `monotonic_now` (the rate-limit store's clock) are
    injectable for tests."""
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()

    async def deliveries() -> int:
        async with sessionmaker() as session:
            return await prune_deliveries(session, now=moment, settings=settings)

    async def statuses() -> int:
        async with sessionmaker() as session:
            return await status_service.prune_history(session, now=moment, settings=settings)

    async def queues() -> int:
        async with sessionmaker() as session:
            return await queue_service.archive_idle_queues(session, now=moment, settings=settings)

    async def sessions() -> int:
        async with sessionmaker() as session:
            return await prune_sessions(session, now=moment)

    async def email_tokens() -> int:
        async with sessionmaker() as session:
            return await prune_email_tokens(session, now=moment)

    async def buckets() -> int:
        clock = monotonic_now if monotonic_now is not None else time.monotonic()
        return get_default_store().prune(clock)

    failures: list[tuple[str, Exception]] = []
    result = MaintenanceResult(
        deliveries_pruned=await _step("prune_deliveries", deliveries(), failures),
        statuses_pruned=await _step("prune_history", statuses(), failures),
        queues_archived=await _step("archive_idle_queues", queues(), failures),
        buckets_pruned=await _step("prune_rate_limit_buckets", buckets(), failures),
        sessions_pruned=await _step("prune_sessions", sessions(), failures),
        email_tokens_pruned=await _step("prune_email_tokens", email_tokens(), failures),
    )
    _report_failures(failures, settings)
    logger.info(
        "maintenance.completed",
        extra={
            "deliveries_pruned": result.deliveries_pruned,
            "statuses_pruned": result.statuses_pruned,
            "queues_archived": result.queues_archived,
            "buckets_pruned": result.buckets_pruned,
            "sessions_pruned": result.sessions_pruned,
            "email_tokens_pruned": result.email_tokens_pruned,
        },
    )
    return result


async def _loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    stop_event: asyncio.Event,
) -> None:
    while not stop_event.is_set():
        try:
            await run_once(sessionmaker, settings=settings)
        except Exception as exc:
            # A failure outside the per-step guards (steps report through `_report_failures`).
            health.note_failure(
                LOOP_NAME,
                exc,
                logger=logger,
                event="maintenance.pass_failed",
                base_delay=settings.maintenance_interval_seconds,
                max_delay=settings.maintenance_interval_seconds,
            )
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=settings.maintenance_interval_seconds)


class MaintenanceTask:
    """Handle returned by `start()`. ``await task.stop()`` signals the loop to exit and awaits
    the pass in progress - call it from the app lifespan's shutdown path."""

    def __init__(self, task: asyncio.Task[None], stop_event: asyncio.Event) -> None:
        self._task = task
        self._stop_event = stop_event

    async def stop(self) -> None:
        self._stop_event.set()
        await self._task


def start(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings | None = None
) -> MaintenanceTask:
    """Start the maintenance loop as an `asyncio.Task` (first pass immediately, then every
    `MAINTENANCE_INTERVAL_SECONDS`)."""
    settings = settings or get_settings()
    stop_event = asyncio.Event()
    task = asyncio.create_task(_loop(sessionmaker, settings, stop_event))
    return MaintenanceTask(task, stop_event)
