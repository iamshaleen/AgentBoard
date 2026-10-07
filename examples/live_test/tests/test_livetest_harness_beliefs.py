"""Live-test harness T-218 (DESIGN 10.3): fewer rounds per turn. The belief guard (`report_belief`
only for a product observed in an EARLIER round of the turn, once per observation, no null price
when a price was observed), the harness's end of turn once the work is recorded, and the shared
prompt text. Fake model / fake AgentBoard / fake store only; no API call."""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from examples.live_test.harness import config
from examples.live_test.harness.agent import (
    GOAL_RULE,
    AgentRunner,
    base_prompt,
    system_prompt,
    turn_message,
)
from examples.live_test.harness.llm import FakeLLM, ToolCall
from examples.live_test.harness.loop import RunResult, run_harness
from examples.live_test.harness.tools import TurnState
from examples.live_test.store.catalog import PRODUCTS as CATALOG
from examples.live_test.tests.support import (
    PRODUCTS,
    FakeAgentBoard,
    FakeStore,
    Scripted,
    VirtualClock,
    ab_keys,
    make_cfg,
    read_jsonl,
)

KETTLE, LAMP = "aurora-kettle", "nimbus-lamp"
Q_KETTLE, Q_LAMP = "q-kettle", "q-lamp"
KETTLE_PRICE = 8999  # what the fake store shows (FakeStore.state)


def world(
    tmp_path: Path, **kwargs: Any
) -> tuple[config.HarnessConfig, FakeStore, FakeAgentBoard, VirtualClock]:
    clock = VirtualClock()
    store = FakeStore()
    ab = FakeAgentBoard(clock, ab_keys(kwargs.get("n_ab", 4)))
    return make_cfg(tmp_path / "run", store, ab, **kwargs), store, ab, clock


def rounds(*per_round: list[ToolCall]) -> Any:
    """A script: the calls of round 1, 2, ...; nothing after the last one (the turn ends)."""

    def script(_label: str, round_no: int, *_: Any) -> list[ToolCall]:
        return per_round[round_no - 1] if round_no <= len(per_round) else []

    return script


def fetch(slug: str, ident: str = "f") -> ToolCall:
    return ToolCall(ident, "fetch_store_page", {"slug": slug})


def status(queue: str, ident: str = "s", tool: str = "get_latest_status") -> ToolCall:
    return ToolCall(ident, tool, {"queue_id": queue})


def belief(slug: str, price: int | None, ident: str = "b", *, goal: bool = False) -> ToolCall:
    return ToolCall(
        ident,
        "report_belief",
        {"slug": slug, "price_minor": price, "in_stock": True, "goal_met": goal},
    )


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> dict[int, list[dict[str, Any]]]:
    """round number -> the tool results the model got back for that round's calls (the harness may
    end the turn right after them, so the model call that would show them may never come)."""
    seen: dict[int, list[dict[str, Any]]] = {}
    original = AgentRunner._execute

    async def spy(self: AgentRunner, turn: TurnState, calls: list[ToolCall]) -> Any:
        out = await original(self, turn, calls)
        seen.setdefault(turn.round_no, []).extend(
            {"content": text, "is_error": is_error} for text, is_error in out
        )
        return out

    monkeypatch.setattr(AgentRunner, "_execute", spy)
    return seen


async def run_arm(
    tmp_path: Path, arm: str, script: Any, **kwargs: Any
) -> tuple[Scripted, config.HarnessConfig, FakeStore, FakeAgentBoard, RunResult]:
    """One agent of the given arm; its only model turn is the wake at t=0 (AgentBoard: `first`)."""
    cfg, store, ab, clock = world(
        tmp_path,
        n_ab=1 if arm == "ab" else 0,
        n_ind=1 if arm == "independent" else 0,
        run_seconds=20.0,
        **kwargs,
    )
    llm = Scripted("agent", script)
    result = await run_harness(cfg, lambda _s: llm, clock=clock)
    return llm, cfg, store, ab, result


def refusals(cfg: config.HarnessConfig) -> list[dict[str, Any]]:
    return [
        v for v in read_jsonl(cfg.out_dir / "violations.jsonl") if v["type"] == "belief_refused"
    ]


