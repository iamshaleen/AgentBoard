"""Output files, redaction, per-agent counters, the spend tracker and `summary.md`.

Files in the run directory (JSONL files are append-only and flushed per line, so a kill loses
nothing): `tokens-<agent>.jsonl`, `beliefs.jsonl`, `violations.jsonl`, `wakes.jsonl`,
`tool-calls.jsonl`, `queue-samples.jsonl`, plus `harness.log`, `run.json`, `preflight.json`,
`status-history-<slug>.json`, `whoami-<agent>-end.json` and `summary.md` (LT-2).

Every line passes through the `Redactor` first, so a secret (an AgentBoard API key,
`GEMINI_API_KEY`) can never reach a file even by accident: exact matches of the known secrets
plus patterns for keys the harness does not know (truncated or echoed by an upstream error).
Everything is created private: the run directory 0700, every file 0600.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from .activity import ActivityLog
from .config import (
    MAX_OUTPUT_TOKENS,
    MODEL_ID,
    PRICING,
    PROVIDER,
    THINKING_LEVEL,
    AgentSpec,
    Mode,
    Pricing,
)
from .llm import Usage

#: Secrets shorter than this are not redacted (replacing 3-letter strings would shred the logs).
MIN_SECRET_LENGTH = 8

#: Keys the harness may not know exactly (a truncated copy echoed in an error body, ...).
_SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),  # Google API keys
    re.compile(r"Bearer\s+\S+", re.IGNORECASE),
    re.compile(r"\bab_[A-Za-z0-9_\-]{16,}"),  # AgentBoard `ab_<prefix>_<secret>`
)


class Redactor:
    def __init__(self, secrets: list[str]) -> None:
        self._secrets = sorted(
            {s for s in secrets if len(s) >= MIN_SECRET_LENGTH}, key=len, reverse=True
        )

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "[REDACTED]")
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub("[REDACTED]", text)
        return text


def one_line(text: str) -> str:
    """Escape CR/LF so an upstream error body cannot forge log lines."""
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def safe_exc(exc: BaseException, limit: int = 500) -> str:
    """`repr` of an exception (escapes control characters), truncated; for log lines."""
    return repr(exc)[:limit]


def cost_usd(usage: Usage, pricing: Pricing = PRICING) -> float:
    """Dollars of one call (DESIGN 9.5): fresh input at the input rate, cached input at the cached
    rate, output AND thinking tokens at the output rate; built-in-tool prompt tokens (expected 0)
    at the input rate."""
    return (
        (usage.input_tokens + usage.tool_use_prompt_tokens) * pricing.input_per_mtok
        + (usage.output_tokens + usage.thinking_tokens) * pricing.output_per_mtok
        + usage.cache_creation_input_tokens * pricing.cache_write_per_mtok
        + usage.cache_read_input_tokens * pricing.cache_read_per_mtok
    ) / 1_000_000


def estimate_call_cost(input_tokens: int, output_tokens: int, pricing: Pricing = PRICING) -> float:
    """Conservative price of one call from an input estimate: every input token at the full input
    price (no cache discount), output at the output price."""
    return (
        input_tokens * pricing.input_per_mtok + output_tokens * pricing.output_per_mtok
    ) / 1_000_000


@dataclass(slots=True)
class KindStats:
    """Totals of one wake kind (one row of the by-kind table)."""

    turns: int = 0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    thinking_tokens: int = 0
    cost: float = 0.0
    wall_ms: int = 0

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens


@dataclass(slots=True)
class AgentStats:
    spec: AgentSpec
    turns: int = 0
    timeouts: int = 0
    skipped: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    store_fetches: int = 0
    publishes: int = 0
    beliefs: int = 0
    violations: int = 0
    mismatches: int = 0
    llm_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    thinking_tokens: int = 0
    tool_use_prompt_tokens: int = 0
    #: Calls whose `total_token_count` differs from the sum of their categories (DESIGN 9.4).
    usage_mismatch: int = 0
    #: Provider finish reasons (`STOP`, `MAX_TOKENS`, `SAFETY`, `MALFORMED_FUNCTION_CALL`, ...).
    finish_reasons: dict[str, int] = field(default_factory=dict)
    malformed_calls: int = 0
    #: Largest tool-declaration payload sent with one call, in characters of JSON.
    tool_schema_chars: int = 0
    max_tokens_stops: int = 0
    refusals: int = 0
    truncated_tool_calls: int = 0
    aborted_turns: int = 0
    aborted_cost: float = 0.0
    capped: bool = False
    #: Transient API failures retried / turns that ended `transient` (CR-LT-26).
    retries: int = 0
    transient_turns: int = 0
    #: HTTP 429 responses seen (each also starts a pacer cool-down).
    rate_limited: int = 0
    #: Queue casualties (T-215): wakes dropped after queuing too long, lease turns abandoned while
    #: waiting, state_change turns merged into a newer one.
    dropped_backlog: int = 0
    lease_missed_waiting: int = 0
    coalesced: int = 0
    #: Turn gate (T-216): held turns whose lease an earlier turn had used (no model call), non-held
    #: turns cancelled for a held turn, admission checks (`whoami` in code) and the deferrals
    #: behind a lease they found.
    superseded: int = 0
    preempted: int = 0
    admission_checks: int = 0
    admission_deferrals: int = 0
    #: Belief guard (T-218): reports refused (not observed / duplicate / null price), and turns the
    #: harness ended because every product in scope had its belief.
    beliefs_refused: int = 0
    belief_mismatches: int = 0
    ended_by_harness: int = 0
    #: MCP tool calls refused at dispatch (SEC-LT-11), MCP results
    #: cut at the size budget, publishes carrying free text (SEC-LT-12/13).
    blocked_calls: int = 0
    truncated_results: int = 0
    free_text_publishes: int = 0
    #: Longest run of failed probes in a row, and whether the agent went deaf (CR-LT-27).
    probe_fail_streak_max: int = 0
    deaf: bool = False
    mcp_reopens: int = 0
    #: Code probes (no tokens): `whoami` polls, latest-status reads, REST lease checks.
    probes: int = 0
    probe_status_reads: int = 0
    probe_errors: int = 0
    probes_skipped: int = 0
    lease_checks: int = 0
    tool_result_chars: dict[str, int] = field(default_factory=dict)
    by_kind: dict[str, KindStats] = field(default_factory=dict)

    @property
    def usage(self) -> Usage:
        return Usage(
            self.input_tokens,
            self.output_tokens,
            self.cache_creation_input_tokens,
            self.cache_read_input_tokens,
            self.thinking_tokens,
            self.tool_use_prompt_tokens,
        )

    @property
    def total_input(self) -> int:
        """fresh + cached prompt tokens: every token the model processed as input."""
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens

    @property
    def raw_tokens(self) -> int:
        """Tokens processed: prompt (fresh + cached) + output + thinking."""
        return self.total_input + self.output_tokens + self.thinking_tokens

    @property
    def fresh_tokens(self) -> int:
        """Tokens that were not cache hits: fresh input + output + thinking."""
        return self.input_tokens + self.output_tokens + self.thinking_tokens

    @property
    def cost(self) -> float:
        return cost_usd(self.usage) + self.aborted_cost

    def kind(self, name: str) -> KindStats:
        return self.by_kind.setdefault(name, KindStats())


@dataclass(slots=True)
class CostTracker:
    """Running dollar estimate per agent and in total; enforces the caps *before* a call.

    `try_reserve` is the pre-call check: it refuses when `total + in-flight reserves + this
    reserve` would pass the global cap (everyone stops, `on_cap`) or when the agent's own spend
    plus reserves would pass its sub-cap (that agent stops, `on_agent_cap`). Counting the reserves
    of calls already in flight is what keeps N concurrent agents from overshooting together.
    """

    cap_usd: float
    agent_cap_usd: float = float("inf")
    total_usd: float = 0.0
    per_agent: dict[str, float] = field(default_factory=dict)
    on_cap: Callable[[], None] | None = None
    on_agent_cap: Callable[[str], None] | None = None
    capped: bool = False
    _reserved: dict[int, tuple[str, float]] = field(default_factory=dict)
    _next_token: int = 0

    def try_reserve(
        self, label: str, usd: float, usd_agent: float | None = None
    ) -> tuple[int | None, str | None]:
        """Pre-call check. `usd` is the worst case of the call (reserved against the global cap),
        `usd_agent` a realistic estimate (checked against the agent's sub-cap).

        Returns (token, None) when the call may start, else (None, reason): "global" - even alone
        the call does not fit under the cap (the run stops, `on_cap`); "agent" - the agent's
        sub-cap (that agent stops, `on_agent_cap`); "wait" - it fits only once the calls already
        in flight have finished (the caller waits and asks again)."""
        if self.capped or self.total_usd + usd > self.cap_usd:
            self._fire_cap()
            return None, "global"
        if self.per_agent.get(label, 0.0) + (usd if usd_agent is None else usd_agent) > (
            self.agent_cap_usd
        ):
            if self.on_agent_cap is not None:
                self.on_agent_cap(label)
            return None, "agent"
        if self.total_usd + self._reserved_total() + usd > self.cap_usd:
            return None, "wait"
        self._next_token += 1
        self._reserved[self._next_token] = (label, usd)
        return self._next_token, None

    def release(self, token: int) -> None:
        self._reserved.pop(token, None)

    def _reserved_total(self) -> float:
        return sum(v for _, v in self._reserved.values())

    def _fire_cap(self) -> None:
        if not self.capped:
            self.capped = True
            if self.on_cap is not None:
                self.on_cap()

    def charge(self, label: str, usd: float) -> float:
        """Book real (or conservatively estimated) spend."""
        self.total_usd += usd
        self.per_agent[label] = self.per_agent.get(label, 0.0) + usd
        if self.total_usd >= self.cap_usd:
            self._fire_cap()
        return self.total_usd

    def add(self, label: str, usage: Usage) -> float:
        return self.charge(label, cost_usd(usage))

    @property
    def reached(self) -> bool:
        return self.capped


@dataclass(slots=True)
class Recorder:
    out_dir: Path
    redact: Redactor
    agents: list[AgentSpec]
    cost: CostTracker
    mode: Mode = "fake"
    echo: bool = True
    #: One line about the shared pacer (`Pacing:` in summary.md), set by the loop at the end.
    pacing: str = ""
    #: One line about the tools declared to the model (`declared tools:`), set by the loop.
    declared: str = ""
    stats: dict[str, AgentStats] = field(init=False)
    _files: dict[str, IO[str]] = field(init=False, default_factory=dict)
    _log: IO[str] = field(init=False)
    activity_log: ActivityLog = field(init=False)

    def __post_init__(self) -> None:
        self.out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.out_dir.chmod(0o700)
        self.stats = {a.label: AgentStats(a) for a in self.agents}
        self._log = self._open("harness.log")
        (self.out_dir / "agents").mkdir(mode=0o700, exist_ok=True)
        (self.out_dir / "agents").chmod(0o700)
        #: `agents/<agent>.log` + `timeline.log`: a readable account of what every agent does.
        self.activity_log = ActivityLog(self._open, self.redact, [a.label for a in self.agents])

    def _open(self, name: str) -> IO[str]:
        fd = os.open(self.out_dir / name, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        return os.fdopen(fd, "a", encoding="utf-8")

    # -- harness.log
    def activity(self, agent: str, tag: str, text: str, now: datetime) -> None:
        """One line of the human-readable activity log (`agents/<agent>.log`, `timeline.log`)."""
        self.activity_log.emit(agent, tag, text, now)

    def log(self, level: str, message: str, now: datetime) -> None:
        line = self.redact(f"{now.isoformat()} {level:<5} {one_line(message)}")
        self._log.write(line + "\n")
        self._log.flush()
        if self.echo:
            print(line, file=sys.stderr, flush=True)

    # -- JSONL
    def _write(self, name: str, record: dict[str, Any]) -> None:
        handle = self._files.get(name)
        if handle is None:
            handle = self._files[name] = self._open(name)
        handle.write(self.redact(json.dumps(record, sort_keys=False, default=str)) + "\n")
        handle.flush()

    def token(self, agent: AgentSpec, record: dict[str, Any]) -> None:
        self._write(f"tokens-{agent.label}.jsonl", {**record, "mode": self.mode})

    def belief(self, record: dict[str, Any]) -> None:
        self._write("beliefs.jsonl", record)

    def violation(self, record: dict[str, Any]) -> None:
        self._write("violations.jsonl", record)

    def wake(self, record: dict[str, Any]) -> None:
        self._write("wakes.jsonl", record)

    def tool_call(self, record: dict[str, Any]) -> None:
        self._write("tool-calls.jsonl", record)

    def rate_limit(self, record: dict[str, Any]) -> None:
        self._write("rate-limits.jsonl", record)

    def queue_sample(self, record: dict[str, Any]) -> None:
        self._write("queue-samples.jsonl", record)

    # -- whole-file JSON
    def write_json(self, name: str, value: Any) -> None:
        self.write_text(name, json.dumps(value, indent=2, default=str, sort_keys=False) + "\n")

    def write_text(self, name: str, text: str) -> None:
        path = self.out_dir / name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(self.redact(text))
        path.chmod(0o600)

    def flush(self) -> None:
        for handle in (*self._files.values(), self._log):
            if not handle.closed:
                handle.flush()

    def close(self) -> None:
        self.activity_log.close()
        for handle in (*self._files.values(), self._log):
            if not handle.closed:
                handle.flush()
                handle.close()
        self._files.clear()

    # -- summary.md
    @property
    def watermark(self) -> str:
        if self.mode == "fake":
            return "FAKE MODEL (synthetic usage, not real tokens or dollars)"
        return "REAL (Gemini API usage)"

    def write_summary(
        self, *, reason: str, started: datetime, ended: datetime, turns: int, flags: list[str]
    ) -> None:
        rows = [self._row(s) for s in self.stats.values()]
        header = (
            "| agent | kind | turns | LLM calls | tool calls | store fetches | publishes | "
            "violations | mismatches | timeouts | skipped | total input | fresh input | "
            "cached input | output | thinking | est. $ |"
        )
        lines = [
            "# Live-test summary",
            "",
            f"- Mode: **{self.watermark}**",
            f"- Model: `{MODEL_ID}` (all agents), provider `{PROVIDER}`, thinking level "
            f"`{THINKING_LEVEL}`, max output tokens {MAX_OUTPUT_TOKENS}",
            f"- Stop reason: **{reason}**",
            f"- Started: {started.isoformat()}  Ended: {ended.isoformat()}  "
            f"({(ended - started).total_seconds():.0f}s, {turns} model turn(s))",
            f"- Estimated cost: **${self.cost.total_usd:.4f}** of cap ${self.cost.cap_usd:.2f} "
            f"(per-agent sub-cap ${self.cost.agent_cap_usd:.2f})",
            f"- Prices (USD/MTok): input {PRICING.input_per_mtok}, "
            f"output incl. thinking {PRICING.output_per_mtok}, "
            f"cached input {PRICING.cache_read_per_mtok}"
            f" - source: {PRICING.source}, as of {PRICING.as_of}",
            *([f"- Pacing: {self.pacing}"] if self.pacing else []),
            *([f"- Declared tools: {self.declared}"] if self.declared else []),
            *[f"- **{flag}**" for flag in flags],
            "",
            "## Per agent",
            "",
            header,
            "|" + "---|" * 17,
            *rows,
            "",
            "## By model-turn kind",
            "",
            *self._by_kind(),
            "",
            "## AgentBoard agents vs independent agents (mean per agent)",
            "",
            *self._comparison(),
            "",
            "## Usage consistency and finish reasons",
            "",
            *self._consistency(),
            "",
            "## Code probes (no tokens) and guards",
            "",
            *self._probes(),
            "",
            "## Tool result sizes (characters returned to the model, per tool)",
            "",
            *self._tool_sizes(),
            "",
            "Token counts are the API `usage_metadata` fields summed over every LLM call: "
            "total input = fresh input + cached input (the API's prompt count includes the "
            "cached part); "
            "output and thinking are separate columns and both are billed at the output rate. "
            "raw tokens = total input + output + thinking; fresh tokens = fresh input + output + "
            "thinking. Implicit caching is not controlled by the harness: report the cached share "
            "next to every total and sum agents, never compare single agents (the AgentBoard "
            "agents share one prompt prefix). A turn aborted by the turn timeout or the kill "
            "switch loses the usage of its in-flight call (not reported by the API): a "
            "conservative estimate (input estimate + max_output_tokens) is charged instead, is "
            "included in est. $ and is flagged above.",
            "",
        ]
        self.write_text("summary.md", "\n".join(lines))

    @staticmethod
    def _row(s: AgentStats) -> str:
        return (
            f"| {s.spec.label} | {s.spec.kind} | {s.turns} | {s.llm_calls} | {s.tool_calls} | "
            f"{s.store_fetches} | {s.publishes} | {s.violations} | {s.mismatches} | "
            f"{s.timeouts} | {s.skipped} | {s.total_input} | {s.input_tokens} | "
            f"{s.cache_read_input_tokens} | {s.output_tokens} | {s.thinking_tokens} | "
            f"${s.cost:.4f} |"
        )

    def _by_kind(self) -> list[str]:
        out = [
            "| agent | wake kind | turns | calls | total input | output + thinking | "
            "mean wall s | est. $ |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for s in self.stats.values():
            for name, k in sorted(s.by_kind.items()):
                mean_wall = k.wall_ms / k.turns / 1000 if k.turns else 0.0
                out.append(
                    f"| {s.spec.label} | {name} | {k.turns} | {k.llm_calls} | {k.total_input} | "
                    f"{k.output_tokens + k.thinking_tokens} | {mean_wall:.1f} | ${k.cost:.4f} |"
                )
        return out

    def _comparison(self) -> list[str]:
        out = [
            "| kind | agents | mean raw tokens | mean fresh tokens | mean total input | "
            "mean fresh input | mean cached input | cached share | mean output | mean thinking | "
            "mean store fetches | mean est. $ |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for kind in ("ab", "independent"):
            group = [s for s in self.stats.values() if s.spec.kind == kind]
            if not group:
                continue
            n = len(group)
            total_in = sum(s.total_input for s in group)
            share = sum(s.cache_read_input_tokens for s in group) / total_in if total_in else 0.0
            out.append(
                f"| {kind} | {n} | {sum(s.raw_tokens for s in group) / n:.0f} | "
                f"{sum(s.fresh_tokens for s in group) / n:.0f} | {total_in / n:.0f} | "
                f"{sum(s.input_tokens for s in group) / n:.0f} | "
                f"{sum(s.cache_read_input_tokens for s in group) / n:.0f} | {share:.0%} | "
                f"{sum(s.output_tokens for s in group) / n:.0f} | "
                f"{sum(s.thinking_tokens for s in group) / n:.0f} | "
                f"{sum(s.store_fetches for s in group) / n:.1f} | "
                f"${sum(s.cost for s in group) / n:.4f} |"
            )
        return out

    def _consistency(self) -> list[str]:
        out = [
            "| agent | usage_mismatch | finish reasons | malformed function calls | "
            "largest tool declaration payload (chars) |",
            "|---|---|---|---|---|",
        ]
        for s in self.stats.values():
            reasons = ", ".join(f"{k}={n}" for k, n in sorted(s.finish_reasons.items())) or "-"
            out.append(
                f"| {s.spec.label} | {s.usage_mismatch} | {reasons} | {s.malformed_calls} | "
                f"{s.tool_schema_chars} |"
            )
        return out

    def _probes(self) -> list[str]:
        out = [
            "| agent | whoami probes | status reads | probe errors | probes skipped | "
            "REST lease checks | max_tokens stops | refusals | truncated tool calls | "
            "aborted turns | agent cap | beliefs refused | turns ended by the harness |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for s in self.stats.values():
            out.append(
                f"| {s.spec.label} | {s.probes} | {s.probe_status_reads} | {s.probe_errors} | "
                f"{s.probes_skipped} | {s.lease_checks} | {s.max_tokens_stops} | {s.refusals} | "
                f"{s.truncated_tool_calls} | {s.aborted_turns} | "
                f"{'REACHED' if s.capped else 'no'} | {s.beliefs_refused} | "
                f"{s.ended_by_harness} |"
            )
        return out

    def _tool_sizes(self) -> list[str]:
        totals: dict[str, int] = {}
        for s in self.stats.values():
            for name, chars in s.tool_result_chars.items():
                totals[name] = totals.get(name, 0) + chars
        if not totals:
            return ["(no tool calls)"]
        out = ["| tool | characters |", "|---|---|"]
        out.extend(f"| {name} | {chars} |" for name, chars in sorted(totals.items()))
        return out
