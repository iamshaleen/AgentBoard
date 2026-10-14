"""One model turn per agent at a time (T-216, DESIGN 10.1, decision D-216).

Run 1 showed an agent running its `first` turn and two held turns at once: the `first` turn's
`whoami` said `my_turn=True`, and by the time it fetched the store the held turns had published and
the leases were gone. Each agent therefore gets ONE `TurnGate`, a priority mutex: at most one model
turn of that agent is past admission at any moment, in both arms. Held turns (`turn`, and the
independent agent's only kind) are admitted first, earliest lease expiry first, then `first`,
`state_change`, `status_read` (the pacer's ranks). A turn that cannot be admitted is never merged
and never dropped silently: it waits, or ends with an explicit outcome (`lease_expired_waiting` /
`skipped_backlog`), or - for a long-running non-held holder - the holder is preempted.

The gate only decides ORDER. It is a pure scheduling helper: it never touches a lease and makes no
model or AgentBoard call. Time comes from the injected `Clock`, so tests run it on a virtual clock.

Leak guard: a turn may be granted at `enqueue` and its task cancelled before the task ever runs; a
coroutine cancelled before its first step runs no `finally`, so the loop adds
`task.add_done_callback(lambda _t: gate.discard(turn))` to every turn task (`discard` is
idempotent).
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from datetime import datetime

from .clock import Clock
from .pacer import PRIORITY
from .tools import TurnState


class GateTimeout(Exception):
    """A turn gave up waiting at the gate (its deadline passed)."""

    def __init__(self, waited_ms: int) -> None:
        super().__init__(f"gave up after {waited_ms} ms at the turn gate")
        self.waited_ms = waited_ms


@dataclass(slots=True, eq=False)
class _Entry:
    turn: TurnState
    #: (priority rank, lease end as epoch seconds or +inf, arrival order): lowest is served first.
    key: tuple[int, float, int]
    task: asyncio.Task[object] | None = None


def _lease_end_epoch(turn: TurnState) -> float:
    if not turn.lease_expires_at:
        return math.inf
    try:
        return datetime.fromisoformat(turn.lease_expires_at).timestamp()
    except ValueError:
        return math.inf


class TurnGate:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._waiting: list[_Entry] = []
        self._holder: _Entry | None = None
        self._seq = 0
        self._changed = asyncio.Event()

    # -- state changes wake every waiter
    def _signal(self) -> None:
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    @property
    def holder(self) -> TurnState | None:
        return self._holder.turn if self._holder is not None else None

    def _find(self, turn: TurnState) -> _Entry | None:
        if self._holder is not None and self._holder.turn.number == turn.number:
            return self._holder
        return next((e for e in self._waiting if e.turn.number == turn.number), None)

    def _grant(self) -> None:
        if self._holder is None and self._waiting:
            best = min(self._waiting, key=lambda e: e.key)
            self._waiting.remove(best)
            self._holder = best
        self._signal()

    # -- the public interface
    def enqueue(self, turn: TurnState) -> None:
        """Join the queue (synchronous, idempotent per `turn.number`). The turn is granted at once
        when the gate is free and nobody better waits."""
        if self._find(turn) is not None:
            return
        self._seq += 1
        key = (PRIORITY.get(turn.kind, len(PRIORITY)), _lease_end_epoch(turn), self._seq)
        self._waiting.append(_Entry(turn, key))
        self._grant()

    def bind(self, turn: TurnState, task: asyncio.Task[object]) -> None:
        """Tell the gate which task runs `turn` (so that a non-held holder can be preempted even
        before it has taken its first step)."""
        entry = self._find(turn)
        if entry is not None:
            entry.task = task

    async def wait(
        self,
        turn: TurnState,
        *,
        deadline: float | None = None,
        preempt_at: float | None = None,
    ) -> int:
        """Wait until `turn` holds the gate; returns the milliseconds waited. Raises `GateTimeout`
        at `deadline` (a `Clock.monotonic()` value) and removes the waiter. At `preempt_at`, if the
        holder is not a held `turn`, the holder's task is cancelled (outcome `preempted`), once."""
        self.enqueue(turn)
        entry = self._find(turn)
        assert entry is not None  # noqa: S101 - just enqueued
        began = self._clock.monotonic()
        preempted = False
        try:
            while True:
                changed = self._changed
                now = self._clock.monotonic()
                waited_ms = int((now - began) * 1000)
                if self._holder is entry:
                    if entry.task is None:
                        entry.task = asyncio.current_task()
                    return waited_ms
                if deadline is not None and now >= deadline:
                    raise GateTimeout(waited_ms)
                if preempt_at is not None and not preempted and now >= preempt_at:
                    preempted = self._preempt_holder()
                timers = [t for t in (deadline, None if preempted else preempt_at) if t is not None]
                future = [t for t in timers if t > now]
                await self._nap(changed, min(future) - now if future else None)
        except BaseException:
            self.discard(turn)
            raise

    def release(self, turn: TurnState) -> None:
        """Give the gate up (no-op unless `turn` holds it); the next waiter is granted."""
        if self._holder is not None and self._holder.turn.number == turn.number:
            self._holder = None
            self._grant()

    def discard(self, turn: TurnState) -> None:
        """Remove a waiter, or release the gate if `turn` holds it. Idempotent."""
        self._waiting = [e for e in self._waiting if e.turn.number != turn.number]
        if self._holder is not None and self._holder.turn.number == turn.number:
            self._holder = None
        self._grant()

    # -- internals
    def _preempt_holder(self) -> bool:
        """Cancel the non-held turn that holds the gate. True when a task was cancelled."""
        holder = self._holder
        if holder is None or holder.turn.kind == "turn":
            return False
        if holder.task is None or holder.task.done() or holder.task is asyncio.current_task():
            return False
        holder.turn.preempted = True
        holder.task.cancel()
        return True

    async def _nap(self, changed: asyncio.Event, delay: float | None) -> None:
        """Sleep until the gate changes or `delay` seconds (clock time) pass."""
        if delay is None:
            await changed.wait()
            return
        settle = getattr(self._clock, "settle", None)
        if settle is not None:  # a virtual clock: let the holder's quick work finish first
            await settle(lambda: self._holder is not None and not changed.is_set())
            if changed.is_set():
                return
        sleeper = asyncio.ensure_future(self._clock.sleep(delay))
        waiter = asyncio.ensure_future(changed.wait())
        try:
            await asyncio.wait({sleeper, waiter}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (sleeper, waiter):
                task.cancel()
            await asyncio.gather(sleeper, waiter, return_exceptions=True)
