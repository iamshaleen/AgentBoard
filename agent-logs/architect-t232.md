# architect-t232 (Opus 5.5), 2026-10-17

Task: plan the README rewrite (T-232). Output: `docs/PLAN_T232_readme_rewrite.md`, INDEX row.
No README written, no commit, no branch, no push.

## Skills
* gstack `/document-generate`: preamble ran (SESSION_KIND interactive, but no human in a sub-agent;
  scope question skipped, scope fixed by the orchestrator: README rewrite). Used its research phase
  (read README, config, entry points, tests) and Diataxis split (README = tutorial-ish Quickstart,
  how-to for console/agents, explanation for "How it works", reference via links).
* gstack `/plan-eng-review`: used for the plan structure (scope challenge, reality rows, test
  diagram, Implementation Tasks, GSTACK REVIEW REPORT), recommended options auto-taken; two items
  left to the user (U1, U2).
* `claude-api` skill: confirmed Haiku 5.5 list price ($0.10 / $0.50 per MTok; $0.50 / $2.50
  above 100K), matching `report.py` `PRICES`.
* `dataviz`: not loaded here (no chart drawn); the plan tells the coder to load it before the
  chart edit.

## graphify
* `graphify query "report.py price_session PRICES compare.py cost" --budget 1500`: helped, pointed
  at `report.py`, `cost_fields`, `metrics()`, `call_totals_json`. It touched
  `graphify-out/cache/last_query_stamp`; restored with `git checkout --`. After that I used direct
  reads/greps on known files (to avoid more stamp writes). No other write to `graphify-out/`.
  Graph will be stale once T-232 lands (README, compare.py, diagram).

## What I verified (details and evidence in the plan, section 2)
* Recomputed every run's cost from `metrics.json` token counts at the list rates: matches
  `cost_usd_total` in all 8 arms. Re-ran `report.py` on the raw logs (`RUN_FOLDER`): all four
  `metrics.json` identical. Largest prompt 58,852 tokens, so the >100K tier never applied.
* Regenerated `compare.py` outputs in a scratch copy: identical with raw logs; without raw logs the
  charts are identical but `metrics.csv`/`metrics.md` boundary columns change (I5).
* Started a scratch server (port 8765, scratch `.env`): healthz 200, signup returns the key,
  `/skill.md` 3,714 chars with `X-Skill-Version`, MCP probes in both eras. Found that `ping`,
  `resources/list`, `prompts/list`, `resources/templates/list` answer without a key in addition
  to the documented `initialize`, `server/discover`, `tools/list` (I3). Server stopped by task id.
* Architecture diagram: no branch-relative legend; components still accurate after T-230/T-231;
  layout has overlapping labels and an old "HEAD 87c98fa" comment, so the plan regenerates it.

## Issues reported to the orchestrator
I1 harness bug (3 independent agents stopped early), I2 post-hoc boundary rule, I3 `/llms.txt`
open-method list incomplete, I4 runbook schedule differs from the scaling runs, I5 `metrics.md`
needs the uncommitted raw logs to regenerate, I6 one harmless publish error in 8v8.

No durable learnings logged beyond the above (the pricing misprice is already in memory).

## Revision 2 (user decisions U1, U2), 2026-10-17
* U1 recorded as binding: README `### Limits of these tests` states I1 and I2 in one or two plain
  sentences. Verified the "savings are if anything conservative" claim before planning it: the
  three early-stopped agents cost $0.0255 / $0.0141 / $0.0277 against $0.0483-0.0584 for every
  full-length independent agent in the same runs, so the independent totals are low and
  AgentBoard's share is overstated (scratch estimate 34.9% -> ~31%, 15.4% -> ~14%, 12.7% -> ~12%;
  not for the README). New fact row R10.
