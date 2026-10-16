# ruff: noqa: PLR2004, E501  # the fixture's expected numbers are the point of these tests
"""`examples/live_test/claude_code/report.py` (T-226 WP-C): the pilot report on synthetic runs.

The run folders are hand-built and small (`meta.json` plus one log per agent), and the expected
rows are worked out from the events in each fixture, not copied from the tool's output.

Store schedule (`meta.json`, t0 = 2026-10-14T01:00:00Z): 89.99 in stock at +0; 59.99 out of stock
(the decoy) from +240; 89.99 in stock from +300; 64.99 in stock from +480 (the goal, target 69.99).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


def _load_report() -> ModuleType:
    """report.py is a script in `claude_code/`, not a package: load it by its path."""
    path = Path(__file__).resolve().parents[1] / "claude_code" / "report.py"
    spec = importlib.util.spec_from_file_location("claude_code_report", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["claude_code_report"] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


report = _load_report()

T0 = datetime(2026, 10, 14, 1, 0, 0, tzinfo=UTC)
BROWSE = "/fixture/gstack/browse/dist/browse"
BASE_META: dict[str, Any] = {
    "model": "claude-haiku-5-5",
    "t0": int(T0.timestamp()),
    "end": int(T0.timestamp()) + 600,
    "every": 30,
    "target_minor": 6999,
    "initial_price_minor": 8999,
    "initial_stock": 12,
    "schedule": [
        {"at_seconds": 240, "price_minor": 5999, "stock_count": 0},
        {"at_seconds": 300, "price_minor": 8999, "stock_count": 12},
        {"at_seconds": 480, "price_minor": 6499, "stock_count": 12},
    ],
}

# Expected report rows (the per-agent table, the per-arm table, the waiter section).
SESSION_AB1_ROW = (
    "| ab-1 | 1 | 3 | 6,000 | 0 | 0 | 50 | 0.001 | 0.020 | 0.000 | 1 | 2 | 1 (0) | 0 | - |"
)
SESSION_AB2_ROW = (
    "| ab-2 | 1 | 3 | 3,000 | 0 | 0 | 30 | 0.000 | 0.030 | 0.000 | 1 | 2 | 2 (1) | 1 | - |"
)
SESSION_SOLO_ROW = (
    "| solo-1 | 2 | 2 | 2,000 | 0 | 0 | 20 | 0.000 | 0.020 | 0.000 | 2 | 0 | 0 (0) | 0 | t+480 s |"
)
SESSION_AGENTBOARD_ROW = "| AgentBoard | 2 | 3.0 | 0.000 | 0.001 | 0.050 | 2 | 1.0 | 1,513 | - |"
SESSION_INDEPENDENT_ROW = (
    "| independent | 1 | 2.0 | 0.000 | 0.000 | 0.020 | 2 | 2.0 | 1,010 | 0 s (1/1 agents) |"
)
# Expected rows of the waiter-llm fixtures (see ab1_waiter and ab2_waiter below).
WAITER_AB1_ROW = "| ab-1 | 6 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |"
WAITER_AB2_ROW = "| ab-2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |"
WAITER_TOTAL = "- **Waiter, all agents:** 7 turns started, 0 skipped for the lease, 0 polls."
AB_ARM_ROW = (
    "| AgentBoard | 2 | 6.0 | 0.001 | 0.001 | 0.060 | 6 | 3.0 | 1,010 | 20 s (1/2 agents) |"
)


def iso(offset: float) -> str:
    return (T0 + timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- stream-json and waiter line builders ------------------------------------------------


def init() -> dict[str, Any]:
    return {"type": "system", "subtype": "init"}


def result(cost: float, text: str = "") -> dict[str, Any]:
    return {
        "type": "result",
        "subtype": "success",
        "num_turns": 1,
        "total_cost_usd": cost,
        "result": text,
    }


def msg(
    message_id: str,
    *blocks: dict[str, Any],
    input_tokens: int = 1000,
    output_tokens: int = 10,
) -> dict[str, Any]:
    usage = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }
    message = {"id": message_id, "content": list(blocks), "usage": usage}
    return {"type": "assistant", "message": message}


def goto(tool_id: str) -> dict[str, Any]:
    command = f"{BROWSE} goto http://127.0.0.1:8100/products/aurora-kettle"
    return {"type": "tool_use", "id": tool_id, "name": "Bash", "input": {"command": command}}


def publish(tool_id: str, price: str, in_stock: str, observed: str) -> dict[str, Any]:
    arguments = {
        "queue_id": "q1",
        "platform": "hearthside-goods",
        "price": price,
        "currency": "USD",
        "in_stock": in_stock,
        "observed_at": observed,
    }
    return {
        "type": "tool_use",
        "id": tool_id,
        "name": "mcp__agentboard__publish_status",
        "input": arguments,
    }


def wait_for_change(tool_id: str) -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": tool_id,
        "name": "mcp__agentboard__wait_for_change",
        "input": {},
    }


def tool_result(tool_id: str, error: bool = False) -> dict[str, Any]:
    block = {"type": "tool_result", "tool_use_id": tool_id, "is_error": error}
    return {"type": "user", "message": {"content": [block]}}


def waiter(event: str, **fields: Any) -> dict[str, Any]:
    return {"type": "waiter", "event": event, "queue_id": "q1", **fields}


def your_turn(exit_code: int = 0, kind: str = "regular") -> dict[str, Any]:
    return waiter("your_turn", turn_kind=kind, hook_exit=exit_code, hook_seconds=12.5)


def make_meta(ab: int, solo: int, ab_mode: str | None = None) -> dict[str, Any]:
    data = {**BASE_META, "ab": ab, "solo": solo}
    if ab_mode is not None:
        data["ab_mode"] = ab_mode
    return data


def make_run(tmp_path: Path, meta: dict[str, Any], logs: dict[str, list[dict[str, Any]]]) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    (run / "meta.json").write_text(json.dumps(meta))
    (run / "events.log").write_text("noise that is not an agent log\n")  # the report ignores it
    for name, events in logs.items():
        (run / name).write_text("".join(json.dumps(event) + "\n" for event in events))
    return run


def report_lines(run: Path) -> list[str]:
    # `report` is loaded from a script by path (_load_report), so its attributes are Any
    text: str = report.report(run)
    return text.splitlines()


# --- fixtures ----------------------------------------------------------------------------------


def ab1_session() -> list[dict[str, Any]]:
    """Session mode, one session: a store visit, a correct publish, a wait (3 model calls)."""
    return [
        init(),
        msg("m1", goto("t1")),
        msg("m2", publish("t2", "89.99", "Y", iso(10)), input_tokens=2000, output_tokens=30),
        tool_result("t2"),
        msg("m3", wait_for_change("t3"), input_tokens=3000),
        result(0.02, "DONE"),
    ]


def ab2_session() -> list[dict[str, Any]]:
    """Session mode: a stale publish (89.99 in stock at +250, when the decoy is out of stock),
    then a publish the server refuses (one publish error)."""
    return [
        init(),
        msg("m1", goto("t1")),
        msg("m2", publish("t2", "89.99", "Y", iso(250))),
        tool_result("t2"),
        msg("m3", publish("t3", "59.99", "N", iso(260))),
        tool_result("t3", error=True),
        result(0.03, "DONE"),
    ]


def solo_checks() -> list[dict[str, Any]]:
    """Independent mode: a check at +5 (89.99, no goal), then one at +480 that meets the goal."""
    return [
        init(),
        msg("m1", goto("t1")),
        result(0.01, f"CHECK 89.99 Y NOT_MET {iso(5)}"),
        init(),
        msg("m2", goto("t2")),
        result(0.01, f"CHECK 64.99 Y MET {iso(480)}\nGOAL_MET aurora-kettle 64.99 {iso(480)}"),
    ]


def ab1_waiter() -> list[dict[str, Any]]:
    """waiter-llm, one agent: six wakes, five of them a model session (one per turn).

    +3   session: visit, publish 89.99 Y (correct)
    +95  session (verification): visit, publish 89.99 Y (correct)
    +245 session: visit, publish 59.99 N (the decoy, correct)
    +275 the hook exits 64 (a hook failure), no session
    +305 session: visit, publish 89.99 Y (correct)
    +485 session: visit, publish 64.99 Y (correct)
    +500 the waiter's goal_met line
    """
    return [
        init(),
        msg("m1", goto("t1")),
        msg("m2", publish("t2", "89.99", "Y", iso(3))),
        tool_result("t2"),
        result(0.01, "PUBLISHED 89.99 Y " + iso(3)),
        your_turn(0),
        init(),
        msg("m3", goto("t3")),
        msg("m4", publish("t4", "89.99", "Y", iso(95))),
        tool_result("t4"),
        result(0.01, "PUBLISHED 89.99 Y " + iso(95)),
        your_turn(0, kind="verification"),
        init(),
        msg("m5", goto("t5")),
        msg("m6", publish("t6", "59.99", "N", iso(245))),
        tool_result("t6"),
        result(0.01, "PUBLISHED 59.99 N " + iso(245)),
        your_turn(0),
        your_turn(64),
        init(),
        msg("m7", goto("t7")),
        msg("m8", publish("t8", "89.99", "Y", iso(305))),
        tool_result("t8"),
        result(0.01, "PUBLISHED 89.99 Y " + iso(305)),
        your_turn(0),
        init(),
        msg("m9", goto("t9")),
        msg("m10", publish("t10", "64.99", "Y", iso(485))),
        tool_result("t10"),
        result(0.01, "PUBLISHED 64.99 Y " + iso(485)),
        your_turn(0),
        waiter("goal_met", text=f"GOAL_MET q1 64.99 {iso(500)}"),
    ]


def ab2_waiter() -> list[dict[str, Any]]:
    """waiter-llm, a second agent: one session whose publish (59.99 out of stock at +161) is wrong:
    the page says 89.99 in stock."""
    return [
        init(),
        msg("m1", goto("t1")),
        msg("m2", publish("t2", "59.99", "N", iso(161))),
        tool_result("t2"),
        result(0.01, "PUBLISHED 59.99 N " + iso(161)),
        your_turn(0),
    ]


def test_session_run_keeps_the_per_agent_and_arm_numbers(tmp_path: Path) -> None:
    run = make_run(
        tmp_path,
        make_meta(ab=2, solo=1),  # no `ab_mode` key: a run from before the field existed
        {"ab-1.jsonl": ab1_session(), "ab-2.jsonl": ab2_session(), "solo-1.jsonl": solo_checks()},
    )
    lines = report_lines(run)

    header = "AgentBoard mode `session` (one long session per agent, woken by wait_for_change)."
    assert any(line.startswith(header) for line in lines)
    assert SESSION_AB1_ROW in lines
    assert SESSION_AB2_ROW in lines  # the stale publish and the refused one are both counted
    assert SESSION_SOLO_ROW in lines
    assert SESSION_AGENTBOARD_ROW in lines
    assert SESSION_INDEPENDENT_ROW in lines
    assert "## Waiter" not in lines


def test_agentboard_only_run_has_no_independent_rows(tmp_path: Path) -> None:
    run = make_run(
        tmp_path,
        make_meta(ab=1, solo=0, ab_mode="session"),
        {"ab-1.jsonl": ab1_session()},
    )
    lines = report_lines(run)

    assert SESSION_AB1_ROW in lines
    assert not any(line.startswith("| independent") for line in lines)
    assert "## Waiter" not in lines


def test_solo_only_run_has_no_agentboard_rows_and_flags_a_false_goal(tmp_path: Path) -> None:
    # The only check claims the goal at +100, when the store is at 89.99 in stock: a false claim.
    false_claim = [
        init(),
        msg("m1", goto("t1")),
        result(0.01, f"CHECK 59.99 N MET {iso(100)}\nGOAL_MET aurora-kettle 59.99 {iso(100)}"),
    ]
    run = make_run(tmp_path, make_meta(ab=0, solo=1), {"solo-1.jsonl": false_claim})
    lines = report_lines(run)

    solo_row = (
        "| solo-1 | 1 | 1 | 1,000 | 0 | 0 | 10 | 0.000 | 0.010 | 0.000 | 1 | 0 | 0 (0) | 1 | "
    )
    assert solo_row + "t+100 s (FALSE) |" in lines  # the wrong reading is counted too
    assert "| independent | 1 | 1.0 | 0.000 | 0.000 | 0.010 | 1 | 1.0 | 1,010 | - |" in lines
    assert not any(line.startswith("| AgentBoard") for line in lines)


# --- waiter mode: wakes, sessions, store visits ----------------------------------------------


def test_waiter_run_counts_wakes_sessions_and_store_visits(tmp_path: Path) -> None:
    run = make_run(
        tmp_path,
        make_meta(ab=2, solo=0, ab_mode="waiter-llm"),
        {"ab-1.jsonl": ab1_waiter(), "ab-2.jsonl": ab2_waiter()},
    )
    lines = report_lines(run)

    header = "AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn"
    assert any(line.startswith(header) for line in lines)
    # 5 sessions x (goto + publish) = 10 model calls; one store visit per session
    ab1_row = "| ab-1 | 5 | 10 | 10,000 | 0 | 0 | 100 | 0.001 | 0.050 | 0.000 | 5 | 5 | 5 (0) | 0 | t+500 s |"
    assert ab1_row in lines
    ab2_row = (
        "| ab-2 | 1 | 2 | 2,000 | 0 | 0 | 20 | 0.000 | 0.010 | 0.000 | 1 | 1 | 1 (0) | 1 | - |"
    )
    assert ab2_row in lines
    assert "## Waiter" in lines
    assert WAITER_AB1_ROW in lines
    assert WAITER_AB2_ROW in lines
    assert WAITER_TOTAL in lines
    assert AB_ARM_ROW in lines
    assert not any("Gate" in line for line in lines)


def test_waiter_goal_met_text_sets_the_first_goal(tmp_path: Path) -> None:
    run = make_run(
        tmp_path,
        make_meta(ab=1, solo=0, ab_mode="waiter-llm"),
        {"ab-1.jsonl": ab1_waiter()},
    )
    agent = report.load(run / "ab-1.jsonl")
    meta = json.loads((run / "meta.json").read_text())

    assert report.first_goal(agent) == float(BASE_META_T0 + 500)
    assert report.goal_met_at(meta) == float(BASE_META_T0 + 480)
    assert agent.waiter_events == {"your_turn": 6, "goal_met": 1}


def test_waiter_counts_hook_failures_and_verification_wakes(tmp_path: Path) -> None:
    run = make_run(
        tmp_path,
        make_meta(ab=1, solo=0, ab_mode="waiter-llm"),
        {"ab-1.jsonl": ab1_waiter()},
    )
    agent = report.load(run / "ab-1.jsonl")

    assert agent.waiter_events["your_turn"] == 6
    assert agent.wakes == 6
    assert agent.verification_wakes == 1
    assert agent.hook_failures == 1  # the hook_exit 64 with no session behind it
    assert agent.skipped_turns == 0


def test_skipped_turn_is_not_a_wake_and_a_cut_hook_is(tmp_path: Path) -> None:
    """A `lease_too_short` warning starts no hook, so it is not a wake. A hook cut by a signal
    (`interrupted` with a `turn_kind`) did start, so it is a wake and a failure. The `exit`,
    `retry` and a signal that cut no hook (no `turn_kind`) are counted by name only."""
    skipped = waiter(
        "warning", turn_kind="regular", text="lease_too_short: turn not started (minimum 8s)"
    )
    events = [
        skipped,
        waiter("retry", text="http 429; waiting 5s (Retry-After)"),
        your_turn(0),
        waiter("interrupted", turn_kind="regular", text="SIGTERM"),
        waiter("interrupted", text="SIGINT"),
        waiter("exit", text="until-epoch reached"),
    ]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": events})
    agent = report.load(run / "ab-1.jsonl")

    assert agent.wakes == 2  # one your_turn and one cut hook; the skipped turn is not a wake
    assert agent.hook_failures == 1  # the cut hook; the your_turn exited 0
    assert agent.skipped_turns == 1
    assert agent.waiter_events["exit"] == 1
    # wakes 2, verification 0, hook failures 1, skipped 1, errors 0, exits 1, interrupted lines 2
    skipped_row = "| ab-1 | 2 | 0 | 1 | 1 | 0 | 1 | 2 | 0 |"
    assert skipped_row in report_lines(run)


def test_waiter_run_has_wakes_and_no_gate_columns(tmp_path: Path) -> None:
    turn = [
        init(),
        msg("m1", goto("t1")),
        msg("m2", publish("t2", "89.99", "Y", iso(3))),
        tool_result("t2"),
        result(0.01, "PUBLISHED 89.99 Y " + iso(3)),
    ]
    events = [your_turn(0), *turn, your_turn(0)]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": events})
    lines = report_lines(run)

    assert (
        "| ab-1 | 1 | 2 | 2,000 | 0 | 0 | 20 | 0.000 | 0.010 | 0.000 | 1 | 1 | 1 (0) | 0 | - |"
        in lines
    )
    # two wakes; the waiter table has no gate columns
    assert "| ab-1 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |" in lines
    assert not any("Gate" in line for line in lines)


# --- the report's remaining behaviour: a killed session, the warnings, the server's record ----


REPORT_PATH = Path(__file__).resolve().parents[1] / "claude_code" / "report.py"


def test_a_killed_session_is_counted_and_priced_from_its_message_tokens(tmp_path: Path) -> None:
    """Four finished sessions give Claude Code's fitted per-token rates (a diagnostic, and the
    base of Claude Code's estimate for the killed session); a fifth session with no `result`
    (killed at its lease) is counted, its message tokens are priced with the price table (not the
    fitted rates) and the row says `est`."""
    rates = (3e-6, 3.75e-6, 0.3e-6, 15e-6)  # input, cache write, cache read, output
    model = "claude-haiku-5-5"
    usages = [
        (1000, 200, 5000, 50),
        (2000, 100, 8000, 80),
        (1500, 400, 3000, 120),
        (800, 50, 9000, 30),
    ]
    events: list[dict[str, Any]] = []
    finished_cost = 0.0
    for index, usage in enumerate(usages, start=1):
        cost = sum(tokens * rate for tokens, rate in zip(usage, rates, strict=True))
        finished_cost += cost
        events += [
            init(),
            call(f"f{index}", inp=usage[0], w1=usage[1], read=usage[2], out=2, model=None),
            {
                "type": "result",
                "subtype": "success",
                "num_turns": 1,
                "total_cost_usd": cost,
                "result": "",
                "modelUsage": {
                    model: {
                        "inputTokens": usage[0],
                        "cacheCreationInputTokens": usage[1],
                        "cacheReadInputTokens": usage[2],
                        "outputTokens": usage[3],
                        "costUSD": cost,
                    }
                },
            },
        ]
    # the killed session: its message has 1000 input and 40 output tokens, then no result
    events += [init(), msg("k1", goto("gk"), input_tokens=1000, output_tokens=40)]
    events += [your_turn(143)]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": events})
    agent = report.load(run / "ab-1.jsonl")
    fitted_est = 1000 * rates[0] + 40 * rates[3]
    table_est = (1000 * 0.10 + 40 * 0.50) / 1e6
    lines = report_lines(run)

    assert agent.sessions == 5
    assert agent.unfinished == ["k1"]
    assert agent.hook_failures == 1  # the hook the waiter killed at its lease
    assert any(
        line.startswith(
            "Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): "
            "input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M."
        )
        for line in lines
    )
    priced = report.price_agent(agent, report.fit_rates([agent], model), model)
    finished_table = sum(
        price_of({"inp": u[0], "w1": u[1], "read": u[2], "out": u[3]}, LOW) for u in usages
    )
    assert priced.usd == pytest.approx(finished_table + table_est)
    assert priced.claude_code_usd == pytest.approx(finished_cost + fitted_est)
    assert priced.estimated
    assert priced.sources == {"price_table": 4, "estimate": 1}
    row = next(line for line in lines if line.startswith("| ab-1 | 5 |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert cells[7].endswith(" est")
    assert cells[8] == f"{finished_cost + fitted_est:.3f}"


def test_the_report_runs_from_the_command_line_with_the_standard_library(tmp_path: Path) -> None:
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="session"),
                   {"ab-1.jsonl": ab1_session()})  # fmt: skip
    done = subprocess.run(  # noqa: S603 - the module under test, with fixed arguments
        [sys.executable, "-I", str(REPORT_PATH), str(run)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("# Claude Code pilot: run\n")
    assert SESSION_AB1_ROW in done.stdout.splitlines()


def test_an_unknown_mode_is_named_not_guessed(tmp_path: Path) -> None:
    run = make_run(
        tmp_path,
        make_meta(ab=1, solo=0, ab_mode="bogus-mode"),
        {"ab-1.jsonl": ab1_session()},
    )
    lines = report_lines(run)

    assert any(
        line.startswith(
            "AgentBoard mode `bogus-mode` (unknown mode, not one of session, waiter-llm)."
        )
        for line in lines
    )
    header = next(line for line in lines if line.startswith("| agent | sessions"))
    assert "| wrong readings |" in header  # the session label: not a waiter mode


def test_an_agent_without_a_log_is_reported_at_the_top(tmp_path: Path) -> None:
    run = make_run(tmp_path, make_meta(ab=2, solo=0, ab_mode="session"),
                   {"ab-1.jsonl": ab1_session()})  # fmt: skip
    lines = report_lines(run)

    warning = next(line for line in lines if line.startswith("> WARNING: 1 of 2"))
    assert "(ab-2)" in warning
    assert lines.index(warning) < lines.index("## Per agent")


def history_item(
    display_name: str,
    observed: str,
    price: str | None,
    in_stock: bool,
    decided: str | None = None,
    corroborated: str | None = None,
    state: str | None = None,
) -> dict[str, Any]:
    """One StatusOut as the server returns it (only the fields the report reads)."""
    minor = None if price is None else round(float(price) * 100)
    return {
        "observed_at": observed,
        "price": price,
        "price_minor": minor,
        "in_stock": in_stock,
        "publisher": {"display_name": display_name},
        "consensus": {"decided_by": decided, "state": state},
        "corroborated_by": corroborated,
    }


def test_the_servers_record_is_scored_by_arm_and_split_by_decision_source(tmp_path: Path) -> None:
    history = {
        "queue_id": "q1",
        "items": [
            history_item("ab-1", iso(10), "89.99", True, decided="quorum",
                         state="corroborated"),  # correct
            history_item("ab-2", iso(250), "89.99", True, decided="attestation",
                         corroborated="s-1", state="corroborated"),  # the decoy: wrong
            history_item("ab-1", iso(20), None, True),  # no price, no state: unknown, not scored
            history_item("solo-1", iso(480), "64.99", True,
                         state="no_validators"),  # correct; not decided
        ],
    }  # fmt: skip
    run = make_run(tmp_path, make_meta(ab=2, solo=1, ab_mode="waiter-llm"),
                   {"ab-1.jsonl": ab1_session(), "ab-2.jsonl": ab2_session(),
                    "solo-1.jsonl": solo_checks()})  # fmt: skip
    (run / "status-history.json").write_text(json.dumps(history))
    lines = report_lines(run)

    assert "## Published statuses (the server's record)" in lines
    assert "| AgentBoard | 3 | 1 | 33% | 1 | 1 | 0 | 1 | 1 | 1 |" in lines
    assert "| independent | 1 | 0 | 0% | 0 | 0 | 0 | 1 | 0 | 0 |" in lines
    # the consensus states: the undecided status above is broken down by its state
    state_header = (
        "| publisher arm | corroborated | pending | debated | rejected | expired | no_validators "
        "| unknown |"
    )
    assert state_header in lines
    assert "| AgentBoard | 2 | 0 | 0 | 0 | 0 | 0 | 1 |" in lines
    assert "| independent | 0 | 0 | 0 | 0 | 0 | 1 | 0 |" in lines


def test_a_pilot_run_without_the_record_says_so(tmp_path: Path) -> None:
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"),
                   {"ab-1.jsonl": ab1_session()})  # fmt: skip
    lines = report_lines(run)

    assert any(line.startswith("> WARNING: no `status-history.json`") for line in lines)
    assert "## Published statuses (the server's record)" not in lines


def test_a_run_from_before_the_record_is_not_flagged(tmp_path: Path) -> None:
    # no `ab_mode` in meta.json: the session baseline's meta, which predates the file
    run = make_run(tmp_path, make_meta(ab=1, solo=0), {"ab-1.jsonl": ab1_session()})
    assert not any("status-history" in line for line in report_lines(run))


def test_an_unreadable_servers_record_is_a_warning(tmp_path: Path) -> None:
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"),
                   {"ab-1.jsonl": ab1_session()})  # fmt: skip
    (run / "status-history.json").write_text("{not json")
    lines = report_lines(run)

    assert any(
        line.startswith("> WARNING: `status-history.json` is not readable") for line in lines
    )
    assert "## Published statuses (the server's record)" not in lines


def test_a_goal_met_with_no_price_still_sets_the_first_goal(tmp_path: Path) -> None:
    no_price = [
        init(),
        msg("m1", goto("t1")),
        result(0.01, f"CHECK 64.99 Y MET {iso(480)}\nGOAL_MET aurora-kettle - {iso(480)}"),
    ]
    run = make_run(tmp_path, make_meta(ab=0, solo=1), {"solo-1.jsonl": no_price})
    agent = report.load(run / "solo-1.jsonl")

    assert report.first_goal(agent) == float(BASE_META_T0 + 480)
    assert any(line.startswith("| solo-1 |") and line.endswith("| t+480 s |")
               for line in report_lines(run))  # fmt: skip


BASE_META_T0 = int(datetime(2026, 10, 14, 1, 0, 0, tzinfo=UTC).timestamp())


def test_waiter_errors_and_exits_are_shown_and_the_waiter_mode_label_is_used(
    tmp_path: Path,
) -> None:
    events = [
        waiter("error", text="http 401 unauthorized"),
        waiter("exit", text="until-epoch reached"),
    ]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": events})
    lines = report_lines(run)

    assert "| ab-1 | 0 | 0 | 0 | 0 | 1 | 1 | 0 | 0 |" in lines
    header = next(line for line in lines if line.startswith("| agent | sessions"))
    assert "| wrong readings (model) |" in header


def bash_tool(tool_id: str, command: str) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_id, "name": "Bash", "input": {"command": command}}


def test_call_totals_count_each_kind_per_arm_and_write_the_json(tmp_path: Path) -> None:
    """One agent with four model calls: a `date` and a ToolSearch (other), a goto and a text
    (browser), and one publish (MCP)."""
    events = [
        init(),
        msg("m1", bash_tool("t1", "date -u +%Y-%m-%dT%H:%M:%SZ")),
        msg("m2", {"type": "tool_use", "id": "t2", "name": "ToolSearch", "input": {"query": "x"}}),
        msg("m3", goto("t3")),
        msg("m4", bash_tool("t4", f"{BROWSE} text"), publish("t5", "89.99", "Y", iso(3))),
        tool_result("t5"),
        result(0.01, ""),
    ]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="session"), {"ab-1.jsonl": events})
    lines = report_lines(run)

    assert "## Call totals" in lines
    assert "| AgentBoard | 1 | 4 | 5 | 1 | 2 | 2 | 4.0 | 5.0 | 1.0 | 2.0 |" in lines
    totals_file = tmp_path / "call-totals.json"
    done = subprocess.run(  # noqa: S603 - the module under test, with fixed arguments
        [sys.executable, "-I", str(REPORT_PATH), str(run), "--call-totals", str(totals_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    written = json.loads(totals_file.read_text())
    assert written["arms"]["AgentBoard"]["agents"] == 1
    assert written["arms"]["AgentBoard"]["totals"] == {
        "model_calls": 4,
        "tool_calls": 5,
        "mcp_tool_calls": 1,
        "browser_calls": 2,
        "other_tool_calls": 2,
    }
    assert written["arms"]["AgentBoard"]["per_agent"]["tool_calls"] == 5.0


def test_an_old_waiter_gate_run_loads_and_its_gate_lines_are_ignored(tmp_path: Path) -> None:
    """A run from before the gate was removed: meta says `waiter-gate`, and the log has gate lines.
    It must load without error, name the mode as unknown, and count nothing from the gate."""
    old_gate_lines: list[dict[str, Any]] = [
        {"type": "gate", "queue_id": "q1", "decision": "llm", "reason": "no_latest", "ts": iso(3)},
        {"type": "gate", "queue_id": "q1", "decision": "republish", "reason": "unchanged",
         "ts": iso(33), "price": "89.99", "in_stock": True},
    ]  # fmt: skip
    events = [
        *old_gate_lines,
        init(),
        msg("m1", goto("t1")),
        result(0.01, ""),
        your_turn(0),
    ]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-gate"), {"ab-1.jsonl": events})
    lines = report_lines(run)
    agent = report.load(run / "ab-1.jsonl")

    assert any(
        line.startswith(
            "AgentBoard mode `waiter-gate` (unknown mode, not one of session, waiter-llm)."
        )
        for line in lines
    )
    assert agent.wakes == 1  # the your_turn line only; the gate lines are not waiter lines
    assert agent.store_visits == 1  # the session's own goto; the gate lines add no visit
    assert not any("Gate" in line for line in lines)


def test_a_message_id_repeated_across_stream_events_is_one_model_call(tmp_path: Path) -> None:
    """stream-json repeats a message per content block: the same id twice is one model call, with
    the two tool uses both counted as tool calls."""
    events = [
        init(),
        msg("m1", goto("t1")),
        msg("m1", publish("t2", "89.99", "Y", iso(3))),
        tool_result("t2"),
        result(0.01, ""),
    ]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": events})
    agent = report.load(run / "ab-1.jsonl")
    totals = report.call_totals([agent])

    assert len(agent.messages) == 1
    assert totals["AgentBoard"]["model_calls"] == 1
    assert totals["AgentBoard"]["tool_calls"] == 2
    assert totals["AgentBoard"]["mcp_tool_calls"] == 1
    assert totals["AgentBoard"]["browser_calls"] == 1


def poll(kind: str = "wait") -> dict[str, Any]:
    return waiter("poll", text=kind)


def test_waiter_polls_are_counted_per_agent_and_arm_apart_from_the_calls(tmp_path: Path) -> None:
    ab1 = [poll("state"), poll(), your_turn(), init(), msg("m1", goto("t1")), result(0.01, ""),
           poll(), poll()]  # fmt: skip
    ab2 = [poll("state"), poll()]
    run = make_run(
        tmp_path, make_meta(ab=2, solo=1, ab_mode="waiter-llm"),
        {"ab-1.jsonl": ab1, "ab-2.jsonl": ab2, "solo-1.jsonl": solo_checks()},
    )  # fmt: skip
    lines = report_lines(run)

    assert "| ab-1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 4 |" in lines
    assert "| ab-2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |" in lines
    assert "- **Waiter, all agents:** 1 turns started, 0 skipped for the lease, 6 polls." in lines
    assert any(line.startswith("Waiter polls (HTTP requests") and "AgentBoard 6" in line
               for line in lines)  # fmt: skip
    agents = report.load_agents(run)
    totals = report.call_totals(agents)
    assert totals["AgentBoard"]["model_calls"] == 1  # a poll is not a model call
    assert totals["AgentBoard"]["tool_calls"] == 1
    assert totals["AgentBoard"]["mcp_tool_calls"] == 0
    assert totals["AgentBoard"]["waiter_polls"] == 6
    written = report.call_totals_json(totals, agents)["arms"]["AgentBoard"]
    assert written["waiter_polls"] == 6
    assert written["waiter_polls_per_agent"] == {"ab-1": 4, "ab-2": 2}
    assert "waiter_polls" not in written["totals"]


def test_metrics_json_has_the_chart_numbers_per_arm(tmp_path: Path) -> None:
    ab1 = [poll("state"), poll(), your_turn(), *ab1_session()]
    run = make_run(
        tmp_path, {**make_meta(ab=1, solo=1, ab_mode="waiter-llm"), "ab_tool_preload": True},
        {"ab-1.jsonl": ab1, "solo-1.jsonl": solo_checks()},
    )  # fmt: skip
    out = tmp_path / "metrics.json"
    done = subprocess.run(  # noqa: S603 - the module under test, with fixed arguments
        [sys.executable, "-I", str(REPORT_PATH), str(run), "--metrics", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    data = json.loads(out.read_text())
    agents = report.load_agents(run)
    totals = report.call_totals(agents)

    assert data["ab_mode"] == "waiter-llm"
    assert data["ab_tool_preload"] is True
    assert set(data["arms"]) == {"AgentBoard", "independent"}
    ab = data["arms"]["AgentBoard"]
    assert ab["agents"] == 1
    assert ab["waiter_polls"] == 2
    assert ab["waiter_polls_per_agent"] == {"ab-1": 2}
    assert ab["model_calls"] == totals["AgentBoard"]["model_calls"]
    assert ab["tool_calls"] == totals["AgentBoard"]["tool_calls"]
    assert ab["mcp_calls"] == totals["AgentBoard"]["mcp_tool_calls"]
    assert ab["browser_calls"] == totals["AgentBoard"]["browser_calls"]
    assert ab["toolsearch_calls"] == 0
    assert ab["sessions"] == agents[0].sessions
    assert ab["store_visits"] == agents[0].store_visits
    assert ab["cost_usd_total"] == sum(ab["cost_usd_per_agent"].values())
    assert ab["cost_usd_per_agent"]["ab-1"] > 0
    assert ab["wrong_readings"] == 0
    assert ab["wrong_published_statuses"] is None  # no status-history.json in this run
    assert data["arms"]["independent"]["waiter_polls"] == 0
    for arm in data["arms"].values():
        assert {"median_detection_delay_s", "agents_detected"} <= set(arm)


def test_metrics_count_toolsearch_wrong_statuses_and_detection(tmp_path: Path) -> None:
    ab1 = [
        init(),
        msg("m1", {"type": "tool_use", "id": "t1", "name": "ToolSearch", "input": {"query": "x"}}),
        result(0.01, ""),
    ]
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": ab1})
    (run / "status-history.json").write_text(json.dumps({"items": []}))
    data = report.metrics(run)["arms"]["AgentBoard"]

    assert data["toolsearch_calls"] == 1
    assert data["wrong_published_statuses"] == 0
    assert data["median_detection_delay_s"] is None
    assert data["agents_detected"] == 0


def test_metrics_carry_wake_counts_and_the_estimate_flags(tmp_path: Path) -> None:
    """A killed turn session is an unfinished session: its cost is fitted, so the arm says so."""
    events = [
        your_turn(0, "verification"), your_turn(143), waiter("error", text="boom"),
        waiter("warning", text="lease_too_short 3"),
        init(), msg("k1", goto("g1"), input_tokens=1000, output_tokens=40),
    ]  # fmt: skip
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": events})
    arm = report.metrics(run)["arms"]["AgentBoard"]

    assert arm["wakes"] == 2
    assert arm["verification_wakes"] == 1
    assert arm["hook_failures"] == 1
    assert arm["skipped_turns"] == 1
    assert arm["waiter_errors"] == 1
    assert arm["unfinished_sessions"] == 1
    assert arm["cost_estimated"] is True
    assert arm["rates_fitted"] is False  # one session is too few to fit: the estimate is 0
    assert arm["side_cost_usd"] == 0


def test_metrics_with_a_record_wrong_statuses_detection_and_a_solo_only_run(tmp_path: Path) -> None:
    run = make_run(tmp_path, make_meta(ab=1, solo=1), {"solo-1.jsonl": solo_checks()})
    items = [
        history_item("ab-1", iso(100), "89.99", True),
        history_item("ab-1", iso(100), "64.99", True),  # wrong: the store shows 89.99 at +100
        history_item("solo-1", iso(100), "89.99", True),
    ]
    (run / "status-history.json").write_text(json.dumps({"items": items}))
    data = report.metrics(run)["arms"]

    # the AgentBoard arm has no agent log, yet its record statuses are reported
    assert data["AgentBoard"]["agents"] == 0
    assert data["AgentBoard"]["wrong_published_statuses"] == 1
    assert data["independent"]["wrong_published_statuses"] == 0
    assert data["independent"]["agents_detected"] == 1
    assert data["independent"]["median_detection_delay_s"] == 0
    assert data["independent"]["wrong_readings"] == 0


def test_both_output_flags_work_together_as_the_pilot_passes_them(tmp_path: Path) -> None:
    run = make_run(
        tmp_path, make_meta(ab=1, solo=0, ab_mode="waiter-llm"), {"ab-1.jsonl": [poll()]}
    )
    totals_file, metrics_file = tmp_path / "ct.json", tmp_path / "m.json"
    done = subprocess.run(  # noqa: S603 - the module under test, with fixed arguments
        [sys.executable, "-I", str(REPORT_PATH), str(run), "--call-totals", str(totals_file),
         "--metrics", str(metrics_file)],
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert json.loads(totals_file.read_text())["arms"]["AgentBoard"]["waiter_polls"] == 1
    assert json.loads(metrics_file.read_text())["arms"]["AgentBoard"]["waiter_polls"] == 1


# --- price table --------------------------------------------------------------------------------

MODEL = "claude-haiku-5-5"
LOW = {"input": 0.10, "output": 0.50, "w5": 0.125, "w1": 0.20, "read": 0.01}  # USD per MTok
HIGH = {"input": 0.50, "output": 2.50, "w5": 0.625, "w1": 1.00, "read": 0.05}  # prompts > 100K


def call(
    message_id: str, *, inp: int = 0, w5: int = 0, w1: int = 0, read: int = 0, out: int = 0,
    model: str | None = MODEL, split: bool = True,
) -> dict[str, Any]:  # fmt: skip
    """An assistant line with a full per-call usage (the 5-minute / 1-hour split of the writes)."""
    usage: dict[str, Any] = {
        "input_tokens": inp,
        "output_tokens": out,
        "cache_creation_input_tokens": w5 + w1,
        "cache_read_input_tokens": read,
    }
    if split:
        usage["cache_creation"] = {
            "ephemeral_5m_input_tokens": w5,
            "ephemeral_1h_input_tokens": w1,
        }
    message: dict[str, Any] = {"id": message_id, "content": [], "usage": usage}
    if model is not None:
        message["model"] = model
    return {"type": "assistant", "message": message}


def finished(cost: float, usage: dict[str, Any]) -> dict[str, Any]:
    return {**result(cost), "modelUsage": usage}


def price_of(tokens: dict[str, int], rates: dict[str, float]) -> float:
    return (
        tokens.get("inp", 0) * rates["input"]
        + tokens.get("w5", 0) * rates["w5"]
        + tokens.get("w1", 0) * rates["w1"]
        + tokens.get("read", 0) * rates["read"]
        + tokens.get("out", 0) * rates["output"]
    ) / 1e6


def one_agent(tmp_path: Path, events: list[dict[str, Any]]) -> Any:
    run = make_run(tmp_path, make_meta(ab=1, solo=0, ab_mode="session"), {"ab-1.jsonl": events})
    return report.load_agents(run)[0], run


def test_both_price_tiers_and_the_5m_and_1h_writes_are_priced_per_call(tmp_path: Path) -> None:
    """Call a is a 50K prompt (low tier); call b is 110K (high tier). The session's output total
    comes from `modelUsage` (Claude Code's per-call output_tokens are partials), shared equally."""
    a = {"inp": 1000, "w5": 5000, "w1": 40000, "read": 4000}  # prompt 50,000
    b = {"inp": 2000, "w5": 10000, "w1": 20000, "read": 78000}  # prompt 110,000
    events = [
        init(),
        call("a", inp=1000, w5=5000, w1=40000, read=4000, out=2),
        call("b", inp=2000, w5=10000, w1=20000, read=78000, out=2),
        finished(99.0, {MODEL: {"outputTokens": 3000, "costUSD": 99.0}}),
    ]
    agent, _ = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, MODEL)

    expected = price_of({**a, "out": 1500}, LOW) + price_of({**b, "out": 1500}, HIGH)
    assert priced.usd == pytest.approx(expected)
    assert priced.claude_code_usd == 99.0  # Claude Code's figure is kept apart, untouched
    assert priced.sources == {"price_table": 1}
    assert priced.tokens["cache_write_5m"] == 15000
    assert priced.tokens["cache_write_1h"] == 60000
    assert priced.tokens["output"] == 3000
    assert priced.by_type["cache_write_5m"] == pytest.approx((5000 * 0.125 + 10000 * 0.625) / 1e6)
    assert priced.by_type["cache_write_1h"] == pytest.approx((40000 * 0.20 + 20000 * 1.00) / 1e6)
    assert sum(priced.by_type.values()) == pytest.approx(priced.usd)
    assert priced.suffix == ""


