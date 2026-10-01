# Gate M - verifier-m (T-137, T-139, T-135)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-01 (local). Scratch: `.../scratchpad/m/`. Read-only on the repo.

## Verdict

| Task | Result |
|---|---|
| T-137 README fixes | **PASS** |
| T-135 README startup / pitfall | **PASS** (drift from gate-l is fixed) |
| T-139 invalid config -> clean error | **PASS** |

## Gate

- `ruff check src tests examples`: All checks passed. `mypy src`: 71 files OK. `mypy tests examples`: 65 files OK.
- Whole suite once: **2021 passed, 17 skipped, 0 failed** (73.1 s).
- `tests/test_admin_invalid_config.py`: **19 passed** (the owner log says 18; counts the file as it is now, no failure).
- Repo-root `agentboard.db` / `-shm` / `-wal`: 1790785830/167936, 1790789110/32768, 1790789110/0 before and after. User's server 83653/83656
  still running on :8000, untouched.

## T-137 / T-135 (scratch copy, only `.env` change: `PORT=8788`; README/REST examples hard-code 8000, so URLs adapted to 8788)

"Starting everything, step by step" verbatim: `uv sync` ok; `cp .env.example .env`; Fernet key (44 chars) pasted; `uv run python -m agentboard.main`
-> `/healthz` **200** (`status ok, db ok, schema ok`, all 6 loops ok); `/ui/` **200**; register via the README `KEY=$(curl ...)` -> key `ab_...` (55 chars);
`/` with the key 200; `/llms.txt` **200**; `uv run python -m agentboard.admin list-agents` (same dir, same `.env`) -> prints the `database:` line
(scratch path) and the registered agent, rc 0. `claude mcp remove/add` not executed (would alter the user's Claude config).

Stale-DB section verbatim, with a copy of the user's v1.0 DB (sha1 361e595f... identical to the repo-root file copy):
- `uv run python -m agentboard.main` -> **exit 3**, no listener, lists drift (43 differences), names cause and remedy, mentions `SCHEMA_CHECK`.
- `db-check` -> `schema drift: 43 difference(s)`, rc 1.
- plain `db-reset-dev` -> `error: refusing: it holds 1 agent(s) and 0 queue(s) ... re-run with --force`, rc 1 (matches the README wording).
- `--force` and plain `db-reset-dev` while a server held the file (SCHEMA_CHECK=warn server, since a strict one cannot run on a stale DB):
  both `refusing: ... is open in another process (pid N). Stop the server first`, rc 1.
- Stopped the server, `db-reset-dev --force` -> moved db/-wal/-shm to `agentboard.db.bak-20260930T181511Z[-wal|-shm]` (backup 167936 bytes = the stale file),
  fresh schema; `db-check` -> `schema OK`, rc 0; start -> `/healthz` 200.

Proxy pitfall (12 registrations, distinct `X-Forwarded-For`, fresh DB per form, :8788):

| Form | Result |
|---|---|
| `uv run python -m agentboard.main` | 10x 201, then 429, 429 |
| `uv run uvicorn agentboard.main:app --port 8788` (plain) | 12x 201 (limit bypassed) |
| `uv run uvicorn agentboard.main:app --no-proxy-headers --port 8788` | 10x 201, 429, 429 |
| `uv run uvicorn --factory agentboard.app:create_app --no-proxy-headers --port 8788` | 10x 201, 429, 429 |

README (lines 39-51) names plain `uv run uvicorn agentboard.main:app --port 8000` as "Do not use", explains why (proxy-header trust on, spoofable per-IP limit,
measured 12/12), recommends `python -m agentboard.main`, and lists both safe uvicorn forms (both confirmed). `HOST`/`PORT` note is accurate (the uvicorn forms take
`--host/--port`). Note: the user's running server (83653) is exactly the plain form, so the warning applies to it.

Wording notes (minor, none blocking, none wrong):
1. Stale-DB step 1 "Stop the server" is moot right after a refused start (the strict server already exited 3); it matters only if a server is running on an already
   fine DB or was started with `SCHEMA_CHECK=warn`. Harmless.
2. Steps 4-6 and the REST/MCP examples hard-code `127.0.0.1:8000`; a user who changes `PORT` in `.env` must adapt them (the README does not say so). Minor.
3. `uv run uvicorn ...` forms are only safe because of the flag; the README says so clearly. `claude mcp add` step left unexecuted by me (wording unchanged, plausible).

## T-139 (scratch copy)

`ENV=prod API_KEY_PEPPER=short-secret-xyz` (env vars) and again via `.env` (plus `WEBHOOK_SECRET_ENC_KEY=not-a-fernet-secret-abc`,
`DATABASE_URL=...secret-db-url-qqq...`): `list-agents`, `show-agent`, `disable-agent`, `enable-agent`, `rotate-key`, `db-check` each print exactly one stderr line
`error: invalid configuration: ENV=prod configuration is unsafe: API_KEY_PEPPER must be set to at least 32 characters; [WEBHOOK_SECRET_ENC_KEY entry 1 is not a valid Fernet key;] ALLOWED_HOSTS must not contain '*'`,
stdout empty, **rc 2**, no `Traceback`; grep for `short-secret-xyz`, `not-a-fernet`, `secret-db-url-qqq`: 0 hits in stdout+stderr.
`db-reset-dev` and `db-reset-dev --force` under ENV=prod with the invalid config: `error: refusing to reset the database with ENV=prod`, rc 1, nothing touched.
Non-prod field error (`PORT=abc-secret-port`): `error: invalid configuration: PORT: Input should be a valid integer, unable to parse string as an integer`, rc 2 (input value not echoed).
argparse usage errors unchanged (rc 2 with usage). `tests/test_admin_invalid_config.py`: 19 passed.

## Processes

All started and stopped by PID (see `agent-logs/verifier-m.md`); :8788 free; no `pkill`; no `rm`; user's 83653/83656 and repo-root DB untouched.
