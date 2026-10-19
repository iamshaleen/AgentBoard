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
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings
from agentboard.models import (
    Agent,
    ConsensusDecidedBy,
    ConsensusState,
    GoalStatus,
    GoalType,
    Membership,
    User,
    Verification,
)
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
    user_id: str = "publisher"
    price_minor: int | None = 1999
    currency: str | None = "USD"
    in_stock: bool = True
    promo_code: str | None = None
    observed_at: datetime = NOW - timedelta(minutes=5)
    verification: Verification = Verification.UNVERIFIED
    disputed_at: datetime | None = None
    consensus_validators: int = 0
    consensus_required: int = 0
    consensus_agree: int = 0
    consensus_reject: int = 0
    consensus_decided_by: ConsensusDecidedBy | None = None
    consensus_root_status_id: str | None = None
    consensus_decided_at: datetime | None = None
    consensus_attempt: int = 1
    consensus_closed_at: datetime | None = None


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
        assert (
            is_eligible(
                member, agent_disabled=disabled, now=NOW, verified_only=False, user_verified=False
            )
            is expected
        )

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
        assert (
            is_reliable(
                member, agent_disabled=disabled, now=NOW, verified_only=False, user_verified=False
            )
            is expected
        )

    @pytest.mark.parametrize("verified_only", [False, True])
    async def test_sql_filters_mirror_python_predicates(
        self, db_session: AsyncSession, verified_only: bool
    ) -> None:
        """Also SL-8: with `verified_only` an unverified holder is neither eligible nor reliable
        (`test_eligible_filter_python_sql_parity_with_verification`)."""
        queue = await make_queue(db_session)
        rows: list[tuple[Membership, bool, bool]] = []
        for active in (True, False):
            for disabled in (False, True):
                for until in (None, NOW - timedelta(seconds=1), NOW, NOW + timedelta(seconds=1)):
                    for publish_count, misses in ((0, 0), (2, 0), (2, 1)):
                        for verified in (True, False):
                            agent = await make_agent(db_session, disabled=disabled)
                            user = await db_session.get(User, agent.user_id)
                            assert user is not None
                            user.email_verified_at = NOW if verified else None
                            member = await make_membership(
                                db_session,
                                queue=queue,
                                agent=agent,
                                active=active,
                                quarantined_until=until,
                                publish_count=publish_count,
                                consecutive_misses=misses,
                            )
                            rows.append((member, disabled, verified))
        await db_session.flush()
        assert len(rows) == 96

        joined = select(Membership.id).join(Agent, Agent.id == Membership.agent_id)
        eligible_ids = set(
            (
                await db_session.execute(
                    joined.where(eligible_filter(NOW, verified_only=verified_only))
                )
            ).scalars()
        )
        reliable_ids = set(
            (
                await db_session.execute(
                    joined.where(reliable_filter(NOW, verified_only=verified_only))
                )
            ).scalars()
        )
        for member, disabled, verified in rows:
            kwargs: dict[str, Any] = {
                "agent_disabled": disabled,
                "now": NOW,
                "verified_only": verified_only,
                "user_verified": verified,
            }
            assert (member.id in eligible_ids) is is_eligible(member, **kwargs)
            assert (member.id in reliable_ids) is is_reliable(member, **kwargs)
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
        assert is_reliable(
            after, agent_disabled=False, now=NOW, verified_only=True, user_verified=True
        )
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
    "different_agents_irrelevant_here": ({"user_id": "a"}, {"user_id": "b"}, True),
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
POLICY_SETTINGS = Settings(_env_file=None, corroboration_tolerance_pct=2)


def _eval(
    goal: G | None, updates: list[U], reader: str = "reader", freshness: int = FRESHNESS
) -> GoalEvaluation:
    return evaluate_goal(
        goal,
        updates,
        reader_user_id=reader,
        now=NOW,
        freshness_seconds=freshness,
        settings=POLICY_SETTINGS,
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
        [_cheap(user_id="reader", disputed_at=NOW)],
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
        [_cheap(user_id="reader", observed_at=NOW - timedelta(seconds=FRESHNESS))],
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
    "self_published_is_met": (PRICE_GOAL, [_cheap(user_id="reader")], True, GoalStatus.MET, "u1"),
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
        [_cheap(user_id="reader")],
        True,
        GoalStatus.MET,
        "u1",
    ),
}


