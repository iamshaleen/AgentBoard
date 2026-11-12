"""Alembic environment for Agents Collective (plan P1.7). Async-aware, forward-only.

Inside the app, `command.upgrade` runs under `AsyncConnection.run_sync` and passes the live
connection in `config.attributes["connection"]`. The bare `alembic` CLI has no connection and
builds its own engine from `sqlalchemy.url`.
"""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

import agents_collective.models  # noqa: F401  (registers the ac_* tables on Base.metadata)
from agents_collective.db import Base, build_engine_from_url
from agents_collective.db_posture import enter_migration_role, grant_runtime_access


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        managed = enter_migration_role(connection)
        context.run_migrations()
        if managed:
            grant_runtime_access(connection)


async def _run_async() -> None:  # pragma: no cover - bare alembic CLI only
    url = context.config.get_main_option("sqlalchemy.url")
    if url is None:
        msg = "sqlalchemy.url is not set; pass a database URL to the alembic CLI"
        raise RuntimeError(msg)
    engine = build_engine_from_url(url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    msg = "offline migrations are not supported; use an online connection"
    raise NotImplementedError(msg)

_connection = context.config.attributes.get("connection")
if _connection is not None:
    do_run_migrations(_connection)
else:  # pragma: no cover - bare alembic CLI only
    asyncio.run(_run_async())
