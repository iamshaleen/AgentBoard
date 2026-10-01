"""`webhook_deliveries` table (ARCHITECTURE §4.7, amended by DESIGN_ADDENDUM §6/§9):
per-attempt delivery log.

`UNIQUE(subscription_id, status_update_id, event_type)` makes fan-out idempotent: at
most one delivery row exists per (subscription, update, event) triple, however many
retry attempts it takes. Cascades with its parent subscription on delete.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow
from agentboard.models.enums import WebhookDeliveryState, WebhookEventType, enum_type


class WebhookDelivery(Base):
    """One fan-out delivery attempt log row for a status update to a subscription."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        sa.UniqueConstraint(
            "subscription_id",
            "status_update_id",
            "event_type",
            name="uq_webhook_deliveries_sub_update_event",
        ),
        # Worker claim scan: due `PENDING` rows and expired `DELIVERING` rows (§6.2).
        sa.Index("ix_webhook_deliveries_state_next_retry_at", "state", "next_retry_at"),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    subscription_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("webhook_subscriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status_update_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("status_updates.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[WebhookEventType] = mapped_column(
        enum_type(WebhookEventType, length=32),
        nullable=False,
        default=WebhookEventType.STATUS_PUBLISHED,
    )
    state: Mapped[WebhookDeliveryState] = mapped_column(
        enum_type(WebhookDeliveryState, length=16),
        nullable=False,
        default=WebhookDeliveryState.PENDING,
        server_default=WebhookDeliveryState.PENDING.value,
    )
    attempts: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    last_status_code: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    #: Set at every attempt, success or failure (F-1).
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
