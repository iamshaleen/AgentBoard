"""Human workspace membership checks; no bearer principal is accepted here."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.errors import ForbiddenRole, WorkspaceNotFound
from agents_collective.models import Member, Workspace

ROLE_ORDER = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}


@dataclass(frozen=True, slots=True)
class HumanActor:
    user_id: str


async def require_member(
    db: AsyncSession,
    actor: HumanActor,
    workspace_id: str,
    *,
    min_role: str = "viewer",
    for_write: bool = False,
    lock_workspace: bool = False,
) -> tuple[Workspace, Member]:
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
