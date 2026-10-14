"""Live-test harness against the REAL AgentBoard app, in-process (ASGI, in-memory DB), through
`/mcp` with the `mcp` client SDK (T-205, F-1 / F-20): the server's real tool list reaches the
model, the code probes (`whoami(active_only=true)`) find the real turn holder, a publish with the
model-supplied `observed_at` is accepted under `CLOCK_SKEW_SECONDS=60`, and a verification turn
(consensus round) is dispatched and answered. Fakes only for the store and the model."""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from examples.live_test import profile
from examples.live_test.harness.agent import AgentRunner
from examples.live_test.harness.clock import SystemClock
from examples.live_test.harness.config import (
    ALLOWED_MCP_TOOLS,
    AgentSpec,
    HarnessConfig,
    ProductSpec,
)
from examples.live_test.harness.gate import TurnGate
from examples.live_test.harness.llm import FakeLLM, estimate_tokens
from examples.live_test.harness.pacer import Pacer
from examples.live_test.harness.probe import AbProbe, Dispatch
from examples.live_test.harness.recorder import CostTracker, Recorder, Redactor
from examples.live_test.harness.tools import Toolbox
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.mcp_server import TOOL_NAMES
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import (
    Actor,
    build_app,
    create_body,
    force_due,
    make_actor,
    make_agent_actor,
    publish_body,
    rest_create_queue,
    running_mcp,
)


# ---- tiny local fakes (the shared fake world lives in the live-test project, which has the SDK)
def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


class FakeStore:
    """`GET /products/{slug}` -> a page with price and stock; records nothing else."""

    def __init__(self) -> None:
        self.state: dict[str, tuple[int, bool]] = {}
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        price, in_stock = self.state[request.url.path.rsplit("/", 1)[-1]]
        return httpx.Response(
            200,
            text=(
                f'<html><span data-price-minor="{price}">${price // 100}.{price % 100:02d}</span>'
                f'<span data-in-stock="{str(in_stock).lower()}">stock</span></html>'
            ),
        )


class Spy:
    """Wraps an LLM client and records what the model was shown."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.firsts: list[str] = []

    async def create(self, **kwargs: Any) -> Any:
        self.firsts.append(str(kwargs["messages"][0]["content"]))
        return await self.inner.create(**kwargs)


SLUG = "aurora-kettle"
GOAL = {"goal_type": "price_at_or_below", "target": {"amount": "69.99", "currency": "USD"}}


@pytest.fixture(autouse=True)
def _live_test_server_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The live-test profile's clock skew / recheck (60 s), like `livetest.env`."""
    monkeypatch.setenv("CLOCK_SKEW_SECONDS", "60")
    monkeypatch.setenv("VERIFICATION_RECHECK_SECONDS", "60")
    for key, value in profile.load_server_env().items():  # the pinned consensus values
        if key.startswith("CONSENSUS_"):
            monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    get_default_store().reset()
    yield
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@dataclass
class Stack:
    cfg: HarnessConfig
    recorder: Recorder
    boxes: dict[str, Toolbox]
    runners: dict[str, AgentRunner]
    probes: dict[str, AbProbe]
    spies: dict[str, Spy]
    store: FakeStore
    queue_id: str
    actors: dict[str, Actor]
    http: httpx.AsyncClient
    sessionmaker: async_sessionmaker[AsyncSession]


