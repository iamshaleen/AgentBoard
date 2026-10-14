# T-226 merge review (origin/main into t226-member-cost)

Reviewer: Sonnet 5.5 (gstack `review` + `cso` lens on the trust model), review only, no source edits.
Scope: the staged merge result in `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard-t226` (not committed).
Sides: ours = 364b487 + bae915e + 8684d5f; theirs = origin/main (d5001ce consensus INV-12 / §18.13, live-test harness work).

## Verdict: REQUEST CHANGES (one P2 behaviour bug introduced by the combination; everything else is P3 or confirmed fine)

The policy merge itself is correct and keeps both behaviours. The P2 is in the interaction between main's look-back and our
join / set-goal exit, outside `policy.py`. It is a small fix (below). No P0/P1.

## Evidence run

- `uv run pytest -q -p no:cacheprovider tests/test_policy.py tests/test_consensus.py tests/test_consensus_api.py tests/test_goal_met_exit.py tests/test_webhook_delivery.py tests/test_livetest_seed.py tests/test_livetest_harness_app.py tests/test_llms_txt.py tests/test_mcp_tools.py`: 743 passed, 4 skipped.
- `uv run mypy src`: Success, 91 source files. `ruff check` and `ruff format --check` on src/tests/examples: clean. `node --test tests/test_ui_js/*.test.mjs`: 235 pass.
- Full root suite: not re-run by me (the merger reports 3466 passed, 21 skipped); the focused set above and the node suite were.
- Static read of every call site, plus two throwaway probes (deleted afterwards): a brute-force over the policy and a DB-level reproduction of the P2.

## Findings

### P2 (confidence 8/10) src/agentboard/services/status_service.py:1395 + src/agentboard/services/membership_service.py:492-498: join / set-goal exit can remove OTHER members on an older "standing" row that their own evaluation says is not met

`exit_member_if_goal_met` (our T-220) takes the caller's evidence from `_goal_met_evidence`, which now goes through main's look-back, so
the evidence can be an OLDER corroborated row of the agreeing run when a newer agreeing row is still unverified (INV-12). It then calls
`membership_service.exit_goal_met(update=<that older row>)`, which is set-based: every active member whose goal the older row meets
(`policy.goal_met_filter`) leaves with `left_reason='goal_met'`, `goal_met_status_id=<older row>`. Before the merge the evidence was always
the newest row, so the set was consistent with each member's own evaluation. Now it is not.

Reproduced at DB level (temporary test, removed): old corroborated row 15100, newer unverified agreeing row 15400 (+1.99%), member A target 20000,
member B target 15200 (B's own `evaluate_goal` reads `not_met`, evidence = the 15400 row). `exit_member_if_goal_met(A)` returns True and ALSO
sets B inactive, `left_reason=goal_met`, `goal_met_status_id=<15100 row>`. B is then told "goal met" and told to stop while the newest
price is above its target; its `get_latest_status` (include_goal_met_left) reads `not_met`. Impact: a wrong stop signal to a
bystander, bounded by the corroboration tolerance (default 2%) and by main's rule that the newer row agrees with the standing one, but a trust-model inconsistency (the
asymmetry rule "never act on a claim the reader's own evaluation does not call met" is violated for B). Reachability through the live
publish path is narrower (an agreeing claim normally inherits corroboration at publish), so I reproduced it from DB state, not through the API.

Fix (smallest): the join / set-goal path should exit only the caller. Add an optional `membership_ids: Collection[str] | None = None`
to `membership_service.exit_goal_met` (adds `Membership.id.in_(membership_ids)` to the select) and pass `[membership.id]` from
`exit_member_if_goal_met`. Other members already left at publish time on the corroborating update, so nothing is lost. Add a test in
`tests/test_goal_met_exit.py`: older corroborated row + newer unverified agreeing row above B's target; A joins; assert B stays active.
(Alternative: only allow the set-based exit when `evidence.id` is the platform's newest row.)

### P3 src/agentboard/policy.py (no change needed): policy merge verified

1. Combined structure (policy.py:754-910): `_ends_run`, `_agreeing_run`, `needs_agreeing_run`, `_platform_outcome`, and `evaluate_goal` are main's, with
   `count_own_claims` threaded through. Compared with main's version (`git diff 364b487 origin/main`): only the flag was added.
2. Every call site passes the right flag and settings:
   - `_platform_outcome`: both `_classify` calls get `count_own_claims`; the disputed-root exemption is
     `not (crossed and (standing.user_id != reader or not count_own_claims))`. With the flag False no row is exempt (a MET row is then always
     quorum-trusted), with True only the reader's own rows are (main's SEC-T219-2 behaviour exactly). Correct.
   - `needs_agreeing_run` (service, status_service.py:1301): gets `count_own_claims`, so an own newest claim (UNVERIFIED when excluded)
     triggers loading the run, the same classification the evaluation will use.
   - `policy.evaluate_goal` (status_service.py:1319) gets `settings` and the flag. `_goal_met_evidence` is the only caller with False. REST
     `get_latest_status` (now passes `settings=get_settings()`, same value as the default), the webhook worker (delivery_worker.py:284) and
     watch_service.py:393 keep True (recipient view, §18.13/§19.4), which is intended.
