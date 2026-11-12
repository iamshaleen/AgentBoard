"""Operator CLI exit codes (plan P1.7, P1-T06). Sync tests: the CLI calls `asyncio.run` itself."""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

import pytest

import agents_collective.admin
from agents_collective.admin import EXIT_NOT_AT_HEAD, EXIT_OK, EXIT_UNREACHABLE, main
from agents_collective.config import get_settings


def _use_url(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("COLLECTIVE_DATABASE_URL", url)
    get_settings.cache_clear()


def test_db_upgrade_returns_0(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _use_url(monkeypatch, f"sqlite+aiosqlite:///{tmp_path / 'admin.db'}")
    assert main(["db-upgrade"]) == EXIT_OK


def test_db_check_exit_codes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # 2: the database cannot be reached (its parent directory does not exist).
    _use_url(monkeypatch, "sqlite+aiosqlite:////nonexistent-dir-t06/collective.db")
    assert main(["db-check"]) == EXIT_UNREACHABLE
    # 1: reachable but empty, so not at head.
    _use_url(monkeypatch, f"sqlite+aiosqlite:///{tmp_path / 'check.db'}")
    assert main(["db-check"]) == EXIT_NOT_AT_HEAD
    # 0: at head after the upgrade.
    assert main(["db-upgrade"]) == EXIT_OK
    assert main(["db-check"]) == EXIT_OK


def test_module_entry_point_exits_with_the_db_check_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _use_url(monkeypatch, f"sqlite+aiosqlite:///{tmp_path / 'entry.db'}")
    monkeypatch.setattr(sys, "argv", ["agents_collective.admin", "db-check"])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(Path(agents_collective.admin.__file__)), run_name="__main__")
    assert exited.value.code == EXIT_NOT_AT_HEAD


@pytest.mark.postgres
def test_db_upgrade_and_check_on_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ.get("COLLECTIVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("COLLECTIVE_TEST_DATABASE_URL is not set")
    _use_url(monkeypatch, url)
    assert main(["db-upgrade"]) == EXIT_OK
    assert main(["db-check"]) == EXIT_OK


def _key_cli_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, key_settings: object
) -> tuple[object, str]:
    import asyncio
    from typing import Any, cast
    from uuid import uuid4

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.auth.sessions import resolve_user
    from agents_collective.db import build_engine_from_url
    from agents_collective.migrations import upgrade_to_head_async

    settings = cast(Any, key_settings).model_copy(
        update={"database_url": f"sqlite+aiosqlite:///{tmp_path / 'cli-keys.db'}"}
    )
    owner = str(uuid4())

    async def seed() -> str:
        engine = build_engine_from_url(settings.database_url)
        try:
            await upgrade_to_head_async(engine)
            user = await resolve_user(
                async_sessionmaker(engine),
                settings,
                {
                    "issuer": settings.supabase_url + "/auth/v1",
                    "id": owner,
                    "email": None,
                    "display_name": None,
                },
            )
            return user.id
        finally:
            await engine.dispose()

    user_id = asyncio.run(seed())
    monkeypatch.setattr(agents_collective.admin, "get_settings", lambda: settings)
    return settings, user_id


def test_cli_issue_revoke_and_committed_one_time_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    key_settings: object,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import asyncio
    from typing import Any, cast

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.auth.api_keys import list_api_keys, verify_api_key
    from agents_collective.db import build_engine_from_url
    from agents_collective.errors import Unauthorized

    settings, owner = _key_cli_settings(monkeypatch, tmp_path, key_settings)
    capsys.readouterr()
    assert (
        main(["create-api-key", "--user-id", owner, "--name", " CLI ", "--expires-in-days", "90"])
        == EXIT_OK
    )
    output = capsys.readouterr()
    assert output.err == ""
    key = output.out.strip().splitlines()[-1]
    key_id = output.out.split("key_id=", 1)[1].split(" ", 1)[0]

    async def check(*, revoked: bool) -> None:
        engine = build_engine_from_url(cast(Any, settings).database_url)
        try:
            factory = async_sessionmaker(engine)
            if revoked:
                with pytest.raises(Unauthorized):
                    await verify_api_key(factory, cast(Any, settings), key)
            else:
                assert (
                    await verify_api_key(factory, cast(Any, settings), key)
                ).credential_id == key_id
                assert (await list_api_keys(factory, cast(Any, settings), owner))[0].name == "CLI"
        finally:
            await engine.dispose()

    asyncio.run(check(revoked=False))
    for _ in range(2):
        assert main(["revoke-api-key", "--user-id", owner, "--key-id", key_id]) == EXIT_OK
        assert key not in capsys.readouterr().out
    asyncio.run(check(revoked=True))


@pytest.mark.parametrize("ttl", ["0", "-1", "91", "1.5", "true", "null"])
def test_cli_invalid_ttl_no_secret_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    key_settings: object,
    capsys: pytest.CaptureFixture[str],
    ttl: str,
) -> None:
    _, owner = _key_cli_settings(monkeypatch, tmp_path, key_settings)
    capsys.readouterr()
    try:
        status = main(
            ["create-api-key", "--user-id", owner, "--name", "valid", "--expires-in-days", ttl]
        )
    except SystemExit as exc:
        status = exc.code if isinstance(exc.code, int) else EXIT_UNREACHABLE
    assert status != EXIT_OK
    output = capsys.readouterr()
    assert "ac_" not in output.out + output.err


@pytest.mark.parametrize("stage", ["engine", "dispose", "commit"])
def test_cli_db_failures_never_print_sql_parameters_or_secrets(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    key_settings: object,
    capsys: pytest.CaptureFixture[str],
    stage: str,
) -> None:
    from typing import Any

    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import AsyncEngine
    from sqlalchemy.orm import Session

    _, owner = _key_cli_settings(monkeypatch, tmp_path, key_settings)
    capsys.readouterr()
    marker = "synthetic-url-password-" + "e" * 64
    error = OperationalError("INSERT key_hash=:hash", {"key_hash": marker}, OSError(marker))

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise error

    def commit_error(session: Any) -> None:
        if not session.in_nested_transaction():
            raise error

    if stage == "engine":
        monkeypatch.setattr(agents_collective.admin, "build_engine_from_url", fail)
    elif stage == "dispose":
        original = AsyncEngine.dispose

        async def dispose(self: AsyncEngine, *args: Any, **kwargs: Any) -> None:
            await original(self, *args, **kwargs)
            raise error

        monkeypatch.setattr(AsyncEngine, "dispose", dispose)
    else:
        event.listen(Session, "before_commit", commit_error)
    try:
        assert main(["create-api-key", "--user-id", owner, "--name", "failure"]) != EXIT_OK
        output = capsys.readouterr()
        assert marker not in output.out + output.err
        assert "ac_" not in output.out + output.err and "INSERT" not in output.out + output.err
    finally:
        if stage == "commit":
            event.remove(Session, "before_commit", commit_error)
