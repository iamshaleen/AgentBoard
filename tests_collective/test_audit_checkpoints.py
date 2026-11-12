"""Checkpoint publication, retry fencing and independent read-back checks."""

from __future__ import annotations

# ruff: noqa: PLR2004
import asyncio
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)
from sqlalchemy import Connection, inspect, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.admin import EXIT_OK, EXIT_UNREACHABLE, main
from agents_collective.audit_checkpoint_codec import (
    CheckpointHeader,
    CheckpointIntegrityError,
    object_key,
    sha256,
    sign,
    verify,
)
from agents_collective.audit_sinks import StoredCheckpoint, TestFileCheckpointSink
from agents_collective.db import utcnow
from agents_collective.migrations import alembic_config, upgrade_to_head_async
from agents_collective.models import Audit, AuditCheckpoint, AuditCheckpointDelivery
from agents_collective.services.audit_checkpoint_service import (
    CheckpointTrust,
    checkpoint_status,
    publish_once,
    verify_chain,
    verify_external_chain,
)


class FakeSink:
    test_only = True
    identity = "test_file"

    def __init__(self) -> None:
        self.objects: dict[str, StoredCheckpoint] = {}
        self.attempts: list[bytes] = []
        self.fault: str | None = None
        self.read_error = False
        self.started, self.release = asyncio.Event(), asyncio.Event()

    async def create(self, key: str, payload: bytes, retention_until: Any) -> str:
        self.attempts.append(payload)
        fault, self.fault = self.fault, None
        if fault == "before":
            raise TimeoutError
        if fault == "pause":
            self.started.set()
            await self.release.wait()
        self.objects.setdefault(
            key, StoredCheckpoint(key, sha256(payload), payload, retention_until)
        )
        if fault == "read":
            self.read_error = True
        if fault == "after":
            raise TimeoutError
        if fault == "crash":
            raise asyncio.CancelledError
        return self.objects[key].version

    async def read(self, key: str) -> StoredCheckpoint | None:
        if self.read_error:
            self.read_error = False
            raise OSError("simulated read outage")
        return self.objects.get(key)

    async def discover_version(self, key: str) -> str | None:
        stored = self.objects.get(key)
        return stored.version if stored is not None else None

    async def read_version(self, key: str, version: str) -> StoredCheckpoint:
        stored = await self.read(key)
        if stored is None or stored.version != version:
            raise CheckpointIntegrityError("checkpoint version is missing")
        return stored


@pytest.fixture
def signing() -> tuple[CheckpointTrust, Ed25519PrivateKey]:
    key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    return CheckpointTrust("test-key", key.public_key()), key


@pytest.fixture
async def queue(isolated_auth_engine: AsyncEngine) -> async_sessionmaker[Any]:
    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    async with factory.begin() as db:
        db.add_all(
            [
                Audit(
                    id=f"audit-{number}",
                    at=utcnow(),
                    action="task.get",
                    origin="console",
                    outcome="success",
                    actor_user="private-id",
                    detail={"text": "private content"},
                )
                for number in range(3)
            ]
        )
    return factory


def test_canonical_checkpoint_vector(signing: tuple[CheckpointTrust, Ed25519PrivateKey]) -> None:
    trust, signer = signing
    header = CheckpointHeader(
        epoch="11111111-1111-1111-1111-111111111111",
        baseline_through=0,
        first=1,
        last=1,
        count=1,
        root="a" * 64,
        previous=None,
        key_id=trust.key_id,
        at="2026-11-12T00:00:00.000000Z",
    )
    payload = sign(header, signer)
    assert sha256(payload) == "42fa77fd4791c2437f639c66e846cb7b3ef93ca44f8f7fef8eac1fcb398f7ffe"
    assert verify(payload, trust.key_id, trust.key) == header
    for damaged in (payload + b" ", payload.replace(b'"count":1', b'"count":2')):
        with pytest.raises(CheckpointIntegrityError):
            verify(damaged, trust.key_id, trust.key)
    with pytest.raises(CheckpointIntegrityError):
        verify(payload, trust.key_id, Ed25519PrivateKey.generate().public_key())


