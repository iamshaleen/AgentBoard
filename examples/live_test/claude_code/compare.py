#!/usr/bin/env python3
# ruff: noqa: E501  # SVG markup lines are long strings; splitting them hurts readability
"""Compare the runs of the 2026-10-16 scaling smoke test: tables and SVG charts.

Input: the run folders `run-<N>v<N>/` of a series (`docs/live-test/runs/20261016-scaling/`), each
with `metrics.json`, `meta.json`, `changes.jsonl`, `status-history.json` and `RUN_FOLDER` (the path
of the full logs, read when it exists). Output, next to them: `metrics.csv`, `metrics.md` (one row
per config x arm) and `charts/*.svg`. Stdlib only; the charts are written by hand because the
repo's environments carry no plotting library.

Cost: `total_cost_usd` in the tables is the price-table figure of `report.py` (Haiku 5.5 list
price, per-call cache split and tiers); Claude Code's own estimate is a reference column only.

Wrong versus boundary: a reading or published status whose `observed_at` is within 5 s of a store
change (`changes.jsonl`, `source: schedule`) is a boundary reading, not a wrong one (the skills take
the date before they fetch the page; amendment to rule 3 of PREREG.md). Model readings come from
the agent logs in RUN_FOLDER; when that folder is gone they cannot be classified, and
`metrics.json`'s `wrong_readings` is counted as wrong (the strict side).

    python3 examples/live_test/claude_code/compare.py [SERIES_DIR]
"""

from __future__ import annotations

import csv
import importlib.util
import json
import math
import re
import statistics
import sys
from collections.abc import Callable
from html import escape
from pathlib import Path
from types import ModuleType
from typing import Any

DEFAULT_SERIES = Path("docs/live-test/runs/20261016-scaling")
BOUNDARY_SECONDS = 5.0
MIN_CELLS = 2
ARMS = ("AgentBoard", "independent")
ARM_CLASS = {"AgentBoard": "ab", "independent": "solo"}
#: How a group is named in the tables (the "Group" column) and in the charts (legend, tooltips).
ARM_NAME = {"AgentBoard": "AgentBoard", "independent": "Independent"}
ARM_LABEL = {"AgentBoard": "AgentBoard group", "independent": "Independent group"}
X_LABEL = "Agents in each group"

COLUMNS = (
    "config", "agents", "arm", "total_cost_usd", "claude_code_cost_usd", "cost_per_agent_usd",
    "cost_cache_read_usd", "cost_cache_write_1h_usd", "cost_cache_write_5m_usd", "cost_input_usd",
    "cost_output_usd", "model_calls", "tool_calls",
    "mcp_calls", "browser_calls", "toolsearch_calls", "waiter_polls", "store_visits", "sessions",
    "median_detection_delay_s", "agents_detected", "wrong_readings", "boundary_readings",
    "wrong_statuses", "boundary_statuses", "readings_classified", "early_stopped_agents",
    "full_length_agents", "full_length_cost_per_agent_usd",
)  # fmt: skip
DERIVED = (
    "config", "agents", "cost_ratio_ab_over_indep", "cost_savings_pct",
    "per_agent_cost_ratio", "model_calls_ratio", "tool_calls_ratio", "claude_code_cost_ratio",
)  # fmt: skip

#: CSV header of each `COLUMNS` entry that is renamed (the `config` column is not written: it only
#: repeats `agents`). Values of the numbers are the row values, unchanged.
CSV_NAMES = {
    "agents": "agents_in_each_group", "arm": "group",
    "claude_code_cost_usd": "claude_codes_own_cost_estimate_usd",
    "model_calls": "llm_calls", "browser_calls": "browser_calls_goto_and_text",
    "toolsearch_calls": "toolsearch_calls", "waiter_polls": "waiter_polls_http_not_llm_or_mcp",
    "store_visits": "product_page_visits", "sessions": "claude_code_sessions",
    "median_detection_delay_s": "median_seconds_to_detect_the_price_drop",
    "agents_detected": "agents_that_saw_the_price_drop",
    "wrong_statuses": "wrong_published_statuses", "boundary_statuses": "boundary_published_statuses",
    "early_stopped_agents": "agents_stopped_early_by_the_harness_bug",
    "full_length_agents": "agents_that_ran_until_they_saw_the_goal",
    "full_length_cost_per_agent_usd": "cost_per_agent_that_ran_until_it_saw_the_goal_usd",
}  # fmt: skip
#: CSV header of each derived column; the values are percentages (a ratio times 100).
CSV_DERIVED = {
    "cost_ratio_ab_over_indep": "agentboard_cost_share_of_independent_pct",
    "cost_savings_pct": "saving_with_agentboard_pct",
    "per_agent_cost_ratio": "agentboard_cost_per_agent_share_of_independent_pct",
    "model_calls_ratio": "agentboard_llm_calls_share_of_independent_pct",
    "tool_calls_ratio": "agentboard_tool_calls_share_of_independent_pct",
    "claude_code_cost_ratio": "same_share_using_claude_codes_own_estimate_pct",
}  # fmt: skip

