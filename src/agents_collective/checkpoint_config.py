"""Independent operator configuration for checkpoint workers and verifiers."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key
from pydantic import TypeAdapter
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker

from agents_collective.audit_checkpoint_codec import (
    CheckpointIntegrityError,
    CheckpointPin,
    KeyID,
    sha256,
)
from agents_collective.audit_s3_sink import S3ObjectLockSink
from agents_collective.audit_sinks import CheckpointSink, TestFileCheckpointSink
from agents_collective.db import build_engine_from_url
from agents_collective.services.audit_checkpoint_service import (
    CheckpointTrust,
    _validate_pin,
    checkpoint_status,
    publish_once,
    verify_chain,
    verify_external_chain,
)

_PREFIX = "COLLECTIVE_CHECKPOINT_"
_PRIVATE_MODE = 0o600
_MAX_CONFIG_BYTES = 4096


def _required(name: str) -> str:
    value = os.environ.get(_PREFIX + name)
    if not value:
        raise CheckpointIntegrityError("checkpoint configuration is incomplete")
    return value


def _read(path: Path, *, private: bool = False) -> bytes:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as source:
        mode = os.fstat(source.fileno()).st_mode
        if not stat.S_ISREG(mode) or (private and stat.S_IMODE(mode) != _PRIVATE_MODE):
            raise CheckpointIntegrityError("checkpoint file permissions are invalid")
        data = source.read(_MAX_CONFIG_BYTES + 1)
    if len(data) > _MAX_CONFIG_BYTES:
        raise CheckpointIntegrityError("checkpoint configuration file is too large")
    return data


def _trust() -> CheckpointTrust:
    key_id: str = TypeAdapter[KeyID](KeyID).validate_python(_required("KEY_ID"))
    key = load_pem_public_key(_read(Path(_required("PUBLIC_KEY_FILE"))))
    if not isinstance(key, Ed25519PublicKey):
        raise CheckpointIntegrityError("checkpoint verifier requires an Ed25519 key")
    pin_path = os.environ.get(_PREFIX + "PIN_FILE")
    pin = CheckpointPin.model_validate_json(_read(Path(pin_path))) if pin_path else None
    return CheckpointTrust(key_id, key, pin)


def _production_sink(*, writing: bool) -> S3ObjectLockSink:
    bucket = _required("S3_BUCKET")
    region = _required("S3_REGION")
    prefix = _required("S3_PREFIX")
    owner = _required("S3_EXPECTED_OWNER")
    writer = _required("S3_WRITER_PROFILE")
    verifier = _required("S3_VERIFIER_PROFILE")
    if writer == verifier:
        raise CheckpointIntegrityError("checkpoint writer and verifier profiles must differ")
    evidence = _read(Path(_required("S3_POLICY_EVIDENCE_FILE")))
    if sha256(evidence) != _required("S3_POLICY_EVIDENCE_SHA256"):
        raise CheckpointIntegrityError("checkpoint bucket policy evidence digest differs")
    destination = {
        "bucket": bucket,
        "region": region,
        "prefix": prefix,
        "expected_owner": owner,
        "writer_profile": writer,
        "verifier_profile": verifier,
    }
    attestations = {
        "general_purpose_bucket",
        "separate_writer_and_verifier_principals",
        "conditional_put_only",
        "delete_and_delete_markers_denied",
        "retention_bypass_denied",
        "unapproved_writers_denied",
    }
    policy = json.loads(evidence)
    if (
        not isinstance(policy, dict)
        or policy.keys() != destination.keys() | attestations
        or any(policy[name] != value for name, value in destination.items())
        or any(policy[name] is not True for name in attestations)
    ):
        raise CheckpointIntegrityError("checkpoint bucket policy evidence differs")
    try:
        import boto3
        from botocore.config import Config
        from botocore.exceptions import BotoCoreError
    except ImportError:
        raise CheckpointIntegrityError("S3 checkpoint SDK is unavailable") from None
    try:
        client = boto3.Session(profile_name=writer if writing else verifier).client(
            "s3",
            region_name=region,
            use_ssl=True,
            verify=True,
            config=Config(
                ignore_configured_endpoint_urls=True,
                use_fips_endpoint=False,
                use_dualstack_endpoint=False,
                account_id_endpoint_mode="disabled",
                connect_timeout=3,
                read_timeout=5,
                retries={"total_max_attempts": 1},
                s3={"addressing_style": "virtual", "use_accelerate_endpoint": False},
            ),
        )
    except BotoCoreError:
        raise CheckpointIntegrityError("checkpoint SDK configuration failed") from None
    return S3ObjectLockSink(
        client, bucket=bucket, prefix=prefix, expected_owner=owner, region=region
    )


def _signer() -> Ed25519PrivateKey:
    signer = load_pem_private_key(
        _read(Path(_required("SIGNING_KEY_FILE")), private=True), password=None
    )
    if not isinstance(signer, Ed25519PrivateKey):
        raise CheckpointIntegrityError("checkpoint signer requires an Ed25519 key")
    return signer


async def checkpoint_command(command: str, *, external_only: bool = False) -> dict[str, object]:
    mode = os.environ.get("COLLECTIVE_AUDIT_CHECKPOINT_SINK", "disabled")
    if mode == "disabled":
        return {"status": "disabled"}
    production = mode == "s3"
    if not production and (mode != "test_file" or os.environ.get("COLLECTIVE_ENV") != "dev"):
        raise CheckpointIntegrityError("simulated checkpoint sink requires explicit dev mode")
    writing = command == "checkpoint-run" and not external_only
    status_only = command == "checkpoint-status" and not external_only
    if command not in {"checkpoint-run", "checkpoint-verify", "checkpoint-status"}:
        raise CheckpointIntegrityError("invalid checkpoint command")

    if status_only:
        return await _database_command(command, production)
    trust = _trust()
    signer = _signer() if writing else None
    sink: CheckpointSink
    if production:
        if trust.pin is None:
            raise CheckpointIntegrityError("production checkpoint requires an independent pin")
        provider = await asyncio.to_thread(_production_sink, writing=writing)
        _validate_pin(provider, trust.pin)
        sink = provider
    else:
        sink = TestFileCheckpointSink(Path(_required("TEST_DIR")))
    if external_only:
        if production:
            await provider.preflight()
        external_head = await verify_external_chain(sink, trust)
        return {
            "status": "s3_verified" if production else "test_verified",
            "head": external_head.model_dump(exclude_none=True),
            "independent_pin_checked": True,
        }
    return await _database_command(command, production, sink, trust, signer)


async def _database_command(
    command: str,
    production: bool,
    sink: CheckpointSink | None = None,
    trust: CheckpointTrust | None = None,
    signer: Ed25519PrivateKey | None = None,
) -> dict[str, object]:
    database_url = _required("DATABASE_URL")
    url = make_url(database_url)
    sqlite_test = not production and url.drivername == "sqlite+aiosqlite"
    worker_database = (
        url.drivername == "postgresql+asyncpg"
        and url.username == "collective_checkpoint"
        and (production or url.host in {"127.0.0.1", "::1", "localhost"})
    )
    if not (sqlite_test or worker_database):
        raise CheckpointIntegrityError("checkpoint command requires a separate worker database")
    engine = build_engine_from_url(database_url)
    try:
        if worker_database:
            async with engine.connect() as db:
                role = await db.exec_driver_sql("SELECT session_user, current_user")
                if tuple(role.one()) != ("collective_checkpoint", "collective_checkpoint"):
                    raise CheckpointIntegrityError("checkpoint worker database role is invalid")
        factory = async_sessionmaker(engine)
        if command == "checkpoint-status":
            return await checkpoint_status(factory)
        if sink is None or trust is None:
            raise CheckpointIntegrityError("checkpoint sink and trust are required")
        if isinstance(sink, S3ObjectLockSink):
            await sink.preflight()
        if command == "checkpoint-verify":
            head = await verify_chain(factory, sink, trust)
            label = "s3" if production else "test"
            return {
                "status": f"{label}_verified" if head is not None else f"{label}_unverified",
                "head": head.model_dump(exclude_none=True) if head is not None else None,
                "independent_pin_checked": trust.pin is not None,
            }
        if signer is None:
            raise CheckpointIntegrityError("checkpoint signing key is required")
        return {"status": await publish_once(factory, sink, trust, signer)}
    finally:
        await engine.dispose()
