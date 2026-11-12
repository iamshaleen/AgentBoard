"""Checkpoint sink interface and a mutable filesystem simulation for tests only."""

from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from base64 import b64decode, b64encode
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from agents_collective.audit_checkpoint_codec import (
    MAX_PAYLOAD,
    CheckpointIntegrityError,
    canonical,
    read_utc,
    sha256,
    utc_text,
)

_MAX_VERSION_BYTES = 1024
_MIN_PRINTABLE = 32
_KEY = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/[0-9]{19}\.checkpoint")


def valid_version(value: object) -> bool:
    if not isinstance(value, str) or not value or value == "null":
        return False
    try:
        return len(value.encode("utf-8")) <= _MAX_VERSION_BYTES and all(
            ord(char) >= _MIN_PRINTABLE for char in value
        )
    except UnicodeError:
        return False


class CheckpointCreateUncertain(OSError):
    def __init__(self, *, must_exist: bool = False) -> None:
        super().__init__("checkpoint creation requires reconciliation")
        self.must_exist = must_exist


_FILE_LIMIT = 2 * MAX_PAYLOAD


@dataclass(frozen=True, slots=True)
class StoredCheckpoint:
    key: str
    version: str
    payload: bytes
    retention_until: datetime
    retention_mode: str = "SIMULATED"


class CheckpointSink(Protocol):
    test_only: bool
    identity: str

    async def create(self, key: str, payload: bytes, retention_until: datetime) -> str: ...

    async def discover_version(self, key: str) -> str | None: ...

    async def read_version(self, key: str, version: str) -> StoredCheckpoint: ...


class TestFileCheckpointSink:
    """Conditionally publish a simulated object. The filesystem owner can change it."""

    __test__ = False
    test_only = True
    identity = "test_file"

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, key: str) -> Path:
        if _KEY.fullmatch(key) is None:
            raise CheckpointIntegrityError("invalid checkpoint object identity")
        return self.directory / key

    async def create(self, key: str, payload: bytes, retention_until: datetime) -> str:
        await asyncio.to_thread(self._create, key, payload, retention_until)
        version = await self.discover_version(key)
        if version is None:
            raise CheckpointCreateUncertain
        return version

    def _create(self, key: str, payload: bytes, retention_until: datetime) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        data = canonical(
            {"payload": b64encode(payload).decode("ascii"), "retention": utc_text(retention_until)}
        )
        fd, temporary = tempfile.mkstemp(prefix=".checkpoint-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            with suppress(FileExistsError):
                os.link(temporary, path)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            Path(temporary).unlink(missing_ok=True)

    async def read(self, key: str) -> StoredCheckpoint | None:
        return await asyncio.to_thread(self._read, key)

    async def discover_version(self, key: str) -> str | None:
        stored = await self.read(key)
        return stored.version if stored is not None else None

    async def read_version(self, key: str, version: str) -> StoredCheckpoint:
        stored = await self.read(key)
        if stored is None or stored.version != version:
            raise CheckpointIntegrityError("checkpoint version is missing")
        return stored

    def _read(self, key: str) -> StoredCheckpoint | None:
        try:
            with self._path(key).open("rb") as source:
                raw = source.read(_FILE_LIMIT + 1)
        except FileNotFoundError:
            return None
        try:
            if len(raw) > _FILE_LIMIT:
                raise ValueError
            data = json.loads(raw)
            if not isinstance(data, dict) or data.keys() != {"payload", "retention"}:
                raise ValueError
            payload = b64decode(data["payload"], validate=True)
            if len(payload) > MAX_PAYLOAD or canonical(data) != raw:
                raise ValueError
            return StoredCheckpoint(key, sha256(payload), payload, read_utc(data["retention"]))
        except (ValueError, TypeError, KeyError):
            raise CheckpointIntegrityError("invalid simulated checkpoint object") from None