Row = dict[str, Any]
#: Token types of the cost breakdown, in the order of the tables (`report.TYPES` names).
TYPE_ORDER = ("cache_read", "cache_write_1h", "cache_write_5m", "input", "output")
TYPE_LABELS = {
    "cache_read": "Cache reads", "cache_write_1h": "1-hour cache writes",
    "cache_write_5m": "5-minute cache writes", "input": "Uncached input", "output": "Output",
}  # fmt: skip
COST_UNIT = "USD, Haiku 5.5 list price"


def load_report() -> ModuleType:
    """report.py is a script next to this file, not a package: load it by path."""
    path = Path(__file__).resolve().parent / "report.py"
    spec = importlib.util.spec_from_file_location("claude_code_report_for_compare", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


def schedule_changes(run: Path, report: ModuleType) -> list[float]:
    """Epoch seconds of every scheduled store change in `changes.jsonl`."""
    path = run / "changes.jsonl"
    if not path.exists():
        return []
    out: list[float] = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if item.get("source") == "schedule":
            when = report.to_epoch(str(item.get("ts", "")))
            if when is not None:
                out.append(float(when))
    return out


Obs = tuple[float, int, bool]  # (time, price minor, in stock) of one wrong observation
StateAt = Callable[[float], tuple[int, bool]]


def warn(message: str) -> None:
    print(f"compare.py: warning: {message}", file=sys.stderr)


def classify(
    wrong: list[Obs], changes: list[float], state_at: StateAt, window: float = BOUNDARY_SECONDS
) -> tuple[int, int]:
    """Split wrong observations into (wrong, boundary).

    Boundary: stamped before a store change, at most `window` s before it (`c - window <= t < c`),
    and equal to the store state just after that change (the agent stamped the date, then fetched a
    page that had already changed). Anything else is wrong.
    """
    boundary = sum(
        1
        for t, price, in_stock in wrong
        if any(c - window <= t < c and (price, in_stock) == state_at(c + 0.001) for c in changes)
    )
    return len(wrong) - boundary, boundary


def ratio(numerator: float, denominator: float) -> float | None:
    """`numerator / denominator`, or None when the denominator is zero."""
    return numerator / denominator if denominator else None


def early_stopped(run: Path) -> list[str] | None:
    """Independent agents whose loop stopped on a GOAL_MET that no GOAL_MET line backs.

    Those are the names in `events.log` ("<name>: GOAL_MET, stopping") whose `first GOAL_MET`
    column in `summary.md` is "-". None when `summary.md` is missing.
    """
    summary = run / "summary.md"
    if not summary.exists():
        return None
    no_goal: set[str] = set()
    for line in summary.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) > MIN_CELLS and cells[0].startswith("solo-") and cells[-1] == "-":
            no_goal.add(cells[0])
    log = run / "events.log"
    stopped = (
        {ln.split(":")[0] for ln in log.read_text().splitlines() if "GOAL_MET, stopping" in ln}
        if log.exists()
        else set()
    )
    return sorted(no_goal & stopped)


def wrong_status_times(
    history: list[dict[str, Any]], meta: dict[str, Any], report: ModuleType
) -> dict[str, list[Obs]]:
    out: dict[str, list[Obs]] = {}
    for item in history:
        arm = report.history_arm(item)
        out.setdefault(arm, [])
        reading = report.history_reading(item)
        if reading is not None and reading[1:] != report.store_state(meta, reading[0]):
            out[arm].append((float(reading[0]), reading[1], reading[2]))
    return out


def wrong_reading_times(
    folder: Path, meta: dict[str, Any], report: ModuleType
) -> dict[str, list[Obs]]:
    out: dict[str, list[Obs]] = {}
    for agent in report.load_agents(folder):
        out.setdefault(agent.arm, [])
        for when, price, in_stock in report.readings(agent):
            if (price, in_stock) != report.store_state(meta, when):
                out[agent.arm].append((float(when), price, in_stock))
    return out


