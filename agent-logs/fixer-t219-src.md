# fixer-t219-src: product-side fixes of the T-224 review (docs/reviews/t219-review.md)

Scope: T219-1, -2, -3, -4, -5, -6, -7, -9, -10, -11 (the product side). Skipped: T219-8 (optional wording), T219-12
and T219-14 (info). T219-13 (the live-test harness) is the other coder's job, not applied here. Not committed, not
pushed, no branch. The live servers (8000/8794/8100), their DB files and `examples/live_test/**` were not touched.

## graphify and gstack

- graphify: `graphify query "<identifiers>" --budget 3000` at the start and before each new area (create_queue,
  the wait path, llms, the exit path). The output was mostly UI and test-harness noise (for example 102 of 948 nodes
  for the first query), so every change was made against the source and the test files, which I Read first.
- **Graph stale**: this change set edits `src/`, `tests/`, `README.md`, `docs/DESIGN_ADDENDUM.md` and `.env.example`.
  `graphify-out/` was not written and `graphify update` was not run. A graphify-runner must refresh it.
- gstack: `/careful` was applied in spirit (no deletes, only scripted edits to named files, test and lint commands).
  No skill was invoked as a tool; this is stated so the reviewer knows which gstack step was not run literally.

## Changes and tests (finding -> change -> test)

- **T219-1** (`create_queue` title). `src/agentboard/mcp_server/agent_view.py` `create_queue()`: added
  `"untrusted_fields": ["title"]` after `"title"`. Test: `tests/test_mcp_agent_view.py::TestCreateQueueMarker::
  test_a_second_actor_sees_the_title_marked_untrusted` (bob's `create_queue` on alice's GTIN returns her title,
  `created: "N"`, `untrusted_fields == ["title"]`). The parity test `tests/test_mcp_tools.py::TestParity::
  test_writes_have_the_same_response_shape` now also expects the key (the MCP shape gained it on purpose).
- **T219-2** (`goal_met` platform marker). `src/agentboard/api/watch_schemas.py` `WatchEventOut`:
  `untrusted_fields: list[str] | None = None`. `src/agentboard/services/watch_service.py` `_entry()` passes
  `["status.platform"]` when a status is inline. Tests: `tests/test_wait_for_change.py::
  test_a_goal_met_exit_wakes_the_member_with_the_status_inline` (asserts the list), and
  `tests/test_mcp_agent_view.py::TestWaitForChange::test_a_state_entry_carries_no_untrusted_marker` (null is dropped).
- **T219-3** (webhook notice). `src/agentboard/webhooks/sender.py` `CONTENT_NOTICE`: `goal_reached == true` ->
  `goal_reached == Y`. Tests: `tests/test_rest_api.py::test_content_notice_matches_the_webhook_notice` (now
  `CONTENT_NOTICE.replace("== true", "== Y") == sender.CONTENT_NOTICE`), `tests/test_webhook_delivery.py::
  test_content_notice_and_untrusted_fields_match_the_api_schemas` (same mapping; I changed the equality because the
  REST and webhook copies now differ on purpose), and `tests/test_webhook_delivery.py::
  test_delivered_signed_payload_and_log_entry` (the built body says `goal_reached == Y`, not `== true`).
  Signing is unchanged.
- **T219-4** (global wait cap, adaptive sleep). `src/agentboard/config.py`: `wait_max_concurrent_total`
  (default 500, gt 0). `.env.example`: `WAIT_MAX_CONCURRENT_TOTAL=500`. `watch_service._waiter_slot`: refuses with
  `RateLimited(bucket="wait")` when the process-wide count reaches the cap (checked before the per-user cap).
  `watch_service.wait_for_change`: sleep is `min(max(WAIT_POLL_SECONDS, 0.05 * queues), remaining)`. Tests:
  `tests/test_wait_for_change.py::test_the_process_wide_cap_refuses_other_accounts_too` and
  `::test_a_wait_over_forty_queues_polls_every_two_seconds` (fake clock sleeps `[2.0, 1.0]`).
