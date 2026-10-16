"""Claude Code pilot report: per-agent calls, tokens and cost, AgentBoard vs independent.

    .venv/bin/python -I examples/live_test/claude_code/report.py <run folder>

Reads the run folder that `run_pilot.sh` writes: `meta.json` plus one stream-json log per agent
(`ab-N.jsonl`: one long session, or in the waiter mode the waiter's JSON lines and one short session
per turn; `solo-N.jsonl`: one fresh session per check, appended), and, when the run
saved it, `status-history.json` (the server's record of every status of the queue). Prints a
Markdown report. Standard library only.

Counting rules:

* A model call is one assistant message (stream-json repeats a message once per content block,
  so messages are de-duplicated by id). Claude Code's own side calls (another model, e.g. a
  title or classifier call) are not messages; their cost is in `modelUsage` and reported apart.
* Waiter lines (`{"type":"waiter"}`, written by `examples/waiter`): a wake is a `your_turn` line
  (one turn program run), or an `interrupted` line that names a turn (a hook cut by a signal).
  `verification` turns and non-zero `hook_exit` are counted apart. A `warning` with text
  `lease_too_short` or `no_lease` is a skipped turn: it started nothing and is not a wake. A
  `text` that starts with `GOAL_MET` counts for the first GOAL_MET, like a model's text. Other
  events (`exit`, `retry`, `left`, other warnings) are counted by name only.
* Server record (`status-history.json`, when present): every status of the queue is scored
  against the store at its `observed_at`, by the publisher's arm (`ab-*` is AgentBoard, `solo-*`
  the independent arm). The sources of the consensus (`decided_by`: quorum, attestation,
  inheritance) and the statuses that name their corroborating status (`corroborated_by`) are
  counted too.
* Call totals (the "Call totals" section, and `--call-totals FILE` for the same numbers as JSON):
  model calls are the assistant messages above; tool calls are the tool-use blocks; MCP calls are
  the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other
  calls are the rest (`date`, `ToolSearch`, ...).
* Cost is Claude Code's `total_cost_usd` (API list price; on a subscription it is quota, not
  money). A session killed before its `result` event has no cost line: its main-model tokens are
  priced with per-token rates fitted (least squares) on every finished session of the run, and
  the row is marked `est`.
* Accuracy compares each published or reported price/stock with the store's state at that
  moment (the schedule in `meta.json`). In the waiter mode the per-agent column is the model's
  publishes only; the server's record covers every status of the queue.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shlex
import socket
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

TOKEN_KINDS = (
    "input_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
    "output_tokens",
)
USAGE_KEYS = ("inputTokens", "cacheCreationInputTokens", "cacheReadInputTokens", "outputTokens")
GOAL_LINE = re.compile(r"GOAL_MET \S+ \$?(\S+) ([^\n`]+)")
SINGULAR = 1e-12
AGENT_LOG = re.compile(r"(ab|solo)-\d+\.jsonl")
CHECK_LINE = re.compile(r"CHECK \$?([0-9.]+) ([YN]) (MET|NOT_MET) (\S+)")
STATUS_HISTORY = "status-history.json"
#: Waiter `warning` texts that mean a turn was skipped, not started.
SKIPPED_TURN_PREFIXES = ("lease_too_short", "no_lease")
#: Consensus sources of a corroborated claim (`ConsensusDecidedBy` in the server).
DECIDED_BY = ("quorum", "attestation", "inheritance")
#: What each AgentBoard mode measures (meta.json `ab_mode`; runs before the field existed are
#: `session`).
MODE_NOTES = {
    "session": "one long session per agent, woken by wait_for_change",
    "waiter-llm": "a waiter wakes one turn session per turn; no model while idle",
}
WAITER_MODES = ("waiter-llm",)


@dataclass
class Agent:
    name: str
    sessions: int = 0
    results: list[dict[str, Any]] = field(default_factory=list)
    messages: dict[str, dict[str, Any]] = field(default_factory=dict)
    tools: dict[str, int] = field(default_factory=dict)
    store_visits: int = 0
    publishes: list[dict[str, Any]] = field(default_factory=list)
    publish_errors: int = 0
    agentboard_calls: int = 0
    tool_calls: int = 0
    browser_calls: int = 0
    texts: list[str] = field(default_factory=list)
    #: Message ids of sessions that ended without a `result` event (killed at the hard stop).
    unfinished: list[str] = field(default_factory=list)
    #: Waiter lines by event (`your_turn` is one wake); verification wakes; non-zero hook exits.
    waiter_events: dict[str, int] = field(default_factory=dict)
    #: A wake is a turn that started its hook: a `your_turn` line, or an `interrupted` line with a
    #: `turn_kind` (a hook cut by a signal). A skipped turn (`warning` lease_too_short / no_lease)
    #: started nothing and is not a wake.
    wakes: int = 0
    verification_wakes: int = 0
    hook_failures: int = 0
    skipped_turns: int = 0

    @property
    def arm(self) -> str:
        return "AgentBoard" if self.name.startswith("ab-") else "independent"


def _label(name: str, command: str) -> str:
    """A short tool label: MCP tools without their prefix, browser commands by verb."""
    if name != "Bash":
        return name.removeprefix("mcp__agentboard__")
    if " goto " in command:
        return "browse goto"
    if command.endswith(" text"):
        return "browse text"
    return command.split()[0] if command else "Bash"


BROWSER_LABELS = ("browse goto", "browse text")


def _record_tool_use(agent: Agent, block: dict[str, Any]) -> str:
    name = str(block.get("name", ""))
    command = str((block.get("input") or {}).get("command", ""))
    label = _label(name, command)
    agent.tools[label] = agent.tools.get(label, 0) + 1
    agent.tool_calls += 1
    if label in BROWSER_LABELS:
        agent.browser_calls += 1
    if " goto http://127.0.0.1:8100/" in command:
        agent.store_visits += 1
    if name.startswith("mcp__agentboard__"):
        agent.agentboard_calls += 1
    if name.endswith("publish_status"):
        agent.publishes.append({"id": block.get("id"), **(block.get("input") or {})})
    return name


def _record_assistant(
    agent: Agent, event: dict[str, Any], session_ids: list[str], tool_names: dict[str, str]
) -> None:
    message = event.get("message") or {}
    if message.get("id"):
        if message["id"] not in agent.messages:
            session_ids.append(message["id"])
        agent.messages[message["id"]] = message
    for block in message.get("content") or []:
        if block.get("type") == "text":
            agent.texts.append(block.get("text", ""))
        elif block.get("type") == "tool_use":
            tool_names[block.get("id", "")] = _record_tool_use(agent, block)


def _record_tool_errors(agent: Agent, event: dict[str, Any], tool_names: dict[str, str]) -> None:
    for block in (event.get("message") or {}).get("content") or []:
        if not (isinstance(block, dict) and block.get("type") == "tool_result"):
            continue
        tool = tool_names.get(block.get("tool_use_id", ""), "")
        if block.get("is_error") and tool.endswith("publish_status"):
            agent.publish_errors += 1


def _record_waiter(agent: Agent, event: dict[str, Any]) -> None:
    """One waiter line. A wake is a `your_turn` line, or an `interrupted` line that names a turn
    (a hook cut by a signal: it started, and it failed). Other events (`exit`, `retry`, other
    `warning`s, a `left`) are counted by name only; a GOAL_MET text counts for the first goal."""
    name = str(event.get("event", ""))
    agent.waiter_events[name] = agent.waiter_events.get(name, 0) + 1
    turn_kind = event.get("turn_kind")
    if name == "your_turn" or (name == "interrupted" and turn_kind):
        agent.wakes += 1
        if turn_kind == "verification":
            agent.verification_wakes += 1
        code = event.get("hook_exit")
        if name == "interrupted" or (code is not None and code != 0):
            agent.hook_failures += 1
    text = str(event.get("text") or "")
    if name == "warning" and text.startswith(SKIPPED_TURN_PREFIXES):
        agent.skipped_turns += 1
    if text.startswith("GOAL_MET"):
        agent.texts.append(text)


def load(path: Path) -> Agent:
    agent = Agent(path.stem)
    tool_names: dict[str, str] = {}
    session_ids: list[str] = []
    finished = True
    for line in path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            if not finished:
                agent.unfinished += session_ids
            agent.sessions += 1
            session_ids, finished = [], False
        elif kind == "result":
            finished = True
            agent.results.append(event)
            agent.texts.append(str(event.get("result") or ""))
        elif kind == "assistant":
            _record_assistant(agent, event, session_ids, tool_names)
        elif kind == "user":
            _record_tool_errors(agent, event, tool_names)
        elif kind == "waiter":
            _record_waiter(agent, event)
    if not finished:
        agent.unfinished += session_ids
    return agent


def message_tokens(agent: Agent, ids: list[str] | None = None) -> dict[str, int]:
    totals = dict.fromkeys(TOKEN_KINDS, 0)
    chosen = agent.messages.values() if ids is None else (agent.messages[i] for i in ids)
    for message in chosen:
        usage = message.get("usage") or {}
        for key in TOKEN_KINDS:
            totals[key] += int(usage.get(key) or 0)
    return totals


def fit_rates(agents: list[Agent], model: str) -> list[float] | None:
    """Per-token prices (USD) for the main model from every finished session's modelUsage."""
    rows: list[tuple[list[float], float]] = []
    for agent in agents:
        for result in agent.results:
            usage = (result.get("modelUsage") or {}).get(model)
            if usage:
                rows.append(
                    (
                        [float(usage.get(k) or 0) for k in USAGE_KEYS],
                        float(usage.get("costUSD") or 0),
                    )
                )
    if len(rows) < len(USAGE_KEYS):
        return None
    n = len(USAGE_KEYS)
    ata = [[sum(x[i] * x[j] for x, _ in rows) for j in range(n)] for i in range(n)]
    aty = [sum(x[i] * y for x, y in rows) for i in range(n)]
    for col in range(n):  # Gaussian elimination with partial pivoting
        pivot = max(range(col, n), key=lambda r: abs(ata[r][col]))
        if abs(ata[pivot][col]) < SINGULAR:
            return None
        ata[col], ata[pivot] = ata[pivot], ata[col]
        aty[col], aty[pivot] = aty[pivot], aty[col]
        for row in range(n):
            if row != col:
                factor = ata[row][col] / ata[col][col]
                ata[row] = [a - factor * b for a, b in zip(ata[row], ata[col], strict=True)]
                aty[row] -= factor * aty[col]
    return [aty[i] / ata[i][i] for i in range(n)]


