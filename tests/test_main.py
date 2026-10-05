"""Process entry-point tests (DESIGN_ADDENDUM §7.2; FX-2): the uvicorn launch configuration
(SEC-3), the loopback default and the "app is built exactly once" guarantee (CR-20).
"""

from __future__ import annotations

import importlib
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from agentboard import main as main_module
from agentboard.config import Settings
from agentboard.main import APP_FACTORY, build_uvicorn_config
from tests.old_schema import create_old_database

_DEFAULT_PORT = 8000
_DEFAULT_LIMIT_CONCURRENCY = 200
_DEFAULT_KEEP_ALIVE = 5


class TestUvicornConfig:
    def test_uvicorn_config_disables_proxy_headers(
        self, settings_factory: Callable[..., Settings]
    ) -> None:
        """SEC-3: uvicorn's own proxy-header handling would rewrite `request.client` from a
        spoofable `X-Forwarded-For` before the app's per-IP limits run."""
        config = build_uvicorn_config(settings_factory())
        assert isinstance(config, uvicorn.Config)
        assert config.proxy_headers is False

    def test_launch_shape(self, settings_factory: Callable[..., Settings]) -> None:
        config = build_uvicorn_config(settings_factory())
        assert config.app == APP_FACTORY == "agentboard.app:create_app"
        assert config.factory is True
        assert config.workers == 1
        assert config.host == "127.0.0.1"
        assert config.port == _DEFAULT_PORT
        assert config.limit_concurrency == _DEFAULT_LIMIT_CONCURRENCY
        assert config.timeout_keep_alive == _DEFAULT_KEEP_ALIVE
        assert config.date_header is True  # the console estimates clock skew from `Date`
        assert config.server_header is False

    def test_settings_drive_the_config(self, settings_factory: Callable[..., Settings]) -> None:
        settings = settings_factory(
            host="0.0.0.0",  # noqa: S104  # asserting an explicit operator choice is honoured
            port=9123,
            uvicorn_limit_concurrency=17,
            uvicorn_timeout_keep_alive=3,
            log_level="WARNING",
        )
        config = build_uvicorn_config(settings)
        assert config.host == "0.0.0.0"  # noqa: S104
        assert config.port == 9123  # noqa: PLR2004
        assert config.limit_concurrency == 17  # noqa: PLR2004
        assert config.timeout_keep_alive == 3  # noqa: PLR2004
        assert config.log_level == "warning"
        assert config.proxy_headers is False  # never configurable: TRUSTED_PROXY_CIDRS rules

    def test_forwarded_allow_ips_cannot_reenable_proxy_trust(
        self, settings_factory: Callable[..., Settings], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`FORWARDED_ALLOW_IPS=*` (common in Docker) only matters when proxy headers are on."""
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
        assert build_uvicorn_config(settings_factory()).proxy_headers is False


@pytest.fixture
def build_counter(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[FastAPI]]:
    """Count (and record) every `create_app()` call made through `agentboard.app`."""
    import agentboard.app as app_module

    built: list[FastAPI] = []
    real = app_module.create_app

    def counting() -> FastAPI:
        app = real()
        built.append(app)
        return app

    monkeypatch.setattr(app_module, "create_app", counting)
    yield built
    main_module._build_app.cache_clear()


class TestSingleAppBuild:
    def test_default_host_loopback_and_single_app_build(
        self,
        settings_factory: Callable[..., Settings],
        build_counter: list[FastAPI],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """CR-20: `python -m agentboard.main` used to import the module (`app =
        create_app()`), then uvicorn imported it again by string: two app builds, and the
        bind address was hard-coded to 0.0.0.0."""
        assert settings_factory().host == "127.0.0.1"
        reloaded = importlib.reload(main_module)
        assert build_counter == []  # importing the entry point builds nothing

        started: list[uvicorn.Config] = []

        def fake_run(self: uvicorn.Server, sockets: Any = None) -> None:
            started.append(self.config)
            self.started = True  # as after a successful startup

        monkeypatch.setattr(uvicorn.Server, "run", fake_run)
        reloaded.main()
        assert len(started) == 1
        assert started[0].factory is True
        assert started[0].host == "127.0.0.1"
        assert build_counter == []  # `main()` only describes the launch; uvicorn builds once

        first = reloaded.app  # the `uvicorn agentboard.main:app` compatibility path
        second = reloaded.app
        assert first is second
        assert isinstance(first, FastAPI)
        assert len(build_counter) == 1

    def test_unknown_attribute_is_an_attribute_error(self) -> None:
        with pytest.raises(AttributeError):
            _ = main_module.definitely_not_there

    def test_module_level_app_is_not_built_at_import_in_a_fresh_interpreter(self) -> None:
        code = (
            "import sys, agentboard.main;"
            "sys.exit(0 if 'agentboard.wiring' not in sys.modules else 1)"
        )
        result = subprocess.run(  # noqa: S603  # fixed argv, no shell, no user input
            [sys.executable, "-c", code],
            capture_output=True,
            check=False,
            timeout=60,
            env=_clean_env(),
        )
        assert result.returncode == 0, result.stderr.decode()


def _clean_env(**extra: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.upper() not in _AGENTBOARD_VARS}
    env.update(extra)
    return env


#: (the per-session mail outbox directory is kept so a spawned server never writes `./mail-outbox`)
_AGENTBOARD_VARS = frozenset(name.upper() for name in Settings.model_fields) - {"MAIL_OUTBOX_DIR"}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class TestPythonDashM:
    """`python -m agentboard.main` as a real child process (own PID, terminated by PID)."""

    def _run(self, tmp_path: Path, **env: str) -> tuple[subprocess.Popen[bytes], int]:
        port = _free_port()
        process = subprocess.Popen(  # noqa: S603  # fixed argv, no shell
            [sys.executable, "-m", "agentboard.main"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=_clean_env(
                PORT=str(port),
                DATABASE_URL=f"sqlite+aiosqlite:///{tmp_path / 'm.db'}",
                LOG_LEVEL="INFO",
                **env,
            ),
        )
        return process, port

    def _wait_ready(self, process: subprocess.Popen[bytes], port: int) -> httpx.Response:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if process.poll() is not None:
                output = process.stdout.read().decode() if process.stdout else ""
                pytest.fail(f"server exited early: {output}")
            try:
                return httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1)
            except httpx.TransportError:
                time.sleep(0.1)
        process.terminate()
        pytest.fail("server did not become ready")

    def test_builds_the_app_exactly_once_and_binds_loopback(self, tmp_path: Path) -> None:
        process, port = self._run(tmp_path)
        try:
            response = self._wait_ready(process, port)
            assert response.status_code == httpx.codes.OK
            # `Date` stays on, `Server` is gone, security headers are present.
            assert "date" in response.headers
            assert "server" not in response.headers
            assert response.headers["x-content-type-options"] == "nosniff"
        finally:
            process.terminate()
            output = process.communicate(timeout=20)[0].decode()
        assert output.count("wiring.mcp_mounted") == 1, output  # built once, not twice
        assert f"http://127.0.0.1:{port}" in output  # bound to loopback only

    def test_spoofed_xff_does_not_bypass_the_signup_limit_via_python_dash_m(
        self, tmp_path: Path
    ) -> None:
        """The launch path operators actually use, end to end (SEC-3, `t8_rate.py`): the per-IP
        sign-up bucket (the only open write besides login) ignores a spoofed X-Forwarded-For."""
        process, port = self._run(tmp_path, RATE_LIMIT_SIGNUP_PER_HOUR="2")
        try:
            self._wait_ready(process, port)
            statuses = [
                httpx.post(
                    f"http://127.0.0.1:{port}/v1/auth/signup",
                    json={
                        "email": f"bot-{index}@example.test",
                        "password": "correct horse battery staple",
                    },
                    headers={"X-Forwarded-For": f"203.0.113.{index + 1}"},
                    timeout=10,
                ).status_code
                for index in range(5)
            ]
        finally:
            process.terminate()
            process.communicate(timeout=20)
        assert statuses == [201, 201, 429, 429, 429]


class TestCommandLine:
    """`python -m agentboard.main --help` must not start the server (it used to ignore argv)."""

    @pytest.fixture
    def started(self, monkeypatch: pytest.MonkeyPatch) -> list[uvicorn.Config]:
        runs: list[uvicorn.Config] = []

        def fake_run(self: uvicorn.Server, sockets: Any = None) -> None:
            runs.append(self.config)
            self.started = True  # as after a successful startup (T-130: failure exits 3)

        monkeypatch.setattr(uvicorn.Server, "run", fake_run)
        return runs

    @pytest.mark.parametrize("flag", ["--help", "-h"])
    def test_help_exits_zero_without_starting_or_building(
        self,
        flag: str,
        started: list[uvicorn.Config],
        build_counter: list[FastAPI],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as exit_info:
            main_module.main([flag])
        assert exit_info.value.code == 0
        assert started == []  # uvicorn was never asked to run
        assert build_counter == []  # and the app was never built
        out = capsys.readouterr().out
        assert "usage: python -m agentboard.main" in out
        for name in ("HOST", "PORT", "DATABASE_URL", ".env.example", "README.md"):
            assert name in out

    def test_unknown_arguments_are_a_usage_error(
        self, started: list[uvicorn.Config], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exit_info:
            main_module.main(["--bogus"])
        assert exit_info.value.code == 2  # noqa: PLR2004
        assert started == []
        assert "unrecognized arguments: --bogus" in capsys.readouterr().err

    def test_no_arguments_still_starts_the_server(self, started: list[uvicorn.Config]) -> None:
        main_module.main()
        main_module.main([])
        assert len(started) == 2  # noqa: PLR2004

    def test_a_failed_startup_exits_with_code_3(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """uvicorn returns normally after "Application startup failed"; the process must still
        signal it (a refused start on schema drift is not a success to a supervisor)."""
        monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: None)
        with pytest.raises(SystemExit) as exit_info:
            main_module.main([])
        assert exit_info.value.code == main_module.STARTUP_FAILURE_EXIT_CODE == 3  # noqa: PLR2004

    def test_dash_m_refuses_a_stale_database_with_exit_3_and_the_remedy(
        self, tmp_path: Path
    ) -> None:
        """End to end in a child process: the v1.0 database makes the server exit 3 and print
        every difference plus the remedy (T-130); nothing listens."""
        database = create_old_database(tmp_path / "old.db", agents=1)
        port = _free_port()
        result = subprocess.run(  # noqa: S603  # fixed argv, no shell
            [sys.executable, "-m", "agentboard.main"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            env=_clean_env(PORT=str(port), DATABASE_URL=f"sqlite+aiosqlite:///{database}"),
        )
        assert result.returncode == 3  # noqa: PLR2004
        assert "AgentBoard refuses to start" in result.stderr
        assert "agents.disabled_at" in result.stderr
        assert "python -m agentboard.admin db-reset-dev" in result.stderr
        with pytest.raises(httpx.TransportError):
            httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1)

    def test_dash_m_help_in_a_fresh_interpreter_exits_zero_and_binds_nothing(self) -> None:
        port = _free_port()
        result = subprocess.run(  # noqa: S603  # fixed argv, no shell
            [sys.executable, "-m", "agentboard.main", "--help"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env=_clean_env(PORT=str(port)),
        )
        assert result.returncode == 0, result.stderr
        assert "usage: python -m agentboard.main" in result.stdout
        with socket.socket() as sock:  # nothing is listening: the port is still free to bind
            sock.bind(("127.0.0.1", port))