def beliefs(cfg: config.HarnessConfig) -> list[dict[str, Any]]:
    return [b for b in read_jsonl(cfg.out_dir / "beliefs.jsonl") if b["source"] == "llm"]


# ------------------------------------------------------------------ the belief guard
@pytest.mark.parametrize("arm", ["independent", "ab"])
async def test_a_belief_for_a_product_not_observed_this_turn_is_refused(
    tmp_path: Path, arm: str, captured: dict[int, list[dict[str, Any]]]
) -> None:
    llm, cfg, _s, _a, result = await run_arm(tmp_path, arm, rounds([belief(KETTLE, 6500)]))
    (answer,) = captured[1]
    assert answer["is_error"] and "you have not observed aurora-kettle" in answer["content"]
    assert ("read its AgentBoard status" in answer["content"]) == (arm == "ab")
    (refusal,) = refusals(cfg)
    assert refusal["reason"] == "not_observed" and refusal["slug"] == KETTLE
    assert refusal["wake_kind"] == ("first" if arm == "ab" else "independent")
    assert beliefs(cfg) == []  # nothing reached beliefs.jsonl
    assert result.recorder.stats[refusal["agent"]].beliefs_refused == 1
    wake = read_jsonl(cfg.out_dir / "wakes.jsonl")[0]
    assert wake["beliefs_refused"] == 1 and wake["beliefs"] == 0
    assert (
        "belief_refused: 1 report_belief call(s) refused"
        in (cfg.out_dir / "summary.md").read_text()
    )


@pytest.mark.parametrize("arm", ["independent", "ab"])
async def test_a_belief_in_the_same_response_as_its_observation_is_refused(
    tmp_path: Path, arm: str, captured: dict[int, list[dict[str, Any]]]
) -> None:
    observe = fetch(KETTLE) if arm == "independent" else status(Q_KETTLE)
    llm, cfg, _s, _a, _r = await run_arm(
        tmp_path,
        arm,
        rounds(
            [observe, belief(KETTLE, KETTLE_PRICE if arm == "independent" else None)],
            [belief(KETTLE, KETTLE_PRICE if arm == "independent" else None)],
        ),
    )
    first, second = captured[1], captured[2]
    assert not first[0]["is_error"]  # the observation itself
    assert first[1]["is_error"] and "have not observed" in first[1]["content"]  # written blind
    assert not second[0]["is_error"]  # the next response sees what was observed
    assert [r["reason"] for r in refusals(cfg)] == ["not_observed"]
    assert len(beliefs(cfg)) == 1


async def test_an_observation_is_visible_only_from_the_next_round(tmp_path: Path) -> None:
    """The rule is about rounds, not about the order parallel tool calls happen to finish in: an
    observation made in round N may be reported from round N + 1 on, never in round N."""
    from examples.live_test.harness.recorder import CostTracker, Recorder, Redactor
    from examples.live_test.harness.tools import Toolbox, ToolError

    cfg, _store, _ab, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    recorder = Recorder(cfg.out_dir, Redactor([]), cfg.agents, CostTracker(100.0), echo=False)
    box = Toolbox(cfg.agents[0], cfg, recorder, clock)
    turn = TurnState(number=1, kind="independent", scope=[KETTLE, LAMP])
    args = {"slug": KETTLE, "price_minor": 6500, "in_stock": True, "goal_met": True}
    try:
        turn.round_no = 2
        box._observe(turn, KETTLE, "fetch", 6500)  # the page came back in round 2 ...
        text, is_error = await box.execute("report_belief", args, turn)
        assert is_error and "have not observed" in text  # ... a report in round 2 was blind
        turn.round_no = 3
        text, is_error = await box.execute("report_belief", args, turn)
        assert not is_error and json.loads(text)["ok"] is True
        assert turn.belief_obs == {KETTLE: 1} and turn.beliefs_refused == 1
        with pytest.raises(ToolError):  # (the guard's own refusal is a ToolError inside execute)
            box._report(args, turn)
    finally:
        await box.aclose()
        recorder.close()


