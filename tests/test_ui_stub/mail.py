# ruff: noqa: PLR2004, S105, E501  # stub-only fixtures: literal HTTP codes and fake tokens
"""`stub-email` fixtures: email verification and reset-by-email (DESIGN_ADDENDUM 18.10, UI_SPEC 10.10.6).

Users: `unverified@example.test` (unverified, verification required) and `verified@example.test`, both with
the password `correct horse battery`; sessions are `stub-email_session_*`, a key sign-in is `stub-email_<pad>`.
Tokens (the part after `abv_` / `abr_`): `stubVALID_*` ok, `stubEXPIRED_*` / `stubUSED_*` 400
`invalid_email_token`, `stubRATE_*` 429 `email_token`; `abv_stubDONE_*` inspects as already confirmed; `stub-email_session_STALE` is a stale session (401); verify needs the credential of `unverified@example.test` (403 `email_verify_sign_in_required` `no_credential` / `other_account`); reset confirm also `stubUNVERIFIED_*` (200 with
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
        ("stubDONE_", "done"),
        ("stubEXPIRED_", "expired"),
        ("stubUSED_", "used"),
    ):
        if rest.startswith(tag):
            return result
    return "invalid"


def _bad(reason: str) -> StubError:
    return StubError(
        400,
        "invalid_email_token",
        "This link cannot be used.",
        {"reason": "used" if reason == "done" else reason},
    )


def inspect(token: str) -> dict[str, Any]:
    """`POST /v1/auth/email-token/inspect` (addendum 18.11.5/6): purpose, full email, expiry; no write."""
    prefix = "abr_" if token.startswith("abr_") else "abv_"
    result = _classify(token, prefix)
    if result not in ("ok", "unverified", "done") or (result == "done" and prefix == "abr_"):
        raise _bad("used" if result == "done" else result)
    now = time.time()
    if prefix == "abv_":
        done = result == "done"
        return {
            "purpose": "verify",
            "email": "ok@example.test" if done else acc.UNVERIFIED_EMAIL,
            "expires_at": sc.iso(now + 48 * 3600),
            "already_confirmed": done,
        }
    return {
        "purpose": "reset",
        "email": acc.OK_EMAIL,
        "expires_at": sc.iso(now + 3600),
        "already_confirmed": False,
    }


def verify_email(token: str, bearer: str = "") -> dict[str, Any]:
    result = _classify(token, "abv_")
    if result not in ("ok", "unverified"):
        raise _bad(result)
    user = acc._users[acc.UNVERIFIED_EMAIL]
    # 18.11.5: the credential must belong to the token's account (here `unverified@example.test`)
    if not bearer:
        raise StubError(
            403,
            "email_verify_sign_in_required",
            "Sign in to the account this link belongs to.",
            {"reason": "no_credential"},
        )
    if acc.is_session(bearer):
        _, owner = acc.session_user(bearer)
    else:
        owner = acc._users[acc.UNVERIFIED_EMAIL if bearer.startswith(acc.EMAIL) else acc.OK_EMAIL]
    if owner is not user:
        raise StubError(
            403,
            "email_verify_sign_in_required",
            "Sign in to the account this link belongs to.",
            {"reason": "other_account"},
        )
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
