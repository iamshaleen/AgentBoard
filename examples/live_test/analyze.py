# ruff: noqa: PLR0912, PLR0915, PLR2004
"""`analyze`: turn one live-test run folder into the T-202 tables (F-12, DESIGN.md 4 and 6.2).

Deterministic and offline: it only reads the files of one run folder (LT-2 formats) and writes
`analysis.md` + `analysis.json` (or `analysis-FAKE.*` for a fake run). No LLM, no network, no
clock, no entropy source: the same folder gives byte-identical output. Every table row ends in a
`source` cell naming the raw file(s) its numbers come from, and the JSON carries the same list.

It reports numbers only (DESIGN.md D-4 / S-8): there are no thresholds, no pass/fail text and no
configuration for any. Reading the numbers against the business case is the owner's call.

Usage (repo root)::

    uv run python -m examples.live_test.analyze examples/live_test/runs/<ts>

Inputs (all but the first three are optional; a missing one skips the tables that need it):
`run.json`, `tokens-<agent>.jsonl`, `wakes.jsonl`, `beliefs.jsonl`, `violations.jsonl`,
`store-changes.jsonl` (the store change log, `run_start` marker = t0), `queue-samples.jsonl`,
`status-history-<slug>.json`, `whoami-<agent>-end.json`.

Definitions used by the tables (also printed in the report):

* usage mapping (DESIGN.md 9.4, the SDK's `GenerateContentResponseUsageMetadata`, generated tokens
  in `candidates_token_count`): `input_tokens` = uncached prompt,
  `cache_read_input_tokens` = cached prompt, `prompt_tokens_total` = both, `output_tokens`,
  `thinking_tokens` (own column, billed at the output rate), `total_tokens`;
  `cache_creation_input_tokens` is always 0 (implicit caching has no write charge).
* raw tokens = prompt total + output + thinking; fresh tokens = uncached input + output +
  thinking; cached = the cached part of the prompt; dollars from `PRICES` below (list prices,
  source and date). `usage_mismatch` = total != prompt + output + thinking + tool-use prompt, or
  prompt total != uncached + cached, recomputed per call.
* a turn = one model conversation = one `wakes.jsonl` line; its token rows are joined on
  `(agent, wake[, queue])`; its kind is the wake `kind`.
* a check = one store page fetched (`wakes.jsonl` `fetched`, else `beliefs.jsonl` `fetched_store`).
* goal truth comes from the store change log: price <= target and in stock.
* detected = first belief of an agent with `goal_met` equal to the new truth between the change and
  the next goal flip of that product; latency = belief time - change time. A belief that still
  shows the previous truth before the agent has shown the new one is *stale* (lag, not an error);
  a belief that contradicts the current truth after the agent showed it, or when the truth never
  flipped, is a *false positive* (goal_met true) or *false negative* (goal_met false).
* percentiles are nearest-rank; with n < 20 the p90 / p95 are close to the maximum.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from examples.live_test import profile

SCHEMA_VERSION: Final[int] = 1
TOKENS_PER_MTOK: Final[int] = 1_000_000
SECONDS_PER_HOUR: Final[int] = 3600
#: Page-weight sensitivity points (tokens per fetched page, DESIGN.md 4e).
#: Upper end of the consensus-scaled break-even scan (DESIGN 11.3).
SCALED_MAX_N: Final[int] = 50
SENSITIVITY_PAGE_TOKENS: Final[tuple[int, ...]] = (2_000, 10_000, 30_000)
#: Assumed page weight when the run folder allows no measurement (DESIGN.md 4e).
DEFAULT_PAGE_TOKENS: Final[int] = 10_000
#: Queue samples are taken every 10 s; a publish may precede the first sample of its lease.
SAMPLE_TOLERANCE_SECONDS: Final[float] = 15.0
#: A publish counts toward a lease up to this long after its expiry (clock jitter).
LEASE_GRACE_SECONDS: Final[float] = 5.0
MIN_PERCENTILE_N: Final[int] = 20
#: Rough characters per token, used only to cross-check page weight from `tool_result_chars`.
CHARS_PER_TOKEN: Final[int] = 4
#: Flags the harness writes into `summary.md`; they are surfaced as warnings when present.
SUMMARY_FLAGS: Final[tuple[str, ...]] = ("AGENT DEAF", "ARM DAMAGED", "cap overshoot")

TURN_KINDS: Final[tuple[str, ...]] = (
    "first",
    "turn",
    "state_change",
    "status_read",
    "independent",
)
ARM_AB: Final[str] = "ab"
ARM_IND: Final[str] = "independent"
UNATTRIBUTED: Final[str] = "unattributed"


@dataclass(frozen=True, slots=True)
class Prices:
    """USD per million tokens."""

    input_per_mtok: float
    output_per_mtok: float
    cache_write_per_mtok: float
    cache_read_per_mtok: float
    source: str
    as_of: str


#: `gemini-3.5-flash-lite` standard paid tier, USD per million tokens (DESIGN.md 9.5; Google AI
#: Studio pricing page, read 2026-10-07): input $0.30, output $2.50 **including thinking tokens**,
#: cached input $0.03. Implicit caching has no separate write charge, so `cache_write` (always 0
#: tokens) is priced like input. Re-check against the page before a real run;
#: `tests/test_livetest_analyze.py` pins these numbers to the harness's own `PRICING`.
PRICES: Final[Prices] = Prices(
    input_per_mtok=0.30,
    output_per_mtok=2.50,
    cache_write_per_mtok=0.30,
    cache_read_per_mtok=0.03,
    source=(
        "Google AI Studio pricing, gemini-3.5-flash-lite, standard paid tier "
        "(https://ai.google.dev/gemini-api/docs/pricing; output includes thinking tokens), "
        "DESIGN.md 9.5"
    ),
    as_of="2026-10-07",
)

#: Catalogue fallback (targets and initial state) if `examples.live_test.store.catalog` cannot be
#: imported; a test asserts it equals the catalogue.
_FALLBACK_CATALOG: Final[dict[str, tuple[int, int, int]]] = {
    # slug: (target_price_minor, initial_price_minor, initial_stock)
    "aurora-kettle": (6999, 8999, 12),
    "nimbus-lamp": (4499, 5999, 5),
}


class AnalyzeError(Exception):
    """The run folder is unusable (missing mandatory file, malformed JSON)."""


class RefusedError(AnalyzeError):
    """The run is fake or its mode cannot be established, and `--allow-fake` was not given."""


# ----------------------------------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------------------------------


def parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100); None for an empty sample."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return float(ordered[min(rank, len(ordered)) - 1])


def mean_or_none(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _div(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def find_key(obj: Any, names: Iterable[str]) -> Any:
    """First value whose key matches one of `names` (case-insensitive), searched breadth-first."""
    wanted = {n.lower() for n in names}
    queue: list[Any] = [obj]
    while queue:
        current = queue.pop(0)
        if isinstance(current, dict):
            for key, value in current.items():
                if isinstance(key, str) and key.lower() in wanted:
                    return value
            queue.extend(current.values())
        elif isinstance(current, list):
            queue.extend(current)
    return None


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                record = json.loads(text)
            except ValueError as exc:
                msg = f"{path.name}:{number}: not valid JSON ({exc})"
                raise AnalyzeError(msg) from exc
            if not isinstance(record, dict):
                msg = f"{path.name}:{number}: expected a JSON object"
                raise AnalyzeError(msg)
            rows.append(record)
    return rows


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        msg = f"{path.name}: not valid JSON ({exc})"
        raise AnalyzeError(msg) from exc


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    return int(value)


def _fetch_count(value: Any) -> int | None:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


# ----------------------------------------------------------------------------------------------
# token arithmetic
# ----------------------------------------------------------------------------------------------


@dataclass(slots=True)
class Tok:
    """Summed API usage (Gemini mapping, DESIGN.md 9.4)."""

    calls: int = 0
    input: int = 0  # uncached prompt tokens
    output: int = 0
    thinking: int = 0
    cache_write: int = 0  # always 0 with implicit caching; kept for the schema
    cache_read: int = 0  # cached prompt tokens
    tool_use: int = 0
    mismatches: int = 0

    def add(self, other: Tok) -> None:
        self.calls += other.calls
        self.input += other.input
        self.output += other.output
        self.thinking += other.thinking
        self.cache_write += other.cache_write
        self.cache_read += other.cache_read
        self.tool_use += other.tool_use
        self.mismatches += other.mismatches

    @property
    def prompt_total(self) -> int:
        return self.input + self.cache_write + self.cache_read

    @property
    def generated(self) -> int:
        """Output plus thinking: billed together at the output rate."""
        return self.output + self.thinking

    @property
    def raw(self) -> int:
        return self.prompt_total + self.generated + self.tool_use

    @property
    def fresh(self) -> int:
        return self.input + self.cache_write + self.generated + self.tool_use

    @property
    def usd(self) -> float:
        return (
            (self.input + self.tool_use) * PRICES.input_per_mtok
            + self.generated * PRICES.output_per_mtok
            + self.cache_write * PRICES.cache_write_per_mtok
            + self.cache_read * PRICES.cache_read_per_mtok
        ) / TOKENS_PER_MTOK

    @property
    def total_input(self) -> int:
        return self.prompt_total

    @property
    def cache_read_share(self) -> float | None:
        return _div(self.cache_read, self.prompt_total)


@dataclass(slots=True)
class TokenRow:
    agent: str
    arm: str | None
    wake: int | None
    round: int | None
    queue: str | None
    ts: datetime | None
    mode: str | None
    tok: Tok
    source: str
    wake_kind: str | None = None
    finish_reason: str | None = None
    attempt: int = 1
    duration_ms: float | None = None
    pacer_wait_ms: float = 0.0


@dataclass(slots=True)
class Turn:
    """One model turn (one `wakes.jsonl` line, or token rows that matched no wake line)."""

    agent: str
    arm: str
    wake: int | None
    kind: str
    queue: str | None
    outcome: str
    wall_ms: float | None
    fetched: int
    rows: list[TokenRow]
    ts: datetime | None
    attributed: bool
    #: Time the turn waited at the harness's shared pacer (wake `pacer_wait_ms`).
    pacer_wait_ms: float | None = None
    #: Time the turn waited at its agent's turn gate (wake `gate_wait_ms`, T-216); absent = 0.
    gate_wait_ms: float | None = None
    #: For `turn`-kind turns: `regular` or `verification` (wake `turn_kind`); absent = unknown.
    turn_kind: str | None = None

    @property
    def has_model_call(self) -> bool:
        """The turn reached the model. Turns that did not (`superseded`, `preempted` before a call,
        `coalesced`, `skipped_backlog`, `lease_expired_waiting`) stay in the outcomes table but
        are left out of every per-turn table: a zero would drag the means down."""
        return bool(self.rows)

    @property
    def pacer_ms(self) -> float:
        """Pacer wait of the turn: the wake line's total, else the sum over its token rows."""
        if self.pacer_wait_ms is not None:
            return self.pacer_wait_ms
        return float(sum(r.pacer_wait_ms for r in self.rows))

    @property
    def model_time_ms(self) -> float | None:
        """Turn time without the pacer wait (what the lease budget and the p95 are about)."""
        return None if self.wall_ms is None else max(self.wall_ms - self.pacer_ms, 0.0)

    @property
    def tok(self) -> Tok:
        total = Tok()
        for row in self.rows:
            total.add(row.tok)
        return total

    @property
    def rounds(self) -> int:
        return len(self.rows)


@dataclass(slots=True)
class Transition:
    tid: str
    slug: str
    ts: datetime
    offset_s: float
    price_minor: int
    stock_count: int
    in_stock: bool
    truth_before: bool
    truth_after: bool
    kind: str  # onset | loss | decoy | no_goal_change
    window_end: datetime | None = None


@dataclass(slots=True)
class Belief:
    agent: str
    slug: str
    ts: datetime
    goal_met: bool
    source: str | None
    published: bool | None


@dataclass(slots=True)
class RunData:
    path: Path
    run_json: dict[str, Any] | None
    token_rows: list[TokenRow]
    wakes: list[dict[str, Any]]
    beliefs: list[dict[str, Any]]
    violations: list[dict[str, Any]]
    change_log: list[dict[str, Any]] | None
    change_log_name: str | None
    queue_samples: list[dict[str, Any]] | None
    tool_calls: list[dict[str, Any]]
    status_history: dict[str, list[dict[str, Any]]]
    whoami: dict[str, dict[str, Any]]
    inputs: list[Path]
    incomplete_history: list[str]
    rate_limits: list[dict[str, Any]]


# ----------------------------------------------------------------------------------------------
# loading
# ----------------------------------------------------------------------------------------------


def _arm_from_label(label: str) -> str:
    return ARM_IND if label.lower().startswith("ind") else ARM_AB