async def test_status_reads_count_as_observations_but_publish_and_whoami_do_not(
    tmp_path: Path, captured: dict[int, list[dict[str, Any]]]
) -> None:
    llm, cfg, _s, ab, _r = await run_arm(
        tmp_path,
        "ab",
        rounds(
            [
                ToolCall("w", "whoami", {"active_only": True}),
                status(Q_KETTLE, "g1"),
                status(Q_LAMP, "g2", tool="get_status_history"),
            ],
            [belief(KETTLE, None, "b1"), belief(LAMP, None, "b2")],
        ),
    )
    answers = captured[2]
    assert [r["is_error"] for r in answers] == [False, False]
    assert {b["slug"]: b["observed_via"] for b in beliefs(cfg)} == {
        KETTLE: "status",
        LAMP: "status",
    }
    assert not refusals(cfg)
    assert ab.calls("get_status_history")  # the third status tool reached the server too


async def test_whoami_alone_shows_no_status_and_is_not_an_observation(
    tmp_path: Path, captured: dict[int, list[dict[str, Any]]]
) -> None:
    _llm, cfg, _s, _a, _r = await run_arm(
        tmp_path,
        "ab",
        rounds([ToolCall("w", "whoami", {"active_only": True})], [belief(KETTLE, None)]),
    )
    assert captured[2][0]["is_error"]
    assert [r["reason"] for r in refusals(cfg)] == ["not_observed"]


@pytest.mark.parametrize("tool", ["get_latest_status", "get_queue", "get_status_history"])
async def test_each_agentboard_status_read_is_an_observation_with_its_price(
    tmp_path: Path, tool: str, captured: dict[int, list[dict[str, Any]]]
) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    ab.latest[Q_KETTLE] = {
        "id": "s0",
        "price_minor": 6500,
        "in_stock": True,
        "observed_at": "2026-10-07T11:00:00+00:00",
        "publisher": {"agent_id": "agent-other"},
    }
    ab.history[Q_KETTLE] = [ab.latest[Q_KETTLE]]
    # the status shows 6500: a null price is refused, the observed price is accepted
    llm = Scripted(
        "ab-1",
        rounds([status(Q_KETTLE, tool=tool)], [belief(KETTLE, None, "n")], [belief(KETTLE, 6500)]),
    )
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert [r["is_error"] for r in captured[2]] == [True]
    assert "you observed a price for aurora-kettle" in captured[2][0]["content"]
    assert [r["is_error"] for r in captured[3]] == [False]
    assert [r["reason"] for r in refusals(cfg)] == ["null_price"]
    assert [b["price_minor"] for b in beliefs(cfg)] == [6500]


