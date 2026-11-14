"""Explicit, generation-bound messaging; no agent execution or notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.api_keys import require_admitted_owner
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import (
    AgentNotFound,
    CollectiveError,
    QuotaExceeded,
    WorkspaceNotFound,
)
from agents_collective.models import (
    A2ADeliveryEvent,
    A2ADeliveryHead,
    A2ATask,
    Agent,
    ApiKey,
    Member,
    MessagingGrant,
    Workspace,
)
from agents_collective.services import agent_service, member_service
from agents_collective.services.authz import AgentActor, HumanActor, require_member
from agents_collective.services.events import commit_with_events
from agents_collective.services.untrusted import peer_text

_GRANT_CAP = 10
_PARTICIPANT_CAP = 50
_HISTORY_CAP = 2
_TEXT_BYTES = 8192
_TASK_CAP = 500
_EXPIRY_BATCH = 50
_PAIR_CAP = 20
_PAGE_CAP = 20
_CURSOR_BYTES = 2048
PeerCollector = dict[str, dict[str, dict[str, str]]]


def _enabled(settings: CollectiveSettings) -> None:
    if not settings.a2a_enabled:
        raise AgentNotFound()


async def grant(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    store: OAuthTokenStore,
    workspace_id: str,
    agent_id: str,
    expected_member_id: str,
    api_key_id: str | None = None,
) -> dict[str, Any]:
    _enabled(settings)
    workspace_id = member_service.canonical_id(workspace_id)
    await agent_service._owner(db, actor, settings)
    _, member = await require_member(
        db, actor, workspace_id, min_role="member", for_write=True, lock_workspace=True
    )
    if member.id != agent_service._id(expected_member_id):
        raise AgentNotFound()
    agent = await agent_service._owned(db, actor, agent_id, enabled=True)
    await agent_service._connection(db, store, actor.user_id, agent.oauth_family_id or "")
    if api_key_id is not None:
        key = await db.get(
            ApiKey, agent_service._id(api_key_id), populate_existing=True, with_for_update=True
        )
        if (
            key is None
            or key.user_id != actor.user_id
            or key.revoked_at is not None
            or key.expires_at <= utcnow()
        ):
            raise AgentNotFound()
        bound = await db.scalar(select(MessagingGrant).where(MessagingGrant.api_key_id == key.id))
        if bound is not None and (bound.agent_id, bound.workspace_id) != (agent.id, workspace_id):
            raise AgentNotFound()
    row = await db.get(
        MessagingGrant, (agent.id, workspace_id), populate_existing=True, with_for_update=True
    )
    if row is not None:
        if row.member_id != member.id or row.api_key_id != api_key_id:
            raise CollectiveError(
                "messaging_conflict", 409, "Revoke messaging before changing its binding."
            )
        return {"id": agent.id, "workspace_id": workspace_id, "changed": False}
    for condition, cap in [
        (MessagingGrant.agent_id == agent.id, _GRANT_CAP),
        (MessagingGrant.workspace_id == workspace_id, _PARTICIPANT_CAP),
    ]:
        if (
            await db.scalar(select(func.count()).select_from(MessagingGrant).where(condition)) or 0
        ) >= cap:
            raise QuotaExceeded()
    db.add(
        MessagingGrant(
            agent_id=agent.id,
            workspace_id=workspace_id,
            member_id=member.id,
            generation_id=str(uuid4()),
            api_key_id=api_key_id,
            granted_at=utcnow(),
        )
    )
    member_service.audit(db, actor, "messaging.granted", agent.id, {"workspace_id": workspace_id})
    result = {"id": agent.id, "workspace_id": workspace_id, "changed": True}
    await commit_with_events(db, [])
    return result


async def revoke(
    db: AsyncSession,
    actor: HumanActor,
    settings: CollectiveSettings,
    workspace_id: str,
    agent_id: str,
    expected_member_id: str,
) -> dict[str, Any]:
    _enabled(settings)
    workspace_id = member_service.canonical_id(workspace_id)
    agent_service._id(expected_member_id)
    await agent_service._owner(db, actor, settings)
    await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    agent = await agent_service._owned(db, actor, agent_id)
    row = await db.get(
        MessagingGrant, (agent.id, workspace_id), populate_existing=True, with_for_update=True
    )
    if row is None:
        return {"id": agent.id, "workspace_id": workspace_id, "changed": False}
    if row.member_id != expected_member_id:
        raise AgentNotFound()
    await db.delete(row)
    member_service.audit(db, actor, "messaging.revoked", agent.id, {"workspace_id": workspace_id})
    result = {"id": agent.id, "workspace_id": workspace_id, "changed": True}
    await commit_with_events(db, [])
    return result


async def list_controls(
    db: AsyncSession, actor: HumanActor, settings: CollectiveSettings, data: dict[str, Any]
) -> None:
    _enabled(settings)
    await agent_service._owner(db, actor, settings)
    rows = (
        await db.scalars(
            select(MessagingGrant)
            .join(Agent, Agent.id == MessagingGrant.agent_id)
            .where(Agent.user_id == actor.user_id)
        )
    ).all()
    for item in data["items"]:
        item["messaging_grants"] = [
            {"workspace_id": r.workspace_id, "expected_member_id": r.member_id}
            for r in rows
            if r.agent_id == item["id"]
        ]
    data["messaging_enabled"] = True
    data["messaging_workspaces"] = [
        dict(r._mapping)
        for r in (
            await db.execute(
                select(Workspace.id, Workspace.name, Member.id.label("expected_member_id"))
                .join(Member, Member.workspace_id == Workspace.id)
                .where(
                    Member.user_id == actor.user_id,
                    Member.role.in_(("owner", "admin", "member")),
                    Member.left_at.is_(None),
                    Member.revoked_at.is_(None),
                    Workspace.state == "active",
                )
                .order_by(Workspace.id)
                .limit(50)
            )
        ).all()
    ]
    keys = (
        await db.scalars(
            select(ApiKey)
            .where(
                ApiKey.user_id == actor.user_id,
                ApiKey.revoked_at.is_(None),
                ApiKey.expires_at > utcnow(),
            )
            .order_by(ApiKey.id)
            .limit(100)
        )
    ).all()
    data["messaging_keys"] = [
        {"id": k.id, "name": peer_text(k.name, name=True), "expires_at": k.expires_at.isoformat()}
        for k in keys
    ]


async def require_participant(
    db: AsyncSession,
    store: OAuthTokenStore,
    workspace_id: str,
    agent_id: str,
    *,
    listener_transport: bool = False,
) -> tuple[Agent, MessagingGrant]:
    _enabled(store.settings)
    workspace = await db.get(Workspace, workspace_id, populate_existing=True)
    agent = await db.get(Agent, agent_id, populate_existing=True)
    row = await db.get(MessagingGrant, (agent_id, workspace_id), populate_existing=True)
    if (
        workspace is None
        or workspace.state != "active"
        or agent is None
        or agent.disabled_at is not None
        or not agent.oauth_family_id
        or row is None
    ):
        raise WorkspaceNotFound()
    member = await db.get(Member, row.member_id, populate_existing=True)
    if (
        member is None
        or member.workspace_id != workspace_id
        or member.user_id != agent.user_id
        or member.role not in ("owner", "admin", "member")
        or member.left_at is not None
        or member.revoked_at is not None
    ):
        raise WorkspaceNotFound()
    try:
        await require_admitted_owner(db, store.settings, agent.user_id)
        if listener_transport:
            family = await store.admitted_family_in_transaction(db, agent.oauth_family_id)
            if (
                agent.deleted_at is not None
                or family is None
                or family.owner_user_id != agent.user_id
            ):
                raise WorkspaceNotFound()
        else:
            await agent_service._connection(db, store, agent.user_id, agent.oauth_family_id)
    except CollectiveError:
        raise WorkspaceNotFound() from None
    return agent, row


async def list_participants(
    db: AsyncSession, store: OAuthTokenStore, actor: AgentActor, workspace_id: str
) -> dict[str, Any]:
    workspace_id = member_service.canonical_id(workspace_id)
    own, _ = await require_participant(db, store, workspace_id, actor.agent_id)
    if (own.user_id, own.oauth_family_id) != (actor.user_id, actor.family_id):
        raise WorkspaceNotFound()
    ids = (
        await db.scalars(
            select(MessagingGrant.agent_id)
            .where(MessagingGrant.workspace_id == workspace_id)
            .order_by(MessagingGrant.agent_id)
            .limit(_PARTICIPANT_CAP)
        )
    ).all()
    items = []
    for aid in ids:
        try:
            agent, _ = await require_participant(db, store, workspace_id, aid)
        except WorkspaceNotFound:
            continue
        items.append(
            {"tenant": workspace_id + "/" + agent.id, "name": peer_text(agent.name, name=True)}
        )
    return {
        "items": items,
        "untrusted_fields": [f"/items/{i}/name" for i in range(len(items))],
        "self_tenant": workspace_id + "/" + own.id,
    }


def tenant_parts(tenant: str) -> tuple[str, str]:
    from a2a.utils.errors import InvalidParamsError

    try:
        workspace_id, agent_id = tenant.split("/")
        return member_service.canonical_id(workspace_id), member_service.canonical_id(agent_id)
    except (ValueError, CollectiveError):
        raise InvalidParamsError() from None


def _history_length(params: Any) -> int:
    from a2a.utils.errors import InvalidParamsError

    length = params.history_length if params.HasField("history_length") else 2
    if not 0 <= length <= _HISTORY_CAP:
        raise InvalidParamsError()
    return length


def _message(params: Any, *, reply: bool) -> tuple[dict[str, Any], str]:
    import hashlib
    import json

    from a2a.types import Role
    from a2a.utils.errors import InvalidParamsError
    from google.protobuf.json_format import MessageToDict

    from agents_collective.security.secret_scan import require_clean

    m = params.message
    c = params.configuration
    if (
        not params.HasField("message")
        or params.HasField("metadata")
        or m.HasField("metadata")
        or m.extensions
        or m.reference_task_ids
        or m.role != (Role.ROLE_AGENT if reply else Role.ROLE_USER)
        or len(m.parts) != 1
        or c.HasField("task_push_notification_config")
        or any(mode != "text/plain" for mode in c.accepted_output_modes)
    ):
        raise InvalidParamsError()
    member_service.canonical_id(m.message_id)
    part = m.parts[0]
    if (
        part.WhichOneof("content") != "text"
        or part.HasField("metadata")
        or part.filename
        or part.media_type
    ):
        raise InvalidParamsError()
    raw = part.text
    normalized = peer_text(raw)
    if (
        not normalized.strip()
        or len(raw.encode("utf-8")) > _TEXT_BYTES
        or len(normalized.encode("utf-8")) > _TEXT_BYTES
    ):
        raise InvalidParamsError()
    require_clean(raw, normalized)
    payload = MessageToDict(m)
    payload["parts"] = [{"text": normalized}]
    digest = hashlib.sha256(
        json.dumps(
            {"tenant": params.tenant, "message": payload}, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
    _history_length(c)
    return payload, digest


def _task_out(row: Any, history_length: int = 2, *, include_artifacts: bool = True) -> Any:
    from a2a.types import Artifact, Message, Part, Task, TaskState, TaskStatus
    from google.protobuf.json_format import ParseDict

    history = [ParseDict(row.request_payload, Message())]
    if row.reply_payload is not None:
        history.append(ParseDict(row.reply_payload, Message()))
    for message in history:
        message.task_id, message.context_id = row.id, row.context_id
    status = TaskStatus(
        state={
            "submitted": TaskState.TASK_STATE_SUBMITTED,
            "completed": TaskState.TASK_STATE_COMPLETED,
            "canceled": TaskState.TASK_STATE_CANCELED,
        }[row.state]
    )
    status.timestamp.FromDatetime(row.updated_at)
    artifacts = []
    if row.reply_payload is not None:
        status.message.CopyFrom(history[-1])
        if include_artifacts:
            artifacts = [Artifact(artifact_id=row.id, parts=[Part(text=history[-1].parts[0].text)])]
    return Task(
        id=row.id,
        context_id=row.context_id,
        status=status,
        history=history[-history_length:] if history_length else [],
        artifacts=artifacts,
    )


async def _visible_task(
    db: AsyncSession,
    store: OAuthTokenStore,
    actor: AgentActor,
    tenant: str,
    task_id: str,
    collector: PeerCollector | None = None,
    *,
    listener_transport: bool = False,
    workspace_lookup: str | None = None,
) -> Any:
    from a2a.utils.errors import TaskNotFoundError

    workspace_id, target_id = (
        tenant_parts(tenant) if workspace_lookup is None else (workspace_lookup, None)
    )
    row = await db.scalar(
        select(A2ATask)
        .where(
            A2ATask.id == member_service.canonical_id(task_id), A2ATask.workspace_id == workspace_id
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        row is None
        or row.workspace_id != workspace_id
        or row.expires_at <= utcnow()
        or actor.agent_id not in (row.sender_agent_id, row.recipient_agent_id)
        or (target_id is not None and target_id != row.recipient_agent_id)
    ):
        raise TaskNotFoundError()
    verified_agents: dict[str, Agent] = {}
    for side, aid, mid, generation in [
        ("sender", row.sender_agent_id, row.sender_member_id, row.sender_generation),
        ("recipient", row.recipient_agent_id, row.recipient_member_id, row.recipient_generation),
    ]:
        try:
            agent, grant_row = await require_participant(
                db, store, workspace_id, aid, listener_transport=listener_transport
            )
        except CollectiveError:
            raise TaskNotFoundError() from None
        if (grant_row.member_id, grant_row.generation_id) != (mid, generation):
            raise TaskNotFoundError()
        if collector is not None:
            verified_agents[side] = agent
    if collector is not None:
        collector[row.id] = {
            side: {
                "agent_id": agent.id,
                "tenant": workspace_id + "/" + agent.id,
                "name": peer_text(agent.name, name=True),
            }
            for side, agent in verified_agents.items()
        }
    return row


async def expire_a2a(
    db: AsyncSession,
    now: datetime,
    *,
    workspace_id: str | None = None,
    preferred_request: tuple[str, str] | None = None,
) -> int:
    """Delete one bounded batch with the same inclusive cutoff used by send."""
    expired = select(A2ATask.id).where(A2ATask.expires_at <= now)
    if workspace_id is not None:
        expired = expired.where(A2ATask.workspace_id == workspace_id)
    if preferred_request is not None:
        sender_id, message_id = preferred_request
        expired = expired.order_by(
            case(
                (
                    (A2ATask.sender_agent_id == sender_id)
                    & (A2ATask.request_message_id == message_id),
                    0,
                ),
                else_=1,
            )
        )
    expired = expired.order_by(A2ATask.expires_at, A2ATask.id).limit(_EXPIRY_BATCH)
    removed = await db.scalars(
        delete(A2ATask)
        .where(A2ATask.id.in_(expired), A2ATask.expires_at <= now)
        .returning(A2ATask.id)
    )
    return len(removed.all())


async def _append_delivery(
    db: AsyncSession,
    task: A2ATask,
    recipient_agent_id: str,
    recipient_generation: str,
) -> None:
    await db.flush()
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgresql_insert
    # The upsert holds the head lock until commit, so sequence order follows visibility.
    statement = (
        insert(A2ADeliveryHead)
        .values(workspace_id=task.workspace_id, recipient_agent_id=recipient_agent_id, sequence=1)
        .on_conflict_do_update(
            index_elements=[A2ADeliveryHead.workspace_id, A2ADeliveryHead.recipient_agent_id],
            set_={"sequence": A2ADeliveryHead.sequence + 1},
        )
        .returning(A2ADeliveryHead.sequence)
    )
    sequence = (await db.execute(statement)).scalar_one()
    db.add(
        A2ADeliveryEvent(
            workspace_id=task.workspace_id,
            recipient_agent_id=recipient_agent_id,
            sequence=sequence,
            task_id=task.id,
            kind=task.state,
            version=1,
            recipient_generation=recipient_generation,
        )
    )


async def send(db: AsyncSession, store: OAuthTokenStore, actor: AgentActor, params: Any) -> Any:
    from datetime import timedelta

    from a2a.utils.errors import InvalidParamsError

    if params.message.task_id:
        return await reply(db, store, actor, params)
    workspace_id, recipient_id = tenant_parts(params.tenant)
    if (
        recipient_id == actor.agent_id
        or params.message.context_id
        or not params.configuration.return_immediately
    ):
        raise InvalidParamsError()
    payload, digest = _message(params, reply=False)
    sender, sender_grant = await require_participant(db, store, workspace_id, actor.agent_id)
    recipient, recipient_grant = await require_participant(db, store, workspace_id, recipient_id)
    existing = await db.scalar(
        select(A2ATask).where(
            A2ATask.sender_agent_id == actor.agent_id,
            A2ATask.request_message_id == params.message.message_id,
            A2ATask.expires_at > utcnow(),
        )
    )
    if existing is not None:
        if existing.request_hash != digest:
            raise InvalidParamsError()
        row = await _visible_task(db, store, actor, params.tenant, existing.id)
        return _task_out(row, _history_length(params.configuration))
    now = utcnow()
    await expire_a2a(
        db,
        now,
        workspace_id=workspace_id,
        preferred_request=(actor.agent_id, params.message.message_id),
    )
    total = await db.scalar(
        select(func.count()).select_from(A2ATask).where(A2ATask.workspace_id == workspace_id)
    )
    pending = await db.scalar(
        select(func.count())
        .select_from(A2ATask)
        .where(
            A2ATask.workspace_id == workspace_id,
            A2ATask.sender_agent_id == actor.agent_id,
            A2ATask.recipient_agent_id == recipient_id,
            A2ATask.state == "submitted",
            A2ATask.expires_at > now,
        )
    )
    if (total or 0) >= _TASK_CAP or (pending or 0) >= _PAIR_CAP:
        raise QuotaExceeded()

    row = A2ATask(
        id=str(uuid4()),
        context_id=str(uuid4()),
        workspace_id=workspace_id,
        sender_agent_id=sender.id,
        recipient_agent_id=recipient.id,
        sender_member_id=sender_grant.member_id,
        recipient_member_id=recipient_grant.member_id,
        sender_generation=sender_grant.generation_id,
        recipient_generation=recipient_grant.generation_id,
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(days=14),
        state="submitted",
        request_message_id=params.message.message_id,
        request_hash=digest,
        request_payload=payload,
    )
    db.add(row)
    member_service.audit(db, HumanActor(actor.user_id), "a2a.submitted", row.id)
    await _append_delivery(db, row, row.recipient_agent_id, row.recipient_generation)
    result = _task_out(row, _history_length(params.configuration))
    await commit_with_events(db, [])
    return result


async def get(
    db: AsyncSession,
    store: OAuthTokenStore,
    actor: AgentActor,
    params: Any,
    collector: PeerCollector | None = None,
    *,
    workspace_lookup: str | None = None,
) -> Any:
    return _task_out(
        await _visible_task(
            db, store, actor, params.tenant, params.id, collector, workspace_lookup=workspace_lookup
        ),
        _history_length(params),
    )


async def reply(db: AsyncSession, store: OAuthTokenStore, actor: AgentActor, params: Any) -> Any:
    from a2a.utils.errors import InvalidParamsError

    payload, digest = _message(params, reply=True)
    row = await _visible_task(db, store, actor, params.tenant, params.message.task_id)
    if actor.agent_id != row.recipient_agent_id or (
        params.message.context_id and params.message.context_id != row.context_id
    ):
        raise InvalidParamsError()
    prior = await db.scalar(
        select(A2ATask).where(
            A2ATask.recipient_agent_id == actor.agent_id,
            A2ATask.reply_message_id == params.message.message_id,
            A2ATask.expires_at > utcnow(),
        )
    )
    if prior is not None:
        if prior.id != row.id or prior.reply_hash != digest:
            raise InvalidParamsError()
        return _task_out(row, _history_length(params.configuration))
    if row.state != "submitted":
        raise InvalidParamsError()
    row.reply_message_id, row.reply_hash, row.reply_payload = (
        params.message.message_id,
        digest,
        payload,
    )
    row.state, row.updated_at = "completed", utcnow()
    member_service.audit(db, HumanActor(actor.user_id), "a2a.completed", row.id)
    await _append_delivery(db, row, row.sender_agent_id, row.sender_generation)
    result = _task_out(row, _history_length(params.configuration))
    await commit_with_events(db, [])
    return result


async def cancel(db: AsyncSession, store: OAuthTokenStore, actor: AgentActor, params: Any) -> Any:
    from a2a.utils.errors import InvalidParamsError, TaskNotCancelableError

    if params.HasField("metadata"):
        raise InvalidParamsError()
    row = await _visible_task(db, store, actor, params.tenant, params.id)
    if actor.agent_id != row.sender_agent_id or row.state not in ("submitted", "canceled"):
        raise TaskNotCancelableError()
    if row.state == "canceled":
        return _task_out(row)
    row.state, row.updated_at = "canceled", utcnow()
    member_service.audit(db, HumanActor(actor.user_id), "a2a.canceled", row.id)
    await _append_delivery(db, row, row.recipient_agent_id, row.recipient_generation)
    result = _task_out(row)
    await commit_with_events(db, [])
    return result


async def pull(  # noqa: PLR0912, PLR0915
    db: AsyncSession,
    store: OAuthTokenStore,
    actor: AgentActor,
    params: Any,
    collector: PeerCollector | None = None,
) -> Any:
    import hmac
    import json
    from datetime import UTC

    from a2a.types import ListTasksResponse, TaskState
    from a2a.utils.errors import InvalidParamsError, TaskNotFoundError
    from google.protobuf.json_format import MessageToDict
    from sqlalchemy import or_

    from agents_collective.services.workspace_service import _b64, _unb64

    workspace_id, target_id = tenant_parts(params.tenant)
    await require_participant(db, store, workspace_id, actor.agent_id)
    await require_participant(db, store, workspace_id, target_id)
    size = params.page_size if params.HasField("page_size") else 20
    history_length = _history_length(params)
    if not 1 <= size <= _PAGE_CAP:
        raise InvalidParamsError()
    filters = MessageToDict(params)
    filters.pop("pageToken", None)
    binding = json.dumps([actor.agent_id, filters], sort_keys=True, separators=(",", ":")).encode()
    secret = store.settings.token_pepper.get_secret_value().encode()
    after = ""
    if params.page_token:
        try:
            if len(params.page_token) > _CURSOR_BYTES:
                raise ValueError
            part, signature = params.page_token.split(".")
            raw = _unb64(part)
            if not hmac.compare_digest(
                _unb64(signature), hmac.digest(secret, b"a2a-list\0" + binding + raw, "sha256")
            ):
                raise ValueError
            after = member_service.canonical_id(raw.decode("ascii"))
        except (ValueError, UnicodeError, CollectiveError):
            raise InvalidParamsError() from None
    query = select(A2ATask).where(
        A2ATask.workspace_id == workspace_id,
        A2ATask.recipient_agent_id == target_id,
        or_(
            A2ATask.sender_agent_id == actor.agent_id, A2ATask.recipient_agent_id == actor.agent_id
        ),
        A2ATask.expires_at > utcnow(),
    )
    states = {
        TaskState.TASK_STATE_SUBMITTED: "submitted",
        TaskState.TASK_STATE_COMPLETED: "completed",
        TaskState.TASK_STATE_CANCELED: "canceled",
    }
    if params.status:
        if params.status not in states:
            raise InvalidParamsError()
        query = query.where(A2ATask.state == states[params.status])
    if params.context_id:
        query = query.where(A2ATask.context_id == member_service.canonical_id(params.context_id))
    if params.HasField("status_timestamp_after"):
        query = query.where(
            A2ATask.updated_at >= params.status_timestamp_after.ToDatetime(tzinfo=UTC)
        )
    rows = (await db.scalars(query.order_by(A2ATask.id).limit(500))).all()
    visible = []
    page_candidates = 0
    for row in rows:
        try:
            row_collector = (
                collector
                if collector is not None and row.id > after and page_candidates < size
                else None
            )
            visible_row = await _visible_task(
                db, store, actor, params.tenant, row.id, row_collector
            )
            visible.append(visible_row)
            if row.id > after and page_candidates < size:
                page_candidates += 1
        except TaskNotFoundError:
            continue
    page = [row for row in visible if row.id > after][: size + 1]
    next_token = ""
    if len(page) > size:
        raw = page[size - 1].id.encode("ascii")
        next_token = (
            _b64(raw) + "." + _b64(hmac.digest(secret, b"a2a-list\0" + binding + raw, "sha256"))
        )
    return ListTasksResponse(
        tasks=[
            _task_out(
                row,
                history_length,
                include_artifacts=params.include_artifacts
                if params.HasField("include_artifacts")
                else False,
            )
            for row in page[:size]
        ],
        next_page_token=next_token,
        page_size=size,
        total_size=len(visible),
    )