3. Brute force (my own, not in the suite): the pairwise/triple histories of `TestNoMetAcrossAShortfall` re-run with `count_own_claims=False`,
   tolerance 50, roots {} and {"R"}: 14,844 MET results, 0 violations of "evidence is corroborated, undisputed, not on a disputed root, and no
   newer row in the history is disputed / rejected / out of stock / over target / on a disputed root". So with the flag False the exit can never
   fire on an own claim, and the look-back never crosses a disputed root, a shortfall or a rejection.
4. Does the goal-met exit fire when it should? Yes, and slightly more than before the merge: a newest own or foreign unverified agreeing
   row no longer hides an older corroborated row, so a joiner whose newest row is unverified now exits on the older corroborated evidence
   (INV-12). That is the intended consequence of main's rule; it is also the source of the P2 above.
5. The four `TestCountOwnClaims` tests (test_policy.py:1656-1727) do exercise the right paths: older own unverified row stands only with the flag
   (look-back); newest own unverified is not MET without the flag; `needs_agreeing_run` follows the flag; own corroborated row is carried across
   a disputed root only with the flag True and not with False (plus the control that a corroborated own row still stands without a disputed root).
   Gap (P3): `TestNoMetAcrossAShortfall` still runs only with the default `count_own_claims=True`. Suggest parametrising it over the flag and
   adding, for False, the assertion `evidence.verification == CORROBORATED and not rests_on_disputed_root(evidence, roots)` (my probe above is the
   body). Also no service-level test for `exit_member_if_goal_met` with a newest-unverified / older-corroborated pair (the P2 test would cover it).

### P3 tests/test_consensus_api.py:273 and tests/test_webhook_delivery.py:1431: the two adaptations are faithful, one comment is slightly wrong

- Webhook test: only `is True` -> `== "Y"`. The test still proves that the recipient goal holds through a non-deciding agree vote (status met,
  evidence id = the proposal). Format-only. Fine.
