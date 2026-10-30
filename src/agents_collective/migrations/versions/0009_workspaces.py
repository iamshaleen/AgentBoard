"""Human-owned workspaces, active memberships, and transactional events."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ac_workspaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("brief_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "owner_user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("state", sa.String(16), nullable=False, server_default="active"),
        sa.Column("allow_self_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("secret_scan", sa.String(16), nullable=False, server_default="clean"),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("archived_at", UTCDateTime()),
        sa.Column("purge_after", UTCDateTime()),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 80", name="name_length"),
        sa.CheckConstraint("brief_version > 0", name="brief_version_positive"),
        sa.CheckConstraint("state IN ('active','archived','deleting')", name="state"),
        sa.CheckConstraint("secret_scan IN ('clean','suspected')", name="secret_scan"),
    )
    op.create_index(
        "ix_ac_workspaces_owner_state_id", "ac_workspaces", ["owner_user_id", "state", "id"]
    )
    op.create_table(
        "ac_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(36),
            sa.ForeignKey("ac_workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("participation_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("joined_at", UTCDateTime(), nullable=False),
        sa.Column("left_at", UTCDateTime()),
        sa.Column("revoked_at", UTCDateTime()),
        sa.Column("revoked_by", sa.String(36), sa.ForeignKey("ac_members.id", ondelete="RESTRICT")),
        sa.CheckConstraint("role IN ('owner','admin','member','viewer')", name="role"),
    )
    op.create_index(
        "uq_ac_members_active_workspace_user",
        "ac_members",
        ["workspace_id", "user_id"],
        unique=True,
        sqlite_where=sa.text("left_at IS NULL AND revoked_at IS NULL"),
        postgresql_where=sa.text("left_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "uq_ac_members_active_owner",
        "ac_members",
        ["workspace_id"],
        unique=True,
        sqlite_where=sa.text("role = 'owner' AND left_at IS NULL AND revoked_at IS NULL"),
        postgresql_where=sa.text("role = 'owner' AND left_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "ix_ac_members_user_workspace_active",
        "ac_members",
        ["user_id", "workspace_id"],
        sqlite_where=sa.text("left_at IS NULL AND revoked_at IS NULL"),
        postgresql_where=sa.text("left_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "ix_ac_members_workspace_joined_id", "ac_members", ["workspace_id", "joined_at", "id"]
    )
    op.create_index("ix_ac_members_revoked_by", "ac_members", ["revoked_by"])
    op.create_table(
        "ac_events",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("actor_member", sa.String(36)),
        sa.Column("actor_agent", sa.String(36)),
        sa.Column("refs", sa.JSON(), nullable=False),
        sa.Column("audience", sa.String(16), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
    )
    op.create_index("ix_ac_events_workspace_id", "ac_events", ["workspace_id", "id"])


def downgrade() -> None:
    raise NotImplementedError("Migration 0009 is forward-only.")
