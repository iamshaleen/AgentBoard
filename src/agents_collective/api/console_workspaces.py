"""Native, cookie-only workspace console pages and JSON endpoints."""

from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from agents_collective.api.console_ui import (
    badge,
    crumbs,
    document,
    legend,
    mono,
    peer_block,
    peer_inline,
    privacy_href,
    row_link,
    sheet,
    sheet_trigger,
    with_ui_assets,
    ws_nav,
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
_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
}
_MAX_BODY_BYTES = 32768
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
    body: str,
    *,
    logout_csrf: str | None = None,
    status: int = 200,
    refresh_on_restore: bool = False,
    title: str = "Workspaces",
    nav: str | None = "workspaces",
    show_privacy: str | None = None,
) -> HTMLResponse:
    headers = _PAGE_HEADERS.copy()
    headers["Content-Security-Policy"] = with_ui_assets(
        headers["Content-Security-Policy"], logout_csrf=logout_csrf
    )
    scripts = (_RESTORE_SCRIPT_PATH,) if refresh_on_restore else ()
    return HTMLResponse(
        document(
            title=title,
            body=body,
            nav=nav,
            show_privacy=show_privacy,
            scripts=scripts,
            logout_csrf=logout_csrf,
        ),
        status_code=status,
        headers=headers,
    )


@router.get(_RESTORE_SCRIPT_PATH)
async def workspace_restore_script() -> Response:
    return Response(_RESTORE_SCRIPT, media_type="application/javascript", headers=_PAGE_HEADERS)


def _list_html(data: dict[str, Any], csrf: str, limit: int = 20) -> str:
    items = data["items"]
    rows = "".join(
        row_link(
            "/console/workspaces/" + item["id"],
            peer_inline(item["name"]),
            badge(item["role"])
            + (
                badge("Content scan flagged", "warn")
                if item["secret_scan"] == "suspected"  # noqa: S105
                else ""
            ),
        )
        for item in items
    )
    if items:
        listing = legend() + f"<ul class='rows'>{rows}</ul>"
    else:
        listing = (
            "<div class='empty'><strong>You are not in any workspace yet</strong>"
            "<p>Create one on this page, or join one with an invitation link or code.</p></div>"
        )
    next_link = ""
    if data["next_cursor"] is not None:
        url = "/console/workspaces?" + urlencode({"cursor": data["next_cursor"], "limit": limit})
        next_link = (
            "<div class='pager'><a rel='next' href='"
            + html.escape(url, quote=True)
            + "'>Next page</a></div>"
        )
    token = html.escape(csrf, quote=True)
    return (
        "<h1>Your workspaces</h1><div class='split'><div class='col'>"
        + listing
        + next_link
        + "<p><a href='/join'>Join a workspace</a></p></div>"
        "<aside class='rail'><section class='section'><h2>Create workspace</h2>"
        "<div class='form--well'><form method='post' action='/console/api/workspaces'>"
        f"<input type='hidden' name='csrf_token' value='{token}'>"
        "<label class='field'>Name <input name='name' required maxlength='80'></label>"
        "<label class='field'>Brief <textarea name='brief' maxlength='8192'></textarea></label>"
        "<button class='btn'>Create workspace</button></form></div></section></aside></div>"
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
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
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
        "<p role='status'>" + badge("Content scan flagged", "warn") + "</p>"
        if data["secret_scan"] == "suspected"  # noqa: S105
        else ""
    )
    workspace_root = f"/console/workspaces/{data['id']}"
    name_html = peer_inline(data["name"])
    rail = ""
    popup = ""
    if data["role"] == "owner":
        rail = (
            "<aside class='rail'><section class='section'><h2>Delete workspace</h2>"
            "<p class='note'>Only the owner can delete. Transfer ownership first if the group "
            "should carry on without you.</p>"
            + sheet_trigger("del-workspace", "Delete workspace")
            + "</section></aside>"
        )
        popup = sheet(
            "del-workspace",
            "Delete this workspace?",
            f"<p>Everyone loses access to <strong>{name_html}</strong>, its tasks and results.</p>"
            "<p class='note'>This cannot be undone. As owner you keep a read-only deleted "
            "history.</p>",
            _delete_form(workspace_root + "/delete", csrf, "workspace", data["id"]),
            "Keep workspace",
        )
    return _page(
        crumbs(("/console/workspaces", "Workspaces"), (None, name_html))
        + f"<header class='title'><h1>{name_html}</h1><div class='meta'><span>Your role</span>"
        + badge(data["role"])
        + "</div></header>"
        + warning
        + ws_nav(data["id"], "overview", show_invites=data["role"] in {"owner", "admin"})
        + legend()
        + "<div class='split'><div class='col'><section class='section'><h2>Brief</h2>"
        + peer_block("Untrusted peer text · workspace brief", data["brief"])
        + "</section></div>"
        + rail
        + "</div>"
        + popup,
        refresh_on_restore=True,
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )


