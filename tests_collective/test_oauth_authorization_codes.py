"""Caller-owned redemption, durable grants, retention and independent DB transactions."""

# ruff: noqa: PLR2004, PLR0915, F811  (shared pytest fixture import)
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from mcp.server.auth.provider import TokenError
from sqlalchemy import (
    Column,
    ForeignKey,
    MetaData,
    String,
    Table,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError

from agents_collective.auth import authorization_codes
from agents_collective.auth.authorization_codes import (
    consume_authorization_code_in_transaction,
)
from agents_collective.auth.sessions import _lock_admission, cleanup_auth_state
from agents_collective.db import utcnow
from agents_collective.models import ConsoleSession, OAuthAuthorizationCode, OAuthConsent, User
from tests_collective.test_oauth_consent import (
    _VERIFIER,
    Harness,
    http_flow,  # noqa: F401 (shared pytest fixture)
)


async def issued(h: Harness) -> dict[str, Any]:
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        result = await h.decide(browser, fields)
        assert result.status_code == 303
        return dict(
            code=parse_qs(urlsplit(result.headers["location"]).query)["code"][0],
            client=h.client,
            resource=h.settings.public_base_url + "/mcp",
            redirect_uri=None,
            scopes=("collective",),
            code_verifier=_VERIFIER,
        )


def receipt_table() -> Table:
    return Table(
        "test_future_token_receipts",
        MetaData(),
        Column("id", String(36), primary_key=True, nullable=False),
        Column(
            "consent_id",
            String(36),
            ForeignKey(OAuthConsent.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
    )


async def test_consume_activate_receipt_rollback_and_retry(http_flow: Harness) -> None:
    h = http_flow
    values = await issued(h)
    receipt = receipt_table()
    async with h.app.state.engine.begin() as conn:
        await conn.run_sync(receipt.create)
    with pytest.raises(IntegrityError):
        async with h.factory.begin() as db:
            binding = await consume_authorization_code_in_transaction(db, h.settings, **values)
            await db.execute(insert(receipt).values(id=None, consent_id=binding.consent_id))
    async with h.factory() as db:
        code = (await db.scalars(select(OAuthAuthorizationCode))).one()
        grant = (await db.scalars(select(OAuthConsent))).one()
        assert (
            code.consumed_at is None and grant.lifecycle == "issued" and grant.activated_at is None
        )
    async with h.factory.begin() as db:
        binding = await consume_authorization_code_in_transaction(db, h.settings, **values)
        await db.execute(insert(receipt).values(id=str(uuid4()), consent_id=binding.consent_id))
    with pytest.raises(TokenError, match="Invalid authorization grant"):
        async with h.factory.begin() as db:
            await consume_authorization_code_in_transaction(db, h.settings, **values)
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(receipt)) == 1
        active_grant = await db.get(OAuthConsent, binding.consent_id)
        assert active_grant is not None and active_grant.lifecycle == "active"
    # Future token ownership restricts grant deletion until caller-owned detachment.
    with pytest.raises(IntegrityError):
        async with h.factory.begin() as db:
            await db.execute(delete(OAuthConsent))


async def test_independent_consumers_cannot_mint_two_receipts(http_flow: Harness) -> None:
    h = http_flow
    values = await issued(h)
    receipt = receipt_table()
    async with h.app.state.engine.begin() as conn:
        await conn.run_sync(receipt.create)
    ready = asyncio.Event()

    async def consume_one() -> bool:
        await ready.wait()
        try:
            async with h.factory.begin() as db:
                binding = await consume_authorization_code_in_transaction(db, h.settings, **values)
                await db.execute(
                    insert(receipt).values(id=str(uuid4()), consent_id=binding.consent_id)
                )
            return True
        except TokenError:
            return False

    tasks = [asyncio.create_task(consume_one()) for _ in range(2)]
    ready.set()
    assert sorted(await asyncio.gather(*tasks)) == [False, True]
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(receipt)) == 1


@pytest.mark.parametrize(
    "fault",
    [
        "code",
        "client",
        "resource",
        "redirect_uri",
        "scopes",
        "verifier-short",
        "verifier-long",
        "verifier-unicode",
        "verifier-wrong",
        "session-revoked",
        "session-expired",
        "session-deleted",
        "owner-disabled",
        "allowlist",
        "consent-revoked",
        "pepper",
        "expired",
    ],
)
async def test_invalid_bindings_never_consume_or_activate(  # noqa: PLR0912 (binding matrix)
    http_flow: Harness, fault: str
) -> None:
    h = http_flow
    values = await issued(h)
    if fault == "code":
        values["code"] = "A" * 43
    if fault == "client":
        values["client"] = h.client.model_copy(update={"client_id": "other-client"})
    if fault == "resource":
        values["resource"] = "https://foreign.example/mcp"
    if fault == "redirect_uri":
        values["redirect_uri"] = "https://foreign.example/cb"
    if fault == "scopes":
        values["scopes"] = ("identity",)
    if fault.startswith("verifier-"):
        values["code_verifier"] = {
            "verifier-short": "v" * 42,
            "verifier-long": "v" * 129,
            "verifier-unicode": "é" * 43,
            "verifier-wrong": "w" * 64,
        }[fault]
    async with h.factory.begin() as db:
        await _lock_admission(db)
        now = utcnow()
        if fault == "session-revoked":
            await db.execute(update(ConsoleSession).values(revoked_at=now))
        if fault == "session-expired":
            await db.execute(update(ConsoleSession).values(expires_at=now - timedelta(seconds=1)))
        if fault == "session-deleted":
            await db.execute(delete(ConsoleSession))
        if fault == "owner-disabled":
            await db.execute(update(User).values(disabled_at=now))
        if fault == "consent-revoked":
            await db.execute(
                update(OAuthConsent).values(lifecycle="revoked", revoked_at=now, terminal_at=now)
            )
        if fault == "expired":
            await db.execute(
                update(OAuthAuthorizationCode).values(
                    created_at=now - timedelta(seconds=60), expires_at=now
                )
            )
    if fault == "allowlist":
        h.settings.allowed_principals = ["foreign/principal"]
    if fault == "pepper":
        h.settings.token_pepper = h.settings.token_pepper.__class__("wrong-pepper")
    with pytest.raises(TokenError, match="Invalid authorization grant"):
        async with h.factory.begin() as db:
            await consume_authorization_code_in_transaction(db, h.settings, **values)
    async with h.factory() as db:
        assert not (
            await db.scalars(
                select(OAuthAuthorizationCode).where(
                    OAuthAuthorizationCode.consumed_at.is_not(None)
                )
            )
        ).all()
        assert not (
            await db.scalars(select(OAuthConsent).where(OAuthConsent.activated_at.is_not(None)))
        ).all()


async def test_active_grant_survives_logout_expiry_and_session_cleanup(http_flow: Harness) -> None:
    h = http_flow
    values = await issued(h)
    async with h.factory.begin() as db:
        binding = await consume_authorization_code_in_transaction(db, h.settings, **values)
        grant = await db.get(OAuthConsent, binding.consent_id)
        assert grant is not None
        provenance = grant.originating_session_id
    async with h.factory.begin() as db:
        await _lock_admission(db)
        await db.execute(
            update(ConsoleSession).values(
                revoked_at=utcnow(), expires_at=utcnow() - timedelta(seconds=1)
            )
        )
        await cleanup_auth_state(db)
        await h.flow.cleanup_terminal_in_transaction(
            db, utcnow() + timedelta(days=1), binding.owner_user_id, binding.client_id
        )
    async with h.factory() as db:
        grant = await db.get(OAuthConsent, binding.consent_id)
        assert grant is not None and grant.lifecycle == "active"
        assert grant.console_session_id is None and grant.originating_session_id == provenance
        assert await db.scalar(select(func.count()).select_from(OAuthAuthorizationCode)) == 0


async def test_exact_terminal_cutoff_and_active_ownership_release(http_flow: Harness) -> None:
    h = http_flow
    values = await issued(h)
    async with h.factory() as db:
        original = (await db.scalars(select(OAuthConsent))).one()
        expiry = original.issuance_expires_at
        owner = original.owner_user_id
        client = original.client_id
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(db, expiry, owner, client) == (1, 1)
        row = await db.get(OAuthConsent, original.id)
        assert row is not None and row.lifecycle == "abandoned" and row.terminal_at == expiry
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, expiry + timedelta(seconds=299), owner, client
        ) == (0, 0)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, expiry + timedelta(seconds=300), owner, client
        ) == (0, 1)
    async with h.factory() as db:
        assert await db.get(OAuthConsent, original.id) is None
    values = await issued(h)
    async with h.factory.begin() as db:
        binding = await consume_authorization_code_in_transaction(db, h.settings, **values)
        now = utcnow()
        await db.execute(
            update(OAuthConsent).values(lifecycle="revoked", revoked_at=now, terminal_at=now)
        )
    async with h.factory.begin() as db:
        await _lock_admission(db)
        await h.flow.cleanup_terminal_in_transaction(db, now + timedelta(days=1), owner, client)
        assert await db.get(OAuthConsent, binding.consent_id) is not None
        # Test-only future owner releases after detaching all its credentials.
        await db.execute(update(OAuthConsent).values(ownership_released_at=now + timedelta(days=1)))
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, now + timedelta(days=1, seconds=299), owner, client
        ) == (0, 0)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, now + timedelta(days=1, seconds=300), owner, client
        ) == (0, 1)


