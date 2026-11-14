"""Exercise the private app-server protocol without a hosted call."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from examples.collective_host_probe.codex_wake import MARKER, ProbeError, run_probe

EXPECTED_TURNS = 2

FAKE = r"""
import json, sys

def receive(method):
    request = json.loads(sys.stdin.readline())
    assert request["method"] == method
    return request

def send(**message):
    print(json.dumps(message), flush=True)

mode, root, marker = sys.argv[1:]
request = receive("initialize")
if mode == "exit":
    sys.exit(0)
if mode == "invalid":
    print("{", flush=True)
    sys.exit(0)
if mode == "oversize":
    print(" " * (256 * 1024 + 1), flush=True)
    sys.exit(0)
send(id=request["id"], result={})
receive("initialized")
request = receive("thread/start")
assert request["params"] == {
    "approvalPolicy": "never", "cwd": root, "ephemeral": True, "sandbox": "read-only",
    "developerInstructions": "Echo the synthetic probe tool result verbatim. Do not call tools.",
}
send(id=request["id"], result={
    "approvalPolicy": "on-request" if mode == "policy" else "never",
    "cwd": root,
    "sandbox": {"type": "readOnly", "networkAccess": False},
    "thread": {"id": "owned", "ephemeral": True},
})
if mode == "stop":
    assert sys.stdin.readline() == ""
    sys.exit(0)
for index in range(2):
    request = receive("turn/start")
    assert request["params"] == {
        "threadId": "owned", "input": [], "turnTrigger": "collective_synthetic_probe",
        "toolOutput": {
            "name": "collective_probe", "namespace": None, "output": marker, "retain": False
        },
    }
    turn = {"id": str(index)}
    send(method="turn/started", params={"threadId": "owned", "turn": turn})
    send(id=request["id"], result={"turn": turn})
    send(method="turn/completed", params={
        "threadId": "other", "turn": {"id": str(index), "status": "completed"}
    })
    sys.stdout.flush()
    import select
    assert not select.select([sys.stdin], [], [], 0.2)[0], "wake was dispatched while busy"
    send(method="item/completed", params={
        "threadId": "owned", "turnId": str(index), "item": {"type": "agentMessage", "text": marker}
    })
    send(method="turn/completed", params={
        "threadId": "owned", "turn": {"id": str(index), "status": "completed"}
    })
"""


def fake_server(root: Path, mode: str):
    return subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", FAKE, mode, str(root), MARKER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )


def test_queues_second_wake_until_matching_completion(tmp_path):
    reports = []
    trigger = tmp_path / "trigger"

    def report(message):
        reports.append(message)
        if message.startswith("Ready"):
            threading.Timer(0.05, trigger.touch).start()
        elif message == "Turn request accepted" and reports.count(message) == 1:
            trigger.touch()

    with fake_server(tmp_path, "turns") as child:
        try:
            run_probe(child, tmp_path, deadline=time.monotonic() + 4, report=report)
            assert child.wait(timeout=1) == 0
        finally:
            if child.poll() is None:
                child.kill()
    assert reports.count("Turn started") == EXPECTED_TURNS
    assert reports.count("Turn completed") == EXPECTED_TURNS
    assert reports.count("Model response contains the synthetic marker") == EXPECTED_TURNS
    assert not trigger.exists()


@pytest.mark.parametrize(
    ("mode", "message"),
    [
        ("policy", "requested thread policy"),
        ("exit", "exited"),
        ("invalid", "Invalid app-server frame"),
        ("oversize", "exceeds size limit"),
    ],
)
def test_rejects_invalid_server_behavior(tmp_path, mode, message):
    with fake_server(tmp_path, mode) as child:
        try:
            with pytest.raises(ProbeError, match=message):
                run_probe(child, tmp_path, deadline=time.monotonic() + 3)
        finally:
            if child.poll() is None:
                child.kill()


def test_stop_prevents_dispatch(tmp_path):
    def report(message):
        if message.startswith("Ready"):
            (tmp_path / "trigger").touch()
            (tmp_path / "stop").touch()

    with fake_server(tmp_path, "stop") as child:
        try:
            run_probe(child, tmp_path, deadline=time.monotonic() + 3, report=report)
            child.stdin.close()
            assert child.wait(timeout=1) == 0
        finally:
            if child.poll() is None:
                child.kill()
