"""Single fresh-cookie authority runner and operation metadata for workspace adapters."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, TypeVar
from urllib.parse import parse_qsl

from fastapi import Request
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from agents_collective.api.schemas import (
    AgentGrant,
    AgentGrantRevoke,
    AgentRegister,
    DeleteResource,
    ErasureConfirmation,
    InviteCreate,
    InviteRedeem,
    InviteSelect,
    MemberNote,
    MemberRole,
    StrictInput,
    TaskCancel,
    TaskClaim,
    TaskCreate,
    TaskGrantInput,
    TaskRedactReviewFeedback,
    TaskRelease,
    TaskReview,
    TaskSubmit,
    WorkspaceCreate,
    WorkspaceLeave,
    WorkspaceTransfer,
)
from agents_collective.auth.api_keys import require_admitted_owner
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.sessions import (
    _lock_admission,
    clear_join_selection,
    selection_from_session,
    stage_session_join,
    verify_console_session_in_transaction,
)
from agents_collective.errors import (
    CollectiveError,
    CredentialStoreUnavailable,
    ForbiddenRole,
    InviteInvalid,
    RateLimited,
    ValidationFailed,
)
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.csrf import require_csrf
from agents_collective.security.rate_limit import Limiter
from agents_collective.security.workspace_inputs import WorkspaceSecurityInputs
from agents_collective.services import (
    agent_service,
    erasure_service,
    invite_service,
    member_service,
    workspace_service,
)
from agents_collective.services.audit_service import AuditAttempt, mark_mcp_dispatch
from agents_collective.services.authz import HumanActor, require_member

_TASK_TTL_DIGITS = 5
_TASK_VERSION_DIGITS = 10
_TASK_RETRIES = 3
_T = TypeVar("_T")

_MAX_PAGE_SIZE = 50
_MAX_LIMIT_DIGITS = 2
_MAX_CURSOR_LENGTH = 512
_MAX_ACCEPT_BYTES = 128


@dataclass(frozen=True, slots=True)
class OperationSpec:
    name: str
    mutation: bool
    rate_action: str
    policy: str
    min_role: str | None = None


OPERATIONS = {
    "workspace_create": OperationSpec(
        "workspace_create", True, "create", "admitted-human provision"
    ),
    "workspace_list": OperationSpec("workspace_list", False, "read", "membership-filtered read"),
    "workspace_get": OperationSpec("workspace_get", False, "read", "membership", "viewer"),
}


OPERATIONS.update(
    {
        "invite_create": OperationSpec(
            "invite_create", True, "invite-create", "membership", "admin"
        ),
        "invite_list": OperationSpec("invite_list", False, "read", "membership", "admin"),
        "invite_revoke": OperationSpec("invite_revoke", True, "read", "membership", "admin"),
        "invite_preview": OperationSpec(
            "invite_preview", False, "invite-preview", "admitted-human invite proof"
        ),
        "invite_select": OperationSpec(
            "invite_select", True, "invite-preview", "admitted-human candidate selection"
        ),
        "invite_redeem": OperationSpec(
            "invite_redeem", True, "invite-guess", "admitted-human invite proof"
        ),
        "join_stage": OperationSpec(
            "join_stage", False, "invite-preview", "bounded raw-link GET staging only"
        ),
        "join_cancel": OperationSpec("join_cancel", True, "read", "admitted-human selection only"),
        "member_list": OperationSpec("member_list", False, "read", "membership", "viewer"),
        "member_note": OperationSpec("member_note", True, "read", "membership", "viewer"),
        "member_set_role": OperationSpec("member_set_role", True, "read", "membership", "admin"),
        "member_revoke": OperationSpec("member_revoke", True, "read", "membership", "admin"),
        "workspace_leave": OperationSpec(
            "workspace_leave", True, "read", "exact own membership or left-row replay"
        ),
        "workspace_transfer_owner": OperationSpec(
            "workspace_transfer_owner",
            True,
            "read",
            "membership after sorted User preflight",
            "owner",
        ),
    }
)


OPERATIONS.update(
    {
        "connection_list": OperationSpec(
            "connection_list", False, "agent-control-read", "owned account"
        ),
        "agent_list": OperationSpec("agent_list", False, "agent-control-read", "owned account"),
        "agent_register": OperationSpec("agent_register", True, "agent-configure", "owned account"),
        "agent_disable": OperationSpec("agent_disable", True, "agent-revoke", "owned account"),
        "agent_grant": OperationSpec(
            "agent_grant", True, "agent-configure", "own membership", "viewer"
        ),
        "agent_revoke_grant": OperationSpec(
            "agent_revoke_grant", True, "agent-revoke", "owned stored grant"
        ),
    }
)
OPERATIONS.update(
    {
        "listener_issue": OperationSpec(
            "listener_issue", True, "agent-configure", "own messaging grant", "member"
        ),
        "listener_revoke": OperationSpec(
            "listener_revoke", True, "agent-revoke", "owned stored messaging grant"
        ),
        "messaging_grant": OperationSpec(
            "messaging_grant", True, "agent-configure", "own membership", "member"
        ),
        "messaging_revoke": OperationSpec(
            "messaging_revoke", True, "agent-revoke", "owned stored grant"
        ),
    }
)
OPERATIONS.update(
    {
        "task_list": OperationSpec("task_list", False, "read", "task permission", "viewer"),
        "task_get": OperationSpec("task_get", False, "read", "task permission", "viewer"),
        **{
            name: OperationSpec(
                name, True, "task-write", "task permission and action ownership", "member"
            )
            for name in ("task_create", "task_claim", "task_release", "task_cancel", "task_submit")
        },
        "task_review": OperationSpec(
            "task_review", True, "task-write", "independent console reviewer", "member"
        ),
        "task_redact_review_feedback": OperationSpec(
            "task_redact_review_feedback", True, "task-write", "review author", "member"
        ),
        "task_grant": OperationSpec(
            "task_grant", True, "agent-configure", "own membership", "viewer"
        ),
        "task_revoke": OperationSpec(
            "task_revoke", True, "agent-revoke", "owned stored task grant"
        ),
        "task_grant_list": OperationSpec(
            "task_grant_list", False, "agent-control-read", "owned account"
        ),
    }
)
_PRIVACY = {"privacy_page", "privacy_export_create", "privacy_export_download"}
OPERATIONS.update(
    {
        name: OperationSpec(
            name, name == "privacy_export_create", "read", "recent interactive human session"
        )
        for name in _PRIVACY
    }
)

_ERASURE = {"erasure_confirm", "erasure_accept", "erasure_status"}
OPERATIONS.update(
    {
        "erasure_confirm": OperationSpec(
            "erasure_confirm", False, "read", "recent interactive human session"
        ),
        "erasure_accept": OperationSpec(
            "erasure_accept", True, "read", "recent interactive human session"
        ),
        "erasure_status": OperationSpec("erasure_status", False, "read", "one-request capability"),
    }
)

_DELETES = {"workspace_delete", "task_delete", "agent_delete"}
_HISTORIES = {"workspace_history", "task_history", "deleted_history", "deleted_task_history"}
OPERATIONS.update(
    {
        **{name: OperationSpec(name, True, "delete", "stored human owner") for name in _DELETES},
        **{
            name: OperationSpec(name, False, "read", "scoped human audit history")
            for name in _HISTORIES
        },
    }
)
_AGENT_CONTROL_LISTS = {"connection_list", "agent_list", "task_grant_list"}
_AGENT_REVOKES = {
    "agent_disable",
    "agent_revoke_grant",
    "messaging_revoke",
    "task_revoke",
    "listener_revoke",
}


def operation(name: str) -> OperationSpec:
    return OPERATIONS[name]


def _query(request: Request, operation_name: str) -> dict[str, str]:
    def bad_query() -> None:
        raise CollectiveError("validation_failed", 400, "Query parameters are invalid.")

    try:
        pairs = parse_qsl(
            request.scope.get("query_string", b"").decode("ascii"),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=8,
        )
    except (UnicodeError, ValueError):
        bad_query()
    values = {}
    for key, value in pairs:
        if key in values:
            bad_query()
        values[key] = value
    allowed = (
        {"limit", "cursor"}
        if operation_name
        in _HISTORIES
        | {
            "workspace_list",
            "invite_list",
            "connection_list",
            "agent_list",
            "task_list",
            "task_grant_list",
        }
        else set()
    )
    if set(values) - allowed:
        bad_query()
    if operation_name not in _HISTORIES | {
        "workspace_list",
        "invite_list",
        "connection_list",
        "agent_list",
        "task_list",
        "task_grant_list",
    }:
        return {}
    limit_raw = values.get("limit", "20")
    if (
        not isinstance(limit_raw, str)
        or not limit_raw.isascii()
        or not limit_raw.isdecimal()
        or len(limit_raw) > _MAX_LIMIT_DIGITS
    ):
        bad_query()
    limit = int(limit_raw)
    if not 1 <= limit <= _MAX_PAGE_SIZE:
        bad_query()
    cursor = values.get("cursor")
    return {"limit": str(limit), **({"cursor": cursor} if cursor is not None else {})}


def decode_body(raw: bytes, media: str | None, media_valid: bool) -> tuple[dict[str, Any], bool]:
    # Existing decoder is envelope-only; keep old native workspace create semantics.
    from agents_collective.api.console_workspaces import _parse_create_input

    return _parse_create_input(raw, media, media_valid)


def _task_form_versions(data: dict[str, Any]) -> None:
    for field in ("expected_brief_version", "expected_version_no", "base_version_no"):
        if field not in data:
            continue
        raw_version = data[field]
        if (
            not isinstance(raw_version, str)
            or not raw_version.isascii()
            or not raw_version.isdecimal()
            or len(raw_version) > _TASK_VERSION_DIGITS
        ):
            raise ValidationFailed()
        data[field] = int(raw_version)


def _domain(name: str, envelope: dict[str, Any], form: bool) -> dict[str, Any]:
    from agents_collective.api.schemas import MessagingGrantInput, MessagingRevokeInput

    models: dict[str, type[BaseModel]] = {
        **dict.fromkeys(_DELETES, DeleteResource),
        "erasure_accept": ErasureConfirmation,
        "task_create": TaskCreate,
        "task_claim": TaskClaim,
        "task_release": TaskRelease,
        "task_cancel": TaskCancel,
        "task_submit": TaskSubmit,
        "task_review": TaskReview,
        "task_redact_review_feedback": TaskRedactReviewFeedback,
        "task_grant": TaskGrantInput,
        "task_revoke": TaskGrantInput,
        "messaging_grant": MessagingGrantInput,
        "messaging_revoke": MessagingRevokeInput,
        "listener_issue": MessagingRevokeInput,
        "listener_revoke": MessagingRevokeInput,
        "agent_register": AgentRegister,
        "agent_grant": AgentGrant,
        "agent_revoke_grant": AgentGrantRevoke,
        "workspace_create": WorkspaceCreate,
        "invite_create": InviteCreate,
        "invite_select": InviteSelect,
        "invite_redeem": InviteRedeem,
        "member_note": MemberNote,
        "member_set_role": MemberRole,
        "workspace_leave": WorkspaceLeave,
        "workspace_transfer_owner": WorkspaceTransfer,
    }
    data = {key: value for key, value in envelope.items() if key != "csrf_token"}
    if form:
        if name in {"task_grant", "task_revoke"}:
            data["permissions"] = [
                permission
                for key, permission in (("task_read", "task:read"), ("task_write", "task:write"))
                if data.pop(key, None) == "true"
            ]
        if name in {"task_create", "task_claim"} and "lease_seconds" in data:
            raw_ttl = data["lease_seconds"]
            if (
                not isinstance(raw_ttl, str)
                or not raw_ttl.isascii()
                or not raw_ttl.isdecimal()
                or len(raw_ttl) > _TASK_TTL_DIGITS
            ):
                raise ValidationFailed()
            data["lease_seconds"] = int(raw_ttl)
        if name in {"task_submit", "task_review"}:
            _task_form_versions(data)
            if name == "task_review" and data.get("feedback") == "":
                data.pop("feedback")
        if name == "messaging_grant" and data.get("api_key_id") == "":
            data.pop("api_key_id")
        for key in ("max_uses", "expiry_days"):
            if key in data:
                raw = data[key]
                if (
                    not isinstance(raw, str)
                    or not raw.isascii()
                    or not raw.isdecimal()
                    or len(raw) > _MAX_LIMIT_DIGITS
                ):
                    raise ValidationFailed()
                data[key] = int(raw)
        if (
            name in _DELETES | {"workspace_transfer_owner", "erasure_accept"}
            and data.get("confirmed") == "true"
        ):
            data["confirmed"] = True
    try:
        models.get(name, StrictInput).model_validate(data)
    except ValidationError:
        raise ValidationFailed() from None
    # Return raw text, not normalized DTO text, for the service's dual scanner.
    return data


def require_create_json(request: Request) -> None:
    values = [value for key, value in request.scope.get("headers", []) if key.lower() == b"accept"]
    if (
        len(values) != 1
        or len(values[0]) > _MAX_ACCEPT_BYTES
        or values[0].strip() != b"application/json"
    ):
        raise CollectiveError(
            "not_acceptable", 406, "Invitation creation requires application/json."
        )


async def _audit_refusal(request: Request, user_id: str | None, name: str, reason: str) -> None:
    settings = request.app.state.settings
    if not request.app.state.workspace_limiter.invite_refusal_audit(request, settings, user_id):
        return
    audit = AuditAttempt.operation(name, "console", None, None)
    audit.actor_user = user_id
    await audit.failed(
        request.app.state.sessionmaker,
        denied=True,
        required=False,
        legacy_operation=name,
        reason=reason,
    )


async def _run_console_operation(  # noqa: PLR0912, PLR0915
    request: Request,
    name: str,
    security: WorkspaceSecurityInputs,
    *,
    raw_body: bytes | None = None,
    path_id: str | None = None,
    target_id: str | None = None,
    audit: AuditAttempt,
) -> tuple[dict[str, Any], str]:
    spec = operation(name)
    settings = request.app.state.settings
    sessionmaker = request.app.state.sessionmaker
    limiter = request.app.state.workspace_limiter
    actor: HumanActor | None = None
    try:
        # Only this named, non-mutating domain operation admits anonymous staging.
        if name == "join_stage" and security.credential is None:
            _query(request, name)
            limiter.check_invite_preview(request, settings)
            handle = await invite_service.stage_anonymous_join(
                sessionmaker, settings, path_id or "", old_browser_token=security.join_browser_token
            )
            return {"browser_token": handle}, ""
        async with sessionmaker() as db:
            await db.begin()
            audit.recorded = False
            db.info["collective_audit"] = audit
            try:
                if name == "erasure_status":
                    _query(request, name)
                    state = await erasure_service.read_status(
                        db, settings, target_id or "", security.erasure_cookie
                    )
                    limiter.check_workspace_read("erasure-status:" + (target_id or ""))
                    audit.success(db)
                    await db.commit()
                    return {"state": state}, ""
                erasure_locks = None
                if (
                    name == "erasure_accept"
                    and settings.erasure_acceptance_enabled
                    and settings.env == "dev"
                ):
                    erasure_locks = await erasure_service.lock_acceptance_credentials(
                        db, settings, security.credential
                    )
                if name == "agent_delete":
                    await _lock_admission(db)
                if name in {"workspace_transfer_owner", "agent_delete"}:
                    principal, session = await verify_console_session_in_transaction(
                        db, settings, security.credential, lock_user=False
                    )
                else:
                    principal, session = await verify_console_session_in_transaction(
                        db, settings, security.credential
                    )
                await require_admitted_owner(db, settings, principal.user_id)
                actor = HumanActor(principal.user_id)
                audit.actor_user = actor.user_id
                if name in _PRIVACY:
                    from agents_collective.services.privacy_service import require_enabled

                    require_enabled(settings)
                if name in _ERASURE:
                    erasure_service.require_enabled(settings)

                async def revalidate() -> None:
                    fresh, current_session = await verify_console_session_in_transaction(
                        db, settings, security.credential
                    )
                    await require_admitted_owner(db, settings, fresh.user_id)
                    if fresh.user_id != actor.user_id or current_session.id != session.id:
                        from agents_collective.errors import Unauthorized

                        raise Unauthorized()

                if name in _AGENT_CONTROL_LISTS:
                    limiter.check_agent_control_read(principal.user_id)
                elif name not in _AGENT_REVOKES:
                    limiter.check_workspace_read(principal.user_id)
                domain = {}
                if spec.mutation:
                    envelope, form = decode_body(
                        raw_body or b"", security.media_type, security.media_valid
                    )
                    csrf = envelope.get("csrf_token")
                    require_csrf(
                        csrf if isinstance(csrf, str) else None,
                        principal.csrf_hash,
                        principal.credential,
                        security.origin,
                        settings,
                    )
                    _query(request, name)
                    domain = _domain(name, envelope, form)
                else:
                    _query(request, name)
                if name in _AGENT_REVOKES or name in {
                    "agent_register",
                    "agent_grant",
                    "messaging_grant",
                    "listener_issue",
                    "task_grant",
                }:
                    limiter.check_agent_mutation(actor.user_id, revoking=name in _AGENT_REVOKES)
                locked_users = None
                if name == "workspace_transfer_owner":
                    locked_users = await member_service._lock_transfer_users(
                        db, actor, path_id or "", domain["member_id"]
                    )
                    principal, session = await verify_console_session_in_transaction(
                        db, settings, security.credential
                    )
                    await require_admitted_owner(db, settings, principal.user_id)
                if name in {"invite_select", "invite_preview", "join_stage"}:
                    limiter.check_invite_preview(request, settings, actor.user_id)
                elif name == "invite_redeem":
                    limiter.check_invite_guess(request, settings, actor.user_id)
                if name == "erasure_confirm":
                    prepared = await erasure_service.prepare_confirmation(db, settings, session)
                    data: dict[str, Any] = {
                        "challenge": prepared.cookie,
                        "request_id": prepared.request_id,
                    }
                elif name == "erasure_accept":
                    if erasure_locks is None:
                        raise CredentialStoreUnavailable()
                    request_id = await erasure_service.accept_erasure(
                        db,
                        settings,
                        request.app.state.oauth_store,
                        principal,
                        session,
                        erasure_locks,
                        security.erasure_cookie,
                    )
                    data = {"request_id": request_id}
                    audit.success(db)
                elif name in _PRIVACY:
                    from agents_collective.services import privacy_service

                    expires_at = await privacy_service.require_recent_human(db, session)
                    data = {}
                    if name == "privacy_export_create":
                        data["id"] = await privacy_service.build_personal_export(
                            db, settings, principal, session, expires_at
                        )
                        audit.success(db)
                    elif name == "privacy_export_download":
                        data["payload"] = await privacy_service.open_export(
                            db, settings, session, target_id or ""
                        )
                elif name in _DELETES:
                    from agents_collective.services import lifecycle_service

                    key = domain["idempotency_key"]
                    if name == "agent_delete":
                        limiter.check_agent_mutation(actor.user_id, revoking=True)
                        data = await lifecycle_service.delete_agent(
                            db,
                            actor,
                            request.app.state.oauth_store,
                            path_id or "",
                            key,
                            revalidate=revalidate,
                        )
                    else:
                        limiter.check_task_mutation(actor.user_id, path_id or "")
                        if name == "workspace_delete":
                            data = await lifecycle_service.delete_workspace(
                                db,
                                actor,
                                path_id or "",
                                key,
                                revalidate=revalidate,
                            )
                        else:
                            data = await lifecycle_service.delete_task(
                                db,
                                actor,
                                path_id or "",
                                target_id or "",
                                key,
                                revalidate=revalidate,
                            )
                elif name in _HISTORIES:
                    from agents_collective.services import audit_history_service

                    args = _query(request, name)
                    limit, cursor = int(args["limit"]), args.get("cursor")
                    if name in {"deleted_history", "deleted_task_history"}:
                        page = await audit_history_service.list_deleted_history(
                            db,
                            actor,
                            settings,
                            path_id or "",
                            task_id=target_id,
                            limit=limit,
                            cursor=cursor,
                        )
                    elif name == "task_history":
                        page = await audit_history_service.list_task_history(
                            db,
                            actor,
                            settings,
                            path_id or "",
                            target_id or "",
                            limit=limit,
                            cursor=cursor,
                        )
                    else:
                        page = await audit_history_service.list_workspace_history(
                            db,
                            actor,
                            settings,
                            path_id or "",
                            limit=limit,
                            cursor=cursor,
                        )
                    data = page.model_dump(mode="json")
                elif name.startswith("task_"):
                    from agents_collective.services import task_grant_service, task_service

                    if name == "task_grant_list":
                        data = await task_grant_service.list_controls(
                            db,
                            actor,
                            settings,
                            revalidate=revalidate,
                            limit=int(_query(request, name)["limit"]),
                            cursor=_query(request, name).get("cursor"),
                        )
                    elif name in {"task_grant", "task_revoke"}:
                        if name == "task_grant":
                            data = await task_grant_service.grant(
                                db,
                                actor,
                                settings,
                                request.app.state.oauth_store,
                                path_id or "",
                                target_id or "",
                                revalidate=revalidate,
                                **domain,
                            )
                        else:
                            data = await task_grant_service.revoke(
                                db,
                                actor,
                                settings,
                                path_id or "",
                                target_id or "",
                                revalidate=revalidate,
                                **domain,
                            )
                    else:
                        if spec.mutation:
                            limiter.check_task_mutation(actor.user_id, path_id or "")
                        if name == "task_list":
                            args = _query(request, name)
                            data = await task_service.list_for_workspace(
                                db,
                                actor,
                                settings,
                                path_id or "",
                                limit=int(args["limit"]),
                                cursor=args.get("cursor"),
                                revalidate=revalidate,
                            )
                        elif name == "task_redact_review_feedback":
                            redaction = await task_service.redact_review_feedback(
                                db,
                                actor,
                                path_id or "",
                                target_id or "",
                                domain["review_id"],
                                revalidate=revalidate,
                            )
                            audit.add(
                                db,
                                audit.action,
                                redaction["review_id"],
                                outcome="success" if redaction["changed"] else "no_change",
                            )
                            data = redaction
                        elif name == "task_get":
                            data = await task_service.get(
                                db,
                                actor,
                                settings,
                                path_id or "",
                                target_id or "",
                                revalidate=revalidate,
                            )
                        else:
                            fn = getattr(task_service, name.removeprefix("task_"))
                            ids = (
                                (path_id or "",)
                                if name == "task_create"
                                else (path_id or "", target_id or "")
                            )
                            data = await fn(
                                db, actor, settings, *ids, revalidate=revalidate, **domain
                            )
                elif name in _AGENT_CONTROL_LISTS:
                    args = _query(request, name)
                    if name == "connection_list":
                        data = await agent_service.list_connections(
                            db,
                            actor,
                            settings,
                            request.app.state.oauth_store,
                            limit=int(args["limit"]),
                            cursor=args.get("cursor"),
                        )
                    else:
                        data = await agent_service.list_for_user(
                            db, actor, settings, limit=int(args["limit"]), cursor=args.get("cursor")
                        )
                        from agents_collective.services import task_grant_service

                        data["task_controls"] = await task_grant_service.attach_controls(
                            db, actor, settings, data, revalidate=revalidate
                        )
                        if settings.a2a_enabled:
                            from agents_collective.services import messaging_service

                            await messaging_service.list_controls(db, actor, settings, data)
                elif name in {"listener_issue", "listener_revoke"}:
                    from agents_collective.services import listener_service

                    data = await listener_service.control(
                        db,
                        actor,
                        request.app.state.oauth_store,
                        path_id or "",
                        target_id or "",
                        issue=name == "listener_issue",
                        **domain,
                    )
                    if data["changed"]:
                        audit.success(db)
                elif name in {"messaging_grant", "messaging_revoke"}:
                    from agents_collective.services import messaging_service

                    if name == "messaging_grant":
                        data = await messaging_service.grant(
                            db,
                            actor,
                            settings,
                            request.app.state.oauth_store,
                            path_id or "",
                            target_id or "",
                            **domain,
                        )
                    else:
                        data = await messaging_service.revoke(
                            db, actor, settings, path_id or "", target_id or "", **domain
                        )
                elif name == "agent_register":
                    data = await agent_service.register(
                        db, actor, settings, request.app.state.oauth_store, **domain
                    )
                elif name == "agent_disable":
                    data = await agent_service.disable(db, actor, settings, path_id or "")
                elif name == "agent_grant":
                    data = await agent_service.grant_workspace(
                        db,
                        actor,
                        settings,
                        request.app.state.oauth_store,
                        path_id or "",
                        target_id or "",
                        **domain,
                    )
                elif name == "agent_revoke_grant":
                    data = await agent_service.revoke_workspace(
                        db, actor, settings, path_id or "", target_id or "", **domain
                    )
                elif name == "workspace_create":
                    limiter.check_workspace_create(principal.user_id)
                    data = await workspace_service.create(
                        db, actor, settings, domain["name"], domain.get("brief", "")
                    )
                elif name == "workspace_list":
                    args = _query(request, name)
                    data = await workspace_service.list_for_user(
                        db, actor, settings, limit=int(args["limit"]), cursor=args.get("cursor")
                    )
                elif name == "workspace_get":
                    data = await workspace_service.get(db, actor, path_id or "")
                elif name == "invite_create":
                    await require_member(
                        db,
                        actor,
                        member_service.canonical_id(path_id or ""),
                        min_role="admin",
                        for_write=True,
                        lock_workspace=True,
                    )
                    require_create_json(request)
                    limiter.check_invite_create(actor.user_id, settings)
                    data = await invite_service.create(db, actor, settings, path_id or "", **domain)
                elif name == "invite_list":
                    args = _query(request, name)
                    data = await invite_service.list_for_workspace(
                        db,
                        actor,
                        settings,
                        path_id or "",
                        limit=int(args["limit"]),
                        cursor=args.get("cursor"),
                    )
                elif name == "invite_revoke":
                    data = await invite_service.revoke(db, actor, path_id or "", target_id or "")
                elif name in {"join_stage", "invite_select"}:
                    await stage_session_join(
                        db,
                        settings,
                        principal,
                        session,
                        **(
                            {"raw_link": path_id or ""}
                            if name == "join_stage"
                            else {"raw_code": domain["code"]}
                        ),
                    )
                    data = {"changed": True}
                elif name == "invite_preview":
                    if session.pending_join_token_hash is None:
                        data = {"preview": None, "confirmation": None}
                    else:
                        selection = selection_from_session(settings, principal, session)
                        preview, confirmation = await invite_service.preview(
                            db, actor, settings, selection
                        )
                        data = {"preview": preview, "confirmation": confirmation}
                elif name == "invite_redeem":
                    selection = selection_from_session(settings, principal, session)
                    data = await invite_service.redeem(
                        db,
                        actor,
                        settings,
                        selection,
                        domain["confirmation"],
                        domain.get("note", ""),
                    )
                elif name == "join_cancel":
                    clear_join_selection(session)
                    data = {"changed": True}
                elif name == "member_list":
                    data = await member_service.list_active(db, actor, path_id or "")
                elif name == "member_note":
                    data = await member_service.set_note(db, actor, path_id or "", domain["note"])
                elif name == "member_set_role":
                    data = await member_service.set_role(
                        db, actor, path_id or "", target_id or "", domain["role"]
                    )
                elif name == "member_revoke":
                    data = await member_service.revoke(db, actor, path_id or "", target_id or "")
                elif name == "workspace_leave":
                    data = await member_service.leave(
                        db, actor, path_id or "", domain["expected_member_id"]
                    )
                elif name == "workspace_transfer_owner":
                    data = await member_service.transfer_owner(
                        db,
                        actor,
                        settings,
                        path_id or "",
                        domain["member_id"],
                        domain["confirmed"],
                        locked_users=locked_users,
                    )
                else:
                    raise RuntimeError("unregistered operation")
                if not audit.recorded:
                    if not spec.mutation or name in {"join_cancel", "invite_select"}:
                        audit.success(db)
                    else:
                        audit.unchanged(db)
                if db.in_transaction():
                    await db.commit()
                return data, principal.csrf_token
            except Exception:
                if db.in_transaction():
                    await db.rollback()
                raise
    except InviteInvalid:
        user_id = actor.user_id if actor else None
        rate_error = None
        try:
            limiter.record_invite_failure(request, settings, user_id)
        except RateLimitExceeded as exc:
            rate_error = exc
        await _audit_refusal(request, user_id, name, "invite_invalid")
        audit.refusal_handled = True
        if rate_error:
            raise RateLimited(retry_after_seconds=rate_error.retry_after_seconds) from None
        raise
    except RateLimitExceeded as exc:
        if name.startswith("invite_") or name.startswith("join_"):
            await _audit_refusal(request, actor.user_id if actor else None, name, "rate_limited")
            audit.refusal_handled = True
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    except CollectiveError as exc:
        if exc.status < HTTPStatus.INTERNAL_SERVER_ERROR and name.startswith(("invite_", "join_")):
            await _audit_refusal(request, actor.user_id if actor else None, name, exc.code)
            audit.refusal_handled = True
        raise
    except DBAPIError:
        raise
    except SQLAlchemyError:
        raise CredentialStoreUnavailable() from None


async def _run_agent_operation(  # noqa: PLR0912, PLR0915
    store: OAuthTokenStore,
    limiter: Limiter,
    name: str,
    workspace_id: str | None,
    *,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
    a2a_tools_exposed: bool = False,
    audit: AuditAttempt,
) -> dict[str, Any]:
    from mcp.server.auth.middleware.auth_context import get_access_token

    from agents_collective.auth.principal import principal_from_access_token

    try:
        async with store.factory() as db:
            await db.begin()
            audit.recorded = False
            db.info["collective_audit"] = audit
            try:
                token = get_access_token()
                actor = await principal_from_access_token(db, store, token)
                audit.actor_user, audit.actor_agent = actor.user_id, actor.agent_id

                async def revalidate() -> None:
                    if await principal_from_access_token(db, store, token) != actor:
                        from agents_collective.errors import Unauthorized

                        raise Unauthorized()

                limiter.check_agent_read(actor.user_id, actor.family_id, store.settings)
                if name == "workspace_list":
                    if workspace_id is not None or task_id is not None or payload:
                        raise ValidationFailed()
                    data = await agent_service.list_workspaces(
                        db,
                        actor,
                        a2a_enabled=a2a_tools_exposed and store.settings.a2a_enabled,
                    )
                    await revalidate()
                elif workspace_id is None:
                    raise ValidationFailed()
                elif name == "workspace_get":
                    data = await agent_service.get_workspace(
                        db,
                        actor,
                        workspace_id,
                        a2a_enabled=a2a_tools_exposed and store.settings.a2a_enabled,
                    )
                    await revalidate()
                else:
                    from agents_collective.services import task_service

                    values = payload or {}
                    if name == "task_list":
                        if set(values) - {"limit", "cursor"}:
                            raise ValidationFailed()
                        data = await task_service.list_for_workspace(
                            db, actor, store.settings, workspace_id, revalidate=revalidate, **values
                        )
                    elif name == "task_get":
                        if values:
                            raise ValidationFailed()
                        data = await task_service.get(
                            db,
                            actor,
                            store.settings,
                            workspace_id,
                            task_id or "",
                            revalidate=revalidate,
                        )
                    else:
                        limiter.check_task_mutation(actor.user_id, workspace_id)
                        fn = getattr(task_service, name.removeprefix("task_"))
                        ids = (
                            (workspace_id,)
                            if name == "task_create"
                            else (workspace_id, task_id or "")
                        )
                        data = await fn(
                            db, actor, store.settings, *ids, revalidate=revalidate, **values
                        )
                if operation(name).mutation:
                    audit.unchanged(db)
                else:
                    audit.success(db)
                if db.in_transaction():
                    await db.commit()
                return data
            except Exception:
                if db.in_transaction():
                    await db.rollback()
                raise
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    except DBAPIError:
        raise
    except SQLAlchemyError:
        raise CredentialStoreUnavailable() from None


async def _retry_task(call: Callable[[], Awaitable[_T]], name: str) -> _T:
    import asyncio

    for attempt in range(_TASK_RETRIES):
        try:
            return await call()
        except DBAPIError as exc:
            original = exc.orig
            retryable = getattr(original, "sqlite_errorcode", None) in (5, 6) or getattr(
                original, "sqlstate", None
            ) in {"40001", "40P01"}
            if (
                (not name.startswith("task_") and name not in _DELETES | _PRIVACY | _ERASURE)
                or not retryable
                or attempt == _TASK_RETRIES - 1
            ):
                raise CredentialStoreUnavailable() from None
            await asyncio.sleep(0.01 * (attempt + 1))
    raise CredentialStoreUnavailable()


async def run_console_operation(
    request: Request,
    name: str,
    security: WorkspaceSecurityInputs,
    *,
    raw_body: bytes | None = None,
    path_id: str | None = None,
    target_id: str | None = None,
) -> tuple[dict[str, Any], str]:
    origin = "console" if not request.url.path.startswith("/console/api/") else "rest"
    if security.media_type == "application/x-www-form-urlencoded":
        origin = "console"
    audit = AuditAttempt.operation(name, origin, path_id, target_id)
    request.state.collective_audited = True
    try:
        return await _retry_task(
            lambda: _run_console_operation(
                request,
                name,
                security,
                raw_body=raw_body,
                path_id=path_id,
                target_id=target_id,
                audit=audit,
            ),
            name,
        )
    except Exception as exc:
        required = name in _DELETES | _HISTORIES
        denied = isinstance(exc, CollectiveError) and exc.status < HTTPStatus.INTERNAL_SERVER_ERROR
        admitted = audit.actor_user is not None
        if not admitted and not isinstance(exc, RateLimited) and not audit.refusal_handled:
            admitted = request.app.state.workspace_limiter.invite_refusal_audit(
                request, request.app.state.settings, None
            )
        if admitted and not audit.refusal_handled:
            await audit.failed(
                request.app.state.sessionmaker,
                denied=denied,
                required=required,
                legacy_operation=name if denied and not required else None,
                reason=exc.code if isinstance(exc, CollectiveError) else None,
            )
        raise


# Audit or console registration never grants an agent operation.
_AGENT_OPERATIONS = frozenset(
    {
        "workspace_get",
        "workspace_list",
        "task_create",
        "task_list",
        "task_get",
        "task_claim",
        "task_release",
        "task_cancel",
        "task_submit",
    }
)


async def run_agent_operation(
    store: OAuthTokenStore,
    limiter: Limiter,
    name: str,
    workspace_id: str | None,
    *,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
    a2a_tools_exposed: bool = False,
) -> dict[str, Any]:
    if name not in _AGENT_OPERATIONS:
        raise ForbiddenRole()
    mark_mcp_dispatch()
    audit = AuditAttempt.operation(name, "mcp", workspace_id, task_id)
    try:
        return await _retry_task(
            lambda: _run_agent_operation(
                store,
                limiter,
                name,
                workspace_id,
                task_id=task_id,
                payload=payload,
                a2a_tools_exposed=a2a_tools_exposed,
                audit=audit,
            ),
            name,
        )
    except Exception as exc:
        await audit.failed(
            store.factory,
            denied=isinstance(exc, CollectiveError)
            and exc.status < HTTPStatus.INTERNAL_SERVER_ERROR,
            required=False,
        )
        raise
