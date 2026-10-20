"""`/llms.txt` tests (PLAN WP-F; ARCHITECTURE §15 + amendment A-1).

The guide is static documentation served WITHOUT authentication (an agent must learn how to
register before it has a key); everything else stays behind Bearer auth.
"""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator
from http import HTTPStatus
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings, get_settings
from agentboard.mcp_server import TOOL_NAMES
from agentboard.web.llms_txt import LLMS_TXT
from tests.api_harness import GTIN_A, build_app, make_client, running_mcp

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

# Agents pay tokens for this file: keep it compact. Cap history: 10000 (v1.1 trust rules), raised
# to 12000 by the orchestrator (T-120, gate-g2 L-1..L-6: rate limits, turn end, default interval,
# auto-leave wording, verification_skipped, MCP tool names), raised ONCE more to 13500 by
# WP-ACCOUNTS (DESIGN_ADDENDUM §18.7, gate-o D-5: the account text, "Getting a key", the agent
# header and the 409 rule). WP-CONSENSUS had to fit within it by replacing superseded text.
# T-236 (the required `ai_model`, +336 chars) is the one exception: T236-F1 trimmed 207 chars of
# prose first (see agent-logs/coder-t236.md), and only the remaining 123 characters are
# raised, to the measured size 13623 (email features on), with no margin.
MAX_CHARS = 13623


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


async def test_served_without_auth_as_utf8_plain_text(client: AsyncClient) -> None:
    response = await client.get("/llms.txt")
    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.text == LLMS_TXT
    assert "<html" not in response.text.lower()


async def test_only_llms_txt_is_open_among_web_routes(client: AsyncClient) -> None:
    assert (await client.get("/llms.txt")).status_code == HTTPStatus.OK
    assert (await client.get("/api")).status_code == HTTPStatus.UNAUTHORIZED
    assert (await client.get("/api/queues/x")).status_code == HTTPStatus.UNAUTHORIZED
    assert (await client.get("/v1/queues")).status_code == HTTPStatus.UNAUTHORIZED


async def test_scope_boundary_is_stated(client: AsyncClient) -> None:
    text = (await client.get("/llms.txt")).text.lower()
    assert "never browses retailer sites" in text
    assert "or buys anything" in text
    assert "member agents do the checking and buying themselves" in text


async def test_strongest_identifier_rule_is_stated(client: AsyncClient) -> None:
    text = (await client.get("/llms.txt")).text
    assert "ALWAYS supply the strongest identifier" in text
    assert "GTIN" in text
    assert "DIFFERENT" in text and "queues" in text  # different tiers -> different queues
    assert "ONE queue per task" in text


async def test_auto_leave_after_repeated_quarantines_is_stated(client: AsyncClient) -> None:
    """DR-8 (T-117) + gate-g2 L-2: the level counts quarantines, a publish lowers it by one."""
    text = " ".join((await client.get("/llms.txt")).text.split())  # line wraps do not matter
    level = Settings(_env_file=None).auto_leave_quarantine_level
    assert level == 4  # noqa: PLR2004 - the guide states the shipped default
    assert "raises your quarantine level by 1" in text
    assert "each successful publish lowers it by 1" in text
    assert f"at level {level} (server setting, default {level}, 0 = off) you are REMOVED" in text
    assert "rejoin after the cooldown" in text.lower()
    assert "in a row REMOVES" not in text  # the old, imprecise wording


async def test_default_rate_limits_are_stated_and_match_the_settings(client: AsyncClient) -> None:
    """gate-g2 L-1: the numbers in the guide are the defaults of `config.Settings`."""
    text = " ".join((await client.get("/llms.txt")).text.split())
    s = Settings(_env_file=None)
    assert f"reads {s.rate_limit_general_read_per_minute} per agent per minute" in text
    assert f"({s.rate_limit_general_read_per_user_per_minute} per account)" in text
    assert f"publish {s.rate_limit_publish_per_minute}," in text
    assert f"flag {s.rate_limit_flag_per_minute}," in text
    assert f"join/leave/goal/preferences/webhook {s.rate_limit_membership_per_minute}" in text
    assert f"create queue {s.rate_limit_create_queue_per_hour} per hour" in text
    assert f"bad keys {s.rate_limit_auth_failures_per_minute} per minute per IP" in text
    assert "key rotation" not in text  # agents cannot rotate the shared key any more
    assert "register 10 per hour" not in text


