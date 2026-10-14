# Claude Code pilot (orchestrator session, 2026-10-14)

Scope: a harness-free comparison of AgentBoard agents vs independent agents using stock Claude
Code (`claude -p`, Haiku 5.5, subscription auth), the gstack headless browser and the AgentBoard
MCP server. Runbook: `examples/live_test/claude_code/README.md`.

## Changes

- `examples/live_test/store/realistic.py` (new) + `pages.py`/`cli.py`: `--page-profile realistic`,
  a retailer-style product page (~22 KiB HTML, ~12 KiB visible text, 15 plain-text decoy prices).
  The offer block is unchanged and stays the only element with `data-price-minor`/`data-in-stock`,
  so `parse_store_page` reads it as before. Tests: 5 new in `tests/test_livetest_store.py`
  (95 pass). ruff + mypy clean for the store package.
- `examples/live_test/claude_code/` (new): `pilot30.env` (30 s interval/lease profile, validated
  by `Settings`), `skills/{ab,solo}/SKILL.md`, `run_pilot.sh`, `report.py`, `README.md`.
- `examples/live_test/schedules/schedule-pilot-10min.json` (new): decoy at 4:00, drop at 8:00.

## Notes

- Pre-existing mypy errors (6) in `tests/support.py`, `test_livetest_cohorts.py`,
  `test_livetest_run.py` are untouched.
- graphify: queries run for page rendering and MCP/rotation orientation (useful for locating
  `pages.py`, `PageBuilder`, `status_service.publish`); fell back to Read/grep for config bounds.
  **The graph is stale** after these changes (new modules, store profile); a graphify-runner
  agent should refresh it.

## T-226 (orchestrator, Opus 5.5)

- Plan `docs/PLAN_T226_member_cost.md`; gstack `/autoplan` started, `/office-hours` run to the premise stage (user stopped it; findings in plan 0.5). Implementation by Haiku 5.5 coders (WP-A/B/C/D), reviews by Sonnet 5.5 with gstack `/review` (+ `/cso` for A and D), two fix rounds each where needed.
- Integration: an environment-dependent test (SIGINT ignored in background jobs) found and fixed in the test.
- graphify used for orientation (wait/publish/consensus nodes); `.graphify_python` fallback is broken, the `graphify` CLI on PATH works. **Graph stale**: examples/waiter/, examples/live_test/claude_code/, status_service.py, mcp_server/server.py, web/llms_txt.py (graphify-runner should refresh).
