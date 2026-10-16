"""T-231: the live-test project never imports the AgentBoard package.

`examples/live_test/pyproject.toml` says no file in this project imports `agentboard`: the tooling
reaches AgentBoard only over HTTP (REST and MCP), and the project's venv does not install it. A
lazy import inside a test body used to slip through, because nothing failed until that test ran in
this venv. This scan parses every Python file here, so an import at any depth is caught.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = "agentboard"
MIN_SCANNED_FILES = 10  # 20 .py files on 2026-10-17; the floor stops a wrong root from passing


def imported_roots(tree: ast.AST) -> list[tuple[int, str]]:
    """(line, first dotted part) of every absolute import in the tree, at any depth."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name.split(".")[0]) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.append((node.lineno, node.module.split(".")[0]))
    return found


def test_no_live_test_module_imports_agentboard() -> None:
    project = Path(__file__).resolve().parents[1]
    offenders: list[str] = []
    scanned = 0
    for path in sorted(project.rglob("*.py")):
        relative = path.relative_to(project)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        scanned += 1
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders.extend(
            f"{relative}:{line}" for line, root in imported_roots(tree) if root == PACKAGE
        )
    assert scanned >= MIN_SCANNED_FILES
    assert offenders == []
