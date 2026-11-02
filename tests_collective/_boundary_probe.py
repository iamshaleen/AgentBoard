"""Subprocess boundary probe (plan section 3.3, P1-T10).

Run by `test_boundary_subprocess.py` with `-I`. Self-contained: standard library,
`agents_collective` and `httpx` only. It reads `COLLECTIVE_DATABASE_URL` from the environment,
upgrades that database to head, calls `/healthz` through `httpx.ASGITransport`, and prints as its
last stdout line the sorted list of loaded `agentboard` modules (expected `[]`).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import sys
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx

from agents_collective.app import create_app
from agents_collective.auth.api_keys import issue_api_key
from agents_collective.auth.sessions import issue_session, resolve_user
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import get_settings
from agents_collective.migrations import upgrade_to_head

HTTP_OK = 200
HTTP_CREATED = 201
HTTP_UNAUTHORIZED = 401
HTTP_NOT_FOUND = 404


class _Inputs(HTMLParser):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.fields: dict[str, str] = {}
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "input" and values.get("name") and values.get("value") is not None:
            self.fields[str(values["name"])] = str(values["value"])


async def _agent_read_probe(
    client: httpx.AsyncClient, origin: str, csrf: str, wid: str, key_id: str, full_key: str
) -> None:
    # Exercise synthetic OAuth issuance through the production HTTP flow, without test imports.
    headers = {"Origin": origin, "Host": urlsplit(origin).netloc}
    registration = await client.post(
        "/register",
        json={
            "application_type": "native",
            "token_endpoint_auth_method": "none",
            "redirect_uris": ["https://client.example/cb"],
        },
        headers=headers,
    )
    if registration.status_code != HTTP_CREATED:
        raise SystemExit("synthetic OAuth client registration failed")
    cid = registration.json()["client_id"]
    verifier = "v" * 64
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    intent = await client.get(
        "/authorize",
        params={
            "client_id": cid,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": origin + "/mcp",
            "scope": "collective",
        },
        headers=headers,
    )
    page = await client.get(intent.headers["location"], headers=headers)
    continued = await client.post(
        "/oauth/consent/continue", data=_Inputs(page.text).fields, headers=headers
    )
    page = await client.get(continued.headers["location"], headers=headers)
    decision = await client.post(
        "/oauth/consent", data={**_Inputs(page.text).fields, "decision": "approve"}, headers=headers
    )
    links = _Links(decision.text)
    code = parse_qs(urlsplit(links.href).query)["code"][0]
    token = await client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": cid,
            "code_verifier": verifier,
            "resource": origin + "/mcp",
        },
        headers=headers,
    )
    if token.status_code != HTTP_OK:
        raise SystemExit("synthetic OAuth token issuance failed")
    connections = await client.get("/console/api/agent-connections")
    family_id = connections.json()["items"][0]["id"]
    registered = await client.post(
        "/console/api/agents",
        json={"csrf_token": csrf, "family_id": family_id, "name": "Boundary agent"},
        headers=headers,
    )
    if registered.status_code != HTTP_CREATED:
        raise SystemExit("synthetic agent registration failed")
    members = await client.get(f"/console/api/workspaces/{wid}/members")
    aid = registered.json()["id"]
    granted = await client.post(
        f"/console/api/workspaces/{wid}/agents/{aid}/grant",
        json={
            "csrf_token": csrf,
            "expected_member_id": members.json()["self_member_id"],
            "permission": "workspace:read",
        },
        headers=headers,
    )
    if granted.status_code != HTTP_OK:
        raise SystemExit("explicit agent read grant failed")
    read = await client.post(
        "/mcp",
        headers={
            **headers,
            "Authorization": "Bearer " + token.json()["access_token"],
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-11-25",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "workspace_get",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "workspace_get", "arguments": {"workspace_id": wid}},
        },
    )
    if read.status_code != HTTP_OK or read.json().get("result", {}).get("isError"):
        raise SystemExit("credential-bound MCP workspace read failed")

    messaging = await client.post(
        f"/console/api/workspaces/{wid}/agents/{aid}/messaging/grant",
        json={
            "csrf_token": csrf,
            "expected_member_id": members.json()["self_member_id"],
            "api_key_id": key_id,
        },
        headers=headers,
    )
    if messaging.status_code != HTTP_OK:
        raise SystemExit("explicit messaging consent failed")
    extended = await client.post(
        "/a2a/v1",
        headers={**headers, "Authorization": "Bearer " + full_key, "A2A-Version": "1.0"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "GetExtendedAgentCard",
            "params": {"tenant": wid + "/" + aid},
        },
    )
    if extended.status_code != HTTP_OK or "result" not in extended.json():
        raise SystemExit("SDK A2A authenticated card failed")


class _Links(HTMLParser):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.href = ""
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.href = dict(attrs).get("href") or ""


async def _check_healthz() -> None:
    app = create_app()

    def deny_request(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unexpected external auth request")

    app.state.supabase_auth = SupabaseAuthClient(
        app.state.settings, transport=httpx.MockTransport(deny_request)
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url=app.state.settings.public_base_url
        ) as client:
            response = await client.get("/healthz")
            if response.status_code != HTTP_OK:
                raise SystemExit(f"healthz returned {response.status_code}")
            if (await client.get("/v1/me")).status_code != HTTP_UNAUTHORIZED:
                raise SystemExit("missing bearer was not denied")
            user = await resolve_user(
                app.state.sessionmaker,
                app.state.settings,
                {
                    "issuer": app.state.settings.supabase_url + "/auth/v1",
                    "id": str(uuid4()),
                    "email": None,
                    "display_name": None,
                },
            )
            key = await issue_api_key(
                app.state.sessionmaker, app.state.settings, user.id, "boundary"
            )
            if (
                await client.get("/v1/me", headers={"Authorization": "Bearer " + key.full_key})
            ).status_code != HTTP_OK:
                raise SystemExit("synthetic bearer identity failed")
            session = await issue_session(app.state.sessionmaker, app.state.settings, user.id)
            cookie_name = "__Host-ac_session" if app.state.settings.env == "prod" else "ac_session"
            client.cookies.set(cookie_name, session.credential)
            origin = app.state.settings.public_base_url
            created = await client.post(
                "/console/api/workspaces",
                json={"name": "boundary workspace", "csrf_token": session.csrf_token},
                headers={"Origin": origin},
            )
            if created.status_code != HTTP_CREATED:
                raise SystemExit("synthetic cookie+CSRF workspace creation failed")
            workspace_id = created.json()["id"]
            if (await client.get(f"/console/api/workspaces/{workspace_id}")).status_code != HTTP_OK:
                raise SystemExit("authorized workspace read failed")
            await _agent_read_probe(
                client, origin, session.csrf_token, workspace_id, key.metadata.id, key.full_key
            )
            other = await resolve_user(
                app.state.sessionmaker,
                app.state.settings,
                {
                    "issuer": app.state.settings.supabase_url + "/auth/v1",
                    "id": str(uuid4()),
                    "email": None,
                    "display_name": None,
                },
            )
            other_session = await issue_session(
                app.state.sessionmaker, app.state.settings, other.id
            )
            client.cookies.set(cookie_name, other_session.credential)
            if (
                await client.get(f"/console/api/workspaces/{workspace_id}")
            ).status_code != HTTP_NOT_FOUND:
                raise SystemExit("different-user workspace read was not hidden")
            client.cookies.clear()
            if (
                await client.get(
                    "/console/api/workspaces", headers={"Authorization": "Bearer " + key.full_key}
                )
            ).status_code != HTTP_UNAUTHORIZED:
                raise SystemExit("bearer-only workspace access was not denied")


def main() -> None:
    upgrade_to_head(get_settings().database_url)
    asyncio.run(_check_healthz())
    loaded = sorted(m for m in sys.modules if m == "agentboard" or m.startswith("agentboard."))
    print(json.dumps(loaded))


if __name__ == "__main__":
    main()
