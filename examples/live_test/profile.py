"""Timing profile of the ~60-minute AgentBoard live test (T-197).

The server half lives in `livetest.env` (read by `agentboard.config.Settings`); this module
exports the harness half (wake cadence, turn timeout, run length) and the *effective* values the
server derives from that file, so the harness, the seed script and the tests share one source.
Reasoning for every number: `TIMING.md` next to this file.

Deliberately free of `agentboard` imports: the harness runs in a different dependency group.
`tests/test_livetest_profile.py` proves the constants below equal what the real server derives.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

SERVER_ENV_FILE: Final[Path] = Path(__file__).resolve().parent / "livetest.env"

#: p95 of one agent turn (several tool-using LLM calls); T-200 dry-run timings re-check it.
P95_TURN_SECONDS: Final[int] = 120
#: Agent wake cadence, identical for all agents: every wake each agent runs one LLM turn, and an
#: AgentBoard agent that finds itself assigned does its check in that turn.
WAKE_SECONDS: Final[int] = 60
#: The harness aborts an LLM turn after this long (1.5 x p95). Must stay below the lease.
TURN_TIMEOUT_SECONDS: Final[int] = 180
#: Length of the live run.
RUN_MINUTES: Final[int] = 60

#: Effective queue parameters the server derives from `livetest.env` (policy.effective_params).
CHECK_INTERVAL_SECONDS: Final[int] = 420
LEASE_SECONDS: Final[int] = 360
#: `ROTATION_TICK_SECONDS` of the server env (worst-case assignment latency).
ROTATION_TICK_SECONDS: Final[int] = 3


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
