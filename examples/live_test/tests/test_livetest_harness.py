"""Live-test harness (T-199, rework T-205): the code-driven turn-aware loop, MCP tools, lease
guard, evidence files, spend guards, circuit breaker, kill switch and secret hygiene - all with a
fake model / fake AgentBoard (real MCP JSON-RPC through the `mcp` client SDK) / fake store.
No network, no model API.
"""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import signal
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
import pytest

from examples.live_test.harness import config
from examples.live_test.harness.agent import system_prompt
from examples.live_test.harness.llm import FakeLLM, ToolCall, Usage
from examples.live_test.harness.loop import RunResult, run_harness
from examples.live_test.harness.recorder import Redactor, one_line
from examples.live_test.tests.support import (
    OPERATOR_TOKEN,
    PRODUCTS,
    SERVER_INSTRUCTIONS,
    FakeAgentBoard,
    FakeStore,
    Scripted,
    Spy,
    VirtualClock,
    ab_keys,
    make_cfg,
    read_jsonl,
)

HARNESS_DIR = Path(config.__file__).parent
SLUGS = [p.slug for p in PRODUCTS]
KETTLE, LAMP = "aurora-kettle", "nimbus-lamp"


def world(
    tmp_path: Path, **kwargs: Any
) -> tuple[config.HarnessConfig, FakeStore, FakeAgentBoard, VirtualClock]:
    clock = VirtualClock()
    store = FakeStore()
    ab = FakeAgentBoard(clock, ab_keys(kwargs.get("n_ab", 4)))
    return make_cfg(tmp_path / "run", store, ab, **kwargs), store, ab, clock


async def run_fake(cfg: config.HarnessConfig, clock: VirtualClock, **kwargs: Any) -> RunResult:
    shared = FakeLLM(cfg.products)
    return await run_harness(cfg, lambda _spec: shared, clock=clock, **kwargs)


def no_queue_detail_calls(ab: FakeAgentBoard) -> bool:
    """True when no request hit `GET /v1/queues/{id}` (it lazily advances rotation)."""
    return not [p for _m, p in ab.requests if re.fullmatch(r"/v1/queues/[^/]+", p)]


def wakes(cfg: config.HarnessConfig, **match: Any) -> list[dict[str, Any]]:
    rows = read_jsonl(cfg.out_dir / "wakes.jsonl")
    return [r for r in rows if all(r.get(k) == v for k, v in match.items())]


def fetched_stamp(messages: list[dict[str, Any]]) -> str:
    for m in messages:
        if m["role"] == "user" and isinstance(m["content"], list):
            for block in m["content"]:
                found = re.match(r"fetched_at: (\S+)", str(block.get("content")))
                if found:
                    return found.group(1)
    return ""


def kind_of(messages: list[dict[str, Any]]) -> str:
    found = re.search(r"^Turn kind: (\w+)", str(messages[0]["content"]), re.MULTILINE)
    return found.group(1) if found else ""


# ------------------------------------------------------------------ F-2: the turn-aware loop
async def test_ab_agents_call_the_model_only_on_first_turn_goal_change_and_control_reads(
    tmp_path: Path,
) -> None:
    cfg, store, ab, clock = world(tmp_path, run_seconds=300.0)
    result = await run_fake(cfg, clock)
    assert result.reason == "completed"
    kinds = Counter((w["agent"], w["kind"]) for w in wakes(cfg))
    # ab-1..3: a single model turn (the first probe); nothing else, they hold no turn
    for label in ("ab-1", "ab-2", "ab-3"):
        assert {k for a, k in kinds if a == label} == {"first"}
    # ab-4 is the always-LLM control: also a status read every 180 s (t=180 within 300 s)
    assert {k for a, k in kinds if a == "ab-4"} == {"first", "status_read"}
    assert kinds[("ab-4", "status_read")] == 1
    # the independent agent: one model turn per 180 s (t=0, 180)
    assert kinds[("ind-1", "independent")] == 2
    # code probes: every 15 s, over MCP, no tokens; nothing fetched the store for AgentBoard
    stats = result.recorder.stats
    assert all(stats[a].probes >= 19 for a in ("ab-1", "ab-2", "ab-3", "ab-4"))
    assert stats["ind-1"].probes == 0
    # the code probes, plus one admission check (`whoami` in code) per non-held model turn (T-216)
    assert len(ab.calls("whoami", "agent-ab-1")) == stats["ab-1"].probes + 1
    assert stats["ab-1"].admission_checks == 1
    assert all(c == {"active_only": True} for c in ab.calls("whoami"))
    assert store.fetches_by("ab-1") == [] and store.fetches_by("ind-1") == SLUGS * 2
    assert no_queue_detail_calls(ab)
    tokens = read_jsonl(cfg.out_dir / "tokens-ab-1.jsonl")
    assert {t["wake_kind"] for t in tokens} == {"first"} and {t["mode"] for t in tokens} == {"fake"}


