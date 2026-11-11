"""Shared connection-local task history guards for migrations and metadata stores."""

from __future__ import annotations

from sqlalchemy.engine import Connection

TASK_TABLES = frozenset(
    {"ac_tasks", "ac_task_attempts", "ac_task_mutations", "ac_agent_task_grants"}
)
RESULT_TABLES = frozenset({"ac_artifact_versions", "ac_reviews"})
TASK_TERMINAL_STATES = ("accepted", "cancelled", "rejected")
TASK_ACTIVE_CAP = 500
TASK_RECEIPT_CAP = 10000
_REDACTABLE = {"ac_artifact_versions": "result", "ac_reviews": "feedback"}
_SQLITE_HISTORY_IDENTITIES = {
    "ac_artifact_versions": (
        "id=NEW.id OR attempt_id=NEW.attempt_id "
        "OR (task_id=NEW.task_id AND version_no=NEW.version_no)"
    ),
    "ac_reviews": "id=NEW.id OR artifact_version_id=NEW.artifact_version_id",
}


def install_task_guards(
    bind: Connection, *, results: bool = False, lifecycle: bool = False
) -> None:
    # Immutable acquisition/history and association checks also cover non-ORM writers.
    frozen = {
        "ac_tasks": (
            "id",
            "workspace_id",
            "creator_member_id",
            "creator_agent_id",
            "title",
            "description",
            "brief_version",
            "created_at",
        ),
        "ac_task_attempts": (
            "id",
            "task_id",
            "workspace_id",
            "member_id",
            "agent_id",
            "brief_version",
            "lease_seconds",
            "started_at",
        ),
        "ac_task_mutations": (
            "id",
            "task_id",
            "workspace_id",
            "member_id",
            "user_id",
            "agent_id",
            "actor_kind",
            "actor_id",
            "operation",
            "idempotency_key",
            "request_hash",
            "result",
            "created_at",
        ),
    }
    if results:
        frozen.update(
            ac_artifact_versions=(
                "id",
                "workspace_id",
                "task_id",
                "version_no",
                "attempt_id",
                "author_user_id",
                "author_member_id",
                "author_agent_id",
                "brief_version",
                "sha256",
                "created_at",
            ),
            ac_reviews=(
                "id",
                "workspace_id",
                "task_id",
                "artifact_version_id",
                "reviewer_user_id",
                "reviewer_member_id",
                "decision",
                "created_at",
            ),
        )
    if lifecycle:
        frozen["ac_tasks"] += ("owner_user_id",)
    _install_immutable_guards(bind, frozen, results=results, lifecycle=lifecycle)

    associations = {
        "ac_tasks": (
            "NOT EXISTS (SELECT 1 FROM ac_members m WHERE m.id=NEW.creator_member_id "
            "AND m.workspace_id=NEW.workspace_id AND (NEW.creator_agent_id IS NULL OR"
            " EXISTS (SELECT 1 FROM ac_agents a WHERE a.id=NEW.creator_agent_id AND "
            "a.user_id=m.user_id))) OR (NEW.claimant_member_id IS NOT NULL AND NOT "
            "EXISTS (SELECT 1 FROM ac_task_attempts a WHERE a.id=NEW.attempt_id AND "
            "a.task_id=NEW.id AND a.workspace_id=NEW.workspace_id AND "
            "a.member_id=NEW.claimant_member_id AND (a.agent_id=NEW.claimant_agent_id"
            " OR (a.agent_id IS NULL AND NEW.claimant_agent_id IS NULL))))"
        ),
        "ac_task_attempts": (
            "NOT EXISTS (SELECT 1 FROM ac_members m WHERE m.id=NEW.member_id AND "
            "m.workspace_id=NEW.workspace_id AND (NEW.agent_id IS NULL OR EXISTS "
            "(SELECT 1 FROM ac_agents a WHERE a.id=NEW.agent_id AND "
            "a.user_id=m.user_id)))"
        ),
        "ac_task_mutations": (
            "NOT EXISTS (SELECT 1 FROM ac_members m WHERE m.id=NEW.member_id AND "
            "m.workspace_id=NEW.workspace_id AND m.user_id=NEW.user_id AND "
            "(NEW.agent_id IS NULL OR EXISTS (SELECT 1 FROM ac_agents a WHERE "
            "a.id=NEW.agent_id AND a.user_id=m.user_id)))"
        ),
        "ac_agent_task_grants": (
            "NOT EXISTS (SELECT 1 FROM ac_members m JOIN ac_agents a ON "
            "a.user_id=m.user_id WHERE m.id=NEW.member_id AND "
            "m.workspace_id=NEW.workspace_id AND a.id=NEW.agent_id AND "
            "a.oauth_family_id=NEW.oauth_family_id)"
        ),
    }
    if results:
        associations["ac_tasks"] += (
            " OR (NEW.latest_version_no > 0 AND NOT EXISTS (SELECT 1 "
            "FROM ac_artifact_versions v WHERE v.task_id=NEW.id AND "
            "v.workspace_id=NEW.workspace_id AND v.version_no=NEW.latest_version_no "
            "AND (NEW.reclaim_member_id IS NULL OR NEW.reclaim_member_id=v.author_member_id)))"
        )
        associations.update(
            ac_artifact_versions=(
                "NOT EXISTS (SELECT 1 FROM ac_task_attempts a JOIN ac_members m ON "
                "m.id=a.member_id WHERE a.id=NEW.attempt_id AND a.end_reason='submitted' "
                "AND m.user_id=NEW.author_user_id "
                "AND a.member_id=NEW.author_member_id AND "
                "(a.agent_id=NEW.author_agent_id OR (a.agent_id IS NULL AND "
                "NEW.author_agent_id IS NULL)))"
            ),
            ac_reviews=(
                "NOT EXISTS (SELECT 1 FROM ac_members m JOIN ac_artifact_versions v "
                "ON v.id=NEW.artifact_version_id WHERE m.id=NEW.reviewer_member_id "
                "AND m.workspace_id=NEW.workspace_id AND m.user_id=NEW.reviewer_user_id "
                "AND v.author_user_id<>NEW.reviewer_user_id)"
            ),
        )
    if lifecycle:
        associations["ac_tasks"] += (
            " OR NOT EXISTS (SELECT 1 FROM ac_members m WHERE m.id=NEW.creator_member_id "
            "AND m.workspace_id=NEW.workspace_id AND m.user_id=NEW.owner_user_id)"
        )
    _install_association_guards(bind, associations, lifecycle=lifecycle)
    if results:
        _install_capacity_guards(bind, lifecycle=lifecycle)


