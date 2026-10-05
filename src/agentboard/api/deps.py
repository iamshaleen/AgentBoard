"""FastAPI dependency aliases shared by the REST routers.

Each rate-limited principal alias is built **once at import time** so every route (and every
queue-loading dependency) that names it shares one dependency callable — FastAPI then
caches it per request and a single request consumes exactly one token, not one per use.

Dependency order inside a route is the parameter order, so routes list the queue
dependency *before* `Member`: an unknown queue is `404 queue_not_found`, a known queue
the caller is not in is `403 not_a_member`, and an unauthenticated caller always gets
`401` first (every alias authenticates through `security.auth`). Aliases for **mutations**
(`CreateAgent`, `MembershipAgent`, `PublishAgent`, `FlagAgent`) accept an API key only; `ReadAgent`
accepts an API key or a console session (§18.1.3).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.api import operations as ops
from agentboard.config import get_settings
from agentboard.db import get_session
from agentboard.mail import MailDispatcher, get_mailer
from agentboard.models import Membership, TaskQueue
from agentboard.schemas.errors import ErrorEnvelope
from agentboard.security.auth import (
    Principal,
    require_agent,
    require_member,
    require_member_read,
    require_principal,
    require_session,
)
from agentboard.security.rate_limit import require_html_read, require_rate_limit

Session = Annotated[AsyncSession, Depends(get_session)]


def _get_mail(request: Request) -> MailDispatcher:
    """The app's mail dispatcher (built in `wiring.configure_app`, so it exists without a
    lifespan)."""
    dispatcher: MailDispatcher | None = getattr(request.app.state, "mail", None)
    if dispatcher is None:  # an app assembled without `wiring.configure_app` (embedders, tests)
        settings = get_settings()
        dispatcher = MailDispatcher(get_mailer(settings), settings)
        request.app.state.mail = dispatcher
    return dispatcher


Mail = Annotated[MailDispatcher, Depends(_get_mail)]

ReadAgent = Annotated[Principal, Depends(require_rate_limit("general_read"))]
CreateAgent = Annotated[Principal, Depends(require_rate_limit("create_queue"))]
MembershipAgent = Annotated[Principal, Depends(require_rate_limit("membership"))]
PublishAgent = Annotated[Principal, Depends(require_rate_limit("publish"))]
FlagAgent = Annotated[Principal, Depends(require_rate_limit("flag"))]
#: The two back-outs an unverified account may still do (leave, webhook remove; §18.10.9, S-2).
#: Deactivate stays on `MembershipAgent` (gated, R-1).
BackoutAgent = Annotated[Principal, Depends(require_rate_limit("membership", unverified_ok=True))]

#: Authentication only (no bucket): the account routes meter themselves (`security.rate_limit`).
AnyPrincipal = Annotated[Principal, Depends(require_principal)]
KeyPrincipal = Annotated[Principal, Depends(require_agent)]
SessionPrincipal = Annotated[Principal, Depends(require_session)]
#: The HTML pages: API key only (a console session is a plain 401), read-rate-limited.
HtmlReadAgent = Annotated[Principal, Depends(require_html_read)]

#: The path parameter MUST be named `queue_id` (WP-B `require_member` matches by name).
#: `Member` is for mutations (holder rule, key only); `MemberRead` for reads (key or session).
Member = Annotated[Membership, Depends(require_member)]
MemberRead = Annotated[Membership, Depends(require_member_read)]


async def _read_queue(queue_id: str, _agent: ReadAgent, session: Session) -> TaskQueue:
    return await ops.load_queue(session, queue_id)


async def _membership_queue(queue_id: str, _agent: MembershipAgent, session: Session) -> TaskQueue:
    return await ops.load_queue(session, queue_id)


async def _backout_queue(queue_id: str, _agent: BackoutAgent, session: Session) -> TaskQueue:
    return await ops.load_queue(session, queue_id)


async def _publish_queue(queue_id: str, _agent: PublishAgent, session: Session) -> TaskQueue:
    return await ops.load_queue(session, queue_id)


async def _html_read_queue(queue_id: str, _agent: HtmlReadAgent, session: Session) -> TaskQueue:
    return await ops.load_queue(session, queue_id)


ReadQueue = Annotated[TaskQueue, Depends(_read_queue)]
HtmlReadQueue = Annotated[TaskQueue, Depends(_html_read_queue)]
MembershipQueue = Annotated[TaskQueue, Depends(_membership_queue)]
BackoutQueue = Annotated[TaskQueue, Depends(_backout_queue)]
PublishQueue = Annotated[TaskQueue, Depends(_publish_queue)]

#: OpenAPI documentation of the §12.3 envelope on every documented failure status.
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorEnvelope, "description": description}
    for status, description in {
        401: "Missing or invalid API key or session token",
        403: "Not an active member of the queue",
        404: "Queue or status update not found",
        409: (
            "Conflict (not_your_turn, lease_expired, rejoin_cooldown, "
            "membership_held_by_other_agent, ...)"
        ),
        422: "Validation or sanity-check failure",
        429: "Rate limited",
    }.items()
}
