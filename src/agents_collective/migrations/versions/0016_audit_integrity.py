"""Preserve a transactional audit sequence and checkpoint delivery state."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime
from agents_collective.models.audit_integrity_guards import (
    drop_audit_integrity_guards,
    install_audit_integrity_guards,
)

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "ac_audit_tail",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("epoch", sa.String(36), nullable=False),
        sa.Column("last_sequence", sa.BigInteger(), nullable=False),
        sa.Column("baseline_through", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_ac_audit_tail_singleton")),
        sa.CheckConstraint(
            "last_sequence >= baseline_through AND baseline_through >= 0",
            name=op.f("ck_ac_audit_tail_bounds"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_audit_tail")),
    )
    op.create_table(
        "ac_audit_intents",
        sa.Column("sequence", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("audit_id", sa.String(36), nullable=False),
        sa.Column("at", UTCDateTime(), nullable=False),
        sa.Column("enqueued_at", UTCDateTime(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("origin", sa.String(16)),
        sa.Column("outcome", sa.String(16)),
        sa.PrimaryKeyConstraint("sequence", name=op.f("pk_ac_audit_intents")),
        sa.ForeignKeyConstraint(
            ["audit_id"],
            ["ac_audit.id"],
            ondelete="RESTRICT",
            name=op.f("fk_ac_audit_intents_audit_id_ac_audit"),
        ),
        sa.UniqueConstraint("audit_id", name=op.f("uq_ac_audit_intents_audit_id")),
    )
    op.create_table(
        "ac_audit_checkpoints",
        sa.Column("first_sequence", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("last_sequence", sa.BigInteger(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("first_sequence", name=op.f("pk_ac_audit_checkpoints")),
        sa.UniqueConstraint("last_sequence", name=op.f("uq_ac_audit_checkpoints_last_sequence")),
        sa.CheckConstraint(
            "last_sequence >= first_sequence",
            name=op.f("ck_ac_audit_checkpoints_bounds"),
        ),
    )
    op.create_table(
        "ac_audit_checkpoint_delivery",
        sa.Column(
            "first_sequence",
            sa.BigInteger(),
            sa.ForeignKey(
                "ac_audit_checkpoints.first_sequence",
                name="fk_ac_checkpoint_delivery_batch",
                ondelete="RESTRICT",
            ),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_token", sa.String(36)),
        sa.Column("lease_until", UTCDateTime()),
        sa.Column("retry_at", UTCDateTime()),
        sa.Column("error_code", sa.String(32)),
        sa.Column("remote_version", sa.String(64)),
        sa.Column("retention_until", UTCDateTime()),
        sa.Column("verified_at", UTCDateTime()),
        sa.CheckConstraint(
            "state IN ('pending','leased','published_unverified','verified','blocked')",
            name=op.f("ck_ac_audit_checkpoint_delivery_state"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_ac_audit_checkpoint_delivery_attempts")),
        sa.PrimaryKeyConstraint("first_sequence", name=op.f("pk_ac_audit_checkpoint_delivery")),
    )
    install_audit_integrity_guards(bind)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE ac_audit IN SHARE ROW EXCLUSIVE MODE")
    if bind.exec_driver_sql("SELECT 1 FROM ac_audit_intents LIMIT 1").first() is not None:
        raise RuntimeError("Cannot discard a populated audit integrity queue")
    if bind.exec_driver_sql("SELECT 1 FROM ac_audit_checkpoints LIMIT 1").first() is not None:
        raise RuntimeError("Cannot discard signed checkpoints")
    drop_audit_integrity_guards(bind)
    op.drop_table("ac_audit_checkpoint_delivery")
    op.drop_table("ac_audit_checkpoints")
    op.drop_table("ac_audit_intents")
    op.drop_table("ac_audit_tail")
