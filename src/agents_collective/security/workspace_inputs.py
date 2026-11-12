"""Bounded raw-ASGI security input reader used only by workspace console routes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from fastapi import Request

from agents_collective.auth.login import console_cookie_names
from agents_collective.errors import CollectiveError, Unauthorized, ValidationFailed
from agents_collective.security.tokens import extract_prefix

ERASURE_COOKIE = "ac_erasure_status"
MAX_ERASURE_COOKIE_BYTES = 1024

_MAX_COOKIE_FIELDS = 4
_MAX_COOKIE_BYTES = 8192
_MAX_HEADER_VALUE = 256
_MAX_COOKIE_PAIRS = 32
_MAX_CONTENT_TYPE_BYTES = 128
_HANDLE_LENGTH = 43
_HANDLE_BYTES = 32
_ASCII_PRINTABLE_MIN = 32
_ASCII_PRINTABLE_MAX = 126


@dataclass(frozen=True, slots=True, repr=False)
class WorkspaceSecurityInputs:
    credential: str | None = field(repr=False)
    origin: str | None
    media_type: str | None
    media_valid: bool
    join_browser_token: str | None = field(default=None, repr=False)
    erasure_cookie: str | None = field(default=None, repr=False)


def read_workspace_security_inputs(  # noqa: PLR0912,PLR0915 (ordered raw-security policy)
    request: Request, *, write: bool = False
) -> WorkspaceSecurityInputs:
    headers = request.scope.get("headers", [])
    cookies = [value for name, value in headers if name.lower() == b"cookie"]
    origin_fields = [value for name, value in headers if name.lower() == b"origin"]
    content_fields = [value for name, value in headers if name.lower() == b"content-type"]
    csrf_names = {b"x-csrf-token", b"x-xsrf-token", b"csrf-token"}
    if len(cookies) > _MAX_COOKIE_FIELDS or sum(map(len, cookies)) > _MAX_COOKIE_BYTES:
        raise Unauthorized()
    if any(
        any(c < _ASCII_PRINTABLE_MIN or c > _ASCII_PRINTABLE_MAX for c in value)
        for value in cookies
    ):
        raise Unauthorized()
    expected, _ = console_cookie_names(request)
    counts: dict[str, list[tuple[str, str]]] = {}
    pairs = 0
    for field_value in cookies:
        for pair in field_value.decode("ascii").split(";"):
            pairs += 1
            if pairs > _MAX_COOKIE_PAIRS:
                raise Unauthorized()
            if not pair.strip():
                continue
            name, sep, value = pair.strip().partition("=")
            if not sep or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name):
                raise Unauthorized()
            if any(ch in value for ch in '"\\, '):
                raise Unauthorized()
            canonical = name[7:] if name.startswith("__Host-") else name
            if canonical in {
                "ac_join_pending",
                "ac_session",
                "ac_login_pending",
                "ac_oauth_browser",
                "ac_oauth_browser_stamp",
                ERASURE_COOKIE,
            }:
                if (
                    not value
                    or len(value)
                    > (
                        MAX_ERASURE_COOKIE_BYTES
                        if canonical == ERASURE_COOKIE
                        else _MAX_HEADER_VALUE
                    )
                    or any(ch in value for ch in '"\\, ')
                ):
                    raise Unauthorized()
                counts.setdefault(canonical, []).append((name, value))
    if any(len(values) != 1 for values in counts.values()):
        raise Unauthorized()
    erasure_values = counts.get(ERASURE_COOKIE, [])
    if erasure_values and erasure_values[0][0] != ERASURE_COOKIE:
        raise Unauthorized()
    join_values = counts.get("ac_join_pending", [])
    if join_values:
        from agents_collective.auth.sessions import join_cookie_name
        from agents_collective.services.workspace_service import _unb64

        try:
            if (
                join_values[0][0] != join_cookie_name(request.app.state.settings)
                or len(join_values[0][1]) != _HANDLE_LENGTH
                or len(_unb64(join_values[0][1])) != _HANDLE_BYTES
            ):
                raise ValueError
        except (ValueError, UnicodeError):
            raise Unauthorized() from None
    session_values = counts.get("ac_session", [])
    if session_values and session_values[0][0] != expected:
        raise Unauthorized()
    credential = session_values[0][1] if session_values else None
    if credential is not None and (
        len(credential) > _MAX_HEADER_VALUE or extract_prefix(credential, scheme="acs") is None
    ):
        raise Unauthorized()
    if len(origin_fields) > 1 or (
        origin_fields
        and (
            len(origin_fields[0]) > _MAX_HEADER_VALUE
            or any(c < _ASCII_PRINTABLE_MIN or c > _ASCII_PRINTABLE_MAX for c in origin_fields[0])
        )
    ):
        raise CollectiveError("csrf_failed", 403, "CSRF verification failed.")
    origin = origin_fields[0].decode("ascii").strip() if origin_fields else None
    if origin is not None:
        try:
            parsed = urlsplit(origin)
            if (
                origin == "null"
                or not parsed.scheme
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or "," in origin
                or " " in origin
                or parsed.username is not None
                or parsed.password is not None
                or parsed.scheme not in {"http", "https"}
            ):
                raise ValueError
        except ValueError:
            raise CollectiveError("csrf_failed", 403, "CSRF verification failed.") from None
    if len(content_fields) > 1 or (
        content_fields
        and (
            len(content_fields[0]) > _MAX_CONTENT_TYPE_BYTES
            or any(c < _ASCII_PRINTABLE_MIN or c > _ASCII_PRINTABLE_MAX for c in content_fields[0])
        )
    ):
        raise ValidationFailed()
    media = content_fields[0].decode("ascii").strip().lower() if content_fields else None
    if media is not None and "," in media:
        raise ValidationFailed()
    valid = (
        media is not None
        and re.fullmatch(
            r"application/(json|x-www-form-urlencoded)( *; *charset *= *utf-8)?", media
        )
        is not None
    )
    if valid and media is not None:
        media = media.split(";", 1)[0].strip()
    if any(name.lower() in csrf_names for name, _ in headers):
        raise CollectiveError("csrf_failed", 403, "CSRF verification failed.")
    return WorkspaceSecurityInputs(
        credential,
        origin,
        media,
        valid,
        join_values[0][1] if join_values else None,
        erasure_values[0][1] if erasure_values else None,
    )
