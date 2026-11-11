"""Bind task ownership and retain lifecycle and scoped audit history."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime
from agents_collective.models.task_guards import drop_task_guards, install_task_guards

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_CHILDREN = ("ac_task_attempts", "ac_task_mutations", "ac_artifact_versions", "ac_reviews")
_TASK_INDEXES = {
    "ix_ac_tasks_workspace_deleted_id": ("workspace_id", "deleted_at", "id"),
    "ix_ac_tasks_workspace_claimant_agent": ("workspace_id", "claimant_agent_id"),
}
_AUDIT_INDEXES = {
    "ix_ac_audit_workspace_history": ("workspace_id", "outcome", "at", "id"),
    "ix_ac_audit_task_history": ("workspace_id", "task_id", "outcome", "at", "id"),
}
_DELETED_COLUMNS = (
    ("ac_workspaces", "owner_user_id", "state = 'deleting'", "ix_ac_workspaces_owner_deleted"),
    ("ac_agents", "user_id", "disabled_at IS NOT NULL", "ix_ac_agents_user_deleted"),
)
_SCOPE = (
    "(workspace_id IS NOT NULL AND recipient_user_id IS NULL) OR "
    "(workspace_id IS NULL AND recipient_user_id IS NOT NULL "
    "AND audience = 'owner' AND kind = 'agent.deleted')"
)


@contextmanager
def _park_sqlite_task_history() -> Iterator[None]:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        yield
        return

    # Break the accepted-artifact cycle while the parent table is rebuilt.
    bind.exec_driver_sql(
        "CREATE TEMP TABLE hold_accepted_tasks AS "
        "SELECT id, accepted_version_id, accepted_brief_version FROM ac_tasks "
        "WHERE state = 'accepted'"
    )
    bind.exec_driver_sql(
        "UPDATE ac_tasks SET state = 'cancelled', accepted_version_id = NULL, "
        "accepted_brief_version = NULL WHERE state = 'accepted'"
    )
    for table in reversed(_CHILDREN):
        bind.exec_driver_sql(f"CREATE TEMP TABLE hold_{table} AS SELECT * FROM {table}")  # noqa: S608
        bind.exec_driver_sql(f"DELETE FROM {table}")  # noqa: S608
    yield
    for table in _CHILDREN:
        bind.exec_driver_sql(f"INSERT INTO {table} SELECT * FROM hold_{table}")  # noqa: S608
        bind.exec_driver_sql(f"DROP TABLE hold_{table}")
    bind.exec_driver_sql(
        "UPDATE ac_tasks SET state = 'accepted', "
        "accepted_version_id = (SELECT accepted_version_id FROM hold_accepted_tasks h "
        "WHERE h.id = ac_tasks.id), accepted_brief_version = "
        "(SELECT accepted_brief_version FROM hold_accepted_tasks h WHERE h.id = ac_tasks.id) "
        "WHERE id IN (SELECT id FROM hold_accepted_tasks)"
    )
    bind.exec_driver_sql("DROP TABLE hold_accepted_tasks")
    if bind.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
        raise RuntimeError("0015 violated SQLite foreign keys")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.exec_driver_sql(
        "SELECT 1 FROM ac_tasks t LEFT JOIN ac_members m "
        "ON m.id = t.creator_member_id AND m.workspace_id = t.workspace_id "
        "WHERE m.user_id IS NULL LIMIT 1"
    ).first():
        raise RuntimeError("0015 cannot bind a task to its creator's workspace membership")
    for table, owner, predicate, index in _DELETED_COLUMNS:
        op.add_column(
            table,
            sa.Column(
                "deleted_at",
                UTCDateTime(),
                sa.CheckConstraint(
                    f"deleted_at IS NULL OR {predicate}", name=op.f(f"ck_{table}_deleted_state")
                ),
            ),
        )
        op.create_index(index, table, [owner, "deleted_at", "id"])

    op.add_column("ac_tasks", sa.Column("owner_user_id", sa.String(36)))
    op.add_column("ac_tasks", sa.Column("deleted_at", UTCDateTime()))
    bind.exec_driver_sql(
        "UPDATE ac_tasks SET owner_user_id = (SELECT m.user_id FROM ac_members m "
        "WHERE m.id = ac_tasks.creator_member_id AND m.workspace_id = ac_tasks.workspace_id)"
    )
    drop_task_guards(bind, results=True)
    with _park_sqlite_task_history(), op.batch_alter_table("ac_tasks") as batch:
        batch.alter_column("owner_user_id", existing_type=sa.String(36), nullable=False)
        batch.create_foreign_key(
            op.f("fk_ac_tasks_owner_user_id_ac_users"),
            "ac_users",
            ["owner_user_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    for index, columns in _TASK_INDEXES.items():
        op.create_index(index, "ac_tasks", list(columns))
    install_task_guards(bind, results=True, lifecycle=True)

    for column, length in (("workspace_id", 36), ("task_id", 36), ("outcome", 16), ("origin", 16)):
        op.add_column("ac_audit", sa.Column(column, sa.String(length)))
    for index, columns in _AUDIT_INDEXES.items():
        op.create_index(index, "ac_audit", list(columns))

    with op.batch_alter_table("ac_events") as batch:
        batch.add_column(sa.Column("recipient_user_id", sa.String(36)))
        batch.alter_column("workspace_id", existing_type=sa.String(36), nullable=True)
        batch.create_check_constraint(op.f("ck_ac_events_recipient_scope"), _SCOPE)

    op.create_table(
        "ac_deletion_receipts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_user", sa.String(36), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("workspace_id", sa.String(36)),
        sa.Column("target", sa.String(36), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.UniqueConstraint("actor_user", "action", "idempotency_key"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    for table, condition in (
        ("ac_deletion_receipts", "1=1"),
        (
            "ac_audit",
            "outcome IS NOT NULL OR origin IS NOT NULL "
            "OR workspace_id IS NOT NULL OR task_id IS NOT NULL",
        ),
        ("ac_events", "recipient_user_id IS NOT NULL"),
        ("ac_tasks", "deleted_at IS NOT NULL"),
        ("ac_workspaces", "deleted_at IS NOT NULL"),
        ("ac_agents", "deleted_at IS NOT NULL"),
    ):
        if bind.exec_driver_sql(f"SELECT 1 FROM {table} WHERE {condition} LIMIT 1").first():  # noqa: S608
            raise RuntimeError("Cannot discard Milestone 1 lifecycle or audit history")

    op.drop_table("ac_deletion_receipts")
    with op.batch_alter_table("ac_events") as batch:
        batch.drop_constraint(op.f("ck_ac_events_recipient_scope"), type_="check")
        batch.alter_column("workspace_id", existing_type=sa.String(36), nullable=False)
        batch.drop_column("recipient_user_id")
    for index in _AUDIT_INDEXES:
        op.drop_index(index, table_name="ac_audit")
    for column in ("workspace_id", "task_id", "outcome", "origin"):
        op.drop_column("ac_audit", column)
    drop_task_guards(bind, results=True)
    for index in _TASK_INDEXES:
        op.drop_index(index, table_name="ac_tasks")
    with _park_sqlite_task_history(), op.batch_alter_table("ac_tasks") as batch:
        batch.drop_constraint(op.f("fk_ac_tasks_owner_user_id_ac_users"), type_="foreignkey")
        batch.drop_column("owner_user_id")
        batch.drop_column("deleted_at")
    install_task_guards(bind, results=True)
    for table, _, _, index in _DELETED_COLUMNS:
        op.drop_index(index, table_name=table)
        if bind.dialect.name != "sqlite":
            op.drop_constraint(op.f(f"ck_{table}_deleted_state"), table, type_="check")
        op.drop_column(table, "deleted_at")
