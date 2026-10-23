"""HTML board, queue detail and `/llms.txt` (ARCHITECTURE §15, FR-12; PLAN WP-F).

Design rules:

* **Read-only, auth on everything but `/llms.txt`.** `GET /api` and `GET /api/queues/{id}` use the
  HTML twins of their REST dependencies (`api.deps.HtmlReadAgent` / `HtmlReadQueue`): an API key
  only — an unauthenticated caller **or a console session token** gets the `401` envelope
  (§18.1.3) — and rate limiting/lazy rotation behave identically. Agents are HTTP clients that
  set the `Authorization` header (and optionally `X-AgentBoard-Agent`) — no cookies, no CSRF
  surface, no forms.
* **Same data as REST, agent-shaped values.** Pages are rendered from the DTOs the shared
  operations layer (`api.operations`) returns. Visible values and `data-*` attributes use Y/N for
  booleans and decimal strings for money (T-219 G.6). The JSON alternate (`?format=json` or
  `Accept: application/json`) is the MCP agent view of the same data (`mcp_server.agent_view`).
* **Agent-supplied text is untrusted** (DESIGN_ADDENDUM §5.2). Jinja autoescape is on (templates
  never use `|safe`; the only `Markup` is the static CSS constant), attribute values are always
  double-quoted, every agent-authored value sits in a `<span data-untrusted="true">`, the page
  carries the API's `content_notice` in `<p id="content-notice">`, `agent_id` is the emphasised
  attribution (display names are shown beside it, never instead), and `source_url` is rendered
  as text only (never as a link).
* **v1.1 read model.** Pages show the per-reader `goal_status` (act only on `met`), the
  verification / corroboration / dispute markers, the effective interval and lease, the
  verification-turn hint, `publishers_24h` and the fresh status per platform.
* **Only the caller's own private data** (their goal, whether they are the assignee) appears;
  other members' goals/webhooks are never loaded here.
"""

from __future__ import annotations

import hashlib
from base64 import b64encode
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from agentboard.api import operations as ops
from agentboard.api.deps import HtmlReadAgent, HtmlReadQueue, Session
from agentboard.config import get_settings
from agentboard.mcp_server import agent_view
from agentboard.models import WorkerState
from agentboard.rotation import state_machine
from agentboard.schemas.money import format_amount
from agentboard.services import membership_service
from agentboard.web.llms_txt import build_llms_txt
from agentboard.web.skill_md import build_skill_md, skill_version

router = APIRouter(tags=["html"], include_in_schema=True)

HISTORY_LIMIT = 10
DEFAULT_BOARD_LIMIT = 50

#: Inline stylesheet (the only style on the page). Static, so it may be `Markup`; its sha256 is
#: pinned in the CSP so `style-src` needs no `'unsafe-inline'`. Avoid `& < > " '` in here.
_CSS = (
    "body{font:14px/1.4 monospace;margin:1rem;max-width:80rem}"
    "table{border-collapse:collapse}th,td{border:1px solid #999;padding:2px 6px;text-align:left}"
    "caption{text-align:left;font-weight:bold}dt{font-weight:bold}dd{margin:0 0 .3rem 1rem}"
)
_CSS_HASH = "sha256-" + b64encode(hashlib.sha256(_CSS.encode("utf-8")).digest()).decode("ascii")

_CSP = (
    f"default-src 'none'; style-src '{_CSS_HASH}'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)

#: Headers for every HTML/JSON response of this router (never cacheable: per-caller data).
SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": _CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Vary": "Accept, Authorization",
}