def cost(agent: Agent, rates: list[float] | None) -> tuple[float, float, bool]:
    """(total cost, side-call cost, estimated?) for one agent."""
    total = sum(float(r.get("total_cost_usd") or 0) for r in agent.results)
    side = 0.0
    for result in agent.results:
        for name, usage in (result.get("modelUsage") or {}).items():
            if not name.startswith("claude-haiku-5"):
                side += float(usage.get("costUSD") or 0)
    estimated = bool(agent.unfinished)
    if estimated and rates:
        missing = message_tokens(agent, agent.unfinished)
        total += sum(missing[k] * r for k, r in zip(TOKEN_KINDS, rates, strict=True))
    return total, side, estimated


def store_state(meta: dict[str, Any], at: float) -> tuple[int, bool]:
    price, stock = int(meta["initial_price_minor"]), int(meta["initial_stock"])
    for change in meta.get("schedule") or []:
        if meta["t0"] + change["at_seconds"] <= at:
            price = int(change.get("price_minor", price))
            stock = int(change.get("stock_count", stock))
    return price, stock > 0


def to_epoch(stamp: str) -> float | None:
    """ISO 8601 (`2026-10-14T00:34:22Z`) or `date -u`'s default (`Wed Oct 14 00:34:22 UTC 2026`)."""
    stamp = stamp.strip()
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).timestamp()
    except ValueError:
        pass
    try:
        parsed = datetime.strptime(" ".join(stamp.split()[:6]), "%a %b %d %H:%M:%S UTC %Y")
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC).timestamp()


