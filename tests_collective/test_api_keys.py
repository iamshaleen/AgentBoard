"""Real-dialect owner, lifetime, atomicity, retention and concurrency contracts."""

# ruff: noqa: PLR2004, S106, PLR0915
from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth import api_keys as service
from agents_collective.auth.api_keys import (
    issue_api_key,
    list_api_keys,
    revoke_api_key,
    verify_api_key,
)
from agents_collective.db import utcnow
from agents_collective.errors import (
    CredentialStoreUnavailable,
    ForbiddenRole,
    QuotaExceeded,
    Unauthorized,
    ValidationFailed,
)
from agents_collective.logging import JsonFormatter
from agents_collective.models import ApiKey, Audit, Identity, User
from agents_collective.security.tokens import GeneratedToken, generate_token, hash_token


async def test_committed_issue_owner_separation_idempotent_revoke(key_store: Any) -> None:
    factory, settings, owner, foreign = key_store
    issued = await issue_api_key(factory, settings, owner, "  laptop  ")
    assert issued.full_key not in repr(issued)
    assert issued.metadata.name == "laptop"
    assert issued.metadata.expires_at - issued.metadata.created_at == timedelta(days=30)
    assert (await verify_api_key(factory, settings, issued.full_key)).user_id == owner
    assert await list_api_keys(factory, settings, foreign) == []
    await revoke_api_key(factory, settings, foreign, issued.metadata.id)
    assert (
        await verify_api_key(factory, settings, issued.full_key)
    ).credential_id == issued.metadata.id
    await revoke_api_key(factory, settings, owner, issued.metadata.id)
    await revoke_api_key(factory, settings, owner, issued.metadata.id)
    await revoke_api_key(factory, settings, owner, str(uuid4()))
    with pytest.raises(Unauthorized):
        await verify_api_key(factory, settings, issued.full_key)
    async with factory() as db:
        actions = list(
            await db.scalars(select(Audit.action).where(Audit.target == issued.metadata.id))
        )
        assert actions == ["api_key.created", "api_key.revoked"]
        row = await db.get(ApiKey, issued.metadata.id)
        assert row.key_hash == hash_token(
            issued.full_key, pepper=settings.token_pepper.get_secret_value()
        )
        assert issued.full_key not in str((await db.execute(select(ApiKey.__table__))).all())


@pytest.mark.parametrize("ttl", [None, True, False, 1.5, 0, -1, 91, "30"])
async def test_service_rejects_ttl_representations(key_store: Any, ttl: object) -> None:
    factory, settings, owner, _ = key_store
    with pytest.raises(ValidationFailed):
        await issue_api_key(factory, settings, owner, "valid", expires_in_days=ttl)
    assert await list_api_keys(factory, settings, owner) == []


@pytest.mark.parametrize("name", [None, "", " \t ", "n" * 41, 42])
async def test_service_rejects_bad_name(key_store: Any, name: object) -> None:
    factory, settings, owner, _ = key_store
    with pytest.raises(ValidationFailed):
        await issue_api_key(factory, settings, owner, name)


