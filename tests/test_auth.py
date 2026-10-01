"""Tests for `agentboard.security.auth` + `agentboard.api.agents`
(ARCHITECTURE §10, §12.1; DESIGN_ADDENDUM §18.1.3; PLAN WP-B required tests). Account/agent-header/
session-token behaviour is in `test_accounts_auth.py`; this file keeps the API-key basics.

Per PLAN's "Testing method (R10)" for WP-B (it does not own `wiring.py`/`app.py`):
builds a **local `FastAPI()`** in this module and `include_router(agents.router)`
rather than the composed app, plus a couple of throwaway routes to exercise
`require_agent`/`require_member` directly.

Covers: valid/invalid/malformed/missing key -> 401; disabled user -> 401, disabled agent ->
403; constant-time compare is actually used; `require_member` 200 for an active member,
403 `not_a_member` for a non-member and for an inactive (left) membership; the removed
`POST /v1/agents/register` / `POST /v1/me/keys/rotate` answer 410 and never log a key.

T6 additions (DESIGN_ADDENDUM §7.3): failed authentication is metered per client IP
(`429` + `Retry-After`, SEC-13 b) and every failure is logged as a structured
`auth.failed` event that never contains the key (SEC-7 / CR-5); `require_agent` stays
callable directly (MCP tool calls).
"""

from __future__ import annotations

import hmac
import json
import logging
from collections.abc import AsyncGenerator, Iterator
from typing import Annotated, Any
from unittest.mock import patch

import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api.agents import router as agents_router
from agentboard.app import configure_edge
from agentboard.config import Settings, get_settings
from agentboard.db import get_session
from agentboard.errors import RateLimited
from agentboard.logging import JsonFormatter
from agentboard.models import Membership
from agentboard.security.api_keys import generate_api_key, hash_api_key
from agentboard.security.auth import (
    AuthError,
    MissingCredentials,
    Principal,
    require_agent,
    require_member,
    to_http_exception,
)
from agentboard.security.rate_limit import get_default_store
from tests.factories import make_agent, make_membership, make_queue, make_user

pytestmark = pytest.mark.asyncio

_HTTP_422 = 422
#: Either the typed domain code or the generic request-validation code is acceptable.
_INVALID_INPUT_CODES = {"invalid_text", "invalid_request"}


