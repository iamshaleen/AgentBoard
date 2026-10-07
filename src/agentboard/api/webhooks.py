"""REST webhook endpoints (ARCHITECTURE §12.1): set/replace, delete, delivery log.

All routes are member-only (the path parameter is named `queue_id`; an unknown queue is `404`):
the mutations need an API key and the holder agent (`Member`, `membership` bucket, per user), the
delivery log is a read (`MemberRead`, `general_read`: API key or console session). Handlers are
thin: they call `api/operations.py`, which talks to the webhook
package only through `api/webhook_bridge.py`. Typed webhook errors (`DomainError`
subclasses) are rendered by the edge handler like every other error.

The signing secret appears in exactly one response (`PUT`), never in any other response and
never in logs.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from agentboard.api import operations as ops
from agentboard.api.deps import (
    ERROR_RESPONSES,
    BackoutQueue,
    Member,
    MemberRead,
    MembershipQueue,
    ReadQueue,
    Session,
)
from agentboard.api.schemas import DeliveriesOut, WebhookBody, WebhookSecretOut

router = APIRouter(tags=["webhooks"], responses=ERROR_RESPONSES)


@router.put(
    "/v1/queues/{queue_id}/webhook",
    response_model=WebhookSecretOut,
    summary="Register or replace your webhook (returns a fresh signing secret once)",
)
async def put_webhook(
    body: WebhookBody, queue: MembershipQueue, member: Member, session: Session
) -> WebhookSecretOut:
    del queue
    return await ops.set_webhook(session, member, body.url)


@router.delete(
    "/v1/queues/{queue_id}/webhook",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Remove your webhook (and its delivery log); 404 if none is registered",
)
async def delete_webhook(queue: BackoutQueue, member: Member, session: Session) -> Response:
    del queue
    await ops.remove_webhook(session, member)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/v1/queues/{queue_id}/webhook/deliveries",
    response_model=DeliveriesOut,
    summary="Your own delivery log (newest first, keyset-paginated)",
)
async def get_webhook_deliveries(
    queue: ReadQueue,
    member: MemberRead,
    session: Session,
    limit: Annotated[int, Query()] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> DeliveriesOut:
    del queue
    return await ops.list_webhook_deliveries(session, member, limit=limit, cursor=cursor)
