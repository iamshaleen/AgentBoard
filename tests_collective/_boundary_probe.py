"""Subprocess boundary probe (plan section 3.3, P1-T10).

Run by `test_boundary_subprocess.py` with `-I`. Self-contained: standard library,
`agents_collective` and `httpx` only. It reads `COLLECTIVE_DATABASE_URL` from the environment,
upgrades that database to head, calls `/healthz` through `httpx.ASGITransport`, and prints as its
last stdout line the sorted list of loaded `agentboard` modules (expected `[]`).
"""

from __future__ import annotations

import asyncio
import json
import sys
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


async def _check_healthz() -> None:
    app = create_app()

    def deny_request(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unexpected external auth request")

    app.state.supabase_auth = SupabaseAuthClient(
        app.state.settings, transport=httpx.MockTransport(deny_request)
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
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
