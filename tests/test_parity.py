"""REST <-> MCP parity (DESIGN_ADDENDUM §8 CR-9): the same validation, limits, error codes and
rate-limit accounting on both faces, and one renderer for validation failures that never
echoes the caller's input.

Each case is issued once over REST and once over MCP against the same composed app and the
per-test in-memory database.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from http import HTTPStatus
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import (
    GTIN_A,
    Actor,
    build_app,
    make_actor,
    make_client,
    publish_body,
    running_mcp,
)
from tests.test_mcp_tools import Mcp, _mcp_queue, _publish_args

pytestmark = pytest.mark.asyncio

MARKER = "zzz-hostile-marker-zzz"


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
async def mcp(client: AsyncClient) -> Mcp:
    return Mcp(client)


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


class TestErrorParity:
    @pytest.mark.parametrize("face", ["rest", "mcp"])
    @pytest.mark.parametrize(
        ("name", "cursor_path", "tool", "args"),
        [
            ("queues", "/v1/queues", "browse_queues", {}),
            ("me", "/v1/me", "whoami", {}),
            ("history", "/v1/queues/{qid}/status", "get_status_history", {"queue_id": "{qid}"}),
            (
                "deliveries",
                "/v1/queues/{qid}/webhook/deliveries",
                "get_webhook_deliveries",
                {"queue_id": "{qid}"},
            ),
        ],
    )
    async def test_invalid_cursor_code_everywhere(
        self,
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
        face: str,
        name: str,
        cursor_path: str,
        tool: str,
        args: dict[str, Any],
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        for bad in ("!!!", "e30=", "x" * 600):
            if face == "rest":
                response = await client.get(
                    cursor_path.format(qid=qid), params={"cursor": bad}, headers=alice.headers
                )
                assert response.status_code == HTTPStatus.BAD_REQUEST, (name, bad)
                assert response.json()["error"]["code"] == "invalid_cursor"
            else:
                call_args = {k: v.format(qid=qid) for k, v in args.items()} | {"cursor": bad}
                result = await mcp.call(tool, call_args, alice)
                assert result.error["code"] == "invalid_cursor", (name, bad)

    @pytest.mark.parametrize("limit", [0, -1, 101, 10_000])
    async def test_limit_bounds_everywhere(
        self, client: AsyncClient, mcp: Mcp, alice: Actor, limit: int
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        cases = [
            ("/v1/queues", "browse_queues", {}),
            ("/v1/me", "whoami", {}),
            (f"/v1/queues/{qid}/status", "get_status_history", {"queue_id": qid}),
            (
                f"/v1/queues/{qid}/webhook/deliveries",
                "get_webhook_deliveries",
                {"queue_id": qid},
            ),
        ]
        for path, tool, args in cases:
            response = await client.get(path, params={"limit": limit}, headers=alice.headers)
            result = await mcp.call(tool, {**args, "limit": limit}, alice)
            assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, path
            assert response.json()["error"]["code"] == "invalid_request"
            assert result.error["code"] == "invalid_request", tool
            assert result.error["message"] == response.json()["error"]["message"]
        for ok_limit in (1, 100):  # the bounds themselves are fine
            assert (
                await client.get("/v1/queues", params={"limit": ok_limit}, headers=alice.headers)
            ).status_code == HTTPStatus.OK
            assert not (await mcp.call("browse_queues", {"limit": ok_limit}, alice)).is_error

    async def test_invalid_task_type_search_browse_both_faces(
        self, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        rest_browse = await client.get("/v1/queues?task_type=nope", headers=alice.headers)
        rest_search = await client.get(
            f"/v1/queues/search?task_type=nope&gtin={GTIN_A}", headers=alice.headers
        )
        mcp_browse = await mcp.call("browse_queues", {"task_type": "nope"}, alice)
        mcp_search = await mcp.call("search_queue", {"task_type": "nope", "gtin": GTIN_A}, alice)
        for response in (rest_browse, rest_search):
            assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            error = response.json()["error"]
            assert error["code"] == "invalid_task_type"
            assert error["details"] == {"allowed": get_settings().task_types_allowed}
        for result in (mcp_browse, mcp_search):
            assert result.error["code"] == "invalid_task_type"
            assert result.error["details"] == {"allowed": get_settings().task_types_allowed}

    async def test_validation_error_shape_identical_no_input(
        self, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        body = {
            "task_type": "price_watch",
            "title": "t",
            "identifiers": {"gtin": GTIN_A, "asin": MARKER},
        }
        response = await client.post("/v1/queues", json=body, headers=alice.headers)
        flat = {"task_type": "price_watch", "title": "t", "gtin": GTIN_A, "asin": MARKER}
        result = await mcp.call("create_queue", flat, alice)
        rest_error = response.json()["error"]
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert rest_error["code"] == result.error["code"] == "invalid_request"
        for error in (rest_error, result.error):
            assert set(error["details"]) == {"errors"}
            for problem in error["details"]["errors"]:
                assert set(problem) == {"loc", "msg", "type"}  # never `input`, `ctx` or `url`
        assert MARKER not in response.text
        assert MARKER not in str(result.data)

    async def test_typed_policy_error_is_identical_and_never_echoes_input(
        self, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        payload = {
            "task_type": "price_watch",
            "title": f"<b>{MARKER}</b>",
            "identifiers": {"gtin": GTIN_A},
            "ai_model": "test-model",
        }
        response = await client.post("/v1/queues", json=payload, headers=alice.headers)
        flat = {
            "task_type": "price_watch",
            "title": f"<b>{MARKER}</b>",
            "gtin": GTIN_A,
            "ai_model": "test-model",
        }
        result = await mcp.call("create_queue", flat, alice)
        assert response.json()["error"]["code"] == result.error["code"] == "invalid_text"
        assert response.json()["error"]["details"] == result.error["details"]
        assert MARKER not in response.text
        assert MARKER not in str(result.data)


class TestMoneyErrorParity:
    """DESIGN_ADDENDUM §18.2: a bad amount yields the identical typed error on both faces
    (tests/test_money.py holds the full matrix)."""

    @pytest.mark.parametrize(
        "money",
        [
            {"amount": "$250", "currency": "USD"},
            {"amount": "250.001", "currency": "USD"},
            {"amount": True, "currency": "USD"},
            {"amount": "250.00", "currency": "ZZZ"},
        ],
    )
    async def test_goal_target_errors_are_identical(
        self, client: AsyncClient, mcp: Mcp, alice: Actor, money: dict[str, Any]
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        goal = {"goal_type": "price_at_or_below", "target": money}
        rest = await client.put(f"/v1/queues/{qid}/goal", json=goal, headers=alice.headers)
        assert rest.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, rest.text
        # MCP takes the goal flat (decimal `target_price` and `currency`); minor units are refused
        flat = {"queue_id": qid, "goal_type": "price_at_or_below", **_flat_money(money)}
        over_mcp = await mcp.call("set_goal", flat, alice)
        rest_error = rest.json()["error"]
        mcp_error = over_mcp.error
        assert (rest_error["code"], rest_error.get("details")) == (
            mcp_error["code"],
            mcp_error.get("details"),
        )
        assert rest_error["message"] == mcp_error["message"]

    @pytest.mark.parametrize("price", ["$1.00", "1.001", -1, False])
    async def test_publish_price_errors_are_identical(
        self, client: AsyncClient, mcp: Mcp, alice: Actor, price: Any
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        fields = {"price": price, "price_minor": None}
        rest = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(**fields), headers=alice.headers
        )
        assert rest.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, rest.text
        over_mcp = await mcp.call("publish_status", _publish_args(qid, **fields), alice)
        assert over_mcp.error["code"] == rest.json()["error"]["code"] == "invalid_amount"
        assert over_mcp.error["details"] == rest.json()["error"]["details"]


class TestMcpArgumentStrictness:
    async def test_mcp_unknown_argument_rejected(self, mcp: Mcp, alice: Actor) -> None:
        result = await mcp.call("browse_queues", {"limit": 5, "surprise": 1}, alice)
        assert result.error["code"] == "invalid_request"
        assert result.error["details"]["errors"][0]["loc"] == ["arguments", "surprise"]

    async def test_mcp_string_bool_rejected(self, mcp: Mcp, alice: Actor) -> None:
        qid = await _mcp_queue(mcp, alice)
        for value in ("true", "false", "yes", 1):
            result = await mcp.call("publish_status", _publish_args(qid, in_stock=value), alice)
            assert result.error["code"] == "invalid_request", value
        archived = await mcp.call("browse_queues", {"include_archived": "true"}, alice)
        assert archived.error["code"] == "invalid_request"
        assert (await mcp.call("deactivate_agent", {"confirm": "true"}, alice)).error[
            "code"
        ] == "invalid_request"


class TestRateLimitParity:
    async def test_me_rate_limited_like_whoami(
        self,
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """`/v1/me` and `whoami` both spend `general_read`, one token per call."""
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 2)
        get_default_store().reset()
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == HTTPStatus.OK
        assert not (await mcp.call("whoami", actor=alice)).is_error
        limited = await client.get("/v1/me", headers=alice.headers)
        assert limited.status_code == HTTPStatus.TOO_MANY_REQUESTS
        assert (await mcp.call("whoami", actor=alice)).error["code"] == "rate_limited"

    @pytest.mark.parametrize("face", ["rest", "mcp"])
    async def test_one_call_consumes_exactly_one_token(
        self,
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
        face: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        qid = await _mcp_queue(mcp, alice)
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 3)
        get_default_store().reset()
        for _ in range(3):
            if face == "rest":
                ok = await client.get(f"/v1/queues/{qid}", headers=alice.headers)
                assert ok.status_code == HTTPStatus.OK
            else:
                assert not (await mcp.call("get_queue", {"queue_id": qid}, alice)).is_error
        if face == "rest":
            over = await client.get(f"/v1/queues/{qid}", headers=alice.headers)
            assert over.status_code == HTTPStatus.TOO_MANY_REQUESTS
        else:
            assert (await mcp.call("get_queue", {"queue_id": qid}, alice)).error[
                "code"
            ] == "rate_limited"


def _flat_money(money: dict[str, Any]) -> dict[str, Any]:
    """A REST `target` as the flat MCP money arguments (`target_price`, `currency`)."""
    flat: dict[str, Any] = {}
    if "amount" in money:
        flat["target_price"] = money["amount"]
    if "currency" in money:
        flat["currency"] = money["currency"]
    return flat
