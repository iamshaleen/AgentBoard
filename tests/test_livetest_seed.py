"""Live-test seed (T-198): `examples/live_test/seed.py` against the in-process app (no sockets)."""

# ruff: noqa: PLR2004

from __future__ import annotations

import json
import stat
from collections.abc import AsyncGenerator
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

from agentboard.models import Agent, Membership, TaskQueue, User
from tests.api_harness import build_app

pytestmark = pytest.mark.asyncio

BASE_URL = "http://agentboard.test"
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


async def seed_once(http: httpx.AsyncClient, out: Path, *, reset: bool = False) -> seed.SeedReport:
    return await seed.run_seed(http, store_url=STORE_URL, out=out, reset=reset)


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
    assert "expected 4" in capsys.readouterr().err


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
