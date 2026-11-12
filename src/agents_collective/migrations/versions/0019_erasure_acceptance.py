"""Add erasure acceptance and identity suppression without scrubbing data."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime
from agents_collective.models.audit_integrity_guards import (
    drop_audit_integrity_guards,
    install_audit_enqueue_trigger,
)
from agents_collective.models.audit_projection_v1 import (
    ERASURE_ACTIONS,
    PRIVACY_ACTIONS,
    RETENTION_ACTIONS,
)

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

_PREVIOUS = PRIVACY_ACTIONS | RETENTION_ACTIONS


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "ac_erasure_requests",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("accepted_at", UTCDateTime(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("status_hash", sa.String(64), nullable=False),
        sa.Column("status_expires_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_erasure_requests")),
        sa.UniqueConstraint("user_id", name=op.f("uq_ac_erasure_requests_user_id")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["ac_users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_ac_erasure_requests_user_id_ac_users"),
        ),
        sa.CheckConstraint(
            "state = 'accepted_pending_erasure'",
            name=op.f("ck_ac_erasure_requests_pending_only"),
        ),
        sa.CheckConstraint(
            "status_expires_at > accepted_at",
            name=op.f("ck_ac_erasure_requests_status_expiry"),
        ),
    )
    op.create_table(
        "ac_identity_suppression",
        sa.Column("key_id", sa.String(32), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("key_id", "digest", name=op.f("pk_ac_identity_suppression")),
        sa.CheckConstraint(
            "length(key_id) BETWEEN 1 AND 32",
            name=op.f("ck_ac_identity_suppression_key_id_length"),
        ),
        sa.CheckConstraint(
            "length(digest) = 64",
            name=op.f("ck_ac_identity_suppression_digest_length"),
        ),
    )
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=_PREVIOUS | ERASURE_ACTIONS)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql(
            "LOCK TABLE ac_audit, ac_erasure_requests, ac_identity_suppression "
            "IN ACCESS EXCLUSIVE MODE"
        )
    audit = sa.table("ac_audit", sa.column("action"))
    if bind.execute(
        sa.select(audit.c.action).where(audit.c.action.in_(ERASURE_ACTIONS)).limit(1)
    ).first():
        raise RuntimeError("Cannot discard erasure audit vocabulary")
    for table in ("ac_erasure_requests", "ac_identity_suppression"):
        if bind.execute(sa.select(sa.literal(1)).select_from(sa.table(table)).limit(1)).first():
            raise RuntimeError("Cannot discard accepted erasure or identity suppression state")
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=_PREVIOUS)
    op.drop_table("ac_identity_suppression")
    op.drop_table("ac_erasure_requests")