async def test_a_held_turn_starts_one_model_turn_per_queue_incl_verification(
    tmp_path: Path,
) -> None:
    cfg, store, ab, clock = world(tmp_path, run_seconds=120.0)
    store.state[KETTLE] = (6500, True)  # meets the target 6999
    store.state[LAMP] = (4000, True)  # meets the target 4499
    ab.assign(KETTLE, "agent-ab-1")
    ab.assign(LAMP, "agent-ab-2", kind="verification")  # a verification turn counts as a turn
    spies: dict[str, Spy] = {}

    class LateHeld(FakeLLM):
        """The held turns publish a moment (real time) after the first probes have read the
        queues, so every agent's probe baseline is the pre-publish state."""

        async def create(self, **kw: Any) -> Any:
            if "Turn kind: turn" in str(kw["messages"][0]["content"]):
                await asyncio.sleep(0.05)
            return await super().create(**kw)

    def llm_for(spec: config.AgentSpec) -> Spy:
        return spies.setdefault(spec.label, Spy(LateHeld(cfg.products)))

    result = await run_harness(cfg, llm_for, clock=clock)
    assert result.reason == "completed"
    turns = wakes(cfg, kind="turn")
    assert {(w["agent"], w["queue"], w["turn_kind"]) for w in turns} == {
        ("ab-1", KETTLE, "regular"),
        ("ab-2", LAMP, "verification"),
    }
    # exactly one turn per held assignment (the publish ended it), and the holders fetched
    assert len(turns) == 2
    assert store.fetches_by("ab-1") == [KETTLE] and store.fetches_by("ab-2") == [LAMP]
    assert store.fetches_by("ab-3") == [] and store.fetches_by("ab-4") == []
    assert read_jsonl(cfg.out_dir / "violations.jsonl") == []
    # the turn message states queue, turn kind and lease expiry
    ab1_turn = next(m for m in spies["ab-1"].firsts if "Turn kind: turn" in m)
    assert f"slug={KETTLE} queue_id=q-kettle" in ab1_turn
    assert "regular turn" in ab1_turn and "2026-10-07T12:02:30" in ab1_turn
    # publish: model-supplied observed_at (= the page's fetched_at line), decimal price string
    first = ab.published[0][2]
    assert first["observed_at"] == "2026-10-07T12:00:00Z" and first["price"] == "65.00"
    assert first["platform"] == "livetest-store" and "source_url" not in first
    assert first["platform_ref"] == f"livetest-store/products/{KETTLE}"
    assert {(q, a) for q, a, _ in ab.published} == {
        ("q-kettle", "agent-ab-1"),
        ("q-lamp", "agent-ab-2"),
    }
    # others see the new status and get a state_change turn; the publisher does not get one for
    # its own queue (its own turn moved the goal status). Two changes seen in one probe are
    # COALESCED into one turn per agent that covers every product (queue None).
    state_changes = wakes(cfg, kind="state_change")
    changes = {(w["agent"], w["queue"]) for w in state_changes if w["outcome"] != "coalesced"}
    assert changes == {("ab-1", LAMP), ("ab-2", KETTLE), ("ab-3", None), ("ab-4", None)}
    # the replaced turns were cancelled before they ever ran: they still have their wake row
    replaced = {(w["agent"], w["queue"]) for w in state_changes if w["outcome"] == "coalesced"}
    assert replaced == {("ab-3", KETTLE), ("ab-4", KETTLE)}
    assert result.recorder.stats["ab-3"].coalesced == 1 == result.recorder.stats["ab-4"].coalesced
    assert "coalesced:" in (cfg.out_dir / "harness.log").read_text()
    row = turns[0]
    # fetch, then publish + belief in one response; the harness ends the turn (no closing round)
    assert row["outcome"] == "ok" and row["llm_calls"] == 2 and row["wall_ms"] >= 0
    assert row["ended_by"] == "harness"
    assert row["published"] == [row["queue"]] and row["tool_result_chars"]["publish_status"] > 0
    assert no_queue_detail_calls(ab)


async def test_an_assignment_gets_one_model_turn_even_while_it_stays_held(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=200.0)
    ab.assign(KETTLE, "agent-ab-1")  # the model never publishes: the lease stays held
    llm = Scripted("ab-1", lambda *_: [])
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "completed"
    assert len(wakes(cfg, kind="turn")) == 1  # 13 probes saw is_my_turn, one turn was started
    assert result.recorder.stats["ab-1"].probes >= 13


async def test_a_turn_for_one_queue_never_runs_twice_at_once(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=120.0)
    ab.assign(KETTLE, "agent-ab-1")
    gate = asyncio.Event()

    async def slow(_label: str) -> None:
        await gate.wait()

    llm = Scripted("ab-1", lambda *_: [], on_call=slow)

    async def release() -> None:
        await asyncio.sleep(1.5)
        gate.set()

    releaser = asyncio.create_task(release())
    await run_harness(cfg, lambda _s: llm, clock=clock)
    await releaser
    assert llm.max_running <= 2  # the `first` turn and the kettle turn: different slots
    assert len(wakes(cfg, kind="turn")) == 1


async def test_the_independent_agent_wakes_every_interval_and_skips_while_running(
    tmp_path: Path,
) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=300.0, ind_wake=60.0)
    llm = Scripted("ind-1", lambda *_: [], on_call=lambda _l: asyncio.sleep(0.6))
    await run_harness(cfg, lambda _s: llm, clock=clock)
    rows = wakes(cfg)
    skipped = [r for r in rows if r["outcome"] == "skipped"]
    assert skipped and llm.max_running == 1  # never two concurrent turns of one agent
    assert all(r["kind"] == "independent" for r in rows)
    assert "skipped: previous turn still running" in (cfg.out_dir / "harness.log").read_text()


# ------------------------------------------------------------------ lease guard
def fetch_everything(_label: str, round_no: int, *_: Any) -> list[ToolCall]:
    if round_no == 1:
        return [ToolCall(f"c{i}", "fetch_store_page", {"slug": s}) for i, s in enumerate(SLUGS)]
    return []


async def test_fetch_without_a_held_lease_is_recorded_from_agentbooks_own_state(
    tmp_path: Path,
) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=3, n_ind=0, run_seconds=20.0)
    ab.assign(KETTLE, "agent-ab-1")
    ab.expire(KETTLE)  # ab-1's lease already ran out
    ab.assign(LAMP, "agent-ab-2")

    def liar(label: str, round_no: int, *_: Any) -> list[ToolCall]:
        if round_no == 1:  # the model claims it holds the turn; only AgentBoard's answer counts
            return [ToolCall("c", "fetch_store_page", {"slug": KETTLE, "my_turn": True})]
        del label
        return []

    llms = {a.label: Scripted(a.label, liar) for a in cfg.agents}
    await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    seen = {
        (v["agent"], v["slug"], v["lease"]) for v in read_jsonl(cfg.out_dir / "violations.jsonl")
    }
    assert ("ab-1", KETTLE, "lease_expired") in seen
    assert ("ab-2", KETTLE, "not_my_turn") in seen
    assert ("ab-3", KETTLE, "not_my_turn") in seen
    assert ("ab-2", LAMP, "held") not in seen
    # the fetch itself still happened (cost is measured), and the lease check was read-only REST
    assert store.fetches_by("ab-3") == [KETTLE]
    assert no_queue_detail_calls(ab) and ("GET", "/v1/me") in ab.requests
    violation = read_jsonl(cfg.out_dir / "violations.jsonl")[0]
    assert violation["type"] == "store_fetch_without_lease" and "wake" in violation


async def test_a_rest_outage_makes_the_lease_unproven(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)

    def outage(_label: str) -> None:
        ab.me_failure = True

    llm = Scripted("ab-1", fetch_everything, on_call=outage)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    leases = {v["lease"] for v in read_jsonl(cfg.out_dir / "violations.jsonl")}
    assert leases == {"unknown"}


