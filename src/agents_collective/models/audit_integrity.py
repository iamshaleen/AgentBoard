"""Local audit queue, signed checkpoint bytes and delivery bookkeeping."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Connection,
    ForeignKey,
    LargeBinary,
    MetaData,
    String,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime
from agents_collective.models.audit_integrity_guards import (
    drop_audit_integrity_guards,
    install_audit_integrity_guards,
)
from agents_collective.models.audit_projection_v1 import (
    ERASURE_ACTIONS,
    LISTENER_ACTIONS,
    PRIVACY_ACTIONS,
    RETENTION_ACTIONS,
)


class AuditTail(Base):
    __tablename__ = "ac_audit_tail"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint(
            "last_sequence >= baseline_through AND baseline_through >= 0", name="bounds"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    epoch: Mapped[str] = mapped_column(String(36))
    last_sequence: Mapped[int] = mapped_column(BigInteger)
    baseline_through: Mapped[int] = mapped_column(BigInteger)


class AuditIntent(Base):
    __tablename__ = "ac_audit_intents"
    sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ac_audit.id", ondelete="RESTRICT"), unique=True
    )
    at: Mapped[datetime] = mapped_column(UTCDateTime())
    enqueued_at: Mapped[datetime] = mapped_column(UTCDateTime())
    action: Mapped[str] = mapped_column(String(64))
    origin: Mapped[str | None] = mapped_column(String(16))
    outcome: Mapped[str | None] = mapped_column(String(16))


class AuditCheckpoint(Base):
    __tablename__ = "ac_audit_checkpoints"
    __table_args__ = (CheckConstraint("last_sequence >= first_sequence", name="bounds"),)
    first_sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    last_sequence: Mapped[int] = mapped_column(BigInteger, unique=True)
    digest: Mapped[str] = mapped_column(String(64))
    payload: Mapped[bytes] = mapped_column(LargeBinary)


class AuditCheckpointDelivery(Base):
    __tablename__ = "ac_audit_checkpoint_delivery"
    __table_args__ = (
        CheckConstraint(
            "state IN ('pending','leased','published_unverified','verified','blocked')",
            name="state",
        ),
        CheckConstraint("attempts >= 0", name="attempts"),
    )
    first_sequence: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "ac_audit_checkpoints.first_sequence",
            name="fk_ac_checkpoint_delivery_batch",
            ondelete="RESTRICT",
        ),
        primary_key=True,
        autoincrement=False,
    )
    state: Mapped[str] = mapped_column(String(24))
    attempts: Mapped[int]
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    error_code: Mapped[str | None] = mapped_column(String(32))
    remote_version: Mapped[str | None] = mapped_column(String(1024))
    sink_identity: Mapped[str] = mapped_column(String(80), server_default="test_file")
    retention_mode: Mapped[str | None] = mapped_column(String(16))
    retention_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


@event.listens_for(Base.metadata, "after_create")
def _install_guards(_metadata: MetaData, connection: Connection, **kwargs: Any) -> None:
    if AuditIntent.__table__ in kwargs.get("tables", ()):
        install_audit_integrity_guards(
            connection,
            extra_actions=PRIVACY_ACTIONS | RETENTION_ACTIONS | ERASURE_ACTIONS | LISTENER_ACTIONS,
        )


@event.listens_for(Base.metadata, "before_drop")
def _drop_guards(_metadata: MetaData, connection: Connection, **kwargs: Any) -> None:
    if AuditIntent.__table__ in kwargs.get("tables", ()):
        drop_audit_integrity_guards(connection)
