# ruff: noqa: PLR2004  # the rule tables assert literal numbers from DESIGN_ADDENDUM §1-§3
"""Table-driven unit tests for `agentboard.policy` (DESIGN_ADDENDUM §1.2-§1.4, §2, §3.3-§3.6).

The rules are pure, so most tests use plain dataclasses; the SQL filters are checked
against the Python predicates on real rows.
"""

from __future__ import annotations

import inspect
import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings
from agentboard.models import Agent, GoalStatus, GoalType, Membership, Verification
from agentboard.policy import (
    GoalEvaluation,
    clamp_requested_interval,
    corroborates,
    dispute_threshold,
    effective_params,
    eligible_filter,
    evaluate_goal,
    freshness_seconds,
    is_eligible,
    is_reliable,
    latest_by_platform,
    miss_updates,
    publish_success_updates,
    quarantine_seconds,
    recheck_due_at,
    rejoin_allowed_at,
    reliable_filter,
    rotation_key,
)
from tests.factories import make_agent, make_membership, make_queue

SettingsFactory = Callable[..., Settings]
NOW = datetime(2026, 9, 29, 12, 0, 0, tzinfo=UTC)


@dataclass
class M:
    """A membership stand-in (`policy.MemberState`)."""

    active: bool = True
    consecutive_misses: int = 0
    publish_count: int = 0
    quarantine_level: int = 0
    quarantined_until: datetime | None = None
    last_worked_at: datetime | None = None


@dataclass
class G:
    """A goal stand-in (`policy.GoalLike`)."""

    goal_type: GoalType
    target_price_minor: int | None = None
    target_currency: str | None = None


@dataclass
class U:
    """A status-update stand-in (`policy.UpdateLike`)."""

    id: str
    platform: str = "amazon"
    agent_id: str = "publisher"
    price_minor: int | None = 1999
    currency: str | None = "USD"
    in_stock: bool = True
    promo_code: str | None = None
    observed_at: datetime = NOW - timedelta(minutes=5)
    verification: Verification = Verification.UNVERIFIED
    disputed_at: datetime | None = None


# --- rotation_key -----------------------------------------------------------------------


class TestRotationKey:
    def test_rotation_key_deterministic(self) -> None:
        key = rotation_key("queue-1", "member-1")
        assert key == rotation_key("queue-1", "member-1")
        assert len(key) == 16
        assert all(ch in "0123456789abcdef" for ch in key)

    def test_known_answer(self) -> None:
        # sha256("q:m")[:16], computed independently of the implementation
        assert rotation_key("q", "m") == "043386d220632e99"

    def test_depends_on_both_ids(self) -> None:
        keys = {
            rotation_key("q1", "m1"),
            rotation_key("q1", "m2"),
            rotation_key("q2", "m1"),
            rotation_key("q2", "m2"),
        }
        assert len(keys) == 4

    def test_spread_over_many_members_has_no_collisions(self) -> None:
        keys = [rotation_key("queue", f"member-{i}") for i in range(2000)]
        assert len(set(keys)) == len(keys)

    def test_consecutive_ids_are_not_adjacent_in_order(self) -> None:
        """A Sybil batch (consecutive ids) must not land next to each other (§1.2)."""
        ids = [f"00000000-0000-0000-0000-{i:012d}" for i in range(10)]
        order = sorted(range(10), key=lambda i: rotation_key("queue", ids[i]))
        assert order != list(range(10))
        assert order != list(reversed(range(10)))


# --- eligibility -----------------------------------------------------------------------------

ELIGIBILITY_CASES = {
    "active_healthy": (M(), False, True),
    "inactive": (M(active=False), False, False),
    "agent_disabled": (M(), True, False),
    "quarantined_future": (M(quarantined_until=NOW + timedelta(seconds=1)), False, False),
    "quarantine_ends_exactly_now": (M(quarantined_until=NOW), False, True),
    "quarantine_over": (M(quarantined_until=NOW - timedelta(seconds=1)), False, True),
    "inactive_and_disabled": (M(active=False), True, False),
}


