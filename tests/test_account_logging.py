"""No secret ever reaches a log record (DESIGN_ADDENDUM §18.1.10, §18.1.4 S10): over a whole account
life (sign-up, failed and good logins, key create / rotate / reveal, password change, logout, a new
agent name, bad credentials) every record, raw (before any redaction filter), is free of the API
key, the `abs_` token, the ciphertext, the passwords and the email address; `email_hash` is the
keyed HMAC form. Also pins the redaction patterns for `abs_` tokens and Fernet tokens."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Iterator

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.logging import REDACTED, redact
from agentboard.models import User
from agentboard.security.passwords import email_hash
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import build_app, make_client
from tests.test_accounts import EMAIL, PW, WRONG, bearer, login, signup

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

NEW_PW = "another long passphrase 2026"
UNKNOWN_EMAIL = "nobody-here@example.test"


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


def _everything(record: logging.LogRecord) -> str:
    """The message plus every attribute of a record (extras included), as one string."""
    return record.getMessage() + " " + repr(record.__dict__)


async def test_no_secret_reaches_any_log_record(
    client: AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    secrets: list[str] = [EMAIL, UNKNOWN_EMAIL, PW, WRONG, NEW_PW]
    with caplog.at_level(logging.DEBUG):
        created = await signup(client, key=True)
        key = created["api_key"]["api_key"]
        first_token = created["session"]["token"]
        secrets += [key, first_token]
        # failed logins: wrong password, unknown email
        await client.post("/v1/auth/login", json={"email": EMAIL, "password": WRONG})
        await client.post("/v1/auth/login", json={"email": UNKNOWN_EMAIL, "password": WRONG})
        token = await login(client)
        secrets.append(token)
        # a bad key and a bad token (failed-auth metering logs)
        await client.get("/v1/me", headers=bearer("ab_deadbeef_" + "x" * 30))
        await client.get("/v1/account", headers=bearer("abs_deadbeef_" + "y" * 43))
        # wrong password on the session routes
        await client.post("/v1/account/key", json={"password": WRONG}, headers=bearer(token))
        # rotate, reveal, password change
        rotated = await client.post("/v1/account/key", json={"password": PW}, headers=bearer(token))
        assert rotated.status_code == 200  # noqa: PLR2004
        new_key = rotated.json()["api_key"]
        secrets.append(new_key)
        revealed = await client.post(
            "/v1/account/key/reveal", json={"password": PW}, headers=bearer(token)
        )
        assert revealed.json()["api_key"] == new_key
        changed = await client.post(
            "/v1/account/password",
            json={"current_password": PW, "new_password": NEW_PW},
            headers=bearer(token),
        )
        assert changed.status_code == 200  # noqa: PLR2004
        # a new agent name (agent.created), then logout
        await client.get("/v1/me", headers={**bearer(new_key), "X-AgentBoard-Agent": "my-bot"})
        await client.post("/v1/auth/logout", json={}, headers=bearer(token))

    async with db_sessionmaker() as session:
        ciphertext = (await session.execute(sa.select(User.key_enc))).scalar_one()
        assert ciphertext
        user_id = (await session.execute(sa.select(User.id))).scalar_one()
    secrets.append(ciphertext)

    events = {r.getMessage() for r in caplog.records}
    assert {
        "user.signed_up",
        "auth.login_failed",
        "user.key_rotated",
        "user.key_revealed",
    } <= events
    assert "user.password_changed" in events
    assert "agent.created" in events
    for record in caplog.records:
        text = _everything(record)
        for secret in secrets:
            assert secret not in text, (record.getMessage(), "leaked a secret")
        assert "gAAAAA" not in text, record.getMessage()
    # the email shows up only as the keyed hash, and it is the HMAC form
    pepper = get_settings().api_key_pepper
    expected = email_hash(EMAIL, pepper=pepper)
    failed = [r for r in caplog.records if r.getMessage() == "auth.login_failed"]
    assert any(getattr(r, "email_hash", None) == expected for r in failed)
    assert all(len(str(getattr(r, "email_hash", "0" * 16))) == 16 for r in failed)  # noqa: PLR2004
    assert user_id  # the id (not the address) is what the events carry


async def test_redaction_covers_session_tokens_and_fernet_tokens() -> None:
    token = "abs_" + "AbCdEf12" + "_" + "Z" * 43
    ciphertext = Fernet(Fernet.generate_key()).encrypt(b"ab_12345678_" + b"k" * 40).decode()
    assert ciphertext.startswith("gAAAAA")
    assert redact(f"token {token} sent") == f"token {REDACTED} sent"
    assert redact(f"stored {ciphertext} end") == f"stored {REDACTED} end"
    assert "abs_" not in redact(f"x={token}")


async def test_verify_and_reset_flow_logs_no_token_link_address_or_mail_text(
    app: FastAPI,
    client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§18.10.6 logging: a full sign-up -> verify -> reset -> confirm run at DEBUG has no match
    for `abv_`, `abr_`, `token=`, the address, the SMTP password or the mail text."""
    from pydantic import SecretStr

    from tests.mail_helpers import drain_mail, latest_message, token_of

    monkeypatch.setattr(get_settings(), "smtp_password", SecretStr("smtp-pass-xyz"))
    monkeypatch.setattr(get_settings(), "smtp_username", "mailer")
    logging.getLogger().addHandler(caplog.handler)
    with caplog.at_level(logging.DEBUG):
        created = await signup(client, key=True)
        await drain_mail(app)
        verify_token = token_of(latest_message(app, to=EMAIL, kind="verify"))
        assert (
            await client.post(
                "/v1/auth/verify-email",
                json={"token": verify_token},
                headers={"Authorization": f"Bearer {created['session']['token']}"},
            )
        ).status_code == 200  # noqa: PLR2004
        assert (
            await client.post("/v1/auth/verify-email", json={"token": "abv_AAAAAAAA_nope"})
        ).status_code == 400  # noqa: PLR2004
        await client.post("/v1/auth/password-reset", json={"email": EMAIL})
        await client.post("/v1/auth/password-reset", json={"email": UNKNOWN_EMAIL})
        await drain_mail(app)
        reset_token = token_of(latest_message(app, to=EMAIL, kind="reset"))
        done = await client.post(
            "/v1/auth/password-reset/confirm", json={"token": reset_token, "new_password": NEW_PW}
        )
        assert done.status_code == 200  # noqa: PLR2004
        await drain_mail(app)
        texts = [m.text for m in app.state.mail.mailer.messages]
    assert texts, "the run must have produced mail"
    dump = "\n".join(_everything(r) for r in caplog.records)
    for forbidden in (
        "abv_",
        "abr_",
        "token=",
        EMAIL,
        UNKNOWN_EMAIL,
        "smtp-pass-xyz",
        verify_token,
        reset_token,
        NEW_PW,
        *(line for text in texts for line in text.splitlines() if len(line) > 30),  # noqa: PLR2004
    ):
        assert forbidden not in dump, forbidden
    events = {r.getMessage() for r in caplog.records}
    assert {"mail.sent", "user.email_verified", "user.password_reset"} <= events


async def test_redaction_covers_email_tokens_and_token_links() -> None:
    assert redact("see abv_AAAAAAAA_secretsecret-1") == f"see {REDACTED}"
    assert redact("abr_BBBBBBBB_x_y") == REDACTED
    assert redact("https://x.test/ui/#/reset-password?token=abr_zzz") == (
        f"https://x.test/ui/#/reset-password?token={REDACTED}"
    )
