"""Cookie-authenticated invitation and membership console surfaces."""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from agents_collective.api.console_ui import (
    INVITE_BATCH_HREF,
    badge,
    crumbs,
    document,
    legend,
    mono,
    peer_inline,
    privacy_href,
    row_item,
    with_ui_assets,
    ws_nav,
)
from agents_collective.api.console_workspaces import _body, _security
from agents_collective.api.operations import run_console_operation
from agents_collective.errors import Unauthorized

router = APIRouter()
_SECONDARY = "btn btn--secondary btn--small"
_DANGER = "btn btn--danger-outline"
_DANGER_SMALL = "btn btn--danger-outline btn--small"
_INVITE_TONES = {"active": "ok", "revoked": "danger"}
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; connect-src 'self'; "
        "form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    ),
}


def _page(
    body: str, *, logout_csrf: str, show_privacy: str | None = None, invites: bool = False
) -> HTMLResponse:
    return HTMLResponse(
        document(
            title="Invitations" if invites else "Workspace members",
            body=body,
            nav="workspaces",
            logout_csrf=logout_csrf,
            show_privacy=show_privacy,
            scripts=("/join/_forms.js", INVITE_BATCH_HREF) if invites else ("/join/_forms.js",),
        ),
        headers={
            **_HEADERS,
            "Content-Security-Policy": with_ui_assets(
                _HEADERS["Content-Security-Policy"], logout_csrf=logout_csrf
            ),
        },
    )


def _token(csrf: str) -> str:
    return html.escape(csrf, quote=True)


def _form(
    action: str,
    csrf: str,
    fields: str,
    label: str,
    *,
    kind: str = "mutation",
    button_class: str | None = None,
) -> str:
    css = "" if button_class is None else f" class='{html.escape(button_class)}'"
    disabled = " disabled" if kind == "invite-create" else ""
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}' data-kind='{kind}'>"
        f"<input type='hidden' name='csrf_token' value='{_token(csrf)}'>{fields}"
        f"<button{css}{disabled}>{html.escape(label)}</button></form>"
    )


def _invite_date(item: dict[str, Any]) -> str:
    """The date that matters for the invitation's state, as a mono YYYY-MM-DD."""
    state = item["state"]
    if state == "revoked":
        label, stamp = "Revoked", item["revoked_at"]
    elif state == "expired":
        label, stamp = "Expired", item["expires_at"]
    elif state == "exhausted":
        label, stamp = "Created", item["created_at"]
    else:
        label, stamp = "Expires", item["expires_at"]
    return f"{label} {mono(str(stamp)[:10])}"


