- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
# code-reviewer log

- **Agent:** code-reviewer (Sonnet 5.5) — task T4
- **Role:** independent code quality / standards / correctness review of WP-A..F. Read-only on
  the repo; writes only this log and `docs/reviews/code-review.md`.

## Session 2026-09-29

### Task received
Review the complete implementation against `docs/CODING_STANDARDS.md`, FR-1..FR-12, correctness
(transactions, async, datetimes, pagination, money, enum/CHECK consistency, idempotency,
off-by-one), test quality, docs drift and leftover scaffolding. Report with `CR-n` findings.

### Approach
1. Read the specs first (REQUIREMENTS, ARCHITECTURE incl. §20, CODING_STANDARDS, orchestrator
   log for already-known defects) so I could separate new findings from carried ones.
2. Read every source module in dependency order: config/db/app/wiring/logging → models →
   canonical/schemas → security → services → rotation → api (schemas, deps, errors, operations,
   routers) → mcp_server → webhooks → web → examples. Then the tests that matter most
   (concurrency, rotation, status service, MCP parity, membership, model enum tests).
3. Ran the gates: ruff, ruff format, `mypy src`, `mypy tests examples`, `pytest -q` (727 pass).
   `pytest-cov` is absent, so I wrote a scratchpad `sys.monitoring` line tracer
   (`scratchpad/linecov.py`, loaded with `-p linecov`) to get approximate line coverage
   (97.6 %, per-file numbers in the report).
4. Turned every suspicion into an executable repro in the scratchpad (never in the repo)
   before rating it: DDL dump + raw INSERT for enums, file-backed-DB stale-plan race for the
   rotation guard, concurrent same-agent join, API-level probes through the ASGI test harness
   (interval-only create, +05:30 `observed_at`, `/v1/me`, out-of-stock goal, uppercase
   `task_type`, deliveries `limit`).

### Key decisions / reasoning
- **Enum CHECKs (CR-1) rated High** because standards §6 and S8 make DB-enforced enums an
  explicit acceptance criterion, and the test file claims it; the tests pass only via
  SQLAlchemy's client-side `validate_strings`. Bonus discovery: names, not values, are stored,
  so the `server_default` cannot round-trip.
- **Non-UTC `observed_at` (CR-2) rated High** because it silently corrupts data that other
  agents act on and the sanity check that guards it runs on the correct instant, so nothing
  ever signals the problem; the fix is a one-liner but no test would catch a regression.
