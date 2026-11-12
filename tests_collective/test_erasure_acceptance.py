"""Disposable acceptance coverage. No test runs the destructive erasure stage."""

from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from agents_collective.auth import sessions
from agents_collective.auth.api_keys import issue_api_key
from agents_collective.auth.sessions import resolve_user
from agents_collective.db import utcnow
from agents_collective.errors import CredentialStoreUnavailable, Unauthorized
from agents_collective.models import (
    ApiKey,
    Audit,
    ConsoleSession,
    ErasureRequest,
    Identity,
    IdentitySuppression,
    Member,
    OAuthAuthorizationCode,
    OAuthConsent,
    OAuthPendingAuthorization,
    OAuthTokenFamily,
    OAuthTokenPair,
    PrivacyExport,
    User,
    Workspace,
)
from agents_collective.security.workspace_inputs import ERASURE_COOKIE as COOKIE
from agents_collective.services.audit_service import AuditAttempt
from agents_collective.services.erasure_service import COOKIE_PATH, STATUS_SECONDS, _challenge
from tests_collective.test_oauth_consent import _VERIFIER, completion_target
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_privacy_exports import _client, _evidence, _interactive_session

_ORIGIN = {"Origin": "http://testserver"}
_PENDING = {"state": "accepted_pending_erasure"}


def _enable(settings: Any) -> None:
    settings.erasure_acceptance_enabled = True
    settings.erasure_suppression_key_id = "first"
    settings.erasure_suppression_keys = {"first": SecretStr("ac" * 32)}


