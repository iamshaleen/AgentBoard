"""Every partial index carries both dialect clauses (plan section 4.3, P1.7).

Walks `Base.metadata`, so tables added in later tasks are covered. Passes trivially until the first
partial index exists.
"""

from __future__ import annotations

from agents_collective import models  # noqa: F401  (registers the ac_* tables on Base.metadata)
from agents_collective.db import Base


def test_every_partial_index_has_both_dialect_clauses() -> None:
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            keys = set(index.dialect_kwargs)
            if any(key.endswith("_where") for key in keys):
                assert {"sqlite_where", "postgresql_where"} <= keys, index.name
