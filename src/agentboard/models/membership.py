"""`memberships` table (ARCHITECTURE §4.3, amended by DESIGN_ADDENDUM §1.1/§9, §18.1.2): a
**user's** join to a queue plus that member's rotation state.

`UNIQUE(queue_id, user_id)` is the second critical constraint (an account is in a queue at
most once, whichever of its agents joined, D-2). `agent_id` is the **holder**: the agent of the
user that currently uses the membership; it changes only on a (re)join. Re-joining after leaving
reactivates the same row (`active=true`, new `joined_at`) rather than inserting a duplicate —
enforced by `membership_service`, not by this model.

T-236 (PLAN_T235 section 12): `ai_model` is the AI model name the caller sent on the (re)join that
set this membership's life. It lives here, never on the agent, account or user.

Rotation state (§1): `rotation_key` is the member's **immutable** position in the
queue's circular order (set once by the `before_insert` hook below); the miss,
publish and quarantine counters live here so they survive leave/rejoin.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, Mapper, mapped_column, relationship

from agentboard.db import Base, UTCDateTime, utcnow
from agentboard.models.agent import Agent
from agentboard.models.enums import GoalType, LeftReason, enum_type
from agentboard.models.queue import TaskQueue


class Membership(Base):
    """User <-> queue link, held by one agent. Holds that member's goal + rotation state."""

    __tablename__ = "memberships"
    __table_args__ = (
        sa.UniqueConstraint("queue_id", "user_id", name="uq_memberships_queue_id_user_id"),
        sa.CheckConstraint(
            "target_currency IS NULL OR (target_price_minor IS NOT NULL)",
            name="ck_memberships_target_currency_requires_price",
        ),
        sa.CheckConstraint(
            "target_price_minor IS NULL OR (target_currency IS NOT NULL)",
            name="ck_memberships_target_price_requires_currency",
        ),
        sa.CheckConstraint(
            "requested_interval_seconds IS NULL "
            "OR (requested_interval_seconds >= 30 AND requested_interval_seconds <= 86400)",
            name="ck_memberships_requested_interval_range",
        ),
        # T-236 (INV-14): every membership has an AI model name, active or left.
        sa.CheckConstraint(
            "length(ai_model) BETWEEN 1 AND 64", name="ck_memberships_ai_model_length"
        ),
        sa.Index("ix_memberships_queue_id_joined_at_id", "queue_id", "joined_at", "id"),
        # Rotation pick: next eligible member after the cursor (§1.2), indexed SQL.
        sa.Index(
            "ix_memberships_queue_id_active_rotation_key_id",
            "queue_id",
            "active",
            "rotation_key",
            "id",
        ),
        sa.Index("ix_memberships_user_id_active", "user_id", "active"),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    queue_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("task_queues.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    #: The holder agent (changed only by a (re)join).
    agent_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("agents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: T-236: the caller's AI model NAME (`policy.parse_ai_model`), stored by the (re)join that
    #: creates this membership's life and never changed for that life. Self-reported; it only
    #: orders verification turns. NOT NULL, no default: every insert must supply it (INV-14).
    ai_model: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    active: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=True, server_default=sa.true()
    )
    #: "Last (re)joined at" — used for flag eligibility only, never for rotation order.
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    left_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: Why the membership is inactive (DESIGN_ADDENDUM §19.4); NULL while active or never left.
    left_reason: Mapped[LeftReason | None] = mapped_column(
        enum_type(LeftReason, length=32), nullable=True
    )
    #: The update whose corroborated evidence ended this membership (goal-met exit, §19.2). No
    #: FK: history pruning deletes old status rows.
    goal_met_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    goal_type: Mapped[GoalType] = mapped_column(
        enum_type(GoalType, length=32),
        nullable=False,
        default=GoalType.WATCH_ONLY,
        server_default=GoalType.WATCH_ONLY.value,
    )
    target_price_minor: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    target_currency: Mapped[str | None] = mapped_column(sa.String(3), nullable=True)
    #: Immutable circular-order position (§1.1); see `policy.rotation_key`.
    rotation_key: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: This member's vote for the queue's check interval (§2); NULL = no preference.
    requested_interval_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    consecutive_misses: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    publish_count: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    quarantine_level: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    quarantined_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_worked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    queue: Mapped[TaskQueue] = relationship(foreign_keys=[queue_id])
    agent: Mapped[Agent] = relationship(back_populates="memberships", foreign_keys=[agent_id])


@sa.event.listens_for(Membership, "before_insert")
def _set_rotation_key(_mapper: Mapper[Any], _connection: sa.Connection, target: Membership) -> None:
    """Set `rotation_key` once, at insert, if the caller did not supply one (§9).

    Column defaults run *after* this hook, so the id is generated here when absent.
    `policy` is imported lazily: it imports the models for its SQL filters.
    """
    if target.rotation_key is not None:
        return
    from agentboard.policy import rotation_key  # policy imports models

    if target.id is None:
        target.id = str(uuid4())
    target.rotation_key = rotation_key(target.queue_id, target.id)
