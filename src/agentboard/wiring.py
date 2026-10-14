"""Composition root (ARCHITECTURE §2; DESIGN_ADDENDUM §8 CR-8): the only module that references
every feature package.

`app.py:create_app()` calls the two functions defined here:

* `configure_app(app)` — includes each feature router and mounts `/mcp`;
* `lifespan(app)` — starts/stops the MCP session manager, the rotation ticker, the webhook
  delivery worker and the maintenance job for the life of the app.

Every feature is imported **statically**: a module that fails to import crashes startup instead
of silently dropping routes (there is no guarded/lazy loading any more).

| Feature            | Import                                       |
|--------------------|----------------------------------------------|
| account REST       | `agentboard.api.account.router`              |
| agents REST        | `agentboard.api.agents.router`               |
| queues REST        | `agentboard.api.queues.router`               |
| status REST        | `agentboard.api.status.router`               |
| webhooks REST      | `agentboard.api.webhooks.router`             |
| HTML pages         | `agentboard.web.router`                      |
| human console      | `agentboard.ui.router` (`/`, `/static/**`)   |
| MCP at `/mcp`      | `agentboard.mcp_server.mount`                |
| rotation tick      | `agentboard.rotation.tick.start`             |
| webhook delivery   | `agentboard.api.webhook_bridge.start_delivery_worker` |
| maintenance        | `agentboard.api.webhook_bridge.start_maintenance`     |

Single-process v1 (S2): the tick, the delivery worker and maintenance are in-process asyncio
tasks, so run exactly one uvicorn worker.
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import APIRouter, FastAPI
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api import account as account_api
from agentboard.api import agents as agents_api
from agentboard.api import queues as queues_api
from agentboard.api import status as status_api
from agentboard.api import webhooks as webhooks_api
from agentboard.api.webhook_bridge import start_delivery_worker, start_maintenance
from agentboard.config import Settings, get_settings
from agentboard.db import get_engine, get_sessionmaker, init_models
from agentboard.mail import MailDispatcher, get_mailer
from agentboard.mcp_server import mount as mount_mcp
from agentboard.queue_params import recompute_all_queue_params
from agentboard.rotation import tick
from agentboard.rotation.recovery import recover_after_downtime
from agentboard.schema_check import (
    Drift,
    SchemaDriftError,
    SchemaStatus,
    find_drift,
    format_drift_message,
)
from agentboard.services import watch_service
from agentboard.ui import router as ui_router
from agentboard.web import router as web_router

logger = logging.getLogger("agentboard.wiring")

#: Feature routers in registration order (console `/`, board `/api`: no overlap).
ROUTERS: tuple[APIRouter, ...] = (
    account_api.router,
    agents_api.router,
    queues_api.router,
    status_api.router,
    webhooks_api.router,
    web_router,
    ui_router,
)


def configure_app(app: FastAPI) -> None:
    """Include every feature router, mount the MCP endpoint and build the mail dispatcher
    (`app.state.mail`, §18.10.6 B-3: it must exist without a lifespan; the lifespan only starts
    and stops its worker)."""
    if getattr(app.state, "mail", None) is None:
        settings = get_settings()
        app.state.mail = MailDispatcher(get_mailer(settings), settings)
    for router in ROUTERS:
        app.include_router(router)
    count = len(ROUTERS)
    if get_settings().email_features_enabled:  # T-192: off means these routes do not exist
        app.include_router(account_api.email_router)
        count += 1
    logger.info("wiring.routers_registered count=%d", count)
    mount_mcp(app)
    logger.info("wiring.mcp_mounted path=/mcp")


async def _resolve_sessionmaker(
    app: FastAPI, stack: AsyncExitStack
) -> async_sessionmaker[AsyncSession]:
    """The session factory the background tasks use.

    `app.state.sessionmaker` (if set — tests / embedders) wins. Otherwise the process-wide
    factory is used, after `create_all` so a fresh SQLite database works out of the box
    (v1: the schema is `create_all`; there are no migrations).
    """
    override: async_sessionmaker[AsyncSession] | None = getattr(app.state, "sessionmaker", None)
    if override is not None:
        return override

    importlib.import_module("agentboard.models")  # register every table on Base.metadata
    await init_models()
    stack.push_async_callback(get_engine().dispose)
    return get_sessionmaker()


async def _inspect_schema(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> tuple[str, list[Drift]]:
    """`(database URL without password, drift list)` for the database behind `sessionmaker`."""
    async with sessionmaker() as session:
        connection = await session.connection()
        url = connection.engine.url.render_as_string(hide_password=True)
        return url, await find_drift(connection)


async def _verify_schema(
    app: FastAPI,
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """T-130: compare the live schema with the models before anything else touches the DB.

    `SCHEMA_CHECK=strict` (default) raises `SchemaDriftError` (startup is refused, with every
    difference and the remedy in the message); `warn` logs the same report at ERROR once and
    starts (`/healthz` then answers 503); `off` skips the check. The outcome is kept on
    `app.state.schema_status` for `/healthz`."""
    status = SchemaStatus(mode=settings.schema_check)
    app.state.schema_status = status
    if settings.schema_check == "off":
        logger.warning("schema.check_skipped", extra={"detail": "SCHEMA_CHECK=off"})
        return
    database, drift = await _inspect_schema(sessionmaker)
    status.checked = True
    status.drift = drift
    if not drift:
        logger.info("schema.check_ok", extra={"database": database})
        return
    strict = settings.schema_check == "strict"
    message = format_drift_message(database, drift, refusing=strict)
    if strict:
        # The exception carries the full multi-line report (uvicorn prints it at the end of the
        # startup traceback); the structured log line stays short and machine-readable.
        logger.critical(
            "schema.drift_detected",
            extra={"database": database, "differences": len(drift), "mode": "strict"},
        )
        raise SchemaDriftError(message, drift)
    logger.critical(
        "schema.drift_detected\n%s",
        message,
        extra={"database": database, "differences": len(drift)},
    )


async def _report_startup_failure(
    app: FastAPI,
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    event: str,
    exc: Exception,
) -> None:
    """Log a best-effort startup step's failure (full traceback, as before); when it is a
    database error and the schema check did not already report drift (`SCHEMA_CHECK=off`), run
    the check now and log the drift summary ONCE at ERROR, so a stale schema is named instead of
    looking like a transient lock."""
    logger.error(event, exc_info=exc)
    status: SchemaStatus | None = getattr(app.state, "schema_status", None)
    if not isinstance(exc, DBAPIError) or (status is not None and status.checked):
        return
    if getattr(app.state, "schema_drift_reported", False):
        return
    app.state.schema_drift_reported = True
    try:
        database, drift = await _inspect_schema(sessionmaker)
    except Exception:
        logger.exception("schema.check_failed")
        return
    if drift:
        logger.error(
            "schema.drift_suspected\n%s",
            format_drift_message(database, drift, refusing=False),
            extra={"differences": len(drift), "failed_step": event},
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run the MCP session manager, the rotation ticker, the webhook delivery worker and the
    maintenance job for the app's lifetime; everything is stopped (in reverse order) on
    shutdown."""
    settings = get_settings()
    async with AsyncExitStack() as stack:
        # Schema first, and before the MCP session manager's task group: an exception raised
        # inside that group would reach the operator wrapped in an ExceptionGroup.
        sessionmaker = await _resolve_sessionmaker(app, stack)
        await _verify_schema(app, sessionmaker, settings)

        mcp_server = getattr(app.state, "mcp_server", None)
        if mcp_server is not None:
            await stack.enter_async_context(mcp_server.session_manager.run())

        # DR-2: before the tick's first pass (and before any request is served), pause the
        # leases that were running when the server last ran so the downtime charges no miss.
        # Best effort, like every tick pass: a failure (locked or stale database) is logged and the
        # server still starts; the cost is the pre-DR-2 behaviour (misses charged for the outage).
        try:
            await recover_after_downtime(sessionmaker, settings=settings)
        except Exception as exc:
            await _report_startup_failure(
                app, sessionmaker, settings, "rotation.recovery_failed", exc
            )

        # T-116 (DR-3): the server's CURRENT settings are the single source of every queue's
        # effective interval/lease, so recompute the stored values before serving. After the
        # recovery above: that moves lease deadlines, this changes only the interval/lease that
        # future assignments and publishes use. Best effort like recovery: a failure is logged and
        # the server still starts (stored values then stay as they are until a membership event
        # touches a queue or the next restart).
        try:
            recomputed = await recompute_all_queue_params(sessionmaker, settings=settings)
            logger.info(
                "queue.params_recomputed_at_startup",
                extra={"queues": recomputed.queues, "changed": recomputed.changed},
            )
        except Exception as exc:
            await _report_startup_failure(
                app, sessionmaker, settings, "queue.params_recompute_failed", exc
            )

        ticker = tick.start(sessionmaker, settings=settings)
        stack.push_async_callback(ticker.stop)
        worker = start_delivery_worker(sessionmaker, settings)
        stack.push_async_callback(worker.stop)
        maintenance_task = start_maintenance(sessionmaker, settings)
        stack.push_async_callback(maintenance_task.stop)
        tasks = "rotation,webhooks,maintenance"
        if settings.email_features_enabled:  # T-192: no mail worker while the module is off
            mail: MailDispatcher = app.state.mail
            mail.start(sessionmaker)
            stack.push_async_callback(mail.stop)
            tasks += ",mail"
        logger.info("wiring.background_started tasks=%s", tasks)
        # T219-7: a second lifespan in the same process starts with waits that are not shut down.
        watch_service.reset_shutdown()
        try:
            yield
        finally:
            # T-219 F1: pending long-polls (REST and MCP wait_for_change) return `timeout` at their
            # next poll, so shutdown is not held up by a wait of up to 300 s.
            watch_service.request_shutdown()
