# ruff: noqa: PLR2004 - literal seconds, counts and status codes are the expected values here
"""The reference waiter (T-226 WP-A; `examples/waiter/waiter.py`).

Three kinds of test. Most run against the real app in-process (`httpx.ASGITransport`, the same
database fixtures as the wait tests): a turn, a quiet timeout, a turn that arrives during a wait, a
leave, a rejected key, a second agent of one account. The error paths and the goal-met exit use a
scripted stub (`httpx.MockTransport`), because they need replies the real server only makes after a
long corroboration setup. The stub replies are built from the server's own models
(`WaitOut`, `WatchEventOut`), so the stub cannot drift from the wire format. The subprocess tests
run `python -m examples.waiter` against a real local HTTP server, and check signals, file modes and
the proxy behaviour.

Time is fake: `watch_service._clock` / `_sleep` and the waiter's `now` / `sleep` all read one
`FakeTime`, which moves only when something sleeps, so nothing waits in real time. Hooks are a fake
runner that records the argv, the environment and the event file it sees while it "runs".
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import os
import signal
import ssl
import stat
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from examples.waiter.waiter import (
    EXIT_AUTH,
    EXIT_ERROR,
    EXIT_HOOK_NOT_STARTED,
    EXIT_OK,
    EXIT_USAGE,
    GROUP_SWEEP_SECONDS,
    KEY_ENV,
    STARTED_MEMORY,
    TLS_VERIFY_MESSAGE,
    UsageError,
    Waiter,
    WaiterConfig,
    _Started,
    build_client,
    build_parser,
    file_sink,
    main,
    read_key,
    run_program,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api.watch_schemas import WaitOut, WatchEventOut, WatchStatusOut
from agentboard.models.enums import GoalStatus, LeftReason
from agentboard.services import watch_service
from tests.api_harness import (
    GTIN_B,
    Actor,
    build_app,
    force_due,
    force_lease_expired,
    make_actor,
    make_agent_actor,
    membership_id_of,
    publish_body,
    rest_create_queue,
)

REPO = Path(__file__).resolve().parents[1]
EPOCH = 1_800_000_000.0  # the waiter's wall clock starts here (Unix seconds)
SERVER_AT = datetime(2026, 10, 14, 12, 0, tzinfo=UTC)  # the scripted server's clock
LEASE_AT = SERVER_AT + timedelta(minutes=5)  # a regular lease
OBSERVED_AT = datetime(2026, 10, 14, 11, 59, tzinfo=UTC)
WAIT = "/v1/me/wait"
PLATFORM_OK = "bestbuy"
KEY = "abk_test_key_1234567890"
QUEUE = "11111111-2222-3333-4444-555555555555"
MEMBERSHIP = "66666666-7777-8888-9999-000000000000"


class FakeTime:
    """One clock for the server's wait and for the waiter. Time moves only when something sleeps,
    or when a test advances it (a slow hook). Queued `actions` run at the next sleep, which is how a
    change lands while a wait waits. `sleeps` records every sleep, in order."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []
        self.actions: list[Callable[[], Awaitable[object]]] = []

    def clock(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        if self.actions:
            await self.actions.pop(0)()


@pytest.fixture
def fake_time(monkeypatch: pytest.MonkeyPatch) -> FakeTime:
    fake = FakeTime()
    monkeypatch.setattr(watch_service, "_clock", fake.clock)
    monkeypatch.setattr(watch_service, "_sleep", fake.sleep)
    monkeypatch.setattr(watch_service._CONTROL, "shutting_down", False)
    return fake


@dataclass
class HookCall:
    argv: tuple[str, ...]
    env: dict[str, str]
    kill_after: float
    event: dict[str, Any] | None
    event_mode: int | None
    event_path: str | None


@dataclass
class FakeHooks:
    """The hook runner: records each run. `exit_codes` are returned in order (default 0),
    `fail_with` is raised instead (a hook that cannot start), `on_call(index)` runs first."""

    exit_codes: list[int] = field(default_factory=list)
    fail_with: BaseException | None = None
    on_call: Callable[[int], None] | None = None
    calls: list[HookCall] = field(default_factory=list)

    async def __call__(self, argv: Sequence[str], env: Mapping[str, str], kill_after: float) -> int:
        path = env.get("AGENTBOARD_EVENT_FILE")
        event: dict[str, Any] | None = None
        mode: int | None = None
        if path is not None:
            mode = stat.S_IMODE(os.stat(path).st_mode)
            event = json.loads(Path(path).read_text(encoding="utf-8"))
        index = len(self.calls)
        self.calls.append(HookCall(tuple(argv), dict(env), kill_after, event, mode, path))
        if self.on_call is not None:
            self.on_call(index)
        if self.fail_with is not None:
            raise self.fail_with
        return self.exit_codes.pop(0) if self.exit_codes else 0


def env_with_key(key: str) -> dict[str, str]:
    """A parent environment that holds the key under two names: the waiter must drop both."""
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": "/home/test",
        KEY_ENV: key,
        "SOMETHING_ELSE": key,
    }


def make_waiter(
    client: httpx.AsyncClient,
    fake: FakeTime,
    *,
    key: str,
    hooks: FakeHooks,
    log: list[Mapping[str, object]],
    until: float | None = None,
    timeout: int = 50,
    queue_id: str | None = None,
    on_goal_met: str | None = None,
    environ: Mapping[str, str] | None = None,
    agent: str = "default",
    min_lease: float = 0.0,
    grace: float = 15.0,
    log_polls: bool = False,
    sink: Callable[[Mapping[str, object]], None] | None = None,
) -> Waiter:
    config = WaiterConfig(
        base_url="http://test",
        agent=agent,
        on_turn="/bin/hook",
        timeout_seconds=timeout,
        queue_id=queue_id,
        until_epoch=until,
        on_goal_met=on_goal_met,
        min_lease_seconds=min_lease,
        kill_grace_seconds=grace,
        log_polls=log_polls,
    )
    return Waiter(
        config=config,
        client=client,
        api_key=key,
        run_hook=hooks,
        now=lambda: EPOCH + fake.now,
        monotonic=fake.clock,
        sleep=fake.sleep,
        log=sink if sink is not None else log.append,
        environ=environ if environ is not None else env_with_key(key),
    )


def events_of(log: Sequence[Mapping[str, object]]) -> list[object]:
    return [line["event"] for line in log]


def assert_auth_headers(requests: Sequence[httpx.Request], key: str, agent: str) -> None:
    assert requests, "no request was recorded"
    for request in requests:
        assert request.headers["Authorization"] == f"Bearer {key}"
        assert request.headers["X-AgentBoard-Agent"] == agent


# --------------------------------------------------------------------------- real app


@dataclass
class Seen:
    request: httpx.Request
    status: int
    body: bytes


