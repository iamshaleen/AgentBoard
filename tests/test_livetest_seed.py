"""Live-test seed (T-198): `examples/live_test/seed.py` against the in-process app (no sockets)."""

# ruff: noqa: PLR2004

from __future__ import annotations

import json
import os
import stat
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from examples.live_test import seed
from examples.live_test.store.catalog import PRODUCTS
from fastapi import FastAPI
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.models import Agent, Membership, TaskQueue, User
from tests.api_harness import build_app

pytestmark = pytest.mark.asyncio

BASE_URL = "http://127.0.0.1:8794"
STORE_URL = "http://127.0.0.1:8100"


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def http(app: FastAPI) -> AsyncGenerator[httpx.AsyncClient, None]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
        yield client


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / ".secrets" / "agents.json"


async def counts(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    async with sessionmaker() as session:
        return {
            "users": (await session.execute(select(func.count()).select_from(User))).scalar_one(),
            "agents": (await session.execute(select(func.count()).select_from(Agent))).scalar_one(),
            "queues": (
                await session.execute(select(func.count()).select_from(TaskQueue))
            ).scalar_one(),
            "active_memberships": (
                await session.execute(
                    select(func.count()).select_from(Membership).where(Membership.active.is_(True))
                )
            ).scalar_one(),
        }


def read(out: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    return data


async def seed_once(
    http: httpx.AsyncClient,
    out: Path,
    *,
    reset: bool = False,
    agents: int = seed.DEFAULT_AGENT_COUNT,
) -> seed.SeedReport:
    return await seed.run_seed(http, store_url=STORE_URL, out=out, reset=reset, agents=agents)


async def test_fresh_database_creates_accounts_keys_queues_and_memberships(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
) -> None:
    report = await seed_once(http, out)

    assert (report.accounts_created, report.queues_created, report.memberships_joined) == (4, 2, 6)
    assert (report.agents, report.queues, report.memberships) == (4, 2, 8)
    assert await counts(db_sessionmaker) == {
        "users": 4,
        "agents": 8,  # each account's sign-up `default` agent + its named agent ab-N
        "queues": 2,
        "active_memberships": 8,
    }

    data = read(out)
    assert data["base_url"] == BASE_URL
    assert data["store_url"] == STORE_URL
    assert [a["label"] for a in data["agents"]] == ["ab-1", "ab-2", "ab-3", "ab-4"]
    assert [a["agent_name"] for a in data["agents"]] == ["ab-1", "ab-2", "ab-3", "ab-4"]
    assert all(a["email"].endswith("@livetest.example.test") for a in data["agents"])
    assert len({a["api_key"] for a in data["agents"]}) == 4
    assert len({a["user_id"] for a in data["agents"]}) == 4
    assert set(data["queues"]) == {p.slug for p in PRODUCTS}
    assert len(set(data["queues"].values())) == 2
    assert "password" not in out.read_text(encoding="utf-8").lower()


async def test_every_agent_is_a_member_of_both_queues_with_the_catalog_goal(
    http: httpx.AsyncClient, out: Path
) -> None:
    await seed_once(http, out)
    data = read(out)
    for agent in data["agents"]:
        response = await http.get(
            "/v1/me",
            headers={
                "Authorization": f"Bearer {agent['api_key']}",
                "X-AgentBoard-Agent": agent["agent_name"],
            },
        )
        assert response.status_code == 200, response.text
        me = response.json()
        assert me["user_id"] == agent["user_id"]
        active = {m["queue_id"]: m for m in me["memberships"] if m["active"]}
        assert set(active) == set(data["queues"].values())
        for product in PRODUCTS:
            goal = active[data["queues"][product.slug]]["goal"]
            assert goal["goal_type"] == "price_at_or_below"
            assert goal["target"]["amount_minor"] == product.target_price_minor
            assert goal["target"]["currency"] == product.currency
            assert active[data["queues"][product.slug]]["held_by_me"] is True


async def test_queue_identity_is_the_product_and_the_title_names_the_store_page(
    http: httpx.AsyncClient, out: Path
) -> None:
    await seed_once(http, out)
    data = read(out)
    key = data["agents"][3]["api_key"]
    for product in PRODUCTS:
        response = await http.get(
            f"/v1/queues/{data['queues'][product.slug]}",
            headers={"Authorization": f"Bearer {key}", "X-AgentBoard-Agent": "ab-4"},
        )
        assert response.status_code == 200, response.text
        queue = response.json()
        assert queue["task_type"] == "price_watch"
        assert queue["title"].endswith(f"({STORE_URL}/products/{product.slug})")
        assert queue["members_count"] == 4


async def test_rerun_verifies_and_changes_nothing(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
) -> None:
    await seed_once(http, out)
    before_file = out.read_bytes()
    before_counts = await counts(db_sessionmaker)

    report = await seed_once(http, out)

    assert report.unchanged
    assert not report.wrote_file
    assert (report.agents, report.queues, report.memberships) == (4, 2, 8)
    assert out.read_bytes() == before_file
    assert await counts(db_sessionmaker) == before_counts


async def test_rerun_rejoins_a_missing_membership(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
) -> None:
    await seed_once(http, out)
    data = read(out)
    async with db_sessionmaker() as session:  # drift: one membership row is gone
        await session.execute(
            delete(Membership).where(
                Membership.queue_id == data["queues"]["nimbus-lamp"],
                Membership.agent_id.in_(
                    select(Agent.id).where(Agent.user_id == data["agents"][2]["user_id"])
                ),
            )
        )
        await session.commit()
    assert (await counts(db_sessionmaker))["active_memberships"] == 7

    report = await seed_once(http, out)

    assert report.memberships_joined == 1
    assert (await counts(db_sessionmaker))["active_memberships"] == 8


async def test_a_member_who_left_recently_is_reported_not_forced(
    http: httpx.AsyncClient, out: Path
) -> None:
    await seed_once(http, out)
    data = read(out)
    leaver = data["agents"][2]
    left = await http.post(
        f"/v1/queues/{data['queues']['nimbus-lamp']}/leave",
        headers={
            "Authorization": f"Bearer {leaver['api_key']}",
            "X-AgentBoard-Agent": leaver["agent_name"],
        },
    )
    assert left.status_code == 200, left.text

    with pytest.raises(seed.SeedError, match="rejoin_cooldown"):
        await seed_once(http, out)


async def test_rerun_with_unknown_keys_asks_for_reset(http: httpx.AsyncClient, out: Path) -> None:
    await seed_once(http, out)
    data = read(out)
    data["agents"][1]["api_key"] = "ab_live_not_a_real_key"
    out.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(seed.SeedError, match="--reset"):
        await seed_once(http, out)


async def test_rerun_for_other_urls_asks_for_reset(http: httpx.AsyncClient, out: Path) -> None:
    await seed_once(http, out)
    with pytest.raises(seed.SeedError, match="--reset"):
        await seed.run_seed(http, store_url="http://127.0.0.1:9999", out=out)


async def test_reset_makes_four_new_accounts_and_old_agents_leave(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
) -> None:
    await seed_once(http, out)
    old = read(out)

    report = await seed_once(http, out, reset=True)

    new = read(out)
    assert report.accounts_created == 4
    assert report.old_agents_left == 8
    assert report.queues_created == 0  # same canonical queues are reused
    assert new["queues"] == old["queues"]
    assert {a["api_key"] for a in new["agents"]}.isdisjoint({a["api_key"] for a in old["agents"]})
    assert {a["user_id"] for a in new["agents"]}.isdisjoint({a["user_id"] for a in old["agents"]})
    assert len({a["email"] for a in new["agents"]}) == 4
    assert all(a["email"].endswith("@livetest.example.test") for a in new["agents"])
    # Four old accounts (and their agents) remain in the DB, but only the new ones are members.
    assert await counts(db_sessionmaker) == {
        "users": 8,
        "agents": 16,
        "queues": 2,
        "active_memberships": 8,
    }
    async with db_sessionmaker() as session:
        active_users = set(
            (
                await session.execute(
                    select(Agent.user_id)
                    .join(Membership, Membership.agent_id == Agent.id)
                    .where(Membership.active.is_(True))
                )
            ).scalars()
        )
    assert active_users == {a["user_id"] for a in new["agents"]}


async def test_reset_with_a_missing_or_corrupt_file_just_seeds(
    http: httpx.AsyncClient, out: Path
) -> None:
    out.parent.mkdir(parents=True)
    out.write_text("not json", encoding="utf-8")
    with pytest.raises(seed.SeedError, match="--reset"):
        await seed_once(http, out)
    report = await seed_once(http, out, reset=True)
    assert report.accounts_created == 4


async def test_secrets_file_and_directory_are_private(http: httpx.AsyncClient, out: Path) -> None:
    await seed_once(http, out)
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert stat.S_IMODE(out.parent.stat().st_mode) == 0o700
    assert [p.name for p in out.parent.iterdir()] == ["agents.json"]  # no temp file left behind
    await seed_once(http, out, reset=True)
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert [p.name for p in out.parent.iterdir()] == ["agents.json"]


async def test_cli_output_never_contains_a_key_or_password(
    http: httpx.AsyncClient,
    out: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    lines: list[str] = []
    argv = ["--base-url", BASE_URL, "--store-url", STORE_URL, "--out", str(out)]
    assert await seed.amain(argv, client=http, stdout=lines.append) == 0
    assert await seed.amain(argv, client=http, stdout=lines.append) == 0
    assert await seed.amain([*argv, "--reset"], client=http, stdout=lines.append) == 0
    assert any("verified" in line for line in lines)

    secrets_text = out.read_text(encoding="utf-8")
    keys = [a["api_key"] for a in json.loads(secrets_text)["agents"]]
    captured = capsys.readouterr()
    everything = "\n".join(lines) + captured.out + captured.err
    assert not any(key in everything for key in keys)
    assert "api_key" not in everything
    assert "password" not in everything.lower()


async def test_failure_message_is_clean_and_exit_code_is_1(
    http: httpx.AsyncClient,
    out: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = {"base_url": BASE_URL, "store_url": STORE_URL, "agents": [], "queues": {}}
    out.parent.mkdir(parents=True)
    out.write_text(json.dumps(data), encoding="utf-8")
    argv = ["--base-url", BASE_URL, "--store-url", STORE_URL, "--out", str(out)]
    assert await seed.amain(argv, client=http, stdout=lambda _m: None) == 1
    assert "expected ab-1..ab-4" in capsys.readouterr().err


async def test_signup_rate_limit_stops_with_an_explanation(
    http: httpx.AsyncClient, out: Path
) -> None:
    await seed_once(http, out)
    await seed_once(http, out, reset=True)  # 8 sign-ups so far (limit 10 per hour)
    with pytest.raises(seed.SeedError, match="rate limited"):
        await seed_once(http, out, reset=True)


async def test_url_arguments_must_be_http(http: httpx.AsyncClient, out: Path) -> None:
    with pytest.raises(seed.SeedError, match="store-url"):
        await seed.run_seed(http, store_url="ftp://x", out=out)


# -- F-4: wrong-target protection ---------------------------------------------------------------


async def test_default_server_is_the_livetest_port_not_the_dev_port() -> None:
    args = seed._parser().parse_args([])
    assert args.base_url == "http://127.0.0.1:8794"
    assert seed.DEFAULT_BASE_URL == "http://127.0.0.1:8794"
    assert ":8000" not in args.base_url
    assert args.allow_remote is False
    assert args.allow_any_out is False


class Recorder(httpx.AsyncBaseTransport):
    """Wraps a transport: records every request, and can fail chosen ones with a 500."""

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        fail: Callable[[httpx.Request, int], bool] | None = None,
    ) -> None:
        self.inner = inner
        self.fail = fail
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail is not None and self.fail(request, len(self.requests)):
            body = {"error": {"code": "injected", "message": "injected failure"}}
            return httpx.Response(500, json=body)
        return await self.inner.handle_async_request(request)


def client_with(app: FastAPI, **kwargs: Any) -> tuple[httpx.AsyncClient, Recorder]:
    recorder = Recorder(httpx.ASGITransport(app=app, raise_app_exceptions=False), **kwargs)
    return httpx.AsyncClient(transport=recorder, base_url=BASE_URL), recorder


async def make_foreign_queue(http: httpx.AsyncClient) -> None:
    """A developer's own queue, as on a dev server that holds real data."""
    signup = await http.post(
        "/v1/auth/signup",
        json={
            "email": "dev@example.test",
            "password": "a long enough dev password 1!",
            "create_api_key": True,
        },
    )
    assert signup.status_code == 201, signup.text
    headers = {
        "Authorization": f"Bearer {signup.json()['api_key']['api_key']}",
        "X-AgentBoard-Agent": "dev",
    }
    created = await http.post(
        "/v1/queues",
        headers=headers,
        json={
            "task_type": "price_watch",
            "title": "Real Espresso Machine (https://shop.example/espresso)",
            "identifiers": {"brand": "Acme", "mpn": "ESP-1"},
            "goal": {"goal_type": "in_stock"},
        },
    )
    assert created.status_code == 201, created.text


@pytest.mark.parametrize(
    ("base", "store"),
    [
        ("http://agentboard.test", STORE_URL),
        ("https://203.0.113.9:8794", STORE_URL),
        ("http://10.0.0.5:8794", STORE_URL),
        (BASE_URL, "http://store.example:8100"),
        (BASE_URL, "http://203.0.113.9:8100"),
    ],
)
async def test_remote_urls_are_refused_unless_allowed(
    app: FastAPI,
    out: Path,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    base: str,
    store: str,
) -> None:
    client, recorder = client_with(app)
    client.base_url = httpx.URL(base)
    async with client:
        with pytest.raises(seed.SeedError, match="loopback"):
            await seed.run_seed(client, store_url=store, out=out)
        assert recorder.requests == []  # refused before any request (no key ever left)
        assert not out.exists()
        assert (await counts(db_sessionmaker))["users"] == 0
        report = await seed.run_seed(client, store_url=store, out=out, allow_remote=True)
        assert report.accounts_created == 4


@pytest.mark.parametrize(
    ("base", "store"),
    [
        ("http://localhost:8794", "http://localhost:8100"),
        ("http://127.0.0.1:8794", "http://127.9.9.9:8100"),
        ("http://[::1]:8794", "http://[::1]:8100"),
    ],
)
async def test_loopback_urls_are_accepted(app: FastAPI, out: Path, base: str, store: str) -> None:
    client, _ = client_with(app)
    client.base_url = httpx.URL(base)
    async with client:
        report = await seed.run_seed(client, store_url=store, out=out)
    assert report.accounts_created == 4


async def test_cli_refuses_a_remote_base_url_without_the_flag(
    out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--base-url", "http://203.0.113.9:8794", "--store-url", STORE_URL, "--out", str(out)]
    assert await seed.amain(argv, stdout=lambda _m: None) == 1
    err = capsys.readouterr().err
    assert "loopback" in err
    assert "--allow-remote" in err
    assert not out.exists()


async def test_foreign_queue_makes_the_seed_refuse_and_create_no_queue_or_membership(
    http: httpx.AsyncClient,
    out: Path,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    capsys: pytest.CaptureFixture[str],
) -> None:
    await make_foreign_queue(http)
    before = await counts(db_sessionmaker)
    assert (before["queues"], before["active_memberships"], before["users"]) == (1, 1, 1)

    argv = ["--base-url", BASE_URL, "--store-url", STORE_URL, "--out", str(out)]
    assert await seed.amain(argv, client=http, stdout=lambda _m: None) == 1

    err = capsys.readouterr().err
    assert "not live-test queues" in err
    assert "Real Espresso Machine"[:20] in err or "found" in err
    after = await counts(db_sessionmaker)
    assert after["queues"] == 1  # no live-test queue created
    assert after["active_memberships"] == 1  # nobody joined anything
    assert after["users"] == 2  # only the first account (needed for the check) exists
    assert len(read(out)["agents"]) == 1  # ... and its key is saved, not orphaned
    assert read(out)["queues"] == {}


async def test_foreign_queue_also_blocks_a_rerun_with_an_existing_file(
    http: httpx.AsyncClient,
    out: Path,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    await seed_once(http, out)
    await make_foreign_queue(http)
    before = await counts(db_sessionmaker)
    with pytest.raises(seed.SeedError, match="not live-test queues"):
        await seed_once(http, out)
    assert await counts(db_sessionmaker) == before


async def test_the_check_browses_archived_queues_too(app: FastAPI, out: Path) -> None:
    client, recorder = client_with(app)
    async with client:
        await seed.run_seed(client, store_url=STORE_URL, out=out)
    browse = [r for r in recorder.requests if r.url.path == "/v1/queues" and r.method == "GET"]
    assert browse
    assert browse[0].url.params["include_archived"] == "true"
    assert browse[0].url.params["limit"] == "100"
    # the check happens before the first queue is created
    first_create = next(
        i
        for i, r in enumerate(recorder.requests)
        if r.url.path == "/v1/queues" and r.method == "POST"
    )
    assert recorder.requests.index(browse[0]) < first_create


async def test_check_that_cannot_run_fails_closed_and_creates_nothing(
    app: FastAPI,
    out: Path,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    def fail_browse(request: httpx.Request, _n: int) -> bool:
        return request.method == "GET" and request.url.path == "/v1/queues"

    client, _ = client_with(app, fail=fail_browse)
    async with client:
        with pytest.raises(seed.SeedError, match="cannot check"):
            await seed.run_seed(client, store_url=STORE_URL, out=out)
    after = await counts(db_sessionmaker)
    assert (after["queues"], after["active_memberships"]) == (0, 0)
    assert after["users"] == 1


async def test_live_test_data_alone_passes_the_check_on_every_rerun(
    http: httpx.AsyncClient, out: Path
) -> None:
    await seed_once(http, out)
    report = await seed_once(http, out)  # two live-test queues present: not foreign
    assert report.unchanged


# -- F-18: robustness and secret hygiene ---------------------------------------------------------


async def test_failure_on_the_third_signup_keeps_the_first_two_keys_and_a_rerun_resumes(
    app: FastAPI,
    out: Path,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    def fail_third_signup(request: httpx.Request, _n: int) -> bool:
        if request.url.path != "/v1/auth/signup":
            return False
        fail_third_signup.calls += 1  # type: ignore[attr-defined]
        return fail_third_signup.calls == 3  # type: ignore[attr-defined,no-any-return]

    fail_third_signup.calls = 0  # type: ignore[attr-defined]
    client, _ = client_with(app, fail=fail_third_signup)
    async with client:
        with pytest.raises(seed.SeedError, match="500"):
            await seed.run_seed(client, store_url=STORE_URL, out=out)
    saved = read(out)
    assert [a["label"] for a in saved["agents"]] == ["ab-1", "ab-2"]
    assert all(a["api_key"] for a in saved["agents"])
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert (await counts(db_sessionmaker))["users"] == 2

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url=BASE_URL
    ) as healthy:
        report = await seed.run_seed(healthy, store_url=STORE_URL, out=out)
    assert report.accounts_created == 2  # only the missing ones
    final = read(out)
    assert [a["label"] for a in final["agents"]] == ["ab-1", "ab-2", "ab-3", "ab-4"]
    assert final["agents"][:2] == saved["agents"]  # the saved keys are the ones still used
    assert await counts(db_sessionmaker) == {
        "users": 4,
        "agents": 8,
        "queues": 2,
        "active_memberships": 8,
    }


async def test_the_file_is_written_after_every_signup(app: FastAPI, out: Path) -> None:
    sizes: list[int] = []

    def watch(request: httpx.Request, _n: int) -> bool:
        if request.url.path == "/v1/auth/signup" and out.exists():
            sizes.append(len(read(out)["agents"]))
        return False

    client, _ = client_with(app, fail=watch)
    async with client:
        await seed.run_seed(client, store_url=STORE_URL, out=out)
    assert sizes == [1, 2, 3]  # before sign-ups 2, 3 and 4 the file already held the earlier keys


@pytest.mark.parametrize("bad", ["agents.json", "elsewhere/agents.json", "secrets/agents.json"])
async def test_out_must_be_inside_a_secrets_directory(
    http: httpx.AsyncClient, tmp_path: Path, bad: str
) -> None:
    target = tmp_path / bad
    with pytest.raises(seed.SeedError, match=r"\.secrets"):
        await seed.run_seed(http, store_url=STORE_URL, out=target)
    assert not target.exists()
    report = await seed.run_seed(http, store_url=STORE_URL, out=target, allow_any_out=True)
    assert report.accounts_created == 4
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


async def test_cli_out_flag_and_override(
    http: httpx.AsyncClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "agents.json"
    argv = ["--base-url", BASE_URL, "--store-url", STORE_URL, "--out", str(target)]
    assert await seed.amain(argv, client=http, stdout=lambda _m: None) == 1
    assert "--allow-any-out" in capsys.readouterr().err
    assert await seed.amain([*argv, "--allow-any-out"], client=http, stdout=lambda _m: None) == 0


async def test_an_existing_loose_secrets_directory_is_tightened(
    http: httpx.AsyncClient, out: Path
) -> None:
    out.parent.mkdir(parents=True)
    out.parent.chmod(0o755)
    await seed_once(http, out)
    assert stat.S_IMODE(out.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(out.stat().st_mode) == 0o600


async def test_a_fresh_secrets_directory_is_0700_whatever_the_umask(
    http: httpx.AsyncClient, out: Path
) -> None:
    previous = os.umask(0o000)
    try:
        await seed_once(http, out)
    finally:
        os.umask(previous)
    assert stat.S_IMODE(out.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(out.stat().st_mode) == 0o600


async def test_the_seed_does_not_trust_proxy_environment(
    monkeypatch: pytest.MonkeyPatch, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://203.0.113.50:3128")
    monkeypatch.setenv("ALL_PROXY", "http://203.0.113.50:3128")
    seen: dict[str, Any] = {}
    real = httpx.AsyncClient

    def spy(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", spy)
    argv = ["--base-url", "http://127.0.0.1:1", "--store-url", STORE_URL, "--out", str(out)]
    assert await seed.amain(argv, stdout=lambda _m: None) == 1  # nothing listens on port 1
    assert seen["trust_env"] is False
    assert "cannot reach AgentBoard" in capsys.readouterr().err


# ----------------------------------------------------------------------- --agents N (T-224)
async def test_seed_agents_flag_creates_n_accounts_and_2n_memberships(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
) -> None:
    report = await seed_once(http, out, agents=10)

    assert (report.accounts_created, report.agents, report.memberships) == (10, 10, 20)
    data = read(out)
    assert [a["label"] for a in data["agents"]] == [f"ab-{i}" for i in range(1, 11)]
    assert len({a["api_key"] for a in data["agents"]}) == 10
    assert (await counts(db_sessionmaker))["active_memberships"] == 20
    for slug, queue_id in data["queues"].items():
        product = next(p for p in PRODUCTS if p.slug == slug)
        first = data["agents"][0]
        headers = {
            "Authorization": f"Bearer {first['api_key']}",
            "X-AgentBoard-Agent": first["agent_name"],
        }
        item = (await http.get(f"/v1/queues/{queue_id}", headers=headers)).json()
        assert item["members_count"] == 10
        for agent in data["agents"]:
            me = await http.get(
                "/v1/me",
                headers={
                    "Authorization": f"Bearer {agent['api_key']}",
                    "X-AgentBoard-Agent": agent["agent_name"],
                },
            )
            goals = {m["queue_id"]: m["goal"] for m in me.json()["memberships"] if m["active"]}
            assert goals[queue_id]["goal_type"] == seed.GOAL_TYPE
            assert goals[queue_id]["target"]["amount_minor"] == product.target_price_minor


async def test_seed_default_is_still_four_accounts(http: httpx.AsyncClient, out: Path) -> None:
    report = await seed.run_seed(http, store_url=STORE_URL, out=out)
    assert (report.accounts_created, report.agents, report.memberships) == (4, 4, 8)
    assert seed.DEFAULT_AGENT_COUNT == 4


@pytest.mark.parametrize("bad", ["0", "13", "-1", "ten"])
async def test_seed_agents_flag_out_of_range_is_a_usage_error(
    http: httpx.AsyncClient, out: Path, bad: str, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--base-url", BASE_URL, "--store-url", STORE_URL, "--out", str(out), "--agents", bad]
    with pytest.raises(SystemExit) as raised:
        await seed.amain(argv, client=http, stdout=lambda _line: None)
    assert raised.value.code == 2
    assert "--agents" in capsys.readouterr().err
    assert not out.exists()  # nothing was created


async def test_seed_run_seed_refuses_out_of_range_counts_too(
    http: httpx.AsyncClient, out: Path
) -> None:
    for bad in (0, 13):
        with pytest.raises(seed.SeedError, match="--agents"):
            await seed_once(http, out, agents=bad)
    assert not out.exists()


async def test_seed_resumes_a_partial_file_up_to_n(
    app: FastAPI, out: Path, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    sizes: list[int] = []

    def watch(request: httpx.Request, _n: int) -> bool:
        if request.url.path == "/v1/auth/signup" and out.exists():
            sizes.append(len(read(out)["agents"]))
        return False

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url=BASE_URL
    ) as plain:
        await seed_once(plain, out)  # ab-1..ab-4
        before = read(out)
        client, _ = client_with(app, fail=watch)
        async with client:
            report = await seed.run_seed(client, store_url=STORE_URL, out=out, agents=10)
    after = read(out)
    assert report.accounts_created == 6
    assert [a["label"] for a in after["agents"]] == [f"ab-{i}" for i in range(1, 11)]
    assert after["agents"][:4] == before["agents"]  # the old keys are kept
    assert sizes == [4, 5, 6, 7, 8, 9]  # the file held every earlier key before each sign-up
    assert (await counts(db_sessionmaker))["active_memberships"] == 20


async def test_seed_file_with_more_agents_than_n_asks_for_reset(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
) -> None:
    await seed_once(http, out, agents=6)
    before = read(out)
    state = await counts(db_sessionmaker)
    with pytest.raises(seed.SeedError, match="--reset"):
        await seed_once(http, out, agents=4)
    assert read(out) == before
    assert await counts(db_sessionmaker) == state  # nothing created


async def test_reset_makes_n_new_accounts(
    http: httpx.AsyncClient,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    out: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # livetest.env raises the sign-up limit the same way (RATE_LIMIT_SIGNUP_PER_HOUR=100)
    monkeypatch.setattr(get_settings(), "rate_limit_signup_per_hour", 100)
    await seed_once(http, out, agents=4)
    old = read(out)

    report = await seed_once(http, out, reset=True, agents=10)

    new = read(out)
    assert report.accounts_created == 10
    assert report.old_agents_left == 8  # the four old agents leave both queues
    assert [a["label"] for a in new["agents"]] == [f"ab-{i}" for i in range(1, 11)]
    assert {a["api_key"] for a in new["agents"]}.isdisjoint({a["api_key"] for a in old["agents"]})
    assert (await counts(db_sessionmaker))["active_memberships"] == 20
