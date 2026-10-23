"""Transport-neutral operations shared by the REST routers and the MCP tools
(DESIGN_ADDENDUM §13: "each MCP tool wraps the same service as its REST twin").

Each function takes an `AsyncSession` plus already-authenticated inputs (principal / queue /
membership), calls the domain services in `services/` and `rotation/`, and returns a pydantic
response model. Authentication, rate limiting and membership resolution are the caller's job
(REST: the dependencies in `api/deps.py`; MCP: the same `security` callables invoked
directly), so behaviour cannot drift between the two faces.

Errors are the typed `agentboard.errors.DomainError` family and propagate unchanged: REST's
edge handler and MCP's envelope renderer both map them **by type** (`api/errors.py`).

This module also owns the two rules that must be identical on both faces: `check_limit`
(every paginated list, 1..100) and the `task_type` allow-list on browse/search/create.
Publishing and disputing wake the webhook worker *after* the commit (`webhook_bridge.wake`);
there is no inline fan-out.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Final

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.api import webhook_bridge
from agentboard.api.errors import WebhookNotFound
from agentboard.api.schemas import (
    AccountAgentOut,
    AgentRefNamedOut,
    AgentRefOut,
    ConsensusAttemptOut,
    ConsensusOut,
    ConsensusRoundOut,
    ConsensusVoteOut,
    CreateQueueBody,
    CreateQueueOut,
    DeactivateBody,
    DeliveriesOut,
    DeliveryOut,
    EffectiveParamsOut,
    FlagBody,
    FlagOut,
    GoalBody,
    GoalOut,
    HistoryOut,
    JoinBody,
    JoinOut,
    LatestStatusOut,
    MembershipEnvelope,
    MembershipOut,
    MembershipSummary,
    MembershipWorkerOut,
    MeResponse,
    NextAssigneeOut,
    OkOut,
    PreferencesBody,
    PreferencesOut,
    PublisherOut,
    PublishOut,
    QueueDetailOut,
    QueueListOut,
    QueueOut,
    QueueSummaryOut,
    SearchOut,
    StatusOut,
    StatusPublishBody,
    WebhookErrorOut,
    WebhookSecretOut,
    WebhookSummaryOut,
    WorkerOut,
)
from agentboard.canonical import validate_task_type
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import (
    AgentHeaderRequired,
    DomainError,
    InvalidRequest,
    QueueNotFound,
    StatusNotFound,
)
from agentboard.models import (
    Agent,
    ConsensusState,
    ConsensusVote,
    LeftReason,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    User,
    Verification,
    WebhookDelivery,
    WebhookSubscription,
    WorkerState,
)
from agentboard.policy import PollInput
from agentboard.rotation import state_machine
from agentboard.rotation.state_machine import advance_rotation, predict_next
from agentboard.schemas.money import MoneyOut, format_amount
from agentboard.security.auth import Principal, resolve_membership
from agentboard.services import (
    agent_service,
    flag_service,
    membership_service,
    queue_service,
    status_service,
)

MAX_PAGE_LIMIT: Final = 100
MAX_TEXT_QUERY_LENGTH: Final = 200


# ------------------------------------------------------------------ shared rules
def check_limit(limit: int) -> int:
    """Pagination bound shared by every paginated list on both faces (CR-9)."""
    if not 1 <= limit <= MAX_PAGE_LIMIT:
        raise InvalidRequest(
            f"limit must be between 1 and {MAX_PAGE_LIMIT}.", details={"field": "limit"}
        )
    return limit


def queue_links(queue_id: str) -> dict[str, str]:
    return {
        "self": f"/v1/queues/{queue_id}",
        "json": f"/v1/queues/{queue_id}",
        "html": f"/api/queues/{queue_id}",
        "status_latest": f"/v1/queues/{queue_id}/status/latest",
    }


# ---------------------------------------------------------------- queue lookup / authz
async def load_queue(session: AsyncSession, queue_id: str, *, advance: bool = True) -> TaskQueue:
    """Fetch a queue (`404 queue_not_found` if absent) and, by default, lazily run
    `advance_rotation` so callers always observe current rotation state. Commits the advance.

    Concurrent requests race to advance the same due queue; the `rotation_version` guard makes
    the loser a no-op and the engine's `BEGIN IMMEDIATE` (see `agentboard.db`) makes SQLite
    queue writers on the busy timeout instead of refusing a read->write upgrade, so no retry
    is needed here (`TestConcurrentAdvance`).
    """
    queue = await session.get(TaskQueue, queue_id, populate_existing=True)
    if queue is None:
        raise QueueNotFound(details={"queue_id": queue_id})
    if not advance:
        return queue
    queue = await advance_rotation(session, queue)
    await session.commit()
    return queue


async def require_membership(
    session: AsyncSession, queue_id: str, principal: Principal, *, mutation: bool = True
) -> Membership:
    """MCP twin of REST's `require_member` / `require_member_read` dependencies: literally the
    same function, so the denial (`403 not_a_member`, `409 membership_held_by_other_agent`) and
    its `authz.denied` event are identical. `mutation=True` (the default: every MCP tool that
    needs a membership changes it) also enforces the holder rule (D-2)."""
    return await resolve_membership(session, queue_id, principal, mutation=mutation)


# ------------------------------------------------------------------ output builders
async def queues_out(session: AsyncSession, queues: Sequence[TaskQueue]) -> list[QueueOut]:
    """Batch-build `QueueOut`s: a fixed number of aggregate queries regardless of list length."""
    if not queues:
        return []
    ids = [queue.id for queue in queues]
    count_rows = (
        await session.execute(
            sa.select(Membership.queue_id, sa.func.count())
            .where(Membership.queue_id.in_(ids), Membership.active.is_(True))
            .group_by(Membership.queue_id)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in count_rows}

    assignee_ids = {q.current_assignee_id for q in queues if q.current_assignee_id}
    assignee_agents: dict[str, tuple[str, str]] = {}
    if assignee_ids:
        rows = (
            await session.execute(
                sa.select(Membership.id, Membership.agent_id, Agent.name)
                .join(Agent, Agent.id == Membership.agent_id)
                .where(Membership.id.in_(assignee_ids))
            )
        ).all()
        assignee_agents = {row[0]: (row[1], row[2]) for row in rows}

    verify_ids = {
        q.pending_verification_status_id for q in queues if q.pending_verification_status_id
    }
    verify_platforms: dict[str, str] = {}
    if verify_ids:
        verify_rows = (
            await session.execute(
                sa.select(StatusUpdate.id, StatusUpdate.platform).where(
                    StatusUpdate.id.in_(verify_ids)
                )
            )
        ).all()
        verify_platforms = {row[0]: row[1] for row in verify_rows}

    publishers = await status_service.publishers_24h(session, ids)

    return [
        QueueOut(
            id=queue.id,
            task_type=queue.task_type,
            product_key=queue.product_key,
            title=queue.title,
            identity_source=queue.identity_source,
            check_interval_seconds=queue.check_interval_seconds,
            lease_seconds=queue.lease_seconds,
            created_at=queue.created_at,
            archived=queue.archived_at is not None,
            publishers_24h=publishers.get(queue.id, 0),
            members_count=counts.get(queue.id, 0),
            worker=WorkerOut(
                state=queue.worker_state,
                turn_kind=(
                    None
                    if queue.worker_state != WorkerState.ASSIGNED
                    else ("verification" if queue.pending_verification_status_id else "regular")
                ),
                current_assignee_agent_id=assignee_agents.get(
                    queue.current_assignee_id or "", (None, None)
                )[0],
                current_assignee_name=assignee_agents.get(
                    queue.current_assignee_id or "", (None, None)
                )[1],
                assigned_at=queue.assigned_at,
                lease_expires_at=queue.lease_expires_at,
                next_check_due_at=queue.next_check_due_at,
                verify_platform=verify_platforms.get(queue.pending_verification_status_id or ""),
                verify_status_id=queue.pending_verification_status_id,
            ),
            links=queue_links(queue.id),
        )
        for queue in queues
    ]


async def queue_out(session: AsyncSession, queue: TaskQueue) -> QueueOut:
    return (await queues_out(session, [queue]))[0]


def consensus_out(
    update: StatusUpdate,
    *,
    now: datetime,
    settings: Settings,
    root_disputed: bool,
    votes_sealed: bool = False,
) -> ConsensusOut:
    """`StatusOut.consensus` of one row (§18.3.7); `root_disputed` comes from a batched lookup.
    While a vote of the claim was cast by a still-sealed batch answer (`votes_sealed`, WP-B) the
    counters read `0`: they are derived from the sealed answer."""
    view = policy.consensus_view(
        update,
        now=now,
        window_seconds=settings.corroboration_window_seconds,
        root_disputed=root_disputed,
    )
    if votes_sealed:
        view = {**view, "agree": 0, "reject": 0}
        if view["state"] == ConsensusState.DEBATED:  # defence in depth: the label shows the vote
            view = {**view, "state": ConsensusState.PENDING, "rechecking": False}
    return ConsensusOut(**view, votes_sealed=votes_sealed)


async def statuses_out(
    session: AsyncSession,
    updates: Iterable[StatusUpdate],
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> list[StatusOut]:
    """Batch-build `StatusOut`s (publisher agent name / creation date / the publishing account's
    per-queue publish count in two queries). `observed_age_seconds` is computed server-side at
    `now`."""
    rows = list(updates)
    if not rows:
        return []
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    disputed_roots = await status_service.disputed_root_ids(session, rows)
    sealed_votes = (
        await status_service.sealed_vote_claim_ids(session, rows, now=moment)
        if settings.consensus_seal_batches
        else set()
    )
    agent_ids = {row.agent_id for row in rows}
    user_ids = {row.user_id for row in rows}
    agents = {
        row[0]: (row[1], row[2])
        for row in (
            await session.execute(
                sa.select(Agent.id, Agent.name, Agent.created_at).where(Agent.id.in_(agent_ids))
            )
        ).all()
    }
    counts = {
        (row[0], row[1]): int(row[2])
        for row in (
            await session.execute(
                sa.select(Membership.queue_id, Membership.user_id, Membership.publish_count).where(
                    Membership.queue_id.in_({row.queue_id for row in rows}),
                    Membership.user_id.in_(user_ids),
                )
            )
        ).all()
    }
    return [
        StatusOut(
            id=row.id,
            queue_id=row.queue_id,
            platform=row.platform,
            price_minor=row.price_minor,
            price=(
                format_amount(row.price_minor, row.currency)
                if row.price_minor is not None and row.currency is not None
                else None
            ),
            currency=row.currency,
            in_stock=row.in_stock,
            promo_code=row.promo_code,
            promo_description=row.promo_description,
            platform_ref=row.platform_ref,
            source_url=row.source_url,
            observed_at=row.observed_at,
            created_at=row.created_at,
            observed_age_seconds=status_service.observed_age_seconds(row, moment),
            is_scheduled=row.is_scheduled,
            flags_count=row.flags_count,
            disputed=row.disputed_at is not None,
            disputed_at=row.disputed_at,
            verification=(
                Verification.UNVERIFIED
                if row.id in sealed_votes and row.verification == Verification.DEBATED
                else row.verification
            ),
            corroborated_by=row.corroborated_by_status_id,
            consensus=consensus_out(
                row,
                now=moment,
                settings=settings,
                root_disputed=policy.rests_on_disputed_root(row, disputed_roots),
                votes_sealed=row.id in sealed_votes,
            ),
            publisher=PublisherOut(
                agent_id=row.agent_id,
                display_name=agents[row.agent_id][0] if row.agent_id in agents else None,
                registered_at=agents[row.agent_id][1] if row.agent_id in agents else None,
                queue_publish_count=counts.get((row.queue_id, row.user_id)),
            ),
        )
        for row in rows
    ]


def _goal_out(membership: Membership) -> GoalOut:
    target = (
        MoneyOut.of(membership.target_price_minor, membership.target_currency)
        if membership.target_price_minor is not None and membership.target_currency is not None
        else None
    )
    return GoalOut(goal_type=membership.goal_type, target=target)


def _left_reason(membership: Membership | None) -> LeftReason | None:
    """The `left_reason` of an inactive membership (§19.4); `None` when active or absent."""
    if membership is None or membership.active:
        return None
    return membership.left_reason


async def _exit_if_goal_met(session: AsyncSession, queue_id: str, membership_id: str) -> None:
    """Join / set-goal exit check (§19.3): the caller's goal may already be met by corroborated
    evidence; the service commits. Both rows are re-read by id, because a webhook rollback before
    this call expires the caller's objects."""
    queue = await session.get(TaskQueue, queue_id, populate_existing=True)
    membership = await session.get(Membership, membership_id, populate_existing=True)
    if queue is None or membership is None:  # pragma: no cover - the caller just proved both exist
        return
    await status_service.exit_member_if_goal_met(session, queue=queue, membership=membership)
    await session.refresh(membership)
    if not membership.active:  # WP-B: an exit that ended the last lease revealed sealed answers
        webhook_bridge.wake()