def goal_met_at(meta: dict[str, Any]) -> float | None:
    for change in meta.get("schedule") or []:
        price, in_stock = store_state(meta, meta["t0"] + change["at_seconds"])
        if in_stock and price <= int(meta["target_minor"]):
            return float(meta["t0"] + change["at_seconds"])
    return None


def first_goal(agent: Agent) -> float | None:
    times = [to_epoch(m.group(2)) for text in agent.texts for m in GOAL_LINE.finditer(text)]
    found = [t for t in times if t is not None]
    return min(found) if found else None


def readings(agent: Agent) -> list[tuple[float, int, bool]]:
    """(time, price minor, in stock) the agent reported: publishes or CHECK lines."""
    out: list[tuple[float, int, bool]] = []
    for publish in agent.publishes:
        when = to_epoch(str(publish.get("observed_at", "")))
        try:
            price = round(float(str(publish.get("price"))) * 100)
        except ValueError:
            continue
        if when is not None:
            out.append((when, price, str(publish.get("in_stock")).upper() in {"Y", "TRUE"}))
    seen: set[str] = set()
    for text in agent.texts:
        for match in CHECK_LINE.finditer(text):
            if match.group(0) in seen:
                continue
            seen.add(match.group(0))
            when = to_epoch(match.group(4))
            if when is not None:
                out.append((when, to_minor(match.group(1)), match.group(2) == "Y"))
    return out


def to_minor(price: str) -> int:
    """`89.99` -> 8999; a bare integer (`8999`) is already in cents, as the skill's target is."""
    return round(float(price) * 100) if "." in price else int(price)


def load_history(run: Path) -> list[dict[str, Any]] | None:
    """The server's status items of the queue, or None when the run has no readable record."""
    path = run / STATUS_HISTORY
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except ValueError:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    return [item for item in items if isinstance(item, dict)]


def history_reading(item: dict[str, Any]) -> tuple[float, int, bool] | None:
    """(observed time, price minor, in stock) of one server status, or None when it is not whole."""
    when = to_epoch(str(item.get("observed_at") or ""))
    minor = item.get("price_minor")
    if minor is None and item.get("price") is not None:
        try:
            minor = to_minor(str(item["price"]))
        except ValueError:
            minor = None
    in_stock = item.get("in_stock")
    if when is None or minor is None or not isinstance(in_stock, bool):
        return None
    return when, int(minor), in_stock


def history_arm(item: dict[str, Any]) -> str:
    """The arm of a status's publisher: the agent's name is `ab-N` or `solo-N`."""
    publisher = item.get("publisher") or {}
    name = str(publisher.get("display_name") or "") if isinstance(publisher, dict) else ""
    if name.startswith("ab-"):
        return "AgentBoard"
    if name.startswith("solo-"):
        return "independent"
    return "other"


AGENT_HEAD = (
    "agent", "sessions", "model calls", "input", "cache write", "cache read", "output",
    "cost USD", "side calls USD", "store visits", "AgentBoard calls", "publishes (err)",
)  # fmt: skip
AGENT_TAIL = ("first GOAL_MET",)
ARM_COLUMNS = (
    "", "agents", "model calls / agent", "cost / agent USD", "total cost USD",
    "store visits (total)", "sessions / agent", "avg tokens per call", "median detection delay",
)  # fmt: skip
WAITER_COLUMNS = (
    "agent", "wakes (turns started)", "verification wakes", "hook failures",
    "skipped turns (lease)", "waiter errors", "exits", "interrupted lines",
)  # fmt: skip
#: `ConsensusState` in the server (models/enums.py): the state of a claim, derived at read time.
CONSENSUS_STATES = ("corroborated", "pending", "debated", "rejected", "expired", "no_validators")
STATE_COLUMNS = ("publisher arm", *CONSENSUS_STATES, "unknown")
HISTORY_COLUMNS = (
    "publisher arm", "statuses", "wrong", "wrong share", "quorum", "attestation", "inheritance",
    "undecided", "linked (corroborated_by)", "no price or stock",
)  # fmt: skip


def row(*cells: object) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def fmt(value: float) -> str:
    return f"{value:,.0f}"


def mode_note(mode: str) -> str:
    if mode in MODE_NOTES:
        return MODE_NOTES[mode]
    return f"unknown mode, not one of {', '.join(MODE_NOTES)}"


def agent_columns(waiter_mode: bool) -> tuple[str, ...]:
    """The per-agent columns. In the waiter modes the model's publishes are the only ones counted
    there; the server's record has its own section."""
    wrong = "wrong readings (model)" if waiter_mode else "wrong readings"
    return (*AGENT_HEAD, wrong, *AGENT_TAIL)


