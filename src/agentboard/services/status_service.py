"""status_service.py — the status trust model (DESIGN_ADDENDUM §3, supersedes ARCH §8/§9).

Publish (atomic authz + validation + insert + corroboration + rotation transition, with
idempotency), latest/history reads, per-reader goal evaluation, and history retention.
Transport-agnostic (CODING_STANDARDS §3): raises typed `agentboard.errors`, never
touches HTTP.

Trust rules, in one place (the numbers live in `agentboard.policy`, never here):

- Time is UTC everywhere; `observed_at` must fall inside the publisher's own turn and be
  strictly newer than the last one for that `(queue, platform)` (§3.2), which is what
  kills freshness laundering and replay of old genuine observations.
- A claim is `unverified` until a *different user* (account, D-1) independently reports the
  same thing (§3.3); an unverified claim can delay a purchase by one recheck but never
  trigger one (§3.6, `policy.evaluate_goal`).
- Publish is O(1): no per-member work, no webhook fan-out (the delivery worker fans out
  from the `fanned_out_at` markers, §6.3).

Commit ownership: `publish`, `flag_service.flag` and `prune_history` commit on success
(and only then). `evaluate_goal`, `latest`, `history`, `publishers_24h` never write.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from agentboard import policy
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import (
    CurrencyMismatch,
    DomainError,
    IdempotencyKeyReused,
    InvalidAmount,
    InvalidCurrency,
    InvalidRequest,
    InvalidText,
    LeaseExpired,
    NotAMember,
    NotYourTurn,
    QueueNotFound,
    StaleObservation,
)
from agentboard.models import (
    Agent,
    GoalStatus,
    Membership,
    StatusUpdate,
    TaskQueue,
    Verification,
    WebhookDelivery,
    WorkerState,
)
from agentboard.pagination import decode_cursor, encode_cursor
from agentboard.rotation import state_machine
from agentboard.schemas.money import MAX_AMOUNT_MINOR, is_known_currency, to_minor
from agentboard.schemas.text import (
    validate_platform_ref,
    validate_promo_description,
    validate_source_url,
)

logger = logging.getLogger("agentboard.services.status")

_PLATFORM_RE: Final = re.compile(r"^[a-z0-9:_-]{1,64}$")
_PROMO_CODE_RE: Final = re.compile(r"^[A-Za-z0-9-]{1,64}$")
_IDEMPOTENCY_KEY_RE: Final = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SECONDS_PER_DAY: Final = 86400
_PRUNE_BATCH: Final = 500


class _PublishGuardLost(Exception):
    """Raised inside the publish SAVEPOINT to trigger its rollback when the
    `rotation_version` guard is lost (§3.8): the lease was reassigned between our read
    and the write, so the status insert must not survive."""


@dataclass(frozen=True, slots=True)
class StatusPublishInput:
    """Plain-data mirror of the publish request. The pydantic request schemas (REST,
    MCP) convert into this before calling `publish()`. Deliberately has **no**
    `is_scheduled` field — it is always server-set `true` (R12).

    `observed_at` must be timezone-aware; `publish` converts it to UTC (defence in depth
    behind the transports' own conversion, CR-2).
    """

    platform: str
    in_stock: bool
    observed_at: datetime
    price_minor: int | None = None
    currency: str | None = None
    #: Decimal price (`"279.99"`, DESIGN_ADDENDUM §18.2); `_normalise` converts it into
    #: `price_minor`, so exactly one of the two may be given.
    price: object = None
    promo_code: str | None = None
    promo_description: str | None = None
    platform_ref: str | None = None
    source_url: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class PublishResult:
    """Outcome of `publish`: the stored update and whether it is an idempotent replay."""

    status_update: StatusUpdate
    replayed: bool


@dataclass(frozen=True, slots=True)
class GoalEvaluation:
    """Per-reader goal result plus the evidence view (§3.6, §3.9).

    `reached`/`status`/`evidence_status_id` are `policy.GoalEvaluation`'s fields;
    `latest_by_platform` is the latest **fresh** update per platform (sorted by
    platform), at most `LATEST_BY_PLATFORM_MAX`.
    """

    reached: bool | None
    status: GoalStatus
    evidence_status_id: str | None
    latest_by_platform: list[StatusUpdate]


# --- ingress normalisation (pure) -----------------------------------------------------


def _validate_price_currency(payload: StatusPublishInput) -> tuple[int | None, str | None]:
    """Price/currency coherence (§3.2, §18.2). Returns `(price_minor, upper-cased currency)`,
    converting a decimal `price` into minor units; `(None, None)` when there is no price."""
    if payload.price is not None and payload.price_minor is not None:
        raise InvalidAmount("price", "price_xor_price_minor")
    has_price = payload.price is not None or payload.price_minor is not None
    if has_price != (payload.currency is not None):
        raise CurrencyMismatch
    if not has_price and payload.in_stock:
        raise InvalidRequest(
            "price (or price_minor) is required unless in_stock is false",
            details={"field": "price_minor"},
        )
    if not has_price:
        return None, None
    currency = (payload.currency or "").upper()
    if payload.price is not None:
        return to_minor(payload.price, currency, field="price"), currency
    price_minor = payload.price_minor
    if price_minor is None or not (0 <= price_minor <= MAX_AMOUNT_MINOR):
        raise InvalidRequest("price_minor out of range", details={"field": "price_minor"})
    if not is_known_currency(currency):
        raise InvalidCurrency
    return price_minor, currency


def _normalise(payload: StatusPublishInput) -> StatusPublishInput:
    """Validate everything that does not depend on stored state and return the
    normalised payload (UTC `observed_at`, upper-case currency, sanitised text, normal
    form `source_url`). Raises typed errors; the hash for idempotency is taken over
    this normalised form."""
    if payload.observed_at.tzinfo is None or payload.observed_at.utcoffset() is None:
        raise InvalidRequest("observed_at must be timezone-aware", details={"field": "observed_at"})
    if not _PLATFORM_RE.fullmatch(payload.platform):
        raise InvalidText("platform", "charset")
    price_minor, currency = _validate_price_currency(payload)
    if payload.promo_code is not None and not _PROMO_CODE_RE.fullmatch(payload.promo_code):
        raise InvalidText("promo_code", "charset")
    key = payload.idempotency_key
    if key is not None and not _IDEMPOTENCY_KEY_RE.fullmatch(key):
        raise InvalidRequest("invalid idempotency key", details={"field": "idempotency_key"})
    return replace(
        payload,
        observed_at=to_aware_utc(payload.observed_at),
        price_minor=price_minor,
        price=None,
        currency=currency,
        promo_description=(
            None
            if payload.promo_description is None
            else validate_promo_description(payload.promo_description)
        ),
        platform_ref=(
            None if payload.platform_ref is None else validate_platform_ref(payload.platform_ref)
        ),
        source_url=(
            None if payload.source_url is None else validate_source_url(payload.source_url)
        ),
    )


def _request_hash(payload: StatusPublishInput) -> str:
    """sha256 of the canonical JSON of the normalised payload (§3.7). The idempotency
    key itself is not part of the hash; the same instant in any offset hashes equal."""
    canonical = json.dumps(
        {
            "platform": payload.platform,
            "in_stock": payload.in_stock,
            "price_minor": payload.price_minor,
            "currency": payload.currency,
            "promo_code": payload.promo_code,
            "promo_description": payload.promo_description,
            "platform_ref": payload.platform_ref,
            "source_url": payload.source_url,
            "observed_at": to_aware_utc(payload.observed_at).isoformat(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def observed_age_seconds(update: StatusUpdate, now: datetime) -> int:
    """Server-computed age of the observation (never negative), for read models and
    webhook payloads (§3.9)."""
    return max(0, int((to_aware_utc(now) - to_aware_utc(update.observed_at)).total_seconds()))


# --- publish ----------------------------------------------------------------------------


async def _find_keyed(
    session: AsyncSession, *, queue_id: str, membership_id: str, key: str
) -> StatusUpdate | None:
    stmt = sa.select(StatusUpdate).where(
        StatusUpdate.queue_id == queue_id,
        StatusUpdate.membership_id == membership_id,
        StatusUpdate.idempotency_key == key,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def _resolve_keyed(existing: StatusUpdate, request_hash: str) -> PublishResult:
    """Same key + same request -> the stored update; different request -> 409 (§3.7)."""
    if existing.request_hash != request_hash:
        raise IdempotencyKeyReused
    return PublishResult(existing, replayed=True)


async def _max_observed_at(
    session: AsyncSession, *, queue_id: str, platform: str
) -> datetime | None:
    stmt = sa.select(sa.func.max(StatusUpdate.observed_at)).where(
        StatusUpdate.queue_id == queue_id, StatusUpdate.platform == platform
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def _check_observation(
    observed_at: datetime,
    *,
    queue: TaskQueue,
    latest_observed: datetime | None,
    now: datetime,
    settings: Settings,
) -> None:
    """The four `stale_observation` rules of §3.2 (typed by `details.reason`)."""
    skew = timedelta(seconds=settings.clock_skew_seconds)
    if observed_at > now + skew:
        raise StaleObservation("in_future")
    if observed_at < now - timedelta(seconds=settings.max_observation_age_seconds):
        raise StaleObservation("too_old")
    # The turn began at `assigned_at`; the lease was granted for `lease_seconds` from it.
    turn_start = (
        to_aware_utc(queue.assigned_at)
        if queue.assigned_at is not None
        else to_aware_utc(queue.lease_expires_at or now) - timedelta(seconds=queue.lease_seconds)
    )
    if observed_at < turn_start - skew:
        raise StaleObservation("before_turn")
    if latest_observed is not None and observed_at <= to_aware_utc(latest_observed):
        raise StaleObservation("not_newer")


async def _corroborate(
    session: AsyncSession, update: StatusUpdate, *, settings: Settings
) -> StatusUpdate | None:
    """§3.3: find the first (newest) recent update by a *different user* for the same
    `(queue, platform)` that agrees with `update`; mark both `corroborated`, each
    pointing at the other (the earlier row only if it was still unverified). Returns
    the corroborating row, or `None`.

    Disputed candidates are skipped: a flag-quorum'd claim must not vouch for anything
    (§3.5 "a disputed update can never produce goal_reached = true").
    """
    window = timedelta(seconds=settings.corroboration_window_seconds)
    stmt = (
        sa.select(StatusUpdate)
        .where(
            StatusUpdate.queue_id == update.queue_id,
            StatusUpdate.platform == update.platform,
            StatusUpdate.user_id != update.user_id,
            StatusUpdate.observed_at >= update.observed_at - window,
            StatusUpdate.disputed_at.is_(None),
        )
        .order_by(StatusUpdate.observed_at.desc(), StatusUpdate.id.desc())
        .limit(settings.corroboration_scan_limit)
    )
    for candidate in (await session.execute(stmt)).scalars():
        if not policy.corroborates(update, candidate, settings):
            continue
        update.verification = Verification.CORROBORATED
        update.corroborated_by_status_id = candidate.id
        if candidate.verification == Verification.UNVERIFIED:
            await session.execute(
                sa.update(StatusUpdate)
                .where(
                    StatusUpdate.id == candidate.id,
                    StatusUpdate.verification == Verification.UNVERIFIED,
                )
                .values(
                    verification=Verification.CORROBORATED,
                    corroborated_by_status_id=update.id,
                )
                .execution_options(synchronize_session="fetch")
            )
        return candidate
    return None


async def _rotate_after_publish(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    publisher_user_id: str,
    update_id: str,
    unverified: bool,
    now: datetime,
    settings: Settings,
) -> bool:
    """The queue transition after a successful publish (§3.4, §3.8) — the single
    coupling point to FX-3's rotation module (`count_other_eligible`,
    `guarded_queue_update`). Returns whether the `rotation_version` guard held.

    Back to IDLE with no assignee. After an `unverified` publish from a *regular* turn,
    if some eligible member of another user exists, the next turn is due after
    `min(interval, VERIFICATION_RECHECK_SECONDS)` and is a verification turn
    (`pending_verification_status_id` = this update); otherwise the normal interval.
    """
    was_verification_turn = queue.pending_verification_status_id is not None
    recheck = (
        unverified
        and not was_verification_turn
        and await state_machine.count_other_eligible(
            session, queue.id, exclude_user_id=publisher_user_id, now=now
        )
        > 0
    )
    interval = queue.check_interval_seconds
    updates: dict[str, Any] = {
        "current_assignee_id": None,
        "lease_expires_at": None,
        "assigned_at": None,
        "worker_state": WorkerState.IDLE,
        "next_check_due_at": (
            policy.recheck_due_at(now, interval, settings)
            if recheck
            else now + timedelta(seconds=interval)
        ),
        "pending_verification_status_id": update_id if recheck else None,
    }
    return await state_machine.guarded_queue_update(session, queue, updates)


async def publish(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    membership: Membership,
    payload: StatusPublishInput,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> PublishResult:
    """Atomic publish + IDLE transition (§3.8). Order: normalise/validate the payload's
    own shape -> idempotency lookup -> assignee/lease authz -> observation rules (§3.2)
    -> ONE SAVEPOINT (insert, corroboration scan, publisher membership success update,
    guarded queue transition). A lost `rotation_version` guard rolls the whole
    SAVEPOINT back, including the insert (`LeaseExpired`, no orphan row). O(1): no
    per-member loop, no webhook fan-out (`fanned_out_at` stays NULL for the worker).

    Returns `PublishResult(status_update, replayed)`. `replayed=True` means the same
    `idempotency_key` + same request was already stored: that row is returned and
    nothing is written. Raises typed `agentboard.errors`: `QueueNotFound`,
    `NotAMember`, `NotYourTurn`, `LeaseExpired`, `IdempotencyKeyReused`,
    `StaleObservation(reason)`, `CurrencyMismatch`, `InvalidCurrency`,
    `InvalidSourceUrl`, `InvalidText`, `InvalidRequest`. Every rejection is logged as a
    `publish.rejected` security event. Commits on success; nothing is written on error.
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    # Capture caller-owned attributes as plain values first (asyncio MissingGreenlet
    # guard, see `rotation.state_machine`); from here on only these are used.
    queue_id = queue.id
    membership_id = membership.id
    membership_agent_id = membership.agent_id
    membership_user_id = membership.user_id
    try:
        return await _publish(
            session,
            queue_id=queue_id,
            membership_id=membership_id,
            user_id=membership_user_id,
            agent_id=membership_agent_id,
            payload=payload,
            settings=settings,
            moment=moment,
        )
    except DomainError as exc:
        logger.warning(
            "publish.rejected",
            extra={
                "queue_id": queue_id,
                "membership_id": membership_id,
                "user_id": membership_user_id,
                "agent_id": membership_agent_id,
                "code": exc.code,
                "reason": exc.reason,
            },
        )
        raise


