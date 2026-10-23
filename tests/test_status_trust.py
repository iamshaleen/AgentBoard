"""The status trust model end to end at the service layer (DESIGN_ADDENDUM §3.3, §3.4,
§3.6): corroboration, the verification recheck, and per-reader `goal_reached` /
`goal_status`. Each test replays an attack from the logic reviewer's reproductions
(`live_status.py`: false price 0/1, out-of-stock "true", stale "true", single-row view;
flags not affecting `goal_reached`) against the fixed services.

File-backed engine, one session per operation, fresh-session re-reads (CR-11).
"""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.errors import StaleObservation
from agentboard.models import (
    Agent,
    FlagReason,
    GoalStatus,
    GoalType,
    Membership,
    StatusUpdate,
    TaskQueue,
    Verification,
    WorkerState,
)
from agentboard.rotation import state_machine
from agentboard.services import flag_service, status_service
from tests.factories import make_status_update
from tests.test_consensus import (
    advance,
    batch_world,
    due_at,
    name_of,
    price_goal,
    seat_names,
    set_membership,
    vote_payload,
)
from tests.test_status_service import (
    INTERVAL,
    LEASE,
    PRICE_GOAL,
    T0,
    World,
    make_world,
)

#: A member that every in-stock claim meets, i.e. one that is seated as a validator (§18.3.2).
STOCK_GOAL: dict[str, Any] = {"goal_type": GoalType.IN_STOCK}
STEP = timedelta(seconds=INTERVAL)
FRESHNESS = 2 * INTERVAL + LEASE


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    # The goal-met exit (DESIGN_ADDENDUM §19) is covered by tests/test_goal_met_exit.py; these
    # tests pin consensus / trust rules, where members must keep publishing after a quorum.
    return settings_factory(goal_met_auto_leave=False)


async def _flag(world: World, flagger: str, update_id: str, *, now: Any) -> flag_service.FlagResult:
    async with world.sm() as session:
        membership = await session.get(Membership, world.actors[flagger].membership_id)
        assert membership is not None
        return await flag_service.flag(
            session,
            status_update_id=update_id,
            membership=membership,
            reason=FlagReason.WRONG_PRICE,
            settings=world.settings,
            now=now,
        )


# --- §3.3 corroboration ------------------------------------------------------------------


