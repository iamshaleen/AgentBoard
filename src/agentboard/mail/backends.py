"""Mail backends (DESIGN_ADDENDUM §18.10.6): `outbox` (JSON files), `smtp` (stdlib), `disabled`.

None of them ever logs the address, the subject, the body or a credential.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import smtplib
import ssl
from collections import deque
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parseaddr
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from agentboard.config import Settings
from agentboard.mail.message import MailMessage

__all__ = [
    "OUTBOX_SUBDIR",
    "DisabledMailer",
    "OutboxDirectoryError",
    "Mailer",
    "OutboxMailer",
    "SmtpMailer",
    "get_mailer",
]

logger = logging.getLogger("agentboard.mail")

_OUTBOX_MEMORY = 100
_OUTBOX_DEFAULT_MAX_FILES = 1000
#: The only directory the outbox backend writes to, chmods or prunes (inside `MAIL_OUTBOX_DIR`).
OUTBOX_SUBDIR = "agentboard-outbox"


class OutboxDirectoryError(RuntimeError):
    """The outbox directory is not private to this process's user (SO-5): the files in it hold
    live verify / reset links in clear text, so startup refuses a loose directory."""


class Mailer(Protocol):
    """Sends one message or raises."""

    async def send(self, message: MailMessage) -> None: ...


class OutboxMailer:
    """Writes one JSON file per message (`0600`, directory `0700`); keeps the last 100 in memory."""

    backend = "outbox"

    def __init__(
        self, directory: str | Path, *, max_files: int = _OUTBOX_DEFAULT_MAX_FILES
    ) -> None:
        self.root = Path(directory)
        self.directory = self.root / OUTBOX_SUBDIR
        self.max_files = max_files
        self.messages: deque[MailMessage] = deque(maxlen=_OUTBOX_MEMORY)
        self._prepared = False

    def prepare(self) -> None:
        """Create the directory `0700`, force the mode on an existing one and refuse (raise
        `OutboxDirectoryError`) when it is still group/world accessible or owned by someone else.
        Called at startup by `MailDispatcher.start` and lazily before the first write."""
        # The configured directory is the operator's: created if missing with default modes and
        # never chmod-ed, listed or pruned. Only our own subdirectory is private (§18.11.12).
        self.root.mkdir(parents=True, exist_ok=True)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        try:
            os.chmod(self.directory, 0o700)
        except OSError as exc:
            msg = f"outbox directory {str(self.directory)!r} cannot be made private (0700): {exc}"
            raise OutboxDirectoryError(msg) from exc
        info = self.directory.stat()
        if info.st_mode & 0o077 or info.st_uid != os.geteuid():
            msg = (
                f"MAIL_OUTBOX_DIR {str(self.directory)!r} must be a 0700 directory owned by the "
                "server's user; it holds live verification and reset links"
            )
            raise OutboxDirectoryError(msg)
        self._prepared = True

    def _prune(self) -> None:
        """Keep the newest `max_files` message files (names sort by creation time)."""
        files = sorted(self.directory.glob("*-*-*.json"))
        for stale in files[: max(0, len(files) - self.max_files)]:
            with contextlib.suppress(OSError):
                stale.unlink()

    def _write(self, message: MailMessage) -> None:
        if not self._prepared:
            self.prepare()
        now = datetime.now(UTC)
        ident = uuid4().hex[:8]
        name = f"{now:%Y%m%dT%H%M%S%f}-{message.kind}-{ident}.json"
        payload = {
            "id": ident,
            "created_at": now.isoformat(),
            "to": message.to,
            "subject": message.subject,
            "text": message.text,
            "kind": message.kind,
        }
        fd = os.open(self.directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        self._prune()

    async def send(self, message: MailMessage) -> None:
        await asyncio.to_thread(self._write, message)
        self.messages.append(message)


class SmtpMailer:
    """`smtplib` in a worker thread, one connection per message."""

    backend = "smtp"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def build(self, message: MailMessage) -> EmailMessage:
        settings = self._settings
        mail = EmailMessage()
        mail["From"] = settings.effective_mail_from
        if len(getaddresses([message.to])) != 1:  # SO-1: one envelope recipient, always
            msg = "a mail must have exactly one recipient"
            raise ValueError(msg)
        mail["To"] = message.to
        mail["Subject"] = message.subject
        mail["Date"] = format_datetime(datetime.now(UTC))
        domain = parseaddr(settings.effective_mail_from)[1].rpartition("@")[2] or "localhost"
        mail["Message-ID"] = make_msgid(domain=domain)
        mail["Auto-Submitted"] = "auto-generated"
        mail.set_content(message.text, subtype="plain", charset="utf-8")
        return mail

    def _send_blocking(self, message: MailMessage) -> None:
        settings = self._settings
        host = settings.smtp_host or ""
        timeout = settings.smtp_timeout_seconds
        mail = self.build(message)
        smtp: smtplib.SMTP
        if settings.smtp_ssl:
            smtp = smtplib.SMTP_SSL(
                host, settings.smtp_port, timeout=timeout, context=ssl.create_default_context()
            )
        else:
            smtp = smtplib.SMTP(host, settings.smtp_port, timeout=timeout)
        with smtp:
            if not settings.smtp_ssl and settings.smtp_use_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                password = (
                    settings.smtp_password.get_secret_value() if settings.smtp_password else ""
                )
                smtp.login(settings.smtp_username, password)
            smtp.send_message(
                mail,
                from_addr=parseaddr(settings.effective_mail_from)[1] or None,
                to_addrs=[message.to],
            )

    async def send(self, message: MailMessage) -> None:
        await asyncio.to_thread(self._send_blocking, message)


class DisabledMailer:
    """Sends nothing (S-9)."""

    backend = "disabled"

    async def send(self, message: MailMessage) -> None:
        logger.info(
            "mail.suppressed",
            extra={"kind": message.kind, "user_id": message.user_id, "reason": "disabled"},
        )


def get_mailer(settings: Settings) -> Mailer:
    """Pick the configured backend; with the email module off (T-192) nothing is ever sent."""
    if not settings.email_features_enabled:
        return DisabledMailer()
    if settings.mail_backend == "smtp":
        return SmtpMailer(settings)
    if settings.mail_backend == "disabled":
        return DisabledMailer()
    return OutboxMailer(settings.mail_outbox_dir, max_files=settings.mail_outbox_max_files)
