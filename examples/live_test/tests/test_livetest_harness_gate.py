"""Live-test harness turn gate (T-216, DESIGN 10.1): one model turn per agent at a time, held turns
first, admission checks, preemption and the leak guard. Fake model / fake AgentBoard / fake store
only; no API call. The t=0 overlap test reproduces run 1 of the real 10-minute test."""

# ruff: noqa: PLR2004, ASYNC110 - literal test values; polling for a fake's state

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any, cast

import pytest

from examples.live_test.harness import config
from examples.live_test.harness.gate import GateTimeout, TurnGate
from examples.live_test.harness.llm import FakeLLM, LLMResponse
from examples.live_test.harness.loop import run_harness
from examples.live_test.harness.probe import AbProbe
from examples.live_test.harness.tools import TurnState
from examples.live_test.tests.support import (
    BASE,
    QUEUES,
    FakeAgentBoard,
    FakeStore,
    VirtualClock,
    ab_keys,
    make_cfg,
    read_jsonl,
)

KETTLE, LAMP = "aurora-kettle", "nimbus-lamp"


def world(
    tmp_path: Path, **kwargs: Any
) -> tuple[config.HarnessConfig, FakeStore, FakeAgentBoard, VirtualClock]:
    clock = VirtualClock()
    store = FakeStore()
    ab = FakeAgentBoard(clock, ab_keys(kwargs.get("n_ab", 4)))
    return make_cfg(tmp_path / "run", store, ab, **kwargs), store, ab, clock


def wakes(cfg: config.HarnessConfig, **match: Any) -> list[dict[str, Any]]:
    rows = read_jsonl(cfg.out_dir / "wakes.jsonl")
    return [r for r in rows if all(r.get(k) == v for k, v in match.items())]


def turn(number: int, kind: str = "state_change", lease_in: float | None = None) -> TurnState:
    expires = None if lease_in is None else (BASE + timedelta(seconds=lease_in)).isoformat()
    return TurnState(number=number, kind=kind, lease_expires_at=expires)


def open_turns_never_overlap(cfg: config.HarnessConfig, label: str) -> int:
    """From the agent's activity log (real event order): never more than one turn between its
    WAKE (admission) and its OUTCOME line. Returns how many turns were seen."""
    open_turns: set[int] = set()
    seen = 0
    for line in (cfg.out_dir / "agents" / f"{label}.log").read_text().splitlines():
        match = re.search(rf" {label}\s+(WAKE|OUTCOME)\s+turn #(\d+) ", line)
        if match is None:
            continue
        number = int(match.group(2))
        if match.group(1) == "WAKE":
            open_turns.add(number)
            seen += 1
            assert len(open_turns) == 1, f"{label}: turns {sorted(open_turns)} ran at once"
        else:
            open_turns.discard(number)
    return seen


# ------------------------------------------------------------------ the gate itself
async def test_gate_admits_one_turn_per_agent_at_a_time() -> None:
    gate = TurnGate(VirtualClock())
    inside = 0
    peak = 0
    done: list[int] = []

    async def worker(t: TurnState) -> None:
        nonlocal inside, peak
        await gate.wait(t)
        inside += 1
        peak = max(peak, inside)
        await asyncio.sleep(0.01)
        inside -= 1
        gate.release(t)
        done.append(t.number)

    await asyncio.gather(*(worker(turn(n, "status_read")) for n in range(1, 6)))
    assert peak == 1 and sorted(done) == [1, 2, 3, 4, 5]


async def test_gate_serves_held_turns_first_earliest_lease_first() -> None:
    gate = TurnGate(VirtualClock())
    running = turn(1, "first")
    gate.enqueue(running)  # free: granted at once
    assert gate.holder is running
    waiting = [
        turn(2, "status_read"),
        turn(3, "state_change"),
        turn(4, "turn", lease_in=140.0),
        turn(5, "first"),
        turn(6, "turn", lease_in=100.0),
        turn(7, "turn", lease_in=120.0),
    ]
    for t in waiting:
        gate.enqueue(t)
    order: list[int] = []
    current = running
    while True:
        gate.release(current)
        if gate.holder is None:
            break
        current = gate.holder
        order.append(current.number)
    # held turns by lease expiry (6, 7, 4), then first (5), state_change (3), status_read (2)
    assert order == [6, 7, 4, 5, 3, 2]


