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
    Text,
    UniqueConstraint,
    cast,
    column,
    event,
    func,
)
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, mapped_column

from agents_collective.db import Base, UTCDateTime

_DESCRIPTION_BYTES = 8192
_RECEIPT_BYTES = 1024


class Task(Base):
    __tablename__ = "ac_tasks"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        CheckConstraint("state IN ('open','claimed','cancelled')", name="state"),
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
        Index("ix_ac_tasks_workspace_state_id", "workspace_id", "state", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("ac_workspaces.id", ondelete="RESTRICT"))
    creator_member_id: Mapped[str] = mapped_column(ForeignKey("ac_members.id", ondelete="RESTRICT"))
    creator_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("ac_agents.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    brief_version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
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


class TaskAttempt(Base):
    __tablename__ = "ac_task_attempts"
    __table_args__ = (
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
                "end_reason IS NOT NULL AND end_reason IN ('released','expired','cancelled') "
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
        UniqueConstraint(
            "workspace_id", "operation", "member_id", "actor_kind", "actor_id", "idempotency_key"
        ),
        ForeignKeyConstraint(
            ["task_id", "workspace_id"],
            ["ac_tasks.id", "ac_tasks.workspace_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("operation IN ('create','claim','release','cancel')", name="operation"),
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


@event.listens_for(Base.metadata, "after_create")
def _install_task_guards(metadata: MetaData, connection: Connection, **kwargs: Any) -> None:
    from agents_collective.models.task_guards import TASK_TABLES, install_task_guards

    if TASK_TABLES.issubset(table.name for table in kwargs.get("tables", ())):
        install_task_guards(connection)


@event.listens_for(Base.metadata, "after_drop")
def _remove_task_guard_functions(metadata: MetaData, connection: Connection, **kwargs: Any) -> None:
    from agents_collective.models.task_guards import TASK_TABLES, remove_task_guard_functions

    if TASK_TABLES.issubset(table.name for table in kwargs.get("tables", ())):
        remove_task_guard_functions(connection)
