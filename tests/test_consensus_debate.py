# ruff: noqa: PLR2004  # literal prices and counts, as in the §18.3.3 worked examples
"""Strict majority, `debated`, one re-verification, arc pinning and the verified-only gate
(DESIGN_ADDENDUM §18.11.1 - §18.11.4; T-186). Real services, an injected clock, a file-backed
engine, like `tests/test_consensus.py`, whose helpers are reused."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa

from agentboard import policy
from agentboard.api import operations as ops
from agentboard.config import Settings
from agentboard.models import (
    ConsensusDecidedBy,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    User,
    Verification,
)
from agentboard.rotation import consensus as consensus_rules
from agentboard.services import flag_service, status_service
from agentboard.services.status_service import StatusPublishInput
from tests.test_consensus import (
    MINUTE,
    STOCK,
    WINDOW,
    act,
    advance,
    due_at,
    leases,
    name_of,
    price_goal,
    seat_names,
    seats,
    set_fields,
    set_membership,
    vote_payload,
)
from tests.test_status_service import LEASE, T0, World, make_world

pytestmark = pytest.mark.usefixtures("email_features")


@pytest.fixture
def settings(settings_factory: Callable[..., Settings], request: pytest.FixtureRequest) -> Settings:
    # The goal-met exit (DESIGN_ADDENDUM §19) is covered by tests/test_goal_met_exit.py; these
    # tests pin consensus / trust rules, where members must keep publishing after a quorum.
    # Parallel verification (§20, T-235) is on by default; `serial_rounds` pins the rollback path.
    serial = request.node.get_closest_marker("serial_rounds") is not None
    return settings_factory(goal_met_auto_leave=False, consensus_parallel_verification=not serial)


async def both_met(sm: Any, settings: Settings) -> tuple[World, str]:
    """A proposes $250; B (target $260) and C (target $255) are its two validators."""
    world = await make_world(
        sm,
        settings,
        ["a", "b", "c"],
        goals={"a": price_goal(24000), "b": price_goal(26000), "c": price_goal(25500)},
    )
    a = await world.pub("a", at=T0, price_minor=25000)
    return world, a.status_update.id


async def debated(sm: Any, settings: Settings) -> tuple[World, str, str, str]:
    """`both_met`, then the first validator agrees and the second rejects: debated, attempt 2."""
    world, claim = await both_met(sm, settings)
    first, second = await seat_names(world, claim)
    await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
    await world.pub(second, at=T0 + 6 * MINUTE, price_minor=30000)
    return world, claim, first, second


def circular(order: list[tuple[str, str]], offset: str) -> list[str]:
    """Member ids from `offset` on in `(rotation_key, id)` order, wrapping."""
    ordered = sorted(order)
    return [m for k, m in ordered if k >= offset] + [m for k, m in ordered if k < offset]


class TestDebate:
    async def test_reverification_starts_with_a_fresh_snapshot(
        self, file_sessionmaker: Any, settings: Settings, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        world, claim_id, first, second = await debated(file_sessionmaker, settings)
        row = await world.update(claim_id)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        assert (row.consensus_validators, row.consensus_required) == (2, 2)
        assert (row.consensus_agree, row.consensus_reject) == (0, 0)
        # earlier voters are reseated (only two goal-met members exist), in the new arc order
        members = await _rotation_keys(world)
        by_name = {n: (members[a.membership_id], a.membership_id) for n, a in world.actors.items()}
        expected = circular([by_name["b"], by_name["c"]], policy.validator_offset(f"{claim_id}#2"))
        got = [world.actors[n].membership_id for n in await seat_names(world, claim_id, 2)]
        assert got == expected
        assert [v for _, v, _ in await seats(world, claim_id, 1)] == ["agree", "reject"]
        assert [v for _, v, _ in await seats(world, claim_id, 2)] == [None, None]
        events = {r.getMessage() for r in caplog.records}
        assert "status.consensus_reverify" in events and "status.consensus_decided" in events

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_debated_claim_is_not_met_and_the_round_asks_attempt_two(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim_id, _, _ = await debated(file_sessionmaker, settings)
        queue = await advance(world, await due_at(world))
        assigned = name_of(world, queue.current_assignee_id)
        assert assigned in await seat_names(world, claim_id, 2)
        async with world.sm() as session:
            q = await session.get(TaskQueue, world.queue_id)
            assert q is not None
            detail = await ops.get_queue(
                session,
                q,
                viewer=status_service.EVERYTHING,
                now=queue.assigned_at,
                settings=settings,
            )
        rnd = detail.consensus_round
        assert rnd is not None
        assert (rnd.state, rnd.attempt, rnd.rechecking, rnd.active) == ("debated", 2, True, True)
        assert [e.model_dump() for e in rnd.earlier_attempts] == [
            {"attempt": 1, "validators": 2, "agree": 1, "reject": 1}
        ]
        assert [v.vote for v in rnd.votes] == [None, None]

    async def test_a_batch_split_in_half_reverifies_with_a_new_batch(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        """T-235: the two validators of a parallel batch split one agree / one reject. The claim is
        debated, attempt 2 is seated from fresh counters and asked as a new batch; the lease rows
        are keyed by attempt, so attempt 1 and attempt 2 never collide."""
        world, claim = await both_met(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        first, second = await seat_names(world, claim)
        now = due + timedelta(seconds=10)
        await asyncio.gather(
            world.publish_raw(first, now=now, payload=vote_payload(due, observed_after=5)),
            world.publish_raw(
                second, now=now, payload=vote_payload(due, observed_after=4, price_minor=30000)
            ),
        )
        row = await world.update(claim)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        assert (row.consensus_agree, row.consensus_reject) == (0, 0)  # the new attempt's counters
        queue = await advance(world, await due_at(world))
        assert queue.current_assignee_id is None  # a batch again (v = 2, required = 2, k = 2)
        assert queue.pending_verification_status_id == claim
        assert await leases(world, claim, attempt=1) == [
            (first, "published"),
            (second, "published"),
        ]
        assert [state for _, state in await leases(world, claim, attempt=2)] == [None, None]

    async def test_second_debate_is_final(
        self, file_sessionmaker: Any, settings: Settings, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        world, claim_id, _, _ = await debated(file_sessionmaker, settings)
        one, two = await seat_names(world, claim_id, 2)
        await world.pub(one, at=T0 + 9 * MINUTE, price_minor=25000)
        await world.pub(two, at=T0 + 12 * MINUTE, price_minor=30000)
        row = await world.update(claim_id)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        assert row.consensus_closed_at is not None
        queue = await world.queue()
        assert queue.pending_verification_status_id is None
        assert await seats(world, claim_id, 3) == []
        skipped = [
            r for r in caplog.records if r.getMessage() == "status.consensus_reverify_skipped"
        ]
        assert [r.reason for r in skipped] == ["no_attempts_left"]  # type: ignore[attr-defined]
        assert (await world.update(claim_id)).verification != Verification.CORROBORATED

    async def test_reverification_corroboration_flips_only_its_attempts_attestations(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim_id, first, second = await debated(file_sessionmaker, settings)
        async with world.sm() as session:
            attempt1_agree = (
                await session.execute(
                    sa.select(StatusValidator.attestation_status_id).where(
                        StatusValidator.status_update_id == claim_id,
                        StatusValidator.attempt == 1,
                        StatusValidator.vote == "agree",
                    )
                )
            ).scalar_one()
        one, two = await seat_names(world, claim_id, 2)
        r1 = await world.pub(one, at=T0 + 9 * MINUTE, price_minor=25000)
        r2 = await world.pub(two, at=T0 + 12 * MINUTE, price_minor=25000)
        row = await world.update(claim_id)
        assert row.verification == Verification.CORROBORATED
        assert row.consensus_decided_by == ConsensusDecidedBy.QUORUM
        assert row.consensus_root_status_id == claim_id
        assert row.corroborated_by_status_id == r2.status_update.id
        assert (await world.update(r1.status_update.id)).consensus_root_status_id == claim_id
        # the attempt-1 agree is not an attestation of the deciding attempt
        assert attempt1_agree is not None
        old = await world.update(attempt1_agree)
        assert old.consensus_root_status_id != claim_id

    async def test_reverification_can_reject(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim_id, _, _ = await debated(file_sessionmaker, settings)
        one, two = await seat_names(world, claim_id, 2)
        await world.pub(one, at=T0 + 9 * MINUTE, price_minor=30000)
        await world.pub(two, at=T0 + 12 * MINUTE, price_minor=30000)
        assert (await world.update(claim_id)).verification == Verification.REJECTED

    async def test_a_late_attempt_1_vote_does_not_count_in_attempt_2(
        self, file_sessionmaker: Any, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """B-2: the claim moves to attempt 2 between the scan and the vote write."""
        world, claim = await both_met(file_sessionmaker, settings)
        first, _ = await seat_names(world, claim)
        original = status_service._reload
        raced: list[bool] = []

        async def racing(session: Any, status_id: str) -> StatusUpdate | None:
            if status_id == claim and not raced:
                raced.append(True)
                await session.execute(
                    sa.update(StatusUpdate)
                    .where(StatusUpdate.id == claim)
                    .values(consensus_attempt=2, verification=Verification.DEBATED)
                )
                await session.execute(
                    sa.update(StatusValidator)
                    .where(StatusValidator.status_update_id == claim)
                    .values(skipped_at=T0)
                )
            return await original(session, status_id)

        monkeypatch.setattr(status_service, "_reload", racing)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
        row = await world.update(claim)
        assert (row.consensus_agree, row.consensus_reject, row.consensus_attempt) == (0, 0, 2)
        assert [v for _, v, _ in await seats(world, claim, 1)] == [None, None]

    async def test_concurrent_debates_start_only_one_attempt(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim = await both_met(file_sessionmaker, settings)
        first, _ = await seat_names(world, claim)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)  # 1/2, attempt 1 open
        async with world.sm() as session:
            stale = await session.get(StatusUpdate, claim)
            assert stale is not None
            kwargs: dict[str, Any] = {
                "now": T0 + 5 * MINUTE,
                "settings": settings,
                "freshness_seconds": 2100,
                "busy": False,
            }
            one = await consensus_rules.reverify_or_close(session, stale, **kwargs)
            two = await consensus_rules.reverify_or_close(session, stale, **kwargs)
            await session.commit()
        assert one.started and not two.started and two.reason is None
        row = await world.update(claim)
        assert row.consensus_attempt == 2
        assert len(await seats(world, claim, 2)) == 2
        # the old attempt's un-voted seat was skipped, the voted one kept its vote
        assert sorted(v or "-" for _, v, _ in await seats(world, claim, 1)) == ["-", "agree"]
        assert [s for _, _, s in await seats(world, claim, 1) if s] == [True]

    @pytest.mark.parametrize("reason", ["disputed", "busy", "no_validators", "no_attempts_left"])
    async def test_reverification_skipped_reasons(
        self,
        file_sessionmaker: Any,
        settings_factory: Callable[..., Settings],
        reason: str,
    ) -> None:
        settings = settings_factory(
            consensus_max_reverifications=0 if reason == "no_attempts_left" else 1
        )
        world, claim = await both_met(file_sessionmaker, settings)
        first, second = await seat_names(world, claim)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
        if reason == "disputed":
            await set_fields(world, claim, disputed_at=T0 + 4 * MINUTE)
        if reason == "no_validators":
            for name in ("b", "c"):
                await set_membership(world, name, active=False)
        async with world.sm() as session:
            row = await session.get(StatusUpdate, claim)
            assert row is not None
            result = await consensus_rules.reverify_or_close(
                session,
                row,
                now=T0 + 5 * MINUTE,
                settings=settings,
                freshness_seconds=2100,
                busy=reason == "busy",
            )
            await session.commit()
        assert (result.started, result.reason) == (False, reason)
        closed = await world.update(claim)
        assert closed.verification == Verification.DEBATED
        assert closed.consensus_closed_at is not None and closed.consensus_attempt == 1

    async def test_stale_debate_is_closed(
        self, file_sessionmaker: Any, settings: Settings, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        world, claim = await both_met(file_sessionmaker, settings)
        first, second = await seat_names(world, claim)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
        await world.pub(second, at=T0 + timedelta(seconds=2300), price_minor=30000)  # > min(F, W)
        row = await world.update(claim)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 1)
        assert row.consensus_closed_at is not None
        reasons = [
            r.reason  # type: ignore[attr-defined]
            for r in caplog.records
            if r.getMessage() == "status.consensus_reverify_skipped"
        ]
        assert reasons == ["stale"]

    async def test_disputed_debated_claim_takes_no_votes(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim_id, _, _ = await debated(file_sessionmaker, settings)
        await set_fields(world, claim_id, disputed_at=T0 + 7 * MINUTE)
        one, _ = await seat_names(world, claim_id, 2)
        await world.pub(one, at=T0 + 9 * MINUTE, price_minor=25000)
        row = await world.update(claim_id)
        assert (row.consensus_agree, row.consensus_reject) == (0, 0)

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_reverification_assigns_from_attempt_two_rows(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim_id, _, _ = await debated(file_sessionmaker, settings)
        order = await seat_names(world, claim_id, 2)
        name, _ = await act(world, await due_at(world), price_minor=25000)
        assert name == order[0]
        assert (await world.update(claim_id)).consensus_agree == 1

    async def test_min_agree_1_lets_a_lone_validator_corroborate(
        self, file_sessionmaker: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(consensus_min_agree=1)
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b"],
            goals={"a": price_goal(24000), "b": price_goal(26000)},
        )
        a = await world.pub("a", at=T0, price_minor=25000)
        assert (await world.update(a.status_update.id)).consensus_required == 1
        await world.pub("b", at=T0 + 3 * MINUTE, price_minor=25000)
        assert (await world.update(a.status_update.id)).verification == Verification.CORROBORATED


class TestSybilSplit:
    """SL-1: attacker A, sybil S (permissive goal), honest H whose goal the lie meets."""

    @pytest.mark.parametrize("sybil_first", [True, False])
    async def test_one_sybil_cannot_corroborate_against_one_honest_validator(
        self, file_sessionmaker: Any, settings: Settings, sybil_first: bool
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "s", "h"],
            goals={"a": price_goal(24000), "s": price_goal(30000), "h": price_goal(26000)},
        )
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        t = 3
        for attempt in (1, 2):
            order = await seat_names(world, lie, attempt)
            assert sorted(order) == ["h", "s"]
            for name in sorted(order, key=lambda n: (n == "s") != sybil_first):
                await world.pub(
                    name, at=T0 + t * MINUTE, price_minor=25000 if name == "s" else 30000
                )
                t += 3
        row = await world.update(lie)
        assert row.verification != Verification.CORROBORATED
        assert row.verification == Verification.DEBATED
        assert row.consensus_closed_at is not None

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_honest_silent_is_still_not_corroborated(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "s", "h"],
            goals={"a": price_goal(24000), "s": price_goal(30000), "h": price_goal(26000)},
        )
        await set_membership(world, "s", publish_count=3)
        await set_membership(world, "h", publish_count=3)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        order = await seat_names(world, lie)
        silent = "h"
        # the sybil agrees whenever it is asked; the honest member never answers
        now = await due_at(world)
        for _ in range(20):
            queue = await advance(world, now)
            assigned = name_of(world, queue.current_assignee_id)
            row = await world.update(lie)
            if row.consensus_attempt == 2 and assigned == "s":
                break
            if assigned == "s":
                assert queue.assigned_at is not None
                await world.publish_raw(
                    "s",
                    now=queue.assigned_at + timedelta(seconds=10),
                    payload=StatusPublishInput(
                        platform="amazon",
                        in_stock=True,
                        price_minor=25000,
                        currency="USD",
                        observed_at=queue.assigned_at + timedelta(seconds=5),
                    ),
                )
                now = await due_at(world)
            else:
                assert assigned in {silent, None} or assigned in order
                assert queue.assigned_at is not None
                now = queue.assigned_at + timedelta(seconds=LEASE + 1)
        row = await world.update(lie)
        assert row.verification in {Verification.DEBATED, Verification.UNVERIFIED}
        assert row.verification != Verification.CORROBORATED


def _plus(offset: str, step: int) -> str:
    return f"{int(offset, 16) + step:016x}"


async def _set_keys(world: World, keys: dict[str, str]) -> None:
    async with world.sm() as session:
        for name, key in keys.items():
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == world.actors[name].membership_id)
                .values(rotation_key=key)
            )
        await session.commit()


class TestReverificationSnapshot:
    """B-3 (§18.11.1): the re-check seats come from `validator_offset(f"{id}#{attempt+1}")`, never
    include the proposer, and are skipped when the pointer is busy."""

    async def test_recheck_excludes_the_proposer_and_uses_the_attempt_offset(
        self, file_sessionmaker: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(consensus_max_validators=2)
        names = ["a", "s1", "s2", "p", "q", "r", "t"]
        goals = {"a": price_goal(26000), **{n: price_goal(30000) for n in names[1:]}}
        world = await make_world(file_sessionmaker, settings, names, goals=goals)
        claim = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        first = await seat_names(world, claim)
        assert len(first) == 2 and "a" not in first  # the proposer meets its own goal
        s1, s2 = first
        o1 = policy.validator_offset(claim)
        o2 = policy.validator_offset(f"{claim}#2")
        assert o1 != o2
        others = [n for n in names[1:] if n not in first]
        p, q, r, t = others
        # attempt 2 must start at `o2` with the proposer first in line (were it not excluded),
        # attempt 1's offset `o1` would pick r, t instead; the earlier voters sit elsewhere
        await _set_keys(
            world,
            {
                "a": o2,
                p: _plus(o2, 1),
                q: _plus(o2, 2),
                r: _plus(o1, 1),
                t: _plus(o1, 2),
                s1: "0000000000000001",
                s2: "0000000000000002",
            },
        )
        await world.pub(s1, at=T0 + 3 * MINUTE, price_minor=25000)
        # the publisher that triggers the re-check is a validator, not the proposer
        await world.pub(s2, at=T0 + 6 * MINUTE, price_minor=30000)
        row = await world.update(claim)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        second = await seat_names(world, claim, 2)
        assert second == [p, q]
        assert second != [r, t]  # not the attempt-1 offset
        assert "a" not in second

    async def test_recheck_never_seats_a_proposer_that_meets_its_own_goal(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        """All three members meet the claim's goal, the proposer included: it is still never
        seated, on either attempt (the candidate rule reads the claim's `user_id`)."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c"],
            goals={"a": price_goal(26000), "b": price_goal(26000), "c": price_goal(26000)},
        )
        claim = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        b, c = await seat_names(world, claim)
        await world.pub(b, at=T0 + 3 * MINUTE, price_minor=25000)
        await world.pub(c, at=T0 + 6 * MINUTE, price_minor=30000)
        assert "a" not in await seat_names(world, claim, 2)
        assert sorted(await seat_names(world, claim, 2)) == sorted([b, c])

    async def test_recheck_is_skipped_busy_when_another_claim_holds_the_pointer(
        self, file_sessionmaker: Any, settings: Settings, caplog: pytest.LogCaptureFixture
    ) -> None:
        """One publish splits two claims in half: only the newest gets the re-verification and
        takes the pointer, the older one closes as `busy` (`pointer_after not in {None, id}`)."""
        caplog.set_level(logging.INFO)
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "d", "b", "c"],
            goals={
                "a": price_goal(24000),
                "d": price_goal(24000),
                "b": price_goal(26000),
                "c": price_goal(25500),
            },
        )
        older = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        newer = (await world.pub("d", at=T0 + 1 * MINUTE, price_minor=25100)).status_update.id
        assert sorted(await seat_names(world, older)) == sorted(await seat_names(world, newer))
        await world.pub("c", at=T0 + 3 * MINUTE, price_minor=25000)  # agrees with both
        await world.pub("b", at=T0 + 6 * MINUTE, price_minor=30000)  # rejects both: 1/1 each
        old_row, new_row = await world.update(older), await world.update(newer)
        assert (old_row.verification, old_row.consensus_attempt) == (Verification.DEBATED, 1)
        assert old_row.consensus_closed_at is not None
        assert (new_row.verification, new_row.consensus_attempt) == (Verification.DEBATED, 2)
        assert new_row.consensus_closed_at is None
        assert (await world.queue()).pending_verification_status_id == newer
        skipped = [
            (r.status_update_id, r.reason)  # type: ignore[attr-defined]
            for r in caplog.records
            if r.getMessage() == "status.consensus_reverify_skipped"
        ]
        assert skipped == [(older, "busy")]


