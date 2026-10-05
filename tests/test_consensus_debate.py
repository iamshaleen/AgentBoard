# ruff: noqa: PLR2004  # literal prices and counts, as in the §18.3.3 worked examples
"""Strict majority, `debated`, one re-verification, arc pinning and the verified-only gate
(DESIGN_ADDENDUM §18.11.1 - §18.11.4; T-186). Real services, an injected clock, a file-backed
engine, like `tests/test_consensus.py`, whose helpers are reused."""

from __future__ import annotations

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
    name_of,
    price_goal,
    seat_names,
    seats,
    set_fields,
    set_membership,
)
from tests.test_status_service import LEASE, T0, World, make_world


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory()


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
            detail = await ops.get_queue(session, q, now=queue.assigned_at, settings=settings)
        rnd = detail.consensus_round
        assert rnd is not None
        assert (rnd.state, rnd.attempt, rnd.rechecking, rnd.active) == ("debated", 2, True, True)
        assert [e.model_dump() for e in rnd.earlier_attempts] == [
            {"attempt": 1, "validators": 2, "agree": 1, "reject": 1}
        ]
        assert [v.vote for v in rnd.votes] == [None, None]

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
        assert row.verification == Verification.DEBATED
        assert row.consensus_closed_at is not None
        assert row.verification != Verification.CORROBORATED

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
                now = queue.assigned_at + timedelta(seconds=LEASE + 1)
        row = await world.update(lie)
        assert row.verification in {Verification.DEBATED, Verification.UNVERIFIED}
        assert row.verification != Verification.CORROBORATED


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
    """SL-2 / B-1: a retried refused value meets the same arc start."""

    async def _world(
        self, sm: Any, settings: Settings, members: int = 8
    ) -> tuple[World, list[str]]:
        names = ["a"] + [f"m{i}" for i in range(members)]
        goals = {"a": price_goal(24000), **{n: price_goal(30000) for n in names[1:]}}
        return await make_world(sm, settings, names, goals=goals), names

    def _candidate(self, world: World, **fields: Any) -> StatusUpdate:
        values: dict[str, Any] = {
            "id": "new-claim",
            "queue_id": world.queue_id,
            "platform": "amazon",
            "user_id": "u",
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
        settings = settings_factory(consensus_max_validators=3)
        world, names = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000)).status_update.id
        order = await seat_names(world, lie)
        assert len(order) == 3
        for i, name in enumerate(order[:2]):  # two rejects of three: rejected
            await world.pub(name, at=T0 + (3 + 3 * i) * MINUTE, price_minor=29500)
        assert (await world.update(lie)).verification == Verification.REJECTED
        # an account that held no seat retries the same value (any platform, another promo)
        outsider = next(n for n in names[1:] if n not in order)
        await set_membership(world, outsider, goal_type=world_goal(), target_price_minor=30000)
        retry = await world.pub(
            outsider, at=T0 + 20 * MINUTE, price_minor=25100, platform="ebay", promo_code="X"
        )
        assert await seat_names(world, retry.status_update.id) == order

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

    async def test_pin_ignores_promo_code_and_spans_platforms(
        self, file_sessionmaker: Any, settings: Settings
    ) -> None:
        world, _ = await self._world(file_sessionmaker, settings)
        lie = (await world.pub("a", at=T0, price_minor=25000, promo_code="Y")).status_update.id
        await set_fields(world, lie, verification=Verification.REJECTED)
        offset = await self._offset(
            world, self._candidate(world, platform="ebay", promo_code="OTHER")
        )
        assert offset == policy.validator_offset(lie)

    async def test_pin_covers_final_debated_claims_only(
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
