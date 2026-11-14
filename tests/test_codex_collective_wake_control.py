"""Exercise managed Codex wake lifecycle with a fake delivery loop."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest

THREAD = "01a1d801-1c19-74d0-b001-69c1b884f179"
TENANT = f"{THREAD}/{THREAD}"


@pytest.fixture
def controller(monkeypatch):
    scripts = Path(__file__).resolve().parents[1] / "plugins/codex/scripts"
    monkeypatch.syspath_prepend(str(scripts))
    return importlib.import_module("wake_control")


@pytest.mark.parametrize(
    ("action", "host_thread", "target", "error"),
    [
        ("start", THREAD, None, None),
        ("status", None, THREAD, None),
        ("stop", THREAD, THREAD, None),
        ("start", None, None, "unavailable or invalid"),
        ("start", "not-a-uuid", None, "unavailable or invalid"),
        ("start", THREAD, "00000000-0000-0000-0000-000000000000", "does not match"),
        ("_worker", THREAD, None, "Use the exact chat UUID"),
    ],
)
def test_chat_target_resolution(
    controller, monkeypatch, tmp_path, capsys, action, host_thread, target, error
):
    (tmp_path / ".codex").mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    if host_thread is None:
        monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    else:
        monkeypatch.setenv("CODEX_THREAD_ID", host_thread)
    args = ["wake_control.py", action, "--tenant", TENANT]
    if target is not None:
        args.extend(["--thread", target])
    monkeypatch.setattr(sys, "argv", args)
    calls = []
    monkeypatch.setattr(
        controller,
        "control",
        lambda _, action, thread, tenant: calls.append((action, thread, tenant)),
    )

    if error:
        with pytest.raises(SystemExit, match="2"):
            controller.main()
        assert error in capsys.readouterr().err
        assert calls == []
        assert list((tmp_path / ".codex").iterdir()) == []
    else:
        controller.main()
        assert calls == [(action, THREAD, TENANT)]


def test_worker_ignores_previous_marker_and_publishes_readiness(controller, monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    key = home / ".codex/collective-listener.key"
    key.write_bytes(b"acl_12345678_" + b"a" * 43)
    key.chmod(0o600)
    monkeypatch.setenv("HOME", str(home))
    controller.save_state(tmp_path / "managed-stop.json", {"run": "a" * 32})

    def run(_client, _path, state, host, stopped, report):
        assert state["tenant"] == TENANT
        assert host.workspace == TENANT.split("/")[0]
        assert not stopped()
        report(host.ready_message)
        assert controller.read_record(tmp_path / "managed-status.json")["phase"] == "ready"
        controller.save_state(tmp_path / "managed-stop.json", {"run": "b" * 32})
        assert stopped()

    monkeypatch.setattr(controller, "run_wake", run)
    owner = tmp_path / "managed-owner.lock"
    with controller.lock(owner) as fd:
        controller.worker(tmp_path, THREAD, TENANT, "b" * 32, os.dup(fd))
    assert not controller.running(owner)
    assert controller.read_record(tmp_path / "managed-status.json")["phase"] == "stopped"


@pytest.mark.parametrize(
    ("phase", "expected"),
    [("ready", "Already listening."), ("starting", "Already starting.")],
)
def test_repeat_start_and_stop_generation(controller, monkeypatch, tmp_path, phase, expected):
    status = tmp_path / "managed-status.json"
    controller.save_state(
        status,
        {"run": "a" * 32, "phase": phase, "mode": "native", "thread": THREAD, "tenant": TENANT},
    )
    before = status.read_bytes()
    monkeypatch.setattr(controller, "WAIT", 0)
    with controller.lock(tmp_path / "managed-owner.lock"):
        assert controller.control(tmp_path, "start", THREAD, TENANT) == expected
        assert status.read_bytes() == before
        with pytest.raises(controller.Refused, match="does not match"):
            controller.control(tmp_path, "start", "different", TENANT)
        assert controller.control(tmp_path, "stop", THREAD, TENANT) == "Stop pending."
        assert controller.read_record(tmp_path / "managed-stop.json") == {"run": "a" * 32}
    assert controller.control(tmp_path, "status", THREAD, TENANT) == "Stopped."


def test_missing_credential_reports_failed_and_releases_owner(controller, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    owner = tmp_path / "managed-owner.lock"
    with controller.lock(owner) as fd:
        controller.worker(tmp_path, THREAD, TENANT, "b" * 32, os.dup(fd))
    assert controller.control(tmp_path, "status", THREAD, TENANT) == "Listener failed."
    assert not controller.running(owner)


def test_launcher_hands_off_ownership_and_reports_pending(controller, monkeypatch, tmp_path):
    inherited = []
    monkeypatch.setattr(controller, "WAIT", 0)

    class Child:
        def poll(self):
            return None

    def launch(_argv, **kwargs):
        assert kwargs["start_new_session"]
        assert "OPENAI_API_KEY" not in kwargs["env"]
        inherited.append(os.dup(kwargs["pass_fds"][0]))
        return Child()

    monkeypatch.setattr(controller.os, "access", lambda *_args: True)
    monkeypatch.setattr(controller.subprocess, "Popen", launch)
    try:
        assert "starting" in controller.control(tmp_path, "start", THREAD, TENANT)
        assert controller.running(tmp_path / "managed-owner.lock")
    finally:
        for fd in inherited:
            os.close(fd)
    assert controller.control(tmp_path, "status", THREAD, TENANT) == "Stopped."


def test_repeat_start_refuses_invalid_phase(controller, tmp_path):
    controller.save_state(
        tmp_path / "managed-status.json",
        {"run": "a" * 32, "phase": "failed", "mode": "native", "thread": THREAD, "tenant": TENANT},
    )
    with (
        controller.lock(tmp_path / "managed-owner.lock"),
        pytest.raises(controller.Refused, match="status is invalid"),
    ):
        controller.control(tmp_path, "start", THREAD, TENANT)
