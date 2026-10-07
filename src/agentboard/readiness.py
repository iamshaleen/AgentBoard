"""`GET /healthz` payload (T-130): is the service actually able to serve?

The endpoint stays unauthenticated, cheap and free of secrets: one `SELECT 1` (bounded by
`DB_PROBE_TIMEOUT_SECONDS`), the outcome of the startup schema check, and the background-loop
snapshot from `agentboard.health`. Only fixed words and counts are reported; never an
exception message, a URL or a table name.

| `status`      | HTTP | meaning                                                                  |
|---------------|------|--------------------------------------------------------------------------|
| `ok`          | 200  | database reachable, schema matches (or was not checked), loops healthy   |
| `degraded`    | 503  | database reachable but the schema drifted (`SCHEMA_CHECK=warn`) or a     |
|               |      | background loop is in a failing streak                                   |
| `unavailable` | 503  | the database cannot be reached                                           |
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Final, Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.health import get_loop_status
from agentboard.mail.dispatch import mail_budgets_low
from agentboard.schema_check import SchemaStatus
from agentboard.security.rate_limit import flood_actions

__all__ = ["DB_PROBE_TIMEOUT_SECONDS", "LOOP_FAILING_THRESHOLD", "HealthResponse", "build_health"]

logger = logging.getLogger("agentboard.readiness")

#: A `SELECT 1` slower than this counts as "unavailable" (SQLite waits for the write lock).
DB_PROBE_TIMEOUT_SECONDS: Final = 3.0
#: A loop is reported as failing once this many consecutive passes failed (one transient
#: failure, e.g. a momentarily locked database, must not flip the endpoint to 503).
LOOP_FAILING_THRESHOLD: Final = 3


class HealthResponse(BaseModel):
    """Body of `GET /healthz`."""

    model_config = ConfigDict(populate_by_name=True)

    status: Literal["ok", "degraded", "unavailable"]
    db: Literal["ok", "unavailable"]
    #: `ok` | `drift` | `unchecked` (startup check disabled or not run)
    schema_state: Literal["ok", "drift", "unchecked"] = Field(alias="schema")
    #: per background loop: state, consecutive failures, last error CLASS and timestamps
    loops: dict[str, dict[str, Any]]
    #: open-route actions whose global cap is empty (flood mode, §18.11.12); normally empty
    rate_limit_flood: list[str] = Field(default_factory=list)
    #: hourly mail budgets with at most 20 % left; normally empty
    mail_budget_low: list[str] = Field(default_factory=list)


async def _database_reachable(session: AsyncSession) -> bool:
    try:
        await asyncio.wait_for(session.execute(sa.text("SELECT 1")), DB_PROBE_TIMEOUT_SECONDS)
    except Exception as exc:
        logger.warning("healthz.db_unavailable", extra={"error_class": type(exc).__name__})
        return False
    return True


def _failing_loops(loops: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(
        name
        for name, info in loops.items()
        if info.get("state") == "failing"
        and int(info.get("consecutive_failures", 0)) >= LOOP_FAILING_THRESHOLD
    )


async def build_health(session: AsyncSession, schema: SchemaStatus | None) -> HealthResponse:
    """Probe the database and assemble the report (HTTP 200 only when `status == "ok"`)."""
    reachable = await _database_reachable(session)
    loops = get_loop_status()
    schema_state = schema.state if schema is not None else "unchecked"
    status: Literal["ok", "degraded", "unavailable"]
    if not reachable:
        status = "unavailable"
    elif schema_state == "drift" or _failing_loops(loops):
        status = "degraded"
    else:
        status = "ok"
    return HealthResponse(
        status=status,
        db="ok" if reachable else "unavailable",
        schema=schema_state,  # type: ignore[call-arg]
        loops=loops,
        rate_limit_flood=flood_actions(),
        mail_budget_low=mail_budgets_low(),
    )
