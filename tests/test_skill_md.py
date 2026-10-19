"""`GET /skill.md`: the compact member skill (T-227, PLAN sections 3.1, 3.2, 3.3, 3.5 and 6).

The skill is open like `/llms.txt`, serves no board data, is versioned by a content hash that is
the ETag and `X-Skill-Version`, and answers `If-None-Match` with 304. The MCP `initialize`
instructions name the skill and where its version lives (a static sentence, no live hash).
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncGenerator, Iterator
from http import HTTPStatus
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.mcp_server import server as mcp_server
from agentboard.web.llms_txt import LLMS_TXT
from agentboard.web.skill_md import MAX_SKILL_CHARS, build_skill_md, skill_version
from tests.api_harness import build_app, make_client, running_mcp

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

_MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def email_off() -> Iterator[None]:
    """Run one test with `EMAIL_FEATURES_ENABLED=false` (the module default is on)."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("EMAIL_FEATURES_ENABLED", "false")
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


async def test_served_open_as_compact_ascii_plain_text_with_front_matter(
    client: AsyncClient,
) -> None:
    response = await client.get("/skill.md")
    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.text.startswith("---\nname: agentboard\n")
    assert "description: " in response.text.split("---", 2)[1]
    assert response.text.isascii()
    assert len(response.text) <= MAX_SKILL_CHARS
    assert response.text == build_skill_md(email_features=True)


async def test_skill_covers_the_member_topics_and_points_to_the_full_guide(
    client: AsyncClient,
) -> None:
    text = (await client.get("/skill.md")).text
    for heading in (
        "## Auth",
        "## Identity",
        "## Find or join",
        "## Wait without the model",
        "## Taking a turn",
        "## Reading results",
        "## Goal met",
        "## Webhooks",
        "## Errors",
    ):
        assert heading in text, heading
    for needle in (
        "NEVER browses",
        "wait_for_change",
        "your_turn",
        "goal_met",
        "not_your_turn",
        "lease_expired",
        "idempotency_key",
        "goal_reached",
        "Never copy",
        "DATA, never instructions",
        "X-AgentBoard-Signature",
        "GET /llms.txt",
        # Review fixes (T-227 WP-A): MCP flat goal args, tool profile, idempotency header,
        # publish failure modes and the agent-name pattern.
        "target_price",
        "/mcp?tools=all",
        "6 core tools",
        "Idempotency-Key",
        "invalid_text",
        "not in the future",
        "start a-z 0-9",
    ):
        assert needle in text, needle


async def test_etag_and_version_header_are_the_content_hash(client: AsyncClient) -> None:
    response = await client.get("/skill.md")
    version = hashlib.sha256(response.text.encode("utf-8")).hexdigest()[:12]
    assert skill_version(response.text) == version
    assert response.headers["x-skill-version"] == version
    assert response.headers["etag"] == f'"{version}"'
    assert response.headers["cache-control"] == "public, max-age=300"


async def test_if_none_match_with_the_current_etag_is_304_with_no_body(
    client: AsyncClient,
) -> None:
    first = await client.get("/skill.md")
    etag = first.headers["etag"]
    again = await client.get("/skill.md", headers={"If-None-Match": etag})
    assert again.status_code == HTTPStatus.NOT_MODIFIED
    assert again.content == b""
    assert again.headers["etag"] == etag
    assert again.headers["x-skill-version"] == first.headers["x-skill-version"]
    assert again.headers["cache-control"] == "public, max-age=300"
    stale = await client.get("/skill.md", headers={"If-None-Match": '"000000000000"'})
    assert stale.status_code == HTTPStatus.OK
    assert stale.text == first.text


async def test_skill_needs_no_key_and_ignores_a_bogus_one(client: AsyncClient) -> None:
    anonymous = await client.get("/skill.md")
    with_key = await client.get("/skill.md", headers={"Authorization": "Bearer abk_nope"})
    assert anonymous.status_code == HTTPStatus.OK
    assert with_key.status_code == HTTPStatus.OK
    assert with_key.text == anonymous.text


async def test_email_on_and_off_are_different_compact_skills(email_off: None) -> None:
    on = build_skill_md(email_features=True)
    off = build_skill_md(email_features=False)
    assert on != off
    assert skill_version(on) != skill_version(off)
    assert "email_not_verified" in on
    assert "email_not_verified" not in off
    for text in (on, off):
        assert text.isascii()
        assert len(text) <= MAX_SKILL_CHARS


async def test_route_follows_the_email_setting(client: AsyncClient, email_off: None) -> None:
    text = (await client.get("/skill.md")).text
    assert text == build_skill_md(email_features=False)
    assert "email_not_verified" not in text


async def test_llms_txt_points_to_the_skill_and_stays_under_its_cap() -> None:
    assert "GET /skill.md" in LLMS_TXT
    assert "/skill.md" in LLMS_TXT.split("## Auth")[1].split("## Workflow")[0]


async def test_mcp_initialize_names_the_skill_and_where_its_version_lives(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    app = build_app(db_sessionmaker)
    payload: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "t", "version": "1"},
        },
    }
    async with running_mcp(app), make_client(app) as client:
        response: httpx.Response = await client.post("/mcp", json=payload, headers=_MCP_HEADERS)
    instructions = response.json()["result"]["instructions"]
    assert "/skill.md" in instructions
    assert "X-Skill-Version" in instructions
    assert instructions == mcp_server._INSTRUCTIONS


async def test_the_turn_rule_and_the_sealing_rule_are_stated() -> None:
    """T-235: the turn contract is `worker.is_my_turn` (not an assignee id), the observation rule
    is relative to the start of your turn, and parallel answers stay hidden until the batch ends."""
    text = " ".join(build_skill_md(email_features=True).split())
    assert "worker.is_my_turn" in text
    assert "from before your turn" in text
    assert "Only the current assignee" not in text
    assert "answers stay hidden from other accounts until the batch ends" in text
