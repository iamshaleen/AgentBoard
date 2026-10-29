"""Fixed-origin Supabase Auth REST adapter for Google PKCE login."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx

from agents_collective.config import CollectiveSettings

_MAX_RESPONSE_BYTES = 64 * 1024
_MAX_CODE_LENGTH = 4096
_MAX_VERIFIER_LENGTH = 128
_MAX_ACCESS_TOKEN_LENGTH = 16384
_SUCCESS_MIN = 200
_SUCCESS_MAX = 300
_RESPONSE_CHUNK_BYTES = 8192
_SAFE_NAME = re.compile(r"[\x00-\x1f\x7f]")
_RFC3339 = re.compile(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})")


def _subject(value: object) -> str:
    if not isinstance(value, str):
        return ""
    try:
        return str(UUID(value))
    except ValueError:
        return ""


def _confirmed(value: object) -> bool:
    if not isinstance(value, str) or not _RFC3339.fullmatch(value):
        return False
    try:
        return datetime.fromisoformat(value.upper()).utcoffset() is not None
    except ValueError:
        return False


class AuthFailure(Exception):
    """Untrusted or failed upstream Auth response; safe for a generic user-facing refusal."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(message)


class SupabaseAuthClient:
    def __init__(
        self,
        settings: CollectiveSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._client = client
        self._transport = transport

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @asynccontextmanager
    async def _request_client(self) -> AsyncIterator[httpx.AsyncClient]:
        if self._client is None:
            self._client = httpx.AsyncClient(
                transport=self._transport,
                timeout=httpx.Timeout(8.0, connect=3.0),
                trust_env=False,
                follow_redirects=False,
                verify=True,
            )
        yield self._client

    def authorize_url(self, verifier: str) -> str:
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        query = urlencode(
            {
                "provider": "google",
                "code_challenge": challenge,
                "code_challenge_method": "s256",
                "redirect_to": f"{self.settings.public_base_url}/auth/callback",
            }
        )
        return f"{self.settings.supabase_url}/auth/v1/authorize?{query}"

    async def exchange_code(self, code: str, verifier: str) -> str:
        if (
            not code
            or len(code) > _MAX_CODE_LENGTH
            or not verifier
            or len(verifier) > _MAX_VERIFIER_LENGTH
        ):
            raise AuthFailure("invalid authorization response")
        data = await self._transport_request(
            "POST",
            "/auth/v1/token?grant_type=pkce",
            json_body={"auth_code": code, "code_verifier": verifier},
            bearer=None,
        )
        # Exchange yields secrets only long enough to perform the server-side user lookup.
        token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        expires_in = data.get("expires_in")
        token_type = data.get("token_type")
        if (
            not isinstance(token, str)
            or not token
            or len(token) > _MAX_ACCESS_TOKEN_LENGTH
            or not isinstance(token_type, str)
            or token_type.lower() != "bearer"
            or not isinstance(refresh_token, str)
            or not refresh_token
            or type(expires_in) is not int
            or expires_in <= 0
            or not isinstance(data.get("user"), dict)
        ):
            raise AuthFailure("invalid token response")
        if not _subject(data["user"].get("id")):
            raise AuthFailure("invalid token response")
        return token

    async def get_user(self, access_token: str) -> dict[str, str | None]:
        data = await self._transport_request("GET", "/auth/v1/user", bearer=access_token)
        subject = _subject(data.get("id"))
        metadata = data.get("user_metadata")
        app_metadata = data.get("app_metadata")
        identities = data.get("identities")
        if (
            not subject
            or data.get("is_anonymous") is not False
            or not _confirmed(data.get("email_confirmed_at"))
            or not isinstance(app_metadata, dict)
            or app_metadata.get("provider") != "google"
            or not isinstance(identities, list)
            or not identities
            or not all(isinstance(item, dict) for item in identities)
        ):
            raise AuthFailure("identity verification failed")
        if any(item.get("provider") != "google" for item in identities):
            raise AuthFailure("identity provider is not allowed")
        email = data.get("email")
        if email is not None and not isinstance(email, str):
            raise AuthFailure("identity verification failed")
        display: str | None = None
        if isinstance(metadata, Mapping):
            candidate = metadata.get("full_name") or metadata.get("name")
            if isinstance(candidate, str):
                display = _SAFE_NAME.sub("", candidate)[:200] or None
        project = self.settings.supabase_url.removeprefix("https://").removesuffix(".supabase.co")
        return {
            "id": subject,
            "issuer": f"https://{project}.supabase.co/auth/v1",
            "email": email,
            "display_name": display,
        }

    async def _transport_request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, str] | None = None,
        bearer: str | None,
    ) -> dict[str, Any]:
        headers = {
            "apikey": self.settings.supabase_publishable_key.get_secret_value(),
            "Accept": "application/json",
        }
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        response_status: int | None = None
        try:
            async with (
                self._request_client() as client,
                client.stream(
                    method, self.settings.supabase_url + path, headers=headers, json=json_body
                ) as response,
            ):
                response_status = response.status_code
                if (
                    not _SUCCESS_MIN <= response.status_code < _SUCCESS_MAX
                    or "location" in response.headers
                ):
                    raise AuthFailure(
                        "upstream Auth request failed", status_code=response.status_code
                    )
                body = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=_RESPONSE_CHUNK_BYTES):
                    if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                        raise AuthFailure(
                            "upstream Auth response too large", status_code=response.status_code
                        )
                    body.extend(chunk)
        except httpx.RequestError:
            raise AuthFailure("upstream Auth transport failed") from None
        try:
            decoded = json.loads(body)
        except (ValueError, UnicodeDecodeError) as exc:
            raise AuthFailure(
                "invalid upstream Auth response", status_code=response_status
            ) from exc
        if not isinstance(decoded, dict):
            raise AuthFailure("invalid upstream Auth response", status_code=response_status)
        return decoded
