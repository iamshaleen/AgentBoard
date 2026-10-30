"""Real SDK TokenHandler/RevocationHandler with durable D consent and PKCE."""

# ruff: noqa: PLR2004, S106, F811
from __future__ import annotations

from datetime import timedelta
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend, RequireAuthMiddleware
from sqlalchemy import func, select, update
from starlette.applications import Starlette
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, request_response

from agents_collective.auth import oauth_tokens
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.oauth_token_http import (
    create_local_token_routes,
    validate_raw_bearer_request,
)
from agents_collective.auth.oauth_token_provider import LocalOAuthTokenVerifier
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.models import (
    OAuthAuthorizationCode,
    OAuthConsent,
    OAuthTokenFamily,
    OAuthTokenPair,
)
from tests_collective.test_oauth_authorization_codes import issued
from tests_collective.test_oauth_consent import (  # noqa: F401
    _VERIFIER,
    Harness,
    completion_target,
    http_flow,
)


def client(h: Harness) -> httpx.AsyncClient:
    store = OAuthTokenStore(h.factory, h.settings)

    async def protected(request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    protected_app = RequireAuthMiddleware(
        request_response(protected), required_scopes=["collective"]
    )
    authed_app = AuthenticationMiddleware(
        protected_app, backend=BearerAuthBackend(LocalOAuthTokenVerifier(store))
    )

    class Guard:
        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if not validate_raw_bearer_request(Request(scope, receive)):
                await JSONResponse({"error": "invalid_token"}, status_code=401)(
                    scope, receive, send
                )
            else:
                await authed_app(scope, receive, send)

    app = Starlette(
        routes=[*create_local_token_routes(h.factory, h.settings), Route("/protected", Guard())]
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=h.settings.public_base_url
    )


async def mint(h: Harness, browser: httpx.AsyncClient) -> dict[str, Any]:
    values = await issued(h)
    response = await browser.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": values["code"],
            "client_id": h.client.client_id,
            "code_verifier": _VERIFIER,
            "resource": h.settings.public_base_url + "/mcp",
        },
    )
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json())


async def refresh(
    h: Harness, browser: httpx.AsyncClient, token: str, **changes: str
) -> httpx.Response:
    return await browser.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": token,
            "client_id": h.client.client_id,
            "resource": h.settings.public_base_url + "/mcp",
            **changes,
        },
    )


@pytest.mark.parametrize(
    "explicit,exchange,ok",
    [(False, False, True), (False, True, True), (True, False, False), (True, True, True)],
)
async def test_real_sdk_redirect_contract(
    http_flow: Harness, explicit: bool, exchange: bool, ok: bool
) -> None:
    h = http_flow
    assert h.client.redirect_uris is not None
    redirect = str(h.client.redirect_uris[0])
    async with h.browser() as b:
        _, fields = await h.shown(b, **({"redirect_uri": redirect} if explicit else {}))
        response = await h.decide(b, fields)
    code = parse_qs(urlsplit(completion_target(response)).query)["code"][0]
    async with client(h) as b:
        response = await b.post(
            "/token",
            data={
                "client_id": h.client.client_id,
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": _VERIFIER,
                "resource": h.settings.public_base_url + "/mcp",
                **({"redirect_uri": redirect} if exchange else {}),
            },
        )
    assert (response.status_code == 200) is ok, response.text
    async with h.factory() as db:
        row = (await db.scalars(select(OAuthAuthorizationCode))).one()
        assert row.redirect_uri_provided_explicitly is explicit
        assert (row.consumed_at is not None) is ok
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == (
            "active" if ok else "issued"
        )
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == int(ok)


@pytest.mark.parametrize("hint", [None, "access_token", "refresh_token"])
@pytest.mark.parametrize("kind", ["access_token", "refresh_token"])
async def test_real_sdk_revoke_kills_whole_family(
    http_flow: Harness, hint: str | None, kind: str
) -> None:
    h = http_flow
    async with client(h) as b:
        first = await mint(h, b)
        second_response = await refresh(h, b, first["refresh_token"])
        assert second_response.status_code == 200, second_response.text
        second = second_response.json()
        assert (
            await b.get("/protected", headers={"Authorization": "Bearer " + second["access_token"]})
        ).status_code == 200
        response = await b.post(
            "/revoke",
            data={
                "client_id": h.client.client_id,
                "token": first[kind],
                **({"token_type_hint": hint} if hint else {}),
            },
        )
        assert response.status_code == 200
        assert (
            await b.get("/protected", headers={"Authorization": "Bearer " + second["access_token"]})
        ).status_code == 401
        assert (await refresh(h, b, second["refresh_token"])).status_code == 400
        assert (
            await b.post("/revoke", data={"client_id": h.client.client_id, "token": first[kind]})
        ).status_code == 200
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "revoked"
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None
        assert all(
            x is not None for x in (await db.scalars(select(OAuthTokenPair.revoked_at))).all()
        )


