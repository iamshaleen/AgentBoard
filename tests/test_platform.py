"""Platform-edge tests (DESIGN_ADDENDUM §7.1; FX-2): the streaming body cap, security
headers on every response (set-if-absent, AM-2), request-id validation, Host allow-list,
docs gating, error handlers (Retry-After forwarding, 500 envelope, validation rendering)
and the OpenAPI Bearer scheme.

Raw-ASGI tests drive the app with a hand-made `receive` so a chunked, unknown-length
body can be simulated without allocating it; HTTP-level tests use `httpx.ASGITransport`.
"""

from __future__ import annotations

import json
import math
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Message, Receive, Scope, Send

from agentboard.app import (
    BodyLimitMiddleware,
    RequestBodyTooLarge,
    configure_edge,
    create_app,
    render_validation_errors,
)
from agentboard.config import Settings, get_settings
from agentboard.db import get_session
from agentboard.errors import InvalidText, RateLimited
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import use_throwaway_db
from tests.mail_helpers import PROD_MAIL_SETTINGS, prod_mail_env

_MIB = 1024 * 1024
_HTTP_OK = 200
_HTTP_BAD_REQUEST = 400
_HTTP_UNAUTHORIZED = 401
_HTTP_NOT_FOUND = 404
_HTTP_NOT_ALLOWED = 405
_HTTP_TOO_LARGE = 413
_HTTP_UNPROCESSABLE = 422
_HTTP_TOO_MANY = 429
_HTTP_SERVER_ERROR = 500

#: Default cap (`MAX_REQUEST_BODY_BYTES`) of the dev settings the app fixtures build.
_CAP = 65536
_TOTAL_CHUNKS = 300  # 300 MiB in 1 MiB chunks

_SECURITY_HEADERS: tuple[str, ...] = (
    "x-content-type-options",
    "referrer-policy",
    "x-frame-options",
    "cache-control",
    "content-security-policy",
    "cross-origin-opener-policy",
    "cross-origin-resource-policy",
    "permissions-policy",
)

_PROD_HOST = "board.example.com"


# --------------------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------------------


type MakeApp = Callable[..., FastAPI]


@pytest.fixture
def make_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[MakeApp]:
    """`make_app(**env)` -> the composed app built under the given env vars (dev by default);
    the settings cache and rate-limit store are reset around the test."""

    def _make(**env: str) -> FastAPI:
        for name, value in env.items():
            monkeypatch.setenv(name.upper(), value)
        get_settings.cache_clear()
        get_default_store().reset()
        return use_throwaway_db(create_app())  # `/healthz` probes the DB: never the default file

    yield _make
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


def prod_env(**extra: str) -> dict[str, str]:
    env = {
        "ENV": "prod",
        "API_KEY_PEPPER": "p" * 40,
        "WEBHOOK_SECRET_ENC_KEY": Fernet.generate_key().decode(),
        "API_KEY_ENC_KEY": Fernet.generate_key().decode(),
        "ALLOWED_HOSTS": _PROD_HOST,
        **prod_mail_env(_PROD_HOST),
    }
    env.update(extra)
    return env


def use_db(app: FastAPI, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async def _override() -> AsyncGenerator[AsyncSession, None]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = _override


def client_for(app: FastAPI, base_url: str = "http://test") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url=base_url)


@pytest_asyncio.fixture
async def client(make_app: MakeApp) -> AsyncGenerator[httpx.AsyncClient, None]:
    app = make_app()
    async with client_for(app) as http_client:
        yield http_client


# --------------------------------------------------------------------------------------
# Raw ASGI driver
# --------------------------------------------------------------------------------------


@dataclass
class AsgiRun:
    """What a raw ASGI call did: the response and how much of the body was pulled."""

    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    receive_calls: int = 0
    bytes_handed_over: int = 0
    starts: int = 0

    def json(self) -> dict[str, Any]:
        parsed: dict[str, Any] = json.loads(self.body)
        return parsed


