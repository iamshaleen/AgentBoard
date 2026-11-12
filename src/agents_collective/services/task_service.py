"""Serialized coordination leases and bounded historical mutation receipts."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import uuid4

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.api.schemas import (
    TaskCancel,
    TaskClaim,
    TaskCreate,
    TaskRelease,
    TaskReview,
    TaskSubmit,
)
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    BriefVersionConflict,
    ClaimConflict,
    CredentialStoreUnavailable,
    ForbiddenRole,
    IdempotencyConflict,
    QuotaExceeded,
    StaleAttempt,
    TaskStateInvalid,
    ValidationFailed,
    VersionConflict,
    VersionSuperseded,
    WorkspaceNotFound,
)
from agents_collective.models import (
    ArtifactVersion,
    Member,
    Review,
    Task,
    TaskAttempt,
    TaskMutation,
)
from agents_collective.models.task_guards import (
    TASK_ACTIVE_CAP,
    TASK_RECEIPT_CAP,
    TASK_TERMINAL_STATES,
)
from agents_collective.security.secret_scan import require_clean
from agents_collective.services import member_service, workspace_service
from agents_collective.services.authz import AgentActor, HumanActor, require_task_actor
from agents_collective.services.events import EventDraft, commit_with_events
from agents_collective.services.task_grant_service import Revalidate

_PAGE_CAP = 50
_PAGE_WIRE_BYTES = 28000
_RECEIPT_CAP = TASK_RECEIPT_CAP
_ACTIVE_CAP = TASK_ACTIVE_CAP
_RECEIPT_BYTES = 1024
_RECLAIM_PERIOD = timedelta(hours=24)

Actor = HumanActor | AgentActor
_MODELS: dict[str, type[BaseModel]] = {
    "create": TaskCreate,
    "claim": TaskClaim,
    "release": TaskRelease,
    "cancel": TaskCancel,
    "submit": TaskSubmit,
    "review": TaskReview,
}


def _agent(actor: Actor) -> str | None:
    return actor.agent_id if isinstance(actor, AgentActor) else None


def _scope(actor: Actor, workspace_id: str) -> HumanActor:
    # Reuse the existing signed cursor with a disjoint actor/workspace domain.
    return HumanActor(
        "task-list:" + workspace_id + ":" + actor.user_id + ":" + (_agent(actor) or "human")
    )


async def _now(db: AsyncSession) -> datetime:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return cast(datetime, await db.scalar(select(func.clock_timestamp())))
    return utcnow()


def _live(task: Task, now: datetime) -> bool:
    return task.state == "claimed" and task.expires_at is not None and task.expires_at > now


def _reserved(task: Task, now: datetime) -> bool:
    return task.reclaim_until is not None and task.reclaim_until > now


def _receipt(task: Task, now: datetime, *, effective: bool = False) -> dict[str, Any]:
    state = task.state
    if effective and state in {"claimed", "changes_requested"} and not _live(task, now):
        state = "changes_requested" if _reserved(task, now) else "open"
    return dict(
        task_id=task.id,
        workspace_id=task.workspace_id,
        state=state,
        version=task.version,
        attempt_id=task.attempt_id if state == "claimed" else None,
        expires_at=task.expires_at.isoformat()
        if task.expires_at is not None and state == "claimed"
        else None,
    )


def _out(task: Task, now: datetime) -> dict[str, Any]:
    result = _receipt(task, now, effective=True)
    live = result["state"] == "claimed"
    return dict(
        **result,
        title=task.title,
        description=task.description,
        brief_version=task.brief_version,
        creator_member_id=task.creator_member_id,
        creator_agent_id=task.creator_agent_id,
        claimant_member_id=task.claimant_member_id if live else None,
        claimant_agent_id=task.claimant_agent_id if live else None,
        created_at=task.created_at.isoformat(),
        untrusted_fields=["/title", "/description"],
    )


async def _task(db: AsyncSession, workspace_id: str, task_id: str) -> Task:
    row = await db.scalar(
        select(Task)
        .where(
            Task.id == member_service.canonical_id(task_id),
            Task.workspace_id == workspace_id,
            Task.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise WorkspaceNotFound()
    return row


async def get(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    await revalidate()
    workspace, member = await require_task_actor(db, actor, workspace_id, write=False)
    task = await _task(db, workspace_id, task_id)
    await revalidate()
    now = await _now(db)
    data = _out(task, now)
    latest = await _artifact(db, task, task.latest_version_no)
    data.update(
        latest_version_no=task.latest_version_no,
        accepted_version_id=task.accepted_version_id,
        accepted_brief_version=task.accepted_brief_version,
        reclaim_member_id=task.reclaim_member_id if _reserved(task, now) else None,
        reclaim_until=task.reclaim_until.isoformat()
        if _reserved(task, now) and task.reclaim_until is not None
        else None,
        latest_artifact=None,
    )
    if latest is not None:
        data["latest_artifact"] = await _artifact_detail(db, latest, data["untrusted_fields"])
    if isinstance(actor, HumanActor):
        writable = workspace.state == "active" and member.role != "viewer"
        owns_claim = (
            _live(task, now)
            and task.claimant_member_id == member.id
            and task.claimant_agent_id is None
        )
        can_manage = _can_manage(task, member)
        data["console_actions"] = dict(
            claim=writable
            and (
                data["state"] == "open"
                or (data["state"] == "changes_requested" and task.reclaim_member_id == member.id)
            ),
            renew=writable and owns_claim,
            release=writable and owns_claim,
            submit=writable and owns_claim,
            review=writable
            and can_manage
            and task.state == "submitted"
            and latest is not None
            and latest.author_user_id != actor.user_id
            and latest.brief_version == workspace.brief_version,
            redact_review_feedback=writable
            and (review := (data["latest_artifact"] or {}).get("review")) is not None
            and review["reviewer_member_id"] == member.id
            and "feedback" in review,
            cancel=writable and can_manage and task.state not in TASK_TERMINAL_STATES,
            delete=task.owner_user_id == actor.user_id,
        )
        if owns_claim:
            attempt = await db.get(TaskAttempt, task.attempt_id, populate_existing=True)
            current_brief = attempt is not None and attempt.brief_version == workspace.brief_version
            data["console_actions"].update(
                renew=writable and current_brief, submit=writable and current_brief
            )
            if attempt is not None:
                data["attempt_brief_version"] = attempt.brief_version
    return data


async def _artifact(db: AsyncSession, task: Task, version_no: int) -> ArtifactVersion | None:
    if not version_no:
        return None
    artifacts = await db.scalars(
        select(ArtifactVersion)
        .where(
            ArtifactVersion.task_id == task.id,
            ArtifactVersion.workspace_id == task.workspace_id,
            ArtifactVersion.version_no == version_no,
        )
        .execution_options(populate_existing=True)
    )
    return artifacts.first()


async def _artifact_detail(
    db: AsyncSession, artifact: ArtifactVersion, markers: list[str]
) -> dict[str, Any]:
    data: dict[str, Any] = dict(
        id=artifact.id,
        version_no=artifact.version_no,
        brief_version=artifact.brief_version,
        attempt_id=artifact.attempt_id,
        author_member_id=artifact.author_member_id,
        author_agent_id=artifact.author_agent_id,
        sha256=artifact.sha256,
        created_at=artifact.created_at.isoformat(),
        tombstoned=artifact.tombstoned_at is not None,
        review=None,
    )
    if artifact.result is not None:
        data["result"] = artifact.result
        markers.append("/latest_artifact/result")
    review = await db.scalar(
        select(Review)
        .where(Review.artifact_version_id == artifact.id)
        .execution_options(populate_existing=True)
    )
    if review is not None:
        data["review"] = dict(
            id=review.id,
            decision=review.decision,
            reviewer_member_id=review.reviewer_member_id,
            created_at=review.created_at.isoformat(),
            tombstoned=review.tombstoned_at is not None,
        )
        if review.feedback is not None:
            data["review"]["feedback"] = review.feedback
            markers.append("/latest_artifact/review/feedback")
    return data


async def redact_review_feedback(
    db: AsyncSession,
    actor: Actor,
    workspace_id: str,
    task_id: str,
    review_id: str,
    *,
    revalidate: Revalidate,
) -> dict[str, Any]:
    if not isinstance(actor, HumanActor):
        raise ForbiddenRole()
    workspace_id = member_service.canonical_id(workspace_id)
    await revalidate()
    _, member = await require_task_actor(db, actor, workspace_id, write=True)
    task = await _task(db, workspace_id, task_id)
    review = await db.scalar(
        select(Review)
        .where(
            Review.id == member_service.canonical_id(review_id),
            Review.workspace_id == workspace_id,
            Review.task_id == task.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    await revalidate()
    if review is None:
        raise WorkspaceNotFound()
    if review.reviewer_user_id != actor.user_id or review.reviewer_member_id != member.id:
        raise ForbiddenRole()
    changed = review.feedback is not None
    if changed:
        review.tombstoned_at = max(await _now(db), review.created_at)
        review.feedback = None
    return dict(task_id=task.id, review_id=review.id, changed=changed)


def _can_manage(task: Task, member: Member) -> bool:
    return task.creator_member_id == member.id or member.role in {"owner", "admin"}


async def list_for_workspace(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    limit: int = 20,
    cursor: str | None = None,
    revalidate: Revalidate,
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    if type(limit) is not int or not 1 <= limit <= _PAGE_CAP:
        raise ValidationFailed()
    await revalidate()
    await require_task_actor(db, actor, workspace_id, write=False)
    await revalidate()
    after = workspace_service._decode_cursor(cursor, limit, _scope(actor, workspace_id), settings)
    query = (
        select(Task)
        .where(Task.workspace_id == workspace_id, Task.deleted_at.is_(None))
        .order_by(Task.id)
        .limit(limit + 1)
    )
    if after is not None:
        query = query.where(Task.id > after)
    rows = (await db.scalars(query.execution_options(populate_existing=True))).all()
    now = await _now(db)
    items: list[dict[str, Any]] = []
    size = 0
    for row in rows[:limit]:
        item = _out(row, now)
        item_size = len(json.dumps(item, ensure_ascii=True).encode())
        if items and size + item_size > _PAGE_WIRE_BYTES:
            break
        items.append(item)
        size += item_size
    returned = len(items)
    return dict(
        items=items,
        next_cursor=workspace_service._cursor(
            rows[returned - 1].id, limit, _scope(actor, workspace_id), settings
        )
        if len(rows) > returned
        else None,
        untrusted_fields=[
            f"/items/{i}/{field}" for i in range(len(items)) for field in ("title", "description")
        ],
    )


async def _capacity(db: AsyncSession, workspace_id: str, operation: str) -> None:
    receipts = (
        await db.scalar(
            select(func.count())
            .select_from(TaskMutation)
            .where(TaskMutation.workspace_id == workspace_id)
        )
        or 0
    )
    active = (
        await db.scalar(
            select(func.count())
            .select_from(Task)
            .where(
                Task.workspace_id == workspace_id,
                Task.deleted_at.is_(None),
                Task.state.not_in(TASK_TERMINAL_STATES),
            )
        )
        or 0
    )
    if operation == "cancel":
        return
    needed = 2 if operation == "create" else 1
    if receipts + active + needed > _RECEIPT_CAP or (
        operation == "create" and active >= _ACTIVE_CAP
    ):
        raise QuotaExceeded()


_CLEAR_CLAIM = dict(
    attempt_id=None, claimant_member_id=None, claimant_agent_id=None, expires_at=None
)
_CLEAR_RECLAIM = dict(reclaim_member_id=None, reclaim_until=None)


async def end_lifecycle_claim(db: AsyncSession, task: Task, now: datetime, *, retire: bool) -> None:
    """End a fenced claim, keeping an eligible human's reservation on agent deletion."""
    if retire:
        task.deleted_at = now
    attempt_id = task.attempt_id
    if attempt_id is not None:
        attempt = await db.get(
            TaskAttempt, attempt_id, populate_existing=True, with_for_update=True
        )
        if attempt is None or attempt.ended_at is not None:
            raise StaleAttempt()
        attempt.ended_at = max(now, attempt.started_at)
        attempt.end_reason = "cancelled" if retire else "released"
        member = (
            await db.get(Member, task.reclaim_member_id, populate_existing=True)
            if not retire and _reserved(task, now)
            else None
        )
        reserved = (
            member is not None
            and member.workspace_id == task.workspace_id
            and member.left_at is None
            and member.revoked_at is None
            and member.role in {"owner", "admin", "member"}
        )
        task.state = "cancelled" if retire else "changes_requested" if reserved else "open"
        for key in _CLEAR_CLAIM:
            setattr(task, key, None)
        if not reserved:
            for key in _CLEAR_RECLAIM:
                setattr(task, key, None)
    elif retire and task.state == "changes_requested":
        task.state = "cancelled"
        for key in _CLEAR_RECLAIM:
            setattr(task, key, None)
    task.updated_at = now
    task.version += 1


