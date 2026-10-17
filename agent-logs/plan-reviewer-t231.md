# plan-reviewer-t231 log (T-231: fix the two live-test failures from main)

Agent: plan reviewer (Opus 5.5), independent of the architect. Date 2026-10-17. Worktree
`agentboard-capability-assessment-a3119d`; no code, test, config or lock file edited; no branch,
commit or push. `compass*.md` untouched.

## Output

* Appended "## Plan review (plan-reviewer-t231)" to `docs/PLAN_T231_live_test_fixes.md`.
* Verdict: **CHANGES REQUIRED** (3 required text edits to the plan, 2 advisories). Root causes,
  D1-D4, fix design and scope hold; every new test was shown to fail on a mutant.
  1. Item 7: the dot-prefix skip must use `path.relative_to(project).parts`. On absolute parts the
     scan skips every file, because the worktree is under `.claude/` (probe: 0 files vs 20).
  2. Item 7: `assert scanned >= 10` fails ruff `PLR2004` in both configs (probe); use a named
     constant.
  3. Section 3 step 7: add `agent-logs/plan-reviewer-t231.md` to the expected `git status` list.

## gstack

* Ran `/plan-eng-review` (preamble `gstack-skill-start`: `SESSION_KIND: interactive`, but this is a
  sub-agent with no human and no AskUserQuestion, so every decision point took the recommended
  option, as in the architect and T-230 runs). The one-time proactive-suggestions prompt was left
  unanswered (deferred to the next interactive run).
* Deviation: the skill wants `## GSTACK REVIEW REPORT` as the last `##` heading; the brief says to
  append the review section, so the brief won (T-230 precedent). No `gstack-review-log` entry.
  Outside voice: codex not installed; no native fallback spawned.

## graphify

* `graphify query "TURN_EXTRA_DENY CORE_TOOL_NAMES lib.sh" --budget 1500`: not helpful (truncated
  at 45 of 308 nodes; neither `TURN_EXTRA_DENY` nor `CORE_TOOL_NAMES` surfaced). Fell back to
  Grep/Read on the cited lines. `graphify-out/cache/last_query_stamp` restored with
  `git checkout`; `git status --short graphify-out` empty afterwards.

## Commands and probes (evidence)

* `cd examples/live_test && uv run pytest -q` -> `2 failed, 217 passed` (the two node ids).
* `git show 02a1cc6:.../report.py` (`spend = cost(agent, None)[0]` at :1030); `git show 87c98fa`
  (merge of 7a92b4b and 02a1cc6, conflict in `report.py`); `git log -S` on the import -> 7a92b4b.
* Scratch `probe_chaos.py` (`uv run --project examples/live_test python -I`): report.py as-is ->
  items 2 and 3 PASS (`US$ 0.420` + warning; `US$ 0.050`, no warning); mutant
  `spend = claude_code_cost(agent, None)` -> both FAIL (`US$ 10.500`).
* Scratch `probe_guards.py` (`uv run python -I`, root env): item 7 relative parts -> 20 files,
  offender `tests/test_claude_code_contract.py:578`; absolute parts -> 0 files; mutant tree with a
  lazy and a top-level agentboard import -> both flagged, relative import and `agentboard_livetest`
  not flagged. Item 5: as-is PASS; drop `whoami`, add `publish_status`, duplicate, dynamic entry ->
  all FAIL.
* `ruff check --stdin-filename` on a `assert scanned >= 10` stub under both configs -> PLR2004.
* `uv lock --check` (65 packages) and `uv lock --project examples/live_test --check` (46) pass;
  verification step 6 grep today reports only `:578`.
* Scratch files live in the session scratchpad only (`.../scratchpad/t231/`).

Graph stale: not applicable (this review changed only docs/logs; graphify-out not refreshed,
graphify-runner only).

## Re-review (revision 2), 2026-10-17

* Appended "### Re-review (revision 2)" to the plan. Verdict: **APPROVED**.
* All 3 required changes are present in the plan text (item 7 skips on relative parts and uses
  `MIN_SCANNED_FILES`; step 7 lists this log). A2 limits only docstrings and comments, so item 5's
  real import is unaffected, and step 6's grep does not scan `tests/`. Nothing new was introduced.
  A1 was not taken (advisory).
* Probe: `ruff check --stdin-filename examples/live_test/tests/test_isolation.py` on a
  `scanned >= MIN_SCANNED_FILES` stub -> All checks passed.
* No other edits. No graphify query this round.
