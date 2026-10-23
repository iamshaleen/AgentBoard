"""Behaviour of `api/operations.py` paths the transport tests did not reach (T-104b):
optional webhook registration on create/join (success and refusal), the newest-delivery
summary on `/v1/me`, the `q` bound on browse, and `load_queue(advance=False)`.

Uses the composed app over `httpx.ASGITransport` on the per-test in-memory DB.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import timedelta
from http import HTTPStatus
from typing import Any

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api import operations as ops
from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.errors import QueueNotFound
from agentboard.models import (
    Agent,
    Membership,
    TaskQueue,
    WebhookDeliveryState,
    WebhookSubscription,
)
from tests.api_harness import (
    Actor,
    build_app,
    error_of,
    force_lease_expired,
    make_actor,
    make_client,
    rest_create_queue,
)
from tests.factories import make_status_update, make_webhook_delivery

pytestmark = pytest.mark.asyncio

PUBLIC_IP_HOOK = "https://93.184.216.34/hook"  # IP literal: no DNS, a global address
PRIVATE_HOOK = "https://127.0.0.1/hook"
MAX_Q = 200


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


@pytest.fixture
def encryption_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "webhook_secret_enc_key", [Fernet.generate_key().decode()])


async def _queue(client: AsyncClient, actor: Actor, **kw: Any) -> str:
    response = await rest_create_queue(client, actor, **kw)
    assert response.status_code == HTTPStatus.CREATED, response.text
    return str(response.json()["id"])


class TestWebhookRegisteredWithCreateAndJoin:
    @pytest.mark.usefixtures("encryption_configured")
    async def test_create_with_a_safe_webhook_returns_the_secret_once(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        response = await rest_create_queue(client, alice, webhook={"url": PUBLIC_IP_HOOK})
        assert response.status_code == HTTPStatus.CREATED, response.text
        data = response.json()
        assert data["webhook_secret"].startswith("whsec_")
        assert data["webhook_error"] is None
        me = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0]
        assert me["webhook"]["active"] is True
        assert me["webhook"]["destination_host"] == "93.184.216.34"
        assert data["webhook_secret"] not in str(me)  # never shown again

    @pytest.mark.usefixtures("encryption_configured")
    async def test_join_with_a_safe_webhook_returns_the_secret(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        joined = await client.post(
            f"/v1/queues/{qid}/join",
            json={"ai_model": "test-model", "webhook": {"url": PUBLIC_IP_HOOK}},
            headers=bob.headers,
        )
        assert joined.status_code == HTTPStatus.CREATED, joined.text
        data = joined.json()
        assert data["joined"] is True
        assert data["webhook_secret"].startswith("whsec_")
        assert data["webhook_error"] is None
        listing = await client.get(f"/v1/queues/{qid}/webhook/deliveries", headers=bob.headers)
        assert listing.status_code == HTTPStatus.OK  # bob really has a subscription now

    @pytest.mark.usefixtures("encryption_configured")
    async def test_join_with_an_unsafe_webhook_still_joins_and_reports_why_not(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        joined = await client.post(
            f"/v1/queues/{qid}/join",
            json={"ai_model": "test-model", "webhook": {"url": PRIVATE_HOOK}},
            headers=bob.headers,
        )
        assert joined.status_code == HTTPStatus.CREATED, joined.text
        data = joined.json()
        assert data["joined"] is True
        assert data["webhook_secret"] is None
        assert data["webhook_error"]["code"] == "webhook_url_not_allowed"
        me = (await client.get("/v1/me", headers=bob.headers)).json()["memberships"][0]
        assert me["queue_id"] == qid
        assert me["webhook"] is None  # the refused registration left nothing behind


class TestMeWebhookLastDelivery:
    async def _subscribed(
        self, client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession], alice: Actor
    ) -> tuple[str, str]:
        qid = await _queue(client, alice)
        put = await client.put(
            f"/v1/queues/{qid}/webhook", json={"url": PUBLIC_IP_HOOK}, headers=alice.headers
        )
        assert put.status_code == HTTPStatus.OK, put.text
        async with sessionmaker() as session:
            subscription = (await session.execute(select(WebhookSubscription))).scalar_one()
            return qid, subscription.id

    @pytest.mark.usefixtures("encryption_configured")
    async def test_summary_shows_the_newest_delivery_and_its_last_attempt_time(
        self,
        client: AsyncClient,
        alice: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        qid, subscription_id = await self._subscribed(client, db_sessionmaker, alice)
        now = utcnow()
        attempted = now - timedelta(seconds=30)
        async with db_sessionmaker() as session:
            subscription = await session.get(WebhookSubscription, subscription_id)
            queue = await session.get(TaskQueue, qid)
            membership = (await session.execute(select(Membership))).scalar_one()
            agent = await session.get(Agent, alice.agent_id)
            assert subscription and queue and agent
            old = await make_status_update(session, queue=queue, membership=membership, agent=agent)
            new = await make_status_update(session, queue=queue, membership=membership, agent=agent)
            await make_webhook_delivery(
                session,
                subscription=subscription,
                status_update=old,
                state=WebhookDeliveryState.FAILED,
                created_at=now - timedelta(minutes=10),
                last_attempt_at=now - timedelta(minutes=9),
            )
            await make_webhook_delivery(
                session,
                subscription=subscription,
                status_update=new,
                state=WebhookDeliveryState.DELIVERED,
                created_at=now - timedelta(minutes=1),
                last_attempt_at=attempted,
            )
            await session.commit()
        summary = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0][
            "webhook"
        ]
        assert summary["last_delivery_state"] == "DELIVERED"  # newest row wins, not the failure
        assert summary["last_delivery_at"].startswith(attempted.strftime("%Y-%m-%dT%H:%M:%S"))

    @pytest.mark.usefixtures("encryption_configured")
    async def test_a_delivery_never_attempted_reports_its_creation_time(
        self,
        client: AsyncClient,
        alice: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        qid, subscription_id = await self._subscribed(client, db_sessionmaker, alice)
        created = utcnow() - timedelta(minutes=2)
        async with db_sessionmaker() as session:
            subscription = await session.get(WebhookSubscription, subscription_id)
            queue = await session.get(TaskQueue, qid)
            membership = (await session.execute(select(Membership))).scalar_one()
            agent = await session.get(Agent, alice.agent_id)
            assert subscription and queue and agent
            update = await make_status_update(
                session, queue=queue, membership=membership, agent=agent
            )
            await make_webhook_delivery(
                session, subscription=subscription, status_update=update, created_at=created
            )
            await session.commit()
        summary = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0][
            "webhook"
        ]
        assert summary["last_delivery_state"] == "PENDING"
        assert summary["last_delivery_at"].startswith(created.strftime("%Y-%m-%dT%H:%M:%S"))


class TestBrowseTextQueryBound:
    async def test_q_longer_than_the_bound_is_a_422_naming_the_field(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        too_long = await client.get(
            "/v1/queues", params={"q": "x" * (MAX_Q + 1)}, headers=alice.headers
        )
        assert too_long.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        error = error_of(too_long)
        assert error["code"] == "invalid_request"
        assert error["details"]["field"] == "q"

    async def test_q_at_the_bound_is_accepted(self, client: AsyncClient, alice: Actor) -> None:
        at_bound = await client.get("/v1/queues", params={"q": "x" * MAX_Q}, headers=alice.headers)
        assert at_bound.status_code == HTTPStatus.OK
        assert at_bound.json()["items"] == []


class TestLoadQueueWithoutAdvance:
    async def test_advance_false_returns_the_row_and_leaves_rotation_untouched(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        qid = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        await force_lease_expired(db_sessionmaker, qid)
        async with db_sessionmaker() as session:
            before = (await session.get(TaskQueue, qid)).rotation_version  # type: ignore[union-attr]
        async with db_sessionmaker() as session:
            peeked = await ops.load_queue(session, qid, advance=False)
            assert peeked.id == qid
            assert peeked.rotation_version == before  # nothing advanced
        async with db_sessionmaker() as session:
            advanced = await ops.load_queue(session, qid)  # the default does advance
            assert advanced.rotation_version == before + 1

    async def test_an_unknown_queue_is_queue_not_found_either_way(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        for advance in (True, False):
            async with db_sessionmaker() as session:
                with pytest.raises(QueueNotFound):
                    await ops.load_queue(session, "no-such-queue", advance=advance)
