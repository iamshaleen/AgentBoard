"""API-key and session-token generation, hashing, and verification (ARCHITECTURE §10.1/§10.3;
DESIGN_ADDENDUM §18.1.3).

Format: `ab_<key_prefix>_<secret>` where `key_prefix` is 8 url-safe characters (a
public, non-secret lookup handle stored indexed+unique on `User.key_prefix`) and
`secret` is derived from 32 random bytes (>=256-bit entropy, url-safe base64). Only
`sha256(pepper + full_key)` is ever stored (`User.key_hash`); the plaintext key is
shown to its owner at creation and — a user decision of 2026-10-01 (§18.1.11) — can be
shown again from a separate Fernet-encrypted copy (`security.key_cipher`); it must never be
logged (CODING_STANDARDS §5, §8). Console **session tokens** (`abs_<prefix>_<secret>`) use the
same generator and hashing, stored in `console_sessions`.

This module is pure (no FastAPI/DB imports), consistent with CODING_STANDARDS §3's
transport-agnostic rule for domain-ish helpers; `security/auth.py` wires it to the
`User` model and FastAPI.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass

#: The fixed scheme tag at the start of every AgentBoard API key.
KEY_SCHEME = "ab"
#: The scheme tag of a console session token (§18.1.3).
SESSION_SCHEME = "abs"
#: Email-verification and password-reset tokens (§18.10; same generator and hashing).
VERIFY_SCHEME = "abv"
RESET_SCHEME = "abr"

#: `secrets.token_urlsafe(6)` encodes 6 random bytes as exactly 8 url-safe base64
#: characters (48 bits is a multiple of 6, so no `=` padding is produced/stripped) —
#: a short, public, non-secret lookup handle (ARCHITECTURE §10.1). Fixed and
#: guaranteed by `token_urlsafe`'s encoding (never varies), which is what lets
#: `extract_key_prefix()` below locate it by position rather than by splitting on
#: `_` — the url-safe base64 alphabet includes `_`, so the prefix (and the secret)
#: may themselves contain `_` characters; length, not content, is what's reliable.
_PREFIX_BYTES = 6
_PREFIX_LENGTH = 8

#: `secrets.token_urlsafe(32)` encodes 32 random bytes (256-bit entropy, ARCHITECTURE
#: §10.1 "≥256-bit entropy") as ~43 url-safe base64 characters — the actual secret.
_SECRET_BYTES = 32


@dataclass(frozen=True, slots=True)
class GeneratedApiKey:
    """The plaintext key (shown to the caller exactly once) plus the two values that
    are actually persisted on `User` (`key_prefix`, `key_hash`)."""

    full_key: str
    key_prefix: str
    key_hash: str


def _generate(scheme: str, pepper: str | None) -> GeneratedApiKey:
    key_prefix = secrets.token_urlsafe(_PREFIX_BYTES)
    secret = secrets.token_urlsafe(_SECRET_BYTES)
    full_key = f"{scheme}_{key_prefix}_{secret}"
    return GeneratedApiKey(
        full_key=full_key, key_prefix=key_prefix, key_hash=hash_api_key(full_key, pepper=pepper)
    )


def generate_api_key(*, pepper: str | None = None) -> GeneratedApiKey:
    """Generate a new random API key and its storable hash.

    Uses the `secrets` module (CSPRNG) for both the prefix and the secret
    (CODING_STANDARDS §8: "Use `secrets` module for token generation").
    """
    return _generate(KEY_SCHEME, pepper)


def generate_session_token(*, pepper: str | None = None) -> GeneratedApiKey:
    """Generate a console session token `abs_<prefix>_<secret>` (§18.1.3): same generator and
    hashing as an API key, stored in `console_sessions` (`full_key` is the token)."""
    return _generate(SESSION_SCHEME, pepper)


def generate_email_token(scheme: str, *, pepper: str | None = None) -> GeneratedApiKey:
    """Generate a verify (`abv`) or reset (`abr`) token `<scheme>_<prefix>_<secret>` (§18.10)."""
    if scheme not in {VERIFY_SCHEME, RESET_SCHEME}:
        msg = f"unknown email token scheme: {scheme!r}"
        raise ValueError(msg)
    return _generate(scheme, pepper)


def hash_api_key(full_key: str, *, pepper: str | None = None) -> str:
    """`sha256(pepper + full_key)` hex digest (ARCHITECTURE §10.1).

    SHA-256 alone is sufficient because the secret is high-entropy random (offline
    brute force of the preimage is infeasible); the optional pepper (from
    `Settings.api_key_pepper`, never hard-coded — CODING_STANDARDS §8) adds a
    server-side secret an attacker who only has a DB dump would not also have.
    """
    material = f"{pepper or ''}{full_key}".encode()
    return hashlib.sha256(material).hexdigest()


def verify_api_key(full_key: str, *, stored_hash: str, pepper: str | None = None) -> bool:
    """Constant-time verification of `full_key` against `stored_hash`
    (ARCHITECTURE §10.3). Never compare hashes/secrets with `==`
    (CODING_STANDARDS §8) — this is the only comparison path callers should use.
    """
    candidate_hash = hash_api_key(full_key, pepper=pepper)
    return hmac.compare_digest(candidate_hash, stored_hash)


def extract_key_prefix(candidate: str, *, scheme: str = KEY_SCHEME) -> str | None:
    """Extract the `key_prefix` segment from a presented key for the indexed
    lookup (ARCHITECTURE §10.3: "Parse `key_prefix` from the token -> indexed
    lookup"), or `None` if `candidate` is not a well-formed `ab_<prefix>_<secret>`
    key.

    Locates the prefix **by its fixed length**, not by splitting on `_` — the
    url-safe base64 alphabet used for both `key_prefix` and `secret` includes `_`
    itself, so either segment may contain one, and a naive `"_".split(...)` (even
    with `maxsplit`) can slice a prefix-containing-`_` in the wrong place and
    produce a value that never matches the one stored on `User.key_prefix`.
    """
    header = f"{scheme}_"
    if not candidate.startswith(header):
        return None
    prefix_start = len(header)
    prefix_end = prefix_start + _PREFIX_LENGTH
    # `candidate[prefix_end]` must be the separating `_` before a non-empty secret.
    if len(candidate) <= prefix_end + 1 or candidate[prefix_end] != "_":
        return None
    key_prefix = candidate[prefix_start:prefix_end]
    return key_prefix
