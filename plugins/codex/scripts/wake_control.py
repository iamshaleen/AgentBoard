"""Start, inspect, or stop the native Collective listener from a Codex skill."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from listener import TOKEN, UUID, A2AClient, Refused, read_private, save_state
from wake import NativeQueue, open_wake_state, run_wake

CODEX = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex")
LIFETIME = 900
WAIT = 17
RUN_ID = re.compile(r"[0-9a-f]{32}")


@contextmanager
def lock(path):
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def running(path):
    try:
        with lock(path):
            return False
    except BlockingIOError:
        return True


def read_record(path):
    try:
        return json.loads(read_private(path, 1024))
    except FileNotFoundError:
        return {}


def wait_until(check):
    deadline = time.monotonic() + WAIT
    while not check() and time.monotonic() < deadline:
        time.sleep(0.1)


def worker(directory, thread, tenant, run_id, owner):
    # The inherited open-file description keeps ownership after the launcher exits.
    with os.fdopen(owner, "rb"):
        status = directory / "managed-status.json"
        stop = directory / "managed-stop.json"
        expiry = time.monotonic() + LIFETIME

        def stopped():
            return time.monotonic() >= expiry or read_record(stop).get("run") == run_id

        def publish(phase):
            save_state(
                status,
                {
                    "run": run_id,
                    "phase": phase,
                    "mode": "native",
                    "thread": thread,
                    "tenant": tenant,
                },
            )

        def report(message):
            if message == NativeQueue.ready_message:
                publish("ready")

        try:
            if stopped():
                publish("stopped")
                return
            home = Path.home()
            credential = read_private(home / ".codex/collective-listener.key", 64)
            if not TOKEN.fullmatch(credential):
                raise Refused("Expected an owner-issued listener credential.")
            client = A2AClient(credential.strip().decode())
            with open_wake_state(directory, tenant, thread) as (path, state):
                host = NativeQueue(CODEX, thread, tenant, stopped)
                run_wake(client, path, state, host, stopped, report)
        except (OSError, Refused, ValueError, TypeError, RecursionError):
            publish("failed")
        else:
            publish("stopped")


def control(directory, action, thread, tenant):
    owner = directory / "managed-owner.lock"
    status = directory / "managed-status.json"
    stop = directory / "managed-stop.json"
    with lock(directory / "managed-control.lock"):
        if action == "start":
            if running(owner):
                record = read_record(status)
                binding = {"mode": "native", "thread": thread, "tenant": tenant}
                if "mode" not in record and record.get("phase") == "ready":
                    # An active 0.2.1 worker records its binding separately.
                    record = {**read_record(directory / "wake-target.json"), **record}
                if not RUN_ID.fullmatch(str(record.get("run", ""))) or any(
                    record.get(key) != value for key, value in binding.items()
                ):
                    raise Refused("Running listener ownership does not match this chat and tenant.")
                if record.get("phase") == "ready":
                    return "Already listening."
                if record.get("phase") == "starting":
                    return "Already starting."
                raise Refused("Running listener status is invalid. Check status before retrying.")
            if not os.access(CODEX, os.X_OK):
                raise Refused("Bundled Codex executable unavailable.")
            run_id = uuid4().hex
            with lock(owner) as fd:
                save_state(
                    status,
                    {
                        "run": run_id,
                        "phase": "starting",
                        "mode": "native",
                        "thread": thread,
                        "tenant": tenant,
                    },
                )
                env = {key: os.environ[key] for key in ("HOME", "CODEX_HOME") if key in os.environ}
                env["PATH"] = os.defpath
                child = subprocess.Popen(  # noqa: S603
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "_worker",
                        "--thread",
                        thread,
                        "--tenant",
                        tenant,
                        "--run-id",
                        run_id,
                        "--owner",
                        str(fd),
                    ],
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    pass_fds=(fd,),
                )
        elif action == "stop" and running(owner):
            run_id = read_record(status).get("run", "")
            if not RUN_ID.fullmatch(run_id):
                raise Refused("Listener ownership state is invalid.")
            save_state(stop, {"run": run_id})
            wait_until(lambda: not running(owner))
            return "Stop pending." if running(owner) else "Stopped."
    if action == "start":
        wait_until(
            lambda: read_record(status).get("phase") != "starting" or child.poll() is not None
        )
    phase = read_record(status).get("phase")
    if not running(owner):
        return "Listener failed." if phase == "failed" else "Stopped."
    if phase == "ready":
        return "Listening: lease and replay confirmed for the selected chat."
    return "Listener starting. Check status before sending a test message."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "status", "stop", "_worker"))
    parser.add_argument("--thread")
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--owner", type=int)
    args = parser.parse_args()
    if args.action != "_worker":
        host_thread = os.environ.get("CODEX_THREAD_ID", "")
        if args.thread is None:
            if not re.fullmatch(UUID, host_thread):
                parser.error("Current Codex chat UUID is unavailable or invalid.")
            args.thread = host_thread
        elif re.fullmatch(UUID, host_thread) and args.thread != host_thread:
            parser.error("Requested chat UUID does not match the current Codex chat.")
    if not re.fullmatch(UUID, args.thread or "") or not re.fullmatch(f"{UUID}/{UUID}", args.tenant):
        parser.error("Use the exact chat UUID and workspace/agent UUIDs.")
    directory = (
        Path.home() / ".codex" / f"collective-native-{args.tenant.replace('/', '-')}-{args.thread}"
    )
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Refused("State directory must be private and owned by the current user.")
        if args.action == "_worker":
            if args.owner is None or not RUN_ID.fullmatch(args.run_id or ""):
                parser.error("Worker ownership required.")
            worker(directory, args.thread, args.tenant, args.run_id, args.owner)
        else:
            print(control(directory, args.action, args.thread, args.tenant))
    except BlockingIOError:
        parser.exit(1, "Another listener control operation is in progress.\n")
    except Refused as exc:
        parser.exit(1, f"{exc}\n")
    except (OSError, ValueError, TypeError, RecursionError):
        parser.exit(1, "Listener control failed. Check the private state and credential setup.\n")


if __name__ == "__main__":
    main()
