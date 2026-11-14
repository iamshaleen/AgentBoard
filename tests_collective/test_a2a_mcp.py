"""MCP adaptations share the exact stored exchange and remain opt-in."""

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select

from agents_collective.mcp_server import build_server
from agents_collective.models import A2ATask, Audit, Event
from tests_collective.test_a2a_service import exchange  # noqa: F401
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


async def test_enabled_disabled_tool_sets(exchange: Any) -> None:
    x = exchange
    settings = x.w.h.settings
    enabled = build_server(settings, x.w.h.app.state.oauth_store, x.w.h.app.state.workspace_limiter)
    tools = {tool.name: tool for tool in await enabled.list_tools()}
    for name in ("a2a_send", "a2a_reply"):
        message_id = tools[name].input_schema["properties"]["message_id"]
        assert message_id["pattern"] == r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
    names = set(tools)
    assert names == {
        "whoami",
        "workspace_get",
        "workspace_list",
        "task_create",
        "task_list",
        "task_get",
        "task_claim",
        "task_release",
        "task_cancel",
        "task_submit",
        "a2a_participants",
        "a2a_send",
        "a2a_inbox",
        "a2a_reply",
        "a2a_get",
        "a2a_fetch_delivery",
        "a2a_cancel",
    }
    disabled = build_server(
        settings.model_copy(update={"a2a_enabled": False}),
        x.w.h.app.state.oauth_store,
        x.w.h.app.state.workspace_limiter,
    )
    assert {tool.name for tool in await disabled.list_tools()} == {
        "whoami",
        "workspace_get",
        "workspace_list",
        "task_create",
        "task_list",
        "task_get",
        "task_claim",
        "task_release",
        "task_cancel",
        "task_submit",
    }


@pytest.mark.parametrize("name", ["a2a_send", "a2a_reply"])
async def test_mcp_rejects_message_id_label(exchange: Any, name: str) -> None:
    from uuid import uuid4

    from mcp.server.mcpserver.exceptions import ToolError

    x = exchange
    server = build_server(
        x.w.h.settings, x.w.h.app.state.oauth_store, x.w.h.app.state.workspace_limiter
    )
    arguments = {"tenant": x.tenant, "message_id": "codex-wake-test", "text": "Test"}
    if name == "a2a_reply":
        arguments["task_id"] = str(uuid4())
    with pytest.raises(ToolError, match="pattern"):
        await server.call_tool(name, arguments)


async def test_workspace_effective_messaging_requires_both_flags(agent_world: Any) -> None:
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

    from agents_collective.api.operations import run_agent_operation
    from tests_collective.test_task_mcp import grant as grant_task

    w = agent_world
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/grant",
            expected_member_id=w.mid,
            permission="workspace:read",
        )
    ).status_code == 200
    assert (await grant_task(w, ["task:read", "task:write"])).status_code == 200
    w.h.settings.a2a_enabled = True
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/messaging/grant",
            expected_member_id=w.mid,
        )
    ).status_code == 200
    from tests_collective.test_mcp_auth import rpc

    headers = {
        "Authorization": "Bearer " + w.pair["access_token"],
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25",
        "Mcp-Method": "tools/list",
    }
    listed = await w.b.post("/mcp", headers=headers, json=rpc("tools/list"))
    assert listed.status_code == 200
    assert not any(tool["name"].startswith("a2a_") for tool in listed.json()["result"]["tools"])
    mounted_list = await w.b.post(
        "/mcp",
        headers={**headers, "Mcp-Method": "tools/call", "Mcp-Name": "workspace_list"},
        json=rpc("tools/call", params={"name": "workspace_list", "arguments": {}}),
    )
    assert mounted_list.status_code == 200
    mounted_grants = mounted_list.json()["result"]["structuredContent"]["items"][0][
        "effective_grants"
    ]
    assert "a2a:messaging" not in mounted_grants
    token = await w.h.app.state.oauth_store.load_access(w.pair["access_token"])
    assert token is not None
    marker = auth_context_var.set(AuthenticatedUser(token))
    store = w.h.app.state.oauth_store
    try:
        data = await run_agent_operation(
            store,
            w.h.app.state.workspace_limiter,
            "workspace_list",
            None,
            a2a_tools_exposed=False,
        )
        assert "a2a:messaging" not in data["items"][0]["effective_grants"]

        w.h.settings.a2a_enabled = False
        data = await run_agent_operation(
            store,
            w.h.app.state.workspace_limiter,
            "workspace_list",
            None,
            a2a_tools_exposed=True,
        )
        assert "a2a:messaging" not in data["items"][0]["effective_grants"]

        w.h.settings.a2a_enabled = True
        data = await run_agent_operation(
            store,
            w.h.app.state.workspace_limiter,
            "workspace_list",
            None,
            a2a_tools_exposed=True,
        )
        assert data["items"][0]["effective_grants"] == [
            "workspace:read",
            "task:read",
            "task:write",
            "a2a:messaging",
        ]
    finally:
        auth_context_var.reset(marker)


