"""Durable local token transitions, exercised through existing isolated D fixtures."""

# ruff: noqa: F811, PLR2004 (shared fixtures and exact boundary assertions)
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any, TypedDict

import pytest
from mcp.server.auth.provider import TokenError
from sqlalchemy import func, select

from agents_collective.auth import oauth_tokens
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.db import utcnow
from agents_collective.models import (
    OAuthClientActivity,
    OAuthConsent,
    OAuthTokenFamily,
    OAuthTokenPair,
)
from tests_collective.test_oauth_authorization_codes import issued
from tests_collective.test_oauth_consent import Harness, http_flow  # noqa: F401


class RefreshInput(TypedDict):
    resource: str
    scopes: tuple[str, ...]


async def test_exchange_rotation_grace_and_committed_replay(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    assert await store.load_access(first.access_token) is not None
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "active"
    second = await store.rotate_refresh(
        first.refresh_token,
        h.client.client_id,
        resource=h.settings.public_base_url + "/mcp",
        scopes=("collective",),
    )
    retry = await store.rotate_refresh(
        first.refresh_token,
        h.client.client_id,
        resource=h.settings.public_base_url + "/mcp",
        scopes=("collective",),
    )
    assert (retry.access_token, retry.refresh_token) == (second.access_token, second.refresh_token)
    assert await store.load_access(first.access_token) is None
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 2
        rotated = (
            (await db.scalars(select(OAuthTokenPair).where(OAuthTokenPair.rotated_at.is_not(None))))
            .one()
            .rotated_at
        )
    assert rotated is not None
    monkeypatch.setattr(oauth_tokens, "utcnow", lambda: rotated + timedelta(seconds=30))
    with pytest.raises(TokenError):
        await store.rotate_refresh(
            first.refresh_token,
            h.client.client_id,
            resource=h.settings.public_base_url + "/mcp",
            scopes=("collective",),
        )
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "revoked"
    assert await store.load_access(second.access_token) is None


async def test_same_code_independent_transactions_no_duplicate(http_flow: Harness) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    args = await issued(h)
    outcomes = await asyncio.gather(
        store.exchange_code(**args), store.exchange_code(**args), return_exceptions=True
    )
    assert sum(isinstance(result, TokenError) for result in outcomes) == 1
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 1
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 1


async def fill_pairs(h: Harness, target: int, *, global_rows: bool = False) -> None:
    """Efficient retained tombstones; real counts, fixed production policies unchanged."""
    from uuid import uuid4

    from sqlalchemy import insert

    from agents_collective.models import OAuthClient

    async with h.factory.begin() as db:
        family = (await db.scalars(select(OAuthTokenFamily))).one()
        pair = (await db.scalars(select(OAuthTokenPair))).one()
        consent = await db.get(OAuthConsent, family.consent_id)
        client = await db.get(OAuthClient, family.client_id)
        assert consent is not None and client is not None
        families = [family.id]
        if global_rows:
            for i in range(1, 1 + (max(0, target - 127) + 127) // 128):
                cid, fid, grant = f"bulk-{i}", str(uuid4()), str(uuid4())
                db.add(
                    OAuthClient(
                        client_id=cid,
                        client_metadata={**client.client_metadata, "client_name": "fixture"},
                        created_at=family.created_at,
                    )
                )
                await db.flush()
                db.add(
                    OAuthClientActivity(
                        client_id=cid,
                        created_at=family.created_at,
                        idle_expires_at=family.created_at + timedelta(days=30),
                    )
                )
                await db.flush()
                db.add(
                    OAuthConsent(
                        **{
                            **{c.name: getattr(consent, c.name) for c in OAuthConsent.__table__.c},
                            "id": grant,
                            "client_id": cid,
                        }
                    )
                )
                await db.flush()
                db.add(
                    OAuthTokenFamily(
                        **{
                            **{
                                c.name: getattr(family, c.name)
                                for c in OAuthTokenFamily.__table__.c
                            },
                            "id": fid,
                            "client_id": cid,
                            "consent_id": grant,
                        }
                    )
                )
                families.append(fid)
            await db.flush()
        original_count = min(target, 127) if global_rows else target
        pair.generation = original_count - 1
        family.current_generation = pair.generation
        await db.flush()
        rows = []
        for i in range(1, target):
            rows.append(
                dict(
                    id=str(uuid4()),
                    family_id=(
                        families[1 + (i - original_count) // 128]
                        if i >= original_count
                        else family.id
                    ),
                    generation=(i - original_count) % 128 if i >= original_count else i - 1,
                    access_hash=f"{i:064x}",
                    refresh_hash=f"{i + 100000:064x}",
                    created_at=pair.created_at,
                    access_expires_at=pair.access_expires_at,
                    refresh_expires_at=pair.refresh_expires_at,
                    revoked_at=pair.created_at,
                )
            )
        await db.execute(insert(OAuthTokenPair), rows)


@pytest.mark.parametrize("global_rows", [False, True])
async def test_exact_pair_caps_preserve_authority_and_grace(
    http_flow: Harness, global_rows: bool
) -> None:
    from agents_collective.auth.oauth_tokens import TokenCapacityError

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    await fill_pairs(h, 8191 if global_rows else 127, global_rows=global_rows)
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    with pytest.raises(TokenCapacityError):
        await store.rotate_refresh(second.refresh_token, h.client.client_id, **kwargs)
    assert await store.load_access(second.access_token) is not None
    retry = await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    assert retry.refresh_token == second.refresh_token and retry.access_token == second.access_token
    # Sanction requires neither a slot nor decryption and must commit at capacity.
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == (
            8192 if global_rows else 128
        )


@pytest.mark.parametrize("global_rows", [False, True])
async def test_final_slot_race_admits_exactly_one_pair(
    http_flow: Harness, global_rows: bool
) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    await fill_pairs(h, 8191 if global_rows else 127, global_rows=global_rows)
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    results = await asyncio.gather(
        *(store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs) for _ in range(2))
    )
    assert results[0].refresh_token == results[1].refresh_token
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == (
            8192 if global_rows else 128
        )


async def test_capacity_initial_exchange_does_not_consume(http_flow: Harness) -> None:
    from agents_collective.auth.oauth_tokens import TokenCapacityError
    from agents_collective.models import OAuthAuthorizationCode

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    await store.exchange_code(**await issued(h))
    await fill_pairs(h, 8192, global_rows=True)
    args = await issued(h)
    with pytest.raises(TokenCapacityError):
        await store.exchange_code(**args)
    async with h.factory() as db:
        assert (
            len(
                (
                    await db.scalars(
                        select(OAuthAuthorizationCode).where(
                            OAuthAuthorizationCode.consumed_at.is_(None)
                        )
                    )
                ).all()
            )
            == 1
        )
        assert (
            len(
                (
                    await db.scalars(select(OAuthConsent).where(OAuthConsent.lifecycle == "issued"))
                ).all()
            )
            == 1
        )


@pytest.mark.parametrize("fault", ["encrypt", "decrypt", "bad-key", "corrupt"])
async def test_crypto_failure_keeps_family_and_current_pair(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from sqlalchemy import update

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    if fault != "encrypt":
        second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    if fault == "corrupt":
        async with h.factory.begin() as db:
            await db.execute(
                update(OAuthTokenPair)
                .where(OAuthTokenPair.rotated_at.is_not(None))
                .values(successor_enc="corrupt")
            )
    else:

        def fail(*args: object) -> object:
            raise ValueError("do-not-render")

        monkeypatch.setattr(oauth_tokens, "_fernet", fail)
    with pytest.raises(TokenError):
        await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    assert (
        await store.load_access(first.access_token if fault == "encrypt" else second.access_token)
        is not None
    )
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is None
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == (
            1 if fault == "encrypt" else 2
        )


async def test_rotation_clears_older_ciphertext_and_sweep_release(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    await store.rotate_refresh(second.refresh_token, h.client.client_id, **kwargs)
    async with h.factory() as db:
        rows = (await db.scalars(select(OAuthTokenPair).order_by(OAuthTokenPair.generation))).all()
        assert rows[0].successor_enc is None and rows[1].successor_enc is not None
        family = (await db.scalars(select(OAuthTokenFamily))).one()
        retention = family.retention_expires_at
    monkeypatch.setattr(oauth_tokens, "utcnow", lambda: retention - timedelta(microseconds=1))
    await store.sweep()
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None
        assert all(
            x is None for x in (await db.scalars(select(OAuthTokenPair.successor_enc))).all()
        )
        assert (await db.scalars(select(OAuthConsent.ownership_released_at))).one() is None
    monkeypatch.setattr(oauth_tokens, "utcnow", lambda: retention)
    await store.sweep()
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 0
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 0
        assert (await db.scalars(select(OAuthConsent.ownership_released_at))).one() == retention


async def test_oldest_first_bounded_terminal_reclamation(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    await store.exchange_code(**await issued(h))
    await fill_pairs(h, 1280, global_rows=True)
    async with h.factory() as db:
        family = (await db.scalars(select(OAuthTokenFamily).order_by(OAuthTokenFamily.id))).first()
        assert family is not None
        retention = family.retention_expires_at
        oldest = (
            await db.scalars(
                select(OAuthTokenFamily.id)
                .order_by(OAuthTokenFamily.retention_expires_at, OAuthTokenFamily.id)
                .limit(8)
            )
        ).all()
    monkeypatch.setattr(oauth_tokens, "utcnow", lambda: retention)
    await store.sweep()
    async with h.factory() as db:
        assert not (
            await db.scalars(select(OAuthTokenFamily.id).where(OAuthTokenFamily.id.in_(oldest)))
        ).all()
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 3
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OAuthConsent)
                .where(OAuthConsent.ownership_released_at.is_not(None))
            )
            == 8
        )
    await store.sweep()
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 0


@pytest.mark.parametrize("kind", ["access_token", "refresh_token"])
async def test_revocation_lookup_identifies_expired_disabled_grant(
    http_flow: Harness, kind: str
) -> None:
    from sqlalchemy import update

    from agents_collective.models import User

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    token = await store.exchange_code(**await issued(h))
    async with h.factory.begin() as db:
        pair = (await db.scalars(select(OAuthTokenPair))).one()
        pair.access_expires_at = pair.created_at + timedelta(microseconds=1)
        await db.execute(update(User).values(disabled_at=pair.created_at))
    assert await store.load_access(token.access_token) is None
    raw = getattr(token, kind)
    assert raw is not None
    assert await store.lookup_for_revocation(raw, h.client.client_id) is not None
    assert await store.lookup_for_revocation(raw, "foreign") is None
    await store.revoke(raw, "foreign")
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is None
    await store.revoke(raw, h.client.client_id)
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None


async def test_multifernet_rollover_grace(http_flow: Harness) -> None:
    from cryptography.fernet import Fernet

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    args: RefreshInput = dict(resource=h.settings.public_base_url + "/mcp", scopes=("collective",))
    second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **args)
    settings = h.settings.model_copy(
        update={"secret_enc_key": [Fernet.generate_key().decode(), *h.settings.secret_enc_key]}
    )
    rollover = OAuthTokenStore(h.factory, settings)
    retry = await rollover.rotate_refresh(first.refresh_token, h.client.client_id, **args)
    assert retry.refresh_token == second.refresh_token
    removed = OAuthTokenStore(
        h.factory, settings.model_copy(update={"secret_enc_key": settings.secret_enc_key[:1]})
    )
    with pytest.raises(TokenError):
        await removed.rotate_refresh(first.refresh_token, h.client.client_id, **args)
    assert await store.load_access(second.access_token) is not None


async def test_unknown_refresh_client_cannot_revoke_family(http_flow: Harness) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    token = await store.exchange_code(**await issued(h))
    with pytest.raises(TokenError):
        await store.rotate_refresh(
            token.refresh_token,
            "unregistered",
            resource=h.settings.public_base_url + "/mcp",
            scopes=("collective",),
        )
    assert await store.load_access(token.access_token) is not None


@pytest.mark.parametrize("fault", ["insert", "commit", "close"])
async def test_atomic_exchange_faults_never_publish_plaintext(
    http_flow: Harness, fault: str
) -> None:
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from agents_collective.models import OAuthAuthorizationCode

    h = http_flow
    args = await issued(h)

    class FaultSession(AsyncSession):
        async def close(self) -> None:
            await super().close()
            if fault == "close":
                raise RuntimeError("synthetic close failure")

    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        h.app.state.engine, class_=FaultSession, expire_on_commit=False
    )

    def fail_flush(session: object, *args: object) -> None:
        if fault == "insert":
            raise RuntimeError("synthetic insert failure")

    def fail_commit(session: object) -> None:
        if fault == "commit":
            raise RuntimeError("synthetic commit failure")

    from sqlalchemy.orm import Session

    event.listen(Session, "before_flush", fail_flush)
    event.listen(Session, "before_commit", fail_commit)
    try:
        with pytest.raises(RuntimeError):
            await OAuthTokenStore(factory, h.settings).exchange_code(**args)
    finally:
        event.remove(Session, "before_flush", fail_flush)
        event.remove(Session, "before_commit", fail_commit)
    async with h.factory() as db:
        assert (
            (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is not None
        ) is (fault == "close")
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == (
            "active" if fault == "close" else "issued"
        )
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == int(
            fault == "close"
        )


@pytest.mark.parametrize(
    "order", ["refresh-revoke", "revoke-refresh", "retry-rotate", "sweep-refresh"]
)
async def test_independent_refresh_revoke_sweep_races(http_flow: Harness, order: str) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    if order == "retry-rotate":
        results = await asyncio.gather(
            store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs),
            store.rotate_refresh(second.refresh_token, h.client.client_id, **kwargs),
            return_exceptions=True,
        )
        async with h.factory() as db:
            rows = (await db.scalars(select(OAuthTokenPair))).all()
            assert len(rows) <= 3
            family = (await db.scalars(select(OAuthTokenFamily))).one()
            if isinstance(results[0], TokenError):
                assert family.revoked_at is not None
    elif order == "sweep-refresh":
        await asyncio.gather(
            store.sweep(), store.rotate_refresh(second.refresh_token, h.client.client_id, **kwargs)
        )
    else:
        operations = [
            store.rotate_refresh(second.refresh_token, h.client.client_id, **kwargs),
            store.revoke(first.access_token, h.client.client_id),
        ]
        if order == "revoke-refresh":
            operations.reverse()
        await asyncio.gather(*operations, return_exceptions=True)
        assert await store.load_access(second.access_token) is None
        async with h.factory() as db:
            assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None
            assert all(
                x is not None for x in (await db.scalars(select(OAuthTokenPair.revoked_at))).all()
            )


