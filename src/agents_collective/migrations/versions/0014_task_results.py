"""Retain exact task results and human review decisions."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime
from agents_collective.models.task_guards import drop_task_guards, install_task_guards

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_TASK = "ac_tasks"
_ATTEMPT = "ac_task_attempts"
_MUTATION = "ac_task_mutations"
_ARTIFACT = "ac_artifact_versions"
_REVIEW = "ac_reviews"
_ACCEPTED = "fk_ac_tasks_accepted_artifact"
_RESULT_BYTES = 65536
_FEEDBACK_BYTES = 2048
_LEGACY_KEYS = [
    "workspace_id",
    "operation",
    "member_id",
    "actor_kind",
    "actor_id",
    "idempotency_key",
]
_SUBMIT_KEYS = ["workspace_id", "task_id", "member_id", "actor_kind", "actor_id", "idempotency_key"]
_NEW_CHECKS = {
    "latest_version": "latest_version_no >= 0",
    "accepted_binding": (
        "(state = 'accepted' AND accepted_version_id IS NOT NULL AND "
        "accepted_brief_version IS NOT NULL) OR (state <> 'accepted' AND "
        "accepted_version_id IS NULL AND accepted_brief_version IS NULL)"
    ),
    "reclaim_binding": (
        "(state IN ('changes_requested','claimed') AND reclaim_member_id IS NOT NULL AND "
        "reclaim_until IS NOT NULL) OR (state <> 'changes_requested' AND "
        "reclaim_member_id IS NULL AND reclaim_until IS NULL)"
    ),
    "result_binding": (
        "state NOT IN ('submitted','changes_requested','accepted','rejected') "
        "OR latest_version_no > 0"
    ),
}


@contextmanager
def _hold_sqlite_children() -> Iterator[None]:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        yield
        return
    # SQLite rebuilds the parent by dropping it. Park its RESTRICT children in
    # transaction-local tables so foreign key enforcement stays enabled.
    tables = (_ATTEMPT, _MUTATION)
    for table in tables:
        bind.exec_driver_sql(f"CREATE TEMP TABLE hold_{table} AS SELECT * FROM {table}")  # noqa: S608 (fixed migration SQL)
        bind.exec_driver_sql(f"DELETE FROM {table}")  # noqa: S608 (fixed migration SQL)
    yield
    for table in tables:
        bind.exec_driver_sql(f"INSERT INTO {table} SELECT * FROM hold_{table}")  # noqa: S608 (fixed migration SQL)
        bind.exec_driver_sql(f"DROP TABLE hold_{table}")


def _byte_length(name: str) -> sa.ColumnElement[int]:
    value = sa.column(name, sa.Text())
    if op.get_bind().dialect.name == "sqlite":
        return sa.func.length(sa.cast(value, sa.LargeBinary))
    return sa.func.octet_length(value)


def _create_history() -> None:
    sqlite = op.get_bind().dialect.name == "sqlite"
    op.create_table(
        _ARTIFACT,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("task_id", sa.String(36), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("attempt_id", sa.String(36), nullable=False),
        sa.Column(
            "author_user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "author_member_id",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "author_agent_id", sa.String(36), sa.ForeignKey("ac_agents.id", ondelete="RESTRICT")
        ),
        sa.Column("brief_version", sa.Integer(), nullable=False),
        sa.Column("result", sa.Text()),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("tombstoned_at", UTCDateTime()),
        sa.UniqueConstraint("task_id", "version_no"),
        sa.UniqueConstraint("attempt_id"),
        sa.UniqueConstraint("id", "task_id", "workspace_id"),
        sa.UniqueConstraint(
            "id",
            "task_id",
            "workspace_id",
            "brief_version",
            "version_no",
            name="uq_ac_artifact_versions_accepted_target",
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id", "task_id", "workspace_id", "brief_version"],
            [f"{_ATTEMPT}.{key}" for key in ("id", "task_id", "workspace_id", "brief_version")],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("version_no > 0 AND brief_version > 0", name="versions"),
        sa.CheckConstraint("length(sha256) = 64", name="hash"),
        sa.CheckConstraint(
            "((tombstoned_at IS NULL AND result IS NOT NULL) OR "
            "(tombstoned_at IS NOT NULL AND result IS NULL AND tombstoned_at >= created_at))",
            name="tombstone",
        ),
        sa.CheckConstraint(_byte_length("result").between(1, _RESULT_BYTES), name="result_bytes"),
        *(
            (sa.CheckConstraint("typeof(result) IN ('null','text')", name="result_text_storage"),)
            if sqlite
            else ()
        ),
    )
    op.create_table(
        _REVIEW,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("task_id", sa.String(36), nullable=False),
        sa.Column("artifact_version_id", sa.String(36), nullable=False),
        sa.Column(
            "reviewer_user_id",
            sa.String(36),
            sa.ForeignKey("ac_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_member_id",
            sa.String(36),
            sa.ForeignKey("ac_members.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("feedback", sa.Text()),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("tombstoned_at", UTCDateTime()),
        sa.UniqueConstraint("artifact_version_id"),
        sa.ForeignKeyConstraint(
            ["artifact_version_id", "task_id", "workspace_id"],
            [f"{_ARTIFACT}.{key}" for key in ("id", "task_id", "workspace_id")],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("decision IN ('approve','request_changes','reject')", name="decision"),
        sa.CheckConstraint(
            "tombstoned_at IS NULL OR (feedback IS NULL AND tombstoned_at >= created_at)",
            name="tombstone",
        ),
        sa.CheckConstraint(_byte_length("feedback") <= _FEEDBACK_BYTES, name="feedback_bytes"),
        *(
            (
                sa.CheckConstraint(
                    "typeof(feedback) IN ('null','text')", name="feedback_text_storage"
                ),
            )
            if sqlite
            else ()
        ),
    )


def _change_tasks(*, upgrade: bool) -> None:
    with op.batch_alter_table(_TASK) as batch:
        batch.drop_constraint(op.f("ck_ac_tasks_state"), type_="check")
        batch.alter_column(
            "state",
            existing_type=sa.String(16 if upgrade else 17),
            type_=sa.String(17 if upgrade else 16),
            existing_nullable=False,
        )
        states = "'open','claimed','cancelled'"
        if upgrade:
            states += ",'submitted','changes_requested','accepted','rejected'"
            batch.add_column(
                sa.Column("latest_version_no", sa.Integer(), nullable=False, server_default="0")
            )
            batch.add_column(sa.Column("accepted_version_id", sa.String(36)))
            batch.add_column(sa.Column("accepted_brief_version", sa.Integer()))
            batch.add_column(sa.Column("reclaim_member_id", sa.String(36)))
            batch.add_column(sa.Column("reclaim_until", UTCDateTime()))
            batch.create_foreign_key(
                "fk_ac_tasks_reclaim_member_id_ac_members",
                "ac_members",
                ["reclaim_member_id"],
                ["id"],
                ondelete="RESTRICT",
            )
            batch.create_foreign_key(
                _ACCEPTED,
                _ARTIFACT,
                [
                    "accepted_version_id",
                    "id",
                    "workspace_id",
                    "accepted_brief_version",
                    "latest_version_no",
                ],
                ["id", "task_id", "workspace_id", "brief_version", "version_no"],
                ondelete="RESTRICT",
            )
            for name, condition in _NEW_CHECKS.items():
                batch.create_check_constraint(op.f(f"ck_ac_tasks_{name}"), condition)
        else:
            batch.drop_constraint(_ACCEPTED, type_="foreignkey")
            batch.drop_constraint("fk_ac_tasks_reclaim_member_id_ac_members", type_="foreignkey")
            for name in _NEW_CHECKS:
                batch.drop_constraint(op.f(f"ck_ac_tasks_{name}"), type_="check")
            for name in (
                "latest_version_no",
                "accepted_version_id",
                "accepted_brief_version",
                "reclaim_member_id",
                "reclaim_until",
            ):
                batch.drop_column(name)
        batch.create_check_constraint(op.f("ck_ac_tasks_state"), f"state IN ({states})")


def _change_attempts(*, upgrade: bool) -> None:
    with op.batch_alter_table(_ATTEMPT) as batch:
        batch.drop_constraint(op.f("ck_ac_task_attempts_closure"), type_="check")
        reasons = "'released','expired','cancelled'"
        if upgrade:
            reasons += ",'submitted'"
            batch.create_unique_constraint(
                "uq_ac_task_attempts_id", ["id", "task_id", "workspace_id", "brief_version"]
            )
        else:
            batch.drop_constraint("uq_ac_task_attempts_id", type_="unique")
        batch.create_check_constraint(
            op.f("ck_ac_task_attempts_closure"),
            "(ended_at IS NULL AND end_reason IS NULL) OR (ended_at IS NOT NULL AND "
            f"end_reason IS NOT NULL AND end_reason IN ({reasons}) AND ended_at >= started_at)",
        )


def _change_mutations(*, upgrade: bool) -> None:
    legacy = "uq_ac_task_mutations_workspace_id"
    operations = "'create','claim','release','cancel'"
    with op.batch_alter_table(_MUTATION) as batch:
        batch.drop_constraint(op.f("ck_ac_task_mutations_operation"), type_="check")
        if upgrade:
            operations += ",'submit','review'"
            batch.drop_constraint(legacy, type_="unique")
            for name, columns, predicate in (
                ("legacy", _LEGACY_KEYS, "operation <> 'submit'"),
                ("submit", _SUBMIT_KEYS, "operation = 'submit'"),
            ):
                batch.create_index(
                    f"uq_ac_task_mutations_{name}_key",
                    columns,
                    unique=True,
                    sqlite_where=sa.text(predicate),
                    postgresql_where=sa.text(predicate),
                )
        else:
            batch.drop_index("uq_ac_task_mutations_legacy_key")
            batch.drop_index("uq_ac_task_mutations_submit_key")
            batch.create_unique_constraint(legacy, _LEGACY_KEYS)
        batch.create_check_constraint(
            op.f("ck_ac_task_mutations_operation"), f"operation IN ({operations})"
        )


def upgrade() -> None:
    bind = op.get_bind()
    drop_task_guards(bind)
    with _hold_sqlite_children():
        _change_attempts(upgrade=True)
        _change_mutations(upgrade=True)
        _create_history()
        _change_tasks(upgrade=True)
    install_task_guards(bind, results=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table, predicate in (
        (_ARTIFACT, "1=1"),
        (_REVIEW, "1=1"),
        (_ATTEMPT, "end_reason = 'submitted'"),
        (_MUTATION, "operation IN ('submit','review')"),
        (_TASK, "latest_version_no <> 0"),
    ):
        if bind.exec_driver_sql(f"SELECT 1 FROM {table} WHERE {predicate} LIMIT 1").scalar():  # noqa: S608 (fixed migration SQL)
            raise RuntimeError("Cannot discard task result history.")
    drop_task_guards(bind, results=True)
    with _hold_sqlite_children():
        _change_tasks(upgrade=False)
        op.drop_table(_REVIEW)
        op.drop_table(_ARTIFACT)
        _change_attempts(upgrade=False)
        _change_mutations(upgrade=False)
    install_task_guards(bind)