PRECEDENCE_CASES = [
    ("met", U(id="met", user_id="reader", price_minor=100)),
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
        update = _cheap(user_id="alice")
        assert _eval(PRICE_GOAL, [update], reader="alice").status is GoalStatus.MET
        assert _eval(PRICE_GOAL, [update], reader="bob").status is GoalStatus.UNVERIFIED
        assert _eval(PRICE_GOAL, [update], reader="bob").reached is None

    def test_naive_datetimes_are_read_as_utc(self) -> None:
        naive = _cheap(
            user_id="reader", observed_at=(NOW - timedelta(minutes=1)).replace(tzinfo=None)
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


# --- consensus (DESIGN_ADDENDUM §18.3.3-§18.3.7) ------------------------------------------


def _pct(pct: int, min_agree: int = 2) -> Settings:
    return Settings(_env_file=None, consensus_quorum_pct=pct, consensus_min_agree=min_agree)


class TestConsensusRequired:
    @pytest.mark.parametrize("min_agree", [1, 2])
    @pytest.mark.parametrize("pct", [1, 50, 67, 100])
    @pytest.mark.parametrize("validators", range(13))
    def test_required_is_the_strict_majority_ceiling_and_floor(
        self, validators: int, pct: int, min_agree: int
    ) -> None:
        expected = (
            0
            if validators == 0
            else max(min_agree, validators // 2 + 1, -(-validators * pct // 100))
        )
        assert policy.consensus_required(validators, _pct(pct, min_agree)) == expected

    @pytest.mark.parametrize(
        ("validators", "pct", "required"),
        [
            *[(1, 50, 2), (2, 50, 2), (3, 50, 2), (4, 50, 3), (9, 50, 5), (10, 50, 6)],
            *[(2, 67, 2), (4, 67, 3), (9, 67, 7), (10, 67, 7), (0, 50, 0)],
        ],
    )
    def test_the_18_3_3_table(self, validators: int, pct: int, required: int) -> None:
        assert policy.consensus_required(validators, _pct(pct)) == required

    def test_a_tie_does_not_agree_any_more(self) -> None:
        assert policy.consensus_required(4, _pct(50)) == 3  # was 2 under "a tie agrees"
        assert policy.consensus_required(2, _pct(50)) == 2

    def test_the_floor_only_changes_a_lone_validator(self) -> None:
        assert policy.consensus_required(1, _pct(50, 2)) == 2  # unreachable: v = 1
        assert policy.consensus_required(1, _pct(50, 1)) == 1
        for validators in range(2, 13):
            assert policy.consensus_required(validators, _pct(50, 2)) == (
                policy.consensus_required(validators, _pct(50, 1))
            )

    def test_majority(self) -> None:
        assert [policy.consensus_majority(v) for v in range(1, 7)] == [1, 2, 2, 3, 3, 4]


class TestConsensusOutcome:
    @pytest.mark.parametrize(
        ("agree", "reject", "validators", "required", "outcome"),
        [
            (0, 0, 4, 3, None),
            (1, 1, 4, 3, None),
            (3, 0, 4, 3, Verification.CORROBORATED),
            (2, 2, 4, 3, Verification.DEBATED),  # every seat voted, an even split
            (1, 3, 4, 3, Verification.REJECTED),
            (0, 3, 4, 3, Verification.REJECTED),
            (1, 2, 4, 3, None),
            (1, 1, 2, 2, Verification.DEBATED),
            (2, 0, 2, 2, Verification.CORROBORATED),
            (0, 2, 2, 2, Verification.REJECTED),
            (1, 0, 2, 2, None),
            (1, 0, 1, 2, None),  # a lone validator never corroborates (min agree 2)
            (0, 1, 1, 2, Verification.REJECTED),  # ... but can reject
            (1, 0, 1, 1, Verification.CORROBORATED),  # min agree 1
            (4, 4, 9, 5, None),  # odd v is never debated
            (3, 5, 9, 5, Verification.REJECTED),
            (2, 2, 6, 4, None),  # not every seat voted yet
            (3, 3, 6, 4, Verification.DEBATED),
            (0, 0, 0, 0, None),
        ],
    )
    def test_table(
        self, agree: int, reject: int, validators: int, required: int, outcome: Verification | None
    ) -> None:
        assert policy.consensus_outcome(agree, reject, validators, required) == outcome

    @pytest.mark.parametrize(
        ("agree", "reject", "validators", "required", "outcome"),
        [
            (1, 1, 2, 2, Verification.DEBATED),
            (1, 0, 2, 2, Verification.DEBATED),  # half agreed, the other seat stayed silent
            (0, 0, 2, 2, None),
            (0, 1, 2, 2, None),
            (2, 1, 4, 3, Verification.DEBATED),  # 2 agree, 1 reject, 1 silent
            (2, 0, 4, 3, Verification.DEBATED),
            (1, 2, 4, 3, None),
            (1, 3, 4, 3, Verification.REJECTED),
            (3, 0, 4, 3, Verification.CORROBORATED),
            (4, 0, 9, 5, None),  # odd v never debates at the default quorum
            (2, 0, 3, 3, Verification.DEBATED),  # PCT 100: half or more agreed, no quorum
            (1, 0, 1, 2, None),
            (0, 0, 0, 0, None),
        ],
    )
    def test_at_end_table(
        self, agree: int, reject: int, validators: int, required: int, outcome: Verification | None
    ) -> None:
        assert policy.consensus_outcome_at_end(agree, reject, validators, required) == outcome

    def test_odd_v_is_never_debated_at_the_default_quorum(self) -> None:
        for validators in (1, 3, 5, 7, 9):
            required = policy.consensus_required(validators, _pct(50))
            for agree in range(validators + 1):
                for reject in range(validators + 1 - agree):
                    assert (
                        policy.consensus_outcome(agree, reject, validators, required)
                        != Verification.DEBATED
                    )
                    assert (
                        policy.consensus_outcome_at_end(agree, reject, validators, required)
                        != Verification.DEBATED
                    )

    def test_reject_needs_a_strict_majority(self) -> None:
        for validators in range(1, 11):
            required = policy.consensus_required(validators, _pct(50))
            majority = validators // 2 + 1
            assert policy.consensus_outcome(0, majority - 1, validators, required) is None
            assert (
                policy.consensus_outcome(0, majority, validators, required) == Verification.REJECTED
            )


def _min_further_votes(agree: int, reject: int, validators: int, required: int) -> int | None:
    """Brute force: the fewest further votes (each agree or reject) after which
    `consensus_outcome` is decided, or `None` when no sequence of the remaining seats decides."""
    frontier = {(agree, reject)}
    for votes in range(1, validators - agree - reject + 1):
        frontier = {
            (a + da, r + dr)
            for a, r in frontier
            for da, dr in ((1, 0), (0, 1))
            if a + r < validators
        }
        if any(
            policy.consensus_outcome(a, r, validators, required) is not None for a, r in frontier
        ):
            return votes
    return None


class TestVerificationBatchSize:
    """T-235 (ADDENDUM §20): `k` = the fewest further votes that can decide the claim."""

    @pytest.mark.parametrize(
        ("agree", "reject", "validators", "required", "k"),
        [
            (0, 0, 3, 2, 2),  # the smoke profile: v=3, required=2, majority=2
            (0, 0, 10, 6, 6),  # the defaults: K=10
            (0, 0, 2, 2, 2),
            (0, 0, 1, 2, 1),  # a lone validator: required unreachable, a reject decides
            (1, 1, 3, 2, 1),  # after a split the next batch is one turn
            (1, 0, 3, 2, 1),
            (0, 1, 3, 2, 1),
            (2, 0, 4, 3, 1),
            (0, 0, 4, 3, 3),
            (1, 1, 4, 3, 2),  # corroborate needs 2 more agrees, reject needs 2 more rejects
            (0, 0, 0, 0, 1),  # never 0
        ],
    )
    def test_table(self, agree: int, reject: int, validators: int, required: int, k: int) -> None:
        assert policy.verification_batch_size(agree, reject, validators, required) == k

    def test_never_zero_and_equal_to_the_brute_force_minimum(self) -> None:
        for validators in range(1, 11):
            required = policy.consensus_required(validators, _pct(50))
            for agree in range(validators + 1):
                for reject in range(validators + 1 - agree):
                    if policy.consensus_outcome(agree, reject, validators, required) is not None:
                        continue  # already decided: no round
                    if agree + reject == validators:
                        continue  # every seat voted: nobody is left to ask
                    k = policy.verification_batch_size(agree, reject, validators, required)
                    assert k >= 1
                    brute = _min_further_votes(agree, reject, validators, required)
                    assert brute is not None
                    # no outcome is reachable with fewer than `k` votes, and `k` votes can decide
                    # (the batch is never larger than the minimum, so it asks no extra validator)
                    assert k == brute, (agree, reject, validators, required)


class TestValidatorOffset:
    def test_deterministic_sixteen_hex_characters(self) -> None:
        offset = policy.validator_offset("claim-1")
        assert offset == policy.validator_offset("claim-1")
        assert len(offset) == 16
        assert all(ch in "0123456789abcdef" for ch in offset)
        assert offset != policy.validator_offset("claim-2")


class TestConsensusState:
    W = 7200

    def _state(self, **fields: object) -> ConsensusState:
        claim = U("c", consensus_validators=3, **fields)  # type: ignore[arg-type]
        return policy.consensus_state(claim, now=NOW, window_seconds=self.W)

    def test_table(self) -> None:
        assert self._state() == ConsensusState.PENDING
        assert self._state(verification=Verification.CORROBORATED) == ConsensusState.CORROBORATED
        assert self._state(verification=Verification.REJECTED) == ConsensusState.REJECTED
        assert self._state(verification=Verification.DEBATED) == ConsensusState.DEBATED
        old = NOW - timedelta(seconds=self.W + 1)  # debated at any age, even disputed
        assert self._state(verification=Verification.DEBATED, observed_at=old) == (
            ConsensusState.DEBATED
        )
        assert self._state(verification=Verification.DEBATED, disputed_at=NOW) == (
            ConsensusState.DEBATED
        )
        assert self._state(disputed_at=NOW) == ConsensusState.EXPIRED
        assert self._state(observed_at=NOW - timedelta(seconds=self.W + 1)) == (
            ConsensusState.EXPIRED
        )
        assert self._state(observed_at=NOW - timedelta(seconds=self.W)) == ConsensusState.PENDING

    def test_no_validators_beats_expired(self) -> None:
        claim = U("c", consensus_validators=0, disputed_at=NOW)
        assert policy.consensus_state(claim, now=NOW, window_seconds=self.W) == (
            ConsensusState.NO_VALIDATORS
        )

    def test_decided_states_do_not_expire(self) -> None:
        old = NOW - timedelta(days=2)
        claim = U("c", consensus_validators=2, verification=Verification.CORROBORATED)
        claim.observed_at = old
        assert policy.consensus_state(claim, now=NOW, window_seconds=self.W) == (
            ConsensusState.CORROBORATED
        )


class TestConsensusRechecking:
    W = 7200

    def _go(self, **fields: object) -> bool:
        claim = U("c", consensus_validators=2, verification=Verification.DEBATED, **fields)  # type: ignore[arg-type]
        return policy.consensus_rechecking(claim, now=NOW, window_seconds=self.W)

    def test_table(self) -> None:
        assert self._go()
        assert not self._go(consensus_closed_at=NOW)
        assert not self._go(disputed_at=NOW)
        assert not self._go(observed_at=NOW - timedelta(seconds=self.W + 1))
        assert self._go(observed_at=NOW - timedelta(seconds=self.W))
        unverified = U("c", consensus_validators=2)
        assert not policy.consensus_rechecking(unverified, now=NOW, window_seconds=self.W)


class TestRoundContinues:
    def _go(self, claim: U, *, f: int = 2100, w: int = 7200) -> bool:
        return policy.round_continues(claim, now=NOW, freshness_seconds=f, window_seconds=w)

    def test_open_claim_continues(self) -> None:
        assert self._go(U("c", consensus_validators=2))

    def test_each_condition_stops_it(self) -> None:
        assert not self._go(U("c", consensus_validators=0))
        assert not self._go(U("c", consensus_validators=2, disputed_at=NOW))
        assert not self._go(U("c", consensus_validators=2, verification=Verification.CORROBORATED))
        assert not self._go(U("c", consensus_validators=2, verification=Verification.REJECTED))
        assert not self._go(U("c", consensus_validators=2, consensus_closed_at=NOW))

    def test_a_debated_claim_with_an_open_attempt_continues(self) -> None:
        assert self._go(U("c", consensus_validators=2, verification=Verification.DEBATED))
        assert not self._go(
            U(
                "c",
                consensus_validators=2,
                verification=Verification.DEBATED,
                consensus_closed_at=NOW,
            )
        )

    def test_stops_after_min_of_f_and_w(self) -> None:
        at_edge = U("c", consensus_validators=2, observed_at=NOW - timedelta(seconds=2100))
        assert self._go(at_edge)
        assert not self._go(
            U("c", consensus_validators=2, observed_at=NOW - timedelta(seconds=2101))
        )
        # W smaller than F: W wins
        assert not self._go(
            U("c", consensus_validators=2, observed_at=NOW - timedelta(seconds=101)),
            f=2100,
            w=100,
        )


class TestCanInherit:
    S = Settings(_env_file=None)

    def _case(self, **overrides: object) -> bool:
        new = U("new", user_id="d", observed_at=NOW)
        prev = U(
            "prev",
            user_id="b",
            verification=Verification.CORROBORATED,
            observed_at=NOW - timedelta(minutes=10),
            consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
            consensus_root_status_id="root",
        )
        root = U("root", user_id="a", observed_at=NOW - timedelta(minutes=15))
        for key, value in overrides.items():
            owner, field = key.split("__")
            setattr({"new": new, "prev": prev, "root": root}[owner], field, value)
        return policy.can_inherit(
            new,
            prev,
            None if overrides.get("root__gone") else root,
            window_seconds=7200,
            settings=self.S,
        )

    def test_allowed(self) -> None:
        assert self._case()

    @pytest.mark.parametrize(
        "overrides",
        [
            {"prev__user_id": "d"},  # same user
            {"prev__verification": Verification.UNVERIFIED},
            {"prev__verification": Verification.REJECTED},
            {"prev__disputed_at": NOW},  # prev disputed
            {"root__disputed_at": NOW},  # root disputed (B5)
            {"root__observed_at": NOW - timedelta(seconds=7201)},  # root beyond W
            {"root__gone": True},  # root pruned
            {"prev__price_minor": 99999},  # newer conflicting value
            {"prev__in_stock": False},
        ],
    )
    def test_blocked(self, overrides: dict[str, object]) -> None:
        assert not self._case(**overrides)

    def test_can_inherit_requires_agreement_with_root(self) -> None:
        # prev 98 % of root, new 96 % of root and within 2 % of prev: drift beyond the tolerance
        assert (
            self._case(root__price_minor=10000, prev__price_minor=9800, new__price_minor=9604)
            is False
        )
        # within prev and root
        assert self._case(root__price_minor=10000, prev__price_minor=9900, new__price_minor=9850)

    def test_a_debated_prev_is_never_inherited(self) -> None:
        assert not self._case(prev__verification=Verification.DEBATED)

    def test_root_exactly_w_old_is_allowed(self) -> None:
        assert self._case(root__observed_at=NOW - timedelta(seconds=7200))


class TestRestsOnDisputedRoot:
    def test_only_attestation_and_inheritance_with_a_disputed_root(self) -> None:
        def u(by: ConsensusDecidedBy | None, root: str | None = "r") -> U:
            return U("x", consensus_decided_by=by, consensus_root_status_id=root)

        assert policy.rests_on_disputed_root(u(ConsensusDecidedBy.ATTESTATION), {"r"})
        assert policy.rests_on_disputed_root(u(ConsensusDecidedBy.INHERITANCE), {"r"})
        assert not policy.rests_on_disputed_root(u(ConsensusDecidedBy.QUORUM), {"r"})
        assert not policy.rests_on_disputed_root(u(None, None), {"r"})
        assert not policy.rests_on_disputed_root(u(ConsensusDecidedBy.ATTESTATION), set())


class TestGoalStatusRejected:
    """S1: `rejected` is unreachable through the services; it is tested here only."""

    GOAL = G(GoalType.PRICE_AT_OR_BELOW, 20000, "USD")

    def _eval(self, update: U, goal: G | None = None) -> GoalEvaluation:
        return evaluate_goal(
            goal or self.GOAL,
            [update],
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=3600,
            settings=POLICY_SETTINGS,
        )

    def test_a_rejected_candidate_met_update_is_rejected_and_null(self) -> None:
        result = self._eval(U("r", price_minor=19000, verification=Verification.REJECTED))
        assert (result.status, result.reached) == (GoalStatus.REJECTED, None)

    def test_debated_claim_is_never_met_for_another_reader(self) -> None:
        """§18.11.1: `debated` is `unverified` for goals; only the reader's own claim is `met`."""
        other = self._eval(U("d", price_minor=19000, verification=Verification.DEBATED))
        own = self._eval(
            U("d", price_minor=19000, user_id="reader", verification=Verification.DEBATED)
        )
        assert (other.status, other.reached) == (GoalStatus.UNVERIFIED, None)
        assert own.status == GoalStatus.MET

    def test_the_readers_own_rejected_claim_is_also_rejected(self) -> None:
        result = self._eval(
            U("r", price_minor=19000, user_id="reader", verification=Verification.REJECTED)
        )
        assert result.status == GoalStatus.REJECTED

    def test_out_of_stock_or_over_target_classifies_by_shortfall(self) -> None:
        oos = self._eval(
            U("r", price_minor=19000, in_stock=False, verification=Verification.REJECTED)
        )
        over = self._eval(U("r", price_minor=25000, verification=Verification.REJECTED))
        assert (oos.status, over.status) == (GoalStatus.OUT_OF_STOCK, GoalStatus.NOT_MET)

    def test_disputed_beats_rejected(self) -> None:
        result = self._eval(
            U("r", price_minor=19000, verification=Verification.REJECTED, disputed_at=NOW)
        )
        assert result.status == GoalStatus.DISPUTED

    def test_precedence_places_rejected_between_out_of_stock_and_disputed(self) -> None:
        rejected = U("r", platform="a", price_minor=19000, verification=Verification.REJECTED)
        oos = U("o", platform="b", in_stock=False)
        disputed = U("d", platform="c", disputed_at=NOW)
        assert self._eval_many([rejected, disputed]).status == GoalStatus.REJECTED
        assert self._eval_many([rejected, oos]).status == GoalStatus.OUT_OF_STOCK

    def _eval_many(self, updates: list[U]) -> GoalEvaluation:
        return evaluate_goal(
            self.GOAL,
            updates,
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=3600,
            settings=POLICY_SETTINGS,
        )

    def test_attestation_on_a_disputed_root_is_unverified_for_goals(self) -> None:
        update = U(
            "att",
            price_minor=19000,
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
            consensus_root_status_id="root",
        )
        ok = evaluate_goal(
            self.GOAL,
            [update],
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=3600,
            settings=POLICY_SETTINGS,
        )
        stale_root = evaluate_goal(
            self.GOAL,
            [update],
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=3600,
            settings=POLICY_SETTINGS,
            disputed_root_ids={"root"},
        )
        assert (ok.status, stale_root.status) == (GoalStatus.MET, GoalStatus.UNVERIFIED)
        own = replace(update, user_id="reader")
        assert (
            evaluate_goal(
                self.GOAL,
                [own],
                reader_user_id="reader",
                now=NOW,
                freshness_seconds=3600,
                settings=POLICY_SETTINGS,
                disputed_root_ids={"root"},
            ).status
            == GoalStatus.MET
        )


class TestAgreeingRun:
    """§18.13 (T-219, INV-12): an agreeing newer update keeps the evidence a reader's `met` rests
    on. Pure: rows are plain dataclasses; times are minutes before `NOW`."""

    @staticmethod
    def _row(uid: str, minutes: float, **kw: object) -> U:
        defaults: dict[str, object] = {"price_minor": 4000, "user_id": "foreign"}
        defaults.update(kw)
        return U(id=uid, observed_at=NOW - timedelta(minutes=minutes), **defaults)  # type: ignore[arg-type]

    def test_own_row_stands_under_a_newer_agreeing_foreign_claim(self) -> None:
        own = self._row("own", 6, user_id="reader")
        newest = self._row("v1", 3)
        result = _eval(PRICE_GOAL, [own, newest])
        assert (result.reached, result.status, result.evidence_status_id) == (
            True,
            GoalStatus.MET,
            "own",
        )

    def test_corroborated_row_stands_under_a_same_account_reconfirmation(self) -> None:
        corroborated = self._row("c", 6, user_id="p", verification=Verification.CORROBORATED)
        again = self._row("again", 3, user_id="p")
        result = _eval(PRICE_GOAL, [corroborated, again])
        assert (result.status, result.evidence_status_id) == (GoalStatus.MET, "c")

    def test_foreign_unconfirmed_rows_never_stand(self) -> None:
        older = self._row("old", 6, verification=Verification.DEBATED)
        mid = self._row("mid", 4)
        newest = self._row("new", 2, user_id="other")
        result = _eval(PRICE_GOAL, [older, mid, newest])
        assert (result.reached, result.status, result.evidence_status_id) == (
            None,
            GoalStatus.UNVERIFIED,
            "new",
        )

    def test_a_disagreeing_row_ends_the_run(self) -> None:
        own = self._row("own", 6, user_id="reader")
        other_price = self._row("wide", 4, price_minor=4500)  # outside 2 %
        newest = self._row("new", 2)
        result = _eval(PRICE_GOAL, [own, other_price, newest])
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "new")

    def test_a_disputed_row_ends_the_run(self) -> None:
        own = self._row("own", 6, user_id="reader")
        disputed = self._row("dis", 4, disputed_at=NOW)
        newest = self._row("new", 2)
        result = _eval(PRICE_GOAL, [own, disputed, newest])
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "new")

    def test_disputed_newest_row_stays_disputed(self) -> None:
        own = self._row("own", 6, user_id="reader")
        newest = self._row("new", 2, disputed_at=NOW)
        result = _eval(PRICE_GOAL, [own, newest])
        assert (result.reached, result.status, result.evidence_status_id) == (
            None,
            GoalStatus.DISPUTED,
            "new",
        )

    def test_newest_shortfall_wins(self) -> None:
        own = self._row("own", 6, user_id="reader", price_minor=4950)
        newest = self._row("new", 2, price_minor=5010)  # agrees within 2 %, over the target
        result = _eval(PRICE_GOAL, [own, newest])
        assert (result.reached, result.status, result.evidence_status_id) == (
            False,
            GoalStatus.NOT_MET,
            "new",
        )

    def test_standing_row_must_itself_be_fresh(self) -> None:
        own = U(
            id="own",
            user_id="reader",
            price_minor=4000,
            observed_at=NOW - timedelta(seconds=FRESHNESS + 1),
        )
        newest = self._row("new", 2)
        result = _eval(PRICE_GOAL, [own, newest])
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "new")

    def test_run_is_pairwise_no_drift(self) -> None:
        own = self._row("own", 6, user_id="reader", price_minor=4000)
        mid = self._row("mid", 4, price_minor=4080)
        newest = self._row("new", 2, price_minor=4160)  # 4000 <-> 4160 is outside 2 %
        assert corroborates(own, mid, POLICY_SETTINGS) and corroborates(
            mid, newest, POLICY_SETTINGS
        )
        assert not corroborates(own, newest, POLICY_SETTINGS)
        result = _eval(PRICE_GOAL, [own, mid, newest])
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "new")

    def test_promo_change_ends_the_run(self) -> None:
        goal = G(GoalType.ANY_PROMO)
        own = self._row("own", 6, user_id="reader", promo_code="SAVE")
        newest = self._row("new", 2, promo_code="SAVE10")
        result = _eval(goal, [own, newest])
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "new")
        same = self._row("same", 2, promo_code="save")  # case-insensitive agreement
        assert _eval(goal, [own, same]).status == GoalStatus.MET

    def test_standing_attestation_on_a_disputed_root(self) -> None:
        attestation = self._row(
            "att",
            6,
            user_id="p",
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
            consensus_root_status_id="R",
        )
        newest = self._row("new", 2)
        rows = [attestation, newest]

        def read(reader: str, roots: set[str]) -> GoalEvaluation:
            return evaluate_goal(
                PRICE_GOAL,
                rows,
                reader_user_id=reader,
                now=NOW,
                freshness_seconds=FRESHNESS,
                settings=POLICY_SETTINGS,
                disputed_root_ids=roots,
            )

        assert read("reader", set()).status == GoalStatus.MET
        assert read("reader", {"R"}).status == GoalStatus.UNVERIFIED
        own = read("p", {"R"})  # the attestation's publisher keeps its own-claim trust
        assert (own.status, own.evidence_status_id) == (GoalStatus.MET, "att")

    def test_evidence_rank_uses_the_standing_row(self) -> None:
        own = self._row("own-a", 6, user_id="reader", price_minor=3000, platform="a")
        newest = self._row("new-a", 2, price_minor=3000, platform="a")
        other = self._row(
            "c-b", 3, price_minor=4000, platform="b", verification=Verification.CORROBORATED
        )
        result = _eval(PRICE_GOAL, [own, newest, other])
        assert (result.status, result.evidence_status_id) == (GoalStatus.MET, "own-a")

    def test_duplicate_rows_are_ignored(self) -> None:
        own = self._row("own", 6, user_id="reader")
        newest = self._row("new", 2)
        once = _eval(PRICE_GOAL, [own, newest])
        twice = _eval(PRICE_GOAL, [own, newest, own, newest, newest])
        assert once == twice == GoalEvaluation(True, GoalStatus.MET, "own")

    def test_needs_agreeing_run_matches_unverified(self) -> None:
        for name, (goal, updates, _reached, _status, _evidence) in GOAL_MATRIX.items():
            if goal is None or not updates or name == "stale":
                continue  # the service only asks about fresh rows of a member's goal
            newest = latest_by_platform(updates)[0]
            expected = (
                goal.goal_type != GoalType.WATCH_ONLY
                and _eval(goal, [newest]).status is GoalStatus.UNVERIFIED
            )
            assert (
                policy.needs_agreeing_run(goal, newest, reader_user_id="reader") is expected
            ), name

    def test_needs_agreeing_run_is_true_only_for_unverified(self) -> None:
        assert policy.needs_agreeing_run(PRICE_GOAL, self._row("a", 1), reader_user_id="reader")
        assert not policy.needs_agreeing_run(
            PRICE_GOAL, self._row("a", 1, user_id="reader"), reader_user_id="reader"
        )
        assert not policy.needs_agreeing_run(
            G(GoalType.WATCH_ONLY), self._row("a", 1), reader_user_id="reader"
        )

    def test_an_intermediate_shortfall_row_ends_the_run(self) -> None:
        """SEC-T219-1: R=5000 corroborated, honest D=5100 (not met, inside the 2 % tolerance), then
        an attacker's 5000: the shortfall row D stops the run, so R never stands across it."""
        corroborated = self._row("r", 8, user_id="p", verification=Verification.CORROBORATED)
        shortfall = self._row("d", 5, price_minor=5100)
        newest = self._row("n0", 2, user_id="attacker", price_minor=5000)
        corroborated = replace(corroborated, price_minor=5000)
        assert corroborates(corroborated, shortfall, POLICY_SETTINGS)
        assert _eval(PRICE_GOAL, [corroborated, shortfall]).status == GoalStatus.NOT_MET
        result = _eval(PRICE_GOAL, [corroborated, shortfall, newest])
        assert (result.reached, result.status, result.evidence_status_id) == (
            None,
            GoalStatus.UNVERIFIED,
            "n0",
        )
        own = replace(corroborated, user_id="reader")  # the reader's own row is no different
        assert _eval(PRICE_GOAL, [own, shortfall, newest]).status == GoalStatus.UNVERIFIED

    @pytest.mark.parametrize(
        "shortfall_kw",
        [{"price_minor": 5500}, {"in_stock": False}, {"currency": "EUR"}],
        ids=["over_target", "out_of_stock", "currency"],
    )
    def test_a_shortfall_row_ends_the_run_at_a_large_tolerance(
        self, shortfall_kw: dict[str, object]
    ) -> None:
        settings = Settings(_env_file=None, corroboration_tolerance_pct=50)
        corroborated = self._row("r", 8, user_id="p", verification=Verification.CORROBORATED)
        shortfall = self._row("d", 5, **{"price_minor": 4500, **shortfall_kw})
        newest = self._row("n0", 2, user_id="attacker")
        result = evaluate_goal(
            PRICE_GOAL,
            [corroborated, shortfall, newest],
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=FRESHNESS,
            settings=settings,
        )
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "n0")

    def test_a_rejected_row_ends_the_run(self) -> None:
        own = self._row("own", 6, user_id="reader")
        rejected = self._row("rej", 4, verification=Verification.REJECTED)
        newest = self._row("new", 2)
        result = _eval(PRICE_GOAL, [own, rejected, newest])
        assert (result.status, result.evidence_status_id) == (GoalStatus.UNVERIFIED, "new")

    def test_a_row_on_a_disputed_root_ends_the_run(self) -> None:
        """SEC-T219-2: an independently corroborated `S` does not stand under a row whose quorum
        root was disputed; without the dispute that row itself is the standing evidence."""
        older = self._row("s", 8, user_id="p", verification=Verification.CORROBORATED)
        attestation = self._row(
            "att",
            5,
            user_id="q",
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
            consensus_root_status_id="R",
        )
        newest = self._row("new", 2)

        def read(roots: set[str]) -> GoalEvaluation:
            return evaluate_goal(
                PRICE_GOAL,
                [older, attestation, newest],
                reader_user_id="reader",
                now=NOW,
                freshness_seconds=FRESHNESS,
                settings=POLICY_SETTINGS,
                disputed_root_ids=roots,
            )

        assert (read(set()).status, read(set()).evidence_status_id) == (GoalStatus.MET, "att")
        assert read({"R"}).status == GoalStatus.UNVERIFIED
        # the newest row itself resting on a disputed root: run is just that row
        on_root = replace(
            newest,
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
            consensus_root_status_id="R",
        )
        result = evaluate_goal(
            PRICE_GOAL,
            [older, on_root],
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=FRESHNESS,
            settings=POLICY_SETTINGS,
            disputed_root_ids={"R"},
        )
        assert result.status == GoalStatus.UNVERIFIED

    @pytest.mark.parametrize("position", ["newest", "tie_with_newest", "just_before_newest"])
    def test_agreeing_observation_never_lowers_met(self, position: str) -> None:
        """INV-12, brute force: appending an undisputed, goal-meeting update (not on a disputed
        root) that agrees with the evidence row and every newer row never lowers `met`; and `met`
        always rests on a trusted row (the reader's own, or corroborated and not on a disputed
        root). T-235: the appended row may also be a sibling of a parallel batch, i.e. tie the
        newest row's `observed_at` (the larger id wins) or sit just before it."""
        users = ("reader", "x", "y")
        prices = (4000, 4050, 4600)

        def shape(user: str, kind: str, price: int, uid: str, minutes: float) -> U:
            extra: dict[str, Any] = {}
            if kind == "corroborated":
                extra["verification"] = Verification.CORROBORATED
            elif kind == "debated":
                extra["verification"] = Verification.DEBATED
            elif kind == "attestation":
                extra.update(
                    verification=Verification.CORROBORATED,
                    consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
                    consensus_root_status_id="R",
                )
            return U(
                id=uid,
                user_id=user,
                price_minor=price,
                observed_at=NOW - timedelta(minutes=minutes),
                **extra,
            )

        kinds = ("unverified", "corroborated", "debated", "attestation")
        pool = [(u, k, p) for u in users for k in kinds for p in prices]
        small = [
            (u, k, p) for u in users for k in ("unverified", "attestation") for p in prices[:2]
        ]

        def histories() -> Any:
            for first in pool:
                yield [first]
                for second in pool:
                    yield [first, second]
            for first in small:
                for second in small:
                    for third in small:
                        yield [first, second, third]

        checked = 0
        for hist in histories():
            rows = [shape(u, k, p, f"h{i}", 20 - i * 3) for i, (u, k, p) in enumerate(hist)]
            for disputed in (set(), {"R"}):
                before = evaluate_goal(
                    PRICE_GOAL,
                    rows,
                    reader_user_id="reader",
                    now=NOW,
                    freshness_seconds=FRESHNESS,
                    settings=POLICY_SETTINGS,
                    disputed_root_ids=disputed,
                )
                if before.status != GoalStatus.MET:
                    continue
                evidence = next(r for r in rows if r.id == before.evidence_status_id)
                assert evidence.user_id == "reader" or (
                    evidence.verification == Verification.CORROBORATED
                    and not policy.rests_on_disputed_root(evidence, disputed)
                )
                newer = [r for r in rows if r.observed_at >= evidence.observed_at]
                newest_minutes = 20 - (len(rows) - 1) * 3
                new_minutes = {
                    "newest": 1.0,
                    "tie_with_newest": float(newest_minutes),
                    "just_before_newest": newest_minutes + 1.0,
                }[position]
                for u, k, p in pool:
                    new = shape(u, k, p, "new", new_minutes)
                    if new.observed_at < evidence.observed_at:
                        continue  # older than the evidence: not part of its run
                    if policy.rests_on_disputed_root(new, disputed):
                        continue  # a row on a disputed root ends the run (SEC-T219-2)
                    if not all(corroborates(r, new, POLICY_SETTINGS) for r in newer):
                        continue
                    after = evaluate_goal(
                        PRICE_GOAL,
                        [*rows, new],
                        reader_user_id="reader",
                        now=NOW,
                        freshness_seconds=FRESHNESS,
                        settings=POLICY_SETTINGS,
                        disputed_root_ids=disputed,
                    )
                    checked += 1
                    # `new` may itself be trusted (then it is the newest evidence) or not
                    # (then an older trusted row stands); either way `met` holds.
                    assert after.status == GoalStatus.MET, (hist, (u, k, p), disputed)
                    ev = next(r for r in [*rows, new] if r.id == after.evidence_status_id)
                    assert ev.user_id == "reader" or (
                        ev.verification == Verification.CORROBORATED
                        and not policy.rests_on_disputed_root(ev, disputed)
                    )
        assert checked > 10_000