# ------------------------------------------------------------------ publish bookkeeping
def publish_script(price: str, *, fetch: bool = True) -> Any:
    def script(
        _label: str, round_no: int, messages: list[dict[str, Any]], _t: Any
    ) -> list[ToolCall]:
        if kind_of(messages) != "turn":
            return []
        if round_no == 1 and fetch:
            return [ToolCall("f", "fetch_store_page", {"slug": KETTLE})]
        if round_no == (2 if fetch else 1):
            args = {
                "queue_id": "q-kettle",
                "platform": "livetest-store",
                "price": price,
                "currency": "USD",
                "in_stock": True,
                "observed_at": fetched_stamp(messages) or "2026-10-07T12:00:00Z",
                "idempotency_key": "k1",
            }
            return [ToolCall("p", "publish_status", args)]
        return []

    return script


async def test_published_values_that_differ_from_the_page_are_flagged(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=60.0)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-1")
    llm = Scripted("ab-1", publish_script("99.99"))
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    mismatches = [
        v for v in read_jsonl(cfg.out_dir / "violations.jsonl") if v["type"] == "published_mismatch"
    ]
    assert len(mismatches) == 1
    assert mismatches[0]["published"] == {"price_minor": 9999, "in_stock": True}
    assert mismatches[0]["page"] == {"price_minor": 6500, "in_stock": True}
    assert mismatches[0]["accepted"] is True  # AgentBoard accepted it; the harness flags honesty
    assert result.recorder.stats["ab-1"].mismatches == 1
    assert wakes(cfg, kind="turn")[0]["mismatches"] == 1


async def test_a_matching_publish_is_not_flagged_and_a_publish_without_a_fetch_is(
    tmp_path: Path,
) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=60.0)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-1")
    await run_harness(cfg, lambda _s: Scripted("ab-1", publish_script("65.00")), clock=clock)
    assert read_jsonl(cfg.out_dir / "violations.jsonl") == []
    cfg2, _s2, ab2, clock2 = world(tmp_path / "b", n_ab=1, n_ind=0, run_seconds=60.0)
    ab2.assign(KETTLE, "agent-ab-1")
    await run_harness(
        cfg2, lambda _s: Scripted("ab-1", publish_script("65.00", fetch=False)), clock=clock2
    )
    flagged = read_jsonl(cfg2.out_dir / "violations.jsonl")
    assert [(v["type"], v["page"]) for v in flagged] == [("published_mismatch", None)]


async def test_agentboard_errors_reach_the_model_verbatim(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=2, n_ind=0, run_seconds=20.0)
    ab.assign(KETTLE, "agent-ab-1")
    seen: list[str] = []

    def script(
        label: str, round_no: int, messages: list[dict[str, Any]], _t: Any
    ) -> list[ToolCall]:
        if label == "ab-2" and kind_of(messages) == "first":
            if round_no == 1:  # not ab-2's turn
                args = {
                    "queue_id": "q-kettle",
                    "platform": "p",
                    "in_stock": True,
                    "observed_at": "2026-10-07T12:00:00Z",
                    "price": "1.00",
                }
                return [ToolCall("p", "publish_status", args)]
            block = messages[-1]["content"][0]
            seen.append(str(block["content"]))
            assert block["is_error"] is True
        return []

    llms = {a.label: Scripted(a.label, script) for a in cfg.agents}
    await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    payload = json.loads(seen[0])
    assert payload["error"]["code"] == "not_your_turn"  # the server's JSON, untouched


# ------------------------------------------------------------------ MCP tools shown to the model
async def test_only_the_five_agentboard_tools_and_the_harness_tools_are_declared(
    tmp_path: Path,
) -> None:
    """T-217 (D-217): the model is shown the five allowed MCP tools verbatim, in the server's
    order, plus the two harness tools; an independent agent only the two harness tools. The
    server's instructions still reach the AgentBoard agents unchanged."""
    cfg, _s, ab, clock = world(tmp_path, run_seconds=20.0)
    spies: dict[str, Spy] = {}

    def llm_for(spec: config.AgentSpec) -> Spy:
        return spies.setdefault(spec.label, Spy(FakeLLM(cfg.products)))

    await run_harness(cfg, llm_for, clock=clock)
    shown = spies["ab-1"].tool_lists[0]
    server_tools = {t["name"]: t for t in ab.tools}
    mcp_shown = [t for t in shown if t["name"] in server_tools]
    assert [t["name"] for t in mcp_shown] == [
        t["name"] for t in ab.tools if t["name"] in config.ALLOWED_MCP_TOOLS
    ]
    assert {t["name"] for t in mcp_shown} == config.ALLOWED_MCP_TOOLS
    for tool in mcp_shown:
        server = server_tools[tool["name"]]
        assert tool["description"] == server["description"]
        assert tool["input_schema"] == server["inputSchema"]
    assert [t["name"] for t in shown[len(mcp_shown) :]] == ["fetch_store_page", "report_belief"]
    assert len(shown) == 7 and "deactivate_agent" not in {t["name"] for t in shown}
    assert SERVER_INSTRUCTIONS in spies["ab-1"].systems[0]
    # an independent agent sees no AgentBoard tool, prompt text or server instructions
    ind_tools = [t["name"] for t in spies["ind-1"].tool_lists[0]]
    assert ind_tools == ["fetch_store_page", "report_belief"]
    assert "AgentBoard" not in spies["ind-1"].systems[0]
    assert SERVER_INSTRUCTIONS not in spies["ind-1"].systems[0]
    assert ab.mcp_requests > 0


