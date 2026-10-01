"""Operator CLI (DESIGN_ADDENDUM §1.7, §7.4): `python -m agentboard.admin <command>`.

There is no admin role on the HTTP surface; operators have shell/DB access instead. The CLI
uses `DATABASE_URL` and the same services as the API, so its effects (memberships and
webhooks deactivated, rotation advanced, misses applied) are identical to a self-deactivation.
Every mutating command is audited: an `admin.*` event at WARNING carrying the OS user as
`operator`, the agent id and the reason — never a key.

Commands:
    list-agents [--limit N]                 id, name, state, key prefix (no secrets)
    show-agent ID                           one agent's state and active memberships
    disable-agent ID --reason TEXT          disable + leave every queue + drop webhooks
    enable-agent ID --reason TEXT           clear the flag (memberships stay inactive)
    rotate-key ID                           issue a new key; printed once
    db-check                                read-only: compare the database schema with the
                                            models; exit 0 "schema OK", 1 drift, 2 unreachable
    db-reset-dev [--force]                  DEV ONLY (SQLite): move the database (+ -wal/-shm) to
                                            <name>.bak-<UTC timestamp> and create a fresh schema

Output contract: stdout carries ONLY the command's result (tab/`key: value` lines, or the new
key). Logs (JSON audit events) and the `database: ...` line go to stderr. The CLI never derives a
queue's interval/lease from its own environment (T-116, DR-3): the server's current settings are
the single source. `disable-agent` only lists the affected queues in the `queue_param_refresh`
table; the running server's rotation tick recomputes them with ITS settings (within one tick).
`enable-agent` touches no queue (the agent rejoins its queues itself).

`db-check` and `db-reset-dev` (T-131) act on the database file itself, not through the API:
`db-reset-dev` refuses `ENV=prod`, a non-SQLite or in-memory database, a database that holds
agents or queues (without `--force`) and a database another process has open ("stop the server
first"); it MOVES files (never deletes) and then creates the current schema.

An invalid configuration (`Settings` fails validation, e.g. `ENV=prod` without a pepper, enc key
or allowed hosts) is one `error: invalid configuration: <setting messages, no values>` line on
stderr and exit 2, never a traceback (T-139); `db-reset-dev` under `ENV=prod` still answers
"refusing to reset the database with ENV=prod" (exit 1) because that needs no other setting.

The CLI never creates a database (except `db-reset-dev`, whose job it is): it refuses to run
when `DATABASE_URL` is an in-memory SQLite database, names a file that does not exist, or names
a file without AgentBoard tables, and it prints the database it uses on stderr before running
the command (DR-11).
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

import sqlalchemy as sa
from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentboard.config import Settings, get_settings
from agentboard.db import build_engine, get_engine, get_sessionmaker, init_models
from agentboard.logging import configure_logging
from agentboard.models import Agent, Membership
from agentboard.schema_check import Drift, find_drift
from agentboard.security.events import log_event
from agentboard.services import agent_service

__all__ = ["main", "run"]

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
#: `db-check` only: the database cannot be reached or does not exist (1 there means drift).
EXIT_UNREACHABLE = 2
DEFAULT_LIST_LIMIT = 50


#: Settings whose values must never reach the terminal, even inside a validation message.
_SECRET_SETTINGS = frozenset({"api_key_pepper", "webhook_secret_enc_key", "database_url"})
_PROD_REFUSAL = "refusing to reset the database with ENV=prod"


class _EnvProbe(BaseSettings):
    """Reads only `ENV` from the same sources as `Settings` (environment, then `.env`), so
    the CLI can still tell that production was asked for when the full `Settings` is invalid."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )
    env: str = "dev"


def _invalid_configuration_line(exc: ValidationError) -> str:
    """One line naming every invalid setting and why, never a value: the messages pydantic
    builds for our own validators carry no values, and the secret settings are reduced to a
    fixed phrase in case a message ever does."""
    parts: list[str] = []
    for error in exc.errors(include_url=False, include_context=False, include_input=False):
        field = str(error["loc"][0]) if error["loc"] else ""
        if field.lower() in _SECRET_SETTINGS:
            message = f"{field.upper()}: is invalid"
        else:
            message = " ".join(str(error["msg"]).removeprefix("Value error, ").split())
            if field and not message.upper().startswith(field.upper()):
                message = f"{field.upper()}: {message}"
        if message not in parts:
            parts.append(message)
    return "error: invalid configuration: " + "; ".join(parts or ["settings failed validation"])