def _install_capacity_guards(bind: Connection, *, lifecycle: bool) -> None:
    terminal = ", ".join(f"'{state}'" for state in TASK_TERMINAL_STATES)
    active_filter = " AND deleted_at IS NULL" if lifecycle else ""
    new_active = " AND NEW.deleted_at IS NULL" if lifecycle else ""
    old_inactive = " OR OLD.deleted_at IS NOT NULL" if lifecycle else ""
    active = (
        "(SELECT count(*) FROM ac_tasks WHERE workspace_id=NEW.workspace_id "  # noqa: S608
        f"AND state NOT IN ({terminal}){active_filter})"
    )
    receipts = "(SELECT count(*) FROM ac_task_mutations WHERE workspace_id=NEW.workspace_id)"
    receipt_full = f"{receipts} + {active} >= {TASK_RECEIPT_CAP}"
    task_full = f"{active} >= {TASK_ACTIVE_CAP} OR {receipt_full}"
    for table, condition, insert_when, update_when in (
        (
            "ac_tasks",
            task_full,
            f"NEW.state NOT IN ({terminal}){new_active}",
            f"(OLD.state IN ({terminal}){old_inactive}) "
            f"AND NEW.state NOT IN ({terminal}){new_active}",
        ),
        ("ac_task_mutations", receipt_full, "1=1", None),
    ):
        if bind.dialect.name == "sqlite":
            for action, when in (("INSERT", insert_when), ("UPDATE", update_when)):
                if when is not None:
                    bind.exec_driver_sql(
                        f"CREATE TRIGGER {table}_capacity_{action.lower()} BEFORE {action} "
                        f"ON {table} WHEN ({when}) AND ({condition}) "
                        "BEGIN SELECT RAISE(ABORT, 'Task capacity exceeded'); END"
                    )
        else:
            events = "INSERT" if update_when is None else "INSERT OR UPDATE"
            when = (
                insert_when
                if update_when is None
                else f"({insert_when}) AND (TG_OP = 'INSERT' OR ({update_when}))"
            )
            bind.exec_driver_sql(
                f"CREATE FUNCTION {table}_capacity() RETURNS trigger LANGUAGE plpgsql AS $$ "
                f"BEGIN IF {when} THEN "
                "PERFORM 1 FROM ac_workspaces WHERE id=NEW.workspace_id FOR UPDATE; "
                f"IF {condition} THEN RAISE EXCEPTION 'Task capacity exceeded' "
                "USING ERRCODE = '23514'; END IF; END IF; RETURN NEW; END $$"
            )
            bind.exec_driver_sql(
                f"CREATE TRIGGER {table}_capacity BEFORE {events} ON {table} "
                f"FOR EACH ROW EXECUTE FUNCTION {table}_capacity()"
            )


