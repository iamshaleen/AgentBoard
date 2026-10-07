# ruff: noqa: PLR2004  # the fixture's expected numbers are the point of these tests
"""`examples/live_test/analyze.py` (F-12): tables from a hand-built LT-2 run folder.

The fixture is small enough to verify by hand; the expected numbers in the comments are worked out
from it, not copied from the tool's output.

Fixture (t0 = 2026-10-07T12:00:00Z), agents ab-1..ab-4 (ab-4 = status-read control) and ind-1:

* store: lamp stock 0 at +30 (no goal change), kettle price 6499 at +90 (onset C2), lamp price 3999
  at +100 (decoy C3), lamp stock 5 at +330 (onset C4), kettle price 8999 at +600 (loss C5).
* token cost of one turn (Gemini mapping: input = uncached prompt, cached = cache read; raw =
  prompt total + output + thinking; fresh = uncached input + output + thinking): independent wake
  raw 47050 / fresh 20750 + 450 = 21200; AgentBoard `turn` raw 36010 / fresh 10350 + 260 = 10610;
  `first` raw 5350 / fresh 350; `state_change` raw 12450 / fresh 260; `status_read` (one round
  with 40 thinking tokens) raw 10410 / fresh 250.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from examples.live_test import analyze

T0 = datetime(2026, 10, 7, 12, 0, 0, tzinfo=UTC)


def at(offset: float) -> str:
    return (T0 + timedelta(seconds=offset)).isoformat()


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def tok(
    agent: str,
    wake: int,
    rnd: int,
    in_: int,
    out: int,
    think: int,
    cr: int,
    *,
    ts: float,
    queue: str | None = None,
    mode: str = "real",
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "ts": at(ts),
        "agent": agent,
        "kind": "independent" if agent.startswith("ind") else "ab",
        "wake": wake,
        "round": rnd,
        "provider": "google",
        "model": "gemini-3.5-flash-lite",
        "prompt_tokens_total": in_ + cr,
        "input_tokens": in_,
        "cache_read_input_tokens": cr,
        "cache_creation_input_tokens": 0,
        "output_tokens": out,
        "thinking_tokens": think,
        "tool_use_prompt_tokens": 0,
        "total_tokens": in_ + cr + out + think,
        "attempt": 1,
        "finish_reason": "STOP",
        "mode": mode,
    }
    if queue:
        row["queue"] = queue
    return row


#: (uncached input, output, thinking, cached input) per round of each turn type.
IND_ROUNDS = [(500, 200, 0, 1500), (20200, 150, 0, 2000), (50, 100, 0, 22350)]
TURN_ROUNDS = [(200, 80, 0, 5000), (10100, 120, 0, 5100), (50, 60, 0, 15300)]
FIRST_ROUNDS = [(300, 50, 0, 5000)]
SC_ROUNDS = [(100, 90, 0, 6000), (30, 40, 0, 6190)]
SR_ROUNDS = [(100, 60, 40, 5000), (20, 30, 0, 5160)]


class Fixture:
    def __init__(self, path: Path, mode: str = "real") -> None:
        self.path = path
        self.mode = mode
        self.tokens: dict[str, list[dict[str, Any]]] = {}
        self.wakes: list[dict[str, Any]] = []

    def turn(
        self,
        agent: str,
        wake: int,
        kind: str,
        rounds: list[tuple[int, int, int, int]],
        *,
        ts: float,
        fetched: list[str] | None = None,
        wall_ms: int = 30000,
        queue: str | None = None,
        outcome: str = "ok",
        turn_kind: str | None = None,
    ) -> None:
        for number, (i, o, th, cr) in enumerate(rounds, start=1):
            self.tokens.setdefault(agent, []).append(
                tok(agent, wake, number, i, o, th, cr, ts=ts + number, queue=queue, mode=self.mode)
            )
        self.wakes.append(
            {
                "ts": at(ts + len(rounds)),
                "agent": agent,
                "kind": kind,
                "wake": wake,
                "queue": queue,
                "llm_calls": len(rounds),
                "wall_ms": wall_ms,
                "outcome": outcome,
                "fetched": fetched or [],
                "published": [],
                **({"turn_kind": turn_kind} if turn_kind else {}),
            }
        )

    def write(self) -> Path:
        p = self.path
        p.mkdir(parents=True, exist_ok=True)
        for agent, rows in self.tokens.items():
            write_jsonl(p / f"tokens-{agent}.jsonl", rows)
        write_jsonl(p / "wakes.jsonl", self.wakes)
        return p


def build_run(path: Path, mode: str = "real") -> Path:
    fx = Fixture(path, mode)
    kettle, lamp = "aurora-kettle", "nimbus-lamp"
    for n in range(5):  # independent: 5 wakes at 0, 180, ..., 720, two pages each
        fx.turn(
            "ind-1",
            n + 1,
            "independent",
            IND_ROUNDS,
            ts=180 * n + 5,
            fetched=[kettle, lamp],
            wall_ms=45000,
        )
    fx.turn("ab-1", 1, "first", FIRST_ROUNDS, ts=10, wall_ms=20000)
    fx.turn("ab-1", 2, "turn", TURN_ROUNDS, ts=140, fetched=[kettle], wall_ms=40000, queue=kettle)
    fx.turn("ab-1", 3, "state_change", SC_ROUNDS, ts=160, wall_ms=15000)
    fx.turn("ab-2", 1, "first", FIRST_ROUNDS, ts=10, wall_ms=20000)
    fx.turn("ab-2", 2, "turn", TURN_ROUNDS, ts=390, fetched=[lamp], wall_ms=38000, queue=lamp)
    fx.turn("ab-2", 3, "state_change", SC_ROUNDS, ts=420, wall_ms=15000)
    fx.turn("ab-3", 1, "first", FIRST_ROUNDS, ts=10, wall_ms=20000)
    fx.turn("ab-3", 2, "state_change", SC_ROUNDS, ts=330, wall_ms=15000)
    fx.turn("ab-4", 1, "first", FIRST_ROUNDS, ts=10, wall_ms=20000)
    fx.turn("ab-4", 2, "turn", TURN_ROUNDS, ts=250, fetched=[kettle], wall_ms=55000, queue=kettle)
    fx.turn("ab-4", 3, "state_change", SC_ROUNDS, ts=340, wall_ms=15000)
    for n in range(5):
        fx.turn("ab-4", 4 + n, "status_read", SR_ROUNDS, ts=180 * n + 60, wall_ms=12000)
    fx.wakes.append(
        {"ts": at(100), "agent": "ab-3", "kind": "turn", "wake": 99, "outcome": "skipped"}
    )
    p = fx.write()

    (p / "run.json").write_text(
        json.dumps(
            {
                "run_id": "fx-1",
                "mode": mode,
                "t0": at(0),
                "cadences": {
                    "check_interval_seconds": 180,
                    "independent_wake_seconds": 180,
                    "ab_probe_seconds": 15,
                },
                "arms": {"agentboard": ["ab-1", "ab-2", "ab-3", "ab-4"], "independent": ["ind-1"]},
                "git_commit": "abc1234",
                "profile": {"RUN_MINUTES": 10},
                "caps": {"global_usd": 5.0, "per_agent_usd": 1.5},
            }
        ),
        encoding="utf-8",
    )
    write_jsonl(
        p / "store-changes.jsonl",
        [
            {"ts": at(0), "source": "run_start", "run_id": "fx-1"},
            {
                "ts": at(0),
                "slug": kettle,
                "price_minor": 8999,
                "stock_count": 12,
                "in_stock": True,
                "source": "reset",
            },
            {
                "ts": at(0),
                "slug": lamp,
                "price_minor": 5999,
                "stock_count": 5,
                "in_stock": True,
                "source": "reset",
            },
            {
                "ts": at(30),
                "slug": lamp,
                "price_minor": 5999,
                "stock_count": 0,
                "in_stock": False,
                "source": "schedule",
            },
            {
                "ts": at(90),
                "slug": kettle,
                "price_minor": 6499,
                "stock_count": 12,
                "in_stock": True,
                "source": "schedule",
            },
            {
                "ts": at(100),
                "slug": lamp,
                "price_minor": 3999,
                "stock_count": 0,
                "in_stock": False,
                "source": "schedule",
            },
            {"ts": at(200), "slug": kettle, "changed": False, "source": "schedule"},
            {
                "ts": at(330),
                "slug": lamp,
                "price_minor": 3999,
                "stock_count": 5,
                "in_stock": True,
                "source": "schedule",
            },
            {
                "ts": at(600),
                "slug": kettle,
                "price_minor": 8999,
                "stock_count": 12,
                "in_stock": True,
                "source": "schedule",
            },
        ],
    )

    def bel(
        agent: str,
        slug: str,
        offset: float,
        goal: bool,
        source: str = "llm",
        published: bool = False,
    ) -> dict[str, Any]:
        return {
            "ts": at(offset),
            "agent": agent,
            "kind": "independent" if agent.startswith("ind") else "ab",
            "wake": 1,
            "slug": slug,
            "price_minor": 0,
            "in_stock": True,
            "goal_met": goal,
            "fetched_store": False,
            "published": published,
            "source": source,
        }

    beliefs = [
        # ind-1: detects kettle onset +200 (110 s), lamp onset +380 (50 s), loss +740 (140 s)
        bel("ind-1", kettle, 20, False),
        bel("ind-1", lamp, 20, False),
        bel("ind-1", kettle, 200, True),
        bel("ind-1", lamp, 200, False),  # decoy handled correctly
        bel("ind-1", kettle, 380, True),
        bel("ind-1", lamp, 380, True),
        bel("ind-1", kettle, 560, True),
        bel("ind-1", lamp, 560, True),
        bel("ind-1", kettle, 740, False),
        bel("ind-1", lamp, 740, True),
        # ab-1: kettle +160 (70 s, publisher), lamp +500 (170 s), loss +690 (90 s)
        bel("ab-1", kettle, 10, False, "code"),
        bel("ab-1", kettle, 160, True, "llm", True),
        bel("ab-1", lamp, 500, True, "code"),
        bel("ab-1", kettle, 690, False, "code"),
        # ab-2: kettle +330 (240 s), lamp +420 (90 s), loss never; stale True at +650
        bel("ab-2", kettle, 330, True, "code"),
        bel("ab-2", lamp, 420, True, "llm", True),
        bel("ab-2", kettle, 650, True, "code"),
        # ab-3: kettle +330 (240 s), lamp never, loss +700 (100 s)
        bel("ab-3", kettle, 330, True, "code"),
        bel("ab-3", kettle, 700, False, "code"),
        # ab-4: kettle +340 (250 s), lamp +520 (190 s), loss +700 (100 s), then a flip back
        bel("ab-4", kettle, 340, True, "code"),
        bel("ab-4", lamp, 520, True, "code"),
        bel("ab-4", kettle, 700, False, "code"),
        bel("ab-4", kettle, 730, True, "code"),
    ]
    write_jsonl(p / "beliefs.jsonl", beliefs)
    write_jsonl(
        p / "violations.jsonl",
        [{"ts": at(400), "agent": "ab-2", "type": "store_fetch_without_lease", "slug": lamp}],
    )

    def claim(
        cid: str,
        created: float,
        agent_id: str,
        name: str,
        price: int,
        stock: bool,
        state: str,
        decided: float | None,
        verification: str,
    ) -> dict[str, Any]:
        return {
            "id": cid,
            "created_at": at(created),
            "observed_at": at(created - 2),
            "price_minor": price,
            "in_stock": stock,
            "verification": verification,
            "publisher": {"agent_id": agent_id, "display_name": name},
            "consensus": {
                "state": state,
                "validators": 2 if decided else 0,
                "agree": 2 if decided else 0,
                "decided_at": at(decided) if decided else None,
            },
        }

    (p / "status-history-aurora-kettle.json").write_text(
        json.dumps(
            {
                "items": [  # newest first, like the API
                    claim(
                        "c2c2c2c2c2",
                        680,
                        "id-ab-1",
                        "ab-1",
                        8999,
                        True,
                        "no_validators",
                        None,
                        "unverified",
                    ),
                    claim(
                        "c1c1c1c1c1",
                        145,
                        "id-ab-1",
                        "ab-1",
                        6499,
                        True,
                        "corroborated",
                        265,
                        "corroborated",
                    ),
                    claim(
                        "c0c0c0c0c0",
                        20,
                        "id-ab-1",
                        "ab-1",
                        8999,
                        True,
                        "no_validators",
                        None,
                        "unverified",
                    ),
                ],
                "next_cursor": None,
            }
        ),
        encoding="utf-8",
    )
    (p / "status-history-nimbus-lamp.json").write_text(
        json.dumps(
            {
                "items": [
                    claim(
                        "l1l1l1l1l1",
                        400,
                        "id-ab-2",
                        "ab-2",
                        3999,
                        True,
                        "corroborated",
                        520,
                        "corroborated",
                    )
                ]
            }
        ),
        encoding="utf-8",
    )
    write_jsonl(
        p / "tool-calls.jsonl",
        [
            {
                "ts": at(20),
                "agent": "ind-1",
                "wake": 1,
                "wake_kind": "independent",
                "queue": None,
                "tool": "fetch_store_page",
                "is_error": False,
                "args_chars": 30,
                "tool_result_chars": 40000,
            },
            {
                "ts": at(21),
                "agent": "ind-1",
                "wake": 1,
                "wake_kind": "independent",
                "queue": None,
                "tool": "fetch_store_page",
                "is_error": False,
                "args_chars": 30,
                "tool_result_chars": 41000,
            },
            {
                "ts": at(22),
                "agent": "ab-1",
                "wake": 2,
                "wake_kind": "turn",
                "queue": "aurora-kettle",
                "tool": "publish_status",
                "is_error": False,
                "args_chars": 200,
                "tool_result_chars": 900,
            },
        ],
    )
    (p / "preflight.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    samples: list[dict[str, Any]] = []

    def sample(
        offset: float, slug: str, assignee: str | None, kind: str | None, expires: float | None
    ) -> None:
        samples.append(
            {
                "ts": at(offset),
                "slug": slug,
                "worker_state": "ASSIGNED" if assignee else "IDLE",
                "assignee_agent_id": assignee,
                "turn_kind": kind,
                "lease_expires_at": at(expires) if expires is not None else None,
            }
        )

    for off in (120, 150, 180, 210):
        sample(off, kettle, "id-ab-1", "regular", 270)
    for off in (240, 270):
        sample(off, kettle, None, None, None)
    for off in (300, 330, 360, 390, 420):
        sample(off, kettle, "id-ab-2", "regular", 450)  # ab-2 never publishes on the kettle
    for off in (450, 480):
        sample(off, kettle, None, None, None)
    for off in (380, 410, 440, 470, 500):
        sample(off, lamp, "id-ab-2", "regular", 530)
    for off in (530, 560):
        sample(off, lamp, None, None, None)
    write_jsonl(p / "queue-samples.jsonl", samples)
    for n in (1, 2, 3, 4):
        (p / f"whoami-ab-{n}-end.json").write_text(
            json.dumps(
                {
                    "agent_id": f"id-ab-{n}",
                    "memberships": [
                        {
                            "queue_id": "q1",
                            "consecutive_misses": 1 if n == 2 else 0,
                            "quarantined_until": None,
                            "publish_count": 1,
                        },
                        {
                            "queue_id": "q2",
                            "consecutive_misses": 0,
                            "quarantined_until": None,
                            "publish_count": 0,
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
    return p


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    return build_run(tmp_path / "run")


def table(report: analyze.Report, key: str) -> analyze.Table:
    return next(t for t in report.tables if t.key == key)


def rows_by(tbl: analyze.Table, column: str) -> dict[Any, dict[str, Any]]:
    index = tbl.columns.index(column)
    return {row[index]: dict(zip(tbl.columns, row, strict=True)) for row in tbl.rows}


@pytest.fixture
def report(run_dir: Path) -> analyze.Report:
    return analyze.analyze_run(analyze.load_run(run_dir))


# ---- prices ---------------------------------------------------------------------------------


def test_prices_are_gemini_flash_lite_list_prices_with_source_and_date() -> None:
    p = analyze.PRICES
    assert (p.input_per_mtok, p.output_per_mtok, p.cache_read_per_mtok) == (0.30, 2.50, 0.03)
    assert (
        "gemini-3.5-flash-lite" in p.source and "ai.google.dev/gemini-api/docs/pricing" in p.source
    )
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.as_of)


def test_prices_equal_the_harness_prices() -> None:
    from examples.live_test.harness import config

    harness_model = str(getattr(config, "MODEL_ID", ""))
    if not harness_model.startswith("gemini"):
        pytest.skip(f"harness still prices {harness_model!r}: pin applies once it lands Gemini")
    pricing = config.PRICING
    p = analyze.PRICES
    assert (p.input_per_mtok, p.output_per_mtok, p.cache_read_per_mtok) == (
        pricing.input_per_mtok,
        pricing.output_per_mtok,
        pricing.cache_read_per_mtok,
    )


def test_dollars_follow_the_gemini_formula() -> None:
    usage = analyze.Tok(input=1_000_000, cache_read=2_000_000, output=100_000, thinking=300_000)
    # 1M x $0.30 + 2M x $0.03 + (0.1M + 0.3M thinking) x $2.50
    assert usage.usd == pytest.approx(0.30 + 0.06 + 1.00)
    assert usage.prompt_total == 3_000_000
    assert usage.raw == 3_400_000
    assert usage.fresh == 1_400_000
    assert usage.cache_read_share == pytest.approx(2 / 3)


def test_fallback_catalog_equals_the_store_catalog() -> None:
    from examples.live_test.store.catalog import PRODUCTS

    expected = {
        p.slug: (p.target_price_minor, p.initial_price_minor, p.initial_stock) for p in PRODUCTS
    }
    assert expected == analyze._FALLBACK_CATALOG


# ---- tokens ---------------------------------------------------------------------------------


def test_tokens_by_agent_sum_the_raw_usage(report: analyze.Report) -> None:
    rows = rows_by(table(report, "tokens_by_agent"), "agent")
    ind = rows["ind-1"]
    assert (ind["input (uncached)"], ind["cached input"], ind["output"], ind["thinking"]) == (
        103750,
        129250,
        2250,
        0,
    )
    assert ind["prompt total"] == 233000
    assert ind["raw"] == 5 * 47050
    assert ind["fresh"] == 5 * 21200  # uncached input 20750 + output 450 per wake
    # per wake: 20750 x 0.30 + 25850 x 0.03 + 450 x 2.50 = 8125.5 micro-dollars
    assert ind["$"] == pytest.approx(5 * 8125.5 / 1e6)
    assert ind["usage mismatches"] == 0
    assert ind["turns"] == 5
    assert ind["LLM calls"] == 15
    assert rows["ab-1"]["raw"] == 5350 + 36010 + 12450
    assert rows["ab-3"]["raw"] == 5350 + 12450
    assert rows["ab-4"]["raw"] == 5350 + 36010 + 12450 + 5 * 10410
    assert rows["ab-4"]["thinking"] == 5 * 40
    assert rows["ab-1"]["fresh"] == 350 + 10610 + 260
    assert rows["ab-1"]["role"] == "agentboard headline"
    assert rows["ab-4"]["role"].startswith("agentboard control")
    assert rows["ind-1"]["arm"] == "independent"


def test_tokens_by_arm_separate_headline_control_fleet(report: analyze.Report) -> None:
    rows = rows_by(table(report, "tokens_by_arm"), "group")
    headline = next(v for k, v in rows.items() if k.startswith("AgentBoard headline"))
    fleet = next(v for k, v in rows.items() if k.startswith("AgentBoard fleet"))
    assert headline["raw"] == 53810 + 53810 + 17800
    assert fleet["raw"] == 53810 + 53810 + 17800 + 105860
    assert fleet["thinking"] == 200
    assert 0 < fleet["cached share of prompt"] < 1
    assert any(k.startswith("AgentBoard control (ab-4)") for k in rows)


def test_tokens_by_turn_kind_attribute_rows_to_wake_kinds(report: analyze.Report) -> None:
    rows = {
        (r[0], r[1]): dict(zip(table(report, "tokens_by_turn_kind").columns, r, strict=True))
        for r in table(report, "tokens_by_turn_kind").rows
    }
    assert rows[("ab", "turn")]["turns"] == 3
    assert rows[("ab", "turn")]["raw"] == 3 * 36010
    assert rows[("ab", "turn")]["fresh per turn"] == 10610
    assert rows[("ab", "status_read")]["raw"] == 5 * 10410
    assert rows[("ab", "first")]["raw per turn"] == 5350
    assert rows[("independent", "independent")]["raw per turn"] == 47050
    assert rows[("ab", "turn")]["pages fetched"] == 3


def test_turn_percentiles_use_nearest_rank(report: analyze.Report) -> None:
    tbl = table(report, "turn_percentiles")
    rows = {(r[0], r[1], r[2]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    wall = rows[("ab", "turn", "turn s (excl. pacer wait)")]
    # wall times 40, 38, 55 s: nearest-rank p50 = 2nd smallest = 40, p90 = p95 = max = 55
    assert (wall["n"], wall["p50"], wall["p90"], wall["p95"], wall["max"]) == (
        3,
        40.0,
        55.0,
        55.0,
        55.0,
    )
    assert rows[("ab", "turn", "LLM calls")]["p50"] == 3.0


def test_percentile_helper() -> None:
    assert analyze.percentile([], 50) is None
    assert analyze.percentile([7], 95) == 7
    assert analyze.percentile(list(range(1, 11)), 50) == 5
    assert analyze.percentile(list(range(1, 11)), 90) == 9
    assert analyze.percentile(list(range(1, 11)), 100) == 10


# ---- normalisation --------------------------------------------------------------------------


def test_per_user_hour_extrapolates_the_planned_run_length(report: analyze.Report) -> None:
    tbl = table(report, "per_user_hour")
    rows = {r[0]: dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    ind = rows["independent, per user (mean of 1)"]
    assert ind["raw per run"] == 5 * 47050
    assert ind["raw per user-hour"] == pytest.approx(5 * 47050 * 6)  # 10 min planned -> x6
    fleet = rows["AgentBoard fleet total / 4 agents"]
    assert fleet["raw per run"] == pytest.approx((53810 + 53810 + 17800 + 105860) / 4)
    gated = next(v for k, v in rows.items() if k.startswith("model: AgentBoard gated"))
    # T = 3 turn-kind turns x 36010 = 108030; O = mean(first + state_change) = 17800; N = 4
    assert gated["raw per run"] == pytest.approx(108030 / 4 + 17800)
    ungated = next(v for k, v in rows.items() if k.startswith("model: AgentBoard ungated"))
    assert ungated["raw per run"] == pytest.approx(108030 / 4 + 17800 + 10410 * 5)


def test_per_check_and_change(report: analyze.Report) -> None:
    tbl = table(report, "per_check_and_change")
    rows = {(r[0], r[1].split(" (")[0]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    ind_check = rows[("independent", "per product check")]
    assert ind_check["denominator"] == 10
    assert ind_check["raw per unit"] == pytest.approx(5 * 47050 / 10)
    ab_check = rows[("AgentBoard fleet", "per product check")]
    assert ab_check["denominator"] == 3
    assert ab_check["raw per unit"] == pytest.approx(3 * 36010 / 3)
    ab_change = rows[("AgentBoard fleet", "per detected change")]
    assert ab_change["denominator"] == 3  # kettle onset, lamp onset, kettle loss
    assert ab_change["raw per unit"] == pytest.approx((53810 + 53810 + 17800 + 105860) / 3)
    ab_correct = rows[("AgentBoard fleet", "per correct detection")]
    assert ab_correct["denominator"] == 10  # ab-1 3, ab-2 2, ab-3 2, ab-4 3
    ind_correct = rows[("independent", "per correct detection")]
    assert ind_correct["denominator"] == 3


# ---- break-even and sensitivity -------------------------------------------------------------


def test_break_even_function() -> None:
    n, cont = analyze.break_even(100, 20, 60)
    assert n == 3
    assert cont == pytest.approx(2.5)
    n, cont = analyze.break_even(100, 20, 120)
    assert n == 1
    assert cont == pytest.approx(1.0)
    assert analyze.break_even(100, 60, 60) == (None, None)  # overhead alone costs as much
    assert analyze.break_even(100, 70, 60) == (None, None)
    n, cont = analyze.break_even(90, 0, 30)
    assert n == 3
    assert cont == pytest.approx(3.0)  # exact integer does not round up


def test_break_even_table_uses_measured_parameters(report: analyze.Report) -> None:
    tbl = table(report, "break_even")
    raw = next(dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows if r[0] == "raw")
    assert raw["independent per user (I)"] == 5 * 47050
    assert raw["AgentBoard fleet fetch cost (T)"] == 108030
    assert raw["per-agent overhead (O)"] == 17800
    assert raw["cost per idle status read (R)"] == 10410
    assert raw["status reads per control agent (W)"] == 5
    # I - O = 217450 > T / 1 = 108030, so one user already breaks even
    assert raw["N* gated"] == 1
    assert raw["N* ungated"] == 1
    usd = next(dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows if r[0] == "$")
    assert usd["N* gated"] == 1


def test_page_weight_sensitivity_reprices_fetching_turns(report: analyze.Report) -> None:
    f = report.model["page_tokens"]["value"]
    # independent wake: growth r1->r2 = 22200-2000-200 = 20000, r2->r3 = 22400-22200-150 = 50;
    # (20000 + 50) / 2 pages
    assert f == pytest.approx(10025)
    assert report.model["page_tokens"]["basis"] == "measured"
    tbl = table(report, "page_weight_sensitivity")
    rows = {r[0]: dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    assert {2000, 10000, 30000} <= set(rows)
    # independent turn: 2 pages, 3 rounds -> each page exposed twice (47050 raw per wake at f_m).
    # At f = 30000: + (30000 - 10025) * 2 pages * 2 exposures per wake, x5 wakes, x6 for the hour
    expected = (5 * 47050 + 5 * (30000 - 10025) * 2 * 2) * 6  # x6: 10 minutes planned
    assert rows[30000]["raw independent per user-hour"] == pytest.approx(expected)
    lighter = rows[2000]["raw independent per user-hour"]
    assert (
        lighter
        < rows[10000]["raw independent per user-hour"]
        < rows[30000]["raw independent per user-hour"]
    )
    assert tbl.rows[0][-1] == "tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl"


# ---- detection ------------------------------------------------------------------------------


def test_transitions_come_from_the_change_log(report: analyze.Report) -> None:
    rows = [
        dict(zip(table(report, "transitions").columns, r, strict=True))
        for r in table(report, "transitions").rows
    ]
    assert [(r["id"], r["product"], r["t0 + s"], r["type"]) for r in rows] == [
        ("C1", "nimbus-lamp", 30.0, "no goal change"),
        ("C2", "aurora-kettle", 90.0, "goal onset"),
        ("C3", "nimbus-lamp", 100.0, "decoy (price at or below target, out of stock)"),
        ("C4", "nimbus-lamp", 330.0, "goal onset"),
        ("C5", "aurora-kettle", 600.0, "goal loss"),
    ]
    assert all(r["source"] == "store-changes.jsonl" for r in rows)


def test_detection_latency_per_agent_and_transition(report: analyze.Report) -> None:
    tbl = table(report, "detection_by_transition")
    cells = {(r[0], r[3]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    expect = {
        ("C2", "ind-1"): 110,
        ("C4", "ind-1"): 50,
        ("C5", "ind-1"): 140,
        ("C2", "ab-1"): 70,
        ("C4", "ab-1"): 170,
        ("C5", "ab-1"): 90,
        ("C2", "ab-2"): 240,
        ("C4", "ab-2"): 90,
        ("C2", "ab-3"): 240,
        ("C5", "ab-3"): 100,
        ("C2", "ab-4"): 250,
        ("C4", "ab-4"): 190,
        ("C5", "ab-4"): 100,
    }
    for key, latency in expect.items():
        assert cells[key]["detected"] is True
        assert cells[key]["latency s (first belief of any source)"] == pytest.approx(latency), key
    assert cells[("C5", "ab-2")]["detected"] is False
    assert cells[("C5", "ab-2")]["note"] == "missed"
    assert cells[("C4", "ab-3")]["detected"] is False
    assert cells[("C2", "ab-1")]["first belief source"] == "llm"
    assert cells[("C2", "ab-1")]["published in that turn"] is True
    assert cells[("C2", "ab-2")]["first belief source"] == "code"
    assert cells[("C2", "ab-1")]["source"] == "beliefs.jsonl, store-changes.jsonl"
    assert len(tbl.rows) == 15  # 5 agents x 3 scored transitions


def test_false_positives_stale_and_missed_per_agent(report: analyze.Report) -> None:
    rows = rows_by(table(report, "detection_by_agent"), "agent")
    assert rows["ind-1"]["false positives"] == 0
    assert rows["ind-1"]["detected"] == 3
    assert rows["ab-2"]["stale beliefs"] == 1  # True at +650, after the loss, before it saw it
    assert rows["ab-2"]["false positives"] == 0
    assert rows["ab-2"]["missed"] == 1
    assert rows["ab-3"]["missed"] == 1
    assert rows["ab-4"]["false positives"] == 1  # flip back after acknowledging the loss
    assert rows["ab-4"]["stale beliefs"] == 0
    assert rows["ab-1"]["latency mean s (any source)"] == pytest.approx((70 + 170 + 90) / 3)
    assert rows["ab-1"]["code beliefs"] == 3 and rows["ab-1"]["llm beliefs"] == 1
    pooled = {
        (r[0], r[1]): dict(zip(table(report, "detection_by_arm").columns, r, strict=True))
        for r in table(report, "detection_by_arm").rows
    }
    assert pooled[("ab", "any")]["detected pairs"] == 10
    assert pooled[("ab", "any")]["transitions detected by at least one agent"] == 3
    assert pooled[("independent", "any")]["detected pairs"] == 3


def test_decoy_mistake_is_a_false_positive_and_pre_empts_the_onset(run_dir: Path) -> None:
    rows = [json.loads(line) for line in (run_dir / "beliefs.jsonl").read_text().splitlines()]
    for r in rows:
        if r["agent"] == "ind-1" and r["slug"] == "nimbus-lamp" and r["ts"] == at(200):
            r["goal_met"] = True  # claims the goal during the decoy (below target, out of stock)
    write_jsonl(run_dir / "beliefs.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run_dir))
    assert rows_by(table(report, "detection_by_agent"), "agent")["ind-1"]["false positives"] == 1
    tbl = table(report, "detection_by_transition")
    cell = next(
        dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows if r[0] == "C4" and r[3] == "ind-1"
    )
    assert cell["detected"] is False
    assert cell["note"] == "already_correct"


# ---- consensus and queue evidence -----------------------------------------------------------


def test_consensus_chain_from_status_history(report: analyze.Report) -> None:
    tbl = table(report, "consensus_chain")
    rows = {r[0]: dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    assert rows["C2"]["change to claim s"] == pytest.approx(55)  # claim at +145, change at +90
    assert rows["C2"]["claim to corroboration s"] == pytest.approx(120)
    assert rows["C2"]["change to corroboration s"] == pytest.approx(175)
    assert rows["C2"]["publisher"] == "ab-1"
    assert rows["C4"]["change to claim s"] == pytest.approx(70)
    assert rows["C4"]["claim to corroboration s"] == pytest.approx(120)
    assert rows["C5"]["change to claim s"] == pytest.approx(80)
    assert rows["C5"]["claim to corroboration s"] is None  # a loss opens no round
    assert rows["C5"]["consensus state"] == "no_validators"
    claims = table(report, "consensus_claims")
    assert len(claims.rows) == 4


def test_queue_samples_and_candidate_lease_misses(report: analyze.Report) -> None:
    rows = rows_by(table(report, "queue_samples"), "product")
    kettle = rows["aurora-kettle"]
    assert kettle["samples"] == 13
    assert kettle["assignments seen"] == 2
    # ab-1 published at +145 inside its lease; ab-2 (+300..+450) published nothing on the kettle
    assert kettle["assignments with no publish by the assignee before expiry"] == 1
    lamp = rows["nimbus-lamp"]
    assert lamp["samples"] == 7 and lamp["assignments seen"] == 1
    assert lamp["assignments with no publish by the assignee before expiry"] == 0
    by_agent = rows_by(table(report, "queue_samples_by_agent"), "agent")
    assert by_agent["ab-2"]["samples as assignee"] == 10


def test_whoami_end_and_violations(report: analyze.Report) -> None:
    rows = rows_by(table(report, "whoami_end"), "agent")
    assert rows["ab-2"]["consecutive misses (sum)"] == 1
    assert rows["ab-1"]["consecutive misses (sum)"] == 0
    out = rows_by(table(report, "outcomes_and_violations"), "agent")
    assert out["ab-2"]["violations"] == "store_fetch_without_lease=1"
    assert out["ab-3"]["skipped wakes"] == 1
    assert out["ind-1"]["pages fetched"] == 10


# ---- traceability, determinism, wording -----------------------------------------------------


def test_every_row_names_its_source_files(report: analyze.Report, run_dir: Path) -> None:
    allowed = {p.name for p in run_dir.iterdir()} | {
        "tokens-<agent>.jsonl",
        "whoami-<agent>-end.json",
        "analyze.py PRICES",
    }
    allowed |= {
        "run.json, tokens-<agent>.jsonl",
        "tokens-<agent>.jsonl, wakes.jsonl, beliefs.jsonl",
    }
    for tbl in report.tables:
        assert tbl.columns[-1] == "source", tbl.key
        for row in tbl.rows:
            source = str(row[-1])
            assert source and source != "None", (tbl.key, row)
            for name in (s.strip() for s in source.split(",")):
                assert (
                    name in allowed
                    or name.startswith(("run.json", "--duration", "observed span"))
                    or name == "wakes.jsonl"
                ), (tbl.key, name)
    doc = analyze.report_json(report)
    first = next(t for t in doc["tables"] if t["key"] == "detection_by_transition")
    assert first["rows"][0]["source"] == ["beliefs.jsonl", "store-changes.jsonl"]
    assert {i["file"] for i in doc["inputs"]} >= {"run.json", "wakes.jsonl", "tokens-ind-1.jsonl"}
    assert all(len(i["sha256"]) == 64 for i in doc["inputs"])


def test_output_is_deterministic(run_dir: Path, tmp_path: Path) -> None:
    out_a, out_b = tmp_path / "a", tmp_path / "b"
    assert analyze.main([str(run_dir), "--out-dir", str(out_a)]) == 0
    assert analyze.main([str(run_dir), "--out-dir", str(out_b)]) == 0
    for name in ("analysis.md", "analysis.json"):
        assert (out_a / name).read_bytes() == (out_b / name).read_bytes()
    doc = json.loads((out_a / "analysis.json").read_text(encoding="utf-8"))
    assert doc["mode"] == "REAL" and doc["watermark"] is None
    assert doc["prices"]["as_of"] == analyze.PRICES.as_of


def test_report_has_no_thresholds_or_verdict_wording(run_dir: Path, tmp_path: Path) -> None:
    assert analyze.main([str(run_dir), "--out-dir", str(tmp_path)]) == 0
    text = (tmp_path / "analysis.md").read_text(encoding="utf-8") + (
        tmp_path / "analysis.json"
    ).read_text(encoding="utf-8")
    assert not re.search(
        r"\b(pass|passed|passes|fail|failed|fails|failure|verdict|threshold|bar)\b",
        text,
        re.IGNORECASE,
    )
    assert "n/a" in text  # missing values are shown, never invented
    assert "Numbers only" in text


def test_markdown_tables_are_well_formed(run_dir: Path, tmp_path: Path) -> None:
    analyze.main([str(run_dir), "--out-dir", str(tmp_path)])
    lines = (tmp_path / "analysis.md").read_text(encoding="utf-8").splitlines()
    i = 0
    seen = 0
    while i < len(lines):
        if lines[i].startswith("| ") and i + 1 < len(lines) and lines[i + 1].startswith("|---"):
            width = lines[i].count(" | ")
            j = i + 2
            while j < len(lines) and lines[j].startswith("| "):
                assert lines[j].replace("\\|", "").count(" | ") == width, lines[j]
                j += 1
            seen += 1
            i = j
        else:
            i += 1
    assert seen >= 15


# ---- fake runs and degraded folders ---------------------------------------------------------


def test_fake_run_is_refused_without_the_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = build_run(tmp_path / "fake", mode="fake")
    out = tmp_path / "out"
    assert analyze.main([str(run), "--out-dir", str(out)]) == 2
    assert not out.exists()
    assert "refusing" in capsys.readouterr().err


def test_fake_run_with_flag_is_watermarked(tmp_path: Path) -> None:
    run = build_run(tmp_path / "fake", mode="FAKE MODEL")
    out = tmp_path / "out"
    assert analyze.main([str(run), "--out-dir", str(out), "--allow-fake"]) == 0
    assert not (out / "analysis.md").exists()
    md = (out / "analysis-FAKE.md").read_text(encoding="utf-8")
    assert md.splitlines()[2].startswith("> **FAKE MODEL RUN.**")
    doc = json.loads((out / "analysis-FAKE.json").read_text(encoding="utf-8"))
    assert doc["mode"] == "FAKE" and "synthetic" in doc["watermark"]


def test_mixed_modes_count_as_fake(tmp_path: Path) -> None:
    run = build_run(tmp_path / "mixed")
    rows = [json.loads(line) for line in (run / "tokens-ab-1.jsonl").read_text().splitlines()]
    rows[0]["mode"] = "fake"
    write_jsonl(run / "tokens-ab-1.jsonl", rows)
    assert analyze.run_mode(analyze.load_run(run)) == "FAKE"
    assert analyze.main([str(run), "--out-dir", str(tmp_path / "o")]) == 2


def test_unknown_mode_is_refused_then_labelled(tmp_path: Path) -> None:
    run = build_run(tmp_path / "nomode")
    (run / "run.json").unlink()
    for file in run.glob("tokens-*.jsonl"):
        rows = [json.loads(line) for line in file.read_text().splitlines()]
        for r in rows:
            r.pop("mode", None)
        write_jsonl(file, rows)
    assert analyze.main([str(run), "--out-dir", str(tmp_path / "o")]) == 2
    assert analyze.main([str(run), "--out-dir", str(tmp_path / "o"), "--allow-fake"]) == 0
    assert "RUN MODE UNKNOWN" in (tmp_path / "o" / "analysis-UNKNOWN.md").read_text(
        encoding="utf-8"
    )


def test_minimal_folder_still_analyses(tmp_path: Path) -> None:
    fx = Fixture(tmp_path / "min")
    fx.turn("ind-1", 1, "independent", IND_ROUNDS, ts=5, fetched=["aurora-kettle", "nimbus-lamp"])
    run = fx.write()
    (run / "run.json").write_text(
        json.dumps({"run_id": "m", "mode": "real", "run_minutes": 15}), encoding="utf-8"
    )
    report = analyze.analyze_run(analyze.load_run(run))
    assert any("no store change log" in w for w in report.warnings)
    keys = {t.key for t in report.tables}
    assert "tokens_by_agent" in keys and "transitions" not in keys and "queue_samples" not in keys
    assert (
        rows_by(table(report, "per_user_hour"), "basis")["independent, per user (mean of 1)"][
            "raw per run"
        ]
        == 47050
    )
    be = next(
        dict(zip(table(report, "break_even").columns, r, strict=True))
        for r in table(report, "break_even").rows
    )
    assert be["N* gated"] is None  # no AgentBoard arm: n/a, nothing invented


def test_missing_mandatory_files_and_bad_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert analyze.main([str(empty)]) == 1
    assert "no tokens-" in capsys.readouterr().err
    bad = build_run(tmp_path / "bad")
    (bad / "wakes.jsonl").write_text("{not json}\n", encoding="utf-8")
    assert analyze.main([str(bad)]) == 1
    assert "wakes.jsonl:1" in capsys.readouterr().err
    assert analyze.main([str(tmp_path / "nope")]) == 1


def test_cli_option_validation(run_dir: Path, tmp_path: Path) -> None:
    assert (
        analyze.main([str(run_dir), "--out-dir", str(tmp_path), "--duration-seconds", "nan"]) == 1
    )
    assert analyze.main([str(run_dir), "--out-dir", str(tmp_path), "--duration-seconds", "-5"]) == 1
    assert analyze.main([str(run_dir), "--out-dir", str(tmp_path), "--target", "bad"]) == 1
    assert (
        analyze.main(
            [
                str(run_dir),
                "--out-dir",
                str(tmp_path),
                "--duration-seconds",
                "1800",
                "--target",
                "nimbus-lamp=4499",
            ]
        )
        == 0
    )
    doc = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))
    assert doc["model"]["scale_to_user_hour"] == pytest.approx(2.0)


def test_analyze_does_not_touch_the_network_or_clock() -> None:
    source = Path(analyze.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "httpx",
        "requests",
        "urllib",
        "socket",
        "datetime.now",
        "utcnow",
        "time.time",
        "random",
    ):
        assert forbidden not in source, forbidden


# ---- docs stay in step with the profile -----------------------------------------------------

_LIVE_TEST = Path(analyze.__file__).parent
_DOCS = [
    _LIVE_TEST / "README.md",
    _LIVE_TEST / "TIMING.md",
    _LIVE_TEST.parents[1] / "docs/live-test/SMOKE.md",
]


def test_docs_quote_the_profile_values() -> None:
    from examples.live_test import profile

    readme = (_LIVE_TEST / "README.md").read_text(encoding="utf-8")
    timing = (_LIVE_TEST / "TIMING.md").read_text(encoding="utf-8")
    for text in (readme, timing):
        assert str(profile.SERVER_PORT) in text
        assert re.search(r"(?<![\w_])WAKE_SECONDS", text) is None  # replaced by AB_PROBE / IND_WAKE
    for value in (
        profile.CHECK_INTERVAL_SECONDS,
        profile.LEASE_SECONDS,
        profile.AB_PROBE_SECONDS,
        profile.IND_WAKE_SECONDS,
        profile.TURN_TIMEOUT_SECONDS,
        profile.P95_TURN_SECONDS,
        profile.CLOCK_SKEW_SECONDS,
        profile.QUARANTINE_BASE_SECONDS,
        profile.QUARANTINE_MAX_SECONDS,
    ):
        assert re.search(rf"\b{value}\b", timing), value
    assert (
        f"{profile.RUN_MINUTES}-minute" in readme or f"**{profile.RUN_MINUTES}-minute**" in readme
    )


def test_docs_have_no_stale_60_minute_profile() -> None:
    for doc in _DOCS:
        text = doc.read_text(encoding="utf-8")
        assert "420 s" not in text and "Lease 360" not in text and "360 / 420" not in text, doc.name
        assert "60-minute" not in text and "$12" not in text, doc.name
        assert "http://127.0.0.1:8000" not in text, doc.name


def test_tool_call_sizes_cross_check_the_page_weight(report: analyze.Report) -> None:
    note = " ".join(table(report, "page_weight_sensitivity").notes)
    assert "2 fetch_store_page results, mean 40500 characters" in note
    assert "tool-calls.jsonl" in table(report, "page_weight_sensitivity").rows[0][-1]
    assert report.model["page_tokens"]["basis"] == "measured"  # usage deltas win when available


def test_tool_call_sizes_are_the_fallback_page_measure(tmp_path: Path) -> None:
    run = build_run(tmp_path / "chars")
    for file in run.glob("tokens-*.jsonl"):
        rows = [json.loads(line) for line in file.read_text().splitlines()]
        for r in rows:
            r["wake"] = 900 + (r["wake"] or 0)  # no wake line matches: nothing to measure growth on
        write_jsonl(file, rows)
    report = analyze.analyze_run(analyze.load_run(run))
    assert report.model["page_tokens"]["value"] == pytest.approx(40500 / 4)
    assert any("tool_result_chars / 4" in w for w in report.warnings)


def test_wake_kind_attributes_orphan_token_rows(tmp_path: Path) -> None:
    run = build_run(tmp_path / "wk")
    rows = [json.loads(line) for line in (run / "tokens-ab-3.jsonl").read_text().splitlines()]
    for r in rows:
        r["wake"] += 500
        r["wake_kind"] = "first"
    write_jsonl(run / "tokens-ab-3.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run))
    kinds = {(r[0], r[1]) for r in table(report, "tokens_by_turn_kind").rows}
    assert ("ab", "unattributed") not in kinds
    assert any("matched no wakes.jsonl" in w for w in report.warnings)


def test_incomplete_status_history_is_warned(tmp_path: Path) -> None:
    run = build_run(tmp_path / "inc")
    path = run / "status-history-nimbus-lamp.json"
    payload = json.loads(path.read_text())
    payload["complete"] = False
    path.write_text(json.dumps(payload), encoding="utf-8")
    report = analyze.analyze_run(analyze.load_run(run))
    assert any("status history incomplete" in w and "nimbus-lamp" in w for w in report.warnings)


def test_latency_is_reported_per_belief_source(report: analyze.Report) -> None:
    per_agent = rows_by(table(report, "detection_by_agent"), "agent")
    # ab-1: kettle onset by an llm belief (70 s); lamp onset (170 s) and loss (90 s) by code reads
    assert per_agent["ab-1"]["detected by llm belief"] == 1
    assert per_agent["ab-1"]["latency mean llm s"] == pytest.approx(70)
    assert per_agent["ab-1"]["detected by code belief"] == 2
    assert per_agent["ab-1"]["latency mean code s"] == pytest.approx(130)
    assert per_agent["ind-1"]["detected by code belief"] == 0
    assert per_agent["ind-1"]["latency mean code s"] is None
    tbl = table(report, "detection_by_transition")
    cell = {(r[0], r[3]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    assert cell[("C2", "ab-1")]["latency llm s"] == pytest.approx(70)
    assert cell[("C2", "ab-1")]["latency code s"] is None
    assert cell[("C2", "ab-2")]["latency code s"] == pytest.approx(240)
    pooled = {
        (r[0], r[1]): dict(zip(table(report, "detection_by_arm").columns, r, strict=True))
        for r in table(report, "detection_by_arm").rows
    }
    # matching sources: AgentBoard model beliefs (ab-1 70 s, ab-2 90 s) vs the independent agent's
    assert pooled[("ab", "llm")]["detected pairs"] == 2
    assert pooled[("ab", "llm")]["latency mean s"] == pytest.approx(80)
    assert pooled[("independent", "llm")]["detected pairs"] == 3
    assert pooled[("independent", "llm")]["latency mean s"] == pytest.approx((110 + 50 + 140) / 3)
    assert pooled[("ab", "code")]["detected pairs"] == 8
    assert ("independent", "code") not in pooled


def test_harness_events_surface_when_present_and_tolerate_absence(tmp_path: Path) -> None:
    run = build_run(tmp_path / "ev")
    report = analyze.analyze_run(analyze.load_run(run))
    events = rows_by(table(report, "harness_events"), "agent")
    assert events["ab-1"]["blocked tool calls"] == 0 and events["ab-1"]["fatal API errors"] == 0
    assert not any("ARM DAMAGED" in w for w in report.warnings)

    violations = [
        {"ts": at(1), "agent": "ab-2", "type": "blocked_tool_call"},
        {"ts": at(2), "agent": "ab-2", "type": "blocked_tool_call"},
        {"ts": at(3), "agent": "ab-3", "type": "published_free_text"},
    ]
    write_jsonl(run / "violations.jsonl", violations)
    wakes = [json.loads(line) for line in (run / "wakes.jsonl").read_text().splitlines()]
    for w in wakes:
        if w["agent"] == "ab-1" and w["kind"] == "turn":
            w["outcome"] = "error"
            w["transient_errors"] = 2
        if w["agent"] == "ab-4" and w["kind"] == "first":
            w["outcome"] = "fatal"
        if w["agent"] == "ind-1" and w["wake"] == 1:
            w["truncated_tool_calls"] = 3
    write_jsonl(run / "wakes.jsonl", wakes)
    calls = [json.loads(line) for line in (run / "tool-calls.jsonl").read_text().splitlines()]
    calls.append(
        {
            "agent": "ab-1",
            "wake": 2,
            "tool": "get_latest_status",
            "is_error": True,
            "truncated": True,
        }
    )
    write_jsonl(run / "tool-calls.jsonl", calls)
    (run / "run.json").write_text(
        json.dumps(
            {"run_id": "fx-1", "mode": "real", "arm_damaged": {"agentboard": "3 fatal errors"}}
        ),
        encoding="utf-8",
    )
    report = analyze.analyze_run(analyze.load_run(run))
    events = rows_by(table(report, "harness_events"), "agent")
    assert events["ab-2"]["blocked tool calls"] == 2
    assert events["ab-3"]["published free text"] == 1
    assert events["ab-1"]["turns lost to transient errors"] == 1
    assert events["ab-1"]["transient API errors retried"] == 2
    assert events["ab-1"]["tool-call errors"] == 1
    assert events["ab-1"]["MCP results truncated"] == 1
    assert events["ab-4"]["fatal API errors"] == 1
    assert events["ind-1"]["tool calls cut by a max_tokens stop"] == 3
    assert any(w.startswith("ARM DAMAGED marker: run.json.arm_damaged") for w in report.warnings)


def test_new_harness_records_are_recognised(tmp_path: Path) -> None:
    run = build_run(tmp_path / "t208")
    write_jsonl(
        run / "violations.jsonl",
        [
            {"agent": "ab-2", "type": "blocked_tool_call"},
            {"agent": "ab-2", "type": "flag_status_call"},
            {"agent": "ab-2", "type": "arm_damaged", "reason": "membership inactive"},
        ],
    )
    calls = [json.loads(line) for line in (run / "tool-calls.jsonl").read_text().splitlines()]
    calls.append(
        {"agent": "ab-2", "wake": 2, "tool": "leave_queue", "blocked": True, "is_error": True}
    )
    write_jsonl(run / "tool-calls.jsonl", calls)
    wakes = [json.loads(line) for line in (run / "wakes.jsonl").read_text().splitlines()]
    for w in wakes:
        if w["agent"] == "ab-1" and w["kind"] == "turn":
            w["outcome"] = "transient"
            w["retry"] = True
    write_jsonl(run / "wakes.jsonl", wakes)
    (run / "summary.md").write_text(
        "# s\n- **AGENT DEAF**: ab-3 deaf\n- cap overshoot: $0.1\n", encoding="utf-8"
    )
    meta = json.loads((run / "run.json").read_text())
    meta["stop_reason"] = "agents_deaf"
    (run / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    report = analyze.analyze_run(analyze.load_run(run))
    events = rows_by(table(report, "harness_events"), "agent")
    # the blocked call is a violation and a flagged tool-call row: one event, not two
    assert events["ab-2"]["blocked tool calls"] == 1
    assert events["ab-2"]["flag_status calls"] == 1
    assert events["ab-2"]["arm_damaged records"] == 1
    assert events["ab-1"]["turns lost to transient errors"] == 1
    assert events["ab-1"]["turns re-run (retry)"] == 1
    warnings = " | ".join(report.warnings)
    assert "run stop reason: agents_deaf" in warnings
    assert "AGENT DEAF" in warnings and "cap overshoot" in warnings
    assert "ARM DAMAGED marker: violations.jsonl: arm_damaged (ab-2)" in warnings


# ---- Gemini usage, file modes, already_correct (T-209) -----------------------------------------


def test_usage_mismatch_is_recomputed_per_call(tmp_path: Path) -> None:
    run = build_run(tmp_path / "mm")
    rows = [json.loads(line) for line in (run / "tokens-ab-3.jsonl").read_text().splitlines()]
    rows[0]["total_tokens"] += 7  # total no longer adds up
    rows[1]["prompt_tokens_total"] -= 1  # prompt total != uncached + cached
    write_jsonl(run / "tokens-ab-3.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run))
    by_agent = rows_by(table(report, "tokens_by_agent"), "agent")
    assert by_agent["ab-3"]["usage mismatches"] == 2
    assert by_agent["ab-1"]["usage mismatches"] == 0
    assert any(w.startswith("usage_mismatch on 2 model call(s)") for w in report.warnings)


def test_reported_usage_mismatch_flag_counts(tmp_path: Path) -> None:
    run = build_run(tmp_path / "flag")
    rows = [json.loads(line) for line in (run / "tokens-ab-1.jsonl").read_text().splitlines()]
    rows[0]["usage_mismatch"] = True
    write_jsonl(run / "tokens-ab-1.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run))
    assert rows_by(table(report, "tokens_by_agent"), "agent")["ab-1"]["usage mismatches"] == 1


def test_rows_without_the_optional_gemini_fields_still_load(tmp_path: Path) -> None:
    run = build_run(tmp_path / "min-usage")
    rows = [json.loads(line) for line in (run / "tokens-ab-1.jsonl").read_text().splitlines()]
    for r in rows:
        for key in ("prompt_tokens_total", "total_tokens", "thinking_tokens", "finish_reason"):
            r.pop(key)
    write_jsonl(run / "tokens-ab-1.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run))
    row = rows_by(table(report, "tokens_by_agent"), "agent")["ab-1"]
    assert row["raw"] == 53810 and row["thinking"] == 0 and row["usage mismatches"] == 0


def test_thinking_tokens_are_billed_at_the_output_rate(report: analyze.Report) -> None:
    row = rows_by(table(report, "tokens_by_agent"), "agent")["ab-4"]
    # status_read: 120 uncached, 10160 cached, 90 output, 40 thinking per turn; x5
    per_turn = (120 * 0.30 + 10160 * 0.03 + (90 + 40) * 2.50) / 1e6
    first_turn = (300 * 0.30 + 5000 * 0.03 + 50 * 2.50) / 1e6
    assert row["thinking"] == 200
    assert row["$"] > 5 * per_turn + first_turn


def test_finish_reasons_and_attempts_are_surfaced(tmp_path: Path) -> None:
    run = build_run(tmp_path / "fin")
    rows = [json.loads(line) for line in (run / "tokens-ab-2.jsonl").read_text().splitlines()]
    rows[0]["finish_reason"] = "MAX_TOKENS"
    rows[1]["finish_reason"] = "MALFORMED_FUNCTION_CALL"
    rows[1]["attempt"] = 2
    write_jsonl(run / "tokens-ab-2.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run))
    events = rows_by(table(report, "harness_events"), "agent")
    assert events["ab-2"]["finish reasons other than STOP"] == (
        "MALFORMED_FUNCTION_CALL=1, MAX_TOKENS=1"
    )
    assert events["ab-2"]["API attempts beyond the first"] == 1
    assert events["ab-1"]["finish reasons other than STOP"] is None


def test_run_table_shows_provider_fields(tmp_path: Path) -> None:
    run = build_run(tmp_path / "prov")
    meta = json.loads((run / "run.json").read_text())
    meta.update({"provider": "google", "model": "gemini-3.5-flash-lite", "thinking_level": "low"})
    (run / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    report = analyze.analyze_run(analyze.load_run(run))
    items = {r[0]: r[1] for r in table(report, "run").rows}
    assert items["provider"] == "google" and items["thinking level"] == "low"
    assert items["model"] == "gemini-3.5-flash-lite"


def test_analysis_files_are_private(run_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "private"
    assert analyze.main([str(run_dir), "--out-dir", str(out)]) == 0
    for name in ("analysis.md", "analysis.json"):
        assert (out / name).stat().st_mode & 0o777 == 0o600
    (out / "analysis.md").chmod(0o644)  # an existing file is tightened too
    assert analyze.main([str(run_dir), "--out-dir", str(out)]) == 0
    assert (out / "analysis.md").stat().st_mode & 0o777 == 0o600


def test_already_correct_is_neither_missed_nor_detected(report: analyze.Report) -> None:
    # make ab-3 believe "goal not met" before the kettle loss (it already was right at +600)
    tbl = table(report, "detection_by_agent")
    assert "already correct" in tbl.columns
    rows = rows_by(tbl, "agent")
    assert rows["ab-2"]["missed"] == 1 and rows["ab-2"]["already correct"] == 0


def test_agent_that_was_already_right_is_not_scored_missed(tmp_path: Path) -> None:
    run = build_run(tmp_path / "ac")
    rows = [json.loads(line) for line in (run / "beliefs.jsonl").read_text().splitlines()]
    # ab-2 shows "not met" for the kettle at +560, before the loss at +600, and never again after it
    rows = [
        r
        for r in rows
        if not (r["agent"] == "ab-2" and r["slug"] == "aurora-kettle" and r["ts"] == at(650))
    ]
    rows.append(
        {
            **rows[0],
            "agent": "ab-2",
            "slug": "aurora-kettle",
            "ts": at(560),
            "goal_met": False,
            "source": "code",
        }
    )
    write_jsonl(run / "beliefs.jsonl", rows)
    report = analyze.analyze_run(analyze.load_run(run))
    detail = table(report, "detection_by_transition")
    cell = next(
        dict(zip(detail.columns, r, strict=True))
        for r in detail.rows
        if r[0] == "C5" and r[3] == "ab-2"
    )
    assert cell["detected"] is False and cell["note"] == "already_correct"
    agent = rows_by(table(report, "detection_by_agent"), "agent")["ab-2"]
    assert agent["missed"] == 0 and agent["already correct"] == 1 and agent["detected"] == 2


def test_docs_name_gemini_and_no_anthropic() -> None:
    for doc in _DOCS:
        text = doc.read_text(encoding="utf-8")
        assert not re.search(r"anthropic|sonnet|claude|sk-ant", text, re.IGNORECASE), doc.name
        assert "GEMINI_API_KEY" in text or doc.name == "TIMING.md", doc.name
    readme = (_LIVE_TEST / "README.md").read_text(encoding="utf-8")
    assert "gemini-3.5-flash-lite" in readme
    # the zsh-safe cleanup line spells out the DB files instead of a glob (gate finding L1)
    assert "livetest.db*" not in readme.replace("`livetest.db*` glob", "")
    assert "livetest.db-wal" in readme and "livetest.db-shm" in readme
    assert "only when there is at least one violation" in readme  # gate finding L4
    smoke = (_LIVE_TEST.parents[1] / "docs/live-test/SMOKE.md").read_text(encoding="utf-8")
    assert "$0.50" in smoke and "$0.25" in smoke and "min($2.00, 4 x S)" in smoke
    assert "usage mismatches" in smoke and "parallel function calls" in smoke


def test_readme_lists_the_harness_guards() -> None:
    from examples.live_test.harness import cli

    readme = (_LIVE_TEST / "README.md").read_text(encoding="utf-8")
    for name in (*cli.FORBIDDEN_ENV, "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        assert name in readme, name
    help_text = cli.build_parser().format_help()
    for flag in (
        "--allow-proxy",
        "--schema-fallback",
        "--allow-mutating-tools",
        "--allow-high-cap",
        "--start-stagger-seconds",
        "--max-concurrent-llm-calls",
        "--min-llm-call-spacing-ms",
        "--declare-all-mcp-tools",
    ):
        assert flag in readme and flag in help_text, flag


# ---- pacing and rate limits (T-212) ------------------------------------------------------------


def _pacing_run(tmp_path: Path) -> Path:
    run = build_run(tmp_path / "pace")
    rows = [json.loads(line) for line in (run / "tokens-ab-1.jsonl").read_text().splitlines()]
    for r in rows:
        r["duration_ms"] = 2000
    rows[0]["pacer_wait_ms"] = 3000  # first call of ab-1 waited 3 s at the pacer
    rows[4]["pacer_wait_ms"] = 1000
    write_jsonl(run / "tokens-ab-1.jsonl", rows)
    wakes = [json.loads(line) for line in (run / "wakes.jsonl").read_text().splitlines()]
    for w in wakes:
        if w["agent"] == "ab-1" and w["kind"] == "turn":
            w["wall_ms"] = 50000
            w["pacer_wait_ms"] = 10000  # 40 s of model time
    write_jsonl(run / "wakes.jsonl", wakes)
    write_jsonl(
        run / "rate-limits.jsonl",
        [
            {
                "ts": at(5),
                "agent": "ab-2",
                "wake": 1,
                "attempt": 1,
                "retry_after": 4.0,
                "cooldown_seconds": 4.0,
            },
            {
                "ts": at(9),
                "agent": "ab-2",
                "wake": 1,
                "attempt": 2,
                "retry_after": None,
                "cooldown_seconds": 5.0,
            },
            {
                "ts": at(50),
                "agent": "ind-1",
                "wake": 1,
                "attempt": 1,
                "retry_after": None,
                "cooldown_seconds": 0,
            },
        ],
    )
    meta = json.loads((run / "run.json").read_text())
    meta["pacing"] = {"stagger_seconds": 30, "max_concurrent_llm_calls": 2}
    (run / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    return run


def test_pacing_table_counts_delays_and_429s(tmp_path: Path) -> None:
    report = analyze.analyze_run(analyze.load_run(_pacing_run(tmp_path)))
    tbl = table(report, "pacing")
    rows = rows_by(tbl, "agent")
    assert rows["ab-1"]["calls delayed by the pacer"] == 2
    assert rows["ab-1"]["total pacer wait s"] == pytest.approx(4.0)
    assert rows["ab-1"]["max pacer wait s"] == pytest.approx(3.0)
    assert rows["ab-2"]["429 responses"] == 2
    assert rows["ab-2"]["cool-downs"] == 2
    assert rows["ab-2"]["total cool-down s"] == pytest.approx(9.0)
    assert rows["ind-1"]["429 responses"] == 1 and rows["ind-1"]["cool-downs"] == 0
    total = rows["all agents"]
    assert total["429 responses"] == 3 and total["calls delayed by the pacer"] == 2
    assert total["model calls"] == sum(
        r["model calls"] for k, r in rows.items() if k != "all agents"
    )
    assert any(n.startswith("run.json pacing:") for n in tbl.notes)
    assert "rate-limits.jsonl" in tbl.rows[0][-1]


def test_turn_percentiles_exclude_the_pacer_wait(tmp_path: Path) -> None:
    report = analyze.analyze_run(analyze.load_run(_pacing_run(tmp_path)))
    tbl = table(report, "turn_percentiles")
    rows = {(r[0], r[1], r[2]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    # ab turn wall times: ab-1 50 s (10 s pacer wait), ab-2 38 s, ab-4 55 s -> model time 40, 38, 55
    model = rows[("ab", "turn", "turn s (excl. pacer wait)")]
    assert (model["p50"], model["max"]) == (40.0, 55.0)
    wall = rows[("ab", "turn", "wall s (incl. pacer wait)")]
    assert wall["p50"] == 50.0
    assert rows[("ab", "turn", "pacer wait s")]["max"] == 10.0
    assert rows[("ab", "turn", "model call s")]["p50"] == 2.0


def test_pacer_wait_falls_back_to_the_token_rows(tmp_path: Path) -> None:
    run = _pacing_run(tmp_path)
    wakes = [json.loads(line) for line in (run / "wakes.jsonl").read_text().splitlines()]
    for w in wakes:
        w.pop("pacer_wait_ms", None)
    write_jsonl(run / "wakes.jsonl", wakes)
    report = analyze.analyze_run(analyze.load_run(run))
    turn = next(
        t
        for t in analyze.build_turns(analyze.load_run(run))[0]
        if t.agent == "ab-1" and t.kind == "first"
    )
    assert turn.pacer_ms == 3000  # sum of its token rows
    assert table(report, "pacing").rows  # still builds


def test_pacing_table_tolerates_a_run_without_pacer_data(report: analyze.Report) -> None:
    rows = rows_by(table(report, "pacing"), "agent")
    assert rows["all agents"]["calls delayed by the pacer"] == 0
    assert rows["all agents"]["429 responses"] == 0


def test_docs_describe_the_ten_minute_run() -> None:
    from examples.live_test import profile

    assert profile.RUN_MINUTES == 10
    readme = (_LIVE_TEST / "README.md").read_text(encoding="utf-8")
    timing = (_LIVE_TEST / "TIMING.md").read_text(encoding="utf-8")
    smoke = (_LIVE_TEST.parents[1] / "docs/live-test/SMOKE.md").read_text(encoding="utf-8")
    assert "schedule-10min.json" in readme and "--minutes 10" in readme
    assert "rate-limits.jsonl" in readme and "Pacing:" in readme
    assert "schedule-10min.json" in timing and "4 wakes" in timing
    assert "min($2.00, 4 x S)" in smoke
    for text in (readme, timing, smoke):
        assert "--minutes 15" not in text and "min($2.00, 6 x S)" not in text
    assert (_LIVE_TEST / "schedules" / "schedule-10min.json").is_file()


# ---- run-1 fixes: turn gate, declared tools, belief guard (T-216..T-218) ----------------------


def _with_gate_data(tmp_path: Path) -> Path:
    """The fixture run plus what T-216/T-217 write: zero-call turns, gate waits, declared tools."""
    run = build_run(tmp_path / "gate")
    wakes = [json.loads(line) for line in (run / "wakes.jsonl").read_text().splitlines()]
    for w in wakes:
        if w["agent"] == "ab-1" and w["kind"] == "turn":
            w["gate_wait_ms"] = 12000
    for n, (kind, outcome) in enumerate(
        [("turn", "superseded"), ("state_change", "preempted"), ("first", "skipped_backlog")], 90
    ):
        wakes.append(
            {
                "ts": at(300 + n),
                "agent": "ab-1",
                "kind": kind,
                "wake": n,
                "queue": None,
                "llm_calls": 0,
                "wall_ms": 0,
                "outcome": outcome,
                "fetched": [],
                "published": [],
            }
        )
    write_jsonl(run / "wakes.jsonl", wakes)
    meta = json.loads((run / "run.json").read_text())
    meta["declared_tools"] = {
        "agentboard": {
            "mcp": ["whoami", "get_queue"],
            "local": ["fetch_store_page"],
            "chars": 6437,
        },
        "independent": {"mcp": [], "local": ["fetch_store_page"], "chars": 1145},
    }
    meta["pacing"] = {"turns_per_agent": "one at a time (T-216)"}
    (run / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    return run


def test_turns_without_a_model_call_are_left_out_of_per_turn_tables(
    report: analyze.Report, tmp_path: Path
) -> None:
    changed = analyze.analyze_run(analyze.load_run(_with_gate_data(tmp_path)))

    def kind_rows(r: analyze.Report) -> dict[Any, list[Any]]:
        tbl = table(r, "tokens_by_turn_kind")
        return {(row[0], row[1]): row[2:] for row in tbl.rows}

    assert kind_rows(changed) == kind_rows(report)  # no new turn, no diluted mean
    base_pct, new_pct = table(report, "turn_percentiles"), table(changed, "turn_percentiles")

    def without_gate_wait(tbl: analyze.Table) -> list[list[Any]]:
        return [r for r in tbl.rows if r[2] != "gate wait s"]

    assert without_gate_wait(new_pct) == without_gate_wait(base_pct)
    # ... while the turn-outcomes table keeps them
    outcomes = rows_by(table(changed, "outcomes_and_violations"), "agent")["ab-1"]["turn outcomes"]
    assert "superseded=1" in outcomes and "preempted=1" in outcomes
    assert "skipped_backlog=1" in outcomes
    # the per-user model inputs do not move either
    assert table(changed, "break_even").rows == table(report, "break_even").rows


def test_turn_percentiles_report_the_gate_wait(tmp_path: Path) -> None:
    report = analyze.analyze_run(analyze.load_run(_with_gate_data(tmp_path)))
    tbl = table(report, "turn_percentiles")
    rows = {(r[0], r[1], r[2]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    assert rows[("ab", "turn", "gate wait s")]["max"] == 12.0
    assert rows[("independent", "independent", "gate wait s")]["max"] == 0.0  # absent -> 0


def test_run_table_shows_declared_tools_and_turn_policy(tmp_path: Path) -> None:
    report = analyze.analyze_run(analyze.load_run(_with_gate_data(tmp_path)))
    run = rows_by(table(report, "run"), "item")
    assert "agentboard: 2 MCP + 1 harness tools, 6437 chars (whoami, get_queue" in str(
        run["declared tools"]["value"]
    )
    assert "independent: 0 MCP + 1 harness tools, 1145 chars" in str(run["declared tools"]["value"])
    assert run["turn policy"]["value"] == "one at a time (T-216)"
    # a run from before T-216/T-217 says so instead of staying silent
    old = build_run(tmp_path / "old")
    meta = json.loads((old / "run.json").read_text())
    meta.pop("declared_tools", None)
    (old / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    old_run = rows_by(table(analyze.analyze_run(analyze.load_run(old)), "run"), "item")
    assert old_run["declared tools"]["value"] == "n/a (before T-216/T-217)"
    assert old_run["turn policy"]["value"] == "n/a (before T-216/T-217)"


def test_belief_refusals_do_not_change_detection(run_dir: Path, tmp_path: Path) -> None:
    """Refused reports never reach beliefs.jsonl; the violations recording them are only counted."""
    plain = analyze.analyze_run(analyze.load_run(run_dir))
    noisy_dir = build_run(tmp_path / "noisy")
    existing = [
        json.loads(line)
        for line in (noisy_dir / "violations.jsonl").read_text().splitlines()
        if line
    ]
    refusals = [
        {
            "ts": at(100 + n),
            "agent": agent,
            "wake": 1,
            "wake_kind": "first",
            "type": "belief_refused",
            "reason": reason,
            "slug": "aurora-kettle",
        }
        for n, (agent, reason) in enumerate(
            [("ab-1", "not_observed"), ("ab-2", "duplicate"), ("ind-1", "null_price")]
        )
    ]
    write_jsonl(noisy_dir / "violations.jsonl", [*existing, *refusals])
    noisy = analyze.analyze_run(analyze.load_run(noisy_dir))
    detection = [t.key for t in plain.tables if t.key.startswith("detection_")]
    assert detection, "the fixture must have detection tables"
    for key in detection:
        assert table(noisy, key).rows == table(plain, key).rows, key
    outcomes = rows_by(table(noisy, "outcomes_and_violations"), "agent")
    assert "belief_refused=1" in outcomes["ab-1"]["violations"]


def test_belief_mismatches_are_counted_in_the_harness_events_without_changing_detection(
    run_dir: Path, tmp_path: Path
) -> None:
    """SEC-LT-20: an accepted report that contradicts the observation is a `belief_mismatch`
    violation: counted per agent, never part of the detection scoring."""
    plain = analyze.analyze_run(analyze.load_run(run_dir))
    noisy_dir = build_run(tmp_path / "mismatch")
    existing = [
        json.loads(line)
        for line in (noisy_dir / "violations.jsonl").read_text().splitlines()
        if line
    ]
    mismatches = [
        {
            "ts": at(100 + n),
            "agent": "ab-2",
            "wake": 1,
            "wake_kind": "first",
            "type": "belief_mismatch",
            "slug": "aurora-kettle",
            "fields": ["price_minor"],
        }
        for n in range(2)
    ]
    write_jsonl(noisy_dir / "violations.jsonl", [*existing, *mismatches])
    noisy = analyze.analyze_run(analyze.load_run(noisy_dir))
    rows = rows_by(table(noisy, "harness_events"), "agent")
    assert rows["ab-2"]["belief mismatches"] == 2 and rows["ab-1"]["belief mismatches"] == 0
    assert all(
        r["belief mismatches"] == 0
        for r in rows_by(table(plain, "harness_events"), "agent").values()
    )
    for t in plain.tables:
        if t.key.startswith("detection_"):
            assert table(noisy, t.key).rows == t.rows, t.key


# ---- N AgentBoard agents (T-224, DESIGN 11.3) -----------------------------------------------


def build_consensus_run(path: Path, n_ab: int = 4) -> Path:
    """`n_ab` AgentBoard agents (no control), 1 independent wake. Fleet `turn`s: two regular and
    two verification, each TURN_ROUNDS (raw 36010). Hand-worked at n_ab = 4: T_regular = 72020,
    T_verification = 72020, q(run) = 2, O = one `first` turn (5350), I = 47050."""
    fx = Fixture(path)
    fx.turn("ind-1", 1, "independent", IND_ROUNDS, ts=5, fetched=["aurora-kettle"])
    for n in range(1, n_ab + 1):
        fx.turn(f"ab-{n}", 1, "first", FIRST_ROUNDS, ts=10, wall_ms=20000)
    kettle = "aurora-kettle"
    for number, (agent, kind) in enumerate(
        [
            ("ab-1", "regular"),
            ("ab-1", "regular"),
            ("ab-2", "verification"),
            ("ab-3", "verification"),
        ],
        start=2,
    ):
        fx.turn(
            agent, number, "turn", TURN_ROUNDS, ts=100 + 60 * number,
            fetched=[kettle], queue=kettle, turn_kind=kind,
        )  # fmt: skip
    out = fx.write()
    (out / "run.json").write_text(
        json.dumps(
            {
                "run_id": "fx-n",
                "mode": "real",
                "t0": at(0),
                "arms": {
                    "agentboard": [f"ab-{n}" for n in range(1, n_ab + 1)],
                    "independent": ["ind-1"],
                },
            }
        ),
        encoding="utf-8",
    )
    return out


def test_agents_sort_naturally(tmp_path: Path) -> None:
    run = build_consensus_run(tmp_path / "ten", n_ab=10)
    for n in (10, 2, 1, 9):  # written in an order that a string sort would also get wrong
        (run / f"whoami-ab-{n}-end.json").write_text(
            json.dumps({"agent_id": f"id-ab-{n}", "memberships": []}), encoding="utf-8"
        )
    report = analyze.analyze_run(analyze.load_run(run))
    expected = [f"ab-{n}" for n in range(1, 11)] + ["ind-1"]
    assert [r[0] for r in table(report, "tokens_by_agent").rows] == expected
    assert [r[0] for r in table(report, "outcomes_and_violations").rows] == expected
    assert [r[0] for r in table(report, "whoami_end").rows] == ["ab-1", "ab-2", "ab-9", "ab-10"]
    assert [r[0] for r in table(report, "pacing").rows][:-1] == expected
    assert analyze._label_key("ab-2") < analyze._label_key("ab-10") < analyze._label_key("ind-1")
    assert sorted(["ind-2", "ab-10", "ind-1", "ab-9"], key=analyze._label_key) == [
        "ab-9", "ab-10", "ind-1", "ind-2"
    ]  # fmt: skip


def test_turn_rows_split_regular_and_verification(tmp_path: Path) -> None:
    report = analyze.analyze_run(analyze.load_run(build_consensus_run(tmp_path / "run")))
    tbl = table(report, "tokens_by_turn_kind")
    rows = {(r[0], r[1]): dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows}
    whole = rows[(analyze.ARM_AB, "turn")]
    regular = rows[(analyze.ARM_AB, "turn: regular")]
    verification = rows[(analyze.ARM_AB, "turn: verification")]
    assert (analyze.ARM_AB, "turn: unknown") not in rows
    assert (whole["turns"], regular["turns"], verification["turns"]) == (4, 2, 2)
    assert whole["raw"] == regular["raw"] + verification["raw"] == 4 * 36010
    assert whole["$"] == pytest.approx(regular["$"] + verification["$"])
    assert whole["pages fetched"] == regular["pages fetched"] + verification["pages fetched"]
    # turns without a turn_kind (older runs) appear as `turn: unknown`
    old = analyze.analyze_run(analyze.load_run(build_run(tmp_path / "old")))
    old_rows = {r[1] for r in table(old, "tokens_by_turn_kind").rows if r[0] == analyze.ARM_AB}
    assert {"turn", "turn: unknown"} <= old_rows and "turn: regular" not in old_rows


def test_the_claims_table_reports_the_required_agrees(report: analyze.Report) -> None:
    claims = table(report, "consensus_claims")
    assert claims.columns.index("required") == claims.columns.index("validators") + 1
    assert len(claims.rows) == 4


def _params(**overrides: Any) -> analyze.ModelParams:
    base: dict[str, Any] = {
        "n_ab": 4, "n_ind": 1, "independent_user": 40000.0, "fetch_fleet": 144040.0,
        "agent_overhead": 5350.0, "idle_wake": None, "idle_wakes_per_control": None,
        "fetch_regular": 72020.0, "fetch_verification": 72020.0, "verification_turns": 2,
        "q_run": 2,
    }  # fmt: skip
    base.update(overrides)
    return analyze.ModelParams(**base)


def test_consensus_scaled_break_even() -> None:
    p = _params()
    # fixed T: 144040 / N + 5350 <= 40000 first holds at N = 5 (N = 4 gives 41360)
    assert analyze.break_even(144040, 5350, 40000)[0] == 5
    # scaled T(N) = 72020 + 72020 x q(N) / 2, q = 2 for N = 4, 3 for N = 5 and 6:
    assert analyze.ab_user_cost_scaled(p, 4, ungated=False) == pytest.approx(41360)
    assert analyze.ab_user_cost_scaled(p, 5, ungated=False) == pytest.approx(41360)
    assert analyze.ab_user_cost_scaled(p, 6, ungated=False) == pytest.approx(35358.33, abs=0.01)
    assert analyze.scaled_break_even(p, 40000.0, ungated=False) == 6  # vs 5 with a fixed T
    # N = 1 has no validators (q = 0): no verification cost
    assert analyze.ab_user_cost_scaled(p, 1, ungated=False) == pytest.approx(72020 + 5350)
    # ungated adds R x W; without it the ungated value is not available
    assert analyze.ab_user_cost_scaled(p, 6, ungated=True) is None
    idle = _params(idle_wake=3000.0, idle_wakes_per_control=2.0)  # R x W = 6000
    assert analyze.ab_user_cost_scaled(idle, 6, ungated=True) == pytest.approx(41358.33, abs=0.01)
    assert analyze.scaled_break_even(idle, 40000.0, ungated=True) == 8  # q(8) = 4 for 7 validators
    # n/a cases: no verification turns, no consensus round at the run's N, nothing to compare
    assert analyze.scaled_break_even(_params(verification_turns=0), 40000.0, ungated=False) is None
    assert analyze.scaled_break_even(_params(q_run=0), 40000.0, ungated=False) is None
    assert analyze.scaled_break_even(_params(fetch_verification=None), 4e4, ungated=False) is None
    assert analyze.scaled_break_even(p, None, ungated=False) is None
    assert analyze.scaled_break_even(p, 100.0, ungated=False) is None  # no N up to 50 gets there


def test_consensus_scaled_break_even_in_the_table(tmp_path: Path) -> None:
    report = analyze.analyze_run(analyze.load_run(build_consensus_run(tmp_path / "run")))
    tbl = table(report, "break_even")
    raw = next(dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows if r[0] == "raw")
    assert raw["independent per user (I)"] == 47050
    assert raw["regular fetch cost (T_regular)"] == 72020
    assert raw["verification fetch cost (T_verification)"] == 72020
    assert raw["agrees per round at this N (q)"] == 2
    assert raw["N* gated"] == 4  # 144040 / N + 5350 <= 47050 first at N = 4 (fixed T)
    # N = 4 costs 41360 <= 47050; N = 3 costs 53363 (q = 2 for N = 3 and 4): same answer
    assert raw["N* gated, consensus-scaled"] == 4
    assert raw["N* ungated, consensus-scaled"] is None  # no control agent: nothing to add
    assert "n/a" in " ".join(tbl.notes)
    # dollar rows keep four decimals in the new cost columns too (not "0.0")
    usd_row = next(r for r in tbl.rows if r[0] == "$")
    line = next(x for x in analyze.render_table(tbl).splitlines() if x.startswith("| $ |"))
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells[tbl.columns.index("regular fetch cost (T_regular)")] == (
        f"{usd_row[tbl.columns.index('regular fetch cost (T_regular)')]:.4f}"
    )
    # a run without verification turns (the base fixture has no turn_kind): not scaled
    base = analyze.analyze_run(analyze.load_run(build_run(tmp_path / "base")))
    tbl = table(base, "break_even")
    row = next(dict(zip(tbl.columns, r, strict=True)) for r in tbl.rows if r[0] == "raw")
    assert row["N* gated, consensus-scaled"] is None and row["N* ungated, consensus-scaled"] is None