async def test_a_publish_is_not_an_observation(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    ab.assign(KETTLE, "agent-ab-1")
    publish = ToolCall(
        "p",
        "publish_status",
        {
            "queue_id": Q_KETTLE,
            "platform": "livetest-store",
            "price": "89.99",
            "currency": "USD",
            "in_stock": True,
            "observed_at": "2026-10-07T12:00:00Z",
            "platform_ref": f"livetest-store/products/{KETTLE}",
            "idempotency_key": "k1",
        },
    )

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        held = "Turn kind: turn" in str(messages[0]["content"])
        if held and round_no == 1:
            return [publish]  # published without fetching (and so without observing)
        if held and round_no == 2:
            return [belief(KETTLE, KETTLE_PRICE)]
        return []

    llm = Scripted("ab-1", script)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert ab.published  # the publish itself was accepted
    reasons = [r["reason"] for r in refusals(cfg) if r["wake_kind"] == "turn"]
    assert reasons == ["not_observed"]


async def test_a_second_belief_without_a_new_observation_is_refused_as_duplicate(
    tmp_path: Path, captured: dict[int, list[dict[str, Any]]]
) -> None:
    llm, cfg, _s, _a, _r = await run_arm(
        tmp_path,
        "independent",
        rounds(
            [fetch(KETTLE)],
            [belief(KETTLE, KETTLE_PRICE, "b1"), belief(KETTLE, KETTLE_PRICE, "b2")],
            [belief(KETTLE, KETTLE_PRICE, "b3")],
        ),
    )
    assert [r["is_error"] for r in captured[2]] == [False, True]  # same response
    assert "already has a belief in this turn" in captured[2][1]["content"]
    assert captured[3][0]["is_error"]  # a later response, still nothing new
    assert [r["reason"] for r in refusals(cfg)] == ["duplicate", "duplicate"]
    assert len(beliefs(cfg)) == 1


async def test_a_second_belief_after_a_new_observation_is_accepted(
    tmp_path: Path, captured: dict[int, list[dict[str, Any]]]
) -> None:
    cfg, _s, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    llm = Scripted(
        "ab-1",
        rounds(
            [status(Q_KETTLE, "g1")],
            [belief(KETTLE, None, "b1")],
            [belief(KETTLE, None, "b2")],  # nothing new: refused
            [status(Q_KETTLE, "g2")],  # a new observation ...
            [belief(KETTLE, None, "b3")],  # ... so a new belief is fine
        ),
    )
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert [captured[n][0]["is_error"] for n in (2, 3, 5)] == [False, True, False]
    assert len(beliefs(cfg)) == 2 and [r["reason"] for r in refusals(cfg)] == ["duplicate"]


async def test_a_null_price_is_refused_when_the_observation_had_a_price(
    tmp_path: Path, captured: dict[int, list[dict[str, Any]]]
) -> None:
    llm, cfg, _s, _a, _r = await run_arm(
        tmp_path,
        "independent",
        rounds([fetch(KETTLE)], [belief(KETTLE, None, "n")], [belief(KETTLE, KETTLE_PRICE)]),
    )
    assert captured[2][0]["is_error"]
    assert "you observed a price for aurora-kettle; report it" in captured[2][0]["content"]
    assert [r["reason"] for r in refusals(cfg)] == ["null_price"]
    # the refused report did not use up the observation: the corrected one is accepted
    assert not captured[3][0]["is_error"]
    assert [b["price_minor"] for b in beliefs(cfg)] == [KETTLE_PRICE]


async def test_a_null_price_is_accepted_when_no_status_was_published(
    tmp_path: Path, captured: dict[int, list[dict[str, Any]]]
) -> None:
    llm, cfg, _s, _a, _r = await run_arm(
        tmp_path, "ab", rounds([status(Q_KETTLE)], [belief(KETTLE, None)])
    )
    assert not captured[2][0]["is_error"] and not refusals(cfg)
    assert [(b["price_minor"], b["observed_via"]) for b in beliefs(cfg)] == [(None, "status")]


@pytest.mark.parametrize("arm", ["independent", "ab"])
async def test_a_failed_fetch_is_not_an_observation(
    tmp_path: Path, arm: str, captured: dict[int, list[dict[str, Any]]]
) -> None:
    cfg, store, ab, clock = world(
        tmp_path,
        n_ab=1 if arm == "ab" else 0,
        n_ind=1 if arm == "independent" else 0,
        run_seconds=20.0,
    )
    store.state.pop(KETTLE)  # the store answers 404
    ab.assign(KETTLE, "agent-ab-1")  # (ab: a held turn, so fetching is legitimate)

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        held = "Turn kind: turn" in str(messages[0]["content"])
        if arm == "ab" and not held:
            return []
        return [fetch(KETTLE)] if round_no == 1 else [belief(KETTLE, None)] if round_no == 2 else []

    llm = Scripted("agent", script)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert captured[1][0]["is_error"]
    assert captured[2][0]["is_error"] and "have not observed" in captured[2][0]["content"]
    assert [r["reason"] for r in refusals(cfg)] == ["not_observed"] and beliefs(cfg) == []


async def test_a_belief_outside_the_turns_scope_stays_accepted_when_observed(
    tmp_path: Path,
) -> None:
    """Orchestrator decision (2026-10-07): honest data about a product the turn was not about is
    kept; it does not count towards the end of the turn."""
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    ab.assign(KETTLE, "agent-ab-1")

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        if "Turn kind: turn" not in str(messages[0]["content"]):
            return []
        if round_no == 1:
            return [fetch(KETTLE), status(Q_LAMP)]
        return [belief(LAMP, None)] if round_no == 2 else []

    await run_harness(cfg, lambda _s: Scripted("ab-1", script), clock=clock)
    assert [b["slug"] for b in beliefs(cfg) if b["wake_kind"] == "turn"] == [LAMP]
    held = next(w for w in read_jsonl(cfg.out_dir / "wakes.jsonl") if w["kind"] == "turn")
    assert held["ended_by"] == "model" and held["llm_calls"] == 3  # LAMP is not the turn's scope


# ------------------------------------------------------------------ the harness ends the turn
async def test_the_harness_ends_a_turn_once_every_product_in_scope_has_a_belief(
    tmp_path: Path,
) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=4, n_ind=1, run_seconds=100.0)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-1")  # a held turn; the others see the new status afterwards
    result = await run_harness(cfg, lambda _s: FakeLLM(cfg.products), clock=clock)
    rows = read_jsonl(cfg.out_dir / "wakes.jsonl")
    ran = [w for w in rows if w["outcome"] == "ok"]
    assert {w["kind"] for w in ran} == {"independent", "first", "turn", "state_change"}
    for w in ran:
        assert w["llm_calls"] == 2 and w["ended_by"] == "harness", w  # no closing round
        assert w["beliefs_refused"] == 0
    tokens = read_jsonl(cfg.out_dir / "tokens-ind-1.jsonl")
    assert [t["round"] for t in tokens] == [1, 2]
    assert not refusals(cfg)
    stats = result.recorder.stats
    assert stats["ind-1"].ended_by_harness == 1 and stats["ab-1"].ended_by_harness == 2
    assert "turns ended by the harness" in (cfg.out_dir / "summary.md").read_text()