def _row_usage(record: dict[str, Any]) -> Tok:
    """One token row -> `Tok`, with the per-call consistency check (`usage_mismatch`)."""
    tok = Tok(
        calls=1,
        input=_as_int(record.get("input_tokens")),
        output=_as_int(record.get("output_tokens")),
        thinking=_as_int(record.get("thinking_tokens")),
        cache_write=_as_int(record.get("cache_creation_input_tokens")),
        cache_read=_as_int(record.get("cache_read_input_tokens")),
        tool_use=_as_int(record.get("tool_use_prompt_tokens")),
    )
    bad = record.get("usage_mismatch") is True
    prompt, total = record.get("prompt_tokens_total"), record.get("total_tokens")
    if _as_int(prompt) != tok.prompt_total and _is_number(prompt):
        bad = True
    if _as_int(total) != tok.prompt_total + tok.generated + tok.tool_use and _is_number(total):
        bad = True
    tok.mismatches = 1 if bad else 0
    return tok


def _load_token_rows(path: Path) -> list[TokenRow]:
    rows: list[TokenRow] = []
    fallback_agent = path.name.removeprefix("tokens-").removesuffix(".jsonl")
    for record in read_jsonl(path):
        kind = record.get("kind")
        arm = kind if kind in {ARM_AB, ARM_IND} else None
        wake = record.get("wake")
        rnd = record.get("round")
        queue = record.get("queue")
        mode = record.get("mode")
        rows.append(
            TokenRow(
                agent=str(record.get("agent") or fallback_agent),
                arm=arm,
                wake=wake if isinstance(wake, int) and not isinstance(wake, bool) else None,
                round=rnd if isinstance(rnd, int) and not isinstance(rnd, bool) else None,
                queue=queue if isinstance(queue, str) else None,
                ts=parse_ts(record.get("ts")),
                mode=mode if isinstance(mode, str) else None,
                wake_kind=record.get("wake_kind")
                if isinstance(record.get("wake_kind"), str)
                else None,
                tok=_row_usage(record),
                finish_reason=(
                    record.get("finish_reason")
                    if isinstance(record.get("finish_reason"), str)
                    else None
                ),
                attempt=_as_int(record.get("attempt")) or 1,
                duration_ms=(
                    float(record["duration_ms"]) if _is_number(record.get("duration_ms")) else None
                ),
                pacer_wait_ms=float(_as_int(record.get("pacer_wait_ms"))),
                source=path.name,
            )
        )
    return rows


def _history_items(payload: Any) -> list[dict[str, Any]]:
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def load_run(path: Path, *, change_log: Path | None = None) -> RunData:
    if not path.is_dir():
        msg = f"{path} is not a directory"
        raise AnalyzeError(msg)
    inputs: list[Path] = []

    def mark(file: Path) -> Path:
        inputs.append(file)
        return file

    run_json: dict[str, Any] | None = None
    run_file = path / "run.json"
    if run_file.is_file():
        loaded = read_json(mark(run_file))
        run_json = loaded if isinstance(loaded, dict) else None

    token_files = sorted(path.glob("tokens-*.jsonl"))
    if not token_files:
        msg = f"no tokens-<agent>.jsonl in {path}"
        raise AnalyzeError(msg)
    token_rows: list[TokenRow] = []
    for file in token_files:
        token_rows.extend(_load_token_rows(mark(file)))

    wakes_file = path / "wakes.jsonl"
    if not wakes_file.is_file():
        msg = f"no wakes.jsonl in {path}"
        raise AnalyzeError(msg)
    wakes = read_jsonl(mark(wakes_file))

    def optional_jsonl(name: str) -> list[dict[str, Any]] | None:
        file = path / name
        return read_jsonl(mark(file)) if file.is_file() else None

    beliefs = optional_jsonl("beliefs.jsonl") or []
    violations = optional_jsonl("violations.jsonl") or []
    queue_samples = optional_jsonl("queue-samples.jsonl")
    tool_calls = optional_jsonl("tool-calls.jsonl") or []
    rate_limits = optional_jsonl("rate-limits.jsonl") or []
    summary_file = path / "summary.md"
    if summary_file.is_file():
        mark(summary_file)
    preflight = path / "preflight.json"
    if preflight.is_file():
        mark(preflight)

    log_file = change_log
    if log_file is None:
        candidates = sorted(path.glob("store-changes*.jsonl"))
        log_file = candidates[0] if candidates else None
    change_rows = read_jsonl(mark(log_file)) if log_file and log_file.is_file() else None

    history: dict[str, list[dict[str, Any]]] = {}
    incomplete_history: list[str] = []
    for file in sorted(path.glob("status-history-*.json")):
        slug = file.name.removeprefix("status-history-").removesuffix(".json")
        payload = read_json(mark(file))
        history[slug] = _history_items(payload)
        if isinstance(payload, dict) and payload.get("complete") is False:
            incomplete_history.append(slug)
    whoami: dict[str, dict[str, Any]] = {}
    for file in sorted(path.glob("whoami-*-end.json")):
        label = file.name.removeprefix("whoami-").removesuffix("-end.json")
        payload = read_json(mark(file))
        if isinstance(payload, dict):
            whoami[label] = payload
    return RunData(
        path=path,
        run_json=run_json,
        token_rows=token_rows,
        wakes=wakes,
        beliefs=beliefs,
        violations=violations,
        change_log=change_rows,
        change_log_name=log_file.name if log_file and change_rows is not None else None,
        queue_samples=queue_samples,
        tool_calls=tool_calls,
        status_history=history,
        whoami=whoami,
        inputs=inputs,
        incomplete_history=incomplete_history,
        rate_limits=rate_limits,
    )


# ----------------------------------------------------------------------------------------------
# mode watermark
# ----------------------------------------------------------------------------------------------


def run_mode(data: RunData) -> str:
    """`REAL`, `FAKE` (any fake marker anywhere) or `UNKNOWN` (no marker at all)."""
    markers: list[str] = []
    if data.run_json is not None:
        mode = find_key(data.run_json, ["mode"])
        if isinstance(mode, str):
            markers.append(mode)
    markers.extend(row.mode for row in data.token_rows if row.mode)
    if any("fake" in m.lower() for m in markers):
        return "FAKE"
    if markers and all("real" in m.lower() for m in markers):
        return "REAL"
    return "UNKNOWN"


# ----------------------------------------------------------------------------------------------
# turns
# ----------------------------------------------------------------------------------------------


def _agent_arms(data: RunData) -> dict[str, str]:
    arms: dict[str, str] = {}
    for row in data.token_rows:
        if row.arm and row.agent not in arms:
            arms[row.agent] = row.arm
    for wake in data.wakes:
        agent = wake.get("agent")
        if isinstance(agent, str) and agent not in arms and wake.get("kind") == ARM_IND:
            arms[agent] = ARM_IND
    if data.run_json is not None:
        declared = find_key(data.run_json, ["arms"])
        if isinstance(declared, dict):
            for arm_name, members in declared.items():
                if isinstance(members, list) and isinstance(arm_name, str):
                    arm = ARM_IND if arm_name.lower().startswith("ind") else ARM_AB
                    for label in members:
                        if isinstance(label, str):
                            arms.setdefault(label, arm)
    names = {r.agent for r in data.token_rows} | {
        w["agent"] for w in data.wakes if isinstance(w.get("agent"), str)
    }
    for label in names:
        arms.setdefault(label, _arm_from_label(label))
    return arms


def _belief_fetches(data: RunData) -> dict[tuple[str, int], set[str]]:
    seen: dict[tuple[str, int], set[str]] = defaultdict(set)
    for record in data.beliefs:
        wake = record.get("wake")
        if record.get("fetched_store") is True and isinstance(wake, int):
            seen[(str(record.get("agent")), wake)].add(str(record.get("slug")))
    return seen


def build_turns(data: RunData) -> tuple[list[Turn], int, int]:
    """Join wakes and token rows. Returns (turns, unattributed rows, ambiguous rows)."""
    arms = _agent_arms(data)
    belief_fetches = _belief_fetches(data)
    keyed: dict[tuple[str, int | None, str | None], list[Turn]] = defaultdict(list)
    by_wake: dict[tuple[str, int | None], list[Turn]] = defaultdict(list)
    turns: list[Turn] = []
    skipped = 0
    for wake in data.wakes:
        agent = wake.get("agent")
        if not isinstance(agent, str):
            continue
        outcome = str(wake.get("outcome", "unknown"))
        if outcome == "skipped":
            skipped += 1
            continue
        number = wake.get("wake") if isinstance(wake.get("wake"), int) else None
        queue = wake.get("queue") if isinstance(wake.get("queue"), str) else None
        kind = str(wake.get("kind", UNATTRIBUTED))
        fetched = _fetch_count(wake.get("fetched"))
        if fetched is None:
            fetched = _fetch_count(wake.get("store_fetches"))
        if fetched is None:
            fetched = len(belief_fetches.get((agent, number or -1), set()))
        wall = wake.get("wall_ms")
        turn = Turn(
            agent=agent,
            arm=ARM_IND if kind == ARM_IND else arms.get(agent, _arm_from_label(agent)),
            wake=number,
            kind=kind,
            queue=queue,
            outcome=outcome,
            wall_ms=float(wall) if isinstance(wall, int | float) else None,
            pacer_wait_ms=(
                float(wake["pacer_wait_ms"]) if _is_number(wake.get("pacer_wait_ms")) else None
            ),
            gate_wait_ms=(
                float(wake["gate_wait_ms"]) if _is_number(wake.get("gate_wait_ms")) else None
            ),
            fetched=fetched,
            rows=[],
            ts=parse_ts(wake.get("ts")),
            attributed=True,
            turn_kind=wake["turn_kind"] if isinstance(wake.get("turn_kind"), str) else None,
        )
        turns.append(turn)
        keyed[(agent, number, queue)].append(turn)
        by_wake[(agent, number)].append(turn)
    unattributed = 0
    ambiguous = 0
    orphans: dict[tuple[str, int | None], Turn] = {}
    for row in data.token_rows:
        target: Turn | None = None
        candidates = keyed.get((row.agent, row.wake, row.queue)) if row.queue else None
        if not candidates:
            candidates = by_wake.get((row.agent, row.wake))
        if candidates:
            target = candidates[0]
            if len(candidates) > 1 and not row.queue:
                ambiguous += 1
        else:
            unattributed += 1
            key = (row.agent, row.wake)
            target = orphans.get(key)
            if target is None:
                target = orphans[key] = Turn(
                    agent=row.agent,
                    arm=row.arm or arms.get(row.agent, _arm_from_label(row.agent)),
                    wake=row.wake,
                    kind=row.wake_kind or UNATTRIBUTED,
                    queue=row.queue,
                    outcome="unknown",
                    wall_ms=None,
                    fetched=0,
                    rows=[],
                    ts=row.ts,
                    attributed=False,
                )
                turns.append(target)
        target.rows.append(row)
    for turn in turns:
        turn.rows.sort(key=lambda r: (r.round if r.round is not None else 0))
    turns.sort(key=lambda t: (t.agent, t.wake if t.wake is not None else -1, t.queue or ""))
    return turns, unattributed, ambiguous


# ----------------------------------------------------------------------------------------------
# store change log: truth and transitions
# ----------------------------------------------------------------------------------------------


def _catalog() -> dict[str, tuple[int, int, int]]:
    try:
        from examples.live_test.store.catalog import PRODUCTS

        return {
            p.slug: (p.target_price_minor, p.initial_price_minor, p.initial_stock) for p in PRODUCTS
        }
    except ImportError:
        return dict(_FALLBACK_CATALOG)


def _goal(price: int, stock: int, target: int) -> bool:
    return price <= target and stock > 0


def build_transitions(
    change_log: list[dict[str, Any]], targets: dict[str, int], initial: dict[str, tuple[int, int]]
) -> tuple[datetime | None, list[Transition], list[str]]:
    """Return (t0, transitions after `run_start`, notes). `run_start` (last one) is t0."""
    notes: list[str] = []
    entries = [(ts, rec) for rec in change_log if (ts := parse_ts(rec.get("ts"))) is not None]
    entries.sort(key=lambda pair: pair[0])
    starts = [ts for ts, rec in entries if rec.get("source") == "run_start"]
    t0 = starts[-1] if starts else None
    if len(starts) > 1:
        notes.append(f"{len(starts)} run_start markers in the change log; the last one is t0")
    if t0 is None:
        notes.append("no run_start marker in the change log; transition times are not anchored")
        return None, [], notes
    state: dict[str, tuple[int, int]] = dict(initial)
    transitions: list[Transition] = []
    for ts, rec in entries:
        if ts < t0:
            continue
        slug = rec.get("slug")
        if not isinstance(slug, str) or rec.get("changed") is False:
            continue
        price, stock = rec.get("price_minor"), rec.get("stock_count")
        if not isinstance(price, int) or not isinstance(stock, int):
            continue
        if rec.get("source") == "reset":
            state[slug] = (price, stock)
            continue
        if rec.get("source") == "run_start":
            continue
        target = targets.get(slug)
        if target is None:
            notes.append(f"no target price for {slug}; its changes are not scored")
            continue
        before_price, before_stock = state.get(slug, (price, stock))
        truth_before = _goal(before_price, before_stock, target)
        truth_after = _goal(price, stock, target)
        if truth_after != truth_before:
            kind = "onset" if truth_after else "loss"
        elif price <= target and stock == 0:
            kind = "decoy"
        else:
            kind = "no_goal_change"
        state[slug] = (price, stock)
        transitions.append(
            Transition(
                tid="",
                slug=slug,
                ts=ts,
                offset_s=(ts - t0).total_seconds(),
                price_minor=price,
                stock_count=stock,
                in_stock=stock > 0,
                truth_before=truth_before,
                truth_after=truth_after,
                kind=kind,
            )
        )
    for index, transition in enumerate(transitions, start=1):
        transition.tid = f"C{index}"
    flips: dict[str, list[Transition]] = defaultdict(list)
    for transition in transitions:
        if transition.kind in {"onset", "loss"}:
            flips[transition.slug].append(transition)
    for slug_flips in flips.values():
        for current, following in zip(slug_flips, [*slug_flips[1:], None], strict=True):
            current.window_end = following.ts if following else None
    return t0, transitions, notes