async def _submit_result(
    db: AsyncSession,
    task: Task,
    attempt: TaskAttempt,
    member: Member,
    actor: Actor,
    brief_version: int,
    normalized: dict[str, Any],
    raw_result: str,
    now: datetime,
) -> ArtifactVersion:
    if (
        attempt.brief_version != brief_version
        or normalized["expected_brief_version"] != brief_version
    ):
        raise BriefVersionConflict()
    base = normalized["base_version_no"]
    if base is not None and base != task.latest_version_no:
        raise VersionConflict(details={"latest_version_no": task.latest_version_no})
    await _capacity(db, task.workspace_id, "submit")
    result = normalized["result"]
    require_clean(raw_result, result)
    artifact = ArtifactVersion(
        id=str(uuid4()),
        workspace_id=task.workspace_id,
        task_id=task.id,
        version_no=task.latest_version_no + 1,
        attempt_id=attempt.id,
        author_user_id=actor.user_id,
        author_member_id=member.id,
        author_agent_id=_agent(actor),
        brief_version=brief_version,
        result=result,
        sha256=hashlib.sha256(result.encode()).hexdigest(),
        created_at=now,
    )
    attempt.ended_at, attempt.end_reason = now, "submitted"
    await db.flush()
    db.add(artifact)
    return artifact


