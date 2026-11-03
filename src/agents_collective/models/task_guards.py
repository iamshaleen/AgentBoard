"""Shared connection-local task history guards for migrations and metadata stores."""

from __future__ import annotations

from sqlalchemy.engine import Connection

TASK_TABLES = frozenset(
    {"ac_tasks", "ac_task_attempts", "ac_task_mutations", "ac_agent_task_grants"}
)


def install_task_guards(bind: Connection) -> None:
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
    if bind.dialect.name == "sqlite":
        for table, columns in frozen.items():
            condition = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in columns)
            if table == "ac_task_attempts":
                condition += (
                    " OR (OLD.ended_at IS NOT NULL AND (NEW.ended_at IS NOT OLD.ended_at OR "
                    "NEW.end_reason IS NOT OLD.end_reason))"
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
    for table, condition in associations.items():
        if bind.dialect.name == "sqlite":
            for action in ("INSERT", "UPDATE"):
                bind.exec_driver_sql(
                    f"CREATE TRIGGER {table}_scope_{action.lower()} BEFORE {action} ON {table} "
                    f"WHEN {condition} BEGIN SELECT RAISE(ABORT, 'Invalid task association'); END"
                )
        else:
            function = table + "_scope"
            bind.exec_driver_sql(
                f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$ "
                f"BEGIN IF {condition} THEN RAISE EXCEPTION 'Invalid task association' "
                "USING ERRCODE = '23514'; END IF; RETURN NEW; END $$"
            )
            bind.exec_driver_sql(
                f"CREATE TRIGGER {table}_scope BEFORE INSERT OR UPDATE ON {table} "
                f"FOR EACH ROW EXECUTE FUNCTION {function}()"
            )


def remove_task_guard_functions(bind: Connection) -> None:
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("DROP FUNCTION IF EXISTS ac_task_guard()")
        for table in sorted(TASK_TABLES):
            bind.exec_driver_sql("DROP FUNCTION IF EXISTS " + table + "_scope()")
