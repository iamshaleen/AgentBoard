"""Add human invitations and nullable browser join continuation without rebuilding auth."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ac_invites",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(36),
            sa.ForeignKey("ac_workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by_member",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("token_prefix", sa.String(8), nullable=False, unique=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("code_hmac", sa.String(64), nullable=False, unique=True),
        sa.Column("max_uses", sa.Integer(), nullable=False),
        sa.Column("uses", sa.Integer(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("revoked_at", UTCDateTime()),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("role IN ('member','viewer')", name="role"),
        sa.CheckConstraint(
            "max_uses BETWEEN 1 AND 50 AND uses BETWEEN 0 AND max_uses", name="uses"
        ),
        sa.CheckConstraint(
            "length(token_prefix) = 8 AND length(token_hash) = 64 AND length(code_hmac) = 64",
            name="digests",
        ),
    )
    op.create_index("ix_ac_invites_workspace_id", "ac_invites", ["workspace_id", "id"])
    op.create_table(
        "ac_invite_redemptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "invite_id",
            sa.String(36),
            sa.ForeignKey("ac_invites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "member_id",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("redeemed_at", UTCDateTime(), nullable=False),
        sa.UniqueConstraint("invite_id", "user_id", name="uq_ac_invite_redemptions_invite_user"),
    )
    for column in ("user_id", "member_id"):
        op.create_index("ix_ac_invite_redemptions_" + column, "ac_invite_redemptions", [column])
    op.create_table(
        "ac_join_pending",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("browser_token_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("invite_token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("consumed_at", UTCDateTime()),
        sa.CheckConstraint(
            "length(browser_token_hash) = 64 AND length(invite_token_hash) = 64", name="digests"
        ),
    )
    for column in ("expires_at", "consumed_at"):
        op.create_index("ix_ac_join_pending_" + column, "ac_join_pending", [column])
    # Inline ADD COLUMN constraints preserve inbound auth FKs and old values on SQLite.
    date_type = UTCDateTime().compile(dialect=op.get_bind().dialect)
    op.execute("ALTER TABLE ac_console_sessions ADD COLUMN pending_join_token_hash VARCHAR(64)")
    op.execute(
        "ALTER TABLE ac_console_sessions ADD COLUMN pending_join_expires_at "
        + date_type
        + " CONSTRAINT ck_ac_console_sessions_join_context_pair CHECK "
        "((pending_join_token_hash IS NULL AND pending_join_expires_at IS NULL) OR "
        "(pending_join_token_hash IS NOT NULL AND pending_join_expires_at IS NOT NULL))"
    )
    if op.get_bind().dialect.name == "sqlite":
        # SQLAlchemy cannot reflect inline SQLite FK names/options; rebuild only this leaf.
        with op.batch_alter_table("ac_login_pending") as batch:
            batch.add_column(sa.Column("join_pending_id", sa.String(36)))
            batch.create_foreign_key(
                "fk_ac_login_pending_join_pending",
                "ac_join_pending",
                ["join_pending_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch.create_check_constraint(
                "join_context_exclusive", "join_pending_id IS NULL OR oauth_pending_id IS NULL"
            )
    else:
        op.execute(
            "ALTER TABLE ac_login_pending ADD COLUMN join_pending_id VARCHAR(36) "
            "CONSTRAINT fk_ac_login_pending_join_pending REFERENCES ac_join_pending(id) "
            "ON DELETE SET NULL "
            "CONSTRAINT ck_ac_login_pending_join_context_exclusive CHECK "
            "(join_pending_id IS NULL OR oauth_pending_id IS NULL)"
        )


def downgrade() -> None:
    raise NotImplementedError("Migration 0010 is forward-only.")