async def _review_result(
    db: AsyncSession,
    task: Task,
    artifact: ArtifactVersion | None,
    member: Member,
    brief_version: int,
    normalized: dict[str, Any],
    raw_feedback: str | None,
    now: datetime,
) -> tuple[Review, dict[str, Any]]:
    if task.latest_version_no and normalized["expected_version_no"] != task.latest_version_no:
        latest = await _artifact(db, task, task.latest_version_no)
        if latest is None:
            raise CredentialStoreUnavailable()
        raise VersionSuperseded(
            details={
                "latest_version_no": latest.version_no,
                "latest_brief_version": latest.brief_version,
                "latest_artifact_version_id": latest.id,
            }
        )
    if task.state != "submitted" or artifact is None:
        raise TaskStateInvalid()
    if (
        artifact.brief_version != brief_version
        or normalized["expected_brief_version"] != brief_version
    ):
        raise BriefVersionConflict()
    await _capacity(db, task.workspace_id, "review")
    if raw_feedback is not None:
        require_clean(raw_feedback, normalized["feedback"])
    decision = normalized["decision"]
    review = Review(
        id=str(uuid4()),
        workspace_id=task.workspace_id,
        task_id=task.id,
        artifact_version_id=artifact.id,
        reviewer_user_id=member.user_id,
        reviewer_member_id=member.id,
        decision=decision,
        feedback=normalized["feedback"],
        created_at=now,
    )
    if decision == "approve":
        values = dict(
            state="accepted",
            accepted_version_id=artifact.id,
            accepted_brief_version=artifact.brief_version,
        )
    elif decision == "request_changes":
        values = dict(
            state="changes_requested",
            reclaim_member_id=artifact.author_member_id,
            reclaim_until=now + _RECLAIM_PERIOD,
        )
    else:
        values = dict(state="rejected")
    db.add(review)
    return review, values


