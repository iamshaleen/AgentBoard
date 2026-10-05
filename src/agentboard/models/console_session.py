"""`console_sessions` table (DESIGN_ADDENDUM §18.1.2): a console login.

A session is a bearer token (`abs_<8>_<43>`) held by the browser exactly like an API key (no
cookies, D-3). Only its peppered hash is stored. It authenticates reads and the account routes
only (`security.auth`); it expires at `expires_at` (absolute) or after
`SESSION_IDLE_SECONDS` without use (`last_used_at`, written at most once per 300 s), and is
revoked (`revoked_at`) by logout, a password change or a user disable.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow


class ConsoleSession(Base):
    """One console login of a user."""

    __tablename__ = "console_sessions"

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(
        sa.String(36),
        sa.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    token_prefix: Mapped[str] = mapped_column(sa.String(16), nullable=False, unique=True)
    token_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_used_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
