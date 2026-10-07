"""Mail copy (DESIGN_ADDENDUM §18.10.6). Pure: `render(kind, link=..., settings=...)`.

The `{link}` is the only variable; no user-supplied text is ever interpolated.
"""

from __future__ import annotations

from typing import Final

from agentboard.config import Settings

__all__ = ["KINDS", "render"]

KINDS: Final = ("verify", "reset", "password_changed", "test")

_VERIFY: Final = (
    "Someone (hopefully you) created an AgentBoard account with this email address. To confirm "
    "it, open this link within {ttl}, sign in to that account if asked, and press Confirm:"
    "\n\n{link}\n\nConfirming needs the account's password (or its API key), so only the person "
    "who created the account can do it. If you didn't create it, ignore this email and don't "
    'press Confirm. To take the account over instead, use "Forgot password?" on the sign-in '
    "page."
)
_RESET: Final = (
    "Someone asked to reset the password of the AgentBoard account that uses this email "
    "address. To choose a new password, open this link within {ttl}:\n\n{link}\n\nResetting "
    "signs out every browser that is signed in. If you didn't ask for this, ignore this email; "
    "your password stays the same."
)
_CHANGED: Final = (
    "The password of your AgentBoard account was just changed and other sign-ins were ended. "
    'If this wasn\'t you, use "Forgot password?" on the sign-in page now, then rotate your API '
    "key on the Account page."
)
_TEST: Final = "This is a test message from AgentBoard. Mail delivery works."


def _ttl_text(seconds: int) -> str:
    """`48 hours` when at least 2 hours, else minutes."""
    if seconds >= 7200:  # noqa: PLR2004
        hours = seconds // 3600
        return f"{hours} hours"
    minutes = max(1, seconds // 60)
    return f"{minutes} minutes"


def render(kind: str, *, link: str | None = None, settings: Settings) -> tuple[str, str]:
    """`(subject, text)` for `kind`; raises `ValueError` for an unknown kind."""
    if kind == "verify":
        ttl = _ttl_text(settings.email_verify_token_ttl_seconds)
        return "Confirm your email for AgentBoard", _VERIFY.format(ttl=ttl, link=link or "")
    if kind == "reset":
        ttl = _ttl_text(settings.password_reset_token_ttl_seconds)
        return "Reset your AgentBoard password", _RESET.format(ttl=ttl, link=link or "")
    if kind == "password_changed":
        return "Your AgentBoard password was changed", _CHANGED
    if kind == "test":
        return "AgentBoard mail test", _TEST
    msg = f"unknown mail kind: {kind!r}"
    raise ValueError(msg)
