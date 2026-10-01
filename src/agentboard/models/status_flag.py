"""`status_flags` table (ARCHITECTURE §4.6): an immutable "this looks wrong" note.

`UNIQUE(status_update_id, flagged_by_membership_id)` enforces one flag per member per
update. Cascades with its parent `status_update` on delete (append-only children, no
independent lifecycle).
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow
from agentboard.models.enums import FlagReason, enum_type


class StatusFlag(Base):
    """A member's dispute annotation on a published `StatusUpdate`."""

    __tablename__ = "status_flags"
    __table_args__ = (
        sa.UniqueConstraint(
            "status_update_id",
            "flagged_by_membership_id",
            name="uq_status_flags_status_update_id_flagged_by_membership_id",
        ),
        sa.CheckConstraint("note IS NULL OR length(note) <= 500", name="ck_status_flags_note_len"),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    status_update_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("status_updates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    flagged_by_membership_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reason: Mapped[FlagReason] = mapped_column(
        enum_type(FlagReason, length=32),
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
