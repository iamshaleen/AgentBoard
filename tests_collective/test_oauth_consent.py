"""Actual unmounted HTTP/SDK/Google login boundary on independent disposable stores."""

# ruff: noqa: PLR2004, PLR0915, S105, S106
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import timedelta
from html.parser import HTMLParser
from typing import Any, cast
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.provider import AuthorizationParams, AuthorizeError
from mcp.shared.auth import OAuthClientInformationFull
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agents_collective.app import create_app
from agents_collective.auth.authorization_http import validate_raw_authorization_request
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.consent import OAuthConsentFlow, consent_router
from agents_collective.auth.sessions import _lock_admission
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import (
    Audit,
    ConsoleSession,
    LoginPending,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthClientActivity,
    OAuthConsent,
    OAuthPendingAuthorization,
    User,
)
from tests_collective.test_login import _upstream_user

_VERIFIER = "v" * 64
_CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(_VERIFIER.encode()).digest()).decode().rstrip("=")
)


class CompletionDocument(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.refresh: list[str] = []
        self.links: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        assert tag in {"html", "head", "meta", "body", "p", "a"}
        values = dict(attrs)
        assert len(values) == len(attrs) and not any(k.lower().startswith("on") for k in values)
        if tag == "meta" and values.get("http-equiv") == "refresh":
            assert set(values) == {"http-equiv", "content"}
            content = values["content"]
            assert content is not None and content.startswith('0;url="') and content.endswith('"')
            target = content[len('0;url="') : -1]
            assert '"' not in target
            self.refresh.append(target)
        if tag == "a":
            assert set(values) == {"href"} and values["href"] is not None
            self.links.append(values["href"])


def completion_target(response: httpx.Response) -> str:
    from agents_collective.auth.consent import _HEADERS

    assert response.status_code == 200
    assert "location" not in response.headers and "refresh" not in response.headers
    assert response.headers.get_list("content-security-policy") == [
        _HEADERS["Content-Security-Policy"]
    ]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    doc = CompletionDocument(response.text)
    assert len(doc.refresh) == len(doc.links) == 1 and doc.refresh == doc.links
    return doc.links[0]


@pytest.mark.parametrize("decision", ["approve", "deny"])
async def test_completion_document_and_decision_keep_static_policy(
    http_flow: Harness, decision: str
) -> None:
    from agents_collective.auth.consent import _HEADERS

    h = http_flow
    original = dict(_HEADERS)
    async with h.browser() as browser:
        locator, fields = await h.shown(browser, state="private-state")
        page = await browser.get(locator)
        assert page.headers.get_list("content-security-policy") == [
            original["Content-Security-Policy"]
        ]
        assert page.headers["referrer-policy"] == "same-origin"
        response = await h.decide(browser, fields, decision)
        target = completion_target(response)
        query = parse_qs(urlsplit(target).query)
        assert query["state"] == ["private-state"] and query["x"] == ["1"]
        assert ("code" in query) == (decision == "approve")
        assert all(
            "private-state" not in v and "client.example" not in v
            for v in response.headers.values()
        )
        failed = await h.decide(browser, fields, decision)
        assert failed.status_code == 400
        assert failed.headers["content-security-policy"] == original["Content-Security-Policy"]
        for path in ("/login", "/healthz", "/console/keys"):
            assert "client.example" not in (await browser.get(path)).headers.get(
                "content-security-policy", ""
            )
    assert original == _HEADERS


@pytest.mark.parametrize(
    "uri",
    [
        "https://client.example:443/cb?x=private",
        "https://client.example:8443/cb",
        "https://bücher.example/cb",
        "https://faß.example/cb",
        "http://127.0.0.1:8123/cb",
        "http://127.0.0.1:8000/cb",
        "http://[::1]:8123/cb",
        "https://client.example/a'b\"c&d/%22/%27/%2F?x=&x=two&quoted=%22%27%26",
    ],
)
@pytest.mark.parametrize("decision", ["approve", "deny"])
def test_completion_target_encoding_and_meta_grammar(uri: str, decision: str) -> None:
    from agents_collective.auth.consent import _HEADERS, _completion_html, _completion_target

    state = "<&>\"'state"
    code = "synthetic-code" if decision == "approve" else None
    target = _completion_target(uri, state, code)
    response = httpx.Response(
        200, text=_completion_html(target), headers={**_HEADERS, "Referrer-Policy": "no-referrer"}
    )
    assert completion_target(response) == target
    before, after = urlsplit(uri), urlsplit(target)
    assert (after.scheme, after.netloc) == (before.scheme, before.netloc)
    assert after.path == before.path.replace('"', "%22")
    from urllib.parse import parse_qsl

    expected = parse_qsl(before.query, keep_blank_values=True)
    assert parse_qsl(after.query, keep_blank_values=True) == expected + (
        [("code", code)]
        if code is not None
        else [("error", "access_denied"), ("error_description", "Authorization denied.")]
    ) + [("state", state)]


@pytest.mark.parametrize("decision", ["approve", "deny"])
@pytest.mark.parametrize(
    "uri",
    [
        "https://client.example:443/cb?x=private",
        "https://client.example:8443/cb",
        "https://bücher.example/cb",
        "http://127.0.0.1:8123/cb",
        "http://[::1]:8123/cb",
        "https://client.example/a'b\"c&d/%22/%27/%2F?x=&x=two&quoted=%22%27%26",
    ],
)
async def test_completion_on_real_intent_preserves_original_binding(
    http_flow: Harness, uri: str, decision: str
) -> None:
    from pydantic import AnyUrl

    h = http_flow
    client = h.client.model_copy(
        update={"client_id": "origin-client", "redirect_uris": [AnyUrl(uri)]}
    )
    await OAuthClientRegistry(h.factory).register_client(client)
    h.client = client
    stored = str(client.redirect_uris[0])  # type: ignore[index]
    async with h.browser() as browser:
        _, fields = await h.shown(browser, state="<&>\"'state")
        response = await h.decide(browser, fields, decision)
        target = urlsplit(completion_target(response))
        assert target.path == urlsplit(stored).path.replace('"', "%22")
        assert parse_qs(target.query, keep_blank_values=True)["state"] == ["<&>\"'state"]
        if decision == "approve":
            async with h.factory() as db:
                row = (await db.scalars(select(OAuthAuthorizationCode))).one()
                assert row.redirect_uri == stored


async def test_completion_policy_does_not_cross_client_or_browser(http_flow: Harness) -> None:
    from pydantic import AnyUrl

    from agents_collective.auth.consent import _HEADERS

    h = http_flow
    async with h.browser() as first, h.browser() as second:
        first_locator, first_fields = await h.shown(first)
        other = h.client.model_copy(
            update={
                "client_id": "other-client",
                "redirect_uris": [AnyUrl("https://other.example/cb")],
            }
        )
        await OAuthClientRegistry(h.factory).register_client(other)
        h.client = other
        second_locator, second_fields = await h.shown(second)
        foreign = await second.get(first_locator)
        assert foreign.status_code == 400
        for browser, locator in ((first, first_locator), (second, second_locator)):
            page = await browser.get(locator)
            assert page.headers["content-security-policy"] == _HEADERS["Content-Security-Policy"]
        assert (
            urlsplit(completion_target(await h.decide(first, first_fields))).hostname
            == "client.example"
        )
        assert (
            urlsplit(completion_target(await h.decide(second, second_fields))).hostname
            == "other.example"
        )


@pytest.mark.parametrize("decision", ["approve", "deny"])
@pytest.mark.parametrize("preparation", ["target", "markup"])
async def test_completion_preparation_failure_on_pinned_post_is_atomic(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, decision: str, preparation: str
) -> None:
    from agents_collective.auth import consent
    from agents_collective.errors import Unauthorized

    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        async with h.factory() as db:
            row = (await db.scalars(select(OAuthPendingAuthorization))).one()
            before = (row.id, row.browser_nonce_hash, row.console_session_id, row.owner_user_id)
            audits = await db.scalar(select(func.count()).select_from(Audit))
        cleanup_called = False
        calls = 0
        name = "_completion_target" if preparation == "target" else "_completion_html"
        prepare = getattr(consent, name)

        def reject(*args: Any) -> str:
            nonlocal calls
            calls += 1
            # Let _pending validation succeed; fail the actual decision preparation.
            if calls == 2:
                raise Unauthorized()
            return cast(str, prepare(*args))

        async def unexpected_cleanup(*args: Any, **kwargs: Any) -> tuple[int, int]:
            nonlocal cleanup_called
            cleanup_called = True
            return (0, 0)

        with monkeypatch.context() as patch:
            patch.setattr(consent, name, reject)
            patch.setattr(h.flow, "cleanup_terminal_in_transaction", unexpected_cleanup)
            response = await h.decide(browser, fields, decision)
        assert response.status_code == 400 and "location" not in response.headers
        assert "Content-Security-Policy" in response.headers and not cleanup_called
        assert calls == 2
        assert await h.counts() == (1, 0, 0)
        async with h.factory() as db:
            row = (await db.scalars(select(OAuthPendingAuthorization))).one()
            assert (
                row.id,
                row.browser_nonce_hash,
                row.console_session_id,
                row.owner_user_id,
            ) == before
            assert await db.scalar(select(func.count()).select_from(Audit)) == audits


@pytest.mark.parametrize("boundary", ["bootstrap", "continue", "anonymous", "login-return"])
async def test_completion_preparation_failure_before_binding(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    from agents_collective.auth import consent
    from agents_collective.errors import Unauthorized

    h = http_flow
    async with h.browser() as browser:
        locator = (
            await h.intent(browser)
            if boundary in ("bootstrap", "continue")
            else await h.bound(browser)
        )
        fields = Inputs((await browser.get(locator)).text).fields if boundary == "continue" else {}
        async with h.factory() as db:
            row = (await db.scalars(select(OAuthPendingAuthorization))).one()
            before = (row.browser_nonce_hash, row.console_session_id, row.owner_user_id)

        def reject(_uri: str) -> str:
            raise Unauthorized()

        with monkeypatch.context() as patch:
            patch.setattr(consent, "_completion_html", reject)
            if boundary == "continue":
                response = await browser.post(
                    "/oauth/consent/continue",
                    data=fields,
                    headers={"Origin": h.settings.public_base_url},
                )
            elif boundary == "login-return":
                await h.start(browser, locator, "csp-failure")
                response = await browser.get("/auth/callback", params={"code": "csp-failure"})
            else:
                response = await browser.get(locator)
        if boundary == "login-return":
            assert response.status_code == 303
            assert response.headers["location"] == "/login?error=sign_in_failed"
            assert not browser.cookies.get("ac_session")
            async with h.factory() as db:
                assert not await db.scalar(select(func.count()).select_from(ConsoleSession))
                assert not await db.scalar(select(func.count()).select_from(User))
        else:
            assert response.status_code == 400
        if boundary == "bootstrap":
            assert "set-cookie" not in response.headers
        async with h.factory() as db:
            row = (await db.scalars(select(OAuthPendingAuthorization))).one()
            assert (row.browser_nonce_hash, row.console_session_id, row.owner_user_id) == before
        assert await h.counts() == (1, 0, 0)


class Inputs(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.fields: dict[str, str] = {}
        self.feed(markup)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "input" and values.get("name") and values.get("value") is not None:
            self.fields[str(values["name"])] = str(values["value"])


@dataclass
class Harness:
    app: FastAPI
    factory: async_sessionmaker[AsyncSession]
    settings: CollectiveSettings
    client: OAuthClientInformationFull
    flow: OAuthConsentFlow
    codes: dict[str, str] = field(default_factory=dict)
    exchanges: list[tuple[str, str]] = field(default_factory=list)

    def browser(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url=self.settings.public_base_url
        )

    async def intent(self, browser: httpx.AsyncClient, **changes: str) -> str:
        query = {
            "client_id": self.client.client_id,
            "response_type": "code",
            "code_challenge": _CHALLENGE,
            **changes,
        }
        response = await browser.get("/authorize", params=query)
        assert response.status_code == 302, response.text
        return response.headers["location"]

    async def bound(self, browser: httpx.AsyncClient, **changes: str) -> str:
        page = await browser.get(await self.intent(browser, **changes))
        assert page.status_code == 200, page.text
        fields = Inputs(page.text).fields
        response = await browser.post(
            "/oauth/consent/continue",
            data=fields,
            headers={"Origin": self.settings.public_base_url},
        )
        assert response.status_code == 303, response.text
        return response.headers["location"]

    async def start(self, browser: httpx.AsyncClient, locator: str, code: str) -> None:
        flow_id = parse_qs(urlsplit(locator).query)["flow"][0]
        response = await browser.get("/auth/google", params={"flow": flow_id})
        assert response.status_code == 302, response.text
        challenge = parse_qs(urlsplit(response.headers["location"]).query)["code_challenge"][0]
        self.codes[code] = challenge

    async def login(
        self, browser: httpx.AsyncClient, locator: str, code: str = "fresh-code"
    ) -> None:
        await self.start(browser, locator, code)
        response = await browser.get("/auth/callback", params={"code": code})
        assert (
            response.status_code == 303
            and response.headers["location"] == locator + "&authenticated=1"
        ), response.text
        assert browser.cookies.get("ac_session")
        assert (await browser.get("/auth/me")).status_code == 200

    async def shown(self, browser: httpx.AsyncClient, **changes: str) -> tuple[str, dict[str, str]]:
        locator = await self.bound(browser, **changes)
        if not browser.cookies.get("ac_session"):
            await self.login(browser, locator)
        page = await browser.get(locator)
        assert page.status_code == 200, page.text
        return locator, Inputs(page.text).fields

    async def decide(
        self, browser: httpx.AsyncClient, fields: dict[str, str], decision: str = "approve"
    ) -> httpx.Response:
        return await browser.post(
            "/oauth/consent",
            data={**fields, "decision": decision},
            headers={"Origin": self.settings.public_base_url},
        )

    async def counts(self) -> tuple[int, int, int]:
        async with self.factory() as db:
            return tuple(
                [
                    await db.scalar(select(func.count()).select_from(model)) or 0
                    for model in (OAuthPendingAuthorization, OAuthConsent, OAuthAuthorizationCode)
                ]
            )  # type: ignore[return-value]


@pytest_asyncio.fixture
async def http_flow(
    isolated_auth_engine: AsyncEngine, key_settings: CollectiveSettings
) -> AsyncIterator[Harness]:
    await upgrade_to_head_async(isolated_auth_engine)
    settings = key_settings.model_copy(update={"database_url": str(isolated_auth_engine.url)})
    app = create_app(settings)
    unused_engine = app.state.engine
    await app.state.supabase_auth.close()
    app.state.engine = isolated_auth_engine
    factory = async_sessionmaker(isolated_auth_engine, expire_on_commit=False)
    app.state.sessionmaker = factory
    flow = OAuthConsentFlow(factory, settings)
    app.state.oauth_consent_flow = flow
    app.include_router(consent_router)
    registry = OAuthClientRegistry(factory)
    client = OAuthClientInformationFull.model_validate(
        {
            "client_id": "synthetic-client",
            "token_endpoint_auth_method": "none",
            "application_type": "native",
            "client_name": "<script>untrusted</script>",
            "redirect_uris": ["https://client.example/cb?x=1"],
        }
    )
    await registry.register_client(client)
    harness = Harness(app, factory, settings, client, flow)

    def upstream(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            values = json.loads(request.content)
            verifier, code = values["code_verifier"], values["auth_code"]
            harness.exchanges.append((code, verifier))
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                .decode()
                .rstrip("=")
            )
            if harness.codes.get(code) != challenge:
                return httpx.Response(400, json={"message": "synthetic PKCE mismatch"})
            return httpx.Response(
                201,
                json={
                    "access_token": "synthetic-upstream-access",
                    "refresh_token": "synthetic-upstream-refresh",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "user": _upstream_user(),
                },
            )
        assert request.url.path.endswith("/user")
        assert request.headers["authorization"] == "Bearer synthetic-upstream-access"
        return httpx.Response(200, json=_upstream_user())

    app.state.supabase_auth = SupabaseAuthClient(settings, transport=httpx.MockTransport(upstream))

    class Adapter:
        async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
            return await registry.get_client(client_id)

        async def authorize(
            self, client: OAuthClientInformationFull, params: AuthorizationParams
        ) -> str:
            pending = await flow.requests.create(client, params)
            return "/oauth/consent?" + urlencode({"pending": pending.handle})

    # D-only fixture owns its authorize adapter; full composition has a separate fixture.
    app.router.routes[:] = [
        r for r in app.router.routes if getattr(r, "path", None) != "/authorize"
    ]
    handler = AuthorizationHandler(cast(Any, Adapter()))

    @app.api_route("/authorize", methods=["GET", "POST"])
    async def authorize(request: Request) -> Any:
        try:
            await validate_raw_authorization_request(request)
            response = await handler.handle(request)
            # No SDK-generated error body/description/attacker Location is forwarded.
            # Only the complete adapter's internal bootstrap redirect is a success.
            location = response.headers.get("location", "")
            if response.status_code == 302 and location.startswith("/oauth/consent?pending="):
                return response
        except Exception:  # noqa: S110 (do not log input-bearing SDK errors)
            pass
        return JSONResponse(
            {
                "error": "invalid_request",
                "error_description": "Invalid OAuth authorization request.",
            },
            status_code=400,
        )

    try:
        yield harness
    finally:
        await app.state.supabase_auth.close()
        await unused_engine.dispose()


async def test_actual_cookie_login_native_consent_and_immutable_code(http_flow: Harness) -> None:
    h = http_flow
    async with h.browser() as browser:
        locator, fields = await h.shown(browser, state="雪")
        assert await h.counts() == (1, 0, 0)
        page = await browser.get(locator)
        assert "&lt;script&gt;" in page.text and "<script>" not in page.text
        assert "untrusted" in page.text and "Scope: collective" in page.text
        assert page.headers["referrer-policy"] == "same-origin"
        assert (await browser.head(locator)).status_code in (200, 405)
        response = await h.decide(browser, fields)
        assert response.status_code == 200 and response.headers["referrer-policy"] == "no-referrer"
        query = parse_qs(urlsplit(completion_target(response)).query)
        assert query["state"] == ["雪"] and query["x"] == ["1"] and len(query["code"][0]) == 43
        assert await h.counts() == (0, 1, 1)
        local_id = (await browser.get("/auth/me")).json()["user"]["id"]
        async with h.factory() as db:
            code = (await db.scalars(select(OAuthAuthorizationCode))).one()
            consent = (await db.scalars(select(OAuthConsent))).one()
            assert code.code_hash != query["code"][0] and len(code.code_hash) == 64
            assert code.expires_at - code.created_at == timedelta(seconds=60)
            assert code.code_challenge == _CHALLENGE and code.owner_user_id == local_id
            assert local_id != _upstream_user()["id"]
            assert (
                consent.lifecycle == "issued"
                and consent.console_session_id == code.console_session_id
            )
            audit = (
                await db.scalars(select(Audit).where(Audit.action == "oauth.consent_approved"))
            ).one()
            assert audit.detail == {"scope": "collective", "resource_category": "mcp"}
        assert (await h.decide(browser, fields)).status_code == 400
        assert h.exchanges


@pytest.mark.parametrize("state", [None, "", "雪 & state"])
async def test_deny_is_explicit_atomic_and_preserves_empty_state(
    http_flow: Harness, state: str | None
) -> None:
    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser, **({} if state is None else {"state": state}))
        response = await h.decide(browser, fields, "deny")
        assert response.status_code == 200
        query = parse_qs(urlsplit(completion_target(response)).query, keep_blank_values=True)
        assert query["error"] == ["access_denied"] and query["x"] == ["1"]
        assert query.get("state") == (None if state is None else [state])
        assert await h.counts() == (0, 0, 0)
        assert (await h.decide(browser, fields)).status_code == 400


@pytest.mark.parametrize("decision", ["approve", "deny"])
@pytest.mark.parametrize(
    "fault", ["origin", "csrf", "duplicate", "extra", "missing", "wrong-decision", "json"]
)
async def test_decisions_reject_wrong_or_ambiguous_browser_proof(
    http_flow: Harness, decision: str, fault: str
) -> None:
    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        form = {**fields, "decision": decision}
        headers = {
            "Origin": h.settings.public_base_url,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if fault == "origin":
            headers["Origin"] = "https://foreign.example"
        if fault == "csrf":
            form["csrf_token"] = "forged"
        if fault == "extra":
            form["client_id"] = "forged"
        if fault == "missing":
            form.pop("csrf_token")
        if fault == "wrong-decision":
            form["decision"] = "yes"
        raw = urlencode(form)
        if fault == "duplicate":
            raw += "&decision=" + decision
        if fault == "json":
            headers["Content-Type"] = "application/json"
        response = await browser.post("/oauth/consent", content=raw, headers=headers)
        assert response.status_code == 400 and "location" not in response.headers
        assert await h.counts() == (1, 0, 0)


async def test_nonce_stable_multitab_and_stolen_flow_has_no_authority(http_flow: Harness) -> None:
    h = http_flow
    async with h.browser() as browser, h.browser() as foreign:
        first = await h.bound(browser)
        nonce = browser.cookies["ac_oauth_browser"]
        stamp = browser.cookies["ac_oauth_browser_stamp"]
        second = await h.bound(browser)
        assert (
            first != second
            and nonce == browser.cookies["ac_oauth_browser"]
            and stamp == browser.cookies["ac_oauth_browser_stamp"]
        )
        assert (await foreign.get(first)).status_code == 400
        await h.login(browser, first)
        for locator in (first, second):
            page = await browser.get(locator)
            assert page.status_code == 200 and not page.headers.get("set-cookie")
        assert await h.counts() == (2, 0, 0)


@pytest.mark.parametrize("order", ["old-first", "new-first", "deny-old", "deny-new"])
async def test_overlapping_logins_use_pkce_and_fresh_recovery(
    http_flow: Harness, order: str
) -> None:
    h = http_flow
    async with h.browser() as browser:
        first = await h.bound(browser)
        second = await h.bound(browser)
        await h.start(browser, first, "old")
        await h.start(browser, second, "new")
        if order == "new-first":
            assert (await browser.get("/auth/callback?code=new")).headers[
                "location"
            ] == second + "&authenticated=1"
            assert (
                "sign_in_failed"
                in (await browser.get("/auth/callback?code=old")).headers["location"]
            )
        elif order == "old-first":
            assert (
                "sign_in_failed"
                in (await browser.get("/auth/callback?code=old")).headers["location"]
            )
            assert (
                "sign_in_failed"
                in (await browser.get("/auth/callback?code=new")).headers["location"]
            )
        else:
            assert (
                "sign_in_failed"
                in (await browser.get("/auth/callback?error=access_denied")).headers["location"]
            )
            code = "new" if order == "deny-old" else "old"
            assert (
                "sign_in_failed"
                in (await browser.get("/auth/callback", params={"code": code})).headers["location"]
            )
        await h.login(browser, first, "recovery")
        assert (await browser.get(first)).status_code == 200
        assert (await browser.get(second)).status_code == 200
        assert await h.counts() == (2, 0, 0)


@pytest.mark.parametrize("other", ["approve", "deny"])
async def test_competing_decisions_have_one_committed_result(
    http_flow: Harness, other: str
) -> None:
    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        responses = await asyncio.gather(
            h.decide(browser, fields), h.decide(browser, fields, other)
        )
        assert sorted(r.status_code for r in responses) == [200, 400]
        pending, consents, codes = await h.counts()
        assert pending == 0 and consents == codes and consents in (0, 1)


@pytest.mark.parametrize(
    "change", ["logout", "rotate", "expiry", "disable", "allowlist", "delete-client"]
)
async def test_display_pin_is_reverified_on_post(http_flow: Harness, change: str) -> None:
    h = http_flow
    async with h.browser() as browser:
        locator, fields = await h.shown(browser)
        if change == "logout":
            assert (
                await browser.post(
                    "/logout",
                    data={"csrf_token": fields["csrf_token"]},
                    headers={"Origin": h.settings.public_base_url},
                )
            ).status_code == 204
        elif change == "rotate":
            await h.login(browser, locator, "rotated")
        else:
            async with h.factory.begin() as db:
                await _lock_admission(db)
                if change == "expiry":
                    await db.execute(
                        update(ConsoleSession).values(expires_at=utcnow() - timedelta(seconds=1))
                    )
                if change == "disable":
                    await db.execute(update(User).values(disabled_at=utcnow()))
                if change == "delete-client":
                    await db.execute(delete(OAuthClient))
            if change == "allowlist":
                h.settings.allowed_principals = ["not/this-owner"]
        response = await h.decide(browser, fields)
        assert response.status_code == 400 and "location" not in response.headers
        assert (await h.counts())[1:] == (0, 0)


@pytest.mark.parametrize(
    "raw",
    [
        "client_id=synthetic-client&client_id=synthetic-client",
        "resource=one&resource=two",
        "resource=two&resource=one",
        "state=%FF",
        "state=%",
        "state=%00",
        "state=%0A",
        "redirect_uri=https%3A%2F%2Fclient.example%2Fa%2F..%2Fcb",
        "redirect_uri=https%3A%2F%2Fclient.example%5Ccb",
        "redirect_uri=https%3A%2F%2Fuser%40client.example%2Fcb",
        "redirect_uri=https%3A%2F%2Fclient.example%2Fcb%23fragment",
        "redirect_uri=https%3A%2F%2Fclient.example%2Fcb%3Fcode%3Dexisting",
        "redirect_uri=https%3A%2F%2Fclient.example%2Fcb%3Fx%3D%25FF",
        "redirect_uri=https%3A%2F%2Fclient.example%2Fcb%3Fx%3D%25",
        "redirect_uri=https%3A%2F%2Fclient.example%2Fcb%3Fx%3D%2500",
        "code_challenge_method=plain",
        "next=https%3A%2F%2Fforeign.example",
    ],
)
async def test_raw_guard_precedes_lossy_sdk_parsing(http_flow: Harness, raw: str) -> None:
    h = http_flow
    query = "response_type=code&code_challenge=" + _CHALLENGE + "&" + raw
    if "client_id=" not in raw:
        query += "&client_id=synthetic-client"
    async with h.browser() as browser:
        for method in ("GET", "POST"):
            response = (
                await browser.get("/authorize?" + query)
                if method == "GET"
                else await browser.post(
                    "/authorize",
                    content=query,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            )
            assert response.status_code == 400 and "location" not in response.headers
            assert response.json() == {
                "error": "invalid_request",
                "error_description": "Invalid OAuth authorization request.",
            }
        assert await h.counts() == (0, 0, 0)


async def test_native_authorization_post_and_sdk_errors_are_sanitized(http_flow: Harness) -> None:
    h = http_flow
    async with h.browser() as browser:
        form = {
            "client_id": h.client.client_id,
            "response_type": "code",
            "code_challenge": _CHALLENGE,
        }
        success = await browser.post("/authorize", data=form)
        assert success.status_code == 302 and success.headers["location"].startswith(
            "/oauth/consent?pending="
        )
        for change in (
            {"client_id": "opaque-unknown-canary"},
            {"scope": "opaque-bad-scope"},
            {"redirect_uri": "https://foreign.example/opaque-canary"},
            {"code_challenge": "opaque-invalid-challenge"},
        ):
            response = await browser.post("/authorize", data={**form, **change})
            assert (
                response.status_code == 400
                and "opaque" not in response.text
                and "location" not in response.headers
            )
        assert await h.counts() == (1, 0, 0)


@pytest.mark.parametrize(
    "headers",
    [
        [(b"cookie", b"ac_oauth_browser=" + b"A" * 43 + b"; ac_oauth_browser=" + b"A" * 43)],
        [
            (b"cookie", b"ac_oauth_browser=" + b"A" * 43),
            (b"cookie", b"ac_oauth_browser=" + b"A" * 43),
        ],
        [(b"cookie", b"ac_oauth_browser=" + b"A" * 43 + b"; __Host-ac_oauth_browser=" + b"A" * 43)],
        [(b"cookie", b"ac_oauth_browser=")],
        [(b"cookie", b'ac_oauth_browser="' + b"A" * 43 + b'"')],
        [(b"cookie", b"ac_oauth_browser=" + b"A" * 44)],
        [(b"cookie", b"ac_oauth_browser=" + b"\xff" * 43)],
        [(b"cookie", b"ac_session=" + b"x" * 257)],
        [(b"cookie", b"ac_login_pending=bad")],
        [(b"cookie", b"broken")],
        [(b"cookie", b"x=y\x00")],
        [(b"cookie", b"x=y")] * 5,
        [(b"cookie", b";".join(b"k" + str(i).encode() + b"=v" for i in range(33)))],
        [(b"cookie", b"x=" + b"y" * 8191)],
        [(b"origin", b"http://127.0.0.1:8000"), (b"origin", b"https://foreign.example")],
        [(b"origin", b"https://foreign.example"), (b"origin", b"http://127.0.0.1:8000")],
        [(b"origin", b"http://127.0.0.1:8000")] * 2,
        [(b"origin", b"x" * 257)],
        [(b"origin", b"\xff")],
    ],
)
async def test_raw_cookie_origin_bounds_before_dictionary(
    http_flow: Harness, headers: list[tuple[bytes, bytes]]
) -> None:
    h = http_flow
    async with h.browser() as browser:
        url = await h.intent(browser)
        page = await browser.get(url, headers=headers)
        assert (
            page.status_code == 400
            and "location" not in page.headers
            and "set-cookie" not in page.headers
        )
        assert await h.counts() == (1, 0, 0)


@pytest.mark.parametrize(
    "fault", ["missing", "partial", "badstamp", "future", "expired", "badnonce", "padding"]
)
async def test_bound_nonce_never_repaired_or_revived(http_flow: Harness, fault: str) -> None:
    h = http_flow
    async with h.browser() as browser:
        locator = await h.bound(browser)
        cookies = dict(browser.cookies)
        nonce = cookies["ac_oauth_browser"]
        if fault == "missing":
            cookies = {}
        if fault == "partial":
            cookies.pop("ac_oauth_browser_stamp")
        if fault == "badstamp":
            cookies["ac_oauth_browser_stamp"] = "1." + "A" * 43
        if fault in ("future", "expired"):
            issued = str(int(utcnow().timestamp()) + (60 if fault == "future" else -300))
            cookies["ac_oauth_browser_stamp"] = (
                issued + "." + h.flow._mac("collective:browser-stamp:v1", issued + ":" + nonce)
            )
        if fault == "badnonce":
            cookies["ac_oauth_browser"] = "A" * 43
        if fault == "padding":
            cookies["ac_oauth_browser"] += "="
        browser.cookies.clear()
        response = await browser.get(
            locator,
            headers={"Cookie": "; ".join(k + "=" + v for k, v in cookies.items())}
            if cookies
            else {},
        )
        assert response.status_code == 400 and "set-cookie" not in response.headers
        assert await h.counts() == (1, 0, 0)


async def test_bootstrap_conflicting_cookie_cannot_rebind(http_flow: Harness) -> None:
    h = http_flow
    async with h.browser() as a, h.browser() as b:
        url = await h.intent(a)
        first = await a.get(url)
        second = await b.get(url)
        assert a.cookies["ac_oauth_browser"] != b.cookies["ac_oauth_browser"]
        origin = {"Origin": h.settings.public_base_url}
        assert (
            await a.post("/oauth/consent/continue", data=Inputs(first.text).fields, headers=origin)
        ).status_code == 303
        assert (
            await b.post("/oauth/consent/continue", data=Inputs(second.text).fields, headers=origin)
        ).status_code == 400
        assert (await b.get(url)).status_code == 400
        assert await h.counts() == (1, 0, 0)


async def test_expired_continuation_refuses_before_upstream_exchange(http_flow: Harness) -> None:
    h = http_flow
    async with h.browser() as browser:
        locator = await h.bound(browser)
        await h.start(browser, locator, "expired")
        async with h.factory.begin() as db:
            await _lock_admission(db)
            await db.execute(
                update(OAuthPendingAuthorization).values(
                    created_at=utcnow() - timedelta(seconds=301),
                    expires_at=utcnow() - timedelta(seconds=1),
                )
            )
        response = await browser.get("/auth/callback?code=expired")
        assert "sign_in_failed" in response.headers["location"] and not browser.cookies.get(
            "ac_session"
        )
        assert h.exchanges == [] and (await h.counts())[1:] == (0, 0)


@pytest.mark.parametrize(
    "target,expiry_kind",
    [
        ("continue", "pending"),
        ("continue", "nonce"),
        ("approve", "pending"),
        ("approve", "nonce"),
        ("approve", "session"),
        ("login", "pending"),
        ("login", "nonce"),
    ],
)
async def test_expiry_after_admission_wait_is_rechecked(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, target: str, expiry_kind: str
) -> None:
    from agents_collective.auth import consent, sessions

    h = http_flow
    async with h.browser() as browser:
        if target == "continue":
            bootstrap = await browser.get(await h.intent(browser))
            fields = Inputs(bootstrap.text).fields
            locator = ""
        else:
            locator, fields = await h.shown(browser)
        async with h.factory.begin() as db:
            pending = (await db.scalars(select(OAuthPendingAuthorization))).one()
            if expiry_kind == "pending":
                deadline = utcnow() + timedelta(seconds=10)
                pending.expires_at = deadline
            elif expiry_kind == "nonce":
                deadline = h.flow.nonce_expires_at(
                    h.flow.security_inputs(
                        Request(
                            {
                                "type": "http",
                                "headers": [
                                    (
                                        b"cookie",
                                        "; ".join(
                                            k + "=" + v for k, v in dict(browser.cookies).items()
                                        ).encode(),
                                    )
                                ],
                            }
                        )
                    )
                )
            else:
                deadline = utcnow() + timedelta(seconds=10)
                await db.execute(update(ConsoleSession).values(expires_at=deadline))
        clock = [deadline - timedelta(microseconds=1)]
        monkeypatch.setattr(consent, "utcnow", lambda: clock[0])
        monkeypatch.setattr(sessions, "utcnow", lambda: clock[0])
        waiting = asyncio.Event()
        original = sessions._lock_admission

        async def observed(db: AsyncSession) -> None:
            waiting.set()
            await original(db)

        monkeypatch.setattr(consent, "_lock_admission", observed)
        monkeypatch.setattr(sessions, "_lock_admission", observed)

        async def send() -> httpx.Response:
            if target == "continue":
                return await browser.post(
                    "/oauth/consent/continue",
                    data=fields,
                    headers={"Origin": h.settings.public_base_url},
                )
            if target == "login":
                return await browser.get(
                    "/auth/google", params={"flow": parse_qs(urlsplit(locator).query)["flow"][0]}
                )
            return await h.decide(browser, fields)

        async with h.factory.begin() as blocker:
            await original(blocker)
            task = asyncio.create_task(send())
            await asyncio.wait_for(waiting.wait(), 5)
            clock[0] = deadline
        response = await asyncio.wait_for(task, 10)
        assert response.status_code in (400, 401)
        assert (await h.counts())[1:] == (0, 0)


@pytest.mark.parametrize(
    "fault", ["entry", "query", "flush", "commit", "rollback", "close", "singleton"]
)
async def test_approval_storage_failure_never_delivers_code(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from sqlalchemy import event
    from sqlalchemy.exc import SQLAlchemyError

    from agents_collective.models import AuthAdmission

    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        if fault == "singleton":
            async with h.factory.begin() as db:
                await db.execute(delete(AuthAdmission))

        def fail_sync(*args: Any, **kwargs: Any) -> None:
            raise SQLAlchemyError("opaque-db-fault-canary")

        async def fail(*args: Any, **kwargs: Any) -> Any:
            fail_sync()

        with monkeypatch.context() as patch:
            engine = h.app.state.engine
            if fault in ("commit", "rollback"):
                event.listen(engine.sync_engine, fault, fail_sync)
                if fault == "rollback":
                    patch.setattr(AsyncSession, "flush", fail)
            elif fault == "close":
                original = AsyncSession.close

                async def close_then_fail(db: AsyncSession) -> None:
                    await original(db)
                    fail_sync()

                patch.setattr(AsyncSession, "close", close_then_fail)
            elif fault != "singleton":
                patch.setattr(
                    AsyncSession,
                    {"entry": "__aenter__", "query": "scalar", "flush": "flush"}[fault],
                    fail,
                )
            try:
                response = await h.decide(browser, fields)
                assert response.status_code == 503 and "location" not in response.headers
                assert "opaque-db-fault-canary" not in response.text
            finally:
                if fault in ("commit", "rollback"):
                    event.remove(engine.sync_engine, fault, fail_sync)
        pending, consents, codes = await h.counts()
        if fault != "close":
            assert (pending, consents, codes) == (1, 0, 0)
        else:
            assert (pending, consents, codes) == (
                0,
                1,
                1,
            )  # Lost response: orphan expires; no recovery.


async def test_code_hash_collision_rolls_back_pending_and_consent(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = http_flow
    async with h.browser() as browser:
        _, first = await h.shown(browser)
        success = await h.decide(browser, first)
        code = parse_qs(urlsplit(completion_target(success)).query)["code"][0]
        _, second = await h.shown(browser)
        with monkeypatch.context() as patch:
            patch.setattr(
                "agents_collective.auth.consent.secrets.token_urlsafe", lambda _size: code
            )
            response = await h.decide(browser, second)
            assert response.status_code == 503 and "location" not in response.headers
        assert await h.counts() == (1, 1, 1)


@pytest.mark.parametrize("table", ["consents", "codes"])
async def test_retained_target_cap_never_evicts_grace_or_active_grants(
    http_flow: Harness, table: str
) -> None:
    from uuid import uuid4

    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        assert completion_target(await h.decide(browser, fields))
        async with h.factory.begin() as db:
            grant = (await db.scalars(select(OAuthConsent))).one()
            original = (await db.scalars(select(OAuthAuthorizationCode))).one()
            common = {
                column.name: getattr(grant, column.name) for column in OAuthConsent.__table__.c
            }
            if table == "consents":
                await db.execute(delete(OAuthAuthorizationCode))
                await db.execute(
                    update(OAuthConsent).values(lifecycle="active", activated_at=utcnow())
                )
                for _ in range(19):
                    db.add(
                        OAuthConsent(
                            **{
                                **common,
                                "id": str(uuid4()),
                                "lifecycle": "active",
                                "activated_at": utcnow(),
                            }
                        )
                    )
            else:
                row = {
                    column.name: getattr(original, column.name)
                    for column in OAuthAuthorizationCode.__table__.c
                }
                for _ in range(19):
                    db.add(
                        OAuthAuthorizationCode(
                            **{**row, "id": str(uuid4()), "code_hash": uuid4().hex + uuid4().hex}
                        )
                    )
        _, fresh = await h.shown(browser)
        assert (await h.decide(browser, fresh)).status_code == 400
        assert await h.counts() == ((1, 20, 0) if table == "consents" else (1, 1, 20))


async def test_mounted_production_rejects_forged_continuation(http_flow: Harness) -> None:
    h = http_flow
    app = create_app(h.settings)
    app.state.sessionmaker = h.factory
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=h.settings.public_base_url
        ) as browser:
            for path, status in (
                ("/authorize", 400),
                ("/oauth/consent", 400),
                ("/token", 405),
                ("/.well-known/oauth-authorization-server", 200),
            ):
                assert (await browser.get(path)).status_code == status
            assert (await browser.get("/auth/google?flow=forged")).status_code == 401
            assert (
                "sign_in_failed"
                in (await browser.get("/auth/callback?flow=forged&code=forged")).headers["location"]
            )
    finally:
        await app.state.supabase_auth.close()
        await app.state.engine.dispose()


async def test_prod_bootstrap_cookie_flags_and_exact_raw_bounds(http_flow: Harness) -> None:
    h = http_flow
    async with h.browser() as browser:
        url = await h.intent(browser)
        ordinary = "x=" + "y" * 8190
        assert (await browser.get(url, headers={"Cookie": ordinary})).status_code == 200
        browser.cookies.clear()
        pairs = ";".join("k" + str(i) + "=v" for i in range(32))
        assert (await browser.get(url, headers={"Cookie": pairs})).status_code == 200
        browser.cookies.clear()
        h.settings.env = "prod"
        page = await browser.get(url)
        assert page.status_code == 200
        cookies = page.headers.get_list("set-cookie")
        assert len(cookies) == 2
        for cookie in cookies:
            assert cookie.startswith("__Host-ac_oauth_browser") and "Secure" in cookie
            assert "Max-Age=300" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
            assert "Path=/" in cookie and "Domain=" not in cookie


@pytest.mark.parametrize(
    "fault", ["ciphertext", "key", "provider-denial", "next", "duplicate-flow", "unknown-flow"]
)
async def test_login_continuation_never_bypasses_original_upstream_boundary(
    http_flow: Harness, fault: str
) -> None:
    from cryptography.fernet import Fernet

    h = http_flow
    async with h.browser() as browser:
        locator = await h.bound(browser)
        flow_id = parse_qs(urlsplit(locator).query)["flow"][0]
        if fault in ("next", "duplicate-flow", "unknown-flow"):
            query = (
                "flow=" + flow_id + "&next=https://foreign.example"
                if fault == "next"
                else "flow=" + flow_id + "&flow=" + flow_id
                if fault == "duplicate-flow"
                else "flow=00000000-0000-0000-0000-000000000000"
            )
            response = await browser.get("/auth/google?" + query)
            assert response.status_code == 401 and not browser.cookies.get("ac_login_pending")
        else:
            await h.start(browser, locator, "fault")
            if fault == "ciphertext":
                async with h.factory.begin() as db:
                    await db.execute(
                        update(LoginPending).values(verifier_enc="invalid-encrypted-verifier")
                    )
            if fault == "key":
                h.settings.secret_enc_key = [Fernet.generate_key().decode()]
            response = await browser.get(
                "/auth/callback",
                params={"error": "access_denied"}
                if fault == "provider-denial"
                else {"code": "fault"},
            )
            assert "sign_in_failed" in response.headers["location"]
            assert not browser.cookies.get("ac_login_pending") and not browser.cookies.get(
                "ac_session"
            )
        assert h.exchanges == [] and (await h.counts())[1:] == (0, 0)


@pytest.mark.parametrize("table", ["consents", "codes"])
async def test_retained_global_cap_refuses_without_target_saturation(
    http_flow: Harness, table: str
) -> None:
    from uuid import uuid4

    from agents_collective.auth.oauth_clients import client_to_row

    h = http_flow
    async with h.browser() as browser:
        _, fields = await h.shown(browser)
        assert completion_target(await h.decide(browser, fields))
        async with h.factory.begin() as db:
            grant = (await db.scalars(select(OAuthConsent))).one()
            code = (await db.scalars(select(OAuthAuthorizationCode))).one()
            common = {c.name: getattr(grant, c.name) for c in OAuthConsent.__table__.c}
            foreign = client_to_row(h.client.model_copy(update={"client_id": "foreign-cap-client"}))
            foreign.created_at = utcnow()
            db.add(foreign)
            await db.flush()
            db.add(
                OAuthClientActivity(
                    client_id=foreign.client_id,
                    created_at=foreign.created_at,
                    idle_expires_at=foreign.created_at + timedelta(days=30),
                )
            )
            await db.flush()
            if table == "consents":
                await db.execute(delete(OAuthAuthorizationCode))
                for _ in range(999):
                    db.add(
                        OAuthConsent(
                            **{
                                **common,
                                "id": str(uuid4()),
                                "client_id": "foreign-cap-client",
                                "lifecycle": "active",
                                "activated_at": utcnow(),
                            }
                        )
                    )
            else:
                foreign_id = str(uuid4())
                db.add(
                    OAuthConsent(**{**common, "id": foreign_id, "client_id": "foreign-cap-client"})
                )
                await db.flush()
                copied = {c.name: getattr(code, c.name) for c in OAuthAuthorizationCode.__table__.c}
                for _ in range(999):
                    db.add(
                        OAuthAuthorizationCode(
                            **{
                                **copied,
                                "id": str(uuid4()),
                                "consent_id": foreign_id,
                                "client_id": "foreign-cap-client",
                                "code_hash": uuid4().hex + uuid4().hex,
                            }
                        )
                    )
        _, fresh = await h.shown(browser)
        assert (await h.decide(browser, fresh)).status_code == 400
        assert await h.counts() == ((1, 1000, 0) if table == "consents" else (1, 2, 1000))


@pytest.mark.parametrize(
    "uri",
    [
        "https://client.example/cb?x=%FF",
        "https://client.example/cb?x=%",
        "https://client.example/cb?x=%00",
    ],
)
async def test_guard_rejects_inner_uri_encoding_before_sdk(uri: str) -> None:
    query = urlencode(
        {
            "client_id": "synthetic-client",
            "response_type": "code",
            "code_challenge": _CHALLENGE,
            "redirect_uri": uri,
        }
    ).encode()
    request = Request({"type": "http", "method": "GET", "headers": [], "query_string": query})
    with pytest.raises(AuthorizeError):
        await validate_raw_authorization_request(request)
