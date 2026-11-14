"""Mounted real-SDK transport/auth/privacy probes plus bounded send-adapter faults."""

# ruff: noqa: F811, PLR2004 (shared fixtures and exact protocol status assertions)
from __future__ import annotations

import asyncio
import io
import json
import logging
from typing import Any
from urllib.parse import urlsplit

import pytest
from mcp.server.mcpserver.tools.base import Tool
from mcp.shared.inbound import encode_header_value
from mcp.types import (
    CLIENT_CAPABILITIES_META_KEY,
    CLIENT_INFO_META_KEY,
    PROTOCOL_VERSION_META_KEY,
    CallToolResult,
    TextContent,
)

from agents_collective.logging import JsonFormatter, configure_logging
from agents_collective.mcp_server import (
    _RESPONSE_LIMIT,
    McpRequestBoundaryMiddleware,
    _SdkResponseBoundary,
)
from tests_collective.test_oauth_consent import Harness
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401

_CANARY = "arbitrary-private-sentinel-雪"
_VERSIONS = ["2025-11-25", "2026-07-28"]


def rpc(
    method: str, *, version: str = "2025-11-25", request_id: str | int = 1, params: Any = None
) -> dict[str, Any]:
    result: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        result["params"] = params
    if version == "2026-07-28":
        result.setdefault("params", {})["_meta"] = {
            PROTOCOL_VERSION_META_KEY: version,
            CLIENT_INFO_META_KEY: {"name": "fixture", "version": "1"},
            CLIENT_CAPABILITIES_META_KEY: {},
        }
    return result


@pytest.mark.parametrize("method", ["GET", "HEAD", "DELETE", "PUT", "PATCH", "OPTIONS"])
@pytest.mark.parametrize("version", _VERSIONS)
async def test_auth_precedes_method_guard(mounted_flow: Harness, method: str, version: str) -> None:
    h = mounted_flow
    async with h.browser() as b:
        headers = {"Accept": "text/event-stream", "MCP-Protocol-Version": version}
        missing = await b.request(method, "/mcp", headers=headers)
        assert missing.status_code == 401
        assert (
            h.settings.public_base_url + "/.well-known/oauth-protected-resource/mcp"
            in missing.headers["www-authenticate"]
        )
        pair = await token_pair(h, b)
        headers["Authorization"] = "Bearer " + pair["access_token"]
        before = set(asyncio.all_tasks())
        result = await asyncio.wait_for(b.request(method, "/mcp", headers=headers), 3)
        assert result.status_code == 405 and result.headers["allow"] == "POST"
        assert "text/event-stream" not in result.headers.get("content-type", "")
        assert "mcp-session-id" not in result.headers
        await asyncio.sleep(0)
        assert not [task for task in set(asyncio.all_tasks()) - before if not task.done()]


