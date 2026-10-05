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
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import Settings
from agentboard.db import utcnow
from agentboard.mail.backends import Mailer
from agentboard.mail.message import MailMessage
from agentboard.security.buckets import (
    MAIL_GLOBAL_ACTION,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    get_default_store,
)
from agentboard.security.passwords import email_hash
from agentboard.services import email_service

__all__ = ["MailDispatcher", "MailJob"]

logger = logging.getLogger("agentboard.mail")

_NOTICE_TTL_SECONDS = 24 * 3600
_BACKOFF_SECONDS = (2.0, 10.0)
_STOP_DRAIN_SECONDS = 5.0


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
        #: Seconds to sleep between send attempts (tests shrink it).
        self.backoff: tuple[float, ...] = _BACKOFF_SECONDS

    @property
    def backend(self) -> str:
        return str(getattr(self.mailer, "backend", type(self.mailer).__name__))

    def pending(self) -> int:
        return self._queue.qsize()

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
        self._sessionmaker = sessionmaker
        self._task = asyncio.create_task(self._run(sessionmaker), name="mail-worker")

    async def stop(self) -> None:
        """Let the worker finish the queue for at most 5 s, then cancel it."""
        task = self._task
        self._task = None
        if task is None:
            return
        with contextlib.suppress(TimeoutError, asyncio.CancelledError, Exception):
            await asyncio.wait_for(self._queue.join(), timeout=_STOP_DRAIN_SECONDS)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task

    async def drain(self, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        """Process every queued job in the caller's task (tests and the CLI only)."""
        done = 0
        while True:
            try:
                job = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                return done
            try:
                await self._process(job, sessionmaker)
            finally:
                self._queue.task_done()
            done += 1

    async def _run(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        while True:
            job = await self._queue.get()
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

    async def _process(self, job: MailJob, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        now = utcnow()
        if now - job.enqueued_at > timedelta(seconds=self._ttl_seconds(job.kind)):
            logger.info(
                "mail.dropped", extra={"kind": job.kind, "reason": "stale", **self._who(job)}
            )
            return
        limit = action_limit(self.settings, MAIL_GLOBAL_ACTION)
        try:
            check_rate_limit(
                get_default_store(),
                f"{MAIL_GLOBAL_ACTION}:all",
                capacity=limit.capacity,
                period_seconds=limit.period_seconds,
            )
        except RateLimitExceeded:
            logger.warning(
                "mail.suppressed", extra={"kind": job.kind, "reason": "global", **self._who(job)}
            )
            return
        message = await self._build(job, sessionmaker)
        if message is None:
            return
        await self.send_with_retries(message)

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

    async def send_with_retries(self, message: MailMessage) -> bool:
        """Send the **same** message up to `MAIL_MAX_ATTEMPTS` times; log the outcome."""
        attempts = self.settings.mail_max_attempts
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                await self.mailer.send(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last = exc
                if attempt + 1 < attempts:
                    delay = self.backoff[min(attempt, len(self.backoff) - 1)] if self.backoff else 0
                    await asyncio.sleep(delay)
                continue
            logger.info(
                "mail.sent",
                extra={"kind": message.kind, "user_id": message.user_id, "backend": self.backend},
            )
            return True
        extra: dict[str, object] = {
            "kind": message.kind,
            "user_id": message.user_id,
            "backend": self.backend,
            "error_class": type(last).__name__,
        }
        code = getattr(last, "smtp_code", None)
        if isinstance(code, int):
            extra["smtp_code"] = code
        logger.error("mail.failed", extra=extra)
        return False
