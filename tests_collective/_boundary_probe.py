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
from agents_collective.auth.sessions import resolve_user
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import get_settings
from agents_collective.migrations import upgrade_to_head

HTTP_OK = 200
HTTP_UNAUTHORIZED = 401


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


def main() -> None:
    upgrade_to_head(get_settings().database_url)
    asyncio.run(_check_healthz())
    loaded = sorted(m for m in sys.modules if m == "agentboard" or m.startswith("agentboard."))
    print(json.dumps(loaded))


if __name__ == "__main__":
    main()
