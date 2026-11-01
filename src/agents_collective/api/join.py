"""Human-only invite continuation and explicit acceptance pages."""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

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


def _page(body: str, *, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Join workspace</title></head><body><main>"
        + body
        + "</main><script src='/join/_forms.js' defer></script></body></html>",
        status_code=status,
        headers=_HEADERS,
    )


def _hidden(csrf: str) -> str:
    return "<input type='hidden' name='csrf_token' value='" + html.escape(csrf, quote=True) + "'>"


def _form(action: str, csrf: str, fields: str, label: str) -> str:
    return (
        f"<form method='post' action='{html.escape(action, quote=True)}' data-kind='join'>"
        + _hidden(csrf)
        + fields
        + f"<button disabled>{html.escape(label)}</button></form>"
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
            "<h1>Join a workspace</h1><p>Sign in to review and accept an invitation.</p>"
            "<a href='/login?join=1'>Sign in to join</a>"
        )
    try:
        data, csrf = await run_console_operation(request, "invite_preview", security)
    except Unauthorized:
        return RedirectResponse("/login?join=1", status_code=303, headers=_HEADERS)
    if data["preview"] is None:
        entry = _form(
            "/join",
            csrf,
            "<label>Invitation code <input name='code' required maxlength='32' "
            "autocomplete='off'></label>",
            "Preview invitation",
        )
        return _page(
            "<h1>Join a workspace</h1>"
            + entry
            + "<p role='status'></p>"
            + _cancel(csrf)
            + "<p>No-JavaScript submission is disabled.</p>"
            + "<a href='/console/workspaces'>Back to workspaces</a>"
        )
    preview = data["preview"]
    fields = "".join(
        "<dt>" + html.escape(label) + "</dt><dd>" + html.escape(str(preview[key])) + "</dd>"
        for key, label in (
            ("name", "Workspace"),
            ("inviter_label", "Invited by"),
            ("role", "Role"),
            ("sharing_rules", "Sharing boundary"),
            ("expected_contribution", "Expected contribution"),
        )
    )
    warning = (
        "<p role='status'>Content scan flagged</p>"
        if preview["secret_scan"] == "suspected"  # noqa: S105
        else ""
    )
    form = _form(
        "/join/accept",
        csrf,
        _hidden_confirmation(data["confirmation"]) + "<label>Participation note (optional) "
        "<textarea name='note' maxlength='500'></textarea></label>"
        + "<label><input type='checkbox' data-confirm required> I accept this invitation</label>",
        "Accept and join",
    )
    return _page(
        "<h1>Review invitation</h1><dl>"
        + fields
        + "</dl><h2>Workspace brief</h2><pre>"
        + html.escape(preview["brief"])
        + "</pre>"
        + warning
        + form
        + _cancel(csrf)
        + "<p role='status'></p>"
        + "<p>Joining grants access only to this shared workspace.</p>"
        + "<p>No-JavaScript submission is disabled.</p>"
        + "<a href='/console/workspaces'>Back to workspaces</a>"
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
