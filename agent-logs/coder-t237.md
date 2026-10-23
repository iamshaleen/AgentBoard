# Coder log T-237: shorten the verification recheck wait

- Agent: coder, **Haiku 5.5** (`claude-haiku-5-5`), worktree `agentboard-capability-assessment-a3119d`.
- Plan: `docs/PLAN_T237_recheck_wait.md` (Revision 2, reviewer re-review APPROVED). T-236 stays uncommitted; T-237 built on top.
- Graph: **graph stale.** Code and docs changed; only a graphify-runner refreshes `graphify-out/`. Graphify was used for
  orientation (`graphify query "_check_observation observed_at not_newer clamp"`); the output was broad (285 nodes) so
  I read the cited lines directly. I did not write to `graphify-out/`.
- gstack: no gstack workflow skill fits a coding and config task; the plan already carries the review. Recorded here
  as "none fit".
- Models and concurrency: one task at a time, no parallel coders. Background runs were the gate, live-test and the suite
  recount, sequential.
- T-236 snapshot saved before WP-1: `scratchpad/t236.diff` (`git diff`, no stash, no commit).

## Work per plan point

| Point | Change | File |
|---|---|---|
| C-1 | `_check_observation` returns `min(sent, now)`; `not_newer` compares the stored value; `_publish_new` stores it; `status.published` logs `observed_at_clamped_s`; module docstring | `src/agentboard/services/status_service.py` |
| C-2 | `verification_recheck_seconds` default 10; E-1 and W-1 blocks deleted | `src/agentboard/config.py` |
| C-3 | `recheck_timedelta` deleted (zero callers); `timedelta` import dropped | `src/agentboard/rotation/consensus.py` |
| C-4 | `/llms.txt` "about 2 minutes later" -> "a few seconds later" | `src/agentboard/web/llms_txt.py` |
| C-5 | demo docstring "~2 minutes" -> "~10 s" | `examples/demo_agent/agent.py` |
| env | `.env.example` header, E-1 text, default 10; `pilot30.env` recheck 5, header | `.env.example`, `examples/live_test/claude_code/pilot30.env` |
| N-1 | "2 minute" wording -> "10 s" | `tests/test_demo_agent.py` (lines 4, 225) |
| N-2 | Reviewer asked for `docs/FIX_PLAN.md:483` to be listed as history in ADDENDUM §21.8, not reworded; done that way (text of FIX_PLAN unchanged) | `docs/DESIGN_ADDENDUM.md` §21.8 |
| WP-2 U-1..U-5 | §3.2 (T-235 clause replaced, stored-value paragraph, clock-skew paragraph replaced), §3.4 (10), §3.10 (10), §20.13, §20.18, §1.8 INV-15, §18.3.8, K-43, new §21 | `docs/DESIGN_ADDENDUM.md` |
| WP-2 | `docs/SPECS_T115.md` E-1/W-1 notes; `docs/ARCHITECTURE.md` clause; `docs/CHANGES_vs_main.md` §15 | three docs |
| WP-2 | `examples/demo_agent/README.md` (120 s -> 10 s; warning sentence); `examples/live_test/claude_code/README.md` (5 s recheck); root `README.md` :29, :71 | three READMEs |

Not touched: the README smoke-test numbers (detection, cost, charts), the compass*.md files, the analyst/smoke logs, the
20261018 run folder, CLAUDE.md, other agents' logs, `skill_md.py`, `policy.py`, `state_machine.py`, golden fixtures.

## Red first (plan 4.1)

Written before any implementation. Run: `uv run pytest -q --no-cov` on the new tests.

- Result: **8 failed, 12 errors, 2 passed** (20 selected in the new set, 2 guards).
  - Failed (behaviour): `TestObservationClamp` receipt-time, skew boundary, published-log clamp; `TestInv15`;
    `test_config` recheck-below-skew, W-1 retired, pilot30 profile; `test_llms_txt` phrase.
  - Errors: all 12 `TestFastClockPublisher` cases failed at fixture setup, because E-1 rejected
    `verification_recheck_seconds=5` with `clock_skew_seconds=120`. This is the retired validator blocking the test, so
    the reading is "fails today", not a behavioural red. The behavioural reading comes after C-2 (below).
  - Passed before implementation (guards, as intended): `test_a_replayed_clamped_publish_returns_the_stored_row`,
    `test_a_past_observed_at_is_stored_as_sent`.

