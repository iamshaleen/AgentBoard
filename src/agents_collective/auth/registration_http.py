"""Lossless, bounded public-none DCR before the pinned SDK handler."""

from __future__ import annotations

import json
from http import HTTPStatus
from typing import Any, cast

from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.provider import RegistrationError
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import AnyUrl
from starlette.requests import Request
from starlette.responses import Response

from agents_collective.auth.authorization_http import _redirect_shape
from agents_collective.auth.client_info import (
    MAX_METADATA_BYTES,
    is_localhost_callback,
    validate_registration_client,
)
from agents_collective.auth.oauth_provider import CollectiveOAuthProvider
from agents_collective.auth.oauth_token_http import _error
from agents_collective.auth.oauth_tokens import OAuthTokenStore

_OPTIONS = ClientRegistrationOptions(
    enabled=True, valid_scopes=["collective"], default_scopes=["collective"]
)
_FORBIDDEN = frozenset(
    {
        "client_id",
        "client_secret",
        "client_id_issued_at",
        "client_secret_expires_at",
        "jwks",
        "jwks_uri",
        "issuer",
    }
)


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _nonfinite(value: str) -> None:
    raise ValueError


def _validate_metadata_fields(value: dict[str, Any]) -> OAuthClientInformationFull:
    client = OAuthClientInformationFull.model_validate({**value, "client_id": "raw-validation"})
    # Reject SDK extra loss/type coercion even for optional presentation fields.
    full = client.model_dump(mode="json")
    if any(key not in full or full[key] != item for key, item in value.items()):
        raise ValueError
    return client


async def registration_endpoint(request: Request, store: OAuthTokenStore) -> Response:  # noqa: PLR0911, PLR0912 (one bounded raw boundary)
    if request.method != "POST":
        rejected = _error("invalid_request", 405)
        rejected.headers["Allow"] = "POST"
        return rejected
    try:
        types = [v for k, v in request.scope["headers"] if k.lower() == b"content-type"]
        if (
            request.scope.get("query_string")
            or len(types) != 1
            or types[0].lower() not in (b"application/json", b"application/json; charset=utf-8")
        ):
            raise ValueError
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_METADATA_BYTES:
                return _error("invalid_client_metadata", 413)
            body.extend(chunk)
        value = json.loads(
            body.decode("utf-8", "strict"), object_pairs_hook=_object, parse_constant=_nonfinite
        )
        if (
            type(value) is not dict
            or set(value) & _FORBIDDEN
            or value.get("token_endpoint_auth_method") != "none"
        ):
            raise ValueError
        redirects = value.get("redirect_uris")
        if type(redirects) is not list or not redirects:
            raise ValueError
        for uri in redirects:
            if type(uri) is not str or str(AnyUrl(uri)) != uri:
                raise ValueError
            _redirect_shape(uri)
        client = _validate_metadata_fields(value)
        sdk_body = bytes(body)
        if (
            "application_type" not in value
            and len(redirects) == 1
            and is_localhost_callback(redirects[0])
            and value.get("grant_types")
            in (["authorization_code", "refresh_token"], ["refresh_token", "authorization_code"])
            and value.get("response_types") == ["code"]
        ):
            value["application_type"] = "native"
            client = _validate_metadata_fields(value)
            sdk_body = json.dumps(
                value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
            if len(sdk_body) > MAX_METADATA_BYTES:
                return _error("invalid_client_metadata", 413)
        validate_registration_client(client)
        request._body = sdk_body
    except Exception:
        return _error("invalid_client_metadata")
    failed = False
    response: Response | None = None
    try:
        response = await RegistrationHandler(
            cast(Any, CollectiveOAuthProvider(store)), _OPTIONS
        ).handle(request)
    except RegistrationError:
        return _error("invalid_client_metadata")
    except Exception:
        failed = True
    if failed or response is None:
        return _error("registration_unavailable", 503)
    if response.status_code >= HTTPStatus.BAD_REQUEST:
        return _error("invalid_client_metadata", response.status_code)
    request.state.collective_audited = True
    response.headers.update({"Cache-Control": "no-store", "Pragma": "no-cache"})
    return response
