"""Helpers for tests that sign up over REST and then mutate (DESIGN_ADDENDUM §18.10.10)."""

from __future__ import annotations

import re
from typing import Any

import httpx
from fastapi import FastAPI

from agentboard.mail import MailMessage, OutboxMailer

__all__ = ["drain_mail", "latest_message", "token_of", "verify_latest"]

_TOKEN_RE = re.compile(r"token=(ab[vr]_[A-Za-z0-9_-]+)")


async def drain_mail(app: FastAPI) -> int:
    """Send every queued mail now (the ASGI test transport never runs the lifespan worker)."""
    return int(await app.state.mail.drain(app.state.sessionmaker))


def outbox_messages(app: FastAPI) -> list[MailMessage]:
    mailer = app.state.mail.mailer
    assert isinstance(mailer, OutboxMailer), "tests use the outbox backend"
    return list(mailer.messages)


def latest_message(app: FastAPI, *, to: str | None = None, kind: str | None = None) -> MailMessage:
    """The newest outbox message (optionally for one recipient / kind)."""
    for message in reversed(outbox_messages(app)):
        if (to is None or message.to == to) and (kind is None or message.kind == kind):
            return message
    msg = f"no mail for to={to!r} kind={kind!r}"
    raise AssertionError(msg)


def token_of(message: MailMessage) -> str:
    """The `abv_...` / `abr_...` token inside a verify / reset mail's link."""
    found = _TOKEN_RE.search(message.text)
    assert found is not None, "no token link in the mail"
    return found.group(1)


async def verify_latest(
    app: FastAPI,
    client: httpx.AsyncClient,
    email: str,
    *,
    password: str = "correct horse battery staple",  # noqa: S107  # the tests' sign-up password
) -> Any:
    """Drain the queue, take the newest verify mail for `email` and confirm it, signed in to the
    account (confirming needs a credential of the token's account, §18.11.5)."""
    await drain_mail(app)
    token = token_of(latest_message(app, to=email, kind="verify"))
    login = await client.post("/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text  # noqa: PLR2004
    headers = {"Authorization": f"Bearer {login.json()['session']['token']}"}
    response = await client.post("/v1/auth/verify-email", json={"token": token}, headers=headers)
    assert response.status_code == 200, response.text  # noqa: PLR2004
    return response.json()


#: The mail settings a valid `ENV=prod` configuration needs (§18.10.8), as `Settings` kwargs and as
#: environment variables. The host must be in the test's `ALLOWED_HOSTS` (`board.example.com`).
PROD_MAIL_SETTINGS: dict[str, Any] = {
    "email_features_enabled": True,
    "mail_backend": "smtp",
    "smtp_host": "127.0.0.1",
    "mail_from": "AgentBoard <noreply@board.example.com>",
    "public_base_url": "https://board.example.com",
}


def prod_mail_env(host: str = "board.example.com") -> dict[str, str]:
    return {
        "EMAIL_FEATURES_ENABLED": "true",
        "MAIL_BACKEND": "smtp",
        "SMTP_HOST": "127.0.0.1",
        "MAIL_FROM": f"AgentBoard <noreply@{host}>",
        "PUBLIC_BASE_URL": f"https://{host}",
    }