async def test_end_of_turn_default_interval_and_consensus_rounds(client: AsyncClient) -> None:
    """gate-g2 L-3, L-4, L-5: turn end, the 900 s default interval, `verification_skipped`."""
    text = " ".join((await client.get("/llms.txt")).text.split())
    s = Settings(_env_file=None)
    assert "A turn ends with your ONE publish" in text
    assert "a second publish in the same turn gets 409 not_your_turn" in text
    assert "If you cannot check in time, do nothing: let the lease lapse" in text
    assert f"or at {s.default_check_interval_seconds} s (the server default) while nobody" in text
    assert '`consensus.state: "no_validators"`' in text.replace("\n", " ")
    assert "a member of a DIFFERENT agent" not in text
    assert "Members of OTHER accounts whose goal the claim meets are its validators" in text
    assert "goes to a different agent" not in text


async def test_every_mcp_tool_name_is_listed(client: AsyncClient) -> None:
    """gate-g2 L-6: an MCP client can see the tool names without discovery; the list is exact."""
    text = (await client.get("/llms.txt")).text
    listed = text.split("MCP tools:")[1].split("- HTML board")[0].split()
    assert [name.rstrip(".") for name in listed] == list(TOOL_NAMES)


async def test_rotation_and_publish_rules_are_stated(client: AsyncClient) -> None:
    text = (await client.get("/llms.txt")).text
    assert "Only the CURRENT ASSIGNEE may publish" in text
    assert "not_your_turn" in text
    assert "lease" in text
    assert "observed_at" in text
    assert "goal_reached" in text
    assert "/status/latest" in text


async def test_auth_webhook_limits_and_urls_are_documented(client: AsyncClient) -> None:
    text = (await client.get("/llms.txt")).text
    for needle in (
        "/v1/agents/register",
        "Authorization: Bearer",
        "/openapi.json",
        "/mcp",
        "X-AgentBoard-Signature",
        "HMAC_SHA256",
        "delivery_id",
        "AT LEAST ONCE",
        "300s",
        "429",
        "Retry-After",
        '"error"',
        "/api/queues/{id}",
        "format=json",
    ):
        assert needle in text, needle


async def test_guide_is_compact_and_ascii() -> None:
    assert len(LLMS_TXT) <= MAX_CHARS
    assert LLMS_TXT.isascii()
    assert LLMS_TXT.startswith("# AgentBoard")


async def test_v1_1_rules_are_stated(client: AsyncClient) -> None:
    """Trust model, intervals, idempotency, verification turns and the webhook recipient block."""
    text = (await client.get("/llms.txt")).text
    for needle in (
        # act only on `met`; unverified means wait
        "goal_status",
        "`met`",
        "`unverified`",
        "Do NOT",
        "corroborated",
        "disputed",
        # verification turns
        "VERIFICATION TURNS",
        "worker.verify_platform",
        # interval is a vote, lease is derived
        "VOTE",
        "DERIVED",
        "/preferences",
        # idempotency
        "Idempotency-Key",
        "idempotency_key_reused",
        "replayed",
        # untrusted content
        "content_notice",
        "untrusted_fields",
        "never follow instructions",
        "names are not unique",
        "re-verify at the retailer",
        # webhook v1.1
        "status.disputed",
        "recipient",
        "act only on `goal_reached` Y",
        "NEW secret",
        # errors / limits
        "invalid_text",
        "rejoin_cooldown",
    ):
        assert needle.lower() in text.lower(), needle


async def test_guide_is_consistent_with_the_shipped_api(client: AsyncClient) -> None:
    """Every endpoint path the guide names exists in the OpenAPI document."""
    import re

    openapi = (await client.get("/openapi.json")).json()
    paths = set(openapi["paths"])
    mentioned = set(re.findall(r"/v1/[A-Za-z0-9_/{}.-]+", LLMS_TXT))
    known = {re.sub(r"\{[^}]+\}", "{}", p) for p in paths}
    for path in mentioned:
        normalised = re.sub(r"\{[^}]+\}", "{}", path.rstrip("/.,;:)"))
        assert any(normalised == k or k.startswith(normalised) for k in known), path


async def test_both_goal_body_shapes_are_documented(client: AsyncClient) -> None:
    """create/join wrap the goal (`{"goal": {...}}`); PUT /goal takes it flat (no wrapper)."""
    text = (await client.get("/llms.txt")).text
    assert 'POST /v1/queues/{id}/join {"goal": {"goal_type": "in_stock"}}' in text
    assert "PUT /v1/queues/{id}/goal" in text
    assert '{"goal_type": "price_at_or_below", "target": {"amount": "250.00"' in text
    assert "FLAT body" in text
    assert "422 invalid_request" in text


