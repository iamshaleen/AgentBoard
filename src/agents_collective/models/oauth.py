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
        CheckConstraint(
            "(console_session_id IS NULL AND owner_user_id IS NULL) OR "
            "(console_session_id IS NOT NULL AND owner_user_id IS NOT NULL)",
            name="session_owner_pair",
        ),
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

    browser_nonce_hash: Mapped[str | None] = mapped_column(String(64))
    console_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_console_sessions.id", ondelete="CASCADE", name="fk_ac_oauth_pending_session")
    )
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_users.id", ondelete="CASCADE", name="fk_ac_oauth_pending_owner")
    )


class OAuthConsent(Base):
    """Durable explicit grant; activated grants outlive browser sessions."""

    __tablename__ = "ac_oauth_consents"
    __table_args__ = (
        CheckConstraint("scope = 'collective'", name="collective_scope"),
        CheckConstraint("issuance_expires_at > approved_at", name="expiry_after_approval"),
        CheckConstraint(
            (
                "(lifecycle = 'issued' AND activated_at IS NULL AND terminal_at IS"
                " NULL AND revoked_at IS NULL) OR "
            )
            + (
                "(lifecycle = 'active' AND activated_at IS NOT NULL AND terminal_a"
                "t IS NULL AND revoked_at IS NULL) OR "
            )
            + (
                "(lifecycle = 'abandoned' AND activated_at IS NULL AND terminal_at"
                " IS NOT NULL AND terminal_at = issuance_expires_at AND revoked_at"
                " IS NULL) OR "
            )
            + (
                "(lifecycle = 'revoked' AND revoked_at IS NOT NULL AND terminal_at"
                " IS NOT NULL AND terminal_at = revoked_at)"
            ),
            name="lifecycle_state",
        ),
        CheckConstraint(
            "ownership_released_at IS NULL OR (lifecycle = 'revoked' AND activated_at IS NOT NULL)",
            name="ownership_release",
        ),
        Index("ix_ac_oauth_consent_issuance", "lifecycle", "issuance_expires_at", "id"),
        Index("ix_ac_oauth_consent_terminal", "lifecycle", "terminal_at", "id"),
        Index(
            "ix_ac_oauth_consent_owner_issuance",
            "owner_user_id",
            "client_id",
            "lifecycle",
            "issuance_expires_at",
            "id",
        ),
        Index(
            "ix_ac_oauth_consent_owner_terminal",
            "owner_user_id",
            "client_id",
            "lifecycle",
            "terminal_at",
            "id",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="CASCADE"), nullable=False
    )
    client_id: Mapped[str] = mapped_column(
        ForeignKey("ac_oauth_clients.client_id", ondelete="CASCADE"), nullable=False
    )
    console_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_console_sessions.id", ondelete="SET NULL")
    )
    originating_session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    resource: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    approved_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    issuance_expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    lifecycle: Mapped[str] = mapped_column(String(16), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    terminal_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    ownership_released_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class OAuthAuthorizationCode(Base):
    """One-use hashed code; token insertion must share its consuming transaction."""

    __tablename__ = "ac_oauth_authorization_codes"
    __table_args__ = (
        CheckConstraint("scope = 'collective'", name="collective_scope"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint("length(code_hash) = 64", name="hash_length"),
        CheckConstraint("length(code_challenge) = 43", name="challenge_length"),
        Index("ix_ac_oauth_code_expiry", "expires_at", "id"),
        Index("ix_ac_oauth_code_consent", "consent_id", "id"),
        Index("ix_ac_oauth_code_owner_expiry", "owner_user_id", "client_id", "expires_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    consent_id: Mapped[str] = mapped_column(
        ForeignKey("ac_oauth_consents.id", ondelete="CASCADE"), nullable=False
    )
    client_id: Mapped[str] = mapped_column(
        ForeignKey("ac_oauth_clients.client_id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[str] = mapped_column(
        ForeignKey("ac_users.id", ondelete="CASCADE"), nullable=False
    )
    console_session_id: Mapped[str] = mapped_column(
        ForeignKey("ac_console_sessions.id", ondelete="CASCADE", name="fk_ac_oauth_code_session"),
        nullable=False,
    )
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    redirect_uri_provided_explicitly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    resource: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    code_challenge: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