async def asgi_call(
    app: Callable[[Scope, Receive, Send], Awaitable[None]],
    *,
    method: str = "POST",
    path: str = "/v1/auth/signup",
    headers: Mapping[str, str] | None = None,
    chunks: list[bytes] | None = None,
    repeat_chunk: tuple[bytes, int] | None = None,
) -> AsgiRun:
    """Call `app` with a hand-made body: either explicit `chunks` or `repeat_chunk`
    (`(chunk, times)`, delivering the same object `times` times without allocating it all)."""
    run = AsgiRun()
    raw_headers = [(b"host", b"test")]
    for name, value in (headers or {}).items():
        raw_headers.append((name.lower().encode(), value.encode()))
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": raw_headers,
        "client": ("198.51.100.7", 4242),
        "server": ("test", 80),
    }
    if repeat_chunk is not None:
        chunk, times = repeat_chunk
        pending: list[bytes] = [chunk] * times
    else:
        pending = list(chunks or [])
    index = 0

    async def receive() -> Message:
        nonlocal index
        run.receive_calls += 1
        if index >= len(pending):
            return {"type": "http.request", "body": b"", "more_body": False}
        chunk = pending[index]
        index += 1
        run.bytes_handed_over += len(chunk)
        return {"type": "http.request", "body": chunk, "more_body": index < len(pending)}

    async def send(message: Message) -> None:
        if message["type"] == "http.response.start":
            run.starts += 1
            run.status = message["status"]
            run.headers = {
                key.decode().lower(): value.decode() for key, value in message.get("headers", [])
            }
        elif message["type"] == "http.response.body":
            run.body += message.get("body", b"")

    await app(scope, receive, send)
    return run


# --------------------------------------------------------------------------------------
# SEC-1: streaming request-body cap
# --------------------------------------------------------------------------------------

_CHUNKED = {"content-type": "application/json", "transfer-encoding": "chunked"}


class TestBodyLimit:
    async def test_chunked_body_over_limit_rejected_early(self, make_app: MakeApp) -> None:
        """SEC-1: a 300 MiB chunked body (no Content-Length) is refused as soon as the cap is
        exceeded; the old code buffered the whole body first (300 `receive` calls)."""
        app = make_app()
        chunk = b"x" * _MIB
        run = await asgi_call(app, headers=_CHUNKED, repeat_chunk=(chunk, _TOTAL_CHUNKS))
        assert run.status == _HTTP_TOO_LARGE
        error = run.json()["error"]
        assert error["code"] == "request_too_large"
        assert error["request_id"].startswith("req_")
        assert run.headers["connection"] == "close"
        # 1 MiB chunks against a 64 KiB cap: the first `receive` already exceeds it.
        assert run.receive_calls <= math.ceil(_CAP / _MIB) + 2
        assert run.receive_calls < _TOTAL_CHUNKS
        # The envelope still carries the security headers and the request id.
        assert run.headers["x-content-type-options"] == "nosniff"
        assert run.headers["x-request-id"] == error["request_id"]

    async def test_chunked_body_small_chunks_stops_at_the_cap(self, make_app: MakeApp) -> None:
        app = make_app()
        chunk_size = 8192
        run = await asgi_call(app, headers=_CHUNKED, repeat_chunk=(b"x" * chunk_size, 40_000))
        assert run.status == _HTTP_TOO_LARGE
        assert run.receive_calls <= math.ceil(_CAP / chunk_size) + 2

    async def test_declared_length_fast_path(self, make_app: MakeApp) -> None:
        """A `Content-Length` over the cap is refused without reading a single byte."""
        app = make_app()
        run = await asgi_call(
            app,
            headers={"content-type": "application/json", "content-length": str(_CAP + 1)},
            chunks=[b"x" * (_CAP + 1)],
        )
        assert run.status == _HTTP_TOO_LARGE
        assert run.receive_calls == 0
        assert run.json()["error"]["code"] == "request_too_large"

    async def test_lying_content_length_is_still_capped(self, make_app: MakeApp) -> None:
        """An understated `Content-Length` cannot smuggle a large body past the counter."""
        app = make_app()
        run = await asgi_call(
            app,
            headers={"content-type": "application/json", "content-length": "10"},
            repeat_chunk=(b"x" * 8192, 100),
        )
        assert run.status == _HTTP_TOO_LARGE
        assert run.receive_calls < 20  # noqa: PLR2004  # ~cap/8 KiB + slack, far below 100

    async def test_the_application_never_receives_more_than_the_cap(self) -> None:
        """The middleware itself never buffers: the wrapped app sees at most `cap` bytes."""
        seen = 0
        caught: list[BaseException] = []

        async def probe(scope: Scope, receive: Receive, send: Send) -> None:
            nonlocal seen
            try:
                while True:
                    message = await receive()
                    seen += len(message.get("body", b""))
                    if not message.get("more_body"):
                        break
            except RequestBodyTooLarge as exc:
                caught.append(exc)
                raise
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        app = BodyLimitMiddleware(probe, max_bytes=1000)
        run = await asgi_call(app, headers=_CHUNKED, repeat_chunk=(b"y" * 300, 50))
        assert run.status == _HTTP_TOO_LARGE
        assert seen <= 1000  # noqa: PLR2004  # the configured cap
        assert len(caught) == 1
        assert run.receive_calls <= 5  # noqa: PLR2004  # ceil(1000/300)+1

    async def test_413_wins_even_if_the_app_swallows_the_abort(self) -> None:
        """A library that catches the aborted read and answers something else still yields 413."""

        async def swallowing(scope: Scope, receive: Receive, send: Send) -> None:
            try:
                while (await receive()).get("more_body"):
                    pass
            except Exception:  # simulates a framework that catches everything
                await send({"type": "http.response.start", "status": 500, "headers": []})
                await send({"type": "http.response.body", "body": b"boom"})

        run = await asgi_call(
            BodyLimitMiddleware(swallowing, max_bytes=100),
            headers=_CHUNKED,
            repeat_chunk=(b"z" * 60, 10),
        )
        assert run.status == _HTTP_TOO_LARGE
        assert run.starts == 1
        assert b"boom" not in run.body

    async def test_body_at_the_cap_is_accepted(self, make_app: MakeApp) -> None:
        async def echo(scope: Scope, receive: Receive, send: Send) -> None:
            total = 0
            while True:
                message = await receive()
                total += len(message.get("body", b""))
                if not message.get("more_body"):
                    break
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": str(total).encode()})

        run = await asgi_call(
            BodyLimitMiddleware(echo, max_bytes=1000), chunks=[b"a" * 500, b"b" * 500]
        )
        assert run.status == _HTTP_OK
        assert run.body == b"1000"

    async def test_applies_to_the_mcp_route_too(self, make_app: MakeApp) -> None:
        app = make_app()
        run = await asgi_call(app, path="/mcp", headers=_CHUNKED, repeat_chunk=(b"x" * _MIB, 50))
        assert run.status == _HTTP_TOO_LARGE
        assert run.receive_calls <= math.ceil(_CAP / _MIB) + 2

    async def test_http_level_declared_oversize_body_is_413(
        self, client: httpx.AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/auth/signup",
            content=b"x" * (_CAP + 1),
            headers={"content-type": "application/json"},
        )
        assert response.status_code == _HTTP_TOO_LARGE
        assert response.json()["error"]["code"] == "request_too_large"