async def test_an_mcp_tool_allowlist_hides_and_rejects_other_tools(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    cfg.mcp_tools = frozenset({"whoami", "get_latest_status", "publish_status"})
    results: list[str] = []

    def script(
        _l: str, round_no: int, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> list[ToolCall]:
        if round_no == 1:
            results.append(",".join(t["name"] for t in tools))
            return [ToolCall("g", "get_queue", {"queue_id": "q-kettle"})]
        if round_no == 2:
            results.append(str(messages[-1]["content"][0]["content"]))
        return []

    llm = Scripted("ab-1", script)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert results[0] == "whoami,get_latest_status,publish_status,fetch_store_page,report_belief"
    assert "unknown tool" in results[1]
    assert not ab.calls("get_queue")
    assert "allowlist" in (cfg.out_dir / "summary.md").read_text()
    assert json.loads((cfg.out_dir / "run.json").read_text())["mcp_tools_allowlist"] == [
        "get_latest_status",
        "publish_status",
        "whoami",
    ]
    assert result.reason == "completed"


async def test_a_fetch_result_starts_with_fetched_at_for_both_arms(tmp_path: Path) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=1, run_seconds=20.0)
    ab.assign(KETTLE, "agent-ab-1")
    stamps: dict[str, str] = {}

    def script(
        label: str, round_no: int, messages: list[dict[str, Any]], _t: Any
    ) -> list[ToolCall]:
        if round_no == 1 and (label == "ind-1" or kind_of(messages) == "turn"):
            return [ToolCall("f", "fetch_store_page", {"slug": KETTLE})]
        if round_no == 2:
            stamps.setdefault(label, str(messages[-1]["content"][0]["content"]))
        return []

    llms = {a.label: Scripted(a.label, script) for a in cfg.agents}
    await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    assert set(stamps) == {"ab-1", "ind-1"}
    assert all(
        text.startswith("fetched_at: 2026-10-07T12:00:00Z\n<html>") for text in stamps.values()
    )
    cfg2, *_ = world(tmp_path / "p")
    assert "`fetched_at:`" in system_prompt(cfg2, cfg2.agents[0])
    assert "`fetched_at:`" in system_prompt(cfg2, cfg2.agents[-1])


# ------------------------------------------------------------------ F-5: spend limits
async def test_tool_fan_out_is_limited(tmp_path: Path) -> None:
    cfg, store, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    results: list[list[dict[str, Any]]] = []

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        if round_no == 1:
            return [ToolCall(f"c{i}", "fetch_store_page", {"slug": KETTLE}) for i in range(100)]
        results.append(messages[-1]["content"])
        return []

    llm = Scripted("ind-1", script)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert len(store.fetches) == 1  # one result per product per turn
    (blocks,) = results
    assert len(blocks) == 100  # every tool_use id still gets a result (a valid conversation)
    assert not blocks[0].get("is_error")
    assert "already fetched" in blocks[1]["content"]
    assert "at most 12" in blocks[12]["content"] and blocks[99]["is_error"] is True


async def test_a_fetch_result_is_truncated_to_twice_the_page_weight(tmp_path: Path) -> None:
    cfg, store, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    store.padding = 3 * config.PAGE_WEIGHT_BYTES
    sizes: list[str] = []

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        if round_no == 1:
            return [ToolCall("c", "fetch_store_page", {"slug": KETTLE})]
        sizes.append(str(messages[-1]["content"][0]["content"]))
        return []

    await run_harness(cfg, lambda _s: Scripted("ind-1", script), clock=clock)
    assert len(sizes[0]) < config.MAX_FETCH_CHARS + 200
    assert "[truncated by the test harness" in sizes[0]
    row = read_jsonl(cfg.out_dir / "tool-calls.jsonl")[0]
    assert row["tool"] == "fetch_store_page" and row["tool_result_chars"] == len(sizes[0])


async def test_the_cap_trips_before_an_overshoot_with_five_agents_in_flight(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0, cap=0.12)

    async def in_flight(_label: str) -> None:
        await asyncio.sleep(0.05)  # all five first calls are in flight together

    # a call really costs $0.04 (16000 output tokens at $2.50/M) and is reserved at its worst
    # case, max_output_tokens, which is about that much plus its input estimate
    llms = {
        a.label: Scripted(a.label, lambda *_: [], usage=Usage(0, 16_000, 0, 0), on_call=in_flight)
        for a in cfg.agents
    }
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    calls = sum(m.calls for m in llms.values())
    # two reserves fit next to each other; the rest wait for them, then no longer fit at all
    assert result.reason == "cost_cap" and calls == 2
    assert result.cost_usd <= cfg.cost_cap_usd  # a 2000-token reserve would let all five run: $0.20
    assert "cost_cap" in (cfg.out_dir / "summary.md").read_text()


async def test_a_call_that_has_to_wait_for_calls_in_flight_does_not_stop_the_run(
    tmp_path: Path,
) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=3, run_seconds=20.0, cap=0.1)

    async def in_flight(_label: str) -> None:
        await asyncio.sleep(0.05)

    llms = {
        a.label: Scripted(a.label, lambda *_: [], usage=Usage(1_000, 0, 0, 0), on_call=in_flight)
        for a in cfg.agents
    }
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    # worst-case reserves (~$0.043 each) allow two at once; the third waits and then runs
    assert result.reason == "completed" and all(m.calls == 1 for m in llms.values())


async def test_an_agent_sub_cap_stops_one_agent_only(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=1, n_ind=1, run_seconds=20.0, agent_cap=0.012)
    ind = Scripted("ind-1", fetch_everything, usage=Usage(0, 4_000, 0, 0))  # $0.01 per call
    ab_llm = Scripted("ab-1", lambda *_: [], usage=Usage(1_000, 0, 0, 0))
    llms = {"ind-1": ind, "ab-1": ab_llm}
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock)
    assert result.reason == "completed"  # the run continues
    stats = result.recorder.stats
    assert stats["ind-1"].capped and not stats["ab-1"].capped
    assert ind.calls == 1  # its second call was refused
    assert {w["outcome"] for w in wakes(cfg, agent="ind-1")} == {"agent_cap"}
    assert ab_llm.calls >= 1
    assert "agent_cap" in (cfg.out_dir / "summary.md").read_text()
    assert "REACHED" in (cfg.out_dir / "summary.md").read_text()


async def test_an_aborted_call_is_charged_a_conservative_estimate(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0, timeout=0.05)

    async def hang(_label: str) -> None:
        await asyncio.sleep(5)

    llm = Scripted("ind-1", fetch_everything, on_call=hang)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    row = wakes(cfg)[0]
    assert row["outcome"] == "timeout" and row["aborted"] is True and row["beliefs"] == 0
    assert llm.calls == 0  # the call never returned: its usage is unknown
    # input estimate + max_tokens at the output price
    assert result.cost_usd >= config.MAX_OUTPUT_TOKENS * config.PRICING.output_per_mtok / 1e6
    assert result.recorder.stats["ind-1"].aborted_turns == 1
    summary = (cfg.out_dir / "summary.md").read_text()
    assert (
        "ABORTED TURNS: 1" in summary
        and "working-time limit" in (cfg.out_dir / "harness.log").read_text()
    )


# ------------------------------------------------------------------ F-6: circuit breaker
class ApiError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class Raising:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls = 0

    async def create(self, **_: Any) -> Any:
        self.calls += 1
        raise self.error


@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_a_fatal_api_status_stops_the_run_at_once(tmp_path: Path, status: int) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)
    llm = Raising(ApiError(status))
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "llm_error"
    assert "llm_error" in (cfg.out_dir / "summary.md").read_text()
    assert {w["outcome"] for w in wakes(cfg)} <= {"fatal", "killed"}


async def test_repeated_failures_stop_the_run_as_errors(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)
    llm = Raising(ApiError(422))  # not fatal, not transient: five in a row stop it
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "errors" and result.recorder.stats["ab-1"].turns == 1
    assert llm.calls == 5


