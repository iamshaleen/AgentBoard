"""Timing profile of the 10-minute AgentBoard live test (T-206, recalibrated to DESIGN.md 3.1).

The server half lives in `livetest.env` (read by `agentboard.config.Settings`); this module
exports the harness half (probe and wake cadence, turn timeout, run length) and the *effective*
values the server derives from that file, so the harness, the seed script and the tests share one
source. Reasoning for every number: `docs/live-test/DESIGN.md` section 3.1 and `TIMING.md`.

Deliberately free of `agentboard` imports: the harness runs in a different dependency group.
`tests/test_livetest_profile.py` proves the constants below equal what the real server derives.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

SERVER_ENV_FILE: Final[Path] = Path(__file__).resolve().parent / "livetest.env"

#: ASSUMPTION (not yet measured): p95 of one queue turn (3 model calls: fetch, publish, close).
#: After the smoke run replace it by the measured value and re-derive the lease (DESIGN.md 3.1;
#: nearest workable fallback: interval 240 / lease 200 for p95 <= 100 s).
P95_TURN_SECONDS: Final[int] = 60
#: An AgentBoard agent polls `whoami(active_only=true)` in code at this cadence (0 tokens).
AB_PROBE_SECONDS: Final[int] = 15
#: The independent agent (and the status-read control agent, `ab-N` by default) runs one model
#: turn this often: iso-cadence with the queue interval (user decision D-2).
IND_WAKE_SECONDS: Final[int] = 180
#: The harness aborts a model turn after this long (about 1.7 x p95). Must stay below the lease.
TURN_TIMEOUT_SECONDS: Final[int] = 100
#: Length of the real run: 15 (D-3), shortened to 10 by the user on 2026-10-07 (T-213); the smoke
#: test runs `SMOKE_MINUTES`. The matching schedule is `schedules/schedule-10min.json`.
RUN_MINUTES: Final[int] = 10
SMOKE_MINUTES: Final[int] = 5

#: Effective queue parameters the server derives from `livetest.env` (policy.effective_params).
CHECK_INTERVAL_SECONDS: Final[int] = 180
LEASE_SECONDS: Final[int] = 150
#: `ROTATION_TICK_SECONDS` of the server env (worst-case assignment latency).
ROTATION_TICK_SECONDS: Final[int] = 3

#: Other server-env values the harness and the analysis tool report (LT-2); the tests assert that
#: each one equals its `livetest.env` line.
CLOCK_SKEW_SECONDS: Final[int] = 60
VERIFICATION_RECHECK_SECONDS: Final[int] = 60
NEWCOMER_MAX_MISSES: Final[int] = 2
QUARANTINE_BASE_SECONDS: Final[int] = 180
QUARANTINE_MAX_SECONDS: Final[int] = 360
#: Most AgentBoard accounts a run can have (`seed --agents N`, DESIGN.md 11.1: N = K + 1 = 11 is the
#: first size where the validator cap binds, 12 leaves one step beyond it).
MAX_AB_AGENTS: Final[int] = 12

#: Consensus settings pinned explicitly in `livetest.env` at the server defaults (DESIGN.md 11.4),
#: so a change of the defaults on the server can never silently change what a run measures.
CONSENSUS_QUORUM_PCT: Final[int] = 50
CONSENSUS_MAX_VALIDATORS: Final[int] = 10
CONSENSUS_MIN_AGREE: Final[int] = 2
#: Measured in smoke 2 (DESIGN.md 11.2): one verification step = recheck 60 s + tick + probe notice
#: + a ~4.5 s turn. Votes arrive one validator at a time, so a round takes `q x` this.
CONSENSUS_STEP_SECONDS: Final[int] = 75

#: The live-test AgentBoard listens here, not on the dev-server port 8000 (SEC-LT-1).
SERVER_PORT: Final[int] = 8794


def load_server_env(path: Path | None = None) -> dict[str, str]:
    """Parse `livetest.env` (`KEY=VALUE` lines; `#` comment and blank lines skipped).

    Returns the variables without touching `os.environ`; the caller decides what to export.
    """
    values: dict[str, str] = {}
    for raw in (path or SERVER_ENV_FILE).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.strip():
            msg = f"malformed line in {path or SERVER_ENV_FILE}: {raw!r}"
            raise ValueError(msg)
        values[key.strip()] = value.strip()
    return values


def consensus_required_for(
    members: int,
    *,
    k: int = CONSENSUS_MAX_VALIDATORS,
    min_agree: int = CONSENSUS_MIN_AGREE,
    pct: int = CONSENSUS_QUORUM_PCT,
) -> int:
    """Agreeing votes a claim needs when `members` agents share the same goal.

    A goal-meeting claim seats `v = min(members - 1, k)` validators (every other member qualifies)
    and needs `max(min_agree, v // 2 + 1, ceil(v * pct / 100))` agrees; `0` when nobody can
    validate. A deliberate copy of `agentboard.policy.consensus_required` (this module must not
    import `agentboard`); `tests/test_livetest_profile.py` pins the two together.
    """
    validators = min(members - 1, k)
    if validators <= 0:
        return 0
    return max(min_agree, validators // 2 + 1, (validators * pct + 99) // 100)


def expected_round_seconds(members: int) -> int:
    """Estimated seconds from a claim to its corroboration: `q x CONSENSUS_STEP_SECONDS`."""
    return consensus_required_for(members) * CONSENSUS_STEP_SECONDS
