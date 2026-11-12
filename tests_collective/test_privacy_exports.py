"""Personal exports require controlled interactive evidence and remain session-scoped."""

from __future__ import annotations

from datetime import timedelta
from http import HTTPStatus
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from agents_collective.auth.sessions import VerifiedInteractiveAuth, issue_session
from agents_collective.db import utcnow
from agents_collective.errors import Unauthorized
from agents_collective.models import (
    Audit,
    ConsoleInteractiveAuth,
    Identity,
    Member,
    PrivacyExport,
    User,
)
from agents_collective.services import privacy_service

_ROOT = "/console/privacy"
_EXPORTS = _ROOT + "/exports"
_ORIGIN = {"Origin": "http://testserver"}


def _client(app: Any, credential: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=_ORIGIN["Origin"],
        cookies={"ac_session": credential},
    )


async def _evidence(app: Any, user_id: str) -> VerifiedInteractiveAuth:
    async with app.state.sessionmaker() as db:
        identity = await db.scalar(select(Identity).where(Identity.user_id == user_id))
        return VerifiedInteractiveAuth(identity.issuer, identity.subject, utcnow())


async def _interactive_session(app: Any, user_id: str) -> Any:
    return await issue_session(
        app.state.sessionmaker,
        app.state.settings,
        user_id,
        verified_interactive_auth=await _evidence(app, user_id),
    )


async def _export(client: httpx.AsyncClient, csrf: str) -> httpx.Response:
    return await client.post(_EXPORTS, headers=_ORIGIN, data={"csrf_token": csrf})


async def test_disabled_privacy_routes_authenticate_before_feature_and_body(
    workspace_app: Any,
) -> None:
    from agents_collective.auth.sessions import revoke_session

    app, (owner, _) = workspace_app
    async with _client(app, owner.credential) as client:

        async def assert_all(status: HTTPStatus) -> None:
            assert (await client.get(_ROOT)).status_code == status
            download = f"{_EXPORTS}/00000000-0000-0000-0000-000000000000"
            assert (await client.get(download)).status_code == status
            malformed = await client.post(
                _EXPORTS,
                headers={**_ORIGIN, "Content-Type": "application/json"},
                content=b"{",
            )
            assert malformed.status_code == status

        await assert_all(HTTPStatus.NOT_FOUND)
        client.cookies.clear()
        await assert_all(HTTPStatus.UNAUTHORIZED)
        client.cookies.set("ac_session", owner.credential)
        await revoke_session(app.state.sessionmaker, app.state.settings, owner)
        await assert_all(HTTPStatus.UNAUTHORIZED)


async def test_default_disabled_and_cookie_without_verified_evidence(workspace_app: Any) -> None:
    app, (owner, peer) = workspace_app
    async with _client(app, owner.credential) as client:
        assert (await client.get(_ROOT)).status_code == HTTPStatus.NOT_FOUND
        app.state.settings.personal_export_enabled = True
        assert (await client.get(_ROOT)).status_code == HTTPStatus.UNAUTHORIZED
        assert (await _export(client, owner.csrf_token)).status_code == HTTPStatus.UNAUTHORIZED
    with pytest.raises(Unauthorized):
        await issue_session(
            app.state.sessionmaker,
            app.state.settings,
            owner.user_id,
            verified_interactive_auth=await _evidence(app, peer.user_id),
        )
    async with app.state.sessionmaker() as db:
        assert await db.scalar(select(PrivacyExport.id)) is None
        assert await db.scalar(select(ConsoleInteractiveAuth.session_id)) is None


