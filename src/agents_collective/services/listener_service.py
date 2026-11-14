"""A2A receiver enrollment and fencing under the existing messaging locks."""

from __future__ import annotations

import re
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.db import utcnow
from agents_collective.errors import AgentNotFound, CollectiveError, Unauthorized
from agents_collective.models import A2AListener, MessagingGrant, Workspace
from agents_collective.security.tokens import extract_prefix, generate_token, verify_token
from agents_collective.services import agent_service, member_service, messaging_service
from agents_collective.services.authz import HumanActor

LEASE_OPERATIONS = frozenset({"listener_acquire", "listener_renew", "listener_release"})
_CREDENTIAL_TTL = timedelta(days=7)
_LEASE_TTL = timedelta(seconds=30)
_TOKEN = re.compile(r"acl_[A-Za-z0-9_-]{8}_[A-Za-z0-9_-]{43}")


def prefix(token: str) -> str | None:
    return extract_prefix(token, scheme="acl") if _TOKEN.fullmatch(token) else None


async def control(
    db: AsyncSession,
    actor: HumanActor,
    store: OAuthTokenStore,
    workspace_id: str,
    agent_id: str,
    expected_member_id: str,
    *,
    issue: bool,
) -> dict[str, str | bool]:
    settings = store.settings
    messaging_service._enabled(settings)
    workspace_id = member_service.canonical_id(workspace_id)
    await agent_service._owner(db, actor, settings)
    await db.scalar(select(Workspace).where(Workspace.id == workspace_id).with_for_update())
    agent = await agent_service._owned(db, actor, agent_id, enabled=issue)
    scope = (agent.id, workspace_id)
    grant = await db.get(MessagingGrant, scope, populate_existing=True, with_for_update=True)
    if grant is None or grant.member_id != agent_service._id(expected_member_id):
        raise AgentNotFound()
    if issue:
        await messaging_service.require_participant(db, store, workspace_id, agent.id)
    row = await db.get(A2AListener, scope, populate_existing=True, with_for_update=True)
    result: dict[str, str | bool] = {"changed": row is not None or issue}
    if issue:
        token = generate_token("acl", pepper=settings.token_pepper.get_secret_value())
        if row is None:
            row = A2AListener(agent_id=agent.id, workspace_id=workspace_id)
            db.add(row)
        row.generation_id = grant.generation_id
        row.key_prefix, row.key_hash = token.key_prefix, token.key_hash
        row.expires_at = utcnow() + _CREDENTIAL_TTL
        row.fence = row.lease_expires_at = None
        result.update(credential=token.full_key, expiresAt=row.expires_at.isoformat())
    elif row is not None:
        await db.delete(row)
    return result


async def authenticate(
    db: AsyncSession, store: OAuthTokenStore, grant: MessagingGrant, token: str
) -> A2AListener:
    row = await db.get(
        A2AListener,
        (grant.agent_id, grant.workspace_id),
        populate_existing=True,
        with_for_update=True,
    )
    if (
        row is None
        or row.generation_id != grant.generation_id
        or row.expires_at <= utcnow()
        or not verify_token(
            token, stored_hash=row.key_hash, pepper=store.settings.token_pepper.get_secret_value()
        )
    ):
        raise Unauthorized()
    return row


def require_fence(row: A2AListener, fence: str | None) -> None:
    if (
        fence is None
        or row.fence != fence
        or row.lease_expires_at is None
        or row.lease_expires_at <= utcnow()
    ):
        raise Unauthorized()


def lease(
    row: A2AListener,
    operation: str,
    *,
    fence: str | None = None,
    takeover: bool = False,
) -> dict[str, str | bool]:
    now = utcnow()
    if operation == "listener_acquire":
        if row.lease_expires_at is not None and row.lease_expires_at > now and not takeover:
            raise CollectiveError("listener_lease_conflict", 409, "Listener lease already held.")
        row.fence = str(uuid4())
    else:
        require_fence(row, fence)
        if operation == "listener_release":
            row.fence = row.lease_expires_at = None
            return {"released": True}
    row.lease_expires_at = min(now + _LEASE_TTL, row.expires_at)
    if row.fence is None:
        raise Unauthorized()
    return {"fence": row.fence, "expiresAt": row.lease_expires_at.isoformat()}
