"""Synthetic local wake receiver for the Agents Collective Claude Code plugin.

Synthetic events or explicitly opted-in Collective wake markers. No peer text.

Subcommands: hook, serve-channel, listen, status, stop, sessions, fixture-emit, disable, enable.
Hook paths are fail-safe: they exit 0 silently unless a synthetic event is dispatched (exit 2).
Runs on Python 3.9 (system python3 on macOS): no 3.10+ runtime APIs.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import secrets
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple, Protocol

MARKER_EVENT = "AGENTS_COLLECTIVE_EVENT"
MARKER_TURN = "AGENTS_COLLECTIVE_TURN"
LINE_LISTEN = "AGENTS_COLLECTIVE_LISTEN"
LINE_STATUS = "AGENTS_COLLECTIVE_STATUS"
LINE_STOP = "AGENTS_COLLECTIVE_STOP"
PROBE_COMMAND = "printf collective-wake-probe"
EVENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$")
SPOOL_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{7,127}\.json")
TURN_RE = re.compile(r"AGENTS_COLLECTIVE_TURN ([A-Za-z0-9][A-Za-z0-9_-]{7,127})")
OPERATION_NAME_RE = re.compile(r"[A-Za-z0-9:_-]{1,64}")
WAIT_SECONDS = 3500
POLL_SECONDS = 0.2
HEARTBEAT_SECONDS = 5
LEASE_STALE_SECONDS = 15
MAX_PENDING = 16
MAX_SPOOL = 64
SEEN_WINDOW = 1024
JOURNAL_MAX_LINES = 4096
JOURNAL_KEEP = 2048
MAX_WAKES_PER_ARM = 20
MAX_WAKES_PER_WINDOW = 6
WINDOW_SECONDS = 600
COOLDOWN_SECONDS = 5
MAX_INPUT = 65536
INPUT_DEADLINE = 5
MAX_SPOOL_FILE = 512
MAX_SESSIONS = 64
GC_AGE_SECONDS = 7 * 86400
STATE_MAX_BYTES = 1048576
MAX_FRAME_BYTES = 65536
DISPATCH_HISTORY = 64
SUPPORTED_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
FALLBACK_PROTOCOL = "2025-11-25"
LISTEN_TOKENS = frozenset({"channel", "hook", "probe", "prompt-rearm", "live"})
BARE_OPERATIONS = frozenset({"listen", "status", "stop"})
COMMANDS = {
    "collective-claude-wake-probe:listen": "listen",
    "collective-claude-wake-probe:status": "status",
    "collective-claude-wake-probe:stop": "stop",
}
SHELLS = frozenset({"sh", "bash", "zsh", "dash"})
COUNTER_KEYS = (
    "received",
    "duplicates",
    "dispatch_attempted",
    "turn_observed",
    "discarded",
    "deferred",
    "rejected",
    "stale_resets",
)
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
DIR_MODE = 0o700
FILE_MODE = 0o600
PS_PAIR = 2
RECEIVER_PATH = os.path.abspath(__file__)


class Busy(Exception):
    """Another process holds the session lock."""


class Refused(Exception):
    """A path or input was refused; the caller stays silent or prints a fixed reason."""


class SourceEvent(NamedTuple):
    event_id: str
    handle: str


class EventSource(Protocol):
    def poll(self, limit: int) -> list[SourceEvent]: ...

    def ack(self, handles: list[str]) -> None: ...


# ---------------------------------------------------------------- filesystem helpers


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_private_dir(path: Path, chmod: bool = True) -> None:
    with contextlib.suppress(FileExistsError):
        os.mkdir(path, DIR_MODE)
    info = os.lstat(path)
    if not stat.S_ISDIR(info.st_mode):
        raise Refused("not_a_directory")
    if chmod and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) != DIR_MODE:
        os.chmod(path, DIR_MODE)


def write_private(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
    fsync_dir(path.parent)


def _encode(record: object) -> bytes:
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def append_line(path: Path, record: dict) -> None:
    created = not os.path.lexists(path)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | NOFOLLOW, 0o600)
    try:
        remaining = _encode(record)
        while remaining:
            written = os.write(fd, remaining)
            remaining = remaining[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    if created:
        fsync_dir(path.parent)


def _read_all(fd: int, limit: int) -> bytes | None:
    data = bytearray()
    while True:
        chunk = os.read(fd, 8192)
        if not chunk:
            return bytes(data)
        data.extend(chunk)
        if len(data) > limit:
            return None


def read_json_bounded(path: Path, limit: int) -> object:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise Refused("not_regular")
    fd = os.open(path, os.O_RDONLY | NOFOLLOW)
    try:
        data = _read_all(fd, limit)
    finally:
        os.close(fd)
    if data is None:
        raise Refused("too_large")
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Refused("bad_json") from None


def now_iso(now: float | None = None) -> str:
    value = time.time() if now is None else now
    struct = time.gmtime(value)
    millis = int((value - int(value)) * 1000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", struct) + f".{millis:03d}Z"


# ---------------------------------------------------------------- process helpers


def _ps(args: list[str]) -> str | None:
    try:
        proc = subprocess.run(  # noqa: S603
            ["/bin/ps", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def process_start(pid: int) -> str | None:
    return _ps(["-o", "lstart=", "-p", str(pid)])


def _ps_fields(pid: int) -> tuple[int, str] | None:
    out = _ps(["-o", "ppid=,comm=", "-p", str(pid)])
    if not out:
        return None
    parts = out.split(None, 1)
    if len(parts) != PS_PAIR or not parts[0].isdigit():
        return None
    return int(parts[0]), os.path.basename(parts[1].strip()).lstrip("-")


def host_pid() -> int:
    """Walk up from the parent past at most three shell hops; the host is the first non-shell."""
    pid = os.getppid()
    for _ in range(3):
        fields = _ps_fields(pid)
        if fields is None:
            break
        ppid, comm = fields
        if comm not in SHELLS or ppid <= 1:
            break
        pid = ppid
    return pid


def host_info(cwd: object) -> dict:
    pid = host_pid()
    return {
        "pid": pid,
        "start": process_start(pid),
        "cwd": cwd if isinstance(cwd, str) and os.path.isabs(cwd) else None,
    }


def lease_live(lease: object, now: float) -> bool:
    if not isinstance(lease, dict):
        return False
    pid = lease.get("pid")
    if not isinstance(pid, int) or not pid_alive(pid):
        return False
    heartbeat = lease.get("heartbeat_at")
    # Python 3.9 requires a tuple of types here.
    if not isinstance(heartbeat, (int, float)) or now - heartbeat > LEASE_STALE_SECONDS:  # noqa: UP038
        return False
    start = lease.get("start")
    current = process_start(pid)
    return not (start is not None and current is not None and start != current)


# ---------------------------------------------------------------- state model


def default_state() -> dict:
    return {
        "v": 1,
        "live": None,
        "state": "idle",
        "surface": "hook",
        "rearm": "stop",
        "probe": False,
        "generation": 0,
        "arm_id": None,
        "wake_epoch": None,
        "armed_at": None,
        "host_pid": None,
        "host_start": None,
        "cwd": None,
        "lease": None,
        "channel": None,
        "pending": [],
        "seen": [],
        "counters": dict.fromkeys(COUNTER_KEYS, 0),
        "wakes": {"arm": 0, "window": []},
        "last_dispatch_at": None,
        "dispatched_unobserved": [],
        "last_event": None,
        "probe_ran_at": None,
        "stop_reason": None,
        "last_outcome": None,
        "observed_command_name": None,
        "journal_bytes": 0,
        "updated_at": None,
    }


def _ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and EVENT_ID_RE.fullmatch(item)]


def merge_state(st: dict, raw: dict) -> None:
    for key in st:
        if key in raw:
            st[key] = raw[key]
    counters = dict.fromkeys(COUNTER_KEYS, 0)
    raw_counters = st["counters"] if isinstance(st["counters"], dict) else {}
    for key in COUNTER_KEYS:
        value = raw_counters.get(key, 0)
        counters[key] = value if isinstance(value, int) else 0
    st["counters"] = counters
    wakes = st["wakes"] if isinstance(st["wakes"], dict) else {}
    window = wakes.get("window")
    arm = wakes.get("arm")
    st["wakes"] = {
        "arm": arm if isinstance(arm, int) else 0,
        "window": _numbers(window),
    }
    st["pending"] = _ids(st["pending"])
    st["seen"] = _ids(st["seen"])[-SEEN_WINDOW:]
    st["dispatched_unobserved"] = _ids(st["dispatched_unobserved"])[-DISPATCH_HISTORY:]
    if not isinstance(st["journal_bytes"], int):
        st["journal_bytes"] = 0


def _numbers(value: object) -> list[float]:
    if not isinstance(value, list):
        return []
    # Python 3.9 requires a tuple of types here.
    return [item for item in value if isinstance(item, (int, float))]  # noqa: UP038


def remember_seen(st: dict, event_id: str) -> None:
    st["seen"].append(event_id)
    del st["seen"][:-SEEN_WINDOW]


def set_last_event(st: dict, event_id: str, stage: str, outcome: str, **times: str | None) -> None:
    previous = st.get("last_event") if isinstance(st.get("last_event"), dict) else {}
    last = {
        "id": event_id,
        "stage": stage,
        "outcome": outcome,
        "received_at": previous.get("received_at") if previous.get("id") == event_id else None,
        "dispatch_attempted_at": None,
        "turn_observed_at": None,
    }
    if previous.get("id") == event_id:
        last.update({k: previous.get(k) for k in ("dispatch_attempted_at", "turn_observed_at")})
    last.update(times)
    st["last_event"] = last


@contextlib.contextmanager
def bounded_lock(path: Path, mode: int = fcntl.LOCK_EX) -> Iterator[None]:
    fd = os.open(path, os.O_RDWR | os.O_CREAT | NOFOLLOW, 0o600)
    try:
        deadline = time.monotonic() + 2.0
        while True:
            try:
                fcntl.flock(fd, mode | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Busy() from None
                time.sleep(0.02)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


class SessionStore:
    """Per-session files under wake/sessions/<sid>/. Callers hold lock() for read-modify-write."""

    def __init__(self, wake: Path, sid: str) -> None:
        self.wake = wake
        self.sid = sid
        self.root = wake / "sessions" / sid
        self.state_path = self.root / "state.json"
        self.journal_path = self.root / "journal.jsonl"
        self.lock_path = self.root / "lock"
        self.spool = self.root / "spool"
        self.hosts = wake / "hosts"

    def lock(self) -> contextlib.AbstractContextManager[None]:
        return bounded_lock(self.lock_path)

    def journal_size(self) -> int:
        try:
            return os.lstat(self.journal_path).st_size
        except FileNotFoundError:
            return 0

    def journal(
        self,
        kind: str,
        event_id: str,
        surface: str | None = None,
        gen: int | None = None,
        why: str | None = None,
    ) -> None:
        record: dict = {"v": 1, "t": kind, "id": event_id, "at": now_iso()}
        if surface is not None:
            record["surface"] = surface
        if gen is not None:
            record["gen"] = gen
        if why is not None:
            record["why"] = why
        append_line(self.journal_path, record)

    def _compact_journal(self) -> None:
        try:
            data = self.journal_path.read_bytes()
        except FileNotFoundError:
            return
        lines = data.splitlines(keepends=True)
        if len(lines) <= JOURNAL_MAX_LINES:
            return
        write_private(self.journal_path, b"".join(lines[-JOURNAL_KEEP:]))

    def load(self) -> dict:
        raw = read_json_bounded(self.state_path, STATE_MAX_BYTES)
        st = default_state()
        if isinstance(raw, dict):
            merge_state(st, raw)
        size = self.journal_size()
        if size != st["journal_bytes"]:
            if size > st["journal_bytes"]:
                reconcile_journal(st, self.journal_path, st["journal_bytes"])
            self.save(st)
        return st

    def save(self, st: dict) -> None:
        self._compact_journal()
        st["journal_bytes"] = self.journal_size()
        st["updated_at"] = now_iso()
        ensure_private_dir(self.root, chmod=False)
        write_private(self.state_path, _encode(st))


def reconcile_journal(st: dict, journal_path: Path, start: int) -> None:
    """Re-add recv lines a crash left unsaved (journal appended, state not persisted)."""
    try:
        data = journal_path.read_bytes()
    except FileNotFoundError:
        return
    for line in data[start:].splitlines():
        try:
            record = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if not isinstance(record, dict) or record.get("t") != "recv":
            continue
        event_id = record.get("id")
        if not isinstance(event_id, str) or not EVENT_ID_RE.fullmatch(event_id):
            continue
        if event_id in st["seen"] or event_id in st["pending"]:
            continue
        st["pending"].append(event_id)
        remember_seen(st, event_id)
        st["counters"]["received"] += 1


# ---------------------------------------------------------------- event sources


class FixtureSource:
    """Reads sessions/<sid>/spool/<id>.json written by fixture-emit. Only strict names count."""

    def __init__(self, spool_dir: Path) -> None:
        self.spool_dir = spool_dir
        self.rejected = 0
        self.deferred = 0

    def poll(self, limit: int) -> list[SourceEvent]:
        self.deferred = 0
        try:
            names = os.listdir(self.spool_dir)
        except FileNotFoundError:
            return []
        candidates: list[tuple[float, str, Path]] = []
        for name in names:
            if not SPOOL_NAME_RE.fullmatch(name):
                continue
            path = self.spool_dir / name
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            candidates.append((info.st_mtime, name, path))
        candidates.sort()
        events: list[SourceEvent] = []
        for index, (_mtime, name, path) in enumerate(candidates):
            if len(events) >= limit:
                self.deferred = len(candidates) - index
                break
            event = self._parse(name, path)
            if event is not None:
                events.append(event)
        return events

    def _reject(self, path: Path) -> None:
        self.rejected += 1
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)

    def _parse(self, name: str, path: Path) -> SourceEvent | None:
        try:
            return self._load(name, path)
        except (OSError, ValueError):
            self._reject(path)
            return None

    @staticmethod
    def _load(name: str, path: Path) -> SourceEvent:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SPOOL_FILE:
            raise ValueError("rejected")
        fd = os.open(path, os.O_RDONLY | NOFOLLOW)
        try:
            data = _read_all(fd, MAX_SPOOL_FILE)
        finally:
            os.close(fd)
        if data is None:
            raise ValueError("rejected")
        value = json.loads(data.decode("utf-8"))
        if not isinstance(value, dict) or value.get("v") != 1:
            raise ValueError("rejected")
        event_id = value.get("event_id")
        if not isinstance(event_id, str) or not EVENT_ID_RE.fullmatch(event_id):
            raise ValueError("rejected")
        if name != f"{event_id}.json":
            raise ValueError("rejected")
        return SourceEvent(event_id, str(path))

    def ack(self, handles: list[str]) -> None:
        for handle in handles:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(handle)


class CollectiveReplaySource:
    """Stub. Intended: bounded replay or long-poll with a signed cursor (PLAN_LOCAL_PLUGINS
    durable-delivery step 2). Ack would persist the cursor after the local journal write.
    Not wired in this slice; it never touches the network."""

    def poll(self, limit: int) -> list[SourceEvent]:
        raise NotImplementedError("Collective replay is not wired in this slice")

    def ack(self, handles: list[str]) -> None:
        raise NotImplementedError("Collective replay is not wired in this slice")


class LiveDelivery:
    """Lease held by the process that emits the notification."""

    def __init__(self) -> None:
        self.client = None
        self.params = {}
        self.deadline = 0.0
        self.next_poll = 0.0
        self.arm = None
        self.reference = None

    def close(self) -> None:
        if self.client is not None and "fence" in self.params:
            with contextlib.suppress(Exception):
                self.client.request("ReleaseListener", self.params, timeout=0.5)
        self.client = None
        self.params = {}
        self.arm = None
        self.reference = None
        self.next_poll = 0.0

    def step(self, store, st, gen, surface):  # noqa: PLR0912, PLR0915
        from a2a_client import TOKEN, A2AClient, cursor_valid, lease, read_private, sequences

        self.reference = None
        live = st["live"]
        if live.get("failed"):
            return None
        if self.arm != st["arm_id"]:
            self.close()
        if self.client is None:
            credential = read_private(store.wake / "listener.key", 64)
            if not TOKEN.fullmatch(credential):
                raise Refused("invalid_listener_credential")

            class FastClient(A2AClient):
                def request(self, method, params, timeout=0.5):
                    return super().request(method, params, timeout=min(timeout, 0.5))

            self.client = FastClient(credential.strip().decode())
            self.params = {"tenant": live["tenant"]}
            self.arm = st["arm_id"]
        if "fence" not in self.params or time.monotonic() + 4 >= self.deadline:
            method = "RenewListener" if "fence" in self.params else "AcquireListener"
            fence, self.deadline = lease(self.client, method, self.params)
            self.params["fence"] = fence
        poll_now = time.monotonic()
        if not live["events"] and poll_now >= self.next_poll:
            self.next_poll = poll_now + 3
            replay = {**self.params, "limit": 8, "waitSeconds": 0}
            if live["cursor"] is not None:
                replay["cursor"] = live["cursor"]
            page = self.client.request("ReplayDeliveries", replay, timeout=0.5)
            if page.get("resetRequired") is not False or not cursor_valid(page.get("cursor")):
                raise Refused("replay_reset_or_invalid_page")
            sequences(page.get("events"), 8)
            live.update(cursor=page["cursor"], events=page["events"])
            store.save(st)
        if st["wakes"]["arm"] >= MAX_WAKES_PER_ARM:
            do_stop(store, st, "ceiling")
            store.save(st)
            return None
        if not live["events"] or time.monotonic() + 1 >= self.deadline:
            return None
        now = time.time()
        if st["last_dispatch_at"] is not None and now - st["last_dispatch_at"] < COOLDOWN_SECONDS:
            return None
        if sum(now - t < WINDOW_SECONDS for t in st["wakes"]["window"]) >= MAX_WAKES_PER_WINDOW:
            return None
        event = live["events"][0]
        result = self.client.request(
            "FetchDelivery", {**self.params, "sequence": event["sequence"]}, timeout=0.5
        )
        if time.monotonic() >= self.deadline or type(result.get("available")) is not bool:
            raise Refused("invalid_or_expired_fetch")
        live["events"].pop(0)
        event_id = None
        if result["available"] and event["kind"] != "canceled":
            if not isinstance(result.get("task"), dict):
                raise Refused("invalid_fetch_payload")
            reference = result.get("reference")
            if "reference" in result and (
                not isinstance(reference, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{98}==", reference)
            ):
                raise Refused("invalid_delivery_reference")
            self.reference = reference
            # A separate opaque ID keeps real event metadata out of host output.
            st["pending"].append("evt_" + secrets.token_hex(16))
            event_id = claim_next(store, st, gen, surface, now)
        store.save(st)
        return event_id if time.monotonic() < self.deadline else None


def make_source(kind: str, store: SessionStore) -> FixtureSource:
    if kind == "fixture":
        return FixtureSource(store.spool)
    if kind == "collective":
        raise NotImplementedError("Collective replay is not wired in this slice")
    raise ValueError("unknown source")


# ---------------------------------------------------------------- transitions


def discard_pending(store: SessionStore, st: dict, why: str) -> int:
    count = 0
    for event_id in st["pending"]:
        store.journal("discard", event_id, why=why)
        remember_seen(st, event_id)
        set_last_event(st, event_id, "discarded", f"discarded_{why}")
        count += 1
    st["pending"] = []
    st["counters"]["discarded"] += count
    return count


def drain_spool(store: SessionStore, st: dict, why: str) -> int:
    source = FixtureSource(store.spool)
    events = source.poll(MAX_SPOOL * 4)
    for event in events:
        store.journal("discard", event.event_id, why=why)
        remember_seen(st, event.event_id)
        set_last_event(st, event.event_id, "discarded", f"discarded_{why}")
    source.ack([event.handle for event in events])
    st["counters"]["discarded"] += len(events)
    st["counters"]["rejected"] += source.rejected
    return len(events)


def do_stop(store: SessionStore, st: dict, reason: str) -> int:
    st["live"] = None
    st["state"] = "stopped"
    st["stop_reason"] = reason
    st["generation"] += 1
    st["lease"] = None
    discarded = discard_pending(store, st, "stop")
    discarded += drain_spool(store, st, "stop")
    return discarded


def do_close(st: dict) -> None:
    st["state"] = "closed"
    st["generation"] += 1
    st["lease"] = None


def channel_bound(st: dict, pid: int | None, now: float) -> bool:
    lease = st.get("channel")
    return (
        pid is not None
        and isinstance(lease, dict)
        and lease.get("host_pid") == pid
        and lease_live(lease, now)
    )


def parse_listen_tokens(tokens: list[str]) -> tuple[str, bool, str] | None:
    if any(token not in LISTEN_TOKENS for token in tokens):
        return None
    if "channel" in tokens and "hook" in tokens:
        return None
    surface = "channel" if "channel" in tokens else "hook"
    rearm = "stop+prompt" if "prompt-rearm" in tokens else "stop"
    return surface, "probe" in tokens, rearm


def do_listen(  # noqa: PLR0911
    store: SessionStore,
    st: dict,
    tokens: list[str],
    host: dict | None,
    now: float,
) -> tuple[str, dict]:
    parsed = parse_listen_tokens(tokens)
    if parsed is None:
        return "refused", {"reason": "bad_args"}
    surface, probe, rearm = parsed
    host_pid_value = host["pid"] if host else None
    if surface == "channel" and not channel_bound(st, host_pid_value, now):
        return "refused", {"reason": "channel_unbound"}
    if st["state"] == "armed" and st["surface"] == surface:
        return "already_armed", {"surface": surface, "probe": st["probe"], "rearm": st["rearm"]}
    live = None
    if "live" in tokens:
        if probe:
            return "refused", {"reason": "live_config"}
        from a2a_client import TOKEN, UUID, read_private
        from a2a_client import Refused as APIRefused

        try:
            tenant = read_private(store.wake / "listener.tenant", 80).decode().strip()
            credential = read_private(store.wake / "listener.key", 64)
        except (OSError, ValueError, APIRefused):
            return "refused", {"reason": "live_config"}
        if not re.fullmatch(f"{UUID}/{UUID}", tenant) or not TOKEN.fullmatch(credential):
            return "refused", {"reason": "live_config"}
        live = {"tenant": tenant, "cursor": None, "events": []}
    discard_pending(store, st, "before_listen")
    st["live"] = live
    st["state"] = "armed"
    st["surface"] = surface
    st["rearm"] = rearm
    st["probe"] = probe
    st["arm_id"] = secrets.token_hex(8)
    st["armed_at"] = now_iso(now)
    st["wakes"]["arm"] = 0
    st["stop_reason"] = None
    st["lease"] = None
    st["host_pid"] = host_pid_value
    st["host_start"] = host["start"] if host else None
    st["cwd"] = host["cwd"] if host else None
    discarded = drain_spool(store, st, "before_listen")
    st["generation"] += 1
    return "armed", {"surface": surface, "probe": probe, "rearm": rearm, "discarded": discarded}


def do_session_start(store: SessionStore, st: dict, source: object, host: dict | None) -> None:
    stale = source in ("startup", "resume")
    if host is not None and st.get("host_pid") is not None:
        stale = stale or st["host_pid"] != host["pid"] or st.get("host_start") != host["start"]
    if not stale:
        return
    discard_pending(store, st, "session_start")
    old_seen = list(st["seen"])
    channel = st.get("channel")
    stale_resets = st["counters"]["stale_resets"] + 1
    generation = st["generation"] + 1
    counters = st["counters"]
    fresh = default_state()
    fresh["seen"] = old_seen
    fresh["channel"] = channel
    fresh["generation"] = generation
    fresh["counters"] = counters
    fresh["counters"]["stale_resets"] = stale_resets
    st.clear()
    st.update(fresh)


def do_gc(store: SessionStore, now: float) -> None:
    hosts = store.wake / "hosts"
    if hosts.is_dir() and not hosts.is_symlink():
        for name in os.listdir(hosts):
            pid_text = name[:-5] if name.endswith(".json") else ""
            if pid_text.isdigit() and not pid_alive(int(pid_text)):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(hosts / name)
    sessions = store.wake / "sessions"
    if not sessions.is_dir() or sessions.is_symlink():
        return
    entries: list[tuple[float, Path, bool, bool]] = []
    for name in os.listdir(sessions):
        path = sessions / name
        if name == store.sid or not path.is_dir() or path.is_symlink():
            continue
        try:
            mtime = os.lstat(path / "state.json").st_mtime
            state = read_json_bounded(path / "state.json", STATE_MAX_BYTES)
        except (OSError, Refused):
            state = None
            mtime = os.lstat(path).st_mtime
        if not isinstance(state, dict):
            state = {}
        live = state.get("state") == "armed" and lease_live(state.get("lease"), now)
        stale = state.get("state") in ("closed", "idle", "stopped") and now - mtime > GC_AGE_SECONDS
        entries.append((mtime, path, live, stale))
    total = len(entries) + 1
    for _mtime, path, live, stale in sorted(entries, key=lambda item: item[0]):
        if live:
            continue
        if stale or total > MAX_SESSIONS:
            shutil.rmtree(path, ignore_errors=True)
            total -= 1


def observe_turn(store: SessionStore, st: dict, text: object, now: float) -> bool:
    if not isinstance(text, str):
        return False
    changed = False
    for event_id in TURN_RE.findall(text[:10000]):
        if event_id not in st["dispatched_unobserved"]:
            continue
        st["dispatched_unobserved"] = [
            item for item in st["dispatched_unobserved"] if item != event_id
        ]
        store.journal("turn", event_id)
        st["counters"]["turn_observed"] += 1
        last = st.get("last_event") or {}
        if last.get("id") == event_id:
            set_last_event(
                st,
                event_id,
                "turn_observed",
                "turn_observed",
                turn_observed_at=now_iso(now),
            )
        changed = True
    return changed


def record_probe(st: dict, payload: dict, now: float) -> bool:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or tool_input.get("command") != PROBE_COMMAND:
        return False
    if st["state"] != "armed" or not st["probe"]:
        return False
    st["probe_ran_at"] = now_iso(now)
    return True


def ingest(store: SessionStore, st: dict, source: FixtureSource, now: float) -> bool:
    """Persist-before-ack: journal recv (fsync), save state, then ack the spool file."""
    if st["state"] != "armed":
        return False
    events = source.poll(MAX_PENDING - len(st["pending"]))
    st["counters"]["deferred"] = source.deferred
    changed = False
    for event in events:
        if event.event_id in st["seen"]:
            store.journal("dup", event.event_id)
            st["counters"]["duplicates"] += 1
            set_last_event(st, event.event_id, "duplicate", "duplicate")
            source.ack([event.handle])
            changed = True
            continue
        store.journal("recv", event.event_id)
        st["pending"].append(event.event_id)
        remember_seen(st, event.event_id)
        st["counters"]["received"] += 1
        set_last_event(st, event.event_id, "received", "pending", received_at=now_iso(now))
        store.save(st)
        source.ack([event.handle])
        changed = True
    if source.rejected:
        st["counters"]["rejected"] += source.rejected
        source.rejected = 0
        changed = True
    return changed


def claim_next(
    store: SessionStore, st: dict, gen: int | None, surface: str, now: float
) -> str | None:
    if st["state"] != "armed" or st["surface"] != surface:
        return None
    if surface == "hook" and st["generation"] != gen:
        return None
    if not st["pending"]:
        return None
    return _claim(store, st, surface, now)


def _claim(store: SessionStore, st: dict, surface: str, now: float) -> str | None:
    if st["wakes"]["arm"] >= MAX_WAKES_PER_ARM:
        do_stop(store, st, "ceiling")
        store.save(st)
        return None
    last = st["last_dispatch_at"]
    if last is not None and now - last < COOLDOWN_SECONDS:
        return None
    window = [t for t in st["wakes"]["window"] if now - t < WINDOW_SECONDS]
    if len(window) >= MAX_WAKES_PER_WINDOW:
        st["wakes"]["window"] = window
        return None
    event_id = st["pending"].pop(0)
    store.journal("dispatch", event_id, surface=surface, gen=st["generation"])
    st["counters"]["dispatch_attempted"] += 1
    st["last_dispatch_at"] = now
    st["wakes"]["arm"] += 1
    st["wakes"]["window"] = [*window, now]
    st["dispatched_unobserved"] = [*st["dispatched_unobserved"], event_id][-DISPATCH_HISTORY:]
    set_last_event(
        st, event_id, "dispatch_attempted", "dispatched", dispatch_attempted_at=now_iso(now)
    )
    return event_id


# ---------------------------------------------------------------- output rendering


def _fmt(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render(name: str, pairs: list[tuple[str, object]], trigger: str | None = None) -> str:
    head = " ".join([name, *(f"{key}={_fmt(value)}" for key, value in pairs)])
    if trigger:
        return f"{head}\ntrigger: {trigger}"
    return head


def trigger_line(base: Path, sid: str) -> str:
    return f'python3 "{RECEIVER_PATH}" fixture-emit --data-dir "{base}" --session {sid}'


def status_pairs(st: dict, now: float) -> list[tuple[str, object]]:
    counters = st["counters"]
    alive = lease_live(st.get("lease"), now)
    if alive:
        waiter = "alive"
    elif st.get("last_outcome") == "waiter_expired":
        waiter = "expired"
    else:
        waiter = "none"
    via = st["lease"].get("via") if alive and isinstance(st["lease"], dict) else None
    last = st.get("last_event") if isinstance(st.get("last_event"), dict) else {}
    return [
        ("state", st["state"]),
        ("surface", st["surface"]),
        ("source", "live" if st["live"] is not None else "fixture"),
        ("live_failed", bool(st["live"] and st["live"].get("failed"))),
        ("probe", "on" if st["probe"] else "off"),
        ("rearm", st["rearm"]),
        ("waiter", waiter),
        ("via", via),
        ("gen", st["generation"]),
        ("bind", "hosts" if st["host_pid"] is not None else "terminal"),
        ("host_pid", st["host_pid"]),
        ("channel", "live" if channel_bound(st, st["host_pid"], now) else "none"),
        ("received", counters["received"]),
        ("dispatch_attempted", counters["dispatch_attempted"]),
        ("turn_observed", counters["turn_observed"]),
        ("discarded", counters["discarded"]),
        ("deferred", counters["deferred"]),
        ("rejected", counters["rejected"]),
        ("stale_resets", counters["stale_resets"]),
        ("last_event", last.get("id")),
        ("last_stage", last.get("stage")),
        ("last_outcome", last.get("outcome")),
        ("last_dispatch_at", st["last_dispatch_at"]),
        ("probe_ran_at", st["probe_ran_at"]),
    ]


# ---------------------------------------------------------------- data dir and sessions


def resolve_base(arg: str | None) -> Path | None:
    raw = arg or os.environ.get("CLAUDE_PLUGIN_DATA", "")
    if not raw or not os.path.isabs(raw):
        return None
    return Path(raw)


def disabled(base: Path) -> bool:
    try:
        os.lstat(base / "wake" / "DISABLED")
    except FileNotFoundError:
        return False
    return True


def wake_epoch(wake: Path) -> str | None:
    value = read_json_bounded(wake / "epoch.json", 128)
    if value is not None and not isinstance(value, str):
        raise Refused("bad_epoch")
    return value


def dispatch_allowed(wake: Path, st: dict) -> bool:
    return not disabled(wake.parent) and st["wake_epoch"] == wake_epoch(wake)


def emit_wake(stream, data: bytes) -> bool:
    # Wake frames fit within PIPE_BUF. A full host pipe must not delay stop.
    fd = stream.fileno()
    blocking = os.get_blocking(fd)
    try:
        os.set_blocking(fd, False)
        return os.write(fd, data) == len(data)
    except OSError:
        return False
    finally:
        os.set_blocking(fd, blocking)


def existing_store(base: Path, sid: str) -> SessionStore | None:
    wake = base / "wake"
    for path in (wake, wake / "sessions", wake / "sessions" / sid):
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(info.st_mode):
            raise Refused("symlink")
    return SessionStore(wake, sid)


def ensure_store(base: Path, sid: str) -> SessionStore:
    base.mkdir(parents=True, exist_ok=True)
    ensure_private_dir(base, chmod=False)
    wake = base / "wake"
    ensure_private_dir(wake)
    ensure_private_dir(wake / "sessions")
    ensure_private_dir(wake / "hosts")
    store = SessionStore(wake, sid)
    ensure_private_dir(store.root)
    ensure_private_dir(store.spool)
    return store


def write_host_file(store: SessionStore, sid: str, host: dict) -> None:
    record = {
        "session_id": sid,
        "host_pid": host["pid"],
        "host_start": host["start"],
        "cwd": host["cwd"],
        "at": now_iso(),
    }
    write_private(store.hosts / f"{host['pid']}.json", _encode(record))


def note_command(st: dict, command_name: str | None) -> None:
    if not command_name or st.get("observed_command_name"):
        return
    if OPERATION_NAME_RE.fullmatch(command_name):
        st["observed_command_name"] = command_name


def wait_channel_lease(store: SessionStore, pid: int, seconds: float = 3.0) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        ok = False
        try:
            with store.lock():
                ok = channel_bound(store.load(), pid, time.time())
        except Busy:
            ok = False
        if ok or time.monotonic() >= deadline:
            return ok
        time.sleep(0.1)


def op_listen(
    base: Path, sid: str, tokens: list[str], host: dict | None, command: str | None
) -> str:
    store = ensure_store(base, sid)
    if host is not None:
        write_host_file(store, sid, host)
    parsed = parse_listen_tokens(tokens)
    if parsed is not None and parsed[0] == "channel" and host is not None:
        wait_channel_lease(store, host["pid"])
    now = time.time()
    with bounded_lock(store.wake / "dispatch.lock", fcntl.LOCK_SH), store.lock():
        if disabled(base):
            return render(LINE_LISTEN, [("result", "refused"), ("reason", "disabled")])
        st = store.load()
        epoch = wake_epoch(store.wake)
        if st["wake_epoch"] != epoch:
            do_stop(store, st, "disabled")
            st["wake_epoch"] = epoch
        note_command(st, command)
        result, fields = do_listen(store, st, tokens, host, now)
        store.save(st)
        do_gc(store, now)
    if result == "refused":
        return render(LINE_LISTEN, [("result", "refused"), ("reason", fields["reason"])])
    pairs: list[tuple[str, object]] = [
        ("result", result),
        ("surface", fields["surface"]),
        ("probe", "on" if fields["probe"] else "off"),
        ("rearm", fields["rearm"]),
    ]
    if fields["surface"] == "channel":
        pairs.append(("channel_registration", "unverified"))
    if st["live"] is not None:
        pairs.append(("source", "live"))
    if result == "armed":
        pairs.append(("discarded_before_listen", fields.get("discarded", 0)))
        return render(LINE_LISTEN, pairs, trigger_line(base, sid) if st["live"] is None else None)
    return render(LINE_LISTEN, pairs)


def op_status(base: Path, sid: str, command: str | None) -> str:
    store = existing_store(base, sid)
    if store is None:
        return render(LINE_STATUS, [("state", "idle"), ("waiter", "none")])
    now = time.time()
    with bounded_lock(store.wake / "dispatch.lock", fcntl.LOCK_SH), store.lock():
        st = store.load()
        if st["state"] == "armed" and not dispatch_allowed(store.wake, st):
            do_stop(store, st, "disabled")
            store.save(st)
        before = st.get("observed_command_name")
        note_command(st, command)
        if st.get("observed_command_name") != before:
            store.save(st)
        pairs = status_pairs(st, now)
    trigger = trigger_line(base, sid) if st["state"] == "armed" and st["live"] is None else None
    return render(LINE_STATUS, pairs, trigger)


def op_stop(base: Path, sid: str, command: str | None) -> str:
    store = existing_store(base, sid)
    if store is None:
        return render(LINE_STOP, [("result", "not_armed")])
    with store.lock():
        st = store.load()
        note_command(st, command)
        if st["state"] != "armed":
            store.save(st)
            return render(LINE_STOP, [("result", "not_armed")])
        discarded = do_stop(store, st, "user")
        store.save(st)
    return render(LINE_STOP, [("result", "stopped"), ("discarded", discarded)])


# ---------------------------------------------------------------- hook entry point


def read_payload() -> dict | None:
    fd = sys.stdin.fileno()
    data = bytearray()
    deadline = time.monotonic() + INPUT_DEADLINE
    with selectors.PollSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                return None
            chunk = os.read(fd, MAX_INPUT + 1 - len(data))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > MAX_INPUT:
                return None
    try:
        value = json.loads(bytes(data).decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def resolve_operation(payload: dict) -> str | None:
    name = payload.get("command_name")
    if not isinstance(name, str):
        return None
    if name in COMMANDS:
        return COMMANDS[name]
    prompt = payload.get("prompt")
    if (
        name in BARE_OPERATIONS
        and payload.get("command_source") == "plugin"
        and isinstance(prompt, str)
        and prompt.startswith("/collective-claude-wake-probe:")
    ):
        return name
    return None


def expansion_output(text: str) -> str:
    payload = {
        "hookSpecificOutput": {"hookEventName": "UserPromptExpansion", "additionalContext": text}
    }
    return json.dumps(payload, separators=(",", ":")) + "\n"


def hook_expansion(payload: dict, base: Path, sid: str) -> int:
    operation = resolve_operation(payload)
    if operation is None:
        return 0
    raw_args = payload.get("command_args")
    tokens = raw_args.split() if isinstance(raw_args, str) else []
    command_name = payload.get("command_name")
    command = command_name if isinstance(command_name, str) else None
    if operation == "listen":
        text = op_listen(base, sid, tokens, host_info(payload.get("cwd")), command)
    elif operation == "status":
        text = op_status(base, sid, command)
    else:
        text = op_stop(base, sid, command)
    sys.stdout.write(expansion_output(text))
    sys.stdout.flush()
    return 0


def wait_seconds() -> float:
    raw = os.environ.get("AGENTS_COLLECTIVE_WAIT_SECONDS")
    try:
        value = int(raw) if raw else WAIT_SECONDS
    except ValueError:
        value = WAIT_SECONDS
    return float(min(max(value, 1), WAIT_SECONDS))


def _expire(store: SessionStore, gen: int) -> None:
    with contextlib.suppress(Busy), store.lock():
        st = store.load()
        if st["state"] == "armed" and st["generation"] == gen:
            st["lease"] = None
            st["last_outcome"] = "waiter_expired"
            store.save(st)


def wait_loop(store: SessionStore, gen: int, host: int, deadline: float) -> int:
    live = LiveDelivery()
    try:
        return _wait_loop(store, gen, host, deadline, live)
    finally:
        live.close()


def _wait_loop(store, gen, host, deadline, live):  # noqa: PLR0912
    last_heartbeat = time.time()
    while True:
        if time.monotonic() >= deadline:
            _expire(store, gen)
            return 0
        if os.getppid() == 1 or not pid_alive(host):
            return 0
        try:
            with bounded_lock(store.wake / "dispatch.lock", fcntl.LOCK_SH), store.lock():
                st = store.load()
                if (
                    st["state"] != "armed"
                    or st["generation"] != gen
                    or not dispatch_allowed(store.wake, st)
                ):
                    return 0
                now = time.time()
                dirty = False
                if now - last_heartbeat >= HEARTBEAT_SECONDS and isinstance(st["lease"], dict):
                    st["lease"]["heartbeat_at"] = now
                    last_heartbeat = now
                    dirty = True
                if st["live"] is not None:
                    from a2a_client import Refused as APIRefused

                    try:
                        event_id = live.step(store, st, gen, "hook")
                    except (OSError, ValueError, Refused, APIRefused):
                        st["live"]["failed"] = True
                        st["lease"] = None
                        store.save(st)
                        return 0
                else:
                    dirty = ingest(store, st, make_source("fixture", store), now) or dirty
                    event_id = claim_next(store, st, gen, "hook", now)
                if event_id is not None:
                    st["lease"] = None
                if dirty or event_id is not None:
                    store.save(st)
                if event_id is not None:
                    if st["live"] is not None and (
                        time.monotonic() >= deadline or not pid_alive(host)
                    ):
                        return 0
                    suffix = f" reference={live.reference}" if live.reference else ""
                    sent = emit_wake(sys.stderr, f"{MARKER_EVENT} {event_id}{suffix}\n".encode())
                    return 2 if sent else 0
        except Busy:
            pass
        time.sleep(POLL_SECONDS)


def hook_stop(store: SessionStore, event: str, payload: dict) -> int:
    now = time.time()
    with bounded_lock(store.wake / "dispatch.lock", fcntl.LOCK_SH), store.lock():
        st = store.load()
        changed = False
        if event == "Stop":
            changed = observe_turn(store, st, payload.get("last_assistant_message"), now)
        if (
            st["state"] != "armed"
            or st["surface"] != "hook"
            or not dispatch_allowed(store.wake, st)
        ):
            if changed:
                store.save(st)
            return 0
        if event == "UserPromptSubmit" and st["rearm"] != "stop+prompt":
            return 0
        gen = st["generation"] + 1
        st["generation"] = gen
        host = host_pid()
        st["lease"] = {
            "pid": os.getpid(),
            "start": process_start(os.getpid()),
            "gen": gen,
            "via": event,
            "heartbeat_at": now,
            "host_pid": st["host_pid"],
        }
        store.save(st)
    return wait_loop(store, gen, host, time.monotonic() + wait_seconds())


def hook_record_probe(store: SessionStore, payload: dict) -> int:
    with store.lock():
        st = store.load()
        if record_probe(st, payload, time.time()):
            store.save(st)
    return 0


def hook_session_start(store: SessionStore, payload: dict) -> int:
    host = host_info(payload.get("cwd")) if payload.get("cwd") else None
    with store.lock():
        st = store.load()
        do_session_start(store, st, payload.get("source"), host)
        store.save(st)
    return 0


def hook_session_end(store: SessionStore) -> int:
    with store.lock():
        st = store.load()
        do_close(st)
        store.save(st)
    return 0


def _store_event(store: SessionStore, event: object, payload: dict) -> int:
    if event == "SessionStart":
        return hook_session_start(store, payload)
    if event == "SessionEnd":
        return hook_session_end(store)
    if event in ("Stop", "UserPromptSubmit"):
        return hook_stop(store, str(event), payload)
    if event == "PostToolUse" and payload.get("tool_name") == "Bash":
        return hook_record_probe(store, payload)
    return 0


def run_hook() -> int:
    payload = read_payload()
    if payload is None:
        return 0
    sid = payload.get("session_id")
    if not isinstance(sid, str) or not SESSION_ID_RE.fullmatch(sid):
        return 0
    base = resolve_base(None)
    if base is None or disabled(base):
        return 0
    event = payload.get("hook_event_name")
    if event == "UserPromptExpansion":
        return hook_expansion(payload, base, sid)
    store = existing_store(base, sid)
    if store is None:
        return 0
    return _store_event(store, event, payload)


# ---------------------------------------------------------------- channel server


def read_frame(buffer: bytearray) -> dict | None:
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
        sys.stderr.write("Invalid MCP frame\n")
        sys.stderr.flush()
        return {}
    return message


def _send(message: dict) -> None:
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}, separators=(",", ":")) + "\n")
    sys.stdout.flush()


class ChannelServer:
    """MCP stdio server that emits a fixed channel notification per claimed event.

    No file I/O until a hosts/<walked host pid>.json binding exists. It returns no instructions.
    """

    def __init__(self, base: Path | None) -> None:
        self.wake = base / "wake" if base is not None else None
        self.host = host_pid()
        self.start = process_start(os.getpid())
        self.initialized = False
        self.sid: str | None = None
        self.store: SessionStore | None = None
        self.next_bind = 0.0
        self.next_tick = 0.0
        self.last_heartbeat = 0.0
        self.active = False
        self.live = LiveDelivery()

    def handle(self, message: dict) -> None:
        method = message.get("method")
        if "id" not in message:
            if method == "notifications/initialized":
                self.initialized = True
            return
        request_id = message["id"]
        if type(request_id) not in (str, int):
            sys.stderr.write("Invalid MCP request ID\n")
            sys.stderr.flush()
            return
        if method == "initialize":
            params = message.get("params")
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            if not isinstance(requested, str) or not requested:
                _send({"id": request_id, "error": {"code": -32602, "message": "Invalid params"}})
                return
            chosen = requested if requested in SUPPORTED_PROTOCOLS else FALLBACK_PROTOCOL
            _send(
                {
                    "id": request_id,
                    "result": {
                        "protocolVersion": chosen,
                        "capabilities": {"experimental": {"claude/channel": {}}},
                        "serverInfo": {"name": "agents-collective-events", "version": "0.1.0"},
                    },
                }
            )
        elif method == "ping":
            _send({"id": request_id, "result": {}})
        else:
            _send({"id": request_id, "error": {"code": -32601, "message": "Method not found"}})

    def _refresh_binding(self, now: float) -> None:
        if now < self.next_bind or self.wake is None:
            return
        self.next_bind = now + 1.0
        path = self.wake / "hosts" / f"{self.host}.json"
        sid: str | None = None
        try:
            raw = read_json_bounded(path, 4096)
        except (OSError, Refused):
            raw = None
        if (
            isinstance(raw, dict)
            and isinstance(raw.get("session_id"), str)
            and SESSION_ID_RE.fullmatch(raw["session_id"])
        ):
            sid = raw["session_id"]
        if sid != self.sid:
            self.sid = sid
            self.store = SessionStore(self.wake, sid) if sid else None
            self.last_heartbeat = 0.0

    def tick(self, now: float) -> None:
        if not self.initialized or self.wake is None:
            return
        self._refresh_binding(now)
        if self.store is None or now < self.next_tick:
            return
        if not self.store.root.is_dir():
            self.store = None
            self.sid = None
            return
        self.next_tick = now + (0.25 if self.active else 1.0)
        event_id: str | None = None
        try:
            with bounded_lock(self.wake / "dispatch.lock", fcntl.LOCK_SH), self.store.lock():
                st = self.store.load()
                dirty = False
                if now - self.last_heartbeat >= HEARTBEAT_SECONDS:
                    st["channel"] = {
                        "pid": os.getpid(),
                        "start": self.start,
                        "host_pid": self.host,
                        "heartbeat_at": now,
                    }
                    self.last_heartbeat = now
                    dirty = True
                self.active = (
                    st["state"] == "armed"
                    and st["surface"] == "channel"
                    and dispatch_allowed(self.wake, st)
                )
                if self.active:
                    if st["live"] is not None:
                        from a2a_client import Refused as APIRefused

                        try:
                            event_id = self.live.step(self.store, st, None, "channel")
                        except (OSError, ValueError, Refused, APIRefused):
                            st["live"]["failed"] = True
                            dirty = True
                    else:
                        dirty = (
                            ingest(self.store, st, make_source("fixture", self.store), now) or dirty
                        )
                        event_id = claim_next(self.store, st, None, "channel", now)
                if dirty or event_id is not None:
                    self.store.save(st)
                if event_id is not None:
                    emit_wake(
                        sys.stdout,
                        _encode(
                            {
                                "jsonrpc": "2.0",
                                "method": "notifications/claude/channel",
                                "params": {
                                    "content": f"{MARKER_EVENT} {event_id}",
                                    "meta": {
                                        "event_id": event_id,
                                        **(
                                            {"reference": self.live.reference}
                                            if self.active
                                            and st["live"] is not None
                                            and self.live.reference
                                            else {}
                                        ),
                                    },
                                },
                            }
                        ),
                    )
        except Busy:
            return
        if not self.active or not st["live"] or st["live"].get("failed"):
            self.live.close()

    def close(self) -> None:
        self.live.close()
        if self.store is None or not self.store.root.is_dir():
            return
        with contextlib.suppress(Busy, OSError, Refused), self.store.lock():
            st = self.store.load()
            channel = st.get("channel")
            if isinstance(channel, dict) and channel.get("pid") == os.getpid():
                st["channel"] = None
                self.store.save(st)


def serve_channel(base: Path | None) -> int:
    server = ChannelServer(base)
    buffer = bytearray()
    fd = sys.stdin.fileno()
    selector = selectors.PollSelector()
    selector.register(fd, selectors.EVENT_READ)
    try:
        while True:
            for _key, _mask in selector.select(0.25):
                chunk = os.read(fd, 4096)
                if not chunk:
                    return 0
                buffer.extend(chunk)
                while True:
                    message = read_frame(buffer)
                    if message is None:
                        break
                    server.handle(message)
            server.tick(time.time())
    except ValueError:
        sys.stderr.write("Oversized MCP frame\n")
        sys.stderr.flush()
        return 1
    finally:
        selector.close()
        server.close()


# ---------------------------------------------------------------- terminal commands


def _base_or_refuse(arg: str | None) -> Path | None:
    base = resolve_base(arg)
    if base is None:
        sys.stdout.write("refused bad_data_dir\n")
    return base


def _valid_session(arg: str) -> bool:
    return bool(SESSION_ID_RE.fullmatch(arg))


def cmd_operation(args: argparse.Namespace) -> int:
    base = _base_or_refuse(args.data_dir)
    if base is None:
        return 1
    if disabled(base):
        return 0
    if not _valid_session(args.session):
        refused = render(LINE_LISTEN, [("result", "refused"), ("reason", "bad_session")])
        sys.stdout.write(refused + "\n")
        return 1
    if args.command == "listen":
        text = op_listen(base, args.session, list(args.tokens), None, None)
    elif args.command == "status":
        text = op_status(base, args.session, None)
    else:
        text = op_stop(base, args.session, None)
    sys.stdout.write(text + "\n")
    return 0


def cmd_sessions(args: argparse.Namespace) -> int:
    base = _base_or_refuse(args.data_dir)
    if base is None or disabled(base):
        return 0 if base is not None else 1
    sessions = base / "wake" / "sessions"
    if not sessions.is_dir():
        return 0
    cwd_by_session: dict[str, str] = {}
    hosts = base / "wake" / "hosts"
    if hosts.is_dir():
        for name in os.listdir(hosts):
            with contextlib.suppress(OSError, Refused):
                record = read_json_bounded(hosts / name, 4096)
                if isinstance(record, dict) and isinstance(record.get("session_id"), str):
                    cwd_by_session[record["session_id"]] = str(record.get("cwd"))
    rows = []
    for name in os.listdir(sessions):
        path = sessions / name
        if not SESSION_ID_RE.fullmatch(name) or not path.is_dir() or path.is_symlink():
            continue
        mtime = os.lstat(path).st_mtime
        with contextlib.suppress(OSError, Refused):
            state = read_json_bounded(path / "state.json", STATE_MAX_BYTES)
            if isinstance(state, dict):
                rows.append((mtime, name, str(state.get("state")), state.get("updated_at")))
    for _mtime, name, state_name, updated in sorted(rows, reverse=True)[:20]:
        cwd = cwd_by_session.get(name, "none")
        sys.stdout.write(
            f"AGENTS_COLLECTIVE_SESSIONS session={name} state={state_name} cwd={cwd} "
            f"updated_at={_fmt(updated)}\n"
        )
    return 0


def _emit_refusal(base: Path, args: argparse.Namespace, event_id: str) -> str | None:
    if not _valid_session(args.session):
        return "bad_session"
    store = existing_store(base, args.session)
    if store is None:
        return "no_session"
    if not EVENT_ID_RE.fullmatch(event_id):
        return "bad_id"
    if len(os.listdir(store.spool)) >= MAX_SPOOL:
        return "spool_full"
    if os.path.lexists(store.spool / f"{event_id}.json"):
        return "duplicate_pending"
    return None


def cmd_fixture_emit(args: argparse.Namespace) -> int:  # noqa: PLR0911
    base = _base_or_refuse(args.data_dir)
    if base is None:
        return 1
    if disabled(base):
        return 0
    event_id = args.id if args.id is not None else "evt_" + secrets.token_hex(16)
    if not _valid_session(args.session):
        sys.stdout.write("refused bad_session\n")
        return 1
    store = existing_store(base, args.session)
    if store is None:
        sys.stdout.write("refused no_session\n")
        return 1
    with store.lock():
        if store.load()["live"] is not None:
            sys.stdout.write("refused live_session\n")
            return 1
    ensure_private_dir(store.spool)
    refusal = _emit_refusal(base, args, event_id)
    if refusal is not None:
        sys.stdout.write(f"refused {refusal}\n")
        return 1
    destination = store.spool / f"{event_id}.json"
    tmp = store.root / f".emit-{event_id}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(_encode({"v": 1, "event_id": event_id}))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, destination)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
    fsync_dir(store.spool)
    sys.stdout.write(f"emitted {event_id}\n")
    return 0


def cmd_toggle(args: argparse.Namespace) -> int:
    base = _base_or_refuse(args.data_dir)
    if base is None:
        return 1
    wake = base / "wake"
    base.mkdir(parents=True, exist_ok=True)
    ensure_private_dir(base, chmod=False)
    ensure_private_dir(wake)
    flag = wake / "DISABLED"
    with bounded_lock(wake / "dispatch.lock"):
        if args.command == "disable":
            write_private(wake / "epoch.json", _encode(secrets.token_hex(16)))
            fd = os.open(flag, os.O_CREAT | os.O_WRONLY | NOFOLLOW, 0o600)
            os.close(fd)
            sys.stdout.write("AGENTS_COLLECTIVE_STOP result=disabled\n")
        else:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(flag)
            sys.stdout.write("AGENTS_COLLECTIVE_STATUS state=enabled\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("listen", "status", "stop"):
        item = sub.add_parser(name)
        item.add_argument("--data-dir")
        item.add_argument("--session", required=True)
        item.add_argument("tokens", nargs="*")
        item.set_defaults(handler=cmd_operation)
    sessions = sub.add_parser("sessions")
    sessions.add_argument("--data-dir")
    sessions.set_defaults(handler=cmd_sessions)
    emit = sub.add_parser("fixture-emit")
    emit.add_argument("--data-dir")
    emit.add_argument("--session", required=True)
    emit.add_argument("--id")
    emit.set_defaults(handler=cmd_fixture_emit)
    for name in ("disable", "enable"):
        item = sub.add_parser(name)
        item.add_argument("--data-dir")
        item.set_defaults(handler=cmd_toggle)
    sub.add_parser("hook")
    channel = sub.add_parser("serve-channel")
    channel.add_argument("--data-dir")
    channel.set_defaults(handler=cmd_serve_channel)
    return parser


def cmd_serve_channel(args: argparse.Namespace) -> int:
    base = resolve_base(args.data_dir)
    try:
        return serve_channel(base)
    except (Busy, Refused, OSError):
        sys.stderr.write("channel server stopped\n")
        return 1


def _graceful_stop(_signum: int, _frame: object) -> None:
    raise SystemExit(0)


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list[:1] == ["hook"]:
        try:
            return run_hook()
        except Exception:
            return 0
    if args_list[:1] == ["serve-channel"]:
        signal.signal(signal.SIGTERM, _graceful_stop)
        signal.signal(signal.SIGINT, _graceful_stop)
    parser = build_parser()
    args = parser.parse_args(args_list)
    try:
        return int(args.handler(args))
    except (Busy, Refused, OSError):
        sys.stdout.write("refused internal\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