# --------------------------------------------------------------------------------------
# SEC-10: security headers on every response; AM-2 set-if-absent
# --------------------------------------------------------------------------------------


def _assert_default_security_headers(headers: Mapping[str, str]) -> None:
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["x-frame-options"] == "DENY"
    assert headers["cache-control"] == "no-store"
    assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert headers["cross-origin-resource-policy"] == "same-origin"
    assert "camera=()" in headers["permissions-policy"]
    assert headers["x-request-id"]


_MATRIX_IDS = ["200_json", "401", "404", "405", "413", "422", "429", "500", "healthz", "openapi"]


class TestSecurityHeaders:
    @pytest.mark.parametrize("case", _MATRIX_IDS)
    async def test_security_headers_on_all_responses(
        self,
        case: str,
        make_app: MakeApp,
        db_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        app = make_app(RATE_LIMIT_AUTH_FAILURES_PER_MINUTE="1")
        use_db(app, db_sessionmaker)

        @app.get("/_ok")
        async def ok() -> dict[str, bool]:
            return {"ok": True}

        @app.get("/_boom")
        async def boom() -> None:
            msg = "kaboom"
            raise RuntimeError(msg)

        async with client_for(app) as http:
            expected_status: int
            if case == "200_json":
                response, expected_status = await http.get("/_ok"), _HTTP_OK
            elif case == "401":
                response, expected_status = await http.get("/v1/me"), _HTTP_UNAUTHORIZED
            elif case == "404":
                response, expected_status = await http.get("/no-such-route"), _HTTP_NOT_FOUND
            elif case == "405":
                response, expected_status = await http.delete("/healthz"), _HTTP_NOT_ALLOWED
            elif case == "413":
                response = await http.post(
                    "/v1/auth/signup",
                    content=b"x" * (_CAP + 1),
                    headers={"content-type": "application/json"},
                )
                expected_status = _HTTP_TOO_LARGE
            elif case == "422":
                response = await http.post("/v1/auth/signup", json={})
                expected_status = _HTTP_UNPROCESSABLE
            elif case == "429":
                # One failed-auth token per IP per minute: the 2nd request is refused.
                await http.get("/v1/me")
                response, expected_status = await http.get("/v1/me"), _HTTP_TOO_MANY
            elif case == "500":
                response, expected_status = await http.get("/_boom"), _HTTP_SERVER_ERROR
            elif case == "healthz":
                response, expected_status = await http.get("/healthz"), _HTTP_OK
            else:
                response, expected_status = await http.get("/openapi.json"), _HTTP_OK
        assert response.status_code == expected_status
        _assert_default_security_headers(response.headers)
        assert "strict-transport-security" not in response.headers  # dev

    async def test_security_headers_hsts_in_prod(self, make_app: MakeApp) -> None:
        app = make_app(**prod_env())
        async with client_for(app, f"http://{_PROD_HOST}") as http:
            ok = await http.get("/healthz")
            missing = await http.get("/nope")
        for response in (ok, missing):
            assert response.headers["strict-transport-security"] == "max-age=31536000"
            _assert_default_security_headers(response.headers)

    async def test_hsts_also_on_the_500_envelope_in_prod(self, make_app: MakeApp) -> None:
        app = make_app(**prod_env())

        @app.get("/_boom")
        async def boom() -> None:
            msg = "kaboom"
            raise RuntimeError(msg)

        async with client_for(app, f"http://{_PROD_HOST}") as http:
            response = await http.get("/_boom")
        assert response.status_code == _HTTP_SERVER_ERROR
        assert response.headers["strict-transport-security"] == "max-age=31536000"


def _edge_app(**settings_kwargs: Any) -> FastAPI:
    """A bare FastAPI with only the edge installed (no wiring, no feature routers)."""
    settings = Settings(_env_file=None, **settings_kwargs)
    app = FastAPI(redirect_slashes=False)
    configure_edge(app, settings)
    return app


#: What a route that owns its headers sets (each must survive untouched, AM-2).
_ROUTE_SET: dict[str, str] = {
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "require-trusted-types-for 'script'; trusted-types 'none'"
    ),
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "x-frame-options": "SAMEORIGIN",
    "cross-origin-opener-policy": "same-origin-allow-popups",
    "cross-origin-resource-policy": "same-site",
    "permissions-policy": "fullscreen=(self)",
    "cache-control": "no-cache",
}


