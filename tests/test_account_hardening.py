"""gate-q hardening of the accounts (T-166..T-170): password-limit reservation under parallel
bursts (D1), IPv6 /64 aggregation and eviction-safe sensitive buckets (D2), no password / key /
token hashes in DEBUG logs (D3), reads never create agents (D4), `last_login_at` at sign-up (D5)
and body length limits (D7)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncGenerator, Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.logging import configure_logging, redact
from agentboard.models import Agent
from agentboard.security.buckets import (
    InMemoryBucketStore,
    aggregate_ip,
    check_rate_limit,
    peek_rate_limit,
    refund_rate_limit,
    resolve_client_ip,
)
from agentboard.security.rate_limit import (
    RateLimitExceeded,
    get_default_store,
)
from agentboard.services import account_service
from tests.api_harness import build_app, error_of, make_actor, make_client

EMAIL = "carol@example.test"
PW = "correct horse battery staple"
WRONG = "wrong horse battery staple"
TOO_MANY = 429
UNAUTHORIZED = 401
GONE = 410


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings.cache_clear()
    get_default_store().reset()
    monkeypatch.setattr(get_settings(), "api_key_enc_key", [Fernet.generate_key().decode()])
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


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def signup(client: AsyncClient, email: str = EMAIL, *, key: bool = False) -> dict[str, Any]:
    response = await client.post(
        "/v1/auth/signup", json={"email": email, "password": PW, "create_api_key": key}
    )
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body: dict[str, Any] = response.json()
    return body


@pytest.fixture
def verifications(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Counts every scrypt verification the account service starts (a parallel burst must not
    exceed the buckets: the token is spent before the verify, not after)."""
    calls: list[str] = []
    real = account_service.verify_password  # type: ignore[attr-defined]

    async def counting(password: str, encoded: str) -> bool:
        calls.append(password)
        await asyncio.sleep(0.01)  # keep the verifications overlapping, as scrypt does
        return await real(password, encoded)

    monkeypatch.setattr(account_service, "verify_password", counting)
    return calls


# --------------------------------------------------------------------------------------
# T-166 / D1: reserve before verify, refund on success
# --------------------------------------------------------------------------------------


class TestParallelBurstsStayWithinTheCaps:
    async def test_parallel_wrong_reveals_verify_at_most_the_session_cap(
        self, client: AsyncClient, verifications: list[str]
    ) -> None:
        token = (await signup(client, key=True))["session"]["token"]
        cap = get_settings().rate_limit_password_reentry_per_hour
        verifications.clear()
        responses = await asyncio.gather(
            *(
                client.post(
                    "/v1/account/key/reveal", json={"password": WRONG}, headers=bearer(token)
                )
                for _ in range(cap * 6)
            )
        )
        codes = [r.status_code for r in responses]
        assert codes.count(UNAUTHORIZED) == len(verifications) == cap
        assert codes.count(TOO_MANY) == cap * 5
        limited = next(r for r in responses if r.status_code == TOO_MANY)
        assert error_of(limited)["details"]["bucket"] == "password_reentry"

    async def test_parallel_wrong_logins_verify_at_most_the_failure_cap(
        self, client: AsyncClient, verifications: list[str]
    ) -> None:
        await signup(client)
        cap = get_settings().rate_limit_login_failures_per_hour
        verifications.clear()
        responses = await asyncio.gather(
            *(
                client.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
                for _ in range(cap * 3)
            )
        )
        codes = [r.status_code for r in responses]
        assert len(verifications) == cap
        assert codes.count(UNAUTHORIZED) == cap
        assert codes.count(TOO_MANY) == cap * 2

    async def test_successful_logins_and_reveals_give_their_reservation_back(
        self, client: AsyncClient
    ) -> None:
        token = (await signup(client, key=True))["session"]["token"]
        for _ in range(get_settings().rate_limit_login_failures_per_hour + 2):
            ok = await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
            assert ok.status_code == 200  # noqa: PLR2004
        wrong = await client.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
        assert wrong.status_code == UNAUTHORIZED
        for _ in range(get_settings().rate_limit_password_reentry_per_hour + 2):
            good = await client.post(
                "/v1/account/password",
                json={"current_password": PW, "new_password": "short"},  # weak: refused, no scrypt
                headers=bearer(token),
            )
            assert good.status_code != TOO_MANY
        bad = await client.post("/v1/account/key", json={"password": WRONG}, headers=bearer(token))
        assert bad.status_code == UNAUTHORIZED

    async def test_a_refused_reservation_charges_nothing_to_the_other_bucket(
        self, client: AsyncClient
    ) -> None:
        token = (await signup(client))["session"]["token"]
        store = get_default_store()
        settings = get_settings()
        user_cap = settings.rate_limit_password_reentry_per_user_per_hour
        user_id = (await client.get("/v1/account", headers=bearer(token))).json()["user_id"]
        for _ in range(user_cap):  # drain the per-user ceiling only
            check_rate_limit(
                store,
                f"password_reentry_user:{user_id}",
                capacity=user_cap,
                period_seconds=3600.0,
            )
        refused = await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        assert refused.status_code == TOO_MANY
        # the session bucket was refunded, not left with a hole
        session_cap = settings.rate_limit_password_reentry_per_hour
        session_keys = [k for k in store._protected if k.startswith("password_reentry:")]
        assert all(store._protected[k].tokens == pytest.approx(session_cap) for k in session_keys)

    def test_refund_never_exceeds_capacity_and_ignores_unknown_keys(self) -> None:
        store = InMemoryBucketStore()
        refund_rate_limit(store, "nope", capacity=2, period_seconds=60.0)
        assert len(store) == 0
        check_rate_limit(store, "k", capacity=2, period_seconds=3600.0, now=0.0)
        for _ in range(3):
            refund_rate_limit(store, "k", capacity=2, period_seconds=3600.0, now=0.0)
        for _ in range(2):
            check_rate_limit(store, "k", capacity=2, period_seconds=3600.0, now=0.0)
        with pytest.raises(RateLimitExceeded):
            check_rate_limit(store, "k", capacity=2, period_seconds=3600.0, now=0.0)


