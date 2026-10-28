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

import httpx

from agents_collective.app import create_app
from agents_collective.config import get_settings
from agents_collective.migrations import upgrade_to_head

HTTP_OK = 200


async def _check_healthz() -> None:
    app = create_app()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/healthz")
        if response.status_code != HTTP_OK:
            raise SystemExit(f"healthz returned {response.status_code}")
    finally:
        await app.state.engine.dispose()


def main() -> None:
    upgrade_to_head(get_settings().database_url)
    asyncio.run(_check_healthz())
    loaded = sorted(m for m in sys.modules if m == "agentboard" or m.startswith("agentboard."))
    print(json.dumps(loaded))


if __name__ == "__main__":
    main()
