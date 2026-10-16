# ruff: noqa: PLR2004  # the expected numbers are worked out by hand in each fixture
"""`claude_code/compare.py`: boundary classification, ratios and charts, on synthetic runs."""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


def _load() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "claude_code" / "compare.py"
    spec = importlib.util.spec_from_file_location("claude_code_compare", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["claude_code_compare"] = module
    spec.loader.exec_module(module)
    return module


compare = _load()

T0 = 1_000_000.0  # t0 of the fixture; the decoy (59.99, out of stock) appears at +180
CHANGE = T0 + 180
DECOY = (5999, False)
INITIAL = (8999, True)
META = {
    "t0": T0,
    "initial_price_minor": 8999,
    "initial_stock": 12,
    "target_minor": 6999,
    "schedule": [{"at_seconds": 180, "price_minor": 5999, "stock_count": 0}],
}


def stamp(offset: float) -> str:
    return datetime.fromtimestamp(T0 + offset, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def state_at(when: float) -> tuple[int, bool]:
    return DECOY if when >= CHANGE else INITIAL


def test_classify_needs_a_stamp_just_before_the_change_and_the_post_change_state() -> None:
    decoy = (5999, False)
    # stamped 2 s and 4.9 s before the change and showing the post-change state: boundary
    ok = [(CHANGE - 2.0, *decoy), (CHANGE - 4.9, *decoy)]
    assert compare.classify(ok, [CHANGE], state_at) == (0, 2)
    # 5.1 s before, or after the change, or at it: wrong (the stamp must be before the change)
    far = [(CHANGE - 5.1, *decoy), (CHANGE + 3.0, *decoy), (CHANGE, *decoy)]
    assert compare.classify(far, [CHANGE], state_at) == (3, 0)
    # near the change but not the state after it (a stale 89.99, or a made-up 64.99): wrong
    other = [(CHANGE - 2.0, 8999, True), (CHANGE - 2.0, 6499, True)]
    assert compare.classify(other, [CHANGE], state_at) == (2, 0)
    assert compare.classify([], [CHANGE], state_at) == (0, 0)
    assert compare.classify(ok, [], state_at) == (2, 0)


def test_ratio_guards_a_zero_denominator() -> None:
    assert compare.ratio(3, 4) == 0.75
    assert compare.ratio(3, 0) is None


def arm(n: int, cost: float, calls: int, tools: int, per_agent: dict[str, float]) -> dict[str, Any]:
    return {
        "agents": n,
        "cost_usd_total": cost,
        "claude_code_cost_usd_total": cost * 24,  # Claude Code's own figure, kept for reference
        "cost_by_token_type_usd": {
            "input": cost * 0.1,
            "cache_write_5m": 0.0,
            "cache_write_1h": cost * 0.5,
            "cache_read": cost * 0.3,
            "output": cost * 0.1,
        },  # fmt: skip
        "cost_usd_per_agent": per_agent,
        "model_calls": calls,
        "tool_calls": tools,
        "mcp_calls": 0,
        "browser_calls": 0,
        "toolsearch_calls": 0,
        "waiter_polls": 3,
        "store_visits": 1,
        "sessions": 1,
        "median_detection_delay_s": 10.0,
        "agents_detected": n,
        "wrong_readings": 2,
    }


def make_run(
    series: Path,
    n: int,
    *,
    ab_cost: float = 2.0,
    solo_cost: float = 10.0,
    status_at: float | None = None,
    solo_calls: int = 240,
    drop_arm: str | None = None,
) -> Path:
    """A run folder with a 59.99 decoy at +180; one AgentBoard status at `status_at` (89.99)."""
    run = series / f"run-{n}v{n}"
    run.mkdir(parents=True)
    ab_agents = {f"ab-{i}": ab_cost / n for i in range(1, n + 1)}
    solo_agents = {f"solo-{i}": solo_cost / n for i in range(1, n + 1)}
    arms = {
        "AgentBoard": arm(n, ab_cost, 60, 56, ab_agents),
        "independent": arm(n, solo_cost, solo_calls, 200, solo_agents),
    }
    if drop_arm:
        del arms[drop_arm]
    (run / "metrics.json").write_text(json.dumps({"arms": arms}))
    (run / "meta.json").write_text(json.dumps(META))
    ts = datetime.fromtimestamp(CHANGE, UTC).isoformat()
    (run / "changes.jsonl").write_text(json.dumps({"ts": ts, "source": "schedule"}) + "\n")
    items = []
    if status_at is not None:
        items.append(
            {
                "observed_at": stamp(status_at),
                "price_minor": 8999,
                "in_stock": True,
                "publisher": {"display_name": "ab-1"},
            }
        )
    (run / "status-history.json").write_text(json.dumps({"items": items}))
    return run


def test_status_after_the_change_is_wrong_and_before_it_is_boundary(tmp_path: Path) -> None:
    # observed 3 s AFTER the change and still 89.99: wrong. (The old rule counted it boundary.)
    make_run(tmp_path, 5, status_at=183)
    # observed 2 s before the change reading 89.99: correct then, not wrong at all
    make_run(tmp_path, 10, status_at=178)
    rows = compare.collect(tmp_path)
    by = {(r["config"], r["arm"]): r for r in rows}
    ab5 = by[("5v5", "AgentBoard")]
    assert (ab5["wrong_statuses"], ab5["boundary_statuses"]) == (1, 0)
    ab10 = by[("10v10", "AgentBoard")]
    assert (ab10["wrong_statuses"], ab10["boundary_statuses"]) == (0, 0)
    assert ab10["cost_per_agent_usd"] == 0.2


def test_ratios(tmp_path: Path) -> None:
    make_run(tmp_path, 5, ab_cost=2.0, solo_cost=5.0)
    make_run(tmp_path, 10, ab_cost=2.0, solo_cost=10.0, solo_calls=0)
    dr = compare.derived(compare.collect(tmp_path))
    assert [d["config"] for d in dr] == ["5v5", "10v10"]
    assert dr[0]["cost_ratio_ab_over_indep"] == 0.4
    assert abs(dr[0]["cost_savings_pct"] - 60.0) < 1e-9
    assert abs(dr[0]["model_calls_ratio"] - 0.25) < 1e-9
    assert dr[1]["cost_ratio_ab_over_indep"] == 0.2
    assert dr[1]["model_calls_ratio"] is None  # zero independent model calls: no ratio, no crash


def write_solo_log(folder: Path, name: str, checks: list[tuple[float, str, str]]) -> None:
    """A stream-json log with one session per CHECK line: (offset s, price text, in stock Y/N)."""
    lines: list[str] = []
    for offset, price, stock in checks:
        lines.append(json.dumps({"type": "system", "subtype": "init"}))
        text = f"CHECK {price} {stock} NOT_MET {stamp(offset)}"
        lines.append(json.dumps({"type": "result", "subtype": "success", "result": text}))
    (folder / f"{name}.jsonl").write_text("\n".join(lines) + "\n")


def test_readings_are_classified_from_the_run_folder(tmp_path: Path) -> None:
    run = make_run(tmp_path / "series", 5)
    logs = tmp_path / "logs"
    logs.mkdir()
    write_solo_log(
        logs,
        "solo-1",
        [
            (100, "89.99", "Y"),  # right
            (178, "59.99", "N"),  # 2 s before the change, shows the post-change state: boundary
            (178, "64.99", "Y"),  # 2 s before the change, a state that never existed: wrong
            (120, "59.99", "N"),  # long before the change: wrong
        ],
    )
    (run / "RUN_FOLDER").write_text(str(logs))
    rows = compare.collect(tmp_path / "series")
    solo = next(r for r in rows if r["arm"] == "independent")
    assert solo["readings_classified"] is True
    assert (solo["wrong_readings"], solo["boundary_readings"]) == (2, 1)
    ab = next(r for r in rows if r["arm"] == "AgentBoard")
    assert (ab["wrong_readings"], ab["boundary_readings"]) == (0, 0)


def test_a_missing_run_folder_warns_and_marks_readings_not_classified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = make_run(tmp_path, 5)
    (run / "RUN_FOLDER").write_text(str(tmp_path / "gone"))
    rows = compare.collect(tmp_path)
    assert "RUN_FOLDER missing" in capsys.readouterr().err
    assert all(r["readings_classified"] is False for r in rows)
    assert all(r["wrong_readings"] == 2 and r["boundary_readings"] == 0 for r in rows)
    out = tmp_path / "metrics.md"
    compare.write_md(out, rows, compare.derived(rows))
    assert "not classified" in out.read_text()


def test_a_missing_arm_warns(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_run(tmp_path, 5, drop_arm="independent")
    rows = compare.collect(tmp_path)
    assert [r["arm"] for r in rows] == ["AgentBoard"]
    assert "no 'independent' arm" in capsys.readouterr().err


def test_early_stopped_agents_are_excluded_from_the_full_length_mean(tmp_path: Path) -> None:
    run = make_run(tmp_path, 5, solo_cost=5.0)
    metrics = json.loads((run / "metrics.json").read_text())
    metrics["arms"]["independent"]["cost_usd_per_agent"] = {
        "solo-1": 1.3, "solo-2": 1.3, "solo-3": 0.6, "solo-4": 1.3, "solo-5": 1.3,
    }  # fmt: skip
    (run / "metrics.json").write_text(json.dumps(metrics))
    head = "| agent | sessions | first GOAL_MET |\n| --- | --- | --- |\n"
    rows_md = "".join(
        f"| solo-{i} | 7 | {'-' if i in {3, 5} else 't+427 s'} |\n" for i in range(1, 6)
    )
    (run / "summary.md").write_text(head + rows_md)
    # solo-3 stopped on a GOAL_MET (prose); solo-5 has no goal either but never stopped
    (run / "events.log").write_text("solo-3: GOAL_MET, stopping\nsolo-1: GOAL_MET, stopping\n")
    assert compare.early_stopped(run) == ["solo-3"]
    solo = next(r for r in compare.collect(tmp_path) if r["arm"] == "independent")
    assert solo["early_stopped_agents"] == 1
    assert solo["full_length_agents"] == 4
    assert abs(solo["full_length_cost_per_agent_usd"] - 1.3) < 1e-9


def test_every_chart_is_written_and_is_valid_xml(tmp_path: Path) -> None:
    make_run(tmp_path, 5, status_at=100)
    make_run(tmp_path, 8, status_at=100)
    assert compare.main(["compare.py", str(tmp_path)]) == 0
    names = {
        "cost-total.svg", "cost-per-agent.svg", "model-calls.svg", "calls-per-agent.svg",
        "detection-delay.svg", "waiter-polls.svg", "store-visits.svg",
    }  # fmt: skip
    for name in names:
        root = ET.parse(tmp_path / "charts" / name).getroot()  # noqa: S314
        assert root.tag.endswith("svg")
    assert (tmp_path / "metrics.csv").exists()
    assert (tmp_path / "metrics.md").exists()


def test_the_store_visits_chart_plots_store_visits(tmp_path: Path) -> None:
    run = make_run(tmp_path, 8, status_at=100)
    metrics = json.loads((run / "metrics.json").read_text())
    metrics["arms"]["AgentBoard"]["store_visits"] = 14
    metrics["arms"]["independent"]["store_visits"] = 137
    for a in metrics["arms"].values():
        a["sessions"] = 999
    (run / "metrics.json").write_text(json.dumps(metrics))
    assert compare.main(["compare.py", str(tmp_path)]) == 0
    svg = (tmp_path / "charts" / "store-visits.svg").read_text()
    assert "Independent group, 8 agents in each group: 137 visits" in svg
    assert "999" not in svg


def test_nice_max_has_the_finer_steps() -> None:
    assert compare.nice_max(5.5) == 6
    assert compare.nice_max(7.0) == 7.5
    assert compare.nice_max(7.8) == 8
    assert compare.nice_max(0.9) == 1


def test_the_claude_code_estimate_is_a_reference_column_and_the_cost_is_the_primary(
    tmp_path: Path,
) -> None:
    make_run(tmp_path, 5, ab_cost=0.1, solo_cost=0.3)
    assert compare.main(["compare.py", str(tmp_path)]) == 0
    with (tmp_path / "metrics.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    solo = next(r for r in rows if r["group"] == "Independent")
    assert solo["agents_in_each_group"] == "5"
    assert float(solo["total_cost_usd"]) == 0.3
    assert float(solo["claude_codes_own_cost_estimate_usd"]) == 7.2
    assert float(solo["same_share_using_claude_codes_own_estimate_pct"]) == pytest.approx(
        100 / 3, abs=1e-2
    )
    assert float(solo["agentboard_cost_share_of_independent_pct"]) == pytest.approx(
        100 / 3, abs=1e-2
    )
    assert float(solo["cost_cache_write_1h_usd"]) == pytest.approx(0.15)
    md = (tmp_path / "metrics.md").read_text()
    assert "Claude Code's own cost estimate (USD, for reference)" in md
    assert "| Agents in each group | Group | Total cost (USD) | Cost per agent (USD) |" in md
    assert "AgentBoard cost as a share of independent cost (%)" in md
    assert "| 5 | 33.3% | 66.7% |" in md
    assert "## Cost by token type (USD, Haiku 5.5 list price" in md
    assert "| 5 | Independent | 0.0900 (30%) | 0.1500 (50%) | 0.0000 (0%) | 0.0300 (10%) |" in md


def test_the_cost_charts_say_the_unit_and_scale_to_the_small_costs(tmp_path: Path) -> None:
    make_run(tmp_path, 5, ab_cost=0.083, solo_cost=0.238)
    make_run(tmp_path, 8, ab_cost=0.076, solo_cost=0.417)
    assert compare.main(["compare.py", str(tmp_path)]) == 0
    for name, top in (("cost-total.svg", "0.5"), ("cost-per-agent.svg", "0.08")):
        svg = (tmp_path / "charts" / name).read_text()
        assert "USD, Haiku 5.5 list price" in svg
        assert f">{top}</text>" in svg
        assert "Agents in each group" in svg
        assert "AgentBoard group" in svg
    per_agent = (tmp_path / "charts" / "cost-per-agent.svg").read_text()
    assert "% of independent</text>" in per_agent
    assert "x</text>" not in per_agent
    assert "Black tick: independent agents that ran until they saw the goal" in per_agent
    assert "full 10 minutes" not in per_agent
    assert "ran 10 min" not in per_agent
    # the y axis ends just above the data, not at a dollar
