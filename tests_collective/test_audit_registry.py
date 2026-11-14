"""Mounted surface and dispatcher inventory for audit policies."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from starlette.routing import Route

from agents_collective.api.operations import OPERATIONS
from agents_collective.app import create_app
from agents_collective.config import CollectiveSettings
from agents_collective.services.audit_service import (
    A2A_ACTIONS,
    A2A_METHODS,
    CONSOLE_ENDPOINTS,
    HTTP_ACTIONS,
    HTTP_EXEMPT,
    MCP_TOOLS,
    SYSTEM_ACTIONS,
    SYSTEM_JOBS,
)
from agents_collective.services.audit_service import OPERATIONS as AUDIT_OPERATIONS
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401


async def test_mounted_routes_and_tools_have_audit_policy() -> None:
    # Construction alone has no database I/O. The app lifecycle is never started here.
    app = create_app(CollectiveSettings(_env_file=None, a2a_enabled=True))
    try:
        uncovered = [
            (route.path, getattr(route.endpoint, "__name__", ""))
            for route in app.routes
            if isinstance(route, Route)
            and route.path not in HTTP_EXEMPT | HTTP_ACTIONS.keys()
            and getattr(route.endpoint, "__name__", "") not in CONSOLE_ENDPOINTS
        ]
        assert uncovered == []
        assert OPERATIONS.keys() == AUDIT_OPERATIONS.keys()
        policy = AUDIT_OPERATIONS["workspace_list"]
        assert policy.action == "workspace.list" and policy.scope == "account"
        assert policy.transports == {"console", "rest", "mcp"}
        assert policy.outcomes == {"success", "denied", "failed"}
        assert set(CONSOLE_ENDPOINTS.values()) <= AUDIT_OPERATIONS.keys()
        assert {tool.name for tool in await app.state.mcp_server.list_tools()} == MCP_TOOLS
    finally:
        await app.state.engine.dispose()
        await app.state.supabase_auth.close()


def test_a2a_dispatch_and_admin_commands_have_audit_policy() -> None:
    root = Path("src/agents_collective")
    a2a = ast.parse((root / "a2a/handler.py").read_text())
    dispatched = {
        node.args[0].value
        for node in ast.walk(a2a)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_run"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    }
    from agents_collective.a2a import _DELIVERY_METHODS

    extensions = {operation for operation, _ in _DELIVERY_METHODS.values()}
    assert extensions - {"replay_delivery", "fetch_delivery"} <= A2A_ACTIONS.keys()
    assert dispatched == A2A_ACTIONS.keys() - extensions - {"participants", "unsupported"}
    assert {
        node.name
        for node in ast.walk(a2a)
        if isinstance(node, ast.AsyncFunctionDef) and node.name.startswith("on_")
    } == A2A_METHODS
    admin = ast.parse((root / "admin.py").read_text())
    commands = {
        node.args[0].value
        for node in ast.walk(admin)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_parser"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    }
    # Operator checkpoint commands must not grow the queue they drain.
    assert commands - {"checkpoint-run", "checkpoint-status", "checkpoint-verify"} == (
        SYSTEM_ACTIONS.keys() - {"oauth_cleanup", "oauth_sweep"}
    )


def test_background_job_declarations_have_audit_policy() -> None:
    root = Path("src/agents_collective")
    jobs = set()
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "asyncio"
                and node.func.attr == "create_task"
            ):
                continue
            name = next((kw.value for kw in node.keywords if kw.arg == "name"), None)
            assert isinstance(name, ast.Constant) and isinstance(name.value, str), path
            if path == root / "a2a/__init__.py" and name.value in {
                "a2a_delivery_request",
                "a2a_delivery_disconnect",
            }:
                # These tasks are joined within a single audited HTTP request.
                continue
            jobs.add(name.value)
    assert jobs == SYSTEM_JOBS.keys()


@pytest.mark.parametrize(
    ("operation", "transport", "actor", "outcome", "label", "target"),
    [
        (
            "task_redact_review_feedback",
            "rest",
            "human",
            "success",
            "task.review_feedback_redacted",
            None,
        ),
        (
            "task_redact_review_feedback",
            "console",
            "agent",
            "success",
            "task.review_feedback_redacted",
            None,
        ),
        ("task_create", "a2a", "human", "success", "task.create", None),
        ("task_create", "mcp", "human", "success", "task.create", None),
        ("task_get", "console", "human", "replay", "task.get", None),
        ("task_get", "console", "human", "success", "unregistered", None),
        ("task_get", "console", "human", "success", "task.get", "credential-shaped"),
    ],
)
def test_policy_rejects_invalid_record(
    operation: str,
    transport: str,
    actor: str,
    outcome: str,
    label: str,
    target: str | None,
) -> None:
    from unittest.mock import Mock
    from uuid import uuid4

    from agents_collective.errors import CredentialStoreUnavailable
    from agents_collective.services.audit_service import AuditAttempt

    db = Mock()
    with pytest.raises(CredentialStoreUnavailable):
        audit = AuditAttempt.operation(operation, transport, str(uuid4()), None)
        if actor in {"human", "agent"}:
            audit.actor_user = str(uuid4())
        if actor == "agent":
            audit.actor_agent = str(uuid4())
        audit.add(db, label, target, outcome=outcome)
    db.add.assert_not_called()


async def test_console_rest_mcp_and_system_observed_actions(agent_world: Any) -> None:  # noqa: F811
    from sqlalchemy import select

    from agents_collective.models import Audit
    from tests_collective.test_task_mcp import call, grant
    from tests_collective.test_tasks import create, path

    w = agent_world
    task = await create(w)
    tid = task["task_id"]
    assert (await w.b.get(f"/console/workspaces/{w.wid}/tasks/{tid}")).is_success
    assert (await w.b.get(path(w, tid))).is_success
    assert (await grant(w, ["task:read"])).is_success
    assert not (await call(w, "task_get", task_id=tid)).json()["result"].get("isError")
    await w.h.app.state.oauth_store.sweep()
    async with w.h.factory() as db:
        rows = list(await db.scalars(select(Audit).where(Audit.action == "task.get")))
        assert {row.origin for row in rows} == {"console", "rest", "mcp"}
        assert all(
            row.actor_user == w.actor.user_id
            and row.actor_agent == (w.aid if row.origin == "mcp" else None)
            and row.workspace_id == w.wid
            and row.task_id == tid
            and row.outcome == "success"
            and row.detail is None
            for row in rows
        )
        sweep = await db.scalar(select(Audit).where(Audit.action == "system.oauth_sweep"))
        assert sweep is not None and sweep.actor_user is None and sweep.origin == "system"