class TestSetIfAbsent:
    """AM-2 / Amendment U-5: a route-set security header is never overwritten; a route that
    sets none gets the defaults."""

    @pytest.mark.parametrize("header", sorted(_ROUTE_SET))
    async def test_route_set_header_is_preserved_and_others_defaulted(self, header: str) -> None:
        app = _edge_app()

        @app.get("/own")
        async def own() -> Response:
            return PlainTextResponse("x", headers={header: _ROUTE_SET[header]})

        async with client_for(app) as http:
            response = await http.get("/own")
        assert response.headers[header] == _ROUTE_SET[header]
        for other in _SECURITY_HEADERS:
            if other != header:
                assert other in response.headers  # defaulted around the route's own header

    async def test_all_route_set_headers_preserved_together(self) -> None:
        app = _edge_app()

        @app.get("/ui/app.js")
        async def asset() -> Response:
            return PlainTextResponse("//", headers=_ROUTE_SET | {"etag": '"v1"'})

        async with client_for(app) as http:
            response = await http.get("/ui/app.js")
        for name, value in _ROUTE_SET.items():
            assert response.headers[name] == value
        assert response.headers["etag"] == '"v1"'
        assert response.headers["x-request-id"]

    async def test_route_without_security_headers_gets_the_defaults(self) -> None:
        app = _edge_app()

        @app.get("/plain")
        async def plain() -> PlainTextResponse:
            return PlainTextResponse("x")

        async with client_for(app) as http:
            response = await http.get("/plain")
        _assert_default_security_headers(response.headers)

    async def test_route_set_csp_not_overwritten_and_default_applied_otherwise(self) -> None:
        app = _edge_app()
        own_csp = "default-src 'self'; frame-ancestors 'none'"

        @app.get("/with-csp")
        async def with_csp() -> PlainTextResponse:
            return PlainTextResponse("x", headers={"Content-Security-Policy": own_csp})

        @app.get("/without-csp")
        async def without_csp() -> PlainTextResponse:
            return PlainTextResponse("x")

        async with client_for(app) as http:
            kept = await http.get("/with-csp")
            defaulted = await http.get("/without-csp")
        assert kept.headers["content-security-policy"] == own_csp
        assert defaulted.headers["content-security-policy"] == (
            "default-src 'none'; frame-ancestors 'none'"
        )

    async def test_public_cache_control_of_a_route_is_kept(self) -> None:
        """`/llms.txt` keeps its public cache header (no-store is only the default)."""
        app = _edge_app()

        @app.get("/llms.txt")
        async def llms() -> PlainTextResponse:
            return PlainTextResponse("x", headers={"Cache-Control": "public, max-age=300"})

        async with client_for(app) as http:
            response = await http.get("/llms.txt")
        assert response.headers["cache-control"] == "public, max-age=300"

    async def test_public_cache_control_of_the_skill_route_is_kept(self) -> None:
        """`/skill.md` (T-227) keeps its public cache header like `/llms.txt`."""
        app = _edge_app()

        @app.get("/skill.md")
        async def skill() -> PlainTextResponse:
            return PlainTextResponse("x", headers={"Cache-Control": "public, max-age=300"})

        async with client_for(app) as http:
            response = await http.get("/skill.md")
        assert response.headers["cache-control"] == "public, max-age=300"

    async def test_html_responses_get_no_default_csp(self) -> None:
        """HTML keeps its own (hashed-style) CSP; the API default would break it."""
        app = _edge_app()

        @app.get("/page")
        async def page() -> Response:
            return Response("<p>hi</p>", media_type="text/html")

        async with client_for(app) as http:
            response = await http.get("/page")
        assert "content-security-policy" not in response.headers
        assert response.headers["x-content-type-options"] == "nosniff"

    async def test_hsts_is_set_if_absent_too(self) -> None:
        app = _edge_app(
            env="prod",
            api_key_pepper="p" * 40,
            webhook_secret_enc_key=[Fernet.generate_key().decode()],
            api_key_enc_key=[Fernet.generate_key().decode()],
            allowed_hosts=["test"],
            **{**PROD_MAIL_SETTINGS, "public_base_url": "https://test"},
        )

        @app.get("/own")
        async def own() -> PlainTextResponse:
            return PlainTextResponse("x", headers={"Strict-Transport-Security": "max-age=5"})

        async with client_for(app) as http:
            response = await http.get("/own")
        assert response.headers["strict-transport-security"] == "max-age=5"


