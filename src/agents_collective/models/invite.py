"""Hashed invitations, immutable redemption history and anonymous continuation."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime, utcnow


class Invite(Base):
    __tablename__ = "ac_invites"
    __table_args__ = (
        CheckConstraint("role IN ('member','viewer')", name="role"),
        CheckConstraint("max_uses BETWEEN 1 AND 50 AND uses BETWEEN 0 AND max_uses", name="uses"),
        CheckConstraint(
            "length(token_prefix) = 8 AND length(token_hash) = 64 AND length(code_hmac) = 64",
            name="digests",
        ),
        Index("ix_ac_invites_workspace_id", "workspace_id", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), nullable=False
    )
    created_by_member: Mapped[str] = mapped_column(
        ForeignKey("ac_members.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(8), unique=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code_hmac: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    uses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class InviteRedemption(Base):
    __tablename__ = "ac_invite_redemptions"
    __table_args__ = (
        UniqueConstraint("invite_id", "user_id", name="uq_ac_invite_redemptions_invite_user"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    invite_id: Mapped[str] = mapped_column(
        ForeignKey("ac_invites.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    member_id: Mapped[str] = mapped_column(
        ForeignKey("ac_members.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    redeemed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class JoinPending(Base):
    __tablename__ = "ac_join_pending"
    __table_args__ = (
        CheckConstraint(
            "length(browser_token_hash) = 64 AND length(invite_token_hash) = 64", name="digests"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    browser_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    invite_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