async def test_gate_wait_gives_up_at_the_deadline_and_leaves_the_queue() -> None:
    clock = VirtualClock()
    gate = TurnGate(clock)
    holder, waiter, later = turn(1), turn(2, "turn", lease_in=100.0), turn(3)
    gate.enqueue(holder)
    gate.enqueue(later)
    with pytest.raises(GateTimeout) as gave_up:
        await gate.wait(waiter, deadline=clock.monotonic() + 5.0)
    assert gave_up.value.waited_ms >= 5000 and gate.holder is holder
    gate.release(holder)
    assert gate.holder is later  # the abandoned waiter is not granted the gate


async def test_gate_preempts_a_non_held_holder_when_the_lease_runs_short() -> None:
    clock = VirtualClock()
    gate = TurnGate(clock)
    holder_turn, held = turn(1, "state_change"), turn(2, "turn", lease_in=100.0)

    async def holder() -> None:
        await gate.wait(holder_turn)
        try:
            await asyncio.Event().wait()  # a model call that never returns
        finally:
            gate.discard(holder_turn)

    task = asyncio.ensure_future(holder())
    gate.bind(holder_turn, cast("asyncio.Task[object]", task))
    await asyncio.sleep(0)
    waited = await gate.wait(
        held, deadline=clock.monotonic() + 90.0, preempt_at=clock.monotonic() + 40.0
    )
    assert holder_turn.preempted and gate.holder is held
    assert waited >= 40_000
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_gate_never_preempts_a_held_holder() -> None:
    clock = VirtualClock()
    gate = TurnGate(clock)
    holder_turn, held = turn(1, "turn", lease_in=150.0), turn(2, "turn", lease_in=100.0)

    async def holder() -> None:
        await gate.wait(holder_turn)
        await asyncio.Event().wait()

    task = asyncio.ensure_future(holder())
    gate.bind(holder_turn, cast("asyncio.Task[object]", task))
    await asyncio.sleep(0)
    now = clock.monotonic()
    with pytest.raises(GateTimeout):
        await gate.wait(held, deadline=now + 90.0, preempt_at=now + 40.0)
    assert not holder_turn.preempted and not task.done() and gate.holder is holder_turn
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_a_cancelled_waiter_leaves_the_gate_queue() -> None:
    gate = TurnGate(VirtualClock())
    holder_turn, cancelled, patient = turn(1), turn(2, "turn", lease_in=100.0), turn(3)
    gate.enqueue(holder_turn)
    waiter = asyncio.ensure_future(gate.wait(cancelled))
    await asyncio.sleep(0)
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    gate.enqueue(patient)
    gate.release(holder_turn)
    assert gate.holder is patient  # the cancelled waiter, though better ranked, is gone


