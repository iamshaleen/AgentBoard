"""One membership per user per queue, held by one agent (DESIGN_ADDENDUM §18.1.5, D-2) and the
other places the principal is the **user** (§18.0 D-1, §18.1.6): the join matrix, the holder rule on
every membership mutation, reads that work for every agent, `/v1/me` holder fields and
`is_my_turn`, concurrent joins, verification / corroboration / flags / `publishers_24h` by user and
the per-user quotas."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.models import Membership, StatusUpdate, TaskQueue
from agentboard.security.rate_limit import get_default_store
from agentboard.services import status_service
from tests.api_harness import (
    GTIN_A,
    GTIN_B,
    GTIN_C,
    Actor,
    build_app,
    create_body,
    error_of,
    force_due,
    make_actor,
    make_agent_actor,
    make_client,
    make_session_token,
    publish_body,
    rest_create_queue,
)

PUBLIC_HOOK = "https://93.184.216.34/hook"


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Any:
    get_settings.cache_clear()
    get_default_store().reset()
    monkeypatch.setattr(get_settings(), "rejoin_cooldown_seconds", 0)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    """The account's `default` agent (the holder in most tests)."""
    return await make_actor(db_sessionmaker, "alice")


@pytest_asyncio.fixture
async def laptop(db_sessionmaker: async_sessionmaker[AsyncSession], alice: Actor) -> Actor:
    """A second agent of alice's account."""
    return await make_agent_actor(db_sessionmaker, alice, "laptop")


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


async def _queue(client: AsyncClient, actor: Actor, gtin: str = GTIN_A) -> str:
    response = await rest_create_queue(client, actor, gtin)
    assert response.status_code == 201, response.text  # noqa: PLR2004
    return str(response.json()["id"])


async def _members(
    sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
) -> list[Membership]:
    async with sessionmaker() as session:
        rows = (
            await session.execute(sa.select(Membership).where(Membership.queue_id == queue_id))
        ).scalars()
        return list(rows)


# --------------------------------------------------------------------------------------
# the join matrix
# --------------------------------------------------------------------------------------


