# ruff: noqa: PLR2004 - literal seconds and counts are the expected values in these assertions
"""Long-poll `wait_for_change` (T-219 F1; `services/watch_service.py`, `GET /v1/me/wait`).

The clock and the poll sleep are replaced by `FakeClock`: time moves only when the waiter sleeps,
so no test waits in real time. A sleep hook runs the change the waiter waits for while the waiter
holds no session (the production order too). All databases are in-memory. The pool-of-one tests
prove that no connection is checked out while a wait sleeps.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import AsyncAdaptedQueuePool, QueuePool

from agentboard.api.watch_schemas import WaitOut
from agentboard.config import Settings
from agentboard.db import _install_sqlite_listeners
from agentboard.errors import InvalidCursor, InvalidRequest, NotAMember, QueueNotFound, RateLimited
from agentboard.models import Base, GoalStatus, GoalType, LeftReason, Membership, TaskQueue, User
from agentboard.security.auth import Principal
from agentboard.services import membership_service, watch_service
from agentboard.services.membership_service import GoalInput
from agentboard.services.watch_service import (
    decode_cursor,
    encode_cursor,
    request_shutdown,
    wait_for_change,
)
from tests.api_harness import (
    build_app,
    error_of,
    make_actor,
    make_client,
    principal_for_agent,
    rest_create_queue,
    running_mcp,
)
from tests.factories import make_agent, make_membership, make_queue
from tests.test_consensus import advance, batch_world, due_at
from tests.test_goal_met_exit import QUORUM_GOALS, corroborate, exit_at
from tests.test_mcp_tools import Mcp
from tests.test_status_service import LEASE, T0, make_world

POLL = 1.0
MISSING_QUEUE = "00000000-0000-0000-0000-000000000000"


class FakeClock:
    """`watch_service._clock` and `_sleep`. Time moves only when the waiter sleeps; each sleep runs
    the next queued action first (the change the waiter is waiting for)."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []
        self.actions: list[Callable[[], Awaitable[object]]] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        if self.actions:
            await self.actions.pop(0)()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(watch_service, "_sleep", fake.sleep)
    monkeypatch.setattr(watch_service, "_clock", fake.clock)
    return fake


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory(wait_poll_seconds=POLL)


@pytest.fixture(autouse=True)
def _clear_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(watch_service._CONTROL, "shutting_down", False)


def at(seconds: float) -> datetime:
    """The instant `seconds` after the fixture epoch `T0`."""
    return T0 + timedelta(seconds=seconds)


async def principal_of(sessions: async_sessionmaker[AsyncSession], agent_id: str) -> Principal:
    async with sessions() as session:
        return await principal_for_agent(session, agent_id)


async def membership_row(
    sessions: async_sessionmaker[AsyncSession], membership_id: str
) -> Membership:
    async with sessions() as session:
        row = await session.get(Membership, membership_id, populate_existing=True)
        assert row is not None
        return row


def only(out: WaitOut) -> Any:
    (entry,) = out.events
    return entry


# --------------------------------------------------------------------------- state (no since)


