"""Mounted MCP task consent and independent read/write boundaries."""

# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_mcp_auth import _VERSIONS, rpc
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


async def call(w: Any, name: str, *, version: str = "2025-11-25", **arguments: Any) -> Any:
    return await w.b.post(
        "/mcp",
        headers={
            "Authorization": "Bearer " + w.pair["access_token"],
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": version,
            "Mcp-Method": "tools/call",
            "Mcp-Name": name,
        },
        json=rpc(
            "tools/call",
            version=version,
            params={"name": name, "arguments": {"workspace_id": w.wid, **arguments}},
        ),
    )


async def grant(w: Any, permissions: list[str]) -> Any:
    return await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/grant",
        expected_member_id=w.mid,
        permissions=permissions,
    )


@pytest.mark.parametrize("version", _VERSIONS)
async def test_mounted_task_grants_replay_and_strict_schemas(
    agent_world: Any, version: str
) -> None:
    w = agent_world
    args = dict(idempotency_key=str(uuid4()), title="Private canary", description="Peer text")
    assert (await call(w, "task_create", version=version, **args)).json()["result"]["isError"]
    assert (await grant(w, ["task:write"])).status_code == 200
    result = await call(w, "task_create", version=version, **args)
    assert result.status_code == 200 and not result.json()["result"].get("isError"), result.text
    receipt = result.json()["result"]["structuredContent"]
    assert "Private canary" not in result.text
    assert (await call(w, "task_list", version=version)).json()["result"]["isError"]
    assert (await grant(w, ["task:read"])).status_code == 200
    listing = await call(w, "task_list", version=version)
    assert not listing.json()["result"].get("isError"), listing.text
    page = listing.json()["result"]["structuredContent"]
    assert page["items"][0]["title"] == "Private canary" and page["untrusted_fields"]
    tid = receipt["task_id"]
    assert (
        not (await call(w, "task_get", version=version, task_id=tid))
        .json()["result"]
        .get("isError")
    )
    invalid = await call(w, "task_create", version=version, **args, dependencies=[])
    assert invalid.json().get("error") or invalid.json()["result"].get("isError"), invalid.text
    wrong_type = await call(
        w,
        "task_claim",
        version=version,
        task_id=tid,
        idempotency_key="wrong-type",
        attempt_id="null",
    )
    assert wrong_type.json().get("error") or wrong_type.json()["result"].get(
        "isError"
    ), wrong_type.text
    claimed = await call(w, "task_claim", version=version, task_id=tid, idempotency_key="claim")
    assert not claimed.json()["result"].get("isError"), claimed.text
    attempt = claimed.json()["result"]["structuredContent"]["attempt_id"]
    assert (
        not (
            await call(
                w,
                "task_release",
                version=version,
                task_id=tid,
                attempt_id=attempt,
                idempotency_key="release",
            )
        )
        .json()["result"]
        .get("isError")
    )
    assert (
        not (await call(w, "task_cancel", version=version, task_id=tid, idempotency_key="cancel"))
        .json()["result"]
        .get("isError")
    )
    revoked = await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/tasks/revoke",
        expected_member_id=w.mid,
        permissions=["task:read", "task:write"],
    )
    assert revoked.status_code == 200
    for name, fields in (("task_create", args), ("task_get", dict(task_id=tid))):
        denied = await call(w, name, version=version, **fields)
        assert denied.json()["result"]["isError"] and "Private canary" not in denied.text


async def test_same_member_agents_have_distinct_receipt_scopes(agent_world: Any) -> None:
    from types import SimpleNamespace

    w = agent_world
    assert (await grant(w, ["task:write"])).status_code == 200
    second = SimpleNamespace(**vars(w))
    second.pair = await token_pair(w.h, w.b)
    token = await w.h.app.state.oauth_store.load_access(second.pair["access_token"])
    assert token is not None and token.claims
    registered = await w.post(
        "/console/api/agents", family_id=token.claims["family_id"], name="Second task agent"
    )
    assert registered.status_code == 201
    second.aid = registered.json()["id"]
    assert (await grant(second, ["task:write"])).status_code == 200
    args = dict(title="Shared task", idempotency_key="same-member-key")
    first = await call(w, "task_create", **args)
    other = await call(second, "task_create", **args)
    assert not first.json()["result"].get("isError"), first.text
    assert not other.json()["result"].get("isError"), other.text
    one = first.json()["result"]["structuredContent"]
    two = other.json()["result"]["structuredContent"]
    assert one["task_id"] != two["task_id"]
    assert (await call(w, "task_create", **args)).json()["result"]["structuredContent"] == one
    assert (await call(second, "task_create", **args)).json()["result"]["structuredContent"] == two
