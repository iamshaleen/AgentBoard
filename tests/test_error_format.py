"""The §12.3 error envelope on every failure path, over REST *and* MCP (PLAN WP-D):
`{"error": {"code", "message", "details"?, "request_id"}}`, the exception -> status/code
mapping table, header propagation (`Retry-After`), and no leakage of internals.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import AsyncGenerator
from http import HTTPStatus
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import errors
from agentboard.api import errors as api_errors
from agentboard.api import operations as ops
from agentboard.api import schemas as api_schemas
from agentboard.api.errors import WebhookNotFound, error_parts
from agentboard.api.schemas import StatusPublishBody
from agentboard.config import get_settings
from agentboard.models import GoalType
from agentboard.schemas.errors import ErrorEnvelope
from agentboard.services import status_service
from tests.api_harness import (
    Actor,
    build_app,
    make_actor,
    make_client,
    publish_body,
    rest_create_queue,
    running_mcp,
)
from tests.test_mcp_tools import Mcp

pytestmark = pytest.mark.asyncio

KNOWN_DOMAIN_EXCEPTIONS = 30  # `agentboard.errors` classes today; more is fine, fewer is not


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


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


def assert_envelope(
    response: httpx.Response, status: HTTPStatus, code: str, *, header: bool = True
) -> dict[str, Any]:
    """Assert the exact §12.3 shape; returns the `error` object."""
    assert response.status_code == status, response.text
    payload = response.json()
    assert set(payload) == {"error"}, payload  # never FastAPI's default {"detail": ...}
    error: dict[str, Any] = payload["error"]
    assert set(error) <= {"code", "message", "details", "request_id"}, error
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert error["message"]
    assert error.get("details") is None or isinstance(error["details"], dict)
    assert error["request_id"], error
    if header:  # WP-A: an unhandled-500 response bypasses the request-id middleware
        assert error["request_id"] == response.headers["X-Request-Id"]
    assert "Traceback" not in response.text
    ErrorEnvelope.model_validate(payload)  # the shared wire model accepts it
    return error


# ----------------------------------------------------------------------- mapping table
class TestMappingTable:
    @pytest.mark.parametrize(
        ("exc", "status", "code"),
        [
            (errors.WeakIdentity(), 422, "weak_identity"),
            (errors.InvalidGtin(), 422, "invalid_gtin"),
            (errors.InvalidQueueConfig("x"), 422, "invalid_request"),
            (errors.InvalidGoal("x"), 422, "invalid_request"),
            (errors.StaleObservation("too_old"), 422, "stale_observation"),
            (errors.StaleObservation("in_future"), 422, "stale_observation"),
            (errors.CurrencyMismatch(), 422, "currency_mismatch"),
            (errors.InvalidCurrency(), 422, "invalid_currency"),
            (errors.InvalidText("title", "markup"), 422, "invalid_text"),
            (errors.InvalidTaskType(["price_watch"]), 422, "invalid_task_type"),
            (errors.NotAMember(), 403, "not_a_member"),
            (errors.QueueNotFound(), 404, "queue_not_found"),
            (errors.StatusNotFound(), 404, "status_not_found"),
            (WebhookNotFound(), 404, "webhook_not_found"),
            (errors.NotYourTurn(), 409, "not_your_turn"),
            (errors.LeaseExpired(), 409, "lease_expired"),
            (errors.AlreadyFlagged(), 409, "already_flagged"),
            (errors.IdempotencyKeyReused(), 409, "idempotency_key_reused"),
            (errors.RejoinCooldown("q", 30), 409, "rejoin_cooldown"),
            (errors.InvalidCursor(), 400, "invalid_cursor"),
            (errors.RateLimited(3), 429, "rate_limited"),
        ],
    )
    async def test_domain_exception_maps_to_status_and_code(
        self, exc: Exception, status: int, code: str
    ) -> None:
        parts = error_parts(exc)
        assert parts is not None
        assert (parts.status_code, parts.code) == (status, code)

    async def test_every_domain_error_class_is_mapped_by_type(self) -> None:
        """Guard: any `DomainError` subclass (shared errors table, webhook errors, local
        ones) is rendered from its own attributes, whatever its message says."""
        classes = [
            cls
            for _, cls in inspect.getmembers(errors, inspect.isclass)
            if issubclass(cls, errors.DomainError) and cls is not errors.DomainError
        ]
        assert len(classes) >= KNOWN_DOMAIN_EXCEPTIONS
        for cls in classes:
            assert issubclass(cls, errors.DomainError)
            assert cls.code
            assert 400 <= cls.status_code <= 599  # noqa: PLR2004

    async def test_mapping_by_type_not_message(self) -> None:
        """The same message text under different types yields each type's own code, and a
        message that merely *looks* like another code's text changes nothing."""
        assert error_parts(errors.InvalidGtin("observed_at is too old")).code == "invalid_gtin"  # type: ignore[union-attr]
        assert (
            error_parts(errors.StaleObservation("too_old", "price and currency both")).code  # type: ignore[union-attr]
            == "stale_observation"
        )
        parts = error_parts(errors.InvalidRequest("queue not found"))
        assert parts is not None
        assert (parts.code, parts.status_code) == ("invalid_request", 422)

    async def test_removed_codes_absent(self) -> None:
        removed = {
            "webhooks_unavailable",
            "already_a_member",
            "no_assignable_member",
            "ssrf_blocked",
            "webhook_host_unresolvable",
        }
        codes = {
            cls.code
            for _, cls in inspect.getmembers(errors, inspect.isclass)
            if issubclass(cls, errors.DomainError)
        }
        assert not removed & codes
        for module in (ops, api_errors, api_schemas):
            source = inspect.getsource(module)
            for code in removed:
                assert code not in source, (module.__name__, code)

    async def test_unknown_exceptions_are_not_mapped(self) -> None:
        assert error_parts(RuntimeError("boom")) is None

    async def test_error_parts_understands_http_exceptions(self) -> None:
        coded = HTTPException(
            status_code=429,
            detail={"code": "rate_limited", "message": "slow", "details": {"a": 1}},
            headers={"Retry-After": "3"},
        )
        parts = error_parts(coded)
        assert parts is not None
        assert (parts.status_code, parts.code, parts.message, parts.details) == (
            429,
            "rate_limited",
            "slow",
            {"a": 1},
        )
        assert parts.headers == {"Retry-After": "3"}
        plain = error_parts(HTTPException(status_code=403, detail="nope"))
        assert plain is not None
        assert (plain.status_code, plain.message) == (403, "nope")

    async def test_validation_error_never_echoes_input(self) -> None:
        with pytest.raises(ValidationError) as raised:
            StatusPublishBody.model_validate(
                {"platform": "a", "in_stock": "definitely-secret-value", "observed_at": "x"}
            )
        parts = error_parts(raised.value)
        assert parts is not None
        assert parts.code == "invalid_request"
        assert "definitely-secret-value" not in json.dumps(parts.details)


