"""Bounded public registration policy, separate from lossless storage conversion."""

from __future__ import annotations

import json
import warnings
from urllib.parse import urlsplit

from mcp.server.auth.provider import RegistrationError
from mcp.shared.auth import InvalidRedirectUriError, InvalidScopeError, OAuthClientInformationFull
from pydantic import AnyUrl

from agents_collective.auth.oauth_clients import client_to_row

MAX_CLIENT_ID_BYTES = 256
MAX_METADATA_BYTES = 16 * 1024
MAX_REDIRECTS = 10
MAX_REDIRECT_BYTES = 2048
_ASCII_SPACE = 32
_ASCII_DEL = 127
_MAX_PORT = 65535
_METADATA_ERROR = "Invalid OAuth client metadata."
_REDIRECT_ERROR = "Invalid OAuth redirect URI."
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _valid_client_id(value: object) -> bool:
    try:
        return (
            type(value) is str
            and 0 < len(value.encode("utf-8")) <= MAX_CLIENT_ID_BYTES
            and not any(ord(char) < _ASCII_SPACE or ord(char) == _ASCII_DEL for char in value)
        )
    except UnicodeError:
        return False


def is_localhost_callback(uri: str) -> bool:
    """Match the literal callback without accepting URL parser normalization."""
    try:
        port = urlsplit(uri).port
    except ValueError:
        return False
    return (
        port is not None and 1 <= port <= _MAX_PORT and uri == (f"http://localhost:{port}/callback")
    )


def _validate_redirect_uri(uri: str, application_type: str) -> None:
    valid = False
    try:
        parsed = urlsplit(uri)
        host = parsed.hostname
        port = parsed.port
        valid = (
            0 < len(uri.encode("utf-8")) <= MAX_REDIRECT_BYTES
            and not any(ord(char) <= _ASCII_SPACE or ord(char) == _ASCII_DEL for char in uri)
            and not any(char in uri for char in ("#", "*", "\\"))
            and host is not None
            and "%" not in host
            and parsed.username is None
            and parsed.password is None
            and (port is None or 1 <= port <= _MAX_PORT)
            and (
                parsed.scheme == "https"
                or (
                    parsed.scheme == "http"
                    and application_type == "native"
                    and port is not None
                    and host in LOOPBACK_HOSTS
                )
            )
        )
    except (ValueError, UnicodeError):
        pass
    if not valid:
        raise RegistrationError("invalid_redirect_uri", _REDIRECT_ERROR)


def validate_registration_client(client: OAuthClientInformationFull) -> None:
    """Validate SDK-serialized intent without mutation, fetching or granting authority."""
    valid = False
    redirects: list[str] = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            row = client_to_row(client)
        metadata = row.client_metadata
        redirects = metadata["redirect_uris"]
        issued = client.client_id_issued_at
        grants = metadata["grant_types"]
        valid = (
            _valid_client_id(client.client_id)
            and len(json.dumps(metadata, ensure_ascii=False, allow_nan=False).encode("utf-8"))
            <= MAX_METADATA_BYTES
            and metadata["token_endpoint_auth_method"] == "none"  # noqa: S105 (public auth method)
            and metadata["client_secret"] is None
            and metadata["client_secret_expires_at"] is None
            and metadata["application_type"] in ("native", "web")
            and type(grants) is list
            and "authorization_code" in grants
            and len(grants) == len(set(grants))
            and set(grants) <= {"authorization_code", "refresh_token"}
            and metadata["response_types"] == ["code"]
            and metadata["scope"] in (None, "collective")
            and metadata["issuer"] is None
            and (issued is None or (type(issued) is int and issued >= 0))
            and metadata["jwks"] is None
            and metadata["jwks_uri"] is None
            and type(redirects) is list
            and 1 <= len(redirects) <= MAX_REDIRECTS
            and len(redirects) == len(set(redirects))
        )
    except Exception:  # noqa: S110 (discard payload-bearing conversion context)
        pass
    if not valid:
        raise RegistrationError("invalid_client_metadata", _METADATA_ERROR)
    for uri in redirects:
        _validate_redirect_uri(uri, client.application_type or "")


class CollectiveClientInformation(OAuthClientInformationFull):
    """Policy for SDK-normalized URLs; raw spelling/multiplicity need a future HTTP boundary."""

    def validate_redirect_uri(self, redirect_uri: AnyUrl | None) -> AnyUrl:
        valid = False
        selected = redirect_uri
        try:
            validate_registration_client(self)
            if selected is None and self.redirect_uris and len(self.redirect_uris) == 1:
                selected = self.redirect_uris[0]
            if isinstance(selected, AnyUrl):
                text = str(selected)
                _validate_redirect_uri(text, self.application_type or "")
                requested = urlsplit(text)
                for registered in self.redirect_uris or []:
                    stored = urlsplit(str(registered))
                    if text == str(registered) or (
                        self.application_type == "native"
                        and requested.scheme == stored.scheme == "http"
                        and requested.hostname == stored.hostname
                        and requested.hostname in LOOPBACK_HOSTS
                        and requested.path == stored.path
                        and requested.query == stored.query
                    ):
                        valid = True
                        break
        except (ValueError, RegistrationError):
            pass
        if valid and selected is not None:
            return selected
        raise InvalidRedirectUriError(_REDIRECT_ERROR)

    def validate_scope(self, requested_scope: str | None) -> list[str]:
        # Default is requested authority for future consent, never a grant or Google identity.
        if self.scope in (None, "collective") and (
            requested_scope is None or requested_scope == "collective"
        ):
            return ["collective"]
        raise InvalidScopeError("Invalid OAuth scope.")


def collective_client(client: OAuthClientInformationFull) -> CollectiveClientInformation:
    """Validate before lossless subclass projection, including bypassed SDK models."""
    validate_registration_client(client)
    return CollectiveClientInformation.model_validate(client.model_dump(mode="json"))
