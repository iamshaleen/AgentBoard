"""Alembic entry points for Agents Collective (plan P1.7).

Async code never calls `asyncio.run`. It runs Alembic's synchronous `command.upgrade` inside
`AsyncConnection.run_sync`, and hands the live connection to `env.py` through
`Config.attributes["connection"]`. `upgrade_to_head_async` is the only upgrade entry point for async
code and async tests. `upgrade_to_head` is a sync wrapper for the CLI and the P1-T10 probe, and must
never be called from a running event loop.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.db import build_engine_from_url
from agents_collective.errors import SchemaNotAtHead


def alembic_config(database_url: str | None = None) -> Config:
    """Alembic config pointing at this package's migrations; sets `sqlalchemy.url` only if given."""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent))
    if database_url is not None:
        # `%` is an interpolation character for configparser; double it so URLs stay intact.
        cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return cfg


def _upgrade_on_connection(connection: Connection) -> None:
    cfg = alembic_config()
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")


async def upgrade_to_head_async(engine: AsyncEngine) -> None:
    """Upgrade the database behind `engine` to head. The only upgrade entry point for async code."""
    async with engine.begin() as conn:
        await conn.run_sync(_upgrade_on_connection)


async def _run(database_url: str) -> None:
    engine = build_engine_from_url(database_url)
    try:
        await upgrade_to_head_async(engine)
    finally:
        await engine.dispose()


def upgrade_to_head(database_url: str) -> None:
    """Sync wrapper for the CLI and the P1-T10 probe.

    Never call from a running event loop: this runs `asyncio.run`.
    """
    asyncio.run(_run(database_url))


def head_revision() -> str:
    """The single head revision id of the migration scripts."""
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    if head is None:
        msg = "no migration head found in agents_collective/migrations/versions"
        raise RuntimeError(msg)
    return head


async def current_revision(engine: AsyncEngine) -> str | None:
    """The revision recorded in the database behind `engine`, or None for an empty database."""
    async with engine.connect() as conn:
        return await conn.run_sync(lambda c: MigrationContext.configure(c).get_current_revision())


async def check_revision(engine: AsyncEngine) -> None:
    """Raise `SchemaNotAtHead` unless the database behind `engine` is at head.

    Lives here, not in `db.py`, to avoid an import cycle (plan section 4.5).
    """
    current = await current_revision(engine)
    head = head_revision()
    if current != head:
        msg = (
            f"database revision {current!r} is not at head {head!r}; "
            "run `python -m agents_collective.admin db-upgrade`"
        )
        raise SchemaNotAtHead(msg)
