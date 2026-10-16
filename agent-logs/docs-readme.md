# Docs writer log: README rewrite (2026-10-16)

Agent: Sonnet 5.5 docs writer. Skill: gstack `document-release` (loaded; used loosely as a README rewrite,
the coverage-map and audit-scope sections were not run). graphify: not queried (doc and command checks only).
No commits, no push, no paid runs.

Verified (temp DB, port 8765, server stopped by PID): `agentboard.main` start and `/healthz`, REST signup with
`create_api_key`, create queue, MCP `tools/list` (6 default, 18 with `?tools=all`), `skill_installer`
list/install/list, `agentboard.admin list-users` and `--help`, `examples.waiter --help`.
Repriced with `report.py` (stdout only): runs 20261014T011656Z, T050552Z, T051627Z, T101935Z, 20261015T053902Z-chaos.

Not verified: `claude mcp add` (changes the user's Claude Code settings), a full waiter run with a turn program,
`uv run --project examples/live_test pytest ...`, the full pytest/ruff/mypy suite.

Graph stale: README and this log changed; graphify-out was not touched.
- 2026-10-16: README Smoke tests section cut to the 2026-10-16 scaling test only (user: keep the latest results); earlier-run and chaos result tables removed, one sentence points to docs/live-test/runs/. Repriced figures for the earlier runs stay in the previous report only.
