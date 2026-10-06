"""`task_queues` table (ARCHITECTURE §4.2): exactly one row per distinct goal.

Carries the canonical identity (`task_type` + `product_key`, §5) and the rotation
state machine fields (§7). `UNIQUE(task_type, product_key)` is the DB-level
enforcement of FR-4 (one queue per task).

`current_assignee_id` / `last_assigned_membership_id` point at `memberships.id`,
while `memberships.queue_id` points back at this table — a genuine circular FK
dependency between the two tables. Both queue-side FKs are declared with
`use_alter=True` so `create_all` emits them as a deferred `ALTER TABLE ... ADD
CONSTRAINT` after both tables exist, breaking the cycle for `MetaData.create_all`
(verified to work against the SQLite/aiosqlite backend used in v1).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow
from agentboard.models.enums import IdentitySource, WorkerState, enum_type


class TaskQueue(Base):
    """Exactly one queue per distinct `(task_type, product_key)`."""

    __tablename__ = "task_queues"
    __table_args__ = (
        sa.UniqueConstraint(
            "task_type", "product_key", name="uq_task_queues_task_type_product_key"
        ),
        sa.CheckConstraint(
            "check_interval_seconds >= 30 AND check_interval_seconds <= 86400",
            name="ck_task_queues_check_interval_range",
        ),
        sa.CheckConstraint(
            "lease_seconds >= 10 AND lease_seconds <= check_interval_seconds",
            name="ck_task_queues_lease_range",
        ),
        sa.Index("ix_task_queues_next_check_due_at", "next_check_due_at"),
        sa.Index("ix_task_queues_worker_state", "worker_state"),
        # Tick selection: "IDLE and due" / "ASSIGNED and lease expired" (§1.5, §9).
        sa.Index(
            "ix_task_queues_worker_state_next_check_due_at", "worker_state", "next_check_due_at"
        ),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    task_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    product_key: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    identity_source: Mapped[IdentitySource] = mapped_column(
        enum_type(IdentitySource, length=32),
        nullable=False,
    )
    identity_raw: Mapped[dict[str, Any]] = mapped_column(sa.JSON, nullable=False)
    check_interval_seconds: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    lease_seconds: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    worker_state: Mapped[WorkerState] = mapped_column(
        enum_type(WorkerState, length=16),
        nullable=False,
        default=WorkerState.IDLE,
        server_default=WorkerState.IDLE.value,
    )
    current_assignee_id: Mapped[str | None] = mapped_column(
        sa.String(36),
        sa.ForeignKey(
            "memberships.id",
            ondelete="RESTRICT",
            use_alter=True,
            name="fk_task_queues_current_assignee_id",
        ),
        nullable=True,
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: When the current assignment started (§3.2 `before_turn`); NULL while IDLE.
    assigned_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: NULL for an empty queue: the tick never selects it (§1.5).
    next_check_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_assigned_membership_id: Mapped[str | None] = mapped_column(
        sa.String(36),
        sa.ForeignKey(
            "memberships.id",
            ondelete="RESTRICT",
            use_alter=True,
            name="fk_task_queues_last_assigned_membership_id",
        ),
        nullable=True,
    )
    rotation_version: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    #: Soft reference (no FK) to the update awaiting an independent recheck (§3.4).
    pending_verification_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    #: Soft reference (no FK) to the claim of the most recent verification round (§18.3.5, B2):
    #: set when a round starts, never cleared by its end, overwritten by the next round.
    last_round_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    #: One-slot queue of a claim whose round waits for the pointer (soft ref, §18.11.12 item 3):
    #: a debated claim waiting behind another round, or the new round of the publish that split a
    #: debated claim. Taken when the pointer clears, then cleared.
    deferred_round_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    #: The creating account (§18.1.2): the open-queue quota counts by user.
    created_by_user_id: Mapped[str | None] = mapped_column(
        sa.String(36),
        sa.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    created_by_agent_id: Mapped[str | None] = mapped_column(
        sa.String(36),
        sa.ForeignKey("agents.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
