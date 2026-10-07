"""Output files, redaction, per-agent counters, the running cost estimate and `summary.md`.

Files in the run directory (all append-only JSONL, flushed per line so a kill loses nothing):
`tokens-<agent>.jsonl`, `beliefs.jsonl`, `violations.jsonl`, `wakes.jsonl`, plus `harness.log`
and `summary.md`. Every line passes through the `Redactor` first, so a secret (an AgentBoard API
key, `ANTHROPIC_API_KEY`) can never reach a file even by accident.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from .config import MODEL_ID, PRICING, AgentSpec, Pricing
from .llm import Usage

#: Secrets shorter than this are not redacted (replacing 3-letter strings would shred the logs).
MIN_SECRET_LENGTH = 8


class Redactor:
    def __init__(self, secrets: list[str]) -> None:
        self._secrets = sorted(
            {s for s in secrets if len(s) >= MIN_SECRET_LENGTH}, key=len, reverse=True
        )

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "[REDACTED]")
        return text


def cost_usd(usage: Usage, pricing: Pricing = PRICING) -> float:
    return (
        usage.input_tokens * pricing.input_per_mtok
        + usage.output_tokens * pricing.output_per_mtok
        + usage.cache_creation_input_tokens * pricing.cache_write_per_mtok
        + usage.cache_read_input_tokens * pricing.cache_read_per_mtok
    ) / 1_000_000


@dataclass(slots=True)
class AgentStats:
    spec: AgentSpec
    wakes: int = 0
    timeouts: int = 0
    skipped: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    store_fetches: int = 0
    publishes: int = 0
    beliefs: int = 0
    violations: int = 0
    llm_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @property
    def usage(self) -> Usage:
        return Usage(
            self.input_tokens,
            self.output_tokens,
            self.cache_creation_input_tokens,
            self.cache_read_input_tokens,
        )

    @property
    def cost(self) -> float:
        return cost_usd(self.usage)


@dataclass(slots=True)
class CostTracker:
    """Running dollar estimate over every agent; `reached` is the cost-cap stop condition."""

    cap_usd: float
    total_usd: float = 0.0
    #: Called once, the moment the running estimate first reaches the cap.
    on_reached: Callable[[], None] | None = None
    _fired: bool = False

    def add(self, usage: Usage) -> float:
        self.total_usd += cost_usd(usage)
        if self.reached and not self._fired:
            self._fired = True
            if self.on_reached is not None:
                self.on_reached()
        return self.total_usd

    @property
    def reached(self) -> bool:
        return self.total_usd >= self.cap_usd


@dataclass(slots=True)
class Recorder:
    out_dir: Path
    redact: Redactor
    agents: list[AgentSpec]
    cost: CostTracker
    echo: bool = True
    stats: dict[str, AgentStats] = field(init=False)
    _files: dict[str, IO[str]] = field(init=False, default_factory=dict)
    _log: IO[str] = field(init=False)

    def __post_init__(self) -> None:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.stats = {a.label: AgentStats(a) for a in self.agents}
        self._log = (self.out_dir / "harness.log").open("a", encoding="utf-8")

    # -- harness.log
    def log(self, level: str, message: str, now: datetime) -> None:
        line = self.redact(f"{now.isoformat()} {level:<5} {message}")
        self._log.write(line + "\n")
        self._log.flush()
        if self.echo:
            print(line, file=sys.stderr, flush=True)

    # -- JSONL
    def _write(self, name: str, record: dict[str, Any]) -> None:
        handle = self._files.get(name)
        if handle is None:
            handle = self._files[name] = (self.out_dir / name).open("a", encoding="utf-8")
        handle.write(self.redact(json.dumps(record, sort_keys=False, default=str)) + "\n")
        handle.flush()

    def token(self, agent: AgentSpec, record: dict[str, Any]) -> None:
        self._write(f"tokens-{agent.label}.jsonl", record)

    def belief(self, record: dict[str, Any]) -> None:
        self._write("beliefs.jsonl", record)

    def violation(self, record: dict[str, Any]) -> None:
        self._write("violations.jsonl", record)

    def wake(self, record: dict[str, Any]) -> None:
        self._write("wakes.jsonl", record)

    def close(self) -> None:
        for handle in (*self._files.values(), self._log):
            if not handle.closed:
                handle.flush()
                handle.close()
        self._files.clear()

    # -- summary.md
    def write_summary(self, *, reason: str, started: datetime, ended: datetime, wakes: int) -> None:
        rows = [self._row(s) for s in self.stats.values()]
        header = (
            "| agent | kind | wakes | LLM calls | tool calls | store fetches | publishes | "
            "violations | timeouts | skipped wakes | input | output | cache write | "
            "cache read | est. $ |"
        )
        lines = [
            "# Live-test summary",
            "",
            f"- Model: `{MODEL_ID}` (all agents)",
            f"- Stop reason: **{reason}**",
            f"- Started: {started.isoformat()}  Ended: {ended.isoformat()}  "
            f"({(ended - started).total_seconds():.0f}s, {wakes} wake(s))",
            f"- Estimated cost: **${self.cost.total_usd:.4f}** of cap ${self.cost.cap_usd:.2f}",
            f"- Prices (USD/MTok): input {PRICING.input_per_mtok}, "
            f"output {PRICING.output_per_mtok}, cache write {PRICING.cache_write_per_mtok}, "
            f"cache read {PRICING.cache_read_per_mtok}"
            f" - source: {PRICING.source}, as of {PRICING.as_of}",
            "",
            "## Per agent",
            "",
            header,
            "|" + "---|" * 15,
            *rows,
            "",
            "## AgentBoard agents vs independent agents (mean per agent)",
            "",
            *self._comparison(),
            "",
            "Token counts are the API `usage` fields summed over every LLM call; output includes "
            "any thinking tokens. A wake aborted by the turn timeout loses the usage of its "
            "in-flight call (not reported by the API), so those rows slightly under-count.",
            "",
        ]
        (self.out_dir / "summary.md").write_text(self.redact("\n".join(lines)), encoding="utf-8")

    @staticmethod
    def _row(s: AgentStats) -> str:
        return (
            f"| {s.spec.label} | {s.spec.kind} | {s.wakes} | {s.llm_calls} | {s.tool_calls} | "
            f"{s.store_fetches} | {s.publishes} | {s.violations} | {s.timeouts} | "
            f"{s.skipped} | {s.input_tokens} | {s.output_tokens} | "
            f"{s.cache_creation_input_tokens} | "
            f"{s.cache_read_input_tokens} | ${s.cost:.4f} |"
        )

    def _comparison(self) -> list[str]:
        out = [
            "| kind | agents | mean input | mean output | mean cache read | mean store fetches "
            "| mean est. $ |",
            "|---|---|---|---|---|---|---|",
        ]
        for kind in ("ab", "independent"):
            group = [s for s in self.stats.values() if s.spec.kind == kind]
            if not group:
                continue
            n = len(group)
            out.append(
                f"| {kind} | {n} | {sum(s.input_tokens for s in group) / n:.0f} | "
                f"{sum(s.output_tokens for s in group) / n:.0f} | "
                f"{sum(s.cache_read_input_tokens for s in group) / n:.0f} | "
                f"{sum(s.store_fetches for s in group) / n:.1f} | "
                f"${sum(s.cost for s in group) / n:.4f} |"
            )
        return out
