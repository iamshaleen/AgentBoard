"""REST routes for queues, membership, goals and preferences (ARCHITECTURE §12.1,
DESIGN_ADDENDUM §13).

Every route requires `Authorization: Bearer` (R1) via the rate-limit aliases in
`api/deps.py`: reads accept an API key or a console session, every mutation an API key only
(§18.1.3), and membership mutations additionally require the holder agent (D-2). Handlers are
thin: they delegate to `api/operations.py`, which the MCP tools share. Webhook routes live in
`api/webhooks.py`; agent routes in `api/agents.py`.

Route order matters: `/v1/queues/search` is declared before `/v1/queues/{queue_id}`.
Pagination bounds, `task_type` allow-list and cursor decoding are checked in the shared
operations, not by FastAPI, so REST and MCP answer identically.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from agentboard.api import operations as ops
from agentboard.api.deps import (
    ERROR_RESPONSES,
    BackoutQueue,
    CreateAgent,
    Member,
    MembershipAgent,
    MembershipQueue,
    ReadAgent,
    ReadQueue,
    Session,
)
from agentboard.api.schemas import (
    CreateQueueBody,
    CreateQueueOut,
    GoalBody,
    IdentifiersBody,
    JoinBody,
    JoinOut,
    MembershipEnvelope,
    OkOut,
    PreferencesBody,
    PreferencesOut,
    QueueDetailOut,
    QueueListOut,
    SearchOut,
)
from agentboard.models import WorkerState

router = APIRouter(tags=["queues"], responses=ERROR_RESPONSES)


@router.get("/v1/queues", response_model=QueueListOut, summary="Browse queues (FR-1)")
async def browse_queues(
    _agent: ReadAgent,
    session: Session,
    task_type: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(description="Title substring")] = None,
    state: WorkerState | None = None,
    include_archived: bool = False,
    limit: Annotated[int, Query()] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> QueueListOut:
    return await ops.browse_queues(
        session,
        task_type=task_type,
        q=q,
        state=state,
        include_archived=include_archived,
        limit=limit,
        cursor=cursor,
    )


@router.get("/v1/queues/search", response_model=SearchOut, summary="Exact-match search (FR-2)")
async def search_queue(
    _agent: ReadAgent,
    session: Session,
    task_type: Annotated[str, Query()],
    gtin: Annotated[str | None, Query(max_length=32)] = None,
    upc: Annotated[str | None, Query(max_length=32)] = None,
    ean: Annotated[str | None, Query(max_length=32)] = None,
    isbn: Annotated[str | None, Query(max_length=32)] = None,
    brand: Annotated[str | None, Query(max_length=120)] = None,
    mpn: Annotated[str | None, Query(max_length=120)] = None,
    model: Annotated[str | None, Query(max_length=120)] = None,
) -> SearchOut:
    identifiers = IdentifiersBody(
        gtin=gtin, upc=upc, ean=ean, isbn=isbn, brand=brand, mpn=mpn, model=model
    )
    return await ops.search_queue(
        session, task_type=task_type, identifiers=identifiers.as_mapping()
    )


@router.post(
    "/v1/queues",
    response_model=CreateQueueOut,
    status_code=status.HTTP_201_CREATED,
    summary="Idempotent get-or-create; auto-joins the caller (FR-3/FR-4)",
    responses={200: {"model": CreateQueueOut, "description": "Queue already existed"}},
)
async def create_queue(
    body: CreateQueueBody, response: Response, principal: CreateAgent, session: Session
) -> CreateQueueOut:
    result = await ops.create_queue(session, principal, body)
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return result


@router.get("/v1/queues/{queue_id}", response_model=QueueDetailOut, summary="Queue detail")
async def get_queue(queue: ReadQueue, principal: ReadAgent, session: Session) -> QueueDetailOut:
    return await ops.get_queue(session, queue, viewer=principal.user_id)


@router.post(
    "/v1/queues/{queue_id}/join",
    response_model=JoinOut,
    status_code=status.HTTP_201_CREATED,
    summary="Join a queue (FR-5)",
    responses={200: {"model": JoinOut, "description": "Caller was already an active member"}},
)
async def join_queue(
    body: JoinBody,
    response: Response,
    queue: MembershipQueue,
    principal: MembershipAgent,
    session: Session,
) -> JoinOut:
    result = await ops.join_queue(session, principal, queue, body)
    if not result.joined:
        response.status_code = status.HTTP_200_OK
    return result


@router.post("/v1/queues/{queue_id}/leave", response_model=OkOut, summary="Leave a queue (FR-6)")
async def leave_queue(queue: BackoutQueue, member: Member, session: Session) -> OkOut:
    return await ops.leave_queue(session, queue, member)


@router.put(
    "/v1/queues/{queue_id}/goal",
    response_model=MembershipEnvelope,
    summary="Set the caller's goal on this queue",
)
async def set_goal(
    body: GoalBody, queue: MembershipQueue, member: Member, session: Session
) -> MembershipEnvelope:
    del queue  # resolved first so an unknown queue is 404 rather than 403
    return await ops.set_goal(session, member, body)


@router.put(
    "/v1/queues/{queue_id}/preferences",
    response_model=PreferencesOut,
    summary="Set your check-interval vote for this queue (null = no preference)",
)
async def set_preferences(
    body: PreferencesBody, queue: MembershipQueue, member: Member, session: Session
) -> PreferencesOut:
    del queue  # resolved first so an unknown queue is 404 rather than 403
    return await ops.set_preferences(session, member, body)
