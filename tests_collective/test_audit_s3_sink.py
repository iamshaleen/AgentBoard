"""S3 contract tests with static fake credentials and no provider calls."""

from __future__ import annotations

import io
from base64 import b64encode
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.audit_checkpoint_codec import (
    CheckpointIntegrityError,
    CheckpointPin,
    canonical,
    object_key,
)
from agents_collective.audit_s3_sink import S3ObjectLockSink
from agents_collective.audit_sinks import CheckpointCreateUncertain, TestFileCheckpointSink
from agents_collective.checkpoint_config import _production_sink
from agents_collective.db import utcnow
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import Audit, AuditCheckpoint, AuditCheckpointDelivery, AuditTail
from agents_collective.services.audit_checkpoint_service import (
    CheckpointTrust,
    publish_once,
    verify_chain,
    verify_external_chain,
)

boto3 = pytest.importorskip("boto3")
stubber_module = pytest.importorskip("botocore.stub")
response_module = pytest.importorskip("botocore.response")
exceptions = pytest.importorskip("botocore.exceptions")

KEY = "11111111-1111-1111-1111-111111111111/0000000000000000001.checkpoint"
REMOTE = "audit/checkpoints/" + KEY
BUCKET = {"Bucket": "test-contract-bucket", "ExpectedBucketOwner": "123456789012"}
VERSION = "z" * 1024
CUTOFF = datetime(2028, 1, 1, tzinfo=UTC)
PAYLOAD = b"exact frozen bytes"


@pytest.fixture
def stub() -> Any:
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="fake",
        aws_secret_access_key="fake",  # noqa: S106
    )
    sink = S3ObjectLockSink(
        client,
        bucket=BUCKET["Bucket"],
        prefix="audit/checkpoints",
        expected_owner=BUCKET["ExpectedBucketOwner"],
        region="us-east-1",
    )
    with stubber_module.Stubber(client) as aws:
        yield sink, aws, client
        aws.assert_no_pending_responses()


def _upload() -> dict[str, Any]:
    return {
        **BUCKET,
        "Key": REMOTE,
        "Body": PAYLOAD,
        "IfNoneMatch": "*",
        "ChecksumAlgorithm": "SHA256",
        "ChecksumSHA256": b64encode(sha256(PAYLOAD).digest()).decode("ascii"),
        "ObjectLockMode": "COMPLIANCE",
        "ObjectLockRetainUntilDate": CUTOFF,
    }


def _listing() -> dict[str, Any]:
    return {**BUCKET, "Prefix": REMOTE, "MaxKeys": 2}


async def test_preflight_conditional_put_and_exact_version_read(stub: Any) -> None:
    sink, aws, _ = stub
    aws.add_response("get_bucket_versioning", {"Status": "Enabled"}, BUCKET)
    aws.add_response(
        "get_object_lock_configuration",
        {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}},
        BUCKET,
    )
    aws.add_response("list_object_versions", {"IsTruncated": False}, _listing())
    aws.add_response("put_object", {"VersionId": VERSION}, _upload())
    args = {**BUCKET, "Key": REMOTE, "VersionId": VERSION}
    body = io.BytesIO(PAYLOAD)
    aws.add_response(
        "get_object",
        {
            "Body": response_module.StreamingBody(body, len(PAYLOAD)),
            "ContentLength": len(PAYLOAD),
            "VersionId": VERSION,
        },
        args,
    )
    aws.add_response(
        "get_object_retention",
        {"Retention": {"Mode": "COMPLIANCE", "RetainUntilDate": CUTOFF}},
        args,
    )
    await sink.preflight()
    assert await sink.discover_version(KEY) is None
    assert await sink.create(KEY, PAYLOAD, CUTOFF - timedelta(microseconds=1)) == VERSION
    stored = await sink.read_version(KEY, VERSION)
    assert (stored.key, stored.version, stored.payload, stored.retention_mode) == (
        KEY,
        VERSION,
        PAYLOAD,
        "COMPLIANCE",
    )
    assert stored.retention_until == CUTOFF and body.closed


