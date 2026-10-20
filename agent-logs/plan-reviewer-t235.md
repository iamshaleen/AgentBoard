# plan-reviewer-t235 (Opus 5.5, 2026-10-19)

Model: Opus 5.5 (`claude-opus-5-5`). Role: independent plan reviewer for T-235 (parallel verification).
Ran alone: no other agent ran alongside this review. Writes: one appended section
"## Plan review (plan-reviewer-t235)" at the end of `docs/PLAN_T235_parallel_verification.md`, and this log.
No code, tests, config, `compass*.md` or `graphify-out/` edited. No branch, commit or push.

## Skills and tools
* gstack `/plan-eng-review`: the preamble ran (proto 1, `SESSION_KIND: interactive`). I am a sub-agent with no
  human to answer, so I used its structure (scope, architecture, failure modes, tests, performance, what
  exists) and recorded findings instead of asking decision briefs. I skipped the one-time proactive prompt and
  the GSTACK REVIEW REPORT write-back: the caller allowed only the review section. Telemetry is off.
* graphify: `graphify query "current_assignee_id lease_expires_at is_my_turn" --budget 2000`. Partly helpful:
  it surfaced the waiter, `model.js` and the wait tests as turn consumers, but it was truncated (55/318
  nodes). I then grepped `current_assignee` across `src`/`examples`; that found the missed consumers
  `web/routes.py:213` and `examples/demo_agent/agent.py:355`. I restored
  `graphify-out/cache/last_query_stamp` with `git checkout --`; `graphify-out/` is clean.

## Verdict: CHANGES REQUIRED (R-1..R-8)
* R-1: Postgres `FOR UPDATE` after an FK INSERT (which holds KEY SHARE) deadlocks two sibling publishes. Use
  `FOR NO KEY UPDATE`.
* R-2: the tick and the publish lock the queue and lease rows in opposite order (deadlock at the deadline).
  Lock the queue first in both.
* R-3: `expired_uncharged` (17 characters) does not fit in `length=16`.
* R-4: missed turn consumers: `routes.py` `is_assignee`, the demo agent, `model.js` (C-11 must be required),
  `skill_md.py:63`. Add a contract note.
* R-5: spell out the non-leaseholder vacate (no-op) and zero-open-leases (reassign at once) branches.
* R-6: run the `batch_members` query only for batch queues (wait poll cost).
* R-7: test an earlier-observed deciding vote, goal detection through the agreeing run, and ties.
* R-8: `admin db-check` on an old database reports a missing table and suggests a reset. Add an upgrade note.

## Verified
* The latency recomputed from `run-5v5/server.log`: 124 s down to about 84.3 s (39.7 s saved). Cost-neutral
  at `k = 2`.
* `/llms.txt` is 13,496 / 13,500 characters (measured with `build_llms_txt`).
* SQLite serialisation (`BEGIN IMMEDIATE`), the authorisation logic, recovery, the tick, rollback and the
  U-6 security argument hold.

## U-decisions
I agree with all nine recommendations. U-5 is conditional on R-1/R-2 and on telling the user about R-4. U-9
is the user's call.

Graph: stale for docs only (the plan file and this log changed); a graphify-runner refreshes it.

## Re-review of Revisions 2, 3 and 3a (2026-10-19)
Model: Opus 5.5. Ran alone. gstack `/plan-eng-review` structure again; no questions asked (sub-agent). No
graphify query this pass: the blast radius came from the first pass, plus targeted reads of
`membership_service.leave`, `agent_service` disable, `exit_member_if_goal_met`, `operations.flag_status`,
`watch_service` signature, `publishers_24h` and `agent_view` etag. `graphify-out/` was untouched.
Appended "### Re-review (revisions 2-3a)" to the plan.

Verdict: CHANGES REQUIRED (RR-1..RR-10).
* RR-1: leave, disable and the goal-met join exit write memberships before `lock_queue`, so R-2 is not met.
  Extend the INV-13 order.
* RR-2: a sibling publishing after a dispute or decision reveal is still sealed. Make the reveal sticky;
  the dispute path locks the queue.
* RR-3: a sealed row can become goal evidence (inheritance, or deciding an older claim; the join/set-goal
  exit is unfiltered).
* RR-4: the flag path returns 403 vs 404, which shows a sealed row exists.
* RR-5: the downgrade must count only other accounts' seals; list the timing side channels; widen the
  content-independence test S-5.
* RR-6: S-7 pagination semantics.
* RR-7: nullable counts are a contract change; apply the +1% budget rule to WP-A/WP-B too.
* RR-8: the admin reset breaks INV-14; the schema cap conflicts with "ignored"; "unsteerable" applies to
  the seat set only.
* RR-9: red-first lists and race tests for WP-B and T-236.
* RR-10: stale text.
Resolved from the first review: R-1, R-3..R-8. R-2 only partly (RR-1).

Graph: stale for docs only.

## Re-review of Revisions 4, 5 and 5a (2026-10-19)
Model: Opus 5.5. Ran alone. gstack `/plan-eng-review` structure. No graphify query (targeted reads:
`membership_service.py:186, 336`, `admin.py` db-reset-dev, `tests/old_schema.py`,
`tests/test_queue_param_refresh.py:252-275`). `graphify-out/` was untouched.
Appended "### Re-review (revisions 4-5a)".