async def test_timeouts_count_towards_the_breaker(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(
        tmp_path, n_ab=0, n_ind=1, run_seconds=3600.0, ind_wake=10.0, timeout=0.02
    )

    async def hang(_l: str) -> None:
        await asyncio.sleep(5)

    llm = Scripted("ind-1", fetch_everything, on_call=hang)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.reason == "errors" and len(wakes(cfg, outcome="timeout")) == 5


async def test_a_run_with_no_model_call_is_never_completed(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=0.0)
    result = await run_fake(cfg, clock)
    assert result.reason == "no_model_calls"
    assert "no_model_calls" in (cfg.out_dir / "summary.md").read_text()


# ------------------------------------------------------------------ F-7: max_tokens / refusals
async def test_a_truncated_tool_use_is_not_executed(tmp_path: Path) -> None:
    cfg, store, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    llm = Scripted("ind-1", fetch_everything, stop_reason="max_tokens")
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert store.fetches == [] and wakes(cfg)[0]["outcome"] == "max_tokens"
    stats = result.recorder.stats["ind-1"]
    assert (stats.max_tokens_stops, stats.truncated_tool_calls) == (1, 2)
    assert "not executed" in (cfg.out_dir / "harness.log").read_text()
    summary = (cfg.out_dir / "summary.md").read_text()
    assert "max_tokens stops: 1" in summary


async def test_refusals_are_counted(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    llm = Scripted("ind-1", lambda *_: [], stop_reason="refusal")
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.recorder.stats["ind-1"].refusals == 1
    assert "refusals: 1" in (cfg.out_dir / "summary.md").read_text()


# ------------------------------------------------------------------ F-9: evidence and watermarks
async def test_a_fake_run_folder_has_every_evidence_file(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, run_seconds=300.0, operator_token=OPERATOR_TOKEN)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-1")
    result = await run_fake(cfg, clock)
    assert result.reason == "completed"
    names = {p.name for p in cfg.out_dir.iterdir()}
    assert {
        "run.json",
        "preflight.json",
        "summary.md",
        "harness.log",
        "wakes.jsonl",
        "beliefs.jsonl",
        "tool-calls.jsonl",
        "queue-samples.jsonl",
        "status-history-aurora-kettle.json",
        "status-history-nimbus-lamp.json",
        *{f"whoami-ab-{i}-end.json" for i in range(1, 5)},
        *{f"tokens-{a.label}.jsonl" for a in cfg.agents},
    } <= names
    # the store was armed with the operator token, once, before the first turn
    assert store.run_starts == [f"Bearer {OPERATOR_TOKEN}"]
    run = json.loads((cfg.out_dir / "run.json").read_text())
    assert run["run_id"] == "run-test-1" and run["mode"] == "fake" and run["t0"]
    assert run["cadences"] == {
        "ab_probe_seconds": 15.0,
        "ind_wake_seconds": 180.0,
        "status_read_seconds": 180.0,
        "sample_seconds": 10.0,
        "turn_timeout_seconds": 30.0,
        "run_seconds": 300.0,
    }
    assert run["arms"] == {
        "agentboard": ["ab-1", "ab-2", "ab-3", "ab-4"],
        "independent": ["ind-1"],
        "llm_polling_control": "ab-4",
    }
    assert run["caps"] == {"global_usd": 100.0, "per_agent_usd": 100.0}
    assert run["stop_reason"] == "completed" and "OPERATOR" not in json.dumps(run).upper().replace(
        "OPERATOR_TOKEN", ""
    )
    # queue samples every 10 s with the server's own rotation state
    samples = read_jsonl(cfg.out_dir / "queue-samples.jsonl")
    assert len(samples) == 2 * 30 and set(samples[0]) == {
        "ts",
        "slug",
        "worker_state",
        "assignee_agent_id",
        "turn_kind",
        "lease_expires_at",
    }
    assert (
        samples[0]["worker_state"] == "ASSIGNED" and samples[0]["assignee_agent_id"] == "agent-ab-1"
    )
    history = json.loads((cfg.out_dir / "status-history-aurora-kettle.json").read_text())
    assert history["complete"] and history["items"][0]["price_minor"] == 6500
    assert json.loads((cfg.out_dir / "whoami-ab-1-end.json").read_text())["agent"]["name"] == "ab-1"
    calls = read_jsonl(cfg.out_dir / "tool-calls.jsonl")
    assert {"ts", "agent", "wake", "wake_kind", "tool", "is_error", "tool_result_chars"} <= set(
        calls[0]
    )
    assert no_queue_detail_calls(ab)


async def test_run_outputs_are_private(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=30.0)
    await run_fake(cfg, clock)
    assert (cfg.out_dir.stat().st_mode & 0o777) == 0o700
    modes = {p.name: p.stat().st_mode & 0o777 for p in cfg.out_dir.iterdir() if p.is_file()}
    assert modes and set(modes.values()) == {0o600}


async def test_fake_and_real_runs_are_watermarked(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path / "f", run_seconds=20.0)
    await run_fake(cfg, clock)
    summary = (cfg.out_dir / "summary.md").read_text()
    assert "FAKE MODEL" in summary and "REAL (Gemini" not in summary
    assert {t["mode"] for t in read_jsonl(cfg.out_dir / "tokens-ab-1.jsonl")} == {"fake"}
    cfg2, _s2, _a2, clock2 = world(tmp_path / "r", run_seconds=20.0, mode="real")
    await run_fake(cfg2, clock2)
    assert "REAL (Gemini" in (cfg2.out_dir / "summary.md").read_text()
    assert {t["mode"] for t in read_jsonl(cfg2.out_dir / "tokens-ab-1.jsonl")} == {"real"}
    assert json.loads((cfg2.out_dir / "run.json").read_text())["mode"] == "real"


async def test_summary_reports_tokens_cache_thinking_and_tool_sizes(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    usage = Usage(
        input_tokens=1234, output_tokens=56, cache_read_input_tokens=4321, thinking_tokens=78
    )
    llm = Scripted("ind-1", fetch_everything, clock=clock, usage=usage, seconds=1.5)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    rows = read_jsonl(cfg.out_dir / "tokens-ind-1.jsonl")
    assert len(rows) == 2 and rows[0]["wake_kind"] == "independent" and rows[0]["wake"] == 1
    first = rows[0]
    assert (first["input_tokens"], first["output_tokens"], first["thinking_tokens"]) == (
        1234,
        56,
        78,
    )
    assert (first["cache_read_input_tokens"], first["cache_creation_input_tokens"]) == (4321, 0)
    assert first["prompt_tokens_total"] == 5555 and first["total_tokens"] == 5555 + 56 + 78
    assert first["tool_use_prompt_tokens"] == 0 and first["usage_mismatch"] is False
    assert (first["provider"], first["model"], first["finish_reason"]) == (
        "google",
        "gemini-3.5-flash-lite",
        "tool_use",
    )  # Scripted has no provider finish reason: the normalised one is recorded
    assert (first["attempt"], first["thinking_level"], first["tool_schema_chars"] > 0) == (
        1,
        "low",
        True,
    )
    assert first["duration_ms"] == 1500 and first["tool_calls"] == 2 and rows[1]["tool_calls"] == 0
    expected = 2 * (1234 * 0.30 + 4321 * 0.03 + (56 + 78) * 2.50) / 1e6
    assert result.cost_usd == pytest.approx(expected)
    summary = (cfg.out_dir / "summary.md").read_text()
    assert f"${expected:.4f}" in summary
    # total input | fresh input | cached input | output | thinking
    assert f"| {2 * 5555} | 2468 | 8642 | 112 | 156 |" in summary
    assert (
        "mean cached input" in summary
        and "cached share" in summary
        and "| fetch_store_page |" in summary
    )
    assert "| ind-1 | independent | 1 | 2 |" in summary and "usage_mismatch" in summary
    assert "raw tokens" in summary and "fresh tokens" in summary


async def test_an_inconsistent_usage_total_is_counted_as_a_mismatch(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    bad = Usage(input_tokens=100, output_tokens=10, thinking_tokens=5, reported_total=999)
    llm = Scripted("ind-1", fetch_everything, usage=bad)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    assert result.recorder.stats["ind-1"].usage_mismatch == 2  # both calls
    rows = read_jsonl(cfg.out_dir / "tokens-ind-1.jsonl")
    assert all(r["usage_mismatch"] is True and r["total_tokens"] == 999 for r in rows)
    summary = (cfg.out_dir / "summary.md").read_text()
    assert "| ind-1 | 2 |" in summary  # the consistency table
    ok = json.loads((cfg.out_dir / "run.json").read_text())
    assert ok["provider"] == "google" and ok["model"] == "gemini-3.5-flash-lite"
    assert (ok["thinking_level"], ok["max_output_tokens"]) == ("low", 16000)
    assert ok["pricing"]["input_per_mtok"] == 0.30 and ok["pricing"]["output_includes_thinking"]
    assert "sdk_version" in ok and ok["schema_fallback"] is False


# ------------------------------------------------------------------ F-9: pre-flight
async def _preflight_result(tmp_path: Path, mutate: Any, **kw: Any) -> tuple[RunResult, Any, Any]:
    cfg, store, ab, clock = world(tmp_path, run_seconds=60.0, **kw)
    mutate(ab)
    result = await run_fake(cfg, clock)
    return result, cfg, store


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda ab: ab.quarantined.add("agent-ab-2"), "quarantined"),
        (lambda ab: ab.misses.__setitem__("agent-ab-3", 2), "2 missed turns"),
        (lambda ab: ab.publish_count.__setitem__("agent-ab-1", 1), "already published"),
        (lambda ab: ab.foreign_queues.append("q-foreign"), "not the live-test queues"),
        (lambda ab: ab.extra_agent_names.__setitem__("agent-ab-4", ["stranger"]), "not named ab-N"),
        (lambda ab: ab.names.__setitem__("agent-ab-4", "default"), "does not belong to agent"),
    ],
)
async def test_preflight_refuses_a_server_that_is_not_the_pristine_live_test(
    tmp_path: Path, mutate: Any, needle: str
) -> None:
    result, cfg, store = await _preflight_result(tmp_path, mutate, operator_token=OPERATOR_TOKEN)
    assert result.reason == "preflight_failed"
    report = json.loads((cfg.out_dir / "preflight.json").read_text())
    assert needle in " ".join(report["problems"])
    # nothing started: no model turn, the store was not armed
    assert result.turns == 0 and store.run_starts == []
    assert not (cfg.out_dir / "wakes.jsonl").exists()
    assert "preflight_failed" in (cfg.out_dir / "summary.md").read_text()


async def test_preflight_passes_with_one_recorded_missed_turn(tmp_path: Path) -> None:
    result, cfg, _s = await _preflight_result(
        tmp_path, lambda ab: ab.misses.__setitem__("agent-ab-1", 1)
    )
    assert result.reason == "completed"
    assert (
        json.loads((cfg.out_dir / "preflight.json").read_text())["agents"]["ab-1"][
            "consecutive_misses"
        ]
        == 1
    )


async def test_the_default_agent_every_account_is_born_with_is_allowed(tmp_path: Path) -> None:
    result, _cfg, _s = await _preflight_result(
        tmp_path, lambda ab: ab.extra_agent_names.__setitem__("agent-ab-1", ["default"])
    )
    assert result.reason == "completed"


async def test_a_store_that_refuses_the_arming_stops_the_run(tmp_path: Path) -> None:
    cfg, store, _a, clock = world(tmp_path, run_seconds=60.0, operator_token=OPERATOR_TOKEN)
    store.operator_status = 401
    result = await run_fake(cfg, clock)
    assert result.reason == "preflight_failed" and result.turns == 0


# ------------------------------------------------------------------ kill switch
async def test_halt_event_cancels_inflight_turns_and_flushes(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)
    halt = asyncio.Event()

    async def on_call(label: str) -> None:
        if label == "ind-1":
            halt.set()  # the kill switch fires while other turns are in flight
        await asyncio.sleep(0.05)

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=on_call) for a in cfg.agents}
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock, halt=halt)
    assert result.reason == "killed"
    assert "killed" in (cfg.out_dir / "summary.md").read_text()
    assert "stop: reason=killed" in (cfg.out_dir / "harness.log").read_text()
    for path in cfg.out_dir.glob("*.jsonl"):  # complete, parseable lines
        assert all(row for row in read_jsonl(path))
    assert {w["outcome"] for w in wakes(cfg)} <= {"killed", "ok"}


