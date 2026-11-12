"""Cookie-only shared task pages and strict JSON/native form adapters."""

from __future__ import annotations

import html
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from agents_collective.api.console_agents import _form, _hidden
from agents_collective.api.console_workspaces import (
    _PAGE_HEADERS,
    _body,
    _delete_form,
    _history_page,
    _page,
    _security,
)
from agents_collective.api.operations import run_console_operation
from agents_collective.api.schemas import (
    TASK_SUBMIT_WIRE_BYTES,
    TaskDetail,
    TaskRedactReviewFeedbackOut,
    TaskReviewOut,
    TaskSubmitOut,
)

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
    data, csrf = await run_console_operation(
        request, "task_get", security, path_id=workspace_id, target_id=task_id
    )
    item = TaskDetail.model_validate(data)
    body = (
        "<h1>"
        + html.escape(item.title)
        + "</h1><pre>"
        + html.escape(item.description)
        + "</pre><p>"
        + html.escape(item.state)
        + "</p><p>Claiming coordinates ownership; it does not execute work.</p>"
        + "<p>Claim owner: "
        + html.escape(item.claimant_member_id or "None")
        + " · expires: "
        + html.escape(item.expires_at or "None")
        + "</p>"
    )
    if artifact := item.latest_artifact:
        body += f"<h2>Result version {artifact.version_no}</h2>"
        if artifact.result is not None:
            body += (
                "<p>Untrusted peer result text</p><pre>" + html.escape(artifact.result) + "</pre>"
            )
        if artifact.tombstoned:
            body += "<p>Result text removed.</p>"
        if artifact.review is not None:
            body += "<p>Review decision · " + html.escape(artifact.review.decision) + "</p>"
            if artifact.review.feedback is not None:
                body += (
                    "<p>Untrusted peer review feedback</p><pre>"
                    + html.escape(artifact.review.feedback)
                    + "</pre>"
                )
            if artifact.review.tombstoned:
                body += "<p>Review feedback removed.</p>"
    root = f"/console/workspaces/{item.workspace_id}/tasks/{item.task_id}"
    return _page(body + f"<a href='{root}/history'>Task history</a>" + _task_forms(item, csrf))


def _task_forms(item: TaskDetail, csrf: str) -> str:
    controls = item.console_actions
    if controls is None:
        return ""
    root = f"/console/api/workspaces/{item.workspace_id}/tasks/{item.task_id}"
    attempt = _hidden("attempt_id", item.attempt_id) if item.attempt_id is not None else ""
    actions = (
        (controls.claim, "claim", "Claim", ""),
        (controls.renew, "claim", "Renew", attempt),
        (controls.release, "release", "Release", attempt),
        (controls.cancel, "cancel", "Cancel task", ""),
    )
    forms = "".join(
        _form(f"{root}/{action}", csrf, _hidden("idempotency_key", str(uuid4())) + fields, label)
        for enabled, action, label, fields in actions
        if enabled
    )
    if controls.delete:
        forms += _delete_form(
            f"/console/workspaces/{item.workspace_id}/tasks/{item.task_id}/delete",
            csrf,
            "task",
            item.task_id,
        )
    if controls.submit and item.attempt_id is not None and item.attempt_brief_version is not None:
        forms += _form(
            f"{root}/submit",
            csrf,
            _hidden("idempotency_key", f"console-submit:{item.attempt_id}")
            + attempt
            + _hidden("expected_brief_version", str(item.attempt_brief_version))
            + _hidden("base_version_no", str(item.latest_version_no))
            + "<label>Result "
            + "<textarea name='result' required maxlength='65536'></textarea></label>",
            "Submit result",
        )
    if controls.redact_review_feedback and (artifact := item.latest_artifact) and artifact.review:
        forms += _form(
            f"/console/workspaces/{item.workspace_id}/tasks/{item.task_id}/review-feedback/redact",
            csrf,
            _hidden("review_id", artifact.review.id),
            "Remove review feedback",
        )
    if controls.review and (artifact := item.latest_artifact) is not None:
        forms += _form(
            f"{root}/review",
            csrf,
            _hidden("idempotency_key", f"console-review:{artifact.id}")
            + _hidden("expected_version_no", str(artifact.version_no))
            + _hidden("expected_brief_version", str(artifact.brief_version))
            + "<label>Decision <select name='decision' required>"
            + "<option value=''>Choose a decision</option><option value='approve'>Approve</option>"
            + "<option value='request_changes'>Request changes</option>"
            + "<option value='reject'>Reject</option></select></label>"
            + "<label>Feedback <textarea name='feedback' maxlength='2048'></textarea></label>",
            "Record review",
        )
    return forms