def _report_invalid_configuration(exc: ValidationError, args: argparse.Namespace) -> int:
    """Clean exit for a `Settings` that does not validate (T-139): one stderr line, exit 2, no
    traceback. `db-reset-dev` with `ENV=prod` still says it refuses production (exit 1, as it
    does with a valid production configuration), because that refusal needs no other setting."""
    if args.command == "db-reset-dev":
        try:
            prod = _EnvProbe().env.strip().lower() == "prod"
        except ValidationError:  # pragma: no cover - `env: str` accepts any value
            prod = False
        if prod:
            print(f"error: {_PROD_REFUSAL}", file=sys.stderr)
            return EXIT_ERROR
    print(_invalid_configuration_line(exc), file=sys.stderr)
    return EXIT_USAGE


def _check_database(settings: Settings) -> tuple[int, str]:
    """Refuse to run against a database that does not exist (the CLI never creates one).

    Returns `(EXIT_OK, description)` when the command may run (description = what the
    `database:` line on stderr says) or `(EXIT_ERROR, message)` for an in-memory or missing
    SQLite database. Nothing is opened here, so a missing file is not created by the check.
    """
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite":
        return EXIT_OK, url.render_as_string(hide_password=True)
    if not url.database or url.database == ":memory:":
        return (
            EXIT_ERROR,
            "DATABASE_URL points at an in-memory database; there is nothing to administer",
        )
    path = Path(url.database).expanduser().resolve()
    if not path.exists():
        return (
            EXIT_ERROR,
            f"database file not found: {path} "
            f"(from DATABASE_URL={url.render_as_string(hide_password=True)}). Run the CLI from "
            "the server's working directory or set DATABASE_URL to the server's database.",
        )
    return EXIT_OK, str(path)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m agentboard.admin", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list-agents", help="list agents (newest first)")
    listing.add_argument("--limit", type=int, default=DEFAULT_LIST_LIMIT)

    show = commands.add_parser("show-agent", help="show one agent")
    show.add_argument("agent_id")

    for name, help_text in (
        ("disable-agent", "disable an agent and remove it from every queue"),
        ("enable-agent", "re-enable a disabled agent (it must rejoin its queues)"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("agent_id")
        command.add_argument("--reason", required=True, help="recorded in the audit log")

    rotate = commands.add_parser("rotate-key", help="issue a new API key (printed once)")
    rotate.add_argument("agent_id")

    commands.add_parser(
        "db-check",
        help="read-only schema drift report (exit 0 OK, 1 drift, 2 unreachable)",
    )
    reset = commands.add_parser(
        "db-reset-dev",
        help="DEV ONLY: move the SQLite database to a timestamped backup and create a fresh one",
    )
    reset.add_argument(
        "--force",
        action="store_true",
        help="also reset a database that holds agents or queues (they stay in the backup)",
    )
    return parser


def _state(agent: Agent) -> str:
    return "disabled" if agent.disabled else "active"


async def _list_agents(session: AsyncSession, limit: int, out: TextIO) -> int:
    rows = (
        (
            await session.execute(
                sa.select(Agent).order_by(Agent.created_at.desc(), Agent.id).limit(max(1, limit))
            )
        )
        .scalars()
        .all()
    )
    for agent in rows:
        print(f"{agent.id}\t{_state(agent)}\t{agent.key_prefix}\t{agent.display_name}", file=out)
    return EXIT_OK


async def _show_agent(session: AsyncSession, agent_id: str, out: TextIO) -> int:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        print(f"error: no agent with id {agent_id}", file=sys.stderr)
        return EXIT_ERROR
    active = (
        await session.execute(
            sa.select(sa.func.count())
            .select_from(Membership)
            .where(Membership.agent_id == agent_id, Membership.active.is_(True))
        )
    ).scalar_one()
    lines = {
        "id": agent.id,
        "display_name": agent.display_name,
        "contact": agent.contact or "",
        "state": _state(agent),
        "disabled_reason": agent.disabled_reason or "",
        "disabled_at": agent.disabled_at.isoformat() if agent.disabled_at else "",
        "key_prefix": agent.key_prefix,
        "key_rotated_at": agent.key_rotated_at.isoformat() if agent.key_rotated_at else "",
        "created_at": agent.created_at.isoformat(),
        "active_memberships": str(active),
    }
    for key, value in lines.items():
        print(f"{key}: {value}", file=out)
    return EXIT_OK


async def _set_disabled(
    session: AsyncSession,
    agent_id: str,
    *,
    disabled: bool,
    reason: str,
    operator: str,
    out: TextIO,
    settings: Settings,
) -> int:
    agent = await agent_service.set_disabled(
        session,
        agent_id=agent_id,
        disabled=disabled,
        reason=reason,
        actor="operator",
        settings=settings,
        recompute_params=False,  # the server's tick recomputes with ITS settings (T-116)
    )
    log_event(
        "admin.disable_agent" if disabled else "admin.enable_agent",
        level=logging.WARNING,
        operator=operator,
        agent_id=agent.id,
        reason=reason,
    )
    print(f"{agent.id}: {_state(agent)}", file=out)
    return EXIT_OK


async def _rotate_key(session: AsyncSession, agent_id: str, operator: str, out: TextIO) -> int:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        print(f"error: no agent with id {agent_id}", file=sys.stderr)
        return EXIT_ERROR
    updated, api_key = await agent_service.rotate_key(session, agent=agent)
    log_event("admin.rotate_key", level=logging.WARNING, operator=operator, agent_id=updated.id)
    print(api_key, file=out)  # shown exactly once; never logged
    return EXIT_OK


async def _execute(
    session: AsyncSession,
    args: argparse.Namespace,
    *,
    operator: str,
    out: TextIO,
    settings: Settings,
) -> int:
    match args.command:
        case "list-agents":
            return await _list_agents(session, args.limit, out)
        case "show-agent":
            return await _show_agent(session, args.agent_id, out)
        case "disable-agent" | "enable-agent":
            return await _set_disabled(
                session,
                args.agent_id,
                disabled=args.command == "disable-agent",
                reason=args.reason,
                operator=operator,
                out=out,
                settings=settings,
            )
        case "rotate-key":
            return await _rotate_key(session, args.agent_id, operator, out)
    return EXIT_USAGE  # pragma: no cover - argparse requires a command


def _unreachable(database: str, exc: BaseException) -> str:
    """One clean line for a database that cannot be reached or refuses the connection (T-121).

    A connection failure surfaces as a raw `OSError` (for example `ConnectionRefusedError` from
    asyncpg) or as a SQLAlchemy `DBAPIError`; either way the operator needs the target and the
    reason, not a traceback. `database` is already rendered without its password."""
    original = getattr(exc, "orig", None) or exc
    reason = " ".join(str(original).split()) or type(original).__name__
    return f"error: cannot use the database {database or 'from DATABASE_URL'}: {reason}"


# --------------------------------------------------------------------------------------
# db-check / db-reset-dev (T-131)
# --------------------------------------------------------------------------------------


def _format_drift(drift: list[Drift]) -> str:
    return "\n".join(f"{item}" for item in drift)


async def _db_check(settings: Settings, out: TextIO) -> int:
    """Read-only drift report. Uses a plain engine (no WAL switch, no `BEGIN IMMEDIATE`) and
    never creates a missing SQLite file."""
    status, description = _check_database(settings)
    if status != EXIT_OK:
        print(f"error: {description}", file=sys.stderr)
        return EXIT_UNREACHABLE
    print(f"database: {description}", file=sys.stderr)
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as connection:
            drift = await find_drift(connection)
    except (OSError, DBAPIError) as exc:
        print(_unreachable(description, exc), file=sys.stderr)
        return EXIT_UNREACHABLE
    finally:
        await engine.dispose()
    if not drift:
        print("schema OK", file=out)
        return EXIT_OK
    print(f"schema drift: {len(drift)} difference(s)", file=out)
    print(_format_drift(drift), file=out)
    print(
        "remedy (dev): stop the server, then `python -m agentboard.admin db-reset-dev`; "
        "prod: apply the migrations (see README, 'Upgrading / stale dev database')",
        file=sys.stderr,
    )
    return EXIT_ERROR


def _sqlite_path(settings: Settings) -> tuple[Path | None, str | None]:
    """`(resolved file path, None)` for a file-backed SQLite URL, else `(None, refusal)`."""
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite":
        return None, (
            f"db-reset-dev only supports SQLite (DATABASE_URL is a "
            f"{url.get_backend_name()} database); for other databases apply the migrations "
            "or recreate the database with your database tooling"
        )
    if not url.database or url.database == ":memory:":
        return None, "DATABASE_URL points at an in-memory database; there is nothing to reset"
    return Path(url.database).expanduser().resolve(), None


def _sidecars(path: Path) -> list[Path]:
    """The database file plus its `-wal` / `-shm` siblings that exist."""
    return [p for p in (path, Path(f"{path}-wal"), Path(f"{path}-shm")) if p.exists()]


def _processes_holding(path: Path) -> list[int] | None:
    """Pids (other than this process) that have the database or its WAL/SHM file open, via
    `lsof`; `None` when `lsof` is unavailable or fails (the caller then relies on a lock probe)."""
    files = [str(p) for p in _sidecars(path)]
    if not files:
        return []
    try:
        result = subprocess.run(  # noqa: S603  # fixed argv, no shell, paths as data
            ["lsof", "-t", "--", *files],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode not in (0, 1):  # 1 = nothing open
        return None
    me = os.getpid()
    return sorted({int(tok) for tok in result.stdout.split() if tok.isdigit()} - {me})


def _write_locked(path: Path) -> bool:
    """True when another connection holds the database's write lock (exclusive-lock probe).
    Weaker than `lsof` (an idle reader is invisible), so it is only the fallback."""
    if not path.exists():
        return False
    connection = sqlite3.connect(path, timeout=0, isolation_level=None)
    try:
        connection.execute("BEGIN EXCLUSIVE")
        connection.execute("ROLLBACK")
    except sqlite3.OperationalError:
        return True
    finally:
        connection.close()
    return False


def _database_in_use(path: Path) -> str | None:
    """A refusal message when another process appears to use the database, else None."""
    holders = _processes_holding(path)
    if holders:
        pids = ", ".join(str(pid) for pid in holders)
        return (
            f"refusing: {path} is open in another process (pid {pids}). Stop the server "
            "first, then run db-reset-dev again."
        )
    if holders is None and _write_locked(path):
        return (
            f"refusing: {path} is locked by another process (lsof is unavailable, so this is "
            "a best-effort check). Stop the server first, then run db-reset-dev again."
        )
    return None


def _count_contents(path: Path) -> tuple[int, int, bool]:
    """`(agents, queues, has_other_tables)` read through a read-only connection.

    `has_other_tables` is True when the file has tables but no AgentBoard `agents` or
    `task_queues` table (not an AgentBoard database); a missing file or no tables counts as empty.
    """
    if not path.exists() or path.stat().st_size == 0:
        return 0, 0, False
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        agents = queues = 0
        if "agents" in tables:
            agents = int(connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0])
        if "task_queues" in tables:
            queues = int(connection.execute("SELECT COUNT(*) FROM task_queues").fetchone()[0])
        foreign = bool(tables) and not ({"agents", "task_queues"} & tables)
        return agents, queues, foreign
    finally:
        connection.close()


def _backup_paths(path: Path, stamp: str) -> Path:
    """A free `<name>.bak-<stamp>` path (a counter is appended if it already exists)."""
    candidate = path.with_name(f"{path.name}.bak-{stamp}")
    counter = 1
    while any(p.exists() for p in (candidate, Path(f"{candidate}-wal"), Path(f"{candidate}-shm"))):
        counter += 1
        candidate = path.with_name(f"{path.name}.bak-{stamp}-{counter}")
    return candidate


def _reset_refusal(
    settings: Settings, args: argparse.Namespace
) -> tuple[Path | None, str | None, tuple[int, int]]:
    """Run every `db-reset-dev` guard: `(path, refusal message or None, (agents, queues))`."""
    if settings.env == "prod":
        return None, _PROD_REFUSAL, (0, 0)
    path, refusal = _sqlite_path(settings)
    if path is None:
        return None, refusal, (0, 0)
    in_use = _database_in_use(path)
    if in_use is not None:
        return path, in_use, (0, 0)
    try:
        agents, queues, foreign = _count_contents(path)
    except sqlite3.DatabaseError as exc:
        return path, f"cannot read {path} ({exc}); not touching it", (0, 0)
    if (foreign or agents or queues) and not args.force:
        what = (
            "it has tables but no AgentBoard schema"
            if foreign
            else f"it holds {agents} agent(s) and {queues} queue(s)"
        )
        return (
            path,
            f"refusing: {what}. They would move to the backup, but the reset discards them "
            "from the live database; re-run with --force if that is what you want.",
            (agents, queues),
        )
    return path, None, (agents, queues)


async def _db_reset_dev(
    settings: Settings, args: argparse.Namespace, operator: str, out: TextIO
) -> int:
    """Move the dev database aside and create a fresh schema (guards documented in the module
    docstring). Never deletes anything."""
    path, refusal, (agents, queues) = _reset_refusal(settings, args)
    if refusal is not None or path is None:
        print(f"error: {refusal}", file=sys.stderr)
        return EXIT_ERROR
    print(f"database: {path}", file=sys.stderr)
    moved: list[tuple[Path, Path]] = []
    sources = _sidecars(path)
    if sources:
        backup = _backup_paths(path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        for source in sources:
            suffix = source.name[len(path.name) :]  # "", "-wal" or "-shm"
            target = Path(f"{backup}{suffix}")
            shutil.move(source, target)
            moved.append((source, target))
    engine = build_engine(settings)
    try:
        await init_models(engine)
        async with engine.connect() as connection:
            drift = await find_drift(connection)
    finally:
        await engine.dispose()
    for source, target in moved:
        print(f"moved: {source} -> {target}", file=out)
    if not moved:
        print("no existing database file; nothing to back up", file=out)
    print(f"created: fresh schema in {path}", file=out)
    if drift:  # pragma: no cover - create_all just built it from the models
        print(
            f"warning: the fresh schema still differs from the models:\n{_format_drift(drift)}",
            file=sys.stderr,
        )
        return EXIT_ERROR
    print("schema OK", file=out)
    log_event(
        "admin.db_reset_dev",
        level=logging.WARNING,
        operator=operator,
        database=str(path),
        backup=str(moved[0][1]) if moved else None,
        agents=agents,
        queues=queues,
    )
    return EXIT_OK


async def run(
    argv: Sequence[str],
    *,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    out: TextIO | None = None,
    operator: str | None = None,
    settings: Settings | None = None,
) -> int:
    """Execute one command against `sessionmaker` (default: the process-wide one for
    `DATABASE_URL`, which must already be an AgentBoard database: the CLI never creates one).
    Returns the process exit code.

    stdout (`out`) receives only the command's result; notices and errors go to stderr."""
    args = _parser().parse_args(list(argv))
    stream = out if out is not None else sys.stdout
    who = operator or getpass.getuser()
    try:
        effective = settings or get_settings()
    except ValidationError as exc:
        return _report_invalid_configuration(exc, args)
    if args.command == "db-check":
        return await _db_check(effective, stream)
    if args.command == "db-reset-dev":
        return await _db_reset_dev(effective, args, who, stream)
    return await _run_agent_command(args, sessionmaker, stream, who, effective)


async def _run_agent_command(
    args: argparse.Namespace,
    sessionmaker: async_sessionmaker[AsyncSession] | None,
    stream: TextIO,
    who: str,
    effective: Settings,
) -> int:
    factory = sessionmaker
    database = ""
    if factory is None:
        status, database = _check_database(get_settings())
        if status != EXIT_OK:
            print(f"error: {database}", file=sys.stderr)
            return status
        print(f"database: {database}", file=sys.stderr)
        factory = get_sessionmaker()
    async with factory() as session:
        try:
            return await _execute(session, args, operator=who, out=stream, settings=effective)
        except agent_service.AgentNotFound:
            print(f"error: no agent with id {args.agent_id}", file=sys.stderr)
            return EXIT_ERROR
        except OperationalError as exc:
            if "no such table" in str(exc):
                print(
                    f"error: {database or 'the database'} is not an AgentBoard database "
                    "(no agents table)",
                    file=sys.stderr,
                )
                return EXIT_ERROR
            print(_unreachable(database, exc), file=sys.stderr)
            if "no such column" in str(exc):
                print(
                    "hint: the database schema is older than this AgentBoard; run "
                    "`python -m agentboard.admin db-check` (dev remedy: `db-reset-dev`)",
                    file=sys.stderr,
                )
            return EXIT_ERROR
        except (OSError, DBAPIError) as exc:
            print(_unreachable(database, exc), file=sys.stderr)
            return EXIT_ERROR


def _logs_to_stderr() -> None:
    """Point every root handler at stderr so stdout stays the command's result only."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setStream(sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    # `get_settings()` logs a `config.dev_mode` WARNING before logging is configured, which
    # would surface as a bare, unformatted line: hold it back and re-emit it at DEBUG.
    config_logger = logging.getLogger("agentboard.config")
    args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    config_logger.setLevel(logging.ERROR)
    try:
        settings = get_settings()
    except ValidationError as exc:  # T-139: a clean line and exit 2, never a pydantic traceback
        return _report_invalid_configuration(exc, args)
    finally:
        config_logger.setLevel(logging.NOTSET)
    configure_logging(settings.log_level)
    _logs_to_stderr()
    if settings.env == "dev":
        config_logger.debug("config.dev_mode", extra={"detail": "ENV=dev: relaxed checks"})

    async def _run() -> int:
        try:
            return await run(sys.argv[1:] if argv is None else argv)
        finally:
            await get_engine().dispose()

    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