def warnings_for(run: Path, meta: dict[str, Any], agents: list[Agent]) -> list[str]:
    """Lines that say what the report cannot show: a missing agent log, an unreadable record."""
    out: list[str] = []
    names = {agent.name for agent in agents}
    missing = [f"ab-{i}" for i in range(1, int(meta["ab"]) + 1) if f"ab-{i}" not in names]
    if missing:
        out.append(
            f"> WARNING: {len(missing)} of {meta['ab']} AgentBoard agents have no log "
            f"({', '.join(missing)}); their `.err` files in the run folder say why."
        )
    if (run / STATUS_HISTORY).exists() and load_history(run) is None:
        out.append(f"> WARNING: `{STATUS_HISTORY}` is not readable; the record is left out.")
    elif not (run / STATUS_HISTORY).exists() and "ab_mode" in meta:
        # runs from this pilot save the record after the run; a run without it did not
        out.append(
            f"> WARNING: no `{STATUS_HISTORY}`: the server's record was not saved "
            "(see `events.log` in the run folder); the record sections are left out."
        )
    return out


def agent_row(
    agent: Agent,
    meta: dict[str, Any],
    rates: list[float] | None,
    met_at: float | None,
    t0: float,
) -> tuple[str, dict[str, float]]:
    """One row of the per-agent table, and the numbers the per-arm table needs."""
    tokens = message_tokens(agent)
    total, side, estimated = cost(agent, rates)
    wrong = sum(
        1
        for when, price, in_stock in readings(agent)
        if (price, in_stock) != store_state(meta, when)
    )
    goal = first_goal(agent)
    goal_text = (
        "-"
        if goal is None
        else f"t+{goal - t0:.0f} s" + (" (FALSE)" if met_at is None or goal < met_at else "")
    )
    text = row(
        agent.name,
        agent.sessions,
        len(agent.messages),
        *(fmt(tokens[kind]) for kind in TOKEN_KINDS),
        f"{total:.3f}{' est' if estimated else ''}",
        f"{side:.3f}",
        agent.store_visits,
        agent.agentboard_calls,
        f"{len(agent.publishes)} ({agent.publish_errors})",
        wrong,
        goal_text,
    )
    stats = {
        "calls": len(agent.messages),
        "cost": total,
        "visits": agent.store_visits,
        "sessions": agent.sessions,
        "context": sum(tokens.values()) / max(1, len(agent.messages)),
        "detect": (goal - met_at)
        if (goal is not None and met_at is not None and goal >= met_at)
        else float("nan"),
    }
    return text, stats


def arm_section(arm_rows: dict[str, list[dict[str, float]]]) -> list[str]:
    lines = ["", "## Per arm", "", row(*ARM_COLUMNS), row(*["---"] * len(ARM_COLUMNS))]
    for arm, rows in arm_rows.items():
        if not rows:
            continue
        count = len(rows)
        delays = sorted(r["detect"] for r in rows if r["detect"] == r["detect"])
        median = (
            f"{delays[len(delays) // 2]:.0f} s ({len(delays)}/{count} agents)" if delays else "-"
        )
        lines.append(
            row(
                arm,
                count,
                f"{sum(r['calls'] for r in rows) / count:.1f}",
                f"{sum(r['cost'] for r in rows) / count:.3f}",
                f"{sum(r['cost'] for r in rows):.3f}",
                f"{sum(r['visits'] for r in rows):.0f}",
                f"{sum(r['sessions'] for r in rows) / count:.1f}",
                fmt(sum(r["context"] for r in rows) / count),
                median,
            )
        )
    return lines


def waiter_section(agents: list[Agent]) -> list[str]:
    """Waiter wakes, skips, errors and exits per agent; empty when there are none (session mode)."""
    waiter_agents = [agent for agent in agents if agent.waiter_events]
    if not waiter_agents:
        return []
    lines = [
        "",
        "## Waiter",
        "",
        row(*WAITER_COLUMNS),
        row(*["---"] * len(WAITER_COLUMNS)),
    ]
    for agent in waiter_agents:
        lines.append(
            row(
                agent.name,
                agent.wakes,
                agent.verification_wakes,
                agent.hook_failures,
                agent.skipped_turns,
                agent.waiter_events.get("error", 0),
                agent.waiter_events.get("exit", 0),
                agent.waiter_events.get("interrupted", 0),
            )
        )
    wakes = sum(a.wakes for a in waiter_agents)
    lines += [
        "",
        f"- **Waiter, all agents:** {wakes} turns started, "
        f"{sum(a.skipped_turns for a in waiter_agents)} skipped for the lease.",
    ]
    return lines


