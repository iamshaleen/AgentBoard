"""Live-test harness (T-199): the loop, lease-aware fetching, token recorder, cost cap, kill switch
and secret hygiene - all with fake model / fake AgentBoard / fake store, no network, no Anthropic.
"""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import ast
import asyncio
import os
import re
import signal
from pathlib import Path
from typing import Any

import pytest
from examples.live_test.harness import cli, config
from examples.live_test.harness.llm import AnthropicLLM, FakeLLM, ToolCall, Usage
from examples.live_test.harness.loop import RunResult, run_harness
from examples.live_test.harness.tools import tool_schemas

from tests.livetest_harness_support import (
    PRODUCTS,
    FakeAgentBoard,
    FakeStore,
    Scripted,
    VirtualClock,
    ab_keys,
    make_cfg,
    read_jsonl,
)

HARNESS_DIR = Path(config.__file__).parent
SLUGS = [p.slug for p in PRODUCTS]


def world(
    tmp_path: Path, **kwargs: Any
) -> tuple[config.HarnessConfig, FakeStore, FakeAgentBoard, VirtualClock]:
    clock = VirtualClock()
    store = FakeStore()
    ab = FakeAgentBoard(clock, ab_keys())
    return make_cfg(tmp_path / "run", store, ab, **kwargs), store, ab, clock


async def run_fake(cfg: config.HarnessConfig, clock: VirtualClock, **kwargs: Any) -> RunResult:
    shared = FakeLLM(cfg.products)
    return await run_harness(cfg, lambda _spec: shared, clock=clock, **kwargs)


def tool_names(messages: list[dict[str, Any]], role_idx: int = -1) -> list[str]:
    return [b["name"] for b in messages[role_idx]["content"] if b.get("type") == "tool_use"]


# ---------------------------------------------------------------------------- the loop
async def test_every_agent_is_invoked_once_per_wake(tmp_path: Path) -> None:
    cfg, _store, ab, clock = world(tmp_path)  # 4 AB + 1 independent, 5 wakes
    result = await run_fake(cfg, clock)
    assert result.reason == "completed" and result.wakes == 5
    wakes = read_jsonl(cfg.out_dir / "wakes.jsonl")
    for agent in cfg.agents:
        mine = [w for w in wakes if w["agent"] == agent.label]
        assert [w["wake"] for w in mine] == [1, 2, 3, 4, 5]
        assert all(w["outcome"] == "ok" and w["wall_ms"] >= 0 for w in mine)
        tokens = read_jsonl(cfg.out_dir / f"tokens-{agent.label}.jsonl")
        assert {t["wake"] for t in tokens} == {1, 2, 3, 4, 5}
        assert all(t["kind"] == agent.kind and t["agent"] == agent.label for t in tokens)
    # every agent ends every wake with one report_belief per product
    beliefs = read_jsonl(cfg.out_dir / "beliefs.jsonl")
    assert len(beliefs) == 5 * 5 * len(SLUGS)
    assert {(b["agent"], b["wake"], b["slug"]) for b in beliefs} == {
        (a.label, w, s) for a in cfg.agents for w in range(1, 6) for s in SLUGS
    }
    assert ab.requests  # AgentBoard was really used (through the fake)


async def test_wake_cadence_follows_the_injected_clock(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, wake=60.0, run_seconds=600.0)
    result = await run_fake(cfg, clock)
    assert result.wakes == 10
    stamps = sorted({w["ts"] for w in read_jsonl(cfg.out_dir / "wakes.jsonl")})
    assert len(stamps) == 10  # one distinct virtual instant per wake, 60 s apart
    assert clock.t == pytest.approx(540.0)


async def test_summary_and_log_are_written(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path)
    await run_fake(cfg, clock)
    summary = (cfg.out_dir / "summary.md").read_text()
    assert config.MODEL_ID in summary and "completed" in summary and "est. $" in summary
    for agent in cfg.agents:
        assert f"| {agent.label} |" in summary
    table = [
        ln for ln in summary.splitlines() if ln.startswith("| ab-1 |") or ln.startswith("| agent |")
    ]
    assert len({ln.count("|") for ln in table}) == 1  # header and rows have the same columns
    assert config.PRICING.as_of in summary and config.PRICING.source in summary
    assert "start:" in (cfg.out_dir / "harness.log").read_text()