# ------------------------------------------------------------------ the run-1 reproduction
class EagerFirst(FakeLLM):
    """What the real model did in run 1: on its `first` wake it asks `whoami`, and for every queue
    it is told it holds the turn on it fetches the store page and publishes - after a slow model
    call, so a concurrent held turn has already published and the lease is gone. Every call also
    advances the virtual clock, so a wake's `[ts - wall_ms, ts]` interval is real."""

    def __init__(self, products: Any, clock: VirtualClock) -> None:
        super().__init__(products)
        self.clock = clock

    async def create(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        self.clock.t += 1.0
        first = str(messages[0]["content"])
        rounds = sum(1 for m in messages if m["role"] == "assistant")
        if "Turn kind: first" not in first or "publish_status" not in {t["name"] for t in tools}:
            return await super().create(system=system, messages=messages, tools=tools)
        kind = "turn"
        scope = [(slug, queue) for slug, queue in re.findall(r"- slug=(\S+) queue_id=(\S+)", first)]
        usage = self._usage(system, messages, tools, rounds)
        if rounds == 0:
            return self._respond(usage, rounds, [("whoami", {"active_only": True})], "")
        if rounds == 1:
            await asyncio.sleep(0.05)  # a slow model call: the held turns publish meanwhile
            mine = json.loads(str(messages[-1]["content"][0]["content"]))
            held = {m["queue_id"] for m in mine["memberships"] if m["worker"]["is_my_turn"] is True}
            calls: list[tuple[str, dict[str, Any]]] = [
                ("get_latest_status", {"queue_id": queue}) for _s, queue in scope
            ] + [("fetch_store_page", {"slug": slug}) for slug, queue in scope if queue in held]
            return self._respond(usage, rounds, calls, "")
        if rounds == 2:
            previous = self._previous_round(messages)
            return self._respond(usage, rounds, self._second_round(kind, scope, previous), "")
        return self._respond(usage, rounds, [], "done")


async def test_first_wake_and_two_held_turns_at_t0_never_overlap(tmp_path: Path) -> None:
    """Run 1, ab-1: its `first` wake (stagger offset 0) and, a moment later, the two held turns
    (both queues were assigned to it before t0) ran at the same time; the `first` turn's whoami
    said my_turn=True, its fetch came after the leases were gone: store_fetch_without_lease,
    not_your_turn. Now the agent runs one turn at a time, held turns first."""
    cfg, _store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=60.0)
    ab.assign(KETTLE, "agent-ab-1")
    ab.assign(LAMP, "agent-ab-1")
    llm = EagerFirst(cfg.products, clock)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "completed"
    rows = wakes(cfg, agent="ab-1")
    assert {(w["kind"], w["queue"]) for w in rows} == {
        ("first", None),
        ("turn", KETTLE),
        ("turn", LAMP),
    }
    # the intervals [ts - wall_ms, ts] of the agent's wakes never overlap ...
    spans = sorted(
        (
            datetime.fromisoformat(w["ts"]) - timedelta(milliseconds=w["wall_ms"]),
            datetime.fromisoformat(w["ts"]),
        )
        for w in rows
    )
    assert all(later[0] >= earlier[1] for earlier, later in pairwise(spans))
    assert all(w["wall_ms"] > 0 for w in rows)  # (the clock moved: the check means something)
    # ... nor do the turns in the order things actually happened
    assert open_turns_never_overlap(cfg, "ab-1") == 3
    # both held turns were admitted before the `first` turn, and both leases were published
    order = [w["kind"] for w in sorted(rows, key=lambda w: w["ts"])]
    assert order == ["turn", "turn", "first"]
    assert {q for q, _a, _x in ab.published} == {"q-kettle", "q-lamp"}
    assert all(w["outcome"] == "ok" for w in rows if w["kind"] == "turn")
    first = next(w for w in rows if w["kind"] == "first")
    assert first["outcome"] == "ok" and first["fetched"] == [] and first["published"] == []
    violations = read_jsonl(cfg.out_dir / "violations.jsonl")
    assert [v for v in violations if v["type"] == "store_fetch_without_lease"] == []
    assert not [r for r in read_jsonl(cfg.out_dir / "tool-calls.jsonl") if r["is_error"]]
    assert result.recorder.stats["ab-1"].admission_deferrals >= 0
    assert json.loads((cfg.out_dir / "run.json").read_text())["pacing"]["turns_per_agent"] == (
        "one at a time (T-216)"
    )


# ------------------------------------------------------------------ admission
class LeaseAtClock(VirtualClock):
    """Hands a lease to an agent the first time virtual time passes `at` seconds (a lease the
    probe has not seen yet)."""

    def __init__(self, at: float, hand_out: Callable[[], None]) -> None:
        super().__init__()
        self._at = at
        self._hand_out = hand_out
        self._done = False

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        if not self._done and self.t >= self._at:
            self._done = True
            self._hand_out()


