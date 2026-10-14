# Code review: T-219 (goal status monotonicity, DESIGN_ADDENDUM 18.13)

## T-219 agreeing run

Reviewer: code-reviewer (T-219), 2026-10-07. Report only; no source or test edits.
Scope: uncommitted diff vs HEAD d1ddc9b of `policy.py`, `services/status_service.py`, `ui/static/lib/model.js`,
`ui/static/views/queue.js`, `web/llms_txt.py`, and the T-219 test changes (`test_policy.py`, `test_consensus.py`,
`test_consensus_api.py`, `test_webhook_delivery.py`, `test_llms_txt.py`, `model.test.mjs`). `examples/live_test/**`
and `tests/test_livetest_*` ignored. Method: gstack `/review` critical + informational pass over the diff (checklist,
enum/caller sweep outside the diff), spec compared line by line with 18.13. `/codex` second opinion: **unavailable**
(`codex` not on PATH). graphify: `affected "evaluate_goal"` was ambiguous (policy vs service), so callers were found
with grep and verified against source.

### Verdict: APPROVE (0 High, 0 Medium, 3 Low, 3 Nit)

### Spec conformance (verified against source)
- Rule 18.13.2: `_platform_outcome` = `_classify(r0)`; only when `unverified` walk `_agreeing_run(rows)[1:]` and take the
  first row whose `_classify` is `met`; evidence is that row. `_agreeing_run` stops at `disputed_at` or any pairwise
  `corroborates` failure (pairwise, no drift). Matches steps 1-3. Step 4 (precedence, `_evidence_rank`) untouched and
  ranks the standing row.
- INV-12 / trust: `met` still only comes from `_classify` (corroborated and not on a disputed root, or the reader's own).
  Shortfall rows are never `met`, so a newer value that fails the goal still wins (`test_newest_shortfall_wins`).
- Freshness: policy filters every row by its own `now - observed_at <= freshness`, so the standing row's own age counts;
  the SQL `observed_at >= now - freshness` is the same bound (inclusive both sides; `UTCDateTime` column, aware bind).
- Disputed-root guard (S2): service unions `disputed_root_ids(session, extra)` before the pure call; r0's own root
  is already in the set, the union only adds roots of older rows. Mutation noted in the coder log (removing the union
  fails `test_standing_attestation_on_a_disputed_root_is_not_met_for_others`).
- Look-back: `per_platform = corroboration_scan_limit + 1` (newest + up to 10 older), no new config knob.
  `test_agreeing_run_lookback_is_bounded` pins limit=1 -> 2 rows.
- Callers: only two production callers of `status_service.evaluate_goal`, both through the service which resolves
  `settings`: `api/operations.get_latest_status` (REST + MCP, defaults to `get_settings()`) and
  `webhooks/delivery_worker` (passes `settings`). `policy.evaluate_goal` is called only by the service. No UI/admin/demo
  path calls either directly. `settings` is a required keyword on the pure function; all test helpers updated.
- SQL: `ROW_NUMBER() OVER (PARTITION BY platform ORDER BY observed_at DESC, id DESC)` with the same order as
  `latest_by_platform` / the policy sort `(observed_at, id)`, so ties are deterministic and agree. Window functions are
  fine on SQLite (>=3.25) and Postgres (asyncpg is a dependency). Subquery-join on the PK, `rn <= N`, deterministic
  final `ORDER BY`. Uses `ix_status_updates_queue_id_platform_observed_at`.
- Performance: the extra queries run only when `reader is not None` and some fresh newest row reads `unverified`
  (`needs_agreeing_run`, which shares `_classify`, so one rule). Cost is one indexed query (<= 20 platforms x 11 rows)
  plus one batched PK lookup. No N+1.
- UI/doc: `evidenceCardId` and its use in `renderPlatforms` match 18.13.4; `/llms.txt` text matches the spec bullet,
  `len` 13476 <= 13500 cap unchanged.

### Tests run (read-only)
- `uv run pytest tests/test_policy.py tests/test_consensus.py tests/test_consensus_api.py tests/test_webhook_delivery.py
  tests/test_llms_txt.py -q`: 513 passed (10.9 s). The brute-force `test_agreeing_observation_never_lowers_met` takes
  0.8 s (cap in the spec was ~2 s), asserts both INV-12 and the trust property, and the coder's mutation run shows it
  fails with step 3 disabled.
- `node --test tests/test_ui_js/*.test.mjs`: 235 pass, 0 fail.

### Findings

**CR-T219-1 (Low)** `src/agentboard/services/status_service.py:1148-1150` (`disputed_root_ids` docstring). It says "at most
`LATEST_BY_PLATFORM_MAX` ids"; the function is now also called with the `extra` rows, up to
`LATEST_BY_PLATFORM_MAX x (CORROBORATION_SCAN_LIMIT + 1)` (220 by default) candidate roots in one `IN`. Still well under
SQLite/asyncpg bind limits, but the comment is now wrong. Fix: reword to "one batched primary-key lookup over the roots
of `updates` (bounded by the caller: the newest rows, plus the agreeing-run rows)".

**CR-T219-2 (Low)** tests (no file). The "extra query only when `needs_agreeing_run`" performance claim is untested; a
regression that loads the window query for every `evaluate_goal` call (e.g. dropping the `if run_platforms` guard) would
pass the suite. Fix: add a service-level test in `tests/test_consensus.py` that counts statements (SQLAlchemy
`before_cursor_execute` on the test engine) for a reader whose newest row is own/corroborated (no `row_number` statement)
versus unverified (exactly one).

**CR-T219-3 (Low)** tests (no file). `_agreeing_run_rows` is only exercised through 2-user, single-platform worlds. Nothing
asserts the per-platform partition (cap applied per platform, not globally), the `since` filter, or a tie on `observed_at`
resolved by `id`. A bug that turns `partition_by` into a global rank would pass. Fix: one direct test (session fixture)
with two platforms x (limit+2) rows plus one row older than `since`, asserting each platform returns its newest `limit+1`
rows in `(platform, observed_at desc, id desc)` order and the old row is absent.

**CR-T219-4 (Nit)** `status_service.py:1239-1262`. `rows` and `extra` are separate statements; a publish landing between
them can make `policy.evaluate_goal` see a newer r0 than the returned `latest_by_platform` card. It lands on the safe side
(the new row is itself classified and its roots are in the unioned set) and the next read converges. No fix needed; a
one-line comment would help a future reader.

**CR-T219-5 (Nit)** `src/agentboard/mcp_server/server.py:493-497`. The `get_latest_status` description still reads as if
the goal evidence is in `latest_by_platform`; per 18.13.4 it may now be an older update of a fresh platform. The spec says
the description "stays true", which it does; optionally add "(may be an earlier update of that platform; see history)".
The llms.txt bullet already covers agents (24 chars of headroom under the cap, so do not add there).

**CR-T219-6 (Nit)** `ui/static/views/queue.js:359-364` / `findEvidence`. If the standing row is older than the loaded
history page (50 rows), `findEvidence` returns null and the goal panel loses the evidence text and the card tag (it falls
back to `latest.goalEvidenceStatusId`, so no crash). This is the documented 18.13.8 risk; no action beyond awareness.

### Checked, no finding
- SQL injection / interpolation: none (all parameters bound; `platforms` via `in_`).
- Enum/value completeness: no new status values; `GoalStatus` handling unchanged.
- Repo style: file follows the module's conventions (PEP 695 generics, `Final`, docstrings citing the spec section,
  ruff-clean per the coder log).
