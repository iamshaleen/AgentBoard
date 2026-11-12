"""Local browser state admission, one-use pending flows and session rotation."""

# ruff: noqa: PLR2004  (HTTP status contract assertion)

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.auth.sessions import (
    cleanup_auth_state,
    consume_pending,
    create_pending,
    issue_session,
    require_console_user,
    resolve_user,
    revoke_session,
)
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import ConsoleSession, Identity, LoginPending, User


def _settings(**overrides: Any) -> CollectiveSettings:
    values: dict[str, Any] = {
        "supabase_url": "https://hrergvrsimjmcehxdmon.supabase.co",
        "supabase_publishable_key": "sb_publishable_fake_test_key",
        "token_pepper": "p" * 32,
        "secret_enc_key": Fernet.generate_key().decode(),
    }
    values.update(overrides)
    return CollectiveSettings(_env_file=None, **values)


def _identity(
    subject: str | None = None, email: str = "first@example.test"
) -> dict[str, str | None]:
    return {
        "id": subject or str(uuid.uuid4()),
        "issuer": "https://hrergvrsimjmcehxdmon.supabase.co/auth/v1",
        "email": email,
        "display_name": "Example User",
    }


async def test_identity_reuse_and_email_is_never_an_account_key(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    settings = _settings()
    subject = str(uuid.uuid4())
    first = await resolve_user(factory, settings, _identity(subject, "same@example.test"))
    again = await resolve_user(factory, settings, _identity(subject, "changed@example.test"))
    separate = await resolve_user(factory, settings, _identity(email="same@example.test"))
    assert first.id == again.id and first.id != subject
    assert separate.id not in {first.id, subject}
    async with factory() as db:
        assert (
            await db.scalar(select(Identity).where(Identity.issuer == _identity()["issuer"]))
            is not None
        )
        assert await db.scalar(select(User).where(User.email == "same@example.test")) is not None


async def test_allowed_principals_and_disabled_identity_refuse(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    settings = _settings(
        allowed_principals="https://hrergvrsimjmcehxdmon.supabase.co/auth/v1/" + str(uuid.uuid4())
    )
    with pytest.raises(CollectiveError):
        await resolve_user(factory, settings, _identity())
    settings = _settings()
    user = await resolve_user(factory, settings, _identity())
    async with factory.begin() as db:
        await db.execute(update(User).where(User.id == user.id).values(disabled_at=utcnow()))
    with pytest.raises(Unauthorized):
        await issue_session(factory, settings, user.id)


async def test_session_rotation_expiry_and_logout_revoke(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    settings = _settings()
    user = await resolve_user(factory, settings, _identity())
    old = await issue_session(factory, settings, user.id)
    await require_console_user(factory, settings, old.credential)
    first_read = await require_console_user(factory, settings, old.credential)
    second_read = await require_console_user(factory, settings, old.credential)
    assert first_read.csrf_token == second_read.csrf_token
    async with factory() as db:
        stored = await db.scalar(select(ConsoleSession).where(ConsoleSession.user_id == user.id))
        assert stored is not None and stored.csrf_hash != first_read.csrf_token
        assert not hasattr(stored, "credential")
    new = await issue_session(factory, settings, user.id, replaced_credential=old.credential)
    with pytest.raises(Unauthorized):
        await require_console_user(factory, settings, old.credential)
    await revoke_session(factory, settings, new)
    with pytest.raises(Unauthorized):
        await require_console_user(factory, settings, new.credential)


async def test_active_session_cap_revokes_oldest(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    settings = _settings(console_sessions_per_user_max=2)
    user = await resolve_user(factory, settings, _identity())
    first = await issue_session(factory, settings, user.id)
    second = await issue_session(factory, settings, user.id)
    third = await issue_session(factory, settings, user.id)
    with pytest.raises(Unauthorized):
        await require_console_user(factory, settings, first.credential)
    await require_console_user(factory, settings, second.credential)
    await require_console_user(factory, settings, third.credential)


async def test_pending_expiry_cap_cleanup_and_live_row_preservation(
    memory_engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(memory_engine)
    settings = _settings(login_pending_max=2)
    first = await create_pending(factory, settings)
    second = await create_pending(factory, settings)
    with pytest.raises(CollectiveError) as error:
        await create_pending(factory, settings)
    assert error.value.status == 429
    await consume_pending(factory, settings, first.browser_token)
    async with factory() as db, db.begin():
        await cleanup_auth_state(db, now=utcnow())
    async with factory() as db:
        live_rows = (
            await db.scalars(select(LoginPending).where(LoginPending.expires_at > utcnow()))
        ).all()
        assert len(live_rows) == 1
    await consume_pending(factory, settings, second.browser_token)
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, second.browser_token)


async def test_pending_consumption_is_single_use_under_concurrency(
    file_engine: AsyncEngine,
) -> None:
    await upgrade_to_head_async(file_engine)
    factory = async_sessionmaker(file_engine)
    settings = _settings()
    pending = await create_pending(factory, settings)
    outcomes = await asyncio.gather(
        consume_pending(factory, settings, pending.browser_token),
        consume_pending(factory, settings, pending.browser_token),
        return_exceptions=True,
    )
    assert sum(isinstance(item, tuple) for item in outcomes) == 1
    assert sum(isinstance(item, Unauthorized) for item in outcomes) == 1


async def test_first_login_race_creates_one_user_and_identity(file_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(file_engine)
    factory = async_sessionmaker(file_engine)
    settings = _settings()
    identity = _identity()
    first, second = await asyncio.gather(
        resolve_user(factory, settings, identity), resolve_user(factory, settings, identity)
    )
    assert first.id == second.id and first.id != identity["id"]
    async with factory() as db:
        assert (
            await db.scalar(select(func.count()).select_from(User).where(User.id == first.id)) == 1
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Identity)
                .where(Identity.issuer == identity["issuer"], Identity.subject == identity["id"])
            )
            == 1
        )


async def test_concurrent_session_issue_is_serialized_on_file_sqlite(
    file_engine: AsyncEngine,
) -> None:
    await upgrade_to_head_async(file_engine)
    factory = async_sessionmaker(file_engine)
    settings = _settings(console_sessions_per_user_max=1)
    user = await resolve_user(factory, settings, _identity())
    first, second = await asyncio.gather(
        issue_session(factory, settings, user.id), issue_session(factory, settings, user.id)
    )
    outcomes = await asyncio.gather(
        require_console_user(factory, settings, first.credential),
        require_console_user(factory, settings, second.credential),
        return_exceptions=True,
    )
    assert sum(isinstance(item, Unauthorized) for item in outcomes) == 1
    assert sum(not isinstance(item, BaseException) for item in outcomes) == 1
    async with factory() as db:
        rows = (
            await db.scalars(
                select(ConsoleSession).where(
                    ConsoleSession.user_id == user.id, ConsoleSession.revoked_at.is_(None)
                )
            )
        ).all()
    assert len(rows) == 1


@pytest.mark.postgres
async def test_postgres_pending_consumption_race(pg_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(pg_engine)
    factory = async_sessionmaker(pg_engine)
    settings = _settings()
    pending = await create_pending(factory, settings)
    outcomes = await asyncio.gather(
        consume_pending(factory, settings, pending.browser_token),
        consume_pending(factory, settings, pending.browser_token),
        return_exceptions=True,
    )
    assert sum(isinstance(item, tuple) for item in outcomes) == 1
    assert sum(isinstance(item, Unauthorized) for item in outcomes) == 1


@pytest.mark.postgres
async def test_postgres_first_login_race_creates_one_identity(pg_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(pg_engine)
    factory = async_sessionmaker(pg_engine)
    settings = _settings()
    identity = _identity()
    first, second = await asyncio.gather(
        resolve_user(factory, settings, identity), resolve_user(factory, settings, identity)
    )
    assert first.id == second.id and first.id != identity["id"]
    async with factory() as db:
        assert (
            await db.scalar(select(func.count()).select_from(User).where(User.id == first.id)) == 1
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Identity)
                .where(Identity.issuer == identity["issuer"], Identity.subject == identity["id"])
            )
            == 1
        )


@pytest.mark.postgres
async def test_postgres_concurrent_session_issue_respects_cap(pg_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(pg_engine)
    factory = async_sessionmaker(pg_engine)
    settings = _settings(console_sessions_per_user_max=1)
    user = await resolve_user(factory, settings, _identity())
    first, second = await asyncio.gather(
        issue_session(factory, settings, user.id), issue_session(factory, settings, user.id)
    )
    outcomes = await asyncio.gather(
        require_console_user(factory, settings, first.credential),
        require_console_user(factory, settings, second.credential),
        return_exceptions=True,
    )
    assert sum(isinstance(item, Unauthorized) for item in outcomes) == 1
    assert sum(not isinstance(item, BaseException) for item in outcomes) == 1
    async with factory() as db:
        rows = (
            await db.scalars(
                select(ConsoleSession).where(
                    ConsoleSession.user_id == user.id, ConsoleSession.revoked_at.is_(None)
                )
            )
        ).all()
    assert len(rows) == 1


async def test_retained_key_decrypts_and_first_key_encrypts(memory_engine: AsyncEngine) -> None:
    from cryptography.fernet import InvalidToken

    factory = async_sessionmaker(memory_engine)
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    before = _settings(secret_enc_key=[old])
    pending = await create_pending(factory, before)
    after = _settings(secret_enc_key=[new, old])
    assert (await consume_pending(factory, after, pending.browser_token))[0] == pending.verifier
    with pytest.raises(Unauthorized):
        await consume_pending(factory, after, pending.browser_token)
    fresh = await create_pending(factory, after)
    async with factory() as db:
        row = await db.scalar(select(LoginPending))
        assert row is not None
        blob = row.verifier_enc.encode()
    assert Fernet(new.encode()).decrypt(blob).decode() == fresh.verifier
    with pytest.raises(InvalidToken):
        Fernet(old.encode()).decrypt(blob)


@pytest.mark.parametrize("offset", [-1, 0, 1])
async def test_actual_session_and_pending_expiry_boundaries(
    memory_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    offset: int,
) -> None:
    from agents_collective.auth import sessions

    factory, settings = (
        async_sessionmaker(memory_engine),
        _settings(console_session_ttl_seconds=300),
    )
    start = utcnow()
    monkeypatch.setattr(sessions, "utcnow", lambda: start)
    user = await resolve_user(factory, settings, _identity())
    session = await issue_session(factory, settings, user.id)
    pending = await create_pending(factory, settings)
    async with factory() as db:
        row = await db.scalar(select(LoginPending))
        assert row is not None and (row.expires_at - row.created_at).total_seconds() == 300
    monkeypatch.setattr(sessions, "utcnow", lambda: start + timedelta(seconds=300 + offset))
    if offset < 0:
        assert (
            await require_console_user(factory, settings, session.credential)
        ).csrf_token == session.csrf_token
        assert (await consume_pending(factory, settings, pending.browser_token))[
            0
        ] == pending.verifier
        async with factory() as db:
            stored = await db.scalar(select(ConsoleSession))
            assert stored is not None and stored.expires_at == start + timedelta(seconds=300)
    else:
        with pytest.raises(Unauthorized):
            await require_console_user(factory, settings, session.credential)
        with pytest.raises(Unauthorized):
            await consume_pending(factory, settings, pending.browser_token)


@pytest.mark.parametrize(
    "failure", ["removed_key", "corrupt", "wrong_binding", "expired", "replaced"]
)
async def test_key_rotation_cannot_revive_invalid_flow(
    memory_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    from agents_collective.auth import sessions

    factory = async_sessionmaker(memory_engine)
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    settings = _settings(secret_enc_key=[old])
    start = utcnow()
    monkeypatch.setattr(sessions, "utcnow", lambda: start)
    flow = await create_pending(factory, settings)
    rotated = _settings(secret_enc_key=[new, old])
    token = flow.browser_token
    if failure == "removed_key":
        rotated = _settings(secret_enc_key=[new])
    elif failure == "corrupt":
        async with factory.begin() as db:
            await db.execute(update(LoginPending).values(verifier_enc="invalid"))
    elif failure == "wrong_binding":
        token = "wrong-browser-token"  # noqa: S105 (deliberately invalid synthetic binding)
    elif failure == "expired":
        monkeypatch.setattr(sessions, "utcnow", lambda: start + timedelta(seconds=300))
    else:
        await create_pending(factory, rotated, old_browser_token=token)
    with pytest.raises(Unauthorized):
        await consume_pending(factory, rotated, token)
    if failure in {"removed_key", "corrupt"}:
        # Adding back the original key cannot undo committed consume-before-decrypt.
        with pytest.raises(Unauthorized):
            await consume_pending(factory, settings, token)


async def test_disable_after_issuance_and_token_kind_refusal(memory_engine: AsyncEngine) -> None:
    factory, settings = async_sessionmaker(memory_engine), _settings()
    user = await resolve_user(factory, settings, _identity())
    principal = await issue_session(factory, settings, user.id)
    for value in (None, "jwt-token", principal.credential.replace("acs_", "ac_", 1)):
        with pytest.raises(Unauthorized):
            await require_console_user(factory, settings, value)
    async with factory.begin() as db:
        await db.execute(update(User).where(User.id == user.id).values(disabled_at=utcnow()))
    with pytest.raises(Unauthorized):
        await require_console_user(factory, settings, principal.credential)


async def test_pending_admission_cap_under_competing_writers(
    isolated_auth_engine: AsyncEngine,
) -> None:
    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory, settings = async_sessionmaker(engine), _settings(login_pending_max=2)
    initial = await create_pending(factory, settings)
    ready = asyncio.Event()

    async def admit() -> object:
        await ready.wait()
        return await create_pending(factory, settings)

    tasks = [asyncio.create_task(admit()) for _ in range(8)]
    ready.set()
    outcomes = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 10)
    assert sum(not isinstance(item, BaseException) for item in outcomes) == 1
    errors = [item for item in outcomes if isinstance(item, CollectiveError)]
    assert len(errors) == 7
    assert all(item.status == 429 and item.headers == {"Retry-After": "60"} for item in errors)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(LoginPending)) == 2
    replacement = await create_pending(factory, settings, old_browser_token=initial.browser_token)
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, initial.browser_token)
    assert (await consume_pending(factory, settings, replacement.browser_token))[
        0
    ] == replacement.verifier


async def test_cleanup_batch_bounds_and_conservative_cap(isolated_auth_engine: AsyncEngine) -> None:
    from agents_collective.auth.sessions import _lock_admission

    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory, settings = async_sessionmaker(engine), _settings(login_pending_max=1)
    user = await resolve_user(factory, settings, _identity())
    live = await create_pending(factory, settings)
    active = await issue_session(factory, settings, user.id)
    now = utcnow()
    async with factory.begin() as db:
        for i in range(305):
            db.add(
                LoginPending(
                    id=str(uuid.uuid4()),
                    browser_token_hash=f"old-{i}",
                    verifier_enc="unused",
                    return_path="/login",
                    created_at=now - timedelta(days=1),
                    expires_at=now - timedelta(seconds=1) if i % 2 else now + timedelta(days=1),
                    consumed_at=None if i % 2 else now,
                )
            )
            db.add(
                ConsoleSession(
                    id=str(uuid.uuid4()),
                    user_id=user.id,
                    token_prefix=f"old{i}",
                    token_hash=f"old-{i}",
                    csrf_hash="unused",
                    created_at=now - timedelta(days=1),
                    expires_at=now - timedelta(seconds=1) if i % 2 else now + timedelta(days=1),
                    revoked_at=None if i % 2 else now,
                )
            )
    # Refused admission rolls its cleanup back; unreclaimed rows still count.
    with pytest.raises(CollectiveError):
        await create_pending(factory, settings)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(LoginPending)) == 306
    batches = []
    for _ in range(4):
        async with factory.begin() as db:
            await _lock_admission(db)
            batches.append(await cleanup_auth_state(db, now=now))
    assert batches == [(100, 100), (100, 100), (100, 100), (5, 5)]
    assert (await consume_pending(factory, settings, live.browser_token))[0] == live.verifier
    assert (await require_console_user(factory, settings, active.credential)).user_id == user.id


@pytest.mark.parametrize("first", ["consume", "cleanup"])
async def test_controlled_consume_cleanup_interleaving(
    isolated_auth_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
) -> None:
    from agents_collective.auth import sessions

    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory, settings = async_sessionmaker(engine), _settings()
    pending = await create_pending(factory, settings)
    entered, release, contender = asyncio.Event(), asyncio.Event(), asyncio.Event()
    original = sessions._lock_admission

    async def coordinated(db: Any) -> None:
        name = asyncio.current_task().get_name()  # type: ignore[union-attr]
        if name == first:
            await original(db)
            entered.set()
            await release.wait()
        else:
            contender.set()  # Signal BEFORE lock attempt, avoiding a lock-dependent barrier.
            await original(db)

    monkeypatch.setattr(sessions, "_lock_admission", coordinated)

    async def cleanup() -> tuple[int, int]:
        async with factory.begin() as db:
            await sessions._lock_admission(db)
            return await cleanup_auth_state(db)

    operations = {
        "consume": lambda: consume_pending(factory, settings, pending.browser_token),
        "cleanup": cleanup,
    }
    a = asyncio.create_task(operations[first](), name=first)
    await asyncio.wait_for(entered.wait(), 5)
    other = "cleanup" if first == "consume" else "consume"
    b = asyncio.create_task(operations[other](), name=other)
    await asyncio.wait_for(contender.wait(), 5)
    release.set()
    results = await asyncio.wait_for(asyncio.gather(a, b), 10)
    consumed = results[0 if first == "consume" else 1]
    assert consumed == (pending.verifier, "/login", None)
    # Stop coordinating further calls; no callback can resurrect a consumed/deleted flow.
    monkeypatch.setattr(sessions, "_lock_admission", original)
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, pending.browser_token)


