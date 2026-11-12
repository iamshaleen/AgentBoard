"""Bounded local expiry, repeat scheduling, and fail-closed restore startup."""

# ruff: noqa: F811

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

import agents_collective.app as app_module
from agents_collective.admin import EXIT_OK, EXIT_UNREACHABLE, main
from agents_collective.audit_checkpoint_codec import sha256
from agents_collective.audit_sinks import TestFileCheckpointSink
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import (
    A2ATask,
    Audit,
    AuditCheckpointDelivery,
    ConsoleSession,
    PrivacyExport,
)
from agents_collective.services.audit_checkpoint_service import (
    CheckpointTrust,
    publish_once,
    verify_chain,
)
from agents_collective.services.restore_service import RestoreGateError
from agents_collective.services.retention_service import sweep_batch
from tests_collective.test_a2a_service import exchange, request  # noqa: F401
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401


async def test_a2a_exact_cutoff_and_replay_with_sweep_in_flight(
    exchange: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agents_collective.services import messaging_service

    x = exchange
    retry = request(x, message_id=str(uuid4()))
    future = request(x)
    expired = await x.handler.on_message_send(retry, x.a)
    surviving = await x.handler.on_message_send(future, x.a)
    cutoff = utcnow()
    async with x.w.h.factory.begin() as db:
        await db.execute(update(A2ATask).where(A2ATask.id == expired.id).values(expires_at=cutoff))
        await db.execute(
            update(A2ATask)
            .where(A2ATask.id == surviving.id)
            .values(
                expires_at=cutoff + timedelta(microseconds=1),
            )
        )
    monkeypatch.setattr(messaging_service, "utcnow", lambda: cutoff)
    async with x.w.h.factory.begin() as db:
        assert (await sweep_batch(db, cutoff - timedelta(microseconds=1)))["a2a_expired"] == 0
        assert (await sweep_batch(db, cutoff))["a2a_expired"] == 1
        started = asyncio.Event()

        async def replay() -> Any:
            started.set()
            return await x.handler.on_message_send(retry, x.a)

        contender = asyncio.create_task(replay(), name="test-retention-replay")
        await asyncio.wait_for(started.wait(), 5)
        assert not contender.done()
    renewed = await asyncio.wait_for(contender, 5)
    assert renewed.id != expired.id
    assert (await x.handler.on_message_send(retry, x.a)).id == renewed.id
    async with x.w.h.factory.begin() as db:
        assert await db.get(A2ATask, expired.id) is None
        assert await db.get(A2ATask, surviving.id) is not None
        assert await sweep_batch(db, cutoff) == {"a2a_expired": 0, "exports_expired": 0}
        assert (
            len(
                (
                    await db.scalars(select(Audit).where(Audit.action == "system.retention_sweep"))
                ).all()
            )
            == 1
        )


async def test_export_cutoff_matches_operator_and_auth_cleanup(workspace_app: Any) -> None:
    from agents_collective.services.privacy_service import cleanup_exports

    app, (first, second) = workspace_app
    cutoff = utcnow()
    async with app.state.sessionmaker.begin() as db:
        for owner, export_id, offset in ((first, "exact", 0), (second, "later", 1)):
            session_id = await db.scalar(
                select(ConsoleSession.id).where(ConsoleSession.user_id == owner.user_id)
            )
            db.add(
                PrivacyExport(
                    id=export_id,
                    user_id=owner.user_id,
                    session_id=session_id,
                    expires_at=cutoff + timedelta(microseconds=offset),
                    ciphertext=b"test",
                )
            )
    async with app.state.sessionmaker.begin() as db:
        assert await cleanup_exports(db, cutoff - timedelta(microseconds=1)) == 0
        assert await sweep_batch(db, cutoff) == {"a2a_expired": 0, "exports_expired": 1}
    async with app.state.sessionmaker.begin() as db:
        assert await cleanup_exports(db, cutoff) == 0
        assert await cleanup_exports(db, cutoff + timedelta(microseconds=1)) == 1


def test_operator_cli_requires_explicit_local_configuration(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path / 'retention.db'}"
    monkeypatch.setenv("COLLECTIVE_DATABASE_URL", url)
    assert main(["db-upgrade"]) == EXIT_OK
    assert main(["retention-sweep"]) == EXIT_UNREACHABLE
    monkeypatch.setenv("COLLECTIVE_ENV", "dev")
    monkeypatch.setenv("COLLECTIVE_RETENTION_DATABASE_URL", url)
    capsys.readouterr()
    assert main(["retention-sweep"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"a2a_expired": 0, "exports_expired": 0}


async def test_restore_refuses_stale_receipt_tampering_and_pending_suppression(  # noqa: PLR0915
    isolated_auth_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory = async_sessionmaker(engine)
    signer = Ed25519PrivateKey.generate()
    trust = CheckpointTrust("restore-test", signer.public_key())
    sink_dir = tmp_path / "sink"
    sink = TestFileCheckpointSink(sink_dir)
    for _ in range(2):
        async with factory.begin() as db:
            db.add(Audit(id=str(uuid4()), at=utcnow(), action="task.get"))
        assert await publish_once(factory, sink, trust, signer) == "test_verified"
    head = await verify_chain(factory, sink, trust)
    assert head is not None
    pin = tmp_path / "pin"
    pin.write_text(head.model_dump_json())
    key = tmp_path / "public.pem"
    key.write_bytes(trust.key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    journal = tmp_path / "journal"
    cleared = json.dumps({"version": 1, "head": head.model_dump(), "entries": []}).encode()
    journal.write_bytes(cleared)
    settings = CollectiveSettings(
        _env_file=None,
        restore_gate_enabled=True,
        restore_checkpoint_key_id=trust.key_id,
        restore_checkpoint_public_key_file=str(key),
        restore_checkpoint_pin_file=str(pin),
        restore_checkpoint_test_dir=str(sink_dir),
        restore_suppression_journal_file=str(journal),
        restore_suppression_journal_sha256=sha256(cleared),
    )
    monkeypatch.setattr(app_module, "build_engine", lambda _: engine)
    started = []

    @asynccontextmanager
    async def observe_oauth(_: object) -> Any:
        started.append(True)
        yield

    monkeypatch.setattr(app_module, "oauth_lifespan", observe_oauth)

    async def refused(expected: str) -> None:
        app = app_module.create_app(settings)
        with pytest.raises(RestoreGateError, match=expected):
            async with app.router.lifespan_context(app):
                pytest.fail("restore gate allowed startup")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            assert (await client.get("/healthz")).status_code == HTTPStatus.SERVICE_UNAVAILABLE

    # The second receipt is absent from the simulated older backup.
    async with factory.begin() as db:
        await db.execute(
            update(AuditCheckpointDelivery)
            .where(AuditCheckpointDelivery.first_sequence == head.last)
            .values(state="pending")
        )
    await refused("audit verification failed")
    async with factory.begin() as db:
        await db.execute(
            update(AuditCheckpointDelivery)
            .where(AuditCheckpointDelivery.first_sequence == head.last)
            .values(state="verified")
        )

    journal.write_bytes(cleared + b" ")
    await refused("independent digest")
    pending = json.dumps(
        {"version": 1, "head": head.model_dump(), "entries": [str(uuid4())]}
    ).encode()
    journal.write_bytes(pending)
    settings.restore_suppression_journal_sha256 = sha256(pending)
    await refused("suppression replay is required")
    journal.unlink()
    await refused("trust inputs")
    assert started == []

    journal.write_bytes(cleared)
    settings.restore_suppression_journal_sha256 = sha256(cleared)
    async with factory.begin() as db:
        db.add(Audit(id=str(uuid4()), at=utcnow(), action="task.get"))
    pinned = CheckpointTrust(trust.key_id, trust.key, head)
    assert await verify_chain(factory, sink, pinned) == head
    await refused("audit verification failed")
    assert started == []

    assert await publish_once(factory, sink, pinned, signer) == "test_verified"
    advanced = await verify_chain(factory, sink, pinned)
    assert advanced is not None and advanced.last == head.last + 1
    pin.write_text(advanced.model_dump_json())
    cleared = json.dumps({"version": 1, "head": advanced.model_dump(), "entries": []}).encode()
    journal.write_bytes(cleared)
    settings.restore_suppression_journal_sha256 = sha256(cleared)
    for _ in range(2):
        app = app_module.create_app(settings)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as client,
        ):
            assert (await client.get("/readyz")).status_code == HTTPStatus.OK
        assert not app.state.restore_gate_passed
    assert started == [True, True]