* U2 recorded as binding: README lists the keyless MCP methods per era exactly as probed (F12),
  says they return no board data and every tool call needs the key. `/llms.txt` kept out of T-232:
  the email-on text measures 13,496 of the 13,500-character cap (`tests/test_llms_txt.py:34`,
  pins at 539/548), adding the four methods costs ~90 characters, and `_OPEN_MCP`
  (`test_llms_txt.py:282`) plus DESIGN_ADDENDUM §7.0 would change too: an agent-contract decision,
  follow-up F1.
* Plan edits: revision line, D7, section 1 items 5 and 8, F12, R7, R10, verification step 6b,
  section 7, I3, F1, tasks and review report (now NO UNRESOLVED DECISIONS).

## Revision 3 (plan review CHANGES REQUIRED, 8 items), 2026-10-17
All 8 required changes applied as the reviewer specified (plan edits only):
1. Setup names `pilot30.env` (30 s interval, 30 s lease, 30 s recheck, 3 validators); new R11;
   latency paragraph ties the delay to the check interval. Verified in `pilot30.env` and PREREG:17-18.
2. Console key wording: shown at creation and again via "Show key" after password re-entry, hidden
   after 60 s, never stored; F8 evidence updated (UI.md:52-56).
3. I2 sentence: four readings and one published status, 1.1-2.5 s.
4. Headline: 98 s vs 13 s; R6 now lists the gaps 85/69/77/85 s.
5. Exact prediction wording, shapes only, no PREREG dollar bands; R7 notes why.
6. Store-visits test: new function with distinct store_visits (14/137) and sessions (999), exact
   dot title; expected counts 222 live-test / 13 test_compare. Deviation: the dot title string is
   `Independent group, 8 agents in each group: 137 visits` (ARM_LABEL, compare.py:574); the
   reviewer's text omitted "group".
7. Step 5 checks every number token in the whole README against an allowlist, with rounding rules;
   step 6 adds task-id/hash/HEAD/worktree/PR/"fixed in"/"see note" grep and a parenthetical read.
8. Step 7 skips http(s)/mailto targets and checks `src=` paths.

## Follow-up F1 (final fact-check findings), 2026-10-17
Planned in "## Follow-up F1 (final review findings)" of the plan, plus an F1 line under the status.
* M1: verified the route text (`api/agents.py:104-118`) and `WaitOut` (`watch_schemas.py:54-61`):
  no `since` -> `event: state` at once with a cursor; with `since` -> waits. README gets a two-step loop.
* M2: derived from `run-*/summary.md` and `events.log`: every independent agent stopped on GOAL_MET;
  the agents not hit by the harness bug printed GOAL_MET at t+420..449 s after 14-15 checks; the three
  early-stopped ones (7, 4, 8 sessions) never printed one. True phrase "ran until they saw the goal".
  Six `compare.py` strings (incl. two CSV column names, no outside consumer), the pinned test at
  `test_compare.py:317`, `analysis.md`, `SUMMARY.md`. Non-identical outputs after regeneration:
  `cost-per-agent.svg`, `metrics.md`, `metrics.csv` (labels only); the other six SVGs stay identical.
* m1: publish example uses `$(date -u +%Y-%m-%dT%H:%M:%SZ)` in a double-quoted body.
* m2: `/browse` console pass with test credentials generated for the run (kept in the coder log).

## F1 revision 2, 2026-10-17
Three text fixes from the F1 review: M1 verify rewritten (call 2 returns `timeout` when call 1 already
shows the turn, `watch_service.py:484-489`; `your_turn` checked via a hand-over to a second account)
and the README wording says a waiting call reports only turns that arrive after the cursor; REST
`is_my_turn` is `true` (`watch_schemas.py:45`), not `Y`; M2 phrase check is `rg -U` (catches the
wrapped text in analysis.md/SUMMARY.md) and the regenerated `cost-per-agent.svg` is viewed.

## F1 revision 3, 2026-10-17
M1 hand-over check fixed per the re-review: B joins before A publishes with a goal the claim meets
(validators are seated at publish), waits with `timeout_seconds=200` or loops on `timeout`, and
expects `your_turn` (`turn_kind` verification) about 120 s after the publish (reviewer measured
122.5 s; a 50 s wait times out).