def collect_run(run: Path, report: ModuleType) -> list[Row]:
    """The rows (one per arm) of one run folder."""
    metrics = json.loads((run / "metrics.json").read_text())
    meta = json.loads((run / "meta.json").read_text())
    changes = schedule_changes(run, report)
    history = report.load_history(run) or []
    status_times = wrong_status_times(history, meta, report)
    folder_file = run / "RUN_FOLDER"
    folder = Path(folder_file.read_text().strip()) if folder_file.exists() else None
    reading_times = (
        wrong_reading_times(folder, meta, report)
        if folder is not None and folder.is_dir()
        else None
    )
    if reading_times is None:
        warn(f"{run.name}: RUN_FOLDER missing or unreadable; readings are not classified")

    def state_at(when: float) -> tuple[int, bool]:
        return tuple(report.store_state(meta, when))

    early = early_stopped(run)
    if early is None:
        warn(f"{run.name}: no summary.md; early-stopped agents are not counted")
    rows: list[Row] = []
    for arm in ARMS:
        data = metrics["arms"].get(arm)
        if data is None:
            warn(f"{run.name}: no '{arm}' arm in metrics.json; no row for it")
            continue
        n = int(data["agents"])
        if reading_times is not None:
            wrong_r, boundary_r = classify(reading_times.get(arm, []), changes, state_at)
        else:
            wrong_r, boundary_r = int(data.get("wrong_readings") or 0), 0
        wrong_s, boundary_s = classify(status_times.get(arm, []), changes, state_at)
        stopped = [] if arm != "independent" or early is None else early
        per_agent = data.get("cost_usd_per_agent") or {}
        full = [c for name, c in per_agent.items() if name not in stopped]
        full_mean = (
            sum(full) / len(full) if arm == "independent" and early is not None and full else None
        )
        by_type = data.get("cost_by_token_type_usd") or {}
        cc_total = data.get("claude_code_cost_usd_total")
        rows.append(
            {
                "config": f"{n}v{n}",
                "agents": n,
                "arm": arm,
                "total_cost_usd": float(data["cost_usd_total"]),
                "claude_code_cost_usd": None if cc_total is None else float(cc_total),
                "cost_per_agent_usd": float(data["cost_usd_total"]) / n,
                **{
                    f"cost_{kind}_usd": (float(by_type[kind]) if kind in by_type else None)
                    for kind in TYPE_ORDER
                },
                "model_calls": int(data["model_calls"]),
                "tool_calls": int(data["tool_calls"]),
                "mcp_calls": int(data["mcp_calls"]),
                "browser_calls": int(data["browser_calls"]),
                "toolsearch_calls": int(data["toolsearch_calls"]),
                "waiter_polls": int(data["waiter_polls"]),
                "store_visits": int(data["store_visits"]),
                "sessions": int(data["sessions"]),
                "median_detection_delay_s": data.get("median_detection_delay_s"),
                "agents_detected": int(data["agents_detected"]),
                "wrong_readings": wrong_r,
                "boundary_readings": boundary_r,
                "wrong_statuses": wrong_s,
                "boundary_statuses": boundary_s,
                "readings_classified": reading_times is not None,
                "early_stopped_agents": len(stopped)
                if arm == "independent" and early is not None
                else None,
                "full_length_agents": len(full)
                if arm == "independent" and early is not None
                else None,
                "full_length_cost_per_agent_usd": full_mean,
            }
        )
    return rows


def collect(series: Path) -> list[Row]:
    report = load_report()
    runs = sorted(
        (p for p in series.glob("run-*v*") if re.fullmatch(r"run-\d+v\d+", p.name)),
        key=lambda p: int(p.name.split("-")[1].split("v")[0]),
    )
    rows: list[Row] = []
    for run in runs:
        rows.extend(collect_run(run, report))
    return rows


def derived(rows: list[Row]) -> list[Row]:
    """Per config: AgentBoard / independent ratios (the arms share a run, so the agents are equal)."""
    out: list[Row] = []
    for config in dict.fromkeys(r["config"] for r in rows):
        by_arm = {r["arm"]: r for r in rows if r["config"] == config}
        ab, solo = by_arm.get("AgentBoard"), by_arm.get("independent")
        if ab is None or solo is None or not solo["total_cost_usd"]:
            continue
        cost_ratio = ab["total_cost_usd"] / solo["total_cost_usd"]
        out.append(
            {
                "config": config,
                "agents": ab["agents"],
                "cost_ratio_ab_over_indep": cost_ratio,
                "cost_savings_pct": (1 - cost_ratio) * 100,
                "per_agent_cost_ratio": ab["cost_per_agent_usd"] / solo["cost_per_agent_usd"],
                "model_calls_ratio": ratio(ab["model_calls"], solo["model_calls"]),
                "tool_calls_ratio": ratio(ab["tool_calls"], solo["tool_calls"]),
                "claude_code_cost_ratio": ratio(
                    ab["claude_code_cost_usd"] or 0, solo["claude_code_cost_usd"] or 0
                ),
            }
        )
    return out


def cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def write_csv(path: Path, rows: list[Row], dr: list[Row]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        cols = [c for c in COLUMNS if c != "config"]
        writer.writerow([CSV_NAMES.get(c, c) for c in cols] + [CSV_DERIVED[c] for c in DERIVED[2:]])
        by_config = {d["config"]: d for d in dr}
        for r in rows:
            d = by_config.get(r["config"], {})
            writer.writerow(
                [ARM_NAME[r[c]] if c == "arm" else cell(r[c]) for c in cols]
                + [
                    cell(d.get(c) if c == "cost_savings_pct" else pct(d.get(c)))
                    for c in DERIVED[2:]
                ]
            )


def pct(value: float | None) -> float | None:
    """A ratio as a percentage."""
    return None if value is None else value * 100


def md_table(head: list[str], body: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in body]
    return lines


def delay_cell(r: Row) -> str:
    if r["median_detection_delay_s"] is None:
        return "-"
    return f"{r['median_detection_delay_s']:.0f} s ({r['agents_detected']} of {r['agents']} agents)"


def readings_cell(r: Row) -> str:
    if not r["readings_classified"]:
        return f"{r['wrong_readings']} wrong or boundary (not classified: no run logs)"
    return f"{r['wrong_readings']} / {r['boundary_readings']}"


def ratio_cell(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def type_row(r: Row) -> list[str]:
    total = r["total_cost_usd"]
    cells = [
        f"{r[f'cost_{k}_usd']:.4f} ({r[f'cost_{k}_usd'] / total:.0%})" if total else "-"
        for k in TYPE_ORDER
    ]
    return [str(r["agents"]), ARM_NAME[r["arm"]], *cells, f"{total:.4f}"]


def write_md(path: Path, rows: list[Row], dr: list[Row]) -> None:
    head = [
        "Agents in each group", "Group", "Total cost (USD)", "Cost per agent (USD)",
        "Claude Code's own cost estimate (USD, for reference)", "LLM calls", "Tool calls",
        "MCP calls", "Browser calls (goto + text)", "ToolSearch calls",
        "Waiter polls (HTTP, not LLM or MCP)", "Product page visits", "Claude Code sessions",
        "Median time to detect the price drop (agents that saw it)",
        "Wrong readings / boundary readings", "Wrong published statuses / boundary statuses",
        "Agents stopped early by the harness bug",
        "Cost per agent that ran until it saw the goal (USD)",
    ]  # fmt: skip
    body = [
        [
            str(r["agents"]), ARM_NAME[r["arm"]], f"{r['total_cost_usd']:.3f}",
            f"{r['cost_per_agent_usd']:.4f}",
            "-" if r["claude_code_cost_usd"] is None else f"{r['claude_code_cost_usd']:.2f}",
            str(r["model_calls"]), str(r["tool_calls"]), str(r["mcp_calls"]),
            str(r["browser_calls"]), str(r["toolsearch_calls"]), str(r["waiter_polls"]),
            str(r["store_visits"]), str(r["sessions"]), delay_cell(r),
            readings_cell(r),
            f"{r['wrong_statuses']} / {r['boundary_statuses']}",
            "-" if r["early_stopped_agents"] is None else str(r["early_stopped_agents"]),
            "-" if r["full_length_cost_per_agent_usd"] is None
            else f"{r['full_length_cost_per_agent_usd']:.3f} ({r['full_length_agents']} agents)",
        ]
        for r in rows
    ]  # fmt: skip
    dhead = [
        "Agents in each group", "AgentBoard cost as a share of independent cost (%)",
        "Saving with AgentBoard (%)", "AgentBoard LLM calls as a share of independent (%)",
        "AgentBoard tool calls as a share of independent (%)",
        "Same share using Claude Code's own estimate (%)",
    ]  # fmt: skip
    dbody = [
        [
            str(d["agents"]), ratio_cell(d["cost_ratio_ab_over_indep"]),
            f"{d['cost_savings_pct']:.1f}%",
            ratio_cell(d["model_calls_ratio"]), ratio_cell(d["tool_calls_ratio"]),
            ratio_cell(d["claude_code_cost_ratio"]),
        ]
        for d in dr
    ]  # fmt: skip
    thead = ["Agents in each group", "Group", *(TYPE_LABELS[k] for k in TYPE_ORDER), "Total"]
    tbody = [type_row(r) for r in rows if r["cost_input_usd"] is not None]
    lines = [
        "# Scaling smoke test: metrics",
        "",
        "Generated by `examples/live_test/claude_code/compare.py`. Costs are Haiku 5.5 "
        "list-price equivalents, priced by `report.py` from each session's own tokens (Claude "
        "Code's own cost estimate is its own figure, kept for reference: wrong fallback price, "
        "every cache write at the 5-minute rate). A group is the set of agents that did the same "
        "job: the AgentBoard group shares one queue, the independent group's agents each check "
        "the store alone. A share is one number divided by another, written as a percentage: "
        "an AgentBoard cost share of 34.9% means AgentBoard cost 34.9 cents for every dollar the "
        "independent group spent. A wrong reading is an observation (price or stock) that differs "
        "from what the store held at the time the agent stamped it. A boundary reading is a wrong "
        f"reading stamped at most {BOUNDARY_SECONDS:.0f} s before a store change that shows the "
        "store as it was just after that change: the agent read the clock, then the page changed "
        "before it loaded, so it is not counted as a real mistake. Waiter polls are HTTP "
        "requests, not LLM or MCP calls. Agents stopped early by the harness bug are independent "
        "agents whose loop stopped on a GOAL_MET that no GOAL_MET line backs; the cost per agent "
        "that ran until it saw the goal excludes them.",
        "",
        *md_table(head, body),
        "",
        "## AgentBoard compared with independent (same run)",
        "",
        *md_table(dhead, dbody),
        "",
        f"## Cost by token type ({COST_UNIT}; share of the group's total in brackets)",
        "",
        *md_table(thead, tbody),
        "",
    ]
    path.write_text("\n".join(lines))


# ---- charts ---------------------------------------------------------------------------------

W, H = 720, 400
STYLE = """
<style>
:root{--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--ab:#2a78d6;--solo:#eb6834}
@media (prefers-color-scheme:dark){:root{--surface:#1a1a19;--ink:#fff;--ink2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--ab:#3987e5;--solo:#d95926}}
text{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink2);font-size:12px}
.title{font-size:15px;font-weight:600;fill:var(--ink)}.sub{fill:var(--muted)}.muted{fill:var(--muted)}
.val{fill:var(--ink)}.grid{stroke:var(--grid);stroke-width:1}.axis{stroke:var(--axis);stroke-width:1}
.ab{fill:var(--ab);stroke:var(--ab)}.solo{fill:var(--solo);stroke:var(--solo)}
.line{fill:none;stroke-width:2}.dot{stroke:var(--surface);stroke-width:2}.bar{stroke:none}
</style>
"""


def nice_max(value: float) -> float:
    """A round axis maximum at or above `value`, on a 1/2/2.5/5/10 grid."""
    if value <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 2.5, 5, 6, 7.5, 8, 10):
        if value <= step * magnitude:
            return float(step * magnitude)
    return float(10 * magnitude)


def fmt_tick(value: float) -> str:
    return f"{value:g}"


class Frame:
    """A plot area with a y scale from 0 to `ymax`, gridlines, axis labels and title."""

    def __init__(self, title: str, subtitle: str, ylabel: str, ymax: float, left: int = 64) -> None:
        self.left, self.right, self.top, self.bottom = left, W - 24, 84, H - 84
        self.ymax = ymax
        self.parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="{escape(title)}">',
            f"<title>{escape(title)}</title>",
            STYLE,
            f'<rect width="{W}" height="{H}" fill="var(--surface)"/>',
            f'<text class="title" x="24" y="28">{escape(title)}</text>',
            f'<text class="sub" x="24" y="46">{escape(subtitle)}</text>',
        ]
        for i in range(5):
            v = ymax * i / 4
            y = self.y(v)
            cls = "axis" if i == 0 else "grid"
            self.parts.append(
                f'<line class="{cls}" x1="{self.left}" x2="{self.right}" y1="{y:.1f}" y2="{y:.1f}"/>'
            )
            self.parts.append(
                f'<text class="muted" x="{self.left - 8}" y="{y + 4:.1f}" text-anchor="end">{fmt_tick(v)}</text>'
            )
        self.parts.append(
            f'<text class="muted" x="24" y="{(self.top + self.bottom) / 2:.0f}" '
            f'transform="rotate(-90 24 {(self.top + self.bottom) / 2:.0f})" text-anchor="middle">{escape(ylabel)}</text>'
        )

    def y(self, value: float) -> float:
        return self.bottom - (value / self.ymax) * (self.bottom - self.top)

    def add(self, markup: str) -> None:
        self.parts.append(markup)

    def legend(self, arms: tuple[str, ...] = ARMS, x: int = 24, y: int = 66) -> None:
        for arm in arms:
            label = ARM_LABEL[arm]
            self.add(
                f'<rect class="{ARM_CLASS[arm]} bar" x="{x}" y="{y - 9}" width="12" height="12" rx="2"/>'
            )
            self.add(f'<text x="{x + 18}" y="{y + 1}">{escape(label)}</text>')
            x += 28 + 7 * len(label)

    def xlabel(self, text: str) -> None:
        self.add(
            f'<text class="muted" x="{(self.left + self.right) / 2:.0f}" y="{H - 14}" text-anchor="middle">{escape(text)}</text>'
        )

    def finish(self) -> str:
        return "\n".join([*self.parts, "</svg>", ""])


