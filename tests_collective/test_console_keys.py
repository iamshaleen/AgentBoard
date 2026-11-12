"""Actual cookie/session/service/DB flows and CSRF/owner isolation."""

# ruff: noqa: PLR2004, S106
from __future__ import annotations

from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select, update

from agents_collective.auth.api_keys import issue_api_key
from agents_collective.db import utcnow
from agents_collective.models import ApiKey, Audit, ConsoleSession, User


async def test_owner_forms_json_one_time_output_and_cookie_bearer_separation(key_app: Any) -> None:
    app, (owner, foreign) = key_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await client.get("/console/keys")).headers["location"] == "/login"
        client.cookies.set("ac_session", owner.credential)
        assert "Manage API keys" in (await client.get("/login")).text
        page = await client.get("/console/keys")
        assert page.status_code == 200
        assert "<title>API keys · Agents Collective</title>" in page.text
        assert "<a href='/login'>Account</a>" in page.text
        assert page.headers["referrer-policy"] == "same-origin"
        assert "form-action 'self'" in page.headers["content-security-policy"]
        assert owner.csrf_token in page.text
        created = await client.post(
            "/console/api/api-keys",
            data={
                "name": "<script>bad</script>",
                "csrf_token": owner.csrf_token,
                "expires_in_days": "1",
            },
            headers={"Origin": "http://testserver"},
        )
        assert created.status_code == 201 and created.headers["cache-control"] == "no-store"
        assert "Copy this key now" in created.text
        assert "<title>API key created · Agents Collective</title>" in created.text
        full_key = created.text.split("<pre>", 1)[1].split("</pre>", 1)[0]
        assert full_key and created.text.count(full_key) == 1
        metadata_page = await client.get("/console/api/api-keys")
        assert full_key not in metadata_page.text
        metadata = metadata_page.json()["api_keys"]
        assert len(metadata) == 1
        assert set(metadata[0]) == {
            "id",
            "name",
            "created_at",
            "expires_at",
            "last_used_at",
            "revoked_at",
        }
        key_id = metadata[0]["id"]
        page = await client.get("/console/keys")
        assert full_key not in page.text
        assert "<script>bad</script>" not in page.text and "&lt;script&gt;" in page.text
        other_key = await issue_api_key(
            app.state.sessionmaker, app.state.settings, foreign.user_id, "foreign"
        )
        listing = await client.get(
            "/console/api/api-keys", headers={"Authorization": f"Bearer {other_key.full_key}"}
        )
        assert listing.json()["api_keys"][0]["id"] == key_id
        for target in [other_key.metadata.id, str(uuid4())]:
            response = await client.post(
                f"/console/api/api-keys/{target}/revoke",
                json={"csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
            assert response.status_code == 204 and response.content == b""
        revoked = await client.post(
            f"/console/api/api-keys/{key_id}/revoke",
            data={"csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert revoked.status_code == 303 and revoked.headers["location"] == "/console/keys"
        repeat = await client.post(
            f"/console/api/api-keys/{key_id}/revoke",
            json={"csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert repeat.status_code == 204
        client.cookies.clear()
        assert (
            await client.get(
                "/console/api/api-keys", headers={"Authorization": f"Bearer {other_key.full_key}"}
            )
        ).status_code == 401
    async with app.state.sessionmaker() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "api_key.revoked")
            )
            == 1
        )


async def test_key_status_expires_at_equality_and_revoked_precedence(
    key_app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, (owner, _) = key_app
    expired = await issue_api_key(
        app.state.sessionmaker, app.state.settings, owner.user_id, "boundary"
    )
    revoked = await issue_api_key(
        app.state.sessionmaker, app.state.settings, owner.user_id, "revoked"
    )
    now = expired.metadata.expires_at
    async with app.state.sessionmaker.begin() as db:
        await db.execute(
            update(ApiKey)
            .where(ApiKey.id == expired.metadata.id)
            .values(expires_at=now, revoked_at=None)
        )
        await db.execute(
            update(ApiKey)
            .where(ApiKey.id == revoked.metadata.id)
            .values(expires_at=now, revoked_at=now)
        )
    monkeypatch.setattr("agents_collective.api.console_keys.utcnow", lambda: now)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential},
    ) as client:
        page = await client.get("/console/keys")
    assert page.status_code == 200
    assert "<span class='badge badge--warn'>Expired</span>" in page.text
    assert "<span class='badge badge--danger'>Revoked</span>" in page.text


@pytest.mark.parametrize(
    "origin,csrf",
    [
        (None, "valid"),
        ("null", "valid"),
        ("https://foreign.test", "valid"),
        ("http://testserver", None),
        ("http://testserver", "wrong"),
        ("http://testserver", "foreign"),
    ],
)
async def test_csrf_denial_never_mutates_keys_or_audit(
    key_app: Any, origin: str | None, csrf: str | None
) -> None:
    app, (owner, foreign) = key_app
    headers = {"Origin": origin} if origin is not None else {}
    token = {"valid": owner.csrf_token, "foreign": foreign.csrf_token}.get(csrf or "", csrf)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential},
    ) as client:
        for path, data in [
            ("/console/api/api-keys", {"name": "denied", "csrf_token": token}),
            (f"/console/api/api-keys/{uuid4()}/revoke", {"csrf_token": token}),
        ]:
            response = await client.post(path, json=data, headers=headers)
            assert response.status_code == 403
    async with app.state.sessionmaker() as db:
        assert await db.scalar(select(func.count()).select_from(ApiKey)) == 0
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action.like("api_key.%"))
            )
            == 0
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "n", "user_id": "forged"},
        {"name": "n", "scope": "admin"},
        {"name": "n", "permissions": ["all"]},
        {"name": "n", "expires_at": "future"},
        {"name": "n", "expires_in_days": None},
        {"name": "n", "expires_in_days": True},
        {"name": "n", "expires_in_days": 1.5},
        {"name": "n", "expires_in_days": 91},
        {"name": "n", "expires_in_days": 0},
        {"name": " "},
        [],
    ],
)
async def test_strict_json_rejects_authority_ttl_and_bad_input(key_app: Any, payload: Any) -> None:
    app, (owner, _) = key_app
    data = {**payload, "csrf_token": owner.csrf_token} if isinstance(payload, dict) else payload
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential},
    ) as client:
        response = await client.post(
            "/console/api/api-keys", json=data, headers={"Origin": "http://testserver"}
        )
        assert response.status_code == 422
    async with app.state.sessionmaker() as db:
        assert await db.scalar(select(func.count()).select_from(ApiKey)) == 0


