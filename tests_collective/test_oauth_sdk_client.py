"""Installed SDK2.3/httpx2 OAuth discovery/DCR/PKCE and transport, without redirects."""

# ruff: noqa: F811, PLR2004 (shared fixtures and exact protocol status assertions)
from __future__ import annotations

import httpx2
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)

from tests_collective.test_oauth_consent import Harness
from tests_collective.test_oauth_flow import consent_redirect, mounted_flow  # noqa: F401


class Storage:
    def __init__(self) -> None:
        self.tokens: OAuthToken | None = None
        self.client: OAuthClientInformationFull | None = None

    async def get_tokens(self) -> OAuthToken | None:
        return self.tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.tokens = tokens

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self.client

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.client = client_info


async def test_sdk_discovery_pkce_transport_refresh_revoke(mounted_flow: Harness) -> None:
    h = mounted_flow
    storage = Storage()
    callback: AuthorizationCodeResult | None = None
    seen: list[tuple[str, str, int]] = []
    async with h.browser() as browser:

        async def redirect(url: str) -> None:
            nonlocal callback
            code, state = await consent_redirect(h, browser, url)
            callback = AuthorizationCodeResult(code=code, state=state)

        async def complete() -> AuthorizationCodeResult:
            assert callback is not None
            return callback

        async def capture(response: httpx2.Response) -> None:
            seen.append((response.request.method, response.request.url.path, response.status_code))

        provider = OAuthClientProvider(
            server_url=h.settings.public_base_url + "/mcp",
            client_metadata=OAuthClientMetadata(
                token_endpoint_auth_method="none",  # noqa: S106 (public-client protocol literal)
                application_type="native",
                redirect_uris=["https://client.example/cb?x=1"],
                scope="collective",
                grant_types=["authorization_code", "refresh_token"],
            ),
            storage=storage,
            redirect_handler=redirect,
            callback_handler=complete,
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=h.app),
            auth=provider,
            follow_redirects=False,
            event_hooks={"response": [capture]},
        ) as client:
            async with (
                streamable_http_client(h.settings.public_base_url + "/mcp", http_client=client) as (
                    read,
                    write,
                ),
                ClientSession(read, write) as session,
            ):
                init = await session.initialize()
                assert init.server_info.name == "Agents Collective"
                tools = await session.list_tools()
                assert {tool.name for tool in tools.tools} == {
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
                result = await session.call_tool("whoami", {})
                assert not result.is_error
                assert result.structured_content["scope"] == "collective"
            assert storage.tokens is not None and storage.client is not None
            first = storage.tokens.access_token
            provider.context.token_expiry_time = 1
            response = await client.post(
                h.settings.public_base_url + "/mcp",
                json={"jsonrpc": "2.0", "id": "after-refresh", "method": "tools/list"},
                headers={"Accept": "application/json, text/event-stream"},
            )
            assert response.status_code == 200, response.text
            assert storage.tokens.access_token != first
            revoked = await browser.post(
                "/revoke",
                data={"client_id": storage.client.client_id, "token": storage.tokens.refresh_token},
            )
            assert revoked.status_code == 200, revoked.text
            # Auth-free probe prevents SDK from silently performing another login after revoke.
            denied = await browser.post(
                "/mcp",
                headers={"Authorization": "Bearer " + storage.tokens.access_token},
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            )
            assert denied.status_code == 401
    assert ("GET", "/.well-known/oauth-protected-resource/mcp", 200) in seen
    assert ("GET", "/.well-known/oauth-authorization-server", 200) in seen
    assert ("POST", "/register", 201) in seen
    assert ("POST", "/token", 200) in seen
    assert any(path == "/mcp" and status == 401 for _, path, status in seen)
    assert not any(
        status in (301, 302, 303, 307, 308) or path in ("/mcp/", "/mcp/mcp")
        for _, path, status in seen
    )
