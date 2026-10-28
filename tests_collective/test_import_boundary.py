"""Static import boundary between AgentBoard and Agents Collective (plan section 3.1-3.2).

These tests walk the AST of every Python file in each tree and fail on any import of the other
product's top-level package. Only import statements count: a string mentioning the package name
is not an import.
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
    return found


def _banned_imports(roots: list[str], banned: str) -> list[str]:
    violations: list[str] = []
    for root in roots:
        for path in sorted((_REPO_ROOT / root).rglob("*.py")):
            for module in sorted(_imported_modules(path)):
                if module == banned or module.startswith(banned + "."):
                    violations.append(f"{path.relative_to(_REPO_ROOT)} imports {module}")
    return violations


def test_collective_never_imports_agentboard() -> None:
    violations = _banned_imports(
        ["src/agents_collective", "tests_collective"],
        "agentboard",
    )
    assert violations == []


def test_agentboard_never_imports_collective() -> None:
    violations = _banned_imports(
        ["src/agentboard", "tests", "examples"],
        "agents_collective",
    )
    assert violations == []
