"""T-131: `python -m agentboard.admin db-check` and `db-reset-dev`.

All on temp files. `db-reset-dev` moves a database aside, so every guard is tested to leave
the files byte-for-byte untouched and the move is tested to lose nothing.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import create_async_engine

from agentboard import admin
from agentboard.config import Settings
from agentboard.db import Base, init_models
from agentboard.models import VerificationLease
from agentboard.schema_check import find_drift
from tests.drift_expectations import OLD_V1_DRIFT_T236, PRE_18_DRIFT_T236
from tests.mail_helpers import PROD_MAIL_SETTINGS
from tests.old_schema import (
    create_old_database,
    create_pre_18_database,
)

SettingsFactory = Callable[..., Settings]
BACKUP_RE = re.compile(r"\.bak-\d{8}T\d{6}Z(-\d+)?$")


def _url(path: Path) -> str:
    return f"sqlite+aiosqlite:///{path}"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def _run(
    settings: Settings, *argv: str, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    out = io.StringIO()
    code = await admin.run(list(argv), out=out, operator="ops-user", settings=settings)
    return code, out.getvalue(), capsys.readouterr().err


async def _drift_of_file(path: Path) -> set[tuple[str, str, str]]:
    engine = create_async_engine(_url(path))
    try:
        async with engine.connect() as connection:
            return {(d.table, d.kind, d.name) for d in await find_drift(connection)}
    finally:
        await engine.dispose()


async def _pre_t236_database(path: Path, also_missing: str | None = None) -> Path:
    """The current schema without `memberships.ai_model` (and without table `also_missing`)."""
    from sqlalchemy.dialects import sqlite
    from sqlalchemy.schema import CreateIndex

    from tests.test_membership_model import _without_column

    skip = {"memberships", also_missing}
    engine = create_async_engine(_url(path))
    try:
        tables = [t for name, t in Base.metadata.tables.items() if name not in skip]
        memberships = Base.metadata.tables["memberships"]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
            await conn.exec_driver_sql(_without_column(memberships, "ai_model"))
            for index in memberships.indexes:
                ddl = CreateIndex(index).compile(dialect=sqlite.dialect())
                await conn.exec_driver_sql(str(ddl))
    finally:
        await engine.dispose()
    return path


def _backups(directory: Path, stem: str) -> list[Path]:
    """The main backup files (their `-wal` / `-shm` companions are not listed)."""
    return sorted(
        p
        for p in directory.iterdir()
        if p.name.startswith(f"{stem}.bak-") and BACKUP_RE.search(p.name)
    )


# --------------------------------------------------------------------------------------
# db-check
# --------------------------------------------------------------------------------------


class TestDbCheck:
    async def test_fresh_schema_is_ok_exit_0(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "agentboard.db"
        settings = settings_factory(database_url=_url(path))
        assert (await _run(settings, "db-reset-dev", capsys=capsys))[0] == admin.EXIT_OK
        code, out, err = await _run(settings, "db-check", capsys=capsys)
        assert code == 0
        assert out.strip() == "schema OK"
        assert f"database: {path.resolve()}" in err  # the database is named on stderr only

    async def test_old_schema_lists_the_drift_exit_1(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "old.db", agents=1)
        settings = settings_factory(database_url=_url(path))
        code, out, err = await _run(settings, "db-check", capsys=capsys)
        assert code == 1
        lines = out.splitlines()
        assert lines[0] == "schema drift: 83 difference(s)"
        assert len(lines) == 1 + len(OLD_V1_DRIFT_T236)
        assert "agents.disabled_at: column is missing from the database" in out
        assert "db-reset-dev" in err  # the remedy goes to stderr, stdout stays the report

    async def test_a_pre_t236_database_prints_the_reset_hint_and_no_generic_remedy(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """T236-F1-3 (TV-3): only `memberships.ai_model` is missing -> the T-236 reset hint (on
        stderr, where the remedy is written) and no generic "apply the migrations" line."""
        path = await _pre_t236_database(tmp_path / "pre236.db")
        code, out, err = await _run(
            settings_factory(database_url=_url(path)), "db-check", capsys=capsys
        )
        assert code == 1
        assert out.splitlines()[0] == "schema drift: 2 difference(s)"  # the column + its CHECK
        assert "T-236 added memberships.ai_model" in err
        assert "db-reset-dev --force" in err
        assert "apply the migrations" not in err
        assert "T-236 added" not in out  # stdout stays the plain report

    async def test_mixed_drift_prints_the_hint_and_the_generic_remedy(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """T236-F1r2-3: a hinted difference plus an unhinted one (a missing table)."""
        path = await _pre_t236_database(tmp_path / "mixed.db", also_missing="verification_leases")
        code, out, err = await _run(
            settings_factory(database_url=_url(path)), "db-check", capsys=capsys
        )
        assert code == 1
        assert out.splitlines()[0] == "schema drift: 3 difference(s)"
        assert "T-236 added memberships.ai_model" in err
        assert "remedy (dev)" in err and "apply the migrations" in err

    async def test_an_unhinted_database_keeps_the_generic_remedy_only(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "pre235.db"
        engine = create_async_engine(_url(path))
        try:
            old = [t for n, t in Base.metadata.tables.items() if n != "verification_leases"]
            async with engine.begin() as conn:
                await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old))
        finally:
            await engine.dispose()
        _, _, err = await _run(settings_factory(database_url=_url(path)), "db-check", capsys=capsys)
        assert "remedy (dev)" in err and "apply the migrations" in err
        assert "T-236 added" not in err

    async def test_is_read_only(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "old.db", agents=1)
        before = _digest(path)
        code, _, _ = await _run(
            settings_factory(database_url=_url(path)), "db-check", capsys=capsys
        )
        assert code == 1
        assert _digest(path) == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["old.db"]

    async def test_a_pre_t235_database_reports_the_missing_lease_table_until_the_first_start(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """R-8 (T-235): `db-check` before the first start of the new server reports
        `verification_leases` as missing; one start (`init_models`, which runs `create_all`) adds
        the table and `db-check` is clean: no `db-reset-dev` is needed."""
        path = tmp_path / "pre235.db"
        settings = settings_factory(database_url=_url(path))
        engine = create_async_engine(_url(path))
        try:
            old_tables = [
                table
                for name, table in Base.metadata.tables.items()
                if name != VerificationLease.__tablename__
            ]
            async with engine.begin() as conn:
                await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old_tables))
            code, out, _ = await _run(settings, "db-check", capsys=capsys)
            assert code == 1
            assert out.splitlines()[0] == "schema drift: 1 difference(s)"
            assert "verification_leases" in out
            assert "missing" in out

            await init_models(engine)  # what the first start of the new server does

            code, out, _ = await _run(settings, "db-check", capsys=capsys)
            assert (code, out.strip()) == (0, "schema OK")
        finally:
            await engine.dispose()

    async def test_missing_file_is_unreachable_exit_2_and_is_not_created(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "absent.db"
        code, out, err = await _run(
            settings_factory(database_url=_url(path)), "db-check", capsys=capsys
        )
        assert code == admin.EXIT_UNREACHABLE
        assert out == ""
        assert "database file not found" in err
        assert not path.exists()

    async def test_in_memory_database_is_unreachable_exit_2(
        self, settings_factory: SettingsFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, err = await _run(
            settings_factory(database_url="sqlite+aiosqlite:///:memory:"),
            "db-check",
            capsys=capsys,
        )
        assert code == 2  # noqa: PLR2004
        assert "in-memory" in err

    async def test_unreachable_server_is_exit_2_and_hides_the_password(
        self, settings_factory: SettingsFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        settings = settings_factory(
            database_url="postgresql+asyncpg://dba:s3cret-pw@127.0.0.1:1/agentboard"
        )
        code, out, err = await _run(settings, "db-check", capsys=capsys)
        assert code == 2  # noqa: PLR2004
        assert out == ""
        assert "cannot use the database" in err
        assert "s3cret-pw" not in err

    async def test_a_file_that_is_not_an_agentboard_database_reports_missing_tables(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "other.db"
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE unrelated (x INTEGER)")
        connection.commit()
        connection.close()
        code, out, _ = await _run(
            settings_factory(database_url=_url(path)), "db-check", capsys=capsys
        )
        assert code == 1
        assert "agents: table is missing from the database" in out

    def test_real_process_exit_codes(self, tmp_path: Path) -> None:
        old = create_old_database(tmp_path / "old.db")
        env = {"PATH": "/usr/bin:/bin", "DATABASE_URL": _url(old), "HOME": str(tmp_path)}
        drift = subprocess.run(  # noqa: S603  # fixed argv
            [sys.executable, "-m", "agentboard.admin", "db-check"],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert drift.returncode == 1
        assert "agents.disabled_at" in drift.stdout
        env["DATABASE_URL"] = _url(tmp_path / "absent.db")
        absent = subprocess.run(  # noqa: S603  # fixed argv
            [sys.executable, "-m", "agentboard.admin", "db-check"],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert absent.returncode == 2  # noqa: PLR2004
        assert absent.stdout == ""


# --------------------------------------------------------------------------------------
# db-reset-dev: guards
# --------------------------------------------------------------------------------------


class TestDbResetDevGuards:
    async def test_refuses_env_prod_and_touches_nothing(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "old.db")
        before = _digest(path)
        settings = settings_factory(
            database_url=_url(path),
            env="prod",
            api_key_pepper="p" * 40,
            webhook_secret_enc_key=Fernet.generate_key().decode(),
            api_key_enc_key=Fernet.generate_key().decode(),
            allowed_hosts="board.example.com",
            **PROD_MAIL_SETTINGS,
        )
        code, out, err = await _run(settings, "db-reset-dev", "--force", capsys=capsys)
        assert code == admin.EXIT_ERROR
        assert "ENV=prod" in err
        assert out == ""
        assert _digest(path) == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["old.db"]

    async def test_refuses_a_non_sqlite_database(
        self, settings_factory: SettingsFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        settings = settings_factory(database_url="postgresql+asyncpg://dba:pw@127.0.0.1:1/ab")
        code, _, err = await _run(settings, "db-reset-dev", "--force", capsys=capsys)
        assert code == 1
        assert "only supports SQLite" in err

    async def test_refuses_an_in_memory_database(
        self, settings_factory: SettingsFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        settings = settings_factory(database_url="sqlite+aiosqlite:///:memory:")
        code, _, err = await _run(settings, "db-reset-dev", capsys=capsys)
        assert code == 1
        assert "in-memory" in err

    async def test_refuses_a_database_with_agents_without_force(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "old.db", agents=2)
        before = _digest(path)
        code, out, err = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", capsys=capsys
        )
        assert code == 1
        assert "2 agent(s)" in err
        assert "--force" in err
        assert out == ""
        assert _digest(path) == before
        assert _backups(tmp_path, "old.db") == []

    async def test_refuses_a_database_with_queues_without_force(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "old.db")
        connection = sqlite3.connect(path)
        connection.execute(
            "INSERT INTO task_queues (id, task_type, product_key, title, identity_source, "
            "identity_raw, check_interval_seconds, lease_seconds, created_at) VALUES "
            "('q1', 'price_watch', 'gtin:1', 'T', 'gtin', '{}', 900, 300, '2026-09-28 00:00:00')"
        )
        connection.commit()
        connection.close()
        code, _, err = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", capsys=capsys
        )
        assert code == 1
        assert "1 queue(s)" in err

    async def test_refuses_a_file_that_is_not_an_agentboard_database_without_force(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "other.db"
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE precious (x INTEGER)")
        connection.commit()
        connection.close()
        code, _, err = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", capsys=capsys
        )
        assert code == 1
        assert "no AgentBoard schema" in err
        assert _backups(tmp_path, "other.db") == []

    async def test_refuses_a_file_sqlite_cannot_read(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "garbage.db"
        path.write_bytes(b"this is not a database" * 50)
        code, _, err = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", "--force", capsys=capsys
        )
        assert code == 1
        assert "not touching it" in err
        assert path.read_bytes() == b"this is not a database" * 50

    async def test_refuses_while_another_process_has_the_file_open(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        path = create_old_database(tmp_path / "old.db")
        before = _digest(path)
        monkeypatch.setattr(admin, "_processes_holding", lambda _path: [4242, 4243])
        code, _, err = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", "--force", capsys=capsys
        )
        assert code == 1
        assert "pid 4242, 4243" in err
        assert "Stop the server first" in err
        assert _digest(path) == before
        assert _backups(tmp_path, "old.db") == []

    async def test_without_lsof_a_held_write_lock_still_refuses(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        path = create_old_database(tmp_path / "old.db")
        monkeypatch.setattr(admin, "_processes_holding", lambda _path: None)  # no lsof
        holder = sqlite3.connect(path, isolation_level=None)
        holder.execute("BEGIN EXCLUSIVE")
        try:
            code, _, err = await _run(
                settings_factory(database_url=_url(path)),
                "db-reset-dev",
                "--force",
                capsys=capsys,
            )
        finally:
            holder.execute("ROLLBACK")
            holder.close()
        assert code == 1
        assert "locked by another process" in err
        assert "Stop the server first" in err
        assert _backups(tmp_path, "old.db") == []

    async def test_a_real_process_holding_the_database_is_detected(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Whether `lsof` exists or not, a separate process holding the file open (and the write
        lock) must stop the reset."""
        path = create_old_database(tmp_path / "old.db")
        holder = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import sqlite3, sys, time\n"
            "c = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
            "c.execute('BEGIN EXCLUSIVE')\n"
            "print('ready', flush=True)\n"
            "time.sleep(60)\n",
            str(path),
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            assert holder.stdout is not None
            assert await asyncio.wait_for(holder.stdout.readline(), timeout=20) == b"ready\n"
            code, _, err = await _run(
                settings_factory(database_url=_url(path)),
                "db-reset-dev",
                "--force",
                capsys=capsys,
            )
        finally:
            holder.terminate()
            await asyncio.wait_for(holder.wait(), timeout=20)
        assert code == 1
        assert "Stop the server first" in err
        assert _backups(tmp_path, "old.db") == []

    def test_lsof_output_is_parsed_and_our_own_pid_is_ignored(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import os

        path = create_old_database(tmp_path / "old.db")

        def fake_run(argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            assert argv[:3] == ["lsof", "-t", "--"]
            assert str(path) in argv
            return subprocess.CompletedProcess(argv, 0, f"{os.getpid()}\n777\n777\n", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        assert admin._processes_holding(path) == [777]

    def test_lsof_problems_fall_back_to_the_lock_probe(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = create_old_database(tmp_path / "old.db")

        def missing(*_a: Any, **_k: Any) -> Any:
            raise FileNotFoundError("lsof")

        monkeypatch.setattr(subprocess, "run", missing)
        assert admin._processes_holding(path) is None
        assert admin._database_in_use(path) is None  # nobody holds it: no refusal


# --------------------------------------------------------------------------------------
# db-reset-dev: the move and the fresh schema
# --------------------------------------------------------------------------------------


class TestDbResetDevMove:
    async def test_force_moves_the_database_and_creates_a_fresh_schema(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "agentboard.db", agents=3)
        original = _digest(path)
        code, out, err = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", "--force", capsys=capsys
        )
        assert code == admin.EXIT_OK
        backups = _backups(tmp_path, "agentboard.db")
        assert len(backups) == 1
        backup = backups[0]
        assert BACKUP_RE.search(backup.name)
        # Nothing was lost: the backup IS the old database, rows and all.
        assert _digest(backup) == original
        connection = sqlite3.connect(backup)
        assert connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 3  # noqa: PLR2004
        connection.close()
        # The live file is a fresh, current schema with no rows.
        assert await _drift_of_file(path) == set()
        connection = sqlite3.connect(path)
        assert connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 0
        connection.close()
        # What it did is printed (stdout), the database on stderr.
        assert f"moved: {path} -> {backup}" in out
        assert f"created: fresh schema in {path}" in out
        assert "schema OK" in out
        assert f"database: {path.resolve()}" in err

    async def test_an_empty_old_database_needs_no_force(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "agentboard.db")  # no agents, no queues
        code, _, _ = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", capsys=capsys
        )
        assert code == 0
        assert len(_backups(tmp_path, "agentboard.db")) == 1
        assert await _drift_of_file(path) == set()

    async def test_wal_and_shm_move_with_the_database_under_the_backup_name(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "agentboard.db")
        Path(f"{path}-wal").write_bytes(b"")
        Path(f"{path}-shm").write_bytes(b"\0" * 32)
        code, out, _ = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", capsys=capsys
        )
        assert code == 0
        (backup,) = _backups(tmp_path, "agentboard.db")
        assert Path(f"{backup}-wal").exists()
        assert Path(f"{backup}-shm").read_bytes() == b"\0" * 32
        assert out.count("moved:") == 3  # noqa: PLR2004
        # The live database carries no leftovers of the old one.
        assert await _drift_of_file(path) == set()

    async def test_a_missing_file_just_gets_a_fresh_schema_without_a_backup(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = tmp_path / "agentboard.db"
        code, out, _ = await _run(
            settings_factory(database_url=_url(path)), "db-reset-dev", capsys=capsys
        )
        assert code == 0
        assert "nothing to back up" in out
        assert _backups(tmp_path, "agentboard.db") == []
        assert await _drift_of_file(path) == set()

    async def test_repeated_resets_never_overwrite_a_backup(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "agentboard.db", agents=1)
        settings = settings_factory(database_url=_url(path))
        assert (await _run(settings, "db-reset-dev", "--force", capsys=capsys))[0] == 0
        first = {p: _digest(p) for p in _backups(tmp_path, "agentboard.db")}
        assert (await _run(settings, "db-reset-dev", capsys=capsys))[0] == 0  # empty now
        second = {p: _digest(p) for p in _backups(tmp_path, "agentboard.db")}
        assert len(second) == 2  # noqa: PLR2004
        for backup, digest in first.items():
            assert second[backup] == digest  # the first backup is untouched

    async def test_the_reset_database_is_usable_by_the_admin_cli(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_old_database(tmp_path / "agentboard.db", agents=1)
        settings = settings_factory(database_url=_url(path))
        assert (await _run(settings, "db-reset-dev", "--force", capsys=capsys))[0] == 0
        engine = create_async_engine(_url(path))
        try:
            async with engine.connect() as connection:
                await connection.execute(
                    sa.text(
                        "INSERT INTO users (id, email, disabled, created_at) VALUES "
                        "('u', 'n@example.test', 0, '2026-10-01 00:00:00')"
                    )
                )
                await connection.execute(
                    sa.text(
                        "INSERT INTO agents (id, user_id, name, disabled, disabled_at, "
                        "created_at) VALUES ('a', 'u', 'n', 0, NULL, '2026-10-01 00:00:00')"
                    )
                )
                await connection.commit()
        finally:
            await engine.dispose()

    async def test_the_reset_is_audited_without_secrets(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = create_old_database(tmp_path / "agentboard.db", agents=1)
        with caplog.at_level("WARNING"):
            await _run(
                settings_factory(database_url=_url(path)), "db-reset-dev", "--force", capsys=capsys
            )
        (record,) = (r for r in caplog.records if r.getMessage() == "admin.db_reset_dev")
        assert record.levelname == "WARNING"
        assert record.operator == "ops-user"  # type: ignore[attr-defined]
        assert record.agents == 1  # type: ignore[attr-defined]
        assert str(path) in record.database  # type: ignore[attr-defined]


def test_backup_names_get_a_counter_when_taken(tmp_path: Path) -> None:
    path = tmp_path / "agentboard.db"
    first = admin._backup_paths(path, "20261001T000000Z")
    assert first.name == "agentboard.db.bak-20261001T000000Z"
    first.write_bytes(b"x")
    second = admin._backup_paths(path, "20261001T000000Z")
    assert second.name == "agentboard.db.bak-20261001T000000Z-2"
    second.write_bytes(b"x")
    assert admin._backup_paths(path, "20261001T000000Z").name.endswith("-3")


async def test_agent_commands_on_a_stale_database_point_at_db_check(
    tmp_path: Path, settings_factory: SettingsFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    """`list-agents` on the v1.0 file used to end in a bare SQL error (T-128)."""
    path = create_old_database(tmp_path / "old.db", agents=1)
    engine = create_async_engine(_url(path))
    try:
        from sqlalchemy.ext.asyncio import async_sessionmaker

        code = await admin.run(
            ["list-agents"],
            sessionmaker=async_sessionmaker(bind=engine),
            out=io.StringIO(),
            settings=settings_factory(database_url=_url(path)),
        )
    finally:
        await engine.dispose()
    assert code == admin.EXIT_ERROR
    err = capsys.readouterr().err
    assert "no such column" in err
    assert "db-check" in err
    assert "db-reset-dev" in err


class TestPre18Database:
    """§18.6 acceptance: a database from before WP-ACCOUNTS is refused and `db-reset-dev --force`
    recovers it (the old rows stay in the timestamped backup)."""

    async def test_db_check_lists_the_account_drift(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_pre_18_database(tmp_path / "agentboard.db", agents=2)
        code, out, err = await _run(
            settings_factory(database_url=_url(path)), "db-check", capsys=capsys
        )
        assert code == 1
        assert out.splitlines()[0] == f"schema drift: {len(PRE_18_DRIFT_T236)} difference(s)"
        assert "users: table is missing from the database" in out
        assert "agents.user_id: column is missing from the database" in out
        assert "db-reset-dev" in err

    async def test_reset_needs_force_then_recovers_and_keeps_a_backup(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = create_pre_18_database(tmp_path / "agentboard.db", agents=2)
        settings = settings_factory(database_url=_url(path))
        code, _, err = await _run(settings, "db-reset-dev", capsys=capsys)
        assert code == 1
        assert "2 agent(s)" in err
        assert "--force" in err
        code, out, _ = await _run(settings, "db-reset-dev", "--force", capsys=capsys)
        assert code == 0
        assert "schema OK" in out
        assert (await _run(settings, "db-check", capsys=capsys))[0] == 0
        backup = _backups(tmp_path, "agentboard.db")[0]
        connection = sqlite3.connect(backup)
        try:
            assert connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 2  # noqa: PLR2004
        finally:
            connection.close()

    async def test_a_database_holding_only_users_is_not_treated_as_empty(
        self,
        tmp_path: Path,
        settings_factory: SettingsFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The guard counts accounts too: a current-schema database with users but no agents or
        queues must still need `--force` (otherwise a plain reset would discard the accounts)."""
        path = tmp_path / "agentboard.db"
        settings = settings_factory(database_url=_url(path))
        assert (await _run(settings, "db-reset-dev", capsys=capsys))[0] == 0  # creates it
        connection = sqlite3.connect(path)
        connection.execute(
            "INSERT INTO users (id, email, disabled, created_at) "
            "VALUES ('u', 'only@example.test', 0, '2026-10-01 00:00:00')"
        )
        connection.commit()
        connection.close()
        code, _, err = await _run(settings, "db-reset-dev", capsys=capsys)
        assert code == 1
        assert "1 user(s)" in err
