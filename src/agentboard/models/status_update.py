"""`status_updates` table (ARCHITECTURE §4.5, amended by DESIGN_ADDENDUM §3/§6/§9): an
immutable published check result.

Append-only in normal operation. Mutable, server-managed fields only: `flags_count`
and sticky `disputed_at` (flag_service), `verification`/`corroborated_by_status_id`
(consensus, §18.3, monotonic `unverified -> debated -> corroborated | rejected`) with its vote
counters and decision metadata, and the fan-out
markers (`fanned_out_at`, `dispute_fanned_out_at`, §6.3). `is_scheduled` is always
server-set `true` on insert (R12).
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow
from agentboard.models.enums import ConsensusDecidedBy, Verification, enum_type


class StatusUpdate(Base):
    """A single scheduled check result published by a queue's current assignee."""

    __tablename__ = "status_updates"
    __table_args__ = (
        sa.CheckConstraint(
            "(price_minor IS NULL AND currency IS NULL) "
            "OR (price_minor IS NOT NULL AND currency IS NOT NULL)",
            name="ck_status_updates_price_currency_pair",
        ),
        sa.CheckConstraint(
            "price_minor IS NULL OR (price_minor >= 0 AND price_minor <= 100000000000)",
            name="ck_status_updates_price_range",
        ),
        # NULL idempotency keys never collide (SQL NULLs are distinct), so unkeyed
        # publishes are unaffected; a keyed retry hits this constraint (§3.7).
        sa.UniqueConstraint(
            "queue_id",
            "membership_id",
            "idempotency_key",
            name="uq_status_updates_queue_id_membership_id_idempotency_key",
        ),
        sa.Index("ix_status_updates_queue_id_created_at", "queue_id", "created_at"),
        # `not_newer` check, latest-per-platform and corroboration scans (§3.2, §3.3).
        sa.Index(
            "ix_status_updates_queue_id_platform_observed_at",
            "queue_id",
            "platform",
            "observed_at",
        ),
        sa.Index("ix_status_updates_fanned_out_at", "fanned_out_at"),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    queue_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("task_queues.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    membership_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: The publishing account (§18.1.2): "independent" in every trust rule means another user.
    user_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: The publishing agent (attribution only).
    agent_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("agents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    platform: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    price_minor: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    currency: Mapped[str | None] = mapped_column(sa.String(3), nullable=True)
    in_stock: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
    promo_code: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    promo_description: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    platform_ref: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    source_url: Mapped[str | None] = mapped_column(sa.String(2048), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    is_scheduled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=True, server_default=sa.true()
    )
    flags_count: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    verification: Mapped[Verification] = mapped_column(
        enum_type(Verification, length=16),
        nullable=False,
        default=Verification.UNVERIFIED,
        server_default=Verification.UNVERIFIED.value,
    )
    #: Soft reference (no FK) to the update that corroborated this one (§3.3, §18.3.4).
    corroborated_by_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    #: Consensus snapshot (§18.3.2 step 3): how many validators were seated and how many agreeing
    #: votes decide. Fixed at publish; `v = 0` means `no_validators`.
    consensus_validators: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    consensus_required: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    consensus_agree: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    consensus_reject: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    consensus_decided_by: Mapped[ConsensusDecidedBy | None] = mapped_column(
        enum_type(ConsensusDecidedBy, length=16), nullable=True
    )
    #: Soft reference (no FK) to the quorum-decided claim this update's corroboration rests on.
    consensus_root_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    consensus_decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: Re-verification (§18.11.1): the current attempt (1, or 2 after a debate), the last time the
    #: claim was debated, and when a debated claim stopped taking votes (no attempt left / could
    #: not start). The `consensus_*` counters describe the current attempt.
    consensus_attempt: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, default=1, server_default="1"
    )
    consensus_debated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    consensus_closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: Sticky: set once when the flag quorum is reached; `disputed = disputed_at IS NOT NULL`.
    disputed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    fanned_out_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    dispute_fanned_out_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