@pytest.mark.parametrize(
    "case", ["grace", "wrong-client", "outside", "successor-reused", "cipher", "key"]
)
async def test_real_sdk_refresh_matrix(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    h = http_flow
    registry = OAuthClientRegistry(h.factory)
    other = h.client.model_copy(update={"client_id": "other-client"})
    await registry.register_client(other)
    async with client(h) as b:
        first = await mint(h, b)
        response = await refresh(h, b, first["refresh_token"])
        assert response.status_code == 200, response.text
        second = response.json()
        if case == "outside":
            async with h.factory() as db:
                rotated = (
                    await db.scalars(
                        select(OAuthTokenPair.rotated_at).where(
                            OAuthTokenPair.rotated_at.is_not(None)
                        )
                    )
                ).one()
            assert rotated is not None
            monkeypatch.setattr(oauth_tokens, "utcnow", lambda: rotated + timedelta(seconds=30))
        elif case == "successor-reused":
            assert (await refresh(h, b, second["refresh_token"])).status_code == 200
        elif case == "cipher":
            async with h.factory.begin() as db:
                await db.execute(
                    update(OAuthTokenPair)
                    .where(OAuthTokenPair.rotated_at.is_not(None))
                    .values(successor_enc="corrupt")
                )
        elif case == "key":

            def fail(*args: Any) -> Any:
                raise ValueError("opaque-key-canary")

            monkeypatch.setattr(oauth_tokens, "_fernet", fail)
        response = await refresh(
            h,
            b,
            first["refresh_token"],
            **({"client_id": other.client_id} if case == "wrong-client" else {}),
        )
        assert response.status_code == (200 if case == "grace" else 400), response.text
        if case == "grace":
            assert response.json()["access_token"] == second["access_token"]
            assert response.json()["refresh_token"] == second["refresh_token"]
        async with h.factory() as db:
            family = (await db.scalars(select(OAuthTokenFamily))).one()
            assert (family.revoked_at is not None) is (
                case in {"wrong-client", "outside", "successor-reused"}
            )
            assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == (
                3 if case == "successor-reused" else 2
            )


@pytest.mark.parametrize(
    "change",
    [
        {"resource": "https://invalid.example/mcp"},
        {"scope": "collective extra"},
        {"client_secret": "canary"},
        {"code_verifier": "short"},
        {"redirect_uri": "https://client.example/cb?x=%31"},
    ],
)
async def test_raw_or_literal_rejections_leave_code_redeemable(
    http_flow: Harness, change: dict[str, str]
) -> None:
    h = http_flow
    args = await issued(h)
    async with client(h) as b:
        response = await b.post(
            "/token",
            data={
                "client_id": h.client.client_id,
                "code": args["code"],
                "code_verifier": _VERIFIER,
                "grant_type": "authorization_code",
                "resource": h.settings.public_base_url + "/mcp",
                **change,
            },
        )
    assert response.status_code == 400
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is None
        assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "issued"
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 0


@pytest.mark.parametrize("route", ["/token", "/revoke"])
@pytest.mark.parametrize(
    "case",
    [
        "query",
        "authorization",
        "duplicate-type",
        "duplicate-field",
        "malformed-percent",
        "utf8",
        "multipart",
        "too-large",
        "unknown",
        "empty",
    ],
)
async def test_raw_asgi_guards_before_sdk_callbacks(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch, route: str, case: str
) -> None:
    from urllib.parse import urlencode

    from agents_collective.auth.oauth_token_provider import LocalOAuthTokenProvider

    h = http_flow
    entered = []

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        entered.append(True)
        raise AssertionError("SDK callback entered")

    for name in (
        "get_client",
        "load_access_token",
        "load_refresh_token",
        "load_authorization_code",
    ):
        monkeypatch.setattr(LocalOAuthTokenProvider, name, forbidden)
    values = (
        {"client_id": h.client.client_id, "token": "opaque-canary"}
        if route == "/revoke"
        else {
            "client_id": h.client.client_id,
            "grant_type": "refresh_token",
            "refresh_token": "opaque-canary",
            "resource": h.settings.public_base_url + "/mcp",
        }
    )
    body = urlencode(values).encode()
    headers = [("content-type", "application/x-www-form-urlencoded")]
    if case == "query":
        route += "?canary=opaque-query"
    elif case == "authorization":
        headers += [("Authorization", "Bearer opaque-header"), ("Authorization", "Bearer second")]
    elif case == "duplicate-type":
        headers += [("content-type", "application/x-www-form-urlencoded")]
    elif case == "duplicate-field":
        body += b"&%63lient_id=second"
    elif case == "malformed-percent":
        body += b"&extra=%zz"
    elif case == "utf8":
        body += b"&extra=%ff"
    elif case == "multipart":
        headers = [("content-type", "multipart/form-data")]
    elif case == "too-large":
        body += b"&extra=" + b"x" * 8192
    elif case == "unknown":
        body += b"&extra=opaque-extra"
    elif case == "empty":
        body = b""
    async with client(h) as b:
        response = await b.post(route, content=body, headers=headers)
    assert response.status_code == 400
    assert entered == []
    assert "opaque" not in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
async def test_unsupported_method_sanitized(http_flow: Harness, method: str) -> None:
    async with client(http_flow) as b:
        response = await b.request(method, "/token")
        assert response.status_code == 400
        assert response.headers["cache-control"] == "no-store"


async def test_real_sdk_capacity_503_preserves_code(http_flow: Harness) -> None:
    from tests_collective.test_oauth_tokens import fill_pairs

    h = http_flow
    async with client(h) as b:
        await mint(h, b)
        await fill_pairs(h, 8192, global_rows=True)
        args = await issued(h)
        response = await b.post(
            "/token",
            data={
                "client_id": h.client.client_id,
                "grant_type": "authorization_code",
                "code": args["code"],
                "code_verifier": _VERIFIER,
                "resource": h.settings.public_base_url + "/mcp",
            },
        )
        assert response.status_code == 503 and response.json()["error"] == "temporarily_unavailable"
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


@pytest.mark.parametrize("route", ["/token", "/revoke"])
async def test_actual_sdk_opaque_exception_contained(
    http_flow: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    route: str,
) -> None:
    from agents_collective.auth.oauth_token_provider import LocalOAuthTokenProvider

    class Hostile(Exception):
        def __str__(self) -> str:
            raise AssertionError("opaque exception rendered")

        __repr__ = __str__

    async def fail(*args: Any, **kwargs: Any) -> Any:
        raise Hostile()

    monkeypatch.setattr(LocalOAuthTokenProvider, "get_client", fail)
    h = http_flow
    values = (
        {"client_id": h.client.client_id, "token": "opaque-canary"}
        if route == "/revoke"
        else {
            "client_id": h.client.client_id,
            "grant_type": "refresh_token",
            "refresh_token": "opaque-canary",
            "resource": h.settings.public_base_url + "/mcp",
        }
    )
    async with client(h) as b:
        response = await b.post(route, data=values)
    assert response.status_code == 503 and response.json()["error"] == "server_error"
    assert "opaque-canary" not in response.text + caplog.text


@pytest.mark.parametrize(
    "case", ["unknown", "foreign", "disabled-owner", "expired-access", "individually-revoked"]
)
async def test_actual_revoker_retained_identity_and_noop_cases(
    http_flow: Harness, case: str
) -> None:
    from agents_collective.models import User

    h = http_flow
    async with client(h) as b:
        token = await mint(h, b)
        raw = token["access_token"]
        request_client = h.client.client_id
        if case == "unknown":
            raw = "aco_unknown_opaque"
        if case == "foreign":
            request_client = "other-revoker"
            await OAuthClientRegistry(h.factory).register_client(
                h.client.model_copy(update={"client_id": request_client})
            )
        async with h.factory.begin() as db:
            pair = (await db.scalars(select(OAuthTokenPair))).one()
            if case == "expired-access":
                pair.access_expires_at = pair.created_at + timedelta(microseconds=1)
            elif case == "individually-revoked":
                pair.revoked_at = pair.created_at
            elif case == "disabled-owner":
                await db.execute(update(User).values(disabled_at=pair.created_at))
        response = await b.post(
            "/revoke",
            data={"client_id": request_client, "token": raw, "token_type_hint": "refresh_token"},
        )
        assert response.status_code == 200
        async with h.factory() as db:
            assert ((await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None) is (
                case not in {"unknown", "foreign"}
            )
        if case not in {"unknown", "foreign"}:
            assert (await refresh(h, b, token["refresh_token"])).status_code == 400


async def test_callback_provenance_without_snapshot_authority(http_flow: Harness) -> None:
    from mcp.server.auth.provider import TokenError

    from agents_collective.auth.oauth_token_provider import LocalOAuthTokenProvider, RawTokenInput

    h = http_flow
    args = await issued(h)
    provider = LocalOAuthTokenProvider(
        OAuthTokenStore(h.factory, h.settings),
        RawTokenInput(
            purpose="token",
            client_id=h.client.client_id,
            grant_type="authorization_code",
            code=args["code"],
            code_verifier=_VERIFIER,
            resource=h.settings.public_base_url + "/mcp",
        ),
    )
    code = await provider.load_authorization_code(h.client, args["code"])
    assert code is not None
    with pytest.raises(TokenError):
        await provider.exchange_authorization_code(h.client, code.model_copy())
    result = await provider.exchange_authorization_code(h.client, code)
    assert result.refresh_token
    with pytest.raises(TokenError):
        await provider.exchange_authorization_code(h.client, code)


async def test_actual_sdk_same_code_race_one_family(http_flow: Harness) -> None:
    import asyncio

    h = http_flow
    args = await issued(h)
    async with client(h) as b:
        body = {
            "client_id": h.client.client_id,
            "grant_type": "authorization_code",
            "code": args["code"],
            "code_verifier": _VERIFIER,
            "resource": h.settings.public_base_url + "/mcp",
        }
        responses = await asyncio.gather(b.post("/token", data=body), b.post("/token", data=body))
    assert sorted(r.status_code for r in responses) == [200, 400]
    async with h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 1
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 1


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong-client",
        "wrong-verifier",
        "owner",
        "client",
        "consent-revoked",
        "consent-expired",
        "session-expired",
        "session-revoked",
    ],
)
async def test_actual_initial_exchange_revalidates_all_bindings(
    http_flow: Harness, mutation: str
) -> None:
    from agents_collective.db import utcnow
    from agents_collective.models import ConsoleSession, OAuthClient, User

    h = http_flow
    args = await issued(h)
    request_client = h.client.client_id
    verifier = _VERIFIER
    if mutation == "wrong-client":
        request_client = "other-initial"
        await OAuthClientRegistry(h.factory).register_client(
            h.client.model_copy(update={"client_id": request_client})
        )
    elif mutation == "wrong-verifier":
        verifier = "w" * 64
    async with h.factory.begin() as db:
        now = utcnow()
        if mutation == "owner":
            await db.execute(update(User).values(disabled_at=now))
        elif mutation == "client":
            await db.execute(update(OAuthClient).values(client_metadata={}))
        elif mutation == "consent-revoked":
            await db.execute(
                update(OAuthConsent).values(lifecycle="revoked", revoked_at=now, terminal_at=now)
            )
        elif mutation == "consent-expired":
            await db.execute(
                update(OAuthConsent).values(
                    approved_at=now - timedelta(seconds=60),
                    issuance_expires_at=now - timedelta(seconds=1),
                )
            )
        elif mutation == "session-expired":
            await db.execute(update(ConsoleSession).values(expires_at=now - timedelta(seconds=1)))
        elif mutation == "session-revoked":
            await db.execute(update(ConsoleSession).values(revoked_at=now))
    async with client(h) as b:
        response = await b.post(
            "/token",
            data={
                "client_id": request_client,
                "grant_type": "authorization_code",
                "code": args["code"],
                "code_verifier": verifier,
                "resource": h.settings.public_base_url + "/mcp",
            },
        )
    assert response.status_code == 400
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is None
        assert await db.scalar(select(func.count()).select_from(OAuthTokenFamily)) == 0


