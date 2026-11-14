from __future__ import annotations

import json
import runpy
import subprocess
import sys
import time
from pathlib import Path

import pytest

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "collective_host_probe"
PLUGIN = FIXTURE / "desktop-rewake"
PROBE = PLUGIN / "rewake.py"
STATE = ".collective-desktop-rewake-probe"
MARKER = b"COLLECTIVE_DESKTOP_ASYNC_REWAKE_PROBE\n"


def command(timeout=0.2):
    return [
        sys.executable,
        "-c",
        "import runpy,sys; sys.exit(runpy.run_path(sys.argv[1])['main'](float(sys.argv[2])))",
        str(PROBE),
        str(timeout),
    ]


def payload(cwd):
    return json.dumps({"cwd": str(cwd)}).encode()


def assert_silent(data):
    result = subprocess.run(  # noqa: S603
        command(), input=data, capture_output=True, timeout=3, check=True
    )
    assert result.stdout == result.stderr == b""


@pytest.fixture
def state(tmp_path):
    directory = tmp_path / STATE
    directory.mkdir()
    (directory / "opt-in").touch()
    return directory


def test_fixture_wiring():
    manifest = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
    market = json.loads((FIXTURE / ".claude-plugin/marketplace.json").read_text())
    assert len(market["plugins"]) == 1
    assert market["plugins"][0]["name"] == manifest["name"]
    assert (FIXTURE / market["plugins"][0]["source"]).resolve() == PLUGIN
    hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
    (startup,) = hooks["SessionStart"]
    assert startup["matcher"] == "startup"
    (hook,) = startup["hooks"]
    assert hook["type"] == "command"
    assert hook["command"] == 'python3 "${CLAUDE_PLUGIN_ROOT}/rewake.py"'
    assert hook["asyncRewake"] is True
    assert hook["timeout"] > runpy.run_path(str(PROBE))["TIMEOUT"]


def test_invalid_input(tmp_path):
    for data in (b"{", b" " * 65_537, payload("."), payload(tmp_path / "missing")):
        assert_silent(data)


def test_open_stdin_is_bounded():
    with subprocess.Popen(  # noqa: S603
        command(), stdin=subprocess.PIPE
    ) as process:
        assert process.wait(timeout=3) == 0


@pytest.mark.parametrize("kind", ["missing", "symlink", "directory", "nonempty"])
def test_invalid_opt_in(state, kind):
    opt_in = state / "opt-in"
    opt_in.unlink()
    if kind == "symlink":
        target = state / "empty"
        target.touch()
        opt_in.symlink_to(target)
    elif kind == "directory":
        opt_in.mkdir()
    elif kind == "nonempty":
        opt_in.write_text("disabled")
    assert_silent(payload(state.parent))
    assert not (state / "ready").exists()


def test_symlink_state(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "opt-in").touch()
    (tmp_path / STATE).symlink_to(target)
    assert_silent(payload(tmp_path))
    assert not (target / "ready").exists()


@pytest.mark.parametrize("name", ["trigger", "ready"])
def test_preexisting_entry_is_preserved(state, name):
    existing = state / name
    existing.touch()
    inode = existing.stat().st_ino
    assert_silent(payload(state.parent))
    assert existing.stat().st_ino == inode
    assert sorted(path.name for path in state.iterdir()) == sorted(["opt-in", name])


def wait_for_ready(ready, process):
    deadline = time.monotonic() + 2
    while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert ready.is_file()


@pytest.mark.parametrize("kind", ["none", "empty", "symlink", "directory", "nonempty"])
def test_running_probe(state, kind):
    trigger = state / "trigger"
    ready = state / "ready"
    with subprocess.Popen(  # noqa: S603
        command(1), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as process:
        process.stdin.write(payload(state.parent))
        process.stdin.close()
        process.stdin = None
        wait_for_ready(ready, process)
        if kind == "empty":
            trigger.touch()
        elif kind == "symlink":
            trigger.symlink_to(state / "opt-in")
        elif kind == "directory":
            trigger.mkdir()
        elif kind == "nonempty":
            trigger.write_text("keep")
        stdout, stderr = process.communicate(timeout=3)
        assert stdout == b""
        assert stderr == (MARKER if kind == "empty" else b"")
        assert process.returncode == (2 if kind == "empty" else 0)
        assert not ready.exists()
        assert trigger.exists() == (kind not in {"none", "empty"})
