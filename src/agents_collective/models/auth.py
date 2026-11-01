"""Opaque browser sessions, one-use OAuth pending state, and admission serialization."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime, utcnow


class ConsoleSession(Base):
    __tablename__ = "ac_console_sessions"
    __table_args__ = (
        CheckConstraint(
            "(pending_join_token_hash IS NULL AND pending_join_expires_at IS NULL) OR "
            "(pending_join_token_hash IS NOT NULL AND pending_join_expires_at IS NOT NULL)",
            name="join_context_pair",
        ),
        Index("ix_ac_console_sessions_expires_at", "expires_at"),
        Index("ix_ac_console_sessions_revoked_at", "revoked_at"),
        Index("ix_ac_console_sessions_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="CASCADE"), nullable=False
    )
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    pending_join_token_hash: Mapped[str | None] = mapped_column(String(64))
    pending_join_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class LoginPending(Base):
    __tablename__ = "ac_login_pending"
    __table_args__ = (
        CheckConstraint(
            "(oauth_pending_id IS NULL AND oauth_browser_nonce_hash IS NULL) OR "
            "(oauth_pending_id IS NOT NULL AND oauth_browser_nonce_hash IS NOT NULL)",
            name="oauth_context_pair",
        ),
        CheckConstraint(
            "join_pending_id IS NULL OR oauth_pending_id IS NULL", name="join_context_exclusive"
        ),
        Index("ix_ac_login_pending_expires_at", "expires_at"),
        Index("ix_ac_login_pending_consumed_at", "consumed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    browser_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    verifier_enc: Mapped[str] = mapped_column(String(512), nullable=False)
    return_path: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    oauth_pending_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            "ac_oauth_pending_authorizations.id",
            ondelete="CASCADE",
            name="fk_ac_login_pending_oauth_pending",
        )
    )
    oauth_browser_nonce_hash: Mapped[str | None] = mapped_column(String(64))

    join_pending_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            "ac_join_pending.id", ondelete="SET NULL", name="fk_ac_login_pending_join_pending"
        )
    )


class AuthAdmission(Base):
    __tablename__ = "ac_auth_admission"
    __table_args__ = (CheckConstraint("id = 1", name="id_is_singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
