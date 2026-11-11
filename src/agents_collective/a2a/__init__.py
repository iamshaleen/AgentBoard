"""Official SDK JSON-RPC mount with the existing credential and edge boundaries."""

from __future__ import annotations

import json
from typing import Any

from a2a.server.context import ServerCallContext
from a2a.server.routes.common import ServerCallContextBuilder
from a2a.server.routes.fastapi_routes import add_a2a_routes_to_fastapi
from a2a.server.routes.jsonrpc_dispatcher import JsonRpcDispatcher
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes
from a2a.types import GetExtendedAgentCardRequest
from a2a.utils.errors import InvalidParamsError
from a2a.utils.proto_utils import validate_proto_required_fields
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from google.protobuf.json_format import MessageToDict, ParseDict, ParseError
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agents_collective.a2a.card import public_card
from agents_collective.a2a.handler import CollectiveRequestHandler
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.principal import reject_query_credentials
from agents_collective.errors import CollectiveError, RateLimited, Unauthorized
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.services.audit_service import AuditAttempt

_MAX_BEARER = 256
_AUTH_PARTS = 2


class _ContextBuilder(ServerCallContextBuilder):
    def build(self, request: Request) -> ServerCallContext:
        return ServerCallContext(
            state={
                "api_key": request.scope["a2a_api_key"],
                "errors": request.scope["a2a_errors"],
                "audit_dispatch": request.scope["a2a_audit_dispatch"],
                "headers": {"a2a-version": request.headers["a2a-version"]},
            }
        )


class _Boundary:
    def __init__(self, app: ASGIApp, host: FastAPI) -> None:
        self.app, self.host = app, host

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:  # noqa: PLR0912, PLR0915
        request = Request(scope, receive)
        settings = self.host.state.settings
        try:
            reject_query_credentials(request)
            # Throttle every direct POST before bearer parsing or SDK dispatch, including cards.
            self.host.state.api_limiter.check_api_auth(request, settings)
            headers = scope.get("headers", [])
            for name in (b"authorization", b"content-type", b"a2a-version", b"host"):
                if len([v for k, v in headers if k.lower() == name]) != 1:
                    raise Unauthorized()
            if request.headers.getlist("origin") not in ([], [settings.public_base_url]):
                raise Unauthorized()
            values = request.headers.getlist("authorization")
            parts = values[0].split(" ")
            if (
                len(values[0]) > _MAX_BEARER
                or len(parts) != _AUTH_PARTS
                or parts[0].lower() != "bearer"
                or not parts[1].startswith("ac_")
            ):
                raise Unauthorized()
            scope["a2a_api_key"] = parts[1]
            scope["a2a_errors"] = []
            scope["a2a_audit_dispatch"] = [False]
        except RateLimitExceeded as exc:
            error: CollectiveError = RateLimited(retry_after_seconds=exc.retry_after_seconds)
        except CollectiveError as exc:
            error = exc
        else:
            # SDK parser failures can echo input in message/data. Preserve only codes and IDs.
            start: Message | None = None
            body = bytearray()

            async def buffer(message: Message) -> None:
                nonlocal start
                if message["type"] == "http.response.start":
                    start = message
                elif message["type"] == "http.response.body":
                    body.extend(message.get("body", b""))
                    if len(body) > 2 * 1024 * 1024:
                        raise RuntimeError("A2A response limit")

            raw = await request.body()
            try:
                envelope = json.loads(raw)
                model = (
                    JsonRpcDispatcher.METHOD_TO_MODEL.get(str(envelope.get("method", "")))
                    if isinstance(envelope, dict)
                    else None
                )
                if model is not None:
                    validate_proto_required_fields(
                        ParseDict(envelope.get("params", {}), model(), ignore_unknown_fields=False)
                    )
            except (ValueError, ParseError, TypeError, AttributeError, InvalidParamsError):
                await AuditAttempt("a2a.transport", "a2a").failed(
                    self.host.state.oauth_store.factory, denied=True, required=False
                )
                scope.setdefault("state", {})["collective_audited"] = True
                await JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32602, "message": "A2A request failed"},
                    }
                )(scope, receive, send)
                return
            if isinstance(envelope, dict) and envelope.get("method") in {
                "SendStreamingMessage",
                "SubscribeToTask",
            }:
                try:
                    await self.host.state.a2a_handler.on_get_extended_agent_card(
                        GetExtendedAgentCardRequest(
                            tenant=envelope.get("params", {}).get("tenant", "")
                        ),
                        _ContextBuilder().build(request),
                    )
                except CollectiveError as rejected:
                    await JSONResponse(
                        {"error": {"code": rejected.code, "message": "A2A request failed"}},
                        status_code=rejected.status,
                        headers=rejected.headers,
                    )(scope, receive, send)
                    return
                await AuditAttempt("a2a.unsupported", "a2a").failed(
                    self.host.state.oauth_store.factory, denied=True, required=False
                )
                await JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": envelope.get("id"),
                        "error": {"code": -32004, "message": "A2A request failed"},
                    }
                )(scope, receive, send)
                return
            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": raw, "more_body": False}

            await self.app(scope, replay, buffer)
            if scope["a2a_audit_dispatch"][0]:
                scope.setdefault("state", {})["collective_audited"] = True
            if scope["a2a_errors"]:
                failure = scope["a2a_errors"][0]
                await JSONResponse(
                    {"error": {"code": failure.code, "message": "A2A request failed"}},
                    status_code=failure.status,
                    headers=failure.headers,
                )(scope, receive, send)
                return
            if start is None:
                raise RuntimeError("Incomplete A2A response")
            value = json.loads(body)
            if isinstance(value, dict) and isinstance(value.get("error"), dict):
                if not scope["a2a_audit_dispatch"][0]:
                    await AuditAttempt("a2a.transport", "a2a").failed(
                        self.host.state.oauth_store.factory, denied=True, required=False
                    )
                    scope.setdefault("state", {})["collective_audited"] = True
                value["error"] = {
                    "code": value["error"].get("code", -32603),
                    "message": "A2A request failed",
                }
                body = bytearray(json.dumps(value).encode())
            headers_out = [
                (k, v)
                for k, v in start.get("headers", [])
                if k.lower() not in (b"content-length", b"transfer-encoding")
            ]
            headers_out.append((b"content-length", str(len(body)).encode()))
            await send({**start, "headers": headers_out})
            await send({"type": "http.response.body", "body": bytes(body)})
            return
        await JSONResponse(
            {"error": {"code": error.code, "message": error.message}},
            status_code=error.status,
            headers=error.headers,
        )(scope, receive, send)


def mount_a2a(app: FastAPI, store: OAuthTokenStore) -> None:
    handler = CollectiveRequestHandler(store, app.state.workspace_limiter)
    routes = create_jsonrpc_routes(
        handler, rpc_url="/a2a/v1", context_builder=_ContextBuilder(), enable_v0_3_compat=False
    )
    add_a2a_routes_to_fastapi(app, jsonrpc_routes=routes)
    route = next(r for r in app.routes if isinstance(r, Route) and r.path == "/a2a/v1")
    route.app = _Boundary(route.app, app)
    app.state.a2a_handler = handler

    @app.get("/.well-known/agent-card.json")
    async def card() -> dict[str, Any]:
        return dict(MessageToDict(public_card(store.settings)))
