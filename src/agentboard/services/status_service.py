"""status_service.py — the status trust model (DESIGN_ADDENDUM §3, supersedes ARCH §8/§9).

Publish (atomic authz + validation + insert + corroboration + rotation transition, with
idempotency), latest/history reads, per-reader goal evaluation, and history retention.
Transport-agnostic (CODING_STANDARDS §3): raises typed `agentboard.errors`, never
touches HTTP.

Trust rules, in one place (the numbers live in `agentboard.policy`, never here):

- Time is UTC everywhere; `observed_at` must fall inside the publisher's own turn and be
  strictly newer than the last one for that `(queue, platform)` (§3.2), which is what
  kills freshness laundering and replay of old genuine observations.
- Every new update is a **claim** (§18.3): it is `unverified` until a quorum of the validators
  snapshotted at publish (available members of *other users* whose goal it meets) vote on it
  with their own later observations, or it inherits another user's corroborated update. An
  unverified claim can delay a purchase but never trigger one (§3.6, `policy.evaluate_goal`).
- Publish is bounded work: a vote scan (<= `CORROBORATION_SCAN_LIMIT` claims), a validator
  snapshot (<= `CONSENSUS_MAX_VALIDATORS` rows) and no webhook fan-out (the delivery worker
  fans out from the `fanned_out_at` markers, §6.3).

Commit ownership: `publish`, `flag_service.flag` and `prune_history` commit on success
(and only then). `evaluate_goal`, `latest`, `history`, `publishers_24h` never write.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Final, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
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
    ConsensusDecidedBy,
    ConsensusVote,
    GoalStatus,
    LeftReason,
    Membership,
    StatusUpdate,
    StatusValidator,
    TaskQueue,
    Verification,
    WebhookDelivery,
    WorkerState,
)
from agentboard.pagination import decode_cursor, encode_cursor
from agentboard.rotation import consensus as consensus_rules
from agentboard.rotation import state_machine
from agentboard.schemas.money import MAX_AMOUNT_MINOR, is_known_currency, to_minor
from agentboard.schemas.text import (
    validate_platform_ref,
    validate_promo_description,
    validate_source_url,
)
from agentboard.services import membership_service

logger = logging.getLogger("agentboard.services.status")

_PLATFORM_RE: Final = re.compile(r"^[a-z0-9:_-]{1,64}$")
#: Names the rule in the error, so an agent that sent "Hearthside Goods" can fix it at once (T-226).
_PLATFORM_CHARSET_MESSAGE: Final = (
    "platform: invalid text (charset). Use 1-64 characters from [a-z0-9:_-] "
    '(no spaces or dots), e.g. "acme-store".'
)
_PROMO_CODE_RE: Final = re.compile(r"^[A-Za-z0-9-]{1,64}$")
_IDEMPOTENCY_KEY_RE: Final = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SECONDS_PER_DAY: Final = 86400
_PRUNE_BATCH: Final = 500


class _VoteNotCounted(Exception):
    """Raised inside a vote's nested SAVEPOINT to roll it back (CR-15)."""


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
    """Outcome of `publish`: the stored update and whether it is an idempotent replay.

    `left_membership_ids` are the members the goal-met exit (DESIGN_ADDENDUM §19.2) removed in
    this publish, the publisher's own membership included; empty on a replay.
    """

    status_update: StatusUpdate
    replayed: bool
    left_membership_ids: tuple[str, ...] = ()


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
        if isinstance(payload.price, int) and not isinstance(payload.price, bool):
            # S15: a JSON integer is accepted as whole major units, but agents that mean cents
            # are a common mistake; leave a trace for operators ("send `price` as a string").
            logger.info("publish.price_integer", extra={"field": "price", "currency": currency})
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
        raise InvalidText("platform", "charset", message=_PLATFORM_CHARSET_MESSAGE)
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


@dataclass(frozen=True, slots=True)
class _Decision:
    """A consensus decision reached inside the publish SAVEPOINT, logged after the commit."""

    status_update_id: str
    outcome: str
    decided_by: str | None
    agree: int
    reject: int
    validators: int
    required: int
    queue_id: str


def _rowcount(result: Any) -> int:
    return int(cast(CursorResult[Any], result).rowcount)