- Rejected as findings after checking: SAVEPOINT correctness on SQLite (a real lost guard
  rolls back membership writes — verified), lease-boundary off-by-one (`>=` used
  consistently), keyset pagination correctness, FR-4 test genuineness (file-backed
  independent connections), session sharing across tasks (none), swallowed exceptions
  (`_fan_out` logs and is recovered by the worker's polling fan-out).
- Kept security-flavoured items (open `/openapi.json`, SSRF internals, DNS-rebinding setting,
  timing on unknown key prefix, unbounded body buffering) out of scope; only resource-leak
  (rate-limit bucket map) and logging-standard items are in.
- One tooling hiccup: the Bash classifier returned transient errors for a stretch; I continued
  with file reads and re-ran the pending checks once it recovered. I also created and removed a
  scratch file in `tests/` once by mistake within a single call (net repo change: none).

### Files written
- `docs/reviews/code-review.md` (report)
- `agent-logs/code-reviewer.md` (this file)
- Scratchpad only: `ddl.py`, `rawenum.py`, `repro1.py`, `test_repro_api.py`, `checks.py`,
  `dead.py`, `linecov.py`, `cov.txt`.

### Outcome
Verdict APPROVE-WITH-CHANGES: 0 Critical, 2 High, 9 Medium, 11 Low, 3 Nit.

## T-219 review session (2026-10-07)
- Scope: uncommitted T-219 diff (policy, status_service, model.js, queue.js, llms_txt, six test files). Spec 18.13.
- Skills: gstack `/review` (core critical/informational pass; Review Army and adversarial steps not run in this
  report-only delegation, repo rules override); `/codex`: unavailable (no `codex` binary). graphify: `affected
  "evaluate_goal"` ambiguous (policy vs service node), fell back to grep for callers, verified in source. Graph stale
  (not written by me).
- Ran: 5 pytest files (513 passed), node UI tests (235 passed). No source/test edits, no commits.
- Outcome: APPROVE; 0 High, 0 Medium, 3 Low (stale docstring, no query-count test, no direct `_agreeing_run_rows`
  test), 3 Nit. Report: `docs/reviews/code-review-t219.md` section "T-219 agreeing run".

## T-219 re-check session (2026-10-07)
- Re-reviewed T-221 fixes (policy `_ends_run`/disputed-root stop, status_service docstring, MCP description, new tests).
  pytest (7 files) 688 passed; node UI tests 235 passed. CR-T219-1/2/3/5 CLOSED; 2 new Nits (CR-T219-7/8). APPROVE.
  Section "Re-check" appended to `docs/reviews/code-review-t219.md`. Graph stale; no source edits.

## Run-1 fixes T-216..T-218 review session (2026-10-07), code-reviewer-lt
- Scope: uncommitted diff vs d1ddc9b under `examples/live_test/**` and `tests/test_livetest_harness_app.py` (gate.py, agent.py, loop.py, probe.py, tools.py, analyze.py, tests). Spec: design section 10 (removed in T-229); coder log (removed in T-229).
- Skills: gstack `/review` (core critical pass, report-only per repo rules; Review Army/adversarial not run); `/codex` unavailable (no codex binary). graphify: not used (graph of 2026-10-06 predates examples/live_test/; Read/Grep instead); graph not written by me.
- Ran: live-test suite 376 passed; seed/profile/harness_app 61 passed; ruff check/format clean. One throwaway scratch test (fake run printing beliefs.jsonl) created and removed; no source/test edits, no commits, no servers started.
- Outcome: APPROVE-WITH-CHANGES, 0 High, 1 Medium (CR-LT-41 `published` flag False for batched held-turn beliefs, reproduced), 4 Low (CR-LT-42..45), 2 Nit (CR-LT-46/47). Report: (removed in T-229) section "Run-1 fixes T-216..T-218 (review of 2026-10-07)".

## Run-1 fixes T-222 re-check (2026-10-07), code-reviewer-lt
- Re-reviewed T-222 fixes for CR-LT-41..47 (+ SEC-LT-20/21/22 behaviour changes). live-test suite 390 passed; seed/profile/harness_app 62 passed; ruff clean. No edits, no commits. graphify not used (graph predates examples/live_test); graph stale.
- Outcome: CR-LT-41..47 CLOSED; 2 Nits (CR-LT-48/49); design section 10.1 (removed in T-229) (item 3 `_held_found` bullet, test 14), 10.2 (`--mcp-tools`) and 10.3 (precedence, `observed_*`, `belief_mismatch`, report order) need a wording update. Section "Re-check (T-222 fixes, 2026-10-07)" in (removed in T-229).

## T-223 prompt fix review session (2026-10-07), code-reviewer-lt
- Reviewed the uncommitted T-223 diff vs cb71f33 (agent.py prompts, 2 tests, README line, design doc (removed in T-229) 10.4 and 10.5/10.6 renumbering); ignored design section 11 and the timing doc (both removed in T-229). Live-test suite 392 passed. Report-only; no source/test edits, no commits.
- Skills: gstack `/review` (core pass only, report-only; no Review Army/adversarial); `/codex` unavailable. graphify: `graphify explain "base_prompt"` (confirmed callers/tests); then read source (graph is a snapshot). Note: the graphify query hook touched `graphify-out/cache/last_query_stamp`; I wrote nothing else to graphify-out/.
- Outcome: APPROVE; CR-LT-50 (Low, worked example uses real lamp numbers, false-only), CR-LT-51 (Low, base rule vs AB not-fetched rule), CR-LT-52 (Low, decimal-string price vs minor-unit prompt), CR-LT-53 (Nit, tests). Section "T-223 prompt fix" in (removed in T-229). Graph stale (no code edits by me).

## T-224 N agents review, 2026-10-07 - code-reviewer-lt (Sonnet 5.5)
- Scope: T-224 parts of the uncommitted diff vs cb71f33 (seed, harness cli/config/evidence/loop, profile, livetest.env, analyze, README/smoke/timing/design docs (removed in T-229), tests). agent.py untouched by T-224 (T-223 only, skipped).
- Skills: /review invoked; its pipeline is fix-first/telemetry/commit-oriented, so I applied its rubric (critical pass, confidence-tagged findings, enum/caller checks) manually and report-only; /cso rubric applied manually to seed/accounts/agents.json.
- Ran: live-test suite 409 passed; root seed/profile/harness_app 79 passed. Synthetic probe of `scaled_break_even` (N=1 case). No servers, no keys read, no paid run.
- graphify: one orienting query was demanded by the hook but I read the known files directly (change set was explicit); wrote nothing to graphify-out/. Graph stale (not by me).
- Outcome: APPROVE. CR-LT-54 (Low, plain seed vs 10-agent file says --reset), CR-LT-55 (Low, scaled N* 1/2), CR-LT-56 (Low, q vs seats scaling), CR-LT-57 (Low, $0.31 vs $0.14), CR-LT-58 (Low, sign-up limit docs), CR-LT-59/60 (Nit). SEC-LT-23 (Info). Sections "T-224 N agents" in (removed in T-229) and security-livetest.md.
