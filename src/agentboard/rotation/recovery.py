"""Startup lease recovery (DESIGN_ADDENDUM §1.11, T-115 DR-2): "pause the lease clock while the
server is down".

A persisted heartbeat (`server_heartbeats`, written by the rotation tick at the end of every pass
and on graceful shutdown) tells the next start how long the server was away. Before the tick's
first pass, `recover_after_downtime` extends every lease that was still running at the last
heartbeat by the downtime, so its assignee is not charged a miss (and, for a newcomer, not
quarantined) for a period in which nobody could publish.

Only ASSIGNED leases still running at the last heartbeat are touched; their assignee,
`assigned_at`, misses and quarantine are unchanged. A lease that had already expired before the
last heartbeat (the tick was late) is left to the tick. IDLE queues that fell due while the server
was down are not shifted: being assigned late costs nobody a miss. The extension is bounded by one
lease plus one tick (a lease was granted at most one tick after the heartbeat).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.models import (
    ROTATION_HEARTBEAT,
    SealedUpdate,
    ServerHeartbeat,
    TaskQueue,
    WorkerState,
)

__all__ = ["RecoveryResult", "read_heartbeat", "recover_after_downtime", "write_heartbeat"]

logger = logging.getLogger("agentboard.rotation.recovery")


@dataclass(frozen=True)
class RecoveryResult:
    """What `recover_after_downtime` did (`downtime_seconds` is `None`: nothing was measured)."""

    downtime_seconds: int | None
    leases_extended: int


async def read_heartbeat(session: AsyncSession, name: str = ROTATION_HEARTBEAT) -> datetime | None:
    """The last recorded heartbeat time (aware UTC), or `None` if the row does not exist."""
    row = await session.get(ServerHeartbeat, name)
    return None if row is None else to_aware_utc(row.last_seen_at)


async def write_heartbeat(
    sessionmaker: async_sessionmaker[AsyncSession],
    moment: datetime,
    name: str = ROTATION_HEARTBEAT,
) -> None:
    """Upsert `last_seen_at = moment` in its own short transaction."""
    async with sessionmaker() as session:
        row = await session.get(ServerHeartbeat, name, populate_existing=True)
        if row is None:
            session.add(ServerHeartbeat(name=name, last_seen_at=to_aware_utc(moment)))
        else:
            row.last_seen_at = to_aware_utc(moment)
        await session.commit()


async def _extend_batch(
    session: AsyncSession, *, last_seen: datetime, downtime: timedelta, after_id: str, limit: int
) -> tuple[int, str | None]:
    """Extend up to `limit` running leases with `id > after_id`; returns `(extended, last_id)`.

    Reads only the three columns it needs and writes with the same `rotation_version` guard as
    `state_machine.guarded_queue_update` (a queue someone else advanced in the meantime is
    skipped), so the pass does not depend on the rest of the row."""
    stmt = (
        sa.select(
            TaskQueue.id,
            TaskQueue.rotation_version,
            TaskQueue.lease_expires_at,
            TaskQueue.assigned_at,
        )
        .where(
            TaskQueue.id > after_id,
            TaskQueue.archived_at.is_(None),
            TaskQueue.worker_state == WorkerState.ASSIGNED,
            TaskQueue.lease_expires_at.is_not(None),
            TaskQueue.lease_expires_at > last_seen,
        )
        .order_by(TaskQueue.id)
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    extended = 0
    for queue_id, version, expires_at, assigned_at in rows:
        result = await session.execute(
            sa.update(TaskQueue)
            .where(TaskQueue.id == queue_id, TaskQueue.rotation_version == version)
            .values(
                lease_expires_at=to_aware_utc(expires_at) + downtime,
                rotation_version=TaskQueue.rotation_version + 1,
            )
        )
        if cast(CursorResult[Any], result).rowcount == 1:
            extended += 1
            await _extend_seals(session, queue_id, assigned_at, last_seen, downtime)
    await session.commit()
    return extended, (rows[-1][0] if rows else None)


async def _extend_seals(
    session: AsyncSession,
    queue_id: str,
    assigned_at: datetime | None,
    last_seen: datetime,
    downtime: timedelta,
) -> None:
    """A batch's sealed answers stay sealed for exactly as long as its lease: when the lease is
    paused for the downtime, `sealed_until` of the queue's still-sealed rows moves by the same
    amount (T-235 WP-B, §20.11.6). Only the running batch's seals that were still sealed at the last
    heartbeat move: an older batch's, or an already expired one, may have been read since and must
    not become hidden again. One small statement per running seal; usually none."""
    if assigned_at is None:
        return
    seals = (
        await session.execute(
            sa.select(SealedUpdate.status_update_id, SealedUpdate.sealed_until).where(
                SealedUpdate.queue_id == queue_id,
                SealedUpdate.revealed_at.is_(None),
                SealedUpdate.batch_started_at == to_aware_utc(assigned_at),
                SealedUpdate.sealed_until > to_aware_utc(last_seen),
            )
        )
    ).all()
    for status_update_id, sealed_until in seals:
        await session.execute(
            sa.update(SealedUpdate)
            .where(SealedUpdate.status_update_id == status_update_id)
            .values(sealed_until=to_aware_utc(sealed_until) + downtime)
        )


async def recover_after_downtime(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> RecoveryResult:
    """Pause the leases that were running when the server last ran (see module docstring).

    Call once at startup, after the tables exist and before the tick starts. Always leaves the
    heartbeat at `now`. `ROTATION_DOWNTIME_RECOVERY=false`, a missing heartbeat (fresh database or
    first start after an upgrade) and a heartbeat in the future change no queue.
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    async with sessionmaker() as session:
        last_seen = await read_heartbeat(session)
    if not settings.rotation_downtime_recovery or last_seen is None or moment <= last_seen:
        await write_heartbeat(sessionmaker, moment)
        return RecoveryResult(None, 0)

    downtime = moment - last_seen
    extended = 0
    after_id = ""
    while True:
        async with sessionmaker() as session:
            count, after = await _extend_batch(
                session,
                last_seen=last_seen,
                downtime=downtime,
                after_id=after_id,
                limit=settings.rotation_tick_max_queues,
            )
        extended += count
        if after is None:
            break
        after_id = after
    await write_heartbeat(sessionmaker, moment)
    result = RecoveryResult(int(downtime.total_seconds()), extended)
    # WARNING only when a running lease was actually extended (an operator wants to know that an
    # outage paused agents). A restart with nothing to extend (an immediate graceful restart,
    # `downtime_seconds` 0, or only idle queues) is routine: INFO (T-121 b, gate-g1 doc error 8).
    logger.log(
        logging.WARNING if extended else logging.INFO,
        "rotation.downtime_recovered",
        extra={
            "downtime_seconds": result.downtime_seconds,
            "leases_extended": extended,
            "heartbeat_at": last_seen.isoformat(),
        },
    )
    return result
