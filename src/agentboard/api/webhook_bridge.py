"""The one place the transport layer touches the webhook / maintenance packages (FX-6).

Everything the REST/MCP operations and the composition root need from
`agentboard.webhooks` and `agentboard.maintenance` is re-exported here, so a signature change
on the other side is a one-file fix:

* `set_webhook(session, *, membership, url) -> (subscription, secret)`
* `remove_webhook(session, *, membership) -> bool`
* `list_deliveries(session, *, membership, limit, cursor) -> page(items, next_cursor)`
* `wake()` — nudge the delivery worker after a publish / a flag that disputed an update
* `start_delivery_worker(sessionmaker, settings)` / `start_maintenance(sessionmaker, settings)`
  — handles with `async stop()`
"""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import maintenance
from agentboard.config import Settings
from agentboard.models import Membership, WebhookDelivery, WebhookSubscription
from agentboard.webhooks import delivery_worker, sender

__all__ = [
    "BackgroundHandle",
    "list_deliveries",
    "remove_webhook",
    "set_webhook",
    "start_delivery_worker",
    "start_maintenance",
    "wake",
]


class BackgroundHandle(Protocol):
    """What the lifespan needs from a started background task."""

    async def stop(self) -> None: ...


async def set_webhook(
    session: AsyncSession, *, membership: Membership, url: str
) -> tuple[WebhookSubscription, str]:
    return await sender.set_webhook(session, membership=membership, url=url)


async def remove_webhook(session: AsyncSession, *, membership: Membership) -> bool:
    return await sender.remove_webhook(session, membership=membership)


async def list_deliveries(
    session: AsyncSession, *, membership: Membership, limit: int, cursor: str | None
) -> tuple[list[WebhookDelivery], str | None]:
    page = await sender.list_deliveries(session, membership=membership, limit=limit, cursor=cursor)
    return page.items, page.next_cursor


def wake() -> None:
    """Ask the delivery worker to fan out and deliver now (no-op when none is running)."""
    delivery_worker.wake()


def start_delivery_worker(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> BackgroundHandle:
    return delivery_worker.start(sessionmaker, settings=settings)


def start_maintenance(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> BackgroundHandle:
    return maintenance.start(sessionmaker, settings)
