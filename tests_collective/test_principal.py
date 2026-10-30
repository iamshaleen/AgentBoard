"""Limiter ordering: no DB work before rejection, no buckets from guesses."""

# ruff: noqa: PLR2004
from __future__ import annotations

from typing import Any

import httpx

from agents_collective.auth.api_keys import issue_api_key


async def test_preauth_and_console_limits_reject_before_db(key_app: Any) -> None:
    app, _ = key_app
    app.state.settings.rl_api_auth_per_minute = 1
    app.state.settings.rl_console_keys_per_minute = 1
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await client.get("/v1/me")).status_code == 401
        assert (await client.get("/console/api/api-keys")).status_code == 401

        def no_db() -> Any:
            raise AssertionError("limiter must reject before database access")

        app.state.sessionmaker = no_db
        for path in ["/v1/me", "/console/api/api-keys"]:
            response = await client.get(
                path, headers={"Authorization": "Bearer ac_abcdefgh_" + "a" * 43}
            )
            assert response.status_code == 429 and int(response.headers["retry-after"]) >= 1
    assert len(app.state.api_limiter.store._buckets) == 0
    assert len(app.state.login_limiter.store) == 0


async def test_read_limit_is_verified_database_uuid_and_guesses_allocate_none(key_app: Any) -> None:
    app, (owner, _) = key_app
    app.state.settings.rl_api_read_per_minute = 1
    issued = await issue_api_key(
        app.state.sessionmaker, app.state.settings, owner.user_id, "verified"
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for i in range(5):
            assert (
                await client.get(
                    "/v1/me", headers={"Authorization": f"Bearer ac_{i:08d}_" + "a" * 43}
                )
            ).status_code == 401
        assert len(app.state.api_limiter.store._buckets) == 0
        headers = {"Authorization": f"Bearer {issued.full_key}"}
        assert (await client.get("/v1/me", headers=headers)).status_code == 200
        response = await client.get("/v1/me", headers=headers)
        assert response.status_code == 429
        assert list(app.state.api_limiter.store._buckets) == ["api-read:" + issued.metadata.id]