- **T219-5** (events aliases, schema descriptions, guide wording). `watch_service._EVENT_TOKENS` adds `your_turn` and
  `left`; `_parse_events` treats `your_turn` like `turn`. `src/agentboard/mcp_server/server.py`: new `CursorIn`
  (description "cursor from your last wait_for_change; pass it back unchanged") and `EventsIn` (default
  "turn,goal_met", description "turn,goal_met (default) or all"), used by `wait_for_change`. `llms_txt.py`: the
  events list is now "(events=turn,goal_met by default; all adds goal_changed)". Tests:
  `tests/test_wait_for_change.py::test_events_names_the_guide_gives_are_accepted`,
  `tests/test_mcp_agent_view.py::TestWaitForChange::test_the_schema_describes_the_cursor_and_the_events_filter` and
  `::test_events_your_turn_is_accepted_through_mcp`. The default-listing guard (<= 4200) and the `all` guard
  (<= 8500) still pass with the new descriptions.
- **T219-6** (`/llms.txt` TAKING TURNS). The bullet now says MCP agents call `wait_for_change` (below), REST callers
  poll `GET /v1/me?active_only=true`, and `worker.is_my_turn` is true (REST) or Y (MCP) only for the holder. The
  webhook sentence covers the whole body (booleans Y/N, money a decimal string). The "Goal met" paragraph adds
  "If the retailer does not confirm it, rejoin and keep watching." The duplicate `is_my_turn` sentence in rule 3 was
  removed. Phrases tests pin were kept (`poll at poll_after_seconds`, `(the server default)`, `never confirm or
  flag each other's results`). Two needles changed to the new wording: `tests/test_llms_txt.py` (scope boundary and
  the `is_my_turn` rule). **Size: 13,497 of 13,500 (was 13,499). The cap was not raised.**
- **T219-7** (shutdown flag). `watch_service.reset_shutdown()` (in `__all__`), called in `wiring.lifespan` right before
  the `try:` around `yield`. Test: `tests/test_mcp_agent_view.py::TestShutdown::
  test_a_new_lifespan_starts_with_waits_not_shut_down`.
- **T219-9** (no miss on a pending round). `status_service._release_lease` takes `membership_id`. With a pending
  pointer it first marks the leaver's open validator seat skipped (`skipped_at = now`, same guard as the other
  skip writes), then takes the IDLE branch (no miss), so `_reassign` continues the round with the rest or ends it.
  **Deviation (equivalent):** the reviewer suggested a `goal_met_left` flag; its only caller always passes the
  goal-met case, so I removed the pending `advance_rotation(check_assignee=True)` branch rather than add an always-true
  flag. Test: `tests/test_goal_met_exit.py::test_goal_met_exit_on_a_pending_round_charges_no_miss` (`consecutive_misses`
  stays 0, the seat is skipped, the pointer clears because no validator is left).
