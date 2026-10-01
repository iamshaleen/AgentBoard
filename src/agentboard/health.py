"""Process-local health of the background loops (rotation tick, webhook worker, maintenance)
and the log/back-off policy applied when one of them keeps failing (T-132).

Why: a background loop that fails on every pass (for example a stale database schema) used to
log a full traceback every 2-5 seconds forever, burying every useful line, and retried at full
speed. This module owns the small shared state that turns that into:

* one full traceback for the first failure of a streak, then again only every
  `TRACEBACK_EVERY`-th failure or once per `TRACEBACK_INTERVAL_SECONDS`, and a one-line
  summary (with the consecutive-failure count) for all the others;
* an exponentially growing retry delay (`base * 2**(n-1)`, capped), reset on the first success,
  which is announced with a single "recovered after N failures" line;
* `get_loop_status()`, a snapshot the `/healthz` endpoint can report.

Only exception *classes* and timestamps are stored - never messages, which can carry SQL or
row data. The state is per process (the service is single-process, ARCHITECTURE S2); all access
goes through one lock so the asyncio loops and a worker thread (e.g. the admin CLI) can share
it. No FastAPI import (CODING_STANDARDS §3).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

__all__ = [
    "TRACEBACK_EVERY",
    "TRACEBACK_INTERVAL_SECONDS",
    "FailureDecision",
    "get_loop_status",
    "note_failure",
    "note_success",
    "record_failure",
    "record_success",
    "reset",
]

#: Full traceback again after this many consecutive failures ...
TRACEBACK_EVERY: Final = 50
#: ... or when this many seconds passed since the last full traceback of the streak.
TRACEBACK_INTERVAL_SECONDS: Final = 600.0


@dataclass(frozen=True, slots=True)
class FailureDecision:
    """What the caller should do after a failed pass."""

    #: Log the full traceback (True) or just a one-line summary (False).
    log_traceback: bool
    #: Seconds to wait before the next pass.
    delay_seconds: float
    #: The length of the current failure streak, including this failure.
    consecutive_failures: int = 1


@dataclass(slots=True)
class _LoopState:
    consecutive_failures: int = 0
    last_error_class: str | None = None
    last_error_at: datetime | None = None
    last_success_at: datetime | None = None
    last_traceback_at: float | None = None  # monotonic clock


_LOCK = threading.Lock()
_LOOPS: dict[str, _LoopState] = {}


def reset() -> None:
    """Forget every loop (tests, and a fresh `create_app`)."""
    with _LOCK:
        _LOOPS.clear()


def backoff_delay(failures: int, *, base_delay: float, max_delay: float) -> float:
    """`base * 2**(failures-1)`, never below `base`, never above `max(max_delay, base)`."""
    cap = max(max_delay, base_delay)
    exponent = min(max(failures - 1, 0), 32)  # 2**32 is already far beyond any cap
    return float(min(base_delay * (2.0**exponent), cap))


def record_failure(
    name: str,
    exc: BaseException,
    *,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    monotonic_now: float | None = None,
) -> FailureDecision:
    """Register a failed pass of loop `name` and say how to log it and how long to wait.

    `base_delay` is the loop's normal interval; `max_delay` the back-off cap (a cap below the
    normal interval means "no back-off"). `monotonic_now` is injectable for tests.
    """
    moment = time.monotonic() if monotonic_now is None else monotonic_now
    with _LOCK:
        state = _LOOPS.setdefault(name, _LoopState())
        state.consecutive_failures += 1
        state.last_error_class = type(exc).__name__
        state.last_error_at = datetime.now(UTC)
        count = state.consecutive_failures
        log_traceback = (
            count == 1
            or count % TRACEBACK_EVERY == 0
            or state.last_traceback_at is None
            or moment - state.last_traceback_at >= TRACEBACK_INTERVAL_SECONDS
        )
        if log_traceback:
            state.last_traceback_at = moment
    return FailureDecision(
        log_traceback=log_traceback,
        delay_seconds=backoff_delay(count, base_delay=base_delay, max_delay=max_delay),
        consecutive_failures=count,
    )


def record_success(name: str) -> int:
    """Register a successful pass of loop `name`; returns the length of the failure streak it
    ended (0 when the loop was not failing)."""
    with _LOCK:
        state = _LOOPS.setdefault(name, _LoopState())
        previous = state.consecutive_failures
        state.consecutive_failures = 0
        state.last_traceback_at = None
        state.last_success_at = datetime.now(UTC)
    return previous


def get_loop_status() -> dict[str, dict[str, Any]]:
    """Snapshot of every loop seen so far, JSON-ready (ISO-8601 UTC timestamps or None)."""
    with _LOCK:
        return {
            name: {
                "state": "failing" if state.consecutive_failures else "ok",
                "consecutive_failures": state.consecutive_failures,
                "last_error_class": state.last_error_class,
                "last_error_at": _iso(state.last_error_at),
                "last_success_at": _iso(state.last_success_at),
            }
            for name, state in _LOOPS.items()
        }


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


def note_failure(
    name: str,
    exc: BaseException,
    *,
    logger: logging.Logger,
    event: str,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    **fields: object,
) -> float:
    """`record_failure` plus the logging policy. Logs `event` at ERROR with the traceback when
    the decision says so, else at WARNING as a one-line summary (exception class and
    consecutive-failure count only). Returns the delay to wait before the next pass."""
    decision = record_failure(name, exc, base_delay=base_delay, max_delay=max_delay)
    extra: dict[str, object] = {
        **fields,
        "loop": name,
        "consecutive_failures": decision.consecutive_failures,
        "error_class": type(exc).__name__,
        "retry_in_seconds": decision.delay_seconds,
    }
    if decision.log_traceback:
        logger.error(event, exc_info=exc, extra=extra)
    else:
        logger.warning(event, extra={**extra, "traceback_suppressed": True})
    return decision.delay_seconds


def note_success(name: str, *, logger: logging.Logger, event: str) -> int:
    """`record_success` plus one INFO line `event` ("recovered") when it ended a streak."""
    previous = record_success(name)
    if previous:
        logger.info(event, extra={"loop": name, "failures_before_recovery": previous})
    return previous
