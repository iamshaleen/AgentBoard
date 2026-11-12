"""Keyed, exact identity refusal. Call under the authentication admission lock."""

from __future__ import annotations

import hmac
import re
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.config import CollectiveSettings
from agents_collective.errors import CredentialStoreUnavailable, Unauthorized
from agents_collective.models import Identity, IdentitySuppression

_KEY_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
_KEY_HEX = re.compile(r"[0-9a-fA-F]{64}")
_MAX_KEYS = 8


def _keys(settings: CollectiveSettings) -> dict[str, bytes]:
    raw = settings.erasure_suppression_keys
    if len(raw) > _MAX_KEYS or any(
        not _KEY_ID.fullmatch(key_id) or not _KEY_HEX.fullmatch(secret.get_secret_value())
        for key_id, secret in raw.items()
    ):
        raise CredentialStoreUnavailable()
    return {key_id: bytes.fromhex(secret.get_secret_value()) for key_id, secret in raw.items()}


def _verified_locator(settings: CollectiveSettings, issuer: str, subject: str) -> None:
    try:
        canonical = str(UUID(subject)) == subject
    except ValueError:
        canonical = False
    if not canonical or not settings.supabase_url or issuer != settings.supabase_url + "/auth/v1":
        raise Unauthorized("Identity verification failed.")


def _digest(key: bytes, issuer: str, subject: str) -> str:
    return hmac.digest(
        key,
        b"collective-erasure-identity-v1\0" + issuer.encode() + b"\0" + subject.encode(),
        "sha256",
    ).hex()


async def _covered_keys(db: AsyncSession, settings: CollectiveSettings) -> dict[str, bytes]:
    keys = _keys(settings)
    missing = await db.scalar(
        select(IdentitySuppression.key_id).where(IdentitySuppression.key_id.not_in(keys)).limit(1)
    )
    if missing is not None:
        # A missing retired key cannot be interpreted as the absence of a matching marker.
        raise CredentialStoreUnavailable()
    return keys


async def suppression_expiry(
    db: AsyncSession, settings: CollectiveSettings, issuer: str, subject: str
) -> datetime | None:
    _verified_locator(settings, issuer, subject)
    keys = await _covered_keys(db, settings)
    if not keys:
        return None
    pairs = [(key_id, _digest(key, issuer, subject)) for key_id, key in keys.items()]
    return cast(
        datetime | None,
        await db.scalar(
            select(IdentitySuppression.expires_at)
            .where(tuple_(IdentitySuppression.key_id, IdentitySuppression.digest).in_(pairs))
            .order_by(IdentitySuppression.expires_at.desc())
            .limit(1)
        ),
    )


async def record_suppressions(
    db: AsyncSession, settings: CollectiveSettings, identities: list[Identity], expiry: datetime
) -> None:
    keys = await _covered_keys(db, settings)
    key_id = settings.erasure_suppression_key_id
    if key_id not in keys or not identities:
        raise CredentialStoreUnavailable()
    for identity in identities:
        _verified_locator(settings, identity.issuer, identity.subject)
        if identity.provider != "google":
            raise CredentialStoreUnavailable()
        digest = _digest(keys[key_id], identity.issuer, identity.subject)
        row = await db.get(IdentitySuppression, (key_id, digest))
        if row is None:
            db.add(IdentitySuppression(key_id=key_id, digest=digest, expires_at=expiry))
        else:
            row.expires_at = max(row.expires_at, expiry)
