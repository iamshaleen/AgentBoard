"""Bounded S3 Object Lock access for the operator checkpoint commands."""

from __future__ import annotations

import asyncio
import re
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any, cast

from agents_collective.audit_checkpoint_codec import (
    MAX_PAYLOAD,
    CheckpointIntegrityError,
    canonical,
)
from agents_collective.audit_sinks import CheckpointCreateUncertain, StoredCheckpoint, valid_version

_PRECONDITION_FAILED = 412
_MAX_PREFIX = 200
_RETRYABLE = {408, 429, 500, 502, 503, 504}
_KEY = re.compile(r"[0-9a-f-]{36}/[0-9]{19}\.checkpoint")


class S3ObjectLockSink:
    test_only = False

    def __init__(
        self, client: Any, *, bucket: str, prefix: str, expected_owner: str, region: str
    ) -> None:
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
            or bucket.endswith(("--x-s3", "--table-s3", "--ol-s3", "-s3alias", "--xa-s3"))
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", region)
            or not re.fullmatch(r"[0-9]{12}", expected_owner)
            or not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", prefix)
            or len(prefix) > _MAX_PREFIX
        ):
            raise CheckpointIntegrityError("invalid S3 checkpoint destination")
        self._client = client
        self._bucket = {"Bucket": bucket, "ExpectedBucketOwner": expected_owner}
        self._prefix = prefix
        self.identity = (
            "s3:" + sha256(canonical([bucket, region, expected_owner, prefix])).hexdigest()
        )

    def _key(self, key: str) -> str:
        if not _KEY.fullmatch(key):
            raise CheckpointIntegrityError("invalid checkpoint object identity")
        return self._prefix + "/" + key

    def _call(self, operation: str, **kwargs: Any) -> dict[str, Any]:
        from botocore.exceptions import (
            BotoCoreError,
            ClientError,
            HTTPClientError,
        )
        from botocore.exceptions import (
            ConnectionError as SDKConnectionError,
        )

        try:
            return cast(dict[str, Any], getattr(self._client, operation)(**self._bucket, **kwargs))
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if operation == "put_object" and (
                status in {409, _PRECONDITION_FAILED} or status in _RETRYABLE
            ):
                raise CheckpointCreateUncertain(must_exist=status == _PRECONDITION_FAILED) from None
            if status in _RETRYABLE:
                raise OSError("checkpoint provider temporarily unavailable") from None
            raise CheckpointIntegrityError("checkpoint provider rejected request") from None
        except (SDKConnectionError, HTTPClientError, TimeoutError):
            if operation == "put_object":
                raise CheckpointCreateUncertain from None
            raise OSError("checkpoint provider temporarily unavailable") from None
        except BotoCoreError:
            raise CheckpointIntegrityError("checkpoint provider request failed") from None

    async def preflight(self) -> None:
        await asyncio.to_thread(self._preflight)

    def _preflight(self) -> None:
        versioning = self._call("get_bucket_versioning")
        lock = self._call("get_object_lock_configuration")
        if versioning.get("Status") != "Enabled" or (
            lock.get("ObjectLockConfiguration", {}).get("ObjectLockEnabled") != "Enabled"
        ):
            raise CheckpointIntegrityError("S3 versioning and Object Lock must be enabled")

    async def create(self, key: str, payload: bytes, retention_until: datetime) -> str:
        if len(payload) > MAX_PAYLOAD or retention_until.tzinfo is None:
            raise CheckpointIntegrityError("invalid checkpoint upload")
        cutoff = retention_until.astimezone(UTC)
        if cutoff.microsecond:
            cutoff = cutoff.replace(microsecond=0) + timedelta(seconds=1)
        response = await asyncio.to_thread(
            self._call,
            "put_object",
            Key=self._key(key),
            Body=payload,
            IfNoneMatch="*",
            ChecksumAlgorithm="SHA256",
            ChecksumSHA256=b64encode(sha256(payload).digest()).decode("ascii"),
            ObjectLockMode="COMPLIANCE",
            ObjectLockRetainUntilDate=cutoff,
        )
        version = response.get("VersionId")
        if not valid_version(version):
            raise CheckpointIntegrityError("checkpoint provider returned an invalid version")
        return cast(str, version)

    async def discover_version(self, key: str) -> str | None:
        remote = self._key(key)
        response = await asyncio.to_thread(
            self._call, "list_object_versions", Prefix=remote, MaxKeys=2
        )
        versions = [item for item in response.get("Versions", []) if item.get("Key") == remote]
        if (
            response.get("IsTruncated") is not False
            or any(item.get("Key") == remote for item in response.get("DeleteMarkers", []))
            or len(versions) > 1
        ):
            raise CheckpointIntegrityError("checkpoint object history is ambiguous")
        if not versions:
            return None
        version = versions[0].get("VersionId")
        if versions[0].get("IsLatest") is not True or not valid_version(version):
            raise CheckpointIntegrityError("checkpoint object history is ambiguous")
        return cast(str, version)

    async def read_version(self, key: str, version: str) -> StoredCheckpoint:
        if not valid_version(version):
            raise CheckpointIntegrityError("invalid checkpoint provider version")
        return await asyncio.to_thread(self._read_version, key, version)

    def _read_version(self, key: str, version: str) -> StoredCheckpoint:
        from botocore.exceptions import BotoCoreError

        args = {"Key": self._key(key), "VersionId": version}
        response = self._call("get_object", **args)
        body, length = response.get("Body"), response.get("ContentLength")
        if body is None:
            raise CheckpointIntegrityError("checkpoint provider response has no body")
        try:
            if (
                response.get("VersionId") != version
                or response.get("DeleteMarker", False)
                or type(length) is not int
                or not 0 <= length <= MAX_PAYLOAD
            ):
                raise CheckpointIntegrityError("checkpoint provider response differs")
            payload = body.read(MAX_PAYLOAD + 1)
            if not isinstance(payload, bytes) or len(payload) != length:
                raise CheckpointIntegrityError("checkpoint provider payload length differs")
        except (BotoCoreError, OSError):
            raise OSError("checkpoint provider body unavailable") from None
        finally:
            body.close()
        retention = self._call("get_object_retention", **args).get("Retention", {})
        cutoff = retention.get("RetainUntilDate")
        if (
            retention.get("Mode") != "COMPLIANCE"
            or not isinstance(cutoff, datetime)
            or (cutoff.utcoffset() is None)
        ):
            raise CheckpointIntegrityError("checkpoint provider retention is invalid")
        return StoredCheckpoint(key, version, payload, cutoff, "COMPLIANCE")
