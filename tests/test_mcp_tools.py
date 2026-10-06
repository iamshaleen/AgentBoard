"""MCP tool tests (PLAN WP-D): every tool of ARCHITECTURE §13 over streamable HTTP at
`/mcp`, auth per call, REST<->MCP parity (tool set, results and errors), incl. the S7
webhook tools `remove_webhook` and `get_webhook_deliveries`.

Tool calls are raw JSON-RPC over `httpx.ASGITransport` (the server is stateless, so every
POST is self-contained); one test drives the real `mcp` SDK client end to end. The MCP
session manager is entered explicitly because ASGI transports do not run lifespans.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import timedelta
from http import HTTPStatus
from typing import Any, ClassVar

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api import operations as ops
from agentboard.api import webhook_bridge
from agentboard.api.schemas import CONTENT_NOTICE
from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.mcp_server import TOOL_NAMES
from agentboard.models import Agent, StatusUpdate, User, WebhookDelivery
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
    "target": {"amount": "300.00", "amount_minor": 30000, "currency": "USD"},
}
TWO = 2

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
        self, method: str, params: dict[str, Any], actor: Actor | None = None
    ) -> httpx.Response:
        headers = dict(self.HEADERS)
        if actor is not None:
            headers.update(actor.headers)
        payload = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        return await self.client.post("/mcp", json=payload, headers=headers)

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
    args = {**publish_body(), "queue_id": queue_id}
    args.update(overrides)
    return args


async def _mcp_queue(mcp: Mcp, actor: Actor, gtin: str = GTIN_A, **extra: Any) -> str:
    data = await mcp.ok(
        "create_queue",
        {
            "task_type": "price_watch",
            "title": "Sony WH-1000XM5",
            "identifiers": {"gtin": gtin},
            **extra,
        },
        actor,
    )
    return str(data["id"])


# ---------------------------------------------------------------------- tool inventory
class TestToolInventory:
    async def test_tools_list_matches_the_spec_exactly(self, mcp: Mcp) -> None:
        response = await mcp.rpc("tools/list", {})
        assert response.status_code == HTTPStatus.OK
        tools = response.json()["result"]["tools"]
        assert [tool["name"] for tool in tools] == list(TOOL_NAMES)
        assert len(TOOL_NAMES) == 17  # noqa: PLR2004  # §18.1.8: 19 minus register / rotate
        assert set(TOOL_NAMES) == {
            "whoami", "deactivate_agent", "browse_queues",
            "search_queue", "create_queue", "get_queue", "join_queue", "leave_queue",
            "set_goal", "set_preferences", "get_latest_status", "get_status_history",
            "publish_status", "flag_status", "set_webhook", "remove_webhook",
            "get_webhook_deliveries",
        }  # fmt: skip
        assert "register_agent" not in TOOL_NAMES
        assert "rotate_api_key" not in TOOL_NAMES
        for tool in tools:
            assert tool["description"]
            assert tool["inputSchema"]["type"] == "object"

    async def test_publish_schema_has_no_is_scheduled_and_requires_the_basics(
        self, mcp: Mcp
    ) -> None:
        tools = (await mcp.rpc("tools/list", {})).json()["result"]["tools"]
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
    "create_queue": {"task_type": "price_watch", "title": "t", "identifiers": {"gtin": GTIN_A}},
    "get_queue": {"queue_id": "q"},
    "join_queue": {"queue_id": "q"},
    "leave_queue": {"queue_id": "q"},
    "set_goal": {"queue_id": "q", "goal_type": "watch_only"},
    "set_preferences": {"queue_id": "q", "check_interval_seconds": 600},
    "deactivate_agent": {"confirm": True},
    "get_latest_status": {"queue_id": "q"},
    "get_status_history": {"queue_id": "q"},
    "publish_status": {
        "queue_id": "q",
        "platform": "amazon",
        "in_stock": False,
        "observed_at": "2026-09-29T12:00:00Z",
    },  # fmt: skip
    "flag_status": {"status_update_id": "s", "reason": "spam"},
    "set_webhook": {"queue_id": "q", "url": PUBLIC_IP_HOOK},
    "remove_webhook": {"queue_id": "q"},
    "get_webhook_deliveries": {"queue_id": "q"},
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
        assert {a["name"] for a in me["agents"]} == {"default", "laptop"}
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
    """DESIGN_ADDENDUM §18.2: the tool schemas expose the decimal forms."""

    async def test_publish_status_has_a_price_argument_and_set_goal_documents_amount(
        self, mcp: Mcp
    ) -> None:
        tools = {
            tool["name"]: tool
            for tool in (await mcp.rpc("tools/list", {})).json()["result"]["tools"]
        }
        publish = tools["publish_status"]
        assert "price" in publish["inputSchema"]["properties"]
        assert "price_minor" in publish["inputSchema"]["properties"]
        assert '"279.99"' in publish["description"]
        set_goal = tools["set_goal"]
        assert '"amount": "250.00"' in set_goal["description"]
        money = set_goal["inputSchema"]["$defs"]["MoneyIn"]
        assert {"amount", "amount_minor", "currency"} == set(money["properties"])
        assert money["required"] == ["currency"]

    async def test_legacy_forms_still_work_and_both_forms_are_refused(
        self, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        legacy = await mcp.ok(
            "set_goal",
            {
                "queue_id": qid,
                "goal_type": "price_at_or_below",
                "target": {"amount_minor": 25000, "currency": "USD"},
            },
            alice,
        )
        assert legacy["membership"]["goal"]["target"]["amount"] == "250.00"
        both = await mcp.call(
            "set_goal",
            {
                "queue_id": qid,
                "goal_type": "price_at_or_below",
                "target": {"amount": "250.00", "amount_minor": 25000, "currency": "USD"},
            },
            alice,
        )
        assert both.error["code"] == "invalid_amount"
        assert both.error["details"] == {"field": "target", "reason": "amount_xor_amount_minor"}
        published = await mcp.ok(
            "publish_status",
            _publish_args(qid, price="279.99", price_minor=None),
            alice,
        )
        assert published["status_update"]["price"] == "279.99"
        assert published["status_update"]["price_minor"] == PRICE_MINOR


class TestCreateSearchJoin:
    async def test_create_is_idempotent_and_auto_joins(
        self, mcp: Mcp, alice: Actor, bob: Actor
    ) -> None:
        first = await mcp.ok(
            "create_queue",
            {
                "task_type": "price_watch",
                "title": "Sony WH-1000XM5",
                "identifiers": {"gtin": GTIN_A},
                "goal": GOAL_PRICE,
            },
            alice,
        )
        assert first["created"] is True
        assert first["membership_created"] is True
        assert first["members_count"] == 1
        assert first["membership"]["goal"] == GOAL_PRICE_OUT
        assert first["worker"]["current_assignee_agent_id"] == alice.agent_id

        again = await mcp.ok(
            "create_queue",
            {"task_type": "price_watch", "title": "dup", "identifiers": {"gtin": GTIN_A}},
            bob,
        )
        assert again["created"] is False
        assert again["id"] == first["id"]
        assert again["membership_created"] is True
        assert again["members_count"] == TWO

    async def test_search_hit_and_miss(self, mcp: Mcp, alice: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        hit = await mcp.ok("search_queue", {"task_type": "price_watch", "ean": GTIN_A}, alice)
        assert hit["queue"]["id"] == qid
        miss = await mcp.ok("search_queue", {"task_type": "price_watch", "gtin": GTIN_B}, alice)
        assert miss["queue"] is None
        assert miss["content_notice"] == CONTENT_NOTICE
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
        joined = await mcp.ok("join_queue", {"queue_id": qid, "goal": GOAL_PRICE}, bob)
        assert joined["joined"] is True
        assert joined["membership"]["goal"] == GOAL_PRICE_OUT
        assert (await mcp.ok("join_queue", {"queue_id": qid}, bob))["joined"] is False

        goal = await mcp.ok("set_goal", {"queue_id": qid, "goal_type": "in_stock"}, bob)
        assert goal["membership"]["goal"] == {"goal_type": "in_stock", "target": None}
        priced = await mcp.ok(
            "set_goal",
            {
                "queue_id": qid,
                "goal_type": "price_at_or_below",
                "target": {"amount_minor": 100, "currency": "eur"},
            },
            bob,
        )
        assert priced["membership"]["goal"]["target"] == {
            "amount": "1.00",
            "amount_minor": 100,
            "currency": "EUR",
        }
        bad = await mcp.call("set_goal", {"queue_id": qid, "goal_type": "price_at_or_below"}, bob)
        assert bad.error["code"] == "invalid_request"

        assert await mcp.ok("leave_queue", {"queue_id": qid}, bob) == {"ok": True}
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
                "queue_id": qid,
                "goal": {
                    "goal_type": "price_at_or_below",
                    "target": {"amount_minor": 20000, "currency": "USD"},
                },
            },
            bob,
        )
        published = await mcp.ok(
            "publish_status", _publish_args(qid, promo_code="SAVE10", platform=" Amazon "), alice
        )
        update = published["status_update"]
        assert update["platform"] == "amazon"
        assert update["price_minor"] == PRICE_MINOR
        assert update["is_scheduled"] is True
        assert update["publisher"]["agent_id"] == alice.agent_id

        latest_alice = await mcp.ok("get_latest_status", {"queue_id": qid}, alice)
        latest_bob = await mcp.ok("get_latest_status", {"queue_id": qid}, bob)
        assert latest_alice["status_update"]["id"] == update["id"]
        assert latest_alice["goal_reached"] is True  # 279.99 <= 300.00
        assert latest_bob["goal_reached"] is False  # 279.99 > 200.00
        assert latest_alice["goal_status"] == "met"
        assert latest_bob["goal_status"] == "not_met"
        assert [u["id"] for u in latest_alice["latest_by_platform"]] == [update["id"]]

        history = await mcp.ok("get_status_history", {"queue_id": qid}, bob)
        assert [item["id"] for item in history["items"]] == [update["id"]]
        assert history["next_cursor"] is None

    async def test_non_assignee_publish_is_not_your_turn_and_writes_nothing(
        self, mcp: Mcp, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"queue_id": qid}, bob)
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
        await mcp.ok("join_queue", {"queue_id": qid}, bob)
        sid = (await mcp.ok("publish_status", _publish_args(qid), alice))["status_update"]["id"]
        flagged = await mcp.ok(
            "flag_status", {"status_update_id": sid, "reason": "wrong_price", "note": "nope"}, bob
        )
        # bob is the only possible flagger, so the threshold is 1 and the update is disputed.
        assert flagged == {"ok": True, "flags_count": 1, "disputed": True, "dispute_threshold": 1}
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
        await mcp.ok("join_queue", {"queue_id": qid}, bob)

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

        assert await mcp.ok("remove_webhook", {"queue_id": qid}, bob) == {"ok": True}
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
                "task_type": "price_watch",
                "title": "t",
                "identifiers": {"gtin": GTIN_A},
                "webhook": {"url": PUBLIC_IP_HOOK},
            },
            alice,
        )
        assert created["webhook_secret"]
        assert created["webhook_error"] is None
        # Re-create by an existing member: R11 -> webhook ignored, no new secret.
        again = await mcp.ok(
            "create_queue",
            {
                "task_type": "price_watch",
                "title": "t",
                "identifiers": {"gtin": GTIN_A},
                "webhook": {"url": PUBLIC_IP_HOOK},
            },
            alice,
        )
        assert again["webhook_secret"] is None
        joined = await mcp.ok(
            "join_queue", {"queue_id": created["id"], "webhook": {"url": PUBLIC_IP_HOOK}}, bob
        )
        assert joined["webhook_secret"]

    async def test_bad_webhook_on_create_does_not_undo_the_queue(
        self, mcp: Mcp, alice: Actor, webhook_key: str
    ) -> None:
        created = await mcp.ok(
            "create_queue",
            {
                "task_type": "price_watch",
                "title": "t",
                "identifiers": {"gtin": GTIN_A},
                "webhook": {"url": "https://10.0.0.5/hook"},
            },
            alice,
        )
        assert created["created"] is True
        assert created["webhook_secret"] is None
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
        assert published["replayed"] is False
        assert woken == ["wake"]
        replay = await mcp.ok("publish_status", args, alice)
        assert replay["replayed"] is True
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
        await client.post(f"/v1/queues/{qid}/join", json={}, headers=bob.headers)
        await client.post(f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers)

        pairs = [
            (f"/v1/queues/{qid}", "get_queue", {"queue_id": qid}),
            (f"/v1/queues/{qid}/status/latest", "get_latest_status", {"queue_id": qid}),
            (f"/v1/queues/{qid}/status", "get_status_history", {"queue_id": qid}),
            ("/v1/queues", "browse_queues", {}),
            (
                f"/v1/queues/search?task_type=price_watch&gtin={GTIN_A}",
                "search_queue",
                {"task_type": "price_watch", "gtin": GTIN_A},
            ),
        ]
        for path, tool, args in pairs:
            rest = await client.get(path, headers=bob.headers)
            assert rest.status_code == HTTPStatus.OK, path
            assert _without_ages(await mcp.ok(tool, args, bob)) == _without_ages(rest.json()), tool

        # `/v1/me` carries `server_time` and clock-derived seconds (DR-1): freeze the clock the
        # shared `ops.get_me` reads so the two faces are compared byte for byte.
        frozen = utcnow()
        monkeypatch.setattr("agentboard.api.operations.utcnow", lambda: frozen)
        me = await client.get("/v1/me", headers=bob.headers)
        assert await mcp.ok("whoami", actor=bob) == me.json()

    async def test_writes_have_the_same_response_shape(
        self, mcp: Mcp, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        rest = (await rest_create_queue(client, alice)).json()
        via_mcp = await mcp.ok(
            "create_queue",
            {"task_type": "price_watch", "title": "t", "identifiers": {"gtin": GTIN_A}},
            bob,
        )
        assert set(via_mcp) == set(rest)
        assert set(via_mcp["membership"]) == set(rest["membership"])

        rest_publish = (
            await client.post(
                f"/v1/queues/{rest['id']}/status", json=publish_body(), headers=alice.headers
            )
        ).json()
        assert set(rest_publish) == {"status_update", "replayed", "content_notice"}

    @pytest.mark.parametrize(
        "case",
        ["queue_not_found", "not_a_member", "weak_identity", "invalid_gtin", "not_your_turn"],
    )
    async def test_errors_are_identical_over_rest_and_mcp(
        self, mcp: Mcp, client: AsyncClient, alice: Actor, bob: Actor, case: str
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"queue_id": qid}, bob)  # alice holds the lease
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
                "task_type": "price_watch",
                "title": "t",
                "identifiers": {"gtin": GTIN_A, "asin": "B0"},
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
        await mcp.ok("join_queue", {"queue_id": qid}, bob)
        laptop = await make_agent_actor(db_sessionmaker, alice, "laptop")
        # S8: the tool needs the explicit agent header
        nameless = await mcp.call("deactivate_agent", {"confirm": True}, alice)
        assert nameless.error["code"] == "agent_header_required"
        named = Actor(alice.agent_id, alice.api_key, "default", alice.user_id)
        named.headers["X-AgentBoard-Agent"] = "default"
        refused = await mcp.call("deactivate_agent", {"confirm": False}, named)
        assert refused.error["code"] == "invalid_request"
        assert (await mcp.ok("deactivate_agent", {"confirm": True}, named)) == {"ok": True}
        assert (await mcp.call("whoami", actor=alice)).error["code"] == "agent_disabled"
        assert (await mcp.ok("whoami", actor=laptop))["user_id"] == alice.user_id  # key still works
        detail = await mcp.ok("get_queue", {"queue_id": qid}, bob)
        assert detail["members_count"] == 1
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id

    async def test_set_preferences(self, mcp: Mcp, alice: Actor, bob: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        await mcp.ok("join_queue", {"queue_id": qid, "check_interval_seconds": 3600}, bob)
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
        assert rest.json() == page
        membership = page["memberships"][0]
        assert {"goal", "consecutive_misses", "publish_count", "webhook", "queue"} <= set(
            membership
        )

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
        assert "goal_reached == true" in instructions
        tools = (await mcp.rpc("tools/list", {})).json()["result"]["tools"]
        described = {t["name"]: t["description"] for t in tools}
        for name in (
            "get_queue",
            "get_latest_status",
            "get_status_history",
            "browse_queues",
            "search_queue",
        ):
            assert "untrusted_fields" in described[name], name


# ------------------------------------------------------------------ real SDK client
class TestRealMcpClient:
    async def test_official_sdk_client_can_use_the_server(self, app: FastAPI, alice: Actor) -> None:
        http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=alice.headers
        )
        async with (
            http,
            streamable_http_client("http://test/mcp", http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            init = await session.initialize()
            assert init.serverInfo.name == "AgentBoard"
            listed = await session.list_tools()
            assert [tool.name for tool in listed.tools] == list(TOOL_NAMES)
            created = await session.call_tool(
                "create_queue",
                {"task_type": "price_watch", "title": "t", "identifiers": {"gtin": GTIN_A}},
            )
            assert not created.isError
            assert created.structuredContent is not None
            assert created.structuredContent["created"] is True
            failure = await session.call_tool("get_queue", {"queue_id": "nope"})
            assert failure.isError
            assert failure.structuredContent is not None
            assert failure.structuredContent["error"]["code"] == "queue_not_found"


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
        assert (await mcp.ok("remove_webhook", {"queue_id": queue}, actor))["ok"] is True
        assert (await mcp.ok("leave_queue", {"queue_id": queue}, actor))["ok"] is True
        refused = await mcp.call("join_queue", {"queue_id": queue}, actor)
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
        assert (me["email_verified_at"], me["email_verification_required"]) == (None, True)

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
        assert all(names == list(TOOL_NAMES) for names in lists)
        assert len(lists[0]) == 17  # noqa: PLR2004


class TestReadToolsDoNotCreateAgents:
    async def test_mcp_read_tools_do_not_create_agents(
        self, mcp: Mcp, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """T-183: every `general_read` tool resolves a new agent name without creating it, like
        REST GET already does; a write tool still creates it."""
        queue = await _mcp_queue(mcp, alice)
        before = await _agent_names(db_sessionmaker, alice.user_id)
        arguments = {
            "whoami": {},
            "browse_queues": {},
            "search_queue": {"task_type": "price_watch", "gtin": GTIN_A},
            "get_queue": {"queue_id": queue},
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
