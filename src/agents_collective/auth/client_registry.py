"""Unmounted public-client registry owning commit, cleanup and safe failure boundaries."""

from __future__ import annotations

import sqlite3

from mcp.server.auth.provider import RegistrationError
from mcp.shared.auth import OAuthClientInformationFull
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.client_info import _valid_client_id, validate_registration_client
from agents_collective.auth.oauth_clients import client_from_row, client_to_row
from agents_collective.models.oauth import OAuthClient


class OAuthClientStoreUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("OAuth client store unavailable.")


def _duplicate_client_id(error: IntegrityError) -> bool:
    original = error.orig
    if original is None:
        return False
    if isinstance(original, sqlite3.IntegrityError):
        return (
            getattr(original, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY
            and str(original) == "UNIQUE constraint failed: ac_oauth_clients.client_id"
        )
    # asyncpg's SQLAlchemy wrapper carries constraint diagnostics on its cause.
    for candidate in (original, original.__cause__):
        if (
            getattr(candidate, "sqlstate", None) == "23505"
            and getattr(candidate, "constraint_name", None) == "pk_ac_oauth_clients"
        ):
            return True
    return False


class OAuthClientRegistry:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        validate_registration_client(client_info)
        row = client_to_row(client_info)
        duplicate = False
        failed = False
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(row)
        except IntegrityError as error:
            duplicate = _duplicate_client_id(error)
            failed = True
        except (SQLAlchemyError, OSError):
            failed = True
        if duplicate:
            raise RegistrationError("invalid_client_metadata", "Invalid OAuth client metadata.")
        if failed:
            raise OAuthClientStoreUnavailable()

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if not _valid_client_id(client_id):
            return None
        failed = False
        client = None
        try:
            async with self._sessionmaker() as session, session.begin():
                row = await session.get(OAuthClient, client_id)
                if row is not None:
                    try:
                        client = client_from_row(row)
                        validate_registration_client(client)
                    except (ValueError, RegistrationError):
                        client = None
        except (SQLAlchemyError, OSError):
            failed = True
        if failed:
            raise OAuthClientStoreUnavailable()
        return client
