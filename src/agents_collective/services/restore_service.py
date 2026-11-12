"""Read-only startup gate for a disposable restore and independent trust inputs."""

from __future__ import annotations

import asyncio
import hmac
from pathlib import Path
from typing import Literal

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.audit_checkpoint_codec import (
    CheckpointIntegrityError,
    CheckpointPin,
    Digest,
    Epoch,
    KeyID,
    sha256,
)
from agents_collective.audit_sinks import TestFileCheckpointSink
from agents_collective.checkpoint_config import _read
from agents_collective.config import CollectiveSettings
from agents_collective.services.audit_checkpoint_service import CheckpointTrust, verify_chain


class RestoreGateError(RuntimeError):
    """The restored database has not passed local verification."""


class _SuppressionJournal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1]
    head: CheckpointPin
    entries: list[Epoch] = Field(max_length=256)


def _inputs(settings: CollectiveSettings) -> tuple[TestFileCheckpointSink, CheckpointTrust]:
    if settings.env != "dev":
        raise RestoreGateError("restore verification is limited to disposable development")
    if not all(
        (
            settings.restore_checkpoint_key_id,
            settings.restore_checkpoint_public_key_file,
            settings.restore_checkpoint_pin_file,
            settings.restore_checkpoint_test_dir,
            settings.restore_suppression_journal_file,
            settings.restore_suppression_journal_sha256,
        )
    ):
        raise RestoreGateError("independent restore inputs are incomplete")
    pin = CheckpointPin.model_validate_json(_read(Path(settings.restore_checkpoint_pin_file)))
    key_id = TypeAdapter[KeyID](KeyID).validate_python(settings.restore_checkpoint_key_id)
    key = load_pem_public_key(_read(Path(settings.restore_checkpoint_public_key_file)))
    if not isinstance(key, Ed25519PublicKey) or pin.last < 1:
        raise RestoreGateError("independent checkpoint trust is invalid")
    journal_bytes = _read(Path(settings.restore_suppression_journal_file))
    expected = TypeAdapter[Digest](Digest).validate_python(
        settings.restore_suppression_journal_sha256
    )
    if not hmac.compare_digest(sha256(journal_bytes), expected):
        raise RestoreGateError("suppression journal does not match its independent digest")
    journal = _SuppressionJournal.model_validate_json(journal_bytes)
    if journal.head != pin:
        raise RestoreGateError("suppression journal is bound to a different audit head")
    # Current code cannot safely apply suppression or enforce erased-identity refusal.
    if journal.entries:
        raise RestoreGateError("suppression replay is required before serving traffic")
    return (
        TestFileCheckpointSink(Path(settings.restore_checkpoint_test_dir)),
        CheckpointTrust(key_id, key, pin),
    )


async def verify_restore(engine: AsyncEngine, settings: CollectiveSettings) -> None:
    try:
        async with asyncio.timeout(15):
            sink, trust = await asyncio.to_thread(_inputs, settings)
            head = await verify_chain(
                async_sessionmaker(engine), sink, trust, require_exact_tail=True
            )
            if head != trust.pin:
                raise RestoreGateError("restored audit head differs from the independent pin")
    except (CheckpointIntegrityError, OSError, SQLAlchemyError, ValueError):
        raise RestoreGateError("restore trust inputs or audit verification failed") from None