async def test_export_scope_binding_and_audit(workspace_app: Any) -> None:
    app, (owner, peer) = workspace_app
    app.state.settings.personal_export_enabled = True
    async with app.state.sessionmaker.begin() as db:
        await db.execute(
            update(User).where(User.id == owner.user_id).values(email="own@example.test")
        )
        await db.execute(
            update(User).where(User.id == peer.user_id).values(email="peer@example.test")
        )
    owner = await _interactive_session(app, owner.user_id)
    sibling = await _interactive_session(app, owner.user_id)
    peer = await _interactive_session(app, peer.user_id)
    async with (
        _client(app, owner.credential) as a,
        _client(app, peer.credential) as b,
        _client(app, sibling.credential) as other_session,
    ):
        assert "Create and download export" in (await a.get(_ROOT)).text
        assert (await _export(a, "invalid")).status_code == HTTPStatus.FORBIDDEN
        workspace = await a.post(
            "/console/api/workspaces",
            headers=_ORIGIN,
            json={"name": "own workspace", "csrf_token": owner.csrf_token},
        )
        foreign = await b.post(
            "/console/api/workspaces",
            headers=_ORIGIN,
            json={"name": "peer workspace", "csrf_token": peer.csrf_token},
        )
        wid, foreign_wid = workspace.json()["id"], foreign.json()["id"]
        task = await a.post(
            f"/console/api/workspaces/{wid}/tasks",
            headers=_ORIGIN,
            json={
                "title": "shared text canary",
                "idempotency_key": "personal",
                "csrf_token": owner.csrf_token,
            },
        )
        created = await _export(a, owner.csrf_token)
        assert created.status_code == HTTPStatus.SEE_OTHER
        location = created.headers["location"]
        assert (await b.get(location)).status_code == HTTPStatus.NOT_FOUND
        assert (await other_session.get(location)).status_code == HTTPStatus.NOT_FOUND
        download = await a.get(location)
        assert download.status_code == HTTPStatus.OK
        assert "no-store" in download.headers["cache-control"]
        assert download.headers["content-disposition"].startswith("attachment;")
        assert download.json()["profile"]["email"] == "own@example.test"
        items = {(r["kind"], r["id"]) for r in download.json()["entries"]}
        assert ("workspace", wid) in items
        assert ("task", task.json()["task_id"]) in items
        assert foreign_wid not in download.text
        assert (
            "peer@example.test" not in download.text and "shared text canary" not in download.text
        )

        async with app.state.sessionmaker.begin() as db:
            row = await db.get(PrivacyExport, location.rsplit("/", 1)[1])
            assert row is not None and b"own@example.test" not in row.ciphertext
            rows = (
                await db.scalars(select(Audit).where(Audit.action.like("privacy.export_%")))
            ).all()
            assert {r.action for r in rows if r.outcome == "success"} == {
                "privacy.export_created",
                "privacy.export_downloaded",
            }
            assert all(r.detail is None and r.target is None for r in rows)
            await db.execute(
                update(Member)
                .where(Member.workspace_id == wid, Member.user_id == owner.user_id)
                .values(revoked_at=utcnow())
            )
        assert (await a.get(location)).status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize("bound", ["_MAX_ROWS", "_MAX_BYTES"])
async def test_export_fails_closed_at_bound(
    workspace_app: Any, monkeypatch: pytest.MonkeyPatch, bound: str
) -> None:
    app, (owner, _) = workspace_app
    app.state.settings.personal_export_enabled = True
    owner = await _interactive_session(app, owner.user_id)
    async with _client(app, owner.credential) as client:
        response = await client.post(
            "/console/api/workspaces",
            headers=_ORIGIN,
            json={"name": "owned", "csrf_token": owner.csrf_token},
        )
        assert response.status_code == HTTPStatus.CREATED
        monkeypatch.setattr(privacy_service, bound, 1)
        refused = await _export(client, owner.csrf_token)
        assert refused.json()["error"]["code"] == "quota_exceeded"
    async with app.state.sessionmaker() as db:
        assert await db.scalar(select(PrivacyExport.id)) is None


async def test_export_expiry_replacement_and_revocation_cleanup(workspace_app: Any) -> None:
    from agents_collective.auth.sessions import revoke_session

    app, (owner, _) = workspace_app
    app.state.settings.personal_export_enabled = True
    owner = await _interactive_session(app, owner.user_id)
    async with _client(app, owner.credential) as client:
        first = (await _export(client, owner.csrf_token)).headers["location"]
        second = (await _export(client, owner.csrf_token)).headers["location"]
        assert first != second and (await client.get(first)).status_code == HTTPStatus.NOT_FOUND
        async with app.state.sessionmaker.begin() as db:
            row = await db.get(PrivacyExport, second.rsplit("/", 1)[1])
            row.expires_at = utcnow() - timedelta(seconds=1)
        assert (await client.get(second)).status_code == HTTPStatus.NOT_FOUND
        async with app.state.sessionmaker.begin() as db:
            await privacy_service.cleanup_exports(db, utcnow())
            assert await db.scalar(select(PrivacyExport.id)) is None
        latest = (await _export(client, owner.csrf_token)).headers["location"]
        await revoke_session(app.state.sessionmaker, app.state.settings, owner)
        assert (await client.get(latest)).status_code == HTTPStatus.UNAUTHORIZED
        async with app.state.sessionmaker.begin() as db:
            await privacy_service.cleanup_exports(db, utcnow())
            assert await db.scalar(select(PrivacyExport.id)) is None


async def test_export_rejects_stale_and_future_evidence(workspace_app: Any) -> None:
    app, (owner, _) = workspace_app
    app.state.settings.personal_export_enabled = True
    owner = await _interactive_session(app, owner.user_id)
    async with _client(app, owner.credential) as client:
        for delta in (timedelta(minutes=-11), timedelta(minutes=1)):
            async with app.state.sessionmaker.begin() as db:
                await db.execute(
                    update(ConsoleInteractiveAuth).values(verified_at=utcnow() + delta)
                )
            assert (await _export(client, owner.csrf_token)).status_code == HTTPStatus.UNAUTHORIZED