class TestCorroboration:
    @pytest.mark.parametrize("liar_price", [0, 1])
    async def test_single_publisher_claim_unverified_goal_null(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        liar_price: int,
    ) -> None:
        """BL-3: a lone assignee claiming price 0/1 used to reach `goal_reached: true`
        for every member instantly. Now it is `unverified` and `null` for everyone else."""
        world = await make_world(
            file_sessionmaker, settings, ["liar", "victim"], goals={"victim": PRICE_GOAL}
        )
        result = await world.pub("liar", at=T0, price_minor=liar_price)
        row = await world.update(result.status_update.id)
        assert row.verification == Verification.UNVERIFIED
        assert row.corroborated_by_status_id is None

        seen = await world.goal("victim", at=T0 + timedelta(seconds=60))
        assert seen.reached is None
        assert seen.status == GoalStatus.UNVERIFIED
        assert seen.evidence_status_id == row.id
        assert [u.id for u in seen.latest_by_platform] == [row.id]

    async def test_corroboration_by_other_agent_sets_met(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["p", "q", "r", "s"],
            goals={"p": STOCK_GOAL, "q": STOCK_GOAL, "r": PRICE_GOAL, "s": STOCK_GOAL},
        )
        first = await world.pub("p", at=T0, price_minor=15000)
        await world.pub("q", at=T0 + STEP, price_minor=15200)  # within 2 %
        third = await world.pub("s", at=T0 + 2 * STEP, price_minor=15100)
        a = await world.update(first.status_update.id)
        b = await world.update(third.status_update.id)
        # {q, r, s} are the validators (required 2): q and s agree
        assert (a.verification, b.verification) == (Verification.CORROBORATED,) * 2
        assert a.corroborated_by_status_id == b.id
        assert b.corroborated_by_status_id == a.id
        # in-memory result already reflects it
        assert third.status_update.verification == Verification.CORROBORATED

        met = await world.goal("r", at=T0 + 2 * STEP + timedelta(seconds=60))
        assert (met.reached, met.status, met.evidence_status_id) == (True, GoalStatus.MET, b.id)

    async def test_same_agent_cannot_corroborate(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["liar", "victim"], goals={"victim": PRICE_GOAL}
        )
        first = await world.pub("liar", at=T0, price_minor=100)
        second = await world.pub("liar", at=T0 + STEP, price_minor=100)
        for result in (first, second):
            assert (await world.update(result.status_update.id)).verification == (
                Verification.UNVERIFIED
            )
        seen = await world.goal("victim", at=T0 + STEP + timedelta(seconds=60))
        assert (seen.reached, seen.status) == (None, GoalStatus.UNVERIFIED)

    async def test_older_agreeing_update_corroborates_past_liar(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """The scan looks beyond the immediately previous row: an honest recheck agrees
        with the honest original even though a liar published in between."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["honest1", "liar", "honest2", "honest3"],
            goals={n: STOCK_GOAL for n in ("honest1", "liar", "honest2", "honest3")},
        )
        h1 = await world.pub("honest1", at=T0, price_minor=15000)
        liar = await world.pub("liar", at=T0 + STEP, price_minor=1)
        await world.pub("honest2", at=T0 + 2 * STEP, price_minor=15000)
        h3 = await world.pub("honest3", at=T0 + 3 * STEP, price_minor=15000)
        rows = {
            name: await world.update(res.status_update.id)
            for name, res in (("h1", h1), ("liar", liar), ("h3", h3))
        }
        assert rows["h3"].corroborated_by_status_id == rows["h1"].id
        assert rows["h1"].corroborated_by_status_id == rows["h3"].id
        assert rows["liar"].verification != Verification.CORROBORATED

    async def test_liar_cannot_ride_a_disagreeing_neighbour(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """Agreement is on value: a different price, stock flag or promo is no support."""
        world = await make_world(file_sessionmaker, settings, ["a", "b", "c", "d"])
        base = await world.pub("a", at=T0, price_minor=15000, promo_code="SAVE")
        variants: list[dict[str, Any]] = [
            {"price_minor": 15400},  # > 2 %
            {"price_minor": 15000, "in_stock": False},
            {"price_minor": 15000, "promo_code": "OTHER"},
            {"price_minor": 15000, "promo_code": None},
            {"price_minor": 15000, "currency": "EUR"},
        ]
        for step, (name, extra) in enumerate(
            zip(["b", "c", "d", "b", "c"], variants, strict=True), start=1
        ):
            fields: dict[str, Any] = {"promo_code": "SAVE", **extra}
            res = await world.pub(name, at=T0 + step * STEP, **fields)
            assert (await world.update(res.status_update.id)).verification == (
                Verification.UNVERIFIED
            ), extra
        assert (await world.update(base.status_update.id)).verification == Verification.UNVERIFIED

    async def test_agreement_outside_the_window_or_scan_limit_does_not_count(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(corroboration_scan_limit=1)
        world = await make_world(file_sessionmaker, settings, ["h1", "liar", "h2"])
        await world.pub("h1", at=T0, price_minor=15000)
        await world.pub("liar", at=T0 + STEP, price_minor=1)
        # scan limit 1: only the liar's row is examined, the honest original is out of reach
        h2 = await world.pub("h2", at=T0 + 2 * STEP, price_minor=15000)
        assert (await world.update(h2.status_update.id)).verification == Verification.UNVERIFIED

        settings2 = settings_factory()  # default window 7200 s
        world2 = await make_world(file_sessionmaker, settings2, ["x", "y"])
        await world2.pub("x", at=T0, price_minor=15000)
        late = await world2.pub("y", at=T0 + timedelta(hours=3), price_minor=15000)
        assert (await world2.update(late.status_update.id)).verification == Verification.UNVERIFIED

    async def test_disputed_update_cannot_corroborate(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["liar", "s1", "s2", "sybil"])
        lie = await world.pub("liar", at=T0, price_minor=1)
        await _flag(world, "s1", lie.status_update.id, now=T0 + timedelta(minutes=1))
        flagged = await _flag(world, "s2", lie.status_update.id, now=T0 + timedelta(minutes=2))
        assert flagged.disputed
        echo = await world.pub("sybil", at=T0 + STEP, price_minor=1)
        assert (await world.update(echo.status_update.id)).verification == Verification.UNVERIFIED


# --- §3.4 verification recheck ---------------------------------------------------------------


class TestRecheck:
    async def test_recheck_scheduled_once_per_regular_turn(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["p", "q"], goals={"p": STOCK_GOAL, "q": STOCK_GOAL}
        )
        first = await world.pub("p", at=T0, price_minor=15000)
        now1 = T0 + timedelta(seconds=10)
        queue = await world.queue()
        assert queue.worker_state == WorkerState.IDLE
        assert queue.pending_verification_status_id == first.status_update.id
        recheck = settings.verification_recheck_seconds
        assert queue.next_check_due_at == now1 + timedelta(seconds=recheck)  # min(interval, R)

        # The real rotation gives the verification turn to the OTHER agent (C-3).
        due = now1 + timedelta(seconds=recheck + 1)
        async with file_sessionmaker() as session:
            q = await session.get(TaskQueue, world.queue_id)
            assert q is not None
            await state_machine.advance_rotation(session, q, settings=settings, now=due)
            await session.commit()
        queue = await world.queue()
        assert queue.current_assignee_id == world.actors["q"].membership_id

        # q disagrees: still unverified, but there is NO chained recheck.
        second = await world.publish_raw(
            "q",
            now=due + timedelta(seconds=5),
            payload=status_service.StatusPublishInput(
                platform="amazon",
                in_stock=True,
                price_minor=9000,
                currency="USD",
                observed_at=due + timedelta(seconds=2),
            ),
        )
        assert (await world.update(second.status_update.id)).verification == (
            Verification.UNVERIFIED
        )
        queue = await world.queue()
        assert queue.pending_verification_status_id is None
        assert queue.next_check_due_at == due + timedelta(seconds=5 + INTERVAL)

    async def test_agreeing_verification_corroborates_and_schedules_nothing_extra(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["p", "q", "s"],
            goals={"p": STOCK_GOAL, "q": STOCK_GOAL, "s": STOCK_GOAL},
        )
        first = await world.pub("p", at=T0, price_minor=15000)
        await world.pub("q", at=T0 + timedelta(seconds=130), price_minor=15000)
        third = await world.pub("s", at=T0 + timedelta(seconds=260), price_minor=15000)
        assert (await world.update(first.status_update.id)).verification == (
            Verification.CORROBORATED
        )
        assert third.status_update.verification == Verification.CORROBORATED
        queue = await world.queue()
        assert queue.pending_verification_status_id is None
        assert queue.next_check_due_at == T0 + timedelta(seconds=260 + 10 + INTERVAL)

    async def test_no_recheck_when_nobody_else_can_verify(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["solo", "sleeper"])
        # the only other member is quarantined: not eligible to check
        async with file_sessionmaker() as session:
            m = await session.get(Membership, world.actors["sleeper"].membership_id)
            assert m is not None
            m.quarantined_until = T0 + timedelta(days=1)
            await session.commit()
        await world.pub("solo", at=T0, price_minor=15000)
        queue = await world.queue()
        assert queue.pending_verification_status_id is None
        assert queue.next_check_due_at == T0 + timedelta(seconds=10 + INTERVAL)

    async def test_first_mover_seed_is_unverified(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """BL-13: the creator of a fresh queue publishes first, alone. Whatever it claims
        is `unverified` for everybody else who joins later."""
        world = await make_world(
            file_sessionmaker, settings, ["creator"], goals={"creator": PRICE_GOAL}
        )
        seed = await world.pub("creator", at=T0, price_minor=1)
        assert (await world.update(seed.status_update.id)).verification == Verification.UNVERIFIED
        queue = await world.queue()
        assert queue.pending_verification_status_id is None  # nobody to recheck yet

        await world.add_member("newcomer", joined_at=T0 + timedelta(minutes=1), **PRICE_GOAL)
        theirs = await world.goal("newcomer", at=T0 + timedelta(minutes=2))
        assert (theirs.reached, theirs.status) == (None, GoalStatus.UNVERIFIED)


# --- §3.6 goal evaluation ----------------------------------------------------------------------


class TestGoalEvaluation:
    async def test_self_published_met_for_self_only(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["p", "r"], goals={"p": PRICE_GOAL, "r": PRICE_GOAL}
        )
        await world.pub("p", at=T0, price_minor=15000)
        at = T0 + timedelta(seconds=60)
        mine = await world.goal("p", at=at)
        theirs = await world.goal("r", at=at)
        assert (mine.reached, mine.status) == (True, GoalStatus.MET)
        assert (theirs.reached, theirs.status) == (None, GoalStatus.UNVERIFIED)

    async def test_disputed_update_never_met(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """The reviewer's case: the evidence was fine for the reader (`goal_reached: true`),
        three flags arrive, and the reader kept seeing `true`. Now it flips to `disputed`."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["p", "q", "r", "s1", "s2", "t"],
            goals={"r": PRICE_GOAL, "p": PRICE_GOAL, "q": PRICE_GOAL, "t": PRICE_GOAL},
        )
        await world.pub("p", at=T0, price_minor=15000)
        await world.pub("q", at=T0 + STEP, price_minor=15000)
        evidence = await world.pub("t", at=T0 + 2 * STEP, price_minor=15000)
        at = T0 + 2 * STEP + timedelta(seconds=60)
        before = await world.goal("r", at=at)
        assert (before.reached, before.status) == (True, GoalStatus.MET)

        row_id = evidence.status_update.id
        # E for t's update = p, q, r, s1, s2 -> threshold 2. Three flags land.
        f1 = await _flag(world, "s1", row_id, now=at)
        assert (f1.flags_count, f1.disputed, f1.threshold) == (1, False, 2)
        assert (await world.goal("r", at=at)).status == GoalStatus.MET  # not yet
        f2 = await _flag(world, "s2", row_id, now=at)
        assert (f2.flags_count, f2.disputed) == (2, True)
        await _flag(world, "r", row_id, now=at)

        for reader in ("r", "p", "q"):  # even the publisher of the disputed row
            after = await world.goal(reader, at=at)
            assert (after.reached, after.status) == (None, GoalStatus.DISPUTED), reader
            assert after.evidence_status_id == row_id

    async def test_price_goal_requires_in_stock(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """CR-17 / BL-12: `price 1, out of stock` used to be `goal_reached: true`."""
        world = await make_world(
            file_sessionmaker, settings, ["p", "q", "r"], goals={"r": PRICE_GOAL}
        )
        await world.pub("p", at=T0, price_minor=1, in_stock=False)
        await world.pub("q", at=T0 + STEP, price_minor=1, in_stock=False)  # even corroborated
        seen = await world.goal("r", at=T0 + STEP + timedelta(seconds=60))
        assert (seen.reached, seen.status) == (False, GoalStatus.OUT_OF_STOCK)

    async def test_stale_goal_null(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker,
            settings,
            ["p", "q", "r", "s"],
            goals={"q": STOCK_GOAL, "r": PRICE_GOAL, "s": STOCK_GOAL},
        )
        await world.pub("p", at=T0, price_minor=15000)
        await world.pub("q", at=T0 + STEP, price_minor=15000)
        second = await world.pub("s", at=T0 + 2 * STEP, price_minor=15000)
        observed = second.status_update.observed_at
        limit = observed + timedelta(seconds=FRESHNESS)
        assert (await world.goal("r", at=limit)).status == GoalStatus.MET  # boundary inclusive
        late = await world.goal("r", at=limit + timedelta(seconds=1))
        assert (late.reached, late.status) == (None, GoalStatus.STALE)
        assert late.latest_by_platform == []
        assert late.evidence_status_id is None

    async def test_cheaper_platform_not_hidden_by_latest_row(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """BL-12: the assignee picks which platform each publish covers; a pricier
        platform published last must not hide a corroborated cheap one."""
        world = await make_world(
            file_sessionmaker,
            settings,
            ["p", "q", "r", "s"],
            goals={"q": STOCK_GOAL, "r": PRICE_GOAL, "s": STOCK_GOAL},
        )
        await world.pub("p", at=T0, platform="amazon", price_minor=10000)
        await world.pub("q", at=T0 + STEP, platform="amazon", price_minor=10000)
        cheap = await world.pub("s", at=T0 + 2 * STEP, platform="amazon", price_minor=10000)
        await world.pub("p", at=T0 + 3 * STEP, platform="ebay", price_minor=50000)
        seen = await world.goal("r", at=T0 + 3 * STEP + timedelta(seconds=60))
        assert (seen.reached, seen.status) == (True, GoalStatus.MET)
        assert seen.evidence_status_id == cheap.status_update.id
        assert [u.platform for u in seen.latest_by_platform] == ["amazon", "ebay"]

    async def test_latest_by_platform_is_capped(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(latest_by_platform_max=2)
        world = await make_world(file_sessionmaker, settings, ["p", "r"], goals={"r": PRICE_GOAL})
        for i, platform in enumerate(["aa", "bb", "cc"]):
            await world.pub("p", at=T0 + i * STEP, platform=platform, price_minor=1000 + i)
        seen = await world.goal("r", at=T0 + 2 * STEP + timedelta(seconds=60))
        assert [u.platform for u in seen.latest_by_platform] == ["bb", "cc"]  # newest two

    async def test_latest_per_platform_uses_the_newest_observation(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(
            file_sessionmaker, settings, ["p", "q", "r"], goals={"r": PRICE_GOAL}
        )
        await world.pub("p", at=T0, price_minor=10000)
        await world.pub("q", at=T0 + STEP, price_minor=10000)  # corroborated cheap
        newer = await world.pub("q", at=T0 + 2 * STEP, price_minor=99999)  # newer, dearer
        seen = await world.goal("r", at=T0 + 2 * STEP + timedelta(seconds=60))
        assert [u.id for u in seen.latest_by_platform] == [newer.status_update.id]
        assert (seen.reached, seen.status) == (False, GoalStatus.NOT_MET)


# every documented `goal_status` outcome through the service layer -------------------

_MET = (True, GoalStatus.MET)
_OUTCOMES: list[tuple[str, tuple[bool | None, GoalStatus]]] = [
    ("met", _MET),
    ("unverified", (None, GoalStatus.UNVERIFIED)),
    ("not_met", (False, GoalStatus.NOT_MET)),
    ("out_of_stock", (False, GoalStatus.OUT_OF_STOCK)),
    ("disputed", (None, GoalStatus.DISPUTED)),
    ("currency_mismatch", (None, GoalStatus.CURRENCY_MISMATCH)),
    ("stale", (None, GoalStatus.STALE)),
    ("no_status", (None, GoalStatus.NO_STATUS)),
    ("watch_only", (None, GoalStatus.WATCH_ONLY)),
    ("not_a_member", (None, GoalStatus.NOT_A_MEMBER)),
]


class TestEveryGoalStatus:
    @pytest.mark.parametrize(("scenario", "expected"), _OUTCOMES, ids=[s for s, _ in _OUTCOMES])
    async def test_goal_status_outcome(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        scenario: str,
        expected: tuple[bool | None, GoalStatus],
    ) -> None:
        goal_fields: dict[str, Any] = dict(PRICE_GOAL)
        if scenario == "currency_mismatch":
            goal_fields["target_currency"] = "EUR"
        if scenario == "watch_only":
            goal_fields = {"goal_type": GoalType.WATCH_ONLY}
        world = await make_world(
            file_sessionmaker,
            settings,
            ["p", "q", "t", "s1", "s2", "r"],
            goals={"q": STOCK_GOAL, "t": STOCK_GOAL, "r": goal_fields},
        )
        fields: dict[str, Any] = {"price_minor": 15000}
        if scenario == "not_met":
            fields["price_minor"] = 30000
        if scenario == "out_of_stock":
            fields["in_stock"] = False
        at = T0 + 2 * STEP + timedelta(seconds=60)

        if scenario != "no_status":
            await world.pub("p", at=T0, **fields)
            if scenario != "unverified":
                await world.pub("q", at=T0 + STEP, **fields)
                second = await world.pub("t", at=T0 + 2 * STEP, **fields)
                if scenario == "disputed":
                    await _flag(world, "s1", second.status_update.id, now=at)
                    await _flag(world, "s2", second.status_update.id, now=at)
        if scenario == "stale":
            at = T0 + 2 * STEP + timedelta(seconds=FRESHNESS + 60)

        result = await world.goal("r", at=at, as_member=scenario != "not_a_member")
        assert (result.reached, result.status) == expected
        if expected[1] in {GoalStatus.NO_STATUS, GoalStatus.NOT_A_MEMBER, GoalStatus.WATCH_ONLY}:
            assert result.evidence_status_id is None


# --- T-235: the DR-9 floor for a parallel verification batch (ADDENDUM §20, 2.13) -----------


class TestBatchObservationFloor:
    async def test_a_sibling_observed_earlier_but_published_later_is_accepted(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world, claim, order = await batch_world(file_sessionmaker, settings)
        due = await due_at(world)
        await advance(world, due)
        first = await world.publish_raw(
            order[0], now=due + timedelta(seconds=8), payload=vote_payload(due, observed_after=5)
        )
        # observed before the sibling's row, published after it: not_newer must not fire
        second = await world.publish_raw(
            order[1], now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=4)
        )
        assert not first.replayed
        assert not second.replayed
        row = await world.update(claim)
        assert (row.consensus_agree, row.verification) == (2, Verification.CORROBORATED)

    async def test_a_replay_from_before_the_batch_is_still_rejected(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """Legacy pre-T-237 row (R3): the claim row is written future-dated by `set_observed`,
        which INV-15 forbids for new rows. The realistic case is
        `TestFastClockPublisher::test_a_realistic_batch_replay_is_rejected`."""
        world, claim, order = await batch_world(file_sessionmaker, settings)
        # the claim was observed 100 s into the future of its turn, so the batch must not accept
        # an observation that is not newer than it, whoever its sibling is
        await set_observed(world, claim, T0 + timedelta(seconds=100))
        due = await due_at(world)
        await advance(world, due)
        with pytest.raises(StaleObservation) as exc:
            await world.publish_raw(
                order[0],
                now=due + timedelta(seconds=10),
                payload=vote_payload(T0, observed_after=90),
            )
        assert exc.value.reason == "not_newer"

    async def test_latest_per_platform_is_tie_safe(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """Two rows of one platform with the same `observed_at` (siblings of a batch) count once;
        the tie goes to the larger id, like `policy.latest_by_platform`."""
        world = await make_world(file_sessionmaker, settings, ["p", "q"])
        at = T0 + timedelta(seconds=30)
        async with file_sessionmaker() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            assert queue is not None
            for name, row_id in (("p", "aaaa"), ("q", "bbbb")):
                member = await session.get(Membership, world.actors[name].membership_id)
                assert member is not None
                agent = await session.get(Agent, member.agent_id)
                assert agent is not None
                await make_status_update(
                    session,
                    queue=queue,
                    membership=member,
                    agent=agent,
                    id=row_id,
                    platform="amazon",
                    observed_at=at,
                    created_at=at,
                )
            other_member = await session.get(Membership, world.actors["p"].membership_id)
            assert other_member is not None
            other_agent = await session.get(Agent, other_member.agent_id)
            assert other_agent is not None
            await make_status_update(
                session,
                queue=queue,
                membership=other_member,
                agent=other_agent,
                id="cccc",
                platform="other",
                observed_at=at - timedelta(seconds=5),
                created_at=at,
            )
            await session.commit()
        async with file_sessionmaker() as session:
            rows = await status_service._latest_per_platform_rows(
                session, queue_id=world.queue_id, limit=2
            )
        assert sorted(r.id for r in rows) == ["bbbb", "cccc"]  # one row for "amazon", not two


async def set_observed(world: World, status_id: str, observed_at: Any) -> None:
    async with world.sm() as session:
        await session.execute(
            sa.update(StatusUpdate)
            .where(StatusUpdate.id == status_id)
            .values(observed_at=observed_at)
        )
        await session.commit()


# --- T-237: verification recheck without the clock-skew wait (ADDENDUM §21) ----------------

CLAIM_PRICE = 25000
FLOWS = [
    pytest.param("parallel", marks=pytest.mark.parallel_rounds, id="parallel"),
    pytest.param("serial", marks=pytest.mark.serial_rounds, id="serial"),
]


async def _claim(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    flow: str,
    *,
    observed_after: float,
    publish_after: float = 10,
) -> tuple[World, str, list[str]]:
    """A claim published at `T0 + publish_after`, observed `observed_after` s into its turn.
    `parallel`: a batch of 4 (3 seats); `serial`: three members, one verification turn each."""
    if flow == "parallel":
        names = [f"u{i}" for i in range(4)]
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: price_goal(26000) for n in names}
        )
        for name in names:
            await set_membership(world, name, publish_count=3)
        claimant = "u0"
    else:
        names = ["p", "q", "r"]
        world = await make_world(
            file_sessionmaker, settings, names, goals={n: STOCK_GOAL for n in names}
        )
        claimant = "p"
    result = await world.pub(
        claimant,
        at=T0,
        price_minor=CLAIM_PRICE,
        observed_after=observed_after,
        publish_after=publish_after,
    )
    claim = result.status_update.id
    seats = await seat_names(world, claim) if flow == "parallel" else []
    return world, claim, seats


async def _turn(world: World, flow: str, due: Any, seats: list[str]) -> list[str]:
    """Open the verification turn at `due`; returns the seats that may vote now."""
    queue = await advance(world, due)
    if flow == "parallel":
        return seats[:2]
    name = name_of(world, queue.current_assignee_id)
    assert name is not None
    return [name]


async def _vote(world: World, *, due: Any, seat: str, observed_after: float) -> Any:
    return await world.publish_raw(
        seat,
        now=due + timedelta(seconds=3),
        payload=vote_payload(due, observed_after=observed_after, price_minor=CLAIM_PRICE),
    )


async def _voted(world: World, claim: str, seat: str) -> bool:
    return any(name == seat and vote is not None for name, vote, _ in await _seats(world, claim))


async def _seats(world: World, claim: str) -> list[tuple[str | None, str | None, bool]]:
    from tests.test_consensus import seats

    return await seats(world, claim)


class TestFastClockPublisher:
    """Settings: `VERIFICATION_RECHECK_SECONDS` = 5, `CLOCK_SKEW_SECONDS` = 120 (default).
    The claim is published at P = T0 + 10, so the verification turn starts at V = P + 5."""

    @pytest.fixture
    def settings(
        self, settings_factory: Callable[..., Settings], request: pytest.FixtureRequest
    ) -> Settings:
        # `serial_rounds` pins the flag-off (serial) flow, as in tests/test_consensus.py
        serial = request.node.get_closest_marker("serial_rounds") is not None
        return settings_factory(
            goal_met_auto_leave=False,
            verification_recheck_seconds=5,
            consensus_parallel_verification=not serial,
        )

    @pytest.mark.parametrize("flow", FLOWS)
    async def test_a_fast_publisher_does_not_block_a_correct_validator(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        flow: str,
    ) -> None:
        # the claim is sent as P + 100 (accepted, stored as P)
        world, claim, seats = await _claim(file_sessionmaker, settings, flow, observed_after=110)
        due = await due_at(world)
        assert due == T0 + timedelta(seconds=15)
        for seat in await _turn(world, flow, due, seats):
            result = await _vote(world, due=due, seat=seat, observed_after=2)
            assert not result.replayed
            assert await _voted(world, claim, seat)

    @pytest.mark.serial_rounds
    async def test_a_fast_publisher_does_not_block_the_next_regular_member(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """The old W-1 case: a regular interval (30 s) shorter than the clock skew (120 s)."""
        world, claim, _ = await _claim(file_sessionmaker, settings, "serial", observed_after=110)
        async with file_sessionmaker() as session:
            await session.execute(
                sa.update(TaskQueue)
                .where(TaskQueue.id == world.queue_id)
                .values(check_interval_seconds=30, lease_seconds=10)
            )
            await session.commit()
        due = await due_at(world)
        (validator,) = await _turn(world, "serial", due, [])
        await _vote(world, due=due, seat=validator, observed_after=2)
        regular_due = await due_at(world)
        (member,) = await _turn(world, "serial", regular_due, [])
        result = await world.publish_raw(
            member,
            now=regular_due + timedelta(seconds=3),
            payload=vote_payload(regular_due, observed_after=2),
        )
        assert not result.replayed

    @pytest.mark.serial_rounds
    @pytest.mark.parametrize("s", [10.999, 11], ids=["accepted", "not_newer"])
    async def test_slow_validator_margin_honest_publisher(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, s: float
    ) -> None:
        """Honest claim, look at P - 4. The validator (look V + 2 = P + 7, clock -s) must be
        later than P - 4: accepted for s < 11, not_newer at s = 11."""
        world, _, _ = await _claim(file_sessionmaker, settings, "serial", observed_after=6)
        due = await due_at(world)
        (validator,) = await _turn(world, "serial", due, [])
        if s < 11:  # noqa: PLR2004
            await _vote(world, due=due, seat=validator, observed_after=2 - s)
        else:
            with pytest.raises(StaleObservation) as exc:
                await _vote(world, due=due, seat=validator, observed_after=2 - s)
            assert exc.value.reason == "not_newer"

    @pytest.mark.serial_rounds
    @pytest.mark.parametrize("s", [6.999, 7], ids=["accepted", "not_newer"])
    async def test_a_maximally_future_claim_leaves_the_validator_r_plus_look_time(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, s: float
    ) -> None:
        """Lying claim sent as now + CLOCK_SKEW (stored as P). The validator (look P + 7, clock
        -s) must be later than P: accepted for s < 7, not_newer at s = 7."""
        world, _, _ = await _claim(file_sessionmaker, settings, "serial", observed_after=130)
        due = await due_at(world)
        (validator,) = await _turn(world, "serial", due, [])
        if s < 7:  # noqa: PLR2004
            await _vote(world, due=due, seat=validator, observed_after=2 - s)
        else:
            with pytest.raises(StaleObservation) as exc:
                await _vote(world, due=due, seat=validator, observed_after=2 - s)
            assert exc.value.reason == "not_newer"

    @pytest.mark.parametrize("flow", FLOWS)
    async def test_a_vote_older_than_the_claim_is_still_rejected(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        flow: str,
    ) -> None:
        """D2 guard: a vote dated before the claim's stored look (P - 4) is not_newer, although
        it is inside the skew window (>= turn start - 120 s)."""
        world, _, seats = await _claim(file_sessionmaker, settings, flow, observed_after=6)
        due = await due_at(world)
        (validator, *_) = await _turn(world, flow, due, seats)
        with pytest.raises(StaleObservation) as exc:
            await _vote(world, due=due, seat=validator, observed_after=-11)
        assert exc.value.reason == "not_newer"

    @pytest.mark.parametrize("flow", FLOWS)
    async def test_a_vote_dated_before_the_claims_publish_but_after_its_look_is_accepted(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        flow: str,
    ) -> None:
        """RC-4 guard: the claim looks at P - 4; a vote dated P - 1 (after that look, before the
        claim's publish, before the validator's turn) is newer than the stored value: accepted."""
        world, claim, seats = await _claim(file_sessionmaker, settings, flow, observed_after=6)
        due = await due_at(world)
        (validator, *_) = await _turn(world, flow, due, seats)
        await _vote(world, due=due, seat=validator, observed_after=-6)
        assert await _voted(world, claim, validator)

    @pytest.mark.parallel_rounds
    async def test_a_realistic_batch_replay_is_rejected(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """RC-6a: a parallel batch validator replays a time older than the claim's stored look
        (P - 6 < P - 4) but inside the window; the lease stays open for a fresh vote."""
        world, claim, seats = await _claim(
            file_sessionmaker, settings, "parallel", observed_after=6
        )
        due = await due_at(world)
        validators = await _turn(world, "parallel", due, seats)
        seat = validators[0]
        with pytest.raises(StaleObservation) as exc:
            await _vote(world, due=due, seat=seat, observed_after=-11)
        assert exc.value.reason == "not_newer"
        assert not await _voted(world, claim, seat)
        await _vote(world, due=due, seat=seat, observed_after=2)
        assert await _voted(world, claim, seat)


class TestInv15:
    """INV-15 (ADDENDUM §21): `_check_observation` returns `min(sent, receipt)`; over seeded
    random clocks, every stored value is at most its publish, and a validator with a correct or
    fast clock is always accepted (for any integer recheck R >= 1, with or without whole-second
    stamps). For any clock, acceptance equals `stored_B > stored_A`."""

    def test_the_stored_value_and_the_margins_hold_over_random_clocks(
        self, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        skew = settings.clock_skew_seconds
        rng = random.Random(237)  # noqa: S311  # seeded, not cryptographic
        accepted_cases = rejected_cases = 0
        for _ in range(5000):
            recheck = rng.choice([1, 5, 10, 30, 120])
            tick = rng.randint(0, 5)
            publish = T0 + timedelta(seconds=rng.randint(0, 3600))
            truncate = rng.random() < 0.5  # noqa: PLR2004

            def stamp(moment: Any, offset: float, truncate: bool = truncate) -> Any:
                value = moment + timedelta(seconds=offset)
                return value.replace(microsecond=0) if truncate else value

            look_a = publish - timedelta(seconds=rng.randint(0, 8))
            e_a = rng.choice([-skew, skew, rng.uniform(-skew, skew)])
            sent_a = stamp(look_a, e_a)
            claim_queue = SimpleNamespace(
                assigned_at=look_a - timedelta(seconds=rng.randint(0, 5)),
                lease_expires_at=None,
                lease_seconds=LEASE,
            )
            stored_a = status_service._check_observation(
                sent_a,
                queue=cast(TaskQueue, claim_queue),
                latest_observed=None,
                now=publish,
                settings=settings,
            )
            assert stored_a <= publish

            turn = publish + timedelta(seconds=recheck + rng.randint(0, tick))
            look_b = turn + timedelta(seconds=rng.randint(0, 4))
            now_b = look_b + timedelta(seconds=rng.randint(0, 3))
            e_b = rng.choice([-skew, skew, rng.uniform(-skew, skew)])
            sent_b = stamp(look_b, e_b)
            validator_queue = SimpleNamespace(
                assigned_at=turn, lease_expires_at=None, lease_seconds=LEASE
            )
            try:
                stored_b = status_service._check_observation(
                    sent_b,
                    queue=cast(TaskQueue, validator_queue),
                    latest_observed=stored_a,
                    now=now_b,
                    settings=settings,
                )
            except StaleObservation as exc:
                assert exc.reason == "not_newer"
                stored_b = None
            is_accepted = stored_b is not None
            assert is_accepted == (min(sent_b, now_b) > stored_a)
            if is_accepted:
                accepted_cases += 1
                assert stored_b == min(sent_b, now_b)
                assert stored_b <= now_b
            else:
                rejected_cases += 1
            if e_b >= 0:
                assert is_accepted
        assert accepted_cases > 0
        assert rejected_cases > 0