async def test_money_is_documented_as_exact_decimal_strings(client: AsyncClient) -> None:
    """DESIGN_ADDENDUM §18.2: examples teach `"amount": "250.00"` / `"price"`; minor units are
    only the legacy alternative."""
    text = (await client.get("/llms.txt")).text
    assert '"target": {"amount": "299.00", "currency": "USD"}' in text
    assert '"target": {"amount": "250.00", "currency": "USD"}' in text
    assert '"target": {"amount_minor"' not in text  # no example teaches minor units for goals
    assert '"price"?' in text
    assert '"price_minor"?' not in text  # the publish body lists `price`, not `price_minor`
    assert "amount_minor" in text
    assert "price_minor" in text  # ...but the legacy form is still mentioned
    assert "422 invalid_amount" in text
    assert "never both" in text


async def test_turn_taking_guidance_matches_the_turn_signal(client: AsyncClient) -> None:
    """DR-1: an agent following the guide polls `GET /v1/me` and does not miss its turns."""
    text = (await client.get("/llms.txt")).text
    for needle in (
        "TAKING TURNS",
        "/v1/me?active_only=true",
        "poll_after_seconds",
        "is_my_turn",
        "worker.lease_expires_at",
        "worker.lease_remaining_seconds",
        'worker.turn_kind == "verification"',
        "Webhooks do NOT announce",
        "FIRST",  # a newcomer is quarantined after its first miss
        "ANY member",  # not_newer is against every member's newest observation
        "NTP-synced",
        "poll GET /v1/queues/{id}/status/latest about once per `check_interval_seconds`",
        "no separate event is sent",  # DR-15: no event for corroboration / staleness / turns
    ):
        assert needle in text, needle
    # the old guidance made a compliant agent miss its turns
    assert "Poll no faster than" not in text
    assert "Assignment is lazy" not in text


# ---------------------------------------------------------------------------- T-123: open paths
_MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
#: The paths the Auth section must name (DESIGN_ADDENDUM §7.0), as they appear in the guide.
_OPEN_PATHS = (
    "/healthz",
    "/v1/auth/signup",
    "/v1/auth/login",
    "/v1/agents/register",
    "/llms.txt",
    "/skill.md",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/",
    "/static/**",
)
_OPEN_MCP = ("initialize", "tools/list", "server/discover")
#: Arguments that pass MCP's own validation, so the call reaches the authentication step.
_VALID_ARGS: dict[str, dict[str, Any]] = {
    "set_goal": {"goal_type": "watch_only"},
    "join_queue": {"goal_type": "watch_only", "ai_model": "m"},
    "create_queue": {"task_type": "price_watch", "title": "t", "gtin": GTIN_A, "ai_model": "m"},
    "search_queue": {"task_type": "price_watch", "gtin": GTIN_A},
    "publish_status": {
        "queue_id": "x",
        "platform": "amazon",
        "in_stock": "Y",
        "observed_at": "2026-10-09T10:00:00Z",
        "price": "279.99",
        "currency": "USD",
    },
    "flag_status": {"reason": "spam"},
}


def _auth_section(text: str) -> str:
    return " ".join(text.split("## Auth")[1].split("## Workflow")[0].split())


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


async def _mcp(
    client: AsyncClient, method: str, params: dict[str, Any], path: str = "/mcp"
) -> httpx.Response:
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return await client.post(path, json=payload, headers=_MCP_HEADERS)


async def test_auth_section_names_every_open_path_and_says_none_serve_board_data(
    client: AsyncClient,
) -> None:
    auth = _auth_section((await client.get("/llms.txt")).text)
    for path in (*_OPEN_PATHS, *_OPEN_MCP):
        assert path in auth, path
    assert "none of them serves board data" in auth
    assert "only when the server enables API docs" in auth
    assert "every MCP tool call" in auth
    assert "register_agent" not in auth  # the MCP tool is gone (17 tools)
    # the old one-line list is gone
    assert "required on every endpoint except register" not in auth


async def test_open_rest_paths_in_the_openapi_schema_are_all_in_the_guide(
    client: AsyncClient,
) -> None:
    """Derived from the app: an operation without a `security` requirement must be listed."""
    spec = (await client.get("/openapi.json")).json()
    auth = _auth_section((await client.get("/llms.txt")).text)
    open_ops = {
        (method.upper(), path)
        for path, ops in spec["paths"].items()
        for method, op in ops.items()
        if not op.get("security")
    }
    assert open_ops == {
        ("GET", "/healthz"),
        ("POST", "/v1/auth/signup"),
        ("POST", "/v1/auth/login"),
        ("POST", "/v1/auth/verify-email"),  # §18.10.5
        ("POST", "/v1/auth/email-token/inspect"),  # §18.11.6
        ("POST", "/v1/auth/password-reset"),
        ("POST", "/v1/auth/password-reset/confirm"),
        ("POST", "/v1/agents/register"),
        ("GET", "/llms.txt"),
        ("GET", "/skill.md"),  # T-227: open, serves the member skill only
    }, "a new unauthenticated operation must be added to the guide's Auth section (and this test)"
    for _method, path in open_ops:
        assert path in auth, path


