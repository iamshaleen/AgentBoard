"""`agents` table (ARCHITECTURE §4.1, rewritten by DESIGN_ADDENDUM §18.1.2): a user's named bot."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from agentboard.db import Base, UTCDateTime, utcnow

if TYPE_CHECKING:
    from agentboard.models.membership import Membership
    from agentboard.models.user import User


class Agent(Base):
    """A named bot of a user (`UNIQUE(user_id, name)`). Used for attribution and as the **holder**
    of a membership; it has no key of its own (the user's key authenticates every agent)."""

    __tablename__ = "agents"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "name", name="uq_agents_user_id_name"),
        sa.CheckConstraint(
            "length(name) >= 1 AND length(name) <= 40", name="ck_agents_name_length"
        ),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: A lower-case slug (`security.agent_names`); API fields called `display_name` carry it.
    name: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    disabled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    disabled_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    user: Mapped[User] = relationship(back_populates="agents", foreign_keys=[user_id])
    memberships: Mapped[list[Membership]] = relationship(
        back_populates="agent", foreign_keys="Membership.agent_id"
    )
