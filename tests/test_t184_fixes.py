"""T-184: fixes for the T-150 review findings in accounts / mail / security (CR-1..CR-11,
SL-4..SL-7, SO-1, SO-4..SO-7). Each test fails against the code before its fix."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import smtplib
import stat
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agentboard.api import account as account_api
from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.errors import InvalidEmail
from agentboard.mail import MailMessage, OutboxDirectoryError, OutboxMailer, SmtpMailer
from agentboard.mail.backends import get_mailer
from agentboard.models import User
from agentboard.security import auth as auth_module
from agentboard.security.auth import Principal
from agentboard.security.buckets import (
    InMemoryBucketStore,
    check_rate_limit,
    peek_rate_limit,
)
from agentboard.security.passwords import normalise_email
from agentboard.security.rate_limit import RateLimitExceeded, get_default_store
from agentboard.services import account_service, agent_service, email_service
from tests.api_harness import build_app, error_of, make_actor, make_client
from tests.mail_helpers import drain_mail, latest_message, outbox_messages, token_of

pytestmark = pytest.mark.asyncio

SM = async_sessionmaker[AsyncSession]
EMAIL = "dana@example.test"
PW = "correct horse battery staple"
NEW = "a brand new battery staple horse"
WRONG = "wrong horse battery staple"
UNPROCESSABLE = 422
TOO_MANY = 429
UNAUTHORIZED = 401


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
async def app(db_sessionmaker: SM) -> FastAPI:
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


def lift_ip_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    for name in (
        "rate_limit_signup_per_hour",
        "rate_limit_login_per_hour",
        "rate_limit_password_reset_per_hour",
        "rate_limit_verify_email_per_hour",
    ):
        monkeypatch.setattr(settings, name, 1000)


# --- CR-1 ---------------------------------------------------------------------------------------


async def test_cr1_unknown_agent_names_on_reads_allocate_no_buckets(
    client: AsyncClient, db_sessionmaker: SM
) -> None:
    actor = await make_actor(db_sessionmaker, "reader")
    store = get_default_store()
    sizes = []
    for i in range(12):
        headers = {**actor.headers, "X-AgentBoard-Agent": f"never-created-{i}"}
        assert (await client.get("/v1/queues", headers=headers)).status_code == 200  # noqa: PLR2004
        sizes.append(len(store))
    assert sizes[-1] == sizes[0]  # one shared transient bucket, not one per request / name
    # A saved agent still has its own bucket.
    assert (await client.get("/v1/queues", headers=actor.headers)).status_code == 200  # noqa: PLR2004
    assert len(store) == sizes[0] + 1


async def test_cr1_transient_agent_id_is_deterministic(
    client: AsyncClient, db_sessionmaker: SM
) -> None:
    actor = await make_actor(db_sessionmaker, "determ")
    seen: list[str] = []
    real = auth_module._is_transient

    def spy(agent: Any) -> bool:
        flag = real(agent)
        if flag:
            seen.append(agent.id)
        return flag

    auth_module._is_transient = spy  # type: ignore[assignment]
    try:
        for _ in range(2):
            await client.get("/v1/queues", headers={**actor.headers, "X-AgentBoard-Agent": "ghost"})
    finally:
        auth_module._is_transient = real  # type: ignore[assignment]
    assert len(seen) == 2 and seen[0] == seen[1]  # noqa: PLR2004


# --- CR-2 / SL-5 / SO-4 -------------------------------------------------------------------------


async def test_cr2_jobs_that_send_nothing_do_not_burn_the_global_cap(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "mail_max_per_hour", 2)
    monkeypatch.setattr(get_settings(), "rate_limit_password_reset_global_per_hour", 1000)
    for n in range(6):  # unknown addresses: prepare_reset builds nothing
        r = await client.post("/v1/auth/password-reset", json={"email": f"nobody{n}@example.test"})
        assert r.status_code == 202  # noqa: PLR2004
    await drain_mail(app)
    await signup(client, "real@example.test")
    await drain_mail(app)
    assert [m.kind for m in outbox_messages(app)] == ["verify"]  # not suppressed


async def test_sl5_verify_spam_cannot_starve_reset_mail_and_suppression_warns(
    app: FastAPI,
    client: AsyncClient,
    db_sessionmaker: SM,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "mail_max_per_hour", 3)
    monkeypatch.setattr(get_settings(), "mail_recovery_reserve_percent", 34)
    logging.getLogger().addHandler(caplog.handler)
    await signup(client, "victim@example.test")
    for n in range(3):
        await signup(client, f"spam{n}@example.test")
    async with db_sessionmaker() as session:  # the victim confirmed: a reset spends the reserve
        await session.execute(
            sa.update(User)
            .where(User.email == "victim@example.test")
            .values(email_verified_at=utcnow())
        )
        await session.commit()
    with caplog.at_level(logging.INFO, logger="agentboard.mail"):
        await drain_mail(app)
        await client.post("/v1/auth/password-reset", json={"email": "victim@example.test"})
        await drain_mail(app)
    kinds = [m.kind for m in outbox_messages(app)]
    assert kinds.count("verify") == 2  # noqa: PLR2004  # the verify share (3 - 1 reserved)
    assert kinds.count("reset") == 1  # recovery mail still goes out
    suppressed = [r for r in caplog.records if r.getMessage() == "mail.suppressed"]
    assert [(r.levelno, r.__dict__["reason"]) for r in suppressed] == [(logging.WARNING, "global")]


async def test_cr11_suppressed_verify_gives_the_quota_back(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "mail_max_per_hour", 1)
    await signup(client, "one@example.test")
    second = await signup(client, "two@example.test")
    await drain_mail(app)
    bucket = get_default_store()._protected[f"verify_email:{second['user_id']}"]
    assert bucket.tokens == bucket.capacity  # the mail was suppressed, so the token came back


async def test_cr11_dropped_resend_costs_no_quota(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "rate_limit_verify_email_per_hour", 3)
    created = await signup(client)  # fills the one-slot queue
    app = cast(FastAPI, client._transport.app)  # type: ignore[attr-defined]
    monkeypatch.setattr(app.state.mail._queue, "_maxsize", 1)
    token = created["session"]["token"]
    for _ in range(6):
        response = await client.post("/v1/account/email/resend-verification", headers=bearer(token))
        assert response.status_code == 202  # noqa: PLR2004  # never a 429: nothing was queued


# --- CR-3 ---------------------------------------------------------------------------------------


async def test_cr3_cancelled_password_check_is_not_refunded() -> None:
    principal = cast(Principal, SimpleNamespace(session_id="s-cancel", user_id="u-cancel"))
    with pytest.raises(asyncio.CancelledError), account_api._password_attempt(principal, "/x"):
        raise asyncio.CancelledError
    bucket = get_default_store()._protected["password_reentry:s-cancel"]
    assert bucket.tokens == bucket.capacity - 1  # the guess may have been wrong: stays charged


async def test_cr3_domain_errors_without_a_verdict_are_refunded() -> None:
    from agentboard.errors import WeakPassword

    principal = cast(Principal, SimpleNamespace(session_id="s-weak", user_id="u-weak"))
    with pytest.raises(WeakPassword), account_api._password_attempt(principal, "/x"):
        raise WeakPassword("too_short")
    bucket = get_default_store()._protected["password_reentry:s-weak"]
    assert bucket.tokens == bucket.capacity


async def test_cr3_login_failed_changed_is_refunded(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def lost_race(*_a: Any, **_k: Any) -> Any:
        raise account_service.LoginFailed("changed")

    monkeypatch.setattr(account_service, "login", lost_race)
    response = await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
    assert response.status_code == UNAUTHORIZED
    buckets = [
        b for k, b in get_default_store()._protected.items() if k.startswith("login_failure")
    ]
    assert buckets
    assert all(b.tokens == b.capacity for b in buckets)


# --- CR-4 / SO-7 --------------------------------------------------------------------------------


async def test_cr4_a_too_long_new_password_has_one_error_shape_on_every_route(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    long_pw = "x" * 200
    created = await signup(client)
    token = created["session"]["token"]
    await drain_mail(app)
    reset_token = (
        await client.post("/v1/auth/password-reset", json={"email": EMAIL}),
        await drain_mail(app),
        token_of(latest_message(app, to=EMAIL, kind="reset")),
    )[2]
    responses = [
        await client.post(
            "/v1/auth/signup", json={"email": "new@example.test", "password": long_pw}
        ),
        await client.post(
            "/v1/account/password",
            json={"current_password": PW, "new_password": long_pw},
            headers=bearer(token),
        ),
        await client.post(
            "/v1/auth/password-reset/confirm", json={"token": reset_token, "new_password": long_pw}
        ),
    ]
    shapes = {
        (r.status_code, error_of(r)["code"], error_of(r)["details"]["reason"]) for r in responses
    }
    assert shapes == {(UNPROCESSABLE, "weak_password", "too_long")}


async def test_cr4_an_empty_new_password_is_weak_not_a_schema_error(
    app: FastAPI, client: AsyncClient
) -> None:
    await signup(client)
    await drain_mail(app)
    await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    await drain_mail(app)
    token = token_of(latest_message(app, to=EMAIL, kind="reset"))
    response = await client.post(
        "/v1/auth/password-reset/confirm", json={"token": token, "new_password": ""}
    )
    assert (response.status_code, error_of(response)["code"]) == (UNPROCESSABLE, "weak_password")


# --- CR-5 / SL-6 part 1 -------------------------------------------------------------------------


async def test_cr5_mail_global_survives_a_protected_region_flood() -> None:
    store = InMemoryBucketStore(max_buckets=5)
    check_rate_limit(store, "mail_global:all", capacity=2, period_seconds=3600)
    check_rate_limit(store, "mail_global:all", capacity=2, period_seconds=3600)
    for n in range(50):  # attacker-minted protected keys (random-email failure buckets)
        check_rate_limit(store, f"login_failure_email:h{n}", capacity=100, period_seconds=3600)
    assert "mail_global:all" in store._protected
    with pytest.raises(RateLimitExceeded):  # still empty: no fresh budget
        peek_rate_limit(store, "mail_global:all", capacity=2, period_seconds=3600)


async def test_cr5_login_flood_with_random_emails_is_capped_globally(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "rate_limit_login_global_per_hour", 4)
    codes = []
    for n in range(10):
        r = await client.post(
            "/v1/auth/login", json={"email": f"rnd{n}@example.test", "password": PW}
        )
        codes.append(r.status_code)
    assert codes == [UNAUTHORIZED] * 4 + [TOO_MANY] * 6
    # 2 failure keys per refused-before-reserve attempt never get created beyond the cap
    store = get_default_store()
    minted = [k for k in store._protected if k.startswith("login_failure")]
    assert len(minted) == 4 * 2


async def test_cr5_reset_flood_with_random_emails_is_capped_globally(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "rate_limit_password_reset_global_per_hour", 3)
    codes = [
        (
            await client.post("/v1/auth/password-reset", json={"email": f"r{n}@example.test"})
        ).status_code
        for n in range(8)
    ]
    assert codes == [202] * 8  # flood mode keeps the identical answer and sheds the rest
    minted = [k for k in get_default_store()._protected if k.startswith("password_reset_email")]
    assert len(minted) == 3  # noqa: PLR2004


async def test_cr5_signup_flood_is_capped_globally(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    monkeypatch.setattr(get_settings(), "rate_limit_signup_global_per_hour", 2)
    codes = [
        (
            await client.post(
                "/v1/auth/signup", json={"email": f"s{n}@example.test", "password": PW}
            )
        ).status_code
        for n in range(4)
    ]
    assert codes == [201, 201, TOO_MANY, TOO_MANY]


# --- CR-6 / SO-6 --------------------------------------------------------------------------------


async def test_cr6_mail_max_attempts_is_bounded(settings_factory: Any) -> None:
    assert settings_factory(mail_max_attempts=5).mail_max_attempts == 5  # noqa: PLR2004
    with pytest.raises(ValidationError):
        settings_factory(mail_max_attempts=6)


async def test_so6_a_failing_relay_does_not_block_the_worker(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM
) -> None:
    sent: list[str] = []
    attempts: list[str] = []

    class Picky:
        backend = "picky"

        async def send(self, message: MailMessage) -> None:
            attempts.append(message.to)
            if message.to == "slow@example.test":
                raise OSError("relay down")
            sent.append(message.to)

    dispatcher = app.state.mail
    dispatcher.mailer = Picky()
    dispatcher.backoff = (30.0,)  # the retry is far away; the next mail must not wait for it
    await signup(client, "slow@example.test")
    await signup(client, "fast@example.test")
    dispatcher.start(db_sessionmaker)
    try:
        for _ in range(150):  # up to 3 s for the worker to reach the second mail
            if "fast@example.test" in sent:
                break
            await asyncio.sleep(0.02)
        assert "fast@example.test" in sent
        assert attempts.count("slow@example.test") == 1
        assert dispatcher.pending_retries() == 1
    finally:
        await dispatcher.stop()


# --- CR-8 ---------------------------------------------------------------------------------------


async def test_cr8_one_guard_and_shared_token_constants() -> None:
    change_src = inspect.getsource(account_service.change_password)
    assert "sa.update(User)" not in change_src  # goes through _guard_unchanged(new_hash=...)
    assert "new_hash=new_hash" in change_src
    for source in (
        inspect.getsource(account_service),
        inspect.getsource(agent_service.set_user_disabled),
    ):
        assert '"reset"' not in source
        assert '("verify", "reset")' not in source
    assert (email_service.VERIFY, email_service.RESET) == ("verify", "reset")


async def test_cr8_change_password_guard_still_rejects_a_dead_session(
    client: AsyncClient, db_sessionmaker: SM
) -> None:
    created = await signup(client)
    token = created["session"]["token"]
    other = (await client.post("/v1/auth/login", json={"email": EMAIL, "password": PW})).json()[
        "session"
    ]["token"]
    await client.post("/v1/auth/logout", json={"all": False}, headers=bearer(token))
    async with db_sessionmaker() as session:
        before = (await session.execute(sa.select(User.password_hash))).scalar_one()
    response = await client.post(
        "/v1/account/password",
        json={"current_password": PW, "new_password": NEW},
        headers=bearer(token),
    )
    assert response.status_code == UNAUTHORIZED
    async with db_sessionmaker() as session:
        assert (await session.execute(sa.select(User.password_hash))).scalar_one() == before
    ok = await client.post(
        "/v1/account/password",
        json={"current_password": PW, "new_password": NEW},
        headers=bearer(other),
    )
    assert ok.status_code == 200  # noqa: PLR2004


# --- CR-9 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "knob"),
    [
        ("/v1/account/key", "rate_limit_key_rotation_per_hour"),
        ("/v1/account/key/reveal", "rate_limit_key_reveal_per_hour"),
    ],
)
async def test_cr9_parallel_correct_password_burst_cannot_exceed_the_hourly_cap(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, path: str, knob: str
) -> None:
    created = await signup(client, key=True)
    token = created["session"]["token"]
    monkeypatch.setattr(get_settings(), knob, 2)
    monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_hour", 100)
    monkeypatch.setattr(get_settings(), "rate_limit_password_reentry_per_user_per_hour", 100)
    responses = await asyncio.gather(
        *(client.post(path, json={"password": PW}, headers=bearer(token)) for _ in range(6))
    )
    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 200, TOO_MANY, TOO_MANY, TOO_MANY, TOO_MANY]


async def test_cr9_a_wrong_password_gives_the_allowance_back(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = await signup(client, key=True)
    token = created["session"]["token"]
    monkeypatch.setattr(get_settings(), "rate_limit_key_reveal_per_hour", 1)
    bad = await client.post(
        "/v1/account/key/reveal", json={"password": WRONG}, headers=bearer(token)
    )
    assert bad.status_code == UNAUTHORIZED
    good = await client.post("/v1/account/key/reveal", json={"password": PW}, headers=bearer(token))
    assert good.status_code == 200  # noqa: PLR2004


# --- SO-1 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "root,postmaster,victim@x.com",
        "a;b@x.com",
        "a(b)@x.com",
        "a\x00b@x.com",
        "a b@x.com",
        "a..b@x.com",
        ".a@x.com",
        "a.@x.com",
        'a"b@x.com',
        "a:b@x.com",
        "a<b@x.com",
    ],
)
async def test_so1_hostile_local_parts_are_rejected(bad: str) -> None:
    with pytest.raises(InvalidEmail):
        normalise_email(bad)


async def test_so1_ordinary_addresses_still_pass() -> None:
    for good in ("first.last+tag@example.com", "o'brien@example.com", "A_B-c@Sub.Example.COM"):
        assert normalise_email(good) == good.lower()


async def test_so1_signup_and_reset_refuse_a_recipient_list(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lift_ip_limits(monkeypatch)
    r = await client.post(
        "/v1/auth/signup", json={"email": "root,postmaster,v@example.test", "password": PW}
    )
    assert (r.status_code, error_of(r)["code"]) == (UNPROCESSABLE, "invalid_email")
    r = await client.post("/v1/auth/password-reset", json={"email": "a;b@example.test"})
    assert (r.status_code, error_of(r)["code"]) == (UNPROCESSABLE, "invalid_email")


class _FakeSMTP:
    instances: list[_FakeSMTP] = []  # noqa: RUF012

    def __init__(self, *_a: Any, **_k: Any) -> None:
        self.kwargs: dict[str, Any] = {}
        _FakeSMTP.instances.append(self)

    def __enter__(self) -> _FakeSMTP:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def starttls(self, **_k: Any) -> None:
        return None

    def login(self, *_a: Any) -> None:
        return None

    def send_message(self, mail: Any, **kwargs: Any) -> None:
        self.kwargs = kwargs


async def test_so1_smtp_envelope_is_exactly_the_one_recipient(
    settings_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _FakeSMTP.instances = []
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    settings = settings_factory(
        mail_backend="smtp",
        smtp_host="smtp.example.test",
        mail_from="AgentBoard <noreply@board.example.com>",
    )
    mailer = get_mailer(settings)
    assert isinstance(mailer, SmtpMailer)
    good = MailMessage(to="erin@example.test", subject="s", text="t", kind="verify")
    await mailer.send(good)
    assert _FakeSMTP.instances[0].kwargs == {
        "from_addr": "noreply@board.example.com",
        "to_addrs": ["erin@example.test"],
    }
    bad = MailMessage(to="root,postmaster,victim@x.com", subject="s", text="t", kind="verify")
    with pytest.raises(ValueError, match="exactly one recipient"):
        await mailer.send(bad)
    assert len(_FakeSMTP.instances) == 1  # nothing was sent for the bad one


# --- SO-5 ---------------------------------------------------------------------------------------


async def test_so5_prepare_tightens_an_existing_loose_directory(tmp_path: Path) -> None:
    mailer = OutboxMailer(tmp_path / "box")
    mailer.directory.mkdir(parents=True)
    mailer.directory.chmod(0o755)
    mailer.prepare()
    assert stat.S_IMODE(mailer.directory.stat().st_mode) == 0o700  # noqa: PLR2004


async def test_so5_a_directory_that_stays_loose_is_refused_at_startup(
    tmp_path: Path, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch, app: FastAPI
) -> None:
    mailer = OutboxMailer(tmp_path / "shared")
    mailer.directory.mkdir(parents=True)
    mailer.directory.chmod(0o777)
    monkeypatch.setattr(os, "chmod", lambda *_a, **_k: None)  # cannot be tightened
    app.state.mail.mailer = mailer
    with pytest.raises(OutboxDirectoryError, match="0700"):
        app.state.mail.start(db_sessionmaker)


async def test_so5_old_files_are_pruned(tmp_path: Path) -> None:
    mailer = OutboxMailer(tmp_path / "out", max_files=3)
    for n in range(7):
        await mailer.send(
            MailMessage(to=f"u{n}@example.test", subject="s", text="t", kind="verify")
        )
    files = sorted(mailer.directory.glob("*.json"))
    assert len(files) == 3  # noqa: PLR2004
    assert all("u" in f.read_text() for f in files)
    recipients = [__import__("json").loads(f.read_text())["to"] for f in files]
    assert recipients == ["u4@example.test", "u5@example.test", "u6@example.test"]


# --- SL-4 ---------------------------------------------------------------------------------------


async def test_sl4_a_key_committed_after_the_snapshot_is_still_cleared_by_reset(
    app: FastAPI, client: AsyncClient, db_engine: AsyncEngine, db_sessionmaker: SM
) -> None:
    await signup(client, key=False)  # unverified squatter, no key yet
    await drain_mail(app)
    await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    await drain_mail(app)
    token = token_of(latest_message(app, to=EMAIL, kind="reset"))
    fired: list[bool] = []

    def inject(conn: Any, _cur: Any, statement: str, *_rest: Any) -> None:
        # The first statement of the reset write transaction that touches `users`: a "concurrent"
        # key creation lands right after it (what Postgres allows between a read and the flush).
        if not fired and statement.lstrip().startswith(("UPDATE users", "SELECT users.")):
            fired.append(True)
            conn.exec_driver_sql(
                "UPDATE users SET key_prefix='abk_injected', key_hash='h' WHERE email=?", (EMAIL,)
            )

    event.listen(db_engine.sync_engine, "after_cursor_execute", inject)
    try:
        response = await client.post(
            "/v1/auth/password-reset/confirm", json={"token": token, "new_password": NEW}
        )
    finally:
        event.remove(db_engine.sync_engine, "after_cursor_execute", inject)
    assert response.status_code == 200, response.text  # noqa: PLR2004
    assert response.json()["api_key_cleared"] is True
    async with db_sessionmaker() as session:
        row = (await session.execute(sa.select(User.key_prefix, User.email_verified_at))).one()
    assert row[0] is None
    assert row[1] is not None


# --- SL-7 ---------------------------------------------------------------------------------------


async def test_sl7_a_repeat_reset_request_does_not_kill_the_first_link(
    app: FastAPI, client: AsyncClient
) -> None:
    await signup(client)
    await drain_mail(app)
    await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    await drain_mail(app)
    first = token_of(latest_message(app, to=EMAIL, kind="reset"))
    second_response = await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    assert (second_response.status_code, second_response.json()) == (202, {"ok": True})
    await drain_mail(app)
    second = token_of(latest_message(app, to=EMAIL, kind="reset"))
    assert first != second
    done = await client.post(
        "/v1/auth/password-reset/confirm", json={"token": first, "new_password": NEW}
    )
    assert done.status_code == 200, done.text  # noqa: PLR2004  # the older link still works
    after = await client.post(
        "/v1/auth/password-reset/confirm", json={"token": second, "new_password": NEW + "x"}
    )
    assert error_of(after)["details"]["reason"] == "used"  # using one spends the rest


async def test_sl7_live_reset_tokens_are_capped(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_password_reset_per_email_per_hour", 50)
    monkeypatch.setattr(get_settings(), "rate_limit_password_reset_per_hour", 50)
    await signup(client)
    await drain_mail(app)
    for _ in range(6):
        await client.post("/v1/auth/password-reset", json={"email": EMAIL})
        await drain_mail(app)
    async with db_sessionmaker() as session:
        live = (
            await session.execute(
                sa.text(
                    "SELECT count(*) FROM email_tokens WHERE purpose='reset' AND spent_at IS NULL"
                )
            )
        ).scalar_one()
    assert live == 3  # noqa: PLR2004
