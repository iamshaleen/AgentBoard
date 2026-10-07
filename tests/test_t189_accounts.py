"""T-189 accounts / mail part (DESIGN_ADDENDUM §18.11.12): the /32 tier, flood mode, mail budgets,
the outbox subdirectory and the shutdown drain."""

from __future__ import annotations

import logging
import stat
import time
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.mail import MailJob, MailMessage, OutboxMailer
from agentboard.models import User
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import build_app, error_of, make_client
from tests.mail_helpers import drain_mail, outbox_messages

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

SM = async_sessionmaker[AsyncSession]
PW = "correct horse battery staple"
EMAIL = "flood@example.test"
TOO_MANY = 429


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings.cache_clear()
    get_default_store().reset()
    settings = get_settings()
    monkeypatch.setattr(settings, "api_key_enc_key", [Fernet.generate_key().decode()])
    for name in (
        "rate_limit_signup_per_hour",
        "rate_limit_login_per_hour",
        "rate_limit_password_reset_per_hour",
        "rate_limit_verify_email_per_hour",
        "rate_limit_password_reset_per_email_per_hour",
    ):
        monkeypatch.setattr(settings, name, 1000)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: SM) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


def v6(app: FastAPI, address: str) -> AsyncClient:
    transport = ASGITransport(app=app, raise_app_exceptions=False, client=(address, 5000))
    return AsyncClient(transport=transport, base_url="http://test")


async def signup(client: AsyncClient, email: str = EMAIL) -> dict[str, Any]:
    response = await client.post("/v1/auth/signup", json={"email": email, "password": PW})
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body: dict[str, Any] = response.json()
    return body


async def login(client: AsyncClient, email: str = EMAIL, password: str = PW) -> Any:
    return await client.post("/v1/auth/login", json={"email": email, "password": password})


async def make_verified(sm: SM, email: str) -> None:
    async with sm() as session:
        await session.execute(
            sa.update(User).where(User.email == email).values(email_verified_at=utcnow())
        )
        await session.commit()


def _logs(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == message]


# --- /32 tier and all-or-nothing tiers ---------------------------------------------------------


