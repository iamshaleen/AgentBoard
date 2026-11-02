"""ORM models. Importing this package registers every `ac_*` table on `Base.metadata`."""

from __future__ import annotations

from agents_collective.models.agent import Agent, AgentWorkspace
from agents_collective.models.api_keys import ApiKey
from agents_collective.models.auth import AuthAdmission, ConsoleSession, LoginPending
from agents_collective.models.events import Audit, Event
from agents_collective.models.identity import Identity, User
from agents_collective.models.invite import Invite, InviteRedemption, JoinPending
from agents_collective.models.messaging import A2ATask, MessagingGrant
from agents_collective.models.oauth import (
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthClientActivity,
    OAuthConsent,
    OAuthPendingAuthorization,
    OAuthTokenFamily,
    OAuthTokenPair,
)
from agents_collective.models.workspace import Member, Workspace

__all__ = [
    "A2ATask",
    "MessagingGrant",
    "Agent",
    "AgentWorkspace",
    "ApiKey",
    "Audit",
    "AuthAdmission",
    "ConsoleSession",
    "Identity",
    "Invite",
    "InviteRedemption",
    "JoinPending",
    "Event",
    "Member",
    "LoginPending",
    "OAuthAuthorizationCode",
    "OAuthClient",
    "OAuthClientActivity",
    "OAuthConsent",
    "OAuthPendingAuthorization",
    "OAuthTokenFamily",
    "OAuthTokenPair",
    "User",
    "Workspace",
]
