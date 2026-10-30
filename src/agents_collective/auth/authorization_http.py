"""Raw authorization input guard, before the SDK can normalize request authority."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qsl, unquote_to_bytes, urlsplit

from mcp.server.auth.provider import AuthorizeError
from starlette.requests import Request

_MAX_BYTES = 8192
_MAX_KEY_BYTES = 64
_MAX_VALUE_BYTES = 4096

_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")
_KEYS = frozenset(
    {
        "client_id",
        "redirect_uri",
        "response_type",
        "state",
        "scope",
        "resource",
        "code_challenge",
        "code_challenge_method",
    }
)
_RESERVED = frozenset({"code", "state", "error", "error_description"})


def strict_urlencoded(raw: bytes) -> dict[str, str]:
    """Bounded UTF8 percent parsing, preserving enough raw syntax to reject ambiguity."""
    invalid = False
    result: dict[str, str] = {}
    try:
        if len(raw) > _MAX_BYTES:
            raise ValueError
        text = raw.decode("ascii")
        if _PERCENT.search(text):
            raise ValueError
        # Reject malformed UTF8 even in field names and otherwise ignored fields.
        unquote_to_bytes(text.replace("+", " ")).decode("utf-8", "strict")
        pairs = parse_qsl(
            text,
            keep_blank_values=True,
            strict_parsing=True,
            encoding="utf-8",
            errors="strict",
            max_num_fields=32,
        )
        for key, value in pairs:
            if (
                key in result
                or not key
                or len(key) > _MAX_KEY_BYTES
                or len(value.encode("utf-8")) > _MAX_VALUE_BYTES
                or any(unicodedata.category(c) == "Cc" for c in key + value)
            ):
                raise ValueError
            result[key] = value
    except (ValueError, UnicodeError):
        invalid = True
    if invalid:
        raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
    return result


def _redirect_shape(value: str) -> None:
    bad = False
    try:
        if _PERCENT.search(value):
            raise ValueError
        decoded = unquote_to_bytes(value).decode("utf-8", "strict")
        parts = urlsplit(value)
        if (
            any(unicodedata.category(char) == "Cc" for char in decoded)
            or "\\" in value
            or parts.username is not None
            or parts.password is not None
            or parts.fragment
            or any(
                piece in (".", "..")
                for piece in unquote_to_bytes(parts.path).decode("utf-8").split("/")
            )
            or _RESERVED.intersection(
                key for key, _ in parse_qsl(parts.query, keep_blank_values=True)
            )
        ):
            raise ValueError
    except (ValueError, UnicodeError):
        bad = True
    if bad:
        raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")


async def validate_raw_authorization_request(request: Request) -> dict[str, str]:
    """Call BEFORE AuthorizationHandler/AnyUrl; errors must be mapped locally."""
    if request.method == "GET":
        raw = request.scope.get("query_string", b"")
    elif request.method == "POST":
        types = [
            value
            for key, value in request.scope.get("headers", [])
            if key.lower() == b"content-type"
        ]
        if (
            request.scope.get("query_string", b"")
            or len(types) != 1
            or types[0].lower()
            not in (
                b"application/x-www-form-urlencoded",
                b"application/x-www-form-urlencoded; charset=utf-8",
            )
        ):
            raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > _MAX_BYTES:
                raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
        raw = bytes(body)
        # The installed handler will parse the identical bounded body.
        request._body = raw
    else:
        raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
    params = strict_urlencoded(raw)
    if (
        set(params) - _KEYS
        or not params.get("client_id")
        or params.get("response_type") != "code"
        or params.get("code_challenge_method", "S256") != "S256"
    ):
        raise AuthorizeError("invalid_request", "Invalid OAuth authorization request.")
    if "redirect_uri" in params:
        _redirect_shape(params["redirect_uri"])
    return params
