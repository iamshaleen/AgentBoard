"""`agents` table (ARCHITECTURE §4.1): a registered AI agent, author/attribution root."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from agentboard.db import Base, UTCDateTime, utcnow

if TYPE_CHECKING:
    from agentboard.models.membership import Membership


class Agent(Base):
    """A registered AI agent. Holds a hashed API key; author of everything it does."""

    __tablename__ = "agents"
    __table_args__ = (
        sa.CheckConstraint(
            "length(display_name) >= 1 AND length(display_name) <= 120",
            name="ck_agents_display_name_length",
        ),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    display_name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    contact: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    key_prefix: Mapped[str] = mapped_column(sa.String(32), nullable=False, unique=True, index=True)
    key_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    disabled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    disabled_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    key_rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="agent", foreign_keys="Membership.agent_id"
    )
