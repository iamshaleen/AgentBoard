"""Local console erasure confirmation, acceptance, and one-request status."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from agents_collective.api.console_agents import _form
from agents_collective.api.console_ui import privacy_href
from agents_collective.api.console_workspaces import _PAGE_HEADERS, _body, _page, _security
from agents_collective.api.operations import run_console_operation
from agents_collective.security.workspace_inputs import ERASURE_COOKIE
from agents_collective.services.erasure_service import COOKIE_PATH, STATUS_SECONDS

router = APIRouter()


def _status_path(request_id: str) -> str:
    return f"{COOKIE_PATH}/{request_id}/status"


@router.get("/console/privacy/erasure", response_model=None)
async def confirm_erasure(request: Request) -> Response:
    data, csrf = await run_console_operation(request, "erasure_confirm", await _security(request))
    status_path = _status_path(data["request_id"])
    response = _page(
        "<h1>Request account erasure</h1>"
        "<p>Transfer or retire every workspace you own first. Accepting disables your account "
        "and revokes access. Content removal remains pending.</p>"
        f"<p>Bookmark or copy this <a href='{status_path}'>request status link</a> "
        "before submitting. If submission is interrupted, open the link in this browser "
        "before starting a new request.</p>"
        + _form(
            COOKIE_PATH,
            csrf,
            "<label><input type='checkbox' name='confirmed' value='true' required>"
            " Disable my account and accept the pending erasure request</label>",
            "Submit erasure request",
            button_class="btn btn--danger",
        ),
        title="Request account erasure",
        nav="privacy",
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )
    response.set_cookie(
        ERASURE_COOKIE,
        data["challenge"],
        max_age=STATUS_SECONDS,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.public_base_url.startswith("https://"),
    )
    return response


@router.post("/console/privacy/erasure", response_model=None)
async def accept_erasure(request: Request) -> Response:
    data, _ = await run_console_operation(
        request,
        "erasure_accept",
        await _security(request, write=True),
        raw_body=await _body(request),
    )
    return RedirectResponse(
        _status_path(data["request_id"]), status_code=303, headers=_PAGE_HEADERS
    )


@router.get("/console/privacy/erasure/{request_id}/status", response_model=None)
async def erasure_status(request: Request, request_id: str) -> Response:
    data, _ = await run_console_operation(
        request, "erasure_status", await _security(request), target_id=request_id
    )
    return JSONResponse(data, headers=_PAGE_HEADERS)