async def test_owned_lifecycle_startup_sweep_and_cancel(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agents_collective.auth.oauth_token_http import local_token_lifespan

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    await store.rotate_refresh(
        first.refresh_token,
        h.client.client_id,
        resource=h.settings.public_base_url + "/mcp",
        scopes=("collective",),
    )
    async with h.factory() as db:
        expiry = (
            await db.scalars(
                select(OAuthTokenPair.grace_expires_at).where(
                    OAuthTokenPair.grace_expires_at.is_not(None)
                )
            )
        ).one()
    assert expiry is not None
    monkeypatch.setattr(oauth_tokens, "utcnow", lambda: expiry + timedelta(seconds=60))
    before = asyncio.all_tasks()
    async with local_token_lifespan(store):
        async with h.factory() as db:
            assert all(
                x is None for x in (await db.scalars(select(OAuthTokenPair.successor_enc))).all()
            )
        assert len(asyncio.all_tasks() - before) == 1
    assert not (asyncio.all_tasks() - before)


async def test_postcommit_busy_close_never_retries_plaintext_publication(
    http_flow: Harness,
) -> None:
    import sqlite3

    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    h = http_flow
    first = await OAuthTokenStore(h.factory, h.settings).exchange_code(**await issued(h))
    closes: list[bool] = []

    class BusyCloseSession(AsyncSession):
        async def close(self) -> None:
            await super().close()
            if not closes:
                closes.append(True)
                original = sqlite3.OperationalError("synthetic busy close")
                original.sqlite_errorcode = 5
                raise OperationalError("close", {}, original)

    store = OAuthTokenStore(
        async_sessionmaker(h.app.state.engine, class_=BusyCloseSession, expire_on_commit=False),
        h.settings,
    )
    with pytest.raises(TokenError):
        await store.rotate_refresh(
            first.refresh_token,
            h.client.client_id,
            resource=h.settings.public_base_url + "/mcp",
            scopes=("collective",),
        )
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 2


async def test_global_final_slot_race_between_distinct_current_pairs(http_flow: Harness) -> None:
    from agents_collective.auth.oauth_tokens import TokenCapacityError

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    await fill_pairs(h, 8190, global_rows=True)
    second = await store.exchange_code(**await issued(h))
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    results = await asyncio.gather(
        *(
            store.rotate_refresh(raw, h.client.client_id, **kwargs)
            for raw in [first.refresh_token, second.refresh_token]
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(x, TokenCapacityError) for x in results) == 1
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 8192


@pytest.mark.parametrize("sanction", ["wrong-client", "outside", "reused-successor"])
async def test_sanctions_at_capacity_need_no_key_and_commit(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, sanction: str
) -> None:
    from agents_collective.auth.client_registry import OAuthClientRegistry

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    await fill_pairs(h, 126)
    kwargs: RefreshInput = dict(
        resource=h.settings.public_base_url + "/mcp", scopes=("collective",)
    )
    second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **kwargs)
    await store.rotate_refresh(second.refresh_token, h.client.client_id, **kwargs)
    # Fill exact128 using another valid successor before replay tests.
    async with h.factory() as db:
        predecessor = (
            await db.scalars(
                select(OAuthTokenPair)
                .where(OAuthTokenPair.rotated_at.is_not(None))
                .order_by(OAuthTokenPair.generation.desc())
            )
        ).first()
        assert predecessor is not None
        when = predecessor.rotated_at
        assert when is not None
    if sanction == "outside":
        monkeypatch.setattr(oauth_tokens, "utcnow", lambda: when + timedelta(seconds=30))
    other = h.client.model_copy(update={"client_id": "other"})
    await OAuthClientRegistry(h.factory).register_client(other)

    def forbidden(*args: object) -> object:
        raise AssertionError("crypto must not run for sanctions")

    monkeypatch.setattr(oauth_tokens, "_fernet", forbidden)
    with pytest.raises(TokenError):
        await store.rotate_refresh(
            first.refresh_token,
            "other" if sanction == "wrong-client" else h.client.client_id,
            **kwargs,
        )
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None


@pytest.mark.parametrize(
    "mutation", ["owner", "allowlist", "client", "consent", "resource", "pair-revoked", "expiry"]
)
async def test_fresh_bearer_admission_denies_immediately(http_flow: Harness, mutation: str) -> None:
    from sqlalchemy import update

    from agents_collective.models import OAuthClient, User

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    assert await store.load_access(first.access_token) is not None
    async with h.factory.begin() as db:
        if mutation == "owner":
            await db.execute(update(User).values(disabled_at=utcnow()))
        elif mutation == "allowlist":
            store.settings = h.settings.model_copy(
                update={"allowed_principals": ["absent/subject"]}
            )
        elif mutation == "client":
            await db.execute(update(OAuthClient).values(client_metadata={}))
        elif mutation == "consent":
            now = utcnow()
            await db.execute(
                update(OAuthConsent).values(
                    lifecycle="revoked",
                    revoked_at=now,
                    terminal_at=now,
                )
            )
        elif mutation == "resource":
            await db.execute(
                update(OAuthTokenFamily).values(resource="https://foreign.example/mcp")
            )
        elif mutation == "pair-revoked":
            await db.execute(update(OAuthTokenPair).values(revoked_at=utcnow()))
        else:
            pair = (await db.scalars(select(OAuthTokenPair))).one()
            pair.access_expires_at = pair.created_at + timedelta(microseconds=1)
    assert await store.load_access(first.access_token) is None


@pytest.mark.parametrize("global_cap", [False, True])
async def test_retained_family_caps_preserve_issued_code(
    http_flow: Harness, global_cap: bool
) -> None:
    from uuid import uuid4

    from sqlalchemy import insert

    from agents_collective.auth.oauth_tokens import TokenCapacityError
    from agents_collective.models import OAuthAuthorizationCode, OAuthClient

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    await store.exchange_code(**await issued(h))
    args = await issued(h)
    limit = 1000 if global_cap else 20
    async with h.factory.begin() as db:
        family = (await db.scalars(select(OAuthTokenFamily))).one()
        consent = await db.get(OAuthConsent, family.consent_id)
        pair = (await db.scalars(select(OAuthTokenPair))).one()
        source_client = await db.get(OAuthClient, h.client.client_id)
        assert consent is not None and source_client is not None
        consents, families, pairs, clients = [], [], [], []
        for i in range(1, limit):
            grant, fid, pid = str(uuid4()), str(uuid4()), str(uuid4())
            cid = f"cap-client-{i}" if global_cap else h.client.client_id
            if global_cap:
                clients.append(
                    dict(
                        client_id=cid,
                        client_metadata=source_client.client_metadata,
                        created_at=family.created_at,
                    )
                )
            consents.append(
                {
                    **{c.name: getattr(consent, c.name) for c in OAuthConsent.__table__.c},
                    "id": grant,
                    "client_id": cid,
                }
            )
            families.append(
                {
                    **{c.name: getattr(family, c.name) for c in OAuthTokenFamily.__table__.c},
                    "id": fid,
                    "consent_id": grant,
                    "client_id": cid,
                }
            )
            pairs.append(
                {
                    **{c.name: getattr(pair, c.name) for c in OAuthTokenPair.__table__.c},
                    "id": pid,
                    "family_id": fid,
                    "access_hash": f"{i:064x}",
                    "refresh_hash": f"{i+100000:064x}",
                }
            )
        if clients:
            await db.execute(insert(OAuthClient), clients)
        await db.execute(insert(OAuthConsent), consents)
        await db.execute(insert(OAuthTokenFamily), families)
        await db.execute(insert(OAuthTokenPair), pairs)
    with pytest.raises(TokenCapacityError):
        await store.exchange_code(**args)
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == limit
        assert (
            len(
                (
                    await db.scalars(
                        select(OAuthAuthorizationCode).where(
                            OAuthAuthorizationCode.consumed_at.is_(None)
                        )
                    )
                ).all()
            )
            == 1
        )


async def test_lifecycle_sixty_second_tick_clears_due_ciphertext(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from agents_collective.auth import oauth_token_http

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    await store.rotate_refresh(
        first.refresh_token,
        h.client.client_id,
        resource=h.settings.public_base_url + "/mcp",
        scopes=("collective",),
    )
    async with h.factory() as db:
        rotated = (
            await db.scalars(
                select(OAuthTokenPair.rotated_at).where(OAuthTokenPair.rotated_at.is_not(None))
            )
        ).one()
    assert rotated is not None
    clock = [rotated]
    release, finished, waiting = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def sleep(seconds: int) -> None:
        assert seconds == 60
        waiting.set()
        await release.wait()
        release.clear()

    original = store.sweep
    calls = []

    async def sweep() -> None:
        await original()
        calls.append(True)
        if len(calls) == 2:
            finished.set()

    monkeypatch.setattr(store, "sweep", sweep)
    monkeypatch.setattr(oauth_tokens, "utcnow", lambda: clock[0])
    monkeypatch.setattr(
        oauth_token_http,
        "asyncio",
        SimpleNamespace(
            sleep=sleep,
            wait_for=asyncio.wait_for,
            create_task=asyncio.create_task,
            CancelledError=asyncio.CancelledError,
        ),
    )
    before = asyncio.all_tasks()
    async with oauth_token_http.local_token_lifespan(store):
        await asyncio.wait_for(waiting.wait(), 5)
        clock[0] = rotated + timedelta(seconds=90)
        release.set()
        await asyncio.wait_for(finished.wait(), 5)
        async with h.factory() as db:
            assert all(
                x is None for x in (await db.scalars(select(OAuthTokenPair.successor_enc))).all()
            )
    assert not (asyncio.all_tasks() - before)


@pytest.mark.parametrize("operation", ["exchange", "rotate", "revoke", "sweep", "load-refresh"])
async def test_sqlite_busy_reopens_complete_transaction(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    import sqlite3

    from sqlalchemy.exc import OperationalError

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    args = await issued(h)
    first = None if operation == "exchange" else await store.exchange_code(**args)
    from agents_collective.auth.sessions import _lock_admission

    original = _lock_admission
    calls: list[bool] = []
    from sqlalchemy.ext.asyncio import AsyncSession

    async def busy(db: AsyncSession) -> None:
        calls.append(True)
        if len(calls) < 3:
            error = sqlite3.OperationalError("synthetic lock contention")
            error.sqlite_errorcode = 5
            raise OperationalError("BEGIN IMMEDIATE", {}, error)
        await original(db)

    monkeypatch.setattr(oauth_tokens, "_lock_admission", busy)
    if operation == "exchange":
        await store.exchange_code(**args)
    elif operation == "rotate":
        assert first is not None
        await store.rotate_refresh(
            first.refresh_token,
            h.client.client_id,
            resource=h.settings.public_base_url + "/mcp",
            scopes=("collective",),
        )
    elif operation == "revoke":
        assert first is not None
        await store.revoke(first.access_token, h.client.client_id)
    elif operation == "load-refresh":
        assert first is not None and first.refresh_token is not None
        assert await store.load_refresh(first.refresh_token, h.client.client_id) is not None
    else:
        await store.sweep()
    assert len(calls) == 3


async def test_activity_new_issuance_only_and_missing_rollback(http_flow: Harness) -> None:
    from sqlalchemy import delete

    from agents_collective.models import OAuthClientActivity

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    first = await store.exchange_code(**await issued(h))
    async with h.factory() as db:
        before = await db.get(OAuthClientActivity, h.client.client_id)
        assert before is not None and before.last_token_issued_at is not None
        initial = before.last_token_issued_at
        assert before.idle_expires_at == initial + timedelta(days=30)
    args: RefreshInput = dict(resource=h.settings.public_base_url + "/mcp", scopes=("collective",))
    second = await store.rotate_refresh(first.refresh_token, h.client.client_id, **args)
    async with h.factory() as db:
        row = await db.get(OAuthClientActivity, h.client.client_id)
        assert row is not None and row.last_token_issued_at is not None
        latest = row.last_token_issued_at
        assert latest >= initial
    retry = await store.rotate_refresh(first.refresh_token, h.client.client_id, **args)
    assert retry.access_token == second.access_token
    with pytest.raises(TokenError):
        await store.rotate_refresh(
            second.refresh_token,
            h.client.client_id,
            resource="https://wrong.invalid/mcp",
            scopes=("collective",),
        )
    async with h.factory.begin() as db:
        row = await db.get(OAuthClientActivity, h.client.client_id)
        assert row is not None and row.last_token_issued_at == latest
        await db.execute(delete(OAuthClientActivity))
    with pytest.raises(TokenError):
        await store.rotate_refresh(second.refresh_token, h.client.client_id, **args)
    assert await store.load_access(second.access_token) is None
    await store.revoke(second.access_token, h.client.client_id)
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 2
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None


async def test_missing_activity_during_issuance_rolls_back_code_and_pair(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import delete

    from agents_collective.models import OAuthAuthorizationCode, OAuthClientActivity

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    args = await issued(h)
    original = store._record_issuance

    async def missing(db: Any, client_id: str, now: Any) -> None:
        await db.execute(
            delete(OAuthClientActivity).where(OAuthClientActivity.client_id == client_id)
        )
        await original(db, client_id, now)

    monkeypatch.setattr(store, "_record_issuance", missing)
    with pytest.raises(TokenError):
        await store.exchange_code(**args)
    async with h.factory() as db:
        assert await db.get(OAuthClientActivity, h.client.client_id) is not None
        assert (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is None
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 0
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "issued"


async def test_access_transaction_preserves_verified_server_provenance(http_flow: Harness) -> None:
    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    pair = await store.exchange_code(**await issued(h))
    assert pair.refresh_token is not None
    snapshot = await store.load_access(pair.access_token)
    assert snapshot is not None and snapshot.claims
    async with h.factory.begin() as db:
        verified = await store.load_access_in_transaction(db, pair.access_token)
        assert verified is not None and verified.claims == snapshot.claims
        assert set(verified.claims) == {"iss", "family_id", "pair_id"}
        row = await db.get(OAuthTokenPair, verified.claims["pair_id"])
        assert row is not None and row.family_id == verified.claims["family_id"]
        assert await store.load_access_in_transaction(db, pair.refresh_token) is None
        row.revoked_at = utcnow()
        await db.flush()
        assert await store.load_access_in_transaction(db, pair.access_token) is None