# --------------------------------------------------------------------------------------
# T-167 / D2: IPv6 /64, eviction-safe sensitive buckets
# --------------------------------------------------------------------------------------


def _request(host: str | None, forwarded: str | None = None) -> Request:
    headers = {} if forwarded is None else {"x-forwarded-for": forwarded}
    client = None if host is None else SimpleNamespace(host=host)
    return cast(Request, SimpleNamespace(client=client, headers=headers))


class TestPerIpIdentity:
    def test_ipv6_addresses_of_one_64_share_an_identity(self) -> None:
        a = aggregate_ip("2001:db8:1:2:aaaa:bbbb:cccc:dddd")
        b = aggregate_ip("2001:db8:1:2:1111:2222:3333:4444")
        assert a == b == "2001:db8:1:2::/64"
        assert aggregate_ip("2001:db8:1:3::1") != a

    def test_ipv4_and_unknown_are_unchanged_and_mapped_ipv6_is_ipv4(self) -> None:
        assert aggregate_ip("203.0.113.9") == "203.0.113.9"
        assert aggregate_ip("::ffff:203.0.113.9") == "203.0.113.9"
        assert aggregate_ip("unknown") == "unknown"

    def test_resolve_client_ip_aggregates_peer_and_forwarded_hops(self) -> None:
        assert resolve_client_ip(
            _request("2001:db8::1:2:3:4"), trusted_proxy_cidrs=[]
        ) == aggregate_ip("2001:db8::1:2:3:4")
        forwarded = resolve_client_ip(
            _request("10.0.0.1", "2001:db8:9:9::5"), trusted_proxy_cidrs=["10.0.0.0/8"]
        )
        assert forwarded == "2001:db8:9:9::/64"

    def test_a_64_cannot_dodge_a_per_ip_limit_with_fresh_addresses(self) -> None:
        store = InMemoryBucketStore()
        for i in range(3):
            check_rate_limit(
                store,
                f"login:{aggregate_ip(f'2001:db8:7:7::{i + 1}')}",
                capacity=3,
                period_seconds=3600.0,
            )
        with pytest.raises(RateLimitExceeded):
            check_rate_limit(
                store,
                f"login:{aggregate_ip('2001:db8:7:7:abcd::ffff')}",
                capacity=3,
                period_seconds=3600.0,
            )


class TestSensitiveBucketsAreEvictionSafe:
    def test_junk_buckets_never_evict_a_credential_guessing_bucket(self) -> None:
        store = InMemoryBucketStore(max_buckets=5)
        target = "login_failure_email:abc"
        check_rate_limit(store, target, capacity=1, period_seconds=3600.0, now=0.0)
        with pytest.raises(RateLimitExceeded):
            peek_rate_limit(store, target, capacity=1, period_seconds=3600.0, now=1.0)
        for i in range(50):  # attacker-created per-IP / per-agent buckets
            check_rate_limit(
                store, f"login:10.0.0.{i}", capacity=30, period_seconds=3600.0, now=2.0
            )
            check_rate_limit(
                store, f"general_read:u:{i}", capacity=60, period_seconds=60.0, now=2.0
            )
        with pytest.raises(RateLimitExceeded):  # still empty: not evicted back to "full"
            peek_rate_limit(store, target, capacity=1, period_seconds=3600.0, now=3.0)

    def test_password_reentry_buckets_are_protected_too(self) -> None:
        store = InMemoryBucketStore(max_buckets=3)
        check_rate_limit(store, "password_reentry:s1", capacity=1, period_seconds=3600.0, now=0.0)
        for i in range(20):
            check_rate_limit(store, f"signup:ip{i}", capacity=5, period_seconds=3600.0, now=1.0)
        with pytest.raises(RateLimitExceeded):
            peek_rate_limit(
                store, "password_reentry:s1", capacity=1, period_seconds=3600.0, now=2.0
            )

    def test_the_protected_region_has_its_own_hard_cap(self) -> None:
        store = InMemoryBucketStore(max_buckets=4)
        for i in range(30):
            check_rate_limit(
                store, f"login_failure_email:{i}", capacity=5, period_seconds=3600.0, now=float(i)
            )
        assert len(store) == 4  # noqa: PLR2004  # bounded, LRU within the region


