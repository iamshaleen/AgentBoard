"""Demo agent tests (PLAN WP-F): the reference agents run end-to-end against the ASGI app with
the MOCK retailer only, and never touch a non-local network.

Time is not real here: the queue's "interval" (and the ~2 minute verification recheck) is
advanced by `force_due` (the harness helper that makes an IDLE queue due), `sleep` is an
instant coroutine, and the mock shop's price only moves when a test calls `advance()`.

Trust model (DESIGN_ADDENDUM §3): a status is `met` for its own publisher at once, but for every
other member only after an independent *verification turn* by a different agent corroborated it.
The agents therefore act on `goal_status == "met"` only and keep polling on `unverified`.
"""

from __future__ import annotations

import ast
import asyncio
import json
import socket
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from examples.demo_agent import mock_retailer
from examples.demo_agent.agent import (
    AgentBoardError,
    DemoAgent,
    StepResult,
    WebhookReceiver,
    demo_webhook_verification,
)
from examples.demo_agent.mock_retailer import MockRetailerAdapter
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings, get_settings
from agentboard.db import build_engine
from agentboard.models import Base, Membership, StatusUpdate, User, Verification
from agentboard.webhooks import signer
from tests.api_harness import build_app, force_due
from tests.mail_helpers import drain_mail

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

TARGET_MINOR = 24900
TARGET = "249.00"  # the same goal as an exact decimal amount (the demo sends `amount`)
MAX_ROUNDS = 12


class RecordingTransport(httpx.AsyncBaseTransport):
    """Forwards to the in-process ASGI app and records every request the agents make."""

    def __init__(self, app: FastAPI) -> None:
        self._inner = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return await self._inner.handle_async_request(request)


@pytest.fixture(autouse=True)
def _no_real_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Belt and braces: any attempt to open a real outbound connection fails the test."""

    def refuse(self: socket.socket, address: object) -> None:
        raise AssertionError(f"real network access attempted: {address!r}")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def _set_verification_required(monkeypatch: pytest.MonkeyPatch, required: bool) -> None:
    monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "true" if required else "false")
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _verification_off(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Per test (never in conftest, §18.10.10): the scratch-server setting
    `EMAIL_VERIFICATION_REQUIRED=false` the demo README documents. The two email tests below turn
    it back on."""
    _set_verification_required(monkeypatch, False)
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def transport(app: FastAPI) -> RecordingTransport:
    return RecordingTransport(app)


@pytest_asyncio.fixture
async def http(transport: RecordingTransport) -> AsyncGenerator[httpx.AsyncClient, None]:
    async with httpx.AsyncClient(transport=transport, base_url="http://agentboard.test") as client:
        yield client


def make_agents(
    http: httpx.AsyncClient, retailer: MockRetailerAdapter, logs: list[str], count: int = 2
) -> list[DemoAgent]:
    async def instant_sleep(_seconds: float) -> None:
        await asyncio.sleep(0)

    return [
        DemoAgent(
            name=f"agent-{i + 1}",
            client=http,
            retailer=retailer,
            target=TARGET,
            sleep=instant_sleep,
            log=logs.append,
        )
        for i in range(count)
    ]


async def status_count(sessionmaker: async_sessionmaker[AsyncSession], queue_id: str) -> int:
    async with sessionmaker() as session:
        result = await session.execute(
            select(func.count()).select_from(StatusUpdate).where(StatusUpdate.queue_id == queue_id)
        )
        return int(result.scalar_one())


# --------------------------------------------------------------------------- mock retailer
async def test_mock_retailer_is_deterministic_and_price_drops() -> None:
    def sequence(seed: int) -> list[int | None]:
        adapter = MockRetailerAdapter(seed=seed)
        return [adapter.check("gtin:00027242920262").price_minor for _ in range(5)]

    assert sequence(7) == sequence(7)
    prices = [p for p in sequence(7) if p is not None]
    assert prices == sorted(prices, reverse=True)
    assert prices[-1] < prices[0]
    assert sequence(1) != sequence(2)  # the seed matters (jitter)