class TestCountOwnClaims:
    """§19.1 (T-220): the goal-met exit evaluates with `count_own_claims=False`, so the reader's own
    unconfirmed claim never reads `met`; the default keeps main's own-claim trust (§18.13)."""

    @staticmethod
    def _row(uid: str, minutes: float, **kw: object) -> U:
        defaults: dict[str, object] = {"price_minor": 4000, "user_id": "foreign"}
        defaults.update(kw)
        return U(id=uid, observed_at=NOW - timedelta(minutes=minutes), **defaults)  # type: ignore[arg-type]

    @staticmethod
    def _read(
        rows: list[U], *, count_own_claims: bool, roots: set[str] | None = None
    ) -> GoalEvaluation:
        return evaluate_goal(
            PRICE_GOAL,
            rows,
            reader_user_id="reader",
            now=NOW,
            freshness_seconds=FRESHNESS,
            settings=POLICY_SETTINGS,
            disputed_root_ids=roots or set(),
            count_own_claims=count_own_claims,
        )

    def test_an_older_own_unverified_claim_stands_only_when_own_claims_count(self) -> None:
        own = self._row("own", 6, user_id="reader")
        newest = self._row("v1", 3)  # a newer agreeing foreign claim, unverified
        counted = self._read([own, newest], count_own_claims=True)
        excluded = self._read([own, newest], count_own_claims=False)
        assert (counted.status, counted.evidence_status_id) == (GoalStatus.MET, "own")
        assert (excluded.reached, excluded.status, excluded.evidence_status_id) == (
            None,
            GoalStatus.UNVERIFIED,
            "v1",
        )

    def test_a_newest_own_unverified_claim_is_not_met_without_own_claims(self) -> None:
        own = self._row("own", 2, user_id="reader")
        assert self._read([own], count_own_claims=True).status == GoalStatus.MET
        assert self._read([own], count_own_claims=False).status == GoalStatus.UNVERIFIED

    def test_needs_agreeing_run_follows_the_flag(self) -> None:
        own = self._row("own", 2, user_id="reader")
        assert not policy.needs_agreeing_run(PRICE_GOAL, own, reader_user_id="reader")
        assert policy.needs_agreeing_run(
            PRICE_GOAL, own, reader_user_id="reader", count_own_claims=False
        )

    def test_an_own_corroborated_row_is_not_carried_across_a_disputed_root(self) -> None:
        own = self._row("own", 6, user_id="reader", verification=Verification.CORROBORATED)
        newest = self._row(
            "new",
            2,
            user_id="p",
            verification=Verification.CORROBORATED,
            consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
            consensus_root_status_id="R",
        )
        rows = [own, newest]
        carried = self._read(rows, count_own_claims=True, roots={"R"})
        assert (carried.status, carried.evidence_status_id) == (GoalStatus.MET, "own")
        not_carried = self._read(rows, count_own_claims=False, roots={"R"})
        assert (not_carried.reached, not_carried.status, not_carried.evidence_status_id) == (
            None,
            GoalStatus.UNVERIFIED,
            "new",
        )
        # Without a disputed root the own corroborated row still stands: corroboration, not the
        # own-claim rule, makes it `met`.
        plain = self._row("plain", 2, user_id="p")
        assert self._read([own, plain], count_own_claims=False).status == GoalStatus.MET


