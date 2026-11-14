"""Audit action policies and projections for Collective operation boundaries."""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from http import HTTPStatus
from types import MappingProxyType
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, CredentialStoreUnavailable
from agents_collective.models import Audit

_LOG = logging.getLogger(__name__)
_UUID_LENGTH = 36


# A mutable marker is shared with the SDK task that dispatches the semantic action.
MCP_AUDIT_DISPATCH: ContextVar[list[bool] | None] = ContextVar(
    "collective_mcp_audit_dispatch", default=None
)


def mark_mcp_dispatch() -> None:
    marker = MCP_AUDIT_DISPATCH.get()
    if marker is not None:
        marker[0] = True


@dataclass(frozen=True, slots=True)
class ActionPolicy:
    scope: str
    action: str
    transports: frozenset[str]
    actors: frozenset[str]
    outcomes: frozenset[str]
    labels: frozenset[str] = frozenset()


_HUMAN = frozenset({"console", "rest"})
_MUTATION_OUTCOMES = frozenset({"success", "no_change", "replay", "denied", "failed"})
_READ_OUTCOMES = frozenset({"success", "denied", "failed"})
_EDGE_OUTCOMES = frozenset({"denied", "failed"})
_MCP_OPERATIONS = frozenset(
    {
        "workspace_list",
        "workspace_get",
        "task_list",
        "task_get",
        "task_create",
        "task_claim",
        "task_release",
        "task_submit",
        "task_cancel",
    }
)
_READ_OPERATIONS = frozenset(
    {
        "workspace_list",
        "workspace_get",
        "connection_list",
        "agent_list",
        "task_grant_list",
        "task_list",
        "task_get",
        "invite_list",
        "invite_preview",
        "member_list",
        "workspace_history",
        "task_history",
        "deleted_history",
        "deleted_task_history",
        "join_stage",
        "privacy_page",
        "privacy_export_download",
        "erasure_confirm",
        "erasure_status",
    }
)
_LABELS = {
    "member_note": {"member.note_changed"},
    "member_set_role": {"member.role_changed"},
    "member_revoke": {"member.revoked"},
    "workspace_leave": {"member.left"},
    "workspace_transfer_owner": {"workspace.owner_transferred"},
    "agent_grant": {"agent.workspace_granted"},
    "agent_revoke_grant": {"agent.workspace_revoked"},
    "task_grant": {"agent.task_granted"},
    "task_revoke": {"agent.task_revoked"},
    "invite_redeem": {"invite.accepted"},
}


