# Architect: changes vs origin/main, updated architecture diagram

Agent: architect (Opus 5.5), 2026-10-15. Worktree `agentmesh-agentboard-integration-ab6f30`. No
commits, branches or pushes. No source, test or existing doc edited. Files added:
`docs/CHANGES_vs_main.md`, `docs/diagrams/agentboard-architecture.{mmd,svg,png,excalidraw}`,
`docs/diagrams/agentboard-test-tooling.{mmd,svg,png,excalidraw}`, this log.

## Baseline
- `git fetch origin main` (read-only). `origin/main` = HEAD = merge-base = `e27b746`. main has not
  moved; every difference is in the uncommitted working tree.

## gstack
- `/diagram` run (Skill tool). Preamble healthy (`SKILL_START_PROTO: 1`). Its one-time
  `proactive-prompt` instruction block asks the user a question; as a sub-agent I cannot ask, so I
  did not answer it or touch its marker file (it will fire again in an interactive session).
- Rendered with the offline bundle (`ENGINE=browse`), all `OK`. Every render printed
  `PAGE_ERRORS=["Error processing Mermaid diagram: Error: SubGraph element not found"]`. I tested
  minimal sources: the bundled converter fails on any subgraph at all. So both `.excalidraw` files
  are single-image scenes (movable/annotatable, not box-by-box editable). I kept the subgraphs
  because the PNG/SVG grouping is what makes the picture readable. Logged as a gstack learning
  (`excalidraw-no-subgraphs`).
- Split into two diagrams after three layout attempts: one system diagram with the test tooling
  in it routed test-tooling edges through the REST box and was misleading.
- Telemetry: off (`TELEMETRY: off`); `gstack-skill-end` run at the end.

## graphify (read-only; graph built 2026-10-15)
- `graphify query "skill_md routes llms_txt mcp server instructions" --budget 3000`: noisy (422
  nodes, mostly test nodes); did not help.
- `graphify explain "skill_md.py"`: helped; confirmed the module's only importers are
  `web/routes.py` and `tests/test_skill_md.py`.
- `graphify explain "app.py"`: matched an agent-log concept node, not the module; not useful.
- `graphify query "operator cli admin command" --budget 1500`: returned live-test store nodes;
  found the operator CLI by listing `src/agentboard/` instead (`admin.py`).
- Fell back to `git diff`, Read and grep for the change inventory (the question is about a diff,
  which the graph does not model). Graph is now stale for the files I added (docs only).

## Checks I ran (cheap, no model, no spend)
- `uv run mypy src tests examples`: "Success: no issues found in 214 source files".
- `uv run pytest -q tests/test_skill_md.py tests/test_skill_installer.py tests/test_chaos_offline.py tests/test_llms_txt.py tests/test_platform.py`: 160 passed.
- `uv run --project examples/live_test pytest -q examples/live_test/tests`: 186 passed, 1 warning.
- `uv run pytest --cov=agentboard --cov-fail-under=85 -q` (CI-equivalent): pass: 3,504 passed, 17 skipped, coverage 96.66% (gate 85%), exit 0, 378 s
- Character counts (main via `git show`, now via import): skill 3,714 / 3,852; llms.txt 13,145 ->
  13,147 and 13,495 -> 13,497; MCP instructions 741 -> 784; publish_status description 277 -> 232.
- `gh run list/view` on main: run 38586920244 (e27b746) failed at "Type check", 9 errors in 6 files.
- Read `tests/test_skill_md.py:137` (final-gate open item): fake value `abk_nope...`. Safe.

## Findings for the orchestrator
- Skill token saving per session: not measured anywhere (pilot does not install the generic skill).
- Chaos trial: n=1, 0 findings, SSRF guard not reached (no `WEBHOOK_SECRET_ENC_KEY`); the chaos
  runbook does not yet tell the operator to set it.
- `agent-logs/orchestrator.md:1531` repeats "removed in T-229" twice after the T-229 fix (cosmetic).
- Graph stale for `docs/CHANGES_vs_main.md` and `docs/diagrams/*` (only a graphify-runner refreshes).