@pytest.mark.parametrize("fault", ["before", "after", "read", "crash"])
async def test_retry_keeps_frozen_bytes(
    queue: async_sessionmaker[Any], signing: tuple[CheckpointTrust, Ed25519PrivateKey], fault: str
) -> None:
    trust, signer = signing
    sink = FakeSink()
    sink.fault = fault
    if fault == "crash":
        with pytest.raises(asyncio.CancelledError):
            await publish_once(queue, sink, trust, signer, limit=2)
    else:
        expected = "test_retry_pending" if fault in {"before", "read"} else "test_verified"
        assert await publish_once(queue, sink, trust, signer, limit=2) == expected
    frozen = sink.attempts[0]
    assert b"private" not in frozen and b"actor" not in frozen and b"task.get" not in frozen
    async with queue.begin() as db:
        delivery = await db.get(AuditCheckpointDelivery, 1)
        batch = await db.get(AuditCheckpoint, 1)
        assert batch is not None and batch.payload == frozen
        assert delivery is not None and delivery.attempts == 1
        if fault in {"before", "read"}:
            assert delivery.retry_at is not None and delivery.error_code == "sink_unavailable"
            assert delivery.state == ("pending" if fault == "before" else "published_unverified")
            delivery.retry_at = utcnow() - timedelta(seconds=1)
        if fault == "crash":
            assert delivery.lease_until is not None
            delivery.lease_until = utcnow() - timedelta(seconds=1)
    if fault != "after":
        assert await publish_once(queue, sink, trust, signer, limit=1) == "test_verified"
        assert sink.attempts == ([frozen, frozen] if fault == "before" else [frozen])
    assert await publish_once(queue, sink, trust, signer, limit=1) == "test_verified"
    head = await verify_chain(queue, sink, trust)
    assert head is not None and head.last == 3
    status = await checkpoint_status(queue)
    assert status["status"] == "test_verified" and status["backlog"] == 0


async def test_two_workers_and_expired_lease(
    queue: async_sessionmaker[Any], signing: tuple[CheckpointTrust, Ed25519PrivateKey]
) -> None:
    trust, signer = signing
    sink = FakeSink()
    sink.fault = "pause"
    first = asyncio.create_task(publish_once(queue, sink, trust, signer))
    try:
        await asyncio.wait_for(sink.started.wait(), 5)
        assert await publish_once(queue, sink, trust, signer) == "test_idle_or_waiting"
        async with queue.begin() as db:
            await db.execute(
                update(AuditCheckpointDelivery).values(lease_until=utcnow() - timedelta(seconds=1))
            )
        assert await publish_once(queue, sink, trust, signer, limit=1) == "test_verified"
        sink.release.set()
        assert await asyncio.wait_for(first, 5) == "test_lease_lost"
    finally:
        sink.release.set()
        if not first.done():
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
    assert sink.attempts[0] == sink.attempts[1]
    async with queue() as db:
        delivery = await db.get(AuditCheckpointDelivery, 1)
        assert delivery is not None and delivery.state == "verified" and delivery.attempts == 2


@pytest.mark.parametrize("damage", ["bytes", "retention", "key", "version"])
async def test_conflicting_or_invalid_readback_blocks_delivery(
    queue: async_sessionmaker[Any], signing: tuple[CheckpointTrust, Ed25519PrivateKey], damage: str
) -> None:
    class BrokenSink(FakeSink):
        async def read(self, key: str) -> StoredCheckpoint | None:
            stored = await super().read(key)
            if stored is None:
                return None
            return replace(
                stored,
                **{
                    "bytes": {"payload": b"changed"},
                    "retention": {"retention_until": utcnow()},
                    "key": {"key": "wrong"},
                    "version": {"version": "wrong"},
                }[damage],
            )

    trust, signer = signing
    sink = BrokenSink()
    for _ in range(2):
        with pytest.raises(CheckpointIntegrityError):
            await publish_once(queue, sink, trust, signer)
    assert len(sink.attempts) == 1
    assert (await checkpoint_status(queue))["status"] == "test_blocked"


async def test_verifier_checks_pin_missing_objects_and_projected_source(
    queue: async_sessionmaker[Any],
    signing: tuple[CheckpointTrust, Ed25519PrivateKey],
    tmp_path: Path,
) -> None:
    trust, signer = signing
    sink = TestFileCheckpointSink(tmp_path)
    assert await publish_once(queue, sink, trust, signer, limit=2) == "test_verified"
    assert await publish_once(queue, sink, trust, signer, limit=2) == "test_verified"
    head = await verify_chain(queue, sink, trust)
    assert head is not None
    pinned = replace(trust, pin=head)
    assert await verify_chain(queue, sink, pinned) == head
    assert await verify_external_chain(sink, pinned) == head
    with pytest.raises(CheckpointIntegrityError, match="independently pinned head"):
        await verify_external_chain(
            sink, replace(trust, pin=head.model_copy(update={"digest": "0" * 64}))
        )
    first_key = object_key(head.epoch, 1)
    original = await sink.read(first_key)
    assert original is not None
    await sink.create(first_key, b"replacement", original.retention_until)
    assert await sink.read(first_key) == original
    original_path = tmp_path / first_key
    saved = original_path.read_bytes()
    original_path.unlink()
    with pytest.raises(CheckpointIntegrityError):
        await verify_chain(queue, sink, pinned)
    original_path.write_bytes(saved)
    async with queue.begin() as db:
        await db.execute(update(Audit).where(Audit.id == "audit-0").values(action="task.list"))
    with pytest.raises(CheckpointIntegrityError, match="projection differs"):
        await verify_chain(queue, sink, pinned)
    async with queue.begin() as db:
        await db.execute(
            update(AuditCheckpointDelivery)
            .where(AuditCheckpointDelivery.first_sequence == 3)
            .values(state="pending")
        )
    with pytest.raises(CheckpointIntegrityError, match="pinned head"):
        await publish_once(queue, sink, pinned, signer)


