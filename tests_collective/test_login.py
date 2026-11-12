"""End-to-end local browser login routes with a fully isolated Supabase Auth transport."""

# ruff: noqa: PLR2004, PLR0915, SIM117  (literal HTTP status assertions and one end-to-end journey)

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import uuid
from collections.abc import Callable
from datetime import timedelta
from html.parser import HTMLParser
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, Response
from sqlalchemy import func, select, update

from agents_collective.app import create_app
from agents_collective.auth.login import _clear_cookie, _set_cookie, console_cookie_names
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.logging import configure_logging
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import Audit, ConsoleSession, LoginPending, User
from agents_collective.security.tokens import hash_token

_USER_ID = str(uuid.uuid4())


def test_productionconsole_cookie_names_and_security_flags() -> None:
    from types import SimpleNamespace

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(env="prod")))
    )
    session_name, pending_name = console_cookie_names(request)  # type: ignore[arg-type]
    assert (session_name, pending_name) == ("__Host-ac_session", "__Host-ac_login_pending")

    response = Response()
    _set_cookie(response, request, session_name, "opaque-value", 28800)  # type: ignore[arg-type]
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-ac_session=opaque-value;")
    assert "Max-Age=28800" in cookie
    assert "Path=/" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Secure" in cookie and "Domain=" not in cookie
    pending_response = Response()
    _set_cookie(pending_response, request, pending_name, "binding-fixture", 300)  # type: ignore[arg-type]
    pending_cookie = pending_response.headers["set-cookie"]
    assert "Max-Age=300" in pending_cookie and "Secure" in pending_cookie
    assert "HttpOnly" in pending_cookie and "Path=/" in pending_cookie

    cleared = Response()
    _clear_cookie(cleared, request, pending_name)  # type: ignore[arg-type]
    clear_cookie = cleared.headers["set-cookie"]
    assert clear_cookie.startswith("__Host-ac_login_pending=")
    assert "Max-Age=0" in clear_cookie
    assert "Path=/" in clear_cookie and "HttpOnly" in clear_cookie
    assert "SameSite=lax" in clear_cookie and "Secure" in clear_cookie
    assert "Domain=" not in clear_cookie


def _upstream_user() -> dict[str, object]:
    return {
        "id": _USER_ID,
        "email": "person@example.test",
        "email_confirmed_at": "2026-01-01T00:00:00Z",
        "is_anonymous": False,
        "app_metadata": {"provider": "google"},
        "user_metadata": {"full_name": "Test User"},
        "identities": [{"provider": "google"}],
    }


async def _login_app(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
) -> FastAPI:
    settings = collective_settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'login.db'}",
        supabase_url="https://hrergvrsimjmcehxdmon.supabase.co",
        supabase_publishable_key="sb_publishable_fake_login_test_key",
        token_pepper="p" * 32,
        secret_enc_key=Fernet.generate_key().decode(),
    )
    app = create_app(settings)
    await upgrade_to_head_async(app.state.engine)
    transport_handler = handler
    if transport_handler is None:

        def deny_request(_request: httpx.Request) -> httpx.Response:
            pytest.fail("unexpected external Supabase Auth request")

        transport_handler = deny_request
    from agents_collective.auth.supabase import SupabaseAuthClient

    app.state.supabase_auth = SupabaseAuthClient(
        settings, transport=httpx.MockTransport(transport_handler)
    )
    return app


