# architect-t235 (Opus 5.5, 2026-10-19)

Model: Opus 5.5 (`claude-opus-5-5`). Role: planning agent (architect) for T-235, "ship the parallel
verification now". Plan only: no code or test edits. Writes: `docs/PLAN_T235_parallel_verification.md`,
one `docs/INDEX.md` row (below T-234's), this log.

Ran alongside the T-234 coder. Independent: T-234 edits `mcp_server/server.py`, `tests/test_mcp_tools.py`
and docs; my writes are a new plan file, a new log and one INDEX row (INDEX.md is also touched by T-234; I
appended below its row with a single Edit and did not touch anything else). The plan names the shared files
(`DESIGN_ADDENDUM.md`, `CHANGES_vs_main.md`, `README.md`, `INDEX.md`) and sequences T-235 docs after T-234.

## Skills and tools
* gstack `/plan-eng-review`: preamble ran (`SESSION_KIND: interactive`, proto 1). I am a sub-agent with no
  human to answer, so I used its structure (scope, architecture, code quality, tests, performance, failure
  modes, not-in-scope, what exists, tasks, report table) and recorded the recommended options as decisions
  (D-A, D-B, U-5..U-7 recommendations) instead of asking. No outside voice; the Opus 5.5 plan reviewer is the
  independent check. Telemetry is off.
* graphify: `graphify query "rotation state_machine consensus verification lease assign_next" --budget 3000`.
  Helpful for orientation: it surfaced `_reassign`, `_plan_assigned`, `predict_next`, `guarded_queue_update`,
  `test_rotation_simulation.py`, `test_consensus.py`, the waiter tests and `operations.get_queue`. Truncated at
  88/750 nodes, and the graph is older than the T-234 working tree, so I verified everything by Read/grep on
  source (source wins). The query touched `graphify-out/cache/last_query_stamp`; restored with
  `git checkout --`. Nothing else under `graphify-out/` written.

## Key findings
* Serialisation cause: one lease slot per queue (`task_queues.current_assignee_id/lease_expires_at`,
  `models/queue.py:69-79`), `_pick_validator` `.limit(1)` (`state_machine.py:264-300`), and the verification
  publish returns the queue to IDLE with a new recheck delay (`status_service.py:747-758`).
* Run 20261018-mcp23-5v5: second verification costs 31.0 s gap + 8.6 s turn = 39.7 s of the 124 s.
* `create_all` runs before the drift check (`wiring.py:100-160`), so a new table needs no migration and no
  reset; new columns or a new `WorkerState` value would refuse startup on existing DBs. Hence D-A.
* Downtime recovery needs no change if the batch shares the queue's deadline (D-B).
* Hidden blocker found: `not_newer` (`status_service.py:308`) would reject about half of sibling publishes
  (earlier observation, later publish). The plan adds a batch floor (U-3) and a tie-safe
  `_latest_per_platform_rows`.
* Batch size `k = min(required - agree, majority - reject)` is provably cost-neutral (no outcome reachable with
  fewer votes); smoke profile `k = 2`.

## Decisions taken (recommended options, for the reviewer)
* D-A new `verification_leases` table; D-B one deadline per batch; batch of one = today's form; leases never
  cancelled; flag gates creation only; default on (U-5); no hiding (U-6); `k` = minimum (U-7).
* Not in scope: recheck delay, regular-turn parallelism, commit-reveal, un-skipping S1-S4, Postgres CI.

## Open
* User decisions U-1..U-9 (FR-7, FR-8, DR-9 text, §18.3.5 + INV-13, flag default, hiding, batch size, DR-10
  unchanged, paid smoke run).
* Plan review by Opus 5.5 (`/plan-eng-review`) pending.

Graph: no code changed by me; the new plan, the INDEX row and this log make the graph stale for docs only.

## Revision 2 (2026-10-19)

Trigger: plan review CHANGES REQUIRED (R-1..R-8, `## Plan review (plan-reviewer-t235)` in the plan) and the
coordinator's relay of the user's binding decisions: U-1..U-4, U-7, U-8 approved; U-5 on; U-9 yes (after the
root gate and code review); **U-6 changed to "Hide until round closes"**; a new model-field requirement.
Model: Opus 5.5. Ran alone (the T-234 coder had committed, `2596644`). Plan edits only.

* R-1..R-8 applied (plan section 15 maps each to its section): `FOR NO KEY UPDATE` via a `lock_queue` helper +
  dialect compile test; one lock order (queue, leases, seats, memberships) in INV-13; enum length 24; the turn
  readers in `web/routes.py:213`, the demo agent, `model.js` (C-11 now required) and `skill_md.py:63`; the two
  `_plan_assigned` edge branches; lease query only for batched queues with a query-count test; earlier-observing
  decider and tie tests; `admin db-check` upgrade note.
* WP-B (section 11): sealed rows in a new `sealed_updates` table (no drift); hidden from every account but the
  publisher on all faces; server-side logic unfiltered so a sealed contradicting claim still blocks a stale
  `met`; revealed in the same SAVEPOINT as decide / close / dispute / round end; webhooks deferred; flags on
  sealed rows 404. Own flag `CONSENSUS_SEAL_ROUNDS`.
* T-236 (section 12): `X-AgentBoard-Model` header, stored once in a new `agent_models` table, `vendor/model`
  grammar, `422 invalid_model`, `409 model_mismatch`; diversity only in the turn pick order, seating untouched;
  outcome-independence argument for gaming. Sequenced after T-235.
* Questions for the user: Q-H1..Q-H4, Q-M1..Q-M6, Q-D1 (section 14), each with a recommendation.
* Evidence reads this round: `security/identity.py`, `security/auth.py:330-380`, `models/agent.py`,
  `api/status.py`, `web/routes.py:175-216`, `webhooks/sender.py:680-705`, `flag_service.py`,
  `operations.py:1077-1102`, `examples/demo_agent/agent.py:350-358`. No graphify query this round (known
  files); nothing written under `graphify-out/`. Graph stale for docs only.

## Revision 3 (2026-10-19)

Trigger: the user's final answers to the Revision 2 questions, relayed by the coordinator (binding), plus a
follow-up decision "if model is mandatory, there will be no legacy members". Model: Opus 5.5. Plan edits only.

* Section 11 rewritten (WP-B): the claim stays visible; only rows published under a parallel lease are sealed,
  from every account but the publisher, with their votes and the derived agree/reject counts and vote lists;
  revealed in one commit when every lease of the batch is published, the batch ends (deadline via
  `sealed_until`, vacate, goal-met, empty batch) or the round is decided/closed/disputed. New finding: a
  sibling could read the other's answer through its own `goal_status` flipping, so reader-facing goal
  evaluation excludes sealed rows and downgrades `met` to `unverified` + `sealed_pending` while a seal is open
  (content-independent, so no leak, and no stale `met`); internal logic still uses all rows. Faces table
  re-checked; tests S-1..S-10 (S-5 pins content-independence). Flag renamed `CONSENSUS_SEAL_BATCHES`.
* Section 12 rewritten (T-236): no header; `model` on `create_queue`/`join_queue` (REST + MCP), optional in
  the schema, `422 model_required` / `422 invalid_model` while the agent has none, stored once, later values
  ignored (no comparison, no 409); vendor-then-model tiers with greedy spread in a batch; no unknown tier;
  INV-14 "every membership's holder agent has a model"; a missing model is a logged data error ranked as
  tier 2; dev upgrade note: pre-T-236 memberships leave and re-join, or reset; no compatibility code.
* Sections 3, 13, 14, 15, the header, INDEX row and report updated. Remaining questions: Q-R3-1 (console
  joins need `model`?), Q-R3-2 (MCP default listing budget 4,198/4,200 cannot fit the argument: trim, then
  raise), Q-R3-3 (a seal may last up to a long lease).
* Evidence reads: `api/schemas.py:185-215`, `api/queues.py:90-135`, `mcp_server/server.py` tool lists and
  descriptions, `tests/test_mcp_agent_view.py:40-42`. No graphify query; nothing under `graphify-out/`.

## Revision 3a (2026-10-19)

The user answered Q-R3-1..Q-R3-3 (binding, relayed by the coordinator): console create/join requires `model`
(INV-14 has no exception); MCP budgets (`tests/test_mcp_agent_view.py:40` and the raw caps in
`tests/test_mcp_tools.py`, T-234: 4,968 / 10,715) raised to the measured sizes plus about 1%, no trimming, each
with a comment; a sealed answer may stay hidden up to one lease on a miss. Recorded in sections 12 and 14;
section 14 closed; report says NO UNRESOLVED DECISIONS. Plan edits only; nothing under `graphify-out/`.

## Revision 4 (2026-10-19)

Trigger: re-review of Revisions 2-3a, CHANGES REQUIRED, RR-1..RR-10 (`### Re-review (revisions 2-3a)` in the
plan). Model: Opus 5.5. Plan edits only; nothing under `graphify-out/`.

* RR-1: INV-13 lock order now names every table (queue -> leases -> sealed_updates -> seats -> status_updates
  counters -> memberships); leave, agent disable (queues in id order), the join/set-goal goal-met exit and the
  dispute path lock the queue first; S-14.
* RR-2: sticky reveal per batch; seals written after a reveal are born revealed; dispute locks the queue;
  S-11, S-13 races.
* RR-3: any `_finalise` that uses a sealed vote reveals first; `_try_inherit` skipped for batch-lease rows;
  `exit_member_if_goal_met` uses the reader-facing evaluation; S-12.
* RR-4: flag seal check before `require_membership`; S-6 non-member case.
* RR-5: downgrade only for another account's seal; side channels listed as accepted (publishers_24h,
  sealed_pending/etag, rotation_version); `current_evaluators` stays the full batch until the reveal and the
  wait signature uses the reader-visible latest; S-5 byte-compares every face.
