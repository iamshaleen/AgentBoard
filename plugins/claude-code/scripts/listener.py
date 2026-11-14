"""Observe scoped Collective deliveries without starting Codex turns."""

from __future__ import annotations

import argparse
import fcntl
import http.client
import json
import os
import re
import signal
import stat
import tempfile
import time
from contextlib import contextmanager, suppress
from datetime import datetime
from http import HTTPStatus
from pathlib import Path

CAPACITY = 20
MAX_RESPONSE = 262144
CURSOR_LENGTH = 512
KINDS = {"submitted", "completed", "canceled"}
TOKEN = re.compile(rb"acl_[A-Za-z0-9_-]{8}_[A-Za-z0-9_-]{43}\n?")
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"


class Refused(Exception):
    """A fixed diagnostic safe to display to the operator."""


class LeaseConflict(Refused):
    """The server already has an active listener lease."""


def read_private(path, limit):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid != os.getuid() or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise Refused("File must be private and owned by the current user.")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise Refused("Private file exceeds size limit.")
        return data


class A2AClient:
    def __init__(self, credential):
        self.credential = credential
        self.request_id = 0

    def request(self, method, params, timeout=3):
        self.request_id += 1
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": self.request_id,
                "method": f"Collective{method}",
                "params": params,
            }
        )
        connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=timeout)
        try:
            connection.request(
                "POST",
                "/a2a/v1",
                body,
                {
                    "Content-Type": "application/json",
                    "A2A-Version": "1.0",
                    "Authorization": f"Bearer {self.credential}",
                },
            )
            response = connection.getresponse()
            if method == "AcquireListener" and response.status == HTTPStatus.CONFLICT:
                raise LeaseConflict("Collective request failed (HTTP 409).")
            if response.status != HTTPStatus.OK:
                raise Refused(f"Collective request failed (HTTP {response.status}).")
            if response.getheader("Content-Type", "").split(";")[0].strip() != "application/json":
                raise Refused("Invalid Collective response.")
            data = response.read(MAX_RESPONSE + 1)
        except (OSError, http.client.HTTPException):
            raise Refused("Collective connection failed.") from None
        finally:
            connection.close()
        if len(data) > MAX_RESPONSE:
            raise Refused("Collective response exceeds size limit.")
        envelope = json.loads(data)
        if (
            not isinstance(envelope, dict)
            or envelope.get("jsonrpc") != "2.0"
            or type(envelope.get("id")) is not int
            or envelope["id"] != self.request_id
            or "error" in envelope
            or not isinstance(envelope.get("result"), dict)
        ):
            raise Refused("Invalid Collective response.")
        return envelope["result"]


def cursor_valid(value):
    return isinstance(value, str) and 0 < len(value) <= CURSOR_LENGTH


def sequences(events, limit):
    if not isinstance(events, list) or len(events) > limit:
        raise Refused("Invalid replay page.")
    previous = 0
    for event in events:
        if not isinstance(event, dict) or set(event) != {"sequence", "kind", "version"}:
            raise Refused("Invalid replay event.")
        sequence = event["sequence"]
        if (
            not isinstance(sequence, str)
            or not re.fullmatch(r"[1-9][0-9]{0,18}", sequence)
            or not previous < int(sequence) <= 2**63 - 1
            or not isinstance(event["kind"], str)
            or event["kind"] not in KINDS
            or type(event["version"]) is not int
            or event["version"] != 1
        ):
            raise Refused("Invalid replay event.")
        previous = int(sequence)


@contextmanager
def open_state(directory, tenant):
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Refused("State directory must be private and owned by the current user.")
    fd = os.open(directory / "lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = directory / "state.json"
        try:
            state = json.loads(read_private(path, 32768))
        except FileNotFoundError:
            state = {"tenant": tenant, "cursor": None, "pending": []}
        if (
            not isinstance(state, dict)
            or set(state) != {"tenant", "cursor", "pending"}
            or state["tenant"] != tenant
            or (state["cursor"] is not None and not cursor_valid(state["cursor"]))
        ):
            raise Refused("Invalid or foreign listener state.")
        sequences(state["pending"], CAPACITY)
        yield path, state
    finally:
        os.close(fd)


def save_state(path, state):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temporary)


