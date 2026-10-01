"""T-133: the session-wide guard in `tests/conftest.py` (no test may open a repo-root `*.db`).

The guard's failure path is deliberately NOT exercised here (it would fail this run, by design);
it was proven with a deliberately bad test run in a scratch copy of the repo (see
agent-logs/fixer-14.md).
These tests pin the pieces that must not silently stop working.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tests.conftest import _REPO_ROOT, _sqlite_target


def test_the_guard_is_installed_for_the_whole_session() -> None:
    assert sqlite3.connect.__name__ == "guarded_connect"


def test_target_resolution_matches_what_sqlite_would_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_REPO_ROOT)
    assert _sqlite_target("agentboard.db") == _REPO_ROOT / "agentboard.db"
    assert _sqlite_target(_REPO_ROOT / "agentboard.db") == _REPO_ROOT / "agentboard.db"
    assert (
        _sqlite_target(f"file:{_REPO_ROOT}/agentboard.db?mode=ro") == _REPO_ROOT / "agentboard.db"
    )
    assert _sqlite_target(":memory:") is None
    assert _sqlite_target("") is None
    assert _sqlite_target(None) is None


def test_temp_and_memory_databases_are_unaffected(tmp_path: Path) -> None:
    with sqlite3.connect(":memory:") as memory:
        memory.execute("CREATE TABLE t (x)")
    path = tmp_path / "agentboard.db"  # same file NAME as the live one, but not in the repo root
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE t (x)")
    connection.close()
    assert path.exists()
