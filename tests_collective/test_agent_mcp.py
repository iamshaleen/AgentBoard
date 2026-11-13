"""Real mounted SDK calls prove explicit grants, trusted provenance and isolated quotas."""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import json
import re
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from agents_collective.api.operations import OPERATIONS, run_agent_operation
from agents_collective.errors import ForbiddenRole
from tests_collective.test_agents import (
    agent_world,  # noqa: F401
    grant,
)
from tests_collective.test_isolation_matrix import _policy_snapshot
from tests_collective.test_mcp_auth import _VERSIONS, rpc
from tests_collective.test_oauth_consent import Inputs
from tests_collective.test_oauth_flow import (
    mounted_flow,  # noqa: F401
    token_pair,
)


async def read(
    w: Any, *, token: str | None = None, wid: str | None = None, version: str = "2025-11-25"
) -> Any:
    return await w.b.post(
        "/mcp",
        headers={
            "Authorization": "Bearer " + (token or w.pair["access_token"]),
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": version,
            "Mcp-Method": "tools/call",
            "Mcp-Name": "workspace_get",
        },
        json=rpc(
            "tools/call",
            version=version,
            params={"name": "workspace_get", "arguments": {"workspace_id": wid or w.wid}},
        ),
    )


async def test_workspace_list_only_current_agent_grants(agent_world: Any) -> None:
    from uuid import uuid4

    from sqlalchemy import select, update

    from agents_collective.db import utcnow
    from agents_collective.models import AgentWorkspace, AuditIntent, Member, Workspace
    from agents_collective.models.agent import WORKSPACE_GRANT_CAP
    from tests_collective.test_task_mcp import grant as grant_task

    w = agent_world


    async def list_workspaces(
        arguments: dict[str, Any], *, token: str | None = None
    ) -> dict[str, Any]:
        response = await w.b.post(
            "/mcp",
            headers={
                "Authorization": "Bearer " + (token or w.pair["access_token"]),
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-11-25",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "workspace_list",
            },
            json=rpc(
                "tools/call",
                params={"name": "workspace_list", "arguments": arguments},
            ),
        )
        assert response.status_code == 200, response.text
        return response.json()["result"]

    empty = {"items": [], "untrusted_fields": []}
    before = await _policy_snapshot(w.h)
    assert (await list_workspaces({}))["structuredContent"] == empty
    after = await _policy_snapshot(w.h)
    rows = _audit_delta(before, after)
    assert len(rows) == 1
    assert rows[0]["action"] == "workspace.list"
    assert rows[0]["workspace_id"] is None
    assert rows[0]["actor_agent"] == w.aid
    assert rows[0]["actor_user"] == w.actor.user_id
    success_id = rows[0]["id"]
    assert (await list_workspaces({"workspace_id": w.wid}))["isError"]
    rows = _audit_delta(after, await _policy_snapshot(w.h))
    assert all(row["action"] != "workspace.list" for row in rows)

    assert (await grant_task(w, ["task:read"])).status_code == 200
    assert (await list_workspaces({}))["structuredContent"] == empty

    other = await token_pair(w.h, w.b)
    before_denial = await _policy_snapshot(w.h)
    assert (await list_workspaces({}, token=other["access_token"]))["isError"]
    (denial,) = _audit_delta(before_denial, await _policy_snapshot(w.h))
    assert (denial["action"], denial["origin"], denial["outcome"]) == (
        "workspace.list",
        "mcp",
        "denied",
    )
    assert all(
        denial[field] is None
        for field in ("actor_user", "actor_agent", "workspace_id", "target", "task_id")
    )
    async with w.h.factory() as db:
        intents = await db.execute(
            select(
                AuditIntent.audit_id, AuditIntent.action, AuditIntent.origin, AuditIntent.outcome
            )
            .where(AuditIntent.audit_id.in_((success_id, denial["id"])))
            .order_by(AuditIntent.sequence)
        )
        assert intents.all() == [
            (success_id, "workspace.list", "mcp", "success"),
            (denial["id"], "workspace.list", "mcp", "denied"),
        ]
    store = w.h.app.state.oauth_store
    principal = await store.load_access(other["access_token"])
    assert principal is not None and principal.claims
    assert (
        await w.post(
            "/console/api/agents", family_id=principal.claims["family_id"], name="Other agent"
        )
    ).status_code == 201
    assert (await grant(w)).status_code == 200
    assert (await list_workspaces({}, token=other["access_token"]))["structuredContent"] == empty
    assert (await grant_task(w, ["task:read", "task:write"])).status_code == 200
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
    data = (await list_workspaces({}))["structuredContent"]
    assert data["untrusted_fields"] == ["/items/0/name"]
    (item,) = data["items"]
    assert set(item) == {"id", "name", "effective_grants", "state", "secret_scan", "created_at"}
    assert (item["id"], item["state"]) == (w.wid, "active")
    assert item["effective_grants"] == ["workspace:read", "task:read"]
    detail = (await read(w)).json()["result"]["structuredContent"]
    assert detail["effective_grants"] == item["effective_grants"]
    assert "role" not in detail
    async with w.h.factory.begin() as db:
        await db.execute(update(Workspace).where(Workspace.id == w.wid).values(state="archived"))
    archived = (await list_workspaces({}))["structuredContent"]["items"][0]
    assert archived["state"] == "archived"
    assert archived["effective_grants"] == ["workspace:read", "task:read"]
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(left_at=utcnow()))
        db.add(Member(id=str(uuid4()), workspace_id=w.wid, user_id=w.actor.user_id, role="owner"))
    assert (await list_workspaces({}))["structuredContent"] == empty

    ids = [str(uuid4()) for _ in range(WORKSPACE_GRANT_CAP - 1)]
    async with w.h.factory.begin() as db:
        db.add_all(
            Workspace(
                id=wid,
                name="x" * 80,
                owner_user_id=w.actor.user_id,
                state="deleting" if wid == ids[0] else "active",
            )
            for wid in ids
        )
        await db.flush()
        members = [
            Member(id=str(uuid4()), workspace_id=wid, user_id=w.actor.user_id, role="owner")
            for wid in ids
        ]
        db.add_all(members)
        await db.flush()
        db.add_all(
            AgentWorkspace(
                agent_id=w.aid,
                workspace_id=member.workspace_id,
                member_id=member.id,
                permission="workspace:read",
            )
            for member in members
        )
    result = await list_workspaces({})
    data = result["structuredContent"]
    assert [item["id"] for item in data["items"]] == sorted(ids[1:])
    assert data["untrusted_fields"] == [f"/items/{i}/name" for i in range(len(ids) - 1)]
    assert len(json.dumps(result).encode()) < 64 * 1024


