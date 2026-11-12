"""Native, cookie-only workspace console pages and JSON endpoints."""

from __future__ import annotations

import html
import json
import re
from base64 import b64encode
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from agents_collective.api.operations import run_console_operation
from agents_collective.auth.principal import reject_query_credentials
from agents_collective.errors import RateLimited, Unauthorized, ValidationFailed
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.workspace_inputs import (
    WorkspaceSecurityInputs,
    read_workspace_security_inputs,
)

router = APIRouter()
_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
}
_MAX_BODY_BYTES = 32768
_HISTORY_STYLE = """
.audit-history { max-inline-size: 48rem; margin-inline: auto; padding: 1rem; }
.audit-timeline { padding-inline-start: 2rem; }
.audit-timeline li {
    border-inline-start: 1px solid GrayText;
    padding-block: .15rem 1.15rem;
    padding-inline-start: .85rem;
    overflow-wrap: anywhere;
}
.audit-timeline li:last-child { padding-block-end: .15rem; }
.audit-timeline li::marker { font-variant-numeric: tabular-nums; }
.audit-timeline p { margin: .3rem 0 0; line-height: 1.45; }
.audit-timeline time { font-variant-numeric: tabular-nums; }
"""
_HISTORY_STYLE_HASH = b64encode(sha256(_HISTORY_STYLE.encode()).digest()).decode("ascii")
_RESTORE_SCRIPT_PATH = "/console/_workspace-restore.js"
_RESTORE_SCRIPT = """
window.addEventListener("pagehide", (event) => {
    if (event.persisted) document.querySelector("main").hidden = true;
});
window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.reload();
});
"""


def _parse_create_input(
    raw: bytes, media: str | None, media_valid: bool
) -> tuple[dict[str, Any], bool]:
    """Decode one bounded JSON or native-form envelope without losing duplicates."""

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    if not media_valid or media is None:
        raise ValidationFailed()
    try:
        text = raw.decode("utf-8", "strict")
        base = media.split(";", 1)[0]
        if base == "application/json":
            data = json.loads(
                text,
                object_pairs_hook=unique,
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError()),
            )
            form = False
            if not isinstance(data, dict):
                raise ValueError
        elif base == "application/x-www-form-urlencoded":
            if re.search(r"%(?![0-9a-fA-F]{2})", text):
                raise ValueError
            data = unique(
                parse_qsl(
                    text,
                    keep_blank_values=True,
                    strict_parsing=True,
                    max_num_fields=32,
                    encoding="utf-8",
                    errors="strict",
                )
            )
            form = True
        else:
            raise ValueError
        return data, form
    except (ValueError, UnicodeError, TypeError, RecursionError):
        raise ValidationFailed() from None


def _rate_ip(request: Request) -> None:
    try:
        request.app.state.workspace_limiter.check_workspace_auth(
            request, request.app.state.settings
        )
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None


async def _security(request: Request, *, write: bool = False) -> WorkspaceSecurityInputs:
    _rate_ip(request)
    security = read_workspace_security_inputs(request, write=write)
    reject_query_credentials(request)
    return security


async def _body(request: Request, *, max_bytes: int = _MAX_BODY_BYTES) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            from agents_collective.app import RequestBodyTooLarge

            raise RequestBodyTooLarge()
        chunks.append(chunk)
    return b"".join(chunks)


def _page(
    body: str, *, status: int = 200, refresh_on_restore: bool = False, history: bool = False
) -> HTMLResponse:
    headers = _PAGE_HEADERS.copy()
    script = ""
    style = ""
    main_class = ""
    if history:
        headers["Content-Security-Policy"] += f"; style-src 'sha256-{_HISTORY_STYLE_HASH}'"
        style = f"<style>{_HISTORY_STYLE}</style>"
        main_class = " class='audit-history'"
    if refresh_on_restore:
        headers["Content-Security-Policy"] += "; script-src 'self'"
        script = f"<script src='{_RESTORE_SCRIPT_PATH}' defer></script>"
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Workspaces</title>{style}</head><body>"
        f"<main{main_class}>{body}</main>{script}</body></html>",
        status_code=status,
        headers=headers,
    )


