# Executor T-229 WP-6b: strip the two live logs and code-reviewer.md

Executor: Haiku 5.5. Plan: `docs/PLAN_T229_remove_gemini.md` sections 3 (STRIP rules), 5 (WP-6b), 6 (item 8). Predecessor: `agent-logs/executor-t229-wp-6a.md`.
Scope (strip only, no deletes, no commits): `agent-logs/tasks.md`, `agent-logs/orchestrator.md`, `agent-logs/code-reviewer.md` (orchestrator decision). Not touched: examples/live_test/claude_code/**, new chaos tests, installer, graphify-out/.

## Process

- gstack: `/careful` loaded before editing (destructive-command guard). Edits used scripted exact-match replacements with count checks; no deletions of files.
- graphify: ran `graphify query "tasks.md orchestrator.md Gemini live-test rows" --budget 1500` for orientation (answer truncated; it confirmed the rows and nodes, nothing needed beyond grep). Read-only. graph stale: graphify-out/ was not written and `graphify update` was not run; the snapshot still lists the deleted records. Graph stale.
- Snapshots taken before editing (scratchpad only): `tasks.orig.md`, `orchestrator.orig.md`, used to verify the diff scope.

## Edits per file

### agent-logs/tasks.md (about 35 rows touched; no row added or removed; all IDs kept)
- Gate/review DONE tails (12 rows: T-196..T-201 family, T-200, T-205..T-211, T-212..T-221 variants): the long boilerplate tail that cited `docs/reviews/gate-livetest.md` and reviews (Gemini run history) -> "DONE — gate and reviews of the removed live-test harness (records deleted in T-229)". Other gate tails: the `docs/reviews/gate-livetest.md` path -> "(removed in T-229)".
- T-177: "Gemini, Copilot equivalents" -> "Google's assistant, Copilot equivalents" (platform research, not the test; kept as STRIP per plan).
- T-203: `docs/live-test/DESIGN.md` path and "Gemini §9" removed; now "design record (removed in T-229) §1–§9 ...".
- T-209: Gemini text removed; row ID kept, reworded to "switched from Sonnet 5.5 to another model" (the model, SDK and key path were removed in T-229); DONE tail reduced to the neutral gate text.
- T-218: "GEMINI_API_KEY" -> "the model API key".
- T-228: "GeminiLLM/FakeLLM" -> "LLM client/FakeLLM"; "model `gemini-3.5-flash-lite`" -> "model (removed in T-229)".
- T-223, T-225, T-226, T-227, T-213 and others: plain `docs/live-test/runs/2026100[79]...`, `DESIGN §`, `SMOKE.md`, `TIMING.md` mentions -> "(removed in T-229)" or "design doc (removed in T-229)".
- The `| T-229 |` row: verified byte-identical to the pre-edit snapshot (diff of the row is empty).
- Rows T-196..T-200 keep their numbering and order; no row was dropped (section 3 said "drop or reword"; reworded, so other files' citations of IDs still resolve).

### agent-logs/orchestrator.md (38 lines changed)
- 2026-10-07 Gemini block (lines ~1531-1543, 1555, 1572, 1601): each Gemini line reworded to a neutral statement keeping the task IDs, outcomes and the non-model facts (for example the T-200 gate PASS, the httpx decision, SEC-LT-19 as a user decision, the re-run results). Model names, SDK names, price table, quota figures and the key path were removed.
- Deleted-record links (`docs/live-test/...`, `docs/reviews/*livetest*`, `agent-logs/{architect-lt,fixer-lt-*,security-reviewer-lt,verifier-lt[234],fixer-ci,coder-lt-*,code-reviewer-lt,verifier-wire}.md`) -> "(removed in T-229)". Plain mentions of `SMOKE.md`, `TIMING.md`, `DESIGN.md` §-references -> "(removed in T-229)" / "design doc (removed in T-229)".
- Lines 1515-1517 double-parenthesis cosmetic fix ("(removed in T-229)").
- Agent role names (e.g. `verifier-lt2`, `fixer-lt-harness`) kept as plain text: they are log history, not links, and not in the final grep.

### agent-logs/code-reviewer.md (7 lines changed; lines 78, 81, 85, 88, 90, 93, 97)
- `docs/reviews/code-review-livetest.md` and `docs/reviews/security-livetest.md` links -> "(removed in T-229)".
- `fixer-lt-harness.md` link -> "(removed in T-229)".
- "Spec DESIGN section 10" / "DESIGN section 11" / "DESIGN.md 10.4" / "TIMING.md" / "README/SMOKE/TIMING/DESIGN 11" citations -> "design section ... (removed in T-229)" wording. Surrounding review text kept.

## Verification

### Plan section 6 item 8 (exactly as written, with the allowlist and the `^(\./)?` fix)
Output: NONE (grep exit status 1, no lines). Zero hits in the whole repo.

### Deleted-list check (`git diff --cached --name-status --diff-filter=D`, 60 paths)
- Full deleted record paths referenced outside T-229 files, excluding graphify-out: none that are records (*.md). The only remaining full-path references are to deleted CODE paths (`examples/live_test/harness/*.py`, `analyze.py`, `profile.py`, `livetest.env`, `tests/test_livetest_harness_app.py`, `tests/test_livetest_profile.py`, `examples/live_test/tests/test_livetest_analyze.py`, `test_livetest_harness_recheck.py`) in these files:
  - docs/PLAN_T219_token_efficiency.md:416, 622, 623
  - docs/reviews/t219-review.md:175, 305
  - docs/reviews/T226-WP-B-review.md:53; docs/reviews/T226-merge-review.md:14, 82, 149
  - agent-logs/graphify-runner.md:27; agent-logs/coder-t219-3.md:107; agent-logs/coder-t219.md:36, 40; agent-logs/coder-t227-wp-d.md:68; agent-logs/merger-t226.md:31, 54; agent-logs/fixer-t219-src.md:112; agent-logs/security-reviewer-owasp.md:48
  - agent-logs/tasks.md:91 and agent-logs/orchestrator.md:1502 (`livetest.env`, `profile.py`, `analyze.py` names in T-197 row and the ownership line)
  - agent-logs/code-reviewer.md:78 (`tests/test_livetest_harness_app.py` in scope text)
  Plan section 3 header rule: "mentions of deleted code paths in old logs stay: they are history, recoverable with git log". Kept on purpose; no file in this list is a link to a deleted record, and each is a citation of code, not a record. The orchestrator can decide whether to reword these; not required by the final grep.
- Deleted record basenames (`DESIGN.md`, `SMOKE.md`, `mcp-wire-sample`, the `*-livetest` reviews, the agent-lt logs) referenced outside T-229 files: none as file links after this WP. Plain-text "DESIGN F-15" style mentions remain in `docs/reviews/t219-review.md:282` (WP-6a owned file, plain text, not a link; left for the WP-6a owner) and in several agent logs; these are history text without a path.

### WP-6a pattern (dangling check, plan step 5), repo-wide excluding T-229 files
Remaining hits: only the T-229 plan and its own logs (allowlisted), plus the `docs/reviews/t219-review.md:282` plain "DESIGN F-15" mention noted above. No dangling link to a deleted record file remains in tasks.md, orchestrator.md or code-reviewer.md.

## Dangling links, summary
- None to deleted record files outside T-229 files.
- Deleted code paths are cited as history in several files (listed above), per plan section 3.

## Notes for the orchestrator
- `docs/reviews/t219-review.md:282` ("DESIGN F-15") is a WP-6a file; it is plain text, so it does not block the final grep. Owner may reword it.
- The T-229 row in tasks.md is verbatim (verified).
