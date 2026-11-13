"""Human workspace membership checks; no bearer principal is accepted here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.errors import ForbiddenRole, WorkspaceNotFound
from agents_collective.models import Agent, AgentWorkspace, Member, User, Workspace

ROLE_ORDER = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}


@dataclass(frozen=True, slots=True)
class HumanActor:
    user_id: str


@dataclass(frozen=True, slots=True)
class AgentActor:
    user_id: str
    agent_id: str
    family_id: str


def agent_workspace_query[Row: tuple[Any, ...]](
    statement: Select[Row], actor: AgentActor
) -> Select[Row]:
    return (
        statement.select_from(Workspace)
        .join(AgentWorkspace, AgentWorkspace.workspace_id == Workspace.id)
        .join(Agent, Agent.id == AgentWorkspace.agent_id)
        .join(Member, Member.id == AgentWorkspace.member_id)
        .join(User, User.id == Agent.user_id)
        .where(
            Workspace.state.in_(("active", "archived")),
            Agent.id == actor.agent_id,
            Agent.user_id == actor.user_id,
            Agent.oauth_family_id == actor.family_id,
            Agent.disabled_at.is_(None),
            User.disabled_at.is_(None),
            AgentWorkspace.permission == "workspace:read",
            Member.workspace_id == Workspace.id,
            Member.user_id == actor.user_id,
            Member.role.in_(tuple(ROLE_ORDER)),
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
        )
    )


async def require_agent_workspace(
    db: AsyncSession, actor: AgentActor, workspace_id: str, *, permission: str
) -> tuple[Workspace, Member]:
    if not isinstance(actor, AgentActor) or permission != "workspace:read":
        raise ForbiddenRole()
    await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    agent = await db.scalar(
        select(Agent)
        .where(Agent.id == actor.agent_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    await db.get(
        AgentWorkspace, (actor.agent_id, workspace_id), populate_existing=True, with_for_update=True
    )
    owner = await db.get(User, actor.user_id, populate_existing=True)
    if agent is None or owner is None or owner.disabled_at is not None:
        raise WorkspaceNotFound()
    row = (
        await db.execute(
            agent_workspace_query(select(Workspace, Member), actor)
            .where(Workspace.id == workspace_id)
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise WorkspaceNotFound()
    return row[0], row[1]


async def require_member(
    db: AsyncSession,
    actor: HumanActor,
    workspace_id: str,
    *,
    min_role: str = "viewer",
    for_write: bool = False,
    lock_workspace: bool = False,
) -> tuple[Workspace, Member]:
    if not isinstance(actor, HumanActor):
        raise ForbiddenRole()
    if lock_workspace:
        await db.scalar(
            select(Workspace)
            .where(Workspace.id == workspace_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    pair = await db.execute(
        select(Workspace, Member)
        .join(Member, Member.workspace_id == Workspace.id)
        .where(
            Workspace.id == workspace_id,
            Workspace.state != "deleting",
            Member.user_id == actor.user_id,
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
        )
        .execution_options(populate_existing=True)
    )
    row = pair.first()
    if row is None:
        raise WorkspaceNotFound()
    workspace, member = row
    if for_write and workspace.state != "active":
        raise WorkspaceNotFound()
    if member.role not in ROLE_ORDER or min_role not in ROLE_ORDER:
        raise ForbiddenRole()
    if ROLE_ORDER[member.role] < ROLE_ORDER[min_role]:
        raise ForbiddenRole()
    return workspace, member


def visible_workspace_ids(actor: HumanActor) -> Select[tuple[str]]:
    if not isinstance(actor, HumanActor):
        raise ForbiddenRole()
    return (
        select(Member.workspace_id)
        .join(Workspace, Workspace.id == Member.workspace_id)
        .where(
            Member.user_id == actor.user_id,
            Member.left_at.is_(None),
            Member.revoked_at.is_(None),
            Workspace.state != "deleting",
        )
    )


async def require_agent_task(
    db: AsyncSession, actor: AgentActor, workspace_id: str, *, permission: str
) -> tuple[Workspace, Member]:
    from agents_collective.models import AgentTaskGrant

    if not isinstance(actor, AgentActor) or permission not in {"task:read", "task:write"}:
        raise ForbiddenRole()
    workspace = await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    agent = await db.scalar(
        select(Agent)
        .where(Agent.id == actor.agent_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    grant = await db.get(
        AgentTaskGrant,
        (actor.agent_id, workspace_id, permission),
        populate_existing=True,
        with_for_update=True,
    )
    member = (
        await db.get(Member, grant.member_id, populate_existing=True, with_for_update=True)
        if grant
        else None
    )
    owner = await db.get(User, actor.user_id, populate_existing=True)
    if (
        workspace is None
        or workspace.state not in {"active", "archived"}
        or (permission == "task:write" and workspace.state != "active")
        or agent is None
        or agent.user_id != actor.user_id
        or agent.disabled_at is not None
        or agent.oauth_family_id != actor.family_id
        or owner is None
        or owner.disabled_at is not None
        or grant is None
        or grant.oauth_family_id != actor.family_id
        or member is None
        or member.workspace_id != workspace_id
        or member.user_id != actor.user_id
        or member.left_at is not None
        or member.revoked_at is not None
        or member.role not in ROLE_ORDER
        or (permission == "task:write" and ROLE_ORDER[member.role] < ROLE_ORDER["member"])
    ):
        raise WorkspaceNotFound()
    return workspace, member


async def require_task_actor(
    db: AsyncSession, actor: HumanActor | AgentActor, workspace_id: str, *, write: bool
) -> tuple[Workspace, Member]:
    if isinstance(actor, AgentActor):
        return await require_agent_task(
            db, actor, workspace_id, permission="task:write" if write else "task:read"
        )
    workspace, member = await require_member(
        db,
        actor,
        workspace_id,
        min_role="member" if write else "viewer",
        for_write=write,
        lock_workspace=True,
    )
    await db.refresh(member, with_for_update=True)
    return workspace, member