@pytest_asyncio.fixture
async def stack(
    app: FastAPI, db_sessionmaker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> AsyncGenerator[Stack, None]:
    actors: dict[str, Actor] = {}
    for i in range(1, 4):
        account = await make_actor(db_sessionmaker, f"lt-{i}")
        actors[f"ab-{i}"] = await make_agent_actor(db_sessionmaker, account, f"ab-{i}")
    http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    )
    created = await http.post(
        "/v1/queues", json=create_body(goal=GOAL), headers=actors["ab-1"].headers
    )
    assert created.status_code in {200, 201}, created.text
    queue_id = created.json()["id"]
    for label in ("ab-2", "ab-3"):
        joined = await http.post(
            f"/v1/queues/{queue_id}/join", json={"goal": GOAL}, headers=actors[label].headers
        )
        assert joined.status_code in {200, 201}, joined.text
    store = FakeStore()
    store.state[SLUG] = (6500, True)  # meets the 69.99 target
    specs = [
        AgentSpec(label, "ab", api_key=actor.api_key, agent_name=actor.name)
        for label, actor in actors.items()
    ]
    cfg = HarnessConfig(
        out_dir=tmp_path / "run",
        ab_base_url="http://t",
        store_url="http://127.0.0.1:8100",
        agents=specs,
        products=[ProductSpec(SLUG, "Kettle", "USD", 6999)],
        queues={SLUG: queue_id},
        probe_seconds=15,
        ind_wake_seconds=180,
        turn_timeout_seconds=30,
        run_seconds=60,
        mode="fake",
        ab_transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        store_transport=store.transport,
    )
    clock = SystemClock()  # lease and observation times come from the real server's clock
    cost = CostTracker(100.0)
    recorder = Recorder(cfg.out_dir, Redactor([]), specs, cost, mode="fake", echo=False)
    boxes = {s.label: Toolbox(s, cfg, recorder, clock) for s in specs}
    spies = {s.label: Spy(FakeLLM(cfg.products)) for s in specs}
    runners = {
        s.label: AgentRunner(
            s,
            cfg,
            spies[s.label],
            boxes[s.label],
            recorder,
            cost,
            clock,
            lambda *_: None,
            Pacer(clock, max_concurrent=100, min_spacing_seconds=0.0),
            TurnGate(clock),
        )
        for s in specs
    }
    probes = {s.label: AbProbe(cfg, boxes[s.label], recorder, clock) for s in specs}
    try:
        for label, box in boxes.items():
            await box.setup()
            runners[label].prepare()
        yield Stack(
            cfg,
            recorder,
            boxes,
            runners,
            probes,
            spies,
            store,
            queue_id,
            actors,
            http,
            db_sessionmaker,
        )
    finally:
        for box in boxes.values():
            await box.aclose()
        recorder.close()
        await http.aclose()


async def poll_all(stack: Stack) -> dict[str, list[Dispatch]]:
    return {label: await probe.poll(lambda _slug: None) for label, probe in stack.probes.items()}


@pytest.mark.skip(
    reason=(
        "the live-test harness adaptation to the T-222 MCP format (Y/N, decimal prices) "
        "ships with T-223 in a separate PR"
    )
)
async def test_the_prompt_publish_whitelist_matches_the_real_publish_status_schema(
    stack: Stack,
) -> None:
    """T-223 / CR-LT-53: every field the AgentBoard prompt allows exists in the REAL
    `publish_status` input schema, and every required field is allowed."""
    from examples.live_test.tests.test_livetest_harness_beliefs import publish_whitelist

    box = stack.boxes["ab-1"]
    tool = next(t for t in box.mcp.tools if t["name"] == "publish_status")  # type: ignore[union-attr]
    schema = tool["input_schema"]
    allowed = publish_whitelist(stack.runners["ab-1"]._system)
    assert allowed and set(allowed) <= set(schema["properties"])
    assert set(schema["required"]) <= set(allowed)
    # the optional fields the prompt leaves out are real parameters too
    for omitted in ("source_url", "promo_code", "promo_description", "platform_ref"):
        assert omitted in schema["properties"] and omitted not in allowed


