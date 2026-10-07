"""Fakes shared by the live-test harness tests (T-199, F-1/F-2/F-20): virtual clock, a fake
AgentBoard that speaks real MCP JSON-RPC at `/mcp` (plus the read-only REST routes the harness
uses), a fake store, scripted LLM clients. Not a test module. Nothing here touches a real network.

The fake AgentBoard follows the real server where it matters for the harness: a publish ends the
turn (the queue goes IDLE), a publish needs the turn (`not_your_turn`), `observed_at` must be newer
than the last status and not older than the assignment minus the clock skew (`not_newer`,
`before_turn`), `GET /v1/queues/{id}` is recorded because the harness must never call it.
"""

# ruff: noqa: PLR2004, PLR0911, ASYNC110 - literal test values; a fake with many returns; polling

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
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
OPERATOR_TOKEN = "operator-token-" + "x" * 30
#: A loopback host: the store's operator routes refuse anything else.
STORE_URL = "http://127.0.0.1:8100"
SERVER_INSTRUCTIONS = (
    "FAKE AgentBoard instructions: only the assigned member may publish_status. "
    "Act only on goal_reached == true."
)


class VirtualClock:
    """`sleep` advances virtual time; `settle` (called by the loop before it jumps) lets in-flight
    fast work run first, so a whole "run" takes real milliseconds. Work that is still running
    after the settle window is "slow" and is skipped by the loop's skip-if-running rule."""

    def __init__(self, settle_seconds: float = 0.25) -> None:
        self.t = 0.0
        self.settle_seconds = settle_seconds

    def monotonic(self) -> float:
        return self.t

    def utcnow(self) -> datetime:
        return BASE + timedelta(seconds=self.t)

    async def settle(self, has_running: Callable[[], bool]) -> None:
        deadline = time.monotonic() + self.settle_seconds
        await asyncio.sleep(0)
        while has_running() and time.monotonic() < deadline:
            await asyncio.sleep(0.001)

    async def sleep(self, seconds: float) -> None:
        """Concurrent sleepers that started together wake at the SAME virtual instant (the time
        moves to the latest target, it does not add up)."""
        target = self.t + max(seconds, 0.0)
        await asyncio.sleep(0)
        self.t = max(self.t, target)


class FakeStore:
    """The test store: `GET /products/{slug}` -> an HTML page; `POST /operator/run/start`.
    Records every fetch."""

    def __init__(self) -> None:
        self.state = {"aurora-kettle": (8999, True), "nimbus-lamp": (5999, True)}
        self.fetches: list[tuple[str, str]] = []  # (user agent, slug)
        self.padding = 0  # extra characters on every page
        self.run_starts: list[str] = []  # bearer tokens presented to /operator/run/start
        self.operator_status = 200
        self.transport = httpx.MockTransport(self._ahandle)

    async def _ahandle(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)  # a real store suspends: parallel tool calls interleave here
        return self._handle(request)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/operator/run/start":
            self.run_starts.append(request.headers.get("authorization", ""))
            if self.operator_status != 200:
                return httpx.Response(self.operator_status, json={"error": "no"})
            return httpx.Response(
                200, json={"run_id": "run-test-1", "started_at": BASE.isoformat()}
            )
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
                f"{'In stock' if in_stock else 'Out of stock'}</span></p>"
                f"{'x' * self.padding}</html>"
            ),
        )

    def fetches_by(self, label: str) -> list[str]:
        return [slug for ua, slug in self.fetches if ua.endswith(f"/{label}")]


def _tool(
    name: str, description: str, props: dict[str, Any], required: list[str]
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": props,
            "required": required,
            "additionalProperties": False,
        },
    }