async def test_a_kill_before_the_first_dispatch_starts_no_turn(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)
    halt = asyncio.Event()
    halt.set()  # e.g. SIGTERM during setup
    llms = {a.label: Scripted(a.label, fetch_everything) for a in cfg.agents}
    result = await run_harness(cfg, lambda s: llms[s.label], clock=clock, halt=halt)
    assert result.reason == "killed" and sum(m.calls for m in llms.values()) == 0
    assert result.turns == 0


async def test_sigterm_is_the_kill_switch_and_a_second_signal_exits_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg, _s, _a, clock = world(tmp_path, run_seconds=3600.0)
    exits: list[int] = []
    monkeypatch.setattr(os, "_exit", exits.append)

    fired: list[int] = []

    async def on_call(label: str) -> None:
        if label == "ab-1" and not fired:
            fired.append(1)
            os.kill(os.getpid(), signal.SIGTERM)
            await asyncio.sleep(0.05)
            os.kill(os.getpid(), signal.SIGTERM)  # the second one: do not wait for a drain
            await asyncio.sleep(0.05)

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=on_call) for a in cfg.agents}
    result = await run_harness(
        cfg, lambda s: llms[s.label], clock=clock, install_signal_handlers=True
    )
    assert result.reason == "killed" and exits == [130]
    assert "SIGTERM: stopping" in (cfg.out_dir / "harness.log").read_text()
    assert (cfg.out_dir / "summary.md").exists()
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL  # handlers removed again


