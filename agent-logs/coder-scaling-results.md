# coder-scaling-results (Sonnet 5.5), 2026-10-16

Task: metrics, charts and write-up for the scaling smoke test (docs/live-test/runs/20261016-scaling/).

- Skills: `dataviz` (palette validated in light and dark; 2 px lines, rounded bars, ratio annotation, direct labels); gstack `/document-generate`, adapted to one explanation-style results doc.
- Graphify: no queries (data and report work on known files).
- Built: `examples/live_test/claude_code/compare.py` (stdlib, hand-written SVG; no plotting library in the repo environments), `examples/live_test/tests/test_compare.py` (boundary classification incl. the 5 s edge; ratios and savings), `metrics.csv`, `metrics.md`, six SVG charts in `charts/`.
- Checks: test_compare.py + test_claude_code_report.py 29 passed; ruff, ruff format, mypy strict clean on both new files.
- `analysis.md`: the harness refused this agent's write of a report file; the orchestrator (Opus 5.5) wrote it from this agent's findings.
- Graph stale: new source and docs files.