# --------------------------------------------------------------------------------------
# T-168 / D3: no hashes in DEBUG logs; D4: reads never create agents
# --------------------------------------------------------------------------------------


class TestNoHashesInDebugLogs:
    async def test_debug_level_logs_carry_no_password_key_or_token_hash(
        self, client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        names = ("aiosqlite", "sqlalchemy", "sqlalchemy.engine", "sqlalchemy.pool")
        saved = {n: logging.getLogger(n).level for n in names}
        root_level = logging.getLogger().level
        try:
            configure_logging("DEBUG")  # the production setup; replaces the root handlers
            records: list[logging.LogRecord] = []
            capture = logging.Handler()
            capture.emit = records.append  # type: ignore[method-assign,assignment]
            logging.getLogger().addHandler(capture)
            created = await signup(client, key=True)
            await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
            await client.get("/v1/account", headers=bearer(created["session"]["token"]))
            await client.get("/v1/me", headers=bearer(created["api_key"]["api_key"]))
            text = "\n".join(r.getMessage() + repr(r.__dict__) for r in records)
            assert records
            assert "scrypt$" not in text
            assert re.search(r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text) is None
            assert logging.getLogger("aiosqlite").level >= logging.INFO
            assert logging.getLogger("sqlalchemy.engine").level >= logging.INFO
        finally:
            logging.getLogger().removeHandler(capture)
            for n, level in saved.items():
                logging.getLogger(n).setLevel(level)
            logging.getLogger().setLevel(root_level)

    def test_the_redaction_rules_cover_scrypt_and_sha256_hex(self) -> None:
        assert "scrypt$" not in redact("p=scrypt$15$8$1$c2FsdHNhbHQ$aGFzaGhhc2g_-=")
        assert "a" * 64 not in redact("h=" + "a" * 64)
        assert redact("short deadbeef stays") == "short deadbeef stays"


class TestReadsNeverCreateAgents:
    async def test_junk_names_on_reads_do_not_fill_the_agent_cap(
        self,
        client: AsyncClient,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(get_settings(), "max_agents_per_user", 3)
        actor = await make_actor(db_sessionmaker, "dave")
        for i in range(10):
            headers = {**actor.headers, "X-AgentBoard-Agent": f"junk-{i}"}
            assert (await client.get("/v1/me", headers=headers)).status_code == 200  # noqa: PLR2004
            assert (await client.get("/v1/queues", headers=headers)).status_code == 200  # noqa: PLR2004
        async with db_sessionmaker() as session:
            names = (
                (await session.execute(sa.select(Agent.name).where(Agent.user_id == actor.user_id)))
                .scalars()
                .all()
            )
        assert names == ["default"]
        real = await client.post(  # a real agent name still works on a mutation
            "/v1/me/keys/rotate", headers={**actor.headers, "X-AgentBoard-Agent": "worker"}
        )
        assert real.status_code == GONE


# --------------------------------------------------------------------------------------
# T-169 / D5: last_login_at at sign-up; T-170 / D7: length limits
# --------------------------------------------------------------------------------------


class TestSignupAndLimits:
    async def test_signup_sets_last_login_at_and_leaves_rotated_at_null(
        self, client: AsyncClient
    ) -> None:
        created = await signup(client, key=True)
        view = (await client.get("/v1/account", headers=bearer(created["session"]["token"]))).json()
        assert view["last_login_at"] is not None
        assert view["key"]["rotated_at"] is None  # the UI must hide "rotated" until it is set

    async def test_oversized_login_and_reentry_bodies_get_a_typed_422(
        self, client: AsyncClient
    ) -> None:
        token = (await signup(client))["session"]["token"]
        big = "x" * 129
        cases: list[tuple[str, dict[str, Any], dict[str, str]]] = [
            ("/v1/auth/login", {"email": "a" * 243 + "@example.test", "password": PW}, {}),
            ("/v1/auth/login", {"email": EMAIL, "password": big}, {}),
            ("/v1/account/key", {"password": big}, bearer(token)),
            ("/v1/account/key/reveal", {"password": big}, bearer(token)),
            (
                "/v1/account/password",
                {"current_password": big, "new_password": PW},
                bearer(token),
            ),
            (
                "/v1/account/password",
                {"current_password": PW, "new_password": big},
                bearer(token),
            ),
        ]
        for path, body, headers in cases:
            response = await client.post(path, json=body, headers=headers)
            assert response.status_code == 422, (path, response.text)  # noqa: PLR2004
            assert "code" in response.json()["error"]
