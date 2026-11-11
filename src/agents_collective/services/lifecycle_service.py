"""Human-owned, transaction-bound resource retirement."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.api.schemas import TaskKey
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.db import utcnow
from agents_collective.errors import (
    AgentNotFound,
    ForbiddenRole,
    IdempotencyConflict,
    ValidationFailed,
    WorkspaceNotFound,
)
from agents_collective.models import (
    Agent,
    AgentTaskGrant,
    AgentWorkspace,
    DeletionReceipt,
    Invite,
    JoinPending,
    MessagingGrant,
    Task,
    Workspace,
)
from agents_collective.services import member_service, task_service
from agents_collective.services.audit_service import AuditAttempt, current
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.events import EventDraft, commit_with_events

Revalidate = Callable[[], Awaitable[None]]


async def _owned_workspace(
    db: AsyncSession, actor: HumanActor, workspace_id: str, *, delete_workspace: bool
) -> Workspace:
    workspace = await db.get(
        Workspace,
        member_service.canonical_id(workspace_id),
        populate_existing=True,
        with_for_update=True,
    )
    if workspace is None:
        raise WorkspaceNotFound()
    if (
        delete_workspace
        and workspace.deleted_at is not None
        and workspace.owner_user_id == actor.user_id
    ):
        return workspace
    await require_member(db, actor, workspace.id)
    if delete_workspace and workspace.owner_user_id != actor.user_id:
        raise ForbiddenRole()
    return workspace


def _human_key(actor: HumanActor, idempotency_key: str) -> str:
    if not isinstance(actor, HumanActor):
        raise ForbiddenRole()
    try:
        return TaskKey(idempotency_key=idempotency_key).idempotency_key
    except ValidationError:
        raise ValidationFailed() from None


async def _receipt(
    db: AsyncSession,
    actor: HumanActor,
    action: str,
    target: str,
    key: str,
    workspace_id: str | None,
) -> tuple[DeletionReceipt, bool]:
    # The human User row serializes cross-resource use of this key.
    fingerprint = hashlib.sha256(f"{workspace_id or ''}/{target}".encode()).hexdigest()
    prior = await db.scalar(
        select(DeletionReceipt).where(
            DeletionReceipt.actor_user == actor.user_id,
            DeletionReceipt.action == action,
            DeletionReceipt.idempotency_key == key,
        )
    )
    if prior is not None:
        if prior.request_hash != fingerprint:
            raise IdempotencyConflict()
        return prior, True
    return DeletionReceipt(
        id=str(uuid4()),
        actor_user=actor.user_id,
        action=action,
        idempotency_key=key,
        workspace_id=workspace_id,
        target=target,
        request_hash=fingerprint,
        result={"id": target, "changed": True},
        created_at=utcnow(),
    ), False


async def _finish(
    db: AsyncSession,
    receipt: DeletionReceipt,
    deleted_at: datetime,
    *,
    changed: bool,
    task_id: str | None = None,
    origin: str = "console",
) -> dict[str, object]:
    result: dict[str, object] = {
        "id": receipt.target,
        "deleted_at": deleted_at.isoformat(),
        "changed": changed,
    }
    receipt.result = result
    db.add(receipt)
    audit = current(db) or AuditAttempt(
        receipt.action,
        origin,
        receipt.workspace_id,
        task_id,
        actor_user=receipt.actor_user,
    )
    if not changed:
        audit.unchanged(db)
        await db.commit()
        return result
    audit_id = audit.add(
        db, receipt.action, receipt.target, workspace=receipt.workspace_id, task=task_id
    )
    refs: dict[str, object] = {"audit_id": audit_id, "resource_id": receipt.target}
    await commit_with_events(
        db,
        [
            EventDraft(
                receipt.workspace_id,
                receipt.action,
                None,
                None,
                refs,
                "owner" if receipt.workspace_id is None else "all",
                deleted_at,
                recipient_user_id=receipt.actor_user if receipt.workspace_id is None else None,
            )
        ],
    )
    return result


async def delete_task(
    db: AsyncSession,
    actor: HumanActor,
    workspace_id: str,
    task_id: str,
    idempotency_key: str,
    *,
    revalidate: Revalidate,
) -> dict[str, object]:
    key = _human_key(actor, idempotency_key)
    await revalidate()
    workspace = await _owned_workspace(db, actor, workspace_id, delete_workspace=False)
    task = await db.scalar(
        select(Task)
        .where(Task.id == member_service.canonical_id(task_id), Task.workspace_id == workspace.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise WorkspaceNotFound()
    if task.owner_user_id != actor.user_id:
        if task.deleted_at is not None:
            raise WorkspaceNotFound()
        raise ForbiddenRole()
    receipt, replay = await _receipt(db, actor, "task.deleted", task.id, key, workspace.id)
    if replay:
        audit = current(db) or AuditAttempt(
            receipt.action,
            "console",
            receipt.workspace_id,
            task.id if receipt.action == "task.deleted" else None,
            actor_user=actor.user_id,
        )
        audit.unchanged(db, replay=True)
        return receipt.result
    if task.deleted_at is not None:
        return await _finish(db, receipt, task.deleted_at, changed=False)
    now = await task_service._now(db)
    await task_service.end_lifecycle_claim(db, task, now, retire=True)
    return await _finish(db, receipt, now, changed=True, task_id=task.id)


async def _remove_grants(
    db: AsyncSession, *, workspace_id: str | None = None, agent_id: str | None = None
) -> None:
    for model in (AgentWorkspace, AgentTaskGrant, MessagingGrant):
        if workspace_id is not None:
            await db.execute(delete(model).where(model.workspace_id == workspace_id))
        else:
            await db.execute(delete(model).where(model.agent_id == agent_id))


async def delete_workspace(
    db: AsyncSession,
    actor: HumanActor,
    workspace_id: str,
    idempotency_key: str,
    *,
    revalidate: Revalidate,
) -> dict[str, object]:
    key = _human_key(actor, idempotency_key)
    await revalidate()
    workspace = await _owned_workspace(db, actor, workspace_id, delete_workspace=True)
    receipt, replay = await _receipt(
        db, actor, "workspace.deleted", workspace.id, key, workspace.id
    )
    if replay:
        audit = current(db) or AuditAttempt(
            receipt.action,
            "console",
            receipt.workspace_id,
            actor_user=actor.user_id,
        )
        audit.unchanged(db, replay=True)
        return receipt.result
    if workspace.deleted_at is not None:
        return await _finish(db, receipt, workspace.deleted_at, changed=False)
    now = await task_service._now(db)
    workspace.deleted_at, workspace.state = now, "deleting"
    tasks = await db.scalars(
        select(Task)
        .where(Task.workspace_id == workspace.id, Task.deleted_at.is_(None))
        .order_by(Task.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    for task in tasks:
        await task_service.end_lifecycle_claim(db, task, now, retire=True)
    await _remove_grants(db, workspace_id=workspace.id)
    invite_hashes = select(Invite.token_hash).where(Invite.workspace_id == workspace.id)
    await db.execute(
        update(JoinPending)
        .where(JoinPending.invite_token_hash.in_(invite_hashes), JoinPending.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    await db.execute(
        update(Invite)
        .where(Invite.workspace_id == workspace.id, Invite.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return await _finish(db, receipt, now, changed=True)


async def _affected_workspaces(db: AsyncSession, agent_id: str) -> list[str]:
    scopes = select(AgentWorkspace.workspace_id).where(AgentWorkspace.agent_id == agent_id)
    return list(
        await db.scalars(
            scopes.union(
                select(AgentTaskGrant.workspace_id).where(AgentTaskGrant.agent_id == agent_id),
                select(MessagingGrant.workspace_id).where(MessagingGrant.agent_id == agent_id),
                select(Task.workspace_id).where(Task.claimant_agent_id == agent_id),
            ).order_by("workspace_id")
        )
    )


async def delete_agent(
    db: AsyncSession,
    actor: HumanActor,
    store: OAuthTokenStore,
    agent_id: str,
    idempotency_key: str,
    *,
    revalidate: Revalidate,
) -> dict[str, object]:
    """The console runner acquires admission before locking the console session."""
    key = _human_key(actor, idempotency_key)
    agent_id = member_service.canonical_id(agent_id)
    locator = (
        await db.execute(
            select(Agent.id, Agent.oauth_family_id).where(
                Agent.id == agent_id, Agent.user_id == actor.user_id
            )
        )
    ).one_or_none()
    if locator is None:
        raise AgentNotFound()
    family, consent = await store.lock_owned_family_for_retirement(
        db, actor.user_id, locator.oauth_family_id
    )
    await revalidate()
    workspaces = await _affected_workspaces(db, agent_id)
    if workspaces:
        await db.scalars(
            select(Workspace.id)
            .where(Workspace.id.in_(workspaces))
            .order_by(Workspace.id)
            .with_for_update()
        )
    agent = await db.get(Agent, agent_id, populate_existing=True, with_for_update=True)
    if (
        agent is None
        or agent.user_id != actor.user_id
        or agent.oauth_family_id != locator.oauth_family_id
    ):
        raise AgentNotFound()
    # Concurrent workspace retirement can shrink this set. The owner fence
    # serializes grant creation and acquisition, so it cannot grow.
    if not set(await _affected_workspaces(db, agent_id)).issubset(workspaces):
        raise AgentNotFound()
    receipt, replay = await _receipt(db, actor, "agent.deleted", agent.id, key, None)
    if replay:
        audit = current(db) or AuditAttempt(
            receipt.action,
            "console",
            receipt.workspace_id,
            actor_user=actor.user_id,
        )
        audit.unchanged(db, replay=True)
        return receipt.result
    if agent.deleted_at is not None:
        return await _finish(db, receipt, agent.deleted_at, changed=False)
    now = await task_service._now(db)
    agent.deleted_at = now
    agent.disabled_at = agent.disabled_at or now
    if family is not None:
        await store.revoke_retired_family(db, family, consent, now)
    await _remove_grants(db, agent_id=agent.id)
    tasks = await db.scalars(
        select(Task)
        .where(Task.claimant_agent_id == agent.id, Task.deleted_at.is_(None))
        .order_by(Task.workspace_id, Task.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    for task in tasks:
        await task_service.end_lifecycle_claim(db, task, now, retire=False)
        AuditAttempt(
            "task.lease_released",
            "system",
            task.workspace_id,
            task.id,
        ).add(db, "task.lease_released", task.id)
    return await _finish(db, receipt, now, changed=True)
