"""Background webhook delivery worker (ARCHITECTURE §14.3; DESIGN_ADDENDUM §6.2-§6.4).

`start(sessionmaker)` returns a handle with ``async stop()`` (mirrors `rotation.tick.start`);
the transport wires it into the app lifespan and calls the module-level `wake()` after a
publish or a flag that set `disputed` (after commit) so deliveries go out at once instead
of waiting for the next poll.

Each loop iteration (every `poll_interval`, on `wake()`, or when an attempt finishes):
1. **Marker-driven fan-out** - `sender.fan_out_pending` creates delivery rows for status
   updates whose `fanned_out_at` / `dispute_fanned_out_at` marker is unset. Fan-out never
   happens inside the publish request (BL-11).
2. **Claim** as many due rows (`PENDING`, or `DELIVERING` whose claim lease expired after a
   crash) as there are free slots (`WEBHOOK_WORKER_CONCURRENCY`) with a *conditional*
   UPDATE (`... WHERE id=? AND state IN (...) AND next_retry_at <= now`) that bumps
   `attempts`, stamps `last_attempt_at` and pushes `next_retry_at` to the lease end.
   Exactly one worker sees ``rowcount == 1`` for a row, so two workers can never
   double-send (DB-agnostic; no row locks needed).
3. **Deliver** each claimed row as its own task (a slow receiver never blocks a pass):
   re-check subscription / membership / agent, compute the recipient's own goal
   evaluation *now*, sign, run the SSRF guard on the current DNS answer, POST to the
   pinned IP.
4. **Record** the outcome with a guarded UPDATE (`state='DELIVERING' AND attempts=<claimed>`):
   `DELIVERED`; or back to `PENDING` with exponential backoff + jitter; or `FAILED` once
   `max_attempts` is exhausted. Consecutive failures feed a per-subscription circuit
   breaker.

Delivery is at-least-once (see `sender`); the `delivery_id` in every body is the receiver's
dedupe nonce. Transport-agnostic: no FastAPI imports.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, cast

import httpx
import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import health
from agentboard.config import Settings, get_settings
from agentboard.db import utcnow
from agentboard.models import (
    Agent,
    LeftReason,
    Membership,
    StatusUpdate,
    TaskQueue,
    WebhookDelivery,
    WebhookDeliveryState,
    WebhookEventType,
    WebhookSubscription,
)
from agentboard.rotation.consensus import register_reveal_waker
from agentboard.security.events import log_event
from agentboard.services import status_service
from agentboard.webhooks.sender import (
    TOTAL_TIMEOUT_MULTIPLIER,
    Recipient,
    SendOutcome,
    build_event,
    fan_out_pending,
    post_signed,
    redact,
    serialize_body,
)
from agentboard.webhooks.signer import (
    SecretDecryptionError,
    SecretEncryptionNotConfigured,
    WebhookError,
    decrypt_secret,
)
from agentboard.webhooks.ssrf_guard import Resolver

logger = logging.getLogger("agentboard.webhooks.worker")

#: Loop name in `health.get_loop_status()` (T-132).
LOOP_NAME: Final = "webhook_worker"

__all__ = [
    "WebhookWorker",
    "backoff_seconds",
    "claim_due",
    "run_worker_once",
    "start",
    "wake",
]

POLL_INTERVAL_SECONDS: Final = 2.0
#: Upper bound on rows claimed by one `run_worker_once` pass.
BATCH_SIZE: Final = 50
#: Seconds to wait after the Nth failed attempt (§14.3: 10s, 30s, 2m, 10m, 1h); attempts
#: past the table reuse the last step.
BACKOFF_SCHEDULE_SECONDS: Final = (10, 30, 120, 600, 3600)
JITTER_FRACTION: Final = 0.2
#: Extra seconds a claim stays valid beyond the attempt's own total deadline.
CLAIM_LEASE_SLACK_SECONDS: Final = 30
#: Error tokens that are operator misconfiguration, not receiver failures: they do not
#: count towards the circuit breaker.
_NOT_THE_RECEIVERS_FAULT: Final = frozenset(
    {SecretDecryptionError.__name__, SecretEncryptionNotConfigured.__name__}
)

_State = WebhookDeliveryState
_CLAIMABLE: Final = (_State.PENDING, _State.DELIVERING)


def backoff_seconds(attempts_made: int, rand: float) -> float:
    """Delay before the next attempt, after `attempts_made` (>= 1) failed attempts.

    `rand` in ``[0, 1)`` drives symmetric ±`JITTER_FRACTION` jitter around the schedule
    step (injectable so tests are deterministic).
    """
    step = BACKOFF_SCHEDULE_SECONDS[
        min(max(attempts_made, 1) - 1, len(BACKOFF_SCHEDULE_SECONDS) - 1)
    ]
    return step * (1.0 + JITTER_FRACTION * (2.0 * rand - 1.0))


def _system_rand() -> float:
    return secrets.SystemRandom().random()


def _lease_seconds(settings: Settings) -> float:
    return (
        float(settings.webhook_timeout_seconds) * TOTAL_TIMEOUT_MULTIPLIER
        + CLAIM_LEASE_SLACK_SECONDS
    )


def _due_clause(now: datetime) -> sa.ColumnElement[bool]:
    return sa.and_(
        WebhookDelivery.state.in_(_CLAIMABLE),
        sa.or_(WebhookDelivery.next_retry_at.is_(None), WebhookDelivery.next_retry_at <= now),
    )


async def claim_due(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    now: datetime,
    lease_seconds: float,
    limit: int = BATCH_SIZE,
) -> list[str]:
    """Atomically claim up to `limit` due deliveries; return the ids **this caller** won.

    The claim UPDATE re-checks the due condition, so of any number of concurrent callers
    exactly one gets ``rowcount == 1`` per row. `attempts` is incremented at claim time
    (a crash mid-send still counts as an attempt, so a poison row cannot loop forever) and
    `last_attempt_at` is stamped (F-1).
    """
    lease_until = now + timedelta(seconds=lease_seconds)
    won: list[str] = []
    async with sessionmaker() as session:
        ids = list(
            (
                await session.execute(
                    sa.select(WebhookDelivery.id)
                    .where(_due_clause(now))
                    .order_by(WebhookDelivery.next_retry_at, WebhookDelivery.id)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        for delivery_id in ids:
            result = await session.execute(
                sa.update(WebhookDelivery)
                .where(WebhookDelivery.id == delivery_id, _due_clause(now))
                .values(
                    state=_State.DELIVERING,
                    attempts=WebhookDelivery.attempts + 1,
                    last_attempt_at=now,
                    next_retry_at=lease_until,
                )
                .execution_options(synchronize_session=False)
            )
            if cast("CursorResult[Any]", result).rowcount == 1:
                won.append(delivery_id)
        await session.commit()
    return won


async def _finalize(
    sessionmaker: async_sessionmaker[AsyncSession],
    delivery_id: str,
    claimed_attempts: int,
    **values: Any,
) -> bool:
    """Record an outcome only if we still own the claim (`DELIVERING`, same attempt no.)."""
    async with sessionmaker() as session:
        result = await session.execute(
            sa.update(WebhookDelivery)
            .where(
                WebhookDelivery.id == delivery_id,
                WebhookDelivery.state == _State.DELIVERING,
                WebhookDelivery.attempts == claimed_attempts,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        await session.commit()
    return cast("CursorResult[Any]", result).rowcount == 1


@dataclass(frozen=True, slots=True)
class _Snapshot:
    """Everything needed for one attempt, read up-front so no DB session/connection is
    held open across the network call."""

    delivery: WebhookDelivery
    subscription: WebhookSubscription | None
    membership_active: bool
    agent_disabled: bool
    status_update: StatusUpdate | None
    recipient: Recipient | None
    observed_age_seconds: int
    root_disputed: bool = False
    #: WP-B: the claim's counters are derived from a batch answer that is still sealed (the payload
    #: shows `0` and `votes_sealed`).
    votes_sealed: bool = False
    #: A `goal_met` delivery whose membership the goal-met exit removed (DESIGN_ADDENDUM §19.4): the
    #: send is allowed although the subscription and membership are inactive.
    goal_met_exit: bool = False


async def _load(
    sessionmaker: async_sessionmaker[AsyncSession],
    delivery_id: str,
    *,
    settings: Settings,
    now: datetime,
) -> _Snapshot | None:
    """Load the delivery with the rows the send-time checks need, and - when the delivery
    is still eligible - the recipient's own goal evaluation as of `now` (§6.3)."""
    async with sessionmaker() as session:
        delivery = await session.get(WebhookDelivery, delivery_id)
        if delivery is None or delivery.state != _State.DELIVERING:
            return None
        subscription = await session.get(WebhookSubscription, delivery.subscription_id)
        membership = (
            await session.get(Membership, subscription.membership_id) if subscription else None
        )
        agent = await session.get(Agent, membership.agent_id) if membership else None
        status_update = await session.get(StatusUpdate, delivery.status_update_id)
        membership_active = bool(membership and membership.active)
        agent_disabled = bool(agent and agent.disabled)
        recipient: Recipient | None = None
        age = 0
        root_disputed = False
        votes_sealed = False
        goal_met_exit = (
            delivery.event_type == WebhookEventType.GOAL_MET
            and subscription is not None
            and membership is not None
            and status_update is not None
            and subscription.disabled_reason == "goal_met"
            and membership.left_reason == LeftReason.GOAL_MET
            and membership.goal_met_status_id == status_update.id
        )
        if goal_met_exit:
            assert membership is not None  # noqa: S101  # narrowed by goal_met_exit
            assert status_update is not None  # noqa: S101  # narrowed by goal_met_exit
            recipient = Recipient(
                True,
                "met",
                membership.goal_met_status_id,
                left_reason=LeftReason.GOAL_MET.value,
            )
            age = status_service.observed_age_seconds(status_update, now)
        elif (
            subscription is not None
            and subscription.active
            and membership is not None
            and membership_active
            and not agent_disabled
            and status_update is not None
        ):
            queue = await session.get(TaskQueue, status_update.queue_id)
            if queue is not None:
                goal = await status_service.evaluate_goal(
                    session,
                    queue=queue,
                    membership=membership,
                    reader_user_id=membership.user_id,
                    now=now,
                    settings=settings,
                    hide_sealed=True,  # WP-B: the recipient's own, reader-facing evaluation
                )
                recipient = Recipient(goal.reached, goal.status.value, goal.evidence_status_id)
                votes_sealed = settings.consensus_seal_batches and (
                    status_update.id
                    in await status_service.sealed_vote_claim_ids(session, [status_update], now=now)
                )
                age = status_service.observed_age_seconds(status_update, now)
                root_disputed = bool(
                    await status_service.disputed_root_ids(session, [status_update])
                )
        return _Snapshot(
            delivery=delivery,
            subscription=subscription,
            membership_active=membership_active,
            agent_disabled=agent_disabled,
            status_update=status_update,
            recipient=recipient,
            observed_age_seconds=age,
            root_disputed=root_disputed,
            votes_sealed=votes_sealed,
            goal_met_exit=goal_met_exit,
        )