@pytest.mark.parametrize(
    "accept", ["application/json", "application/json, text/event-stream", "text/event-stream"]
)
@pytest.mark.parametrize("version", _VERSIONS)
async def test_canonical_post_schema_capabilities(
    mounted_flow: Harness, accept: str, version: str
) -> None:
    h = mounted_flow
    async with h.browser() as b:
        pair = await token_pair(h, b)
        headers = {
            "Authorization": "Bearer " + pair["access_token"],
            "Accept": accept,
            "MCP-Protocol-Version": version,
        }
        method = "server/discover" if version == "2026-07-28" else "initialize"
        params = (
            {}
            if method == "server/discover"
            else {
                "protocolVersion": version,
                "capabilities": {},
                "clientInfo": {"name": "fixture", "version": "1"},
            }
        )
        response = await b.post(
            "/mcp",
            headers={**headers, "Mcp-Method": method},
            json=rpc(method, version=version, params=params),
        )
        if accept == "text/event-stream":
            assert response.status_code == 406, response.text
            return
        assert response.status_code == 200, response.text
        assert "mcp-session-id" not in response.headers
        assert "text/event-stream" not in response.headers["content-type"]
        assert "location" not in response.headers
        for path in ("/mcp/", "/mcp/mcp"):
            assert (
                await b.post(
                    path,
                    headers={**headers, "Mcp-Method": "tools/list"},
                    json=rpc("tools/list", version=version),
                )
            ).status_code == 404
        listed = await b.post(
            "/mcp",
            headers={**headers, "Mcp-Method": "tools/list"},
            json=rpc("tools/list", version=version),
        )
        tools = {t["name"]: t for t in listed.json()["result"]["tools"]}
        assert set(tools) == {
            "whoami",
            "workspace_get",
            "workspace_list",
            "task_create",
            "task_list",
            "task_get",
            "task_claim",
            "task_release",
            "task_cancel",
            "task_submit",
        }
        tool = tools["whoami"]
        assert tool["name"] == "whoami"
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False
        assert set(tool["outputSchema"]["properties"]) == {
            "owner_user_id",
            "scope",
            "agent_id",
            "agent_name",
            "untrusted_fields",
        }
        who = await b.post(
            "/mcp",
            headers={**headers, "Mcp-Method": "tools/call", "Mcp-Name": "whoami"},
            json=rpc("tools/call", version=version, params={"name": "whoami", "arguments": {}}),
        )
        assert who.status_code == 200 and not who.json()["result"].get("isError"), who.text
        identity = who.json()["result"]["structuredContent"]
        assert set(identity) == {
            "owner_user_id",
            "scope",
            "agent_id",
            "agent_name",
            "untrusted_fields",
        }
        assert identity["agent_id"] is None and identity["agent_name"] is None
        assert identity["untrusted_fields"] == []
        for list_method, key in (
            ("resources/list", "resources"),
            ("resources/templates/list", "resourceTemplates"),
            ("prompts/list", "prompts"),
        ):
            result = await b.post(
                "/mcp",
                headers={**headers, "Mcp-Method": list_method},
                json=rpc(list_method, version=version),
            )
            assert result.json()["result"][key] == []
        notification_payload = rpc("notifications/initialized", version=version)
        notification_payload.pop("id")
        notification = await b.post(
            "/mcp",
            headers={**headers, "Mcp-Method": "notifications/initialized"},
            json=notification_payload,
        )
        assert notification.status_code == 202 and not notification.content


