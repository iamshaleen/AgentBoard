"""`status_validators` table (DESIGN_ADDENDUM §18.3.9): the validator seats of one claim.

Written at publish (the snapshot, §18.3.2 step 3) and again by a re-verification (§18.11.1, a
new `attempt`): one row per goal-met member of another user, at most `CONSENSUS_MAX_VALIDATORS`.
The only later writes are the vote (`vote`, `voted_at`, `attestation_status_id`) and `skipped_at`,
both through a conditional `UPDATE ... WHERE vote IS NULL AND skipped_at IS NULL` so a vote is
written at most once (INV-10, S3). Rows cascade with their status update (retention, §6.5).
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow
from agentboard.models.enums import ConsensusVote, enum_type


class StatusValidator(Base):
    """One validator seat on one claim."""

    __tablename__ = "status_validators"
    __table_args__ = (
        sa.UniqueConstraint(
            "status_update_id",
            "attempt",
            "user_id",
            name="uq_status_validators_status_update_id_attempt_user_id",
        ),
        sa.UniqueConstraint(
            "status_update_id",
            "attempt",
            "position",
            name="uq_status_validators_status_update_id_attempt_position",
        ),
        sa.Index("ix_status_validators_membership_id", "membership_id"),
        sa.Index("ix_status_validators_user_id", "user_id"),
    )

    status_update_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("status_updates.id", ondelete="CASCADE"),
        primary_key=True,
    )
    #: Verification attempt of the claim this seat belongs to (1, or 2 after a debate, §18.11.1).
    attempt: Mapped[int] = mapped_column(
        sa.SmallInteger, primary_key=True, default=1, server_default="1", autoincrement=False
    )
    membership_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("memberships.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    user_id: Mapped[str] = mapped_column(
        sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    vote: Mapped[ConsensusVote | None] = mapped_column(
        enum_type(ConsensusVote, length=8), nullable=True
    )
    #: Soft reference (no FK) to the update whose observation cast the vote.
    attestation_status_id: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    voted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    skipped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
