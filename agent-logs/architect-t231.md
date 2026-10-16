# architect-t231 (Opus 5.5, 2026-10-17)

Task: plan the fix for the two live-test failures that came from `main` (user directive: "Fix the 2
live-test failures that came from main (planner, plan review, coder per CLAUDE.md), then run the
graphify-runner refresh."). Scope here: the plan only. No code, test or config edits.

Output: `docs/PLAN_T231_live_test_fixes.md`; one row in `docs/INDEX.md` after the T-230 row.

## gstack skills used
* `/investigate`: phases 1-3 (symptoms, code path, recent changes, reproduction, hypothesis probe).
  Phase 4-5 (implementation) are the coder's. Scope lock skipped: planning only, no edits to code.
* `/plan-eng-review`: scope challenge, reality rows, sections 1-4, implementation tasks and
  GSTACK REVIEW REPORT written into the plan. Preamble said `SESSION_KIND: interactive`, but this is
  a sub-agent with no AskUserQuestion tool and no human, so every decision took the recommended
  option (section 0 of the plan). The one-time proactive-suggestions prompt was not answered
  (deferred to the next interactive run). Outside voice (codex) not run: not installed.

## graphify
* `graphify query "test_claude_code_contract publish tool names profile" --budget 2000`: found the
  test file, `report.py` and the contract test's helpers (`generate`, `run_turn`,
  `regenerate_turn_program`), but not `lib.sh`'s `TURN_EXTRA_DENY` or `CORE_TOOL_NAMES`
  (truncated at 58 of 461 nodes, and the graph predates the merge). Partly helpful; fell back to
  Grep/Read for the deny list, the cross-project test pattern (`tests/test_chaos_offline.py:344`)
  and the pricing code. `graphify-out/cache/last_query_stamp` restored with git right after.

## Findings
1. Chaos summary test: introduced by main's merge 87c98fa (conflict in `report.py`), which joined
   chaos mode (0b001e4, spend = sum of `total_cost_usd`) with 7a92b4b (token pricing via
   `price_agent`). The merge switched `chaos_report` to `price_agent` but kept the fixture that
   supplies only `total_cost_usd`, so spend = 0. Token pricing is intended (Haiku 5.5 misprice);
   fix the fixture. Probe confirmed `modelUsage.outputTokens = 840000` prices to US$ 0.420.
2. Contract test: 7a92b4b added a lazy `from agentboard.mcp_server.server import CORE_TOOL_NAMES`
   to a live-test test, against `examples/live_test/pyproject.toml:4`. The import is only a drift
   check; move it to a root test that reads `TURN_EXTRA_DENY` from `lib.sh` (existing pattern), and
   add a static AST guard for the rule in the live-test suite.
3. Not fixed, noted: root CI never runs the live-test suite (why both reached main; follow-up F1);
   the `killpg` EPERM watchdog flake (F2); the chaos runner's `--max-budget-usd` uses Claude
   Code's mispriced figure, so the live cap stops early relative to the report's cap (F3).

Commands run (read-only): the two failing node ids and the full live-test suite (2 failed, 217
passed), root `pytest --collect-only -q` (3,536), `git fetch origin main` + log (no newer fix),
a scratch probe of `chaos_report` (scratchpad, `python -I`).

Graph stale: graphify-out not refreshed (graphify-runner only; this task added docs).

## Revision 2 (2026-10-17), after plan review CHANGES REQUIRED
Applied the three required changes from "Plan review (plan-reviewer-t231)": item 7 now skips on
`path.relative_to(project).parts` (the absolute path contains `.claude`, which skipped every file),
uses a named `MIN_SCANNED_FILES = 10` constant (ruff PLR2004 in both configs), and section 3 step 7
lists `agent-logs/plan-reviewer-t231.md`. Also folded in advisory A2 (no literal import strings in
the new test files' docstrings); A1 not taken (low value). Lesson: when planning a path filter,
state relative vs absolute; worktrees live under `.claude/`. Graph stale (docs only).