class TestEligibility:
    @pytest.mark.parametrize(
        ("member", "disabled", "expected"),
        list(ELIGIBILITY_CASES.values()),
        ids=list(ELIGIBILITY_CASES.keys()),
    )
    def test_is_eligible(self, member: M, disabled: bool, expected: bool) -> None:
        assert is_eligible(member, agent_disabled=disabled, now=NOW) is expected

    @pytest.mark.parametrize(
        ("member", "disabled", "expected"),
        [
            (M(publish_count=1), False, True),
            (M(publish_count=0), False, False),  # newcomer
            (M(publish_count=1, consecutive_misses=1), False, False),
            (M(publish_count=5, consecutive_misses=2), False, False),
            (M(publish_count=1), True, False),
            (M(publish_count=1, active=False), False, False),
            (M(publish_count=1, quarantined_until=NOW + timedelta(hours=1)), False, False),
            (M(publish_count=1, quarantined_until=NOW), False, True),
        ],
        ids=[
            "proven",
            "newcomer",
            "one_miss",
            "two_misses",
            "disabled",
            "inactive",
            "quarantined",
            "quarantine_over",
        ],
    )
    def test_is_reliable(self, member: M, disabled: bool, expected: bool) -> None:
        assert is_reliable(member, agent_disabled=disabled, now=NOW) is expected

    async def test_sql_filters_mirror_python_predicates(self, db_session: AsyncSession) -> None:
        queue = await make_queue(db_session)
        rows: list[tuple[Membership, bool]] = []
        for active in (True, False):
            for disabled in (False, True):
                for until in (None, NOW - timedelta(seconds=1), NOW, NOW + timedelta(seconds=1)):
                    for publish_count, misses in ((0, 0), (2, 0), (2, 1)):
                        agent = await make_agent(db_session, disabled=disabled)
                        member = await make_membership(
                            db_session,
                            queue=queue,
                            agent=agent,
                            active=active,
                            quarantined_until=until,
                            publish_count=publish_count,
                            consecutive_misses=misses,
                        )
                        rows.append((member, disabled))
        assert len(rows) == 48

        joined = select(Membership.id).join(Agent, Agent.id == Membership.agent_id)
        eligible_ids = set((await db_session.execute(joined.where(eligible_filter(NOW)))).scalars())
        reliable_ids = set((await db_session.execute(joined.where(reliable_filter(NOW)))).scalars())
        for member, disabled in rows:
            assert (member.id in eligible_ids) is is_eligible(
                member, agent_disabled=disabled, now=NOW
            )
            assert (member.id in reliable_ids) is is_reliable(
                member, agent_disabled=disabled, now=NOW
            )
        assert eligible_ids and reliable_ids and reliable_ids < eligible_ids


# --- misses / quarantine -------------------------------------------------------------------


