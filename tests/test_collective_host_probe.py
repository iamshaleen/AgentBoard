"""Exercise the synthetic host probes at its subprocess boundary."""

from __future__ import annotations

import json
import select
import signal
import subprocess
import sys
from pathlib import Path

import pytest

PRIVATE_DIRECTORY_MODE = 0o700
SCRIPT = Path(__file__).resolve().parents[1] / "examples/collective_host_probe/claude_channel.py"


@pytest.fixture
def probe():
    with subprocess.Popen(  # noqa: S603 -- fixed local Python script
        [sys.executable, str(SCRIPT)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    ) as process:
        try:
            assert select.select([process.stderr], [], [], 5)[0]
            path = process.stderr.readline().decode().strip()
            assert path.startswith("Trigger path: ")
            yield process, Path(path.removeprefix("Trigger path: "))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def send(process, **message):
    process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")


def receive(process):
    assert select.select([process.stdout], [], [], 5)[0]
    return json.loads(process.stdout.readline())


def assert_quiet(process):
    assert not select.select([process.stdout], [], [], 0.25)[0]


def initialize(process):
    send(process, id=1, method="initialize", params={"protocolVersion": "2025-11-25"})
    response = receive(process)
    assert response["jsonrpc"] == "2.0"
    assert response["id"] == 1
    assert response["result"]["protocolVersion"] == "2025-11-25"
    assert response["result"]["capabilities"] == {"experimental": {"claude/channel": {}}}


def test_explicit_trigger_after_initialization(probe):
    process, sentinel = probe
    assert sentinel.parent.stat().st_mode & 0o777 == PRIVATE_DIRECTORY_MODE
    assert_quiet(process)

    send(process, method="notifications/initialized")
    sentinel.touch()
    initialize(process)
    assert_quiet(process)
    assert sentinel.exists()

    send(process, method="notifications/initialized")
    for trigger_index in range(2):
        assert receive(process) == {
            "jsonrpc": "2.0",
            "method": "notifications/claude/channel",
            "params": {"content": "Synthetic Channels probe marker."},
        }
        assert not sentinel.exists()
        assert_quiet(process)
        if trigger_index == 0:
            sentinel.touch()

    process.stdin.close()
    assert process.wait(timeout=5) == 0
    assert process.stdout.read() == b""
    assert not sentinel.parent.exists()


@pytest.mark.parametrize("invalid", [b"{ private-input\n", b"\xffprivate-input\n"])
def test_malformed_bounded_frame_is_rejected_without_echo(probe, invalid):
    process, _ = probe
    initialize(process)
    send(process, method="notifications/initialized")
    process.stdin.write(invalid)
    send(process, id=2, method="ping")
    assert receive(process) == {"jsonrpc": "2.0", "id": 2, "result": {}}
    process.stdin.close()
    assert process.wait(timeout=5) == 0
    assert process.stdout.read() == b""
    assert process.stderr.read() == b"Invalid MCP frame\n"


def test_oversized_unterminated_frame_stops_probe(probe):
    process, sentinel = probe
    # A chunked write models an input stream without requiring a newline or EOF.
    oversized = b"x" * 65537
    while oversized:
        count = process.stdin.write(oversized)
        oversized = oversized[count:]
    assert process.wait(timeout=5) == 1
    assert process.stdout.read() == b""
    assert process.stderr.read() == b"Oversized MCP frame\n"
    assert not sentinel.parent.exists()


def test_termination_removes_trigger_directory(probe):
    process, sentinel = probe
    sentinel.touch()
    process.terminate()
    assert process.wait(timeout=5) == 0
    assert process.stdout.read() == b""
    assert not sentinel.parent.exists()


@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGINT])
def test_desktop_monitor_emits_only_after_consuming_trigger(stop_signal):
    script = SCRIPT.parent / "desktop-monitor/monitor.py"
    with subprocess.Popen(  # noqa: S603 -- fixed local Python script
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    ) as process:
        try:
            assert select.select([process.stderr], [], [], 5)[0]
            diagnostic = process.stderr.readline().decode().strip()
            assert diagnostic.startswith("Trigger path: ")
            sentinel = Path(diagnostic.removeprefix("Trigger path: "))
            assert sentinel.parent.stat().st_mode & 0o777 == PRIVATE_DIRECTORY_MODE
            assert_quiet(process)

            sentinel.touch()
            assert select.select([process.stdout], [], [], 5)[0]
            assert process.stdout.readline() == b"Synthetic Desktop monitor probe marker.\n"
            assert not sentinel.exists()
            assert_quiet(process)

            process.send_signal(stop_signal)
            assert process.wait(timeout=5) == 0
            assert process.stdout.read() == b""
            assert not sentinel.parent.exists()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
