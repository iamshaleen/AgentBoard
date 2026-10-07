# ruff: noqa: PLR2004  # asserting literal timing values is the point of these tests
"""The live-test timing profile (T-206, DESIGN.md 3.1): `livetest.env` + `profile.py`.

Loads the env file into `Settings` (ambient env and `.env` ignored, via `settings_factory`),
so the server's own startup validation runs on it, and checks the invariants that keep a slow
AI turn inside its lease.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from examples.live_test import profile

from agentboard.config import Settings
from agentboard.policy import (
    PollInput,
    consensus_required,
    effective_params,
    freshness_seconds,
    poll_after_seconds,
    quarantine_seconds,
)

SettingsFactory = Callable[..., Settings]

_LINE = re.compile(r"[A-Z][A-Z0-9_]*=[^\s#'\"$`]*")


@pytest.fixture
def server_env() -> dict[str, str]:
    return profile.load_server_env()


@pytest.fixture
def settings(settings_factory: SettingsFactory, server_env: dict[str, str]) -> Settings:
    kwargs: dict[str, Any] = {key.lower(): value for key, value in server_env.items()}
    return settings_factory(**kwargs)  # startup cross-field validation runs here


def test_env_file_is_shell_and_parser_compatible() -> None:
    lines = [
        line.strip()
        for line in profile.SERVER_ENV_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines
    assert all(_LINE.fullmatch(line) for line in lines)
    keys = [line.split("=", 1)[0] for line in lines]
    assert len(keys) == len(set(keys))


def test_every_key_is_a_real_setting(server_env: dict[str, str]) -> None:
    unknown = [key for key in server_env if key.lower() not in Settings.model_fields]
    assert unknown == []


def test_profile_passes_startup_validation_without_timing_warnings(settings: Settings) -> None:
    # Only the unrelated "API keys cannot be shown again" dev warning is expected (the profile
    # deliberately carries no encryption key); any other `config.warning` is a regression.
    assert [w for w in settings.config_warnings() if not w.startswith("API_KEY_ENC_KEY")] == []


def test_throwaway_database_never_the_repo_root_db(settings: Settings) -> None:
    assert settings.env == "dev"
    assert "examples/live_test/runs/" in settings.database_url
    assert settings.database_url != "sqlite+aiosqlite:///./agentboard.db"
    assert settings.host == "127.0.0.1"


def test_server_listens_on_8794_not_the_dev_port(settings: Settings) -> None:
    """SEC-LT-1: a stray dev server on :8000 must never be the default target."""
    assert settings.port == profile.SERVER_PORT == 8794


def test_derived_interval_and_lease_match_the_policy_function(settings: Settings) -> None:
    # 180 / 150 for any votes: the interval is pinned, so no member can move it.
    for votes in ([None], [None] * 4, [30, 86400, None, 600], [180], [1, 1, 1], [10**6]):
        assert effective_params(votes, settings) == (180, 150)
        assert effective_params(votes, settings) == (
            profile.CHECK_INTERVAL_SECONDS,
            profile.LEASE_SECONDS,
        )
    assert settings.min_possible_lease_seconds == profile.LEASE_SECONDS == 150
    assert settings.rotation_tick_seconds == profile.ROTATION_TICK_SECONDS == 3


def test_profile_constants_equal_the_env_file(settings: Settings) -> None:
    assert settings.default_check_interval_seconds == profile.CHECK_INTERVAL_SECONDS
    assert settings.clock_skew_seconds == profile.CLOCK_SKEW_SECONDS == 60
    assert settings.verification_recheck_seconds == profile.VERIFICATION_RECHECK_SECONDS == 60
    assert settings.newcomer_max_misses == profile.NEWCOMER_MAX_MISSES == 2
    assert settings.quarantine_base_seconds == profile.QUARANTINE_BASE_SECONDS == 180
    assert settings.quarantine_max_seconds == profile.QUARANTINE_MAX_SECONDS == 360


def test_consensus_constants_equal_the_env_file(
    settings: Settings, server_env: dict[str, str]
) -> None:
    """The consensus values are pinned explicitly in livetest.env, at the server defaults."""
    assert {k: v for k, v in server_env.items() if k.startswith("CONSENSUS_")} == {
        "CONSENSUS_QUORUM_PCT": "50",
        "CONSENSUS_MAX_VALIDATORS": "10",
        "CONSENSUS_MIN_AGREE": "2",
    }
    assert settings.consensus_quorum_pct == profile.CONSENSUS_QUORUM_PCT == 50
    assert settings.consensus_max_validators == profile.CONSENSUS_MAX_VALIDATORS == 10
    assert settings.consensus_min_agree == profile.CONSENSUS_MIN_AGREE == 2
    defaults = Settings.model_fields
    assert defaults["consensus_quorum_pct"].default == profile.CONSENSUS_QUORUM_PCT
    assert defaults["consensus_max_validators"].default == profile.CONSENSUS_MAX_VALIDATORS
    assert defaults["consensus_min_agree"].default == profile.CONSENSUS_MIN_AGREE
    assert profile.MAX_AB_AGENTS == 12 > profile.CONSENSUS_MAX_VALIDATORS + 1


@pytest.mark.parametrize("k", [3, 5, 10])
def test_consensus_required_for_matches_policy(
    settings_factory: SettingsFactory, server_env: dict[str, str], k: int
) -> None:
    """`profile.consensus_required_for` (the harness/analysis copy) equals the server's
    `consensus_required(min(members - 1, K))` for 1..60 members, with non-default pins too."""
    for pct, min_agree in ((50, 2), (51, 2), (67, 3), (100, 2)):
        kwargs: dict[str, Any] = {key.lower(): value for key, value in server_env.items()}
        kwargs.update(
            consensus_max_validators=str(k),
            consensus_quorum_pct=str(pct),
            consensus_min_agree=str(min_agree),
        )
        custom = settings_factory(**kwargs)
        for members in range(1, 61):
            expected = consensus_required(min(members - 1, k), custom)
            assert profile.consensus_required_for(members, k=k, min_agree=min_agree, pct=pct) == (
                expected
            ), (members, k, pct, min_agree)


def test_consensus_required_for_the_documented_sizes() -> None:
    assert [profile.consensus_required_for(n) for n in (1, 2, 3, 4, 5, 10, 11, 12)] == [
        0, 2, 2, 2, 3, 5, 6, 6
    ]  # fmt: skip
    assert profile.consensus_required_for(10, k=3) == 2
    assert profile.consensus_required_for(10, k=5) == 3
    assert profile.expected_round_seconds(4) == 150
    assert profile.expected_round_seconds(10) == 375


def test_lt2_constants() -> None:
    """The shared contract (DESIGN.md 6.2): the harness and the analysis tool read these."""
    assert profile.CHECK_INTERVAL_SECONDS == 180
    assert profile.LEASE_SECONDS == 150
    assert profile.ROTATION_TICK_SECONDS == 3
    assert profile.AB_PROBE_SECONDS == 15
    assert profile.IND_WAKE_SECONDS == 180
    assert profile.TURN_TIMEOUT_SECONDS == 100
    assert profile.RUN_MINUTES == 10  # shortened from 15 by the user (T-213)
    assert profile.SMOKE_MINUTES == 5
    assert profile.P95_TURN_SECONDS == 60
    assert not hasattr(profile, "WAKE_SECONDS")  # replaced by AB_PROBE_SECONDS / IND_WAKE_SECONDS


def test_lease_is_within_the_interval() -> None:
    assert profile.LEASE_SECONDS <= profile.CHECK_INTERVAL_SECONDS


def test_lease_is_at_least_twice_the_p95_turn_ASSUMPTION() -> None:
    """P95_TURN_SECONDS is an ASSUMPTION until the smoke run measures it (CR-LT-23)."""
    assert profile.LEASE_SECONDS >= 2 * profile.P95_TURN_SECONDS


def test_notice_budget_leaves_a_margin_ASSUMPTION(settings: Settings) -> None:
    """Worst case: the agent's probe notices the assignment up to one probe interval late, the
    server needs up to one tick to assign, then one p95 turn must fit inside the lease.
    (p95 is an ASSUMPTION until measured.)"""
    notice = profile.AB_PROBE_SECONDS + settings.rotation_tick_seconds
    margin = profile.LEASE_SECONDS - (notice + profile.P95_TURN_SECONDS)
    assert notice + profile.P95_TURN_SECONDS == 78
    assert margin == 72
    assert margin >= 60


def test_turn_timeout_probe_and_wake_are_consistent() -> None:
    assert profile.TURN_TIMEOUT_SECONDS < profile.LEASE_SECONDS
    assert profile.TURN_TIMEOUT_SECONDS > profile.P95_TURN_SECONDS  # do not abort normal turns
    assert profile.AB_PROBE_SECONDS < profile.LEASE_SECONDS
    assert profile.IND_WAKE_SECONDS == profile.CHECK_INTERVAL_SECONDS  # iso-cadence (D-2)
    # independent wakes at 0, 3, 6, 9 min: four in the run
    assert (profile.RUN_MINUTES * 60 - 1) // profile.IND_WAKE_SECONDS + 1 == 4


def test_probe_is_below_the_servers_poll_hint_by_design(settings: Settings) -> None:
    """The server hints `lease // 3` = 50 s; the probe polls faster on purpose (a short lease)."""
    hint = poll_after_seconds([], now=datetime.now(UTC), settings=settings)
    assert hint == 300  # no membership: the cap
    member = PollInput(active=True, quarantined_until=None, lease_seconds=profile.LEASE_SECONDS)
    per_lease = poll_after_seconds([member], now=datetime.now(UTC), settings=settings)
    assert per_lease == profile.LEASE_SECONDS // 3 == 50
    assert per_lease >= profile.AB_PROBE_SECONDS


def test_each_product_gets_about_three_regular_checks_in_the_run() -> None:
    # A check cycle is the interval (next due = publish + interval) plus the probe that notices
    # the turn and the turn itself: about 235 s (DESIGN.md 3.2).
    cycle = profile.CHECK_INTERVAL_SECONDS + profile.AB_PROBE_SECONDS + 40
    assert cycle == 235
    assert (profile.RUN_MINUTES * 60 - 10) // cycle + 1 == 3  # checks at ~0:10, 4:05, 8:00


def test_quarantine_is_180_then_360(settings: Settings) -> None:
    assert quarantine_seconds(1, profile.CHECK_INTERVAL_SECONDS, settings) == 180
    assert quarantine_seconds(2, profile.CHECK_INTERVAL_SECONDS, settings) == 360
    assert quarantine_seconds(3, profile.CHECK_INTERVAL_SECONDS, settings) == 360  # capped


def test_one_missed_lease_does_not_bench_an_agent_for_the_whole_run(settings: Settings) -> None:
    run_seconds = profile.RUN_MINUTES * 60
    assert settings.newcomer_max_misses >= 2  # the first-ever turn can be slow
    assert settings.newcomer_max_misses <= settings.max_consecutive_misses
    first = quarantine_seconds(1, profile.CHECK_INTERVAL_SECONDS, settings)
    assert first < run_seconds // 2  # 180 s of a 600 s run, not the rest of it
    assert settings.rejoin_cooldown_seconds <= profile.CHECK_INTERVAL_SECONDS


def test_verification_timers_stay_inside_their_safety_margins(settings: Settings) -> None:
    assert settings.verification_recheck_seconds >= settings.clock_skew_seconds
    assert settings.max_observation_age_seconds >= (
        settings.queue_max_lease_seconds + settings.clock_skew_seconds
    )
    # a publish at the very end of a lease is still accepted: observation age < max age
    assert (
        profile.LEASE_SECONDS + settings.clock_skew_seconds < settings.max_observation_age_seconds
    )
    # the startup check (config._trust_model_problems): window >= 60 + 3 + 2 x 150 + 2 x 60 = 483
    needed = (
        settings.clock_skew_seconds
        + settings.rotation_tick_seconds
        + 2 * settings.queue_max_lease_seconds
        + 2 * settings.verification_recheck_seconds
    )
    assert needed == 483
    assert settings.corroboration_window_seconds >= needed
    # corroboration spans the whole run, so consecutive checks can corroborate each other
    assert settings.corroboration_window_seconds >= profile.RUN_MINUTES * 60


def test_freshness_outlives_one_check_cycle(settings: Settings) -> None:
    """freshness = 2 x 180 + 150 = 510 s > one check cycle (~235 s): a corroborated state
    survives until the next check."""
    freshness = freshness_seconds(profile.CHECK_INTERVAL_SECONDS, profile.LEASE_SECONDS, settings)
    assert freshness == 510
    assert freshness > profile.CHECK_INTERVAL_SECONDS + profile.AB_PROBE_SECONDS + 40


def test_skew_60_recheck_60_is_what_makes_the_profile_valid(
    settings_factory: SettingsFactory, server_env: dict[str, str]
) -> None:
    """The startup cross-check rejects a recheck shorter than the skew: guards the pairing."""
    kwargs: dict[str, Any] = {key.lower(): value for key, value in server_env.items()}
    kwargs["verification_recheck_seconds"] = "30"  # < skew 60
    with pytest.raises(ValueError, match="VERIFICATION_RECHECK_SECONDS"):
        settings_factory(**kwargs)
