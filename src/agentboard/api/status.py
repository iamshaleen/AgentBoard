"""REST routes for status updates and flags (ARCHITECTURE §12.1, DESIGN_ADDENDUM §3, §13).

Publishing is assignee-only (R12): a non-assignee gets `409 not_your_turn`, an assignee past
its lease `409 lease_expired`, and nothing is written in either case. An optional
`Idempotency-Key` header makes a retry safe: `201` the first time, `200` with
`replayed: true` for the same key + payload. Reads require auth like everything else (R1);
`goal_reached` / `goal_status` are evaluated per caller (§3.6).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status

from agentboard.api import operations as ops
from agentboard.api.deps import (
    ERROR_RESPONSES,
    FlagAgent,
    Member,
    PublishQueue,
    ReadAgent,
    ReadQueue,
    Session,
)
from agentboard.api.schemas import (
    FlagBody,
    FlagOut,
    HistoryOut,
    LatestStatusOut,
    PublishOut,
    StatusPublishBody,
)

router = APIRouter(tags=["status"], responses=ERROR_RESPONSES)


@router.get(
    "/v1/queues/{queue_id}/status/latest",
    response_model=LatestStatusOut,
    summary="Latest status plus goal_reached / goal_status for the caller (FR-9)",
)
async def get_latest_status(
    queue: ReadQueue, principal: ReadAgent, session: Session
) -> LatestStatusOut:
    return await ops.get_latest_status(session, principal, queue)


@router.get(
    "/v1/queues/{queue_id}/status",
    response_model=HistoryOut,
    summary="Paginated status history, newest first (FR-9)",
)
async def get_status_history(
    queue: ReadQueue,
    principal: ReadAgent,
    session: Session,
    limit: Annotated[int, Query()] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> HistoryOut:
    return await ops.get_status_history(
        session, queue, viewer=principal.user_id, limit=limit, cursor=cursor
    )


@router.post(
    "/v1/queues/{queue_id}/status",
    response_model=PublishOut,
    status_code=status.HTTP_201_CREATED,
    summary="Publish a scheduled result (assignee only, FR-8)",
    responses={200: {"model": PublishOut, "description": "Idempotent replay (replayed = true)"}},
)
async def publish_status(
    body: StatusPublishBody,
    response: Response,
    queue: PublishQueue,
    member: Member,
    session: Session,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> PublishOut:
    result = await ops.publish_status(session, queue, member, body, idempotency_key=idempotency_key)
    if result.replayed:
        response.status_code = status.HTTP_200_OK
    return result


@router.post(
    "/v1/status/{status_id}/flag",
    response_model=FlagOut,
    status_code=status.HTTP_201_CREATED,
    summary="Flag a status update as wrong (members only)",
)
async def flag_status(
    status_id: str, body: FlagBody, principal: FlagAgent, session: Session
) -> FlagOut:
    return await ops.flag_status(session, principal, status_id, body)