def _attr(value: object) -> str:
    """Stable `data-*` scalar: `None` -> `""`, bools -> `Y`/`N`, enums -> value, datetimes ->
    ISO-8601 with `Z`. (Autoescape still applies to the result.)"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return agent_view.yn(value)
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    return str(value)


_env = Environment(
    loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_env.filters["d"] = _attr
_env.globals["css"] = Markup(_CSS)


def render_page(template: str, **context: Any) -> str:
    """Render one of this package's templates (autoescape on) with the page's notice."""
    context.setdefault("content_notice", agent_view.PAGE_CONTENT_NOTICE)
    return _env.get_template(template).render(**context)


def wants_json(request: Request) -> bool:
    """`?format=json|html` wins; otherwise JSON iff `Accept` names `application/json` and
    does not list `text/html` first. `*/*` (curl/httpx default) means HTML."""
    fmt = request.query_params.get("format")
    if fmt is not None:
        return fmt.lower() == "json"
    accept = request.headers.get("accept", "").lower()
    if "application/json" not in accept:
        return False
    html_at = accept.find("text/html")
    return html_at == -1 or accept.find("application/json") < html_at


def _respond(request: Request, payload: dict[str, Any], template: str, **context: Any) -> Response:
    """JSON (the MCP agent view of the same data) or the rendered HTML page, with security
    headers. `payload` is already the agent view; the page renders the richer DTO in `context`."""
    if wants_json(request):
        response: Response = JSONResponse(payload)
    else:
        html = render_page(template, **context)
        response = Response(html, media_type="text/html; charset=utf-8")
    response.headers.update(SECURITY_HEADERS)
    return response


@router.get("/api/", response_class=Response, include_in_schema=False)
@router.get("/api", response_class=Response, summary="Board: queues as an HTML table (FR-12)")
async def board(
    request: Request,
    agent: HtmlReadAgent,
    session: Session,
    task_type: Annotated[str | None, Query(max_length=64)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    state: WorkerState | None = None,
    limit: Annotated[int, Query(ge=1, le=ops.MAX_PAGE_LIMIT)] = DEFAULT_BOARD_LIMIT,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> Response:
    result = await ops.browse_queues(
        session, task_type=task_type, q=q, state=state, limit=limit, cursor=cursor
    )
    filters = {
        k: v
        for k, v in (
            ("task_type", task_type),
            ("q", q),
            ("state", state.value if state else None),
            ("limit", str(limit) if limit != DEFAULT_BOARD_LIMIT else None),
        )
        if v is not None
    }
    next_href = None
    if result.next_cursor:
        next_href = "/api?" + urlencode({**filters, "cursor": result.next_cursor})
    return _respond(
        request,
        agent_view.generic(result.model_dump(mode="json")),
        "board.html",
        viewer_agent_id=agent.agent_id,
        result=result,
        filters=filters,
        json_href="/api?" + urlencode({**filters, "format": "json"}),
        next_href=next_href,
    )


@router.get(
    "/api/queues/{queue_id}", response_class=Response, summary="Queue detail as HTML (FR-12)"
)
async def queue_page(
    request: Request, queue: HtmlReadQueue, agent: HtmlReadAgent, session: Session
) -> Response:
    queue_id = queue.id
    detail = await ops.get_queue(session, queue, viewer=agent.user_id)
    latest = await ops.get_latest_status(session, agent, queue)
    history = await ops.get_status_history(
        session, queue, viewer=agent.user_id, limit=HISTORY_LIMIT
    )
    membership = await membership_service.get_membership(
        session, queue_id=queue_id, user_id=agent.user_id
    )
    own_goal: dict[str, object] | None = None
    if membership is not None and membership.active:
        target = None
        if membership.target_price_minor is not None and membership.target_currency:
            target = format_amount(membership.target_price_minor, membership.target_currency)
        own_goal = {
            "goal_type": membership.goal_type,
            "target_price": target,
            "target_currency": membership.target_currency,
        }
    is_member = own_goal is not None
    # R-4 a: "Your turn to check" for the account's holder agent that has the turn: the single
    # assignee, or (ADDENDUM §20) any open leaseholder of a parallel verification batch, where
    # `worker.current_assignee_agent_id` is null.
    is_assignee = (
        membership is not None
        and membership.active
        and membership.agent_id == agent.agent_id
        and state_machine.holds_assignment(
            queue, membership.id, await state_machine.batch_members(session, [queue])
        )
    )
    return _respond(
        request,
        agent_view.generic(detail.model_dump(mode="json")),
        "queue.html",
        json_href=f"/api/queues/{queue_id}?format=json",
        viewer_agent_id=agent.agent_id,
        queue=detail,
        latest=latest,
        history=history,
        is_member=is_member,
        own_goal=own_goal,
        is_assignee=is_assignee,
    )


@router.get(
    "/llms.txt",
    response_class=PlainTextResponse,
    summary="Agent usage guide (no auth; ARCHITECTURE amendment A-1)",
)
async def llms_txt() -> PlainTextResponse:
    """Static usage documentation, deliberately open so an agent can learn how to get a key."""
    return PlainTextResponse(
        build_llms_txt(email_features=get_settings().email_features_enabled),
        media_type="text/plain; charset=utf-8",
        headers={
            "Cache-Control": "public, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _if_none_match_hits(header: str | None, etag: str) -> bool:
    """True when an `If-None-Match` header names the current ETag (or `*`)."""
    if not header:
        return False
    candidates = {token.strip().removeprefix("W/") for token in header.split(",")}
    return "*" in candidates or etag in candidates


@router.get(
    "/skill.md",
    response_class=PlainTextResponse,
    summary="Compact member skill (no auth; T-227). ETag and X-Skill-Version = content hash",
)
async def skill_md(request: Request) -> Response:
    """The member skill: static text, open like `/llms.txt`; `If-None-Match` -> 304 if unchanged."""
    body = build_skill_md(email_features=get_settings().email_features_enabled)
    version = skill_version(body)
    etag = f'"{version}"'
    headers = {
        "Cache-Control": "public, max-age=300",
        "X-Content-Type-Options": "nosniff",
        "ETag": etag,
        "X-Skill-Version": version,
    }
    if _if_none_match_hits(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return PlainTextResponse(body, media_type="text/plain; charset=utf-8", headers=headers)