async def test_acceptance_revokes_and_status_survives_lost_response(  # noqa: PLR0915
    workspace_app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, (ordinary, peer) = workspace_app
    settings = app.state.settings
    async with _client(app, ordinary.credential) as browser:
        assert (await browser.get(COOKIE_PATH)).status_code == HTTPStatus.NOT_FOUND
        _enable(settings)
        assert (await browser.get(COOKIE_PATH)).status_code == HTTPStatus.UNAUTHORIZED
    owner = await _interactive_session(app, ordinary.user_id)
    sibling = await _interactive_session(app, ordinary.user_id)
    other = await _interactive_session(app, peer.user_id)
    settings.personal_export_enabled = True
    await issue_api_key(app.state.sessionmaker, settings, owner.user_id, "erasure key")

    async with (
        _client(app, owner.credential) as browser,
        _client(app, sibling.credential) as another_session,
        _client(app, other.credential) as other_browser,
    ):
        export = await browser.post(
            "/console/privacy/exports", headers=_ORIGIN, data={"csrf_token": owner.csrf_token}
        )
        assert export.status_code == HTTPStatus.SEE_OTHER
        confirmation = await browser.get(COOKIE_PATH)
        assert confirmation.status_code == HTTPStatus.OK
        cookie_header = confirmation.headers["set-cookie"]
        assert "HttpOnly" in cookie_header and "SameSite=strict" in cookie_header
        assert f"Path={COOKIE_PATH}" in cookie_header
        challenge = browser.cookies[COOKIE]
        link = re.search(r"href='(/console/privacy/erasure/[a-f0-9-]+/status)'", confirmation.text)
        assert link is not None
        status_url = link[1]
        assert challenge not in confirmation.text
        assert _challenge(settings, challenge, ttl=STATUS_SECONDS).secret not in confirmation.text
        assert (await browser.get(status_url)).status_code == HTTPStatus.NOT_FOUND
        for client, principal in ((another_session, sibling), (other_browser, other)):
            client.cookies.set(COOKIE, challenge, path=COOKIE_PATH)
            refused = await client.post(
                COOKIE_PATH,
                headers=_ORIGIN,
                json={"csrf_token": principal.csrf_token, "confirmed": True},
            )
            assert refused.status_code == HTTPStatus.UNAUTHORIZED
        assert (
            await browser.post(COOKIE_PATH, headers=_ORIGIN, json={"confirmed": True})
        ).status_code == HTTPStatus.FORBIDDEN
        payload = {"csrf_token": owner.csrf_token, "confirmed": True}
        assert (
            await browser.post(COOKIE_PATH, headers=_ORIGIN, json={**payload, "confirmed": False})
        ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        original_success = AuditAttempt.success

        def fail_acceptance(audit: AuditAttempt, db: Any) -> None:
            if audit.action == "privacy.erasure_accepted":
                raise SQLAlchemyError("controlled rollback")
            original_success(audit, db)

        with monkeypatch.context() as scoped:
            scoped.setattr(AuditAttempt, "success", fail_acceptance)
            failed = await browser.post(COOKIE_PATH, headers=_ORIGIN, json=payload)
        assert failed.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        async with app.state.sessionmaker() as db:
            assert await db.scalar(select(ErasureRequest.id)) is None
            assert await db.scalar(select(IdentitySuppression.digest)) is None
            assert (await db.get(User, owner.user_id)).disabled_at is None
            assert (await db.scalar(select(ApiKey))).revoked_at is None
            assert await db.scalar(select(PrivacyExport.id)) is not None

        # The browser already has the URL and cookie. Discard the POST response.
        assert (
            await browser.post(COOKIE_PATH, headers=_ORIGIN, json=payload)
        ).status_code == HTTPStatus.SEE_OTHER
        async with app.state.sessionmaker() as db:
            row = (await db.scalars(select(ErasureRequest))).one()
            assert status_url == f"{COOKIE_PATH}/{row.id}/status"
            assert row.state == _PENDING["state"] and row.status_hash != challenge
            assert (await db.get(User, owner.user_id)).disabled_at is not None
            assert (await db.scalar(select(ApiKey))).revoked_at is not None
            assert await db.scalar(select(PrivacyExport.id)) is None
            assert (
                await db.scalar(
                    select(ConsoleSession.id).where(
                        ConsoleSession.user_id == owner.user_id, ConsoleSession.revoked_at.is_(None)
                    )
                )
                is None
            )
            assert await db.scalar(select(Identity.id).where(Identity.user_id == owner.user_id))
            assert (
                await db.scalars(
                    select(Audit).where(
                        Audit.action == "privacy.erasure_accepted", Audit.outcome == "success"
                    )
                )
            ).one().detail is None
        assert (
            await browser.get(export.headers["location"])
        ).status_code == HTTPStatus.UNAUTHORIZED
        assert (
            await browser.post(COOKIE_PATH, headers=_ORIGIN, json=payload)
        ).status_code == HTTPStatus.UNAUTHORIZED
        # The capability was minted before the POST. The ordinary cookie is no longer useful.
        browser.cookies.delete("ac_session")
        settings.erasure_acceptance_enabled = False
        status = await browser.get(status_url)
        assert status.json() == _PENDING and "no-store" in status.headers["cache-control"]
        assert (
            await browser.get(f"{COOKIE_PATH}/{uuid4()}/status")
        ).status_code == HTTPStatus.NOT_FOUND
        other_browser.cookies.delete(COOKIE, path=COOKIE_PATH)
        assert (await other_browser.get(status_url)).status_code == HTTPStatus.UNAUTHORIZED
        async with app.state.sessionmaker.begin() as db:
            row = await db.scalar(select(ErasureRequest))
            row.status_expires_at = utcnow()
        assert (await browser.get(status_url)).status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize("resolution", ["retire", "transfer"])
async def test_owner_precondition_and_concurrent_workspace_create(
    workspace_app: Any, resolution: str
) -> None:
    app, (owner, peer) = workspace_app
    _enable(app.state.settings)
    owner = await _interactive_session(app, owner.user_id)
    async with _client(app, owner.credential) as browser:
        workspace_input = {"name": "Owned", "csrf_token": owner.csrf_token}
        created = await browser.post(
            "/console/api/workspaces", headers=_ORIGIN, json=workspace_input
        )
        wid = created.json()["id"]
        async with app.state.sessionmaker.begin() as db:
            await db.execute(update(Workspace).where(Workspace.id == wid).values(state="archived"))
        assert (await browser.get(COOKIE_PATH)).status_code == HTTPStatus.OK
        confirmed = {"confirmed": "true", "csrf_token": owner.csrf_token}
        blocked = await browser.post(COOKIE_PATH, headers=_ORIGIN, data=confirmed)
        assert blocked.status_code == HTTPStatus.CONFLICT
        assert blocked.json()["error"]["code"] == "erasure_owner_precondition"
        if resolution == "retire":
            retired = await browser.post(
                f"/console/workspaces/{wid}/delete",
                headers=_ORIGIN,
                data={
                    "confirmed": "true",
                    "idempotency_key": "retire",
                    "csrf_token": owner.csrf_token,
                },
            )
            assert retired.status_code == HTTPStatus.SEE_OTHER
        else:
            target_member = str(uuid4())
            async with app.state.sessionmaker.begin() as db:
                await db.execute(
                    update(Workspace).where(Workspace.id == wid).values(state="active")
                )
                db.add(
                    Member(id=target_member, user_id=peer.user_id, workspace_id=wid, role="member")
                )
            transferred = await browser.post(
                f"/console/api/workspaces/{wid}/transfer-owner",
                headers=_ORIGIN,
                json={
                    "confirmed": True,
                    "member_id": target_member,
                    "csrf_token": owner.csrf_token,
                },
            )
            assert transferred.status_code == HTTPStatus.SEE_OTHER
        acceptance, creation = await asyncio.gather(
            browser.post(COOKIE_PATH, headers=_ORIGIN, data=confirmed),
            browser.post("/console/api/workspaces", headers=_ORIGIN, json=workspace_input),
        )
        assert (acceptance.status_code, creation.status_code) in {
            (HTTPStatus.SEE_OTHER, HTTPStatus.UNAUTHORIZED),
            (HTTPStatus.CONFLICT, HTTPStatus.CREATED),
        }
    async with app.state.sessionmaker() as db:
        user = await db.get(User, owner.user_id)
        if resolution == "transfer":
            assert (await db.get(Workspace, wid)).owner_user_id == peer.user_id
        if user.disabled_at is not None:
            assert (
                await db.scalar(
                    select(Workspace.id).where(
                        Workspace.owner_user_id == owner.user_id, Workspace.deleted_at.is_(None)
                    )
                )
                is None
            )


async def test_suppression_rotation_and_exact_expiry_new_uuid(
    workspace_app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, (owner, _) = workspace_app
    settings = app.state.settings
    _enable(settings)
    proof = await _evidence(app, owner.user_id)
    async with app.state.sessionmaker.begin() as db:
        # Existing deployments can have a local UUID equal to the upstream subject.
        legacy_user = str(uuid4())
        db.add(User(id=legacy_user, email="same@example.test"))
        await db.flush()
        db.add(
            Identity(
                id=str(uuid4()),
                user_id=legacy_user,
                issuer=proof.issuer,
                subject=legacy_user,
                provider="google",
            )
        )
        db.add(
            Identity(
                id=str(uuid4()),
                user_id=legacy_user,
                issuer=proof.issuer,
                subject=str(uuid4()),
                provider="google",
            )
        )
    identity = {
        "issuer": proof.issuer,
        "id": legacy_user,
        "email": "same@example.test",
        "display_name": "Existing",
    }
    assert (await resolve_user(app.state.sessionmaker, settings, identity)).id == legacy_user
    owner = await _interactive_session(app, legacy_user)
    async with _client(app, owner.credential) as browser:
        assert (await browser.get(COOKIE_PATH)).status_code == HTTPStatus.OK
        accepted = await browser.post(
            COOKIE_PATH,
            headers=_ORIGIN,
            data={"confirmed": "true", "csrf_token": owner.csrf_token},
        )
        assert accepted.status_code == HTTPStatus.SEE_OTHER
    settings.erasure_acceptance_enabled = False
    rotated = {"second": SecretStr("bd" * 32)}
    settings.erasure_suppression_key_id = "second"
    settings.erasure_suppression_keys = rotated
    with pytest.raises(CredentialStoreUnavailable):
        await resolve_user(app.state.sessionmaker, settings, identity)
    settings.erasure_suppression_keys = {**rotated, "first": SecretStr("ac" * 32)}
    with pytest.raises(Unauthorized):
        await resolve_user(app.state.sessionmaker, settings, identity)
    assert (
        await resolve_user(app.state.sessionmaker, settings, {**identity, "id": str(uuid4())})
    ).id != legacy_user
    async with app.state.sessionmaker() as db:
        markers = (await db.scalars(select(IdentitySuppression))).all()
        assert len(markers) == 2  # noqa: PLR2004
        expiry = markers[0].expires_at
    monkeypatch.setattr(sessions, "utcnow", lambda: expiry - timedelta(microseconds=1))
    with pytest.raises(Unauthorized):
        await resolve_user(app.state.sessionmaker, settings, identity)
    monkeypatch.setattr(sessions, "utcnow", lambda: expiry)
    a, b = await asyncio.gather(
        *(resolve_user(app.state.sessionmaker, settings, identity) for _ in range(2))
    )
    assert a.id == b.id and a.id != legacy_user
    async with app.state.sessionmaker() as db:
        assert (await db.get(User, legacy_user)).disabled_at is not None
        assert (
            await db.scalar(select(Identity.user_id).where(Identity.subject == legacy_user)) == a.id
        )


async def test_oauth_refresh_race_and_family_revocation(mounted_flow: Any) -> None:  # noqa: F811
    h = mounted_flow
    _enable(h.settings)
    async with h.browser() as browser:
        pair = await token_pair(h, browser)
        user_id = (await browser.get("/auth/me")).json()["user"]["id"]
        _, fields = await h.shown(browser)
        issued = await h.decide(browser, fields)
        code = parse_qs(urlsplit(completion_target(issued)).query)["code"][0]
        await h.bound(browser)
        proof = await _evidence(h.app, user_id)
        owner = await _interactive_session(h.app, user_id)
        browser.cookies.clear()
        browser.cookies.set("ac_session", owner.credential)
        origin = {"Origin": h.settings.public_base_url}
        assert (await browser.get(COOKIE_PATH)).status_code == HTTPStatus.OK
        accepted, refreshed, exchanged, relogin = await asyncio.gather(
            browser.post(
                COOKIE_PATH,
                headers=origin,
                data={
                    "confirmed": "true",
                    "csrf_token": owner.csrf_token,
                },
            ),
            browser.post(
                "/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": pair["refresh_token"],
                    "client_id": h.client.client_id,
                    "resource": h.settings.public_base_url + "/mcp",
                },
            ),
            browser.post(
                "/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": _VERIFIER,
                    "client_id": h.client.client_id,
                    "resource": h.settings.public_base_url + "/mcp",
                },
            ),
            asyncio.gather(
                resolve_user(
                    h.factory,
                    h.settings,
                    {
                        "issuer": proof.issuer,
                        "id": proof.subject,
                        "email": None,
                        "display_name": "Concurrent",
                    },
                ),
                return_exceptions=True,
            ),
        )
        assert accepted.status_code == HTTPStatus.SEE_OTHER
        assert isinstance(relogin[0], Unauthorized) or relogin[0].id == user_id
        store = h.app.state.oauth_store
        assert await store.load_access(pair["access_token"]) is None
        for result in (refreshed, exchanged):
            assert result.status_code in {HTTPStatus.OK, HTTPStatus.BAD_REQUEST}
            if result.status_code == HTTPStatus.OK:
                assert await store.load_access(result.json()["access_token"]) is None
        async with h.factory() as db:
            assert all(
                row.revoked_at is not None for row in await db.scalars(select(OAuthTokenFamily))
            )
            assert all(row.lifecycle == "revoked" for row in await db.scalars(select(OAuthConsent)))
            assert all(
                row.consumed_at is not None
                for row in await db.scalars(select(OAuthAuthorizationCode))
            )
            assert (
                await db.scalar(
                    select(OAuthPendingAuthorization.id).where(
                        OAuthPendingAuthorization.owner_user_id == user_id
                    )
                )
                is None
            )
            assert all(
                p.revoked_at is not None and p.successor_enc is None and p.grace_expires_at is None
                for p in await db.scalars(select(OAuthTokenPair))
            )
