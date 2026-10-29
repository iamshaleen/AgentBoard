"""Local identity and hosted Google login state.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ac_users",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("display_name", sa.String(200)),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("disabled_at", UTCDateTime()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_users")),
    )
    op.create_table(
        "ac_identities",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("issuer", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(36), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["ac_users.id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_identities_user_id_ac_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_identities")),
        sa.UniqueConstraint("issuer", "subject", name="uq_ac_identities_issuer_subject"),
    )
    op.create_index(op.f("ix_ac_identities_user_id"), "ac_identities", ["user_id"])
    op.create_table(
        "ac_console_sessions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("token_prefix", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("csrf_hash", sa.String(64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("revoked_at", UTCDateTime()),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["ac_users.id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_console_sessions_user_id_ac_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_console_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_ac_console_sessions_token_hash")),
    )
    op.create_index(
        op.f("ix_ac_console_sessions_token_prefix"), "ac_console_sessions", ["token_prefix"]
    )
    op.create_index("ix_ac_console_sessions_expires_at", "ac_console_sessions", ["expires_at"])
    op.create_index("ix_ac_console_sessions_revoked_at", "ac_console_sessions", ["revoked_at"])
    op.create_index(
        "ix_ac_console_sessions_user_created", "ac_console_sessions", ["user_id", "created_at"]
    )
    op.create_table(
        "ac_login_pending",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("browser_token_hash", sa.String(64), nullable=False),
        sa.Column("verifier_enc", sa.String(512), nullable=False),
        sa.Column("return_path", sa.String(32), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("consumed_at", UTCDateTime()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_login_pending")),
        sa.UniqueConstraint(
            "browser_token_hash", name=op.f("uq_ac_login_pending_browser_token_hash")
        ),
    )
    op.create_index("ix_ac_login_pending_expires_at", "ac_login_pending", ["expires_at"])
    op.create_index("ix_ac_login_pending_consumed_at", "ac_login_pending", ["consumed_at"])
    op.create_table(
        "ac_auth_admission",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_ac_auth_admission_id_is_singleton")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_auth_admission")),
    )
    op.get_bind().execute(sa.text("INSERT INTO ac_auth_admission (id) VALUES (1)"))


def downgrade() -> None:
    op.drop_table("ac_auth_admission")
    op.drop_index("ix_ac_login_pending_consumed_at", table_name="ac_login_pending")
    op.drop_index("ix_ac_login_pending_expires_at", table_name="ac_login_pending")
    op.drop_table("ac_login_pending")
    op.drop_index("ix_ac_console_sessions_user_created", table_name="ac_console_sessions")
    op.drop_index("ix_ac_console_sessions_revoked_at", table_name="ac_console_sessions")
    op.drop_index("ix_ac_console_sessions_expires_at", table_name="ac_console_sessions")
    op.drop_index(op.f("ix_ac_console_sessions_token_prefix"), table_name="ac_console_sessions")
    op.drop_table("ac_console_sessions")
    op.drop_index(op.f("ix_ac_identities_user_id"), table_name="ac_identities")
    op.drop_table("ac_identities")
    op.drop_table("ac_users")
