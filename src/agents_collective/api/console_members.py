"""Cookie-authenticated invitation and membership console surfaces."""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from agents_collective.api.console_workspaces import _body, _security
from agents_collective.api.operations import run_console_operation
from agents_collective.errors import Unauthorized

router = APIRouter()
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; connect-src 'self'; "
        "form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    ),
}


def _page(body: str) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Workspace members</title></head><body><main>"
        + body
        + "</main><script src='/join/_forms.js' defer></script></body></html>",
        headers=_HEADERS,
    )


def _token(csrf: str) -> str:
    return html.escape(csrf, quote=True)


def _form(action: str, csrf: str, fields: str, label: str, *, kind: str = "mutation") -> str:
    disabled = " disabled" if kind == "invite-create" else ""
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}' data-kind='{kind}'>"
        f"<input type='hidden' name='csrf_token' value='{_token(csrf)}'>{fields}"
        f"<button{disabled}>{html.escape(label)}</button></form>"
    )


def _js_note() -> str:
    return "<p>JavaScript is required to create an invitation; other forms submit normally.</p>"


def _mutation_response(request: Request, next_path: str) -> Response:
    accepts = [
        value.strip() for key, value in request.scope.get("headers", []) if key.lower() == b"accept"
    ]
    if len(accepts) == 1 and accepts[0] == b"application/json":
        return JSONResponse(
            {"next_path": next_path},
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    return RedirectResponse(next_path, status_code=303, headers=_HEADERS)


async def _run(
    request: Request, operation: str, wid: str, *, target: str | None = None, write: bool = False
) -> tuple[dict[str, Any], str]:
    security = await _security(request, write=write)
    if not security.credential:
        raise Unauthorized()
    raw = await _body(request) if write else None
    return await run_console_operation(
        request, operation, security, raw_body=raw, path_id=wid, target_id=target
    )


@router.get("/console/workspaces/{workspace_id}/invites", response_model=None)
async def invites_page(request: Request, workspace_id: str) -> Response:
    try:
        data, csrf = await _run(request, "invite_list", workspace_id)
    except Unauthorized:
        return RedirectResponse("/login", status_code=303, headers=_HEADERS)
    rows = "".join(
        "<li>"
        + html.escape(item["role"])
        + " · "
        + str(item["uses"])
        + "/"
        + str(item["max_uses"])
        + " uses · "
        + html.escape(item["state"])
        + _form(
            f"/console/api/workspaces/{workspace_id}/invites/{item['id']}/revoke",
            csrf,
            "",
            "Revoke",
        )
        + "</li>"
        for item in data["items"]
    )
    create = _form(
        f"/console/api/workspaces/{workspace_id}/invites",
        csrf,
        "<label>Role <select name='role'><option>member</option>"
        "<option>viewer</option></select></label>"
        "<label>Uses <input name='max_uses' type='number' min='1' max='50' value='1'></label>"
        "<label>Expiry days <input name='expiry_days' type='number' min='1' "
        "max='30' value='7'></label>",
        "Create invitation",
        kind="invite-create",
    )
    next_link = ""
    if data["next_cursor"] is not None:
        query = urlencode(
            {"cursor": data["next_cursor"], "limit": request.query_params.get("limit", "20")}
        )
        next_link = f"<a rel='next' href='?{html.escape(query, quote=True)}'>Next page</a>"
    return _page(
        f"<h1>Invitations</h1><ul>{rows}</ul>{next_link}{create}{_js_note()}"
        "<p role='status'></p>"
        "<section data-result hidden aria-live='polite'></section>"
        f"<a href='/console/workspaces/{html.escape(workspace_id, quote=True)}'>"
        "Back to workspace</a>"
    )


@router.post("/console/api/workspaces/{workspace_id}/invites", response_model=None)
async def create_invite(request: Request, workspace_id: str) -> Response:
    data, _ = await _run(request, "invite_create", workspace_id, write=True)
    from agents_collective.api.schemas import InviteCreateOut

    return JSONResponse(
        InviteCreateOut.model_validate(data).model_dump(mode="json"),
        status_code=201,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/console/api/workspaces/{workspace_id}/invites/{invite_id}/revoke")
async def revoke_invite(request: Request, workspace_id: str, invite_id: str) -> Response:
    await _run(request, "invite_revoke", workspace_id, target=invite_id, write=True)
    return _mutation_response(request, f"/console/workspaces/{workspace_id}/invites")


@router.get("/console/workspaces/{workspace_id}/members", response_model=None)
async def members_page(request: Request, workspace_id: str) -> Response:
    try:
        data, csrf = await _run(request, "member_list", workspace_id)
    except Unauthorized:
        return RedirectResponse("/login", status_code=303, headers=_HEADERS)
    own_role = next(
        member["role"] for member in data["items"] if member["id"] == data["self_member_id"]
    )
    allowed_roles = ("admin", "member", "viewer") if own_role == "owner" else ("member", "viewer")
    role = "".join("<option>" + value + "</option>" for value in allowed_roles)
    items = []
    for member in data["items"]:
        mid = html.escape(member["id"], quote=True)
        item = (
            "<li><strong>"
            + html.escape(member["label"])
            + "</strong> · "
            + html.escape(member["role"])
            + (" · Content scan flagged" if member["secret_scan"] == "suspected" else "")  # noqa: S105
            + "<p>"
            + html.escape(member["participation_note"])
            + "</p>"
        )
        if (
            own_role in {"owner", "admin"}
            and mid != data["self_member_id"]
            and member["role"] != "owner"
        ):
            item += _form(
                f"/console/api/workspaces/{workspace_id}/members/{mid}/role",
                csrf,
                f"<label>Role <select name='role'>{role}</select></label>",
                "Save role",
            )
            item += _form(
                f"/console/api/workspaces/{workspace_id}/members/{mid}/revoke", csrf, "", "Revoke"
            )
        items.append(item + "</li>")
    own_note = next(
        member["participation_note"]
        for member in data["items"]
        if member["id"] == data["self_member_id"]
    )
    note = _form(
        f"/console/api/workspaces/{workspace_id}/members/me/note",
        csrf,
        "<label>Participation note <textarea name='note' maxlength='500'>"
        + html.escape(own_note)
        + "</textarea></label>",
        "Save note",
    )
    leave = _form(
        f"/console/api/workspaces/{workspace_id}/leave",
        csrf,
        f"<input type='hidden' name='expected_member_id' value='{_token(data['self_member_id'])}'>"
        "<label><input type='checkbox' data-confirm required> Confirm leaving</label>",
        "Leave workspace",
    )
    transfer = ""
    if own_role == "owner":
        options = "".join(
            f"<option value='{_token(member['id'])}'>"
            + html.escape(member["label"] + " · " + member["role"])
            + "</option>"
            for member in data["items"]
            if member["id"] != data["self_member_id"]
        )
        transfer = (
            _form(
                f"/console/api/workspaces/{workspace_id}/transfer-owner",
                csrf,
                "<label>New owner <select name='member_id' required>"
                + options
                + "</select></label>"
                "<input type='hidden' name='confirmed' value='true'>"
                "<label><input type='checkbox' data-confirm required> Confirm transfer</label>",
                "Transfer ownership",
            )
            if options
            else "<p>No other active members are available for ownership transfer.</p>"
            "<button disabled>Transfer ownership</button>"
        )
    return _page(
        "<h1>Members</h1><ul>"
        + "".join(items)
        + "</ul>"
        + note
        + leave
        + transfer
        + "<p role='status'></p>"
        + "<section data-result hidden aria-live='polite'></section>"
        + f"<a href='/console/workspaces/{html.escape(workspace_id, quote=True)}'>"
        + "Back to workspace</a>"
    )


@router.get("/console/api/workspaces/{workspace_id}/members")
async def list_members(request: Request, workspace_id: str) -> JSONResponse:
    data, _ = await _run(request, "member_list", workspace_id)
    from agents_collective.api.schemas import MemberPage

    return JSONResponse(
        MemberPage.model_validate(data).model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/console/api/workspaces/{workspace_id}/members/{member_id}/role")
async def set_member_role(request: Request, workspace_id: str, member_id: str) -> Response:
    await _run(request, "member_set_role", workspace_id, target=member_id, write=True)
    return _mutation_response(request, f"/console/workspaces/{workspace_id}/members")


@router.post("/console/api/workspaces/{workspace_id}/members/{member_id}/revoke")
async def revoke_member(request: Request, workspace_id: str, member_id: str) -> Response:
    await _run(request, "member_revoke", workspace_id, target=member_id, write=True)
    return _mutation_response(request, f"/console/workspaces/{workspace_id}/members")


@router.post("/console/api/workspaces/{workspace_id}/members/me/note")
async def member_note(request: Request, workspace_id: str) -> Response:
    await _run(request, "member_note", workspace_id, write=True)
    return _mutation_response(request, f"/console/workspaces/{workspace_id}/members")


@router.post("/console/api/workspaces/{workspace_id}/leave")
async def leave_workspace(request: Request, workspace_id: str) -> Response:
    await _run(request, "workspace_leave", workspace_id, write=True)
    return _mutation_response(request, "/console/workspaces")


@router.post("/console/api/workspaces/{workspace_id}/transfer-owner")
async def transfer_owner(request: Request, workspace_id: str) -> Response:
    await _run(request, "workspace_transfer_owner", workspace_id, write=True)
    return _mutation_response(request, f"/console/workspaces/{workspace_id}/members")
