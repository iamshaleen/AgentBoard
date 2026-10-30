"""Expiring owner credentials; plaintext is never persisted."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime


class ApiKey(Base):
    __tablename__ = "ac_api_keys"
    __table_args__ = (
        UniqueConstraint("key_prefix", name="uq_ac_api_keys_key_prefix"),
        UniqueConstraint("key_hash", name="uq_ac_api_keys_key_hash"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        Index("ix_ac_api_keys_user_terminal", "user_id", "revoked_at", "expires_at", "id"),
        Index("ix_ac_api_keys_user_expiry", "user_id", "expires_at", "id"),
        Index("ix_ac_api_keys_user_created", "user_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