async def test_root_login_callback_me_logout_and_two_browser_sessions(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    seen_verifiers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            form = json.loads(request.content)
            if form["auth_code"] == "old-code":
                assert form["code_verifier"] != seen_verifiers["old"]
                return httpx.Response(400, json={"message": "synthetic wrong PKCE"})
            seen_verifiers["second"] = form["code_verifier"]
            return httpx.Response(
                201,
                json={
                    "access_token": "synthetic-access-secret",
                    "refresh_token": "synthetic-refresh-secret",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "user": _upstream_user(),
                },
            )
        assert request.url.path.endswith("/user")
        assert request.headers["authorization"] == "Bearer synthetic-access-secret"
        return httpx.Response(200, json=_upstream_user())

    app = await _login_app(collective_settings, tmp_path, handler)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as first:
            root = await first.get("/", follow_redirects=False)
            assert root.status_code == 303 and root.headers["location"] == "/login"
            login = await first.get(root.headers["location"])
            assert login.status_code == 200 and "Continue with Google" in login.text

            await first.get("/auth/google", follow_redirects=False)
            old_cookie = first.cookies["ac_login_pending"]
            async with app.state.sessionmaker() as db:
                old_hash = hash_token(old_cookie, pepper="p" * 32)
                old_pending = await db.scalar(
                    select(LoginPending).where(LoginPending.browser_token_hash == old_hash)
                )
                assert old_pending is not None
                old_verifier = (
                    Fernet(app.state.settings.secret_enc_key[0].encode())
                    .decrypt(old_pending.verifier_enc.encode())
                    .decode()
                )
            seen_verifiers["old"] = old_verifier
            await first.get("/auth/google", follow_redirects=False)
            assert first.cookies["ac_login_pending"] != old_cookie
            old_callback = await first.get("/auth/callback?code=old-code", follow_redirects=False)
            assert old_callback.status_code == 303
            assert "ac_login_pending" not in first.cookies

            await first.get("/auth/google", follow_redirects=False)
            callback = await first.get(
                "/auth/callback", params={"code": "new-code"}, follow_redirects=False
            )
            assert (
                callback.status_code == 303
                and callback.headers["location"] == "/login?authenticated=1"
            )
            assert first.cookies.get("ac_session")
            signed_in = await first.get("/login")
            assert "Manage workspaces" in signed_in.text
            me = await first.get("/auth/me")
            assert me.status_code == 200
            content = me.json()
            local_id = content["user"]["id"]
            assert str(uuid.UUID(local_id)) == local_id and local_id != _USER_ID
            assert content["user"] == {
                "id": local_id,
                "email": "person@example.test",
                "display_name": "Test User",
            }
            assert (
                "synthetic-access-secret" not in me.text
                and "synthetic-refresh-secret" not in me.text
            )
            assert "credential" not in content and "token_hash" not in content
            csrf = content["csrf_token"]

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
            ) as second:
                assert (await second.get("/auth/me")).status_code == 401
                await second.get("/auth/google", follow_redirects=False)
                await second.get(
                    "/auth/callback", params={"code": "new-code"}, follow_redirects=False
                )
                assert (await second.get("/auth/me")).status_code == 200
                assert (await first.get("/auth/me")).status_code == 200

            bad_origin = await first.post(
                "/logout", data={"csrf_token": csrf}, headers={"Origin": "https://evil.test"}
            )
            assert bad_origin.status_code == 403
            logout = await first.post(
                "/logout", data={"csrf_token": csrf}, headers={"Origin": "http://127.0.0.1:8000"}
            )
            assert logout.status_code == 204
            assert (await first.get("/auth/me")).status_code == 401
            assert (await first.get("/logout")).status_code == 405


async def test_callback_without_binding_clears_pending_and_does_not_call_provider(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    app = await _login_app(collective_settings, tmp_path)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client:
            response = await client.get(
                "/auth/callback?code=synthetic-code", follow_redirects=False
            )
            assert response.status_code == 303
            assert "ac_login_pending" in response.headers["set-cookie"]
            assert (await client.get("/auth/me")).status_code == 401


async def test_httpx_transport_exception_is_logged_without_request_secrets(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            "synthetic error Authorization: Bearer access-secret Cookie: session-secret "
            "apikey: publishable-secret"
        )

    app = await _login_app(collective_settings, tmp_path, handler)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client:
            stream = io.StringIO()
            configure_logging()
            stream_handler = logging.getLogger().handlers[0]
            assert isinstance(stream_handler, logging.StreamHandler)
            stream_handler.setStream(stream)
            await client.get("/auth/google", follow_redirects=False)
            response = await client.get(
                "/auth/callback",
                params={"code": "synthetic-oauth-code"},
                follow_redirects=False,
            )
            assert response.status_code == 303
            serialized = stream.getvalue()
            assert "hosted_login_upstream_failure" in serialized
            for secret in (
                "synthetic-oauth-code",
                "access-secret",
                "session-secret",
                "publishable-secret",
                "sb_publishable_fake_login_test_key",
            ):
                assert secret not in serialized


async def test_login_uses_configured_origin_despite_host_and_forwarded_headers(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    app = await _login_app(collective_settings, tmp_path)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client:
            response = await client.get(
                "/auth/google",
                headers={
                    "Host": "evil.example",
                    "X-Forwarded-Host": "evil.example",
                    "X-Forwarded-Proto": "https",
                },
                follow_redirects=False,
            )
            assert response.status_code == 302
            query = httpx.URL(response.headers["location"]).params
            assert query["redirect_to"] == "http://127.0.0.1:8000/auth/callback"
            assert "state" not in query and "flow_id" not in query


class _PkceProvider:
    """Synthetic provider whose one-use codes are bound to the actual authorize challenge."""

    def __init__(self) -> None:
        self.codes: dict[str, str] = {}
        self.calls: list[str] = []
        self.failure = ""

    def register(self, response: httpx.Response) -> str:
        assert response.status_code == 302
        code = uuid.uuid4().hex
        self.codes[code] = httpx.URL(response.headers["location"]).params["code_challenge"]
        return code

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.url.path.endswith("/token"):
            body = json.loads(request.content)
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest())
                .rstrip(b"=")
                .decode()
            )
            if self.failure == "exchange" or self.codes.get(body["auth_code"]) != challenge:
                return httpx.Response(400, json={"error": "invalid_grant"})
            del self.codes[body["auth_code"]]
            return httpx.Response(
                200,
                json={
                    "access_token": "opaque-access-fixture",
                    "refresh_token": "opaque-refresh-fixture",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "user": {"id": _USER_ID} if self.failure != "schema" else {},
                },
            )
        if self.failure == "user":
            return httpx.Response(401, json={"error": "verification_failed"})
        return httpx.Response(200, json=_upstream_user())