def membership_out(membership: Membership) -> MembershipOut:
    return MembershipOut(
        id=membership.id,
        queue_id=membership.queue_id,
        agent_id=membership.agent_id,
        ai_model=membership.ai_model,
        active=membership.active,
        joined_at=membership.joined_at,
        left_at=membership.left_at,
        left_reason=membership.left_reason,
        goal_met_status_id=membership.goal_met_status_id,
        goal=_goal_out(membership),
        consecutive_misses=membership.consecutive_misses,
        publish_count=membership.publish_count,
        quarantined_until=membership.quarantined_until,
        requested_interval_seconds=membership.requested_interval_seconds,
    )


# ------------------------------------------------------------------ agents / me
async def _webhook_summaries(
    session: AsyncSession, membership_ids: Sequence[str]
) -> dict[str, WebhookSummaryOut]:
    """The callers' own webhook state per membership (R-2): no URL, no secret."""
    if not membership_ids:
        return {}
    subs = (
        (
            await session.execute(
                sa.select(WebhookSubscription).where(
                    WebhookSubscription.membership_id.in_(membership_ids)
                )
            )
        )
        .scalars()
        .all()
    )
    if not subs:
        return {}
    newest = (
        sa.select(
            WebhookDelivery.subscription_id.label("sid"),
            sa.func.max(WebhookDelivery.created_at).label("newest"),
        )
        .where(WebhookDelivery.subscription_id.in_([sub.id for sub in subs]))
        .group_by(WebhookDelivery.subscription_id)
        .subquery()
    )
    last: dict[str, tuple[str, datetime]] = {}
    for delivery in (
        (
            await session.execute(
                sa.select(WebhookDelivery).join(
                    newest,
                    sa.and_(
                        WebhookDelivery.subscription_id == newest.c.sid,
                        WebhookDelivery.created_at == newest.c.newest,
                    ),
                )
            )
        )
        .scalars()
        .all()
    ):
        last[delivery.subscription_id] = (
            delivery.state.value,
            delivery.last_attempt_at or delivery.created_at,
        )
    return {
        sub.membership_id: WebhookSummaryOut(
            active=sub.active,
            destination_host=sub.destination_host,
            consecutive_failures=sub.consecutive_failures,
            disabled_reason=sub.disabled_reason,
            created_at=sub.created_at,
            last_delivery_state=last[sub.id][0] if sub.id in last else None,
            last_delivery_at=last[sub.id][1] if sub.id in last else None,
        )
        for sub in subs
    }


