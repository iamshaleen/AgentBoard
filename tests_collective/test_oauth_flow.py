"""Actual create_app/lifespan; only the PKCE-bound upstream Google transport is fake."""

# ruff: noqa: F811, PLR2004 (shared fixtures and exact protocol status assertions)
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from mcp.shared.auth import OAuthClientInformationFull
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective import app as app_module
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import CollectiveSettings
from agents_collective.migrations import upgrade_to_head_async
from tests_collective.test_login import _upstream_user
from tests_collective.test_oauth_consent import _VERIFIER, Harness, Inputs, completion_target


@pytest_asyncio.fixture
async def mounted_flow(
    isolated_auth_engine: AsyncEngine,
    key_settings: CollectiveSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Harness]:
    await upgrade_to_head_async(isolated_auth_engine)
    monkeypatch.setattr(app_module, "build_engine", lambda settings: isolated_auth_engine)
    app = app_module.create_app(key_settings)
    h = Harness(
        app,
        app.state.sessionmaker,
        key_settings,
        OAuthClientInformationFull(client_id="unregistered"),
        app.state.oauth_consent_flow,
    )

    issued_users: dict[str, dict[str, object]] = {}

    def upstream(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            values = json.loads(request.content)
            verifier, code = values["code_verifier"], values["auth_code"]
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                .decode()
                .rstrip("=")
            )
            if h.codes.get(code) != challenge:
                return httpx.Response(400, json={"message": "PKCE mismatch"})
            h.exchanges.append((code, verifier))
            user = _upstream_user()
            if code.startswith("second-owner"):
                user["id"] = "00000000-0000-4000-8000-000000000002"
            access = "synthetic-upstream-access-" + code
            issued_users[access] = user
            return httpx.Response(
                200,
                json={
                    "access_token": access,
                    "refresh_token": "synthetic-upstream-refresh",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "user": user,
                },
            )
        assert request.url.path.endswith("/user")
        access = request.headers["authorization"].removeprefix("Bearer ")
        assert access in issued_users
        return httpx.Response(200, json=issued_users[access])

    await app.state.supabase_auth.close()
    app.state.supabase_auth = SupabaseAuthClient(
        key_settings, transport=httpx.MockTransport(upstream)
    )
    ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    stop = asyncio.Event()

    async def serve() -> None:
        try:
            async with app.router.lifespan_context(app):
                ready.set_result(None)
                await stop.wait()
        except BaseException as error:
            if not ready.done():
                ready.set_exception(error)
            raise

    owner = asyncio.create_task(serve())
    await ready
    try:
        async with h.browser() as b:
            registration = await b.post(
                "/register",
                json={
                    "token_endpoint_auth_method": "none",
                    "application_type": "web",
                    "redirect_uris": ["https://client.example/cb?x=1"],
                    "scope": "collective",
                    "grant_types": ["authorization_code", "refresh_token"],
                },
            )
            assert registration.status_code == 201, registration.text
            h.client = OAuthClientInformationFull.model_validate(registration.json())
        yield h
    finally:
        stop.set()
        await owner


async def consent_redirect(h: Harness, b: httpx.AsyncClient, url: str) -> tuple[str, str]:
    response = await b.get(url)
    assert response.status_code == 302, response.text
    page = await b.get(response.headers["location"])
    assert page.status_code == 200, page.text
    continued = await b.post(
        "/oauth/consent/continue",
        data=Inputs(page.text).fields,
        headers={"Origin": h.settings.public_base_url},
    )
    assert continued.status_code == 303, continued.text
    locator = continued.headers["location"]
    if not b.cookies.get("ac_session"):
        await h.login(b, locator)
    page = await b.get(locator)
    assert page.status_code == 200, page.text
    decision = await h.decide(b, Inputs(page.text).fields)
    params = parse_qs(urlsplit(completion_target(decision)).query)
    return params["code"][0], params.get("state", [""])[0]


async def token_pair(h: Harness, b: httpx.AsyncClient) -> dict[str, Any]:
    _, fields = await h.shown(b)
    result = await h.decide(b, fields)
    code = parse_qs(urlsplit(completion_target(result)).query)["code"][0]
    response = await b.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": h.client.client_id,
            "code_verifier": _VERIFIER,
            "resource": h.settings.public_base_url + "/mcp",
        },
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