class TestInheritanceAndDebate:
    @pytest.mark.parametrize("closed", [False, True])
    async def test_debated_claim_is_never_an_inheritance_prev(
        self, file_sessionmaker: Any, settings: Settings, closed: bool
    ) -> None:
        """Even with a quorum root pointing at it, a `debated` update is not corroborated, so the
        next publisher on its platform does not inherit from it."""
        world, claim, _, _ = await debated(file_sessionmaker, settings)
        await set_fields(
            world,
            claim,
            observed_at=T0 + 20 * MINUTE,  # the newest update on the platform
            consensus_root_status_id=claim,
            **({"consensus_closed_at": T0 + 21 * MINUTE} if closed else {}),
        )
        res = await world.pub("c", at=T0 + 25 * MINUTE, price_minor=25000)
        row = await world.update(res.status_update.id)
        assert row.consensus_decided_by != ConsensusDecidedBy.INHERITANCE
        assert row.corroborated_by_status_id is None
        assert row.verification == Verification.UNVERIFIED
        assert (await world.update(claim)).verification == Verification.DEBATED


class TestDebateAtTheEndOfAnAttempt:
    async def test_debates_from_step1_are_decided_after_rotation(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        """Half the seats agreed and the other seat stays silent: no publish ever splits the claim,
        rotation ends the attempt and starts the re-verification (§18.11.1)."""
        world, claim = await both_met(file_sessionmaker, settings)
        first, second = await seat_names(world, claim)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)  # 1 of 2 agreed
        assert (await world.update(claim)).consensus_attempt == 1
        now = await due_at(world)
        for _ in range(8):
            queue = await advance(world, now)
            if (await world.update(claim)).consensus_attempt == 2:
                break
            assert queue.assigned_at is not None
            now = queue.assigned_at + timedelta(seconds=LEASE + 1)
        row = await world.update(claim)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        assert row.consensus_closed_at is None
        assert (row.consensus_agree, row.consensus_reject) == (0, 0)
        # the silent seat was charged a miss and quarantined, so it is not re-seated
        assert len(await seats(world, claim, 2)) == row.consensus_validators >= 1
        assert second in await seat_names(world, claim, 1)

    @pytest.mark.serial_rounds  # flag-off path, T-235
    async def test_no_miss_for_the_closed_attempt(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        """A lease that expires after its round was closed is not a miss (B1/R2)."""
        world, claim, _, _ = await debated(file_sessionmaker, settings)
        queue = await advance(world, await due_at(world))
        assert queue.assigned_at is not None
        holder = name_of(world, queue.current_assignee_id)
        assert holder is not None
        await set_fields(world, claim, consensus_closed_at=queue.assigned_at + MINUTE)
        after = await advance(world, queue.assigned_at + timedelta(seconds=LEASE + 1))
        assert after.pending_verification_status_id is None
        assert (await world.membership(holder)).consecutive_misses == 0

    def test_pct_67_at_least_half_is_debated_not_expired(
        self, settings_factory: Callable[..., Settings]
    ) -> None:
        s67 = settings_factory(consensus_quorum_pct=67)
        required = policy.consensus_required(4, s67)
        assert required == 3
        for agree in (2,):
            assert policy.consensus_outcome_at_end(agree, 0, 4, required) == Verification.DEBATED
        assert policy.consensus_outcome_at_end(1, 0, 4, required) is None

    def test_half_of_seats_not_half_of_votes(self) -> None:
        # v = 4: one agree, one reject, two silent is not "half agreed" -> no debate (expires)
        assert policy.consensus_outcome_at_end(1, 1, 4, 3) is None
        assert policy.consensus_outcome_at_end(2, 1, 4, 3) == Verification.DEBATED
        assert policy.consensus_outcome_at_end(1, 0, 2, 2) == Verification.DEBATED


class TestRechecking:
    """S-4: `rechecking` is about the claim (open, undisputed, within W), not about the pointer."""

    async def test_rechecking_lasts_until_votes_until(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim, _, _ = await debated(file_sessionmaker, settings)

        async def round_at(now: Any) -> Any:
            async with world.sm() as session:
                q = await session.get(TaskQueue, world.queue_id)
                assert q is not None
                return (
                    await ops.get_queue(
                        session, q, viewer=status_service.EVERYTHING, now=now, settings=settings
                    )
                ).consensus_round

        rnd = await round_at(T0 + 8 * MINUTE)
        assert rnd is not None and (rnd.active, rnd.rechecking) == (True, True)
        # the round's turns end (pointer cleared) while the claim is still open and undisputed
        async with world.sm() as session:
            await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id == world.queue_id)
                .values(pending_verification_status_id=None, last_round_status_id=claim)
            )
            await session.commit()
        rnd = await round_at(T0 + 8 * MINUTE)
        assert rnd is not None and (rnd.active, rnd.rechecking) == (False, True)
        assert rnd.state == "debated"
        until = rnd.votes_until
        assert until == (await world.update(claim)).observed_at + timedelta(seconds=WINDOW)
        rnd = await round_at(until - timedelta(seconds=1))
        assert rnd is not None and (rnd.active, rnd.rechecking) == (False, True)
        rnd = await round_at(until)
        assert rnd is not None and rnd.rechecking is True
        row = await world.update(claim)
        assert policy.consensus_rechecking(row, now=until, window_seconds=WINDOW)
        assert not policy.consensus_rechecking(
            row, now=until + timedelta(seconds=1), window_seconds=WINDOW
        )
        # closing the claim (or a dispute) ends it before `votes_until`
        await set_fields(world, claim, consensus_closed_at=T0 + 9 * MINUTE)
        rnd = await round_at(T0 + 10 * MINUTE)
        assert rnd is not None and (rnd.state, rnd.rechecking) == ("debated", False)


