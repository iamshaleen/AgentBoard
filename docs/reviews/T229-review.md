# T-229 review (reviewer: Sonnet 5.5, gstack /review, 2026-10-15)

Scope: the uncommitted T-229 change (removal of the old model-driven live-test harness and its
records; installer Gemini CLI target). T-227 files (already reviewed) and the in-progress T-228 WP-C2
files are excluded; failures there are attributed to T-228.

## Verdict: APPROVE WITH FIXES

One blocking fix (a falsified history line, one-line edit). Everything else is optional. Code,
dependencies, tests, locks, lint and the final grep are all clean for T-229.

## Findings (ranked)

1. [BLOCKING, small] `agent-logs/orchestrator.md:1531` (confidence 10/10). The stripped T-209 entry
   ends "...the model switch (design, harness, analyze and docs) was removed in T-229; the Sonnet 5.5
   harness stayed." That is false: T-229 removed the whole harness (all 16 files), including the
   Sonnet 5.5 one; only the store, seed and pilot stayed. Fix: replace "; the Sonnet 5.5 harness
   stayed." with "; the whole harness was removed in T-229." Owner: WP-6b (orchestrator.md).
2. [Optional] `agent-logs/tasks.md` T-209 and T-177. T-209 "switched from Sonnet 5.5 to another model
   (the model, its SDK and the key path were removed in T-229)" is accurate and neutral enough, and
   the DONE cell now says "records deleted in T-229" (consistent with "Delete all records"; the gate
   outcome detail is gone by design). T-177 "Gemini" -> "Google's assistant" is an accurate
   paraphrase but silently changes a research subject (T-177 is about the Gemini assistant
   platform, not the Flash Lite model). Prefer "(name removed in T-229)" for both so the edit is
   visible. Not a distortion; taste. Owner: WP-6b.
3. [Optional] `examples/live_test/tests/test_livetest_store.py:822` `test_shipped_schedules_are_the_two_pilot_schedules`
   is weaker than the plan text ("same per-file assertions"): it checks the file set, that each loads
   and is non-empty, and `at_seconds >= 0`. `schedule-pilot-7min-goal.json` is pinned elsewhere
   (`test_claude_code_contract.py:451`), `schedule-pilot-10min.json` (3 entries, the pilot default,
   `run_pilot.sh:36`) has no content pin. Fix: add an exact `(at_seconds, slug, price_minor,
   stock_count)` table for `schedule-pilot-10min.json`. Also `test_the_harness_reader_parses_a_compact_page`
   (L~960) still names the removed harness; rename to `test_the_page_reader_parses_a_compact_page`.
   Owner: WP-1 file. The executor disclosed this deviation in its log (accepted, tests pass).
4. [Nit] `docs/PLAN_T227_T228_skill_and_chaos.md:252-253` still shows the CLI help as "the per-user
   directories" (plural); the code help (`installer.py:101`) is already singular. Doc-only.
5. [Info, not a defect] `graphify-out/` (graph.json, GRAPH_REPORT.md, cache) still contains Gemini and
   harness nodes. It is excluded from the plan grep and must be refreshed by the graphify-runner
   (plan section 6, last paragraph). Until then `graphify query` returns deleted files
   (verified: it returned `harness/probe.py`, `harness/tools.py`).
6. [Info] mypy shows 11 errors; 9 are the HEAD baseline, 2 are T-228 (see check 7).

## Checklist results

1. Completeness. The plan's section 6 item 8 grep, run exactly as written: no output (exit 1).
   Allowlist judged: `docs/PLAN_T229_remove_gemini.md`, `agent-logs/*t229*.md`, `docs/reviews/*T-?229*`,
   the `| T-229 |` row of tasks.md, links by plan file name. Nothing allowlisted that should not be.
   Broad `grep -rniE 'gemini|genai|flash.?lite'` (excluding .git, graphify-out, .venv, caches): hits
   only in the 9 T-229 logs, the plan, `tasks.md:120` (T-229 row), `docs/INDEX.md:27`,
   `docs/PLAN_T227_T228_skill_and_chaos.md:6`, `examples/live_test/README.md:6` (the last three only
   contain the plan file name). No code, config, dependency, env var or run instruction remains.
   Dangling-link grep of WP-6a step 5: only T-229's own plan/logs. Kept code has no
   `profile`/`harness`/`livetest.env`/`DESIGN <n>` citations.
