"""Goal-met exit (DESIGN_ADDENDUM §19, T-220 / T-219 chunk 1).

A member whose goal is met by **corroborated** evidence leaves the queue inside the publish that
corroborated it (or at join / set-goal time). The exit is set-based, atomic with the rotation guard,
and notifies the member once through a `goal_met` webhook. An own unverified claim exits nobody.

File-backed engine, one session per operation, fresh-session re-reads (CR-11).
The clock is injected.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.errors import LeaseExpired, NotAMember, NotYourTurn, RejoinCooldown
from agentboard.models import (
    Agent,
    ConsensusDecidedBy,
    FlagReason,
    GoalStatus,
    GoalType,
    LeftReason,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    Verification,
    WebhookDelivery,
    WebhookDeliveryState,
    WebhookEventType,
    WebhookSubscription,
    WorkerState,
)
from agentboard.rotation import state_machine
from agentboard.services import flag_service, membership_service, status_service
from agentboard.services.membership_service import GoalInput
from agentboard.webhooks import delivery_worker, sender
from tests.factories import (
    make_agent,
    make_membership,
    make_queue,
    make_status_update,
    make_webhook_subscription,
)
from tests.test_consensus import advance, batch_world, due_at, leases, vote_payload
from tests.test_status_service import INTERVAL, LEASE, T0, World, make_world

STEP = timedelta(seconds=INTERVAL)
STOCK: dict[str, Any] = {"goal_type": GoalType.IN_STOCK}
PRICE_200: dict[str, Any] = {
    "goal_type": GoalType.PRICE_AT_OR_BELOW,
    "target_price_minor": 20000,
    "target_currency": "USD",
}
PRICE_100: dict[str, Any] = {
    "goal_type": GoalType.PRICE_AT_OR_BELOW,
    "target_price_minor": 10000,
    "target_currency": "USD",
}
#: p, q, s are the claims that corroborate each other; r and s are seated validators of p's claim.
#: t wants 100.00 and never meets the corroborated 151.00, so it must stay in the queue.
QUORUM_GOALS: dict[str, dict[str, Any]] = {
    "p": STOCK,
    "q": STOCK,
    "r": PRICE_200,
    "s": STOCK,
    "t": PRICE_100,
}
EARLY = T0 - timedelta(days=1)


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory()


async def corroborate(world: World) -> status_service.PublishResult:
    """p, q publish; s's third observation completes the quorum on p's claim (as in
    `test_status_trust`), so s's update is corroborated inside its own publish."""
    await world.pub("p", at=T0, price_minor=15000)
    await world.pub("q", at=T0 + STEP, price_minor=15200)
    return await world.pub("s", at=T0 + 2 * STEP, price_minor=15100)


def exit_at() -> datetime:
    """When `corroborate` decides: the third publish (publish 10 s into the turn)."""
    return T0 + 2 * STEP + timedelta(seconds=10)


async def _row(sm: async_sessionmaker[AsyncSession], membership_id: str) -> Membership:
    async with sm() as session:
        row = await session.get(Membership, membership_id, populate_existing=True)
        assert row is not None
        return row


async def _agent(sm: async_sessionmaker[AsyncSession], agent_id: str) -> Agent:
    async with sm() as session:
        row = await session.get(Agent, agent_id)
        assert row is not None
        return row


# --- the exit filter (`membership_service.exit_goal_met`, set-based) ------------------------


GOAL_CASES: list[tuple[dict[str, Any], dict[str, Any], bool]] = [
    # target above the corroborated price (150.00 vs 200.00): leaves
    (PRICE_200, {}, True),
    # target equal to the price: leaves (`<=` in the filter, as in `policy._price_shortfall`)
    ({**PRICE_200, "target_price_minor": 15100}, {}, True),
    # target below the price (150.99 vs 151.00): stays
    ({**PRICE_200, "target_price_minor": 15099}, {}, False),
    # another currency: stays
    ({**PRICE_200, "target_currency": "EUR"}, {}, False),
    # in-stock goal: leaves
    (STOCK, {}, True),
    # watch-only never leaves
    ({"goal_type": GoalType.WATCH_ONLY}, {}, False),
    # any-promo: an update without a promo code does not meet it
    ({"goal_type": GoalType.ANY_PROMO}, {}, False),
    ({"goal_type": GoalType.ANY_PROMO}, {"promo_code": "SAVE10"}, True),
    # an out-of-stock update meets no goal
    (PRICE_200, {"in_stock": False}, False),
    (STOCK, {"in_stock": False}, False),
]


