"""Mail backends (DESIGN_ADDENDUM §18.10.6): `outbox` (JSON files), `smtp` (stdlib), `disabled`.

None of them ever logs the address, the subject, the body or a credential.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import smtplib
import ssl
from collections import deque
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid, parseaddr
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from agentboard.config import Settings
from agentboard.mail.message import MailMessage

__all__ = [
    "DisabledMailer",
    "Mailer",
    "OutboxMailer",
    "SmtpMailer",
    "get_mailer",
]

logger = logging.getLogger("agentboard.mail")

_OUTBOX_MEMORY = 100


class Mailer(Protocol):
    """Sends one message or raises."""

    async def send(self, message: MailMessage) -> None: ...


class OutboxMailer:
    """Writes one JSON file per message (`0600`, directory `0700`); keeps the last 100 in memory."""

    backend = "outbox"

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.messages: deque[MailMessage] = deque(maxlen=_OUTBOX_MEMORY)

    def _write(self, message: MailMessage) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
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
            smtp.send_message(mail)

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
    """Pick the configured backend."""
    if settings.mail_backend == "smtp":
        return SmtpMailer(settings)
    if settings.mail_backend == "disabled":
        return DisabledMailer()
    return OutboxMailer(settings.mail_outbox_dir)