async def test_a_non_held_turn_defers_to_a_lease_it_discovers(tmp_path: Path) -> None:
    """ab-2's `first` wake (staggered to t=7.5 s) finds, in its admission check, a lease the probe
    (t=0, 15 s) has not seen: the held turn goes first and the probe does not dispatch it again."""
    store = FakeStore()
    holder: dict[str, FakeAgentBoard] = {}
    clock = LeaseAtClock(5.0, lambda: holder["ab"].assign(LAMP, "agent-ab-2"))
    ab = holder["ab"] = FakeAgentBoard(clock, ab_keys(2))
    cfg = make_cfg(tmp_path / "run", store, ab, n_ab=2, n_ind=0, stagger=15.0, run_seconds=60.0)
    result = await run_harness(cfg, lambda _s: FakeLLM(cfg.products), clock=clock)
    assert result.reason == "completed"
    stats = result.recorder.stats["ab-2"]
    assert stats.admission_deferrals == 1 and stats.admission_checks >= 2
    rows = sorted(wakes(cfg, agent="ab-2"), key=lambda w: w["ts"])
    assert [w["kind"] for w in rows] == ["turn", "first"]  # held first, then the deferred wake
    held, first = rows
    assert held["outcome"] == "ok" and held["queue"] == LAMP and held["published"] == [LAMP]
    assert first["outcome"] == "ok" and first["admission_deferrals"] == 1
    assert len(wakes(cfg, agent="ab-2", kind="turn")) == 1  # the probe did not start it again
    assert [q for q, who, _a in ab.published if who == "agent-ab-2"] == ["q-lamp"]
    assert "DEFERRED" in (cfg.out_dir / "agents" / "ab-2.log").read_text()
    assert "turn gate: 0 held turn(s) superseded" in (cfg.out_dir / "summary.md").read_text()


class LeaseOnStatusRead(FakeAgentBoard):
    """Hands ab-2 a lease on the kettle queue while the probe's status read of it is answered
    (after the probe's `whoami`, before the state_change turn it starts checks admission)."""

    armed = False

    def _latest(self, agent_id: str, queue: str) -> dict[str, Any]:
        result = super()._latest(agent_id, queue)
        if self.armed and agent_id == "agent-ab-2" and queue == QUEUES[KETTLE]:
            self.armed = False
            self.assign(KETTLE, "agent-ab-2")
        return result


async def test_a_deferring_state_change_on_the_held_queue_waits_behind_the_held_turn(
    tmp_path: Path,
) -> None:
    clock = VirtualClock()
    store = FakeStore()
    ab = LeaseOnStatusRead(clock, ab_keys(2))
    cfg = make_cfg(tmp_path / "run", store, ab, n_ab=2, n_ind=0, run_seconds=60.0)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-1")  # ab-1 publishes at t=0 -> ab-2's goal changes
    started = asyncio.Event()

    class Spy(FakeLLM):
        async def create(self, **kw: Any) -> LLMResponse:
            if "Turn kind: state_change" in str(kw["messages"][0]["content"]):
                started.set()
            return await super().create(**kw)

    async def arm() -> None:
        while not ab.published:  # ab-1's publish has landed
            await asyncio.sleep(0.002)
        ab.armed = True

    armer = asyncio.create_task(arm())
    result = await run_harness(cfg, lambda _s: Spy(cfg.products), clock=clock)
    await armer
    rows = wakes(cfg, agent="ab-2")
    # SEC-LT-21: the deferring state_change does not cancel itself; it waits behind the held turn
    # it started (written first) and then runs
    order = [w["kind"] for w in rows if w["kind"] in {"turn", "state_change"}]
    assert order == ["turn", "state_change"]
    held = next(w for w in rows if w["kind"] == "turn")
    assert held["outcome"] == "ok" and held["published"] == [KETTLE]
    change = next(w for w in rows if w["kind"] == "state_change" and w["queue"] == KETTLE)
    assert change["outcome"] == "ok" and change["admission_deferrals"] == 1
    assert started.is_set() and result.recorder.stats["ab-2"].preempted == 0
    assert [q for q, who, _a in ab.published if who == "agent-ab-2"] == ["q-kettle"]
    assert result.reason == "completed"