async def test_mounted_read_grant_refresh_and_revoke(agent_world: Any) -> None:
    w = agent_world
    denied = await read(w)
    assert denied.status_code == 200 and denied.json()["result"]["isError"]
    assert (await grant(w)).status_code == 200
    result = await read(w)
    assert result.status_code == 200 and not result.json()["result"].get("isError"), result.text
    data = result.json()["result"]["structuredContent"]
    assert data["effective_grants"] == ["workspace:read"]
    assert "role" not in data
    assert data["untrusted_fields"] == ["/name", "/brief"]
    assert w.actor.user_id not in result.text and w.family not in result.text
    other = await token_pair(w.h, w.b)
    assert (await read(w, token=other["access_token"])).json()["result"]["isError"]
    assert (await read(w, wid="00000000-0000-0000-0000-000000000000")).json()["result"]["isError"]
    rotated = await w.b.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": w.pair["refresh_token"],
            "client_id": w.h.client.client_id,
            "resource": w.h.settings.public_base_url + "/mcp",
        },
    )
    assert rotated.status_code == 200, rotated.text
    w.pair = rotated.json()
    assert not (await read(w)).json()["result"].get("isError")
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/revoke", expected_member_id=w.mid
        )
    ).status_code == 200
    assert (await read(w)).json()["result"]["isError"]