def test_a_prompt_of_exactly_100k_tokens_is_the_low_tier(tmp_path: Path) -> None:
    events = [init(), call("a", inp=50000, read=50000, out=0), finished(0.0, {MODEL: {}})]
    agent, _ = one_agent(tmp_path, events)

    assert report.price_agent(agent, None, MODEL).usd == pytest.approx(
        price_of({"inp": 50000, "read": 50000}, LOW)
    )


def test_one_api_call_on_several_stream_lines_is_priced_once(tmp_path: Path) -> None:
    events = [
        init(),
        call("a", inp=1000, w1=2000, out=2),
        call("a", inp=1000, w1=2000, out=2),  # the same message id on the next content block
        finished(1.0, {MODEL: {"outputTokens": 40, "costUSD": 1.0}}),
    ]
    agent, _ = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, MODEL)

    assert len(agent.messages) == 1
    assert priced.usd == pytest.approx(price_of({"inp": 1000, "w1": 2000, "out": 40}, LOW))


def test_without_a_per_call_split_the_model_usage_totals_are_priced_with_1h_writes(
    tmp_path: Path,
) -> None:
    events = [
        init(),
        call("a", inp=10, w1=3000, split=False),  # writes, but no usage.cache_creation
        finished(
            5.0,
            {MODEL: {"inputTokens": 100, "cacheCreationInputTokens": 3000,
                     "cacheReadInputTokens": 9000, "outputTokens": 70, "costUSD": 5.0}},
        ),
    ]  # fmt: skip
    agent, run = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, MODEL)

    assert priced.usd == pytest.approx(
        price_of({"inp": 100, "w1": 3000, "read": 9000, "out": 70}, LOW)
    )
    assert priced.sources == {"modelusage_1h_assumed": 1}
    assert priced.suffix == " 1h"
    assert priced.tokens["cache_write_5m"] == 0
    metrics = report.metrics(run)["arms"]["AgentBoard"]
    assert metrics["priced_from"] == {"modelusage_1h_assumed": 1}


