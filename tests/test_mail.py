"""The mail package and dispatcher (DESIGN_ADDENDUM §18.10.6/7, B-3, S-4, S-9, S-12, N-4)."""

from __future__ import annotations

import asyncio
import json
import logging
import smtplib
import stat
from collections.abc import AsyncGenerator, Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.app import create_app
from agentboard.config import Settings, get_settings
from agentboard.db import utcnow
from agentboard.mail import (
    DisabledMailer,
    MailDispatcher,
    MailJob,
    MailMessage,
    OutboxMailer,
    SmtpMailer,
    get_mailer,
    templates,
)
from agentboard.security.buckets import InMemoryBucketStore, check_rate_limit
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import build_app, error_of, make_client
from tests.mail_helpers import drain_mail

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

SM = async_sessionmaker[AsyncSession]
PW = "correct horse battery staple"
SettingsFactory = Callable[..., Settings]


@pytest.fixture(autouse=True)
def _isolation() -> Iterator[None]:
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


MESSAGE = MailMessage(
    to="erin@example.test",
    subject="Subject line",
    text="Body with a link token=abv_SECRETSECRET_xyz",
    kind="verify",
    user_id="u1",
)


class TestOutbox:
    async def test_outbox_writes_0600_json_and_never_logs_body(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        mailer = OutboxMailer(tmp_path / "out" / "box")
        directory = mailer.directory  # <dir>/agentboard-outbox (§18.11.12)
        with caplog.at_level(logging.DEBUG):
            await mailer.send(MESSAGE)
        (path,) = directory.glob("*-verify-*.json")
        assert stat.S_IMODE(path.stat().st_mode) == 0o600  # noqa: PLR2004
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700  # noqa: PLR2004
        data = json.loads(path.read_text(encoding="utf-8"))
        assert set(data) == {"id", "created_at", "to", "subject", "text", "kind"}
        assert (data["to"], data["subject"], data["kind"]) == (
            MESSAGE.to,
            MESSAGE.subject,
            "verify",
        )
        assert list(mailer.messages) == [MESSAGE]
        logged = "\n".join(
            r.getMessage() + json.dumps(r.__dict__, default=str) for r in caplog.records
        )
        assert "SECRETSECRET" not in logged
        assert "erin@example.test" not in logged

    async def test_outbox_keeps_the_last_100_in_memory(self, tmp_path: Path) -> None:
        mailer = OutboxMailer(tmp_path)
        for _ in range(105):
            await mailer.send(MESSAGE)
        assert len(mailer.messages) == 100  # noqa: PLR2004


class FakeSMTP:
    """Stands in for `smtplib.SMTP` / `SMTP_SSL`; records what the mailer does with it."""

    instances: list[FakeSMTP] = []  # noqa: RUF012

    def __init__(self, host: str, port: int, **kwargs: Any) -> None:
        self.host, self.port, self.kwargs = host, port, kwargs
        self.calls: list[str] = []
        self.sent: list[Any] = []
        FakeSMTP.instances.append(self)

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.calls.append("quit")

    def starttls(self, **_kwargs: Any) -> None:
        self.calls.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.calls.append(f"login:{user}:{password}")

    def send_message(self, message: Any, **kwargs: Any) -> None:
        self.calls.append("send")
        self.sent.append(message)
        self.send_kwargs = kwargs


class TestSmtp:
    @pytest.fixture(autouse=True)
    def _fake(self, monkeypatch: pytest.MonkeyPatch) -> None:
        FakeSMTP.instances = []
        monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
        monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)

    async def test_smtp_backend_starttls_login_and_headers(
        self, settings_factory: SettingsFactory
    ) -> None:
        settings = settings_factory(
            mail_backend="smtp",
            smtp_host="smtp.example.test",
            smtp_username="mailer",
            smtp_password="s3cret-smtp",  # noqa: S106  # a test value
            mail_from="AgentBoard <noreply@board.example.com>",
            smtp_timeout_seconds=7,
        )
        mailer = get_mailer(settings)
        assert isinstance(mailer, SmtpMailer)
        await mailer.send(MESSAGE)
        (smtp,) = FakeSMTP.instances
        assert (smtp.host, smtp.port, smtp.kwargs["timeout"]) == ("smtp.example.test", 587, 7)
        assert smtp.calls == ["starttls", "login:mailer:s3cret-smtp", "send", "quit"]
        mail = smtp.sent[0]
        assert mail["From"] == "AgentBoard <noreply@board.example.com>"
        assert mail["To"] == MESSAGE.to
        assert mail["Subject"] == MESSAGE.subject
        assert mail["Auto-Submitted"] == "auto-generated"
        assert mail["Date"]
        assert mail["Message-ID"].endswith("@board.example.com>")
        assert mail.get_content_type() == "text/plain"
        assert mail.get_content_charset() == "utf-8"
        assert "SECRETSECRET" in mail.get_content()

    async def test_smtp_ssl_mode_alone_starts(self, settings_factory: SettingsFactory) -> None:
        """S-9: `SMTP_SSL=true` alone works (STARTTLS defaults to off then); no login without a
        username."""
        settings = settings_factory(
            mail_backend="smtp", smtp_host="smtp.example.test", smtp_ssl=True
        )
        assert settings.smtp_use_starttls is False
        await get_mailer(settings).send(MESSAGE)
        (smtp,) = FakeSMTP.instances
        assert smtp.calls == ["send", "quit"]
        with pytest.raises(ValueError, match="cannot both be true"):
            settings_factory(
                mail_backend="smtp", smtp_host="h.example", smtp_ssl=True, smtp_starttls=True
            )

    async def test_smtp_password_is_a_secret(self, settings_factory: SettingsFactory) -> None:
        settings = settings_factory(
            smtp_host="h.example",
            smtp_username="u",
            smtp_password="topsecret-pw",  # noqa: S106
        )
        assert "topsecret-pw" not in repr(settings)
        assert "topsecret-pw" not in str(settings.model_dump())