@pytest.mark.parametrize("version", _VERSIONS)
@pytest.mark.parametrize(
    "failure",
    [
        "unknown-tool",
        "unknown-resource",
        "resource-crash",
        "resource-debug",
        "unknown-prompt",
        "tool-crash",
        "arguments",
        "dispatch-crash",
        "malformed",
        "invalid-shape",
        "tool-error-payload",
    ],
)
@pytest.mark.parametrize("request_id", [42, _CANARY])
async def test_real_sdk_semantic_error_privacy(  # noqa: PLR0912, PLR0915 (explicit SDK fault matrix)
    mounted_flow: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    version: str,
    failure: str,
    request_id: int | str,
) -> None:
    h = mounted_flow
    configure_logging("INFO")
    output = io.StringIO()
    configured_handler = logging.getLogger().handlers[0]
    assert isinstance(configured_handler, logging.StreamHandler)
    configured_handler.setStream(output)
    logging.getLogger().addHandler(caplog.handler)
    async with h.browser() as b:
        pair = await token_pair(h, b)
        caplog.clear()
        output.seek(0)
        output.truncate()
        before = set(asyncio.all_tasks())
        exchanges = list(h.exchanges)
        headers = {
            "Authorization": "Bearer " + pair["access_token"],
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": version,
            "X-Request-Id": "trusted-request-123",
        }
        payload = rpc(
            "tools/call",
            version=version,
            request_id=request_id,
            params={"name": "whoami", "arguments": {}},
        )
        if failure in ("unknown-resource", "resource-crash", "resource-debug"):
            payload = rpc(
                "resources/read",
                version=version,
                request_id=request_id,
                params={"uri": "https://resource.invalid/" + _CANARY},
            )
            if failure == "resource-debug":
                manager_logger = logging.getLogger(
                    "mcp.server.mcpserver.resources.resource_manager"
                )
                monkeypatch.setattr(manager_logger, "level", logging.DEBUG)
                monkeypatch.setattr(manager_logger, "_cache", {})
            if failure == "resource-crash":

                async def lookup_crash(*args: Any, **kwargs: Any) -> Any:
                    try:
                        raise OSError(_CANARY + "-cause")
                    except OSError as error:
                        raise RuntimeError(_CANARY + "-context") from error

                monkeypatch.setattr(
                    h.app.state.mcp_server._resource_manager, "get_resource", lookup_crash
                )
        elif failure == "unknown-prompt":
            payload = rpc(
                "prompts/get",
                version=version,
                request_id=request_id,
                params={"name": _CANARY, "arguments": {"ordinary": _CANARY + "-argument"}},
            )
        elif failure == "unknown-tool":
            payload["params"]["name"] = _CANARY
        elif failure in ("tool-crash", "dispatch-crash"):

            async def crash(*args: Any, **kwargs: Any) -> Any:
                try:
                    raise OSError(_CANARY)
                except OSError as error:
                    raise RuntimeError(_CANARY) from error

            monkeypatch.setattr(
                h.app.state.mcp_server,
                "call_tool" if failure == "tool-crash" else "list_tools",
                crash,
            )
            if failure == "dispatch-crash":
                payload = rpc("tools/list", version=version, request_id=request_id)
        elif failure == "tool-error-payload":

            async def failed_payload(*args: Any, **kwargs: Any) -> CallToolResult:
                return CallToolResult(
                    content=[TextContent(type="text", text=_CANARY)],
                    isError=True,
                    structuredContent={"opaque": _CANARY},
                    _meta={"opaque": _CANARY},
                )

            monkeypatch.setattr(h.app.state.mcp_server, "call_tool", failed_payload)
        elif failure == "arguments":

            def constrained(value: int) -> int:
                return value

            tool = Tool.from_function(constrained)

            async def rejected(name: str, arguments: Any, context: Any) -> Any:
                return await tool.run({"value": _CANARY}, context=context)

            monkeypatch.setattr(h.app.state.mcp_server, "call_tool", rejected)
        elif failure == "invalid-shape":
            payload["params"]["arguments"] = [_CANARY]
        headers["Mcp-Method"] = payload["method"]
        if payload["method"] in ("tools/call", "prompts/get", "resources/read"):
            key = "uri" if payload["method"] == "resources/read" else "name"
            headers["Mcp-Name"] = encode_header_value(payload["params"][key])
        if failure == "malformed":
            response = await asyncio.wait_for(
                b.post(
                    "/mcp",
                    headers={**headers, "Content-Type": "application/json"},
                    content=b'{"jsonrpc":',
                ),
                5,
            )
        else:
            response = await asyncio.wait_for(b.post("/mcp", headers=headers, json=payload), 5)
        assert response.status_code in (200, 400, 500), response.text
        value = response.json()
        if failure in ("unknown-resource", "resource-crash", "resource-debug", "unknown-prompt"):
            expected_status = (
                400
                if version == "2026-07-28" and failure in ("unknown-resource", "resource-debug")
                else 200
            )
            assert response.status_code == expected_status, response.text
            code = {
                "unknown-resource": -32602,
                "resource-debug": -32602,
                "resource-crash": -32603,
                "unknown-prompt": -32603 if version == "2026-07-28" else 0,
            }[failure]
            assert value == {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": code, "message": "MCP request failed"},
            }, value
        assert "mcp-session-id" not in response.headers
        assert "text/event-stream" not in response.headers.get("content-type", "")
        assert h.exchanges == exchanges
        pending = {task for task in set(asyncio.all_tasks()) - before if not task.done()}
        if pending:
            _, remaining = await asyncio.wait(pending, timeout=1)
            assert not remaining
        if failure not in ("malformed", "invalid-shape"):
            assert value["id"] == request_id and type(value["id"]) is type(request_id)
        if failure == "tool-error-payload":
            assert value["result"] == {
                "content": [{"type": "text", "text": "MCP tool call failed"}],
                "isError": True,
            }
        value.pop("id", None)
        assert _CANARY not in json.dumps(value, ensure_ascii=False)
        assert response.headers["x-request-id"] == "trusted-request-123"
        assert _CANARY not in json.dumps(
            [json.loads(line) for line in output.getvalue().splitlines()], ensure_ascii=False
        )
        for record in caplog.records:
            assert _CANARY not in JsonFormatter().format(record)
            assert _CANARY not in repr(record.__dict__)
        expected = {
            "unknown-tool": "MCP tool failed",
            "tool-crash": "MCP tool crashed",
            "arguments": "MCP tool arguments rejected",
            "dispatch-crash": "MCP legacy handler crashed"
            if version == "2025-11-25"
            else "MCP modern handler crashed",
        }.get(failure)
        expected = {
            "unknown-resource": "MCP resource failed",
            "resource-crash": "MCP resource crashed",
            "resource-debug": "MCP resource lookup",
            "unknown-prompt": "MCP legacy handler crashed"
            if version == "2025-11-25"
            else "MCP modern handler crashed",
        }.get(failure, expected)
        if expected:
            assert any(r.msg == expected for r in caplog.records), [r.msg for r in caplog.records]
            protected = [r for r in caplog.records if r.msg == expected]
            for record in protected:
                assert record.exc_info is None and record.exc_text is None
                assert record.stack_info is None and record.args == ()
                assert record.__dict__["request_id"] == "trusted-request-123"
            rendered = [json.loads(line) for line in output.getvalue().splitlines()]
            assert any(row["message"] == expected for row in rendered)
        assert not h.app.state.mcp_server._resource_manager._resources
        assert not h.app.state.mcp_server._resource_manager._templates
        if failure == "resource-debug":
            for method, key in (
                ("resources/list", "resources"),
                ("resources/templates/list", "resourceTemplates"),
                ("prompts/list", "prompts"),
            ):
                listed = await b.post(
                    "/mcp",
                    headers={**headers, "Mcp-Method": method},
                    json=rpc(method, version=version),
                )
                assert listed.status_code == 200 and listed.json()["result"][key] == []
            safe_logs = [json.loads(line) for line in output.getvalue().splitlines()]
            for message in ("Listing resources", "Listing templates"):
                assert any(row["message"] == message and row["count"] == 0 for row in safe_logs)


