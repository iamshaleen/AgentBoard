"""Bearer-only local API identity. Browser and upstream credentials never substitute."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote_plus

from fastapi import Request

from agents_collective.auth.api_keys import verify_api_key
from agents_collective.errors import RateLimited, TokenInQuery, Unauthorized
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.tokens import CREDENTIAL_QUERY_NAMES

_MAX_AUTHORIZATION_LENGTH = 256
_AUTHORIZATION_PARTS = 2


@dataclass(frozen=True, slots=True)
class ApiPrincipal:
    user_id: str
    credential_id: str
    credential_name: str
    permissions: tuple[str, ...] = ("identity:read",)


def reject_query_credentials(request: Request) -> None:
    raw = request.scope.get("query_string", b"").decode("latin-1")
    for item in raw.split("&"):
        name = unquote_plus(item.partition("=")[0]).casefold()
        if name in CREDENTIAL_QUERY_NAMES:
            raise TokenInQuery()


async def principal_from_request(request: Request) -> ApiPrincipal:
    reject_query_credentials(request)
    settings = request.app.state.settings
    limiter = request.app.state.api_limiter
    try:
        limiter.check_api_auth(request, settings)
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    values = request.headers.getlist("authorization")
    value = values[0] if len(values) == 1 else ""
    parts = value.split(" ")
    if (
        len(value) > _MAX_AUTHORIZATION_LENGTH
        or len(parts) != _AUTHORIZATION_PARTS
        or parts[0].lower() != "bearer"
        or not parts[1]
    ):
        error = Unauthorized()
        error.headers["WWW-Authenticate"] = "Bearer"
        raise error
    try:
        verified = await verify_api_key(request.app.state.sessionmaker, settings, parts[1])
    except Unauthorized:
        error = Unauthorized()
        error.headers["WWW-Authenticate"] = "Bearer"
        raise error from None
    try:
        limiter.check_api_read(verified.credential_id, settings)
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    return ApiPrincipal(verified.user_id, verified.credential_id, verified.credential_name)