async def test_target_first_cleanup_is_bounded_and_does_not_delete_active(
    http_flow: Harness,
) -> None:
    h = http_flow
    await issued(h)
    async with h.factory.begin() as db:
        source = (await db.scalars(select(OAuthConsent))).one()
        now = utcnow()
        old = now - timedelta(seconds=1000)
        common = {column.name: getattr(source, column.name) for column in OAuthConsent.__table__.c}
        await db.execute(delete(OAuthAuthorizationCode))
        await db.execute(delete(OAuthConsent))
        for i in range(121):
            db.add(
                OAuthConsent(
                    **{
                        **common,
                        "id": str(uuid4()),
                        "approved_at": old - timedelta(seconds=60),
                        "issuance_expires_at": old,
                        "lifecycle": "active" if i == 120 else "issued",
                        "activated_at": old if i == 120 else None,
                    }
                )
            )
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, now, common["owner_user_id"], common["client_id"]
        ) == (0, 50)
        assert await db.scalar(select(func.count()).select_from(OAuthConsent)) == 71
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, now, common["owner_user_id"], common["client_id"]
        ) == (0, 50)
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, now, common["owner_user_id"], common["client_id"]
        ) == (0, 20)
        assert (await db.scalars(select(OAuthConsent.lifecycle))).all() == ["active"]


