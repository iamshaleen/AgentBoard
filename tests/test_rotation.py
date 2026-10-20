# ruff: noqa: PLR2004 - literal counts/versions are the expected values in these assertions
"""Tests for the rotation state machine and tick (DESIGN_ADDENDUM §1): immutable
`rotation_key` circular order, lease expiry / vacate = miss, quarantine, Recovery and
Verification turns, dormant queues, the capped/ordered tick, the no-membership-query fast
paths, and the `rotation_version` guard under a real race (R3).

Most tests pin `rotation_key` (and `id`) through the factories so the circular order is
explicit: `k1 < k2 < k3`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agentboard import policy
from agentboard.config import Settings
from agentboard.errors import QueueNotFound
from agentboard.models import (
    Agent,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    WorkerState,
)
from agentboard.rotation.state_machine import (
    _compute_plan,
    _try_apply_plan,
    advance_rotation,
    count_other_eligible,
    guarded_queue_update,
)
from agentboard.rotation.tick import due_queue_ids, run_tick_once
from agentboard.services import membership_service
from tests.factories import make_agent, make_membership, make_queue, make_status_update

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _later(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


async def _fresh_member(session: AsyncSession, member_id: str) -> Membership:
    row = await session.get(Membership, member_id, populate_existing=True)
    assert row is not None
    return row


async def _fresh_queue(session: AsyncSession, queue_id: str) -> TaskQueue:
    row = await session.get(TaskQueue, queue_id, populate_existing=True)
    assert row is not None
    return row


async def _circle(
    session: AsyncSession, count: int = 3, **member_overrides: object
) -> tuple[TaskQueue, list[Agent], list[Membership]]:
    """A due IDLE queue with `count` members whose circular order is k1 < k2 < ..."""
    queue = await make_queue(session, now=NOW)
    agents: list[Agent] = []
    members: list[Membership] = []
    for i in range(count):
        agent = await make_agent(session)
        agents.append(agent)
        members.append(
            await make_membership(
                session,
                queue=queue,
                agent=agent,
                rotation_key=f"k{i + 1}",
                # deliberately the REVERSE of the rotation order: joined_at is irrelevant
                joined_at=NOW - timedelta(seconds=i),
                **member_overrides,
            )
        )
    await session.flush()
    return queue, agents, members


async def _publish_success(
    session: AsyncSession, queue: TaskQueue, member: Membership, now: datetime
) -> None:
    """The publish-success transition (§1.3, §3.8) written out with the shared policy helpers
    (FX-4 owns `status_service.publish`)."""
    live = await _fresh_queue(session, queue.id)
    assert live.current_assignee_id == member.id
    async with session.begin_nested():
        await session.execute(
            sa.update(Membership)
            .where(Membership.id == member.id)
            .values(**policy.publish_success_updates(member, now=now))
            .execution_options(synchronize_session="fetch")
        )
        ok = await guarded_queue_update(
            session,
            live,
            {
                "worker_state": WorkerState.IDLE,
                "current_assignee_id": None,
                "lease_expires_at": None,
                "assigned_at": None,
                "next_check_due_at": now + timedelta(seconds=live.check_interval_seconds),
            },
        )
        assert ok


class TestGuardedQueueUpdate:
    async def test_guard_rejects_a_stale_rotation_version(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with db_sessionmaker() as setup:
            queue = await make_queue(setup)
            await setup.commit()
            queue_id = queue.id

        async with db_sessionmaker() as session_a, db_sessionmaker() as session_b:
            queue_a = await session_a.get(TaskQueue, queue_id)
            queue_b = await session_b.get(TaskQueue, queue_id)
            assert queue_a is not None
            assert queue_b is not None
            ok_first = await guarded_queue_update(
                session_a, queue_a, {"worker_state": WorkerState.IDLE}
            )
            await session_a.commit()
            assert ok_first is True
            assert queue_a.rotation_version == 1
            ok_second = await guarded_queue_update(
                session_b, queue_b, {"worker_state": WorkerState.ASSIGNED}
            )
            assert ok_second is False


class TestRegularTurns:
    async def test_idle_and_due_assigns_first_by_rotation_key_not_joined_at(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        queue, _, members = await _circle(db_session)
        result = await advance_rotation(
            db_session, queue, settings=settings_factory(), now=_later(1)
        )
        assert result.worker_state == WorkerState.ASSIGNED
        assert result.current_assignee_id == members[0].id  # k1, although joined last
        assert result.last_assigned_membership_id == members[0].id
        assert result.assigned_at == _later(1)
        assert result.lease_expires_at == _later(1 + queue.lease_seconds)

    async def test_round_robin_wraps_in_key_order(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session)
        order: list[str | None] = []
        for turn in range(4):
            now = _later(turn * 1000)
            queue = await advance_rotation(db_session, queue, settings=settings, now=now)
            order.append(queue.current_assignee_id)
            assignee = await _fresh_member(db_session, queue.current_assignee_id or "")
            await _publish_success(db_session, queue, assignee, now + timedelta(seconds=1))
        assert order == [members[0].id, members[1].id, members[2].id, members[0].id]

    async def test_cursor_survives_the_cursor_member_leaving(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.current_assignee_id == members[0].id
        await _publish_success(db_session, queue, members[0], _later(2))
        members[0].active = False  # the cursor member leaves; its immutable key still orders
        await db_session.flush()
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(2000))
        assert queue.current_assignee_id == members[1].id

    async def test_idle_not_due_is_a_no_op(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        queue, _, _ = await _circle(db_session)
        queue.next_check_due_at = _later(500)
        await db_session.flush()
        version = queue.rotation_version
        result = await advance_rotation(
            db_session, queue, settings=settings_factory(), now=_later(10)
        )
        assert result.worker_state == WorkerState.IDLE
        assert result.rotation_version == version

    async def test_assigned_within_lease_is_a_no_op(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        version = queue.rotation_version
        again = await advance_rotation(db_session, queue, settings=settings, now=_later(100))
        assert again.current_assignee_id == members[0].id
        assert again.rotation_version == version

    async def test_unknown_queue_raises_typed_error(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        ghost = TaskQueue(id="does-not-exist")
        with pytest.raises(QueueNotFound):
            await advance_rotation(db_session, ghost, settings=settings_factory(), now=NOW)


class TestMissesAndQuarantine:
    async def test_lease_expiry_is_a_miss_and_reassigns(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session)
        for m in members:  # all proven and reliable
            m.publish_count = 5
        await db_session.flush()
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        expiry = queue.lease_expires_at
        assert expiry is not None
        queue = await advance_rotation(db_session, queue, settings=settings, now=expiry)
        assert queue.current_assignee_id == members[1].id
        missed = await _fresh_member(db_session, members[0].id)
        assert missed.consecutive_misses == 1
        assert missed.quarantined_until is None  # proven: threshold is 3

    async def test_newcomer_quarantined_after_first_miss(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 2)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        expiry = queue.lease_expires_at
        assert expiry is not None
        await advance_rotation(db_session, queue, settings=settings, now=expiry)
        newcomer = await _fresh_member(db_session, members[0].id)
        assert newcomer.consecutive_misses == 1
        assert newcomer.quarantine_level == 1
        assert newcomer.quarantined_until == expiry + timedelta(
            seconds=settings.quarantine_base_seconds
        )

    async def test_proven_member_quarantined_at_max_consecutive_misses(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 1, publish_count=4)
        now = _later(1)
        for expected in (1, 2, 3):
            queue = await advance_rotation(db_session, queue, settings=settings, now=now)
            assert queue.current_assignee_id == members[0].id
            assert queue.lease_expires_at is not None
            now = queue.lease_expires_at
            queue = await advance_rotation(db_session, queue, settings=settings, now=now)
            member = await _fresh_member(db_session, members[0].id)
            assert member.consecutive_misses == expected
            if expected < 3:
                assert member.quarantined_until is None
                assert queue.current_assignee_id == members[0].id  # sole member: fallback
        assert member.quarantine_level == 1
        assert member.quarantined_until is not None

    async def test_recovery_turn_skips_unreliable_members(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        """After a miss the next *reliable* member is picked: an eligible newcomer between
        the misser and the reliable member loses this cycle's turn (§1.4)."""
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 3)
        members[0].publish_count = 3
        members[2].publish_count = 3  # m2 stays an unproven newcomer (eligible, unreliable)
        await db_session.flush()
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.current_assignee_id == members[0].id
        assert queue.lease_expires_at is not None
        queue = await advance_rotation(
            db_session, queue, settings=settings, now=queue.lease_expires_at
        )
        assert queue.current_assignee_id == members[2].id
        assert queue.last_assigned_membership_id == members[2].id

    async def test_recovery_falls_back_to_eligible_when_nobody_is_reliable(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 2)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.lease_expires_at is not None
        queue = await advance_rotation(
            db_session, queue, settings=settings, now=queue.lease_expires_at
        )
        assert queue.current_assignee_id == members[1].id  # eligible newcomer

    async def test_leave_while_assigned_counts_as_miss(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 3)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.current_assignee_id == members[0].id
        queue = await membership_service.leave(
            db_session, queue=queue, membership=members[0], settings=settings, now=_later(5)
        )
        left = await _fresh_member(db_session, members[0].id)
        assert left.active is False
        assert left.consecutive_misses == 1  # vacate = miss (BL-1: no free exit)
        assert left.quarantine_level == 1  # newcomer threshold
        assert queue.current_assignee_id == members[1].id  # reassigned at once
        assert queue.assigned_at == _later(5)

    async def test_rejoin_preserves_key_misses_quarantine(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(rejoin_cooldown_seconds=0)
        queue, agents, members = await _circle(db_session, 3)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        queue = await membership_service.leave(
            db_session, queue=queue, membership=members[0], settings=settings, now=_later(5)
        )
        before = await _fresh_member(db_session, members[0].id)
        snapshot = (
            before.rotation_key,
            before.consecutive_misses,
            before.quarantine_level,
            before.quarantined_until,
            before.publish_count,
        )
        again, joined = await membership_service.join(
            db_session,
            queue=queue,
            agent=agents[0],
            settings=settings,
            now=_later(6),
            ai_model="test-model",
        )
        assert joined is True
        assert again.id == members[0].id
        assert again.joined_at == _later(6)
        assert (
            again.rotation_key,
            again.consecutive_misses,
            again.quarantine_level,
            again.quarantined_until,
            again.publish_count,
        ) == snapshot

    async def test_order_independent_of_joined_at(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        """Rewriting `joined_at` (what a rejoin does) never moves a member on the circle."""
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 3)
        for m in members:
            m.joined_at = NOW + timedelta(days=30)
        members[0].joined_at = NOW + timedelta(days=90)
        await db_session.flush()
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.current_assignee_id == members[0].id

    async def test_other_publishes_do_not_decay_misses(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 2)
        members[0].consecutive_misses = 2
        members[0].publish_count = 4
        members[1].publish_count = 4
        await db_session.flush()
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.current_assignee_id == members[0].id
        # m0 misses -> 3 -> quarantined; m1 is assigned and publishes several times
        assert queue.lease_expires_at is not None
        queue = await advance_rotation(
            db_session, queue, settings=settings, now=queue.lease_expires_at
        )
        assert queue.current_assignee_id == members[1].id
        await _publish_success(db_session, queue, members[1], _later(1000))
        m0 = await _fresh_member(db_session, members[0].id)
        assert m0.consecutive_misses == 3  # nobody else's publish rehabilitates it

    async def test_all_quarantined_no_reset_and_due_at_earliest_release(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 2)
        release = [_later(7200), _later(3600)]
        for m, until in zip(members, release, strict=True):
            m.consecutive_misses = 1
            m.quarantine_level = 1
            m.quarantined_until = until
        await db_session.flush()
        result = await advance_rotation(db_session, queue, settings=settings, now=_later(10))
        assert result.worker_state == WorkerState.IDLE
        assert result.current_assignee_id is None
        assert result.next_check_due_at == _later(3600)
        for m in members:  # INV-7: no counter reset
            fresh = await _fresh_member(db_session, m.id)
            assert fresh.consecutive_misses == 1
            assert fresh.quarantine_level == 1
        later = await advance_rotation(db_session, queue, settings=settings, now=_later(3601))
        assert later.current_assignee_id == members[1].id

    async def test_disabled_agent_never_assigned(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, agents, members = await _circle(db_session, 2)
        agents[0].disabled = True
        await db_session.flush()
        result = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert result.current_assignee_id == members[1].id

    async def test_check_assignee_detects_a_vacated_assignee_within_the_lease(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, agents, members = await _circle(db_session, 2)
        queue = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert queue.current_assignee_id == members[0].id
        agents[0].disabled = True
        await db_session.flush()
        unchanged = await advance_rotation(db_session, queue, settings=settings, now=_later(2))
        assert unchanged.current_assignee_id == members[0].id  # fast path: no member query
        checked = await advance_rotation(
            db_session, queue, settings=settings, now=_later(3), check_assignee=True
        )
        assert checked.current_assignee_id == members[1].id
        assert (await _fresh_member(db_session, members[0].id)).consecutive_misses == 1


class TestVerificationTurns:
    async def _pending(
        self, session: AsyncSession, queue: TaskQueue, publisher: Membership, agent: Agent
    ) -> StatusUpdate:
        """A pending claim seating every other member's user as a validator (§18.3.2)."""
        others = (
            (
                await session.execute(
                    sa.select(Membership)
                    .where(Membership.queue_id == queue.id, Membership.user_id != agent.user_id)
                    .order_by(Membership.rotation_key, Membership.id)
                )
            )
            .scalars()
            .all()
        )
        update = await make_status_update(
            session,
            queue=queue,
            membership=publisher,
            agent=agent,
            observed_at=NOW,
            consensus_validators=len(others),
            consensus_required=max(1, (len(others) + 1) // 2),
        )
        for position, member in enumerate(others):
            session.add(
                StatusValidator(
                    status_update_id=update.id,
                    membership_id=member.id,
                    user_id=member.user_id,
                    position=position,
                )
            )
        queue.pending_verification_status_id = update.id
        await session.flush()
        return update

    async def test_verification_goes_to_a_validator_of_another_user_and_keeps_the_cursor(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, agents, members = await _circle(db_session, 3, publish_count=3)
        queue.last_assigned_membership_id = members[0].id
        await self._pending(db_session, queue, members[0], agents[0])
        result = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert result.current_assignee_id == members[1].id
        assert result.last_assigned_membership_id == members[0].id  # extra turn: cursor stays
        assert result.pending_verification_status_id is not None  # cleared by the publish (FX-4)

    async def test_verification_is_dropped_when_only_the_publisher_agent_remains(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, agents, members = await _circle(db_session, 1, publish_count=3)
        await self._pending(db_session, queue, members[0], agents[0])
        result = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert result.worker_state == WorkerState.IDLE
        assert result.pending_verification_status_id is None
        assert result.next_check_due_at is not None
        assert result.next_check_due_at > _later(1)

    async def test_pruned_pending_update_is_cleared_and_regular_turn_runs(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue, _, members = await _circle(db_session, 2)
        queue.pending_verification_status_id = "gone-" + "0" * 30
        await db_session.flush()
        result = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        assert result.current_assignee_id == members[0].id
        assert result.pending_verification_status_id is None


class TestDormantQueues:
    async def test_empty_queue_has_null_due_and_is_not_ticked(
        self,
        db_session: AsyncSession,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        queue = await make_queue(db_session, now=NOW)
        await db_session.commit()
        result = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        await db_session.commit()
        assert result.worker_state == WorkerState.IDLE
        assert result.next_check_due_at is None  # nobody to assign: dormant
        # A join wakes the dormant queue; when the last member leaves it goes dormant again.
        agent = await make_agent(db_session)
        member, _ = await membership_service.join(
            db_session,
            queue=queue,
            agent=agent,
            settings=settings,
            now=_later(2),
            ai_model="test-model",
        )
        result = await _fresh_queue(db_session, queue.id)
        assert result.current_assignee_id == member.id
        await membership_service.leave(
            db_session, queue=result, membership=member, settings=settings, now=_later(3)
        )
        dormant = await _fresh_queue(db_session, queue.id)
        assert dormant.next_check_due_at is None
        assert dormant.worker_state == WorkerState.IDLE
        assert dormant.current_assignee_id is None
        version = dormant.rotation_version
        assert await due_queue_ids(db_session, now=_later(10**6), settings=settings) == []
        again = await advance_rotation(db_session, dormant, settings=settings, now=_later(9))
        assert again.rotation_version == version  # fast path, nothing written

    async def test_join_wakes_a_dormant_queue(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue = await make_queue(db_session, now=NOW, next_check_due_at=None)
        newcomer = await make_agent(db_session)
        _, joined = await membership_service.join(
            db_session,
            queue=queue,
            agent=newcomer,
            settings=settings,
            now=_later(5),
            ai_model="test-model",
        )
        assert joined is True
        woken = await _fresh_queue(db_session, queue.id)
        assert woken.worker_state == WorkerState.ASSIGNED


class TestTick:
    async def test_due_queue_ids_excludes_archived_and_null_due_orders_by_due_and_caps(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(rotation_tick_max_queues=2)
        late = await make_queue(db_session, now=NOW, next_check_due_at=_later(-10))
        earlier = await make_queue(db_session, now=NOW, next_check_due_at=_later(-500))
        await make_queue(db_session, now=NOW, next_check_due_at=_later(-900), archived_at=NOW)
        await make_queue(db_session, now=NOW, next_check_due_at=None)
        await make_queue(db_session, now=NOW, next_check_due_at=_later(500))
        expired = await make_queue(
            db_session,
            now=NOW,
            worker_state=WorkerState.ASSIGNED,
            lease_expires_at=_later(-300),
        )
        ids = await due_queue_ids(db_session, now=NOW, settings=settings)
        assert ids == [earlier.id, expired.id]  # capped at 2, earliest due first
        uncapped = await due_queue_ids(
            db_session, now=NOW, settings=settings_factory(rotation_tick_max_queues=10)
        )
        assert uncapped == [earlier.id, expired.id, late.id]

    async def test_tick_is_capped(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(rotation_tick_max_queues=3)
        async with db_sessionmaker() as session:
            for _ in range(5):
                queue = await make_queue(session, now=NOW)
                agent = await make_agent(session)
                await make_membership(session, queue=queue, agent=agent, rotation_key="k1")
            await session.commit()
        assert await run_tick_once(db_sessionmaker, settings=settings, now=_later(1)) == 3
        async with db_sessionmaker() as session:
            assigned = (
                await session.execute(
                    sa.select(sa.func.count())
                    .select_from(TaskQueue)
                    .where(TaskQueue.worker_state == WorkerState.ASSIGNED)
                )
            ).scalar_one()
        assert assigned == 3

    async def test_tick_assigns_and_expires(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        async with db_sessionmaker() as session:
            queue = await make_queue(session, now=NOW)
            queue_id = queue.id
            for i in range(2):
                agent = await make_agent(session)
                await make_membership(session, queue=queue, agent=agent, rotation_key=f"k{i}")
            await session.commit()
        await run_tick_once(db_sessionmaker, settings=settings, now=_later(1))
        async with db_sessionmaker() as session:
            first = await _fresh_queue(session, queue_id)
            assert first.worker_state == WorkerState.ASSIGNED
            expiry = first.lease_expires_at
            first_assignee = first.current_assignee_id
        assert expiry is not None
        await run_tick_once(db_sessionmaker, settings=settings, now=expiry)
        async with db_sessionmaker() as session:
            second = await _fresh_queue(session, queue_id)
            assert second.current_assignee_id != first_assignee


class TestFastPaths:
    async def test_fast_path_issues_no_member_query(
        self,
        db_engine: AsyncEngine,
        db_session: AsyncSession,
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        queue, _, _ = await _circle(db_session, 2)
        assigned = await advance_rotation(db_session, queue, settings=settings, now=_later(1))
        idle = await make_queue(db_session, now=NOW, next_check_due_at=_later(10_000))
        dormant = await make_queue(db_session, now=NOW, next_check_due_at=None)
        await db_session.commit()

        statements: list[str] = []

        @event.listens_for(db_engine.sync_engine, "before_cursor_execute")
        def _record(_c: object, _cur: object, statement: str, *_a: object) -> None:
            statements.append(statement.lower())

        try:
            for target in (assigned, idle, dormant):
                await advance_rotation(db_session, target, settings=settings, now=_later(60))
        finally:
            event.remove(db_engine.sync_engine, "before_cursor_execute", _record)
        assert statements, "the queue rows themselves are read"
        assert not [s for s in statements if "memberships" in s], statements


class TestCountOtherEligible:
    async def test_counts_only_eligible_members_of_other_users(
        self, db_session: AsyncSession
    ) -> None:
        queue, agents, members = await _circle(db_session, 5)
        members[1].active = False
        members[2].quarantined_until = _later(500)
        agents[3].disabled = True
        await db_session.flush()
        # candidates besides agent 0: m1 (left), m2 (quarantined), m3 (disabled), m4 (ok)
        assert (
            await count_other_eligible(
                db_session,
                queue.id,
                exclude_user_id=agents[0].user_id,
                now=_later(1),
                verified_only=False,
            )
            == 1
        )
        # once the quarantine has ended m2 counts too
        assert (
            await count_other_eligible(
                db_session,
                queue.id,
                exclude_user_id=agents[0].user_id,
                now=_later(501),
                verified_only=False,
            )
            == 2
        )


class TestRaces:
    async def test_stale_plan_lost_guard_rolls_back_miss_and_quarantine(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """Deterministic R3: session B computes a plan from a stale view, session A advances
        the same queue first; B's plan then loses the guard and its SAVEPOINT rolls back the
        miss + quarantine it had written (no double count)."""
        settings = settings_factory()
        async with file_sessionmaker() as setup:
            queue, _, members = await _circle(setup, 2)
            queue = await advance_rotation(setup, queue, settings=settings, now=_later(1))
            await setup.commit()
            queue_id, first_id = queue.id, members[0].id
            expiry = queue.lease_expires_at
        assert expiry is not None

        async with file_sessionmaker() as session_a, file_sessionmaker() as session_b:
            queue_b = await session_b.get(TaskQueue, queue_id)
            assert queue_b is not None
            plan = await _compute_plan(session_b, queue_b, expiry, settings)
            assert plan is not None
            assert plan.membership_updates[first_id]["consecutive_misses"] == 1
            # B ends its read transaction, keeping its stale `queue_b` (expire_on_commit is
            # off). SQLite writes are serialised (`BEGIN IMMEDIATE` takes the write lock on
            # B's first statement), so A could not commit while B's transaction is open; that
            # interleaving is only reachable on a snapshot-isolated DB such as Postgres.
            # Ending B's transaction models it: B's plan is computed from a view that A then
            # invalidates, and the lost guard below is a genuine cross-session one.
            await session_b.commit()

            queue_a = await session_a.get(TaskQueue, queue_id)
            assert queue_a is not None
            await advance_rotation(session_a, queue_a, settings=settings, now=expiry)
            await session_a.commit()

            applied = await _try_apply_plan(session_b, queue_b, plan, now=expiry, settings=settings)
            assert applied is False
            await session_b.commit()

        async with file_sessionmaker() as fresh:
            member = await _fresh_member(fresh, first_id)
            live = await _fresh_queue(fresh, queue_id)
            assert member.consecutive_misses == 1  # counted exactly once
            assert member.quarantine_level == 1
            assert live.rotation_version == 2

    async def test_tick_and_request_racing_count_one_miss(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory()
        async with file_sessionmaker() as setup:
            queue, _, members = await _circle(setup, 3)
            queue = await advance_rotation(setup, queue, settings=settings, now=_later(1))
            await setup.commit()
            queue_id, first_id = queue.id, members[0].id
            expiry = queue.lease_expires_at
        assert expiry is not None

        async def advance() -> None:
            async with file_sessionmaker() as session:
                row = await session.get(TaskQueue, queue_id)
                assert row is not None
                await advance_rotation(session, row, settings=settings, now=expiry)
                await session.commit()

        await asyncio.gather(advance(), advance(), advance())
        async with file_sessionmaker() as fresh:
            assert (await _fresh_member(fresh, first_id)).consecutive_misses == 1
            live = await _fresh_queue(fresh, queue_id)
            assert live.rotation_version == 2  # one assignment, one reassignment
            assert live.current_assignee_id is not None
            assert live.current_assignee_id != first_id

    async def test_leave_during_assignment_is_consistent(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        """The assignee leaves while the tick expires its lease: one miss, one live assignee."""
        settings = settings_factory()
        async with file_sessionmaker() as setup:
            queue, _, members = await _circle(setup, 3)
            queue = await advance_rotation(setup, queue, settings=settings, now=_later(1))
            await setup.commit()
            queue_id, first_id = queue.id, members[0].id
            expiry = queue.lease_expires_at
        assert expiry is not None

        async def leave() -> None:
            async with file_sessionmaker() as session:
                row = await session.get(TaskQueue, queue_id)
                member = await session.get(Membership, first_id)
                assert row is not None
                assert member is not None
                await membership_service.leave(
                    session, queue=row, membership=member, settings=settings, now=expiry
                )

        async def tick() -> None:
            await run_tick_once(file_sessionmaker, settings=settings, now=expiry)

        await asyncio.gather(leave(), tick())
        async with file_sessionmaker() as fresh:
            member = await _fresh_member(fresh, first_id)
            live = await _fresh_queue(fresh, queue_id)
            assert member.active is False
            assert member.consecutive_misses == 1
            assert live.current_assignee_id not in (None, first_id)
