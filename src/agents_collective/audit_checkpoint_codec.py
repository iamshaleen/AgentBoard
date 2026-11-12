"""Version 1 checkpoint encoding and trust checks."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Literal

from cryptography.exceptions import InvalidSignature
from pydantic import BaseModel, ConfigDict, Field, ValidationError

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )

MAX_BATCH = 256
MAX_PAYLOAD = 4096
SIGN_DOMAIN = b"collective-audit-checkpoint-v1\0"
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Epoch = Annotated[str, Field(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]
KeyID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
SequenceNo = Annotated[int, Field(ge=0, le=2**63 - 1)]


class CheckpointIntegrityError(RuntimeError):
    """Checkpoint bytes, metadata or history failed a trust check."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class CheckpointHeader(_Strict):
    encoding: Literal[1] = 1
    schema_revision: Literal["0016"] = "0016"
    epoch: Epoch
    baseline_through: SequenceNo
    first: SequenceNo
    last: SequenceNo
    count: int = Field(ge=1, le=MAX_BATCH)
    root: Digest
    previous: Digest | None
    key_id: KeyID
    at: str = Field(min_length=27, max_length=27)


class _SignedCheckpoint(_Strict):
    checkpoint: CheckpointHeader
    signature: str = Field(pattern=r"^[0-9a-f]{128}$")


class CheckpointPin(_Strict):
    epoch: Epoch
    last: SequenceNo
    digest: Digest
    sink_identity: str | None = Field(default=None, pattern=r"^s3:[0-9a-f]{64}$")
    object_key: str | None = Field(default=None, max_length=256)
    version: str | None = Field(default=None, max_length=1024)


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def read_utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None and utc_text(parsed) == value:
            return parsed
    except (ValueError, OverflowError):
        pass
    raise CheckpointIntegrityError("invalid checkpoint timestamp")


def object_key(epoch: str, first: int) -> str:
    return f"{epoch}/{first:019d}.checkpoint"


def sign(header: CheckpointHeader, key: Ed25519PrivateKey) -> bytes:
    body = header.model_dump()
    return canonical(
        {"checkpoint": body, "signature": key.sign(SIGN_DOMAIN + canonical(body)).hex()}
    )


def verify(payload: bytes, key_id: str, key: Ed25519PublicKey) -> CheckpointHeader:
    try:
        if len(payload) > MAX_PAYLOAD:
            raise CheckpointIntegrityError("checkpoint payload exceeds limit")
        signed = _SignedCheckpoint.model_validate_json(payload)
        header = signed.checkpoint
        if (
            canonical(signed.model_dump()) != payload
            or header.key_id != key_id
            or header.first < 1
            or header.last - header.first + 1 != header.count
        ):
            raise CheckpointIntegrityError("invalid checkpoint encoding")
        key.verify(bytes.fromhex(signed.signature), SIGN_DOMAIN + canonical(header.model_dump()))
        read_utc(header.at)
    except (InvalidSignature, ValidationError, ValueError):
        raise CheckpointIntegrityError("checkpoint signature or format is invalid") from None
    return header