FAKE_MCP_TOOLS = [
    _tool(
        "whoami",
        "Your account and one page of its queue memberships. active_only=true lists active "
        "memberships only. Call it every poll_after_seconds to catch your turns.",
        {"active_only": {"type": "boolean", "default": False}},
        [],
    ),
    _tool(
        "get_latest_status",
        "Latest published status of a queue and goal_reached / goal_status for YOUR goal.",
        {"queue_id": {"type": "string"}},
        ["queue_id"],
    ),
    _tool(
        "publish_status",
        "Publish a scheduled check result. ONLY the assigned member may publish.",
        {
            "queue_id": {"type": "string"},
            "platform": {"type": "string"},
            "in_stock": {"type": "boolean"},
            "observed_at": {"type": "string"},
            "price": {"type": "string"},
            "price_minor": {"type": "integer"},
            "currency": {"type": "string"},
            "platform_ref": {"type": "string"},
            "idempotency_key": {"type": "string"},
        },
        ["queue_id", "platform", "in_stock", "observed_at"],
    ),
    _tool(
        "get_queue",
        "Queue detail (not used by the harness).",
        {"queue_id": {"type": "string"}},
        ["queue_id"],
    ),
    _tool(
        "get_status_history",
        "Status history of a queue, newest first (items).",
        {"queue_id": {"type": "string"}, "limit": {"type": "integer"}},
        ["queue_id"],
    ),
    *[
        _tool(name, f"{name}: state-changing, refused by the harness.", {"queue_id": {}}, [])
        for name in (
            "deactivate_agent",
            "leave_queue",
            "join_queue",
            "create_queue",
            "set_goal",
            "set_preferences",
            "set_webhook",
            "remove_webhook",
        )
    ],
    _tool("flag_status", "Dispute a status.", {"queue_id": {"type": "string"}}, []),
]