async def test_agent_runner_fences_operation_name(
    agent_world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

    w = agent_world
    assert (await grant(w)).status_code == 200
    token = await w.h.app.state.oauth_store.load_access(w.pair["access_token"])
    assert token is not None
    marker = auth_context_var.set(AuthenticatedUser(token))
    try:
        from agents_collective.api import operations

        async def forbidden_dispatch(*args: Any, **kwargs: Any) -> None:
            pytest.fail("Forbidden operation entered the agent domain runner")

        with monkeypatch.context() as patch:
            patch.setattr(operations, "_run_agent_operation", forbidden_dispatch)
            for name in OPERATIONS:
                if name not in {
                    "workspace_get",
                    "workspace_list",
                    "task_create",
                    "task_list",
                    "task_get",
                    "task_claim",
                    "task_release",
                    "task_cancel",
                    "task_submit",
                }:
                    with pytest.raises(ForbiddenRole):
                        await run_agent_operation(
                            w.h.app.state.oauth_store, w.h.app.state.workspace_limiter, name, w.wid
                        )
        from agents_collective.errors import CollectiveError, ValidationFailed

        store = w.h.app.state.oauth_store
        limiter = w.h.app.state.workspace_limiter
        for workspace_id, kwargs in (
            (w.wid, {}),
            (None, {"task_id": w.wid}),
            (None, {"payload": {"limit": 1}}),
        ):
            with pytest.raises(ValidationFailed):
                await run_agent_operation(store, limiter, "workspace_list", workspace_id, **kwargs)
        with pytest.raises(ValidationFailed):
            await run_agent_operation(store, limiter, "workspace_get", None)

        for name in (
            "task_create",
            "task_list",
            "task_get",
            "task_claim",
            "task_release",
            "task_cancel",
            "task_submit",
            "task_submit",
        ):
            with pytest.raises(CollectiveError):
                await run_agent_operation(
                    w.h.app.state.oauth_store, w.h.app.state.workspace_limiter, name, w.wid
                )
        assert (
            await run_agent_operation(
                w.h.app.state.oauth_store, w.h.app.state.workspace_limiter, "workspace_get", w.wid
            )
        )["effective_grants"] == ["workspace:read"]
    finally:
        auth_context_var.reset(marker)


@pytest.mark.parametrize("mutation", ["revoke", "disable"])
@pytest.mark.parametrize("saturation", ["family", "owner", "workspace"])
async def test_exhausted_agent_reads_preserve_human_revoke_and_disable(
    agent_world: Any, monkeypatch: pytest.MonkeyPatch, mutation: str, saturation: str
) -> None:
    w = agent_world
    assert (await grant(w)).status_code == 200
    second = await token_pair(w.h, w.b)
    access = await w.h.app.state.oauth_store.load_access(second["access_token"])
    assert access is not None and access.claims
    registered = await w.post(
        "/console/api/agents", family_id=access.claims["family_id"], name="Control agent"
    )
    assert registered.status_code == 201
    aid2 = registered.json()["id"]
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{aid2}/grant",
            expected_member_id=w.mid,
            permission="workspace:read",
        )
    ).status_code == 200
    clock = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: clock)
    if saturation in {"family", "owner"}:
        # The owned families share only the owner bucket. All reads use real SDK transport.
        if saturation == "owner":
            monkeypatch.setattr(
                w.h.app.state.oauth_store,
                "settings",
                w.h.settings.model_copy(update={"rl_api_read_per_minute": 120}),
            )
        for _ in range(121):
            await read(w)
        assert (await read(w)).status_code == 429
    # Exhaust real configure routes (idempotent requests still consume configuration quota).
    for _ in range(21):
        await grant(w)
    assert (await grant(w)).status_code == 429
    if saturation == "workspace":
        # Exhaust both earlier shared human gates using actual routes.
        for peer in ("198.51.100.11", "203.0.113.11"):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=w.h.app, client=(peer, 1234)),
                base_url=w.h.settings.public_base_url,
                cookies=w.b.cookies,
            ) as client:
                for _ in range(60):
                    await client.get("/console/api/workspaces")
        # A fresh network has no shared IP quota consumption: this denial proves the user gate.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=w.h.app, client=("192.0.2.11", 1234)),
            base_url=w.h.settings.public_base_url,
            cookies=w.b.cookies,
        ) as client:
            assert (await client.get("/console/api/workspaces")).status_code == 429
        # Also exhaust the original shared IP gate; control routes must survive both gates.
        for _ in range(61):
            await w.b.get("/console/api/workspaces")
    control_markup = ""
    for path in ("/console/agents", "/console/api/agents", "/console/api/agent-connections"):
        response = await w.b.get(path)
        assert response.status_code == 200, response.text
        if path == "/console/agents":
            control_markup = response.text
    path = (
        f"/console/api/agents/{w.aid}/disable"
        if mutation == "disable"
        else f"/console/api/workspaces/{w.wid}/agents/{w.aid}/revoke"
    )
    form = re.search(
        r"<form method='post' action='(" + re.escape(path) + r")'>(.*?)</form>",
        control_markup,
        re.DOTALL,
    )
    assert form is not None
    fields = Inputs(form.group(2)).fields
    assert fields["csrf_token"]
    submitted = await w.b.post(
        form.group(1), json=fields, headers={"Origin": w.h.settings.public_base_url}
    )
    assert submitted.status_code == 200, submitted.text
    clock += 61
    denied = await read(w)
    assert denied.status_code == 200 and denied.json()["result"]["isError"]
    assert not (await read(w, token=second["access_token"])).json()["result"].get("isError")


