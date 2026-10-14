"""Live-test harness pacing (T-212): staggered first wakes, one shared pacer for both arms (call
concurrency, spacing, priority, cool-down), the 429 policy, and the records. Fake model / stub
client only; the pacer runs on the virtual clock."""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from examples.live_test.harness import cli, config
from examples.live_test.harness.llm import FakeLLM, Usage
from examples.live_test.harness.loop import run_harness
from examples.live_test.harness.pacer import PRIORITY_GROUPS, Pacer, stagger_offsets
from examples.live_test.tests.support import (
    BASE,
    FakeAgentBoard,
    FakeStore,
    Scripted,
    VirtualClock,
    ab_keys,
    make_cfg,
    read_jsonl,
)
from examples.live_test.tests.test_livetest_harness_recheck import (
    ApiError,
    Flaky,
    fetch_everything_script,
)

KETTLE = "aurora-kettle"


def world(
    tmp_path: Path, **kwargs: Any
) -> tuple[config.HarnessConfig, FakeStore, FakeAgentBoard, VirtualClock]:
    clock = VirtualClock()
    store = FakeStore()
    ab = FakeAgentBoard(clock, ab_keys(kwargs.get("n_ab", 4)))
    return make_cfg(tmp_path / "run", store, ab, **kwargs), store, ab, clock


def at(row: dict[str, Any]) -> float:
    """Virtual seconds since t0 of a record's `ts`."""
    from datetime import datetime

    return (datetime.fromisoformat(row["ts"]) - BASE).total_seconds()


# ------------------------------------------------------------------ stagger
def test_stagger_offsets_spread_the_first_wakes_evenly_in_agent_order() -> None:
    labels = ["ab-1", "ab-2", "ab-3", "ab-4", "ind-1"]
    assert stagger_offsets(labels, 30.0) == {
        "ab-1": 0.0,
        "ab-2": 7.5,
        "ab-3": 15.0,
        "ab-4": 22.5,
        "ind-1": 30.0,
    }
    assert set(stagger_offsets(labels, 0.0).values()) == {0.0}
    assert stagger_offsets(["solo"], 30.0) == {"solo": 0.0}


def test_stagger_offsets_eleven_agents_are_three_seconds_apart() -> None:
    labels = [f"ab-{i}" for i in range(1, 11)] + ["ind-1"]
    offsets = stagger_offsets(labels, 30.0)
    assert [offsets[f"ab-{i}"] for i in range(1, 11)] == [3.0 * i for i in range(10)]
    assert offsets["ab-1"] == 0.0 and offsets["ab-10"] == 27.0
    assert offsets["ind-1"] == 30.0  # the independent agent keeps its 30 s phase


async def test_first_model_wakes_are_staggered_for_both_arms(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=400.0, stagger=40.0)
    shared = FakeLLM(cfg.products)
    await run_harness(cfg, lambda _spec: shared, clock=clock)
    wakes = read_jsonl(cfg.out_dir / "wakes.jsonl")
    first = {w["agent"]: at(w) for w in wakes if w["kind"] in {"first", "independent"}}
    # the independent agent's FIRST wake is at its offset, later ones follow its cadence
    ind = sorted(at(w) for w in wakes if w["agent"] == "ind-1")
    assert [first[a] for a in ("ab-1", "ab-2", "ab-3", "ab-4")] == [0.0, 10.0, 20.0, 30.0]
    assert ind[:2] == [40.0, 220.0]
    run = json.loads((cfg.out_dir / "run.json").read_text())["pacing"]
    assert run["stagger_offsets_seconds"]["ind-1"] == 40.0 and run["start_stagger_seconds"] == 40.0


async def test_a_held_turn_is_not_delayed_by_the_stagger(tmp_path: Path) -> None:
    """The rule: the stagger only moves an agent's FIRST model wake. A lease seen by the probe
    starts its turn at once, even before the agent's own offset."""
    cfg, store, ab, clock = world(tmp_path, run_seconds=100.0, stagger=40.0)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-4")  # ab-4's offset is 30 s
    shared = FakeLLM(cfg.products)
    await run_harness(cfg, lambda _spec: shared, clock=clock)
    wakes = read_jsonl(cfg.out_dir / "wakes.jsonl")
    held = next(w for w in wakes if w["agent"] == "ab-4" and w["kind"] == "turn")
    first = next(w for w in wakes if w["agent"] == "ab-4" and w["kind"] == "first")
    assert at(held) == 0.0 and at(first) == 30.0 and held["outcome"] == "ok"


# ------------------------------------------------------------------ the pacer
async def test_the_concurrency_cap_holds_with_many_agents(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=20.0, max_calls=2)
    running = {"now": 0, "peak": 0}

    async def hold(_label: str) -> None:
        running["now"] += 1
        running["peak"] = max(running["peak"], running["now"])
        await asyncio.sleep(0.02)
        running["now"] -= 1

    llms = {a.label: Scripted(a.label, fetch_everything_script, on_call=hold) for a in cfg.agents}
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    assert running["peak"] == 2 and result.reason == "completed"
    assert sum(m.calls for m in llms.values()) >= 5  # all five agents made their calls