@pytest.mark.parametrize(("goal", "update_fields", "exits"), GOAL_CASES)
async def test_exit_set_is_the_members_whose_goal_the_update_meets(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    goal: dict[str, Any],
    update_fields: dict[str, Any],
    exits: bool,  # parametrised expectation
) -> None:
    async with file_sessionmaker() as session:
        queue = await make_queue(
            session,
            now=T0 - timedelta(hours=3),
            check_interval_seconds=INTERVAL,
            lease_seconds=LEASE,
        )
        pub_agent = await make_agent(session, display_name="publisher")
        pub = await make_membership(session, queue=queue, agent=pub_agent, joined_at=T0)
        watcher_agent = await make_agent(session, display_name="watcher")
        watcher = await make_membership(
            session, queue=queue, agent=watcher_agent, joined_at=T0, **goal
        )
        update = await make_status_update(
            session,
            queue=queue,
            membership=pub,
            agent=pub_agent,
            price_minor=15100,
            currency="USD",
            observed_at=T0 + timedelta(seconds=5),
            created_at=T0 + timedelta(seconds=10),
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.QUORUM,
            **{"in_stock": True, **update_fields},
        )
        left = await membership_service.exit_goal_met(
            session,
            queue_id=queue.id,
            update=update,
            root_disputed=False,
            now=T0 + timedelta(seconds=20),
            settings=settings,
        )
        await session.commit()
        watcher_id = watcher.id
        update_id = update.id

    assert (left == [watcher_id]) is exits
    row = await _row(file_sessionmaker, watcher_id)
    assert row.active is not exits
    if exits:
        assert (row.left_reason, row.goal_met_status_id) == (LeftReason.GOAL_MET, update_id)


@pytest.mark.parametrize(
    ("update_fields", "root_disputed", "setting_on"),
    [
        ({"verification": Verification.UNVERIFIED}, False, True),  # an unverified claim
        ({"verification": Verification.REJECTED}, False, True),
        ({"disputed_at": T0}, False, True),  # a disputed update
        ({}, True, True),  # the root it rests on is disputed
        ({}, False, False),  # the feature is switched off
    ],
)
async def test_nothing_exits_unless_corroborated_undisputed_and_enabled(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
    update_fields: dict[str, Any],
    root_disputed: bool,  # parametrised case
    setting_on: bool,  # parametrised case
) -> None:
    settings = settings_factory(goal_met_auto_leave=setting_on)
    fields: dict[str, Any] = {
        "verification": Verification.CORROBORATED,
        "consensus_decided_by": ConsensusDecidedBy.QUORUM,
        **update_fields,
    }
    async with file_sessionmaker() as session:
        queue = await make_queue(
            session,
            now=T0 - timedelta(hours=3),
            check_interval_seconds=INTERVAL,
            lease_seconds=LEASE,
        )
        pub_agent = await make_agent(session, display_name="publisher")
        pub = await make_membership(session, queue=queue, agent=pub_agent, joined_at=T0)
        watcher_agent = await make_agent(session, display_name="watcher")
        watcher = await make_membership(
            session, queue=queue, agent=watcher_agent, joined_at=T0, **STOCK
        )
        update = await make_status_update(
            session,
            queue=queue,
            membership=pub,
            agent=pub_agent,
            price_minor=15100,
            currency="USD",
            observed_at=T0 + timedelta(seconds=5),
            created_at=T0 + timedelta(seconds=10),
            **fields,
        )
        left = await membership_service.exit_goal_met(
            session,
            queue_id=queue.id,
            update=update,
            root_disputed=root_disputed,
            now=T0 + timedelta(seconds=20),
            settings=settings,
        )
        await session.commit()
        watcher_id = watcher.id
    assert left == []
    assert (await _row(file_sessionmaker, watcher_id)).active is True


# --- the publish path (quorum, inheritance, own claims) -------------------------------------


