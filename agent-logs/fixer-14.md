# fixer-14 (T-132, T-133)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## T-132 - failure backoff for background loops
- New `src/agentboard/health.py`: process-local, lock-protected registry. `record_failure(name, exc, *, base_delay, max_delay)
  -> FailureDecision(log_traceback, delay_seconds, consecutive_failures)`, `record_success(name) -> previous streak length`,
  `get_loop_status() -> {name: {state ok|failing, consecutive_failures, last_error_class, last_error_at, last_success_at}}`
  (ISO-8601 UTC strings; only exception CLASS names, never messages), `reset()`, plus helpers `note_failure` / `note_success`
  that apply the logging policy (ERROR + traceback, or WARNING one-liner with `consecutive_failures`, `error_class`,
  `retry_in_seconds`, `traceback_suppressed`; one INFO "recovered" line with `failures_before_recovery`).
- Policy: full traceback on failure #1 of a streak, then every 50th (`TRACEBACK_EVERY`) or every 600 s
  (`TRACEBACK_INTERVAL_SECONDS`); delay = `base * 2**(n-1)` capped at `max(cap, base)` (first retry keeps the normal interval);
  reset on the first success.
- Loop names in `get_loop_status()` (for `/healthz`): `rotation_tick`, `webhook_worker`, `maintenance`; the tick's best-effort
  sub-steps report as `rotation_tick.advance`, `rotation_tick.param_refresh`, `rotation_tick.heartbeat`.
- `rotation/tick.py`: `_tick_loop` backs off (5, 10, 20, 40, 60, 60 ... s; cap `BACKGROUND_BACKOFF_MAX_SECONDS`), normal interval
  on success. The swallowed inner failures (param refresh, heartbeat, per-queue advance) go through the same policy; the per-queue
  failures are aggregated to ONE record per pass (first failing queue + `failed_queues` count). Heartbeat semantics (DR-2) and
  success-path timing are unchanged.
- `webhooks/delivery_worker.py`: `_worker_loop` backs off from `poll_interval` (2, 4, 8, 16, 32, 60 s). While failing it waits on
  `stop_event` only, so `wake()` (called by every publish) cannot defeat the back-off; `stop()` still exits promptly. Success path
  is identical (waits on `wake_event`).
- `maintenance.py`: `_step` now collects failures; `_report_failures` logs them once per pass (same `maintenance.step_failed`
  event + `step` field) under the shared policy, and `maintenance.recovered` on the first clean pass. Cap = the normal interval, so
  no back-off (hourly).
- `config.py` / `.env.example` / `tests/test_config.py`: new `BACKGROUND_BACKOFF_MAX_SECONDS` (default 60, > 0).
- Tests `tests/test_background_failure_backoff.py` (15): registry unit tests (first traceback, every 50th, 10 min, delay growth
  and cap, no-backoff cap, recovery, status without messages, setting); loop tests with an injected session factory raising
  `OperationalError("no such column: task_queues.archived_at")` for 120 passes with `asyncio.wait_for` replaced to record delays:
  exactly 3 tracebacks (#1, #50, #100), one line per failure, delays 5/10/20/40/60/60..., status failing with the streak count,
  a single "recovered" record, back to the normal interval; heartbeat failure reported without failing the tick; worker `wake()`
  spam does not defeat the back-off (real timing, <= 4 passes in 0.4 s); maintenance steps and a crashing maintenance pass.
- `tests/conftest.py`: autouse `_reset_loop_health` fixture (registry is global state).

## T-133 - hermeticity guard
- `tests/conftest.py`: session-scoped autouse `_hermetic_repo_root_db_guard`. Two layers, it never reads, deletes or modifies the
  live DB files:
  1. wraps `sqlite3.connect` (the call aiosqlite/SQLAlchemy make for every connection) for the whole session: opening a file
     directly in the repo root whose name ends in `.db` raises `AssertionError` at the offending line AND is recorded, so a test
     that swallows the error still fails the run at session teardown. Keyed on what THIS session opened, so the user's live
     server changing mtime/size of `agentboard.db*` during a run cannot cause a false alarm (the reason a before/after
     mtime+size comparison was rejected).
  2. a repo-root `*.db`, `*.db-wal`, `*.db-shm`, `*.db-journal` that exists at the end but not at the start fails the run
     (catches subprocesses the wrapper cannot see); pre-existing files are intentionally not compared.
- `tests/test_hermeticity_guard.py` (3 tests): guard installed, target resolution (relative, `Path`, `file:` URI, `:memory:`),
  tmp-path/memory DBs unaffected (even one named `agentboard.db`).
- Proof (scratch copy under the scratchpad `guardproof/`, not committed): a test using the default `DATABASE_URL`
  (`./agentboard.db`) FAILED at `sqlite3.connect` with the guard message; a test that swallowed the same error passed but the run
  ended with `ERROR at teardown ... hermeticity guard (T-133): tests opened repo-root database file(s): ['agentboard.db']; and
  created repo-root database file(s) during the run: ['scratch_proof.db']` (the second from a subprocess); exit code 1.
- **Real finding on the live tree:** with the guard, `tests/test_models.py::TestAppBoots::test_healthz_ok` failed: fixer-13's new
  `/healthz` runs a DB check and `create_app()` with default settings opened the repo-root `agentboard.db` (the T-119 masking
  pattern). That is fixer-13's file/behaviour (`app.py` healthz) - the test must inject an in-memory session (or settings with a
  temp DB) instead. See the gate result in the report.

## Gate (final tree, fixer-13 edits included)
- `ruff check src tests examples`: All checks passed! `ruff format --check`: 132 files already formatted.
- `mypy src`: Success, 71 files. `mypy tests examples`: Success, 61 files.
- Whole suite x2: `1928 passed, 17 skipped, 4 warnings` (67.85 s) and `1928 passed, 17 skipped, 4 warnings` (69.31 s).
  (Earlier mid-run failures of `test_models::test_healthz_ok` / `test_platform` were the guard catching fixer-13's in-flight
  `/healthz` change; gone on the final tree.)
- Processes: none started by fixer-14; the user's server (PID 83656) and repo-root `agentboard.db*` untouched.
