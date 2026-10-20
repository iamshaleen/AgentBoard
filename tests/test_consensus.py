# ruff: noqa: PLR2004  # the §18.3.3 worked examples assert literal prices and counts
"""Consensus verification end to end at the service layer (DESIGN_ADDENDUM §18.3).

Every §18.3.3 worked example is a literal test; the rest cover the §18.3.11 list: SQL/Python goal
parity, the validator arc, passive votes, one vote per user and claim, finalisation, inheritance,
disputed roots (B5, S2), the concurrent vote write (S3), the rounds (B1, B2) and the auto-leave
exemption (S6). Real services, an injected clock, a file-backed engine (CR-11).

Helper conventions: ``World.pub`` starts a turn for a named member by hand (the queue's pending
round pointer is left as the services set it, so a publish while the pointer is set is a
verification turn); ``advance`` / ``act`` drive the real rotation.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any, cast

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.api import operations as ops
from agentboard.config import Settings
from agentboard.errors import LeaseExpired, NotYourTurn
from agentboard.models import (
    Agent,
    ConsensusDecidedBy,
    ConsensusState,
    ConsensusVote,
    GoalStatus,
    GoalType,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    Verification,
    VerificationLease,
    WorkerState,
)
from agentboard.rotation.state_machine import advance_rotation
from agentboard.services import agent_service, membership_service, status_service
from agentboard.services.status_service import StatusPublishInput
from tests.factories import make_status_update
from tests.test_status_service import (
    INTERVAL,
    LEASE,
    T0,
    World,
    make_world,
)

MINUTE = timedelta(minutes=1)
WINDOW = 7200
FRESHNESS = 2 * INTERVAL + LEASE  # 2100 s: min(F, W) at the test queue's timings


def price_goal(target: int, currency: str = "USD") -> dict[str, Any]:
    return {
        "goal_type": GoalType.PRICE_AT_OR_BELOW,
        "target_price_minor": target,
        "target_currency": currency,
    }


STOCK: dict[str, Any] = {"goal_type": GoalType.IN_STOCK}


@pytest.fixture
def settings(settings_factory: Callable[..., Settings], request: pytest.FixtureRequest) -> Settings:
    # The goal-met exit (DESIGN_ADDENDUM §19) is covered by tests/test_goal_met_exit.py; these
    # tests pin consensus / trust rules, where members must keep publishing after a quorum.
    # Parallel verification (§20, T-235) is on by default; `serial_rounds` pins the rollback path.
    serial = request.node.get_closest_marker("serial_rounds") is not None
    return settings_factory(goal_met_auto_leave=False, consensus_parallel_verification=not serial)


# --- helpers ----------------------


def name_of(world: World, membership_id: str | None) -> str | None:
    for name, actor in world.actors.items():
        if actor.membership_id == membership_id:
            return name
    return None


async def seats(
    world: World, claim_id: str, attempt: int = 1
) -> list[tuple[str | None, str | None, bool]]:
    """`(name, vote, skipped)` per seat of `attempt`, by position."""
    async with world.sm() as session:
        rows = (
            (
                await session.execute(
                    sa.select(StatusValidator)
                    .where(
                        StatusValidator.status_update_id == claim_id,
                        StatusValidator.attempt == attempt,
                    )
                    .order_by(StatusValidator.position)
                )
            )
            .scalars()
            .all()
        )
    return [
        (
            name_of(world, r.membership_id),
            r.vote.value if r.vote else None,
            r.skipped_at is not None,
        )
        for r in rows
    ]


async def seat_names(world: World, claim_id: str, attempt: int = 1) -> list[str]:
    return [str(name) for name, _, _ in await seats(world, claim_id, attempt)]


async def advance(world: World, now: Any, *, check_assignee: bool = False) -> TaskQueue:
    async with world.sm() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        assert queue is not None
        queue = await advance_rotation(
            session, queue, settings=world.settings, now=now, check_assignee=check_assignee
        )
        await session.commit()
        return queue


async def act(world: World, now: Any, **fields: Any) -> tuple[str, Any]:
    """Advance rotation at `now`; the assignee (whoever it is) publishes `fields`."""
    queue = await advance(world, now)
    name = name_of(world, queue.current_assignee_id)
    assert name is not None, "nobody was assigned"
    defaults: dict[str, Any] = {
        "platform": "amazon",
        "in_stock": True,
        "price_minor": 25000,
        "currency": "USD",
        "observed_at": now + timedelta(seconds=5),
    }
    defaults.update(fields)
    result = await world.publish_raw(
        name, now=now + timedelta(seconds=10), payload=StatusPublishInput(**defaults)
    )
    return name, result


async def due_at(world: World) -> Any:
    queue = await world.queue()
    assert queue.next_check_due_at is not None
    return queue.next_check_due_at


async def seat_membership_of(world: World, name: str) -> Membership:
    return await world.membership(name)


async def set_fields(world: World, status_id: str, **values: Any) -> None:
    async with world.sm() as session:
        await session.execute(
            sa.update(StatusUpdate).where(StatusUpdate.id == status_id).values(**values)
        )
        await session.commit()


async def set_membership(world: World, name: str, **values: Any) -> None:
    async with world.sm() as session:
        await session.execute(
            sa.update(Membership)
            .where(Membership.id == world.actors[name].membership_id)
            .values(**values)
        )
        await session.commit()


# --- §18.3.3 worked examples ----------------------


class TestWorkedExamples:
    async def test_two_users_the_validator_agrees(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """§18.3.3: v = 1, required 2 (CONSENSUS_MIN_AGREE): one other account never confirms
        alone, so B's agree leaves the claim unverified; B's own goal is met by its own update."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(24000), "b": price_goal(26000)},
        )
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        assert (claim.consensus_validators, claim.consensus_required) == (1, 2)
        assert claim.verification == Verification.UNVERIFIED
        assert await seat_names(world, claim.id) == ["b"]
        queue = await world.queue()
        assert queue.pending_verification_status_id == claim.id
        assert queue.last_round_status_id == claim.id

        # verification turn -> B agrees: 1/2, the claim stays unverified
        b = await world.pub("b", at=T0 + 3 * MINUTE, price_minor=25000)
        claim = await world.update(claim.id)
        assert claim.verification == Verification.UNVERIFIED
        assert (claim.consensus_agree, claim.consensus_reject) == (1, 0)
        assert claim.consensus_decided_by is None
        assert (await world.update(b.status_update.id)).verification == Verification.UNVERIFIED
        assert (await world.queue()).pending_verification_status_id is None
        goal = await world.goal("b", at=T0 + 4 * MINUTE)
        assert goal.status.value == "met"  # own-claim trust (§3.6), not the quorum

    async def test_two_users_the_validator_rejects_and_the_dissent_meets_nobody(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(24000), "b": price_goal(26000)},
        )
        a = await world.pub("a", at=T0, price_minor=25000)
        b = await world.pub("b", at=T0 + 3 * MINUTE, price_minor=30000)
        assert (await world.update(a.status_update.id)).verification == Verification.REJECTED
        dissent = await world.update(b.status_update.id)
        # $300 meets nobody else's goal (A's target is $240): no_validators, no round
        assert dissent.consensus_validators == 0
        assert dissent.verification == Verification.UNVERIFIED
        queue = await world.queue()
        assert queue.pending_verification_status_id is None
        assert queue.last_round_status_id == a.status_update.id  # the round that ended

    async def test_two_users_a_price_the_validator_cannot_use_has_no_round(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(24000), "b": price_goal(26000)},
        )
        a = await world.pub("a", at=T0, price_minor=27000)
        claim = await world.update(a.status_update.id)
        assert claim.consensus_validators == 0
        queue = await world.queue()
        assert queue.pending_verification_status_id is None
        assert queue.last_round_status_id is None
        assert queue.next_check_due_at == T0 + timedelta(seconds=10 + INTERVAL)  # normal interval
        assert await seats(world, claim.id) == []

    async def test_three_users_one_goal_met_only_that_member_is_asked(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c"],
            goals={"a": price_goal(24000), "b": price_goal(26000), "c": price_goal(20000)},
        )
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        assert await seat_names(world, claim.id) == ["b"]
        assert (claim.consensus_validators, claim.consensus_required) == (1, 2)
        await world.pub("b", at=T0 + 3 * MINUTE, price_minor=25000)
        assert (await world.update(claim.id)).verification == Verification.UNVERIFIED

    async def test_three_users_both_met(self, file_sessionmaker: Any, settings: Any) -> None:
        """§18.3.3: {B, C}, required 2. C agrees, B rejects: 1-1 with every seat voted ->
        debated at once -> attempt 2 (fresh snapshot, counters 0/0)."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c"],
            goals={"a": price_goal(24000), "b": price_goal(26000), "c": price_goal(25500)},
        )
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        assert sorted(await seat_names(world, claim.id)) == ["b", "c"]
        assert (claim.consensus_validators, claim.consensus_required) == (2, 2)
        first, second = await seat_names(world, claim.id)

        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
        open_claim = await world.update(claim.id)
        assert (open_claim.verification, open_claim.consensus_agree) == (Verification.UNVERIFIED, 1)
        assert (await world.queue()).pending_verification_status_id == claim.id
        low = await world.pub(second, at=T0 + 6 * MINUTE, price_minor=30000)
        # its $300 claim meets nobody else's goal
        assert (await world.update(low.status_update.id)).consensus_validators == 0
        debated = await world.update(claim.id)
        assert debated.verification == Verification.DEBATED
        assert debated.consensus_attempt == 2
        assert (debated.consensus_validators, debated.consensus_required) == (2, 2)
        assert (debated.consensus_agree, debated.consensus_reject) == (0, 0)
        assert debated.consensus_debated_at is not None and debated.consensus_closed_at is None
        assert sorted(await seat_names(world, claim.id, attempt=2)) == ["b", "c"]
        queue = await world.queue()
        assert queue.pending_verification_status_id == claim.id
        assert queue.last_round_status_id == claim.id
        assert [v for _, v, _ in await seats(world, claim.id, 1)] == ["agree", "reject"]

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_five_users_two_of_four_with_a_miss_in_between(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """§18.3.3: {B, C, D, E} in arc order, required 3: seat 0 agrees, seat 1 misses its
        lease (miss + skipped_at), seats 2 and 3 agree -> 3/3 corroborated after four turns."""
        names = ["a", "b", "c", "d", "e"]
        goals = {"a": price_goal(24000), **{n: price_goal(26000) for n in names[1:]}}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        for name in names[1:]:  # reliable members: a miss is not an instant quarantine
            await set_membership(world, name, publish_count=3)
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        assert (claim.consensus_validators, claim.consensus_required) == (4, 3)
        order = await seat_names(world, claim.id)
        assert sorted(order) == ["b", "c", "d", "e"]

        first, result0 = await act(world, await due_at(world), price_minor=25000)
        assert first == order[0]
        assert (await world.update(claim.id)).consensus_agree == 1
        due = await due_at(world)
        queue = await advance(world, due)
        assert name_of(world, queue.current_assignee_id) == order[1]
        expiry = due + timedelta(seconds=LEASE + 1)
        queue = await advance(world, expiry)
        assert name_of(world, queue.current_assignee_id) == order[2]
        assert (await world.membership(order[1])).consecutive_misses == 1
        assert (await seats(world, claim.id))[1] == (order[1], None, True)
        await world.publish_raw(
            order[2],
            now=expiry + timedelta(seconds=20),
            payload=StatusPublishInput(
                platform="amazon",
                in_stock=True,
                price_minor=25000,
                currency="USD",
                observed_at=expiry + timedelta(seconds=10),
            ),
        )
        assert (await world.update(claim.id)).verification == Verification.UNVERIFIED  # 2/3
        fourth, last = await act(world, await due_at(world), price_minor=25000)
        assert fourth == order[3]
        decided = await world.update(claim.id)
        assert decided.verification == Verification.CORROBORATED
        assert decided.consensus_decided_by == ConsensusDecidedBy.QUORUM
        assert decided.corroborated_by_status_id == last.status_update.id
        first_att = await world.update(result0.status_update.id)
        assert first_att.verification == Verification.CORROBORATED
        assert first_att.consensus_root_status_id in {claim.id, first_att.id}
        assert (await world.queue()).pending_verification_status_id is None

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_five_users_d_rejects_exhausts_with_half_agreeing_and_is_debated(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """§18.3.3: 2 agree, 1 reject, 1 skipped (a missed lease) -> the attempt is exhausted with
        agree*2 == v -> debated -> attempt 2; nobody is charged for the closed attempt."""
        names = ["a", "b", "c", "d", "e"]
        goals = {"a": price_goal(24000), **{n: price_goal(26000) for n in names[1:]}}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        for name in names[1:]:
            await set_membership(world, name, publish_count=3)
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        order = await seat_names(world, claim.id)
        await act(world, await due_at(world), price_minor=25000)
        await act(world, await due_at(world), price_minor=25000)
        await act(world, await due_at(world), price_minor=29000)
        row = await world.update(claim.id)
        assert (row.consensus_agree, row.consensus_reject) == (2, 1)
        assert row.verification == Verification.UNVERIFIED
        due = await due_at(world)
        queue = await advance(world, due)
        assert name_of(world, queue.current_assignee_id) == order[3]  # the last seat is silent
        queue = await advance(world, due + timedelta(seconds=LEASE + 1))
        row = await world.update(claim.id)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        assert (row.consensus_agree, row.consensus_reject) == (0, 0)
        assert (await seats(world, claim.id, 1))[3] == (order[3], None, True)
        # only the silent seat paid a miss; the others (who voted) have none
        misses = {n: (await world.membership(n)).consecutive_misses for n in order}
        assert misses[order[3]] == 1
        assert all(v == 0 for n, v in misses.items() if n != order[3])
        assert queue.pending_verification_status_id == claim.id
        assert name_of(world, queue.current_assignee_id) in await seat_names(
            world, claim.id, attempt=2
        )

    async def test_five_users_a_lower_target_leaves_three_validators(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        goals = {"a": price_goal(24000), "b": price_goal(26000), "c": price_goal(26000)}
        goals |= {"d": price_goal(24000), "e": price_goal(26000)}
        world = await make_world(file_sessionmaker, settings, list("abcde"), goals=goals)
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        assert (claim.consensus_validators, claim.consensus_required) == (3, 2)  # ceil(1.5)

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_ten_users_nine_validators_five_rejects_reject(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = [f"u{i}" for i in range(10)]
        goals = {n: price_goal(26000) for n in names}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        for name in names:
            await set_membership(world, name, publish_count=3)
        a = await world.pub("u0", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        assert (claim.consensus_validators, claim.consensus_required) == (9, 5)
        # four rejects: still open (rejects needed = 9 - 5 + 1 = 5)
        for _ in range(4):
            await act(world, await due_at(world), price_minor=29000)
        assert (await world.update(claim.id)).verification == Verification.UNVERIFIED
        await act(world, await due_at(world), price_minor=29000)
        assert (await world.update(claim.id)).verification == Verification.REJECTED

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_ten_users_three_rejects_four_silent_expires_unverified(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = [f"u{i}" for i in range(10)]
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: price_goal(26000) for n in names}
        )
        for name in names:
            await set_membership(world, name, publish_count=3)
        a = await world.pub("u0", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        # three rejects, then every further validator is silent (misses) until the round expires
        for _ in range(3):
            await act(world, await due_at(world), price_minor=29000)
        now = await due_at(world)
        for _ in range(200):
            queue = await advance(world, now)
            if (
                queue.pending_verification_status_id is None
                and queue.worker_state == WorkerState.IDLE
            ):
                break
            now += timedelta(seconds=60)
        assert (await world.queue()).pending_verification_status_id is None
        expired = await world.update(claim.id)
        assert expired.verification == Verification.UNVERIFIED  # safe: never `met`
        assert expired.consensus_reject == 3
        state = policy.consensus_state(expired, now=now, window_seconds=WINDOW)
        assert state in {ConsensusState.PENDING, ConsensusState.EXPIRED}

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_goal_change_after_the_snapshot_keeps_the_seat(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = list("abcde")
        goals = {"a": price_goal(24000), **{n: price_goal(26000) for n in names[1:]}}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        a = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(a.status_update.id)
        order = await seat_names(world, claim.id)
        await set_membership(
            world, "b", goal_type=GoalType.WATCH_ONLY, target_price_minor=None, target_currency=None
        )
        await world.add_member("f", joined_at=T0 + 10 * MINUTE, **price_goal(30000))
        assert await seat_names(world, claim.id) == order
        assert "f" not in order
        assert (await world.update(claim.id)).consensus_validators == 4
        # B is still asked on its verification turn and its agree counts
        queue = None
        now = await due_at(world)
        for turn in range(4):
            queue = await advance(world, now)
            assigned = name_of(world, queue.current_assignee_id)
            if assigned == "b":
                break
            await world.publish_raw(
                assigned or "",
                now=now + timedelta(seconds=10),
                payload=StatusPublishInput(
                    platform="amazon",
                    in_stock=True,
                    price_minor=29000 if turn == 0 else 25000,
                    currency="USD",
                    observed_at=now + timedelta(seconds=5),
                ),
            )
            now = await due_at(world)
        assert queue is not None
        assert name_of(world, queue.current_assignee_id) == "b"
        await world.publish_raw(
            "b",
            now=now + timedelta(seconds=10),
            payload=StatusPublishInput(
                platform="amazon",
                in_stock=True,
                price_minor=25000,
                currency="USD",
                observed_at=now + timedelta(seconds=5),
            ),
        )
        assert (await world.update(claim.id)).consensus_agree >= 1
        assert dict((n, v) for n, v, _ in await seats(world, claim.id))["b"] == "agree"

    async def test_inheritance_then_a_new_round_after_w(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        goals = {
            "a": price_goal(24000),
            "b": price_goal(26000),
            "d": price_goal(26000),
            "e": price_goal(26000),
        }
        world = await make_world(file_sessionmaker, settings, ["a", "b", "d", "e"], goals=goals)
        a = await world.pub("a", at=T0, price_minor=25000)  # validators b, d, e: required 2
        order = await seat_names(world, a.status_update.id)
        await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
        b = await world.pub(order[1], at=T0 + 6 * MINUTE, price_minor=25000)  # 2/2: corroborated
        claim = await world.update(a.status_update.id)
        assert claim.verification == Verification.CORROBORATED
        # the third seat's regular turn at +15 min sees the same $250: inherits, no round
        d = await world.pub(order[2], at=T0 + 15 * MINUTE, price_minor=25000)
        inherited = await world.update(d.status_update.id)
        assert inherited.verification == Verification.CORROBORATED
        assert inherited.consensus_decided_by == ConsensusDecidedBy.INHERITANCE
        assert inherited.corroborated_by_status_id == b.status_update.id
        assert inherited.consensus_root_status_id == claim.id
        assert inherited.consensus_validators == 0
        assert (await world.queue()).pending_verification_status_id is None
        late = await world.pub("a", at=T0 + timedelta(seconds=WINDOW + 10 * 60), price_minor=25000)
        fresh = await world.update(late.status_update.id)
        assert fresh.verification == Verification.UNVERIFIED
        assert fresh.consensus_validators == 3


# --- validators: the snapshot ---------------------------------------------------------------------


async def _members(world: World) -> list[Membership]:
    async with world.sm() as session:
        return list(
            (
                await session.execute(
                    sa.select(Membership).where(Membership.queue_id == world.queue_id)
                )
            )
            .scalars()
            .all()
        )


class TestSnapshot:
    async def test_watch_only_is_never_a_validator(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "w"],
            goals={"a": STOCK, "b": STOCK, "w": {"goal_type": GoalType.WATCH_ONLY}},
        )
        r = await world.pub("a", at=T0)
        assert await seat_names(world, r.status_update.id) == ["b"]

    async def test_tie_is_debated_not_corroborated(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = list("abcde")
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: STOCK for n in names}
        )
        r = await world.pub("a", at=T0)
        row = await world.update(r.status_update.id)
        assert (row.consensus_validators, row.consensus_required) == (4, 3)  # 2 of 4 is a tie
        order = await seat_names(world, row.id)
        for i, name in enumerate(order):  # 2 agree, 2 reject: every seat voted
            await world.pub(name, at=T0 + (3 + 3 * i) * MINUTE, in_stock=i < 2)
        row = await world.update(row.id)
        assert row.verification != Verification.CORROBORATED
        assert row.verification == Verification.DEBATED

    async def test_unavailable_members_get_no_seat(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = list("abcd")
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: STOCK for n in names}
        )
        await set_membership(world, "b", quarantined_until=T0 + timedelta(days=1))
        await set_membership(world, "c", active=False, left_at=T0)
        async with world.sm() as session:
            await session.execute(
                sa.update(Agent).where(Agent.id == world.actors["d"].agent_id).values(disabled=True)
            )
            await session.commit()
        r = await world.pub("a", at=T0)
        assert (await world.update(r.status_update.id)).consensus_validators == 0

    async def test_the_cap_is_k_with_fifteen_users(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = [f"u{i}" for i in range(15)]
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: STOCK for n in names}
        )
        r = await world.pub("u0", at=T0)
        row = await world.update(r.status_update.id)
        assert (row.consensus_validators, row.consensus_required) == (10, 6)
        assert len(await seats(world, row.id)) == 10

    async def test_k_is_configurable(
        self, file_sessionmaker: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        names = [f"u{i}" for i in range(6)]
        world = await make_world(
            file_sessionmaker,
            settings_factory(consensus_max_validators=3, consensus_quorum_pct=100),
            names,
            goals={n: STOCK for n in names},
        )
        r = await world.pub("u0", at=T0)
        row = await world.update(r.status_update.id)
        assert (row.consensus_validators, row.consensus_required) == (3, 3)

    async def test_the_arc_is_deterministic_per_claim_id_and_starts_at_the_offset(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = [f"u{i}" for i in range(15)]
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: STOCK for n in names}
        )
        members = await _members(world)
        ordered = sorted(
            (m for m in members if m.id != world.actors["u0"].membership_id),
            key=lambda m: (m.rotation_key, m.id),
        )
        claims = []
        for step in range(2):
            r = await world.pub("u0", at=T0 + step * 2 * INTERVAL * timedelta(seconds=1))
            claims.append(r.status_update.id)
        offsets = [policy.validator_offset(c) for c in claims]
        assert offsets[0] != offsets[1]
        for claim_id, offset in zip(claims, offsets, strict=True):
            after = [m for m in ordered if m.rotation_key >= offset]
            before = [m for m in ordered if m.rotation_key < offset]
            expected = [m.id for m in (after + before)[:10]]
            actual = [world.actors[n].membership_id for n in await seat_names(world, claim_id)]
            assert actual == expected

    async def test_goal_met_filter_matches_the_python_predicate(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        goals: dict[str, dict[str, Any]] = {
            "usd_low": price_goal(15000),
            "usd_eq": price_goal(20000),
            "usd_high": price_goal(25000),
            "eur": price_goal(25000, "EUR"),
            "promo": {"goal_type": GoalType.ANY_PROMO},
            "stock": STOCK,
            "watch": {"goal_type": GoalType.WATCH_ONLY},
        }
        world = await make_world(file_sessionmaker, settings, list(goals), goals=goals)
        members = {m.id: m for m in await _members(world)}
        checked = 0
        combos = [
            (None, None),
            *[(p, c) for p in (19000, 20000, 21000) for c in ("USD", "EUR", "JPY")],
        ]
        for in_stock in (True, False):
            for price, currency in combos:
                for promo in (None, "SAVE"):
                    if True:
                        update = StatusUpdate(
                            id="x",
                            platform="amazon",
                            user_id="u",
                            price_minor=price,
                            currency=currency,
                            in_stock=in_stock,
                            promo_code=promo,
                        )
                        async with world.sm() as session:
                            got = set(
                                (
                                    await session.execute(
                                        sa.select(Membership.id).where(
                                            Membership.queue_id == world.queue_id,
                                            policy.goal_met_filter(update),
                                        )
                                    )
                                )
                                .scalars()
                                .all()
                            )
                        want = {
                            mid
                            for mid, m in members.items()
                            if m.goal_type != GoalType.WATCH_ONLY
                            and policy._candidate_shortfall(m, update) is None
                        }
                        assert got == want, (in_stock, price, currency, promo)
                        checked += 1
        assert checked >= 40


# --- votes ----------------------


async def _five(world_factory: Any, settings: Any) -> tuple[World, StatusUpdate, list[str]]:
    names = list("abcde")
    goals = {"a": price_goal(24000), **{n: price_goal(26000) for n in names[1:]}}
    world = await world_factory(settings, names, goals)
    r = await world.pub("a", at=T0, price_minor=25000)
    claim = await world.update(r.status_update.id)
    return world, claim, await seat_names(world, claim.id)


@pytest.fixture
def five(file_sessionmaker: Any) -> Callable[..., Any]:
    async def build(settings: Settings) -> tuple[World, StatusUpdate, list[str]]:
        async def factory(s: Settings, names: list[str], goals: dict[str, Any]) -> World:
            return await make_world(file_sessionmaker, s, names, goals=goals)

        return await _five(factory, settings)

    return build


class TestVotes:
    async def test_a_passive_vote_from_a_regular_turn(self, five: Any, settings: Any) -> None:
        world, claim, order = await five(settings)
        # the round pointer is cleared (as if the recheck wait were over): this is a regular turn
        async with world.sm() as session:
            await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id == world.queue_id)
                .values(pending_verification_status_id=None)
            )
            await session.commit()
        await world.pub(order[0], at=T0 + 5 * MINUTE, price_minor=25000)
        seen = await world.update(claim.id)
        assert (seen.consensus_agree, seen.consensus_reject) == (1, 0)
        assert (await seats(world, claim.id))[0] == (order[0], "agree", False)

    async def test_a_reject_vote_counts_and_is_recorded_with_its_attestation(
        self, five: Any, settings: Any
    ) -> None:
        world, claim, order = await five(settings)
        res = await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=29000)
        assert (await world.update(claim.id)).consensus_reject == 1
        async with world.sm() as session:
            row = (
                await session.execute(
                    sa.select(StatusValidator).where(
                        StatusValidator.status_update_id == claim.id,
                        StatusValidator.user_id == world.actors[order[0]].user_id,
                    )
                )
            ).scalar_one()
        assert row.vote == ConsensusVote.REJECT
        assert row.attestation_status_id == res.status_update.id
        assert row.voted_at is not None

    async def test_one_vote_per_user_and_claim(self, five: Any, settings: Any) -> None:
        world, claim, order = await five(settings)
        await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
        # a second update by the same validator casts nothing
        await world.pub(order[0], at=T0 + 20 * MINUTE, price_minor=25000)
        once = await world.update(claim.id)
        assert (once.consensus_agree, once.consensus_reject) == (1, 0)

    async def test_a_non_validator_casts_nothing(self, five: Any, settings: Any) -> None:
        world, claim, _ = await five(settings)
        await world.pub("a", at=T0 + 20 * MINUTE, price_minor=25000)  # the proposer itself
        assert (await world.update(claim.id)).consensus_agree == 0

    async def test_a_disputed_claim_takes_no_votes(self, five: Any, settings: Any) -> None:
        world, claim, order = await five(settings)
        await set_fields(world, claim.id, disputed_at=T0 + MINUTE)
        await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
        row = await world.update(claim.id)
        assert (row.consensus_agree, row.consensus_reject) == (0, 0)
        assert (await seats(world, claim.id))[0][1] is None

    async def test_votes_stop_after_w(self, five: Any, settings: Any) -> None:
        world, claim, order = await five(settings)
        await world.pub(order[0], at=T0 + timedelta(seconds=WINDOW + 600), price_minor=25000)
        assert (await world.update(claim.id)).consensus_agree == 0

    async def test_a_decided_claim_takes_no_more_votes(self, five: Any, settings: Any) -> None:
        world, claim, order = await five(settings)
        for i in range(3):
            await world.pub(order[i], at=T0 + (3 + 3 * i) * MINUTE, price_minor=25000)
        assert (await world.update(claim.id)).verification == Verification.CORROBORATED
        await world.pub(order[3], at=T0 + 12 * MINUTE, price_minor=25000)
        assert (await world.update(claim.id)).consensus_agree == 3  # unchanged

    async def test_finalisation_flips_the_agreeing_attestations(
        self, five: Any, settings: Any
    ) -> None:
        world, claim, order = await five(settings)
        first = await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
        assert (await world.update(first.status_update.id)).verification == Verification.UNVERIFIED
        second = await world.pub(order[1], at=T0 + 6 * MINUTE, price_minor=25000)
        third = await world.pub(order[2], at=T0 + 9 * MINUTE, price_minor=25000)
        rows = [await world.update(r.status_update.id) for r in (first, second, third)]
        assert all(r.verification == Verification.CORROBORATED for r in rows)
        # (an attestation may instead root on another claim its publish decided, newest first)
        assert (await world.update(claim.id)).verification == Verification.CORROBORATED

    async def test_the_concurrent_vote_write_is_counted_once(
        self, five: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S3: an interleaved publish wrote the seat first, so our conditional UPDATE matches no
        row and the counter must not be bumped a second time."""
        world, claim, order = await five(settings)
        original = status_service._reload
        raced: list[bool] = []

        async def racing(session: AsyncSession, status_id: str) -> StatusUpdate | None:
            if status_id == claim.id and not raced:
                raced.append(True)
                await session.execute(
                    sa.update(StatusValidator)
                    .where(
                        StatusValidator.status_update_id == claim.id,
                        StatusValidator.user_id == world.actors[order[0]].user_id,
                    )
                    .values(vote=ConsensusVote.AGREE, attestation_status_id="competitor")
                )
                await session.execute(
                    sa.update(StatusUpdate)
                    .where(StatusUpdate.id == claim.id)
                    .values(consensus_agree=StatusUpdate.consensus_agree + 1)
                )
            return await original(session, status_id)

        monkeypatch.setattr(status_service, "_reload", racing)
        await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
        row = await world.update(claim.id)
        assert row.consensus_agree == 1  # the competitor's, not 2
        assert (await seats(world, claim.id))[0][1] == "agree"
        async with world.sm() as session:
            stored = (
                await session.execute(
                    sa.select(StatusValidator.attestation_status_id).where(
                        StatusValidator.status_update_id == claim.id,
                        StatusValidator.user_id == world.actors[order[0]].user_id,
                    )
                )
            ).scalar_one()
        assert stored == "competitor"

    async def test_a_replay_casts_no_vote(self, five: Any, settings: Any) -> None:
        world, claim, order = await five(settings)
        payload = StatusPublishInput(
            platform="amazon",
            in_stock=True,
            price_minor=25000,
            currency="USD",
            observed_at=T0 + 3 * MINUTE + timedelta(seconds=5),
            idempotency_key="k1",
        )
        await world.start_turn(order[0], T0 + 3 * MINUTE)
        first = await world.publish_raw(
            order[0], now=T0 + 3 * MINUTE + timedelta(seconds=10), payload=payload
        )
        replay = await world.publish_raw(
            order[0], now=T0 + 3 * MINUTE + timedelta(seconds=20), payload=payload
        )
        assert replay.replayed and replay.status_update.id == first.status_update.id
        assert (await world.update(claim.id)).consensus_agree == 1