def truth_at(
    transitions: Sequence[Transition], slug: str, when: datetime, initial_truth: bool
) -> tuple[bool, datetime | None]:
    """Goal truth of `slug` at `when` and the time of the last flip at or before it (or None)."""
    truth, last_flip = initial_truth, None
    for transition in transitions:
        if transition.slug != slug or transition.kind not in {"onset", "loss"}:
            continue
        if transition.ts <= when:
            truth, last_flip = transition.truth_after, transition.ts
    return truth, last_flip


# ----------------------------------------------------------------------------------------------
# detection
# ----------------------------------------------------------------------------------------------


@dataclass(slots=True)
class Detection:
    transition: Transition
    agent: str
    detected: bool
    belief: Belief | None
    latency_s: float | None
    note: str
    #: Latency of the first matching belief of each source (`llm`, `code`), so model beliefs and
    #: code-read beliefs are never pooled in one number (CR-LT-30).
    latency_by_source: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class AgentQuality:
    agent: str
    false_positive: int = 0
    false_negative: int = 0
    stale: int = 0
    correct: int = 0
    llm_beliefs: int = 0
    code_beliefs: int = 0


def _beliefs_by_agent(data: RunData, t0: datetime | None) -> dict[str, list[Belief]]:
    out: dict[str, list[Belief]] = defaultdict(list)
    for record in data.beliefs:
        ts = parse_ts(record.get("ts"))
        agent, slug, goal = record.get("agent"), record.get("slug"), record.get("goal_met")
        if ts is None or not isinstance(agent, str) or not isinstance(slug, str):
            continue
        if not isinstance(goal, bool) or (t0 is not None and ts < t0):
            continue
        source = record.get("source")
        published = record.get("published")
        out[agent].append(
            Belief(
                agent=agent,
                slug=slug,
                ts=ts,
                goal_met=goal,
                source=source if isinstance(source, str) else None,
                published=published if isinstance(published, bool) else None,
            )
        )
    for beliefs in out.values():
        beliefs.sort(key=lambda b: (b.ts, b.slug))
    return out


def evaluate_detection(
    beliefs: dict[str, list[Belief]],
    transitions: Sequence[Transition],
    initial_truth: dict[str, bool],
    data_end: datetime | None,
    agents: Sequence[str],
) -> tuple[list[Detection], dict[str, AgentQuality]]:
    detections: list[Detection] = []
    quality: dict[str, AgentQuality] = {a: AgentQuality(a) for a in agents}
    for agent in agents:
        agent_beliefs = beliefs.get(agent, [])
        for transition in transitions:
            if transition.kind not in {"onset", "loss"}:
                continue
            end = transition.window_end or data_end
            prior = [b for b in agent_beliefs if b.slug == transition.slug and b.ts < transition.ts]
            if prior and prior[-1].goal_met == transition.truth_after:
                detections.append(
                    Detection(transition, agent, False, None, None, "already_correct")
                )
                continue
            matching = [
                b
                for b in agent_beliefs
                if b.slug == transition.slug
                and b.ts >= transition.ts
                and (end is None or b.ts < end)
                and b.goal_met == transition.truth_after
            ]
            if not matching:
                detections.append(Detection(transition, agent, False, None, None, "missed"))
                continue
            hit = matching[0]
            by_source: dict[str, float] = {}
            for b in matching:
                if b.source in {"llm", "code"} and b.source not in by_source:
                    by_source[b.source] = (b.ts - transition.ts).total_seconds()
            latency = (hit.ts - transition.ts).total_seconds()
            detections.append(Detection(transition, agent, True, hit, latency, "", by_source))
        q = quality[agent]
        for belief in agent_beliefs:
            if belief.source == "code":
                q.code_beliefs += 1
            elif belief.source == "llm":
                q.llm_beliefs += 1
            truth, last_flip = truth_at(
                transitions, belief.slug, belief.ts, initial_truth.get(belief.slug, False)
            )
            if belief.goal_met == truth:
                q.correct += 1
                continue
            acknowledged = last_flip is not None and any(
                b.slug == belief.slug and last_flip <= b.ts < belief.ts and b.goal_met == truth
                for b in agent_beliefs
            )
            if last_flip is not None and not acknowledged:
                q.stale += 1
            elif belief.goal_met:
                q.false_positive += 1
            else:
                q.false_negative += 1
    return detections, quality


# ----------------------------------------------------------------------------------------------
# model: per-user cost, break-even, page-weight sensitivity
# ----------------------------------------------------------------------------------------------

Metric = str  # "raw" | "fresh" | "usd"
METRICS: Final[tuple[Metric, ...]] = ("raw", "fresh", "usd")


def turn_metric(turn: Turn, metric: Metric, *, page: int | None, measured_page: float) -> float:
    """Metric of one turn, optionally re-priced at `page` tokens per fetched page.

    Assumption (labelled in the report): a page fetched in a turn is exposed in every later round
    of that turn (`rounds - 1` times): once as new uncached input and then, assuming implicit
    caching hits (not guaranteed, DESIGN.md 9.5), as cached reads.
    """
    tok = turn.tok
    base = {"raw": float(tok.raw), "fresh": float(tok.fresh), "usd": tok.usd}[metric]
    if page is None or turn.fetched <= 0:
        return base
    delta = (page - measured_page) * turn.fetched
    exposures = max(turn.rounds - 1, 1)
    if metric == "raw":
        return base + delta * exposures
    if metric == "fresh":
        return base + delta
    price = (PRICES.input_per_mtok + (exposures - 1) * PRICES.cache_read_per_mtok) / TOKENS_PER_MTOK
    return base + delta * price


def measure_page_tokens(turns: Sequence[Turn]) -> tuple[float | None, int]:
    """Median tokens per fetched page, from usage growth inside fetching turns.

    Growth of the input side from round to round, minus the previous round's output and thinking
    (the whole response is resent, thought signatures included), is what the tool results
    added; summed over a turn and divided by its fetches it is an upper-bound
    estimate (small tool results are included).
    """
    estimates: list[float] = []
    for turn in turns:
        if turn.fetched <= 0 or turn.rounds < 2:
            continue
        added = 0
        for earlier, later in zip(turn.rows, turn.rows[1:], strict=False):
            grown = later.tok.total_input - earlier.tok.total_input
            added += max(grown - earlier.tok.generated, 0)
        estimates.append(added / turn.fetched)
    if not estimates:
        return None, 0
    return percentile(estimates, 50), len(estimates)


@dataclass(slots=True)
class ModelParams:
    n_ab: int
    n_ind: int
    independent_user: float | None
    fetch_fleet: float | None
    agent_overhead: float | None
    idle_wake: float | None
    idle_wakes_per_control: float | None
    #: Fleet fetch cost split into regular / verification `turn`s (consensus scaling, DESIGN 11.3).
    fetch_regular: float | None = None
    fetch_verification: float | None = None
    verification_turns: int = 0
    #: Agrees a round needs at the run's N (`profile.consensus_required_for(n_ab)`).
    q_run: int = 0


def _label_key(label: str) -> tuple[int, str, int, str]:
    """Natural order of agent labels: `ab-2` before `ab-10`, AgentBoard before independent."""
    match = re.fullmatch(r"(.*?)-(\d+)", label)
    prefix, number = (match.group(1), int(match.group(2))) if match else (label, 0)
    return ({"ab": 0, "ind": 1}.get(prefix, 2), prefix, number, label)


def model_params(
    turns: Sequence[Turn],
    agents_by_arm: dict[str, list[str]],
    headline: list[str],
    control: list[str],
    metric: Metric,
    *,
    page: int | None,
    measured_page: float,
) -> ModelParams:
    def value(turn: Turn) -> float:
        return turn_metric(turn, metric, page=page, measured_page=measured_page)

    ab_agents = agents_by_arm.get(ARM_AB, [])
    ind_agents = agents_by_arm.get(ARM_IND, [])
    by_agent: dict[str, list[Turn]] = defaultdict(list)
    for turn in turns:
        if turn.has_model_call:  # a turn that never reached the model costs and counts nothing
            by_agent[turn.agent].append(turn)
    independent_user = mean_or_none([sum(value(t) for t in by_agent[a]) for a in ind_agents])
    fleet_turns = [t for a in ab_agents for t in by_agent[a] if t.kind == "turn"]
    fetch_fleet = sum(value(t) for t in fleet_turns) if ab_agents else None
    verification = [t for t in fleet_turns if t.turn_kind == "verification"]
    fetch_verification = sum(value(t) for t in verification) if ab_agents else None
    fetch_regular = (
        fetch_fleet - fetch_verification
        if fetch_fleet is not None and fetch_verification is not None
        else None
    )
    overhead = mean_or_none(
        [
            sum(value(t) for t in by_agent[a] if t.kind not in {"turn", "status_read"})
            for a in headline
        ]
    )
    idle_turns = [t for a in control for t in by_agent[a] if t.kind == "status_read"]
    idle_wake = mean_or_none([value(t) for t in idle_turns])
    idle_per_control = mean_or_none(
        [float(sum(1 for t in by_agent[a] if t.kind == "status_read")) for a in control]
    )
    return ModelParams(
        n_ab=len(ab_agents),
        n_ind=len(ind_agents),
        independent_user=independent_user,
        fetch_fleet=fetch_fleet,
        agent_overhead=overhead,
        idle_wake=idle_wake,
        idle_wakes_per_control=idle_per_control,
        fetch_regular=fetch_regular,
        fetch_verification=fetch_verification,
        verification_turns=len(verification),
        q_run=profile.consensus_required_for(len(ab_agents)),
    )


def ab_user_cost_scaled(params: ModelParams, n: int, *, ungated: bool) -> float | None:
    """Like `ab_user_cost`, but the verification part of the fleet fetch cost scales with the
    agrees a round needs at N: T(N) = T_regular + T_verification x q(N) / q(run). None without
    verification turns or a consensus round at the run's N (nothing to scale)."""
    if params.fetch_regular is None or params.fetch_verification is None:
        return None
    if params.verification_turns <= 0 or params.q_run <= 0:
        return None
    if params.agent_overhead is None:
        return None
    fleet = params.fetch_regular + params.fetch_verification * (
        profile.consensus_required_for(n) / params.q_run
    )
    cost = fleet / n + params.agent_overhead
    if ungated:
        if params.idle_wake is None or params.idle_wakes_per_control is None:
            return None
        cost += params.idle_wake * params.idle_wakes_per_control
    return cost


def scaled_break_even(
    params: ModelParams, independent_user: float | None, *, ungated: bool
) -> int | None:
    """Smallest N in 1..SCALED_MAX_N whose consensus-scaled AgentBoard cost is at or below the
    independent user's; None (`n/a`) when nothing can be scaled or no N gets there."""
    if independent_user is None:
        return None
    for n in range(1, SCALED_MAX_N + 1):
        cost = ab_user_cost_scaled(params, n, ungated=ungated)
        if cost is None:
            return None
        if cost <= independent_user:
            return n
    return None


def ab_user_cost(params: ModelParams, n: float, *, ungated: bool) -> float | None:
    """Model: tokens per AgentBoard user = fleet fetch cost / N + overhead [+ idle wakes]."""
    if params.fetch_fleet is None or params.agent_overhead is None:
        return None
    cost = params.fetch_fleet / n + params.agent_overhead
    if ungated:
        if params.idle_wake is None or params.idle_wakes_per_control is None:
            return None
        cost += params.idle_wake * params.idle_wakes_per_control
    return cost


def break_even(
    fetch_fleet: float, overhead: float, independent_user: float
) -> tuple[int | None, float | None]:
    """Smallest group size N with fetch_fleet / N + overhead <= independent_user.

    Returns (N*, continuous N). N* is None when the per-agent overhead alone already costs at least
    as much as an independent user (AgentBoard never wins at any N).
    """
    margin = independent_user - overhead
    if margin <= 0:
        return None, None
    continuous = fetch_fleet / margin
    return max(1, math.ceil(continuous - 1e-12)), continuous