async def test_full_mounted_flow(mounted_flow: Harness) -> None:
    h = mounted_flow
    async with h.browser() as b:
        pair = await token_pair(h, b)
        assert h.exchanges
        auth = {
            "Authorization": "Bearer " + pair["access_token"],
            "Accept": "application/json, text/event-stream",
        }
        response = await b.post(
            "/mcp",
            headers=auth,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "whoami", "arguments": {}},
            },
        )
        assert response.status_code == 200, response.text
        value = response.json()["result"]["structuredContent"]
        assert value["scope"] == "collective" and value["owner_user_id"] != h.client.client_id
        assert value["agent_id"] is None and value["agent_name"] is None
        assert value["untrusted_fields"] == []
        rotated = await b.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": pair["refresh_token"],
                "client_id": h.client.client_id,
                "resource": h.settings.public_base_url + "/mcp",
            },
        )
        assert rotated.status_code == 200, rotated.text
        assert (
            await b.post(
                "/mcp", headers=auth, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
            )
        ).status_code == 401
        revoked = await b.post(
            "/revoke",
            data={"client_id": h.client.client_id, "token": rotated.json()["refresh_token"]},
        )
        assert revoked.status_code == 200, revoked.text
        auth["Authorization"] = "Bearer " + rotated.json()["access_token"]
        assert (
            await b.post(
                "/mcp", headers=auth, json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"}
            )
        ).status_code == 401


async def test_two_owners_interleaved_contexts(mounted_flow: Harness) -> None:
    h = mounted_flow
    async with h.browser() as first, h.browser() as second:
        first_pair = await token_pair(h, first)
        first_cid = h.client.client_id
        registration = await second.post(
            "/register",
            json={
                "token_endpoint_auth_method": "none",
                "application_type": "native",
                "redirect_uris": ["https://client.example/cb?x=1"],
            },
        )
        assert registration.status_code == 201
        h.client = OAuthClientInformationFull.model_validate(registration.json())
        locator = await h.bound(second)
        await h.login(second, locator, code="second-owner-login")
        second_pair = await token_pair(h, second)
        owners = []
        for browser, pair in (
            (first, first_pair),
            (second, second_pair),
            (first, first_pair),
            (second, second_pair),
        ):
            response = await browser.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer " + pair["access_token"],
                    "Accept": "application/json",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "whoami", "arguments": {}},
                },
            )
            assert response.status_code == 200, response.text
            owners.append(response.json()["result"]["structuredContent"]["owner_user_id"])
        assert owners[0] == owners[2] and owners[1] == owners[3] and owners[0] != owners[1]
        assert all(owner not in (first_cid, h.client.client_id) for owner in owners)


async def test_authorize_rejects_ambiguous_content_type_before_sdk(mounted_flow: Harness) -> None:
    from urllib.parse import urlencode

    from tests_collective.test_oauth_consent import _CHALLENGE

    h = mounted_flow
    async with h.browser() as b:
        response = await b.post(
            "/authorize",
            content=urlencode(
                {
                    "client_id": h.client.client_id,
                    "response_type": "code",
                    "code_challenge": _CHALLENGE,
                }
            ),
            headers=[
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Type", "application/json"),
            ],
        )
        assert response.status_code == 400
        assert await h.counts() == (0, 0, 0)


_CLAUDE_REDIRECT = "http://localhost:3118/callback"
_CLAUDE_REGISTRATION = {
    "redirect_uris": [_CLAUDE_REDIRECT],
    "token_endpoint_auth_method": "none",
    "grant_types": ["authorization_code", "refresh_token"],
    "response_types": ["code"],
    "scope": "collective",
}


