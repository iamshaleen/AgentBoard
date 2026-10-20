"""T-192: the email module is off by default (`EMAIL_FEATURES_ENABLED=false`): no email routes,
no verification gate, no tokens or mail, no mail / PUBLIC_BASE_URL prod requirements, and an
`/llms.txt` without the email passages. Deliberately does NOT request the `email_features`
fixture: this module is the default-off behaviour."""

from __future__ import annotations

import io
from collections.abc import AsyncGenerator, Iterator
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import admin
from agentboard.config import get_settings
from agentboard.mail import DisabledMailer
from agentboard.mail.backends import get_mailer
from agentboard.models import EmailToken, User
from agentboard.security.rate_limit import get_default_store
from agentboard.web.llms_txt import build_llms_txt
from tests.api_harness import (
    build_app,
    create_body,
    make_actor,
    make_client,
    publish_body,
)

pytestmark = pytest.mark.asyncio

SM = async_sessionmaker[AsyncSession]
PW = "correct horse battery staple"
EMAIL_ROUTES = (
    "/v1/auth/verify-email",
    "/v1/account/email/resend-verification",
    "/v1/auth/password-reset",
    "/v1/auth/password-reset/confirm",
    "/v1/auth/email-token/inspect",
)
PEPPER = "p" * 40


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("EMAIL_FEATURES_ENABLED", raising=False)
    get_settings.cache_clear()
    get_default_store().reset()
    yield
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: SM) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


async def test_the_default_is_off_and_forces_the_gate_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert get_settings().email_features_enabled is False
    monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "true")  # ignored while the module is off
    get_settings.cache_clear()
    assert get_settings().email_verification_required is False


async def test_email_routes_are_404_and_absent_from_openapi(
    app: FastAPI, client: AsyncClient
) -> None:
    paths = app.openapi()["paths"]
    for path in EMAIL_ROUTES:
        assert path not in paths, path
        response = await client.post(path, json={"token": "abv_AAAAAAAA_x", "email": "a@b.test"})
        assert response.status_code == 404, path  # noqa: PLR2004
    assert "/v1/auth/signup" in paths  # the rest of the account API stays
    assert "/v1/auth/login" in paths


async def test_signup_mints_no_token_and_sends_no_mail(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM
) -> None:
    response = await client.post(
        "/v1/auth/signup", json={"email": "mvp@example.test", "password": PW}
    )
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body = response.json()
    assert body["email_verification_required"] is False
    assert app.state.mail.pending() == 0
    assert isinstance(app.state.mail.mailer, DisabledMailer)
    async with db_sessionmaker() as session:
        assert (await session.execute(sa.select(sa.func.count(EmailToken.id)))).scalar_one() == 0
    assert not [k for k in get_default_store()._protected if k.startswith("verify_email")]
    health = (await client.get("/healthz")).json()
    assert health["mail_budget_low"] == []


async def test_password_change_enqueues_no_notice(app: FastAPI, client: AsyncClient) -> None:
    created = (
        await client.post("/v1/auth/signup", json={"email": "pc@example.test", "password": PW})
    ).json()
    headers = {"Authorization": f"Bearer {created['session']['token']}"}
    done = await client.post(
        "/v1/account/password",
        json={"current_password": PW, "new_password": PW + " but longer"},
        headers=headers,
    )
    assert done.status_code == 200, done.text  # noqa: PLR2004
    assert app.state.mail.pending() == 0


async def test_an_unverified_account_can_create_join_and_publish(
    client: AsyncClient, db_sessionmaker: SM
) -> None:
    owner = await make_actor(db_sessionmaker, "unv-owner", verified=False)
    other = await make_actor(db_sessionmaker, "unv-other", verified=False)
    created = await client.post("/v1/queues", headers=owner.headers, json=create_body())
    assert created.status_code in (200, 201), created.text
    queue_id = created.json()["id"]
    joined = await client.post(
        f"/v1/queues/{queue_id}/join", headers=other.headers, json={"ai_model": "test-model"}
    )
    assert joined.status_code == 201, joined.text  # noqa: PLR2004
    async with db_sessionmaker() as session:
        assert (
            await session.execute(
                sa.select(sa.func.count(User.id)).where(User.email_verified_at.is_(None))
            )
        ).scalar_one() == 2  # noqa: PLR2004
    published = await client.post(
        f"/v1/queues/{queue_id}/status", headers=owner.headers, json=publish_body()
    )
    assert published.status_code == 201, published.text  # noqa: PLR2004  # the assignee publishes


async def test_llms_txt_has_no_email_routes_or_verification_sentences(
    client: AsyncClient,
) -> None:
    text = (await client.get("/llms.txt")).text
    assert len(text) <= 13500  # noqa: PLR2004
    for needle in (
        "verify-email",
        "password-reset",
        "email-token",
        "email_not_verified",
        "confirm its email",
    ):
        assert needle not in text, needle
    assert "/v1/auth/signup" in text
    assert "/api/queues/{id}" in text
    assert text == build_llms_txt(email_features=False)
    assert "verify-email" in build_llms_txt(email_features=True)


async def test_prod_needs_no_mail_settings_while_the_module_is_off(
    settings_factory: Any,
) -> None:
    from cryptography.fernet import Fernet

    base: dict[str, Any] = {
        "env": "prod",
        "api_key_pepper": PEPPER,
        "webhook_secret_enc_key": Fernet.generate_key().decode(),
        "api_key_enc_key": Fernet.generate_key().decode(),
        "allowed_hosts": "board.example.com",
    }
    off = settings_factory(**base)  # no MAIL_FROM, no PUBLIC_BASE_URL, outbox backend
    assert off.mail_backend == "outbox"
    assert off.config_warnings() == []
    with pytest.raises(ValidationError, match="MAIL_BACKEND=outbox is not allowed"):
        settings_factory(**base, email_features_enabled=True)  # on: the §18.10.8 refusals apply
    assert not any(
        "MAIL_BACKEND" in w for w in settings_factory(mail_backend="disabled").config_warnings()
    )


async def test_get_mailer_is_disabled_while_the_module_is_off(
    settings_factory: Any,
) -> None:
    assert isinstance(
        get_mailer(settings_factory(mail_backend="smtp", smtp_host="h.example")), DisabledMailer
    )


async def test_admin_mail_test_says_email_features_are_disabled(
    settings_factory: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    code = await admin._mail_test("a@example.test", settings_factory(), io.StringIO())
    assert code == admin.EXIT_ERROR
    assert "email features are disabled" in capsys.readouterr().err