class _LogoutForm(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.token: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "form":
            assert values.get("method") == "post" and values.get("action") == "/logout"
        if tag == "input" and values.get("name") == "csrf_token":
            assert values.get("type") == "hidden"
            self.token = values.get("value")


@pytest.mark.parametrize("signed_in", [False, True])
async def test_login_referrer_policy_allows_native_same_origin_logout(
    collective_settings: Callable[..., CollectiveSettings], tmp_path: Any, signed_in: bool
) -> None:
    provider = _PkceProvider()
    app = await _login_app(collective_settings, tmp_path, provider)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=app.state.settings.public_base_url
        ) as client,
    ):
        if signed_in:
            code = provider.register(await client.get("/auth/google"))
            callback = await client.get("/auth/callback", params={"code": code})
            assert callback.headers["referrer-policy"] == "no-referrer"
            assert callback.headers["cache-control"] == "no-store"
        page = await client.get("/login")
        assert page.headers["referrer-policy"] == "same-origin"
        assert page.headers["cache-control"] == "no-store"
        assert page.headers["content-security-policy"] == (
            "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "script-src 'self'; "
            + ("connect-src 'self'; " if signed_in else "")
            + "style-src 'self'"
        )
        assert ("data-logout-csrf" in page.text) == signed_in
        assert (await client.get("/healthz")).headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("encoding", ["form", "json"])
async def test_logout_csrf_rejections_preserve_sessions_and_success_revokes_only_selected(
    collective_settings: Callable[..., CollectiveSettings], tmp_path: Any, encoding: str
) -> None:
    provider = _PkceProvider()
    app = await _login_app(collective_settings, tmp_path, provider)
    origin = app.state.settings.public_base_url
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as selected,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as independent,
    ):
        for client in (selected, independent):
            code = provider.register(await client.get("/auth/google"))
            assert (await client.get("/auth/callback", params={"code": code})).status_code == 303
        page = await selected.get("/login")
        form = _LogoutForm()
        form.feed(page.text)
        assert form.token
        assert f"data-logout-csrf='{form.token}'" in page.text
        join = await selected.get("/join")
        assert join.headers["referrer-policy"] == "no-referrer"
        assert f"data-logout-csrf='{form.token}'" in join.text
        selected_cookie = selected.cookies["ac_session"]
        for token, sent_origin in [
            (form.token, "null"),
            (form.token, None),
            (form.token, "https://evil.test"),
            ("wrong", origin),
            ("", origin),
            (None, origin),
        ]:
            payload = {} if token is None else {"csrf_token": token}
            response = await selected.post(
                "/logout",
                headers={} if sent_origin is None else {"Origin": sent_origin},
                data=payload if encoding == "form" else None,
                json=payload if encoding == "json" else None,
            )
            assert response.status_code == 403
            assert "csrf_failed" in response.text
            assert selected.cookies["ac_session"] == selected_cookie
            assert (await selected.get("/auth/me")).status_code == 200
            assert (await independent.get("/auth/me")).status_code == 200
        payload = {"csrf_token": form.token}
        response = await selected.post(
            "/logout",
            headers={"Origin": origin},
            data=payload if encoding == "form" else None,
            json=payload if encoding == "json" else None,
        )
        assert response.status_code == 204 and not response.content
        assert "location" not in response.headers
        assert "ac_session" not in selected.cookies
        assert (await selected.get("/auth/me")).status_code == 401
        assert (
            await selected.get("/auth/me", headers={"Cookie": f"ac_session={selected_cookie}"})
        ).status_code == 401
        assert (await independent.get("/auth/me")).status_code == 200
        assert "Continue with Google" in (await selected.get("/login")).text


