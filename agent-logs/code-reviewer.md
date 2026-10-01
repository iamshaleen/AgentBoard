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
