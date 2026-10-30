"""Request-private SDK snapshots; the durable store owns every authority decision."""

from __future__ import annotations

from dataclasses import dataclass

from mcp.server.auth.provider import AccessToken, AuthorizationCode, RefreshToken, TokenError
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy import select

from agents_collective.auth.authorization_codes import load_authorization_code_in_transaction
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.oauth_tokens import (
    CodeExchangeInput,
    OAuthTokenStore,
    TokenIdentity,
    _invalid,
)
from agents_collective.models import OAuthAuthorizationCode


@dataclass(frozen=True, slots=True, repr=False)
class RawTokenInput:
    purpose: str
    client_id: str
    grant_type: str = ""
    code: str = ""
    code_verifier: str = ""
    redirect_uri: str | None = None
    resource: str = ""
    scopes: tuple[str, ...] = ("collective",)
    token: str = ""


class LocalOAuthTokenProvider:
    def __init__(self, store: OAuthTokenStore, raw: RawTokenInput) -> None:
        self.store = store
        self.raw = raw
        self.registry = OAuthClientRegistry(store.factory)
        # Callback provenance only; all authority is re-resolved from the raw request.
        self._loaded: AuthorizationCode | AccessToken | RefreshToken | None = None

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if self.raw.purpose == "revoke":
            return await self.registry.get_retained_client_for_revocation(client_id)
        return await self.registry.get_client(client_id)

    def _code_args(self, client: OAuthClientInformationFull) -> CodeExchangeInput:
        if (
            self.raw.purpose != "token"
            or self.raw.grant_type != "authorization_code"
            or client.client_id != self.raw.client_id
        ):
            raise _invalid()
        return dict(
            code=self.raw.code,
            client=client,
            resource=self.raw.resource,
            redirect_uri=self.raw.redirect_uri,
            scopes=self.raw.scopes,
            code_verifier=self.raw.code_verifier,
        )

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        if authorization_code != self.raw.code:
            return None
        try:
            async with self.store.factory() as db, db.begin():
                binding = await load_authorization_code_in_transaction(
                    db, self.store.settings, **self._code_args(client)
                )
                row = await db.scalar(
                    select(OAuthAuthorizationCode).where(
                        OAuthAuthorizationCode.id == binding.code_id
                    )
                )
                if row is None:
                    return None
                snapshot = AuthorizationCode(
                    code=authorization_code,
                    scopes=["collective"],
                    expires_at=row.expires_at.timestamp(),
                    client_id=row.client_id,
                    code_challenge=row.code_challenge,
                    redirect_uri=AnyUrl(row.redirect_uri),
                    redirect_uri_provided_explicitly=self.raw.redirect_uri is not None,
                    resource=row.resource,
                    subject=row.owner_user_id,
                )
            self._loaded = snapshot
            return snapshot
        except TokenError:
            return None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        if (
            authorization_code is not self._loaded
            or authorization_code.code != self.raw.code
            or authorization_code.client_id != client.client_id
        ):
            raise _invalid()
        return await self.store.exchange_code(**self._code_args(client))

    @staticmethod
    def _refresh(raw: str, identity: TokenIdentity) -> RefreshToken:
        return RefreshToken(
            token=raw,
            client_id=identity.client_id,
            scopes=["collective"],
            expires_at=int(identity.refresh_expires_at.timestamp()),
            resource=identity.resource,
            subject=identity.owner_user_id,
        )

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        if client.client_id != self.raw.client_id or refresh_token != self.raw.token:
            return None
        if self.raw.purpose == "revoke":
            identity = await self.store.lookup_for_revocation(refresh_token, client.client_id)
        elif self.raw.purpose == "token" and self.raw.grant_type == "refresh_token":
            identity = await self.store.load_refresh(refresh_token, client.client_id)
        else:
            return None
        snapshot = self._refresh(refresh_token, identity) if identity else None
        self._loaded = snapshot
        return snapshot

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        if (
            refresh_token is not self._loaded
            or self.raw.purpose != "token"
            or self.raw.grant_type != "refresh_token"
            or refresh_token.token != self.raw.token
            or client.client_id != self.raw.client_id
            or scopes != list(self.raw.scopes)
        ):
            raise _invalid()
        return await self.store.rotate_refresh(
            self.raw.token, client.client_id, resource=self.raw.resource, scopes=self.raw.scopes
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        if self.raw.purpose != "revoke" or token != self.raw.token:
            return None
        identity = await self.store.lookup_for_revocation(token, self.raw.client_id)
        if identity is None:
            return None
        snapshot = AccessToken(
            token=token,
            client_id=identity.client_id,
            scopes=["collective"],
            expires_at=int(identity.access_expires_at.timestamp()),
            resource=identity.resource,
            subject=identity.owner_user_id,
        )
        self._loaded = snapshot
        return snapshot

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        if (
            token is not self._loaded
            or self.raw.purpose != "revoke"
            or token.token != self.raw.token
            or token.client_id != self.raw.client_id
        ):
            raise _invalid()
        await self.store.revoke(self.raw.token, self.raw.client_id)


class OAuthBearerStoreUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("OAuth bearer store unavailable.")


class LocalOAuthTokenVerifier:
    def __init__(self, store: OAuthTokenStore) -> None:
        self.store = store

    async def verify_token(self, token: str) -> AccessToken | None:
        failed = False
        snapshot = None
        try:
            snapshot = await self.store.load_access(token)
        except Exception:
            failed = True
        if failed:
            raise OAuthBearerStoreUnavailable()
        if snapshot is not None and (
            type(snapshot.subject) is not str
            or not snapshot.subject
            or snapshot.resource != self.store.settings.public_base_url + "/mcp"
            or not snapshot.claims
            or snapshot.claims.get("iss") != self.store.settings.public_base_url
            or snapshot.scopes != ["collective"]
        ):
            return None
        return snapshot
