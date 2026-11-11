"""The sole production writer for the serialized event tail."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.models import Event

_EVENT_TAIL_LOCK_ID = 7_312_409_128_112_337_041


@dataclass(frozen=True, slots=True)
class EventDraft:
    workspace_id: str | None
    kind: str
    actor_member: str | None
    actor_agent: str | None
    refs: dict[str, object]
    audience: str
    created_at: datetime
    recipient_user_id: str | None = None


async def commit_with_events(db: AsyncSession, events: list[EventDraft]) -> None:
    await db.flush()
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _EVENT_TAIL_LOCK_ID}
        )
    db.add_all([Event(**asdict(event)) for event in events])
    await db.flush()
    await db.commit()