async def test_min_max_expiry_and_monotonic_last_use(
    key_store: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, settings, owner, _ = key_store
    issued = await issue_api_key(factory, settings, owner, "min", expires_in_days=1)
    maximum = await issue_api_key(factory, settings, owner, "max", expires_in_days=90)
    assert maximum.metadata.expires_at - maximum.metadata.created_at == timedelta(days=90)
    start = issued.metadata.created_at
    monkeypatch.setattr(service, "utcnow", lambda: start + timedelta(seconds=61))
    await verify_api_key(factory, settings, issued.full_key)
    for seconds in [0, 60, 100]:
        monkeypatch.setattr(
            service, "utcnow", lambda seconds=seconds: start + timedelta(seconds=seconds)
        )
        await verify_api_key(factory, settings, issued.full_key)
        assert (await list_api_keys(factory, settings, owner))[0].last_used_at == start + timedelta(
            seconds=61
        )
    monkeypatch.setattr(
        service, "utcnow", lambda: issued.metadata.expires_at - timedelta(microseconds=1)
    )
    await verify_api_key(factory, settings, issued.full_key)
    for delta in [0, 1]:
        monkeypatch.setattr(
            service,
            "utcnow",
            lambda delta=delta: issued.metadata.expires_at + timedelta(seconds=delta),
        )
        with pytest.raises(Unauthorized):
            await verify_api_key(factory, settings, issued.full_key)


@pytest.mark.parametrize(
    "change",
    ["missing", "provider", "issuer", "uuid", "disabled", "deleted", "allowlist", "unconfigured"],
)
async def test_every_operation_rechecks_admission(key_store: Any, change: str) -> None:
    factory, settings, owner, _ = key_store
    issued = await issue_api_key(factory, settings, owner, "before")
    async with factory.begin() as db:
        if change == "missing":
            await db.execute(delete(Identity).where(Identity.user_id == owner))
        elif change in {"provider", "issuer", "uuid"}:
            field, value = {
                "provider": ("provider", "github"),
                "issuer": ("issuer", "https://bbbbbbbbbbbbbbbbbbbb.supabase.co/auth/v1"),
                "uuid": ("subject", owner.upper()),
            }[change]
            await db.execute(
                update(Identity).where(Identity.user_id == owner).values(**{field: value})
            )
        elif change == "disabled":
            await db.execute(update(User).where(User.id == owner).values(disabled_at=utcnow()))
        elif change == "deleted":
            await db.execute(delete(User).where(User.id == owner))
    if change == "allowlist":
        settings = settings.model_copy(
            update={"allowed_principals": ["wrong-project/wrong-subject"]}
        )
    elif change == "unconfigured":
        settings = settings.model_copy(update={"supabase_url": ""})
    operations: list[Callable[[], Awaitable[Any]]] = [
        lambda: issue_api_key(factory, settings, owner, "denied"),
        lambda: list_api_keys(factory, settings, owner),
        lambda: revoke_api_key(factory, settings, owner, issued.metadata.id),
    ]
    for operation in operations:
        with pytest.raises(ForbiddenRole):
            await operation()
    with pytest.raises(Unauthorized):
        await verify_api_key(factory, settings, issued.full_key)
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "api_key.created")
            )
            == 1
        )
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "api_key.revoked")
            )
            == 0
        )


async def test_readmission_and_wrong_pepper_do_not_revive_key(key_store: Any) -> None:
    factory, settings, owner, _ = key_store
    async with factory() as db:
        identity = (await db.scalars(select(Identity).where(Identity.user_id == owner))).one()
    admitted = settings.model_copy(
        update={"allowed_principals": [f"{identity.issuer}/{identity.subject}"]}
    )
    issued = await issue_api_key(factory, admitted, owner, "admitted")
    with pytest.raises(Unauthorized):
        await verify_api_key(
            factory,
            settings.model_copy(update={"token_pepper": type(settings.token_pepper)("wrong" * 10)}),
            issued.full_key,
        )
    await revoke_api_key(factory, settings, owner, issued.metadata.id)
    with pytest.raises(Unauthorized):
        await verify_api_key(factory, admitted, issued.full_key)


async def test_cap_race_and_expired_cap_recovery(
    key_store: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, settings, owner, _ = key_store
    settings = settings.model_copy(update={"api_keys_per_user_max": 1})
    outcomes = await asyncio.gather(
        *(issue_api_key(factory, settings, owner, "race") for _ in range(2)), return_exceptions=True
    )
    assert sum(isinstance(result, QuotaExceeded) for result in outcomes) == 1
    key = (await list_api_keys(factory, settings, owner))[0]
    monkeypatch.setattr(service, "utcnow", lambda: key.expires_at)
    await issue_api_key(factory, settings, owner, "replacement")
    assert len(await list_api_keys(factory, settings, owner)) == 2


async def _terminal_rows(factory: Any, owner: str, count: int, now: Any) -> None:
    async with factory.begin() as db:
        for i in range(count):
            db.add(
                ApiKey(
                    id=str(uuid4()),
                    user_id=owner,
                    name="terminal",
                    key_prefix=f"{i:08d}",
                    key_hash=f"{i:064d}",
                    created_at=now - timedelta(days=100),
                    expires_at=now - timedelta(days=40),
                    revoked_at=now - timedelta(days=31) if i % 2 else None,
                )
            )


async def test_retention_bounds_churn_cleanup_and_foreign_audit_preservation(
    key_store: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, settings, owner, foreign = key_store
    now = utcnow()
    await _terminal_rows(factory, owner, 100, now)
    foreign_key = await issue_api_key(factory, settings, foreign, "foreign")
    monkeypatch.setattr(service, "utcnow", lambda: now)
    before = await list_api_keys(factory, settings, owner)
    assert len(before) == 100  # read-only
    await revoke_api_key(factory, settings, owner, "unknown")
    assert len(await list_api_keys(factory, settings, owner)) == 100
    issued = await issue_api_key(factory, settings, owner, "reclaims")
    assert len(await list_api_keys(factory, settings, owner)) == 51
    await revoke_api_key(factory, settings, owner, issued.metadata.id)
    remaining = await list_api_keys(factory, settings, owner)
    assert [key.id for key in remaining] == [issued.metadata.id]
    await revoke_api_key(factory, settings, owner, before[0].id)  # purged, still a no-op
    assert (await verify_api_key(factory, settings, foreign_key.full_key)).user_id == foreign
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.target == issued.metadata.id)
            )
            == 2
        )
    # Churn during the retention window deliberately exhausts the hard retained cap.
    async with factory.begin() as db:
        for i in range(99):
            db.add(
                ApiKey(
                    id=str(uuid4()),
                    user_id=owner,
                    name="recent",
                    key_prefix=f"r{i:07d}",
                    key_hash=f"r{i:063d}",
                    created_at=now - timedelta(days=2),
                    expires_at=now - timedelta(days=1),
                )
            )
    with pytest.raises(QuotaExceeded):
        await issue_api_key(factory, settings, owner, "no retained room")
    assert len(await list_api_keys(factory, settings, owner)) == 100
    monkeypatch.setattr(service, "utcnow", lambda: now + timedelta(days=31))
    await issue_api_key(factory, settings, owner, "after retention")
    assert len(await list_api_keys(factory, settings, owner)) == 51


