"""Supabase PKCE REST contract, response caps and Google identity verification."""

# ruff: noqa: PLR2004  (response call-count assertion)

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet

from agents_collective.auth.supabase import AuthFailure, SupabaseAuthClient
from agents_collective.config import CollectiveSettings

_PROJECT = "https://hrergvrsimjmcehxdmon.supabase.co"
_SUBJECT = str(uuid.uuid4())


def _settings() -> CollectiveSettings:
    return CollectiveSettings(
        _env_file=None,
        supabase_url=_PROJECT,
        supabase_publishable_key="sb_publishable_fake_test_key",
        token_pepper="p" * 32,
        secret_enc_key=Fernet.generate_key().decode(),
    )


def _verified_user(**overrides: object) -> dict[str, object]:
    user: dict[str, object] = {
        "id": _SUBJECT,
        "email": "person@example.test",
        "email_confirmed_at": "2026-01-01T00:00:00Z",
        "is_anonymous": False,
        "app_metadata": {"provider": "google"},
        "user_metadata": {"full_name": "<Person>\n"},
        "identities": [{"provider": "google"}],
    }
    user.update(overrides)
    return user


async def test_authorize_url_uses_fixed_callback_and_lowercase_s256() -> None:
    auth = SupabaseAuthClient(
        _settings(),
        transport=httpx.MockTransport(lambda request: pytest.fail("unexpected request")),
    )
    url = httpx.URL(auth.authorize_url("v" * 64))
    params = dict(url.params)
    assert str(url.copy_with(query=None)) == f"{_PROJECT}/auth/v1/authorize"
    assert params["provider"] == "google"
    assert params["code_challenge_method"] == "s256"
    assert (
        params["redirect_to"]
        == f"{_PROJECT}".replace(
            "https://hrergvrsimjmcehxdmon.supabase.co", "http://127.0.0.1:8000"
        )
        + "/auth/callback"
    )
    assert "flow" not in params and "state" not in params and "apikey" not in params
    await auth.close()


async def test_exchange_posts_verified_pkce_contract_then_get_user() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/token"):
            assert request.url.params["grant_type"] == "pkce"
            assert request.headers["apikey"] == "sb_publishable_fake_test_key"
            assert request.headers.get("authorization") is None
            assert json.loads(request.content) == {
                "auth_code": "synthetic-code",
                "code_verifier": "v" * 64,
            }
            return httpx.Response(
                201,
                json={
                    "access_token": "access-secret",
                    "refresh_token": "refresh-secret",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "user": {"id": _SUBJECT},
                },
            )
        assert request.url.path.endswith("/user")
        assert request.headers["authorization"] == "Bearer access-secret"
        assert request.headers["apikey"] == "sb_publishable_fake_test_key"
        return httpx.Response(200, json=_verified_user())

    auth = SupabaseAuthClient(_settings(), transport=httpx.MockTransport(handler))
    access = await auth.exchange_code("synthetic-code", "v" * 64)
    identity = await auth.get_user(access)
    assert access == "access-secret"
    assert identity["id"] == _SUBJECT
    assert identity["issuer"] == f"{_PROJECT}/auth/v1"
    assert identity["email"] == "person@example.test"
    assert identity["display_name"] == "<Person>"
    assert len(calls) == 2
    await auth.close()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"location": "https://evil.test/?secret=synthetic"}),
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, content=b"{" + b" " * (64 * 1024) + b"}"),
    ],
)
async def test_exchange_rejects_redirect_invalid_json_and_oversize(
    response: httpx.Response,
    caplog: pytest.LogCaptureFixture,
) -> None:
    auth = SupabaseAuthClient(_settings(), transport=httpx.MockTransport(lambda request: response))
    with caplog.at_level(logging.INFO, logger="httpx"), pytest.raises(AuthFailure) as error:
        await auth.exchange_code("synthetic-code", "v" * 64)
    assert error.value.status_code == response.status_code
    for secret in ("synthetic", "fake_test_key", "Location"):
        assert secret not in caplog.text
    await auth.close()


async def test_exchange_timeout_fails_closed() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("synthetic timeout")

    auth = SupabaseAuthClient(_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AuthFailure, match="transport failed") as error:
        await auth.exchange_code("synthetic-code", "v" * 64)
    assert error.value.status_code is None
    await auth.close()


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": "not-a-uuid"},
        {"is_anonymous": True},
        {"is_anonymous": None},
        {"email_confirmed_at": None},
        {"app_metadata": {"provider": "github"}},
        {"identities": [{"provider": "google"}, {"provider": "github"}]},
        {"identities": [{"provider": "google"}, "malformed"]},
    ],
)
async def test_user_verification_rejects_bad_or_unapproved_identity(
    overrides: dict[str, object],
) -> None:
    auth = SupabaseAuthClient(
        _settings(),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=_verified_user(**overrides))
        ),
    )
    with pytest.raises(AuthFailure):
        await auth.get_user("synthetic-access-token")
    await auth.close()


async def test_success_status_accepts_200_and_201_only_with_valid_schema() -> None:
    body = {
        "access_token": "access-secret",
        "refresh_token": "refresh-secret",
        "token_type": "bearer",
        "expires_in": 1,
        "user": {"id": _SUBJECT},
    }
    for status in (200, 201):
        auth = SupabaseAuthClient(
            _settings(),
            transport=httpx.MockTransport(lambda request, s=status: httpx.Response(s, json=body)),
        )
        assert await auth.exchange_code("synthetic-code", "v" * 64) == "access-secret"
        await auth.close()


