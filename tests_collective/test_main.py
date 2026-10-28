"""Process entry point (plan P1.9, P1-T09): uvicorn configuration and the stubbed server run."""

from __future__ import annotations

import runpy
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import uvicorn

import agents_collective.main
from agents_collective.config import CollectiveSettings
from agents_collective.main import APP_FACTORY, build_uvicorn_config, main

_DEFAULT_PORT = 8000
_CHOSEN_PORT = 8123


def test_uvicorn_config_values(collective_settings: Callable[..., CollectiveSettings]) -> None:
    config = build_uvicorn_config(collective_settings())
    assert config.app == APP_FACTORY
    assert config.factory is True
    assert config.proxy_headers is False
    assert config.workers == 1
    assert config.host == "127.0.0.1"
    assert config.port == _DEFAULT_PORT


def _record_runs(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    ports: list[int] = []

    def fake_run(self: uvicorn.Server) -> None:
        ports.append(self.config.port)

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    return ports


def test_main_runs_server(
    monkeypatch: pytest.MonkeyPatch, collective_settings: Callable[..., CollectiveSettings]
) -> None:
    collective_settings()  # clears ambient COLLECTIVE_* variables
    ports = _record_runs(monkeypatch)
    main([])
    assert ports == [_DEFAULT_PORT]


def test_main_port_flag(
    monkeypatch: pytest.MonkeyPatch, collective_settings: Callable[..., CollectiveSettings]
) -> None:
    collective_settings()
    ports = _record_runs(monkeypatch)
    main(["--port", str(_CHOSEN_PORT)])
    assert ports == [_CHOSEN_PORT]


def test_module_entry_point_passes_argv_to_main(
    monkeypatch: pytest.MonkeyPatch, collective_settings: Callable[..., CollectiveSettings]
) -> None:
    collective_settings()
    ports = _record_runs(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["agents_collective.main", "--port", "8124"])
    runpy.run_path(str(Path(agents_collective.main.__file__)), run_name="__main__")
    assert ports == [8124]
