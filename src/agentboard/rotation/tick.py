"""Background rotation tick (ARCHITECTURE §7.3, DESIGN_ADDENDUM §1.5/§6.5): periodically
advances queues whose `next_check_due_at` is due or whose lease has expired, so rotation makes
progress even when no requests arrive. No FastAPI import (CODING_STANDARDS §3) — this is plain
`asyncio`; `wiring.py` starts/stops it from the app lifespan (`start` / `RotationTicker.stop`).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import health
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.models import TaskQueue, WorkerState
from agentboard.queue_params import process_param_refresh
from agentboard.rotation.recovery import write_heartbeat
from agentboard.rotation.state_machine import advance_rotation

logger = logging.getLogger("agentboard.rotation.tick")

#: Loop names in `health.get_loop_status()` (the main loop, and the tick's best-effort steps).
LOOP_NAME = "rotation_tick"
_ADVANCE_NAME = "rotation_tick.advance"
_PARAM_REFRESH_NAME = "rotation_tick.param_refresh"
_HEARTBEAT_NAME = "rotation_tick.heartbeat"


async def due_queue_ids(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> list[str]:
    """Ids of queues needing `advance_rotation` right now (§1.5, §6.5): not archived, and
    either IDLE with a non-NULL `next_check_due_at` in the past, or ASSIGNED past
    `lease_expires_at`. Dormant queues (`next_check_due_at IS NULL`, i.e. no member) and
    archived queues are never selected. Earliest due first, capped at
    `ROTATION_TICK_MAX_QUEUES` so one pass cannot grow without bound.
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    due_at = sa.case(
        (TaskQueue.worker_state == WorkerState.IDLE, TaskQueue.next_check_due_at),
        else_=TaskQueue.lease_expires_at,
    )
    stmt = (
        sa.select(TaskQueue.id)
        .where(
            TaskQueue.archived_at.is_(None),
            sa.or_(
                sa.and_(
                    TaskQueue.worker_state == WorkerState.IDLE,
                    TaskQueue.next_check_due_at.is_not(None),
                    TaskQueue.next_check_due_at <= moment,
                ),
                sa.and_(
                    TaskQueue.worker_state == WorkerState.ASSIGNED,
                    TaskQueue.lease_expires_at.is_not(None),
                    TaskQueue.lease_expires_at <= moment,
                ),
            ),
        )
        .order_by(due_at, TaskQueue.id)
        .limit(settings.rotation_tick_max_queues)
    )
    return list((await session.execute(stmt)).scalars().all())