# ------------------------------------------------------------------- lease-aware fetching
async def test_ab_agents_fetch_only_where_they_hold_the_lease(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, run_seconds=180.0)  # 3 wakes
    ab.assign("aurora-kettle", "agent-ab-1")
    ab.assign("nimbus-lamp", "agent-ab-2", kind="verification")  # a verification turn counts
    await run_fake(cfg, clock)
    assert store.fetches_by("ab-1") == ["aurora-kettle"] * 3
    assert store.fetches_by("ab-2") == ["nimbus-lamp"] * 3
    assert store.fetches_by("ab-3") == [] and store.fetches_by("ab-4") == []
    # the independent agent fetches every product on every wake
    assert store.fetches_by("ind-1") == SLUGS * 3
    assert read_jsonl(cfg.out_dir / "violations.jsonl") == []
    # the holder published what it saw (platform_ref, never an IP-literal source_url)
    published = {(q, a) for q, a, _ in ab.published}
    assert published == {("q-kettle", "agent-ab-1"), ("q-lamp", "agent-ab-2")}
    body = ab.published[0][2]
    assert body["price_minor"] == 8999 and body["in_stock"] is True and "source_url" not in body
    assert body["platform_ref"] == "livetest-store/products/aurora-kettle"
    wakes = read_jsonl(cfg.out_dir / "wakes.jsonl")
    ab1 = next(w for w in wakes if w["agent"] == "ab-1")
    assert ab1["lease_at_start"] == ["aurora-kettle"] and ab1["published"] == ["aurora-kettle"]
    # non-holders believe what AgentBoard says (the published low-price status is not 'met' at 8999)
    beliefs = read_jsonl(cfg.out_dir / "beliefs.jsonl")
    ab3 = [b for b in beliefs if b["agent"] == "ab-3" and b["slug"] == "aurora-kettle"]
    assert ab3 and all(b["fetched_store"] is False for b in ab3)


async def test_goal_met_reaches_the_beliefs(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, run_seconds=60.0)
    store.state["aurora-kettle"] = (6500, True)  # at or below target 6999, in stock
    store.state["nimbus-lamp"] = (4000, False)  # cheap but out of stock
    ab.assign("aurora-kettle", "agent-ab-1")
    await run_fake(cfg, clock)
    beliefs = {(b["agent"], b["slug"]): b for b in read_jsonl(cfg.out_dir / "beliefs.jsonl")}
    assert beliefs[("ind-1", "aurora-kettle")]["goal_met"] is True
    assert beliefs[("ind-1", "aurora-kettle")]["price_minor"] == 6500
    assert beliefs[("ind-1", "nimbus-lamp")]["goal_met"] is False
    assert beliefs[("ind-1", "nimbus-lamp")]["in_stock"] is False
    assert beliefs[("ab-1", "aurora-kettle")]["goal_met"] is True


def fetch_everything(label: str, round_no: int, *_: Any) -> list[ToolCall]:
    if round_no == 1:
        return [ToolCall(f"c{i}", "fetch_store_page", {"slug": s}) for i, s in enumerate(SLUGS)]
    return []