2. Nothing needed was deleted. Deleted set (47 tracked files) equals the plan's list exactly
   (16 harness, analyze, TIMING, livetest.env, profile, 3 schedules, 8+1 harness/analyze test files,
   2 root tests, SMOKE, DESIGN, wire sample, 4 run folders (8 files), 3 reviews, 12 agent logs).
   Kept and intact: `claude_code/{run_pilot.sh,lib.sh,report.py,pilot30.env,README.md,skills}`,
   `examples/waiter/` (unchanged), store, seed, `schedule-pilot-*.json`, `docs/live-test/runs/20261014*`.
   `bash -n run_pilot.sh lib.sh` OK. Import smoke
   `import examples.live_test.seed, ...store.app, examples.waiter.waiter` OK.
   `uv run --project examples/live_test python -m examples.live_test.seed --help` exit 0, shows
   default port 8794 and `1..12`; `... store --help` exit 0.
3. Test accounting (collected counts at HEAD via `git archive` vs now):
   * Root: HEAD 3491 collected; now 3521 = 3504 passed + 17 skipped. T-229 deltas: -6
     (`tests/test_livetest_harness_app.py`) and -24 (`tests/test_livetest_profile.py`: 22 functions,
     one `parametrize` of 3 adds 2). The old untracked `tests/test_chaos_offline.py` was never at HEAD.
     Non-T-229 deltas: +1 `test_platform` and +47 `test_skill_installer` and +9 `test_skill_md`
     (T-227), +3 new `test_chaos_offline` (T-228). 3491-30+60 = 3521. OK.
   * WP-1 3525 -> WP-3 3501 = exactly the 24 profile tests deleted by WP-2. Nothing silently lost.
   * Live-test project: HEAD 459 collected; deleted harness/analyze files remove 330
     (analyze 68, harness 57, beliefs 31, cli 69, gate 18, llm 25, pacing 15, recheck 47);
     `test_livetest_store.py` 97 -> 94 (the three Gemini-schedule tests, planned); pilot contract 11 and
     report 21 unchanged; 459-330-3 = 126, +35 new T-228 `test_claude_code_chaos.py` = 161.
   * `uv run pytest -q` (root, timeout 900): 3504 passed, 17 skipped, exit 0 (234 s).
   * `uv run --project examples/live_test pytest -q examples/live_test/tests`: 161 passed, 1 warning
     (pre-existing starlette/httpx deprecation), exit 0.
4. Duplicate WP-1. `test_livetest_store.py` has exactly one `_parse_store_page` definition and three
   call sites, one `import re`, no leftover `profile`/`harness` import; the three Gemini-schedule tests
   and the now-dead `goal_met` helper are removed once; `store/{cli,schedule,pages,realistic}.py`
   hold exactly one docstring/help edit each pointing at the pilot schedules / the test reader.
   Nothing double- or half-applied. Planned deviation (finding 3) is disclosed in the WP-1 log.
5. Records. DELETE/STRIP rows applied per section 3. Reviewed the word-level diff of orchestrator.md,
   t219-review, PLAN_T219, DESIGN_ADDENDUM, architect/code-reviewer/security/graphify/investigator logs:
   STRIP rules followed ("Claude Code / Gemini CLI / Agents SDK" -> "Claude Code / Agents SDK";
   deleted paths -> "(removed in T-229)"; `GEMINI_API_KEY` -> "The model API key"); T-219 and T-226
   verdicts untouched. One falsification (finding 1); T-177/T-209 wording acceptable (finding 2);
   "Antigravity/Gemini agent" -> "Antigravity agent" is fine. No dangling links.
6. Locks. `uv lock --check`: "Resolved 59 packages" (root, unchanged, no genai). `uv lock --project
   examples/live_test --check`: "Resolved 43 packages". Live-test lock diff removes exactly
   google-genai, google-auth, requests, tenacity, websockets, pyasn1, pyasn1-modules, urllib3,
   charset-normalizer, distro, sniffio; `grep -c genai examples/live_test/uv.lock` = 0. No orphan left
   (the resolver would not accept a lock with unreferenced packages). `exclude-newer-package` and the
   root mypy `google.*` override are gone; pyproject comments rewritten as planned.
7. mypy `uv run mypy src tests examples`: 11 errors in 8 files. 9 are the HEAD baseline (same files
   and lines WP-1/WP-3 reported: test_claude_code_report.py:170,701; test_goal_met_exit.py:874;
   test_mcp_agent_view.py:20; test_mcp_tools.py:1189; test_money.py:436; test_wait_for_change.py:751,783,813).
   The other 2 are T-228 in-progress files: `examples/live_test/claude_code/report.py:861` and
   `tests/test_chaos_offline.py:309`. T-229 introduces 0.
8. ruff: `ruff check .` All checks passed; `ruff format --check .` 214 files already formatted.

WP-7 (installer): default target is `[home/.claude/skills]` only (`installer.py:157`), `--project` keeps
`.claude` + `.agents`; README table, root README "Member skill" and tests updated; tests assert
`sorted(p.name for p in home.iterdir()) == [".claude"]`; `tests/test_skill_installer.py` 47 passed.