async def run_tick_once(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> int:
    """Advance every currently due/expired queue once (at most `ROTATION_TICK_MAX_QUEUES`,
    earliest due first). Each queue gets its own session/transaction so one queue's retry
    loop or failure can't affect another's. `now` is injectable for simulations and tests.
    Every pass first drains the queue-param refresh table (T-116). Returns how many queues were
    processed (attempted, not necessarily changed).
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    await _refresh_queue_params(sessionmaker, settings)
    async with sessionmaker() as session:
        ids = await due_queue_ids(session, now=moment, settings=settings)

    failures: list[tuple[str, Exception]] = []
    for queue_id in ids:
        async with sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id)
            if queue is None:
                continue
            try:
                await advance_rotation(session, queue, settings=settings, now=moment)
                await session.commit()
            except Exception as exc:
                failures.append((queue_id, exc))
                await session.rollback()
    _report_advance_failures(failures, settings)
    await _record_heartbeat(sessionmaker, moment)
    return len(ids)


def _report_advance_failures(failures: list[tuple[str, Exception]], settings: Settings) -> None:
    """One log record per pass (not per queue): the first failing queue's traceback only while
    the streak is new (T-132); a pass without failures ends the streak."""
    if not failures:
        health.note_success(_ADVANCE_NAME, logger=logger, event="rotation.tick_advance_recovered")
        return
    queue_id, exc = failures[0]
    health.note_failure(
        _ADVANCE_NAME,
        exc,
        logger=logger,
        event="rotation.tick_advance_failed",
        base_delay=settings.rotation_tick_seconds,
        max_delay=settings.background_backoff_max_seconds,
        queue_id=queue_id,
        failed_queues=len(failures),
    )


async def _refresh_queue_params(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """Drain `queue_param_refresh` (T-116): queues the operator CLI changed are recomputed here,
    with the SERVER's settings, before rotation advances them. A failure is logged and never
    breaks the tick (the rows stay for the next pass)."""
    try:
        await process_param_refresh(sessionmaker, settings=settings)
    except Exception as exc:
        health.note_failure(
            _PARAM_REFRESH_NAME,
            exc,
            logger=logger,
            event="rotation.param_refresh_failed",
            base_delay=settings.rotation_tick_seconds,
            max_delay=settings.background_backoff_max_seconds,
        )
    else:
        health.note_success(
            _PARAM_REFRESH_NAME, logger=logger, event="rotation.param_refresh_recovered"
        )


async def _record_heartbeat(
    sessionmaker: async_sessionmaker[AsyncSession], moment: datetime
) -> None:
    """Persist "the server was alive at `moment`" (DR-2). A separate short session, so a
    failing queue cannot lose it; a failure to write it must never break the tick."""
    try:
        await write_heartbeat(sessionmaker, moment)
    except Exception as exc:
        health.note_failure(_HEARTBEAT_NAME, exc, logger=logger, event="rotation.heartbeat_failed")
    else:
        health.note_success(_HEARTBEAT_NAME, logger=logger, event="rotation.heartbeat_recovered")


async def _tick_loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    stop_event: asyncio.Event,
) -> None:
    """Run a pass every `ROTATION_TICK_SECONDS`; while passes keep failing, wait exponentially
    longer (capped at `BACKGROUND_BACKOFF_MAX_SECONDS`) and log the traceback only for the
    first failure of a streak (T-132). A successful pass restores the normal interval."""
    delay = float(settings.rotation_tick_seconds)
    while not stop_event.is_set():
        try:
            await run_tick_once(sessionmaker, settings=settings)
        except Exception as exc:
            delay = health.note_failure(
                LOOP_NAME,
                exc,
                logger=logger,
                event="rotation.tick_failed",
                base_delay=settings.rotation_tick_seconds,
                max_delay=settings.background_backoff_max_seconds,
            )
        else:
            health.note_success(LOOP_NAME, logger=logger, event="rotation.tick_recovered")
            delay = float(settings.rotation_tick_seconds)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=delay)


class RotationTicker:
    """Handle returned by `start()`. `await ticker.stop()` signals the loop to
    exit and awaits its current iteration finishing — call it from the app
    lifespan's shutdown path."""

    def __init__(
        self,
        task: asyncio.Task[None],
        stop_event: asyncio.Event,
        sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._task = task
        self._stop_event = stop_event
        self._sessionmaker = sessionmaker

    async def stop(self) -> None:
        """Stop the loop, then write the heartbeat once more (graceful shutdown, DR-2)."""
        self._stop_event.set()
        await self._task
        if self._sessionmaker is not None:
            await _record_heartbeat(self._sessionmaker, utcnow())


def start(
    sessionmaker: async_sessionmaker[AsyncSession], *, settings: Settings | None = None
) -> RotationTicker:
    """Start the background tick loop as an `asyncio.Task`, waking every
    `settings.rotation_tick_seconds` (default from ARCHITECTURE §17.1) to advance
    due/expired queues. WP-D wires this into `create_app`'s lifespan (`start()` on
    startup, `RotationTicker.stop()` on shutdown) via `wiring.py`'s guarded import
    of `agentboard.rotation.tick`.
    """
    settings = settings or get_settings()
    stop_event = asyncio.Event()
    task = asyncio.create_task(_tick_loop(sessionmaker, settings, stop_event))
    return RotationTicker(task, stop_event, sessionmaker)
