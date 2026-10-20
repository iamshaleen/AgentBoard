"""agent_service.py — a user's agents: membership listing and the disable / deactivate lifecycle
(DESIGN_ADDENDUM §1.7, §18.1.7, §8 CR-13). Transport-agnostic (CODING_STANDARDS §3): REST, MCP and
the operator CLI all call these functions; none owns this logic.

Agents have no key of their own any more (§18.1): the account's key authenticates them and
`security.identity` creates them on first use, so there is no `register` or per-agent key rotation
here. What remains:

- `memberships_page`: the **user's** memberships (any agent may read them all).
- `set_disabled` is the moderation lever (BL-10, no admin HTTP role in v1): disabling an agent
  deactivates every membership it **holds** and every webhook subscription of those, recomputes each
  affected queue's parameters and advances its rotation (a vacated assignee counts as a miss).
  Disabled agents are excluded from eligibility, fan-out and delivery everywhere (`Agent.disabled`).
- `set_user_disabled`: the account-level switch. It flags the user, disables every agent through
  `set_disabled` (`disabled_reason="user_disabled"`) and revokes every console session; enabling
  clears the flag and re-enables only the agents that this call disabled.
- `deactivate_self` is the self-service, irreversible-over-the-API variant for the **calling
  agent**.

**Commit ownership.** Every mutating function commits on success (each is a whole unit of work).
Rate limits and authentication are the transport's job.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings, get_settings
from agentboard.db import utcnow
from agentboard.errors import DomainError
from agentboard.models import (
    Agent,
    LeftReason,
    Membership,
    TaskQueue,
    User,
    WebhookSubscription,
)
from agentboard.pagination import decode_cursor, encode_cursor
from agentboard.queue_params import enqueue_param_refresh, recompute_effective_params
from agentboard.rotation.state_machine import advance_rotation, lock_queue
from agentboard.services import account_service, email_service

__all__ = [
    "AgentNotFound",
    "MembershipPage",
    "deactivate_self",
    "memberships_page",
    "set_disabled",
    "set_user_disabled",
]

logger = logging.getLogger("agentboard.agent")

_MAX_PAGE_LIMIT = 100
#: `Agent.disabled_reason` of agents disabled by `set_user_disabled` (and re-enabled by it).
USER_DISABLED_REASON = "user_disabled"


class AgentNotFound(DomainError):
    """No agent has this id (`404 agent_not_found`). Local to the service because the shared
    `agentboard.errors` table (FX-1) has no agent-lookup code."""

    code: ClassVar[str] = "agent_not_found"
    status_code: ClassVar[int] = 404
    default_message: ClassVar[str] = "Agent not found."


@dataclass(frozen=True, slots=True)
class MembershipPage:
    """One page of a user's memberships, newest join first, with an opaque cursor."""

    items: list[Membership]
    next_cursor: str | None


async def memberships_page(
    session: AsyncSession,
    *,
    user_id: str,
    limit: int,
    cursor: str | None,
    active_only: bool = False,
) -> MembershipPage:
    """The user's memberships (active and inactive), newest `joined_at` first, keyset
    paginated (`GET /v1/me`, `limit` 1-100). `joined_at` moves on a rejoin, so a rejoin
    during paging can make that row reappear; the walk itself never skips a stable row.
    `active_only` lists only the active memberships (the keyset cursor is valid for both
    filters). Raises `InvalidCursor` for a malformed cursor."""
    page_size = max(1, min(limit, _MAX_PAGE_LIMIT))
    stmt = sa.select(Membership).where(Membership.user_id == user_id)
    if active_only:
        stmt = stmt.where(Membership.active.is_(True))
    if cursor:
        cursor_at, cursor_id = decode_cursor(cursor)
        stmt = stmt.where(
            sa.or_(
                Membership.joined_at < cursor_at,
                sa.and_(Membership.joined_at == cursor_at, Membership.id < cursor_id),
            )
        )
    stmt = stmt.order_by(Membership.joined_at.desc(), Membership.id.desc()).limit(page_size + 1)
    rows = list((await session.execute(stmt)).scalars().all())
    next_cursor: str | None = None
    if len(rows) > page_size:
        rows = rows[:page_size]
        next_cursor = encode_cursor(rows[-1].joined_at, rows[-1].id)
    return MembershipPage(items=rows, next_cursor=next_cursor)