async def test_mounted_registered_bob_agent_cannot_read_alice_workspace(agent_world: Any) -> None:
    w = agent_world
    h = w.h
    assert (await grant(w)).status_code == 200
    assert not (await read(w)).json()["result"].get("isError")
    async with h.browser() as bob:
        locator = await h.bound(bob)
        await h.login(bob, locator, code="second-owner-agent-isolation")
        pair = await token_pair(h, bob)
        connection = await h.app.state.oauth_store.load_access(pair["access_token"])
        assert (
            connection is not None and connection.claims and connection.subject != w.actor.user_id
        )
        csrf = Inputs((await bob.get("/console/agents")).text).fields["csrf_token"]
        headers = {"Origin": h.settings.public_base_url}
        registered = await bob.post(
            "/console/api/agents",
            json={
                "family_id": connection.claims["family_id"],
                "name": "Bobs own enabled agent",
                "csrf_token": csrf,
            },
            headers=headers,
        )
        assert registered.status_code == 201 and not registered.json()["disabled"]
        aid = registered.json()["id"]
        own = await bob.post(
            "/console/api/workspaces",
            json={"name": "Bobs own workspace", "csrf_token": csrf},
            headers=headers,
        )
        assert own.status_code == 201
        wid = own.json()["id"]
        mid = (await bob.get(f"/console/api/workspaces/{wid}/members")).json()["self_member_id"]
        granted = await bob.post(
            f"/console/api/workspaces/{wid}/agents/{aid}/grant",
            json={
                "expected_member_id": mid,
                "permission": "workspace:read",
                "csrf_token": csrf,
            },
            headers=headers,
        )
        assert granted.status_code == 200
        before = await _policy_snapshot(h)
        # Alice's cookie is deliberately still on this client: only Bob's real bearer authorizes.
        success = await read(w, token=pair["access_token"], wid=wid)
        assert (
            success.status_code == 200
            and success.json()["result"]["structuredContent"]["id"] == wid
        )
        denied = await read(w, token=pair["access_token"])
        unknown = await read(
            w, token=pair["access_token"], wid="00000000-0000-0000-0000-000000000000"
        )
        assert denied.status_code == unknown.status_code == 200
        assert (
            denied.json()
            == unknown.json()
            == {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "content": [{"type": "text", "text": "MCP tool call failed"}],
                    "isError": True,
                },
            }
        )
        stolen = await bob.post(
            "/console/api/agents",
            json={
                "family_id": w.family,
                "name": "Stolen connection",
                "csrf_token": csrf,
            },
            headers=headers,
        )
        stolen_grant = await bob.post(
            f"/console/api/workspaces/{wid}/agents/{w.aid}/grant",
            json={
                "expected_member_id": mid,
                "permission": "workspace:read",
                "csrf_token": csrf,
            },
            headers=headers,
        )
        foreign_workspace_grant = await bob.post(
            f"/console/api/workspaces/{w.wid}/agents/{aid}/grant",
            json={"expected_member_id": mid, "permission": "workspace:read", "csrf_token": csrf},
            headers=headers,
        )
        assert (
            stolen.status_code
            == stolen_grant.status_code
            == foreign_workspace_grant.status_code
            == 404
        )
        after = await _policy_snapshot(h)
        assert {k: v for k, v in before.items() if k != "ac_audit"} == {
            k: v for k, v in after.items() if k != "ac_audit"
        }
        added = _audit_delta(before, after)
        assert sorted(
            (
                row["action"],
                row["origin"],
                row["outcome"],
                row["actor_user"],
                row["actor_agent"],
                row["workspace_id"],
            )
            for row in added
        ) == sorted(
            [
                ("workspace.get", "mcp", "success", connection.subject, aid, wid),
                ("workspace.get", "mcp", "denied", connection.subject, aid, w.wid),
                (
                    "workspace.get",
                    "mcp",
                    "denied",
                    connection.subject,
                    aid,
                    "00000000-0000-0000-0000-000000000000",
                ),
                ("agent_register.refused", "rest", "denied", connection.subject, None, None),
                ("agent_grant.refused", "rest", "denied", connection.subject, None, wid),
                ("agent_grant.refused", "rest", "denied", connection.subject, None, w.wid),
            ]
        )
        assert all(row["detail"] is None for row in added if row["origin"] == "mcp")
        assert sorted(
            (row["action"], row["workspace_id"] or "", row["detail"]["reason"])
            for row in added
            if row["origin"] == "rest"
        ) == sorted(
            [
                ("agent_register.refused", "", "agent_not_found"),
                ("agent_grant.refused", wid, "agent_not_found"),
                ("agent_grant.refused", w.wid, "workspace_not_found"),
            ]
        )
        assert not (await read(w)).json()["result"].get("isError")
        assert (
            not (await read(w, token=pair["access_token"], wid=wid)).json()["result"].get("isError")
        )