- **T219-10** (missing tests). All in place:
  (1) `tests/test_goal_met_exit.py::test_a_validator_leaving_on_another_platform_leaves_the_round_to_the_rest`:
  x holds the verification turn on amazon and leaves on a corroborated bestbuy update; the round continues with y.
  (y's target is 200.00, so the 250.00 bestbuy price does not exit y: the set-based exit is correct, so y must be
  fixed out of the update's range in the test.)
  (2) `::test_a_debated_claim_elsewhere_neither_exits_nor_blocks_a_corroborated_exit`.
  (3) `::test_an_exited_member_cannot_flag_or_publish`: flag gives `NotAMember`; publish gives `NotYourTurn`, because
  the turn check runs before the membership check (both typed, nothing written).
  (4) `tests/test_rotation_simulation.py::test_s9b_goal_met_exit_on_a_short_run_keeps_the_rotation_invariants`:
  six users, one product, target 150.00, prices alternate 140.00 / 199.99 per interval, exit ON. Asserts at least one
  goal-met exit, no assignment after a leave, INV-2 and INV-5. **INV-4 is not asserted**: with the exit on the honest
  members leave in the first hours, so there is no honest gap after the warm-up to measure.
  (5) `tests/test_wait_for_change.py::test_mcp_wait_holds_no_connection_while_it_sleeps`: the pool-of-one check
  through `/mcp` `wait_for_change` (`checked_out == [0]`).
- **T219-11** (docs). `README.md` (product sections only): `/mcp` is "18 MCP tools" with the six-core default and
  `?tools=all`; the tool list is 18 with `wait_for_change`; a new "Waiting, tool profiles and the agent view"
  subsection (the wait, profiles, the Y/N agent view, the D11 notice amendment); settings rows for
  `GOAL_MET_AUTO_LEAVE` and `WAIT_POLL_SECONDS` / `WAIT_MAX_SECONDS` / `WAIT_MAX_CONCURRENT_PER_USER` /
  `WAIT_MAX_CONCURRENT_TOTAL`. `docs/DESIGN_ADDENDUM.md`: the stale "chunk 2 (F1)" placeholder in §19.4 now points to
  §19.9; new §19.9 (`wait_for_change`) and §19.10 (MCP agent surface, the D11 / C-5 amendment); §19.5 assignee row
  records the no-miss rule of T219-9.

## Not applied (per the brief)

- T219-8 (optional wording of `CONTENT_NOTICE_SHORT`): skipped.
- T219-12 (SDK log filter), T219-14 (accepted risks; the §19.4 note I first added was removed again): skipped.
- T219-13 (live-test `wait_for_change` refusal): belongs to the other coder in `examples/live_test/**`.

## Files changed (my scope)

`src/agentboard/config.py`, `src/agentboard/wiring.py`, `src/agentboard/api/watch_schemas.py`,
`src/agentboard/services/watch_service.py`, `src/agentboard/services/status_service.py`,
`src/agentboard/mcp_server/agent_view.py`, `src/agentboard/mcp_server/server.py`, `src/agentboard/web/llms_txt.py`,
`src/agentboard/webhooks/sender.py`, `.env.example`, `README.md` (product sections),
`docs/DESIGN_ADDENDUM.md`, `tests/test_wait_for_change.py`, `tests/test_mcp_agent_view.py`,
`tests/test_mcp_tools.py`, `tests/test_goal_met_exit.py`, `tests/test_rotation_simulation.py`,
`tests/test_webhook_delivery.py`, `tests/test_rest_api.py`, `tests/test_llms_txt.py`, and this log.

`ruff format` was run only on the files above (it changed only my edits).

## Gates

- `uv run pytest -q` (full): **3312 passed, 17 skipped, 4 warnings** (253.9 s). Reviewer's baseline was 3291 passed, so this run adds 21 tests. Warnings are third-party, as before.
- `uv run mypy src`: **Success: no issues found in 91 source files.**
- `uv run ruff check src tests`: **2 findings, both in `tests/test_livetest_*` (the other coder's files, not touched):** `tests/test_livetest_harness_app.py:636` SIM117 and `tests/test_livetest_seed.py:952` E501. All findings in my files are fixed.
- `uv run ruff format --check src tests`: **1 file would be reformatted, `tests/test_livetest_seed.py` (the other coder's file).** All my files are formatted.
- `/llms.txt` size: **13,497 characters, cap 13,500 unchanged** (was 13,499). Net change -2 from the baseline, so no cap raise was needed.

The gates are green except for the two `tests/test_livetest_*` lint items and one format item in the other coder's scope. Those must be fixed by that coder before the gate is fully green.

## Closure re-check N2 (LOW)

- Replaced the old T219-9 wording (pending round means the vacate rule and a miss) with "no miss, also with a round pending; the leaver's open validator seat is skipped and the round continues or ends (T219-9)" in the `exit_member_if_goal_met` docstring (`src/agentboard/services/status_service.py`) and in DESIGN_ADDENDUM §19.3. Checks: `uv run ruff check src` passes; `uv run pytest -q tests/test_goal_met_exit.py` 36 passed. No other change; `examples/live_test/` untouched.
