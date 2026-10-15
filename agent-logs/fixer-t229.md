# fixer-t229 (Haiku 5.5)

Date: 2026-10-15. Scope: fixes from docs/reviews/T229-review.md (APPROVE WITH FIXES).

gstack: no skill fits these small wording and test-name fixes; applied directly.
graphify: not queried (edits target known files and lines). graph stale: no graphify-out writes.

## Items

1. BLOCKING, fixed: agent-logs/orchestrator.md T-209 entry ("the Sonnet 5.5 harness stayed") replaced with "the whole harness was removed in T-229."
2. Fixed: agent-logs/tasks.md T-177 "Google's assistant" -> "(name removed in T-229)"; T-209 "(the model, its SDK and the key path were removed in T-229)" -> "(name removed in T-229)". The `| T-229 |` row is untouched.
3a. Fixed: examples/live_test/tests/test_livetest_store.py, test_shipped_schedules_are_the_two_pilot_schedules now pins schedule-pilot-10min.json exactly: (240, aurora-kettle, 5999, 0), (300, aurora-kettle, 8999, 12), (480, aurora-kettle, 6499, None).
3b. Fixed: test_the_harness_reader_parses_a_compact_page renamed to test_the_store_page_reader_parses_a_compact_page.
4. Fixed: docs/PLAN_T227_T228_skill_and_chaos.md lines 252-253 "per-user directories" -> "per-user directory".

Not touched: examples/live_test/claude_code/**, tests/test_chaos_offline.py, examples/live_test/tests/test_claude_code_chaos.py (T-228 in progress).

## Verification

- `uv run --project examples/live_test pytest -q examples/live_test/tests/test_livetest_store.py`: 94 passed, 1 warning (pre-existing starlette/httpx deprecation).
- `ruff check` on test_livetest_store.py: passed. `ruff format --check`: already formatted.
- Plan section 6 item 8 grep (exact pipeline from docs/PLAN_T229_remove_gemini.md): no output.