# ----------------------------------------------------------------------------------------------
# table plumbing
# ----------------------------------------------------------------------------------------------


@dataclass(slots=True)
class Table:
    key: str
    title: str
    columns: list[str]
    rows: list[list[Any]]
    notes: list[str]


def _cell(column: str, value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        if "$" in column:
            return f"{value:.4f}"
        return f"{value:.1f}" if abs(value) < 1000 else f"{value:,.0f}"
    if isinstance(value, int):
        return f"{value:,}" if abs(value) >= 10000 else str(value)
    return str(value).replace("|", "\\|")


def render_table(table: Table) -> str:
    lines = [f"### {table.title}", ""]
    lines.append("| " + " | ".join(table.columns) + " |")
    lines.append("|" + "---|" * len(table.columns))
    usd_prefixes = (
        "independent per user",
        "AgentBoard fleet fetch",
        "per-agent overhead",
        "cost per idle",
        "regular fetch cost",
        "verification fetch cost",
    )
    for row in table.rows:
        usd_row = table.key == "break_even" and row[0] == "$"
        cells = [
            _cell("$" if usd_row and c.startswith(usd_prefixes) else c, v)
            for c, v in zip(table.columns, row, strict=True)
        ]
        lines.append("| " + " | ".join(cells) + " |")
    if not table.rows:
        lines.append("| " + " | ".join("n/a" for _ in table.columns) + " |")
    for note in table.notes:
        lines.extend(["", f"_{note}_"])
    lines.append("")
    return "\n".join(lines)


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 6)
    return value


def table_json(table: Table) -> dict[str, Any]:
    source_index = table.columns.index("source") if "source" in table.columns else None
    rows: list[dict[str, Any]] = []
    for row in table.rows:
        record = {c: _round(v) for c, v in zip(table.columns, row, strict=True)}
        if source_index is not None:
            record["source"] = [s.strip() for s in str(row[source_index]).split(",") if s.strip()]
        rows.append(record)
    return {
        "key": table.key,
        "title": table.title,
        "columns": table.columns,
        "rows": rows,
        "notes": table.notes,
    }


def _sources(*names: str | None) -> str:
    return ", ".join(sorted({n for n in names if n}))


# ----------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------


@dataclass(slots=True)
class Report:
    mode: str
    run_id: str
    tables: list[Table]
    warnings: list[str]
    model: dict[str, Any]
    inputs: list[dict[str, Any]]
    prices: Prices


def _offset(ts: datetime | None, t0: datetime | None) -> float | None:
    return (ts - t0).total_seconds() if ts is not None and t0 is not None else None


def _tok_row(tok: Tok) -> list[Any]:
    return [
        tok.prompt_total, tok.input, tok.cache_read, tok.output, tok.thinking,
        tok.raw, tok.fresh, tok.usd,
    ]  # fmt: skip


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _sum_tok(by_agent: dict[str, Tok], members: Iterable[str]) -> Tok:
    total = Tok()
    for member in members:
        total.add(by_agent[member])
    return total


def _turn_tok(turns: Iterable[Turn]) -> Tok:
    total = Tok()
    for turn in turns:
        total.add(turn.tok)
    return total


@dataclass(slots=True)
class Ctx:
    """Everything the table builders share (derived once from the run folder)."""

    data: RunData
    mode: str
    run_id: str
    turns: list[Turn]
    arms: dict[str, str]
    agents: list[str]
    agents_by_arm: dict[str, list[str]]
    headline: list[str]
    control: list[str]
    role: dict[str, str]
    by_agent: dict[str, Tok]
    turns_by_agent: dict[str, int]
    kinds_seen: list[str]
    t0: datetime | None
    transitions: list[Transition]
    run_targets: dict[str, int]
    initial: dict[str, tuple[int, int]]
    log_name: str | None
    planned: float | None
    observed: float | None
    duration: float | None
    duration_basis: str
    scale: float | None
    measured_f: float | None
    f_samples: int
    page_f: float
    params: dict[str, ModelParams]
    warnings: list[str]
    detections: list[Detection]
    quality: dict[str, AgentQuality]

    def extrapolate(self, value: float | None) -> float | None:
        return None if value is None or self.scale is None else value * self.scale


def _run_length(
    data: RunData, observed: float | None, override: float | None
) -> tuple[float | None, str, float | None]:
    planned: float | None = None
    if data.run_json is not None:
        seconds = find_key(data.run_json, ["run_seconds"])
        minutes = find_key(data.run_json, ["run_minutes"])
        if _is_number(seconds):
            planned = float(seconds)
        elif _is_number(minutes):
            planned = float(minutes) * 60
    if override:
        return override, "--duration-seconds", planned
    if planned:
        return planned, "run.json run length", planned
    return observed, "observed span (last event - t0)", planned


def _prepare(data: RunData, targets: dict[str, int] | None, override: float | None) -> Ctx:
    warnings: list[str] = []
    mode = run_mode(data)
    turns, unattributed, ambiguous = build_turns(data)
    arms = _agent_arms(data)
    agents = sorted({t.agent for t in turns} | {r.agent for r in data.token_rows}, key=_label_key)
    agents_by_arm: dict[str, list[str]] = {ARM_AB: [], ARM_IND: []}
    for agent in agents:
        agents_by_arm[arms.get(agent, _arm_from_label(agent))].append(agent)
    control = [
        a
        for a in agents_by_arm[ARM_AB]
        if any(t.agent == a and t.kind == "status_read" for t in turns)
    ]
    headline = [a for a in agents_by_arm[ARM_AB] if a not in control] or agents_by_arm[ARM_AB]
    role = {a: "independent" for a in agents_by_arm[ARM_IND]}
    role.update({a: "agentboard control (status reads)" for a in control if a not in headline})
    role.update({a: "agentboard headline" for a in headline})
    by_agent: dict[str, Tok] = defaultdict(Tok)
    turns_by_agent: dict[str, int] = defaultdict(int)
    for turn in turns:
        by_agent[turn.agent].add(turn.tok)
        turns_by_agent[turn.agent] += 1
    kinds_seen = [k for k in TURN_KINDS if any(t.kind == k for t in turns)]
    kinds_seen += sorted({t.kind for t in turns} - set(TURN_KINDS))

    catalog = _catalog()
    run_targets = {slug: values[0] for slug, values in catalog.items()}
    run_targets.update(targets or {})
    initial = {slug: (values[1], values[2]) for slug, values in catalog.items()}
    t0: datetime | None = None
    transitions: list[Transition] = []
    if data.change_log is not None:
        t0, transitions, notes = build_transitions(data.change_log, run_targets, initial)
        warnings.extend(notes)
    else:
        warnings.append("no store change log (store-changes*.jsonl): detection tables skipped")
    if t0 is None and data.run_json is not None:
        t0 = parse_ts(find_key(data.run_json, ["t0"]))

    stamps = (
        [t.ts for t in turns]
        + [r.ts for r in data.token_rows]
        + [parse_ts(b.get("ts")) for b in data.beliefs]
    )
    event_times = [ts for ts in stamps if ts is not None]
    data_end = max(event_times) if event_times else None
    observed = _offset(data_end, t0)
    duration, basis, planned = _run_length(data, observed, override)
    if not duration or duration <= 0:
        warnings.append("run length unknown: per-user-hour figures are omitted")
        duration = None
    elif planned and observed and abs(observed - planned) > 0.1 * planned:
        warnings.append(
            f"observed span {observed:.0f}s differs from the planned {planned:.0f}s by more than "
            "10%: the run ended early or late; per-user-hour uses the planned length"
        )
    stop = find_key(data.run_json, ["stop_reason"]) if data.run_json else None
    if isinstance(stop, str) and stop not in {"completed", ""}:
        warnings.append(f"run stop reason: {stop} (run.json)")
    summary = data.path / "summary.md"
    if summary.is_file():
        for line in summary.read_text(encoding="utf-8").splitlines():
            if any(marker in line for marker in SUMMARY_FLAGS):
                warnings.append(f"summary.md: {line.strip()[:200]}")
    mismatches = sum(r.tok.mismatches for r in data.token_rows)
    if mismatches:
        warnings.append(
            f"usage_mismatch on {mismatches} model call(s): the reported usage does not add up "
            "(total != prompt + output + thinking + tool-use prompt, "
            "or prompt != uncached + cached)"
        )
    for flag in _damage_flags(data):
        warnings.append(f"ARM DAMAGED marker: {flag}")
    if unattributed:
        warnings.append(f"{unattributed} token row(s) matched no wakes.jsonl line (unattributed)")
    if ambiguous:
        warnings.append(
            f"{ambiguous} token row(s) matched several wakes.jsonl lines of one agent and wake "
            "number (no queue on the row): attributed to the first; per-kind splits are approximate"
        )
    if mode == "FAKE":
        warnings.append("FAKE MODEL RUN: token counts and dollars are synthetic, not evidence")
    elif mode == "UNKNOWN":
        warnings.append("run mode unknown (no mode in run.json or token rows): unverified")

    fetching = [t for t in turns if t.arm == ARM_IND or t.kind == "turn"]
    measured_f, f_samples = measure_page_tokens(fetching)
    chars = _fetch_result_chars(data)
    if measured_f is None and chars:
        measured_f, f_samples = sum(chars) / len(chars) / CHARS_PER_TOKEN, len(chars)
        warnings.append(
            "page weight taken from tool-calls.jsonl tool_result_chars / 4 (no usage-delta measure)"
        )
    if data.incomplete_history:
        warnings.append(
            "status history incomplete (more pages than the harness fetched) for: "
            + ", ".join(data.incomplete_history)
        )
    page_f = measured_f if measured_f is not None else float(DEFAULT_PAGE_TOKENS)
    params = {
        m: model_params(turns, agents_by_arm, headline, control, m, page=None, measured_page=page_f)
        for m in METRICS
    }
    run_id = str(find_key(data.run_json, ["run_id"]) or "unknown") if data.run_json else "unknown"
    detections: list[Detection] = []
    quality: dict[str, AgentQuality] = {}
    if data.change_log is not None:
        initial_truth = {
            slug: _goal(initial[slug][0], initial[slug][1], run_targets[slug]) for slug in initial
        }
        detections, quality = evaluate_detection(
            _beliefs_by_agent(data, t0), transitions, initial_truth, data_end, agents
        )
        if not data.beliefs:
            warnings.append("no beliefs.jsonl: detection tables are empty")
    return Ctx(
        data=data,
        mode=mode,
        run_id=run_id,
        turns=turns,
        arms=arms,
        agents=agents,
        agents_by_arm=agents_by_arm,
        headline=headline,
        control=control,
        role=role,
        by_agent=by_agent,
        turns_by_agent=turns_by_agent,
        kinds_seen=kinds_seen,
        t0=t0,
        transitions=transitions,
        run_targets=run_targets,
        initial=initial,
        log_name=data.change_log_name,
        planned=planned,
        observed=observed,
        duration=duration,
        duration_basis=basis,
        scale=SECONDS_PER_HOUR / duration if duration else None,
        measured_f=measured_f,
        f_samples=f_samples,
        page_f=page_f,
        params=params,
        warnings=warnings,
        detections=detections,
        quality=quality,
    )


def _fetch_result_chars(data: RunData) -> list[int]:
    return [
        _as_int(c.get("tool_result_chars"))
        for c in data.tool_calls
        if str(c.get("tool", "")).endswith("fetch_store_page") and c.get("is_error") is not True
    ]


WAKES = "wakes.jsonl"
TOKENS = "tokens-<agent>.jsonl"
BELIEFS = "beliefs.jsonl"


def _provider_rows(ctx: Ctx) -> list[list[Any]]:
    meta = ctx.data.run_json
    if meta is None:
        return []
    rows: list[list[Any]] = []
    for label, names in (
        ("provider", ["provider"]),
        ("model", ["model"]),
        ("thinking level", ["thinking_level"]),
        ("max output tokens", ["max_output_tokens"]),
        ("SDK version", ["sdk_version"]),
    ):
        value = find_key(meta, names)
        rows.append(
            [
                label,
                json.dumps(value, sort_keys=True) if isinstance(value, dict) else value,
                "run.json",
            ]
        )
    return rows


NOT_RECORDED = "n/a (before T-216/T-217)"


def _declared_tools(run_json: Any) -> str:
    """What each arm's model was shown (`run.json` `declared_tools`, T-217)."""
    declared = find_key(run_json, ["declared_tools"])
    if not isinstance(declared, dict) or not declared:
        return NOT_RECORDED
    parts = []
    for arm, info in declared.items():
        if not isinstance(info, dict):
            continue
        mcp: list[Any] = info["mcp"] if isinstance(info.get("mcp"), list) else []
        local: list[Any] = info["local"] if isinstance(info.get("local"), list) else []
        parts.append(
            f"{arm}: {len(mcp)} MCP + {len(local)} harness tools, {info.get('chars')} chars "
            f"({', '.join(str(n) for n in [*mcp, *local])})"
        )
    return "; ".join(parts) or NOT_RECORDED


