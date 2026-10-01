# fixer-13: T-130 (fail-fast schema check) + T-131 (admin DB commands)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-01 (local)
- Evidence: `docs/reviews/investigation-register-500.md` (root cause: schema drift of the v1.0 dev DB).
- Parallel: fixer-14 (T-132/T-133: `health.py`, tick/worker/maintenance back-off, `tests/conftest.py` guard).
  I did not edit their files; `/healthz` imports `agentboard.health.get_loop_status` statically.

## What changed

### T-130
- `src/agentboard/schema_check.py` (new): `expected_spec(metadata, dialect)` + `read_actual_spec(conn, tables)`
  build a `SchemaSpec`; `compare_specs` is pure; `find_drift(async_conn)` is read-only (catalogue queries).
  Reported: missing table, missing/extra column, NULL<->NOT NULL, missing index (by name), missing/unexpected
  UNIQUE (by column set: constraint or unique index), missing CHECK (by name), changed CHECK text (SQLite
  only). Not reported (by design, to avoid false positives): INTEGER/BIGINT and VARCHAR width, server
  defaults, FKs, extra indexes, extra tables. `format_drift_message` = DB URL (password hidden), every
  difference (first 100), cause, dev + prod remedy, escape hatch. `SchemaStatus` (`ok|drift|unchecked`).
- `config.py`: `SCHEMA_CHECK = strict (default) | warn | off` (case-insensitive); `.env.example` documents it
  + the stale-DB note and the two admin commands.
- `wiring.lifespan`: **schema resolved + checked first**, before the MCP session manager (an exception
  inside the MCP anyio task group reached the operator wrapped in an `ExceptionGroup`), DR-2 recovery,
  T-116 recompute and the tick. strict raises `SchemaDriftError` (full multi-line report in the message,
  short CRITICAL `schema.drift_detected` log line); warn logs the full report at CRITICAL once and starts;
  off skips. `_report_startup_failure`: recovery/recompute failures keep their ERROR+traceback and, when a DB
  error happens without a prior drift report (`off`), run the check and log `schema.drift_suspected` ONCE.
  The check also runs for an `app.state.sessionmaker` override (uses the sessionmaker's own engine URL).
- `main.py`: `server.run()` returns normally after "Application startup failed"; now `SystemExit(3)` like
  `uvicorn.run()` (before: a refused start exited 0, which is wrong for supervisors/scripts).
- `readiness.py` (new) + `app.py`: `/healthz` -> `{"status": ok|degraded|unavailable, "db", "schema", "loops"}`.
  Uses `Depends(get_session)` (so test/embedder overrides apply), `SELECT 1` bounded by 3 s, 503 when the DB
  is unreachable (`unavailable`), schema drift known (`degraded`, warn mode) or any loop has `state ==
  "failing"` with >= 3 consecutive failures (`degraded`; one transient failure does not flip it; threshold
  `LOOP_FAILING_THRESHOLD`). Unauthenticated; only fixed words/counts/exception CLASS names, never a message,
  URL or table name. OpenAPI documents 200 and 503.
- README: Quickstart "Upgrading / stale dev database" (symptom, remedy, prod note, escape hatch, `/healthz`
  contract), config table row, `/healthz` table row; `docs/ARCHITECTURE.md` `/healthz` row.

### T-131 (`admin.py`)
- `db-check`: read-only (plain engine: no WAL pragma, no `BEGIN IMMEDIATE`; never creates a missing file).
  stdout = `schema OK` or `schema drift: N difference(s)` + one line each; exit 0 / 1 / 2 (missing file,
  in-memory, refused connection; password hidden).
- `db-reset-dev [--force]`: refuses `ENV=prod`, non-SQLite, in-memory; refuses while another process has the
  file open (`lsof -t`, own pid ignored; fallback `BEGIN EXCLUSIVE` probe when lsof is unavailable) with
  "Stop the server first"; refuses a DB with agents/queues (or tables but no AgentBoard schema, or an
  unreadable file) without `--force`; MOVES `db`, `-wal`, `-shm` to `<name>.bak-<UTC YYYYmmddTHHMMSSZ>` (+
  `-wal`/`-shm` suffixes so the backup opens by itself; `-N` counter on collision; never deletes), creates
  the fresh schema, re-checks it, prints what it did, audit event `admin.db_reset_dev` (WARNING, no secrets).
- Agent commands on a stale DB now print a hint pointing at `db-check` (`no such column`).

## Tests (new / adapted; none deleted, weakened or skipped)
- `tests/old_schema.py` (new): the v1.0 DDL verbatim + the exact 43-item expected drift + `create_old_database`.
- `tests/test_schema_check.py` (new, 33): checker exact drift on the old DDL (23 cols + 9 idx + 8 CHECK + 3
  unique shapes = 43), clean on fresh file/in-memory DB, read-only proof, changed-CHECK, whitespace-insensitive
  CHECK, missing table, pure comparison cases, message content, password hiding; startup: strict refuses (message
  has `db-reset-dev` + `agents.disabled_at`, nothing started), default path (`create_all` then refuse), fresh DB
  starts, warn starts + logs CRITICAL once + `/healthz` 503 degraded/drift, off skips + names the schema once on a
  DB error in a startup step; `/healthz` 200 / 503 DB unavailable (nothing leaked) / 503 failing loop / single
  transient failure stays 200 / OpenAPI; regression: the 500 envelope `request_id` == the logged
  `unhandled_exception` line's `request_id` (also for a caller-supplied id).
- `tests/test_admin_db.py` (new, 29): every `db-check` exit code (incl. real process), every `db-reset-dev`
  guard (prod, non-sqlite, in-memory, agents, queues, foreign tables, unreadable file, another process via
  injected pids / lock-probe fallback / a real holder subprocess), the move (content hash identical, -wal/-shm,
  timestamp format, collision counter, no-file case, empty DB needs no `--force`), fresh schema usable, audit.
- `tests/test_config.py`: `SCHEMA_CHECK` default/values/env/rejection/`.env.example`.
- `tests/test_main.py`: `Server.run` stubs now set `started = True` (contract change: failed start exits 3);
  new tests: failed startup -> exit 3; real `python -m agentboard.main` on the v1.0 file -> exit 3 + message,
  nothing listening.
- Adapted to the `/healthz` contract: `tests/test_models.py` (new body shape; app gets a throw-away in-memory DB
  via `tests/api_harness.use_throwaway_db`, never the default `./agentboard.db`), `tests/test_platform.py`
  (`make_app` uses the same helper). Other `/healthz` users already override `get_session`.

## Gate (see the final report for the pasted output)
ruff check / format --check, `mypy src`, `mypy tests examples`, whole suite x2, live check on :8784.

## Processes
Only my own (8784 servers) were started and each was stopped by PID; none alive. The user's server
(PID 83653/83656 on :8000) and the repo-root `agentboard.db*` were never touched (mtimes unchanged).
