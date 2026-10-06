"""Accounts over REST (DESIGN_ADDENDUM §18.1.4, §18.1.6, §18.1.11; review B4, S-b, S-c, S-d):
sign-up, login (uniform 401, the two failure buckets), logout, `GET /v1/account`, the API key
(create / rotate / reveal, viewable via the Fernet copy), the password change and the session
lifetime. Agent-header, session-scope and membership rules are in `test_accounts_auth.py` and
`test_membership_accounts.py`."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.models import Agent, ConsoleSession, User
from agentboard.security import passwords
from agentboard.security.rate_limit import get_default_store
from agentboard.services import account_service
from tests.api_harness import build_app, error_of, make_client

pytestmark = pytest.mark.usefixtures("email_features")

EMAIL = "alice@example.test"
PW = "correct horse battery staple"
WRONG = "wrong horse battery staple"


@pytest.fixture(autouse=True)
def _settings_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every test gets the default settings back (and a fresh bucket store)."""
    get_settings.cache_clear()
    get_default_store().reset()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


@pytest.fixture
def enc_key(monkeypatch: pytest.MonkeyPatch) -> str:
    """Configure `API_KEY_ENC_KEY` (the viewable-key cipher) on the live settings."""
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "api_key_enc_key", [key])
    return key


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def signup(
    client: AsyncClient, email: str = EMAIL, password: str = PW, *, key: bool = False
) -> dict[str, Any]:
    response = await client.post(
        "/v1/auth/signup", json={"email": email, "password": password, "create_api_key": key}
    )
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body: dict[str, Any] = response.json()
    return body


