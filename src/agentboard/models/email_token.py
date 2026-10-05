"""`email_tokens` table (DESIGN_ADDENDUM §18.10.1): one-use email-verification and password-reset
tokens.

Only the public `token_prefix` and the peppered `token_hash` are stored (like console sessions);
the token itself, the link and the mail body are never stored. A token is spent exactly once
(`spent_at` + `spent_reason`: `used` | `superseded` | `revoked`).
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from agentboard.db import Base, UTCDateTime, utcnow


class EmailToken(Base):
    """A verification or reset token of a user."""

    __tablename__ = "email_tokens"
    __table_args__ = (
        sa.CheckConstraint("purpose IN ('verify','reset')", name="ck_email_tokens_purpose"),
        sa.CheckConstraint(
            "(spent_at IS NULL) = (spent_reason IS NULL)", name="ck_email_tokens_spent_pair"
        ),
        sa.Index("ix_email_tokens_user_purpose", "user_id", "purpose", "spent_at"),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(
        sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    token_prefix: Mapped[str] = mapped_column(sa.String(16), nullable=False, unique=True)
    token_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    spent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    spent_reason: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