async def test_code_expiring_while_waiting_for_admission_cannot_activate(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = http_flow
    values = await issued(h)
    async with h.factory() as db:
        expiry = (await db.scalars(select(OAuthAuthorizationCode.expires_at))).one()
    clock = [expiry - timedelta(microseconds=1)]
    monkeypatch.setattr(authorization_codes, "utcnow", lambda: clock[0])
    waiting = asyncio.Event()
    original = _lock_admission

    async def observed(db: Any) -> None:
        waiting.set()
        await original(db)

    monkeypatch.setattr(authorization_codes, "_lock_admission", observed)

    async def consumer() -> None:
        with pytest.raises(TokenError):
            async with h.factory.begin() as db:
                await consume_authorization_code_in_transaction(db, h.settings, **values)

    async with h.factory.begin() as blocker:
        await _lock_admission(blocker)
        task = asyncio.create_task(consumer())
        await asyncio.wait_for(waiting.wait(), 5)
        clock[0] = expiry
    await asyncio.wait_for(task, 10)
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is None
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "issued"


@pytest.mark.parametrize("revoke_first", [True, False])
async def test_revocation_and_redemption_serialize_under_admission(
    http_flow: Harness, revoke_first: bool
) -> None:
    h = http_flow
    values = await issued(h)
    ready = asyncio.Event()

    async def later() -> bool:
        await ready.wait()
        try:
            async with h.factory.begin() as db:
                if revoke_first:
                    await consume_authorization_code_in_transaction(db, h.settings, **values)
                else:
                    await _lock_admission(db)
                    now = utcnow()
                    await db.execute(
                        update(OAuthConsent).values(
                            lifecycle="revoked", revoked_at=now, terminal_at=now
                        )
                    )
            return True
        except TokenError:
            return False

    async with h.factory.begin() as db:
        await _lock_admission(db)
        if revoke_first:
            now = utcnow()
            await db.execute(
                update(OAuthConsent).values(lifecycle="revoked", revoked_at=now, terminal_at=now)
            )
        else:
            await consume_authorization_code_in_transaction(db, h.settings, **values)
        task = asyncio.create_task(later())
        ready.set()
    assert await asyncio.wait_for(task, 10) is not revoke_first
    async with h.factory() as db:
        grant = (await db.scalars(select(OAuthConsent))).one()
        code = (await db.scalars(select(OAuthAuthorizationCode))).one()
        assert grant.lifecycle == "revoked" and grant.ownership_released_at is None
        assert (code.consumed_at is None) is revoke_first


async def test_foreign_backlog_does_not_starve_target_retention(http_flow: Harness) -> None:
    from agents_collective.auth.oauth_clients import client_to_row
    from agents_collective.models import OAuthClient

    h = http_flow
    await issued(h)
    now = utcnow()
    old = now - timedelta(seconds=1000)
    async with h.factory.begin() as db:
        source = (await db.scalars(select(OAuthConsent))).one()
        common = {c.name: getattr(source, c.name) for c in OAuthConsent.__table__.c}
        db.add(client_to_row(h.client.model_copy(update={"client_id": "foreign-client"})))
        await db.flush()
        await db.execute(delete(OAuthAuthorizationCode))
        await db.execute(delete(OAuthConsent))
        for i in range(80):
            db.add(
                OAuthConsent(
                    **{
                        **common,
                        "id": str(uuid4()),
                        "client_id": common["client_id"] if i >= 60 else "foreign-client",
                        "approved_at": old - timedelta(seconds=60),
                        "issuance_expires_at": old,
                        "lifecycle": "issued",
                    }
                )
            )
    async with h.factory.begin() as db:
        await _lock_admission(db)
        assert await h.flow.cleanup_terminal_in_transaction(
            db, now, common["owner_user_id"], common["client_id"]
        ) == (0, 50)
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OAuthConsent)
                .where(OAuthConsent.client_id == common["client_id"])
            )
            == 0
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OAuthConsent)
                .where(OAuthConsent.client_id == "foreign-client")
            )
            == 30
        )
        assert await db.get(OAuthClient, "foreign-client") is not None


