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
from agentboard.mcp_server import agent_view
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
    "attempt",
    "rechecking",
    "votes_sealed",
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
    "current_evaluators",
    "next_evaluator",
    "votes",
    "round_ends_at",
    "votes_until",
    "attempt",
    "rechecking",
    "earlier_attempts",
    "votes_sealed",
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
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
        headers=bob.headers,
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
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # pins the flag-off (rollback) path, T-235: two validators one after the other; the parallel
    # flow is `test_a_parallel_batch_names_every_evaluator`
    monkeypatch.setattr(get_settings(), "consensus_parallel_verification", False)
    queue_id = await _two_users(client, alice, bob)
    carol = await make_actor(db_sessionmaker, "carol")
    joined = await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
        headers=carol.headers,
    )
    assert joined.status_code == HTTPStatus.CREATED, joined.text
    published = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers
    )
    assert published.status_code == HTTPStatus.CREATED, published.text
    status = published.json()["status_update"]
    assert set(status["consensus"]) == CONSENSUS_KEYS
    assert status["consensus"] | {"state": 0} == {
        "state": 0,
        "validators": 2,
        "required": 2,
        "agree": 0,
        "reject": 0,
        "decided_by": None,
        "root_status_id": None,
        "root_disputed": False,
        "decided_at": None,
        "attempt": 1,
        "rechecking": False,
        "votes_sealed": False,
    }
    assert status["consensus"]["state"] == "pending"
    assert status["verification"] == "unverified"

    detail = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()
    round_ = detail["consensus_round"]
    assert set(round_) == ROUND_KEYS
    assert round_["status_id"] == status["id"]
    assert (round_["active"], round_["state"], round_["validators"]) == (True, "pending", 2)
    assert (round_["attempt"], round_["rechecking"], round_["earlier_attempts"]) == (1, False, [])
    assert round_["proposer"] == {"agent_id": alice.agent_id, "agent_name": "default"}
    assert round_["current_evaluator"] is None
    first = round_["votes"][0]["agent_id"]
    assert first in {bob.agent_id, carol.agent_id}
    assert round_["next_evaluator"] == {"agent_id": first, "agent_name": "default"}
    assert [set(v) for v in round_["votes"]] == [VOTE_KEYS, VOTE_KEYS]
    assert round_["votes"][0]["vote"] is None
    assert detail["worker"]["next_assignee"] == {
        "agent_id": first,
        "agent_name": "default",
        "turn_kind": "verification",
    }
    by_id = {bob.agent_id: bob, carol.agent_id: carol}
    order = [by_id[v["agent_id"]] for v in round_["votes"]]

    # bob's verification turn
    await force_due(db_sessionmaker, queue_id)
    turn = (await client.get(f"/v1/queues/{queue_id}", headers=order[0].headers)).json()
    assert (turn["worker"]["turn_kind"], turn["worker"]["current_assignee_name"]) == (
        "verification",
        "default",
    )
    assert turn["consensus_round"]["current_evaluator"]["agent_id"] == order[0].agent_id
    await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=order[0].headers
    )
    await force_due(db_sessionmaker, queue_id)
    await client.get(f"/v1/queues/{queue_id}", headers=order[1].headers)
    voted = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=order[1].headers
    )
    assert voted.json()["status_update"]["consensus"]["decided_by"] == "attestation"

    after = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
    round_ = after["consensus_round"]  # B2: the panel stays after the round with its outcome
    assert (round_["active"], round_["state"], round_["agree"]) == (False, "corroborated", 2)
    assert [v["vote"] for v in round_["votes"]] == ["agree", "agree"]
    assert round_["votes"][1]["attestation_status_id"] == voted.json()["status_update"]["id"]
    assert round_["next_evaluator"] is None
    claim = (await client.get(f"/v1/queues/{queue_id}/status", headers=alice.headers)).json()
    decided = next(i for i in claim["items"] if i["id"] == status["id"])
    assert decided["consensus"]["decided_by"] == "quorum"
    assert decided["consensus"]["root_status_id"] == status["id"]
    assert decided["consensus"]["decided_at"] is not None


