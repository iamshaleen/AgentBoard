"""Index global expiry and register the operator sweep audit action."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.models.audit_integrity_guards import (
    drop_audit_integrity_guards,
    install_audit_enqueue_trigger,
)
from agents_collective.models.audit_projection_v1 import PRIVACY_ACTIONS, RETENTION_ACTIONS

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_INDEX = "ix_ac_a2a_tasks_expiry_id"


def upgrade() -> None:
    bind = op.get_bind()
    op.create_index(_INDEX, "ac_a2a_tasks", ["expires_at", "id"])
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=PRIVACY_ACTIONS | RETENTION_ACTIONS)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE ac_audit IN ACCESS EXCLUSIVE MODE")
    audit = sa.table("ac_audit", sa.column("action"))
    if bind.execute(
        sa.select(audit.c.action).where(audit.c.action.in_(RETENTION_ACTIONS)).limit(1)
    ).first():
        raise RuntimeError("Cannot discard retention audit vocabulary")
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=PRIVACY_ACTIONS)
    op.drop_index(_INDEX, table_name="ac_a2a_tasks")
