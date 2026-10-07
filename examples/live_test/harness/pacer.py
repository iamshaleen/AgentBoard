"""A shared pacer for model calls (T-212): the agents must not hit the API all at once.

One `Pacer` is shared by EVERY agent of both arms (fairness: the same limits, the same queue), and
every model call passes through it:

* at most `max_concurrent` calls in flight;
* at least `min_spacing_seconds` between two call starts;
* a global cool-down after a 429 (nothing new starts until it is over);
* priority when several calls wait: a held AgentBoard `turn` first (its lease is running), then a
  `first` wake, a `state_change`, a `status_read`, and last the independent agent's wake. Within one
  priority a call that continues a turn (round 2+) goes before a call that starts one, then FIFO.
  The order is the same for both arms; it only decides who waits, never who is skipped.

Time comes from the injected `Clock`, so tests run it on a virtual clock. The wait of every call is
returned to the caller, which records it per call (`pacer_wait_ms`): it stays part of the turn's
wall time but is not model latency, so the analysis can leave it out of turn-time percentiles.
"""

from __future__ import annotations

import asyncio
import heapq
from dataclasses import dataclass, field
from typing import Final

from .clock import Clock

#: Lower number = served first.
PRIORITY: Final[dict[str, int]] = {
    "turn": 0,
    "first": 1,
    "state_change": 2,
    "status_read": 3,
    "independent": 4,
}
PRIORITY_ORDER: Final[tuple[str, ...]] = tuple(sorted(PRIORITY, key=PRIORITY.__getitem__))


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

    def line(self) -> str:
        return (
            f"{self.delayed_calls} of {self.calls} model call(s) delayed, total wait "
            f"{self.total_wait_ms / 1000:.1f}s (max {self.max_wait_ms / 1000:.1f}s), "
            f"max {self.max_in_flight} in flight, {self.rate_limited} HTTP 429, "
            f"{self.cooldowns} cool-down(s) ({self.cooldown_seconds:.0f}s in total)"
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
        max_concurrent: int = 2,
        min_spacing_seconds: float = 1.0,
    ) -> None:
        self._clock = clock
        self.max_concurrent = max(1, max_concurrent)
        self.min_spacing_seconds = max(0.0, min_spacing_seconds)
        self.stats = PacerStats()
        self._in_flight = 0
        self._last_start = float("-inf")
        self._cooldown_until = float("-inf")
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
        self.stats.rate_limited += 1

    def _earliest_start(self) -> float:
        return max(self._last_start + self.min_spacing_seconds, self._cooldown_until)

    async def acquire(self, kind: str, *, continuing: bool = False, label: str = "") -> Permit:
        """Wait until this call may start; returns the permit (release it when the call ends)."""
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
                is_head = self._waiting[0] is ticket
                if is_head and self._in_flight < self.max_concurrent:
                    earliest = self._earliest_start()
                    if now >= earliest:
                        heapq.heappop(self._waiting)
                        taken = True
                        break
                    await self._clock.sleep(earliest - now)
                    continue
                await changed.wait()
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
