"""A shared pacer for model calls (T-212, reworked T-215): the agents must not hit the API at once.

One `Pacer` is shared by EVERY agent of both arms (fairness: the same limits, the same queue), and
every model call passes through it:

* at most `limit` calls in flight. `limit` is adaptive (AIMD): it starts at the configured maximum,
  is HALVED on a 429 (never below 1) and raised by 1 after `RAISE_AFTER_SECONDS` without a 429,
  back up to the maximum;
* at least `min_spacing_seconds` between two call starts;
* a global cool-down after a 429 (nothing new starts until it is over);
* priority when several calls wait. The two arms' *checking* turns are EQUAL: a held AgentBoard
  `turn` and the independent agent's cadence wake share the top priority, FIFO between them. Then
  `first`, `state_change`, `status_read`. Within one priority a call that continues a turn (round
  2+) goes before a call that starts one, then FIFO. The order only decides who waits.

A waiting call can give up (`PacerTimeout`) at a deadline the caller sets: a held turn whose lease
can no longer be served, or any other wake that has queued for too long. Waiting is therefore
bounded and never counted as an API failure.

Time comes from the injected `Clock`, so tests run it on a virtual clock. The wait of every call is
returned to the caller, which records it per call (`pacer_wait_ms`): it stays part of the turn's
wall time but is not model latency and not part of the turn's working-time budget.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from .clock import Clock

#: Lower number = served first; equal numbers share a priority (FIFO between them).
PRIORITY: Final[dict[str, int]] = {
    "turn": 0,
    "independent": 0,
    "first": 1,
    "state_change": 2,
    "status_read": 3,
}
#: The priority groups, best first (recorded in `run.json`).
PRIORITY_GROUPS: Final[tuple[tuple[str, ...], ...]] = tuple(
    tuple(kind for kind, rank in PRIORITY.items() if rank == level)
    for level in sorted(set(PRIORITY.values()))
)
#: Without a 429 for this long the concurrency limit is raised by one (up to the maximum).
RAISE_AFTER_SECONDS: Final[float] = 60.0
#: Concurrent 429s of one burst halve the limit once, not once per agent.
HALVE_DEBOUNCE_SECONDS: Final[float] = 5.0


class PacerTimeout(Exception):
    """A call gave up waiting at the pacer (its deadline passed)."""

    def __init__(self, waited_ms: int) -> None:
        super().__init__(f"gave up after {waited_ms} ms at the pacer")
        self.waited_ms = waited_ms


@dataclass(slots=True)
class PacerStats:
    calls: int = 0
    delayed_calls: int = 0
    total_wait_ms: int = 0
    max_wait_ms: int = 0
    max_in_flight: int = 0
    rate_limited: int = 0
    cooldowns: int = 0
    cooldown_seconds: float = 0.0
    gave_up: int = 0
    adjustments: int = 0
    min_limit: int = 0
    limit: int = 0
    max_limit: int = 0

    def line(self) -> str:
        return (
            f"{self.delayed_calls} of {self.calls} model call(s) delayed, total wait "
            f"{self.total_wait_ms / 1000:.1f}s (max {self.max_wait_ms / 1000:.1f}s), "
            f"max {self.max_in_flight} in flight, concurrency limit {self.limit} of "
            f"{self.max_limit} (lowest {self.min_limit}, {self.adjustments} adjustment(s)), "
            f"{self.rate_limited} HTTP 429, {self.cooldowns} cool-down(s) "
            f"({self.cooldown_seconds:.0f}s in total), {self.gave_up} wait(s) given up"
        )


@dataclass(frozen=True, slots=True)
class Permit:
    """A started call. `wait_ms` is how long it waited for its turn at the pacer."""

    wait_ms: int
    started_at: float


@dataclass(order=True, slots=True)
class _Ticket:
    key: tuple[int, int, int]
    label: str = field(compare=False, default="")


class Pacer:
    def __init__(
        self,
        clock: Clock,
        *,
        max_concurrent: int = 4,
        min_spacing_seconds: float = 0.25,
        on_adjust: Callable[[int, int, str], None] | None = None,
    ) -> None:
        self._clock = clock
        self.max_concurrent = max(1, max_concurrent)
        self.limit = self.max_concurrent
        self.min_spacing_seconds = max(0.0, min_spacing_seconds)
        #: Called with (old limit, new limit, reason) at every change of the limit.
        self.on_adjust = on_adjust
        self.stats = PacerStats(
            min_limit=self.limit, limit=self.limit, max_limit=self.max_concurrent
        )
        self._in_flight = 0
        self._last_start = float("-inf")
        self._cooldown_until = float("-inf")
        self._last_429 = float("-inf")
        self._last_change = float("-inf")
        self._waiting: list[_Ticket] = []
        self._seq = 0
        self._changed = asyncio.Event()

    # -- state changes wake every waiter
    def _signal(self) -> None:
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    @property
    def in_flight(self) -> int:
        return self._in_flight

    def _set_limit(self, new: int, reason: str) -> None:
        old = self.limit
        if new == old:
            return
        self.limit = new
        self._last_change = self._clock.monotonic()
        self.stats.adjustments += 1
        self.stats.limit = new
        self.stats.min_limit = min(self.stats.min_limit, new)
        if self.on_adjust is not None:
            with contextlib.suppress(Exception):  # logging must never disturb the pacing
                self.on_adjust(old, new, reason)
        self._signal()

    def _maybe_raise(self) -> None:
        """AIMD, additive part: one more concurrent call after 60 s without a 429 (and 60 s
        since the last change)."""
        if self.limit >= self.max_concurrent:
            return
        now = self._clock.monotonic()
        if now - max(self._last_429, self._last_change) >= RAISE_AFTER_SECONDS:
            self._set_limit(self.limit + 1, "60 s without a 429")

    def cooldown(self, seconds: float) -> None:
        """No new call starts for `seconds` (a 429 asked for it). Cool-downs do not stack: the
        later end wins."""
        now = self._clock.monotonic()
        until = now + max(seconds, 0.0)
        if until > self._cooldown_until:
            self.stats.cooldowns += 1
            self.stats.cooldown_seconds += until - max(now, self._cooldown_until)
            self._cooldown_until = until
            self._signal()

    def note_rate_limited(self) -> None:
        """A 429: AIMD, multiplicative part. The limit is halved (never below 1); the 429s of
        one burst count once."""
        self.stats.rate_limited += 1
        now = self._clock.monotonic()
        burst = now - self._last_429 < HALVE_DEBOUNCE_SECONDS
        self._last_429 = now
        if not burst:
            self._set_limit(max(1, self.limit // 2), "HTTP 429")

    def _earliest_start(self) -> float:
        return max(self._last_start + self.min_spacing_seconds, self._cooldown_until)

    async def acquire(  # noqa: PLR0915 - one wait loop with its guards
        self,
        kind: str,
        *,
        continuing: bool = False,
        label: str = "",
        deadline: float | None = None,
    ) -> Permit:
        """Wait until this call may start; returns the permit (release it when the call ends).
        Raises `PacerTimeout` when `deadline` (a `Clock.monotonic()` value) passes first."""
        began = self._clock.monotonic()
        self._seq += 1
        ticket = _Ticket(
            (PRIORITY.get(kind, len(PRIORITY)), 0 if continuing else 1, self._seq), label
        )
        heapq.heappush(self._waiting, ticket)
        self._signal()  # a new head may change who has to wait
        taken = False
        try:
            while True:
                changed = self._changed
                now = self._clock.monotonic()
                if deadline is not None and now >= deadline:
                    self.stats.gave_up += 1
                    raise PacerTimeout(int((now - began) * 1000))
                self._maybe_raise()
                if self._waiting[0] is ticket and self._in_flight < self.limit:
                    earliest = self._earliest_start()
                    if now >= earliest:
                        heapq.heappop(self._waiting)
                        taken = True
                        break
                    pause = earliest - now
                    if deadline is not None:
                        pause = min(pause, max(deadline - now, 0.0))
                    await self._clock.sleep(pause)
                    continue
                if deadline is None:
                    await changed.wait()
                else:
                    try:
                        await asyncio.wait_for(changed.wait(), timeout=max(deadline - now, 0.001))
                    except TimeoutError:
                        continue
        finally:
            if not taken:
                self._waiting.remove(ticket)
                heapq.heapify(self._waiting)
                self._signal()
        now = self._clock.monotonic()
        self._in_flight += 1
        self._last_start = now
        wait_ms = int((now - began) * 1000)
        stats = self.stats
        stats.calls += 1
        stats.max_in_flight = max(stats.max_in_flight, self._in_flight)
        if wait_ms > 0:
            stats.delayed_calls += 1
            stats.total_wait_ms += wait_ms
            stats.max_wait_ms = max(stats.max_wait_ms, wait_ms)
        self._signal()  # the next waiter re-checks the spacing against the new last start
        return Permit(wait_ms, now)

    def release(self, permit: Permit) -> None:
        del permit
        self._in_flight = max(0, self._in_flight - 1)
        self._signal()


def stagger_offsets(labels: list[str], window_seconds: float) -> dict[str, float]:
    """Start offsets of the first model wake, spread evenly over `window_seconds` in agent order
    (ab-1 at 0 ... the last agent, the independent one, at the end of the window)."""
    count = len(labels)
    if count <= 1 or window_seconds <= 0:
        return dict.fromkeys(labels, 0.0)
    return {label: window_seconds * i / (count - 1) for i, label in enumerate(labels)}
