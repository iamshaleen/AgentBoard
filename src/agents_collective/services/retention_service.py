"""Operator-driven bounded expiry using the existing A2A and export selectors."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.db import build_engine_from_url, utcnow
from agents_collective.db_posture import DatabaseRoleError
from agents_collective.migrations import check_revision
from agents_collective.services.audit_service import SYSTEM_ACTIONS, AuditAttempt
from agents_collective.services.messaging_service import expire_a2a
from agents_collective.services.privacy_service import cleanup_exports

_ATTEMPTS = 3


async def sweep_batch(db: AsyncSession, cutoff: datetime) -> dict[str, int]:
    a2a = await expire_a2a(db, cutoff)
    exports = await cleanup_exports(db, cutoff)
    if a2a or exports:
        AuditAttempt(SYSTEM_ACTIONS["retention-sweep"], "system").success(db)
    return {"a2a_expired": a2a, "exports_expired": exports}


async def sweep_expired(factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    cutoff = utcnow()
    for attempt in range(_ATTEMPTS):
        try:
            async with factory.begin() as db:
                if db.bind is not None and db.bind.dialect.name == "postgresql":
                    await db.execute(text("SET LOCAL lock_timeout = '2s'"))
                return await sweep_batch(db, cutoff)
        except DBAPIError as exc:
            retryable = getattr(exc.orig, "sqlstate", None) in {"40001", "40P01", "55P03"} or (
                getattr(exc.orig, "sqlite_errorcode", None) in {5, 6}
            )
            if not retryable or attempt == _ATTEMPTS - 1:
                raise
            await asyncio.sleep(0.025 * (attempt + 1))
    raise RuntimeError("expiry retry budget exhausted")


async def retention_command() -> dict[str, int]:
    raw = os.environ.get("COLLECTIVE_RETENTION_DATABASE_URL")
    if os.environ.get("COLLECTIVE_ENV") != "dev" or not raw:
        raise DatabaseRoleError("retention requires explicit local dev operator configuration")
    url = make_url(raw)
    if url.drivername != "sqlite+aiosqlite" and (
        url.drivername != "postgresql+asyncpg"
        or url.username != "collective_runtime"
        or url.host not in {"127.0.0.1", "::1", "localhost"}
    ):
        raise DatabaseRoleError("retention requires a local runtime database connection")
    engine = build_engine_from_url(raw)
    try:
        if engine.dialect.name == "postgresql":
            async with engine.connect() as connection:
                roles = await connection.exec_driver_sql("SELECT session_user, current_user")
                if tuple(roles.one()) != ("collective_runtime", "collective_runtime"):
                    raise DatabaseRoleError("retention database role is invalid")
        await check_revision(engine)
        return await sweep_expired(async_sessionmaker(engine))
    finally:
        await engine.dispose()
