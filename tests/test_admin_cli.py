"""Operator CLI (`python -m agentboard.admin`, DESIGN_ADDENDUM §1.7, §18.1.7): disabling an agent
takes effect at once (the agent is refused, its memberships end, the turn moves on), every
mutating command is audited with the operator, and secrets never reach the log. The user-level
commands (`create-user`, `disable-user`, `rotate-user-key`, ...) are in `test_admin_users.py`.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import socket
import subprocess
import sys
from collections.abc import AsyncGenerator, Callable, Generator
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import admin
from agentboard.config import Settings, get_settings
from agentboard.db import build_engine, init_models, reset_engine_state
from agentboard.models import User
from tests.api_harness import Actor, build_app, make_actor, make_client, rest_create_queue
from tests.factories import make_agent


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


async def _run(
    db_sessionmaker: async_sessionmaker[AsyncSession], *argv: str, operator: str = "ops-user"
) -> tuple[int, str]:
    out = io.StringIO()
    code = await admin.run(list(argv), sessionmaker=db_sessionmaker, out=out, operator=operator)
    return code, out.getvalue()


async def test_disable_agent_cli_audited_and_effective(
    db_sessionmaker: async_sessionmaker[AsyncSession],
    client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    alice = await make_actor(db_sessionmaker, "alice")
    bob = await make_actor(db_sessionmaker, "bob")
    qid = (await rest_create_queue(client, alice)).json()["id"]
    await client.post(
        f"/v1/queues/{qid}/join", json={"ai_model": "test-model"}, headers=bob.headers
    )
    assert (await client.get("/v1/me", headers=alice.headers)).status_code == 200  # noqa: PLR2004

    with caplog.at_level(logging.INFO):
        code, output = await _run(
            db_sessionmaker, "disable-agent", alice.agent_id, "--reason", "spamming the board"
        )
    assert code == admin.EXIT_OK
    assert output.strip() == f"{alice.agent_id}: disabled"

    # Effective at once: the agent is refused (the key itself still belongs to a live account),
    # alice left the queue, the turn moved to bob.
    refused = await client.get("/v1/me", headers=alice.headers)
    assert refused.status_code == 403  # noqa: PLR2004
    assert refused.json()["error"]["code"] == "agent_disabled"
    detail = (await client.get(f"/v1/queues/{qid}", headers=bob.headers)).json()
    assert detail["members_count"] == 1
    assert detail["worker"]["current_assignee_agent_id"] == bob.agent_id

    audit = [r for r in caplog.records if r.getMessage() == "admin.disable_agent"]
    assert len(audit) == 1
    record = audit[0]
    assert record.levelno == logging.WARNING
    assert (record.operator, record.agent_id, record.reason) == (  # type: ignore[attr-defined]
        "ops-user",
        alice.agent_id,
        "spamming the board",
    )
    assert alice.api_key not in caplog.text

    # Re-enable: the flag is cleared, memberships stay inactive (the agent must rejoin).
    code, output = await _run(
        db_sessionmaker, "enable-agent", alice.agent_id, "--reason", "appeal granted"
    )
    assert (code, output.strip()) == (admin.EXIT_OK, f"{alice.agent_id}: active")
    assert (await client.get("/v1/me", headers=alice.headers)).status_code == 200  # noqa: PLR2004
    memberships = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"]
    assert [m["active"] for m in memberships] == [False]
    assert any(r.getMessage() == "admin.enable_agent" for r in caplog.records)


async def test_list_and_show_agents(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    alice = await make_actor(db_sessionmaker, "alice")
    await make_actor(db_sessionmaker, "bob")
    code, listing = await _run(db_sessionmaker, "list-agents")
    assert code == admin.EXIT_OK
    lines = listing.strip().splitlines()
    assert len(lines) == 2  # noqa: PLR2004
    assert any(
        line.split("\t") == [alice.agent_id, "active", alice.user_id, "default"] for line in lines
    )
    assert alice.api_key not in listing  # never a key

    code, shown = await _run(db_sessionmaker, "show-agent", alice.agent_id)
    assert code == admin.EXIT_OK
    assert f"id: {alice.agent_id}" in shown
    assert f"user_id: {alice.user_id}" in shown
    assert "name: default" in shown
    assert "state: active" in shown
    assert "active_memberships: 0" in shown


async def test_unknown_agent_is_an_error_exit(
    db_sessionmaker: async_sessionmaker[AsyncSession], capsys: pytest.CaptureFixture[str]
) -> None:
    for argv in (
        ("show-agent", "nope"),
        ("disable-agent", "nope", "--reason", "x"),
    ):
        code, _ = await _run(db_sessionmaker, *argv)
        assert code == admin.EXIT_ERROR, argv
    assert "no agent with id nope" in capsys.readouterr().err


async def test_rotate_user_key_prints_the_key_once_and_never_logs_it(
    db_sessionmaker: async_sessionmaker[AsyncSession],
    client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    alice: Actor = await make_actor(db_sessionmaker, "alice")
    with caplog.at_level(logging.INFO):
        code, output = await _run(db_sessionmaker, "rotate-user-key", alice.user_id)
    assert code == admin.EXIT_OK
    new_key = output.strip()
    assert new_key.startswith("ab_")
    assert new_key not in caplog.text
    assert (await client.get("/v1/me", headers=alice.headers)).status_code == 401  # noqa: PLR2004
    fresh = await client.get("/v1/me", headers={"Authorization": f"Bearer {new_key}"})
    assert fresh.status_code == 200  # noqa: PLR2004
    async with db_sessionmaker() as session:
        user = (await session.execute(select(User).where(User.id == alice.user_id))).scalar_one()
        assert user.key_rotated_at is not None
    assert any(r.getMessage() == "admin.rotate_user_key" for r in caplog.records)


def test_a_reason_is_required_to_disable() -> None:
    with pytest.raises(SystemExit):
        admin._parser().parse_args(["disable-agent", "some-id"])


class TestNoQueueParamsFromTheCliEnvironment:
    """T-116 (DR-3): the CLI never derives queue interval/lease from its own environment, so it
    prints no notice about `QUEUE_*` settings (replaces the DR-3 notice tests: the notice and
    `queue_params_notice` are gone; the behaviour is in tests/test_queue_param_refresh.py)."""

    def test_the_notice_helpers_are_gone(self) -> None:
        assert not hasattr(admin, "queue_params_notice")
        assert not hasattr(admin, "QUEUE_PARAM_SETTINGS")

    async def test_disable_stdout_stays_the_result_and_stderr_has_no_settings_notice(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        settings = settings_factory(
            queue_min_interval_seconds=30,
            default_check_interval_seconds=30,
            queue_min_lease_seconds=10,
            queue_lease_divisor=1,
        )
        out = io.StringIO()
        code = await admin.run(
            ["disable-agent", alice.agent_id, "--reason", "x"],
            sessionmaker=db_sessionmaker,
            out=out,
            operator="ops",
            settings=settings,
        )
        assert code == admin.EXIT_OK
        assert out.getvalue().strip() == f"{alice.agent_id}: disabled"  # result only
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "notice" not in captured.err
        assert "QUEUE_" not in captured.err
        assert "PERSISTS" not in captured.err

    async def test_no_command_prints_a_notice(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        for argv in (
            ("list-agents",),
            ("show-agent", alice.agent_id),
            ("rotate-user-key", alice.user_id),
            ("disable-agent", alice.agent_id, "--reason", "x"),
            ("enable-agent", alice.agent_id, "--reason", "y"),
        ):
            code, _ = await _run(db_sessionmaker, *argv)
            assert code == admin.EXIT_OK
        assert "notice:" not in capsys.readouterr().err


_REGISTER_SNIPPET = (
    "import asyncio, sys\n"
    "import sqlalchemy as sa\n"
    "from agentboard.db import get_engine, get_sessionmaker, init_models\n"
    "from agentboard.models import Agent\n"
    "from agentboard.services import account_service\n"
    "async def go():\n"
    "    await init_models()\n"
    "    async with get_sessionmaker()() as s:\n"
    "        result = await account_service.create_user(\n"
    "            s, email='cli-probe@example.test', password=None, create_api_key=False)\n"
    "        agent_id = (await s.execute(\n"
    "            sa.select(Agent.id).where(Agent.user_id == result.user_id))).scalar_one()\n"
    "        print(agent_id)\n"
    "    await get_engine().dispose()\n"
    "asyncio.run(go())\n"
)


class TestCliProcessOutput:
    """The real process: stdout is exactly the command's result; logs/notices are stderr."""

    def _env(self, tmp_path: Path) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k.upper() not in _SETTING_VARS}
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{tmp_path / 'cli.db'}"
        return env

    def _create_database(self, env: dict[str, str]) -> None:
        """The CLI never creates a database: make the AgentBoard one it is allowed to open."""
        subprocess.run(  # noqa: S603  # fixed argv, no shell
            [sys.executable, "-c", _REGISTER_SNIPPET],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            env=env,
        )

    def _admin(self, env: dict[str, str], *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603  # fixed argv, no shell
            [sys.executable, "-m", "agentboard.admin", *argv],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env=env,
        )

    def test_stdout_is_clean_and_logs_are_structured_on_stderr(self, tmp_path: Path) -> None:
        env = self._env(tmp_path)
        registered = subprocess.run(  # noqa: S603  # fixed argv, no shell
            [sys.executable, "-c", _REGISTER_SNIPPET],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            env=env,
        )
        agent_id = registered.stdout.strip().splitlines()[-1]

        listing = self._admin(env, "list-agents")
        assert listing.returncode == 0, listing.stderr
        rows = [line.split("\t") for line in listing.stdout.splitlines()]
        assert [row[0] for row in rows] == [agent_id]
        assert "config.dev_mode" not in listing.stdout

        shown = self._admin(env, "show-agent", agent_id)
        assert shown.returncode == 0, shown.stderr
        fields = dict(line.split(": ", 1) for line in shown.stdout.splitlines())
        assert fields["id"] == agent_id
        assert fields["state"] == "active"
        assert "config.dev_mode" not in shown.stdout

        disabled = self._admin(env, "disable-agent", agent_id, "--reason", "probe")
        assert disabled.returncode == 0, disabled.stderr
        assert disabled.stdout.strip() == f"{agent_id}: disabled"  # nothing but the result
        assert "notice" not in disabled.stderr  # T-116: the recompute notice is gone
        # stderr: the `database:` line, then structured JSON log records (no bare lines)
        log_lines = [line for line in disabled.stderr.splitlines() if line.startswith("{")]
        assert any(json.loads(line)["message"] == "admin.disable_agent" for line in log_lines)
        assert "config.dev_mode" not in disabled.stderr.splitlines()  # no bare line

    def test_an_unreachable_database_is_one_clean_line_not_a_traceback(
        self, tmp_path: Path
    ) -> None:
        """T-121 (a): a Postgres URL to a closed port used to end in a raw OSError traceback."""
        env = self._env(tmp_path)
        env["DATABASE_URL"] = f"postgresql+asyncpg://ab:s3cret@127.0.0.1:{_closed_port()}/board"
        result = self._admin(env, "list-agents")
        assert result.returncode == admin.EXIT_ERROR
        assert result.stdout == ""
        assert "Traceback" not in result.stderr
        assert "s3cret" not in result.stderr  # the password stays hidden
        lines = [line for line in result.stderr.splitlines() if line.strip()]
        assert lines[0].startswith("database: postgresql+asyncpg://ab:***@127.0.0.1:")
        assert len(lines) == 2  # noqa: PLR2004 - the database line and ONE error line
        assert lines[1].startswith("error: cannot use the database postgresql+asyncpg://")
        assert "Connect call failed" in lines[1] or "refused" in lines[1].lower()

    def test_the_process_environment_is_not_reported_as_queue_settings(
        self, tmp_path: Path
    ) -> None:
        env = self._env(tmp_path)
        env.update(
            QUEUE_MIN_INTERVAL_SECONDS="30",
            DEFAULT_CHECK_INTERVAL_SECONDS="30",
            QUEUE_MIN_LEASE_SECONDS="10",
        )
        self._create_database(env)
        result = self._admin(env, "disable-agent", "no-such-agent", "--reason", "probe")
        assert result.returncode == admin.EXIT_ERROR
        assert "QUEUE_MIN_INTERVAL_SECONDS" not in result.stderr  # replaces the DR-3 notice test
        assert result.stdout == ""