def line_chart(
    title: str, subtitle: str, ylabel: str, rows: list[Row], key: str, unit: str, money: bool
) -> str:
    xs = sorted({r["agents"] for r in rows})
    series = {arm: {r["agents"]: float(r[key]) for r in rows if r["arm"] == arm} for arm in ARMS}
    ymax = nice_max(max(max(s.values()) for s in series.values()))
    f = Frame(title, subtitle, ylabel, ymax)
    xmin, xmax = xs[0] - 0.5, xs[-1] + 0.5

    def px(n: float) -> float:
        return float(f.left + 24 + (n - xmin) / (xmax - xmin) * (f.right - f.left - 80))

    for n in xs:
        f.add(
            f'<text class="muted" x="{px(n):.1f}" y="{f.bottom + 18}" text-anchor="middle">{n}</text>'
        )
    f.xlabel(X_LABEL)
    f.legend()
    for arm in ARMS:
        cls = ARM_CLASS[arm]
        pts = [(px(n), f.y(v), n, v) for n, v in sorted(series[arm].items())]
        f.add(
            f'<polyline class="{cls} line" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in pts)}"/>'
        )
        for x, y, n, v in pts:
            shown = f"${v:.3f}" if money else f"{v:g}"
            f.add(
                f'<circle class="{cls} dot" cx="{x:.1f}" cy="{y:.1f}" r="5"><title>{escape(ARM_LABEL[arm])}, {n} agents in each group: {shown}{unit}</title></circle>'
            )
        x, y, _, v = pts[-1]
        shown = f"${v:.3f}" if money else f"{v:g}"
        f.add(f'<text class="val" x="{x + 10:.1f}" y="{y + 4:.1f}">{shown}</text>')
        x0, y0, _, v0 = pts[0]
        shown0 = f"${v0:.3f}" if money else f"{v0:g}"
        f.add(
            f'<text class="val" x="{x0:.1f}" y="{y0 - 12:.1f}" text-anchor="middle">{shown0}</text>'
        )
    return f.finish()