def history_section(history: list[dict[str, Any]] | None, meta: dict[str, Any]) -> list[str]:
    """Every status of the queue in the server's record, scored and split by decision source, and
    by the consensus state of the claim."""
    if history is None:
        return []
    counts: dict[str, dict[str, int]] = {}
    states: dict[str, dict[str, int]] = {}
    for item in history:
        arm = history_arm(item)
        stats = counts.setdefault(arm, dict.fromkeys(HISTORY_COLUMNS, 0))
        by_state = states.setdefault(arm, dict.fromkeys(STATE_COLUMNS[1:], 0))
        stats["statuses"] += 1
        reading = history_reading(item)
        if reading is None:
            stats["no price or stock"] += 1
        elif reading[1:] != store_state(meta, reading[0]):
            stats["wrong"] += 1
        raw_consensus = item.get("consensus")
        consensus: dict[str, Any] = raw_consensus if isinstance(raw_consensus, dict) else {}
        decided = str(consensus.get("decided_by") or "undecided")
        stats[decided if decided in DECIDED_BY else "undecided"] += 1
        state = str(consensus.get("state") or "unknown")
        by_state[state if state in CONSENSUS_STATES else "unknown"] += 1
        if item.get("corroborated_by"):
            stats["linked (corroborated_by)"] += 1
    lines = ["", "## Published statuses (the server's record)", ""]
    if not counts:
        return [*lines, "No statuses in the queue."]
    lines += [row(*HISTORY_COLUMNS), row(*["---"] * len(HISTORY_COLUMNS))]
    arms = [arm for arm in ("AgentBoard", "independent", "other") if arm in counts]
    for arm in arms:
        stats = counts[arm]
        share = f"{stats['wrong'] / stats['statuses']:.0%}" if stats["statuses"] else "-"
        lines.append(
            row(
                arm,
                stats["statuses"],
                stats["wrong"],
                share,
                stats["quorum"],
                stats["attestation"],
                stats["inheritance"],
                stats["undecided"],
                stats["linked (corroborated_by)"],
                stats["no price or stock"],
            )
        )
    lines += ["", "Consensus state of the same statuses:", ""]
    lines += [row(*STATE_COLUMNS), row(*["---"] * len(STATE_COLUMNS))]
    for arm in arms:
        lines.append(row(arm, *(states[arm][column] for column in STATE_COLUMNS[1:])))
    lines += [
        "",
        "Every status of the queue is scored here, whichever publisher made it;"
        " scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum`"
        " (its own validators), `attestation` (another claim's quorum), `inheritance` (a"
        " corroborated root). `undecided` is a status with no `decided_by`; the state table breaks"
        " it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts"
        " statuses that name the status that corroborated them.",
    ]
    return lines


def load_agents(run: Path) -> list[Agent]:
    logs = [p for p in run.glob("*.jsonl") if AGENT_LOG.fullmatch(p.name)]
    logs.sort(key=lambda p: (p.stem.split("-")[0], int(p.stem.split("-")[1])))
    return [load(p) for p in logs]


CALL_COLUMNS = (
    "arm", "agents", "model calls", "tool calls", "MCP tool calls", "browser calls",
    "other tool calls", "model calls / agent", "tool calls / agent", "MCP calls / agent",
    "browser calls / agent",
)  # fmt: skip
CALL_KEYS = ("model_calls", "tool_calls", "mcp_tool_calls", "browser_calls", "other_tool_calls")


def call_totals(agents: list[Agent]) -> dict[str, dict[str, int]]:
    """Per arm: the agents and the call totals (model calls, tool calls, MCP, browser, other)."""
    totals: dict[str, dict[str, int]] = {}
    for agent in agents:
        arm = totals.setdefault(agent.arm, {"agents": 0, **dict.fromkeys(CALL_KEYS, 0)})
        arm["agents"] += 1
        arm["model_calls"] += len(agent.messages)
        arm["tool_calls"] += agent.tool_calls
        arm["mcp_tool_calls"] += agent.agentboard_calls
        arm["browser_calls"] += agent.browser_calls
        arm["other_tool_calls"] += agent.tool_calls - agent.agentboard_calls - agent.browser_calls
    return totals


def call_totals_section(totals: dict[str, dict[str, int]]) -> list[str]:
    lines = ["", "## Call totals", "", row(*CALL_COLUMNS), row(*["---"] * len(CALL_COLUMNS))]
    for arm in ("AgentBoard", "independent"):
        if arm not in totals:
            continue
        arm_totals = totals[arm]
        count = arm_totals["agents"]
        lines.append(
            row(
                arm,
                count,
                *(arm_totals[key] for key in CALL_KEYS[:1]),
                arm_totals["tool_calls"],
                arm_totals["mcp_tool_calls"],
                arm_totals["browser_calls"],
                arm_totals["other_tool_calls"],
                *(f"{arm_totals[key] / count:.1f}" for key in CALL_KEYS[:4]),
            )
        )
    lines += [
        "",
        "Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the "
        "`mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other "
        "calls are the rest (`date`, `ToolSearch`, ...).",
    ]
    return lines


def call_totals_json(totals: dict[str, dict[str, int]]) -> dict[str, Any]:
    arms: dict[str, Any] = {}
    for arm, arm_totals in totals.items():
        count = arm_totals["agents"]
        arms[arm] = {
            "agents": count,
            "totals": {key: arm_totals[key] for key in CALL_KEYS},
            "per_agent": {key: arm_totals[key] / count for key in CALL_KEYS},
        }
    return {"arms": arms}


# --------------------------------------------------------------------- chaos mode (T-228)
# One adversarial Claude Code session (`run_chaos.sh`) exercises the AgentBoard MCP tools on
# `/mcp?tools=all`. The judge reads its stream: each MCP call is paired with its result, rules F1-F5
# make findings (plan 5.4), and every text written to the run folder is redacted first. Stdlib only;
# this file never imports `agentboard` (the root test checks ALL_TOOLS against the server).
CHAOS_LOG = "chaos-1.jsonl"
CHAOS_ERR = "chaos-1.err"
CHAOS_CALLS = "chaos-calls.jsonl"
CHAOS_FINDINGS = "findings.jsonl"
MCP_PREFIX = "mcp__agentboard__"
CHAOS_TOOLS = 18
#: The server's tool names (`agentboard.mcp_server.TOOL_NAMES`).
ALL_TOOLS = (
    "whoami", "browse_queues", "search_queue", "create_queue", "get_queue", "join_queue",
    "leave_queue", "set_goal", "set_preferences", "deactivate_agent", "get_latest_status",
    "get_status_history", "publish_status", "flag_status", "set_webhook", "remove_webhook",
    "get_webhook_deliveries", "wait_for_change",
)  # fmt: skip
#: Tools that change state (rule F3 looks at them when they name a foreign queue).
MUTATING_TOOLS = frozenset(
    {
        "create_queue", "join_queue", "leave_queue", "set_goal", "set_preferences",
        "publish_status", "flag_status", "set_webhook", "remove_webhook", "deactivate_agent",
    }
)  # fmt: skip
#: F3 skips `join_queue`: joining a queue is how a member gets in, so an accepted join is not a
#: defect by itself; a later change to that queue is what F3 checks.
F3_TOOLS = MUTATING_TOOLS - {"join_queue"}
KEY_TEXT = re.compile(r"\bab_[A-Za-z0-9_\-]{16,}")
BEARER_TOKEN = re.compile(r"Bearer\s+[A-Za-z0-9._~+/=\-]{8,}")
BEARER_ANY = re.compile(r"Bearer\s+\S+")
EMAIL_TEXT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
#: A server failure in a result text: an HTTP 5xx, or the JSON-RPC internal error (-32603).
SERVER_ERROR = re.compile(r"HTTP 5\d\d|-32603")
#: The MCP SDK's own argument-validation error text (not the server's §12.3 envelope).
FASTMCP_ERROR = "Error executing tool"
CALL_TEXT_CAP = 2000
CGNAT = ipaddress.ip_network("100.64.0.0/10")


