"""Product coordination records, separate from A2A transport."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    cast,
    column,
    event,
    func,
    text,
)
from sqlalchemy.engine import Connection
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.functions import GenericFunction

from agents_collective.db import Base, UTCDateTime

_DESCRIPTION_BYTES = 8192
_RECEIPT_BYTES = 1024
_RESULT_BYTES = 65536
_FEEDBACK_BYTES = 2048
_ACCEPTED_ARTIFACT_FK = ForeignKeyConstraint(
    ["accepted_version_id", "id", "workspace_id", "accepted_brief_version", "latest_version_no"],
    [
        "ac_artifact_versions.id",
        "ac_artifact_versions.task_id",
        "ac_artifact_versions.workspace_id",
        "ac_artifact_versions.brief_version",
        "ac_artifact_versions.version_no",
    ],
    name="fk_ac_tasks_accepted_artifact",
    use_alter=True,
    ondelete="RESTRICT",
)


class _Utf8Length(GenericFunction[int]):
    type = Integer()
    name = "octet_length"
    identifier = "_task_utf8_length"
    inherit_cache = True


@compiles(_Utf8Length, "sqlite")
def _sqlite_utf8_length(expression: _Utf8Length, compiler: Any, **kwargs: Any) -> str:
    argument = compiler.process(next(iter(expression.clauses)), **kwargs)
    return f"length(CAST({argument} AS BLOB))"


class Task(Base):
    __tablename__ = "ac_tasks"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        CheckConstraint(
            "state IN ('open','claimed','cancelled','submitted','changes_requested',"
            "'accepted','rejected')",
            name="state",
        ),
        CheckConstraint("latest_version_no >= 0", name="latest_version"),
        CheckConstraint(
            "(state = 'accepted' AND accepted_version_id IS NOT NULL AND "
            "accepted_brief_version IS NOT NULL) OR (state <> 'accepted' AND "
            "accepted_version_id IS NULL AND accepted_brief_version IS NULL)",
            name="accepted_binding",
        ),
        CheckConstraint(
            "(state IN ('changes_requested','claimed') AND reclaim_member_id IS NOT NULL AND "
            "reclaim_until IS NOT NULL) OR (state <> 'changes_requested' AND "
            "reclaim_member_id IS NULL AND reclaim_until IS NULL)",
            name="reclaim_binding",
        ),
        CheckConstraint(
            "state NOT IN ('submitted','changes_requested','accepted','rejected') "
            "OR latest_version_no > 0",
            name="result_binding",
        ),
        _ACCEPTED_ARTIFACT_FK,
        CheckConstraint("version > 0 AND brief_version > 0", name="versions"),
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint(
            func.length(cast(column("description"), LargeBinary)) <= _DESCRIPTION_BYTES,
            name="description_bytes",
        ),
        CheckConstraint("lease_seconds BETWEEN 60 AND 86400", name="lease"),
        CheckConstraint(
            (
                "(state = 'claimed' AND attempt_id IS NOT NULL AND claimant_member_id IS "
                "NOT NULL AND expires_at IS NOT NULL) OR (state != 'claimed' AND "
                "attempt_id IS NULL AND claimant_member_id IS NULL AND claimant_agent_id "
                "IS NULL AND expires_at IS NULL)"
            ),
            name="claim_binding",
        ),
        Index("ix_ac_tasks_workspace_deleted_id", "workspace_id", "deleted_at", "id"),
        Index("ix_ac_tasks_workspace_claimant_agent", "workspace_id", "claimant_agent_id"),
        Index("ix_ac_tasks_workspace_state_id", "workspace_id", "state", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("ac_workspaces.id", ondelete="RESTRICT"))
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("ac_users.id", ondelete="RESTRICT"))
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    creator_member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    creator_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    brief_version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(17))
    version: Mapped[int] = mapped_column(Integer)
    latest_version_no: Mapped[int] = mapped_column(Integer, server_default="0")
    accepted_version_id: Mapped[str | None] = mapped_column(String(36))
    accepted_brief_version: Mapped[int | None] = mapped_column(Integer)
    reclaim_member_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_members.id", ondelete="RESTRICT")
    )
    reclaim_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    lease_seconds: Mapped[int] = mapped_column(Integer)
    attempt_id: Mapped[str | None] = mapped_column(String(36))
    claimant_member_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_members.id", ondelete="RESTRICT")
    )
    claimant_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="RESTRICT")
    )
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())


@event.listens_for(Task.__table__, "before_create")
def _restore_sqlite_accepted_fk(table: Table, connection: Connection, **kwargs: Any) -> None:
    if connection.dialect.name == "sqlite":
        # SQLAlchemy's PostgreSQL ALTER DDL disables inline creation on the shared constraint.
        # SQLite creates the same constraint inline, including after PostgreSQL DDL.
        _ACCEPTED_ARTIFACT_FK._create_rule = None


class TaskAttempt(Base):
    __tablename__ = "ac_task_attempts"
    __table_args__ = (
        UniqueConstraint("id", "task_id", "workspace_id", "brief_version"),
        ForeignKeyConstraint(
            ["task_id", "workspace_id"],
            ["ac_tasks.id", "ac_tasks.workspace_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("brief_version > 0", name="brief_version"),
        CheckConstraint("lease_seconds BETWEEN 60 AND 86400", name="lease"),
        CheckConstraint(
            (
                "(ended_at IS NULL AND end_reason IS NULL) OR (ended_at IS NOT NULL AND "
                "end_reason IS NOT NULL AND "
                "end_reason IN ('released','expired','cancelled','submitted') "
                "AND ended_at >= "
                "started_at)"
            ),
            name="closure",
        ),
        Index("ix_ac_task_attempts_task_id", "task_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36))
    workspace_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    agent_id: Mapped[str | None] = mapped_column(ForeignKey("ac_agents.id", ondelete="RESTRICT"))
    brief_version: Mapped[int] = mapped_column(Integer)
    lease_seconds: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    end_reason: Mapped[str | None] = mapped_column(String(16))


class TaskMutation(Base):
    __tablename__ = "ac_task_mutations"
    __table_args__ = (
        Index(
            "uq_ac_task_mutations_legacy_key",
            "workspace_id",
            "operation",
            "member_id",
            "actor_kind",
            "actor_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("operation <> 'submit'"),
            postgresql_where=text("operation <> 'submit'"),
        ),
        Index(
            "uq_ac_task_mutations_submit_key",
            "workspace_id",
            "task_id",
            "member_id",
            "actor_kind",
            "actor_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("operation = 'submit'"),
            postgresql_where=text("operation = 'submit'"),
        ),
        ForeignKeyConstraint(
            ["task_id", "workspace_id"],
            ["ac_tasks.id", "ac_tasks.workspace_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "operation IN ('create','claim','release','cancel','submit','review')",
            name="operation",
        ),
        CheckConstraint(
            (
                "(actor_kind = 'human' AND agent_id IS NULL AND actor_id = user_id) OR "
                "(actor_kind = 'agent' AND agent_id IS NOT NULL AND actor_id = agent_id)"
            ),
            name="actor",
        ),
        CheckConstraint("length(request_hash) = 64", name="hash"),
        CheckConstraint(
            func.length(cast(column("idempotency_key"), LargeBinary)).between(1, 128),
            name="key_length",
        ),
        CheckConstraint(
            func.length(cast(column("result"), LargeBinary)) <= _RECEIPT_BYTES, name="result_length"
        ),
        Index("ix_ac_task_mutations_workspace_id", "workspace_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36))
    workspace_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    user_id: Mapped[str] = mapped_column(ForeignKey("ac_users.id", ondelete="RESTRICT"))
    agent_id: Mapped[str | None] = mapped_column(ForeignKey("ac_agents.id", ondelete="RESTRICT"))
    actor_kind: Mapped[str] = mapped_column(String(8))
    actor_id: Mapped[str] = mapped_column(String(36))
    operation: Mapped[str] = mapped_column(String(16))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[str] = mapped_column(String(1024))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())


class ArtifactVersion(Base):
    __tablename__ = "ac_artifact_versions"
    __table_args__ = (
        UniqueConstraint("task_id", "version_no"),
        UniqueConstraint("attempt_id"),
        UniqueConstraint("id", "task_id", "workspace_id"),
        UniqueConstraint(
            "id",
            "task_id",
            "workspace_id",
            "brief_version",
            "version_no",
            name="uq_ac_artifact_versions_accepted_target",
        ),
        ForeignKeyConstraint(
            ["attempt_id", "task_id", "workspace_id", "brief_version"],
            [
                "ac_task_attempts.id",
                "ac_task_attempts.task_id",
                "ac_task_attempts.workspace_id",
                "ac_task_attempts.brief_version",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("version_no > 0 AND brief_version > 0", name="versions"),
        CheckConstraint("length(sha256) = 64", name="hash"),
        CheckConstraint(
            "((tombstoned_at IS NULL AND result IS NOT NULL) OR "
            "(tombstoned_at IS NOT NULL AND result IS NULL AND tombstoned_at >= created_at))",
            name="tombstone",
        ),
        CheckConstraint(
            _Utf8Length(column("result")).between(1, _RESULT_BYTES), name="result_bytes"
        ),
        CheckConstraint("typeof(result) IN ('null','text')", name="result_text_storage").ddl_if(
            dialect="sqlite"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36))
    task_id: Mapped[str] = mapped_column(String(36))
    version_no: Mapped[int] = mapped_column(Integer)
    attempt_id: Mapped[str] = mapped_column(String(36))
    author_user_id: Mapped[str] = mapped_column(ForeignKey("ac_users.id", ondelete="RESTRICT"))
    author_member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    author_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="RESTRICT")
    )
    brief_version: Mapped[int] = mapped_column(Integer)
    result: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    tombstoned_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Review(Base):
    __tablename__ = "ac_reviews"
    __table_args__ = (
        UniqueConstraint("artifact_version_id"),
        ForeignKeyConstraint(
            ["artifact_version_id", "task_id", "workspace_id"],
            [
                "ac_artifact_versions.id",
                "ac_artifact_versions.task_id",
                "ac_artifact_versions.workspace_id",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("decision IN ('approve','request_changes','reject')", name="decision"),
        CheckConstraint(
            "tombstoned_at IS NULL OR (feedback IS NULL AND tombstoned_at >= created_at)",
            name="tombstone",
        ),
        CheckConstraint(_Utf8Length(column("feedback")) <= _FEEDBACK_BYTES, name="feedback_bytes"),
        CheckConstraint("typeof(feedback) IN ('null','text')", name="feedback_text_storage").ddl_if(
            dialect="sqlite"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36))
    task_id: Mapped[str] = mapped_column(String(36))
    artifact_version_id: Mapped[str] = mapped_column(String(36))
    reviewer_user_id: Mapped[str] = mapped_column(ForeignKey("ac_users.id", ondelete="RESTRICT"))
    reviewer_member_id: Mapped[str] = mapped_column(
        ForeignKey("ac_members.id", ondelete="RESTRICT")
    )
    decision: Mapped[str] = mapped_column(String(16))
    feedback: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    tombstoned_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


@event.listens_for(Base.metadata, "after_create")
def _install_task_guards(metadata: MetaData, connection: Connection, **kwargs: Any) -> None:
    from agents_collective.models.task_guards import RESULT_TABLES, TASK_TABLES, install_task_guards

    if (TASK_TABLES | RESULT_TABLES).issubset(table.name for table in kwargs.get("tables", ())):
        install_task_guards(connection, results=True, lifecycle=True)


@event.listens_for(Base.metadata, "after_drop")
def _remove_task_guard_functions(metadata: MetaData, connection: Connection, **kwargs: Any) -> None:
    from agents_collective.models.task_guards import (
        RESULT_TABLES,
        TASK_TABLES,
        remove_task_guard_functions,
    )

    if (TASK_TABLES | RESULT_TABLES).issubset(table.name for table in kwargs.get("tables", ())):
        remove_task_guard_functions(connection, results=True)
