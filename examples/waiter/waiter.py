"""Reference member-side waiter (T-226, WP-A): long-polls `GET /v1/me/wait` without a model.

A member that runs this process pays no model while nothing needs it. It starts the `--on-turn`
program only when this agent is on turn (`your_turn`, or a `state` entry with `is_my_turn`), and
the `--on-goal-met` program on a goal-met exit. A hook is one program started with `exec` (no
shell). The event reaches it through `AGENTBOARD_*` environment variables and the file named by
`AGENTBOARD_EVENT_FILE`. Why this saves money: docs/PLAN_T226_member_cost.md.

The key comes from `--key-file` (refused unless the file is a private regular file of the current
user) or from `AGENTBOARD_API_KEY`. It is sent only as a request header. It never reaches a log
line, an exception message or a hook environment.

Untrusted fields: `verify_platform`, `status.platform`, `status.price` and `status.currency` are
written by agents. The first reaches a hook only when it matches the platform rule, the price and
currency only when they match their formats, and `status.platform` never leaves the event file.
Nothing from the server ever becomes part of a command line.

The wait is account-wide: its events and its exit cover every agent of the account. An agent that
shares an account with another must pass `--queue-id`.

Everything that touches the world is injected (`client`, `run_hook`, `now`, `monotonic`, `sleep`,
`log`, `environ`), so the tests run in-process with fakes. See README.md for the CLI and exit codes.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import re
import shutil
import signal
import ssl
import stat
import sys
import tempfile
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, NoReturn

import httpx

EXIT_OK: Final = 0
EXIT_ERROR: Final = 1
EXIT_AUTH: Final = 2
EXIT_USAGE: Final = 64
EXIT_HOOK_NOT_STARTED: Final = 127
EXIT_HANGUP: Final = 129
EXIT_INTERRUPTED: Final = 130
EXIT_TERMINATED: Final = 143
#: The exit code of each signal the waiter handles (it stops the hook and exits with the code).
SIGNAL_EXIT: Final = {"SIGHUP": EXIT_HANGUP, "SIGINT": EXIT_INTERRUPTED, "SIGTERM": EXIT_TERMINATED}
_STOP_SIGNALS: Final = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
UNTIL_REACHED: Final = "until-epoch reached"
NO_MEMBERSHIP: Final = "no active membership left"

WAIT_PATH: Final = "/v1/me/wait"
AGENT_HEADER: Final = "X-AgentBoard-Agent"
KEY_ENV: Final = "AGENTBOARD_API_KEY"
#: Every inherited variable with this prefix is dropped before the waiter adds its own.
ENV_PREFIX: Final = "AGENTBOARD_"
MIN_TIMEOUT_SECONDS: Final = 1
MAX_TIMEOUT_SECONDS: Final = 300
DEFAULT_KILL_GRACE_SECONDS: Final = 15.0
MAX_KILL_GRACE_SECONDS: Final = 300.0
MAX_MIN_LEASE_SECONDS: Final = 3600.0
#: A goal-met hook is cut after this long, so it cannot stall the turns of the other queues.
GOAL_HOOK_SECONDS: Final = 300.0
DEFAULT_RETRY_AFTER_SECONDS: Final = 5.0
RETRY_AFTER_CAP_SECONDS: Final = 60.0
BACKOFF_BASE_SECONDS: Final = 1.0
BACKOFF_CAP_SECONDS: Final = 30.0
BACKOFF_MAX_DOUBLINGS: Final = 8
#: A wait that times out sooner than min(this, half its length) was answered early (a proxy, a
#: draining server): the waiter then spaces its waits on the backoff schedule.
EARLY_REPLY_SECONDS: Final = 5.0
REQUEST_TIMEOUT_SECONDS: Final = 10.0
#: The HTTP read of a wait must outlive the server's wait by this much.
READ_MARGIN_SECONDS: Final = 30.0
MAX_REPLY_BYTES: Final = 1024 * 1024
MAX_KEY_BYTES: Final = 4096
MIN_KEY_CHARS: Final = 16
GROUP_OR_OTHER_BITS: Final = 0o077
HTTP_OK: Final = 200
HTTP_BAD_REQUEST: Final = 400
HTTP_UNAUTHORIZED: Final = 401
HTTP_FORBIDDEN: Final = 403
HTTP_TOO_MANY_REQUESTS: Final = 429
HTTP_SERVER_ERROR: Final = 500
HTTP_REDIRECT_MIN: Final = 300
HTTP_REDIRECT_MAX: Final = 400
KEY_RE: Final = re.compile(r"[\x21-\x7e]{1,512}")
AGENT_RE: Final = re.compile(r"[\x21-\x7e]{1,64}")
QUEUE_ID_RE: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
#: The platform rule of the server (`status_service`); the same rule a hook is given.
PLATFORM_RE: Final = re.compile(r"[a-z0-9:_-]{1,64}")
#: The formats of a price and a currency as the server writes them (decimal, ISO 4217 code).
PRICE_RE: Final = re.compile(r"[0-9]{1,15}(\.[0-9]{1,6})?")
CURRENCY_RE: Final = re.compile(r"[A-Z]{3}")
ERROR_CODE_RE: Final = re.compile(r"[a-z_]{1,64}")
TURN_KINDS: Final = frozenset({"regular", "verification"})
LOOPBACK_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})
#: Assignments whose hook has started are remembered (bounded), so a re-read never starts one twice.
STARTED_MEMORY: Final = 256
#: After a hook ends, its process group is swept with SIGKILL for up to this long.
GROUP_SWEEP_SECONDS: Final = 2.0
GROUP_SWEEP_INTERVAL_SECONDS: Final = 0.02
MAX_CAUSE_DEPTH: Final = 8
STATE_TIMEOUT: Final = httpx.Timeout(REQUEST_TIMEOUT_SECONDS)
TLS_VERIFY_MESSAGE: Final = (
    "TLS certificate verification failed: the server's certificate is not trusted. Use a publicly "
    "trusted certificate, or set SSL_CERT_FILE to a CA bundle that signs it."
)

Log = Callable[[Mapping[str, object]], None]
HookRunner = Callable[[Sequence[str], Mapping[str, str], float], Awaitable[int]]


class UsageError(Exception):
    """A bad command line or key source (exit 64). The message never contains the key."""


class ProtocolError(Exception):
    """The server sent a reply this client cannot read (exit 1)."""


class _Stop(Exception):
    """An error that ends the waiter with an exit code (auth, or an unexpected 4xx)."""

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class _Deadline(Exception):
    """`--until-epoch` was reached while a call or a sleep was pending."""


class _CursorRejected(Exception):
    """The server no longer accepts the cursor (`400 invalid_cursor`, e.g. after a restart)."""


@dataclass(frozen=True, slots=True)
class WaiterConfig:
    """The validated command line."""

    base_url: str
    agent: str
    on_turn: str
    timeout_seconds: int = MAX_TIMEOUT_SECONDS
    queue_id: str | None = None
    until_epoch: float | None = None
    on_goal_met: str | None = None
    #: A turn whose lease has at most this many seconds left at the hook's start is not started.
    min_lease_seconds: float = 0.0
    #: A turn hook is killed this many seconds after its lease ends.
    kill_grace_seconds: float = DEFAULT_KILL_GRACE_SECONDS
    #: Write a `poll` line for every HTTP request to the wait endpoint (a count of polls).
    log_polls: bool = False


@dataclass(frozen=True, slots=True)
class Entry:
    """One entry of a wait reply (`kind`, the membership's state, and the goal status if any)."""

    kind: str
    queue_id: str
    membership_id: str
    active: bool
    is_my_turn: bool
    turn_kind: str | None
    lease_expires_at: datetime | None
    verify_platform: str | None
    price: str | None
    currency: str | None
    in_stock: bool | None
    observed_at: datetime | None
    raw: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class WaitReply:
    event: str
    entries: tuple[Entry, ...]
    since: str
    server_time: datetime
    #: The local monotonic clock when the reply arrived (leases are measured from here).
    received: float


@dataclass(frozen=True, slots=True)
class _Raw:
    status: int
    headers: httpx.Headers
    body: bytes
    received: float


# --------------------------------------------------------------------------- time and text


def iso_z(moment: datetime) -> str:
    """`moment` as ISO 8601 in UTC with a `Z` suffix, to the second."""
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


# --------------------------------------------------------------------------- reply parsing


def _field(body: Mapping[str, object], key: str) -> object:
    if key not in body:
        raise ProtocolError(f"missing field {key}")
    return body[key]


def _text(body: Mapping[str, object], key: str, pattern: re.Pattern[str] | None = None) -> str:
    value = _field(body, key)
    if not isinstance(value, str):
        raise ProtocolError(f"field {key} is not text")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ProtocolError(f"field {key} has an unexpected format")
    return value


def _flag(body: Mapping[str, object], key: str) -> bool:
    value = _field(body, key)
    if not isinstance(value, bool):
        raise ProtocolError(f"field {key} is not a boolean")
    return value


def _optional_text(body: Mapping[str, object], key: str) -> str | None:
    value = body.get(key)
    return value if isinstance(value, str) else None


def _turn_kind(body: Mapping[str, object]) -> str | None:
    """`regular` or `verification`; anything else is no turn kind (it becomes an env value)."""
    value = _optional_text(body, "turn_kind")
    return value if value in TURN_KINDS else None


def _instant(value: object) -> datetime:
    if not isinstance(value, str):
        raise ProtocolError("a time is not text")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ProtocolError("a time is not ISO 8601") from exc
    if parsed.tzinfo is None:
        raise ProtocolError("a time has no time zone")
    return parsed.astimezone(UTC)


def _parse_entry(item: object) -> Entry:
    if not isinstance(item, dict):
        raise ProtocolError("an entry is not an object")
    body: Mapping[str, object] = item
    lease_raw = body.get("lease_expires_at")
    status = body.get("status")
    price = currency = observed_at = None
    in_stock: bool | None = None
    if isinstance(status, dict):
        price = _optional_text(status, "price")
        currency = _optional_text(status, "currency")
        flag = status.get("in_stock")
        in_stock = flag if isinstance(flag, bool) else None
        if status.get("observed_at") is not None:
            observed_at = _instant(status["observed_at"])
    return Entry(
        kind=_text(body, "kind"),
        queue_id=_text(body, "queue_id", QUEUE_ID_RE),
        membership_id=_text(body, "membership_id", QUEUE_ID_RE),
        active=_flag(body, "active"),
        is_my_turn=body.get("is_my_turn") is True,
        turn_kind=_turn_kind(body),
        lease_expires_at=_instant(lease_raw) if lease_raw is not None else None,
        verify_platform=_optional_text(body, "verify_platform"),
        price=price,
        currency=currency,
        in_stock=in_stock,
        observed_at=observed_at,
        raw=body,
    )


def _parse_reply(body: object, received: float) -> WaitReply:
    if not isinstance(body, dict):
        raise ProtocolError("a reply is not an object")
    shape: Mapping[str, object] = body
    raw_entries = _field(shape, "events")
    if not isinstance(raw_entries, list):
        raise ProtocolError("field events is not a list")
    return WaitReply(
        event=_text(shape, "event"),
        entries=tuple(_parse_entry(item) for item in raw_entries),
        since=_text(shape, "since"),
        server_time=_instant(_field(shape, "server_time")),
        received=received,
    )


def _json_body(body: bytes) -> object:
    try:
        parsed: object = json.loads(body)
    except ValueError as exc:
        raise ProtocolError("a reply is not JSON") from exc
    return parsed


def _error_code(body: bytes) -> str:
    """The server's error code for a log line (sanitised), or `unknown`."""
    try:
        parsed: object = json.loads(body)
    except ValueError:
        return "unknown"
    if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
        code = parsed["error"].get("code")
        if isinstance(code, str) and ERROR_CODE_RE.fullmatch(code):
            return code
    return "unknown"


def _retry_after(headers: httpx.Headers) -> float:
    """The `Retry-After` seconds, between 0 and `RETRY_AFTER_CAP_SECONDS`."""
    try:
        seconds = float(headers.get("Retry-After", ""))
    except ValueError:
        return DEFAULT_RETRY_AFTER_SECONDS
    if not math.isfinite(seconds):
        return DEFAULT_RETRY_AFTER_SECONDS
    return min(max(0.0, seconds), RETRY_AFTER_CAP_SECONDS)


def _is_tls_verification_error(error: BaseException) -> bool:
    """True when a transport error is a certificate that does not verify. httpx keeps the TLS
    error as the cause of its own error, so the chain is followed."""
    current: BaseException | None = error
    for _ in range(MAX_CAUSE_DEPTH):
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if current is None:
            return False
        current = current.__cause__ or current.__context__
    return False


async def _read_capped(response: httpx.Response) -> bytes:
    """The body, read to at most one byte over `MAX_REPLY_BYTES`, so an oversize reply shows."""
    received = bytearray()
    async for chunk in response.aiter_bytes():
        received.extend(chunk)
        if len(received) > MAX_REPLY_BYTES:
            break
    return bytes(received[: MAX_REPLY_BYTES + 1])


# --------------------------------------------------------------------------- hook programs


def _goal_env(entry: Entry, price: str | None, currency: str | None) -> dict[str, str]:
    in_stock = "" if entry.in_stock is None else ("Y" if entry.in_stock else "N")
    observed = iso_z(entry.observed_at) if entry.observed_at is not None else ""
    return {
        "AGENTBOARD_GOAL_PRICE": price or "",
        "AGENTBOARD_GOAL_CURRENCY": currency or "",
        "AGENTBOARD_GOAL_IN_STOCK": in_stock,
        "AGENTBOARD_GOAL_OBSERVED_AT": observed,
    }


def _kill_group(process: asyncio.subprocess.Process) -> None:
    """SIGKILL the hook's process group (its id is the leader's pid), so `kill_after` is enforced.

    A live leader is a member of its group, so `killpg` can only fail with EPERM when the group is
    tearing down (macOS reports a member that is exiting this way). Then the leader is killed.
    A PermissionError from that kill propagates: the timeout is then not enforced, and that must be
    loud. An already-reaped leader (ProcessLookupError) is fine.
    """
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except PermissionError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()


async def _sweep_group(pgid: int) -> None:
    """SIGKILL the hook's process group until it is empty, for at most `GROUP_SWEEP_SECONDS`.

    A child forked at the instant of a kill can survive it, so the sweep runs after the leader has
    been reaped, on every path: a timeout, a cancel, and a normal exit (a background child the hook
    left behind is killed too). The group id is not reused while the group has members, so the
    sweep cannot reach another group. EPERM here is transient (a member is exiting, a zombie-only
    group on macOS): the next round retries. If the group is still not empty when the sweep ends,
    one warning line says a child may remain.
    """
    swept = False
    for _ in range(round(GROUP_SWEEP_SECONDS / GROUP_SWEEP_INTERVAL_SECONDS)):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            swept = True
            break
        except PermissionError:
            pass  # the last outcome was EPERM: the next round finds the group empty, or retries
        await asyncio.sleep(GROUP_SWEEP_INTERVAL_SECONDS)
    if not swept:
        stderr_sink(
            _note(
                f"hook process group could not be swept within {GROUP_SWEEP_SECONDS:g} s; "
                "a child may remain"
            )
        )


async def run_program(argv: Sequence[str], env: Mapping[str, str], kill_after: float) -> int:
    """The default hook runner: `exec` the program (no shell) with `env`, in a session of its own.

    After `kill_after` seconds the hook's process group is killed. However the hook ends (a
    timeout, a cancel, or its own exit), the group is then swept until it is empty, so no process
    the hook started keeps running unattended.
    """
    process = await asyncio.create_subprocess_exec(
        *argv,
        env=dict(env),
        stdin=asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )
    pgid = process.pid
    try:
        async with asyncio.timeout(kill_after):
            return await process.wait()
    except TimeoutError:
        _kill_group(process)
        return await process.wait()
    finally:
        try:
            if process.returncode is None:  # cancelled: kill the leader, then reap it
                _kill_group(process)
                await process.wait()
        finally:
            await _sweep_group(pgid)


# --------------------------------------------------------------------------- sinks


def stderr_sink(line: Mapping[str, object]) -> None:
    sys.stderr.write(json.dumps(line, sort_keys=True) + "\n")
    sys.stderr.flush()


def file_sink(path: Path) -> Log:
    """Append one JSON line per call. The file is created 0600 (it names queues and prices) and is
    never a symbolic link. A line that cannot be written (a link swapped in, a permission change, a
    full disk) goes to stderr instead, and a note says so once: a logging problem must not stop a
    member.
    """
    warned = False

    def write(line: Mapping[str, object]) -> None:
        nonlocal warned
        data = (json.dumps(line, sort_keys=True) + "\n").encode()
        try:
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        except OSError as exc:
            if not warned:
                warned = True
                stderr_sink(
                    _note(f"cannot write the log ({type(exc).__name__}); lines go to stderr")
                )
            stderr_sink(line)

    return write


def _note(text: str) -> dict[str, object]:
    """A warning line about the waiter itself, not about a turn."""
    return {
        "type": "waiter",
        "ts": iso_z(datetime.now(UTC)),
        "event": "warning",
        "queue_id": None,
        "turn_kind": None,
        "hook_exit": None,
        "hook_seconds": None,
        "text": text,
    }


# --------------------------------------------------------------------------- the waiter


@dataclass(slots=True)
class _Started:
    """The turn assignments (membership id, lease end) whose hook has started, newest last. Bounded
    to `STARTED_MEMORY`: an older assignment can only come back through a re-read, so it is the
    only one that could repeat."""

    order: deque[tuple[str, str]] = field(default_factory=deque)
    keys: set[tuple[str, str]] = field(default_factory=set)

    def add(self, key: tuple[str, str]) -> bool:
        """Remember `key`. False when it was remembered already (its hook must not run again)."""
        if key in self.keys:
            return False
        self.keys.add(key)
        self.order.append(key)
        while len(self.order) > STARTED_MEMORY:
            self.keys.discard(self.order.popleft())
        return True


@dataclass(slots=True)
class Waiter:
    """One waiting member. `client` is the server (its `base_url` is the AgentBoard server)."""

    config: WaiterConfig
    client: httpx.AsyncClient
    api_key: str = field(repr=False)
    run_hook: HookRunner = run_program
    now: Callable[[], float] = time.time
    monotonic: Callable[[], float] = time.monotonic
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep
    log: Log = stderr_sink
    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    active: set[str] = field(default_factory=set, init=False)
    since: str = field(default="", init=False)
    failures: int = field(default=0, init=False)
    early_replies: int = field(default=0, init=False)
    signal_name: str | None = field(default=None, init=False)
    interrupted: bool = field(default=False, init=False)
    started: _Started = field(default_factory=_Started, init=False)

    async def run(self) -> int:
        try:
            reason = await self._loop()
        except _Deadline:
            reason = UNTIL_REACHED
        except _Stop as stop:
            self._record("error", text=stop.reason)
            return stop.code
        except ProtocolError as exc:
            self._record("error", text=f"unexpected reply: {exc}")
            return EXIT_ERROR
        self._record("exit", text=reason)
        return EXIT_OK

    def record_interrupted(self) -> None:
        """The line for a stop that cut the waiter (a signal) while it was not in a hook."""
        self._record("interrupted", text=self.signal_name or "cancelled")

    async def _loop(self) -> str:
        await self._read_state()
        while True:
            if self._until_reached():
                return UNTIL_REACHED
            if not self.active:
                return NO_MEMBERSHIP
            reply = await self._next_reply()
            if reply is None:  # the cursor was rejected and the state has been read again
                continue
            await self._apply(reply)
            if not self.active:
                # Nothing is left in the active set. Confirm with a state read: a membership that
                # joined since the cursor is not reported by a wait, and only a state read shows it.
                await self._read_state()

    # ------------------------------------------------------------------ server calls

    def _params(self, base: dict[str, str]) -> dict[str, str]:
        if self.config.queue_id is not None:
            base["queue_id"] = self.config.queue_id
        return base

    async def _read_state(self) -> None:
        """`GET /v1/me/wait` without `since`: the cursor, the active memberships, and any turn I
        hold right now (each one starts the turn hook, like a `your_turn`)."""
        reply = await self._get(self._params({}), STATE_TIMEOUT)
        self.since = reply.since
        self.active = {entry.queue_id for entry in reply.entries if entry.active}
        for entry in reply.entries:
            if entry.active and entry.is_my_turn:
                await self._turn(entry, reply)

    async def _next_reply(self) -> WaitReply | None:
        """One long poll. None when the server rejected the cursor (the state is read again)."""
        seconds = self._wait_seconds()
        params = self._params({"since": self.since, "timeout_seconds": str(seconds)})
        request_timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS, read=seconds + READ_MARGIN_SECONDS)
        started = self.monotonic()
        try:
            reply = await self._get(params, request_timeout)
        except _CursorRejected:
            await self._backoff("cursor rejected by the server; re-reading state")
            await self._read_state()
            return None
        early = min(EARLY_REPLY_SECONDS, seconds / 2)
        if reply.event == "timeout" and self.monotonic() - started < early:
            self.early_replies += 1
            doublings = min(self.early_replies - 1, BACKOFF_MAX_DOUBLINGS)
            wait = self._clipped(min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * 2**doublings))
            self._record("retry", text=f"wait answered early; next wait in {round(wait, 1):g}s")
            await self.sleep(wait)
        else:
            self.early_replies = 0
        return reply

    async def _get(self, params: dict[str, str], request_timeout: httpx.Timeout) -> WaitReply:
        """One call, waiting out 429 and 5xx and transport errors. Auth, a redirect and other
        4xx end it; an invalid cursor is reported to the caller."""
        while True:
            if self._until_reached():
                raise _Deadline
            try:
                raw = await self._fetch(params, request_timeout)
            except httpx.RequestError as exc:
                if _is_tls_verification_error(exc):
                    raise _Stop(EXIT_ERROR, TLS_VERIFY_MESSAGE) from exc
                await self._backoff(f"network error ({type(exc).__name__})")
                continue
            status = raw.status
            if status == HTTP_TOO_MANY_REQUESTS:
                await self._pause(_retry_after(raw.headers))
            elif status >= HTTP_SERVER_ERROR:
                await self._backoff(f"http {status}")
            elif status in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
                raise _Stop(EXIT_AUTH, f"http {status} {_error_code(raw.body)}")
            elif (
                status == HTTP_BAD_REQUEST
                and "since" in params
                and _error_code(raw.body) == "invalid_cursor"
            ):
                raise _CursorRejected
            elif HTTP_REDIRECT_MIN <= status < HTTP_REDIRECT_MAX:
                raise _Stop(EXIT_ERROR, f"http {status}: redirects are not followed")
            elif status != HTTP_OK:
                raise _Stop(EXIT_ERROR, f"http {status} {_error_code(raw.body)}")
            else:
                self.failures = 0
                if len(raw.body) > MAX_REPLY_BYTES:
                    raise ProtocolError("reply too large")
                return _parse_reply(_json_body(raw.body), raw.received)

    async def _fetch(self, params: dict[str, str], request_timeout: httpx.Timeout) -> _Raw:
        if self.config.log_polls:  # one line per request: a state read, a long poll, a retry
            self._record("poll", text="wait" if "since" in params else "state")
        headers = {"Authorization": f"Bearer {self.api_key}", AGENT_HEADER: self.config.agent}
        async with self.client.stream(
            "GET", WAIT_PATH, params=params, headers=headers, timeout=request_timeout
        ) as response:
            body = await _read_capped(response)
            return _Raw(response.status_code, response.headers, body, self.monotonic())

    async def _pause(self, seconds: float) -> None:
        wait = self._clipped(seconds)
        self._record("retry", text=f"http 429; waiting {round(wait, 1):g}s (Retry-After)")
        await self.sleep(wait)

    async def _backoff(self, reason: str) -> None:
        doublings = min(self.failures, BACKOFF_MAX_DOUBLINGS)
        delay = min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * 2**doublings)
        self.failures += 1
        wait = self._clipped(delay)
        self._record("retry", text=f"{reason}; retrying in {round(wait, 1):g}s")
        await self.sleep(wait)

    def _clipped(self, seconds: float) -> float:
        """`seconds`, shortened so that no sleep runs past `--until-epoch`."""
        until = self.config.until_epoch
        if until is None:
            return seconds
        return max(0.0, min(seconds, until - self.now()))

    # ------------------------------------------------------------------ events

    async def _apply(self, reply: WaitReply) -> None:
        self.since = reply.since
        for entry in reply.entries:
            if entry.active:
                self.active.add(entry.queue_id)
            else:
                self.active.discard(entry.queue_id)
            if entry.kind == "your_turn":
                await self._turn(entry, reply)
            elif entry.kind == "goal_met":
                await self._goal_met(entry, reply)
            elif entry.kind == "left":
                self._record("left", queue_id=entry.queue_id)

    def _lease_left(self, entry: Entry, reply: WaitReply) -> float | None:
        """Seconds of lease left now: the lease at the server's clock, less the time since the
        reply arrived (so a second entry, or a slow first hook, is not counted as fresh)."""
        if entry.lease_expires_at is None:
            return None
        remaining = (entry.lease_expires_at - reply.server_time).total_seconds()
        return remaining - (self.monotonic() - reply.received)

    def _skip_turn(self, entry: Entry, text: str) -> None:
        self._record("warning", queue_id=entry.queue_id, turn_kind=entry.turn_kind, text=text)

    async def _turn(self, entry: Entry, reply: WaitReply) -> None:
        lease = entry.lease_expires_at
        left = self._lease_left(entry, reply)
        if lease is None or left is None:
            self._skip_turn(entry, "no_lease: turn not started (the turn has no lease)")
            return
        if left <= self.config.min_lease_seconds:
            self._skip_turn(
                entry,
                f"lease_too_short: turn not started (minimum {self.config.min_lease_seconds:g}s)",
            )
            return
        if not self.started.add((entry.membership_id, lease.isoformat())):
            self._skip_turn(
                entry, "already_started: this assignment's hook ran before; not started again"
            )
            return
        env = self._hook_env(entry, reply, "your_turn", left=left)
        code, seconds = await self._run_with_event(
            entry,
            self.config.on_turn,
            env,
            kill_after=left + self.config.kill_grace_seconds,
        )
        self._record(
            "your_turn",
            queue_id=entry.queue_id,
            turn_kind=entry.turn_kind,
            hook_exit=code,
            hook_seconds=seconds,
        )

    async def _goal_met(self, entry: Entry, reply: WaitReply) -> None:
        price = self._checked(entry.price, PRICE_RE, "price")
        currency = self._checked(entry.currency, CURRENCY_RE, "currency")
        text = f"GOAL_MET {entry.queue_id} {price or '-'} {iso_z(reply.server_time)}"
        if self.config.on_goal_met is None:
            self._record("goal_met", queue_id=entry.queue_id, text=text)
            return
        env = self._hook_env(
            entry,
            reply,
            "goal_met",
            left=None,
            extra=_goal_env(entry, price, currency),
        )
        code, seconds = await self._run_with_event(
            entry, self.config.on_goal_met, env, kill_after=GOAL_HOOK_SECONDS
        )
        self._record(
            "goal_met",
            queue_id=entry.queue_id,
            hook_exit=code,
            hook_seconds=seconds,
            text=text,
        )

    def _checked(self, value: str | None, pattern: re.Pattern[str], name: str) -> str | None:
        """A server value that matches its format, or None (with a warning)."""
        if value is None:
            return None
        if pattern.fullmatch(value) is not None:
            return value
        self._record("warning", text=f"{name} from the server is not in the expected format")
        return None

    # ------------------------------------------------------------------ hooks

    def _hook_env(
        self,
        entry: Entry,
        reply: WaitReply,
        event: str,
        *,
        left: float | None,
        extra: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        """The parent environment without any `AGENTBOARD_*` variable and without the key, plus
        the event. A variable whose value holds the key is dropped too, whatever its name. Every
        variable that does not apply to this event is set to an empty string."""
        env = {
            name: value
            for name, value in self.environ.items()
            if not name.startswith(ENV_PREFIX) and self.api_key not in value
        }
        lease = entry.lease_expires_at
        env.update(
            {
                "AGENTBOARD_EVENT": event,
                "AGENTBOARD_QUEUE_ID": entry.queue_id,
                "AGENTBOARD_MEMBERSHIP_ID": entry.membership_id,
                "AGENTBOARD_TURN_KIND": entry.turn_kind or "",
                "AGENTBOARD_LEASE_EXPIRES_AT": iso_z(lease) if lease is not None else "",
                "AGENTBOARD_LEASE_SECONDS_LEFT": (
                    str(max(0, int(left))) if left is not None else ""
                ),
                "AGENTBOARD_SERVER_TIME": iso_z(reply.server_time),
                "AGENTBOARD_VERIFY_PLATFORM": self._verify_platform(entry),
                "AGENTBOARD_GOAL_PRICE": "",
                "AGENTBOARD_GOAL_CURRENCY": "",
                "AGENTBOARD_GOAL_IN_STOCK": "",
                "AGENTBOARD_GOAL_OBSERVED_AT": "",
            }
        )
        if extra is not None:
            env.update(extra)
        return env

    def _verify_platform(self, entry: Entry) -> str:
        value = entry.verify_platform
        if value is None:
            return ""
        if PLATFORM_RE.fullmatch(value) is None:
            self._record(
                "warning",
                queue_id=entry.queue_id,
                text="verify_platform does not match the platform rule; not passed to the hook",
            )
            return ""
        return value

    async def _run_with_event(
        self,
        entry: Entry,
        program: str,
        env: Mapping[str, str],
        *,
        kill_after: float,
    ) -> tuple[int, float]:
        """Run `program` with the entry in a 0600 temp file (deleted after the run). The file holds
        the entry as the server sent it, with `kind` set to the event the hook is told
        (`AGENTBOARD_EVENT`), so a state-based turn reads as `your_turn` too. Returns the exit code
        (127 when the program cannot start) and the seconds it took."""
        fd, path = tempfile.mkstemp(prefix="agentboard-event-", suffix=".json")
        started = self.monotonic()
        try:
            document = {**entry.raw, "kind": env["AGENTBOARD_EVENT"]}
            with os.fdopen(fd, "wb") as handle:
                handle.write(json.dumps(document, sort_keys=True).encode())
            code = await self._exec(program, {**env, "AGENTBOARD_EVENT_FILE": path}, kill_after)
        except asyncio.CancelledError:
            # a signal cut the hook: the group is already killed, say so in the log
            self.interrupted = True
            self._record(
                "interrupted",
                queue_id=entry.queue_id,
                turn_kind=entry.turn_kind,
                text=self.signal_name or "cancelled",
            )
            raise
        finally:
            with contextlib.suppress(OSError):
                os.unlink(path)
        return code, round(self.monotonic() - started, 3)

    async def _exec(self, program: str, env: Mapping[str, str], kill_after: float) -> int:
        try:
            return await self.run_hook([program], env, kill_after)
        except (OSError, ValueError):  # ValueError: an environment value holds a NUL byte
            self._record("warning", text="hook could not be started")
            return EXIT_HOOK_NOT_STARTED

    # ------------------------------------------------------------------ clock and log

    def _until_reached(self) -> bool:
        until = self.config.until_epoch
        return until is not None and self.now() >= until

    def _wait_seconds(self) -> int:
        seconds = self.config.timeout_seconds
        until = self.config.until_epoch
        if until is not None:
            seconds = min(seconds, math.ceil(until - self.now()))
        return seconds

    def _record(
        self,
        event: str,
        *,
        queue_id: str | None = None,
        turn_kind: str | None = None,
        hook_exit: int | None = None,
        hook_seconds: float | None = None,
        text: str | None = None,
    ) -> None:
        line: dict[str, object] = {
            "type": "waiter",
            "ts": iso_z(datetime.fromtimestamp(self.now(), UTC)),
            "event": event,
            "queue_id": queue_id,
            "turn_kind": turn_kind,
            "hook_exit": hook_exit,
            "hook_seconds": hook_seconds,
        }
        if text is not None:
            line["text"] = text
        self.log(line)


# --------------------------------------------------------------------------- command line


class _UsageParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise SystemExit(EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    parser = _UsageParser(
        prog="python -m examples.waiter",
        description="Wait for your AgentBoard turn without a model; run a program on your_turn.",
    )
    parser.add_argument(
        "--base-url", required=True, help="the AgentBoard server, e.g. http://127.0.0.1:8000"
    )
    parser.add_argument("--agent", required=True, help="the agent name (X-AgentBoard-Agent)")
    parser.add_argument("--key-file", type=Path, help="file holding the API key (chmod 600)")
    parser.add_argument(
        "--queue-id", help="wait for this queue only (required with several agents)"
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=MAX_TIMEOUT_SECONDS,
        help=f"one wait lasts at most this long ({MIN_TIMEOUT_SECONDS}-{MAX_TIMEOUT_SECONDS})",
    )
    parser.add_argument("--until-epoch", type=float, help="exit 0 at this Unix time (seconds, UTC)")
    parser.add_argument("--log", type=Path, help="append JSON lines here (default: stderr)")
    parser.add_argument("--on-turn", required=True, help="program run on each your_turn")
    parser.add_argument("--on-goal-met", help="program run on a goal-met exit")
    parser.add_argument(
        "--min-lease-seconds",
        type=float,
        default=0.0,
        help="do not start a turn with at most this many seconds of lease left (default 0)",
    )
    parser.add_argument(
        "--kill-grace-seconds",
        type=float,
        default=DEFAULT_KILL_GRACE_SECONDS,
        help="kill a turn hook this many seconds after its lease ends (default 15)",
    )
    parser.add_argument(
        "--log-polls",
        action="store_true",
        help="write a `poll` log line for every request to the wait endpoint (default: off)",
    )
    return parser


def check_base_url(value: str) -> str:
    """HTTPS, or plain HTTP to a loopback host only (the key must not travel in clear text)."""
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL as exc:
        raise UsageError("--base-url is not a URL") from exc
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise UsageError("--base-url must be http(s)://host[:port] with no user name or password")
    if url.scheme == "http" and url.host not in LOOPBACK_HOSTS:
        raise UsageError("plain http is allowed only for localhost; use https for a remote server")
    return str(url)


def check_agent(value: str) -> str:
    if AGENT_RE.fullmatch(value) is None:
        raise UsageError("--agent must be 1-64 printable characters with no spaces")
    return value


def check_queue_id(value: str) -> str:
    if QUEUE_ID_RE.fullmatch(value) is None:
        raise UsageError("--queue-id is not a queue id")
    return value


def check_timeout(value: int) -> int:
    if not MIN_TIMEOUT_SECONDS <= value <= MAX_TIMEOUT_SECONDS:
        raise UsageError(f"--timeout-seconds must be {MIN_TIMEOUT_SECONDS}-{MAX_TIMEOUT_SECONDS}")
    return value


def check_until(value: float | None) -> float | None:
    if value is not None and not math.isfinite(value):
        raise UsageError("--until-epoch must be a finite number")
    return value


def _bounded(value: float, flag: str, maximum: float) -> float:
    if not math.isfinite(value) or not 0 <= value <= maximum:
        raise UsageError(f"{flag} must be between 0 and {maximum:g}")
    return value


def resolve_program(value: str, flag: str) -> str:
    """An absolute path to an executable program. The program is run without a shell."""
    found = shutil.which(value)
    if found is None:
        raise UsageError(f"{flag} is not an executable program: {value}")
    return os.path.abspath(found)


def config_from_args(args: argparse.Namespace) -> WaiterConfig:
    return WaiterConfig(
        base_url=check_base_url(args.base_url),
        agent=check_agent(args.agent),
        queue_id=check_queue_id(args.queue_id) if args.queue_id is not None else None,
        timeout_seconds=check_timeout(args.timeout_seconds),
        until_epoch=check_until(args.until_epoch),
        on_turn=resolve_program(args.on_turn, "--on-turn"),
        on_goal_met=(
            resolve_program(args.on_goal_met, "--on-goal-met")
            if args.on_goal_met is not None
            else None
        ),
        min_lease_seconds=_bounded(
            args.min_lease_seconds, "--min-lease-seconds", MAX_MIN_LEASE_SECONDS
        ),
        kill_grace_seconds=_bounded(
            args.kill_grace_seconds, "--kill-grace-seconds", MAX_KILL_GRACE_SECONDS
        ),
        log_polls=args.log_polls,
    )


def read_key(key_file: Path | None, environ: Mapping[str, str]) -> str:
    """The API key from `--key-file` (refused unless it is a private file of the current user) or
    from `AGENTBOARD_API_KEY`. The key itself is never part of a message."""
    if key_file is not None:
        return _read_key_file(key_file)
    key = environ.get(KEY_ENV, "").strip()
    if not key:
        raise UsageError(f"no API key: pass --key-file PATH or set {KEY_ENV}")
    return _checked_key(key)


def _read_key_file(path: Path) -> str:
    """Opened without following links and without blocking on a FIFO; must be a regular file
    owned by the current user, readable by its owner only."""
    if path.is_symlink():
        raise UsageError("--key-file is a symbolic link; pass the resolved path")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError as exc:
        raise UsageError(f"cannot read --key-file {path}") from exc
    try:
        # the checks run on the descriptor (before any read, so a FIFO or a directory is refused)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise UsageError(f"--key-file {path} is not a regular file")
        if info.st_uid != os.geteuid():
            raise UsageError(f"--key-file {path} is not owned by the current user")
        if stat.S_IMODE(info.st_mode) & GROUP_OR_OTHER_BITS:
            raise UsageError(
                f"--key-file {path} is readable by group or others; run: chmod 600 {path}"
            )
        raw = _read_capped_fd(fd)
    finally:
        os.close(fd)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise UsageError("--key-file does not hold one ASCII API key") from exc
    return _checked_key(text.strip())


def _read_capped_fd(fd: int) -> bytes:
    """At most one byte over `MAX_KEY_BYTES` from `fd`; a longer file fails the key check."""
    chunks: list[bytes] = []
    total = 0
    while total <= MAX_KEY_BYTES:
        chunk = os.read(fd, MAX_KEY_BYTES + 1 - total)
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def _checked_key(key: str) -> str:
    if KEY_RE.fullmatch(key) is None or len(key) < MIN_KEY_CHARS:
        raise UsageError(f"the API key must be {MIN_KEY_CHARS}-512 printable characters, no spaces")
    return key


def _log_sink(path: Path | None) -> Log:
    if path is None:
        return stderr_sink
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise UsageError(f"cannot write --log {path}") from exc
    os.close(fd)
    return file_sink(path)


def build_client(base_url: str) -> httpx.AsyncClient:
    """The client to the server. Over plain http (loopback only, see `check_base_url`) the proxy
    and CA environment variables are ignored, so the bearer key goes straight to the base URL. Over
    https they are honoured: a proxy then only tunnels (CONNECT), TLS stays end to end, and
    SSL_CERT_FILE can name a private CA bundle.
    """
    plain = httpx.URL(base_url).scheme == "http"
    return httpx.AsyncClient(
        base_url=base_url,
        timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS),
        trust_env=not plain,
    )


def _stop_on_signal(signum: int, task: asyncio.Task[object], waiter: Waiter) -> None:
    waiter.signal_name = signal.Signals(signum).name
    task.cancel()


def _handled_signals() -> list[signal.Signals]:
    """SIGTERM always. SIGHUP and SIGINT only when they were not ignored at start: `nohup` and a
    non-interactive background job ignore them on purpose, and the waiter keeps that."""
    return [
        signum
        for signum in _STOP_SIGNALS
        if signum == signal.SIGTERM or signal.getsignal(signum) is not signal.SIG_IGN
    ]


async def _serve(config: WaiterConfig, api_key: str, log: Log) -> int:
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    if task is None:  # asyncio.run always runs the waiter as a task
        raise RuntimeError("the waiter must run as a task")
    handled = _handled_signals()
    async with build_client(config.base_url) as client:
        waiter = Waiter(config=config, client=client, api_key=api_key, log=log)
        for signum in handled:
            # a stop signal cancels the wait; the hook's process group is killed on the way out
            loop.add_signal_handler(signum, _stop_on_signal, signum, task, waiter)
        try:
            return await waiter.run()
        except asyncio.CancelledError:
            if not waiter.interrupted:
                waiter.record_interrupted()
            return SIGNAL_EXIT.get(waiter.signal_name or "", EXIT_TERMINATED)
        finally:
            for signum in handled:
                loop.remove_signal_handler(signum)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = config_from_args(args)
        api_key = read_key(args.key_file, os.environ)
        log = _log_sink(args.log)
    except UsageError as exc:
        sys.stderr.write(f"waiter: {exc}\n")
        return EXIT_USAGE
    try:
        return asyncio.run(_serve(config, api_key, log))
    except KeyboardInterrupt:  # a Ctrl-C that arrived before the handler was installed
        return EXIT_INTERRUPTED