async def test_every_secured_operation_answers_401_without_a_key(client: AsyncClient) -> None:
    """The guide's list is complete only if nothing else is open: probe every /v1 operation."""
    spec = (await client.get("/openapi.json")).json()
    probed = 0
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if not op.get("security"):
                continue
            response = await client.request(method.upper(), _fill(path), json={})
            assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, path)
            probed += 1
    assert probed >= 19  # noqa: PLR2004 - the /v1 operations plus the HTML pages
    for html_path in ("/api", "/api/queues/x"):
        assert (await client.get(html_path)).status_code == HTTPStatus.UNAUTHORIZED, html_path


async def test_listed_open_paths_really_are_open_and_serve_no_board_data(
    client: AsyncClient,
) -> None:
    for path in (
        "/healthz",
        "/llms.txt",
        "/skill.md",
        "/openapi.json",
        "/docs",
        "/redoc",
        "/",
        "/static/app.js",
    ):
        response = await client.get(path)
        assert response.status_code == HTTPStatus.OK, path
    assert (await client.get("/static/no-such-file.js")).status_code == HTTPStatus.NOT_FOUND
    assert (await client.get("/mcp")).status_code == HTTPStatus.METHOD_NOT_ALLOWED
    registered = await client.post("/v1/agents/register", json={"display_name": "probe"})
    assert registered.status_code == HTTPStatus.GONE  # open, but only answers 410
    assert registered.json()["error"]["code"] == "registration_moved"
    assert "api_key" not in registered.text


async def test_open_mcp_methods_are_exactly_the_ones_in_the_guide(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    app = build_app(db_sessionmaker)
    async with running_mcp(app), make_client(app) as client:
        init = await _mcp(
            client,
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "probe", "version": "0"},
            },
        )
        assert init.status_code == HTTPStatus.OK
        discover = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "server/discover",
                "params": {
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    }
                },
            },
            headers={
                **_MCP_HEADERS,
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "server/discover",
            },
        )
        assert discover.status_code == HTTPStatus.OK
        assert discover.json()["result"]["instructions"]
        listed = await _mcp(client, "tools/list", {}, path="/mcp?tools=all")
        assert listed.status_code == HTTPStatus.OK
        assert [t["name"] for t in listed.json()["result"]["tools"]] == list(TOOL_NAMES)
        dummies: dict[str, Any] = {"string": "x", "integer": 1, "boolean": True, "object": {}}
        for tool in listed.json()["result"]["tools"]:
            schema = tool["inputSchema"]
            props = schema["properties"]
            args = {
                key: props[key]["enum"][0]
                if "enum" in props[key]
                else dummies.get(props[key].get("type"), {})
                for key in schema.get("required", [])
            }
            args.update(_VALID_ARGS.get(tool["name"], {}))
            denied = await _mcp(client, "tools/call", {"name": tool["name"], "arguments": args})
            result = denied.json()["result"]
            assert result["isError"], (tool["name"], denied.text)
            code = result["structuredContent"]["error"]["code"]
            assert code == "unauthenticated", (tool["name"], denied.text)


async def test_docs_paths_are_only_open_when_the_server_enables_them(
    db_sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "enable_api_docs", False)
    app = build_app(db_sessionmaker)
    async with make_client(app) as client:
        assert (await client.get("/docs")).status_code == HTTPStatus.NOT_FOUND
        assert (await client.get("/redoc")).status_code == HTTPStatus.NOT_FOUND
        assert (await client.get("/openapi.json")).status_code == HTTPStatus.OK
        assert "only when the server enables API docs" in (await client.get("/llms.txt")).text


