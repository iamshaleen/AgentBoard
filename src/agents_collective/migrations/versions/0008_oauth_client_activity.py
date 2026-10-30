"""FK-safe derived client inactivity; never rebuild the referenced client table.

Quiesce writers. Downgrade removes F-only activity; re-upgrade derives only history
still retained in families/pairs, otherwise original registration, never wall time.
"""

from __future__ import annotations

from datetime import timedelta

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None
_BATCH = 100


def upgrade() -> None:
    activity = op.create_table(
        "ac_oauth_client_activity",
        sa.Column(
            "client_id",
            sa.Text(),
            sa.ForeignKey("ac_oauth_clients.client_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("last_token_issued_at", UTCDateTime()),
        sa.Column("idle_expires_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "(last_token_issued_at IS NULL OR last_token_issued_at >= created_at) AND "
            "idle_expires_at > COALESCE(last_token_issued_at, created_at)",
            name="activity_timestamps",
        ),
    )
    op.create_index(
        "ix_ac_oauth_client_idle", "ac_oauth_client_activity", ["idle_expires_at", "client_id"]
    )
    clients = sa.table(
        "ac_oauth_clients",
        sa.column("client_id", sa.Text()),
        sa.column("created_at", UTCDateTime()),
    )
    families = sa.table(
        "ac_oauth_token_families",
        sa.column("id", sa.String()),
        sa.column("client_id", sa.Text()),
        sa.column("created_at", UTCDateTime()),
    )
    pairs = sa.table(
        "ac_oauth_token_pairs",
        sa.column("family_id", sa.String()),
        sa.column("created_at", UTCDateTime()),
    )
    evidence = sa.union_all(
        sa.select(families.c.client_id, families.c.created_at.label("issued")),
        sa.select(families.c.client_id, pairs.c.created_at.label("issued")).select_from(
            families.join(pairs, families.c.id == pairs.c.family_id)
        ),
    ).subquery()
    latest = (
        sa.select(
            evidence.c.client_id,
            sa.func.max(evidence.c.issued, type_=UTCDateTime()).label("issued"),
        )
        .group_by(evidence.c.client_id)
        .subquery()
    )
    query = (
        sa.select(clients.c.client_id, clients.c.created_at, latest.c.issued)
        .select_from(clients.outerjoin(latest, latest.c.client_id == clients.c.client_id))
        .order_by(clients.c.client_id)
    )
    connection = op.get_bind()
    after: str | None = None
    while True:
        page = query if after is None else query.where(clients.c.client_id > after)
        # Close each bounded read before writing, so cancellation cannot strand a read cursor.
        with connection.execute(page.limit(_BATCH)) as result:
            rows = result.all()
        if not rows:
            break
        batch = []
        for client_id, created, issued in rows:
            if issued is not None and issued < created:
                raise ValueError("Invalid OAuth activity history.")
            batch.append(
                dict(
                    client_id=client_id,
                    created_at=created,
                    last_token_issued_at=issued,
                    idle_expires_at=(issued or created) + timedelta(days=30),
                )
            )
        connection.execute(activity.insert(), batch)
        after = rows[-1].client_id


def downgrade() -> None:
    op.drop_index("ix_ac_oauth_client_idle", table_name="ac_oauth_client_activity")
    op.drop_table("ac_oauth_client_activity")
