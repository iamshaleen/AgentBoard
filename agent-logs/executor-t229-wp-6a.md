# Executor T-229 WP-6a: delete and strip Gemini-era records

Executor: Haiku 5.5. Plan: `docs/PLAN_T229_remove_gemini.md` sections 3, 5 (WP-6a), 6.
Scope: 25 DELETE files, 10 STRIP files, 8 comment-only edits (plus one more citation in t219-review, see below). Not touched: `agent-logs/tasks.md`, `agent-logs/orchestrator.md` (WP-6b), installer files, README.md, `docs/reviews/T227-WP-B-review.md`, `agent-logs/coder-t227-wp-d.md`, pyproject/uv.lock, `examples/live_test/claude_code/**`, new chaos tests.

## Process

- graphify: ran `graphify query "live_test seed comments DESIGN 11.1 citations and removed live-test records" --budget 3000`. It surfaced `examples/live_test/seed.py` and `tests/test_livetest_seed.py` (useful orientation), but its snapshot still lists the deleted records (for example `docs/live-test/DESIGN.md`, `agent-logs/architect-lt.md`), so the graph is stale. All edits used Read and grep. graph stale: graphify-out/ not written, no `graphify update` run.
- gstack: `/careful` loaded before the deletion batch (destructive-command guard active). Deletions used explicit paths only; the `20261014*` run folders (T-226 pilot records, kept by plan) were not touched.

## Deleted (25 files, `git rm`, staged)

Verified each path was tracked (`git ls-files --error-unmatch`) before removal. All 25 matched the plan.

- docs/live-test/DESIGN.md
- docs/live-test/mcp-wire-sample.md
- docs/live-test/runs/20261007T083100Z-smoke/{analysis,summary}.md (2)
- docs/live-test/runs/20261007T095108Z-real10/{analysis,summary}.md (2)
- docs/live-test/runs/20261007T113608Z-smoke2/{analysis,summary}.md (2)
- docs/live-test/runs/20261007T130809Z-smoke3-n10/{analysis,summary}.md (2)
- docs/reviews/gate-livetest.md, security-livetest.md, code-review-livetest.md (3)
- agent-logs/architect-lt, fixer-lt-docs, fixer-lt-harness, security-reviewer-lt, verifier-lt2, verifier-lt3, verifier-lt4, fixer-ci, coder-lt-harness, coder-lt-timing, code-reviewer-lt, verifier-wire (12, all `.md`)

The four `docs/live-test/runs/20261007*` folders were removed by git once emptied (the `rmdir` calls then reported "No such file", which is expected).

## STRIP edits (old -> new; each applied with an exact-count check)

`docs/PLAN_T219_token_efficiency.md` (14 edits)
- L5 `gemini-3.5-flash-lite, 15 min)` -> `the harness model, 15 min)`
- L33 `served from Gemini's implicit cache` -> `served from the model's implicit cache`
- L46 `Claude Code / Gemini CLI / Agents SDK / custom)` -> `Claude Code / Agents SDK / custom)` (padded with spaces so the box diagram keeps its column)
- L58 `(Claude Code, Gemini CLI) the server` -> `(Claude Code) the server`
- L93 `compared with Gemini's reported` -> `compared with the model's reported`
- L101 `Gemini's measured ratio` -> `the measured ratio`
- L127 `If Gemini still caches` -> `If the model still caches`
- L128 `minimum for 3.5 Flash is 4,096 tokens (DESIGN 9.5)` -> `minimum for this model is 4,096 tokens (removed in T-229)`
- L142 `(minutes for CLI clients such as Gemini CLI; some` -> `(minutes for CLI clients; some`
- L318 `o200k, Gemini/Gemma SentencePiece)` -> `o200k, Gemma SentencePiece)`
- L341 `(~5 tokens; Gemini splits digits` -> `(~5 tokens; the tokenizer splits digits`
- L624 `` `docs/live-test/DESIGN.md` new section 11. `` -> `the live-test design doc (removed in T-229), new section 11.`
- L685 `the free Gemini `countTokens` endpoint` -> `a provider's free `countTokens` endpoint`
- L741 `points Claude Code or Gemini CLI at` -> `points Claude Code at`

`docs/reviews/t219-review.md` (7 edits, plus one found in verification)
- L176 `so a flash-lite model will very likely` -> `so the harness model will very likely` (plan row)
- L215 `(d) update DESIGN 11.3 and the README` -> `(d) update design section 11.3 (removed in T-229) and the README`
- L217 `Evidence (DESIGN 11.5, in-process` -> `Evidence (design section 11.5, removed in T-229, in-process`
- L218 `the harness line of `examples/live_test/README.md` section 4b with` -> `the harness line of the live-test README (section 4b, removed in T-229) with`
- L218 `in README 4b and DESIGN 11.5 by` -> `in README 4b and design section 11.5 (both removed in T-229) by`
- L224 `matches DESIGN 11.1.` -> `matches design section 11.1 (removed in T-229).` (found by the dangling check)
- L264 `DESIGN 11.3 |` -> `design section 11.3 (removed in T-229) |`
- L265 `DESIGN `:1020-1037`` -> `design doc (removed in T-229)`

Kept on purpose in this file: the harness code-path citations (`examples/live_test/harness/*.py`, `tests/test_livetest_harness_*.py`) and README/TIMING.md line citations in the review verdicts. Section 3's header says mentions of deleted code paths in old logs stay as history. The plan's row also names harness files for R1/R2; I chose the header reading. The orchestrator can override this.

`docs/DESIGN_ADDENDUM.md:3191`
- `and the live run `docs/live-test/runs/20261007T095108Z-real10/` (5 false` -> `and a live run, record removed in T-229 (5 false`

