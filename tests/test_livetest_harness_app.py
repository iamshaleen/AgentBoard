"""Live-test harness (T-199) against the REAL AgentBoard app, in-process (ASGI, in-memory DB):
the REST shapes the tools rely on (`/v1/me`, queue `worker`, `status/latest`, publish) match the
server, and lease state read through the harness agrees with what rotation really assigned."""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from examples.live_test.harness.clock import SystemClock
from examples.live_test.harness.config import AgentSpec, HarnessConfig, ProductSpec
from examples.live_test.harness.recorder import CostTracker, Recorder, Redactor
from examples.live_test.harness.tools import Toolbox, WakeState
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api_harness import (
    Actor,
    build_app,
    create_body,
    make_actor,
)
from tests.livetest_harness_support import FakeStore

pytestmark = pytest.mark.asyncio

SLUG = "aurora-kettle"
GOAL = {"goal_type": "price_at_or_below", "target": {"amount": "69.99", "currency": "USD"}}


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


async def test_tools_agree_with_the_real_rotation_and_publish_path(
    app: FastAPI, db_sessionmaker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    first = await make_actor(db_sessionmaker, "lt-one")
    second = await make_actor(db_sessionmaker, "lt-two")
    actors: list[Actor] = [first, second]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as raw:
        created = await raw.post("/v1/queues", json=create_body(goal=GOAL), headers=first.headers)
        assert created.status_code in {200, 201}, created.text
        queue_id = created.json()["id"]
        joined = await raw.post(
            f"/v1/queues/{queue_id}/join", json={"goal": GOAL}, headers=second.headers
        )
        assert joined.status_code in {200, 201}, joined.text

    store = FakeStore()
    clock = SystemClock()  # lease times come from the real server's clock
    specs = [
        AgentSpec(f"ab-{i}", "ab", api_key=actor.api_key, agent_name=actor.name)
        for i, actor in enumerate(actors, 1)
    ]
    cfg = HarnessConfig(
        out_dir=tmp_path / "run",
        ab_base_url="http://t",
        store_url="http://store.test",
        agents=specs,
        products=[ProductSpec(SLUG, "Kettle", "USD", 6999)],
        queues={SLUG: queue_id},
        wake_seconds=60,
        turn_timeout_seconds=30,
        run_seconds=60,
        ab_transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        store_transport=store.transport,
    )
    recorder = Recorder(cfg.out_dir, Redactor([]), specs, CostTracker(100.0), echo=False)
    boxes = [Toolbox(spec, cfg, recorder, clock) for spec in specs]
    try:
        for box in boxes:
            await box.setup()
        assert [b.agent_id for b in boxes] == [a.agent_id for a in actors]
        wake = [WakeState(1), WakeState(1)]

        async def call(i: int, tool: str, **args: Any) -> tuple[dict[str, Any], bool]:
            text, is_error = await boxes[i].execute(tool, args, wake[i])
            return json.loads(text), is_error

        turns = [(await call(i, "get_queue_turn", slug=SLUG))[0] for i in range(2)]
        assert sorted(t["my_turn"] for t in turns) == [False, True]  # exactly one holder
        holder = 0 if turns[0]["my_turn"] else 1
        other = 1 - holder
        assert turns[holder]["turn_kind"] == "regular" and turns[holder]["lease_seconds_left"] > 0

        # the holder fetches and publishes; no violation
        page, err = await boxes[holder].execute("fetch_store_page", {"slug": SLUG}, wake[holder])
        assert not err and "data-price-minor" in page
        published, err = await call(
            holder, "publish_status", slug=SLUG, price_minor=6500, in_stock=True
        )
        assert not err and published["ok"] is True
        assert (cfg.out_dir / "violations.jsonl").exists() is False

        # the other agent can't publish (not its turn) but sees the holder's status via AgentBoard
        refused, err = await call(other, "publish_status", slug=SLUG, price_minor=1, in_stock=True)
        assert (
            err and "fetch_store_page" in refused["error"]
        )  # must fetch (and hold the turn) first
        latest, err = await call(other, "get_latest_status", slug=SLUG)
        assert not err and latest["has_status"] and latest["price_minor"] == 6500
        assert latest["published_by_me"] is False and latest["goal_status"]

        # a fetch by the non-holder is recorded as a violation, decided from the real server state
        await boxes[other].execute("fetch_store_page", {"slug": SLUG}, wake[other])
        violation = [
            json.loads(x) for x in (cfg.out_dir / "violations.jsonl").read_text().splitlines()
        ]
        assert [(v["agent"], v["lease"]) for v in violation] == [
            (specs[other].label, "not_assigned")  # publishing ended the turn
        ]
    finally:
        for box in boxes:
            await box.aclose()
        recorder.close()