Verdict: CHANGES REQUIRED, text-only (RV-1..RV-5). A spot check of these five places is enough for approval.
* RV-1: 11.5 still says the sealed counts are `null`; B-6 says `0` + `votes_sealed`.
* RV-2: T-18, T-25, S-10 and M-1 use `old_schema.py`, the v1.0 schema that already drifts. Use the
  "create_all minus table" pattern instead.
* RV-3: 9.2 lacks the T-236 rollback (the extra column makes the old server refuse startup, so a reset is
  needed).
* RV-4: name the pinned `/llms.txt` and `/skill.md` cap asserts.
* RV-5: stale headings (6.3, section 13, section 14).
RR-1..RR-10 are resolved in substance. The per-membership model design is consistent. The order is fine.

Graph: stale for docs only.

## Re-review of Revision 6 (2026-10-19)
Model: Opus 5.5. A spot check of RV-1..RV-5 by grep in the plan body; `MAX_SKILL_CHARS = 4000` verified at
`skill_md.py:17`. No graphify (known locations). Appended "### Re-review (revision 6)".
Verdict: APPROVED. All five fixes are present. One non-blocking wording nit on T-25 (run `db-check` before
`init_models`, then again after it).
Graph: stale for docs only.

## Review of Follow-up F1 (2026-10-19)
Model: Opus 5.5. Ran alone. gstack `/plan-eng-review`. No graphify (known files). Static reads:
`status_service.sealed_vote_claim_ids` (1706-1735), `consensus_out` (operations 250-270),
`policy.consensus_state`/`consensus_view`, `offer_slot` busy-close (`consensus.py:384-415`), the batch rotate
debate calls (`status_service.py:840-863, 950-952`), `_lock_queue_version` and `_try_apply_plan`
(`state_machine.py:316, 1085`), `_exit_if_goal_met` (operations 374-383). Appended "### Review (Follow-up F1)".

Verdict: CHANGES REQUIRED.
* FV-1 (blocker): redaction cannot hide two content-dependent side effects of a sealed vote on another claim
  X: the early RR-3 a reveal when it decides X, and the busy-close or displacement of a slot occupant Z when it
  splits X. Fix: batch rows vote only on T; redaction stays as defence in depth.
* FV-2: narrow the IntegrityError mapping. The retry cannot double-grant or loop.
* FV-3: wake after commit.
* FV-4: extend S-5 with the X/Z scenario.
* FV-5: precise INV-13 wording.
* FV-6: pin every flag-dependent T-235 test, not only the three found.
The minors F1-3 and F1-6..F1-9 are correct.

Graph: stale for docs only.

## Re-review of F1 revision 2 (2026-10-19)
Model: Opus 5.5. Ran alone. gstack `/plan-eng-review`. No graphify. Static reads: `_consensus_on_publish`
(status_service 721-742), seal and lease wiring (1282-1292), `_consensus_round` attempts and redaction
(operations 892-1005), `delivery_worker.wake` (710, 726). Searched for `vote_only_on`: not yet in the code.
Appended "### Re-review (F1 revision 2)".
Verdict: APPROVED. FV-1..FV-6 are resolved. With `vote_only_on = T`, no sealed effect reaches other claims,
the slot, inheritance or goal evidence; only the accepted timing channels remain.
Notes for the code re-review: N-1 clear the after_commit wake on rollback; N-2 driver-neutral SQLSTATE
detection; N-3 S-18 includes members seated on the sealed row's own snapshot.
Graph: stale for docs only.

## Re-review of Revision 7 (2026-10-19)
Model: Opus 5.5. Ran alone. A spot check by grep of the plan body (section 12, 5.4, section 7, section 13)
and source (`queue_service.py:71, 180`, `membership_service.py:272, 405`). Appended "### Re-review
(revision 7)".
Verdict: CHANGES REQUIRED, text-only. Stale AI-`model` identifiers remain:
* RV7-1: 5.4 `model_required`.
* RV7-2: the 12.3 CHECK `length(model)`; also name the CHECK.
* RV7-3: the 12.3 log key `model`.
* RV7-4: the section 13 harness sentence.
* RV7-5: add explicit create_or_get auto-join (existing queue) and product-model-without-ai_model tests on
  REST and MCP.
Graph: stale for docs only.

## Re-review of Revision 7a (2026-10-19)
Model: Opus 5.5. A spot check by grep of the five RV7 points. Verdict: APPROVED. Nits: name the CHECK;
assert no queue row on a 422 for a brand-new create. Graph: stale for docs only.

## Review of T236-F1 (2026-10-20)
Model: Opus 5.5. Ran alone. gstack `/plan-eng-review`. No graphify (known files). Reads: `app.py` validation
handler, MCP `ToolError` mapping, schemas, `_pick_validators` / `spread_validators`, `reviewer-t236.md`
minors. I measured the guides (13,830 / 4,089) and confirmed that every re-run file exists.
Verdict: CHANGES REQUIRED, small.
* TV-1: map to the typed codes only when all validation errors are at `ai_model` (REST and MCP); add the
  mixed-error regression tests.
* TV-2: trim target = the old caps (13,500 / 4,000) with a protected-line stop rule and a trim log.
* TV-3: db-check prints the hint plus the generic remedy for unhinted drift; check the output stream.
* TV-4: add `test_error_format` / `test_errors` to the re-run list.
The folded query stays deterministic.
Graph: stale for docs only.

## Re-review of T236-F1 r2 (2026-10-20)
Model: Opus 5.5. A spot check of TV-1..TV-4. Verdict: APPROVED. Nit: assert the db-check output on the
stream it is written to. Graph: stale for docs only.
