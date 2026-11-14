"""Add the per-recipient A2A delivery journal."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ac_a2a_delivery_heads",
        sa.Column(
            "workspace_id",
            sa.String(36),
            sa.ForeignKey("ac_workspaces.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "recipient_agent_id",
            sa.String(36),
            sa.ForeignKey("ac_agents.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "ac_a2a_delivery_events",
        sa.Column(
            "workspace_id",
            sa.String(36),
            sa.ForeignKey("ac_workspaces.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "recipient_agent_id",
            sa.String(36),
            sa.ForeignKey("ac_agents.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.BigInteger(), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(36),
            sa.ForeignKey("ac_a2a_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("recipient_generation", sa.String(36), nullable=False),
        sa.CheckConstraint("kind IN ('submitted','completed','canceled')", name="kind"),
        sa.UniqueConstraint("task_id", "kind"),
    )


def downgrade() -> None:
    op.drop_table("ac_a2a_delivery_events")
    op.drop_table("ac_a2a_delivery_heads")