async def test_a_held_turn_does_not_end_before_its_publish_is_accepted(tmp_path: Path) -> None:
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    ab.assign(KETTLE, "agent-ab-1")

    def publish(observed_at: str, ident: str) -> ToolCall:
        return ToolCall(
            ident,
            "publish_status",
            {
                "queue_id": Q_KETTLE,
                "platform": "livetest-store",
                "price": "89.99",
                "currency": "USD",
                "in_stock": True,
                "observed_at": observed_at,
                "platform_ref": f"livetest-store/products/{KETTLE}",
                "idempotency_key": ident,
            },
        )

    def script(_l: str, round_no: int, messages: list[dict[str, Any]], _t: Any) -> list[ToolCall]:
        if "Turn kind: turn" not in str(messages[0]["content"]):
            return []
        stamp = "2026-10-07T12:00:00Z"
        plan = {
            1: [fetch(KETTLE)],
            2: [belief(KETTLE, KETTLE_PRICE)],  # beliefs first: the lease is still unpublished
            3: [publish("not a time", "p1")],  # rejected by AgentBoard: does not end the turn
            4: [publish(stamp, "p2")],  # accepted: the turn ends here
            5: [ToolCall("late", "whoami", {})],  # never reached
        }
        return plan.get(round_no, [])

    llm = Scripted("ab-1", script)
    await run_harness(cfg, lambda _s: llm, clock=clock)
    held = next(w for w in read_jsonl(cfg.out_dir / "wakes.jsonl") if w["kind"] == "turn")
    assert (
        held["llm_calls"] == 4 and held["ended_by"] == "harness" and held["published"] == [KETTLE]
    )
    assert len(ab.published) == 1


async def test_a_turn_with_no_tool_call_ends_by_the_model_and_the_round_limit_is_kept(
    tmp_path: Path,
) -> None:
    _llm, cfg, _s, _a, _r = await run_arm(tmp_path, "independent", rounds([fetch(KETTLE)]))
    assert read_jsonl(cfg.out_dir / "wakes.jsonl")[0]["ended_by"] == "model"
    _llm2, cfg2, _s2, _a2, _r2 = await run_arm(
        tmp_path / "spin", "independent", rounds(*[[fetch(KETTLE)] for _ in range(20)])
    )
    row = read_jsonl(cfg2.out_dir / "wakes.jsonl")[0]
    assert row["outcome"] == "round_limit" and row["ended_by"] == "round_limit"
    assert row["llm_calls"] == config.MAX_ROUNDS_PER_TURN