- Out of scope, noted only: the 2 errors and the mypy/ruff items in `test_livetest_harness_*` belong to the live-test
  harness work, not T-219.

Graph stale (graphify-out not written by this review).

## Re-check (T-221 fixes)

Re-reviewed 2026-10-07 against the current working tree (`policy.py`, `status_service.py`, `mcp_server/server.py`,
the 18.13 doc change and the new tests). Report only.

Runs: `uv run pytest tests/test_policy.py tests/test_consensus.py tests/test_consensus_api.py tests/test_status_service.py
tests/test_webhook_delivery.py tests/test_llms_txt.py tests/test_mcp_tools.py -q` -> 688 passed (23 s);
`node --test tests/test_ui_js/*.test.mjs` -> 235 pass, 0 fail.

| Finding | Verdict | Evidence |
|---|---|---|
| CR-T219-1 (stale `disputed_root_ids` docstring) | CLOSED | `status_service.py` docstring now says the roots of `updates`, bounded by the caller incl. the agreeing-run rows. |
| CR-T219-2 (no query-count test) | CLOSED | `test_the_extra_query_runs_only_when_a_platform_needs_the_run` counts `row_number` statements via `before_cursor_execute`: 0 for own newest, 1 for foreign unverified, 0 for the other member's own newest. Would catch a dropped `if run_platforms` guard. |
| CR-T219-3 (no direct `_agreeing_run_rows` test) | CLOSED | `test_agreeing_run_rows_cap_per_platform_since_and_tie_order`: two platforms x 5 rows, a pre-`since` row each, three rows tied at the newest instant (cap lands inside the tie, id desc), an unrequested platform; asserts exact ids and order. Strong. |
| CR-T219-5 (MCP description) | CLOSED | `server.py` now says `goal_evidence_status_id (may be an earlier update of that platform; see history)`. |
| CR-T219-4, -6 (Nits) | Accepted, no action | |

### New code: `_ends_run`, disputed-root stop (policy.py)
Correct and consistent with the amended 18.13.2/18.13.3. `_ends_run` (disputed, `REJECTED`, `_candidate_shortfall`)
keeps the ending row in the run but nothing older is reached, so a corroborated `R` cannot stand across an honest
newer row that misses the goal (the SEC-T219-1 case). The ending rows classify non-`met`, so they never stand
themselves. `_platform_outcome` tracks `crossed_disputed_root` (seeded from the newest row, updated after each row is
tried, so a row never blocks itself) and blocks only non-own standing rows, preserving "own trust beats S2". The
`standing.user_id != reader_user_id` test matches `_classify`'s own-claim rule. No regression found.

Tests are strong: five targeted policy tests (shortfall at tolerance 2 % and 50 % over over-target / out-of-stock /
currency, rejected, disputed root with and without the dispute, newest on a disputed root), the INV-12 brute force still
passes with the new row-shape constraint, and a second brute force (`test_never_met_across_a_newer_non_meeting_row`)
asserts the converse safety property over disputed/rejected/shortfall/disputed-root histories at two tolerances, plus
the own-trust-only rule. Service-level `test_an_intermediate_shortfall_row_blocks_the_standing_row` covers the wired path.

### New findings
- **CR-T219-7 (Nit)** `policy.py` `_agreeing_run` / `_platform_outcome`: the run's stop rules live in two places
  (`_ends_run` inside `_agreeing_run`, the disputed-root crossing loop in `_platform_outcome`). Documented in both
  docstrings and covered by tests, so acceptable; a future change to one needs the other in mind.
- **CR-T219-8 (Nit)** `tests/test_consensus.py` (query-count test): reaches the engine through `world.sm.kw["bind"]`, a
  SQLAlchemy sessionmaker internal. Works today; prefer exposing the engine on the test `World` if that helper is touched.

### Verdict
APPROVE. All four requested findings CLOSED; 0 new High/Medium/Low, 2 Nit.