def _turn_policy(run_json: Any) -> str:
    """How many model turns an agent runs at once (`run.json` pacing, T-216)."""
    pacing = find_key(run_json, ["pacing"])
    policy = pacing.get("turns_per_agent") if isinstance(pacing, dict) else None
    return str(policy) if policy else NOT_RECORDED


def _table_run(ctx: Ctx) -> Table:
    data = ctx.data
    extra: list[list[Any]] = []
    if data.run_json is not None:
        commit = find_key(data.run_json, ["git_commit", "git commit", "commit"])
        extra = [
            ["git commit", commit, "run.json"],
            [
                "cadences",
                json.dumps(find_key(data.run_json, ["cadences"]), sort_keys=True),
                "run.json",
            ],
            ["caps", json.dumps(find_key(data.run_json, ["caps"]), sort_keys=True), "run.json"],
            ["declared tools", _declared_tools(data.run_json), "run.json"],
            ["turn policy", _turn_policy(data.run_json), "run.json"],
        ]
    p = PRICES
    agents = ", ".join(f"{a} ({ctx.role.get(a, '?')})" for a in ctx.agents)
    rows: list[list[Any]] = [
        ["run id", ctx.run_id, "run.json" if data.run_json else "none"],
        ["mode", ctx.mode, f"run.json, {TOKENS}"],
        *_provider_rows(ctx),
        [
            "t0 (store run_start)",
            ctx.t0.isoformat() if ctx.t0 else None,
            ctx.log_name or "run.json",
        ],
        *extra,
        ["planned run length (s)", ctx.planned, "run.json"],
        ["observed span (s)", ctx.observed, f"{WAKES}, {TOKENS}, {BELIEFS}"],
        ["run length used for per-user-hour (s)", ctx.duration, ctx.duration_basis],
        ["per-user-hour scale factor", ctx.scale, ctx.duration_basis],
        ["agents", agents, f"{TOKENS}, {WAKES}"],
        [
            "prices USD/MTok: input, output incl. thinking, cached input",
            f"{p.input_per_mtok} / {p.output_per_mtok} / {p.cache_read_per_mtok}",
            "analyze.py PRICES",
        ],
        ["price source", p.source, "analyze.py PRICES"],
        ["price date", p.as_of, "analyze.py PRICES"],
    ]
    notes = [
        "Raw tokens = prompt total (uncached + cached) + output + thinking; fresh = uncached "
        "input + output + thinking; cached = the cached part of the prompt (implicit caching: "
        "not controlled, so always read the cached columns next to any dollar comparison)."
    ]
    return Table("run", "Run", ["item", "value", "source"], rows, notes)


def _table_tokens_by_agent(ctx: Ctx) -> Table:
    rows = [
        [
            a,
            ctx.arms.get(a),
            ctx.role.get(a),
            ctx.turns_by_agent[a],
            ctx.by_agent[a].calls,
            *_tok_row(ctx.by_agent[a]),
            ctx.by_agent[a].mismatches,
            TOKENS,
        ]
        for a in ctx.agents
    ]
    note = f"$ at list prices (analyze.py PRICES, {PRICES.as_of})."
    if ctx.mode == "FAKE":
        note += " Synthetic for a fake run."
    columns = [
        "agent", "arm", "role", "turns", "LLM calls", "prompt total", "input (uncached)",
        "cached input", "output", "thinking", "raw", "fresh", "$", "usage mismatches", "source",
    ]  # fmt: skip
    return Table("tokens_by_agent", "Tokens by agent", columns, rows, [note])


def _table_tokens_by_arm(ctx: Ctx) -> Table:
    head = f"AgentBoard headline ({', '.join(ctx.headline)})"
    groups: list[tuple[str, list[str]]] = [(head, ctx.headline)]
    if ctx.control and set(ctx.control) != set(ctx.headline):
        groups.append((f"AgentBoard control ({', '.join(ctx.control)})", ctx.control))
    groups.append(("AgentBoard fleet (all AgentBoard agents)", ctx.agents_by_arm[ARM_AB]))
    ind = ctx.agents_by_arm[ARM_IND]
    groups.append((f"Independent ({', '.join(ind)})", ind))
    rows: list[list[Any]] = []
    for name, members in groups:
        total = _sum_tok(ctx.by_agent, members)
        share = total.cache_read_share
        turns = sum(ctx.turns_by_agent[a] for a in members)
        rows.append(
            [
                name,
                len(members),
                turns,
                total.calls,
                *_tok_row(total),
                None if share is None else round(share, 4),
                total.mismatches,
                TOKENS,
            ]
        )
    columns = [
        "group", "agents", "turns", "LLM calls", "prompt total", "input (uncached)",
        "cached input", "output", "thinking", "raw", "fresh", "$", "cached share of prompt",
        "usage mismatches", "source",
    ]  # fmt: skip
    note = (
        "Compare sums, not single agents. Implicit caching is not controlled (documented minimum "
        "4,096 tokens, hits not guaranteed): the AgentBoard agents share one prefix (system "
        "prompt, server instructions, the five declared tools; ~6.4k characters of declarations "
        "since T-217, so it may now be below the minimum) and can hit if it is long enough, the "
        "independent agent's shorter prefix cannot. A dollar difference that depends "
        "on cached input must be read together with the cached columns (DESIGN.md 9.5)."
    )
    return Table("tokens_by_arm", "Tokens by arm", columns, rows, [note])


def _table_tokens_by_kind(ctx: Ctx) -> Table:
    rows: list[list[Any]] = []
    for arm in (ARM_AB, ARM_IND):
        for kind in ctx.kinds_seen:
            selected = [
                t for t in ctx.turns if t.arm == arm and t.kind == kind and t.has_model_call
            ]
            if not selected:
                continue
            groups = [(kind, selected)]
            if kind == "turn":  # regular vs verification split (DESIGN 11.3), after the total
                for part in ("regular", "verification", "unknown"):
                    members = [t for t in selected if (t.turn_kind or "unknown") == part]
                    if members:
                        groups.append((f"turn: {part}", members))
            for label, members in groups:
                total = _turn_tok(members)
                n = len(members)
                rows.append(
                    [
                        arm, label, n, total.calls, total.raw, total.fresh, total.usd,
                        total.raw / n, total.fresh / n, total.usd / n,
                        sum(t.fetched for t in members), f"{WAKES}, {TOKENS}",
                    ]
                )  # fmt: skip
    columns = [
        "arm", "turn kind", "turns", "LLM calls", "raw", "fresh", "$", "raw per turn",
        "fresh per turn", "$ per turn", "pages fetched", "source",
    ]  # fmt: skip
    note = (
        "Turn kinds: first (first probe), turn (queue turn, regular or verification; the "
        "`turn: regular` / `turn: verification` rows split it by the wake `turn_kind` and sum to "
        "the `turn` row), "
        "state_change (goal-status change), status_read (control agent), independent. Only turns "
        "that reached the model count here (a turn with no model call - superseded, preempted "
        "before a call, coalesced, skipped_backlog, lease_expired_waiting - is in the turn "
        "outcomes table)."
    )
    return Table("tokens_by_turn_kind", "Tokens by arm and turn kind", columns, rows, [note])


def _table_percentiles(ctx: Ctx) -> Table:
    rows: list[list[Any]] = []
    for arm in (ARM_AB, ARM_IND):
        for kind in ctx.kinds_seen:
            selected = [
                t for t in ctx.turns if t.arm == arm and t.kind == kind and t.has_model_call
            ]
            if not selected:
                continue
            series = {
                "turn s (excl. pacer wait)": [
                    t.model_time_ms / 1000 for t in selected if t.model_time_ms is not None
                ],
                "pacer wait s": [t.pacer_ms / 1000 for t in selected],
                "gate wait s": [(t.gate_wait_ms or 0.0) / 1000 for t in selected],
                "wall s (incl. pacer wait)": [
                    t.wall_ms / 1000 for t in selected if t.wall_ms is not None
                ],
                "model call s": [
                    r.duration_ms / 1000
                    for t in selected
                    for r in t.rows
                    if r.duration_ms is not None
                ],
                "raw tokens": [float(t.tok.raw) for t in selected],
                "LLM calls": [float(t.rounds) for t in selected],
            }
            for name, values in series.items():
                rows.append(
                    [
                        arm, kind, name, len(values), percentile(values, 50),
                        percentile(values, 90), percentile(values, 95),
                        max(values) if values else None, f"{WAKES}, {TOKENS}",
                    ]
                )  # fmt: skip
    columns = ["arm", "turn kind", "metric", "n", "p50", "p90", "p95", "max", "source"]
    note = (
        f"Nearest-rank percentiles; n < {MIN_PERCENTILE_N} means p90 and p95 sit at or near the "
        "maximum. `turn s (excl. pacer wait)` = wake `wall_ms` minus the turn's `pacer_wait_ms`: "
        "the "
        "figure to compare with P95_TURN_SECONDS in profile.py (time spent waiting at the shared "
        "pacer is not model time and is reported on its own rows). `model call s` is the per-call "
        "`duration_ms` of the token rows. `gate wait s` = time a turn waited for its agent's "
        "previous turn (one model turn per agent at a time, T-216; `gate_wait_ms`, 0 when the "
        "run predates it). Only turns that reached the model are counted."
    )
    return Table("turn_percentiles", "Per-turn percentiles", columns, rows, [note])


def _table_pacing(ctx: Ctx) -> Table:
    """The shared pacer's effect (calls delayed, waits) and the 429 evidence."""
    limits = ctx.data.rate_limits
    rows: list[list[Any]] = []
    scopes = [*ctx.agents, "all agents"]
    for scope in scopes:
        everyone = scope == "all agents"
        calls = [r for r in ctx.data.token_rows if everyone or r.agent == scope]
        waits = [r.pacer_wait_ms for r in calls if r.pacer_wait_ms > 0]
        events = [e for e in limits if everyone or e.get("agent") == scope]
        cooldowns = [
            float(e["cooldown_seconds"])
            for e in events
            if _is_number(e.get("cooldown_seconds")) and float(e["cooldown_seconds"]) > 0
        ]
        rows.append(
            [
                scope, len(calls), len(waits), sum(waits) / 1000, max(waits, default=0.0) / 1000,
                len(events), len(cooldowns), sum(cooldowns),
                _sources(TOKENS, "rate-limits.jsonl" if limits else None),
            ]
        )  # fmt: skip
    columns = [
        "agent", "model calls", "calls delayed by the pacer", "total pacer wait s",
        "max pacer wait s", "429 responses", "cool-downs", "total cool-down s", "source",
    ]  # fmt: skip
    notes = [
        "All agents of both arms go through one shared pacer (concurrency cap, spacing between "
        "call "
        "starts, priority, a global cool-down after a 429); it only decides who waits, never who "
        "is served. Waiting is not model time: turn percentiles exclude it. A 429 starts a "
        "cool-down for every agent; each row of `rate-limits.jsonl` is one 429."
    ]
    pacing = find_key(ctx.data.run_json, ["pacing"]) if ctx.data.run_json else None
    if pacing:
        notes.append("run.json pacing: " + json.dumps(pacing, sort_keys=True))
    return Table("pacing", "Pacing and rate limits", columns, rows, notes)


def _table_per_user_hour(ctx: Ctx) -> Table:
    by = ctx.by_agent
    ind, ab_all = ctx.agents_by_arm[ARM_IND], ctx.agents_by_arm[ARM_AB]

    def means(members: list[str], *, divide_total: bool = False) -> dict[str, float | None]:
        out: dict[str, float | None] = {}
        for metric in METRICS:
            values = [float(getattr(by[a], "usd" if metric == "usd" else metric)) for a in members]
            if divide_total:
                out[metric] = _div(sum(values), len(members))
            else:
                out[metric] = mean_or_none(values)
        return out

    lines: list[tuple[str, dict[str, float | None]]] = [
        (f"independent, per user (mean of {len(ind)})", means(ind)),
        (f"AgentBoard headline, per agent (mean of {len(ctx.headline)})", means(ctx.headline)),
        (f"AgentBoard fleet total / {len(ab_all)} agents", means(ab_all, divide_total=True)),
    ]
    lines.extend(
        (f"AgentBoard control {a} (status reads included)", means([a]))
        for a in ctx.control
        if a not in ctx.headline
    )
    n_fleet = max(ctx.params["raw"].n_ab, 1)
    gated = {m: ab_user_cost(ctx.params[m], n_fleet, ungated=False) for m in METRICS}
    ungated = {m: ab_user_cost(ctx.params[m], n_fleet, ungated=True) for m in METRICS}
    lines.append(
        (
            f"model: AgentBoard gated at N={n_fleet} (fleet fetch cost / N + per-agent overhead)",
            gated,
        )
    )
    lines.append(
        (
            f"model: AgentBoard ungated bound at N={n_fleet} (adds the control's status reads)",
            ungated,
        )
    )
    rows = [
        [
            label,
            v["raw"], v["fresh"], v["usd"],
            ctx.extrapolate(v["raw"]), ctx.extrapolate(v["fresh"]), ctx.extrapolate(v["usd"]),
            f"{TOKENS}, {WAKES}",
        ]
        for label, v in lines
    ]  # fmt: skip
    columns = [
        "basis", "raw per run", "fresh per run", "$ per run", "raw per user-hour",
        "fresh per user-hour", "$ per user-hour", "source",
    ]  # fmt: skip
    if ctx.scale and ctx.duration:
        first = (
            f"Extrapolation = per-run value x {ctx.scale:.3f} (3600 s / {ctx.duration:.0f} s, "
            f"{ctx.duration_basis}): a straight-line scaling of one short run, not a measurement "
            "of an hour."
        )
    else:
        first = "Run length unknown: extrapolation omitted."
    second = (
        "One-time AgentBoard costs (sign-up, goal join) are excluded. N independent users cost "
        "N times one independent user (they do not interact)."
    )
    title = "Tokens and dollars per user, as measured and extrapolated to one hour"
    return Table("per_user_hour", title, columns, rows, [first, second])


