# executor-t229-wp-1 (T-229 WP-1: delete the harness, analyze, partial chaos and their tests; fix the store test)

## Orientation and gstack
- Read CLAUDE.md, docs/CODING_STANDARDS.md, docs/PLAN_T229_remove_gemini.md (section 0-7).
- gstack: invoked `/careful` (Skill tool) before the deletions. Its guardrails were active for the session.
- graphify: `graphify query "parse_store_page harness llm live_test store test" --budget 1500` ran.
  It confirmed the importer set (harness, store test, analyze, chaos) but was truncated (44 of 544 nodes).
  The rest of the orientation came from direct `ls`, `git ls-files` and `grep` on the target files.
  The graph is stale for every file WP-1 touched; no `graphify update` or write into `graphify-out/` was run.

## Pre-delete checks
- All named targets existed and matched the plan. The chaos files were untracked, the harness and the
  test files were tracked, and `tests/test_chaos_offline.py` was untracked.
- Copied `parse_store_page` and its three regexes from `harness/llm.py` (HEAD) before deleting the harness.

## Step 0 (partial chaos, untracked, `rm -rf`)
- Removed `examples/live_test/chaos/` (6 files: `__init__`, `__main__`, `driver`, `fuzz`, `report`, `server`),
  `examples/live_test/tests/test_chaos.py`, `tests/test_chaos_offline.py`.

## Deletions (`git rm`, staged): 31 tracked files
- `examples/live_test/harness/**` (16 files), `analyze.py`, `TIMING.md`.
- `examples/live_test/tests/`: `support.py`, `test_livetest_analyze.py`, `test_livetest_harness.py`,
  `_beliefs.py`, `_cli.py`, `_gate.py`, `_llm.py`, `_pacing.py`, `_recheck.py` (9 files).
- `tests/test_livetest_harness_app.py` (1 file).
- `examples/live_test/schedules/schedule-10min.json`, `schedule-15min.json`, `schedule-smoke.json` (3 files).
- Total removed: 31 tracked + 8 untracked = 39 files. `__pycache__` under the removed dirs went with them.

## Edits to tracked files
- `examples/live_test/tests/test_livetest_store.py`: the reader copy `_parse_store_page` (verbatim from
  the harness), the `profile` and `harness.llm` imports removed, the three Gemini-schedule tests removed,
  the `goal_met` helper removed (only the removed tests used it), and the contract test rewritten
  (see deviation). Two comment lines reworded in this session so the store test no longer contains the
  word the directive bans.
- `store/cli.py` (`--schedule` help), `store/schedule.py`, `store/pages.py`, `store/realistic.py`
  (docstrings): already pointed at the kept pilot schedules and the test reader.

## Concurrent-edit finding (important for the orchestrator)
- When I came to edit, `examples/live_test/tests/test_livetest_store.py` had already been changed on disk
  at 09:44 (after my 09:14 read), and the `store/` docstring edits were already in place. Another session
  in this worktree (a `uv run mypy` was running from pid 11229, and `agent-logs/executor-t229-wp-5.md` was
  written at 09:44) made those WP-1 edits. I did not overwrite them. I verified their content against the
  plan, and the diff matches it.
- Please confirm that no second WP-1 executor is active before the commit.

## Deviation from the plan
- Plan step 2 said to rewrite `test_shipped_schedules_follow_the_lt2_contract` with "the same per-file
  assertions". Those assertions are exact tables for the 15-min and smoke schedules, which are deleted.
  The pilot schedules have different contents (`schedule-pilot-10min.json` has 3 entries, the 7-min-goal
  file has 3). The rewritten test (`test_shipped_schedules_are_the_two_pilot_schedules`) asserts that the
  glob returns exactly the two pilot names, that each loads through `load_schedule`, that each is non-empty,
  and that each `at_seconds` is >= 0. The reason: no exact table exists for the pilot files to pin.
- `goal_met` removed (dead after the deletions). Not named in the plan.

## Verification (run in the worktree root)
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check .`: 214 files already formatted.
- `uv run mypy src tests examples`: 9 errors in 6 files. None is in a WP-1 file or refers to the harness:
  `examples/live_test/tests/test_claude_code_report.py` (2, pilot test, untouched by WP-1),
  `tests/test_goal_met_exit.py:874`, `tests/test_mcp_tools.py:1189`, `tests/test_wait_for_change.py`
  (3 x `Pool.checkedout`), `tests/test_money.py:436`, and `tests/test_mcp_agent_view.py:20`
  (missing `jsonschema` stubs, an environment issue). These files are outside WP-1. Whether they were
  already failing at HEAD was not checked (stash is forbidden in this session).
- `uv run --project examples/live_test pytest -q examples/live_test/tests`: 126 passed, 1 warning
  (the old baseline of 556 included the deleted harness tests).
- `uv run pytest -q` (root, no --ignore needed): 3525 passed, 17 skipped, 4 warnings, 240 s.
- `bash -n examples/live_test/claude_code/run_pilot.sh` and `lib.sh`: OK.
- Import smoke `import examples.live_test.seed, examples.live_test.store.app, examples.waiter.waiter`: OK.
- `uv run --project examples/live_test python -m examples.live_test.store --help`: exit 0.
- Grep of `examples/live_test`, `tests/test_livetest*.py` for `gemini|flash-lite|google.genai|genai`:
  the only hits are in `examples/live_test/uv.lock` (`google-genai`), which is WP-3's file.

## Not touched (per WP-1 scope)
- `examples/live_test/profile.py`, `livetest.env`, `tests/test_livetest_profile.py` (WP-2).
- `examples/live_test/seed.py` (WP-2), `pyproject.toml` and `uv.lock` (WP-3), `README.md` and
  `docs/live-test/SMOKE.md` (WP-4), `docs/INDEX.md` (WP-5).
- Category (b) records and category (c) installer files: untouched.
- No commit, branch, push, or stash. `graphify-out/`: not written. Graph stale.
