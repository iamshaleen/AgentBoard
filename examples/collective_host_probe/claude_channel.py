"""Isolated Claude Code Channels probe over MCP stdio."""

from __future__ import annotations

import json
import os
import selectors
import signal
import sys
import tempfile
from pathlib import Path

MAX_FRAME_BYTES = 65536
MARKER = "Synthetic Channels probe marker."
SENTINEL = "trigger"


def read_frame(buffer):
    """Consume a complete frame, retaining any partial frame for the next read."""
    newline = buffer.find(b"\n")
    frame_length = len(buffer) if newline == -1 else newline
    if frame_length > MAX_FRAME_BYTES:
        raise ValueError("Oversized MCP frame")
    if newline == -1:
        return None

    frame = bytes(buffer[:newline])
    del buffer[: newline + 1]
    try:
        message = json.loads(frame.decode("utf-8"))
    except (ValueError, RecursionError):
        message = None
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        print("Invalid MCP frame", file=sys.stderr, flush=True)
        return {}
    return message


def emit(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def handle_request(message, state):
    method = message.get("method")
    if "id" not in message:
        if method == "notifications/initialized" and state == "initializing":
            return "initialized"
        return state

    request_id = message["id"]
    if type(request_id) not in (str, int):
        print("Invalid MCP request ID", file=sys.stderr, flush=True)
        return state

    params = message.get("params")
    protocol_version = params.get("protocolVersion") if isinstance(params, dict) else None
    if method == "initialize" and state == "starting":
        if not isinstance(protocol_version, str) or not protocol_version:
            emit({"id": request_id, "error": {"code": -32602, "message": "Invalid params"}})
            return state
        emit(
            {
                "id": request_id,
                "result": {
                    "protocolVersion": protocol_version,
                    "capabilities": {"experimental": {"claude/channel": {}}},
                    "serverInfo": {"name": "collective-host-probe", "version": "0.1.0"},
                },
            }
        )
        return "initializing"
    if method == "ping":
        emit({"id": request_id, "result": {}})
    else:
        emit({"id": request_id, "error": {"code": -32601, "message": "Method not found"}})
    return state


def stop(_signal, _frame):
    raise SystemExit(0)


def main():
    signal.signal(signal.SIGTERM, stop)
    state = "starting"
    buffer = bytearray()
    with tempfile.TemporaryDirectory(prefix="collective-channel-") as directory:
        sentinel = Path(directory) / SENTINEL
        print(f"Trigger path: {sentinel}", file=sys.stderr, flush=True)
        with selectors.DefaultSelector() as selector:
            stdin = sys.stdin.fileno()
            selector.register(stdin, selectors.EVENT_READ)
            while True:
                if selector.select(timeout=0.1):
                    chunk = os.read(stdin, 4096)
                    if not chunk:
                        return 0
                    buffer.extend(chunk)
                    try:
                        while (message := read_frame(buffer)) is not None:
                            state = handle_request(message, state)
                    except ValueError:
                        print("Oversized MCP frame", file=sys.stderr, flush=True)
                        return 1

                if state == "initialized":
                    try:
                        sentinel.unlink()
                    except FileNotFoundError:
                        continue
                    emit(
                        {
                            "method": "notifications/claude/channel",
                            "params": {"content": MARKER},
                        }
                    )


if __name__ == "__main__":
    raise SystemExit(main())