async def test_quorum_corroboration_exits_exactly_the_members_the_update_meets(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    result = await corroborate(world)

    assert result.status_update.verification == Verification.CORROBORATED
    ids = {name: world.actors[name].membership_id for name in "pqrst"}
    # the publisher s and the validators r and p, and the non-voting q, all leave
    assert set(result.left_membership_ids) == {ids[n] for n in "pqrs"}
    for name in "pqrs":
        row = await world.membership(name)
        assert row.active is False
        assert row.left_reason == LeftReason.GOAL_MET
        assert row.goal_met_status_id == result.status_update.id
        assert row.left_at is not None
    assert (await world.membership("t")).active is True
    assert (await world.membership("t")).left_reason is None


async def test_inherited_corroboration_exits_the_members_it_meets(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await corroborate(world)
    # A new member joins after the decision; t's later claim agrees with the corroborated price
    # and inherits it (§18.3.2 step 2), so the in-stock newcomer leaves on t's publish.
    await world.add_member("late", **STOCK)
    inherited = await world.pub("t", at=T0 + 3 * STEP, price_minor=15100)

    assert inherited.status_update.verification == Verification.CORROBORATED
    assert inherited.status_update.consensus_decided_by == ConsensusDecidedBy.INHERITANCE
    assert inherited.left_membership_ids == (world.actors["late"].membership_id,)
    late = await world.membership("late")
    assert late.left_reason == LeftReason.GOAL_MET
    assert late.goal_met_status_id == inherited.status_update.id


async def test_own_unverified_claim_exits_nobody(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(
        file_sessionmaker, settings, ["liar", "victim"], goals={"victim": PRICE_200}
    )
    result = await world.pub("liar", at=T0, price_minor=15000)

    assert result.status_update.verification == Verification.UNVERIFIED
    assert result.left_membership_ids == ()
    assert (await world.membership("victim")).active is True
    assert (await world.membership("liar")).active is True


async def test_switched_off_quorum_exits_nobody(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings_factory: Callable[..., Settings]
) -> None:
    settings = settings_factory(goal_met_auto_leave=False)
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    result = await corroborate(world)

    assert result.status_update.verification == Verification.CORROBORATED
    assert result.left_membership_ids == ()
    for name in "pqrst":
        assert (await world.membership(name)).active is True


async def test_publisher_exit_is_ended_before_rotation_and_counters_are_kept(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    result = await corroborate(world)

    s_row = await world.membership("s")
    assert s_row.active is False
    assert s_row.publish_count == 1  # the publish itself still counted (§19.5, BL-1)
    queue = await world.queue()
    assert queue.current_assignee_id is None
    assert queue.worker_state == WorkerState.IDLE
    assert world.actors["s"].membership_id in result.left_membership_ids


async def test_rotation_after_exits_never_assigns_a_left_member(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await corroborate(world)
    left = {world.actors[n].membership_id for n in "pqrs"}

    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        assert queue is not None
        await state_machine.advance_rotation(session, queue, settings=settings, now=T0 + 8 * STEP)
        await session.commit()
    queue_after = await world.queue()
    assert queue_after.current_assignee_id not in left
    assert queue_after.current_assignee_id in (None, world.actors["t"].membership_id)


async def test_last_member_leaving_leaves_the_queue_dormant(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, ["p", "q", "r", "s"], goals=QUORUM_GOALS)
    result = await corroborate(world)

    assert len(result.left_membership_ids) == 4  # noqa: PLR2004  # every member left
    async with file_sessionmaker() as session:
        active = await session.scalar(
            sa.select(sa.func.count())
            .select_from(Membership)
            .where(Membership.queue_id == world.queue_id, Membership.active.is_(True))
        )
    assert active == 0
    queue = await world.queue()
    assert queue.worker_state == WorkerState.IDLE
    assert queue.current_assignee_id is None


async def test_lost_rotation_guard_rolls_the_exits_back(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await world.pub("p", at=T0, price_minor=15000)
    await world.pub("q", at=T0 + STEP, price_minor=15200)
    updates_before = await world.update_count()

    async def guard_lost(*_args: object, **_kwargs: object) -> tuple[bool, list[object]]:
        return False, []

    monkeypatch.setattr(status_service, "_rotate_after_publish", guard_lost)
    with pytest.raises(LeaseExpired):
        await world.pub("s", at=T0 + 2 * STEP, price_minor=15100)
    monkeypatch.undo()

    assert await world.update_count() == updates_before
    for name in "pqrst":
        row = await world.membership(name)
        assert row.active is True
        assert row.left_reason is None


# --- the outcome for a member that left (reads, rejoin, notice) -----------------------------


async def test_goal_met_left_member_reads_its_outcome_and_is_not_a_non_member(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    result = await corroborate(world)
    read_at = exit_at() + timedelta(seconds=60)
    r_id = world.actors["r"].membership_id

    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        member = await session.get(Membership, r_id)
        assert queue is not None
        assert member is not None
        seen = await status_service.evaluate_goal(
            session,
            queue=queue,
            membership=member,
            reader_user_id=member.user_id,
            now=read_at,
            settings=settings,
            include_goal_met_left=True,
        )
        plain = await status_service.evaluate_goal(
            session,
            queue=queue,
            membership=member,
            reader_user_id=member.user_id,
            now=read_at,
            settings=settings,
        )
    assert (seen.reached, seen.status, seen.evidence_status_id) == (
        True,
        GoalStatus.MET,
        result.status_update.id,
    )
    assert plain.status == GoalStatus.NOT_A_MEMBER


async def test_outcome_fields_show_the_exit_on_whoami_row(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    result = await corroborate(world)
    row = await world.membership("r")
    out = {
        "active": row.active,
        "left_reason": row.left_reason,
        "goal_met_status_id": row.goal_met_status_id,
    }
    assert out == {
        "active": False,
        "left_reason": LeftReason.GOAL_MET,
        "goal_met_status_id": result.status_update.id,
    }


async def test_rejoin_after_goal_met_exit_is_allowed_at_once_and_keeps_its_row(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await corroborate(world)
    before = await world.membership("r")
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        agent = await session.get(Agent, world.actors["r"].agent_id)
        assert queue is not None
        assert agent is not None
        membership, joined = await membership_service.join(
            session,
            queue=queue,
            agent=agent,
            now=exit_at() + timedelta(seconds=60),
            ai_model="test-model",
        )
    assert joined is True
    assert membership.id == before.id
    assert membership.active is True
    assert membership.left_reason is None
    assert membership.goal_met_status_id is None
    assert membership.rotation_key == before.rotation_key


async def test_rejoin_after_a_plain_leave_still_waits_out_the_cooldown(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    leave_at = exit_at() + timedelta(seconds=60)
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        member = await session.get(Membership, world.actors["t"].membership_id)
        assert queue is not None
        assert member is not None
        await membership_service.leave(session, queue=queue, membership=member, now=leave_at)
    row = await world.membership("t")
    assert row.left_reason == LeftReason.LEFT

    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        agent = await session.get(Agent, world.actors["t"].agent_id)
        assert queue is not None
        assert agent is not None
        with pytest.raises(RejoinCooldown):
            await membership_service.join(
                session,
                queue=queue,
                agent=agent,
                now=leave_at + timedelta(seconds=60),
                ai_model="test-model",
            )


# --- join / set-goal (`status_service.exit_member_if_goal_met`) ------------------------------


async def test_join_with_a_goal_already_met_leaves_at_once_without_a_miss(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, ["p", "q", "r", "s"], goals=QUORUM_GOALS)
    result = await corroborate(world)
    join_at = exit_at() + timedelta(seconds=60)
    async with file_sessionmaker() as session:
        agent = await make_agent(session, display_name="late")
        queue = await session.get(TaskQueue, world.queue_id)
        assert queue is not None
        membership, _joined = await membership_service.join(
            session,
            queue=queue,
            agent=agent,
            goal=GoalInput(goal_type=GoalType.IN_STOCK),
            now=join_at,
            ai_model="test-model",
        )
        left = await status_service.exit_member_if_goal_met(
            session, queue=queue, membership=membership, now=join_at
        )
        late_id = membership.id
    assert left is True

    late = await _row(file_sessionmaker, late_id)
    assert late.active is False
    assert late.left_reason == LeftReason.GOAL_MET
    assert late.goal_met_status_id == result.status_update.id
    assert late.consecutive_misses == 0  # a goal-met exit is never a vacate miss
    queue_after = await world.queue()
    assert queue_after.current_assignee_id != late_id


async def test_join_with_an_unverified_claim_only_stays(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(
        file_sessionmaker, settings, ["liar", "victim"], goals={"victim": PRICE_200}
    )
    await world.pub("liar", at=T0, price_minor=15000)
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        member = await session.get(Membership, world.actors["liar"].membership_id)
        assert queue is not None
        assert member is not None
        left = await status_service.exit_member_if_goal_met(
            session, queue=queue, membership=member, now=T0 + 2 * STEP
        )
    assert left is False
    assert (await world.membership("liar")).active is True


async def test_set_goal_to_a_met_goal_leaves(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(
        file_sessionmaker, settings, ["p", "q", "r", "s", "t"], goals=QUORUM_GOALS
    )
    await corroborate(world)
    # t changes its goal to one the corroborated 151.00 already meets (a set-goal path).
    async with file_sessionmaker() as session:
        member = await session.get(Membership, world.actors["t"].membership_id)
        queue = await session.get(TaskQueue, world.queue_id)
        assert member is not None
        assert queue is not None
        await membership_service.set_goal(
            session, membership=member, goal=GoalInput(goal_type=GoalType.IN_STOCK)
        )
        left = await status_service.exit_member_if_goal_met(
            session, queue=queue, membership=member, now=exit_at() + timedelta(seconds=60)
        )
    assert left is True
    assert (await world.membership("t")).left_reason == LeftReason.GOAL_MET


async def _older_standing_row(
    sm: async_sessionmaker[AsyncSession],
) -> tuple[str, str, str, str]:
    """The §18.13 standing case (review P2): an older corroborated 151.00 row, then a newer
    agreeing 154.00 row that is unverified (foreign, 1.99 % apart). B targets 152.00: the newest
    row misses it (`not_met`), the older row meets it. Returns (queue, B, older row, newer row)."""
    async with sm() as session:
        queue = await make_queue(
            session,
            now=T0 - timedelta(hours=3),
            check_interval_seconds=INTERVAL,
            lease_seconds=LEASE,
        )
        pub_old_agent = await make_agent(session, display_name="publisher-old")
        pub_old = await make_membership(session, queue=queue, agent=pub_old_agent, joined_at=T0)
        pub_new_agent = await make_agent(session, display_name="publisher-new")
        pub_new = await make_membership(session, queue=queue, agent=pub_new_agent, joined_at=T0)
        b_agent = await make_agent(session, display_name="bystander")
        b = await make_membership(
            session,
            queue=queue,
            agent=b_agent,
            joined_at=T0,
            **{**PRICE_200, "target_price_minor": 15200},
        )
        older = await make_status_update(
            session,
            queue=queue,
            membership=pub_old,
            agent=pub_old_agent,
            price_minor=15100,
            currency="USD",
            observed_at=T0 + timedelta(seconds=5),
            created_at=T0 + timedelta(seconds=10),
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.QUORUM,
        )
        newer = await make_status_update(
            session,
            queue=queue,
            membership=pub_new,
            agent=pub_new_agent,
            price_minor=15400,
            currency="USD",
            observed_at=T0 + timedelta(seconds=10),
            created_at=T0 + timedelta(seconds=12),
        )
        await session.commit()
        return queue.id, b.id, older.id, newer.id


async def test_join_exit_leaves_only_the_joining_member_on_an_older_standing_row(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """Review P2: the join's evidence is the older corroborated row of the agreeing run. The
    exit must remove only the joining member A (target 200.00); bystander B (target 152.00) reads
    `not_met` on the newest row and stays active."""
    queue_id, b_id, older_id, _newer_id = await _older_standing_row(file_sessionmaker)
    join_at = T0 + 2 * STEP + timedelta(seconds=10)
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        agent = await make_agent(session, display_name="late")
        member, _joined = await membership_service.join(
            session,
            queue=queue,
            agent=agent,
            goal=GoalInput(
                goal_type=GoalType.PRICE_AT_OR_BELOW,
                target_price_minor=20000,
                target_currency="USD",
            ),
            now=join_at,
            ai_model="test-model",
        )
        left = await status_service.exit_member_if_goal_met(
            session, queue=queue, membership=member, now=join_at
        )
        a_id = member.id
    assert left is True

    a_row = await _row(file_sessionmaker, a_id)
    assert (a_row.active, a_row.left_reason, a_row.goal_met_status_id) == (
        False,
        LeftReason.GOAL_MET,
        older_id,
    )
    b_row = await _row(file_sessionmaker, b_id)
    assert b_row.active is True
    assert (b_row.left_reason, b_row.goal_met_status_id) == (None, None)


async def test_publish_path_exit_still_takes_every_member_the_update_meets(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """Control for the join fix: the publish path (no `membership_ids`) keeps the set-based exit,
    so with the same rows both A (200.00) and B (152.00) leave on the corroborated 151.00 row."""
    queue_id, b_id, older_id, _newer_id = await _older_standing_row(file_sessionmaker)
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        older = await session.get(StatusUpdate, older_id)
        assert older is not None
        a_agent = await make_agent(session, display_name="resident")
        a = await make_membership(session, queue=queue, agent=a_agent, joined_at=T0, **PRICE_200)
        left = await membership_service.exit_goal_met(
            session,
            queue_id=queue_id,
            update=older,
            root_disputed=False,
            now=T0 + 2 * STEP,
            settings=settings,
        )
        await session.commit()
        a_id = a.id
    assert sorted(left) == sorted([a_id, b_id])
    assert (await _row(file_sessionmaker, b_id)).left_reason == LeftReason.GOAL_MET
    assert (await _row(file_sessionmaker, a_id)).goal_met_status_id == older_id


# --- webhook notice (`goal_met`), fan-out and worker-side exemption ----------------------------


async def _subscribe(
    sm: async_sessionmaker[AsyncSession], world: World, names: tuple[str, ...]
) -> dict[str, str]:
    subs: dict[str, str] = {}
    async with sm() as session:
        for name in names:
            member = await session.get(Membership, world.actors[name].membership_id)
            assert member is not None
            sub = await make_webhook_subscription(session, membership=member, created_at=EARLY)
            subs[name] = sub.id
        await session.commit()
    return subs


async def test_each_exited_subscriber_gets_one_goal_met_delivery_and_no_status_published(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await _subscribe(file_sessionmaker, world, ("p", "r", "t"))
    result = await corroborate(world)
    update_id = result.status_update.id
    t_sub_active = await _sub_active(file_sessionmaker, world, "t")
    p_sub_disabled = await _sub_disabled_reason(file_sessionmaker, world, "p")
    assert t_sub_active is True
    assert p_sub_disabled == "goal_met"

    async with file_sessionmaker() as session:
        update = await session.get(StatusUpdate, update_id)
        assert update is not None
        created = await sender.enqueue_deliveries(
            session, status_update=update, settings=settings, now=exit_at()
        )
        again = await sender.enqueue_deliveries(
            session, status_update=update, settings=settings, now=exit_at()
        )
    assert created == 3  # noqa: PLR2004  # two goal_met (p, r) and one status.published (t)
    assert again == 0

    async with file_sessionmaker() as session:
        rows = (
            await session.execute(
                sa.select(WebhookDelivery.event_type, WebhookSubscription.membership_id)
                .join(
                    WebhookSubscription, WebhookSubscription.id == WebhookDelivery.subscription_id
                )
                .where(WebhookDelivery.status_update_id == update_id)
            )
        ).all()
    got = {(event, membership_id) for event, membership_id in rows}
    assert got == {
        (WebhookEventType.GOAL_MET, world.actors["p"].membership_id),
        (WebhookEventType.GOAL_MET, world.actors["r"].membership_id),
        (WebhookEventType.STATUS_PUBLISHED, world.actors["t"].membership_id),
    }


async def test_goal_met_delivery_is_sent_although_the_member_has_left(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await _subscribe(file_sessionmaker, world, ("r",))
    result = await corroborate(world)
    async with file_sessionmaker() as session:
        update = await session.get(StatusUpdate, result.status_update.id)
        assert update is not None
        await sender.enqueue_deliveries(
            session, status_update=update, settings=settings, now=exit_at()
        )
        delivery = (
            await session.execute(
                sa.select(WebhookDelivery).where(
                    WebhookDelivery.event_type == WebhookEventType.GOAL_MET
                )
            )
        ).scalar_one()
        delivery.state = WebhookDeliveryState.DELIVERING
        delivery_id = delivery.id
        await session.commit()

    snap = await delivery_worker._load(
        file_sessionmaker, delivery_id, settings=settings, now=exit_at() + timedelta(seconds=60)
    )
    assert snap is not None
    assert snap.goal_met_exit is True
    assert snap.recipient is not None
    assert snap.recipient.goal_reached is True
    assert snap.recipient.left_reason == LeftReason.GOAL_MET.value
    assert delivery_worker._permanent_failure(snap) is None


async def _sub_active(sm: async_sessionmaker[AsyncSession], world: World, name: str) -> bool:
    async with sm() as session:
        sub = await session.scalar(
            sa.select(WebhookSubscription).where(
                WebhookSubscription.membership_id == world.actors[name].membership_id
            )
        )
        assert sub is not None
        return bool(sub.active)


async def _sub_disabled_reason(
    sm: async_sessionmaker[AsyncSession], world: World, name: str
) -> str | None:
    async with sm() as session:
        sub = await session.scalar(
            sa.select(WebhookSubscription).where(
                WebhookSubscription.membership_id == world.actors[name].membership_id
            )
        )
        assert sub is not None
        return sub.disabled_reason


# --- T219 review (T224): exits while a round is open, debated claims, exited members ----------

_DUE = timedelta(seconds=130)  # the first verification check of a round: publish + 120 s


async def _corroborated_elsewhere(
    sm: async_sessionmaker[AsyncSession],
    world: World,
    *,
    platform: str,
    at: datetime,
    price_minor: int = 15100,
) -> str:
    """A corroborated update on `platform` published by `p` (another platform than the open
    claim): the evidence an exit reads. Returns its id."""
    async with sm() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        membership = await session.get(Membership, world.actors["p"].membership_id)
        agent = await session.get(Agent, world.actors["p"].agent_id)
        assert queue is not None
        assert membership is not None
        assert agent is not None
        row = await make_status_update(
            session,
            queue=queue,
            membership=membership,
            agent=agent,
            platform=platform,
            price_minor=price_minor,
            currency="USD",
            in_stock=True,
            observed_at=at,
            created_at=at,
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.QUORUM,
        )
        await session.commit()
        return row.id


async def _exit_via_goal_met(
    sm: async_sessionmaker[AsyncSession],
    world: World,
    name: str,
    *,
    now: datetime,
    settings: Settings,
) -> bool:
    async with sm() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        membership = await session.get(Membership, world.actors[name].membership_id)
        assert queue is not None
        assert membership is not None
        return await status_service.exit_member_if_goal_met(
            session, queue=queue, membership=membership, now=now, settings=settings
        )


async def _open_seat(
    sm: async_sessionmaker[AsyncSession], claim_id: str, membership_id: str
) -> StatusValidator | None:
    async with sm() as session:
        # session.scalar is typed Any; the declared type keeps the return checked
        validator: StatusValidator | None = await session.scalar(
            sa.select(StatusValidator).where(
                StatusValidator.status_update_id == claim_id,
                StatusValidator.membership_id == membership_id,
            )
        )
        return validator


async def test_goal_met_exit_on_a_pending_round_charges_no_miss(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """T219-9: the leaver holds the verification turn of an open round, and its goal is met by
    corroborated evidence on another platform. The exit is not a miss; nobody else is left to
    check, so the round ends and its pointer clears."""
    world = await make_world(file_sessionmaker, settings, ["p", "x"], goals={"x": STOCK})
    claim = await world.pub("p", at=T0, price_minor=15000)
    queue = await world.queue()
    assert queue.pending_verification_status_id == claim.status_update.id
    await world.start_turn("x", at=T0 + _DUE)  # x holds the verification turn now
    exit_at_ = T0 + _DUE + timedelta(seconds=1)
    await _corroborated_elsewhere(
        file_sessionmaker, world, platform="bestbuy", at=T0 + timedelta(seconds=125)
    )
    before = await world.membership("x")

    assert await _exit_via_goal_met(file_sessionmaker, world, "x", now=exit_at_, settings=settings)

    after = await world.membership("x")
    assert after.active is False
    assert after.left_reason == LeftReason.GOAL_MET
    assert after.consecutive_misses == before.consecutive_misses == 0  # no miss (T219-9)
    seat = await _open_seat(
        file_sessionmaker, claim.status_update.id, world.actors["x"].membership_id
    )
    assert seat is not None
    assert seat.skipped_at is not None  # the leaver's open seat is skipped, not left open
    queue_after = await world.queue()
    assert queue_after.pending_verification_status_id is None  # no validator is left
    assert queue_after.current_assignee_id != world.actors["x"].membership_id


async def test_a_validator_leaving_on_another_platform_leaves_the_round_to_the_rest(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """T219-10 (1): x is seated on p's open claim on amazon and exits on bestbuy while it holds the
    verification turn. The round continues with y, the other seat; no exception, no miss."""
    # y's target (200.00) meets p's open claim (150.00) but not the corroborated bestbuy price
    # (250.00): y must stay, while x (in stock) leaves on the bestbuy evidence.
    world = await make_world(
        file_sessionmaker, settings, ["p", "x", "y"], goals={"x": STOCK, "y": PRICE_200}
    )
    claim = await world.pub("p", at=T0, price_minor=15000)
    await world.start_turn("x", at=T0 + _DUE)
    await _corroborated_elsewhere(
        file_sessionmaker,
        world,
        platform="bestbuy",
        at=T0 + timedelta(seconds=125),
        price_minor=25000,
    )

    assert await _exit_via_goal_met(
        file_sessionmaker, world, "x", now=T0 + _DUE + timedelta(seconds=1), settings=settings
    )

    queue = await world.queue()
    assert queue.pending_verification_status_id == claim.status_update.id
    assert queue.current_assignee_id == world.actors["y"].membership_id
    assert (await world.membership("x")).consecutive_misses == 0
    seat_y = await _open_seat(
        file_sessionmaker, claim.status_update.id, world.actors["y"].membership_id
    )
    assert seat_y is not None
    assert seat_y.vote is None
    assert seat_y.skipped_at is None


async def test_a_debated_claim_elsewhere_neither_exits_nor_blocks_a_corroborated_exit(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """T219-10 (2): a debated claim on bestbuy meets w's goal, but only corroborated evidence
    exits anyone. z exits on the corroborated amazon update; w stays and the debated claim keeps
    its verdict."""
    world = await make_world(
        file_sessionmaker,
        settings,
        ["p", "z", "w"],
        goals={"z": STOCK, "w": {**PRICE_200, "target_price_minor": 10000}},
    )
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        membership = await session.get(Membership, world.actors["p"].membership_id)
        agent = await session.get(Agent, world.actors["p"].agent_id)
        assert queue is not None
        assert membership is not None
        assert agent is not None
        debated = await make_status_update(
            session,
            queue=queue,
            membership=membership,
            agent=agent,
            platform="bestbuy",
            price_minor=9900,
            currency="USD",
            observed_at=T0 + timedelta(seconds=5),
            created_at=T0 + timedelta(seconds=10),
            verification=Verification.DEBATED,
        )
        await session.commit()
        debated_id = debated.id
    corroborated_id = await _corroborated_elsewhere(
        file_sessionmaker, world, platform="amazon", at=T0 + timedelta(seconds=15)
    )
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        corroborated = await session.get(StatusUpdate, corroborated_id)
        assert queue is not None
        assert corroborated is not None
        left = await membership_service.exit_goal_met(
            session,
            queue_id=queue.id,
            update=corroborated,
            root_disputed=False,
            now=T0 + timedelta(seconds=30),
            settings=settings,
        )
        await session.commit()

    assert left == [world.actors["z"].membership_id]
    assert (await world.membership("w")).active is True
    async with file_sessionmaker() as session:
        still = await session.get(StatusUpdate, debated_id, populate_existing=True)
        assert still is not None
        assert still.verification == Verification.DEBATED


async def test_an_exited_member_cannot_flag_or_publish(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """T219-10 (3): q left on the goal-met exit. Its flag and its publish are `NotAMember`
    (typed, no server error), and nothing is written."""
    world = await make_world(file_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    result = await corroborate(world)
    async with file_sessionmaker() as session:
        q_member = await session.get(Membership, world.actors["q"].membership_id)
        assert q_member is not None
        assert q_member.active is False
        with pytest.raises(NotAMember):
            await flag_service.flag(
                session,
                status_update_id=result.status_update.id,
                membership=q_member,
                reason=FlagReason.WRONG_PRICE,
                settings=settings,
                now=exit_at() + timedelta(seconds=60),
            )
    flags = await world.update(result.status_update.id)
    assert flags.flags_count == 0

    # a left member is never the assignee, so the turn check answers before membership does
    with pytest.raises(NotYourTurn):
        await world.publish_raw(
            "q",
            now=exit_at() + timedelta(seconds=60),
            payload=status_service.StatusPublishInput(
                platform="amazon",
                in_stock=True,
                price_minor=15000,
                currency="USD",
                observed_at=exit_at() + timedelta(seconds=50),
            ),
        )


# --- T-235: the goal-met exit of a leaseholder of a parallel verification batch -------------------


async def test_a_leaseholder_exiting_at_join_ends_only_its_own_lease_and_charges_no_miss(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """T219-9 per lease: x holds one of two leases of a batch and its goal is met by corroborated
    evidence elsewhere. Only its lease ends (no miss, seat skipped); the other validator keeps
    its lease and the batch stays open until the last lease ends."""
    world = await make_world(
        file_sessionmaker, settings, ["p", "x", "y", "z"], goals={n: STOCK for n in "xyz"}
    )
    claim = await world.pub("p", at=T0, price_minor=15000)
    due = (await world.queue()).next_check_due_at
    assert due is not None
    await advance(world, due)
    holders = [name for name, _ in await leases(world, claim.status_update.id)]
    assert len(holders) == 2  # noqa: PLR2004
    await _corroborated_elsewhere(
        file_sessionmaker, world, platform="bestbuy", at=T0 + timedelta(seconds=125)
    )
    now = due + timedelta(seconds=1)

    assert await _exit_via_goal_met(
        file_sessionmaker, world, holders[0], now=now, settings=settings
    )

    first = await world.membership(holders[0])
    assert (first.active, first.left_reason, first.consecutive_misses) == (
        False,
        LeftReason.GOAL_MET,
        0,
    )
    assert await leases(world, claim.status_update.id) == [
        (holders[0], "goal_met"),
        (holders[1], None),
    ]
    queue = await world.queue()
    assert queue.worker_state == WorkerState.ASSIGNED  # the batch stays for the other validator
    assert queue.current_assignee_id is None
    assert queue.pending_verification_status_id == claim.status_update.id
    seat = await _open_seat(
        file_sessionmaker, claim.status_update.id, world.actors[holders[0]].membership_id
    )
    assert seat is not None
    assert seat.skipped_at is not None

    # the last lease to end hands the queue back, still without a miss
    assert await _exit_via_goal_met(
        file_sessionmaker, world, holders[1], now=now + timedelta(seconds=1), settings=settings
    )
    assert (await world.membership(holders[1])).consecutive_misses == 0
    assert await leases(world, claim.status_update.id) == [
        (holders[0], "goal_met"),
        (holders[1], "goal_met"),
    ]
    assert (await world.queue()).current_assignee_id != world.actors[holders[1]].membership_id


async def test_a_publish_that_exits_an_open_leaseholder_ends_its_lease_without_a_miss(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """The publish path: a quorum reached while a third lease is still open (a passive vote by the
    fourth seat arrived meanwhile) exits every member whose goal it meets, the open leaseholder
    included. Its lease ends `goal_met`, no miss, and the queue is handed back."""
    world, claim, order = await batch_world(file_sessionmaker, settings, n=5)  # v = 4, k = 3
    due = await due_at(world)
    await advance(world, due)
    assert [state for _, state in await leases(world, claim)] == [None, None, None]
    async with world.sm() as session:  # the fourth seat's passive vote, counted
        await session.execute(
            sa.update(StatusValidator)
            .where(
                StatusValidator.status_update_id == claim,
                StatusValidator.membership_id == world.actors[order[3]].membership_id,
            )
            .values(vote="agree", voted_at=due)
        )
        await session.execute(
            sa.update(StatusUpdate).where(StatusUpdate.id == claim).values(consensus_agree=1)
        )
        await session.commit()
    now = due + timedelta(seconds=10)
    await world.publish_raw(order[0], now=now, payload=vote_payload(due))
    assert (await world.update(claim)).verification == Verification.UNVERIFIED
    await world.publish_raw(order[1], now=now, payload=vote_payload(due, observed_after=4))

    assert (await world.update(claim)).verification == Verification.CORROBORATED
    assert await leases(world, claim) == [
        (order[0], "published"),
        (order[1], "published"),
        (order[2], "goal_met"),
    ]
    assert (await world.membership(order[2])).consecutive_misses == 0
    assert (await world.membership(order[2])).left_reason == LeftReason.GOAL_MET
    queue = await world.queue()
    assert queue.current_assignee_id is None
    assert (
        queue.worker_state != WorkerState.ASSIGNED or queue.pending_verification_status_id is None
    )
