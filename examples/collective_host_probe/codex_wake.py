"""Synthetic wake probe for a private Codex app-server child."""

from __future__ import annotations

import argparse
import json
import os
import selectors
import subprocess
import tempfile
import time
from pathlib import Path

MARKER = "COLLECTIVE_CODEX_WAKE_PROBE"
MAX_FRAME = 256 * 1024
THREAD_START_ID = 2


class ProbeError(Exception):
    """An app-server or probe lifecycle error."""


def read_frame(buffer):
    newline = buffer.find(b"\n")
    if (newline if newline >= 0 else len(buffer)) > MAX_FRAME:
        raise ProbeError("App-server frame exceeds size limit")
    if newline < 0:
        return None
    frame = bytes(buffer[:newline])
    del buffer[: newline + 1]
    try:
        message = json.loads(frame)
    except (ValueError, RecursionError):
        raise ProbeError("Invalid app-server frame") from None
    if not isinstance(message, dict):
        raise ProbeError("Invalid app-server message")
    return message


def send(child, method, params=None, *, request_id=None):
    message = {"method": method}
    if params is not None:
        message["params"] = params
    if request_id is not None:
        message["id"] = request_id
    child.stdin.write(json.dumps(message).encode() + b"\n")
    child.stdin.flush()


def run_probe(  # noqa: PLR0912, PLR0915
    child, root, *, deadline, max_turns=2, report=print
):
    """Dispatch a fixed tool result on demand, with at most one queued wake."""
    send(
        child,
        "initialize",
        {"clientInfo": {"name": "collective-wake-probe", "version": "0.1.0"}},
        request_id=1,
    )
    buffer = bytearray()
    pending = 1
    request_id = THREAD_START_ID
    thread_id = None
    turn_id = None
    started = False
    early_started = None
    completed = 0
    trigger = root / "trigger"
    with selectors.DefaultSelector() as selector:
        selector.register(child.stdout, selectors.EVENT_READ)
        while time.monotonic() < deadline:
            if (root / "stop").exists():
                report("Stopped")
                return
            if thread_id and pending is None and turn_id is None and trigger.is_file():
                trigger.unlink()
                pending = request_id
                request_id += 1
                started = False
                early_started = None
                send(
                    child,
                    "turn/start",
                    {
                        "threadId": thread_id,
                        "input": [],
                        "turnTrigger": "collective_synthetic_probe",
                        "toolOutput": {
                            "name": "collective_probe",
                            "namespace": None,
                            "output": MARKER,
                            "retain": False,
                        },
                    },
                    request_id=pending,
                )
            if not selector.select(0.1):
                continue
            data = os.read(child.stdout.fileno(), 65536)
            if not data:
                raise ProbeError("App-server exited before the probe finished")
            buffer.extend(data)
            while (message := read_frame(buffer)) is not None:
                if "id" in message:
                    if pending is None or message["id"] != pending:
                        raise ProbeError("Unexpected app-server RPC message")
                    result = message.get("result")
                    if "error" in message or not isinstance(result, dict):
                        raise ProbeError("App-server rejected a probe request")
                    pending = None
                    if message["id"] == 1:
                        send(child, "initialized")
                        send(
                            child,
                            "thread/start",
                            {
                                "cwd": str(root),
                                "ephemeral": True,
                                "sandbox": "read-only",
                                "approvalPolicy": "never",
                                "developerInstructions": (
                                    "Echo the synthetic probe tool result verbatim. "
                                    "Do not call tools."
                                ),
                            },
                            request_id=THREAD_START_ID,
                        )
                        pending = THREAD_START_ID
                        request_id = THREAD_START_ID + 1
                    elif message["id"] == THREAD_START_ID:
                        sandbox = result.get("sandbox")
                        thread = result.get("thread")
                        if (
                            result.get("approvalPolicy") != "never"
                            or not isinstance(sandbox, dict)
                            or sandbox.get("type") != "readOnly"
                            or sandbox.get("networkAccess", False) is not False
                            or not isinstance(thread, dict)
                            or thread.get("ephemeral") is not True
                            or not isinstance(thread.get("id"), str)
                            or not thread["id"]
                            or result.get("cwd") != str(root)
                        ):
                            raise ProbeError(
                                "App-server did not confirm the requested thread policy"
                            )
                        thread_id = thread["id"]
                        report("Ready: ephemeral thread, read-only, no network, approval never")
                    else:
                        turn = result.get("turn")
                        if not isinstance(turn, dict) or not isinstance(turn.get("id"), str):
                            raise ProbeError("App-server did not return a turn ID")
                        turn_id = turn["id"]
                        started = early_started == turn_id
                        report("Turn request accepted")
                        if started:
                            report("Turn started")
                    continue

                params = message.get("params")
                if (
                    not thread_id
                    or not isinstance(params, dict)
                    or params.get("threadId") != thread_id
                ):
                    continue
                method = message.get("method")
                turn = params.get("turn")
                if method == "turn/started" and isinstance(turn, dict):
                    if turn_id is None and pending is not None:
                        early_started = turn.get("id")
                    elif turn_id is not None and turn.get("id") == turn_id:
                        started = True
                        report("Turn started")
                elif method == "item/completed" and turn_id and params.get("turnId") == turn_id:
                    item = params.get("item")
                    if (
                        isinstance(item, dict)
                        and item.get("type") == "agentMessage"
                        and isinstance(item.get("text"), str)
                        and MARKER in item["text"]
                    ):
                        report("Model response contains the synthetic marker")
                elif (
                    method == "turn/completed"
                    and turn_id
                    and isinstance(turn, dict)
                    and turn.get("id") == turn_id
                ):
                    if not started or turn.get("status") != "completed":
                        raise ProbeError("Matching model turn did not start and complete")
                    report("Turn completed")
                    turn_id = None
                    completed += 1
                    if completed >= max_turns:
                        return
    raise ProbeError("Probe deadline expired")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Allow real synthetic model turns")
    parser.add_argument("--codex", type=Path, required=True, help="Absolute Codex executable path")
    args = parser.parse_args()
    if not args.live or not args.codex.is_absolute():
        parser.error("Use --live and an absolute --codex path")
    if not os.environ.get("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY for the isolated app-server")
    try:
        with tempfile.TemporaryDirectory(prefix="collective-codex-wake-") as directory:
            root = Path(directory).resolve()
            codex_home = root / "codex-home"
            codex_home.mkdir(mode=0o700)
            environment = {
                "CODEX_HOME": str(codex_home),
                "HOME": str(root),
                "OPENAI_API_KEY": os.environ["OPENAI_API_KEY"],
                "PATH": os.defpath,
            }
            print(f"Probe directory: {root}", flush=True)
            # The operator explicitly selects the executable for the live probe.
            with subprocess.Popen(  # noqa: S603
                [str(args.codex), "app-server", "--listen", "stdio://"],
                cwd=root,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as child:
                try:
                    run_probe(
                        child,
                        root,
                        deadline=time.monotonic() + 180,
                        report=lambda message: print(message, flush=True),
                    )
                finally:
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.wait()
    except ProbeError as exc:
        parser.exit(1, f"Probe stopped: {exc}\n")
    except OSError:
        parser.exit(1, "Probe stopped: app-server or filesystem I/O failed\n")


if __name__ == "__main__":
    main()
