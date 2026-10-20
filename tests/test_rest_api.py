"""REST API tests (PLAN WP-D required tests): happy path + authz failure for every
endpoint, 401 without a key on EVERY endpoint incl. all GET reads (R1), idempotent create
(201/200 + auto-join, R11), assignee-only publish -> 409 over HTTP (R12), derived
`goal_reached`, flags, pagination, rate limiting, OpenAPI, and real concurrent creates.

Uses the composed app (`create_app()` + `wiring`) over `httpx.ASGITransport`, backed by the
per-test in-memory DB from `conftest.py`; the concurrency test builds a temp-file SQLite
engine because `StaticPool` `:memory:` cannot support real concurrent writers.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncGenerator
from datetime import timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import wiring
from agentboard.api import webhook_bridge
from agentboard.api.schemas import CONTENT_NOTICE
from agentboard.app import create_app
from agentboard.config import Settings, get_settings
from agentboard.db import build_engine, reset_engine_state, utcnow
from agentboard.models import Base, Membership, StatusUpdate, TaskQueue
from agentboard.security.rate_limit import get_default_store
from agentboard.webhooks import sender
from tests.api_harness import (
    GTIN_A,
    GTIN_B,
    GTIN_C,
    PRICE_MINOR,
    Actor,
    build_app,
    create_body,
    error_of,
    force_due,
    force_lease_expired,
    make_actor,
    make_agent_actor,
    make_client,
    publish_body,
    rest_create_queue,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

MIN_V1_ROUTES = 18
TWO_MEMBERS = 2
RACERS = 8
RACE_ROUNDS = 4
PUBLIC_IP_HOOK = "https://93.184.216.34/hook"  # IP literal: no DNS, a global address
GOAL_PRICE = {
    "goal_type": "price_at_or_below",
    "target": {"amount": "300.00", "currency": "USD"},
}
GOAL_PRICE_OUT = {
    "goal_type": "price_at_or_below",
    "target": {"amount": "300.00", "amount_minor": 30000, "currency": "USD"},
}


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


@pytest_asyncio.fixture
async def carol(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "carol")


async def _queue(client: AsyncClient, actor: Actor, gtin: str = GTIN_A, **kw: Any) -> str:
    response = await rest_create_queue(client, actor, gtin, **kw)
    assert response.status_code == HTTPStatus.CREATED, response.text
    return str(response.json()["id"])


async def _count(sessionmaker: async_sessionmaker[AsyncSession], model: Any) -> int:
    async with sessionmaker() as session:
        return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


# --------------------------------------------------------------------------- auth (R1)
class TestAuthRequiredEverywhere:
    """Auth on ALL endpoints except register + healthz, including every GET read."""

    READS = (
        "/v1/me",
        "/v1/queues",
        "/v1/queues/search?task_type=price_watch&gtin=" + GTIN_A,
        "/v1/queues/q1",
        "/v1/queues/q1/status/latest",
        "/v1/queues/q1/status",
    )

    @pytest.mark.parametrize("path", READS)
    async def test_every_read_is_401_without_a_key(self, client: AsyncClient, path: str) -> None:
        response = await client.get(path)
        assert response.status_code == HTTPStatus.UNAUTHORIZED
        assert error_of(response)["code"] == "unauthenticated"

    @pytest.mark.parametrize("path", READS)
    async def test_every_read_is_401_with_a_bad_key(self, client: AsyncClient, path: str) -> None:
        bad = {"Authorization": "Bearer ab_AAAAAAAA_" + "x" * 43}
        response = await client.get(path, headers=bad)
        assert response.status_code == HTTPStatus.UNAUTHORIZED
        assert error_of(response)["code"] == "invalid_key"

    @pytest.mark.parametrize(
        ("method", "path", "body"),
        [
            ("POST", "/v1/queues", create_body()),
            ("POST", "/v1/queues/q1/join", {}),
            ("POST", "/v1/queues/q1/leave", None),
            ("PUT", "/v1/queues/q1/goal", {"goal_type": "watch_only"}),
            ("POST", "/v1/queues/q1/status", publish_body()),
            ("POST", "/v1/status/s1/flag", {"reason": "spam"}),
        ],
    )
    async def test_every_mutation_is_401_without_a_key(
        self, client: AsyncClient, method: str, path: str, body: Any
    ) -> None:
        response = await client.request(method, path, json=body)
        assert response.status_code == HTTPStatus.UNAUTHORIZED
        assert error_of(response)["code"] == "unauthenticated"

    async def test_no_v1_route_is_public_except_the_open_account_paths(self, app: FastAPI) -> None:
        """Sweep every /v1 operation of the OpenAPI document (FastAPI 0.141 keeps included
        routers lazy, so `app.routes` cannot be iterated): no key -> 401. The only open ones
        (DESIGN_ADDENDUM §7.0): sign-up, login and the removed register route (410)."""
        email_paths = {  # §18.10.5: open, and an empty body is a 422, not a 401
            "/v1/auth/verify-email",
            "/v1/auth/email-token/inspect",
            "/v1/auth/password-reset",
            "/v1/auth/password-reset/confirm",
        }
        open_paths = {"/v1/agents/register", "/v1/auth/signup", "/v1/auth/login", *email_paths}
        async with make_client(app) as anon:
            for email_path in sorted(email_paths):
                response = await anon.post(email_path, json={})
                assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, email_path
            swept = 0
            for route_path, operations in app.openapi()["paths"].items():
                if not route_path.startswith("/v1") or route_path in open_paths:
                    continue
                path = route_path.replace("{queue_id}", "q1").replace("{status_id}", "s1")
                for method in operations:
                    response = await anon.request(method.upper(), path)
                    assert response.status_code == HTTPStatus.UNAUTHORIZED, (
                        method,
                        route_path,
                        response.status_code,
                    )
                    swept += 1
            assert swept >= MIN_V1_ROUTES

    async def test_healthz_signup_and_login_need_no_key_and_register_is_gone(
        self, client: AsyncClient
    ) -> None:
        assert (await client.get("/healthz")).status_code == HTTPStatus.OK
        gone = await client.post("/v1/agents/register", json={"display_name": "newbie"})
        assert gone.status_code == HTTPStatus.GONE
        assert error_of(gone)["code"] == "registration_moved"
        signup = await client.post(
            "/v1/auth/signup",
            json={
                "email": "newbie@example.test",
                "password": "correct horse battery staple",
                "create_api_key": True,
            },
        )
        assert signup.status_code == HTTPStatus.CREATED
        key = signup.json()["api_key"]["api_key"]
        me = await client.get("/v1/me", headers={"Authorization": f"Bearer {key}"})
        assert me.status_code == HTTPStatus.OK
        assert me.json()["email"] == "newbie@example.test"
        assert me.json()["display_name"] == "default"  # the agent created at sign-up


# ------------------------------------------------------------------------ create queue
class TestCreateQueue:
    async def test_new_queue_is_201_and_creator_is_auto_joined(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        response = await rest_create_queue(client, alice, goal=GOAL_PRICE)
        assert response.status_code == HTTPStatus.CREATED
        data = response.json()
        assert data["created"] is True
        assert data["membership_created"] is True
        assert data["product_key"] == "gtin:" + GTIN_A.zfill(14)
        assert data["identity_source"] == "gtin"
        assert data["members_count"] == 1
        assert data["membership"]["agent_id"] == alice.agent_id
        assert data["membership"]["active"] is True
        assert data["membership"]["goal"] == GOAL_PRICE_OUT
        # First check is due immediately (S4): the creator is assigned straight away.
        assert data["worker"]["state"] == "ASSIGNED"
        assert data["worker"]["current_assignee_agent_id"] == alice.agent_id
        assert data["links"]["self"] == f"/v1/queues/{data['id']}"
        assert data["links"]["html"] == f"/api/queues/{data['id']}"

    async def test_duplicate_by_a_member_is_200_created_false_and_idempotent(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        first = await rest_create_queue(client, alice, goal=GOAL_PRICE)
        again = await rest_create_queue(client, alice, goal={"goal_type": "in_stock"})
        assert again.status_code == HTTPStatus.OK
        data = again.json()
        assert data["created"] is False
        assert data["id"] == first.json()["id"]
        assert data["membership_created"] is False
        assert data["members_count"] == 1
        # R11: existing member's goal is left unchanged; supplied goal ignored.
        assert data["membership"]["goal"]["goal_type"] == "price_at_or_below"

    async def test_duplicate_by_a_non_member_joins_them(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        first = await rest_create_queue(client, alice)
        second = await rest_create_queue(client, bob, goal={"goal_type": "any_promo"})
        assert second.status_code == HTTPStatus.OK
        data = second.json()
        assert data["created"] is False
        assert data["id"] == first.json()["id"]
        assert data["membership_created"] is True
        assert data["members_count"] == TWO_MEMBERS
        assert data["membership"]["goal"]["goal_type"] == "any_promo"

    async def test_equivalent_identifier_spellings_resolve_to_one_queue(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        """UPC-A (12) and GTIN-13 forms of the same barcode -> the same canonical key."""
        upc_a = GTIN_A[1:]  # 12-digit UPC-A form of the same code
        one = await client.post(
            "/v1/queues", json=create_body(upc_a, identifiers={"upc": upc_a}), headers=alice.headers
        )
        two = await rest_create_queue(client, bob, GTIN_A)
        assert one.status_code == HTTPStatus.CREATED
        assert two.status_code == HTTPStatus.OK
        assert one.json()["id"] == two.json()["id"]

    async def test_weak_identity_is_422(self, client: AsyncClient, alice: Actor) -> None:
        response = await client.post(
            "/v1/queues",
            json=create_body(identifiers={"brand": "Sony"}),
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(response)["code"] == "weak_identity"

    async def test_invalid_gtin_is_422(self, client: AsyncClient, alice: Actor) -> None:
        response = await client.post(
            "/v1/queues",
            json=create_body(identifiers={"gtin": "0027242920263"}),
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(response)["code"] == "invalid_gtin"

    @pytest.mark.parametrize(
        "overrides",
        [
            {"check_interval_seconds": 5},  # below the 30s minimum
            {"goal": {"goal_type": "price_at_or_below"}},  # target required
            {"goal": {"goal_type": "in_stock", "target": {"amount_minor": 1, "currency": "USD"}}},
            {"goal": {"goal_type": "watch_only", "bogus": 1}},  # unknown field
            {"asin": "B09XS7JWHH"},  # unknown top-level field
            {"identifiers": {"gtin": GTIN_A, "asin": "B09XS7JWHH"}},  # ASIN is not identity
        ],
    )
    async def test_invalid_bodies_are_422_invalid_request(
        self, client: AsyncClient, alice: Actor, overrides: dict[str, Any]
    ) -> None:
        response = await client.post(
            "/v1/queues", json=create_body(**overrides), headers=alice.headers
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
        assert error_of(response)["code"] == "invalid_request"

    @pytest.mark.parametrize(
        ("overrides", "code"),
        [
            ({"task_type": "Bad Type!"}, "invalid_task_type"),
            ({"task_type": "deal_watch"}, "invalid_task_type"),  # not in TASK_TYPES_ALLOWED
            ({"title": ""}, "invalid_text"),
            ({"title": "<b>x</b>"}, "invalid_text"),
        ],
    )
    async def test_policy_rejections_have_their_own_codes(
        self, client: AsyncClient, alice: Actor, overrides: dict[str, Any], code: str
    ) -> None:
        response = await client.post(
            "/v1/queues", json=create_body(**overrides), headers=alice.headers
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
        assert error_of(response)["code"] == code
        assert "<b>" not in response.text  # the offending input is never echoed

    async def test_lease_is_ignored_and_the_interval_is_a_clamped_vote(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        settings = get_settings()
        data = (
            await rest_create_queue(client, alice, check_interval_seconds=60, lease_seconds=12)
        ).json()
        assert data["check_interval_seconds"] == settings.queue_min_interval_seconds
        assert data["lease_seconds"] >= settings.queue_min_lease_seconds
        assert data["membership"]["requested_interval_seconds"] == (
            settings.queue_min_interval_seconds
        )

    async def test_duplicate_create_ignores_title_and_lease(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        first = (await rest_create_queue(client, alice, title="Original")).json()
        again = await rest_create_queue(
            client, bob, title="Totally different", lease_seconds=10, check_interval_seconds=86400
        )
        assert again.status_code == HTTPStatus.OK
        data = again.json()
        assert data["title"] == "Original"  # immutable, first creator's label
        assert data["lease_seconds"] == first["lease_seconds"]  # nobody sets the lease
        assert data["created"] is False

    async def test_unsafe_webhook_does_not_fail_the_create(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        """The queue + membership are real even if the optional webhook is refused; the
        refusal is reported in `webhook_error` (registration can be retried via PUT)."""
        response = await rest_create_queue(client, alice, webhook={"url": "https://127.0.0.1/hook"})
        assert response.status_code == HTTPStatus.CREATED
        data = response.json()
        assert data["webhook_secret"] is None
        assert data["webhook_error"]["code"] in {
            "webhook_url_not_allowed",
            "webhook_encryption_not_configured",
        }


# ------------------------------------------------------------------- browse and search
class TestBrowseAndSearch:
    async def test_browse_lists_and_filters(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(get_settings(), "task_types_allowed", ["price_watch", "deal_watch"])
        q1 = await _queue(client, alice, GTIN_A, title="Headphones")
        q2 = await _queue(client, bob, GTIN_B, title="Kettle", task_type="deal_watch")
        everything = (await client.get("/v1/queues", headers=alice.headers)).json()
        assert {item["id"] for item in everything["items"]} == {q1, q2}
        assert everything["next_cursor"] is None

        by_type = (
            await client.get("/v1/queues?task_type=deal_watch", headers=alice.headers)
        ).json()
        assert [item["id"] for item in by_type["items"]] == [q2]
        by_text = (await client.get("/v1/queues?q=headphone", headers=alice.headers)).json()
        assert [item["id"] for item in by_text["items"]] == [q1]
        by_state = (await client.get("/v1/queues?state=ASSIGNED", headers=alice.headers)).json()
        assert {item["id"] for item in by_state["items"]} == {q1, q2}
        assert (await client.get("/v1/queues?state=IDLE", headers=alice.headers)).json()[
            "items"
        ] == []

    async def test_browse_pagination_walks_every_queue_once(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        ids = [await _queue(client, alice, g) for g in (GTIN_A, GTIN_B, GTIN_C)]
        seen: list[str] = []
        cursor: str | None = None
        for _ in range(5):
            url = "/v1/queues?limit=1" + (f"&cursor={cursor}" if cursor else "")
            page = (await client.get(url, headers=alice.headers)).json()
            seen.extend(item["id"] for item in page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
        assert sorted(seen) == sorted(ids)

    async def test_browse_rejects_bad_limit_and_cursor(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        assert (
            await client.get("/v1/queues?limit=0", headers=alice.headers)
        ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert (
            await client.get("/v1/queues?limit=101", headers=alice.headers)
        ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        bad = await client.get("/v1/queues?cursor=!!!notacursor", headers=alice.headers)
        assert bad.status_code == HTTPStatus.BAD_REQUEST
        assert error_of(bad)["code"] == "invalid_cursor"

    async def test_search_exact_match_and_miss(self, client: AsyncClient, alice: Actor) -> None:
        qid = await _queue(client, alice, GTIN_A)
        hit = await client.get(
            f"/v1/queues/search?task_type=price_watch&ean={GTIN_A}", headers=alice.headers
        )
        assert hit.status_code == HTTPStatus.OK
        assert hit.json()["queue"]["id"] == qid
        miss = await client.get(
            f"/v1/queues/search?task_type=price_watch&gtin={GTIN_B}", headers=alice.headers
        )
        assert miss.status_code == HTTPStatus.OK
        assert miss.json()["queue"] is None
        assert miss.json()["content_notice"] == CONTENT_NOTICE

    async def test_search_errors(self, client: AsyncClient, alice: Actor) -> None:
        weak = await client.get("/v1/queues/search?task_type=price_watch", headers=alice.headers)
        assert weak.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(weak)["code"] == "weak_identity"
        no_type = await client.get(f"/v1/queues/search?gtin={GTIN_A}", headers=alice.headers)
        assert no_type.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


# ------------------------------------------------------------------------- queue detail
class TestGetQueue:
    async def test_detail_has_worker_members_and_latest_status(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue(client, alice)
        detail = (await client.get(f"/v1/queues/{qid}", headers=alice.headers)).json()
        assert detail["id"] == qid
        assert detail["members_count"] == 1
        assert detail["latest_status"] is None
        assert detail["worker"]["state"] == "ASSIGNED"

        await client.post(f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers)
        detail = (await client.get(f"/v1/queues/{qid}", headers=alice.headers)).json()
        assert detail["latest_status"]["platform"] == "amazon"
        assert detail["worker"]["state"] == "IDLE"

    async def test_non_members_can_read_detail(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        assert (
            await client.get(f"/v1/queues/{qid}", headers=bob.headers)
        ).status_code == HTTPStatus.OK

    async def test_unknown_queue_is_404(self, client: AsyncClient, alice: Actor) -> None:
        response = await client.get("/v1/queues/nope", headers=alice.headers)
        assert response.status_code == HTTPStatus.NOT_FOUND
        error = error_of(response)
        assert error["code"] == "queue_not_found"
        assert error["details"] == {"queue_id": "nope"}


# ---------------------------------------------------------------- join / leave / goal
class TestMembership:
    async def test_join_leave_rejoin(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        qid = await _queue(client, alice)
        joined = await client.post(
            f"/v1/queues/{qid}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=bob.headers,
        )
        assert joined.status_code == HTTPStatus.CREATED
        assert joined.json()["joined"] is True
        assert joined.json()["membership"]["goal"]["goal_type"] == "in_stock"
        assert (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()[
            "members_count"
        ] == TWO_MEMBERS

        again = await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        assert again.status_code == HTTPStatus.OK
        assert again.json()["joined"] is False

        left = await client.post(f"/v1/queues/{qid}/leave", headers=bob.headers)
        assert left.status_code == HTTPStatus.OK
        assert left.json() == {"ok": True}
        assert (await client.get(f"/v1/queues/{qid}", headers=alice.headers)).json()[
            "members_count"
        ] == 1

        # Rejoining inside REJOIN_COOLDOWN_SECONDS is refused (BL-1): 409 + Retry-After.
        refused = await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        assert refused.status_code == HTTPStatus.CONFLICT
        assert error_of(refused)["code"] == "rejoin_cooldown"
        assert int(refused.headers["Retry-After"]) >= 1
        assert error_of(refused)["details"]["queue_id"] == qid

        monkeypatch.setattr(get_settings(), "rejoin_cooldown_seconds", 0)
        rejoined = await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        assert rejoined.status_code == HTTPStatus.CREATED
        assert rejoined.json()["joined"] is True

    async def test_join_unknown_queue_is_404(self, client: AsyncClient, alice: Actor) -> None:
        response = await client.post(
            "/v1/queues/nope/join", json={"ai_model": "test-model"}, headers=alice.headers
        )
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert error_of(response)["code"] == "queue_not_found"

    async def test_join_with_inconsistent_goal_is_422(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.post(
            f"/v1/queues/{qid}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "price_at_or_below"}},
            headers=bob.headers,
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(response)["code"] == "invalid_request"

    async def test_leave_requires_active_membership(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        stranger = await client.post(f"/v1/queues/{qid}/leave", headers=bob.headers)
        assert stranger.status_code == HTTPStatus.FORBIDDEN
        assert error_of(stranger)["code"] == "not_a_member"
        assert (
            await client.post(f"/v1/queues/{qid}/leave", headers=alice.headers)
        ).status_code == HTTPStatus.OK
        second = await client.post(f"/v1/queues/{qid}/leave", headers=alice.headers)
        assert second.status_code == HTTPStatus.FORBIDDEN

    async def test_assignee_leaving_reassigns_and_counts_a_miss(
        self, client: AsyncClient, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        assert (
            await client.post(f"/v1/queues/{qid}/leave", headers=alice.headers)
        ).status_code == HTTPStatus.OK
        detail = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id
        async with db_sessionmaker() as session:
            misses = {
                row[0]: row[1]
                for row in (
                    await session.execute(
                        select(Membership.agent_id, Membership.consecutive_misses)
                    )
                ).all()
            }
        # Vacating the current turn is a miss (no free exit, BL-1); the other member is clean.
        assert misses == {alice.agent_id: 1, bob.agent_id: 0}

    async def test_set_goal(self, client: AsyncClient, alice: Actor) -> None:
        qid = await _queue(client, alice)
        response = await client.put(
            f"/v1/queues/{qid}/goal", json=GOAL_PRICE, headers=alice.headers
        )
        assert response.status_code == HTTPStatus.OK
        assert response.json()["membership"]["goal"] == GOAL_PRICE_OUT

    async def test_set_goal_decimal_amount_round_trips_with_both_forms(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        """DESIGN_ADDENDUM §18.2: `amount` in -> `amount` + `amount_minor` out."""
        qid = await _queue(client, alice)
        response = await client.put(
            f"/v1/queues/{qid}/goal",
            json={
                "goal_type": "price_at_or_below",
                "target": {"amount": "250.00", "currency": "USD"},
            },
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.OK, response.text
        assert response.json()["membership"]["goal"]["target"] == {
            "amount": "250.00",
            "amount_minor": 25000,
            "currency": "USD",
        }

    async def test_set_goal_legacy_amount_minor_still_works(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.put(
            f"/v1/queues/{qid}/goal",
            json={
                "goal_type": "price_at_or_below",
                "target": {"amount_minor": 25000, "currency": "USD"},
            },
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.OK, response.text
        assert response.json()["membership"]["goal"]["target"]["amount"] == "250.00"

    @pytest.mark.parametrize(
        ("target", "code", "reason"),
        [
            (
                {"amount": "250.00", "amount_minor": 25000, "currency": "USD"},
                "invalid_amount",
                "amount_xor_amount_minor",
            ),
            ({"currency": "USD"}, "invalid_amount", "amount_xor_amount_minor"),
            ({"amount": "$250", "currency": "USD"}, "invalid_amount", "format"),
            ({"amount": -1, "currency": "USD"}, "invalid_amount", "negative"),
            ({"amount": "250.001", "currency": "USD"}, "invalid_amount", "too_many_decimals"),
            ({"amount": "1000000000.01", "currency": "USD"}, "invalid_amount", "too_large"),
            ({"amount": "250.00", "currency": "ZZZ"}, "invalid_currency", None),
        ],
    )
    async def test_set_goal_bad_amount_is_a_typed_422(
        self,
        client: AsyncClient,
        alice: Actor,
        target: dict[str, Any],
        code: str,
        reason: str | None,
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.put(
            f"/v1/queues/{qid}/goal",
            json={"goal_type": "price_at_or_below", "target": target},
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
        error = error_of(response)
        assert error["code"] == code
        assert (error.get("details") or {}).get("reason") == reason

    async def test_set_goal_authz_and_validation(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        stranger = await client.put(
            f"/v1/queues/{qid}/goal", json={"goal_type": "in_stock"}, headers=bob.headers
        )
        assert stranger.status_code == HTTPStatus.FORBIDDEN
        assert error_of(stranger)["code"] == "not_a_member"
        missing = await client.put(
            "/v1/queues/nope/goal", json={"goal_type": "in_stock"}, headers=alice.headers
        )
        assert missing.status_code == HTTPStatus.NOT_FOUND
        bad = await client.put(
            f"/v1/queues/{qid}/goal", json={"goal_type": "price_at_or_below"}, headers=alice.headers
        )
        assert bad.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(bad)["code"] == "invalid_request"


# ------------------------------------------------------------------------------ publish
class TestPublish:
    async def test_assignee_publishes_with_attribution(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.post(
            f"/v1/queues/{qid}/status",
            json=publish_body(promo_code="SAVE10", platform="  Amazon "),
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.CREATED
        update = response.json()["status_update"]
        assert update["platform"] == "amazon"  # normalised
        assert update["price_minor"] == PRICE_MINOR
        assert update["promo_code"] == "SAVE10"
        assert update["is_scheduled"] is True
        publisher = update["publisher"]
        assert (publisher["agent_id"], publisher["display_name"]) == (alice.agent_id, "default")
        assert publisher["queue_publish_count"] == 1
        assert publisher["registered_at"].endswith("Z")
        assert update["flags_count"] == 0
        assert update["disputed"] is False
        assert update["verification"] == "unverified"
        assert update["observed_age_seconds"] >= 0
        assert response.json()["replayed"] is False

    async def test_non_assignee_gets_409_and_nothing_is_written(
        self, client: AsyncClient, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)  # alice holds the lease
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        response = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=bob.headers
        )
        assert response.status_code == HTTPStatus.CONFLICT
        error = error_of(response)
        assert error["code"] == "not_your_turn"
        assert await _count(db_sessionmaker, StatusUpdate) == 0

    async def test_second_publish_in_the_same_window_is_409(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue(client, alice)
        assert (
            await client.post(
                f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
            )
        ).status_code == HTTPStatus.CREATED
        again = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
        )
        assert again.status_code == HTTPStatus.CONFLICT
        assert error_of(again)["code"] == "not_your_turn"

    async def test_non_member_publish_is_403(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=bob.headers
        )
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert error_of(response)["code"] == "not_a_member"

    async def test_publish_to_unknown_queue_is_404(self, client: AsyncClient, alice: Actor) -> None:
        response = await client.post(
            "/v1/queues/nope/status", json=publish_body(), headers=alice.headers
        )
        assert response.status_code == HTTPStatus.NOT_FOUND

    async def test_expired_lease_reassigns_and_the_late_worker_gets_409(
        self, client: AsyncClient, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        """FR-7 over HTTP: a lapsed lease moves to the next member; the late one is refused."""
        qid = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        await force_lease_expired(db_sessionmaker, qid)
        late = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
        )
        assert late.status_code == HTTPStatus.CONFLICT
        assert error_of(late)["code"] == "not_your_turn"
        detail = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id
        ok = await client.post(f"/v1/queues/{qid}/status", json=publish_body(), headers=bob.headers)
        assert ok.status_code == HTTPStatus.CREATED

    async def test_rotation_moves_to_the_next_member_after_a_window(
        self, client: AsyncClient, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        await client.post(f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers)
        idle = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
        assert idle["worker"]["state"] == "IDLE"
        await force_due(db_sessionmaker, qid)
        assigned = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
        assert assigned["worker"]["current_assignee_agent_id"] == bob.agent_id

    async def test_client_supplied_is_scheduled_is_refused_and_nothing_written(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.post(
            f"/v1/queues/{qid}/status",
            json=publish_body(is_scheduled=False),
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(response)["code"] == "invalid_request"
        assert await _count(db_sessionmaker, StatusUpdate) == 0

    @pytest.mark.parametrize(
        ("overrides", "code"),
        [
            ({"observed_at": (utcnow() - timedelta(days=3)).isoformat()}, "stale_observation"),
            ({"observed_at": (utcnow() + timedelta(hours=2)).isoformat()}, "stale_observation"),
            ({"currency": None}, "currency_mismatch"),
            ({"price_minor": None, "currency": None}, "invalid_request"),  # in stock needs a price
            ({"currency": "ZZZ"}, "invalid_currency"),
            ({"price_minor": None, "price": "$279.99"}, "invalid_amount"),
            ({"price_minor": None, "price": "279.999"}, "invalid_amount"),
            ({"price": "279.99"}, "invalid_amount"),  # both price and price_minor
            ({"price_minor": None, "price": "279.99", "currency": None}, "currency_mismatch"),
            ({"promo_code": "bad code!"}, "invalid_text"),
            ({"source_url": "ftp://example.com/x"}, "invalid_source_url"),
            ({"platform": "not a platform!"}, "invalid_text"),
            ({"observed_at": "2026-09-29T12:00:00"}, "invalid_request"),  # naive datetime
            ({"price_minor": -1}, "invalid_request"),
            ({"in_stock": "yes"}, "invalid_request"),
        ],
    )
    async def test_sanity_failures_are_422_with_specific_codes(
        self,
        client: AsyncClient,
        alice: Actor,
        db_sessionmaker: Any,
        overrides: dict[str, Any],
        code: str,
    ) -> None:
        qid = await _queue(client, alice)
        response = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(**overrides), headers=alice.headers
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
        assert error_of(response)["code"] == code
        assert await _count(db_sessionmaker, StatusUpdate) == 0

    async def test_out_of_stock_needs_no_price(self, client: AsyncClient, alice: Actor) -> None:
        qid = await _queue(client, alice)
        response = await client.post(
            f"/v1/queues/{qid}/status",
            json=publish_body(price_minor=None, currency=None, in_stock=False),
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.CREATED
        assert response.json()["status_update"]["price_minor"] is None


# ---------------------------------------------------------------- latest status / history
class TestReadStatus:
    async def test_latest_derives_goal_reached_per_reader(
        self, client: AsyncClient, alice: Actor, bob: Actor, carol: Actor
    ) -> None:
        qid = await _queue(
            client,
            alice,
            goal={
                "goal_type": "price_at_or_below",
                "target": {"amount_minor": 30000, "currency": "USD"},
            },
        )
        await client.post(
            f"/v1/queues/{qid}/join",
            json={
                "ai_model": "test-model",
                "goal": {
                    "goal_type": "price_at_or_below",
                    "target": {"amount_minor": 20000, "currency": "USD"},
                },
            },
            headers=bob.headers,
        )
        await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
        )  # $279.99

        for actor, expected in ((alice, True), (bob, False), (carol, None)):
            latest = await client.get(f"/v1/queues/{qid}/status/latest", headers=actor.headers)
            assert latest.status_code == HTTPStatus.OK
            body = latest.json()
            assert body["status_update"]["price_minor"] == PRICE_MINOR
            assert body["goal_reached"] is expected, actor.name  # carol is not a member

    async def test_latest_before_any_publish(self, client: AsyncClient, alice: Actor) -> None:
        qid = await _queue(client, alice)
        response = await client.get(f"/v1/queues/{qid}/status/latest", headers=alice.headers)
        assert response.status_code == HTTPStatus.OK
        body = response.json()
        assert body["status_update"] is None
        assert body["latest_by_platform"] == []
        assert body["goal_reached"] is None
        assert body["goal_status"] == "watch_only"  # alice has no goal (watch_only)
        assert body["goal_evidence_status_id"] is None
        assert body["content_notice"] == CONTENT_NOTICE

    async def test_latest_and_history_404_for_unknown_queue(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        for path in ("/v1/queues/nope/status/latest", "/v1/queues/nope/status"):
            response = await client.get(path, headers=alice.headers)
            assert response.status_code == HTTPStatus.NOT_FOUND
            assert error_of(response)["code"] == "queue_not_found"

    async def test_history_is_newest_first_and_paginates(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)
        posted = []
        for price in (30000, 29000, 28000):
            response = await client.post(
                f"/v1/queues/{qid}/status",
                json=publish_body(price_minor=price),
                headers=alice.headers,
            )
            assert response.status_code == HTTPStatus.CREATED
            posted.append(response.json()["status_update"]["id"])
            await force_due(db_sessionmaker, qid)  # next window opens; alice is re-assigned
            await client.get(f"/v1/queues/{qid}", headers=alice.headers)

        page1 = (await client.get(f"/v1/queues/{qid}/status?limit=2", headers=alice.headers)).json()
        assert [item["id"] for item in page1["items"]] == [posted[2], posted[1]]
        assert page1["next_cursor"]
        page2 = (
            await client.get(
                f"/v1/queues/{qid}/status?limit=2&cursor={page1['next_cursor']}",
                headers=alice.headers,
            )
        ).json()
        assert [item["id"] for item in page2["items"]] == [posted[0]]
        assert page2["next_cursor"] is None

        bad = await client.get(f"/v1/queues/{qid}/status?cursor=%%%", headers=alice.headers)
        assert bad.status_code in {HTTPStatus.BAD_REQUEST, HTTPStatus.UNPROCESSABLE_ENTITY}


# ------------------------------------------------------------------------------- flags
class TestFlags:
    async def _published(
        self, client: AsyncClient, alice: Actor, *members: Actor
    ) -> tuple[str, str]:
        qid = await _queue(client, alice)
        for member in members:
            await client.post(
                f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=member.headers
            )
        response = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
        )
        return qid, str(response.json()["status_update"]["id"])

    async def test_member_flags_once_and_dispute_threshold(
        self, client: AsyncClient, alice: Actor, bob: Actor, carol: Actor
    ) -> None:
        _qid, sid = await self._published(client, alice, bob, carol)
        first = await client.post(
            f"/v1/status/{sid}/flag",
            json={"reason": "wrong_price", "note": "It was $299"},
            headers=bob.headers,
        )
        assert first.status_code == HTTPStatus.CREATED
        assert first.json() == {
            "ok": True,
            "flags_count": 1,
            "disputed": False,
            "dispute_threshold": 2,
        }
        dupe = await client.post(
            f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=bob.headers
        )
        assert dupe.status_code == HTTPStatus.CONFLICT
        assert error_of(dupe)["code"] == "already_flagged"
        second = await client.post(
            f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=carol.headers
        )
        assert second.json() == {
            "ok": True,
            "flags_count": 2,
            "disputed": True,
            "dispute_threshold": 2,
        }

    async def test_flags_show_up_on_the_status(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid, sid = await self._published(client, alice, bob)
        await client.post(f"/v1/status/{sid}/flag", json={"reason": "other"}, headers=bob.headers)
        latest = (await client.get(f"/v1/queues/{qid}/status/latest", headers=alice.headers)).json()
        assert latest["status_update"]["flags_count"] == 1

    async def test_non_member_cannot_flag(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        _qid, sid = await self._published(client, alice)
        response = await client.post(
            f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=bob.headers
        )
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert error_of(response)["code"] == "not_a_member"

    async def test_unknown_status_is_404_and_bad_reason_is_422(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        missing = await client.post(
            "/v1/status/nope/flag", json={"reason": "spam"}, headers=alice.headers
        )
        assert missing.status_code == HTTPStatus.NOT_FOUND
        assert error_of(missing)["code"] == "status_not_found"
        _qid, sid = await self._published(client, alice, bob)
        bad = await client.post(
            f"/v1/status/{sid}/flag", json={"reason": "because"}, headers=bob.headers
        )
        assert bad.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


# ------------------------------------------------------------------------- rate limits
class TestRateLimit:
    async def test_reads_are_rate_limited_per_agent_with_retry_after(
        self, client: AsyncClient, alice: Actor, bob: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 2)
        for _ in range(2):
            assert (
                await client.get("/v1/queues", headers=alice.headers)
            ).status_code == HTTPStatus.OK
        limited = await client.get("/v1/queues", headers=alice.headers)
        assert limited.status_code == HTTPStatus.TOO_MANY_REQUESTS
        assert error_of(limited)["code"] == "rate_limited"
        assert int(limited.headers["Retry-After"]) >= 1
        # Buckets are per agent: bob is unaffected.
        assert (await client.get("/v1/queues", headers=bob.headers)).status_code == HTTPStatus.OK

    async def test_create_queue_is_rate_limited(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_create_queue_per_hour", 1)
        assert (await rest_create_queue(client, alice)).status_code == HTTPStatus.CREATED
        assert (
            await rest_create_queue(client, alice, GTIN_B)
        ).status_code == HTTPStatus.TOO_MANY_REQUESTS

    async def test_one_request_consumes_exactly_one_token(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Route + queue-loading dependency share one rate-limit callable (no double count)."""
        qid = await _queue(client, alice)
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 3)
        get_default_store().reset()
        for _ in range(3):
            assert (
                await client.get(f"/v1/queues/{qid}", headers=alice.headers)
            ).status_code == HTTPStatus.OK
        assert (
            await client.get(f"/v1/queues/{qid}", headers=alice.headers)
        ).status_code == HTTPStatus.TOO_MANY_REQUESTS