_KIND_LABEL = {
    "onset": "goal onset",
    "loss": "goal loss",
    "decoy": "decoy (price at or below target, out of stock)",
    "no_goal_change": "no goal change",
}


def _mean_source(detections: list[Detection], source: str) -> float | None:
    return mean_or_none(
        [d.latency_by_source[source] for d in detections if source in d.latency_by_source]
    )


def _detection_tables(ctx: Ctx) -> list[Table]:
    if ctx.data.change_log is None:
        return []
    t0, log = ctx.t0, ctx.log_name
    src = _sources(BELIEFS, log)
    transitions = [
        [
            t.tid, t.slug, t.offset_s, f"price {t.price_minor}, stock {t.stock_count}",
            "met" if t.truth_before else "not met", "met" if t.truth_after else "not met",
            _KIND_LABEL[t.kind], log,
        ]
        for t in ctx.transitions
    ]  # fmt: skip
    tables = [
        Table(
            "transitions",
            "Store changes (ground truth)",
            [
                "id",
                "product",
                "t0 + s",
                "state after",
                "goal before",
                "goal after",
                "type",
                "source",
            ],
            transitions,
            [
                "Goal = price <= target and in stock; t0 = the change log `run_start` marker. Only "
                "onsets and losses are scored for detection; decoys are scored through false "
                "positives."
            ],
        )
    ]
    per_pair: list[list[Any]] = []
    for d in ctx.detections:
        b = d.belief
        per_pair.append(
            [
                d.transition.tid, d.transition.slug, d.transition.kind, d.agent,
                ctx.arms.get(d.agent), d.detected, d.latency_s,
                d.latency_by_source.get("llm"), d.latency_by_source.get("code"),
                b.source if b else None, b.published if b else None,
                _offset(b.ts, t0) if b else None, d.note or None, src,
            ]
        )  # fmt: skip
    tables.append(
        Table(
            "detection_by_transition",
            "Detection per transition and agent",
            [
                "transition",
                "product",
                "type",
                "agent",
                "arm",
                "detected",
                "latency s (first belief of any source)",
                "latency llm s",
                "latency code s",
                "first belief source",
                "published in that turn",
                "belief at t0 + s",
                "note",
                "source",
            ],  # fmt: skip
            per_pair,
            [
                "Latency = belief time - store change time (same host clock). `missed` = no belief "
                "with the new goal truth before the next goal flip (or the end of the run data); "
                "`already_correct` = the agent's last belief before the change already equalled "
                "the new truth, so nothing was left to detect (counted as neither detected nor "
                "missed). `llm` beliefs come from a model turn; `code` beliefs are read by "
                "the harness from "
                "AgentBoard's status (no model call), so they are reported in their own columns "
                "and never pooled (CR-LT-30); the independent agent has llm beliefs only."
            ],
        )
    )
    per_agent: list[list[Any]] = []
    for a in ctx.agents:
        mine = [d for d in ctx.detections if d.agent == a]
        lat = [d.latency_s for d in mine if d.latency_s is not None]
        q = ctx.quality[a]
        per_agent.append(
            [
                a, ctx.arms.get(a), len(mine), sum(1 for d in mine if d.detected),
                sum(1 for d in mine if d.note == "missed"),
                sum(1 for d in mine if d.note == "already_correct"), mean_or_none(lat),
                min(lat) if lat else None, max(lat) if lat else None,
                sum(1 for d in mine if "llm" in d.latency_by_source),
                _mean_source(mine, "llm"),
                sum(1 for d in mine if "code" in d.latency_by_source),
                _mean_source(mine, "code"),
                q.false_positive, q.false_negative, q.stale, q.correct,
                q.llm_beliefs, q.code_beliefs, src,
            ]
        )  # fmt: skip
    tables.append(
        Table(
            "detection_by_agent",
            "Detection quality per agent",
            [
                "agent",
                "arm",
                "scored transitions",
                "detected",
                "missed",
                "already correct",
                "latency mean s (any source)",
                "latency min s",
                "latency max s",
                "detected by llm belief",
                "latency mean llm s",
                "detected by code belief",
                "latency mean code s",
                "false positives",
                "false negatives",
                "stale beliefs",
                "correct beliefs",
                "llm beliefs",
                "code beliefs",
                "source",
            ],  # fmt: skip
            per_agent,
            [
                "Stale = a belief that still shows the previous truth before the agent has shown "
                "the new one (lag, counted in latency, not an error). False positive = goal_met "
                "true when the goal was not met and the agent had already shown that (or it never "
                "was). Descriptive data, not statistics (a handful of transitions)."
            ],
        )
    )
    pooled: list[list[Any]] = []
    for arm in (ARM_AB, ARM_IND):
        members = ctx.agents_by_arm[arm]
        mine = [d for d in ctx.detections if d.agent in members]
        fp = sum(ctx.quality[a].false_positive for a in members)
        fn = sum(ctx.quality[a].false_negative for a in members)
        for source in ("any", "llm", "code"):
            if source == "any":
                hits = [d for d in mine if d.detected]
                lat = [d.latency_s for d in hits if d.latency_s is not None]
            else:
                hits = [d for d in mine if source in d.latency_by_source]
                lat = [d.latency_by_source[source] for d in hits]
            if source == "code" and not hits and arm == ARM_IND:
                continue
            pooled.append(
                [
                    arm, source, len(members), len(mine), len(hits),
                    len({d.transition.tid for d in hits}),
                    mean_or_none(lat), percentile(lat, 50), max(lat) if lat else None,
                    fp if source == "any" else None, fn if source == "any" else None, src,
                ]
            )  # fmt: skip
    tables.append(
        Table(
            "detection_by_arm",
            "Detection pooled per arm and belief source",
            [
                "arm",
                "belief source",
                "agents",
                "agent-transition pairs",
                "detected pairs",
                "transitions detected by at least one agent",
                "latency mean s",
                "latency p50 s",
                "latency max s",
                "false positives",
                "false negatives",
                "source",
            ],  # fmt: skip
            pooled,
            [
                "Compare like with like: `llm` rows (a model read the evidence) of both arms; "
                "the AgentBoard `code` row is the harness reading AgentBoard's shared status for "
                "free, which has no independent counterpart. `any` pools both and mixes the two "
                "mechanisms: read it only as the arm's first-detection time."
            ],
        )
    )
    return tables


def _table_per_check(ctx: Ctx) -> Table:
    rows: list[list[Any]] = []
    src = _sources(WAKES, TOKENS, BELIEFS, ctx.log_name)
    for name, arm in (("AgentBoard fleet", ARM_AB), ("independent", ARM_IND)):
        members = ctx.agents_by_arm[arm]
        arm_turns = [t for t in ctx.turns if t.agent in members]
        fetch_turns = [t for t in arm_turns if t.fetched > 0]
        fetch_tok, all_tok = _turn_tok(fetch_turns), _turn_tok(arm_turns)
        mine = [d for d in ctx.detections if d.agent in members]
        units = (
            ("per product check (page fetched), tokens of fetching turns", fetch_tok,
             sum(t.fetched for t in fetch_turns)),
            ("per fetching turn", fetch_tok, len(fetch_turns)),
            ("per detected change (arm total tokens / transitions detected by any agent)", all_tok,
             len({d.transition.tid for d in mine if d.detected})),
            ("per correct detection (arm total tokens / agent-transition pairs detected)", all_tok,
             sum(1 for d in mine if d.detected)),
        )  # fmt: skip
        for label, tok, denom in units:
            rows.append(
                [name, label, denom, _div(tok.raw, denom), _div(tok.fresh, denom),
                 _div(tok.usd, denom), src]
            )  # fmt: skip
    note = (
        "A correct detection is an agent-transition pair detected within its window (false "
        "positives are reported separately in the detection tables). The AgentBoard fleet shares "
        "fetches: its per-check cost is a fleet cost, its per-detection cost is spread over up to "
        "N agents."
    )
    return Table(
        "per_check_and_change",
        "Tokens per check, per detected change, per correct detection",
        ["arm", "unit", "denominator", "raw per unit", "fresh per unit", "$ per unit", "source"],
        rows,
        [note],
    )


def _consensus_tables(ctx: Ctx) -> list[Table]:
    if not ctx.data.status_history:
        ctx.warnings.append("no status-history-<slug>.json: consensus tables skipped")
        return []
    claims: list[list[Any]] = []
    chain: list[list[Any]] = []
    for slug in sorted(ctx.data.status_history):
        src = _sources(f"status-history-{slug}.json", ctx.log_name)
        parsed = sorted(
            (
                (created, item)
                for item in ctx.data.status_history[slug]
                if (created := parse_ts(item.get("created_at"))) is not None
            ),
            key=lambda pair: pair[0],
        )
        for created, item in parsed:
            consensus, publisher = _as_dict(item.get("consensus")), _as_dict(item.get("publisher"))
            decided = parse_ts(consensus.get("decided_at"))
            claims.append(
                [
                    slug, str(item.get("id", ""))[:8], _offset(created, ctx.t0),
                    publisher.get("display_name") or publisher.get("agent_id"),
                    item.get("price_minor"), item.get("in_stock"), item.get("verification"),
                    consensus.get("state"), consensus.get("validators"), consensus.get("required"),
                    consensus.get("agree"),
                    (decided - created).total_seconds() if decided else None,
                    f"status-history-{slug}.json",
                ]
            )  # fmt: skip
        target = ctx.run_targets.get(slug)
        for tr in ctx.transitions:
            if tr.slug != slug or tr.kind not in {"onset", "loss"} or target is None:
                continue
            match = next(
                (
                    (created, item)
                    for created, item in parsed
                    if created >= tr.ts
                    and isinstance(item.get("price_minor"), int)
                    and _goal(item["price_minor"], 1 if item.get("in_stock") else 0, target)
                    == tr.truth_after
                ),
                None,
            )
            if match is None:
                chain.append([tr.tid, slug, tr.kind, tr.offset_s, *([None] * 6), src])
                continue
            created, item = match
            consensus, publisher = _as_dict(item.get("consensus")), _as_dict(item.get("publisher"))
            decided = parse_ts(consensus.get("decided_at"))
            chain.append(
                [
                    tr.tid, slug, tr.kind, tr.offset_s, (created - tr.ts).total_seconds(),
                    publisher.get("display_name"), consensus.get("state"),
                    (decided - created).total_seconds() if decided else None,
                    (decided - tr.ts).total_seconds() if decided else None,
                    item.get("verification"), src,
                ]
            )  # fmt: skip
    return [
        Table(
            "consensus_chain",
            "Change to first matching claim to corroboration",
            [
                "transition",
                "product",
                "type",
                "t0 + s",
                "change to claim s",
                "publisher",
                "consensus state",
                "claim to corroboration s",
                "change to corroboration s",
                "verification",
                "source",
            ],  # fmt: skip
            chain,
            [
                "The first status claim created after the change whose price and stock match the "
                "new goal truth. A loss opens no verification round, so it has no corroboration "
                "time."
            ],
        ),
        Table(
            "consensus_claims",
            "Status claims in the store history",
            [
                "product",
                "claim",
                "created t0 + s",
                "publisher",
                "price_minor",
                "in_stock",
                "verification",
                "consensus state",
                "validators",
                "required",
                "agree",
                "created to decided s",
                "source",
            ],  # fmt: skip
            claims,
            [],
        ),
    ]


def _agent_ids(whoami: dict[str, dict[str, Any]]) -> dict[str, str]:
    """AgentBoard agent id -> harness label, from the end-of-run `/v1/me` snapshots."""
    mapping: dict[str, str] = {}
    for label, payload in whoami.items():
        agent_id = payload.get("agent_id")
        agent = _as_dict(payload.get("agent"))
        if not isinstance(agent_id, str):
            agent_id = agent.get("id") or agent.get("agent_id")
        if isinstance(agent_id, str):
            mapping[agent_id] = label
    return mapping