async def _reload(session: AsyncSession, status_id: str) -> StatusUpdate | None:
    """A fresh copy of `status_id` (identity-map entities included; asyncio-safe)."""
    return (
        await session.execute(
            sa.select(StatusUpdate)
            .where(StatusUpdate.id == status_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def _finalise(
    session: AsyncSession,
    claim: StatusUpdate,
    *,
    attestation: StatusUpdate,
    now: datetime,
) -> _Decision | None:
    """§18.3.4: decide `claim` after a vote if the counters say so. Monotonic: every write is
    guarded with `verification IN ('unverified', 'debated') AND consensus_closed_at IS NULL` and
    the claim's current attempt, so the first outcome of an attempt wins (also across interleaved
    publishes on Postgres). Returns the decision, or `None`. An even split returns a `debated`
    decision **without writing**: the publish applies the re-verification rule after its rotation
    step (`_rotate_after_publish`, §18.11.1)."""
    outcome = policy.consensus_outcome(
        claim.consensus_agree,
        claim.consensus_reject,
        claim.consensus_validators,
        claim.consensus_required,
    )
    if outcome is None:
        return None
    claim_id = claim.id
    attempt = claim.consensus_attempt
    if outcome == Verification.DEBATED:
        return _Decision(
            status_update_id=claim_id,
            outcome=outcome.value,
            decided_by=None,
            agree=claim.consensus_agree,
            reject=claim.consensus_reject,
            validators=claim.consensus_validators,
            required=claim.consensus_required,
            queue_id=claim.queue_id,
        )
    if outcome == Verification.REJECTED:
        values: dict[str, Any] = {
            "verification": Verification.REJECTED,
            "consensus_decided_at": now,
        }
    else:
        values = {
            "verification": Verification.CORROBORATED,
            "consensus_decided_by": ConsensusDecidedBy.QUORUM,
            "consensus_root_status_id": claim_id,
            "corroborated_by_status_id": attestation.id,
            "consensus_decided_at": now,
        }
    won = _rowcount(
        await session.execute(
            sa.update(StatusUpdate)
            .where(
                StatusUpdate.id == claim_id,
                StatusUpdate.verification.in_([Verification.UNVERIFIED, Verification.DEBATED]),
                StatusUpdate.consensus_closed_at.is_(None),
                StatusUpdate.consensus_attempt == attempt,
            )
            .values(**values)
            .execution_options(synchronize_session="fetch")
        )
    )
    if won != 1:
        return None
    decision = _Decision(
        status_update_id=claim_id,
        outcome=outcome.value,
        decided_by=(
            ConsensusDecidedBy.QUORUM.value if outcome == Verification.CORROBORATED else None
        ),
        agree=claim.consensus_agree,
        reject=claim.consensus_reject,
        validators=claim.consensus_validators,
        required=claim.consensus_required,
        queue_id=claim.queue_id,
    )
    if outcome == Verification.CORROBORATED:
        # Every update that cast an `agree` on this claim and is still unverified is now
        # corroborated by this claim's quorum (their own open snapshots stop counting).
        agreeing = (
            (
                await session.execute(
                    sa.select(StatusValidator.attestation_status_id).where(
                        StatusValidator.status_update_id == claim_id,
                        StatusValidator.attempt == attempt,
                        StatusValidator.vote == ConsensusVote.AGREE,
                        StatusValidator.attestation_status_id.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        if agreeing:
            await session.execute(
                sa.update(StatusUpdate)
                .where(
                    StatusUpdate.id.in_(list(agreeing)),
                    StatusUpdate.verification == Verification.UNVERIFIED,
                )
                .values(
                    verification=Verification.CORROBORATED,
                    consensus_decided_by=ConsensusDecidedBy.ATTESTATION,
                    consensus_root_status_id=claim_id,
                    corroborated_by_status_id=claim_id,
                    consensus_decided_at=now,
                )
                .execution_options(synchronize_session="fetch")
            )
    return decision


async def _cast_votes(
    session: AsyncSession, update: StatusUpdate, *, now: datetime, settings: Settings
) -> list[_Decision]:
    """§18.3.2 step 1: `update` is a vote on every open claim of the same `(queue, platform)`
    that seated its publisher's user as a validator and has not heard from it yet. Newest first,
    at most `CORROBORATION_SCAN_LIMIT`. The vote row is written with a conditional UPDATE and the
    counter is bumped only when it matched one row (S3, INV-10)."""
    window = timedelta(seconds=settings.corroboration_window_seconds)
    stmt = (
        sa.select(StatusUpdate.id, StatusValidator.membership_id, StatusValidator.attempt)
        .join(StatusValidator, StatusValidator.status_update_id == StatusUpdate.id)
        .where(
            StatusUpdate.queue_id == update.queue_id,
            StatusUpdate.platform == update.platform,
            StatusUpdate.id != update.id,
            StatusUpdate.verification.in_([Verification.UNVERIFIED, Verification.DEBATED]),
            StatusUpdate.consensus_closed_at.is_(None),
            StatusUpdate.disputed_at.is_(None),
            StatusUpdate.observed_at >= update.observed_at - window,
            StatusValidator.attempt == StatusUpdate.consensus_attempt,
            StatusValidator.user_id == update.user_id,
            StatusValidator.vote.is_(None),
            StatusValidator.skipped_at.is_(None),
        )
        .order_by(StatusUpdate.observed_at.desc(), StatusUpdate.id.desc())
        .limit(settings.corroboration_scan_limit)
    )
    open_claims = [(row[0], row[1], row[2]) for row in (await session.execute(stmt)).all()]
    decisions: list[_Decision] = []
    for claim_id, membership_id, attempt in open_claims:
        claim = await _reload(session, claim_id)
        if (
            claim is None
            or claim.verification not in {Verification.UNVERIFIED, Verification.DEBATED}
            or claim.consensus_closed_at is not None
            or claim.consensus_attempt != attempt
        ):
            continue
        agrees = policy.corroborates(update, claim, settings)
        vote = ConsensusVote.AGREE if agrees else ConsensusVote.REJECT
        counter = StatusUpdate.consensus_agree if agrees else StatusUpdate.consensus_reject
        # CR-15: the vote row and the counter bump are one unit; unless both rowcounts are 1 the
        # nested SAVEPOINT rolls back (no vote row without a count, no count without a row)
        try:
            async with session.begin_nested():
                cast_vote = await session.execute(
                    sa.update(StatusValidator)
                    .where(
                        StatusValidator.status_update_id == claim_id,
                        StatusValidator.attempt == attempt,
                        StatusValidator.membership_id == membership_id,
                        StatusValidator.vote.is_(None),
                        StatusValidator.skipped_at.is_(None),
                    )
                    .values(vote=vote, voted_at=now, attestation_status_id=update.id)
                    .execution_options(synchronize_session=False)
                )
                if _rowcount(cast_vote) != 1:
                    raise _VoteNotCounted  # an interleaved publish wrote this seat first (S3)
                bumped = await session.execute(
                    sa.update(StatusUpdate)
                    .where(
                        StatusUpdate.id == claim_id,
                        StatusUpdate.consensus_attempt == attempt,
                        StatusUpdate.consensus_closed_at.is_(None),
                    )
                    .values({counter.key: counter + 1})
                    .execution_options(synchronize_session=False)
                )
                if _rowcount(bumped) != 1:
                    raise _VoteNotCounted  # the attempt moved on / closed meanwhile (B-2)
        except _VoteNotCounted:
            continue
        fresh = await _reload(session, claim_id)
        if fresh is None:  # pragma: no cover - the claim cannot vanish inside the SAVEPOINT
            continue
        decision = await _finalise(session, fresh, attestation=update, now=now)
        if decision is not None:
            decisions.append(decision)
    return decisions


async def _try_inherit(
    session: AsyncSession, update: StatusUpdate, *, now: datetime, settings: Settings
) -> _Decision | None:
    """§18.3.2 step 2: `update` inherits the corroboration of the newest other update on its
    `(queue, platform)` when `policy.can_inherit` allows it (another user, corroborated,
    undisputed, undisputed in-window root, agreeing values). No snapshot, no round."""
    prev = (
        await session.execute(
            sa.select(StatusUpdate)
            .where(
                StatusUpdate.queue_id == update.queue_id,
                StatusUpdate.platform == update.platform,
                StatusUpdate.id != update.id,
            )
            .order_by(StatusUpdate.observed_at.desc(), StatusUpdate.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if prev is None or prev.user_id == update.user_id:
        return None
    root = (
        await session.get(StatusUpdate, prev.consensus_root_status_id, populate_existing=True)
        if prev.consensus_root_status_id is not None
        else None
    )
    if not policy.can_inherit(
        update,
        prev,
        root,
        window_seconds=settings.corroboration_window_seconds,
        settings=settings,
    ):
        return None
    assert root is not None  # noqa: S101  # can_inherit is False without a root
    update.verification = Verification.CORROBORATED
    update.consensus_decided_by = ConsensusDecidedBy.INHERITANCE
    update.corroborated_by_status_id = prev.id
    update.consensus_root_status_id = root.id
    update.consensus_decided_at = now
    return _Decision(
        status_update_id=update.id,
        outcome=Verification.CORROBORATED.value,
        decided_by=ConsensusDecidedBy.INHERITANCE.value,
        agree=0,
        reject=0,
        validators=0,
        required=0,
        queue_id=update.queue_id,
    )


def _value_band(price: int, tolerance_pct: int) -> tuple[int, int]:
    """A superset of the prices `policy.same_value` accepts around `price` (§18.11.12 item 1):
    `hi = p + max(1, p * tol // 100)`, `lo = min(p - 1, ceil(p * 100 / (100 + tol)))`."""
    hi = price + max(1, price * tolerance_pct // 100)
    lo = min(price - 1, -(-price * 100 // (100 + tolerance_pct)))
    return max(lo, 0), hi


async def _arc_offset(session: AsyncSession, update: StatusUpdate, *, settings: Settings) -> str:
    """Where the new claim's validator arc starts (§18.3.2 step 3, §18.11.12 item 1): normally
    `validator_offset(update.id)`; a claim with the same value (`policy.same_value`) as an earlier
    `rejected` or finally `debated` (closed) claim **of the same proposer** in the same queue, on
    any platform, within `W`, reuses the arc of the **oldest** such claim. The value band is
    filtered in SQL (currency, stock state, price between `lo` and `hi`), then `same_value` is
    checked exactly in Python, oldest first, with no row cap. Pruned claims fall back to
    `update.id`."""
    window = timedelta(seconds=settings.corroboration_window_seconds)
    where = [
        StatusUpdate.queue_id == update.queue_id,
        StatusUpdate.user_id == update.user_id,
        StatusUpdate.id != update.id,
        sa.or_(
            StatusUpdate.verification == Verification.REJECTED,
            sa.and_(
                StatusUpdate.verification == Verification.DEBATED,
                StatusUpdate.consensus_closed_at.is_not(None),
            ),
        ),
        StatusUpdate.observed_at >= update.observed_at - window,
        StatusUpdate.in_stock.is_(update.in_stock),
        (
            StatusUpdate.currency.is_(None)
            if update.currency is None
            else StatusUpdate.currency == update.currency
        ),
    ]
    if update.price_minor is None:
        where.append(StatusUpdate.price_minor.is_(None))
    else:
        low, high = _value_band(update.price_minor, settings.corroboration_tolerance_pct)
        where.append(StatusUpdate.price_minor.between(low, high))
    refused = (
        (
            await session.execute(
                sa.select(StatusUpdate)
                .where(*where)
                .order_by(StatusUpdate.observed_at, StatusUpdate.id)
            )
        )
        .scalars()
        .all()
    )
    for old in refused:
        if policy.same_value(update, old, settings):
            return policy.validator_offset(old.id)
    return policy.validator_offset(update.id)


async def _snapshot_validators(
    session: AsyncSession, update: StatusUpdate, *, now: datetime, settings: Settings
) -> int:
    """§18.3.2 step 3: seat the claim's validators (attempt 1) and record `v` / `required`
    (`consensus_rules.select_validators`). Returns `v`."""
    chosen = await consensus_rules.select_validators(
        session,
        update,
        offset=await _arc_offset(session, update, settings=settings),
        now=now,
        settings=settings,
    )
    consensus_rules.seat_validators(session, update.id, chosen, attempt=1, now=now)
    update.consensus_validators = len(chosen)
    update.consensus_required = policy.consensus_required(len(chosen), settings)
    await session.flush()
    return len(chosen)


async def _consensus_on_publish(
    session: AsyncSession, update: StatusUpdate, *, now: datetime, settings: Settings
) -> list[_Decision]:
    """The three consensus steps of §18.3.2, in order, for the new update `update`."""
    decisions = await _cast_votes(session, update, now=now, settings=settings)
    refreshed = await _reload(session, update.id)
    if refreshed is not None and refreshed.verification == Verification.CORROBORATED:
        return decisions  # step 1 flipped `update` itself: it agreed with a claim that decided
    inherited = await _try_inherit(session, update, now=now, settings=settings)
    if inherited is not None:
        decisions.append(inherited)
        return decisions
    await _snapshot_validators(session, update, now=now, settings=settings)
    return decisions


async def _rotate_after_publish(  # noqa: PLR0912, PLR0915  # round / debates / deferred slot
    session: AsyncSession,
    *,
    queue: TaskQueue,
    publisher_user_id: str,
    update: StatusUpdate,
    debated_ids: Sequence[str],
    now: datetime,
    settings: Settings,
) -> tuple[bool, list[consensus_rules.LogRecord]]:
    """The queue transition after a successful publish (§3.8, §18.3.5) — the single coupling
    point to the rotation module (`guarded_queue_update`). Returns whether the
    `rotation_version` guard held, and the log records of any re-verification.

    Back to IDLE with no assignee. The round target is the pointed-at claim on a verification
    turn, else the new update itself (a regular turn may start a round for its own claim; a
    verification-turn publish never starts one). On a verification turn a validator that
    published another platform loses its seat (`skipped_at`, S16). The round continues iff
    `policy.round_continues` holds for the (freshly read) target and an eligible un-voted,
    un-skipped validator of its current attempt is left (B1): the next check is due after
    `min(interval, VERIFICATION_RECHECK_SECONDS)`; otherwise the normal interval.

    Debates (§18.11.1): `debated_ids` are claims this publish split exactly in half; a round that
    ends because its attempt is exhausted with exactly half agreeing is one too. The newest gets
    the re-verification (a fresh attempt) when the pointer is free or already its own; the others
    close as `busy`. A started re-verification takes the pointer in the same guarded update.
    """
    pointer = queue.pending_verification_status_id
    was_verification_turn = pointer is not None
    interval = queue.check_interval_seconds
    freshness = policy.freshness_seconds(interval, queue.lease_seconds, settings)
    target: StatusUpdate | None
    if was_verification_turn:
        assert pointer is not None  # noqa: S101
        # Only the current attempt's row can still be un-voted and un-skipped (an attempt change
        # skips the old rows), so no attempt filter is needed here.
        await session.execute(
            sa.update(StatusValidator)
            .where(
                StatusValidator.status_update_id == pointer,
                StatusValidator.user_id == publisher_user_id,
                StatusValidator.vote.is_(None),
                StatusValidator.skipped_at.is_(None),
            )
            .values(skipped_at=now)
            .execution_options(synchronize_session=False)
        )
        target = await _reload(session, pointer)
    else:
        target = await _reload(session, update.id)
    continues = (
        target is not None
        and policy.round_continues(
            target,
            now=now,
            freshness_seconds=freshness,
            window_seconds=settings.corroboration_window_seconds,
        )
        and await consensus_rules.has_open_validator(session, target, now=now, settings=settings)
    )
    candidates = list(debated_ids)
    if (
        not continues
        and target is not None
        and target.id not in candidates
        and consensus_rules.wants_reverification(target)
    ):
        candidates.append(target.id)  # its attempt ended (exhausted / stale / disputed)
    own_round = continues and target is not None and not was_verification_turn
    pointer_after = target.id if continues and target is not None else None
    updates: dict[str, Any] = {
        "current_assignee_id": None,
        "lease_expires_at": None,
        "assigned_at": None,
        "worker_state": WorkerState.IDLE,
        "next_check_due_at": (
            policy.recheck_due_at(now, interval, settings)
            if continues
            else now + timedelta(seconds=interval)
        ),
        "pending_verification_status_id": pointer_after,
    }
    if own_round and target is not None:
        updates["last_round_status_id"] = target.id
    logs: list[consensus_rules.LogRecord] = []
    slot = queue.deferred_round_status_id
    debated: list[StatusUpdate] = []
    for claim_id in candidates:
        claim = await _reload(session, claim_id)
        if claim is not None and consensus_rules.is_open(claim):
            debated.append(claim)
    debated.sort(key=lambda c: (to_aware_utc(c.observed_at), c.id), reverse=True)
    slot_args: dict[str, Any] = {"settings": settings, "now": now, "freshness_seconds": freshness}
    for rank, claim in enumerate(debated):
        if rank > 0:  # a non-newest debate of one publish: displaced by the newer one
            closed = await consensus_rules.reverify_or_close(session, claim, busy=True, **slot_args)
            logs.extend(closed.logs)
            continue
        if pointer_after is None or own_round:
            # §18.11.12 item 3: the debated claim takes the pointer; this publish's own new round
            # (if it had one) waits in the deferred slot
            outcome = await consensus_rules.reverify_or_close(
                session, claim, busy=False, **slot_args
            )
            logs.extend(outcome.logs)
            if outcome.started:
                if own_round and target is not None:
                    slot, offered = await consensus_rules.offer_slot(
                        session, slot, target, **slot_args
                    )
                    logs.extend(offered)
                pointer_after = claim.id
                updates["pending_verification_status_id"] = claim.id
                updates["last_round_status_id"] = claim.id
                updates["next_check_due_at"] = policy.recheck_due_at(now, interval, settings)
        else:  # another claim's round continues: the debated claim waits in the slot
            await consensus_rules.mark_debated(session, claim, now=now)
            waiting = await _reload(session, claim.id) or claim
            slot, offered = await consensus_rules.offer_slot(session, slot, waiting, **slot_args)
            logs.extend(offered)
    if pointer_after is None and slot is not None:
        taken, taken_logs = await consensus_rules.take_deferred(session, slot, **slot_args)
        logs.extend(taken_logs)
        slot = None
        if taken is not None:
            pointer_after = taken
            updates["pending_verification_status_id"] = taken
            updates["last_round_status_id"] = taken
            updates["next_check_due_at"] = policy.recheck_due_at(now, interval, settings)
    updates["deferred_round_status_id"] = slot
    held = await state_machine.guarded_queue_update(session, queue, updates)
    return held, logs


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


async def _publish_new(  # noqa: PLR0912  # the publish SAVEPOINT (insert, consensus, exits, rotation)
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
    left_ids: list[str] = []

    try:
        # The INSERT is the SAVEPOINT's first statement on purpose: it takes the write
        # lock before any read inside the unit (no snapshot-upgrade failures on SQLite).
        async with session.begin_nested():
            session.add(update)
            await session.flush()
            decisions = await _consensus_on_publish(session, update, now=moment, settings=settings)
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == membership_id)
                .values(**membership_updates)
                .execution_options(synchronize_session="fetch")
            )
            # §19.2 step 4: corroborated evidence ends every watch whose goal it meets, inside the
            # same SAVEPOINT as the insert, so a lost rotation guard rolls the exits back too.
            left_ids = await _goal_met_exits(session, update.id, now=moment, settings=settings)
            held, round_logs = await _rotate_after_publish(
                session,
                queue=fresh_queue,
                publisher_user_id=user_id,
                update=update,
                debated_ids=[
                    d.status_update_id for d in decisions if d.outcome == Verification.DEBATED.value
                ],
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
    if left_ids:
        logger.info(
            "membership.goal_met_left",
            extra={
                "queue_id": queue_id,
                "status_update_id": update.id,
                "count": len(left_ids),
                "membership_ids": left_ids[:20],
            },
        )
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
    for decision in decisions:
        if decision.outcome == Verification.DEBATED.value:
            continue  # logged by the re-verification step (`round_logs`)
        logger.info(
            "status.consensus_decided",
            extra={
                "queue_id": decision.queue_id,
                "status_update_id": decision.status_update_id,
                "outcome": decision.outcome,
                "decided_by": decision.decided_by,
                "agree": decision.agree,
                "reject": decision.reject,
                "validators": decision.validators,
                "required": decision.required,
            },
        )
    for record in round_logs:
        logger.info(record.event, extra=record.extra)
    return PublishResult(update, replayed=False, left_membership_ids=tuple(left_ids))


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


async def _agreeing_run_rows(
    session: AsyncSession,
    *,
    queue_id: str,
    platforms: Sequence[str],
    since: datetime,
    per_platform: int,
) -> list[StatusUpdate]:
    """The newest `per_platform` updates (observed at or after `since`) of each of `platforms`
    (§18.13.3): one window-function query over `ix_status_updates_queue_id_platform_observed_at`.
    Read-only; rows beyond the bound are simply not considered (the safe, `unverified` side)."""
    ranked = (
        sa.select(
            StatusUpdate.id.label("id"),
            sa.func.row_number()
            .over(
                partition_by=StatusUpdate.platform,
                order_by=(StatusUpdate.observed_at.desc(), StatusUpdate.id.desc()),
            )
            .label("rn"),
        )
        .where(
            StatusUpdate.queue_id == queue_id,
            StatusUpdate.platform.in_(list(platforms)),
            StatusUpdate.observed_at >= since,
        )
        .subquery()
    )
    stmt = (
        sa.select(StatusUpdate)
        .join(ranked, ranked.c.id == StatusUpdate.id)
        .where(ranked.c.rn <= per_platform)
        .order_by(StatusUpdate.platform, StatusUpdate.observed_at.desc(), StatusUpdate.id.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def disputed_root_ids(session: AsyncSession, updates: Iterable[StatusUpdate]) -> set[str]:
    """The quorum roots (S2) that `updates` rest on (attestation / inheritance) and that have
    been disputed since: one batched primary-key lookup over the roots of `updates` (bounded by
    the caller: the newest rows, plus the agreeing-run rows of `evaluate_goal`, §18.13). An
    update resting on such a root reads `root_disputed` and is `unverified` for goals."""
    roots = {
        u.consensus_root_status_id
        for u in updates
        if u.consensus_decided_by
        in {ConsensusDecidedBy.ATTESTATION, ConsensusDecidedBy.INHERITANCE}
        and u.consensus_root_status_id is not None
    }
    if not roots:
        return set()
    stmt = sa.select(StatusUpdate.id).where(
        StatusUpdate.id.in_(roots), StatusUpdate.disputed_at.is_not(None)
    )
    return set((await session.execute(stmt)).scalars().all())


async def _goal_met_exits(
    session: AsyncSession, status_update_id: str, *, now: datetime, settings: Settings
) -> list[str]:
    """The goal-met exit of §19.2 for the update `status_update_id` (reloaded, so its verification
    is the one this publish's consensus step left). Returns the membership ids that left."""
    update = await _reload(session, status_update_id)
    if update is None:  # pragma: no cover - the insert is in this SAVEPOINT
        return []
    disputed = await disputed_root_ids(session, [update])
    return await membership_service.exit_goal_met(
        session,
        queue_id=update.queue_id,
        update=update,
        root_disputed=policy.rests_on_disputed_root(update, disputed),
        now=now,
        settings=settings,
    )


async def evaluate_goal(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    membership: Membership | None,
    reader_user_id: str,
    now: datetime | None = None,
    settings: Settings | None = None,
    count_own_claims: bool = True,
    include_goal_met_left: bool = False,
) -> GoalEvaluation:
    """Per-reader goal evaluation over the queue's latest-per-platform updates (§3.6, §18.13).

    All rules live in `policy.evaluate_goal`; this only loads the evidence
    (at most `LATEST_BY_PLATFORM_MAX` platforms, plus, for a platform whose newest update reads
    `unverified` for this reader, its newest `CORROBORATION_SCAN_LIMIT + 1` fresh updates so the
    agreeing run can keep an earlier trusted row as the evidence, INV-12) and the freshness bound
    (`STATUS_FRESHNESS_INTERVALS * interval + lease` of the queue's *effective*
    parameters). `membership=None` (or an inactive membership) is a non-member reader:
    `not_a_member`, `reached=None`. `reached` is `True` only for a fresh, undisputed,
    in-stock update that is corroborated by another user or was published by the
    reader's own account. Read-only.
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    reader = (
        membership
        if membership is not None
        and _reads_as_member(membership, include_goal_met_left=include_goal_met_left)
        else None
    )
    rows = await _latest_per_platform_rows(
        session, queue_id=queue.id, limit=settings.latest_by_platform_max
    )
    freshness = policy.freshness_seconds(
        queue.check_interval_seconds, queue.lease_seconds, settings
    )
    fresh = [
        u
        for u in policy.latest_by_platform(rows)
        if (moment - to_aware_utc(u.observed_at)).total_seconds() <= freshness
    ]
    disputed_roots = await disputed_root_ids(session, fresh)
    evidence_rows: list[StatusUpdate] = list(rows)
    if reader is not None:
        # §18.13: a platform whose newest row reads `unverified` for this reader may still be
        # `met` through an older row of its agreeing run, so load those rows (one query) and the
        # disputed roots they rest on (S2: the pure function only knows the ids it is given).
        run_platforms = [
            u.platform
            for u in fresh
            if policy.needs_agreeing_run(
                reader,
                u,
                reader_user_id=reader_user_id,
                disputed_root_ids=disputed_roots,
                count_own_claims=count_own_claims,
            )
        ]
        if run_platforms:
            extra = await _agreeing_run_rows(
                session,
                queue_id=queue.id,
                platforms=run_platforms,
                since=moment - timedelta(seconds=freshness),
                per_platform=settings.corroboration_scan_limit + 1,
            )
            disputed_roots |= await disputed_root_ids(session, extra)
            evidence_rows.extend(extra)
    result = policy.evaluate_goal(
        reader,
        evidence_rows,
        reader_user_id=reader_user_id,
        now=moment,
        freshness_seconds=freshness,
        settings=settings,
        disputed_root_ids=disputed_roots,
        count_own_claims=count_own_claims,
    )
    return GoalEvaluation(result.reached, result.status, result.evidence_status_id, fresh)


def _reads_as_member(membership: Membership, *, include_goal_met_left: bool) -> bool:
    """An active member, or (when asked) a member the goal-met exit removed: its goal is still
    evaluated so the agent learns the outcome (§19.4). Any other inactive row is `not_a_member`."""
    if membership.active:
        return True
    return include_goal_met_left and membership.left_reason == LeftReason.GOAL_MET


async def _goal_met_evidence(
    session: AsyncSession,
    queue: TaskQueue,
    membership: Membership,
    *,
    now: datetime,
    settings: Settings,
) -> StatusUpdate | None:
    """The corroborated update that meets `membership`'s goal right now, or `None` (§19.3)."""
    if not settings.goal_met_auto_leave or not membership.active:
        return None
    evaluation = await evaluate_goal(
        session,
        queue=queue,
        membership=membership,
        reader_user_id=membership.user_id,
        now=now,
        settings=settings,
        count_own_claims=False,
    )
    if evaluation.status != GoalStatus.MET or evaluation.evidence_status_id is None:
        return None
    return await _reload(session, evaluation.evidence_status_id)


async def exit_member_if_goal_met(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    membership: Membership,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> bool:
    """Join / set-goal check (DESIGN_ADDENDUM §19.3): if `membership`'s goal is already met by
    **corroborated**, fresh, undisputed evidence, leave the queue the same way a publish would, so
    the agent learns the deal is live in one call. Commits when it leaves; returns whether it did.

    An own unverified claim never triggers it (`count_own_claims=False`). A member that holds the
    current lease hands the turn on without a miss, also with a round pending: no miss; the leaver's
    open validator seat is skipped and the round continues or ends (T219-9).
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    evidence = await _goal_met_evidence(session, queue, membership, now=moment, settings=settings)
    if evidence is None:
        return False
    queue_id = queue.id
    membership_id = membership.id
    queue_now = await session.get(TaskQueue, queue_id, populate_existing=True)
    if queue_now is None:  # pragma: no cover - the caller holds the queue
        return False
    was_assignee = (
        queue_now.worker_state == WorkerState.ASSIGNED
        and queue_now.current_assignee_id == membership_id
    )
    left = await membership_service.exit_goal_met(
        session,
        queue_id=queue_id,
        update=evidence,
        root_disputed=False,  # MET is never reached through a disputed root
        now=moment,
        settings=settings,
        membership_ids=[membership_id],  # only the caller: other members read their own goal
    )
    if membership_id not in left:  # pragma: no cover - the filter matches what evaluate_goal met
        await session.rollback()
        return False
    if was_assignee and not await _release_lease(
        session, queue_now, membership_id=membership_id, settings=settings, now=moment
    ):
        await session.rollback()
        return False
    await session.commit()
    logger.info(
        "membership.goal_met_left",
        extra={
            "queue_id": queue_id,
            "status_update_id": evidence.id,
            "count": len(left),
            "membership_ids": left[:20],
        },
    )
    return True


async def _release_lease(
    session: AsyncSession,
    queue: TaskQueue,
    *,
    membership_id: str,
    settings: Settings,
    now: datetime,
) -> bool:
    """Hand the turn of a queue whose assignee just left by goal-met exit (§19.3). The queue goes
    back to IDLE due now and rotation picks the next member at once, with no miss. A verification
    round that is pending stays pending: the leaver's open validator seat is skipped (it has left)
    and the round continues with the rest, or ends, as `_reassign` decides (T219-9: the plan says
    no miss for a goal-met exit, so the vacate rule is not applied). Returns whether the rotation
    guard held."""
    if queue.pending_verification_status_id is not None:
        await session.execute(
            sa.update(StatusValidator)
            .where(
                StatusValidator.status_update_id == queue.pending_verification_status_id,
                StatusValidator.membership_id == membership_id,
                StatusValidator.vote.is_(None),
                StatusValidator.skipped_at.is_(None),
            )
            .values(skipped_at=now)
        )
    held = await state_machine.guarded_queue_update(
        session,
        queue,
        {
            "worker_state": WorkerState.IDLE,
            "current_assignee_id": None,
            "lease_expires_at": None,
            "assigned_at": None,
            "next_check_due_at": now,
        },
    )
    if not held:
        return False
    fresh = await session.get(TaskQueue, queue.id, populate_existing=True)
    if fresh is not None:
        await state_machine.advance_rotation(session, fresh, settings=settings, now=now)
    return True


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