# --------------------------------------------------------------------------------------
# SEC-11 / SEC-17 / SEC-2: docs gating, Host allow-list, trailing slash, GET /mcp
# --------------------------------------------------------------------------------------


class TestDocsAndRouting:
    async def test_docs_disabled_in_prod_openapi_open(self, make_app: MakeApp) -> None:
        app = make_app(**prod_env())
        async with client_for(app, f"http://{_PROD_HOST}") as http:
            assert (await http.get("/docs")).status_code == _HTTP_NOT_FOUND
            assert (await http.get("/redoc")).status_code == _HTTP_NOT_FOUND
            openapi = await http.get("/openapi.json")
        assert openapi.status_code == _HTTP_OK  # amendment A-3: accepted

    async def test_docs_enabled_in_dev_and_overridable(self, make_app: MakeApp) -> None:
        dev = make_app()
        async with client_for(dev) as http:
            assert (await http.get("/docs")).status_code == _HTTP_OK
        forced_off = make_app(ENABLE_API_DOCS="false")
        async with client_for(forced_off) as http:
            assert (await http.get("/docs")).status_code == _HTTP_NOT_FOUND
        forced_on = make_app(**prod_env(ENABLE_API_DOCS="true"))
        async with client_for(forced_on, f"http://{_PROD_HOST}") as http:
            assert (await http.get("/redoc")).status_code == _HTTP_OK

    async def test_no_trailing_slash_redirect(self, make_app: MakeApp) -> None:
        """SEC-17: `/thing/` is a plain 404 — never a 307 built from the Host header."""
        app = make_app()

        @app.get("/thing")
        async def thing() -> dict[str, bool]:
            return {"ok": True}

        async with client_for(app) as http:
            response = await http.get("/thing/", headers={"host": "evil.example/x?"})
            direct = await http.get("/thing")
        assert response.status_code == _HTTP_NOT_FOUND
        assert "location" not in response.headers
        assert direct.status_code == _HTTP_OK

    async def test_no_trailing_slash_redirect_on_a_real_route(
        self, client: httpx.AsyncClient
    ) -> None:
        response = await client.get("/v1/queues/")
        assert response.status_code == _HTTP_NOT_FOUND
        assert "location" not in response.headers

    async def test_disallowed_host_400_in_prod(self, make_app: MakeApp) -> None:
        app = make_app(**prod_env())
        async with client_for(app, f"http://{_PROD_HOST}") as http:
            good = await http.get("/healthz")
            bad = await http.get("/healthz", headers={"host": "evil.example"})
            port_ok = await http.get("/healthz", headers={"host": f"{_PROD_HOST}:8443"})
            case_ok = await http.get("/healthz", headers={"host": _PROD_HOST.upper()})
        assert good.status_code == _HTTP_OK
        assert port_ok.status_code == _HTTP_OK
        assert case_ok.status_code == _HTTP_OK
        assert bad.status_code == _HTTP_BAD_REQUEST
        error = bad.json()["error"]
        assert error["code"] == "invalid_host"
        assert error["request_id"]
        _assert_default_security_headers(bad.headers)

    async def test_wildcard_subdomain_allow_list(self, make_app: MakeApp) -> None:
        app = make_app(
            **prod_env(
                ALLOWED_HOSTS="*.example.com,api.other.test",
                PUBLIC_BASE_URL="https://api.other.test",
            )
        )
        async with client_for(app, "http://a.example.com") as http:
            assert (await http.get("/healthz")).status_code == _HTTP_OK
            assert (await http.get("/healthz", headers={"host": "example.com"})).status_code == (
                _HTTP_BAD_REQUEST
            )
            assert (await http.get("/healthz", headers={"host": "api.other.test"})).status_code == (
                _HTTP_OK
            )
            assert (
                await http.get("/healthz", headers={"host": "evilexample.com"})
            ).status_code == (_HTTP_BAD_REQUEST)

    async def test_dev_default_allows_any_host(self, client: httpx.AsyncClient) -> None:
        response = await client.get("/healthz", headers={"host": "anything.example"})
        assert response.status_code == _HTTP_OK

    @pytest.mark.parametrize("method", ["GET", "DELETE", "HEAD", "PUT"])
    async def test_mcp_other_methods_405_with_allow_post(
        self, client: httpx.AsyncClient, method: str
    ) -> None:
        response = await client.request(method, "/mcp")
        assert response.status_code == _HTTP_NOT_ALLOWED
        assert response.headers["allow"] == "POST"
        if method != "HEAD":
            assert response.json()["error"]["code"] == "method_not_allowed"
        _assert_default_security_headers(response.headers)