# ------------------------------------------------------------------ prompts
def test_the_base_prompt_is_identical_for_both_arms_and_asks_for_batching(tmp_path: Path) -> None:
    cfg, _s, _a, _c = world(tmp_path)
    ab_spec = next(a for a in cfg.agents if a.kind == "ab")
    ind_spec = next(a for a in cfg.agents if a.kind == "independent")
    base = base_prompt(cfg)
    ab_system = system_prompt(cfg, ab_spec, "SERVER INSTRUCTIONS")
    ind_system = system_prompt(cfg, ind_spec)
    assert ab_system.startswith(base) and ind_system.startswith(base)  # the same text, both arms
    assert "ONE response" in base and "exactly once per product in scope" in base
    assert "The turn ends by itself once every product in scope has a belief" in base
    assert "no closing message is needed" in base
    assert "Finish every turn by" not in base and "AgentBoard" not in base
    assert "AgentBoard" not in ind_system  # R-6: the independent prompt never names AgentBoard
    assert "publish and report in the same response" in ab_system
    assert "whoami's my_turn is never a reason to fetch" in ab_system
    assert "get_latest_status, get_queue, get_status_history" in ab_system


def publish_whitelist(prompt: str) -> list[str]:
    """The field names a rendered AgentBoard system prompt allows in `publish_status`."""
    start = prompt.index("In publish_status send only ") + len("In publish_status send only ")
    sentence = prompt[start : prompt.index("; leave every other field out", start)]
    sentence = re.sub(r"\([^)]*\)", "", sentence).replace(" and ", ", ")
    return [name.strip() for name in sentence.split(",") if name.strip()]


def test_both_arms_get_the_identical_goal_rule_and_may_think(tmp_path: Path) -> None:
    """T-223: the goal rule is one sentence in the shared base prompt (the harness never computes
    goal_met for the model); thinking is not discouraged; the page id is not offered as a URL."""
    cfg, _s, _a, _c = world(tmp_path)
    ab_spec = next(a for a in cfg.agents if a.kind == "ab")
    ind_spec = next(a for a in cfg.agents if a.kind == "independent")
    ab_system = system_prompt(cfg, ab_spec, "SERVER INSTRUCTIONS")
    ind_system = system_prompt(cfg, ind_spec)
    # the rule is the same sentence in the rendered prompts of both arms, exactly once
    assert ab_system.count(GOAL_RULE) == 1 and ind_system.count(GOAL_RULE) == 1
    rule_line = next(ln for ln in ab_system.split("\n") if ln.startswith("goal_met is true only"))
    assert rule_line == next(
        ln for ln in ind_system.split("\n") if ln.startswith("goal_met is true only")
    )
    assert "price_minor <= the product's target price_minor AND it is in stock" in rule_line
    # the example numbers are in no catalog row or schedule (CR-LT-50), with a true and a false case
    schedules = Path(__file__).parents[1] / "schedules"
    used = {
        int(n)
        for f in schedules.glob("*.json")
        for n in re.findall(r"\d+", f.read_text(encoding="utf-8"))
    }
    used |= {p.target_price_minor for p in PRODUCTS} | {p.target_price_minor for p in cfg.products}
    used |= {c.initial_price_minor for c in CATALOG} | {c.target_price_minor for c in CATALOG}
    example_numbers = {int(n) for n in re.findall(r"\d{3,}", rule_line)}
    assert example_numbers and not example_numbers & used
    assert (
        "is true;" in rule_line
        and "is false;" in rule_line
        and "out of stock is false" in rule_line
    )
    # the independent addendum no longer restates it: the arms differ only in coordination text
    assert "goal_met =" not in ind_system and "at or below target" not in ind_system
    assert "apply the goal rule above to the page you read" in ab_system
    assert "instead of the rule above: goal_met is true only when AgentBoard's own" in ab_system
    assert "Think briefly before acting" in ind_system and "no commentary" not in ind_system
    assert "do not write commentary as text" in ab_system and "ONE response" in ab_system
    assert "/products/" not in ab_system and "/products/" not in ind_system


