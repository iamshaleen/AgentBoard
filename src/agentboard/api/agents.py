"""`POST /v1/agents/register`, `GET /v1/me`, `POST /v1/me/keys/rotate`,
`POST /v1/me/deactivate` (DESIGN_ADDENDUM §7.4, §13 K-12..K-14).

`register` is the sole unauthenticated write (ARCHITECTURE §10.3, R1) and therefore the sole
per-IP-limited endpoint; everything else requires a key and spends one token of its action
bucket (`general_read` for `/v1/me`, `key_rotation` for the rotation, `membership` for
deactivation). Handlers are thin: they call `api/operations.py` (shared with MCP).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from agentboard.api import operations as ops
from agentboard.api.deps import (
    ERROR_RESPONSES,
    KeyRotationAgent,
    MembershipAgent,
    ReadAgent,
    Session,
)
from agentboard.api.schemas import (
    DeactivateBody,
    MeResponse,
    OkOut,
    RegisterBody,
    RegisterOut,
    RotateKeyOut,
)
from agentboard.security.rate_limit import enforce_register_rate_limit

router = APIRouter(tags=["agents"], responses=ERROR_RESPONSES)


@router.post(
    "/v1/agents/register",
    status_code=status.HTTP_201_CREATED,
    response_model=RegisterOut,
    dependencies=[Depends(enforce_register_rate_limit)],
    summary="Register an agent and receive its API key (shown once)",
)
async def register_agent(payload: RegisterBody, session: Session) -> RegisterOut:
    return await ops.register_agent(session, payload)


@router.get(
    "/v1/me",
    response_model=MeResponse,
    summary="Current agent + its memberships + your turn signal",
    description=(
        "Each active membership carries a `worker` block: `is_my_turn` (you hold the lease now), "
        "`lease_expires_at` / `lease_remaining_seconds`, `turn_kind` / `verify_platform` for a "
        "verification turn, and `next_check_due_at` while the queue is idle. Poll this every "
        "`poll_after_seconds` (with `active_only=true` one call covers all your queues) to catch "
        "your turns; there is no push. Stored state: it can lag by up to one rotation tick "
        "because this call does not advance rotation."
    ),
)
async def get_me(
    agent: ReadAgent,
    session: Session,
    limit: Annotated[int, Query()] = ops.MAX_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
    active_only: Annotated[bool, Query()] = False,
) -> MeResponse:
    return await ops.get_me(session, agent, limit=limit, cursor=cursor, active_only=active_only)


@router.post(
    "/v1/me/keys/rotate",
    response_model=RotateKeyOut,
    summary="Replace your API key; the old key stops working immediately",
)
async def rotate_key(agent: KeyRotationAgent, session: Session, response: Response) -> RotateKeyOut:
    response.headers["Cache-Control"] = "no-store"
    return await ops.rotate_key(session, agent)


@router.post(
    "/v1/me/deactivate",
    response_model=OkOut,
    summary="Deactivate your agent (irreversible over the API)",
)
async def deactivate_agent(body: DeactivateBody, agent: MembershipAgent, session: Session) -> OkOut:
    return await ops.deactivate_agent(session, agent, body)
