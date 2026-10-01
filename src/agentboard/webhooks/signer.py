"""Webhook signing + signing-secret handling (ARCHITECTURE §14.1, §14.2, §17, S10).

Signature scheme (Stripe-style): header ``X-AgentBoard-Signature: t=<unix>,v1=<hex>`` where
``v1 = HMAC_SHA256(secret, f"{t}.{raw_body}")``. Receivers recompute and compare in
constant time and reject timestamps outside a tolerance window (replay protection);
``delivery_id`` in the body is the dedupe nonce.

Secrets:
- Generated with `secrets`, shown to the member exactly once, and stored only as a
  Fernet token (AES-128-CBC + HMAC-SHA256, `cryptography`). `WEBHOOK_SECRET_ENC_KEY` is a
  **list** of keys (DESIGN_ADDENDUM §7.5/§11): `MultiFernet` encrypts with the first and
  decrypts with any, so keys can be rotated without invalidating stored secrets. Nothing
  in this module logs a secret or a signature.

Every exception defined here is an `agentboard.errors.DomainError` (stable ``code`` and
``status_code`` class attributes), so transports map it generically.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from typing import Final

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from agentboard.config import Settings, get_settings
from agentboard.errors import DomainError

SIGNATURE_HEADER: Final = "X-AgentBoard-Signature"
DEFAULT_TOLERANCE_SECONDS: Final = 300
SECRET_PREFIX: Final = "whsec_"

_TIMESTAMP_RE: Final = re.compile(r"\d{1,12}")


class WebhookError(DomainError):
    """Base class for webhook-domain exceptions; subclasses set `code`/`status_code`."""

    code = "webhook_error"
    status_code = 400
    default_message = "Webhook error."


class SecretEncryptionNotConfigured(WebhookError):
    """`WEBHOOK_SECRET_ENC_KEY` is missing or contains an invalid Fernet key."""

    code = "webhook_encryption_not_configured"
    status_code = 503
    default_message = "Webhook secret encryption is not configured."


class SecretDecryptionError(WebhookError):
    """A stored secret could not be decrypted (wrong/rotated key or corrupted token)."""

    code = "webhook_secret_undecryptable"
    status_code = 500
    default_message = "Stored webhook secret could not be decrypted."


class SignatureVerificationError(WebhookError):
    """A signature header failed verification. `reason` is a short machine token."""

    code = "invalid_signature"
    status_code = 400

    def __init__(self, reason: str) -> None:
        super().__init__(reason, details={"reason": reason})


# ---------------------------------------------------------------------------
# Signing
# ---------------------------------------------------------------------------


def _key_bytes(secret: str | bytes) -> bytes:
    return secret.encode("utf-8") if isinstance(secret, str) else secret


def compute_signature(secret: str | bytes, timestamp: int, body: bytes) -> str:
    """Return the lowercase-hex HMAC-SHA256 of ``f"{timestamp}.{body}"`` under `secret`."""
    message = str(int(timestamp)).encode("ascii") + b"." + body
    return hmac.new(_key_bytes(secret), message, hashlib.sha256).hexdigest()


def sign(secret: str | bytes, body: bytes, *, timestamp: int | None = None) -> str:
    """Return the ``X-AgentBoard-Signature`` header value ``t=<unix>,v1=<hex>``."""
    ts = int(time.time()) if timestamp is None else int(timestamp)
    return f"t={ts},v1={compute_signature(secret, ts, body)}"


def parse_signature_header(header: str) -> tuple[int, list[str]]:
    """Parse ``t=..,v1=..`` into ``(timestamp, [v1 candidates])``.

    Raises `SignatureVerificationError` on any malformed input. Unknown schemes
    (``v0=`` ...) are ignored; several ``v1`` entries are allowed (secret rotation).
    """
    timestamp: int | None = None
    candidates: list[str] = []
    for item in header.split(","):
        key, sep, value = item.strip().partition("=")
        if not sep:
            raise SignatureVerificationError("malformed_header")
        if key == "t":
            if timestamp is not None or not _TIMESTAMP_RE.fullmatch(value):
                raise SignatureVerificationError("malformed_timestamp")
            timestamp = int(value)
        elif key == "v1":
            candidates.append(value)
    if timestamp is None:
        raise SignatureVerificationError("missing_timestamp")
    if not candidates:
        raise SignatureVerificationError("missing_signature")
    return timestamp, candidates


def verify_or_raise(
    secret: str | bytes,
    body: bytes,
    header: str,
    *,
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS,
    now: float | None = None,
) -> int:
    """Verify `header` against `body`; return the signed timestamp or raise.

    Constant-time comparison (`hmac.compare_digest`) against every ``v1`` candidate, and
    a symmetric ``|now - t| <= tolerance_seconds`` replay window (§14.2). The signature
    is checked *before* the timestamp window so a caller cannot distinguish "wrong
    secret" from "stale" via timing on the secret-dependent step.
    """
    timestamp, candidates = parse_signature_header(header)
    expected = compute_signature(secret, timestamp, body).encode("ascii")
    matched = False
    for candidate in candidates:
        # Always compare (no short-circuit) so timing does not reveal which entry matched.
        if hmac.compare_digest(candidate.encode("utf-8", errors="replace"), expected):
            matched = True
    if not matched:
        raise SignatureVerificationError("signature_mismatch")
    current = time.time() if now is None else now
    if abs(current - timestamp) > tolerance_seconds:
        raise SignatureVerificationError("timestamp_outside_tolerance")
    return timestamp


def verify(
    secret: str | bytes,
    body: bytes,
    header: str,
    *,
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS,
    now: float | None = None,
) -> bool:
    """Boolean form of `verify_or_raise` (what a receiver typically wants)."""
    try:
        verify_or_raise(secret, body, header, tolerance_seconds=tolerance_seconds, now=now)
    except SignatureVerificationError:
        return False
    return True


# ---------------------------------------------------------------------------
# Secret generation + Fernet encryption at rest (S10)
# ---------------------------------------------------------------------------


def generate_secret() -> str:
    """Return a fresh high-entropy signing secret (`whsec_` + 256 bits, url-safe)."""
    return SECRET_PREFIX + secrets.token_urlsafe(32)


def _cipher(settings: Settings | None) -> MultiFernet:
    """`MultiFernet` over `WEBHOOK_SECRET_ENC_KEY`: encrypt with the first key, decrypt with any."""
    settings = settings or get_settings()
    raw_keys = settings.webhook_secret_enc_key
    if not raw_keys:
        raise SecretEncryptionNotConfigured("WEBHOOK_SECRET_ENC_KEY is not configured")
    try:
        return MultiFernet([Fernet(raw.encode("ascii")) for raw in raw_keys])
    except (ValueError, UnicodeEncodeError):
        # Do not chain: the underlying message could echo key material.
        raise SecretEncryptionNotConfigured("WEBHOOK_SECRET_ENC_KEY is not a valid key") from None


def encrypt_secret(plaintext: str, settings: Settings | None = None) -> str:
    """Encrypt a signing secret for storage in `webhook_subscriptions.secret_enc`."""
    return _cipher(settings).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str, settings: Settings | None = None) -> str:
    """Decrypt a stored secret token. Raises `SecretDecryptionError` on any failure."""
    try:
        return _cipher(settings).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        raise SecretDecryptionError("stored webhook secret could not be decrypted") from None
