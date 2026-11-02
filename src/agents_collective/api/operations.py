"""Single fresh-cookie authority runner and operation metadata for workspace adapters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Request
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from agents_collective.api.schemas import (
    AgentGrant,
    AgentGrantRevoke,
    AgentRegister,
    InviteCreate,
    InviteRedeem,
    InviteSelect,
    MemberNote,
    MemberRole,
    StrictInput,
    WorkspaceCreate,
    WorkspaceLeave,
    WorkspaceTransfer,
)
from agents_collective.auth.api_keys import require_admitted_owner
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.sessions import (
    clear_join_selection,
    selection_from_session,
    stage_anonymous_join,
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
    invite_service,
    member_service,
    workspace_service,
)
from agents_collective.services.authz import HumanActor, require_member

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
        "messaging_grant": OperationSpec(
            "messaging_grant", True, "agent-configure", "own membership", "member"
        ),
        "messaging_revoke": OperationSpec(
            "messaging_revoke", True, "agent-revoke", "owned stored grant"
        ),
    }
)
_AGENT_CONTROL_LISTS = {"connection_list", "agent_list"}
_AGENT_REVOKES = {"agent_disable", "agent_revoke_grant", "messaging_revoke"}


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
        if operation_name in {"workspace_list", "invite_list", "connection_list", "agent_list"}
        else set()
    )
    if set(values) - allowed:
        bad_query()
    if operation_name not in {"workspace_list", "invite_list", "connection_list", "agent_list"}:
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


def _domain(name: str, envelope: dict[str, Any], form: bool) -> dict[str, Any]:
    from agents_collective.api.schemas import MessagingGrantInput, MessagingRevokeInput

    models: dict[str, type[BaseModel]] = {
        "messaging_grant": MessagingGrantInput,
        "messaging_revoke": MessagingRevokeInput,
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
        if name == "workspace_transfer_owner" and data.get("confirmed") == "true":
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
    from uuid import uuid4

    from agents_collective.db import utcnow
    from agents_collective.models import Audit

    settings = request.app.state.settings
    if not request.app.state.workspace_limiter.invite_refusal_audit(request, settings, user_id):
        return
    try:
        async with request.app.state.sessionmaker() as db, db.begin():
            db.add(
                Audit(
                    id=str(uuid4()),
                    at=utcnow(),
                    actor_user=user_id,
                    action=name + ".refused",
                    target=None,
                    detail={"reason": reason},
                )
            )
    except SQLAlchemyError:
        raise CredentialStoreUnavailable() from None


async def run_console_operation(  # noqa: PLR0912, PLR0915
    request: Request,
    name: str,
    security: WorkspaceSecurityInputs,
    *,
    raw_body: bytes | None = None,
    path_id: str | None = None,
    target_id: str | None = None,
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
            handle = await stage_anonymous_join(
                sessionmaker, settings, path_id or "", old_browser_token=security.join_browser_token
            )
            return {"browser_token": handle}, ""
        async with sessionmaker() as db:
            await db.begin()
            try:
                if name == "workspace_transfer_owner":
                    principal, session = await verify_console_session_in_transaction(
                        db, settings, security.credential, lock_user=False
                    )
                else:
                    principal, session = await verify_console_session_in_transaction(
                        db, settings, security.credential
                    )
                await require_admitted_owner(db, settings, principal.user_id)
                actor = HumanActor(principal.user_id)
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
                if name in _AGENT_CONTROL_LISTS:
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
                        if settings.a2a_enabled:
                            from agents_collective.services import messaging_service

                            await messaging_service.list_controls(db, actor, settings, data)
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
        if rate_error:
            raise RateLimited(retry_after_seconds=rate_error.retry_after_seconds) from None
        raise
    except RateLimitExceeded as exc:
        if name not in {"workspace_create", "workspace_list", "workspace_get"}:
            await _audit_refusal(request, actor.user_id if actor else None, name, "rate_limited")
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    except CollectiveError as exc:
        if name not in {"workspace_create", "workspace_list", "workspace_get"}:
            await _audit_refusal(request, actor.user_id if actor else None, name, exc.code)
        raise
    except SQLAlchemyError:
        raise CredentialStoreUnavailable() from None


async def run_agent_operation(
    store: OAuthTokenStore, limiter: Limiter, name: str, workspace_id: str
) -> dict[str, Any]:
    # Generic viewer/read registry metadata must never authorize another agent operation.
    if name != "workspace_get":
        raise ForbiddenRole()
    from mcp.server.auth.middleware.auth_context import get_access_token

    from agents_collective.auth.principal import principal_from_access_token

    try:
        async with store.factory() as db, db.begin():
            actor = await principal_from_access_token(db, store, get_access_token())
            limiter.check_agent_read(actor.user_id, actor.family_id, store.settings)
            return await agent_service.get_workspace(db, actor, workspace_id)
    except RateLimitExceeded as exc:
        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
    except SQLAlchemyError:
        raise CredentialStoreUnavailable() from None