def _build_app(sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    app = FastAPI()
    app.include_router(agents_router)

    @app.get("/protected")
    async def protected(
        principal: Annotated[Principal, Depends(require_agent)],
    ) -> dict[str, str | None]:
        return {"agent_id": principal.agent_id, "user_id": principal.user_id}

    @app.get("/v1/queues/{queue_id}/member-only")
    async def member_only(
        membership: Annotated[Membership, Depends(require_member)],
    ) -> dict[str, str]:
        return {"membership_id": membership.id}

    async def _override_get_session() -> AsyncGenerator[AsyncSession, None]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = _override_get_session
    return app


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    get_default_store().reset()
    return _build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


class TestRequireAgent:
    async def test_missing_authorization_header_401(self, client: AsyncClient) -> None:
        response = await client.get("/protected")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"]["code"] == "unauthenticated"

    async def test_malformed_header_not_bearer_401(self, client: AsyncClient) -> None:
        response = await client.get("/protected", headers={"Authorization": "Basic abc123"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"]["code"] == "unauthenticated"

    async def test_malformed_header_no_scheme_401(self, client: AsyncClient) -> None:
        response = await client.get("/protected", headers={"Authorization": "just-a-token"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_malformed_key_shape_401(self, client: AsyncClient) -> None:
        # Well-formed `Bearer <token>` but the token itself isn't `ab_<prefix>_<secret>`.
        response = await client.get("/protected", headers={"Authorization": "Bearer not-a-key"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"]["code"] == "unauthenticated"

    async def test_unknown_key_prefix_401(self, client: AsyncClient) -> None:
        generated = generate_api_key()  # never persisted -> unknown prefix
        response = await client.get(
            "/protected", headers={"Authorization": f"Bearer {generated.full_key}"}
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"]["code"] == "invalid_key"

    async def test_wrong_secret_for_known_prefix_401(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        await make_agent(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        await db_session.commit()
        forged = f"ab_{generated.key_prefix}_wrong-secret-value-not-the-real-one"
        response = await client.get("/protected", headers={"Authorization": f"Bearer {forged}"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"]["code"] == "invalid_key"

    async def test_valid_key_resolves_agent_200(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        await db_session.commit()
        response = await client.get(
            "/protected", headers={"Authorization": f"Bearer {generated.full_key}"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {"agent_id": agent.id, "user_id": agent.user_id}

    async def test_disabled_user_401(self, client: AsyncClient, db_session: AsyncSession) -> None:
        """A disabled account's key is refused like an unknown key (reason `disabled`)."""
        generated = generate_api_key()
        user = await make_user(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash, disabled=True
        )
        await make_agent(db_session, user=user, name="default")
        await db_session.commit()
        response = await client.get(
            "/protected", headers={"Authorization": f"Bearer {generated.full_key}"}
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"]["code"] == "invalid_key"

    async def test_disabled_agent_403_but_the_users_other_agents_still_work(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """§18.1.3: the key itself still works for the user's other agents."""
        generated = generate_api_key()
        user = await make_user(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        await make_agent(db_session, user=user, name="default", disabled=True)
        other = await make_agent(db_session, user=user, name="laptop")
        await db_session.commit()
        bearer = {"Authorization": f"Bearer {generated.full_key}"}
        refused = await client.get("/protected", headers=bearer)
        assert refused.status_code == status.HTTP_403_FORBIDDEN
        assert refused.json()["detail"]["code"] == "agent_disabled"
        assert refused.json()["detail"]["details"] == {"agent_name": "default"}
        fine = await client.get("/protected", headers={**bearer, "X-AgentBoard-Agent": "laptop"})
        assert fine.status_code == status.HTTP_200_OK
        assert fine.json()["agent_id"] == other.id

    async def test_pepper_changes_the_stored_hash(self) -> None:
        """Sanity check the pepper is actually mixed into the hash (not ignored)."""
        generated = generate_api_key(pepper=None)
        peppered_hash = hash_api_key(generated.full_key, pepper="a-server-pepper")
        assert peppered_hash != generated.key_hash

    async def test_constant_time_compare_is_used(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """PLAN WP-B required test: "constant-time compare used"."""
        generated = generate_api_key()
        await make_agent(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        await db_session.commit()
        with patch(
            "agentboard.security.api_keys.hmac.compare_digest", wraps=hmac.compare_digest
        ) as spy:
            response = await client.get(
                "/protected", headers={"Authorization": f"Bearer {generated.full_key}"}
            )
        assert response.status_code == status.HTTP_200_OK
        spy.assert_called_once()


class TestRequireMember:
    async def test_active_member_200(self, client: AsyncClient, db_session: AsyncSession) -> None:
        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        await db_session.commit()

        response = await client.get(
            f"/v1/queues/{queue.id}/member-only",
            headers={"Authorization": f"Bearer {generated.full_key}"},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {"membership_id": membership.id}

    async def test_non_member_403(self, client: AsyncClient, db_session: AsyncSession) -> None:
        generated = generate_api_key()
        await make_agent(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        queue = await make_queue(db_session)
        await db_session.commit()

        response = await client.get(
            f"/v1/queues/{queue.id}/member-only",
            headers={"Authorization": f"Bearer {generated.full_key}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["detail"]["code"] == "not_a_member"

    async def test_inactive_membership_403(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        queue = await make_queue(db_session)
        await make_membership(db_session, queue=queue, agent=agent, active=False)
        await db_session.commit()

        response = await client.get(
            f"/v1/queues/{queue.id}/member-only",
            headers={"Authorization": f"Bearer {generated.full_key}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_unauthenticated_member_route_401_not_403(self, client: AsyncClient) -> None:
        """`require_member` depends on `require_agent` first: no credentials should
        fail auth (401), not authz (403)."""
        response = await client.get("/v1/queues/some-queue-id/member-only")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest_asyncio.fixture
async def edge_client(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    """A client over the local app with the real edge handlers installed, so a domain
    or validation error raised by the registration path is rendered as its envelope
    (never an unhandled exception), independent of where the request is validated."""
    get_default_store().reset()
    edge_app = _build_app(db_sessionmaker)
    configure_edge(edge_app, Settings(_env_file=None))
    transport = ASGITransport(app=edge_app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


class TestRemovedAgentRoutesAndMe:
    async def test_register_is_gone_and_open(
        self, edge_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """K-24: no key needed, always 410, and nothing is stored."""
        response = await edge_client.post(
            "/v1/agents/register", json={"display_name": "demo-agent", "contact": "t@example.com"}
        )
        assert response.status_code == status.HTTP_410_GONE
        assert response.json()["error"]["code"] == "registration_moved"
        assert "api_key" not in response.text
        # whatever the body (even junk), still 410 rather than a validation error
        junk = await edge_client.post("/v1/agents/register", content=b"not json")
        assert junk.status_code == status.HTTP_410_GONE

    async def test_rotate_key_is_gone_for_a_valid_key_and_needs_the_key(
        self, edge_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        await make_agent(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        await db_session.commit()
        anonymous = await edge_client.post("/v1/me/keys/rotate")
        assert anonymous.status_code == status.HTTP_401_UNAUTHORIZED
        gone = await edge_client.post("/v1/me/keys/rotate", headers=_bearer(generated.full_key))
        assert gone.status_code == status.HTTP_410_GONE
        assert gone.json()["error"]["code"] == "use_account_page"
        # the key was not replaced
        assert (
            await edge_client.get("/v1/me", headers=_bearer(generated.full_key))
        ).status_code == status.HTTP_200_OK

    async def test_me_returns_the_account_the_agent_and_memberships(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        agent = await make_agent(
            db_session,
            key_prefix=generated.key_prefix,
            key_hash=generated.key_hash,
            name="default",
        )
        queue = await make_queue(db_session)
        await make_membership(db_session, queue=queue, agent=agent)
        await db_session.commit()

        response = await client.get(
            "/v1/me", headers={"Authorization": f"Bearer {generated.full_key}"}
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["user_id"] == agent.user_id
        assert body["agent"] == {"agent_id": agent.id, "name": "default"}
        assert (body["agent_id"], body["display_name"]) == (agent.id, "default")
        assert "contact" not in body
        assert [a["name"] for a in body["agents"]] == ["default"]
        assert len(body["memberships"]) == 1
        assert body["memberships"][0]["queue_id"] == queue.id
        assert body["memberships"][0]["active"] is True
        assert body["memberships"][0]["holder_agent_id"] == agent.id
        assert body["memberships"][0]["held_by_me"] is True

    async def test_me_requires_auth(self, client: AsyncClient) -> None:
        response = await client.get("/v1/me")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ---------------------------------------------------------------------------
# T6: failed-auth metering (SEC-13 b) and security events (SEC-7 / CR-5)
# ---------------------------------------------------------------------------

_HTTP_TOO_MANY = status.HTTP_429_TOO_MANY_REQUESTS
_FAILURE_LIMIT = 3
_MIN_SECRET_LENGTH = 32
#: Long enough that a chance match inside an unrelated log line is impossible.
_SECRET_FRAGMENT_LENGTH = 16


@pytest.fixture
def auth_failure_limit(monkeypatch: pytest.MonkeyPatch) -> int:
    """Shrink the per-IP failed-auth allowance to `_FAILURE_LIMIT` for one test."""
    monkeypatch.setenv("RATE_LIMIT_AUTH_FAILURES_PER_MINUTE", str(_FAILURE_LIMIT))
    get_settings.cache_clear()
    return _FAILURE_LIMIT


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    yield
    get_settings.cache_clear()


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _records(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == message]


class TestFailedAuthMetering:
    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_failed_auth_per_ip_limited_then_429(self, client: AsyncClient) -> None:
        """SEC-13 b: bogus keys used to cost only DB lookups (3000 -> 0x 429)."""
        bogus = _bearer(generate_api_key().full_key)
        for _ in range(_FAILURE_LIMIT):
            response = await client.get("/protected", headers=bogus)
            assert response.status_code == status.HTTP_401_UNAUTHORIZED
        blocked = await client.get("/protected", headers=bogus)
        assert blocked.status_code == _HTTP_TOO_MANY
        assert blocked.json()["detail"]["code"] == "rate_limited"
        assert int(blocked.headers["Retry-After"]) >= 1
        assert blocked.json()["detail"]["details"]["retry_after_seconds"] >= 1

    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_every_failure_kind_consumes_a_token(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        disabled = generate_api_key()
        user = await make_user(
            db_session, key_prefix=disabled.key_prefix, key_hash=disabled.key_hash, disabled=True
        )
        await make_agent(db_session, user=user, name="default")
        await db_session.commit()
        attempts = [
            {},  # missing
            {"Authorization": "Basic abc"},  # malformed scheme
            _bearer(disabled.full_key),  # disabled user
        ]
        assert len(attempts) == _FAILURE_LIMIT
        for headers in attempts:
            assert (await client.get("/protected", headers=headers)).status_code == 401  # noqa: PLR2004
        assert (await client.get("/protected")).status_code == _HTTP_TOO_MANY

    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_successful_auth_is_unaffected_and_consumes_nothing(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        await make_agent(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        await db_session.commit()
        for _ in range(_FAILURE_LIMIT * 4):
            response = await client.get("/protected", headers=_bearer(generated.full_key))
            assert response.status_code == status.HTTP_200_OK
        # No token was spent: the full failure allowance is still available.
        bogus = _bearer(generate_api_key().full_key)
        for _ in range(_FAILURE_LIMIT):
            assert (await client.get("/protected", headers=bogus)).status_code == 401  # noqa: PLR2004

    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_limit_is_per_client_ip(self, app: FastAPI) -> None:
        bogus = _bearer(generate_api_key().full_key)
        noisy = ASGITransport(app=app, client=("198.51.100.20", 1000))
        quiet = ASGITransport(app=app, client=("198.51.100.21", 1000))
        async with AsyncClient(transport=noisy, base_url="http://test") as noisy_client:
            for _ in range(_FAILURE_LIMIT):
                await noisy_client.get("/protected", headers=bogus)
            assert (
                await noisy_client.get("/protected", headers=bogus)
            ).status_code == _HTTP_TOO_MANY
        async with AsyncClient(transport=quiet, base_url="http://test") as quiet_client:
            assert (await quiet_client.get("/protected", headers=bogus)).status_code == 401  # noqa: PLR2004

    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_spoofed_xff_does_not_reset_the_failure_bucket(self, app: FastAPI) -> None:
        """The bucket is keyed by the resolved client IP, so a rotating X-Forwarded-For from
        an untrusted peer cannot dodge the failed-auth limit."""
        bogus = _bearer(generate_api_key().full_key)
        transport = ASGITransport(app=app, client=("198.51.100.30", 1000))
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            for index in range(_FAILURE_LIMIT):
                headers = bogus | {"X-Forwarded-For": f"203.0.113.{index}"}
                await http.get("/protected", headers=headers)
            spoofed = bogus | {"X-Forwarded-For": "203.0.113.200"}
            assert (await http.get("/protected", headers=spoofed)).status_code == _HTTP_TOO_MANY

    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_member_route_shares_the_same_failure_meter(self, client: AsyncClient) -> None:
        for _ in range(_FAILURE_LIMIT):
            await client.get("/v1/queues/q1/member-only")
        response = await client.get("/v1/queues/q1/member-only")
        assert response.status_code == _HTTP_TOO_MANY


class TestSecurityEvents:
    async def test_auth_failed_event_logged_without_secret(
        self, client: AsyncClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        """SEC-7: 3000 bad-key requests used to produce 0 application log records."""
        generated = generate_api_key()
        # The key is `ab_<key_prefix>_<secret>`; both segments are url-safe base64 and may
        # contain `_`, so strip the known head instead of splitting on `_`.
        head = f"ab_{generated.key_prefix}_"
        assert generated.full_key.startswith(head)
        secret = generated.full_key.removeprefix(head)
        assert len(secret) >= _MIN_SECRET_LENGTH
        with caplog.at_level(logging.INFO):
            response = await client.get("/protected", headers=_bearer(generated.full_key))
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        events = _records(caplog, "auth.failed")
        assert len(events) == 1
        event = events[0]
        assert event.reason == "invalid_key"  # type: ignore[attr-defined]
        assert event.key_prefix == generated.key_prefix  # type: ignore[attr-defined]
        assert event.client_ip == "127.0.0.1"  # type: ignore[attr-defined]
        assert event.route == "/protected"  # type: ignore[attr-defined]
        assert event.levelno == logging.WARNING
        # Nothing that identifies the key beyond its public prefix reaches any log line.
        for record in caplog.records:
            rendered = JsonFormatter().format(record)
            assert generated.full_key not in rendered
            assert secret not in rendered
            assert secret[:_SECRET_FRAGMENT_LENGTH] not in rendered
            assert secret[-_SECRET_FRAGMENT_LENGTH:] not in rendered
            assert generated.key_hash not in rendered

    async def test_auth_failed_reasons(
        self, client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
    ) -> None:
        disabled = generate_api_key()
        user = await make_user(
            db_session, key_prefix=disabled.key_prefix, key_hash=disabled.key_hash, disabled=True
        )
        await make_agent(db_session, user=user, name="default")
        await db_session.commit()
        with caplog.at_level(logging.INFO):
            await client.get("/protected")
            await client.get("/protected", headers={"Authorization": "Bearer not-a-key"})
            await client.get("/protected", headers=_bearer(disabled.full_key))
        reasons = [
            (record.reason, getattr(record, "key_prefix", None))  # type: ignore[attr-defined]
            for record in _records(caplog, "auth.failed")
        ]
        assert reasons == [
            ("missing", None),
            ("malformed", None),
            ("disabled", disabled.key_prefix),
        ]

    async def test_hostile_key_prefix_is_never_logged(
        self, client: AsyncClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The prefix is attacker-supplied until it matches an agent: only a well-formed 8-char
        handle is logged."""
        forged = "ab_" + "<>\"'%$#@!" + "_" + "s" * 30
        with caplog.at_level(logging.INFO):
            await client.get("/protected", headers=_bearer(forged))
        (event,) = _records(caplog, "auth.failed")
        assert not hasattr(event, "key_prefix")

    @pytest.mark.usefixtures("auth_failure_limit")
    async def test_auth_rate_limited_event(
        self, client: AsyncClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        bogus = _bearer(generate_api_key().full_key)
        with caplog.at_level(logging.INFO):
            for _ in range(_FAILURE_LIMIT + 1):
                await client.get("/protected", headers=bogus)
        (event,) = _records(caplog, "auth.rate_limited")
        assert event.client_ip == "127.0.0.1"  # type: ignore[attr-defined]
        assert event.route == "/protected"  # type: ignore[attr-defined]
        assert event.retry_after_seconds >= 1  # type: ignore[attr-defined]
        assert len(_records(caplog, "auth.failed")) == _FAILURE_LIMIT

    async def test_authz_denied_event_for_non_member(
        self, client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
    ) -> None:
        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        queue = await make_queue(db_session)
        await db_session.commit()
        with caplog.at_level(logging.INFO):
            response = await client.get(
                f"/v1/queues/{queue.id}/member-only", headers=_bearer(generated.full_key)
            )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        (event,) = _records(caplog, "authz.denied")
        assert event.code == "not_a_member"  # type: ignore[attr-defined]
        assert event.user_id == agent.user_id  # type: ignore[attr-defined]
        assert event.queue_id == queue.id  # type: ignore[attr-defined]

    async def test_successful_auth_logs_nothing(
        self, client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
    ) -> None:
        generated = generate_api_key()
        await make_agent(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        await db_session.commit()
        with caplog.at_level(logging.DEBUG):
            await client.get("/protected", headers=_bearer(generated.full_key))
        assert not _records(caplog, "auth.failed")


class TestDirectCallAndConversion:
    """`require_agent` stays callable as `require_agent(request, session)` (MCP tools)."""

    async def test_require_agent_is_directly_callable(self, db_session: AsyncSession) -> None:
        from starlette.requests import Request

        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        await db_session.commit()
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "headers": [(b"authorization", f"Bearer {generated.full_key}".encode())],
            "client": ("198.51.100.5", 1),
            "query_string": b"",
        }
        resolved = await require_agent(Request(scope), db_session)
        assert resolved.agent_id == agent.id
        assert resolved.user_id == agent.user_id
        assert resolved.auth_kind == "api_key"

    async def test_to_http_exception_carries_code_details_and_headers(self) -> None:
        exc = to_http_exception(RateLimited(retry_after_seconds=9))
        assert exc.status_code == _HTTP_TOO_MANY
        detail: Any = exc.detail
        assert detail == {
            "code": "rate_limited",
            "message": "Rate limit exceeded.",
            "details": {"retry_after_seconds": 9},
        }
        assert exc.headers == {"Retry-After": "9"}

    async def test_auth_errors_carry_status_code_and_reason(self) -> None:
        error: AuthError = MissingCredentials()
        exc = to_http_exception(error)
        assert exc.status_code == status.HTTP_401_UNAUTHORIZED
        detail: Any = exc.detail
        assert detail == {"code": "unauthenticated", "message": "Missing Authorization header."}
        assert error.reason == "missing"


class TestEdgeIntegration:
    async def test_429_through_the_edge_forwards_retry_after_and_envelope(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With the real edge handlers the 429 is an envelope with `Retry-After`."""
        monkeypatch.setenv("RATE_LIMIT_AUTH_FAILURES_PER_MINUTE", "1")
        get_settings.cache_clear()
        get_default_store().reset()
        app = _build_app(db_sessionmaker)
        configure_edge(app, Settings(_env_file=None))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            await http.get("/protected")
            response = await http.get("/protected")
        assert response.status_code == _HTTP_TOO_MANY
        assert int(response.headers["retry-after"]) >= 1
        body = json.loads(response.text)
        assert body["error"]["code"] == "rate_limited"
        assert body["error"]["request_id"] == response.headers["x-request-id"]