async def test_cleanup_cadence_and_every_issuance(
    memory_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from agents_collective.auth import sessions

    ticks = [0.0]
    monkeypatch.setattr(sessions, "time", SimpleNamespace(monotonic=lambda: ticks[0]))
    monkeypatch.setattr(sessions, "_cleanup_clock", {"last": -60.0})
    original = sessions.cleanup_auth_state
    calls = []

    async def counted(db: Any, **kwargs: Any) -> tuple[int, int]:
        calls.append(ticks[0])
        return await original(db, **kwargs)

    monkeypatch.setattr(sessions, "cleanup_auth_state", counted)
    factory, settings = async_sessionmaker(memory_engine), _settings()
    user = await resolve_user(factory, settings, _identity())
    await create_pending(factory, settings)
    principal = await issue_session(factory, settings, user.id)
    assert len(calls) == 2
    await require_console_user(factory, settings, principal.credential)
    await require_console_user(factory, settings, principal.credential)
    ticks[0] = 59
    await require_console_user(factory, settings, principal.credential)
    assert len(calls) == 3
    ticks[0] = 60
    await revoke_session(factory, settings, principal)
    assert len(calls) == 4
    await create_pending(factory, settings)
    await issue_session(factory, settings, user.id)
    assert len(calls) == 6


@pytest.mark.parametrize("kind", ["pending", "session"])
@pytest.mark.parametrize("first", ["cleanup", "issue"])
async def test_cleanup_issuance_order_preserves_caps(
    isolated_auth_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    first: str,
) -> None:
    from agents_collective.auth import sessions

    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    settings = _settings(login_pending_max=1, console_sessions_per_user_max=1)
    user = await resolve_user(factory, settings, _identity())
    pending = await create_pending(factory, settings)
    old = await issue_session(factory, settings, user.id)
    original = sessions._lock_admission
    entered, release, waiting = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def lock(db: Any) -> None:
        task = asyncio.current_task()
        assert task is not None
        if task.get_name() == first:
            await original(db)
            entered.set()
            await release.wait()
        else:
            waiting.set()
            await original(db)

    monkeypatch.setattr(sessions, "_lock_admission", lock)

    async def cleanup() -> object:
        async with factory.begin() as db:
            await sessions._lock_admission(db)
            return await cleanup_auth_state(db)

    async def issue() -> object:
        if kind == "pending":
            return await create_pending(factory, settings, old_browser_token=pending.browser_token)
        return await issue_session(factory, settings, user.id)

    operations = {"issue": issue, "cleanup": cleanup}
    a = asyncio.create_task(operations[first](), name=first)
    await asyncio.wait_for(entered.wait(), 5)
    other = "issue" if first == "cleanup" else "cleanup"
    b = asyncio.create_task(operations[other](), name=other)
    await asyncio.wait_for(waiting.wait(), 5)
    release.set()
    await asyncio.wait_for(asyncio.gather(a, b), 10)
    monkeypatch.setattr(sessions, "_lock_admission", original)
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(LoginPending)
                .where(LoginPending.consumed_at.is_(None))
            )
            == 1
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ConsoleSession)
                .where(ConsoleSession.revoked_at.is_(None))
            )
            == 1
        )
    if kind == "pending":
        with pytest.raises(Unauthorized):
            await consume_pending(factory, settings, pending.browser_token)
        await require_console_user(factory, settings, old.credential)
    else:
        with pytest.raises(Unauthorized):
            await require_console_user(factory, settings, old.credential)