class Recorder(httpx.AsyncBaseTransport):
    """Forwards to the ASGI app and keeps every request and reply."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self.inner = inner
        self.seen: list[Seen] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self.inner.handle_async_request(request)
        body = await response.aread()
        self.seen.append(Seen(request, response.status_code, body))
        return response

    def waits(self) -> list[Seen]:
        return [seen for seen in self.seen if seen.request.url.path == WAIT]


@dataclass
class Served:
    client: httpx.AsyncClient
    recorder: Recorder
    sessions: async_sessionmaker[AsyncSession]


@pytest_asyncio.fixture
async def served(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[Served]:
    app = build_app(db_sessionmaker)
    recorder = Recorder(httpx.ASGITransport(app=app, raise_app_exceptions=False))
    async with httpx.AsyncClient(transport=recorder, base_url="http://test") as client:
        yield Served(client=client, recorder=recorder, sessions=db_sessionmaker)


async def queue_with_two(served: Served) -> tuple[Actor, Actor, str]:
    """Alice creates a queue (she holds the first turn at once), Bob joins it."""
    alice = await make_actor(served.sessions, "alice")
    bob = await make_actor(served.sessions, "bob")
    queue_id = str((await rest_create_queue(served.client, alice)).json()["id"])
    joined = await served.client.post(
        f"/v1/queues/{queue_id}/join", json={"ai_model": "test-model"}, headers=bob.headers
    )
    assert joined.status_code == httpx.codes.CREATED, joined.text
    return alice, bob, queue_id


async def test_a_turn_seen_in_the_state_runs_the_hook_once_with_the_turn_env(
    served: Served, fake_time: FakeTime
) -> None:
    alice = await make_actor(served.sessions, "alice")
    queue_id = str((await rest_create_queue(served.client, alice)).json()["id"])
    membership = await membership_id_of(served.sessions, queue_id, alice.agent_id)
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client,
        fake_time,
        key=alice.api_key,
        hooks=hooks,
        log=log,
        until=EPOCH + 5,
        timeout=5,
        environ=env_with_key(alice.api_key),
    )

    assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.argv == ("/bin/hook",)
    env = call.env
    assert env["AGENTBOARD_EVENT"] == "your_turn"
    assert env["AGENTBOARD_QUEUE_ID"] == queue_id
    assert env["AGENTBOARD_MEMBERSHIP_ID"] == membership
    assert env["AGENTBOARD_TURN_KIND"] == "regular"
    assert env["AGENTBOARD_LEASE_EXPIRES_AT"].endswith("Z")
    assert 0 < int(env["AGENTBOARD_LEASE_SECONDS_LEFT"]) <= 300
    assert env["AGENTBOARD_SERVER_TIME"].endswith("Z")
    # the variables that do not apply are present and empty (set -u in a hook)
    assert env["AGENTBOARD_VERIFY_PLATFORM"] == ""
    assert env["AGENTBOARD_GOAL_PRICE"] == ""
    assert env["AGENTBOARD_GOAL_CURRENCY"] == ""
    assert env["AGENTBOARD_GOAL_IN_STOCK"] == ""
    assert env["AGENTBOARD_GOAL_OBSERVED_AT"] == ""
    # the key reaches neither the variable it came in, nor the other one that holds it
    assert KEY_ENV not in env
    assert "SOMETHING_ELSE" not in env
    assert alice.api_key not in "".join(env.values())
    # the kill timer: the lease plus 15 s, counted on the server clock (about 315 s here)
    assert 290 < call.kill_after <= 315
    # the event file: the entry as JSON, private while the hook runs, gone afterwards
    assert call.event is not None
    assert call.event["kind"] == "your_turn"
    assert call.event["queue_id"] == queue_id
    assert call.event_mode == 0o600
    assert call.event_path is not None
    assert not Path(call.event_path).exists()
    # one log line for the wake, then the exit line; no key anywhere
    assert events_of(log) == ["your_turn", "exit"]
    assert log[0]["hook_exit"] == 0
    assert log[0]["turn_kind"] == "regular"
    assert log[0]["queue_id"] == queue_id
    assert isinstance(log[0]["hook_seconds"], float)
    assert log[1]["text"] == "until-epoch reached"
    assert alice.api_key not in json.dumps(log)
    assert_auth_headers(
        [seen.request for seen in served.recorder.waits()], alice.api_key, "default"
    )


async def test_log_polls_writes_one_poll_line_per_wait_request(
    served: Served, fake_time: FakeTime
) -> None:
    _alice, bob, queue_id = await queue_with_two(served)
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client,
        fake_time,
        key=bob.api_key,
        hooks=FakeHooks(),
        log=log,
        until=EPOCH + 120,
        timeout=50,
        queue_id=queue_id,
        log_polls=True,
    )

    assert await waiter.run() == EXIT_OK

    requests = served.recorder.waits()
    assert len(requests) == 4  # the state read and three long polls
    assert events_of(log) == ["poll"] * 4 + ["exit"]
    assert [line["text"] for line in log[:4]] == ["state", "wait", "wait", "wait"]


async def test_a_quiet_queue_polls_in_turns_of_the_timeout_until_the_deadline(
    served: Served, fake_time: FakeTime
) -> None:
    _alice, bob, queue_id = await queue_with_two(served)
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client,
        fake_time,
        key=bob.api_key,
        hooks=hooks,
        log=log,
        until=EPOCH + 120,
        timeout=50,
        queue_id=queue_id,
    )

    assert await waiter.run() == EXIT_OK

    assert hooks.calls == []
    assert events_of(log) == ["exit"]
    state, *waits = served.recorder.waits()
    # the state call has no cursor; the waits pass the cursor back and shrink to the deadline
    assert state.request.url.params.get("since") is None
    assert [seen.request.url.params["timeout_seconds"] for seen in waits] == ["50", "50", "20"]
    assert all(seen.request.url.params["queue_id"] == queue_id for seen in waits)
    cursors = [json.loads(state.body)["since"]] + [json.loads(seen.body)["since"] for seen in waits]
    sent = [seen.request.url.params["since"] for seen in waits]
    assert sent == cursors[:-1]  # each wait sends the cursor the previous reply gave back
    assert fake_time.now == 120
    assert_auth_headers([seen.request for seen in served.recorder.waits()], bob.api_key, "default")


async def test_an_expired_deadline_exits_before_any_call(
    served: Served, fake_time: FakeTime
) -> None:
    alice = await make_actor(served.sessions, "alice")
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client, fake_time, key=alice.api_key, hooks=hooks, log=log, until=EPOCH - 1
    )

    assert await waiter.run() == EXIT_OK

    assert served.recorder.seen == []
    assert hooks.calls == []
    assert events_of(log) == ["exit"]


async def test_a_turn_that_arrives_during_a_wait_runs_the_hook(
    served: Served, fake_time: FakeTime
) -> None:
    alice, bob, queue_id = await queue_with_two(served)
    bob_membership = await membership_id_of(served.sessions, queue_id, bob.agent_id)
    # Alice's lease ends while Bob waits: the next snapshot rotates the turn to Bob.
    fake_time.actions.append(lambda: force_lease_expired(served.sessions, queue_id))
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client,
        fake_time,
        key=bob.api_key,
        hooks=hooks,
        log=log,
        until=EPOCH + 60,
        timeout=50,
        queue_id=queue_id,
    )

    assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_EVENT"] == "your_turn"
    assert call.env["AGENTBOARD_MEMBERSHIP_ID"] == bob_membership
    assert events_of(log) == ["your_turn", "exit"]
    assert alice.api_key not in json.dumps(log)


async def test_leaving_the_only_queue_exits_zero_with_a_left_line(
    served: Served, fake_time: FakeTime
) -> None:
    _alice, bob, queue_id = await queue_with_two(served)

    async def leave() -> None:
        response = await served.client.post(
            f"/v1/queues/{queue_id}/leave", json={}, headers=bob.headers
        )
        assert response.status_code == httpx.codes.OK, response.text

    fake_time.actions.append(leave)
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client,
        fake_time,
        key=bob.api_key,
        hooks=hooks,
        log=log,
        until=EPOCH + 600,
        timeout=50,
    )

    assert await waiter.run() == EXIT_OK

    assert hooks.calls == []
    assert events_of(log) == ["left", "exit"]
    assert log[0]["queue_id"] == queue_id


async def test_a_rejected_key_exits_2_without_calling_a_hook(
    served: Served, fake_time: FakeTime
) -> None:
    alice = await make_actor(served.sessions, "alice")
    wrong_key = "abk_not_a_real_key_0000000000000000000000"
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client, fake_time, key=wrong_key, hooks=hooks, log=log, until=EPOCH + 60
    )

    assert await waiter.run() == EXIT_AUTH

    assert hooks.calls == []
    assert len(served.recorder.seen) == 1
    assert served.recorder.seen[0].status == httpx.codes.UNAUTHORIZED
    assert events_of(log) == ["error"]
    assert "401" in str(log[0]["text"])
    assert wrong_key not in json.dumps(log)
    assert alice.api_key not in json.dumps(log)


async def test_a_second_agent_of_the_account_starts_only_its_own_turns(
    served: Served, fake_time: FakeTime
) -> None:
    """The wait is account-wide, but a turn is the named agent's: `default` holds one queue and
    `second` holds another; the waiter named `second` runs one hook, for its own queue."""
    alice = await make_actor(served.sessions, "alice")
    second = await make_agent_actor(served.sessions, alice, "second")
    await rest_create_queue(served.client, alice)  # `default` holds the first turn here
    second_queue = str((await rest_create_queue(served.client, second, gtin=GTIN_B)).json()["id"])
    second_membership = await membership_id_of(served.sessions, second_queue, second.agent_id)
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    waiter = make_waiter(
        served.client,
        fake_time,
        key=alice.api_key,
        hooks=hooks,
        log=log,
        until=EPOCH + 5,
        timeout=5,
        agent="second",
    )

    assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_QUEUE_ID"] == second_queue
    assert call.env["AGENTBOARD_MEMBERSHIP_ID"] == second_membership
    assert_auth_headers([seen.request for seen in served.recorder.waits()], alice.api_key, "second")


@pytest.mark.parallel_rounds
async def test_two_waiters_of_one_parallel_batch_each_start_a_verification_session(
    served: Served, fake_time: FakeTime
) -> None:
    """T-235: with three validators two votes decide, so two of them are asked at once. Each of
    the two waiters starts one verification session with the same lease; the third starts none."""
    alice = await make_actor(served.sessions, "alice")
    validators = {n: await make_actor(served.sessions, n) for n in ("bob", "carol", "dave")}
    queue_id = str((await rest_create_queue(served.client, alice)).json()["id"])
    for actor in validators.values():
        joined = await served.client.post(
            f"/v1/queues/{queue_id}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=actor.headers,
        )
        assert joined.status_code == httpx.codes.CREATED, joined.text
    published = await served.client.post(
        f"/v1/queues/{queue_id}/status",
        json=publish_body(platform=PLATFORM_OK),
        headers=alice.headers,
    )
    assert published.status_code == httpx.codes.CREATED, published.text
    await force_due(served.sessions, queue_id)

    started: dict[str, HookCall] = {}
    for name, actor in validators.items():
        fake_time.now = 0.0
        hooks = FakeHooks()
        waiter = make_waiter(
            served.client,
            fake_time,
            key=actor.api_key,
            hooks=hooks,
            log=[],
            until=EPOCH + 5,
            timeout=5,
            environ=env_with_key(actor.api_key),
        )
        assert await waiter.run() == EXIT_OK
        if hooks.calls:
            (call,) = hooks.calls
            started[name] = call

    assert len(started) == 2
    for call in started.values():
        assert call.env["AGENTBOARD_EVENT"] == "your_turn"
        assert call.env["AGENTBOARD_TURN_KIND"] == "verification"
        assert call.env["AGENTBOARD_VERIFY_PLATFORM"] == PLATFORM_OK
    assert len({call.env["AGENTBOARD_LEASE_EXPIRES_AT"] for call in started.values()}) == 1


# --------------------------------------------------------------------------- scripted stub

Reply = Callable[[httpx.Request], httpx.Response]


def _answer(body: WaitOut, status: int = httpx.codes.OK) -> Reply:
    def reply(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body.model_dump(mode="json"))

    return reply


def state(*entries: WatchEventOut) -> Reply:
    return _answer(
        WaitOut(event="state", events=list(entries), since="cursor-state", server_time=SERVER_AT)
    )


def wait_reply(entries: list[WatchEventOut], since: str = "cursor-wait") -> Reply:
    event = entries[0].kind if entries else "timeout"
    return _answer(WaitOut(event=event, events=entries, since=since, server_time=SERVER_AT))


def timeout_reply(fake: FakeTime, *, advance: bool = True) -> Reply:
    """A wait that times out. With `advance`, time moves by the requested timeout, as the real
    wait does; without it, the reply comes back at once (an early reply)."""

    def reply(request: httpx.Request) -> httpx.Response:
        if advance:
            fake.advance(int(request.url.params["timeout_seconds"]))
        body = WaitOut(
            event="timeout",
            events=[],
            since=request.url.params["since"],
            server_time=SERVER_AT,
        )
        return httpx.Response(httpx.codes.OK, json=body.model_dump(mode="json"))

    return reply


def failure(
    status: int, code: str = "rate_limited", headers: dict[str, str] | None = None
) -> Reply:
    def reply(request: httpx.Request) -> httpx.Response:
        body = {"error": {"code": code, "message": "x"}}
        return httpx.Response(status, json=body, headers=headers)

    return reply


def boom(exc: Exception) -> Reply:
    def reply(request: httpx.Request) -> httpx.Response:
        raise exc

    return reply


def entry(
    kind: str,
    *,
    queue: str = "q1",
    membership: str = "m1",
    active: bool = True,
    is_my_turn: bool = False,
    turn_kind: str | None = None,
    lease: datetime | None = None,
    verify_platform: str | None = None,
    status: WatchStatusOut | None = None,
    goal: GoalStatus | None = None,
    left: LeftReason | None = None,
) -> WatchEventOut:
    return WatchEventOut(
        kind=kind,
        queue_id=queue,
        membership_id=membership,
        active=active,
        goal_status=goal,
        goal_reached=True if goal is GoalStatus.MET else None,
        left_reason=left,
        is_my_turn=is_my_turn,
        turn_kind=turn_kind,
        lease_expires_at=lease,
        verify_platform=verify_platform,
        status=status,
        untrusted_fields=["status.platform"] if status is not None else None,
    )


def goal_met_status(**overrides: Any) -> WatchStatusOut:
    fields: dict[str, Any] = {
        "price": "89.99",
        "currency": "USD",
        "in_stock": True,
        "observed_at": OBSERVED_AT,
        "platform": "acme-store",
    }
    fields.update(overrides)
    return WatchStatusOut(**fields)


def scripted(replies: list[Reply]) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    """A client whose server answers `replies` in order; a call past the script fails the test."""
    requests: list[httpx.Request] = []
    queue = list(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if not queue:
            raise AssertionError(f"unexpected request {request.url}")
        return queue.pop(0)(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")
    return client, requests


async def test_every_request_carries_the_key_and_the_agent_name(fake_time: FakeTime) -> None:
    client, requests = scripted([state()])
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=[], agent="shopper")
        assert await waiter.run() == EXIT_OK

    assert_auth_headers(requests, KEY, "shopper")


async def test_a_turn_with_a_hostile_verify_platform_drops_it(fake_time: FakeTime) -> None:
    """The server model accepts any text here; the waiter refuses anything that is not a slug."""
    hostile = "x;rm -rf $HOME  bad"
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    is_my_turn=True,
                    turn_kind="verification",
                    lease=LEASE_AT,
                    verify_platform=hostile,
                )
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_VERIFY_PLATFORM"] == ""
    assert call.env["AGENTBOARD_TURN_KIND"] == "verification"
    assert call.argv == ("/bin/hook",)
    assert hostile not in json.dumps(log)
    assert "warning" in events_of(log)


async def test_a_turn_with_a_valid_verify_platform_passes_it(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    is_my_turn=True,
                    turn_kind="verification",
                    lease=LEASE_AT,
                    verify_platform=PLATFORM_OK,
                )
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_VERIFY_PLATFORM"] == PLATFORM_OK
    assert "warning" not in events_of(log)


async def test_a_state_entry_marked_my_turn_is_handled_as_your_turn(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    queue="q9",
                    membership="m9",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=LEASE_AT,
                )
            ),
            wait_reply(
                [entry("left", queue="q9", membership="m9", active=False, left=LeftReason.LEFT)]
            ),
            state(),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=hooks, log=log)
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_QUEUE_ID"] == "q9"
    assert call.env["AGENTBOARD_MEMBERSHIP_ID"] == "m9"
    assert events_of(log) == ["your_turn", "left", "exit"]


async def test_goal_met_logs_the_goal_line_runs_the_goal_hook_and_exits(
    fake_time: FakeTime,
) -> None:
    client, _ = scripted(
        [
            state(entry("state", active=True)),
            wait_reply(
                [
                    entry(
                        "goal_met",
                        active=False,
                        goal=GoalStatus.MET,
                        left=LeftReason.GOAL_MET,
                        status=goal_met_status(),
                    )
                ]
            ),
            state(),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, on_goal_met="/bin/goal"
        )
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.argv == ("/bin/goal",)
    assert call.env["AGENTBOARD_EVENT"] == "goal_met"
    assert call.env["AGENTBOARD_GOAL_PRICE"] == "89.99"
    assert call.env["AGENTBOARD_GOAL_CURRENCY"] == "USD"
    assert call.env["AGENTBOARD_GOAL_IN_STOCK"] == "Y"
    assert call.env["AGENTBOARD_GOAL_OBSERVED_AT"] == "2026-10-14T11:59:00Z"
    # the goal hook has its own time limit, so it cannot stall the other queues
    assert call.kill_after == 300.0
    # the agent-written platform never reaches the environment, or the log
    assert all("acme-store" not in value for value in call.env.values())
    assert "acme-store" not in json.dumps(log)
    assert events_of(log) == ["goal_met", "exit"]
    assert log[0]["text"] == "GOAL_MET q1 89.99 2026-10-14T12:00:00Z"
    assert log[0]["hook_exit"] == 0


async def test_an_invalid_server_price_or_currency_is_not_passed_on(fake_time: FakeTime) -> None:
    bad = goal_met_status(price="89.99\x00", currency="usd")
    client, _ = scripted(
        [
            state(entry("state", active=True)),
            wait_reply(
                [
                    entry(
                        "goal_met",
                        active=False,
                        goal=GoalStatus.MET,
                        left=LeftReason.GOAL_MET,
                        status=bad,
                    )
                ]
            ),
            state(),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, on_goal_met="/bin/goal"
        )
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_GOAL_PRICE"] == ""
    assert call.env["AGENTBOARD_GOAL_CURRENCY"] == ""
    assert events_of(log) == ["warning", "warning", "goal_met", "exit"]
    assert log[2]["text"] == "GOAL_MET q1 - 2026-10-14T12:00:00Z"


async def test_goal_met_without_a_goal_hook_only_logs(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            state(entry("state", active=True)),
            wait_reply(
                [
                    entry(
                        "goal_met",
                        active=False,
                        goal=GoalStatus.MET,
                        left=LeftReason.GOAL_MET,
                    )
                ]
            ),
            state(),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=hooks, log=log)
        assert await waiter.run() == EXIT_OK

    assert hooks.calls == []
    assert log[0]["text"] == "GOAL_MET q1 - 2026-10-14T12:00:00Z"
    assert log[0]["hook_exit"] is None


async def test_a_429_waits_for_retry_after_then_carries_on(fake_time: FakeTime) -> None:
    client, _ = scripted([failure(429, headers={"Retry-After": "7"}), state()])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_OK

    assert fake_time.now == 7
    assert events_of(log) == ["retry", "exit"]


async def test_a_429_without_a_usable_retry_after_waits_five_seconds(fake_time: FakeTime) -> None:
    client, _ = scripted([failure(429, headers={"Retry-After": "soon"}), state()])
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=[])
        assert await waiter.run() == EXIT_OK

    assert fake_time.now == 5


async def test_a_huge_retry_after_is_capped_at_sixty_seconds(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            state(entry("state", active=True)),
            failure(429, headers={"Retry-After": "86400000"}),
            wait_reply([entry("left", active=False, left=LeftReason.LEFT)]),
            state(),
        ]
    )
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=FakeHooks(), log=log, until=EPOCH + 1000
        )
        assert await waiter.run() == EXIT_OK

    assert fake_time.sleeps == [60.0]
    assert log[0]["text"] == "http 429; waiting 60s (Retry-After)"


async def test_5xx_backs_off_one_two_four_and_resets_after_a_reply(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            failure(500, "internal"),
            failure(503, "unavailable"),
            failure(502, "bad_gateway"),
            state(entry("state", active=True)),
            failure(500, "internal"),
            wait_reply([entry("left", active=False, left=LeftReason.LEFT)]),
            state(),
        ]
    )
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_OK

    # 1, 2 and 4 seconds, then the reply resets the count, so the next failure waits 1 again
    assert fake_time.now == 1 + 2 + 4 + 1
    assert events_of(log) == ["retry", "retry", "retry", "retry", "left", "exit"]


async def test_network_errors_back_off_and_cap_at_thirty_seconds(fake_time: FakeTime) -> None:
    refused = httpx.ConnectError("refused")
    client, _ = scripted([boom(refused)] * 7 + [state()])
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=[])
        assert await waiter.run() == EXIT_OK

    assert fake_time.now == 1 + 2 + 4 + 8 + 16 + 30 + 30


async def test_an_outage_past_the_deadline_exits_zero_within_one_backoff(
    fake_time: FakeTime,
) -> None:
    """The retries are bounded by `--until-epoch`: the sleeps are clipped to it, and no call is
    made once it has passed."""
    client, requests = scripted(
        [state(entry("state", active=True))] + [boom(httpx.ConnectError("down"))] * 4
    )
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=FakeHooks(), log=log, until=EPOCH + 10
        )
        assert await waiter.run() == EXIT_OK

    assert fake_time.sleeps == [1.0, 2.0, 4.0, 3.0]  # the 8 s backoff is clipped to the deadline
    assert len(requests) == 5
    assert events_of(log) == ["retry", "retry", "retry", "retry", "exit"]
    assert log[-1]["text"] == "until-epoch reached"


async def test_a_wait_answered_early_is_spaced_on_the_backoff_schedule(fake_time: FakeTime) -> None:
    """Instant timeouts (a draining server) must not become a hot loop; a normal-length wait resets
    the spacing."""
    client, requests = scripted(
        [
            state(entry("state", active=True)),
            timeout_reply(fake_time, advance=False),
            timeout_reply(fake_time, advance=False),
            timeout_reply(fake_time, advance=False),
            timeout_reply(fake_time),  # a normal wait: fifty seconds, resets the spacing
            timeout_reply(fake_time, advance=False),
            timeout_reply(fake_time),
        ]
    )
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=FakeHooks(), log=log, until=EPOCH + 100
        )
        assert await waiter.run() == EXIT_OK

    assert fake_time.sleeps == [1.0, 2.0, 4.0, 1.0]
    assert len(requests) == 7
    assert events_of(log) == ["retry", "retry", "retry", "retry", "exit"]


async def test_an_invalid_cursor_rereads_the_state_and_carries_on(fake_time: FakeTime) -> None:
    """A restarted server (no pepper) rejects the old cursor: the waiter reads the state again,
    keeps going, and does not exit."""
    client, requests = scripted(
        [
            state(entry("state", active=True)),
            failure(400, "invalid_cursor"),
            state(entry("state", active=True)),
            timeout_reply(fake_time),
        ]
    )
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=FakeHooks(), log=log, until=EPOCH + 5, timeout=5
        )
        assert await waiter.run() == EXIT_OK

    assert len(requests) == 4
    assert requests[2].url.params.get("since") is None  # the re-read has no cursor
    assert requests[3].url.params["since"] == "cursor-state"
    assert fake_time.sleeps == [1.0]
    assert events_of(log) == ["retry", "exit"]


async def test_a_turn_first_seen_on_a_re_read_after_a_rejected_cursor_starts_once(
    fake_time: FakeTime,
) -> None:
    client, _ = scripted(
        [
            state(entry("state", active=True)),
            failure(400, "invalid_cursor"),
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 5, timeout=5
        )
        assert await waiter.run() == EXIT_OK

    assert len(hooks.calls) == 1
    assert events_of(log) == ["retry", "your_turn", "exit"]


async def test_an_unexpected_client_error_exits_1_with_its_code(fake_time: FakeTime) -> None:
    client, _ = scripted([failure(404, "queue_not_found")])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_ERROR

    assert "queue_not_found" in str(log[0]["text"])


async def test_a_redirect_is_not_followed_and_exits_1(fake_time: FakeTime) -> None:
    def redirect(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://elsewhere.test/v1/me/wait"})

    client, requests = scripted([redirect])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_ERROR

    assert len(requests) == 1  # the target of the redirect was never asked
    assert events_of(log) == ["error"]
    assert "redirects are not followed" in str(log[0]["text"])


async def test_an_oversize_reply_exits_1(fake_time: FakeTime) -> None:
    def huge(request: httpx.Request) -> httpx.Response:
        return httpx.Response(httpx.codes.OK, content=b"x" * (2 * 1024 * 1024))

    client, _ = scripted([huge])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_ERROR

    assert events_of(log) == ["error"]
    assert "reply too large" in str(log[0]["text"])


async def test_a_reply_the_client_cannot_read_exits_1(fake_time: FakeTime) -> None:
    def malformed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            httpx.codes.OK,
            json={"event": "state", "events": "not-a-list", "since": "c", "server_time": "x"},
        )

    client, _ = scripted([malformed])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_ERROR

    assert events_of(log) == ["error"]


async def test_a_403_exits_2_like_a_401(fake_time: FakeTime) -> None:
    client, _ = scripted([failure(403, "forbidden")])
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=[])
        assert await waiter.run() == EXIT_AUTH


async def test_a_hook_that_exits_non_zero_is_logged_and_the_waiter_goes_on(
    fake_time: FakeTime,
) -> None:
    client, requests = scripted(
        [
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks(exit_codes=[3])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    assert log[0]["event"] == "your_turn"
    assert log[0]["hook_exit"] == 3
    assert len(requests) == 2  # the waiter waited again after the failed hook
    assert events_of(log) == ["your_turn", "exit"]


async def test_a_hook_that_cannot_start_is_logged_and_the_waiter_goes_on(
    fake_time: FakeTime,
) -> None:
    client, _ = scripted(
        [
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks(fail_with=FileNotFoundError("gone"))
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    assert events_of(log) == ["warning", "your_turn", "exit"]
    assert log[1]["hook_exit"] == EXIT_HOOK_NOT_STARTED
    (call,) = hooks.calls
    assert call.event_path is not None
    assert not Path(call.event_path).exists()


async def test_an_environment_value_the_os_refuses_is_a_hook_that_cannot_start(
    fake_time: FakeTime,
) -> None:
    """An environment value with a NUL byte makes `exec` raise ValueError, not OSError."""
    client, _ = scripted(
        [
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks(fail_with=ValueError("embedded null byte"))
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    assert log[1]["hook_exit"] == EXIT_HOOK_NOT_STARTED


async def test_the_hook_gets_a_kill_time_from_the_lease(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            # 60 s after the server time: killed 75 s after the reply (lease plus 15 s)
            state(
                entry(
                    "state",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=60),
                )
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=[], until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.kill_after == 75.0
    assert call.env["AGENTBOARD_LEASE_SECONDS_LEFT"] == "60"


async def test_the_lease_is_measured_from_receipt_for_a_second_entry_after_a_slow_hook(
    fake_time: FakeTime,
) -> None:
    """Two turns in one reply: the first hook takes 60 s, so the second lease has 15 s left when
    its hook starts, and its kill time follows from that (not from the reply's time)."""
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    queue="qa",
                    membership="ma",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=100),
                ),
                entry(
                    "state",
                    queue="qb",
                    membership="mb",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=75),
                ),
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks(on_call=lambda index: fake_time.advance(60) if index == 0 else None)
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 100)
        assert await waiter.run() == EXIT_OK

    first, second = hooks.calls
    assert first.env["AGENTBOARD_QUEUE_ID"] == "qa"
    assert first.env["AGENTBOARD_LEASE_SECONDS_LEFT"] == "100"
    assert first.kill_after == 115.0
    assert second.env["AGENTBOARD_QUEUE_ID"] == "qb"
    assert second.env["AGENTBOARD_LEASE_SECONDS_LEFT"] == "15"
    assert second.kill_after == 30.0
    assert log[0]["hook_seconds"] == 60.0
    assert events_of(log) == ["your_turn", "your_turn", "exit"]