def bar_path(x: float, y: float, w: float, base: float, r: float = 4) -> str:
    """A bar with a rounded data end (top) and a square base."""
    h = base - y
    r = min(r, h, w / 2)
    if h <= 0:
        return ""
    return (
        f"M{x:.1f},{base:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
        f"H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{base:.1f} Z"
    )


def draw_groups(
    f: Frame, groups: list[tuple[str, dict[str, float], dict[str, str]]], left: float, right: float,
    value_labels: bool, fmt_value: str = "{:g}",
) -> None:  # fmt: skip
    """Grouped bars, one group per entry: label, value per arm, tooltip per arm."""
    slot = (right - left) / len(groups)
    bw = min(24.0, slot / 3)
    for i, (label, values, tips) in enumerate(groups):
        cx = left + slot * (i + 0.5)
        f.add(
            f'<text class="muted" x="{cx:.1f}" y="{f.bottom + 18}" text-anchor="middle">{escape(label)}</text>'
        )
        for j, arm in enumerate(ARMS):
            if arm not in values:
                continue
            x = cx - bw / 2 if len(values) == 1 else cx - bw - 1 + j * (bw + 2)
            y = f.y(values[arm])
            path = bar_path(x, y, bw, f.bottom)
            f.add(
                f'<path class="{ARM_CLASS[arm]} bar" d="{path}"><title>{escape(tips.get(arm, arm))}</title></path>'
            )
            if value_labels:
                f.add(
                    f'<text class="val" x="{x + bw / 2:.1f}" y="{y - 5:.1f}" text-anchor="middle" font-size="11">{fmt_value.format(values[arm])}</text>'
                )


