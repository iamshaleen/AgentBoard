"""Shared 0016 audit projection, baseline and database-side intent insertion."""

# SQL fragments consist of fixed vocabulary and dialect-quoted schema identifiers.
# ruff: noqa: S608

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from agents_collective.models.audit_projection_v1 import ACTIONS, ORIGINS, OUTCOMES


def _approved(prefix: str, *, pg: bool, extra_actions: frozenset[str] = frozenset()) -> str:
    collation = '"C"' if pg else "BINARY"
    clauses = []
    for column, vocabulary in (
        ("action", ACTIONS | extra_actions),
        ("origin", ORIGINS),
        ("outcome", OUTCOMES),
    ):
        field = f"{prefix}{column}"
        # All literals come from the frozen source vocabulary.
        values = ", ".join("'" + value + "'" for value in sorted(vocabulary))
        present = f"{field} COLLATE {collation} IN ({values})"
        clauses.append(present if column == "action" else f"({field} IS NULL OR {present})")
    at = f"{prefix}at"
    clauses.append(
        f"{at} BETWEEN TIMESTAMPTZ '0001-01-01 00:00:00+00' "
        "AND TIMESTAMPTZ '9999-12-31 23:59:59.999999+00'"
        if pg
        else f"(typeof({at}) = 'text' AND {at} GLOB '????-??-??[ T]??:??:??*' "
        f"AND substr({at}, 1, 4) >= '0001' "
        f"AND strftime('%Y-%m-%dT%H:%M:%S', substr({at}, 1, 19), '+0 seconds') "
        f"= replace(substr({at}, 1, 19), ' ', 'T') "
        f"AND (length({at}) = 19 OR (length({at}) BETWEEN 21 AND 26 "
        f"AND substr({at}, 20, 1) = '.' AND substr({at}, 21) NOT GLOB '*[^0-9]*')))"
    )
    return " AND ".join(clauses)


def _schema(bind: Connection) -> str:
    return (
        bind.dialect.identifier_preparer.quote_identifier(
            bind.exec_driver_sql("SELECT current_schema()").scalar_one()
        )
        + "."
    )


def install_audit_integrity_guards(
    bind: Connection, *, extra_actions: frozenset[str] = frozenset()
) -> None:
    pg = bind.dialect.name == "postgresql"
    schema = _schema(bind) if pg else ""
    audit = schema + "ac_audit"
    tail = schema + "ac_audit_tail"
    intents = schema + "ac_audit_intents"
    clock = "clock_timestamp()" if pg else "CURRENT_TIMESTAMP"
    if pg:
        bind.exec_driver_sql(f"LOCK TABLE {audit} IN SHARE ROW EXCLUSIVE MODE")
    if (
        bind.exec_driver_sql(
            f"SELECT 1 FROM {audit} WHERE ({_approved('', pg=pg)}) IS NOT TRUE LIMIT 1"
        ).first()
        is not None
    ):
        raise RuntimeError("0016 found audit metadata outside the approved projection")
    bind.execute(
        text(
            f"INSERT INTO {tail} (id, epoch, last_sequence, baseline_through) "
            f"SELECT 1, :epoch, count(*), count(*) FROM {audit}"
        ),
        {"epoch": str(uuid4())},
    )
    ordering = (
        'at, id COLLATE "C"'
        if pg
        else "replace(substr(at, 1, 19), ' ', 'T') || '.' || "
        "substr(substr(at, 21) || '000000', 1, 6), id COLLATE BINARY"
    )
    bind.exec_driver_sql(
        f"INSERT INTO {intents} (sequence, audit_id, at, enqueued_at, action, origin, outcome) "
        f"SELECT row_number() OVER (ORDER BY {ordering}), id, at, {clock}, action, origin, outcome "
        f"FROM {audit}"
    )
    install_audit_enqueue_trigger(bind, extra_actions=extra_actions)


def postgres_enqueue_body_v1(schema: str, extra_actions: frozenset[str]) -> str:
    """Render the body persisted in pg_proc for the v1 projection."""
    approved = _approved("NEW.", pg=True, extra_actions=extra_actions)
    tail = schema + "ac_audit_tail"
    intents = schema + "ac_audit_intents"
    return f"""
            DECLARE next_sequence bigint;
            BEGIN
                IF ({approved}) IS NOT TRUE THEN
                    RAISE EXCEPTION 'audit metadata outside approved projection'
                        USING ERRCODE = '23514';
                END IF;
                UPDATE {tail} SET last_sequence = last_sequence + 1 WHERE id = 1
                    RETURNING last_sequence INTO STRICT next_sequence;
                INSERT INTO {intents} (sequence, audit_id, at, enqueued_at, action, origin, outcome)
                    VALUES (next_sequence, NEW.id, NEW.at, clock_timestamp(),
                            NEW.action, NEW.origin, NEW.outcome);
                RETURN NEW;
            END
            """


def install_audit_enqueue_trigger(
    bind: Connection, *, extra_actions: frozenset[str] = frozenset()
) -> None:
    pg = bind.dialect.name == "postgresql"
    schema = _schema(bind) if pg else ""
    audit = schema + "ac_audit"
    tail = schema + "ac_audit_tail"
    intents = schema + "ac_audit_intents"
    if pg:
        if "$queue$" in schema:
            raise RuntimeError("unsupported Collective schema identifier")
        function = schema + "ac_enqueue_audit"
        body = postgres_enqueue_body_v1(schema, extra_actions)
        bind.exec_driver_sql(
            f"""
            CREATE FUNCTION {function}() RETURNS trigger
            LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $queue${body}$queue$
            """
        )
        bind.exec_driver_sql(f"REVOKE ALL ON FUNCTION {function}() FROM PUBLIC")
        bind.exec_driver_sql(
            f"CREATE TRIGGER ac_audit_enqueue AFTER INSERT ON {audit} "
            f"FOR EACH ROW EXECUTE FUNCTION {function}()"
        )
    else:
        approved = _approved("NEW.", pg=False, extra_actions=extra_actions)
        bind.exec_driver_sql(
            f"""
            CREATE TRIGGER ac_audit_enqueue AFTER INSERT ON ac_audit BEGIN
                SELECT RAISE(ABORT, 'audit metadata outside approved projection')
                    WHERE ({approved}) IS NOT TRUE;
                SELECT RAISE(ABORT, 'audit queue identity is missing or already recorded')
                    WHERE NOT EXISTS (SELECT 1 FROM {tail} WHERE id = 1)
                       OR EXISTS (SELECT 1 FROM {intents} WHERE audit_id = NEW.id);
                UPDATE {tail} SET last_sequence = last_sequence + 1 WHERE id = 1;
                INSERT INTO {intents} (sequence, audit_id, at, enqueued_at, action, origin, outcome)
                    SELECT last_sequence, NEW.id, NEW.at, CURRENT_TIMESTAMP,
                           NEW.action, NEW.origin, NEW.outcome
                    FROM {tail} WHERE id = 1;
            END
            """
        )


def drop_audit_integrity_guards(bind: Connection) -> None:
    if bind.dialect.name == "postgresql":
        schema = _schema(bind)
        bind.exec_driver_sql(f"DROP TRIGGER IF EXISTS ac_audit_enqueue ON {schema}ac_audit")
        bind.exec_driver_sql(f"DROP FUNCTION IF EXISTS {schema}ac_enqueue_audit()")
    else:
        bind.exec_driver_sql("DROP TRIGGER IF EXISTS ac_audit_enqueue")