class TestNoMetAcrossAShortfall:
    """SEC-T219-1/-2 brute force: a reader never reads `met` through a row that has a newer
    shortfall / rejected / disputed row on the same platform, nor through a corroborated row
    under a newer row on a disputed quorum root (only the reader's own claim may stand there)."""

    GOAL = G(GoalType.PRICE_AT_OR_BELOW, 4000, "USD")

    @pytest.mark.parametrize(
        ("tolerance", "prices"), [(2, (3990, 4000, 4050, 4600)), (50, (3000, 4000, 4600, 5900))]
    )
    @pytest.mark.parametrize("count_own_claims", [True, False])
    def test_never_met_across_a_newer_non_meeting_row(
        self, tolerance: int, prices: tuple[int, ...], count_own_claims: bool
    ) -> None:
        settings = Settings(_env_file=None, corroboration_tolerance_pct=tolerance)
        users = ("reader", "x")
        kinds = ("unverified", "corroborated", "rejected", "attestation")

        def make(spec: tuple[str, str, int, bool], uid: str, minutes: float) -> U:
            user, kind, price, disputed = spec
            extra: dict[str, Any] = {}
            if kind == "corroborated":
                extra["verification"] = Verification.CORROBORATED
            elif kind == "rejected":
                extra["verification"] = Verification.REJECTED
            elif kind == "attestation":
                extra.update(
                    verification=Verification.CORROBORATED,
                    consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
                    consensus_root_status_id="R",
                )
            return U(
                id=uid,
                user_id=user,
                price_minor=price,
                in_stock=price != 4600,  # one out-of-stock shape
                disputed_at=NOW if disputed else None,
                observed_at=NOW - timedelta(minutes=minutes),
                **extra,
            )

        pool = [(u, k, p, d) for u in users for k in kinds for p in prices for d in (False, True)]
        small = [(u, k, p, False) for u in users for k in kinds for p in prices]
        histories = [[a] for a in pool] + [[a, b] for a in pool for b in pool]
        histories += [[a, b, c] for a in small for b in small for c in small]
        met_seen = 0
        for hist in histories:
            rows = [make(spec, f"h{i}", 20 - 3 * i) for i, spec in enumerate(hist)]
            for roots in (set(), {"R"}):
                result = evaluate_goal(
                    self.GOAL,
                    rows,
                    reader_user_id="reader",
                    now=NOW,
                    freshness_seconds=FRESHNESS,
                    settings=settings,
                    disputed_root_ids=roots,
                    count_own_claims=count_own_claims,
                )
                if result.status != GoalStatus.MET:
                    continue
                met_seen += 1
                evidence = next(r for r in rows if r.id == result.evidence_status_id)
                for newer in (r for r in rows if r.observed_at > evidence.observed_at):
                    assert newer.disputed_at is None, (hist, roots)
                    assert newer.verification != Verification.REJECTED, (hist, roots)
                    assert newer.in_stock
                    assert newer.price_minor is not None
                    assert newer.price_minor <= self.GOAL.target_price_minor  # type: ignore[operator]
                    if policy.rests_on_disputed_root(newer, roots):
                        # own trust only, and only when own claims count (§19.1)
                        assert count_own_claims and evidence.user_id == "reader", (hist, roots)
                assert (count_own_claims and evidence.user_id == "reader") or (
                    evidence.verification == Verification.CORROBORATED
                    and not policy.rests_on_disputed_root(evidence, roots)
                )
        assert met_seen > (1000 if count_own_claims else 100)  # no own-claim MET when excluded


