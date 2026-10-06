"""Reset by email (DESIGN_ADDENDUM §18.10.3), the B-1 races (§18.10.3a), the token revocation
points (§18.10.3b, B-2) and the password-changed notice."""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agentboard import admin
from agentboard.config import get_settings
from agentboard.db import utcnow
from agentboard.models import ConsoleSession, EmailToken, User
from agentboard.security import passwords
from agentboard.security.passwords import email_hash
from agentboard.security.rate_limit import get_default_store
from agentboard.services import account_service, agent_service, email_service
from tests.api_harness import build_app, error_of, make_client
from tests.mail_helpers import drain_mail, latest_message, token_of

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

SM = async_sessionmaker[AsyncSession]
EMAIL = "dana@example.test"
PW = "correct horse battery staple"
NEW = "a brand new battery staple horse"
OTHER = "yet another battery staple horse"


@pytest.fixture(autouse=True)
def _isolation() -> Iterator[None]:
    get_settings.cache_clear()
    get_default_store().reset()
    yield
    get_settings.cache_clear()
    get_default_store().reset()


@pytest.fixture
def enc_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "api_key_enc_key", [Fernet.generate_key().decode()])


@pytest_asyncio.fixture
async def app(db_sessionmaker: SM) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def signup(client: AsyncClient, email: str = EMAIL, *, key: bool = True) -> dict[str, Any]:
    response = await client.post(
        "/v1/auth/signup", json={"email": email, "password": PW, "create_api_key": key}
    )
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body: dict[str, Any] = response.json()
    return body


async def verify(app: FastAPI, client: AsyncClient, email: str = EMAIL) -> None:
    await drain_mail(app)
    token = token_of(latest_message(app, to=email, kind="verify"))
    signed_in = await client.post("/v1/auth/login", json={"email": email, "password": PW})
    headers = {"Authorization": f"Bearer {signed_in.json()['session']['token']}"}
    confirmed = await client.post("/v1/auth/verify-email", json={"token": token}, headers=headers)
    assert confirmed.status_code == 200  # noqa: PLR2004


async def request_reset(app: FastAPI, client: AsyncClient, email: str = EMAIL) -> str:
    response = await client.post("/v1/auth/password-reset", json={"email": email})
    assert response.status_code == 202, response.text  # noqa: PLR2004
    await drain_mail(app)
    return token_of(latest_message(app, to=email, kind="reset"))


async def confirm(client: AsyncClient, token: str, password: str = NEW, **extra: Any) -> Any:
    return await client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": password, **extra},
    )


async def user_row(sm: SM, email: str = EMAIL) -> User:
    async with sm() as session:
        return (await session.execute(sa.select(User).where(User.email == email))).scalar_one()


async def token_rows(sm: SM, purpose: str | None = None) -> list[EmailToken]:
    async with sm() as session:
        stmt = sa.select(EmailToken).order_by(EmailToken.created_at, EmailToken.id)
        if purpose:
            stmt = stmt.where(EmailToken.purpose == purpose)
        return list((await session.execute(stmt)).scalars().all())


async def live_sessions(sm: SM) -> int:
    async with sm() as session:
        return int(
            (
                await session.execute(
                    sa.select(sa.func.count())
                    .select_from(ConsoleSession)
                    .where(ConsoleSession.revoked_at.is_(None))
                )
            ).scalar_one()
        )


async def login(client: AsyncClient, password: str, email: str = EMAIL) -> Any:
    return await client.post("/v1/auth/login", json={"email": email, "password": password})