def _queue_tables(ctx: Ctx) -> list[Table]:
    data = ctx.data
    if data.queue_samples is None:
        ctx.warnings.append("no queue-samples.jsonl: queue sample tables skipped")
        return []
    by_slug: dict[str, list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    for sample in data.queue_samples:
        ts, slug = parse_ts(sample.get("ts")), sample.get("slug")
        if ts is not None and isinstance(slug, str):
            by_slug[slug].append((ts, sample))
    rows: list[list[Any]] = []
    for slug in sorted(by_slug):
        samples = sorted(by_slug[slug], key=lambda pair: pair[0])
        first_ts, last_ts = samples[0][0], samples[-1][0]
        assignments: dict[tuple[str, str], tuple[datetime, Any]] = {}
        for ts, sample in samples:
            assignee, expires = sample.get("assignee_agent_id"), sample.get("lease_expires_at")
            if isinstance(assignee, str) and isinstance(expires, str):
                assignments.setdefault((assignee, expires), (ts, sample.get("turn_kind")))
        publishes: dict[str, list[datetime]] = defaultdict(list)
        for item in data.status_history.get(slug, []):
            publisher, created = _as_dict(item.get("publisher")), parse_ts(item.get("created_at"))
            if created is not None:
                publishes[str(publisher.get("agent_id"))].append(created)
        misses = 0
        for (assignee, expires), (first, _kind) in assignments.items():
            expiry = parse_ts(expires)
            if expiry is None or last_ts < expiry:
                continue
            lo = first.timestamp() - SAMPLE_TOLERANCE_SECONDS
            hi = expiry.timestamp() + LEASE_GRACE_SECONDS
            if not any(lo <= p.timestamp() <= hi for p in publishes.get(assignee, [])):
                misses += 1
        has_history = slug in data.status_history
        kinds = [kind for _first, kind in assignments.values()]
        rows.append(
            [
                slug, len(samples), (last_ts - first_ts).total_seconds(), len(assignments),
                kinds.count("regular"), kinds.count("verification"),
                misses if has_history else None,
                _sources(
                    "queue-samples.jsonl", f"status-history-{slug}.json" if has_history else None
                ),
            ]
        )  # fmt: skip
    tables = [
        Table(
            "queue_samples",
            "Queue samples (server-side rotation evidence)",
            [
                "product",
                "samples",
                "span s",
                "assignments seen",
                "regular",
                "verification",
                "assignments with no publish by the assignee before expiry",
                "source",
            ],  # fmt: skip
            rows,
            [
                "An assignment is a distinct (assignee, lease_expires_at) in the 10 s samples. The "
                "last column is a candidate lease-miss count: the lease expiry fell inside the "
                "samples and the status history holds no claim by that agent in the lease window. "
                "It assumes a verification turn's publish also appears in the history; confirm any "
                "non-zero value against `/v1/me` below and the harness violations."
            ],
        )
    ]
    ids = _agent_ids(data.whoami)
    label_rows = [
        [
            label, agent_id[:8],
            sum(1 for s in data.queue_samples if s.get("assignee_agent_id") == agent_id),
            "queue-samples.jsonl, whoami-<agent>-end.json",
        ]
        for agent_id, label in sorted(ids.items(), key=lambda kv: _label_key(kv[1]))
    ]  # fmt: skip
    tables.append(
        Table(
            "queue_samples_by_agent",
            "Samples with the agent as assignee",
            ["agent", "agent id (8)", "samples as assignee", "source"],
            label_rows,
            [],
        )
    )
    return tables


def _table_whoami(ctx: Ctx) -> Table | None:
    if not ctx.data.whoami:
        return None
    rows: list[list[Any]] = []
    for label in sorted(ctx.data.whoami, key=_label_key):
        raw = ctx.data.whoami[label].get("memberships")
        members = [m for m in raw if isinstance(m, dict)] if isinstance(raw, list) else []
        misses = [_as_int(m.get("consecutive_misses")) for m in members]
        rows.append(
            [
                label, len(members), sum(misses), max(misses, default=0),
                sum(1 for m in members if m.get("quarantined_until")),
                sum(_as_int(m.get("publish_count")) for m in members), f"whoami-{label}-end.json",
            ]
        )  # fmt: skip
    return Table(
        "whoami_end",
        "AgentBoard view of each agent at the end (/v1/me)",
        [
            "agent",
            "memberships",
            "consecutive misses (sum)",
            "consecutive misses (max)",
            "memberships quarantined at end",
            "publish count (sum)",
            "source",
        ],  # fmt: skip
        rows,
        [
            "`consecutive_misses` resets on a successful publish, so zero at the end does not rule "
            "out an earlier miss; use the queue samples and the harness log for that."
        ],
    )


def _table_outcomes(ctx: Ctx) -> Table:
    skipped: dict[str, int] = defaultdict(int)
    for wake in ctx.data.wakes:
        if wake.get("outcome") == "skipped" and isinstance(wake.get("agent"), str):
            skipped[wake["agent"]] += 1
    violations: dict[tuple[str, str], int] = defaultdict(int)
    for v in ctx.data.violations:
        violations[(str(v.get("agent")), str(v.get("type", "store_fetch_without_lease")))] += 1
    rows: list[list[Any]] = []
    for a in ctx.agents:
        mine = [t for t in ctx.turns if t.agent == a]
        counts: dict[str, int] = defaultdict(int)
        for t in mine:
            counts[t.outcome] += 1
        vtext = ", ".join(f"{k[1]}={n}" for k, n in sorted(violations.items()) if k[0] == a)
        rows.append(
            [
                a, ", ".join(f"{k}={n}" for k, n in sorted(counts.items())) or None,
                skipped.get(a, 0), sum(t.fetched for t in mine), vtext or "none",
                _sources(WAKES, "violations.jsonl"),
            ]
        )  # fmt: skip
    return Table(
        "outcomes_and_violations",
        "Turn outcomes, skipped wakes and violations",
        ["agent", "turn outcomes", "skipped wakes", "pages fetched", "violations", "source"],
        rows,
        [
            "A turn ended by timeout or error loses its in-flight usage unless the harness charged "
            "an estimate, so such rows can under-count."
        ],
    )


def _damage_flags(data: RunData) -> list[str]:
    """Any `damaged` marker the harness left (run.json keys, violation types, wake outcomes)."""
    flags: list[str] = []
    stack: list[tuple[str, Any]] = [("run.json", data.run_json)] if data.run_json else []
    while stack:
        path, node = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                here = f"{path}.{key}"
                if "damaged" in str(key).lower() and value not in (None, False, 0, [], {}, ""):
                    flags.append(f"{here} = {json.dumps(value, sort_keys=True)}")
                stack.append((here, value))
    for v in data.violations:
        if "damaged" in str(v.get("type", "")).lower():
            flags.append(f"violations.jsonl: {v.get('type')} ({v.get('agent')})")
    for wake in data.wakes:
        if "damaged" in str(wake.get("outcome", "")).lower():
            flags.append(f"wakes.jsonl: outcome {wake.get('outcome')} ({wake.get('agent')})")
    return sorted(set(flags))


def _count_event(
    ctx: Ctx, agent: str, violation_types: tuple[str, ...], call_flag: str | None
) -> int:
    """Events of `agent`: violation records of the given types, or tool-call rows with the flag.

    The harness writes both for some events (a blocked call is a violation and a flagged tool-call
    row); the larger of the two counts is used so one event is never counted twice.
    """
    violations = sum(
        1
        for v in ctx.data.violations
        if v.get("agent") == agent and str(v.get("type", "")) in violation_types
    )
    calls = (
        sum(1 for c in ctx.data.tool_calls if c.get("agent") == agent and c.get(call_flag) is True)
        if call_flag
        else 0
    )
    return max(violations, calls)


def _finish_reasons(ctx: Ctx, agent: str) -> str | None:
    counts: dict[str, int] = defaultdict(int)
    for row in ctx.data.token_rows:
        reason = row.finish_reason
        if row.agent == agent and reason and reason.upper() not in {"STOP", "TOOL_USE", "END_TURN"}:
            counts[reason] += 1
    return ", ".join(f"{k}={n}" for k, n in sorted(counts.items())) or None


def _table_harness_events(ctx: Ctx) -> Table:
    rows: list[list[Any]] = []
    for a in ctx.agents:
        outcomes: dict[str, int] = defaultdict(int)
        transient_extra = fatal_extra = cut_calls = reruns = 0
        for w in (w for w in ctx.data.wakes if w.get("agent") == a):
            outcomes[str(w.get("outcome", "unknown"))] += 1
            transient_extra += _as_int(w.get("transient_errors"))
            fatal_extra += _as_int(w.get("fatal_errors"))
            cut_calls += _as_int(w.get("truncated_tool_calls"))
            reruns += 1 if w.get("retry") is True else 0
        other = {
            k: n
            for k, n in outcomes.items()
            if k not in {"ok", "error", "transient", "timeout", "fatal", "skipped"}
        }
        mine = [c for c in ctx.data.tool_calls if c.get("agent") == a]
        rows.append(
            [
                a,
                outcomes.get("ok", 0),
                outcomes.get("error", 0) + outcomes.get("transient", 0),
                transient_extra,
                outcomes.get("timeout", 0),
                outcomes.get("fatal", 0) + fatal_extra,
                ", ".join(f"{k}={n}" for k, n in sorted(other.items())) or None,
                reruns,
                sum(1 for c in mine if c.get("is_error") is True),
                _count_event(ctx, a, ("blocked_tool_call",), "blocked"),
                _count_event(ctx, a, ("flag_status_call",), None),
                _count_event(ctx, a, ("published_free_text",), None),
                _count_event(ctx, a, ("arm_damaged",), None),
                _count_event(ctx, a, ("belief_mismatch",), None),
                sum(1 for c in mine if c.get("truncated") is True),
                cut_calls,
                _finish_reasons(ctx, a),
                sum(max(r.attempt - 1, 0) for r in ctx.data.token_rows if r.agent == a),
                _sources(
                    WAKES,
                    TOKENS,
                    "tool-calls.jsonl" if ctx.data.tool_calls else None,
                    "violations.jsonl",
                ),
            ]
        )
    columns = [
        "agent", "turns ok", "turns lost to transient errors", "transient API errors retried",
        "timeouts", "fatal API errors", "other turn outcomes", "turns re-run (retry)",
        "tool-call errors", "blocked tool calls", "flag_status calls", "published free text",
        "arm_damaged records", "belief mismatches", "MCP results truncated",
        "tool calls cut by a max_tokens stop",
        "finish reasons other than STOP", "API attempts beyond the first", "source",
    ]  # fmt: skip
    note = (
        "Counted from what the run folder holds, with the harness's own names: wake outcomes "
        "(`error`, `transient`, `timeout`, `fatal`, ...) and fields (`transient_errors`, "
        "`fatal_errors`, `retry`, `truncated_tool_calls` = tool calls cut by a max_tokens stop); "
        "violation types `blocked_tool_call`, `flag_status_call`, `published_free_text`, "
        "`arm_damaged`, `belief_mismatch` (an accepted report that contradicts what the agent "
        "observed; it does not change detection scoring); tool-call rows flagged `blocked` or "
        "`truncated` (a truncated MCP result, `original_chars` on the row). Zeros may mean the "
        "harness does not record that event in this run. Fatal API errors (400/401/403/404) stop "
        "the run; 429, 529 and 5xx and connection errors are transient and retried. Finish reasons "
        "(MAX_TOKENS, SAFETY, "
        "MALFORMED_FUNCTION_CALL, ...) and `attempt` come from the token rows."
    )
    return Table("harness_events", "Harness events", columns, rows, [note])


def _nstar(
    p: ModelParams,
) -> tuple[tuple[int | None, float | None], tuple[int | None, float | None]]:
    """(gated, ungated) break-even of one metric's parameters; (None, None) pairs if missing."""
    none: tuple[int | None, float | None] = (None, None)
    if p.fetch_fleet is None or p.agent_overhead is None or p.independent_user is None:
        return none, none
    gated = break_even(p.fetch_fleet, p.agent_overhead, p.independent_user)
    if p.idle_wake is None or p.idle_wakes_per_control is None:
        return gated, none
    idle = p.idle_wake * p.idle_wakes_per_control
    return gated, break_even(p.fetch_fleet, p.agent_overhead + idle, p.independent_user)


def _table_break_even(ctx: Ctx) -> Table:
    rows: list[list[Any]] = []
    for m in METRICS:
        p = ctx.params[m]
        (n_g, c_g), (n_u, c_u) = _nstar(p)
        rows.append(
            [
                "$" if m == "usd" else m, p.independent_user, p.fetch_fleet, p.agent_overhead,
                p.idle_wake, p.idle_wakes_per_control, n_g, c_g, n_u, c_u,
                p.fetch_regular, p.fetch_verification, p.q_run or None,
                scaled_break_even(p, p.independent_user, ungated=False),
                scaled_break_even(p, p.independent_user, ungated=True),
                f"{TOKENS}, {WAKES}",
            ]
        )  # fmt: skip
    note = (
        "Model: AgentBoard cost per user = T / N + O [+ R x W when ungated]; independent cost per "
        "user = I. N* = smallest N with the AgentBoard cost at or below I; `n/a` = O alone is "
        "already at least I (no N breaks even) or a parameter is missing from the run. T = all "
        "`turn`-kind turns of the fleet (fixed by the number of checks, not by N); O = mean of "
        "the first and state_change turns of the headline agents; R and W from the control agent. "
        "Iso-cadence (180 s): the saving is the 1/N sharing of fetches only; N = 1 cannot win. "
        "Consensus-scaled columns: T is split into regular and verification turns "
        "(`T_regular`, `T_verification`) and T(N) = T_regular + T_verification x q(N) / q(run), "
        f"q(N) = agrees a round needs at N agents (K = {profile.CONSENSUS_MAX_VALIDATORS} "
        "validator seats, majority and the minimum of "
        f"{profile.CONSENSUS_MIN_AGREE}); N* is the first N in 1..{SCALED_MAX_N} where the scaled "
        "cost is at or below I. It assumes every validator agrees and every member's goal is "
        "met; `n/a` when the run had no verification turns, no consensus round at its N, or no N "
        f"up to {SCALED_MAX_N} gets there."
    )
    return Table(
        "break_even",
        "Break-even group size N* (model parameters measured in this run)",
        [
            "metric",
            "independent per user (I)",
            "AgentBoard fleet fetch cost (T)",
            "per-agent overhead (O)",
            "cost per idle status read (R)",
            "status reads per control agent (W)",
            "N* gated",
            "N gated (continuous)",
            "N* ungated",
            "N ungated (continuous)",
            "regular fetch cost (T_regular)",
            "verification fetch cost (T_verification)",
            "agrees per round at this N (q)",
            "N* gated, consensus-scaled",
            "N* ungated, consensus-scaled",
            "source",
        ],  # fmt: skip
        rows,
        [note],
    )


def _table_sensitivity(ctx: Ctx) -> Table:
    measured = round(ctx.measured_f) if ctx.measured_f is not None else None
    points = sorted({*SENSITIVITY_PAGE_TOKENS, *([measured] if measured is not None else [])})
    rows: list[list[Any]] = []
    for f in points:
        row: list[Any] = [f, "measured" if f == measured else "sensitivity"]
        for m in METRICS:
            p = model_params(
                ctx.turns, ctx.agents_by_arm, ctx.headline, ctx.control, m,
                page=f, measured_page=ctx.page_f,
            )  # fmt: skip
            n = max(p.n_ab, 1)
            (n_g, _c_g), (n_u, _c_u) = _nstar(p)
            row.extend(
                [
                    ctx.extrapolate(p.independent_user),
                    ctx.extrapolate(ab_user_cost(p, n, ungated=False)),
                    ctx.extrapolate(ab_user_cost(p, n, ungated=True)),
                    n_g,
                    n_u,
                ]
            )
        row.append(
            _sources(TOKENS, WAKES, "tool-calls.jsonl" if _fetch_result_chars(ctx.data) else None)
        )
        rows.append(row)
    columns = ["page tokens f", "basis"]
    for m in METRICS:
        unit = "$" if m == "usd" else m
        columns.extend(
            [
                f"{unit} independent per user-hour",
                f"{unit} AgentBoard gated per user-hour",
                f"{unit} AgentBoard ungated per user-hour",
                f"N* gated ({unit})",
                f"N* ungated ({unit})",
            ]
        )
    columns.append("source")
    if ctx.measured_f is not None:
        first = (
            f"Measured page weight: {ctx.measured_f:.0f} tokens per page (median of "
            f"{ctx.f_samples} fetching turns; usage growth inside fetching turns / pages "
            "fetched, an upper-bound estimate)."
        )
    else:
        first = (
            f"Page weight not measurable from this run; the baseline assumes {DEFAULT_PAGE_TOKENS}."
        )
    chars = _fetch_result_chars(ctx.data)
    if chars:
        first += (
            f" Cross-check: tool-calls.jsonl has {len(chars)} fetch_store_page results, mean "
            f"{sum(chars) / len(chars):.0f} characters (about "
            f"{sum(chars) / len(chars) / CHARS_PER_TOKEN:.0f} tokens at {CHARS_PER_TOKEN} chars "
            "per token, an estimate)."
        )
    second = (
        "Each fetching turn is re-priced assuming the page is exposed in every later round of "
        "that turn (rounds - 1 times): once as uncached input, then as cached reads (assumed: "
        "caching is implicit and not guaranteed); dollars use "
        "those prices. N = the number of AgentBoard agents in the run (shown per user-hour)."
    )
    return Table(
        "page_weight_sensitivity",
        "Page-weight sensitivity (same model, page re-priced)",
        columns,
        rows,
        [first, second],
    )


def _inputs(data: RunData) -> tuple[Table, list[dict[str, Any]]]:
    rows: list[list[Any]] = []
    listing: list[dict[str, Any]] = []
    for file in sorted(data.inputs, key=lambda p: p.name):
        raw = file.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        lines = raw.count(b"\n") + (1 if raw and not raw.endswith(b"\n") else 0)
        rows.append([file.name, lines, len(raw), digest[:16], file.name])
        listing.append({"file": file.name, "lines": lines, "bytes": len(raw), "sha256": digest})
    table = Table(
        "inputs",
        "Input files",
        ["file", "lines", "bytes", "sha256 (first 16)", "source"],
        rows,
        ["Everything above is computed from these files only."],
    )
    return table, listing


def analyze_run(
    data: RunData,
    *,
    targets: dict[str, int] | None = None,
    duration_override: float | None = None,
) -> Report:
    ctx = _prepare(data, targets, duration_override)
    tables: list[Table | None] = [
        _table_run(ctx),
        _table_tokens_by_agent(ctx),
        _table_tokens_by_arm(ctx),
        _table_tokens_by_kind(ctx),
        _table_percentiles(ctx),
        _table_pacing(ctx),
        _table_per_user_hour(ctx),
        *_detection_tables(ctx),
        _table_per_check(ctx),
        *_consensus_tables(ctx),
        *_queue_tables(ctx),
        _table_whoami(ctx),
        _table_outcomes(ctx),
        _table_harness_events(ctx),
        _table_break_even(ctx),
        _table_sensitivity(ctx),
    ]
    inputs_table, inputs = _inputs(data)
    model = {
        "headline_agents": ctx.headline,
        "control_agents": ctx.control,
        "independent_agents": ctx.agents_by_arm[ARM_IND],
        "page_tokens": {
            "value": ctx.measured_f,
            "basis": "measured" if ctx.measured_f is not None else "assumed",
            "fetching_turns": ctx.f_samples,
        },
        "scale_to_user_hour": ctx.scale,
        "duration_seconds": ctx.duration,
        "duration_basis": ctx.duration_basis,
        "parameters": {
            m: {
                "independent_user": ctx.params[m].independent_user,
                "fetch_fleet": ctx.params[m].fetch_fleet,
                "agent_overhead": ctx.params[m].agent_overhead,
                "idle_wake": ctx.params[m].idle_wake,
                "idle_wakes_per_control": ctx.params[m].idle_wakes_per_control,
            }
            for m in METRICS
        },
    }
    return Report(
        ctx.mode,
        ctx.run_id,
        [t for t in tables if t is not None] + [inputs_table],
        ctx.warnings,
        model,
        inputs,
        PRICES,
    )


# ----------------------------------------------------------------------------------------------
# rendering and CLI
# ----------------------------------------------------------------------------------------------

_BANNER_FAKE = (
    "> **FAKE MODEL RUN.** The token counts and dollars below come from the scripted fake client "
    "and are synthetic. They exercise the analysis only and are not evidence about AgentBoard "
    "or the model."
)
_BANNER_UNKNOWN = (
    "> **RUN MODE UNKNOWN.** Neither run.json nor the token rows say whether this was a real or a "
    "fake model run: treat every number as unverified."
)


def render_markdown(report: Report) -> str:
    lines = [f"# Live-test analysis: run {report.run_id}", ""]
    if report.mode == "FAKE":
        lines.extend([_BANNER_FAKE, ""])
    elif report.mode == "UNKNOWN":
        lines.extend([_BANNER_UNKNOWN, ""])
    lines.append(
        "Numbers only (DESIGN.md D-4): this report sets no thresholds and draws no conclusion. "
        "Every table row ends in the raw file(s) its numbers come from; no number comes from "
        "anywhere else."
    )
    lines.append("")
    if report.warnings:
        lines.extend(["## Warnings", ""])
        lines.extend(f"- {w}" for w in report.warnings)
        lines.append("")
    lines.extend(["## Tables", ""])
    for table in report.tables:
        lines.append(render_table(table))
    return "\n".join(lines).rstrip() + "\n"


def report_json(report: Report) -> dict[str, Any]:
    return {
        "tool": "livetest-analyze",
        "schema": SCHEMA_VERSION,
        "run_id": report.run_id,
        "mode": report.mode,
        "watermark": (
            "FAKE MODEL RUN: synthetic tokens and dollars"
            if report.mode == "FAKE"
            else "RUN MODE UNKNOWN: unverified"
            if report.mode == "UNKNOWN"
            else None
        ),
        "prices": {
            "input_per_mtok": report.prices.input_per_mtok,
            "output_per_mtok": report.prices.output_per_mtok,
            "cache_write_per_mtok": report.prices.cache_write_per_mtok,
            "cache_read_per_mtok": report.prices.cache_read_per_mtok,
            "source": report.prices.source,
            "as_of": report.prices.as_of,
        },
        "warnings": report.warnings,
        "model": {k: _json_clean(v) for k, v in report.model.items()},
        "tables": [table_json(t) for t in report.tables],
        "inputs": report.inputs,
    }


def _json_clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _json_clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_clean(v) for v in value]
    return _round(value)


