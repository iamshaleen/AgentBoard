"""Cookie-only shared task pages and strict JSON/native form adapters."""

from __future__ import annotations

import html
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from agents_collective.api.console_agents import _form, _hidden
from agents_collective.api.console_ui import (
    badge,
    crumbs,
    legend,
    mono,
    peer_block,
    peer_inline,
    privacy_href,
    row_link,
    sheet,
    sheet_trigger,
    ws_nav,
)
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


_STATE_TONES = {
    "open": "outline",
    "claimed": "accent",
    "submitted": "warn",
    "changes_requested": "warn",
    "accepted": "ok",
    "rejected": "danger",
}
_SENTENCE = "Claiming coordinates ownership; it does not execute work."


def _state_badge(state: str) -> str:
    return badge(state, _STATE_TONES.get(state, ""))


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
    root = "/console/workspaces/" + workspace["id"]
    rows = "".join(
        row_link(
            f"{root}/tasks/{item['task_id']}",
            peer_inline(item["title"]),
            _state_badge(item["state"]),
        )
        for item in data["items"]
    )
    body = (
        crumbs(
            ("/console/workspaces", "Workspaces"),
            (root, peer_inline(workspace["name"])),
            (None, "Tasks"),
        )
        + f"<header class='title'><h1>{peer_inline(workspace['name'])}</h1><div class='meta'>"
        f"<span>Your role</span>{badge(workspace['role'])}</div></header>"
        + ws_nav(workspace["id"], "tasks", show_invites=workspace["role"] in {"owner", "admin"})
        + f"<h2>Shared tasks</h2><p class='note'>{_SENTENCE}</p>"
        + legend()
        + f"<div class='split'><div class='col'><ul class='rows'>{rows}</ul>"
    )
    if data["next_cursor"]:
        from urllib.parse import urlencode

        body += (
            "<div class='pager'><a href='?"
            + html.escape(
                urlencode(
                    dict(cursor=data["next_cursor"], limit=request.query_params.get("limit", "20"))
                ),
                quote=True,
            )
            + "'>Next</a></div>"
        )
    body += "</div>"
    if workspace["state"] == "active" and workspace["role"] != "viewer":
        body += "<aside class='rail'><section class='section'><h2>New task</h2>"
        body += "<div class='form--well'>" + _form(
            f"/console/api/workspaces/{workspace_id}/tasks",
            csrf,
            _hidden("idempotency_key", str(uuid4()))
            + "<label class='field'>Title <input name='title' required maxlength='200'></label>"
            + "<label class='field'>Description <textarea name='description'></textarea></label>",
            "Create task",
            button_class="btn",
        )
        body += "</div></section></aside>"
    body += "</div>"
    return _page(
        body,
        title="Tasks",
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )


_LIFE_STEPS = ("Open", "Claimed", "Submitted", "Reviewed")
_LIFE_CURRENT = {"open": 0, "claimed": 1, "changes_requested": 1, "submitted": 2}


def _life_item(label: str, *, current: bool = False, done: bool = False) -> str:
    if current:
        return (
            "<li aria-current='step'><span><span class='vh'>Current step: </span>"
            f"{label}</span></li>"
        )
    return (
        f"<li class='done'><span>{label}</span></li>" if done else f"<li><span>{label}</span></li>"
    )


def _lifecycle(state: str) -> str:
    """Lifecycle strip derived from the state word only."""
    if state == "cancelled":
        return (
            "<ol class='life life--ended' aria-label='Task lifecycle'>"
            + _life_item("Cancelled", current=True)
            + "</ol>"
        )
    labels = list(_LIFE_STEPS)
    if state == "changes_requested":
        labels[1] = "Changes requested"
    if state in {"accepted", "rejected"}:
        labels[3] = state.capitalize()
        position = 3
    else:
        position = _LIFE_CURRENT.get(state, 0)
    items = "".join(
        _life_item(label, current=index == position, done=index < position)
        for index, label in enumerate(labels)
    )
    return f"<ol class='life' aria-label='Task lifecycle'>{items}</ol>"


def _artifact_html(item: TaskDetail) -> str:
    artifact = item.latest_artifact
    if not artifact:
        return ""
    meta = [artifact.author_member_id]
    if artifact.author_agent_id:
        meta.append("via agent")
    meta.append(artifact.created_at)
    out = f"<section class='section'><h2>Result version {artifact.version_no}</h2>"
    # The "Untrusted peer ..." captions appear only when peer text is shown, as before
    # (test_task_api.py:510 forbids "peer result" once the text is removed).
    out += peer_block(
        "Untrusted peer result text" if artifact.result is not None else "Result",
        artifact.result,
        meta=tuple(meta),
        removed="Result text removed." if artifact.tombstoned else None,
    )
    if (review := artifact.review) is not None:
        out += "<p>Review decision · " + badge(review.decision) + "</p>"
        out += peer_block(
            "Untrusted peer review feedback" if review.feedback is not None else "Review feedback",
            review.feedback,
            meta=(review.reviewer_member_id, review.created_at),
            removed="Review feedback removed." if review.tombstoned else None,
        )
    return out + "</section>"


