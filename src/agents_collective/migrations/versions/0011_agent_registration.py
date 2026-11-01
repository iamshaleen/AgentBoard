"""Add owned agents and explicit read grants; existing credentials gain no authority."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ac_agents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column(
            "oauth_family_id",
            sa.String(36),
            sa.ForeignKey("ac_oauth_token_families.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("disabled_at", UTCDateTime()),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        sa.UniqueConstraint("user_id", "name"),
    )
    op.create_index("ix_ac_agents_user_id", "ac_agents", ["user_id", "id"])
    op.create_table(
        "ac_agent_workspaces",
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
        sa.Column("permission", sa.String(32), nullable=False),
        sa.Column("granted_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("permission = 'workspace:read'", name="permission"),
    )
    op.create_index("ix_ac_agent_workspaces_workspace_id", "ac_agent_workspaces", ["workspace_id"])
    op.create_index("ix_ac_agent_workspaces_member_id", "ac_agent_workspaces", ["member_id"])


def downgrade() -> None:
    raise NotImplementedError("Migration 0011 is forward-only.")
