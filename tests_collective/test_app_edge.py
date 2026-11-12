"""App edge: host allow-list, body cap, security headers, request id, envelope, health and
lifespan (plan P1.9, P1-T09). The app is driven through httpx's ASGI transport, which does not
run lifespan, so tests that need the lifespan enter it themselves."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import Message

from agents_collective.app import EDGE_ONLY_CODES, create_app
from agents_collective.config import CollectiveSettings
from agents_collective.db import build_engine_from_url
from agents_collective.errors import CollectiveError, NotFound, RateLimited, SchemaNotAtHead
from agents_collective.migrations import upgrade_to_head_async

Factory = Callable[..., CollectiveSettings]
_BASE_URL = "http://testserver"
_OK = 200
_BAD_REQUEST = 400
_NOT_FOUND = 404
_UNAUTHORIZED = 401
_PAYLOAD_TOO_LARGE = 413
_NOT_READY = 503
_UNPROCESSABLE = 422
_CONFLICT = 409
_TEAPOT = 418
_TOO_MANY = 429
_SERVER_ERROR = 500


async def _migrated_app(collective_settings: Factory, tmp_path: Path, **overrides: Any) -> FastAPI:
    """An app whose database under `tmp_path` is upgraded to head."""
    url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    settings = collective_settings(database_url=url, **overrides)
    engine = build_engine_from_url(url)
    try:
        await upgrade_to_head_async(engine)
    finally:
        await engine.dispose()
    return create_app(settings)


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=_BASE_URL)


async def test_wrong_host_400(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path, allowed_hosts="collective.example.com")
    async with _client(app) as client:
        response = await client.get("/healthz")
    assert response.status_code == _BAD_REQUEST
    assert response.json()["error"]["code"] == "invalid_host"
    assert response.json()["error"]["code"] in EDGE_ONLY_CODES


async def test_oversized_body_413(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path, max_request_body_bytes=100)
    async with _client(app) as client:
        response = await client.post("/healthz", content=b"x" * 200)
    assert response.status_code == _PAYLOAD_TOO_LARGE
    assert response.json()["error"]["code"] == "request_too_large"


async def test_security_headers_present(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        response = await client.get("/healthz")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert (
        response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    )
    # Dev environment: no HSTS.
    assert "strict-transport-security" not in response.headers


async def test_request_id_echoed(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        echoed = await client.get("/healthz", headers={"X-Request-Id": "abcdefgh-1234"})
        generated = await client.get("/healthz")
    assert echoed.headers["x-request-id"] == "abcdefgh-1234"
    assert generated.headers["x-request-id"].startswith("req_")


async def test_domain_error_envelope(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)

    async def boom() -> None:
        raise NotFound("No such thing.", details={"task_id": "t-1"})

    app.add_api_route("/boom", boom)
    async with _client(app) as client:
        response = await client.get("/boom", headers={"X-Request-Id": "abcdefgh-1234"})
    assert response.status_code == _NOT_FOUND
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "No such thing.",
            "request_id": "abcdefgh-1234",
            "details": {"task_id": "t-1"},
        }
    }


async def test_healthz(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        response = await client.get("/healthz")
    assert response.status_code == _OK
    assert response.json() == {"status": "ok"}


async def test_readyz_503_when_db_unreachable(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with app.router.lifespan_context(app), _client(app) as client:
        ready = await client.get("/readyz")
        assert ready.status_code == _OK
        assert ready.json() == {"status": "ready"}
        # Point the app at an unreachable database (its parent directory does not exist).
        await app.state.engine.dispose()
        app.state.engine = build_engine_from_url("sqlite+aiosqlite:////nonexistent-dir/x.db")
        unreachable = await client.get("/readyz")
        live = await client.get("/healthz")
    assert unreachable.status_code == _NOT_READY
    assert unreachable.json() == {"status": "not_ready", "reason": "database_unreachable"}
    assert live.status_code == _OK


async def test_startup_refused_when_not_at_head(
    collective_settings: Factory, tmp_path: Path
) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}"
    app = create_app(collective_settings(database_url=url))
    with pytest.raises(SchemaNotAtHead):
        async with app.router.lifespan_context(app):
            pass


def _all_registry_codes() -> set[str]:
    found: set[str] = set()
    pending: list[type[CollectiveError]] = [CollectiveError]
    while pending:
        cls = pending.pop()
        found.add(cls.CODE if hasattr(cls, "CODE") else "")
        pending.extend(cls.__subclasses__())
    found.discard("")
    return found


def test_edge_only_codes_are_listed_and_outside_registry() -> None:
    # Edge-only codes (plan-silent; see app.EDGE_ONLY_CODES) are listed once and are not
    # registry codes.
    assert {"invalid_host", "request_too_large", "internal_error"} <= EDGE_ONLY_CODES
    assert EDGE_ONLY_CODES.isdisjoint(_all_registry_codes())
    # The 404 fallback is the registered `not_found`, so it is not an edge-only code.
    assert "not_found" in _all_registry_codes()
    assert "not_found" not in EDGE_ONLY_CODES
    assert "rate_limited" in _all_registry_codes()
    assert "rate_limited" not in EDGE_ONLY_CODES


# --- Coverage follow-up (P1-T08/T11 gate): see the tests below.

_DEFAULT_TEST_PORT = 80


def _add_probe_routes(app: FastAPI) -> None:
    """Routes that exercise the body reader, typed validation, HTML and the handlers."""

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"n": len(await request.body())}

    @app.get("/typed")
    async def typed(n: int) -> dict[str, int]:
        return {"n": n}

    @app.get("/html")
    async def html() -> HTMLResponse:
        return HTMLResponse("<p>hi</p>")

    @app.get("/http-dict")
    async def http_dict() -> None:
        raise HTTPException(
            status_code=409,
            detail={"code": "stale_attempt", "message": "Old attempt.", "details": {"n": 1}},
        )

    @app.get("/http-dict-bad-details")
    async def http_dict_bad_details() -> None:
        raise HTTPException(
            status_code=409, detail={"code": "x_code", "message": "y", "details": "not-a-dict"}
        )

    @app.get("/http-plain-404")
    async def http_plain_404() -> None:
        raise HTTPException(status_code=404)

    @app.get("/http-plain-teapot")
    async def http_plain_teapot() -> None:
        raise HTTPException(status_code=418, detail="teapot")

    @app.get("/http-rate-limited")
    async def http_rate_limited() -> None:
        raise HTTPException(status_code=429, headers={"Retry-After": "5"})

    @app.get("/recursion")
    async def recursion() -> None:
        raise RecursionError("too deep")

    @app.get("/unhandled")
    async def unhandled() -> None:
        raise RuntimeError("boom")


def _chunks(sizes: list[int]) -> AsyncIterator[bytes]:
    async def gen() -> AsyncIterator[bytes]:
        for size in sizes:
            yield b"x" * size

    return gen()


async def _raw_asgi(
    app: FastAPI, scope: dict[str, Any], inbound: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Drive the app with a raw ASGI scope and scripted inbound messages; return what it sent."""
    sent: list[dict[str, Any]] = []
    queue = list(inbound)

    async def receive() -> Message:
        return queue.pop(0) if queue else {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(dict(message))

    await app(scope, receive, send)
    return sent


async def test_streamed_body_over_cap_is_refused_with_413(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path, max_request_body_bytes=100)
    _add_probe_routes(app)
    async with _client(app) as client:
        # Chunked (no Content-Length): the cap is enforced while the body streams in.
        response = await client.post("/echo", content=_chunks([60, 60]))
    assert response.status_code == _PAYLOAD_TOO_LARGE
    assert response.json()["error"]["code"] == "request_too_large"


async def test_streamed_body_under_cap_is_read_in_full(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path, max_request_body_bytes=100)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.post("/echo", content=_chunks([20, 20, 20]))
    assert response.status_code == _OK
    assert response.json() == {"n": 60}


async def test_oversized_declared_body_closes_the_connection(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path, max_request_body_bytes=100)
    async with _client(app) as client:
        response = await client.post("/healthz", content=b"x" * 200)
    assert response.headers["connection"] == "close"


async def test_non_numeric_content_length_is_not_a_declared_length(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path, max_request_body_bytes=100)
    async with _client(app) as client:
        response = await client.get("/healthz", headers={"Content-Length": "abc"})
    assert response.status_code == _OK


async def test_non_http_scope_passes_through_the_edge(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    scope = {"type": "websocket", "path": "/nowhere", "headers": [], "query_string": b""}
    sent = await _raw_asgi(app, scope, [{"type": "websocket.connect"}])
    # No HTTP response was produced by the edge; the router closed the socket instead.
    assert not any(message["type"] == "http.response.start" for message in sent)
    assert any(message["type"] == "websocket.close" for message in sent)


async def test_request_without_host_header_is_refused(
    collective_settings: Factory, tmp_path: Path
) -> None:
    # Only an explicit allow-list refuses a missing Host (the default "*" allows any host).
    app = await _migrated_app(collective_settings, tmp_path, allowed_hosts="collective.example.com")
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/healthz",
        "headers": [],
        "query_string": b"",
        "scheme": "http",
        "server": ("testserver", _DEFAULT_TEST_PORT),
        "client": ("127.0.0.1", 1),
        "root_path": "",
        "http_version": "1.1",
    }
    sent = await _raw_asgi(app, scope, [{"type": "http.request", "body": b"", "more_body": False}])
    assert sent[0]["status"] == _BAD_REQUEST


async def test_host_allow_list_matches_wildcard_suffix_exact_and_bracketed_ipv6(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(
        collective_settings, tmp_path, allowed_hosts="*.example.com,localhost,[::1]"
    )
    async with _client(app) as client:
        suffix = await client.get("/healthz", headers={"Host": "api.example.com:8000"})
        exact = await client.get("/healthz", headers={"Host": "localhost:8000"})
        ipv6 = await client.get("/healthz", headers={"Host": "[::1]:8000"})
        refused = await client.get("/healthz", headers={"Host": "evil.com"})
        bare_suffix = await client.get("/healthz", headers={"Host": "example.com"})
    assert suffix.status_code == _OK
    assert exact.status_code == _OK
    assert ipv6.status_code == _OK
    assert refused.status_code == _BAD_REQUEST
    assert bare_suffix.status_code == _BAD_REQUEST


async def test_html_response_keeps_its_own_policy_headers(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.get("/html")
    assert response.status_code == _OK
    # The default API CSP is only set on non-HTML responses.
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_hsts_is_set_in_prod(collective_settings: Factory) -> None:
    app = create_app(
        collective_settings(
            env="prod",
            database_url="postgresql+asyncpg://user:pw@db.example.com/collective",
            public_base_url="https://collective.example.com",
            allowed_hosts="collective.example.com",
            token_pepper="p" * 32,
            secret_enc_key=Fernet.generate_key().decode(),
            supabase_url="https://hrergvrsimjmcehxdmon.supabase.co",
            supabase_publishable_key="sb_publishable_test_value",
        )
    )
    async with _client(app) as client:
        response = await client.get("/healthz", headers={"Host": "collective.example.com"})
    assert response.status_code == _OK
    assert response.headers["strict-transport-security"] == "max-age=31536000"


async def test_openapi_and_docs_404_in_prod(collective_settings: Factory) -> None:
    app = create_app(
        collective_settings(
            env="prod",
            database_url="postgresql+asyncpg://user:pw@db.example.com/collective",
            public_base_url="https://collective.example.com",
            allowed_hosts="testserver",
            token_pepper="p" * 32,
            secret_enc_key=Fernet.generate_key().decode(),
            supabase_url="https://hrergvrsimjmcehxdmon.supabase.co",
            supabase_publishable_key="sb_publishable_test_value",
        )
    )
    async with _client(app) as client:
        for path in ("/openapi.json", "/docs", "/redoc"):
            response = await client.get(path)
            assert response.status_code == _NOT_FOUND, path


async def test_openapi_served_in_dev(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        response = await client.get("/openapi.json")
    assert response.status_code == _OK
    assert "paths" in response.json()


async def test_short_request_id_is_replaced_by_a_generated_one(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        response = await client.get("/healthz", headers={"X-Request-Id": "short"})
    assert response.headers["x-request-id"].startswith("req_")


async def test_validation_error_is_validation_failed_without_echoing_input(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.get("/typed", params={"n": "abc"})
    assert response.status_code == _UNPROCESSABLE
    error = response.json()["error"]
    assert error["code"] == "validation_failed"
    assert error["message"] == "Request validation failed."
    assert error["details"]["errors"][0]["loc"] == ["query", "n"]
    assert "input" not in error["details"]["errors"][0]


async def test_recursion_error_maps_to_validation_failed(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.get("/recursion")
    assert response.status_code == _UNPROCESSABLE
    assert response.json()["error"]["code"] == "validation_failed"


async def test_unhandled_exception_returns_internal_error_envelope(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=_BASE_URL) as client:
        response = await client.get("/unhandled", headers={"X-Request-Id": "abcdefgh-1234"})
    assert response.status_code == _SERVER_ERROR
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "An unexpected error occurred.",
            "request_id": "abcdefgh-1234",
            "details": {},
        }
    }
    assert response.headers["x-request-id"] == "abcdefgh-1234"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_http_exception_with_code_detail_keeps_code_message_and_details(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.get("/http-dict")
    assert response.status_code == _CONFLICT
    assert response.json()["error"]["code"] == "stale_attempt"
    assert response.json()["error"]["message"] == "Old attempt."
    assert response.json()["error"]["details"] == {"n": 1}


async def test_http_exception_with_non_dict_details_drops_them(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.get("/http-dict-bad-details")
    assert response.json()["error"]["code"] == "x_code"
    assert response.json()["error"]["details"] == {}


async def test_plain_http_exception_uses_status_fallback_codes(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        not_found = await client.get("/http-plain-404")
        teapot = await client.get("/http-plain-teapot")
    assert not_found.json()["error"]["code"] == "not_found"
    assert not_found.json()["error"]["message"] == "Not Found"
    assert teapot.status_code == _TEAPOT
    assert teapot.json()["error"]["code"] == "error"
    assert teapot.json()["error"]["message"] == "teapot"


async def test_http_exception_headers_are_forwarded(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    _add_probe_routes(app)
    async with _client(app) as client:
        response = await client.get("/http-rate-limited")
    assert response.status_code == _TOO_MANY
    assert response.headers["retry-after"] == "5"
    assert response.json()["error"]["code"] == "rate_limited"


async def test_domain_error_headers_are_sent(collective_settings: Factory, tmp_path: Path) -> None:
    app = await _migrated_app(collective_settings, tmp_path)

    async def limited() -> None:
        raise RateLimited(retry_after_seconds=2.1)

    app.add_api_route("/limited", limited)
    async with _client(app) as client:
        response = await client.get("/limited")
    assert response.status_code == _TOO_MANY
    assert response.headers["retry-after"] == "3"
    assert response.json()["error"]["code"] == "rate_limited"


async def test_bare_401_uses_the_registry_code(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)

    async def bare() -> None:
        raise HTTPException(401)

    app.add_api_route("/bare-401", bare)
    async with _client(app) as client:
        response = await client.get("/bare-401")
    assert response.status_code == _UNAUTHORIZED
    assert response.json()["error"]["code"] == "unauthorized"


@pytest.mark.postgres
async def test_healthz_and_readyz_on_postgres(
    collective_settings: Factory, pg_engine: AsyncEngine
) -> None:
    await upgrade_to_head_async(pg_engine)
    url = pg_engine.url.render_as_string(hide_password=False)
    app = create_app(collective_settings(database_url=url))
    async with app.router.lifespan_context(app), _client(app) as client:
        health = await client.get("/healthz")
        ready = await client.get("/readyz")
    assert health.status_code == _OK
    assert ready.status_code == _OK
    assert ready.json() == {"status": "ready"}


async def test_real_startup_refuses_0001_and_closes_resources(
    collective_settings: Factory,
    isolated_auth_engine: AsyncEngine,
) -> None:
    from alembic import command
    from sqlalchemy.engine import Connection

    from agents_collective.migrations import alembic_config, current_revision

    engine = isolated_auth_engine
    async with engine.begin() as conn:

        def initial(connection: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "0001")

        await conn.run_sync(initial)
    assert await current_revision(engine) == "0001"
    app = create_app(collective_settings())
    await app.state.engine.dispose()
    app.state.engine = engine
    pool_before = engine.pool
    owned_http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(500))
    )
    app.state.supabase_auth._client = owned_http_client
    with pytest.raises(SchemaNotAtHead):
        async with app.router.lifespan_context(app):
            pytest.fail("must not yield a ready application at 0001")
    assert app.state.supabase_auth._client is None
    assert owned_http_client.is_closed
    assert engine.pool is not pool_before
    from sqlalchemy.pool import AsyncAdaptedQueuePool

    assert isinstance(engine.pool, AsyncAdaptedQueuePool)
    assert engine.pool.checkedout() == 0


async def test_real_startup_refuses_0002_and_closes_resources(
    collective_settings: Factory, isolated_auth_engine: AsyncEngine
) -> None:
    from alembic import command
    from sqlalchemy.engine import Connection
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.migrations import alembic_config

    engine = isolated_auth_engine
    async with engine.begin() as conn:

        def initial(connection: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "0002")

        await conn.run_sync(initial)
    app = create_app(collective_settings())
    await app.state.engine.dispose()
    app.state.engine = engine
    app.state.sessionmaker = async_sessionmaker(engine)
    app.state.oauth_store.factory = app.state.sessionmaker
    owned_http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(500))
    )
    app.state.supabase_auth._client = owned_http_client
    pool_before = engine.pool
    async with _client(app) as client:
        assert (await client.get("/readyz")).status_code == _NOT_READY
    with pytest.raises(SchemaNotAtHead):
        async with app.router.lifespan_context(app):
            pytest.fail("must not start with schema 0002 behind current head")
    assert owned_http_client.is_closed and app.state.supabase_auth._client is None
    assert engine.pool is not pool_before
    await upgrade_to_head_async(engine)
    next_pool = engine.pool
    async with app.router.lifespan_context(app), _client(app) as client:
        assert (await client.get("/readyz")).status_code == _OK
    assert engine.pool is not next_pool


async def test_oauth_integration_adds_only_reviewed_public_surface(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)

    def inventory(routes: Any) -> set[tuple[str, tuple[str, ...]]]:
        result: set[tuple[str, tuple[str, ...]]] = set()
        for route in routes:
            if hasattr(route, "path"):
                result.add((route.path, tuple(sorted(route.methods or []))))
            else:
                result.update(inventory(route.original_router.routes))
        return result

    # Includes approved shared-task routes and non-OpenAPI routes.
    expected = {
        ("/console/agents/{agent_id}/delete", ("POST",)),
        ("/console/workspaces/{workspace_id}/delete", ("POST",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}/delete", ("POST",)),
        ("/console/privacy", ("GET",)),
        ("/console/privacy/erasure", ("GET",)),
        ("/console/privacy/erasure", ("POST",)),
        ("/console/privacy/erasure/{request_id}/status", ("GET",)),
        ("/console/privacy/exports", ("POST",)),
        ("/console/privacy/exports/{export_id}", ("GET",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}/review-feedback/redact", ("POST",)),
        ("/console/workspaces/{workspace_id}/history", ("GET",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}/history", ("GET",)),
        ("/console/workspaces/{workspace_id}/deleted-history", ("GET",)),
        ("/console/workspaces/{workspace_id}/deleted-history/{task_id}", ("GET",)),
        ("/console/api/task-grants", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/tasks/grant", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/tasks/revoke", ("POST",)),
        ("/console/workspaces/{workspace_id}/tasks", ("GET",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/tasks", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/tasks", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/claim", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/release", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/cancel", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/submit", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/review", ("POST",)),
        ("/openapi.json", ("GET", "HEAD")),
        ("/docs", ("GET", "HEAD")),
        ("/docs/oauth2-redirect", ("GET", "HEAD")),
        ("/redoc", ("GET", "HEAD")),
        ("/v1/me", ("GET",)),
        ("/console/agents", ("GET",)),
        ("/console/api/agent-connections", ("GET",)),
        ("/console/api/agents", ("GET",)),
        ("/console/api/agents", ("POST",)),
        ("/console/api/agents/{agent_id}/disable", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/grant", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/messaging/grant", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/messaging/revoke", ("POST",)),
        ("/console/workspaces", ("GET",)),
        ("/console/workspaces/{workspace_id}", ("GET",)),
        ("/console/api/workspaces", ("GET",)),
        ("/console/api/workspaces", ("POST",)),
        ("/console/api/workspaces/{workspace_id}", ("GET",)),
        ("/console/keys", ("GET",)),
        ("/console/api/api-keys", ("GET",)),
        ("/console/api/api-keys", ("POST",)),
        ("/console/api/api-keys/{key_id}/revoke", ("POST",)),
        ("/", ("GET",)),
        ("/login", ("GET",)),
        ("/auth/google", ("GET",)),
        ("/auth/callback", ("GET",)),
        ("/auth/me", ("GET",)),
        ("/logout", ("POST",)),
        ("/healthz", ("GET",)),
        ("/readyz", ("GET",)),
    }
    methods = ("DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT")
    expected |= {(path, methods) for path in ("/register", "/authorize", "/token", "/revoke")}
    expected |= {
        ("/oauth/consent", ("GET",)),
        ("/oauth/consent", ("POST",)),
        ("/oauth/consent/continue", ("POST",)),
        ("/mcp", ()),
        ("/.well-known/oauth-authorization-server", ("GET", "HEAD", "OPTIONS")),
        ("/.well-known/oauth-protected-resource/mcp", ("GET", "HEAD", "OPTIONS")),
    }
    expected |= {
        ("/console/workspaces/{workspace_id}/invites", ("GET",)),
        ("/console/workspaces/{workspace_id}/members", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/invites", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/invites/{invite_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/members/{member_id}/role", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members/{member_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members/me/note", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/leave", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/transfer-owner", ("POST",)),
        ("/join/_forms.js", ("GET",)),
        ("/console/_workspace-restore.js", ("GET",)),
        ("/console/_assets/{asset_name}", ("GET",)),
        ("/join", ("GET",)),
        ("/join", ("POST",)),
        ("/join/accept", ("POST",)),
        ("/join/cancel", ("POST",)),
        ("/join/{aci_token}", ("GET",)),
    }
    assert inventory(app.routes) == expected
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=app.state.settings.public_base_url,
            follow_redirects=False,
        ) as client,
    ):
        for path, status in (
            ("/authorize", 400),
            ("/token", 405),
            ("/register", 405),
            ("/oauth/consent", 400),
            ("/mcp", 401),
            ("/.well-known/oauth-authorization-server", 200),
            ("/.well-known/oauth-protected-resource/mcp", 200),
            ("/.well-known/oauth-protected-resource", 404),
        ):
            response = await client.get(path)
            assert response.status_code == status, (path, response.text)
            expected_cache = (
                "public, max-age=3600"
                if path == "/.well-known/oauth-protected-resource/mcp"
                else "no-store"
            )
            assert response.headers["cache-control"] == expected_cache


async def test_owned_lifespan_unwinds_sdk_start_failure(
    collective_settings: Factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from contextlib import asynccontextmanager

    app = await _migrated_app(collective_settings, tmp_path)
    before = set(asyncio.all_tasks())

    @asynccontextmanager
    async def fail_sdk(sdk: Any) -> AsyncIterator[None]:
        raise RuntimeError("synthetic SDK startup failure")
        yield  # pragma: no cover

    monkeypatch.setattr(app.state.mcp_sdk_app.router, "lifespan_context", fail_sdk)
    with pytest.raises(RuntimeError, match="synthetic SDK startup failure"):
        async with app.router.lifespan_context(app):
            pytest.fail("must not yield after SDK startup failure")
    assert not [task for task in set(asyncio.all_tasks()) - before if not task.done()]
    assert app.state.supabase_auth._client is None


async def test_owned_scheduled_pending_cleanup_batches(
    collective_settings: Factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from datetime import timedelta

    from sqlalchemy import func, insert, select

    from agents_collective.auth import routes
    from agents_collective.db import utcnow
    from agents_collective.models import OAuthClient, OAuthClientActivity, OAuthPendingAuthorization

    app = await _migrated_app(collective_settings, tmp_path)
    queue: asyncio.Queue[None] = asyncio.Queue()
    done: asyncio.Queue[None] = asyncio.Queue()
    original_sleep = asyncio.sleep
    original_cleanup = routes._cleanup

    async def sleep(seconds: float) -> None:
        if seconds == 60:  # noqa: PLR2004 (scheduled interval)
            await queue.get()
        else:
            await original_sleep(seconds)

    async def cleanup(store: Any) -> None:
        await original_cleanup(store)
        done.put_nowait(None)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    monkeypatch.setattr(routes, "_cleanup", cleanup)
    async with app.router.lifespan_context(app):
        await done.get()  # startup
        now = utcnow()
        old = now - timedelta(days=31)
        async with app.state.sessionmaker.begin() as db:
            await db.execute(
                insert(OAuthClient),
                [
                    dict(client_id=f"pending-only-{n}", client_metadata={}, created_at=old)
                    for n in range(71)
                ],
            )
            await db.execute(
                insert(OAuthClientActivity),
                [
                    dict(
                        client_id=f"pending-only-{n}",
                        created_at=old,
                        idle_expires_at=old + timedelta(days=30),
                    )
                    for n in range(71)
                ],
            )
            await db.execute(
                insert(OAuthPendingAuthorization),
                [
                    dict(
                        id=f"pending-only-{n}",
                        handle_hash=f"{n:064x}",
                        client_id=f"pending-only-{n}",
                        redirect_uri="https://client.example/cb",
                        redirect_uri_provided_explicitly=False,
                        resource=app.state.settings.public_base_url + "/mcp",
                        scope="collective",
                        code_challenge="A" * 43,
                        created_at=now - timedelta(seconds=300),
                        expires_at=now + timedelta(seconds=300)
                        if n == 70  # noqa: PLR2004 (one live pending fixture)
                        else now - timedelta(seconds=1),
                    )
                    for n in range(71)
                ],
            )
        for remaining in (21, 1):
            queue.put_nowait(None)
            await asyncio.wait_for(done.get(), 3)
            async with app.state.sessionmaker() as db:
                assert (
                    await db.scalar(select(func.count()).select_from(OAuthPendingAuthorization))
                    == remaining
                )
                assert await db.scalar(select(func.count()).select_from(OAuthClient)) == remaining
    assert not [
        t
        for t in asyncio.all_tasks()
        if t.get_name() in {"collective-oauth-cleanup", "collective-lifespan"} and not t.done()
    ]
