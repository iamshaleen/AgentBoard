"Independent explicit task permissions bound to membership and OAuth " "generation."

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime


class AgentTaskGrant(Base):
    __tablename__ = "ac_agent_task_grants"
    __table_args__ = (
        CheckConstraint("permission IN ('task:read','task:write')", name="permission"),
        Index("ix_ac_agent_task_grants_member_id", "member_id"),
        Index("ix_ac_agent_task_grants_family_id", "oauth_family_id"),
        Index("ix_ac_agent_task_grants_workspace_id", "workspace_id"),
    )
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    permission: Mapped[str] = mapped_column(String(16), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    oauth_family_id: Mapped[str] = mapped_column(
        ForeignKey("ac_oauth_token_families.id", ondelete="CASCADE")
    )
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime())