@router.get("/console/api/workspaces/{workspace_id}/tasks")
async def list_tasks(request: Request, workspace_id: str) -> JSONResponse:
    data, _ = await run_console_operation(
        request, "task_list", await _security(request), path_id=workspace_id
    )
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/console/api/workspaces/{workspace_id}/tasks/{task_id}", response_model=TaskDetail)
async def get_task(request: Request, workspace_id: str, task_id: str) -> JSONResponse:
    data, _ = await run_console_operation(
        request, "task_get", await _security(request), path_id=workspace_id, target_id=task_id
    )
    return JSONResponse(
        TaskDetail.model_validate(data).model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


async def _mutate(
    request: Request, name: str, workspace_id: str, task_id: str | None = None
) -> Response:
    security = await _security(request, write=True)
    raw_body = (
        await _body(request, max_bytes=TASK_SUBMIT_WIRE_BYTES)
        if name == "task_submit"
        else await _body(request)
    )
    data, _ = await run_console_operation(
        request,
        name,
        security,
        path_id=workspace_id,
        target_id=task_id,
        raw_body=raw_body,
    )
    if security.media_type and security.media_type.startswith("application/x-www-form-urlencoded"):
        return RedirectResponse(
            f"/console/workspaces/{workspace_id}/tasks/{data['task_id']}",
            status_code=303,
            headers=_PAGE_HEADERS,
        )
    if name == "task_submit":
        data = TaskSubmitOut.model_validate(data).model_dump(mode="json")
    elif name == "task_review":
        data = TaskReviewOut.model_validate(data).model_dump(mode="json")
    elif name == "task_redact_review_feedback":
        data = TaskRedactReviewFeedbackOut.model_validate(data).model_dump(mode="json")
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


@router.post(
    "/console/api/workspaces/{workspace_id}/tasks/{task_id}/submit", response_model=TaskSubmitOut
)
async def submit_task(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _mutate(request, "task_submit", workspace_id, task_id)


@router.post(
    "/console/api/workspaces/{workspace_id}/tasks/{task_id}/review", response_model=TaskReviewOut
)
async def review_task(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _mutate(request, "task_review", workspace_id, task_id)


@router.post(
    "/console/workspaces/{workspace_id}/tasks/{task_id}/review-feedback/redact",
    response_model=TaskRedactReviewFeedbackOut,
)
async def redact_review_feedback(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _mutate(request, "task_redact_review_feedback", workspace_id, task_id)


@router.get("/console/workspaces/{workspace_id}/tasks/{task_id}/history", response_model=None)
async def task_history_page(request: Request, workspace_id: str, task_id: str) -> Response:
    return await _history_page(request, "task_history", workspace_id, task_id)


@router.post("/console/workspaces/{workspace_id}/tasks/{task_id}/delete", response_model=None)
async def delete_task(request: Request, workspace_id: str, task_id: str) -> Response:
    security = await _security(request, write=True)
    await run_console_operation(
        request,
        "task_delete",
        security,
        path_id=workspace_id,
        target_id=task_id,
        raw_body=await _body(request),
    )
    return RedirectResponse(
        f"/console/workspaces/{workspace_id}/deleted-history/{task_id}",
        status_code=303,
        headers=_PAGE_HEADERS,
    )