@pytest.mark.parametrize("length", [43, 128])
async def test_pkce_verifier_success_at_both_rfc7636_bounds(
    http_flow: Harness, length: int
) -> None:
    import base64
    import hashlib

    h = http_flow
    verifier = "v" * length
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    async with h.browser() as browser:
        _, fields = await h.shown(browser, code_challenge=challenge)
        response = await h.decide(browser, fields)
        code = parse_qs(urlsplit(response.headers["location"]).query)["code"][0]
    async with h.factory.begin() as db:
        binding = await consume_authorization_code_in_transaction(
            db,
            h.settings,
            code=code,
            client=h.client,
            resource=h.settings.public_base_url + "/mcp",
            redirect_uri=None,
            scopes=("collective",),
            code_verifier=verifier,
        )
        assert binding.scopes == ("collective",)


async def test_explicit_redirect_must_be_repeated_exactly_at_exchange(http_flow: Harness) -> None:
    h = http_flow
    assert h.client.redirect_uris is not None
    redirect = str(h.client.redirect_uris[0])
    async with h.browser() as browser:
        _, fields = await h.shown(browser, redirect_uri=redirect)
        response = await h.decide(browser, fields)
        code = parse_qs(urlsplit(response.headers["location"]).query)["code"][0]
    values: dict[str, Any] = dict(
        code=code,
        client=h.client,
        resource=h.settings.public_base_url + "/mcp",
        scopes=("collective",),
        code_verifier=_VERIFIER,
    )
    with pytest.raises(TokenError):
        async with h.factory.begin() as db:
            await consume_authorization_code_in_transaction(
                db, h.settings, redirect_uri=None, **values
            )
    async with h.factory.begin() as db:
        await consume_authorization_code_in_transaction(
            db, h.settings, redirect_uri=redirect, **values
        )


async def test_real_token_ownership_survives_browser_cleanup(http_flow: Harness) -> None:
    from agents_collective.auth.oauth_tokens import OAuthTokenStore
    from agents_collective.models import OAuthTokenFamily

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    token = await store.exchange_code(**await issued(h))
    async with h.factory.begin() as db:
        await _lock_admission(db)
        await db.execute(delete(ConsoleSession))
    assert await store.load_access(token.access_token) is not None
    with pytest.raises(IntegrityError):
        async with h.factory.begin() as db:
            await db.execute(delete(OAuthConsent))
    async with h.factory.begin() as db:
        await _lock_admission(db)
        now = utcnow()
        await db.execute(
            update(OAuthConsent).values(
                lifecycle="revoked",
                revoked_at=now - timedelta(seconds=1000),
                terminal_at=now - timedelta(seconds=1000),
                ownership_released_at=now - timedelta(seconds=1000),
            )
        )
        await h.flow.cleanup_terminal_in_transaction(db, now, "unused", h.client.client_id)
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 1
        assert await db.scalar(select(func.count()).select_from(OAuthConsent)) == 1