async def test_state_without_since_lists_the_membership_at_once(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    alice = world.actors["alice"]
    principal = await principal_of(db_sessionmaker, alice.agent_id)

    out = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    assert out.event == "state"
    assert clock.sleeps == []
    entry = only(out)
    assert entry.kind == "state"
    assert entry.membership_id == alice.membership_id
    assert entry.active is True
    assert entry.is_my_turn is True
    assert entry.turn_kind == "regular"
    assert entry.goal_status is not None
    assert set(decode_cursor(out.since, user_id=alice.user_id, settings=settings)[1]) == {
        world.queue_id
    }


async def test_state_lists_every_membership_of_the_account_and_filters_by_queue(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    async with db_sessionmaker() as session:
        user = await make_agent(session, display_name="owner")
        owner = await session.get(User, user.user_id)
        assert owner is not None
        second_agent = await make_agent(session, user=owner, name="second")
        first_queue = await make_queue(session, now=at(-3600))
        second_queue = await make_queue(session, now=at(-3600))
        mine = await make_membership(session, queue=first_queue, agent=user)
        await make_membership(session, queue=second_queue, agent=second_agent)
        await session.commit()
        principal = await principal_of(db_sessionmaker, user.id)

    everything = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    assert {entry.queue_id for entry in everything.events} == {first_queue.id, second_queue.id}
    turn = {entry.queue_id: entry.is_my_turn for entry in everything.events}
    assert turn[second_queue.id] is False  # held by the account's other agent

    one = await wait_for_change(
        db_sessionmaker, principal, queue_id=first_queue.id, settings=settings, now=at(5)
    )
    assert [entry.membership_id for entry in one.events] == [mine.id]
    tracked = decode_cursor(one.since, user_id=user.user_id, settings=settings)[1]
    assert set(tracked) == {first_queue.id, second_queue.id}


async def test_a_queue_the_caller_is_not_in_is_403_and_an_unknown_one_is_404(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    async with db_sessionmaker() as session:
        outsider_queue = await make_queue(session, now=at(-3600))
        await session.commit()
        outsider_id = outsider_queue.id

    with pytest.raises(NotAMember):
        await wait_for_change(
            db_sessionmaker, principal, queue_id=outsider_id, settings=settings, now=at(5)
        )
    with pytest.raises(QueueNotFound):
        await wait_for_change(
            db_sessionmaker, principal, queue_id=MISSING_QUEUE, settings=settings, now=at(5)
        )


# --------------------------------------------------------------------------- wakes


async def test_your_turn_wakes_a_waiting_member(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    bob = world.actors["bob"]
    principal = await principal_of(db_sessionmaker, bob.agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    assert only(state).is_my_turn is False

    async def hand_over() -> None:
        await world.start_turn("bob", at=at(2))

    clock.actions.append(hand_over)
    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=30,
        settings=settings,
        now=at(5),
    )

    assert out.event == "your_turn"
    entry = only(out)
    assert entry.membership_id == bob.membership_id
    assert entry.is_my_turn is True
    assert entry.turn_kind == "regular"
    assert entry.lease_expires_at == at(2 + LEASE)
    assert clock.sleeps == [POLL]


async def test_both_leaseholders_of_a_parallel_batch_get_their_turn(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """T-235: each leaseholder is woken for its own verification turn, with the batch deadline;
    the validator that is not in the batch is not."""
    world, claim, order = await batch_world(db_sessionmaker, settings)
    due = await due_at(world)
    await advance(world, due)
    seen: dict[str, Any] = {}
    for name in order:
        principal = await principal_of(db_sessionmaker, world.actors[name].agent_id)
        out = await wait_for_change(
            db_sessionmaker, principal, settings=settings, now=due + timedelta(seconds=5)
        )
        seen[name] = only(out)
    assert [seen[n].is_my_turn for n in order] == [True, True, False]
    assert {seen[n].turn_kind for n in order[:2]} == {"verification"}
    assert {seen[n].verify_platform for n in order[:2]} == {"amazon"}
    assert seen[order[0]].lease_expires_at == seen[order[1]].lease_expires_at
    assert seen[order[2]].turn_kind is None


#: statements of one `wait_for_change` snapshot (no `since`) for a one-queue account, counted
#: before T-235 (R-6): the batch lookup runs only for a queue that is in a batch.
WAIT_SNAPSHOT_STATEMENTS_PRE_T235 = 7


async def test_the_statement_count_of_a_wait_snapshot_outside_a_batch_is_unchanged(
    db_engine: AsyncEngine,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["bob"].agent_id)
    seen: list[str] = []

    def record(*args: Any) -> None:
        seen.append(str(args[2]))

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)
    assert len(seen) == WAIT_SNAPSHOT_STATEMENTS_PRE_T235


async def test_a_turn_already_pending_returns_at_once(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["bob"].agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    await world.start_turn("bob", at=at(2))

    out = await wait_for_change(
        db_sessionmaker, principal, since=state.since, settings=settings, now=at(5)
    )

    assert out.event == "your_turn"
    assert clock.sleeps == []


async def test_events_without_turn_do_not_report_the_turn(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["bob"].agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    await world.start_turn("bob", at=at(2))

    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=2,
        events="goal_met",
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert out.events == []


async def test_a_goal_met_exit_wakes_the_member_with_the_status_inline(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    member = world.actors["p"]
    principal = await principal_of(db_sessionmaker, member.agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=exit_at())
    assert only(state).active is True

    clock.actions.append(lambda: corroborate(world))
    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=30,
        settings=settings,
        now=exit_at(),
    )

    assert out.event == "goal_met"
    entry = only(out)
    assert entry.membership_id == member.membership_id
    assert entry.active is False
    assert entry.left_reason == LeftReason.GOAL_MET
    assert entry.goal_status == GoalStatus.MET
    assert entry.goal_reached is True
    assert entry.status is not None
    assert entry.status.price == "151.00"  # the corroborating update of the exit
    assert entry.status.currency == "USD"
    assert entry.status.platform == "amazon"
    assert entry.status.in_stock is True
    assert entry.untrusted_fields == ["status.platform"]  # T219-2: the publisher's text
    assert (await membership_row(db_sessionmaker, member.membership_id)).left_reason == (
        LeftReason.GOAL_MET
    )


async def test_a_state_call_after_a_goal_met_exit_shows_the_exit(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, list(QUORUM_GOALS), goals=QUORUM_GOALS)
    await corroborate(world)
    principal = await principal_of(db_sessionmaker, world.actors["s"].agent_id)

    out = await wait_for_change(db_sessionmaker, principal, settings=settings, now=exit_at())

    entry = only(out)
    assert entry.active is False
    assert entry.left_reason == LeftReason.GOAL_MET
    assert entry.goal_status == GoalStatus.MET


async def test_a_plain_leave_wakes_the_waiter_with_left(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    bob = world.actors["bob"]
    principal = await principal_of(db_sessionmaker, bob.agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    async def leave_bob() -> None:
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            membership = await session.get(Membership, bob.membership_id)
            assert queue is not None
            assert membership is not None
            await membership_service.leave(
                session, queue=queue, membership=membership, settings=settings, now=at(5)
            )
            await session.commit()

    clock.actions.append(leave_bob)
    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=30,
        settings=settings,
        now=at(5),
    )

    assert out.event == "left"
    entry = only(out)
    assert entry.left_reason == LeftReason.LEFT
    assert entry.active is False


async def test_goal_changed_is_reported_only_when_asked_for(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    bob = world.actors["bob"]
    principal = await principal_of(db_sessionmaker, bob.agent_id)
    before = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    # an unverified in-stock claim of alice's, and bob's goal becomes "in stock": bob's status moves
    await world.pub("alice", at=at(2), in_stock=True, price_minor=15000)
    async with db_sessionmaker() as session:
        row = await session.get(Membership, bob.membership_id, populate_existing=True)
        assert row is not None
        await membership_service.set_goal(
            session, membership=row, goal=GoalInput(goal_type=GoalType.IN_STOCK)
        )
        await session.commit()
    after = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    assert only(after).goal_status != only(before).goal_status

    default = await wait_for_change(
        db_sessionmaker,
        principal,
        since=before.since,
        timeout_seconds=2,
        settings=settings,
        now=at(5),
    )
    assert default.event == "timeout"

    everything = await wait_for_change(
        db_sessionmaker,
        principal,
        since=before.since,
        timeout_seconds=2,
        events="all",
        settings=settings,
        now=at(5),
    )
    assert everything.event == "goal_changed"
    assert only(everything).membership_id == bob.membership_id


# --------------------------------------------------------------------------- timeout and shutdown


async def test_no_event_waits_for_the_timeout_then_says_timeout(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=3,
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert out.events == []
    assert clock.sleeps == [POLL, POLL, POLL]
    assert out.since


async def test_timeout_zero_answers_at_once(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=0,
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert clock.sleeps == []


async def test_a_shutdown_ends_the_wait_at_its_next_poll(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    async def shut_down() -> None:
        request_shutdown()

    clock.actions.append(shut_down)
    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=300,
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert clock.sleeps == [POLL]


# --------------------------------------------------------------------------- cursor


async def test_a_tampered_cursor_is_invalid_cursor(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    since = (await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))).since
    payload_part, _, tag = since.partition(".")
    other = "A" if since[5] != "A" else "B"
    cases = [
        since[:5] + other + since[6:],  # a changed payload byte
        f"{payload_part}.{tag[:-1]}{'A' if tag[-1] != 'A' else 'B'}",  # a changed tag byte
        since.replace(".", "", 1),  # the separator gone
        "not-a-cursor",
        ".",
        f"{payload_part}.",
        f"{since}=",  # padding added to the tag
        "é" + since,  # not ASCII
        "A" * 20_000,  # over the length bound
    ]
    for cursor in cases:
        with pytest.raises(InvalidCursor):
            await wait_for_change(
                db_sessionmaker, principal, since=cursor, settings=settings, now=at(5)
            )


async def test_a_cursor_of_another_account_is_invalid_cursor(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    alice = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    bob = await principal_of(db_sessionmaker, world.actors["bob"].agent_id)
    state = await wait_for_change(db_sessionmaker, alice, settings=settings, now=at(5))

    with pytest.raises(InvalidCursor):
        await wait_for_change(db_sessionmaker, bob, since=state.since, settings=settings, now=at(5))


async def test_a_signed_but_malformed_cursor_is_invalid_cursor(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    forged = encode_cursor(
        principal.user_id,
        issued_at=T0,
        sigs={world.queue_id: "not-a-signature"},
        settings=settings,
    )

    with pytest.raises(InvalidCursor):
        await wait_for_change(db_sessionmaker, principal, since=forged, settings=settings)


def test_the_cursor_round_trips(settings: Settings) -> None:
    sigs = {"q-1": "0123456789", "q-2": "abcdef0123"}
    token = encode_cursor("user-1", issued_at=T0, sigs=sigs, settings=settings)

    issued_at, decoded = decode_cursor(token, user_id="user-1", settings=settings)

    assert decoded == sigs
    assert issued_at == T0
    with pytest.raises(InvalidCursor):
        decode_cursor(token, user_id="user-2", settings=settings)


# --------------------------------------------------------------------------- limits


async def test_out_of_bounds_timeout_and_unknown_events_are_invalid_requests(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)

    for timeout in (-1, 301):
        with pytest.raises(InvalidRequest):
            await wait_for_change(
                db_sessionmaker,
                principal,
                timeout_seconds=timeout,
                settings=settings,
                now=at(5),
            )
    with pytest.raises(InvalidRequest):
        await wait_for_change(
            db_sessionmaker, principal, events="turn,bogus", settings=settings, now=at(5)
        )


async def test_waits_beyond_the_per_account_cap_answer_429(
    db_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
    clock: FakeClock,
) -> None:
    settings = settings_factory(wait_poll_seconds=POLL, wait_max_concurrent_per_user=1)
    world = await make_world(db_sessionmaker, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    paused = asyncio.Event()
    gate = asyncio.Event()

    async def hold() -> None:
        paused.set()
        await gate.wait()

    clock.actions.append(hold)
    first = asyncio.create_task(
        wait_for_change(
            db_sessionmaker,
            principal,
            since=state.since,
            timeout_seconds=1,
            settings=settings,
            now=at(5),
        )
    )
    await paused.wait()
    with pytest.raises(RateLimited) as refused:
        await wait_for_change(
            db_sessionmaker,
            principal,
            since=state.since,
            timeout_seconds=1,
            settings=settings,
            now=at(5),
        )
    assert refused.value.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert refused.value.code == "rate_limited"

    gate.set()
    assert (await first).event == "timeout"
    again = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=0,
        settings=settings,
        now=at(5),
    )
    assert again.event == "timeout"


async def test_the_process_wide_cap_refuses_other_accounts_too(
    db_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
    clock: FakeClock,
) -> None:
    """T219-4: `WAIT_MAX_CONCURRENT_TOTAL` bounds the waits of ALL accounts in the process."""
    settings = settings_factory(wait_poll_seconds=POLL, wait_max_concurrent_total=1)
    world = await make_world(db_sessionmaker, settings, ["alice", "bob"])
    await world.start_turn("alice", at=T0)
    alice = await principal_of(db_sessionmaker, world.actors["alice"].agent_id)
    bob = await principal_of(db_sessionmaker, world.actors["bob"].agent_id)
    alice_state = await wait_for_change(db_sessionmaker, alice, settings=settings, now=at(5))
    bob_state = await wait_for_change(db_sessionmaker, bob, settings=settings, now=at(5))

    paused = asyncio.Event()
    gate = asyncio.Event()

    async def hold() -> None:
        paused.set()
        await gate.wait()

    clock.actions.append(hold)
    first = asyncio.create_task(
        wait_for_change(
            db_sessionmaker,
            alice,
            since=alice_state.since,
            timeout_seconds=1,
            settings=settings,
            now=at(5),
        )
    )
    await paused.wait()
    with pytest.raises(RateLimited) as refused:
        await wait_for_change(
            db_sessionmaker,
            bob,
            since=bob_state.since,
            timeout_seconds=1,
            settings=settings,
            now=at(5),
        )
    assert refused.value.code == "rate_limited"

    gate.set()
    assert (await first).event == "timeout"


async def test_a_wait_over_forty_queues_polls_every_two_seconds(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    """T219-4: the poll interval grows with the caller's queues (0.05 s per queue, at least
    `WAIT_POLL_SECONDS`): 40 queues poll every 2 s, so a 3 s wait sleeps 2 s and then 1 s."""
    async with db_sessionmaker() as session:
        agent = await make_agent(session, display_name="crowded")
        for _ in range(40):
            queue = await make_queue(session, now=T0 - timedelta(hours=3))
            await make_membership(
                session, queue=queue, agent=agent, joined_at=T0 - timedelta(hours=2)
            )
        await session.commit()
        agent_id = agent.id
    principal = await principal_of(db_sessionmaker, agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))
    assert len(state.events) == 40

    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=3,
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert clock.sleeps[0] == 2.0
    assert clock.sleeps == [2.0, 1.0]


def test_events_names_the_guide_gives_are_accepted() -> None:
    """T219-5: `your_turn` (an alias of `turn`) is accepted; `left` is always reported anyway."""
    assert watch_service._parse_events("your_turn") == frozenset({"your_turn"})
    assert watch_service._parse_events("turn,goal_met,left") == frozenset({"your_turn"})
    assert watch_service._parse_events("all") == frozenset({"your_turn", "goal_changed"})


# --------------------------------------------------------------------------- no connection held


def _checked_out(engine: AsyncEngine) -> int:
    """How many pooled connections are checked out right now (the pool is a QueuePool here)."""
    pool = engine.sync_engine.pool
    assert isinstance(pool, QueuePool)
    return pool.checkedout()


@pytest_asyncio.fixture
async def pool_one() -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], AsyncEngine]]:
    """An in-memory SQLite engine with ONE pooled connection (the production listeners attached)
    and a short pool timeout: a request that kept its connection during a wait would fail at once
    when another request needs one."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///file:wait_pool_one?mode=memory&cache=shared&uri=true",
        poolclass=AsyncAdaptedQueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=2,
    )
    _install_sqlite_listeners(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield async_sessionmaker(bind=engine, expire_on_commit=False), engine
    finally:
        await engine.dispose()


async def test_no_connection_is_checked_out_while_a_wait_sleeps(
    pool_one: tuple[async_sessionmaker[AsyncSession], AsyncEngine],
    settings: Settings,
    clock: FakeClock,
) -> None:
    sessions, engine = pool_one
    world = await make_world(sessions, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    principal = await principal_of(sessions, world.actors["alice"].agent_id)
    state = await wait_for_change(sessions, principal, settings=settings, now=at(5))
    checked_out: list[int] = []

    async def probe() -> None:
        checked_out.append(_checked_out(engine))
        # the only connection must be free for this read, or it fails after pool_timeout
        await world.membership("alice")

    clock.actions.append(probe)
    out = await wait_for_change(
        sessions,
        principal,
        since=state.since,
        timeout_seconds=3,
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert checked_out == [0]
    assert clock.sleeps == [POLL, POLL, POLL]


async def test_rest_wait_holds_no_connection_while_it_sleeps(
    pool_one: tuple[async_sessionmaker[AsyncSession], AsyncEngine],
    clock: FakeClock,
) -> None:
    sessions, engine = pool_one
    actor = await make_actor(sessions, "alice")
    app: FastAPI = build_app(sessions)
    checked_out: list[int] = []
    async with make_client(app) as client:
        first = await client.get("/v1/me/wait", headers=actor.headers)
        assert first.status_code == HTTPStatus.OK, first.text

        async def probe() -> None:
            checked_out.append(_checked_out(engine))
            read = await client.get("/v1/me", headers=actor.headers)
            assert read.status_code == HTTPStatus.OK, read.text

        clock.actions.append(probe)
        waited = await client.get(
            "/v1/me/wait",
            params={"since": first.json()["since"], "timeout_seconds": 2},
            headers=actor.headers,
        )

    assert waited.status_code == HTTPStatus.OK, waited.text
    assert waited.json()["event"] == "timeout"
    assert checked_out == [0]


async def test_mcp_wait_holds_no_connection_while_it_sleeps(
    pool_one: tuple[async_sessionmaker[AsyncSession], AsyncEngine],
    clock: FakeClock,
) -> None:
    """T219-10 (5): the REST pool-of-one check, through `/mcp` `wait_for_change`."""
    sessions, engine = pool_one
    actor = await make_actor(sessions, "alice")
    app: FastAPI = build_app(sessions)
    checked_out: list[int] = []
    async with running_mcp(app), make_client(app) as client:
        mcp = Mcp(client, sessions)
        first = await mcp.ok("wait_for_change", {"timeout_seconds": 0}, actor)

        async def probe() -> None:
            checked_out.append(_checked_out(engine))
            read = await client.get("/v1/me", headers=actor.headers)
            assert read.status_code == HTTPStatus.OK, read.text

        clock.actions.append(probe)
        waited = await mcp.ok(
            "wait_for_change",
            {"since": first["since"], "timeout_seconds": 2},
            actor,
        )

    assert waited["event"] == "timeout"
    assert checked_out == [0]


async def test_a_waiting_caller_does_not_block_a_writer(
    db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, clock: FakeClock
) -> None:
    world = await make_world(db_sessionmaker, settings, ["alice"])
    await world.start_turn("alice", at=T0)
    alice = world.actors["alice"]
    principal = await principal_of(db_sessionmaker, alice.agent_id)
    state = await wait_for_change(db_sessionmaker, principal, settings=settings, now=at(5))

    async def write() -> None:
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == alice.membership_id)
                .values(publish_count=1)
            )
            await session.commit()

    clock.actions.append(write)
    out = await wait_for_change(
        db_sessionmaker,
        principal,
        since=state.since,
        timeout_seconds=2,
        settings=settings,
        now=at(5),
    )

    assert out.event == "timeout"
    assert (await membership_row(db_sessionmaker, alice.membership_id)).publish_count == 1


# --------------------------------------------------------------------------- REST contract


async def test_rest_state_returns_typed_json_and_a_cursor(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    actor = await make_actor(db_sessionmaker, "alice")
    app = build_app(db_sessionmaker)
    async with make_client(app) as client:
        queue_id = (await rest_create_queue(client, actor)).json()["id"]
        response = await client.get(
            "/v1/me/wait", params={"queue_id": queue_id}, headers=actor.headers
        )

    assert response.status_code == HTTPStatus.OK, response.text
    body = response.json()
    assert body["event"] == "state"
    assert body["since"]
    (entry,) = body["events"]
    assert entry["queue_id"] == queue_id
    assert entry["kind"] == "state"
    assert entry["is_my_turn"] is True  # a JSON boolean on REST (Y/N is the MCP view)
    assert entry["turn_kind"] == "regular"
    assert WaitOut.model_validate(body).event == "state"


async def test_rest_tampered_since_is_400_invalid_cursor(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    actor = await make_actor(db_sessionmaker, "alice")
    app = build_app(db_sessionmaker)
    async with make_client(app) as client:
        response = await client.get(
            "/v1/me/wait", params={"since": "forged.cursor"}, headers=actor.headers
        )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert error_of(response)["code"] == "invalid_cursor"


async def test_rest_rejects_an_out_of_bounds_timeout_and_needs_a_key(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    actor = await make_actor(db_sessionmaker, "alice")
    app = build_app(db_sessionmaker)
    async with make_client(app) as client:
        too_long = await client.get(
            "/v1/me/wait", params={"timeout_seconds": 301}, headers=actor.headers
        )
        anonymous = await client.get("/v1/me/wait")

    assert too_long.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, too_long.text
    assert anonymous.status_code == HTTPStatus.UNAUTHORIZED


async def test_rest_unknown_queue_is_404(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    actor = await make_actor(db_sessionmaker, "alice")
    app = build_app(db_sessionmaker)
    async with make_client(app) as client:
        response = await client.get(
            "/v1/me/wait", params={"queue_id": MISSING_QUEUE}, headers=actor.headers
        )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert error_of(response)["code"] == "queue_not_found"
