"""The run loop: a code-driven, turn-aware scheduler (design S-2, F-2).

One scheduler wakes jobs on fixed cadences from t0 (the moment the store schedule is armed):

* every AgentBoard agent: a **probe** every `probe_seconds` (15 s). The probe is code, no tokens
  (`probe.py`): it reads `whoami(active_only=true)` over MCP and decides whether a model turn
  starts - on the first probe, per held queue turn (regular or verification), or on a goal-status
  change. One model turn per agent at a time (`gate.py`, T-216): held turns first, never two
  turns of one agent at once, never two for one queue.
* every independent agent: one model turn every `ind_wake_seconds` (180 s), skipped if its
  previous turn is still running.
* the control agent (`ab-N` by default, `--control-agent`): additionally a `status_read` model
  turn every `ind_wake_seconds` (the always-LLM policy, an upper bound outside the headline mean).
* the sampler: queue state every `sample_seconds` (10 s) into `queue-samples.jsonl`.

Stop conditions: run time up; the global cost cap; the circuit breaker (a fatal API status, 5
consecutive failed turns, or 8 consecutive empty ones); the kill switch (SIGINT/SIGTERM or the
`halt` event - in-flight turns are cancelled; a second signal exits at once). In every case the
files are flushed, the server snapshots are taken (best effort) and `summary.md` is written. A run
with zero model calls never reports `completed`.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from .agent import AgentRunner
from .clock import Clock, SystemClock
from .config import (
    CONSECUTIVE_FAILURE_LIMIT,
    DEAF_AGENTS_STOP,
    EMPTY_TURN_LIMIT,
    HELD_PREEMPT_LEASE_SECONDS,
    LEASE_ABANDON_MARGIN_SECONDS,
    MAX_ADMISSION_DEFERRALS,
    MODEL_ID,
    QUEUE_WAIT_CAP_SECONDS,
    RATE_LIMIT_BACKOFF_SECONDS,
    RATE_LIMIT_COOLDOWN_SECONDS,
    RATE_LIMIT_RETRIES,
    TRANSIENT_STREAK_FAILURES,
    TRANSIENT_STREAK_SECONDS,
    TURN_RETRY_MIN_LEASE_SECONDS,
    AgentSpec,
    HarnessConfig,
)
from .evidence import Evidence, PreflightError, expected_consensus, projected_cost_usd
from .gate import TurnGate
from .llm import LLMClient
from .pacer import PRIORITY_GROUPS, RAISE_AFTER_SECONDS, Pacer, stagger_offsets
from .probe import AbProbe
from .recorder import CostTracker, Recorder, Redactor, safe_exc
from .tools import Toolbox, TurnState

LlmFactory = Callable[[AgentSpec], LLMClient]
KILLED_EXIT_CODE = 130
#: Outcomes of a held turn that are worth one more try inside the lease (CR-LT-28).
NEUTRAL_OUTCOMES = frozenset(
    {
        "stopped",
        "killed",
        "agent_cap",
        # local queue waits and merges are never API failures (T-215)
        "skipped_backlog",
        "lease_expired_waiting",
        "coalesced",
        "skipped",
        # a turn gate outcome is no API failure either (T-216)
        "superseded",
        "preempted",
    }
)
RERUN_OUTCOMES = frozenset({"error", "timeout", "transient", "refusal", "max_tokens"})
FINALIZE_TIMEOUT_SECONDS = 30.0


@dataclass(frozen=True, slots=True)
class RunResult:
    #: completed | cost_cap | killed | llm_error | errors | no_progress | preflight_failed |
    #: no_model_calls | agents_deaf
    reason: str
    turns: int
    cost_usd: float
    out_dir: Path
    recorder: Recorder


async def _sleep_or_halt(clock: Clock, halt: asyncio.Event, seconds: float) -> None:
    sleeper = asyncio.ensure_future(clock.sleep(seconds))
    waiter = asyncio.ensure_future(halt.wait())
    try:
        await asyncio.wait({sleeper, waiter}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (sleeper, waiter):
            task.cancel()
        await asyncio.gather(sleeper, waiter, return_exceptions=True)


async def _set_on(event: asyncio.Event, action: Callable[[], None]) -> None:
    await event.wait()
    action()


@dataclass(slots=True)
class _Job:
    name: str
    interval: float
    next_at: float
    action: Callable[[], None]


@dataclass(slots=True)
class _Flags:
    capped: set[str] = field(default_factory=set)
    deaf: set[str] = field(default_factory=set)


class _Run:
    """State of one run; `run_harness` is its only public entry point."""

    def __init__(
        self,
        cfg: HarnessConfig,
        llm_for: LlmFactory,
        clock: Clock,
        kill: asyncio.Event,
        echo: bool,
    ) -> None:
        self.cfg = cfg
        self.clock = clock
        self.kill = kill  # the kill switch: set it (or send SIGINT/SIGTERM) to stop
        self.stopping = asyncio.Event()  # set by ANY stop reason
        self.reason: list[str] = []  # first stop reason wins
        self.flags = _Flags()
        self.cost = CostTracker(
            cap_usd=cfg.cost_cap_usd,
            agent_cap_usd=cfg.agent_cap_usd,
            on_cap=lambda: self.stop("cost_cap"),
            on_agent_cap=self._agent_capped,
        )
        self.recorder = Recorder(
            out_dir=cfg.out_dir,
            redact=Redactor(cfg.secrets),
            agents=cfg.agents,
            cost=self.cost,
            mode=cfg.mode,
            echo=echo,
        )
        self.toolboxes = {a.label: Toolbox(a, cfg, self.recorder, clock) for a in cfg.agents}
        # ONE pacer for every agent of both arms (fairness), and one stagger plan.
        self.pacer = Pacer(
            clock,
            max_concurrent=cfg.max_concurrent_llm_calls,
            min_spacing_seconds=cfg.min_llm_call_spacing_ms / 1000.0,
            on_adjust=self._pacing_adjusted,
        )
        #: label -> (turn, task) of the newest state_change turn (coalescing, T-215)
        self.pending_state: dict[str, tuple[TurnState, asyncio.Task[object]]] = {}
        #: ONE model turn per agent at a time (T-216): every turn of an agent passes its gate.
        self.gates = {a.label: TurnGate(clock) for a in cfg.agents}
        self.offsets = stagger_offsets([a.label for a in cfg.agents], cfg.start_stagger_seconds)
        self.runners = {
            a.label: AgentRunner(
                a,
                cfg,
                llm_for(a),
                self.toolboxes[a.label],
                self.recorder,
                self.cost,
                clock,
                self._on_fatal,
                self.pacer,
                self.gates[a.label],
                self._held_found,
            )
            for a in cfg.agents
        }
        self.probes = {
            a.label: AbProbe(cfg, self.toolboxes[a.label], self.recorder, clock)
            for a in cfg.agents
            if a.kind == "ab"
        }
        self.evidence = Evidence(cfg, self.recorder, clock, self.toolboxes)
        self.tasks: set[asyncio.Task[object]] = set()
        self.slots: dict[tuple[str, str], asyncio.Task[object]] = {}
        self.aux: dict[str, asyncio.Task[object]] = {}
        self.consecutive_failures = 0
        #: Consecutive turns that produced nothing (CR-LT-39).
        self.empty_turns = 0
        #: Sustained transient API failures: failed turns since the last success, and since when.
        self.transient_failures = 0
        self.transient_since: float | None = None
        #: (agent, slot) -> kind of the turn in that slot (a held `turn` outranks `state_change`).
        self.slot_kind: dict[tuple[str, str], str] = {}
        #: (agent, slot) -> the turn in that slot (to see whether a state_change has begun)
        self.slot_turn: dict[tuple[str, str], TurnState] = {}
        self.t0 = 0.0
        self.setup_done = False
        self.started = False

    # ------------------------------------------------------------------ stop / signals
    def stop(self, why: str) -> None:
        if not self.reason:
            self.reason.append(why)
        self.stopping.set()

    def log(self, level: str, message: str) -> None:
        self.recorder.log(level, message, self.clock.utcnow())

    def _on_signal(self, name: str) -> None:
        if self.kill.is_set():  # second signal: do not wait for a drain that may hang
            self.log("WARN", f"{name}: second signal, exiting now")
            self.recorder.flush()
            os._exit(KILLED_EXIT_CODE)
        self.log("WARN", f"{name}: stopping")
        self.kill.set()

    def _agent_capped(self, label: str) -> None:
        if label not in self.flags.capped:
            self.flags.capped.add(label)
            self.log("WARN", f"[{label}] agent spend sub-cap reached (agent_cap): it stops")

    def _on_fatal(self, label: str, status: int) -> None:
        self.log("ERROR", f"[{label}] API HTTP {status}: systematic failure, stopping the run")
        self.stop("llm_error")

    def _note_outcome(self, outcome: str, *, empty: bool = False) -> None:
        """Circuit breaker. Hard failures (`error`, `timeout`): 5 in a row across agents stop the
        run. Transient API failures (429/529/5xx/connection, already retried): only a SUSTAINED
        streak - at least 5 failed turns with no success in between over at least 120 s - stops
        it, so five agents failing at the same instant do not (CR-LT-26)."""
        now = self.clock.monotonic()
        if empty:
            self.empty_turns += 1
            if self.empty_turns >= EMPTY_TURN_LIMIT:
                self.log(
                    "ERROR", f"{self.empty_turns} consecutive turns produced nothing: stopping"
                )
                self.stop("no_progress")
        elif outcome == "ok":
            self.empty_turns = 0
        if outcome == "transient":
            if self.transient_since is None:
                self.transient_since = now
            self.transient_failures += 1
            if (
                self.transient_failures >= TRANSIENT_STREAK_FAILURES
                and now - self.transient_since >= TRANSIENT_STREAK_SECONDS
            ):
                self.log(
                    "ERROR",
                    f"{self.transient_failures} transient API failures over "
                    f"{now - self.transient_since:.0f}s without a success: stopping",
                )
                self.stop("errors")
        elif outcome in {"error", "timeout"}:
            self.consecutive_failures += 1
            if self.consecutive_failures >= CONSECUTIVE_FAILURE_LIMIT:
                self.log("ERROR", f"{self.consecutive_failures} consecutive failed turns: stopping")
                self.stop("errors")
        elif outcome not in NEUTRAL_OUTCOMES:
            self.consecutive_failures = 0
            self.transient_failures = 0
            self.transient_since = None

    # ------------------------------------------------------------------ dispatching
    def _spawn(self, coro: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        task = asyncio.ensure_future(coro)
        task.set_name(name)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def _running(self, label: str, slot: str) -> bool:
        task = self.slots.get((label, slot))
        return task is not None and not task.done()

    @staticmethod
    def _slot(kind: str, slug: str | None) -> str:
        """Slots: a held `turn` has its own per queue (`h:<slug>`), so starting it never displaces
        the state_change that is still running on that queue (`q:<slug>`); `first` and
        `status_read` share `all` and may run beside a queue turn (they only read)."""
        if not slug:
            return "all"
        return f"h:{slug}" if kind == "turn" else f"q:{slug}"

    def _running_kind(self, label: str, slug: str) -> str | None:
        """Kind of the model turn running for this queue (`turn` / `state_change`), or None."""
        if self._running(label, f"h:{slug}"):
            return "turn"
        slot = f"q:{slug}"
        return self.slot_kind.get((label, slot)) if self._running(label, slot) else None

    def _start_turn(
        self,
        label: str,
        kind: str,
        *,
        slug: str | None = None,
        turn_kind: str | None = None,
        lease_expires_at: str | None = None,
        change: tuple[str, str] | None = None,
    ) -> None:
        if self.stopping.is_set() or self.kill.is_set() or label in self.flags.capped:
            return
        slot = self._slot(kind, slug)
        stats = self.recorder.stats[label]
        blockers = [slot]
        if kind == "turn":
            queue_slot = f"q:{slug}"
            if self._running(label, queue_slot) and self.slot_kind.get((label, queue_slot)) == (
                "state_change"
            ):
                self._preempt_state_change(label, queue_slot, slug or "")
        elif kind == "state_change" and slug:
            blockers.append(f"h:{slug}")  # not beside a held turn of the same queue
        if any(self._running(label, b) for b in blockers):
            stats.skipped += 1
            self.log("WARN", f"[{label}] {kind} turn skipped: previous turn still running")
            self.recorder.activity(
                label,
                "WAKE",
                f"{kind} wake skipped: the previous turn is still running",
                self.clock.utcnow(),
            )
            self.recorder.wake(
                {
                    "ts": self.clock.utcnow().isoformat(),
                    "agent": label,
                    "arm": stats.spec.kind,
                    "kind": kind,
                    "queue": slug,
                    "outcome": "skipped",
                }
            )
            return
        runner = self.runners[label]
        merged = False
        if kind == "state_change":
            # At most ONE pending state_change per agent: a newer one replaces an older one that
            # has not made its first model call yet; the survivor then covers every product.
            previous = self.pending_state.get(label)
            if previous is not None and not previous[1].done() and not previous[0].began:
                previous[0].coalesced = True
                self.recorder.stats[label].coalesced += 1
                previous[1].cancel()
                merged = True
                self.log(
                    "WARN",
                    f"[{label}] coalesced: the pending state_change turn #{previous[0].number} "
                    f"is replaced by a newer one (it now covers every product)",
                )
                self.recorder.activity(
                    label,
                    "WAKE",
                    f"coalesced: pending state_change turn #{previous[0].number} replaced by a "
                    "newer goal change; one turn reads every product",
                    self.clock.utcnow(),
                )
        turn = runner.new_turn(
            kind,
            queue=None if merged else slug,
            turn_kind=turn_kind,
            lease_expires_at=lease_expires_at,
        )
        # Join the agent's turn gate BEFORE the task exists: a held turn started by an admission
        # check outranks the turn that is deferring and re-enqueues behind it.
        gate = self.gates[label]
        gate.enqueue(turn)
        holder = gate.holder
        if holder is not None and holder is not turn:
            self.recorder.activity(
                label,
                "QUEUED",
                f"turn #{turn.number} [{kind}] waits: turn #{holder.number} [{holder.kind}] is "
                "running (one model turn per agent)",
                self.clock.utcnow(),
            )
        self.slot_kind[(label, slot)] = kind
        self.slot_turn[(label, slot)] = turn
        coro = self._turn_task(label, runner, turn, None if merged else change)
        try:
            task = self._spawn(coro, f"turn-{label}-{kind}-{slug}")
        except BaseException:
            coro.close()
            gate.discard(turn)  # the entry must not hold the gate of an agent that has no task
            raise
        gate.bind(turn, task)
        # a task cancelled before its first step runs no `finally`: this callback always runs
        task.add_done_callback(partial(self._turn_done, gate, runner, turn))
        self.slots[(label, slot)] = task
        if kind == "state_change":
            self.pending_state[label] = (turn, task)

    def _preempt_state_change(self, label: str, queue_slot: str, slug: str) -> None:
        """A held turn does not wait behind a read-only state_change that has not made its model
        call yet: that one is cancelled (outcome `preempted`). One that is already running is left
        alone; the held turn waits for it at the turn gate (and cancels it there if the lease runs
        short). A state_change that is itself deferring - it started this held turn from its own
        admission check - is never cancelled by itself: it just waits behind it."""
        running = self.slot_turn.get((label, queue_slot))
        task = self.slots.get((label, queue_slot))
        if running is None or task is None or running.began or task is asyncio.current_task():
            return
        running.preempted = True
        self.log("WARN", f"[{label}] state_change on {slug} preempted by a held turn")
        self.recorder.activity(
            label,
            "WAKE",
            f"state_change turn on {slug} cancelled: a held turn outranks it",
            self.clock.utcnow(),
        )
        task.cancel()

    def _turn_done(
        self, gate: TurnGate, runner: AgentRunner, turn: TurnState, task: asyncio.Task[object]
    ) -> None:
        """Always runs when a turn task ends: free the gate, and give a task that was cancelled
        before its first step (so `run` never wrote anything) its wake row."""
        gate.discard(turn)
        if task.cancelled():
            with contextlib.suppress(Exception):  # the recorder may already be closed
                runner.record_unstarted(turn)

    def _held_found(self, label: str, me: dict[str, Any]) -> None:
        """An admission check (`AgentRunner._admit`) saw a lease: start the held turn(s) the probe
        has not started yet. `claim` is the same check-and-add the probe uses, so a lease is
        never dispatched twice."""
        probe = self.probes.get(label)
        if probe is None:
            return
        for membership in me.get("memberships", []):
            worker = membership.get("worker") if isinstance(membership, dict) else None
            if not isinstance(worker, dict) or worker.get("is_my_turn") is not True:
                continue
            dispatch = probe.claim(
                str(membership.get("queue_id")), worker, lambda s: self._running_kind(label, s)
            )
            if dispatch is not None:
                self._start_turn(
                    label,
                    "turn",
                    slug=dispatch.slug,
                    turn_kind=dispatch.turn_kind,
                    lease_expires_at=dispatch.lease_expires_at,
                )

    async def _turn_task(
        self,
        label: str,
        runner: AgentRunner,
        turn: TurnState,
        change: tuple[str, str] | None,
    ) -> None:
        outcome = await runner.run(turn, change=change)
        self._note_outcome(outcome, empty=turn.empty)
        if await self._maybe_rerun(runner, turn, outcome):
            return
        probe = self.probes.get(label)
        if probe is not None and turn.queue is not None and not self.stopping.is_set():
            with contextlib.suppress(Exception):
                await probe.refresh_baseline(turn.queue)

    async def _maybe_rerun(self, runner: AgentRunner, turn: TurnState, outcome: str) -> bool:
        """A held `turn` that failed before publishing is run once more if the lease has time
        left (CR-LT-28): the lease would otherwise be wasted and counted as a miss."""
        if (
            turn.kind != "turn"
            or turn.retry
            or turn.published
            or outcome not in RERUN_OUTCOMES
            or self.stopping.is_set()
            or turn.queue is None
            or turn.lease_expires_at is None
        ):
            return False
        try:
            expires = datetime.fromisoformat(turn.lease_expires_at)
        except ValueError:
            return False
        remaining = (expires - self.clock.utcnow()).total_seconds()
        if remaining <= TURN_RETRY_MIN_LEASE_SECONDS:
            return False
        self.log(
            "WARN",
            f"[{runner.spec.label}] turn on {turn.queue} ended {outcome} with {remaining:.0f}s of "
            "lease left: running it once more",
        )
        again = runner.new_turn(
            "turn",
            queue=turn.queue,
            turn_kind=turn.turn_kind,
            lease_expires_at=turn.lease_expires_at,
        )
        again.retry = True
        second = await runner.run(again)
        self._note_outcome(second, empty=again.empty)
        probe = self.probes.get(runner.spec.label)
        if probe is not None and not self.stopping.is_set():
            with contextlib.suppress(Exception):
                await probe.refresh_baseline(turn.queue)
        return True

    def _pacing_adjusted(self, old: int, new: int, reason: str) -> None:
        """AIMD change of the concurrency limit: log it everywhere (T-215)."""
        now = self.clock.utcnow()
        text = f"pacing_adjusted: concurrency limit {old} -> {new} ({reason})"
        self.log("WARN" if new < old else "INFO", text)
        self.recorder.activity("pacer", "PACING", text, now)
        self.recorder.rate_limit(
            {
                "ts": now.isoformat(),
                "type": "pacing_adjusted",
                "from": old,
                "to": new,
                "reason": reason,
            }
        )

    def _probe_job(self, label: str) -> None:
        running = self.aux.get(f"probe-{label}")
        if running is not None and not running.done():
            self.recorder.stats[label].probes_skipped += 1
            return
        self.aux[f"probe-{label}"] = self._spawn(self._probe(label), f"probe-{label}")

    async def _probe(self, label: str) -> None:
        probe = self.probes[label]
        try:
            dispatches = await probe.poll(lambda slug: self._running_kind(label, slug))
        except Exception as exc:  # a probe must never kill the run
            self.recorder.stats[label].probe_errors += 1
            self.log("WARN", f"[{label}] probe crashed: {safe_exc(exc)}")
            return
        mcp = self.toolboxes[label].mcp
        stats = self.recorder.stats[label]
        if mcp is not None:
            stats.mcp_reopens = mcp.reopens
        if stats.deaf and label not in self.flags.deaf:
            self.flags.deaf.add(label)
            if len(self.flags.deaf) >= DEAF_AGENTS_STOP:
                self.log("ERROR", f"agents deaf for more than one lease: {sorted(self.flags.deaf)}")
                self.stop("agents_deaf")
        for d in dispatches:
            if d.kind == "first":
                continue  # the first model wake is scheduled at the agent's stagger offset
            self._start_turn(
                label,
                d.kind,
                slug=d.slug,
                turn_kind=d.turn_kind,
                lease_expires_at=d.lease_expires_at,
                change=d.change,
            )

    def _sample_job(self) -> None:
        running = self.aux.get("sample")
        if running is None or running.done():
            self.aux["sample"] = self._spawn(self.evidence.sample_queues(), "sample")

    # ------------------------------------------------------------------ schedule
    def _jobs(self) -> list[_Job]:
        cfg = self.cfg
        jobs: list[_Job] = []
        for spec in cfg.agents:
            label = spec.label
            offset = self.offsets[label]
            if spec.kind == "ab":
                # Stagger: only the FIRST model wake is offset; the code probe starts at once and a
                # held turn (or a goal change) is started by the probe whenever it is seen, so a
                # lease is never delayed by the stagger (only by the pacer's short waits).
                jobs.append(
                    _Job(
                        f"first-{label}",
                        float("inf"),
                        offset,
                        partial(self._start_turn, label, "first"),
                    )
                )
                jobs.append(
                    _Job(
                        f"probe-{label}",
                        cfg.probe_seconds,
                        0.0,
                        partial(self._probe_job, label),
                    )
                )
                if label == cfg.control_agent:
                    jobs.append(
                        _Job(
                            f"status-{label}",
                            cfg.ind_wake_seconds,
                            cfg.ind_wake_seconds,
                            partial(self._start_turn, label, "status_read"),
                        )
                    )
            else:
                jobs.append(
                    _Job(
                        f"wake-{label}",
                        cfg.ind_wake_seconds,
                        offset,
                        partial(self._start_turn, label, "independent"),
                    )
                )
        if cfg.ab_agents:
            jobs.append(_Job("sample", cfg.sample_seconds, 0.0, self._sample_job))
        return jobs

    async def _settle(self) -> None:
        """Test seam: a virtual clock lets in-flight work run before it jumps the time."""
        settle = getattr(self.clock, "settle", None)
        if settle is not None:
            await settle(lambda: any(not t.done() for t in self.tasks))

    async def _schedule_loop(self) -> None:
        end = self.cfg.run_seconds
        jobs = self._jobs()
        while not self.stopping.is_set():
            pending = [j.next_at for j in jobs if j.next_at < end]
            target = min([*pending, end])
            delay = self.t0 + target - self.clock.monotonic()
            if delay > 0:
                await self._settle()
                await _sleep_or_halt(self.clock, self.stopping, delay)
            if self.stopping.is_set() or target >= end:
                break
            elapsed = self.clock.monotonic() - self.t0
            for job in jobs:
                if job.next_at <= elapsed:
                    job.action()
                    job.next_at += job.interval
                    while job.next_at <= elapsed:  # a late wake does not queue a backlog
                        job.next_at += job.interval

    async def _drain(self) -> None:
        """Let the last turns finish (each is bounded by the turn timeout) unless the kill switch
        fires; after a cost-cap stop they wind down by themselves before their next LLM call."""
        kill_waiter = asyncio.ensure_future(self.kill.wait())
        try:
            while not self.kill.is_set():
                live = {t for t in self.tasks if not t.done()}
                if not live:
                    break
                await asyncio.wait({*live, kill_waiter}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            kill_waiter.cancel()
        if self.kill.is_set():
            self.stop("killed")
            for task in list(self.tasks):
                task.cancel()
        await asyncio.gather(*list(self.tasks), return_exceptions=True)

    # ------------------------------------------------------------------ the run
    def _summary_flags(self) -> list[str]:  # noqa: PLR0912 - a flat list of independent checks
        flags: list[str] = []
        stats = list(self.recorder.stats.values())
        aborted = sum(s.aborted_turns for s in stats)
        if aborted:
            flags.append(
                f"ABORTED TURNS: {aborted} (usage of the in-flight call unknown; a conservative "
                "estimate was charged: totals for those turns are estimates)"
            )
        if self.flags.capped:
            flags.append(f"agent_cap: {sorted(self.flags.capped)} reached the per-agent sub-cap")
        if any(s.max_tokens_stops for s in stats):
            flags.append(
                f"max_tokens stops: {sum(s.max_tokens_stops for s in stats)} "
                f"(truncated tool calls not executed: {sum(s.truncated_tool_calls for s in stats)})"
            )
        if any(s.refusals for s in stats):
            flags.append(f"refusals: {sum(s.refusals for s in stats)}")
        if self.flags.deaf or any(s.deaf for s in stats):
            deaf = sorted({*self.flags.deaf, *(s.spec.label for s in stats if s.deaf)})
            flags.append(
                f"AGENT DEAF: {deaf} could not read their turns for more than one lease "
                "(no turns started: the AgentBoard arm is under-counted)"
            )
        for s in stats:
            if s.mcp_reopens:
                flags.append(f"MCP session reopened {s.mcp_reopens}x: {s.spec.label}")
        damage = self.damage()
        if damage:
            flags.append(f"ARM DAMAGED: {damage}")
        total = {
            name: sum(getattr(s, name) for s in stats)
            for name in (
                "blocked_calls",
                "free_text_publishes",
                "retries",
                "transient_turns",
                "truncated_results",
            )
        }
        if total["blocked_calls"]:
            flags.append(
                f"blocked_tool_call: {total['blocked_calls']} call(s) to AgentBoard tools outside "
                "the allowed five (not declared to the model; refused at dispatch)"
            )
        if self.cfg.allow_mutating_tools:
            flags.append("--allow-mutating-tools: the state-changing AgentBoard tools were usable")
        if self.cfg.declare_all_mcp_tools:
            flags.append(
                "all 17 MCP tools declared (sensitivity: the run-1 surface; the twelve outside "
                "the five are still refused)"
            )
        if total["free_text_publishes"]:
            flags.append(
                f"published_free_text: {total['free_text_publishes']} publish(es) carried free text"
            )
        if total["retries"] or total["transient_turns"]:
            flags.append(
                f"transient API failures: {total['retries']} retried, "
                f"{total['transient_turns']} turn(s) lost"
            )
        if total["truncated_results"]:
            flags.append(f"MCP results truncated at the size budget: {total['truncated_results']}")
        queue = {
            name: sum(getattr(s, name) for s in stats)
            for name in ("dropped_backlog", "lease_missed_waiting", "coalesced")
        }
        if any(queue.values()):
            flags.append(
                f"queue waits: {queue['lease_missed_waiting']} held lease turn(s) abandoned "
                f"while waiting (lease_expired_waiting), {queue['dropped_backlog']} wake(s) "
                f"dropped after queuing too long (skipped_backlog), {queue['coalesced']} "
                "state_change turn(s) merged (coalesced); none counts toward the breaker"
            )
        gate = {
            name: sum(getattr(s, name) for s in stats)
            for name in ("superseded", "preempted", "admission_deferrals", "admission_checks")
        }
        if any(gate.values()):
            flags.append(
                f"turn gate: {gate['superseded']} held turn(s) superseded (lease already used), "
                f"{gate['preempted']} non-held turn(s) preempted for a held turn, "
                f"{gate['admission_deferrals']} admission deferral(s) behind a lease over "
                f"{gate['admission_checks']} admission check(s); none counts toward the breaker"
            )
        refused = sum(s.beliefs_refused for s in stats)
        if refused:
            flags.append(
                f"belief_refused: {refused} report_belief call(s) refused (not observed in the "
                "turn / duplicate / null price); none reached beliefs.jsonl"
            )
        over = self.cost.total_usd - self.cost.cap_usd
        if over > 0:
            flags.append(f"cap overshoot: ${over:.4f} above the global cap")
        if self.cfg.mcp_tools is not None:
            flags.append(
                f"MCP tool allowlist in force (sensitivity run): {sorted(self.cfg.mcp_tools)}"
            )
        return flags

    def damage(self) -> dict[str, dict[str, str]]:
        """`arm damaged` findings of the probes' tripwire, per agent (empty when none)."""
        return {label: dict(p.damage) for label, p in self.probes.items() if p.damage}

    def _warn_if_no_consensus_round(self) -> None:
        """DESIGN 11.2: with many agents a consensus round takes minutes; say so at the start."""
        consensus = expected_consensus(self.cfg)
        if consensus is not None and not consensus["fits_run"]:
            self.log(
                "WARN",
                f"consensus: {consensus['members']} agents seat {consensus['validators']} "
                f"validators and need {consensus['required']} agrees, about "
                f"{consensus['round_seconds_est']} s after a claim; this run lasts "
                f"{self.cfg.run_seconds:g} s, so no round is expected to finish",
            )

    async def run(self, install_signal_handlers: bool) -> RunResult:
        cfg = self.cfg
        started = self.clock.utcnow()
        loop = asyncio.get_running_loop()
        installed: list[signal.Signals] = []
        # The kill watcher exists before setup: a signal during setup starts no turn.
        kill_watcher = asyncio.ensure_future(_set_on(self.kill, lambda: self.stop("killed")))
        try:
            if install_signal_handlers:
                for sig in (signal.SIGINT, signal.SIGTERM):
                    loop.add_signal_handler(sig, self._on_signal, sig.name)
                    installed.append(sig)
            self.log(
                "INFO",
                f"start: mode={cfg.mode} model={MODEL_ID} agents={[a.label for a in cfg.agents]} "
                f"probe={cfg.probe_seconds}s ind_wake={cfg.ind_wake_seconds}s "
                f"turn_timeout={cfg.turn_timeout_seconds}s run={cfg.run_seconds}s "
                f"cost_cap=${cfg.cost_cap_usd:.2f} agent_cap=${cfg.agent_cap_usd:.2f} "
                f"projected=${projected_cost_usd(cfg):.2f}",
            )
            self._warn_if_no_consensus_round()
            for toolbox in self.toolboxes.values():
                await toolbox.setup()
            for runner in self.runners.values():
                runner.prepare()
            self.setup_done = True
            if not self.stopping.is_set():
                try:
                    await self.evidence.preflight()
                    await self.evidence.arm_store()
                except PreflightError as exc:
                    self.log("ERROR", f"run not started: {exc}")
                    self.stop("preflight_failed")
            if not self.stopping.is_set():
                self.started = True
                self.t0 = self.clock.monotonic()
                self.recorder.activity_log.t0 = self.clock.utcnow()
                self.evidence.write_run_json(
                    self.clock.utcnow(),
                    pacing={
                        "start_stagger_seconds": cfg.start_stagger_seconds,
                        "stagger_offsets_seconds": self.offsets,
                        "max_concurrent_llm_calls": cfg.max_concurrent_llm_calls,
                        "min_llm_call_spacing_ms": cfg.min_llm_call_spacing_ms,
                        # equal priorities share a group (FIFO between them), best group first
                        "priority_order": [list(group) for group in PRIORITY_GROUPS],
                        "adaptive_pacing": {
                            "start_limit": cfg.max_concurrent_llm_calls,
                            "on_429": "halve (min 1), once per burst",
                            "raise_after_seconds": RAISE_AFTER_SECONDS,
                            "raise_step": 1,
                        },
                        "turns_per_agent": "one at a time (T-216)",
                        "held_preempt_lease_seconds": HELD_PREEMPT_LEASE_SECONDS,
                        "max_admission_deferrals": MAX_ADMISSION_DEFERRALS,
                        "turn_timeout_counts": "working time only (model + tools + backoffs)",
                        "queue_wait_cap_seconds": QUEUE_WAIT_CAP_SECONDS,
                        "lease_abandon_margin_seconds": LEASE_ABANDON_MARGIN_SECONDS,
                        "rate_limit_retries": RATE_LIMIT_RETRIES,
                        "rate_limit_backoff_seconds": list(RATE_LIMIT_BACKOFF_SECONDS),
                        "rate_limit_cooldown_seconds": RATE_LIMIT_COOLDOWN_SECONDS,
                    },
                )
                self.recorder.declared = self.evidence.declared_line()
                await self._schedule_loop()
                await self._drain()
            calls = sum(s.llm_calls for s in self.recorder.stats.values())
            self.stop("completed" if calls else "no_model_calls")  # no-op if already stopped
            return RunResult(
                self.reason[0],
                sum(s.turns for s in self.recorder.stats.values()),
                self.cost.total_usd,
                cfg.out_dir,
                self.recorder,
            )
        finally:
            kill_watcher.cancel()
            for task in list(self.tasks):
                task.cancel()
            await asyncio.gather(*list(self.tasks), return_exceptions=True)
            for sig in installed:
                loop.remove_signal_handler(sig)
            final = self.reason[0] if self.reason else "error"
            if self.started:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self.evidence.finalize(), FINALIZE_TIMEOUT_SECONDS)
            ended = self.clock.utcnow()
            self.log(
                "INFO",
                f"stop: reason={final} est_cost=${self.cost.total_usd:.4f}",
            )
            self.evidence.finish_run_json(final, ended, damaged=self.damage())
            self.recorder.pacing = self.pacer.stats.line()
            self.recorder.write_summary(
                reason=final,
                started=started,
                ended=ended,
                turns=sum(s.turns for s in self.recorder.stats.values()),
                flags=self._summary_flags(),
            )
            self.recorder.close()
            for toolbox in self.toolboxes.values():
                with contextlib.suppress(Exception):
                    await toolbox.aclose()


async def run_harness(
    cfg: HarnessConfig,
    llm_for: LlmFactory,
    *,
    clock: Clock | None = None,
    halt: asyncio.Event | None = None,
    install_signal_handlers: bool = False,
    echo: bool = False,
) -> RunResult:
    """Run the whole test. `halt` is the kill switch (an event the caller may set); with
    `install_signal_handlers` SIGINT/SIGTERM set it too."""
    run = _Run(cfg, llm_for, clock or SystemClock(), halt or asyncio.Event(), echo)
    return await run.run(install_signal_handlers)
