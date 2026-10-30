"""ORM models. Importing this package registers every `ac_*` table on `Base.metadata`."""

from __future__ import annotations

from agents_collective.models.api_keys import ApiKey
from agents_collective.models.auth import AuthAdmission, ConsoleSession, LoginPending
from agents_collective.models.events import Audit
from agents_collective.models.identity import Identity, User
from agents_collective.models.oauth import (
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthClientActivity,
    OAuthConsent,
    OAuthPendingAuthorization,
    OAuthTokenFamily,
    OAuthTokenPair,
)

__all__ = [
    "ApiKey",
    "Audit",
    "AuthAdmission",
    "ConsoleSession",
    "Identity",
    "LoginPending",
    "OAuthAuthorizationCode",
    "OAuthClient",
    "OAuthClientActivity",
    "OAuthConsent",
    "OAuthPendingAuthorization",
    "OAuthTokenFamily",
    "OAuthTokenPair",
    "User",
]