class TestMissUpdates:
    def test_miss_updates_newcomer_vs_proven(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory()
        # newcomer: NEWCOMER_MAX_MISSES = 1 -> the very first miss quarantines
        newcomer = miss_updates(M(), now=NOW, interval_seconds=900, settings=s)
        assert newcomer == {
            "consecutive_misses": 1,
            "quarantine_level": 1,
            "quarantined_until": NOW + timedelta(seconds=3600),
        }
        # proven member: MAX_CONSECUTIVE_MISSES = 3 -> misses 1 and 2 only count
        proven = M(publish_count=4)
        first = miss_updates(proven, now=NOW, interval_seconds=900, settings=s)
        assert first == {"consecutive_misses": 1}
        second = miss_updates(
            replace(proven, consecutive_misses=1), now=NOW, interval_seconds=900, settings=s
        )
        assert second == {"consecutive_misses": 2}
        third = miss_updates(
            replace(proven, consecutive_misses=2), now=NOW, interval_seconds=900, settings=s
        )
        assert third == {
            "consecutive_misses": 3,
            "quarantine_level": 1,
            "quarantined_until": NOW + timedelta(seconds=3600),
        }

    def test_thresholds_follow_settings(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory(max_consecutive_misses=5, newcomer_max_misses=2)
        assert "quarantined_until" not in miss_updates(
            M(), now=NOW, interval_seconds=900, settings=s
        )
        assert "quarantined_until" in miss_updates(
            M(consecutive_misses=1), now=NOW, interval_seconds=900, settings=s
        )
        assert "quarantined_until" not in miss_updates(
            M(publish_count=1, consecutive_misses=3), now=NOW, interval_seconds=900, settings=s
        )
        assert "quarantined_until" in miss_updates(
            M(publish_count=1, consecutive_misses=4), now=NOW, interval_seconds=900, settings=s
        )

    def test_miss_updates_quarantine_doubles_and_caps(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory()
        durations = [quarantine_seconds(level, 900, s) for level in range(1, 12)]
        assert durations == [
            3600,
            7200,
            14400,
            28800,
            57600,
            115200,
            230400,
            460800,
            604800,  # 921600 capped at QUARANTINE_MAX_SECONDS
            604800,
            604800,
        ]
        # a longer queue interval raises the base: max(BASE, interval) * 2**(level-1)
        assert quarantine_seconds(1, 7200, s) == 7200
        assert quarantine_seconds(3, 7200, s) == 28800
        assert quarantine_seconds(10, 86400, s) == 604800
        # absurd levels cannot overflow or hang
        assert quarantine_seconds(10**6, 900, s) == 604800
        with pytest.raises(ValueError, match="1-based"):
            quarantine_seconds(0, 900, s)

    def test_released_member_that_misses_again_is_quarantined_again_with_double(
        self, settings_factory: SettingsFactory
    ) -> None:
        """§1.3: misses are not reset by release, so the next miss re-quarantines at once."""
        s = settings_factory()
        released = M(
            publish_count=2,
            consecutive_misses=3,
            quarantine_level=1,
            quarantined_until=NOW - timedelta(seconds=1),
        )
        updates = miss_updates(released, now=NOW, interval_seconds=900, settings=s)
        assert updates["consecutive_misses"] == 4
        assert updates["quarantine_level"] == 2
        assert updates["quarantined_until"] == NOW + timedelta(seconds=7200)

    def test_miss_updates_only_touches_expected_columns_and_is_pure(
        self, settings_factory: SettingsFactory
    ) -> None:
        member = M(publish_count=1, consecutive_misses=2, quarantine_level=1)
        before = replace(member)
        result = miss_updates(member, now=NOW, interval_seconds=900, settings=settings_factory())
        assert member == before  # the input is never mutated
        assert set(result) == {"consecutive_misses", "quarantine_level", "quarantined_until"}


class TestPublishSuccess:
    def test_publish_success_resets(self) -> None:
        member = M(
            publish_count=3,
            consecutive_misses=2,
            quarantine_level=2,
            quarantined_until=NOW + timedelta(hours=1),
        )
        assert publish_success_updates(member, now=NOW) == {
            "consecutive_misses": 0,
            "publish_count": 4,
            "quarantine_level": 1,
            "quarantined_until": None,
            "last_worked_at": NOW,
        }

    def test_level_floors_at_zero_and_first_publish_makes_a_proven_member(self) -> None:
        updates = publish_success_updates(M(), now=NOW)
        assert updates["publish_count"] == 1
        assert updates["quarantine_level"] == 0
        assert updates["consecutive_misses"] == 0

    def test_publish_makes_member_reliable(self) -> None:
        member = M(consecutive_misses=3, quarantine_level=1, quarantined_until=NOW + timedelta(1))
        after = replace(member, **publish_success_updates(member, now=NOW))
        assert is_reliable(after, agent_disabled=False, now=NOW)
        assert after.quarantine_level == 0


class TestRejoinAndClamp:
    def test_rejoin_allowed_at(self, settings_factory: SettingsFactory) -> None:
        left = datetime(2026, 9, 29, 11, 0, tzinfo=UTC)
        assert rejoin_allowed_at(left, settings_factory()) == left + timedelta(seconds=900)
        assert rejoin_allowed_at(left, settings_factory(rejoin_cooldown_seconds=0)) == left

    def test_rejoin_allowed_at_accepts_naive_as_utc(
        self, settings_factory: SettingsFactory
    ) -> None:
        naive = datetime(2026, 9, 29, 11, 0)  # naive read-back from a driver
        assert rejoin_allowed_at(naive, settings_factory()).tzinfo is UTC

    @pytest.mark.parametrize(
        ("vote", "expected"),
        [(None, None), (30, 300), (299, 300), (300, 300), (900, 900), (3600, 3600), (86400, 3600)],
    )
    def test_clamp_requested_interval(
        self, settings_factory: SettingsFactory, vote: int | None, expected: int | None
    ) -> None:
        assert clamp_requested_interval(vote, settings_factory()) == expected


# --- §2 effective params ---------------------------------------------------------------------


class TestEffectiveParams:
    def test_effective_params_median_clamp_and_lease(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory()
        # attacker squats with 86400: one vote among honest defaults -> median 900, lease 300
        assert effective_params([86400, None, None], s) == (900, 300)
        assert effective_params([86400, 900, 900], s) == (900, 300)
        # ...and a squatter voting the minimum cannot drag it down either
        assert effective_params([30, 900, 900], s) == (900, 300)
        # lower median for an even number of votes
        assert effective_params([400, 500, 600, 700], s) == (500, 166)
        # a lone member decides, but only within the floors/ceilings
        assert effective_params([30], s) == (300, 100)
        assert effective_params([86400], s) == (3600, 600)
        assert effective_params([None], s) == (900, 300)
        # a Sybil *majority* moves it, but never past the bounds
        assert effective_params([86400, 86400, 900], s) == (3600, 600)
        assert effective_params([30, 30, 900], s) == (300, 100)

    def test_lease_derivation_is_floored_capped_and_never_above_interval(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory()
        assert effective_params([300], s) == (300, 100)
        assert effective_params([3600], s) == (3600, 600)  # 1200 capped at MAX_LEASE
        tight = settings_factory(
            queue_min_interval_seconds=30,
            default_check_interval_seconds=60,
            queue_max_interval_seconds=86400,
            queue_min_lease_seconds=10,
            queue_max_lease_seconds=600,
        )
        assert effective_params([30], tight) == (30, 10)
        assert effective_params([45], tight) == (45, 15)
        for interval in range(30, 4000, 7):
            got_interval, lease = effective_params([interval], tight)
            assert 30 <= got_interval <= 3600 or got_interval == interval
            assert 10 <= lease <= got_interval  # the DB CHECK always holds

    def test_no_argument_lets_a_caller_set_the_lease(self) -> None:
        """BL-2: nobody sets the lease; the function has no lease input."""
        assert list(inspect.signature(effective_params).parameters) == ["votes", "settings"]

    def test_empty_votes_fall_back_to_the_default(self, settings_factory: SettingsFactory) -> None:
        assert effective_params([], settings_factory()) == (900, 300)

    def test_order_of_votes_is_irrelevant(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory()
        votes: list[int | None] = [300, 3600, None, 600, 1800]
        expected = effective_params(votes, s)
        rng = random.Random(7)  # noqa: S311  # deterministic test data
        for _ in range(20):
            rng.shuffle(votes)
            assert effective_params(votes, s) == expected

    def test_freshness_seconds(self, settings_factory: SettingsFactory) -> None:
        assert freshness_seconds(900, 300, settings_factory()) == 2100
        assert freshness_seconds(900, 300, settings_factory(status_freshness_intervals=3)) == 3000


# --- §3.3 corroboration ----------------------------------------------------------------------


def _u(uid: str = "u", **kw: object) -> U:
    return U(id=uid, **kw)  # type: ignore[arg-type]


CORROBORATION_CASES = {
    "identical": ({}, {}, True),
    "different_agents_irrelevant_here": ({"agent_id": "a"}, {"agent_id": "b"}, True),
    "currency_differs": ({}, {"currency": "EUR"}, False),
    "in_stock_differs": ({}, {"in_stock": False}, False),
    "price_exactly_2pct_of_smaller": ({"price_minor": 10000}, {"price_minor": 10200}, True),
    "price_just_over_2pct": ({"price_minor": 10000}, {"price_minor": 10201}, False),
    "price_within_2pct_reversed": ({"price_minor": 10200}, {"price_minor": 10000}, True),
    "small_price_absolute_floor_1": ({"price_minor": 50}, {"price_minor": 51}, True),
    "small_price_diff_2": ({"price_minor": 50}, {"price_minor": 52}, False),
    "zero_and_one": ({"price_minor": 0}, {"price_minor": 1}, True),
    "zero_and_two": ({"price_minor": 0}, {"price_minor": 2}, False),
    "one_price_missing": ({"price_minor": None, "currency": None}, {}, False),
    "both_prices_missing": (
        {"price_minor": None, "currency": None},
        {"price_minor": None, "currency": None},
        True,
    ),
    "promo_same_case_insensitive": ({"promo_code": "SAVE10"}, {"promo_code": "save10"}, True),
    "promo_both_none": ({"promo_code": None}, {"promo_code": None}, True),
    "promo_one_none": ({"promo_code": "SAVE10"}, {"promo_code": None}, False),
    "promo_different": ({"promo_code": "SAVE10"}, {"promo_code": "SAVE20"}, False),
}


class TestCorroborates:
    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        list(CORROBORATION_CASES.values()),
        ids=list(CORROBORATION_CASES.keys()),
    )
    def test_agreement_table(
        self,
        settings_factory: SettingsFactory,
        left: dict[str, object],
        right: dict[str, object],
        expected: bool,
    ) -> None:
        a, b = _u("a", **left), _u("b", **right)
        s = settings_factory()
        assert corroborates(a, b, s) is expected
        assert corroborates(b, a, s) is expected  # symmetric

    def test_tolerance_follows_settings(self, settings_factory: SettingsFactory) -> None:
        a, b = _u(price_minor=10000), _u(price_minor=10500)
        assert not corroborates(a, b, settings_factory())
        assert corroborates(a, b, settings_factory(corroboration_tolerance_pct=5))
        assert not corroborates(
            a, _u(price_minor=10002), settings_factory(corroboration_tolerance_pct=0)
        )
        assert corroborates(
            a, _u(price_minor=10001), settings_factory(corroboration_tolerance_pct=0)
        )

    def test_random_pairs_are_symmetric(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory()
        rng = random.Random(11)  # noqa: S311  # deterministic test data
        for _ in range(500):
            a = _u(price_minor=rng.randint(0, 300), in_stock=rng.random() < 0.9)
            b = _u(price_minor=rng.randint(0, 300), in_stock=rng.random() < 0.9)
            assert corroborates(a, b, s) is corroborates(b, a, s)


# --- §3.4 recheck ------------------------------------------------------------------------------


class TestRecheck:
    @pytest.mark.parametrize(("interval", "delay"), [(900, 120), (3600, 120), (120, 120), (60, 60)])
    def test_recheck_due_at(
        self, settings_factory: SettingsFactory, interval: int, delay: int
    ) -> None:
        assert recheck_due_at(NOW, interval, settings_factory()) == NOW + timedelta(seconds=delay)


# --- §3.5 dispute threshold ----------------------------------------------------------------


class TestDisputeThreshold:
    @pytest.mark.parametrize(
        ("eligible", "expected"),
        [(1, 1), (2, 2), (4, 2), (8, 2), (40, 10), (1000, 250)],
        ids=lambda v: f"E={v}" if isinstance(v, int) and v >= 1 else None,
    )
    def test_dispute_threshold_table(
        self, settings_factory: SettingsFactory, eligible: int, expected: int
    ) -> None:
        assert dispute_threshold(eligible, settings_factory()) == expected

    @pytest.mark.parametrize(
        ("eligible", "expected"),
        [(0, 1), (3, 2), (9, 3), (10, 3), (12, 3), (13, 4), (100, 25)],
    )
    def test_rounding_and_edges(
        self, settings_factory: SettingsFactory, eligible: int, expected: int
    ) -> None:
        assert dispute_threshold(eligible, settings_factory()) == expected

    def test_negative_input_is_treated_as_zero(self, settings_factory: SettingsFactory) -> None:
        assert dispute_threshold(-5, settings_factory()) == 1

    def test_two_sybils_never_dispute_a_large_queue(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory()
        for eligible in range(9, 500):
            assert dispute_threshold(eligible, s) > 2

    def test_follows_settings(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory(flag_dispute_min_flags=5, flag_dispute_fraction_pct=50)
        assert dispute_threshold(4, s) == 4  # capped by the number of eligible flaggers
        assert dispute_threshold(20, s) == 10


# --- §3.6 goal evaluation ----------------------------------------------------------------------

PRICE_GOAL = G(GoalType.PRICE_AT_OR_BELOW, 5000, "USD")
FRESHNESS = 2100


def _eval(
    goal: G | None, updates: list[U], reader: str = "reader", freshness: int = FRESHNESS
) -> GoalEvaluation:
    return evaluate_goal(
        goal, updates, reader_agent_id=reader, now=NOW, freshness_seconds=freshness
    )


def _cheap(uid: str = "u1", **kw: object) -> U:
    """An undisputed, fresh, in-stock update below the price target by another agent."""
    return U(id=uid, price_minor=4000, **kw)  # type: ignore[arg-type]


GOAL_MATRIX = {
    "no_updates": (PRICE_GOAL, [], None, GoalStatus.NO_STATUS, None),
    "non_member": (None, [_cheap()], None, GoalStatus.NOT_A_MEMBER, None),
    "watch_only": (G(GoalType.WATCH_ONLY), [_cheap()], None, GoalStatus.WATCH_ONLY, None),
    "disputed_never_met": (
        PRICE_GOAL,
        [_cheap(verification=Verification.CORROBORATED, disputed_at=NOW)],
        None,
        GoalStatus.DISPUTED,
        "u1",
    ),
    "disputed_own_claim": (
        PRICE_GOAL,
        [_cheap(agent_id="reader", disputed_at=NOW)],
        None,
        GoalStatus.DISPUTED,
        "u1",
    ),
    "stale": (
        PRICE_GOAL,
        [_cheap(observed_at=NOW - timedelta(seconds=FRESHNESS + 1))],
        None,
        GoalStatus.STALE,
        None,
    ),
    "fresh_boundary_inclusive": (
        PRICE_GOAL,
        [_cheap(agent_id="reader", observed_at=NOW - timedelta(seconds=FRESHNESS))],
        True,
        GoalStatus.MET,
        "u1",
    ),
    "out_of_stock_is_false": (
        PRICE_GOAL,
        [_cheap(in_stock=False)],
        False,
        GoalStatus.OUT_OF_STOCK,
        "u1",
    ),
    "unverified_is_null": (PRICE_GOAL, [_cheap()], None, GoalStatus.UNVERIFIED, "u1"),
    "self_published_is_met": (PRICE_GOAL, [_cheap(agent_id="reader")], True, GoalStatus.MET, "u1"),
    "corroborated_is_met": (
        PRICE_GOAL,
        [_cheap(verification=Verification.CORROBORATED)],
        True,
        GoalStatus.MET,
        "u1",
    ),
    "currency_mismatch_is_null": (
        PRICE_GOAL,
        [_cheap(currency="EUR", verification=Verification.CORROBORATED)],
        None,
        GoalStatus.CURRENCY_MISMATCH,
        "u1",
    ),
    "price_less_update_is_null": (
        PRICE_GOAL,
        [U(id="u1", price_minor=None, currency=None, verification=Verification.CORROBORATED)],
        None,
        GoalStatus.CURRENCY_MISMATCH,
        "u1",
    ),
    "price_above_target_is_false": (
        PRICE_GOAL,
        [U(id="u1", price_minor=5001, verification=Verification.CORROBORATED)],
        False,
        GoalStatus.NOT_MET,
        "u1",
    ),
    "price_equal_target_is_met": (
        PRICE_GOAL,
        [U(id="u1", price_minor=5000, verification=Verification.CORROBORATED)],
        True,
        GoalStatus.MET,
        "u1",
    ),
    "price_zero_needs_corroboration": (
        PRICE_GOAL,
        [U(id="u1", price_minor=0)],
        None,
        GoalStatus.UNVERIFIED,
        "u1",
    ),
    "price_goal_without_target": (
        G(GoalType.PRICE_AT_OR_BELOW),
        [_cheap(verification=Verification.CORROBORATED)],
        None,
        GoalStatus.CURRENCY_MISMATCH,
        "u1",
    ),
    "promo_goal_no_promo": (
        G(GoalType.ANY_PROMO),
        [_cheap(verification=Verification.CORROBORATED)],
        False,
        GoalStatus.NOT_MET,
        "u1",
    ),
    "promo_goal_out_of_stock": (
        G(GoalType.ANY_PROMO),
        [_cheap(promo_code="X", in_stock=False)],
        False,
        GoalStatus.OUT_OF_STOCK,
        "u1",
    ),
    "promo_goal_unverified": (
        G(GoalType.ANY_PROMO),
        [_cheap(promo_code="SAVE")],
        None,
        GoalStatus.UNVERIFIED,
        "u1",
    ),
    "promo_goal_corroborated": (
        G(GoalType.ANY_PROMO),
        [_cheap(promo_code="SAVE", verification=Verification.CORROBORATED)],
        True,
        GoalStatus.MET,
        "u1",
    ),
    "in_stock_goal_out_of_stock": (
        G(GoalType.IN_STOCK),
        [_cheap(in_stock=False, verification=Verification.CORROBORATED)],
        False,
        GoalStatus.NOT_MET,
        "u1",
    ),
    "in_stock_goal_unverified": (
        G(GoalType.IN_STOCK),
        [_cheap()],
        None,
        GoalStatus.UNVERIFIED,
        "u1",
    ),
    "in_stock_goal_own": (
        G(GoalType.IN_STOCK),
        [_cheap(agent_id="reader")],
        True,
        GoalStatus.MET,
        "u1",
    ),
}


PRECEDENCE_CASES = [
    ("met", U(id="met", agent_id="reader", price_minor=100)),
    ("unverified", U(id="unv", price_minor=100)),
    ("not_met", U(id="nm", price_minor=9000)),
    ("out_of_stock", U(id="oos", price_minor=100, in_stock=False)),
    ("disputed", U(id="dis", price_minor=100, disputed_at=NOW)),
    ("currency_mismatch", U(id="cm", price_minor=100, currency="EUR")),
]


class TestEvaluateGoal:
    @pytest.mark.parametrize(
        ("goal", "updates", "reached", "status", "evidence"),
        list(GOAL_MATRIX.values()),
        ids=list(GOAL_MATRIX.keys()),
    )
    def test_evaluate_goal_matrix(
        self,
        goal: G | None,
        updates: list[U],
        reached: bool | None,
        status: GoalStatus,
        evidence: str | None,
    ) -> None:
        result = _eval(goal, updates)
        assert result == GoalEvaluation(reached, status, evidence)

    def test_reached_true_only_when_met(self) -> None:
        for goal, updates, reached, status, _ in GOAL_MATRIX.values():
            result = _eval(goal, updates)
            assert (result.reached is True) is (result.status is GoalStatus.MET)
            if result.status in {GoalStatus.NOT_MET, GoalStatus.OUT_OF_STOCK}:
                assert result.reached is False
            elif result.status is not GoalStatus.MET:
                assert result.reached is None
            assert (reached, status) == (result.reached, result.status)

    def test_cheaper_platform_not_hidden_by_latest_row(self) -> None:
        """BL-12: the latest row overall used to hide a cheaper, newer-per-platform quote."""
        updates = [
            U(id="a", platform="amazon", price_minor=6000, observed_at=NOW - timedelta(minutes=1)),
            U(
                id="b",
                platform="bestbuy",
                price_minor=4000,
                observed_at=NOW - timedelta(minutes=9),
                verification=Verification.CORROBORATED,
            ),
        ]
        assert _eval(PRICE_GOAL, updates) == GoalEvaluation(True, GoalStatus.MET, "b")

    def test_only_the_latest_update_per_platform_counts(self) -> None:
        older_cheap = U(
            id="old",
            price_minor=1000,
            observed_at=NOW - timedelta(minutes=30),
            verification=Verification.CORROBORATED,
        )
        newer_expensive = U(id="new", price_minor=9000, observed_at=NOW - timedelta(minutes=5))
        assert _eval(PRICE_GOAL, [older_cheap, newer_expensive]).status is GoalStatus.NOT_MET
        assert _eval(PRICE_GOAL, [newer_expensive, older_cheap]).status is GoalStatus.NOT_MET

    def test_stale_platform_is_ignored_when_another_is_fresh(self) -> None:
        stale_cheap = U(
            id="stale",
            platform="amazon",
            price_minor=1000,
            observed_at=NOW - timedelta(seconds=FRESHNESS + 60),
            verification=Verification.CORROBORATED,
        )
        fresh_pricey = U(id="fresh", platform="bestbuy", price_minor=9000)
        assert _eval(PRICE_GOAL, [stale_cheap, fresh_pricey]) == GoalEvaluation(
            False, GoalStatus.NOT_MET, "fresh"
        )

    def test_disputed_platform_does_not_block_a_good_one(self) -> None:
        disputed = _cheap("d", platform="amazon", disputed_at=NOW)
        good = _cheap("g", platform="bestbuy", verification=Verification.CORROBORATED)
        assert _eval(PRICE_GOAL, [disputed, good]) == GoalEvaluation(True, GoalStatus.MET, "g")

    def test_precedence_across_platforms(self) -> None:
        """met > unverified > not_met > out_of_stock > disputed > currency_mismatch."""
        for cut in range(len(PRECEDENCE_CASES)):
            chosen = PRECEDENCE_CASES[cut:]
            updates = [
                replace(update, platform=f"p{index}") for index, (_, update) in enumerate(chosen)
            ]
            result = _eval(PRICE_GOAL, list(reversed(updates)))  # input order is irrelevant
            assert result.status.value == chosen[0][0]
            assert result.evidence_status_id == chosen[0][1].id

    def test_tie_among_met_platforms_prefers_the_cheapest(self) -> None:
        updates = [
            U(id="p3", platform="a", price_minor=3000, verification=Verification.CORROBORATED),
            U(id="p1", platform="b", price_minor=1000, verification=Verification.CORROBORATED),
            U(id="p2", platform="c", price_minor=2000, verification=Verification.CORROBORATED),
        ]
        assert _eval(PRICE_GOAL, updates).evidence_status_id == "p1"

    def test_a_readers_own_observation_is_met_for_them_only(self) -> None:
        update = _cheap(agent_id="alice")
        assert _eval(PRICE_GOAL, [update], reader="alice").status is GoalStatus.MET
        assert _eval(PRICE_GOAL, [update], reader="bob").status is GoalStatus.UNVERIFIED
        assert _eval(PRICE_GOAL, [update], reader="bob").reached is None

    def test_naive_datetimes_are_read_as_utc(self) -> None:
        naive = _cheap(
            agent_id="reader", observed_at=(NOW - timedelta(minutes=1)).replace(tzinfo=None)
        )
        assert _eval(PRICE_GOAL, [naive]).status is GoalStatus.MET

    def test_latest_by_platform_orders_and_dedupes(self) -> None:
        updates = [
            U(id="a1", platform="b", observed_at=NOW - timedelta(minutes=3)),
            U(id="a2", platform="a", observed_at=NOW - timedelta(minutes=9)),
            U(id="a3", platform="b", observed_at=NOW - timedelta(minutes=1)),
        ]
        assert [u.id for u in latest_by_platform(updates)] == ["a2", "a3"]
        same_time = [U(id="x", observed_at=NOW), U(id="y", observed_at=NOW)]
        assert [u.id for u in latest_by_platform(same_time)] == ["y"]  # ties broken by id


# --- purity -----------------------------------------------------------------------------------


def test_policy_module_is_pure() -> None:
    """No clock reads and no I/O in `policy.py` (§10): callers pass `now`."""
    source = inspect.getsource(policy)
    for forbidden in (
        "utcnow(",
        "datetime.now",
        "time.time",
        "monotonic(",
        "open(",
        "requests",
        "await ",
    ):
        assert forbidden not in source, forbidden