OPERATIONS = MappingProxyType(
    {
        name: ActionPolicy(
            "workspace" if name in {"invite_preview", "invite_redeem"} else scope,
            action,
            frozenset({"console"})
            if name
            in {
                "join_stage",
                "task_delete",
                "task_redact_review_feedback",
                "privacy_page",
                "privacy_export_create",
                "privacy_export_download",
                "erasure_confirm",
                "erasure_accept",
                "erasure_status",
                "workspace_delete",
                "agent_delete",
                "workspace_history",
                "task_history",
                "deleted_history",
                "deleted_task_history",
            }
            else _HUMAN | ({"mcp"} if name in _MCP_OPERATIONS else set()),
            frozenset({"anonymous", "human"})
            if name == "join_stage"
            else frozenset({"anonymous"})
            if name == "erasure_status"
            else frozenset({"human"}),
            _READ_OUTCOMES if name in _READ_OPERATIONS else _MUTATION_OUTCOMES,
            frozenset(_LABELS.get(name, set())),
        )
        for scope, entries in (
            (
                "account",
                {
                    "privacy_page": "privacy.view",
                    "erasure_confirm": "privacy.erasure_confirmation",
                    "erasure_accept": "privacy.erasure_accepted",
                    "erasure_status": "privacy.erasure_status",
                    "privacy_export_create": "privacy.export_created",
                    "privacy_export_download": "privacy.export_downloaded",
                    "workspace_list": "workspace.list",
                    "connection_list": "connection.list",
                    "agent_list": "agent.list",
                    "agent_register": "agent.registered",
                    "agent_disable": "agent.disabled",
                    "agent_delete": "agent.deleted",
                    "task_grant_list": "task_grant.list",
                    "join_stage": "join.staged",
                    "join_cancel": "join.cancelled",
                    "invite_select": "invite.selected",
                    "invite_preview": "invite.previewed",
                    "invite_redeem": "invite.redeemed",
                },
            ),
            (
                "workspace",
                {
                    "workspace_create": "workspace.created",
                    "workspace_get": "workspace.get",
                    "workspace_delete": "workspace.deleted",
                    "workspace_history": "history.workspace",
                    "deleted_history": "history.deleted",
                    "invite_create": "invite.created",
                    "invite_list": "invite.list",
                    "invite_revoke": "invite.revoked",
                    "member_list": "member.list",
                    "member_note": "member.note",
                    "member_set_role": "member.role",
                    "member_revoke": "member.revoke",
                    "workspace_leave": "workspace.leave",
                    "workspace_transfer_owner": "workspace.transfer",
                    "agent_grant": "agent.grant",
                    "agent_revoke_grant": "agent.revoke",
                    "messaging_grant": "messaging.granted",
                    "messaging_revoke": "messaging.revoked",
                    "listener_issue": "listener.issued",
                    "listener_revoke": "listener.revoked",
                    "task_grant": "task_grant.grant",
                    "task_revoke": "task_grant.revoke",
                    "task_list": "task.list",
                    "task_create": "task.create",
                },
            ),
            (
                "task",
                {
                    "task_get": "task.get",
                    "task_claim": "task.claim",
                    "task_release": "task.release",
                    "task_cancel": "task.cancel",
                    "task_submit": "task.submit",
                    "task_review": "task.review",
                    "task_redact_review_feedback": "task.review_feedback_redacted",
                    "task_delete": "task.deleted",
                    "task_history": "history.task",
                    "deleted_task_history": "history.deleted_task",
                },
            ),
        )
        for name, action in entries.items()
    }
)

A2A_ACTIONS = MappingProxyType(
    {
        "send": "a2a.send",
        "get": "a2a.get",
        "list": "a2a.list",
        "cancel": "a2a.cancel",
        "participants": "a2a.participants",
        "card": "a2a.card",
        "unsupported": "a2a.unsupported",
        "listener_acquire": "a2a.listener_acquire",
        "listener_renew": "a2a.listener_renew",
        "listener_release": "a2a.listener_release",
    }
)


def _standalone_policy(action: str) -> ActionPolicy:
    # Standalone domain writers bind the same vocabulary as the dispatchers.
    if action in _STANDALONE:
        return _STANDALONE[action]
    matches = [policy for policy in OPERATIONS.values() if action == policy.action]
    if len(matches) == 1:
        return matches[0]
    raise CredentialStoreUnavailable()


_A2A_LABELS = {
    "a2a.send": {"a2a.submitted", "a2a.completed"},
    "a2a.cancel": {"a2a.canceled"},
}
_STANDALONE = {
    action: ActionPolicy(
        "workspace",
        action,
        frozenset({"a2a"} if action.startswith("a2a.listener_") else {"mcp", "a2a"}),
        frozenset({"agent"}),
        _EDGE_OUTCOMES if action == "a2a.unsupported" else _MUTATION_OUTCOMES,
        frozenset(_A2A_LABELS.get(action, set())),
    )
    for action in A2A_ACTIONS.values()
}
for _edge in ("mcp", "a2a"):
    _name = _edge + ".transport"
    _STANDALONE[_name] = ActionPolicy(
        "account",
        _name,
        frozenset({_edge}),
        frozenset(),
        _EDGE_OUTCOMES,
    )
_STANDALONE["mcp.whoami"] = ActionPolicy(
    "account",
    "mcp.whoami",
    frozenset({"mcp"}),
    frozenset({"identity"}),
    _READ_OUTCOMES,
)

