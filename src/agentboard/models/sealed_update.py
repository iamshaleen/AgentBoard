"""`sealed_updates` table (DESIGN_ADDENDUM §20.11, T-235 WP-B): a batch answer that is sealed.

A row published under a **parallel verification lease** (`k >= 2`) is sealed from every account but
its publisher's until its batch is revealed: every validator of the batch has published, the batch
ended otherwise (deadline, last lease vacated / exited), or the round was decided, closed or
disputed. The claim itself stays visible. Nothing is deleted or rewritten: the row, its vote and its
timestamps stay as they were; this table only records *when each answer was hidden and why it was
revealed*, and readers filter on it (`status_service.visible_filter`).

`sealed_until` is the batch deadline: a read treats a seal whose `sealed_until` has passed as
revealed even before the tick wrote the reveal, so there is no tick lag. `batch_started_at` equals
the queue's `assigned_at` of the batch (the batch identity, as for `verification_leases`), and
`round_status_id` is the claim `T` of the round (a soft reference).

Like `verification_leases` this is a new table: `create_all` adds it before the strict drift check
runs, so no database needs a reset.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime
from agentboard.models.enums import RevealReason, enum_type


class SealedUpdate(Base):
    """One sealed row of a parallel verification batch."""

    __tablename__ = "sealed_updates"
    __table_args__ = (
        sa.Index("ix_sealed_updates_queue_id_revealed_at", "queue_id", "revealed_at"),
        sa.Index("ix_sealed_updates_round_status_id_revealed_at", "round_status_id", "revealed_at"),
    )

    status_update_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("status_updates.id", ondelete="CASCADE"),
        primary_key=True,
    )
    queue_id: Mapped[str] = mapped_column(
        sa.String(36), sa.ForeignKey("task_queues.id", ondelete="RESTRICT"), nullable=False
    )
    #: Soft reference (no FK) to the claim whose round the batch belongs to.
    round_status_id: Mapped[str] = mapped_column(sa.String(36), nullable=False)
    #: The batch identity: the queue's `assigned_at` of the batch.
    batch_started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: The batch deadline: from this instant a read treats the seal as revealed.
    sealed_until: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revealed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reveal_reason: Mapped[RevealReason | None] = mapped_column(
        enum_type(RevealReason, length=24), nullable=True
    )