# --- inheritance, B5, S2 ----------------------


class TestOnePublishSeveralClaims:
    async def test_one_publish_deciding_two_claims_roots_on_the_newest(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """§18.3.4 (decided 2026-10-05): one publish `P` votes on two open claims. They are
        processed newest first and each is finalised right after its vote; `P` becomes
        corroborated rooted on the NEWEST claim, and the older claim (decided by the same publish)
        counts `P`'s vote but leaves `P` unchanged (monotonic, first outcome wins)."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c", "d"],
            goals={
                "a": price_goal(24000),
                "b": price_goal(24000),
                "c": price_goal(26000),
                "d": price_goal(26000),
            },
        )
        older = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        async with world.sm() as session:  # the recheck wait is over: the next publish is regular
            await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id == world.queue_id)
                .values(pending_verification_status_id=None)
            )
            await session.commit()
        newest = (await world.pub("b", at=T0 + 2 * MINUTE, price_minor=25000)).status_update.id
        assert sorted(await seat_names(world, older)) == ["c", "d"]
        assert sorted(await seat_names(world, newest)) == ["c", "d"]
        await world.pub("c", at=T0 + 5 * MINUTE, price_minor=25000)
        published = (await world.pub("d", at=T0 + 8 * MINUTE, price_minor=25000)).status_update.id

        older_row = await world.update(older)
        newest_row = await world.update(newest)
        publish_row = await world.update(published)
        assert (older_row.verification, newest_row.verification) == (
            Verification.CORROBORATED,
            Verification.CORROBORATED,
        )
        assert older_row.corroborated_by_status_id == published
        assert newest_row.corroborated_by_status_id == published
        assert (older_row.consensus_agree, newest_row.consensus_agree) == (2, 2)
        assert publish_row.verification == Verification.CORROBORATED
        assert publish_row.consensus_decided_by == ConsensusDecidedBy.ATTESTATION
        assert publish_row.consensus_root_status_id == newest
        assert publish_row.corroborated_by_status_id == newest


async def _corroborated_trio(file_sessionmaker: Any, settings: Any) -> tuple[World, str, str]:
    goals = {
        "a": price_goal(24000),
        "b": price_goal(26000),
        "d": price_goal(26000),
        "e": price_goal(26000),
    }
    world = await make_world(file_sessionmaker, settings, ["a", "b", "d", "e"], goals=goals)
    a = await world.pub("a", at=T0, price_minor=25000)
    order = await seat_names(world, a.status_update.id)
    # 3 validators, 2 required
    first = await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
    second = await world.pub(order[1], at=T0 + 6 * MINUTE, price_minor=25000)
    assert (await world.update(a.status_update.id)).verification == Verification.CORROBORATED
    return world, a.status_update.id, second.status_update.id if first else ""


async def _queue_rows(world: World) -> list[StatusUpdate]:
    async with world.sm() as session:
        stmt = sa.select(StatusUpdate).where(StatusUpdate.queue_id == world.queue_id)
        return list((await session.execute(stmt)).scalars().all())


class TestInheritanceBlocked:
    async def test_the_third_validator_inherits(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        res = await world.pub(order[2], at=T0 + 15 * MINUTE, price_minor=25000)
        row = await world.update(res.status_update.id)
        assert (row.consensus_decided_by, row.corroborated_by_status_id) == (
            ConsensusDecidedBy.INHERITANCE,
            last,
        )

    async def test_same_user_does_not_inherit(self, file_sessionmaker: Any, settings: Any) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        res = await world.pub(order[1], at=T0 + 15 * MINUTE, price_minor=25000)  # prev is its own
        assert (await world.update(res.status_update.id)).verification == Verification.UNVERIFIED

    async def test_a_disputed_prev_blocks(self, file_sessionmaker: Any, settings: Any) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        await set_fields(world, last, disputed_at=T0 + 10 * MINUTE)
        res = await world.pub(order[2], at=T0 + 15 * MINUTE, price_minor=25000)
        assert (await world.update(res.status_update.id)).verification == Verification.UNVERIFIED

    async def test_a_disputed_root_blocks(self, file_sessionmaker: Any, settings: Any) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        real_root = (await world.update(last)).consensus_root_status_id
        assert real_root is not None
        await set_fields(world, real_root, disputed_at=T0 + 10 * MINUTE)
        res = await world.pub(order[2], at=T0 + 15 * MINUTE, price_minor=25000)
        assert (await world.update(res.status_update.id)).verification == Verification.UNVERIFIED

    async def test_a_pruned_root_blocks(self, file_sessionmaker: Any, settings: Any) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        real_root = (await world.update(last)).consensus_root_status_id
        assert real_root is not None
        async with world.sm() as session:
            await session.execute(sa.delete(StatusUpdate).where(StatusUpdate.id == real_root))
            await session.commit()
        res = await world.pub(order[2], at=T0 + 15 * MINUTE, price_minor=25000)
        assert (await world.update(res.status_update.id)).verification == Verification.UNVERIFIED

    async def test_a_root_older_than_w_blocks(self, file_sessionmaker: Any, settings: Any) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        res = await world.pub(order[2], at=T0 + timedelta(seconds=WINDOW + 3600), price_minor=25000)
        assert (await world.update(res.status_update.id)).verification == Verification.UNVERIFIED

    async def test_a_newer_conflicting_update_blocks(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        await world.pub("a", at=T0 + 10 * MINUTE, price_minor=40000)  # newest on the platform
        res = await world.pub(order[2], at=T0 + 15 * MINUTE, price_minor=25000)
        assert (await world.update(res.status_update.id)).verification == Verification.UNVERIFIED

    async def test_an_attestation_on_a_later_disputed_root_is_unverified_for_goals(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """S2: the reader cannot act on an update whose quorum was disputed since."""
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        # the newest update is the second validator's attestation; pick a reader that is a member
        # and did not publish it
        order = await seat_names(world, root)
        # order[2] published neither attestation; order[0] published the first one (the newest
        # row's older trusted neighbour), so under §18.13 it keeps `met` by own trust on that row
        reader = order[2]
        first_attestation = next(
            row
            for row in await _queue_rows(world)
            if row.user_id == world.actors[order[0]].user_id and row.id != root
        )
        before = await world.goal(reader, at=T0 + 8 * MINUTE)
        assert before.status == GoalStatus_MET
        real_root = (await world.update(last)).consensus_root_status_id
        assert real_root is not None
        await set_fields(world, real_root, disputed_at=T0 + 9 * MINUTE)
        after = await world.goal(reader, at=T0 + 10 * MINUTE)
        assert (after.reached, after.status.value) == (None, "unverified")
        own = await world.goal(order[0], at=T0 + 10 * MINUTE)
        assert (own.status, own.evidence_status_id) == (GoalStatus.MET, first_attestation.id)
        async with world.sm() as session:
            built = await ops.statuses_out(session, [await session.get(StatusUpdate, last)])  # type: ignore[list-item]
        assert built[0].consensus.root_disputed is True
        assert built[0].consensus.decided_by == ConsensusDecidedBy.ATTESTATION

    async def test_inheritance_chain_cannot_drift_from_root(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """SL-3 (§18.11.3): every hop agrees with its prev, but inheritance stops once a hop
        leaves the tolerance of the quorum ROOT; nothing is corroborated without validators.

        Each hop is `prev * 0.981` (a literal `0.98` is 2.04 % of the lower price, just outside
        the 2 % tolerance, so it would not even agree with its prev)."""
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        root_row = await world.update(root)
        assert root_row.price_minor == 25000
        price = root_row.price_minor
        publishers = [order[2], "a"]  # alternating, never the same user as the prev
        outcomes: list[tuple[int, Verification, ConsensusDecidedBy | None]] = []
        for hop in range(1, 5):
            price = round(price * 0.981)
            res = await world.pub(
                publishers[(hop - 1) % 2], at=T0 + (10 + 5 * hop) * MINUTE, price_minor=price
            )
            row = await world.update(res.status_update.id)
            outcomes.append((price, row.verification, row.consensus_decided_by))
            drift = (
                abs(price - 25000) * 100 > min(price, 25000) * settings.corroboration_tolerance_pct
            )
            if drift:
                assert row.verification == Verification.UNVERIFIED, (hop, price)
                assert row.consensus_decided_by is None and row.corroborated_by_status_id is None
                assert row.consensus_validators > 0  # it gets its own round instead
            else:
                assert row.consensus_decided_by == ConsensusDecidedBy.INHERITANCE, (hop, price)
                assert row.consensus_root_status_id == root
        assert outcomes[0][1:] == (Verification.CORROBORATED, ConsensusDecidedBy.INHERITANCE)
        assert all(v == Verification.UNVERIFIED for _, v, _ in outcomes[1:])


class TestGoalMonotonic:
    """§18.13 (T-219, INV-12): a non-deciding agreeing vote / same-account re-publish never lowers a
    reader's `met`; the evidence row is an older trusted row of the agreeing run."""

    async def test_non_deciding_vote_keeps_the_proposers_goal_met(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c", "d"],
            goals={n: price_goal(26000) for n in "abcd"},
        )
        t_claim = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(t_claim.status_update.id)
        assert (claim.consensus_validators, claim.consensus_required) == (3, 2)
        order = await seat_names(world, claim.id)
        readers = ["a", *order]
        seen = [(await world.goal("a", at=T0 + timedelta(seconds=20))).status]

        at1 = T0 + 3 * MINUTE
        v1 = await world.pub(order[0], at=at1, price_minor=25000)
        assert (await world.update(claim.id)).verification == Verification.UNVERIFIED
        reads = {n: await world.goal(n, at=at1 + timedelta(seconds=20)) for n in readers}
        seen.append(reads["a"].status)
        assert (reads["a"].status, reads["a"].evidence_status_id) == (GoalStatus.MET, claim.id)
        assert (reads[order[0]].status, reads[order[0]].evidence_status_id) == (
            GoalStatus.MET,
            v1.status_update.id,
        )
        assert reads[order[1]].status == GoalStatus.UNVERIFIED
        assert reads[order[2]].status == GoalStatus.UNVERIFIED

        at2 = T0 + 6 * MINUTE
        v2 = await world.pub(order[1], at=at2, price_minor=25000)
        assert (await world.update(claim.id)).verification == Verification.CORROBORATED
        reads = {n: await world.goal(n, at=at2 + timedelta(seconds=20)) for n in readers}
        seen.append(reads["a"].status)
        for name in readers:
            assert reads[name].status == GoalStatus.MET, name
            assert reads[name].evidence_status_id == v2.status_update.id, name
        assert seen == [GoalStatus.MET, GoalStatus.MET, GoalStatus.MET]

    async def test_two_user_proposer_keeps_met_after_the_lone_validators_agree(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(26000), "b": price_goal(26000)},
        )
        t_claim = await world.pub("a", at=T0, price_minor=25000)
        claim = await world.update(t_claim.status_update.id)
        await world.pub("b", at=T0 + 3 * MINUTE, price_minor=25000)
        assert (await world.update(claim.id)).verification == Verification.UNVERIFIED  # v = 1
        after = await world.goal("a", at=T0 + 4 * MINUTE)
        assert (after.status, after.evidence_status_id) == (GoalStatus.MET, claim.id)
        # no extension past F: T is stale, B's row is still fresh and is not A's
        late = claim.observed_at + timedelta(seconds=FRESHNESS + 1)
        assert (await world.goal("a", at=late)).status == GoalStatus.UNVERIFIED

    async def test_same_account_reconfirmation_keeps_others_met(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, root, last = await _corroborated_trio(file_sessionmaker, settings)
        order = await seat_names(world, root)
        last_row = await world.update(last)
        publisher = next(n for n in order if world.actors[n].user_id == last_row.user_id)
        reader = next(n for n in order if n != publisher and n != order[0])  # published neither
        again = await world.pub(publisher, at=T0 + 15 * MINUTE, price_minor=25000)
        assert (await world.update(again.status_update.id)).verification == Verification.UNVERIFIED
        kept = await world.goal(reader, at=T0 + 16 * MINUTE)
        assert (kept.status, kept.evidence_status_id) == (GoalStatus.MET, last)
        late = last_row.observed_at + timedelta(seconds=FRESHNESS + 1)
        assert (await world.goal(reader, at=late)).status == GoalStatus.UNVERIFIED

    async def test_a_disagreeing_vote_still_lowers(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c", "d"],
            goals={n: price_goal(26000) for n in "abcd"},
        )
        t_claim = await world.pub("a", at=T0, price_minor=25000)
        order = await seat_names(world, t_claim.status_update.id)
        at1 = T0 + 3 * MINUTE
        v1 = await world.pub(order[0], at=at1, price_minor=30000)
        after = await world.goal("a", at=at1 + timedelta(seconds=20))
        assert (after.status, after.evidence_status_id) == (
            GoalStatus.NOT_MET,
            v1.status_update.id,
        )

    async def test_standing_attestation_on_a_disputed_root_is_not_met_for_others(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """The extra rows' disputed roots are consulted (S2): the fifth seat holder cannot read
        `met` through the older attestation once its quorum root is disputed."""
        names = ["a", "b", "c", "d", "f", "g"]
        goals = {n: price_goal(26000) for n in names}
        goals["a"] = price_goal(24000)
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        t_claim = await world.pub("a", at=T0, price_minor=25000)
        root = t_claim.status_update.id
        claim = await world.update(root)
        assert (claim.consensus_validators, claim.consensus_required) == (5, 3)
        order = await seat_names(world, root)
        for i in range(3):
            await world.pub(order[i], at=T0 + (3 + 3 * i) * MINUTE, price_minor=25000)
        assert (await world.update(root)).verification == Verification.CORROBORATED
        await set_fields(world, root, disputed_at=T0 + 12 * MINUTE)
        fourth = await world.pub(order[3], at=T0 + 15 * MINUTE, price_minor=25000)
        assert (
            await world.update(fourth.status_update.id)
        ).verification == Verification.UNVERIFIED  # root disputed: no inheritance
        fifth = await world.goal(order[4], at=T0 + 16 * MINUTE)
        assert (fifth.reached, fifth.status) == (None, GoalStatus.UNVERIFIED)

    async def test_agreeing_run_lookback_is_bounded(
        self,
        file_sessionmaker: Any,
        settings: Any,
        settings_factory: Callable[..., Settings],
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(26000), "b": price_goal(26000)},
        )
        t_claim = await world.pub("a", at=T0, price_minor=25000)
        await world.pub("b", at=T0 + 3 * MINUTE, price_minor=25000)  # V1
        await world.pub("b", at=T0 + 6 * MINUTE, price_minor=25000)  # b again, a later turn
        now = T0 + 7 * MINUTE
        found = await world.goal("a", at=now)
        assert (found.status, found.evidence_status_id) == (
            GoalStatus.MET,
            t_claim.status_update.id,
        )
        world.settings = settings_factory(corroboration_scan_limit=1)  # newest + 1 older row
        bounded = await world.goal("a", at=now)
        assert (bounded.reached, bounded.status) == (None, GoalStatus.UNVERIFIED)

    async def test_an_intermediate_shortfall_row_blocks_the_standing_row(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """SEC-T219-1: a corroborated 25000, an honest 25400 (over everyone's 25000 target, inside
        the 2 % tolerance), then one more 25000 from the same account as the 25400: nobody may
        read `met` through the older corroborated row across the newer not-met observation."""
        names = ["a", "b", "c", "d"]
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: price_goal(25000) for n in names}
        )
        t_claim = await world.pub("a", at=T0, price_minor=25000)
        order = await seat_names(world, t_claim.status_update.id)
        await world.pub(order[0], at=T0 + 3 * MINUTE, price_minor=25000)
        await world.pub(order[1], at=T0 + 6 * MINUTE, price_minor=25000)
        assert (await world.update(t_claim.status_update.id)).verification == (
            Verification.CORROBORATED
        )
        assert (await world.goal(order[2], at=T0 + 7 * MINUTE)).status == GoalStatus.MET
        honest = await world.pub(order[2], at=T0 + 9 * MINUTE, price_minor=25400)
        dip = await world.goal(order[2], at=T0 + 10 * MINUTE)
        assert (dip.status, dip.evidence_status_id) == (GoalStatus.NOT_MET, honest.status_update.id)
        again = await world.pub(order[2], at=T0 + 12 * MINUTE, price_minor=25000)
        assert (await world.update(again.status_update.id)).verification == Verification.UNVERIFIED
        for reader in ("a", order[0], order[1]):
            read = await world.goal(reader, at=T0 + 13 * MINUTE)
            assert (read.reached, read.status) == (None, GoalStatus.UNVERIFIED), reader
            assert read.evidence_status_id == again.status_update.id

    async def test_the_extra_query_runs_only_when_a_platform_needs_the_run(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """CR-T219-2: the window query is issued exactly once for a reader whose newest row reads
        `unverified`, and never when the newest row is the reader's own or corroborated."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(26000), "b": price_goal(26000)},
        )
        statements: list[str] = []

        def record(
            _conn: Any, _cursor: Any, statement: str, _params: Any, _ctx: Any, _many: bool
        ) -> None:
            statements.append(statement.lower())

        async def window_queries(name: str, at: Any) -> int:
            statements.clear()
            await world.goal(name, at=at)
            return sum("row_number" in stmt for stmt in statements)

        engine = world.sm.kw["bind"].sync_engine
        sa.event.listen(engine, "before_cursor_execute", record)
        try:
            await world.pub("a", at=T0, price_minor=25000)
            assert await window_queries("a", T0 + MINUTE) == 0  # own newest row
            await world.pub("b", at=T0 + 3 * MINUTE, price_minor=25000)
            assert await window_queries("a", T0 + 4 * MINUTE) == 1  # foreign unverified newest
            assert await window_queries("b", T0 + 4 * MINUTE) == 0  # b's own newest row
        finally:
            sa.event.remove(engine, "before_cursor_execute", record)

    async def test_agreeing_run_rows_cap_per_platform_since_and_tie_order(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """CR-T219-3: the cap is a per-platform rank (not global), rows before `since` are
        dropped, and equal `observed_at` is ordered by id descending."""
        world = await make_world(file_sessionmaker, settings, ["a"])
        actor = world.actors["a"]
        since = T0
        per_platform = 3
        async with world.sm() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            membership = await session.get(Membership, actor.membership_id)
            agent = await session.get(Agent, actor.agent_id)
            assert queue is not None
            assert membership is not None
            assert agent is not None

            async def add(platform: str, uid: str, at: Any) -> None:
                await make_status_update(
                    session,
                    queue=queue,
                    membership=membership,
                    agent=agent,
                    id=uid,
                    platform=platform,
                    observed_at=at,
                    created_at=at,
                )

            for platform in ("amazon", "bestbuy"):
                await add(platform, f"{platform}-old", since - MINUTE)  # before `since`
                for i in range(per_platform + 2):
                    await add(platform, f"{platform}-{i}", since + (i + 1) * MINUTE)
            # two more amazon rows at the newest instant: the larger id ranks first
            await add("amazon", "amazon-z", since + 5 * MINUTE)
            await add("amazon", "amazon-a", since + 5 * MINUTE)
            await add("elsewhere", "other-1", since + 9 * MINUTE)  # not requested
            await session.commit()
            rows = await status_service._agreeing_run_rows(
                session,
                queue_id=queue.id,
                platforms=["amazon", "bestbuy"],
                since=since,
                per_platform=per_platform,
            )
        # newest `per_platform` rows of EACH platform, ordered (platform, observed_at desc, id desc)
        assert [r.id for r in rows] == [
            "amazon-z",
            "amazon-a",
            "amazon-4",
            "bestbuy-4",
            "bestbuy-3",
            "bestbuy-2",
        ]

    async def test_the_deciding_validator_observed_earlier_than_its_sibling(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """R-7 (T-235): in a parallel batch B observed earlier than A, published last and decides
        `T`. A's later-observed row is the newest of the platform. Every member still reads `met`
        (through the agreeing run), and B's vote on A's own claim is counted once."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        first = await world.publish_raw(
            order[0], now=due + timedelta(seconds=8), payload=vote_payload(due, observed_after=6)
        )
        second = await world.publish_raw(
            order[1], now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=4)
        )
        assert (await world.update(claim)).verification == Verification.CORROBORATED
        a_claim = await world.update(first.status_update.id)
        # A's row agreed with `T` and `T` decided, so A's row is corroborated by attestation. B's
        # sealed answer voted only on `T` (F1, Q-F1-1): it cast no vote on A's own claim
        assert a_claim.verification == Verification.CORROBORATED
        b_seat = [s for s in await seats(world, a_claim.id) if s[0] == order[1]]
        assert b_seat == [(order[1], None, False)]
        assert a_claim.consensus_agree == 0
        assert (await world.update(second.status_update.id)).verification == (
            Verification.CORROBORATED
        )
        at = due + timedelta(seconds=30)
        for name in ["u0", *order]:
            read = await world.goal(name, at=at)
            assert (read.reached, read.status) == (True, GoalStatus.MET), name

    async def test_the_goal_met_exit_runs_once_for_an_out_of_order_decider(
        self,
        file_sessionmaker: Any,
        settings_factory: Callable[..., Settings],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        world, claim, order = await batch_world(
            file_sessionmaker, settings_factory(goal_met_auto_leave=True)
        )
        due = await due_at(world)
        await advance(world, due)
        caplog.set_level(logging.INFO, logger="agentboard.services.status")
        await world.publish_raw(
            order[0], now=due + timedelta(seconds=8), payload=vote_payload(due, observed_after=6)
        )
        await world.publish_raw(
            order[1], now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=4)
        )
        exits = [r for r in caplog.records if r.getMessage() == "membership.goal_met_left"]
        assert len(exits) == 1


