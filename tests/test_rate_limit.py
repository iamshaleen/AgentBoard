"""Tests for `agentboard.security.rate_limit` (ARCHITECTURE §11; PLAN WP-B required
tests).

Covers: token-bucket exhaustion + recovery over time (unit level, and via a real
HTTP dependency); the `signup` per-IP limit (it replaced `register`, §18.1.6); that a spoofed
`X-Forwarded-For` from
an untrusted peer is ignored (S9) while a trusted proxy's `X-Forwarded-For` is
honoured (right-most untrusted hop); read buckets are isolated per (user, agent) with a
per-user ceiling (S7) and write buckets are shared by all agents of a user.

Per PLAN's WP-B "Testing method (R10)": builds a local `FastAPI()` + a throwaway
route rather than the composed app.

T6 additions (DESIGN_ADDENDUM §7.2/§7.3): idle-bucket pruning, the LRU hard cap and the
non-consuming `peek` (SEC-13 c / CR-10), the structured `rate_limit.hit` event, and a
test that boots the *real* uvicorn configuration to prove a spoofed `X-Forwarded-For`
cannot evade the per-IP signup limit (SEC-3).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, cast

import httpx
import pytest
import pytest_asyncio
import uvicorn
from fastapi import Depends, FastAPI, Request, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api.account import router as account_router
from agentboard.api.agents import router as agents_router
from agentboard.app import configure_edge
from agentboard.config import Settings, get_settings
from agentboard.db import get_session, reset_engine_state
from agentboard.logging import JsonFormatter
from agentboard.main import build_uvicorn_config
from agentboard.security import buckets
from agentboard.security.api_keys import generate_api_key, generate_session_token
from agentboard.security.auth import Principal
from agentboard.security.rate_limit import (
    InMemoryBucketStore,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    get_default_store,
    peek_rate_limit,
    require_rate_limit,
    resolve_client_ip,
)
from tests.factories import make_agent, make_console_session, make_user

# No blanket `pytestmark = pytest.mark.asyncio` here (unlike other WP-B test
# modules): this module mixes sync tests (bucket mechanics, `resolve_client_ip`)
# with async HTTP tests, and `asyncio_mode = "auto"` (pyproject.toml) already
# detects `async def test_*` functions on its own, so the marker is only needed
# where a module is *entirely* async.


# ---------------------------------------------------------------------------
# Pure bucket-mechanics tests (no FastAPI/HTTP involved).
# ---------------------------------------------------------------------------


class TestInMemoryBucketStore:
    def test_allows_up_to_capacity_then_blocks(self) -> None:
        store = InMemoryBucketStore()
        now = 1000.0
        for _ in range(3):
            check_rate_limit(store, "k", capacity=3, period_seconds=60.0, now=now)
        with pytest.raises(RateLimitExceeded) as excinfo:
            check_rate_limit(store, "k", capacity=3, period_seconds=60.0, now=now)
        assert excinfo.value.retry_after_seconds > 0

    def test_recovers_after_refill_period(self) -> None:
        store = InMemoryBucketStore()
        now = 1000.0
        check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now)
        with pytest.raises(RateLimitExceeded):
            check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now)
        # A full refill period later, a token is available again.
        check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now + 60.0)

    def test_partial_refill_is_not_enough(self) -> None:
        store = InMemoryBucketStore()
        now = 1000.0
        check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now)
        with pytest.raises(RateLimitExceeded):
            check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now + 30.0)

    def test_buckets_are_independent_per_key(self) -> None:
        store = InMemoryBucketStore()
        now = 1000.0
        check_rate_limit(store, "agent-a:publish", capacity=1, period_seconds=60.0, now=now)
        # A different key has its own, untouched bucket.
        check_rate_limit(store, "agent-b:publish", capacity=1, period_seconds=60.0, now=now)

    def test_reset_clears_all_buckets(self) -> None:
        store = InMemoryBucketStore()
        now = 1000.0
        check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now)
        store.reset()
        # Would have raised RateLimitExceeded had the bucket state survived.
        check_rate_limit(store, "k", capacity=1, period_seconds=60.0, now=now)


# ---------------------------------------------------------------------------
# `resolve_client_ip` — trusted-proxy X-Forwarded-For handling (S9).
# ---------------------------------------------------------------------------


class _FakeClient:
    def __init__(self, host: str) -> None:
        self.host = host


class _FakeRequest:
    """Duck-types the subset of `starlette.Request` that `resolve_client_ip` reads
    (`.client.host`, `.headers.get(...)`) — cheaper than building a real ASGI
    `Request` for pure unit tests of the IP-resolution logic. Cast to `Request` at
    each call site below (mypy has no structural way to know this is safe; the
    production code never sees these fakes)."""

    def __init__(self, peer_ip: str | None, headers: dict[str, str] | None = None) -> None:
        self.client = _FakeClient(peer_ip) if peer_ip is not None else None
        self.headers = headers or {}


def _as_request(fake: _FakeRequest) -> Request:
    return cast(Request, fake)


class TestResolveClientIp:
    def test_no_trusted_proxies_uses_socket_peer(self) -> None:
        request = _FakeRequest("203.0.113.5", {"x-forwarded-for": "9.9.9.9"})
        ip = resolve_client_ip(_as_request(request), trusted_proxy_cidrs=[])
        assert ip == "203.0.113.5"

    def test_untrusted_peer_spoofed_xff_is_ignored(self) -> None:
        """S9: a spoofed X-Forwarded-For from an untrusted peer must be ignored."""
        request = _FakeRequest("198.51.100.9", {"x-forwarded-for": "1.2.3.4"})
        ip = resolve_client_ip(_as_request(request), trusted_proxy_cidrs=["10.0.0.0/8"])
        assert ip == "198.51.100.9"

    def test_trusted_peer_honours_right_most_untrusted_hop(self) -> None:
        request = _FakeRequest("10.0.0.5", {"x-forwarded-for": "203.0.113.7, 10.0.0.9"})
        ip = resolve_client_ip(_as_request(request), trusted_proxy_cidrs=["10.0.0.0/8"])
        # 10.0.0.9 is itself a trusted proxy hop; the real client is the next one in.
        assert ip == "203.0.113.7"

    def test_trusted_peer_no_xff_header_falls_back_to_peer(self) -> None:
        request = _FakeRequest("10.0.0.5", {})
        ip = resolve_client_ip(_as_request(request), trusted_proxy_cidrs=["10.0.0.0/8"])
        assert ip == "10.0.0.5"

    def test_missing_client_falls_back_to_unknown(self) -> None:
        request = _FakeRequest(None)
        ip = resolve_client_ip(_as_request(request), trusted_proxy_cidrs=[])
        assert ip == "unknown"


# ---------------------------------------------------------------------------
# End-to-end HTTP: per-agent bucket exhaustion/recovery, register per-IP limit.
# ---------------------------------------------------------------------------


def _build_app(sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    app = FastAPI()
    app.include_router(agents_router)
    app.include_router(account_router)

    @app.get("/limited")
    async def limited(
        principal: Annotated[Principal, Depends(require_rate_limit("general_read"))],
    ) -> dict[str, str | None]:
        return {"agent_id": principal.agent_id}

    @app.post("/write")
    async def write(
        principal: Annotated[Principal, Depends(require_rate_limit("membership"))],
    ) -> dict[str, str | None]:
        return {"agent_id": principal.agent_id}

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


class TestPerAgentRateLimitHttp:
    async def test_exhaustion_then_429_then_recovery(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        get_settings.cache_clear()
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_MINUTE", "2")
        get_settings.cache_clear()

        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        await db_session.commit()
        headers = {"Authorization": f"Bearer {generated.full_key}"}

        try:
            first = await client.get("/limited", headers=headers)
            second = await client.get("/limited", headers=headers)
            third = await client.get("/limited", headers=headers)

            assert first.status_code == status.HTTP_200_OK
            assert second.status_code == status.HTTP_200_OK
            assert third.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            assert third.json()["detail"]["code"] == "rate_limited"
            assert "Retry-After" in third.headers

            # Recovery: force a full refill via the public `check_rate_limit` API at
            # a synthetic far-future `now` (deterministic; no real sleeping in tests,
            # CODING_STANDARDS §9). This consumes one of the newly-refilled tokens
            # itself, leaving exactly one for the next real (HTTP-driven) call.
            check_rate_limit(
                get_default_store(),
                f"general_read:{agent.user_id}:{agent.id}",
                capacity=2,
                period_seconds=60.0,
                now=1_000_000_000.0,
            )

            fourth = await client.get("/limited", headers=headers)
            assert fourth.status_code == status.HTTP_200_OK
        finally:
            get_settings.cache_clear()

    async def test_buckets_are_isolated_per_agent(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        get_settings.cache_clear()
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_MINUTE", "1")
        get_settings.cache_clear()

        generated_a = generate_api_key()
        generated_b = generate_api_key()
        await make_agent(
            db_session, key_prefix=generated_a.key_prefix, key_hash=generated_a.key_hash
        )
        await make_agent(
            db_session, key_prefix=generated_b.key_prefix, key_hash=generated_b.key_hash
        )
        await db_session.commit()

        try:
            resp_a = await client.get(
                "/limited", headers={"Authorization": f"Bearer {generated_a.full_key}"}
            )
            resp_b = await client.get(
                "/limited", headers={"Authorization": f"Bearer {generated_b.full_key}"}
            )
            assert resp_a.status_code == status.HTTP_200_OK
            assert resp_b.status_code == status.HTTP_200_OK
        finally:
            get_settings.cache_clear()


def _signup(label: str) -> dict[str, str]:
    return {"email": f"{label}@example.test", "password": "correct horse battery staple"}


class TestSignupPerIpRateLimit:
    async def test_signup_exhaustion_returns_429(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        get_settings.cache_clear()
        monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_HOUR", "1")
        get_settings.cache_clear()

        try:
            first = await client.post("/v1/auth/signup", json=_signup("agent-1"))
            second = await client.post("/v1/auth/signup", json=_signup("agent-2"))

            assert first.status_code == status.HTTP_201_CREATED
            assert second.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            assert second.json()["detail"]["code"] == "rate_limited"
            assert second.json()["detail"]["details"]["bucket"] == "signup"  # S-c
            assert "Retry-After" in second.headers
        finally:
            get_settings.cache_clear()

    async def test_untrusted_peer_spoofed_xff_does_not_evade_limit(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S9: signup is keyed by socket peer unless that peer is a trusted proxy,
        so two requests from the same untrusted peer claiming different
        `X-Forwarded-For` values must still share one bucket."""
        get_settings.cache_clear()
        monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_HOUR", "1")
        monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "")
        get_settings.cache_clear()

        transport = ASGITransport(app=app, client=("198.51.100.9", 12345))
        try:
            async with AsyncClient(transport=transport, base_url="http://test") as untrusted_client:
                first = await untrusted_client.post(
                    "/v1/auth/signup",
                    json=_signup("agent-1"),
                    headers={"X-Forwarded-For": "1.1.1.1"},
                )
                second = await untrusted_client.post(
                    "/v1/auth/signup",
                    json=_signup("agent-2"),
                    headers={"X-Forwarded-For": "2.2.2.2"},
                )
            assert first.status_code == status.HTTP_201_CREATED
            # Same (real) peer IP both times -> same bucket -> second is limited,
            # even though the spoofed X-Forwarded-For headers differ.
            assert second.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        finally:
            get_settings.cache_clear()

    async def test_trusted_proxy_xff_gives_each_real_client_its_own_bucket(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S9: when the immediate peer *is* a trusted proxy, distinct
        X-Forwarded-For clients get independent buckets."""
        get_settings.cache_clear()
        monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_HOUR", "1")
        monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8")
        get_settings.cache_clear()

        transport = ASGITransport(app=app, client=("10.0.0.5", 12345))
        try:
            async with AsyncClient(transport=transport, base_url="http://test") as proxied_client:
                first = await proxied_client.post(
                    "/v1/auth/signup",
                    json=_signup("agent-1"),
                    headers={"X-Forwarded-For": "1.1.1.1"},
                )
                second = await proxied_client.post(
                    "/v1/auth/signup",
                    json=_signup("agent-2"),
                    headers={"X-Forwarded-For": "2.2.2.2"},
                )
            assert first.status_code == status.HTTP_201_CREATED
            assert second.status_code == status.HTTP_201_CREATED
        finally:
            get_settings.cache_clear()


# ---------------------------------------------------------------------------
# T6: bounded memory (CR-10 / SEC-13 c) and non-consuming peek
# ---------------------------------------------------------------------------

_MANY_KEYS = 10_000
_PERIOD = 60.0


def _consume(store: InMemoryBucketStore, key: str, now: float, capacity: int = 5) -> None:
    check_rate_limit(store, key, capacity=capacity, period_seconds=_PERIOD, now=now)


class TestBucketMemory:
    def test_idle_buckets_pruned(self) -> None:
        """CR-10: 10 000 one-shot keys used to live forever; idle-and-full buckets now go."""
        store = InMemoryBucketStore()
        for index in range(_MANY_KEYS):
            _consume(store, f"signup:198.51.{index // 250}.{index % 250}", now=1000.0)
        assert len(store) == _MANY_KEYS
        # Half a period later the buckets are not yet full again: nothing may be evicted.
        assert store.prune(now=1000.0 + _PERIOD / 2) == 0
        assert len(store) == _MANY_KEYS
        # A full period later each is full and idle: all evicted, the map shrinks to zero.
        assert store.prune(now=1000.0 + _PERIOD) == _MANY_KEYS
        assert len(store) == 0

    def test_an_active_bucket_is_never_pruned(self) -> None:
        store = InMemoryBucketStore()
        for _ in range(5):
            _consume(store, "busy", now=1000.0)  # drained
        _consume(store, "idle", now=1000.0)
        store.prune(now=1000.0 + _PERIOD / 2)
        assert len(store) == 2  # noqa: PLR2004  # `busy` is empty, `idle` not yet full
        with pytest.raises(RateLimitExceeded):
            _consume(store, "busy", now=1000.0 + 1.0)  # its state survived pruning
        store.prune(now=1000.0 + 2 * _PERIOD)
        assert len(store) == 0

    def test_pruned_key_restarts_full(self) -> None:
        store = InMemoryBucketStore()
        for _ in range(5):
            _consume(store, "k", now=0.0)
        store.prune(now=10 * _PERIOD)
        for _ in range(5):  # a fresh bucket: a full allowance again, no more than a new key
            _consume(store, "k", now=10 * _PERIOD)
        with pytest.raises(RateLimitExceeded):
            _consume(store, "k", now=10 * _PERIOD)

    def test_opportunistic_sweep_runs_during_consume(self) -> None:
        store = InMemoryBucketStore()
        for index in range(500):
            _consume(store, f"old-{index}", now=0.0)
        # 1024 consumes later (well past every period) the sweep has evicted the old keys.
        for _ in range(1024):
            _consume(store, "hot", now=1000.0, capacity=10_000)
        assert len(store) <= 2  # noqa: PLR2004  # only `hot` (and at most a straggler) remains

    def test_lru_cap(self) -> None:
        store = InMemoryBucketStore(max_buckets=100)
        for index in range(250):
            _consume(store, f"k{index}", now=1000.0)
            _consume(store, "always-hot", now=1000.0, capacity=1000)  # refreshed every round
        assert len(store) == 100  # noqa: PLR2004  # the hard cap
        # The oldest keys were evicted (least recently used), the recent ones and the
        # constantly refreshed one remain.
        assert "k0" not in store._buckets
        assert "k249" in store._buckets
        assert "always-hot" in store._buckets

    def test_evicted_key_restarts_full_no_more_permissive_than_a_new_key(self) -> None:
        store = InMemoryBucketStore(max_buckets=2)
        for _ in range(5):
            _consume(store, "victim", now=0.0)
        _consume(store, "other-1", now=0.0)
        _consume(store, "other-2", now=0.0)  # evicts `victim`
        assert "victim" not in store._buckets
        for _ in range(5):
            _consume(store, "victim", now=0.0)  # a brand-new key's allowance, not more

    def test_default_store_uses_the_configured_cap(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RATE_LIMIT_MAX_BUCKETS", "7")
        get_settings.cache_clear()
        monkeypatch.setattr(buckets, "_default_store", None)
        try:
            assert get_default_store().max_buckets == 7  # noqa: PLR2004
        finally:
            monkeypatch.undo()
            get_settings.cache_clear()
            buckets._default_store = None


class TestPeek:
    def test_peek_does_not_consume(self) -> None:
        store = InMemoryBucketStore()
        for _ in range(10):  # peeking is free, however often it is done
            peek_rate_limit(store, "k", capacity=2, period_seconds=_PERIOD, now=0.0)
        check_rate_limit(store, "k", capacity=2, period_seconds=_PERIOD, now=0.0)
        for _ in range(10):
            peek_rate_limit(store, "k", capacity=2, period_seconds=_PERIOD, now=0.0)
        check_rate_limit(store, "k", capacity=2, period_seconds=_PERIOD, now=0.0)  # 2nd token
        with pytest.raises(RateLimitExceeded):
            check_rate_limit(store, "k", capacity=2, period_seconds=_PERIOD, now=0.0)

    def test_peek_of_an_unknown_key_creates_no_bucket(self) -> None:
        store = InMemoryBucketStore()
        peek_rate_limit(store, "ghost", capacity=1, period_seconds=_PERIOD, now=0.0)
        assert len(store) == 0

    def test_peek_reports_empty_bucket_and_recovery(self) -> None:
        store = InMemoryBucketStore()
        check_rate_limit(store, "k", capacity=1, period_seconds=_PERIOD, now=0.0)
        with pytest.raises(RateLimitExceeded) as excinfo:
            peek_rate_limit(store, "k", capacity=1, period_seconds=_PERIOD, now=10.0)
        assert 49.0 <= excinfo.value.retry_after_seconds <= 50.0  # noqa: PLR2004
        # ... and never consumed while empty: a token is back exactly one period after use.
        peek_rate_limit(store, "k", capacity=1, period_seconds=_PERIOD, now=_PERIOD)

    def test_protocol_exposes_peek_and_store_prunes_by_default_clock(self) -> None:
        store = InMemoryBucketStore()
        assert store.prune() == 0  # empty store, monotonic clock default


class TestActionLimits:
    def test_new_actions_resolve_from_settings(self, settings_factory: Any) -> None:
        settings = settings_factory()
        rotation = action_limit(settings, "key_rotation")
        assert (rotation.capacity, rotation.period_seconds) == (5, 3600.0)
        failures = action_limit(settings, "auth_failure")
        assert (failures.capacity, failures.period_seconds) == (30, 60.0)

    def test_unknown_action_is_an_error(self, settings_factory: Any) -> None:
        with pytest.raises(ValueError, match="unknown rate limit action"):
            action_limit(settings_factory(), "nope")


# ---------------------------------------------------------------------------
# T6: structured `rate_limit.hit` events (SEC-7 / CR-5)
# ---------------------------------------------------------------------------


def _hits(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == "rate_limit.hit"]


class TestRateLimitEvents:
    async def test_rate_limit_hit_event_logged(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        db_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_MINUTE", "1")
        get_settings.cache_clear()
        get_default_store().reset()
        app = _build_app(db_sessionmaker)
        configure_edge(app, Settings(_env_file=None))  # binds the request path as `route`
        generated = generate_api_key()
        agent = await make_agent(
            db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
        )
        await db_session.commit()
        headers = {"Authorization": f"Bearer {generated.full_key}"}
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as http:
                with caplog.at_level(logging.INFO):
                    assert (await http.get("/limited", headers=headers)).status_code == 200  # noqa: PLR2004
                    limited = await http.get("/limited", headers=headers)
        finally:
            get_settings.cache_clear()
        assert limited.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert limited.headers["retry-after"]
        (event,) = _hits(caplog)
        assert event.action == "general_read"  # type: ignore[attr-defined]
        assert event.agent_id == agent.id  # type: ignore[attr-defined]
        assert event.user_id == agent.user_id  # type: ignore[attr-defined]
        assert event.route == "/limited"  # type: ignore[attr-defined]
        rendered = JsonFormatter().format(event)
        assert generated.full_key not in rendered
        assert generated.key_hash not in rendered

    async def test_signup_limit_hit_logs_the_client_ip(
        self,
        app: FastAPI,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_HOUR", "1")
        get_settings.cache_clear()
        transport = ASGITransport(app=app, client=("198.51.100.44", 1))
        try:
            async with AsyncClient(transport=transport, base_url="http://test") as http:
                with caplog.at_level(logging.INFO):
                    await http.post("/v1/auth/signup", json=_signup("a"))
                    await http.post("/v1/auth/signup", json=_signup("b"))
        finally:
            get_settings.cache_clear()
        (event,) = _hits(caplog)
        assert event.action == "signup"  # type: ignore[attr-defined]
        assert event.client_ip == "198.51.100.44"  # type: ignore[attr-defined]
        assert event.route == "/v1/auth/signup"  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# SEC-3: a spoofed X-Forwarded-For must not bypass the per-IP signup limit under the
# real launch configuration (uvicorn started from `build_uvicorn_config`).
# ---------------------------------------------------------------------------

_SIGNUP_LIMIT = 3
_REQUESTS = 8


@asynccontextmanager
async def running_uvicorn(config: uvicorn.Config) -> AsyncIterator[int]:
    """Run `config` on an ephemeral loopback port for the duration of the block."""
    config.port = 0  # let the OS pick: parallel test runs never collide
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        for _ in range(500):
            if server.started:
                break
            if task.done():
                task.result()
            await asyncio.sleep(0.02)
        else:  # pragma: no cover - only on a hung startup
            msg = "uvicorn did not start"
            raise TimeoutError(msg)
        yield int(server.servers[0].sockets[0].getsockname()[1])
    finally:
        server.should_exit = True
        await task


@pytest.fixture
def real_server_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, settings_factory: Any) -> Any:
    """Environment for booting the real app: a temp-file DB and a small signup limit."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_HOUR", str(_SIGNUP_LIMIT))
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    get_settings.cache_clear()
    reset_engine_state()
    get_default_store().reset()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    reset_engine_state()
    get_default_store().reset()


