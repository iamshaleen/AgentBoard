"""Operator CLI (DESIGN_ADDENDUM §1.7, §7.4, §18.1.7): `python -m agentboard.admin <command>`.

There is no admin role on the HTTP surface; operators have shell/DB access instead. The CLI
uses `DATABASE_URL` and the same services as the API, so its effects (memberships and
webhooks deactivated, rotation advanced, misses applied) are identical to a self-deactivation.
Every mutating command is audited: an `admin.*` event at WARNING carrying the OS user as
`operator`, the user / agent id and the reason — never a key, password or email.

Commands:
    create-user EMAIL (--password-stdin | --no-password) [--print-key] [--unverified]
                                            create an account (+ its agent `default`); the password
                                            is read from stdin; `--no-password` makes a key-only
                                            user (no console login); `--print-key` also creates the
                                            API key and prints it once; the operator vouches for
                                            the address, so the account is email-verified unless
                                            `--unverified`
    verify-user ID|EMAIL                    mark the account's email verified (idempotent); prints
                                            the timestamp
    mail-test --to EMAIL                    send one fixed test message through the configured
                                            MAIL_BACKEND and print `sent` or the error class
    list-users [--limit N]                  id, state, key prefix, email (no secrets)
    show-user ID|EMAIL                      one account's state, key facts, agents, sessions
    disable-user ID --reason TEXT           disable the account: every agent off, sessions revoked
    enable-user ID --reason TEXT            re-enable it (agents it disabled come back; memberships
                                            stay inactive)
    rotate-user-key ID                      create/replace the account's API key; printed once
    set-password ID --password-stdin        set the password (revokes every session and reset links;
                                            mails a "password changed" notice)
    reencrypt-api-keys                      move every stored key ciphertext to the first
                                            API_KEY_ENC_KEY entry; prints counts, never keys
    list-agents [--limit N]                 id, state, user id, name
    show-agent ID                           one agent's state and active memberships
    disable-agent ID --reason TEXT          disable + leave every queue + drop webhooks
    enable-agent ID --reason TEXT           clear the flag (memberships stay inactive)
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
users, agents or queues (without `--force`) and a database another process has open ("stop the
server first"); it MOVES files (never deletes) and then creates the current schema.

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
from agentboard.errors import DomainError
from agentboard.logging import configure_logging
from agentboard.mail import MailDispatcher, MailJob, MailMessage, get_mailer
from agentboard.mail.templates import render
from agentboard.models import Agent, Membership, User
from agentboard.schema_check import Drift, find_drift, has_unhinted_drift, upgrade_hints
from agentboard.security.events import log_event
from agentboard.services import account_service, agent_service, email_service

__all__ = ["main", "run"]

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
#: `db-check` only: the database cannot be reached or does not exist (1 there means drift).
EXIT_UNREACHABLE = 2
DEFAULT_LIST_LIMIT = 50


#: Settings whose values must never reach the terminal, even inside a validation message.
_SECRET_SETTINGS = frozenset(
    {
        "api_key_pepper",
        "webhook_secret_enc_key",
        "api_key_enc_key",
        "database_url",
        "smtp_password",
    }
)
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

    create = commands.add_parser("create-user", help="create an account (+ agent `default`)")
    create.add_argument("email")
    password_mode = create.add_mutually_exclusive_group(required=True)
    password_mode.add_argument(
        "--password-stdin", action="store_true", help="read the password from stdin"
    )
    password_mode.add_argument(
        "--no-password", action="store_true", help="key-only user: no console login"
    )
    create.add_argument(
        "--print-key", action="store_true", help="also create the API key and print it once"
    )

    create.add_argument(
        "--unverified",
        action="store_true",
        help="leave the email unverified (default: the operator vouches for it)",
    )

    verify_user = commands.add_parser("verify-user", help="mark an account's email as verified")
    verify_user.add_argument("user", help="user id or email")

    mail_test = commands.add_parser(
        "mail-test", help="send one test message through the configured MAIL_BACKEND"
    )
    mail_test.add_argument("--to", required=True, help="recipient address")

    users = commands.add_parser("list-users", help="list accounts (newest first)")
    users.add_argument("--limit", type=int, default=DEFAULT_LIST_LIMIT)

    show_user = commands.add_parser("show-user", help="show one account")
    show_user.add_argument("user", help="user id or email")

    for name, help_text in (
        ("disable-user", "disable an account: every agent off, every session revoked"),
        ("enable-user", "re-enable an account (its agents come back; it must rejoin its queues)"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("user_id")
        command.add_argument("--reason", required=True, help="recorded in the audit log")

    rotate = commands.add_parser(
        "rotate-user-key", help="create or replace the account's API key (printed once)"
    )
    rotate.add_argument("user_id")

    set_password = commands.add_parser(
        "set-password", help="set an account's password (revokes its sessions)"
    )
    set_password.add_argument("user_id")
    set_password.add_argument(
        "--password-stdin", action="store_true", required=True, help="read the password from stdin"
    )

    commands.add_parser(
        "reencrypt-api-keys",
        help="re-encrypt every stored API key under the first API_KEY_ENC_KEY entry",
    )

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


def _state(agent: Agent | User) -> str:
    return "disabled" if agent.disabled else "active"


def _stamp(value: object) -> str:
    return value.isoformat() if isinstance(value, datetime) else ""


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
        print(f"{agent.id}\t{_state(agent)}\t{agent.user_id}\t{agent.name}", file=out)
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
        "user_id": agent.user_id,
        "name": agent.name,
        "state": _state(agent),
        "disabled_reason": agent.disabled_reason or "",
        "disabled_at": _stamp(agent.disabled_at),
        "created_at": agent.created_at.isoformat(),
        "active_memberships": str(active),
    }
    for key, value in lines.items():
        print(f"{key}: {value}", file=out)
    return EXIT_OK


async def _find_user(session: AsyncSession, ref: str) -> User | None:
    """A user by id, else by (normalised) email."""
    user = await session.get(User, ref)
    if user is not None:
        return user
    return (
        await session.execute(sa.select(User).where(User.email == ref.strip().lower()))
    ).scalar_one_or_none()


async def _list_users(session: AsyncSession, limit: int, out: TextIO) -> int:
    rows = (
        (
            await session.execute(
                sa.select(User).order_by(User.created_at.desc(), User.id).limit(max(1, limit))
            )
        )
        .scalars()
        .all()
    )
    for user in rows:
        print(
            f"{user.id}\t{_state(user)}\t{user.key_prefix or '-'}\t{user.email}"
            f"\t{_stamp(user.email_verified_at) or '-'}",
            file=out,
        )
    return EXIT_OK


async def _show_user(session: AsyncSession, ref: str, out: TextIO) -> int:
    user = await _find_user(session, ref)
    if user is None:
        print(f"error: no user {ref!r}", file=sys.stderr)
        return EXIT_ERROR
    view = await account_service.get_account(session, user_id=user.id)
    lines = {
        "id": user.id,
        "email": user.email,
        "state": _state(user),
        "disabled_reason": user.disabled_reason or "",
        "disabled_at": _stamp(user.disabled_at),
        "email_verified_at": _stamp(user.email_verified_at),
        "password": "set" if user.password_hash else "none",
        "key_prefix": view.key.key_prefix if view.key else "",
        "key_viewable": "" if view.key is None else str(view.key.viewable).lower(),
        "key_created_at": _stamp(view.key.created_at) if view.key else "",
        "key_rotated_at": _stamp(view.key.rotated_at) if view.key else "",
        "key_revealed_at": _stamp(view.key.revealed_at) if view.key else "",
        "created_at": user.created_at.isoformat(),
        "last_login_at": _stamp(user.last_login_at),
        "sessions_active": str(view.sessions_active),
        "agents": ",".join(f"{a.name}:{a.agent_id}" for a in view.agents),
    }
    for key, value in lines.items():
        print(f"{key}: {value}", file=out)
    return EXIT_OK


def _read_password(stdin: TextIO) -> str:
    """The password from stdin: one line, trailing newline removed (never an argv/echo value)."""
    return stdin.readline().rstrip("\r\n")


async def _create_user(
    session: AsyncSession,
    args: argparse.Namespace,
    *,
    operator: str,
    out: TextIO,
    stdin: TextIO,
    settings: Settings,
) -> int:
    password = None if args.no_password else _read_password(stdin)
    try:
        result = await account_service.create_user(
            session,
            email=args.email,
            password=password,
            create_api_key=args.print_key,
            verified=not args.unverified,
            settings=settings,
        )
    except DomainError as exc:
        print(f"error: {exc.code}: {exc.message}", file=sys.stderr)
        return EXIT_ERROR
    log_event("admin.create_user", level=logging.WARNING, operator=operator, user_id=result.user_id)
    print(result.user_id, file=out)
    if result.api_key is not None:
        print(result.api_key.api_key, file=out)  # shown exactly once; never logged
    return EXIT_OK


async def _set_user_disabled(
    session: AsyncSession,
    user_id: str,
    *,
    disabled: bool,
    reason: str,
    operator: str,
    out: TextIO,
    settings: Settings,
) -> int:
    user = await session.get(User, user_id)
    if user is None:
        raise account_service.UserNotFound(details={"user_id": user_id})
    await agent_service.set_user_disabled(
        session,
        user_id=user.id,
        disabled=disabled,
        reason=reason,
        actor="operator",
        settings=settings,
        recompute_params=False,  # the server's tick recomputes with ITS settings (T-116)
    )
    log_event(
        "admin.disable_user" if disabled else "admin.enable_user",
        level=logging.WARNING,
        operator=operator,
        user_id=user.id,
        reason=reason,
    )
    refreshed = await session.get(User, user.id, populate_existing=True)
    print(f"{user.id}: {_state(refreshed) if refreshed else 'unknown'}", file=out)
    return EXIT_OK


async def _rotate_user_key(
    session: AsyncSession, user_id: str, operator: str, out: TextIO, settings: Settings
) -> int:
    issued = await account_service.rotate_user_key(session, user_id=user_id, settings=settings)
    log_event("admin.rotate_user_key", level=logging.WARNING, operator=operator, user_id=user_id)
    print(issued.api_key, file=out)  # shown exactly once; never logged
    return EXIT_OK


async def _verify_user(session: AsyncSession, ref: str, operator: str, out: TextIO) -> int:
    user = await _find_user(session, ref)
    if user is None:
        print(f"error: no user {ref!r}", file=sys.stderr)
        return EXIT_ERROR
    user_id = user.id
    verified_at = await email_service.mark_verified(session, user_id)
    log_event("admin.verify_user", level=logging.WARNING, operator=operator, user_id=user_id)
    print(_stamp(verified_at), file=out)
    return EXIT_OK


async def _mail_test(to: str, settings: Settings, out: TextIO) -> int:
    """One fixed message (kind `test`, no token) through the configured backend, synchronously."""
    if not settings.email_features_enabled:
        print(
            "error: email features are disabled (EMAIL_FEATURES_ENABLED=false); nothing to test",
            file=sys.stderr,
        )
        return EXIT_ERROR
    if settings.mail_backend == "disabled":
        print("error: mail_unavailable: MAIL_BACKEND=disabled sends nothing", file=sys.stderr)
        return EXIT_ERROR
    message = MailMessage(
        to=to.strip(), subject="AgentBoard mail test", text=render_test_text(settings), kind="test"
    )
    try:
        await get_mailer(settings).send(message)
    except Exception as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return EXIT_ERROR
    print("sent", file=out)
    return EXIT_OK


def render_test_text(settings: Settings) -> str:
    return render("test", settings=settings)[1]


async def _set_password_cmd(
    session: AsyncSession,
    user_id: str,
    operator: str,
    stdin: TextIO,
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
) -> int:
    try:
        await account_service.set_password(
            session, user_id=user_id, password=_read_password(stdin), settings=settings
        )
    except DomainError as exc:
        if isinstance(exc, account_service.UserNotFound):
            raise
        print(f"error: {exc.code}: {exc.message}", file=sys.stderr)
        return EXIT_ERROR
    log_event("admin.set_password", level=logging.WARNING, operator=operator, user_id=user_id)
    if not settings.email_features_enabled:  # no notice mail while the email module is off
        return EXIT_OK
    # B-3: the CLI builds its own dispatcher and drains it before exiting.
    dispatcher = MailDispatcher(get_mailer(settings), settings)
    dispatcher.enqueue(MailJob(kind="password_changed", user_id=user_id))
    await dispatcher.drain(factory)
    return EXIT_OK


async def _reencrypt(session: AsyncSession, operator: str, out: TextIO, settings: Settings) -> int:
    if not settings.api_key_enc_key:
        print("error: API_KEY_ENC_KEY is not set; nothing to encrypt with", file=sys.stderr)
        return EXIT_ERROR
    done, bad, without = await account_service.reencrypt_api_keys(session, settings=settings)
    log_event(
        "admin.reencrypt_api_keys",
        level=logging.WARNING,
        operator=operator,
        reencrypted=done,
        undecryptable=bad,
        without_ciphertext=without,
    )
    print(f"reencrypted: {done}", file=out)
    print(f"undecryptable: {bad}", file=out)
    print(f"without_ciphertext: {without}", file=out)
    return EXIT_ERROR if bad else EXIT_OK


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


async def _execute(  # noqa: PLR0911  # one return per CLI command: a dispatch table
    session: AsyncSession,
    args: argparse.Namespace,
    *,
    operator: str,
    out: TextIO,
    settings: Settings,
    stdin: TextIO,
    factory: async_sessionmaker[AsyncSession],
) -> int:
    match args.command:
        case "create-user":
            return await _create_user(
                session, args, operator=operator, out=out, stdin=stdin, settings=settings
            )
        case "list-users":
            return await _list_users(session, args.limit, out)
        case "show-user":
            return await _show_user(session, args.user, out)
        case "disable-user" | "enable-user":
            return await _set_user_disabled(
                session,
                args.user_id,
                disabled=args.command == "disable-user",
                reason=args.reason,
                operator=operator,
                out=out,
                settings=settings,
            )
        case "rotate-user-key":
            return await _rotate_user_key(session, args.user_id, operator, out, settings)
        case "set-password":
            return await _set_password_cmd(
                session, args.user_id, operator, stdin, settings, factory
            )
        case "verify-user":
            return await _verify_user(session, args.user, operator, out)
        case "mail-test":
            return await _mail_test(args.to, settings, out)
        case "reencrypt-api-keys":
            return await _reencrypt(session, operator, out, settings)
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
    for hint in upgrade_hints(drift):
        print(f"known upgrade: {hint}", file=sys.stderr)
    if has_unhinted_drift(drift):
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


def _count_contents(path: Path) -> tuple[int, int, int, bool]:
    """`(users, agents, queues, has_other_tables)` read through a read-only connection.

    `has_other_tables` is True when the file has tables but no AgentBoard `users`, `agents` or
    `task_queues` table (not an AgentBoard database); a missing file or no tables counts as empty.
    """
    if not path.exists() or path.stat().st_size == 0:
        return 0, 0, 0, False
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        users = agents = queues = 0
        if "users" in tables:
            users = int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        if "agents" in tables:
            agents = int(connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0])
        if "task_queues" in tables:
            queues = int(connection.execute("SELECT COUNT(*) FROM task_queues").fetchone()[0])
        foreign = bool(tables) and not ({"users", "agents", "task_queues"} & tables)
        return users, agents, queues, foreign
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
) -> tuple[Path | None, str | None, tuple[int, int, int]]:
    """Run every `db-reset-dev` guard:
    `(path, refusal message or None, (users, agents, queues))`."""
    if settings.env == "prod":
        return None, _PROD_REFUSAL, (0, 0, 0)
    path, refusal = _sqlite_path(settings)
    if path is None:
        return None, refusal, (0, 0, 0)
    in_use = _database_in_use(path)
    if in_use is not None:
        return path, in_use, (0, 0, 0)
    try:
        users, agents, queues, foreign = _count_contents(path)
    except sqlite3.DatabaseError as exc:
        return path, f"cannot read {path} ({exc}); not touching it", (0, 0, 0)
    if (foreign or users or agents or queues) and not args.force:
        what = (
            "it has tables but no AgentBoard schema"
            if foreign
            else f"it holds {users} user(s), {agents} agent(s) and {queues} queue(s)"
        )
        return (
            path,
            f"refusing: {what}. They would move to the backup, but the reset discards them "
            "from the live database; re-run with --force if that is what you want.",
            (users, agents, queues),
        )
    return path, None, (users, agents, queues)


async def _db_reset_dev(
    settings: Settings, args: argparse.Namespace, operator: str, out: TextIO
) -> int:
    """Move the dev database aside and create a fresh schema (guards documented in the module
    docstring). Never deletes anything."""
    path, refusal, (users, agents, queues) = _reset_refusal(settings, args)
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
        users=users,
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
    stdin: TextIO | None = None,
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
    return await _run_agent_command(
        args, sessionmaker, stream, who, effective, stdin if stdin is not None else sys.stdin
    )


async def _run_agent_command(  # noqa: PLR0911  # one return per distinct failure path
    args: argparse.Namespace,
    sessionmaker: async_sessionmaker[AsyncSession] | None,
    stream: TextIO,
    who: str,
    effective: Settings,
    stdin: TextIO,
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
            return await _execute(
                session,
                args,
                operator=who,
                out=stream,
                settings=effective,
                stdin=stdin,
                factory=factory,
            )
        except agent_service.AgentNotFound:
            print(f"error: no agent with id {args.agent_id}", file=sys.stderr)
            return EXIT_ERROR
        except account_service.UserNotFound:
            print(f"error: no user with id {args.user_id}", file=sys.stderr)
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