async def test_fetch_without_a_held_lease_is_recorded_as_violation(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ind=1, run_seconds=60.0)
    ab.assign("aurora-kettle", "agent-ab-1")  # ab-1 holds kettle only
    ab.assign("nimbus-lamp", "agent-ab-2")
    ab.expired.add("q-lamp")  # ab-2's lease already ran out
    llms = {a.label: Scripted(a.label, fetch_everything) for a in cfg.agents}
    await run_harness(cfg, lambda spec: llms[spec.label], clock=clock)
    violations = read_jsonl(cfg.out_dir / "violations.jsonl")
    seen = {(v["agent"], v["slug"]): v for v in violations}
    # ab-1: kettle is fine, lamp is a violation; ab-2: kettle is a violation, expired lamp too;
    # ab-3/ab-4 hold nothing: every fetch is a violation (an independent agent has no lease)
    assert set(seen) == {
        ("ab-1", "nimbus-lamp"),
        ("ab-2", "aurora-kettle"),
        ("ab-2", "nimbus-lamp"),
        ("ab-3", "aurora-kettle"),
        ("ab-3", "nimbus-lamp"),
        ("ab-4", "aurora-kettle"),
        ("ab-4", "nimbus-lamp"),
    }
    assert seen[("ab-2", "nimbus-lamp")]["lease"] == "lease_expired"
    assert seen[("ab-1", "nimbus-lamp")]["lease"] == "assigned_to_other"
    assert seen[("ab-2", "aurora-kettle")]["lease"] == "assigned_to_other"
    assert seen[("ab-3", "aurora-kettle")]["assignee_agent_id"] == "agent-ab-1"
    assert all(v["type"] == "store_fetch_without_lease" and v["wake"] == 1 for v in violations)
    # the fetch itself still happened (cost is measured), and the summary counts violations
    assert store.fetches_by("ab-3") == SLUGS
    wakes = read_jsonl(cfg.out_dir / "wakes.jsonl")
    assert next(w for w in wakes if w["agent"] == "ab-4")["violations"] == 2


async def test_lease_state_comes_from_agentboard_not_from_the_model(tmp_path: Path) -> None:
    """The model claims 'it is my turn' in its tool input; only AgentBoard's answer counts."""
    cfg, _store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=60.0)
    ab.assign("aurora-kettle", "someone-else")

    def liar(label: str, round_no: int, *_: Any) -> list[ToolCall]:
        if round_no == 1:
            return [ToolCall("c", "fetch_store_page", {"slug": "aurora-kettle", "my_turn": True})]
        return []

    await run_harness(cfg, lambda s: Scripted(s.label, liar), clock=clock)
    violations = read_jsonl(cfg.out_dir / "violations.jsonl")
    assert [v["slug"] for v in violations] == ["aurora-kettle"]


async def test_agentboard_outage_counts_as_unproven_lease(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=60.0)
    ab.error_for_queue["q-kettle"] = "db down"
    await run_harness(cfg, lambda s: Scripted(s.label, fetch_everything), clock=clock)
    violations = read_jsonl(cfg.out_dir / "violations.jsonl")
    assert {v["slug"]: v["lease"] for v in violations} == {
        "aurora-kettle": "unknown",
        "nimbus-lamp": "not_assigned",
    }


async def test_publish_needs_a_fetch_and_the_turn(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=2, n_ind=0, run_seconds=60.0)
    ab.assign("aurora-kettle", "agent-ab-1")
    results: dict[str, list[tuple[str, bool]]] = {}

    def script(
        label: str, round_no: int, messages: list[dict[str, Any]], _t: Any
    ) -> list[ToolCall]:
        if round_no == 1:  # publish without fetching
            return [
                ToolCall(
                    "p",
                    "publish_status",
                    {"slug": "aurora-kettle", "price_minor": 1, "in_stock": True},
                )
            ]
        if round_no == 2:  # now fetch (ab-2 has no lease), then try publishing
            return [ToolCall("f", "fetch_store_page", {"slug": "aurora-kettle"})]
        if round_no == 3:
            return [
                ToolCall(
                    "p2",
                    "publish_status",
                    {"slug": "aurora-kettle", "price_minor": 8999, "in_stock": True},
                )
            ]
        blocks = [
            b
            for m in messages
            if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"]
        ]
        results[label] = [(b["content"], bool(b.get("is_error"))) for b in blocks]
        return []

    await run_harness(cfg, lambda s: Scripted(s.label, script), clock=clock)
    first_ab1, _fetch, publish_ab1 = results["ab-1"]
    assert first_ab1[1] and "fetch_store_page" in first_ab1[0]
    assert not publish_ab1[1]
    assert results["ab-2"][2][1] and "not_your_turn" in results["ab-2"][2][0]
    assert [(q, a) for q, a, _ in ab.published] == [("q-kettle", "agent-ab-1")]