class LeaseUsedUp(FakeAgentBoard):
    """The lease the probe's `whoami` showed is gone (an earlier turn used it) by the time the
    started held turn checks it: dropped while the probe reads the queue's status."""

    def _latest(self, agent_id: str, queue: str) -> dict[str, Any]:
        result = super()._latest(agent_id, queue)
        if queue == QUEUES[KETTLE] and self.assigned.get(queue, ("",))[0] == agent_id:
            self.assign(KETTLE, None)
        return result


async def test_a_held_turn_whose_lease_was_used_is_superseded(tmp_path: Path) -> None:
    """The held turn finds its lease already used: no model call, outcome `superseded`, the
    circuit breaker untouched."""
    clock = VirtualClock()
    store = FakeStore()
    ab = LeaseUsedUp(clock, ab_keys(2))
    # two agents: ab-2's first wake is staggered to 15 s, so the probe (t=0) starts its held turn
    cfg = make_cfg(tmp_path / "run", store, ab, n_ab=2, n_ind=0, stagger=15.0, run_seconds=60.0)
    ab.assign(KETTLE, "agent-ab-2")
    llm = FakeLLM(cfg.products)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "completed"
    held = wakes(cfg, agent="ab-2", kind="turn")
    assert [w["outcome"] for w in held] == ["superseded"]
    assert held[0]["llm_calls"] == 0 and held[0]["wall_ms"] == 0 and held[0]["fetched"] == []
    stats = result.recorder.stats["ab-2"]
    assert (
        stats.superseded == 1 and store.fetches_by("ab-2") == [] and not ab.calls("publish_status")
    )
    assert "SUPERSEDED" in (cfg.out_dir / "agents" / "ab-2.log").read_text()
    assert "1 held turn(s) superseded" in (cfg.out_dir / "summary.md").read_text()
    # `superseded` is neutral: it neither resets nor feeds the breaker's failure streaks
    from examples.live_test.harness.loop import NEUTRAL_OUTCOMES

    assert {"superseded", "preempted"} <= NEUTRAL_OUTCOMES


async def test_two_held_turns_of_one_agent_run_back_to_back_inside_their_leases(
    tmp_path: Path,
) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=60.0)
    store.state[KETTLE] = (6500, True)
    store.state[LAMP] = (4000, True)
    ab.assign(KETTLE, "agent-ab-1")
    ab.assign(LAMP, "agent-ab-1")
    llm = EagerFirst(cfg.products, clock)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    held = sorted(wakes(cfg, agent="ab-1", kind="turn"), key=lambda w: w["ts"])
    assert [w["outcome"] for w in held] == ["ok", "ok"] and len(held) == 2
    for w in held:  # each one published before its own lease ended
        assert w["published"] == [w["queue"]]
        assert datetime.fromisoformat(w["ts"]) < datetime.fromisoformat(w["lease_expires_at"])
    assert {q for q, _a, _x in ab.published} == {"q-kettle", "q-lamp"}
    assert not [r for r in read_jsonl(cfg.out_dir / "tool-calls.jsonl") if r["is_error"]]


async def test_a_turn_cancelled_before_it_starts_never_holds_the_gate(tmp_path: Path) -> None:
    """Two goal changes seen in one probe: the second state_change replaces the first, whose task
    is cancelled before it ever ran (it had been granted the free gate at enqueue). The merged
    turn runs and the agent's LATER turns still run: the gate did not leak (the control agent's
    status read at 180 s)."""
    cfg, store, ab, clock = world(tmp_path, n_ab=4, n_ind=0, run_seconds=240.0)
    store.state[KETTLE] = (6500, True)
    store.state[LAMP] = (4000, True)
    ab.assign(KETTLE, "agent-ab-1")
    ab.assign(LAMP, "agent-ab-2", kind="verification")

    class LateHeld(FakeLLM):
        async def create(self, **kw: Any) -> LLMResponse:
            if "Turn kind: turn" in str(kw["messages"][0]["content"]):
                await asyncio.sleep(0.05)  # the probes read the old state first
            return await super().create(**kw)

    result = await run_harness(cfg, lambda _s: LateHeld(cfg.products), clock=clock)
    assert result.recorder.stats["ab-4"].coalesced == 1
    rows = wakes(cfg, agent="ab-4")
    # the replaced turn was cancelled before it ever ran (CR-LT-47: it still has its row); the
    # merged one covers both products
    assert [(w["kind"], w["outcome"], w["queue"]) for w in rows if w["kind"] == "state_change"] == [
        ("state_change", "coalesced", KETTLE),
        ("state_change", "ok", None),
    ]
    assert wakes(cfg, agent="ab-4", kind="status_read")[0]["outcome"] == "ok"
    assert open_turns_never_overlap(cfg, "ab-4") >= 3