async def test_mock_retailer_module_has_no_network_imports() -> None:
    tree = ast.parse(Path(mock_retailer.__file__).read_text())
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert imported.isdisjoint(
        {"httpx", "requests", "socket", "urllib", "aiohttp", "http", "ssl", "asyncio"}
    )
    obs = MockRetailerAdapter(seed=0).check("gtin:1")
    assert obs.source_url is not None and ".invalid/" in obs.source_url


# ----------------------------------------------------------------------------- end to end
async def run_phase(
    agents: list[DemoAgent],
    sessionmaker: async_sessionmaker[AsyncSession],
    queue_id: str,
) -> tuple[list[StepResult], list[StepResult]]:
    """One scheduled turn: the queue becomes due, everybody polls once (whoever is assigned
    checks and publishes), then everybody polls again (a read-only sweep)."""
    await force_due(sessionmaker, queue_id)
    first = [await agent.step() for agent in agents]
    second = [await agent.step() for agent in agents]
    # exactly one agent was the checker; nobody else checked; the second sweep is read-only
    assert sum(r.role == "checker" for r in first) == 1
    assert all(r.role == "reader" and r.published_status_id is None for r in second)
    # ...and every agent then saw that one update as the latest
    published = {r.published_status_id for r in first if r.published_status_id}
    assert len(published) == 1
    assert {r.latest_status_id for r in second} == published
    return first, second


def check_goal_price_phase(
    agents: list[DemoAgent],
    checker: DemoAgent,
    step: StepResult,
    second_sweep: list[StepResult],
    phase_name: str,
) -> None:
    """Act only on `met`: the regular publisher trusts its own observation and buys in its own
    step; the other agent only *sees* `unverified` until it takes the verification turn itself
    and publishes an independent observation."""
    assert step.purchased and step.goal_status == "met"
    if phase_name == "regular":
        other = next(a for a in agents if a is not checker)
        assert checker.purchases and not other.purchases
        seen_by_other = second_sweep[agents.index(other)]
        assert seen_by_other.goal_status == "unverified"
        assert seen_by_other.goal_reached is None
        assert not seen_by_other.purchased


