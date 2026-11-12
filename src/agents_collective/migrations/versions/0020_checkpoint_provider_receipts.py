"""Bind checkpoint delivery to a destination and preserve versioned receipts."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

_TABLE = "ac_audit_checkpoint_delivery"


def upgrade() -> None:
    with op.batch_alter_table(_TABLE) as batch:
        batch.alter_column("remote_version", existing_type=sa.String(64), type_=sa.String(1024))
        batch.add_column(
            sa.Column("sink_identity", sa.String(80), nullable=False, server_default="test_file")
        )
        batch.add_column(sa.Column("retention_mode", sa.String(16)))
    op.execute(
        "UPDATE ac_audit_checkpoint_delivery SET retention_mode = 'SIMULATED' "
        "WHERE state = 'verified'"
    )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(f"LOCK TABLE {_TABLE} IN SHARE ROW EXCLUSIVE MODE")
    if (
        connection.exec_driver_sql(
            "SELECT 1 FROM ac_audit_checkpoint_delivery "
            "WHERE sink_identity <> 'test_file' OR length(remote_version) > 64"
        ).first()
        is not None
    ):
        raise RuntimeError("Cannot discard versioned checkpoint provider receipts")
    with op.batch_alter_table(_TABLE) as batch:
        batch.drop_column("retention_mode")
        batch.drop_column("sink_identity")
        batch.alter_column("remote_version", existing_type=sa.String(1024), type_=sa.String(64))