class TestDispatcher:
    async def test_disabled_backend_suppresses(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="agentboard.mail"):
            await DisabledMailer().send(MESSAGE)
        (record,) = (r for r in caplog.records if r.getMessage() == "mail.suppressed")
        assert record.__dict__["reason"] == "disabled"
        assert "erin@example.test" not in record.getMessage()

    async def test_worker_retries_then_logs_mail_failed(
        self, db_sessionmaker: SM, caplog: pytest.LogCaptureFixture
    ) -> None:
        attempts: list[str] = []

        class Down:
            backend = "down"

            async def send(self, message: MailMessage) -> None:
                attempts.append(message.text)
                raise ConnectionRefusedError("nope")

        dispatcher = MailDispatcher(Down(), get_settings())
        dispatcher.backoff = (0.0,)
        with caplog.at_level(logging.INFO, logger="agentboard.mail"):
            attempt = 0
            while True:  # what the worker does: one attempt, then a re-queued retry
                assert await dispatcher.deliver(MESSAGE, attempt) is False
                if not dispatcher.pending_retries():
                    break
                attempt = dispatcher._retries.pop()[3]
        assert len(attempts) == 3  # noqa: PLR2004
        assert len(set(attempts)) == 1
        failed = [r for r in caplog.records if r.getMessage() == "mail.failed"]
        assert failed[0].__dict__["error_class"] == "ConnectionRefusedError"
        assert "erin@example.test" not in json.dumps(failed[0].__dict__, default=str)

    async def test_queue_full_drops_and_still_202(
        self, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setattr(get_settings(), "mail_queue_max", 1)
        app = build_app(db_sessionmaker)
        logging.getLogger().addHandler(caplog.handler)  # `create_app` reset the root handlers
        with caplog.at_level(logging.INFO, logger="agentboard.mail"):
            async with make_client(app) as client:
                for n in range(3):
                    response = await client.post(
                        "/v1/auth/password-reset", json={"email": f"x{n}@example.test"}
                    )
                    assert (response.status_code, response.json()) == (202, {"ok": True})
        assert app.state.mail.pending() == 1
        reasons = [
            r.__dict__.get("reason") for r in caplog.records if r.getMessage() == "mail.dropped"
        ]
        assert reasons == ["queue_full", "queue_full"]

    async def test_stale_jobs_are_dropped(
        self, app: FastAPI, client: AsyncClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        """S-12: a job older than its kind's token TTL is dropped, not mailed late."""
        settings = get_settings()
        old = utcnow() - timedelta(seconds=settings.password_reset_token_ttl_seconds + 5)
        app.state.mail.enqueue(MailJob(kind="reset", email="late@example.test", enqueued_at=old))
        with caplog.at_level(logging.INFO, logger="agentboard.mail"):
            await drain_mail(app)
        assert list(app.state.mail.mailer.messages) == []
        assert [
            r.__dict__.get("reason") for r in caplog.records if r.getMessage() == "mail.dropped"
        ] == ["stale"]

    async def test_disabled_backend_reset_and_resend_503_mail_unavailable(
        self, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """N-4: identical for known and unknown emails, before any bucket or lookup."""
        monkeypatch.setattr(get_settings(), "mail_backend", "disabled")
        app = build_app(db_sessionmaker)
        async with make_client(app) as client:
            created = (
                await client.post(
                    "/v1/auth/signup", json={"email": "k@example.test", "password": PW}
                )
            ).json()
            answers = []
            for address in ("k@example.test", "nobody@example.test"):
                response = await client.post("/v1/auth/password-reset", json={"email": address})
                body = response.json()
                body["error"].pop("request_id")
                answers.append((response.status_code, body))
            assert answers[0] == answers[1]
            assert answers[0][0] == 503  # noqa: PLR2004
            assert answers[0][1]["error"]["code"] == "mail_unavailable"
            resend = await client.post(
                "/v1/account/email/resend-verification",
                headers={"Authorization": f"Bearer {created['session']['token']}"},
            )
            assert (resend.status_code, error_of(resend)["code"]) == (503, "mail_unavailable")
        store = get_default_store()
        keys = [*store._protected, *store._buckets]
        assert not [k for k in keys if k.startswith("password_reset")]  # no bucket touched

    async def test_global_mail_cap_suppresses(
        self,
        db_sessionmaker: SM,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """S-4."""
        monkeypatch.setattr(get_settings(), "mail_max_per_hour", 1)
        app = build_app(db_sessionmaker)
        logging.getLogger().addHandler(caplog.handler)
        async with make_client(app) as client:
            for n in range(2):
                response = await client.post(
                    "/v1/auth/signup", json={"email": f"g{n}@example.test", "password": PW}
                )
                assert response.status_code == 201  # noqa: PLR2004
            with caplog.at_level(logging.INFO, logger="agentboard.mail"):
                await drain_mail(app)
        assert len(app.state.mail.mailer.messages) == 1
        suppressed = [r for r in caplog.records if r.getMessage() == "mail.suppressed"]
        assert [r.__dict__["reason"] for r in suppressed] == ["global"]

    async def test_anti_bombing_buckets_survive_store_flood(self) -> None:
        """S-4: the per-email, per-account and global buckets live in the protected region."""
        store = InMemoryBucketStore(max_buckets=5)
        protected = ["password_reset_email:abc", "verify_email:u1", "mail_global:all"]
        for key in protected:
            check_rate_limit(store, key, capacity=3, period_seconds=3600)
        for n in range(50):  # flood with junk per-IP keys
            check_rate_limit(store, f"password_reset:10.0.0.{n}", capacity=3, period_seconds=3600)
        for key in protected:
            assert key in store._protected
        assert len(store._buckets) <= 5  # noqa: PLR2004


class TestTemplates:
    async def test_templates_contain_only_the_link_variable(
        self, settings_factory: SettingsFactory
    ) -> None:
        settings = settings_factory()
        link = "https://board.example.com/ui/#/verify-email?token=abv_LINKLINK_x"
        subject, text = templates.render("verify", link=link, settings=settings)
        assert subject == "Confirm your email for AgentBoard"
        assert text.count(link) == 1
        assert "48 hours" in text
        stripped = text.replace(link, "")
        assert "{" not in stripped
        assert "http" not in stripped  # no other link, no tracking
        _, reset = templates.render("reset", link=link, settings=settings)
        assert "60 minutes" in reset
        assert reset.count(link) == 1
        _, notice = templates.render("password_changed", settings=settings)
        assert "http" not in notice
        assert "{" not in notice
        short = settings_factory(email_verify_token_ttl_seconds=3600)
        assert "60 minutes" in templates.render("verify", link=link, settings=short)[1]


class TestLifecycle:
    async def test_dispatcher_exists_without_lifespan(self, db_sessionmaker: SM) -> None:
        """B-3: `create_app()` builds `app.state.mail`; a sign-up queues a job with no worker
        running and `drain_mail` sends it."""
        bare = create_app()
        assert isinstance(bare.state.mail, MailDispatcher)
        assert isinstance(bare.state.mail.mailer, OutboxMailer)
        app = build_app(db_sessionmaker)
        async with make_client(app) as client:
            response = await client.post(
                "/v1/auth/signup", json={"email": "life@example.test", "password": PW}
            )
            assert response.status_code == 201  # noqa: PLR2004
        assert app.state.mail.pending() == 1
        assert app.state.mail._task is None
        assert await drain_mail(app) == 1
        assert [m.kind for m in app.state.mail.mailer.messages] == ["verify"]

    async def test_lifespan_starts_and_stops_mail_worker(
        self, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log: list[str] = []
        real_start, real_stop = MailDispatcher.start, MailDispatcher.stop

        def start(self: MailDispatcher, sessionmaker: SM) -> None:
            log.append("start:mail")
            real_start(self, sessionmaker)

        async def stop(self: MailDispatcher) -> None:
            log.append("stop:mail")
            await real_stop(self)

        monkeypatch.setattr(MailDispatcher, "start", start)
        monkeypatch.setattr(MailDispatcher, "stop", stop)
        app = build_app(db_sessionmaker)
        async with app.router.lifespan_context(app), make_client(app) as client:
            assert log == ["start:mail"]
            await client.post(
                "/v1/auth/signup", json={"email": "worker@example.test", "password": PW}
            )
            for _ in range(100):  # the worker (not `drain`) sends it
                if app.state.mail.mailer.messages:
                    break
                await asyncio.sleep(0.05)
            assert [m.kind for m in app.state.mail.mailer.messages] == ["verify"]
        assert log == ["start:mail", "stop:mail"]
