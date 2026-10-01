- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# fixer-2 log - SQLite transaction handling (BEGIN IMMEDIATE) + hygiene

## Status
db.py change, new tests, hygiene items DONE. **Whole suite is NOT green with the change**: 4 deterministic
failures + 1 timing-flaky test in other agents' files (details + recommended owners below). Not edited (out of my
allowed file list). Decision needed from the orchestrator.

## Problem evidence (BEFORE, legacy pysqlite transaction handling) - scripts in scratchpad `measure.py`
(a) SAVEPOINT as first statement, then outer rollback (temp-file DB, raw SQL): row PERSISTED (count 1). With a
    DML before the SAVEPOINT: row rolled back (count 0). Confirms the latent hole.
(b) "database is locked": a plain SELECT-then-UPDATE racer (20 concurrent x 15 rounds) gave 0 lock errors pre-fix,
    and so did 30 concurrent HTTP GETs on a due queue x 40 rounds (1200 x 200, 0 `rotation.advance_retry`; FX-5's
    retry hides it anyway). Root cause of the lock errors is the SAVEPOINT quirk: a SAVEPOINT-first unit opens a
    deferred read transaction, so a read followed by a write inside it must upgrade its lock. Reproducer
    (BEGIN; SAVEPOINT; SELECT; UPDATE; RELEASE, 20 concurrent x 15 rounds): **252 of 300 (and 251/300 on a
    repeat) failed with `database is locked`**, 48-49 succeeded.
(c) throughput, GET /v1/queues/{id} via httpx.ASGITransport, temp-file DB, general_read rate limit lifted
    (200 sequential + 50 concurrent), 3 alternating runs each:
    legacy : seq 0.465/0.475/0.473 s (p50 2.29-2.34 ms, ~421-430 rps); 50 concurrent 0.150/0.153/0.161 s
    fixed  : seq 0.502/0.524/0.523 s (p50 2.48-2.59 ms, ~382-398 rps); 50 concurrent 0.532/0.432/0.320 s

## Change (src/agentboard/db.py only)
- New `_install_sqlite_listeners(engine)` (called from `build_engine` only when dialect == sqlite; Postgres unaffected):
  - `connect`: `dbapi_connection.isolation_level = None` (aiosqlite adapted connection forwards to sqlite3),
    then pragmas. Pragmas kept (foreign_keys, WAL, busy_timeout=5000, synchronous=NORMAL); `busy_timeout` now runs
    FIRST so the WAL switch also waits when the DB is busy.
  - `begin` event: `conn.exec_driver_sql("BEGIN IMMEDIATE")` (docs recipe uses plain BEGIN; IMMEDIATE takes the write
    lock up front so a busy DB waits on busy_timeout instead of failing the lock upgrade).
  - Comment cites SQLAlchemy "Serializable isolation / Savepoints / Transactional DDL" (sqlite dialect docs) and
    states the trade-off (write txns and read-only sessions serialised; single-process MVP DB).
- Module docstring mentions the explicit BEGIN IMMEDIATE.
- `tests/conftest.py` untouched: its `db_engine` (shared in-memory StaticPool, plain create_async_engine) does not
  use the listeners; `file_engine` uses `build_engine` and therefore does.

## Evidence AFTER
(a) savepoint_first persisted rows after outer rollback: **0** (was 1).
(b) SAVEPOINT-first read-then-write racers: 300/300 ok, **0 locked** (was 252/300 locked); plain racers 0 locked;
    cold-pool racers 0 locked; API race 1200 x 200, 0 retries.
(c) see numbers above: sequential reads ~9% slower (p50 +0.2 ms); 50-way concurrent reads 2-3.5x slower wall time
    (0.15 s -> 0.32-0.53 s, i.e. still ~100-150 rps under a 50-way burst). Not pathological. If it matters later,
    proposal (NOT implemented): a read-only session variant (e.g. `get_session(readonly=True)` using plain BEGIN /
    autocommit for GET routes that do not advance rotation) - note `load_queue(advance=True)` writes on GETs, so it
    only helps `advance=False` routes.

