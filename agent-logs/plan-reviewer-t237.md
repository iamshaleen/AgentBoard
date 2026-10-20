# plan-reviewer-t237 (plan reviewer, 2026-10-20)

Task: review `docs/PLAN_T237_recheck_wait.md` Revision 1 (planner log `agent-logs/architect-t237.md`). User directive:
"lets work on shortening the recheck wait".
Model: Opus 5.5 (`claude-opus-5-5`). Ran alone; no parallel agents.
Output: the section "## Plan review (plan-reviewer-t237)" appended to the plan, and this log. No other file edited.
No code, no commits, branches or pushes. compass*.md and the T-236 files were not touched.

## Verdict

**CHANGES REQUIRED** (RC-1..RC-6). Option (b) itself, the server clamp `min(observed_at, receipt)` with INV-15,
is approved in substance, and D2 (no lift) is right. After the fixes, a delta check of the changed sections is
enough; the plan does not need a second full review.

- RC-1 (P1): `/llms.txt` says validators "are asked together, about 2 minutes later" (`llms_txt.py:122`, pinned
  by `test_llms_txt.py:559`). `README.md:29` (120 s), `demo_agent/agent.py:33` and `demo_agent/README.md:12` say the
  same. The plan's D4 says nothing becomes false. The fix fits under the 13,623 cap. `/skill.md` has no timing text.
- RC-2 (P1): the 12 s slow-clock margin is for an honest publisher only. A liar sends `now + S` (clamped to `P`), so
  the margin is `R + λ + d_B` (about 6 to 8 s). Today a liar's margin is only `λ + d_B` (about 2 to 4 s), so the
  clamp improves the worst case. R1 and [U-2] need both cases, plus a boundary test and a T-3 input range that
  includes `e_A = +S` and whole-second stamps.
- RC-3 (P2): the clause "E-1 still covers the claim against the batch start" in the T-235 amendment block
  (`DESIGN_ADDENDUM.md:405-409`) is not in any U-item.
- RC-4 (P2): with R < S, a vote may carry a time before the claim's publish (but after the claim's look). The
  safety text and a guard test should say exactly that.
- RC-5 (P2): the roles header is wrong. The current `CLAUDE.md:37-38` says Haiku implements and Sonnet fixes.
- RC-6 (P3): the batch replay test now only covers legacy future-dated rows. It needs a realistic variant, and the
  D2 guard should run under both round markers. The coder re-measures the "12 failures" count.

Reviewer's views: confirm U-1 (extended), U-2 (corrected), U-3, U-4 and U-5 (add the legacy-row note). Q2: 5 s in
pilot30. For the production default I lean to 10 s, but it is the user's call.

## Brief vs repo

The brief says "the current CLAUDE.md says Haiku implements". That is true of the worktree's uncommitted
`CLAUDE.md:38`. The planner's note came from the older split. RC-5 records the correction.

## Skills and tools

- gstack `/plan-eng-review` (preamble ran: SESSION_KIND interactive, but I ran as a spawned reviewer with no
  user channel). I covered the scope challenge, architecture, code quality, tests and performance, with a `/cso`
  lens on timestamp trust in the architecture pass. I did not send interactive decision briefs, because U-1..U-5
  and Q1..Q5 are already the orchestrator's questions to the user, and my views are in the review section. The
  report destination was set by the caller (the plan section and this log), so I did not write a
  `## GSTACK REVIEW REPORT` heading. That is the skill's "report-back" mode.
- The preamble reported a gstack upgrade available (1.91.143.0 -> 1.91.157.0). The user can run `/gstack-upgrade`.
- graphify: `query "observed_at _check_observation consensus goal latest_by_platform" --budget 2500`. It was noisy
  (UI and test nodes, truncated at 63 of 344) and did not help, so I fell back to grep and read for every
  `observed_at` consumer in `src/` and every `VERIFICATION_RECHECK`/`CLOCK_SKEW` reference repo-wide.
  `graphify-out/cache/last_query_stamp` was restored with git, and `graphify-out/` is clean.

## Evidence read

`status_service.py` (`_request_hash` :274-292, `_max_observed_at` :322-337, `_check_observation` :340-363,
vote matching :530-550 and :676-705, `_rotate_after_publish` :825-890, `_publish_new` :1228-1410), `policy.py`
(:592, :620-640, :680-682, :936-966), `rotation/consensus.py` (:166-180, :647-649), `state_machine.py`
(:800-832), `config.py` (:115, :160-165, :509-557), `.env.example` :121-153, `pilot30.env`,
`llms_txt.py` :118-141, `skill_md.py` :66-74, `test_llms_txt.py` :530-566, `test_status_trust.py` :505-596,
`test_config.py` (names and lines), ADDENDUM §3.2 :398-422, §20.13 :3850-3857, :1535, :1633,
`SPECS_T115.md` mentions, `agent-logs/smoke-t235-scaling.md` :49-61. I re-derived the gain arithmetic (5v5:
6.9 + 6.5 + 30.0 + 7.5 = 50.9 s, so about 27 s after the change) and the adversarial and honest margins from the
plan's own table in 1.4.

## Not run

I did not re-run the planner's suite probe (12 failed / 3,716 passed). The coder re-measures it under RC-6.

## Graph

Graph stale: `docs/PLAN_T237_recheck_wait.md` (review section) and this log are new or changed. Only a
graphify-runner refreshes it.

## Re-review of Revision 2 (2026-10-20)

Opus 5.5; ran alone. Delta check against the plan text and the code. gstack `/plan-eng-review` (delta mode) and
the same `/cso` lens. No graphify query: the file and line targets were known, so I used grep and read.

**Verdict: APPROVED.** RC-1..RC-6 are applied. "### Re-review (revision 2)" is appended to the plan.

- I recomputed the margins at R = 5 and R = 10 from table 1.4.
  - Honest: 12.0/13.0/11.9/14.0 and 17.0/18.0/16.9/19.0.
  - Lying: 8.1/8.6/7.1/7.5 and 13.1/13.6/12.1/12.5.
  - Today, lying: 3.1/3.6/2.1/2.5.
  All match the plan. The T-2 boundaries s < 11 and s < 7 check out.
- Gain: 5v5 25.9 s (about 27), each run saves 25 s. Production saves 110 s per wait. E-2 is 1455 at the defaults
  and 128 in the pilot.
- Repo sweep for "2 minutes", "120 seconds", "(120 s" and "minutes later": every live text is covered except
  `tests/test_demo_agent.py:4, :225` (N-1, a comment and docstring) and `docs/FIX_PLAN.md:483` (N-2, historical).
  Both are P3 and go into WP-1 and WP-2 without another review.
- Correction to my own RC-6 note: `test_recheck_due_at` fails 4 ids, not 3. The plan is right.

Graph stale: the plan and this log changed. Only a graphify-runner refreshes it.
