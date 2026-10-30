"""Request-private registration/authorization bridge; no browser identity authority."""

from __future__ import annotations

from urllib.parse import urlencode

from mcp.server.auth.provider import AuthorizationParams, AuthorizeError
from mcp.shared.auth import OAuthClientInformationFull

from agents_collective.auth.authorization import (
    OAuthAuthorizationRequests,
    validate_authorization_request,
)
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.oauth_tokens import OAuthTokenStore


class CollectiveOAuthProvider:
    def __init__(self, store: OAuthTokenStore, raw: dict[str, str] | None = None) -> None:
        self.store = store
        self.raw = raw
        self.registry = OAuthClientRegistry(store.factory)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        await self.registry.register_client(client_info)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        try:
            return await self.registry.get_client(client_id)
        except Exception:  # noqa: S110 (detach opaque store failures before SDK)
            pass
        raise AuthorizeError("temporarily_unavailable", "OAuth request unavailable.")

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        failed = False
        result = None
        try:
            raw = self.raw
            if raw is None:
                raise AuthorizeError("invalid_request", "Invalid OAuth request.")
            bound = validate_authorization_request(client, params, self.store.settings)
            if (
                raw["client_id"] != bound.client_id
                or raw.get("redirect_uri", bound.redirect_uri) != bound.redirect_uri
                or ("redirect_uri" in raw) != bound.redirect_uri_provided_explicitly
                or raw.get("scope", "collective") != "collective"
                or raw.get("resource", bound.resource) != bound.resource
                or raw.get("state") != bound.state
                or raw.get("code_challenge") != bound.code_challenge
            ):
                raise AuthorizeError("invalid_request", "Invalid OAuth request.")
            result = await OAuthAuthorizationRequests(
                self.store.factory, self.store.settings
            ).create(client, params)
        except AuthorizeError:
            raise
        except Exception:
            failed = True
        if failed or result is None:
            raise AuthorizeError("temporarily_unavailable", "OAuth request unavailable.")
        return (
            self.store.settings.public_base_url
            + "/oauth/consent?"
            + urlencode({"pending": result.handle})
        )