@pytest.mark.parallel_rounds
async def test_a_parallel_batch_names_every_evaluator(
    client: AsyncClient,
    mcp: Mcp,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """T-235: with two validators both are asked at once. There is no single assignee, the round
    lists every evaluator in seat order (`current_evaluator` is the first), nobody is "next", and
    the
    MCP view of the same documents agrees."""
    queue_id = await _two_users(client, alice, bob)
    carol = await make_actor(db_sessionmaker, "carol")
    await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
        headers=carol.headers,
    )
    await client.post(f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers)
    await force_due(db_sessionmaker, queue_id)
    rest = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()

    worker = rest["worker"]
    assert (worker["state"], worker["turn_kind"]) == ("ASSIGNED", "verification")
    assert worker["current_assignee_agent_id"] is None
    assert worker["current_assignee_name"] is None
    assert worker["next_assignee"] is None
    round_ = rest["consensus_round"]
    assert round_["active"] is True
    assert {e["agent_id"] for e in round_["current_evaluators"]} == {bob.agent_id, carol.agent_id}
    seat_order = [v["agent_id"] for v in round_["votes"]]
    assert [e["agent_id"] for e in round_["current_evaluators"]] == seat_order
    assert round_["current_evaluator"] == round_["current_evaluators"][0]
    assert round_["next_evaluator"] is None
    assert "consensus_round.current_evaluators[].agent_name" in rest["untrusted_fields"]

    over_mcp = await mcp.ok("get_queue", {"queue_id": queue_id}, bob)
    view = agent_view.generic(rest)
    assert over_mcp["consensus_round"] == view["consensus_round"]
    assert over_mcp["worker"] == view["worker"]


async def test_rest_and_mcp_return_the_same_consensus_documents(
    client: AsyncClient, mcp: Mcp, alice: Actor, bob: Actor
) -> None:
    queue_id = await _two_users(client, alice, bob)
    await client.post(f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers)
    rest = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()
    over_mcp = await mcp.ok("get_queue", {"queue_id": queue_id}, bob)
    view = agent_view.generic(rest)  # MCP shows the agent view of the same documents (T-219 D.4)
    assert over_mcp["consensus_round"] == view["consensus_round"]
    assert over_mcp["latest_status"] == view["latest_status"]
    assert over_mcp["worker"] == view["worker"]
    assert over_mcp["untrusted_fields"] == rest["untrusted_fields"]
    latest_rest = (
        await client.get(f"/v1/queues/{queue_id}/status/latest", headers=bob.headers)
    ).json()
    latest_mcp = await mcp.ok("get_latest_status", {"queue_id": queue_id}, bob)
    assert latest_mcp == agent_view.latest_status(latest_rest)
    assert latest_mcp["status_update"]["consensus"] == {
        "state": latest_rest["status_update"]["consensus"]["state"],
        "agree": latest_rest["status_update"]["consensus"]["agree"],
        "required": latest_rest["status_update"]["consensus"]["required"],
    }
    assert latest_mcp["goal_status"] == latest_rest["goal_status"] == "unverified"


async def test_a_claim_that_meets_nobody_is_no_validators(
    client: AsyncClient, alice: Actor, bob: Actor
) -> None:
    created = await rest_create_queue(client, alice)
    queue_id = str(created.json()["id"])
    await client.post(
        f"/v1/queues/{queue_id}/join", json={"ai_model": "test-model"}, headers=bob.headers
    )  # watch_only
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