@pytest.mark.skip(
    reason=(
        "the live-test harness adaptation to the T-222 MCP format (Y/N, decimal prices) "
        "ships with T-223 in a separate PR"
    )
)
async def test_the_model_sees_the_real_tool_surface_and_a_publish_is_accepted_under_skew_60(
    stack: Stack, app: FastAPI
) -> None:
    # T-217: of the real tools/list only the five allowed tools are declared (verbatim, in the
    # server's order), plus the two harness tools; the other twelve are not shown (the whole list
    # was >= 4k tokens of schemas)
    box = stack.boxes["ab-1"]
    names = [t["name"] for t in box.schemas]
    assert len(TOOL_NAMES) == 17 and set(ALLOWED_MCP_TOOLS) <= set(TOOL_NAMES)
    assert names == [
        *[n for n in TOOL_NAMES if n in ALLOWED_MCP_TOOLS],
        "fetch_store_page",
        "report_belief",
    ]
    assert len(names) == 7 and estimate_tokens(box.schemas) < 2500
    assert box.declared_summary()["server_tool_count"] == 17
    assert box.server_instructions and box.server_instructions == app.state.mcp_server.instructions
    assert box.server_instructions in stack.runners["ab-1"]._system

    # the code probes: whoami(active_only=true) over MCP finds exactly one real holder
    dispatches = await poll_all(stack)
    assert all(d[0].kind == "first" for d in dispatches.values())
    holders = [(label, d) for label, ds in dispatches.items() for d in ds if d.kind == "turn"]
    assert len(holders) == 1
    holder, turn_dispatch = holders[0]
    assert turn_dispatch.slug == SLUG and turn_dispatch.turn_kind == "regular"
    assert turn_dispatch.lease_expires_at is not None
    lease = {label: (await b.lease_state(SLUG)).held for label, b in stack.boxes.items()}
    assert [lbl for lbl, held in lease.items() if held] == [holder]  # read-only /v1/me agrees

    # tool-result sizes equal the server's JSON: nothing is trimmed on the way to the model
    raw = await box.mcp.call("whoami", {"active_only": True})  # type: ignore[union-attr]
    assert raw.text == json.dumps(raw.structured) and not raw.is_error
    from examples.live_test.harness.tools import TurnState

    probe_turn = TurnState(number=99, kind="first")
    text, is_error = await box.execute(
        "get_latest_status", {"queue_id": stack.queue_id}, probe_turn
    )
    again = await box.mcp.call("get_latest_status", {"queue_id": stack.queue_id})  # type: ignore[union-attr]
    assert not is_error and text == again.text
    assert probe_turn.tool_result_chars["get_latest_status"] == len(again.text)

    # the holder's model turn: fetch (fake store) + publish_status with the model's observed_at
    runner = stack.runners[holder]
    turn = runner.new_turn("turn", queue=SLUG, turn_kind="regular")
    assert await runner.run(turn) == "ok"
    assert turn.published == {SLUG} and turn.violations == 0 and turn.mismatches == 0
    latest = (await stack.boxes["ab-2"].probe_latest(stack.queue_id))["status_update"]
    assert latest["price_minor"] == 6500 and latest["currency"] == "USD"
    assert read_jsonl(stack.cfg.out_dir / "violations.jsonl") == []
    await stack.probes[holder].refresh_baseline(SLUG)  # what the loop does after an own turn

    # the others now see an unverified claim: a goal-status change -> state_change turns
    after = await poll_all(stack)
    for label, ds in after.items():
        kinds = [d.kind for d in ds]
        assert ("state_change" in kinds) == (label != holder)
    stack.recorder.close()


@pytest.mark.skip(
    reason=(
        "the live-test harness adaptation to the T-222 MCP format (Y/N, decimal prices) "
        "ships with T-223 in a separate PR"
    )
)
async def test_a_verification_turn_is_dispatched_and_answered(stack: Stack, app: FastAPI) -> None:
    first = await poll_all(stack)
    holder = next(label for label, ds in first.items() if any(d.kind == "turn" for d in ds))
    runner = stack.runners[holder]
    assert await runner.run(runner.new_turn("turn", queue=SLUG, turn_kind="regular")) == "ok"

    await asyncio.sleep(1.1)  # `fetched_at` has second resolution: a validator must observe later
    # the claim meets the others' goal: a consensus round asks them to verify, one at a time
    await force_due(stack.sessionmaker, stack.queue_id)
    advanced = await stack.http.get(
        f"/v1/queues/{stack.queue_id}", headers=stack.actors["ab-1"].headers
    )
    assert advanced.json()["worker"]["turn_kind"] == "verification"
    dispatched: dict[str, Dispatch] = {}
    for label, probe in stack.probes.items():
        for d in await probe.poll(lambda _s: None):
            if d.kind == "turn":
                dispatched[label] = d
    assert len(dispatched) == 1
    validator, dispatch = next(iter(dispatched.items()))
    assert validator != holder and dispatch.turn_kind == "verification"

    runner = stack.runners[validator]
    turn = runner.new_turn("turn", queue=SLUG, turn_kind="verification")
    assert await runner.run(turn) == "ok"
    assert turn.published == {SLUG} and turn.violations == 0 and turn.mismatches == 0
    mcp = stack.boxes[validator].mcp
    assert mcp is not None
    rounds = (await mcp.call("get_queue", {"queue_id": stack.queue_id})).json()
    votes = rounds["consensus_round"]["votes"]
    assert [v["vote"] for v in votes].count("agree") >= 1


