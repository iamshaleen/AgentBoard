"""Add scoped A2A receiver credentials and leases."""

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
    LISTENER_ACTIONS,
    PRIVACY_ACTIONS,
    RETENTION_ACTIONS,
)

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

_PREVIOUS = PRIVACY_ACTIONS | RETENTION_ACTIONS | ERASURE_ACTIONS


def upgrade() -> None:
    op.create_table(
        "ac_a2a_listeners",
        sa.Column("agent_id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), primary_key=True),
        sa.Column("generation_id", sa.String(36), nullable=False),
        sa.Column("key_prefix", sa.String(8), nullable=False, unique=True),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("fence", sa.String(36)),
        sa.Column("lease_expires_at", UTCDateTime()),
        sa.ForeignKeyConstraint(
            ["agent_id", "workspace_id"],
            ["ac_messaging_grants.agent_id", "ac_messaging_grants.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("(fence IS NULL) = (lease_expires_at IS NULL)", name="lease_pair"),
    )
    bind = op.get_bind()
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=_PREVIOUS | LISTENER_ACTIONS)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE ac_audit, ac_a2a_listeners IN ACCESS EXCLUSIVE MODE")
    audit = sa.table("ac_audit", sa.column("action"))
    if bind.execute(
        sa.select(audit.c.action).where(audit.c.action.in_(LISTENER_ACTIONS)).limit(1)
    ).first():
        raise RuntimeError("Cannot discard listener audit vocabulary")
    if bind.execute(
        sa.select(sa.literal(1)).select_from(sa.table("ac_a2a_listeners")).limit(1)
    ).first():
        raise RuntimeError("Cannot discard listener credentials")
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=_PREVIOUS)
    op.drop_table("ac_a2a_listeners")