* RR-6: history reveal semantics defined; S-7 reworded. RR-7: counts stay `int` (0 while sealed) plus
  `votes_sealed`; K-rows; +1% budget rule for WP-A/WP-B. RR-8: ask order vs seat set wording; "ignored"
  means never parsed/stored/compared/logged; operator correction and the over-long later value raised as
  Q-R4-1/Q-R4-2 (product choices, not decided). RR-9: red-first sets for WP-B and T-236. RR-10: stale text.
* Recorded: WP-A must not ship without WP-B.

## Revision 5 (2026-10-19)

Trigger: the user's answers to Q-R4-1/Q-R4-2 (binding, relayed by the coordinator), which redesign T-236.
Model: Opus 5.5. Plan edits only; nothing under `graphify-out/`.

* Section 12 rewritten: model stored per queue membership in a side table `membership_models` (no agent,
  account or user storage); name only, `^[a-z0-9][a-z0-9._:-]{0,63}$` after trim and lower-case, `/` ->
  `invalid_model` `vendor_prefix`; required and validated on every create/join (REST, MCP, console), ignored
  on an existing membership; immutable for the membership's life, a rejoin starts a new life; INV-14 = every
  active membership has a model; no admin reset (leave and re-join under the cooldown); diversity tiers =
  different model name vs same, greedy spread in a batch; validator set unsteerable, ask order not;
  visible only to the membership's own account; exact spec in `/skill.md` and `/llms.txt` (trim, raise the
  cap only if needed, measured).
