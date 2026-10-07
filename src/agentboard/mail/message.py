"""The mail message value object (DESIGN_ADDENDUM §18.10.6): plain text only."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["MailMessage"]


@dataclass(frozen=True, slots=True)
class MailMessage:
    """One outbound message. No HTML, no images, no tracking, no third-party links."""

    to: str
    subject: str
    text: str
    kind: str
    user_id: str | None = None
    #: Reset mail only: the target account's email is confirmed (selects the budget, §18.11.12).
    account_verified: bool = True
