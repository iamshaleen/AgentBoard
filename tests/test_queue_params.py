# ruff: noqa: PLR2004 - literal seconds are the expected derived values in these assertions
"""Queue parameter governance (DESIGN_ADDENDUM §2): the interval is the lower median of the
members' clamped votes, the lease is derived, a duplicate create is at most one vote, and a
create with only a short interval succeeds (CR-4)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings
from agentboard.models import Agent, TaskQueue
from agentboard.services.membership_service import join, leave, set_preferences
from agentboard.services.queue_params import initial_params, recompute_effective_params
from agentboard.services.queue_service import create_or_get
from tests.factories import make_agent, make_queue

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
GTIN = "00027242920262"


async def _create(
    session: AsyncSession,
    agent: Agent,
    settings: Settings,
    check_interval_seconds: int | None = None,
    lease_seconds: int | None = None,
) -> TaskQueue:
    queue, _, _, _ = await create_or_get(
        session,
        task_type="price_watch",
        title="Sony WH-1000XM5",
        identifiers={"gtin": GTIN},
        creator=agent,
        check_interval_seconds=check_interval_seconds,
        lease_seconds=lease_seconds,
        settings=settings,
        now=NOW,
        ai_model="test-model",
    )
    return queue


async def _params(session: AsyncSession, queue: TaskQueue) -> tuple[int, int]:
    fresh = await session.get(TaskQueue, queue.id, populate_existing=True)
    assert fresh is not None
    return fresh.check_interval_seconds, fresh.lease_seconds


async def test_squatter_params_are_one_vote(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    """BL-2 / SEC-5: the creator asks for 86400 s / lease 10 s; two honest members with
    default votes bring the queue back to 900 s / 300 s."""
    settings = settings_factory()
    squatter, honest1, honest2 = [await make_agent(db_session) for _ in range(3)]
    queue = await _create(
        db_session, squatter, settings, check_interval_seconds=86400, lease_seconds=10
    )
    assert await _params(db_session, queue) == (3600, 600)  # alone: clamped, lease derived
    await join(
        db_session, queue=queue, agent=honest1, settings=settings, now=NOW, ai_model="test-model"
    )
    assert await _params(db_session, queue) == (900, 300)  # lower median of [900, 3600]
    await join(
        db_session, queue=queue, agent=honest2, settings=settings, now=NOW, ai_model="test-model"
    )
    assert await _params(db_session, queue) == (900, 300)


async def test_lease_derived_and_floored(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    assert initial_params(300, settings) == (300, 100)  # interval // 3
    assert initial_params(3600, settings) == (3600, 600)  # capped at the lease maximum
    low = settings_factory(queue_min_interval_seconds=30, queue_min_lease_seconds=10)
    assert initial_params(30, low) == (30, 10)  # floored at the lease minimum
    agent = await make_agent(db_session)
    queue = await _create(db_session, agent, low, check_interval_seconds=30)
    assert await _params(db_session, queue) == (30, 10)
    for interval, lease in [initial_params(v, settings) for v in (None, 300, 450, 3600)]:
        assert lease <= interval  # the DB CHECK `lease <= interval` always holds


async def test_preferences_recompute_median(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    agents = [await make_agent(db_session) for _ in range(3)]
    queue = await _create(db_session, agents[0], settings, check_interval_seconds=600)
    members = []
    for agent, vote in zip(agents[1:], (1200, 1800), strict=True):
        member, _ = await join(
            db_session,
            queue=queue,
            agent=agent,
            requested_interval_seconds=vote,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        members.append(member)
    assert (await _params(db_session, queue))[0] == 1200
    # the top voter moves down: votes become [600, 1200, 400 -> clamped 400]
    _, refreshed = await set_preferences(
        db_session, membership=members[1], requested_interval_seconds=400, settings=settings
    )
    assert refreshed.check_interval_seconds == 600  # lower median of [400, 600, 1200]
    # the sole low voter leaves: the median follows the remaining members
    first = (
        await join(
            db_session,
            queue=queue,
            agent=agents[0],
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
    )[0]
    await leave(db_session, queue=queue, membership=first, settings=settings, now=NOW)
    assert (await _params(db_session, queue))[0] == 400  # lower median of [400, 1200]


async def test_duplicate_create_by_member_ignores_params(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    owner = await make_agent(db_session)
    queue = await _create(db_session, owner, settings, check_interval_seconds=600)
    again, created, member, member_created = await create_or_get(
        db_session,
        task_type="price_watch",
        title="A different title, ignored",
        identifiers={"gtin": GTIN},
        creator=owner,
        check_interval_seconds=3600,
        lease_seconds=10,
        settings=settings,
        now=NOW,
        ai_model="test-model",
    )
    assert (again.id, created, member_created) == (queue.id, False, False)
    assert again.title == "Sony WH-1000XM5"
    assert member.requested_interval_seconds == 600  # the vote is untouched
    assert await _params(db_session, queue) == (600, 200)


async def test_duplicate_create_by_new_member_stores_that_callers_vote(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    owner, other = await make_agent(db_session), await make_agent(db_session)
    queue = await _create(db_session, owner, settings, check_interval_seconds=3600)
    _, _, member, member_created = await create_or_get(
        db_session,
        task_type="price_watch",
        title="ignored",
        identifiers={"gtin": GTIN},
        creator=other,
        check_interval_seconds=300,
        settings=settings,
        now=NOW,
        ai_model="test-model",
    )
    assert member_created is True
    assert member.requested_interval_seconds == 300
    assert await _params(db_session, queue) == (300, 100)  # lower median of [300, 3600]


async def test_create_with_only_short_interval_succeeds(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    """CR-4: `check_interval_seconds=60` with no lease used to be a 422."""
    settings = settings_factory()
    agent = await make_agent(db_session)
    queue = await _create(db_session, agent, settings, check_interval_seconds=60)
    interval, lease = await _params(db_session, queue)
    assert lease <= interval
    assert interval == 300  # 60 is a vote clamped to the queue minimum


async def test_recompute_leaves_a_queue_without_members_unchanged(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    queue = await make_queue(db_session, check_interval_seconds=1234, lease_seconds=77)
    assert await recompute_effective_params(db_session, queue.id, settings=settings) is None
    assert await _params(db_session, queue) == (1234, 77)


async def test_sql_median_matches_the_policy_rule(
    db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    votes: list[int | None] = [None, 450, 3000, 300, None, 1500]
    queue = await make_queue(db_session, now=NOW)
    for vote in votes:
        agent = await make_agent(db_session)
        await join(
            db_session,
            queue=queue,
            agent=agent,
            requested_interval_seconds=vote,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
    expected = policy.effective_params(
        [policy.clamp_requested_interval(v, settings) for v in votes], settings
    )
    assert await _params(db_session, queue) == expected


@pytest.mark.parametrize("vote", [None, 30, 300, 900, 3600, 86400])
async def test_every_vote_yields_valid_db_params(
    vote: int | None, db_session: AsyncSession, settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory()
    agent = await make_agent(db_session)
    queue = await _create(db_session, agent, settings, check_interval_seconds=vote)
    interval, lease = await _params(db_session, queue)
    assert 30 <= interval <= 86400
    assert 10 <= lease <= interval