@pytest.mark.parametrize(
    "raw,media",
    [
        ("name=a&name=b", "application/x-www-form-urlencoded"),
        ("name=%ZZ", "application/x-www-form-urlencoded"),
        ("broken", "application/x-www-form-urlencoded"),
        ('{"name":"a","name":"b"}', "application/json"),
        ("{", "application/json"),
        ("x", "text/plain"),
        ("n" * 4097, "application/json"),
        ("name=n&expires_in_days=true", "application/x-www-form-urlencoded"),
        ("name=n&expires_in_days=-1", "application/x-www-form-urlencoded"),
    ],
)
async def test_duplicate_malformed_bounded_input(key_app: Any, raw: str, media: str) -> None:
    app, (owner, _) = key_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential},
    ) as client:
        response = await client.post(
            "/console/api/api-keys",
            content=raw,
            headers={"Content-Type": media, "Origin": "http://testserver"},
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"] == {}


@pytest.mark.parametrize("invalid", ["missing", "stale", "expired", "revoked", "disabled"])
async def test_invalid_sessions_fail_closed(key_app: Any, invalid: str) -> None:
    app, (owner, _) = key_app
    async with app.state.sessionmaker.begin() as db:
        if invalid in {"expired", "revoked"}:
            field = "expires_at" if invalid == "expired" else "revoked_at"
            await db.execute(
                update(ConsoleSession)
                .where(ConsoleSession.user_id == owner.user_id)
                .values(**{field: utcnow()})
            )
        elif invalid == "disabled":
            await db.execute(
                update(User).where(User.id == owner.user_id).values(disabled_at=utcnow())
            )
    cookie = (
        {}
        if invalid == "missing"
        else {"ac_session": "acs_bad" if invalid == "stale" else owner.credential}
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver", cookies=cookie
    ) as client:
        assert (await client.get("/console/api/api-keys")).status_code == 401
        assert (
            await client.post(
                "/console/api/api-keys",
                json={"name": "n", "csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 401


async def test_session_db_error_safe_endpoint(
    key_app: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from sqlalchemy.exc import OperationalError

    from agents_collective.api import console_keys

    app, (owner, _) = key_app
    marker = "synthetic-password-hash-" + "d" * 64

    async def failure(*args: Any, **kwargs: Any) -> Any:
        raise OperationalError("SQL :hash", {"hash": marker}, OSError(marker))

    monkeypatch.setattr(console_keys, "require_console_user", failure)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential},
    ) as client:
        response = await client.get("/console/api/api-keys")
        assert response.status_code == 503
        assert marker not in response.text + caplog.text


async def test_json_and_optional_form_ttl_create_then_admission_removal_denies_management(
    key_app: Any,
) -> None:
    app, (owner, _) = key_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential},
    ) as client:
        for ttl in [1, 90]:
            response = await client.post(
                "/console/api/api-keys",
                json={"name": "json", "expires_in_days": ttl, "csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
            assert response.status_code == 201
            from datetime import datetime, timedelta

            payload = response.json()
            assert datetime.fromisoformat(payload["expires_at"]) - datetime.fromisoformat(
                payload["created_at"]
            ) == timedelta(days=ttl)
        response = await client.post(
            "/console/api/api-keys",
            data={"name": "form default", "expires_in_days": "", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert response.status_code == 201
        app.state.settings.allowed_principals = ["different-project/different-owner"]
        for method, path, data in [
            ("GET", "/console/api/api-keys", None),
            ("GET", "/console/keys", None),
            ("POST", "/console/api/api-keys", {"name": "denied", "csrf_token": owner.csrf_token}),
            (
                "POST",
                f"/console/api/api-keys/{payload['id']}/revoke",
                {"csrf_token": owner.csrf_token},
            ),
        ]:
            response = await client.request(
                method, path, json=data, headers={"Origin": "http://testserver"}
            )
            assert response.status_code == 403
    async with app.state.sessionmaker() as db:
        assert await db.scalar(select(func.count()).select_from(ApiKey)) == 3
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "api_key.revoked")
            )
            == 0
        )