@router.get(_RESTORE_SCRIPT_PATH)
async def workspace_restore_script() -> Response:
    return Response(_RESTORE_SCRIPT, media_type="application/javascript", headers=_PAGE_HEADERS)


def _list_html(data: dict[str, Any], csrf: str, limit: int = 20) -> str:
    items = data["items"]
    rows = "".join(
        "<li><a href='/console/workspaces/"
        + html.escape(item["id"], quote=True)
        + "'>"
        + html.escape(item["name"])
        + "</a> · "
        + html.escape(item["role"])
        + (" · Content scan flagged" if item["secret_scan"] == "suspected" else "")  # noqa: S105
        + "</li>"
        for item in items
    )
    next_link = ""
    if data["next_cursor"] is not None:
        url = "/console/workspaces?" + urlencode({"cursor": data["next_cursor"], "limit": limit})
        next_link = "<a rel='next' href='" + html.escape(url, quote=True) + "'>Next page</a>"
    token = html.escape(csrf, quote=True)
    return (
        "<h1>Your workspaces</h1><a href='/console/agents'>Your agents</a>"
        "<p><a href='/join'>Join a workspace</a></p><ul>"
        + rows
        + "</ul>"
        + next_link
        + "<h2>Create workspace</h2><form method='post' action='/console/api/workspaces'>"
        f"<input type='hidden' name='csrf_token' value='{token}'>"
        "<label>Name <input name='name' required maxlength='80'></label>"
        "<label>Brief <textarea name='brief' maxlength='8192'></textarea></label>"
        "<button>Create workspace</button></form>"
    )


async def _html_list(request: Request) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    try:
        data, csrf = await run_console_operation(request, "workspace_list", security)
    except Unauthorized:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    return _page(
        _list_html(data, csrf, int(request.query_params.get("limit", "20"))),
        refresh_on_restore=True,
    )


@router.get("/console/workspaces", response_model=None)
async def workspaces_page(request: Request) -> Response:
    return await _html_list(request)


@router.get("/console/workspaces/{workspace_id}", response_model=None)
async def workspace_page(request: Request, workspace_id: str) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    try:
        data, csrf = await run_console_operation(
            request, "workspace_get", security, path_id=workspace_id
        )
    except Unauthorized:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    warning = (
        "<p role='status'>Content scan flagged</p>"
        if data["secret_scan"] == "suspected"  # noqa: S105
        else ""
    )
    workspace_root = f"/console/workspaces/{data['id']}"
    delete_form = (
        _delete_form(workspace_root + "/delete", csrf, "workspace", data["id"])
        if data["role"] == "owner"
        else ""
    )
    return _page(
        "<h1>"
        + html.escape(data["name"])
        + "</h1>"
        + warning
        + "<p>Role: "
        + html.escape(data["role"])
        + "</p><nav aria-label='Workspace management'><a href='/console/workspaces/"
        + html.escape(data["id"], quote=True)
        + "/invites'>Invitations</a> · <a href='/console/workspaces/"
        + html.escape(data["id"], quote=True)
        + "/members'>Members</a> · <a href='/console/workspaces/"
        + html.escape(data["id"], quote=True)
        + "/tasks'>Tasks</a> · <a href='/console/agents'>Your agents</a>"
        + f" · <a href='{workspace_root}/history'>History</a>"
        + f" · <a href='{workspace_root}/deleted-history'>Deleted task history</a></nav>"
        + delete_form
        + "<h2>Brief</h2><pre>"
        + html.escape(data["brief"])
        + "</pre><a href='/console/workspaces'>Back to workspaces</a>",
        refresh_on_restore=True,
    )


def _delete_form(action: str, csrf: str, resource: str, resource_id: str) -> str:
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}'>"
        f"<input type='hidden' name='csrf_token' value='{html.escape(csrf, quote=True)}'>"
        f"<input type='hidden' name='idempotency_key' value='delete:{resource_id}'>"
        "<label><input type='checkbox' name='confirmed' value='true' required> "
        f"Confirm {resource} deletion</label><button>Delete {resource}</button></form>"
    )