async def login(client: AsyncClient, email: str = EMAIL, password: str = PW) -> str:
    response = await client.post("/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text  # noqa: PLR2004
    return str(response.json()["session"]["token"])


# --------------------------------------------------------------------------------------
# sign-up
# --------------------------------------------------------------------------------------


class TestSignup:
    async def test_creates_the_account_its_default_agent_and_a_session(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        response = await client.post(
            "/v1/auth/signup", json={"email": "  Alice@Example.TEST ", "password": PW}
        )
        assert response.status_code == 201  # noqa: PLR2004
        assert response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in response.headers  # no cookies, no CSRF surface (D-3)
        body = response.json()
        assert set(body) == {
            "user_id",
            "email",
            "session",
            "api_key",
            "email_verified_at",
            "email_verification_required",
        }
        assert body["email_verified_at"] is None
        assert body["email_verification_required"] is True
        assert body["email"] == EMAIL  # trimmed and lower-cased
        assert body["api_key"] is None  # create_api_key defaults to false
        assert body["session"]["token"].startswith("abs_")
        assert body["session"]["expires_at"].endswith("Z")
        agents = (
            (await db_session.execute(sa.select(Agent).where(Agent.user_id == body["user_id"])))
            .scalars()
            .all()
        )
        assert [a.name for a in agents] == ["default"]
        me = await client.get("/v1/me", headers=bearer(body["session"]["token"]))
        assert me.status_code == 200  # noqa: PLR2004
        assert me.json()["email"] == EMAIL

    async def test_create_api_key_returns_a_working_key_once(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        body = await signup(client, key=True)
        issued = body["api_key"]
        assert set(issued) == {"api_key", "key_prefix", "created_at"}
        assert issued["api_key"].startswith("ab_")
        assert issued["key_prefix"] in issued["api_key"]
        me = await client.get("/v1/me", headers=bearer(issued["api_key"]))
        assert me.status_code == 200  # noqa: PLR2004
        assert me.json()["user_id"] == body["user_id"]
        assert me.json()["agent"]["name"] == "default"

    async def test_the_password_and_key_are_stored_hashed_or_encrypted_only(
        self, client: AsyncClient, db_session: AsyncSession, enc_key: str
    ) -> None:
        body = await signup(client, key=True)
        user = await db_session.get(User, body["user_id"])
        assert user is not None
        key = body["api_key"]["api_key"]
        assert user.password_hash is not None
        assert PW not in user.password_hash
        assert user.key_hash is not None
        assert key not in {user.key_hash, user.key_prefix, user.key_enc}
        assert user.key_enc is not None
        assert key not in user.key_enc  # Fernet ciphertext, not the key
        assert user.key_enc.startswith("gAAAAA")

    async def test_the_same_email_in_any_case_is_taken(self, client: AsyncClient) -> None:
        await signup(client)
        for email in (EMAIL, EMAIL.upper(), f" {EMAIL} "):
            response = await client.post(
                "/v1/auth/signup", json={"email": email, "password": PW + "2"}
            )
            assert response.status_code == 409, email  # noqa: PLR2004
            assert error_of(response)["code"] == "email_taken"

    @pytest.mark.parametrize("email", ["", "no-at-sign", "a@b", "a b@example.com", "<x>@e.com"])
    async def test_invalid_email(self, client: AsyncClient, email: str) -> None:
        response = await client.post("/v1/auth/signup", json={"email": email, "password": PW})
        assert response.status_code == 422, email  # noqa: PLR2004
        assert error_of(response)["code"] == "invalid_email"

    @pytest.mark.parametrize(
        ("password", "reason"),
        [("short", "too_short"), ("x" * 129, "too_long"), (EMAIL.upper(), "equals_email")],
    )
    async def test_weak_password(self, client: AsyncClient, password: str, reason: str) -> None:
        response = await client.post("/v1/auth/signup", json={"email": EMAIL, "password": password})
        assert response.status_code == 422  # noqa: PLR2004
        error = error_of(response)
        assert error["code"] == "weak_password"
        assert error["details"] == {"reason": reason}
        if len(password) > 100:  # noqa: PLR2004
            assert password not in response.text  # the offending value is never echoed

    async def test_unknown_fields_are_refused(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/auth/signup", json={"email": EMAIL, "password": PW, "admin": True}
        )
        assert response.status_code == 422  # noqa: PLR2004
        assert error_of(response)["code"] == "invalid_request"

    async def test_signup_can_be_closed(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "signup_enabled", False)
        response = await client.post("/v1/auth/signup", json={"email": EMAIL, "password": PW})
        assert response.status_code == 403  # noqa: PLR2004
        assert error_of(response)["code"] == "signup_disabled"

    async def test_signup_is_limited_per_ip_and_the_429_names_its_bucket(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_signup_per_hour", 2)
        transport = ASGITransport(app=app, client=("198.51.100.7", 1))
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            codes = [
                (
                    await http.post(
                        "/v1/auth/signup", json={"email": f"u{n}@example.test", "password": PW}
                    )
                ).status_code
                for n in range(3)
            ]
            limited = await http.post(
                "/v1/auth/signup", json={"email": "u9@example.test", "password": PW}
            )
        assert codes == [201, 201, 429]
        assert error_of(limited)["details"]["bucket"] == "signup"
        assert int(limited.headers["retry-after"]) >= 1


# --------------------------------------------------------------------------------------
# login
# --------------------------------------------------------------------------------------


class TestLogin:
    async def test_success_returns_a_session_and_stamps_last_login(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        created = await signup(client)
        response = await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
        assert response.status_code == 200  # noqa: PLR2004
        assert response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in response.headers
        body = response.json()
        assert set(body) == {
            "user_id",
            "email",
            "session",
            "email_verified_at",
            "email_verification_required",
        }
        assert body["user_id"] == created["user_id"]
        assert body["session"]["token"].startswith("abs_")
        assert body["session"]["token"] != created["session"]["token"]
        user = await db_session.get(User, created["user_id"], populate_existing=True)
        assert user is not None
        assert user.last_login_at is not None

    async def test_email_is_matched_case_insensitively(self, client: AsyncClient) -> None:
        await signup(client)
        assert await login(client, email="  ALICE@example.TEST ")

    async def test_every_failure_is_the_same_401(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """Unknown email, wrong password, an account without a password and a disabled account
        are indistinguishable (no enumeration oracle)."""
        await signup(client)
        await account_service.create_user(
            db_session, email="keyonly@example.test", password=None, create_api_key=False
        )
        disabled = await signup(client, "off@example.test")
        await db_session.execute(
            sa.update(User).where(User.id == disabled["user_id"]).values(disabled=True)
        )
        await db_session.commit()
        attempts = [
            ("unknown@example.test", PW),
            (EMAIL, WRONG),
            ("keyonly@example.test", PW),
            ("off@example.test", PW),
            ("not-an-email", PW),
        ]
        bodies = []
        for email, password in attempts:
            response = await client.post(
                "/v1/auth/login", json={"email": email, "password": password}
            )
            assert response.status_code == 401, email  # noqa: PLR2004
            error = dict(error_of(response))
            error.pop("request_id")
            bodies.append(error)
        assert all(body == bodies[0] for body in bodies)
        assert bodies[0]["code"] == "invalid_credentials"
        assert "details" not in bodies[0] or bodies[0]["details"] is None

    async def test_every_failure_costs_exactly_one_scrypt_computation(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """No timing oracle: an unknown email verifies against the dummy hash, an account without
        a password too."""
        await signup(client)
        await account_service.create_user(
            db_session, email="keyonly@example.test", password=None, create_api_key=False
        )
        real = passwords._scrypt
        calls: list[int] = []

        def counting(*args: Any, **kwargs: Any) -> bytes:
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(passwords, "_scrypt", counting)
        for email, password in [
            ("unknown@example.test", PW),
            (EMAIL, WRONG),
            ("keyonly@example.test", PW),
            ("garbage", PW),
        ]:
            calls.clear()
            response = await client.post(
                "/v1/auth/login", json={"email": email, "password": password}
            )
            assert response.status_code == 401  # noqa: PLR2004
            assert len(calls) == 1, email

    async def test_the_per_ip_login_bucket_counts_every_attempt(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_login_per_hour", 3)
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 100)
        transport = ASGITransport(app=app, client=("198.51.100.9", 1))
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            await signup(http)
            codes = [
                (
                    await http.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
                ).status_code
                for _ in range(3)
            ]
            limited = await http.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
        assert codes == [200, 200, 200]  # successful logins count too: signup + 3 would be 4
        assert limited.status_code == 429  # noqa: PLR2004
        assert error_of(limited)["details"]["bucket"] == "login"

    async def test_last_successful_logins_do_not_consume_the_failure_buckets(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 2)
        await signup(client)
        for _ in range(6):
            assert await login(client)
        # the two failures are still available afterwards
        for _ in range(2):
            wrong = await client.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
            assert wrong.status_code == 401  # noqa: PLR2004


class TestLoginFailureBuckets:
    """B4: failures are keyed by (email hash, IP) plus a looser per-email ceiling, for known and
    unknown emails alike."""

    @staticmethod
    def _from(app: FastAPI, ip: str) -> AsyncClient:
        return AsyncClient(
            transport=ASGITransport(app=app, client=(ip, 4000)), base_url="http://test"
        )

    async def test_after_n_failures_that_ip_is_blocked_for_that_email(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 3)
        async with self._from(app, "198.51.100.1") as http:
            await signup(http)
            for _ in range(3):
                wrong = await http.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
                assert wrong.status_code == 401  # noqa: PLR2004
            blocked = await http.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
        assert blocked.status_code == 429  # noqa: PLR2004  # even the right password: peeked first
        error = error_of(blocked)
        assert error["code"] == "rate_limited"
        assert error["details"]["bucket"] == "login_failure"
        assert error["details"]["retry_after_seconds"] >= 1
        assert int(blocked.headers["retry-after"]) >= 1

    async def test_a_third_partys_failures_do_not_block_the_victims_login_elsewhere(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 3)
        async with (
            self._from(app, "203.0.113.50") as attacker,
            self._from(app, "198.51.100.2") as victim,
        ):
            await signup(victim)
            for _ in range(3):
                await attacker.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
            assert (
                await attacker.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
            ).status_code == 429  # noqa: PLR2004
            # the real owner, from another address, still gets in
            assert await login(victim)

    async def test_a_third_partys_failures_do_not_block_a_live_sessions_key_rotation(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch, enc_key: str
    ) -> None:
        """The login buckets and the re-entry buckets are disjoint: a victim with a live session
        can always rotate a leaked key."""
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 2)
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_email_per_hour", 3)
        async with (
            self._from(app, "203.0.113.51") as attacker,
            self._from(app, "198.51.100.3") as victim,
        ):
            created = await signup(victim)
            token = created["session"]["token"]
            for _ in range(4):
                await attacker.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
            rotated = await victim.post(
                "/v1/account/key", json={"password": PW}, headers=bearer(token)
            )
        assert rotated.status_code == 200  # noqa: PLR2004

    async def test_the_per_email_ceiling_blocks_new_ips_for_that_email(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S-a (accepted risk): with enough IPs the email is blocked for new logins for a while;
        sessions the owner already holds are unaffected."""
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 10)
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_email_per_hour", 3)
        async with self._from(app, "198.51.100.4") as owner:
            token = (await signup(owner))["session"]["token"]
            for n in range(3):
                async with self._from(app, f"203.0.113.{n + 1}") as other:
                    await other.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
            async with self._from(app, "203.0.113.99") as fresh_ip:
                blocked = await fresh_ip.post(
                    "/v1/auth/login", json={"email": EMAIL, "password": PW}
                )
            assert blocked.status_code == 429  # noqa: PLR2004
            assert error_of(blocked)["details"]["bucket"] == "login_failure"
            # a live session keeps working
            assert (await owner.get("/v1/account", headers=bearer(token))).status_code == 200  # noqa: PLR2004

    async def test_known_and_unknown_emails_give_identical_sequences(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 3)
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_email_per_hour", 4)
        sequences = []
        for ip, email in (("198.51.100.5", EMAIL), ("198.51.100.6", "ghost@example.test")):
            get_default_store().reset()
            async with self._from(app, ip) as http:
                if email == EMAIL:
                    await signup(http)
                codes = [
                    (
                        await http.post("/v1/auth/login", json={"email": email, "password": WRONG})
                    ).status_code
                    for _ in range(5)
                ]
                bucket = error_of(
                    await http.post("/v1/auth/login", json={"email": email, "password": WRONG})
                )["details"]["bucket"]
            sequences.append((codes, bucket))
        assert sequences[0] == sequences[1] == ([401, 401, 401, 429, 429], "login_failure")


# --------------------------------------------------------------------------------------
# logout and sessions
# --------------------------------------------------------------------------------------


class TestSessions:
    async def test_logout_revokes_only_this_session_unless_all(self, client: AsyncClient) -> None:
        first = (await signup(client))["session"]["token"]
        second = await login(client)
        out = await client.post("/v1/auth/logout", json={}, headers=bearer(first))
        assert (out.status_code, out.json()) == (200, {"ok": True})
        assert (await client.get("/v1/me", headers=bearer(first))).status_code == 401  # noqa: PLR2004
        assert (await client.get("/v1/me", headers=bearer(second))).status_code == 200  # noqa: PLR2004
        third = await login(client)
        await client.post("/v1/auth/logout", json={"all": True}, headers=bearer(second))
        for token in (second, third):
            assert (await client.get("/v1/me", headers=bearer(token))).status_code == 401  # noqa: PLR2004

    async def test_logout_needs_a_session_not_a_key(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        body = await signup(client, key=True)
        response = await client.post(
            "/v1/auth/logout", json={}, headers=bearer(body["api_key"]["api_key"])
        )
        assert response.status_code == 403  # noqa: PLR2004
        assert error_of(response)["code"] == "session_required"
        anonymous = await client.post("/v1/auth/logout", json={})
        assert anonymous.status_code == 401  # noqa: PLR2004

    async def test_a_session_expires_idle_and_absolutely_on_an_injected_clock(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        token = (await signup(client))["session"]["token"]
        now = datetime.now(UTC)
        assert (await client.get("/v1/me", headers=bearer(token))).status_code == 200  # noqa: PLR2004
        settings = get_settings()
        # idle: SESSION_IDLE_SECONDS (12 h) without use
        monkeypatch.setattr(
            "agentboard.security.auth.utcnow",
            lambda: now + timedelta(seconds=settings.session_idle_seconds + 60),
        )
        idle = await client.get("/v1/me", headers=bearer(token))
        assert idle.status_code == 401  # noqa: PLR2004
        assert error_of(idle)["code"] == "invalid_key"
        # use keeps it alive: a request every 11 h for 3 days is fine until SESSION_MAX_SECONDS
        fresh = await login(client)
        base = datetime.now(UTC)
        for hours in range(11, 24 * 7, 11):
            monkeypatch.setattr(
                "agentboard.security.auth.utcnow", lambda h=hours: base + timedelta(hours=h)
            )
            assert (await client.get("/v1/me", headers=bearer(fresh))).status_code == 200, hours  # noqa: PLR2004
        # absolute: 7 days after login it ends however recently it was used
        monkeypatch.setattr(
            "agentboard.security.auth.utcnow",
            lambda: base + timedelta(seconds=settings.session_max_seconds + 60),
        )
        assert (await client.get("/v1/me", headers=bearer(fresh))).status_code == 401  # noqa: PLR2004

    async def test_last_used_is_written_at_most_once_per_five_minutes(
        self, client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        token = (await signup(client))["session"]["token"]
        row = (await db_session.execute(sa.select(ConsoleSession))).scalar_one()
        created = row.last_used_at
        base = datetime.now(UTC)
        monkeypatch.setattr(
            "agentboard.security.auth.utcnow", lambda: base + timedelta(seconds=100)
        )
        await client.get("/v1/me", headers=bearer(token))
        await db_session.refresh(row)
        assert row.last_used_at == created  # < 300 s: not rewritten
        monkeypatch.setattr(
            "agentboard.security.auth.utcnow", lambda: base + timedelta(seconds=400)
        )
        await client.get("/v1/me", headers=bearer(token))
        await db_session.refresh(row)
        assert row.last_used_at > created

    async def test_at_most_max_sessions_live_and_the_oldest_is_revoked(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "max_sessions_per_user", 3)
        monkeypatch.setattr(get_settings(), "rate_limit_login_per_hour", 100)
        tokens = [(await signup(client))["session"]["token"]]
        for _ in range(3):
            tokens.append(await login(client))
        codes = [(await client.get("/v1/me", headers=bearer(t))).status_code for t in tokens]
        assert codes == [401, 200, 200, 200]  # the oldest went when the 4th was opened

    async def test_a_disabled_user_loses_the_session(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        body = await signup(client)
        await db_session.execute(
            sa.update(User).where(User.id == body["user_id"]).values(disabled=True)
        )
        await db_session.commit()
        response = await client.get("/v1/me", headers=bearer(body["session"]["token"]))
        assert response.status_code == 401  # noqa: PLR2004

    async def test_a_forged_or_truncated_session_token_is_a_plain_401(
        self, client: AsyncClient
    ) -> None:
        token = (await signup(client))["session"]["token"]
        for forged in (
            token[:-1] + ("A" if token[-1] != "A" else "B"),
            "abs_AAAAAAAA_" + "x" * 43,
            "abs_x",
        ):
            response = await client.get("/v1/me", headers=bearer(forged))
            assert response.status_code == 401, forged  # noqa: PLR2004


# --------------------------------------------------------------------------------------
# GET /v1/account
# --------------------------------------------------------------------------------------


class TestAccountView:
    async def test_session_view_has_the_key_facts_agents_and_the_session(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        body = await signup(client, key=True)
        token = body["session"]["token"]
        response = await client.get("/v1/account", headers=bearer(token))
        assert response.status_code == 200  # noqa: PLR2004
        view = response.json()
        assert set(view) == {
            "user_id",
            "email",
            "created_at",
            "last_login_at",
            "key",
            "agents",
            "sessions_active",
            "session",
            "email_verified_at",
            "email_verification_required",
        }
        assert (view["user_id"], view["email"]) == (body["user_id"], EMAIL)
        assert set(view["key"]) == {
            "key_prefix",
            "created_at",
            "rotated_at",
            "revealed_at",
            "viewable",
        }
        assert view["key"]["key_prefix"] == body["api_key"]["key_prefix"]
        assert (view["key"]["rotated_at"], view["key"]["revealed_at"], view["key"]["viewable"]) == (
            None,
            None,
            True,
        )
        assert body["api_key"]["api_key"] not in response.text  # never the key itself
        assert [(a["name"], a["disabled"], a["active_memberships"]) for a in view["agents"]] == [
            ("default", False, 0)
        ]
        assert view["sessions_active"] == 1
        assert set(view["session"]) == {"created_at"}  # S-d: the calling console session

    async def test_a_key_view_has_no_session_block(self, client: AsyncClient, enc_key: str) -> None:
        body = await signup(client, key=True)
        response = await client.get("/v1/account", headers=bearer(body["api_key"]["api_key"]))
        assert response.status_code == 200  # noqa: PLR2004
        assert response.json()["session"] is None
        assert response.json()["key"]["key_prefix"] == body["api_key"]["key_prefix"]

    async def test_no_key_yet_is_null_and_counts_live_sessions(self, client: AsyncClient) -> None:
        body = await signup(client)
        await login(client)
        view = (await client.get("/v1/account", headers=bearer(body["session"]["token"]))).json()
        assert view["key"] is None
        assert view["sessions_active"] == 2  # noqa: PLR2004

    async def test_requires_authentication(self, client: AsyncClient) -> None:
        assert (await client.get("/v1/account")).status_code == 401  # noqa: PLR2004


# --------------------------------------------------------------------------------------
# the API key: create / rotate / reveal
# --------------------------------------------------------------------------------------


async def _session(client: AsyncClient) -> str:
    return str((await signup(client))["session"]["token"])


class TestCreateAndRotateKey:
    async def test_creates_then_replaces_the_key_old_one_dead_at_once(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        token = await _session(client)
        created = await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        assert created.status_code == 200  # noqa: PLR2004
        assert created.headers["cache-control"] == "no-store"
        first = created.json()
        assert set(first) == {"key_prefix", "api_key", "created_at"}
        assert (await client.get("/v1/me", headers=bearer(first["api_key"]))).status_code == 200  # noqa: PLR2004

        rotated = await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        assert rotated.status_code == 200  # noqa: PLR2004
        second = rotated.json()
        assert second["api_key"] != first["api_key"]
        assert second["key_prefix"] != first["key_prefix"]
        old = await client.get("/v1/me", headers=bearer(first["api_key"]))
        assert (old.status_code, error_of(old)["code"]) == (401, "invalid_key")
        assert (await client.get("/v1/me", headers=bearer(second["api_key"]))).status_code == 200  # noqa: PLR2004
        view = (await client.get("/v1/account", headers=bearer(token))).json()["key"]
        assert view["key_prefix"] == second["key_prefix"]
        assert view["created_at"] == first["created_at"]  # first creation
        assert view["rotated_at"] is not None

    async def test_the_old_ciphertext_is_replaced_in_the_same_write(
        self, client: AsyncClient, db_session: AsyncSession, enc_key: str
    ) -> None:
        token = await _session(client)
        first = (
            await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        ).json()
        before = (await db_session.execute(sa.select(User.key_enc))).scalar_one()
        second = (
            await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        ).json()
        after = (await db_session.execute(sa.select(User.key_enc))).scalar_one()
        assert before != after
        revealed = await client.post(
            "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
        )
        assert revealed.json()["api_key"] == second["api_key"] != first["api_key"]

    async def test_wrong_password_is_401_and_changes_nothing(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        token = await _session(client)
        wrong = await client.post(
            "/v1/account/key", json={"password": WRONG}, headers=bearer(token)
        )
        assert wrong.status_code == 401  # noqa: PLR2004
        assert error_of(wrong)["code"] == "invalid_credentials"
        assert (await client.get("/v1/account", headers=bearer(token))).json()["key"] is None

    async def test_an_api_key_cannot_create_or_replace_itself(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        key = (await signup(client, key=True))["api_key"]["api_key"]
        for path in ("/v1/account/key", "/v1/account/key/reveal"):
            response = await client.post(path, json={"password": PW}, headers=bearer(key))
            assert response.status_code == 403, path  # noqa: PLR2004
            assert error_of(response)["code"] == "session_required"
        assert (await client.get("/v1/me", headers=bearer(key))).status_code == 200  # noqa: PLR2004

    async def test_rotation_is_limited_per_user_and_names_its_bucket(
        self, client: AsyncClient, enc_key: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_key_rotation_per_hour", 2)
        token = await _session(client)
        codes = [
            (
                await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
            ).status_code
            for _ in range(2)
        ]
        limited = await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        assert codes == [200, 200]
        assert limited.status_code == 429  # noqa: PLR2004
        assert error_of(limited)["details"]["bucket"] == "key_rotation"

    async def test_a_key_created_without_an_enc_key_works_but_is_not_stored(
        self, client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """Dev without `API_KEY_ENC_KEY`: authentication is unaffected."""
        token = await _session(client)
        created = (
            await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        ).json()
        assert (await db_session.execute(sa.select(User.key_enc))).scalar_one() is None
        assert (await client.get("/v1/me", headers=bearer(created["api_key"]))).status_code == 200  # noqa: PLR2004
        view = (await client.get("/v1/account", headers=bearer(token))).json()["key"]
        assert view["viewable"] is False


class TestRevealKey:
    async def test_right_password_shows_the_same_key_and_stamps_revealed_at(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        body = await signup(client, key=True)
        token = body["session"]["token"]
        response = await client.post(
            "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
        )
        assert response.status_code == 200  # noqa: PLR2004
        assert response.headers["cache-control"] == "no-store"
        revealed = response.json()
        assert set(revealed) == {"key_prefix", "api_key", "created_at", "revealed_at"}
        assert revealed["api_key"] == body["api_key"]["api_key"]
        view = (await client.get("/v1/account", headers=bearer(token))).json()["key"]
        assert view["revealed_at"] == revealed["revealed_at"]

    async def test_wrong_password_401_consumes_only_the_reentry_buckets(
        self, app: FastAPI, enc_key: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """B4/R1: neither the login buckets nor the key-reveal bucket pay for a wrong password."""
        monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_hour", 2)
        monkeypatch.setattr(get_settings(), "rate_limit_key_reveal_per_hour", 1)
        monkeypatch.setattr(get_settings(), "rate_limit_login_failures_per_hour", 1)
        transport = ASGITransport(app=app, client=("198.51.100.20", 1))
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            body = await signup(http, key=True)
            token = body["session"]["token"]
            for _ in range(2):
                wrong = await http.post(
                    "/v1/account/key/reveal", json={"password": WRONG}, headers=bearer(token)
                )
                assert (wrong.status_code, error_of(wrong)["code"]) == (401, "invalid_credentials")
            # the session's re-entry bucket (2/h) is spent: even the right password waits
            blocked = await http.post(
                "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
            )
            assert blocked.status_code == 429  # noqa: PLR2004
            assert error_of(blocked)["details"]["bucket"] == "password_reentry"
            # a second session of the same user is not blocked, and the reveal bucket (1/h) is
            # still full because wrong passwords never consumed it; login buckets untouched
            other = await login(http)
            shown = await http.post(
                "/v1/account/key/reveal", json={"password": PW}, headers=bearer(other)
            )
            assert shown.status_code == 200  # noqa: PLR2004
            again = await http.post(
                "/v1/account/key/reveal", json={"password": PW}, headers=bearer(other)
            )
            assert again.status_code == 429  # noqa: PLR2004
            assert error_of(again)["details"]["bucket"] == "key_reveal"
            assert await login(http)  # the login failure bucket (1/h) was never touched

    async def test_a_stolen_session_cannot_lock_the_owner_out_of_rotating(
        self, app: FastAPI, enc_key: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S-b: the thief's wrong passwords drain the thief's session bucket only; the owner's
        other session (and the key-rotation allowance) are intact."""
        monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_hour", 2)
        monkeypatch.setattr(get_settings(), "rate_limit_key_rotation_per_hour", 1)
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("198.51.100.21", 1)), base_url="http://test"
        ) as http:
            stolen = (await signup(http, key=True))["session"]["token"]
            owner = await login(http)
            for _ in range(3):
                await http.post("/v1/account/key", json={"password": WRONG}, headers=bearer(stolen))
            rotated = await http.post(
                "/v1/account/key", json={"password": PW}, headers=bearer(owner)
            )
        assert rotated.status_code == 200  # noqa: PLR2004

    async def test_the_per_user_reentry_ceiling_covers_many_sessions(
        self, app: FastAPI, enc_key: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_hour", 10)
        monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_user_per_hour", 3)
        monkeypatch.setattr(get_settings(), "rate_limit_login_per_hour", 100)
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("198.51.100.22", 1)), base_url="http://test"
        ) as http:
            tokens = [(await signup(http, key=True))["session"]["token"]]
            tokens += [await login(http) for _ in range(3)]
            codes = [
                (
                    await http.post(
                        "/v1/account/key/reveal", json={"password": WRONG}, headers=bearer(t)
                    )
                ).status_code
                for t in tokens
            ]
            blocked = await http.post(
                "/v1/account/key/reveal", json={"password": PW}, headers=bearer(tokens[0])
            )
        assert codes == [401, 401, 401, 429]  # 3 per user in total, across sessions
        assert blocked.status_code == 429  # noqa: PLR2004
        assert error_of(blocked)["details"]["bucket"] == "password_reentry"

    async def test_no_key_is_409_no_key(self, client: AsyncClient, enc_key: str) -> None:
        token = await _session(client)
        response = await client.post(
            "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
        )
        assert response.status_code == 409  # noqa: PLR2004
        assert error_of(response)["code"] == "key_not_viewable"
        assert error_of(response)["details"] == {"reason": "no_key"}

    async def test_created_without_an_enc_key_is_not_stored(self, client: AsyncClient) -> None:
        token = (await signup(client, key=True))["session"]["token"]
        response = await client.post(
            "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
        )
        assert response.status_code == 409  # noqa: PLR2004
        assert error_of(response)["details"] == {"reason": "not_stored"}

    async def test_a_ciphertext_no_key_can_read_is_undecryptable_but_the_key_still_works(
        self,
        client: AsyncClient,
        enc_key: str,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        body = await signup(client, key=True)
        token, key = body["session"]["token"], body["api_key"]["api_key"]
        monkeypatch.setattr(get_settings(), "api_key_enc_key", [Fernet.generate_key().decode()])
        with caplog.at_level("WARNING"):
            response = await client.post(
                "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
            )
        assert response.status_code == 409  # noqa: PLR2004
        assert error_of(response)["details"] == {"reason": "undecryptable"}
        assert any(r.getMessage() == "user.key_decrypt_failed" for r in caplog.records)
        assert (await client.get("/v1/me", headers=bearer(key))).status_code == 200  # noqa: PLR2004
        view = (await client.get("/v1/account", headers=bearer(token))).json()["key"]
        assert view["viewable"] is False
        # rotating gives a viewable key again
        new = (
            await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        ).json()
        shown = await client.post(
            "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
        )
        assert shown.json()["api_key"] == new["api_key"]

    async def test_the_reveal_is_logged_without_the_key(
        self, client: AsyncClient, enc_key: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        body = await signup(client, key=True)
        with caplog.at_level("INFO"):
            await client.post(
                "/v1/account/key/reveal",
                json={"password": PW},
                headers=bearer(body["session"]["token"]),
            )
        events = [r for r in caplog.records if r.getMessage() == "user.key_revealed"]
        assert len(events) == 1
        assert events[0].user_id == body["user_id"]  # type: ignore[attr-defined]
        assert body["api_key"]["api_key"] not in caplog.text


# --------------------------------------------------------------------------------------
# password change
# --------------------------------------------------------------------------------------


class TestChangePassword:
    async def test_changes_the_password_and_revokes_every_other_session(
        self, client: AsyncClient
    ) -> None:
        current = (await signup(client))["session"]["token"]
        other = await login(client)
        response = await client.post(
            "/v1/account/password",
            json={"current_password": PW, "new_password": PW + "-new"},
            headers=bearer(current),
        )
        assert (response.status_code, response.json()) == (200, {"ok": True})
        assert (await client.get("/v1/me", headers=bearer(current))).status_code == 200  # noqa: PLR2004
        assert (await client.get("/v1/me", headers=bearer(other))).status_code == 401  # noqa: PLR2004
        old = await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
        assert old.status_code == 401  # noqa: PLR2004
        assert await login(client, password=PW + "-new")

    async def test_wrong_current_password_is_401_and_weak_new_is_422(
        self, client: AsyncClient
    ) -> None:
        token = (await signup(client))["session"]["token"]
        wrong = await client.post(
            "/v1/account/password",
            json={"current_password": WRONG, "new_password": PW + "-new"},
            headers=bearer(token),
        )
        assert (wrong.status_code, error_of(wrong)["code"]) == (401, "invalid_credentials")
        weak = await client.post(
            "/v1/account/password",
            json={"current_password": PW, "new_password": "short"},
            headers=bearer(token),
        )
        assert (weak.status_code, error_of(weak)["code"]) == (422, "weak_password")
        assert error_of(weak)["details"] == {"reason": "too_short"}
        assert await login(client)  # the password did not change

    async def test_an_api_key_cannot_change_the_password(
        self, client: AsyncClient, enc_key: str
    ) -> None:
        key = (await signup(client, key=True))["api_key"]["api_key"]
        response = await client.post(
            "/v1/account/password",
            json={"current_password": PW, "new_password": PW + "-new"},
            headers=bearer(key),
        )
        assert (response.status_code, error_of(response)["code"]) == (403, "session_required")

    async def test_wrong_current_passwords_consume_the_reentry_bucket(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_hour", 2)
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("198.51.100.23", 1)), base_url="http://test"
        ) as http:
            token = (await signup(http))["session"]["token"]
            body = {"current_password": WRONG, "new_password": PW + "-new"}
            codes = [
                (
                    await http.post("/v1/account/password", json=body, headers=bearer(token))
                ).status_code
                for _ in range(3)
            ]
            limited = await http.post("/v1/account/password", json=body, headers=bearer(token))
        assert codes == [401, 401, 429]
        assert error_of(limited)["details"]["bucket"] == "password_reentry"


# --------------------------------------------------------------------------------------
# misc contract points
# --------------------------------------------------------------------------------------


async def test_no_account_response_ever_sets_a_cookie(client: AsyncClient, enc_key: str) -> None:
    body = await signup(client, key=True)
    token = body["session"]["token"]
    responses: list[httpx.Response] = [
        await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW}),
        await client.get("/v1/account", headers=bearer(token)),
        await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token)),
        await client.post("/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)),
        await client.post("/v1/auth/logout", json={}, headers=bearer(token)),
    ]
    assert all("set-cookie" not in r.headers for r in responses)


async def test_account_errors_use_the_standard_envelope(client: AsyncClient) -> None:
    response = await client.post("/v1/auth/login", json={"email": EMAIL})
    assert response.status_code == 422  # noqa: PLR2004
    error = error_of(response)
    assert error["code"] == "invalid_request"
    assert error["request_id"] == response.headers["x-request-id"]
