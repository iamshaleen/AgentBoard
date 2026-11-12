"""Human-only invite continuation and explicit acceptance pages."""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from agents_collective.api.console_ui import (
    badge,
    document,
    peer_block,
    peer_inline,
    with_ui_assets,
)
from agents_collective.api.console_workspaces import _body, _security
from agents_collective.api.operations import run_console_operation
from agents_collective.auth.sessions import join_cookie_name
from agents_collective.errors import Unauthorized

router = APIRouter()
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; connect-src 'self'; "
        "form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    ),
}

_FORMS_JS = r"""'use strict';
const inviteKeys = 'code,created_at,expires_at,id,link,max_uses,revoked_at,role,state,uses';
const uuid = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
const workspacePath = new RegExp('^/console/workspaces(?:/' + uuid +
  '(?:/(?:members|invites))?)?$');
const codePattern = new RegExp('^[0-9ABCDEFGHJKMNPQRSTVWXYZ]{5}-' +
  '[0-9ABCDEFGHJKMNPQRSTVWXYZ]{5}$');
function validInvite(data) {
  if (!data || Object.keys(data).sort().join(',') !== inviteKeys ||
      !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(data.id) ||
      !['member', 'viewer'].includes(data.role) || !Number.isInteger(data.max_uses) ||
      data.max_uses < 1 || data.max_uses > 50 || !Number.isInteger(data.uses) ||
      data.uses < 0 || data.uses > data.max_uses || typeof data.expires_at !== 'string' ||
      !(data.revoked_at === null || typeof data.revoked_at === 'string') ||
      typeof data.created_at !== 'string' ||
      !['active', 'expired', 'exhausted', 'revoked'].includes(data.state) ||
      !codePattern.test(data.code)) return false;
  try {
    const link = new URL(data.link);
    return link.origin === location.origin &&
      /^\/join\/aci_[A-Za-z0-9_-]+_[A-Za-z0-9_-]+$/.test(link.pathname) &&
      !link.search && !link.hash;
  } catch (_) { return false; }
}
function validNextPath(path) {
  return path === '/join' || workspacePath.test(path);
}
document.addEventListener('submit', async (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || !form.matches('form[data-kind]')) return;
  event.preventDefault();
  if (!form.reportValidity()) return;
  const button = form.querySelector('button');
  const status = document.querySelector('[role="status"]');
  const result = document.querySelector('[data-result]');
  button.disabled = true;
  if (status) status.textContent = '';
  try {
    const response = await fetch(form.action, {
      method: 'POST', mode: 'cors', credentials: 'same-origin',
      referrerPolicy: 'no-referrer', redirect: 'error',
      headers: {Accept: 'application/json'},
      body: new URLSearchParams(new FormData(form))
    });
    const type = response.headers.get('content-type') || '';
    const isJson = type.toLowerCase().split(';', 1)[0].trim() === 'application/json';
    if (response.status >= 400 && response.status < 500 && isJson) {
      try {
        const error = await response.json();
        if (typeof error.error?.message !== 'string') throw new Error();
        if (status) status.textContent = error.error.message;
        button.disabled = false;
        return;
      } catch (_) { throw new Error(); }
    }
    if (!response.ok || !isJson) throw new Error();
    const data = await response.json();
    if (form.dataset.kind === 'invite-create') {
      if (response.status !== 201 || !validInvite(data)) throw new Error();
      result.replaceChildren();
      const linkLabel = document.createElement('p');
      linkLabel.textContent = 'Invitation link: ' + data.link;
      const codeLabel = document.createElement('p');
      codeLabel.textContent = 'Invitation code: ' + data.code;
      result.append(linkLabel, codeLabel); result.hidden = false;
      form.remove();
      return;
    }
    if (response.status !== 200 || !data || Object.keys(data).length !== 1 ||
        typeof data.next_path !== 'string' || !validNextPath(data.next_path)) throw new Error();
    location.assign(data.next_path);
  } catch (_) {
    if (status) status.textContent =
      'Outcome unknown. Do not retry automatically; reload to inspect the current state.';
  }
});
document.querySelectorAll('form[data-kind] button').forEach((button) => {
  button.disabled = false;
});
"""


def _page(
    body: str, *, status: int = 200, narrow: bool = True, logout_csrf: str | None = None
) -> HTMLResponse:
    return HTMLResponse(
        document(
            title="Join workspace",
            body=body,
            nav=None,
            scripts=("/join/_forms.js",),
            narrow=narrow,
            brand=bool(logout_csrf),
            logout_csrf=logout_csrf,
        ),
        status_code=status,
        headers={
            **_HEADERS,
            "Content-Security-Policy": with_ui_assets(_HEADERS["Content-Security-Policy"]),
        },
    )


def _hidden(csrf: str) -> str:
    return "<input type='hidden' name='csrf_token' value='" + html.escape(csrf, quote=True) + "'>"


def _form(action: str, csrf: str, fields: str, label: str, *, button_class: str = "btn") -> str:
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}' data-kind='join'>"
        + _hidden(csrf)
        + fields
        + f"<button class='{button_class}' disabled>{html.escape(label)}</button></form>"
    )