@pytest.mark.parametrize("phase", ["in-flight", "login-expired", "join-expired", "issued"])
async def test_join_login_cleanup_preserves_original_lifetime_and_capacity(  # noqa: PLR0915
    key_store: Any, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    # Regression F2: only a live bound proof retains a consumed login.
    from agents_collective.auth import sessions
    from agents_collective.models import JoinPending
    from agents_collective.security.tokens import generate_token

    factory, settings, _, guest = key_store
    settings = settings.model_copy(
        update={"login_pending_ttl_seconds": 60 if phase == "login-expired" else 600}
    )
    handle = await sessions.stage_anonymous_join(
        factory,
        settings,
        generate_token("aci", pepper=settings.token_pepper.get_secret_value()).full_key,
    )
    login = await create_pending(factory, settings, join_browser_token=handle)
    _, _, continuation = await consume_pending(
        factory, settings, login.browser_token, join_browser_token=handle
    )
    assert continuation is not None
    async with factory() as db:
        login_row = await db.get(LoginPending, continuation.login_pending_id)
        join_row = await db.get(JoinPending, continuation.join_pending_id)
        assert login_row is not None and join_row is not None
        login_expiry, join_expiry = login_row.expires_at, join_row.expires_at
        candidate = join_row.invite_token_hash
    now = utcnow()
    ordinary_id = str(uuid.uuid4())
    async with factory.begin() as db:
        db.add(
            LoginPending(
                id=ordinary_id,
                browser_token_hash="ordinary-" + ordinary_id,
                verifier_enc="unused",
                return_path="/login",
                created_at=now,
                expires_at=now + timedelta(minutes=10),
                consumed_at=now,
            )
        )
    if phase == "issued":
        principal = await issue_session(
            factory, settings, guest, join_continuation=continuation, join_browser_token=handle
        )
        async with factory() as db:
            _, row = await sessions.verify_console_session_in_transaction(
                db, settings, principal.credential
            )
            assert row.pending_join_token_hash == candidate
            assert row.pending_join_expires_at == join_expiry
    elif phase.endswith("expired"):
        now = login_expiry if phase == "login-expired" else join_expiry
        monkeypatch.setattr(sessions, "utcnow", lambda: now)
    async with factory.begin() as db:
        await sessions._lock_admission(db)
        removed, _ = await cleanup_auth_state(db, now=now)
    async with factory() as db:
        assert await db.get(LoginPending, ordinary_id) is None
        retained_login = await db.get(LoginPending, continuation.login_pending_id)
        retained_join = await db.get(JoinPending, continuation.join_pending_id)
        if phase == "in-flight":
            assert removed == 1
            assert retained_login is not None and retained_join is not None
            assert retained_login.expires_at == login_expiry
            assert retained_join.expires_at == join_expiry
            assert retained_login.join_pending_id == retained_join.id
        else:
            assert removed == 2
            assert retained_login is None
            assert (retained_join is not None) == (phase == "login-expired")
    if phase == "in-flight":
        with pytest.raises(CollectiveError) as capacity:
            await create_pending(factory, settings.model_copy(update={"login_pending_max": 1}))
        assert capacity.value.status == 429
        await issue_session(
            factory, settings, guest, join_continuation=continuation, join_browser_token=handle
        )
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, login.browser_token, join_browser_token=handle)
    with pytest.raises(Unauthorized):
        await issue_session(
            factory, settings, guest, join_continuation=continuation, join_browser_token=handle
        )