async def test_latest_keeps_the_proposers_evidence_after_a_non_deciding_vote(
    client: AsyncClient,
    mcp: Mcp,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§18.13 (T-219): after a non-deciding agreeing vote the proposer still reads `met`, with its
    own (older) update as the evidence, identically over REST and MCP; a seat holder that has not
    voted reads `unverified`. Pins the flag-off (serial) path, T-235: in a parallel batch the vote
    is sealed and the proposer's `met` is withheld, see the next test."""
    monkeypatch.setattr(get_settings(), "consensus_parallel_verification", False)
    queue_id = await _two_users(client, alice, bob)
    carol = await make_actor(db_sessionmaker, "carol")
    joined = await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
        headers=carol.headers,
    )
    assert joined.status_code == HTTPStatus.CREATED, joined.text
    goal = await client.put(
        f"/v1/queues/{queue_id}/goal", json={"goal_type": "in_stock"}, headers=alice.headers
    )
    assert goal.status_code == HTTPStatus.OK, goal.text
    published = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers
    )
    assert published.status_code == HTTPStatus.CREATED, published.text
    alice_status = published.json()["status_update"]["id"]
    round_ = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()[
        "consensus_round"
    ]
    by_id = {bob.agent_id: bob, carol.agent_id: carol}
    order = [by_id[v["agent_id"]] for v in round_["votes"]]

    await force_due(db_sessionmaker, queue_id)
    await client.get(f"/v1/queues/{queue_id}", headers=order[0].headers)
    vote = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=order[0].headers
    )
    assert vote.status_code == HTTPStatus.CREATED, vote.text
    vote_status = vote.json()["status_update"]
    assert vote_status["consensus"]["decided_by"] is None  # 1 of 2: not deciding

    latest_rest = (
        await client.get(f"/v1/queues/{queue_id}/status/latest", headers=alice.headers)
    ).json()
    latest_mcp = await mcp.ok("get_latest_status", {"queue_id": queue_id}, alice)
    # REST answers JSON booleans; the MCP agent view answers Y/N (T-222)
    for latest, reached in ((latest_rest, True), (latest_mcp, "Y")):
        assert latest["goal_status"] == "met"
        assert latest["goal_reached"] == reached
        assert latest["goal_evidence_status_id"] == alice_status
    assert alice_status not in [s["id"] for s in latest_rest["latest_by_platform"]]
    # the MCP agent view (T-222) lists other platforms' evidence only when there are some
    assert alice_status not in [s["id"] for s in latest_mcp.get("latest_by_platform", [])]
    assert latest_mcp["goal_evidence_status_id"] == latest_rest["goal_evidence_status_id"]
    assert latest_mcp["goal_status"] == latest_rest["goal_status"]

    other = (
        await client.get(f"/v1/queues/{queue_id}/status/latest", headers=order[1].headers)
    ).json()
    assert other["goal_status"] == "unverified"
    voter = (
        await client.get(f"/v1/queues/{queue_id}/status/latest", headers=order[0].headers)
    ).json()
    assert (voter["goal_status"], voter["goal_evidence_status_id"]) == ("met", vote_status["id"])


@pytest.mark.parallel_rounds
async def test_a_sealed_batch_answer_withholds_met_and_says_why(
    client: AsyncClient,
    mcp: Mcp,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """T-235 WP-B (RR-5): while another account's parallel-batch answer is sealed, the proposer's
    `met` reads `unverified` with `sealed_pending` (REST) / `Y` (MCP); the account that published
    answer sees nothing different about the others' seal; after the batch ends it is `met` again."""
    queue_id = await _two_users(client, alice, bob)
    carol = await make_actor(db_sessionmaker, "carol")
    await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
        headers=carol.headers,
    )
    await client.put(
        f"/v1/queues/{queue_id}/goal", json={"goal_type": "in_stock"}, headers=alice.headers
    )
    await client.post(f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers)
    await force_due(db_sessionmaker, queue_id)
    first = (await client.get(f"/v1/queues/{queue_id}", headers=bob.headers)).json()
    holders = {e["agent_id"] for e in first["consensus_round"]["current_evaluators"]}
    assert holders == {bob.agent_id, carol.agent_id}
    voted = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=bob.headers
    )
    assert voted.status_code == HTTPStatus.CREATED, voted.text

    latest = (
        await client.get(f"/v1/queues/{queue_id}/status/latest", headers=alice.headers)
    ).json()
    assert (latest["goal_status"], latest["goal_reached"], latest["sealed_pending"]) == (
        "unverified",
        None,
        True,
    )
    over_mcp = await mcp.ok("get_latest_status", {"queue_id": queue_id}, alice)
    assert (over_mcp["goal_status"], over_mcp["sealed_pending"]) == ("unverified", "Y")
    # the answer's own publisher is not withheld by its sibling's silence, only by others' seals
    own = (await client.get(f"/v1/queues/{queue_id}/status/latest", headers=bob.headers)).json()
    assert own["status_update"]["id"] == voted.json()["status_update"]["id"]

    done = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=carol.headers
    )
    assert done.status_code == HTTPStatus.CREATED, done.text
    after = (await client.get(f"/v1/queues/{queue_id}/status/latest", headers=alice.headers)).json()
    assert after["sealed_pending"] is False
    assert after["goal_status"] == "met"