async def test_two_agents_one_check_per_interval_and_all_observe(
    http: httpx.AsyncClient,
    transport: RecordingTransport,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    logs: list[str] = []
    retailer = MockRetailerAdapter(seed=3, manual=True)
    agents = make_agents(http, retailer, logs)
    for agent in agents:
        await agent.setup()
    assert agents[0].queue_id == agents[1].queue_id  # ONE queue: the second agent joined it
    queue_id = agents[0].queue_id
    assert queue_id is not None

    prices: list[int] = []
    checkers: list[tuple[str, bool]] = []  # (agent name, was a verification turn)
    # Three shop prices: two above the goal, then one below it. A claim that meets nobody's goal
    # gets no verification turn (§18.3.2); the price below the goal is checked twice (a regular
    # turn and the verification turn the other agent takes ~2 minutes later).
    for price_round in range(3):
        if price_round:
            retailer.advance()
        prices.append(retailer.current_price_minor)
        for phase_name in ("regular", "verification") if price_round == 2 else ("regular",):  # noqa: PLR2004
            first, second = await run_phase(agents, db_sessionmaker, queue_id)
            agent, step = next(
                (a, r) for a, r in zip(agents, first, strict=True) if r.role == "checker"
            )
            checkers.append((agent.name, step.verification_turn))
            assert step.verification_turn == (phase_name == "verification")
            assert step.published_status_id is not None
            if price_round < 2:  # noqa: PLR2004
                # nobody buys before the price met the goal
                assert not any(a.purchases for a in agents)
                assert {r.goal_status for r in first + second} <= {"not_met", "no_status"}
            else:
                check_goal_price_phase(agents, agent, step, second, phase_name)

    # the verification turn goes to a *different* agent than the regular turn it checks
    assert [kind for _, kind in checkers] == [False, False, False, True]
    assert checkers[2][0] != checkers[3][0]
    # three regular visits plus one verification visit, never more, never fewer
    assert retailer.checks_made == len(checkers) == 4  # noqa: PLR2004
    assert await status_count(db_sessionmaker, queue_id) == 4  # noqa: PLR2004
    # the checks were shared out between the members (rotation), not all done by one agent
    assert all(len(agent.published) == 2 for agent in agents)  # noqa: PLR2004
    # every agent observed every published result
    all_published = [sid for agent in agents for sid in agent.published]
    for agent in agents:
        assert set(agent.seen) == set(all_published)
    # mock purchase: exactly once per agent, each only after seeing `met`
    for agent in agents:
        assert len(agent.purchases) == 1
        assert "MOCK PURCHASE" in agent.purchases[0]
    assert sum("MOCK PURCHASE" in line for line in logs) == len(agents)
    assert prices[-1] <= TARGET_MINOR < prices[-2]  # the goal price really needed the drops
    # two accounts only: a lone validator never corroborates (CONSENSUS_MIN_AGREE = 2, §18.11.1),
    # so the last two updates agree but stay unverified; each agent still acts on its own check
    async with db_sessionmaker() as session:
        rows = (
            (
                await session.execute(
                    select(StatusUpdate)
                    .where(StatusUpdate.queue_id == queue_id)
                    .order_by(StatusUpdate.created_at)
                )
            )
            .scalars()
            .all()
        )
    assert [r.verification for r in rows[-2:]] == [Verification.UNVERIFIED] * 2
    assert (rows[-2].consensus_validators, rows[-2].consensus_agree) == (1, 1)
    assert rows[-2].agent_id != rows[-1].agent_id
    # every publish carried an Idempotency-Key and never a lease
    publishes = [
        r for r in transport.requests if r.method == "POST" and r.url.path.endswith("/status")
    ]
    assert len(publishes) == 4  # noqa: PLR2004
    assert all(1 <= len(r.headers["Idempotency-Key"]) <= 64 for r in publishes)  # noqa: PLR2004
    creates = [r for r in transport.requests if r.method == "POST" and r.url.path == "/v1/queues"]
    assert creates
    assert all("lease_seconds" not in json.loads(r.content) for r in creates)


class Lockstep:
    """Round barrier for the demo agents' fake `sleep`: nobody starts step N+1 until every
    still-running agent has finished step N. `run(max_steps=...)` then counts *rounds*, so a
    step budget can no longer be burnt by a fast agent while a slower one is still waiting on
    the DB (with instant sleeps that pace difference decided whether the test passed).
    `on_round` runs once per round, before anyone is released (here: make the queue due and
    now and then drop the shop's price). Agents that are done call `leave()`."""

    def __init__(self, active: int, on_round: Callable[[], Awaitable[None]]) -> None:
        self._active = active
        self._waiting = 0
        self._on_round = on_round
        self._released = asyncio.Event()

    async def sleep(self, _seconds: float) -> None:
        self._waiting += 1
        released = self._released
        if self._waiting >= self._active:
            await self._release()
        else:
            await released.wait()

    async def leave(self) -> None:
        self._active -= 1
        if self._active > 0 and self._waiting >= self._active:
            await self._release()

    async def _release(self) -> None:
        self._waiting = 0
        await self._on_round()
        released, self._released = self._released, asyncio.Event()
        released.set()


async def test_concurrent_run_loops_terminate_with_one_purchase_each(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three agents run their full `run()` loops concurrently on a file-backed SQLite DB (a
    shared in-memory connection cannot host concurrent writers): everyone ends with exactly
    one mock purchase (each only after `met`, i.e. after a verification turn corroborated the
    price or after publishing the goal price itself), every retailer visit was published, and
    nobody lost a turn.

    Deterministic by construction: the agents' requests within a round are concurrent, but the
    rounds themselves are in lockstep (`Lockstep`), so `max_steps` is a round budget that no
    agent can burn faster than the others; the per-minute read limit is lifted because this
    test compresses minutes of polling into milliseconds (a real agent sleeps between polls
    and honours `Retry-After`, which the demo does); and a real-time timeout turns a genuine
    deadlock into a failure instead of a hang."""
    monkeypatch.setattr(get_settings(), "rate_limit_general_read_per_minute", 100_000)
    engine = build_engine(Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'demo.db'}"))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessionmaker = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        app = build_app(sessionmaker)
        logs: list[str] = []
        retailer = MockRetailerAdapter(seed=5, manual=True)
        async with httpx.AsyncClient(
            transport=RecordingTransport(app), base_url="http://agentboard.test"
        ) as http:
            agents = make_agents(http, retailer, logs, count=3)
            await asyncio.gather(*(agent.setup() for agent in agents))  # races on get-or-create
            queue_id = agents[0].queue_id
            assert queue_id is not None
            assert {agent.queue_id for agent in agents} == {queue_id}

            rounds = 0

            async def new_round() -> None:
                nonlocal rounds
                rounds += 1
                if rounds % 2 == 0:  # the shop lowers its price now and then
                    retailer.advance()
                await force_due(sessionmaker, queue_id)

            lockstep = Lockstep(len(agents), new_round)
            for agent in agents:
                agent.sleep = lockstep.sleep

            async def lifecycle(agent: DemoAgent) -> None:
                try:
                    await agent.run(max_steps=60, poll_interval=1)
                finally:
                    await lockstep.leave()  # stop counting me in the rounds
                await agent.leave()  # as the CLI does: a finished agent must stop being assigned

            await asyncio.wait_for(asyncio.gather(*(lifecycle(agent) for agent in agents)), 60)

        assert all(len(agent.purchases) == 1 for agent in agents)
        published = sum(len(agent.published) for agent in agents)
        assert published == retailer.checks_made == await status_count(sessionmaker, queue_id)
        assert not any("refused" in line for line in logs)  # nobody lost a turn
        # R-4 b (T-235): the verification turns ran as parallel batches (`current_assignee_*` is
        # null there), the agents took them from `worker.is_my_turn`, and nobody was charged a miss
        async with sessionmaker() as session:
            consumed = (
                await session.execute(
                    text("SELECT count(*) FROM verification_leases WHERE end_reason = 'published'")
                )
            ).scalar_one()
            misses = (
                await session.execute(
                    select(func.coalesce(func.sum(Membership.consecutive_misses), 0))
                )
            ).scalar_one()
        if get_settings().consensus_parallel_verification:  # on by default; off = serial turns
            assert consumed >= 2  # noqa: PLR2004
        assert misses == 0
    finally:
        await engine.dispose()


async def test_unverified_claims_never_trigger_a_purchase(
    http: httpx.AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """The agent polls on `unverified` and buys only once the server says `met`."""
    logs: list[str] = []
    retailer = MockRetailerAdapter(seed=2, manual=True, start_price_minor=20000)  # below goal
    first, second = make_agents(http, retailer, logs)
    await first.setup()
    await second.setup()
    queue_id = first.queue_id
    assert queue_id is not None

    a = await first.step()  # `first` is the creator, hence the assignee: it publishes
    assert a.published_status_id and a.purchased and a.goal_status == "met"  # its own observation
    b = await second.step()  # `second` only reads: the same update is unverified for it
    assert (b.goal_status, b.goal_reached, b.purchased) == ("unverified", None, False)
    assert "waiting" in b.note
    assert not second.purchases
    b2 = await second.step()
    assert (b2.goal_status, b2.purchased) == ("unverified", False)  # still nothing independent
    # the verification turn: the *other* agent takes it, checks the named platform, publishes
    await force_due(db_sessionmaker, queue_id)
    v = await second.step()
    assert v.role == "checker" and v.verification_turn and v.published_status_id
    assert v.goal_status == "met" and v.purchased
    assert len(second.purchases) == 1 and len(first.purchases) == 1


async def test_verification_turn_checks_the_platform_the_queue_names(
    http: httpx.AsyncClient,
    transport: RecordingTransport,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    first, second = make_agents(
        http, MockRetailerAdapter(seed=2, manual=True, start_price_minor=20000), []
    )
    await first.setup()
    await second.setup()
    assert first.queue_id is not None
    first.platform = "shopa"
    await first.step()  # regular publish on shopa
    second.platform = "shopb"  # my default differs, but the queue asks for shopa
    await force_due(db_sessionmaker, first.queue_id)
    step = await second.step()
    assert step.verification_turn
    publishes = [
        json.loads(r.content)
        for r in transport.requests
        if r.method == "POST" and r.url.path.endswith("/status")
    ]
    assert [p["platform"] for p in publishes] == ["shopa", "shopa"]


async def test_publish_carries_a_fresh_idempotency_key_each_time(
    http: httpx.AsyncClient,
    transport: RecordingTransport,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    first, second = make_agents(
        http, MockRetailerAdapter(seed=2, manual=True, start_price_minor=20000), []
    )
    await first.setup()
    await second.setup()
    assert first.queue_id is not None
    await first.step()
    await force_due(db_sessionmaker, first.queue_id)
    await second.step()
    keys = [
        r.headers["Idempotency-Key"]
        for r in transport.requests
        if r.method == "POST" and r.url.path.endswith("/status")
    ]
    assert len(keys) == 2 and len(set(keys)) == 2  # noqa: PLR2004


async def test_late_joiner_uses_search_and_join_not_a_duplicate_queue(
    http: httpx.AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    logs: list[str] = []
    first, second = make_agents(http, MockRetailerAdapter(seed=1), logs)
    await first.setup()
    await second.setup()
    assert first.queue_id == second.queue_id
    assert any("created=True" in line for line in logs)
    assert any("found queue" in line and "joined=True" in line for line in logs)
    listing = await http.get("/v1/queues", headers={"Authorization": f"Bearer {first.api_key}"})
    assert len(listing.json()["items"]) == 1
    assert listing.json()["items"][0]["members_count"] == 2  # noqa: PLR2004 - two agents


async def test_agent_always_sends_the_gtin(
    http: httpx.AsyncClient, transport: RecordingTransport
) -> None:
    (agent,) = make_agents(http, MockRetailerAdapter(), [], count=1)
    await agent.setup()
    create = next(
        r for r in transport.requests if r.method == "POST" and r.url.path == "/v1/queues"
    )
    assert json.loads(create.content)["identifiers"] == {"gtin": agent.gtin}
    search = next(r for r in transport.requests if r.url.path == "/v1/queues/search")
    assert search.url.params["gtin"] == agent.gtin


async def test_non_assignee_publish_is_refused_and_agent_handles_it(
    http: httpx.AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    logs: list[str] = []
    first, second = make_agents(http, MockRetailerAdapter(seed=1), logs)
    await first.setup()
    await second.setup()
    # the queue is ASSIGNED to `first` (creator); `second` tries to publish anyway
    body = MockRetailerAdapter(seed=1).check("gtin:00027242920262").to_publish_body()
    with pytest.raises(AgentBoardError) as excinfo:
        await second._request("POST", f"/v1/queues/{second.queue_id}/status", json_body=body)
    assert excinfo.value.code == "not_your_turn"
    assert excinfo.value.status == httpx.codes.CONFLICT
    assert first.queue_id is not None
    assert await status_count(db_sessionmaker, first.queue_id) == 0


async def test_rate_limit_retry_after_is_honoured(http: httpx.AsyncClient) -> None:
    (agent,) = make_agents(http, MockRetailerAdapter(), [], count=1)
    await agent.setup()
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    agent.sleep = record
    calls = {"n": 0}
    real_request = http.request

    async def flaky(method: str, url: Any, **kwargs: Any) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"}, json={"error": {}})
        return await real_request(method, url, **kwargs)

    http.request = flaky  # type: ignore[method-assign]
    data = await agent._request("GET", "/v1/me")
    assert data["agent_id"] == agent.agent_id
    assert waits == [7.0]


async def test_agents_only_talk_to_the_asgi_app(
    http: httpx.AsyncClient,
    transport: RecordingTransport,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    logs: list[str] = []
    agents = make_agents(http, MockRetailerAdapter(seed=3, manual=True), logs)
    for agent in agents:
        await agent.setup()
    queue_id = agents[0].queue_id
    assert queue_id is not None
    retailer = agents[0].retailer
    assert isinstance(retailer, MockRetailerAdapter)
    for round_no in range(MAX_ROUNDS):
        if round_no % 2 == 0 and round_no:
            retailer.advance()
        await force_due(db_sessionmaker, queue_id)
        for agent in agents:
            await agent.step()
        if all(agent.purchases for agent in agents):
            break
    assert transport.requests
    assert {r.url.host for r in transport.requests} == {"agentboard.test"}
    assert {r.url.scheme for r in transport.requests} == {"http"}
    assert all(r.url.path.startswith("/v1/") for r in transport.requests)
    # no retailer URL (the mock's `.invalid` host) was ever requested
    assert not any("invalid" in str(r.url) for r in transport.requests)


# ------------------------------------------------------------------------ webhook helpers
async def test_webhook_receiver_verifies_and_dedupes() -> None:
    lines = demo_webhook_verification(log=lambda _line: None)
    assert [line.rsplit("-> ", 1)[1] for line in lines] == [
        "accepted",
        "duplicate",
        "rejected",
        "rejected",
    ]


async def test_webhook_receiver_rejects_wrong_secret_and_missing_header() -> None:
    body = json.dumps({"delivery_id": "d_1"}).encode()
    header = {signer.SIGNATURE_HEADER: signer.sign("whsec_real", body)}
    assert WebhookReceiver("whsec_real").handle(body, header) == "accepted"
    assert WebhookReceiver("whsec_other").handle(body, header) == "rejected"
    assert WebhookReceiver("whsec_real").handle(body, {}) == "rejected"
    stale = {
        signer.SIGNATURE_HEADER: signer.sign("whsec_real", body, timestamp=int(time.time()) - 900)
    }
    assert WebhookReceiver("whsec_real").handle(body, stale) == "rejected"


async def test_webhook_receiver_acts_only_on_the_recipient_block() -> None:
    def body(event: str, goal_reached: bool | None) -> bytes:
        return json.dumps(
            {
                "event": event,
                "delivery_id": "d",
                "recipient": {"goal_reached": goal_reached, "goal_status": "x"},
            }
        ).encode()

    assert WebhookReceiver.should_buy(body("status.published", True)) is True
    assert WebhookReceiver.should_buy(body("status.published", None)) is False  # unverified
    assert WebhookReceiver.should_buy(body("status.published", False)) is False
    assert WebhookReceiver.should_buy(body("status.disputed", True)) is False  # retract


# ------------------------------------------------------------------------------ email verification
async def test_demo_verifies_through_the_outbox(
    app: FastAPI,
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§18.10.9: with `mail_outbox` the bot reads its verification mail from the server's outbox
    directory and confirms it, so its first join is not refused."""
    _set_verification_required(monkeypatch, True)
    outbox = Path(app.state.mail.mailer.directory)
    logs: list[str] = []
    (agent,) = make_agents(http, MockRetailerAdapter(seed=5, manual=True), logs, count=1)
    agent.mail_outbox = outbox

    async def drainer() -> None:
        for _ in range(100):
            await drain_mail(app)
            await asyncio.sleep(0.05)

    task = asyncio.create_task(drainer())
    try:
        await agent.setup()
    finally:
        task.cancel()
    assert agent.queue_id is not None
    assert any("confirmed through the mail outbox" in line for line in logs)
    async with db_sessionmaker() as session:
        verified = (
            await session.execute(select(User.email_verified_at).where(User.email == agent.email))
        ).scalar_one()
    assert verified is not None
    assert "abv_" not in " ".join(logs)  # the token is never logged


async def test_demo_explains_email_not_verified(
    http: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_verification_required(monkeypatch, True)
    (agent,) = make_agents(http, MockRetailerAdapter(seed=6, manual=True), [], count=1)
    with pytest.raises(AgentBoardError) as caught:
        await agent.setup()
    assert caught.value.code == "email_not_verified"
    assert "--mail-outbox <MAIL_OUTBOX_DIR>" in str(caught.value)
    assert "EMAIL_VERIFICATION_REQUIRED=false" in str(caught.value)


async def test_demo_skips_the_verify_step_when_the_server_does_not_require_it(
    app: FastAPI,
    http: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """T-192: with the email module off the sign-up answer says `email_verification_required:
    false`; the bot must not wait for a mail (an empty outbox would otherwise raise)."""
    _set_verification_required(monkeypatch, False)
    logs: list[str] = []
    (agent,) = make_agents(http, MockRetailerAdapter(seed=6, manual=True), logs, count=1)
    agent.mail_outbox = tmp_path  # nothing will ever arrive here
    await agent.setup()
    assert agent.queue_id is not None
    assert not any("mail outbox" in line for line in logs)