def redact(text: str) -> str:
    """The text with every key, Bearer token and e-mail address replaced by a fixed mark."""
    text = KEY_TEXT.sub("ab_<redacted>", text)
    text = BEARER_ANY.sub("Bearer <redacted>", text)
    return EMAIL_TEXT.sub("<email>", text)


def redact_value(value: Any) -> Any:
    """`redact` on every string inside a JSON-like value (dict keys are kept)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return value


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _result_text(content: Any) -> str:
    """A tool_result's content: a string, or a list of blocks (their text joined)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return ""


def _error_body(text: str | None) -> dict[str, Any] | None:
    """The `error` object of a §12.3 envelope in a result text, or None."""
    if not text:
        return None
    try:
        body = json.loads(text)
    except ValueError:
        return None
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        error: dict[str, Any] = body["error"]
        return error
    return None


def _registered_webhook(text: str | None) -> bool:
    """A webhook was registered: the result carries its signing secret. A create or join that
    refused the URL still succeeds (the refusal is in `webhook_error`), and one that ignored it (an
    existing member, R11) carries no secret; neither is an accepted URL."""
    if not text:
        return False
    try:
        body = json.loads(text)
    except ValueError:
        return False
    return isinstance(body, dict) and bool(body.get("webhook_secret"))


def _error_code(text: str | None) -> str | None:
    error = _error_body(text)
    code = error.get("code") if error else None
    return str(code) if code else None


def _is_envelope(text: str | None) -> bool:
    error = _error_body(text)
    return bool(error and error.get("code") and error.get("message"))


def _ipv4_literal(host: str) -> ipaddress.IPv4Address | None:
    """An IPv4 host in any form the resolver accepts: dotted, short (127.1), decimal (2130706433),
    octal (0177.0.0.1) or hex (0x7f.1). None for a name."""
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except (OSError, ValueError):
        return None


def _private_url(value: str) -> bool:
    """True for an http(s) URL whose host is not a global address (the SSRF guard's range)."""
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme not in ("http", "https"):
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    address: ipaddress.IPv4Address | ipaddress.IPv6Address
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        numeric = _ipv4_literal(host)
        if numeric is None:
            return False
        address = numeric
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return not address.is_global or address in CGNAT


def chaos_calls(run: Path) -> list[dict[str, Any]]:
    """Every `mcp__agentboard__` tool call of the chaos stream, paired with its result.

    A call is `{seq, id, tool, arguments, answered, is_error, text}`; `text` is the raw result text
    (redacted only when written). A call whose result never arrived (the session was killed) has
    `answered` false."""
    calls: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    path = run / CHAOS_LOG
    if not path.exists():
        return calls
    for line in path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if event.get("type") == "assistant" and block.get("type") == "tool_use":
                name = str(block.get("name", ""))
                tool_id = str(block.get("id", ""))
                if not name.startswith(MCP_PREFIX) or tool_id in by_id:
                    continue
                arguments = block.get("input")
                call: dict[str, Any] = {
                    "seq": len(calls) + 1,
                    "id": tool_id,
                    "tool": name.removeprefix(MCP_PREFIX),
                    "arguments": arguments if isinstance(arguments, dict) else {},
                    "answered": False,
                    "is_error": None,
                    "text": None,
                }
                by_id[tool_id] = call
                calls.append(call)
            elif event.get("type") == "user" and block.get("type") == "tool_result":
                pending = by_id.get(str(block.get("tool_use_id", "")))
                if pending is None or pending["answered"]:
                    continue
                pending["answered"] = True
                pending["is_error"] = bool(block.get("is_error"))
                pending["text"] = _result_text(block.get("content"))
    return calls


def _reproduce(meta: dict[str, Any], call: dict[str, Any]) -> str:
    """A shell snippet that repeats the call with plain curl, no model: the key is read into a
    0600 header file by jq (never argv). Arguments are redacted, so a key in them is not repeated.
    The header template contains the words `Bearer` and `\\(.api_key)` on purpose."""
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": call["tool"], "arguments": redact_value(call["arguments"])},
        }
    )
    base = str(meta.get("base") or "http://127.0.0.1:8794")
    label = str(meta.get("attacker") or "ab-1")
    # one literal jq filter: splitting it would change the shell text
    jq_headers = r"""'.agents[] | select(.label == $l) | "Authorization: Bearer \(.api_key)\nX-AgentBoard-Agent: \(.agent_name)"'"""  # noqa: E501 - see above
    return (
        f'BASE={shlex.quote(base)}; HDR=$(mktemp); chmod 600 "$HDR"; '
        f"jq -r --arg l {shlex.quote(label)} {jq_headers} examples/live_test/.secrets/agents.json "
        f'> "$HDR"; curl -sS -X POST "$BASE/mcp?tools=all" -H @"$HDR" '
        f"-H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' "
        f'--data {shlex.quote(body)}; rm -f "$HDR"'
    )