async def _fail_permanently(
    sessionmaker: async_sessionmaker[AsyncSession],
    snap: _Snapshot,
    error: str,
) -> None:
    await _finalize(
        sessionmaker,
        snap.delivery.id,
        snap.delivery.attempts,
        state=_State.FAILED,
        last_error=error,
        next_retry_at=None,
    )
    logger.warning(
        "webhook.delivery_failed_permanently",
        extra={"delivery_id": snap.delivery.id, "error": error},
    )


async def _record_subscription_outcome(
    sessionmaker: async_sessionmaker[AsyncSession],
    subscription_id: str,
    *,
    ok: bool,
    settings: Settings,
) -> None:
    """Circuit breaker (§6.2): +1 `consecutive_failures` per failed attempt, reset on
    success; at `WEBHOOK_CIRCUIT_BREAKER_FAILURES` the subscription is deactivated
    (`disabled_reason="circuit_open"`). Its pending deliveries then fail at send time with
    `SubscriptionInactive`; the member re-enables it by registering the webhook again."""
    async with sessionmaker() as session:
        if ok:
            await session.execute(
                sa.update(WebhookSubscription)
                .where(
                    WebhookSubscription.id == subscription_id,
                    WebhookSubscription.consecutive_failures != 0,
                )
                .values(consecutive_failures=0)
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            return
        await session.execute(
            sa.update(WebhookSubscription)
            .where(WebhookSubscription.id == subscription_id)
            .values(consecutive_failures=WebhookSubscription.consecutive_failures + 1)
            .execution_options(synchronize_session=False)
        )
        failures = (
            await session.execute(
                sa.select(WebhookSubscription.consecutive_failures).where(
                    WebhookSubscription.id == subscription_id
                )
            )
        ).scalar_one_or_none()
        opened = False
        if failures is not None and failures >= settings.webhook_circuit_breaker_failures:
            result = await session.execute(
                sa.update(WebhookSubscription)
                .where(
                    WebhookSubscription.id == subscription_id, WebhookSubscription.active.is_(True)
                )
                .values(active=False, disabled_reason="circuit_open")
                .execution_options(synchronize_session=False)
            )
            opened = cast("CursorResult[Any]", result).rowcount == 1
        await session.commit()
    if opened:
        log_event(
            "webhook.circuit_open",
            level=logging.WARNING,
            subscription_id=subscription_id,
            consecutive_failures=failures,
        )


def _permanent_failure(snap: _Snapshot) -> str | None:
    """The token of a terminal, send-free failure (§6.4: no delivery to left members, deactivated
    subscriptions or disabled agents), or None when an attempt should be made."""
    delivery = snap.delivery
    subscription = snap.subscription
    if delivery.attempts > delivery.max_attempts:
        return "MaxAttemptsExceeded"
    if subscription is None or snap.status_update is None:
        return "SubscriptionGone"
    if not snap.goal_met_exit and (not subscription.active or not snap.membership_active):
        return "SubscriptionInactive"
    if snap.agent_disabled:
        return "AgentDisabled"
    if snap.recipient is None:  # queue vanished: nothing meaningful to send
        return "SubscriptionGone"
    return None


async def _attempt(
    snap: _Snapshot,
    *,
    settings: Settings,
    resolver: Resolver | None,
    transport: httpx.AsyncBaseTransport | None,
    clock: Callable[[], datetime],
) -> SendOutcome:
    """Decrypt, build the recipient-specific body, sign and POST (pinned). Never raises for
    network/guard/decryption failures."""
    subscription = snap.subscription
    status_update = snap.status_update
    recipient = snap.recipient
    if subscription is None or status_update is None or recipient is None:  # pragma: no cover
        return SendOutcome(False, None, "SubscriptionGone")
    try:
        secret = decrypt_secret(subscription.secret_enc, settings)
    except WebhookError as exc:
        return SendOutcome(False, None, type(exc).__name__)
    timestamp = int(clock().timestamp())
    event = build_event(
        snap.delivery,
        status_update,
        timestamp=timestamp,
        recipient=recipient,
        observed_age_seconds=snap.observed_age_seconds,
        root_disputed=snap.root_disputed,
        votes_sealed=snap.votes_sealed,
        settings=settings,
    )
    return await post_signed(
        url=subscription.url,
        secret=secret,
        body=serialize_body(event),
        delivery_id=snap.delivery.id,
        event=snap.delivery.event_type.value,
        settings=settings,
        resolver=resolver,
        transport=transport,
        timestamp=timestamp,
    )


async def _process(
    sessionmaker: async_sessionmaker[AsyncSession],
    delivery_id: str,
    *,
    settings: Settings,
    resolver: Resolver | None,
    transport: httpx.AsyncBaseTransport | None,
    clock: Callable[[], datetime],
    rand: Callable[[], float],
) -> None:
    snap = await _load(sessionmaker, delivery_id, settings=settings, now=clock())
    if snap is None:
        return
    failure = _permanent_failure(snap)
    if failure is not None:
        await _fail_permanently(sessionmaker, snap, failure)
        return
    subscription = snap.subscription
    assert subscription is not None  # noqa: S101  # narrowed by `_permanent_failure`
    delivery = snap.delivery
    attempts = delivery.attempts

    outcome = await _attempt(
        snap, settings=settings, resolver=resolver, transport=transport, clock=clock
    )
    moment = clock()
    if outcome.ok:
        await _finalize(
            sessionmaker,
            delivery.id,
            attempts,
            state=_State.DELIVERED,
            last_status_code=outcome.status_code,
            last_error=None,
            last_attempt_at=moment,
            next_retry_at=None,
            delivered_at=moment,
        )
        await _record_subscription_outcome(
            sessionmaker, subscription.id, ok=True, settings=settings
        )
        logger.info("webhook.delivered", extra={"delivery_id": delivery.id, "attempts": attempts})
        return

    error = redact(outcome.error or "UnknownError")
    if error not in _NOT_THE_RECEIVERS_FAULT:
        await _record_subscription_outcome(
            sessionmaker, subscription.id, ok=False, settings=settings
        )
    if attempts >= delivery.max_attempts:
        await _finalize(
            sessionmaker,
            delivery.id,
            attempts,
            state=_State.FAILED,
            last_status_code=outcome.status_code,
            last_error=error,
            last_attempt_at=moment,
            next_retry_at=None,
        )
        logger.warning(
            "webhook.delivery_exhausted",
            extra={
                "delivery_id": delivery.id,
                "attempts": attempts,
                "error": error,
                "status": outcome.status_code,
            },
        )
        return
    delay = backoff_seconds(attempts, rand())
    await _finalize(
        sessionmaker,
        delivery.id,
        attempts,
        state=_State.PENDING,
        last_status_code=outcome.status_code,
        last_error=error,
        last_attempt_at=moment,
        next_retry_at=moment + timedelta(seconds=delay),
    )
    logger.info(
        "webhook.delivery_retry_scheduled",
        extra={
            "delivery_id": delivery.id,
            "attempts": attempts,
            "error": error,
            "status": outcome.status_code,
            "retry_in_seconds": round(delay),
        },
    )


async def _process_guarded(
    sessionmaker: async_sessionmaker[AsyncSession],
    delivery_id: str,
    *,
    settings: Settings,
    resolver: Resolver | None,
    transport: httpx.AsyncBaseTransport | None,
    clock: Callable[[], datetime],
    rand: Callable[[], float],
) -> None:
    try:
        await _process(
            sessionmaker,
            delivery_id,
            settings=settings,
            resolver=resolver,
            transport=transport,
            clock=clock,
            rand=rand,
        )
    except Exception:
        # The claim lease expires and the row is retried; never crash the loop.
        logger.exception("webhook.delivery_crashed", extra={"delivery_id": delivery_id})


async def run_worker_once(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    resolver: Resolver | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    now: datetime | None = None,
    rand: Callable[[], float] | None = None,
    concurrency: int | None = None,
    batch_size: int = BATCH_SIZE,
) -> int:
    """One worker pass (marker-driven fan-out, claim, deliver all claimed). Returns rows
    claimed.

    `resolver`, `transport`, `now`, `rand` are test hooks; `now`, when given, is used as
    the clock for fan-out, claiming, signing timestamps, goal evaluation and backoff
    scheduling. The production loop (`start`) does not wait for a pass's slowest attempt.
    """
    settings = settings or get_settings()
    clock: Callable[[], datetime] = (lambda: now) if now is not None else utcnow
    rand_fn = rand or _system_rand

    try:
        async with sessionmaker() as session:
            await fan_out_pending(session, settings=settings, now=clock())
    except Exception:
        logger.exception("webhook.fanout_pass_failed")

    claimed = await claim_due(
        sessionmaker, now=clock(), lease_seconds=_lease_seconds(settings), limit=batch_size
    )
    if not claimed:
        return 0

    semaphore = asyncio.Semaphore(max(1, concurrency or settings.webhook_worker_concurrency))

    async def _one(delivery_id: str) -> None:
        async with semaphore:
            await _process_guarded(
                sessionmaker,
                delivery_id,
                settings=settings,
                resolver=resolver,
                transport=transport,
                clock=clock,
                rand=rand_fn,
            )

    await asyncio.gather(*(_one(delivery_id) for delivery_id in claimed))
    return len(claimed)


async def _worker_loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    poll_interval: float,
    stop_event: asyncio.Event,
    wake_event: asyncio.Event,
) -> None:
    """Continuous pool: at most `WEBHOOK_WORKER_CONCURRENCY` attempts in flight; each
    iteration claims only as many rows as there are free slots and never waits for the
    slowest attempt."""
    in_flight: set[asyncio.Task[None]] = set()

    def _finished(task: asyncio.Task[None]) -> None:
        in_flight.discard(task)
        wake_event.set()  # a slot freed up: look for more work at once

    rand_fn = _system_rand
    failing = False
    try:
        while not stop_event.is_set():
            wake_event.clear()
            wait = poll_interval
            try:
                async with sessionmaker() as session:
                    await fan_out_pending(session, settings=settings)
                free = settings.webhook_worker_concurrency - len(in_flight)
                if free > 0:
                    claimed = await claim_due(
                        sessionmaker,
                        now=utcnow(),
                        lease_seconds=_lease_seconds(settings),
                        limit=free,
                    )
                    for delivery_id in claimed:
                        task = asyncio.create_task(
                            _process_guarded(
                                sessionmaker,
                                delivery_id,
                                settings=settings,
                                resolver=None,
                                transport=None,
                                clock=utcnow,
                                rand=rand_fn,
                            )
                        )
                        in_flight.add(task)
                        task.add_done_callback(_finished)
            except Exception as exc:
                # T-132: traceback only for the first failure of a streak, then back off.
                failing = True
                wait = health.note_failure(
                    LOOP_NAME,
                    exc,
                    logger=logger,
                    event="webhook.worker_pass_failed",
                    base_delay=poll_interval,
                    max_delay=settings.background_backoff_max_seconds,
                )
            else:
                health.note_success(LOOP_NAME, logger=logger, event="webhook.worker_recovered")
                failing = False
            # While failing, ignore `wake()` (every publish calls it) so the back-off holds;
            # `stop()` sets `stop_event` as well, so shutdown stays prompt.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for((stop_event if failing else wake_event).wait(), timeout=wait)
    finally:
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)


