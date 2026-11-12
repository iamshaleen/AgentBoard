"""Add verified session evidence and private export artifacts."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime
from agents_collective.models.audit_integrity_guards import (
    drop_audit_integrity_guards,
    install_audit_enqueue_trigger,
)
from agents_collective.models.audit_projection_v1 import PRIVACY_ACTIONS

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "ac_console_interactive_auth",
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("verified_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_ac_console_interactive_auth")),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["ac_console_sessions.id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_console_interactive_auth_session_id_ac_console_sessions"),
        ),
    )
    op.create_table(
        "ac_privacy_exports",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_privacy_exports")),
        sa.UniqueConstraint("user_id", name=op.f("uq_ac_privacy_exports_user_id")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["ac_users.id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_privacy_exports_user_id_ac_users"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["ac_console_sessions.id"],
            ondelete="CASCADE",
            name=op.f("fk_ac_privacy_exports_session_id_ac_console_sessions"),
        ),
    )
    op.create_index("ix_ac_privacy_exports_session_id", "ac_privacy_exports", ["session_id"])
    op.create_index("ix_ac_privacy_exports_expires_at", "ac_privacy_exports", ["expires_at"])
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind, extra_actions=PRIVACY_ACTIONS)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql(
            "LOCK TABLE ac_audit, ac_privacy_exports, ac_console_interactive_auth "
            "IN ACCESS EXCLUSIVE MODE"
        )
    audit = sa.table("ac_audit", sa.column("action"))
    if bind.execute(
        sa.select(audit.c.action).where(audit.c.action.in_(PRIVACY_ACTIONS)).limit(1)
    ).first():
        raise RuntimeError("Cannot discard privacy audit vocabulary")
    for table in ("ac_console_interactive_auth", "ac_privacy_exports"):
        if bind.execute(sa.select(sa.literal(1)).select_from(sa.table(table)).limit(1)).first():
            raise RuntimeError("Cannot discard populated privacy export state")
    drop_audit_integrity_guards(bind)
    install_audit_enqueue_trigger(bind)
    op.drop_table("ac_privacy_exports")
    op.drop_table("ac_console_interactive_auth")
