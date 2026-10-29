"""Restart-stable CSRF tokens bound to opaque console session credentials."""

from __future__ import annotations

import hashlib
import hmac

from agents_collective.config import CollectiveSettings
from agents_collective.errors import CollectiveError


def issue_csrf(credential: str, settings: CollectiveSettings) -> str:
    pepper = settings.token_pepper.get_secret_value().encode()
    message = b"collective:csrf:v1:" + credential.encode()
    return hmac.new(pepper, message, hashlib.sha256).hexdigest()


def require_csrf(
    supplied: str | None,
    stored_hash: str,
    credential: str,
    origin: str | None,
    settings: CollectiveSettings,
) -> None:
    if not origin or origin != settings.public_base_url or not supplied:
        raise CollectiveError("csrf_failed", 403, "CSRF verification failed.")
    candidate = hashlib.sha256(supplied.encode()).hexdigest()
    expected = hashlib.sha256(issue_csrf(credential, settings).encode()).hexdigest()
    if not hmac.compare_digest(candidate, stored_hash) or not hmac.compare_digest(
        candidate, expected
    ):
        raise CollectiveError("csrf_failed", 403, "CSRF verification failed.")