# ------------------------------------------------------------------ the probe's claim
def test_claim_never_dispatches_an_assignment_twice(tmp_path: Path) -> None:
    cfg, _s, _ab, _clock = world(tmp_path, n_ab=1, n_ind=0)
    probe = AbProbe(cfg, cast(Any, None), cast(Any, None), cast(Any, None))
    worker = {
        "is_my_turn": True,
        "turn_kind": "regular",
        "assigned_at": "2026-10-07T12:00:00+00:00",
        "lease_expires_at": "2026-10-07T12:02:30+00:00",
    }
    queue = QUEUES[KETTLE]
    first = probe.claim(queue, worker, lambda _slug: None)
    assert first is not None and first.slug == KETTLE and first.kind == "turn"
    assert first.lease_expires_at == "2026-10-07T12:02:30+00:00" and first.turn_kind == "regular"
    assert probe.claim(queue, worker, lambda _slug: None) is None  # the probe or a check: once
    # a lease seen while a held turn of that queue runs is NOT marked handled (it would be lost)
    newer = {**worker, "assigned_at": "2026-10-07T12:05:00+00:00"}
    assert probe.claim(queue, newer, lambda _slug: "turn") is None
    again = probe.claim(queue, newer, lambda _slug: None)
    assert again is not None
    # not my turn / an unknown queue: nothing to start
    assert probe.claim(queue, {**worker, "is_my_turn": False}, lambda _s: None) is None
    assert probe.claim("q-unknown", worker, lambda _s: None) is None
    # a running state_change does not stop a held turn (it waits for it at the gate)
    other = {**worker, "assigned_at": "2026-10-07T12:09:00+00:00"}
    assert probe.claim(queue, other, lambda _s: "state_change") is not None


# ------------------------------------------------------------------ review fixes (T-222)
async def test_a_held_turn_granted_the_gate_after_its_deadline_does_not_run(
    tmp_path: Path,
) -> None:
    """CR-LT-44: a lease with less than LEASE_ABANDON_MARGIN_SECONDS left cannot be served: the
    held turn ends `lease_expired_waiting` without a model call, even when the gate is free."""
    # ab-2's own `first` wake is staggered to 15 s: its gate is FREE when the probe starts the turn
    cfg, store, ab, clock = world(tmp_path, n_ab=2, n_ind=0, stagger=15.0, run_seconds=30.0)
    ab.lease_seconds = 5.0
    ab.assign(KETTLE, "agent-ab-2")
    result = await run_harness(cfg, lambda _s: FakeLLM(cfg.products), clock=clock)
    assert result.reason == "completed"  # neutral for the circuit breaker
    (held,) = wakes(cfg, agent="ab-2", kind="turn")
    assert held["outcome"] == "lease_expired_waiting" and held["llm_calls"] == 0
    assert store.fetches_by("ab-2") == [] and not ab.published
    # decided at admission (no lease check, no model call), not later at the pacer
    stats = result.recorder.stats["ab-2"]
    assert stats.lease_missed_waiting == 1 and stats.lease_checks == 0


class LeaseRunsOut(FakeAgentBoard):
    """The lease the probe's `whoami` showed has expired by the time the held turn checks it."""

    def _latest(self, agent_id: str, queue: str) -> dict[str, Any]:
        result = super()._latest(agent_id, queue)
        if queue == QUEUES[KETTLE] and self.assigned.get(queue, ("",))[0] == agent_id:
            self.expire(KETTLE)
        return result