def _js_note() -> str:
    return (
        "<p class='note'>JavaScript is required to create an invitation; "
        "other forms submit normally.</p>"
    )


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
    root = f"/console/workspaces/{workspace_id}"
    rows = []
    active_count = 0
    for item in data["items"]:
        state = item["state"]
        controls = badge(state, _INVITE_TONES.get(state, ""))
        if state == "active":
            active_count += 1
            controls += (
                "<label hidden><input type='checkbox' data-invite-select "
                f"aria-label='Select invitation {active_count}'> Select</label>"
                + _form(
                    f"/console/api/workspaces/{workspace_id}/invites/{item['id']}/revoke",
                    csrf,
                    "",
                    "Revoke",
                    button_class=_SECONDARY,
                )
            )
        rows.append(
            row_item(
                f"<div>{badge(item['role'])} "
                f"{mono(str(item['uses']) + '/' + str(item['max_uses']))} uses</div>"
                f"<div class='sub' data-invite-date>{_invite_date(item)}</div>",
                controls,
            )
        )
    batch = (
        "<div data-invite-batch hidden>"
        "<label><input type='checkbox' data-invite-all> Select all on this page</label> "
        "<button type='button' class='btn btn--danger-outline' disabled>"
        "Revoke selected</button><p data-batch-status aria-live='polite'></p></div>"
        if active_count
        else ""
    )
    create = _form(
        f"/console/api/workspaces/{workspace_id}/invites",
        csrf,
        "<label class='field'>Role <select name='role'><option>member</option>"
        "<option>viewer</option></select></label>"
        "<label class='field'>Uses <input name='max_uses' type='number' min='1' max='50' "
        "value='1'></label>"
        "<label class='field'>Expiry days <input name='expiry_days' type='number' min='1' "
        "max='30' value='7'></label>",
        "Create invitation",
        kind="invite-create",
        button_class="btn",
    )
    next_link = ""
    if data["next_cursor"] is not None:
        query = urlencode(
            {"cursor": data["next_cursor"], "limit": request.query_params.get("limit", "20")}
        )
        next_link = (
            f"<div class='pager'><a rel='next' href='?{html.escape(query, quote=True)}'>"
            "Next page</a></div>"
        )
    return _page(
        crumbs(("/console/workspaces", "Workspaces"), (root, "Workspace"), (None, "Invitations"))
        + "<header class='title'><h1>Invitations</h1></header>"
        + ws_nav(workspace_id, "invites", show_invites=True)
        + f"<div class='split'><div class='col'><section class='section'><h2>Invitations</h2>"
        f"{batch}<ul class='rows'>{''.join(rows)}</ul>{next_link}"
        "<p class='note'>Revoking stops new joins. People who already joined stay members; "
        f"remove them under <a href='{html.escape(root, quote=True)}/members'>Members</a>.</p>"
        "</section></div><aside class='rail'><section class='section'><h2>New invitation</h2>"
        f"<div class='form--well'>{create}{_js_note()}"
        "<p role='status'></p>"
        "<section data-result hidden aria-live='polite'></section></div></section></aside></div>",
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
        invites=True,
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
    items = "".join(
        _member_row(member, data["self_member_id"], own_role, allowed_roles, workspace_id, csrf)
        for member in data["items"]
    )
    own_note = next(
        member["participation_note"]
        for member in data["items"]
        if member["id"] == data["self_member_id"]
    )
    note = _form(
        f"/console/api/workspaces/{workspace_id}/members/me/note",
        csrf,
        "<label class='field'>Participation note <textarea name='note' maxlength='500'>"
        + html.escape(own_note)
        + "</textarea></label>",
        "Save note",
        button_class="btn btn--secondary",
    )
    leave = _form(
        f"/console/api/workspaces/{workspace_id}/leave",
        csrf,
        f"<input type='hidden' name='expected_member_id' value='{_token(data['self_member_id'])}'>"
        "<label><input type='checkbox' data-confirm required> Confirm leaving</label>",
        "Leave workspace",
        button_class=_DANGER,
    )
    root = f"/console/workspaces/{workspace_id}"
    rail = (
        "<aside class='rail'><section class='section'><h2>Your note</h2>"
        f"<div class='form--well'>{note}</div></section>"
        + _disclosure(
            "Leave workspace",
            "You lose access at once, and so do your agents' grants here. An owner must "
            "transfer ownership before leaving.",
            leave,
        )
        + (
            _disclosure(
                "Transfer ownership",
                "The new owner can delete the workspace and manage every member. "
                "You become an admin.",
                _transfer_html(data["items"], data["self_member_id"], workspace_id, csrf),
            )
            if own_role == "owner"
            else ""
        )
        + "</aside>"
    )
    return _page(
        crumbs(("/console/workspaces", "Workspaces"), (root, "Workspace"), (None, "Members"))
        + "<header class='title'><h1>Members</h1><div class='meta'><span>Your role</span>"
        + badge(own_role)
        + "</div></header>"
        + ws_nav(workspace_id, "members", show_invites=own_role in {"owner", "admin"})
        + legend()
        + "<div class='split'><div class='col'><section class='section'><h2>Members</h2>"
        + f"<ul class='rows'>{items}</ul><p role='status'></p>"
        + "<section data-result hidden aria-live='polite'></section></section></div>"
        + rail
        + "</div>",
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )


def _disclosure(summary: str, note: str, form_html: str) -> str:
    return (
        f"<details class='disc'><summary>{summary}</summary><p class='note'>{note}</p>"
        f"{form_html}</details>"
    )


def _transfer_html(items: list[dict[str, Any]], self_id: str, workspace_id: str, csrf: str) -> str:
    options = "".join(
        f"<option value='{_token(member['id'])}'>"
        + html.escape(member["label"] + " · " + member["role"])
        + "</option>"
        for member in items
        if member["id"] != self_id
    )
    if not options:
        return (
            "<p>No other active members are available for ownership transfer.</p>"
            "<button class='btn btn--secondary' disabled>Transfer ownership</button>"
        )
    return _form(
        f"/console/api/workspaces/{workspace_id}/transfer-owner",
        csrf,
        "<label>New owner <select name='member_id' required>" + options + "</select></label>"
        "<input type='hidden' name='confirmed' value='true'>"
        "<label><input type='checkbox' data-confirm required> Confirm transfer</label>",
        "Transfer ownership",
        button_class=_DANGER,
    )


def _member_row(
    member: dict[str, Any],
    self_id: str,
    own_role: str,
    allowed_roles: tuple[str, ...],
    workspace_id: str,
    csrf: str,
) -> str:
    mid = html.escape(member["id"], quote=True)
    main = (
        f"<div><strong>{peer_inline(member['label'])}</strong> {badge(member['role'])}"
        + (" " + badge("You") if member["id"] == self_id else "")
        + (
            " " + badge("Content scan flagged", "warn")
            if member["secret_scan"] == "suspected"  # noqa: S105
            else ""
        )
        + "</div><div class='sub'>"
        + (
            peer_inline(member["participation_note"])
            if member["participation_note"]
            else "No participation note"
        )
        + "</div>"
    )
    if (
        own_role in {"owner", "admin"}
        and mid != self_id
        and member["role"] != "owner"
        and (own_role == "owner" or member["role"] != "admin")
    ):
        role = "".join(
            f"<option{' selected' if value == member['role'] else ''}>{value}</option>"
            for value in allowed_roles
        )
        main += (
            "<div class='actions'>"
            + _form(
                f"/console/api/workspaces/{workspace_id}/members/{mid}/role",
                csrf,
                f"<label class='field'>Role <select name='role'>{role}</select></label>",
                "Save role",
                button_class=_SECONDARY,
            )
            + _form(
                f"/console/api/workspaces/{workspace_id}/members/{mid}/revoke",
                csrf,
                "",
                "Revoke",
                button_class=_DANGER_SMALL,
            )
            + "</div>"
        )
    return row_item(main, stack=True)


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