# ------------------------------------------------------------------- independent agent
async def test_independent_agent_has_no_agentboard_tools(tmp_path: Path) -> None:
    assert [t["name"] for t in tool_schemas("independent")] == ["fetch_store_page", "report_belief"]
    assert {t["name"] for t in tool_schemas("ab")} >= {
        "get_queue_turn",
        "get_latest_status",
        "publish_status",
        "fetch_store_page",
        "report_belief",
    }
    cfg, store, ab, clock = world(tmp_path, n_ab=0, n_ind=2, run_seconds=60.0)
    seen_tools: list[set[str]] = []

    def probe(label: str, round_no: int, _m: Any, tools: list[dict[str, Any]]) -> list[ToolCall]:
        seen_tools.append({t["name"] for t in tools})
        if round_no == 1:  # try to use an AgentBoard tool anyway
            return [ToolCall("x", "get_queue_turn", {"slug": "aurora-kettle"})]
        return []

    await run_harness(cfg, lambda s: Scripted(s.label, probe), clock=clock)
    assert all(names == {"fetch_store_page", "report_belief"} for names in seen_tools)
    assert ab.requests == []  # an independent agent never talks to AgentBoard
    assert store.fetches == []


def test_prompts_share_a_base_and_the_independent_one_never_mentions_agentboard(
    tmp_path: Path,
) -> None:
    from examples.live_test.harness.agent import base_prompt, system_prompt

    cfg, *_ = world(tmp_path)
    ab_spec, ind_spec = cfg.agents[0], cfg.agents[-1]
    base = base_prompt(cfg)
    assert system_prompt(cfg, ab_spec).startswith(base) and system_prompt(cfg, ind_spec).startswith(
        base
    )
    assert "AgentBoard" not in system_prompt(cfg, ind_spec)
    assert "AgentBoard" in system_prompt(cfg, ab_spec)
    for product in PRODUCTS:
        assert str(product.target_price_minor) in base


# ------------------------------------------------------------------- token recorder
async def test_token_recorder_writes_the_usage_fields(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=60.0)
    usage = Usage(1234, 56, 789, 4321)

    def script(label: str, round_no: int, *_: Any) -> list[ToolCall]:
        if round_no == 1:
            return [
                ToolCall("a", "fetch_store_page", {"slug": "aurora-kettle"}),
                ToolCall("b", "fetch_store_page", {"slug": "nimbus-lamp"}),
            ]
        return []

    llm = Scripted("ind-1", script, clock=clock, usage=usage, seconds=1.5)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    rows = read_jsonl(cfg.out_dir / "tokens-ind-1.jsonl")
    assert len(rows) == 2  # round 1 (two tool calls) + the closing round
    first = rows[0]
    assert first["agent"] == "ind-1" and first["kind"] == "independent" and first["wake"] == 1
    assert first["model"] == "claude-sonnet-5-5"
    assert (
        first["input_tokens"],
        first["output_tokens"],
        first["cache_creation_input_tokens"],
        first["cache_read_input_tokens"],
    ) == (1234, 56, 789, 4321)
    assert first["duration_ms"] == 1500 and first["tool_calls"] == 2 and rows[1]["tool_calls"] == 0
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+\+00:00", first["ts"])
    expected = 2 * (1234 * 2.0 + 56 * 10.0 + 789 * 2.5 + 4321 * 0.2) / 1e6
    assert result.cost_usd == pytest.approx(expected)
    summary = (cfg.out_dir / "summary.md").read_text()
    assert f"${expected:.4f}" in summary and "| 2468 |" in summary  # summed input tokens


def test_pricing_is_defined_once_with_source_and_date() -> None:
    assert config.PRICING.input_per_mtok == 2.0 and config.PRICING.output_per_mtok == 10.0
    assert config.PRICING.cache_read_per_mtok == 0.2 and config.PRICING.as_of
    assert config.PRICING.source