@pytest.mark.parametrize("kind", [OSError, RuntimeError])
async def test_actual_verifier_store_outage_detached(
    mounted_flow: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    kind: type[Exception],
) -> None:
    h = mounted_flow

    async def fail(raw: str) -> Any:
        raise kind(_CANARY)

    monkeypatch.setattr(h.app.state.oauth_store, "load_access", fail)
    from agents_collective.auth.oauth_token_provider import (
        LocalOAuthTokenVerifier,
        OAuthBearerStoreUnavailable,
    )

    with pytest.raises(OAuthBearerStoreUnavailable) as caught:
        await LocalOAuthTokenVerifier(h.app.state.oauth_store).verify_token("opaque")
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    async with h.browser() as b:
        result = await b.post(
            "/mcp", headers={"Authorization": "Bearer opaque"}, json=rpc("tools/list")
        )
        assert result.status_code == 503 and _CANARY not in result.text
    assert _CANARY not in caplog.text


@pytest.mark.parametrize("case", ["exact", "overflow", "sse", "partial", "cancel", "send-fail"])
async def test_bounded_response_ownership(case: str, key_settings: Any) -> None:
    sent: list[Any] = []
    cleaned = False
    headers = [(b"content-type", b"application/json")]
    size = _RESPONSE_LIMIT - sum(len(k) + len(v) for k, v in headers)
    base = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"opaque": ""}}).encode()
    body = base.replace(b'"opaque": ""', b'"opaque": "' + b"x" * (size - len(base)) + b'"')
    if case == "overflow":
        body += b" "

    async def sdk(scope: Any, receive: Any, send: Any) -> None:
        nonlocal cleaned
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"text/event-stream")]
                    if case == "sse"
                    else headers,
                }
            )
            await send({"type": "http.response.body", "body": body[:10], "more_body": True})
            if case == "cancel":
                raise asyncio.CancelledError
            if case == "partial":
                raise RuntimeError(_CANARY)
            await send({"type": "http.response.body", "body": body[10:]})
        finally:
            cleaned = True

    async def receive() -> Any:
        return {"type": "http.disconnect"}

    async def send(message: Any) -> None:
        sent.append(message)
        if case == "send-fail":
            raise OSError(_CANARY)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mcp",
        "headers": [(b"host", urlsplit(key_settings.public_base_url).netloc.encode())],
    }
    app = McpRequestBoundaryMiddleware(_SdkResponseBoundary(sdk), key_settings)
    if case == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await app(scope, receive, send)
        assert not sent
    else:
        await app(scope, receive, send)
        assert len([m for m in sent if m["type"] == "http.response.start"]) == 1
        assert sent[0]["status"] == (200 if case in ("exact", "send-fail") else 503)
    assert cleaned