# ------------------------------------------------------------------------- REST envelope
class TestRestEnvelope:
    async def test_401_missing_and_invalid_key(self, client: AsyncClient) -> None:
        assert_envelope(await client.get("/v1/queues"), HTTPStatus.UNAUTHORIZED, "unauthenticated")
        bad = {"Authorization": "Bearer ab_AAAAAAAA_" + "z" * 43}
        assert_envelope(
            await client.get("/v1/queues", headers=bad), HTTPStatus.UNAUTHORIZED, "invalid_key"
        )
        malformed = {"Authorization": "Basic abc"}
        assert_envelope(
            await client.get("/v1/queues", headers=malformed),
            HTTPStatus.UNAUTHORIZED,
            "unauthenticated",
        )

    async def test_403_404_409_422(
        self,
        client: AsyncClient,
        alice: Actor,
        bob: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        created = await rest_create_queue(client, alice)
        qid = created.json()["id"]
        await client.post(
            f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )

        assert_envelope(
            await client.get("/v1/queues/nope", headers=alice.headers),
            HTTPStatus.NOT_FOUND,
            "queue_not_found",
        )
        assert_envelope(
            await client.post(
                "/v1/status/nope/flag", json={"reason": "spam"}, headers=alice.headers
            ),
            HTTPStatus.NOT_FOUND,
            "status_not_found",
        )
        carol = await make_actor(db_sessionmaker, "carol")
        assert_envelope(
            await client.post(f"/v1/queues/{qid}/leave", headers=carol.headers),
            HTTPStatus.FORBIDDEN,
            "not_a_member",
        )
        turn = assert_envelope(
            await client.post(f"/v1/queues/{qid}/status", json=publish_body(), headers=bob.headers),
            HTTPStatus.CONFLICT,
            "not_your_turn",
        )
        assert turn["message"]
        sid = (
            await client.post(
                f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
            )
        ).json()["status_update"]["id"]
        await client.post(f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=bob.headers)
        assert_envelope(
            await client.post(
                f"/v1/status/{sid}/flag", json={"reason": "spam"}, headers=bob.headers
            ),
            HTTPStatus.CONFLICT,
            "already_flagged",
        )
        assert_envelope(
            await client.get("/v1/queues/search?task_type=price_watch", headers=alice.headers),
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "weak_identity",
        )
        invalid = assert_envelope(
            await client.post(
                "/v1/queues",
                json={"ai_model": "test-model", "task_type": "price_watch"},
                headers=alice.headers,
            ),
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "invalid_request",
        )
        assert isinstance(invalid["details"]["errors"], list)

    async def test_lease_expired_409_when_the_guard_is_lost(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`lease_expired` is only reachable through a race (the lazy rotation advance
        reassigns lapsed leases first), so simulate the service losing its guard."""
        qid = (await rest_create_queue(client, alice)).json()["id"]

        async def lost_guard(*_args: Any, **_kwargs: Any) -> Any:
            raise errors.LeaseExpired

        monkeypatch.setattr(status_service, "publish", lost_guard)
        error = assert_envelope(
            await client.post(
                f"/v1/queues/{qid}/status", json=publish_body(), headers=alice.headers
            ),
            HTTPStatus.CONFLICT,
            "lease_expired",
        )
        assert error["details"] is None

    async def test_400_bad_cursor(self, client: AsyncClient, alice: Actor) -> None:
        assert_envelope(
            await client.get("/v1/queues?cursor=@@@", headers=alice.headers),
            HTTPStatus.BAD_REQUEST,
            "invalid_cursor",
        )

    async def test_429_carries_retry_after_and_details(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 1)
        await client.get("/v1/queues", headers=alice.headers)
        response = await client.get("/v1/queues", headers=alice.headers)
        error = assert_envelope(response, HTTPStatus.TOO_MANY_REQUESTS, "rate_limited")
        assert int(response.headers["Retry-After"]) >= 1
        assert error["details"]["retry_after_seconds"] == int(response.headers["Retry-After"])

    async def test_500_is_generic_and_leaks_nothing(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("db password is hunter2 at /var/secret")

        monkeypatch.setattr(ops, "browse_queues", boom)
        response = await client.get("/v1/queues", headers=alice.headers)
        assert_envelope(response, HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error", header=False)
        assert "hunter2" not in response.text
        assert "/var/secret" not in response.text

    async def test_413_oversize_body_and_routing_errors_use_the_envelope(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        big = "x" * (get_settings().max_request_body_bytes + 1)
        assert_envelope(
            await client.post(
                "/v1/queues", content=big, headers=alice.headers, json={"ai_model": "test-model"}
            ),
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            "request_too_large",
        )
        assert_envelope(await client.get("/v1/nowhere"), HTTPStatus.NOT_FOUND, "not_found")
        assert_envelope(
            await client.delete("/v1/queues", headers=alice.headers),
            HTTPStatus.METHOD_NOT_ALLOWED,
            "method_not_allowed",
        )

    async def test_incoming_request_id_is_echoed_in_the_envelope(self, client: AsyncClient) -> None:
        response = await client.get("/v1/queues", headers={"X-Request-Id": "req_from_caller_123"})
        error = assert_envelope(response, HTTPStatus.UNAUTHORIZED, "unauthenticated")
        assert error["request_id"] == "req_from_caller_123"


# -------------------------------------------------------------------------- MCP envelope
class TestMcpEnvelope:
    async def test_mcp_errors_have_the_same_envelope_and_a_request_id(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        mcp = Mcp(client)
        cases = [
            (mcp.call("whoami"), "unauthenticated"),
            (mcp.call("get_queue", {"queue_id": "nope"}, alice), "queue_not_found"),
            (mcp.call("get_queue", {}, alice), "invalid_request"),
            (mcp.call("search_queue", {"task_type": "price_watch"}, alice), "weak_identity"),
            (
                mcp.call("search_queue", {"task_type": "price_watch", "gtin": "1"}, alice),
                "invalid_gtin",
            ),
        ]
        for pending, code in cases:
            result = await pending
            assert result.is_error
            model = ErrorEnvelope.model_validate(result.data)
            assert model.error.code == code
            assert model.error.request_id
            assert model.error.message

    async def test_creating_with_a_goal_type_enum_error_is_invalid_request(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        result = await Mcp(client).call(
            "set_goal", {"queue_id": "q", "goal_type": GoalType.WATCH_ONLY.value + "x"}, alice
        )
        assert result.error["code"] == "invalid_request"
