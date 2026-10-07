"""The mail dispatcher (DESIGN_ADDENDUM §18.10.6): a bounded in-process queue and one worker.

Routes `enqueue` a `MailJob` (never blocks, never raises); the worker (started by the lifespan,
or `drain()` in tests and the admin CLI) looks the user up, mints the token, renders and sends
with retries. SMTP latency or failure therefore never sits on the request path.

Logging: `mail.sent`, `mail.failed`, `mail.skipped`, `mail.suppressed`, `mail.dropped` carry
`kind`, `user_id` or `email_hash`, `backend` — never the address, token, link or text.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import itertools
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.db import utcnow
from agentboard.mail.backends import Mailer
from agentboard.mail.message import MailMessage
from agentboard.security.buckets import (
    MAIL_GLOBAL_ACTION,
    MAIL_RESET_ACTION,
    MAIL_VERIFY_ACTION,
    RESET_MAIL_USER_ACTION,
    VERIFY_EMAIL_ACTION,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    get_default_store,
    peek_rate_limit,
    refund_rate_limit,
)
from agentboard.security.passwords import email_hash
from agentboard.services import email_service

__all__ = ["MailDispatcher", "MailJob", "mail_budgets_low"]

logger = logging.getLogger("agentboard.mail")

_NOTICE_TTL_SECONDS = 24 * 3600
_BACKOFF_SECONDS = (2.0, 10.0)
_STOP_DRAIN_SECONDS = 5.0
_BUDGET_LOW_PCT = 20
_MAIL_BUDGETS = (MAIL_GLOBAL_ACTION, MAIL_VERIFY_ACTION, MAIL_RESET_ACTION)


def mail_budgets_low() -> list[str]:
    """The hourly mail budgets with at most 20 % left (`/healthz` `mail_budget_low`)."""
    store = get_default_store()
    return sorted(
        action
        for action in _MAIL_BUDGETS
        if round(100 * store.remaining_fraction(f"{action}:all")) <= _BUDGET_LOW_PCT
    )


@dataclass(frozen=True, slots=True)
class MailJob:
    """`kind` is `verify`, `reset` (by `email`) or `password_changed` (by `user_id`)."""

    kind: str
    user_id: str | None = None
    email: str | None = None
    enqueued_at: datetime = field(default_factory=utcnow)


class MailDispatcher:
    """Queue + mailer. Built once per app in `wiring.configure_app`; lives on `app.state.mail`."""

    def __init__(self, mailer: Mailer, settings: Settings) -> None:
        self.mailer = mailer
        self.settings = settings
        self._queue: asyncio.Queue[MailJob] = asyncio.Queue(maxsize=settings.mail_queue_max)
        self._task: asyncio.Task[None] | None = None
        self._sessionmaker: async_sessionmaker[AsyncSession] | None = None
        #: Seconds to wait before the next send attempt (tests shrink it).
        self.backoff: tuple[float, ...] = _BACKOFF_SECONDS
        #: Messages waiting for their next attempt: `(not_before, seq, message, attempt)`. The
        #: worker never sleeps on a failing relay (T-184 SO-6): the retry waits here instead.
        self._retries: list[tuple[float, int, MailMessage, int]] = []
        self._retry_seq = itertools.count()

    @property
    def backend(self) -> str:
        return str(getattr(self.mailer, "backend", type(self.mailer).__name__))

    def pending(self) -> int:
        return self._queue.qsize()

    def pending_retries(self) -> int:
        return len(self._retries)

    def enqueue(self, job: MailJob) -> bool:
        """Queue `job` without blocking; `False` (and `mail.dropped`) when the queue is full."""
        try:
            self._queue.put_nowait(job)
        except asyncio.QueueFull:
            logger.warning("mail.dropped", extra={"kind": job.kind, "reason": "queue_full"})
            return False
        return True

    # --- lifecycle -----------------------------------------------------------------------------

    def start(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        if self._task is not None and not self._task.done():
            return
        prepare = getattr(self.mailer, "prepare", None)
        if callable(prepare):
            prepare()  # e.g. the outbox directory: refuse a loose directory at startup (SO-5)
        self._sessionmaker = sessionmaker
        self._task = asyncio.create_task(self._run(sessionmaker), name="mail-worker")

    async def stop(self) -> None:
        """Within 5 s: let the worker finish the queue, send the retries that are already due,
        then drop the rest with one WARNING `mail.dropped {reason: shutdown, count}` (the tokens
        stay valid; a resend or a new reset request recovers, CR-16)."""
        task = self._task
        self._task = None
        if task is None:
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _STOP_DRAIN_SECONDS
        with contextlib.suppress(TimeoutError, asyncio.CancelledError, Exception):
            await asyncio.wait_for(self._queue.join(), timeout=_STOP_DRAIN_SECONDS)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        with contextlib.suppress(TimeoutError, asyncio.CancelledError, Exception):
            await asyncio.wait_for(
                self._run_due_retries(), timeout=max(0.1, deadline - loop.time())
            )
        kinds = sorted({m.kind for _, _, m, _ in self._retries})
        count = len(self._retries) + self._queue.qsize()
        self._retries.clear()
        if count:
            logger.warning(
                "mail.dropped", extra={"reason": "shutdown", "count": count, "kinds": kinds}
            )

    async def drain(self, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        """Process every queued job (and every retry, waiting out its delay) in the caller's task
        (tests and the CLI only)."""
        done = 0
        while True:
            try:
                job = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                if not self._retries:
                    return done
                await asyncio.sleep(max(0.0, self._retries[0][0] - time.monotonic()))
                await self._run_due_retries()
                continue
            try:
                await self._process(job, sessionmaker)
            finally:
                self._queue.task_done()
            done += 1

    async def _run_due_retries(self) -> None:
        while self._retries and self._retries[0][0] <= time.monotonic():
            _, _, message, attempt = heapq.heappop(self._retries)
            await self.deliver(message, attempt)

    async def _run(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        while True:
            try:
                await self._run_due_retries()
                wait = max(0.0, self._retries[0][0] - time.monotonic()) if self._retries else None
                try:
                    job = await asyncio.wait_for(self._queue.get(), timeout=wait)
                except TimeoutError:
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("mail.worker_error", extra={"kind": "retry"})
                await asyncio.sleep(1.0)
                continue
            try:
                await self._process(job, sessionmaker)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("mail.worker_error", extra={"kind": job.kind})
            finally:
                self._queue.task_done()

    # --- one job -------------------------------------------------------------------------------

    def _ttl_seconds(self, kind: str) -> int:
        if kind == "verify":
            return self.settings.email_verify_token_ttl_seconds
        if kind == "reset":
            return self.settings.password_reset_token_ttl_seconds
        return _NOTICE_TTL_SECONDS

    def _who(self, job: MailJob) -> dict[str, object]:
        if job.user_id is not None:
            return {"user_id": job.user_id}
        if job.email is not None:
            return {"email_hash": email_hash(job.email, pepper=self.settings.api_key_pepper)}
        return {}

    def _cap_keys(self, kind: str, *, verified: bool = True) -> list[tuple[str, str]]:
        """The global buckets a mail spends from, all or nothing. Everything counts against
        `mail_global:all`. Verify mail also spends `mail_global_verify` (cap minus the reserve);
        reset mail to a **verified** account spends the reserve `mail_global_reset` (notices are
        excluded from it) and a reset to an **unverified** one spends `mail_global_verify`, as a
        take-over of an unproven account is as cheap as a sign-up (§18.11.12)."""
        keys = [(MAIL_GLOBAL_ACTION, f"{MAIL_GLOBAL_ACTION}:all")]
        if kind == email_service.VERIFY or (kind == email_service.RESET and not verified):
            keys.insert(0, (MAIL_VERIFY_ACTION, f"{MAIL_VERIFY_ACTION}:all"))
        elif kind == email_service.RESET:
            keys.insert(0, (MAIL_RESET_ACTION, f"{MAIL_RESET_ACTION}:all"))
        return keys

    def _cap_has_room(self, kind: str) -> bool:
        """Cheap pre-check before a token is minted. A reset's slice depends on the target
        account, known only after the build, so only the shared cap is peeked for it."""
        store = get_default_store()
        keys = self._cap_keys(kind)
        if kind == email_service.RESET:
            keys = [(MAIL_GLOBAL_ACTION, f"{MAIL_GLOBAL_ACTION}:all")]
        for action, key in keys:
            limit = action_limit(self.settings, action)
            try:
                peek_rate_limit(
                    store, key, capacity=limit.capacity, period_seconds=limit.period_seconds
                )
            except RateLimitExceeded:
                return False
        return True

    def _cap_consume(self, message: MailMessage) -> bool:
        """Spend one token of every bucket of `message`, all or nothing."""
        store = get_default_store()
        taken: list[tuple[str, str]] = []
        for action, key in self._cap_keys(message.kind, verified=message.account_verified):
            limit = action_limit(self.settings, action)
            try:
                check_rate_limit(
                    store, key, capacity=limit.capacity, period_seconds=limit.period_seconds
                )
            except RateLimitExceeded:
                for done_action, done_key in taken:
                    self._refund(done_action, done_key)
                return False
            taken.append((action, key))
        self._note_budgets(taken)
        return True

    def _refund(self, action: str, key: str) -> None:
        limit = action_limit(self.settings, action)
        refund_rate_limit(
            get_default_store(),
            key,
            capacity=limit.capacity,
            period_seconds=limit.period_seconds,
        )

    def _note_budgets(self, spent: list[tuple[str, str]]) -> None:
        """WARNING `mail.budget_low` (once per budget per hour) at 20 % or less remaining."""
        store = get_default_store()
        for action, key in spent:
            remaining = store.remaining_fraction(key)
            if round(100 * remaining) <= _BUDGET_LOW_PCT and store.once_per(
                f"budget:{action}", 3600.0
            ):
                logger.warning(
                    "mail.budget_low",
                    extra={"budget": action, "remaining_pct": round(100 * remaining)},
                )

    def _reset_user_cap(self, message: MailMessage) -> bool:
        """The per-account daily cap on reset mails (worker side)."""
        if message.kind != email_service.RESET or message.user_id is None:
            return True
        limit = action_limit(self.settings, RESET_MAIL_USER_ACTION)
        try:
            check_rate_limit(
                get_default_store(),
                f"{RESET_MAIL_USER_ACTION}:{message.user_id}",
                capacity=limit.capacity,
                period_seconds=limit.period_seconds,
            )
        except RateLimitExceeded:
            return False
        return True

    def _suppress_global(self, job: MailJob) -> None:
        logger.warning(
            "mail.suppressed", extra={"kind": job.kind, "reason": "global", **self._who(job)}
        )
        if job.kind == email_service.VERIFY and job.user_id is not None:
            # No mail went out: give the user's verification quota back (CR-11).
            limit = action_limit(self.settings, VERIFY_EMAIL_ACTION)
            refund_rate_limit(
                get_default_store(),
                f"{VERIFY_EMAIL_ACTION}:{job.user_id}",
                capacity=limit.capacity,
                period_seconds=limit.period_seconds,
            )

    async def _process(self, job: MailJob, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        now = utcnow()
        if now - job.enqueued_at > timedelta(seconds=self._ttl_seconds(job.kind)):
            logger.info(
                "mail.dropped", extra={"kind": job.kind, "reason": "stale", **self._who(job)}
            )
            return
        # Cheap pre-check so an exhausted cap mints no token; the token is spent only after a
        # message was actually built (CR-2/SL-5: skipped jobs cost the global budget nothing).
        if not self._cap_has_room(job.kind):
            self._suppress_global(job)
            return
        message = await self._build(job, sessionmaker)
        if message is None:
            return
        if not self._reset_user_cap(message):
            logger.info(
                "mail.suppressed",
                extra={"kind": job.kind, "reason": "user_daily", **self._who(job)},
            )
            return
        if not self._cap_consume(message):
            if message.kind == email_service.RESET and message.user_id is not None:
                self._refund(RESET_MAIL_USER_ACTION, f"{RESET_MAIL_USER_ACTION}:{message.user_id}")
            self._suppress_global(job)
            return
        await self.deliver(message, 0)

    async def _build(
        self, job: MailJob, sessionmaker: async_sessionmaker[AsyncSession]
    ) -> MailMessage | None:
        async with sessionmaker() as session:
            try:
                if job.kind == "verify" and job.user_id is not None:
                    return await email_service.prepare_verify(
                        session, job.user_id, settings=self.settings
                    )
                if job.kind == "reset" and job.email is not None:
                    return await email_service.prepare_reset(
                        session, job.email, settings=self.settings
                    )
                if job.kind == "password_changed" and job.user_id is not None:
                    return await email_service.prepare_password_changed(
                        session, job.user_id, settings=self.settings
                    )
            except Exception as exc:
                await session.rollback()
                logger.error(
                    "mail.failed",
                    extra={
                        "kind": job.kind,
                        "error_class": type(exc).__name__,
                        "backend": self.backend,
                        **self._who(job),
                    },
                )
                return None
        logger.warning("mail.dropped", extra={"kind": job.kind, "reason": "bad_job"})
        return None

    async def deliver(self, message: MailMessage, attempt: int = 0) -> bool:
        """One send attempt of the **same** message. A failure schedules the next attempt after
        `backoff[attempt]` seconds (a re-queue with a not-before time: the worker is never blocked
        by a failing relay, SO-6) until `MAIL_MAX_ATTEMPTS` is reached, then logs `mail.failed`."""
        attempts = self.settings.mail_max_attempts
        try:
            await self.mailer.send(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if attempt + 1 < attempts:
                delay = self.backoff[min(attempt, len(self.backoff) - 1)] if self.backoff else 0.0
                heapq.heappush(
                    self._retries,
                    (time.monotonic() + delay, next(self._retry_seq), message, attempt + 1),
                )
                return False
            extra: dict[str, object] = {
                "kind": message.kind,
                "user_id": message.user_id,
                "backend": self.backend,
                "error_class": type(exc).__name__,
            }
            code = getattr(exc, "smtp_code", None)
            if isinstance(code, int):
                extra["smtp_code"] = code
            logger.error("mail.failed", extra=extra)
            return False
        logger.info(
            "mail.sent",
            extra={"kind": message.kind, "user_id": message.user_id, "backend": self.backend},
        )
        return True
