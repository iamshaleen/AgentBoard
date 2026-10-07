"""The run loop: wake every agent on a fixed cadence, stop on time / cost cap / kill switch.

Wake policy (same for every agent, so token counts stay comparable): every `wake_seconds` the
harness starts ONE LLM turn per agent, concurrently. A turn is bounded by `turn_timeout_seconds`,
which may exceed the wake interval; an agent whose previous turn is still running when its next
wake is due SKIPS that wake (logged and counted as `skipped`, in `wakes.jsonl` and `summary.md`) -
two LLM turns of one agent never run at the same time and a slow agent never delays the others.

Stop conditions: the run time is up; the running cost estimate reached `cost_cap_usd` (agents
stop before their next LLM call); or the kill switch (SIGINT/SIGTERM or the `halt` event) - the
in-flight turns are cancelled. In every case the files are flushed and `summary.md` is written.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .agent import HarnessAgent
from .clock import Clock, SystemClock
from .config import MODEL_ID, AgentSpec, HarnessConfig
from .llm import LLMClient
from .recorder import CostTracker, Recorder, Redactor
from .tools import Toolbox

LlmFactory = Callable[[AgentSpec], LLMClient]


@dataclass(frozen=True, slots=True)
class RunResult:
    reason: str  # completed | cost_cap | killed
    wakes: int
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
        self.cost = CostTracker(cap_usd=cfg.cost_cap_usd, on_reached=lambda: self.stop("cost_cap"))
        self.recorder = Recorder(
            out_dir=cfg.out_dir,
            redact=Redactor(cfg.secrets),
            agents=cfg.agents,
            cost=self.cost,
            echo=echo,
        )
        self.toolboxes = {a.label: Toolbox(a, cfg, self.recorder, clock) for a in cfg.agents}
        self.agents = [
            HarnessAgent(
                a, cfg, llm_for(a), self.toolboxes[a.label], self.recorder, self.cost, clock
            )
            for a in cfg.agents
        ]
        self.inflight: dict[str, asyncio.Task[str]] = {}
        self.wakes = 0

    def stop(self, why: str) -> None:
        if not self.reason:
            self.reason.append(why)
        self.stopping.set()

    def log(self, level: str, message: str) -> None:
        self.recorder.log(level, message, self.clock.utcnow())

    def _on_signal(self, name: str) -> None:
        self.log("WARN", f"{name}: stopping")
        self.kill.set()

    def _dispatch(self) -> None:
        """Start one turn per agent; an agent still in its previous turn skips this wake."""
        self.wakes += 1
        for agent in self.agents:
            label = agent.spec.label
            running = self.inflight.get(label)
            if running is not None and not running.done():
                self.recorder.stats[label].skipped += 1
                self.log(
                    "WARN", f"[{label}] wake {self.wakes} skipped: previous turn still running"
                )
                self.recorder.wake(
                    {
                        "ts": self.clock.utcnow().isoformat(),
                        "agent": label,
                        "kind": agent.spec.kind,
                        "wake": self.wakes,
                        "outcome": "skipped",
                    }
                )
                continue
            self.inflight[label] = asyncio.create_task(agent.wake(self.wakes), name=f"wake-{label}")

    async def _wake_loop(self) -> None:
        t0 = self.clock.monotonic()
        next_wake = 0.0
        while not self.stopping.is_set() and next_wake < self.cfg.run_seconds:
            self._dispatch()
            next_wake += self.cfg.wake_seconds
            if next_wake >= self.cfg.run_seconds:
                break
            delay = t0 + next_wake - self.clock.monotonic()
            if delay > 0:
                await _sleep_or_halt(self.clock, self.stopping, delay)

    async def _drain(self) -> None:
        """Let the last turns finish (bounded by the turn timeout) unless the kill switch fires;
        after a cost-cap stop they wind down by themselves before their next LLM call."""
        kill_waiter = asyncio.ensure_future(self.kill.wait())
        try:
            while any(not t.done() for t in self.inflight.values()) and not self.kill.is_set():
                await asyncio.wait(
                    {*(t for t in self.inflight.values() if not t.done()), kill_waiter},
                    return_when=asyncio.FIRST_COMPLETED,
                )
        finally:
            kill_waiter.cancel()
        if self.kill.is_set():
            self.stop("killed")
            for task in self.inflight.values():
                task.cancel()
        await asyncio.gather(*self.inflight.values(), return_exceptions=True)

    async def run(self, install_signal_handlers: bool) -> RunResult:
        cfg = self.cfg
        started = self.clock.utcnow()
        loop = asyncio.get_running_loop()
        installed: list[signal.Signals] = []
        kill_watcher: asyncio.Future[None] | None = None
        try:
            if install_signal_handlers:
                for sig in (signal.SIGINT, signal.SIGTERM):
                    loop.add_signal_handler(sig, self._on_signal, sig.name)
                    installed.append(sig)
            self.log(
                "INFO",
                f"start: model={MODEL_ID} agents={[a.label for a in cfg.agents]} "
                f"wake={cfg.wake_seconds}s turn_timeout={cfg.turn_timeout_seconds}s "
                f"run={cfg.run_seconds}s cost_cap=${cfg.cost_cap_usd:.2f}",
            )
            for toolbox in self.toolboxes.values():
                await toolbox.setup()
            kill_watcher = asyncio.ensure_future(_set_on(self.kill, lambda: self.stop("killed")))
            await self._wake_loop()
            await self._drain()
            self.stop("completed")  # no-op when something else already stopped the run
            return RunResult(
                self.reason[0], self.wakes, self.cost.total_usd, cfg.out_dir, self.recorder
            )
        finally:
            if kill_watcher is not None:
                kill_watcher.cancel()
            for task in self.inflight.values():
                task.cancel()
            await asyncio.gather(*self.inflight.values(), return_exceptions=True)
            for sig in installed:
                loop.remove_signal_handler(sig)
            final = self.reason[0] if self.reason else "error"
            self.log(
                "INFO",
                f"stop: reason={final} wakes={self.wakes} est_cost=${self.cost.total_usd:.4f}",
            )
            self.recorder.write_summary(
                reason=final, started=started, ended=self.clock.utcnow(), wakes=self.wakes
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