def test_cli_disabled_dev_only_and_pinned_verification(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    signing: tuple[CheckpointTrust, Ed25519PrivateKey],
) -> None:
    assert main(["checkpoint-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"status": "disabled"}
    monkeypatch.setenv("COLLECTIVE_AUDIT_CHECKPOINT_SINK", "test_file")
    monkeypatch.setenv("COLLECTIVE_ENV", "prod")
    assert main(["checkpoint-status"]) == EXIT_UNREACHABLE
    capsys.readouterr()
    monkeypatch.setenv("COLLECTIVE_ENV", "dev")
    trust, signer = signing
    private, public = tmp_path / "private.pem", tmp_path / "public.pem"
    private.write_bytes(signer.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    public.write_bytes(trust.key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    url = f"sqlite+aiosqlite:///{tmp_path / 'checkpoint.db'}"
    monkeypatch.setenv("COLLECTIVE_DATABASE_URL", url)
    assert main(["db-upgrade"]) == EXIT_OK
    capsys.readouterr()
    for name, value in {
        "DATABASE_URL": url,
        "TEST_DIR": str(tmp_path / "sink"),
        "KEY_ID": trust.key_id,
        "SIGNING_KEY_FILE": str(private),
        "PUBLIC_KEY_FILE": str(public),
    }.items():
        monkeypatch.setenv(f"COLLECTIVE_CHECKPOINT_{name}", value)
    private.chmod(0o644)
    assert main(["checkpoint-run"]) == EXIT_UNREACHABLE
    capsys.readouterr()
    private.chmod(0o600)
    assert main(["checkpoint-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["status"] == "test_verified"
    monkeypatch.delenv("COLLECTIVE_CHECKPOINT_SIGNING_KEY_FILE")
    assert main(["checkpoint-verify"]) == EXIT_OK
    observed = json.loads(capsys.readouterr().out)
    assert not observed["independent_pin_checked"]
    pin = tmp_path / "pin.json"
    pin.write_text(json.dumps(observed["head"]))
    monkeypatch.setenv("COLLECTIVE_CHECKPOINT_PIN_FILE", str(pin))
    assert main(["checkpoint-verify"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["independent_pin_checked"]
    assert main(["checkpoint-status"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["last_verified"] == 1
    monkeypatch.delenv("COLLECTIVE_CHECKPOINT_DATABASE_URL")
    assert main(["checkpoint-verify", "--external-only"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["head"] == observed["head"]


async def test_0020_preserves_simulated_receipt(isolated_auth_engine: AsyncEngine) -> None:
    def previous_revision(connection: Connection) -> None:
        config = alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, "0019")
        assert "sink_identity" not in {
            col["name"] for col in inspect(connection).get_columns("ac_audit_checkpoint_delivery")
        }
        connection.execute(
            text("INSERT INTO ac_audit_checkpoints VALUES (1, 1, :digest, :payload)"),
            {"digest": sha256(b"previous"), "payload": b"previous"},
        )
        connection.execute(
            text(
                "INSERT INTO ac_audit_checkpoint_delivery "
                "(first_sequence, state, attempts, remote_version, retention_until, verified_at) "
                "VALUES (1, 'verified', 1, :version, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"version": sha256(b"previous")},
        )

    async with isolated_auth_engine.begin() as conn:
        await conn.run_sync(previous_revision)
    await upgrade_to_head_async(isolated_auth_engine)
    async with async_sessionmaker(isolated_auth_engine)() as db:
        receipt = await db.get(AuditCheckpointDelivery, 1)
        batch = await db.get(AuditCheckpoint, 1)
        assert batch is not None and batch.payload == b"previous"
        assert receipt is not None and receipt.state == "verified"
        assert receipt.sink_identity == "test_file" and receipt.retention_mode == "SIMULATED"
        assert receipt.remote_version == batch.digest and receipt.retention_until is not None
