"""PostgreSQL migration authority and opt-in runtime privilege checks."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from agents_collective.models.audit_integrity_guards import postgres_enqueue_body_v1
from agents_collective.models.audit_projection_v1 import (
    ERASURE_ACTIONS,
    LISTENER_ACTIONS,
    PRIVACY_ACTIONS,
    RETENTION_ACTIONS,
)

OWNER_ROLE = "collective_owner"
MIGRATOR_ROLE = "collective_migrator"
# New tables require an explicit grant decision.
_RUNTIME_TABLES = frozenset(
    {
        "ac_a2a_tasks",
        "ac_a2a_delivery_heads",
        "ac_a2a_delivery_events",
        "ac_agent_task_grants",
        "ac_agent_workspaces",
        "ac_agents",
        "ac_api_keys",
        "ac_artifact_versions",
        "ac_auth_admission",
        "ac_console_interactive_auth",
        "ac_console_sessions",
        "ac_deletion_receipts",
        "ac_erasure_requests",
        "ac_identity_suppression",
        "ac_events",
        "ac_identities",
        "ac_invite_redemptions",
        "ac_invites",
        "ac_join_pending",
        "ac_login_pending",
        "ac_members",
        "ac_messaging_grants",
        "ac_a2a_listeners",
        "ac_oauth_authorization_codes",
        "ac_oauth_client_activity",
        "ac_oauth_clients",
        "ac_oauth_consents",
        "ac_oauth_pending_authorizations",
        "ac_oauth_token_families",
        "ac_oauth_token_pairs",
        "ac_privacy_exports",
        "ac_reviews",
        "ac_task_attempts",
        "ac_task_mutations",
        "ac_tasks",
        "ac_users",
        "ac_workspaces",
    }
)
_MIGRATION_BLOCKED_ROLES = frozenset(
    {"collective_runtime", "collective_checkpoint", "collective_maintenance"}
)


class DatabaseRoleError(RuntimeError):
    """The current database connection does not meet the role requirements."""


def enter_migration_role(connection: Connection) -> bool:
    """Assume the managed owner for this transaction; keep unmanaged dev schemas usable."""
    if connection.dialect.name != "postgresql":
        return False
    session_role, current_role, schema_owner = connection.exec_driver_sql(
        """
        SELECT session_user, current_user, pg_get_userbyid(nspowner)
        FROM pg_namespace WHERE nspname = current_schema()
        """
    ).one_or_none() or (None, None, None)
    if {session_role, current_role} & _MIGRATION_BLOCKED_ROLES or session_role is None:
        raise DatabaseRoleError("database role cannot run Collective migrations")
    if schema_owner != OWNER_ROLE and session_role != MIGRATOR_ROLE:
        return False
    if session_role != MIGRATOR_ROLE or schema_owner != OWNER_ROLE:
        raise DatabaseRoleError("managed Collective migrations require the migrator login")
    connection.exec_driver_sql("SET LOCAL ROLE collective_owner")
    return True


def grant_runtime_access(connection: Connection) -> None:
    """Grant access only to known Collective relations, including on a fresh managed schema."""
    quote = connection.dialect.identifier_preparer.quote_identifier
    schema = quote(connection.exec_driver_sql("SELECT current_schema()").scalar_one())
    names = set(
        connection.exec_driver_sql(
            """
            SELECT relname FROM pg_class
            WHERE relnamespace = current_schema()::regnamespace AND relkind = 'r'
            """
        ).scalars()
    )
    for name in sorted(names & _RUNTIME_TABLES):
        connection.exec_driver_sql(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON {schema}.{quote(name)} TO collective_runtime"
        )
    if "ac_audit" in names:
        connection.exec_driver_sql(
            f"GRANT SELECT, INSERT ON {schema}.ac_audit TO collective_runtime"
        )
        connection.exec_driver_sql(f"GRANT INSERT ON {schema}.ac_audit TO collective_migrator")
    if "alembic_version" in names:
        connection.exec_driver_sql(
            f"GRANT SELECT ON {schema}.alembic_version TO collective_runtime"
        )
    sequence = connection.exec_driver_sql(
        "SELECT pg_get_serial_sequence(format('%I.ac_events', current_schema()), 'id')"
        if "ac_events" in names
        else "SELECT NULL"
    ).scalar_one()
    if sequence is not None:
        connection.exec_driver_sql(f"GRANT USAGE ON SEQUENCE {sequence} TO collective_runtime")
    if "ac_audit_checkpoint_delivery" in names:
        connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA {schema} TO collective_checkpoint")
        connection.exec_driver_sql(
            f"GRANT SELECT ON {schema}.ac_audit_tail, {schema}.ac_audit_intents "
            "TO collective_checkpoint, collective_runtime"
        )
        connection.exec_driver_sql(
            f"GRANT SELECT ON {schema}.ac_audit_checkpoints, "
            f"{schema}.ac_audit_checkpoint_delivery TO collective_runtime"
        )
        connection.exec_driver_sql(
            f"GRANT SELECT (id, at, action, origin, outcome) ON {schema}.ac_audit "
            "TO collective_checkpoint"
        )
        connection.exec_driver_sql(
            f"GRANT SELECT, INSERT ON {schema}.ac_audit_checkpoints, "
            f"{schema}.ac_audit_checkpoint_delivery TO collective_checkpoint"
        )
        receipt_columns = {
            column["name"]
            for column in inspect(connection).get_columns("ac_audit_checkpoint_delivery")
        }
        mode = ", retention_mode" if "retention_mode" in receipt_columns else ""
        connection.exec_driver_sql(
            f"GRANT UPDATE (state, attempts, lease_token, lease_until, retry_at, error_code, "
            f"remote_version, retention_until, verified_at{mode}) "
            f"ON {schema}.ac_audit_checkpoint_delivery TO collective_checkpoint"
        )


_RUNTIME_POSTURE = """
WITH reachable AS (
    SELECT oid, rolname, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls
    FROM pg_roles
    WHERE pg_has_role(session_user, oid, 'MEMBER')
), objects AS (
    SELECT ns.oid AS namespace, ns.nspowner,
           audit.oid AS audit, audit.relowner AS audit_owner,
           revision.oid AS revision, revision.relowner AS revision_owner
    FROM pg_namespace ns
    JOIN pg_class audit ON audit.oid = to_regclass('ac_audit')
    JOIN pg_class revision ON revision.oid = to_regclass('alembic_version')
    WHERE ns.nspname = current_schema()
      AND audit.relnamespace = ns.oid AND revision.relnamespace = ns.oid
      AND audit.relkind = 'r' AND revision.relkind = 'r'
), protected AS (
    SELECT namespace, nspowner, audit AS relation, audit_owner AS owner FROM objects
    UNION ALL
    SELECT namespace, nspowner, revision, revision_owner FROM objects
)
SELECT session_user = 'collective_runtime' AND current_user = session_user
    AND EXISTS (
        SELECT 1 FROM pg_roles owner
        WHERE owner.oid = nspowner AND owner.rolname = 'collective_owner'
          AND NOT (owner.rolcanlogin OR owner.rolsuper OR owner.rolcreaterole
                   OR owner.rolcreatedb OR owner.rolreplication OR owner.rolbypassrls)
    )
    AND pg_get_userbyid(audit_owner) = 'collective_owner'
    AND pg_get_userbyid(revision_owner) = 'collective_owner'
    AND has_table_privilege(audit, 'SELECT')
    AND has_table_privilege(audit, 'INSERT')
    AND has_table_privilege(revision, 'SELECT')
    AND NOT EXISTS (
        SELECT 1 FROM reachable r CROSS JOIN protected p
        WHERE r.rolname IN ('collective_owner', 'collective_migrator',
                            'collective_checkpoint', 'collective_maintenance')
            OR r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication OR r.rolbypassrls
            OR has_database_privilege(r.oid, current_database(), 'CREATE')
            OR has_schema_privilege(r.oid, p.namespace, 'CREATE')
            OR has_table_privilege(r.oid, p.relation, 'UPDATE, DELETE, TRUNCATE, TRIGGER')
            OR has_any_column_privilege(r.oid, p.relation, 'UPDATE')
            OR has_any_column_privilege(
                r.oid, p.relation, 'SELECT WITH GRANT OPTION, INSERT WITH GRANT OPTION'
            )
            OR (p.relation = revision AND has_any_column_privilege(r.oid, revision, 'INSERT'))
    )
    AND NOT EXISTS (
        SELECT 1 FROM reachable r
        JOIN pg_class relation ON relation.relnamespace = objects.namespace
        WHERE relation.relowner = r.oid
           OR (relation.relkind IN ('r', 'p', 'v', 'f')
               AND has_table_privilege(r.oid, relation.oid, 'TRIGGER'))
           OR (relation.relname IN ('ac_audit_tail', 'ac_audit_intents',
                                    'ac_audit_checkpoints', 'ac_audit_checkpoint_delivery')
               AND (has_table_privilege(r.oid, relation.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
                    OR has_any_column_privilege(r.oid, relation.oid, 'INSERT, UPDATE')))
    )
    AND NOT EXISTS (
        SELECT 1 FROM reachable r
        JOIN pg_proc proc ON proc.pronamespace = objects.namespace
        WHERE proc.proowner = r.oid
           OR (proc.prosecdef AND has_function_privilege(r.oid, proc.oid, 'EXECUTE'))
    )
FROM objects
"""


async def check_runtime_posture(engine: AsyncEngine) -> str:
    if engine.dialect.name == "sqlite":
        return "sqlite_functional_only"
    if engine.dialect.name != "postgresql":
        raise DatabaseRoleError("Collective role enforcement requires PostgreSQL")
    async with engine.connect() as connection:
        valid = (await connection.exec_driver_sql(_RUNTIME_POSTURE)).scalar_one_or_none()
    if not valid:
        raise DatabaseRoleError("Collective PostgreSQL runtime privileges failed verification")
    return "postgresql_restricted"


class AuditEnqueuePostureError(RuntimeError):
    """The PostgreSQL audit insert trigger failed catalog verification."""


_AUDIT_ENQUEUE_POSTURE = """
SELECT namespace.nspname, pg_catalog.pg_get_userbyid(proc.proowner), proc.prosrc
FROM pg_catalog.pg_namespace AS namespace
JOIN pg_catalog.pg_class AS audit ON audit.relnamespace = namespace.oid
JOIN pg_catalog.pg_trigger AS tg ON tg.tgrelid = audit.oid
JOIN pg_catalog.pg_proc AS proc ON proc.oid = tg.tgfoid
JOIN pg_catalog.pg_language AS language ON language.oid = proc.prolang
WHERE namespace.nspname = pg_catalog.current_schema()
  AND audit.relname = 'ac_audit' AND audit.relkind = 'r'
  AND tg.tgname = 'ac_audit_enqueue' AND NOT tg.tgisinternal
  AND tg.tgenabled = 'O' AND tg.tgtype = 5
  AND tg.tgnargs = 0 AND tg.tgqual IS NULL AND tg.tgconstraint = 0
  AND tg.tgoldtable IS NULL AND tg.tgnewtable IS NULL
  AND proc.pronamespace = namespace.oid AND proc.proname = 'ac_enqueue_audit'
  AND proc.pronargs = 0 AND proc.prokind = 'f'
  AND proc.prorettype = 'pg_catalog.trigger'::pg_catalog.regtype
  AND proc.prosecdef AND proc.proowner = audit.relowner
  AND proc.proconfig = ARRAY['search_path=pg_catalog']::pg_catalog.text[]
  AND language.lanname = 'plpgsql'
  AND pg_catalog.current_setting('session_replication_role') = 'origin'
"""


async def check_audit_enqueue_posture(engine: AsyncEngine, *, managed: bool) -> None:
    if engine.dialect.name != "postgresql":
        return
    async with engine.connect() as connection:
        row = (await connection.exec_driver_sql(_AUDIT_ENQUEUE_POSTURE)).one_or_none()
        if row is not None:
            schema, owner, body = row
            quoted = connection.dialect.identifier_preparer.quote_identifier(schema) + "."
            expected = postgres_enqueue_body_v1(
                quoted, PRIVACY_ACTIONS | RETENTION_ACTIONS | ERASURE_ACTIONS | LISTENER_ACTIONS
            )
            if (not managed or owner == OWNER_ROLE) and body.strip() == expected.strip():
                return
    raise AuditEnqueuePostureError(
        "Collective PostgreSQL audit enqueue trigger failed verification"
    )
