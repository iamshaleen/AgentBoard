"""Durable bounded opaque OAuth credentials (unmounted local composition)."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ac_oauth_token_families",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "consent_id",
            sa.String(36),
            sa.ForeignKey("ac_oauth_consents.id", ondelete="RESTRICT"),
            unique=True,
            nullable=False,
        ),
        sa.Column(
            "owner_user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            sa.Text(),
            sa.ForeignKey("ac_oauth_clients.client_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("refresh_expires_at", UTCDateTime(), nullable=False),
        sa.Column("retention_expires_at", UTCDateTime(), nullable=False),
        sa.Column("current_generation", sa.Integer(), nullable=False),
        sa.Column("revoked_at", UTCDateTime()),
        sa.CheckConstraint("scope = 'collective'", name="collective_scope"),
        sa.CheckConstraint("refresh_expires_at > created_at", name="expiry_after_creation"),
        sa.CheckConstraint(
            "retention_expires_at > refresh_expires_at", name="retention_after_expiry"
        ),
        sa.CheckConstraint("current_generation >= 0", name="generation_nonnegative"),
    )
    op.create_index(
        "ix_ac_oauth_family_retention", "ac_oauth_token_families", ["retention_expires_at", "id"]
    )
    op.create_index(
        "ix_ac_oauth_family_owner", "ac_oauth_token_families", ["owner_user_id", "client_id"]
    )
    op.create_table(
        "ac_oauth_token_pairs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "family_id",
            sa.String(36),
            sa.ForeignKey("ac_oauth_token_families.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("access_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("refresh_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("access_expires_at", UTCDateTime(), nullable=False),
        sa.Column("refresh_expires_at", UTCDateTime(), nullable=False),
        sa.Column("rotated_at", UTCDateTime()),
        sa.Column("revoked_at", UTCDateTime()),
        sa.Column("successor_id", sa.String(36)),
        sa.Column("successor_enc", sa.Text()),
        sa.Column("grace_expires_at", UTCDateTime()),
        sa.UniqueConstraint("family_id", "generation"),
        sa.CheckConstraint("generation >= 0", name="generation_nonnegative"),
        sa.CheckConstraint(
            "length(access_hash) = 64 AND length(refresh_hash) = 64", name="hash_lengths"
        ),
        sa.CheckConstraint(
            "access_expires_at > created_at AND refresh_expires_at > created_at",
            name="expiry_after_creation",
        ),
        sa.CheckConstraint(
            "(successor_enc IS NULL AND grace_expires_at IS NULL) OR "
            "(successor_enc IS NOT NULL AND grace_expires_at IS NOT NULL "
            "AND rotated_at IS NOT NULL AND successor_id IS NOT NULL)",
            name="grace_state",
        ),
        sa.CheckConstraint(
            "(rotated_at IS NULL AND successor_id IS NULL) OR "
            "(rotated_at IS NOT NULL AND successor_id IS NOT NULL)",
            name="rotation_state",
        ),
    )
    op.create_index(
        "ix_ac_oauth_pair_generation", "ac_oauth_token_pairs", ["family_id", "generation"]
    )
    op.create_index("ix_ac_oauth_pair_grace", "ac_oauth_token_pairs", ["grace_expires_at"])


def downgrade() -> None:
    # Credential-bearing rollback requires separate retirement/backup planning.
    op.drop_table("ac_oauth_token_pairs")
    op.drop_table("ac_oauth_token_families")
