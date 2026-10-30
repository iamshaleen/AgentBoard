from __future__ import annotations

import ast
from pathlib import Path

import pytest


def _event_writes(source: str) -> list[int]:
    tree = ast.parse(source)
    # Follow import aliases too: a renamed Event/insert must not bypass this guard.
    events = {"Event"}
    inserts = {"insert"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "Event":
                    events.add(alias.asname or alias.name)
                if alias.name == "insert":
                    inserts.add(alias.asname or alias.name)
    writes = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        method = (
            node.func.attr
            if isinstance(node.func, ast.Attribute)
            else node.func.id
            if isinstance(node.func, ast.Name)
            else ""
        )
        if names & events and method in {"add", "add_all", "insert", *inserts}:
            writes.append(node.lineno)
    return writes


def test_production_event_inserts_have_one_writer() -> None:
    writers: list[str] = []
    for path in Path("src/agents_collective").rglob("*.py"):
        if path.name == "events.py" and path.parent.name == "services":
            continue
        writers.extend(f"{path}:{line}" for line in _event_writes(path.read_text()))
    assert writers == []


@pytest.mark.parametrize(
    "source",
    [
        'db.add(Event(kind="x"))',
        'db.add_all([Event(kind="x")])',
        'await db.execute(insert(Event).values(kind="x"))',
        'await db.execute(Event.__table__.insert().values(kind="x"))',
        "from agents_collective.models import Event as E\n"
        "from sqlalchemy import insert as ins\nawait db.execute(ins(E))",
    ],
)
def test_guard_rejects_forbidden_writer_negative_controls(source: str) -> None:
    assert _event_writes(source)


def test_guard_accepts_event_read() -> None:
    assert not _event_writes("await db.execute(select(Event))")
