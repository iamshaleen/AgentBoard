"""Verified interactive session evidence and private personal-export artifacts."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime


class ConsoleInteractiveAuth(Base):
    __tablename__ = "ac_console_interactive_auth"

    session_id: Mapped[str] = mapped_column(
        ForeignKey("ac_console_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    verified_at: Mapped[datetime] = mapped_column(UTCDateTime())


class PrivacyExport(Base):
    __tablename__ = "ac_privacy_exports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("ac_users.id", ondelete="CASCADE"), unique=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("ac_console_sessions.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)


class ErasureRequest(Base):
    __tablename__ = "ac_erasure_requests"
    __table_args__ = (
        CheckConstraint("state = 'accepted_pending_erasure'", name="pending_only"),
        CheckConstraint("status_expires_at > accepted_at", name="status_expiry"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="RESTRICT"), unique=True
    )
    accepted_at: Mapped[datetime] = mapped_column(UTCDateTime())
    state: Mapped[str] = mapped_column(String(32))
    status_hash: Mapped[str] = mapped_column(String(64))
    status_expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class IdentitySuppression(Base):
    __tablename__ = "ac_identity_suppression"
    __table_args__ = (
        CheckConstraint("length(key_id) BETWEEN 1 AND 32", name="key_id_length"),
        CheckConstraint("length(digest) = 64", name="digest_length"),
    )

    key_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