async def _run(
    request: Request, operation: str, *, body: bytes | None = None
) -> tuple[dict[str, Any], str]:
    write = body is not None
    security = await _security(request, write=write)
    return await run_console_operation(request, operation, security, raw_body=body, path_id=None)


@router.get("/join/_forms.js")
async def join_forms_script() -> Response:
    return Response(
        _FORMS_JS,
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
        },
    )


@router.get("/join", response_model=None)
async def join_page(request: Request) -> Response:
    security = await _security(request)
    if not security.credential:
        return _page(
            "<section class='auth'><h1>Join a workspace</h1>"
            "<p class='lead'>Sign in to review and accept an invitation.</p>"
            "<a class='btn btn--block' href='/login?join=1'>Sign in to join</a></section>"
        )
    try:
        data, csrf = await run_console_operation(request, "invite_preview", security)
    except Unauthorized:
        return RedirectResponse("/login?join=1", status_code=303, headers=_HEADERS)
    if data["preview"] is None:
        entry = _form(
            "/join",
            csrf,
            "<label class='field'>Invitation code <input name='code' required maxlength='32' "
            "autocomplete='off'></label>",
            "Preview invitation",
        )
        return _page(
            "<h1>Join a workspace</h1><section class='section'>"
            + entry
            + "<p role='status'></p>"
            + _cancel(csrf)
            + "<p class='note'>No-JavaScript submission is disabled.</p>"
            + "<a href='/console/workspaces'>Back to workspaces</a></section>",
            logout_csrf=csrf,
        )
    preview = data["preview"]
    fields = (
        "<dt>Workspace</dt><dd>" + peer_inline(preview["name"]) + "</dd>"
        "<dt>Invited by</dt><dd>" + peer_inline(preview["inviter_label"]) + "</dd>"
        "<dt>Role</dt><dd>" + badge(preview["role"]) + "</dd>"
        "<dt>Sharing boundary</dt><dd>" + peer_inline(preview["sharing_rules"]) + "</dd>"
        "<dt>Expected contribution</dt><dd>"
        + peer_inline(preview["expected_contribution"])
        + "</dd>"
    )
    warning = (
        "<div class='banner banner--warn'><div><strong>Content scan flagged</strong></div></div>"
        if preview["secret_scan"] == "suspected"  # noqa: S105
        else ""
    )
    form = _form(
        "/join/accept",
        csrf,
        _hidden_confirmation(data["confirmation"])
        + "<label class='field'>Participation note (optional) "
        "<textarea name='note' maxlength='500'></textarea></label>"
        + "<label><input type='checkbox' data-confirm required> I accept this invitation</label>",
        "Accept and join",
    )
    return _page(
        "<header class='title'><h1>Review invitation</h1></header>"
        "<div class='split'><div class='col'><section class='section'><dl class='dl'>"
        + fields
        + "</dl>"
        + peer_block("Workspace brief", preview["brief"])
        + "</section></div><aside class='rail'><section class='section'>"
        + warning
        + form
        + _cancel(csrf)
        + "<p role='status'></p>"
        + "<p class='note'>Joining grants access only to this shared workspace.</p>"
        + "<p class='note'>No-JavaScript submission is disabled.</p>"
        + "<a href='/console/workspaces'>Back to workspaces</a></section></aside></div>",
        narrow=False,
        logout_csrf=csrf,
    )


def _hidden_confirmation(value: str) -> str:
    return (
        "<input type='hidden' name='confirmation' value='" + html.escape(value, quote=True) + "'>"
    )


def _cancel(csrf: str) -> str:
    return _form("/join/cancel", csrf, "", "Cancel")


@router.post("/join", response_model=None)
async def select_join_code(request: Request) -> Response:
    data, _ = await _run(request, "invite_select", body=await _body(request))
    return JSONResponse(
        {"next_path": "/join"},
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/join/accept", response_model=None)
async def accept_join(request: Request) -> Response:
    data, _ = await _run(request, "invite_redeem", body=await _body(request))
    return JSONResponse(
        {"next_path": "/console/workspaces/" + data["workspace_id"]},
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/join/cancel", response_model=None)
async def cancel_join(request: Request) -> Response:
    await _run(request, "join_cancel", body=await _body(request))
    return JSONResponse(
        {"next_path": "/join"},
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/join/{aci_token}", response_model=None)
async def stage_join_link(request: Request, aci_token: str) -> Response:
    security = await _security(request)
    data, _ = await run_console_operation(request, "join_stage", security, path_id=aci_token)
    if security.credential:
        response = RedirectResponse("/join", status_code=303, headers=_HEADERS)
    else:
        response = RedirectResponse("/join", status_code=303, headers=_HEADERS)
        response.set_cookie(
            join_cookie_name(request.app.state.settings),
            data["browser_token"],
            max_age=300,
            httponly=True,
            secure=request.app.state.settings.env == "prod",
            samesite="lax",
            path="/",
        )
    return response