def test_the_harness_modules_import_without_the_model_sdk() -> None:
    """The product environment has no `google-genai` (the live-test project owns it): importing
    every harness module must not need it, the SDK is imported lazily in `GeminiLLM` only."""
    import importlib
    import sys

    for name in ("cli", "llm", "evidence", "loop", "agent", "tools", "probe", "mcp_client"):
        importlib.import_module(f"examples.live_test.harness.{name}")
    assert "google.genai" not in sys.modules


@pytest.mark.skip(
    reason=(
        "the live-test harness adaptation to the T-222 MCP format (Y/N, decimal prices) "
        "ships with T-223 in a separate PR"
    )
)
async def test_the_real_servers_status_results_count_as_observations(stack: Stack) -> None:
    """CR-LT-45: `get_latest_status`, `get_queue` and `get_status_history` as the REAL MCP server
    returns them are observations with their price (a server schema rename would otherwise turn
    every non-held belief into `not_observed`), and a non-held turn's belief is accepted."""
    from examples.live_test.harness.tools import TurnState

    dispatches = await poll_all(stack)
    holder = next(label for label, ds in dispatches.items() if any(d.kind == "turn" for d in ds))
    runner = stack.runners[holder]
    assert await runner.run(runner.new_turn("turn", queue=SLUG, turn_kind="regular")) == "ok"

    other = next(label for label in stack.boxes if label != holder)
    box = stack.boxes[other]
    probe_turn = TurnState(number=98, kind="first", scope=[SLUG])
    for round_no, tool in enumerate(("get_latest_status", "get_queue", "get_status_history"), 1):
        probe_turn.round_no = round_no
        _text, is_error = await box.execute(tool, {"queue_id": stack.queue_id}, probe_turn)
        assert not is_error, tool
        last = probe_turn.observations[SLUG][-1]
        assert (last.via, last.price_minor) == ("status", 6500), tool

    # a full non-held turn: status read in round 1, belief in round 2, accepted via the status
    runner = stack.runners[other]
    first = runner.new_turn("first")
    assert await runner.run(first) == "ok" and first.beliefs_refused == 0
    belief = first.beliefs[SLUG]
    assert belief["observed_via"] == "status" and belief["price_minor"] == 6500
    assert first.ended_by == "harness"
    assert read_jsonl(stack.cfg.out_dir / "violations.jsonl") == []


async def test_ten_members_seat_nine_validators_and_need_five_agrees(
    app: FastAPI, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """T-224 / DESIGN 11.2 on the real server with the pinned livetest consensus values: a claim
    in a queue of 10 members seats min(9, 10) = 9 validators and needs max(2, 5, 5) = 5 agrees;
    the same arithmetic as `profile.consensus_required_for`."""
    actors = [await make_actor(db_sessionmaker, f"ten-{i}") for i in range(1, 11)]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as http:
        created = await rest_create_queue(http, actors[0])
        assert created.status_code == 201, created.text
        queue_id = str(created.json()["id"])
        for actor in actors[1:]:
            joined = await http.post(
                f"/v1/queues/{queue_id}/join",
                json={"goal": {"goal_type": "in_stock"}},
                headers=actor.headers,
            )
            assert joined.status_code == 201, joined.text
        published = await http.post(
            f"/v1/queues/{queue_id}/status", json=publish_body(), headers=actors[0].headers
        )
        assert published.status_code == 201, published.text
        consensus = published.json()["status_update"]["consensus"]
        detail = (await http.get(f"/v1/queues/{queue_id}", headers=actors[1].headers)).json()
    assert (consensus["validators"], consensus["required"]) == (9, 5)
    assert consensus["required"] == profile.consensus_required_for(10)
    round_ = detail["consensus_round"]
    assert (round_["validators"], round_["required"]) == (9, 5)
    assert len(round_["votes"]) == 9