## Re-measure after C-2 alone (plan 4.2)

Full suite (`uv run pytest -q --no-cov -rfE tests`), before C-1: **28 failed, 3720 passed, 17 skipped.** Failing ids
that exist before T-237 (not new red tests): `test_config` TestDefaults (1), E-1 error case (1), several-violations (1),
W-1 warning count (1), env example (1); `test_consensus` 2; `test_policy::test_recheck_due_at` 4 ids; `test_status_trust::
TestRecheck` 1; `test_llms_txt` 1. The plan expected 12 ids in 8 functions, plus W-1. The W-1 test is replaced and the
policy case `(60, 60)` also fails at R = 10, so the count moved by one id from the plan's text (RC-6 note).

## Test edits justified (4.2 and the red-first step)

- `test_config.py::TestDefaults`: 120 -> 10 (the new default).
- `TestTrustModelValidators::ERROR_CASES`: E-1 case removed (the rule is retired); E-2 message "(= 1565)" -> "(= 1455)".
- `test_boundary_values_pass`: `verification_recheck_seconds=120` (== skew) -> `1` (below the old skew, now valid);
  `corroboration_window_seconds` and the combined case 1565 -> 1455.
- `test_several_violations_are_listed_in_one_error`: `verification_recheck_seconds=10` (E-1) -> `corroboration_window_seconds=1`,
  fragment "CORROBORATION_WINDOW_SECONDS >=" (still four problems).
- `test_get_settings_logs_one_config_warning_per_warning`: 2 events -> 1 (W-1 retired, W-4 remains).
- `test_policy.py::TestRecheck::test_recheck_due_at`: params `(900,10),(3600,10),(120,10),(4,4)` (plan).
- `test_status_trust.py::TestRecheck::test_recheck_scheduled_once_per_regular_turn`: 120 / 121 -> `settings.verification_recheck_seconds` and `+1`.
- `test_consensus.py` (two tests): 120 -> `settings.verification_recheck_seconds`.
- `test_status_trust.py::TestBatchObservationFloor::test_a_replay_from_before_the_batch_is_still_rejected`: test kept,
  docstring labels it legacy R3 (plan 4.2).
- `test_llms_txt.py` T-5: phrase updated and a negative assertion "about 2 minutes later" not in text added.

## Deviations (logged)

1. **N-2 interpreted as a history entry** (see table above). The orchestrator's wording said "same wording"; the
   reviewer's N-2 asks for a listing in §21.8. FIX_PLAN text unchanged.
2. **`serial_rounds` does not pin the flag by itself** (`tests/conftest.py` only pins `parallel_rounds`). The new
   `TestFastClockPublisher` settings fixture reads the marker and sets `consensus_parallel_verification=not serial`, as
   `tests/test_consensus.py` does. Without it the "serial" cases ran the parallel flow.
3. **Queue lease 10 s in the W-1 replacement test.** Lease 300 with check interval 30 violates `ck_task_queues_lease_range`.
4. **Probe in-process, not over HTTP.** A REST publish needs account, agent, queue and turn bootstrap. The probe ran
   `status_service.publish` through `World` on the scratch DB with the pilot30 `Settings`, and the server was started
   on the same DB to show the pilot boot. Clamp and boot are both shown; the HTTP path is not exercised.
5. **M-24 not added.** `DESIGN_ADDENDUM.md` has no M-table row format matching the plan's
   `M-24` (checked: no `| M-2x |` rows). K-43 was added as planned.
6. **Plan 2.2 "[estimated] k=6 -> 660 s"** is a documented estimate in the plan, not a claim of this code; not
   repeated as a fact in the docs beyond the plan text.
7. **`ruff format` / lint** on `consensus.py`, `status_service.py`, `test_status_trust.py` made only formatting and
   line-wrap changes to the lines I touched (checked with `git diff`); no T-236 hunk was reformatted.

## Lint and types

- `uv run ruff check .` All checks passed. `uv run ruff format --check .` 223 files already formatted.
- `uv run mypy src tests examples`: Success, no issues in 223 files.
- `uv lock --check`: passed (65 packages resolved, exit 0).

## Verification results

