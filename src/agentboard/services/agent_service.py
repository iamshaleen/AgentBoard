"""agent_service.py — agent registration, key lifecycle, membership listing and the
disable / deactivate lifecycle (DESIGN_ADDENDUM §1.7, §7.4, §8 CR-13). Transport-agnostic
(CODING_STANDARDS §3): REST and MCP both call these functions; neither owns this logic.

- `register` / `rotate_key` generate a key, store only its hash and return the plaintext
  **once**. They retry only on a genuine `key_prefix` collision (48 bits of random entropy);
  any other `IntegrityError` propagates (SEC-14: it used to be retried five times and surfaced
  as an opaque 500).
- `set_disabled` is the moderation lever (BL-10, no admin HTTP role in v1): disabling an agent
  deactivates every one of its memberships and webhook subscriptions, recomputes each affected
  queue's parameters and advances its rotation (a vacated assignee counts as a miss). Disabled
  agents are excluded from eligibility, fan-out and delivery everywhere (`Agent.disabled`).
- `deactivate_self` is the self-service, irreversible-over-the-API variant.

**Commit ownership.** Every mutating function commits on success (each is a whole unit of work).
Rate limits and authentication are the transport's job.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings, get_settings
from agentboard.db import utcnow
from agentboard.errors import DomainError
from agentboard.models import Agent, Membership, TaskQueue, WebhookSubscription
from agentboard.pagination import decode_cursor, encode_cursor
from agentboard.queue_params import enqueue_param_refresh, recompute_effective_params
from agentboard.rotation.state_machine import advance_rotation
from agentboard.schemas.text import validate_contact, validate_display_name
from agentboard.security.api_keys import generate_api_key

__all__ = [
    "AgentNotFound",
    "MembershipPage",
    "deactivate_self",
    "memberships_page",
    "register",
    "rotate_key",
    "set_disabled",
]

logger = logging.getLogger("agentboard.agent")

#: Bounded retry for the astronomically unlikely `key_prefix` collision.
_MAX_KEY_ATTEMPTS = 5
_MAX_PAGE_LIMIT = 100


class AgentNotFound(DomainError):
    """No agent has this id (`404 agent_not_found`). Local to the service because the shared
    `agentboard.errors` table (FX-1) has no agent-lookup code."""

    code: ClassVar[str] = "agent_not_found"
    status_code: ClassVar[int] = 404
    default_message: ClassVar[str] = "Agent not found."


@dataclass(frozen=True, slots=True)
class MembershipPage:
    """One page of an agent's memberships, newest join first, with an opaque cursor."""

    items: list[Membership]
    next_cursor: str | None


async def _prefix_taken(session: AsyncSession, key_prefix: str) -> bool:
    found = await session.execute(sa.select(Agent.id).where(Agent.key_prefix == key_prefix))
    return found.scalar_one_or_none() is not None


async def register(
    session: AsyncSession,
    *,
    display_name: str,
    contact: str | None,
    settings: Settings | None = None,
) -> tuple[Agent, str]:
    """Register a new agent (`POST /v1/agents/register`, the only unauthenticated write) and
    return `(agent, api_key)`; the plaintext key is shown exactly once and never stored.

    Text fields go through the input policy (`InvalidText` / `ReservedName`, 422). Retries with
    a fresh key only when the `IntegrityError` is a real `key_prefix` collision; anything else
    (a DB CHECK, say) propagates unchanged. Commits.
    """
    settings = settings or get_settings()
    name = validate_display_name(display_name, reserved_prefixes=settings.reserved_name_prefixes)
    clean_contact = None if contact is None else validate_contact(contact)
    last_error: IntegrityError | None = None
    for _ in range(_MAX_KEY_ATTEMPTS):
        generated = generate_api_key(pepper=settings.api_key_pepper)
        agent = Agent(
            display_name=name,
            contact=clean_contact,
            key_prefix=generated.key_prefix,
            key_hash=generated.key_hash,
        )
        session.add(agent)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            if not await _prefix_taken(session, generated.key_prefix):
                raise  # not a prefix collision: retrying cannot help
            last_error = exc
            continue
        await session.refresh(agent)
        logger.info("agent.registered", extra={"agent_id": agent.id})
        return agent, generated.full_key
    msg = "could not allocate a unique API key prefix"
    raise RuntimeError(msg) from last_error


async def memberships_page(
    session: AsyncSession,
    *,
    agent: Agent,
    limit: int,
    cursor: str | None,
    active_only: bool = False,
) -> MembershipPage:
    """The agent's memberships (active and inactive), newest `joined_at` first, keyset
    paginated (`GET /v1/me`, `limit` 1-100). `joined_at` moves on a rejoin, so a rejoin
    during paging can make that row reappear; the walk itself never skips a stable row.
    `active_only` lists only the active memberships (the keyset cursor is valid for both
    filters). Raises `InvalidCursor` for a malformed cursor."""
    page_size = max(1, min(limit, _MAX_PAGE_LIMIT))
    stmt = sa.select(Membership).where(Membership.agent_id == agent.id)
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


async def rotate_key(
    session: AsyncSession, *, agent: Agent, settings: Settings | None = None
) -> tuple[Agent, str]:
    """Replace the agent's API key (`POST /v1/me/keys/rotate`): a new `key_prefix` and
    `key_hash` are stored and `key_rotated_at` set, so the **old key stops working
    immediately** (no grace window). Returns `(agent, new_api_key)` — the plaintext is shown
    once. Commits."""
    settings = settings or get_settings()
    agent_id = agent.id
    for _ in range(_MAX_KEY_ATTEMPTS):
        generated = generate_api_key(pepper=settings.api_key_pepper)
        if await _prefix_taken(session, generated.key_prefix):
            continue
        agent.key_prefix = generated.key_prefix
        agent.key_hash = generated.key_hash
        agent.key_rotated_at = utcnow()
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            if not await _prefix_taken(session, generated.key_prefix):
                raise  # not a prefix collision: retrying cannot help
            continue  # lost a race for the same prefix; try another key
        logger.info("agent.key_rotated", extra={"agent_id": agent_id})
        return agent, generated.full_key
    msg = "could not allocate a unique API key prefix"
    raise RuntimeError(msg)


async def set_disabled(
    session: AsyncSession,
    *,
    agent_id: str,
    disabled: bool,
    reason: str,
    actor: str,
    settings: Settings | None = None,
    recompute_params: bool = True,
) -> Agent:
    """Disable or re-enable an agent (§1.7). `actor` is `"operator"` (CLI) or `"self"`.

    **Disable**: sets `disabled`, `disabled_at`, `disabled_reason`; deactivates every active
    membership (`left_at = now`) and every one of the agent's webhook subscriptions; then, per
    affected queue, recomputes the effective parameters and advances rotation with the vacate
    rule (an assignee that was disabled counts as a miss and the queue is reassigned).
    Idempotent: disabling again re-runs the cleanup. **Enable** clears the flags only —
    memberships stay inactive, the agent rejoins (subject to the cooldown). Commits.
    Raises `AgentNotFound`.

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
    if membership_ids:
        await session.execute(
            sa.update(Membership)
            .where(Membership.id.in_(membership_ids))
            .values(active=False, left_at=moment)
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


async def deactivate_self(
    session: AsyncSession, *, agent: Agent, settings: Settings | None = None
) -> None:
    """Self-service deactivation (`POST /v1/me/deactivate`): `set_disabled` with actor
    `"self"`. Irreversible over the API; only an operator can re-enable."""
    await set_disabled(
        session,
        agent_id=agent.id,
        disabled=True,
        reason="self_deactivated",
        actor="self",
        settings=settings,
    )
