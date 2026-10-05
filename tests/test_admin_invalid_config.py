"""T-139: an invalid `Settings` (for example `ENV=prod` without a pepper, enc key or allowed
hosts) makes every admin command print ONE clean `error: invalid configuration: ...` line and
exit 2: no pydantic traceback, no secret value. `db-reset-dev` under `ENV=prod` still says
it refuses production (it needs no other setting for that)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import BaseModel, ValidationError

from agentboard import admin
from agentboard.config import Settings, get_settings
from agentboard.db import reset_engine_state
from tests.mail_helpers import prod_mail_env

_SETTING_VARS = frozenset(name.upper() for name in Settings.model_fields)
_SECRET_PEPPER = "hunter2-short-pepper"  # noqa: S105  # too short for prod: an invalid value
_SECRET_ENC_KEY = "not-a-fernet-key-TOPSECRET"  # noqa: S105  # an invalid value
_PREFIX = "error: invalid configuration: "

_AGENT_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("list-agents",),
    ("show-agent", "some-agent-id"),
    ("disable-agent", "some-agent-id", "--reason", "x"),
    ("enable-agent", "some-agent-id", "--reason", "x"),
    ("rotate-user-key", "some-user-id"),
    ("list-users",),
    ("show-user", "someone@example.test"),
    ("disable-user", "some-user-id", "--reason", "x"),
    ("enable-user", "some-user-id", "--reason", "x"),
    ("set-password", "some-user-id", "--password-stdin"),
    ("create-user", "someone@example.test", "--no-password"),
    ("reencrypt-api-keys",),
    ("db-check",),
)


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() not in _SETTING_VARS}
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{tmp_path / 'never-created.db'}"
    env.update(extra)
    return env


def _admin(tmp_path: Path, env: dict[str, str], *argv: str) -> subprocess.CompletedProcess[str]:
    # cwd is the empty tmp dir so the repository's own `.env` is never read
    return subprocess.run(  # noqa: S603  # fixed argv, no shell
        [sys.executable, "-m", "agentboard.admin", *argv],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env=env,
        cwd=tmp_path,
    )


def _stderr_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [line for line in result.stderr.splitlines() if line.strip()]


def _assert_clean_config_error(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == admin.EXIT_USAGE, result.stderr
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert "ValidationError" not in result.stderr
    lines = _stderr_lines(result)
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith(_PREFIX)
    assert _SECRET_PEPPER not in result.stderr
    assert _SECRET_ENC_KEY not in result.stderr
    return lines[0]


class TestInvalidProdConfigIsACleanLine:
    @pytest.mark.parametrize("argv", _AGENT_COMMANDS, ids=lambda argv: argv[0])
    def test_every_command_prints_one_line_and_exits_2(
        self, tmp_path: Path, argv: tuple[str, ...]
    ) -> None:
        env = _env(tmp_path, ENV="prod", API_KEY_PEPPER=_SECRET_PEPPER, ALLOWED_HOSTS="*")
        line = _assert_clean_config_error(_admin(tmp_path, env, *argv))
        assert "API_KEY_PEPPER must be set to at least 32 characters" in line
        assert "WEBHOOK_SECRET_ENC_KEY must be set" in line
        assert "API_KEY_ENC_KEY must be set" in line
        assert "ALLOWED_HOSTS must not contain '*'" in line
        assert not (tmp_path / "never-created.db").exists()

    def test_an_invalid_fernet_key_is_named_without_its_value(self, tmp_path: Path) -> None:
        env = _env(
            tmp_path,
            ENV="prod",
            API_KEY_PEPPER="p" * 40,
            ALLOWED_HOSTS="board.example",
            WEBHOOK_SECRET_ENC_KEY=_SECRET_ENC_KEY,
        )
        line = _assert_clean_config_error(_admin(tmp_path, env, "list-agents"))
        assert "WEBHOOK_SECRET_ENC_KEY entry 1 is not a valid Fernet key" in line
        assert "API_KEY_PEPPER" not in line

    def test_a_field_level_error_names_the_setting_and_not_its_value(self, tmp_path: Path) -> None:
        env = _env(tmp_path, LOG_LEVEL="loudest")
        line = _assert_clean_config_error(_admin(tmp_path, env, "list-agents"))
        assert line.startswith(_PREFIX + "LOG_LEVEL: ")
        assert "loudest" not in line

    def test_a_bad_enum_value_is_not_echoed(self, tmp_path: Path) -> None:
        env = _env(tmp_path, SCHEMA_CHECK="maybe")
        line = _assert_clean_config_error(_admin(tmp_path, env, "db-check"))
        assert "SCHEMA_CHECK" in line
        assert "maybe" not in line

    def test_a_secret_setting_error_is_reduced_to_a_fixed_phrase(self) -> None:
        """Even a message that would carry a value never does for a secret setting."""

        class Probe(BaseModel):
            api_key_pepper: int
            schema_check: int

        with pytest.raises(ValidationError) as caught:
            Probe.model_validate({"api_key_pepper": "hunter2", "schema_check": "maybe"})
        assert admin._invalid_configuration_line(caught.value) == (
            _PREFIX
            + "API_KEY_PEPPER: is invalid; "
            + "SCHEMA_CHECK: Input should be a valid integer, unable to parse string as an integer"
        )

    def test_the_env_file_in_the_working_directory_is_read_too(self, tmp_path: Path) -> None:
        (tmp_path / ".env").write_text(
            f"ENV=prod\nAPI_KEY_PEPPER={_SECRET_PEPPER}\nALLOWED_HOSTS=*\n", encoding="utf-8"
        )
        line = _assert_clean_config_error(_admin(tmp_path, _env(tmp_path), "list-agents"))
        assert "API_KEY_PEPPER must be set" in line

    def test_a_usage_error_still_wins_over_the_configuration(self, tmp_path: Path) -> None:
        env = _env(tmp_path, ENV="prod")
        result = _admin(tmp_path, env, "no-such-command")
        assert result.returncode == admin.EXIT_USAGE
        assert "invalid choice" in result.stderr
        assert "Traceback" not in result.stderr


class TestDbResetDevStillRefusesProduction:
    def test_with_an_invalid_prod_config(self, tmp_path: Path) -> None:
        database = tmp_path / "never-created.db"
        database.write_bytes(b"precious")
        env = _env(tmp_path, ENV="prod", API_KEY_PEPPER=_SECRET_PEPPER, ALLOWED_HOSTS="*")
        result = _admin(tmp_path, env, "db-reset-dev", "--force")
        assert result.returncode == admin.EXIT_ERROR, result.stderr
        assert result.stdout == ""
        assert "Traceback" not in result.stderr
        assert _stderr_lines(result) == ["error: refusing to reset the database with ENV=prod"]
        assert database.read_bytes() == b"precious"  # nothing moved, nothing created
        assert [p.name for p in tmp_path.iterdir()] == ["never-created.db"]

    def test_the_prod_env_can_come_from_the_env_file(self, tmp_path: Path) -> None:
        (tmp_path / ".env").write_text("ENV=prod\n", encoding="utf-8")
        result = _admin(tmp_path, _env(tmp_path), "db-reset-dev")
        assert result.returncode == admin.EXIT_ERROR
        assert _stderr_lines(result) == ["error: refusing to reset the database with ENV=prod"]

    def test_with_a_valid_prod_config_it_is_the_same_refusal(self, tmp_path: Path) -> None:
        env = _env(
            tmp_path,
            ENV="prod",
            API_KEY_PEPPER="p" * 40,
            ALLOWED_HOSTS="board.example",
            WEBHOOK_SECRET_ENC_KEY=Fernet.generate_key().decode(),
            **prod_mail_env("board.example"),
        )
        result = _admin(tmp_path, env, "db-reset-dev")
        assert result.returncode == admin.EXIT_ERROR
        assert "error: refusing to reset the database with ENV=prod" in result.stderr

    def test_a_non_prod_invalid_config_is_the_config_error_not_a_refusal(
        self, tmp_path: Path
    ) -> None:
        env = _env(tmp_path, LOG_LEVEL="loudest")
        line = _assert_clean_config_error(_admin(tmp_path, env, "db-reset-dev"))
        assert "LOG_LEVEL" in line


class TestInProcess:
    """Same contract through `admin.main()` / `admin.run()` (visible to coverage)."""

    @pytest.fixture
    def prod_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> Generator[Callable[[], None], None, None]:
        for name in _SETTING_VARS:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.chdir(tmp_path)  # no `.env` here
        monkeypatch.setenv("ENV", "prod")
        monkeypatch.setenv("API_KEY_PEPPER", _SECRET_PEPPER)
        monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'x.db'}")
        get_settings.cache_clear()
        reset_engine_state()
        yield get_settings.cache_clear
        get_settings.cache_clear()
        reset_engine_state()

    def test_main_reports_one_line_and_returns_2(
        self, prod_env: Callable[[], None], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert admin.main(["list-agents"]) == admin.EXIT_USAGE
        captured = capsys.readouterr()
        assert captured.out == ""
        lines = [line for line in captured.err.splitlines() if line.strip()]
        assert len(lines) == 1
        assert lines[0].startswith(_PREFIX)
        assert _SECRET_PEPPER not in captured.err

    def test_main_db_reset_dev_refuses_production(
        self, prod_env: Callable[[], None], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert admin.main(["db-reset-dev"]) == admin.EXIT_ERROR
        assert capsys.readouterr().err.strip() == (
            "error: refusing to reset the database with ENV=prod"
        )

    async def test_run_without_settings_reports_the_same_line(
        self, prod_env: Callable[[], None], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert await admin.run(["db-check"]) == admin.EXIT_USAGE
        assert capsys.readouterr().err.startswith(_PREFIX)
