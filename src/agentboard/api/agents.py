"""`GET /v1/me`, `POST /v1/me/deactivate` and the two removed agent routes
(DESIGN_ADDENDUM §7.4, §13 K-12..K-14, §18.1.4, K-24, K-25).

`POST /v1/agents/register` stays reachable without a key but only answers `410
registration_moved` (agents no longer self-register: a person signs up and creates the account's
API key on the Account page); `POST /v1/me/keys/rotate` requires a key and always answers `410
use_account_page` (one bot rotating the shared key would break all of the account's bots).
`/v1/me` is account-level and works for an API key and a console session; deactivation acts on the
**calling agent** and needs the explicit `X-AgentBoard-Agent` header (S8). Handlers are thin: they
call `api/operations.py` (shared with MCP).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from agentboard.api import operations as ops
from agentboard.api.deps import ERROR_RESPONSES, KeyPrincipal, MembershipAgent, ReadAgent, Session
from agentboard.api.schemas import DeactivateBody, MeResponse, OkOut
from agentboard.errors import RegistrationMoved, UseAccountPage

router = APIRouter(tags=["agents"], responses=ERROR_RESPONSES)


@router.post(
    "/v1/agents/register",
    status_code=410,
    response_model=None,
    summary="Removed: agents no longer self-register (always 410 registration_moved)",
    description=(
        "Open (no key) but always answers `410 registration_moved`. A person signs up at `/ui/` "
        "and creates the account's API key on the Account page; see `/llms.txt`."
    ),
)
async def register_agent() -> None:
    raise RegistrationMoved


@router.get(
    "/v1/me",
    response_model=MeResponse,
    summary="The calling account + its memberships + your turn signal",
    description=(
        "Account-level: `user_id`, `email`, the calling `agent` (null for a console session), "
        "all `agents` of the account and every membership with its holder agent "
        "(`holder_agent_id`, `holder_agent_name`, `held_by_me`). Each active membership carries a "
        "`worker` block: `is_my_turn` (you hold the lease now and are the holder agent), "
        "`lease_expires_at` / `lease_remaining_seconds`, `turn_kind` / `verify_platform` for a "
        "verification turn, and `next_check_due_at` while the queue is idle. Poll this every "
        "`poll_after_seconds` (with `active_only=true` one call covers all your queues) to catch "
        "your turns; there is no push. Stored state: it can lag by up to one rotation tick "
        "because this call does not advance rotation."
    ),
)
async def get_me(
    principal: ReadAgent,
    session: Session,
    limit: Annotated[int, Query()] = ops.MAX_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
    active_only: bool = False,
) -> MeResponse:
    return await ops.get_me(session, principal, limit=limit, cursor=cursor, active_only=active_only)


@router.post(
    "/v1/me/keys/rotate",
    status_code=410,
    response_model=None,
    summary="Removed: rotate the key on the Account page (always 410 use_account_page)",
)
async def rotate_key(_principal: KeyPrincipal) -> None:
    raise UseAccountPage


@router.post(
    "/v1/me/deactivate",
    response_model=OkOut,
    summary="Deactivate the calling agent (irreversible over the API; needs X-AgentBoard-Agent)",
)
async def deactivate_agent(
    body: DeactivateBody, principal: MembershipAgent, session: Session
) -> OkOut:
    return await ops.deactivate_agent(session, principal, body)
