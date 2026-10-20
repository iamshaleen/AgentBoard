# ruff: noqa: PLR2004 - literal seconds/counts are the expected values in these assertions
"""The turn signal in `GET /v1/me` / MCP `whoami` (DESIGN_ADDENDUM §1.11-adjacent, T-115 DR-1):
each active membership carries a `worker` block (`is_my_turn`, lease, verification turn, next
check), and the response carries `server_time` and a server-computed `poll_after_seconds`.

The block is stored state: `/v1/me` never advances rotation (at most one rotation tick stale).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agentboard import policy
from agentboard.api import operations as ops
from agentboard.config import Settings
from agentboard.db import utcnow
from agentboard.mcp_server import agent_view
from agentboard.models import Agent, TaskQueue, WorkerState
from agentboard.policy import PollInput
from agentboard.rotation.tick import run_tick_once
from tests.api_harness import (
    Actor,
    build_app,
    force_due,
    make_actor,
    make_client,
    principal_for_agent,
    publish_body,
    rest_create_queue,
    running_mcp,
)
from tests.factories import make_agent, make_membership, make_queue, make_status_update
from tests.test_mcp_tools import Mcp


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


async def _me(client: AsyncClient, actor: Actor, **params: Any) -> dict[str, Any]:
    response = await client.get("/v1/me", params=params, headers=actor.headers)
    assert response.status_code == HTTPStatus.OK, response.text
    body: dict[str, Any] = response.json()
    return body


def _worker_for(me: dict[str, Any], queue_id: str) -> dict[str, Any] | None:
    (entry,) = (m for m in me["memberships"] if m["queue_id"] == queue_id)
    worker: dict[str, Any] | None = entry["worker"]
    return worker


class TestWorkerBlock:
    async def test_the_creator_holds_the_first_turn_at_once(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        me = await _me(client, alice)
        worker = _worker_for(me, queue_id)
        assert worker is not None
        assert worker["state"] == "ASSIGNED"
        assert worker["is_my_turn"] is True
        assert worker["turn_kind"] == "regular"
        assert worker["assigned_at"] is not None
        assert worker["lease_expires_at"] is not None
        assert 0 < worker["lease_remaining_seconds"] <= worker["lease_seconds"]
        assert worker["verify_platform"] is None
        assert worker["verify_status_id"] is None
        assert worker["next_check_due_at"] is None
        assert worker["next_check_in_seconds"] is None
        assert worker["check_interval_seconds"] == 900
        assert worker["lease_seconds"] == 300
        assert me["server_time"]

    async def test_a_joiner_is_not_on_turn_while_the_queue_is_assigned(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        joined = await client.post(
            f"/v1/queues/{queue_id}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        assert joined.status_code == HTTPStatus.CREATED, joined.text
        worker = _worker_for(await _me(client, bob), queue_id)
        assert worker is not None
        assert worker["is_my_turn"] is False
        assert worker["state"] == "ASSIGNED"
        assert worker["turn_kind"] is None
        assert worker["assigned_at"] is None
        assert worker["lease_expires_at"] is None
        assert worker["lease_remaining_seconds"] is None
        assert worker["next_check_due_at"] is None  # the queue is ASSIGNED, not IDLE

    async def test_a_verification_turn_names_the_platform_and_the_update(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        await client.post(
            f"/v1/queues/{queue_id}/join",
            json={
                "ai_model": "test-model",
                "goal": {"goal_type": "in_stock"},
            },  # a validator: the claim meets its goal
            headers=bob.headers,
        )
        published = await client.post(
            f"/v1/queues/{queue_id}/status",
            json=publish_body(platform="bestbuy"),
            headers=alice.headers,
        )
        assert published.status_code == HTTPStatus.CREATED, published.text
        update_id = published.json()["status_update"]["id"]
        settings = Settings(_env_file=None)
        tick_at = utcnow() + timedelta(seconds=settings.verification_recheck_seconds + 1)
        await run_tick_once(db_sessionmaker, settings=settings, now=tick_at)

        bob_worker = _worker_for(await _me(client, bob), queue_id)
        assert bob_worker is not None
        assert bob_worker["is_my_turn"] is True
        assert bob_worker["turn_kind"] == "verification"
        assert bob_worker["verify_platform"] == "bestbuy"
        assert bob_worker["verify_status_id"] == update_id
        alice_worker = _worker_for(await _me(client, alice), queue_id)
        assert alice_worker is not None
        assert alice_worker["is_my_turn"] is False
        assert alice_worker["verify_platform"] is None  # only the verifier is told

    async def test_an_expired_but_unprocessed_lease_is_not_your_turn(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], client: AsyncClient
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id)
            agent = await session.get(Agent, alice.agent_id)
            assert queue is not None
            assert agent is not None
            assert queue.lease_expires_at is not None
            expiry = queue.lease_expires_at
            on_time = await ops.get_me(
                session,
                await principal_for_agent(session, agent),
                now=expiry - timedelta(seconds=1),
            )
            late = await ops.get_me(
                session,
                await principal_for_agent(session, agent),
                now=expiry + timedelta(seconds=1),
            )
        assert on_time.memberships[0].worker is not None
        assert on_time.memberships[0].worker.is_my_turn is True
        assert on_time.memberships[0].worker.lease_remaining_seconds == 1
        assert late.memberships[0].worker is not None
        assert late.memberships[0].worker.is_my_turn is False
        assert late.memberships[0].worker.state == WorkerState.ASSIGNED
        assert late.memberships[0].worker.lease_expires_at is None

    async def test_an_idle_queue_reports_when_the_next_check_is_due(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], client: AsyncClient
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        await client.post(
            f"/v1/queues/{queue_id}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        async with db_sessionmaker() as session:
            now = utcnow()
            queue = await session.get(TaskQueue, queue_id)
            agent = await session.get(Agent, bob.agent_id)
            assert queue is not None
            assert agent is not None
            due = now + timedelta(seconds=250, milliseconds=500)
            queue.worker_state = WorkerState.IDLE
            queue.current_assignee_id = None
            queue.lease_expires_at = None
            queue.assigned_at = None
            queue.next_check_due_at = due
            await session.commit()
            me = await ops.get_me(session, await principal_for_agent(session, agent), now=now)
            dormant_at = await _make_dormant(session, agent)
            dormant = await ops.get_me(session, await principal_for_agent(session, agent), now=now)
        worker = next(m.worker for m in me.memberships if m.queue_id == queue_id)
        assert worker is not None
        assert worker.state == WorkerState.IDLE
        assert worker.is_my_turn is False
        assert worker.next_check_due_at == due
        assert worker.next_check_in_seconds == 251  # ceil(250.5)
        dormant_worker = next(m.worker for m in dormant.memberships if m.queue_id == dormant_at)
        assert dormant_worker is not None
        assert dormant_worker.next_check_due_at is None  # dormant: nothing due
        assert dormant_worker.next_check_in_seconds is None

    async def test_a_past_due_idle_queue_shows_zero_seconds(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], client: AsyncClient
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        await force_due(db_sessionmaker, queue_id, seconds_ago=30)
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id)
            agent = await session.get(Agent, alice.agent_id)
            assert queue is not None
            assert agent is not None
            queue.worker_state = WorkerState.IDLE
            queue.current_assignee_id = None
            await session.commit()
            me = await ops.get_me(session, await principal_for_agent(session, agent))
        worker = me.memberships[0].worker
        assert worker is not None
        assert worker.next_check_in_seconds == 0


async def _make_dormant(session: AsyncSession, agent: Agent) -> str:
    """A second queue of `agent` that is IDLE with `next_check_due_at IS NULL`."""
    queue = await make_queue(session, next_check_due_at=None)
    await make_membership(session, queue=queue, agent=agent, rotation_key="k9")
    await session.commit()
    return queue.id


class TestInactiveAndPaging:
    async def test_a_left_membership_has_no_worker_and_active_only_hides_it(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        first = (await rest_create_queue(client, alice)).json()["id"]
        await client.post(
            f"/v1/queues/{first}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        second = (await rest_create_queue(client, bob, "0012345678905")).json()["id"]
        left = await client.post(f"/v1/queues/{first}/leave", headers=bob.headers)
        assert left.status_code == HTTPStatus.OK, left.text

        everything = await _me(client, bob)
        assert {m["queue_id"]: m["active"] for m in everything["memberships"]} == {
            first: False,
            second: True,
        }
        assert _worker_for(everything, first) is None
        assert _worker_for(everything, second) is not None

        active = await _me(client, bob, active_only="true")
        assert [m["queue_id"] for m in active["memberships"]] == [second]

    async def test_paging_with_active_only_walks_every_active_membership(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        async with db_sessionmaker() as session:
            agent = await session.get(Agent, bob.agent_id)
            assert agent is not None
            expected: set[str] = set()
            for index in range(5):
                queue = await make_queue(session)
                await make_membership(
                    session,
                    queue=queue,
                    agent=agent,
                    rotation_key=f"k{index}",
                    active=index % 2 == 0,
                    left_at=None if index % 2 == 0 else utcnow(),
                )
                if index % 2 == 0:
                    expected.add(queue.id)
            await session.commit()
        assert alice.agent_id != bob.agent_id
        seen: list[str] = []
        cursor: str | None = None
        for _ in range(10):
            params: dict[str, Any] = {"limit": 1, "active_only": "true"}
            if cursor:
                params["cursor"] = cursor
            page = await _me(client, bob, **params)
            seen += [m["queue_id"] for m in page["memberships"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        assert len(seen) == len(set(seen)) == 3
        assert set(seen) == expected


class TestPollAfterSeconds:
    SETTINGS = Settings(_env_file=None)
    NOW = utcnow()

    @pytest.mark.parametrize(
        ("label", "inputs", "expected"),
        [
            ("no memberships", [], 300),
            ("only inactive", [PollInput(False, None, 30)], 300),
            ("default lease 300", [PollInput(True, None, 300)], 100),
            ("fast-demo lease 30", [PollInput(True, None, 30)], 10),
            ("lease below 3 ticks -> the tick", [PollInput(True, None, 12)], 5),
            ("shortest lease wins", [PollInput(True, None, 300), PollInput(True, None, 60)], 20),
            ("inactive ignored", [PollInput(False, None, 6), PollInput(True, None, 300)], 100),
            (
                "quarantined 40 s: wait for the release",
                [PollInput(True, NOW + timedelta(seconds=40), 300)],
                40,
            ),
            (
                "quarantined 1 h is capped at 300",
                [PollInput(True, NOW + timedelta(hours=1), 300)],
                300,
            ),
            (
                "quarantine over: counts as a normal membership",
                [PollInput(True, NOW - timedelta(seconds=1), 300)],
                100,
            ),
            (
                "quarantined one queue, free on another",
                [PollInput(True, NOW + timedelta(hours=1), 300), PollInput(True, None, 300)],
                100,
            ),
            (
                "quarantine shorter than the tick is floored to it",
                [PollInput(True, NOW + timedelta(seconds=1), 300)],
                5,
            ),
            ("huge lease is capped", [PollInput(True, None, 86400)], 300),
        ],
    )
    def test_the_rule(self, label: str, inputs: list[PollInput], expected: int) -> None:
        assert (
            policy.poll_after_seconds(inputs, now=self.NOW, settings=self.SETTINGS) == expected
        ), label

    def test_the_tick_is_the_floor(self, settings_factory: Callable[..., Settings]) -> None:
        settings = settings_factory(rotation_tick_seconds=20)
        assert (
            policy.poll_after_seconds([PollInput(True, None, 30)], now=self.NOW, settings=settings)
            == 20
        )

    async def test_me_reports_it(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        assert (await _me(client, alice))["poll_after_seconds"] == 300  # nothing to wait for
        await rest_create_queue(client, alice)
        assert (await _me(client, alice))["poll_after_seconds"] == 100  # lease 300 // 3


class TestNoRotationSideEffects:
    async def test_me_does_not_advance_rotation(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        await client.post(
            f"/v1/queues/{queue_id}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id)
            assert queue is not None
            queue.lease_expires_at = utcnow() - timedelta(seconds=30)  # expired, not processed
            await session.commit()
            version = queue.rotation_version
        for actor in (alice, bob):
            await _me(client, actor)
            await _me(client, actor, active_only="true")
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id, populate_existing=True)
            assert queue is not None
            assert queue.rotation_version == version
            assert queue.worker_state == WorkerState.ASSIGNED


#: `whoami` statements for an agent with two active memberships, counted before T-235 (R-6).
WHOAMI_STATEMENTS_PRE_T235 = 8


class TestQueryCount:
    async def _statements(
        self, engine: AsyncEngine, sessionmaker: async_sessionmaker[AsyncSession], agent_id: str
    ) -> int:
        seen: list[str] = []

        def record(*args: Any) -> None:
            seen.append(str(args[2]))

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            async with sessionmaker() as session:
                agent = await session.get(Agent, agent_id)
                assert agent is not None
                seen.clear()  # the caller is loaded by auth in the real request
                response = await ops.get_me(
                    session, await principal_for_agent(session, agent), active_only=True
                )
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.memberships
        return len(seen)

    async def _agent_with(self, sessionmaker: async_sessionmaker[AsyncSession], queues: int) -> str:
        async with sessionmaker() as session:
            agent = await make_agent(session)
            other = await make_agent(session)
            for index in range(queues):
                queue = await make_queue(session)
                mine = await make_membership(
                    session, queue=queue, agent=agent, rotation_key=f"k{index:03d}a"
                )
                theirs = await make_membership(
                    session, queue=queue, agent=other, rotation_key="k999b"
                )
                if index % 2 == 0:  # half of the queues: a verification turn for `agent`
                    update = await make_status_update(
                        session, queue=queue, membership=theirs, agent=other
                    )
                    queue.pending_verification_status_id = update.id
                queue.worker_state = WorkerState.ASSIGNED
                queue.current_assignee_id = mine.id
                queue.assigned_at = utcnow()
                queue.lease_expires_at = utcnow() + timedelta(seconds=300)
            await session.commit()
            return agent.id

    async def test_the_number_of_statements_does_not_grow_with_the_memberships(
        self, db_engine: AsyncEngine, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        small = await self._agent_with(db_sessionmaker, 2)
        large = await self._agent_with(db_sessionmaker, 50)
        assert await self._statements(db_engine, db_sessionmaker, small) == await self._statements(
            db_engine, db_sessionmaker, large
        )

    async def test_outside_a_batch_whoami_issues_the_pre_t235_number_of_statements(
        self, db_engine: AsyncEngine, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """R-6: the lease lookup of a parallel batch runs only for a queue in a batch, so the
        common path keeps its statement count (measured before T-235)."""
        agent = await self._agent_with(db_sessionmaker, 2)
        assert (
            await self._statements(db_engine, db_sessionmaker, agent) == WHOAMI_STATEMENTS_PRE_T235
        )


@pytest.mark.parallel_rounds
class TestParallelBatchTurn:
    """T-235 (ADDENDUM §20): every leaseholder of a parallel batch sees its own turn."""

    async def test_both_leaseholders_see_a_verification_turn_with_the_same_deadline(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        named = {n: await make_actor(db_sessionmaker, n) for n in ("bob", "carol", "dave")}
        others = list(named.values())
        queue_id = (await rest_create_queue(client, alice)).json()["id"]
        for actor in others:
            joined = await client.post(
                f"/v1/queues/{queue_id}/join",
                json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
                headers=actor.headers,
            )
            assert joined.status_code == HTTPStatus.CREATED, joined.text
        published = await client.post(
            f"/v1/queues/{queue_id}/status",
            json=publish_body(platform="bestbuy"),
            headers=alice.headers,
        )
        assert published.status_code == HTTPStatus.CREATED, published.text
        update_id = published.json()["status_update"]["id"]
        settings = Settings(_env_file=None)
        tick_at = utcnow() + timedelta(seconds=settings.verification_recheck_seconds + 1)
        await run_tick_once(db_sessionmaker, settings=settings, now=tick_at)

        workers = {
            label: _worker_for(await _me(client, actor), queue_id)
            for label, actor in {"alice": alice, **named}.items()
        }
        turns = {name: w for name, w in workers.items() if w is not None and w["is_my_turn"]}
        assert len(turns) == 2  # v = 3, required = 2: two votes decide, two validators are asked
        assert "alice" not in turns
        deadlines = {w["lease_expires_at"] for w in turns.values()}
        assert len(deadlines) == 1
        for worker in turns.values():
            assert worker["turn_kind"] == "verification"
            assert worker["verify_platform"] == "bestbuy"
            assert worker["verify_status_id"] == update_id
            assert worker["state"] == "ASSIGNED"
        silent = next(n for n in ("bob", "carol", "dave") if n not in turns)
        waiting = workers[silent]
        assert waiting is not None
        assert waiting["is_my_turn"] is False
        assert waiting["turn_kind"] is None


class TestMcpParity:
    async def test_whoami_active_only_equals_the_rest_response(
        self,
        client: AsyncClient,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        first = (await rest_create_queue(client, alice)).json()["id"]
        await client.post(
            f"/v1/queues/{first}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        await rest_create_queue(client, bob, "0012345678905")
        await client.post(f"/v1/queues/{first}/leave", headers=bob.headers)
        frozen: datetime = utcnow()
        monkeypatch.setattr("agentboard.api.operations.utcnow", lambda: frozen)
        mcp = Mcp(client)
        rest = await _me(client, bob, active_only="true")
        via_mcp = await mcp.ok("whoami", {"active_only": "Y"}, bob)
        # the agent view of the REST response (T-219 D.4): Y/N, no email, no counters
        assert via_mcp == agent_view.whoami(rest)
        assert len(rest["memberships"]) == 1
        assert rest["memberships"][0]["worker"]["is_my_turn"] is True
        assert via_mcp["memberships"][0]["worker"]["is_my_turn"] == "Y"
        assert "poll_after_seconds" in via_mcp
        assert via_mcp["server_time"] == frozen.isoformat().replace("+00:00", "Z")

    async def test_a_non_boolean_active_only_is_invalid_on_both_faces(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        mcp = Mcp(client)
        result = await mcp.call("whoami", {"active_only": "true"}, alice)
        assert result.is_error
        assert result.error["code"] == "invalid_request"
        rest = await client.get("/v1/me", params={"active_only": "maybe"}, headers=alice.headers)
        assert rest.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert rest.json()["error"]["code"] == "invalid_request"