def test_the_agentboard_addendum_limits_publish_fields_and_explains_the_price_unit(
    tmp_path: Path,
) -> None:
    cfg, _s, _a, _c = world(tmp_path)
    ab_spec = next(a for a in cfg.agents if a.kind == "ab")
    ind_spec = next(a for a in cfg.agents if a.kind == "independent")
    ab_system = system_prompt(cfg, ab_spec, "SERVER INSTRUCTIONS")
    assert publish_whitelist(ab_system) == [
        "queue_id",
        "platform",
        "price",
        "currency",
        "in_stock",
        "observed_at",
        "idempotency_key",
    ]
    assert "leave every other field out (no source_url, promo or platform_ref)" in ab_system
    assert 'price_minor 1250 is sent as "12.50"' in ab_system  # CR-LT-52: whole-unit string
    ind_system = system_prompt(cfg, ind_spec)
    assert "AgentBoard" not in ind_system and "publish_status" not in ind_system
    assert "source_url" not in ind_system


def test_turn_messages_tell_a_non_held_turn_not_to_fetch(tmp_path: Path) -> None:
    cfg, _s, _a, _c = world(tmp_path)
    now = clock_now()

    def message(kind: str, **kw: Any) -> str:
        turn = TurnState(
            number=1,
            kind=kind,
            queue=kw.get("queue"),
            scope=[kw["queue"]] if kw.get("queue") else [p.slug for p in PRODUCTS],
            turn_kind="regular",
            lease_expires_at="2026-10-07T12:02:30+00:00",
        )
        return turn_message(cfg, turn, now, kind_of_agent=kw.get("arm", "ab"))

    no_fetch = "You hold no turn in this wake: do not fetch store pages."
    for kind in ("first", "status_read"):
        assert no_fetch in message(kind)
    assert no_fetch in message("state_change") and no_fetch in message("state_change", queue=KETTLE)
    held = message("turn", queue=KETTLE)
    assert no_fetch not in held and "Fetch the store page now" in held
    assert "in one response publish what you saw and report your belief" in held
    independent = message("independent", arm="independent")
    assert "fetch the page of every product in scope in one response" in independent
    assert "AgentBoard" not in independent and "queue_id" not in independent
    # the lines the fake model parses are unchanged
    assert "Turn kind: first" in message("first") and "- slug=aurora-kettle queue_id=q-kettle" in (
        message("first")
    )
    assert f"slug={PRODUCTS[0].slug}" in message("first")


def clock_now() -> Any:
    return VirtualClock().utcnow()


# ------------------------------------------------------------------ review fixes (T-222)
async def test_a_belief_sharing_a_response_with_its_publish_says_published(tmp_path: Path) -> None:
    """CR-LT-41: publish and report in one response (what the prompt asks for): the report is
    processed after the response's other calls, so the belief row sees the accepted publish."""
    cfg, store, ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    store.state[KETTLE] = (6500, True)
    ab.assign(KETTLE, "agent-ab-1")
    await run_harness(cfg, lambda _s: FakeLLM(cfg.products), clock=clock)
    (held,) = (b for b in beliefs(cfg) if b["wake_kind"] == "turn")
    assert held["slug"] == KETTLE and held["fetched_store"] is True and held["published"] is True
    assert held["observed_via"] == "fetch" and held["observed_price_minor"] == 6500
    assert ab.published  # and the publish really was accepted in the same response