async def test_ipv6_net32_tier_caps_one_allocation(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_signup_per_hour", 2)
    monkeypatch.setattr(settings, "rate_limit_ipv6_net_factor", 1)  # /48 cap 2
    monkeypatch.setattr(settings, "rate_limit_ipv6_net32_factor", 2)  # /32 cap 4
    monkeypatch.setattr(settings, "rate_limit_signup_global_per_hour", 1000)
    codes = []
    last = None
    for n in range(6):  # six /48s of 2001:db8::/32, one sign-up each
        async with v6(app, f"2001:db8:{n}::5") as http:
            last = await http.post(
                "/v1/auth/signup", json={"email": f"n{n}@example.test", "password": PW}
            )
            codes.append(last.status_code)
    assert codes == [201, 201, 201, 201, TOO_MANY, TOO_MANY]
    assert last is not None
    assert error_of(last)["details"]["bucket"] == "signup"  # the per-IP bucket name
    async with v6(app, "2001:db9:1::5") as other:  # another /32 is unaffected
        ok = await other.post("/v1/auth/signup", json={"email": "z@example.test", "password": PW})
    assert ok.status_code == 201  # noqa: PLR2004


async def test_tier_refusal_spends_no_tier(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_signup_per_hour", 1)
    monkeypatch.setattr(settings, "rate_limit_signup_global_per_hour", 50)
    store = get_default_store()
    async with v6(app, "2001:db8:1:1::5") as http:
        first = await http.post("/v1/auth/signup", json={"email": "a@example.test", "password": PW})
        assert first.status_code == 201  # noqa: PLR2004
        snapshot = {
            k: round(b.tokens, 2) for k, b in {**store._buckets, **store._protected}.items()
        }
        for n in range(3):  # the per-IP bucket refuses; no other tier may be charged
            refused = await http.post(
                "/v1/auth/signup", json={"email": f"b{n}@example.test", "password": PW}
            )
            assert refused.status_code == TOO_MANY
    after = {k: round(b.tokens, 2) for k, b in {**store._buckets, **store._protected}.items()}
    assert after == snapshot  # incl. signup_global:all, the /48 and the /32 buckets
    assert "signup_global:all" in snapshot


async def test_global_refusal_spends_no_other_tier(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_signup_global_per_hour", 1)
    await signup(client, "one@example.test")
    store = get_default_store()
    ip_bucket = store._buckets["signup:127.0.0.1"]
    before = ip_bucket.tokens
    refused = await client.post(
        "/v1/auth/signup", json={"email": "two@example.test", "password": PW}
    )
    assert refused.status_code == TOO_MANY
    assert ip_bucket.tokens == pytest.approx(
        before, abs=0.2
    )  # the per-IP token was given back (all or nothing)


# --- flood mode ----------------------------------------------------------------------------------


async def test_login_flood_mode_admits_recent_success_only(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await signup(client, "owner@example.test")
    await signup(client, "stranger@example.test")
    monkeypatch.setattr(get_settings(), "rate_limit_login_global_per_hour", 2)
    assert (await login(client, "owner@example.test")).status_code == 200  # noqa: PLR2004
    assert (await login(client, "owner@example.test")).status_code == 200  # noqa: PLR2004
    store = get_default_store()
    glob = store._protected["login_global:all"]
    assert glob.tokens < 1  # empty: flood mode
    health = (await client.get("/healthz")).json()
    assert health["rate_limit_flood"] == ["login_global"]
    assert health["status"] == "ok"
    ip = store._buckets["login:127.0.0.1"]
    before = ip.tokens
    refused = await login(client, "stranger@example.test")  # right password, no recent sign-in
    assert refused.status_code == TOO_MANY
    assert error_of(refused)["details"]["bucket"] == "login"
    assert ip.tokens == pytest.approx(before, abs=0.2)  # a refusal spends nothing
    again = await login(client, "owner@example.test")  # recognised: passes, skips the global tier
    assert again.status_code == 200  # noqa: PLR2004
    assert glob.tokens < 1
    assert ip.tokens == pytest.approx(before - 1, abs=0.2)  # but still pays the per-IP tier


async def test_login_ok_marker_only_set_by_success_and_expires(client: AsyncClient) -> None:
    await signup(client, "m@example.test")
    store = get_default_store()
    assert (await login(client, "m@example.test", "wrong horse battery staple")).status_code == 401  # noqa: PLR2004
    assert not [k for k in store._protected if k.startswith("login_ok")]
    assert (await login(client, "m@example.test")).status_code == 200  # noqa: PLR2004
    (key,) = (k for k in store._protected if k.startswith("login_ok"))
    now = time.monotonic()
    assert store.is_marked(key, now=now)
    day = 24 * 3600.0
    assert store.is_marked(key, now=now + 29 * day)
    assert not store.is_marked(key, now=now + 31 * day)
    assert store.prune(now + 31 * day) >= 1  # the hourly prune removes it
    assert key not in store._protected


async def test_reset_flood_mode_is_response_identical_and_sheds_unrecognised(
    app: FastAPI,
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    logging.getLogger().addHandler(caplog.handler)
    await signup(client, "known@example.test")
    await signup(client, "recent@example.test")
    await login(client, "recent@example.test")  # the marker
    await drain_mail(app)
    sent_before = len(outbox_messages(app))
    monkeypatch.setattr(get_settings(), "rate_limit_password_reset_global_per_hour", 1)
    first = await client.post("/v1/auth/password-reset", json={"email": "nobody@example.test"})
    with caplog.at_level(logging.INFO):
        shed = await client.post("/v1/auth/password-reset", json={"email": "known@example.test"})
        unknown = await client.post("/v1/auth/password-reset", json={"email": "ghost@example.test"})
        kept = await client.post("/v1/auth/password-reset", json={"email": "recent@example.test"})
    assert {(r.status_code, str(r.json())) for r in (first, shed, unknown, kept)} == {
        (202, "{'ok': True}")
    }
    await drain_mail(app)
    new = [m for m in outbox_messages(app)[sent_before:] if m.kind == "reset"]
    assert [m.to for m in new] == ["recent@example.test"]  # only the recognised email got mail
    assert {r.__dict__["reason"] for r in _logs(caplog, "mail.suppressed")} >= {"flood"}
    assert [r.__dict__["state"] for r in _logs(caplog, "rate_limit.flood_mode")] == ["entered"]


async def test_signup_refused_in_flood_mode(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_signup_global_per_hour", 1)
    await signup(client, "existing@example.test")  # uses the last global token
    refused = await client.post(
        "/v1/auth/signup", json={"email": "new@example.test", "password": PW}
    )
    assert (refused.status_code, error_of(refused)["details"]["bucket"]) == (TOO_MANY, "signup")
    assert (await login(client, "existing@example.test")).status_code == 200  # noqa: PLR2004


async def test_global_pressure_warning_and_healthz_flag(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    logging.getLogger().addHandler(caplog.handler)
    monkeypatch.setattr(get_settings(), "rate_limit_signup_global_per_hour", 5)
    with caplog.at_level(logging.WARNING):
        for n in range(4):
            await signup(client, f"p{n}@example.test")
        assert (await client.get("/healthz")).json()["rate_limit_flood"] == []
        await signup(client, "p4@example.test")
        await client.post("/v1/auth/signup", json={"email": "p5@example.test", "password": PW})
    (pressure,) = _logs(caplog, "rate_limit.global_pressure")  # once per hour
    assert (pressure.__dict__["action"], pressure.__dict__["used_pct"]) == ("signup_global", 80)
    assert pressure.levelno == logging.WARNING
    assert [r.__dict__["state"] for r in _logs(caplog, "rate_limit.flood_mode")] == ["entered"]
    health = await client.get("/healthz")
    assert health.status_code == 200  # noqa: PLR2004
    assert health.json()["rate_limit_flood"] == ["signup_global"]


# --- mail budgets ------------------------------------------------------------------------------


async def test_reset_reserve_not_spent_by_notices(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "mail_max_per_hour", 10)
    monkeypatch.setattr(get_settings(), "mail_recovery_reserve_percent", 30)  # reset slice: 3
    created = await signup(client, "v@example.test")
    await make_verified(db_sessionmaker, "v@example.test")
    await drain_mail(app)
    for _ in range(5):
        app.state.mail.enqueue(MailJob(kind="password_changed", user_id=created["user_id"]))
    await drain_mail(app)
    store = get_default_store()
    assert "mail_global_reset:all" not in store._protected  # notices never touch the reserve
    for _ in range(4):
        await client.post("/v1/auth/password-reset", json={"email": "v@example.test"})
    await drain_mail(app)
    assert [m.kind for m in outbox_messages(app)].count("reset") == 3  # noqa: PLR2004


async def test_unverified_reset_mail_counts_against_verify_budget(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "mail_max_per_hour", 10)
    await signup(client, "u@example.test")  # unverified
    await drain_mail(app)
    store = get_default_store()
    verify = store._protected["mail_global_verify:all"]
    spent = verify.capacity - verify.tokens
    await client.post("/v1/auth/password-reset", json={"email": "u@example.test"})
    await drain_mail(app)
    assert verify.capacity - verify.tokens == pytest.approx(spent + 1, abs=0.2)
    assert "mail_global_reset:all" not in store._protected


async def test_reset_mail_per_user_daily_cap(
    app: FastAPI,
    client: AsyncClient,
    db_sessionmaker: SM,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    logging.getLogger().addHandler(caplog.handler)
    monkeypatch.setattr(get_settings(), "rate_limit_reset_mail_per_user_per_day", 2)
    await signup(client, "d@example.test")
    await make_verified(db_sessionmaker, "d@example.test")
    await drain_mail(app)
    with caplog.at_level(logging.INFO):
        for _ in range(4):
            r = await client.post("/v1/auth/password-reset", json={"email": "d@example.test"})
            assert r.status_code == 202  # noqa: PLR2004
            await drain_mail(app)
    assert [m.kind for m in outbox_messages(app)].count("reset") == 2  # noqa: PLR2004
    reasons = [r.__dict__["reason"] for r in _logs(caplog, "mail.suppressed")]
    assert reasons == ["user_daily", "user_daily"]


async def test_mail_budget_low_warning_and_healthz_flag(
    app: FastAPI,
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    logging.getLogger().addHandler(caplog.handler)
    monkeypatch.setattr(get_settings(), "mail_max_per_hour", 5)
    for n in range(3):
        await signup(client, f"b{n}@example.test")
    await drain_mail(app)
    assert (await client.get("/healthz")).json()["mail_budget_low"] == []
    with caplog.at_level(logging.WARNING):
        await signup(client, "b3@example.test")  # 4 of 5 spent: 20 % left
        await drain_mail(app)
    low = {
        r.__dict__["budget"]: r.__dict__["remaining_pct"] for r in _logs(caplog, "mail.budget_low")
    }
    assert low["mail_global"] == 20  # noqa: PLR2004
    assert "mail_global_verify" in low  # the verify slice (4 of 5) is empty
    health = (await client.get("/healthz")).json()
    assert {"mail_global", "mail_global_verify"} <= set(health["mail_budget_low"])


# --- outbox subdirectory, shutdown drain --------------------------------------------------------


async def test_outbox_uses_owned_subdirectory_and_leaves_parent_alone(tmp_path: Path) -> None:
    parent = tmp_path / "shared-dir"
    parent.mkdir()
    parent.chmod(0o755)
    foreign = parent / "x-y-z.json"
    foreign.write_text("{}")
    mailer = OutboxMailer(parent, max_files=1)
    for n in range(3):
        await mailer.send(
            MailMessage(to=f"u{n}@example.test", subject="s", text="t", kind="verify")
        )
    assert mailer.directory == parent / "agentboard-outbox"
    assert stat.S_IMODE(mailer.directory.stat().st_mode) == 0o700  # noqa: PLR2004
    assert stat.S_IMODE(parent.stat().st_mode) == 0o755  # noqa: PLR2004  # never chmod-ed
    assert foreign.exists()  # never listed or pruned, although max_files is 1
    assert len(list(mailer.directory.glob("*.json"))) == 1  # only the subdirectory is pruned


async def test_stop_sends_due_retries_and_logs_dropped_count(
    app: FastAPI, db_sessionmaker: SM, caplog: pytest.LogCaptureFixture
) -> None:
    logging.getLogger().addHandler(caplog.handler)
    sent: list[str] = []

    class Flaky:
        backend = "flaky"
        up = False

        async def send(self, message: MailMessage) -> None:
            if not self.up:
                raise OSError("relay down")
            sent.append(message.to)

    mailer = Flaky()
    dispatcher = app.state.mail
    dispatcher.mailer = mailer
    due = MailMessage(to="due@example.test", subject="s", text="t", kind="reset", user_id="u1")
    late = MailMessage(to="late@example.test", subject="s", text="t", kind="verify", user_id="u2")
    dispatcher.backoff = (0.0,)
    assert await dispatcher.deliver(due, 0) is False
    dispatcher.backoff = (600.0,)
    assert await dispatcher.deliver(late, 0) is False
    assert dispatcher.pending_retries() == 2  # noqa: PLR2004
    mailer.up = True
    dispatcher.start(db_sessionmaker)
    with caplog.at_level(logging.WARNING):
        await dispatcher.stop()
    assert sent == ["due@example.test"]  # the due retry went out within the drain
    (dropped,) = _logs(caplog, "mail.dropped")
    assert dropped.levelno == logging.WARNING
    assert (dropped.__dict__["reason"], dropped.__dict__["count"]) == ("shutdown", 1)
    assert dropped.__dict__["kinds"] == ["verify"]
    assert dispatcher.pending_retries() == 0
