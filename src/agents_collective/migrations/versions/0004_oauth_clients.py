"""Dormant public OAuth clients. Revision 0004, revises 0003."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ac_oauth_clients",
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("client_metadata", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("client_id", name=op.f("pk_ac_oauth_clients")),
        sa.CheckConstraint(
            "length(client_id) > 0", name=op.f("ck_ac_oauth_clients_client_id_nonempty")
        ),
    )


def downgrade() -> None:
    op.drop_table("ac_oauth_clients")