@pytest.mark.parametrize("fetch_last", [False, True])
async def test_same_round_observations_have_a_fixed_precedence(
    tmp_path: Path, fetch_last: bool
) -> None:
    """CR-LT-43: a fetch and a status read of one round finish in network order; the null-price
    refusal and `observed_via` do not depend on it (a page beats a status, a price beats none)."""
    from examples.live_test.harness.recorder import CostTracker, Recorder, Redactor
    from examples.live_test.harness.tools import Toolbox

    cfg, _store, _ab, clock = world(tmp_path, n_ab=1, n_ind=0, run_seconds=20.0)
    recorder = Recorder(cfg.out_dir, Redactor([]), cfg.agents, CostTracker(100.0), echo=False)
    box = Toolbox(cfg.agents[0], cfg, recorder, clock)
    turn = TurnState(number=1, kind="first", scope=[KETTLE])
    turn.round_no = 1
    page = (box._observe, (turn, KETTLE, "fetch", 6500, True, True))
    status = (box._observe, (turn, KETTLE, "status", None, None, None))  # a priceless status
    for call, args in [status, page] if fetch_last else [page, status]:
        call(*args)
    turn.round_no = 2
    try:
        null_text, null_error = await box.execute(
            "report_belief",
            {"slug": KETTLE, "price_minor": None, "in_stock": True, "goal_met": True},
            turn,
        )
        assert null_error and "you observed a price" in null_text  # the page had one
        text, is_error = await box.execute(
            "report_belief",
            {"slug": KETTLE, "price_minor": 6500, "in_stock": True, "goal_met": True},
            turn,
        )
        assert not is_error
        assert turn.beliefs[KETTLE]["observed_via"] == "fetch"
        assert turn.beliefs[KETTLE]["observed_price_minor"] == 6500
        # a status read of a LATER round is a new observation even though a page outranks it
        turn.round_no = 3
        box._observe(turn, KETTLE, "status", 6500, True, True)
        turn.round_no = 4
        _t, again_error = await box.execute(
            "report_belief",
            {"slug": KETTLE, "price_minor": 6500, "in_stock": True, "goal_met": True},
            turn,
        )
        assert not again_error
    finally:
        await box.aclose()
        recorder.close()


@pytest.mark.parametrize("arm", ["independent", "ab"])
async def test_a_report_that_contradicts_the_observation_is_recorded_as_a_mismatch(
    tmp_path: Path, arm: str, captured: dict[int, list[dict[str, Any]]]
) -> None:
    """SEC-LT-20: the report is accepted (non-blocking) but a `belief_mismatch` violation names
    the fields, and the belief row carries what was observed."""
    cfg, store, ab, clock = world(
        tmp_path,
        n_ab=1 if arm == "ab" else 0,
        n_ind=1 if arm == "independent" else 0,
        run_seconds=20.0,
    )
    if arm == "ab":
        ab.latest[Q_KETTLE] = {
            "id": "s0",
            "price_minor": 6500,
            "in_stock": True,
            "observed_at": "2026-10-07T11:00:00+00:00",
            "publisher": {"agent_id": "agent-other"},
        }
        observe = status(Q_KETTLE)  # price 6500, in stock, goal_status unverified (not "met")
        lie = belief(KETTLE, 100, goal=True)  # claims 1.00, goal met
    else:
        observe = fetch(KETTLE)  # the store shows 8999, in stock: goal not met
        lie = belief(KETTLE, 100, goal=True)
    llm = Scripted("agent", rounds([observe], [lie]))
    await run_harness(cfg, lambda _s: llm, clock=clock)
    assert not captured[2][0]["is_error"]  # accepted
    (row,) = beliefs(cfg)
    assert row["price_minor"] == 100 and row["goal_met"] is True
    assert row["observed_price_minor"] == (6500 if arm == "ab" else KETTLE_PRICE)
    assert row["observed_in_stock"] is True and row["observed_goal_met"] is False
    (mismatch,) = (
        v for v in read_jsonl(cfg.out_dir / "violations.jsonl") if v["type"] == "belief_mismatch"
    )
    assert mismatch["fields"] == ["price_minor", "goal_met"] and mismatch["slug"] == KETTLE
    assert mismatch["observed"]["via"] == ("status" if arm == "ab" else "fetch")
    assert mismatch["reported"]["price_minor"] == 100
    assert "belief MISMATCH" in (cfg.out_dir / "timeline.log").read_text()
    wake = read_jsonl(cfg.out_dir / "wakes.jsonl")[0]
    assert wake["belief_mismatches"] == 1 and wake["beliefs"] == 1


async def test_an_honest_report_is_no_mismatch(tmp_path: Path) -> None:
    cfg, _s, _a, clock = world(tmp_path, n_ab=0, n_ind=1, run_seconds=20.0)
    await run_harness(cfg, lambda _s: FakeLLM(cfg.products), clock=clock)
    assert beliefs(cfg) and all(
        b["observed_price_minor"] == KETTLE_PRICE or b["slug"] == LAMP for b in beliefs(cfg)
    )
    assert not [
        v for v in read_jsonl(cfg.out_dir / "violations.jsonl") if v["type"] == "belief_mismatch"
    ]