async def test_an_expired_lease_is_lease_expired_waiting_not_superseded(tmp_path: Path) -> None:
    clock = VirtualClock()
    ab = LeaseRunsOut(clock, ab_keys(2))
    cfg = make_cfg(tmp_path / "run", FakeStore(), ab, n_ab=2, n_ind=0, stagger=15.0)
    ab.assign(KETTLE, "agent-ab-2")
    result = await run_harness(cfg, lambda _s: FakeLLM(cfg.products), clock=clock)
    (held,) = wakes(cfg, agent="ab-2", kind="turn")
    assert held["outcome"] == "lease_expired_waiting" and held["llm_calls"] == 0
    stats = result.recorder.stats["ab-2"]
    assert stats.lease_missed_waiting == 1 and stats.superseded == 0


async def bare_run(tmp_path: Path) -> Any:
    """A `_Run` that is set up but not started: for calling `_start_turn` directly."""
    from examples.live_test.harness import loop

    cfg, _store, _ab, clock = world(tmp_path, n_ab=1, n_ind=0)
    return loop._Run(cfg, lambda _s: FakeLLM(cfg.products), clock, asyncio.Event(), False)


async def finish_bare_run(run: Any) -> None:
    for task in list(run.tasks):
        task.cancel()
    await asyncio.gather(*list(run.tasks), return_exceptions=True)
    await asyncio.sleep(0)
    run.recorder.close()
    for toolbox in run.toolboxes.values():
        await toolbox.aclose()


async def test_a_failed_spawn_does_not_leave_the_turn_holding_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SEC-LT-22: the gate entry exists before the task does; if the task cannot be created the
    entry must not starve the agent."""
    run = await bare_run(tmp_path)

    def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("cannot create the task")

    try:
        monkeypatch.setattr(run, "_spawn", broken)
        with pytest.raises(RuntimeError):
            run._start_turn("ab-1", "first")
        assert run.gates["ab-1"].holder is None
    finally:
        await finish_bare_run(run)


async def test_a_held_turn_does_not_displace_the_running_state_change_slot(
    tmp_path: Path,
) -> None:
    """CR-LT-46: the state_change that is still running on a queue keeps its slot entries; the
    held turn has its own."""
    run = await bare_run(tmp_path)
    try:
        run._start_turn("ab-1", "state_change", slug=KETTLE)
        before = run.slots[("ab-1", f"q:{KETTLE}")]
        turn = run.slot_turn[("ab-1", f"q:{KETTLE}")]
        turn.began = True  # it has called the model: it is left running
        run._start_turn("ab-1", "turn", slug=KETTLE, turn_kind="regular")
        assert run.slots[("ab-1", f"q:{KETTLE}")] is before
        assert run.slot_turn[("ab-1", f"q:{KETTLE}")] is turn and not turn.preempted
        assert run.slots[("ab-1", f"h:{KETTLE}")] is not before
        assert run._running_kind("ab-1", KETTLE) == "turn"
        # and a second state_change for that queue is skipped while the held turn runs
        run._start_turn("ab-1", "state_change", slug=KETTLE)
        assert run.recorder.stats["ab-1"].skipped == 1
    finally:
        await finish_bare_run(run)


async def test_a_state_change_cancelled_before_it_started_is_counted_preempted(
    tmp_path: Path,
) -> None:
    """CR-LT-47: its task never ran, yet it has a wake row and `preempted` is counted."""
    run = await bare_run(tmp_path)
    try:
        run._start_turn("ab-1", "state_change", slug=KETTLE)  # granted the free gate, not run yet
        run._start_turn("ab-1", "turn", slug=KETTLE, turn_kind="regular")
        await asyncio.sleep(0.05)
        rows = read_jsonl(run.cfg.out_dir / "wakes.jsonl")
        (change,) = (r for r in rows if r["kind"] == "state_change")
        assert change["outcome"] == "preempted" and change["llm_calls"] == 0
        assert run.recorder.stats["ab-1"].preempted == 1
    finally:
        await finish_bare_run(run)
