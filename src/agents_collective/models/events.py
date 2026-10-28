"""Event and audit tables (plan section 4.3)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, String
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
