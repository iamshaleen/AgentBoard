"""Freeze bounded audit ranges, deliver exact bytes and verify read-back."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from secrets import randbelow
from typing import TYPE_CHECKING, cast
from uuid import uuid4

from sqlalchemy import case, func, select, text, true, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.audit_checkpoint_codec import (
    MAX_BATCH,
    CheckpointHeader,
    CheckpointIntegrityError,
    CheckpointPin,
    canonical,
    object_key,
    read_utc,
    sha256,
    sign,
    utc_text,
    verify,
)
from agents_collective.audit_sinks import CheckpointCreateUncertain, valid_version
from agents_collective.db import utcnow
from agents_collective.models import (
    Audit,
    AuditCheckpoint,
    AuditCheckpointDelivery,
    AuditIntent,
    AuditTail,
)
from agents_collective.models.audit_projection_v1 import (
    ACTIONS,
    ERASURE_ACTIONS,
    LISTENER_ACTIONS,
    ORIGINS,
    OUTCOMES,
    PRIVACY_ACTIONS,
    RETENTION_ACTIONS,
)

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )

    from agents_collective.audit_sinks import CheckpointSink, StoredCheckpoint

_LEASE = timedelta(seconds=30)
_RETENTION = timedelta(days=400)
_LAG_WARNING = timedelta(minutes=5)
_WORKER_LOCK = 7_312_409_128_112_337_042
_MIN_ROOT = sha256(b"collective-audit-root-v1\0")


@dataclass(frozen=True, slots=True)
class CheckpointTrust:
    key_id: str
    key: Ed25519PublicKey
    pin: CheckpointPin | None = None


@dataclass(frozen=True, slots=True)
class _Batch:
    first: int
    last: int
    digest: str
    payload: bytes

    destination: str
    version: str | None = None
    mode: str | None = None
    retention: datetime | None = None

    @classmethod
    def load(cls, row: AuditCheckpoint, delivery: AuditCheckpointDelivery) -> _Batch:
        return cls(
            row.first_sequence,
            row.last_sequence,
            row.digest,
            row.payload,
            delivery.sink_identity,
            delivery.remote_version,
            delivery.retention_mode,
            delivery.retention_until,
        )


@dataclass(frozen=True, slots=True)
class _Lease:
    batch: _Batch
    previous: _Batch | None
    pinned: _Batch | None
    token: str
    attempts: int
    must_exist: bool


async def _now(db: AsyncSession) -> datetime:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return cast(datetime, await db.scalar(select(func.clock_timestamp())))
    return utcnow()


async def _serialize_worker(db: AsyncSession) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _WORKER_LOCK})


async def _tail(db: AsyncSession) -> AuditTail:
    tail = await db.get(AuditTail, 1)
    if tail is None:
        raise CheckpointIntegrityError("audit epoch is missing")
    return tail


async def _head(db: AsyncSession) -> _Batch | None:
    row = (
        await db.execute(
            select(AuditCheckpoint, AuditCheckpointDelivery)
            .join(AuditCheckpointDelivery)
            .where(AuditCheckpointDelivery.state == "verified")
            .order_by(AuditCheckpoint.last_sequence.desc())
            .limit(1)
        )
    ).one_or_none()
    return _Batch.load(*row) if row is not None else None


def _pin_for(sink: CheckpointSink, epoch: str, batch: _Batch) -> CheckpointPin:
    return CheckpointPin(
        epoch=epoch,
        last=batch.last,
        digest=batch.digest,
        sink_identity=None if sink.test_only else batch.destination,
        object_key=None if sink.test_only else object_key(epoch, batch.first),
        version=None if sink.test_only else batch.version,
    )


def _validate_pin(sink: CheckpointSink, pin: CheckpointPin | None) -> None:
    if sink.test_only:
        if pin is not None and (pin.sink_identity or pin.object_key or pin.version):
            raise CheckpointIntegrityError("simulated checkpoint pin contains a provider receipt")
        return
    if pin is None or pin.sink_identity != sink.identity:
        raise CheckpointIntegrityError(
            "production checkpoint requires an independent destination pin"
        )
    if pin.last == 0:
        if pin.digest != "0" * 64 or pin.object_key is not None or pin.version is not None:
            raise CheckpointIntegrityError("invalid checkpoint genesis pin")
    elif not pin.object_key or not valid_version(pin.version):
        raise CheckpointIntegrityError("production checkpoint pin requires an exact version")


async def _check_pin(
    db: AsyncSession, tail: AuditTail, sink: CheckpointSink, pin: CheckpointPin | None
) -> _Batch | None:
    _validate_pin(sink, pin)
    if pin is None:
        return None
    if pin.epoch != tail.epoch:
        raise CheckpointIntegrityError("database does not contain the independently pinned epoch")
    if not sink.test_only and pin.last == 0:
        return None
    row = (
        await db.execute(
            select(AuditCheckpoint, AuditCheckpointDelivery)
            .join(AuditCheckpointDelivery)
            .where(
                AuditCheckpoint.last_sequence == pin.last,
                AuditCheckpointDelivery.state == "verified",
            )
        )
    ).one_or_none()
    if row is None:
        raise CheckpointIntegrityError("database does not contain the independently pinned head")
    batch = _Batch.load(*row)
    if _pin_for(sink, tail.epoch, batch) != pin:
        raise CheckpointIntegrityError(
            "database receipt differs from the independently pinned head"
        )
    return batch


async def _check_destination(db: AsyncSession, sink: CheckpointSink) -> None:
    other = await db.scalar(
        select(AuditCheckpointDelivery.first_sequence)
        .where(AuditCheckpointDelivery.sink_identity != sink.identity)
        .limit(1)
    )
    if other is not None:
        raise CheckpointIntegrityError("checkpoint epoch is bound to a different destination")


async def _root(db: AsyncSession, first: int, last: int) -> str:
    rows = (
        await db.execute(
            select(AuditIntent, Audit.at, Audit.action, Audit.origin, Audit.outcome)
            .join(Audit, Audit.id == AuditIntent.audit_id)
            .where(AuditIntent.sequence.between(first, last))
            .order_by(AuditIntent.sequence)
        )
    ).all()
    if last - first + 1 != len(rows):
        raise CheckpointIntegrityError("audit sequence has a missing range")
    root = _MIN_ROOT
    for offset, (intent, at, action, origin, outcome) in enumerate(rows):
        if (
            intent.sequence != first + offset
            or (intent.at, intent.action, intent.origin, intent.outcome)
            != (at, action, origin, outcome)
            or action
            not in (
                ACTIONS | PRIVACY_ACTIONS | RETENTION_ACTIONS | ERASURE_ACTIONS | LISTENER_ACTIONS
            )
            or (origin is not None and origin not in ORIGINS)
            or (outcome is not None and outcome not in OUTCOMES)
        ):
            raise CheckpointIntegrityError("audit projection differs from queued history")
        leaf = sha256(
            b"collective-audit-leaf-v1\0"
            + canonical(
                {
                    "sequence": intent.sequence,
                    "at": utc_text(at),
                    "action": action,
                    "origin": origin,
                    "outcome": outcome,
                }
            )
        )
        root = sha256(b"collective-audit-link-v1\0" + bytes.fromhex(root + leaf))
    return root


async def _freeze(
    db: AsyncSession,
    tail: AuditTail,
    previous: _Batch | None,
    first: int,
    limit: int,
    now: datetime,
    trust: CheckpointTrust,
    signer: Ed25519PrivateKey,
    destination: str,
) -> tuple[_Batch, AuditCheckpointDelivery]:
    last = min(tail.last_sequence, first + limit - 1)
    header = CheckpointHeader(
        epoch=tail.epoch,
        baseline_through=tail.baseline_through,
        first=first,
        last=last,
        count=last - first + 1,
        root=await _root(db, first, last),
        previous=previous.digest if previous else None,
        key_id=trust.key_id,
        at=utc_text(now),
    )
    payload = sign(header, signer)
    verify(payload, trust.key_id, trust.key)
    digest = sha256(payload)
    db.add(
        AuditCheckpoint(first_sequence=first, last_sequence=last, digest=digest, payload=payload)
    )
    await db.flush()
    delivery = AuditCheckpointDelivery(
        first_sequence=first, state="pending", attempts=0, sink_identity=destination
    )
    db.add(delivery)
    return _Batch(first, last, digest, payload, destination), delivery


async def _lease_next(
    factory: async_sessionmaker[AsyncSession],
    trust: CheckpointTrust,
    signer: Ed25519PrivateKey,
    limit: int,
    sink: CheckpointSink,
) -> _Lease | None:
    async with factory.begin() as db:
        await _serialize_worker(db)
        now = await _now(db)
        tail = await _tail(db)
        pinned = await _check_pin(db, tail, sink, trust.pin)
        await _check_destination(db, sink)
        previous = await _head(db)
        if not sink.test_only and previous is not None and pinned is None:
            raise CheckpointIntegrityError("advance requires an independently pinned checkpoint")
        first = previous.last + 1 if previous else 1
        existing = (
            await db.execute(
                select(AuditCheckpoint, AuditCheckpointDelivery)
                .join(AuditCheckpointDelivery)
                .where(AuditCheckpointDelivery.state != "verified")
                .order_by(AuditCheckpoint.first_sequence)
                .limit(1)
                .with_for_update(of=AuditCheckpointDelivery)
            )
        ).one_or_none()
        if existing is None:
            if first > tail.last_sequence:
                return None
            batch, delivery = await _freeze(
                db, tail, previous, first, limit, now, trust, signer, sink.identity
            )
        else:
            record, delivery = existing
            batch = _Batch.load(record, delivery)
            if batch.first != first:
                raise CheckpointIntegrityError("checkpoint range is discontinuous")
            if delivery.state == "blocked":
                raise CheckpointIntegrityError("checkpoint delivery is blocked")
            if (delivery.lease_until is not None and delivery.lease_until > now) or (
                delivery.retry_at is not None and delivery.retry_at > now
            ):
                return None
        delivery.lease_token = str(uuid4())
        delivery.lease_until = now + _LEASE
        delivery.state = "leased"
        delivery.attempts += 1
        return _Lease(
            batch,
            previous,
            pinned,
            delivery.lease_token,
            delivery.attempts,
            delivery.error_code == "conditional_conflict",
        )


async def _transition(
    factory: async_sessionmaker[AsyncSession],
    lease: _Lease,
    state: str,
    *,
    stored: StoredCheckpoint | None = None,
    version: str | None = None,
    retry: bool = False,
    error: str | None = None,
) -> bool:
    async with factory.begin() as db:
        await _serialize_worker(db)
        now = await _now(db)
        values: dict[str, object] = {"state": state, "error_code": error}
        if retry:
            values["error_code"] = case(
                (
                    AuditCheckpointDelivery.error_code == "conditional_conflict",
                    "conditional_conflict",
                ),
                else_=error,
            )
        if state != "published_unverified" or retry:
            values.update(lease_token=None, lease_until=None, retry_at=None)
        if retry:
            half_delay = min(150, 2 ** min(lease.attempts, 8))
            values["retry_at"] = now + timedelta(seconds=half_delay + randbelow(half_delay))
        if version is not None:
            values["remote_version"] = version
        if stored is not None:
            values.update(
                retention_mode=stored.retention_mode,
                retention_until=stored.retention_until,
                verified_at=now,
            )
        changed = await db.scalar(
            update(AuditCheckpointDelivery)
            .where(
                AuditCheckpointDelivery.first_sequence == lease.batch.first,
                AuditCheckpointDelivery.lease_token == lease.token,
                AuditCheckpointDelivery.lease_until > now,
                AuditCheckpointDelivery.sink_identity == lease.batch.destination,
                (
                    AuditCheckpointDelivery.remote_version.is_(None)
                    | (AuditCheckpointDelivery.remote_version == version)
                )
                if version is not None
                else true(),
                (AuditCheckpointDelivery.remote_version == stored.version)
                if stored is not None
                else true(),
            )
            .values(**values)
            .returning(AuditCheckpointDelivery.first_sequence)
        )
        return changed is not None


async def _checked_header(
    db: AsyncSession, batch: _Batch, trust: CheckpointTrust, tail: AuditTail
) -> CheckpointHeader:
    header = verify(batch.payload, trust.key_id, trust.key)
    if (
        header.epoch != tail.epoch
        or header.baseline_through != tail.baseline_through
        or (header.first, header.last) != (batch.first, batch.last)
        or batch.last > tail.last_sequence
        or batch.digest != sha256(batch.payload)
        or header.root != await _root(db, batch.first, batch.last)
    ):
        raise CheckpointIntegrityError("checkpoint does not match audit history")
    return header


def _minimum_retention(header: CheckpointHeader) -> datetime:
    try:
        return read_utc(header.at) + _RETENTION
    except OverflowError:
        raise CheckpointIntegrityError("invalid checkpoint retention") from None


def _check_stored(
    sink: CheckpointSink,
    stored: StoredCheckpoint,
    key: str,
    version: str,
    batch: _Batch,
    header: CheckpointHeader,
) -> StoredCheckpoint:
    mode = "SIMULATED" if sink.test_only else "COMPLIANCE"
    if (
        batch.destination != sink.identity
        or stored.key != key
        or stored.version != version
        or (sink.test_only and version != batch.digest)
        or stored.payload != batch.payload
        or stored.retention_mode != mode
        or stored.retention_until.utcoffset() is None
        or stored.retention_until < _minimum_retention(header)
        or stored.retention_until <= utcnow()
        or (batch.mode is not None and batch.mode != mode)
        or (batch.retention is not None and stored.retention_until < batch.retention)
        or (
            sink.test_only
            and batch.retention is not None
            and stored.retention_until != batch.retention
        )
    ):
        raise CheckpointIntegrityError("checkpoint read-back differs or retention is insufficient")
    return stored


async def _read_receipt(
    sink: CheckpointSink,
    key: str,
    batch: _Batch,
    header: CheckpointHeader,
) -> StoredCheckpoint:
    if (
        batch.version is None
        or not valid_version(batch.version)
        or (batch.mode is None or batch.retention is None)
    ):
        raise CheckpointIntegrityError("checkpoint verification receipt is incomplete")
    return _check_stored(
        sink, await sink.read_version(key, batch.version), key, batch.version, batch, header
    )


async def _verified_lease_header(
    factory: async_sessionmaker[AsyncSession],
    sink: CheckpointSink,
    trust: CheckpointTrust,
    lease: _Lease,
) -> CheckpointHeader:
    previous = lease.previous
    async with factory() as db:
        tail = await _tail(db)
        header = await _checked_header(db, lease.batch, trust, tail)
        if header.previous != (previous.digest if previous else None):
            raise CheckpointIntegrityError("checkpoint predecessor differs")
        anchors = [
            (anchor, await _checked_header(db, anchor, trust, tail))
            for anchor in dict.fromkeys((previous, lease.pinned))
            if anchor is not None
        ]
    for anchor, anchor_header in anchors:
        key = object_key(anchor_header.epoch, anchor.first)
        await _read_receipt(sink, key, anchor, anchor_header)
    return header


async def _resolve_version(
    factory: async_sessionmaker[AsyncSession],
    sink: CheckpointSink,
    lease: _Lease,
    key: str,
    header: CheckpointHeader,
) -> str | None:
    version = await sink.discover_version(key)
    if version is None:
        if lease.must_exist:
            raise CheckpointIntegrityError("conditional conflict has no unique version")
        try:
            version = await sink.create(key, lease.batch.payload, _minimum_retention(header))
        except (CheckpointCreateUncertain, TimeoutError) as exc:
            must_exist = isinstance(exc, CheckpointCreateUncertain) and exc.must_exist
            if must_exist and not await _transition(
                factory, lease, "published_unverified", error="conditional_conflict"
            ):
                return None
            version = await sink.discover_version(key)
            if version is None:
                if must_exist:
                    raise CheckpointIntegrityError(
                        "conditional conflict has no unique version"
                    ) from None
                raise OSError("checkpoint creation remains unconfirmed") from None
    if not valid_version(version):
        raise CheckpointIntegrityError("checkpoint provider version is invalid")
    if not await _transition(factory, lease, "published_unverified", version=version):
        return None
    return version


async def publish_once(
    factory: async_sessionmaker[AsyncSession],
    sink: CheckpointSink,
    trust: CheckpointTrust,
    signer: Ed25519PrivateKey,
    *,
    limit: int = 128,
) -> str:
    """Attempt one bounded batch. No sink I/O holds a database transaction open."""
    if not 1 <= limit <= MAX_BATCH:
        raise CheckpointIntegrityError("invalid checkpoint batch limit")
    prefix = "test" if sink.test_only else "s3"
    lease = await _lease_next(factory, trust, signer, limit, sink)
    if lease is None:
        return f"{prefix}_idle_or_waiting"
    batch = lease.batch
    version = batch.version
    try:
        header = await _verified_lease_header(factory, sink, trust, lease)
        key = object_key(header.epoch, batch.first)
        if version is None:
            version = await _resolve_version(factory, sink, lease, key, header)
            if version is None:
                return f"{prefix}_lease_lost"
        if not valid_version(version):
            raise CheckpointIntegrityError("checkpoint provider version is invalid")
        stored = _check_stored(
            sink, await sink.read_version(key, version), key, version, batch, header
        )
        if not await _transition(factory, lease, "verified", stored=stored):
            return f"{prefix}_lease_lost"
        return f"{prefix}_verified"
    except OSError:
        # A transient receipt write or read must preserve an already persisted version.
        state = "published_unverified" if version is not None else "pending"
        if not await _transition(factory, lease, state, retry=True, error="sink_unavailable"):
            return f"{prefix}_lease_lost"
        return f"{prefix}_retry_pending"
    except CheckpointIntegrityError:
        await _transition(factory, lease, "blocked", error="integrity_mismatch")
        raise


def _check_exact_tail(tail: AuditTail, pin: CheckpointPin | None) -> None:
    if pin is None or (tail.epoch, tail.last_sequence) != (pin.epoch, pin.last):
        raise CheckpointIntegrityError("database audit tail differs from the independent pin")


async def verify_chain(
    factory: async_sessionmaker[AsyncSession],
    sink: CheckpointSink,
    trust: CheckpointTrust,
    *,
    require_exact_tail: bool = False,
) -> CheckpointPin | None:
    """Check signed continuity, source projections, exact sink bytes and any independent pin."""
    async with factory() as db:
        tail = await _tail(db)
        if require_exact_tail:
            _check_exact_tail(tail, trust.pin)
        await _check_pin(db, tail, sink, trust.pin)
        await _check_destination(db, sink)
        head = await _head(db)
        epoch, last = tail.epoch, head.last if head is not None else 0
    first, previous = 1, None
    while first <= last:
        async with factory() as db:
            record = await db.get(AuditCheckpoint, first)
            receipt = await db.get(AuditCheckpointDelivery, first)
            if record is None or receipt is None or receipt.state != "verified":
                raise CheckpointIntegrityError("verified checkpoint chain has a missing range")
            batch = _Batch.load(record, receipt)
            header = await _checked_header(db, batch, trust, await _tail(db))
        if header.epoch != epoch or header.previous != previous or batch.last > last:
            raise CheckpointIntegrityError("checkpoint chain is discontinuous")
        await _read_receipt(sink, object_key(epoch, first), batch, header)
        previous, first = batch.digest, batch.last + 1
    # A restored database must not silently ignore an already published next object.
    if first < 2**63:
        key = object_key(epoch, first)
        async with factory() as db:
            record = await db.get(AuditCheckpoint, first)
            receipt = await db.get(AuditCheckpointDelivery, first)
            pending = _Batch.load(record, receipt) if record and receipt else None
            pending_header = (
                await _checked_header(db, pending, trust, await _tail(db)) if pending else None
            )
        version = (
            pending.version if pending and pending.version else await sink.discover_version(key)
        )
        if version is not None:
            if pending is None or pending_header is None or pending_header.previous != previous:
                raise CheckpointIntegrityError("sink contains history missing from the database")
            _check_stored(
                sink, await sink.read_version(key, version), key, version, pending, pending_header
            )
    if require_exact_tail:
        async with factory() as db:
            _check_exact_tail(await _tail(db), trust.pin)
    return _pin_for(sink, epoch, head) if head is not None else None


async def verify_external_chain(sink: CheckpointSink, trust: CheckpointTrust) -> CheckpointPin:
    """Validate the signed external chain to a trusted pin without database access."""
    pin = trust.pin
    _validate_pin(sink, pin)
    if pin is None or pin.last < 1:
        raise CheckpointIntegrityError("offline verification requires a published head pin")
    first, previous, baseline = 1, None, None
    while first <= pin.last:
        key = object_key(pin.epoch, first)
        is_pinned_object = not sink.test_only and key == pin.object_key
        version = pin.version if is_pinned_object else await sink.discover_version(key)
        if version is None:
            raise CheckpointIntegrityError("pinned checkpoint chain has a missing range")
        stored = await sink.read_version(key, version)
        header = verify(stored.payload, trust.key_id, trust.key)
        if (
            header.epoch != pin.epoch
            or header.first != first
            or header.last > pin.last
            or header.previous != previous
            or (not sink.test_only and (header.last == pin.last) != is_pinned_object)
            or (baseline is not None and header.baseline_through != baseline)
        ):
            raise CheckpointIntegrityError("pinned checkpoint chain is discontinuous")
        batch = _Batch(first, header.last, sha256(stored.payload), stored.payload, sink.identity)
        _check_stored(sink, stored, key, version, batch, header)
        baseline, previous, first = header.baseline_through, batch.digest, batch.last + 1
    if previous != pin.digest:
        raise CheckpointIntegrityError("sink does not match the independently pinned head")
    return pin


async def checkpoint_status(factory: async_sessionmaker[AsyncSession]) -> dict[str, object]:
    async with factory() as db:
        tail = await _tail(db)
        head = await _head(db)
        last = head.last if head is not None else 0
        oldest = await db.scalar(
            select(AuditIntent.enqueued_at).where(AuditIntent.sequence == last + 1)
        )
        delivery = await db.get(AuditCheckpointDelivery, last + 1)
        state = delivery.state if delivery is not None else None
        lag = (await _now(db)) - oldest if oldest is not None else None
        destination = (
            delivery.sink_identity if delivery is not None else (head.destination if head else None)
        )
        prefix = "s3" if destination and destination.startswith("s3:") else "test"
        return {
            "status": f"{prefix}_blocked"
            if state == "blocked"
            else f"{prefix}_verified"
            if head and last == tail.last_sequence
            else f"{prefix}_unverified",
            "epoch": tail.epoch,
            "baseline_through": tail.baseline_through,
            "last_verified": last,
            "digest": head.digest if head is not None else None,
            **(
                {
                    "sink_identity": destination,
                    "object_key": object_key(tail.epoch, head.first) if head is not None else None,
                    "version": head.version if head is not None else None,
                }
                if prefix == "s3"
                else {}
            ),
            "backlog": tail.last_sequence - last,
            "overdue": lag is not None and lag >= _LAG_WARNING,
            "delivery": state,
            "attempts": delivery.attempts if delivery is not None else 0,
            "error": delivery.error_code if delivery is not None else None,
        }
