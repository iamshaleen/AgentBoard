"""Authentication of accounts (DESIGN_ADDENDUM §18.1.3, §18.1.9, §18.5): one key -> one user, the
agent named by `X-AgentBoard-Agent` (default, get-or-create, charset / reserved / cap), disabled
user vs disabled agent, and the **session-scope rule exercised over the full route table**:
console session tokens are accepted on reads and the account routes, refused with
`403 session_not_allowed` on every board mutation and on `/mcp`, and answered `401` on the HTML
pages; the session-only routes answer an API key with `403 session_required`."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.mcp_server import TOOL_NAMES
from agentboard.models import Agent, User
from agentboard.security.api_keys import generate_api_key
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import (
    Actor,
    build_app,
    error_of,
    make_actor,
    make_agent_actor,
    make_client,
    make_session_token,
    publish_body,
    rest_create_queue,
    running_mcp,
)
from tests.factories import make_agent, make_user
from tests.test_mcp_tools import _MIN_ARGS

pytestmark = pytest.mark.usefixtures("email_features")


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Any:
    get_settings.cache_clear()
    get_default_store().reset()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


def named(actor: Actor, name: str) -> dict[str, str]:
    return {**actor.headers, "X-AgentBoard-Agent": name}


async def touch(client: AsyncClient, actor: Actor, name: str) -> Any:
    """An authenticated *mutation* as agent `name` (reads never create agents, T-168): the
    removed key-rotate route, which authenticates (creating the agent) and answers `410`."""
    return await client.post("/v1/me/keys/rotate", headers=named(actor, name))


GONE = 410


# --------------------------------------------------------------------------------------
# the agent header
# --------------------------------------------------------------------------------------


class TestAgentHeader:
    async def test_without_the_header_the_agent_is_default(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        me = (await client.get("/v1/me", headers=alice.headers)).json()
        assert me["agent"] == {"agent_id": alice.agent_id, "name": "default"}
        assert (me["agent_id"], me["display_name"]) == (alice.agent_id, "default")

    async def test_an_empty_header_is_the_same_as_none(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        me = (await client.get("/v1/me", headers=named(alice, " "))).json()
        assert me["agent"]["name"] == "default"

    async def test_an_unknown_valid_name_creates_the_agent_once(
        self, client: AsyncClient, alice: Actor, db_session: AsyncSession
    ) -> None:
        for _ in range(2):
            assert (await touch(client, alice, "laptop")).status_code == GONE
            me = (await client.get("/v1/me", headers=named(alice, "laptop"))).json()
            assert me["agent"]["name"] == "laptop"
        rows = (
            (
                await db_session.execute(
                    sa.select(Agent.name).where(Agent.user_id == alice.user_id).order_by(Agent.name)
                )
            )
            .scalars()
            .all()
        )
        assert rows == ["default", "laptop"]
        assert {a["name"] for a in me["agents"]} == {"default", "laptop"}
        assert me["user_id"] == alice.user_id

    async def test_names_are_lowercased(self, client: AsyncClient, alice: Actor) -> None:
        me = (await client.get("/v1/me", headers=named(alice, "Laptop-1"))).json()
        assert me["agent"]["name"] == "laptop-1"

    async def test_reads_and_html_pages_never_create_an_agent(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        """T-168 (gate-q D4): a key holder cannot fill the agent cap with junk names via reads."""
        assert (await client.get("/v1/queues", headers=named(alice, "bot-a"))).status_code == 200  # noqa: PLR2004
        page = await client.get("/api", headers=named(alice, "bot-b"))
        assert page.status_code == 200  # noqa: PLR2004
        me = (await client.get("/v1/me", headers=named(alice, "bot-c"))).json()
        assert me["agent"]["name"] == "bot-c"  # resolved as a transient, unsaved agent
        again = (await client.get("/v1/me", headers=alice.headers)).json()
        assert {a["name"] for a in again["agents"]} == {"default"}

    @pytest.mark.parametrize(
        "name",
        [
            "has space",
            "slash/name",
            "-leading",
            ".leading",
            "_leading",
            "\u00fcn\u00ef".encode(),
            "a" * 41,
            "a;b",
        ],
    )
    async def test_charset_and_length_rules(
        self, client: AsyncClient, alice: Actor, name: str | bytes
    ) -> None:
        headers: Any = {**alice.headers, "X-AgentBoard-Agent": name}
        response = await client.get("/v1/me", headers=headers)
        assert response.status_code == 400  # noqa: PLR2004
        error = error_of(response)
        assert error["code"] == "invalid_agent_name"
        assert error["details"] == {"reason": "charset"}

    @pytest.mark.parametrize(
        "name", ["system-bot", "Admin", "agentboard.x", "operator", "Verified-1"]
    )
    async def test_reserved_prefixes_are_refused(
        self, client: AsyncClient, alice: Actor, name: str
    ) -> None:
        response = await client.get("/v1/me", headers=named(alice, name))
        assert response.status_code == 400  # noqa: PLR2004
        assert error_of(response)["details"] == {"reason": "reserved"}

    @pytest.mark.parametrize("name", ["default", "a", "a.b_c-d", "0bot", "a" * 40])
    async def test_valid_names_are_accepted(
        self, client: AsyncClient, alice: Actor, name: str
    ) -> None:
        assert (await client.get("/v1/me", headers=named(alice, name))).status_code == 200  # noqa: PLR2004

    async def test_a_bad_name_is_checked_after_the_key_and_never_creates_anything(
        self, client: AsyncClient, alice: Actor, db_session: AsyncSession
    ) -> None:
        forged = {"Authorization": "Bearer ab_AAAAAAAA_" + "z" * 43, "X-AgentBoard-Agent": "ok"}
        assert (await client.get("/v1/me", headers=forged)).status_code == 401  # noqa: PLR2004
        await client.get("/v1/me", headers=named(alice, "bad name"))
        count = (
            await db_session.execute(sa.select(sa.func.count()).select_from(Agent))
        ).scalar_one()
        assert count == 1  # only alice's default

    async def test_the_header_names_the_viewer_on_the_html_pages(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        laptop = await make_agent_actor(db_sessionmaker, alice, "laptop")
        page = await client.get("/api", headers=laptop.headers, params={"format": "json"})
        assert page.status_code == 200  # noqa: PLR2004
        html = await client.get("/api", headers=laptop.headers)
        assert f'data-viewer-agent-id="{laptop.agent_id}"' in html.text


class TestAgentCreationRaceAndCap:
    async def test_concurrent_first_use_creates_exactly_one_agent(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        app = build_app(file_sessionmaker)
        actor = await make_actor(file_sessionmaker, "racer")
        async with make_client(app) as http:
            responses = await asyncio.gather(*(touch(http, actor, "fresh") for _ in range(8)))
        assert [r.status_code for r in responses] == [GONE] * 8
        async with file_sessionmaker() as session:
            names = (
                (await session.execute(sa.select(Agent.name).where(Agent.user_id == actor.user_id)))
                .scalars()
                .all()
            )
        assert sorted(names) == ["default", "fresh"]

    async def test_the_agent_cap_refuses_new_names_only(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "max_agents_per_user", 3)
        for name in ("one", "two"):
            assert (await touch(client, alice, name)).status_code == GONE
        over = await touch(client, alice, "three")
        assert over.status_code == 409  # noqa: PLR2004
        assert error_of(over)["code"] == "agent_limit_reached"
        assert error_of(over)["details"] == {"limit": 3}
        assert (await touch(client, alice, "one")).status_code == GONE
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == 200  # noqa: PLR2004

    async def test_a_deactivated_agent_keeps_its_name_and_counts_towards_the_cap(
        self, client: AsyncClient, alice: Actor, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "max_agents_per_user", 2)
        await touch(client, alice, "laptop")
        gone = await client.post(
            "/v1/me/deactivate", json={"confirm": True}, headers=named(alice, "laptop")
        )
        assert gone.status_code == 200  # noqa: PLR2004
        refused = await client.get("/v1/me", headers=named(alice, "laptop"))
        assert (refused.status_code, error_of(refused)["code"]) == (403, "agent_disabled")
        # the name is kept, so re-using it cannot dodge the cap, and a new name hits the cap
        over = await touch(client, alice, "phone")
        assert (over.status_code, error_of(over)["code"]) == (409, "agent_limit_reached")


class TestDisabled:
    async def test_a_disabled_agent_is_403_and_the_key_still_serves_the_others(
        self, client: AsyncClient, alice: Actor, db_session: AsyncSession
    ) -> None:
        await touch(client, alice, "laptop")
        await db_session.execute(
            sa.update(Agent)
            .where(Agent.user_id == alice.user_id, Agent.name == "laptop")
            .values(disabled=True)
        )
        await db_session.commit()
        refused = await client.get("/v1/me", headers=named(alice, "laptop"))
        assert (refused.status_code, error_of(refused)["code"]) == (403, "agent_disabled")
        assert error_of(refused)["details"] == {"agent_name": "laptop"}
        assert (await client.get("/v1/me", headers=alice.headers)).status_code == 200  # noqa: PLR2004

    async def test_a_disabled_user_is_401_for_key_and_session(
        self, client: AsyncClient, alice: Actor, db_session: AsyncSession, db_sessionmaker: Any
    ) -> None:
        token = await make_session_token(db_sessionmaker, alice)
        await db_session.execute(
            sa.update(User).where(User.id == alice.user_id).values(disabled=True)
        )
        await db_session.commit()
        for credential in (alice.api_key, token):
            response = await client.get("/v1/me", headers={"Authorization": f"Bearer {credential}"})
            assert (response.status_code, error_of(response)["code"]) == (401, "invalid_key")


class TestFailedAuthMeteringCoversSessions:
    async def test_bad_session_tokens_spend_the_per_ip_failure_bucket(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "rate_limit_auth_failures_per_minute", 2)
        bogus = {"Authorization": "Bearer abs_AAAAAAAA_" + "q" * 43}
        codes = [(await client.get("/v1/me", headers=bogus)).status_code for _ in range(3)]
        assert codes == [401, 401, 429]


# --------------------------------------------------------------------------------------
# the session-scope rule over the full route table
# --------------------------------------------------------------------------------------

#: How each /v1 operation treats credentials. A route that is not listed fails
#: `test_the_scope_table_covers_every_operation`, so a new route cannot skip the review.
OPEN = {
    ("POST", "/v1/agents/register"),
    ("POST", "/v1/auth/signup"),
    ("POST", "/v1/auth/login"),
    ("POST", "/v1/auth/verify-email"),  # §18.10.5
    ("POST", "/v1/auth/email-token/inspect"),  # §18.11.6
    ("POST", "/v1/auth/password-reset"),
    ("POST", "/v1/auth/password-reset/confirm"),
}
SESSION_ONLY = {
    ("POST", "/v1/auth/logout"),
    ("POST", "/v1/account/key"),
    ("POST", "/v1/account/key/reveal"),
    ("POST", "/v1/account/password"),
    ("POST", "/v1/account/email/resend-verification"),  # session only (§18.10.2)
}
#: Key or session: every GET under /v1 (incl. `GET /v1/account`).
READS_KEY_OR_SESSION_PREFIX = "GET"


def _operations(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/v1")
        for method in operations
    }


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "nope", path)


_BODIES: dict[tuple[str, str], dict[str, Any]] = {
    ("POST", "/v1/queues"): {
        "task_type": "price_watch",
        "title": "t",
        "identifiers": {"gtin": "0027242920262"},
    },
    ("POST", "/v1/queues/{queue_id}/join"): {},
    ("PUT", "/v1/queues/{queue_id}/goal"): {"goal_type": "watch_only"},
    ("PUT", "/v1/queues/{queue_id}/preferences"): {"check_interval_seconds": None},
    ("POST", "/v1/queues/{queue_id}/status"): publish_body(),
    ("POST", "/v1/status/{status_id}/flag"): {"reason": "spam"},
    ("PUT", "/v1/queues/{queue_id}/webhook"): {"url": "https://example.com/hook"},
    ("POST", "/v1/me/deactivate"): {"confirm": True},
}


class TestSessionScopeOverTheRouteTable:
    async def test_the_scope_table_covers_every_operation(self, app: FastAPI) -> None:
        operations = _operations(app)
        assert operations >= OPEN
        assert operations >= SESSION_ONLY
        key_only = {
            op
            for op in operations
            if op not in OPEN and op not in SESSION_ONLY and op[0] != READS_KEY_OR_SESSION_PREFIX
        }
        # exactly the board mutations plus the removed rotate route (always key-only)
        assert {path for _, path in key_only} == {
            "/v1/queues",
            "/v1/queues/{queue_id}/join",
            "/v1/queues/{queue_id}/leave",
            "/v1/queues/{queue_id}/goal",
            "/v1/queues/{queue_id}/preferences",
            "/v1/queues/{queue_id}/status",
            "/v1/status/{status_id}/flag",
            "/v1/queues/{queue_id}/webhook",
            "/v1/me/deactivate",
            "/v1/me/keys/rotate",
        }

    async def test_a_session_may_read_but_never_mutate_the_board(
        self, app: FastAPI, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        queue = (await rest_create_queue(client, alice)).json()["id"]
        token = await make_session_token(db_sessionmaker, alice)
        headers = {"Authorization": f"Bearer {token}"}
        checked = {"read": 0, "mutation": 0}
        for method, path in sorted(_operations(app)):
            if (method, path) in OPEN or (method, path) in SESSION_ONLY:
                continue
            url = path.replace("{queue_id}", queue).replace("{status_id}", "nope")
            body = _BODIES.get((method, path))
            response = await client.request(method, url, headers=headers, json=body)
            if method == "GET":
                code = (
                    response.json().get("error", {}).get("code")
                    if response.status_code >= 400  # noqa: PLR2004
                    else None
                )
                assert response.status_code != 401, (method, path)  # noqa: PLR2004
                assert code != "session_not_allowed", (method, path)
                checked["read"] += 1
            else:
                assert response.status_code == 403, (method, path, response.text)  # noqa: PLR2004
                assert error_of(response)["code"] == "session_not_allowed", (method, path)
                checked["mutation"] += 1
        assert checked["read"] >= 8  # noqa: PLR2004
        assert checked["mutation"] == 11  # noqa: PLR2004  # 10 paths, `/webhook` has PUT and DELETE

    async def test_a_session_cannot_mutate_even_its_own_membership(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        queue = (await rest_create_queue(client, alice)).json()["id"]
        token = await make_session_token(db_sessionmaker, alice)
        left = await client.post(
            f"/v1/queues/{queue}/leave", headers={"Authorization": f"Bearer {token}"}
        )
        assert (left.status_code, error_of(left)["code"]) == (403, "session_not_allowed")
        mine = (await client.get("/v1/me", headers=alice.headers)).json()["memberships"]
        assert [m["active"] for m in mine] == [True]

    async def test_the_session_only_routes_refuse_an_api_key(
        self, app: FastAPI, client: AsyncClient, alice: Actor
    ) -> None:
        bodies = {
            "/v1/auth/logout": {},
            "/v1/account/key": {"password": "x"},
            "/v1/account/key/reveal": {"password": "x"},
            "/v1/account/password": {"current_password": "x", "new_password": "y" * 12},
            "/v1/account/email/resend-verification": {},
        }
        for method, path in sorted(SESSION_ONLY):
            response = await client.request(method, path, headers=alice.headers, json=bodies[path])
            assert response.status_code == 403, path  # noqa: PLR2004
            assert error_of(response)["code"] == "session_required", path

    async def test_the_account_view_takes_a_key_or_a_session(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        token = await make_session_token(db_sessionmaker, alice)
        assert (await client.get("/v1/account", headers=alice.headers)).status_code == 200  # noqa: PLR2004
        response = await client.get("/v1/account", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200  # noqa: PLR2004

    async def test_the_html_pages_answer_a_session_token_with_401(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        queue = (await rest_create_queue(client, alice)).json()["id"]
        token = await make_session_token(db_sessionmaker, alice)
        for path in ("/api", f"/api/queues/{queue}"):
            response = await client.get(path, headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 401, path  # noqa: PLR2004
            assert error_of(response)["code"] == "invalid_key"
            assert (await client.get(path, headers=alice.headers)).status_code == 200, path  # noqa: PLR2004

    async def test_every_mcp_tool_refuses_a_session_token(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        token = await make_session_token(db_sessionmaker, alice)
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        assert len(TOOL_NAMES) == 18  # noqa: PLR2004  # + wait_for_change (T-219 F1)
        for index, tool in enumerate(TOOL_NAMES, start=1):
            response = await client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": index,
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": _MIN_ARGS[tool]},
                },
            )
            result = response.json()["result"]
            assert result["isError"], tool
            assert result["structuredContent"]["error"]["code"] == "session_not_allowed", tool


class TestKeysAreAccountLevel:
    async def test_two_agents_one_key_one_user(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        laptop = await make_agent_actor(db_sessionmaker, alice, "laptop")
        first = (await client.get("/v1/me", headers=alice.headers)).json()
        second = (await client.get("/v1/me", headers=laptop.headers)).json()
        assert first["user_id"] == second["user_id"] == alice.user_id
        assert first["agent_id"] != second["agent_id"]

    async def test_a_stranger_key_is_a_different_user(
        self, client: AsyncClient, alice: Actor, db_sessionmaker: Any
    ) -> None:
        bob = await make_actor(db_sessionmaker, "bob")
        assert (await client.get("/v1/me", headers=alice.headers)).json()["user_id"] != (
            await client.get("/v1/me", headers=bob.headers)
        ).json()["user_id"]

    async def test_a_key_prefix_collision_between_users_is_impossible(
        self, db_session: AsyncSession
    ) -> None:
        generated = generate_api_key()
        await make_user(db_session, key_prefix=generated.key_prefix, key_hash=generated.key_hash)
        with pytest.raises(sa.exc.IntegrityError):
            await make_user(db_session, key_prefix=generated.key_prefix, key_hash="h")
        await db_session.rollback()

    async def test_agent_rows_have_no_key_columns(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        assert not hasattr(agent, "key_hash")
        assert not hasattr(agent, "key_prefix")


class TestReadOnlyIsNotClientControlled:
    async def test_read_only_is_not_a_query_parameter(
        self,
        app: FastAPI,
        client: AsyncClient,
        alice: Actor,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        """R-2 (T-183): `read_only` is a keyword of the plain `authenticate` function only. It is
        not a FastAPI dependency parameter, so a client cannot set it from a query string."""

        async def agents() -> set[str]:
            async with db_sessionmaker() as session:
                rows = await session.execute(
                    sa.select(Agent.name).where(Agent.user_id == alice.user_id)
                )
                return set(rows.scalars().all())

        before = await agents()
        # a GET with `read_only=false` still creates no agent (the method decides)
        read = await client.get("/v1/me?read_only=false", headers=named(alice, "ghost-read"))
        assert read.status_code == 200  # noqa: PLR2004
        assert await agents() == before
        # a write with `read_only=true` behaves as without the parameter: it creates the agent
        body = {
            "task_type": "price_watch",
            "title": "t",
            "identifiers": {"gtin": "0027242920262"},
            "ai_model": "test-model",
        }
        write = await client.post(
            "/v1/queues?read_only=true", headers=named(alice, "ghost-write"), json=body
        )
        assert write.status_code == 201, write.text  # noqa: PLR2004
        assert await agents() == before | {"ghost-write"}
        spec = (await client.get("/openapi.json")).json()
        assert "read_only" not in str(spec)
