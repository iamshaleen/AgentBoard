"""Raw public registration and resolved-network rate policy through full composition."""

# ruff: noqa: F811, PLR2004 (shared fixtures and exact protocol status assertions)
from __future__ import annotations

from typing import Any

import pytest
from starlette.requests import Request

from agents_collective.security.buckets import InMemoryBucketStore, RateLimitExceeded
from agents_collective.security.rate_limit import Limiter
from tests_collective.test_oauth_consent import Harness
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401


@pytest.mark.parametrize(
    "body",
    [
        b"{}",
        b'{"token_endpoint_auth_method":"none","token_endpoint_auth_method":"none"}',
        b'{"token_endpoint_auth_method":"none","redirect_uris":[NaN]}',
        b"[]",
        b"\xff",
        b'{"token_endpoint_auth_method":"none","redirect_uris":["https://EXAMPLE.com/cb"]}',
        b'{"token_endpoint_auth_method":"none","client_secret":""}',
        b'{"token_endpoint_auth_method":"none","redirect_uris":["https://client.example/cb"],"grant_types":["refresh_token"]}',
    ],
)
async def test_raw_dcr_fixed_rejection(mounted_flow: Harness, body: bytes) -> None:
    async with mounted_flow.browser() as b:
        response = await b.post(
            "/register", content=body, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_client_metadata"
        assert response.json()["error_description"] == "OAuth request could not be completed."
        assert response.headers["cache-control"] == "no-store"


async def test_dcr_body_rate_methods_and_origin(mounted_flow: Harness) -> None:
    h = mounted_flow
    async with h.browser() as b:
        assert (
            await b.post(
                "/register", content=b" " * 16385, headers={"Content-Type": "application/json"}
            )
        ).status_code == 413
        assert (await b.get("/register")).status_code == 405
        assert (
            await b.post("/register", headers={"Origin": "https://evil.example"}, json={})
        ).status_code == 403
        for _ in range(7):
            assert (await b.post("/register", json={})).status_code == 400
        limited = await b.post("/register", json={})
        assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
        assert (await b.post("/token", data={})).status_code == 400
        assert (await b.post("/revoke", data={})).status_code == 400


@pytest.mark.parametrize(
    "addresses",
    [("192.0.2.1", "192.0.2.200", "192.0.3.1"), ("2001:db8::1", "2001:db8::ff", "2001:db8:0:1::1")],
)
async def test_network_aggregation_and_bucket_protection(
    key_settings: Any, addresses: tuple[str, str, str]
) -> None:
    limiter = Limiter(InMemoryBucketStore(max_buckets=2))
    settings = key_settings.model_copy(update={"rl_oauth_register_per_hour": 1})

    def request(ip: str) -> Request:
        return Request({"type": "http", "client": (ip, 1), "headers": []})

    limiter.check_oauth(request(addresses[0]), "register", settings)
    with pytest.raises(RateLimitExceeded):
        limiter.check_oauth(request(addresses[1]), "register", settings)
    for n in range(5):
        limiter.store.consume(f"unprotected:{n}", capacity=1, refill_per_second=0, now=0)
    with pytest.raises(RateLimitExceeded):
        limiter.check_oauth(request(addresses[0]), "register", settings)
    limiter.check_oauth(request(addresses[2]), "register", settings)


async def test_actual_sdk_registration_validation_and_store_faults_are_fixed(
    mounted_flow: Harness, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import json

    from mcp.shared.auth import OAuthClientMetadata
    from sqlalchemy import event, func, select

    from agents_collective.models import OAuthClient

    h = mounted_flow
    canary = "arbitrary-private-registration-sentinel"
    valid = {
        "token_endpoint_auth_method": "none",
        "application_type": "native",
        "redirect_uris": ["https://client.example/cb"],
    }
    original = OAuthClientMetadata.model_validate_json

    def malformed(cls: type[Any], /, data: Any, **kwargs: Any) -> Any:
        return original(json.dumps({"redirect_uris": [{"opaque": canary}]}))

    async with h.browser() as b:
        with monkeypatch.context() as patch:
            patch.setattr(OAuthClientMetadata, "model_validate_json", classmethod(malformed))
            response = await b.post("/register", json=valid)
            assert response.status_code == 400
            assert canary not in response.text + caplog.text
        async with h.factory() as db:
            before = await db.scalar(select(func.count()).select_from(OAuthClient))

        def fault(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
            if statement.lower().startswith("insert into ac_oauth_clients"):
                raise OSError(canary)

        event.listen(h.app.state.engine.sync_engine, "after_cursor_execute", fault)
        try:
            response = await b.post("/register", json=valid)
        finally:
            event.remove(h.app.state.engine.sync_engine, "after_cursor_execute", fault)
        assert (
            response.status_code == 503 and response.json()["error"] == "registration_unavailable"
        )
        assert canary not in response.text + caplog.text
        async with h.factory() as db:
            assert await db.scalar(select(func.count()).select_from(OAuthClient)) == before
