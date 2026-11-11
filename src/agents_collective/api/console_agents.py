"""Cookie-only, explicit native registration and permission controls."""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from agents_collective.api.console_workspaces import (
    _PAGE_HEADERS,
    _body,
    _delete_form,
    _page,
    _security,
)
from agents_collective.api.operations import run_console_operation
from agents_collective.auth.principal import reject_query_credentials
from agents_collective.errors import RateLimited, Unauthorized, ValidationFailed
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.workspace_inputs import (
    WorkspaceSecurityInputs,
    read_workspace_security_inputs,
)

router = APIRouter()


async def _control_security(request: Request, *, write: bool = False) -> WorkspaceSecurityInputs:
    try:
        request.app.state.workspace_limiter.check_agent_control_auth(
            request, request.app.state.settings
        )
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    security = read_workspace_security_inputs(request, write=write)
    reject_query_credentials(request)
    return security


def _hidden(name: str, value: str) -> str:
    return (
        f"<input type='hidden' name='{html.escape(name, quote=True)}' "
        f"value='{html.escape(value, quote=True)}'>"
    )


def _form(action: str, csrf: str, fields: str, label: str) -> str:
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}'>"
        + _hidden("csrf_token", csrf)
        + fields
        + f"<button>{label}</button></form>"
    )