async def _replay_if_stored(
    session: AsyncSession,
    *,
    queue_id: str,
    membership_id: str,
    key: str | None,
    request_hash: str,
) -> PublishResult | None:
    """The stored result of an earlier identical keyed publish, if there is one (§3.7)."""
    if key is None:
        return None
    existing = await _find_keyed(session, queue_id=queue_id, membership_id=membership_id, key=key)
    if existing is None:
        return None
    result = _resolve_keyed(existing, request_hash)
    logger.info(
        "publish.replayed",
        extra={
            "queue_id": queue_id,
            "membership_id": membership_id,
            "status_update_id": result.status_update.id,
        },
    )
    return result


async def _publish(
    session: AsyncSession,
    *,
    queue_id: str,
    membership_id: str,
    user_id: str,
    agent_id: str,
    payload: StatusPublishInput,
    settings: Settings,
    moment: datetime,
) -> PublishResult:
    normalised = _normalise(payload)
    request_hash = _request_hash(normalised)
    key = normalised.idempotency_key
    lookup: dict[str, Any] = {
        "queue_id": queue_id,
        "membership_id": membership_id,
        "key": key,
        "request_hash": request_hash,
    }
    replay = await _replay_if_stored(session, **lookup)
    if replay is not None:
        return replay
    try:
        return await _publish_new(
            session,
            queue_id=queue_id,
            membership_id=membership_id,
            user_id=user_id,
            agent_id=agent_id,
            normalised=normalised,
            request_hash=request_hash,
            settings=settings,
            moment=moment,
        )
    except (NotYourTurn, LeaseExpired, StaleObservation):
        # A concurrent identical request may have finished between our lookup and our
        # checks (the turn is over, or its row now makes ours "not newer"): a replay.
        replay = await _replay_if_stored(session, **lookup)
        if replay is not None:
            return replay
        raise