def grouped_bars(
    title: str, subtitle: str, ylabel: str, rows: list[Row], value: Any, fmt_value: str,
    ratio_note: dict[int, list[str]] | None = None, sublabels: dict[int, list[str]] | None = None, marks: dict[int, float] | None = None,
) -> str:  # fmt: skip
    ns = sorted({r["agents"] for r in rows})
    ymax = nice_max(max(value(r) for r in rows) * (1.5 if ratio_note else 1.08))
    f = Frame(title, subtitle, ylabel, ymax)
    f.legend()
    groups: list[tuple[str, dict[str, float], dict[str, str]]] = []
    for n in ns:
        vals = {r["arm"]: float(value(r)) for r in rows if r["agents"] == n}
        tips = {a: f"{ARM_LABEL[a]}, {n} agents: {fmt_value.format(v)}" for a, v in vals.items()}
        groups.append((str(n), vals, tips))
    f.xlabel(X_LABEL)
    left, right = f.left + 8, f.right
    draw_groups(f, groups, left, right, value_labels=True, fmt_value=fmt_value)
    slot = (right - left) / len(ns)
    for i, n in enumerate(ns):
        cx = left + slot * (i + 0.5)
        for k, line in enumerate((sublabels or {}).get(n, [])):
            f.add(
                f'<text class="muted" x="{cx:.1f}" y="{f.bottom + 34 + 14 * k}" '
                f'text-anchor="middle" font-size="11">{escape(line)}</text>'
            )
        if marks and n in marks:
            bw = min(24.0, slot / 3)
            y = f.y(marks[n])
            f.add(
                f'<line x1="{cx + 1 + bw - 2:.1f}" x2="{cx + 1 + bw + 8:.1f}" y1="{y:.1f}" y2="{y:.1f}" '
                f'stroke="var(--ink)" stroke-width="2"><title>Independent agents that ran until they saw the goal: '
                f"mean ${marks[n]:.3f}</title></line>"
            )
        if ratio_note and n in ratio_note:
            top = max(value(r) for r in rows if r["agents"] == n)
            for k, line in enumerate(ratio_note[n]):
                f.add(
                    f'<text class="val" x="{cx:.1f}" y="{f.y(top) - 34 + 14 * k:.1f}" text-anchor="middle" font-weight="600">{escape(line)}</text>'
                )
    return f.finish()


def small_multiples(
    title: str, subtitle: str, rows: list[Row], metrics: list[tuple[str, str]]
) -> str:
    """One panel per metric (own y scale, per-agent values), grouped bars by N."""
    panel_w = (W - 48) / len(metrics)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{escape(title)}">',
        f"<title>{escape(title)}</title>",
        STYLE,
        f'<rect width="{W}" height="{H}" fill="var(--surface)"/>',
        f'<text class="title" x="24" y="28">{escape(title)}</text>',
        f'<text class="sub" x="24" y="46">{escape(subtitle)}</text>',
    ]
    legend = Frame(title, subtitle, "", 1)
    legend.parts = []
    legend.legend()
    parts += legend.parts
    ns = sorted({r["agents"] for r in rows})
    for k, (key, label) in enumerate(metrics):
        x0 = 24 + k * panel_w
        vals = {(r["arm"], r["agents"]): r[key] / r["agents"] for r in rows}
        ymax = nice_max(max(vals.values()) * 1.1)
        f = Frame(label, "", "", ymax, left=int(x0 + 34))
        f.right = int(x0 + panel_w - 12)
        f.parts = []
        top, bottom = 104, H - 70
        f.top, f.bottom = top, bottom
        f.add(
            f'<text class="val" x="{x0 + 4:.0f}" y="{top - 14}" font-weight="600">{escape(label)}</text>'
        )
        for i in range(5):
            v = ymax * i / 4
            y = f.y(v)
            f.add(
                f'<line class="{"axis" if i == 0 else "grid"}" x1="{f.left}" x2="{f.right}" y1="{y:.1f}" y2="{y:.1f}"/>'
            )
            f.add(
                f'<text class="muted" x="{f.left - 6}" y="{y + 4:.1f}" text-anchor="end" font-size="11">{fmt_tick(v)}</text>'
            )
        groups = []
        for n in ns:
            gv = {a: vals[(a, n)] for a in ARMS if (a, n) in vals}
            tips = {
                a: f"{ARM_LABEL[a]}, {n} agents: {v:.1f} {label} per agent" for a, v in gv.items()
            }
            groups.append((str(n), gv, tips))
        draw_groups(f, groups, f.left + 4, f.right, value_labels=False)
        parts += f.parts
    parts.append(
        f'<text class="muted" x="{W / 2:.0f}" y="{H - 14}" text-anchor="middle">{X_LABEL}</text>'
    )
    parts += ["</svg>", ""]
    return "\n".join(parts)


