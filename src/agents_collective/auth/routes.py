"""Configured-origin AS composition and one bounded cleanup owner."""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.provider import AuthorizeError
from mcp.server.auth.routes import build_metadata, create_protected_resource_routes
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from pydantic import AnyHttpUrl, AnyUrl
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from agents_collective.auth.authorization import OAuthAuthorizationRequests
from agents_collective.auth.authorization_http import validate_raw_authorization_request
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.consent import (
    OAuthConsentFlow,
    consent_router,
    read_browser_security_inputs,
)
from agents_collective.auth.oauth_provider import CollectiveOAuthProvider
from agents_collective.auth.oauth_token_http import _error, revoke_endpoint, token_endpoint
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.registration_http import registration_endpoint
from agents_collective.auth.sessions import _lock_admission
from agents_collective.db import utcnow
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.rate_limit import Limiter
from agents_collective.services.audit_service import SYSTEM_ACTIONS, AuditAttempt

_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]


async def authorize_endpoint(request: Request, store: OAuthTokenStore) -> Response:
    if request.method not in ("GET", "POST"):
        rejected = _error("invalid_request", 405)
        rejected.headers["Allow"] = "GET, POST"
        return rejected
    try:
        raw = await validate_raw_authorization_request(request)
        # No cookie/origin ambiguity is allowed to cross into the browser flow.
        inputs = read_browser_security_inputs(request)
        if inputs.origin is not None and inputs.origin != store.settings.public_base_url:
            raise ValueError
        if "redirect_uri" in raw and str(AnyUrl(raw["redirect_uri"])) != raw["redirect_uri"]:
            raise ValueError
        provider = CollectiveOAuthProvider(store, raw)
        response = await AuthorizationHandler(cast(Any, provider)).handle(request)
        if response.status_code >= HTTPStatus.BAD_REQUEST:
            return _error("invalid_request", response.status_code)
        request.state.collective_audited = True
        return response
    except (AuthorizeError, ValueError):
        return _error("invalid_request")
    except Exception:
        return _error("temporarily_unavailable", 503)


def mount_auth(app: FastAPI, store: OAuthTokenStore) -> None:
    settings = store.settings
    issuer = settings.public_base_url
    resource = issuer + "/mcp"
    app.state.oauth_store = store
    app.state.oauth_consent_flow = OAuthConsentFlow(store.factory, settings)
    app.include_router(consent_router)
    limiter = Limiter()
    app.state.oauth_limiter = limiter

    def endpoint(action: str) -> Any:
        async def guarded(request: Request) -> Response:
            try:
                limiter.check_oauth(request, action, settings)
            except RateLimitExceeded as error:
                response = _error("temporarily_unavailable", 429)
                response.headers["Retry-After"] = str(math.ceil(error.retry_after_seconds))
                return response
            if action != "authorize" and request.method != "POST":
                response = _error("invalid_request", 405)
                response.headers["Allow"] = "POST"
                return response
            if action == "authorize":
                return await authorize_endpoint(request, store)
            if action == "register":
                return await registration_endpoint(request, store)
            if action == "token":
                return await token_endpoint(request, store)
            return await revoke_endpoint(request, store)

        return guarded

    for action in ("register", "authorize", "token", "revoke"):
        app.router.routes.append(Route("/" + action, endpoint(action), methods=_METHODS))
    metadata = build_metadata(
        AnyHttpUrl(issuer),
        None,
        ClientRegistrationOptions(
            enabled=True, valid_scopes=["collective"], default_scopes=["collective"]
        ),
        RevocationOptions(enabled=True),
        supports_identity_assertion=False,
    ).model_dump(mode="json", exclude_none=True)
    metadata.update(
        issuer=issuer,
        token_endpoint_auth_methods_supported=["none"],
        revocation_endpoint_auth_methods_supported=["none"],
    )

    async def discovery(request: Request) -> Response:
        if request.method == "OPTIONS":
            return Response(
                status_code=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, OPTIONS",
                },
            )
        return JSONResponse(metadata, headers={"Access-Control-Allow-Origin": "*"})

    app.router.routes.append(
        Route("/.well-known/oauth-authorization-server", discovery, methods=["GET", "OPTIONS"])
    )
    protected = create_protected_resource_routes(
        AnyHttpUrl(resource), [AnyHttpUrl(issuer)], scopes_supported=["collective"]
    )
    # SDK AnyHttpUrl serializes an empty issuer path with '/'; this configured origin has none.
    original = protected[0].app

    async def exact_metadata(scope: Any, receive: Any, send: Any) -> None:
        async def exact_send(message: Any) -> None:
            if message["type"] == "http.response.body" and message.get("body"):
                value = json.loads(message["body"])
                value["authorization_servers"] = [issuer]
                body = json.dumps(value).encode()
                message = {**message, "body": body}
            elif message["type"] == "http.response.start":
                message = {
                    **message,
                    "headers": [
                        (k, v) for k, v in message.get("headers", []) if k != b"content-length"
                    ],
                }
            await send(message)

        await original(scope, receive, exact_send)

    protected[0].app = exact_metadata
    app.router.routes.extend(protected)


async def _cleanup(store: OAuthTokenStore) -> None:
    from agents_collective.services.privacy_service import cleanup_exports

    await store.sweep()
    # Separate service transactions retain admission-first ordering and bounded budgets.
    async with store.factory() as db, db.begin():
        await _lock_admission(db)
        await OAuthConsentFlow.cleanup_terminal_in_transaction(db, utcnow(), "", "")
    async with store.factory() as db, db.begin():
        await _lock_admission(db)
        now = utcnow()
        await OAuthAuthorizationRequests.sweep_expired_pending_in_transaction(db, now)
        await OAuthClientRegistry.sweep_in_transaction(db, now)
        await cleanup_exports(db, now)
        AuditAttempt(SYSTEM_ACTIONS["oauth_cleanup"], "system").success(db)


@asynccontextmanager
async def oauth_lifespan(store: OAuthTokenStore) -> AsyncIterator[None]:
    await asyncio.wait_for(_cleanup(store), timeout=10)

    async def loop() -> None:
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.wait_for(_cleanup(store), timeout=10)
            except Exception:
                await AuditAttempt(SYSTEM_ACTIONS["oauth_cleanup"], "system").failed(
                    store.factory, denied=False, required=False
                )

    task = asyncio.create_task(loop(), name="collective-oauth-cleanup")
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
