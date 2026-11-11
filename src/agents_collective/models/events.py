"""Event and audit tables (plan section 4.3)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, CheckConstraint, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime


class Audit(Base):
    """Audit record (`ac_audit`). Retention of 400 days is enforced by a later sweeper."""

    __tablename__ = "ac_audit"
    __table_args__ = (
        Index("ix_ac_audit_workspace_history", "workspace_id", "outcome", "at", "id"),
        Index("ix_ac_audit_task_history", "workspace_id", "task_id", "outcome", "at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    actor_user: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_agent: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str | None] = mapped_column(String(255), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36))
    task_id: Mapped[str | None] = mapped_column(String(36))
    outcome: Mapped[str | None] = mapped_column(String(16))
    origin: Mapped[str | None] = mapped_column(String(16))
    ip_net: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)


class Event(Base):
    """Append-only workspace event tail; references are intentionally not foreign keys."""

    __tablename__ = "ac_events"
    __table_args__ = (
        Index("ix_ac_events_workspace_id", "workspace_id", "id"),
        CheckConstraint(
            "(workspace_id IS NOT NULL AND recipient_user_id IS NULL) OR "
            "(workspace_id IS NULL AND recipient_user_id IS NOT NULL "
            "AND audience = 'owner' AND kind = 'agent.deleted')",
            name="recipient_scope",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36))
    recipient_user_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_member: Mapped[str | None] = mapped_column(String(36))
    actor_agent: Mapped[str | None] = mapped_column(String(36))
    refs: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    audience: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class DeletionReceipt(Base):
    __tablename__ = "ac_deletion_receipts"
    __table_args__ = (UniqueConstraint("actor_user", "action", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_user: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    workspace_id: Mapped[str | None] = mapped_column(String(36))
    target: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, object]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