async def test_calls_start_at_least_the_spacing_apart() -> None:
    clock = VirtualClock()
    pacer = Pacer(clock, max_concurrent=10, min_spacing_seconds=1.0)
    starts: list[float] = []

    async def call() -> None:
        permit = await pacer.acquire("turn")
        starts.append(clock.t)
        pacer.release(permit)

    await asyncio.gather(*(call() for _ in range(4)))
    assert starts == [0.0, 1.0, 2.0, 3.0]
    assert pacer.stats.delayed_calls == 3 and pacer.stats.total_wait_ms == 6000


async def test_priority_order_when_calls_queue_up() -> None:
    """The two arms' checking turns are EQUAL (FIFO between them); then first, state_change,
    status_read; round 2+ of a turn before a call that starts one."""
    clock = VirtualClock()
    pacer = Pacer(clock, max_concurrent=1, min_spacing_seconds=0.0)
    order: list[str] = []
    blocker = await pacer.acquire("independent")  # the one slot is busy

    async def call(kind: str, *, continuing: bool = False) -> None:
        permit = await pacer.acquire(kind, continuing=continuing, label=kind)
        order.append(kind + ("+" if continuing else ""))
        pacer.release(permit)

    waiting = []
    for kind in ("status_read", "state_change", "independent", "first", "turn"):
        waiting.append(asyncio.create_task(call(kind)))
        await asyncio.sleep(0)  # a fixed arrival order: FIFO is decided by it
    waiting.append(asyncio.create_task(call("first", continuing=True)))  # round 2 of a turn
    await asyncio.sleep(0.01)
    assert not order  # nobody got past the busy slot
    pacer.release(blocker)
    await asyncio.gather(*waiting)
    assert PRIORITY_GROUPS == (
        ("turn", "independent"),
        ("first",),
        ("state_change",),
        ("status_read",),
    )
    # independent arrived BEFORE turn: equal priority -> FIFO, neither arm jumps the queue
    assert order == ["independent", "turn", "first+", "first", "state_change", "status_read"]


async def test_a_cooldown_blocks_every_new_call_for_its_duration() -> None:
    clock = VirtualClock()
    pacer = Pacer(clock, max_concurrent=5, min_spacing_seconds=0.0)
    pacer.cooldown(5.0)
    permit = await pacer.acquire("independent")
    assert permit.wait_ms == 5000 and clock.t == 5.0
    pacer.release(permit)
    assert pacer.stats.cooldowns == 1 and pacer.stats.cooldown_seconds == 5.0
    pacer.cooldown(2.0)  # shorter than what is left: it does not shorten anything
    pacer.cooldown(8.0)
    again = await pacer.acquire("turn")
    assert clock.t == 13.0 and again.wait_ms == 8000


async def test_a_waiting_call_that_is_cancelled_leaves_the_queue() -> None:
    clock = VirtualClock()
    pacer = Pacer(clock, max_concurrent=1, min_spacing_seconds=0.0)
    held = await pacer.acquire("turn")
    waiter = asyncio.create_task(pacer.acquire("independent"))
    await asyncio.sleep(0.01)
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    pacer.release(held)
    permit = await asyncio.wait_for(pacer.acquire("independent"), timeout=1)
    assert permit.wait_ms == 0 and pacer.in_flight == 1


# ------------------------------------------------------------------ 429 policy
async def test_a_429_starts_a_global_cooldown_and_is_logged(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=60.0, timeout=60.0)
    llm = Flaky(cfg, clock, ApiError(429, retry_after="7"), failures=1)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "completed"
    assert llm.times[1] - llm.times[0] >= 7.0  # retry-after honoured (by the cool-down too)
    row = next(r for r in read_jsonl(cfg.out_dir / "rate-limits.jsonl") if "agent" in r)
    assert (row["agent"], row["attempt"], row["retry_after"], row["cooldown_seconds"]) == (
        "ind-1",
        1,
        7.0,
        7.0,
    )
    assert "rate_limited: HTTP 429" in (cfg.out_dir / "harness.log").read_text()
    stats = result.recorder.stats["ind-1"]
    assert stats.rate_limited == 1 and stats.retries == 1
    pacing = next(
        ln for ln in (cfg.out_dir / "summary.md").read_text().splitlines() if "Pacing" in ln
    )
    assert "1 HTTP 429" in pacing and "1 cool-down" in pacing
    assert read_jsonl(cfg.out_dir / "wakes.jsonl")[0]["outcome"] == "ok"


async def test_without_retry_after_a_429_backs_off_2_4_8_seconds_then_gives_up(
    tmp_path: Path,
) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=60.0, timeout=90.0)
    llm = Flaky(cfg, clock, ApiError(429), failures=99)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert llm.calls == 4 and result.recorder.stats["ind-1"].retries == 3
    gaps = [b - a for a, b in zip(llm.times, llm.times[1:], strict=False)]
    # backoff 2 / 4 / 8 s (+ up to 1 s jitter), but never below the 5 s cool-down of the 429
    assert 5.0 <= gaps[0] <= 5.0 + 1e-9 and 5.0 <= gaps[1] <= 5.0 + 1e-9
    assert 8.0 <= gaps[2] <= 9.0
    assert read_jsonl(cfg.out_dir / "wakes.jsonl")[0]["outcome"] == "transient"  # breaker counts it
    assert result.recorder.stats["ind-1"].transient_turns == 1