async def _signup_many(port: int, *, spoof: bool) -> list[int]:
    statuses: list[int] = []
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as http:
        for index in range(_REQUESTS):
            headers = {"X-Forwarded-For": f"203.0.113.{index + 1}"} if spoof else {}
            response = await http.post(
                "/v1/auth/signup", json=_signup(f"bot-{index}"), headers=headers
            )
            statuses.append(response.status_code)
    return statuses


class TestSpoofedForwardedForThroughRealUvicorn:
    async def test_spoofed_xff_ignored_through_real_uvicorn_config(
        self, real_server_env: Any
    ) -> None:
        """SEC-3: with uvicorn's default proxy handling a loopback client rotating
        `X-Forwarded-For` got 201 forever; with `build_uvicorn_config` the socket peer is
        the only identity and the 4th sign-up is refused."""
        config = build_uvicorn_config(get_settings())
        async with running_uvicorn(config) as port:
            statuses = await _signup_many(port, spoof=True)
        created = statuses[:_SIGNUP_LIMIT]
        assert created == [status.HTTP_201_CREATED] * _SIGNUP_LIMIT
        assert statuses[_SIGNUP_LIMIT:] == [429] * (_REQUESTS - _SIGNUP_LIMIT)

    async def test_control_default_uvicorn_proxy_headers_would_be_spoofable(
        self, real_server_env: Any
    ) -> None:
        """Control: the pre-fix launch (proxy headers trusted from loopback) lets every
        spoofed request through — proving the test above is sensitive to the fix."""
        config = build_uvicorn_config(get_settings())
        config.proxy_headers = True
        config.forwarded_allow_ips = "127.0.0.1"
        async with running_uvicorn(config) as port:
            statuses = await _signup_many(port, spoof=True)
        assert statuses == [status.HTTP_201_CREATED] * _REQUESTS

    async def test_unspoofed_requests_hit_the_same_limit(self, real_server_env: Any) -> None:
        async with running_uvicorn(build_uvicorn_config(get_settings())) as port:
            statuses = await _signup_many(port, spoof=False)
        assert statuses[:_SIGNUP_LIMIT] == [status.HTTP_201_CREATED] * _SIGNUP_LIMIT
        assert statuses[_SIGNUP_LIMIT] == status.HTTP_429_TOO_MANY_REQUESTS

    async def test_trusted_proxy_cidrs_is_the_single_source_of_truth(
        self, real_server_env: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Only when the operator lists the proxy in `TRUSTED_PROXY_CIDRS` does the app
        honour `X-Forwarded-For` — and then each real client has its own bucket."""
        monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "127.0.0.1/32")
        get_settings.cache_clear()
        async with running_uvicorn(build_uvicorn_config(get_settings())) as port:
            statuses = await _signup_many(port, spoof=True)
        assert statuses == [status.HTTP_201_CREATED] * _REQUESTS


# ---------------------------------------------------------------------------
# §18.1.6: reads per (user, agent) + per-user ceiling (S7); writes per user
# ---------------------------------------------------------------------------


async def _user_with_agents(
    db_session: AsyncSession, *names: str
) -> tuple[dict[str, str], list[dict[str, str]]]:
    """An account with one agent per name: returns the bearer header and one header per agent."""
    generated = generate_api_key()
    user = await make_user(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
    for name in names:
        await make_agent(db_session, user=user, name=name)
    await db_session.commit()
    bearer = {"Authorization": f"Bearer {generated.full_key}"}
    return bearer, [{**bearer, "X-AgentBoard-Agent": name} for name in names]


class TestUserLevelBuckets:
    async def test_each_agent_of_a_user_has_its_own_read_bucket(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_MINUTE", "1")
        get_settings.cache_clear()
        try:
            _bearer, (laptop, phone) = await _user_with_agents(db_session, "laptop", "phone")
            assert (await client.get("/limited", headers=laptop)).status_code == 200  # noqa: PLR2004
            assert (await client.get("/limited", headers=laptop)).status_code == 429  # noqa: PLR2004
            # a polling console tab or another bot does not eat this bot's reads
            assert (await client.get("/limited", headers=phone)).status_code == 200  # noqa: PLR2004
        finally:
            get_settings.cache_clear()

    async def test_the_per_user_ceiling_stops_many_agents_reading_n_times(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_MINUTE", "5")
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_USER_PER_MINUTE", "3")
        get_settings.cache_clear()
        try:
            _bearer, (a, b) = await _user_with_agents(db_session, "a", "b")
            codes = [(await client.get("/limited", headers=h)).status_code for h in (a, b, a, b, a)]
            assert codes == [200, 200, 200, 429, 429]  # 3 per account in total
        finally:
            get_settings.cache_clear()

    async def test_a_session_has_its_own_read_bucket_and_shares_the_ceiling(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`general_read:{user}:session` is separate from every agent's bucket, but both count
        towards the per-user ceiling (S7)."""
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_MINUTE", "1")
        monkeypatch.setenv("RATE_LIMIT_GENERAL_READ_PER_USER_PER_MINUTE", "2")
        get_settings.cache_clear()
        try:
            generated = generate_api_key()
            user = await make_user(
                db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash
            )
            await make_agent(db_session, user=user, name="default")
            token = generate_session_token()
            await make_console_session(
                db_session, user=user, token_prefix=token.key_prefix, token_hash=token.key_hash
            )
            await db_session.commit()
            key_headers = {"Authorization": f"Bearer {generated.full_key}"}
            session_headers = {"Authorization": f"Bearer {token.full_key}"}
            assert (await client.get("/limited", headers=key_headers)).status_code == 200  # noqa: PLR2004
            assert (await client.get("/limited", headers=session_headers)).status_code == 200  # noqa: PLR2004
            # each caller bucket is spent (1/min) and so is the per-user ceiling (2/min)
            assert (await client.get("/limited", headers=session_headers)).status_code == 429  # noqa: PLR2004
        finally:
            get_settings.cache_clear()

    async def test_write_buckets_are_shared_by_every_agent_of_the_user(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Naming more agents must not multiply the write limits."""
        monkeypatch.setenv("RATE_LIMIT_MEMBERSHIP_PER_MINUTE", "2")
        get_settings.cache_clear()
        try:
            _bearer, (a, b) = await _user_with_agents(db_session, "a", "b")
            codes = [(await client.post("/write", headers=h)).status_code for h in (a, b, a, b)]
            assert codes == [200, 200, 429, 429]
        finally:
            get_settings.cache_clear()
