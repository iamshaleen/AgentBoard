"""Human-owned workspaces and their active memberships."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime, utcnow


class Workspace(Base):
    __tablename__ = "ac_workspaces"
    __table_args__ = (
        CheckConstraint("length(name) BETWEEN 1 AND 80", name="name_length"),
        CheckConstraint("brief_version > 0", name="brief_version_positive"),
        CheckConstraint("state IN ('active','archived','deleting')", name="state"),
        CheckConstraint("secret_scan IN ('clean','suspected')", name="secret_scan"),
        CheckConstraint("deleted_at IS NULL OR state = 'deleting'", name="deleted_state"),
        Index("ix_ac_workspaces_owner_deleted", "owner_user_id", "deleted_at", "id"),
        Index("ix_ac_workspaces_owner_state_id", "owner_user_id", "state", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    brief: Mapped[str] = mapped_column(Text, nullable=False, default="")
    brief_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    owner_user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    allow_self_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    secret_scan: Mapped[str] = mapped_column(String(16), nullable=False, default="clean")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    purge_after: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Member(Base):
    __tablename__ = "ac_members"
    __table_args__ = (
        CheckConstraint("role IN ('owner','admin','member','viewer')", name="role"),
        Index(
            "uq_ac_members_active_workspace_user",
            "workspace_id",
            "user_id",
            unique=True,
            sqlite_where=text("left_at IS NULL AND revoked_at IS NULL"),
            postgresql_where=text("left_at IS NULL AND revoked_at IS NULL"),
        ),
        Index(
            "uq_ac_members_active_owner",
            "workspace_id",
            unique=True,
            sqlite_where=text("role = 'owner' AND left_at IS NULL AND revoked_at IS NULL"),
            postgresql_where=text("role = 'owner' AND left_at IS NULL AND revoked_at IS NULL"),
        ),
        Index(
            "ix_ac_members_user_workspace_active",
            "user_id",
            "workspace_id",
            sqlite_where=text("left_at IS NULL AND revoked_at IS NULL"),
            postgresql_where=text("left_at IS NULL AND revoked_at IS NULL"),
        ),
        Index("ix_ac_members_workspace_joined_id", "workspace_id", "joined_at", "id"),
        Index("ix_ac_members_revoked_by", "revoked_by"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    participation_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    left_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_by: Mapped[str | None] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
