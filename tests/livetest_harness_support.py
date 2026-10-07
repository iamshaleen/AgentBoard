"""Fakes shared by the live-test harness tests (T-199): virtual clock, fake AgentBoard REST API,
fake store, scripted LLM clients. Not a test module. Nothing here touches a real network."""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from examples.live_test.harness.config import AgentSpec, HarnessConfig, ProductSpec
from examples.live_test.harness.llm import LLMResponse, ToolCall, Usage

PRODUCTS = [
    ProductSpec("aurora-kettle", "Aurora Kettle", "USD", 6999),
    ProductSpec("nimbus-lamp", "Nimbus Lamp", "USD", 4499),
]
QUEUES = {"aurora-kettle": "q-kettle", "nimbus-lamp": "q-lamp"}
BASE = datetime(2026, 10, 7, 12, 0, 0, tzinfo=UTC)


class VirtualClock:
    """`sleep` advances virtual time and waits only a few real milliseconds, enough for the
    in-flight (instant, fake) turns to finish before the next wake is dispatched."""

    def __init__(self) -> None:
        self.t = 0.0

    def monotonic(self) -> float:
        return self.t

    def utcnow(self) -> datetime:
        return BASE + timedelta(seconds=self.t)

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(0.005)  # let the in-flight turns run first, then jump the time
        self.t += max(seconds, 0.0)


class FakeStore:
    """The test store: `GET /products/{slug}` -> an HTML page. Records every fetch."""

    def __init__(self) -> None:
        self.state = {"aurora-kettle": (8999, True), "nimbus-lamp": (5999, True)}
        self.fetches: list[tuple[str, str]] = []  # (user agent, slug)
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        slug = request.url.path.rsplit("/", 1)[-1]
        if slug not in self.state:
            return httpx.Response(404, text="not found")
        self.fetches.append((request.headers.get("user-agent", ""), slug))
        price, in_stock = self.state[slug]
        return httpx.Response(
            200,
            text=(
                f'<html><p>Price: <span data-price-minor="{price}">${price // 100}.'
                f'{price % 100:02d}</span></p><p><span data-in-stock="{str(in_stock).lower()}">'
                f"{'In stock' if in_stock else 'Out of stock'}</span></p></html>"
            ),
        )

    def fetches_by(self, label: str) -> list[str]:
        return [slug for ua, slug in self.fetches if ua.endswith(f"/{label}")]