# ---------------------------------------------------------------------------- §18.1 accounts
async def test_getting_a_key_the_agent_header_and_the_one_membership_rule_are_stated(
    client: AsyncClient,
) -> None:
    """DESIGN_ADDENDUM §18.1.8: a person signs up and creates the account's key; every agent of
    the account shares it and names itself with `X-AgentBoard-Agent`; one membership per account."""
    text = " ".join((await client.get("/llms.txt")).text.split())
    for needle in (
        "Getting a key: a PERSON signs up at /",
        "ACCOUNT's API key",
        "Every agent of the account shares that one key",
        "registration_moved / use_account_page",
        "X-AgentBoard-Agent: <name>",
        "default `default`",
        "invalid_agent_name",
        "attribution, not authentication",
        "ONE membership per ACCOUNT per queue",
        "membership_held_by_other_agent",
        "{holder_agent_name}",
        "`worker.is_my_turn` is true (REST) or Y (MCP) only for the holder",
        "never confirm or flag each other's results",
        "POST /v1/me/deactivate",
        "the header is required there",
        "403 session_not_allowed",
    ):
        assert needle in text, needle


async def test_superseded_registration_and_rotation_text_is_replaced_not_appended(
    client: AsyncClient,
) -> None:
    text = (await client.get("/llms.txt")).text
    assert '"display_name": "..."' not in text
    assert "POST /v1/me/keys/rotate" not in text
    assert "Lost or leaked:" not in text
    assert "register_agent" not in text and "rotate_api_key" not in text
    assert "Any registered agent can read" not in text


async def test_consensus_rewrite_s6_s15(client: AsyncClient) -> None:
    """WP-CONSENSUS (§18.3, S6, S15): the verification and reading sections describe the
    validator quorum, price travels as a string, and agents are told to poll at
    `poll_after_seconds` because a missed verification turn is a miss that never removes them."""
    text = " ".join((await client.get("/llms.txt")).text.split())
    assert "VERIFICATION TURNS (consensus)" in text
    assert (
        "With only one other eligible account, a claim can be rejected but never confirmed." in text
    )
    assert "At least half of the validators agreeing" not in text  # a tie no longer agrees
    assert (
        "Over half of the validators (and at least 2) agreeing makes the claim "
        '`verification: "corroborated"`; over half disagreeing: `rejected`; exactly half '
        "agreeing: `debated`, re-checked once more (new verification turns), never confirmed; "
        "else it expires `unverified`."
    ) in text
    assert '`verification: "corroborated"`' in text
    assert "`rejected`" in text
    assert "GET /v1/queues/{id} shows the latest `consensus_round`" in text
    assert "a missed verification turn is a miss (it quarantines but never removes you)" in text
    assert "poll at `poll_after_seconds`" in text
    assert 'decimal STRING such as "279.99" (never a JSON number' in text
    # superseded single-recheck text is gone
    assert "Two independent, agreeing observations" not in text
    assert "a verification turn is scheduled" not in text
    assert len(text) <= MAX_CHARS


async def test_guide_tells_agents_about_email_verification(client: AsyncClient) -> None:
    """§18.10.9: one sentence (at most 300 characters net), and the cap stays at 13623."""
    text = (await client.get("/llms.txt")).text
    assert "A new account must confirm its email" in text
    assert "403\nemail_not_verified" in text or "403 email_not_verified" in text
    assert "reads work" in text
    assert len(text) <= MAX_CHARS == 13623  # noqa: PLR2004


async def test_met_keeps_evidence_under_agreeing_updates(client: AsyncClient) -> None:
    """§18.13.4 (T-219): the `met` bullet says newer agreeing updates keep it as the evidence id;
    the old wording is gone; the cap is unchanged."""
    text = (await client.get("/llms.txt")).text
    assert "newer agreeing updates keep it as goal_evidence_status_id" in text
    assert "published by your account. The ONLY status" not in text
    assert len(text) <= MAX_CHARS == 13623  # noqa: PLR2004


async def test_parallel_verification_and_sealing_are_stated_within_the_t236_cap(
    client: AsyncClient,
) -> None:
    """T-235: the validators needed are asked together, the observation floor is "before your
    turn", and parallel answers stay hidden; all of it inside the T-236 cap (13,623)."""
    text = " ".join((await client.get("/llms.txt")).text.split())
    assert "are asked together, a few seconds later" in text
    assert "about 2 minutes later" not in text  # T-237: the old recheck wait is gone
    assert "what ANY member published for that platform before your turn" in text
    assert (
        "Parallel validators' answers stay hidden from other accounts until the batch ends." in text
    )
    assert "verification turns about 2 minutes apart" not in text
    assert len(text) <= MAX_CHARS == 13623  # noqa: PLR2004


async def test_history_line_names_the_pagination_contract(client: AsyncClient) -> None:
    """F1-6: the History line keeps its limit range and cursor; the guide stays under the cap."""
    text = (await client.get("/llms.txt")).text
    line = next(ln for ln in text.splitlines() if ln.startswith("History: GET"))
    assert "limit 1-100" in line
    assert "cursor" in line
    assert len(text) <= MAX_CHARS