# ----------------------------------------------------------------------------- OpenAPI
class TestOpenApi:
    async def test_openapi_generates_and_lists_every_rest_operation(
        self, client: AsyncClient
    ) -> None:
        response = await client.get("/openapi.json")
        assert response.status_code == HTTPStatus.OK
        paths = response.json()["paths"]
        expected = {
            ("post", "/v1/agents/register"),
            ("get", "/v1/me"),
            ("get", "/v1/queues"),
            ("get", "/v1/queues/search"),
            ("post", "/v1/queues"),
            ("get", "/v1/queues/{queue_id}"),
            ("post", "/v1/queues/{queue_id}/join"),
            ("post", "/v1/queues/{queue_id}/leave"),
            ("put", "/v1/queues/{queue_id}/goal"),
            ("get", "/v1/queues/{queue_id}/status/latest"),
            ("get", "/v1/queues/{queue_id}/status"),
            ("post", "/v1/queues/{queue_id}/status"),
            ("post", "/v1/status/{status_id}/flag"),
            ("put", "/v1/queues/{queue_id}/preferences"),
            ("put", "/v1/queues/{queue_id}/webhook"),
            ("delete", "/v1/queues/{queue_id}/webhook"),
            ("get", "/v1/queues/{queue_id}/webhook/deliveries"),
            ("post", "/v1/me/keys/rotate"),
            ("post", "/v1/me/deactivate"),
        }
        actual = {(method, path) for path, ops in paths.items() for method in ops}
        assert expected <= actual
        assert ("get", "/healthz") in actual