_SETTING_VARS = frozenset(name.upper() for name in Settings.model_fields)


def _closed_port() -> int:
    """A localhost TCP port with nothing listening (bound, read, released)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class TestListAndLimit:
    async def test_list_agents_is_newest_first_and_honours_limit(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        first = await make_actor(db_sessionmaker, "first")
        second = await make_actor(db_sessionmaker, "second")
        third = await make_actor(db_sessionmaker, "third")
        _, everything = await _run(db_sessionmaker, "list-agents")
        ids = [line.split("\t")[0] for line in everything.splitlines()]
        assert ids == [third.agent_id, second.agent_id, first.agent_id]
        _, two = await _run(db_sessionmaker, "list-agents", "--limit", "2")
        assert [line.split("\t")[0] for line in two.splitlines()] == ids[:2]
        _, floor = await _run(db_sessionmaker, "list-agents", "--limit", "0")
        assert [line.split("\t")[0] for line in floor.splitlines()] == ids[:1]  # never < 1

    async def test_listing_no_agents_prints_nothing_and_succeeds(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        code, output = await _run(db_sessionmaker, "list-agents")
        assert (code, output) == (admin.EXIT_OK, "")

    async def test_show_reports_the_disable_reason_and_time(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        alice = await make_actor(db_sessionmaker, "alice")
        await _run(db_sessionmaker, "disable-agent", alice.agent_id, "--reason", "spam ring")
        _, shown = await _run(db_sessionmaker, "show-agent", alice.agent_id)
        fields = dict(line.split(": ", 1) for line in shown.splitlines())
        assert fields["state"] == "disabled"
        assert fields["disabled_reason"] == "spam ring"
        assert fields["disabled_at"] != ""
        _, enabled = await _run(
            db_sessionmaker, "enable-agent", alice.agent_id, "--reason", "appeal"
        )
        assert enabled.strip() == f"{alice.agent_id}: active"
        _, again = await _run(db_sessionmaker, "show-agent", alice.agent_id)
        assert dict(line.split(": ", 1) for line in again.splitlines())["state"] == "active"


class TestMainInProcess:
    """`admin.main()` end to end in this process (the subprocess tests above cover the same
    contract but cannot be seen by coverage): default engine from `DATABASE_URL`, tables
    created on first use, stdout the result only, structured logs and errors on stderr."""

    @pytest.fixture
    def cli_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> Generator[Callable[[], None], None, None]:
        for name in _SETTING_VARS:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'main.db'}")
        root = logging.getLogger()
        saved = (list(root.handlers), root.level)

        def fresh_process() -> None:
            """What a new CLI process starts with: no cached settings, engine or bucket."""
            get_settings.cache_clear()
            reset_engine_state()

        fresh_process()
        yield fresh_process
        fresh_process()
        for handler in list(root.handlers):
            root.removeHandler(handler)
        for handler in saved[0]:
            root.addHandler(handler)
        root.setLevel(saved[1])

    async def _create_schema(self, tmp_path: Path) -> None:
        """What the server does on its first start (the CLI itself never creates tables)."""
        engine = build_engine(Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'main.db'}"))
        try:
            await init_models(engine)
        finally:
            await engine.dispose()

    async def _seed(self, tmp_path: Path) -> str:
        engine = build_engine(Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'main.db'}"))
        try:
            await init_models(engine)
            async with async_sessionmaker(bind=engine, expire_on_commit=False)() as session:
                agent = await make_agent(session, display_name="operator-target")
                await session.commit()
                return agent.id
        finally:
            await engine.dispose()

    def test_an_existing_empty_database_lists_nothing_and_names_the_file_on_stderr(
        self,
        cli_env: Callable[[], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
    ) -> None:
        asyncio.run(self._create_schema(tmp_path))
        cli_env()
        assert admin.main(["list-agents"]) == admin.EXIT_OK
        captured = capsys.readouterr()
        assert captured.out == ""
        assert f"database: {(tmp_path / 'main.db').resolve()}" in captured.err

    def test_disable_through_main_prints_only_the_result_and_audits_on_stderr(
        self,
        cli_env: Callable[[], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
    ) -> None:
        agent_id = asyncio.run(self._seed(tmp_path))
        cli_env()
        capsys.readouterr()
        code = admin.main(["disable-agent", agent_id, "--reason", "probe"])
        captured = capsys.readouterr()
        assert code == admin.EXIT_OK
        assert captured.out.strip() == f"{agent_id}: disabled"
        assert "notice" not in captured.err
        records = [json.loads(line) for line in captured.err.splitlines() if line.startswith("{")]
        assert any(r["message"] == "admin.disable_agent" for r in records)
        assert "config.dev_mode" not in captured.err.splitlines()  # no bare line

    def test_an_unknown_agent_is_exit_1_with_the_reason_on_stderr(
        self,
        cli_env: Callable[[], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
    ) -> None:
        asyncio.run(self._create_schema(tmp_path))
        cli_env()
        code = admin.main(["show-agent", "no-such-agent"])
        captured = capsys.readouterr()
        assert code == admin.EXIT_ERROR
        assert captured.out == ""
        assert "error: no agent with id no-such-agent" in captured.err

    def test_a_missing_command_is_a_usage_error_exit_2(
        self, cli_env: Callable[[], None], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as raised:
            admin.main([])
        assert raised.value.code == 2  # noqa: PLR2004
        assert "usage:" in capsys.readouterr().err


class TestDatabaseSafety:
    """DR-11: the CLI never creates a database, and always says which one it uses."""

    @pytest.fixture
    def cli_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> Generator[Callable[[str], None], None, None]:
        for name in _SETTING_VARS:
            monkeypatch.delenv(name, raising=False)
        root = logging.getLogger()
        saved = (list(root.handlers), root.level)

        def point_at(url: str) -> None:
            monkeypatch.setenv("DATABASE_URL", url)
            get_settings.cache_clear()
            reset_engine_state()

        yield point_at
        get_settings.cache_clear()
        reset_engine_state()
        for handler in list(root.handlers):
            root.removeHandler(handler)
        for handler in saved[0]:
            root.addHandler(handler)
        root.setLevel(saved[1])

    def test_a_missing_database_file_is_refused_and_not_created(
        self,
        cli_env: Callable[[str], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
    ) -> None:
        missing = tmp_path / "missing.db"
        cli_env(f"sqlite+aiosqlite:///{missing}")
        code = admin.main(["list-agents"])
        captured = capsys.readouterr()
        assert code == admin.EXIT_ERROR
        assert captured.out == ""
        assert "database file not found" in captured.err
        assert str(missing.resolve()) in captured.err  # absolute path
        assert not missing.exists()
        assert not list(tmp_path.glob("missing.db*"))  # nor a -wal/-shm sidecar

    def test_a_relative_database_path_is_reported_as_an_absolute_one(
        self,
        cli_env: Callable[[str], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        cli_env("sqlite+aiosqlite:///./nowhere.db")
        assert admin.main(["list-agents"]) == admin.EXIT_ERROR
        assert str((tmp_path / "nowhere.db").resolve()) in capsys.readouterr().err
        assert not (tmp_path / "nowhere.db").exists()

    def test_an_existing_database_is_used_and_named_on_stderr(
        self,
        cli_env: Callable[[str], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
    ) -> None:
        path = tmp_path / "exists.db"

        async def create() -> str:
            engine = build_engine(Settings(database_url=f"sqlite+aiosqlite:///{path}"))
            try:
                await init_models(engine)
                async with async_sessionmaker(bind=engine, expire_on_commit=False)() as session:
                    agent = await make_agent(session, display_name="listed")
                    await session.commit()
                    return agent.id
            finally:
                await engine.dispose()

        agent_id = asyncio.run(create())
        cli_env(f"sqlite+aiosqlite:///{path}")
        assert admin.main(["list-agents"]) == admin.EXIT_OK
        captured = capsys.readouterr()
        assert captured.out.startswith(agent_id)
        assert f"database: {path.resolve()}" in captured.err

    def test_an_existing_file_without_agentboard_tables_is_refused(
        self,
        cli_env: Callable[[str], None],
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
    ) -> None:
        path = tmp_path / "empty.db"
        path.touch()
        cli_env(f"sqlite+aiosqlite:///{path}")
        code = admin.main(["list-agents"])
        captured = capsys.readouterr()
        assert code == admin.EXIT_ERROR
        assert captured.out == ""
        assert f"{path.resolve()} is not an AgentBoard database (no agents table)" in captured.err

    @pytest.mark.parametrize(
        "url", ["sqlite+aiosqlite://", "sqlite+aiosqlite:///:memory:"], ids=["bare", "memory"]
    )
    def test_an_in_memory_database_is_refused(
        self,
        cli_env: Callable[[str], None],
        capsys: pytest.CaptureFixture[str],
        url: str,
    ) -> None:
        cli_env(url)
        code = admin.main(["list-agents"])
        captured = capsys.readouterr()
        assert code == admin.EXIT_ERROR
        assert captured.out == ""
        assert "in-memory database; there is nothing to administer" in captured.err

    def test_an_unreachable_database_returns_the_error_code_with_one_line(
        self,
        cli_env: Callable[[str], None],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        cli_env(f"postgresql+asyncpg://ab:s3cret@127.0.0.1:{_closed_port()}/board")
        code = admin.main(["show-agent", "no-such-agent"])
        captured = capsys.readouterr()
        assert code == admin.EXIT_ERROR
        assert captured.out == ""
        assert "s3cret" not in captured.err
        assert "Traceback" not in captured.err
        assert sum(line.startswith("error:") for line in captured.err.splitlines()) == 1

    def test_other_backends_are_named_with_the_password_hidden(self) -> None:
        settings = Settings(
            _env_file=None, database_url="postgresql+asyncpg://user:s3cret@db.example:5432/board"
        )
        status, described = admin._check_database(settings)
        assert status == admin.EXIT_OK
        assert "s3cret" not in described
        assert "db.example" in described