# Legacy callers may retain the exact stable reason codes required by operators.
_REASON_CODES = frozenset(
    {
        "unauthorized",
        "workspace_not_found",
        "agent_not_found",
        "forbidden_role",
        "invite_invalid",
        "stale_attempt",
        "claim_conflict",
        "version_conflict",
        "version_superseded",
        "brief_version_conflict",
        "idempotency_conflict",
        "task_state_invalid",
        "quota_exceeded",
        "rate_limited",
        "invalid_cursor",
        "cursor_expired",
        "validation_failed",
        "not_found",
        "task_blocked",
        "secret_detected",
        "token_in_query",
        "csrf_failed",
        "not_acceptable",
        "messaging_conflict",
        "agent_conflict",
        "payload_too_large",
        "AuthFailure",
        "Unauthorized",
        "CollectiveError",
        "provider_error",
    }
)


def _id(value: object) -> str | None:
    if not isinstance(value, str) or len(value) != _UUID_LENGTH:
        return None
    try:
        return value if str(UUID(value)) == value else None
    except ValueError:
        return None


@dataclass(slots=True)
class AuditAttempt:
    action: str
    origin: str
    workspace_id: str | None = None
    task_id: str | None = None
    actor_user: str | None = None
    actor_agent: str | None = None
    recorded: bool = False
    refusal_handled: bool = False
    operation_name: str | None = None

    @classmethod
    def operation(
        cls,
        name: str,
        origin: str,
        workspace: str | None,
        target: str | None,
    ) -> AuditAttempt:
        policy = OPERATIONS[name]
        if origin not in policy.transports:
            raise CredentialStoreUnavailable()
        return cls(
            policy.action,
            origin,
            _id(workspace) if policy.scope in {"workspace", "task"} else None,
            _id(target) if policy.scope == "task" or name == "deleted_history" else None,
            operation_name=name,
        )

    def success(self, db: AsyncSession) -> None:
        if not self.recorded:
            self.add(db, self.action, self.task_id)

    def add(
        self,
        db: AsyncSession,
        action: str,
        target: str | None,
        *,
        workspace: object = None,
        task: object = None,
        outcome: str = "success",
        reason: str | None = None,
        row_id: str | None = None,
    ) -> str:
        policy = (
            OPERATIONS[self.operation_name]
            if self.operation_name is not None
            else _standalone_policy(self.action)
        )
        actor = (
            "agent"
            if self.actor_agent is not None
            else "identity"
            if self.action == "mcp.whoami" and self.actor_user is not None
            else "human"
            if self.actor_user is not None
            else "system"
            if self.origin == "system"
            else "anonymous"
        )
        allowed_actor = actor in policy.actors or (
            self.origin == "mcp" and self.operation_name in _MCP_OPERATIONS and actor == "agent"
        )
        # Edge failures may lack a principal; a verified principal is never invented.
        if outcome in _EDGE_OUTCOMES and actor == "anonymous":
            allowed_actor = True
        refusal = self.operation_name is not None and action == self.operation_name + ".refused"
        if (
            self.origin not in policy.transports
            or outcome not in policy.outcomes
            or not allowed_actor
            or (
                self.origin == "mcp"
                and self.operation_name is not None
                and actor not in {"agent", "anonymous"}
            )
            or (actor == "agent" and self.actor_user is None)
            or (
                action != policy.action
                and action not in policy.labels
                and not (refusal and outcome == "denied")
            )
        ):
            raise CredentialStoreUnavailable()
        workspace_id = _id(workspace) or self.workspace_id
        task_id = _id(task) or self.task_id
        if (
            any(
                value is not None and _id(value) is None
                for value in (
                    target,
                    workspace,
                    task,
                    self.actor_user,
                    self.actor_agent,
                    workspace_id,
                    task_id,
                )
            )
            or (workspace_id is not None and policy.scope == "account")
            or (task_id is not None and (workspace_id is None or policy.scope == "account"))
        ):
            raise CredentialStoreUnavailable()
        detail = None
        if reason in _REASON_CODES and (refusal or action == "auth.refused"):
            detail = {"reason": reason}
        elif action in {"auth.login", "auth.session_issued", "auth.logout"}:
            detail = {"provider": "google"}
        elif action in {"oauth.consent_approved", "oauth.consent_denied"}:
            detail = {"scope": "collective", "resource_category": "mcp"}
        identifier = row_id or str(uuid4())
        db.add(
            Audit(
                id=identifier,
                at=utcnow(),
                action=action,
                actor_user=self.actor_user,
                actor_agent=self.actor_agent,
                target=target,
                workspace_id=workspace_id,
                task_id=task_id,
                origin=self.origin,
                outcome=outcome,
                detail=detail,
            )
        )
        self.recorded = True
        return identifier

    def unchanged(self, db: AsyncSession, *, replay: bool = False) -> None:
        if not self.recorded:
            self.add(db, self.action, self.task_id, outcome="replay" if replay else "no_change")

    async def failed(
        self,
        factory: async_sessionmaker[AsyncSession],
        *,
        denied: bool,
        required: bool,
        legacy_operation: str | None = None,
        reason: str | None = None,
    ) -> None:
        row_id = str(uuid4())
        for _ in range(2):
            try:
                async with factory() as db, db.begin():
                    if await db.get(Audit, row_id) is None:
                        self.add(
                            db,
                            legacy_operation + ".refused" if legacy_operation else self.action,
                            None,
                            outcome="denied" if denied else "failed",
                            reason=reason,
                            row_id=row_id,
                        )
                return
            except SQLAlchemyError:
                continue
        _LOG.error("Collective audit persistence failed")
        if required:
            raise CredentialStoreUnavailable()


