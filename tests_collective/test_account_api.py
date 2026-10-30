"""Real bearer identity endpoint and credential/query denial matrix."""

# ruff: noqa: PLR2004
from __future__ import annotations

from typing import Any

import httpx
import pytest

from agents_collective.auth.api_keys import issue_api_key, revoke_api_key
from agents_collective.security.tokens import CREDENTIAL_QUERY_NAMES, generate_token


async def test_api_key_identity_only_cookie_never_changes_principal(key_app: Any) -> None:
    app, (owner, foreign) = key_app
    issued = await issue_api_key(
        app.state.sessionmaker, app.state.settings, owner.user_id, "identity"
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": foreign.credential},
    ) as client:
        response = await client.get(
            "/v1/me", headers={"Authorization": f"Bearer {issued.full_key}"}
        )
        assert response.json() == {
            "user_id": owner.user_id,
            "credential_id": issued.metadata.id,
            "credential_name": "identity",
            "permissions": ["identity:read"],
        }
        assert response.headers["cache-control"] == "no-store"
        await revoke_api_key(
            app.state.sessionmaker, app.state.settings, owner.user_id, issued.metadata.id
        )
        assert (
            await client.get("/v1/me", headers={"Authorization": f"Bearer {issued.full_key}"})
        ).status_code == 401


@pytest.mark.parametrize(
    "kind",
    [
        "none",
        "cookie",
        "Basic",
        "JWT",
        "combined",
        "duplicate",
        "oversized",
        "wrong",
        "aco",
        "acr",
        "acs",
        "aci",
        "agentboard",
    ],
)
async def test_non_api_credentials_never_authenticate(key_app: Any, kind: str) -> None:
    app, (owner, _) = key_app
    issued = await issue_api_key(app.state.sessionmaker, app.state.settings, owner.user_id, "valid")
    values = {
        "none": "",
        "cookie": "",
        "Basic": f"Basic {issued.full_key}",
        "JWT": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJhdXRoZW50aWNhdGVkIn0.signature",
        "combined": f"Bearer {issued.full_key}, Bearer {issued.full_key}",
        "oversized": "Bearer " + "a" * 257,
        "wrong": "Bearer ac_abcdefgh_" + "z" * 43,
        "agentboard": "Bearer ab_abcdefgh_" + "a" * 43,
    }
    value = (
        f"Bearer {generate_token(kind).full_key}"
        if kind in {"aco", "acr", "acs", "aci"}
        else values.get(kind, "Bearer " + issued.full_key)
    )
    headers = [("Authorization", value)] if value else []
    if kind == "duplicate":
        headers *= 2
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        cookies={"ac_session": owner.credential} if kind == "cookie" else {},
    ) as client:
        response = await client.get("/v1/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("alias", sorted(CREDENTIAL_QUERY_NAMES))
@pytest.mark.parametrize("suffix", ["", "=", "=%ZZsynthetic"])
async def test_query_credentials_case_encoded_malformed_denied(
    key_app: Any, alias: str, suffix: str
) -> None:
    app, _ = key_app
    encoded = "%" + format(ord(alias[0].upper()), "02X") + alias[1:].upper()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for path in ["/v1/me", "/console/keys", "/console/api/api-keys"]:
            response = await client.get(path + "?" + encoded + suffix)
            assert response.status_code == 400
            assert response.json()["error"]["code"] == "token_in_query"
            assert "synthetic" not in response.text
