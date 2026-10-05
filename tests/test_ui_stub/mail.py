# ruff: noqa: PLR2004, S105, E501  # stub-only fixtures: literal HTTP codes and fake tokens
"""`stub-email` fixtures: email verification and reset-by-email (DESIGN_ADDENDUM 18.10, UI_SPEC 10.10.6).

Users: `unverified@example.test` (unverified, verification required) and `verified@example.test`, both with
the password `correct horse battery`; sessions are `stub-email_session_*`, a key sign-in is `stub-email_<pad>`.
Tokens (the part after `abv_` / `abr_`): `stubVALID_*` ok, `stubEXPIRED_*` / `stubUSED_*` 400
`invalid_email_token`, `stubRATE_*` 429 `email_token`; reset confirm also `stubUNVERIFIED_*` (200 with
`api_key_cleared: true`). Anything else is `invalid`. A successful reset confirm revokes every `stub-email`
session. Resend: 202 the first time per process, then 429 `verify_email` (`Retry-After: 7`).
"""

from __future__ import annotations

import time
from typing import Any

from tests.test_ui_stub import accounts as acc
from tests.test_ui_stub import scenarios as sc
from tests.test_ui_stub.errors import StubError

RETRY = {"Retry-After": "7"}
_state = {"resends": 0}


def reset() -> None:
    _state["resends"] = 0


def _classify(token: str, prefix: str) -> str:
    """`ok` | `unverified` | an `invalid_email_token` reason; also raises the `email_token` 429."""
    if not token.startswith(prefix) or len(token) > 128:
        return "invalid"
    rest = token[len(prefix) :]
    if rest.startswith("stubRATE_"):
        raise StubError(
            429,
            "rate_limited",
            "Too many attempts.",
            {"retry_after_seconds": 7, "bucket": "email_token"},
            RETRY,
        )
    for tag, result in (
        ("stubVALID_", "ok"),
        ("stubUNVERIFIED_", "unverified"),
        ("stubEXPIRED_", "expired"),
        ("stubUSED_", "used"),
    ):
        if rest.startswith(tag):
            return result
    return "invalid"


def _bad(reason: str) -> StubError:
    return StubError(400, "invalid_email_token", "This link cannot be used.", {"reason": reason})


def verify_email(token: str) -> dict[str, Any]:
    result = _classify(token, "abv_")
    if result not in ("ok", "unverified"):
        raise _bad(result)
    user = acc._users[acc.UNVERIFIED_EMAIL]
    user.verified_at = user.verified_at or time.time()
    return {"ok": True, "email_verified_at": sc.iso(user.verified_at)}


def request_reset(email: str) -> dict[str, Any]:
    email = email.strip().lower()
    if email == "ratelimit@example.test":
        raise StubError(
            429,
            "rate_limited",
            "Too many reset requests.",
            {"retry_after_seconds": 7, "bucket": "password_reset"},
            RETRY,
        )
    if email == "nomail@example.test":
        raise StubError(503, "mail_unavailable", "This server does not send email.")
    if email == "bad" or not acc.EMAIL_RE.match(email):
        raise StubError(422, "invalid_email", "Invalid email.")
    return {"ok": True}


def confirm_reset(token: str, new_password: str, revoke_api_key: bool = False) -> dict[str, Any]:
    result = _classify(token, "abr_")
    if result not in ("ok", "unverified"):
        raise _bad(result)
    if len(new_password) > 1024:
        raise StubError(422, "invalid_request", "Invalid body.", {"field": "new_password"})
    acc._weak(new_password, acc.UNVERIFIED_EMAIL)  # the token stays valid after a 422
    for tok in [t for t, s in acc._sessions.items() if acc._users[s.email].scenario == acc.EMAIL]:
        del acc._sessions[tok]
    for user in acc._users.values():
        if user.scenario == acc.EMAIL:
            user.sessions = 0
    return {"ok": True, "api_key_cleared": result == "unverified" or revoke_api_key}


def resend(bearer: str) -> dict[str, Any]:
    _, user = acc.require_session(bearer)
    if user.scenario != acc.EMAIL:
        raise StubError(404, "not_found", "Not found.")
    if user.verified_at:
        raise StubError(409, "email_already_verified", "The email address is already confirmed.")
    _state["resends"] += 1
    if _state["resends"] > 1:
        raise StubError(
            429,
            "rate_limited",
            "Too many emails.",
            {"retry_after_seconds": 7, "bucket": "verify_email"},
            RETRY,
        )
    return {"ok": True}