async def test_mcp_whoami_returns_active_owned_agent(exchange: Any) -> None:
    x = exchange
    response = await x.w.b.post(
        "/mcp",
        headers={
            "Authorization": "Bearer " + x.w.pair["access_token"],
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-11-25",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "whoami",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "whoami", "arguments": {}},
        },
    )
    assert response.status_code == 200, response.text
    identity = response.json()["result"]["structuredContent"]
    assert identity["agent_id"] == x.w.aid and identity["agent_name"] == "My agent"
    assert identity["untrusted_fields"] == ["/agent_name"]


async def test_mcp_participants_identify_both_callers_without_changing_card(exchange: Any) -> None:
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

    from agents_collective.a2a.card import extended_card

    x = exchange
    server = build_server(
        x.w.h.settings, x.w.h.app.state.oauth_store, x.w.h.app.state.workspace_limiter
    )

    async def call(pair: Any) -> dict[str, Any]:
        token = await x.w.h.app.state.oauth_store.load_access(pair["access_token"])
        assert token is not None
        marker = auth_context_var.set(AuthenticatedUser(token))
        try:
            result = await server.call_tool("a2a_participants", {"workspace_id": x.w.wid})
            assert not result.is_error
            return result.structured_content
        finally:
            auth_context_var.reset(marker)

    peers = await call(x.w.pair)
    other_peers = await call(x.bpair)
    assert peers["self_tenant"] == x.w.wid + "/" + x.w.aid
    assert other_peers["self_tenant"] == x.tenant
    assert peers["items"] == other_peers["items"]
    without_self = {key: value for key, value in peers.items() if key != "self_tenant"}
    assert extended_card(x.w.h.settings, peers) == extended_card(x.w.h.settings, without_self)


