# Gate L - verifier-l (T-130, T-131, T-132, T-133, T-135)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-01 (local). Scratch: `.../scratchpad/l/`. Read-only on the repo.

## Verdict

| Task | Result |
|---|---|
| T-130 startup schema check + `/healthz` | **PASS** |
| T-131 `db-check` / `db-reset-dev` | **PASS** |
| T-132 background-loop backoff | **PASS** |
| T-133 hermeticity guard | **PASS** |
| T-135 README startup / pitfall | **PASS with doc drift** (2 minor items, below) |

## Gate

- `ruff check src tests examples`: All checks passed. `mypy src`: 71 files OK. `mypy tests examples`: 64 files OK.
- `node --test tests/test_ui_js/*.test.mjs`: 130 pass / 0 fail.
- Whole suite x2: **2002 passed, 17 skipped, 0 failed** (69.6 s, 71.7 s).
- Repo-root `agentboard.db` / `-wal` / `-shm` mtime+size identical before, after suite 1, after suite 2 and at the end
  (1790785830/167936, 1790789110/32768, 1790789110/0). User's server PIDs 83653/83656 still running, untouched.

## T-130 (copy of the user's v1.0 DB, port 8786)

- Strict (default): exit code **3**, no listener. Log line `schema.drift_detected` (CRITICAL, 43 differences) and the
  `SchemaDriftError` message lists every difference (first: `agents.disabled_at: column is missing ...`), names the DB,
  the cause, the dev remedy (`python -m agentboard.admin db-reset-dev`, or delete the SQLite file), the prod remedy and
  the `SCHEMA_CHECK=warn|off` escape hatch. Copy's sha1 unchanged (361e595f... before/after).
- `SCHEMA_CHECK=warn`: starts; `/healthz` = **503** `{"status":"degraded","db":"ok","schema":"drift","loops":{...}}`; register =
  500 with `request_id=req_4e8bc9e4...`, and the log has `unhandled_exception` with the same `request_id`
  (ends `table agents has no column named disabled_at`). One CRITICAL drift report.
- `SCHEMA_CHECK=off`: starts, `schema: unchecked`, one `schema.check_skipped`, and (documented) one `schema.drift_suspected`
  when a startup step fails on a DB error; register 500; `/healthz` 503 `degraded` once loops fail >= 3 times.
- Fresh DB: `/healthz` **200** `{"status":"ok","db":"ok","schema":"ok","loops":{...all ok}}`, register 201, no ERROR/CRITICAL lines.
- Unusable DB: start on a DB in a dir with no write permission (file absent) refuses to start (`unable to open database
  file`, nothing listens). For a live 503: server healthy, DB files moved away and dir chmod 500, 12 concurrent `/healthz`
  (forces new pool connections): 5 answered **503** `{"status":"unavailable","db":"unavailable",...}`, log
  `healthz.db_unavailable error_class=OperationalError`.
- Secrets: bodies contain only fixed words, counts, ISO times and exception CLASS names (no message, URL, table, key: grep 0).

## T-131

- `db-check`: exit 0 (`schema OK`, fresh), 1 (`schema drift: 43 difference(s)` + lines, also while a server holds the file,
  read-only), 2 (missing file; in-memory DB). Missing file is not created.
- `db-reset-dev`: with a valid `ENV=prod` config -> `error: refusing to reset the database with ENV=prod`, exit 1, nothing moved.
  Non-empty without `--force` -> refused ("holds 1 agent(s) and 0 queue(s) ... re-run with --force"), exit 1.
  While my own server held the file: refused for both with and without `--force` (`open in another process (pid N). Stop the
  server first`), exit 1, file unchanged.
- `--force` on the stopped copy: db/-wal/-shm moved to `off.db.bak-20260930T180152Z[-wal|-shm]`; backup sha1 == the
  pre-reset copy (13d89977...); fresh schema created; `db-check` 0; server starts in strict mode; `/healthz` 200; register 201.

## T-132