async def test_claude_localhost_registration_and_exact_token_binding(
    mounted_flow: Harness,
) -> None:
    h = mounted_flow
    async with h.browser() as b:
        registration = await b.post("/register", json=_CLAUDE_REGISTRATION)
        assert registration.status_code == 201, registration.text
        registered = registration.json()
        assert registered["application_type"] == "native"
        client_id = registered["client_id"]
        stored = await OAuthClientRegistry(h.factory).get_client(client_id)
        assert stored is not None
        assert stored.application_type == "native"
        assert [str(uri) for uri in stored.redirect_uris or []] == [_CLAUDE_REDIRECT]
        h.client = stored
        redirect = "http://localhost:43118/callback"
        locator, fields = await h.shown(b, redirect_uri=redirect)
        page = await b.get(locator)
        assert f"<p>Redirect: {redirect}</p>" in page.text
        assert (
            "<p>Warning: This app will receive the authorization response on your device.</p>"
            in page.text
        )
        decision = await h.decide(b, fields)
        target = completion_target(decision)
        assert target.startswith(redirect + "?")
        code = parse_qs(urlsplit(target).query)["code"][0]
        form = {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "code_verifier": _VERIFIER,
            "resource": h.settings.public_base_url + "/mcp",
        }
        for wrong in ({}, {"redirect_uri": _CLAUDE_REDIRECT}):
            response = await b.post("/token", data={**form, **wrong})
            assert response.status_code == 400, response.text
            assert response.json()["error"] == "invalid_grant"
        response = await b.post("/token", data={**form, "redirect_uri": redirect})
        assert response.status_code == 200, response.text


@pytest.mark.parametrize("port", [1, 43118, 65535])
async def test_claude_registration_accepts_canonical_callback_ports(
    mounted_flow: Harness, port: int
) -> None:
    redirects = [f"http://localhost:{port}/callback"]
    async with mounted_flow.browser() as b:
        response = await b.post(
            "/register", json={**_CLAUDE_REGISTRATION, "redirect_uris": redirects}
        )
    assert response.status_code == 201, response.text
    assert response.json()["application_type"] == "native"
    assert response.json()["redirect_uris"] == redirects


@pytest.mark.parametrize(
    "changes",
    [
        {"application_type": None},
        {"application_type": "web"},
        {"redirect_uris": ["http://localhost/callback"]},
        {"redirect_uris": ["http://localhost:0/callback"]},
        {"redirect_uris": ["http://localhost:65536/callback"]},
        {"redirect_uris": ["http://localhost:03118/callback"]},
        {"redirect_uris": ["http://LOCALHOST:3118/callback"]},
        {"redirect_uris": ["http://localhost.:3118/callback"]},
        {"redirect_uris": ["http://user@localhost:3118/callback"]},
        {"redirect_uris": ["http://localhost:3118/%63allback"]},
        {"redirect_uris": ["http://localhost:3118/other-callback"]},
        {"redirect_uris": [_CLAUDE_REDIRECT + "?"]},
        {"redirect_uris": [_CLAUDE_REDIRECT + "?x=1"]},
        {"redirect_uris": [_CLAUDE_REDIRECT + "#"]},
        {"redirect_uris": [_CLAUDE_REDIRECT, "http://localhost:3119/callback"]},
        {"redirect_uris": ["http://127.0.0.1:3118/callback"]},
        {"redirect_uris": ["https://client.example/callback"]},
        {"token_endpoint_auth_method": None},
        {"grant_types": ["authorization_code"]},
        {"grant_types": ["authorization_code", "refresh_token", "refresh_token"]},
        {"response_types": None},
        {"response_types": ["code", "code"]},
        {"client_secret": None},
        {"client_name": 42},
        {"unknown": None},
    ],
)
async def test_claude_registration_rejects_out_of_policy_shapes(
    mounted_flow: Harness, changes: dict[str, object]
) -> None:
    async with mounted_flow.browser() as b:
        response = await b.post("/register", json={**_CLAUDE_REGISTRATION, **changes})
        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_client_metadata"


async def test_explicit_native_localhost_registration_keeps_path_and_query(
    mounted_flow: Harness,
) -> None:
    h = mounted_flow
    redirect = "http://localhost:3118/custom/cb?x=1"
    async with h.browser() as b:
        payload = {
            **_CLAUDE_REGISTRATION,
            "application_type": "native",
            "redirect_uris": [redirect],
        }
        for alias in (
            "http://LOCALHOST:3118/custom/cb?x=1",
            "http://localhost.:3118/custom/cb?x=1",
            "http://localhost:03118/custom/cb?x=1",
        ):
            rejected = await b.post("/register", json={**payload, "redirect_uris": [alias]})
            assert rejected.status_code == 400, rejected.text
        registered = await b.post("/register", json=payload)
        assert registered.status_code == 201, registered.text
        h.client = OAuthClientInformationFull.model_validate(registered.json())
        await h.intent(b, redirect_uri=redirect.replace(":3118", ":43118"))
