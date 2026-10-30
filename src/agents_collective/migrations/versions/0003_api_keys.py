"""Expiring API credentials. Revision 0003, revises 0002."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ac_api_keys",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("key_prefix", sa.String(8), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("last_used_at", UTCDateTime()),
        sa.Column("revoked_at", UTCDateTime()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_api_keys")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["ac_users.id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_api_keys_user_id_ac_users"),
        ),
        sa.UniqueConstraint("key_prefix", name="uq_ac_api_keys_key_prefix"),
        sa.UniqueConstraint("key_hash", name="uq_ac_api_keys_key_hash"),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_ac_api_keys_expiry_after_creation")
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 40", name=op.f("ck_ac_api_keys_name_length")
        ),
    )
    op.create_index(
        "ix_ac_api_keys_user_terminal", "ac_api_keys", ["user_id", "revoked_at", "expires_at", "id"]
    )
    op.create_index("ix_ac_api_keys_user_expiry", "ac_api_keys", ["user_id", "expires_at", "id"])
    op.create_index("ix_ac_api_keys_user_created", "ac_api_keys", ["user_id", "created_at", "id"])


def downgrade() -> None:
    op.drop_table("ac_api_keys")
