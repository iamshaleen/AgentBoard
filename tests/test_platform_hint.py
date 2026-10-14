"""The `platform` charset error names the rule (T-226, WP-B).

An agent that published `"Hearthside Goods"` got `invalid_text` with no hint and retried blind.
The message now says what is allowed, and the MCP `publish_status` description and `/llms.txt`
state the same rule. The code, `details.field` and `details.reason` are unchanged: clients match
on them. REST and MCP both reach `status_service._normalise`, so both carry the same hint. The
parametrised tests check that the stated rule is the enforced rule, in both directions.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from http import HTTPStatus
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.db import utcnow
from agentboard.models import StatusUpdate
from tests.api_harness import (
    Actor,
    build_app,
    error_of,
    make_actor,
    make_client,
    publish_body,
    rest_create_queue,
    running_mcp,
)

#: The exact hint an agent reads on `invalid_text` for `platform` (the contract, pinned here).
PLATFORM_HINT = (
    "platform: invalid text (charset). Use 1-64 characters from [a-z0-9:_-] "
    '(no spaces or dots), e.g. "acme-store".'
)
#: The same rule in the MCP `publish_status` description ...
DESCRIPTION_RULE = 'platform: lowercase slug, 1-64 of [a-z0-9:_-] (e.g. "acme-store").'
#: ... and in the `/llms.txt` publish bullet.
PLATFORM_RULE = '"platform" (1-64 of [a-z0-9:_-], e.g. "acme-store")'
SCRIPTED_LINE = (
    "Scripted hosts: wait with GET /v1/me/wait (pass back `since`) outside the model; start the "
    "model only on your_turn or goal_met."
)
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

#: Values the stated rule accepts, with the value stored. Case is folded before the check, the
#: only normalisation: nothing else is slugified, so every other value is stored as sent.
ACCEPTED_PLATFORMS = [
    pytest.param("a", "a", id="one_char"),
    pytest.param("a" * 64, "a" * 64, id="64_chars"),
    pytest.param("acme-store", "acme-store", id="slug"),
    pytest.param("amazon:us", "amazon:us", id="colon"),
    pytest.param("store_us-2", "store_us-2", id="underscore_digit"),
    pytest.param("Acme-Store", "acme-store", id="case_folded"),
]
#: Values the stated rule refuses, each with the hint.
REFUSED_PLATFORMS = [
    pytest.param("", id="empty"),
    pytest.param("   ", id="blank"),
    pytest.param("a" * 65, id="65_chars"),
    pytest.param("amazon.com", id="dot"),
    pytest.param("Hearthside Goods", id="space"),
]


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
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


async def _queue(client: AsyncClient, actor: Actor) -> str:
    created = await rest_create_queue(client, actor)
    assert created.status_code == HTTPStatus.CREATED, created.text
    return str(created.json()["id"])


async def _update_count(sessionmaker: async_sessionmaker[AsyncSession]) -> int:
    async with sessionmaker() as session:
        count = await session.execute(select(func.count()).select_from(StatusUpdate))
        return int(count.scalar_one())


def _publish_args(queue_id: str, platform: str) -> dict[str, Any]:
    return {
        "queue_id": queue_id,
        "platform": platform,
        "in_stock": "Y",
        "observed_at": utcnow().isoformat(),
        "price": "279.99",
        "currency": "USD",
    }


async def _rpc(
    client: AsyncClient, method: str, params: dict[str, Any], actor: Actor | None = None
) -> dict[str, Any]:
    headers = dict(MCP_HEADERS)
    if actor is not None:
        headers.update(actor.headers)
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    response = await client.post("/mcp", json=payload, headers=headers)
    assert response.status_code == HTTPStatus.OK, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


async def test_rest_refuses_a_spaced_platform_with_the_rule_in_the_message(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    qid = await _queue(client, alice)
    response = await client.post(
        f"/v1/queues/{qid}/status",
        json=publish_body(platform="Hearthside Goods"),
        headers=alice.headers,
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
    error = error_of(response)
    assert error["code"] == "invalid_text"
    assert error["details"] == {"field": "platform", "reason": "charset"}
    assert error["message"] == PLATFORM_HINT
    assert await _update_count(db_sessionmaker) == 0


async def test_mcp_refuses_a_spaced_platform_with_the_same_code_field_reason_and_hint(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    qid = await _queue(client, alice)
    result = await _rpc(
        client,
        "tools/call",
        {"name": "publish_status", "arguments": _publish_args(qid, "Hearthside Goods")},
        alice,
    )
    assert result["isError"] is True, result
    assert set(result["structuredContent"]) == {"error"}, result
    error = result["structuredContent"]["error"]
    assert error["code"] == "invalid_text"
    assert error["details"] == {"field": "platform", "reason": "charset"}
    assert error["message"] == PLATFORM_HINT
    # The text block is the same envelope as JSON (quotes escaped), so a client that ignores
    # `structuredContent` reads the same hint.
    text_error = json.loads(result["content"][0]["text"])["error"]
    assert text_error["message"] == PLATFORM_HINT
    assert await _update_count(db_sessionmaker) == 0


@pytest.mark.parametrize(("platform", "stored"), ACCEPTED_PLATFORMS)
async def test_the_stated_rule_accepts_every_value_inside_it(
    client: AsyncClient, alice: Actor, platform: str, stored: str
) -> None:
    qid = await _queue(client, alice)
    response = await client.post(
        f"/v1/queues/{qid}/status", json=publish_body(platform=platform), headers=alice.headers
    )
    assert response.status_code == HTTPStatus.CREATED, response.text
    assert response.json()["status_update"]["platform"] == stored


@pytest.mark.parametrize("platform", REFUSED_PLATFORMS)
async def test_the_stated_rule_refuses_every_value_outside_it_with_the_hint(
    client: AsyncClient,
    alice: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    platform: str,
) -> None:
    qid = await _queue(client, alice)
    response = await client.post(
        f"/v1/queues/{qid}/status", json=publish_body(platform=platform), headers=alice.headers
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
    error = error_of(response)
    assert error["code"] == "invalid_text"
    assert error["details"] == {"field": "platform", "reason": "charset"}
    assert error["message"] == PLATFORM_HINT
    assert await _update_count(db_sessionmaker) == 0


async def test_mcp_publish_description_states_the_platform_rule(client: AsyncClient) -> None:
    result = await _rpc(client, "tools/list", {})
    description = next(t for t in result["tools"] if t["name"] == "publish_status")["description"]
    assert DESCRIPTION_RULE in description


async def test_llms_txt_states_the_platform_rule_and_the_scripted_host_line(
    client: AsyncClient,
) -> None:
    text = " ".join((await client.get("/llms.txt")).text.split())  # line wraps do not matter
    assert PLATFORM_RULE in text
    assert SCRIPTED_LINE in text
