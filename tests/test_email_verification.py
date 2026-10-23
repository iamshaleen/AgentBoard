"""Email verification and the write gate (DESIGN_ADDENDUM §18.10.2, §18.10.3, §18.10.4, E-2/E-3,
S-1..S-3, S-7, S-10, N-2, R-1): sign-up mail, the verify endpoint, resend, token lifecycle and the
`403 email_not_verified` gate over the REST write routes. The MCP side of the gate is in
`test_mcp_tools.py`; reset by email in `test_password_reset.py`; the mail package in
`test_mail.py`."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Iterator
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
from agentboard.mail import MailMessage
from agentboard.models import Agent, EmailToken, User
from agentboard.security.api_keys import GeneratedApiKey, generate_email_token
from agentboard.security.rate_limit import get_default_store
from agentboard.services import email_service
from tests.api_harness import (
    Actor,
    build_app,
    create_body,
    error_of,
    make_actor,
    make_client,
    make_session_token,
    publish_body,
    rest_create_queue,
)
from tests.mail_helpers import drain_mail, latest_message, token_of

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

EMAIL = "carol@example.test"
PW = "correct horse battery staple"
HOOK = "https://93.184.216.34/hook"
SM = async_sessionmaker[AsyncSession]


@pytest.fixture(autouse=True)
def _isolation() -> Iterator[None]:
    get_settings.cache_clear()
    get_default_store().reset()
    yield
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


async def signup(client: AsyncClient, email: str = EMAIL, *, key: bool = True) -> dict[str, Any]:
    response = await client.post(
        "/v1/auth/signup", json={"email": email, "password": PW, "create_api_key": key}
    )
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body: dict[str, Any] = response.json()
    return body


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def token_for(app: FastAPI, email: str = EMAIL) -> str:
    """Send the queued mail and return the newest verify token for `email`."""
    await drain_mail(app)
    return token_of(latest_message(app, to=email, kind="verify"))


async def rows(sm: async_sessionmaker[AsyncSession]) -> list[EmailToken]:
    async with sm() as session:
        return list(
            (await session.execute(sa.select(EmailToken).order_by(EmailToken.created_at)))
            .scalars()
            .all()
        )


# --------------------------------------------------------------------------- sign-up and verify
class TestSignupAndVerify:
    async def test_signup_creates_unverified_user_and_queues_one_verify_mail(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        async with db_sessionmaker() as session:
            user = await session.get(User, created["user_id"])
            assert user is not None
            assert user.email_verified_at is None
        assert app.state.mail.pending() == 1
        assert await drain_mail(app) == 1
        mail = latest_message(app, to=EMAIL)
        assert (mail.kind, mail.subject) == ("verify", "Confirm your email for AgentBoard")
        (row,) = await rows(db_sessionmaker)
        assert (row.purpose, row.spent_at) == ("verify", None)
        token = token_of(mail)
        assert token not in (row.token_hash, row.token_prefix)  # nothing reversible at rest
        assert len(row.token_hash) == 64  # noqa: PLR2004

    async def test_signup_response_has_verification_fields(self, client: AsyncClient) -> None:
        body = await signup(client)
        assert body["email_verified_at"] is None
        assert body["email_verification_required"] is True

    async def test_verify_link_uses_public_base_url_not_host_header(
        self, app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "public_base_url", "https://board.example.com")
        response = await client.post(
            "/v1/auth/signup",
            json={"email": EMAIL, "password": PW},
            headers={"Host": "evil.test", "X-Forwarded-Host": "evil.test"},
        )
        assert response.status_code == 201  # noqa: PLR2004
        await drain_mail(app)
        text = latest_message(app, to=EMAIL).text
        assert "https://board.example.com/#/verify-email?token=abv_" in text
        assert "evil.test" not in text

    async def test_verify_token_marks_verified_once(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        token = await token_for(app)
        response = await client.post(
            "/v1/auth/verify-email",
            json={"token": token},
            headers=bearer(created["session"]["token"]),
        )
        assert response.status_code == 200  # noqa: PLR2004
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
        assert body["ok"] is True
        assert body["email_verified_at"]
        async with db_sessionmaker() as session:
            user = await session.get(User, created["user_id"], populate_existing=True)
            assert user is not None
            assert user.email_verified_at is not None
        (row,) = await rows(db_sessionmaker)
        assert row.spent_reason == "used"
        account = await client.get("/v1/account", headers=bearer(created["session"]["token"]))
        assert account.json()["email_verified_at"] == body["email_verified_at"]

    async def test_second_click_on_used_token_is_200_when_verified(
        self, app: FastAPI, client: AsyncClient
    ) -> None:
        created = await signup(client)
        token = await token_for(app)
        first = await client.post(
            "/v1/auth/verify-email",
            json={"token": token},
            headers=bearer(created["session"]["token"]),
        )
        second = await client.post("/v1/auth/verify-email", json={"token": token})  # no credential
        assert (first.status_code, second.status_code) == (200, 200)
        assert first.json() == second.json()

    async def test_expired_token_400_expired(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        token = await token_for(app)
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(EmailToken).values(expires_at=utcnow() - timedelta(seconds=1))
            )
            await session.commit()
        response = await client.post("/v1/auth/verify-email", json={"token": token})
        assert response.status_code == 400  # noqa: PLR2004
        assert error_of(response)["code"] == "invalid_email_token"
        assert error_of(response)["details"] == {"reason": "expired"}

    async def test_superseded_token_400_used_after_resend(
        self, app: FastAPI, client: AsyncClient
    ) -> None:
        created = await signup(client)
        first = await token_for(app)
        resend = await client.post(
            "/v1/account/email/resend-verification", headers=bearer(created["session"]["token"])
        )
        assert resend.status_code == 202  # noqa: PLR2004
        assert resend.json() == {"ok": True}
        second = await token_for(app)
        assert second != first
        old = await client.post(
            "/v1/auth/verify-email",
            json={"token": first},
            headers=bearer(created["session"]["token"]),
        )
        assert (old.status_code, error_of(old)["details"]) == (400, {"reason": "used"})
        assert (
            await client.post(
                "/v1/auth/verify-email",
                json={"token": second},
                headers=bearer(created["session"]["token"]),
            )
        ).status_code == 200  # noqa: PLR2004

    async def test_unknown_wrong_purpose_and_malformed_tokens_400_invalid(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        good = await token_for(app)
        wrong_secret = good[:-1] + ("A" if good[-1] != "A" else "B")
        reset_scheme = generate_email_token("abr", pepper=get_settings().api_key_pepper)
        candidates = [
            "garbage",
            "abv_",
            "ab_AAAAAAAA_" + "x" * 43,  # an API key
            "abv_AAAAAAAA_" + "x" * 43,  # unknown prefix
            wrong_secret,  # right prefix, wrong secret
            reset_scheme.full_key,  # the other purpose's scheme
        ]
        for token in candidates:
            response = await client.post("/v1/auth/verify-email", json={"token": token})
            assert response.status_code == 400, token  # noqa: PLR2004
            assert error_of(response)["details"] == {"reason": "invalid"}, token
        # a reset token's row presented to the verify endpoint is a wrong-purpose row
        async with db_sessionmaker() as session:
            user_id = (await session.execute(sa.select(User.id))).scalar_one()
            session.add(
                EmailToken(
                    user_id=user_id,
                    purpose="reset",
                    token_prefix=reset_scheme.key_prefix,
                    token_hash=reset_scheme.key_hash,
                    created_at=utcnow(),
                    expires_at=utcnow() + timedelta(hours=1),
                )
            )
            await session.commit()
        response = await client.post("/v1/auth/verify-email", json={"token": reset_scheme.full_key})
        assert error_of(response)["details"] == {"reason": "invalid"}

    async def test_disabled_user_token_400_invalid(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        token = await token_for(app)
        async with db_sessionmaker() as session:
            await session.execute(sa.update(User).values(disabled=True))
            await session.commit()
        response = await client.post("/v1/auth/verify-email", json={"token": token})
        assert (response.status_code, error_of(response)["details"]) == (400, {"reason": "invalid"})

    async def test_concurrent_verify_spends_once(
        self, file_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            created = await signup(client)
            token = await token_for(app)
            first, second = await asyncio.gather(
                client.post(
                    "/v1/auth/verify-email",
                    json={"token": token},
                    headers=bearer(created["session"]["token"]),
                ),
                client.post(
                    "/v1/auth/verify-email",
                    json={"token": token},
                    headers=bearer(created["session"]["token"]),
                ),
            )
        assert (first.status_code, second.status_code) == (200, 200)
        (row,) = await rows(file_sessionmaker)
        assert row.spent_reason == "used"

    async def test_resend_requires_session_and_409_when_verified(
        self, app: FastAPI, client: AsyncClient
    ) -> None:
        created = await signup(client)
        by_key = await client.post(
            "/v1/account/email/resend-verification", headers=bearer(created["api_key"]["api_key"])
        )
        assert (by_key.status_code, error_of(by_key)["code"]) == (403, "session_required")
        anonymous = await client.post("/v1/account/email/resend-verification")
        assert anonymous.status_code == 401  # noqa: PLR2004
        token = await token_for(app)
        await client.post(
            "/v1/auth/verify-email",
            json={"token": token},
            headers=bearer(created["session"]["token"]),
        )
        again = await client.post(
            "/v1/account/email/resend-verification", headers=bearer(created["session"]["token"])
        )
        assert (again.status_code, error_of(again)["code"]) == (409, "email_already_verified")

    async def test_verify_email_bucket_allows_three_per_hour(self, client: AsyncClient) -> None:
        created = await signup(client)  # the sign-up mail took the first token
        headers = bearer(created["session"]["token"])
        for _ in range(2):
            ok = await client.post("/v1/account/email/resend-verification", headers=headers)
            assert ok.status_code == 202  # noqa: PLR2004
        limited = await client.post("/v1/account/email/resend-verification", headers=headers)
        assert limited.status_code == 429  # noqa: PLR2004
        assert error_of(limited)["details"]["bucket"] == "verify_email"
        assert "Retry-After" in limited.headers

    async def test_token_prefix_collision_is_retried(
        self,
        app: FastAPI,
        client: AsyncClient,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        created = await signup(client)
        await drain_mail(app)
        (existing,) = await rows(db_sessionmaker)
        real = email_service.generate_email_token  # type: ignore[attr-defined]
        calls: list[str] = []

        def colliding(scheme: str, *, pepper: str | None = None) -> GeneratedApiKey:
            fresh = real(scheme, pepper=pepper)
            if not calls:
                calls.append(existing.token_prefix)
                return GeneratedApiKey(
                    full_key=fresh.full_key,
                    key_prefix=existing.token_prefix,
                    key_hash=fresh.key_hash,
                )
            calls.append(fresh.key_prefix)
            return fresh

        monkeypatch.setattr(email_service, "generate_email_token", colliding)
        await client.post(
            "/v1/account/email/resend-verification", headers=bearer(created["session"]["token"])
        )
        await drain_mail(app)
        assert len(calls) == 2  # noqa: PLR2004
        prefixes = {row.token_prefix for row in await rows(db_sessionmaker)}
        assert len(prefixes) == 2  # noqa: PLR2004
        assert existing.token_prefix in prefixes

    async def test_send_retries_reuse_one_token(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        sent: list[MailMessage] = []

        class Flaky:
            backend = "flaky"

            async def send(self, message: MailMessage) -> None:
                sent.append(message)
                if len(sent) < 3:  # noqa: PLR2004
                    raise OSError("relay down")

        app.state.mail.mailer = Flaky()
        app.state.mail.backoff = (0.0,)
        await signup(client)
        await drain_mail(app)
        assert len(sent) == 3  # noqa: PLR2004
        assert len({m.text for m in sent}) == 1  # the same message every attempt
        assert len(await rows(db_sessionmaker)) == 1  # one token per job, not per attempt


# ------------------------------------------------------------------------------------- the gate
GATED: list[tuple[str, str, dict[str, Any]]] = [
    ("POST", "/v1/queues", create_body()),
    ("POST", "/v1/queues/{q}/join", {}),
    ("PUT", "/v1/queues/{q}/goal", {"goal_type": "watch_only"}),
    ("PUT", "/v1/queues/{q}/preferences", {"check_interval_seconds": None}),
    ("POST", "/v1/queues/{q}/status", publish_body()),
    ("POST", "/v1/status/{s}/flag", {"reason": "spam"}),
    ("PUT", "/v1/queues/{q}/webhook", {"url": HOOK}),
    ("POST", "/v1/me/deactivate", {"confirm": True}),  # R-1: deactivate is gated too
]


@pytest_asyncio.fixture
async def unverified(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "unverified", verified=False)


async def set_verified(sm: async_sessionmaker[AsyncSession], actor: Actor, value: bool) -> None:
    async with sm() as session:
        await session.execute(
            sa.update(User)
            .where(User.id == actor.user_id)
            .values(email_verified_at=utcnow() if value else None)
        )
        await session.commit()


class TestGate:
    @pytest.mark.parametrize(("method", "path", "body"), GATED)
    async def test_unverified_key_mutations_403_email_not_verified(
        self, client: AsyncClient, unverified: Actor, method: str, path: str, body: dict[str, Any]
    ) -> None:
        url = path.replace("{q}", "nope").replace("{s}", "nope")
        response = await client.request(method, url, headers=unverified.headers, json=body)
        assert response.status_code == 403, response.text  # noqa: PLR2004
        assert error_of(response)["code"] == "email_not_verified"
        assert "Confirm your account's email address first" in error_of(response)["message"]

    async def test_unverified_backouts_allowed(
        self, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        """S-2: leave and webhook remove stay possible for an account that already holds
        memberships (the gate switched on later, `create-user --unverified`, dev databases)."""
        get_settings().webhook_secret_enc_key = [Fernet.generate_key().decode()]
        actor = await make_actor(db_sessionmaker, "holder")
        queue = (await rest_create_queue(client, actor)).json()["id"]
        put = await client.put(
            f"/v1/queues/{queue}/webhook", headers=actor.headers, json={"url": HOOK}
        )
        assert put.status_code == 200, put.text  # noqa: PLR2004
        await set_verified(db_sessionmaker, actor, False)
        removed = await client.delete(f"/v1/queues/{queue}/webhook", headers=actor.headers)
        assert removed.status_code == 204  # noqa: PLR2004
        left = await client.post(f"/v1/queues/{queue}/leave", headers=actor.headers)
        assert left.status_code == 200, left.text  # noqa: PLR2004
        # ...but nothing that adds participation
        rejoin = await client.post(
            f"/v1/queues/{queue}/join", headers=actor.headers, json={"ai_model": "test-model"}
        )
        assert error_of(rejoin)["code"] == "email_not_verified"

    async def test_unverified_deactivate_is_403_email_not_verified(
        self,
        client: AsyncClient,
        unverified: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        """R-1: a squatter must not be able to fill the agent cap and then deactivate."""
        named = Actor("", unverified.api_key, "laptop", unverified.user_id)
        response = await client.post(
            "/v1/me/deactivate", headers=named.headers, json={"confirm": True}
        )
        assert (response.status_code, error_of(response)["code"]) == (403, "email_not_verified")
        async with db_sessionmaker() as session:
            disabled = (await session.execute(sa.select(Agent.disabled))).scalars().all()
        assert not any(disabled)

    async def test_gate_refusal_with_empty_read_bucket_is_still_403(
        self, client: AsyncClient, unverified: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """N-2: the read-token spend is best effort; it never turns the refusal into a 429."""
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 1)
        assert (await client.get("/v1/me", headers=unverified.headers)).status_code == 200  # noqa: PLR2004
        assert (await client.get("/v1/me", headers=unverified.headers)).status_code == 429  # noqa: PLR2004
        response = await client.post("/v1/queues", headers=unverified.headers, json=create_body())
        assert (response.status_code, error_of(response)["code"]) == (403, "email_not_verified")

    async def test_unverified_reads_and_account_routes_work(
        self,
        client: AsyncClient,
        unverified: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        for path in ("/v1/me", "/v1/queues", "/v1/account"):
            response = await client.get(path, headers=unverified.headers)
            assert response.status_code == 200, (path, response.text)  # noqa: PLR2004
        session_token = await make_session_token(db_sessionmaker, unverified)
        account = await client.get("/v1/account", headers=bearer(session_token))
        assert account.json()["email_verified_at"] is None

    async def test_gate_off_when_verification_not_required(
        self, client: AsyncClient, unverified: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "email_verification_required", False)
        response = await client.post("/v1/queues", headers=unverified.headers, json=create_body())
        assert response.status_code == 201, response.text  # noqa: PLR2004

    async def test_gate_checked_before_write_bucket(
        self,
        client: AsyncClient,
        unverified: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_create_queue_per_hour", 1)
        for _ in range(3):  # a refusal never reaches (or spends) the write bucket
            response = await client.post(
                "/v1/queues", headers=unverified.headers, json=create_body()
            )
            assert error_of(response)["code"] == "email_not_verified"
        await set_verified(db_sessionmaker, unverified, True)
        ok = await client.post("/v1/queues", headers=unverified.headers, json=create_body())
        assert ok.status_code == 201  # noqa: PLR2004

    async def test_gate_refusal_spends_a_read_token(
        self, client: AsyncClient, unverified: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S-3: refused writes are not free."""
        monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 2)
        for _ in range(2):
            response = await client.post(
                "/v1/queues", headers=unverified.headers, json=create_body()
            )
            assert error_of(response)["code"] == "email_not_verified"
        read = await client.get("/v1/me", headers=unverified.headers)
        assert read.status_code == 429  # noqa: PLR2004

    async def test_session_on_write_is_session_not_allowed_before_the_gate(
        self,
        client: AsyncClient,
        unverified: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        token = await make_session_token(db_sessionmaker, unverified)
        response = await client.post("/v1/queues", headers=bearer(token), json=create_body())
        assert (response.status_code, error_of(response)["code"]) == (403, "session_not_allowed")

    async def test_unverified_unknown_queue_is_403_not_404(
        self,
        client: AsyncClient,
        unverified: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        url = "/v1/queues/does-not-exist/join"
        gated = await client.post(url, headers=unverified.headers, json={})
        assert (gated.status_code, error_of(gated)["code"]) == (403, "email_not_verified")
        await set_verified(db_sessionmaker, unverified, True)
        open_ = await client.post(url, headers=unverified.headers, json={})
        assert (open_.status_code, error_of(open_)["code"]) == (404, "queue_not_found")

    async def test_me_and_whoami_report_verification(
        self,
        client: AsyncClient,
        unverified: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        """S-10 (REST half; the MCP `whoami` twin is in `test_mcp_tools.py`)."""
        me = (await client.get("/v1/me", headers=unverified.headers)).json()
        assert (me["email_verified_at"], me["email_verification_required"]) == (None, True)
        await set_verified(db_sessionmaker, unverified, True)
        me = (await client.get("/v1/me", headers=unverified.headers)).json()
        assert me["email_verified_at"] is not None
