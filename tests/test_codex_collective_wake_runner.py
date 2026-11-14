"""Test packaged Codex wake dispatch without live credentials or model calls."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/codex/scripts"
REF = "a" * 98 + "=="


@pytest.fixture
def wake(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("collective_codex_wake", SCRIPTS / "wake.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_checkpoint_precedes_dispatch_and_is_retained_on_error(wake, tmp_path):
    fence = str(uuid4())
    calls = []

    class Client:
        def request(self, method, params):
            calls.append(method)
            if method == "AcquireListener":
                return {
                    "fence": fence,
                    "expiresAt": (datetime.now(UTC) + timedelta(seconds=30)).isoformat(),
                }
            assert params["fence"] == fence
            return {"available": True, "reference": REF, "task": {"secret": "peer text"}}

    class Host:
        def wake(self, reference, _report):
            assert reference == REF
            assert state["pending"] == []
            assert '"pending": []' in path.read_text()
            assert "peer text" not in path.read_text()
            raise wake.Refused("ambiguous")

    path = tmp_path / "state.json"
    state = {
        "tenant": f"{uuid4()}/{uuid4()}",
        "cursor": "cursor",
        "pending": [{"sequence": "1", "kind": "submitted", "version": 1}],
    }
    with pytest.raises(wake.Refused, match="ambiguous"):
        wake.run_wake(Client(), path, state, Host(), lambda: False, print)
    assert calls == ["AcquireListener", "FetchDelivery", "ReleaseListener"]


def test_private_app_server_two_matching_turns(wake, tmp_path):
    script = r"""
import json, sys
def receive(method):
    msg = json.loads(input())
    assert msg["method"] == method
    return msg
def send(**message):
    print(json.dumps(message), flush=True)
root, reference = sys.argv[1:]
send(id=receive("initialize")["id"], result={})
receive("initialized")
send(id=receive("thread/start")["id"], result={
    "approvalPolicy": "never", "cwd": root,
    "sandbox": {"type": "readOnly", "networkAccess": False},
    "thread": {"id": "owned", "ephemeral": True},
})
for index in range(2):
    req = receive("turn/start")
    assert req["params"]["input"] == []
    assert req["params"]["toolOutput"]["output"] == "AGENTS_COLLECTIVE_EVENT reference=" + reference
    turn = {"id": str(index)}
    send(method="turn/started", params={"threadId":"owned","turn":turn})
    send(id=req["id"], result={"turn":turn})
    send(method="turn/completed", params={"threadId":"owned","turn":{**turn,"status":"completed"}})
"""
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", script, str(tmp_path), REF],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            reports = []
            host = wake.AppServer(child, lambda: False)
            host.start(tmp_path)
            host.wake(REF, reports.append)
            host.wake(REF, reports.append)
            assert child.wait(timeout=1) == 0
            assert reports == ["Turn request accepted", "Turn started and completed"] * 2
        finally:
            if child.poll() is None:
                child.kill()


def test_stopped_server_read_exits(wake):
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", "pass"], stdout=subprocess.PIPE
    ) as child:
        host = wake.AppServer(child, lambda: True)
        with pytest.raises(wake.Refused, match="stopped"):
            host.receive(time.monotonic() + 1)


@pytest.mark.parametrize("outcome", ["success", "timeout", "nonzero", "stopped"])
def test_native_queue_submits_fixed_notice(wake, monkeypatch, outcome):
    thread = str(uuid4())
    workspace = str(uuid4())
    agent = str(uuid4())
    host = wake.NativeQueue(
        Path("/fake/codex"), thread, f"{workspace}/{agent}", lambda: outcome == "stopped"
    )
    calls = []
    reports = []
    monkeypatch.setenv("OPENAI_API_KEY", "do-not-forward")

    def run(argv, **kwargs):
        calls.append(argv)
        assert argv == [
            "/fake/codex",
            "queue",
            "--thread",
            thread,
            "--message",
            wake.NATIVE_WAKE_NOTICE.format(workspace=workspace, reference=REF),
        ]
        assert argv[-1].splitlines()[0] == (
            f"AGENTS_COLLECTIVE_EVENT workspace={workspace} reference={REF}"
        )
        assert agent not in argv[-1]
        assert "OPENAI_API_KEY" not in kwargs["env"]
        assert kwargs["timeout"] == wake.NATIVE_QUEUE_TIMEOUT
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(argv, 3)
        return subprocess.CompletedProcess(argv, int(outcome == "nonzero"))

    monkeypatch.setattr(wake.subprocess, "run", run)
    if outcome in {"timeout", "nonzero"}:
        with pytest.raises(wake.Refused, match="will not be retried"):
            host.wake(REF, reports.append)
    else:
        host.wake(REF, reports.append)
    assert len(calls) == int(outcome != "stopped")
    assert reports == (["Queue command accepted"] if outcome == "success" else [])


def test_wake_state_rejects_changed_mode_and_target(wake, tmp_path):
    directory = tmp_path / "state"
    tenant = f"{uuid4()}/{uuid4()}"
    thread = str(uuid4())
    with wake.open_wake_state(directory, tenant, thread):
        pass
    with wake.open_wake_state(directory, tenant, thread):
        pass
    for target in (None, str(uuid4())):
        with (
            pytest.raises(wake.Refused, match="another wake mode or chat"),
            wake.open_wake_state(directory, tenant, target),
        ):
            pytest.fail("mismatched binding was accepted")