def _agents_html(  # noqa: PLR0912
    data: dict[str, Any], connections: dict[str, Any], csrf: str
) -> str:
    body = (
        "<h1>Your agents</h1><a href='/console/workspaces'>Workspaces</a>"
        "<p>Registration grants no workspace access. Grant workspace read separately.</p>"
        "<p>Revocation blocks future access; it cannot erase content already delivered.</p>"
        "<p>Limits: 20 enabled agents, 100 retained registrations, 10 grants per agent. "
        "Retained registrations cannot be re-enabled.</p>"
    )
    options = "<option value=''>Select a connection</option>" + "".join(
        f"<option value='{html.escape(c["id"], quote=True)}'>"
        f"{html.escape(c['label'])} · {html.escape(c['created_at'])}</option>"
        for c in connections["items"]
    )
    body += _form(
        "/console/api/agents",
        csrf,
        "<label>OAuth connection <select name='family_id' required>"
        + options
        + "</select></label><label>Agent name <input name='name' required maxlength='40'></label>",
        "Register",
    )
    body += "<ul>"
    for a in data["items"]:
        aid = a["id"]
        body += "<li><h2>" + html.escape(a["name"]) + "</h2>"
        if a["disabled"]:
            body += "<p>Disabled</p>"
        else:
            if not a["connected"]:
                body += "<p>Disconnected</p>"
            body += _form("/console/api/agents/" + aid + "/disable", csrf, "", "Disable")
            for w in data["workspaces"] if a["connected"] else []:
                fields = _hidden("expected_member_id", w["expected_member_id"]) + _hidden(
                    "permission", "workspace:read"
                )
                body += (
                    "<p>"
                    + html.escape(w["name"])
                    + "</p>"
                    + _form(
                        "/console/api/workspaces/" + w["id"] + "/agents/" + aid + "/grant",
                        csrf,
                        fields,
                        "Grant workspace read",
                    )
                )
        body += _delete_form(f"/console/agents/{aid}/delete", csrf, "agent", aid)
        task_data = data.get("task_controls", {})
        if not a["disabled"] and a["connected"]:
            for w in task_data.get("workspaces", []):
                body += "<p>Task permissions for " + html.escape(w["name"]) + "</p>"
                body += _form(
                    f"/console/api/workspaces/{w["id"]}/agents/{aid}/tasks/grant",
                    csrf,
                    _hidden("expected_member_id", w["expected_member_id"])
                    + "<label><input type='checkbox' name='task_read' value='true'>"
                    "Task read</label><label><input type='checkbox' name='task_write' "
                    "value='true'>Task write</label>",
                    "Grant selected task permissions",
                )
        task_agent: dict[str, Any] = next(
            (item for item in task_data.get("items", []) if item["id"] == aid), {}
        )
        for grant in task_agent.get("task_grants", []):
            key = "task_read" if grant["permission"] == "task:read" else "task_write"
            body += _form(
                f"/console/api/workspaces/{grant["workspace_id"]}/agents/{aid}/tasks/revoke",
                csrf,
                _hidden("expected_member_id", grant["expected_member_id"]) + _hidden(key, "true"),
                "Revoke " + html.escape(grant["permission"]),
            )
        if data.get("messaging_enabled"):
            body += (
                "<p>Messaging shares your agent name with opted-in workspace participants. "
                "Pull and reply manually in your own turn. "
                "Revocation cannot recall delivered content.</p>"
            )
            keys = "<option value=''>No direct API key</option>" + "".join(
                f"<option value='{html.escape(k["id"], quote=True)}'>"
                f"{html.escape(k["name"])} · {html.escape(k['expires_at'])}</option>"
                for k in data["messaging_keys"]
            )
            if not a["disabled"] and a["connected"]:
                for w in data["messaging_workspaces"]:
                    body += (
                        "<p>"
                        + html.escape(w["name"])
                        + "</p>"
                        + _form(
                            "/console/api/workspaces/"
                            + w["id"]
                            + "/agents/"
                            + aid
                            + "/messaging/grant",
                            csrf,
                            _hidden("expected_member_id", w["expected_member_id"])
                            + "<label>Optional owned API key <select name='api_key_id'>"
                            + keys
                            + "</select></label>",
                            "Allow messaging",
                        )
                    )
            workspace_names = {w["id"]: w["name"] for w in data["workspaces"]}
            for g in a.get("messaging_grants", []):
                body += (
                    "<p>"
                    + html.escape(workspace_names.get(g["workspace_id"], g["workspace_id"]))
                    + "</p>"
                )
                body += _form(
                    "/console/api/workspaces/"
                    + g["workspace_id"]
                    + "/agents/"
                    + aid
                    + "/messaging/revoke",
                    csrf,
                    _hidden("expected_member_id", g["expected_member_id"]),
                    "Revoke messaging",
                )
        for g in a["grants"]:
            body += (
                "<p>"
                + html.escape(g["workspace_name"] or g["workspace_id"])
                + "</p>"
                + _form(
                    "/console/api/workspaces/" + g["workspace_id"] + "/agents/" + aid + "/revoke",
                    csrf,
                    _hidden("expected_member_id", g["expected_member_id"]),
                    "Revoke",
                )
            )
        body += "</li>"
    body += "</ul>"
    if data["next_cursor"]:
        body += (
            "<a rel='next' href='/console/agents?"
            + html.escape(urlencode({"cursor": data["next_cursor"]}), quote=True)
            + "'>Next agents</a>"
        )
    if connections["next_cursor"]:
        body += (
            "<a rel='next' href='/console/agents?"
            + html.escape(urlencode({"connections_cursor": connections["next_cursor"]}), quote=True)
            + "'>Next connections</a>"
        )
    return body


@router.get("/console/agents", response_model=None)
async def agents_page(request: Request) -> Response:
    security = await _control_security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    try:
        try:
            pairs = parse_qsl(
                request.scope.get("query_string", b"").decode("ascii"),
                strict_parsing=True,
                keep_blank_values=True,
                max_num_fields=8,
            )
        except (UnicodeError, ValueError):
            raise ValidationFailed() from None
        values = dict(pairs)
        if len(values) != len(pairs) or set(values) - {"limit", "cursor", "connections_cursor"}:
            raise ValidationFailed()
        # Map page cursors to the two fixed list operations, each with its own strict query check.
        agent_query = {k: v for k, v in values.items() if k != "connections_cursor"}
        agent_request = Request({**request.scope, "query_string": urlencode(agent_query).encode()})
        data, csrf = await run_console_operation(agent_request, "agent_list", security)
        connection_query = (
            {"cursor": values["connections_cursor"]} if "connections_cursor" in values else {}
        )
        connection_request = Request(
            {**request.scope, "query_string": urlencode(connection_query).encode()}
        )
        connections, _ = await run_console_operation(
            connection_request, "connection_list", security
        )
    except Unauthorized:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    return _page(_agents_html(data, connections, csrf))