async def test_the_retries_stay_inside_the_turn_timeout(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=60.0, timeout=22.0)
    llm = Flaky(cfg, clock, ApiError(429), failures=99)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert llm.calls < 4  # the 8 s backoff does not fit into the remaining turn time
    assert llm.times[-1] - llm.times[0] < 22.0


# ------------------------------------------------------------------ fairness and records
async def test_one_pacer_serves_both_arms_and_the_waits_are_recorded(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=30.0, max_calls=1, spacing_ms=1000)
    shared = FakeLLM(cfg.products)
    result = await run_harness(cfg, lambda _spec: shared, clock=clock)
    total_calls = sum(s.llm_calls for s in result.recorder.stats.values())
    rows = [r for a in cfg.agents for r in read_jsonl(cfg.out_dir / f"tokens-{a.label}.jsonl")]
    assert len(rows) == total_calls and all("pacer_wait_ms" in r for r in rows)
    waited = {r["kind"] for r in rows if r["pacer_wait_ms"] > 0}
    assert waited == {"ab", "independent"}  # both arms queue at the SAME pacer
    first_calls = sorted(rows, key=lambda r: r["ts"])
    assert max(r["pacer_wait_ms"] for r in first_calls) >= 1000
    wake_rows = read_jsonl(cfg.out_dir / "wakes.jsonl")
    assert sum(w["pacer_wait_ms"] for w in wake_rows) >= sum(r["pacer_wait_ms"] for r in rows) - 1
    # the pacer wait is part of a turn's wall time but not of the model latency
    assert any(w["pacer_wait_ms"] > 0 and w["wall_ms"] >= w["pacer_wait_ms"] for w in wake_rows)
    summary = (cfg.out_dir / "summary.md").read_text()
    pacing = next(ln for ln in summary.splitlines() if ln.startswith("- Pacing:"))
    assert f"of {total_calls} model call(s) delayed" in pacing and "max 1 in flight" in pacing
    run = json.loads((cfg.out_dir / "run.json").read_text())["pacing"]
    assert (run["max_concurrent_llm_calls"], run["min_llm_call_spacing_ms"]) == (1, 1000)
    assert run["priority_order"] == [
        ["turn", "independent"],
        ["first"],
        ["state_change"],
        ["status_read"],
    ]
    assert run["adaptive_pacing"]["raise_after_seconds"] == 60.0
    assert run["queue_wait_cap_seconds"] == 120.0


async def test_the_model_latency_excludes_the_pacer_wait(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0, spacing_ms=2000)
    llm = Scripted("ind-1", fetch_everything_script, clock=clock, seconds=1.5, usage=Usage(10, 5))
    await run_harness(cfg, lambda _s: llm, clock=clock)
    rows = read_jsonl(cfg.out_dir / "tokens-ind-1.jsonl")
    assert [r["pacer_wait_ms"] for r in rows] == [0, 500]  # round 2 waited out the 2 s spacing
    assert [r["duration_ms"] for r in rows] == [1500, 1500]  # model time only
    wake = read_jsonl(cfg.out_dir / "wakes.jsonl")[0]
    assert wake["pacer_wait_ms"] == 500 and wake["wall_ms"] == 3500  # kept in the wall time


# ------------------------------------------------------------------ the CLI
def test_pacing_defaults_and_validation(tmp_path: Path) -> None:
    args = cli.build_parser().parse_args(["--secrets", "x"])
    assert (args.start_stagger_seconds, args.max_concurrent_llm_calls) == (30.0, 4)
    assert args.min_llm_call_spacing_ms == 250
    assert (config.DEFAULT_START_STAGGER_SECONDS, config.DEFAULT_MAX_CONCURRENT_LLM_CALLS) == (
        30.0,
        4,
    )
    for bad in (
        ["--start-stagger-seconds", "-1"],
        ["--start-stagger-seconds", "nan"],
        ["--start-stagger-seconds", "9999"],
        ["--max-concurrent-llm-calls", "0"],
        ["--max-concurrent-llm-calls", "99"],
        ["--min-llm-call-spacing-ms", "-5"],
    ):
        ns = cli.build_parser().parse_args(["--secrets", "x", *bad])
        with pytest.raises(cli.UsageError):
            cli._validate_pacing(ns)
    ok = cli.build_parser().parse_args(
        [
            "--secrets",
            "x",
            "--start-stagger-seconds",
            "10",
            "--max-concurrent-llm-calls",
            "3",
            "--min-llm-call-spacing-ms",
            "250",
        ]  # fmt: skip
    )
    assert cli._validate_pacing(ok) == 10.0