async def _publish_new(
    session: AsyncSession,
    *,
    queue_id: str,
    membership_id: str,
    user_id: str,
    agent_id: str,
    normalised: StatusPublishInput,
    request_hash: str,
    settings: Settings,
    moment: datetime,
) -> PublishResult:
    key = normalised.idempotency_key
    fresh_queue = await session.get(TaskQueue, queue_id, populate_existing=True)
    if fresh_queue is None:
        raise QueueNotFound
    if (
        fresh_queue.worker_state != WorkerState.ASSIGNED
        or fresh_queue.current_assignee_id != membership_id
    ):
        raise NotYourTurn
    if fresh_queue.lease_expires_at is None or moment >= to_aware_utc(fresh_queue.lease_expires_at):
        raise LeaseExpired

    member_row = (
        await session.execute(
            sa.select(Membership, Agent.disabled)
            .join(Agent, Agent.id == Membership.agent_id)
            .where(Membership.id == membership_id)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if member_row is None or not member_row[0].active or member_row[1]:
        raise NotAMember
    fresh_membership: Membership = member_row[0]

    _check_observation(
        normalised.observed_at,
        queue=fresh_queue,
        latest_observed=await _max_observed_at(
            session, queue_id=queue_id, platform=normalised.platform
        ),
        now=moment,
        settings=settings,
    )

    update = StatusUpdate(
        queue_id=queue_id,
        membership_id=membership_id,
        user_id=user_id,
        agent_id=agent_id,
        platform=normalised.platform,
        price_minor=normalised.price_minor,
        currency=normalised.currency,
        in_stock=normalised.in_stock,
        promo_code=normalised.promo_code,
        promo_description=normalised.promo_description,
        platform_ref=normalised.platform_ref,
        source_url=normalised.source_url,
        observed_at=normalised.observed_at,
        is_scheduled=True,  # R12: server-set, never accepted from a client
        flags_count=0,
        verification=Verification.UNVERIFIED,
        idempotency_key=key,
        request_hash=request_hash if key is not None else None,
        created_at=moment,
    )
    membership_updates = policy.publish_success_updates(fresh_membership, now=moment)

    try:
        # The INSERT is the SAVEPOINT's first statement on purpose: it takes the write
        # lock before any read inside the unit (no snapshot-upgrade failures on SQLite).
        async with session.begin_nested():
            session.add(update)
            await session.flush()
            corroborator = await _corroborate(session, update, settings=settings)
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == membership_id)
                .values(**membership_updates)
                .execution_options(synchronize_session="fetch")
            )
            held = await _rotate_after_publish(
                session,
                queue=fresh_queue,
                publisher_user_id=user_id,
                update_id=update.id,
                unverified=corroborator is None,
                now=moment,
                settings=settings,
            )
            if not held:
                raise _PublishGuardLost
            await session.flush()
    except _PublishGuardLost:
        raise LeaseExpired from None
    except IntegrityError:
        # A concurrent publish with the same idempotency key won the UNIQUE race (§3.7).
        if key is not None:
            await session.commit()  # end our (empty) transaction; releases SQLite's lock
            replay = await _replay_if_stored(
                session,
                queue_id=queue_id,
                membership_id=membership_id,
                key=key,
                request_hash=request_hash,
            )
            if replay is not None:
                return replay
        raise

    await session.commit()
    logger.info(
        "status.published",
        extra={
            "queue_id": queue_id,
            "membership_id": membership_id,
            "user_id": user_id,
            "agent_id": agent_id,
            "status_update_id": update.id,
            "platform": update.platform,
            "verification": update.verification.value,
        },
    )
    if corroborator is not None:
        logger.info(
            "status.corroborated",
            extra={
                "queue_id": queue_id,
                "status_update_id": update.id,
                "corroborated_by_status_id": corroborator.id,
            },
        )
    return PublishResult(update, replayed=False)