async def _history_page(
    request: Request,
    name: str,
    workspace_id: str,
    task_id: str | None = None,
) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    data, _ = await run_console_operation(
        request,
        name,
        security,
        path_id=workspace_id,
        target_id=task_id,
    )
    title = "Deleted history" if name.startswith("deleted_") else "Audit history"
    if not data["items"]:
        if name == "deleted_history" and not data["workspace_retired"]:
            empty = "No deleted tasks in this workspace."
        elif name == "deleted_task_history":
            empty = "No history for this deleted task."
        else:
            empty = "No workspace history to show."
        return _page(f"<h1>{title}</h1><p>{empty}</p>", history=True)
    body = f"<h1>{title}</h1><ol class='audit-timeline'>"
    for item in data["items"]:
        timestamp = datetime.fromisoformat(item["at"]).astimezone(UTC)
        body += (
            f"<li><strong>{html.escape(item['action'])}</strong>"
            f"<p>{html.escape(item['actor'])} · "
            f"<time datetime='{html.escape(item['at'], quote=True)}'>"
            f"{timestamp:%Y-%m-%d %H:%M:%S} UTC</time></p>"
        )
        if name == "deleted_history" and item["task_id"] is not None:
            body += (
                f" <a href='/console/workspaces/{html.escape(workspace_id, quote=True)}"
                f"/deleted-history/{html.escape(item['task_id'], quote=True)}'>Task history</a>"
            )
        body += "</li>"
    body += "</ol>"
    if data["next_cursor"]:
        page = urlencode(
            {"cursor": data["next_cursor"], "limit": request.query_params.get("limit", "20")}
        )
        body += f"<a href='?{html.escape(page, quote=True)}'>Next</a>"
    return _page(body, history=True)


@router.get("/console/workspaces/{workspace_id}/history", response_model=None)
async def workspace_history_page(request: Request, workspace_id: str) -> Response:
    return await _history_page(request, "workspace_history", workspace_id)


@router.get("/console/workspaces/{workspace_id}/deleted-history", response_model=None)
async def deleted_workspace_history_page(request: Request, workspace_id: str) -> Response:
    return await _history_page(request, "deleted_history", workspace_id)


@router.get("/console/workspaces/{workspace_id}/deleted-history/{task_id}", response_model=None)
async def deleted_task_history_page(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _history_page(request, "deleted_task_history", workspace_id, task_id)


@router.post("/console/workspaces/{workspace_id}/delete", response_model=None)
async def delete_workspace(request: Request, workspace_id: str) -> Response:
    security = await _security(request, write=True)
    await run_console_operation(
        request,
        "workspace_delete",
        security,
        path_id=workspace_id,
        raw_body=await _body(request),
    )
    return RedirectResponse(
        f"/console/workspaces/{workspace_id}/deleted-history",
        status_code=303,
        headers=_PAGE_HEADERS,
    )


@router.get("/console/api/workspaces")
async def list_workspaces(request: Request) -> JSONResponse:
    security = await _security(request)
    data, _csrf = await run_console_operation(request, "workspace_list", security)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/console/api/workspaces", response_model=None)
async def create_workspace(request: Request) -> Response:
    security = await _security(request, write=True)
    if not security.credential:
        raise Unauthorized()
    body = await _body(request)
    data, _csrf = await run_console_operation(request, "workspace_create", security, raw_body=body)
    if security.media_type and security.media_type.startswith("application/x-www-form-urlencoded"):
        return RedirectResponse(
            "/console/workspaces/" + data["id"], status_code=303, headers=_PAGE_HEADERS
        )
    return JSONResponse(data, status_code=201, headers={"Cache-Control": "no-store"})


@router.get("/console/api/workspaces/{workspace_id}")
async def get_workspace(request: Request, workspace_id: str) -> JSONResponse:
    security = await _security(request)
    data, _csrf = await run_console_operation(
        request, "workspace_get", security, path_id=workspace_id
    )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})