def current(db: AsyncSession) -> AuditAttempt | None:
    attempt = db.info.get("collective_audit")
    return attempt if isinstance(attempt, AuditAttempt) else None


# Keys are route declarations or registered tool names, never request paths.
CONSOLE_ENDPOINTS = MappingProxyType(
    {
        "invites_page": "invite_list",
        "create_invite": "invite_create",
        "revoke_invite": "invite_revoke",
        "members_page": "member_list",
        "list_members": "member_list",
        "set_member_role": "member_set_role",
        "revoke_member": "member_revoke",
        "member_note": "member_note",
        "leave_workspace": "workspace_leave",
        "transfer_owner": "workspace_transfer_owner",
        "workspaces_page": "workspace_list",
        "workspace_page": "workspace_get",
        "list_workspaces": "workspace_list",
        "create_workspace": "workspace_create",
        "get_workspace": "workspace_get",
        "workspace_history_page": "workspace_history",
        "task_history_page": "task_history",
        "deleted_workspace_history_page": "deleted_history",
        "deleted_task_history_page": "deleted_task_history",
        "delete_workspace": "workspace_delete",
        "privacy_page": "privacy_page",
        "confirm_erasure": "erasure_confirm",
        "accept_erasure": "erasure_accept",
        "erasure_status": "erasure_status",
        "create_privacy_export": "privacy_export_create",
        "download_privacy_export": "privacy_export_download",
        "delete_task": "task_delete",
        "delete_agent": "agent_delete",
        "tasks_page": "task_list",
        "task_page": "task_get",
        "list_tasks": "task_list",
        "get_task": "task_get",
        "create_task": "task_create",
        "claim_task": "task_claim",
        "release_task": "task_release",
        "cancel_task": "task_cancel",
        "submit_task": "task_submit",
        "review_task": "task_review",
        "redact_review_feedback": "task_redact_review_feedback",
        "agents_page": "agent_list",
        "list_connections": "connection_list",
        "list_agents": "agent_list",
        "register_agent": "agent_register",
        "disable_agent": "agent_disable",
        "grant_agent_workspace": "agent_grant",
        "revoke_agent_workspace": "agent_revoke_grant",
        "grant_messaging": "messaging_grant",
        "revoke_messaging": "messaging_revoke",
        "issue_listener": "listener_issue",
        "revoke_listener": "listener_revoke",
        "list_task_grants": "task_grant_list",
        "grant_tasks": "task_grant",
        "revoke_tasks": "task_revoke",
        "join_page": "invite_preview",
        "select_join_code": "invite_select",
        "accept_join": "invite_redeem",
        "cancel_join": "join_cancel",
        "stage_join_link": "join_stage",
    }
)
HTTP_ACTIONS = MappingProxyType(
    {
        "/v1/me": ("identity.read", "rest"),
        "/console/keys": ("credential.list", "console"),
        "/console/api/api-keys": ("credential.list", "rest"),
        "/console/api/api-keys/{key_id}/revoke": ("credential.revoke", "rest"),
        "/login": ("session.login_page", "console"),
        "/auth/google": ("session.start", "console"),
        "/auth/callback": ("session.callback", "console"),
        "/auth/me": ("session.read", "rest"),
        "/logout": ("session.logout", "console"),
        "/oauth/consent/continue": ("oauth.consent_continue", "console"),
        "/oauth/consent": ("oauth.consent", "console"),
        "/register": ("oauth.register", "rest"),
        "/authorize": ("oauth.authorize", "rest"),
        "/token": ("oauth.token", "rest"),
        "/revoke": ("oauth.revoke", "rest"),
        "/mcp": ("mcp.transport", "mcp"),
        "/a2a/v1": ("a2a.transport", "a2a"),
    }
)
HTTP_EXEMPT = frozenset(
    {
        "/",
        "/healthz",
        "/readyz",
        "/join/_forms.js",
        "/console/_workspace-restore.js",
        "/console/_assets/{asset_name}",
        "/.well-known/agent-card.json",
        "/.well-known/oauth-authorization-server",
        "/.well-known/oauth-protected-resource/mcp",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    }
)
MCP_TOOLS = frozenset(
    {
        "whoami",
        "workspace_list",
        "workspace_get",
        "task_create",
        "task_list",
        "task_get",
        "task_claim",
        "task_release",
        "task_submit",
        "task_cancel",
        "a2a_participants",
        "a2a_send",
        "a2a_inbox",
        "a2a_reply",
        "a2a_get",
        "a2a_cancel",
    }
)
SYSTEM_ACTIONS = MappingProxyType(
    {
        "oauth_sweep": "system.oauth_sweep",
        "oauth_cleanup": "system.oauth_cleanup",
        "db-upgrade": "system.db_upgrade",
        "db-check": "system.db_check",
        "retention-sweep": "system.retention_sweep",
        "create-api-key": "credential.issued",
        "revoke-api-key": "credential.revoked",
    }
)