`docs/INDEX.md:27`
- `(historical records are kept until the user decides)` -> `(the user chose to delete the old live-test records)`
  Deviation: the plan's wording "Gemini-era records" would make the final grep report a hit on this line. Plan section 5 says new text must avoid the word, so I used "old live-test records".

`agent-logs/architect-t227.md` (4 edits)
- L35 `"GeminiLLM FakeLLM` -> `"(removed in T-229) FakeLLM` (the quoted graphify query)
- L59 `(GeminiLLM,` -> `(the harness LLM class, removed in T-229,`
- L60 `and `google-genai`, which only that project has.` -> `and the model SDK, which only that project has.`
- L67 `` `gemini-3.5-flash-lite` (the harness `config.MODEL_ID`). `` -> `the harness model (`config.MODEL_ID`, removed in T-229).`

`agent-logs/graphify-runner.md:21`: `No Gemini key ->` -> `No model API key ->`

`agent-logs/investigator-2.md:16`: `an Antigravity/Gemini agent` -> `an Antigravity agent`

`agent-logs/architect.md:470` (link only): `live run `docs/live-test/runs/20261007T095108Z-real10/analysis.md`.` -> `live run (removed in T-229).`

`agent-logs/security-reviewer-owasp.md` (link only, 2 edits)
- L51 `appended to `docs/reviews/security-livetest.md` (section` -> `appended to (removed in T-229) (section`
- L53 `(see docs/reviews/security-livetest.md "Re-check` -> `(see (removed in T-229) "Re-check`

`agent-logs/fixer-lt-store.md:5` (link only): `Spec: docs/live-test/DESIGN.md 6.2` -> `Spec: (removed in T-229) 6.2`

## Comment-only edits in kept code (no behaviour change)

- `examples/live_test/store/pages.py:1`: `two profiles (DESIGN.md 10.1 S-10.5).` -> `two profiles.`
- `examples/live_test/tests/test_livetest_store.py:920`: `# -- compact pages (DESIGN.md 10.1 S-10.5, F-30) ---` -> `# -- compact pages ---`
- `examples/live_test/seed.py:112`: `product (DESIGN 11.1).` -> `product.`
- `examples/live_test/seed.py:244`: `in a cohort layout (DESIGN 11.1); None` -> `in a cohort layout; None`
- `examples/live_test/seed.py:312`: `rest cohort B\n    (DESIGN 11.1, D15). None without cohorts.` -> `rest cohort B.\n    None without cohorts.`
- `examples/live_test/seed.py:992` (argparse help string): `second price (DESIGN 11.1)"` -> `second price"` (only the parenthesis removed; no test asserts this text)
- `tests/test_livetest_seed.py:662`: `# -- split layout: N agents per product (DESIGN 10.1 S-10.2, S-10.3, S-10.12; F-31) ---` -> `# -- split layout: N agents per product ---`
- `tests/test_livetest_seed.py:849`: `# ---- DESIGN 11.1 (D15): two goal cohorts` -> `# ---- two goal cohorts`

Script run: 14 files in one pass (10 STRIP files and these 4 code files), all counts matched (no MISMATCH lines). The 8 comment edits are in the 4 code files above.

## Results

- `uv run ruff check` on the 4 touched .py files: All checks passed.
- `uv run ruff format --check` on the same 4 files: 4 files already formatted.
- `timeout 580 uv run pytest tests/test_livetest_seed.py -q`: 75 passed in 21.77s.
- `timeout 580 uv run --project examples/live_test pytest -q examples/live_test/tests`: 124 passed, 2 failed. The 2 failures are `examples/live_test/tests/test_claude_code_report.py::test_an_unknown_mode_is_named_not_guessed` and `::test_an_old_waiter_gate_run_loads_and_its_gate_lines_are_ignored`. They are not caused by this WP: `examples/live_test/claude_code/report.py` has uncommitted edits (git status ` M`), which belong to another work package (the claude_code/** owner), and my edits there are comments and docstrings only. Not fixed here.
- Final gemini grep (plan section 6 item 8) on the whole repo, with the allowlist filter: no hits in any WP-6a file. Remaining hits are only in `agent-logs/orchestrator.md` (lines 1531-1601) and `agent-logs/tasks.md` (rows T-177, T-196..T-228, T-200 and similar), which are WP-6b (not run).
- Dangling check (plan step 5): hits remaining outside the allowlist and WP-6b files, for the next owner:
  - `agent-logs/code-reviewer.md:78, 81, 85, 88, 90, 93, 97` link deleted reviews and `fixer-lt-harness.md`, and cite `DESIGN` sections. The plan lists this file as KEEP, but these are links to deleted records, so the plan's expected-empty check is not met. I did not edit it (not in my list). The orchestrator needs to decide: STRIP these links or update the plan.
  - `agent-logs/tasks.md`, `agent-logs/orchestrator.md`: WP-6b.
  - T-229 logs and the plan itself (`executor-t229-wp-1.md`, `wp-2.md`, `wp-4.md`, the plan file): allowed.
- The `| T-229 |` row and the plan file name are the only other allowed hits.

## Deviations (summary)

1. INDEX row 27 wording changed to "old live-test records" (plan wording would fail the final grep).
2. t219-review harness code-path citations kept (section 3 header rule); only Gemini mentions and DESIGN/README section citations were replaced.
3. Extra replacements not in the plan's list but with Gemini in the same sentence: `docs/PLAN_T219` L128 "3.5 Flash", L685 "free Gemini `countTokens`", and `t219-review.md:224` (found by the dangling check).
4. `agent-logs/code-reviewer.md` is unedited but has deleted-record links (see above).
5. Full root `pytest`, `mypy` and the coverage gate were not run (out of this WP's scope: docs and comments only; plan section 6 items 2-3 belong to the final gate).