def test_model_id_is_defined_in_exactly_one_place() -> None:
    assert config.MODEL_ID == "claude-sonnet-5-5"
    pattern = re.compile(r"claude-(?:sonnet|opus|haiku|fable|mythos)[\w.-]*")
    offenders = {
        path.name: pattern.findall(path.read_text())
        for path in HARNESS_DIR.glob("*.py")
        if path.name != "config.py" and pattern.search(path.read_text())
    }
    assert offenders == {}
    assert len(pattern.findall((HARNESS_DIR / "config.py").read_text())) == 1


def test_the_anthropic_sdk_is_never_imported_at_module_level() -> None:
    for path in HARNESS_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] != "anthropic" for a in node.names), path.name
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "anthropic", path.name


# ------------------------------------------------------------------- cost cap
async def test_cost_cap_stops_the_run_cleanly(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0, cap=0.0015)
    # every call costs 1000 * $2/M = $0.002 -> the cap is hit by the very first call
    llms = {
        a.label: Scripted(a.label, fetch_everything, usage=Usage(1000, 0, 0, 0)) for a in cfg.agents
    }
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    assert result.reason == "cost_cap" and result.wakes == 1
    assert result.cost_usd >= cfg.cost_cap_usd
    # nobody started a new wake, and agents that had not yet called the model never did: the first
    # call crossed the cap, so no further call (round 2 or another agent's round 1) was made
    calls = sum(m.calls for m in llms.values())
    assert 1 <= calls < len(cfg.agents)
    rows = [r for a in cfg.agents for r in read_jsonl(cfg.out_dir / f"tokens-{a.label}.jsonl")]
    assert len(rows) == calls and {r["wake"] for r in rows} == {1}
    assert "cost_cap" in (cfg.out_dir / "summary.md").read_text()
    assert (cfg.out_dir / "harness.log").read_text().count("stop: reason=cost_cap") == 1
    outcomes = {w["outcome"] for w in read_jsonl(cfg.out_dir / "wakes.jsonl")}
    assert outcomes <= {"stopped", "ok"}


async def test_without_a_cap_hit_the_same_run_completes(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=180.0, cap=100.0)
    result = await run_fake(cfg, clock)
    assert result.reason == "completed" and result.cost_usd < 100.0
    assert result.cost_usd > 0  # the fake model has synthetic, deterministic usage


async def test_fake_model_usage_is_deterministic(tmp_path: Path) -> None:
    cfg_a, _s, _a, clock_a = world(tmp_path / "a")
    cfg_b, _s2, _a2, clock_b = world(tmp_path / "b")
    first = await run_fake(cfg_a, clock_a)
    second = await run_fake(cfg_b, clock_b)
    assert first.cost_usd == second.cost_usd > 0


# ------------------------------------------------------------------- kill switch
async def test_halt_event_cancels_inflight_turns_and_flushes(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)
    halt = asyncio.Event()
    gate = asyncio.Event()

    async def on_call(label: str) -> None:
        if label == "ind-1" and gate.is_set():
            halt.set()  # the kill switch fires while this call is in flight...
        gate.set()
        await asyncio.sleep(0.05)  # ...and other turns are still running

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=on_call) for a in cfg.agents}
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock, halt=halt)
    assert result.reason == "killed"
    summary = (cfg.out_dir / "summary.md").read_text()
    assert "killed" in summary
    log = (cfg.out_dir / "harness.log").read_text()
    assert "stop: reason=killed" in log
    # every file is complete, parseable JSON lines (flushed, nothing half-written)
    for path in cfg.out_dir.glob("*.jsonl"):
        assert all(row for row in read_jsonl(path))
    assert {w["outcome"] for w in read_jsonl(cfg.out_dir / "wakes.jsonl")} <= {"killed", "ok"}
    assert result.wakes < 60


async def test_sigterm_is_the_kill_switch(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)

    def on_call(label: str) -> None:
        if label == "ab-1":
            os.kill(os.getpid(), signal.SIGTERM)

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=on_call) for a in cfg.agents}
    result = await run_harness(
        cfg, lambda s: llms[s.label], clock=clock, install_signal_handlers=True
    )
    assert result.reason == "killed"
    assert "SIGTERM: stopping" in (cfg.out_dir / "harness.log").read_text()
    assert (cfg.out_dir / "summary.md").exists()
    # the handlers were removed again: SIGTERM is back to the default disposition
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL


