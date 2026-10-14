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

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api import operations as ops
from agentboard.api.deps import ERROR_RESPONSES, KeyPrincipal, MembershipAgent, ReadAgent, Session
from agentboard.api.schemas import DeactivateBody, MeResponse, OkOut
from agentboard.api.watch_schemas import WaitOut
from agentboard.db import get_sessionmaker
from agentboard.errors import RegistrationMoved, UseAccountPage
from agentboard.services import watch_service

router = APIRouter(tags=["agents"], responses=ERROR_RESPONSES)


def _watch_sessionmaker(request: Request) -> async_sessionmaker[AsyncSession]:
    """The session factory the long-poll opens its per-snapshot sessions from: the same one
    `get_session` uses (`app.state.sessionmaker` when an embedder or a test set it)."""
    override: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "sessionmaker", None
    )
    return override if override is not None else get_sessionmaker()


WatchSessions = Annotated[async_sessionmaker[AsyncSession], Depends(_watch_sessionmaker)]


@router.post(
    "/v1/agents/register",
    status_code=410,
    response_model=None,
    summary="Removed: agents no longer self-register (always 410 registration_moved)",
    description=(
        "Open (no key) but always answers `410 registration_moved`. A person signs up at `/` "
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


@router.get(
    "/v1/me/wait",
    response_model=WaitOut,
    summary="Long-poll: wait until your turn, a goal-met exit or a leave (state without `since`)",
    description=(
        "Without `since`: returns at once with `event: state` (one entry per membership: "
        "`active`, `goal_status`, `goal_reached`, `is_my_turn`, `turn_kind`, `lease_expires_at`, "
        "`left_reason`) and a `since` cursor. With `since`: returns at once if something needs "
        "you (`your_turn`, `goal_met` with the corroborated status inline, `left`, and "
        "`goal_changed` with `events=all`), otherwise waits up to `timeout_seconds` (default 50, "
        "max 300) and returns `event: timeout`. Pass the returned `since` back unchanged. "
        "`queue_id` limits the result to one queue. Holds no database connection while it waits. "
        "More than 20 concurrent waits per account answer `429 rate_limited`."
    ),
)
async def wait_for_change(
    principal: ReadAgent,
    session: Session,
    sessions: WatchSessions,
    queue_id: Annotated[str | None, Query(max_length=64)] = None,
    timeout_seconds: Annotated[int, Query()] = 50,
    since: Annotated[str | None, Query()] = None,
    events: Annotated[str, Query(max_length=100)] = watch_service.DEFAULT_EVENTS,
) -> WaitOut:
    # Authentication used this request's session; end its read transaction now so the connection
    # goes back to the pool before the wait (a transaction would also hold the SQLite write lock).
    await session.rollback()
    return await watch_service.wait_for_change(
        sessions,
        principal,
        queue_id=queue_id,
        timeout_seconds=timeout_seconds,
        since=since,
        events=events,
    )