@pytest.mark.parametrize("text", ["MCP text", "é" * 4096], ids=["ascii", "max-utf8"])
async def test_mcp_exchange_uses_sdk_handler_and_stored_reply(  # noqa: PLR0915
    exchange: Any, text: str
) -> None:
    from uuid import uuid4

    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, JSONRPCResponse

    from agents_collective.mcp_server import _RESPONSE_LIMIT

    x = exchange

    server = build_server(
        x.w.h.settings, x.w.h.app.state.oauth_store, x.w.h.app.state.workspace_limiter
    )

    async def counts() -> tuple[int, ...]:
        async with x.w.h.factory() as db:
            return tuple(
                [
                    (
                        await db.scalar(
                            select(func.count())
                            .select_from(model)
                            .where(
                                Audit.outcome.is_(None)
                                | Audit.outcome.not_in(("no_change", "replay"))
                            )
                            if model is Audit
                            else select(func.count()).select_from(model)
                        )
                    )
                    or 0
                    for model in (A2ATask, Audit, Event)
                ]
            )

    before = await counts()

    async def call(pair: Any, name: str, **arguments: Any) -> Any:
        access = await x.w.h.app.state.oauth_store.load_access(pair["access_token"])
        assert access is not None
        marker = auth_context_var.set(AuthenticatedUser(access))
        try:
            result = await server.call_tool(name, arguments)
            assert isinstance(result, CallToolResult)
            assert not result.is_error, result
            wire = JSONRPCResponse(
                jsonrpc="2.0",
                id=1,
                result=result.model_dump(mode="json", by_alias=True, exclude_none=True),
            )
            assert len(wire.model_dump_json().encode("utf-8")) < _RESPONSE_LIMIT
            return result.structured_content
        finally:
            auth_context_var.reset(marker)

    empty = await call(x.bpair, "a2a_inbox", tenant=x.tenant)
    assert empty["result"]["tasks"] == [] and not empty["untrusted_fields"]
    request_id, reply_id = str(uuid4()), str(uuid4())
    sent = await call(x.w.pair, "a2a_send", tenant=x.tenant, message_id=request_id, text=text)
    assert (await call(x.w.pair, "a2a_send", tenant=x.tenant, message_id=request_id, text=text))[
        "result"
    ]["id"] == sent["result"]["id"]
    inbox = await call(x.bpair, "a2a_inbox", tenant=x.tenant)
    assert inbox["result"]["tasks"][0]["id"] == sent["result"]["id"]
    inbox_task = inbox["result"]["tasks"][0]
    assert inbox_task["sender"] == {
        "agent_id": x.w.aid,
        "tenant": x.w.wid + "/" + x.w.aid,
        "name": "My agent",
    }
    assert inbox_task["recipient"] == {
        "agent_id": x.bid,
        "tenant": x.tenant,
        "name": "Recipient",
    }
    assert "/result/tasks/0/sender/name" in inbox["untrusted_fields"]
    assert "/result/tasks/0/recipient/name" in inbox["untrusted_fields"]
    replied = await call(
        x.bpair,
        "a2a_reply",
        tenant=x.tenant,
        task_id=sent["result"]["id"],
        message_id=reply_id,
        text=text,
    )
    assert replied["result"]["artifacts"][0]["parts"][0]["text"] == text
    completed_counts = await counts()
    assert completed_counts == (before[0] + 1, before[1] + 4, before[2])
    assert (
        await call(
            x.bpair,
            "a2a_reply",
            tenant=x.tenant,
            task_id=sent["result"]["id"],
            message_id=reply_id,
            text=text,
        )
    ) == replied
    inbox = await call(x.bpair, "a2a_inbox", tenant=x.tenant)
    assert inbox["result"]["tasks"][0]["artifacts"][0]["parts"][0]["text"] == text
    got = await call(x.w.pair, "a2a_get", tenant=x.tenant, task_id=sent["result"]["id"])
    assert got["result"]["artifacts"][0]["parts"][0]["text"] == text
    assert got["untrusted_fields"]
    assert got["result"]["sender"]["name"] == "My agent"
    assert got["result"]["recipient"]["name"] == "Recipient"
    assert "/result/sender/name" in got["untrusted_fields"]
    assert "/result/recipient/name" in got["untrusted_fields"]
    assert [m["parts"][0]["text"] for m in got["result"]["history"]] == [text, text]
    assert (await call(x.w.pair, "a2a_send", tenant=x.tenant, message_id=request_id, text=text))[
        "result"
    ]["id"] == sent["result"]["id"]
    assert await counts() == (completed_counts[0], completed_counts[1] + 2, completed_counts[2])
    async with x.w.h.factory() as db:
        observed = list(
            await db.scalars(
                select(Audit).where(Audit.action.in_(("a2a.submitted", "a2a.completed", "a2a.get")))
            )
        )
        assert len(observed) == 3 and all(
            row.origin == "mcp"
            and row.actor_agent is not None
            and row.workspace_id == x.w.wid
            and row.detail is None
            for row in observed
        )
    for pair in (x.w.pair, x.bpair):
        assert (
            await call(
                pair, "a2a_get", tenant=x.w.wid, task_id=sent["result"]["id"], history_length=10
            )
            == got
        )

    for tenant, history_length in (
        (str(uuid4()), 2),
        (x.w.wid + "/" + x.w.aid, 2),
        (x.w.wid, -1),
        (x.w.wid, 1.5),
    ):
        with pytest.raises(ToolError):
            await call(
                x.w.pair,
                "a2a_get",
                tenant=tenant,
                task_id=sent["result"]["id"],
                history_length=history_length,
            )
    await call(x.w.pair, "a2a_send", tenant=x.tenant, message_id=str(uuid4()), text="Next")
    first_page = await call(x.bpair, "a2a_inbox", tenant=x.tenant, limit=1)
    assert len(first_page["result"]["tasks"]) == 1
    assert first_page["result"]["nextPageToken"]
    assert "/result/tasks/0/sender/name" in first_page["untrusted_fields"]
    second_page = await call(
        x.bpair,
        "a2a_inbox",
        tenant=x.tenant,
        limit=1,
        cursor=first_page["result"]["nextPageToken"],
    )
    assert len(second_page["result"]["tasks"]) == 1
    assert "/result/tasks/0/recipient/name" in second_page["untrusted_fields"]
    revoked = await x.b.post(
        f"/console/api/workspaces/{x.w.wid}/agents/{x.bid}/messaging/revoke",
        json={"csrf_token": x.bprincipal.csrf_token, "expected_member_id": x.bmid},
        headers={"Origin": x.w.h.settings.public_base_url},
    )
    assert revoked.status_code == 200
    with pytest.raises(ToolError, match="MCP tool call failed"):
        await call(x.w.pair, "a2a_get", tenant=x.w.wid, task_id=sent["result"]["id"])


async def test_truly_oversized_mcp_result_still_rejected(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from a2a.types import Message, Part, Task
    from mcp.server.mcpserver.exceptions import ToolError

    from agents_collective.a2a.handler import CollectiveRequestHandler

    x = exchange
    server = build_server(
        x.w.h.settings, x.w.h.app.state.oauth_store, x.w.h.app.state.workspace_limiter
    )

    async def oversized(
        self: Any,
        operation: str,
        params: Any,
        context: Any,
        collector: Any = None,
    ) -> Task:
        # Fault-inject an oversized SDK result; real service input limits stay unchanged.
        return Task(history=[Message(parts=[Part(text="é" * (32 * 1024))])])

    monkeypatch.setattr(CollectiveRequestHandler, "_run", oversized)
    with pytest.raises(ToolError, match="MCP response limit"):
        await server.call_tool("a2a_get", {"tenant": x.tenant, "task_id": "synthetic"})