def test_a_model_without_a_price_entry_takes_claude_codes_figure_and_is_flagged(
    tmp_path: Path,
) -> None:
    events = [
        init(),
        call("a", inp=1000, out=10, model="claude-other-9"),
        finished(0.5, {"claude-other-9": {"outputTokens": 10, "costUSD": 0.5}}),
    ]
    agent, run = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, "claude-other-9")
    lines = report_lines(run)
    arm = report.metrics(run)["arms"]["AgentBoard"]

    assert priced.usd == 0.5
    assert priced.sources == {"claude_code": 1}
    assert priced.suffix == " cc"
    assert any("no price-table entry for `claude-other-9`" in line for line in lines)
    assert arm["priced_from"] == {"claude_code": 1}
    assert arm["unpriced_models"] == ["claude-other-9"]
    assert arm["cost_usd_total"] == 0.5


def test_side_calls_stay_in_the_cost_and_are_shown_apart(tmp_path: Path) -> None:
    events = [
        init(),
        call("a", inp=1000, out=2),
        finished(
            0.2,
            {
                MODEL: {"outputTokens": 10, "costUSD": 0.1},
                "claude-sonnet-x": {
                    "outputTokens": 5,
                    "costUSD": 0.1,
                },  # a title or classifier call
            },
        ),
    ]
    agent, _ = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, MODEL)

    assert priced.side_usd == pytest.approx(0.1)
    assert priced.usd == pytest.approx(price_of({"inp": 1000, "out": 10}, LOW) + 0.1)
    assert priced.claude_code_usd == 0.2


