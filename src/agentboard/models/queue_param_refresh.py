"""`queue_param_refresh` table (DESIGN_ADDENDUM §2, T-116 DR-3): queues whose effective
interval/lease the SERVER must recompute.

The server's current settings are the single source for a queue's effective parameters. A
process that is not the server (the operator CLI) therefore never computes them: when it changes
a queue's membership it inserts the queue id here, and the rotation tick recomputes the queue with
the server's settings and deletes the row. One row per queue (enqueueing twice is a no-op).
A new table (no schema change to an existing one): `create_all` adds it to an existing database.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow


class QueueParamRefresh(Base):
    """A queue waiting for the server to recompute its effective interval/lease."""

    __tablename__ = "queue_param_refresh"

    queue_id: Mapped[str] = mapped_column(sa.String(36), primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
