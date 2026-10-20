# architect-t237 (planning agent, 2026-10-20)

Task: T-237, user directive "lets work on shortening the recheck wait". Plan only, no code or test edits.
Model: Opus 5.5 (`claude-opus-5-5`). Ran alone (no parallel agents).
Deliverables: `docs/PLAN_T237_recheck_wait.md` (Revision 1, for plan review), a row in `docs/INDEX.md`, this log.

## Skills and tools

- gstack `/plan-eng-review`: loaded for the plan's structure (scope challenge, architecture, edge cases, tests,
  failure modes; section 9 of the plan). I did not run its interactive review workflow or write a GSTACK REVIEW
  REPORT: that verdict belongs to the separate plan reviewer.
- graphify: `query "VERIFICATION_RECHECK_SECONDS CLOCK_SKEW_SECONDS observed_at not_newer"` (oriented me to
  `status_service`, `policy.recheck_due_at`, `config.Settings`, the test files; noisy) and `explain
  "_check_observation()"` (one caller, `_publish_new`; useful for the blast radius). The graph is from 2026-10-17,
  so line numbers were stale; every citation was re-read in source. Fell back to grep for the full list of uses.
  `graphify-out/cache/last_query_stamp` restored with git after each query; `graphify-out/` is clean.

## Evidence gathered

- The wait is E-1 (`config.py:512-517`): a fast publisher's future `observed_at` is stored as sent
  (`status_service.py:1296`) and becomes the `not_newer` floor (:362); the verification turn waits
  `min(interval, R)` (`policy.py:680-682`).
- Finding: E-1 only covers a fast publisher against a correct validator, not fast publisher plus slow validator
  (worst case needs R > 2S).
- Run data (status-history.json, server.log of the four T-235 runs): the wait is exactly R + 0.0-0.3 s; publisher
  look-to-publish 3.9-6.5 s; validator assignment-to-look 2.1-4.3 s; agents stamp at second resolution.
- `consensus.recheck_timedelta` has no callers (dead).
- Blast radius measured with two scratch pytest plugins (scratchpad `probe/`, no repo file touched): default R = 5
  plus E-1 off, then plus the clamp. Full suite on the T-236 tree: 12 failed / 3,716 passed / 17 skipped in both;
  the 12 are listed in plan 4.2. The clamp fired in 4 existing publishes and broke nothing.

## Decision

Recommended option (b): store `min(observed_at, receipt time)` (INV-15), retire E-1 and W-1, recheck 120 -> 5 s
(production and `pilot30.env`), keep `CLOCK_SKEW_SECONDS` and all four `stale_observation` rules. No contract text
change (both agent guides at their caps stay as they are). Rejected: (a) NTP + S = R = 5 (pushes the risk onto every
agent clock), (c) recheck 0 with DR-9 relaxed (lets a vote predate the claim), lifting slow observations (same
replay hole), server-stamped `observed_at`, adaptive recheck.

Expected gain: 25 s per detection in the test profile (5v5 52 -> about 27 s), 115 s per verification wait with the
production defaults. Cost of the option: a validator's slow-clock margin drops to about R + look time (about 12 s in
the runs).

## Not done / for others

- Invariant changes U-1..U-5 and questions Q1..Q5 need the user (plan section 8).
- Files shared with the uncommitted T-236 are listed in plan 7.3.
- Roles: Revision 1 wrongly said `CLAUDE.md` maps implementation to Sonnet 5.5; corrected in Revision 2 (RC-5).
- Graph stale: new `docs/PLAN_T237_recheck_wait.md`, edited `docs/INDEX.md`, this log. Only a graphify-runner
  refreshes it.
- No commits, branches or pushes.

## Revision 2 (2026-10-20, after plan-reviewer-t237: CHANGES REQUIRED)

Model: Opus 5.5. Plan edits only (`docs/PLAN_T237_recheck_wait.md`, the `docs/INDEX.md` row, this log); the review
section at the end of the plan is kept verbatim. gstack `/plan-eng-review` structure as before; no new graphify query
(the cited lines were re-read directly: `llms_txt.py:119-124`, `test_llms_txt.py:553-565`, `README.md:29`,
`demo_agent/agent.py:31-35`, `demo_agent/README.md:10-13`, `DESIGN_ADDENDUM.md:403-410`, `CLAUDE.md:36-38`).

