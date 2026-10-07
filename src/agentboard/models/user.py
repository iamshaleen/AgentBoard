"""`users` table (DESIGN_ADDENDUM §18.1.2): a person's account.

The user is the **principal** of the whole system (D-1): it owns the API key, the password, the
quotas and the rate-limit buckets; agents are its named bots (`agents.user_id`). The key is
stored twice (§18.1.11): `key_prefix` + `key_hash` (peppered sha256, the only thing
authentication reads) and `key_enc` (Fernet ciphertext of the full key, so the owner can view it
again after re-entering the password; NULL when it was created without `API_KEY_ENC_KEY`).
`password_hash` NULL means "no console login" (a key-only user created by the operator CLI).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from agentboard.db import Base, UTCDateTime, utcnow

if TYPE_CHECKING:
    from agentboard.models.agent import Agent


class User(Base):
    """A person's account: email + password, one API key shared by all of their agents."""

    __tablename__ = "users"
    __table_args__ = (
        sa.CheckConstraint(
            "(key_prefix IS NULL) = (key_hash IS NULL)", name="ck_users_key_prefix_hash_pair"
        ),
    )

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True, default=lambda: str(uuid4()))
    #: Stored trimmed and lower-cased (`security.passwords.normalise_email`).
    email: Mapped[str] = mapped_column(sa.String(254), nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    key_prefix: Mapped[str | None] = mapped_column(
        sa.String(32), nullable=True, unique=True, index=True
    )
    key_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: Fernet ciphertext of the full API key (§18.1.11); NULL = not viewable.
    key_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    key_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    key_rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    key_revealed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    disabled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    disabled_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    #: NULL = the email address is not confirmed yet (§18.10.1).
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    agents: Mapped[list[Agent]] = relationship(back_populates="user", foreign_keys="Agent.user_id")