# ---------------------------------------------------------------------------- the request side
class TestRequest:
    async def test_reset_request_identical_for_known_unknown_unverified_disabled_and_keyless(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM, db_engine: AsyncEngine
    ) -> None:
        await signup(client, "known@example.test")
        await verify(app, client, "known@example.test")
        await signup(client, "unverified@example.test")
        await signup(client, "disabled@example.test")
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(User).where(User.email == "disabled@example.test").values(disabled=True)
            )
            await session.commit()
        code, _ = await admin_run(
            db_sessionmaker, "create-user", "keyless@example.test", "--no-password"
        )
        assert code == 0
        statements: list[str] = []

        def spy(_c: Any, _cur: Any, statement: str, *_a: Any) -> None:
            statements.append(statement)

        event.listen(db_engine.sync_engine, "before_cursor_execute", spy)
        results = []
        store = get_default_store()
        for address in (
            "known@example.test",
            "unverified@example.test",
            "disabled@example.test",
            "keyless@example.test",
            "nobody@example.test",
        ):
            before = len(statements)
            response = await client.post("/v1/auth/password-reset", json={"email": address})
            assert len(statements) == before, "the request path must not touch the database"
            key = (
                f"password_reset_email:{email_hash(address, pepper=get_settings().api_key_pepper)}"
            )
            bucket = store._protected[key]
            results.append(
                (
                    response.status_code,
                    response.json(),
                    {
                        k: v
                        for k, v in response.headers.items()
                        if k not in {"x-request-id", "date", "content-length"}
                    },
                    round(bucket.capacity - bucket.tokens),
                )
            )
        event.remove(db_engine.sync_engine, "before_cursor_execute", spy)
        assert len({json.dumps(r, sort_keys=True) for r in results}) == 1, results
        assert results[0][:2] == (202, {"ok": True})
        assert results[0][3] == 1  # one token of the per-email bucket for every address

    async def test_reset_mail_only_for_eligible_users(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client, "unverified@example.test")  # eligible: unverified accounts get it
        await signup(client, "disabled@example.test")
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(User).where(User.email == "disabled@example.test").values(disabled=True)
            )
            await session.commit()
        await admin_run(db_sessionmaker, "create-user", "keyless@example.test", "--no-password")
        await drain_mail(app)  # the sign-up verify mails
        before = len(app.state.mail.mailer.messages)
        for address in (
            "unverified@example.test",
            "disabled@example.test",
            "keyless@example.test",
            "nobody@example.test",
        ):
            await client.post("/v1/auth/password-reset", json={"email": address})
        assert await drain_mail(app) == 4  # noqa: PLR2004
        sent = list(app.state.mail.mailer.messages)[before:]
        assert [(m.kind, m.to) for m in sent] == [("reset", "unverified@example.test")]
        assert await token_rows(db_sessionmaker, "reset") != []
        assert {t.user_id for t in await token_rows(db_sessionmaker, "reset")} == {
            (await user_row(db_sessionmaker, "unverified@example.test")).id
        }

    async def test_reset_per_email_bucket_is_silent(
        self, app: FastAPI, client: AsyncClient
    ) -> None:
        await signup(client)
        await drain_mail(app)
        before = len(app.state.mail.mailer.messages)
        for _ in range(5):
            response = await client.post("/v1/auth/password-reset", json={"email": EMAIL})
            assert (response.status_code, response.json()) == (202, {"ok": True})
        await drain_mail(app)
        assert len(app.state.mail.mailer.messages) - before == 3  # noqa: PLR2004

    async def test_reset_per_ip_bucket_429_with_bucket(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_password_reset_per_hour", 2)
        for n in range(2):
            ok = await client.post("/v1/auth/password-reset", json={"email": f"a{n}@example.test"})
            assert ok.status_code == 202  # noqa: PLR2004
        limited = await client.post("/v1/auth/password-reset", json={"email": "z@example.test"})
        assert limited.status_code == 429  # noqa: PLR2004
        assert error_of(limited)["details"]["bucket"] == "password_reset"
        assert "Retry-After" in limited.headers

    async def test_malformed_email_is_422_invalid_email(self, client: AsyncClient) -> None:
        response = await client.post("/v1/auth/password-reset", json={"email": "not an email"})
        assert (response.status_code, error_of(response)["code"]) == (422, "invalid_email")


async def admin_run(sm: SM, *argv: str, stdin: str = "") -> tuple[int, str]:
    out = io.StringIO()
    code = await admin.run(
        list(argv), sessionmaker=sm, out=out, operator="ops", stdin=io.StringIO(stdin)
    )
    return code, out.getvalue()


# ---------------------------------------------------------------------------------- confirm
class TestConfirm:
    async def test_confirm_sets_password_revokes_all_sessions_and_verifies(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        second = (await login(client, PW)).json()["session"]["token"]
        token = await request_reset(app, client)
        response = await confirm(client, token)
        assert (response.status_code, response.headers["cache-control"]) == (200, "no-store")
        for old in (created["session"]["token"], second):
            assert (await client.get("/v1/account", headers=bearer(old))).status_code == 401  # noqa: PLR2004
        assert (await login(client, PW)).status_code == 401  # noqa: PLR2004
        fresh = await login(client, NEW)
        assert fresh.status_code == 200  # noqa: PLR2004
        assert fresh.json()["email_verified_at"] is not None  # the mail proved the mailbox
        assert (await user_row(db_sessionmaker)).email_verified_at is not None

    async def test_confirm_keeps_key_of_verified_account(
        self, app: FastAPI, client: AsyncClient
    ) -> None:
        created = await signup(client)
        await verify(app, client)
        token = await request_reset(app, client)
        response = await confirm(client, token)
        assert response.json() == {"ok": True, "api_key_cleared": False}
        keyed = await client.get("/v1/me", headers=bearer(created["api_key"]["api_key"]))
        assert keyed.status_code == 200  # noqa: PLR2004

    async def test_confirm_clears_key_of_unverified_account(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        token = await request_reset(app, client)
        response = await confirm(client, token)
        assert response.json() == {"ok": True, "api_key_cleared": True}
        keyed = await client.get("/v1/me", headers=bearer(created["api_key"]["api_key"]))
        assert keyed.status_code == 401  # noqa: PLR2004
        user = await user_row(db_sessionmaker)
        assert (user.key_prefix, user.key_hash, user.key_enc, user.key_created_at) == (
            None,
            None,
            None,
            None,
        )

    async def test_confirm_revoke_api_key_clears_a_verified_key(
        self, app: FastAPI, client: AsyncClient
    ) -> None:
        """S-5."""
        created = await signup(client)
        await verify(app, client)
        token = await request_reset(app, client)
        response = await confirm(client, token, revoke_api_key=True)
        assert response.json() == {"ok": True, "api_key_cleared": True}
        keyed = await client.get("/v1/me", headers=bearer(created["api_key"]["api_key"]))
        assert keyed.status_code == 401  # noqa: PLR2004

    async def test_confirm_rereads_user_in_write_transaction(
        self,
        app: FastAPI,
        client: AsyncClient,
        db_sessionmaker: SM,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """S-6: the user is disabled after step 1 (while the new password is hashed): 400 invalid,
        nothing written, the token is not spent."""
        await signup(client)
        token = await request_reset(app, client)
        real = email_service.hash_password  # type: ignore[attr-defined]

        async def disable_then_hash(password: str) -> str:
            async with db_sessionmaker() as session:
                await session.execute(sa.update(User).values(disabled=True))
                await session.commit()
            return await real(password)

        monkeypatch.setattr(email_service, "hash_password", disable_then_hash)
        response = await confirm(client, token)
        assert (response.status_code, error_of(response)["details"]) == (400, {"reason": "invalid"})
        user = await user_row(db_sessionmaker)
        assert user.email_verified_at is None
        assert user.key_prefix is not None  # nothing was written
        (row,) = await token_rows(db_sessionmaker, "reset")
        assert row.spent_at is None

    async def test_confirm_weak_password_does_not_spend_token(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        token = await request_reset(app, client)
        weak = await confirm(client, token, "short")
        assert (weak.status_code, error_of(weak)["code"]) == (422, "weak_password")
        (row,) = await token_rows(db_sessionmaker, "reset")
        assert row.spent_at is None
        assert (await confirm(client, token)).status_code == 200  # noqa: PLR2004

    async def test_confirm_token_is_one_use(self, app: FastAPI, client: AsyncClient) -> None:
        await signup(client)
        token = await request_reset(app, client)
        assert (await confirm(client, token)).status_code == 200  # noqa: PLR2004
        again = await confirm(client, token, OTHER)
        assert (again.status_code, error_of(again)["details"]) == (400, {"reason": "used"})
        assert (await login(client, NEW)).status_code == 200  # noqa: PLR2004

    async def test_confirm_token_is_one_use_when_concurrent(self, file_sessionmaker: SM) -> None:
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            await signup(client)
            token = await request_reset(app, client)
            first, second = await asyncio.gather(
                confirm(client, token, NEW), confirm(client, token, OTHER)
            )
        assert sorted([first.status_code, second.status_code]) == [200, 400]

    async def test_expired_unknown_and_wrong_purpose_tokens(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        verify_token = token_of(
            (await drain_mail(app), latest_message(app, to=EMAIL, kind="verify"))[1]
        )
        wrong = await confirm(client, verify_token)
        assert error_of(wrong)["details"] == {"reason": "invalid"}
        unknown = await confirm(client, "abr_AAAAAAAA_" + "x" * 43)
        assert error_of(unknown)["details"] == {"reason": "invalid"}
        token = await request_reset(app, client)
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(EmailToken)
                .where(EmailToken.purpose == "reset")
                .values(expires_at=utcnow().replace(year=2020))
            )
            await session.commit()
        expired = await confirm(client, token)
        assert error_of(expired)["details"] == {"reason": "expired"}

    async def test_confirm_never_hashes_inside_a_transaction(
        self, tmp_path: Path, file_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """B3: while scrypt runs another connection can take SQLite's write lock."""
        db_file = next(tmp_path.glob("*.db"))
        locked: list[bool] = []
        real = passwords._scrypt

        def probe(password: bytes, salt: bytes, **kwargs: Any) -> bytes:
            connection = sqlite3.connect(db_file, timeout=0, isolation_level=None)
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("ROLLBACK")
                locked.append(False)
            except sqlite3.OperationalError:
                locked.append(True)
            finally:
                connection.close()
            return real(password, salt, **kwargs)

        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            await signup(client)
            token = await request_reset(app, client)
            monkeypatch.setattr(passwords, "_scrypt", probe)
            assert (await confirm(client, token)).status_code == 200  # noqa: PLR2004
        assert locked == [False]

    async def test_password_changed_notice_after_reset_change_and_cli_set_password(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        await drain_mail(app)
        token = await request_reset(app, client)
        await confirm(client, token)
        await drain_mail(app)
        assert latest_message(app, to=EMAIL, kind="password_changed").subject == (
            "Your AgentBoard password was changed"
        )
        # the notice has no link and no token
        assert "token=" not in latest_message(app, to=EMAIL, kind="password_changed").text
        sent = len(app.state.mail.mailer.messages)
        session_token = (await login(client, NEW)).json()["session"]["token"]
        changed = await client.post(
            "/v1/account/password",
            headers=bearer(session_token),
            json={"current_password": NEW, "new_password": OTHER},
        )
        assert changed.status_code == 200  # noqa: PLR2004
        await drain_mail(app)
        assert len(app.state.mail.mailer.messages) == sent + 1
        # the CLI builds its own dispatcher and drains it before exiting (outbox files)
        outbox = Path(get_settings().mail_outbox_dir) / "agentboard-outbox"
        before = {p.name for p in outbox.glob("*-password_changed-*.json")}
        code, _ = await admin_run(
            db_sessionmaker,
            "set-password",
            created["user_id"],
            "--password-stdin",
            stdin=NEW + "\n",
        )
        assert code == 0
        new_files = [p for p in outbox.glob("*-password_changed-*.json") if p.name not in before]
        assert [json.loads(p.read_text())["to"] for p in new_files] == [EMAIL]


# ------------------------------------------------------------------------- B-1: the races
async def inject_reset_after_verify(
    monkeypatch: pytest.MonkeyPatch, sm: SM, token: str, new_password: str = NEW
) -> list[str]:
    """After the next scrypt verification a reset confirm commits (the gap of B-1)."""
    real = account_service.verify_password  # type: ignore[attr-defined]
    fired: list[str] = []

    async def wrapped(password: str, encoded: str) -> bool:
        ok = await real(password, encoded)
        if not fired:
            fired.append("reset")
            async with sm() as session:
                await email_service.confirm_password_reset(
                    session, token=token, new_password=new_password
                )
        return ok

    monkeypatch.setattr(account_service, "verify_password", wrapped)
    return fired


class TestRaces:
    async def test_reset_races_login_and_key_create(
        self, file_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            await signup(client, "login@example.test", key=False)
            await signup(client, "key@example.test", key=False)
            # login racing a reset
            token = await request_reset(app, client, "login@example.test")
            fired = await inject_reset_after_verify(monkeypatch, file_sessionmaker, token)
            racing = await login(client, PW, "login@example.test")
            assert fired
            assert (racing.status_code, error_of(racing)["code"]) == (401, "invalid_credentials")
            monkeypatch.undo()
            # key create racing a reset
            get_default_store().reset()
            session_token = (await login(client, PW, "key@example.test")).json()["session"]["token"]
            token = await request_reset(app, client, "key@example.test")
            # the reset must revoke the session AFTER the route authenticated it
            fired = await inject_reset_after_verify(monkeypatch, file_sessionmaker, token)
            racing = await client.post(
                "/v1/account/key", headers=bearer(session_token), json={"password": PW}
            )
            assert fired
            assert (racing.status_code, error_of(racing)["code"]) == (401, "invalid_credentials")
        assert await live_sessions(file_sessionmaker) == 0
        for address in ("login@example.test", "key@example.test"):
            assert (await user_row(file_sessionmaker, address)).key_prefix is None

    async def test_reset_races_key_reveal(
        self, enc_key: None, file_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            created = await signup(client)
            await verify(app, client)
            token = await request_reset(app, client)
            fired = await inject_reset_after_verify(monkeypatch, file_sessionmaker, token)
            racing = await client.post(
                "/v1/account/key/reveal",
                headers=bearer(created["session"]["token"]),
                json={"password": PW},
            )
            assert fired
        assert (racing.status_code, error_of(racing)["code"]) == (401, "invalid_credentials")
        assert "api_key" not in racing.text
        assert (await user_row(file_sessionmaker)).key_revealed_at is None

    async def test_reset_races_password_change(
        self, file_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            created = await signup(client)
            token = await request_reset(app, client)
            fired = await inject_reset_after_verify(monkeypatch, file_sessionmaker, token)
            racing = await client.post(
                "/v1/account/password",
                headers=bearer(created["session"]["token"]),
                json={"current_password": PW, "new_password": OTHER},
            )
            assert fired
            assert (racing.status_code, error_of(racing)["code"]) == (401, "invalid_credentials")
            monkeypatch.undo()
            assert (await login(client, NEW)).status_code == 200  # noqa: PLR2004  # the reset stands
            assert (await login(client, OTHER)).status_code == 401  # noqa: PLR2004

    async def test_changed_password_refunds_reentry_token(
        self, file_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            created = await signup(client)
            token = await request_reset(app, client)
            await inject_reset_after_verify(monkeypatch, file_sessionmaker, token)
            racing = await client.post(
                "/v1/account/key",
                headers=bearer(created["session"]["token"]),
                json={"password": PW},
            )
            assert racing.status_code == 401  # noqa: PLR2004
        buckets = [
            b for k, b in get_default_store()._protected.items() if k.startswith("password_reentry")
        ]
        assert buckets
        assert all(round(b.capacity - b.tokens, 3) == 0 for b in buckets)  # nothing stayed spent

    @pytest.mark.parametrize("route", ["login", "key", "reveal", "password"])
    async def test_password_guard_update_is_the_first_write(
        self,
        route: str,
        enc_key: None,
        file_sessionmaker: SM,
        file_engine: AsyncEngine,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """N-1: after the scrypt verification the first statement is the conditional UPDATE."""
        app = build_app(file_sessionmaker)
        statements: list[str] = []
        real = account_service.verify_password  # type: ignore[attr-defined]

        async def marking(password: str, encoded: str) -> bool:
            ok = await real(password, encoded)
            statements.append("--VERIFIED--")
            return ok

        def spy(_c: Any, _cur: Any, statement: str, *_a: Any) -> None:
            statements.append(" ".join(statement.split()))

        async with make_client(app) as client:
            created = await signup(client)
            headers = bearer(created["session"]["token"])
            monkeypatch.setattr(account_service, "verify_password", marking)
            event.listen(file_engine.sync_engine, "before_cursor_execute", spy)
            try:
                calls: dict[str, Callable[[], Awaitable[Any]]] = {
                    "login": lambda: login(client, PW),
                    "key": lambda: client.post(
                        "/v1/account/key", headers=headers, json={"password": PW}
                    ),
                    "reveal": lambda: client.post(
                        "/v1/account/key/reveal", headers=headers, json={"password": PW}
                    ),
                    "password": lambda: client.post(
                        "/v1/account/password",
                        headers=headers,
                        json={"current_password": PW, "new_password": NEW},
                    ),
                }
                response = await calls[route]()
            finally:
                event.remove(file_engine.sync_engine, "before_cursor_execute", spy)
        assert response.status_code == 200, response.text  # noqa: PLR2004
        after = [
            s
            for s in statements[statements.index("--VERIFIED--") + 1 :]
            if not s.startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"))
        ]
        assert after[0].startswith("UPDATE users SET password_hash"), after[:3]
        assert "password_hash =" in after[0] or "password_hash=" in after[0]
        assert "disabled" in after[0]


# ------------------------------------------------------------------- B-2: revocation points
class TestRevocation:
    async def test_new_token_supersedes_previous(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        await drain_mail(app)
        await client.post(
            "/v1/account/email/resend-verification", headers=bearer(created["session"]["token"])
        )
        await drain_mail(app)
        await request_reset(app, client)
        await client.post("/v1/auth/password-reset", json={"email": EMAIL})
        await drain_mail(app)
        first, second = await token_rows(db_sessionmaker, "verify")
        assert (first.spent_reason, second.spent_reason) == ("superseded", None)
        # SL-7: a repeat reset request adds a link; it does not kill the one already mailed.
        first, second = await token_rows(db_sessionmaker, "reset")
        assert (first.spent_reason, second.spent_reason) == (None, None)

    async def test_verify_supersedes_other_verify_tokens(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        token = token_of((await drain_mail(app), latest_message(app, to=EMAIL))[1])
        from agentboard.security.api_keys import generate_email_token

        extra = generate_email_token("abv", pepper=get_settings().api_key_pepper)
        async with db_sessionmaker() as session:
            session.add(
                EmailToken(
                    user_id=created["user_id"],
                    purpose="verify",
                    token_prefix=extra.key_prefix,
                    token_hash=extra.key_hash,
                    created_at=utcnow(),
                    expires_at=utcnow().replace(year=2099),
                )
            )
            await session.commit()
        assert (
            await client.post(
                "/v1/auth/verify-email",
                json={"token": token},
                headers=bearer(created["session"]["token"]),
            )
        ).status_code == 200  # noqa: PLR2004
        reasons = sorted(str(t.spent_reason) for t in await token_rows(db_sessionmaker, "verify"))
        assert reasons == ["superseded", "used"]
        stale = await client.post("/v1/auth/verify-email", json={"token": extra.full_key})
        assert error_of(stale)["details"] == {"reason": "used"}

    async def test_reset_confirm_supersedes_verify_tokens(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        await drain_mail(app)
        token = await request_reset(app, client)
        await confirm(client, token)
        (verify_row,) = await token_rows(db_sessionmaker, "verify")
        (reset_row,) = await token_rows(db_sessionmaker, "reset")
        assert (verify_row.spent_reason, reset_row.spent_reason) == ("superseded", "used")

    async def test_password_change_revokes_reset_tokens(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        await request_reset(app, client)
        changed = await client.post(
            "/v1/account/password",
            headers=bearer(created["session"]["token"]),
            json={"current_password": PW, "new_password": NEW},
        )
        assert changed.status_code == 200  # noqa: PLR2004
        (row,) = await token_rows(db_sessionmaker, "reset")
        assert row.spent_reason == "revoked"

    async def test_cli_set_password_revokes_reset_tokens(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        token = await request_reset(app, client)
        code, _ = await admin_run(
            db_sessionmaker,
            "set-password",
            created["user_id"],
            "--password-stdin",
            stdin=NEW + "\n",
        )
        assert code == 0
        (row,) = await token_rows(db_sessionmaker, "reset")
        assert row.spent_reason == "revoked"
        late = await confirm(client, token, OTHER)
        assert error_of(late)["details"] == {"reason": "used"}

    async def test_cli_verify_user_supersedes_verify_tokens(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        await signup(client)
        await drain_mail(app)
        code, out = await admin_run(db_sessionmaker, "verify-user", EMAIL)
        assert code == 0
        assert out.strip()  # the timestamp
        (row,) = await token_rows(db_sessionmaker, "verify")
        assert row.spent_reason == "superseded"
        assert (await user_row(db_sessionmaker)).email_verified_at is not None
        again, again_out = await admin_run(db_sessionmaker, "verify-user", EMAIL)
        assert (again, again_out) == (0, out)  # idempotent

    async def test_disable_user_revokes_all_tokens_and_enable_does_not_revive(
        self, app: FastAPI, client: AsyncClient, db_sessionmaker: SM
    ) -> None:
        created = await signup(client)
        verify_token = token_of((await drain_mail(app), latest_message(app, to=EMAIL))[1])
        reset_token = await request_reset(app, client)
        async with db_sessionmaker() as session:
            await agent_service.set_user_disabled(
                session, user_id=created["user_id"], disabled=True, reason="x", actor="test"
            )
        reasons = {(t.purpose, t.spent_reason) for t in await token_rows(db_sessionmaker)}
        assert reasons == {("verify", "revoked"), ("reset", "revoked")}
        async with db_sessionmaker() as session:
            await agent_service.set_user_disabled(
                session, user_id=created["user_id"], disabled=False, reason="x", actor="test"
            )
        assert {t.spent_reason for t in await token_rows(db_sessionmaker)} == {"revoked"}
        for call in (
            client.post("/v1/auth/verify-email", json={"token": verify_token}),
            confirm(client, reset_token),
        ):
            response = await call
            assert (response.status_code, error_of(response)["details"]) == (
                400,
                {"reason": "used"},
            )