# ------------------------------------------------------------------- turn timeout / skipping
async def test_turn_timeout_aborts_a_slow_turn(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=60.0, timeout=0.05)

    async def slow(_label: str) -> None:
        await asyncio.sleep(5)

    llm = Scripted("ind-1", fetch_everything, on_call=slow)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "completed"
    wake = read_jsonl(cfg.out_dir / "wakes.jsonl")[0]
    assert wake["outcome"] == "timeout" and wake["beliefs"] == 0
    assert "turn timeout" in (cfg.out_dir / "harness.log").read_text()
    assert "| 1 |" in (cfg.out_dir / "summary.md").read_text()


async def test_an_agent_with_a_running_turn_skips_its_next_wake(tmp_path: Path) -> None:
    """Turn timeout > wake interval: never two concurrent turns for one agent; the skip is logged
    and counted; the other agents are unaffected."""
    cfg, _s, _a, clock = world(tmp_path, run_seconds=300.0, timeout=30.0)

    async def slow_ab1(label: str) -> None:
        await asyncio.sleep(0.3 if label == "ab-1" else 0)

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=slow_ab1) for a in cfg.agents}
    await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    wakes = read_jsonl(cfg.out_dir / "wakes.jsonl")
    skipped = [w for w in wakes if w["outcome"] == "skipped"]
    assert skipped and {w["agent"] for w in skipped} == {"ab-1"}
    assert all(m.max_running == 1 for m in llms.values())
    ran_ab1 = [w for w in wakes if w["agent"] == "ab-1" and w["outcome"] != "skipped"]
    ran_ab2 = [w for w in wakes if w["agent"] == "ab-2" and w["outcome"] != "skipped"]
    assert len(ran_ab1) < len(ran_ab2) == 5
    assert "skipped: previous turn still running" in (cfg.out_dir / "harness.log").read_text()
    assert f"| ab-1 | ab | {len(ran_ab1)} " in (cfg.out_dir / "summary.md").read_text()


# ------------------------------------------------------------------- secrets hygiene
async def test_secrets_never_reach_logs_or_files(tmp_path: Path) -> None:
    anthropic_key = "sk-ant-api03-THIS-MUST-NEVER-BE-LOGGED"
    cfg, _s, ab, clock = world(tmp_path, run_seconds=120.0, secrets=[anthropic_key])
    ab.error_for_queue["q-lamp"] = f"leaked {anthropic_key} and key-secret-ab-1-xxxxxxxx"
    ab.assign("aurora-kettle", "agent-ab-1")

    def boom(label: str) -> None:
        if label == "ind-1":
            raise RuntimeError(f"upstream said: bad key {anthropic_key}")

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=boom) for a in cfg.agents}
    await run_harness(cfg, lambda s: llms[s.label], clock=clock, echo=False)
    text = "\n".join(p.read_text() for p in cfg.out_dir.iterdir() if p.is_file())
    assert "harness.log" in {p.name for p in cfg.out_dir.iterdir()}
    assert anthropic_key not in text
    assert not re.search(r"key-secret-ab-\d-xxxxxxxx", text)
    assert "[REDACTED]" in text  # the leak attempts were really exercised


def test_cli_refuses_a_real_run_without_confirmation_or_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert cli.main(["--secrets", "nope.json"]) == 2
    assert "--confirm-spend" in capsys.readouterr().err
    assert cli.main(["--secrets", "nope.json", "--confirm-spend"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        AnthropicLLM()


def test_fake_mode_needs_no_anthropic_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--fake-model` gets past the key checks (it then fails only on the missing secrets file)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert cli.main(["--secrets", str(tmp_path / "missing.json"), "--fake-model"]) == 2
    assert "cannot read secrets file" in capsys.readouterr().err


def test_python_files_do_not_open_sockets_to_anthropic() -> None:
    for path in HARNESS_DIR.glob("*.py"):
        assert "api.anthropic.com" not in path.read_text(), path.name