@pytest.mark.parametrize(
    "failure",
    [
        "denial",
        "missing_code",
        "empty_code",
        "oversized_code",
        "missing_binding",
        "wrong_binding",
        "expired",
        "replaced",
        "exchange",
        "schema",
        "user",
    ],
)
async def test_callback_failures_have_no_local_auth_effect(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
    failure: str,
) -> None:
    provider = _PkceProvider()
    app = await _login_app(collective_settings, tmp_path, provider)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client,
    ):
        code = provider.register(await client.get("/auth/google"))
        params = {"code": code}
        if failure == "denial":
            params = {"error": "access_denied"}
        elif failure == "missing_code":
            params = {}
        elif failure == "empty_code":
            params = {"code": ""}
        elif failure == "oversized_code":
            params = {"code": "x" * 4097}
        elif failure == "missing_binding":
            client.cookies.clear()
        elif failure == "wrong_binding":
            client.cookies.clear()
            client.cookies.set(
                "ac_login_pending", "foreign-browser-fixture", domain="127.0.0.1", path="/"
            )
        elif failure == "expired":
            async with app.state.sessionmaker.begin() as db:
                await db.execute(
                    update(LoginPending).values(expires_at=utcnow() - timedelta(seconds=1))
                )
        elif failure == "replaced":
            await client.get("/auth/google")
        else:
            provider.failure = failure
        response = await client.get("/auth/callback", params=params)
        assert response.status_code == 303
        assert response.headers["location"] == "/login?error=sign_in_failed"
        assert "ac_login_pending" not in client.cookies
        assert (await client.get("/auth/me")).status_code == 401
        async with app.state.sessionmaker() as db:
            assert await db.scalar(select(func.count()).select_from(User)) == 0
            assert await db.scalar(select(func.count()).select_from(ConsoleSession)) == 0
            audits = (await db.scalars(select(Audit).where(Audit.action == "auth.refused"))).all()
            assert len(audits) == 1
            assert code not in str(audits[0].detail)
        if failure in {
            "denial",
            "missing_code",
            "empty_code",
            "oversized_code",
            "missing_binding",
            "wrong_binding",
            "expired",
        }:
            assert not provider.calls


async def test_foreign_browser_code_and_concurrent_replay(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    provider = _PkceProvider()
    app = await _login_app(collective_settings, tmp_path, provider)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as first,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as other,
    ):
        code = provider.register(await first.get("/auth/google"))
        provider.register(await other.get("/auth/google"))
        injected = await other.get("/auth/callback", params={"code": code})
        assert injected.headers["location"] == "/login?error=sign_in_failed"
        assert (await other.get("/auth/me")).status_code == 401
        responses = await asyncio.wait_for(
            asyncio.gather(
                first.get("/auth/callback", params={"code": code}),
                first.get("/auth/callback", params={"code": code}),
            ),
            10,
        )
        assert sum(r.headers["location"] == "/login?authenticated=1" for r in responses) == 1
        assert (await first.get("/auth/me")).status_code == 200
        replay = await first.get("/auth/callback", params={"code": code})
        assert replay.headers["location"] == "/login?error=sign_in_failed"
        async with app.state.sessionmaker() as db:
            assert await db.scalar(select(func.count()).select_from(User)) == 1
            assert await db.scalar(select(func.count()).select_from(ConsoleSession)) == 1


