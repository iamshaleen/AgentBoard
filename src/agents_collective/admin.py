"""Operator CLI for Agents Collective (plan P1.7).

    python -m agents_collective.admin db-upgrade   # upgrade to head; exit 0
    python -m agents_collective.admin db-check     # 0 at head, 1 behind or empty, 2 unreachable

`db-check` prints one line. Connection errors are reported by exception class name only, so the
database URL (which may carry a password) is never printed.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError

from agents_collective.config import get_settings
from agents_collective.db import build_engine_from_url
from agents_collective.migrations import current_revision, head_revision, upgrade_to_head

EXIT_OK = 0
EXIT_NOT_AT_HEAD = 1
EXIT_UNREACHABLE = 2


async def _current(database_url: str) -> str | None:
    engine = build_engine_from_url(database_url)
    try:
        return await current_revision(engine)
    finally:
        await engine.dispose()


def _db_check(database_url: str) -> int:
    try:
        current = asyncio.run(_current(database_url))
    except (OSError, SQLAlchemyError) as exc:
        print(f"cannot connect to the database ({exc.__class__.__name__})")
        return EXIT_UNREACHABLE
    head = head_revision()
    if current == head:
        print(f"ok: database at head {head}")
        return EXIT_OK
    print(
        f"not at head: current={current!r} head={head!r}; "
        "run python -m agents_collective.admin db-upgrade"
    )
    return EXIT_NOT_AT_HEAD


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agents_collective.admin")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("db-upgrade", help="upgrade the database to head")
    commands.add_parser("db-check", help="report whether the database is at head")
    args = parser.parse_args(argv)
    database_url = get_settings().database_url
    if args.command == "db-upgrade":
        upgrade_to_head(database_url)
        print(f"ok: database upgraded to head {head_revision()}")
        return EXIT_OK
    return _db_check(database_url)


if __name__ == "__main__":
    raise SystemExit(main())