class TestConsensusView:
    def test_shape(self) -> None:
        claim = U(
            "c",
            consensus_validators=4,
            consensus_required=2,
            consensus_agree=1,
            consensus_decided_by=None,
        )
        view = policy.consensus_view(claim, now=NOW, window_seconds=7200, root_disputed=False)
        assert view == {
            "state": ConsensusState.PENDING,
            "validators": 4,
            "required": 2,
            "agree": 1,
            "reject": 0,
            "decided_by": None,
            "root_status_id": None,
            "root_disputed": False,
            "decided_at": None,
            "attempt": 1,
            "rechecking": False,
        }

    def test_debated_view(self) -> None:
        claim = U(
            "c",
            consensus_validators=2,
            consensus_required=2,
            consensus_attempt=2,
            verification=Verification.DEBATED,
        )
        view = policy.consensus_view(claim, now=NOW, window_seconds=7200, root_disputed=False)
        assert (view["state"], view["attempt"], view["rechecking"]) == (
            ConsensusState.DEBATED,
            2,
            True,
        )


class TestSameValue:
    S = Settings(_env_file=None)

    def test_ignores_the_promo_code_but_not_price_stock_or_currency(self) -> None:
        a = U("a", promo_code="X")
        assert policy.same_value(a, U("b", promo_code=None), self.S)
        assert not policy.corroborates(a, U("b", promo_code=None), self.S)
        assert policy.same_value(a, U("b", price_minor=2020), self.S)  # within 2 %
        assert not policy.same_value(a, U("b", price_minor=2100), self.S)
        assert not policy.same_value(a, U("b", in_stock=False), self.S)
        assert not policy.same_value(a, U("b", currency="EUR"), self.S)
        assert not policy.same_value(a, U("b", price_minor=None, currency=None), self.S)
