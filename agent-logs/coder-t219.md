# coder-t219 (T-219) - 2026-10-07

Spec: `docs/DESIGN_ADDENDUM.md` §18.13 (INV-12), `docs/UI_SPEC.md` §2.5, `agent-logs/investigator-t219.md`.
Skills: no `/investigate` needed (no unexplained failure). graphify: `explain "evaluate_goal"` (ambiguous: policy vs
service, resolved by reading both); everything else read directly (known files). **Graph stale** (policy.py,
status_service.py, model.js, queue.js, llms_txt.py changed).

## Changes
- `src/agentboard/policy.py`: `evaluate_goal(..., settings=)` (new required keyword); private `_agreeing_run`,
  `_platform_outcome`; public `needs_agreeing_run` (in `__all__`). Per platform: all fresh rows deduped by id, sorted
  `(observed_at, id)` desc; `_classify(r0)` unless `unverified`, then first older row of the agreeing run that
  `_classify`s `met`. `latest_by_platform` still decides the STALE/NO_STATUS early exits.
- `src/agentboard/services/status_service.py`: `_agreeing_run_rows` (one ROW_NUMBER window query), service
  `evaluate_goal` loads it only for platforms where `needs_agreeing_run`, unions `disputed_root_ids` of the extra rows
  (S2), passes `settings=`. Bound `corroboration_scan_limit + 1`, `since = now - freshness`.
- `ui/static/lib/model.js` `evidenceCardId`; `views/queue.js` `renderPlatforms` uses it.
- `web/llms_txt.py`: `met` bullet reworded (+22 chars; LLMS_TXT constant 13476).
- Tests: `TestAgreeingRun` (test_policy.py, 16 tests incl. brute-force), `TestGoalMonotonic` (test_consensus.py, 6),
  `test_latest_keeps_the_proposers_evidence_after_a_non_deciding_vote` (test_consensus_api.py),
  `test_recipient_goal_holds_through_a_non_deciding_agree_vote` (test_webhook_delivery.py), `evidenceCardId` (model.test.mjs),
  `test_met_keeps_evidence_under_agreeing_updates` (test_llms_txt.py). Existing: test_policy helpers gain
  `settings=POLICY_SETTINGS`; S2 test in test_consensus.py reader -> `order[2]` plus `order[0]` own-trust assertion.

## Verification
- Mutation (step 3 disabled == pre-change behaviour): 14 new/changed tests fail (repro
  `test_non_deciding_vote_keeps_the_proposers_goal_met`, brute force `test_agreeing_observation_never_lowers_met`, REST/MCP,
  webhook, 2-user, same-account, lookback, S2 test). Removing the `disputed_roots |=` line fails
  `test_standing_attestation_on_a_disputed_root_is_not_met_for_others`.

## Deviations
None of substance. Notes: `needs_agreeing_run` test skips the `stale` GOAL_MATRIX row (the service only asks about
fresh rows). `test_two_user_...` uses both goals 26000 as specced.

## Results (final)
- `uv run pytest -q`: 3154 passed, 17 skipped, 2 errors (baseline 3131/17: +23 tests). The 2 errors are
  `tests/test_livetest_harness_app.py` (`AgentRunner()` missing `gate`): fixer-lt-harness's in-flight `examples/live_test`
  change, not T-219. All other suites green.
- `node --test tests/test_ui_js/*.test.mjs`: 235 pass / 0 fail.
- `ruff check src tests` and `ruff format --check src tests`: clean. `ruff check` (whole repo) has 1 ASYNC110 in
  `examples/live_test/tests/test_livetest_harness_recheck.py` (fixer's file). `mypy src tests`: 1 error, the same
  `test_livetest_harness_app.py:169` gate call; nothing from T-219 files.
- `/llms.txt`: `len(LLMS_TXT)` = 13476 (cap 13500, unchanged).

## T-221 (review follow-ups), 2026-10-07
- SEC-T219-1: `_agreeing_run(goal, rows, settings)` + `_ends_run`: a disputed / rejected / goal-shortfall row stays in the run
  as its last row (nothing older is reached across it); `r0` too. SEC-T219-2: `_platform_outcome` skips non-own standing rows
  once the walk has passed a row (incl. r0) on a disputed quorum root. **Design note:** a blanket "end the run at a disputed-root
  row" contradicted the spec's own-trust case (`test_an_attestation_on_a_later_disputed_root...`: order[0] keeps `met` on its own
  attestation under a newer attestation on the disputed root), so only *corroborated* standing rows are blocked; own claims may cross.
  INV-12 brute-force pool excludes an appended N that itself rests on a disputed root (documented in §18.13).
- Tests: policy `test_an_intermediate_shortfall_row_ends_the_run`, large-tolerance (50 %) x3 shortfall kinds, rejected, disputed
  root; `TestNoMetAcrossAShortfall` brute force (tol 2 and 50); service `test_an_intermediate_shortfall_row_blocks_the_standing_row`,
  statement-count test, direct two-platform `_agreeing_run_rows` test (cap per platform, `since`, tie by id desc).
- Mutation proof: removing the shortfall stop fails 5 tests (policy scenario, tol-50, both brute-force params, service scenario);
  removing REJECTED stop fails 3; removing the disputed-root crossing rule fails 3.
- CR-T219-1 docstring, CR-T219-5 MCP description (`mcp_server/server.py`), DESIGN_ADDENDUM §18.13.2/.3/.6 updated. /llms.txt unchanged (13476).
- Graph stale.
