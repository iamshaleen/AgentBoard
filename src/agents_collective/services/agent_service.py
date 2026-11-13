"""Owned OAuth registration and explicit read grants; no delegated human management."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.api_keys import require_admitted_owner
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import AgentNotFound, CollectiveError, QuotaExceeded, ValidationFailed
from agents_collective.models import (
    Agent,
    AgentTaskGrant,
    AgentWorkspace,
    Member,
    MessagingGrant,
    OAuthClient,
    OAuthTokenFamily,
    Workspace,
)
from agents_collective.models.agent import WORKSPACE_GRANT_CAP
from agents_collective.security.secret_scan import require_clean
from agents_collective.services import member_service, workspace_service
from agents_collective.services.authz import (
    AgentActor,
    HumanActor,
    agent_workspace_query,
    require_member,
)
from agents_collective.services.events import EventDraft, commit_with_events
from agents_collective.services.untrusted import peer_text

_RETAINED_CAP = 100
_MAX_PAGE_SIZE = 50
_MAX_RAW_NAME = 1024
_MAX_NAME = 40


def _id(value: str) -> str:
    try:
        return member_service.canonical_id(value)
    except CollectiveError:
        raise AgentNotFound() from None


async def _owner(db: AsyncSession, actor: HumanActor, settings: CollectiveSettings) -> None:
    if not isinstance(actor, HumanActor):
        raise AgentNotFound()
    from agents_collective.models import User

    await db.scalar(
        select(User)
        .where(User.id == actor.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    await require_admitted_owner(db, settings, actor.user_id)


async def _connection(
    db: AsyncSession, store: OAuthTokenStore, user_id: str, family_id: str
) -> OAuthTokenFamily:
    family = await store.active_family_in_transaction(db, family_id)
    if family is None or family.owner_user_id != user_id:
        raise AgentNotFound()
    return family


async def _owned(
    db: AsyncSession, actor: HumanActor, agent_id: str, *, enabled: bool = False
) -> Agent:
    agent = await db.scalar(
        select(Agent)
        .where(
            Agent.id == _id(agent_id), Agent.user_id == actor.user_id, Agent.deleted_at.is_(None)
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if agent is None or (
        enabled and (agent.disabled_at is not None or agent.oauth_family_id is None)
    ):
        raise AgentNotFound()
    return agent


def _agent_out(agent: Agent) -> dict[str, Any]:
    return {
        "id": agent.id,
        "name": agent.name,
        "created_at": workspace_service._iso(agent.created_at),
        "disabled": agent.disabled_at is not None,
        "connected": agent.oauth_family_id is not None,
        "untrusted_fields": ["/name"],
    }


def _page(limit: int, cursor: str | None) -> str | None:
    if type(limit) is not int or not 1 <= limit <= _MAX_PAGE_SIZE:
        raise ValidationFailed()
    return _id(cursor) if cursor is not None else None


async def list_connections(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    store: OAuthTokenStore,
    *,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    await _owner(db, actor, settings)
    after = _page(limit, cursor)
    query = select(OAuthTokenFamily).where(OAuthTokenFamily.owner_user_id == actor.user_id)
    if after:
        query = query.where(OAuthTokenFamily.id > after)
    rows = (await db.scalars(query.order_by(OAuthTokenFamily.id).limit(limit + 1))).all()
    items = []
    for family in rows[:limit]:
        if await store.active_family_in_transaction(db, family.id) is None:
            continue
        client = await db.get(OAuthClient, family.client_id)
        label, _ = member_service.label(
            str((client.client_metadata if client else {}).get("client_name", "OAuth connection"))
        )
        items.append(
            {
                "id": family.id,
                "label": label,
                "created_at": workspace_service._iso(family.created_at),
            }
        )
    return {
        "items": items,
        "next_cursor": rows[limit - 1].id if len(rows) > limit else None,
        "untrusted_fields": [f"/items/{i}/label" for i in range(len(items))],
    }


async def list_for_user(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    *,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    await _owner(db, actor, settings)
    after = _page(limit, cursor)
    query = select(Agent).where(Agent.user_id == actor.user_id, Agent.deleted_at.is_(None))
    if after:
        query = query.where(Agent.id > after)
    rows = (await db.scalars(query.order_by(Agent.id).limit(limit + 1))).all()
    items = [_agent_out(a) for a in rows[:limit]]
    grants = (
        await db.scalars(
            select(AgentWorkspace).where(AgentWorkspace.agent_id.in_([a.id for a in rows[:limit]]))
        )
    ).all()
    # Batch only currently visible workspace names; stale grants retain opaque removal IDs.
    options = (
        await db.execute(
            select(
                Workspace.id,
                Workspace.name,
                Member.id.label("member_id"),
                Member.role,
                Workspace.state,
            )
            .join(Member, Member.workspace_id == Workspace.id)
            .where(
                Member.user_id == actor.user_id,
                Member.left_at.is_(None),
                Member.revoked_at.is_(None),
                Workspace.state != "deleting",
            )
            .order_by(Workspace.id)
            .limit(50)
        )
    ).all()
    names = {(r.id, r.member_id): r.name for r in options}
    for item in items:
        item["grants"] = [
            {
                "workspace_id": g.workspace_id,
                "expected_member_id": g.member_id,
                "permission": g.permission,
                "workspace_name": names.get((g.workspace_id, g.member_id)),
            }
            for g in grants
            if g.agent_id == item["id"]
        ]
    return {
        "items": items,
        "next_cursor": rows[limit - 1].id if len(rows) > limit else None,
        "workspaces": [
            {
                "id": r.id,
                "name": r.name,
                "expected_member_id": r.member_id,
                "task_write_allowed": r.role != "viewer",
            }
            for r in options
            if r.state == "active"
        ],
        "untrusted_fields": [f"/items/{i}/name" for i in range(len(items))]
        + [f"/workspaces/{i}/name" for i in range(sum(r.state == "active" for r in options))]
        + [
            f"/items/{i}/grants/{j}/workspace_name"
            for i, item in enumerate(items)
            for j in range(len(item["grants"]))
        ],
    }


async def register(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    store: OAuthTokenStore,
    family_id: str,
    name: str,
) -> dict[str, Any]:
    if not isinstance(name, str) or len(name) > _MAX_RAW_NAME:
        raise ValidationFailed()
    normalized = peer_text(name, name=True)
    require_clean(name, normalized)
    if not 1 <= len(normalized) <= _MAX_NAME:
        raise ValidationFailed()
    await _owner(db, actor, settings)
    family = await _connection(db, store, actor.user_id, _id(family_id))
    await db.scalar(
        select(OAuthTokenFamily)
        .where(OAuthTokenFamily.id == family.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    existing = await db.scalar(select(Agent).where(Agent.oauth_family_id == family.id))
    if existing is not None:
        if (
            existing.user_id == actor.user_id
            and existing.name == normalized
            and existing.disabled_at is None
        ):
            return {**_agent_out(existing), "changed": False}
        raise CollectiveError(
            "agent_conflict", 409, "Agent registration conflicts with an existing registration."
        )
    counts = (
        await db.execute(
            select(
                func.count(Agent.id), func.count(Agent.id).filter(Agent.disabled_at.is_(None))
            ).where(Agent.user_id == actor.user_id, Agent.deleted_at.is_(None))
        )
    ).one()
    if counts[0] >= _RETAINED_CAP or counts[1] >= settings.max_agents_per_user:
        raise QuotaExceeded()
    if await db.scalar(
        select(Agent.id).where(Agent.user_id == actor.user_id, Agent.name == normalized)
    ):
        raise CollectiveError(
            "agent_conflict", 409, "Agent registration conflicts with an existing registration."
        )
    agent = Agent(
        id=str(uuid4()),
        user_id=actor.user_id,
        name=normalized,
        oauth_family_id=family.id,
        created_at=utcnow(),
    )
    db.add(agent)
    member_service.audit(db, actor, "agent.registered", agent.id)
    await db.flush()
    return {**_agent_out(agent), "changed": True}


async def disable(
    db: AsyncSession, actor: HumanActor, settings: CollectiveSettings, agent_id: str
) -> dict[str, Any]:
    await _owner(db, actor, settings)
    agent = await _owned(db, actor, agent_id)
    changed = agent.disabled_at is None
    if changed:
        from agents_collective.services.task_grant_service import invalidate

        await invalidate(db, agent_id=agent.id)
        agent.disabled_at = utcnow()
        member_service.audit(db, actor, "agent.disabled", agent.id)
    return {"id": agent.id, "changed": changed}


async def grant_workspace(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    store: OAuthTokenStore,
    workspace_id: str,
    agent_id: str,
    expected_member_id: str,
    permission: str,
) -> dict[str, Any]:
    if permission != "workspace:read":
        raise ValidationFailed()
    await _owner(db, actor, settings)
    _, member = await require_member(
        db, actor, member_service.canonical_id(workspace_id), for_write=True, lock_workspace=True
    )
    if member.id != _id(expected_member_id):
        raise AgentNotFound()
    agent = await _owned(db, actor, agent_id, enabled=True)
    await _connection(db, store, actor.user_id, agent.oauth_family_id or "")
    grant = await db.get(
        AgentWorkspace, (agent.id, workspace_id), populate_existing=True, with_for_update=True
    )
    if grant is not None and grant.member_id == member.id:
        return {"id": agent.id, "workspace_id": workspace_id, "changed": False}
    if grant is None:
        count = await db.scalar(
            select(func.count())
            .select_from(AgentWorkspace)
            .where(AgentWorkspace.agent_id == agent.id)
        )
        if (count or 0) >= WORKSPACE_GRANT_CAP:
            raise QuotaExceeded()
        grant = AgentWorkspace(
            agent_id=agent.id,
            workspace_id=workspace_id,
            member_id=member.id,
            permission=permission,
            granted_at=utcnow(),
        )
        db.add(grant)
    else:
        grant.member_id, grant.granted_at = member.id, utcnow()
    return await _finish_grant(db, actor, grant, "agent.workspace_granted", member.id)


async def _finish_grant(
    db: AsyncSession, actor: HumanActor, grant: AgentWorkspace, kind: str, member_id: str | None
) -> dict[str, Any]:
    refs: dict[str, object] = {
        "agent_id": grant.agent_id,
        "workspace_id": grant.workspace_id,
        "member_id": grant.member_id,
    }
    member_service.audit(db, actor, kind, grant.agent_id, refs)
    result = {"id": grant.agent_id, "workspace_id": grant.workspace_id, "changed": True}
    await commit_with_events(
        db, [EventDraft(grant.workspace_id, kind, member_id, None, refs, "all", utcnow())]
    )
    return result


async def revoke_workspace(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    agent_id: str,
    expected_member_id: str,
) -> dict[str, Any]:
    await _owner(db, actor, settings)
    _id(workspace_id)
    _id(expected_member_id)
    # W precedes Agent even when membership is gone; removal discloses no workspace data.
    await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    agent = await _owned(db, actor, agent_id)
    grant = await db.get(
        AgentWorkspace, (agent.id, workspace_id), populate_existing=True, with_for_update=True
    )
    if grant is None:
        return {"id": agent.id, "workspace_id": workspace_id, "changed": False}
    if grant.member_id != expected_member_id:
        raise AgentNotFound()
    await db.delete(grant)
    return await _finish_grant(db, actor, grant, "agent.workspace_revoked", None)


def _grant_names(
    task_grants: list[str],
    has_messaging_grant: bool,
    member_role: str,
    workspace_state: str,
    *,
    a2a_enabled: bool,
) -> list[str]:
    permissions = ["workspace:read"]
    if "task:read" in task_grants:
        permissions.append("task:read")
    if (
        "task:write" in task_grants
        and workspace_state == "active"
        and member_role in {"owner", "admin", "member"}
    ):
        permissions.append("task:write")
    if (
        a2a_enabled
        and has_messaging_grant
        and workspace_state == "active"
        and member_role in {"owner", "admin", "member"}
    ):
        permissions.append("a2a:messaging")
    return permissions


async def project_effective_grants(
    db: AsyncSession,
    actor: AgentActor,
    workspaces: list[tuple[str, str, str, str]],
    *,
    a2a_enabled: bool,
) -> list[list[str]]:
    workspace_ids = [workspace_id for workspace_id, *_ in workspaces]
    if not workspace_ids:
        return []
    task_rows = (
        await db.execute(
            select(
                AgentTaskGrant.workspace_id,
                AgentTaskGrant.member_id,
                AgentTaskGrant.permission,
            ).where(
                AgentTaskGrant.agent_id == actor.agent_id,
                AgentTaskGrant.workspace_id.in_(workspace_ids),
                AgentTaskGrant.oauth_family_id == actor.family_id,
            )
        )
    ).all()
    messaging_rows = (
        await db.execute(
            select(MessagingGrant.workspace_id, MessagingGrant.member_id).where(
                MessagingGrant.agent_id == actor.agent_id,
                MessagingGrant.workspace_id.in_(workspace_ids),
            )
        )
    ).all()
    tasks_by_workspace: dict[str, list[tuple[str, str]]] = {}
    for workspace_id, member_id, permission in task_rows:
        tasks_by_workspace.setdefault(workspace_id, []).append((member_id, permission))
    messaging_by_workspace = {workspace_id: member_id for workspace_id, member_id in messaging_rows}
    return [
        _grant_names(
            [
                permission
                for grant_member, permission in tasks_by_workspace.get(workspace_id, [])
                if grant_member == member_id
            ],
            messaging_by_workspace.get(workspace_id) == member_id,
            member_role,
            workspace_state,
            a2a_enabled=a2a_enabled,
        )
        for workspace_id, workspace_state, member_id, member_role in workspaces
    ]


async def get_workspace(
    db: AsyncSession, actor: AgentActor, workspace_id: str, *, a2a_enabled: bool
) -> dict[str, Any]:
    result, member = await workspace_service.get_agent_workspace(db, actor, workspace_id)
    result["effective_grants"] = (
        await project_effective_grants(
            db,
            actor,
            [(result["id"], result["state"], member.id, member.role)],
            a2a_enabled=a2a_enabled,
        )
    )[0]
    return result


async def list_workspaces(
    db: AsyncSession, actor: AgentActor, *, a2a_enabled: bool
) -> dict[str, Any]:
    # The runner already holds the owner lock. Match the grant mutation lock order.
    candidates = (
        await db.scalars(
            select(AgentWorkspace.workspace_id)
            .where(AgentWorkspace.agent_id == actor.agent_id)
            .order_by(AgentWorkspace.workspace_id)
            .limit(WORKSPACE_GRANT_CAP)
        )
    ).all()
    await db.execute(
        select(Workspace.id)
        .where(Workspace.id.in_(candidates))
        .order_by(Workspace.id)
        .with_for_update()
    )
    await db.execute(select(Agent.id).where(Agent.id == actor.agent_id).with_for_update())
    await db.execute(
        select(AgentWorkspace.workspace_id)
        .where(
            AgentWorkspace.agent_id == actor.agent_id,
            AgentWorkspace.workspace_id.in_(candidates),
        )
        .order_by(AgentWorkspace.workspace_id)
        .with_for_update()
    )
    summaries = select(
        Workspace.id,
        Workspace.name,
        Workspace.state,
        Workspace.secret_scan,
        Workspace.created_at,
        Member.id,
        Member.role,
    )
    rows = (
        await db.execute(
            agent_workspace_query(summaries, actor)
            .where(Workspace.id.in_(candidates))
            .order_by(Workspace.id)
        )
    ).all()
    items = [
        {
            "id": wid,
            "name": name,
            "state": state,
            "secret_scan": scan,
            "created_at": workspace_service._iso(created),
        }
        for wid, name, state, scan, created, member_id, member_role in rows
    ]
    effective_grants = await project_effective_grants(
        db,
        actor,
        [
            (wid, state, member_id, member_role)
            for wid, _name, state, _scan, _created, member_id, member_role in rows
        ],
        a2a_enabled=a2a_enabled,
    )
    for item, grants in zip(items, effective_grants, strict=True):
        item["effective_grants"] = grants
    return {
        "items": items,
        "untrusted_fields": [f"/items/{index}/name" for index in range(len(items))],
    }
