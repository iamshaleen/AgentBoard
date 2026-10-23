# ruff: noqa: PLR2004 - literal levels/seconds are the expected values in these assertions
"""Auto-leave (DESIGN_ADDENDUM §3.5, T-117 / DR-8 part A): a member whose miss takes it to
quarantine level `AUTO_LEAVE_QUARANTINE_LEVEL` (default 4, 0 disables) has stopped running and is
removed from the queue: membership deactivated, webhook subscription off, queue params recomputed,
structured `membership.auto_left` event; it may rejoin after the normal cooldown and keeps its
counters. Rotation keeps working for the remaining members.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.errors import RejoinCooldown
from agentboard.models import (
    Agent,
    LeftReason,
    Membership,
    QueueParamRefresh,
    TaskQueue,
    WebhookSubscription,
    WorkerState,
)
from agentboard.rotation.state_machine import advance_rotation
from agentboard.rotation.tick import run_tick_once
from agentboard.services.membership_service import join
from tests.factories import make_agent, make_membership, make_queue, make_webhook_subscription

NOW = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)


async def _member(sm: async_sessionmaker[AsyncSession], membership_id: str) -> Membership:
    async with sm() as session:
        row = await session.get(Membership, membership_id, populate_existing=True)
        assert row is not None
        session.expunge(row)
        return row


async def _queue(sm: async_sessionmaker[AsyncSession], queue_id: str) -> TaskQueue:
    async with sm() as session:
        row = await session.get(TaskQueue, queue_id, populate_existing=True)
        assert row is not None
        session.expunge(row)
        return row


class Case:
    """A queue ASSIGNED to a silent member `dead` whose lease has just expired, with a live
    second member `live` waiting; ids of everything the assertions need."""

    def __init__(self, sm: async_sessionmaker[AsyncSession]) -> None:
        self.sm = sm
        self.queue_id = ""
        self.dead_id = ""
        self.dead_agent_id = ""
        self.dead_user_id = ""
        self.live_id = ""
        self.dead_sub_id = ""
        self.live_sub_id = ""

    @classmethod
    async def build(
        cls,
        sm: async_sessionmaker[AsyncSession],
        *,
        level: int,
        dead_vote: int | None = 300,
        live_vote: int | None = 3600,
        publish_count: int = 0,
    ) -> Case:
        case = cls(sm)
        async with sm() as session:
            queue = await make_queue(
                session, now=NOW, check_interval_seconds=300, lease_seconds=100
            )
            dead_agent = await make_agent(session)
            live_agent = await make_agent(session)
            dead = await make_membership(
                session,
                queue=queue,
                agent=dead_agent,
                rotation_key="k1",
                requested_interval_seconds=dead_vote,
                quarantine_level=level,
                publish_count=publish_count,
            )
            live = await make_membership(
                session,
                queue=queue,
                agent=live_agent,
                rotation_key="k2",
                requested_interval_seconds=live_vote,
                publish_count=3,
            )
            dead_sub = await make_webhook_subscription(session, membership=dead)
            live_sub = await make_webhook_subscription(session, membership=live)
            queue.worker_state = WorkerState.ASSIGNED
            queue.current_assignee_id = dead.id
            queue.last_assigned_membership_id = dead.id
            queue.assigned_at = NOW - timedelta(seconds=100)
            queue.lease_expires_at = NOW - timedelta(seconds=1)
            queue.next_check_due_at = None
            await session.commit()
            case.queue_id, case.dead_id, case.live_id = queue.id, dead.id, live.id
            case.dead_agent_id = dead_agent.id
            case.dead_user_id = dead_agent.user_id
            case.dead_sub_id, case.live_sub_id = dead_sub.id, live_sub.id
        return case

    async def advance(self, settings: Settings, *, recompute_params: bool = True) -> None:
        async with self.sm() as session:
            queue = await session.get(TaskQueue, self.queue_id)
            assert queue is not None
            await advance_rotation(
                session, queue, settings=settings, now=NOW, recompute_params=recompute_params
            )
            await session.commit()

    async def member(self, membership_id: str) -> Membership:
        return await _member(self.sm, membership_id)

    async def queue(self) -> TaskQueue:
        return await _queue(self.sm, self.queue_id)

    async def subscription(self, sub_id: str) -> WebhookSubscription:
        async with self.sm() as session:
            row = await session.get(WebhookSubscription, sub_id, populate_existing=True)
            assert row is not None
            session.expunge(row)
            return row


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory()


class TestAutoLeaveAtTheConfiguredLevel:
    async def test_the_fourth_consecutive_quarantine_removes_the_member(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        case = await Case.build(file_sessionmaker, level=3)  # this miss is its 4th quarantine
        with caplog.at_level(logging.INFO):
            await case.advance(settings)

        dead = await case.member(case.dead_id)
        assert dead.active is False
        assert dead.left_reason == LeftReason.AUTO_LEFT_INACTIVE  # DESIGN_ADDENDUM §19.4
        assert dead.left_at is not None
        assert dead.left_at.replace(tzinfo=UTC) == NOW  # the rejoin cooldown runs from now
        assert (dead.quarantine_level, dead.consecutive_misses) == (4, 1)  # counters are kept
        assert dead.quarantined_until is not None
        # its webhook subscription is off, the live member's is not
        sub = await case.subscription(case.dead_sub_id)
        assert (sub.active, sub.disabled_reason) == (False, "auto_left_inactive")
        assert (await case.subscription(case.live_sub_id)).active is True
        # the queue's params no longer include its vote (300, 3600 -> lower median 300 -> 3600)
        queue = await case.queue()
        assert (queue.check_interval_seconds, queue.lease_seconds) == (3600, 600)
        # rotation keeps working: the live member has the turn, on the recomputed lease
        assert queue.worker_state == WorkerState.ASSIGNED
        assert queue.current_assignee_id == case.live_id
        assert queue.lease_expires_at is not None
        assert queue.lease_expires_at.replace(tzinfo=UTC) == NOW + timedelta(seconds=600)
        # a structured event
        events = [r for r in caplog.records if r.getMessage() == "membership.auto_left"]
        assert len(events) == 1
        event = events[0]
        assert event.levelno == logging.WARNING
        assert event.queue_id == case.queue_id  # type: ignore[attr-defined]
        assert event.membership_id == case.dead_id  # type: ignore[attr-defined]
        assert event.user_id == case.dead_user_id  # type: ignore[attr-defined]
        assert event.quarantine_level == 4  # type: ignore[attr-defined]
        assert any(r.getMessage() == "rotation.quarantined" for r in caplog.records)

    @pytest.mark.parametrize("level_before", [0, 1, 2])
    async def test_it_does_not_happen_before_the_fourth_quarantine(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        caplog: pytest.LogCaptureFixture,
        level_before: int,
    ) -> None:
        case = await Case.build(file_sessionmaker, level=level_before)
        with caplog.at_level(logging.INFO):
            await case.advance(settings)
        dead = await case.member(case.dead_id)
        assert dead.active is True
        assert dead.quarantine_level == level_before + 1  # quarantined, not removed
        assert (await case.subscription(case.dead_sub_id)).active is True
        assert (await case.queue()).check_interval_seconds == 300  # its vote still counts
        assert not [r for r in caplog.records if r.getMessage() == "membership.auto_left"]

    async def test_zero_disables_auto_leave(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        case = await Case.build(file_sessionmaker, level=9)
        await case.advance(settings_factory(auto_leave_quarantine_level=0))
        dead = await case.member(case.dead_id)
        assert (dead.active, dead.quarantine_level) == (True, 10)

    async def test_the_level_is_configurable(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        two = settings_factory(auto_leave_quarantine_level=2)
        first = await Case.build(file_sessionmaker, level=0)
        await first.advance(two)  # level 1: stays
        assert (await first.member(first.dead_id)).active is True
        second = await Case.build(file_sessionmaker, level=1)
        await second.advance(two)  # level 2: removed
        assert (await second.member(second.dead_id)).active is False

    async def test_a_member_that_has_published_needs_its_threshold_of_misses_first(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        """A miss that does not quarantine (a member who published needs 3 consecutive misses)
        never removes anybody, whatever the stored level is."""
        case = await Case.build(file_sessionmaker, level=3, publish_count=2)
        await case.advance(settings)  # miss 1 of 3: no quarantine, so no new level
        dead = await case.member(case.dead_id)
        assert (dead.active, dead.quarantine_level, dead.consecutive_misses) == (True, 3, 1)

    async def test_a_cli_style_advance_enqueues_the_refresh_instead_of_recomputing(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        case = await Case.build(file_sessionmaker, level=3)
        await case.advance(settings, recompute_params=False)
        assert (await case.member(case.dead_id)).active is False
        assert (await case.queue()).check_interval_seconds == 300  # not derived by this process
        async with file_sessionmaker() as session:
            rows = (await session.execute(sa.select(QueueParamRefresh.queue_id))).scalars().all()
        assert list(rows) == [case.queue_id]
        await run_tick_once(file_sessionmaker, settings=settings, now=NOW)  # the server's tick
        assert (await case.queue()).check_interval_seconds == 3600


class TestRejoinAndLiveness:
    async def test_the_agent_may_rejoin_after_the_cooldown_and_is_removed_again_if_silent(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        case = await Case.build(file_sessionmaker, level=3)
        await case.advance(settings)
        dead = await case.member(case.dead_id)
        assert dead.active is False

        async def rejoin(at: datetime) -> tuple[Membership, bool]:
            async with file_sessionmaker() as session:
                queue = await session.get(TaskQueue, case.queue_id)
                agent = await session.get(Agent, case.dead_agent_id)
                assert queue is not None
                assert agent is not None
                return await join(
                    session,
                    queue=queue,
                    agent=agent,
                    settings=settings,
                    now=at,
                    ai_model="test-model",
                )

        with pytest.raises(RejoinCooldown):
            await rejoin(NOW + timedelta(seconds=60))
        back_at = NOW + timedelta(seconds=settings.rejoin_cooldown_seconds + 1)
        rejoined, joined_now = await rejoin(back_at)
        assert joined_now is True
        assert rejoined.active is True
        # a rejoin is never a reset: the counters and the quarantine came back with it
        assert rejoined.quarantine_level == 4
        assert rejoined.quarantined_until is not None
        assert rejoined.quarantined_until.replace(tzinfo=UTC) > back_at

        # still silent: it is assigned once its quarantine ends, misses, and is removed again
        async with file_sessionmaker() as session:
            await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id == case.queue_id)
                .values(
                    worker_state=WorkerState.ASSIGNED,
                    current_assignee_id=case.dead_id,
                    assigned_at=back_at,
                    lease_expires_at=back_at + timedelta(seconds=100),
                )
            )
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == case.dead_id)
                .values(quarantined_until=None)
            )
            await session.commit()
        async with file_sessionmaker() as session:
            queue = await session.get(TaskQueue, case.queue_id)
            assert queue is not None
            await advance_rotation(
                session, queue, settings=settings, now=back_at + timedelta(seconds=101)
            )
            await session.commit()
        again = await case.member(case.dead_id)
        assert (again.active, again.quarantine_level) == (False, 5)

    async def test_a_silent_sole_member_is_removed_after_four_quarantines_and_the_queue_sleeps(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        async with file_sessionmaker() as session:
            queue = await make_queue(
                session, now=NOW, check_interval_seconds=900, lease_seconds=300
            )
            agent = await make_agent(session)
            member = await make_membership(session, queue=queue, agent=agent)
            await session.commit()
            queue_id, member_id = queue.id, member.id

        levels: list[int] = []
        assignments = 0
        clock = NOW
        for _ in range(40):
            async with file_sessionmaker() as session:
                row = await session.get(TaskQueue, queue_id, populate_existing=True)
                assert row is not None
                if row.worker_state == WorkerState.ASSIGNED and row.lease_expires_at is not None:
                    clock = row.lease_expires_at.replace(tzinfo=UTC) + timedelta(seconds=1)
                    assignments += 1
                elif row.next_check_due_at is not None:
                    clock = max(clock, row.next_check_due_at.replace(tzinfo=UTC)) + timedelta(
                        seconds=1
                    )
                else:
                    break  # dormant
            await run_tick_once(file_sessionmaker, settings=settings, now=clock)
            async with file_sessionmaker() as session:
                current = await session.get(Membership, member_id, populate_existing=True)
                assert current is not None
                levels.append(current.quarantine_level)
                if not current.active:
                    break
        gone = await _member(file_sessionmaker, member_id)
        assert gone.active is False
        assert levels[-1] == 4
        assert assignments == 4  # four wasted leases, then it is gone
        final = await _queue(file_sessionmaker, queue_id)
        assert final.worker_state == WorkerState.IDLE
        assert final.next_check_due_at is None  # dormant: nobody left to assign