def build_charts(rows: list[Row], dr: list[Row], out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    ratios = {
        d["agents"]: ["AgentBoard =", f"{d['per_agent_cost_ratio'] * 100:.1f}% of independent"]
        for d in dr
    }
    detect_sub = {
        n: [
            f"{ARM_NAME[r['arm']]}: {r['agents_detected']} of {r['agents']} saw it"
            for r in rows
            if r["agents"] == n
        ]
        for n in {r["agents"] for r in rows}
    }
    full_marks = {
        r["agents"]: r["full_length_cost_per_agent_usd"]
        for r in rows
        if r["full_length_cost_per_agent_usd"] is not None
    }
    full_sub = {
        r["agents"]: [
            f"Black tick: ${r['full_length_cost_per_agent_usd']:.3f}",
            f"({r['full_length_agents']} of {r['agents']} saw the goal)",
        ]
        for r in rows
        if r["full_length_cost_per_agent_usd"] is not None
    }
    delay_rows = [r for r in rows if r["median_detection_delay_s"] is not None]
    ab_rows = [r for r in rows if r["arm"] == "AgentBoard"]
    charts = {
        "cost-total.svg": line_chart(
            "Total cost by number of agents in each group",
            "Haiku 5.5 list-price equivalent, whole 10-minute run, both groups",
            f"total cost ({COST_UNIT})",
            rows,
            "total_cost_usd",
            "",
            True,
        ),
        "cost-per-agent.svg": grouped_bars(
            "Cost per agent",
            "USD, Haiku 5.5 list price. Black tick: independent agents that ran until they saw the goal",
            f"cost per agent ({COST_UNIT})",
            rows,
            lambda r: r["cost_per_agent_usd"],
            "{:.3f}",
            ratio_note=ratios,
            sublabels=full_sub,
            marks=full_marks,
        ),
        "model-calls.svg": line_chart(
            "LLM calls by number of agents in each group",
            "LLM calls = assistant messages, whole run, both groups",
            "LLM calls",
            rows,
            "model_calls",
            " calls",
            False,
        ),
        "store-visits.svg": line_chart(
            "Product page visits by number of agents in each group",
            "visits to the store page = Claude Code sessions, whole 10-minute run, both groups",
            "page visits",
            rows,
            "store_visits",
            " visits",
            False,
        ),
        "calls-per-agent.svg": small_multiples(
            "Calls per agent",
            "calls per agent, by number of agents in each group (own scale per panel)",
            rows,
            [
                ("tool_calls", "Tool calls"),
                ("mcp_calls", "MCP calls"),
                ("browser_calls", "Browser calls (goto + text)"),
            ],
        ),
        "detection-delay.svg": grouped_bars(
            "Median time to detect the price drop",
            "seconds after the goal price appeared at t+420 s; agents that saw it",
            "median time to detect (seconds)",
            delay_rows,
            lambda r: r["median_detection_delay_s"],
            "{:.0f}",
            sublabels=detect_sub,
        ),
        "waiter-polls.svg": waiter_chart(ab_rows),
    }
    paths: list[Path] = []
    for name, svg in charts.items():
        path = out / name
        path.write_text(svg)
        paths.append(path)
    return paths


def waiter_chart(ab_rows: list[Row]) -> str:
    ymax = nice_max(max(r["waiter_polls"] for r in ab_rows) * 1.1)
    f = Frame(
        "Waiter polls by number of agents in each group",
        "HTTP requests to GET /v1/me/wait (AgentBoard group), not LLM or MCP calls",
        "waiter polls (HTTP requests)", ymax,
    )  # fmt: skip
    groups = [
        (str(r["agents"]), {"AgentBoard": float(r["waiter_polls"])},
         {"AgentBoard": f"{r['agents']} agents: {r['waiter_polls']} polls, {r['waiter_polls'] / r['agents']:.1f} per agent"})
        for r in ab_rows
    ]  # fmt: skip
    draw_groups(f, groups, f.left + 8, f.right, value_labels=True)
    f.legend(("AgentBoard",))
    f.xlabel(X_LABEL)
    return f.finish()


def main(argv: list[str]) -> int:
    series = Path(argv[1]) if len(argv) > 1 else DEFAULT_SERIES
    rows = collect(series)
    if not rows:
        print(f"no run-NvN folders in {series}", file=sys.stderr)
        return 1
    dr = derived(rows)
    write_csv(series / "metrics.csv", rows, dr)
    write_md(series / "metrics.md", rows, dr)
    charts = build_charts(rows, dr, series / "charts")
    ratios = [d["per_agent_cost_ratio"] for d in dr]
    print(
        f"{len(rows)} rows, {len(charts)} charts; per-agent ratios {ratios}; median {statistics.median(ratios):.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
