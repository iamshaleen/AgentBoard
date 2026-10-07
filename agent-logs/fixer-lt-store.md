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

## T-213 (run shortened to 10 min)
- `profile.RUN_MINUTES = 10` (SMOKE 5); profile tests updated (4 independent wakes, ~3 regular checks, quarantine < half the run).
- New `schedules/schedule-10min.json` (15-min and smoke files kept). Tests in `examples/live_test/tests/test_livetest_store.py` (store tests moved there by T-211; run with `uv run --project examples/live_test pytest`).
- Arithmetic (seconds from run/start; interval 180, lease 150, claim->corroboration ~150 s from the smoke, belief +25 s):
  - AB fetches per product: C1 ~15 s (worst 45); next >= 180 + 25 (publish after fetch) + 3 + 0..15 + 10 = 220..250 s later: C2 233..250 s (slow turns ~270), C3 455..510 s (slow ~530). Three checks per product.
  - Non-publisher belief of an onset first seen at C2: publish 4:18..4:55 + 150 + 25 = 6:55..7:50. Independent wakes 0/180/360/540.
  - 0: lamp 3999 + stock 0 (decoy; seen by C1 and the 0 s and 180 s wakes). 75: kettle 6499 (onset 1; after C1, seen by C2). 200: lamp stock 5 (onset 2; after the 180 s wake, 33 s before the earliest C2; belief 6:55..7:50, run ends 10:00). 450: kettle 8999 (loss; after onset-1 belief nominal 7:20, before the earliest C3 7:35; worst case overlaps onset-1 belief by < 30 s).
  - Not fitted: a lamp loss (would need to follow the lamp-onset belief up to 7:50 and precede C3 7:35: no room) and a second decoy seen by AgentBoard (no check between C1 and C2).