# --------------------------------------------------------------------------------------
# SEC-16: request ids
# --------------------------------------------------------------------------------------


class TestRequestId:
    @pytest.mark.parametrize(
        "good", ["abcdefgh", "req_0123456789abcdef", "A.b-c_d.e-f", "x" * 64, "trace-id-12345"]
    )
    async def test_valid_incoming_request_id_is_kept(
        self, client: httpx.AsyncClient, good: str
    ) -> None:
        response = await client.get("/healthz", headers={"X-Request-Id": good})
        assert response.headers["x-request-id"] == good

    @pytest.mark.parametrize(
        "bad",
        [
            "short",
            "x" * 65,
            "x" * 300,
            "abc\tdefghij",
            "has space in it",
            "semi;colon;id;",
            "café-request-id",
        ],
    )
    async def test_request_id_validated_or_regenerated(self, make_app: MakeApp, bad: str) -> None:
        app = make_app()
        run = await asgi_call(app, method="GET", path="/healthz", headers={"X-Request-Id": bad})
        rid = run.headers["x-request-id"]
        assert rid != bad
        assert rid.startswith("req_")
        assert len(rid) == len("req_") + 32

    async def test_error_envelope_and_header_carry_the_same_id(
        self, client: httpx.AsyncClient
    ) -> None:
        response = await client.get("/nope", headers={"X-Request-Id": "abcdefgh12"})
        assert response.headers["x-request-id"] == "abcdefgh12"
        assert response.json()["error"]["request_id"] == "abcdefgh12"

    async def test_each_request_gets_a_fresh_generated_id(self, client: httpx.AsyncClient) -> None:
        first = (await client.get("/healthz")).headers["x-request-id"]
        second = (await client.get("/healthz")).headers["x-request-id"]
        assert first != second


