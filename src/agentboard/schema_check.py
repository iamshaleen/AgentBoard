"""Schema drift detection (T-130): compare the LIVE database with `Base.metadata`.

Why this exists: v1 has no migrations. `Base.metadata.create_all` only creates MISSING TABLES;
it never adds a column, index or constraint to a table that already exists. A database file
created by an older AgentBoard therefore silently keeps its old shape, and every request that
touches a newer column fails later as an anonymous `500 internal_error` (`no such column`).
This module turns that into an explicit, early, readable error.

Two pure-ish halves, both unit-testable:

* `expected_spec(metadata, dialect_name)` / `read_actual_spec(connection)` build a
  `SchemaSpec`: per table its columns (nullability), index names, unique column sets and CHECK
  constraints;
* `compare_specs(expected, actual)` is a pure function returning the `Drift` list (sorted,
  empty when the database matches).

What counts as drift (and what deliberately does not):

Reported: missing table; missing or extra column; NULL <-> NOT NULL change; missing index (by
name); missing or unexpected UNIQUE (compared by column set, constraint or unique index);
missing CHECK (by name); changed CHECK text (SQLite only).

Not reported: column type width (INTEGER vs BIGINT, VARCHAR(64) vs VARCHAR(32)), server
defaults, foreign keys, extra indexes, extra tables (e.g. `alembic_version`).

`find_drift` only READS (catalogue queries); it never writes to the database.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Dialect
from sqlalchemy.ext.asyncio import AsyncConnection

from agentboard.models import Base

__all__ = [
    "Drift",
    "SchemaDriftError",
    "SchemaSpec",
    "SchemaStatus",
    "TableSpec",
    "compare_specs",
    "expected_spec",
    "find_drift",
    "format_drift_message",
    "has_unhinted_drift",
    "upgrade_hints",
    "read_actual_spec",
]

#: Remedy text shared by the startup refusal, `admin db-check` and the README.
REMEDY_DEV: Final = (
    "dev:  stop the server, then run `python -m agentboard.admin db-reset-dev` "
    "(moves the database to a timestamped .bak file and creates a fresh schema), or delete "
    "the SQLite file"
)
REMEDY_PROD: Final = (
    "prod: apply the migrations for this release to the database "
    "(see README, 'Upgrading / stale dev database')"
)

#: T-236 (PLAN_T235 section 12.3, M-6): known upgrade remedies, keyed by `(table, kind, name)`.
#: `format_drift_message` adds the hint for each matching difference, so the startup refusal and
#: `admin db-check` both say what to do. No migration exists; these are reset instructions only.
_T236_HINT: Final = (
    "T-236 added memberships.ai_model (NOT NULL). There are no legacy members and no "
    "migration: reset this database once with `python -m agentboard.admin db-reset-dev "
    "--force` (a backup is kept). On Postgres, recreate the database; no ALTER is offered."
)
UPGRADE_HINTS: Final[dict[tuple[str, str, str], str]] = {
    ("memberships", "missing_column", "ai_model"): _T236_HINT,
    # the column's named CHECK is missing from the same pre-T-236 database
    ("memberships", "missing_check", "ck_memberships_ai_model_length"): _T236_HINT,
}

#: Longest drift list printed in full (the rest is summarised as "... and N more").
_MAX_LISTED: Final = 100

_WS = re.compile(r"\s+")


@dataclass(frozen=True, slots=True, order=True)
class Drift:
    """One difference between the models and the live database."""

    table: str
    kind: str
    name: str
    detail: str = field(default="", compare=False)

    def __str__(self) -> str:
        target = f"{self.table}.{self.name}" if self.name else self.table
        return f"{target}: {self.detail}" if self.detail else f"{target}: {self.kind}"


@dataclass(frozen=True, slots=True)
class TableSpec:
    """The comparable shape of one table."""

    #: column name -> (nullable, rendered type; the type is informational only)
    columns: dict[str, tuple[bool, str]]
    primary_key: frozenset[str]
    indexes: frozenset[str]
    #: each UNIQUE constraint or unique index as a sorted column tuple
    uniques: frozenset[tuple[str, ...]]
    #: CHECK name -> normalised SQL text (None when not comparable on this dialect)
    checks: dict[str, str | None]


type SchemaSpec = dict[str, TableSpec]


@dataclass(slots=True)
class SchemaStatus:
    """What the startup check found; kept on `app.state.schema_status` for `/healthz`."""

    mode: str
    #: False when the check did not run (`SCHEMA_CHECK=off`).
    checked: bool = False
    drift: list[Drift] = field(default_factory=list)

    @property
    def state(self) -> str:
        """`ok` | `drift` | `unchecked` (the value `/healthz` reports as `schema`)."""
        if not self.checked:
            return "unchecked"
        return "drift" if self.drift else "ok"


class SchemaDriftError(RuntimeError):
    """The live database does not match the models and the operator chose to refuse to start."""

    def __init__(self, message: str, drift: list[Drift]) -> None:
        super().__init__(message)
        self.drift = drift


# --------------------------------------------------------------------------------------
# Expected side: derived from the models
# --------------------------------------------------------------------------------------


def _normalise_sql(text: str) -> str:
    """Whitespace-, case- and outer-paren-insensitive form of a CHECK expression."""
    compact = _WS.sub("", text).lower()
    while compact.startswith("(") and compact.endswith(")") and _balanced(compact[1:-1]):
        compact = compact[1:-1]
    return compact


def _balanced(text: str) -> bool:
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _model_check_text(constraint: sa.CheckConstraint, dialect: Dialect) -> str | None:
    """The CHECK expression exactly as DDL renders it on `dialect` (SQLite only), or None."""
    if dialect.name != "sqlite":
        return None
    try:
        compiler = dialect.statement_compiler(dialect, None)
        rendered = compiler.process(constraint.sqltext, include_table=False, literal_binds=True)
    except (sa.exc.CompileError, TypeError, AttributeError):  # pragma: no cover - defensive
        return None
    return _normalise_sql(str(rendered))


def expected_spec(metadata: sa.MetaData, dialect: Dialect) -> SchemaSpec:
    """The `SchemaSpec` the models describe (what `create_all` would create)."""
    spec: SchemaSpec = {}
    for table in metadata.sorted_tables:
        uniques: set[tuple[str, ...]] = set()
        checks: dict[str, str | None] = {}
        for constraint in table.constraints:
            if isinstance(constraint, sa.UniqueConstraint):
                uniques.add(tuple(sorted(column.name for column in constraint.columns)))
            elif isinstance(constraint, sa.CheckConstraint) and constraint.name:
                checks[str(constraint.name)] = _model_check_text(constraint, dialect)
        for index in table.indexes:
            if index.unique:
                uniques.add(tuple(sorted(column.name for column in index.columns)))
        spec[table.name] = TableSpec(
            columns={
                column.name: (bool(column.nullable), column.type.compile(dialect=dialect))
                for column in table.columns
            },
            primary_key=frozenset(column.name for column in table.primary_key.columns),
            indexes=frozenset(str(index.name) for index in table.indexes if index.name),
            uniques=frozenset(uniques),
            checks=checks,
        )
    return spec


# --------------------------------------------------------------------------------------
# Actual side: read from the live database
# --------------------------------------------------------------------------------------


def read_actual_spec(connection: Connection, table_names: Iterable[str]) -> SchemaSpec:
    """Read the live shape of each of `table_names` that exists (sync; use via `run_sync`).

    Only catalogue queries are issued; nothing is written."""
    inspector = sa.inspect(connection)
    present = set(inspector.get_table_names())
    compare_text = connection.dialect.name == "sqlite"
    spec: SchemaSpec = {}
    for name in table_names:
        if name not in present:
            continue
        uniques: set[tuple[str, ...]] = set()
        for unique in inspector.get_unique_constraints(name):
            uniques.add(tuple(sorted(unique["column_names"])))
        indexes: set[str] = set()
        for index in inspector.get_indexes(name):
            if index.get("name"):
                indexes.add(str(index["name"]))
            if index.get("unique"):
                uniques.add(tuple(sorted(str(c) for c in index["column_names"] if c)))
        checks: dict[str, str | None] = {}
        for check in inspector.get_check_constraints(name):
            if check.get("name"):
                text = check.get("sqltext")
                checks[str(check["name"])] = (
                    _normalise_sql(str(text)) if compare_text and text else None
                )
        pk = inspector.get_pk_constraint(name)
        spec[name] = TableSpec(
            columns={
                str(column["name"]): (bool(column["nullable"]), str(column["type"]))
                for column in inspector.get_columns(name)
            },
            primary_key=frozenset(str(c) for c in pk.get("constrained_columns") or ()),
            indexes=frozenset(indexes),
            uniques=frozenset(uniques),
            checks=checks,
        )
    return spec


# --------------------------------------------------------------------------------------
# Comparison (pure)
# --------------------------------------------------------------------------------------


def _columns_text(columns: tuple[str, ...]) -> str:
    return "(" + ", ".join(columns) + ")"


def compare_specs(expected: SchemaSpec, actual: SchemaSpec) -> list[Drift]:
    """Every difference between the models (`expected`) and the database (`actual`), sorted."""
    drift: list[Drift] = []
    for table, want in expected.items():
        have = actual.get(table)
        if have is None:
            drift.append(Drift(table, "missing_table", "", "table is missing from the database"))
            continue
        drift.extend(_compare_columns(table, want, have))
        for index in sorted(want.indexes - have.indexes):
            drift.append(Drift(table, "missing_index", index, "index is missing from the database"))
        drift.extend(_compare_uniques(table, want, have))
        drift.extend(_compare_checks(table, want, have))
    return sorted(drift)


def _compare_columns(table: str, want: TableSpec, have: TableSpec) -> list[Drift]:
    drift: list[Drift] = []
    for name, (nullable, type_text) in want.columns.items():
        if name not in have.columns:
            null_text = "nullable" if nullable else "NOT NULL"
            drift.append(
                Drift(
                    table,
                    "missing_column",
                    name,
                    f"column is missing from the database (model: {type_text}, {null_text})",
                )
            )
            continue
        if name in want.primary_key:
            continue
        have_nullable = have.columns[name][0]
        if have_nullable != nullable:
            drift.append(
                Drift(
                    table,
                    "nullability_changed",
                    name,
                    f"model says {'nullable' if nullable else 'NOT NULL'}, "
                    f"database says {'nullable' if have_nullable else 'NOT NULL'}",
                )
            )
    for name, (nullable, type_text) in have.columns.items():
        if name not in want.columns:
            null_text = "nullable" if nullable else "NOT NULL"
            drift.append(
                Drift(
                    table,
                    "extra_column",
                    name,
                    f"column exists in the database but not in the model "
                    f"({type_text}, {null_text})",
                )
            )
    return drift


def _compare_uniques(table: str, want: TableSpec, have: TableSpec) -> list[Drift]:
    drift: list[Drift] = []
    # A primary key is unique by definition; the model side lists only declared uniques, and the
    # database side may list one as a unique index, so ignore it on both sides.
    pk = (tuple(sorted(want.primary_key)),)
    for columns in sorted(want.uniques - have.uniques):
        drift.append(
            Drift(
                table,
                "missing_unique",
                _columns_text(columns),
                f"UNIQUE {_columns_text(columns)} is missing from the database",
            )
        )
    for columns in sorted(have.uniques - want.uniques):
        if columns in pk:
            continue
        drift.append(
            Drift(
                table,
                "unexpected_unique",
                _columns_text(columns),
                f"UNIQUE {_columns_text(columns)} exists in the database but not in the model",
            )
        )
    return drift


def _compare_checks(table: str, want: TableSpec, have: TableSpec) -> list[Drift]:
    drift: list[Drift] = []
    for name, expected_text in want.checks.items():
        if name not in have.checks:
            drift.append(
                Drift(table, "missing_check", name, "CHECK constraint is missing from the database")
            )
            continue
        actual_text = have.checks[name]
        if expected_text is not None and actual_text is not None and expected_text != actual_text:
            drift.append(
                Drift(
                    table,
                    "changed_check",
                    name,
                    "CHECK constraint differs from the model "
                    f"(database: {actual_text}; model: {expected_text})",
                )
            )
    return drift


# --------------------------------------------------------------------------------------
# Database-facing entry point and message
# --------------------------------------------------------------------------------------


async def find_drift(
    connection: AsyncConnection, metadata: sa.MetaData | None = None
) -> list[Drift]:
    """Compare the database behind `connection` with `metadata` (default: the models).

    Read-only. (`agentboard.models` is imported above, so every table is registered.)"""
    if metadata is None:
        metadata = Base.metadata
    want = expected_spec(metadata, connection.dialect)
    have = await connection.run_sync(read_actual_spec, list(want))
    return compare_specs(want, have)


def upgrade_hints(drift: list[Drift]) -> list[str]:
    """The known-upgrade hints that match `drift`, each once, in drift order."""
    return list(
        dict.fromkeys(
            UPGRADE_HINTS[key]
            for key in ((d.table, d.kind, d.name) for d in drift)
            if key in UPGRADE_HINTS
        )
    )


def has_unhinted_drift(drift: list[Drift]) -> bool:
    """True when a difference has no `UPGRADE_HINTS` entry (the generic remedy applies)."""
    return any((d.table, d.kind, d.name) not in UPGRADE_HINTS for d in drift)


def format_drift_message(database: str, drift: list[Drift], *, refusing: bool = True) -> str:
    """The multi-line operator message: database, every difference, the remedy.

    `database` must already be rendered without its password."""
    head = (
        "AgentBoard refuses to start: the database schema does not match the application models."
        if refusing
        else "The database schema does not match the application models (SCHEMA_CHECK != strict: "
        "starting anyway)."
    )
    lines = [head, f"  database: {database}", f"  differences ({len(drift)}):"]
    lines.extend(f"    - {item}" for item in drift[:_MAX_LISTED])
    if len(drift) > _MAX_LISTED:
        lines.append(f"    ... and {len(drift) - _MAX_LISTED} more")
    hints = upgrade_hints(drift)
    if hints:
        lines.append("  known upgrade:")
        lines.extend(f"    {hint}" for hint in hints)
    lines += [
        "  cause: the schema is created with create_all, which never alters existing tables "
        "(there are no migrations yet), so a database created by an older AgentBoard keeps its "
        "old shape and requests touching newer columns fail with 500 'no such column'.",
        "  remedy:",
        f"    {REMEDY_DEV}",
        f"    {REMEDY_PROD}",
        "  emergency override (not recommended): SCHEMA_CHECK=warn (start, /healthz reports 503) "
        "or SCHEMA_CHECK=off (no check).",
    ]
    return "\n".join(lines)