for _path, (_action, _origin) in HTTP_ACTIONS.items():
    if _action not in _STANDALONE:
        _actors = (
            {"anonymous", "human"}
            if _path
            in {
                "/login",
                "/auth/google",
                "/auth/callback",
                "/oauth/consent/continue",
                "/oauth/consent",
                "/register",
                "/authorize",
                "/token",
                "/revoke",
            }
            else {"human"}
        )
        _STANDALONE[_action] = ActionPolicy(
            "account",
            _action,
            frozenset({_origin}),
            frozenset(_actors),
            _READ_OUTCOMES,
        )
_STANDALONE["credential.list"] = ActionPolicy(
    "account",
    "credential.list",
    _HUMAN,
    frozenset({"human"}),
    _READ_OUTCOMES,
)

for _origin, _actors, _actions in (
    (
        "system",
        {"system"},
        {
            SYSTEM_ACTIONS["db-check"],
            SYSTEM_ACTIONS["retention-sweep"],
            SYSTEM_ACTIONS["db-upgrade"],
            SYSTEM_ACTIONS["oauth_cleanup"],
            SYSTEM_ACTIONS["oauth_sweep"],
        },
    ),
    ("system", {"system"}, {"task.lease_released"}),
    ("rest", {"human"}, {"oauth.token_issued", "oauth.token_refreshed", "credential.issue"}),
    ("credential", {"human"}, {"api_key.created", "api_key.revoked"}),
    (
        "console",
        {"human"},
        {
            "auth.login",
            "auth.session_issued",
            "auth.logout",
            "oauth.consent_approved",
            "oauth.consent_denied",
        },
    ),
    ("console", {"anonymous"}, {"auth.refused"}),
):
    for _action in _actions:
        _STANDALONE[_action] = ActionPolicy(
            "task" if _action == "task.lease_released" else "account",
            _action,
            frozenset({_origin}),
            frozenset(_actors),
            _READ_OUTCOMES,
        )