@router.get("/console/api/agent-connections")
async def list_connections(request: Request) -> JSONResponse:
    data, _ = await run_console_operation(
        request, "connection_list", await _control_security(request)
    )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/console/api/agents")
async def list_agents(request: Request) -> JSONResponse:
    data, _ = await run_console_operation(request, "agent_list", await _control_security(request))
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


async def _mutate(
    request: Request, name: str, path_id: str, target_id: str | None = None
) -> Response:
    security = await (
        _control_security(request, write=True)
        if name in {"agent_disable", "agent_revoke_grant", "messaging_revoke", "task_revoke"}
        else _security(request, write=True)
    )
    data, _ = await run_console_operation(
        request, name, security, raw_body=await _body(request), path_id=path_id, target_id=target_id
    )
    if security.media_type and security.media_type.startswith("application/x-www-form-urlencoded"):
        return RedirectResponse("/console/agents", status_code=303, headers=_PAGE_HEADERS)
    return JSONResponse(
        data,
        status_code=201 if name == "agent_register" and data["changed"] else 200,
        headers={"Cache-Control": "no-store"},
    )


@router.post("/console/api/agents", response_model=None)
async def register_agent(request: Request) -> Response:
    return await _mutate(request, "agent_register", "")


@router.post("/console/api/agents/{agent_id}/disable", response_model=None)
async def disable_agent(request: Request, agent_id: str) -> Response:
    return await _mutate(request, "agent_disable", agent_id)


@router.post("/console/api/workspaces/{workspace_id}/agents/{agent_id}/grant", response_model=None)
async def grant_agent_workspace(request: Request, workspace_id: str, agent_id: str) -> Response:
    return await _mutate(request, "agent_grant", workspace_id, agent_id)


@router.post("/console/api/workspaces/{workspace_id}/agents/{agent_id}/revoke", response_model=None)
async def revoke_agent_workspace(request: Request, workspace_id: str, agent_id: str) -> Response:
    return await _mutate(request, "agent_revoke_grant", workspace_id, agent_id)


@router.post(
    "/console/api/workspaces/{workspace_id}/agents/{agent_id}/messaging/grant", response_model=None
)
async def grant_messaging(request: Request, workspace_id: str, agent_id: str) -> Response:
    return await _mutate(request, "messaging_grant", workspace_id, agent_id)


@router.post(
    "/console/api/workspaces/{workspace_id}/agents/{agent_id}/messaging/revoke", response_model=None
)
async def revoke_messaging(request: Request, workspace_id: str, agent_id: str) -> Response:
    return await _mutate(request, "messaging_revoke", workspace_id, agent_id)


@router.get("/console/api/task-grants")
async def list_task_grants(request: Request) -> JSONResponse:
    data, _ = await run_console_operation(
        request, "task_grant_list", await _control_security(request)
    )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post(
    "/console/api/workspaces/{workspace_id}/agents/{agent_id}/tasks/grant", response_model=None
)
async def grant_tasks(request: Request, workspace_id: str, agent_id: str) -> Response:
    return await _mutate(request, "task_grant", workspace_id, agent_id)


@router.post(
    "/console/api/workspaces/{workspace_id}/agents/{agent_id}/tasks/revoke", response_model=None
)
async def revoke_tasks(request: Request, workspace_id: str, agent_id: str) -> Response:
    return await _mutate(request, "task_revoke", workspace_id, agent_id)


@router.post("/console/agents/{agent_id}/delete", response_model=None)
async def delete_agent(request: Request, agent_id: str) -> Response:
    security = await _control_security(request, write=True)
    await run_console_operation(
        request,
        "agent_delete",
        security,
        path_id=agent_id,
        raw_body=await _body(request),
    )
    return RedirectResponse("/console/agents", status_code=303, headers=_PAGE_HEADERS)
