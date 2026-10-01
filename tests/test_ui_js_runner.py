"""Runs the console's `node --test` suite (UI_SPEC 7.3). Skips when node is missing."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_node_suite_passes() -> None:
    node = shutil.which("node")
    assert node is not None
    files = sorted(
        str(p.relative_to(ROOT)) for p in (ROOT / "tests" / "test_ui_js").glob("*.test.mjs")
    )
    assert files, "no JS test files found"
    result = subprocess.run(  # noqa: S603 - fixed argv, test-only
        [node, "--test", *files],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]
