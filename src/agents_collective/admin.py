"""Operator CLI for Agents Collective (plan P1.7).

    python -m agents_collective.admin db-upgrade   # upgrade to head; exit 0
    python -m agents_collective.admin db-check     # 0 at head, 1 behind or empty, 2 unreachable

`db-check` prints one line. Connection errors are reported by exception class name only, so the
database URL (which may carry a password) is never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections.abc import Sequence
from typing import Never
from uuid import UUID

from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from agents_collective.audit_checkpoint_codec import CheckpointIntegrityError
from agents_collective.auth.api_keys import issue_api_key, revoke_api_key, safe_credential_call
from agents_collective.checkpoint_config import checkpoint_command
from agents_collective.config import CollectiveSettings, get_settings
from agents_collective.db import build_engine_from_url
from agents_collective.db_posture import MIGRATOR_ROLE, DatabaseRoleError
from agents_collective.errors import CollectiveError, SchemaNotAtHead
from agents_collective.migrations import current_revision, head_revision, upgrade_to_head
from agents_collective.services.audit_service import SYSTEM_ACTIONS, AuditAttempt
from agents_collective.services.retention_service import retention_command

EXIT_OK = 0
EXIT_NOT_AT_HEAD = 1
EXIT_UNREACHABLE = 2


async def _current(database_url: str) -> str | None:
    engine = build_engine_from_url(database_url)
    try:
        revision = await current_revision(engine)
        if revision == head_revision():
            async with async_sessionmaker(engine).begin() as db:
                AuditAttempt(SYSTEM_ACTIONS["db-check"], "system").success(db)
        return revision
    finally:
        await engine.dispose()


async def _record_upgrade(database_url: str) -> None:
    engine = build_engine_from_url(database_url)
    try:
        async with async_sessionmaker(engine).begin() as db:
            AuditAttempt(SYSTEM_ACTIONS["db-upgrade"], "system").success(db)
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


async def _create_api_key(settings: CollectiveSettings, args: argparse.Namespace) -> str:
    engine = build_engine_from_url(settings.database_url)
    try:
        issued = await issue_api_key(
            async_sessionmaker(engine),
            settings,
            str(args.user_id),
            args.name,
            expires_in_days=args.expires_in_days,
        )
        output = (
            f"key_id={issued.metadata.id} "
            f"expires_at={issued.metadata.expires_at.isoformat()}\n{issued.full_key}"
        )
    finally:
        await engine.dispose()
    return output


async def _revoke_api_key(settings: CollectiveSettings, args: argparse.Namespace) -> str:
    engine = build_engine_from_url(settings.database_url)
    try:
        await revoke_api_key(
            async_sessionmaker(engine), settings, str(args.user_id), str(args.key_id)
        )
    finally:
        await engine.dispose()
    return "ok: revocation processed"


def _migration_url() -> str:
    # Only the operator upgrade command reads this process environment variable.
    explicit = os.environ.get("COLLECTIVE_MIGRATION_DATABASE_URL")
    if explicit:
        url = make_url(explicit)
        if url.drivername != "postgresql+asyncpg" or url.username != MIGRATOR_ROLE:
            raise DatabaseRoleError("migration URL must use the Collective PostgreSQL migrator")
        return explicit
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        return settings.database_url
    if settings.enforce_db_roles or settings.env == "prod":
        raise DatabaseRoleError("set COLLECTIVE_MIGRATION_DATABASE_URL for db-upgrade")
    return settings.database_url


class _SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        # argparse's default includes rejected values, possibly pasted credentials.
        self.exit(2, "invalid command arguments\n")


def _operator_command(command: str, *, external_only: bool) -> int:
    try:
        result = (
            asyncio.run(retention_command())
            if command == "retention-sweep"
            else asyncio.run(checkpoint_command(command, external_only=external_only))
        )
    except (
        CheckpointIntegrityError,
        DatabaseRoleError,
        SchemaNotAtHead,
        OSError,
        SQLAlchemyError,
        ValueError,
    ) as exc:
        print(f"operator command failed ({type(exc).__name__})")
        return EXIT_UNREACHABLE
    print(json.dumps(result, sort_keys=True))
    return EXIT_OK


def _db_upgrade() -> int:
    try:
        database_url = _migration_url()
        upgrade_to_head(database_url)
        asyncio.run(_record_upgrade(database_url))
    except (DatabaseRoleError, OSError, SQLAlchemyError, ValueError) as exc:
        print(f"database upgrade or audit failed ({type(exc).__name__})")
        return EXIT_UNREACHABLE
    print(f"ok: database upgraded to head {head_revision()}")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = _SafeArgumentParser(prog="python -m agents_collective.admin")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("db-upgrade", help="upgrade the database to head")
    commands.add_parser("db-check", help="report whether the database is at head")
    commands.add_parser("retention-sweep", help="expire one bounded local batch")
    commands.add_parser("checkpoint-run", help="attempt one configured checkpoint batch")
    commands.add_parser("checkpoint-status", help="report checkpoint delivery backlog")
    checkpoint_verify = commands.add_parser(
        "checkpoint-verify", help="verify configured checkpoint history"
    )
    checkpoint_verify.add_argument("--external-only", action="store_true")
    create = commands.add_parser("create-api-key", help="issue an expiring identity-only key")
    create.add_argument("--user-id", type=UUID, required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--expires-in-days", type=int, default=...)
    revoke = commands.add_parser("revoke-api-key", help="revoke an owner key")
    revoke.add_argument("--user-id", type=UUID, required=True)
    revoke.add_argument("--key-id", type=UUID, required=True)
    args = parser.parse_args(argv)
    if args.command.startswith("checkpoint-") or args.command == "retention-sweep":
        return _operator_command(args.command, external_only=getattr(args, "external_only", False))
    if args.command in {"create-api-key", "revoke-api-key"}:
        try:
            settings = get_settings()
            operation = _create_api_key if args.command == "create-api-key" else _revoke_api_key
            output = asyncio.run(safe_credential_call(lambda: operation(settings, args)))
        except CollectiveError as exc:
            print(f"credential operation failed ({exc.code})")
            return EXIT_UNREACHABLE
        except (ValueError, OSError, SQLAlchemyError) as exc:
            print(f"credential operation failed ({type(exc).__name__})")
            return EXIT_UNREACHABLE
        print(output)
        return EXIT_OK
    if args.command == "db-upgrade":
        return _db_upgrade()
    return _db_check(get_settings().database_url)


if __name__ == "__main__":
    raise SystemExit(main())