- Root gate `uv run pytest --cov=agentboard --cov-fail-under=85 -q`: **3747 passed, 17 skipped, coverage 96.50%** (85% required), exit 0.
  The gate started before three lint-only test edits (wrapping, `noqa`, `cast`, `vars()`); those were re-run with the
  targeted clamp, trust and recheck tests (all green) and lint/mypy were re-run after them.
- `uv run ruff check .`: passed. `uv run ruff format --check .`: passed. `uv run mypy src tests examples`: passed.
- `uv lock --check`: passed.
- Live-test suite `cd examples/live_test && uv run pytest -q`: **253 passed** (unchanged from before T-237).
- Full suite before C-1 (after C-2 alone): 28 failed, 3720 passed. After all changes: 0 failed (root gate above).

## Scratch-server probe (zero spend)

- Server started with `examples/live_test/claude_code/pilot30.env` (DATABASE_URL overridden to a scratchpad DB, PORT 8799).
  Boot OK: `/healthz` ok, schema ok, no E-1 startup error. Settings read: `verification_recheck_seconds 5`,
  `clock_skew_seconds 30`. Server PID stopped; port 8799 confirmed closed.
- In-process publish on that DB through `status_service.publish` with the pilot30 settings: sent `observed_at`
  12:00:35 for receipt 12:00:10 (25 s future, inside the 30 s skew). **Stored `observed_at` 12:00:10 = receipt time (clamped).**
  Limitation: HTTP publish not exercised (see deviation 4).

## Graph

Graph stale: `graphify-out/` was not touched and needs a graphify-runner refresh (`/graphify . --update`).

## T237-F1 (README numbers and doc nits)

Model: Sonnet 5.5 (fixer, no parallel agents). gstack: no skill run in full; I followed the `/document-release` idea (docs-only pass, check against sources). graphify: not queried (known files and plan-given line numbers).

Changes (from the approved plan section "Follow-up T237-F1", option A):
- `README.md`: smoke section rewritten to the 2026-10-19 series (5/8/10/12, 30 s recheck) plus one labelled 2026-10-20 row (5 agents, 5 s recheck, detection 44 s); charts re-pointed to `20261019-t235-scaling/charts/`; "Earlier series" paragraph holds the 2026-10-16 results, predictions and early-stop text (its "see the limits below" now points to the boundary readings below it); "Limits" and "More detail" updated; pricing totals $2.13 and $0.35; opening lines 12.1% / 78 s / 17 s; sealing "decided, closed or disputed"; `ai_model` format and 422 codes; MCP `ai_model` clause; `observed_at` future-time sentence (at :257 area); demo time now "about 70 seconds" (measured 71 s).
- `docs/DESIGN_ADDENDUM.md`: M-24 row after M-23; `[estimated]` dropped from §21.3.
- `docs/SPECS_T115.md`: "retired by T-237" at the W-1 row, the "server warns" sentence and the E-1 line.
- `docs/CHANGES_vs_main.md`: blank line before "## 15."; ends with a newline.
- `examples/demo_agent/README.md`: long line wrapped; fast-demo row says about 70 seconds (71 s measured).
- Not changed: `examples/demo_agent/agent.py:699` still says "about 90 s" (code, outside F1; follow-up).

Checks:
- Numbers: every cost, token sum, call count, visit count, detection median and agent count recomputed from `run-*/metrics.json` of both run folders: all equal the README. Shares and savings taken from the plan's figures.
- All relative links and images in README resolve (0 missing).
- Quickstart on a fresh scratch server (port 8765, PID stopped, port free): healthz 200; signup returned a key; create queue with `ai_model` 2xx; without it 422 `ai_model_required`; `/v1/me/wait` ok; publish with `observed_at` = now 2xx.
- Demo run (port 8766, seed 42, 2 agents, plan's fast settings): 1:11 wall time. Server stopped by PID.
- Style grep: no new branch or ticket wording in the smoke section (line 299 hit is the existing database paragraph).
- `pytest tests/test_main.py tests/test_llms_txt.py tests/test_demo_agent.py tests/test_config.py`: 210 passed; `-k "readme or doc"`: 24 passed. No Python changed, so no ruff/mypy and no live-test run.

Graph stale: `graphify-out/` was not touched and needs a graphify-runner refresh.