class FakeAgentBoard:
    """Just enough of AgentBoard REST for the harness: /v1/me, queue detail, latest, publish."""

    def __init__(self, clock: VirtualClock, keys: dict[str, str]) -> None:
        self.clock = clock
        self.keys = keys  # api key -> agent id
        #: queue id -> (assignee agent id, turn kind); missing = IDLE
        self.assigned: dict[str, tuple[str, str]] = {}
        self.lease_seconds = 300.0
        self.expired: set[str] = set()
        self.latest: dict[str, dict[str, Any]] = {}
        self.published: list[tuple[str, str, dict[str, Any]]] = []
        self.requests: list[tuple[str, str]] = []
        self.error_for_queue: dict[str, str] = {}
        self.transport = httpx.MockTransport(self._handle)

    def assign(self, slug: str, agent_id: str | None, kind: str = "regular") -> None:
        queue = QUEUES[slug]
        if agent_id is None:
            self.assigned.pop(queue, None)
        else:
            self.assigned[queue] = (agent_id, kind)

    @staticmethod
    def _err(status: int, code: str, message: str) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": code, "message": message}})

    def _handle(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        key = request.headers["authorization"].removeprefix("Bearer ")
        agent_id = self.keys.get(key)
        self.requests.append((request.method, request.url.path))
        if agent_id is None:
            return self._err(401, "unauthorized", "bad key")
        path = request.url.path
        if path == "/v1/me":
            return httpx.Response(200, json={"agent_id": agent_id})
        parts = path.strip("/").split("/")  # v1 queues <id> [status [latest]]
        queue = parts[2]
        if queue in self.error_for_queue:
            return self._err(500, "boom", self.error_for_queue[queue])
        if len(parts) == 3:
            return self._queue(queue)
        if parts[3:] == ["status", "latest"]:
            return self._latest(queue)
        if parts[3:] == ["status"] and request.method == "POST":
            return self._publish(queue, agent_id, json.loads(request.content))
        return self._err(404, "not_found", path)

    def _queue(self, queue: str) -> httpx.Response:
        if queue in self.assigned:
            assignee, kind = self.assigned[queue]
            expires = self.clock.utcnow() + timedelta(
                seconds=-5 if queue in self.expired else self.lease_seconds
            )
            worker: dict[str, Any] = {
                "state": "ASSIGNED",
                "turn_kind": kind,
                "current_assignee_agent_id": assignee,
                "lease_expires_at": expires.isoformat(),
            }
        else:
            worker = {
                "state": "IDLE",
                "turn_kind": None,
                "current_assignee_agent_id": None,
                "lease_expires_at": None,
            }
        return httpx.Response(200, json={"id": queue, "worker": worker})

    def _latest(self, queue: str) -> httpx.Response:
        update = self.latest.get(queue)
        return httpx.Response(
            200,
            json={
                "status_update": update,
                "goal_status": "met" if update and update["price_minor"] <= 6999 else "not_met",
                "goal_reached": bool(update and update["price_minor"] <= 6999),
            },
        )

    def _publish(self, queue: str, agent_id: str, body: dict[str, Any]) -> httpx.Response:
        if self.assigned.get(queue, ("", ""))[0] != agent_id:
            return self._err(409, "not_your_turn", "it is not your turn")
        self.published.append((queue, agent_id, body))
        update = {
            "id": f"s{len(self.published)}",
            "price_minor": body["price_minor"],
            "currency": body["currency"],
            "in_stock": body["in_stock"],
            "observed_age_seconds": 0,
            "verification": "unverified",
            "disputed": False,
            "publisher": {"agent_id": agent_id},
        }
        self.latest[queue] = update
        return httpx.Response(200, json={"status_update": update, "replayed": False})


class Scripted:
    """An LLM client driven by a callback: `script(agent_label, round_no, messages, tools)` returns
    the tool calls for that round (empty = finish). Usage and clock advance are configurable."""

    def __init__(
        self,
        label: str,
        script: Callable[[str, int, list[dict[str, Any]], list[dict[str, Any]]], list[ToolCall]],
        *,
        clock: VirtualClock | None = None,
        usage: Usage | None = None,
        seconds: float = 0.0,
        on_call: Callable[[str], Any] | None = None,
    ) -> None:
        self.label = label
        self.script = script
        self.clock = clock
        self.usage = usage or Usage(100, 20, 0, 0)
        self.seconds = seconds
        self.on_call = on_call
        self.calls = 0
        self.running = 0
        self.max_running = 0

    async def create(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        del system
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            if self.on_call is not None:
                maybe = self.on_call(self.label)
                if asyncio.iscoroutine(maybe):
                    await maybe
            round_no = sum(1 for m in messages if m["role"] == "assistant") + 1
            calls = self.script(self.label, round_no, messages, tools)
            self.calls += 1
            if self.clock is not None:
                self.clock.t += self.seconds
            content: list[Any] = [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls
            ]
            return LLMResponse("", calls, self.usage, "tool_use" if calls else "end_turn", content)
        finally:
            self.running -= 1


def make_cfg(
    out: Path,
    store: FakeStore,
    ab: FakeAgentBoard,
    *,
    n_ab: int = 4,
    n_ind: int = 1,
    wake: float = 60.0,
    run_seconds: float = 300.0,
    timeout: float = 30.0,
    cap: float = 100.0,
    secrets: list[str] | None = None,
) -> HarnessConfig:
    agents = [
        AgentSpec(f"ab-{i}", "ab", api_key=f"key-secret-ab-{i}-xxxxxxxx", agent_name=f"ab-{i}")
        for i in range(1, n_ab + 1)
    ] + [AgentSpec(f"ind-{i}", "independent") for i in range(1, n_ind + 1)]
    return HarnessConfig(
        out_dir=out,
        ab_base_url="http://agentboard.test",
        store_url="http://store.test",
        agents=agents,
        products=PRODUCTS,
        queues=QUEUES,
        wake_seconds=wake,
        turn_timeout_seconds=timeout,
        run_seconds=run_seconds,
        cost_cap_usd=cap,
        secrets=[a.api_key for a in agents if a.api_key] + (secrets or []),
        ab_transport=ab.transport,
        store_transport=store.transport,
    )


def ab_keys(n: int = 4) -> dict[str, str]:
    """api key -> agent id, matching `make_cfg`."""
    return {f"key-secret-ab-{i}-xxxxxxxx": f"agent-ab-{i}" for i in range(1, n + 1)}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
