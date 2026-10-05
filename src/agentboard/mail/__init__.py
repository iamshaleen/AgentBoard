"""Outbound mail (DESIGN_ADDENDUM §18.10.6): message, backends, templates and the dispatcher."""

from __future__ import annotations

from agentboard.mail.backends import (
    DisabledMailer,
    Mailer,
    OutboxMailer,
    SmtpMailer,
    get_mailer,
)
from agentboard.mail.dispatch import MailDispatcher, MailJob
from agentboard.mail.message import MailMessage

__all__ = [
    "DisabledMailer",
    "MailDispatcher",
    "MailJob",
    "MailMessage",
    "Mailer",
    "OutboxMailer",
    "SmtpMailer",
    "get_mailer",
]