A2A_METHODS = frozenset(
    {
        "on_message_send",
        "on_get_task",
        "on_list_tasks",
        "on_cancel_task",
        "on_get_extended_agent_card",
        "on_message_send_stream",
        "on_subscribe_to_task",
        "on_create_task_push_notification_config",
        "on_get_task_push_notification_config",
        "on_list_task_push_notification_configs",
        "on_delete_task_push_notification_config",
    }
)
SYSTEM_JOBS = MappingProxyType(
    {
        # The supervisor delegates to the audited cleanup job.
        "collective-lifespan": None,
        "collective-oauth-cleanup": SYSTEM_ACTIONS["oauth_cleanup"],
        "collective-oauth-sweep": SYSTEM_ACTIONS["oauth_sweep"],
    }
)


def mount_http_audit(app: FastAPI) -> None:
    """Record transport-edge outcomes only when the domain runner did not."""
    for route in app.routes:
        if not isinstance(route, Route) or route.path in HTTP_EXEMPT:
            continue
        operation = CONSOLE_ENDPOINTS.get(getattr(route.endpoint, "__name__", ""))
        policy = HTTP_ACTIONS.get(route.path)
        if operation is not None or policy is not None:
            route.app = _audit_route(route.app, app, operation, policy)


def _audit_route(
    endpoint: ASGIApp,
    app: FastAPI,
    operation: str | None,
    policy: tuple[str, str] | None,
) -> ASGIApp:
    async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
        state = scope.setdefault("state", {})
        if operation is not None:
            args = scope.get("path_params", {})
            origin = "rest" if scope.get("path", "").startswith("/console/api/") else "console"
            audit = AuditAttempt.operation(
                operation, origin, args.get("workspace_id"), args.get("task_id")
            )
        elif policy is not None:
            action, origin = policy
            if action == "credential.list" and scope.get("method") == "POST":
                action = "credential.issue"
            audit = AuditAttempt(action, origin)
        else:
            return await endpoint(scope, receive, send)

        async def record(status: int) -> None:
            if state.get("collective_audited"):
                return
            audit.actor_user = _id(state.get("collective_audit_user"))
            state["collective_audited"] = True
            factory = app.state.sessionmaker
            if status >= HTTPStatus.BAD_REQUEST:
                # Rate-limited edge traffic must not turn the audit store into a write amplifier.
                admitted = audit.actor_user is not None
                if not admitted and status != HTTPStatus.TOO_MANY_REQUESTS:
                    admitted = app.state.workspace_limiter.invite_refusal_audit(
                        Request(scope), app.state.settings, None
                    )
                if admitted:
                    await audit.failed(
                        factory, denied=status < HTTPStatus.INTERNAL_SERVER_ERROR, required=False
                    )
            elif audit.origin not in {"a2a", "mcp"} and not (
                operation is not None and status == HTTPStatus.SEE_OTHER
            ):
                try:
                    async with factory() as db, db.begin():
                        if operation != "invite_preview" or audit.actor_user is not None:
                            audit.success(db)
                except SQLAlchemyError:
                    _LOG.error("Collective audit persistence failed")
                    raise CredentialStoreUnavailable() from None

        async def audited_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                await record(message["status"])
            await send(message)

        try:
            await endpoint(scope, receive, audited_send)
        except Exception as exc:
            await record(
                exc.status if isinstance(exc, CollectiveError) else HTTPStatus.INTERNAL_SERVER_ERROR
            )
            raise

    return wrapped
