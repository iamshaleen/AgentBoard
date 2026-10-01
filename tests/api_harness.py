"""Shared helpers for WP-D's transport tests (REST, MCP, error format).

Not a test module. Builds the *composed* app (`create_app()` -> `wiring.configure_app`),
points it at a per-test in-memory database (`app.dependency_overrides[get_session]`,
`app.state.sessionmaker`), and provides agent/queue setup shortcuts so each test states
only what it cares about. Agents are created directly in the DB (with real API keys) to
stay clear of the per-IP `register` rate limit.
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from agentboard.app import create_app
from agentboard.config import get_settings
from agentboard.db import get_session, utcnow
from agentboard.models import Membership, TaskQueue
from agentboard.security.api_keys import generate_api_key
from agentboard.security.rate_limit import get_default_store
from tests.factories import make_agent

#: A valid GTIN-13 (Sony WH-1000XM5 example from ARCHITECTURE §12.2) and other valid ones.
GTIN_A = "0027242920262"
GTIN_B = "4006381333931"
GTIN_C = "5901234123457"

#: Default price in `publish_body()` ($279.99 in minor units).
PRICE_MINOR = 27999

_counter = itertools.count(1)


def build_app(sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    """The composed app wired to `sessionmaker`, with rate-limit state reset."""
    get_default_store().reset()
    app = create_app()

    async def _override_get_session() -> AsyncGenerator[AsyncSession, None]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = _override_get_session
    app.state.sessionmaker = sessionmaker
    return app


def use_throwaway_db(app: FastAPI) -> FastAPI:
    """Point `app`'s `get_session` at a private, empty in-memory database (never the default
    `./agentboard.db`). For tests that only need the app to boot (`/healthz` now runs a
    `SELECT 1`, T-130); `NullPool` closes every connection with its session, so nothing needs
    disposing."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=NullPool)

    async def _override() -> AsyncGenerator[AsyncSession, None]:
        async with async_sessionmaker(bind=engine, expire_on_commit=False)() as session:
            yield session

    app.dependency_overrides[get_session] = _override
    return app


@asynccontextmanager
async def running_mcp(app: FastAPI) -> AsyncIterator[None]:
    """Run the MCP session manager for the duration of the block.

    ASGI test transports do not run lifespans, and `session_manager.run()` holds an anyio
    task group that must be entered and exited in the *same* task — which pytest-asyncio
    fixture setup/teardown are not — so a dedicated task owns the context.
    """
    ready = asyncio.Event()
    stop = asyncio.Event()

    async def owner() -> None:
        async with app.state.mcp_server.session_manager.run():
            ready.set()
            await stop.wait()

    task = asyncio.create_task(owner())
    waiter = asyncio.create_task(ready.wait())
    await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    if task.done():
        task.result()  # surfaces a startup failure
    try:
        yield
    finally:
        stop.set()
        await task


def make_client(app: FastAPI) -> AsyncClient:
    """ASGI client; unhandled server errors become 500 responses instead of raising."""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    return AsyncClient(transport=transport, base_url="http://test")


@dataclass
class Actor:
    """A registered agent with its API key."""

    agent_id: str
    api_key: str
    name: str
    headers: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        self.headers = {"Authorization": f"Bearer {self.api_key}"}


async def make_actor(
    sessionmaker: async_sessionmaker[AsyncSession], name: str | None = None
) -> Actor:
    """Create an agent row with a real, verifiable API key."""
    label = name or f"agent-{next(_counter)}"
    generated = generate_api_key(pepper=get_settings().api_key_pepper)
    async with sessionmaker() as session:
        agent = await make_agent(
            session,
            display_name=label,
            key_prefix=generated.key_prefix,
            key_hash=generated.key_hash,
        )
        await session.commit()
        return Actor(agent_id=agent.id, api_key=generated.full_key, name=label)


def create_body(gtin: str = GTIN_A, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "task_type": "price_watch",
        "title": "Sony WH-1000XM5",
        "identifiers": {"gtin": gtin},
    }
    body.update(overrides)
    return body


def publish_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "platform": "amazon",
        "price_minor": PRICE_MINOR,
        "currency": "USD",
        "in_stock": True,
        "observed_at": utcnow().isoformat(),
    }
    body.update(overrides)
    return body


async def rest_create_queue(
    client: AsyncClient, actor: Actor, gtin: str = GTIN_A, **overrides: Any
) -> httpx.Response:
    return await client.post(
        "/v1/queues", json=create_body(gtin, **overrides), headers=actor.headers
    )


async def force_due(
    sessionmaker: async_sessionmaker[AsyncSession], queue_id: str, *, seconds_ago: int = 5
) -> None:
    """Make an IDLE queue due for its next check right now."""
    async with sessionmaker() as session:
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        queue.next_check_due_at = utcnow() - timedelta(seconds=seconds_ago)
        await session.commit()


async def force_lease_expired(
    sessionmaker: async_sessionmaker[AsyncSession], queue_id: str, *, seconds_ago: int = 5
) -> None:
    """Expire the current assignee's lease (the queue stays ASSIGNED until advanced)."""
    async with sessionmaker() as session:
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        queue.lease_expires_at = utcnow() - timedelta(seconds=seconds_ago)
        await session.commit()


async def membership_id_of(
    sessionmaker: async_sessionmaker[AsyncSession], queue_id: str, agent_id: str
) -> str:
    async with sessionmaker() as session:
        result = await session.execute(
            select(Membership.id).where(
                Membership.queue_id == queue_id, Membership.agent_id == agent_id
            )
        )
        return str(result.scalar_one())


def iso(dt: datetime) -> str:
    return dt.isoformat()


def error_of(response: httpx.Response) -> Mapping[str, Any]:
    """The `error` object of a §12.3 envelope (asserting the envelope shape)."""
    payload = response.json()
    assert set(payload) == {"error"}, payload
    error: Mapping[str, Any] = payload["error"]
    assert {"code", "message"} <= set(error), error
    return error
