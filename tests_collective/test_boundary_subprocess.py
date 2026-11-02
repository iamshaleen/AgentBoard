"""Runtime boundary (plan section 3.3, P1-T10): the probe runs in its own process and loads no
AgentBoard module. The probe is self-contained: no `tests_collective` import, and only the standard
library, `agents_collective` and `httpx` imported."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

_PROBE = Path(__file__).resolve().parent / "_boundary_probe.py"
_ALLOWED_THIRD_PARTY = frozenset({"agents_collective", "httpx"})


def _probe_env(tmp_path: Path) -> dict[str, str]:
    """The current environment minus every COLLECTIVE_* variable, plus a dev SQLite database
    in tmp_path."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("COLLECTIVE_")}
    env["COLLECTIVE_ENV"] = "dev"
    env["COLLECTIVE_A2A_ENABLED"] = "true"
    env["COLLECTIVE_DATABASE_URL"] = f"sqlite+aiosqlite:///{tmp_path / 'probe.db'}"
    env.update(
        {
            "COLLECTIVE_SUPABASE_URL": "https://aaaaaaaaaaaaaaaaaaaa.supabase.co",
            "COLLECTIVE_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_synthetic",
            "COLLECTIVE_TOKEN_PEPPER": "synthetic-boundary-pepper-" * 2,
            "COLLECTIVE_SECRET_ENC_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        }
    )
    return env


def _run_probe(script: Path, tmp_path: Path) -> list[str]:
    """Run `script` like the real probe (`-I`, cwd and env in `tmp_path`); return its modules."""
    # The argv is fixed (this interpreter, isolated mode, the probe file), not untrusted input.
    result = subprocess.run(  # noqa: S603  (fixed argv: this interpreter, -I, the probe file)
        [sys.executable, "-I", str(script)],
        cwd=tmp_path,
        env=_probe_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    last_line = result.stdout.strip().splitlines()[-1]
    loaded = json.loads(last_line)
    assert isinstance(loaded, list)
    return [str(module) for module in loaded]


def test_probe_loads_no_agentboard_module(tmp_path: Path) -> None:
    assert _run_probe(_PROBE, tmp_path) == []


def test_probe_reports_a_deliberate_leak(tmp_path: Path) -> None:
    """Negative control: a probe that does import `agentboard` must report it."""
    lines = _PROBE.read_text(encoding="utf-8").splitlines(keepends=True)
    # The leak must precede the statement that lists loaded modules (`loaded = sorted(...)`, the
    # line before the final `print(`); an import placed after it would not be reported.
    snapshot = max(i for i, line in enumerate(lines) if line.lstrip().startswith("loaded = "))
    indent = lines[snapshot][: len(lines[snapshot]) - len(lines[snapshot].lstrip())]
    lines.insert(snapshot, f"{indent}import agentboard.logging  # deliberate leak\n")
    leaky = tmp_path / "leaky_probe.py"
    leaky.write_text("".join(lines), encoding="utf-8")
    assert "agentboard.logging" in _run_probe(leaky, tmp_path)


def test_probe_is_self_contained() -> None:
    tree = ast.parse(_PROBE.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])
    assert "tests_collective" not in imported
    assert imported <= set(sys.stdlib_module_names) | _ALLOWED_THIRD_PARTY, imported