async def _mutate(  # noqa: PLR0912, PLR0915
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str | None,
    operation: str,
    payload: dict[str, Any],
    *,
    revalidate: Revalidate,
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    task_id = member_service.canonical_id(task_id) if task_id is not None else None
    try:
        normalized = _MODELS[operation].model_validate(payload).model_dump()
    except ValidationError:
        raise ValidationFailed() from None
    if operation == "review" and not isinstance(actor, HumanActor):
        raise ForbiddenRole()
    if operation == "create":
        require_clean(
            str(payload.get("title", "")) + "\n" + str(payload.get("description", "")),
            normalized["title"] + "\n" + normalized["description"],
        )
    await revalidate()
    workspace, member = await require_task_actor(db, actor, workspace_id, write=True)
    task = await _task(db, workspace_id, task_id) if task_id is not None else None
    attempt = None
    if task is not None and task.attempt_id is not None:
        attempt = await db.get(
            TaskAttempt, task.attempt_id, populate_existing=True, with_for_update=True
        )
    kind, identity = (
        ("agent", actor.agent_id) if isinstance(actor, AgentActor) else ("human", actor.user_id)
    )
    named_artifact = (
        await _artifact(db, task, normalized["expected_version_no"])
        if task is not None and operation == "review"
        else None
    )
    receipt_query = select(TaskMutation).where(
        TaskMutation.workspace_id == workspace_id,
        TaskMutation.operation == operation,
        TaskMutation.member_id == member.id,
        TaskMutation.actor_kind == kind,
        TaskMutation.actor_id == identity,
        TaskMutation.idempotency_key == normalized["idempotency_key"],
    )
    if operation == "submit":
        receipt_query = receipt_query.where(TaskMutation.task_id == task_id)
    prior = await db.scalar(
        receipt_query.with_for_update().execution_options(populate_existing=True)
    )
    await revalidate()
    now = await _now(db)
    if operation in {"cancel", "review"} and task is not None and not _can_manage(task, member):
        raise ForbiddenRole()
    if named_artifact is not None and named_artifact.author_user_id == actor.user_id:
        raise ForbiddenRole()
    semantic = {k: v for k, v in normalized.items() if k != "idempotency_key"}
    fingerprint = hashlib.sha256(
        json.dumps(
            dict(task_id=task_id, **semantic),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    if prior is not None:
        if operation == "create":
            await _task(db, workspace_id, prior.task_id)
        if prior.request_hash != fingerprint:
            raise IdempotencyConflict()
        from agents_collective.services.audit_service import current

        audit = current(db)
        if audit is not None:
            audit.task_id = prior.task_id
            audit.unchanged(db, replay=True)
        return dict(json.loads(prior.result))
    if task is not None and task.state in TASK_TERMINAL_STATES and operation != "review":
        raise TaskStateInvalid()
    if operation not in {"submit", "review"}:
        await _capacity(db, workspace_id, operation)
    agent_id = _agent(actor)
    ttl = normalized.get("lease_seconds") or settings.claim_ttl_default_seconds
    artifact = None
    review = None
    if operation == "create":
        task = Task(
            id=str(uuid4()),
            workspace_id=workspace_id,
            owner_user_id=member.user_id,
            creator_member_id=member.id,
            creator_agent_id=agent_id,
            title=normalized["title"],
            description=normalized["description"],
            brief_version=workspace.brief_version,
            state="open",
            version=1,
            lease_seconds=ttl,
            created_at=now,
            updated_at=now,
        )
        db.add(task)
        await db.flush()
    else:
        if task is None:
            raise WorkspaceNotFound()
        old_version, old_attempt, old_expiry = task.version, task.attempt_id, task.expires_at
        live = _live(task, now)
        reserved = _reserved(task, now)
        values: dict[str, Any] = dict(version=old_version + 1, updated_at=now)
        supplied = normalized.get("attempt_id")
        owns = (
            live
            and task.attempt_id == supplied
            and task.claimant_member_id == member.id
            and task.claimant_agent_id == agent_id
        )
        if operation == "submit":
            if (
                not owns
                or attempt is None
                or attempt.ended_at is not None
                or attempt.member_id != member.id
                or attempt.agent_id != agent_id
            ):
                raise StaleAttempt()
            artifact = await _submit_result(
                db,
                task,
                attempt,
                member,
                actor,
                workspace.brief_version,
                normalized,
                payload["result"],
                now,
            )
            await db.flush()
            values.update(
                state="submitted",
                latest_version_no=artifact.version_no,
                **_CLEAR_CLAIM,
                **_CLEAR_RECLAIM,
            )
        elif operation == "review":
            review, decision_values = await _review_result(
                db,
                task,
                named_artifact,
                member,
                workspace.brief_version,
                normalized,
                payload.get("feedback"),
                now,
            )
            artifact = named_artifact
            values.update(decision_values)
        elif operation == "claim":
            if task.state == "submitted":
                raise TaskStateInvalid()
            if supplied is not None:
                if not owns or attempt is None or attempt.brief_version != workspace.brief_version:
                    raise StaleAttempt()
                values.update(expires_at=now + timedelta(seconds=ttl), lease_seconds=ttl)
            else:
                if live or (reserved and task.reclaim_member_id != member.id):
                    raise ClaimConflict()
                if attempt is not None:
                    attempt.ended_at, attempt.end_reason = now, "expired"
                new_id = str(uuid4())
                db.add(
                    TaskAttempt(
                        id=new_id,
                        task_id=task.id,
                        workspace_id=workspace_id,
                        member_id=member.id,
                        agent_id=agent_id,
                        brief_version=workspace.brief_version,
                        lease_seconds=ttl,
                        started_at=now,
                    )
                )
                values.update(
                    state="claimed",
                    attempt_id=new_id,
                    claimant_member_id=member.id,
                    claimant_agent_id=agent_id,
                    expires_at=now + timedelta(seconds=ttl),
                    lease_seconds=ttl,
                )
                if not reserved:
                    values.update(_CLEAR_RECLAIM)
        else:
            if operation == "release" and not owns:
                raise StaleAttempt()
            if attempt is not None:
                attempt.ended_at, attempt.end_reason = (
                    now,
                    "released" if operation == "release" else "cancelled",
                )
            values.update(
                state=("changes_requested" if reserved else "open")
                if operation == "release"
                else "cancelled",
                **_CLEAR_CLAIM,
            )
            if operation == "cancel" or not reserved:
                values.update(_CLEAR_RECLAIM)
        cas = update(Task).where(
            Task.id == task.id,
            Task.deleted_at.is_(None),
            Task.version == old_version,
            Task.attempt_id == old_attempt,
            Task.expires_at == old_expiry,
        )
        if operation == "review":
            cas = cas.where(Task.latest_version_no == task.latest_version_no)
        changed = await db.execute(cas.values(**values).returning(Task.id))
        if changed.scalar_one_or_none() is None:
            raise StaleAttempt()
        await db.refresh(task)
    result = _receipt(task, now)
    if artifact is not None:
        result.update(
            artifact_version_id=artifact.id,
            version_no=artifact.version_no,
            brief_version=artifact.brief_version,
        )
    if review is not None:
        result["review_id"] = review.id
    encoded = json.dumps(result, separators=(",", ":"), ensure_ascii=True)
    if len(encoded.encode()) > _RECEIPT_BYTES:
        raise ValidationFailed()
    db.add(
        TaskMutation(
            id=str(uuid4()),
            workspace_id=workspace_id,
            task_id=task.id,
            operation=operation,
            member_id=member.id,
            user_id=actor.user_id,
            agent_id=agent_id,
            actor_kind=kind,
            actor_id=identity,
            idempotency_key=normalized["idempotency_key"],
            request_hash=fingerprint,
            result=encoded,
            created_at=now,
        )
    )
    refs: dict[str, object] = dict(workspace_id=workspace_id, task_id=task.id)
    if task.attempt_id is not None:
        refs["attempt_id"] = task.attempt_id
    if artifact is not None:
        refs.update(artifact_version_id=artifact.id, attempt_id=artifact.attempt_id)
    if review is not None:
        refs["review_id"] = review.id
    action = "task." + operation
    member_service.audit(db, HumanActor(actor.user_id), action, task.id, refs, actor_agent=agent_id)
    await commit_with_events(
        db, [EventDraft(workspace_id, action, member.id, agent_id, refs, "all", now)]
    )
    return result


async def create(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, None, "create", payload, revalidate=revalidate
    )


async def claim(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "claim", payload, revalidate=revalidate
    )


async def release(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "release", payload, revalidate=revalidate
    )


async def cancel(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "cancel", payload, revalidate=revalidate
    )


async def submit(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "submit", payload, revalidate=revalidate
    )


async def review(
    db: AsyncSession,
    actor: Actor,
    settings: CollectiveSettings,
    workspace_id: str,
    task_id: str,
    *,
    revalidate: Revalidate,
    **payload: Any,
) -> dict[str, Any]:
    return await _mutate(
        db, actor, settings, workspace_id, task_id, "review", payload, revalidate=revalidate
    )
