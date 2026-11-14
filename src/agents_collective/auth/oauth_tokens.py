"""Bounded local opaque credentials. All plaintext leaves after commit AND close."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TypedDict
from uuid import uuid4

from mcp.server.auth.provider import AccessToken, TokenError
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.authorization import _stored_client
from agents_collective.auth.authorization_codes import consume_authorization_code_in_transaction
from agents_collective.auth.sessions import _fernet, _lock_admission
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.models import (
    Identity,
    OAuthClient,
    OAuthClientActivity,
    OAuthConsent,
    OAuthTokenFamily,
    OAuthTokenPair,
    User,
)
from agents_collective.security.tokens import generate_token, hash_token, verify_token
from agents_collective.services.audit_service import SYSTEM_ACTIONS, AuditAttempt

ACCESS_SECONDS = 3600
REFRESH_SECONDS = 30 * 86400
GRACE_SECONDS = 30
SWEEP_SECONDS = 60
RETENTION_SECONDS = 300
FAMILY_OWNER_CAP = 20
FAMILY_CAP = 1000
PAIR_FAMILY_CAP = 128
PAIR_CAP = 8192
PURGE_FAMILIES = 8
_ATTEMPTS = 3


class CodeExchangeInput(TypedDict):
    code: str
    client: OAuthClientInformationFull
    resource: str
    redirect_uri: str | None
    scopes: tuple[str, ...]
    code_verifier: str


class TokenCapacityError(Exception):
    """Private outcome, mapped locally because SDK 2.3 excludes temporary errors."""


def _invalid() -> TokenError:
    return TokenError("invalid_grant", "Invalid authorization grant.")


@dataclass(frozen=True, slots=True, repr=False)
class TokenIdentity:
    family_id: str
    pair_id: str
    client_id: str
    owner_user_id: str
    resource: str
    access_expires_at: datetime
    refresh_expires_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class _PlainPair:
    access: str
    refresh: str
    expires_at: datetime

    def response(self) -> OAuthToken:
        return OAuthToken(
            access_token=self.access,
            refresh_token=self.refresh,
            token_type="Bearer",  # noqa: S106 (OAuth protocol literal)
            expires_in=max(0, int((self.expires_at - utcnow()).total_seconds())),
            scope="collective",
        )


class OAuthTokenStore:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], settings: CollectiveSettings
    ) -> None:
        self.factory = sessionmaker
        self.settings = settings

    def _hash(self, raw: str) -> str:
        return hash_token(raw, pepper=self.settings.token_pepper.get_secret_value())

    def _new_pair(
        self, family: OAuthTokenFamily, now: datetime
    ) -> tuple[OAuthTokenPair, _PlainPair]:
        access = generate_token("aco", pepper=self.settings.token_pepper.get_secret_value())
        refresh = generate_token("acr", pepper=self.settings.token_pepper.get_secret_value())
        expiry = min(now + timedelta(seconds=ACCESS_SECONDS), family.refresh_expires_at)
        pair = OAuthTokenPair(
            id=str(uuid4()),
            family_id=family.id,
            generation=family.current_generation,
            access_hash=access.key_hash,
            refresh_hash=refresh.key_hash,
            created_at=now,
            access_expires_at=expiry,
            refresh_expires_at=family.refresh_expires_at,
        )
        return pair, _PlainPair(access.full_key, refresh.full_key, expiry)

    async def _capacity(
        self,
        db: AsyncSession,
        *,
        family: OAuthTokenFamily | None = None,
        owner: str | None = None,
        client: str | None = None,
    ) -> None:
        pairs = await db.scalar(select(func.count()).select_from(OAuthTokenPair)) or 0
        if pairs >= PAIR_CAP:
            raise TokenCapacityError()
        if family is not None:
            count = (
                await db.scalar(
                    select(func.count())
                    .select_from(OAuthTokenPair)
                    .where(OAuthTokenPair.family_id == family.id)
                )
                or 0
            )
            if count >= PAIR_FAMILY_CAP:
                raise TokenCapacityError()
        else:
            total = await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) or 0
            owned = (
                await db.scalar(
                    select(func.count())
                    .select_from(OAuthTokenFamily)
                    .where(
                        OAuthTokenFamily.owner_user_id == owner,
                        OAuthTokenFamily.client_id == client,
                    )
                )
                or 0
            )
            if total >= FAMILY_CAP or owned >= FAMILY_OWNER_CAP:
                raise TokenCapacityError()

    async def exchange_code(
        self,
        *,
        code: str,
        client: OAuthClientInformationFull,
        resource: str,
        redirect_uri: str | None,
        scopes: tuple[str, ...],
        code_verifier: str,
    ) -> OAuthToken:
        for attempt in range(_ATTEMPTS):
            committed = False
            try:
                async with self.factory() as db:
                    async with db.begin():
                        await _lock_admission(db)
                        await self.sweep_in_transaction(db)
                        # Validate capacity before atomic consumption.
                        from agents_collective.auth.authorization_codes import (
                            load_authorization_code_in_transaction,
                        )

                        args: CodeExchangeInput = dict(
                            code=code,
                            client=client,
                            resource=resource,
                            redirect_uri=redirect_uri,
                            scopes=scopes,
                            code_verifier=code_verifier,
                        )
                        binding = await load_authorization_code_in_transaction(
                            db, self.settings, **args
                        )
                        await self._capacity(
                            db, owner=binding.owner_user_id, client=binding.client_id
                        )
                        binding = await consume_authorization_code_in_transaction(
                            db, self.settings, **args
                        )
                        now = utcnow()
                        expiry = now + timedelta(seconds=REFRESH_SECONDS)
                        family = OAuthTokenFamily(
                            id=str(uuid4()),
                            consent_id=binding.consent_id,
                            owner_user_id=binding.owner_user_id,
                            client_id=binding.client_id,
                            resource=binding.resource,
                            scope="collective",
                            created_at=now,
                            refresh_expires_at=expiry,
                            retention_expires_at=expiry + timedelta(seconds=RETENTION_SECONDS),
                            current_generation=0,
                        )
                        db.add(family)
                        await db.flush()
                        await self._record_issuance(db, family.client_id, now)
                        pair, plain = self._new_pair(family, now)
                        db.add(pair)
                        await db.flush()
                        AuditAttempt(
                            "oauth.token_issued", "rest", actor_user=family.owner_user_id
                        ).success(db)
                    committed = True
                return plain.response()
            except OperationalError as error:
                if committed or attempt == _ATTEMPTS - 1 or not self._busy(error):
                    raise _invalid() from None
                await asyncio.sleep(0.01 * (attempt + 1))
        raise _invalid()

    @staticmethod
    async def _record_issuance(db: AsyncSession, client_id: str, now: datetime) -> None:
        # Caller already holds admission and client locks; grace retries never call this.
        result = await db.scalars(
            update(OAuthClientActivity)
            .where(OAuthClientActivity.client_id == client_id)
            .values(last_token_issued_at=now, idle_expires_at=now + timedelta(days=30))
            .returning(OAuthClientActivity.client_id)
        )
        if result.one_or_none() != client_id:
            raise _invalid()

    @staticmethod
    def _busy(error: OperationalError) -> bool:
        return getattr(error.orig, "sqlite_errorcode", None) in (5, 6)

    async def _resolve(
        self, db: AsyncSession, raw: str, *, locks: bool
    ) -> tuple[OAuthTokenFamily, OAuthTokenPair, OAuthConsent | None] | None:
        if not raw.startswith(("aco_", "acr_")):
            return None
        column = (
            OAuthTokenPair.access_hash if raw.startswith("aco_") else OAuthTokenPair.refresh_hash
        )
        identity = (
            await db.execute(
                select(OAuthTokenPair.id, OAuthTokenPair.family_id).where(column == self._hash(raw))
            )
        ).first()
        if identity is None:
            return None
        family = await db.get(OAuthTokenFamily, identity.family_id, populate_existing=True)
        if family is None:
            return None
        if locks:
            await db.scalar(
                select(OAuthClient)
                .where(OAuthClient.client_id == family.client_id)
                .with_for_update()
            )
        consent_query = (
            select(OAuthConsent)
            .where(OAuthConsent.id == family.consent_id)
            .execution_options(populate_existing=True)
        )
        consent = await db.scalar(consent_query.with_for_update() if locks else consent_query)
        if locks:
            await db.scalar(select(User).where(User.id == family.owner_user_id).with_for_update())
            family = await db.scalar(
                select(OAuthTokenFamily)
                .where(OAuthTokenFamily.id == family.id)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
        pair_query = (
            select(OAuthTokenPair)
            .where(OAuthTokenPair.id == identity.id)
            .execution_options(populate_existing=True)
        )
        pair = await db.scalar(pair_query.with_for_update() if locks else pair_query)
        if family is None or pair is None:
            return None
        return family, pair, consent

    async def _admitted(
        self, db: AsyncSession, family: OAuthTokenFamily, consent: OAuthConsent | None
    ) -> bool:
        await db.get(OAuthClientActivity, family.client_id, populate_existing=True)
        client = await _stored_client(
            db, await db.get(OAuthClient, family.client_id, populate_existing=True)
        )
        owner = await db.get(User, family.owner_user_id, populate_existing=True)
        identities = (
            await db.scalars(select(Identity).where(Identity.user_id == family.owner_user_id))
        ).all()
        return bool(
            client is not None
            and owner is not None
            and owner.disabled_at is None
            and identities
            and (
                not self.settings.allowed_principals
                or any(
                    f"{i.issuer}/{i.subject}" in self.settings.allowed_principals
                    for i in identities
                )
            )
            and consent is not None
            and consent.lifecycle == "active"
            and consent.revoked_at is None
            and consent.owner_user_id == family.owner_user_id
            and consent.client_id == family.client_id
            and consent.resource == family.resource
            and consent.scope == family.scope
            and family.resource == self.settings.public_base_url + "/mcp"
            and family.scope == "collective"
        )

    async def _revoke(
        self,
        db: AsyncSession,
        family: OAuthTokenFamily,
        consent: OAuthConsent | None,
        now: datetime,
    ) -> None:
        from agents_collective.services.task_grant_service import invalidate

        await invalidate(db, family_id=family.id)
        family.revoked_at = family.revoked_at or now
        await db.execute(
            update(OAuthTokenPair)
            .where(OAuthTokenPair.family_id == family.id)
            .values(revoked_at=now, successor_enc=None, grace_expires_at=None)
        )
        if consent is not None and consent.lifecycle == "active":
            consent.lifecycle = "revoked"
            consent.revoked_at = now
            consent.terminal_at = now

    def _identity(self, family: OAuthTokenFamily, pair: OAuthTokenPair) -> TokenIdentity:
        return TokenIdentity(
            family.id,
            pair.id,
            family.client_id,
            family.owner_user_id,
            family.resource,
            pair.access_expires_at,
            pair.refresh_expires_at,
        )

    async def lookup_for_revocation(
        self, raw_token: str, authenticated_client_id: str
    ) -> TokenIdentity | None:
        async with self.factory() as db, db.begin():
            found = await self._resolve(db, raw_token, locks=False)
            if found is not None and found[0].client_id == authenticated_client_id:
                return self._identity(found[0], found[1])
        return None

    async def revoke(self, raw_token: str, authenticated_client_id: str) -> None:
        for attempt in range(_ATTEMPTS):
            committed = False
            try:
                async with self.factory() as db:
                    async with db.begin():
                        await _lock_admission(db)
                        found = await self._resolve(db, raw_token, locks=True)
                        audit = AuditAttempt("oauth.revoke", "rest")
                        if found is not None and found[0].client_id == authenticated_client_id:
                            await self._revoke(db, found[0], found[2], utcnow())
                            audit.actor_user = found[0].owner_user_id
                        audit.success(db)
                    committed = True
                return
            except OperationalError as error:
                if committed or attempt == _ATTEMPTS - 1 or not self._busy(error):
                    raise _invalid() from None
                await asyncio.sleep(0.01 * (attempt + 1))

    async def lock_owned_family_for_retirement(
        self, db: AsyncSession, user_id: str, family_id: str | None
    ) -> tuple[OAuthTokenFamily | None, OAuthConsent | None]:
        """Caller holds admission; match the sweep and rotation lock order."""
        family = await db.get(OAuthTokenFamily, family_id) if family_id is not None else None
        consent = None
        if family is not None:
            if family.owner_user_id != user_id:
                raise _invalid()
            await db.scalar(
                select(OAuthClient)
                .where(OAuthClient.client_id == family.client_id)
                .with_for_update()
            )
            consent = await db.get(
                OAuthConsent, family.consent_id, populate_existing=True, with_for_update=True
            )
        await db.get(User, user_id, populate_existing=True, with_for_update=True)
        if family is not None:
            family = await db.get(
                OAuthTokenFamily, family.id, populate_existing=True, with_for_update=True
            )
        return family, consent

    async def revoke_retired_family(
        self,
        db: AsyncSession,
        family: OAuthTokenFamily,
        consent: OAuthConsent | None,
        now: datetime,
    ) -> None:
        await self._revoke(db, family, consent, now)

    async def admitted_family_in_transaction(
        self, db: AsyncSession, family_id: str
    ) -> OAuthTokenFamily | None:
        family = await db.get(OAuthTokenFamily, family_id, populate_existing=True)
        if family is None or family.revoked_at is not None or family.refresh_expires_at <= utcnow():
            return None
        consent = await db.get(OAuthConsent, family.consent_id, populate_existing=True)
        if not await self._admitted(db, family, consent):
            return None
        return family

    async def active_family_in_transaction(
        self, db: AsyncSession, family_id: str
    ) -> OAuthTokenFamily | None:
        family = await self.admitted_family_in_transaction(db, family_id)
        if family is None:
            return None
        live_pair = await db.scalar(
            select(OAuthTokenPair.id)
            .where(
                OAuthTokenPair.family_id == family.id,
                OAuthTokenPair.revoked_at.is_(None),
                OAuthTokenPair.rotated_at.is_(None),
                OAuthTokenPair.access_expires_at > utcnow(),
            )
            .limit(1)
        )
        return family if live_pair is not None else None

    async def load_access(self, raw_token: str) -> AccessToken | None:
        async with self.factory() as db, db.begin():
            return await self.load_access_in_transaction(db, raw_token)

    async def load_access_in_transaction(
        self, db: AsyncSession, raw_token: str
    ) -> AccessToken | None:
        if not raw_token.startswith("aco_"):
            return None
        found = await self._resolve(db, raw_token, locks=False)
        if found is None:
            return None
        family, pair, consent = found
        now = utcnow()
        if (
            family.revoked_at is not None
            or family.refresh_expires_at <= now
            or pair.revoked_at is not None
            or pair.rotated_at is not None
            or pair.access_expires_at <= now
            or not await self._admitted(db, family, consent)
        ):
            return None
        return AccessToken(
            token=raw_token,
            client_id=family.client_id,
            scopes=["collective"],
            expires_at=int(pair.access_expires_at.timestamp()),
            resource=family.resource,
            subject=family.owner_user_id,
            claims={
                "iss": self.settings.public_base_url,
                "family_id": family.id,
                "pair_id": pair.id,
            },
        )

    async def load_refresh(self, raw: str, client_id: str) -> TokenIdentity | None:
        """Sanction foreign refresh before SDK's mismatch guard; no rotation here."""
        if not raw.startswith("acr_"):
            return None
        result = None
        for attempt in range(_ATTEMPTS):
            committed = False
            try:
                async with self.factory() as db:
                    async with db.begin():
                        await _lock_admission(db)
                        request_client = await _stored_client(
                            db,
                            await db.scalar(
                                select(OAuthClient)
                                .where(OAuthClient.client_id == client_id)
                                .with_for_update()
                            ),
                        )
                        if request_client is None:
                            return None
                        found = await self._resolve(db, raw, locks=True)
                        if found is not None:
                            family, pair, consent = found
                            now = utcnow()
                            if family.client_id != client_id:
                                await self._revoke(db, family, consent, now)
                            elif (
                                family.revoked_at is None
                                and family.refresh_expires_at > now
                                and pair.refresh_expires_at > now
                                and (pair.revoked_at is None or pair.rotated_at is not None)
                                and await self._admitted(db, family, consent)
                            ):
                                result = self._identity(family, pair)
                    committed = True
                return result
            except OperationalError as error:
                if committed or attempt == _ATTEMPTS - 1 or not self._busy(error):
                    raise _invalid() from None
                await asyncio.sleep(0.01 * (attempt + 1))
        return None

    async def rotate_refresh(
        self, raw_token: str | None, client_id: str, *, resource: str, scopes: tuple[str, ...]
    ) -> OAuthToken:
        if (
            raw_token is None
            or not raw_token.startswith("acr_")
            or resource != self.settings.public_base_url + "/mcp"
            or scopes != ("collective",)
        ):
            raise _invalid()
        for attempt in range(_ATTEMPTS):
            committed = False
            try:
                plain = None
                async with self.factory() as db:
                    async with db.begin():
                        await _lock_admission(db)
                        await self.sweep_in_transaction(db)
                        request_client = await _stored_client(
                            db,
                            await db.scalar(
                                select(OAuthClient)
                                .where(OAuthClient.client_id == client_id)
                                .with_for_update()
                            ),
                        )
                        if request_client is None:
                            raise _invalid()
                        found = await self._resolve(db, raw_token, locks=True)
                        if found is not None:
                            family, pair, consent = found
                            now = utcnow()
                            successor = (
                                await db.get(OAuthTokenPair, pair.successor_id)
                                if pair.successor_id
                                else None
                            )
                            replay = pair.rotated_at is not None and (
                                now >= pair.rotated_at + timedelta(seconds=GRACE_SECONDS)
                                or successor is None
                                or successor.family_id != family.id
                                or successor.generation != family.current_generation
                                or successor.rotated_at is not None
                                or successor.revoked_at is not None
                                or successor.access_expires_at <= now
                                or successor.refresh_expires_at <= now
                            )
                            if family.client_id != client_id or replay:
                                await self._revoke(db, family, consent, now)
                            elif (
                                family.revoked_at is None
                                and family.refresh_expires_at > now
                                and pair.refresh_expires_at > now
                                and await self._admitted(db, family, consent)
                            ):
                                if pair.rotated_at is not None:
                                    plain = self._decrypt(pair, successor, family, now)
                                elif (
                                    pair.revoked_at is None
                                    and pair.generation == family.current_generation
                                ):
                                    await self._capacity(db, family=family)
                                    family.current_generation += 1
                                    await self._record_issuance(db, family.client_id, now)
                                    successor, plain = self._new_pair(family, now)
                                    encrypted = self._encrypt(successor, plain, family)
                                    await db.execute(
                                        update(OAuthTokenPair)
                                        .where(
                                            OAuthTokenPair.family_id == family.id,
                                            OAuthTokenPair.successor_id == pair.id,
                                        )
                                        .values(successor_enc=None, grace_expires_at=None)
                                    )
                                    db.add(successor)
                                    pair.rotated_at = now
                                    pair.revoked_at = now
                                    pair.successor_id = successor.id
                                    pair.successor_enc = encrypted
                                    pair.grace_expires_at = now + timedelta(seconds=GRACE_SECONDS)
                                    await db.flush()
                                if plain is not None:
                                    AuditAttempt(
                                        "oauth.token_refreshed",
                                        "rest",
                                        actor_user=family.owner_user_id,
                                    ).success(db)
                    committed = True
                # Errors here cannot roll back a deliberate sanction.
                if plain is None:
                    raise _invalid()
                return plain.response()
            except OperationalError as error:
                if committed or attempt == _ATTEMPTS - 1 or not self._busy(error):
                    raise _invalid() from None
                await asyncio.sleep(0.01 * (attempt + 1))
        raise _invalid()

    def _encrypt(self, pair: OAuthTokenPair, plain: _PlainPair, family: OAuthTokenFamily) -> str:
        try:
            payload = self._payload(pair, family, plain.access, plain.refresh)
            return _fernet(self.settings).encrypt(json.dumps(payload).encode()).decode()
        except Exception:  # noqa: S110 (opaque crypto failure must not be rendered)
            pass
        raise _invalid()

    @staticmethod
    def _payload(
        pair: OAuthTokenPair, family: OAuthTokenFamily, access: str, refresh: str
    ) -> dict[str, str | int]:
        return dict(
            pair=pair.id,
            family=family.id,
            generation=pair.generation,
            client=family.client_id,
            owner=family.owner_user_id,
            consent=family.consent_id,
            resource=family.resource,
            scope=family.scope,
            access_expiry=pair.access_expires_at.isoformat(),
            refresh_expiry=pair.refresh_expires_at.isoformat(),
            access=access,
            refresh=refresh,
        )

    def _decrypt(
        self,
        predecessor: OAuthTokenPair,
        successor: OAuthTokenPair | None,
        family: OAuthTokenFamily,
        now: datetime,
    ) -> _PlainPair:
        try:
            if (
                successor is None
                or predecessor.successor_enc is None
                or predecessor.grace_expires_at is None
                or predecessor.grace_expires_at <= now
            ):
                raise ValueError
            data = json.loads(_fernet(self.settings).decrypt(predecessor.successor_enc.encode()))
            access, refresh = data["access"], data["refresh"]
            if (
                data != self._payload(successor, family, access, refresh)
                or not verify_token(
                    access,
                    stored_hash=successor.access_hash,
                    pepper=self.settings.token_pepper.get_secret_value(),
                )
                or not verify_token(
                    refresh,
                    stored_hash=successor.refresh_hash,
                    pepper=self.settings.token_pepper.get_secret_value(),
                )
            ):
                raise ValueError
            return _PlainPair(access, refresh, successor.access_expires_at)
        except Exception:  # noqa: S110 (opaque crypto failure must not be rendered)
            pass
        raise _invalid()

    async def sweep_in_transaction(self, db: AsyncSession) -> None:
        """Caller holds admission; no crypto, all grace clearing plus <=8 purges."""
        now = utcnow()
        await db.execute(
            update(OAuthTokenPair)
            .where(OAuthTokenPair.grace_expires_at <= now)
            .values(successor_enc=None, grace_expires_at=None)
        )
        candidates = (
            await db.scalars(
                select(OAuthTokenFamily.id)
                .where(
                    (OAuthTokenFamily.refresh_expires_at <= now)
                    & (
                        (OAuthTokenFamily.revoked_at.is_(None))
                        | (OAuthTokenFamily.retention_expires_at <= now)
                    )
                )
                .order_by(OAuthTokenFamily.retention_expires_at, OAuthTokenFamily.id)
                .limit(PURGE_FAMILIES)
            )
        ).all()
        for family_id in candidates:
            family = await db.get(OAuthTokenFamily, family_id)
            if family is None:
                continue
            await db.scalar(
                select(OAuthClient)
                .where(OAuthClient.client_id == family.client_id)
                .with_for_update()
            )
            consent = await db.scalar(
                select(OAuthConsent).where(OAuthConsent.id == family.consent_id).with_for_update()
            )
            await db.scalar(select(User).where(User.id == family.owner_user_id).with_for_update())
            await db.scalar(
                select(OAuthTokenFamily).where(OAuthTokenFamily.id == family_id).with_for_update()
            )
            await self._revoke(db, family, consent, now)
            if family.retention_expires_at > now:
                continue
            consent_id = family.consent_id
            await db.execute(delete(OAuthTokenPair).where(OAuthTokenPair.family_id == family.id))
            await db.delete(family)
            await db.flush()
            remains = await db.scalar(
                select(OAuthTokenFamily.id).where(OAuthTokenFamily.consent_id == consent_id)
            )
            if remains is None:
                await db.execute(
                    update(OAuthConsent)
                    .where(OAuthConsent.id == consent_id, OAuthConsent.lifecycle == "revoked")
                    .values(ownership_released_at=now)
                )

    async def sweep(self) -> None:
        audit = AuditAttempt(SYSTEM_ACTIONS["oauth_sweep"], "system")
        for attempt in range(_ATTEMPTS):
            committed = False
            try:
                async with self.factory() as db:
                    async with db.begin():
                        await _lock_admission(db)
                        await self.sweep_in_transaction(db)
                        audit.recorded = False
                        audit.success(db)
                    committed = True
                return
            except OperationalError as error:
                if committed or attempt == _ATTEMPTS - 1 or not self._busy(error):
                    await audit.failed(self.factory, denied=False, required=False)
                    raise _invalid() from None
                await asyncio.sleep(0.01 * (attempt + 1))