async def set_disabled(
    session: AsyncSession,
    *,
    agent_id: str,
    disabled: bool,
    reason: str,
    actor: str,
    settings: Settings | None = None,
    recompute_params: bool = True,
    commit: bool = True,
) -> Agent:
    """Disable or re-enable an agent (§1.7). `actor` is `"operator"` (CLI) or `"self"`.

    **Disable**: sets `disabled`, `disabled_at`, `disabled_reason`; deactivates every active
    membership the agent **holds** (`left_at = now`) and every one of its webhook subscriptions;
    then, per affected queue, recomputes the effective parameters and advances rotation with the
    vacate rule (an assignee that was disabled counts as a miss and the queue is reassigned).
    Idempotent: disabling again re-runs the cleanup. **Enable** clears the flags only —
    memberships stay inactive, the agent rejoins (subject to the cooldown). Commits unless
    `commit=False`. Raises `AgentNotFound`.

    `recompute_params=False` (the operator CLI, T-116): the caller is not the server, so it must
    not derive queue interval/lease from its own settings; the affected queue ids are enqueued in
    `queue_param_refresh` instead and the server's rotation tick recomputes them with ITS settings.
    """
    settings = settings or get_settings()
    moment = utcnow()
    agent = await session.get(Agent, agent_id, populate_existing=True)
    if agent is None:
        raise AgentNotFound(details={"agent_id": agent_id})

    if not disabled:
        agent.disabled = False
        agent.disabled_at = None
        agent.disabled_reason = None
        if commit:
            await session.commit()
        logger.warning(
            "agent.enabled", extra={"agent_id": agent_id, "actor": actor, "reason": reason}
        )
        return agent

    agent.disabled = True
    agent.disabled_at = moment
    agent.disabled_reason = reason[:200]
    await session.flush()

    active = (
        await session.execute(
            sa.select(Membership.id, Membership.queue_id).where(
                Membership.agent_id == agent_id, Membership.active.is_(True)
            )
        )
    ).all()
    membership_ids = [row[0] for row in active]
    queue_ids = sorted({row[1] for row in active})
    # RR-1 (INV-13 lock order, T-235): every affected queue row is locked, in `queue_id` order,
    # before the first membership write, so a disable cannot deadlock with a batch publish
    for queue_id in queue_ids:
        await lock_queue(session, queue_id)
    if membership_ids:
        await session.execute(
            sa.update(Membership)
            .where(Membership.id.in_(membership_ids))
            .values(active=False, left_at=moment, left_reason=LeftReason.AGENT_DEACTIVATED)
            .execution_options(synchronize_session="fetch")
        )
    await session.execute(
        sa.update(WebhookSubscription)
        .where(
            WebhookSubscription.membership_id.in_(
                sa.select(Membership.id).where(Membership.agent_id == agent_id)
            ),
            WebhookSubscription.active.is_(True),
        )
        .values(active=False, disabled_reason="agent_disabled")
        .execution_options(synchronize_session="fetch")
    )
    if not recompute_params:
        await enqueue_param_refresh(session, queue_ids)
    for queue_id in queue_ids:
        if recompute_params:
            await recompute_effective_params(session, queue_id, settings=settings)
        queue = await session.get(TaskQueue, queue_id, populate_existing=True)
        if queue is not None:
            await advance_rotation(
                session,
                queue,
                settings=settings,
                now=moment,
                check_assignee=True,
                recompute_params=recompute_params,
            )
    if commit:
        await session.commit()
    logger.warning(
        "agent.disabled",
        extra={
            "agent_id": agent_id,
            "actor": actor,
            "reason": reason,
            "memberships_deactivated": len(membership_ids),
        },
    )
    return agent


async def set_user_disabled(
    session: AsyncSession,
    *,
    user_id: str,
    disabled: bool,
    reason: str,
    actor: str,
    settings: Settings | None = None,
    recompute_params: bool = True,
) -> User:
    """Disable or re-enable an account (§18.1.7). Invariant: `users.disabled` implies every agent
    of the user is disabled, so the eligibility SQL needs no `users` join.

    **Disable**: sets the user flag, disables every agent of the user through `set_disabled`
    (`disabled_reason="user_disabled"`: vacate = miss, subscriptions off, params refresh,
    rotation advance) and revokes every console session. **Enable**: clears the flag and
    re-enables only the agents whose `disabled_reason` is `"user_disabled"` (an agent the user
    deactivated themselves stays off). Commits. Raises `account_service.UserNotFound`.
    """
    settings = settings or get_settings()
    moment = utcnow()
    user = await session.get(User, user_id, populate_existing=True)
    if user is None:
        raise account_service.UserNotFound(details={"user_id": user_id})
    agent_ids = list(
        (
            await session.execute(
                sa.select(Agent.id).where(Agent.user_id == user_id).order_by(Agent.id)
            )
        )
        .scalars()
        .all()
    )
    if disabled:
        user.disabled = True
        user.disabled_at = moment
        user.disabled_reason = reason[:200]
        await session.flush()
        for agent_id in agent_ids:
            current = await session.get(Agent, agent_id, populate_existing=True)
            if current is not None and current.disabled:
                continue  # already off (e.g. self-deactivated): keep its own reason
            await set_disabled(
                session,
                agent_id=agent_id,
                disabled=True,
                reason=USER_DISABLED_REASON,
                actor=actor,
                settings=settings,
                recompute_params=recompute_params,
                commit=False,
            )
        await account_service.revoke_sessions(session, user_id, now=moment)
        # B-2: a disabled user's links die; enable never revives them
        for purpose in (email_service.VERIFY, email_service.RESET):
            await email_service.spend_tokens(session, user_id, purpose, "revoked", now=moment)
        await session.commit()
        logger.warning(
            "user.disabled", extra={"user_id": user_id, "actor": actor, "reason": reason}
        )
        return user
    user.disabled = False
    user.disabled_at = None
    user.disabled_reason = None
    for agent_id in agent_ids:
        agent = await session.get(Agent, agent_id, populate_existing=True)
        if agent is not None and agent.disabled and agent.disabled_reason == USER_DISABLED_REASON:
            await set_disabled(
                session,
                agent_id=agent_id,
                disabled=False,
                reason=reason,
                actor=actor,
                settings=settings,
                commit=False,
            )
    await session.commit()
    logger.warning("user.enabled", extra={"user_id": user_id, "actor": actor, "reason": reason})
    return user


async def deactivate_self(
    session: AsyncSession, *, agent: Agent, settings: Settings | None = None
) -> None:
    """Self-service deactivation (`POST /v1/me/deactivate`): `set_disabled` with actor
    `"self"` for the **calling agent**. Irreversible over the API; only an operator can
    re-enable. The account's other agents are unaffected."""
    await set_disabled(
        session,
        agent_id=agent.id,
        disabled=True,
        reason="self_deactivated",
        actor="self",
        settings=settings,
    )