@pytest.mark.parametrize(
    ("code", "status", "must_exist"),
    [
        ("ConditionalRequestConflict", 409, False),
        ("PreconditionFailed", 412, True),
        ("SlowDown", 503, False),
    ],
)
async def test_conditional_conflict_discovery(
    stub: Any, code: str, status: int, must_exist: bool
) -> None:
    sink, aws, _ = stub
    aws.add_client_error("put_object", code, http_status_code=status, expected_params=_upload())
    aws.add_response(
        "list_object_versions",
        {
            "IsTruncated": False,
            "Versions": [{"Key": REMOTE, "VersionId": VERSION, "IsLatest": True}],
        },
        _listing(),
    )
    with pytest.raises(CheckpointCreateUncertain) as exc:
        await sink.create(KEY, PAYLOAD, CUTOFF)
    assert exc.value.must_exist is must_exist
    assert await sink.discover_version(KEY) == VERSION


@pytest.mark.parametrize("committed", [False, True])
async def test_transport_timeout_discovery(
    stub: Any, committed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink, aws, client = stub

    def timeout(**_kwargs: Any) -> None:
        raise exceptions.ReadTimeoutError(endpoint_url="https://secret.invalid")

    monkeypatch.setattr(client, "put_object", timeout)
    response: dict[str, Any] = {"IsTruncated": False}
    if committed:
        response["Versions"] = [{"Key": REMOTE, "VersionId": VERSION, "IsLatest": True}]
    aws.add_response("list_object_versions", response, _listing())
    with pytest.raises(CheckpointCreateUncertain) as exc:
        await sink.create(KEY, PAYLOAD, CUTOFF)
    assert "secret" not in str(exc.value)
    assert await sink.discover_version(KEY) == (VERSION if committed else None)


@pytest.mark.parametrize(
    "response",
    [
        {"IsTruncated": True},
        {"IsTruncated": False, "DeleteMarkers": [{"Key": REMOTE}]},
        {"IsTruncated": False, "Versions": [{"Key": REMOTE}, {"Key": REMOTE}]},
        {
            "IsTruncated": False,
            "Versions": [{"Key": REMOTE, "IsLatest": True, "VersionId": "null"}],
        },
    ],
)
async def test_ambiguous_version_history_blocks(stub: Any, response: Any) -> None:
    sink, aws, _ = stub
    aws.add_response("list_object_versions", response, _listing())
    with pytest.raises(CheckpointIntegrityError, match="ambiguous"):
        await sink.discover_version(KEY)


async def test_permission_denied_does_not_mean_absent(stub: Any) -> None:
    sink, aws, _ = stub
    aws.add_client_error(
        "list_object_versions",
        "AccessDenied",
        "sensitive",
        http_status_code=403,
        expected_params=_listing(),
    )
    with pytest.raises(CheckpointIntegrityError, match="rejected") as exc:
        await sink.discover_version(KEY)
    assert "sensitive" not in str(exc.value)


@pytest.mark.parametrize("case", ["other_version", "oversize", "governance", "missing_retention"])
async def test_readback_rejects_bad_receipt_and_closes_body(stub: Any, case: str) -> None:
    sink, aws, _ = stub
    body = io.BytesIO(PAYLOAD)
    args = {**BUCKET, "Key": REMOTE, "VersionId": VERSION}
    aws.add_response(
        "get_object",
        {
            "VersionId": "wrong" if case == "other_version" else VERSION,
            "ContentLength": 4097 if case == "oversize" else len(PAYLOAD),
            "Body": response_module.StreamingBody(body, len(PAYLOAD)),
        },
        args,
    )
    if case == "governance":
        aws.add_response(
            "get_object_retention",
            {"Retention": {"Mode": "GOVERNANCE", "RetainUntilDate": CUTOFF}},
            args,
        )
    if case == "missing_retention":
        aws.add_response("get_object_retention", {}, args)
    with pytest.raises(CheckpointIntegrityError):
        await sink.read_version(KEY, VERSION)
    assert body.closed


@pytest.mark.parametrize("version", ["", "null", "é" * 513])
async def test_reject_invalid_version_without_call(stub: Any, version: str) -> None:
    sink, _, _ = stub
    with pytest.raises(CheckpointIntegrityError, match="invalid checkpoint provider version"):
        await sink.read_version(KEY, version)


@pytest.mark.parametrize(
    "case", ["resume", "wrong_bytes", "short_retention", "absent_after_412", "retry_after_412"]
)
async def test_worker_persists_exact_destination_and_version(  # noqa: PLR0915
    stub: Any, isolated_auth_engine: AsyncEngine, case: str
) -> None:
    sink, aws, _ = stub
    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    signer = Ed25519PrivateKey.generate()
    async with factory.begin() as db:
        db.add(
            Audit(id="s3-test", at=utcnow(), action="task.get", origin="console", outcome="success")
        )
        tail = await db.get(AuditTail, 1)
        assert tail is not None
        genesis = CheckpointPin(
            epoch=tail.epoch, last=0, digest="0" * 64, sink_identity=sink.identity
        )
    trust = CheckpointTrust("test-s3-key", signer.public_key(), genesis)
    key = object_key(genesis.epoch, 1)
    remote = "audit/checkpoints/" + key
    args = {**BUCKET, "Key": remote, "VersionId": VERSION}
    listing = {**BUCKET, "Prefix": remote, "MaxKeys": 2}
    upload = {
        **_upload(),
        "Key": remote,
        "Body": stubber_module.ANY,
        "ChecksumSHA256": stubber_module.ANY,
        "ObjectLockRetainUntilDate": stubber_module.ANY,
    }
    aws.add_response("list_object_versions", {"IsTruncated": False}, listing)
    if case.endswith("after_412"):
        aws.add_client_error(
            "put_object", "PreconditionFailed", http_status_code=412, expected_params=upload
        )
        if case == "retry_after_412":
            aws.add_client_error(
                "list_object_versions", "SlowDown", http_status_code=503, expected_params=listing
            )
            assert await publish_once(factory, sink, trust, signer) == "s3_retry_pending"
            async with factory.begin() as db:
                receipt = await db.get(AuditCheckpointDelivery, 1)
                assert receipt is not None and receipt.error_code == "conditional_conflict"
                receipt.retry_at = utcnow() - timedelta(seconds=1)
        aws.add_response("list_object_versions", {"IsTruncated": False}, listing)
        with pytest.raises(CheckpointIntegrityError, match="no unique version"):
            await publish_once(factory, sink, trust, signer)
        async with factory() as db:
            receipt = await db.get(AuditCheckpointDelivery, 1)
            assert receipt is not None and receipt.state == "blocked"
            assert receipt.remote_version is None and receipt.sink_identity == sink.identity
        return

    aws.add_response("put_object", {"VersionId": VERSION}, upload)
    aws.add_client_error("get_object", "SlowDown", http_status_code=503, expected_params=args)
    assert await publish_once(factory, sink, trust, signer) == "s3_retry_pending"
    async with factory.begin() as db:
        receipt = await db.get(AuditCheckpointDelivery, 1)
        batch = await db.get(AuditCheckpoint, 1)
        assert receipt is not None and batch is not None
        assert (
            receipt.state,
            receipt.sink_identity,
            receipt.remote_version,
            receipt.retention_mode,
        ) == (
            "published_unverified",
            sink.identity,
            VERSION,
            None,
        )
        receipt.retry_at = utcnow() - timedelta(seconds=1)
        payload = batch.payload
    with pytest.raises(CheckpointIntegrityError, match="different destination"):
        await publish_once(
            factory, TestFileCheckpointSink(Path(".")), replace(trust, pin=None), signer
        )

    def readback(data: bytes, horizon: datetime) -> None:
        aws.add_response(
            "get_object",
            {
                "Body": response_module.StreamingBody(io.BytesIO(data), len(data)),
                "ContentLength": len(data),
                "VersionId": VERSION,
            },
            args,
        )
        aws.add_response(
            "get_object_retention",
            {"Retention": {"Mode": "COMPLIANCE", "RetainUntilDate": horizon}},
            args,
        )

    horizon = utcnow() + timedelta(days=401)
    if case != "resume":
        readback(
            payload if case == "short_retention" else payload + b" ",
            utcnow() if case == "short_retention" else horizon,
        )
        with pytest.raises(CheckpointIntegrityError, match="read-back differs"):
            await publish_once(factory, sink, trust, signer)
        async with factory() as db:
            receipt = await db.get(AuditCheckpointDelivery, 1)
            assert (
                receipt is not None
                and receipt.state == "blocked"
                and receipt.remote_version == VERSION
            )
        return

    readback(payload, horizon)
    assert await publish_once(factory, sink, trust, signer) == "s3_verified"
    async with factory() as db:
        receipt = await db.get(AuditCheckpointDelivery, 1)
        assert receipt is not None and receipt.retention_mode == "COMPLIANCE"
        assert receipt.remote_version == VERSION and receipt.retention_until == horizon
    pin = CheckpointPin(
        epoch=genesis.epoch,
        last=1,
        digest=sha256(payload).hexdigest(),
        sink_identity=sink.identity,
        object_key=key,
        version=VERSION,
    )
    with pytest.raises(CheckpointIntegrityError, match="independently pinned checkpoint"):
        await publish_once(factory, sink, trust, signer)
    with pytest.raises(CheckpointIntegrityError, match="receipt differs"):
        await verify_chain(
            factory, sink, replace(trust, pin=pin.model_copy(update={"version": "stale"}))
        )
    readback(payload, horizon)
    assert await verify_external_chain(sink, replace(trust, pin=pin)) == pin
    readback(payload, horizon)
    aws.add_response(
        "list_object_versions",
        {"IsTruncated": False},
        {**BUCKET, "Prefix": "audit/checkpoints/" + object_key(genesis.epoch, 2), "MaxKeys": 2},
    )
    assert await verify_chain(factory, sink, replace(trust, pin=pin)) == pin


def test_operator_config_requires_independent_policy_and_separate_profiles(
    stub: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sink, _, client = stub
    data = {
        "bucket": BUCKET["Bucket"],
        "region": "us-east-1",
        "prefix": "audit/checkpoints",
        "expected_owner": BUCKET["ExpectedBucketOwner"],
        "writer_profile": "writer",
        "verifier_profile": "verifier",
        "general_purpose_bucket": True,
        "separate_writer_and_verifier_principals": True,
        "conditional_put_only": True,
        "delete_and_delete_markers_denied": True,
        "retention_bypass_denied": True,
        "unapproved_writers_denied": True,
    }
    evidence = tmp_path / "policy.json"
    payload = canonical(data)
    evidence.write_bytes(payload)
    prefix = "COLLECTIVE_CHECKPOINT_S3_"
    for name in (
        "bucket",
        "region",
        "prefix",
        "expected_owner",
        "writer_profile",
        "verifier_profile",
    ):
        monkeypatch.setenv(prefix + name.upper(), data[name])
    monkeypatch.setenv(prefix + "POLICY_EVIDENCE_FILE", str(evidence))
    monkeypatch.setenv(prefix + "POLICY_EVIDENCE_SHA256", "0" * 64)
    profiles = []

    class FakeSession:
        def __init__(self, *, profile_name: str) -> None:
            profiles.append(profile_name)

        def client(self, service: str, **kwargs: Any) -> Any:
            assert service == "s3" and kwargs["region_name"] == "us-east-1"
            assert kwargs["use_ssl"] and kwargs["verify"] and "endpoint_url" not in kwargs
            assert kwargs["config"].ignore_configured_endpoint_urls is True
            return client

    monkeypatch.setattr(boto3, "Session", FakeSession)
    with pytest.raises(CheckpointIntegrityError, match="digest differs"):
        _production_sink(writing=False)
    assert profiles == []
    monkeypatch.setenv(prefix + "POLICY_EVIDENCE_SHA256", sha256(payload).hexdigest())
    assert _production_sink(writing=True).identity == sink.identity
    assert _production_sink(writing=False).identity == sink.identity
    assert profiles == ["writer", "verifier"]
    monkeypatch.setenv(prefix + "VERIFIER_PROFILE", "writer")
    with pytest.raises(CheckpointIntegrityError, match="must differ"):
        _production_sink(writing=False)
