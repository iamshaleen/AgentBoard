# Executor T-229 WP-4: live-test README index and SMOKE.md deletion

Model: Haiku 5.5. Plan: docs/PLAN_T229_remove_gemini.md, section WP-4 and section 6.

## Files
- `docs/live-test/SMOKE.md`: deleted with `git rm` (staged).
- `examples/live_test/README.md`: rewritten as a short index (about 45 lines). It links store/,
  schedules/, seed.py, claude_code/ and claude_code/README.md, docs/live-test/runs/ (pilot run
  records), and ../waiter/. It has the uv run note, the git-ignore and fresh-state note, and a test
  command. It has the one-line removal note that links the T-229 plan. No harness commands, no API
  key variable, no livetest.env, and no "Gemini" word except the plan file name.

## Inbound links and references (checked before deleting)
- `examples/live_test/README.md`: lines 18, 132, 176, 194, 267 linked or cited SMOKE.md. The file is
  rewritten, so these are gone.
- `docs/live-test/DESIGN.md:377` and `:1234` name examples/live_test/README.md and TIMING.md (WP-6a deletes DESIGN.md).
- `docs/reviews/gate-livetest.md`, `docs/reviews/code-review-livetest.md`, `docs/reviews/security-livetest.md`, `docs/reviews/t219-review.md:218`
  cite README sections and SMOKE.md (WP-6a deletes the first three; t219-review.md is STRIP and
  line 218 cites "README section 4b", which no longer exists after this WP: flag for WP-6a).
- `agent-logs/fixer-lt-docs.md` (WP-6a delete) and `agent-logs/fixer-lt-harness.md:67`,
  `agent-logs/coder-lt-harness.md:9` name SMOKE.md or the README as history (no links; left as history).
- `examples/live_test/.gitignore:7` says "(see README)" for copying run summaries. The new README
  covers this, so the pointer stays valid. `examples/live_test/seed.py:604, 685` say "see README"
  for a fresh throwaway database; the new README covers it in general terms (WP-2 file, not edited).
- `docs/PLAN_T229_remove_gemini.md`, `docs/INDEX.md`: plan references only (allowlisted or WP-5).
- No file in `tests/` or `examples/live_test/tests/` reads examples/live_test/README.md or SMOKE.md.
  The only reader was the deleted `test_livetest_analyze.py` (WP-1).
- Not linked from top-level README.md or docs/INDEX.md (the only INDEX hit is ../README.md).

## Graphify
Queried `graphify query "live_test README SMOKE.md runbook links" --budget 3000`: the result showed
the README and SMOKE.md nodes, consistent with the grep. The graph was not used for the edit itself.
Graph stale: docs and examples changed, and graphify-out/ was not written.

## gstack
`/careful` activated before the deletion (the only destructive step was `git rm` of one file).

## Results
- `timeout 900 uv run --project examples/live_test pytest -q examples/live_test/tests`:
  126 passed, 1 warning (starlette httpx deprecation, pre-existing), exit 0.
- Gemini grep on the README: one hit, the T-229 plan file name in line 6 (allowed by section 6).
- Relative links in the README resolve: store/, schedules/, seed.py, claude_code/, claude_code/README.md,
  .gitignore, ../waiter/, ../../docs/live-test/runs/.
- Root suite not run (WP-4 touches no root code); final gate runs it.

## Deviations
None from the WP-4 steps. The README is about 45 lines, within the target of 60.