def _write_private(path: Path, text: str) -> None:
    """Write `text` with mode 0600, like every harness file (no secret inside, but same rule)."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    path.chmod(0o600)  # an existing file keeps its old mode otherwise


def write_report(report: Report, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = "analysis" if report.mode == "REAL" else f"analysis-{report.mode}"
    md_path, json_path = out_dir / f"{stem}.md", out_dir / f"{stem}.json"
    _write_private(md_path, render_markdown(report))
    _write_private(json_path, json.dumps(report_json(report), indent=2, ensure_ascii=False) + "\n")
    return md_path, json_path


_TARGET = re.compile(r"^([a-z0-9][a-z0-9-]*)=(\d+)$")


def _parse_targets(values: Sequence[str]) -> dict[str, int]:
    targets: dict[str, int] = {}
    for value in values:
        match = _TARGET.match(value)
        if not match:
            msg = f"--target expects slug=price_minor, got {value!r}"
            raise AnalyzeError(msg)
        targets[match.group(1)] = int(match.group(2))
    return targets


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m examples.live_test.analyze",
        description="Deterministic analysis of one live-test run folder (report only, no verdict).",
    )
    parser.add_argument("run_dir", type=Path, help="run folder (the harness --out directory)")
    parser.add_argument("--out-dir", type=Path, default=None, help="default: the run folder")
    parser.add_argument(
        "--allow-fake",
        action="store_true",
        help="analyse a fake or unverified-mode run; output is watermarked (analysis-FAKE.*)",
    )
    parser.add_argument(
        "--change-log", type=Path, default=None, help="store change log if not in the run folder"
    )
    parser.add_argument(
        "--target",
        action="append",
        default=[],
        metavar="SLUG=MINOR",
        help="override a goal target price",
    )
    parser.add_argument(
        "--duration-seconds",
        type=float,
        default=None,
        help="override the run length used to extrapolate",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        targets = _parse_targets(args.target)
        if args.duration_seconds is not None and not (
            math.isfinite(args.duration_seconds) and args.duration_seconds > 0
        ):
            msg = "--duration-seconds must be a positive finite number"
            raise AnalyzeError(msg)
        data = load_run(args.run_dir, change_log=args.change_log)
        mode = run_mode(data)
        if mode != "REAL" and not args.allow_fake:
            msg = (
                f"run mode is {mode}: refusing to analyse it as evidence. Use --allow-fake to "
                "get a watermarked analysis-" + mode + ".* for rehearsal checks."
            )
            raise RefusedError(msg)
        report = analyze_run(data, targets=targets, duration_override=args.duration_seconds)
        md_path, json_path = write_report(report, args.out_dir or args.run_dir)
    except RefusedError as exc:
        print(f"analyze: {exc}", file=sys.stderr)
        return 2
    except AnalyzeError as exc:
        print(f"analyze: {exc}", file=sys.stderr)
        return 1
    print(f"analyze: wrote {md_path} and {json_path} (mode {report.mode})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