@pytest.mark.parametrize("emitter", ["post", "manager"])
async def test_real_mounted_transport_fault_emitters(
    mounted_flow: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    emitter: str,
) -> None:
    from mcp.server import streamable_http, streamable_http_manager

    h = mounted_flow
    configure_logging("INFO")
    logging.getLogger().addHandler(caplog.handler)
    async with h.browser() as b:
        pair = await token_pair(h, b)
        caplog.clear()
        if emitter == "post":

            def fault(*args: Any, **kwargs: Any) -> Any:
                raise RuntimeError(_CANARY)

            monkeypatch.setattr(
                streamable_http.StreamableHTTPServerTransport, "_message_metadata", fault
            )
        else:

            async def crash(*args: Any, **kwargs: Any) -> Any:
                raise RuntimeError(_CANARY)

            monkeypatch.setattr(streamable_http_manager, "serve_connection", crash)
        response = await asyncio.wait_for(
            b.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer " + pair["access_token"],
                    "Accept": "application/json",
                },
                json=rpc("tools/list"),
            ),
            5,
        )
        assert response.status_code in (500, 503), response.text
        assert _CANARY not in response.text
        expected = "MCP POST failed" if emitter == "post" else "MCP stateless session failed"
        assert any(r.msg == expected for r in caplog.records)
        assert all(_CANARY not in repr(r.__dict__) for r in caplog.records)


async def test_trusted_403_body_and_challenge_unchanged(
    mounted_flow: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agents_collective.auth.oauth_token_provider import LocalOAuthTokenVerifier

    h = mounted_flow

    async def insufficient(self: Any, raw: str) -> Any:
        actual = await self.store.load_access(raw)
        return actual.model_copy(update={"scopes": []}) if actual else None

    async with h.browser() as b:
        pair = await token_pair(h, b)
        monkeypatch.setattr(LocalOAuthTokenVerifier, "verify_token", insufficient)
        response = await b.post(
            "/mcp",
            headers={"Authorization": "Bearer " + pair["access_token"]},
            json=rpc("tools/list"),
        )
        assert response.status_code == 403
        assert (
            response.content
            == b'{"error": "insufficient_scope", "error_description": "Required scope: collective"}'
        )
        assert (
            h.settings.public_base_url + "/.well-known/oauth-protected-resource/mcp"
            in response.headers["www-authenticate"]
        )


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},
        {"Origin": "https://evil.example"},
        [("Host", "127.0.0.1:8000"), ("Host", "127.0.0.1:8000")],
        [("Origin", "http://127.0.0.1:8000"), ("Origin", "http://127.0.0.1:8000")],
    ],
)
async def test_raw_host_origin_guard_before_sdk_warnings(
    mounted_flow: Harness, caplog: pytest.LogCaptureFixture, headers: Any
) -> None:
    async with mounted_flow.browser() as b:
        response = await b.post("/mcp", headers=headers, json=rpc("tools/list"))
        assert response.status_code in (400, 403)
        assert not any(r.name == "mcp.server.transport_security" for r in caplog.records)