@pytest.mark.parametrize(
    "overrides",
    [
        {"expires_in": True},
        {"expires_in": False},
        {"expires_in": 1.5},
        {"expires_in": 0},
        {"expires_in": "3600"},
        {"user": {}},
        {"user": {"id": "bad"}},
        {"user": None},
        {"access_token": ""},
        {"refresh_token": None},
        {"token_type": "basic"},
    ],
)
async def test_exchange_rejects_independently_malformed_fields(
    overrides: dict[str, object],
) -> None:
    body = {
        "access_token": "opaque-access-fixture",
        "refresh_token": "opaque-refresh-fixture",
        "token_type": "bearer",
        "expires_in": 3600,
        "user": {"id": _SUBJECT},
    }
    body.update(overrides)
    auth = SupabaseAuthClient(
        _settings(), transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    )
    try:
        with pytest.raises(AuthFailure):
            await auth.exchange_code("fixture-code", "v" * 64)
    finally:
        await auth.close()


@pytest.mark.parametrize(
    "overrides",
    [
        {"email_confirmed_at": "not-a-date"},
        {"email_confirmed_at": "2026-01-01"},
        {"email_confirmed_at": "2026-01-01T00:00:00"},
        {"identities": [{"provider": []}]},
        {"identities": [{"provider": {}}]},
    ],
)
async def test_user_rejects_malformed_confirmation_and_provider(
    overrides: dict[str, object],
) -> None:
    auth = SupabaseAuthClient(
        _settings(),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=_verified_user(**overrides))
        ),
    )
    try:
        with pytest.raises(AuthFailure):
            await auth.get_user("opaque-access-fixture")
    finally:
        await auth.close()


@pytest.mark.parametrize(
    "stamp",
    ["2026-01-01T00:00:00Z", "2026-01-01T00:00:00.123456Z", "2026-01-01T05:30:00.123456789+05:30"],
)
async def test_real_rest_optional_fields_and_timestamp_variants(stamp: str) -> None:
    user = _verified_user(
        email=None,
        email_confirmed_at=stamp,
        user_metadata=None,
        phone="",
        factors=[],
        unknown_future_field={"any": True},
    )
    body = {
        "access_token": "opaque-access-fixture",
        "refresh_token": "opaque-refresh-fixture",
        "token_type": "Bearer",
        "expires_in": 3600,
        "user": {"id": _SUBJECT},
        "provider_token": None,
        "extra": {"future": True},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json=body if request.url.path.endswith("/token") else user)

    auth = SupabaseAuthClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        token = await auth.exchange_code("fixture-code", "v" * 64)
        verified = await auth.get_user(token)
        assert verified["id"] == _SUBJECT
        assert verified["email"] is None and verified["display_name"] is None
    finally:
        await auth.close()


@pytest.mark.parametrize(
    "field", ["access_token", "refresh_token", "token_type", "expires_in", "user"]
)
@pytest.mark.parametrize("invalid", ["missing", "null", "wrong_type"])
async def test_exchange_required_field_contract(field: str, invalid: str) -> None:
    body: dict[str, object] = {
        "access_token": "opaque-access-fixture",
        "refresh_token": "opaque-refresh-fixture",
        "token_type": "bearer",
        "expires_in": 3600,
        "user": {"id": _SUBJECT},
    }
    if invalid == "missing":
        body.pop(field)
    else:
        body[field] = None if invalid == "null" else []
    auth = SupabaseAuthClient(
        _settings(), transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    )
    try:
        with pytest.raises(AuthFailure, match="invalid token response"):
            await auth.exchange_code("fixture-code", "v" * 64)
    finally:
        await auth.close()


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
@pytest.mark.parametrize("status", [302, 502])
async def test_real_httpcore_redirect_headers_do_not_leak(level: str, status: int) -> None:
    import io

    import httpcore

    from agents_collective.logging import configure_logging

    class Stream(httpcore.AsyncNetworkStream):
        def __init__(self) -> None:
            self.payload = (
                f"HTTP/1.1 {status} Failure\r\n".encode()
                + b"Content-Length: 0\r\nConnection: close\r\n"
                b"Location: https://example.test/private-location-fixture\r\n"
                b"Set-Cookie: opaque-cookie-fixture\r\n\r\n"
            )

        async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:  # noqa: ASYNC109 (HTTPcore protocol)
            data, self.payload = self.payload[:max_bytes], self.payload[max_bytes:]
            return data

        async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109 (HTTPcore protocol)
            pass

        async def aclose(self) -> None:
            pass

        async def start_tls(
            self,
            ssl_context: object,
            server_hostname: str | None = None,
            timeout: float | None = None,  # noqa: ASYNC109 (HTTPcore protocol)
        ) -> Stream:
            return self

    class Backend(httpcore.AsyncNetworkBackend):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,  # noqa: ASYNC109 (HTTPcore protocol)
            local_address: str | None = None,
            socket_options: Any = None,
        ) -> Stream:
            return Stream()

    transport = httpx.AsyncHTTPTransport(trust_env=False)
    transport._pool = httpcore.AsyncConnectionPool(network_backend=Backend())
    client = httpx.AsyncClient(transport=transport, trust_env=False)
    auth = SupabaseAuthClient(_settings(), client=client)
    configure_logging(level)
    output = io.StringIO()
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(output)
    try:
        with pytest.raises(AuthFailure) as caught:
            await auth.exchange_code("fixture-code", "v" * 64)
        logging.getLogger("agents_collective.auth").warning(
            "upstream_failure", extra={"status_code": caught.value.status_code}
        )
        serialized = output.getvalue()
        assert "opaque-cookie-fixture" not in serialized
        assert "private-location-fixture" not in serialized
        assert json.loads(serialized.splitlines()[-1])["status_code"] == status
    finally:
        await auth.close()
