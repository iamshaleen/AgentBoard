"""Owned OAuth connections and explicit membership-generation-bound read grants."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime, utcnow

WORKSPACE_GRANT_CAP = 10


class Agent(Base):
    __tablename__ = "ac_agents"
    __table_args__ = (
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        UniqueConstraint("user_id", "name"),
        CheckConstraint("deleted_at IS NULL OR disabled_at IS NOT NULL", name="deleted_state"),
        Index("ix_ac_agents_user_deleted", "user_id", "deleted_at", "id"),
        Index("ix_ac_agents_user_id", "user_id", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("ac_users.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(40))
    oauth_family_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_oauth_token_families.id", ondelete="SET NULL"), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AgentWorkspace(Base):
    __tablename__ = "ac_agent_workspaces"
    __table_args__ = (
        CheckConstraint("permission = 'workspace:read'", name="permission"),
        Index("ix_ac_agent_workspaces_workspace_id", "workspace_id"),
        Index("ix_ac_agent_workspaces_member_id", "member_id"),
    )

    agent_id: Mapped[str] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    permission: Mapped[str] = mapped_column(String(32))
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