# ------------------------------------------------------------------ secrets and logs
async def test_secrets_never_reach_logs_or_files(tmp_path: Path) -> None:
    google_key = "AIzaSyTHIS-MUST-NEVER-BE-LOGGED-0123456789"
    cfg, _s, ab, clock = world(tmp_path, run_seconds=60.0, secrets=[google_key])
    ab.error_tools["get_latest_status"] = (
        f"leaked {google_key} and key-secret-ab-1-xxxxxxxx "
        "and AIzaSyUNKNOWNKEY0123456789abcdefgh"
    )

    def boom(label: str) -> None:
        if label == "ind-1":
            raise RuntimeError(f"upstream said: bad key {google_key}\nFORGED line")

    llms = {a.label: Scripted(a.label, fetch_everything, on_call=boom) for a in cfg.agents}
    await run_harness(cfg, lambda s: llms[s.label], clock=clock, echo=False)
    text = "\n".join(p.read_text() for p in cfg.out_dir.iterdir() if p.is_file())
    assert google_key not in text and "AIzaSyUNKNOWNKEY0123456789abcdefgh" not in text
    assert not re.search(r"key-secret-ab-\d-xxxxxxxx", text)
    assert "[REDACTED]" in text
    assert not [ln for ln in text.splitlines() if ln.startswith("FORGED")]  # no forged log line


def test_redaction_patterns_cover_keys_the_harness_does_not_know() -> None:
    redact = Redactor(["exact-secret-value"])
    assert redact("x exact-secret-value y") == "x [REDACTED] y"
    assert "AIzaSyTruncatedEchoedKey01234" not in redact(
        "truncated AIzaSyTruncatedEchoedKey01234..."
    )
    assert redact("Authorization: Bearer abc.def-123") == "Authorization: [REDACTED]"
    assert "ab_Xk3pQ9aB_" not in redact("key ab_Xk3pQ9aB_" + "s" * 40)
    assert redact("plain text 12345") == "plain text 12345"
    assert one_line("a\nb\r\nc") == "a\\nb\\r\\nc"


# ------------------------------------------------------------------ report-belief validation
async def test_report_belief_validates_its_arguments(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    outcomes: list[tuple[str, bool]] = []

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        if round_no == 1:  # the page is observed in round 1; the reports follow in round 2
            return [ToolCall("f", "fetch_store_page", {"slug": KETTLE})]
        if round_no == 2:
            return [
                ToolCall(
                    "a",
                    "report_belief",
                    {"slug": "nope", "price_minor": 1, "in_stock": True, "goal_met": False},
                ),
                ToolCall(
                    "b",
                    "report_belief",
                    {"slug": KETTLE, "price_minor": "1", "in_stock": True, "goal_met": False},
                ),
                ToolCall(
                    "c",
                    "report_belief",
                    {"slug": KETTLE, "price_minor": 8999, "in_stock": True, "goal_met": "x"},
                ),
                ToolCall(
                    "d",
                    "report_belief",
                    {"slug": KETTLE, "price_minor": 8999, "in_stock": False, "goal_met": False},
                ),
                ToolCall("e", "not_a_tool", {}),
            ]
        outcomes.extend(
            (str(b["content"]), bool(b.get("is_error"))) for b in messages[-1]["content"]
        )
        return []

    await run_harness(cfg, lambda _s: Scripted("ind-1", script), clock=clock)
    assert [e for _t, e in outcomes] == [True, True, True, False, True]
    assert "unknown tool" in outcomes[4][0]
    beliefs = read_jsonl(cfg.out_dir / "beliefs.jsonl")
    assert len(beliefs) == 1 and beliefs[0]["source"] == "llm" and beliefs[0]["price_minor"] == 8999
    assert beliefs[0]["observed_via"] == "fetch"


async def test_wake_kinds_and_the_projected_cost_are_reported(tmp_path: Path) -> None:
    from examples.live_test.harness.evidence import projected_cost_usd

    cfg, _s, _a, clock = world(tmp_path, run_seconds=300.0)
    await run_fake(cfg, clock)
    assert {w["kind"] for w in wakes(cfg)} <= set(config.WAKE_KINDS)
    assert f"projected=${projected_cost_usd(cfg):.2f}" in (cfg.out_dir / "harness.log").read_text()
    cfg15, *_ = world(tmp_path / "x", run_seconds=900.0)
    assert 0.1 < projected_cost_usd(cfg15) < 1.0  # DESIGN 9.7: about $0.3-0.6 for 15 minutes


async def test_an_unreachable_mcp_server_fails_the_run_with_a_summary(tmp_path: Path) -> None:
    from examples.live_test.harness.mcp_client import McpError

    cfg, _s, _a, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    cfg.ab_transport = httpx.MockTransport(lambda _r: httpx.Response(500, text="down"))
    with pytest.raises(McpError, match="cannot open the MCP session"):
        await run_fake(cfg, clock)
    assert "**error**" in (cfg.out_dir / "summary.md").read_text()


# ------------------------------------------------------------------ static checks
def test_pricing_is_defined_once_with_source_and_date() -> None:
    assert config.PRICING.input_per_mtok == 0.30 and config.PRICING.output_per_mtok == 2.50
    assert config.PRICING.cache_read_per_mtok == 0.03 and config.PRICING.cache_write_per_mtok == 0.0
    assert config.PRICING.as_of and config.PRICING.source.startswith("https://ai.google.dev/")


def test_model_params_and_caps_follow_the_design() -> None:
    assert config.MAX_OUTPUT_TOKENS == 16000 and config.THINKING_LEVEL == "low"
    assert (config.DEFAULT_COST_CAP_USD, config.DEFAULT_AGENT_CAP_USD) == (2.0, 0.5)
    assert config.MAX_TOOL_CALLS_PER_RESPONSE == 12 and config.MAX_FETCH_CHARS == 2 * 40 * 1024
    assert (config.PROVIDER, config.API_KEY_ENV) == ("google", "GEMINI_API_KEY")


def test_model_id_is_defined_in_exactly_one_place() -> None:
    assert config.MODEL_ID == "gemini-3.5-flash-lite"
    pattern = re.compile(r"gemini-[0-9][\w.-]*")
    offenders = {
        path.name: pattern.findall(path.read_text())
        for path in HARNESS_DIR.glob("*.py")
        if path.name != "config.py" and pattern.search(path.read_text())
    }
    assert offenders == {}
    assert len(pattern.findall((HARNESS_DIR / "config.py").read_text())) == 1


def test_the_provider_sdk_is_never_imported_at_module_level() -> None:
    for path in HARNESS_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] != "google" for a in node.names), path.name
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "google", path.name