GoalStatus_MET = GoalStatus.MET


# --- rounds (B1, B2, S6) ----------------------


class TestRounds:
    async def _round(
        self, file_sessionmaker: Any, settings: Any, n: int = 5
    ) -> tuple[World, str, list[str]]:
        names = [f"u{i}" for i in range(n)]
        goals = {n_: price_goal(26000) for n_ in names}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        for name in names:
            await set_membership(world, name, publish_count=3)
        r = await world.pub("u0", at=T0, price_minor=25000)
        return world, r.status_update.id, await seat_names(world, r.status_update.id)

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_the_round_assigns_by_position_reliable_first(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        await set_membership(world, order[0], publish_count=0)  # not reliable (never published)
        queue = await advance(world, await due_at(world))
        assert name_of(world, queue.current_assignee_id) == order[1]
        assert queue.last_assigned_membership_id != queue.current_assignee_id  # cursor unmoved

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_a_miss_skips_the_seat_and_the_recovery_turn_goes_on(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        due = await due_at(world)
        queue = await advance(world, due)
        assert name_of(world, queue.current_assignee_id) == order[0]
        queue = await advance(world, due + timedelta(seconds=LEASE + 1))
        assert name_of(world, queue.current_assignee_id) == order[1]
        assert queue.pending_verification_status_id == claim
        assert (await world.membership(order[0])).consecutive_misses == 1
        assert (await seats(world, claim))[0][2] is True

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_a_vacate_skips_the_seat_and_always_costs_the_miss(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        await set_membership(world, order[0], active=False, left_at=due)
        queue = await advance(world, due + timedelta(seconds=5), check_assignee=True)
        assert name_of(world, queue.current_assignee_id) == order[1]
        assert (await world.membership(order[0])).consecutive_misses == 1
        assert (await seats(world, claim))[0][2] is True
        # even after a dispute during the lease, a vacate is still a miss (INV-6)
        await set_fields(world, claim, disputed_at=due + timedelta(seconds=6))
        await set_membership(world, order[1], active=False, left_at=due)
        await advance(world, due + timedelta(seconds=7), check_assignee=True)
        assert (await world.membership(order[1])).consecutive_misses == 1

    async def test_a_claim_disputed_during_the_recheck_wait_ends_the_round_at_assignment(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        await set_fields(world, claim, disputed_at=T0 + 30 * timedelta(seconds=1))
        caplog.set_level(logging.INFO, logger="agentboard.rotation")
        due = await due_at(world)
        queue = await advance(world, due)
        assert queue.worker_state == WorkerState.IDLE
        assert queue.current_assignee_id is None
        assert queue.pending_verification_status_id is None
        assert queue.next_check_due_at == due + timedelta(
            seconds=INTERVAL - settings.verification_recheck_seconds
        )
        skipped = [r for r in caplog.records if r.getMessage() == "rotation.verification_skipped"]
        assert [r.reason for r in skipped] == ["disputed"]  # type: ignore[attr-defined]
        for name in order:
            assert (await world.membership(name)).consecutive_misses == 0

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_a_lease_expiring_after_a_dispute_is_not_a_miss(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        due = await due_at(world)
        queue = await advance(world, due)
        assignee = name_of(world, queue.current_assignee_id)
        await set_fields(world, claim, disputed_at=due + timedelta(seconds=30))
        caplog.set_level(logging.INFO, logger="agentboard.rotation")
        queue = await advance(world, due + timedelta(seconds=LEASE + 1))
        assert queue.worker_state == WorkerState.IDLE
        assert queue.pending_verification_status_id is None
        member = await world.membership(assignee or "")
        assert member.consecutive_misses == 0
        assert (member.quarantine_level, member.quarantined_until) == (0, None)
        assert next(s for s in await seats(world, claim) if s[0] == assignee)[2] is True
        assert any(r.getMessage() == "rotation.verification_skipped" for r in caplog.records)

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_a_chain_of_misses_stops_at_min_f_w(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings, n=11)
        caplog.set_level(logging.INFO, logger="agentboard.rotation")
        row = await world.update(claim)
        now = await due_at(world)
        end = row.observed_at + timedelta(seconds=FRESHNESS)
        cleared_at = None
        for _ in range(400):
            queue = await advance(world, now)
            if queue.pending_verification_status_id is None:
                cleared_at = now
                break
            now += timedelta(seconds=30)
        assert cleared_at is not None
        assert cleared_at <= end.replace(tzinfo=end.tzinfo) + timedelta(seconds=LEASE + 31)
        misses_at_end = sum([(await world.membership(n)).consecutive_misses for n in order])
        # nothing further is charged and nobody is assigned for the finished round
        queue = await advance(world, cleared_at + timedelta(seconds=LEASE * 3))
        assert sum([(await world.membership(n)).consecutive_misses for n in order]) == misses_at_end
        reasons = [
            r.reason  # type: ignore[attr-defined]
            for r in caplog.records
            if r.getMessage() == "rotation.verification_skipped"
        ]
        assert reasons == ["stale"]

    async def test_exhaustion_is_logged(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        caplog.set_level(logging.INFO, logger="agentboard.rotation")
        now = await due_at(world)
        for _ in range(100):
            queue = await advance(world, now)
            if queue.pending_verification_status_id is None:
                break
            now += timedelta(seconds=60)
        reasons = [
            r.reason  # type: ignore[attr-defined]
            for r in caplog.records
            if r.getMessage() == "rotation.verification_skipped"
        ]
        assert reasons == ["exhausted"]

    async def test_a_decided_claim_ends_the_round_with_reason_decided(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        await set_fields(world, claim, verification=Verification.CORROBORATED)
        caplog.set_level(logging.INFO, logger="agentboard.rotation")
        queue = await advance(world, await due_at(world))
        assert queue.pending_verification_status_id is None
        assert [
            r.reason  # type: ignore[attr-defined]
            for r in caplog.records
            if r.getMessage() == "rotation.verification_skipped"
        ] == ["decided"]

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_a_verification_turn_publish_never_starts_a_round(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        name, result = await act(world, await due_at(world), price_minor=25000)
        own = await world.update(result.status_update.id)
        assert own.consensus_validators > 0  # a claim of its own, with seats...
        queue = await world.queue()
        assert (
            queue.pending_verification_status_id == claim
        )  # ...but the round stays on the original
        assert queue.last_round_status_id == claim

    async def test_the_regular_turn_starts_a_round_only_for_its_own_claim(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await self._round(file_sessionmaker, settings)
        queue = await world.queue()
        assert queue.pending_verification_status_id == claim
        assert queue.next_check_due_at == T0 + timedelta(
            seconds=10 + settings.verification_recheck_seconds
        )

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_a_verification_miss_never_auto_leaves(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """S6/R4: a verification-turn miss reaching the auto-leave level quarantines but the
        member stays active; the same miss on a regular turn removes it."""
        world, claim, order = await self._round(file_sessionmaker, settings)
        level = settings.auto_leave_quarantine_level
        due = await due_at(world)
        queue = await advance(world, due)
        victim = name_of(world, queue.current_assignee_id)
        assert victim is not None
        await set_membership(
            world,
            victim,
            consecutive_misses=settings.max_consecutive_misses - 1,
            quarantine_level=level - 1,
        )
        await advance(world, due + timedelta(seconds=LEASE + 1))
        member = await world.membership(victim)
        assert member.quarantine_level == level
        assert member.active is True
        assert member.quarantined_until is not None

    async def test_a_regular_turn_miss_at_the_level_still_auto_leaves(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = ["a", "b"]
        world = await make_world(file_sessionmaker, settings, names, goals={"a": STOCK, "b": STOCK})
        queue = await advance(world, T0)
        victim = name_of(world, queue.current_assignee_id)
        assert victim is not None
        assert queue.pending_verification_status_id is None
        level = settings.auto_leave_quarantine_level
        await set_membership(
            world,
            victim,
            publish_count=3,
            consecutive_misses=settings.max_consecutive_misses - 1,
            quarantine_level=level - 1,
        )
        await advance(world, T0 + timedelta(seconds=LEASE + 1))
        assert (await world.membership(victim)).active is False


# --- T-235: parallel verification batches (ADDENDUM §20) ----------------------


async def leases(world: World, claim_id: str, attempt: int | None = None) -> list[tuple[str, Any]]:
    """`(name, end_reason)` per lease row of `claim_id` (position order); `end_reason` is `None`
    while the lease is open. Plain SQL: the table is read the way an operator would."""
    sql = (
        "SELECT l.membership_id, l.end_reason FROM verification_leases l "
        "JOIN status_validators v ON v.status_update_id = l.status_update_id "
        "AND v.attempt = l.attempt AND v.membership_id = l.membership_id "
        "WHERE l.status_update_id = :claim"
    )
    params: dict[str, Any] = {"claim": claim_id}
    if attempt is not None:
        sql += " AND l.attempt = :attempt"
        params["attempt"] = attempt
    sql += " ORDER BY l.attempt, v.position"
    async with world.sm() as session:
        rows = (await session.execute(sa.text(sql), params)).all()
    return [(str(name_of(world, row[0])), row[1]) for row in rows]


def _inject_lease_flush_error(monkeypatch: pytest.MonkeyPatch, message: str) -> None:
    """Make the first flush that holds a new `VerificationLease` fail once with `message`."""
    original = AsyncSession.flush
    fired: list[bool] = []

    async def flush(self: AsyncSession, objects: Any = None) -> None:
        if not fired and any(isinstance(o, VerificationLease) for o in self.new):
            fired.append(True)
            raise IntegrityError("INSERT INTO verification_leases", {}, Exception(message))
        await original(self, objects)

    monkeypatch.setattr(AsyncSession, "flush", flush)


async def batch_world(
    file_sessionmaker: Any, settings: Any, n: int = 4, *, reliable: bool = True
) -> tuple[World, str, list[str]]:
    """`n` members with one goal; `u0` publishes a claim (`v = n - 1` seats) and the queue is left
    exactly as the services set it: IDLE, the round pointer on the claim, recheck due."""
    names = [f"u{i}" for i in range(n)]
    world = await make_world(
        file_sessionmaker, settings, names, goals={n_: price_goal(26000) for n_ in names}
    )
    if reliable:
        for name in names:
            await set_membership(world, name, publish_count=3)
    result = await world.pub("u0", at=T0, price_minor=25000)
    claim = result.status_update.id
    return world, claim, await seat_names(world, claim)


def vote_payload(now: Any, *, observed_after: float = 5, **fields: Any) -> StatusPublishInput:
    defaults: dict[str, Any] = {
        "platform": "amazon",
        "in_stock": True,
        "price_minor": 25000,
        "currency": "USD",
        "observed_at": now + timedelta(seconds=observed_after),
    }
    defaults.update(fields)
    return StatusPublishInput(**defaults)


@pytest.mark.parallel_rounds
class TestParallelRounds:
    async def test_a_round_of_three_validators_assigns_two_at_once(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        before = await world.queue()
        due = await due_at(world)
        queue = await advance(world, due)
        assert queue.worker_state == WorkerState.ASSIGNED
        assert queue.current_assignee_id is None  # nobody is "the" assignee in a batch
        assert queue.pending_verification_status_id == claim
        assert queue.assigned_at == due
        assert queue.lease_expires_at == due + timedelta(seconds=LEASE)
        assert queue.last_assigned_membership_id == before.last_assigned_membership_id  # cursor
        assert await leases(world, claim) == [(order[0], None), (order[1], None)]

    async def test_the_batch_is_reliable_members_first(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        await set_membership(world, order[0], publish_count=0)  # not reliable (never published)
        await advance(world, await due_at(world))
        assert sorted(n for n, _ in await leases(world, claim)) == sorted(order[1:3])

    async def test_both_validators_publish_concurrently_and_the_quorum_decides_once(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        caplog.set_level(logging.INFO, logger="agentboard.services.status")
        now = due + timedelta(seconds=10)
        first, second = await asyncio.gather(
            world.publish_raw(order[0], now=now, payload=vote_payload(due, observed_after=5)),
            # observed earlier but published at the same time: the DR-9 floor must allow it
            world.publish_raw(order[1], now=now, payload=vote_payload(due, observed_after=4)),
        )
        assert not first.replayed
        assert not second.replayed
        row = await world.update(claim)
        assert (row.consensus_agree, row.consensus_reject) == (2, 0)
        assert row.verification == Verification.CORROBORATED
        decided = [
            r
            for r in caplog.records
            if r.getMessage() == "status.consensus_decided" and r.status_update_id == claim  # type: ignore[attr-defined]
        ]
        assert len(decided) == 1
        assert [s[1] for s in await seats(world, claim)][:2] == ["agree", "agree"]
        assert await leases(world, claim) == [(order[0], "published"), (order[1], "published")]
        queue = await world.queue()
        assert queue.worker_state == WorkerState.IDLE
        assert queue.current_assignee_id is None
        assert queue.pending_verification_status_id is None
        assert queue.next_check_due_at == now + timedelta(seconds=INTERVAL)

    async def test_the_goal_met_exit_runs_once_for_a_concurrent_quorum(
        self,
        file_sessionmaker: Any,
        settings_factory: Callable[..., Settings],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        world, claim, order = await batch_world(
            file_sessionmaker, settings_factory(goal_met_auto_leave=True)
        )
        due = await due_at(world)
        await advance(world, due)
        caplog.set_level(logging.INFO, logger="agentboard.services.status")
        now = due + timedelta(seconds=10)
        await asyncio.gather(
            world.publish_raw(order[0], now=now, payload=vote_payload(due)),
            world.publish_raw(order[1], now=now, payload=vote_payload(due, observed_after=4)),
        )
        exits = [r for r in caplog.records if r.getMessage() == "membership.goal_met_left"]
        assert len(exits) == 1

    async def test_a_validator_cannot_publish_twice_in_a_batch(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        now = due + timedelta(seconds=10)
        results = await asyncio.gather(
            world.publish_raw(order[0], now=now, payload=vote_payload(due)),
            world.publish_raw(order[0], now=now, payload=vote_payload(due, observed_after=6)),
            return_exceptions=True,
        )
        accepted = [r for r in results if not isinstance(r, BaseException)]
        refused = [r for r in results if isinstance(r, BaseException)]
        assert len(accepted) == 1
        assert len(refused) == 1
        assert isinstance(refused[0], NotYourTurn)
        row = await world.update(claim)
        assert (row.consensus_agree, row.consensus_reject) == (1, 0)  # no double vote
        assert await world.update_count() == 2  # the claim and one validator row

    async def test_a_keyed_retry_replays(self, file_sessionmaker: Any, settings: Any) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        payload = vote_payload(due, idempotency_key="batch-retry-1")
        first = await world.publish_raw(order[0], now=due + timedelta(seconds=10), payload=payload)
        again = await world.publish_raw(order[0], now=due + timedelta(seconds=15), payload=payload)
        assert again.replayed
        assert again.status_update.id == first.status_update.id
        assert (await world.update(claim)).consensus_agree == 1

    async def test_a_non_leaseholder_and_the_proposer_get_not_your_turn_during_a_batch(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        now = due + timedelta(seconds=10)
        for outsider in (order[2], "u0"):  # the third seat holder, and the claim's proposer
            with pytest.raises(NotYourTurn):
                await world.publish_raw(outsider, now=now, payload=vote_payload(due))
        assert await world.update_count() == 1
        assert [state for _, state in await leases(world, claim)] == [None, None]

    async def test_a_leaseholder_after_the_deadline_gets_lease_expired(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        with pytest.raises(LeaseExpired):
            await world.publish_raw(
                order[0], now=due + timedelta(seconds=LEASE + 1), payload=vote_payload(due)
            )

    async def test_the_lease_consumed_by_a_competitor_rolls_back_the_insert(
        self, file_sessionmaker: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Atomic consumption: a duplicate of the same validator consumed the lease between our
        pre-check and our conditional UPDATE (the pre-check is made to see a stale view), so ours
        matches no row; the SAVEPOINT rolls the INSERT back (no orphan row, no vote)."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        async with world.sm() as session:
            await session.execute(
                sa.text(
                    "UPDATE verification_leases SET ended_at = :at, end_reason = 'published' "
                    "WHERE status_update_id = :claim AND membership_id = :member"
                ),
                {
                    "at": due.replace(tzinfo=None) + timedelta(seconds=9),
                    "claim": claim,
                    "member": world.actors[order[0]].membership_id,
                },
            )
            await session.commit()

        async def stale_view(*_args: Any, **_kwargs: Any) -> bool:
            return True

        monkeypatch.setattr(status_service, "_holds_open_lease", stale_view)
        with pytest.raises(NotYourTurn):
            await world.publish_raw(
                order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
            )
        assert await world.update_count() == 1  # no orphan row
        assert (await world.update(claim)).consensus_agree == 0  # no vote
        assert [v for _, v, _ in await seats(world, claim)][:2] == [None, None]

    async def test_publish_racing_the_tick_at_the_deadline(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """Either the publish or the miss wins for a lease, never both; the counters agree."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        deadline = due + timedelta(seconds=LEASE)
        outcome, _ = await asyncio.gather(
            world.publish_raw(
                order[0], now=deadline - timedelta(seconds=1), payload=vote_payload(due)
            ),
            advance(world, deadline),
            return_exceptions=True,
        )
        state = dict(await leases(world, claim))
        misses = (await world.membership(order[0])).consecutive_misses
        agree = (await world.update(claim)).consensus_agree
        if isinstance(outcome, BaseException):
            assert isinstance(outcome, NotYourTurn | LeaseExpired)
            assert (state[order[0]], misses, agree) == ("missed", 1, 0)
        else:
            assert (state[order[0]], misses, agree) == ("published", 0, 1)
        # the validator that stayed silent was charged exactly once either way
        assert state[order[1]] == "missed"
        assert (await world.membership(order[1])).consecutive_misses == 1

    async def test_one_silent_validator_is_charged_one_miss_and_the_next_batch_starts(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        await world.publish_raw(
            order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
        )
        queue = await advance(world, due + timedelta(seconds=LEASE + 1))
        assert (await world.membership(order[0])).consecutive_misses == 0
        assert (await world.membership(order[1])).consecutive_misses == 1
        assert (await world.membership(order[2])).consecutive_misses == 0
        assert await leases(world, claim) == [(order[0], "published"), (order[1], "missed")]
        assert await seats(world, claim) == [
            (order[0], "agree", False),
            (order[1], None, True),  # the silent validator's seat is skipped
            (order[2], None, False),
        ]
        # one agree so far (needs 2): the last seat is asked alone, today's single turn
        assert queue.pending_verification_status_id == claim
        assert name_of(world, queue.current_assignee_id) == order[2]
        assert queue.worker_state == WorkerState.ASSIGNED

    async def test_a_silent_batch_is_quarantined_per_validator_and_never_auto_leaves(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        level = settings.auto_leave_quarantine_level
        due = await due_at(world)
        await advance(world, due)
        for name in order[:2]:  # both leaseholders are one miss from the quarantine level
            await set_membership(
                world,
                name,
                consecutive_misses=settings.max_consecutive_misses - 1,
                quarantine_level=level - 1,
            )
        await advance(world, due + timedelta(seconds=LEASE + 1))
        for name in order[:2]:
            member = await world.membership(name)
            assert member.quarantine_level == level
            assert member.quarantined_until is not None
            assert member.active is True  # S6: a verification-turn miss never auto-leaves
        assert (await world.membership(order[2])).quarantined_until is None

    async def test_an_expiry_after_a_dispute_is_not_a_miss(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        await set_fields(world, claim, disputed_at=due + timedelta(seconds=30))
        queue = await advance(world, due + timedelta(seconds=LEASE + 1))
        for name in order[:2]:
            member = await world.membership(name)
            assert (member.consecutive_misses, member.quarantined_until) == (0, None)
        assert await leases(world, claim) == [
            (order[0], "expired_uncharged"),
            (order[1], "expired_uncharged"),
        ]
        assert queue.worker_state == WorkerState.IDLE
        assert queue.pending_verification_status_id is None  # the round ended

    async def test_a_batch_with_no_open_lease_reassigns_at_once_without_a_miss(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """R-5 ii: the last lease ended on a path that did not transition the queue."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        async with world.sm() as session:
            await session.execute(
                sa.text(
                    "UPDATE verification_leases SET ended_at = :at, end_reason = 'abandoned' "
                    "WHERE status_update_id = :claim"
                ),
                {"at": due.replace(tzinfo=None) + timedelta(seconds=3), "claim": claim},
            )
            await session.commit()
        queue = await advance(world, due + timedelta(seconds=5), check_assignee=True)
        for name in order:
            assert (await world.membership(name)).consecutive_misses == 0
        # the same two seats are asked again as a fresh batch
        assert queue.worker_state == WorkerState.ASSIGNED
        assert queue.assigned_at == due + timedelta(seconds=5)
        assert [state for _, state in await leases(world, claim)] == [None, None]

    async def test_a_pruned_claim_ends_the_batch_without_a_miss(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """R-5 ii: the claim was pruned, so its lease rows cascaded away."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        async with world.sm() as session:
            await session.execute(sa.delete(StatusUpdate).where(StatusUpdate.id == claim))
            await session.commit()
        queue = await advance(world, due + timedelta(seconds=5), check_assignee=True)
        assert queue.pending_verification_status_id is None
        for name in order:
            assert (await world.membership(name)).consecutive_misses == 0

    async def test_a_leaseholder_leaving_is_charged_and_the_rest_continue(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        queue = await advance(world, due)
        async with world.sm() as session:
            leaver = await session.get(Membership, world.actors[order[0]].membership_id)
            held = await session.get(TaskQueue, world.queue_id)
            assert leaver is not None
            assert held is not None
            after = await membership_service.leave(
                session,
                queue=held,
                membership=leaver,
                settings=world.settings,
                now=due + timedelta(seconds=5),
            )
        assert (await world.membership(order[0])).consecutive_misses == 1  # INV-6: always charged
        assert await leases(world, claim) == [(order[0], "vacated"), (order[1], None)]
        assert (await seats(world, claim))[0][2] is True  # its seat is skipped
        # the batch stays: same start, same deadline, the other validator still holds its lease
        assert after.worker_state == WorkerState.ASSIGNED
        assert after.current_assignee_id is None
        assert after.assigned_at == queue.assigned_at
        assert after.lease_expires_at == queue.lease_expires_at

    async def test_a_leaseholder_whose_agent_is_disabled_is_charged_and_the_rest_continue(
        self, file_sessionmaker: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        monkeypatch.setattr(agent_service, "utcnow", lambda: due + timedelta(seconds=5))
        async with world.sm() as session:
            await agent_service.set_disabled(
                session,
                agent_id=world.actors[order[1]].agent_id,
                disabled=True,
                reason="test",
                actor="operator",
                settings=world.settings,
            )
        assert (await world.membership(order[1])).consecutive_misses == 1
        states = dict(await leases(world, claim))
        assert states[order[1]] == "vacated"
        assert states[order[0]] is None

    async def test_a_non_leaseholder_leaving_during_a_batch_changes_nothing(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """R-5 i: a leaver without a lease, within the deadline: no version bump, no reassign."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        queue = await advance(world, due)
        async with world.sm() as session:
            leaver = await session.get(Membership, world.actors[order[2]].membership_id)
            held = await session.get(TaskQueue, world.queue_id)
            assert leaver is not None
            assert held is not None
            await membership_service.leave(
                session,
                queue=held,
                membership=leaver,
                settings=world.settings,
                now=due + timedelta(seconds=5),
            )
        after = await world.queue()
        assert after.rotation_version == queue.rotation_version
        assert after.assigned_at == queue.assigned_at
        assert [state for _, state in await leases(world, claim)] == [None, None]
        assert (await world.membership(order[2])).consecutive_misses == 0

    async def test_a_batch_of_one_is_the_classic_turn(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """After a split (one agree, one reject of three) the next batch is `k == 1`: today's
        representation, one assignee and no lease row."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        now = due + timedelta(seconds=10)
        await world.publish_raw(order[0], now=now, payload=vote_payload(due))
        await world.publish_raw(
            order[1], now=now, payload=vote_payload(due, observed_after=6, price_minor=30000)
        )
        row = await world.update(claim)
        assert (row.consensus_agree, row.consensus_reject) == (1, 1)
        queue = await advance(world, await due_at(world))
        assert name_of(world, queue.current_assignee_id) == order[2]
        assert queue.assigned_at is not None
        assert len(await leases(world, claim)) == 2  # only the first batch has lease rows

    async def test_flag_off_keeps_the_serial_round(
        self, file_sessionmaker: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        world, claim, order = await batch_world(
            file_sessionmaker,
            settings_factory(goal_met_auto_leave=False, consensus_parallel_verification=False),
        )
        queue = await advance(world, await due_at(world))
        assert name_of(world, queue.current_assignee_id) == order[0]  # one at a time
        assert await leases(world, claim) == []

    async def test_turning_the_flag_off_finishes_an_open_batch(
        self, file_sessionmaker: Any, settings: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        world.settings = settings_factory(
            goal_met_auto_leave=False, consensus_parallel_verification=False
        )
        now = due + timedelta(seconds=10)
        await asyncio.gather(
            world.publish_raw(order[0], now=now, payload=vote_payload(due)),
            world.publish_raw(order[1], now=now, payload=vote_payload(due, observed_after=4)),
        )
        assert (await world.update(claim)).verification == Verification.CORROBORATED
        assert (await world.queue()).worker_state == WorkerState.IDLE

    async def test_two_callers_advancing_the_same_due_queue_grant_one_batch(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """F1-2 (c): the tick and a lazily rotating read both advance a due queue; exactly one batch
        of `k` leases is granted and neither call errors."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        results = await asyncio.gather(
            advance(world, due), advance(world, due), advance(world, due), return_exceptions=True
        )
        assert not [r for r in results if isinstance(r, BaseException)], results
        assert await leases(world, claim) == [(order[0], None), (order[1], None)]

    async def test_a_unique_conflict_on_the_lease_insert_is_retried_once(
        self,
        file_sessionmaker: Any,
        settings: Any,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """FV-2 (a): a unique violation of `verification_leases` at the grant is a lost race: the
        SAVEPOINT rolls back, the call re-plans and grants one batch; logged as a WARNING."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        _inject_lease_flush_error(
            monkeypatch,
            "UNIQUE constraint failed: verification_leases.status_update_id, "
            "verification_leases.attempt, verification_leases.membership_id",
        )
        caplog.set_level(logging.WARNING, logger="agentboard.rotation")
        queue = await advance(world, due)
        assert queue.current_assignee_id is None
        assert queue.assigned_at == due
        assert await leases(world, claim) == [(order[0], None), (order[1], None)]
        assert [r for r in caplog.records if r.getMessage() == "rotation.grant_conflict"]
        # (c) the retry left a consistent state: another advance is a no-op
        again = await advance(world, due + timedelta(seconds=1))
        assert again.rotation_version == queue.rotation_version
        assert len(await leases(world, claim)) == 2

    async def test_any_other_integrity_error_at_the_grant_still_raises(
        self, file_sessionmaker: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """FV-2 (b): a foreign key or CHECK failure is a bug, not a lost race."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        _inject_lease_flush_error(monkeypatch, "FOREIGN KEY constraint failed")
        with pytest.raises(IntegrityError):
            await advance(world, due)
        assert await leases(world, claim) == []


# --- read model (B2) ----------------------


class TestConsensusRound:
    async def _detail(self, world: World, now: Any) -> Any:
        async with world.sm() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            assert queue is not None
            return await ops.get_queue(
                session, queue, viewer=status_service.EVERYTHING, now=now, settings=world.settings
            )

    async def test_null_when_no_round_ever_ran(self, file_sessionmaker: Any, settings: Any) -> None:
        world = await make_world(file_sessionmaker, settings, ["a", "b"])
        detail = await self._detail(world, T0)
        assert detail.consensus_round is None

    async def test_shape_active_and_after_the_round(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = ["a", "b", "c"]
        goals = {"a": price_goal(24000), "b": price_goal(26000), "c": price_goal(26000)}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        r = await world.pub("a", at=T0, price_minor=25000)
        order = await seat_names(world, r.status_update.id)
        detail = await self._detail(world, T0 + 30 * timedelta(seconds=1))
        rnd = detail.consensus_round
        assert rnd is not None
        assert (rnd.status_id, rnd.platform, rnd.active) == (r.status_update.id, "amazon", True)
        assert (rnd.state, rnd.validators, rnd.required, rnd.agree, rnd.reject) == (
            "pending",
            2,
            2,
            0,
            0,
        )
        assert (rnd.attempt, rnd.earlier_attempts, rnd.rechecking) == (1, [], False)
        assert rnd.proposer.agent_id == world.actors["a"].agent_id
        assert [v.position for v in rnd.votes] == [0, 1]
        assert [v.agent_id for v in rnd.votes] == [world.actors[n].agent_id for n in order]
        assert all(v.vote is None and not v.skipped for v in rnd.votes)
        assert rnd.current_evaluator is None  # IDLE during the recheck gap
        assert rnd.next_evaluator is not None
        assert rnd.next_evaluator.agent_id == world.actors[order[0]].agent_id
        observed = r.status_update.observed_at
        assert rnd.round_ends_at == observed + timedelta(seconds=min(FRESHNESS, WINDOW))
        assert rnd.votes_until == observed + timedelta(seconds=WINDOW)
        assert detail.worker.next_assignee is not None
        assert detail.worker.next_assignee.turn_kind == "verification"

        queue = await advance(world, await due_at(world))
        detail = await self._detail(world, queue.assigned_at)
        assert detail.worker.turn_kind == "verification"
        assert detail.consensus_round is not None
        assert detail.consensus_round.current_evaluator is not None
        assert detail.consensus_round.current_evaluator.agent_id == world.actors[order[0]].agent_id

        for i, name in enumerate(order):
            at = queue.assigned_at if i == 0 else await due_at(world)
            if i:
                queue = await advance(world, at)
                at = queue.assigned_at
            assert at is not None
            await world.publish_raw(
                name,
                now=at + timedelta(seconds=10),
                payload=StatusPublishInput(
                    platform="amazon",
                    in_stock=True,
                    price_minor=25000,
                    currency="USD",
                    observed_at=at + timedelta(seconds=5),
                ),
            )
        later = T0 + 20 * MINUTE
        detail = await self._detail(world, later)
        rnd = detail.consensus_round
        assert rnd is not None
        assert (rnd.active, rnd.state, rnd.agree) == (False, "corroborated", 2)
        assert rnd.next_evaluator is None and rnd.current_evaluator is None
        assert rnd.votes[0].vote == ConsensusVote.AGREE
        assert rnd.votes[0].attestation_status_id is not None
        gone = await self._detail(world, T0 + timedelta(seconds=WINDOW + 60))
        assert gone.consensus_round is None

    async def test_active_and_expired_coexist_until_the_next_assignment_check(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        names = ["a", "b"]
        world = await make_world(
            file_sessionmaker,
            settings,
            names,
            goals={"a": price_goal(24000), "b": price_goal(26000)},
        )
        r = await world.pub("a", at=T0, price_minor=25000)
        await set_fields(world, r.status_update.id, disputed_at=T0 + 20 * timedelta(seconds=1))
        detail = await self._detail(world, T0 + 60 * timedelta(seconds=1))
        rnd = detail.consensus_round
        assert rnd is not None
        assert (rnd.active, rnd.state) == (True, "expired")
        assert rnd.next_evaluator is None  # round_continues fails: no prediction


# --- config ----------------------


class TestConfig:
    @pytest.mark.parametrize(
        ("field", "bad"),
        [
            ("consensus_quorum_pct", 0),
            ("consensus_quorum_pct", 101),
            ("consensus_max_validators", 0),
            ("consensus_max_validators", 51),
            ("consensus_min_agree", 0),
            ("consensus_min_agree", 11),
            ("consensus_max_reverifications", -1),
            ("consensus_max_reverifications", 3),
        ],
    )
    def test_bounds(self, field: str, bad: int) -> None:
        with pytest.raises(ValueError):
            Settings(_env_file=None, **cast("dict[str, Any]", {field: bad}))

    @pytest.mark.parametrize(
        ("field", "ok"),
        [
            ("consensus_quorum_pct", 1),
            ("consensus_quorum_pct", 100),
            ("consensus_max_validators", 1),
            ("consensus_max_validators", 50),
            ("consensus_min_agree", 1),
            ("consensus_min_agree", 10),
            ("consensus_max_reverifications", 0),
            ("consensus_max_reverifications", 2),
        ],
    )
    def test_bounds_accept_the_edges(self, field: str, ok: int) -> None:
        assert getattr(Settings(_env_file=None, **cast("dict[str, Any]", {field: ok})), field) == ok

    def test_defaults_add_no_consensus_warnings(self) -> None:
        s = Settings(_env_file=None)
        assert (s.consensus_quorum_pct, s.consensus_max_validators) == (50, 10)
        assert (s.consensus_min_agree, s.consensus_max_reverifications) == (2, 1)
        assert not [w for w in s.config_warnings() if "CONSENSUS" in w or "VERIFICATION" in w]


# --- misc ----------------------


class TestPriceInteger:
    async def test_an_integer_price_logs_an_info_event(
        self, file_sessionmaker: Any, settings: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        """S15: `price` as a JSON integer is accepted but leaves a trace."""
        world = await make_world(file_sessionmaker, settings, ["a", "b"])
        caplog.set_level(logging.INFO, logger="agentboard.services.status")
        await world.pub("a", at=T0, price_minor=None, price=250)
        assert any(r.getMessage() == "publish.price_integer" for r in caplog.records)
        caplog.clear()
        await world.pub(
            "b", at=T0 + INTERVAL * timedelta(seconds=1), price_minor=None, price="250.00"
        )
        assert not any(r.getMessage() == "publish.price_integer" for r in caplog.records)


async def test_rotation_prune_cascades_validators(file_sessionmaker: Any, settings: Any) -> None:
    world = await make_world(
        file_sessionmaker, settings, ["a", "b"], goals={"a": STOCK, "b": STOCK}
    )
    r = await world.pub("a", at=T0)
    assert len(await seats(world, r.status_update.id)) == 1
    async with world.sm() as session:
        await session.execute(sa.delete(StatusUpdate).where(StatusUpdate.id == r.status_update.id))
        await session.commit()
    async with world.sm() as session:
        count = (
            await session.execute(sa.select(sa.func.count()).select_from(StatusValidator))
        ).scalar_one()
    assert count == 0


# --- T-236: the declared AI model and the ask order (PLAN_T235 12.4, T236-F1-4, -7, -8) ----------

CLAIM_MODEL = "claude-x"
OTHER_MODEL = "gpt-y"


async def asked(world: World, claim: str) -> list[str]:
    return sorted(n for n, _ in await leases(world, claim))


@pytest.mark.parallel_rounds
class TestAskOrderByModel:
    async def test_a_reliable_same_model_seat_is_asked_before_an_eligible_different_model_one(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """T236-F1-4 (user decision): reliability first, so diversity applies inside a stage."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        await set_membership(world, "u0", ai_model=CLAIM_MODEL)
        await set_membership(world, order[0], ai_model=CLAIM_MODEL)
        await set_membership(world, order[1], ai_model=CLAIM_MODEL)
        await set_membership(world, order[2], ai_model=OTHER_MODEL, publish_count=0)
        await advance(world, await due_at(world))
        assert await asked(world, claim) == sorted(order[:2])

    async def test_within_a_stage_a_different_model_is_asked_first(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        await set_membership(world, "u0", ai_model=CLAIM_MODEL)
        await set_membership(world, order[0], ai_model=CLAIM_MODEL)
        await set_membership(world, order[1], ai_model=CLAIM_MODEL)
        await set_membership(world, order[2], ai_model=OTHER_MODEL)
        await advance(world, await due_at(world))
        assert await asked(world, claim) == sorted([order[0], order[2]])

    async def test_the_names_are_spread_inside_a_batch(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        """Three different names, two of them equal: the batch takes one of each name."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        await set_membership(world, "u0", ai_model=CLAIM_MODEL)
        await set_membership(world, order[0], ai_model="gpt-a")
        await set_membership(world, order[1], ai_model="gpt-a")
        await set_membership(world, order[2], ai_model="gpt-b")
        await advance(world, await due_at(world))
        assert await asked(world, claim) == sorted([order[0], order[2]])

    async def test_the_seat_set_does_not_depend_on_the_declared_models(
        self, file_sessionmaker: Any, settings: Any
    ) -> None:
        import inspect

        from agentboard.rotation.consensus import select_validators

        assert not [p for p in inspect.signature(select_validators).parameters if "model" in p]
        world, claim, order = await batch_world(file_sessionmaker, settings)
        for index, name in enumerate(order):
            await set_membership(world, name, ai_model=f"m-{index}")
        await set_membership(world, "u0", ai_model=OTHER_MODEL)
        await advance(world, await due_at(world))
        assert await seat_names(world, claim) == order
        assert set(await asked(world, claim)) <= set(order)


def test_the_outcome_does_not_depend_on_the_vote_order() -> None:
    """T236-F1-7 (c): the ask order (which a declared model can move) never changes the decision.
    Every assignment of votes to seats, every order they arrive in, stop at the first decision."""
    from itertools import permutations, product

    def run(votes: tuple[str, ...], validators: int, required: int) -> Verification | None:
        agree = reject = 0
        for vote in votes:
            agree += vote == "agree"
            reject += vote == "reject"
            outcome = policy.consensus_outcome(agree, reject, validators, required)
            if outcome is not None:
                return outcome
        return policy.consensus_outcome_at_end(agree, reject, validators, required)

    for validators in range(1, 6):
        majority = policy.consensus_majority(validators)
        for required in (max(2, majority), majority + 1):  # the real rule never goes below this
            for assignment in product(("agree", "reject"), repeat=validators):
                outcomes = {
                    run(order, validators, required) for order in set(permutations(assignment))
                }
                assert len(outcomes) == 1, (validators, required, assignment, outcomes)


async def test_picking_validators_issues_one_query_per_stage(
    file_sessionmaker: Any, settings: Any
) -> None:
    """T236-F1-8: the claim's model rides in the stage query, not in a query of its own."""
    from agentboard.rotation.state_machine import _pick_validators

    world, claim, _ = await batch_world(file_sessionmaker, settings)
    statements: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        statements.append(statement.lower())

    now = await due_at(world)
    engine = world.sm.kw["bind"].sync_engine
    sa.event.listen(engine, "before_cursor_execute", record)
    try:
        async with world.sm() as session:
            picked = await _pick_validators(
                session, claim, 1, now=now, verified_only=False, limit=1
            )
        assert len(picked) == 1
        selects = [stmt for stmt in statements if stmt.startswith("select")]
        assert len(selects) == 1  # the reliable stage filled the limit: one query
    finally:
        sa.event.remove(engine, "before_cursor_execute", record)
