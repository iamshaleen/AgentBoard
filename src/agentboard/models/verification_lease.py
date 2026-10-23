"""`verification_leases` table (DESIGN_ADDENDUM §20, T-235): one lease of a parallel batch.

When a claim needs votes, the rotation asks the `k` validators that can decide it at the same
time (`policy.verification_batch_size`). The queue row stays the single source of the **deadline**
(`lease_expires_at`, D-B) and of the **batch identity**; this table holds one row per leaseholder,
so each validator has its own lease: its own consumption (by its own publish, atomically, in the
publish SAVEPOINT) and its own miss accounting.

**Batch identity.** A queue is in a batch iff it is `ASSIGNED`, has no `current_assignee_id` and a
`pending_verification_status_id`; a lease row belongs to that batch iff it is open
(`ended_at IS NULL`), its `status_update_id` is the pointer and `granted_at` equals the queue's
`assigned_at`. A stale open row (for example after a code rollback and re-upgrade) is therefore
harmless, and the next grant closes any as `abandoned`.

**No migration (D-A).** This is a new table, so `create_all` adds it on every existing SQLite and
Postgres database before the strict drift check runs; older code ignores the extra table. The
primary key `(status_update_id, attempt, membership_id)` mirrors the seat: one lease per seat,
ever. Rows cascade with their claim (retention, like `status_validators`).
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime
from agentboard.models.enums import LeaseEndReason, enum_type


class VerificationLease(Base):
    """One leaseholder of one parallel verification batch."""

    __tablename__ = "verification_leases"
    __table_args__ = (sa.Index("ix_verification_leases_queue_id_ended_at", "queue_id", "ended_at"),)

    status_update_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("status_updates.id", ondelete="CASCADE"),
        primary_key=True,
    )
    attempt: Mapped[int] = mapped_column(
        sa.SmallInteger, primary_key=True, default=1, server_default="1", autoincrement=False
    )
    membership_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("memberships.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    queue_id: Mapped[str] = mapped_column(
        sa.String(36), sa.ForeignKey("task_queues.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    #: Equals `task_queues.assigned_at` of its batch (the batch identity).
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: `length=24`: `sa.Enum` refuses a length below its longest value (`expired_uncharged`, 17).
    end_reason: Mapped[LeaseEndReason | None] = mapped_column(
        enum_type(LeaseEndReason, length=24), nullable=True
    )
