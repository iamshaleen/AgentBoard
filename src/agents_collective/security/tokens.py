# Copied from src/agentboard/security/api_keys.py at 9f1069e; maintained independently.
# Ledger rows K1-K2. Renamed: GeneratedApiKey -> GeneratedToken, hash_api_key -> hash_token,
# verify_api_key -> verify_token, extract_key_prefix -> extract_prefix. `extract_prefix` takes
# `scheme` as a required keyword argument (no AgentBoard default).
"""Token generation, hashing and verification for Agents Collective (plan P1.11, P1-T08).

Format: `<scheme>_<prefix8>_<secret>`, where `<scheme>` is one of `SCHEMES`. Only
`sha256(pepper + full_token)` is ever stored; the plaintext is shown once to its owner.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Final

#: Token schemes of Agents Collective (plan section 4.13a): API key `ac`, OAuth access `aco`,
#: OAuth refresh `acr`, console session `acs`, invite `aci`.
CREDENTIAL_QUERY_NAMES: Final = frozenset(
    {"api_key", "apikey", "key", "token", "access_token", "refresh_token", "full_key", "key_hash"}
)

SCHEMES: Final = frozenset({"ac", "aco", "acr", "acs", "aci", "acl"})

_PREFIX_BYTES = 6
_PREFIX_LENGTH = 8

#: `secrets.token_urlsafe(32)` encodes 32 random bytes (256-bit entropy, ARCHITECTURE
#: §10.1 "≥256-bit entropy") as ~43 url-safe base64 characters — the actual secret.
_SECRET_BYTES = 32


@dataclass(frozen=True, slots=True, repr=False)
class GeneratedToken:
    """The plaintext key (shown to the caller exactly once) plus the two values that
    are actually persisted (`key_prefix`, `key_hash`)."""

    full_key: str
    key_prefix: str
    key_hash: str


def _generate(scheme: str, pepper: str | None) -> GeneratedToken:
    key_prefix = secrets.token_urlsafe(_PREFIX_BYTES)
    secret = secrets.token_urlsafe(_SECRET_BYTES)
    full_key = f"{scheme}_{key_prefix}_{secret}"
    return GeneratedToken(
        full_key=full_key, key_prefix=key_prefix, key_hash=hash_token(full_key, pepper=pepper)
    )


def generate_token(scheme: str, *, pepper: str | None = None) -> GeneratedToken:
    """Generate a new token with `scheme` (one of `SCHEMES`) and its storable hash."""
    if scheme not in SCHEMES:
        msg = f"unknown token scheme: {scheme!r}"
        raise ValueError(msg)
    return _generate(scheme, pepper)


def hash_token(full_key: str, *, pepper: str | None = None) -> str:
    """`sha256(pepper + full_key)` hex digest (ARCHITECTURE §10.1).

    SHA-256 alone is sufficient because the secret is high-entropy random (offline
    brute force of the preimage is infeasible); the optional pepper (from
    `COLLECTIVE_TOKEN_PEPPER`, never hard-coded — CODING_STANDARDS §8) adds a
    server-side secret an attacker who only has a DB dump would not also have.
    """
    material = f"{pepper or ''}{full_key}".encode()
    return hashlib.sha256(material).hexdigest()


def verify_token(full_key: str, *, stored_hash: str, pepper: str | None = None) -> bool:
    """Constant-time verification of `full_key` against `stored_hash`
    (ARCHITECTURE §10.3). Never compare hashes/secrets with `==`
    (CODING_STANDARDS §8) — this is the only comparison path callers should use.
    """
    candidate_hash = hash_token(full_key, pepper=pepper)
    return hmac.compare_digest(candidate_hash, stored_hash)


def extract_prefix(candidate: str, *, scheme: str) -> str | None:
    """Extract the `key_prefix` segment from a presented key for the indexed
    lookup (ARCHITECTURE §10.3: "Parse `key_prefix` from the token -> indexed
    lookup"), or `None` if `candidate` is not a well-formed `<scheme>_<prefix>_<secret>`
    key.

    Locates the prefix **by its fixed length**, not by splitting on `_` — the
    url-safe base64 alphabet used for both `key_prefix` and `secret` includes `_`
    itself, so either segment may contain one, and a naive `"_".split(...)` (even
    with `maxsplit`) can slice a prefix-containing-`_` in the wrong place and
    produce a value that never matches the one stored as `key_prefix`.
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