class TestJoinMatrix:
    async def test_no_row_any_agent_inserts_with_the_caller_as_holder(
        self, client: AsyncClient, alice: Actor, laptop: Actor, bob: Actor
    ) -> None:
        queue = await _queue(client, bob)
        joined = await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=laptop.headers
        )
        assert joined.status_code == 201  # noqa: PLR2004
        membership = joined.json()["membership"]
        assert membership["agent_id"] == laptop.agent_id  # the holder
        assert joined.json()["joined"] is True

    async def test_active_row_same_holder_is_idempotent_and_applies_the_goal(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        queue = await _queue(client, alice)
        again = await client.post(
            f"/v1/queues/{queue}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=alice.headers,
        )
        assert again.status_code == 200  # noqa: PLR2004
        assert again.json()["joined"] is False
        assert again.json()["membership"]["goal"]["goal_type"] == "in_stock"

    async def test_active_row_other_holder_is_409_with_the_holder_named(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        queue = await _queue(client, alice)
        refused = await client.post(
            f"/v1/queues/{queue}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=laptop.headers,
        )
        assert refused.status_code == 409  # noqa: PLR2004
        error = error_of(refused)
        assert error["code"] == "membership_held_by_other_agent"
        assert error["details"] == {
            "queue_id": queue,
            "holder_agent_id": alice.agent_id,
            "holder_agent_name": "default",
        }
        assert "leave with that agent first" in error["message"]
        # nothing was applied: the holder's goal is unchanged
        me = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0]
        assert me["goal_type"] == "watch_only"

    async def test_inactive_row_any_agent_rejoins_as_the_new_holder_with_counters_kept(
        self,
        client: AsyncClient,
        alice: Actor,
        laptop: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        queue = await _queue(client, alice)
        published = await client.post(
            f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers
        )
        assert published.status_code == 201  # noqa: PLR2004
        (before,) = await _members(db_sessionmaker, queue)
        assert before.publish_count == 1
        left = await client.post(f"/v1/queues/{queue}/leave", headers=alice.headers)
        assert left.status_code == 200  # noqa: PLR2004

        rejoined = await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=laptop.headers
        )
        assert rejoined.status_code == 201  # noqa: PLR2004
        assert rejoined.json()["membership"]["agent_id"] == laptop.agent_id
        (after,) = await _members(db_sessionmaker, queue)  # still ONE row
        assert after.id == before.id
        assert after.agent_id == laptop.agent_id
        assert after.active is True
        # a rejoin is never a reset (BL-1): key, publishes and counters survive the hand-over
        assert (after.rotation_key, after.publish_count, after.consecutive_misses) == (
            before.rotation_key,
            1,
            0,
        )

    async def test_the_rejoin_cooldown_applies_to_every_agent_of_the_account(
        self, client: AsyncClient, alice: Actor, laptop: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rejoin_cooldown_seconds", 900)
        queue = await _queue(client, alice)
        await client.post(f"/v1/queues/{queue}/leave", headers=alice.headers)
        for actor in (alice, laptop):
            response = await client.post(
                f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=actor.headers
            )
            assert response.status_code == 409  # noqa: PLR2004
            assert error_of(response)["code"] == "rejoin_cooldown"
        # switching bots is never a way round the cooldown

    async def test_create_on_an_existing_queue_obeys_the_same_rule(
        self, client: AsyncClient, alice: Actor, laptop: Actor, bob: Actor
    ) -> None:
        queue = await _queue(client, alice)
        # the holder re-creating is the R11 no-op ...
        same = await rest_create_queue(client, alice)
        assert (same.status_code, same.json()["membership_created"]) == (200, False)
        # ... another agent of the account is refused
        refused = await rest_create_queue(client, laptop)
        assert refused.status_code == 409  # noqa: PLR2004
        assert error_of(refused)["code"] == "membership_held_by_other_agent"
        assert error_of(refused)["details"]["queue_id"] == queue
        # a different account simply joins
        joined = await rest_create_queue(client, bob)
        assert (joined.status_code, joined.json()["membership_created"]) == (200, True)


# --------------------------------------------------------------------------------------
# the holder rule on mutations; reads for every agent
# --------------------------------------------------------------------------------------


class TestHolderRule:
    async def test_every_membership_mutation_by_a_non_holder_is_409(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        queue = await _queue(client, alice)  # alice's default agent holds the membership
        status_id = (
            await client.post(
                f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers
            )
        ).json()["status_update"]["id"]
        mutations = [
            ("POST", f"/v1/queues/{queue}/leave", None),
            ("PUT", f"/v1/queues/{queue}/goal", {"goal_type": "in_stock"}),
            ("PUT", f"/v1/queues/{queue}/preferences", {"check_interval_seconds": 600}),
            ("POST", f"/v1/queues/{queue}/status", publish_body()),
            ("POST", f"/v1/status/{status_id}/flag", {"reason": "spam"}),
            ("PUT", f"/v1/queues/{queue}/webhook", {"url": PUBLIC_HOOK}),
            ("DELETE", f"/v1/queues/{queue}/webhook", None),
        ]
        for method, path, body in mutations:
            response = await client.request(method, path, headers=laptop.headers, json=body)
            assert response.status_code == 409, (method, path, response.text)  # noqa: PLR2004
            error = error_of(response)
            assert error["code"] == "membership_held_by_other_agent", (method, path)
            assert error["details"]["holder_agent_id"] == alice.agent_id
        # nothing changed
        (me,) = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"]
        assert (me["active"], me["goal_type"], me["requested_interval_seconds"]) == (
            True,
            "watch_only",
            None,
        )

    async def test_reads_work_for_every_agent_of_the_user(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        queue = await _queue(client, alice)
        await client.put(
            f"/v1/queues/{queue}/goal",
            json={
                "goal_type": "price_at_or_below",
                "target": {"amount": "300.00", "currency": "USD"},
            },
            headers=alice.headers,
        )
        await client.post(f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers)
        for path in (
            f"/v1/queues/{queue}",
            f"/v1/queues/{queue}/status",
            "/v1/queues",
            f"/v1/queues/search?task_type=price_watch&gtin={GTIN_A}",
            f"/v1/queues/{queue}/webhook/deliveries",
        ):
            assert (await client.get(path, headers=laptop.headers)).status_code == 200, path  # noqa: PLR2004
        latest = (
            await client.get(f"/v1/queues/{queue}/status/latest", headers=laptop.headers)
        ).json()
        # evaluated for the ACCOUNT's goal, whichever agent reads: its own claim is `met`
        assert latest["goal_status"] == "met"
        assert latest["goal_reached"] is True

    async def test_a_non_member_account_still_gets_403_not_409(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        queue = await _queue(client, alice)
        response = await client.post(f"/v1/queues/{queue}/leave", headers=bob.headers)
        assert (response.status_code, error_of(response)["code"]) == (403, "not_a_member")

    async def test_switching_bots_is_leave_then_join(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        queue = await _queue(client, alice)
        assert (
            await client.post(f"/v1/queues/{queue}/leave", headers=alice.headers)
        ).status_code == 200  # noqa: PLR2004
        assert (
            await client.post(
                f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=laptop.headers
            )
        ).status_code == 201  # noqa: PLR2004
        # and now the old holder is the one refused
        refused = await client.put(
            f"/v1/queues/{queue}/goal", json={"goal_type": "in_stock"}, headers=alice.headers
        )
        assert error_of(refused)["code"] == "membership_held_by_other_agent"
        assert error_of(refused)["details"]["holder_agent_name"] == "laptop"

    async def test_the_holder_agent_may_be_the_only_one_to_publish_on_its_turn(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        queue = await _queue(client, alice)  # the creator holds the lease
        refused = await client.post(
            f"/v1/queues/{queue}/status", json=publish_body(), headers=laptop.headers
        )
        assert error_of(refused)["code"] == "membership_held_by_other_agent"  # not not_your_turn
        ok = await client.post(
            f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers
        )
        assert ok.status_code == 201  # noqa: PLR2004


# --------------------------------------------------------------------------------------
# /v1/me: holder fields and is_my_turn
# --------------------------------------------------------------------------------------


class TestMeHolderFields:
    async def test_membership_rows_name_the_holder_and_held_by_me(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        queue = await _queue(client, alice)
        mine = (await client.get("/v1/me", headers=alice.headers)).json()
        theirs = (await client.get("/v1/me", headers=laptop.headers)).json()
        assert [m["queue_id"] for m in mine["memberships"]] == [queue]
        assert [m["queue_id"] for m in theirs["memberships"]] == [queue]  # same account, same view
        for body, expected in ((mine, True), (theirs, False)):
            membership = body["memberships"][0]
            assert membership["holder_agent_id"] == alice.agent_id
            assert membership["holder_agent_name"] == "default"
            assert membership["held_by_me"] is expected

    async def test_is_my_turn_is_true_only_for_the_holder(
        self, client: AsyncClient, alice: Actor, laptop: Actor, db_sessionmaker: Any
    ) -> None:
        queue = await _queue(client, alice)  # the creator holds the lease
        holder = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0]
        other = (await client.get("/v1/me", headers=laptop.headers)).json()["memberships"][0]
        assert holder["worker"]["is_my_turn"] is True
        assert holder["worker"]["lease_remaining_seconds"] >= 1
        # a non-holder bot never acts on a turn it does not hold
        assert other["worker"]["is_my_turn"] is False
        assert other["worker"]["lease_expires_at"] is None
        assert other["worker"]["state"] == "ASSIGNED"
        # a console session reads the account: the membership holds the turn
        token = await make_session_token(db_sessionmaker, alice)
        as_session = (
            await client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
        ).json()
        assert as_session["agent"] is None
        assert (as_session["agent_id"], as_session["display_name"]) == (None, None)
        membership = as_session["memberships"][0]
        assert membership["worker"]["is_my_turn"] is True
        assert membership["held_by_me"] is False  # no calling agent
        assert membership["queue_id"] == queue

    async def test_the_agents_list_counts_active_memberships(
        self, client: AsyncClient, alice: Actor, laptop: Actor
    ) -> None:
        await _queue(client, alice, GTIN_A)
        await _queue(client, laptop, GTIN_B)
        await _queue(client, laptop, GTIN_C)
        agents = (await client.get("/v1/me", headers=alice.headers)).json()["agents"]
        assert {a["name"]: a["active_memberships"] for a in agents} == {"default": 1, "laptop": 2}


# --------------------------------------------------------------------------------------
# concurrency
# --------------------------------------------------------------------------------------


class TestConcurrentJoins:
    async def test_two_agents_of_one_user_joining_at_once_leave_one_row_and_one_409(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        app = build_app(file_sessionmaker)
        owner = await make_actor(file_sessionmaker, "owner")
        second = await make_agent_actor(file_sessionmaker, owner, "second")
        creator = await make_actor(file_sessionmaker, "creator")
        async with make_client(app) as http:
            queue = (await rest_create_queue(http, creator)).json()["id"]
            responses = await asyncio.gather(
                http.post(
                    f"/v1/queues/{queue}/join",
                    json={"ai_model": "test-model"},
                    headers=owner.headers,
                ),
                http.post(
                    f"/v1/queues/{queue}/join",
                    json={"ai_model": "test-model"},
                    headers=second.headers,
                ),
            )
        codes = sorted(r.status_code for r in responses)
        assert codes == [201, 409]
        loser = next(r for r in responses if r.status_code == 409)  # noqa: PLR2004
        assert error_of(loser)["code"] == "membership_held_by_other_agent"
        async with file_sessionmaker() as session:
            rows = (
                (
                    await session.execute(
                        sa.select(Membership).where(
                            Membership.queue_id == queue, Membership.user_id == owner.user_id
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert len(rows) == 1

    async def test_one_agent_joining_twice_at_once_is_idempotent(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        app = build_app(file_sessionmaker)
        owner = await make_actor(file_sessionmaker, "owner")
        creator = await make_actor(file_sessionmaker, "creator")
        async with make_client(app) as http:
            queue = (await rest_create_queue(http, creator)).json()["id"]
            responses = await asyncio.gather(
                *(
                    http.post(
                        f"/v1/queues/{queue}/join",
                        json={"ai_model": "test-model"},
                        headers=owner.headers,
                    )
                    for _ in range(4)
                )
            )
        assert sorted(r.status_code for r in responses) == [200, 200, 200, 201]


# --------------------------------------------------------------------------------------
# the principal is the user in the trust rules
# --------------------------------------------------------------------------------------


class TestPrincipalRules:
    async def test_the_verification_turn_excludes_the_publishers_user_not_just_agent(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        queue = await _queue(client, alice)
        # Q1 (§18.3.2): only members whose goal the claim meets are validators, so bob needs one.
        await client.post(
            f"/v1/queues/{queue}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=bob.headers,
        )
        published = await client.post(
            f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers
        )
        assert published.json()["status_update"]["verification"] == "unverified"
        await force_due(db_sessionmaker, queue)
        detail = (await client.get(f"/v1/queues/{queue}", headers=bob.headers)).json()
        # the next turn is a verification turn for the OTHER account
        assert detail["worker"]["state"] == "ASSIGNED"
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id
        assert detail["worker"]["verify_platform"] == "amazon"

    async def test_no_verification_is_scheduled_when_the_only_other_member_is_the_same_user(
        self, client: AsyncClient, alice: Actor, laptop: Actor, db_sessionmaker: Any
    ) -> None:
        """A user's bots are not independent: with nobody else in the queue there is no recheck,
        however many agents the account names."""
        queue = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=laptop.headers
        )  # 409
        published = await client.post(
            f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers
        )
        assert published.status_code == 201  # noqa: PLR2004
        async with db_sessionmaker() as session:
            row = await session.get(TaskQueue, queue)
            assert row is not None
            assert row.pending_verification_status_id is None

    async def test_corroboration_needs_a_different_user_and_own_claims_are_met_for_the_account(
        self,
        client: AsyncClient,
        alice: Actor,
        laptop: Actor,
        bob: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        queue = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{queue}/join",
            json={
                "ai_model": "test-model",
                "goal": {
                    "goal_type": "price_at_or_below",
                    "target": {"amount": "300.00", "currency": "USD"},
                },
            },
            headers=bob.headers,
        )
        await client.put(
            f"/v1/queues/{queue}/goal",
            json={
                "goal_type": "price_at_or_below",
                "target": {"amount": "300.00", "currency": "USD"},
            },
            headers=alice.headers,
        )
        await client.post(f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers)
        # alice's account reads its own claim as met - through ANY of its agents
        for actor in (alice, laptop):
            latest = (
                await client.get(f"/v1/queues/{queue}/status/latest", headers=actor.headers)
            ).json()
            assert (latest["goal_status"], latest["goal_reached"]) == ("met", True)
        # bob (another user) sees it as unverified until independently corroborated
        bobs = (await client.get(f"/v1/queues/{queue}/status/latest", headers=bob.headers)).json()
        assert (bobs["goal_status"], bobs["goal_reached"]) == ("unverified", None)

    async def test_the_users_second_agent_cannot_corroborate_its_own_users_claim(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """Service level: an update by the same user (whichever agent) never corroborates."""
        from tests.factories import make_agent, make_membership, make_queue

        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            one = await make_agent(session, name="one")
            two = await make_agent(session, user_id=one.user_id, name="two")
            member = await make_membership(session, queue=queue, agent=one)
            await session.commit()
            now = utcnow()
            first = await _publish_as(session, queue, member, now)
            # the same user's other agent holds the membership after a rejoin
            member.agent_id = two.id
            await session.commit()
            second = await _publish_as(session, queue, member, now + timedelta(seconds=30))
            assert first.verification.value == "unverified"
            assert second.verification.value == "unverified"  # no corroboration across own agents
            assert first.user_id == second.user_id
            assert (first.agent_id, second.agent_id) == (one.id, two.id)

    async def test_flagging_your_own_users_update_is_403_even_through_another_agent(
        self,
        client: AsyncClient,
        alice: Actor,
        laptop: Actor,
        bob: Actor,
    ) -> None:
        queue = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        status_id = (
            await client.post(
                f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers
            )
        ).json()["status_update"]["id"]
        # hand the account's membership to the other agent, then flag the old agent's update
        await client.post(f"/v1/queues/{queue}/leave", headers=alice.headers)
        await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=laptop.headers
        )
        own = await client.post(
            f"/v1/status/{status_id}/flag", json={"reason": "wrong_price"}, headers=laptop.headers
        )
        assert own.status_code == 403  # noqa: PLR2004
        assert error_of(own)["code"] == "cannot_flag_own_update"
        # a different account may flag it
        other = await client.post(
            f"/v1/status/{status_id}/flag", json={"reason": "wrong_price"}, headers=bob.headers
        )
        assert other.status_code == 201  # noqa: PLR2004

    async def test_publishers_24h_counts_users_not_agents(
        self,
        client: AsyncClient,
        alice: Actor,
        laptop: Actor,
        bob: Actor,
        db_sessionmaker: Any,
    ) -> None:
        queue = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        await client.post(f"/v1/queues/{queue}/status", json=publish_body(), headers=alice.headers)
        # the same account publishes again through its other agent
        await client.post(f"/v1/queues/{queue}/leave", headers=alice.headers)
        await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=laptop.headers
        )
        async with db_sessionmaker() as session:
            members = (
                await session.execute(
                    sa.select(Membership).where(
                        Membership.queue_id == queue, Membership.user_id == alice.user_id
                    )
                )
            ).scalar_one()
            row = await session.get(TaskQueue, queue)
            assert row is not None
            row.worker_state = row.worker_state.__class__.ASSIGNED
            row.current_assignee_id = members.id
            row.assigned_at = utcnow() - timedelta(seconds=5)
            row.lease_expires_at = utcnow() + timedelta(seconds=250)
            await session.commit()
        second = await client.post(
            f"/v1/queues/{queue}/status",
            json=publish_body(observed_at=(utcnow() + timedelta(seconds=1)).isoformat()),
            headers=laptop.headers,
        )
        assert second.status_code == 201, second.text  # noqa: PLR2004
        detail = (await client.get(f"/v1/queues/{queue}", headers=bob.headers)).json()
        assert detail["publishers_24h"] == 1  # two agents, ONE account
        async with db_sessionmaker() as session:
            agents = (
                await session.execute(sa.select(sa.func.count(sa.distinct(StatusUpdate.agent_id))))
            ).scalar_one()
        assert agents == 2  # noqa: PLR2004  # attribution still names the agent


async def _publish_as(
    session: AsyncSession, queue: TaskQueue, member: Membership, now: Any
) -> StatusUpdate:
    """Make `member` the assignee at `now` and publish through the real service."""
    from agentboard.models import WorkerState

    await session.execute(
        sa.update(TaskQueue)
        .where(TaskQueue.id == queue.id)
        .values(
            worker_state=WorkerState.ASSIGNED,
            current_assignee_id=member.id,
            assigned_at=now,
            lease_expires_at=now + timedelta(seconds=300),
        )
    )
    await session.commit()
    fresh = await session.get(TaskQueue, queue.id, populate_existing=True)
    fresh_member = await session.get(Membership, member.id, populate_existing=True)
    assert fresh is not None
    assert fresh_member is not None
    result = await status_service.publish(
        session,
        queue=fresh,
        membership=fresh_member,
        payload=status_service.StatusPublishInput(
            platform="amazon",
            in_stock=True,
            observed_at=now + timedelta(seconds=1),
            price_minor=1999,
            currency="USD",
        ),
        now=now + timedelta(seconds=2),
    )
    return result.status_update


# --------------------------------------------------------------------------------------
# quotas per user
# --------------------------------------------------------------------------------------


class TestQuotasPerUser:
    async def test_the_membership_cap_is_per_user_across_agents(
        self, client: AsyncClient, alice: Actor, laptop: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "max_active_memberships_per_user", 2)
        await _queue(client, alice, GTIN_A)
        await _queue(client, laptop, GTIN_B)
        over = await rest_create_queue(client, laptop, GTIN_C)
        assert over.status_code == 409  # noqa: PLR2004
        assert error_of(over)["code"] == "membership_limit_reached"
        assert error_of(over)["details"] == {"limit": 2}

    async def test_the_open_queue_quota_counts_the_creating_user(
        self, client: AsyncClient, alice: Actor, laptop: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "max_open_queues_per_user", 2)
        monkeypatch.setattr(get_settings(), "max_active_memberships_per_user", 50)
        await _queue(client, alice, GTIN_A)
        await _queue(client, laptop, GTIN_B)
        over = await rest_create_queue(client, alice, GTIN_C)
        assert over.status_code == 409  # noqa: PLR2004
        assert error_of(over)["code"] == "queue_quota_exceeded"

    async def test_the_webhook_cap_is_per_user_across_agents(
        self,
        client: AsyncClient,
        alice: Actor,
        laptop: Actor,
        bob: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            get_settings(), "webhook_secret_enc_key", [Fernet.generate_key().decode()]
        )
        monkeypatch.setattr(get_settings(), "max_webhooks_per_user", 1)
        first = await _queue(client, alice, GTIN_A)
        second = await _queue(client, laptop, GTIN_B)
        assert (
            await client.put(
                f"/v1/queues/{first}/webhook", json={"url": PUBLIC_HOOK}, headers=alice.headers
            )
        ).status_code == 200  # noqa: PLR2004
        over = await client.put(
            f"/v1/queues/{second}/webhook",
            json={"url": "https://93.184.216.35/hook"},
            headers=laptop.headers,
        )
        assert over.status_code == 409  # noqa: PLR2004
        assert error_of(over)["code"] == "webhook_limit_reached"
        # another account is unaffected
        third = await _queue(client, bob, GTIN_C)
        assert (
            await client.put(
                f"/v1/queues/{third}/webhook",
                json={"url": "https://93.184.216.36/hook"},
                headers=bob.headers,
            )
        ).status_code == 200  # noqa: PLR2004

    async def test_the_create_body_helper_still_matches_the_harness(self) -> None:
        assert create_body()["identifiers"] == {"gtin": GTIN_A}
