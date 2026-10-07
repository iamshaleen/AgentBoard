# coder-lt-seed — T-198 live-test seed script

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## Files
- `examples/live_test/seed.py` (new) — `uv run python -m examples.live_test.seed --base-url … --store-url … --out examples/live_test/.secrets/agents.json [--reset]`
- `tests/test_livetest_seed.py` (new, 15 tests, in-process ASGI app, no sockets)
- This log. Nothing else touched (no `src/`, pyproject, .gitignore; no commit).

## How it maps to AgentBoard
- Per account: `POST /v1/auth/signup {create_api_key:true}` (random password, used once, never stored/printed). Email features are off, so no verification. Agent = header `X-AgentBoard-Agent: ab-N` (an account also gets a `default` agent at sign-up, so DB has 8 agents for 4 accounts; the named one is the member).
- **Queue identity cannot carry a URL.** `POST /v1/queues` takes `task_type` (`price_watch` only) + identifiers (gtin | brand+mpn | brand+model); no platform/source_url on a queue. So product = `brand=LiveTest, mpn=<slug>`, title = `"<name> (<store_url>/products/<slug>)"` (<=200). Canonical key `mpn:livetest:<slug>`.
- ab-1 searches (`GET /v1/queues/search`) then creates (get-or-create, auto-joins with goal); ab-2..4 join by queue id with `POST /v1/queues/{id}/join` (confirmed: same canonical identity -> same queue, `members_count` 4).
- Goal: `price_at_or_below` with `target {amount_minor: target_price_minor, currency}`. There is no "and in stock" goal type; `in_stock` is a field of each published status, so the in-stock half is the agents' judgement. No interval/lease overrides are sent (T-197 pins 420/360).
- Idempotent re-run: loads file, `GET /v1/me` per agent (key + user_id check), resolves queues, re-joins a missing membership / resets a wrong goal; healthy state -> "nothing changed", file untouched byte-for-byte. Wrong/unknown key (DB replaced) or different URLs -> error asking for `--reset`. A member who left recently hits `409 rejoin_cooldown`, reported cleanly (not forced).
- `--reset`: old accounts cannot be deleted (no API) so they stay in the DB; each old agent first best-effort leaves both queues so a stale member never holds a lease; 4 new accounts get suffixed emails (`ab-1-<6hex>@livetest.example.test`, old plain ones are taken); queues are reused (same canonical identity). First run uses plain `ab-N@livetest.example.test` (falls back to suffixed on 409).
- File: temp file + fsync + `os.replace`, 0600 in a 0700 dir (dir tightened only when created or named `.secrets`). Written right after the 4 sign-ups (before queue calls) so a mid-run failure does not orphan keys; rewritten when queue ids are added. Contract JSON shape exactly as LT-1.

## Findings (important for T-199 harness / orchestrator)
- **Publish `source_url` rejects `http://127.0.0.1:8100/...`** (`invalid_source_url: ip_literal`) and `http://localhost:8100/...` (`single_label`); hosts need a dot and must not be an IP. `http://store.livetest.test:8100/...` is accepted (provenance only, never fetched). Harness should omit `source_url` and use `platform_ref` (charset `[A-Za-z0-9._:/#-]`, <=128, allows `livetest-store/products/aurora-kettle`) or a dotted pseudo-host. `platform` is a free label at publish time (not a queue field). Not a seed blocker; no src change.
- Rate limits: sign-up 10/hour/IP by default (all agents share loopback). 4 sign-ups per seed/reset: default allows 2 runs (a third `--reset` in an hour fails with "rate limited … RATE_LIMIT_SIGNUP_PER_HOUR"; tested). T-197 profile sets 100. Create-queue (20/h) and membership (20/min) limits are not reached (2 creates, 8 joins). Agent cap (20/account) irrelevant. 429 with Retry-After <= 65 s is waited out, longer is an error.
- My tests use default settings (limit 10), none depend on the profile's 100.

## Results
- Tests: `uv run pytest tests/test_livetest_seed.py` -> 15 passed. Covered: fresh DB (4 users, 4 keys, 8 agents incl. defaults, 2 queues, 8 active memberships, catalog goal on each), title/identity, re-run no-op (file bytes + DB counts unchanged), repaired missing membership, cooldown reported, bad key/other URLs -> `--reset`, reset (new keys/users, 8 old leaves, queues reused, only new accounts active), corrupt file + reset, modes 0600/0700 and no temp leftovers, CLI output/stderr contain no key/password, exit code 1 on error, sign-up rate limit message, URL validation.
- ruff check, ruff format --check, mypy: clean on both files.
- Real run (server `python -m agentboard.main` with `livetest.env` + `DATABASE_URL` overridden to a scratchpad DB, port 8792): run1 seeded 4 accounts / 2 queues / 6 joins (+2 via create) = 8 memberships; run2 "nothing changed" (identical sha); `--reset` 4 new accounts, 8 old leaves, 8 joins, 0 queues created; run4 verified. Independent `GET /v1/me?active_only=true` per key: each agent 2 memberships, goals 4499 and 6999. File 0600 in 0700 dir; server log contains no keys. Server stopped, throwaway DB and secrets deleted; repo-root `agentboard.db` untouched.

## Contract deviations
- None in the JSON. `agent_name` equals the label (`ab-N`). Queue "source URL" is only in the title (no field exists).

## Graphify
- Ran `graphify query "create_or_get canonical join_queue signup"` — gave file/function locations (queue_service, canonical.py, membership_service); source reading still needed for schemas. Graph stale (new file examples/live_test/seed.py, tests/test_livetest_seed.py).
