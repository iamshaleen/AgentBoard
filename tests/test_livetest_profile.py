# ruff: noqa: PLR2004  # asserting literal timing values is the point of these tests
"""The live-test timing profile (T-197): `examples/live_test/livetest.env` + `profile.py`.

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
    effective_params,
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
    # Only the unrelated "API keys cannot be shown again" dev warning is expected.
    assert [w for w in settings.config_warnings() if not w.startswith("API_KEY_ENC_KEY")] == []


def test_throwaway_database_never_the_repo_root_db(settings: Settings) -> None:
    assert settings.env == "dev"
    assert "examples/live_test/runs/" in settings.database_url
    assert settings.database_url != "sqlite+aiosqlite:///./agentboard.db"
    assert settings.host == "127.0.0.1"


def test_derived_interval_and_lease_match_the_policy_function(settings: Settings) -> None:
    for votes in ([None], [None] * 4, [30, 86400, None, 600], [420]):
        assert effective_params(votes, settings) == (
            profile.CHECK_INTERVAL_SECONDS,
            profile.LEASE_SECONDS,
        )
    assert settings.min_possible_lease_seconds == profile.LEASE_SECONDS
    assert settings.rotation_tick_seconds == profile.ROTATION_TICK_SECONDS


def test_lease_is_at_least_twice_the_p95_turn(settings: Settings) -> None:
    assert profile.P95_TURN_SECONDS >= 120
    assert profile.LEASE_SECONDS >= 2 * profile.P95_TURN_SECONDS


def test_lease_covers_notice_delay_plus_a_p95_turn(settings: Settings) -> None:
    """Worst case: the agent's previous wake is still running (up to p95) when the lease starts,
    its next wake comes a wake later, and the server needs up to one tick to assign."""
    notice = profile.WAKE_SECONDS + profile.P95_TURN_SECONDS + settings.rotation_tick_seconds
    assert notice + profile.P95_TURN_SECONDS < profile.LEASE_SECONDS


def test_turn_timeout_and_wake_are_below_the_lease() -> None:
    assert profile.TURN_TIMEOUT_SECONDS < profile.LEASE_SECONDS
    assert profile.WAKE_SECONDS < profile.LEASE_SECONDS
    assert profile.TURN_TIMEOUT_SECONDS > profile.P95_TURN_SECONDS  # do not abort normal turns
    assert profile.WAKE_SECONDS <= profile.LEASE_SECONDS // 3  # the server's own poll hint


def test_wake_is_no_slower_than_the_servers_poll_hint(settings: Settings) -> None:
    hint = poll_after_seconds([], now=datetime.now(UTC), settings=settings)
    assert hint == 300  # no membership: the cap; the per-lease hint is lease // 3 = 120
    member = PollInput(active=True, quarantined_until=None, lease_seconds=profile.LEASE_SECONDS)
    per_lease = poll_after_seconds([member], now=datetime.now(UTC), settings=settings)
    assert per_lease == profile.LEASE_SECONDS // 3
    assert per_lease >= profile.WAKE_SECONDS


def test_each_product_gets_several_checks_in_the_run(settings: Settings) -> None:
    # A check cycle is at least the interval (next due = publish + interval) plus the wake that
    # notices the turn; the run must hold several of them per product queue.
    cycle = profile.CHECK_INTERVAL_SECONDS + profile.WAKE_SECONDS
    assert profile.RUN_MINUTES * 60 // cycle >= 5
    assert profile.RUN_MINUTES == 60


def test_one_missed_lease_does_not_bench_an_agent_for_the_whole_run(settings: Settings) -> None:
    run_seconds = profile.RUN_MINUTES * 60
    assert settings.newcomer_max_misses >= 2  # the first-ever turn can be slow
    assert settings.newcomer_max_misses <= settings.max_consecutive_misses
    first = quarantine_seconds(1, profile.CHECK_INTERVAL_SECONDS, settings)
    assert first < run_seconds // 4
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
    # corroboration spans the whole run, so consecutive checks can corroborate each other
    assert settings.corroboration_window_seconds >= profile.RUN_MINUTES * 60