def test_metrics_and_call_totals_carry_the_cost_fields(tmp_path: Path) -> None:
    events = [
        init(),
        call("a", inp=1000, w1=40000, read=4000, out=2),
        finished(3.0, {MODEL: {"outputTokens": 100, "costUSD": 3.0}}),
    ]
    _, run = one_agent(tmp_path, events)
    arm = report.metrics(run)["arms"]["AgentBoard"]
    agents = report.load_agents(run)
    totals = report.call_totals_json(report.call_totals(agents), agents, MODEL)["arms"][
        "AgentBoard"
    ]
    expected = price_of({"inp": 1000, "w1": 40000, "read": 4000, "out": 100}, LOW)

    for data in (arm, totals):
        assert data["cost_usd_total"] == pytest.approx(expected)
        assert data["claude_code_cost_usd_total"] == 3.0
        assert data["priced_from"] == {"price_table": 1}
        assert data["tokens"] == {
            "input": 1000, "cache_write_5m": 0, "cache_write_1h": 40000,
            "cache_read": 4000, "output": 100,
        }  # fmt: skip
        assert data["cost_by_token_type_usd"]["cache_write_1h"] == pytest.approx(40000 * 0.2 / 1e6)
        assert sum(data["cost_by_token_type_usd"].values()) == pytest.approx(expected)
    assert arm["claude_code_cost_usd_per_agent"] == {"ab-1": 3.0}
    assert "Claude Code estimate" in "\n".join(report_lines(run))


