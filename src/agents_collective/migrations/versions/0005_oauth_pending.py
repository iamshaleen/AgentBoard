"""Anonymous pending OAuth requests. Revision 0005, revises 0004."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ac_oauth_pending_authorizations",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("handle_hash", sa.String(64), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("redirect_uri_provided_explicitly", sa.Boolean(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("code_challenge", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_oauth_pending_authorizations")),
        sa.UniqueConstraint(
            "handle_hash", name=op.f("uq_ac_oauth_pending_authorizations_handle_hash")
        ),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["ac_oauth_clients.client_id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_oauth_pending_authorizations_client_id_ac_oauth_clients"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_ac_oauth_pending_authorizations_expiry_after_creation"),
        ),
        sa.CheckConstraint(
            "scope = 'collective'", name=op.f("ck_ac_oauth_pending_authorizations_collective_scope")
        ),
        sa.CheckConstraint(
            "length(code_challenge) = 43",
            name=op.f("ck_ac_oauth_pending_authorizations_challenge_length"),
        ),
    )
    op.create_index(
        "ix_ac_oauth_pending_expiry", "ac_oauth_pending_authorizations", ["expires_at", "id"]
    )
    op.create_index(
        "ix_ac_oauth_pending_client_expiry",
        "ac_oauth_pending_authorizations",
        ["client_id", "expires_at", "id"],
    )


def downgrade() -> None:
    op.drop_table("ac_oauth_pending_authorizations")