@router.get("/console/workspaces/{workspace_id}/tasks/{task_id}", response_model=None)
async def task_page(request: Request, workspace_id: str, task_id: str) -> Response:
    security = await _security(request)
    if not security.credential:
        return RedirectResponse("/login", status_code=303, headers=_PAGE_HEADERS)
    data, csrf = await run_console_operation(
        request, "task_get", security, path_id=workspace_id, target_id=task_id
    )
    item = TaskDetail.model_validate(data)
    workspace_root = f"/console/workspaces/{item.workspace_id}"
    root = f"{workspace_root}/tasks/{item.task_id}"
    forms = _task_forms(item, csrf)
    body = (
        crumbs(
            ("/console/workspaces", "Workspaces"),
            (workspace_root, "Workspace"),
            (f"{workspace_root}/tasks", "Tasks"),
        )
        + f"<header class='title'><h1>{peer_inline(item.title)}</h1>{_lifecycle(item.state)}"
        f"<p class='note'>{_SENTENCE}</p></header>"
        + legend()
        + "<div class='split'><div class='col'><section class='section'><h2>Description</h2>"
        + peer_block("Untrusted peer text · task description", item.description)
        + "</section><dl class='dl'><dt>Claim owner</dt><dd>"
        + mono(item.claimant_member_id or "None")
        + "</dd><dt>Claim expires</dt><dd>"
        + html.escape(item.expires_at or "None")
        + "</dd></dl>"
        + _artifact_html(item)
        + f"<p><a href='{root}/history'>Task history</a></p></div>"
        + (f"<aside class='rail'>{forms}</aside>" if forms else "")
        + "</div>"
    )
    return _page(
        body,
        title="Task",
        logout_csrf=csrf,
        show_privacy=privacy_href(request.app.state.settings),
    )


def _section(heading: str, body: str) -> str:
    return f"<section class='section'><h2>{heading}</h2>{body}</section>" if body else ""


_SECONDARY = "btn btn--secondary btn--small"


def _task_forms(item: TaskDetail, csrf: str) -> str:
    controls = item.console_actions
    if controls is None:
        return ""
    root = f"/console/api/workspaces/{item.workspace_id}/tasks/{item.task_id}"
    attempt = _hidden("attempt_id", item.attempt_id) if item.attempt_id is not None else ""
    actions = (
        (controls.claim, "claim", "Claim", "", "btn"),
        (controls.renew, "claim", "Renew", attempt, _SECONDARY),
        (controls.release, "release", "Release", attempt, _SECONDARY),
        (controls.cancel, "cancel", "Cancel task", "", _SECONDARY),
    )

    def simple(entries: tuple[tuple[bool, str, str, str, str], ...]) -> str:
        return "".join(
            _form(
                f"{root}/{action}",
                csrf,
                _hidden("idempotency_key", str(uuid4())) + fields,
                label,
                button_class=css,
            )
            for enabled, action, label, fields, css in entries
            if enabled
        )

    claim_group = simple(actions[:3])
    other = simple(actions[3:])
    if controls.delete:
        other = f"<div class='btnrow'>{other}{sheet_trigger('del-task', 'Delete task')}</div>"
        other += sheet(
            "del-task",
            "Delete this task?",
            f"<p><strong>{peer_inline(item.title)}</strong>, its result versions and reviews are "
            "removed for every member.</p><p class='note'>This cannot be undone. Its audit entries "
            "move to deleted task history.</p>",
            _delete_form(
                f"/console/workspaces/{item.workspace_id}/tasks/{item.task_id}/delete",
                csrf,
                "task",
                item.task_id,
            ),
            "Keep task",
        )
    elif other:
        other = f"<div class='btnrow'>{other}</div>"
    submit = ""
    if controls.submit and item.attempt_id is not None and item.attempt_brief_version is not None:
        submit = (
            "<div class='form--well'>"
            + _form(
                f"{root}/submit",
                csrf,
                _hidden("idempotency_key", f"console-submit:{item.attempt_id}")
                + attempt
                + _hidden("expected_brief_version", str(item.attempt_brief_version))
                + _hidden("base_version_no", str(item.latest_version_no))
                + "<label class='field'>Result "
                + "<textarea name='result' required maxlength='65536'></textarea></label>",
                "Submit result",
                button_class="btn",
            )
            + "</div>"
        )
    review = ""
    if controls.redact_review_feedback and (artifact := item.latest_artifact) and artifact.review:
        review += _form(
            f"/console/workspaces/{item.workspace_id}/tasks/{item.task_id}/review-feedback/redact",
            csrf,
            _hidden("review_id", artifact.review.id),
            "Remove review feedback",
            button_class="btn btn--danger-outline btn--small",
        )
    if controls.review and (artifact := item.latest_artifact) is not None:
        review += (
            "<div class='form--well'>"
            + _form(
                f"{root}/review",
                csrf,
                _hidden("idempotency_key", f"console-review:{artifact.id}")
                + _hidden("expected_version_no", str(artifact.version_no))
                + _hidden("expected_brief_version", str(artifact.brief_version))
                + "<label class='field'>Decision <select name='decision' required>"
                + "<option value=''>Choose a decision</option>"
                + "<option value='approve'>Approve</option>"
                + "<option value='request_changes'>Request changes</option>"
                + "<option value='reject'>Reject</option></select></label>"
                + "<label class='field'>Feedback "
                + "<textarea name='feedback' maxlength='2048'></textarea></label>",
                "Record review",
                button_class="btn",
            )
            + "</div>"
        )
    return (
        _section("Claim", claim_group)
        + _section("Other actions", other)
        + _section("Submit a result", submit)
        + _section("Review this result", review)
    )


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