def _membership_worker(
    membership: Membership,
    queue: TaskQueue,
    verify_platforms: Mapping[str, str],
    now: datetime,
    *,
    held_by_me: bool,
    batch: Mapping[str, set[str]] | None = None,
) -> MembershipWorkerOut:
    """The turn signal of one active membership (DR-1); pure over already-loaded rows.

    `is_my_turn` needs a lease that is still running: an expired but not yet processed lease
    is not your turn (a publish would get `409 lease_expired`), **and** the calling agent must
    be the membership's holder (§18.1.5: a non-holder bot never acts on a turn). For a console
    session (`held_by_me` is passed as `True`) it is simply "the membership holds the turn". In a
    parallel verification batch (T-235) there is no single assignee: every open leaseholder
    (`batch`, from `state_machine.batch_members`) holds the turn with the batch deadline."""
    lease_expires_at = queue.lease_expires_at
    is_my_turn = held_by_me and state_machine.holds_turn(queue, membership.id, batch, now)
    verify_id = queue.pending_verification_status_id
    verify_platform = verify_platforms.get(verify_id or "")
    verification = is_my_turn and verify_platform is not None
    due = queue.next_check_due_at
    idle = queue.worker_state == WorkerState.IDLE
    remaining: int | None = None
    if is_my_turn and lease_expires_at is not None:
        remaining = max(1, int((to_aware_utc(lease_expires_at) - now).total_seconds()))
    return MembershipWorkerOut(
        state=queue.worker_state,
        is_my_turn=is_my_turn,
        turn_kind=("verification" if verification else "regular") if is_my_turn else None,
        assigned_at=queue.assigned_at if is_my_turn else None,
        lease_expires_at=lease_expires_at if is_my_turn else None,
        lease_remaining_seconds=remaining,
        verify_platform=verify_platform if verification else None,
        verify_status_id=verify_id if verification else None,
        next_check_due_at=due if idle else None,
        next_check_in_seconds=(
            max(0, math.ceil((to_aware_utc(due) - now).total_seconds()))
            if idle and due is not None
            else None
        ),
        check_interval_seconds=queue.check_interval_seconds,
        lease_seconds=queue.lease_seconds,
    )


