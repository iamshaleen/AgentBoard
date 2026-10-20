# ruff: noqa: PLR2004 - literal counts/values are the expected values in these assertions
"""Tests for `membership_service` (DESIGN_ADDENDUM §1.6, §2, §6.4): join / leave / rejoin with
cooldown and caps, the same-agent join race (CR-3), leave-as-vacate, subscription deactivation
(BL-15), interval votes (`set_preferences`), and `set_goal` validation.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.errors import InvalidGoal, MembershipLimitReached, NotAMember, RejoinCooldown
from agentboard.models import (
    Agent,
    GoalType,
    LeftReason,
    Membership,
    TaskQueue,
    WebhookSubscription,
    WorkerState,
)
from agentboard.rotation.state_machine import advance_rotation
from agentboard.services.membership_service import (
    GoalInput,
    get_membership,
    join,
    leave,
    set_goal,
    set_preferences,
)
from tests.factories import make_agent, make_membership, make_queue, make_webhook_subscription

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _later(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


class TestJoin:
    async def test_first_join_creates_active_membership_with_default_goal(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)

        membership, joined_now = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )

        assert joined_now is True
        assert membership.active is True
        assert membership.agent_id == agent.id
        assert membership.queue_id == queue.id
        assert membership.goal_type == GoalType.WATCH_ONLY
        assert membership.consecutive_misses == 0
        assert membership.publish_count == 0
        assert len(membership.rotation_key) == 16  # immutable position, set at insert

    async def test_join_with_goal_applies_it(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session,
            queue=queue,
            agent=agent,
            goal=GoalInput(goal_type=GoalType.IN_STOCK),
            now=NOW,
            ai_model="test-model",
        )
        assert membership.goal_type == GoalType.IN_STOCK

    async def test_join_twice_while_active_is_idempotent_but_still_applies_a_new_goal(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        m1, joined1 = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )
        assert joined1 is True
        m2, joined2 = await join(
            db_session,
            queue=queue,
            agent=agent,
            goal=GoalInput(goal_type=GoalType.ANY_PROMO),
            now=_later(1),
            ai_model="test-model",
        )
        assert joined2 is False
        assert m2.id == m1.id
        assert m2.goal_type == GoalType.ANY_PROMO
        assert m2.joined_at == NOW  # an idempotent join does not move `joined_at`

    async def test_join_with_invalid_goal_raises_and_creates_no_membership(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        with pytest.raises(InvalidGoal):
            await join(
                db_session,
                queue=queue,
                agent=agent,
                goal=GoalInput(goal_type=GoalType.PRICE_AT_OR_BELOW),
                now=NOW,
                ai_model="test-model",
            )
        assert await get_membership(db_session, queue_id=queue.id, user_id=agent.user_id) is None

    async def test_membership_cap_409(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(max_active_memberships_per_user=2)
        agent = await make_agent(db_session)
        for _ in range(2):
            queue = await make_queue(db_session, now=NOW)
            await join(
                db_session,
                queue=queue,
                agent=agent,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        third = await make_queue(db_session, now=NOW)
        with pytest.raises(MembershipLimitReached) as caught:
            await join(
                db_session,
                queue=third,
                agent=agent,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        assert caught.value.status_code == 409
        assert caught.value.details == {"limit": 2}
        assert await get_membership(db_session, queue_id=third.id, user_id=agent.user_id) is None

    async def test_leaving_frees_capacity(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(max_active_memberships_per_user=1)
        agent = await make_agent(db_session)
        first = await make_queue(db_session, now=NOW)
        second = await make_queue(db_session, now=NOW)
        m1, _ = await join(
            db_session, queue=first, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        await leave(db_session, queue=first, membership=m1, settings=settings, now=_later(1))
        _, joined = await join(
            db_session,
            queue=second,
            agent=agent,
            settings=settings,
            now=_later(2),
            ai_model="test-model",
        )
        assert joined is True


class TestGetMembership:
    async def test_returns_none_when_never_joined(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        assert await get_membership(db_session, queue_id=queue.id, user_id=agent.user_id) is None

    async def test_finds_an_existing_membership(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )
        found = await get_membership(db_session, queue_id=queue.id, user_id=agent.user_id)
        assert found is not None
        assert found.id == membership.id


class TestLeaveAndRejoin:
    async def test_leave_deactivates_the_membership(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )
        await leave(db_session, queue=queue, membership=membership, now=_later(5))
        refreshed = await get_membership(db_session, queue_id=queue.id, user_id=agent.user_id)
        assert refreshed is not None
        assert refreshed.active is False
        assert refreshed.left_at == _later(5)
        assert refreshed.left_reason == LeftReason.LEFT  # DESIGN_ADDENDUM §19.4

    async def test_leave_twice_does_not_rewrite_left_at(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )
        await leave(db_session, queue=queue, membership=membership, now=_later(5))
        await leave(db_session, queue=queue, membership=membership, now=_later(500))
        assert membership.left_at == _later(5)

    async def test_leave_as_current_assignee_reassigns_and_counts_a_miss(
        self, db_session: AsyncSession
    ) -> None:
        """Leaving mid-turn is a vacate = miss (no free exit), and hands the turn on at once."""
        agent1 = await make_agent(db_session)
        agent2 = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        m1, _ = await join(
            db_session, queue=queue, agent=agent1, now=_later(-10), ai_model="test-model"
        )
        m2, _ = await join(
            db_session, queue=queue, agent=agent2, now=_later(-9), ai_model="test-model"
        )
        assigned = await advance_rotation(db_session, queue, now=_later(1))
        first = m1 if assigned.current_assignee_id == m1.id else m2
        other = m2 if first is m1 else m1
        assert assigned.current_assignee_id == first.id

        refreshed_queue = await leave(db_session, queue=assigned, membership=first, now=_later(2))
        assert refreshed_queue.current_assignee_id == other.id
        assert refreshed_queue.worker_state == WorkerState.ASSIGNED
        assert first.consecutive_misses == 1

    async def test_leave_when_not_the_assignee_costs_nothing(
        self, db_session: AsyncSession
    ) -> None:
        agent1 = await make_agent(db_session)
        agent2 = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        m1, _ = await join(
            db_session, queue=queue, agent=agent1, now=_later(-10), ai_model="test-model"
        )
        m2, _ = await join(
            db_session, queue=queue, agent=agent2, now=_later(-9), ai_model="test-model"
        )
        assigned = await advance_rotation(db_session, queue, now=_later(1))
        first = m1 if assigned.current_assignee_id == m1.id else m2
        bystander = m2 if first is m1 else m1

        refreshed_queue = await leave(
            db_session, queue=assigned, membership=bystander, now=_later(2)
        )
        assert refreshed_queue.current_assignee_id == first.id
        assert bystander.consecutive_misses == 0
        assert first.consecutive_misses == 0

    async def test_rejoin_cooldown_409_with_retry_after(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(rejoin_cooldown_seconds=900)
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        m1, _ = await join(
            db_session, queue=queue, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        await leave(db_session, queue=queue, membership=m1, settings=settings, now=_later(10))

        with pytest.raises(RejoinCooldown) as caught:
            await join(
                db_session,
                queue=queue,
                agent=agent,
                settings=settings,
                now=_later(100),
                ai_model="test-model",
            )
        error = caught.value
        assert error.status_code == 409
        assert error.retry_after_seconds == 810  # left_at + 900 - now
        assert error.headers == {"Retry-After": "810"}
        assert error.details == {"queue_id": queue.id, "retry_after_seconds": 810}
        assert m1.active is False  # nothing was written

        rejoined, joined_now = await join(
            db_session,
            queue=queue,
            agent=agent,
            settings=settings,
            now=_later(910),
            ai_model="test-model",
        )
        assert joined_now is True
        assert rejoined.id == m1.id

    async def test_rejoin_reactivates_the_same_row_and_moves_joined_at_only(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(rejoin_cooldown_seconds=0)
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        m1, _ = await join(
            db_session, queue=queue, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        key = m1.rotation_key
        await leave(db_session, queue=queue, membership=m1, settings=settings, now=_later(5))
        m2, joined_now = await join(
            db_session,
            queue=queue,
            agent=agent,
            settings=settings,
            now=_later(6),
            ai_model="test-model",
        )
        assert joined_now is True
        assert m2.id == m1.id
        assert m2.active is True
        assert m2.left_at is None
        assert m2.joined_at == _later(6)
        assert m2.rotation_key == key

    async def test_rejoin_with_a_new_goal_applies_it(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(rejoin_cooldown_seconds=0)
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        m1, _ = await join(
            db_session,
            queue=queue,
            agent=agent,
            goal=GoalInput(GoalType.IN_STOCK),
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        await leave(db_session, queue=queue, membership=m1, settings=settings, now=_later(1))
        m2, _ = await join(
            db_session,
            queue=queue,
            agent=agent,
            goal=GoalInput(goal_type=GoalType.ANY_PROMO),
            settings=settings,
            now=_later(2),
            ai_model="test-model",
        )
        assert m2.goal_type == GoalType.ANY_PROMO

    async def test_leave_deactivates_subscription_rejoin_keeps_inactive(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(rejoin_cooldown_seconds=0)
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        subscription = await make_webhook_subscription(db_session, membership=membership)
        await leave(
            db_session, queue=queue, membership=membership, settings=settings, now=_later(1)
        )
        await db_session.refresh(subscription)
        assert subscription.active is False
        await join(
            db_session,
            queue=queue,
            agent=agent,
            settings=settings,
            now=_later(2),
            ai_model="test-model",
        )
        await db_session.refresh(subscription)
        assert subscription.active is False, "a rejoin must not silently reactivate a webhook"

    async def test_join_unarchives_the_queue(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW, archived_at=_later(-100))
        await join(db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model")
        refreshed = await db_session.get(TaskQueue, queue.id, populate_existing=True)
        assert refreshed is not None
        assert refreshed.archived_at is None


class TestCommitBoundaries:
    async def test_leave_commit_visible_in_fresh_session(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """CR-11a: assert through an independent session, so a missing commit cannot hide
        behind the identity map."""
        async with file_sessionmaker() as session:
            agent = await make_agent(session)
            queue = await make_queue(session, now=NOW)
            membership, _ = await join(
                session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
            )
            await leave(session, queue=queue, membership=membership, now=_later(5))
            queue_id, user_id = queue.id, agent.user_id
        async with file_sessionmaker() as fresh:
            row = await get_membership(fresh, queue_id=queue_id, user_id=user_id)
            assert row is not None
            assert row.active is False
            assert row.left_at == _later(5)

    async def test_join_commit_visible_in_fresh_session(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with file_sessionmaker() as session:
            agent = await make_agent(session)
            queue = await make_queue(session, now=NOW)
            await session.commit()
            await join(session, queue=queue, agent=agent, now=NOW, ai_model="test-model")
            queue_id, user_id = queue.id, agent.user_id
        async with file_sessionmaker() as fresh:
            row = await get_membership(fresh, queue_id=queue_id, user_id=user_id)
            assert row is not None
            assert row.active is True


class TestConcurrentJoin:
    async def test_concurrent_same_agent_join_idempotent(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """CR-3: one agent racing itself (client retry / double click) is two successful,
        idempotent joins and exactly one row - never an unhandled IntegrityError (500)."""
        async with file_sessionmaker() as setup:
            agent = await make_agent(setup)
            queue = await make_queue(setup, now=NOW)
            await setup.commit()
            agent_id, queue_id = agent.id, queue.id

        async def one_join() -> tuple[str, bool]:
            async with file_sessionmaker() as session:
                agent_row = await session.get(Agent, agent_id)
                queue_row = await session.get(TaskQueue, queue_id)
                assert agent_row is not None
                assert queue_row is not None
                membership, joined_now = await join(
                    session, queue=queue_row, agent=agent_row, now=NOW, ai_model="test-model"
                )
                return membership.id, joined_now

        results = await asyncio.gather(*(one_join() for _ in range(4)))
        assert len({member_id for member_id, _ in results}) == 1
        assert sum(1 for _, joined_now in results if joined_now) == 1
        async with file_sessionmaker() as verify:
            rows = (
                (
                    await verify.execute(
                        sa.select(Membership).where(
                            Membership.queue_id == queue_id, Membership.agent_id == agent_id
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert len(rows) == 1
        assert rows[0].active is True


class TestPreferences:
    async def test_set_preferences_stores_a_clamped_vote_and_recomputes(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )

        member, refreshed = await set_preferences(
            db_session, membership=membership, requested_interval_seconds=30, settings=settings
        )
        assert member.requested_interval_seconds == 300  # clamped to the queue minimum
        assert (refreshed.check_interval_seconds, refreshed.lease_seconds) == (300, 100)

        member, refreshed = await set_preferences(
            db_session, membership=membership, requested_interval_seconds=86400, settings=settings
        )
        assert member.requested_interval_seconds == 3600
        assert refreshed.check_interval_seconds == 3600

        member, refreshed = await set_preferences(
            db_session, membership=membership, requested_interval_seconds=None, settings=settings
        )
        assert member.requested_interval_seconds is None
        assert refreshed.check_interval_seconds == 900  # "no preference" votes the default

    async def test_set_preferences_requires_an_active_membership(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership = await make_membership(db_session, queue=queue, agent=agent, active=False)
        with pytest.raises(NotAMember):
            await set_preferences(db_session, membership=membership, requested_interval_seconds=600)

    async def test_join_vote_changes_the_median(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue = await make_queue(db_session, now=NOW)
        agents = [await make_agent(db_session) for _ in range(3)]
        for agent, vote in zip(agents, (600, 1200, 1800), strict=True):
            await join(
                db_session,
                queue=queue,
                agent=agent,
                requested_interval_seconds=vote,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        refreshed = await db_session.get(TaskQueue, queue.id, populate_existing=True)
        assert refreshed is not None
        assert refreshed.check_interval_seconds == 1200  # median of 600, 1200, 1800


_TARGET_PRICE_MINOR = 1000


class TestSetGoal:
    async def test_set_goal_updates_membership(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )
        updated = await set_goal(
            db_session,
            membership=membership,
            goal=GoalInput(
                goal_type=GoalType.PRICE_AT_OR_BELOW,
                target_price_minor=_TARGET_PRICE_MINOR,
                target_currency="usd",
            ),
        )
        assert updated.goal_type == GoalType.PRICE_AT_OR_BELOW
        assert updated.target_price_minor == _TARGET_PRICE_MINOR
        assert updated.target_currency == "usd"

    @pytest.mark.parametrize(
        "goal",
        [
            GoalInput(goal_type=GoalType.PRICE_AT_OR_BELOW),
            GoalInput(
                goal_type=GoalType.PRICE_AT_OR_BELOW, target_price_minor=-1, target_currency="USD"
            ),
            GoalInput(goal_type=GoalType.WATCH_ONLY, target_price_minor=100, target_currency="USD"),
        ],
        ids=["price-without-target", "negative-target", "non-price-with-target"],
    )
    async def test_set_goal_rejects_inconsistent_goals(
        self, goal: GoalInput, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session, queue=queue, agent=agent, now=NOW, ai_model="test-model"
        )
        with pytest.raises(InvalidGoal):
            await set_goal(db_session, membership=membership, goal=goal)

    async def test_set_goal_watch_only_clears_any_existing_target(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        membership, _ = await join(
            db_session,
            queue=queue,
            agent=agent,
            goal=GoalInput(
                goal_type=GoalType.PRICE_AT_OR_BELOW, target_price_minor=500, target_currency="EUR"
            ),
            now=NOW,
            ai_model="test-model",
        )
        updated = await set_goal(
            db_session, membership=membership, goal=GoalInput(goal_type=GoalType.WATCH_ONLY)
        )
        assert updated.goal_type == GoalType.WATCH_ONLY
        assert updated.target_price_minor is None
        assert updated.target_currency is None


class TestWebhookRow:
    async def test_subscription_model_default_is_active(self, db_session: AsyncSession) -> None:
        """Guards the assumption behind `leave`: subscriptions start active."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        subscription = await make_webhook_subscription(db_session, membership=membership)
        row = (
            await db_session.execute(
                sa.select(WebhookSubscription).where(WebhookSubscription.id == subscription.id)
            )
        ).scalar_one()
        assert row.active is True
