# fixer-15 (T-137, T-139)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## T-137 - README (`README.md` only)
- Launch note: `python -m agentboard.main` recommended (host/port from `.env`, default 127.0.0.1:8000). Plain
  `uv run uvicorn agentboard.main:app --port 8000` named as the wrong way (proxy-header trust on; gate-l: 12/12 spoofed
  registrations succeeded vs limit 10). Both safe uvicorn forms documented and MEASURED on :8787 in a scratch copy
  (12 registrations with distinct `X-Forwarded-For`): plain `main:app` 12x 201; `main:app --no-proxy-headers` 10x 201 then 429;
  `--factory agentboard.app:create_app --no-proxy-headers` 10x 201 then 429; `python -m agentboard.main` 10x 201 then 429.
  Note added that uvicorn does not read HOST/PORT from `.env`.
- New "Starting everything, step by step" block (setup, start, `/healthz`, `/ui/`, register, `/llms.txt`, optional demo / MCP
  re-point / admin CLI, one process runs everything); links instead of duplicating sections.
- Stale-DB section: 3 steps (stop server -> `db-check` / `db-reset-dev --force` -> start), guards and backup naming explained.
- Operator CLI section: one sentence on the clean invalid-configuration error (T-139).
- Verified verbatim in a scratch copy (`.venv`, `*.db*`, `graphify-out` excluded; only change `PORT=8787` in `.env`): uv sync,
  cp .env.example, Fernet key, start, `/healthz` 200, `/ui/` 200, `/llms.txt` 200, register -> key, `admin list-agents` (same
  .env); stale v1.0 DB: start exit 3, `db-check` 43 differences, plain `db-reset-dev` refused (1 agent), reset while the server
  ran refused, after stopping it `--force` -> `.bak-<UTC>` (+ -wal/-shm) + fresh schema, `db-check` OK, server restarted 200.
  `claude mcp remove/add` NOT executed (would change the user's Claude config); wording unchanged from the verified MCP section.

## T-139 - clean error for an invalid configuration (`src/agentboard/admin.py`; `config.py` untouched)
- `main()` parses argv first (usage errors unchanged), then `get_settings()`; `ValidationError` ->
  `error: invalid configuration: <messages>` on stderr, exit 2, no traceback. `run()` does the same when called without settings.
  Messages are pydantic `msg` only (never input values); secret settings (`api_key_pepper`, `webhook_secret_enc_key`,
  `database_url`) are reduced to `<NAME>: is invalid`. Model-level (prod fail-fast) messages are passed through
  (`ENV=prod configuration is unsafe: API_KEY_PEPPER must be set ...; WEBHOOK_SECRET_ENC_KEY must be set ...; ALLOWED_HOSTS ...`).
- `db-reset-dev` with an invalid config: a small `_EnvProbe(BaseSettings)` reads only `ENV` (env + `.env`, same as `Settings`);
  `ENV=prod` -> `error: refusing to reset the database with ENV=prod`, exit 1 (same as with a valid prod config), nothing touched.
- Tests: new `tests/test_admin_invalid_config.py` (18 tests: every command, secret values absent, `.env` source, field-level error,
  usage error precedence, db-reset-dev prod refusal with invalid/valid config, non-prod invalid config, in-process main/run).

## Gate
ruff check/format clean; `mypy src` and `mypy tests examples` clean; whole suite x2: 2021 passed / 17 skipped / 0 failed (both runs);
repo-root `agentboard.db*` mtimes unchanged; no process of mine alive (scratch servers stopped by PID; :8787 free); only the
user's 83653/83656 remain, untouched. Never used `pkill`.
