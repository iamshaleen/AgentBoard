"""One SDK handler and ordered authorization transaction for both adapters."""

from __future__ import annotations

import asyncio
from time import monotonic
from typing import Any

from a2a.server.context import ServerCallContext
from a2a.server.request_handlers import RequestHandler
from a2a.utils.errors import A2AError, InvalidParamsError, UnsupportedOperationError
from sqlalchemy import select

from agents_collective.auth.api_keys import safe_credential_call, verify_api_key_in_transaction
from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.auth.principal import principal_from_access_token
from agents_collective.errors import (
    CollectiveError,
    CredentialStoreUnavailable,
    RateLimited,
    Unauthorized,
)
from agents_collective.models import A2AListener, Agent, ApiKey, MessagingGrant, User, Workspace
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.rate_limit import Limiter
from agents_collective.security.tokens import extract_prefix
from agents_collective.services import (
    delivery_service,
    listener_service,
    member_service,
    messaging_service,
)
from agents_collective.services.audit_service import A2A_ACTIONS, AuditAttempt, mark_mcp_dispatch
from agents_collective.services.authz import AgentActor

_MAX_BEARER = 256


class CollectiveRequestHandler(RequestHandler):
    def __init__(self, store: OAuthTokenStore, limiter: Limiter) -> None:
        self.store, self.limiter = store, limiter

    async def _run(  # noqa: PLR0915
        self,
        operation: str,
        params: Any,
        context: ServerCallContext,
        collector: messaging_service.PeerCollector | None = None,
    ) -> Any:
        if "mcp_token" in context.state:
            mark_mcp_dispatch()
        elif "audit_dispatch" in context.state:
            context.state["audit_dispatch"][0] = True
        # Delivery reads share the frozen list/get audit vocabulary.
        audit_operation = {
            "replay_delivery": "list",
            "fetch_delivery": "get",
            "fetch_delivery_reference": "get",
        }.get(operation, operation)
        audit = AuditAttempt(
            A2A_ACTIONS[audit_operation], "mcp" if "mcp_token" in context.state else "a2a"
        )

        replaying = operation == "replay_delivery"
        cursor = params.cursor if replaying else None
        deadline = monotonic() + params.wait_seconds if replaying else 0.0
        charged = False

        async def work() -> Any:  # noqa: PLR0912, PLR0915
            nonlocal cursor, charged
            if collector is not None:
                collector.clear()
            async with self.store.factory() as db:
                await db.begin()
                audit.recorded = False
                db.info["collective_audit"] = audit
                try:
                    binding: MessagingGrant | A2AListener | None = None
                    verified = None
                    token = context.state.get("mcp_token")
                    key = context.state.get("api_key")
                    listener_key = isinstance(key, str) and key.startswith("acl_")
                    if listener_key and token is not None:
                        raise Unauthorized()
                    lease_operation = operation in listener_service.LEASE_OPERATIONS
                    if operation == "fetch_delivery_reference" and (
                        token is None or key is not None
                    ):
                        raise Unauthorized()
                    if lease_operation and not listener_key:
                        raise Unauthorized()
                    if listener_key and operation not in (
                        listener_service.LEASE_OPERATIONS | {"replay_delivery", "fetch_delivery"}
                    ):
                        raise Unauthorized()
                    if token is not None:
                        claims = token.claims or {}
                        if operation == "fetch_delivery_reference" and not claims.get("family_id"):
                            raise Unauthorized()
                        locator = await db.scalar(
                            select(Agent).where(
                                Agent.user_id == token.subject,
                                Agent.oauth_family_id == claims.get("family_id"),
                            )
                        )
                        credential_owner = token.subject
                    elif listener_key and isinstance(key, str):
                        listener_prefix = listener_service.prefix(key)
                        binding = (
                            await db.scalar(
                                select(A2AListener).where(A2AListener.key_prefix == listener_prefix)
                            )
                            if listener_prefix
                            else None
                        )
                        locator = await db.get(Agent, binding.agent_id) if binding else None
                        credential_owner = locator.user_id if locator else None
                    elif isinstance(key, str):
                        prefix = (
                            extract_prefix(key, scheme="ac") if len(key) <= _MAX_BEARER else None
                        )
                        key_row = (
                            await db.scalar(select(ApiKey).where(ApiKey.key_prefix == prefix))
                            if prefix
                            else None
                        )
                        binding = (
                            await db.scalar(
                                select(MessagingGrant).where(
                                    MessagingGrant.api_key_id == key_row.id
                                )
                            )
                            if key_row
                            else None
                        )
                        locator = await db.get(Agent, binding.agent_id) if binding else None
                        credential_owner = key_row.user_id if key_row else None
                    else:
                        raise Unauthorized()
                    if locator is None or credential_owner != locator.user_id:
                        raise Unauthorized()
                    if token is None and (binding is None or not isinstance(key, str)):
                        raise Unauthorized()
                    actor_id, owner_id = locator.id, locator.user_id
                    target_id = actor_id
                    workspace_scoped_get = (
                        operation == "get"
                        and token is not None
                        and key is None
                        and "/" not in params.tenant
                    )
                    if "/" in params.tenant:
                        workspace_id, target_id = messaging_service.tenant_parts(params.tenant)
                    elif workspace_scoped_get or operation in {
                        "participants",
                        "fetch_delivery_reference",
                    }:
                        workspace_id = member_service.canonical_id(params.tenant)
                    elif operation == "card" and not params.tenant and token is None:
                        if binding is None:
                            raise Unauthorized()
                        workspace_id = binding.workspace_id
                    else:
                        raise InvalidParamsError()
                    if token is None and (binding is None or binding.workspace_id != workspace_id):
                        raise Unauthorized()
                    # Locator snapshot only: acquire every owner in sorted order before W/Agents.
                    locators = (
                        await db.execute(
                            select(Agent.id, Agent.user_id)
                            .join(MessagingGrant, MessagingGrant.agent_id == Agent.id)
                            .where(MessagingGrant.workspace_id == workspace_id)
                            .order_by(Agent.id)
                        )
                    ).all()
                    owners = sorted({owner_id, *(row.user_id for row in locators)})
                    for uid in owners:
                        await db.scalar(
                            select(User)
                            .where(User.id == uid)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    if token is not None:
                        actor = await principal_from_access_token(db, self.store, token)
                    elif listener_key:
                        actor = AgentActor(owner_id, actor_id, locator.oauth_family_id or "")
                    else:
                        if not isinstance(key, str):
                            raise Unauthorized()
                        verified = await verify_api_key_in_transaction(db, self.store.settings, key)
                        if verified.user_id != owner_id:
                            raise Unauthorized()
                        actor = AgentActor(owner_id, actor_id, locator.oauth_family_id or "")
                    if not listener_key:
                        audit.actor_user, audit.actor_agent = actor.user_id, actor.agent_id
                        audit.workspace_id = workspace_id
                    await db.scalar(
                        select(Workspace)
                        .where(Workspace.id == workspace_id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                    fresh = (
                        await db.execute(
                            select(Agent.id, Agent.user_id)
                            .join(MessagingGrant, MessagingGrant.agent_id == Agent.id)
                            .where(MessagingGrant.workspace_id == workspace_id)
                            .order_by(Agent.id)
                        )
                    ).all()
                    if fresh != locators:
                        raise Unauthorized()
                    for aid in sorted({actor_id, *(row.id for row in fresh)}):
                        await db.scalar(
                            select(Agent)
                            .where(Agent.id == aid)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                        await db.get(
                            MessagingGrant,
                            (aid, workspace_id),
                            populate_existing=True,
                            with_for_update=True,
                        )
                    own, consent = await messaging_service.require_participant(
                        db, self.store, workspace_id, actor_id, listener_transport=listener_key
                    )
                    if (own.user_id, own.oauth_family_id) != (actor.user_id, actor.family_id):
                        raise Unauthorized()
                    if verified is not None and consent.api_key_id != verified.credential_id:
                        raise Unauthorized()
                    listener = None
                    if listener_key:
                        if not isinstance(key, str) or target_id != actor_id:
                            raise Unauthorized()
                        listener = await listener_service.authenticate(db, self.store, consent, key)
                        audit.actor_user, audit.actor_agent = actor.user_id, actor.agent_id
                        audit.workspace_id = workspace_id
                        if not lease_operation:
                            listener_service.require_fence(listener, params.fence)
                    if not charged:
                        self.limiter.check_messaging(
                            owner_id,
                            actor_id,
                            workspace_id,
                            write=lease_operation or operation in {"send", "cancel"},
                        )
                        charged = True
                    result: Any
                    if lease_operation:
                        if listener is None:
                            raise Unauthorized()
                        result = listener_service.lease(
                            listener,
                            operation,
                            fence=getattr(params, "fence", None),
                            takeover=getattr(params, "takeover", False),
                        )
                    elif operation in {
                        "replay_delivery",
                        "fetch_delivery",
                        "fetch_delivery_reference",
                    }:
                        if (
                            (token is not None and operation != "fetch_delivery_reference")
                            or target_id != actor_id
                            or actor.agent_id != actor_id
                        ):
                            raise Unauthorized()
                        delivery_scope = delivery_service.DeliveryScope(
                            workspace_id, actor_id, consent.generation_id
                        )
                        if replaying:
                            page = await delivery_service.read_page(
                                db, self.store, delivery_scope, cursor, params.limit
                            )
                            cursor = page.cursor
                            if not (
                                page.progressed or page.reset_required or monotonic() >= deadline
                            ):
                                await db.rollback()
                                return None
                            result = page.result()
                        else:
                            sequence = (
                                delivery_scope.reference_sequence(self.store, params.reference)
                                if operation == "fetch_delivery_reference"
                                else int(params.sequence)
                            )
                            result = await delivery_service.fetch_delivery(
                                db,
                                self.store,
                                delivery_scope,
                                actor,
                                sequence,
                                listener_transport=listener_key,
                            )
                            if listener_key and result["available"]:
                                result["reference"] = delivery_scope.reference(self.store, sequence)
                    elif operation in {"participants", "card"}:
                        result = await messaging_service.list_participants(
                            db, self.store, actor, workspace_id
                        )
                        if operation == "card":
                            from agents_collective.a2a.card import extended_card

                            result = extended_card(self.store.settings, result)
                    elif operation == "get":
                        result = await messaging_service.get(
                            db,
                            self.store,
                            actor,
                            params,
                            collector,
                            workspace_lookup=workspace_id if workspace_scoped_get else None,
                        )
                    elif operation == "list":
                        result = await messaging_service.pull(
                            db, self.store, actor, params, collector
                        )
                    else:
                        result = await {
                            "send": messaging_service.send,
                            "cancel": messaging_service.cancel,
                        }[operation](db, self.store, actor, params)
                    if operation in {"send", "cancel"}:
                        audit.unchanged(db, replay=True)
                    else:
                        audit.success(db)
                    if db.in_transaction():
                        await db.commit()
                    return result
                except BaseException:
                    if db.in_transaction():
                        await db.rollback()
                    raise

        try:
            try:
                result = await safe_credential_call(work)
                while replaying and result is None:
                    await asyncio.sleep(max(0, min(1, deadline - monotonic())))
                    result = await safe_credential_call(work)
                return result
            except RateLimitExceeded as exc:
                raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
        except Exception as exc:
            await audit.failed(
                self.store.factory,
                denied=isinstance(exc, CollectiveError | A2AError)
                and not isinstance(exc, CredentialStoreUnavailable),
                required=False,
            )
            if isinstance(exc, CollectiveError) and "errors" in context.state:
                context.state["errors"].append(exc)
            raise

    async def on_message_send(self, params: Any, context: ServerCallContext) -> Any:
        return await self._run("send", params, context)

    async def on_get_task(self, params: Any, context: ServerCallContext) -> Any:
        return await self._run("get", params, context)

    async def on_list_tasks(self, params: Any, context: ServerCallContext) -> Any:
        return await self._run("list", params, context)

    async def on_cancel_task(self, params: Any, context: ServerCallContext) -> Any:
        return await self._run("cancel", params, context)

    async def on_get_extended_agent_card(self, params: Any, context: ServerCallContext) -> Any:
        return await self._run("card", params, context)

    async def _unsupported(self, params: Any, context: ServerCallContext) -> Any:
        audit = AuditAttempt(A2A_ACTIONS["unsupported"], "a2a")
        await audit.failed(self.store.factory, denied=True, required=False)
        from a2a.types import GetExtendedAgentCardRequest

        await self._run(
            "card", GetExtendedAgentCardRequest(tenant=getattr(params, "tenant", "")), context
        )
        raise UnsupportedOperationError()

    async def on_message_send_stream(self, params: Any, context: ServerCallContext) -> Any:
        await AuditAttempt(A2A_ACTIONS["unsupported"], "a2a").failed(
            self.store.factory, denied=True, required=False
        )
        raise UnsupportedOperationError()
        yield

    async def on_subscribe_to_task(self, params: Any, context: ServerCallContext) -> Any:
        await AuditAttempt(A2A_ACTIONS["unsupported"], "a2a").failed(
            self.store.factory, denied=True, required=False
        )
        raise UnsupportedOperationError()
        yield

    async def on_create_task_push_notification_config(
        self, params: Any, context: ServerCallContext
    ) -> Any:
        return await self._unsupported(params, context)

    async def on_get_task_push_notification_config(
        self, params: Any, context: ServerCallContext
    ) -> Any:
        return await self._unsupported(params, context)

    async def on_list_task_push_notification_configs(
        self, params: Any, context: ServerCallContext
    ) -> Any:
        return await self._unsupported(params, context)

    async def on_delete_task_push_notification_config(
        self, params: Any, context: ServerCallContext
    ) -> Any:
        return await self._unsupported(params, context)
