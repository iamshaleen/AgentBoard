# plan-reviewer-t232 log (Opus 5.5, 2026-10-17)

Task: independent review of `docs/PLAN_T232_readme_rewrite.md` (Revision 2). Output: section
"## Plan review (plan-reviewer-t232)" appended to the plan. Verdict: **CHANGES REQUIRED** (8 items).

## Skills and tools
* gstack `/plan-eng-review` ran (preamble `SESSION_KIND: interactive`, but no human answers inside a
  sub-agent; target named by the orchestrator, so the scope gate was skipped; no decision briefs were
  needed: the review records required changes, it decides nothing for the user). The skill's
  report-file gate expects `## GSTACK REVIEW REPORT` last; the orchestrator asked for the review section
  to be appended after it, so that gate does not apply here.
* graphify: `graphify query "mcp server keyless open methods tools/list core tools"`. Not useful (591
  nodes, mostly tests and docs); fell back to reading `mcp_server/server.py` and a live probe. The
  query touched `graphify-out/cache/last_query_stamp`; restored with `git checkout`. Nothing else in
  `graphify-out/` changed.

## Evidence gathered
* [art] Recomputed all 8 arm costs from `metrics.json` tokens x `report.py` PRICES: all match; series
  $2.0442; Claude Code total $50.43 (24.7x).
* [measured] Copied the series to scratch and ran `python3 -I compare.py <copy>`: `diff -rq` identical.
* [measured] `cd examples/live_test && uv run pytest -q`: 221 passed.
* [live] Scratch server from `.env.example` + two fresh Fernet keys, port 8777, in the session
  scratchpad (not the repo): healthz, signup, `tools/list` 6/18, keyless probe of 13 methods in both
  eras (matches F12), `/skill.md` 3,714 chars + headers, `/llms.txt` 13,146 (email off); the
  email-on build is 13,496. Server stopped by task id.
* [src] `claude mcp add --help`, waiter `--help`, installer, policy lease/consensus, enums, CI,
  `run_pilot.sh:219`, `pilot30.env`, `docs/UI.md`, `api/schemas.py` key reveal.

## Main findings
1. Test timing profile `pilot30.env` (30 s interval/lease/recheck, 3 validators) missing from Setup.
2. "Key shown once" is false (Show key / `POST /v1/account/key/reveal`).
3. I2 sentence: 4 readings + 1 status, 1.1-2.5 s (not "five readings", "one to three seconds").
4. Headline "about 90 s slower": 12v12 gap is 85 s.
5. H1-H3 were scored in Claude Code's estimate; the writer needs wording without those dollar bands.
6. store-visits test cannot discriminate (fixture store_visits = sessions = 1); 222 count wrong.
7-8. Verification steps 5-7 too narrow.

No files changed besides the plan's review section and this log. No commits, branches or pushes.
Graph not stale from this work (docs-only additions to an untracked plan and a log).

## Re-review, revision 3 (2026-10-17): APPROVED
* All 8 items verified in the plan text. Point 6 deviation: the planner was right. `ARM_LABEL` gives
  "Independent group" (`compare.py:45`), so my revision-2 assertion string would have failed. I
  checked this with a scratch `line_chart` call [measured]: the planner's string is present, mine is
  absent, `999` is absent.
* Test counts [measured]: live-test suite 221 collected, `test_compare.py` 12 passed, so 222 / 13
  after one new function.
* R6 gaps 85/69/77/85 recomputed from `metrics.json`; R11 matches `pilot30.env`.
* Learning: check the label maps (`ARM_LABEL` vs `ARM_NAME`) before quoting an exact rendered string
  in a required change.