@pytest.mark.parametrize("fault", ["insert", "flush", "commit", "close"])
async def test_actual_sdk_fault_response_has_no_plaintext(http_flow: Harness, fault: str) -> None:
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from sqlalchemy.orm import Session

    h = http_flow
    args = await issued(h)
    old_factory = h.factory

    class FaultSession(AsyncSession):
        async def close(self) -> None:
            targeted = self.info.get("token-test-transaction", False)
            await super().close()
            if fault == "close" and targeted:
                raise RuntimeError("opaque-close-canary")

    def flush(session: Any, *args: Any) -> None:
        if any(isinstance(row, OAuthTokenFamily) for row in session.new):
            session.info["token-test-transaction"] = True
        if fault == "flush" and any(isinstance(row, OAuthTokenPair) for row in session.new):
            raise RuntimeError("opaque-flush-canary")

    def commit(session: Any) -> None:
        if fault == "commit" and session.info.get("token-test-transaction"):
            raise RuntimeError("opaque-commit-canary")

    def insert(*args: Any) -> None:
        if fault == "insert":
            raise RuntimeError("opaque-insert-canary")

    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        h.app.state.engine, class_=FaultSession, expire_on_commit=False
    )
    h.factory = factory
    event.listen(Session, "before_flush", flush)
    event.listen(Session, "before_commit", commit)
    event.listen(OAuthTokenPair, "before_insert", insert)
    try:
        async with client(h) as b:
            response = await b.post(
                "/token",
                data={
                    "client_id": h.client.client_id,
                    "grant_type": "authorization_code",
                    "code": args["code"],
                    "code_verifier": _VERIFIER,
                    "resource": h.settings.public_base_url + "/mcp",
                },
            )
        assert response.status_code == 503
        assert "access_token" not in response.text and "opaque" not in response.text
    finally:
        h.factory = old_factory
        event.remove(Session, "before_flush", flush)
        event.remove(Session, "before_commit", commit)
        event.remove(OAuthTokenPair, "before_insert", insert)
    async with h.factory() as db:
        assert (
            (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is not None
        ) is (fault == "close")
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == int(
            fault == "close"
        )


async def test_actual_sdk_encrypt_failure_rolls_back_rotation(
    http_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = http_flow
    async with client(h) as b:
        token = await mint(h, b)

        def fail(*args: Any) -> Any:
            raise ValueError("opaque-key-canary")

        monkeypatch.setattr(oauth_tokens, "_fernet", fail)
        response = await refresh(h, b, token["refresh_token"])
        assert response.status_code == 400 and response.json()["error"] == "invalid_grant"
        assert (
            await b.get("/protected", headers={"Authorization": "Bearer " + token["access_token"]})
        ).status_code == 200
    async with h.factory() as db:
        assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is None
        assert await db.scalar(select(func.count()).select_from(OAuthTokenPair)) == 1


@pytest.mark.parametrize("missing", [False, True])
async def test_retained_idle_or_missing_activity_revoke_removes_authority(
    http_flow: Harness, missing: bool
) -> None:
    from sqlalchemy import delete

    from agents_collective.db import utcnow
    from agents_collective.models import OAuthClientActivity

    h = http_flow
    async with client(h) as b:
        pair = await mint(h, b)
        async with h.factory.begin() as db:
            activity = await db.get(OAuthClientActivity, h.client.client_id)
            assert activity is not None
            if missing:
                await db.execute(
                    delete(OAuthClientActivity).where(
                        OAuthClientActivity.client_id == h.client.client_id
                    )
                )
            else:
                past = utcnow() - timedelta(days=31)
                activity.created_at = past
                activity.last_token_issued_at = None
                activity.idle_expires_at = past + timedelta(days=30)
        assert await OAuthClientRegistry(h.factory).get_client(h.client.client_id) is None
        assert (await refresh(h, b, pair["refresh_token"])).status_code == 400
        revoked = await b.post(
            "/revoke", data={"client_id": h.client.client_id, "token": pair["refresh_token"]}
        )
        assert revoked.status_code == 200, revoked.text
        async with h.factory() as db:
            assert (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None
            assert (await db.scalars(select(OAuthTokenPair.successor_enc))).one() is None
        assert (
            await b.post("/revoke", data={"client_id": "unknown-registration", "token": "unknown"})
        ).json()["error"] == "invalid_client"
        assert (
            await b.post("/revoke", data={"client_id": h.client.client_id, "token": "unknown"})
        ).status_code == 200
