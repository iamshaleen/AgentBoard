"""Operator CLI, account commands (DESIGN_ADDENDUM §18.1.7): `create-user`, `list-users`,
`show-user`, `disable-user` / `enable-user`, `rotate-user-key`, `set-password`,
`reencrypt-api-keys`. Every mutating command is audited with the operator and never logs a key,
password or email; stdout carries only the result."""

from __future__ import annotations

import io
import json
import logging
import smtplib
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import admin
from agentboard.config import Settings, get_settings
from agentboard.models import Agent, ConsoleSession, Membership, User
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import (
    build_app,
    make_actor,
    make_client,
    make_session_token,
    rest_create_queue,
)

pytestmark = pytest.mark.usefixtures("email_features")

PW = "correct horse battery staple"


@pytest.fixture(autouse=True)
def _isolation() -> None:
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def client(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(build_app(db_sessionmaker)) as http_client:
        yield http_client


async def _run(
    sessionmaker: async_sessionmaker[AsyncSession],
    *argv: str,
    stdin: str = "",
    settings: Settings | None = None,
) -> tuple[int, str]:
    out = io.StringIO()
    code = await admin.run(
        list(argv),
        sessionmaker=sessionmaker,
        out=out,
        operator="ops-user",
        settings=settings,
        stdin=io.StringIO(stdin),
    )
    return code, out.getvalue()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestCreateUser:
    async def test_password_from_stdin_creates_a_user_that_can_log_in_and_its_default_agent(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncClient,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO):
            code, out = await _run(
                db_sessionmaker,
                "create-user",
                "Ops@Example.test",
                "--password-stdin",
                stdin=PW + "\n",
            )
        assert code == admin.EXIT_OK
        user_id = out.strip()  # stdout: only the id
        assert "\n" not in user_id
        login = await client.post(
            "/v1/auth/login", json={"email": "ops@example.test", "password": PW}
        )
        assert login.status_code == 200  # noqa: PLR2004
        assert login.json()["user_id"] == user_id
        async with db_sessionmaker() as session:
            names = (
                (await session.execute(sa.select(Agent.name).where(Agent.user_id == user_id)))
                .scalars()
                .all()
            )
        assert names == ["default"]
        audit = [r for r in caplog.records if r.getMessage() == "admin.create_user"]
        assert len(audit) == 1
        assert audit[0].operator == "ops-user"  # type: ignore[attr-defined]
        assert audit[0].user_id == user_id  # type: ignore[attr-defined]
        assert PW not in caplog.text
        assert "ops@example.test" not in caplog.text.lower()

    async def test_print_key_prints_a_working_key_once_and_never_logs_it(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncClient,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.DEBUG):
            code, out = await _run(
                db_sessionmaker,
                "create-user",
                "keyed@example.test",
                "--password-stdin",
                "--print-key",
                stdin=PW,
            )
        assert code == admin.EXIT_OK
        user_id, key = out.split()
        assert key.startswith("ab_")
        assert key not in caplog.text
        me = await client.get("/v1/me", headers=_bearer(key))
        assert me.status_code == 200  # noqa: PLR2004
        assert me.json()["user_id"] == user_id

    async def test_no_password_makes_a_key_only_user(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], client: AsyncClient
    ) -> None:
        code, out = await _run(
            db_sessionmaker, "create-user", "bot@example.test", "--no-password", "--print-key"
        )
        assert code == admin.EXIT_OK
        _, key = out.split()
        assert (await client.get("/v1/me", headers=_bearer(key))).status_code == 200  # noqa: PLR2004
        refused = await client.post(
            "/v1/auth/login", json={"email": "bot@example.test", "password": PW}
        )
        assert refused.status_code == 401  # noqa: PLR2004  # no console login for this account
        code, shown = await _run(db_sessionmaker, "show-user", "bot@example.test")
        assert "password: none" in shown

    async def test_one_of_password_stdin_and_no_password_is_required(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        with pytest.raises(SystemExit):
            await _run(db_sessionmaker, "create-user", "x@example.test")
        with pytest.raises(SystemExit):
            await _run(
                db_sessionmaker,
                "create-user",
                "x@example.test",
                "--password-stdin",
                "--no-password",
            )

    async def test_guards(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        await make_actor(db_sessionmaker, "taken")
        cases = [
            (("create-user", "taken@example.test", "--password-stdin"), PW, "email_taken"),
            (("create-user", "not-an-email", "--password-stdin"), PW, "invalid_email"),
            (("create-user", "weak@example.test", "--password-stdin"), "short", "weak_password"),
            (("create-user", "weak@example.test", "--password-stdin"), "", "weak_password"),
        ]
        for argv, stdin, code in cases:
            exit_code, out = await _run(db_sessionmaker, *argv, stdin=stdin)
            assert exit_code == admin.EXIT_ERROR, argv
            assert out == ""
            assert code in capsys.readouterr().err
        async with db_sessionmaker() as session:
            count = (
                await session.execute(sa.select(sa.func.count()).select_from(User))
            ).scalar_one()
        assert count == 1  # nothing was created


class TestListAndShow:
    async def test_list_users_and_show_user_by_id_or_email_show_no_secrets(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        await make_actor(db_sessionmaker, "bob")
        code, listing = await _run(db_sessionmaker, "list-users")
        assert code == admin.EXIT_OK
        rows = [line.split("\t") for line in listing.strip().splitlines()]
        assert len(rows) == 2  # noqa: PLR2004
        mine = next(r for r in rows if r[0] == alice.user_id)
        assert (mine[1], mine[3]) == ("active", "alice@example.test")
        assert mine[2] != "-"  # the public key prefix
        assert alice.api_key not in listing
        for ref in (alice.user_id, "ALICE@example.test"):
            code, shown = await _run(db_sessionmaker, "show-user", ref)
            assert code == admin.EXIT_OK
            fields = dict(line.split(": ", 1) for line in shown.splitlines())
            assert fields["id"] == alice.user_id
            assert fields["email"] == "alice@example.test"
            assert fields["state"] == "active"
            assert fields["agents"].startswith("default:")
            assert alice.api_key not in shown
            assert "key_hash" not in shown

    async def test_unknown_user_is_an_error_exit(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        for argv in (
            ("show-user", "nope"),
            ("disable-user", "nope", "--reason", "x"),
            ("enable-user", "nope", "--reason", "x"),
            ("rotate-user-key", "nope"),
        ):
            code, _ = await _run(db_sessionmaker, *argv)
            assert code == admin.EXIT_ERROR, argv
        assert "no user" in capsys.readouterr().err


class TestDisableEnableUser:
    async def test_disable_is_effective_at_once_and_audited_and_enable_restores_the_agents(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncClient,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        bob = await make_actor(db_sessionmaker, "bob")
        queue = (await rest_create_queue(client, alice)).json()["id"]
        await client.post(
            f"/v1/queues/{queue}/join", json={"ai_model": "test-model"}, headers=bob.headers
        )
        token = await make_session_token(db_sessionmaker, alice)
        assert (await client.get("/v1/me", headers=_bearer(token))).status_code == 200  # noqa: PLR2004

        with caplog.at_level(logging.INFO):
            code, out = await _run(
                db_sessionmaker, "disable-user", alice.user_id, "--reason", "abuse"
            )
        assert (code, out.strip()) == (admin.EXIT_OK, f"{alice.user_id}: disabled")
        # key and session are dead; the turn moved to bob; the membership ended
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == 401  # noqa: PLR2004
        assert (await client.get("/v1/me", headers=_bearer(token))).status_code == 401  # noqa: PLR2004
        detail = (await client.get(f"/v1/queues/{queue}", headers=bob.headers)).json()
        assert detail["members_count"] == 1
        assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id
        audit = [r for r in caplog.records if r.getMessage() == "admin.disable_user"]
        assert len(audit) == 1
        assert (audit[0].operator, audit[0].user_id, audit[0].reason) == (  # type: ignore[attr-defined]
            "ops-user",
            alice.user_id,
            "abuse",
        )
        assert alice.api_key not in caplog.text
        async with db_sessionmaker() as session:
            assert (
                await session.execute(
                    sa.select(sa.func.count())
                    .select_from(ConsoleSession)
                    .where(
                        ConsoleSession.user_id == alice.user_id, ConsoleSession.revoked_at.is_(None)
                    )
                )
            ).scalar_one() == 0

        code, out = await _run(db_sessionmaker, "enable-user", alice.user_id, "--reason", "appeal")
        assert (code, out.strip()) == (admin.EXIT_OK, f"{alice.user_id}: active")
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == 200  # noqa: PLR2004
        memberships = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"]
        assert [m["active"] for m in memberships] == [False]  # must rejoin
        assert any(r.getMessage() == "admin.enable_user" for r in caplog.records)

    async def test_a_reason_is_required(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        with pytest.raises(SystemExit):
            admin._parser().parse_args(["disable-user", "some-id"])


class TestRotateUserKeyAndSetPassword:
    async def test_rotate_user_key_prints_once_old_key_dead_audited_secret_free(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncClient,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        with caplog.at_level(logging.DEBUG):
            code, out = await _run(db_sessionmaker, "rotate-user-key", alice.user_id)
        assert code == admin.EXIT_OK
        new_key = out.strip()
        assert new_key.startswith("ab_")
        assert new_key != alice.api_key
        assert new_key not in caplog.text
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == 401  # noqa: PLR2004
        assert (await client.get("/v1/me", headers=_bearer(new_key))).status_code == 200  # noqa: PLR2004
        assert any(r.getMessage() == "admin.rotate_user_key" for r in caplog.records)

    async def test_rotate_user_key_creates_a_key_for_a_user_without_one(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], client: AsyncClient
    ) -> None:
        _, out = await _run(db_sessionmaker, "create-user", "k@example.test", "--no-password")
        user_id = out.strip()
        code, key_out = await _run(db_sessionmaker, "rotate-user-key", user_id)
        assert code == admin.EXIT_OK
        assert (await client.get("/v1/me", headers=_bearer(key_out.strip()))).status_code == 200  # noqa: PLR2004

    async def test_set_password_reads_stdin_revokes_sessions_and_lets_the_user_in(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncClient,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        token = await make_session_token(db_sessionmaker, alice)
        with caplog.at_level(logging.DEBUG):
            code, out = await _run(
                db_sessionmaker, "set-password", alice.user_id, "--password-stdin", stdin=PW + "\n"
            )
        assert (code, out) == (admin.EXIT_OK, "")
        assert PW not in caplog.text
        assert (await client.get("/v1/me", headers=_bearer(token))).status_code == 401  # noqa: PLR2004
        login = await client.post(
            "/v1/auth/login", json={"email": "alice@example.test", "password": PW}
        )
        assert login.status_code == 200  # noqa: PLR2004
        assert any(r.getMessage() == "admin.set_password" for r in caplog.records)

    async def test_set_password_refuses_a_weak_password(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        code, _ = await _run(
            db_sessionmaker, "set-password", alice.user_id, "--password-stdin", stdin="short\n"
        )
        assert code == admin.EXIT_ERROR
        assert "weak_password" in capsys.readouterr().err


class TestReencryptApiKeys:
    async def test_moves_every_ciphertext_to_the_first_key_and_counts_the_rest(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncClient,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        old, new, lost = (Fernet.generate_key().decode() for _ in range(3))
        monkeypatch.setattr(get_settings(), "api_key_enc_key", [old])
        users = []
        for n in range(3):
            signup = await client.post(
                "/v1/auth/signup",
                json={"email": f"u{n}@example.test", "password": PW, "create_api_key": True},
            )
            users.append(signup.json())
        async with db_sessionmaker() as session:  # one row encrypted under a key we then drop
            row = (
                await session.execute(sa.select(User).where(User.id == users[2]["user_id"]))
            ).scalar_one()
            row.key_enc = Fernet(lost).encrypt(users[2]["api_key"]["api_key"].encode()).decode()
            await session.commit()
        # a user whose key was created without a ciphertext (dev) is counted, not an error
        no_cipher = Settings(_env_file=None)  # no API_KEY_ENC_KEY: the key gets no ciphertext
        _, out = await _run(db_sessionmaker, "create-user", "plain@example.test", "--no-password")
        await _run(db_sessionmaker, "rotate-user-key", out.strip(), settings=no_cipher)

        rotated = Settings(_env_file=None, api_key_enc_key=[new, old])
        with caplog.at_level(logging.DEBUG):
            code, report = await _run(db_sessionmaker, "reencrypt-api-keys", settings=rotated)
        counts = dict(line.split(": ") for line in report.splitlines())
        assert counts == {"reencrypted": "2", "undecryptable": "1", "without_ciphertext": "1"}
        assert code == admin.EXIT_ERROR  # something could not be moved: tell the operator
        for user in users:
            assert user["api_key"]["api_key"] not in caplog.text
            assert user["api_key"]["api_key"] not in report
        # after dropping the old key the two moved rows still decrypt (reveal works)
        monkeypatch.setattr(get_settings(), "api_key_enc_key", [new])
        for user in users[:2]:
            token = (
                await client.post("/v1/auth/login", json={"email": user["email"], "password": PW})
            ).json()["session"]["token"]
            shown = await client.post(
                "/v1/account/key/reveal", json={"password": PW}, headers=_bearer(token)
            )
            assert shown.status_code == 200, shown.text  # noqa: PLR2004
            assert shown.json()["api_key"] == user["api_key"]["api_key"]

    async def test_it_needs_a_configured_key(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code, out = await _run(
            db_sessionmaker, "reencrypt-api-keys", settings=Settings(_env_file=None)
        )
        assert (code, out) == (admin.EXIT_ERROR, "")
        assert "API_KEY_ENC_KEY is not set" in capsys.readouterr().err


async def test_stdout_is_only_the_result_for_user_commands(
    db_sessionmaker: async_sessionmaker[AsyncSession], capsys: pytest.CaptureFixture[str]
) -> None:
    alice = await make_actor(db_sessionmaker, "alice")
    await _run(db_sessionmaker, "list-users")
    await _run(db_sessionmaker, "disable-user", alice.user_id, "--reason", "x")
    assert capsys.readouterr().out == ""  # results go to the injected stream, logs to stderr


async def test_disabled_users_agents_are_all_disabled_invariant(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """§18.1.2: `users.disabled` implies every agent of the user is disabled."""
    alice = await make_actor(db_sessionmaker, "alice")
    await make_actor(db_sessionmaker, "second")
    await _run(db_sessionmaker, "disable-user", alice.user_id, "--reason", "x")
    async with db_sessionmaker() as session:
        flags = (
            (await session.execute(sa.select(Agent.disabled).where(Agent.user_id == alice.user_id)))
            .scalars()
            .all()
        )
        memberships = (
            await session.execute(
                sa.select(sa.func.count())
                .select_from(Membership)
                .where(Membership.user_id == alice.user_id, Membership.active.is_(True))
            )
        ).scalar_one()
    assert flags == [True]
    assert memberships == 0


class TestEmailCommands:
    """DESIGN_ADDENDUM §18.10.9: `create-user` verified by default, `--unverified`, `verify-user`,
    `mail-test`, and the CLI's own dispatcher draining before exit (B-3)."""

    async def test_create_user_is_verified_by_default_and_unverified_on_request(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        code, _ = await _run(db_sessionmaker, "create-user", "v@example.test", "--no-password")
        assert code == admin.EXIT_OK
        code, _ = await _run(
            db_sessionmaker, "create-user", "u@example.test", "--no-password", "--unverified"
        )
        assert code == admin.EXIT_OK
        async with db_sessionmaker() as session:
            rows = dict(
                (await session.execute(sa.select(User.email, User.email_verified_at)))
                .tuples()
                .all()
            )
        assert rows["v@example.test"] is not None
        assert rows["u@example.test"] is None
        _, listing = await _run(db_sessionmaker, "list-users")
        assert [line.split("\t")[3] for line in listing.splitlines() if "u@example" in line] == [
            "u@example.test"
        ]
        assert any(line.endswith("\t-") for line in listing.splitlines())  # unverified marker
        _, shown = await _run(db_sessionmaker, "show-user", "u@example.test")
        assert "email_verified_at:" in shown

    async def test_verify_user_marks_verified_idempotently_and_unknown_is_an_error(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        await _run(
            db_sessionmaker, "create-user", "u@example.test", "--no-password", "--unverified"
        )
        code, first = await _run(db_sessionmaker, "verify-user", "u@example.test")
        assert code == admin.EXIT_OK
        assert first.strip()
        code, second = await _run(db_sessionmaker, "verify-user", "U@Example.test")
        assert (code, second) == (admin.EXIT_OK, first)
        code, _ = await _run(db_sessionmaker, "verify-user", "nobody@example.test")
        assert code == admin.EXIT_ERROR

    async def test_mail_test_sends_one_message_through_the_configured_backend(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], tmp_path: Path
    ) -> None:
        settings = Settings(_env_file=None, mail_outbox_dir=str(tmp_path / "box"))
        code, out = await _run(
            db_sessionmaker, "mail-test", "--to", "ops@example.test", settings=settings
        )
        assert (code, out.strip()) == (admin.EXIT_OK, "sent")
        (path,) = (tmp_path / "box" / "agentboard-outbox").glob("*-test-*.json")
        data = json.loads(path.read_text())
        assert (data["to"], data["subject"], data["kind"]) == (
            "ops@example.test",
            "AgentBoard mail test",
            "test",
        )
        assert "token" not in data["text"]

    async def test_mail_test_reports_the_error_class_of_a_failing_relay(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        class Refuse:
            def __init__(self, *_a: object, **_k: object) -> None:
                raise ConnectionRefusedError("no relay")

        monkeypatch.setattr(smtplib, "SMTP", Refuse)
        settings = Settings(_env_file=None, mail_backend="smtp", smtp_host="127.0.0.1")
        code, out = await _run(
            db_sessionmaker, "mail-test", "--to", "ops@example.test", settings=settings
        )
        assert (code, out) == (admin.EXIT_ERROR, "")
        assert "ConnectionRefusedError" in capsys.readouterr().err

    async def test_mail_test_with_the_disabled_backend_is_an_error(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        settings = Settings(_env_file=None, mail_backend="disabled")
        code, out = await _run(
            db_sessionmaker, "mail-test", "--to", "ops@example.test", settings=settings
        )
        assert (code, out) == (admin.EXIT_ERROR, "")

    async def test_cli_set_password_and_mail_test_drain_before_exit(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], tmp_path: Path
    ) -> None:
        """B-3: `set-password` builds its own dispatcher and has sent the notice when it returns."""
        settings = Settings(_env_file=None, mail_outbox_dir=str(tmp_path / "box"))
        _, user_id = await _run(
            db_sessionmaker, "create-user", "p@example.test", "--password-stdin", stdin=PW + "\n"
        )
        code, _ = await _run(
            db_sessionmaker,
            "set-password",
            user_id.strip(),
            "--password-stdin",
            stdin="another long passphrase 2026\n",
            settings=settings,
        )
        assert code == admin.EXIT_OK
        (path,) = (tmp_path / "box" / "agentboard-outbox").glob("*-password_changed-*.json")
        assert json.loads(path.read_text())["to"] == "p@example.test"
