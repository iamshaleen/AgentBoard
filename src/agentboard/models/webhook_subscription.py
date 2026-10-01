"""`webhook_subscriptions` table (ARCHITECTURE §4.4, amended by DESIGN_ADDENDUM §6/§9):
one webhook per membership."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow


class WebhookSubscription(Base):
    """A member's registered webhook endpoint + encrypted signing secret."""

    __tablename__ = "webhook_subscriptions"
    __table_args__ = (
        # Per-host subscription cap and round-robin claiming (§6.1, §6.2).
        sa.Index("ix_webhook_subscriptions_destination_host_active", "destination_host", "active"),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    membership_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("memberships.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    url: Mapped[str] = mapped_column(sa.String(2048), nullable=False)
    #: Lower-cased hostname of `url`, set at registration (§6.1).
    destination_host: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    secret_enc: Mapped[str] = mapped_column(sa.Text, nullable=False)
    active: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=True, server_default=sa.true()
    )
    #: +1 per failed attempt, reset on success; circuit opens at the configured limit (§6.2).
    consecutive_failures: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    #: Why the subscription was deactivated by the system (e.g. `circuit_open`).
    disabled_reason: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