def record_page(path, state, page, limit):
    if type(page.get("resetRequired")) is not bool or not cursor_valid(page.get("cursor")):
        raise Refused("Invalid replay page.")
    events = page.get("events")
    sequences(events, limit)
    if page["resetRequired"]:
        raise Refused("Replay reset required. Reconcile before using a fresh state directory.")
    pending = state["pending"]
    seen = {event["sequence"] for event in pending}
    updated = {
        **state,
        "cursor": page["cursor"],
        "pending": pending + [event for event in events if event["sequence"] not in seen],
    }
    sequences(updated["pending"], CAPACITY)
    if updated != state:
        save_state(path, updated)
        state.update(updated)


def lease(client, method, params):
    started = time.monotonic()
    # Use the earlier clock anchor and allow margin for timestamp/clock granularity.
    wall = time.time()
    result = client.request(method, params)
    fence = result.get("fence")
    expires = result.get("expiresAt")
    if not isinstance(fence, str) or not re.fullmatch(UUID, fence) or not isinstance(expires, str):
        raise Refused("Invalid listener lease.")
    expiry = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    if expiry.tzinfo is None:
        raise Refused("Invalid listener lease.")
    deadline = started + min(30, expiry.timestamp() - wall) - 1
    if deadline <= time.monotonic() or ("fence" in params and fence != params["fence"]):
        raise Refused("Listener lease could not be confirmed.")
    return fence, deadline


def run_listener(client, path, state, stopped, observe):  # noqa: PLR0912
    if stopped():
        return
    params = {"tenant": state["tenant"]}
    fence, deadline = lease(client, "AcquireListener", params)
    params["fence"] = fence
    try:
        while not stopped():
            pending = state["pending"]
            if time.monotonic() + (5 if pending else 15) >= deadline:
                _, deadline = lease(client, "RenewListener", params)
                if time.monotonic() + (5 if pending else 15) >= deadline:
                    raise Refused("Listener lease has insufficient time remaining.")
            if stopped():
                break
            if pending:
                event = pending[0]
                result = client.request("FetchDelivery", {**params, "sequence": event["sequence"]})
                available = result.get("available")
                if type(available) is not bool or (
                    available and not isinstance(result.get("task"), dict)
                ):
                    raise Refused("Invalid fetch result.")
                if stopped():
                    break
                if time.monotonic() >= deadline:
                    raise Refused("Listener lease expired.")
                # shortcut: a crash before the checkpoint can repeat an observation;
                # record dispatch attempts durably before adding a host side effect.
                observe(event, available)
                updated = {**state, "pending": pending[1:]}
                save_state(path, updated)
                state.update(updated)
            else:
                replay = {**params, "limit": CAPACITY, "waitSeconds": 10}
                if state["cursor"] is not None:
                    replay["cursor"] = state["cursor"]
                page = client.request("ReplayDeliveries", replay, timeout=12)
                if time.monotonic() >= deadline:
                    raise Refused("Listener lease expired.")
                record_page(path, state, page, CAPACITY)
    finally:
        with suppress(Refused, OSError, ValueError, TypeError, RecursionError):
            client.request("ReleaseListener", params)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable", action="store_true", required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--credential-file", type=Path, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(f"{UUID}/{UUID}", args.tenant):
        parser.error("tenant must be workspace UUID/agent UUID")
    stopped = False

    def stop(_signum, _frame):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        credential = read_private(args.credential_file, 64)
        if not TOKEN.fullmatch(credential):
            raise Refused("Expected an owner-issued listener credential.")
        with open_state(args.state_dir, args.tenant) as (path, state):
            run_listener(
                A2AClient(credential.strip().decode()),
                path,
                state,
                lambda: stopped,
                lambda event, available: print(
                    json.dumps({**event, "outcome": "observed" if available else "discarded"}),
                    flush=True,
                ),
            )
    except Refused as error:
        parser.exit(1, f"{error}\n")
    except (OSError, ValueError, TypeError, RecursionError):
        parser.exit(1, "Listener stopped on a local state, protocol, or I/O error.\n")


if __name__ == "__main__":
    main()