# ------------------------------------------------------------------------- concurrency
class TestConcurrentCreates:
    async def test_parallel_creates_yield_one_queue_one_created_true(self, tmp_path: Path) -> None:
        """FR-4 over HTTP with real concurrent writers: N agents race to create the same
        task on a temp-file SQLite DB -> exactly one row and exactly one `created: true`;
        every caller is auto-joined to that one queue."""
        engine = build_engine(Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'race.db'}"))
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessionmaker = async_sessionmaker(bind=engine, expire_on_commit=False)
        try:
            app = build_app(sessionmaker)
            actors = [await make_actor(sessionmaker, f"racer-{i}") for i in range(8)]
            async with make_client(app) as client:
                responses = await asyncio.gather(
                    *(rest_create_queue(client, actor) for actor in actors)
                )
            assert [r.status_code for r in responses].count(HTTPStatus.CREATED) == 1, [
                (r.status_code, r.text[:120]) for r in responses
            ]
            assert all(r.status_code in {HTTPStatus.OK, HTTPStatus.CREATED} for r in responses)
            assert sum(1 for r in responses if r.json()["created"]) == 1
            assert len({r.json()["id"] for r in responses}) == 1
            async with sessionmaker() as session:
                assert (
                    await session.execute(select(func.count()).select_from(TaskQueue))
                ).scalar_one() == 1
                active = (
                    await session.execute(
                        select(func.count())
                        .select_from(Membership)
                        .where(Membership.active.is_(True))
                    )
                ).scalar_one()
                assert active == len(actors)
        finally:
            await engine.dispose()