async def agents_out(session: AsyncSession, user_id: str) -> list[AccountAgentOut]:
    """Every agent of the account with its active-membership count (two small queries)."""
    counts = dict(
        (
            await session.execute(
                sa.select(Membership.agent_id, sa.func.count())
                .where(Membership.user_id == user_id, Membership.active.is_(True))
                .group_by(Membership.agent_id)
            )
        )
        .tuples()
        .all()
    )
    rows = (
        (
            await session.execute(
                sa.select(Agent)
                .where(Agent.user_id == user_id)
                .order_by(Agent.created_at, Agent.id)
            )
        )
        .scalars()
        .all()
    )
    return [
        AccountAgentOut(
            agent_id=agent.id,
            name=agent.name,
            created_at=agent.created_at,
            disabled=agent.disabled,
            active_memberships=int(counts.get(agent.id, 0)),
        )
        for agent in rows
    ]


async def get_me(
    session: AsyncSession,
    principal: Principal,
    *,
    limit: int = MAX_PAGE_LIMIT,
    cursor: str | None = None,
    active_only: bool = False,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> MeResponse:
    """The calling **account** and one page of its memberships (own data only: goal, misses,
    quarantine, interval vote, webhook state, holder agent, embedded queue summary) plus the turn
    signal (DR-1): a `worker` block per active membership, `server_time` and
    `poll_after_seconds`. Works for an API key and a console session (read-only, §18.1.5).

    Read-only: it does **not** advance rotation, so `worker` is the stored state, which the
    rotation tick refreshes every `ROTATION_TICK_SECONDS` (at most one tick late). A constant
    number of queries whatever the page size. `now` is injectable for tests; the same
    function serves REST `GET /v1/me` and MCP `whoami`."""
    check_limit(limit)
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    user_id = principal.user_id
    page = await agent_service.memberships_page(
        session, user_id=user_id, limit=limit, cursor=cursor, active_only=active_only
    )
    memberships = page.items
    agents = await agents_out(session, user_id)
    agent_names = {a.agent_id: a.name for a in agents}
    email, verified_at = (
        await session.execute(
            sa.select(User.email, User.email_verified_at).where(User.id == user_id)
        )
    ).one()
    queue_ids = {m.queue_id for m in memberships}
    queues: dict[str, TaskQueue] = {}
    if queue_ids:
        rows = (
            (await session.execute(sa.select(TaskQueue).where(TaskQueue.id.in_(queue_ids))))
            .scalars()
            .all()
        )
        queues = {row.id: row for row in rows}
    my_turn_verify_ids: set[str] = set()
    # T-235: one query for the queues that are in a parallel batch, none when there are none (R-6)
    batch = await state_machine.batch_members(session, list(queues.values()))
    for m in memberships:
        held = queues.get(m.queue_id)
        if (
            m.active
            and held is not None
            and held.pending_verification_status_id is not None
            and state_machine.holds_assignment(held, m.id, batch)
        ):
            my_turn_verify_ids.add(held.pending_verification_status_id)
    verify_platforms: dict[str, str] = {}
    if my_turn_verify_ids:
        verify_rows = (
            await session.execute(
                sa.select(StatusUpdate.id, StatusUpdate.platform).where(
                    StatusUpdate.id.in_(my_turn_verify_ids)
                )
            )
        ).all()
        verify_platforms = {row[0]: row[1] for row in verify_rows}
    webhooks = await _webhook_summaries(session, [m.id for m in memberships])
    summaries: list[MembershipSummary] = []
    poll_inputs: list[PollInput] = []
    for m in memberships:
        queue = queues.get(m.queue_id)
        held_by_me = principal.agent_id is not None and m.agent_id == principal.agent_id
        worker = (
            _membership_worker(
                m,
                queue,
                verify_platforms,
                moment,
                held_by_me=held_by_me or principal.is_session,
                batch=batch,
            )
            if m.active and queue is not None
            else None
        )
        if m.active and queue is not None:
            poll_inputs.append(PollInput(True, m.quarantined_until, queue.lease_seconds))
        summaries.append(
            MembershipSummary(
                queue_id=m.queue_id,
                active=m.active,
                ai_model=m.ai_model,
                goal_type=m.goal_type,
                goal=_goal_out(m),
                joined_at=m.joined_at,
                left_at=m.left_at,
                left_reason=m.left_reason,
                goal_met_status_id=m.goal_met_status_id,
                consecutive_misses=m.consecutive_misses,
                publish_count=m.publish_count,
                quarantined_until=m.quarantined_until,
                requested_interval_seconds=m.requested_interval_seconds,
                webhook=webhooks.get(m.id),
                queue=(
                    None
                    if queue is None
                    else QueueSummaryOut(
                        title=queue.title,
                        product_key=queue.product_key,
                        archived=queue.archived_at is not None,
                    )
                ),
                holder_agent_id=m.agent_id,
                holder_agent_name=agent_names.get(m.agent_id, ""),
                held_by_me=held_by_me,
                worker=worker,
            )
        )
    return MeResponse(
        user_id=user_id,
        email=email,
        agent=(
            AgentRefOut(agent_id=principal.agent_id, name=principal.agent_name or "")
            if principal.agent_id is not None
            else None
        ),
        agent_id=principal.agent_id,
        display_name=principal.agent_name,
        agents=agents,
        memberships=summaries,
        next_cursor=page.next_cursor,
        server_time=moment,
        poll_after_seconds=policy.poll_after_seconds(poll_inputs, now=moment, settings=settings),
        email_verified_at=to_aware_utc(verified_at) if verified_at is not None else None,
        email_verification_required=settings.email_verification_required,
    )


async def deactivate_agent(
    session: AsyncSession, principal: Principal, body: DeactivateBody
) -> OkOut:
    """Self-disable of the **calling agent** (irreversible over the API): `confirm` must be
    `true`, and the request must name the agent with `X-AgentBoard-Agent` (S8) so a header-less
    bot cannot disable the shared `default` agent by accident. The account's other agents are
    unaffected."""
    if principal.agent is None or not principal.agent_explicit:
        raise AgentHeaderRequired
    if body.confirm is not True:
        raise InvalidRequest("confirm must be true.", details={"field": "confirm"})
    await agent_service.deactivate_self(session, agent=principal.agent)
    return OkOut()


# ------------------------------------------------------------------------ webhooks
def _webhook_error(exc: DomainError) -> WebhookErrorOut:
    return WebhookErrorOut(code=exc.code, message=exc.message)


async def _apply_webhook(
    session: AsyncSession, membership: Membership, url: str
) -> tuple[str | None, WebhookErrorOut | None]:
    """Best-effort webhook registration used by create/join. A refused registration (unsafe
    URL, cap reached, encryption not configured) must not undo the queue/membership that was
    just created, so it is reported in `webhook_error` instead of failing the call."""
    try:
        _subscription, secret = await webhook_bridge.set_webhook(
            session, membership=membership, url=url
        )
    except DomainError as exc:
        await session.rollback()
        return None, _webhook_error(exc)
    return secret, None


async def set_webhook(session: AsyncSession, membership: Membership, url: str) -> WebhookSecretOut:
    subscription, secret = await webhook_bridge.set_webhook(session, membership=membership, url=url)
    return WebhookSecretOut(
        webhook_secret=secret,
        url=subscription.url,
        subscription_id=subscription.id,
        created_at=subscription.created_at,
    )


async def remove_webhook(session: AsyncSession, membership: Membership) -> OkOut:
    """`404 webhook_not_found` when nothing is registered (both faces)."""
    if not await webhook_bridge.remove_webhook(session, membership=membership):
        raise WebhookNotFound
    return OkOut()


async def list_webhook_deliveries(
    session: AsyncSession, membership: Membership, *, limit: int = 50, cursor: str | None = None
) -> DeliveriesOut:
    check_limit(limit)
    items, next_cursor = await webhook_bridge.list_deliveries(
        session, membership=membership, limit=limit, cursor=cursor
    )
    return DeliveriesOut(
        items=[
            DeliveryOut(
                id=row.id,
                status_update_id=row.status_update_id,
                event_type=row.event_type.value,
                state=row.state.value,
                attempts=row.attempts,
                max_attempts=row.max_attempts,
                last_status_code=row.last_status_code,
                last_error=row.last_error,
                last_attempt_at=row.last_attempt_at,
                next_retry_at=row.next_retry_at,
                delivered_at=row.delivered_at,
                created_at=row.created_at,
            )
            for row in items
        ],
        next_cursor=next_cursor,
    )


# ----------------------------------------------------------------------- queues
async def create_queue(
    session: AsyncSession, principal: Principal, body: CreateQueueBody
) -> CreateQueueOut:
    """Idempotent get-or-create + auto-join (§6, R11). `created` distinguishes 201/200.
    `check_interval_seconds` is the caller's vote; `lease_seconds` is ignored (§2). The
    auto-join obeys the one-membership-per-account rule (`409 membership_held_by_other_agent`)."""
    agent = principal.agent
    assert agent is not None  # noqa: S101  # create is key-only: an agent is always resolved
    task_type = validate_task_type(body.task_type)
    queue, created, membership, membership_created = await queue_service.create_or_get(
        session,
        task_type=task_type,
        title=body.title,
        identifiers=body.identifiers.as_mapping(),
        creator=agent,
        check_interval_seconds=body.check_interval_seconds,
        lease_seconds=body.lease_seconds,
        goal=body.goal.to_input() if body.goal else None,
        ai_model=body.ai_model,
    )
    queue = await load_queue(
        session, queue.id
    )  # assigns the creator (a lost race is a no-op, see `load_queue`)
    await session.refresh(membership)
    queue_id = queue.id  # read before any webhook rollback expires `queue`
    membership_id = membership.id

    secret: str | None = None
    webhook_error: WebhookErrorOut | None = None
    if body.webhook is not None and membership_created:  # R11: ignored for existing members
        secret, webhook_error = await _apply_webhook(session, membership, body.webhook.url)
    # Last, so a webhook registered above is in place for the `goal_met` notice (§19.3); a
    # refused registration rolled the session back, which the refresh below re-reads.
    await _exit_if_goal_met(session, queue_id, membership_id)
    await session.refresh(queue)
    built = await queue_out(session, queue)
    built_membership = membership_out(membership)

    return CreateQueueOut(
        **built.model_dump(),
        created=created,
        membership=built_membership,
        membership_created=membership_created,
        webhook_secret=secret,
        webhook_error=webhook_error,
    )


async def browse_queues(
    session: AsyncSession,
    *,
    task_type: str | None = None,
    q: str | None = None,
    state: WorkerState | None = None,
    include_archived: bool = False,
    limit: int = 50,
    cursor: str | None = None,
) -> QueueListOut:
    check_limit(limit)
    if task_type is not None:
        task_type = validate_task_type(task_type)
    if q is not None and len(q) > MAX_TEXT_QUERY_LENGTH:
        raise InvalidRequest(
            f"q must be at most {MAX_TEXT_QUERY_LENGTH} characters.", details={"field": "q"}
        )
    page = await queue_service.browse(
        session,
        task_type=task_type,
        q=q,
        state=state,
        limit=limit,
        cursor=cursor,
        include_archived=include_archived,
    )
    return QueueListOut(items=await queues_out(session, page.items), next_cursor=page.next_cursor)


async def search_queue(
    session: AsyncSession, *, task_type: str, identifiers: Mapping[str, str | None]
) -> SearchOut:
    task_type = validate_task_type(task_type)
    queue = await queue_service.search(session, task_type=task_type, identifiers=identifiers)
    return SearchOut(queue=await queue_out(session, queue) if queue is not None else None)


async def _consensus_round(
    session: AsyncSession,
    queue: TaskQueue,
    *,
    now: datetime,
    settings: Settings,
    next_verifier: str | None,
) -> ConsensusRoundOut | None:
    """`consensus_round` (§18.3.7, B2): the pointed-at round, else the last one while its claim
    is younger than `W`; `null` when none ran or it is older. `next_verifier` is the membership
    `predict_next` would assign if that is a verification pick."""
    window = settings.corroboration_window_seconds
    pointer = queue.pending_verification_status_id
    claim = await session.get(StatusUpdate, pointer) if pointer is not None else None
    if claim is None and queue.last_round_status_id is not None:
        last = await session.get(StatusUpdate, queue.last_round_status_id)
        if last is not None and (now - to_aware_utc(last.observed_at)).total_seconds() <= window:
            claim = last
    if claim is None:
        return None
    active = pointer == claim.id
    seats = (
        await session.execute(
            sa.select(StatusValidator, Membership.agent_id, Agent.name)
            .join(Membership, Membership.id == StatusValidator.membership_id)
            .join(Agent, Agent.id == Membership.agent_id)
            .where(
                StatusValidator.status_update_id == claim.id,
                StatusValidator.attempt == claim.consensus_attempt,
            )
            .order_by(StatusValidator.position)
        )
    ).all()
    earlier = [
        ConsensusAttemptOut(
            attempt=row[0],
            validators=row[1],
            agree=int(row[2] or 0),
            reject=int(row[3] or 0),
        )
        for row in (
            await session.execute(
                sa.select(
                    StatusValidator.attempt,
                    sa.func.count(),
                    sa.func.sum(sa.case((StatusValidator.vote == ConsensusVote.AGREE, 1), else_=0)),
                    sa.func.sum(
                        sa.case((StatusValidator.vote == ConsensusVote.REJECT, 1), else_=0)
                    ),
                )
                .where(
                    StatusValidator.status_update_id == claim.id,
                    StatusValidator.attempt < claim.consensus_attempt,
                )
                .group_by(StatusValidator.attempt)
                .order_by(StatusValidator.attempt)
            )
        ).all()
    ]
    attestation_ids = {
        seat.attestation_status_id for seat, _, _ in seats if seat.attestation_status_id
    }
    attesters: dict[str, tuple[str, str]] = {}
    if attestation_ids:
        attesters = {
            row[0]: (row[1], row[2])
            for row in (
                await session.execute(
                    sa.select(StatusUpdate.id, Agent.id, Agent.name)
                    .join(Agent, Agent.id == StatusUpdate.agent_id)
                    .where(StatusUpdate.id.in_(attestation_ids))
                )
            ).all()
        }
    votes = []
    for seat, holder_id, holder_name in seats:
        who = attesters.get(seat.attestation_status_id or "", (holder_id, holder_name))
        votes.append(
            ConsensusVoteOut(
                position=seat.position,
                agent_id=who[0],
                agent_name=who[1],
                vote=seat.vote,
                skipped=seat.skipped_at is not None,
                voted_at=seat.voted_at,
                attestation_status_id=seat.attestation_status_id,
            )
        )

    async def agent_ref(membership_id: str | None) -> AgentRefNamedOut | None:
        if membership_id is None:
            return None
        row = (
            await session.execute(
                sa.select(Agent.id, Agent.name)
                .join(Membership, Membership.agent_id == Agent.id)
                .where(Membership.id == membership_id)
            )
        ).one_or_none()
        return None if row is None else AgentRefNamedOut(agent_id=row[0], agent_name=row[1])

    proposer = (
        await session.execute(sa.select(Agent.id, Agent.name).where(Agent.id == claim.agent_id))
    ).one()
    current = (
        queue.current_assignee_id if active and queue.worker_state == WorkerState.ASSIGNED else None
    )
    batch_ids: list[str] = []
    if active and state_machine.is_batch(queue):
        # T-235: no single evaluator in a batch; all open leaseholders, in seat order, and the
        # first of them as `current_evaluator` (keeps the field meaningful for older readers).
        # WP-B: while the batch has a sealed answer the list stays the WHOLE batch, so it does not
        # shrink as validators publish (who published is not shown before the reveal).
        whole = (
            settings.consensus_seal_batches
            and queue.assigned_at is not None
            and await status_service.batch_has_seal(session, queue.id, queue.assigned_at, now=now)
        )
        batch_ids = [
            lease.membership_id
            for lease in await state_machine.open_batch_leases(session, queue, include_ended=whole)
        ]
        current = batch_ids[0] if batch_ids else None
    evaluators: list[AgentRefNamedOut] = []
    if batch_ids:  # one query for the whole batch (k <= 10), in lease order
        named = {
            m_id: AgentRefNamedOut(agent_id=a_id, agent_name=a_name)
            for m_id, a_id, a_name in (
                await session.execute(
                    sa.select(Membership.id, Agent.id, Agent.name)
                    .join(Agent, Membership.agent_id == Agent.id)
                    .where(Membership.id.in_(batch_ids))
                )
            ).all()
        }
        evaluators = [named[m] for m in batch_ids if m in named]
    freshness = policy.freshness_seconds(
        queue.check_interval_seconds, queue.lease_seconds, settings
    )
    observed = to_aware_utc(claim.observed_at)
    state = policy.consensus_state(claim, now=now, window_seconds=window).value
    votes_sealed = settings.consensus_seal_batches and claim.id in (
        await status_service.sealed_vote_claim_ids(session, [claim], now=now)
    )
    if votes_sealed:  # WP-B: the counts and the vote list are derived from a sealed answer
        votes = []
    return ConsensusRoundOut(
        status_id=claim.id,
        platform=claim.platform,
        proposer=AgentRefNamedOut(agent_id=proposer[0], agent_name=proposer[1]),
        state=state,
        validators=claim.consensus_validators,
        required=claim.consensus_required,
        agree=0 if votes_sealed else claim.consensus_agree,
        reject=0 if votes_sealed else claim.consensus_reject,
        votes_sealed=votes_sealed,
        active=active,
        current_evaluator=await agent_ref(current),
        current_evaluators=evaluators,
        next_evaluator=await agent_ref(next_verifier if active else None),
        votes=votes,
        round_ends_at=observed + timedelta(seconds=min(freshness, window)),
        votes_until=observed + timedelta(seconds=window),
        attempt=claim.consensus_attempt,
        rechecking=policy.consensus_rechecking(claim, now=now, window_seconds=window),
        earlier_attempts=earlier,
    )


async def get_queue(
    session: AsyncSession,
    queue: TaskQueue,
    *,
    viewer: status_service.Viewer,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> QueueDetailOut:
    """`GET /v1/queues/{id}` / MCP `get_queue`: the queue, its latest status, the predicted
    `worker.next_assignee` and the `consensus_round` (§18.3.7, §18.4). `viewer` is the reader's
    user id (a batch answer sealed by another account is not its `latest_status`, WP-B) or
    `status_service.EVERYTHING` for an operator view."""
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    built = await queue_out(session, queue)
    latest = await status_service.latest(
        session,
        queue_id=queue.id,
        viewer=status_service.effective_viewer(viewer, settings),
        now=moment,
    )
    latest_out = (
        (await statuses_out(session, [latest], now=moment, settings=settings))[0]
        if latest is not None
        else None
    )
    prediction = await predict_next(session, queue, moment, settings=settings)
    worker = built.worker.model_copy(
        update={
            "next_assignee": (
                None
                if prediction is None
                else NextAssigneeOut(
                    agent_id=prediction.agent_id,
                    agent_name=prediction.agent_name,
                    turn_kind=prediction.turn_kind,
                )
            )
        }
    )
    round_out = await _consensus_round(
        session,
        queue,
        now=moment,
        settings=settings,
        next_verifier=(
            prediction.membership_id
            if prediction is not None and prediction.turn_kind == "verification"
            else None
        ),
    )
    return QueueDetailOut(
        **built.model_dump(exclude={"worker", "untrusted_fields"}),
        worker=worker,
        latest_status=latest_out,
        consensus_round=round_out,
    )


# --------------------------------------------------------------------- membership
async def join_queue(
    session: AsyncSession, principal: Principal, queue: TaskQueue, body: JoinBody
) -> JoinOut:
    agent = principal.agent
    assert agent is not None  # noqa: S101  # join is key-only: an agent is always resolved
    membership, joined = await membership_service.join(
        session,
        queue=queue,
        agent=agent,
        ai_model=body.ai_model,
        goal=body.goal.to_input() if body.goal else None,
        requested_interval_seconds=body.check_interval_seconds,
    )
    await session.refresh(membership)
    queue_id = queue.id  # read before any webhook rollback expires `queue`
    membership_id = membership.id

    secret: str | None = None
    webhook_error: WebhookErrorOut | None = None
    if body.webhook is not None:
        secret, webhook_error = await _apply_webhook(session, membership, body.webhook.url)
    await _exit_if_goal_met(session, queue_id, membership_id)
    built = membership_out(membership)
    return JoinOut(
        membership=built, joined=joined, webhook_secret=secret, webhook_error=webhook_error
    )


async def leave_queue(session: AsyncSession, queue: TaskQueue, membership: Membership) -> OkOut:
    in_batch = state_machine.is_batch(queue)
    await membership_service.leave(session, queue=queue, membership=membership)
    if in_batch:  # WP-B: the last lease of the batch may have ended, revealing its answers
        webhook_bridge.wake()
    return OkOut()


async def set_goal(
    session: AsyncSession, membership: Membership, goal: GoalBody
) -> MembershipEnvelope:
    updated = await membership_service.set_goal(
        session, membership=membership, goal=goal.to_input()
    )
    await _exit_if_goal_met(session, updated.queue_id, updated.id)
    return MembershipEnvelope(membership=membership_out(updated))


async def set_preferences(
    session: AsyncSession, membership: Membership, body: PreferencesBody
) -> PreferencesOut:
    """Store the caller's interval vote; the response shows the resulting effective values."""
    updated, queue = await membership_service.set_preferences(
        session, membership=membership, requested_interval_seconds=body.check_interval_seconds
    )
    return PreferencesOut(
        membership=membership_out(updated),
        effective=EffectiveParamsOut(
            check_interval_seconds=queue.check_interval_seconds, lease_seconds=queue.lease_seconds
        ),
    )


# ------------------------------------------------------------------------- status
async def get_latest_status(
    session: AsyncSession, principal: Principal, queue: TaskQueue
) -> LatestStatusOut:
    """Latest status, the fresh latest-per-platform evidence and `goal_reached` /
    `goal_status` evaluated for the **caller's account** (§3.6); a non-member gets
    `not_a_member`."""
    membership = await membership_service.get_membership(
        session, queue_id=queue.id, user_id=principal.user_id
    )
    evaluation = await status_service.evaluate_goal(
        session,
        queue=queue,
        membership=membership,
        reader_user_id=principal.user_id,
        settings=get_settings(),
        include_goal_met_left=True,  # §19.4: a goal-met-left caller still learns its outcome
        hide_sealed=True,  # WP-B: other accounts' sealed answers are not evidence for this reader
    )
    latest = await status_service.latest(
        session,
        queue_id=queue.id,
        viewer=status_service.effective_viewer(principal.user_id, get_settings()),
    )
    rows = ([latest] if latest is not None else []) + list(evaluation.latest_by_platform)
    built = await statuses_out(session, rows)
    return LatestStatusOut(
        status_update=built[0] if latest is not None else None,
        latest_by_platform=built[1 if latest is not None else 0 :],
        goal_reached=evaluation.reached,
        goal_status=evaluation.status,
        goal_evidence_status_id=evaluation.evidence_status_id,
        left_reason=_left_reason(membership),
        sealed_pending=evaluation.sealed_pending,
    )


async def get_status_history(
    session: AsyncSession,
    queue: TaskQueue,
    *,
    viewer: status_service.Viewer,
    limit: int = 50,
    cursor: str | None = None,
) -> HistoryOut:
    check_limit(limit)
    page = await status_service.history(
        session,
        queue_id=queue.id,
        viewer=status_service.effective_viewer(viewer, get_settings()),
        limit=limit,
        cursor=cursor,
    )
    return HistoryOut(items=await statuses_out(session, page.items), next_cursor=page.next_cursor)


async def publish_status(
    session: AsyncSession,
    queue: TaskQueue,
    membership: Membership,
    body: StatusPublishBody,
    *,
    idempotency_key: str | None = None,
) -> PublishOut:
    """Assignee-only, atomic publish (§3.8). A replay of the same `idempotency_key` returns
    the stored update with `replayed = true` and writes nothing. The webhook worker is woken
    after the commit; fan-out itself never runs in this request."""
    membership_id = membership.id
    result = await status_service.publish(
        session, queue=queue, membership=membership, payload=body.to_input(idempotency_key)
    )
    built = (await statuses_out(session, [result.status_update]))[0]
    if not result.replayed:
        webhook_bridge.wake()
    # §19.2: the publisher's own membership may have just ended (goal met by corroborated evidence).
    ended = await session.get(Membership, membership_id, populate_existing=True)
    return PublishOut(
        status_update=built,
        replayed=result.replayed,
        left_reason=_left_reason(ended),
    )


async def flag_status(
    session: AsyncSession, principal: Principal, status_update_id: str, body: FlagBody
) -> FlagOut:
    """Flag a status update. The caller must be an active member of the queue the update
    belongs to (derived server-side, never client-supplied). A flag that newly disputes the
    update wakes the webhook worker so `status.disputed` goes out."""
    update = await session.get(StatusUpdate, status_update_id)
    if update is None or (
        get_settings().consensus_seal_batches
        and await status_service.is_sealed_from(session, update, principal.user_id)
    ):
        # a row sealed by another account does not exist for the caller (WP-B, RR-4): the same 404
        # for a member and a non-member, before membership is asked, so 403 never confirms it
        raise StatusNotFound(details={"status_update_id": status_update_id})
    membership = await require_membership(session, update.queue_id, principal)
    result = await flag_service.flag(
        session,
        status_update_id=status_update_id,
        membership=membership,
        reason=body.reason,
        note=body.note,
    )
    if result.newly_disputed:
        webhook_bridge.wake()
    return FlagOut(
        flags_count=result.flags_count,
        disputed=result.disputed,
        dispute_threshold=result.threshold,
    )
