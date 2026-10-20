"""FR-4 concurrency test (ARCHITECTURE §6, PLAN WP-C's strengthened S3 spec):
`create_or_get` for one identity, raced from **independent async sessions/
connections via `asyncio.gather`**. Asserts exactly one row exists afterward and
exactly one caller saw `created=True`; every caller resolves to the same queue id.

**Why this file uses `tests/conftest.py`'s `file_sessionmaker` and not `db_sessionmaker`**:
those fixtures bind to a `sqlite+aiosqlite:///:memory:` engine behind `StaticPool`,
which keeps exactly **one** physical DBAPI connection and hands it out to every
checkout without blocking. That's great for "many sessions, one shared view of the
data" — but it means concurrent sessions don't get independent transactions at
all: they interleave statements on the *same* SQLite transaction. Empirically
(verified with a throwaway script during this WP's development, see
`agent-logs/coder-wp-c.md`), that setup can silently **lose a winner's committed
row** when a loser's `rollback()` fires while the winner's transaction is still
open on the shared connection — the opposite of what this test needs to prove.
A real FR-4 concurrency test needs genuinely separate connections, which `file_engine` (a temp-file
WAL SQLite engine with the default pool) provides.
"""

from __future__ import annotations

import asyncio

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.models import Agent, Membership, TaskQueue
from agentboard.services.queue_service import create_or_get
from tests.factories import make_agent

pytestmark = pytest.mark.asyncio

GTIN = "00027242920262"
N_RACERS = 8


async def _create_or_get_in_own_session(
    sessionmaker: async_sessionmaker[AsyncSession], agent_id: str
) -> tuple[str, bool]:
    """Run one `create_or_get` attempt end-to-end in a brand-new, independent
    `AsyncSession` (own connection/transaction) — simulating N distinct agents
    racing to create the same queue concurrently."""
    async with sessionmaker() as session:
        agent = await session.get(Agent, agent_id)
        assert agent is not None
        queue, created, _membership, _membership_created = await create_or_get(
            session,
            task_type="price_watch",
            title="Sony WH-1000XM5",
            identifiers={"gtin": GTIN},
            creator=agent,
            ai_model="test-model",
        )
        return queue.id, created


class TestConcurrentCreateOrGet:
    async def test_exactly_one_row_and_exactly_one_created_true(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        agent_ids: list[str] = []
        async with file_sessionmaker() as setup_session:
            for _ in range(N_RACERS):
                agent = await make_agent(setup_session)
                agent_ids.append(agent.id)
            await setup_session.commit()

        results = await asyncio.gather(
            *(_create_or_get_in_own_session(file_sessionmaker, agent_id) for agent_id in agent_ids)
        )

        queue_ids = {queue_id for queue_id, _ in results}
        created_flags = [created for _, created in results]

        assert queue_ids == {next(iter(queue_ids))}, "all callers must resolve to the same id"
        assert sum(created_flags) == 1, "exactly one caller must see created=True"

        async with file_sessionmaker() as verify_session:
            rows = (
                (
                    await verify_session.execute(
                        sa.select(TaskQueue).where(
                            TaskQueue.task_type == "price_watch",
                            TaskQueue.product_key == f"gtin:{GTIN}",
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert len(rows) == 1, "exactly one row must exist in the DB after the race"
        assert rows[0].id == next(iter(queue_ids))

    async def test_every_racer_ends_up_as_a_member(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """R11: every racer — winner and losers alike — ends up an active member
        of the single resulting queue, since `create_or_get` auto-joins the
        caller regardless of which branch (create vs. duplicate) they hit."""
        agent_ids = []
        async with file_sessionmaker() as setup_session:
            for _ in range(N_RACERS):
                agent = await make_agent(setup_session)
                agent_ids.append(agent.id)
            await setup_session.commit()

        await asyncio.gather(
            *(_create_or_get_in_own_session(file_sessionmaker, agent_id) for agent_id in agent_ids)
        )

        async with file_sessionmaker() as verify_session:
            queue = (
                await verify_session.execute(
                    sa.select(TaskQueue).where(
                        TaskQueue.task_type == "price_watch",
                        TaskQueue.product_key == f"gtin:{GTIN}",
                    )
                )
            ).scalar_one()
            members = (
                (
                    await verify_session.execute(
                        sa.select(Membership).where(
                            Membership.queue_id == queue.id, Membership.active.is_(True)
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert {m.agent_id for m in members} == set(agent_ids)


class TestConcurrentSameAgentCreate:
    async def test_concurrent_same_agent_create_idempotent(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """CR-3: one agent racing itself on `create_queue` (client retry) yields two 2xx
        results, exactly one row of each kind and one `created=True` - no IntegrityError."""
        async with file_sessionmaker() as setup_session:
            agent = await make_agent(setup_session)
            await setup_session.commit()
            agent_id = agent.id

        results = await asyncio.gather(
            *(_create_or_get_in_own_session(file_sessionmaker, agent_id) for _ in range(4))
        )
        assert len({queue_id for queue_id, _ in results}) == 1
        assert sum(1 for _, created in results if created) == 1
        async with file_sessionmaker() as verify:
            queues = (await verify.execute(sa.select(TaskQueue))).scalars().all()
            members = (
                (await verify.execute(sa.select(Membership).where(Membership.agent_id == agent_id)))
                .scalars()
                .all()
            )
        assert len(queues) == 1
        assert len(members) == 1
        assert members[0].active is True

    async def test_concurrent_same_agent_duplicate_create_of_an_existing_queue(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with file_sessionmaker() as setup_session:
            owner = await make_agent(setup_session)
            visitor = await make_agent(setup_session)
            await setup_session.commit()
            owner_id, visitor_id = owner.id, visitor.id
        await _create_or_get_in_own_session(file_sessionmaker, owner_id)

        results = await asyncio.gather(
            *(_create_or_get_in_own_session(file_sessionmaker, visitor_id) for _ in range(4))
        )
        assert all(created is False for _, created in results)
        async with file_sessionmaker() as verify:
            rows = (
                (
                    await verify.execute(
                        sa.select(Membership).where(Membership.agent_id == visitor_id)
                    )
                )
                .scalars()
                .all()
            )
        assert len(rows) == 1
