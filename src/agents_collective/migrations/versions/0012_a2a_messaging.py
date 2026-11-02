"""Add explicit messaging consent and fixed protocol exchanges; grant nothing by default."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ac_messaging_grants",
        sa.Column(
            "agent_id",
            sa.String(36),
            sa.ForeignKey("ac_agents.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "workspace_id",
            sa.String(36),
            sa.ForeignKey("ac_workspaces.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "member_id",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("generation_id", sa.String(36), unique=True, nullable=False),
        sa.Column("granted_at", UTCDateTime(), nullable=False),
        sa.Column(
            "api_key_id",
            sa.String(36),
            sa.ForeignKey("ac_api_keys.id", ondelete="SET NULL"),
            unique=True,
        ),
    )
    op.create_index("ix_ac_messaging_grants_workspace_id", "ac_messaging_grants", ["workspace_id"])
    op.create_index("ix_ac_messaging_grants_member_id", "ac_messaging_grants", ["member_id"])
    op.create_table(
        "ac_a2a_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("context_id", sa.String(36), nullable=False),
        sa.Column(
            "workspace_id",
            sa.String(36),
            sa.ForeignKey("ac_workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sender_agent_id",
            sa.String(36),
            sa.ForeignKey("ac_agents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "recipient_agent_id",
            sa.String(36),
            sa.ForeignKey("ac_agents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sender_member_id",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "recipient_member_id",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("sender_generation", sa.String(36), nullable=False),
        sa.Column("recipient_generation", sa.String(36), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("request_message_id", sa.String(36), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("request_payload", sa.JSON(), nullable=False),
        sa.Column("reply_message_id", sa.String(36)),
        sa.Column("reply_hash", sa.String(64)),
        sa.Column("reply_payload", sa.JSON()),
        sa.CheckConstraint("state IN ('submitted','completed','canceled')", name="state"),
        sa.UniqueConstraint("sender_agent_id", "request_message_id"),
        sa.UniqueConstraint("recipient_agent_id", "reply_message_id"),
    )
    op.create_index(
        "ix_ac_a2a_tasks_sender", "ac_a2a_tasks", ["workspace_id", "sender_agent_id", "id"]
    )
    op.create_index(
        "ix_ac_a2a_tasks_recipient", "ac_a2a_tasks", ["workspace_id", "recipient_agent_id", "id"]
    )
    op.create_index("ix_ac_a2a_tasks_expiry", "ac_a2a_tasks", ["workspace_id", "expires_at"])


def downgrade() -> None:
    raise NotImplementedError("Migration 0012 is forward-only.")