async def test_an_entry_whose_lease_ended_while_an_earlier_hook_ran_is_skipped(
    fake_time: FakeTime,
) -> None:
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    queue="qa",
                    membership="ma",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=10),
                ),
                entry(
                    "state",
                    queue="qb",
                    membership="mb",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=30),
                ),
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks(on_call=lambda index: fake_time.advance(60) if index == 0 else None)
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 100)
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls  # the late turn never starts a hook
    assert call.env["AGENTBOARD_QUEUE_ID"] == "qa"
    assert events_of(log) == ["your_turn", "warning", "exit"]
    assert str(log[1]["text"]).startswith("lease_too_short")


async def test_a_turn_whose_lease_already_ended_does_not_start(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT - timedelta(seconds=5),
                )
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 1, timeout=1
        )
        assert await waiter.run() == EXIT_OK

    assert hooks.calls == []
    assert events_of(log) == ["warning", "exit"]


async def test_a_turn_with_too_little_lease_for_min_lease_seconds_is_skipped(
    fake_time: FakeTime,
) -> None:
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=20),
                )
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client,
            fake_time,
            key=KEY,
            hooks=hooks,
            log=log,
            until=EPOCH + 1,
            timeout=1,
            min_lease=30,
        )
        assert await waiter.run() == EXIT_OK

    assert hooks.calls == []
    assert str(log[0]["text"]).startswith("lease_too_short")