def _delete_form(action: str, csrf: str, resource: str, resource_id: str) -> str:
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}'>"
        f"<input type='hidden' name='csrf_token' value='{html.escape(csrf, quote=True)}'>"
        f"<input type='hidden' name='idempotency_key' value='delete:{resource_id}'>"
        "<label class='check check--danger'>"
        "<input type='checkbox' name='confirmed' value='true' required> "
        f"Confirm {resource} deletion</label>"
        f"<button class='btn btn--danger'>Delete {resource}</button></form>"
    )


_HISTORY_LABELS = {
    "member.role_changed": "Member role changed",
    "workspace.deleted": "Workspace deleted",
}


async def _history_page(
    request: Request,
    name: str,
    workspace_id: str,
    task_id: str | None = None,
) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    data, csrf = await run_console_operation(
        request,
        name,
        security,
        path_id=workspace_id,
        target_id=task_id,
    )
    title = "Deleted history" if name.startswith("deleted_") else "Audit history"
    current_nav = "deleted" if name.startswith("deleted_") else "history"
    context = ""
    if data["workspace_retired"]:
        retained_name = data["retained_workspace_name"]
        label = f"{peer_inline(retained_name)} " if retained_name else ""
        context = f"<p>Workspace {label}{mono(workspace_id)}</p>"
        root = f"/console/workspaces/{html.escape(workspace_id, quote=True)}"
        nav = (
            "<nav class='wsnav' aria-label='Workspace sections'><ul>"
            "<li><a href='/console/workspaces'>Workspaces</a></li>"
            f"<li><a href='{root}/deleted-history'>Deleted task history</a></li>"
            "</ul></nav>"
        )
    else:
        nav = ws_nav(workspace_id, current_nav)
    if not data["items"]:
        if name == "deleted_history" and not data["workspace_retired"]:
            empty = "No deleted tasks in this workspace."
        elif name == "deleted_task_history":
            empty = "No history for this deleted task."
        else:
            empty = "No workspace history to show."
        return _page(
            f"<h1>{title}</h1>{context}{nav}<div class='empty'><p>{empty}</p></div>",
            refresh_on_restore=True,
            title=title,
            logout_csrf=csrf,
            show_privacy=privacy_href(request.app.state.settings),
        )
    body = f"<h1>{title}</h1>{context}{nav}<ol class='timeline'>"
    for item in data["items"]:
        timestamp = datetime.fromisoformat(item["at"]).astimezone(UTC)
        actor_class = {"Agent": "is-agent", "System": "is-system"}.get(item["actor"])
        classes = [
            value
            for value in (actor_class, "is-delete" if item["action"].endswith(".deleted") else None)
            if value
        ]
        class_attr = " class='" + " ".join(classes) + "'" if classes else ""
        body += (
            f"<li{class_attr}><div class='when'>{badge(item['actor'], 'outline')}"
            f"<time datetime='{html.escape(item['at'], quote=True)}'>"
            f"{timestamp:%Y-%m-%d %H:%M:%S} UTC</time>"
            f"<span class='code'>{html.escape(item['action'])}</span></div>"
        )
        action_label = _HISTORY_LABELS.get(item["action"])
        if action_label:
            body += f"<strong>{action_label}</strong>"
        if item["affected_member_id"]:
            body += f"<p>Affected member {mono(item['affected_member_id'])}</p>"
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
        body += f"<div class='pager'><a href='?{html.escape(page, quote=True)}'>Next</a></div>"
    return _page(
        body,
        refresh_on_restore=True,
        title=title,
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )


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