# --------------------------------------------------------------------- v1.1 contract
class TestAgentLifecycle:
    async def test_rotate_key_is_gone_and_does_not_touch_the_key(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        """K-25: one bot rotating the shared key would break all of the account's bots."""
        response = await client.post("/v1/me/keys/rotate", headers=alice.headers)
        assert response.status_code == HTTPStatus.GONE
        assert error_of(response)["code"] == "use_account_page"
        assert "api_key" not in response.text
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == HTTPStatus.OK

    async def test_deactivate_needs_the_agent_header_then_only_that_agent_goes(
        self, client: AsyncClient, alice: Actor, bob: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)  # alice's `default` agent holds the lease
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        laptop = await make_agent_actor(db_sessionmaker, alice, "laptop")
        # S8: a header-less bot must not irreversibly disable the shared `default` agent
        nameless = await client.post(
            "/v1/me/deactivate", json={"confirm": True}, headers=alice.headers
        )
        assert nameless.status_code == HTTPStatus.BAD_REQUEST
        assert error_of(nameless)["code"] == "agent_header_required"
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == HTTPStatus.OK

        named = {**alice.headers, "X-AgentBoard-Agent": "default"}
        unconfirmed = await client.post("/v1/me/deactivate", json={"confirm": False}, headers=named)
        assert unconfirmed.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == HTTPStatus.OK

        done = await client.post("/v1/me/deactivate", json={"confirm": True}, headers=named)
        assert done.status_code == HTTPStatus.OK
        assert done.json() == {"ok": True}
        gone = await client.get("/v1/me", headers=alice.headers)
        assert gone.status_code == HTTPStatus.FORBIDDEN
        assert error_of(gone)["code"] == "agent_disabled"
        # ...but the account and its other agents are unaffected
        assert (await client.get("/v1/me", headers=laptop.headers)).status_code == HTTPStatus.OK
        # Alice's default agent left every queue it held and the turn passed to bob.
        detail = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
        assert detail["members_count"] == 1
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id

    async def test_me_paginated_rate_limited_aware_datetimes(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        for gtin in (GTIN_A, GTIN_B, GTIN_C):
            await _queue(client, alice, gtin)
        page = (await client.get("/v1/me?limit=2", headers=alice.headers)).json()
        assert len(page["memberships"]) == TWO_MEMBERS
        assert page["next_cursor"]
        rest = (
            await client.get(f"/v1/me?limit=2&cursor={page['next_cursor']}", headers=alice.headers)
        ).json()
        assert len(rest["memberships"]) == 1
        assert rest["next_cursor"] is None
        seen = {m["queue_id"] for m in page["memberships"] + rest["memberships"]}
        assert len(seen) == 3  # noqa: PLR2004
        for membership in page["memberships"]:
            assert membership["joined_at"].endswith("Z")  # aware UTC, never naive
        assert page["content_notice"] == CONTENT_NOTICE
        for bad in ("limit=0", "limit=101"):
            response = await client.get(f"/v1/me?{bad}", headers=alice.headers)
            assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        cursor = await client.get("/v1/me?cursor=%%%", headers=alice.headers)
        assert (cursor.status_code, error_of(cursor)["code"]) == (400, "invalid_cursor")

        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 1)
        get_default_store().reset()
        assert (await client.get("/v1/me", headers=bob.headers)).status_code == HTTPStatus.OK
        limited = await client.get("/v1/me", headers=bob.headers)
        assert limited.status_code == HTTPStatus.TOO_MANY_REQUESTS
        assert int(limited.headers["Retry-After"]) >= 1

    async def test_me_membership_details_webhook_and_queue_summary(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            get_settings(), "webhook_secret_enc_key", [Fernet.generate_key().decode()]
        )
        qid = await _queue(client, alice, goal=GOAL_PRICE, title="Kettle")
        before = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0]
        assert before["queue_id"] == qid
        assert before["goal_type"] == "price_at_or_below"  # flat field kept for v1.0/v1.1 readers
        assert before["goal"] == GOAL_PRICE_OUT
        assert (before["left_at"], before["consecutive_misses"], before["publish_count"]) == (
            None,
            0,
            0,
        )
        assert before["quarantined_until"] is None
        assert before["requested_interval_seconds"] is None  # no vote cast at create
        assert before["webhook"] is None
        assert before["queue"] == {
            "title": "Kettle",
            "product_key": "gtin:" + GTIN_A.zfill(14),
            "archived": False,
        }
        assert before["untrusted_fields"] == ["queue.title", "holder_agent_name"]
        assert (before["holder_agent_id"], before["holder_agent_name"], before["held_by_me"]) == (
            alice.agent_id,
            "default",
            True,
        )

        put = await client.put(
            f"/v1/queues/{qid}/webhook", json={"url": PUBLIC_IP_HOOK}, headers=alice.headers
        )
        assert put.status_code == HTTPStatus.OK, put.text
        after = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"][0]
        summary = after["webhook"]
        assert (summary["active"], summary["consecutive_failures"]) == (True, 0)
        assert summary["disabled_reason"] is None
        assert summary["destination_host"] == "93.184.216.34"
        assert summary["last_delivery_state"] is None
        # No URL, no secret anywhere in /v1/me.
        assert PUBLIC_IP_HOOK not in str(after)
        assert put.json()["webhook_secret"] not in str(after)