async def test_the_kill_grace_is_a_flag_not_a_constant(fake_time: FakeTime) -> None:
    client, _ = scripted(
        [
            state(
                entry(
                    "state",
                    is_my_turn=True,
                    turn_kind="regular",
                    lease=SERVER_AT + timedelta(seconds=60),
                )
            ),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=[], until=EPOCH + 1, timeout=1, grace=4
        )
        assert await waiter.run() == EXIT_OK

    assert hooks.calls[0].kill_after == 64.0


async def test_the_environment_of_a_hook_is_the_waiters_not_an_inherited_one(
    fake_time: FakeTime,
) -> None:
    """Every inherited AGENTBOARD_* variable is dropped; the waiter's own are set, and the ones
    that do not apply are empty, so a stale value can never look like a server value."""
    client, _ = scripted(
        [
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    environ = {
        "PATH": "/usr/bin",
        KEY_ENV: KEY,
        "AGENTBOARD_VERIFY_PLATFORM": "stale-platform",
        "AGENTBOARD_GOAL_PRICE": "1.00",
        "AGENTBOARD_OTHER": "left-over",
        "NOTE": "plain",
    }
    async with client:
        waiter = make_waiter(
            client,
            fake_time,
            key=KEY,
            hooks=hooks,
            log=[],
            until=EPOCH + 1,
            timeout=1,
            environ=environ,
        )
        assert await waiter.run() == EXIT_OK

    (call,) = hooks.calls
    assert call.env["AGENTBOARD_VERIFY_PLATFORM"] == ""
    assert call.env["AGENTBOARD_GOAL_PRICE"] == ""
    assert "AGENTBOARD_OTHER" not in call.env
    assert call.env["NOTE"] == "plain"
    assert KEY_ENV not in call.env


# --------------------------------------------------------------------------- command line and key


def write_key(path: Path, text: str, mode: int) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def base_args(key_file: Path) -> list[str]:
    return [
        "--base-url",
        "http://127.0.0.1:8000",
        "--agent",
        "alice",
        "--key-file",
        str(key_file),
        "--on-turn",
        sys.executable,
    ]


def test_a_key_file_readable_by_others_is_refused(tmp_path: Path) -> None:
    key_file = write_key(tmp_path / "key", "abk_test_key_1234567890\n", 0o644)
    with pytest.raises(UsageError, match="readable by group or others"):
        read_key(key_file, {})


def test_a_private_key_file_is_read_and_stripped(tmp_path: Path) -> None:
    key_file = write_key(tmp_path / "key", "abk_test_key_1234567890\n", 0o600)
    assert read_key(key_file, {}) == "abk_test_key_1234567890"


def test_the_key_comes_from_the_environment_when_there_is_no_key_file() -> None:
    assert read_key(None, {KEY_ENV: "abk_env_key_1234567890"}) == "abk_env_key_1234567890"


def test_a_key_shorter_than_sixteen_characters_is_refused(tmp_path: Path) -> None:
    key_file = write_key(tmp_path / "key", "short", 0o600)
    with pytest.raises(UsageError, match="16-512"):
        read_key(key_file, {})
    with pytest.raises(UsageError, match="16-512"):
        read_key(None, {KEY_ENV: "short"})


def test_a_key_file_that_is_a_directory_is_refused(tmp_path: Path) -> None:
    directory = tmp_path / "keydir"
    directory.mkdir()
    with pytest.raises(UsageError, match="not a regular file"):
        read_key(directory, {})


def test_a_key_file_that_is_a_fifo_is_refused_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "key.fifo"
    os.mkfifo(fifo, 0o600)
    with pytest.raises(UsageError, match="not a regular file"):
        read_key(fifo, {})


def test_a_key_file_that_is_a_symlink_is_refused(tmp_path: Path) -> None:
    target = write_key(tmp_path / "real.key", "abk_test_key_1234567890", 0o600)
    link = tmp_path / "link.key"
    link.symlink_to(target)
    with pytest.raises(UsageError, match="symbolic link"):
        read_key(link, {})


def test_a_key_file_owned_by_someone_else_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key_file = write_key(tmp_path / "key", "abk_test_key_1234567890", 0o600)
    monkeypatch.setattr(os, "geteuid", lambda: os.getuid() + 1)
    with pytest.raises(UsageError, match="not owned by the current user"):
        read_key(key_file, {})


def test_a_log_path_that_is_a_symlink_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    target = tmp_path / "elsewhere.jsonl"
    target.write_text("", encoding="utf-8")
    link = tmp_path / "waiter.jsonl"
    link.symlink_to(target)
    assert main([*base_args(key_file), "--log", str(link)]) == EXIT_USAGE


@pytest.mark.parametrize(
    "extra",
    [
        ["--timeout-seconds", "0"],
        ["--timeout-seconds", "301"],
        ["--timeout-seconds", "soon"],
        ["--base-url", "ftp://example.test"],
        ["--base-url", "http://example.test"],
        ["--base-url", "https://user:pass@example.test"],
        ["--queue-id", "has a space"],
        ["--on-turn", "/definitely/not/a/program"],
        ["--on-goal-met", "/definitely/not/a/program"],
        ["--until-epoch", "nan"],
        ["--agent", ""],
        ["--log", "/definitely/not/a/dir/waiter.jsonl"],
        ["--min-lease-seconds", "-1"],
        ["--kill-grace-seconds", "301"],
    ],
)
def test_bad_arguments_exit_64(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: list[str]
) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    # a later duplicate flag wins in argparse, so the bad value overrides the good one; argparse
    # itself exits with SystemExit(64) for a value it cannot parse
    code: int | str | None
    try:
        code = main([*base_args(key_file), *extra])
    except SystemExit as exc:
        code = exc.code
    assert code == EXIT_USAGE


def test_no_key_source_exits_64(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    args = ["--base-url", "http://127.0.0.1:8000", "--agent", "alice", "--on-turn", sys.executable]
    assert main(args) == EXIT_USAGE


def test_a_missing_on_turn_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as caught:
        build_parser().parse_args(["--base-url", "http://127.0.0.1:8000", "--agent", "alice"])
    assert caught.value.code == EXIT_USAGE


def test_a_key_file_with_wrong_mode_is_refused_by_main(tmp_path: Path) -> None:
    key_file = write_key(tmp_path / "key", KEY, 0o644)
    assert main(base_args(key_file)) == EXIT_USAGE


# --------------------------------------------------------------------------- the default runner


async def test_the_default_runner_execs_the_program_without_a_shell(tmp_path: Path) -> None:
    out = tmp_path / "argv.txt"
    literal = "a;b $HOME `id`"
    code = await run_program(
        [
            sys.executable,
            "-c",
            "import sys; open(sys.argv[1], 'w').write(sys.argv[2])",
            str(out),
            literal,
        ],
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        30.0,
    )
    assert code == 0
    assert out.read_text(encoding="utf-8") == literal


async def test_the_default_runner_kills_a_hook_that_outlives_its_timeout() -> None:
    started = time.monotonic()
    code = await run_program(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        0.3,
    )
    assert code == -signal.SIGKILL
    assert time.monotonic() - started < 30


async def test_cancelling_the_waiter_kills_the_hook_so_nothing_runs_unattended(
    tmp_path: Path,
) -> None:
    pid_file = tmp_path / "pid"
    script = "import os, time, sys; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
    task = asyncio.create_task(
        run_program(
            [sys.executable, "-c", script, str(pid_file)],
            {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
            60.0,
        )
    )
    for _ in range(200):
        if pid_file.exists() and pid_file.read_text(encoding="utf-8"):
            break
        await asyncio.sleep(0.05)
    pid = int(pid_file.read_text(encoding="utf-8"))

    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task

    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


# --------------------------------------------------------------------------- stub server and CLI


@dataclass
class StubRequest:
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]


Answer = Callable[[str, dict[str, list[str]]], WaitOut]


class Stub:
    """A real HTTP server on 127.0.0.1 that answers with `answer`, and records each request."""

    def __init__(self, answer: Answer, tls: tuple[Path, Path] | None = None) -> None:
        self.requests: list[StubRequest] = []
        requests = self.requests

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                url = urlsplit(self.path)
                query = parse_qs(url.query)
                requests.append(
                    StubRequest(
                        path=url.path,
                        query=query,
                        headers={key.lower(): value for key, value in self.headers.items()},
                    )
                )
                body = json.dumps(answer(url.path, query).model_dump(mode="json")).encode()
                self.send_response(httpx.codes.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if tls is not None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certfile=tls[0], keyfile=tls[1])
            self.server.socket = context.wrap_socket(
                self.server.socket, server_side=True, do_handshake_on_connect=False
            )
        self.scheme = "https" if tls is not None else "http"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def base_url(self) -> str:
        return f"{self.scheme}://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def turn_then_quiet(queue: str = QUEUE, membership: str = MEMBERSHIP) -> Answer:
    """The first call is a state with my turn; every later wait times out at its own length."""

    def answer(path: str, query: dict[str, list[str]]) -> WaitOut:
        now = datetime.now(UTC)
        if "since" not in query:
            turn = entry(
                "state",
                queue=queue,
                membership=membership,
                is_my_turn=True,
                turn_kind="regular",
                lease=now + timedelta(seconds=300),
            )
            return WaitOut(event="state", events=[turn], since="cursor-1", server_time=now)
        return WaitOut(event="timeout", events=[], since=query["since"][0], server_time=now)

    return answer


def quiet_answer(path: str, query: dict[str, list[str]]) -> WaitOut:
    now = datetime.now(UTC)
    if "since" not in query:
        return WaitOut(event="state", events=[], since="cursor-0", server_time=now)
    return WaitOut(event="timeout", events=[], since=query["since"][0], server_time=now)


def write_hook(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o700)
    return path


def waiter_command(base_url: str, key_file: Path, hook: Path, *extra: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "examples.waiter",
        "--base-url",
        base_url,
        "--agent",
        "shopper",
        "--key-file",
        str(key_file),
        "--on-turn",
        str(hook),
        *extra,
    ]


def waiter_env(tmp_path: Path) -> dict[str, str]:
    """A parent environment that holds the key under a second name, and a marker directory the hook
    can write to. The waiter must not pass the key to the hook."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path),
        "MARKER_DIR": str(tmp_path),
        "OTHER_SECRET_COPY": KEY,
    }


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_main_runs_the_turn_hook_logs_it_and_exits_at_the_deadline(tmp_path: Path) -> None:
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    hook = write_hook(tmp_path / "hook.sh", 'env | sort > "$MARKER_DIR/hook-env.txt"\n')
    log_path = tmp_path / "waiter.jsonl"
    stub = Stub(turn_then_quiet())
    try:
        result = subprocess.run(  # noqa: S603 - a fixed command line, no shell
            waiter_command(
                stub.base_url,
                key_file,
                hook,
                "--log",
                str(log_path),
                "--until-epoch",
                str(time.time() + 6),
            ),
            cwd=REPO,
            env=waiter_env(tmp_path),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        stub.close()

    assert result.returncode == EXIT_OK, result.stderr
    lines = read_jsonl(log_path)
    # the stub answers the waits at once, so the waiter spaces them: `retry` lines in between
    events = [line["event"] for line in lines]
    assert events[0] == "your_turn"
    assert events[-1] == "exit"
    assert set(events[1:-1]) <= {"retry"}
    assert lines[0]["hook_exit"] == 0
    assert lines[0]["turn_kind"] == "regular"
    assert lines[-1]["text"] == "until-epoch reached"
    assert stat.S_IMODE(log_path.stat().st_mode) == 0o600

    hook_env_text = (tmp_path / "hook-env.txt").read_text(encoding="utf-8")
    hook_env = dict(line.split("=", 1) for line in hook_env_text.splitlines() if "=" in line)
    assert hook_env["AGENTBOARD_EVENT"] == "your_turn"
    assert hook_env["AGENTBOARD_QUEUE_ID"] == QUEUE
    assert KEY not in hook_env_text
    assert "OTHER_SECRET_COPY" not in hook_env
    assert KEY not in log_path.read_text(encoding="utf-8")

    first = stub.requests[0]
    assert first.headers["authorization"] == f"Bearer {KEY}"
    assert first.headers["x-agentboard-agent"] == "shopper"


@pytest.mark.parametrize(
    ("sent", "code"), [(signal.SIGTERM, 143), (signal.SIGHUP, 129), (signal.SIGINT, 130)]
)
def test_a_stop_signal_kills_the_hook_group_and_exits_with_its_code(
    tmp_path: Path, sent: signal.Signals, code: int
) -> None:
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    hook = write_hook(tmp_path / "hook.sh", 'echo $$ > "$MARKER_DIR/hook.pid"\nsleep 60\n')
    log_path = tmp_path / "waiter.jsonl"
    stub = Stub(turn_then_quiet())
    proc = subprocess.Popen(  # noqa: S603 - a fixed command line, no shell
        waiter_command(stub.base_url, key_file, hook, "--log", str(log_path)),
        cwd=REPO,
        env=waiter_env(tmp_path),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        preexec_fn=_default_stop_signals,  # noqa: PLW1509 - the test runs no threads of its own
    )
    try:
        hook_pid = int(_wait_for_text(tmp_path / "hook.pid"))
        proc.send_signal(sent)
        assert proc.wait(timeout=30) == code
        assert _group_gone(hook_pid), "the hook's process group survived the stop"
    finally:
        if proc.poll() is None:
            proc.kill()
        stub.close()

    lines = read_jsonl(log_path)
    assert [line["event"] for line in lines] == ["interrupted"]
    assert lines[0]["text"] == sent.name
    assert lines[0]["queue_id"] == QUEUE
    assert lines[0]["turn_kind"] == "regular"


def _default_stop_signals() -> None:
    """Runs in the child before exec. A parent may have ignored SIGINT or SIGHUP: a background job
    of a non-interactive shell does, and so does `nohup`. The waiter then keeps them ignored, as it
    should; this test checks the handling, so it starts the waiter with the default dispositions."""
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)


def _wait_for_text(path: Path, timeout: float = 30.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.read_text(encoding="utf-8").strip():
            return path.read_text(encoding="utf-8").strip()
        time.sleep(0.05)
    raise AssertionError(f"{path} was not written")


def _group_gone(pgid: int, timeout: float = 10.0) -> bool:
    """True once the group has no member. EPERM is a member that is exiting (macOS reports it so
    while the group tears down): not gone yet, so it is polled again within the bound."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        time.sleep(0.05)
    return False


def _running_among(pids: list[int]) -> dict[int, str]:
    """The pids (of `pids`) that still run, with their `ps` state. A zombie has exited and does not
    count: it is dead, only not reaped yet."""
    if not pids:
        return {}
    listing = subprocess.run(  # noqa: S603 - ps with a fixed argument list
        ["ps", "-o", "pid=,stat=", "-p", ",".join(str(pid) for pid in pids)],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    running: dict[int, str] = {}
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) == 2 and not fields[1].startswith("Z"):
            running[int(fields[0])] = fields[1]
    return running


def _all_children_gone(pids: list[int], timeout: float = 10.0) -> dict[int, str]:
    """One bounded wait for every pid to be gone: returns what still runs when the wait ends."""
    deadline = time.monotonic() + timeout
    while True:
        running = _running_among(pids)
        if not running or time.monotonic() >= deadline:
            return running
        time.sleep(0.05)


async def test_proxy_variables_are_ignored_and_the_key_goes_to_the_base_url_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = Stub(quiet_answer)
    proxy = Stub(quiet_answer)
    try:
        for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, proxy.base_url)
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        headers = {"Authorization": f"Bearer {KEY}", "X-AgentBoard-Agent": "shopper"}
        params = {"since": "cursor-x", "timeout_seconds": "1"}
        # the control: a client that trusts the environment does go through the proxy
        async with httpx.AsyncClient(trust_env=True) as trusting:
            await trusting.get(target.base_url + WAIT, params=params, headers=headers)
        assert len(proxy.requests) == 1
        # the waiter's client does not
        async with build_client(target.base_url) as client:
            response = await client.get(WAIT, params=params, headers=headers)
        assert response.status_code == httpx.codes.OK
        assert len(proxy.requests) == 1
        assert len(target.requests) == 1
        assert target.requests[0].headers["authorization"] == f"Bearer {KEY}"
    finally:
        target.close()
        proxy.close()


def test_the_log_is_appended_to_by_each_run_and_keeps_its_mode(tmp_path: Path) -> None:
    """`--log` appends, so several waiters can share one file, and it keeps mode 0600."""
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    hook = write_hook(tmp_path / "hook.sh", "exit 0\n")
    log_path = tmp_path / "waiter.jsonl"
    stub = Stub(quiet_answer)
    try:
        for _ in range(2):
            result = subprocess.run(  # noqa: S603 - a fixed command line, no shell
                waiter_command(
                    stub.base_url,
                    key_file,
                    hook,
                    "--log",
                    str(log_path),
                    "--until-epoch",
                    str(time.time() - 1),
                ),
                cwd=REPO,
                env=waiter_env(tmp_path),
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            assert result.returncode == EXIT_OK, result.stderr
    finally:
        stub.close()
    assert [line["event"] for line in read_jsonl(log_path)] == ["exit", "exit"]
    assert stat.S_IMODE(log_path.stat().st_mode) == 0o600


# ---------------------------------------------------------------------- hook groups and signals


def _pid_gone(pid: int, timeout: float = 10.0) -> bool:
    """True once `pid` no longer exists (a zombie still exists until it is reaped)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


async def test_a_hook_that_exits_normally_leaves_no_child_behind(tmp_path: Path) -> None:
    """A background child the hook left running is killed when the hook ends (the group sweep)."""
    leader_file = tmp_path / "leader.pid"
    child_file = tmp_path / "child.pid"
    hook = write_hook(
        tmp_path / "hook.sh",
        f'echo $$ > "{leader_file}"\nsleep 60 &\necho $! > "{child_file}"\nexit 0\n',
    )
    code = await run_program([str(hook)], {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}, 30.0)
    assert code == 0
    leader = int(leader_file.read_text(encoding="utf-8"))
    child = int(child_file.read_text(encoding="utf-8"))
    assert _group_gone(leader), "a child of the hook survived its normal exit"
    assert _pid_gone(child)


async def test_a_forking_hook_is_swept_so_no_child_survives_its_kill(tmp_path: Path) -> None:
    """The hook forks children as fast as it can and the kill lands in the middle of that. Once the
    hook has ended the group is empty and every child is gone."""
    leader_file = tmp_path / "leader.pid"
    children_file = tmp_path / "children.pid"
    script = (
        "import os, sys, time\n"
        "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
        "out = open(sys.argv[2], 'a', buffering=1)\n"
        "for _ in range(200):\n"
        "    pid = os.fork()\n"
        "    if pid == 0:\n"
        "        time.sleep(60)\n"
        "        os._exit(0)\n"
        "    out.write(f'{pid}\\n')\n"
        "    time.sleep(0.002)\n"
        "time.sleep(60)\n"
    )
    code = await run_program(
        [sys.executable, "-c", script, str(leader_file), str(children_file)],
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        0.4,
    )
    assert code == -signal.SIGKILL
    leader = int(leader_file.read_text(encoding="utf-8"))
    children = [int(line) for line in children_file.read_text(encoding="utf-8").split()]
    assert children, "the hook forked nothing before the kill"
    assert _group_gone(leader), "the hook's process group survived its kill"
    still_running = _all_children_gone(children)
    assert not still_running, f"children survived the kill (pid: state): {still_running}"


def _eperm(pgid: int, sig: int) -> None:
    raise PermissionError(1, "Operation not permitted")


async def test_transient_eperm_from_the_group_kill_is_retried_and_the_exit_code_comes_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """killpg answers EPERM for its first three calls (a member exiting), then works. The hook's
    exit code comes back, and the group (a background child included) ends empty."""
    real_killpg = os.killpg
    calls = {"n": 0}

    def flaky(pgid: int, sig: int) -> None:
        calls["n"] += 1
        if calls["n"] <= 3:
            raise PermissionError(1, "Operation not permitted")
        real_killpg(pgid, sig)

    monkeypatch.setattr(os, "killpg", flaky)
    pid_file = tmp_path / "leader.pid"
    script = (
        "import os, subprocess, sys\n"
        "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
        "subprocess.Popen(['sleep', '60'])\n"
        "sys.exit(3)\n"
    )
    code = await run_program(
        [sys.executable, "-c", script, str(pid_file)],
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        30.0,
    )
    assert code == 3
    assert calls["n"] > 3, "the sweep never retried after EPERM"
    assert _group_gone(int(pid_file.read_text(encoding="utf-8")))


async def test_a_permanent_eperm_ends_the_sweep_in_bounded_time_with_one_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """killpg never works: the sweep stops after GROUP_SWEEP_SECONDS and writes one warning line."""
    monkeypatch.setattr(os, "killpg", _eperm)
    started = time.monotonic()
    code = await run_program(
        [sys.executable, "-c", "pass"],
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        30.0,
    )
    elapsed = time.monotonic() - started
    assert code == 0
    assert GROUP_SWEEP_SECONDS <= elapsed <= GROUP_SWEEP_SECONDS + 5.0, elapsed
    warnings = [
        line for line in capsys.readouterr().err.splitlines() if "could not be swept" in line
    ]
    assert len(warnings) == 1, warnings
    assert "a child may remain" in warnings[0]


async def test_a_timed_out_hook_is_killed_by_the_leader_when_the_group_kill_gives_eperm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The timeout enforces kill_after even when killpg answers EPERM: the leader is killed by
    Process.kill within kill_after plus a small margin."""
    monkeypatch.setattr(os, "killpg", _eperm)
    kill_times: list[float] = []
    real_kill = asyncio.subprocess.Process.kill

    def recording_kill(self: asyncio.subprocess.Process) -> None:
        kill_times.append(time.monotonic())
        real_kill(self)

    monkeypatch.setattr(asyncio.subprocess.Process, "kill", recording_kill)
    started = time.monotonic()
    code = await run_program(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        0.4,
    )
    assert code == -signal.SIGKILL
    assert kill_times, "the leader was never killed"
    assert kill_times[0] - started <= 0.4 + 1.5, kill_times[0] - started


@pytest.mark.parametrize("name", ["HUP", "INT"])
def test_a_stop_signal_ignored_at_start_stays_ignored(tmp_path: Path, name: str) -> None:
    """`nohup` and a non-interactive background job start the waiter with SIGHUP (or SIGINT)
    ignored; it keeps ignoring it. SIGTERM still stops the waiter and its hook."""
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    hook = write_hook(tmp_path / "hook.sh", 'echo $$ > "$MARKER_DIR/hook.pid"\nsleep 60\n')
    log_path = tmp_path / "waiter.jsonl"
    stub = Stub(turn_then_quiet())
    shell = ["/bin/sh", "-c", f'trap "" {name}; exec "$@"', "sh"]
    proc = subprocess.Popen(  # noqa: S603 - a fixed command line, no shell input
        [*shell, *waiter_command(stub.base_url, key_file, hook, "--log", str(log_path))],
        cwd=REPO,
        env=waiter_env(tmp_path),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        hook_pid = int(_wait_for_text(tmp_path / "hook.pid"))
        proc.send_signal(getattr(signal, f"SIG{name}"))
        time.sleep(1.0)
        assert proc.poll() is None, f"SIG{name}, ignored at start, stopped the waiter"
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=30) == 143
        assert _group_gone(hook_pid)
    finally:
        if proc.poll() is None:
            proc.kill()
        stub.close()
    lines = read_jsonl(log_path)
    assert [line["event"] for line in lines] == ["interrupted"]
    assert lines[0]["text"] == "SIGTERM"


# --------------------------------------------------------------------------- logs, TLS, turns


async def test_a_log_that_cannot_be_written_goes_to_stderr_once_and_the_waiter_goes_on(
    tmp_path: Path, fake_time: FakeTime, capsys: pytest.CaptureFixture[str]
) -> None:
    """A symbolic link swapped into the log path after startup is refused (O_NOFOLLOW). The lines
    go to stderr, one note says why, nothing is written through the link, and the waiter goes on."""
    log_path = tmp_path / "waiter.jsonl"
    log_path.write_text("", encoding="utf-8")
    log_path.chmod(0o600)
    target = tmp_path / "elsewhere.txt"
    target.write_text("", encoding="utf-8")
    log_path.unlink()
    log_path.symlink_to(target)
    client, _ = scripted(
        [
            state(entry("state", active=True)),
            wait_reply([entry("left", active=False, left=LeftReason.LEFT)]),
            state(),
        ]
    )
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=FakeHooks(), log=[], sink=file_sink(log_path)
        )
        assert await waiter.run() == EXIT_OK
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [line["event"] for line in lines] == ["warning", "left", "exit"]
    assert "cannot write the log" in lines[0]["text"]
    assert target.read_text(encoding="utf-8") == ""


async def test_a_certificate_that_does_not_verify_is_fatal_without_retries(
    fake_time: FakeTime,
) -> None:
    def untrusted(request: httpx.Request) -> httpx.Response:
        error = httpx.ConnectError("certificate verify failed")
        error.__cause__ = ssl.SSLCertVerificationError("certificate verify failed: self-signed")
        raise error

    client, requests = scripted([untrusted])
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(client, fake_time, key=KEY, hooks=FakeHooks(), log=log)
        assert await waiter.run() == EXIT_ERROR

    assert len(requests) == 1  # no retry loop against a server that is not trusted
    assert events_of(log) == ["error"]
    assert log[0]["text"] == TLS_VERIFY_MESSAGE


def make_certificate(directory: Path) -> tuple[Path, Path]:
    """A self-signed certificate for 127.0.0.1, and its key, as PEM files."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_path = directory / "cert.pem"
    key_path = directory / "key.pem"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_path, key_path


def test_a_certificate_that_does_not_verify_is_a_fatal_error_that_says_so(tmp_path: Path) -> None:
    cert, key = make_certificate(tmp_path)
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    hook = write_hook(tmp_path / "hook.sh", "exit 0\n")
    log_path = tmp_path / "waiter.jsonl"
    stub = Stub(quiet_answer, tls=(cert, key))
    try:
        result = subprocess.run(  # noqa: S603 - a fixed command line, no shell
            waiter_command(stub.base_url, key_file, hook, "--log", str(log_path)),
            cwd=REPO,
            env=waiter_env(tmp_path),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        stub.close()
    assert result.returncode == EXIT_ERROR
    lines = read_jsonl(log_path)
    assert [line["event"] for line in lines] == ["error"]
    assert lines[0]["text"] == TLS_VERIFY_MESSAGE
    assert stub.requests == []  # the handshake failed: no request reached the server


def test_a_private_ca_named_by_ssl_cert_file_is_trusted_over_https(tmp_path: Path) -> None:
    cert, key = make_certificate(tmp_path)
    key_file = write_key(tmp_path / "key", KEY, 0o600)
    hook = write_hook(tmp_path / "hook.sh", "exit 0\n")
    log_path = tmp_path / "waiter.jsonl"
    stub = Stub(quiet_answer, tls=(cert, key))
    try:
        result = subprocess.run(  # noqa: S603 - a fixed command line, no shell
            waiter_command(stub.base_url, key_file, hook, "--log", str(log_path)),
            cwd=REPO,
            env={**waiter_env(tmp_path), "SSL_CERT_FILE": str(cert)},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        stub.close()
    assert result.returncode == EXIT_OK, result.stderr
    assert [line["event"] for line in read_jsonl(log_path)] == ["exit"]
    assert stub.requests
    assert stub.requests[0].headers["authorization"] == f"Bearer {KEY}"


async def test_a_turn_already_started_is_not_started_again_after_a_rejected_cursor(
    fake_time: FakeTime,
) -> None:
    """The hook ran and published nothing; the server then rejects the cursor and the state shows
    the same lease. The assignment must not run a second time."""
    client, requests = scripted(
        [
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            failure(400, "invalid_cursor"),
            state(entry("state", is_my_turn=True, turn_kind="regular", lease=LEASE_AT)),
            timeout_reply(fake_time),
        ]
    )
    hooks = FakeHooks()
    log: list[Mapping[str, object]] = []
    async with client:
        waiter = make_waiter(
            client, fake_time, key=KEY, hooks=hooks, log=log, until=EPOCH + 5, timeout=5
        )
        assert await waiter.run() == EXIT_OK

    assert len(hooks.calls) == 1
    assert len(requests) == 4
    assert events_of(log) == ["your_turn", "retry", "warning", "exit"]
    assert str(log[2]["text"]).startswith("already_started")


def test_the_started_memory_is_bounded_and_forgets_its_oldest_entry() -> None:
    started = _Started()
    assert started.add(("m0", "t0"))
    assert not started.add(("m0", "t0"))
    for index in range(1, STARTED_MEMORY + 1):
        assert started.add((f"m{index}", "t"))
    # the oldest assignment was forgotten to make room; the newest is still remembered
    assert started.add(("m0", "t0"))
    assert not started.add((f"m{STARTED_MEMORY}", "t"))


async def test_a_retried_request_writes_one_poll_line_per_attempt(
    served: Served, fake_time: FakeTime
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503)
        return httpx.Response(
            200, json={"event": "state", "since": "c", "server_time": "x", "events": []}
        )

    log: list[Mapping[str, object]] = []
    async with httpx.AsyncClient(
        base_url="http://test", transport=httpx.MockTransport(handler)
    ) as client:
        waiter = make_waiter(
            client, fake_time, key="k" * 20, hooks=FakeHooks(), log=log, log_polls=True
        )
        await waiter.run()

    assert calls == 2
    assert [line["event"] for line in log if line["event"] == "poll"] == ["poll", "poll"]