* Evidence read: `membership_service.py` rejoin reactivates the same row (lines 13-15, 271-334).
* Q-R4-1/Q-R4-2 closed. New Q-R5-1: side table (recommended; server starts, re-join works) vs NOT NULL
  column (drift refuses startup until reset).

## Revision 5a (2026-10-19)

Q-R5-1 closed by the orchestrator (consistent with the user's restated words): NOT NULL `memberships.model`
column instead of the side table, so the database enforces INV-14 ("every membership has a model"). Updated
12.2-12.6: rejoin replaces the column, no missing-model path in seating, factories/test helpers get a default
model, new M-6 known-upgrade hint in `schema_check.py` so the startup refusal and `admin db-check` say "reset
this dev database once" (no migration, no compatibility code), drift and NOT NULL tests; section 7 upgrade
note rewritten. Plan edits only; nothing under `graphify-out/`.

## Revision 6 (2026-10-19)

Text-only fixes from "Re-review (revisions 4-5a)": RV-1 sealed counts read 0 with `votes_sealed` in 11.5;
RV-2 T-18/T-25/S-10/M-1 and the T-236 drift tests use the `tests/test_queue_param_refresh.py:252-275`
"every table except the new one" pattern, `tests/old_schema.py` untouched; RV-3 T-236 revert needs the
one-time dev reset (9.2 item 4); RV-4 caps named: `tests/test_llms_txt.py:34, 530, 539, 548` (13,500) and
`MAX_SKILL_CHARS = 4000` at `web/skill_md.py:17`, asserted `tests/test_skill_md.py:64, 152`; RV-5 headings in
6.3, 13 and 14. Plan edits only; nothing under `graphify-out/`.

## Follow-up F1 (2026-10-19)

Trigger: code review CHANGES REQUIRED (`agent-logs/reviewer-t235.md`). Appended "## Follow-up F1 (code review)"
to the plan with F1-1..F1-10 (what, where, red-first verification) and a re-run list; F1 line under the status
lines. Decisions: B-1 fixed by redaction (drop the state pre-filter in `sealed_vote_claim_ids`; also mask a
`debated` label caused by a sealed vote), not by an early reveal, because a dispute of another claim can be
forced by a sibling plus a second account and would defeat the user's sealing rule; M-1 lock the queue first
unconditionally in `_try_apply_plan` plus `IntegrityError` -> `_LostGuard`; m-6 documented rather than
reordered. Flag-off check re-run by me (`CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false`,
12 core files): 3 failed / 509 passed, the 3 are flag-on tests reading flags from the environment; decision:
pin them, flag-off behaviour is right. No source or test edits; nothing under `graphify-out/`.

## Follow-up F1 revision 2 (2026-10-19)

Trigger: F1 review CHANGES REQUIRED (FV-1..FV-6). Appended "## Follow-up F1 revision 2" and a status line.
FV-1: a sealed batch row votes only on `T` (`_cast_votes` gets `vote_only_on`, set when the row is sealed),
redaction kept as defence in depth; tests S-15/S-16 rewritten, S-17 kept, S-18 new (two worlds byte-identical
incl. X decision, Z slot and reveal time); semantic change stated plainly and put to the user as Q-F1-1
(recommended yes). FV-2: convert only a unique violation on `verification_leases` at the grant flush, log
`rotation.grant_conflict`, re-raise others; argued no double grant / bounded retries; tests incl. FK raises.
FV-3: wake via a one-shot `after_commit` listener registered by `reveal_batch`. FV-4: S-5 includes S-18.
FV-5: INV-13 wording for multi-row writers. FV-6: pin flags on every flag-dependent T-235 test; flags-off
re-run includes `test_sealed_batches.py`. Plan edits only; nothing under `graphify-out/`.

## Q-F1-1 approved (2026-10-19)

The user approved Q-F1-1 (binding): with sealing on, a parallel batch answer votes only on its own claim `T`.
Recorded in the F1 revision 2 section and the status line; Q-F1-1 closed. Plan edits only.

## Revision 7 (2026-10-19, T-236 naming)

Trigger: the T-236 coder (Haiku) stopped on a name collision (`agent-logs/coder-t236.md`): MCP `create_queue`
already has `model` for the product identifier (`mcp_server/server.py:723-739`). User decision (binding): the
AI-model field is `ai_model` everywhere. Section 12 updated (arguments, REST bodies, console form,
`memberships.ai_model` NOT NULL, whoami/membership output, error details, logs, docs, tests); error codes
chosen: `ai_model_required` / `invalid_ai_model` (classes `AiModelRequired` / `InvalidAiModel`); product
`model` unchanged; REST/MCP parity kept. Coder findings folded in (`create_or_get` auto-join path,
`Membership(` built only at `membership_service.py:187` and `tests/factories.py:187`, `membership_out` and the
whoami path are own-account). Section 7 upgrade note and 9.2 item 4 renamed. Plan edits only.

## Revision 7a (2026-10-19)

Text-only re-review fixes: `ai_model` in the 5.4 T-236 red-first list, the 12.3 CHECK, the 12.3 audit-log key
and the section 13 harness line; two tests added to 12.6 (create_queue auto-join of an existing queue requires
and stores `ai_model`; brand + product `model` without `ai_model` -> `ai_model_required`, with it the product
`model` is untouched). Plan edits only.

## Follow-up T236-F1 (2026-10-20)

Trigger: T-236 code review CHANGES REQUIRED (`agent-logs/reviewer-t236.md`). Appended "## Follow-up T236-F1
(code review)" (T236-F1-1..9, what/where/verified, red-first) with a re-run list (targeted, root gate with
coverage, `uv lock --check`, live-test suite, zero-spend probe) and a status line. Decisions: `ai_model`
required in both schemas, regex in the description not as a pattern, validation errors mapped to the typed
codes; user decision recorded: ask order reliability first, model diversity within each stage (no code change,
docs fixed); `/llms.txt` and `/skill.md` capped at the measured size after trimming (no margin); Q-R3-1 moot (no
console form). Fixer: Sonnet 5.5. Plan edits only; nothing under `graphify-out/`.

## Follow-up T236-F1 revision 2 (2026-10-20)

TV-1..TV-4 from "Review (T236-F1)": typed `ai_model` codes only when every validation error is on `ai_model`
(REST and MCP; tests for mixed errors); trim targets 13,500 / 4,000 with protected lines and a per-trim log,
raise only the remainder at the measured size; `db-check` prints both the reset hint and the generic remedy on
mixed drift; `test_error_format.py` and `test_errors.py` added to the re-run. Plan edits only.
