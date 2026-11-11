"""Local SDK HTTP composition. Raw guards precede lossy header/form parsing."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any, Literal, cast

from mcp.server.auth.handlers.revoke import RevocationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import AuthorizeError, TokenError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.datastructures import FormData
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from agents_collective.auth.authorization_http import _redirect_shape, strict_urlencoded
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.oauth_token_provider import LocalOAuthTokenProvider, RawTokenInput
from agents_collective.auth.oauth_tokens import SWEEP_SECONDS, OAuthTokenStore, TokenCapacityError
from agents_collective.config import CollectiveSettings

_MAX_BYTES = 8192
_ERROR_STATUS = 400
_ERRORS = frozenset(
    {
        "invalid_request",
        "invalid_client",
        "invalid_grant",
        "unauthorized_client",
        "unsupported_grant_type",
        "invalid_scope",
        "invalid_target",
        "server_error",
        "temporarily_unavailable",
    }
)
_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache"}
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}\Z")


def _error(error: str, status: int = 400) -> JSONResponse:
    return JSONResponse(
        {"error": error, "error_description": "OAuth request could not be completed."},
        status_code=status,
        headers=_HEADERS,
    )


async def _raw(
    request: Request, store: OAuthTokenStore, *, purpose: Literal["token", "revoke"]
) -> dict[str, str]:
    headers = request.scope.get("headers", [])
    content_types = [value for key, value in headers if key.lower() == b"content-type"]
    if (
        request.method != "POST"
        or request.scope.get("query_string", b"")
        or any(key.lower() == b"authorization" for key, _ in headers)
        or len(content_types) != 1
        or content_types[0].lower()
        not in (
            b"application/x-www-form-urlencoded",
            b"application/x-www-form-urlencoded; charset=utf-8",
        )
    ):
        raise TokenError("invalid_request", "Invalid request.")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > _MAX_BYTES:
            raise TokenError("invalid_request", "Invalid request.")
    request._body = bytes(body)
    params = strict_urlencoded(request._body)
    if not params.get("client_id") or "client_secret" in params:
        raise TokenError("invalid_request", "Invalid request.")
    registry = OAuthClientRegistry(store.factory)
    client = await (
        registry.get_retained_client_for_revocation(params["client_id"])
        if purpose == "revoke"
        else registry.get_client(params["client_id"])
    )
    if (
        client is None
        or client.token_endpoint_auth_method != "none"  # noqa: S105 (OAuth protocol literal)
        or client.client_secret is not None
    ):
        raise TokenError("invalid_client", "Invalid client.")
    return params


async def validate_raw_token_request(request: Request, store: OAuthTokenStore) -> RawTokenInput:
    p = await _raw(request, store, purpose="token")
    grant = p.get("grant_type")
    if grant not in ("authorization_code", "refresh_token"):
        raise TokenError("unsupported_grant_type", "Invalid grant type.")
    allowed = {"client_id", "grant_type", "resource", "scope"}
    allowed |= (
        {"code", "code_verifier", "redirect_uri"}
        if grant == "authorization_code"
        else {"refresh_token"}
    )
    if (
        set(p) - allowed
        or p.get("resource") != store.settings.public_base_url + "/mcp"
        or p.get("scope", "collective") != "collective"
    ):
        raise TokenError("invalid_request", "Invalid request.")
    if grant == "authorization_code":
        if not p.get("code") or not _VERIFIER.fullmatch(p.get("code_verifier", "")):
            raise TokenError("invalid_request", "Invalid request.")
        if "redirect_uri" in p:
            if not p["redirect_uri"]:
                raise TokenError("invalid_request", "Invalid request.")
            _redirect_shape(p["redirect_uri"])
    elif not p.get("refresh_token"):
        raise TokenError("invalid_request", "Invalid request.")
    return RawTokenInput(
        purpose="token",
        client_id=p["client_id"],
        grant_type=grant,
        code=p.get("code", ""),
        code_verifier=p.get("code_verifier", ""),
        redirect_uri=p.get("redirect_uri"),
        resource=p["resource"],
        token=p.get("refresh_token", ""),
    )


async def validate_raw_revocation_request(
    request: Request, store: OAuthTokenStore
) -> RawTokenInput:
    p = await _raw(request, store, purpose="revoke")
    if (
        set(p) - {"token", "client_id", "token_type_hint"}
        or not p.get("token")
        or (
            "token_type_hint" in p and p["token_type_hint"] not in ("access_token", "refresh_token")
        )
    ):
        raise TokenError("invalid_request", "Invalid request.")
    # Required nullable SDK field, never supplied by caller; unchanged raw body remains cached.
    form = await request.form()
    request._form = FormData(cast(Any, [*form.multi_items(), ("client_secret", None)]))
    return RawTokenInput(purpose="revoke", client_id=p["client_id"], token=p["token"])


async def _endpoint(request: Request, store: OAuthTokenStore, *, revoke: bool) -> Response:
    try:
        raw = await (
            validate_raw_revocation_request(request, store)
            if revoke
            else validate_raw_token_request(request, store)
        )
        provider = LocalOAuthTokenProvider(store, raw)
        # SDK protocol is structural; this composition exposes only token/revoke callbacks.
        sdk_provider = cast(Any, provider)
        authenticator = ClientAuthenticator(sdk_provider)
        response = await (
            RevocationHandler(sdk_provider, authenticator).handle(request)
            if revoke
            else TokenHandler(sdk_provider, authenticator).handle(request)
        )
        if response.status_code >= _ERROR_STATUS:
            payload = json.loads(bytes(cast(Any, response).body))
            error = payload.get("error", "invalid_request")
            return _error(error if error in _ERRORS else "invalid_request", response.status_code)
        request.state.collective_audited = True
        response.headers.update(_HEADERS)
        return response
    except TokenCapacityError:
        return _error("temporarily_unavailable", 503)
    except (TokenError, AuthorizeError) as error:
        return _error(error.error if error.error in _ERRORS else "invalid_request")
    except Exception:  # noqa: S110 (never render opaque exceptions)
        # Actual SDK token/revoke handlers do not log; contain opaque failures here.
        pass
    return _error("server_error", 503)


async def token_endpoint(request: Request, store: OAuthTokenStore) -> Response:
    return await _endpoint(request, store, revoke=False)


async def revoke_endpoint(request: Request, store: OAuthTokenStore) -> Response:
    return await _endpoint(request, store, revoke=True)


def create_local_token_routes(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: CollectiveSettings,
    *,
    store: OAuthTokenStore | None = None,
) -> list[Route]:
    shared_store = store if store is not None else OAuthTokenStore(sessionmaker, settings)

    async def token(request: Request) -> Response:
        return await token_endpoint(request, shared_store)

    async def revoke(request: Request) -> Response:
        return await revoke_endpoint(request, shared_store)

    return [
        Route(
            "/token", token, methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]
        ),
        Route(
            "/revoke", revoke, methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]
        ),
    ]


@asynccontextmanager
async def local_token_lifespan(store: OAuthTokenStore) -> AsyncIterator[None]:
    await asyncio.wait_for(store.sweep(), timeout=10)

    async def sweep_loop() -> None:
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            try:
                await asyncio.wait_for(store.sweep(), timeout=10)
            except Exception:  # noqa: S112 (never render opaque exceptions)
                # Grace acceptance never relies on physical ciphertext clearing.
                continue

    task = asyncio.create_task(sweep_loop(), name="collective-oauth-sweep")
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def validate_raw_bearer_request(request: Request) -> bool:
    headers = [
        value for key, value in request.scope.get("headers", []) if key.lower() == b"authorization"
    ]
    return len(headers) == 1 and re.fullmatch(rb"Bearer [A-Za-z0-9_-]+", headers[0]) is not None
