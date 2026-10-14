# reviewer-t219 (T-224): review of T-219 chunks 1-4

Agent: reviewer-t219 (Sonnet 5.5). Output: `docs/reviews/t219-review.md`. Read-only on product code, tests, docs; not committed.

## Skills and tools

- gstack `review` loaded (report-only; checklist read; no fixes, no commits, no questions).
- gstack `cso` loaded; the helper `gstack-cso-launcher start --diff --scope owasp --offline` failed with
  `MISSING_INPUT: 64 MiB source cap exceeded (95.2 MiB)`. Security section is a manual static pass, labelled partial.
- graphify: `graphify query "exit_goal_met status_service _publish_new" --budget 3000`: returned UI/test noise (637 nodes, 63 shown);
  did not help; verified everything against source. Graph is stale for these changes and was not written.

## Gates

pytest 3291 passed / 17 skipped; live_test 372 passed; ruff check clean; ruff format 223 files clean; mypy 91 files clean.

## Scratch work (scratchpad only, no repo file touched)

- `force/force_exit.py`: pytest plugin forcing the goal-met exit ON in the consensus/trust/debate/simulation test files (21 expected failures, no real bug).
- `probe/test_probe*.py`: in-process MCP and HTML probes (inputs, leaks, profiles, wait events, create_queue title marker).

## Result

PASS_WITH_FIXES. Findings T219-1..T219-14 (3 security-contract/spec MEDIUM, 1 load MEDIUM, 1 usability MEDIUM, 1 live-test MEDIUM, rest LOW/INFO).
The live servers were not touched.

## Re-check (T-224 closure), 2026-10-09

- Task: closure re-check of T219-1..7, 9, 10, 11, R1, R2 and the new T-225 `run.py`. Review only; wrote only the "Re-check" section of
  `docs/reviews/t219-review.md` and this log. Servers 8000/8794/8100 not touched.
- graphify: one `graphify query` (UI/test noise, not useful), then source reads; graph stale (not written).
- gstack: `review` skill loaded, run report-only (no fix step, no commit, no telemetry prompt: spawned sub-agent).
- Gates: pytest 3315 passed / 17 skipped; live-test pytest 404 passed; ruff check clean; ruff format 225 files clean; mypy src 91 files clean; mypy harness 14 files clean.
- Result: FIXES_NEEDED (small). All original findings CLOSED. New: N1 MEDIUM (run.py validates cost cap, minutes, independent total, control agent, operator token only after the seed created accounts; probed with a counting MockTransport), N2 LOW (stale vacate-rule text in the `exit_member_if_goal_met` docstring and DESIGN_ADDENDUM 19.3), N3 LOW (`--analyze` exit code dropped), N4/N5 INFO.
- Extra probes (scratchpad only): uneven e2e runs through `run.execute` (7 agents with cohorts, 4 with cohorts, 5 with 3 independents): exit 0, pre-flight members match, analysis written, secrets and run files 0600 and key-free.