@pytest.mark.parametrize("join_terminal", ["expired", "consumed"])
@pytest.mark.parametrize("expired_logins", [False, True])
async def test_cleanup_never_nulls_referenced_join_even_across_bounded_batches(
    isolated_auth_engine: AsyncEngine, join_terminal: str, expired_logins: bool
) -> None:
    # Regression F2: SET NULL must not downgrade selected proof to return-only login.
    from agents_collective.auth.sessions import _lock_admission
    from agents_collective.models import JoinPending

    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    now = utcnow()
    join_id = str(uuid.uuid4())
    async with factory.begin() as db:
        db.add(
            JoinPending(
                id=join_id,
                browser_token_hash="a" * 64,
                invite_token_hash="b" * 64,
                created_at=now - timedelta(minutes=10),
                expires_at=now - timedelta(seconds=1)
                if join_terminal == "expired"
                else now + timedelta(minutes=5),
                consumed_at=now if join_terminal == "consumed" else None,
            )
        )
        await db.flush()
        for i in range(101):
            db.add(
                LoginPending(
                    id=str(uuid.uuid4()),
                    browser_token_hash=f"reference-{i}",
                    verifier_enc="unused",
                    return_path="/join",
                    join_pending_id=join_id,
                    created_at=now - timedelta(minutes=10),
                    expires_at=now - timedelta(seconds=1)
                    if expired_logins
                    else now + timedelta(minutes=5),
                )
            )
    async with factory.begin() as db:
        await _lock_admission(db)
        assert (await cleanup_auth_state(db, now=now))[0] == (100 if expired_logins else 0)
    async with factory() as db:
        assert await db.get(JoinPending, join_id) is not None
        rows = (await db.scalars(select(LoginPending))).all()
        assert len(rows) == (1 if expired_logins else 101)
        assert all(row.join_pending_id == join_id for row in rows)
    async with factory.begin() as db:
        await _lock_admission(db)
        later = now if expired_logins else now + timedelta(minutes=6)
        assert (await cleanup_auth_state(db, now=later))[0] == (1 if expired_logins else 100)
    if not expired_logins:
        async with factory.begin() as db:
            await _lock_admission(db)
            assert (await cleanup_auth_state(db, now=later))[0] == 1
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(LoginPending)) == 0
        assert await db.get(JoinPending, join_id) is None
