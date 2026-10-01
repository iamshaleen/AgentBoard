"""`server_heartbeats` table (DESIGN_ADDENDUM §1.11, T-115 DR-2): when the server last ran.

One row per named heartbeat (`name = "rotation"`), written by the rotation tick at the end of
every pass and on graceful shutdown. At startup `rotation.recovery` compares it with the clock to
measure how long the server was down and pauses the leases that were running at that time.
A new table (no schema change to an existing one): `create_all` adds it to an existing database.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime

#: The only heartbeat name in use (written by the rotation tick).
ROTATION_HEARTBEAT = "rotation"


class ServerHeartbeat(Base):
    """The last time the named background job was known to be alive."""

    __tablename__ = "server_heartbeats"

    name: Mapped[str] = mapped_column(sa.String(32), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