# --- reads --------------------------------------------------------------------------------


async def latest(session: AsyncSession, *, queue_id: str) -> StatusUpdate | None:
    """Most recently published status update for a queue (FR-9), or None."""
    stmt = (
        sa.select(StatusUpdate)
        .where(StatusUpdate.queue_id == queue_id)
        .order_by(StatusUpdate.created_at.desc(), StatusUpdate.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


@dataclass(frozen=True, slots=True)
class HistoryPage:
    items: list[StatusUpdate]
    next_cursor: str | None


async def history(
    session: AsyncSession, *, queue_id: str, limit: int = 50, cursor: str | None = None
) -> HistoryPage:
    """Paginated status history for a queue (FR-9), newest-first, stable
    `(created_at, id)` keyset cursor. A malformed cursor raises `InvalidCursor`."""
    stmt = sa.select(StatusUpdate).where(StatusUpdate.queue_id == queue_id)
    if cursor:
        cursor_created_at, cursor_id = decode_cursor(cursor)
        stmt = stmt.where(
            sa.or_(
                StatusUpdate.created_at < cursor_created_at,
                sa.and_(StatusUpdate.created_at == cursor_created_at, StatusUpdate.id < cursor_id),
            )
        )
    stmt = stmt.order_by(StatusUpdate.created_at.desc(), StatusUpdate.id.desc()).limit(limit + 1)
    rows = list((await session.execute(stmt)).scalars().all())

    next_cursor: str | None = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(rows[-1].created_at, rows[-1].id)
    return HistoryPage(items=rows, next_cursor=next_cursor)


async def _latest_per_platform_rows(
    session: AsyncSession, *, queue_id: str, limit: int
) -> list[StatusUpdate]:
    """The newest update of each platform of the queue (any age), newest platform first,
    at most `limit` platforms."""
    newest = (
        sa.select(
            StatusUpdate.platform.label("platform"),
            sa.func.max(StatusUpdate.observed_at).label("observed_at"),
        )
        .where(StatusUpdate.queue_id == queue_id)
        .group_by(StatusUpdate.platform)
        .subquery()
    )
    stmt = (
        sa.select(StatusUpdate)
        .join(
            newest,
            sa.and_(
                StatusUpdate.platform == newest.c.platform,
                StatusUpdate.observed_at == newest.c.observed_at,
            ),
        )
        .where(StatusUpdate.queue_id == queue_id)
        .order_by(StatusUpdate.observed_at.desc(), StatusUpdate.id.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def evaluate_goal(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    membership: Membership | None,
    reader_user_id: str,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> GoalEvaluation:
    """Per-reader goal evaluation over the queue's latest-per-platform updates (§3.6).

    All rules live in `policy.evaluate_goal`; this only loads the evidence
    (at most `LATEST_BY_PLATFORM_MAX` platforms) and the freshness bound
    (`STATUS_FRESHNESS_INTERVALS * interval + lease` of the queue's *effective*
    parameters). `membership=None` (or an inactive membership) is a non-member reader:
    `not_a_member`, `reached=None`. `reached` is `True` only for a fresh, undisputed,
    in-stock update that is corroborated by another user or was published by the
    reader's own account. Read-only.
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    reader = membership if membership is not None and membership.active else None
    rows = await _latest_per_platform_rows(
        session, queue_id=queue.id, limit=settings.latest_by_platform_max
    )
    freshness = policy.freshness_seconds(
        queue.check_interval_seconds, queue.lease_seconds, settings
    )
    result = policy.evaluate_goal(
        reader,
        rows,
        reader_user_id=reader_user_id,
        now=moment,
        freshness_seconds=freshness,
    )
    fresh = [
        u
        for u in policy.latest_by_platform(rows)
        if (moment - to_aware_utc(u.observed_at)).total_seconds() <= freshness
    ]
    return GoalEvaluation(result.reached, result.status, result.evidence_status_id, fresh)


async def publishers_24h(
    session: AsyncSession, queue_ids: Sequence[str], now: datetime | None = None
) -> dict[str, int]:
    """Distinct publishing users (accounts) per queue in the last 24 h (§3.9 read model).
    Every requested id is present in the result (0 when nobody published)."""
    counts = dict.fromkeys(queue_ids, 0)
    if not counts:
        return counts
    moment = to_aware_utc(now) if now is not None else utcnow()
    stmt = (
        sa.select(StatusUpdate.queue_id, sa.func.count(sa.distinct(StatusUpdate.user_id)))
        .where(
            StatusUpdate.queue_id.in_(list(counts)),
            StatusUpdate.created_at >= moment - timedelta(seconds=_SECONDS_PER_DAY),
        )
        .group_by(StatusUpdate.queue_id)
    )
    for queue_id, count in (await session.execute(stmt)).all():
        counts[queue_id] = count
    return counts


# --- retention --------------------------------------------------------------------------------


async def prune_history(session: AsyncSession, *, now: datetime, settings: Settings) -> int:
    """Delete status updates older than `STATUS_RETENTION_DAYS` (§6.5.2; `0` = keep
    forever), **except** the latest update of every `(queue, platform)`. Their webhook
    deliveries go first; flags cascade. Soft references need no cleanup. Works in
    batches, one commit per batch. Returns the number of updates deleted."""
    if settings.status_retention_days <= 0:
        return 0
    cutoff = to_aware_utc(now) - timedelta(days=settings.status_retention_days)
    newer = aliased(StatusUpdate)
    has_newer = (
        sa.exists()
        .where(
            newer.queue_id == StatusUpdate.queue_id,
            newer.platform == StatusUpdate.platform,
            sa.or_(
                newer.observed_at > StatusUpdate.observed_at,
                sa.and_(newer.observed_at == StatusUpdate.observed_at, newer.id > StatusUpdate.id),
            ),
        )
        .correlate(StatusUpdate)
    )
    total = 0
    while True:
        ids = list(
            (
                await session.execute(
                    sa.select(StatusUpdate.id)
                    .where(StatusUpdate.created_at < cutoff, has_newer)
                    .limit(_PRUNE_BATCH)
                )
            )
            .scalars()
            .all()
        )
        if not ids:
            break
        await session.execute(
            sa.delete(WebhookDelivery).where(WebhookDelivery.status_update_id.in_(ids))
        )
        await session.execute(sa.delete(StatusUpdate).where(StatusUpdate.id.in_(ids)))
        await session.commit()
        total += len(ids)
    if total:
        logger.info(
            "status.pruned",
            extra={"deleted": total, "retention_days": settings.status_retention_days},
        )
    return total
