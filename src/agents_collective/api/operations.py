"""Single fresh-cookie authority runner and operation metadata for workspace adapters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from agents_collective.api.schemas import WorkspaceCreate
from agents_collective.auth.api_keys import require_admitted_owner
from agents_collective.auth.sessions import verify_console_session_in_transaction
from agents_collective.errors import (
    CollectiveError,
    CredentialStoreUnavailable,
    RateLimited,
    ValidationFailed,
)
from agents_collective.security.buckets import RateLimitExceeded
from agents_collective.security.csrf import require_csrf
from agents_collective.security.workspace_inputs import WorkspaceSecurityInputs
from agents_collective.services import workspace_service
from agents_collective.services.authz import HumanActor

_MAX_PAGE_SIZE = 50
_MAX_LIMIT_DIGITS = 2
_MAX_CURSOR_LENGTH = 512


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
    allowed = {"limit", "cursor"} if operation_name == "workspace_list" else set()
    if set(values) - allowed:
        bad_query()
    if operation_name != "workspace_list":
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


async def run_console_operation(  # noqa: PLR0915 (explicit security order is contractual)
    request: Request,
    name: str,
    security: WorkspaceSecurityInputs,
    *,
    raw_body: bytes | None = None,
    path_id: str | None = None,
) -> tuple[dict[str, Any], str]:
    spec = operation(name)
    settings = request.app.state.settings
    sessionmaker = request.app.state.sessionmaker
    if name == "workspace_create" and raw_body is None:
        raise ValidationFailed()
    body_envelope = None
    # Route has already bounded the body without decoding or touching the database.
    try:
        async with sessionmaker() as db:
            await db.begin()
            try:
                principal, _session = await verify_console_session_in_transaction(
                    db, settings, security.credential
                )
                await require_admitted_owner(db, settings, principal.user_id)
                limiter = request.app.state.workspace_limiter
                try:
                    limiter.check_workspace_read(principal.user_id)
                except RateLimitExceeded as exc:
                    raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
                if spec.mutation:
                    from agents_collective.api.console_workspaces import _parse_create_input

                    body_envelope, _form = _parse_create_input(
                        raw_body or b"", security.media_type, security.media_valid
                    )
                    csrf = body_envelope.get("csrf_token")
                    require_csrf(
                        csrf if isinstance(csrf, str) else None,
                        principal.csrf_hash,
                        principal.credential,
                        security.origin,
                        settings,
                    )
                    _query(request, name)
                    if set(body_envelope) - {"name", "brief", "csrf_token"}:
                        raise ValidationFailed()
                    domain = {
                        key: value for key, value in body_envelope.items() if key != "csrf_token"
                    }
                    try:
                        WorkspaceCreate.model_validate(domain)
                    except ValidationError:
                        raise ValidationFailed() from None
                    try:
                        limiter.check_workspace_create(principal.user_id)
                    except RateLimitExceeded as exc:
                        raise RateLimited(retry_after_seconds=exc.retry_after_seconds) from None
                    actor = HumanActor(principal.user_id)
                    data = await workspace_service.create(
                        db, actor, settings, domain["name"], domain.get("brief", "")
                    )
                elif name == "workspace_list":
                    args = _query(request, name)
                    actor = HumanActor(principal.user_id)
                    data = await workspace_service.list_for_user(
                        db, actor, settings, limit=int(args["limit"]), cursor=args.get("cursor")
                    )
                    await db.commit()
                elif name == "workspace_get":
                    args = _query(request, name)
                    data = await workspace_service.get(
                        db, HumanActor(principal.user_id), path_id or ""
                    )
                    await db.commit()
                else:
                    raise RuntimeError("unregistered operation")
                csrf_token = principal.csrf_token
                return data, csrf_token
            except Exception:
                if db.in_transaction():
                    await db.rollback()
                raise
    except SQLAlchemyError:
        raise CredentialStoreUnavailable() from None