class TestPreferences:
    async def test_preferences_endpoint_changes_effective_interval(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        first = await client.put(
            f"/v1/queues/{qid}/preferences",
            json={"check_interval_seconds": 3000},
            headers=alice.headers,
        )
        assert first.status_code == HTTPStatus.OK, first.text
        body = first.json()
        assert body["membership"]["requested_interval_seconds"] == 3000  # noqa: PLR2004
        # Votes are alice 3000 and bob (default 900): the lower median is 900.
        assert body["effective"]["check_interval_seconds"] == 900  # noqa: PLR2004
        second = await client.put(
            f"/v1/queues/{qid}/preferences",
            json={"check_interval_seconds": 3600},
            headers=bob.headers,
        )
        assert second.json()["effective"]["check_interval_seconds"] == 3000  # noqa: PLR2004
        detail = (await client.get(f"/v1/queues/{qid}", headers=alice.headers)).json()
        assert detail["check_interval_seconds"] == 3000  # noqa: PLR2004
        cleared = await client.put(
            f"/v1/queues/{qid}/preferences",
            json={"check_interval_seconds": None},
            headers=alice.headers,
        )
        assert cleared.json()["membership"]["requested_interval_seconds"] is None

    async def test_preferences_authz_and_validation(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid = await _queue(client, alice)
        stranger = await client.put(
            f"/v1/queues/{qid}/preferences",
            json={"check_interval_seconds": 600},
            headers=bob.headers,
        )
        assert (stranger.status_code, error_of(stranger)["code"]) == (403, "not_a_member")
        missing = await client.put(
            "/v1/queues/nope/preferences",
            json={"check_interval_seconds": 600},
            headers=alice.headers,
        )
        assert missing.status_code == HTTPStatus.NOT_FOUND
        too_small = await client.put(
            f"/v1/queues/{qid}/preferences",
            json={"check_interval_seconds": 5},
            headers=alice.headers,
        )
        assert too_small.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


class TestReadContract:
    async def _published(self, client: AsyncClient, alice: Actor, bob: Actor) -> tuple[str, str]:
        qid = await _queue(client, alice, goal=GOAL_PRICE)
        await client.post(
            f"/v1/queues/{qid}/join",
            json={"ai_model": "test-model", "goal": GOAL_PRICE},
            headers=bob.headers,
        )
        response = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
        )
        return qid, str(response.json()["status_update"]["id"])

    async def test_untrusted_fields_and_content_notice_on_every_read(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid, _sid = await self._published(client, alice, bob)
        gtin = f"gtin={GTIN_A}"
        responses = {
            "browse": await client.get("/v1/queues", headers=bob.headers),
            "search": await client.get(
                f"/v1/queues/search?task_type=price_watch&{gtin}", headers=bob.headers
            ),
            "detail": await client.get(f"/v1/queues/{qid}", headers=bob.headers),
            "latest": await client.get(f"/v1/queues/{qid}/status/latest", headers=bob.headers),
            "history": await client.get(f"/v1/queues/{qid}/status", headers=bob.headers),
            "create": await rest_create_queue(client, bob),
            "me": await client.get("/v1/me", headers=bob.headers),
        }
        for name, response in responses.items():
            assert response.status_code in {HTTPStatus.OK, HTTPStatus.CREATED}, (
                name,
                response.text,
            )
            assert response.json()["content_notice"] == CONTENT_NOTICE, name
        queue_items = [
            responses["browse"].json()["items"][0],
            responses["search"].json()["queue"],
            responses["create"].json(),
        ]
        for queue in queue_items:
            assert queue["untrusted_fields"] == ["title", "worker.current_assignee_name"]
        assert responses["detail"].json()["untrusted_fields"] == [  # §18.3.7, §18.4
            "title",
            "worker.current_assignee_name",
            "worker.next_assignee.agent_name",
            "consensus_round.proposer.agent_name",
            "consensus_round.current_evaluator.agent_name",
            "consensus_round.current_evaluators[].agent_name",
            "consensus_round.next_evaluator.agent_name",
            "consensus_round.votes[].agent_name",
        ]
        statuses = [
            responses["detail"].json()["latest_status"],
            responses["latest"].json()["status_update"],
            responses["history"].json()["items"][0],
        ]
        for status_update in statuses:
            assert status_update["untrusted_fields"] == [
                "platform",
                "promo_code",
                "promo_description",
                "platform_ref",
                "source_url",
                "publisher.display_name",
            ]
        publish = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
        )
        assert publish.status_code in {HTTPStatus.CREATED, HTTPStatus.CONFLICT}

    async def test_content_notice_matches_the_webhook_notice(self) -> None:
        # REST keeps JSON booleans (== true); the webhook body is agent-facing and says == Y (G.6).
        assert CONTENT_NOTICE.replace("== true", "== Y") == sender.CONTENT_NOTICE

    async def test_latest_exposes_goal_status_verification_latest_by_platform(
        self, client: AsyncClient, alice: Actor, bob: Actor, carol: Actor
    ) -> None:
        qid, sid = await self._published(client, alice, bob)
        alice_view = (
            await client.get(f"/v1/queues/{qid}/status/latest", headers=alice.headers)
        ).json()
        assert alice_view["goal_reached"] is True  # her own observation
        assert alice_view["goal_status"] == "met"
        assert alice_view["goal_evidence_status_id"] == sid
        # bob's goal is also met by the price, but nobody corroborated it: never a purchase signal.
        bob_view = (await client.get(f"/v1/queues/{qid}/status/latest", headers=bob.headers)).json()
        assert bob_view["goal_reached"] is None
        assert bob_view["goal_status"] == "unverified"
        outsider = (
            await client.get(f"/v1/queues/{qid}/status/latest", headers=carol.headers)
        ).json()
        assert (outsider["goal_reached"], outsider["goal_status"]) == (None, "not_a_member")
        assert isinstance(bob_view["latest_by_platform"], list)
        assert [u["platform"] for u in bob_view["latest_by_platform"]] == ["amazon"]
        update = bob_view["status_update"]
        assert update["verification"] == "unverified"
        assert update["corroborated_by"] is None
        assert update["disputed_at"] is None
        assert update["observed_age_seconds"] >= 0

    async def test_publisher_registered_at_and_publish_count(
        self, client: AsyncClient, alice: Actor, bob: Actor
    ) -> None:
        qid, _sid = await self._published(client, alice, bob)
        latest = (await client.get(f"/v1/queues/{qid}/status/latest", headers=bob.headers)).json()
        publisher = latest["status_update"]["publisher"]
        assert publisher["agent_id"] == alice.agent_id
        assert publisher["registered_at"].endswith("Z")
        assert publisher["queue_publish_count"] == 1
        queue = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
        assert queue["publishers_24h"] == 1


class TestConcurrentAdvance:
    async def test_racing_requests_advance_a_due_queue_once_and_never_500(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """Many requests race to lazily advance the same due queue (independent SQLite
        connections on a temp-file DB, through the real ASGI stack). Every one is a 2xx --
        no `database is locked`, no 500 -- and each round advances the queue exactly once:
        one assignee, `rotation_version` up by one (the losers see the winner's commit
        instead of repeating it)."""
        members = [await make_actor(file_sessionmaker, f"racer-{i}") for i in range(RACERS)]
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            qid = await _queue(client, members[0])
            for member in members[1:]:
                joined = await client.post(
                    f"/v1/queues/{qid}/join",
                    json={"ai_model": "test-model"},
                    headers=member.headers,
                )
                assert joined.status_code in {HTTPStatus.OK, HTTPStatus.CREATED}, joined.text
            for round_no in range(RACE_ROUNDS):
                async with file_sessionmaker() as session:
                    queue = await session.get(TaskQueue, qid)
                    assert queue is not None
                    before = queue.rotation_version
                if round_no == 0:  # IDLE and due: the assignee publishes, the window is up
                    published = await client.post(
                        f"/v1/queues/{qid}/status", json=publish_body(), headers=members[0].headers
                    )
                    assert published.status_code == HTTPStatus.CREATED, published.text
                    await force_due(file_sessionmaker, qid)
                    before += 1  # the publish itself moved the queue to IDLE
                else:  # ASSIGNED with an expired lease
                    await force_lease_expired(file_sessionmaker, qid)
                responses = await asyncio.gather(
                    *(
                        client.get(f"/v1/queues/{qid}", headers=member.headers)
                        for member in members
                        for _ in range(2)
                    )
                )
                failed = [(r.status_code, r.text[:160]) for r in responses if not r.is_success]
                assert not failed, failed
                async with file_sessionmaker() as session:
                    queue = await session.get(TaskQueue, qid)
                    assert queue is not None
                    assert queue.rotation_version == before + 1, (round_no, before)
                    assert queue.current_assignee_id is not None


class TestPublishContract:
    async def test_idempotency_key_header_replay_200(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        qid = await _queue(client, alice)
        body = publish_body()
        headers = {**alice.headers, "Idempotency-Key": "retry-1"}
        first = await client.post(f"/v1/queues/{qid}/status", json=body, headers=headers)
        assert first.status_code == HTTPStatus.CREATED
        assert first.json()["replayed"] is False
        again = await client.post(f"/v1/queues/{qid}/status", json=body, headers=headers)
        assert again.status_code == HTTPStatus.OK
        assert again.json()["replayed"] is True
        assert again.json()["status_update"]["id"] == first.json()["status_update"]["id"]
        assert await _count(db_sessionmaker, StatusUpdate) == 1
        changed = await client.post(
            f"/v1/queues/{qid}/status", json=publish_body(price_minor=1), headers=headers
        )
        assert (changed.status_code, error_of(changed)["code"]) == (409, "idempotency_key_reused")
        bad_key = await client.post(
            f"/v1/queues/{qid}/status",
            json=body,
            headers={**alice.headers, "Idempotency-Key": "not valid!"},
        )
        assert bad_key.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    async def test_publish_request_does_not_fan_out_inline(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """BL-11: the request only wakes the worker after the commit; fan-out is the worker's."""
        from agentboard.api import webhook_bridge

        woken: list[str] = []

        async def forbidden(*_a: Any, **_k: Any) -> Any:
            raise AssertionError("the publish request must not fan out")

        monkeypatch.setattr(sender, "enqueue_deliveries", forbidden)
        monkeypatch.setattr(sender, "fan_out_pending", forbidden)
        monkeypatch.setattr(webhook_bridge, "wake", lambda: woken.append("wake"))
        qid = await _queue(client, alice)
        headers = {**alice.headers, "Idempotency-Key": "k-1"}
        body = publish_body()
        first = await client.post(f"/v1/queues/{qid}/status", json=body, headers=headers)
        assert first.status_code == HTTPStatus.CREATED
        assert woken == ["wake"]
        replay = await client.post(f"/v1/queues/{qid}/status", json=body, headers=headers)
        assert replay.status_code == HTTPStatus.OK
        assert woken == ["wake"]  # a replay changes nothing, so it wakes nothing

    async def test_disputing_flag_wakes_the_worker(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        carol: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        woken: list[str] = []
        monkeypatch.setattr(webhook_bridge, "wake", lambda: woken.append("wake"))
        qid = await _queue(client, alice)
        for member in (bob, carol):
            await client.post(
                f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=member.headers
            )
        sid = (
            await client.post(
                f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
            )
        ).json()["status_update"]["id"]
        woken.clear()
        await client.post(f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=bob.headers)
        assert woken == []  # one flag is below the threshold
        second = await client.post(
            f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=carol.headers
        )
        assert second.json()["disputed"] is True
        assert woken == ["wake"]


class TestWebhookRoutes:
    async def test_set_list_delete_roundtrip_and_authz(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            get_settings(), "webhook_secret_enc_key", [Fernet.generate_key().decode()]
        )
        qid = await _queue(client, alice)
        url = f"/v1/queues/{qid}/webhook"
        assert (await client.delete(url, headers=alice.headers)).status_code == HTTPStatus.NOT_FOUND
        put = await client.put(url, json={"url": PUBLIC_IP_HOOK}, headers=alice.headers)
        assert put.status_code == HTTPStatus.OK, put.text
        assert put.json()["webhook_secret"].startswith("whsec_")
        listing = await client.get(f"{url}/deliveries", headers=alice.headers)
        assert listing.status_code == HTTPStatus.OK
        assert listing.json() == {"items": [], "next_cursor": None}
        for method in ("PUT", "DELETE", "GET"):
            path = url + ("/deliveries" if method == "GET" else "")
            denied = await client.request(
                method,
                path,
                json={"url": PUBLIC_IP_HOOK} if method == "PUT" else None,
                headers=bob.headers,
            )
            assert (denied.status_code, error_of(denied)["code"]) == (403, "not_a_member"), method
        unknown = await client.put(
            "/v1/queues/nope/webhook", json={"url": PUBLIC_IP_HOOK}, headers=alice.headers
        )
        assert unknown.status_code == HTTPStatus.NOT_FOUND
        assert (
            await client.delete(url, headers=alice.headers)
        ).status_code == HTTPStatus.NO_CONTENT
        again = await client.delete(url, headers=alice.headers)
        assert (again.status_code, error_of(again)["code"]) == (404, "webhook_not_found")


# ---------------------------------------------------------------------------- wiring
class _FakeTask:
    """Stands in for `RotationTicker` / `WebhookWorker` / `MaintenanceTask` handles."""

    def __init__(self, log: list[str], name: str) -> None:
        self._log = log
        self._name = name

    async def stop(self) -> None:
        self._log.append(f"stop:{self._name}")


class TestWiring:
    async def test_lifespan_starts_and_stops_background_tasks_and_mcp(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        log: list[str] = []
        seen: dict[str, Any] = {}

        def fake_start(name: str) -> Any:
            def start(sessionmaker: Any, *_args: Any, **_kw: Any) -> _FakeTask:
                seen[name] = sessionmaker
                log.append(f"start:{name}")
                return _FakeTask(log, name)

            return start

        monkeypatch.setattr("agentboard.rotation.tick.start", fake_start("tick"))
        monkeypatch.setattr("agentboard.webhooks.delivery_worker.start", fake_start("worker"))
        monkeypatch.setattr("agentboard.maintenance.start", fake_start("maintenance"))
        app = build_app(db_sessionmaker)
        alice = await make_actor(db_sessionmaker)
        async with app.router.lifespan_context(app), make_client(app) as client:
            assert log == ["start:tick", "start:worker", "start:maintenance"]
            assert seen == dict.fromkeys(("tick", "worker", "maintenance"), db_sessionmaker)
            # The MCP session manager is running for the app's lifetime.
            response = await client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                headers={"Accept": "application/json, text/event-stream", **alice.headers},
            )
            assert response.status_code == HTTPStatus.OK
        # Reverse order on shutdown.
        assert log[3:] == ["stop:maintenance", "stop:worker", "stop:tick"]

    async def test_real_background_tasks_start_and_stop_cleanly(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        app = build_app(db_sessionmaker)
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0.05)  # let the loops run one pass over the empty DB

    async def test_default_lifespan_creates_the_schema_on_a_fresh_database(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'fresh.db'}")
        get_settings.cache_clear()
        reset_engine_state()
        try:
            app = create_app()
            async with app.router.lifespan_context(app), make_client(app) as client:
                signup = await client.post(
                    "/v1/auth/signup",
                    json={"email": "first@example.test", "password": "correct horse battery"},
                )
                assert signup.status_code == HTTPStatus.CREATED  # tables exist
        finally:
            monkeypatch.undo()
            get_settings.cache_clear()
            reset_engine_state()

    async def test_feature_import_error_crashes_startup(self) -> None:
        """CR-8: a feature module that fails to import must fail startup instead of the
        route silently disappearing. Run in a fresh interpreter so the poisoned import
        cannot leak into this process."""
        script = (
            "import sys\n"
            "sys.modules['agentboard.api.status'] = None  # any import of it raises ImportError\n"
            "from agentboard.app import create_app\n"
            "create_app()\n"
        )
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr_bytes = await asyncio.wait_for(process.communicate(), timeout=120)
        stderr = stderr_bytes.decode()
        assert process.returncode != 0
        assert "agentboard.api.status" in stderr
        assert "ImportError" in stderr or "ModuleNotFoundError" in stderr

    async def test_every_feature_is_registered_statically(
        self, client: AsyncClient, app: FastAPI
    ) -> None:
        assert wiring.ROUTERS  # one tuple of imported routers, no path strings
        for name in ("_load", "_maybe_await", "_preserve_exception_headers"):
            assert not hasattr(wiring, name), name  # guarded loading + wrapper are gone
        assert "/v1/queues" in app.openapi()["paths"]
        assert (await client.get("/")).status_code == HTTPStatus.OK  # the console is mounted