class FakeAgentBoard:
    """AgentBoard for the harness: `/mcp` (JSON-RPC over HTTP, stateless like the real server) and
    the read-only REST routes `/v1/me`, `/v1/queues` and `/v1/queues/{id}/status`."""

    def __init__(self, clock: VirtualClock, keys: dict[str, str]) -> None:
        self.clock = clock
        self.keys = keys  # api key -> agent id
        self.names = {agent_id: agent_id.removeprefix("agent-") for agent_id in keys.values()}
        #: queue id -> (assignee agent id, turn kind, assigned_at, lease_expires_at); missing = IDLE
        self.assigned: dict[str, tuple[str, str, datetime, datetime]] = {}
        self.lease_seconds = 150.0
        self.skew_seconds = 60.0
        self.latest: dict[str, dict[str, Any]] = {}
        self.history: dict[str, list[dict[str, Any]]] = {}
        self.published: list[tuple[str, str, dict[str, Any]]] = []
        self.replays: dict[tuple[str, str], dict[str, Any]] = {}
        self.publish_count: dict[str, int] = {agent_id: 0 for agent_id in keys.values()}
        self.misses: dict[str, int] = {agent_id: 0 for agent_id in keys.values()}
        self.quarantined: set[str] = set()
        self.foreign_queues: list[str] = []
        self.corroborated: set[str] = set()
        self.requests: list[tuple[str, str]] = []  # REST (method, path)
        self.mcp_calls: list[tuple[str, str, dict[str, Any]]] = []  # (agent id, tool, args)
        self.mcp_requests = 0
        self.error_tools: dict[str, str] = {}
        self.extra_agent_names: dict[str, list[str]] = {}  # more agents of an account
        self.goals: dict[tuple[str, str], dict[str, Any]] = {}  # (agent id, queue) -> goal
        self.hidden: set[tuple[str, str]] = set()  # (agent id, queue) memberships gone
        self.mcp_down_agents: set[str] = set()  # their /mcp answers 500 from `mcp_down_after`
        self.mcp_down_after = 0.0
        self.mcp_up_after = float("inf")  # ... and answer again from here
        self.pad_status = 0  # characters of padding in every `get_latest_status` result
        self.me_failure = False  # `/v1/me` answers 500 (a REST outage)
        self.tools = FAKE_MCP_TOOLS
        self.transport = httpx.MockTransport(self._handle)

    # -- scenario helpers
    def assign(self, slug: str, agent_id: str | None, kind: str = "regular") -> None:
        queue = QUEUES[slug]
        if agent_id is None:
            self.assigned.pop(queue, None)
        else:
            now = self.clock.utcnow()
            self.assigned[queue] = (
                agent_id,
                kind,
                now,
                now + timedelta(seconds=self.lease_seconds),
            )

    def expire(self, slug: str) -> None:
        """The assignee's lease ran out (the queue stays ASSIGNED until advanced)."""
        queue = QUEUES[slug]
        agent, kind, assigned_at, _ = self.assigned[queue]
        self.assigned[queue] = (
            agent,
            kind,
            assigned_at,
            self.clock.utcnow() - timedelta(seconds=5),
        )

    def calls(self, tool: str, agent_id: str | None = None) -> list[dict[str, Any]]:
        return [a for who, name, a in self.mcp_calls if name == tool and agent_id in (None, who)]

    # -- plumbing
    @staticmethod
    def _err(status: int, code: str, message: str) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": code, "message": message}})

    def _agent(self, request: httpx.Request) -> str | None:
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        return self.keys.get(key)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        agent_id = self._agent(request)
        path = request.url.path
        if path == "/mcp":
            return self._mcp(request, agent_id)
        self.requests.append((request.method, path))
        if agent_id is None:
            return self._err(401, "unauthorized", "bad key")
        if path == "/v1/me":
            if self.me_failure:
                return self._err(500, "boom", "db down")
            return httpx.Response(200, json=self._me(agent_id, active_only=True))
        if path == "/v1/queues":
            return httpx.Response(200, json=self._browse())
        parts = path.strip("/").split("/")  # v1 queues <id> [status]
        if len(parts) == 4 and parts[3] == "status":
            return httpx.Response(
                200, json={"items": self.history.get(parts[2], []), "next_cursor": None}
            )
        return self._err(404, "not_found", path)

    # -- REST views
    def _worker(self, queue: str, agent_id: str) -> dict[str, Any]:
        if queue not in self.assigned:
            return {
                "state": "IDLE",
                "is_my_turn": False,
                "turn_kind": None,
                "assigned_at": None,
                "lease_expires_at": None,
                "lease_remaining_seconds": None,
            }
        assignee, kind, assigned_at, expires = self.assigned[queue]
        mine = assignee == agent_id
        remaining = int((expires - self.clock.utcnow()).total_seconds())
        return {
            "state": "ASSIGNED",
            "is_my_turn": mine,
            "turn_kind": kind if mine else None,
            "assigned_at": assigned_at.isoformat(),
            "lease_expires_at": expires.isoformat(),
            "lease_remaining_seconds": remaining,
        }

    def _me(self, agent_id: str, *, active_only: bool) -> dict[str, Any]:
        del active_only
        now = self.clock.utcnow()
        memberships = [
            {
                "queue_id": queue,
                "active": True,
                "consecutive_misses": self.misses[agent_id],
                "publish_count": self.publish_count[agent_id],
                "quarantined_until": (
                    (now + timedelta(seconds=180)).isoformat()
                    if agent_id in self.quarantined
                    else None
                ),
                "held_by_me": True,
                "goal": self.goals.get((agent_id, queue), {"goal_type": "price_at_or_below"}),
                "worker": self._worker(queue, agent_id),
            }
            for queue in [*QUEUES.values(), *self.foreign_queues]
            if (agent_id, queue) not in self.hidden
        ]
        name = self.names[agent_id]
        return {
            "user_id": f"user-{name}",
            "email": f"{name}@example.test",
            "agent_id": agent_id,
            "agent": {"agent_id": agent_id, "name": name},
            "agents": [
                {"agent_id": agent_id, "name": name},
                *(
                    {"agent_id": f"x-{n}", "name": n}
                    for n in self.extra_agent_names.get(agent_id, [])
                ),
            ],
            "memberships": memberships,
            "next_cursor": None,
            "poll_after_seconds": 50,
            "server_time": now.isoformat(),
        }

    def _browse(self) -> dict[str, Any]:
        items = []
        for queue in [*QUEUES.values(), *self.foreign_queues]:
            assignee = self.assigned.get(queue)
            items.append(
                {
                    "id": queue,
                    "members_count": len(self.keys),
                    "publishers_24h": len({p[1] for p in self.published if p[0] == queue}),
                    "worker": {
                        "state": "ASSIGNED" if assignee else "IDLE",
                        "turn_kind": assignee[1] if assignee else None,
                        "current_assignee_agent_id": assignee[0] if assignee else None,
                        "lease_expires_at": assignee[3].isoformat() if assignee else None,
                    },
                }
            )
        return {"items": items, "next_cursor": None}

    # -- MCP (JSON-RPC)
    def _mcp(self, request: httpx.Request, agent_id: str | None) -> httpx.Response:
        self.mcp_requests += 1
        if (
            agent_id in self.mcp_down_agents
            and self.mcp_down_after <= self.clock.t < self.mcp_up_after
        ):
            raise httpx.ConnectError("agentboard is down")
        message = json.loads(request.content)
        method, ident = message.get("method"), message.get("id")
        if ident is None:  # a notification
            return httpx.Response(202)
        if method == "initialize":
            result: dict[str, Any] = {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "AgentBoard", "version": "fake"},
                "instructions": SERVER_INSTRUCTIONS,
            }
        elif method == "tools/list":
            result = {"tools": self.tools}
        elif method == "tools/call":
            result = self._call(
                agent_id, message["params"]["name"], message["params"].get("arguments") or {}
            )
        else:
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "nope"}},
            )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": ident, "result": result})

    @staticmethod
    def _result(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "structuredContent": payload,
            "isError": is_error,
        }

    def _tool_error(self, code: str, message: str) -> dict[str, Any]:
        return self._result({"error": {"code": code, "message": message}}, is_error=True)

    def _call(self, agent_id: str | None, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if agent_id is None:
            return self._tool_error("unauthorized", "bad key")
        self.mcp_calls.append((agent_id, name, args))
        if name in self.error_tools:
            return self._tool_error("internal_error", self.error_tools[name])
        if name == "whoami":
            return self._result(self._me(agent_id, active_only=bool(args.get("active_only"))))
        if name == "get_latest_status":
            return self._latest(agent_id, str(args.get("queue_id")))
        if name == "publish_status":
            return self._publish(agent_id, args)
        if name == "get_status_history":
            return self._result({"items": self.history.get(str(args.get("queue_id")), [])})
        if name == "get_queue":
            queue = str(args.get("queue_id"))
            return self._result({"id": queue, "latest_status": self.latest.get(queue)})
        if name in {t["name"] for t in self.tools}:
            return self._result({"ok": True, "tool": name})
        return self._tool_error("invalid_request", f"unknown tool {name}")

    def _latest(self, agent_id: str, queue: str) -> dict[str, Any]:
        if queue not in QUEUES.values():
            return self._tool_error("queue_not_found", queue)
        update = self.latest.get(queue)
        slug = next(s for s, q in QUEUES.items() if q == queue)
        target = next(p.target_price_minor for p in PRODUCTS if p.slug == slug)
        status, reached = "unknown", False
        if update is not None:
            meets = update["price_minor"] <= target and update["in_stock"]
            if not meets:
                status = "not_met"
            elif update["publisher"]["agent_id"] == agent_id or queue in self.corroborated:
                status, reached = "met", True
            else:
                status = "unverified"
        return self._result(
            {
                "status_update": update,
                "latest_by_platform": [update] if update else [],
                "goal_reached": reached if update else None,
                "goal_status": status,
                "goal_evidence_status_id": update["id"] if update else None,
                "content_notice": "FAKE content notice" + "x" * self.pad_status,
            }
        )

    def _publish(self, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
        queue = str(args.get("queue_id"))
        key = str(args.get("idempotency_key") or "")
        if (agent_id, key) in self.replays and key:
            return self._result({"status_update": self.replays[(agent_id, key)], "replayed": True})
        if self.assigned.get(queue, ("",))[0] != agent_id:
            return self._tool_error("not_your_turn", "it is not your turn")
        _, _, assigned_at, expires = self.assigned[queue]
        if expires <= self.clock.utcnow():
            return self._tool_error("lease_expired", "your lease ran out")
        try:
            observed = datetime.fromisoformat(str(args["observed_at"]).replace("Z", "+00:00"))
            price = (
                int(args["price_minor"])
                if args.get("price_minor") is not None
                else int((Decimal(str(args["price"])) * 100).to_integral_value())
            )
        except (KeyError, ValueError, ArithmeticError):
            return self._tool_error("invalid_request", "bad observed_at or price")
        if observed < assigned_at - timedelta(seconds=self.skew_seconds):
            return self._tool_error("before_turn", "observed before your turn started")
        previous = self.latest.get(queue)
        if previous is not None and observed <= datetime.fromisoformat(previous["observed_at"]):
            return self._tool_error("not_newer", "not newer than the latest status")
        update = {
            "id": f"s{len(self.published) + 1}",
            "price_minor": price,
            "currency": args.get("currency"),
            "in_stock": args["in_stock"],
            "observed_at": observed.isoformat(),
            "verification": "unverified",
            "publisher": {"agent_id": agent_id},
        }
        self.published.append((queue, agent_id, args))
        self.latest[queue] = update
        self.history.setdefault(queue, []).insert(0, update)
        self.publish_count[agent_id] += 1
        if key:
            self.replays[(agent_id, key)] = update
        del self.assigned[queue]  # a publish ends the turn
        return self._result({"status_update": update, "replayed": False})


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
        stop_reason: str | None = None,
    ) -> None:
        self.label = label
        self.script = script
        self.clock = clock
        self.usage = usage or Usage(100, 20, 0, 0)
        self.seconds = seconds
        self.on_call = on_call
        self.stop_reason = stop_reason
        self.calls = 0
        self.running = 0
        self.max_running = 0
        self.systems: list[str] = []
        self.tool_lists: list[list[dict[str, Any]]] = []
        self.first_messages: list[str] = []

    async def create(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            self.systems.append(system)
            self.tool_lists.append(tools)
            self.first_messages.append(str(messages[0]["content"]))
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
            reason = self.stop_reason or ("tool_use" if calls else "end_turn")
            return LLMResponse("", calls, self.usage, reason, content)
        finally:
            self.running -= 1


class Spy:
    """Wraps an LLM client and records what the model was shown."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.systems: list[str] = []
        self.tool_lists: list[list[dict[str, Any]]] = []
        self.firsts: list[str] = []

    async def create(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        self.systems.append(system)
        self.tool_lists.append(tools)
        self.firsts.append(str(messages[0]["content"]))
        response: LLMResponse = await self.inner.create(
            system=system, messages=messages, tools=tools
        )
        return response


def make_cfg(
    out: Path,
    store: FakeStore,
    ab: FakeAgentBoard,
    *,
    n_ab: int = 4,
    n_ind: int = 1,
    probe: float = 15.0,
    ind_wake: float = 180.0,
    run_seconds: float = 300.0,
    timeout: float = 30.0,
    cap: float = 100.0,
    agent_cap: float = 100.0,
    secrets: list[str] | None = None,
    operator_token: str | None = None,
    mode: str = "fake",
    stagger: float = 0.0,
    max_calls: int = 100,
    spacing_ms: int = 0,
    control_agent: str | None = "ab-4",
) -> HarnessConfig:
    agents = [
        AgentSpec(f"ab-{i}", "ab", api_key=f"key-secret-ab-{i}-xxxxxxxx", agent_name=f"ab-{i}")
        for i in range(1, n_ab + 1)
    ] + [AgentSpec(f"ind-{i}", "independent") for i in range(1, n_ind + 1)]
    return HarnessConfig(
        out_dir=out,
        ab_base_url="http://agentboard.test",
        store_url=STORE_URL,
        agents=agents,
        products=PRODUCTS,
        queues=QUEUES,
        probe_seconds=probe,
        ind_wake_seconds=ind_wake,
        turn_timeout_seconds=timeout,
        run_seconds=run_seconds,
        cost_cap_usd=cap,
        agent_cap_usd=agent_cap,
        mode="real" if mode == "real" else "fake",
        control_agent=control_agent,
        operator_token=operator_token,
        start_stagger_seconds=stagger,
        max_concurrent_llm_calls=max_calls,
        min_llm_call_spacing_ms=spacing_ms,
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