@pytest.mark.parametrize("version", _VERSIONS)
@pytest.mark.parametrize("accept", ["application/json", "application/json, text/event-stream"])
async def test_workspace_get_profiles_schema_and_annotations(
    agent_world: Any, version: str, accept: str
) -> None:
    w = agent_world
    assert (await grant(w)).status_code == 200
    headers = {
        "Authorization": "Bearer " + w.pair["access_token"],
        "Accept": accept,
        "MCP-Protocol-Version": version,
        "Mcp-Method": "tools/list",
    }
    listed = await w.b.post("/mcp", headers=headers, json=rpc("tools/list", version=version))
    assert listed.status_code == 200
    tools = {t["name"]: t for t in listed.json()["result"]["tools"]}
    assert set(tools) == {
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
    list_tool = tools["workspace_list"]
    assert list_tool["inputSchema"]["properties"] == {}
    assert list_tool["inputSchema"]["additionalProperties"] is False
    assert set(list_tool["outputSchema"]["properties"]) == {"items", "untrusted_fields"}
    assert set(list_tool["outputSchema"]["$defs"]["AgentWorkspaceListItem"]["properties"]) == {
        "id",
        "name",
        "state",
        "effective_grants",
        "secret_scan",
        "created_at",
    }
    assert list_tool["annotations"] == tools["workspace_get"]["annotations"]
    tool = tools["workspace_get"]
    assert set(tool["inputSchema"]["properties"]) == {"workspace_id"}
    assert tool["inputSchema"]["required"] == ["workspace_id"]
    assert tool["inputSchema"]["properties"]["workspace_id"]["type"] == "string"
    assert set(tool["outputSchema"]["properties"]) == {
        "id",
        "name",
        "brief",
        "brief_version",
        "state",
        "effective_grants",
        "secret_scan",
        "created_at",
        "untrusted_fields",
    }
    for key, value in {
        "readOnlyHint": True,
        "idempotentHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    }.items():
        assert tool["annotations"][key] is value
    response = await w.b.post(
        "/mcp",
        headers={**headers, "Mcp-Method": "tools/call", "Mcp-Name": "workspace_get"},
        json=rpc(
            "tools/call",
            version=version,
            params={"name": "workspace_get", "arguments": {"workspace_id": w.wid}},
        ),
    )
    assert response.status_code == 200 and not response.json()["result"].get(
        "isError"
    ), response.text
    assert response.json()["result"]["structuredContent"]["effective_grants"] == ["workspace:read"]
    assert "role" not in response.json()["result"]["structuredContent"]
    assert response.json()["result"]["structuredContent"]["untrusted_fields"] == ["/name", "/brief"]
    assert (
        "mcp-session-id" not in response.headers
        and "text/event-stream" not in response.headers["content-type"]
    )


def _audit_delta(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    assert {key: value for key, value in before.items() if key != "ac_audit"} == {
        key: value for key, value in after.items() if key != "ac_audit"
    }
    old = {row["id"]: row for row in before["ac_audit"]}
    new = {row["id"]: row for row in after["ac_audit"]}
    assert all(new.get(key) == row for key, row in old.items())
    added = [row for key, row in new.items() if key not in old]
    assert all(
        row["target"] is None and row["ip_net"] is None and row["task_id"] is None for row in added
    )
    return added


_GUARD_CASES = [
    ("cookie-only", 401),
    ("session-bearer", 401),
    ("api-key", 401),
    ("refresh", 401),
    ("google-token", 401),
    ("query-token-only", 401),
    ("duplicate-auth", 401),
    ("host", 400),
    ("origin", 403),
    ("duplicate-host", 400),
    ("duplicate-origin", 403),
    ("accept-sse", 406),
    ("media", 400),
    ("missing-media", 400),
    ("malformed", 400),
    ("argument-shape", None),
    ("invalid-id", 200),
    ("query-workspace-spoof", 200),
    *[("http-" + m, 405) for m in ("GET", "HEAD", "DELETE", "PUT", "PATCH", "OPTIONS")],
    ("missing-argument", 200),
    ("argument-type", 200),
]
_MODERN_CASES = [
    ("method-mismatch", 400),
    ("name-mismatch", 400),
    ("missing-method", 400),
    ("missing-name", 400),
    ("version-mismatch", 400),
    ("missing-meta", 400),
    ("missing-capabilities", 400),
    ("duplicate-version", 400),
    ("duplicate-method", 400),
    ("duplicate-name", 400),
    ("unsupported-profile", 400),
]


@pytest.mark.parametrize(
    "version,case,status",
    [(v, c, s) for v in _VERSIONS for c, s in _GUARD_CASES]
    + [("2026-07-28", c, s) for c, s in _MODERN_CASES],
)
async def test_workspace_get_applicable_guards_no_domain_effect(  # noqa: PLR0912
    agent_world: Any,
    caplog: pytest.LogCaptureFixture,
    version: str,
    case: str,
    status: int | None,
) -> None:
    from mcp.types import CLIENT_CAPABILITIES_META_KEY, PROTOCOL_VERSION_META_KEY

    from agents_collective.auth.api_keys import issue_api_key
    from agents_collective.logging import JsonFormatter

    w = agent_world
    assert (await grant(w)).status_code == 200
    assert not (await read(w, version=version)).json()["result"].get("isError")
    sentinel = "workspace-guard-private-sentinel"
    headers = {
        "Authorization": "Bearer " + w.pair["access_token"],
        "Accept": "application/json",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": version,
        "Mcp-Method": "tools/call",
        "Mcp-Name": "workspace_get",
    }
    payload = rpc(
        "tools/call",
        version=version,
        params={"name": "workspace_get", "arguments": {"workspace_id": w.wid}},
    )
    url = "/mcp"
    duplicate: tuple[str, str] | None = None
    method = "POST"
    if case in {"cookie-only", "query-token-only"}:
        headers.pop("Authorization")
        if case == "query-token-only":
            url += "?access_token=" + w.pair["access_token"]
    elif case == "session-bearer":
        headers["Authorization"] = "Bearer " + w.b.cookies["ac_session"]
    elif case == "api-key":
        issued_key = await issue_api_key(
            w.h.factory, w.h.settings, w.actor.user_id, "Purpose-only identity"
        )
        headers["Authorization"] = "Bearer " + issued_key.full_key
    elif case == "refresh":
        headers["Authorization"] = "Bearer " + w.pair["refresh_token"]
    elif case == "google-token":
        headers["Authorization"] = "Bearer eyJhbGciOiJSUzI1NiJ9.synthetic.signature"
    elif case == "duplicate-auth":
        duplicate = ("Authorization", headers["Authorization"])
    elif case in {"host", "origin"}:
        headers[case.title()] = "evil.example" if case == "host" else "https://evil.example"
    elif case in {"duplicate-host", "duplicate-origin"}:
        key = "Host" if case == "duplicate-host" else "Origin"
        headers[key] = (
            urlsplit(w.h.settings.public_base_url).netloc
            if key == "Host"
            else w.h.settings.public_base_url
        )
        duplicate = (key, headers[key])
    elif case == "accept-sse":
        headers["Accept"] = "text/event-stream"
    elif case == "media":
        headers["Content-Type"] = "text/plain"
    elif case == "missing-media":
        headers.pop("Content-Type")
    elif case == "argument-shape":
        payload["params"]["arguments"] = [sentinel]
    elif case == "invalid-id":
        payload["params"]["arguments"]["workspace_id"] = sentinel
    elif case == "query-workspace-spoof":
        payload["params"]["arguments"]["workspace_id"] = "00000000-0000-0000-0000-000000000000"
        url += "?workspace_id=" + w.wid + "&permission=workspace:read&agent_id=" + w.aid
    elif case == "missing-argument":
        payload["params"]["arguments"] = {}
    elif case == "argument-type":
        payload["params"]["arguments"]["workspace_id"] = {"private": sentinel}
    elif case.startswith("http-"):
        method = case.removeprefix("http-")
    elif case.startswith("duplicate-"):
        routing = {
            "duplicate-version": "MCP-Protocol-Version",
            "duplicate-method": "Mcp-Method",
            "duplicate-name": "Mcp-Name",
        }
        key = routing[case]
        duplicate = (key, headers[key])
    elif case == "method-mismatch":
        headers["Mcp-Method"] = "tools/list"
    elif case == "name-mismatch":
        headers["Mcp-Name"] = "whoami"
    elif case in {"missing-method", "missing-name"}:
        headers.pop("Mcp-Method" if case == "missing-method" else "Mcp-Name")
    elif case == "version-mismatch":
        payload["params"]["_meta"][PROTOCOL_VERSION_META_KEY] = "2025-11-25"
    elif case == "missing-meta":
        payload["params"].pop("_meta")
    elif case == "missing-capabilities":
        payload["params"]["_meta"].pop(CLIENT_CAPABILITIES_META_KEY)
    elif case == "unsupported-profile":
        headers["MCP-Protocol-Version"] = "2099-01-01"
        payload["params"]["_meta"][PROTOCOL_VERSION_META_KEY] = "2099-01-01"
    before = await _policy_snapshot(w.h)
    caplog.clear()
    wire_headers = list(headers.items()) + ([duplicate] if duplicate else [])
    response = await w.b.request(
        method,
        url,
        headers=wire_headers,
        content=b'{"jsonrpc":' if case == "malformed" else json.dumps(payload).encode(),
    )
    expected = status if status is not None else (200 if version == "2025-11-25" else 400)
    assert response.status_code == expected, (case, version, response.text)
    value = response.json() if response.content else {}
    if "error" in value and "jsonrpc" in value:
        assert value["error"]["message"] == "MCP request failed"
    elif expected == 200:
        assert value["result"] == {
            "content": [{"type": "text", "text": "MCP tool call failed"}],
            "isError": True,
        }
    elif "jsonrpc" in value:
        assert value["error"]["message"] == "MCP request failed"
    additions = _audit_delta(before, await _policy_snapshot(w.h))
    if case in {"host", "origin", "duplicate-host", "duplicate-origin"}:
        # App-level host/origin checks run before the registered MCP route.
        assert additions == []
    else:
        [audit] = additions
        assert audit["origin"] == "mcp" and audit["outcome"] == "denied"
        assert audit["detail"] is None
        if case in {"invalid-id", "query-workspace-spoof"}:
            assert audit["action"] == "workspace.get"
            assert (audit["actor_user"], audit["actor_agent"]) == (w.actor.user_id, w.aid)
            assert audit["workspace_id"] == (
                "00000000-0000-0000-0000-000000000000" if case == "query-workspace-spoof" else None
            )
        else:
            assert audit["action"] == "mcp.transport"
            assert audit["actor_user"] is audit["actor_agent"] is audit["workspace_id"] is None
    for private in (
        sentinel,
        w.pair["access_token"],
        w.pair["refresh_token"],
        w.family,
        w.actor.user_id,
        "Private workspace",
    ):
        assert private not in response.text
        for record in caplog.records:
            if record.name.startswith(("agents_collective", "mcp")):
                assert private not in JsonFormatter().format(record) and private not in repr(
                    record.__dict__
                )
    assert "mcp-session-id" not in response.headers
    assert not (await read(w, version=version)).json()["result"].get("isError")
