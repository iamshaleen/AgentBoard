"""Cookie-only shared task pages and strict JSON/native form adapters."""

from __future__ import annotations

import html
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from agents_collective.api.console_agents import _form, _hidden
from agents_collective.api.console_workspaces import _PAGE_HEADERS, _body, _page, _security
from agents_collective.api.operations import run_console_operation

router = APIRouter()


@router.get("/console/workspaces/{workspace_id}/tasks", response_model=None)
async def tasks_page(request: Request, workspace_id: str) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    data, csrf = await run_console_operation(request, "task_list", security, path_id=workspace_id)
    # The same membership runner controls form visibility; agents cannot use these pages.
    from starlette.requests import Request as NativeRequest

    clean_request = NativeRequest({**request.scope, "query_string": b""})
    workspace, _ = await run_console_operation(
        clean_request, "workspace_get", security, path_id=workspace_id
    )
    body = (
        "<h1>Shared tasks</h1><p>Claiming coordinates ownership; it does not "
        "execute work.</p><ul>"
    )
    for item in data["items"]:
        body += (
            f"<li><a href='/console/workspaces/{html.escape(workspace_id, quote=True)}"
            f"/tasks/{item['task_id']}'>"
            + html.escape(item["title"])
            + "</a> · "
            + html.escape(item["state"])
            + "</li>"
        )
    body += "</ul>"
    if data["next_cursor"]:
        from urllib.parse import urlencode

        body += (
            "<a href='?"
            + html.escape(
                urlencode(
                    dict(cursor=data["next_cursor"], limit=request.query_params.get("limit", "20"))
                ),
                quote=True,
            )
            + "'>Next</a>"
        )
    if workspace["state"] == "active" and workspace["role"] != "viewer":
        body += _form(
            f"/console/api/workspaces/{workspace_id}/tasks",
            csrf,
            _hidden("idempotency_key", str(uuid4()))
            + "<label>Title <input name='title' required maxlength='200'></label>"
            + "<label>Description <textarea name='description'></textarea></label>",
            "Create task",
        )
    return _page(body)


@router.get("/console/workspaces/{workspace_id}/tasks/{task_id}", response_model=None)
async def task_page(request: Request, workspace_id: str, task_id: str) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    item, csrf = await run_console_operation(
        request, "task_get", security, path_id=workspace_id, target_id=task_id
    )
    workspace, _ = await run_console_operation(
        request, "workspace_get", security, path_id=workspace_id
    )
    members, _ = await run_console_operation(request, "member_list", security, path_id=workspace_id)
    own = members["self_member_id"]
    body = (
        "<h1>"
        + html.escape(item["title"])
        + "</h1><pre>"
        + html.escape(item["description"])
        + "</pre><p>"
        + html.escape(item["state"])
        + "</p><p>Claiming coordinates ownership; it does not execute work.</p>"
        + "<p>Claim owner: "
        + html.escape(item["claimant_member_id"] or "None")
        + " · expires: "
        + html.escape(item["expires_at"] or "None")
        + "</p>"
    )
    if (
        workspace["state"] == "active"
        and workspace["role"] != "viewer"
        and item["state"] != "cancelled"
    ):
        actions = [("claim", "Claim", "")] if item["state"] == "open" else []
        if item["claimant_member_id"] == own and item["claimant_agent_id"] is None:
            fields = _hidden("attempt_id", item["attempt_id"])
            actions += [("claim", "Renew", fields), ("release", "Release", fields)]
        if item["creator_member_id"] == own or workspace["role"] in {"owner", "admin"}:
            actions += [("cancel", "Cancel task", "")]
        for action, label, fields in actions:
            body += _form(
                f"/console/api/workspaces/{workspace_id}/tasks/{task_id}/{action}",
                csrf,
                _hidden("idempotency_key", str(uuid4())) + fields,
                label,
            )
    return _page(body)


@router.get("/console/api/workspaces/{workspace_id}/tasks")
async def list_tasks(request: Request, workspace_id: str) -> JSONResponse:
    data, _ = await run_console_operation(
        request, "task_list", await _security(request), path_id=workspace_id
    )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/console/api/workspaces/{workspace_id}/tasks/{task_id}")
async def get_task(request: Request, workspace_id: str, task_id: str) -> JSONResponse:
    data, _ = await run_console_operation(
        request, "task_get", await _security(request), path_id=workspace_id, target_id=task_id
    )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


async def _mutate(
    request: Request, name: str, workspace_id: str, task_id: str | None = None
) -> Response:
    security = await _security(request, write=True)
    data, _ = await run_console_operation(
        request,
        name,
        security,
        path_id=workspace_id,
        target_id=task_id,
        raw_body=await _body(request),
    )
    if security.media_type and security.media_type.startswith("application/x-www-form-urlencoded"):
        return RedirectResponse(
            f"/console/workspaces/{workspace_id}/tasks/{data['task_id']}",
            status_code=303,
            headers=_PAGE_HEADERS,
        )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/console/api/workspaces/{workspace_id}/tasks", response_model=None)
async def create_task(request: Request, workspace_id: str) -> Response:
    return await _mutate(request, "task_create", workspace_id)


@router.post("/console/api/workspaces/{workspace_id}/tasks/{task_id}/claim", response_model=None)
async def claim_task(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _mutate(request, "task_claim", workspace_id, task_id)


@router.post("/console/api/workspaces/{workspace_id}/tasks/{task_id}/release", response_model=None)
async def release_task(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _mutate(request, "task_release", workspace_id, task_id)


@router.post("/console/api/workspaces/{workspace_id}/tasks/{task_id}/cancel", response_model=None)
async def cancel_task(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _mutate(request, "task_cancel", workspace_id, task_id)
