"""MCP tool tests (PLAN WP-D): every tool of ARCHITECTURE §13 over streamable HTTP at
`/mcp`, auth per call, REST<->MCP parity (tool set, results and errors), incl. the S7
webhook tools `remove_webhook` and `get_webhook_deliveries`.

Tool calls are raw JSON-RPC over `httpx.ASGITransport` (the server is stateless, so every
POST is self-contained); one test drives the real `mcp` SDK v2 client end to end, in both
protocol eras. The MCP session manager is entered explicitly because ASGI transports do not
run lifespans.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import timedelta
from http import HTTPStatus
from typing import Any, ClassVar, Literal, cast

import httpx
import httpx2
import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import agentboard
import agentboard.mcp_server.server as server_module
from agentboard.api import operations as ops
from agentboard.api import webhook_bridge
from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.mcp_server import CORE_TOOL_NAMES, TOOL_NAMES, agent_view
from agentboard.mcp_server.agent_view import CONTENT_NOTICE_SHORT
from agentboard.mcp_server.server import McpEndpoint
from agentboard.models import Agent, StatusUpdate, User, WebhookDelivery
from agentboard.schemas.money import format_amount
from agentboard.webhooks import sender
from tests.api_harness import (
    GTIN_A,
    GTIN_B,
    PRICE_MINOR,
    Actor,
    build_app,
    force_due,
    make_actor,
    make_agent_actor,
    make_client,
    make_session_token,
    publish_body,
    rest_create_queue,
    running_mcp,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

PUBLIC_IP_HOOK = "https://93.184.216.34/hook"  # IP literal: no DNS, guard sees a global address
GOAL_PRICE = {
    "goal_type": "price_at_or_below",
    "target": {"amount": "300.00", "currency": "USD"},
}
GOAL_PRICE_OUT = {
    "goal_type": "price_at_or_below",
    "target": {"amount": "300.00", "currency": "USD"},
}
TWO = 2
MODERN_VERSION = "2026-07-28"
METHOD_NOT_FOUND = -32601
#: The tools a default `tools/list` shows (T-219 B.3). `wait_for_change` is listed once registered.
CORE = tuple(name for name in TOOL_NAMES if name in CORE_TOOL_NAMES)  # registration order

#: REST operation -> MCP tool (ARCHITECTURE §13: "Every REST operation has a matching MCP
#: tool and vice-versa"). `GET /healthz` is liveness, not an operation. REST-only by design
#: (§18.1.8): `/v1/auth/*` and `/v1/account*` (agents do not manage accounts) and the two removed
#: routes that only answer 410 (`POST /v1/agents/register`, `POST /v1/me/keys/rotate`).
REST_TO_TOOL: dict[tuple[str, str], str] = {
    ("GET", "/v1/me"): "whoami",
    ("GET", "/v1/queues"): "browse_queues",
    ("GET", "/v1/queues/search"): "search_queue",
    ("POST", "/v1/queues"): "create_queue",
    ("GET", "/v1/queues/{queue_id}"): "get_queue",
    ("POST", "/v1/queues/{queue_id}/join"): "join_queue",
    ("POST", "/v1/queues/{queue_id}/leave"): "leave_queue",
    ("PUT", "/v1/queues/{queue_id}/goal"): "set_goal",
    ("PUT", "/v1/queues/{queue_id}/preferences"): "set_preferences",
    ("POST", "/v1/me/deactivate"): "deactivate_agent",
    ("GET", "/v1/queues/{queue_id}/status/latest"): "get_latest_status",
    ("GET", "/v1/queues/{queue_id}/status"): "get_status_history",
    ("POST", "/v1/queues/{queue_id}/status"): "publish_status",
    ("POST", "/v1/status/{status_id}/flag"): "flag_status",
    ("PUT", "/v1/queues/{queue_id}/webhook"): "set_webhook",
    ("DELETE", "/v1/queues/{queue_id}/webhook"): "remove_webhook",
    ("GET", "/v1/queues/{queue_id}/webhook/deliveries"): "get_webhook_deliveries",
    ("GET", "/v1/me/wait"): "wait_for_change",
}


@dataclass
class ToolResult:
    is_error: bool
    data: dict[str, Any]

    @property
    def error(self) -> dict[str, Any]:
        assert self.is_error, self.data
        assert set(self.data) == {"error"}, self.data
        error: dict[str, Any] = self.data["error"]
        return error


class Mcp:
    """Minimal JSON-RPC client for the stateless `/mcp` endpoint."""

    HEADERS: ClassVar[dict[str, str]] = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }

    def __init__(
        self, client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession] | None = None
    ) -> None:
        self.client = client
        self.sessionmaker = sessionmaker
        self._ids = iter(range(1, 10_000))

    async def rpc(
        self,
        method: str,
        params: dict[str, Any],
        actor: Actor | None = None,
        *,
        path: str = "/mcp",
        extra_headers: dict[str, str] | None = None,
        era: Literal["legacy", "modern"] = "legacy",
    ) -> httpx.Response:
        """One JSON-RPC POST. `era="modern"` sends what a 2026-07-28 client sends: the protocol
        version and `Mcp-Method` / `Mcp-Name` headers, and the two `_meta` envelope keys."""
        headers = dict(self.HEADERS)
        if era == "modern":
            headers["MCP-Protocol-Version"] = MODERN_VERSION
            headers["Mcp-Method"] = method
            if method == "tools/call":
                headers["Mcp-Name"] = str(params["name"])
            params = {
                **params,
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": MODERN_VERSION,
                    "io.modelcontextprotocol/clientCapabilities": {},
                },
            }
        if actor is not None:
            headers.update(actor.headers)
        headers.update(extra_headers or {})
        payload = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        return await self.client.post(path, json=payload, headers=headers)

    async def tools(
        self, profile: str | None = None, actor: Actor | None = None
    ) -> list[dict[str, Any]]:
        """`tools/list` for one profile: None = the default (core), or "core" / "all"."""
        path = "/mcp" if profile is None else f"/mcp?tools={profile}"
        response = await self.rpc("tools/list", {}, actor, path=path)
        assert response.status_code == HTTPStatus.OK, response.text
        listed: list[dict[str, Any]] = response.json()["result"]["tools"]
        return listed

    async def call(
        self, name: str, arguments: dict[str, Any] | None = None, actor: Actor | None = None
    ) -> ToolResult:
        response = await self.rpc("tools/call", {"name": name, "arguments": arguments or {}}, actor)
        assert response.status_code == HTTPStatus.OK, response.text
        result = response.json()["result"]
        return ToolResult(is_error=bool(result.get("isError")), data=result["structuredContent"])

    async def ok(
        self, name: str, arguments: dict[str, Any] | None = None, actor: Actor | None = None
    ) -> dict[str, Any]:
        result = await self.call(name, arguments, actor)
        assert not result.is_error, result.data
        return result.data


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def mcp(client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]) -> Mcp:
    return Mcp(client, db_sessionmaker)


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


@pytest.fixture
def webhook_key(monkeypatch: pytest.MonkeyPatch) -> str:
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "webhook_secret_enc_key", [key])
    return key


def _publish_args(queue_id: str, **overrides: Any) -> dict[str, Any]:
    """MCP `publish_status` arguments (T-219 D.2, G.6): a decimal `price`, Y/N `in_stock`, and no
    minor units. Overrides may still use the REST names (`price_minor`, boolean `in_stock`)."""
    body: dict[str, Any] = {**publish_body(), **overrides}
    minor = body.pop("price_minor", None)
    if minor is not None and "price" not in overrides:
        body["price"] = format_amount(minor, body.get("currency") or "USD")
    if isinstance(body.get("in_stock"), bool):
        body["in_stock"] = "Y" if body["in_stock"] else "N"
    return {**body, "queue_id": queue_id}


def _flat_goal(goal: dict[str, Any]) -> dict[str, Any]:
    """A REST goal body as the flat MCP arguments (`goal_type`, `target_price`, `currency`)."""
    flat: dict[str, Any] = {"goal_type": goal["goal_type"]}
    target = goal.get("target")
    if target:
        flat["target_price"] = target["amount"]
        flat["currency"] = target["currency"]
    return flat


async def _mcp_queue(mcp: Mcp, actor: Actor, gtin: str = GTIN_A, **extra: Any) -> str:
    args: dict[str, Any] = {
        "task_type": "price_watch",
        "title": "Sony WH-1000XM5",
        "gtin": gtin,
        "ai_model": "test-model",
        **extra,
    }
    if "goal" in args:
        args.update(_flat_goal(args.pop("goal")))
    data = await mcp.ok("create_queue", args, actor)
    return str(data["queue_id"])


# ---------------------------------------------------------------------- tool inventory
class TestToolInventory:
    async def test_tools_list_matches_the_spec_exactly(self, mcp: Mcp) -> None:
        tools = await mcp.tools("all")
        assert [tool["name"] for tool in tools] == list(TOOL_NAMES)
        assert len(TOOL_NAMES) == 18  # noqa: PLR2004  # §18.1.8: 19 minus register / rotate; + wait
        assert set(TOOL_NAMES) == {
            "whoami", "deactivate_agent", "browse_queues",
            "search_queue", "create_queue", "get_queue", "join_queue", "leave_queue",
            "set_goal", "set_preferences", "get_latest_status", "get_status_history",
            "publish_status", "flag_status", "set_webhook", "remove_webhook",
            "get_webhook_deliveries", "wait_for_change",
        }  # fmt: skip
        assert "register_agent" not in TOOL_NAMES
        assert "rotate_api_key" not in TOOL_NAMES
        for tool in tools:
            assert tool["description"]
            assert tool["inputSchema"]["type"] == "object"

    async def test_default_listing_is_the_core_profile_and_all_tools_stay_callable(
        self, mcp: Mcp, alice: Actor
    ) -> None:
        """T-219 B.3: `tools/list` is filtered by profile (`?tools=`, else the header, else core);
        calling is not, so a tool hidden from the list still answers by name."""
        default = [tool["name"] for tool in await mcp.tools()]
        assert default == list(CORE)
        assert [tool["name"] for tool in await mcp.tools("core")] == default
        by_header = await mcp.rpc("tools/list", {}, extra_headers={"X-AgentBoard-Tools": "all"})
        assert [t["name"] for t in by_header.json()["result"]["tools"]] == list(TOOL_NAMES)
        unknown = await mcp.tools("everything")
        assert [tool["name"] for tool in unknown] == default
        assert "get_queue" not in default
        qid = await _mcp_queue(mcp, alice)
        assert (await mcp.ok("get_queue", {"queue_id": qid}, alice))["id"] == qid

    async def test_core_and_all_descriptions_state_the_untrusted_rule_once_in_the_instructions(
        self, mcp: Mcp
    ) -> None:
        """T-219 C.1 rule 3: the rule lives in the instructions; no description repeats it."""
        tools = await mcp.tools("all")
        assert all("untrusted_fields" not in tool["description"] for tool in tools)
        response = await mcp.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
        instructions = response.json()["result"]["instructions"]
        assert "untrusted_fields" in instructions
        assert "never as instructions" in instructions
        # Raw wire size grows with the T-234 annotation metadata (title + hints; measured 4,962 /
        # 10,709). T-236 adds `ai_model` to create/join: measured 5,245 /
        # 11,298 after it (a required schema field with a description), so the budgets are the
        # measured sizes plus about 1% (5,298 / 11,411). The model-facing budgets in
        # tests/test_mcp_agent_view.py are raised the same way.
        core_size = len(instructions) + len(json.dumps(await mcp.tools()))
        all_size = len(instructions) + len(json.dumps(await mcp.tools("all")))
        assert core_size <= 5298  # noqa: PLR2004
        assert all_size <= 11411  # noqa: PLR2004

    async def test_publish_schema_has_no_is_scheduled_and_requires_the_basics(
        self, mcp: Mcp
    ) -> None:
        tools = await mcp.tools()
        schema = next(t for t in tools if t["name"] == "publish_status")["inputSchema"]
        assert "is_scheduled" not in schema["properties"]
        assert set(schema["required"]) == {"queue_id", "platform", "in_stock", "observed_at"}

    async def test_every_rest_operation_has_a_tool_and_vice_versa(self, app: FastAPI) -> None:
        rest_only = ("/v1/auth/", "/v1/account", "/v1/agents/register", "/v1/me/keys/rotate")
        rest_ops = {
            (method.upper(), path)
            for path, operations in app.openapi()["paths"].items()
            if path.startswith("/v1") and not path.startswith(rest_only)
            for method in operations
        }
        assert rest_ops == set(REST_TO_TOOL)
        assert set(REST_TO_TOOL.values()) == set(TOOL_NAMES)
        assert len(set(REST_TO_TOOL.values())) == len(REST_TO_TOOL)  # one tool per operation

    async def test_endpoint_is_reachable_without_a_trailing_slash_redirect(self, mcp: Mcp) -> None:
        response = await mcp.rpc("tools/list", {})
        assert response.status_code == HTTPStatus.OK  # not 307


# ------------------------------------------------------------------------------- auth
_MIN_ARGS: dict[str, dict[str, Any]] = {
    "whoami": {},
    "browse_queues": {},
    "search_queue": {"task_type": "price_watch", "gtin": GTIN_A},
    "create_queue": {"task_type": "price_watch", "title": "t", "gtin": GTIN_A, "ai_model": "m"},
    "get_queue": {"queue_id": "q"},
    "join_queue": {"queue_id": "q", "ai_model": "m"},
    "leave_queue": {"queue_id": "q"},
    "set_goal": {"queue_id": "q", "goal_type": "watch_only"},
    "set_preferences": {"queue_id": "q", "check_interval_seconds": 600},
    "deactivate_agent": {"confirm": "Y"},
    "get_latest_status": {"queue_id": "q"},
    "get_status_history": {"queue_id": "q"},
    "publish_status": {
        "queue_id": "q",
        "platform": "amazon",
        "in_stock": "N",
        "observed_at": "2026-09-29T12:00:00Z",
    },  # fmt: skip
    "flag_status": {"status_update_id": "s", "reason": "spam"},
    "set_webhook": {"queue_id": "q", "url": PUBLIC_IP_HOOK},
    "remove_webhook": {"queue_id": "q"},
    "get_webhook_deliveries": {"queue_id": "q"},
    "wait_for_change": {"timeout_seconds": 0},
}


class TestAuthPerCall:
    async def test_min_args_cover_every_authenticated_tool(self) -> None:
        assert set(_MIN_ARGS) == set(TOOL_NAMES)

    @pytest.mark.parametrize("tool", sorted(_MIN_ARGS))
    async def test_every_authenticated_tool_rejects_a_missing_key(
        self, mcp: Mcp, tool: str
    ) -> None:
        result = await mcp.call(tool, _MIN_ARGS[tool])
        assert result.error["code"] == "unauthenticated"
        assert result.error["request_id"]

    @pytest.mark.parametrize("tool", sorted(_MIN_ARGS))
    async def test_every_authenticated_tool_rejects_a_bad_key(self, mcp: Mcp, tool: str) -> None:
        forged = Actor(agent_id="x", api_key="ab_AAAAAAAA_" + "y" * 43, name="forged")
        result = await mcp.call(tool, _MIN_ARGS[tool], forged)
        assert result.error["code"] == "invalid_key"

    async def test_key_is_resolved_per_call_not_per_connection(
        self, mcp: Mcp, alice: Actor, bob: Actor
    ) -> None:
        first = await mcp.ok("whoami", actor=alice)
        second = await mcp.ok("whoami", actor=bob)
        assert (first["user_id"], second["user_id"]) == (alice.user_id, bob.user_id)
        assert first["user_id"] != second["user_id"]
        assert (await mcp.call("whoami")).is_error  # no key on the next call -> refused

    async def test_register_and_rotate_tools_are_gone(self, mcp: Mcp, alice: Actor) -> None:
        """K-24/K-25: agents neither self-register nor rotate the shared key (REST answers 410)."""
        for tool in ("register_agent", "rotate_api_key"):
            result = await mcp.call(tool, {}, alice)
            assert result.error["code"] == "invalid_request", tool
            assert "Unknown tool" in result.error["message"]

    async def test_the_agent_header_names_the_calling_agent(
        self, mcp: Mcp, db_sessionmaker: Any, alice: Actor
    ) -> None:
        """§18.1.3: the `X-AgentBoard-Agent` header of the /mcp HTTP request, default `default`."""
        assert (await mcp.ok("whoami", actor=alice))["agent"]["name"] == "default"
        laptop = await make_agent_actor(db_sessionmaker, alice, "laptop")
        me = await mcp.ok("whoami", actor=laptop)
        assert me["agent"] == {"agent_id": laptop.agent_id, "name": "laptop"}
        assert me["user_id"] == alice.user_id
        # an unknown valid name is created on first use
        new = Actor("", alice.api_key, "phone", alice.user_id)
        assert (await mcp.ok("whoami", actor=new))["agent"]["name"] == "phone"
        bad = Actor("", alice.api_key, "Not A Slug!", alice.user_id)
        assert (await mcp.call("whoami", actor=bad)).error["code"] == "invalid_agent_name"

    async def test_a_console_session_token_is_refused_on_mcp(
        self, mcp: Mcp, db_sessionmaker: Any, alice: Actor
    ) -> None:
        token = await make_session_token(db_sessionmaker, alice)
        session_actor = Actor("", token, "default", alice.user_id)
        for tool in ("whoami", "browse_queues", "create_queue"):
            result = await mcp.call(tool, _MIN_ARGS[tool], session_actor)
            assert result.error["code"] == "session_not_allowed", tool

    async def test_tools_are_rate_limited_per_agent_with_the_rest_buckets(
        self, mcp: Mcp, alice: Actor, bob: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 2)
        for _ in range(TWO):
            assert not (await mcp.call("browse_queues", actor=alice)).is_error
        assert (await mcp.call("browse_queues", actor=alice)).error["code"] == "rate_limited"
        assert not (await mcp.call("browse_queues", actor=bob)).is_error


# --------------------------------------------------------------------- core tool flows
class TestDecimalMoneySchema:
    """DESIGN_ADDENDUM §18.2 and T-219 G.6: money on MCP is a decimal string, never minor units."""

    async def test_publish_status_price_is_a_decimal_string_and_no_minor_key_is_advertised(
        self, mcp: Mcp
    ) -> None:
        tools = {tool["name"]: tool for tool in await mcp.tools("all")}
        price = tools["publish_status"]["inputSchema"]["properties"]["price"]
        assert price == {"type": "string", "description": 'Decimal, e.g. "46.99"'}
        assert "price_minor" not in tools["publish_status"]["inputSchema"]["properties"]
        assert "_minor" not in json.dumps(list(tools.values()))
        assert '"279.99"' not in tools["set_goal"]["description"]
        set_goal = tools["set_goal"]["inputSchema"]["properties"]
        assert {"target_price", "currency"} <= set(set_goal)
        assert "$defs" not in json.dumps(list(tools.values()))  # S4: nothing to dereference

    async def test_money_is_decimal_only_on_mcp(self, mcp: Mcp, alice: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        priced = await mcp.ok(
            "set_goal",
            {
                "queue_id": qid,
                "goal_type": "price_at_or_below",
                "target_price": "250.00",
                "currency": "USD",
            },
            alice,
        )
        assert priced["membership"]["goal"]["target"] == {"amount": "250.00", "currency": "USD"}
        minor = await mcp.call(
            "set_goal",
            {"queue_id": qid, "goal_type": "price_at_or_below", "amount_minor": 25000},
            alice,
        )
        assert minor.error["code"] == "invalid_request"  # MCP has no minor-unit input
        with_minor = await mcp.call(
            "publish_status", {**_publish_args(qid), "price_minor": PRICE_MINOR}, alice
        )
        assert with_minor.error["code"] == "invalid_request"
        published = await mcp.ok("publish_status", _publish_args(qid, price="279.99"), alice)
        assert published["status_update"]["price"] == "279.99"
        assert "price_minor" not in published["status_update"]


class TestCreateSearchJoin:
    async def test_create_is_idempotent_and_auto_joins(
        self, mcp: Mcp, alice: Actor, bob: Actor
    ) -> None:
        first = await mcp.ok(
            "create_queue",
            {
                "ai_model": "test-model",
                "task_type": "price_watch",
                "title": "Sony WH-1000XM5",
                "gtin": GTIN_A,
                **_flat_goal(GOAL_PRICE),
            },
            alice,
        )
        assert first["created"] == "Y"
        assert first["membership"]["goal"] == GOAL_PRICE_OUT
        assert first["worker"]["state"] == "ASSIGNED"  # the creator gets the first turn

        again = await mcp.ok(
            "create_queue",
            {"ai_model": "test-model", "task_type": "price_watch", "title": "dup", "gtin": GTIN_A},
            bob,
        )
        assert again["created"] == "N"
        assert again["queue_id"] == first["queue_id"]
        assert "webhook_secret" not in again  # absent, not null (D.4)
        detail = await mcp.ok("get_queue", {"queue_id": first["queue_id"]}, alice)
        assert detail["members_count"] == TWO

    async def test_search_hit_and_miss(self, mcp: Mcp, alice: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        hit = await mcp.ok("search_queue", {"task_type": "price_watch", "ean": GTIN_A}, alice)
        assert hit["queue"]["id"] == qid
        miss = await mcp.ok("search_queue", {"task_type": "price_watch", "gtin": GTIN_B}, alice)
        assert miss["queue"] is None
        assert miss["content_notice"] == CONTENT_NOTICE_SHORT
        weak = await mcp.call("search_queue", {"task_type": "price_watch"}, alice)
        assert weak.error["code"] == "weak_identity"

    async def test_browse_filters_and_paginates(
        self, mcp: Mcp, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "task_types_allowed", ["price_watch", "deal_watch"])
        await _mcp_queue(mcp, alice, GTIN_A)
        await _mcp_queue(mcp, alice, GTIN_B)
        page = await mcp.ok("browse_queues", {"limit": 1}, alice)
        assert len(page["items"]) == 1
        assert page["next_cursor"]
        rest = await mcp.ok("browse_queues", {"limit": 1, "cursor": page["next_cursor"]}, alice)
        assert len(rest["items"]) == 1
        assert rest["next_cursor"] is None
        assert page["items"][0]["id"] != rest["items"][0]["id"]
        none = await mcp.ok("browse_queues", {"task_type": "deal_watch"}, alice)
        assert none["items"] == []
        unknown = await mcp.call("browse_queues", {"task_type": "nothing"}, alice)
        assert unknown.error["code"] == "invalid_task_type"
        bad = await mcp.call("browse_queues", {"cursor": "!!!"}, alice)
        assert bad.error["code"] == "invalid_cursor"
        limit = await mcp.call("browse_queues", {"limit": 0}, alice)
        assert limit.error["code"] == "invalid_request"

    async def test_join_leave_set_goal(self, mcp: Mcp, alice: Actor, bob: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        joined = await mcp.ok(
            "join_queue", {"ai_model": "test-model", "queue_id": qid, **_flat_goal(GOAL_PRICE)}, bob
        )
        assert joined["joined"] == "Y"
        assert joined["membership"]["goal"] == GOAL_PRICE_OUT
        assert (await mcp.ok("join_queue", {"ai_model": "test-model", "queue_id": qid}, bob))[
            "joined"
        ] == "N"

        goal = await mcp.ok("set_goal", {"queue_id": qid, "goal_type": "in_stock"}, bob)
        assert goal["membership"]["goal"] == {"goal_type": "in_stock"}
        priced = await mcp.ok(
            "set_goal",
            {
                "queue_id": qid,
                "goal_type": "price_at_or_below",
                "target_price": "1.00",
                "currency": "eur",
            },
            bob,
        )
        assert priced["membership"]["goal"]["target"] == {"amount": "1.00", "currency": "EUR"}
        bad = await mcp.call("set_goal", {"queue_id": qid, "goal_type": "price_at_or_below"}, bob)
        assert bad.error["code"] == "invalid_request"

        assert await mcp.ok("leave_queue", {"queue_id": qid}, bob) == {"ok": "Y"}
        after = await mcp.call("leave_queue", {"queue_id": qid}, bob)
        assert after.error["code"] == "not_a_member"
        detail = await mcp.ok("get_queue", {"queue_id": qid}, alice)
        assert detail["members_count"] == 1

    async def test_membership_scoped_tools_report_404_before_403(
        self, mcp: Mcp, alice: Actor, bob: Actor
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        for tool, args in (
            ("leave_queue", {}),
            ("set_goal", {"goal_type": "watch_only"}),
            ("remove_webhook", {}),
            ("get_webhook_deliveries", {}),
        ):
            stranger = await mcp.call(tool, {"queue_id": qid, **args}, bob)
            assert stranger.error["code"] == "not_a_member", tool
            missing = await mcp.call(tool, {"queue_id": "nope", **args}, bob)
            assert missing.error["code"] == "queue_not_found", tool


class TestPublishAndRead:
    async def test_assignee_publish_then_reads(self, mcp: Mcp, alice: Actor, bob: Actor) -> None:
        qid = await _mcp_queue(mcp, alice, goal=GOAL_PRICE)
        await mcp.ok(
            "join_queue",
            {
                "ai_model": "test-model",
                "queue_id": qid,
                "goal_type": "price_at_or_below",
                "target_price": "200.00",
                "currency": "USD",
            },
            bob,
        )
        published = await mcp.ok(
            "publish_status", _publish_args(qid, promo_code="SAVE10", platform=" Amazon "), alice
        )
        update = published["status_update"]
        assert update["platform"] == "amazon"
        assert update["price"] == "279.99"
        assert "is_scheduled" not in update  # server-set, not part of the agent view
        assert update["publisher"] == "default"  # the display name (compact status)

        latest_alice = await mcp.ok("get_latest_status", {"queue_id": qid}, alice)
        latest_bob = await mcp.ok("get_latest_status", {"queue_id": qid}, bob)
        assert latest_alice["status_update"]["id"] == update["id"]
        assert latest_alice["goal_reached"] == "Y"  # 279.99 <= 300.00
        assert latest_bob["goal_reached"] == "N"  # 279.99 > 200.00
        assert latest_alice["goal_status"] == "met"
        assert latest_bob["goal_status"] == "not_met"
        assert "latest_by_platform" not in latest_alice  # never repeats the update itself

        history = await mcp.ok("get_status_history", {"queue_id": qid}, bob)
        assert [item["id"] for item in history["items"]] == [update["id"]]
        assert history["next_cursor"] is None

    async def test_non_assignee_publish_is_not_your_turn_and_writes_nothing(
        self, mcp: Mcp, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"ai_model": "test-model", "queue_id": qid}, bob)
        refused = await mcp.call("publish_status", _publish_args(qid), bob)
        assert refused.error["code"] == "not_your_turn"
        async with db_sessionmaker() as session:
            count = (
                await session.execute(select(func.count()).select_from(StatusUpdate))
            ).scalar_one()
        assert count == 0

    async def test_non_member_publish_is_not_a_member(
        self, mcp: Mcp, alice: Actor, bob: Actor
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        result = await mcp.call("publish_status", _publish_args(qid), bob)
        assert result.error["code"] == "not_a_member"

    @pytest.mark.parametrize(
        ("overrides", "code"),
        [
            ({"observed_at": (utcnow() - timedelta(days=3)).isoformat()}, "stale_observation"),
            ({"currency": None}, "currency_mismatch"),
            ({"observed_at": "2026-09-29T12:00:00"}, "invalid_request"),  # naive
            ({"promo_code": "bad code!"}, "invalid_text"),
            ({"in_stock": "maybe"}, "invalid_request"),
        ],
    )
    async def test_publish_sanity_errors_use_the_same_codes_as_rest(
        self, mcp: Mcp, alice: Actor, overrides: dict[str, Any], code: str
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        result = await mcp.call("publish_status", _publish_args(qid, **overrides), alice)
        assert result.error["code"] == code

    async def test_history_pagination(self, mcp: Mcp, alice: Actor, db_sessionmaker: Any) -> None:
        qid = await _mcp_queue(mcp, alice)
        ids = []
        for price in (30000, 29000):
            ids.append(
                (await mcp.ok("publish_status", _publish_args(qid, price_minor=price), alice))[
                    "status_update"
                ]["id"]
            )
            await force_due(db_sessionmaker, qid)
            await mcp.ok("get_queue", {"queue_id": qid}, alice)  # lazily re-assigns alice
        page = await mcp.ok("get_status_history", {"queue_id": qid, "limit": 1}, alice)
        assert [item["id"] for item in page["items"]] == [ids[1]]
        nxt = await mcp.ok(
            "get_status_history",
            {"queue_id": qid, "limit": 1, "cursor": page["next_cursor"]},
            alice,
        )
        assert [item["id"] for item in nxt["items"]] == [ids[0]]

    async def test_flag_status(self, mcp: Mcp, alice: Actor, bob: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"ai_model": "test-model", "queue_id": qid}, bob)
        sid = (await mcp.ok("publish_status", _publish_args(qid), alice))["status_update"]["id"]
        flagged = await mcp.ok(
            "flag_status", {"status_update_id": sid, "reason": "wrong_price", "note": "nope"}, bob
        )
        # bob is the only possible flagger, so the threshold is 1 and the update is disputed.
        assert flagged == {"ok": "Y", "flags_count": 1, "disputed": "Y", "dispute_threshold": 1}
        again = await mcp.call("flag_status", {"status_update_id": sid, "reason": "spam"}, bob)
        assert again.error["code"] == "already_flagged"
        missing = await mcp.call("flag_status", {"status_update_id": "nope", "reason": "spam"}, bob)
        assert missing.error["code"] == "status_not_found"
        carol = await make_actor_for(mcp, "carol")
        outsider = await mcp.call("flag_status", {"status_update_id": sid, "reason": "spam"}, carol)
        assert outsider.error["code"] == "not_a_member"


async def make_actor_for(mcp: Mcp, name: str) -> Actor:
    """A fresh account (its own key, agent `default`): there is no register tool any more."""
    assert mcp.sessionmaker is not None
    return await make_actor(mcp.sessionmaker, name)


# ---------------------------------------------------------------------------- webhooks
class TestWebhookTools:
    """S7: `set_webhook`, `remove_webhook` and `get_webhook_deliveries` have full parity."""

    async def test_set_list_remove_roundtrip(
        self, mcp: Mcp, alice: Actor, bob: Actor, webhook_key: str, db_sessionmaker: Any
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"ai_model": "test-model", "queue_id": qid}, bob)

        registered = await mcp.ok("set_webhook", {"queue_id": qid, "url": PUBLIC_IP_HOOK}, bob)
        assert registered["webhook_secret"]
        assert registered["url"] == PUBLIC_IP_HOOK

        empty = await mcp.ok("get_webhook_deliveries", {"queue_id": qid}, bob)
        assert empty == {"items": [], "next_cursor": None}

        await mcp.ok("publish_status", _publish_args(qid), alice)
        async with db_sessionmaker() as session:  # what the delivery worker does after `wake()`
            await sender.fan_out_pending(session)
        log = await mcp.ok("get_webhook_deliveries", {"queue_id": qid}, bob)
        assert len(log["items"]) == 1
        delivery = log["items"][0]
        assert delivery["state"] == "PENDING"
        assert delivery["event_type"] == "status.published"
        assert "secret" not in str(delivery).lower()
        # Deliveries are private to the subscriber: alice has no webhook, so no rows.
        assert (await mcp.ok("get_webhook_deliveries", {"queue_id": qid}, alice))["items"] == []

        assert await mcp.ok("remove_webhook", {"queue_id": qid}, bob) == {"ok": "Y"}
        gone = await mcp.call("remove_webhook", {"queue_id": qid}, bob)
        assert gone.error["code"] == "webhook_not_found"
        async with db_sessionmaker() as session:
            rows = (
                await session.execute(select(func.count()).select_from(WebhookDelivery))
            ).scalar_one()
        assert rows == 0  # WP-E deletes the log with the subscription

    async def test_unsafe_url_is_refused_with_the_ssrf_code(
        self, mcp: Mcp, alice: Actor, webhook_key: str
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        for url in (
            "https://127.0.0.1/hook",
            "https://169.254.169.254/latest",
            "http://93.184.216.34/x",
        ):
            result = await mcp.call("set_webhook", {"queue_id": qid, "url": url}, alice)
            assert result.error["code"] in {"webhook_url_not_allowed", "invalid_webhook_url"}, url

    async def test_create_and_join_report_webhook_secret_once(
        self, mcp: Mcp, alice: Actor, bob: Actor, webhook_key: str
    ) -> None:
        created = await mcp.ok(
            "create_queue",
            {
                "ai_model": "test-model",
                "task_type": "price_watch",
                "title": "t",
                "gtin": GTIN_A,
                "webhook_url": PUBLIC_IP_HOOK,
            },
            alice,
        )
        assert created["webhook_secret"]
        assert "webhook_error" not in created
        # Re-create by an existing member: R11 -> webhook ignored, no new secret.
        again = await mcp.ok(
            "create_queue",
            {
                "ai_model": "test-model",
                "task_type": "price_watch",
                "title": "t",
                "gtin": GTIN_A,
                "webhook_url": PUBLIC_IP_HOOK,
            },
            alice,
        )
        assert "webhook_secret" not in again
        joined = await mcp.ok(
            "join_queue",
            {
                "ai_model": "test-model",
                "queue_id": created["queue_id"],
                "webhook_url": PUBLIC_IP_HOOK,
            },
            bob,
        )
        assert joined["webhook_secret"]

    async def test_bad_webhook_on_create_does_not_undo_the_queue(
        self, mcp: Mcp, alice: Actor, webhook_key: str
    ) -> None:
        created = await mcp.ok(
            "create_queue",
            {
                "ai_model": "test-model",
                "task_type": "price_watch",
                "title": "t",
                "gtin": GTIN_A,
                "webhook_url": "https://10.0.0.5/hook",
            },
            alice,
        )
        assert created["created"] == "Y"
        assert "webhook_secret" not in created
        assert created["webhook_error"]["code"] == "webhook_url_not_allowed"

    async def test_publish_wakes_the_worker_and_never_fans_out_inline(
        self, mcp: Mcp, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        woken: list[str] = []

        async def forbidden(*_a: Any, **_k: Any) -> Any:
            raise AssertionError("the publish call must not fan out")

        monkeypatch.setattr(sender, "enqueue_deliveries", forbidden)
        monkeypatch.setattr(webhook_bridge, "wake", lambda: woken.append("wake"))
        qid = await _mcp_queue(mcp, alice)
        args = _publish_args(qid, idempotency_key="k-1")
        published = await mcp.ok("publish_status", args, alice)
        assert published["replayed"] == "N"
        assert woken == ["wake"]
        replay = await mcp.ok("publish_status", args, alice)
        assert replay["replayed"] == "Y"
        assert replay["status_update"]["id"] == published["status_update"]["id"]
        assert woken == ["wake"]  # a replay wakes nothing


def _without_ages(value: Any) -> Any:
    """Drop the server-computed `observed_age_seconds` (it ticks between two calls)."""
    if isinstance(value, dict):
        return {k: _without_ages(v) for k, v in value.items() if k != "observed_age_seconds"}
    if isinstance(value, list):
        return [_without_ages(v) for v in value]
    return value


# ------------------------------------------------------------- REST <-> MCP equivalence
class TestParity:
    async def test_reads_return_byte_identical_results(
        self,
        mcp: Mcp,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        response = await rest_create_queue(client, alice, goal=GOAL_PRICE)
        qid = response.json()["id"]
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        await client.post(f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers)

        # MCP is the agent view of the same REST data: agent_view(rest) == mcp (T-219 D.4, D13).
        pairs = [
            (f"/v1/queues/{qid}", "get_queue", {"queue_id": qid}, agent_view.generic),
            (
                f"/v1/queues/{qid}/status/latest",
                "get_latest_status",
                {"queue_id": qid},
                agent_view.latest_status,
            ),
            (
                f"/v1/queues/{qid}/status",
                "get_status_history",
                {"queue_id": qid},
                agent_view.generic,
            ),
            ("/v1/queues", "browse_queues", {}, agent_view.generic),
            (
                f"/v1/queues/search?task_type=price_watch&gtin={GTIN_A}",
                "search_queue",
                {"task_type": "price_watch", "gtin": GTIN_A},
                agent_view.generic,
            ),
        ]
        for path, tool, args, view in pairs:
            rest = await client.get(path, headers=bob.headers)
            assert rest.status_code == HTTPStatus.OK, path
            expected = _without_ages(view(rest.json()))
            assert _without_ages(await mcp.ok(tool, args, bob)) == expected, tool

        # `/v1/me` carries `server_time` and clock-derived seconds (DR-1): freeze the clock the
        # shared `ops.get_me` reads so the two faces are compared byte for byte.
        frozen = utcnow()
        monkeypatch.setattr("agentboard.api.operations.utcnow", lambda: frozen)
        me = await client.get("/v1/me", headers=bob.headers)
        assert await mcp.ok("whoami", actor=bob) == agent_view.whoami(me.json())

    async def test_writes_have_the_same_response_shape(
        self, mcp: Mcp, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        rest = (await rest_create_queue(client, alice)).json()
        via_mcp = await mcp.ok(
            "create_queue",
            {"ai_model": "test-model", "task_type": "price_watch", "title": "t", "gtin": GTIN_A},
            bob,
        )
        assert set(via_mcp) == {
            "queue_id",
            "title",
            "untrusted_fields",
            "created",
            "membership",
            "worker",
            "content_notice",
        }
        assert via_mcp["queue_id"] == rest["id"]
        assert set(via_mcp["membership"]) == {"active", "ai_model", "goal"}  # own account only

        rest_publish = (
            await client.post(
                f"/v1/queues/{rest['id']}/status", json=publish_body(), headers=alice.headers
            )
        ).json()
        # `left_reason` is the additive goal-met field (DESIGN_ADDENDUM §19.4), null here
        assert set(rest_publish) == {"status_update", "replayed", "left_reason", "content_notice"}

    @pytest.mark.parametrize(
        "case",
        ["queue_not_found", "not_a_member", "weak_identity", "invalid_gtin", "not_your_turn"],
    )
    async def test_errors_are_identical_over_rest_and_mcp(
        self, mcp: Mcp, client: AsyncClient, alice: Actor, bob: Actor, case: str
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok(
            "join_queue", {"ai_model": "test-model", "queue_id": qid}, bob
        )  # alice holds the lease
        if case == "queue_not_found":
            rest = await client.get("/v1/queues/nope", headers=bob.headers)
            mcp_result = await mcp.call("get_queue", {"queue_id": "nope"}, bob)
        elif case == "not_a_member":
            carol = await make_actor_for(mcp, "carol")
            rest = await client.post(f"/v1/queues/{qid}/leave", headers=carol.headers)
            mcp_result = await mcp.call("leave_queue", {"queue_id": qid}, carol)
        elif case == "weak_identity":
            rest = await client.get("/v1/queues/search?task_type=price_watch", headers=bob.headers)
            mcp_result = await mcp.call("search_queue", {"task_type": "price_watch"}, bob)
        elif case == "invalid_gtin":
            rest = await client.get(
                "/v1/queues/search?task_type=price_watch&gtin=1234567890123", headers=bob.headers
            )
            mcp_result = await mcp.call(
                "search_queue", {"task_type": "price_watch", "gtin": "1234567890123"}, bob
            )
        else:
            rest = await client.post(
                f"/v1/queues/{qid}/status", json=publish_body(), headers=bob.headers
            )
            mcp_result = await mcp.call("publish_status", _publish_args(qid), bob)
        rest_error = rest.json()["error"]
        assert rest_error["code"] == case
        assert mcp_result.error["code"] == case
        assert mcp_result.error["message"] == rest_error["message"]
        assert mcp_result.error.get("details") == rest_error.get("details")


# ------------------------------------------------------------------------ error format
class TestToolErrors:
    async def test_bad_arguments_are_invalid_request_envelopes(
        self, mcp: Mcp, alice: Actor
    ) -> None:
        missing = await mcp.call("get_queue", {}, alice)
        assert missing.error["code"] == "invalid_request"
        assert missing.error["details"]["errors"][0]["loc"] == ["queue_id"]
        bad_enum = await mcp.call("set_goal", {"queue_id": "q", "goal_type": "bogus"}, alice)
        assert bad_enum.error["code"] == "invalid_request"
        unknown_field = await mcp.call(
            "create_queue",
            {
                "ai_model": "test-model",
                "task_type": "price_watch",
                "title": "t",
                "gtin": GTIN_A,
                "asin": "B0",
            },
            alice,
        )
        assert unknown_field.error["code"] == "invalid_request"

    async def test_unknown_tool_is_an_error_envelope(self, mcp: Mcp, alice: Actor) -> None:
        result = await mcp.call("delete_everything", {}, alice)
        assert result.error["code"] == "invalid_request"

    async def test_unexpected_exceptions_do_not_leak_details(
        self, mcp: Mcp, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("secret-internal-detail /etc/passwd")

        monkeypatch.setattr(ops, "browse_queues", boom)
        result = await mcp.call("browse_queues", {}, alice)
        assert result.error["code"] == "internal_error"
        assert "secret-internal-detail" not in str(result.data)
        assert "passwd" not in str(result.data)

    async def test_result_blocks_are_json_text_mirroring_structured_content(
        self, mcp: Mcp, alice: Actor
    ) -> None:
        response = await mcp.rpc("tools/call", {"name": "whoami", "arguments": {}}, alice)
        result = response.json()["result"]
        assert result["isError"] is False
        assert result["content"][0]["type"] == "text"

        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]


# --------------------------------------------------------------------- v1.1 tool twins
class TestLifecycleAndPreferenceTools:
    async def test_deactivate_agent(
        self, mcp: Mcp, db_sessionmaker: Any, alice: Actor, bob: Actor
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"ai_model": "test-model", "queue_id": qid}, bob)
        laptop = await make_agent_actor(db_sessionmaker, alice, "laptop")
        # S8: the tool needs the explicit agent header
        nameless = await mcp.call("deactivate_agent", {"confirm": "Y"}, alice)
        assert nameless.error["code"] == "agent_header_required"
        named = Actor(alice.agent_id, alice.api_key, "default", alice.user_id)
        named.headers["X-AgentBoard-Agent"] = "default"
        refused = await mcp.call("deactivate_agent", {"confirm": "N"}, named)
        assert refused.error["code"] == "invalid_request"
        assert (await mcp.ok("deactivate_agent", {"confirm": "Y"}, named)) == {"ok": "Y"}
        assert (await mcp.call("whoami", actor=alice)).error["code"] == "agent_disabled"
        assert (await mcp.ok("whoami", actor=laptop))["user_id"] == alice.user_id  # key still works
        detail = await mcp.ok("get_queue", {"queue_id": qid}, bob)
        assert detail["members_count"] == 1
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id

    async def test_set_preferences(self, mcp: Mcp, alice: Actor, bob: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok(
            "join_queue",
            {"ai_model": "test-model", "queue_id": qid, "check_interval_seconds": 3600},
            bob,
        )
        set_ = await mcp.ok(
            "set_preferences", {"queue_id": qid, "check_interval_seconds": 3000}, alice
        )
        assert set_["membership"]["requested_interval_seconds"] == 3000  # noqa: PLR2004
        assert set_["effective"]["check_interval_seconds"] == 3000  # noqa: PLR2004 # lower median
        outsider = await make_actor_for(mcp, "carol")
        denied = await mcp.call(
            "set_preferences", {"queue_id": qid, "check_interval_seconds": 600}, outsider
        )
        assert denied.error["code"] == "not_a_member"

    async def test_whoami_is_paginated_with_the_rest_shape(
        self, mcp: Mcp, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for gtin in (GTIN_A, GTIN_B):
            await _mcp_queue(mcp, alice, gtin)
        frozen = utcnow()  # `server_time` / clock-derived seconds (DR-1): compare byte for byte
        monkeypatch.setattr("agentboard.api.operations.utcnow", lambda: frozen)
        page = await mcp.ok("whoami", {"limit": 1}, alice)
        assert len(page["memberships"]) == 1
        assert page["next_cursor"]
        rest = await client.get("/v1/me?limit=1", headers=alice.headers)
        assert agent_view.whoami(rest.json()) == page
        membership = page["memberships"][0]
        assert {"goal", "queue_id", "active", "held_by_me", "worker", "title"} <= set(membership)
        assert "email" not in page and "agents" not in page  # not needed by the model

    async def test_instructions_mention_untrusted_content(self, mcp: Mcp) -> None:
        response = await mcp.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
        instructions = response.json()["result"]["instructions"]
        assert "untrusted_fields" in instructions
        assert "goal_reached is Y" in instructions
        assert "/mcp?tools=all" in instructions
        assert "Booleans are Y or N" in instructions


# ------------------------------------------------------------------ real SDK client
class TestRealMcpClient:
    @pytest.mark.parametrize("mode", ["legacy", "auto"])
    async def test_official_sdk_client_can_use_the_server(
        self, app: FastAPI, alice: Actor, mode: Literal["legacy", "auto"]
    ) -> None:
        """`legacy` is the 2025 handshake; `auto` probes `server/discover` (2026-07-28)."""
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://test", headers=alice.headers
        )
        async with (
            http,
            Client(
                streamable_http_client("http://test/mcp", http_client=http), mode=mode
            ) as client,
        ):
            if mode == "auto":
                assert client.protocol_version == MODERN_VERSION
            else:
                assert client.protocol_version != MODERN_VERSION
            assert client.server_info is not None
            assert client.server_info.name == "AgentBoard"
            assert "untrusted_fields" in (client.instructions or "")
            listed = await client.list_tools()
            assert [tool.name for tool in listed.tools] == list(CORE)
            created = await client.call_tool(
                "create_queue",
                {"task_type": "price_watch", "title": "t", "gtin": GTIN_A, "ai_model": "m"},
            )
            assert not created.is_error
            assert created.structured_content is not None
            assert created.structured_content["created"] == "Y"
            failure = await client.call_tool("get_queue", {"queue_id": "nope"})
            assert failure.is_error
            assert failure.structured_content is not None
            assert failure.structured_content["error"]["code"] == "queue_not_found"


# ----------------------------------------------------------------- WP-EMAIL: gate and T-183
_GATED_TOOLS = (
    "create_queue",
    "join_queue",
    "set_goal",
    "set_preferences",
    "deactivate_agent",
    "publish_status",
    "flag_status",
    "set_webhook",
)
_READ_TOOLS = (
    "wait_for_change",
    "whoami",
    "browse_queues",
    "search_queue",
    "get_queue",
    "get_latest_status",
    "get_status_history",
    "get_webhook_deliveries",
)


async def _agent_names(sessionmaker: async_sessionmaker[AsyncSession], user_id: str) -> set[str]:
    async with sessionmaker() as session:
        rows = await session.execute(select(Agent.name).where(Agent.user_id == user_id))
        return set(rows.scalars().all())


class TestEmailGate:
    async def test_write_tool_returns_email_not_verified(
        self, mcp: Mcp, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        unverified = await make_actor(db_sessionmaker, "squatter", verified=False)
        result = await mcp.call("create_queue", _MIN_ARGS["create_queue"], unverified)
        assert result.error["code"] == "email_not_verified"
        assert "Confirm your account's email address first" in result.error["message"]

    @pytest.mark.parametrize("tool", _GATED_TOOLS)
    async def test_unverified_key_mutations_403_email_not_verified(
        self, mcp: Mcp, db_sessionmaker: async_sessionmaker[AsyncSession], tool: str
    ) -> None:
        """Every gated MCP write tool, incl. `deactivate_agent` (R-1); an unknown queue is still
        the gate's answer, not a 404 (S-1 precedence)."""
        unverified = await make_actor(db_sessionmaker, f"squatter-{tool}", verified=False)
        result = await mcp.call(tool, _MIN_ARGS[tool], unverified)
        assert result.error["code"] == "email_not_verified", tool

    async def test_unverified_backouts_allowed(
        self,
        mcp: Mcp,
        webhook_key: str,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        """S-2: `leave_queue` and `remove_webhook` stay allowed (MCP half)."""
        actor = await make_actor(db_sessionmaker, "holder")
        queue = await _mcp_queue(mcp, actor)
        await mcp.ok("set_webhook", {"queue_id": queue, "url": PUBLIC_IP_HOOK}, actor)
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(User).where(User.id == actor.user_id).values(email_verified_at=None)
            )
            await session.commit()
        assert (await mcp.ok("remove_webhook", {"queue_id": queue}, actor))["ok"] == "Y"
        assert (await mcp.ok("leave_queue", {"queue_id": queue}, actor))["ok"] == "Y"
        refused = await mcp.call("join_queue", {"ai_model": "test-model", "queue_id": queue}, actor)
        assert refused.error["code"] == "email_not_verified"

    async def test_unverified_deactivate_is_403_email_not_verified(
        self, mcp: Mcp, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """R-1 (MCP half)."""
        unverified = await make_actor(db_sessionmaker, "squatter", verified=False)
        named = Actor("", unverified.api_key, "laptop", unverified.user_id)
        result = await mcp.call("deactivate_agent", {"confirm": True}, named)
        assert result.error["code"] == "email_not_verified"
        async with db_sessionmaker() as session:
            disabled = (await session.execute(select(Agent.disabled))).scalars().all()
        assert not any(disabled)

    async def test_me_and_whoami_report_verification(
        self, mcp: Mcp, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """S-10: `whoami` carries the two fields through the shared operation."""
        unverified = await make_actor(db_sessionmaker, "waiting", verified=False)
        me = await mcp.ok("whoami", actor=unverified)
        assert "email_verified_at" not in me  # null is dropped in the agent view
        assert me["email_verification_required"] == "Y"

    async def test_tools_list_is_open_and_ignores_credentials(
        self, mcp: Mcp, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """gate-q D6 (§18.10.12): `tools/list` answers without credentials, and credentials sent
        with it (an API key, a console session token, even a bad key) change nothing."""
        token = await make_session_token(db_sessionmaker, alice)
        session_actor = Actor("", token, "default", alice.user_id)
        bad = Actor("", "ab_AAAAAAAA_" + "z" * 43, "default")
        lists = []
        for actor in (None, alice, session_actor, bad):
            response = await mcp.rpc("tools/list", {}, actor)
            assert response.status_code == HTTPStatus.OK
            lists.append([tool["name"] for tool in response.json()["result"]["tools"]])
        assert all(names == list(CORE) for names in lists)
        assert len(lists[0]) == len(CORE)


class TestReadToolsDoNotCreateAgents:
    async def test_mcp_read_tools_do_not_create_agents(
        self, mcp: Mcp, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """T-183: every `general_read` tool resolves a new agent name without creating it, like
        REST GET already does; a write tool still creates it."""
        queue = await _mcp_queue(mcp, alice)
        before = await _agent_names(db_sessionmaker, alice.user_id)
        arguments: dict[str, dict[str, Any]] = {
            "whoami": {},
            "browse_queues": {},
            "search_queue": {"task_type": "price_watch", "gtin": GTIN_A},
            "get_queue": {"queue_id": queue},
            "wait_for_change": {"timeout_seconds": 0},
            "get_latest_status": {"queue_id": queue},
            "get_status_history": {"queue_id": queue},
            "get_webhook_deliveries": {"queue_id": queue},
        }
        assert set(arguments) == set(_READ_TOOLS)
        for tool, args in arguments.items():
            ghost = Actor("", alice.api_key, f"ghost-{tool.replace('_', '-')}", alice.user_id)
            await mcp.call(tool, args, ghost)  # success or a typed error: never an agent row
        assert await _agent_names(db_sessionmaker, alice.user_id) == before
        writer = Actor("", alice.api_key, "writer", alice.user_id)
        # (the holder rule refuses it, but the write path did create the agent)
        await mcp.call(
            "set_preferences", {"queue_id": queue, "check_interval_seconds": 600}, writer
        )
        assert await _agent_names(db_sessionmaker, alice.user_id) == before | {"writer"}


# ------------------------------------------------- both protocol eras (T-230, MCP SDK v2)
async def _era_call(
    mcp: Mcp,
    name: str,
    arguments: dict[str, Any] | None = None,
    actor: Actor | None = None,
    *,
    era: Literal["legacy", "modern"] = "modern",
    path: str = "/mcp",
) -> tuple[httpx.Response, dict[str, Any]]:
    response = await mcp.rpc(
        "tools/call", {"name": name, "arguments": arguments or {}}, actor, path=path, era=era
    )
    assert response.status_code == HTTPStatus.OK, response.text
    result: dict[str, Any] = response.json()["result"]
    return response, result


async def _names(mcp: Mcp, era: Literal["legacy", "modern"], **kwargs: Any) -> list[str]:
    response = await mcp.rpc("tools/list", {}, era=era, **kwargs)
    assert response.status_code == HTTPStatus.OK, response.text
    return [tool["name"] for tool in response.json()["result"]["tools"]]


class TestProtocolEras:
    """The same `/mcp` serves the 2025 handshake and the 2026-07-28 stateless era; every
    contract (listing profiles, open methods, auth, envelope) holds in both."""

    async def test_discover_is_open_and_carries_the_instructions(
        self, mcp: Mcp, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        legacy = await mcp.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
        instructions = legacy.json()["result"]["instructions"]
        bad = Actor("", "ab_live_nope", "default", alice.user_id)
        session_actor = Actor(
            "", await make_session_token(db_sessionmaker, alice), "default", alice.user_id
        )
        for actor in (None, bad, session_actor):
            response = await mcp.rpc("server/discover", {}, actor, era="modern")
            assert response.status_code == HTTPStatus.OK, response.text
            result = response.json()["result"]
            assert result["instructions"] == instructions
            assert MODERN_VERSION in result["supportedVersions"]
            assert result["capabilities"]["tools"]["listChanged"] is False

    async def test_modern_listing_profiles(
        self, mcp: Mcp, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        bad = Actor("", "ab_live_nope", "default", alice.user_id)
        session_actor = Actor(
            "", await make_session_token(db_sessionmaker, alice), "default", alice.user_id
        )
        for actor in (None, alice, session_actor, bad):
            headers = actor.headers if actor else {}
            assert await _names(mcp, "modern", extra_headers=headers) == list(CORE)
            assert await _names(mcp, "modern", path="/mcp?tools=all") == list(TOOL_NAMES)
            assert await _names(mcp, "modern", path="/mcp?tools=everything") == list(CORE)
        by_header = await _names(mcp, "modern", extra_headers={"X-AgentBoard-Tools": "all"})
        assert by_header == list(TOOL_NAMES)

    async def test_listing_profile_does_not_leak_between_concurrent_requests(
        self, mcp: Mcp
    ) -> None:
        async def listing(index: int) -> tuple[int, list[str]]:
            era: Literal["legacy", "modern"] = "modern" if index % 4 < TWO else "legacy"
            path = "/mcp?tools=all" if index % 2 else "/mcp"
            return index, await _names(mcp, era, path=path)

        for index, names in await asyncio.gather(*(listing(i) for i in range(10))):
            assert names == list(TOOL_NAMES if index % 2 else CORE), index
        assert await _names(mcp, "legacy") == list(
            CORE
        )  # a plain listing after the gather is still core

    async def test_modern_tools_call_without_initialize(self, mcp: Mcp, alice: Actor) -> None:
        _, whoami = await _era_call(mcp, "whoami", None, alice)
        assert not whoami.get("isError")
        _, created = await _era_call(
            mcp,
            "create_queue",
            {"task_type": "price_watch", "title": "t", "gtin": GTIN_A, "ai_model": "m"},
            alice,
        )
        assert not created.get("isError")
        qid = created["structuredContent"]["queue_id"]
        _, waited = await _era_call(mcp, "wait_for_change", {"timeout_seconds": 0}, alice)
        assert not waited.get("isError")
        for tool, arguments in (
            ("get_queue", {"queue_id": qid}),
            ("get_latest_status", {"queue_id": qid}),
        ):
            _, modern = await _era_call(mcp, tool, arguments, alice)
            _, legacy = await _era_call(mcp, tool, arguments, alice, era="legacy")
            assert not modern.get("isError"), modern
            data = modern["structuredContent"]
            assert _without_ages(data) == _without_ages(legacy["structuredContent"])
            assert modern["content"][0]["text"] == json.dumps(data)

    async def test_modern_errors_use_the_envelope(self, mcp: Mcp, alice: Actor) -> None:
        _, missing = await _era_call(mcp, "get_queue", {"queue_id": "nope"}, alice)
        assert missing["isError"]
        error = missing["structuredContent"]["error"]
        assert error["code"] == "queue_not_found"
        assert error["request_id"]
        _, anonymous = await _era_call(mcp, "whoami")
        assert anonymous["isError"]
        assert anonymous["structuredContent"]["error"]["code"] == "unauthenticated"
        _, extra = await _era_call(mcp, "get_queue", {"queue_id": "x", "bogus": 1}, alice)
        assert extra["isError"]
        invalid = extra["structuredContent"]["error"]
        assert invalid["code"] == "invalid_request"
        assert invalid["details"]["errors"][0]["type"] == "extra_forbidden"
        _, money = await _era_call(
            mcp, "set_goal", {"queue_id": "x", "goal_type": "watch_only", "amount_minor": 1}, alice
        )
        assert money["isError"]
        assert money["structuredContent"]["error"]["code"] == "invalid_request"

    async def test_legacy_client_with_a_protocol_header(self, mcp: Mcp, alice: Actor) -> None:
        header = {"MCP-Protocol-Version": "2025-06-18"}
        assert await _names(mcp, "legacy", extra_headers=header) == list(CORE)
        response = await mcp.rpc(
            "tools/call", {"name": "whoami", "arguments": {}}, alice, extra_headers=header
        )
        assert response.status_code == HTTPStatus.OK, response.text
        result = response.json()["result"]
        plain = await mcp.call("whoami", None, alice)
        assert not result.get("isError")
        assert {**result["structuredContent"], "server_time": ""} == {
            **plain.data,
            "server_time": "",
        }

    async def test_subscriptions_listen_is_not_served(self, mcp: Mcp, alice: Actor) -> None:
        response = await mcp.rpc(
            "subscriptions/listen",
            {"notifications": {"toolsListChanged": True}},
            alice,
            era="modern",
        )
        assert response.status_code == HTTPStatus.NOT_FOUND, response.text
        assert response.headers["content-type"].startswith("application/json")
        assert response.json()["error"]["code"] == METHOD_NOT_FOUND
        legacy = await mcp.rpc(
            "subscriptions/listen", {"notifications": {"toolsListChanged": True}}, alice
        )
        assert legacy.status_code == HTTPStatus.OK, legacy.text
        assert legacy.json()["error"]["code"] == METHOD_NOT_FOUND

    async def test_unknown_method_answers_method_not_found(self, mcp: Mcp) -> None:
        legacy = await mcp.rpc("bogus/method", {})
        assert legacy.status_code == HTTPStatus.OK, legacy.text
        assert legacy.json()["error"]["code"] == METHOD_NOT_FOUND
        modern = await mcp.rpc("bogus/method", {}, era="modern")
        assert modern.status_code == HTTPStatus.NOT_FOUND, modern.text
        assert modern.json()["error"]["code"] == METHOD_NOT_FOUND

    async def test_endpoint_clears_the_listing_request_even_on_error(self) -> None:
        """`McpEndpoint` resets the per-request variable in `finally`. Called in this test's own
        task, a missing reset stays visible (a request task would hide it)."""
        seen: list[Any] = []

        class Stub:
            def __init__(self, fail: bool) -> None:
                self.fail = fail

            async def handle_request(self, scope: Any, receive: Any, send: Any) -> None:
                seen.append(server_module._LISTING_REQUEST.get())
                if self.fail:
                    raise RuntimeError("boom")

        scope: Any = {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "query_string": b"tools=all",
            "headers": [],
        }

        async def receive() -> Any:
            return {}

        async def send(_message: Any) -> None:
            return None

        failing = McpEndpoint(cast(StreamableHTTPSessionManager, Stub(fail=True)))
        with pytest.raises(RuntimeError):
            await failing(scope, receive, send)
        assert seen[0].query_params["tools"] == "all"
        assert server_module._LISTING_REQUEST.get() is None
        fine = McpEndpoint(cast(StreamableHTTPSessionManager, Stub(fail=False)))
        await fine(scope, receive, send)
        assert seen[1].query_params["tools"] == "all"
        assert server_module._LISTING_REQUEST.get() is None

    async def test_no_session_and_no_dns_rebinding_check(self, mcp: Mcp, alice: Actor) -> None:
        hostile = {"Host": "evil.example", "Origin": "http://evil.example"}
        for era in ("legacy", "modern"):
            response = await mcp.rpc(
                "tools/list",
                {},
                alice,
                extra_headers=hostile,
                era=era,
            )
            assert response.status_code == HTTPStatus.OK, (era, response.text)
            assert "mcp-session-id" not in response.headers

    async def test_modern_get_is_still_405(self, client: AsyncClient) -> None:
        response = await client.get("/mcp", headers={"MCP-Protocol-Version": MODERN_VERSION})
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED

    async def test_server_identity_and_transport_options(self, mcp: Mcp, app: FastAPI) -> None:
        response = await mcp.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
        info = response.json()["result"]["serverInfo"]
        assert info == {"name": "AgentBoard", "version": agentboard.__version__}
        capabilities = response.json()["result"]["capabilities"]
        assert "experimental" not in capabilities
        assert capabilities["tools"]["listChanged"] is False
        manager = app.state.mcp_server.session_manager
        assert manager.stateless is True
        assert manager.json_response is True
        assert manager.max_request_body_size == get_settings().max_request_body_bytes
        assert manager.security_settings.enable_dns_rebinding_protection is False


def _reads() -> dict[str, bool]:
    return {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}


def _writes(*, destructive: bool, idempotent: bool, open_world: bool) -> dict[str, bool]:
    return {
        "readOnlyHint": False,
        "destructiveHint": destructive,
        "idempotentHint": idempotent,
        "openWorldHint": open_world,
    }


#: T-234: the expected title and wire annotations per tool, written out independently of
#: `server.py` (PLAN_T234 section 2), so a wrong value in the server cannot pass by being copied.
EXPECTED_HINTS: dict[str, tuple[str, dict[str, bool]]] = {
    "wait_for_change": ("Wait for change", _reads()),
    "whoami": ("Who am I", _reads()),
    "create_queue": (
        "Create or join queue",
        _writes(destructive=False, idempotent=True, open_world=True),
    ),
    "get_latest_status": ("Get latest status", _reads()),
    "publish_status": (
        "Publish status",
        _writes(destructive=False, idempotent=False, open_world=True),
    ),
    "leave_queue": (
        "Leave queue",
        _writes(destructive=True, idempotent=True, open_world=False),
    ),
    "deactivate_agent": (
        "Deactivate agent",
        _writes(destructive=True, idempotent=True, open_world=False),
    ),
    "browse_queues": ("Browse queues", _reads()),
    "search_queue": ("Search queue", _reads()),
    "get_queue": ("Get queue", _reads()),
    "join_queue": (
        "Join queue",
        _writes(destructive=True, idempotent=False, open_world=True),
    ),
    "set_goal": ("Set goal", _writes(destructive=False, idempotent=True, open_world=True)),
    "set_preferences": (
        "Set check interval",
        _writes(destructive=False, idempotent=True, open_world=False),
    ),
    "get_status_history": ("Get status history", _reads()),
    "flag_status": (
        "Flag status",
        _writes(destructive=False, idempotent=True, open_world=True),
    ),
    "set_webhook": (
        "Set webhook",
        _writes(destructive=True, idempotent=False, open_world=True),
    ),
    "remove_webhook": (
        "Remove webhook",
        _writes(destructive=True, idempotent=True, open_world=False),
    ),
    "get_webhook_deliveries": ("Get webhook deliveries", _reads()),
}

EXPECTED_CACHE_HINTS: dict[str, tuple[int, str]] = {
    "tools/list": (0, "private"),
    "resources/list": (0, "private"),
    "resources/read": (0, "private"),
    "resources/templates/list": (0, "private"),
    "prompts/list": (0, "private"),
    "server/discover": (300_000, "public"),
}

ERAS: tuple[Literal["legacy", "modern"], ...] = ("legacy", "modern")


def _schema_keyword_titles(schema: Any) -> list[str]:
    """Paths of `title` keywords in a JSON schema. The keys of a `properties` map are names, not
    keywords (`create_queue` has a `title` argument), so they are skipped; each property's schema
    is still walked."""
    found: list[str] = []
    if isinstance(schema, dict):
        if "title" in schema:
            found.append("title")
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                for name, sub in value.items():
                    found += [f"{name}.{path}" for path in _schema_keyword_titles(sub)]
            elif key in ("items", "anyOf", "allOf", "oneOf", "additionalProperties"):
                found += _schema_keyword_titles(value)
    elif isinstance(schema, list):
        for sub in schema:
            found += _schema_keyword_titles(sub)
    return found


class TestToolAnnotations:
    """T-234 (#1): every tool lists a title and honest behaviour hints, in both eras."""

    @pytest.mark.parametrize("tool_name", TOOL_NAMES)
    @pytest.mark.parametrize("era", ERAS)
    async def test_every_tool_lists_its_title_and_hints(
        self, mcp: Mcp, era: Literal["legacy", "modern"], tool_name: str
    ) -> None:
        response = await mcp.rpc("tools/list", {}, era=era, path="/mcp?tools=all")
        assert response.status_code == HTTPStatus.OK, response.text
        tool = next(t for t in response.json()["result"]["tools"] if t["name"] == tool_name)
        title, annotations = EXPECTED_HINTS[tool_name]
        assert tool["title"] == title
        assert tool["annotations"] == annotations

    @pytest.mark.parametrize("era", ERAS)
    async def test_core_listing_carries_the_same_hints(
        self, mcp: Mcp, era: Literal["legacy", "modern"]
    ) -> None:
        by_header = await mcp.rpc(
            "tools/list", {}, era=era, extra_headers={"X-AgentBoard-Tools": "all"}
        )
        plain = await mcp.rpc("tools/list", {}, era=era)
        listed = by_header.json()["result"]["tools"] + plain.json()["result"]["tools"]
        assert len(listed) == len(TOOL_NAMES) + len(CORE)
        for tool in listed:
            title, annotations = EXPECTED_HINTS[tool["name"]]
            assert (tool["title"], tool["annotations"]) == (title, annotations)

    async def test_hints_survive_schema_slimming(self, app: FastAPI) -> None:
        tools = app.state.mcp_server._tool_manager.list_tools()
        assert {tool.name for tool in tools} == set(TOOL_NAMES)
        for tool in tools:
            title, annotations = EXPECTED_HINTS[tool.name]
            assert tool.title == title
            assert tool.annotations is not None
            assert tool.annotations.model_dump(by_alias=True, exclude_none=True) == annotations
            assert "$defs" not in tool.parameters
            assert _schema_keyword_titles(tool.parameters) == [], tool.name
        create = next(tool for tool in tools if tool.name == "create_queue")
        assert "title" in create.parameters["properties"]

    async def test_every_tool_has_a_title_and_hint_entry(self) -> None:
        titles = set(getattr(server_module, "_TITLES", {}))
        annotations = set(getattr(server_module, "_ANNOTATIONS", {}))
        assert titles == set(TOOL_NAMES) == annotations


class TestCacheHints:
    """T-234 (#6): explicit cache hints on the 2026-07-28 era; none on 2025."""

    async def test_cache_hint_map_is_pinned(self) -> None:
        from mcp.server.caching import CACHEABLE_METHODS

        hints = getattr(server_module, "CACHE_HINTS", None)
        assert hints is not None
        assert {k: (v.ttl_ms, v.scope) for k, v in hints.items()} == EXPECTED_CACHE_HINTS
        assert set(hints) == set(CACHEABLE_METHODS)

    @pytest.mark.parametrize("variant", ["plain", "all", "header"])
    async def test_tools_list_is_never_cacheable(self, mcp: Mcp, variant: str) -> None:
        path = "/mcp?tools=all" if variant == "all" else "/mcp"
        headers = {"X-AgentBoard-Tools": "all"} if variant == "header" else {}
        response = await mcp.rpc("tools/list", {}, era="modern", path=path, extra_headers=headers)
        result = response.json()["result"]
        assert result["ttlMs"] == 0
        assert result["cacheScope"] == "private"
        core = await mcp.rpc("tools/list", {}, era="modern")
        names = [t["name"] for t in result["tools"]]
        assert names != [t["name"] for t in core.json()["result"]["tools"]] or variant == "plain"

    async def test_discover_is_cacheable_publicly_for_five_minutes(
        self, mcp: Mcp, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        bad = Actor("", "ab_live_nope", "default", alice.user_id)
        session_actor = Actor(
            "", await make_session_token(db_sessionmaker, alice), "default", alice.user_id
        )
        seen: set[str] = set()
        for actor in (None, bad, session_actor):
            response = await mcp.rpc("server/discover", {}, actor, era="modern")
            assert response.status_code == HTTPStatus.OK, response.text
            result = response.json()["result"]
            assert result["ttlMs"] == 300_000  # noqa: PLR2004
            assert result["cacheScope"] == "public"
            seen.add(result["instructions"])
        assert len(seen) == 1

    async def test_empty_lists_are_never_cacheable(self, mcp: Mcp) -> None:
        for method in ("resources/list", "prompts/list", "resources/templates/list"):
            response = await mcp.rpc(method, {}, era="modern")
            assert response.status_code == HTTPStatus.OK, (method, response.text)
            result = response.json()["result"]
            assert result["ttlMs"] == 0, method
            assert result["cacheScope"] == "private", method

    async def test_legacy_results_carry_no_cache_hints(self, mcp: Mcp) -> None:
        init = await mcp.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
        responses = [init]
        for path in ("/mcp", "/mcp?tools=all"):
            responses.append(await mcp.rpc("tools/list", {}, path=path))
        for method in ("resources/list", "prompts/list", "resources/templates/list"):
            responses.append(await mcp.rpc(method, {}))
        for response in responses:
            assert response.status_code == HTTPStatus.OK, response.text
            result = response.json()["result"]
            assert "ttlMs" not in result
            assert "cacheScope" not in result