async def test_restart_key_rotation_csrf_form_tabs_and_disabled_session(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    from agents_collective.auth.supabase import SupabaseAuthClient

    provider = _PkceProvider()
    first_app = await _login_app(collective_settings, tmp_path, provider)
    before = first_app.state.settings
    async with (
        first_app.router.lifespan_context(first_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=first_app), base_url=before.public_base_url
        ) as browser,
    ):
        code = provider.register(await browser.get("/auth/google"))
        cookies = httpx.Cookies(browser.cookies)
    rotated = before.model_copy(
        update={"secret_enc_key": [Fernet.generate_key().decode(), *before.secret_enc_key]}
    )
    second_app = create_app(rotated)
    second_app.state.supabase_auth = SupabaseAuthClient(
        rotated, transport=httpx.MockTransport(provider)
    )
    async with (
        second_app.router.lifespan_context(second_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=second_app),
            base_url=rotated.public_base_url,
            cookies=cookies,
        ) as browser,
    ):
        assert (await browser.get("/auth/callback", params={"code": code})).headers[
            "location"
        ] == "/login?authenticated=1"
        signed_in = (await browser.get("/auth/me")).json()
        first_csrf = signed_in["csrf_token"]
        local_id = signed_in["user"]["id"]
        cookies = httpx.Cookies(browser.cookies)
    third_app = create_app(rotated)
    third_app.state.supabase_auth = SupabaseAuthClient(
        rotated, transport=httpx.MockTransport(provider)
    )
    async with (
        third_app.router.lifespan_context(third_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=third_app),
            base_url=rotated.public_base_url,
            cookies=cookies,
        ) as browser,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=third_app),
            base_url=rotated.public_base_url,
            cookies=cookies,
        ) as tab,
    ):
        assert (await browser.get("/auth/me")).json()["csrf_token"] == first_csrf
        assert (await tab.get("/auth/me")).json()["csrf_token"] == first_csrf
        async with third_app.state.sessionmaker.begin() as db:
            await db.execute(
                update(User)
                .where(User.id == local_id)
                .values(display_name="<script>fixture</script>")
            )
        page = await browser.get("/login")
        assert "&lt;script&gt;fixture&lt;/script&gt;" in page.text
        assert "<script>" not in page.text
        assert first_csrf in page.text and "Sign out" in page.text
        assert (
            page.headers["cache-control"] == "no-store"
            and "form-action 'self'" in page.headers["content-security-policy"]
        )
        new_code = provider.register(await browser.get("/auth/google"))
        await browser.get("/auth/callback", params={"code": new_code})
        new_csrf = (await browser.get("/auth/me")).json()["csrf_token"]
        assert new_csrf != first_csrf
        assert (await tab.get("/auth/me")).status_code == 401
        for token, origin in [
            (first_csrf, rotated.public_base_url),
            (new_csrf, None),
            (new_csrf, "https://evil.test"),
        ]:
            response = await browser.post(
                "/logout", json={"csrf_token": token}, headers={"Origin": origin} if origin else {}
            )
            assert response.status_code == 403
        async with third_app.state.sessionmaker.begin() as db:
            await db.execute(update(User).where(User.id == local_id).values(disabled_at=utcnow()))
        assert (await browser.get("/auth/me")).status_code == 401
        assert (
            await browser.post(
                "/logout",
                json={"csrf_token": new_csrf},
                headers={"Origin": rotated.public_base_url},
            )
        ).status_code == 401


async def test_cookieless_persistent_cap_and_early_rate_limits(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    provider = _PkceProvider()
    app = await _login_app(collective_settings, tmp_path, provider)
    app.state.settings.login_pending_max = 2
    app.state.settings.rl_login_per_minute = 20
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client,
    ):
        for _ in range(2):
            client.cookies.clear()
            response = await client.get("/auth/google")
            assert response.status_code == 302
            assert "Max-Age=300" in response.headers["set-cookie"]
            assert (
                "HttpOnly" in response.headers["set-cookie"]
                and "Secure" not in response.headers["set-cookie"]
            )
        client.cookies.clear()
        response = await client.get("/auth/google")
        assert response.status_code == 429 and response.headers["retry-after"] == "60"
        async with app.state.sessionmaker() as db:
            assert await db.scalar(select(func.count()).select_from(LoginPending)) == 2
        from agents_collective.security.rate_limit import Limiter

        app.state.login_limiter = Limiter()
        app.state.settings.rl_login_per_minute = 1
        app.state.settings.rl_callback_per_minute = 1
        app.state.settings.login_pending_max = 3
        code = provider.register(await client.get("/auth/google"))
        # Denial uses callback quota but does not consume the pending row.
        await client.get("/auth/callback", params={"error": "access_denied"})
        response = await client.get("/auth/callback", params={"code": code})
        assert response.status_code == 429 and int(response.headers["retry-after"]) > 0
        assert not provider.calls
        async with app.state.sessionmaker() as db:
            assert await db.scalar(select(func.count()).select_from(LoginPending)) == 3
            assert await db.scalar(select(func.count()).select_from(ConsoleSession)) == 0
        response = await client.get("/auth/google", headers={"X-Forwarded-For": "203.0.113.99"})
        assert response.status_code == 429 and int(response.headers["retry-after"]) > 0
