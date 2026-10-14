# Merger log: origin/main into t226-member-cost (T-226)

Worktree: /Users/shaleen/Desktop/Claude-Workspace/AgentBoard-t226 (branch t226-member-cost).
Merge of origin/main in progress; not committed (the orchestrator commits). Resolved paths are staged.
Graph: stale (code and docs changed; graphify was not run and `graphify update` was not run).
Model: Haiku 5.5 (merger). Skill: no gstack skill covers merge resolution; no failure needed `investigate`.

## Per-file decisions

1. src/agentboard/policy.py (critical)
   - `evaluate_goal` keeps main's `_platform_outcome` structure (one outcome per platform over the newest-first rows).
   - `_platform_outcome` and `needs_agreeing_run` gained `count_own_claims: bool = True`; both `_classify` calls inside `_platform_outcome` get the flag.
   - Disputed-root crossing exception: `not (crossed_disputed_root and (standing.user_id != reader_user_id or not count_own_claims))`.
   - `_agreeing_run` and `_ends_run` unchanged. `evaluate_goal` docstring names §18.13 and §19.1.
   - `needs_agreeing_run` takes the flag too: the service decides whether older rows are loaded, so it must match the evaluation.
2. src/agentboard/services/status_service.py (auto-merged, reviewed): `evaluate_goal` passes `settings` and `count_own_claims`; `_goal_met_evidence` passes `count_own_claims=False`; the `needs_agreeing_run` call now passes `count_own_claims`.
3. src/agentboard/api/operations.py (auto-merged, reviewed): `get_latest_status` now passes `settings=get_settings()` to `evaluate_goal` (was the implicit default; same value).
4. src/agentboard/mcp_server/server.py: kept our `get_latest_status` (`since` parameter, `_DESCRIPTIONS` entry). Main's longer inline description dropped. Tried adding "(goal_evidence_status_id may be an earlier update)" to `_DESCRIPTIONS["get_latest_status"]`: the tools budget (tests/test_mcp_tools.py, 4,200 chars) went 4,195 -> 4,245, so it was reverted and the phrase is NOT in the MCP description. The fact is in /llms.txt.
5. src/agentboard/web/llms_txt.py: kept our paragraph (Y/N, etag/since, agent view). Folded main's semantic into the `met` bullet: "...or your own; newer agreeing updates keep it as goal_evidence_status_id." (pinned by main's test). Guide was 13,531 chars after the merge (cap 13,500). Trimmed 36 chars without touching error codes or pinned phrases: "your account's" -> "your own"; "agents that all send the" -> "agents sending the"; "You can be assigned at any time" -> "You can be assigned any time"; "(link sent at" -> "(sent at"; "no quorum confirmed it yet." -> "no quorum confirmed it."; "the goal is not met." -> "goal not met."; "Default limits (operators may change them):" -> "(operators may change):". Result: 13,495 chars, ASCII.
6. examples/live_test/seed.py (9 hunks, resolved by script, then hand-fixed):
   - Constants: `AGENT_COUNT` removed; `DEFAULT_AGENT_COUNT = 4` (main's name) kept with our LAYOUT_*, MIN/MAX_AB_PER_PRODUCT, MIN_COHORT_AB_PER_PRODUCT.
   - `_expected_count(group_sizes, agents=DEFAULT_AGENT_COUNT)`: `agents` in the shared layout, the group total in the split one.
   - New `_resolve_layout(agents, ab_per_product, group_sizes, *, cohorts) -> (sizes, count)`: the exclusivity check, the count, and the range check. Used by `run_seed` (also keeps it under PLR0915).
   - `run_seed(agents: int | None = None, ab_per_product, cohorts, group_sizes, ...)`. `agents=None` means the default 4.
   - `_complete_agents(..., count)` signs up `ab-<n+1>..ab-<count>` with split products and cohorts (ours). `_check_existing(..., *, group_sizes, cohorts, count)` checks layout, cohorts and labels against `count` (main's logic).
   - CLI: `--agents N` (main, default now None so explicit use is detectable; help says default 4); `--ab-per-product N` and `--cohorts` (ours). Giving both is `parser.error(...)`, exit 2, message contains "exclusive".
   - Module docstring: the shared layout line now says `--agents N` (N defaults to 4); the --reset line keeps main's text.
   - Secrets JSON fields unchanged (layout, ab_per_product, group_sizes, cohorts, seeded_at, agents[].products/cohort).
7. examples/live_test/tests/test_livetest_store.py: both imports kept (`profile` and `parse_store_page`), sorted.
8. tests/test_livetest_seed.py: built from our version (8684d5f) plus main's additions: `get_settings` import, `seed_once(..., agents: int | None = None)`, and main's block (`--agents N (T-224)`, 7 tests). Added `test_agents_flag_and_ab_per_product_are_exclusive` (argparse exit 2, "exclusive", nothing created).
9. tests/test_livetest_harness_app.py: main's new tests kept, placed before our skip-marked tests. Our two T-223 skip markers kept. See "Skipped tests" below.
10. agent-logs/orchestrator.md: main's 2026-10-07 entries first, then our 2026-10-09 entries (date order).
11. agent-logs/tasks.md (auto-merged): note added under section 1, verbatim from the plan. "(local series) " tag appended to the Task text of the 15 section-1 rows that exist only on this branch (T-212..T-226, lines 103-117). Deviation: T-212..T-214 are included (dated 2026-10-09, same local session), and T-226 too (main also has a T-226 row). The note text still says "T-212..T-225", so it does not mention T-226.
12. docs/DESIGN_ADDENDUM.md (auto-merged, checked): main's §18.13 and our §19 are unique; there is no TOC to update.
13. tests/test_policy.py: new class `TestCountOwnClaims` (see below).
14. tests/test_consensus_api.py and tests/test_webhook_delivery.py (main's new tests, failing against our T-220/T-222 Y/N surfaces; see "Test adaptations").

## New tests

- tests/test_policy.py `TestCountOwnClaims`:
  - `test_an_older_own_unverified_claim_stands_only_when_own_claims_count`: (a) default True gives MET with evidence "own"; False gives UNVERIFIED with evidence "v1".
  - `test_a_newest_own_unverified_claim_is_not_met_without_own_claims`.
  - `test_needs_agreeing_run_follows_the_flag`.
  - `test_an_own_corroborated_row_is_not_carried_across_a_disputed_root`: (b) with True, the own corroborated row stands across a newer attestation on disputed root R (MET, evidence "own"); with False, it does not (UNVERIFIED, evidence "new"). Control: without a disputed root it still stands under False.
- tests/test_livetest_seed.py: `test_agents_flag_and_ab_per_product_are_exclusive`.

## Test adaptations (not skips)

- tests/test_consensus_api.py `test_latest_keeps_the_proposers_evidence_after_a_non_deciding_vote` (main's test): the MCP agent view answers `goal_reached` as "Y" and has no `latest_by_platform` (T-222). Assertion now `goal_reached == True` for REST and `== "Y"` for MCP; the `latest_by_platform` check runs on REST only.
- tests/test_webhook_delivery.py `test_recipient_goal_holds_through_a_non_deciding_agree_vote` (main's test): webhook booleans are Y/N (T-220, G.6; documented in llms.txt). Assertion changed from `is True` to `== "Y"`.

## Skipped tests (live-test harness drives the T-222 surface)

Failure in each case: fixture `stack` (tests/test_livetest_harness_app.py:198) -> examples/live_test/harness/tools.py:303 `ToolError: the AgentBoard server lacks tools the agents need: ['get_queue', 'get_status_history']`. The harness expects the full tool list; the T-222 default `/mcp` profile lists six core tools. Same skip marker and reason as our existing ones ("the live-test harness adaptation to the T-222 MCP format (Y/N, decimal prices) ships with T-223 in a separate PR").
- NEW: test_the_prompt_publish_whitelist_matches_the_real_publish_status_schema (main's test, line 224). Its own assertions are not verified in this run (it errors at fixture setup).
- NEW: test_the_real_servers_status_results_count_as_observations (main's test, line 365). Same.
- Pre-existing (ours): test_the_model_sees_the_real_tool_surface_and_a_publish_is_accepted_under_skew_60 (line 248), test_a_verification_turn_is_dispatched_and_answered (line 315).
No other test is skipped for this reason. Nothing failing for another reason was skipped.

## Command results (final state)

- `uv run pytest -q -p no:cacheprovider` (root): 3466 passed, 21 skipped, 0 failed (includes the 2 pre-existing skips in harness_app and the 2 new ones). The first run had 2 failures (consensus and webhook Y/N, fixed above).
- `uv run --project examples/live_test pytest -q -p no:cacheprovider examples/live_test/tests`: 459 passed, 0 failed.
- `uv run ruff check .`: All checks passed.
- `uv run ruff format --check .`: 235 files already formatted.
- `uv run mypy src`: Success, no issues in 91 source files.
- `uv run mypy examples/waiter`: Success, no issues in 3 source files.
- `bash -n examples/live_test/claude_code/run_pilot.sh`: OK.
- Conflict markers: none in the worktree (scanned outside graphify-out and .git). `git diff --unmerged` lists no paths.
- `git diff --check`: clean.
- Focused runs before the final full runs: tests/test_policy.py, test_goal_met_exit.py, test_llms_txt.py, test_mcp_tools.py, test_t192_email_off.py, test_platform_hint.py, test_status_service.py, test_livetest_seed.py (75 passed).

## Not done

- No commit (per instructions). Everything listed above is staged, including this log.
- graphify not run; graph stale (see top).

## Review fixes (docs/reviews/T226-merge-review.md)

- P2 (fixed): `membership_service.exit_goal_met` takes `membership_ids: Collection[str] | None = None`; the select adds `Membership.id.in_(...)` when given. `status_service.exit_member_if_goal_met` passes `membership_ids=[membership_id]` (join / set-goal exits only the caller). The publish path passes nothing (None, whole set). Tests in tests/test_goal_met_exit.py: `test_join_exit_leaves_only_the_joining_member_on_an_older_standing_row` (older corroborated 151.00 row, newer agreeing unverified 154.00 row; A target 200.00 joins and leaves with goal_met and the older row's id; B target 152.00 stays active) and the control `test_publish_path_exit_still_takes_every_member_the_update_meets` (no filter: A and B both leave on the 151.00 row). The regression test was confirmed to FAIL with the filter removed (bystander B left) and PASS with it restored.
- P3 (a): tests/test_policy.py `TestNoMetAcrossAShortfall.test_never_met_across_a_newer_non_meeting_row` parametrised over `count_own_claims` (True, False). Under False an own-claim MET is excluded: a row resting on a disputed root is now only allowed to be crossed by own claims when they count; the MET-count floor is 1000 (True) and 100 (False). Runs in about 1.5 s total.
- P3 (b): tests/test_consensus_api.py: MCP-side check restored as `assert alice_status not in [s["id"] for s in latest_mcp.get("latest_by_platform", [])]`, with the comment "the MCP agent view (T-222) lists other platforms' evidence only when there are some". REST check kept.
- P3 (c): agent-logs/tasks.md note now reads exactly "Task IDs T-212..T-226 were used twice: by the remote session of 2026-10-07 (merged to main via PR #2) and by the local session of 2026-10-09..14 (this PR). Rows from the local series carry "(local series)" in the Task column."
- P3 (d): docs/DESIGN_ADDENDUM.md: §19.1 gains a paragraph (join / set-goal evidence may be an older corroborated row of the agreeing run, §18.13; the exit rests on it for the caller alone). §19.3 gains the caller-only rule (`membership_ids=[caller]`, publish path unchanged). §18.13.3 gains a `count_own_claims` paragraph (flag on `_classify`, `_platform_outcome`, `needs_agreeing_run`; join path passes False) and the "No change to: `_classify`" sentence now says "except the `count_own_claims` flag".

Counts after the review fixes:
- Root `uv run pytest -q -p no:cacheprovider`: 3470 passed, 21 skipped, 0 failed (was 3466; +2 exit tests, +2 parametrised cases).
- Live-test `uv run --project examples/live_test pytest -q -p no:cacheprovider examples/live_test/tests`: 459 passed, 0 failed.
- `uv run ruff check .`: All checks passed. `uv run ruff format --check .`: 235 files already formatted.
- `uv run mypy src`: Success, no issues in 91 source files.
- Conflict markers: none outside graphify-out and .git.
- Not committed; changed files staged.