async def test_failed_issue_rolls_back_cleanup_and_audit(key_store: Any) -> None:
    factory, settings, owner, _ = key_store
    await _terminal_rows(factory, owner, 55, utcnow())
    settings = settings.model_copy(update={"api_keys_per_user_max": 1})
    await issue_api_key(factory, settings, owner, "live")  # deletes 50
    with pytest.raises(QuotaExceeded):
        await issue_api_key(factory, settings, owner, "denied")  # its cleanup must roll back
    assert len(await list_api_keys(factory, settings, owner)) == 6


async def test_prefix_only_retry_and_collision_exhaustion(
    key_store: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, settings, owner, _ = key_store
    first = await issue_api_key(factory, settings, owner, "original")
    prefix = first.full_key[3:11]
    collision = GeneratedToken("ac_" + prefix + "_" + "s" * 43, prefix, "f" * 64)
    replacement = generate_token("ac", pepper=settings.token_pepper.get_secret_value())
    generated = iter([collision, replacement])
    monkeypatch.setattr(service, "generate_token", lambda *args, **kwargs: next(generated))
    issued = await issue_api_key(factory, settings, owner, "retry")
    assert issued.full_key == replacement.full_key
    monkeypatch.setattr(service, "generate_token", lambda *args, **kwargs: collision)
    with pytest.raises(CredentialStoreUnavailable):
        await issue_api_key(factory, settings, owner, "exhausted")
    # A duplicate hash with a fresh prefix is not retryable, on each actual dialect.
    duplicate_hash = GeneratedToken(
        "synthetic",
        "newprefx",
        hash_token(first.full_key, pepper=settings.token_pepper.get_secret_value()),
    )
    calls = []

    def same_hash(*args: Any, **kwargs: Any) -> GeneratedToken:
        calls.append(1)
        return duplicate_hash

    monkeypatch.setattr(service, "generate_token", same_hash)
    with pytest.raises(CredentialStoreUnavailable) as raised:
        await issue_api_key(factory, settings, owner, "hash collision")
    assert calls == [1]
    assert raised.value.__cause__ is None and raised.value.__context__ is None
    assert len(await list_api_keys(factory, settings, owner)) == 2


@pytest.mark.parametrize("failure", ["flush", "commit", "rollback", "close"])
async def test_db_failure_boundary_strips_real_params_logs_and_context(
    key_store: Any, monkeypatch: pytest.MonkeyPatch, failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    factory, settings, owner, _ = key_store
    marker = "synthetic-driver-hash-" + "a" * 64
    error = OperationalError("INSERT key_hash=:hash", {"hash": marker}, OSError(marker))
    original_flush = AsyncSession.flush

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise error

    # Transaction context commits via sync_session, not AsyncSession.commit.
    from sqlalchemy.orm import Session

    if failure == "commit":
        from sqlalchemy import event

        def commit_error(session: Any) -> None:
            if not session.in_nested_transaction():
                raise error

        event.listen(Session, "before_commit", commit_error)
    elif failure == "close":
        original_close = AsyncSession.close

        async def close_error(self: AsyncSession) -> None:
            await original_close(self)
            raise error

        monkeypatch.setattr(AsyncSession, "close", close_error)
    elif failure == "rollback":

        async def flush_error(self: AsyncSession, *args: Any, **kwargs: Any) -> Any:
            await original_flush(self, *args, **kwargs)
            raise error

        monkeypatch.setattr(AsyncSession, "flush", flush_error)
        from sqlalchemy.orm import SessionTransaction

        original_rollback = SessionTransaction.rollback
        rollback_calls: list[bool] = []

        def rollback_error(self: Any, *args: Any, **kwargs: Any) -> None:
            original_rollback(self, *args, **kwargs)
            rollback_calls.append(True)
            raise error

        monkeypatch.setattr(SessionTransaction, "rollback", rollback_error)
    else:
        monkeypatch.setattr(AsyncSession, "flush", broken)
    try:
        with caplog.at_level(logging.WARNING), pytest.raises(CredentialStoreUnavailable) as raised:
            await issue_api_key(factory, settings, owner, "failure")
        assert raised.value.__cause__ is None and raised.value.__context__ is None
        formatted = "\n".join(JsonFormatter().format(record) for record in caplog.records)
        assert marker not in formatted and "INSERT" not in formatted
        if failure == "rollback":
            assert rollback_calls
    finally:
        if failure == "commit":
            event.remove(Session, "before_commit", commit_error)
    monkeypatch.undo()
    if failure != "close":  # disposal failure may follow a committed issuance; no secret returned
        assert await list_api_keys(factory, settings, owner) == []


async def test_revoke_vs_lookup_and_cleanup_interleavings(key_store: Any) -> None:
    factory, settings, owner, _ = key_store
    issued = await issue_api_key(factory, settings, owner, "race")
    await asyncio.gather(
        verify_api_key(factory, settings, issued.full_key),
        revoke_api_key(factory, settings, owner, issued.metadata.id),
        return_exceptions=True,
    )
    with pytest.raises(Unauthorized):
        await verify_api_key(factory, settings, issued.full_key)
    await _terminal_rows(factory, owner, 55, utcnow())
    outcomes = await asyncio.gather(
        issue_api_key(factory, settings, owner, "one"),
        issue_api_key(factory, settings, owner, "two"),
    )
    assert len(outcomes) == 2
    keys = await list_api_keys(factory, settings, owner)
    assert len(keys) == 3 and keys[0].revoked_at is not None


def test_unknown_and_non_prefix_integrity_diagnostics_fail_closed() -> None:
    for original in [
        sqlite3.IntegrityError("UNIQUE constraint failed: ac_api_keys.key_hash"),
        sqlite3.IntegrityError("FOREIGN KEY constraint failed"),
        sqlite3.IntegrityError("CHECK constraint failed"),
        OSError("unknown"),
    ]:
        assert not service._is_prefix_conflict(IntegrityError("statement", {}, original))


async def test_failed_revoke_audit_commit_rolls_back_transition(key_store: Any) -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    factory, settings, owner, _ = key_store
    issued = await issue_api_key(factory, settings, owner, "revoke rollback")
    marker = "synthetic-revoke-commit-hash-" + "b" * 64

    def fail_commit(session: Any) -> None:
        raise OperationalError("UPDATE key_hash=:hash", {"hash": marker}, OSError(marker))

    event.listen(Session, "before_commit", fail_commit)
    try:
        with pytest.raises(CredentialStoreUnavailable) as raised:
            await revoke_api_key(factory, settings, owner, issued.metadata.id)
        assert raised.value.__cause__ is None and raised.value.__context__ is None
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert (await verify_api_key(factory, settings, issued.full_key)).user_id == owner
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(Audit.target == issued.metadata.id, Audit.action == "api_key.revoked")
            )
            == 0
        )


async def test_retention_cutoff_is_inclusive_and_live_foreign_rows_survive(
    key_store: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, settings, owner, foreign = key_store
    now = utcnow()
    live = await issue_api_key(factory, settings, owner, "live")
    other = await issue_api_key(factory, settings, foreign, "foreign")
    ids = [str(uuid4()) for _ in range(3)]
    cutoff = now - timedelta(days=30)
    async with factory.begin() as db:
        for i, delta in enumerate([-1, 0, 1]):
            db.add(
                ApiKey(
                    id=ids[i],
                    user_id=owner,
                    name="cutoff",
                    key_prefix=f"bound{i:03d}",
                    key_hash=f"boundary{i:056d}",
                    created_at=now - timedelta(days=40),
                    expires_at=cutoff + timedelta(microseconds=delta),
                )
            )
    monkeypatch.setattr(service, "utcnow", lambda: now)
    await issue_api_key(factory, settings, owner, "cleanup")
    remaining = {key.id for key in await list_api_keys(factory, settings, owner)}
    assert ids[0] not in remaining and ids[1] not in remaining and ids[2] in remaining
    assert live.metadata.id in remaining
    assert (await verify_api_key(factory, settings, other.full_key)).user_id == foreign