async def test_sdk_semantic_rewrite_retains_success_bytes_and_removes_error_extras() -> None:
    from agents_collective.mcp_server import _sanitize

    success = (
        b'{"jsonrpc":"2.0","id":"literal-canary",'
        b'"result":{"isError":true,"owner_user_id":"unchanged"}}'
    )
    assert _sanitize(success, 200) == success
    for value in [
        dict(
            jsonrpc="2.0",
            id=_CANARY,
            error=dict(code=0, message=_CANARY, data={"opaque": _CANARY}),
            opaque=_CANARY,
        ),
        dict(
            jsonrpc="2.0",
            id=_CANARY,
            result=dict(
                isError=True,
                content=[dict(type="text", text=_CANARY)],
                structuredContent={"opaque": _CANARY},
                _meta={"opaque": _CANARY},
                extra=_CANARY,
            ),
        ),
    ]:
        safe = json.loads(_sanitize(json.dumps(value).encode(), 200))
        assert safe.pop("id") == _CANARY
        assert _CANARY not in json.dumps(safe, ensure_ascii=False)


async def test_discovery_exact_and_cookie_key_identity_not_mcp_authority(
    mounted_flow: Harness,
) -> None:
    h = mounted_flow
    async with h.browser() as b:
        pair = await token_pair(h, b)
        prm = await b.get("/.well-known/oauth-protected-resource/mcp")
        assert prm.json()["resource"] == h.settings.public_base_url + "/mcp"
        assert prm.json()["authorization_servers"] == [h.settings.public_base_url]
        metadata = (await b.get("/.well-known/oauth-authorization-server")).json()
        assert metadata["issuer"] == h.settings.public_base_url
        assert metadata["token_endpoint_auth_methods_supported"] == ["none"]
        for key, path in (
            ("authorization_endpoint", "/authorize"),
            ("registration_endpoint", "/register"),
            ("token_endpoint", "/token"),
            ("revocation_endpoint", "/revoke"),
        ):
            assert metadata[key] == h.settings.public_base_url + path
        assert not metadata.get("client_id_metadata_document_supported", False)
        assert (
            await b.get("/.well-known/oauth-authorization-server", headers={"Host": "evil.example"})
        ).status_code == 400
        for headers in (
            {},
            {"Authorization": "Bearer ac_abcdefgh_" + "x" * 30},
            {"Authorization": "Bearer eyJhbGciOiJSUzI1NiJ9.fake.signature"},
            {"Cookie": "ac_identity=forged"},
            [
                ("Authorization", "Bearer " + pair["access_token"]),
                ("Authorization", "Bearer " + pair["access_token"]),
            ],
        ):
            response = await b.post("/mcp", headers=headers, json=rpc("tools/list"))
            assert response.status_code == 401 and "www-authenticate" in response.headers


@pytest.mark.parametrize(
    "invalid",
    [
        {"subject": None},
        {"subject": ""},
        {"resource": "opaque-private-sentinel"},
        {"claims": {"iss": "opaque-private-sentinel"}},
        {"scopes": []},
    ],
)
async def test_corrupt_verified_snapshot_fails_closed_before_backend_warning(
    mounted_flow: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    invalid: dict[str, Any],
) -> None:
    h = mounted_flow
    original = h.app.state.oauth_store.load_access
    async with h.browser() as b:
        pair = await token_pair(h, b)

        async def corrupt(raw: str) -> Any:
            actual = await original(raw)
            assert actual is not None
            return actual.model_copy(update=invalid)

        monkeypatch.setattr(h.app.state.oauth_store, "load_access", corrupt)
        result = await b.post(
            "/mcp",
            headers={"Authorization": "Bearer " + pair["access_token"]},
            json=rpc("tools/list"),
        )
        assert result.status_code == 401
        assert "opaque-private-sentinel" not in result.text + caplog.text
        assert not any(r.name == "mcp.server.auth.middleware.bearer_auth" for r in caplog.records)
