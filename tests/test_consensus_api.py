"""The consensus read model over REST and MCP (DESIGN_ADDENDUM §18.3.7, §18.4).

`StatusOut.consensus`, `QueueDetailOut.consensus_round` (shape, `null` case, B2 persistence) and the
worker fields, with REST = MCP parity."""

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
    Actor,
    build_app,
    force_due,
    make_actor,
    make_client,
    publish_body,
    rest_create_queue,
    running_mcp,
)
from tests.test_mcp_tools import Mcp

pytestmark = pytest.mark.asyncio

CONSENSUS_KEYS = {
    "state",
    "validators",
    "required",
    "agree",
    "reject",
    "decided_by",
    "root_status_id",
    "root_disputed",
    "decided_at",
}
ROUND_KEYS = {
    "status_id",
    "platform",
    "proposer",
    "state",
    "validators",
    "required",
    "agree",
    "reject",
    "active",
    "current_evaluator",
    "next_evaluator",
    "votes",
    "round_ends_at",
    "votes_until",
}
VOTE_KEYS = {
    "position",
    "agent_id",
    "agent_name",
    "vote",
    "skipped",
    "voted_at",
    "attestation_status_id",
}


@pytest.fixture(autouse=True)
def _isolation() -> Any:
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


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


async def _two_users(client: AsyncClient, alice: Actor, bob: Actor) -> str:
    created = await rest_create_queue(client, alice)
    assert created.status_code == HTTPStatus.CREATED, created.text
    queue_id = str(created.json()["id"])
    joined = await client.post(
        f"/v1/queues/{queue_id}/join", json={"goal": {"goal_type": "in_stock"}}, headers=bob.headers
    )
    assert joined.status_code == HTTPStatus.CREATED, joined.text
    return queue_id


async def test_a_fresh_queue_has_no_round_and_lists_carry_no_prediction(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id = str((await rest_create_queue(client, alice)).json()["id"])
    detail = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
    assert detail["consensus_round"] is None
    assert detail["latest_status"] is None
    listing = (await client.get("/v1/queues", headers=alice.headers)).json()["items"][0]
    assert "consensus_round" not in listing
    assert listing["worker"]["next_assignee"] is None  # detail only
    assert listing["worker"]["turn_kind"] == "regular"  # alice holds the first turn
    assert listing["worker"]["current_assignee_name"] == "default"


async def test_status_consensus_and_round_shape_then_the_outcome(
    client: AsyncClient, alice: Actor, bob: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    queue_id = await _two_users(client, alice, bob)
    published = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers
    )
    assert published.status_code == HTTPStatus.CREATED, published.text
    status = published.json()["status_update"]
    assert set(status["consensus"]) == CONSENSUS_KEYS
    assert status["consensus"] | {"state": 0} == {
        "state": 0,
        "validators": 1,
        "required": 1,
        "agree": 0,
        "reject": 0,
        "decided_by": None,
        "root_status_id": None,
        "root_disputed": False,
        "decided_at": None,
    }
    assert status["consensus"]["state"] == "pending"
    assert status["verification"] == "unverified"

    detail = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()
    round_ = detail["consensus_round"]
    assert set(round_) == ROUND_KEYS
    assert round_["status_id"] == status["id"]
    assert (round_["active"], round_["state"], round_["validators"]) == (True, "pending", 1)
    assert round_["proposer"] == {"agent_id": alice.agent_id, "agent_name": "default"}
    assert round_["current_evaluator"] is None
    assert round_["next_evaluator"] == {"agent_id": bob.agent_id, "agent_name": "default"}
    assert [set(v) for v in round_["votes"]] == [VOTE_KEYS]
    assert round_["votes"][0]["agent_id"] == bob.agent_id
    assert round_["votes"][0]["vote"] is None
    assert detail["worker"]["next_assignee"] == {
        "agent_id": bob.agent_id,
        "agent_name": "default",
        "turn_kind": "verification",
    }

    # bob's verification turn
    await force_due(db_sessionmaker, queue_id)
    turn = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()
    assert (turn["worker"]["turn_kind"], turn["worker"]["current_assignee_name"]) == (
        "verification",
        "default",
    )
    assert turn["consensus_round"]["current_evaluator"]["agent_id"] == bob.agent_id
    voted = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=bob.headers
    )
    assert voted.json()["status_update"]["consensus"]["decided_by"] == "attestation"

    after = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
    round_ = after["consensus_round"]  # B2: the panel stays after the round with its outcome
    assert (round_["active"], round_["state"], round_["agree"]) == (False, "corroborated", 1)
    assert round_["votes"][0]["vote"] == "agree"
    assert round_["votes"][0]["attestation_status_id"] == voted.json()["status_update"]["id"]
    assert round_["next_evaluator"] is None
    claim = (await client.get(f"/v1/queues/{queue_id}/status", headers=alice.headers)).json()
    decided = next(i for i in claim["items"] if i["id"] == status["id"])
    assert decided["consensus"]["decided_by"] == "quorum"
    assert decided["consensus"]["root_status_id"] == status["id"]
    assert decided["consensus"]["decided_at"] is not None


async def test_rest_and_mcp_return_the_same_consensus_documents(
    client: AsyncClient, mcp: Mcp, alice: Actor, bob: Actor
) -> None:
    queue_id = await _two_users(client, alice, bob)
    await client.post(f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers)
    rest = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()
    over_mcp = await mcp.ok("get_queue", {"queue_id": queue_id}, bob)
    assert over_mcp["consensus_round"] == rest["consensus_round"]
    assert over_mcp["latest_status"] == rest["latest_status"]
    assert over_mcp["worker"] == rest["worker"]
    assert over_mcp["untrusted_fields"] == rest["untrusted_fields"]
    latest_rest = (
        await client.get(f"/v1/queues/{queue_id}/status/latest", headers=bob.headers)
    ).json()
    latest_mcp = await mcp.ok("get_latest_status", {"queue_id": queue_id}, bob)
    assert latest_mcp["status_update"]["consensus"] == latest_rest["status_update"]["consensus"]
    assert latest_mcp["goal_status"] == latest_rest["goal_status"] == "unverified"


async def test_a_claim_that_meets_nobody_is_no_validators(
    client: AsyncClient, alice: Actor, bob: Actor
) -> None:
    created = await rest_create_queue(client, alice)
    queue_id = str(created.json()["id"])
    await client.post(f"/v1/queues/{queue_id}/join", json={}, headers=bob.headers)  # watch_only
    published = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers
    )
    consensus = published.json()["status_update"]["consensus"]
    assert (consensus["state"], consensus["validators"], consensus["required"]) == (
        "no_validators",
        0,
        0,
    )
    detail = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
    assert detail["consensus_round"] is None  # no round ever ran
    assert (
        detail["worker"]["next_assignee"] is None
        or detail["worker"]["next_assignee"]["turn_kind"] == "regular"
    )
