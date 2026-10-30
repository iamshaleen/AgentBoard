"""Dormant public OAuth client metadata; no registration policy or credentials."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime, utcnow


class OAuthClient(Base):
    __tablename__ = "ac_oauth_clients"
    __table_args__ = (CheckConstraint("length(client_id) > 0", name="client_id_nonempty"),)

    client_id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_metadata: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class OAuthPendingAuthorization(Base):
    """Anonymous pending intent. Expiry is logical; physical cleanup is opportunistic."""

    __tablename__ = "ac_oauth_pending_authorizations"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint("scope = 'collective'", name="collective_scope"),
        CheckConstraint("length(code_challenge) = 43", name="challenge_length"),
        Index("ix_ac_oauth_pending_expiry", "expires_at", "id"),
        Index("ix_ac_oauth_pending_client_expiry", "client_id", "expires_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    handle_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    client_id: Mapped[str] = mapped_column(
        ForeignKey("ac_oauth_clients.client_id", ondelete="CASCADE"), nullable=False
    )
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    redirect_uri_provided_explicitly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    resource: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    code_challenge: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