- `tests/test_background_failure_backoff.py`: 15 passed (plus schema_check/admin_db/hermeticity: 80 passed together).
- Warn-mode server on the drifted copy, ~95 s: tick = 1 traceback + 4 one-line WARNINGs (5, 10, 20, 40 s backoff),
  worker = 1 traceback + 5 one-liners (2, 4, 8, 16, 32 s), maintenance 1 (hourly). Startup recovery/recompute: 1 traceback each.
  Before (register-500 report): ~40 tracebacks/min. `/healthz` lists `rotation_tick` (5 failures), `webhook_worker` (6),
  `maintenance` (1) as `failing`, class `OperationalError` only.

## T-133

- `tests/test_hermeticity_guard.py`: 3 passed. Code read: the guard wraps `sqlite3.connect` and raises `AssertionError`
  BEFORE connecting for any repo-root `*.db` path, so it never opens, reads, modifies or deletes the live file; layer 2 only
  lists directory names. Independent proof in a scratch repo copy: a test opening `agentboard.db` FAILED at the guard; a test that
  swallowed the error passed but the run ended "1 failed, 2 passed, 1 error" (teardown error); a subprocess that created
  `newthing.db` was detected; the copy's DB sha1 unchanged.

## T-135 (scratch copy, `.venv`/`*.db*`/`graphify-out` excluded)

README steps verbatim: `uv sync`, `cp .env.example .env`, Fernet key pasted into `WEBHOOK_SECRET_ENC_KEY`, `uv run python -m
agentboard.main` -> `/healthz` 200, register 201 (key), `/ui/` 200, `/llms.txt` 200, create queue 200/201, `/` with key 200.
Only change: `PORT=8000` -> `8786` in `.env` (README/REST examples hard-code 8000; the user's server owns it).
Stale-DB section executed: v1.0 file -> start exit 3; `db-check` lists drift; `db-reset-dev` refused (1 agent); `--force` ->
`.bak-<UTC>` + fresh schema, `db-check` 0. Proxy-header pitfall measured (12 registrations with distinct `X-Forwarded-For`):
`uvicorn agentboard.main:app --port` -> 12x 201 (per-IP limit bypassed); `python -m agentboard.main` -> 10x 201 then 429;
`uvicorn --factory agentboard.app:create_app --no-proxy-headers` -> 10x 201 then 429.

Doc drift (minor, fixer owned, `README.md`):
1. "Upgrading / stale dev database" shows `db-reset-dev` without `--force`; a DB with any agent (the user's has 1) is refused.
   The refusal message is clear and the Operator CLI section explains `--force`, but the stale section should say it.
2. The Launch-commands note never names the plain `uvicorn agentboard.main:app` form (what the user ran) nor says uvicorn's
   default keeps proxy headers ON (proven above); it only says "must use the factory ... `--no-proxy-headers`". The
   `agentboard.main:app --no-proxy-headers` alternative (module docstring) is not mentioned.

## Observations / new defects (none blocking)

- LOW (`src/agentboard/readiness.py`): `/healthz` only proves a pooled connection answers `SELECT 1`; if the DB file is moved/deleted
  under a running server, requests served by an existing pooled connection still report ok (and writes go to the unlinked inode).
  New connections do 503 correctly.
- LOW (`src/agentboard/admin.py`/`config.py`): `ENV=prod` with an otherwise invalid prod config makes every admin command (incl.
  `db-reset-dev`) die with a raw pydantic traceback before reaching its ENV=prod refusal; with a valid prod config the refusal is clean.
- INFO: T-136 confirmed benign here (strict refusal left the copy byte-identical because no table was missing).
- INFO: `db-reset-dev --force` checks the "held open" guard before the `--force` data guard (fine).

## Processes

Started and stopped by PID: 88683/88685 (warn), 88852/88854 (off), 89051 + shpid (fresh), 89181/89183 (live), 89410 (T-135),
89526, 89566, 89611 (pitfall). None alive; :8786 free. Never ran `pkill`. User server 83653/83656 and repo-root DB untouched.
