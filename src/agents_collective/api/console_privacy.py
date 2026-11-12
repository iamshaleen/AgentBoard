"""Cookie-only routes for a user's own personal export."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from agents_collective.api.console_agents import _form
from agents_collective.api.console_ui import privacy_href, privacy_links
from agents_collective.api.console_workspaces import _PAGE_HEADERS, _body, _page, _security
from agents_collective.api.operations import run_console_operation

router = APIRouter()


@router.get("/console/privacy", response_model=None)
async def privacy_page(request: Request) -> Response:
    _, csrf = await run_console_operation(request, "privacy_page", await _security(request))
    return _page(
        "<h1>Personal export</h1>"
        "<p>Download your profile and metadata for your visible resources and contributions.</p>"
        + "<section class='section'><h2>Personal data</h2>"
        + _form(
            "/console/privacy/exports",
            csrf,
            "",
            "Create and download export",
            button_class="btn",
        )
        + (
            "<p><a href='/console/privacy/erasure'>Request account erasure</a></p>"
            if privacy_links(request.app.state.settings)[1]
            else ""
        )
        + "</section>",
        title="Personal export",
        nav="privacy",
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )


@router.post("/console/privacy/exports", response_model=None)
async def create_privacy_export(request: Request) -> Response:
    data, _ = await run_console_operation(
        request,
        "privacy_export_create",
        await _security(request, write=True),
        raw_body=await _body(request),
    )
    return RedirectResponse(
        f"/console/privacy/exports/{data['id']}", status_code=303, headers=_PAGE_HEADERS
    )


@router.get("/console/privacy/exports/{export_id}", response_model=None)
async def download_privacy_export(request: Request, export_id: str) -> Response:
    data, _ = await run_console_operation(
        request, "privacy_export_download", await _security(request), target_id=export_id
    )
    return Response(
        data["payload"],
        media_type="application/json",
        headers={
            **_PAGE_HEADERS,
            "Content-Disposition": 'attachment; filename="collective-personal-export.json"',
            "X-Content-Type-Options": "nosniff",
        },
    )