def test_a_sonnet_main_run_prices_haiku_calls_as_side_cost(tmp_path: Path) -> None:
    """The main model is the run's, not a Haiku prefix: Haiku 5.5 calls in `modelUsage` of a
    Sonnet run are side calls (priced from the table, shown apart); Sonnet has no table entry."""
    events = [
        init(),
        call("a", inp=1000, out=2, model="claude-sonnet-x"),
        finished(
            1.0,
            {
                "claude-sonnet-x": {"inputTokens": 1000, "outputTokens": 10, "costUSD": 0.9},
                MODEL: {"inputTokens": 5000, "outputTokens": 100, "costUSD": 0.1},
            },
        ),
    ]
    agent, _ = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, "claude-sonnet-x")

    side = price_of({"inp": 5000, "w1": 0, "out": 100}, LOW)
    assert priced.side_usd == pytest.approx(side)
    assert priced.usd == pytest.approx(0.9 + side)
    assert priced.sources == {"claude_code": 1}  # only the main model notes a source
    assert priced.unpriced_models == {"claude-sonnet-x"}


def test_main_model_tokens_that_no_message_carries_are_priced_as_a_flagged_side_call(
    tmp_path: Path,
) -> None:
    events = [
        init(),
        call("a", inp=1000, w1=2000, read=3000, out=2),
        finished(
            1.0,
            {
                MODEL: {
                    "inputTokens": 1500, "cacheCreationInputTokens": 2400,
                    "cacheReadInputTokens": 3000, "outputTokens": 50, "costUSD": 1.0,
                }
            },
        ),
    ]  # fmt: skip
    agent, _ = one_agent(tmp_path, events)
    priced = report.price_agent(agent, None, MODEL)

    remainder = price_of({"inp": 500, "w1": 400}, LOW)
    assert priced.side_usd == pytest.approx(remainder)
    assert priced.usd == pytest.approx(
        price_of({"inp": 1000, "w1": 2000, "read": 3000, "out": 50}, LOW) + remainder
    )
    assert priced.sources == {"price_table": 1, "side_remainder": 1}
    assert priced.tokens["input"] == 1500