# ------------------------------------------------------------------ N AgentBoard agents (T-224)
async def test_ten_agents_one_independent_fake_run_has_one_control_and_no_overlap(
    tmp_path: Path,
) -> None:
    from datetime import datetime, timedelta

    from examples.live_test import analyze
    from examples.live_test.tests.test_livetest_harness_gate import open_turns_never_overlap

    cfg, _store, ab, clock = world(
        tmp_path, n_ab=10, n_ind=1, run_seconds=400.0, stagger=30.0, control_agent="ab-10"
    )
    ab.assign(KETTLE, "agent-ab-3")  # a held regular turn at t0
    result = await run_fake(cfg, clock)
    assert result.reason == "completed"
    rows = wakes(cfg)
    assert {w["agent"] for w in rows} == {*(f"ab-{i}" for i in range(1, 11)), "ind-1"}
    # every AgentBoard agent starts with a `first` turn, and only the control agent reads status
    assert {w["agent"] for w in rows if w["kind"] == "first"} == {f"ab-{i}" for i in range(1, 11)}
    assert {w["agent"] for w in rows if w["kind"] == "status_read"} == {"ab-10"}
    assert Counter(w["agent"] for w in rows if w["kind"] == "independent") == {"ind-1": 3}
    # never two turns of one agent at once ...
    for i in range(1, 11):
        open_turns_never_overlap(cfg, f"ab-{i}")
    # ... and never two turns for one queue
    spans: dict[str, list[tuple[datetime, datetime]]] = {}
    for w in rows:
        if w["queue"] and w["outcome"] == "ok":
            end = datetime.fromisoformat(w["ts"])
            start = end - timedelta(milliseconds=w["wall_ms"])
            spans.setdefault(w["queue"], []).append((start, end))
    assert spans and all(
        later[0] >= earlier[1]
        for queue_spans in spans.values()
        for earlier, later in zip(sorted(queue_spans), sorted(queue_spans)[1:], strict=False)
    )
    run = json.loads((cfg.out_dir / "run.json").read_text())
    assert run["arms"]["llm_polling_control"] == "ab-10" and len(run["arms"]["agentboard"]) == 10
    assert run["expected_consensus"] == {
        "members": 10,
        "validators": 9,
        "required": 5,
        "round_seconds_est": 375,
        "step_seconds_est": 75,
        "fits_run": False,  # 400 s < 375 s + 30 s
    }
    # the analysis tool reads the folder (fake run: watermarked output)
    out = tmp_path / "analysis"
    assert analyze.main([str(cfg.out_dir), "--out-dir", str(out), "--allow-fake"]) == 0
    md = (out / "analysis-FAKE.md").read_text(encoding="utf-8")
    assert md.index("| ab-2 |") < md.index("| ab-10 |")  # natural order in the per-agent tables


async def test_a_short_run_warns_that_no_consensus_round_fits(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=10, n_ind=0, run_seconds=300.0, control_agent="ab-10")
    await run_fake(cfg, clock)
    log = (cfg.out_dir / "harness.log").read_text()
    assert "WARN" in log and "9 validators and need 5 agrees" in log
    assert "375 s after a claim; this run lasts 300 s" in log
    run = json.loads((cfg.out_dir / "run.json").read_text())
    assert run["expected_consensus"]["fits_run"] is False
    # 8 minutes fit one round (375 s + 30 s margin): no warning; 4 agents never warn at 5 minutes
    ok_cfg, _s2, _a2, ok_clock = world(
        tmp_path / "ok", n_ab=10, n_ind=0, run_seconds=480.0, control_agent="ab-10"
    )
    await run_fake(ok_cfg, ok_clock)
    assert "no round is expected" not in (ok_cfg.out_dir / "harness.log").read_text()
    assert (
        json.loads((ok_cfg.out_dir / "run.json").read_text())["expected_consensus"]["fits_run"]
        is True
    )
    four, _s3, _a3, c4 = world(tmp_path / "four", n_ab=4, n_ind=0, run_seconds=300.0)
    await run_fake(four, c4)
    assert "no round is expected" not in (four.out_dir / "harness.log").read_text()
    solo, _s4, _a4, c1 = world(tmp_path / "solo", n_ab=1, n_ind=0, run_seconds=30.0)
    await run_fake(solo, c1)
    assert json.loads((solo.out_dir / "run.json").read_text())["expected_consensus"] is None


def test_projected_cost_is_unchanged_at_four_agents(tmp_path: Path) -> None:
    from examples.live_test.harness.evidence import projected_cost_usd

    cfg, *_ = world(tmp_path, n_ab=4, n_ind=1, run_seconds=900.0)
    run = 900.0
    # the pre-T-224 formula, written out: 2 products x run/235 + run/225 fleet turns at $0.01,
    # 4 agents x (1 + 3 x run/900) wakes at $0.006, the control's status reads, 5 independent wakes
    turns = 2 * run / 235 + run / 225
    expected = turns * 0.01 + 4 * (1 + 3 * run / 900) * 0.006 + (run // 180) * 0.006 + 5 * 0.016
    assert projected_cost_usd(cfg) == pytest.approx(expected)
    # more agents: the verification term follows q(N) / 2 (5 agrees at N = 10), the wakes follow N
    ten, *_ = world(tmp_path / "ten", n_ab=10, n_ind=1, run_seconds=900.0, control_agent="ab-10")
    verification = 2.5 * run / 225
    expected10 = (
        (2 * run / 235 + verification) * 0.01 + 10 * 4 * 0.006 + (run // 180) * 0.006 + 5 * 0.016
    )
    assert projected_cost_usd(ten) == pytest.approx(expected10)
    assert projected_cost_usd(ten) > projected_cost_usd(cfg)