def _install_immutable_guards(  # noqa: PLR0912
    bind: Connection, frozen: dict[str, tuple[str, ...]], *, results: bool, lifecycle: bool
) -> None:
    if bind.dialect.name == "sqlite":
        for table, columns in frozen.items():
            condition = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in columns)
            if table == "ac_task_attempts":
                condition += (
                    " OR (OLD.ended_at IS NOT NULL AND (NEW.ended_at IS NOT OLD.ended_at OR "
                    "NEW.end_reason IS NOT OLD.end_reason))"
                )
            if table in _REDACTABLE:
                condition += _reject_non_redaction(_REDACTABLE[table])
            if results and table == "ac_tasks":
                condition += " OR NEW.latest_version_no < OLD.latest_version_no"
            if lifecycle and table == "ac_tasks":
                condition += (
                    " OR (OLD.deleted_at IS NOT NULL AND "
                    "(NEW.deleted_at IS NULL OR NEW.deleted_at <> OLD.deleted_at))"
                )
            bind.exec_driver_sql(
                f"CREATE TRIGGER {table}_immutable BEFORE UPDATE ON {table} "
                f"WHEN {condition} BEGIN SELECT RAISE(ABORT, 'Immutable task history'); END"
            )
            bind.exec_driver_sql(
                f"CREATE TRIGGER {table}_retained_delete BEFORE DELETE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'Immutable task history'); END"
            )
    else:
        clauses = []
        for table, columns in frozen.items():
            condition = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in columns)
            if table == "ac_task_attempts":
                condition += (
                    " OR (OLD.ended_at IS NOT NULL AND (NEW.ended_at IS DISTINCT FROM "
                    "OLD.ended_at OR NEW.end_reason IS DISTINCT FROM OLD.end_reason))"
                )
            if table in _REDACTABLE:
                condition += _reject_non_redaction(_REDACTABLE[table])
            if results and table == "ac_tasks":
                condition += " OR NEW.latest_version_no < OLD.latest_version_no"
            if lifecycle and table == "ac_tasks":
                condition += (
                    " OR (OLD.deleted_at IS NOT NULL AND "
                    "(NEW.deleted_at IS NULL OR NEW.deleted_at <> OLD.deleted_at))"
                )
            clauses.append(
                f"IF TG_TABLE_NAME = '{table}' THEN IF {condition} THEN "
                "RAISE EXCEPTION 'Immutable task history' USING ERRCODE = '23514'; "
                "END IF; END IF;"
            )
        bind.exec_driver_sql(
            "CREATE FUNCTION ac_task_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Immutable task history' "
            "USING ERRCODE = '23514'; END IF; " + " ".join(clauses) + " RETURN NEW; END $$"
        )
        for table in frozen:
            bind.exec_driver_sql(
                f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION ac_task_guard()"
            )


