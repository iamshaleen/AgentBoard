"""Official SDK JSON-RPC mount with the existing credential and edge boundaries."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated, Any

from a2a.server.context import ServerCallContext
from a2a.server.routes.common import ServerCallContextBuilder
from a2a.server.routes.fastapi_routes import add_a2a_routes_to_fastapi
from a2a.server.routes.jsonrpc_dispatcher import JsonRpcDispatcher
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes
from a2a.types import GetExtendedAgentCardRequest
from a2a.utils.constants import PROTOCOL_VERSION_1_0
from a2a.utils.errors import InvalidParamsError, VersionNotSupportedError
from a2a.utils.proto_utils import validate_proto_required_fields
from a2a.utils.version_validator import validate_version
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from google.protobuf.json_format import MessageToDict, ParseDict, ParseError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import ClientDisconnect
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agents_collective.a2a.card import public_card
from agents_collective.a2a.handler import CollectiveRequestHandler
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.principal import reject_query_credentials
from agents_collective.errors import CollectiveError, RateLimited, Unauthorized
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.services.audit_service import AuditAttempt
from agents_collective.services.delivery_service import CURSOR_LENGTH, MAX_SEQUENCE

_MAX_BEARER = 256
_AUTH_PARTS = 2
_MAX_RPC_ID = 128


class _DeliveryParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tenant: Annotated[str, Field(min_length=1, max_length=73)]


class _FencedParams(_DeliveryParams):
    fence: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")] | None = None


class _AcquireParams(_DeliveryParams):
    takeover: bool = False


class _ReplayParams(_FencedParams):
    cursor: Annotated[str, Field(min_length=1, max_length=CURSOR_LENGTH)] | None = None
    limit: Annotated[int, Field(ge=1, le=50)] = 20
    wait_seconds: Annotated[int, Field(alias="waitSeconds", ge=0, le=10)] = 0


class _FetchParams(_FencedParams):
    sequence: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")]


_DELIVERY_METHODS: dict[str, tuple[str, type[_DeliveryParams]]] = {
    "CollectiveReplayDeliveries": ("replay_delivery", _ReplayParams),
    "CollectiveFetchDelivery": ("fetch_delivery", _FetchParams),
    "CollectiveAcquireListener": ("listener_acquire", _AcquireParams),
    "CollectiveRenewListener": ("listener_renew", _FencedParams),
    "CollectiveReleaseListener": ("listener_release", _FencedParams),
}


@validate_version(PROTOCOL_VERSION_1_0)
async def _run_delivery(
    handler: CollectiveRequestHandler,
    operation: str,
    params: _DeliveryParams,
    context: ServerCallContext,
) -> dict[str, object]:
    result: dict[str, object] = await handler._run(operation, params, context)
    return result


async def _wait_for_disconnect(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        pass


async def _delivery_response(
    host: FastAPI, request: Request, envelope: dict[str, Any]
) -> JSONResponse:
    request_id = envelope.get("id")
    headers = {"Cache-Control": "no-store"}
    code: str | int = -32600
    status = 200
    if (
        envelope.get("jsonrpc") == "2.0"
        and set(envelope) <= {"id", "jsonrpc", "method", "params"}
        and (
            (type(request_id) is str and len(request_id) <= _MAX_RPC_ID)
            or (type(request_id) is int and -MAX_SEQUENCE <= request_id <= MAX_SEQUENCE)
        )
    ):
        content_type = request.headers["content-type"].partition(";")[0].strip().lower()
        if content_type != "application/json":
            code, status = -32600, 415
        else:
            operation, model = _DELIVERY_METHODS[envelope["method"]]
            try:
                params = model.model_validate(envelope.get("params"))
                if isinstance(params, _FetchParams) and int(params.sequence) > MAX_SEQUENCE:
                    raise InvalidParamsError()
                result = await _dispatch_delivery(host, request, operation, params)
                return JSONResponse(
                    {"jsonrpc": "2.0", "id": request_id, "result": result}, headers=headers
                )
            except (ValidationError, InvalidParamsError):
                code = -32602
            except VersionNotSupportedError:
                code = -32009
            except ClientDisconnect:
                return JSONResponse(None, status_code=499, headers=headers)
            except CollectiveError as exc:
                code, status = exc.code, exc.status
                headers.update(exc.headers or {})
    else:
        request_id = None
    if not request.scope["a2a_audit_dispatch"][0]:
        await AuditAttempt("a2a.transport", "a2a").failed(
            host.state.oauth_store.factory, denied=True, required=False
        )
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": "A2A request failed"},
        },
        status_code=status,
        headers=headers,
    )


async def _dispatch_delivery(
    host: FastAPI, request: Request, operation: str, params: _DeliveryParams
) -> dict[str, object]:
    context = _ContextBuilder().build(request)
    if not isinstance(params, _ReplayParams) or not params.wait_seconds:
        return await _run_delivery(host.state.a2a_handler, operation, params, context)
    work = asyncio.create_task(
        _run_delivery(host.state.a2a_handler, operation, params, context),
        name="a2a_delivery_request",
    )
    disconnect = asyncio.create_task(_wait_for_disconnect(request), name="a2a_delivery_disconnect")
    try:
        done, _ = await asyncio.wait((work, disconnect), return_when=asyncio.FIRST_COMPLETED)
        if work not in done:
            # ASGI has no client to receive an answer after disconnect.
            raise ClientDisconnect
        return await work
    finally:
        work.cancel()
        disconnect.cancel()
        await asyncio.gather(work, disconnect, return_exceptions=True)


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

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:  # noqa: PLR0911, PLR0912, PLR0915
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
                or not parts[1].startswith(("ac_", "acl_"))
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
            if (
                isinstance(envelope, dict)
                and isinstance(envelope.get("method"), str)
                and envelope["method"] in _DELIVERY_METHODS
            ):
                response = await _delivery_response(self.host, request, envelope)
                scope.setdefault("state", {})["collective_audited"] = True
                await response(scope, receive, send)
                return
            if parts[1].startswith("acl_"):
                await AuditAttempt("a2a.transport", "a2a").failed(
                    self.host.state.oauth_store.factory, denied=True, required=False
                )
                scope.setdefault("state", {})["collective_audited"] = True
                await JSONResponse(
                    {"error": {"code": "unauthorized", "message": "A2A request failed"}},
                    status_code=401,
                    headers={"Cache-Control": "no-store"},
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
