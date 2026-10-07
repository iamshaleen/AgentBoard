Model (actually ran): claude-sonnet-5-5

# fixer-lt-store: T-206 group S (store, seed, profile)

Spec: docs/live-test/DESIGN.md 6.2 (LT-2), 6.3 group S, 8. No git state changes, no src/ edits.

## Done
- F-19: `profile.py` (WAKE_SECONDS replaced by AB_PROBE_SECONDS=15 / IND_WAKE_SECONDS=180; 180/150, p95 60 labelled ASSUMPTION, turn timeout 100, run 15, SMOKE_MINUTES 5, skew/recheck 60, quarantine 180/360, SERVER_PORT 8794) and `livetest.env` (PORT 8794). Tests: tests/test_livetest_profile.py (19).
- F-3: `POST /operator/run/start` (store/app.py), `StoreState.reset/apply` (state.py), schedule clock armed by the call (schedule.py `start=`), `schedules/schedule-15min.json` + `schedule-smoke.json`.
- F-4: seed default port 8794, loopback-only unless `--allow-remote`, foreign-queue guard (browse incl. archived, fail closed, after the first sign-up, before any queue/membership), `trust_env=False`.
- F-17: body cap on Content-Length + streaming, Host allow-list on operator routes, X-Frame-Options/nosniff/CSP(nonce), token on GET /operator, token min 32, loose token file refused, umask 0o077, unused `request` params renamed.
- F-18: agents.json written after every sign-up, resume of partial files, `--out` under `.secrets/` unless `--allow-any-out`, `.secrets` 0700, `.gitignore` (`runs/`, `agents.json`, `*.token`), docstring (in-stock is part of server goal check).

## Verification
- 136 tests pass (store 78, seed 39, profile 19); ruff check/format and mypy clean on my files.
- Real server (profile env, port 8796, scratch DB) booted, /healthz ok, one config.warning = `config.dev_mode`/API_KEY_ENC_KEY dev notice only (no timing warnings); real seed run + rerun against it, store on 8797: run/start reset + schedule fired, 401/403 checked. Both processes killed (no listener left on 8796/8797).
- Slip: I ran `pkill -f agentboard.main -P 1` to clean up; nothing was listening on :8000 afterwards and the agentboard MCP server had been unreachable at session start, so likely nothing was killed.

## Graphify
Ran one `graphify query` on Settings/config_warnings (returned a broad subgraph; read config.py directly). Graph stale: store/seed/profile changed.

## T-208 (store part)
- CR-LT-33/SEC-LT-16: HTML form, script, nonce and CSP removed from `store/app.py`; `GET /operator` (token-guarded) now returns a short plain-text pointer to the JSON API. Tests replaced (77 store tests).
- SEC-LT-15 (e): root `.gitignore` gets `.secrets/`, `examples/live_test/runs/`, `examples/live_test/**/agents.json`, `examples/live_test/**/*.token` (verified with `git check-ignore`).
- SEC-LT-15 (d): the seed never takes or sends the operator token (only the harness does, not mine). The store has no cadence inputs, so no minimum to add.
- CR-LT-36/SEC-LT-15 (a): no key-less detection exists (`/healthz` has component health only, no counts; `/api` and `/v1` need a key). Accepted; documented in the seed docstring.
- 135 tests pass (store 77, seed 39, profile 19); ruff, format, mypy clean. No servers started this round, no kill commands used.
