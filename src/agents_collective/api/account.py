"""Self-introspection only; no domain or management authority is inferred."""

from __future__ import annotations

from fastapi import APIRouter, Request

from agents_collective.auth.principal import principal_from_request

router = APIRouter()


@router.get("/v1/me")
async def me(request: Request) -> dict[str, object]:
    principal = await principal_from_request(request)
    request.state.collective_audit_user = principal.user_id
    return {
        "user_id": principal.user_id,
        "credential_id": principal.credential_id,
        "credential_name": principal.credential_name,
        "permissions": list(principal.permissions),
    }
