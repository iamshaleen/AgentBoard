"""Event and audit tables (plan section 4.3)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime


class Audit(Base):
    """Audit record (`ac_audit`). Retention of 400 days is enforced by a later sweeper."""

    __tablename__ = "ac_audit"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    actor_user: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_agent: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_net: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)


class Event(Base):
    """Append-only workspace event tail; references are intentionally not foreign keys."""

    __tablename__ = "ac_events"
    __table_args__ = (Index("ix_ac_events_workspace_id", "workspace_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_member: Mapped[str | None] = mapped_column(String(36))
    actor_agent: Mapped[str | None] = mapped_column(String(36))
    refs: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    audience: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