- Consensus API test: REST keeps `is True` (now `reached=True`), MCP is `"Y"`; status, evidence id and parity between REST and MCP are
  still asserted. One real weakening: the old loop asserted `alice_status not in latest_by_platform` for BOTH surfaces, the new code checks
  REST only and the comment says the MCP view "has no latest_by_platform". `agent_view.latest_status` (agent_view.py:213-215) does emit
  `latest_by_platform` (the OTHER platforms' cards) when there are any. The proof that matters (evidence is an earlier update, not the
  platform's newest card) is still carried by REST, so the test is not hollow. Optional tightening:
  `assert alice_status not in [s["id"] for s in latest_mcp.get("latest_by_platform", [])]`, and fix the comment to "the MCP view lists only the other platforms".
  (The merger log repeats the inaccurate "has no latest_by_platform".)

### P3 tests/test_livetest_harness_app.py: the 4 skips are all the T-222 surface, not a server bug; a one-line harness config fixes only one of them

I removed the skip markers in a throwaway copy. All four error at the `stack` fixture with
`ToolError: the AgentBoard server lacks tools the agents need: ['get_queue', 'get_status_history']`: `harness/tools.py:261` connects to bare `/mcp`,
which now lists only the 6 core tools (server.py `CORE_TOOL_NAMES`). Server behaviour is as designed (§19.10, D10).
With `X-AgentBoard-Tools: all` added to the harness MCP headers (equivalent to `/mcp?tools=all`) in the throwaway copy:
- `test_the_prompt_publish_whitelist_matches_the_real_publish_status_schema` (main's) PASSES. So this one is fixed by the trivial config.
- `test_the_model_sees_the_real_tool_surface_...` still fails: `len(TOOL_NAMES) == 17` is now 18 (`wait_for_change`).
- `test_a_verification_turn_is_dispatched_and_answered` and `test_the_real_servers_status_results_count_as_observations` still fail with
  `StopIteration` (no holder dispatched): `harness/probe.py:135` tests `worker.get("is_my_turn") is not True` (now `"Y"`), and probe.py:220/223/246 read `price_minor` / boolean `goal_reached` (now decimal `price`, `"Y"/"N"`).
So the harness needs a real T-223 adaptation (Y/N, decimal prices, tool count, the tools header), not only the header. Skips with that reason are
honest. Harness is out of scope by user decision; no change requested. Note for the T-223 PR: also cover main's new `is_my_turn`/`price_minor` readers in `harness/tools.py`.

### P3 examples/live_test/seed.py + tests/test_livetest_seed.py: confirmed fine

- `--agents N` (shared layout, 1..12, default 4) and `--ab-per-product` / `--cohorts` (split layout) coexist; combining `--agents` with
  `--ab-per-product` is exclusive both in `amain` (argparse exit 2, "exclusive") and in `run_seed` (`_resolve_layout` raises `SeedError`); both covered by
  `test_agents_flag_and_ab_per_product_are_exclusive` and main's `--agents` block (7 tests), plus our split-layout tests. All pass.
- Secrets JSON shape unchanged: top level `base_url, store_url, layout, ab_per_product, group_sizes, cohorts, seeded_at, agents[], queues{slug: id}`; each
  agent `label, email, agent_name, api_key, user_id, products[], cohort`. `run_pilot.sh` reads exactly `.agents[].label|.api_key|.products` and
  `.queues[$slug]` (lines 39, 152, 171, 177, 251) and seeds with `--ab-per-product "$AB"` (line 152); lib.sh:39 reads `.agents[].label|.api_key`. All present.
  `AGENT_COUNT` has no remaining references (grep clean).
- Minor: `MAX_AB_AGENTS = 12` caps `--agents` only; `--ab-per-product` goes to 50 per product. Intended (different layouts), worth one sentence in the seed `--help` if the pilot runbook mentions N=30.

### P3 src/agentboard/web/llms_txt.py: 13,495 / 13,500, nothing pinned dropped

`len(LLMS_TXT) == 13495`. Main's semantic is present in the `met` bullet: "either corroborated (validator quorum or inheritance) or your own; newer
agreeing updates keep it as goal_evidence_status_id. The ONLY status to act on." Main's pinned phrase and the "old wording gone" check pass
(`test_met_keeps_evidence_under_agreeing_updates`); the cap test passes; all 7 trims are wording-only (no error code, header or limit number changed;
"Default limits (operators may change)" is a little terse but pinned tests pass). `get_latest_status` in server.py: ours kept (with `since`);
main's description sentence "goal_evidence_status_id (may be an earlier update ...)" is intentionally absent from the MCP description (tools budget
4,200 chars) and lives in `/llms.txt` and in `agent_view.latest_status` (which returns `goal_evidence_status_id` when it differs from the update id). Acceptable.

### P3 agent-logs/tasks.md note: wording is off by one

IDs duplicated between the two series are T-212..T-226, not T-212..T-225: origin/main also has a T-226 ("T-224 review follow-ups ...", tasks.md:133),
and main's last new ID is T-227. The implementer already tagged the T-226 row "(local series)" correctly (15 rows, T-212..T-226, lines 103-117); only the
note text (tasks.md:18) is wrong. Correct text:

> Task IDs T-212..T-226 were used twice: by the remote session of 2026-10-07 (merged to main via PR #2) and by the local session of 2026-10-09..14 (this PR). Rows from the local series carry "(local series)" in the Task column.

Also: references to "T-226" elsewhere that mean main's review-follow-up task are now ambiguous with ours (our reviews are named `T226-WP-*`); leave, but be careful when citing.

### P3 docs/DESIGN_ADDENDUM.md: numbering fine, two text drifts

Main's §18.13 and our §19 do not collide (18.13 sits before §19; no TOC). Drift after the merge: (a) §19.1 and §19.3 still say the exit fires when the
"newest fresh update of a platform" is corroborated; with the look-back the join / set-goal evidence may be an older corroborated row of the agreeing
run (§18.13). Add one clause, and record the P2 fix (caller-only exit) in §19.3. (b) §18.13.3 does not mention the `count_own_claims` parameter
(`needs_agreeing_run` / `_platform_outcome`); one sentence pointing to §19.1.

### Nothing to report

- `operations.py`: single hunk, `settings=get_settings()` on `get_latest_status`. Fine.
- UI: `model.js` `evidenceCardId` and `queue.js` (main) merge cleanly with our files; `model.test.mjs` imports it; node suite 235/235.
- No conflict markers anywhere outside `.git` and `graphify-out` (grep). Graph is stale as the merger logged; I did not run `graphify update`
  (one read-only `graphify query` touched `graphify-out/cache/last_query_stamp`; I restored it from the index).
- Learnings: none new beyond the findings above.

## Summary table

| # | Sev | Where | What | Fix |
|---|-----|-------|------|-----|
| 1 | P2 | status_service.py:1395, membership_service.py:492 | join / set-goal exit evicts other members on an older standing row | exit only the caller (`membership_ids` filter) + test |
| 2 | P3 | tests/test_policy.py (TestNoMetAcrossAShortfall) | brute force never runs `count_own_claims=False` | parametrise, assert corroborated evidence |
| 3 | P3 | tests/test_consensus_api.py:273 | MCP `latest_by_platform` not checked, comment inaccurate | `.get("latest_by_platform", [])` assertion, fix comment |
| 4 | P3 | agent-logs/tasks.md:18 | note says T-212..T-225 | say T-212..T-226 |
| 5 | P3 | docs/DESIGN_ADDENDUM.md §19.1/§19.3/§18.13.3 | text predates look-back + flag | one clause each |
| 6 | info | tests/test_livetest_harness_app.py | 4 skips are T-222 surface; header fixes 1 of 4 | T-223 PR |

---

# Re-review (after the implementer's "Review fixes")

## Verdict: APPROVE (no remaining P0-P2; one cosmetic P3 below)

Evidence:
- `uv run pytest -q -p no:cacheprovider` on tests/test_policy.py, test_consensus.py, test_consensus_api.py, test_goal_met_exit.py, test_webhook_delivery.py, test_livetest_seed.py, test_livetest_harness_app.py, test_llms_txt.py, test_mcp_tools.py, test_status_service.py: 815 passed, 4 skipped (the same 4 T-222 harness skips). tests/test_membership.py + test_membership_accounts.py: 55 passed.
- `uv run mypy src`: Success, 91 files. `ruff check` and `ruff format --check` on src/tests/examples: clean.
- Re-ran my original DB-state reproduction (corroborated 15100, newer unverified agreeing 15400, A target 20000 joins, bystander B target 15200), as a throwaway test, now deleted: `exit_member_if_goal_met(A)` returns True, A leaves, B stays active. The P2 is fixed.

Checks:
1. P2 fix: `exit_goal_met(..., membership_ids: Collection[str] | None = None)` adds `Membership.id.in_(...)` only when given; None keeps the whole set. Every caller: `status_service._goal_met_exits` (status_service.py:1240, publish path) passes nothing = whole set, correct (the update is the one just corroborated); `exit_member_if_goal_met` (status_service.py:1395, join / set-goal) passes `[membership_id]`. These are the only two production callers (grep); the rest are tests. The `pragma: no cover` guard `membership_id not in left` stays sound: the caller's evaluation said MET, so it matches `goal_met_filter(evidence)`.
2. New tests are right: `test_join_exit_leaves_only_the_joining_member_on_an_older_standing_row` asserts A exits on the older row (`goal_met_status_id == older`), B stays with `left_reason`/`goal_met_status_id` None; `test_publish_path_exit_still_takes_every_member_the_update_meets` is a proper control (both leave with no filter). The fixture `_older_standing_row` builds the same state as my reproduction.
3. `TestNoMetAcrossAShortfall` is parametrised over `count_own_claims`; for False it asserts the evidence is never an own uncorroborated row and never crosses a disputed root (`assert count_own_claims and evidence.user_id == "reader"` would fail otherwise), with a lower met-count floor (>100) so it is not vacuous.
4. test_consensus_api.py:326 now checks `latest_mcp.get("latest_by_platform", [])`; the MCP evidence parity asserts remain.
5. agent-logs/tasks.md:18 now says T-212..T-226. DESIGN_ADDENDUM: §18.13.3 describes `count_own_claims`, §19.1 says the join exit may rest on an older row of the agreeing run for the caller alone, §19.3 documents the caller-only filter and that publish keeps the set-based exit.

Remaining (P3, optional): none blocking. If the orchestrator wants belt and braces, the existing `test_set_goal_to_a_met_goal_leaves` and `test_join_with_a_goal_already_met_leaves_at_once_without_a_miss` (caller-only now) still pass unchanged, so no behaviour regression for the single-member case. The full root suite was not re-run by me (the merger reports 3466 passed before the review fixes); the focused set above covers every file the fixes touched.
