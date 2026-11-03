"""Owned human task consent; removals are membership-generation fenced."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.api.schemas import TaskGrantInput
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import AgentNotFound, ForbiddenRole, QuotaExceeded, ValidationFailed
from agents_collective.models import AgentTaskGrant, Workspace
from agents_collective.services import agent_service, member_service
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.events import EventDraft, commit_with_events

_GRANT_WORKSPACE_CAP = 10

Revalidate = Callable[[], Awaitable[None]]


async def invalidate(
    db: AsyncSession,
    *,
    member_id: str | None = None,
    agent_id: str | None = None,
    family_id: str | None = None,
    write_only: bool = False,
) -> None:
    query = delete(AgentTaskGrant)
    if member_id is not None:
        query = query.where(AgentTaskGrant.member_id == member_id)
    elif agent_id is not None:
        query = query.where(AgentTaskGrant.agent_id == agent_id)
    elif family_id is not None:
        query = query.where(AgentTaskGrant.oauth_family_id == family_id)
    else:
        raise ValueError("invalidation identity required")
    if write_only:
        query = query.where(AgentTaskGrant.permission == "task:write")
    await db.execute(query)


async def _change(  # noqa: PLR0912
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    store: OAuthTokenStore | None,
    workspace_id: str,
    agent_id: str,
    expected_member_id: str,
    permissions: list[str],
    *,
    removing: bool,
    revalidate: Revalidate,
) -> dict[str, Any]:
    try:
        payload = TaskGrantInput.model_validate(
            dict(expected_member_id=expected_member_id, permissions=permissions)
        )
    except ValidationError:
        raise ValidationFailed() from None
    workspace_id = member_service.canonical_id(workspace_id)
    await agent_service._owner(db, actor, settings)
    await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    agent = await agent_service._owned(db, actor, agent_id, enabled=not removing)
    rows = (
        await db.scalars(
            select(AgentTaskGrant)
            .where(AgentTaskGrant.agent_id == agent.id, AgentTaskGrant.workspace_id == workspace_id)
            .order_by(AgentTaskGrant.permission)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    member = None
    if not removing:
        _, member = await require_member(
            db, actor, workspace_id, for_write=True, lock_workspace=True
        )
        await db.refresh(member, with_for_update=True)
    await revalidate()
    if not removing:
        if member is None or member.id != payload.expected_member_id:
            raise AgentNotFound()
        if "task:write" in permissions and member.role == "viewer":
            raise ForbiddenRole()
        if store is None:
            raise AgentNotFound()
        await agent_service._connection(db, store, actor.user_id, agent.oauth_family_id or "")
        count = await db.scalar(
            select(func.count(func.distinct(AgentTaskGrant.workspace_id))).where(
                AgentTaskGrant.agent_id == agent.id
            )
        )
        if not rows and (count or 0) >= _GRANT_WORKSPACE_CAP:
            raise QuotaExceeded()
    changed = False
    for permission in sorted(permissions):
        row = next((r for r in rows if r.permission == permission), None)
        if removing:
            if row is not None and row.member_id == payload.expected_member_id:
                await db.delete(row)
                changed = True
        elif (
            row is None
            or row.member_id != payload.expected_member_id
            or row.oauth_family_id != agent.oauth_family_id
        ):
            if row is not None:
                await db.delete(row)
                await db.flush()
            db.add(
                AgentTaskGrant(
                    agent_id=agent.id,
                    workspace_id=workspace_id,
                    permission=permission,
                    member_id=payload.expected_member_id,
                    oauth_family_id=agent.oauth_family_id,
                    granted_at=utcnow(),
                )
            )
            changed = True
    result = dict(id=agent.id, workspace_id=workspace_id, changed=changed)
    if changed:
        kind = "agent.task_revoked" if removing else "agent.task_granted"
        refs: dict[str, object] = dict(
            agent_id=agent.id, workspace_id=workspace_id, member_id=payload.expected_member_id
        )
        member_service.audit(db, actor, kind, agent.id, refs)
        await commit_with_events(
            db,
            [
                EventDraft(
                    workspace_id, kind, member.id if member else None, None, refs, "all", utcnow()
                )
            ],
        )
    return result


async def grant(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    store: OAuthTokenStore,
    workspace_id: str,
    agent_id: str,
    *,
    expected_member_id: str,
    permissions: list[str],
    revalidate: Revalidate,
) -> dict[str, Any]:
    return await _change(
        db,
        actor,
        settings,
        store,
        workspace_id,
        agent_id,
        expected_member_id,
        permissions,
        removing=False,
        revalidate=revalidate,
    )


async def revoke(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    agent_id: str,
    *,
    expected_member_id: str,
    permissions: list[str],
    revalidate: Revalidate,
) -> dict[str, Any]:
    return await _change(
        db,
        actor,
        settings,
        None,
        workspace_id,
        agent_id,
        expected_member_id,
        permissions,
        removing=True,
        revalidate=revalidate,
    )


async def list_controls(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    *,
    revalidate: Revalidate,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    await agent_service._owner(db, actor, settings)
    data = await agent_service.list_for_user(db, actor, settings, limit=limit, cursor=cursor)
    return await attach_controls(db, actor, settings, data, revalidate=revalidate)


async def attach_controls(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    data: dict[str, Any],
    *,
    revalidate: Revalidate,
) -> dict[str, Any]:
    await revalidate()
    ids = [a["id"] for a in data["items"]]
    rows = (
        await db.scalars(
            select(AgentTaskGrant)
            .where(AgentTaskGrant.agent_id.in_(ids))
            .order_by(
                AgentTaskGrant.agent_id, AgentTaskGrant.workspace_id, AgentTaskGrant.permission
            )
        )
    ).all()
    controls = {**data, "items": [dict(item) for item in data["items"]]}
    for agent in controls["items"]:
        agent["task_grants"] = [
            dict(
                workspace_id=g.workspace_id, expected_member_id=g.member_id, permission=g.permission
            )
            for g in rows
            if g.agent_id == agent["id"]
        ]
    return controls