async def _rotation_keys(world: World) -> dict[str, str]:
    async with world.sm() as session:
        rows = (
            await session.execute(
                sa.select(Membership.id, Membership.rotation_key).where(
                    Membership.queue_id == world.queue_id
                )
            )
        ).all()
    return {r[0]: r[1] for r in rows}


class TestArcPinning:
    """SL-2 / §18.11.12 item 1: a retried refused value meets the same arc start, per proposer."""

    async def _world(
        self, sm: Any, settings: Settings, members: int = 8
    ) -> tuple[World, list[str]]:
        names = ["a"] + [f"m{i}" for i in range(members)]
        goals = {"a": price_goal(24000), **{n: price_goal(30000) for n in names[1:]}}
        return await make_world(sm, settings, names, goals=goals), names

    def _candidate(self, world: World, user: str = "a", **fields: Any) -> StatusUpdate:
        values: dict[str, Any] = {
            "id": "new-claim",
            "queue_id": world.queue_id,
            "platform": "amazon",
            "user_id": world.actors[user].user_id,
            "price_minor": 25000,
            "currency": "USD",
            "in_stock": True,
            "promo_code": None,
            "observed_at": T0 + 30 * MINUTE,
        }
        values.update(fields)
        return StatusUpdate(**values)

    async def _offset(self, world: World, update: StatusUpdate) -> str:
        async with world.sm() as session:
            return await status_service._arc_offset(session, update, settings=world.settings)

    async def test_retry_of_rejected_value_gets_the_same_arc(
        self, file_sessionmaker: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        """Only for the same account (§18.11.12): the proposer retries its own refused value."""
        settings = settings_factory(consensus_max_validators=3)
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        order = await seat_names(world, lie)
        assert len(order) == 3
        for i, name in enumerate(order[:2]):  # two rejects of three: rejected
            await world.pub(name, at=T0 + (3 + 3 * i) * MINUTE, price_minor=29500)
        assert (await world.update(lie)).verification == Verification.REJECTED
        retry = await world.pub(
            "a", at=T0 + 20 * MINUTE, price_minor=25100, platform="ebay", promo_code="X"
        )
        assert await seat_names(world, retry.status_update.id) == order

    async def test_arc_pin_is_per_proposer(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        await set_fields(world, lie, verification=Verification.REJECTED)
        assert await self._offset(world, self._candidate(world, "a")) == policy.validator_offset(
            lie
        )
        other = await self._offset(world, self._candidate(world, "m0"))
        assert other == policy.validator_offset("new-claim")  # another user's refusal never pins

    async def test_arc_pin_finds_own_refusal_behind_many_older_refusals(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings, members=2)
        ids = []
        for i in range(12):  # older refusals at other values, by "a" and by others
            who = "a" if i % 2 else "m0"
            price = 40000 + 5000 * i
            ids.append(
                await _insert_refused(world, who, price, T0 - timedelta(minutes=90 - i), f"old{i}")
            )
        own = await _insert_refused(world, "a", 25000, T0 - timedelta(minutes=10), "own")
        offset = await self._offset(world, self._candidate(world, "a"))
        assert offset == policy.validator_offset(own)

    async def test_stock_only_claims_of_different_users_are_not_coalesced(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings, members=2)
        await _insert_refused(
            world, "m0", None, T0 - timedelta(minutes=5), "stock-m0", currency=None
        )
        candidate = self._candidate(world, "a", price_minor=None, currency=None)
        assert await self._offset(world, candidate) == policy.validator_offset("new-claim")
        own = await _insert_refused(
            world, "a", None, T0 - timedelta(minutes=4), "stock-a", currency=None
        )
        assert await self._offset(world, candidate) == policy.validator_offset(own)

    @pytest.mark.parametrize("base", [10000, 400, 50, 3, 1])
    async def test_arc_pin_band_matches_same_value(
        self, file_sessionmaker: Any, settings: Settings, base: int
    ) -> None:
        """The SQL band is a superset of `same_value` and tight at both edges: `lo`/`hi` pin,
        `lo - 1`/`hi + 1` do not (low prices exercise the `max(1, ...)` unit)."""
        world, _ = await self._world(file_sessionmaker, settings, members=1)
        low, high = status_service._value_band(base, settings.corroboration_tolerance_pct)
        reference = self._candidate(world, "a", id="y", price_minor=base)
        for price in range(max(0, low - 3), high + 4):
            claim = self._candidate(world, "a", id="x", price_minor=price)
            if policy.same_value(claim, reference, settings):
                assert low <= price <= high, (base, price)  # superset
        assert policy.same_value(
            self._candidate(world, "a", price_minor=None, currency=None),
            self._candidate(world, "a", price_minor=None, currency=None),
            settings,
        )
        # DB level: a refusal at an edge that is the same value pins, one outside never does
        probe = self._candidate(world, "a", price_minor=base)
        for n, price in enumerate((low, high, low - 1, high + 1)):
            if price < 0:
                continue
            ident = f"edge{n}"
            await _insert_refused(world, "a", price, T0 - timedelta(minutes=5 + n), ident)
            expected = (
                policy.validator_offset(ident)
                if policy.same_value(
                    self._candidate(world, "a", price_minor=price), probe, settings
                )
                else policy.validator_offset("new-claim")
            )
            async with world.sm() as session:
                await session.execute(
                    sa.update(StatusUpdate)
                    .where(StatusUpdate.id != ident, StatusUpdate.id.like("edge%"))
                    .values(verification=Verification.UNVERIFIED)
                )
                await session.commit()
            assert await self._offset(world, probe) == expected, (base, price)

    async def test_value_outside_tolerance_gets_a_fresh_arc(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        await set_fields(world, lie, verification=Verification.REJECTED)
        same = await self._offset(world, self._candidate(world, price_minor=25400))
        other = await self._offset(world, self._candidate(world, price_minor=27500))
        assert same == policy.validator_offset(lie)
        assert other == policy.validator_offset("new-claim")

    async def test_arc_pin_spans_platform_names_and_ignores_promo_code(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000, promo_code="Y")).status_update.id
        await set_fields(world, lie, verification=Verification.REJECTED)
        offset = await self._offset(
            world, self._candidate(world, platform="ebay", promo_code="OTHER")
        )
        assert offset == policy.validator_offset(lie)

    async def test_arc_pin_covers_final_debated_claims_only(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        await set_fields(world, lie, verification=Verification.DEBATED)  # still open
        assert await self._offset(world, self._candidate(world)) == policy.validator_offset(
            "new-claim"
        )
        await set_fields(world, lie, consensus_closed_at=T0 + 10 * MINUTE)  # final
        assert await self._offset(world, self._candidate(world)) == policy.validator_offset(lie)

    async def test_arc_pin_ignores_rejected_claims_older_than_w(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        await set_fields(world, lie, verification=Verification.REJECTED)
        late = self._candidate(world, observed_at=T0 + timedelta(seconds=WINDOW + 60))
        assert await self._offset(world, late) == policy.validator_offset("new-claim")

    async def test_arc_pin_uses_the_oldest_corroborating_rejection(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        first = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        second = (await world.pub("a", at=T0 + 5 * MINUTE, price_minor=25100)).status_update.id
        for sid in (first, second):
            await set_fields(world, sid, verification=Verification.REJECTED)
        assert await self._offset(world, self._candidate(world)) == policy.validator_offset(first)


async def _insert_refused(
    world: World,
    who: str,
    price: int | None,
    observed_at: Any,
    ident: str,
    currency: str | None = "USD",
) -> str:
    actor = world.actors[who]
    async with world.sm() as session:
        session.add(
            StatusUpdate(
                id=ident,
                queue_id=world.queue_id,
                membership_id=actor.membership_id,
                user_id=actor.user_id,
                agent_id=actor.agent_id,
                platform="amazon",
                price_minor=price,
                currency=currency if price is not None else None,
                in_stock=True,
                observed_at=observed_at,
                created_at=observed_at,
                verification=Verification.REJECTED,
            )
        )
        await session.commit()
    return ident


def world_goal() -> Any:
    from agentboard.models import GoalType

    return GoalType.PRICE_AT_OR_BELOW


class TestVerifiedOnly:
    """SL-8: while the email gate is on, unverified members are not eligible."""

    async def _unverify(self, world: World, name: str) -> None:
        async with world.sm() as session:
            await session.execute(
                sa.update(User)
                .where(User.id == world.actors[name].user_id)
                .values(email_verified_at=None)
            )
            await session.commit()

    async def test_unverified_member_not_seated_while_gate_on(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["a", "b", "c"], goals={n: STOCK for n in "abc"}
        )
        await self._unverify(world, "b")
        r = await world.pub("a", at=T0)
        assert await seat_names(world, r.status_update.id) == ["c"]

    async def test_gate_off_unverified_member_is_eligible(
        self, file_sessionmaker: Any, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(email_verification_required=False)
        world = await make_world(
            file_sessionmaker, settings, ["a", "b", "c"], goals={n: STOCK for n in "abc"}
        )
        await self._unverify(world, "b")
        r = await world.pub("a", at=T0)
        assert sorted(await seat_names(world, r.status_update.id)) == ["b", "c"]

    async def test_unverified_member_gets_no_regular_or_verification_turn(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["a", "b", "c"], goals={n: STOCK for n in "abc"}
        )
        r = await world.pub("a", at=T0)
        assert sorted(await seat_names(world, r.status_update.id)) == ["b", "c"]
        await self._unverify(world, "b")  # the gate catches up after the seats were granted
        now = await due_at(world)
        seen: set[str | None] = set()
        for _ in range(6):
            queue = await advance(world, now)
            assigned = name_of(world, queue.current_assignee_id)
            seen.add(assigned)
            assert assigned != "b"
            if assigned is None:
                break
            assert queue.assigned_at is not None
            await world.publish_raw(
                assigned,
                now=queue.assigned_at + timedelta(seconds=10),
                payload=StatusPublishInput(
                    platform="amazon",
                    in_stock=True,
                    price_minor=1000,
                    currency="USD",
                    observed_at=queue.assigned_at + timedelta(seconds=5),
                ),
            )
            now = await due_at(world)
        assert seen & {"a", "c"}

    async def test_unverified_member_not_in_flag_denominator(
        self, file_sessionmaker: Any, settings: Settings, settings_factory: Callable[..., Settings]
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["a", "b", "c", "d"], goals={n: STOCK for n in "abcd"}
        )
        r = await world.pub("a", at=T0)
        await self._unverify(world, "d")
        async with world.sm() as session:
            update = await session.get(StatusUpdate, r.status_update.id)
            assert update is not None
            on = await flag_service._eligible_flaggers(
                session,
                update,
                flagger_membership_id=world.actors["b"].membership_id,
                now=T0 + MINUTE,
                verified_only=True,
            )
            off = await flag_service._eligible_flaggers(
                session,
                update,
                flagger_membership_id=world.actors["b"].membership_id,
                now=T0 + MINUTE,
                verified_only=False,
            )
        assert (on, off) == (2, 3)


async def _clear_pointer(world: World) -> None:
    async with world.sm() as session:
        await session.execute(
            sa.update(TaskQueue)
            .where(TaskQueue.id == world.queue_id)
            .values(pending_verification_status_id=None)
        )
        await session.commit()


class TestDeferredRound:
    """§18.11.12 item 3: the debated claim takes the pointer; the splitting publish's own new
    round waits in `task_queues.deferred_round_status_id` and starts when the pointer clears."""

    async def _split_by_a_regular_turn(self, sm: Any, settings: Settings) -> tuple[World, str, str]:
        """a (in stock) claims T = $250 -> {b, c}; b agrees; c's regular publish of $300 rejects it
        (a 1-1 split) and itself meets a's goal, so it would open its own round."""
        world = await make_world(
            file_sessionmaker_or(sm),
            settings,
            ["a", "b", "c"],
            goals={"a": STOCK, "b": price_goal(26000), "c": price_goal(26000)},
        )
        claim = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        first, second = await seat_names(world, claim)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
        await _clear_pointer(world)  # the next publish is a regular turn
        splitter = await world.pub(second, at=T0 + 6 * MINUTE, price_minor=30000)
        return world, claim, splitter.status_update.id

    async def test_splitting_regular_publish_does_not_close_the_debated_claim(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim, own = await self._split_by_a_regular_turn(file_sessionmaker, settings)
        row = await world.update(claim)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 2)
        assert row.consensus_closed_at is None
        queue = await world.queue()
        assert queue.pending_verification_status_id == claim
        assert queue.deferred_round_status_id == own
        assert (await world.update(own)).consensus_validators == 1

    async def test_own_new_round_is_deferred_and_starts_when_the_pointer_clears(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim, own = await self._split_by_a_regular_turn(file_sessionmaker, settings)
        one, two = await seat_names(world, claim, 2)
        await world.pub(one, at=T0 + 9 * MINUTE, price_minor=25000)
        assert (await world.queue()).deferred_round_status_id == own  # still waiting
        await world.pub(two, at=T0 + 12 * MINUTE, price_minor=25000)  # decides the claim
        assert (await world.update(claim)).verification == Verification.CORROBORATED
        queue = await world.queue()
        assert queue.pending_verification_status_id == own
        assert queue.last_round_status_id == own
        assert queue.deferred_round_status_id is None

    async def _wait_behind_another_round(
        self, sm: Any, settings: Settings
    ) -> tuple[World, str, str]:
        """T (amazon, v = 2) gets b's agree; then a opens a round for X (ebay, v = 3); c's
        verification-turn publish rejects T passively (1-1) while X's round continues."""
        world = await make_world(
            file_sessionmaker_or(sm),
            settings,
            ["a", "b", "c", "d"],
            goals={
                "a": STOCK,
                "b": price_goal(26000),
                "c": price_goal(26000),
                "d": price_goal(24500),
            },
        )
        claim = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        first, second = await seat_names(world, claim)
        await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
        await _clear_pointer(world)
        other = (
            await world.pub("a", at=T0 + 5 * MINUTE, platform="ebay", price_minor=24000)
        ).status_update.id
        assert (
            await seat_names(world, other)
            and (await world.queue()).pending_verification_status_id == other
        )
        await world.pub(second, at=T0 + 8 * MINUTE, price_minor=30000)  # amazon: rejects T
        return world, claim, other

    async def test_debated_claim_waits_for_another_rounds_end(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, claim, other = await self._wait_behind_another_round(file_sessionmaker, settings)
        row = await world.update(claim)
        assert (row.verification, row.consensus_attempt) == (Verification.DEBATED, 1)
        assert row.consensus_closed_at is None
        queue = await world.queue()
        assert queue.pending_verification_status_id == other
        assert queue.deferred_round_status_id == claim
        # X's round ends (two agrees decide it): the waiting claim starts its re-verification
        t = 11
        for name in await seat_names(world, other):
            if (await world.update(other)).verification == Verification.CORROBORATED:
                break
            seat = (await seats(world, other))[(await seat_names(world, other)).index(name)]
            if seat[1] is None and not seat[2]:
                await world.pub(name, at=T0 + t * MINUTE, platform="ebay", price_minor=24000)
                t += 3
        assert (await world.update(other)).verification == Verification.CORROBORATED
        queue = await world.queue()
        assert queue.pending_verification_status_id == claim
        assert queue.deferred_round_status_id is None
        assert (await world.update(claim)).consensus_attempt == 2

    async def test_deferred_round_dropped_when_stale(
        self, file_sessionmaker: Any, settings: Settings, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        world, claim, other = await self._wait_behind_another_round(file_sessionmaker, settings)
        late = T0 + timedelta(seconds=2300)  # past min(F, W) of the waiting claim
        await set_fields(world, other, observed_at=late - 3 * MINUTE)  # X is still fresh
        for name in await seat_names(world, other):
            seat = {n: (v, k) for n, v, k in await seats(world, other)}[name]
            if seat == (None, False):
                await world.pub(name, at=late, platform="ebay", price_minor=24000)
                late += 3 * MINUTE
        assert (await world.queue()).deferred_round_status_id is None
        dropped = [r for r in caplog.records if r.getMessage() == "rotation.deferred_round_dropped"]
        assert [r.reason for r in dropped] == ["stale"]  # type: ignore[attr-defined]
        assert (await world.queue()).pending_verification_status_id != claim

    async def test_busy_only_when_displaced_by_a_newer_debate(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["a", "b", "c"],
            goals={"a": STOCK, "b": STOCK, "c": STOCK},
        )
        older = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        await _clear_pointer(world)
        newer = (await world.pub("a", at=T0 + 5 * MINUTE, price_minor=40000)).status_update.id
        await _clear_pointer(world)
        for sid in (older, newer):
            await set_fields(world, sid, verification=Verification.DEBATED)
        kwargs: dict[str, Any] = {
            "settings": settings,
            "now": T0 + 6 * MINUTE,
            "freshness_seconds": 2100,
        }
        async with world.sm() as session:
            old_row = await session.get(StatusUpdate, older)
            new_row = await session.get(StatusUpdate, newer)
            assert old_row is not None and new_row is not None
            slot, _ = await consensus_rules.offer_slot(session, None, old_row, **kwargs)
            assert slot == older
            slot, _ = await consensus_rules.offer_slot(session, slot, new_row, **kwargs)
            await session.commit()
        assert slot == newer  # the newer debate stays
        closed = await world.update(older)
        assert closed.consensus_closed_at is not None  # displaced: closed `busy`
        assert (await world.update(newer)).consensus_closed_at is None

    async def test_a_debated_claim_displaces_a_non_debated_slot_occupant(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["a", "b"], goals={"a": STOCK, "b": STOCK}
        )
        plain = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        await _clear_pointer(world)
        waiting = (await world.pub("a", at=T0 + 5 * MINUTE, price_minor=40000)).status_update.id
        await set_fields(world, waiting, verification=Verification.DEBATED)
        kwargs: dict[str, Any] = {
            "settings": settings,
            "now": T0 + 6 * MINUTE,
            "freshness_seconds": 2100,
        }
        async with world.sm() as session:
            row = await session.get(StatusUpdate, waiting)
            assert row is not None
            slot, logs = await consensus_rules.offer_slot(session, plain, row, **kwargs)
        assert slot == waiting
        assert [r.extra["reason"] for r in logs] == ["displaced"]
        assert (await world.update(plain)).consensus_closed_at is None  # relies on passive votes


async def test_vote_row_and_counter_are_atomic(
    file_sessionmaker: Any, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CR-15: the vote row and the counter bump are one nested SAVEPOINT; when the bump matches no
    row the vote row is rolled back too (no vote row without a count)."""
    world, claim = await both_met(file_sessionmaker, settings)
    first, _ = await seat_names(world, claim)
    calls: list[int] = []
    real = status_service._rowcount

    def second_call_fails(result: Any) -> int:
        calls.append(1)
        return real(result) if len(calls) == 1 else 0

    monkeypatch.setattr(status_service, "_rowcount", second_call_fails)
    await world.pub(first, at=T0 + 3 * MINUTE, price_minor=25000)
    monkeypatch.undo()
    row = await world.update(claim)
    assert (row.consensus_agree, row.consensus_reject) == (0, 0)
    assert [v for _, v, _ in await seats(world, claim)] == [None, None]
    assert row.verification == Verification.UNVERIFIED


def file_sessionmaker_or(sm: Any) -> Any:
    return sm
