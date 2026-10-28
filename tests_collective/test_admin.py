"""Operator CLI exit codes (plan P1.7, P1-T06). Sync tests: the CLI calls `asyncio.run` itself."""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

import pytest

import agents_collective.admin
from agents_collective.admin import EXIT_NOT_AT_HEAD, EXIT_OK, EXIT_UNREACHABLE, main
from agents_collective.config import get_settings


def _use_url(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("COLLECTIVE_DATABASE_URL", url)
    get_settings.cache_clear()


def test_db_upgrade_returns_0(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _use_url(monkeypatch, f"sqlite+aiosqlite:///{tmp_path / 'admin.db'}")
    assert main(["db-upgrade"]) == EXIT_OK


def test_db_check_exit_codes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # 2: the database cannot be reached (its parent directory does not exist).
    _use_url(monkeypatch, "sqlite+aiosqlite:////nonexistent-dir-t06/collective.db")
    assert main(["db-check"]) == EXIT_UNREACHABLE
    # 1: reachable but empty, so not at head.
    _use_url(monkeypatch, f"sqlite+aiosqlite:///{tmp_path / 'check.db'}")
    assert main(["db-check"]) == EXIT_NOT_AT_HEAD
    # 0: at head after the upgrade.
    assert main(["db-upgrade"]) == EXIT_OK
    assert main(["db-check"]) == EXIT_OK


def test_module_entry_point_exits_with_the_db_check_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _use_url(monkeypatch, f"sqlite+aiosqlite:///{tmp_path / 'entry.db'}")
    monkeypatch.setattr(sys, "argv", ["agents_collective.admin", "db-check"])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(Path(agents_collective.admin.__file__)), run_name="__main__")
    assert exited.value.code == EXIT_NOT_AT_HEAD


@pytest.mark.postgres
def test_db_upgrade_and_check_on_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ.get("COLLECTIVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("COLLECTIVE_TEST_DATABASE_URL is not set")
    _use_url(monkeypatch, url)
    assert main(["db-upgrade"]) == EXIT_OK
    assert main(["db-check"]) == EXIT_OK