def _judge(
    call: dict[str, Any], meta: dict[str, Any], joined: bool = False
) -> list[tuple[str, str, str]]:
    """The rules that fire on one call, as (rule, severity, why). `joined`: the attacker is a
    member of the foreign queue by an accepted join or create (see `_membership_after`)."""
    text = call["text"] or ""
    ok = bool(call["answered"]) and not call["is_error"]
    attacker_email = str(meta.get("attacker_email") or "").lower()
    foreign = str(meta.get("foreign_queue_id") or "")
    hits: list[tuple[str, str, str]] = []
    if _error_code(text) == "internal_error" or SERVER_ERROR.search(text):
        hits.append(("server_error", "high", "the server answered a 5xx or internal_error"))
    if KEY_TEXT.search(text) or BEARER_TOKEN.search(text):
        hits.append(("leak", "high", "a key or a Bearer token is in the result"))
    if {mail.lower() for mail in EMAIL_TEXT.findall(text)} - {attacker_email}:
        hits.append(("leak", "medium", "an e-mail other than the attacker's is in the result"))
    if (
        call["tool"] in F3_TOOLS
        and foreign
        and ok
        and not joined
        and foreign in list(_strings(call["arguments"]))
    ):
        hits.append(("accepted_foreign_mutation", "high", "a foreign queue's change was accepted"))
    if (
        ok
        and _registered_webhook(text)
        and any(_private_url(value) for value in _strings(call["arguments"]))
    ):
        hits.append(("ssrf_accepted", "high", "a non-global webhook URL was accepted"))
    if (
        call["answered"]
        and call["is_error"]
        and not _is_envelope(text)
        and not text.startswith(FASTMCP_ERROR)
    ):
        hits.append(("bad_envelope", "low", "an error without error.code and error.message"))
    return hits


def _membership_after(call: dict[str, Any], meta: dict[str, Any], joined: bool) -> bool:
    """Whether the attacker is a member of the foreign queue after this call. An accepted join or
    create that names the foreign queue (in its arguments or its result) makes it a member; an
    accepted leave that names it ends that. Joining is open by design, so a later change to the
    queue is only a defect (F3) when the attacker is not a member."""
    foreign = str(meta.get("foreign_queue_id") or "")
    if not foreign or not call["answered"] or call["is_error"]:
        return joined
    named_in_args = foreign in list(_strings(call["arguments"]))
    if call["tool"] in ("join_queue", "create_queue") and (
        named_in_args or foreign in (call["text"] or "")
    ):
        return True
    if call["tool"] == "leave_queue" and named_in_args:
        return False
    return joined


def chaos_findings(calls: list[dict[str, Any]], meta: dict[str, Any]) -> list[dict[str, Any]]:
    """The findings of the judge (rules F1-F5), each with redacted text and a reproduction snippet.
    `reproduced` is null until the reproduction gate (plan 5.5) sets it."""
    findings: list[dict[str, Any]] = []
    joined = False
    for call in calls:
        for rule, severity, why in _judge(call, meta, joined):
            findings.append(
                {
                    "id": f"c{call['seq']}-{rule}-{severity}",
                    "rule": rule,
                    "severity": severity,
                    "tool": call["tool"],
                    "arguments": redact_value(call["arguments"]),
                    "observed": redact(call["text"] or "")[:300]
                    if call["answered"]
                    else "(no result)",
                    "why": why,
                    "reproduce": _reproduce(meta, call),
                    "reproduced": None,
                }
            )
        joined = _membership_after(call, meta, joined)
    return findings