## Tests (tests/test_db_transactions.py, 8 tests)
SAVEPOINT-first / after-DML / failed-savepoint atomicity; concurrent read-then-write racers with and without
SAVEPOINT (no `database is locked`, no lost update: counter == racers*rounds); SQLite engine emits `BEGIN IMMEDIATE`
first, `isolation_level is None`, `in_transaction`, pragmas foreign_keys=1/busy_timeout=5000/journal_mode=wal;
Postgres (asyncpg URL, never connected) gets no `begin` listener and no extra pool `connect` listener vs a bare
engine; SQLite engine has +1 begin and +1 connect. Verified fail-before: with the listener body reverted to legacy,
5 of 8 fail (savepoint-first, both racer variants, both listener tests); after: 8 pass, x3 runs 8 passed.

## Hygiene
- `src/agentboard/api/ebhooks.py`: 0 bytes, grep (excluding graphify-out/.venv/__pycache__) found no references
  other than agent-logs prose; deleted by literal path.
- `src/agentboard/services/__init__.py` docstring rewritten to the actual layout (agent/queue/queue_params/membership/
  status/flag services, exceptions from `agentboard.errors`).

## Gate
- `uv run ruff check .` -> All checks passed!
- `uv run ruff format --check .` -> 118 files already formatted
- `uv run mypy src` -> Success: no issues found in 64 source files
- `uv run pytest tests/test_db_transactions.py -q` x3 -> 8 passed (x3)
- whole suite run 1: `4 failed, 1692 passed, 17 skipped` ; run 2: `5 failed, 1691 passed, 17 skipped`
  (logs: scratchpad `fixer2_full.log`, `fixer2_full2.log`). Expected with no regressions: 1696 passed.

## Failures caused by the change (all in files I may not edit)
Baseline (legacy listeners, same tree) passes all of these; verified by temporarily reverting the listeners.
1. tests/test_rotation.py::TestRaces::test_stale_plan_lost_guard_rolls_back_miss_and_quarantine,
   tests/test_status_service.py::TestIdempotency::test_identical_request_finishing_mid_flight_is_a_replay,
   tests/test_status_service.py::TestTransaction::test_lost_guard_rolls_back_the_insert_no_orphan_row:
   deterministic, `sqlite3.OperationalError: database is locked` at `BEGIN IMMEDIATE`. Each test holds one open
   transaction (session_b / the publish session, which already read) while a SECOND session writes and commits in the
   same task, to force a lost `rotation_version` guard. With write-serialised SQLite that interleaving cannot exist
   (the second session waits 5 s on busy_timeout, then errors). The guard is still real on Postgres. Suggested fix
   (owners of those tests): run these three on an engine without the SQLite listeners (e.g. a `legacy_file_sessionmaker`
   fixture in conftest that builds a bare `create_async_engine` file engine), or simulate the lost guard within one
   transaction.
2. tests/test_flags.py::TestDisputeThreshold::test_concurrent_flags_dispute_exactly_once: deterministic,
   `[1, 3, 3, 4] != [1, 2, 3, 4]`. Real (latent) service bug exposed: `flag_service._flag` commits, then re-reads
   the row (`session.get(..., populate_existing=True)`) and reports `refreshed.flags_count`, so a racing flag's
   increment can be reported as this caller's count. Fix: report the `RETURNING` value (`flags_count` local) captured
   in the SAVEPOINT instead of the post-commit re-read.
3. tests/test_demo_agent.py::test_concurrent_run_loops_terminate_with_one_purchase_each: FLAKY with the change,
   ~30-40% failure (6/15, 4/20 in two batches; 0/25 with legacy listeners). All HTTP 200/201, no locked errors;
   one agent runs out of its `max_steps=60` poll budget / leaves before its turn (once a 429 general-read limit was
   hit) because the serialised DB shifts the relative pace of the three agents. Timing-sensitive test design
   (owner: coder-demo/tests): raise `max_steps` or make the loop wait for its turn deterministically.

## Notes for the orchestrator
- FX-5's `api/operations.load_queue` retry is now redundant (0 retries observed post-fix) but harmless; can be
  removed later (together with `TestConcurrentAdvanceRetry`, which only monkeypatches the error).
- Webhook delivery worker already avoids holding a session across network calls (`_Snapshot` design), so it will not
  block writers under BEGIN IMMEDIATE. Any code that holds a session open while awaiting a second session on the same
  DB will now wait 5 s and fail (that is failure class 1).
- No security tests, attack scripts or audits were run.