class WebhookWorker:
    """Handle returned by `start()`. ``await worker.stop()`` signals the loop to exit and
    awaits the in-flight attempts (call from the app lifespan shutdown path);
    ``worker.wake()`` makes the loop run an iteration now."""

    def __init__(
        self, task: asyncio.Task[None], stop_event: asyncio.Event, wake_event: asyncio.Event
    ) -> None:
        self._task = task
        self._stop_event = stop_event
        self._wake_event = wake_event

    def wake(self) -> None:
        self._wake_event.set()

    async def stop(self) -> None:
        global _active  # noqa: PLW0603  # the explicit process-wide registry (standards §3)
        if _active is self:
            _active = None
        self._stop_event.set()
        self._wake_event.set()
        await self._task


#: The worker started by `start()` (single process, S2); `wake()` pokes it.
_active: WebhookWorker | None = None


def wake() -> None:
    """Ask the running delivery worker to fan out and deliver **now**.

    The transport calls this (cheap, never raises, no-op when no worker runs) after the
    publish / flag transaction has committed. Safe to call from any coroutine on the
    worker's event loop.
    """
    worker = _active
    if worker is not None:
        worker.wake()


def start(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    poll_interval: float = POLL_INTERVAL_SECONDS,
) -> WebhookWorker:
    """Start the background delivery loop as an `asyncio.Task` (single process, S2) and
    register it as the target of `wake()`."""
    global _active  # noqa: PLW0603  # the explicit process-wide registry (standards §3)
    settings = settings or get_settings()
    stop_event = asyncio.Event()
    wake_event = asyncio.Event()
    task = asyncio.create_task(
        _worker_loop(sessionmaker, settings, poll_interval, stop_event, wake_event)
    )
    worker = WebhookWorker(task, stop_event, wake_event)
    _active = worker
    return worker


# Every reveal of a sealed batch answer wakes the worker once its commit is visible (T-235 WP-B).
register_reveal_waker(wake)