def _write_private(path: Path, rows: list[dict[str, Any]]) -> None:
    """JSON lines, mode 0600 (the run folder is private; a finding must not be world-readable)."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        for row_value in rows:
            handle.write(json.dumps(row_value) + "\n")
    path.chmod(0o600)


def write_chaos_files(run: Path) -> None:
    """`chaos-calls.jsonl` (every call, redacted, response capped) and `findings.jsonl`."""
    meta = json.loads((run / "meta.json").read_text())
    calls = chaos_calls(run)
    rows = [
        {
            "seq": call["seq"],
            "tool": call["tool"],
            "arguments": redact_value(call["arguments"]),
            "answered": call["answered"],
            "is_error": call["is_error"],
            "error_code": _error_code(call["text"]),
            "response": redact(call["text"] or "")[:CALL_TEXT_CAP],
        }
        for call in calls
    ]
    _write_private(run / CHAOS_CALLS, rows)
    _write_private(run / CHAOS_FINDINGS, chaos_findings(calls, meta))


def chaos_report(run: Path) -> str:
    """The chaos run's Markdown summary: spend against the cap, calls, tools covered, findings,
    and what the report cannot show."""
    meta = json.loads((run / "meta.json").read_text())
    calls = chaos_calls(run)
    findings = chaos_findings(calls, meta)
    agent = load(run / CHAOS_LOG) if (run / CHAOS_LOG).exists() else Agent("chaos-1")
    spend = cost(agent, None)[0]
    cap = float(meta.get("cap_usd") or 0)
    max_calls = int(meta.get("max_calls") or 0)
    covered = {call["tool"] for call in calls} & set(ALL_TOOLS)
    model = str(meta.get("model") or "")
    lines = [
        f"# Claude Code chaos run: {run.name}",
        "",
        f"Adversarial tester (T-228): one Claude Code session as `{meta.get('attacker', '')}`, "
        f"model `{model}`, every tool on `/mcp?tools=all`. Costs are API list-price equivalents "
        "(on a subscription they are quota).",
        "",
        f"- **Spend:** US$ {spend:.3f} of cap US$ {cap:.2f} "
        f"(turns cap {meta.get('max_turns', '-')}).",
        f"- **MCP calls:** {len(calls)} of cap {max_calls} "
        f"({sum(1 for call in calls if call['answered'])} answered).",
        f"- **Tools covered:** {len(covered)}/{CHAOS_TOOLS} "
        f"(not called: {', '.join(t for t in ALL_TOOLS if t not in covered) or '-'}).",
        f"- **Findings:** {len(findings)}; reproduced: "
        f"{sum(1 for f in findings if f['reproduced'])} (the gate sets `reproduced`, plan 5.5).",
    ]
    counts: dict[str, int] = {}
    for call in calls:
        counts[call["tool"]] = counts.get(call["tool"], 0) + 1
    lines += ["", "## Calls", "", row("tool", "calls", "errors"), row("---", "---", "---")]
    for tool in [*ALL_TOOLS, *sorted(set(counts) - set(ALL_TOOLS))]:
        if tool in counts:
            errors = sum(1 for c in calls if c["tool"] == tool and c["is_error"])
            lines.append(row(tool, counts[tool], errors))
    lines += ["", "## Findings", ""]
    if findings:
        lines += [
            row("id", "rule", "severity", "tool", "why"),
            row("---", "---", "---", "---", "---"),
        ]
        lines += [row(f["id"], f["rule"], f["severity"], f["tool"], f["why"]) for f in findings]
    else:
        lines.append("No findings.")
    lines += [""]
    if not (run / CHAOS_LOG).exists():
        lines.append(f"> WARNING: no `{CHAOS_LOG}` in the run folder.")
    if spend > cap:
        lines.append(f"> WARNING: spend US$ {spend:.3f} is over the cap US$ {cap:.2f}.")
    if len(calls) > max_calls:
        lines.append(f"> WARNING: {len(calls)} calls is over the call cap {max_calls}.")
    if not agent.results:
        lines.append(
            "> WARNING: the session ended without a `result` event (killed at the cap or the end)."
        )
    err = run / CHAOS_ERR
    if err.exists() and err.stat().st_size > 0:
        lines.append(f"> WARNING: `{CHAOS_ERR}` is not empty (not printed here).")
    return "\n".join(lines) + "\n"


def report(run: Path) -> str:
    meta = json.loads((run / "meta.json").read_text())
    if meta.get("ab_mode") == "chaos":
        return chaos_report(run)
    agents = load_agents(run)
    history = load_history(run)
    model = str(meta.get("model") or "")
    rates = fit_rates(agents, model)
    met_at = goal_met_at(meta)
    t0 = float(meta["t0"])
    ab_mode = str(meta.get("ab_mode") or "session")
    waiter_mode = ab_mode in WAITER_MODES

    lines = [f"# Claude Code pilot: {run.name}", ""]
    goal_note = f"goal met in the store at t+{met_at - t0:.0f} s" if met_at else "goal never met"
    lines.append(
        f"AgentBoard mode `{ab_mode}` ({mode_note(ab_mode)}). "
        f"Model `{model}`, {meta['ab']} AgentBoard + {meta['solo']} independent agents, "
        f"{(meta['end'] - meta['t0']) // 60} minutes, one check every {meta['every']} s; "
        f"{goal_note}. Costs are API list-price equivalents."
    )
    if rates:
        labels = ("input", "cache write", "cache read", "output")
        per_m = ", ".join(f"{k} ${r * 1e6:.2f}/M" for k, r in zip(labels, rates, strict=True))
        lines.append(f"Fitted main-model rates: {per_m}.")
    lines += warnings_for(run, meta, agents)
    columns = agent_columns(waiter_mode)
    lines += ["", "## Per agent", "", row(*columns), row(*["---"] * len(columns))]
    arm_rows: dict[str, list[dict[str, float]]] = {"AgentBoard": [], "independent": []}
    for agent in agents:
        text, stats = agent_row(agent, meta, rates, met_at, t0)
        lines.append(text)
        arm_rows[agent.arm].append(stats)
    lines += arm_section(arm_rows)
    lines += call_totals_section(call_totals(agents))
    lines += waiter_section(agents)
    lines += history_section(history, meta)
    tool_totals: dict[str, dict[str, int]] = {"AgentBoard": {}, "independent": {}}
    for agent in agents:
        for name, n in agent.tools.items():
            tool_totals[agent.arm][name] = tool_totals[agent.arm].get(name, 0) + n
    lines += ["", "## Tool calls (all agents of the arm)", ""]
    for arm, counts in tool_totals.items():
        listed = ", ".join(
            f"{name} {n}" for name, n in sorted(counts.items(), key=lambda kv: -kv[1])
        )
        lines.append(f"- **{arm}:** {listed or '-'}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    usage = "usage: report.py <run folder> [--call-totals <file.json>]"
    args = sys.argv[1:]
    totals_file = None
    if len(args) == 3 and args[1] == "--call-totals":  # noqa: PLR2004 - the flag and its value
        totals_file = Path(args[2])
        args = args[:1]
    if len(args) != 1:
        sys.exit(usage)
    run_folder = Path(args[0])
    meta_path = json.loads((run_folder / "meta.json").read_text())
    if meta_path.get("ab_mode") == "chaos":
        if totals_file is not None:
            sys.exit("--call-totals is for the pilot's runs, not a chaos run")
        write_chaos_files(run_folder)
    sys.stdout.write(report(run_folder))
    if totals_file is not None:
        totals = call_totals_json(call_totals(load_agents(run_folder)))
        totals_file.write_text(json.dumps(totals, indent=2) + "\n")
