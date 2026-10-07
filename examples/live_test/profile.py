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
#: The independent agent (and the `ab-4` status-read control) runs one model turn this often:
#: iso-cadence with the queue interval (user decision D-2).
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