User decisions folded in (binding, relayed by the coordinator): U-1..U-5 confirmed with the reviewer's edits;
recheck 10 s production, 5 s `pilot30.env`; smoke run approved after the code review; README numbers from that run;
T-236 stays uncommitted (plan 7.1 step 0 saves its diff for review separation).

Review fixes:
- RC-1: C-4 changes `llms_txt.py:122` "about 2 minutes later" -> "a few seconds later" (-2 characters, cap 13,623
  holds); C-5 `demo_agent/agent.py:33`; README.md:29 and demo README:12 in WP-2; T-5 updates `test_llms_txt.py:559`
  and asserts the old phrase is gone. `/skill.md` unchanged. Overlap list 7.3 extended.
- RC-2: margin table for both publisher cases, today vs T-237 at 5 s pilot / 10 s prod, from the run data: honest
  12.0-14.0 s pilot, 16.9-19.0 s prod; liar 7.1-8.6 s pilot, 12.1-13.6 s prod; today's liar case 2.1-3.6 s. New
  boundary test (s = 6.999 / 7). T-3 draws `e_A` up to +S and truncates to whole seconds.
- RC-3: U-1 (i) replaces the T-235 "E-1 still covers..." clause at ADDENDUM :405-409.
- RC-4: 2.2 and U-2 state that a vote is newer than the claim's stored observation, not its publish; guard test
  (vote at P - 1 after a look at P - 4 is accepted), both flows.
- RC-5: roles from `CLAUDE.md:37-38`: coder Haiku 5.5, fixer Sonnet 5.5, reviewers Opus 5.5.
- RC-6: realistic batch replay test; legacy docstring on the old test; the coder re-measures the failing set after
  C-2 alone (probe: 12 test ids in 8 functions; `test_recheck_due_at` is 4 ids, not 3).
- Gain recomputed for 10 s production: 110 s per wait (serial k = 6: 660 s, marked estimated); E-2 message 1455.
- Advisories taken: freshness benefit sentence, historical 2-minute mentions recorded as history in §21.8, superseding
  gstack learning after landing, `[estimated]` marks.

Graph stale (plan, INDEX, log changed).

## Follow-up T237-F1 (2026-10-20): README numbers and doc nits

Model: Opus 5.5. Plan edits only: appended "## Follow-up T237-F1" to `docs/PLAN_T237_recheck_wait.md` and a status
line at its top. gstack: `/plan-eng-review` structure; the fixer is told to use `/document-release`. No graphify query
(known files; read directly).

Evidence: `agent-logs/reviewer-t237.md` (findings 1-5, 7), `agent-logs/smoke-t237-5v5.md`, `agent-logs/smoke-t235-*.md`.
I recomputed every README number from `run-*/metrics.json` of `20261019-t235-scaling` and `20261020-t237-5v5` (token
sums, costs, calls, visits, detection) and read the shares from both `metrics.md` files. Claude Code 2.1.165 is
recorded in all session JSONL files of the five run folders. The cost-per-agent chart still draws the black tick.
Reveal reasons in code are decided/closed/disputed (`consensus.py:635-644`), so README :29 misses "closed".
`ai_model` rules from `policy.parse_ai_model` (:151-175).

Recommended README presentation (Q-F1, option A): the 2026-10-19 series as the main tables, a labelled 5 s row for
2026-10-20, the 2026-10-16 series as one "Earlier series" paragraph with its predictions and links. Nits: M-24 row,
SPECS_T115 :347/:390/:394 notes, blank line before CHANGES §15, `[estimated]` placement, demo README wrap.
Verification: number script, link/image check, quickstart run against a fresh server, demo timing.

Graph stale (plan and log changed).

Q-F1 closed (2026-10-20, binding, relayed by the coordinator): option A. Recorded in T237-F1 (F1-1 heading, F1-5) and
the plan's status line. Plan edits only; graph stale.
