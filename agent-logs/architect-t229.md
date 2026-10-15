# architect-t229 (Opus 5.5, 2026-10-15)

Task: T-229 plan (remove all Gemini 3.5 Flash Lite code: harness, live test, deps, run
instructions) and re-plan T-228 (adversarial MCP tester) without Gemini. Planning only: no code
deleted or edited, no commits.

User directives (verbatim, relayed by the orchestrator):
* "all code, harneess, live test etc that used gemini 3.5 flash lite are not needed and should be
  deleted. No gemini 3.5 flash lite related code should exist"
* "no need to redesign from scratch. smoke test was run yesterday via claude with 10 agents using
  agentboard and 10 independent agents. use that"
Orchestrator notes applied: installer `~/.gemini/config/skills` target is category (c), not Flash
Lite; partial chaos files go in the FIRST WP (`tests/test_chaos_offline.py` hangs the suite).

## Deliverables

* `docs/PLAN_T229_remove_gemini.md` (new): dependency map, category (a) / (b) / (c) lists, WP-1..WP-5
  with disjoint files and order, verification commands, final grep with an explicit allowlist, eng
  review and GSTACK REVIEW REPORT.
* `docs/PLAN_T227_T228_skill_and_chaos.md` (updated in place): old WP-C / WP-E marked superseded;
  new WP-C2 (chaos mode on the Claude Code pilot), WP-D2 (runbook section), WP-E2 (trial); sections
  0, 1, 5 (rewritten), 6, 7, 8, 9, 10, 11 and the review report updated. T-227 parts unchanged
  except a stale test reference in 3.2.
* `agent-logs/tasks.md`: T-229 row added; T-228 status cell updated.

## graphify

* `graphify query "harness llm GeminiLLM config MODEL_ID imports" --budget 3000`: low value. The
  import context is heuristic and pulled ~500 nodes across `src/` and tests (truncated to 95), and
  the graph (2026-10-07) predates the T-226 pilot files. Fell back to a direct import scan
  (`grep -rnE '^\s*(from|import) (examples|\.)'` over `examples/` and `tests/`), which gave the
  exact importer list used in section 1 of the plan. Graph is stale for T-226..T-228 files; this
  task changed docs only ("graph stale" noted; refresh after T-229 executes).

## gstack

* `/plan-eng-review` run on both plans (Skill tool). Sub-agent, no human: recommended options
  auto-decided and recorded in the plan's review section (complexity gate -> original arrangement;
  outside voice skipped; the preamble's one-time consent prompt left unanswered). Review logged
  (`gstack-review-log`, status issues_open, 6 issues all mapped to WPs, 0 critical gaps, 2
  unresolved = the two user questions). Decision logged with `gstack-decision-log`.

## Evidence gathered (this session)

* Baseline: `uv run --project examples/live_test pytest -q examples/live_test/tests` -> 556 passed.
  Root subset (`tests/test_chaos_offline.py tests/test_livetest_harness_app.py
  tests/test_livetest_profile.py tests/test_livetest_seed.py`) -> 103 passed, 1 failed (the partial
  chaos offline test), 4 skipped, 15.5 min on a busy machine.
* Root `uv.lock`: 0 `genai` hits. Live-test project lock carries google-genai and its deps.
* Pilot coupling: `run_pilot.sh:151` runs the seed via `uv run --project examples/live_test`; the
  pilot and the waiter import nothing from the harness.
* Only kept file importing the harness: `examples/live_test/tests/test_livetest_store.py:22`
  (`parse_store_page`).
* `claude --help`: `--max-budget-usd` present (line 101); `--max-turns` hidden but used by the
  validated pilot runs.
* Seed never calls the store (`seed.py:1018`, one client on the AgentBoard base URL).

## Decisions (architect)

1. Keep the live-test uv project; drop google-genai and re-lock (the pilot needs the project).
2. Delete `profile.py`, `livetest.env`, `tests/test_livetest_profile.py`, the three Gemini-run
   schedules and `TIMING.md`: Gemini-free text but they exist only for the Gemini run; `seed.py`
   inlines the two constants it used. Reversible with `git checkout`; flagged to the orchestrator.
3. Copy the 15-line `parse_store_page` into the store test rather than move it into `store/`.
4. Delete all partial chaos files (unreviewed, built on the harness, one hangs the suite); nothing
   kept. The attack classes survive in the T-228 plan 5.3.
5. T-228 = chaos mode on the pilot: new `run_chaos.sh` + `skills/chaos/SKILL.md`; `lib.sh` gains
   `mcp_config`, `remove_secret_files` (moved), `check_caps`, `chaos_session`, `call_watchdog`;
   `run_pilot.sh` two pure moves; `report.py` gains the chaos judge (only for `ab_mode == chaos`).
   Spend cap = Claude Code `--max-budget-usd`; call cap = watchdog. Offline mode = root
   `tests/test_chaos_offline.py` feeding Claude-Code-shaped stream-json from the in-process app
   into the real judge, under `asyncio.timeout(60)`.
6. Records (category b): recommend keep all. Category (c): untouched; user decides.

## Open for the user (via the orchestrator)

* Keep or delete the category (b) records (recommendation: keep).
* Keep or remove the installer's Gemini CLI skills target (category c).
* Optional confirmation: deleting the 180 s timing profile (`profile.py`, `livetest.env`) is in
  scope (architect decision 2).

## Amendment after the user's answers (2026-10-15, same session)

User answers (relayed, binding): records "Delete all records"; installer Gemini CLI target "Remove
it"; timing profile "Delete it". Plan amended (no deletions by me):
* Section 3 now lists every record with DELETE (17 record files + 8 run files, all tracked) or STRIP
  (PLAN_T219, t219-review, DESIGN_ADDENDUM:3191, INDEX row wording, architect-t227, graphify-runner,
  investigator-2, link fixes in architect/security-reviewer-owasp/fixer-lt-store; tasks.md and
  orchestrator.md as WP-6b, last). STRIP rules written for Haiku executors.
* WP-6a (records, now), WP-6b (live logs, last), WP-7 (installer: default `~/.claude/skills` only;
  `--project` keeps `.claude` + `.agents`; `--dir`). I amended the T-227 plan sections 4, 8, 10
  myself (plan text).
* WP-2 also drops `seed.py`'s `DESIGN.md` citations; WP-6a also edits two code comments
  (`store/pages.py:1`, `test_livetest_store.py:920`) now that WP-1 has finished.
* Final grep allowlist narrowed to T-229's own records (plan, `agent-logs/*t229*.md`, T-229
  reviews, the `| T-229 |` row) plus links to the plan by file name. Dry run found that BSD grep
  prints `-r .` paths without `./`; the filter prefix is now `^(\./)?`.
* Orchestrator note folded in: WP-4 done (its SMOKE/README-section dangling refs: only
  `t219-review.md` survives, as a STRIP item); WP-5 done; duplicate WP-1 finished.
* gstack: second `/plan-eng-review` (delta) run and logged (6 issues, 0 critical gaps, 0
  unresolved). graphify not re-queried (docs-only delta; file lists came from grep/git ls-files).