def _install_association_guards(
    bind: Connection, associations: dict[str, str], *, lifecycle: bool
) -> None:
    for table, condition in associations.items():
        if bind.dialect.name == "sqlite":
            for action in ("INSERT", "UPDATE"):
                violation = condition
                if lifecycle and table == "ac_tasks" and action == "INSERT":
                    # REPLACE must not bypass the retained row's UPDATE/DELETE guards.
                    violation += " OR EXISTS (SELECT 1 FROM ac_tasks WHERE id=NEW.id)"
                if action == "INSERT" and table in _REDACTABLE:
                    violation += " OR " + _history_insert_violation(table)
                    # REPLACE can bypass SQLite's delete triggers on independent connections.
                    identity = _SQLITE_HISTORY_IDENTITIES[table]
                    violation += f" OR EXISTS (SELECT 1 FROM {table} WHERE {identity})"  # noqa: S608
                bind.exec_driver_sql(
                    f"CREATE TRIGGER {table}_scope_{action.lower()} BEFORE {action} ON {table} "
                    f"WHEN {violation} BEGIN SELECT RAISE(ABORT, 'Invalid task association'); END"
                )
        else:
            violation = condition
            if table in _REDACTABLE:
                violation += f" OR (TG_OP = 'INSERT' AND ({_history_insert_violation(table)}))"
            function = table + "_scope"
            bind.exec_driver_sql(
                f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$ "
                f"BEGIN IF {violation} THEN RAISE EXCEPTION 'Invalid task association' "
                "USING ERRCODE = '23514'; END IF; RETURN NEW; END $$"
            )
            bind.exec_driver_sql(
                f"CREATE TRIGGER {table}_scope BEFORE INSERT OR UPDATE ON {table} "
                f"FOR EACH ROW EXECUTE FUNCTION {function}()"
            )


def _history_insert_violation(table: str) -> str:
    condition = "NEW.tombstoned_at IS NOT NULL"
    if table == "ac_artifact_versions":
        condition += (
            " OR NEW.version_no <> 1 + COALESCE((SELECT MAX(v.version_no) "
            "FROM ac_artifact_versions v WHERE v.task_id=NEW.task_id), 0)"
        )
    return condition


def _reject_non_redaction(field: str) -> str:
    return (
        f" OR OLD.tombstoned_at IS NOT NULL OR NEW.tombstoned_at IS NULL "
        f"OR NEW.{field} IS NOT NULL"
    )


def drop_task_guards(bind: Connection, *, results: bool = False) -> None:
    tables = TASK_TABLES | RESULT_TABLES if results else TASK_TABLES
    for table in sorted(tables):
        if bind.dialect.name == "sqlite":
            for suffix in (
                "immutable",
                "retained_delete",
                "scope_insert",
                "scope_update",
                "capacity_insert",
                "capacity_update",
            ):
                bind.exec_driver_sql(f"DROP TRIGGER IF EXISTS {table}_{suffix}")
        else:
            for suffix in ("immutable", "scope", "capacity"):
                bind.exec_driver_sql(f"DROP TRIGGER IF EXISTS {table}_{suffix} ON {table}")
    remove_task_guard_functions(bind, results=results)


def remove_task_guard_functions(bind: Connection, *, results: bool = False) -> None:
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("DROP FUNCTION IF EXISTS ac_task_guard()")
        for table in sorted(TASK_TABLES | RESULT_TABLES if results else TASK_TABLES):
            bind.exec_driver_sql("DROP FUNCTION IF EXISTS " + table + "_scope()")
        if results:
            for table in ("ac_tasks", "ac_task_mutations"):
                bind.exec_driver_sql(f"DROP FUNCTION IF EXISTS {table}_capacity()")
