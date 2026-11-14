"""Explicit messaging consent and bounded two-message protocol exchanges."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime, utcnow


class MessagingGrant(Base):
    __tablename__ = "ac_messaging_grants"
    __table_args__ = (
        Index("ix_ac_messaging_grants_workspace_id", "workspace_id"),
        Index("ix_ac_messaging_grants_member_id", "member_id"),
    )

    agent_id: Mapped[str] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    generation_id: Mapped[str] = mapped_column(String(36), unique=True)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    api_key_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_api_keys.id", ondelete="SET NULL"), unique=True
    )


class A2ATask(Base):
    __tablename__ = "ac_a2a_tasks"
    __table_args__ = (
        CheckConstraint("state IN ('submitted','completed','canceled')", name="state"),
        UniqueConstraint("sender_agent_id", "request_message_id"),
        UniqueConstraint("recipient_agent_id", "reply_message_id"),
        Index("ix_ac_a2a_tasks_sender", "workspace_id", "sender_agent_id", "id"),
        Index("ix_ac_a2a_tasks_recipient", "workspace_id", "recipient_agent_id", "id"),
        Index("ix_ac_a2a_tasks_expiry", "workspace_id", "expires_at"),
        Index("ix_ac_a2a_tasks_expiry_id", "expires_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    context_id: Mapped[str] = mapped_column(String(36))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("ac_workspaces.id", ondelete="CASCADE"))
    sender_agent_id: Mapped[str] = mapped_column(ForeignKey("ac_agents.id", ondelete="CASCADE"))
    recipient_agent_id: Mapped[str] = mapped_column(ForeignKey("ac_agents.id", ondelete="CASCADE"))
    sender_member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    recipient_member_id: Mapped[str] = mapped_column(
        ForeignKey("ac_members.id", ondelete="RESTRICT")
    )
    sender_generation: Mapped[str] = mapped_column(String(36))
    recipient_generation: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    state: Mapped[str] = mapped_column(String(16))
    request_message_id: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    request_payload: Mapped[dict[str, object]] = mapped_column(JSON)
    reply_message_id: Mapped[str | None] = mapped_column(String(36))
    reply_hash: Mapped[str | None] = mapped_column(String(64))
    reply_payload: Mapped[dict[str, object] | None] = mapped_column(JSON)


class A2ADeliveryHead(Base):
    __tablename__ = "ac_a2a_delivery_heads"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    recipient_agent_id: Mapped[str] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(BigInteger)


class A2ADeliveryEvent(Base):
    __tablename__ = "ac_a2a_delivery_events"
    __table_args__ = (
        CheckConstraint("kind IN ('submitted','completed','canceled')", name="kind"),
        UniqueConstraint("task_id", "kind"),
    )

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("ac_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    recipient_agent_id: Mapped[str] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("ac_a2a_tasks.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column()
    recipient_generation: Mapped[str] = mapped_column(String(36))


class A2AListener(Base):
    __tablename__ = "ac_a2a_listeners"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agent_id", "workspace_id"],
            ["ac_messaging_grants.agent_id", "ac_messaging_grants.workspace_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("(fence IS NULL) = (lease_expires_at IS NULL)", name="lease_pair"),
    )

    agent_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    generation_id: Mapped[str] = mapped_column(String(36))
    key_prefix: Mapped[str] = mapped_column(String(8), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    fence: Mapped[str | None] = mapped_column(String(36))
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