# --------------------------------------------------------------------------------------
# CR-21 / SEC-14 / SEC-21: error handlers and OpenAPI
# --------------------------------------------------------------------------------------


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    count: int = 0

    @field_validator("name")
    @classmethod
    def _no_angle_brackets(cls, value: str) -> str:
        if "<" in value:
            raise InvalidText("name", "markup")
        return value


class TestErrorHandlers:
    async def test_retry_after_forwarded_by_base_handler(self) -> None:
        """CR-21: `exc.headers` reaches the response from the base handler alone (no wiring)."""
        app = _edge_app()

        @app.get("/limited")
        async def limited() -> None:
            raise HTTPException(
                status_code=429,
                detail={"code": "rate_limited", "message": "slow down"},
                headers={"Retry-After": "7"},
            )

        async with client_for(app) as http:
            response = await http.get("/limited")
        assert response.status_code == _HTTP_TOO_MANY
        assert response.headers["retry-after"] == "7"
        assert response.json()["error"]["code"] == "rate_limited"

    async def test_405_keeps_the_allow_header(self) -> None:
        app = _edge_app()

        @app.get("/only-get")
        async def only_get() -> dict[str, bool]:
            return {}

        async with client_for(app) as http:
            response = await http.post("/only-get")
        assert response.status_code == _HTTP_NOT_ALLOWED
        assert response.headers["allow"] == "GET"

    async def test_domain_errors_render_status_code_details_and_headers(self) -> None:
        app = _edge_app()

        @app.get("/cooldown")
        async def cooldown() -> None:
            raise RateLimited(retry_after_seconds=12)

        async with client_for(app) as http:
            response = await http.get("/cooldown")
        assert response.status_code == _HTTP_TOO_MANY
        assert response.headers["retry-after"] == "12"
        error = response.json()["error"]
        assert error["code"] == "rate_limited"
        assert error["details"] == {"retry_after_seconds": 12}

    async def test_500_has_request_id_and_security_headers(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """CR-21: the unhandled-exception response (outside the user middlewares) still has
        `X-Request-Id`, the envelope's id matches it, and the security headers are set."""
        app = _edge_app()

        @app.get("/boom")
        async def boom() -> None:
            msg = "secret internal detail"
            raise RuntimeError(msg)

        with caplog.at_level("ERROR"):
            async with client_for(app) as http:
                response = await http.get("/boom", headers={"X-Request-Id": "req-abcdefgh"})
        assert response.status_code == _HTTP_SERVER_ERROR
        assert response.headers["x-request-id"] == "req-abcdefgh"
        error = response.json()["error"]
        assert error["code"] == "internal_error"
        assert error["request_id"] == "req-abcdefgh"
        assert "secret internal detail" not in response.text
        _assert_default_security_headers(response.headers)
        record = next(r for r in caplog.records if r.getMessage() == "unhandled_exception")
        assert record.exc_info is not None

    async def test_deeply_nested_json_is_422_not_500(
        self, make_app: MakeApp, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        """SEC-14: the old handler echoed `input` through `jsonable_encoder`, which
        recursed to death on a 5000-level list (500 + huge stack trace)."""
        app = make_app()
        use_db(app, db_sessionmaker)
        depth = 5000
        body = '{"email":' + "[" * depth + "]" * depth + "}"
        async with client_for(app) as http:
            response = await http.post(
                "/v1/auth/signup",
                content=body,
                headers={"content-type": "application/json"},
            )
        assert response.status_code == _HTTP_UNPROCESSABLE
        assert response.json()["error"]["code"] == "invalid_request"
        assert "[[[[" not in response.text

    async def test_maximum_depth_body_is_a_client_error(
        self, make_app: MakeApp, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        app = make_app()
        use_db(app, db_sessionmaker)
        depth = _CAP // 2 - 10  # the deepest list that fits under the body cap
        body = '{"email":' + "[" * depth + "]" * depth + "}"
        assert len(body) <= _CAP
        async with client_for(app) as http:
            response = await http.post(
                "/v1/auth/signup",
                content=body,
                headers={"content-type": "application/json"},
            )
        assert _HTTP_BAD_REQUEST <= response.status_code < _HTTP_SERVER_ERROR
        assert response.json()["error"]["code"] == "invalid_request"

    async def test_recursion_error_is_422_without_details(self) -> None:
        app = _edge_app()

        @app.get("/deep")
        async def deep() -> None:
            raise RecursionError

        async with client_for(app) as http:
            response = await http.get("/deep")
        assert response.status_code == _HTTP_UNPROCESSABLE
        error = response.json()["error"]
        assert error["code"] == "invalid_request"
        assert error["details"] is None

    async def test_validation_error_does_not_echo_input(self) -> None:
        """SEC-14 / CR-9 c: neither the offending value nor pydantic `ctx`/`url` come back."""
        app = _edge_app()

        @app.post("/things")
        async def things(body: _Body) -> dict[str, str]:
            return {"name": body.name}

        async with client_for(app) as http:
            response = await http.post(
                "/things", json={"name": 12345, "count": "TOP-SECRET-VALUE", "extra": "LEAKME"}
            )
        assert response.status_code == _HTTP_UNPROCESSABLE
        text = response.text
        assert "TOP-SECRET-VALUE" not in text
        assert "LEAKME" not in text
        assert "12345" not in text
        assert "pydantic.dev" not in text
        errors = response.json()["error"]["details"]["errors"]
        assert errors
        for entry in errors:
            assert set(entry) == {"loc", "msg", "type"}

    async def test_typed_input_error_in_a_validator_is_rendered_as_itself(self) -> None:
        """An `InvalidText` raised inside a pydantic validator becomes `422 invalid_text
        {field, reason}` rather than a generic `invalid_request`."""
        app = _edge_app()

        @app.post("/things")
        async def things(body: _Body) -> dict[str, str]:
            return {"name": body.name}

        async with client_for(app) as http:
            response = await http.post("/things", json={"name": "<b>x</b>"})
        assert response.status_code == _HTTP_UNPROCESSABLE
        error = response.json()["error"]
        assert error["code"] == "invalid_text"
        assert error["details"] == {"field": "name", "reason": "markup"}

    def test_render_validation_errors_is_bounded_and_minimal(self) -> None:
        many = [
            {"loc": ("body", i), "msg": "bad", "type": "x", "input": "SECRET", "ctx": {"e": 1}}
            for i in range(500)
        ]
        rendered = render_validation_errors(many)
        assert len(rendered) == 50  # noqa: PLR2004  # the module's cap
        assert rendered[0] == {"loc": ["body", 0], "msg": "bad", "type": "x"}
        assert "SECRET" not in json.dumps(rendered)


class TestOpenApi:
    async def test_openapi_declares_bearer_scheme(self, client: httpx.AsyncClient) -> None:
        """SEC-21: generated clients can discover that Bearer auth is required."""
        spec = (await client.get("/openapi.json")).json()
        schemes = spec["components"]["securitySchemes"]
        assert any(
            s.get("type") == "http" and s.get("scheme") == "bearer" for s in schemes.values()
        )
        me = spec["paths"]["/v1/me"]["get"]
        assert me["security"], me
        for open_path in ("/v1/auth/signup", "/v1/auth/login", "/v1/agents/register"):
            assert not spec["paths"][open_path]["post"].get("security"), open_path

    async def test_missing_key_401_body_is_unchanged_by_the_declared_scheme(
        self, make_app: MakeApp, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        app = make_app()
        use_db(app, db_sessionmaker)
        async with client_for(app) as http:
            missing = await http.get("/v1/me")
            malformed = await http.get("/v1/me", headers={"Authorization": "Basic xyz"})
        assert missing.status_code == malformed.status_code == _HTTP_UNAUTHORIZED
        assert missing.json()["error"]["code"] == "unauthenticated"
        assert malformed.json()["error"]["code"] == "unauthenticated"


class TestRouteBinding:
    """The edge binds the request path so security events raised deep inside dependencies
    (and MCP tool calls) carry a `route`."""

    async def test_route_and_request_id_are_bound_during_the_request(self) -> None:
        from agentboard.logging import get_request_id
        from agentboard.security.events import current_route

        app = _edge_app()
        seen: dict[str, str | None] = {}

        @app.get("/probe")
        async def probe(request: Request) -> dict[str, bool]:
            seen["route"] = current_route()
            seen["rid"] = get_request_id()
            seen["state"] = request.state.request_id
            return {}

        async with client_for(app) as http:
            response = await http.get("/probe", headers={"X-Request-Id": "abcdefgh99"})
        assert seen == {"route": "/probe", "rid": "abcdefgh99", "state": "abcdefgh99"}
        assert response.headers["x-request-id"] == "abcdefgh99"
        # ... and unbound afterwards.
        assert current_route() is None
        assert get_request_id() is None
