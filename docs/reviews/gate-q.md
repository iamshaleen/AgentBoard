# Gate Q: WP-ACCOUNTS (T-152) + WP-UI §10 (T-148) + T-159 / T-162 / T-165 / T-163

Verifier: verifier-q, model **claude-sonnet-5-5 (Sonnet 5.5)**. Date 2026-10-01. Branch `claude/fervent-tesla-lpumyv`,
tree = `6e862e0` + uncommitted edits. Read-only on source/tests/docs. Live server on **8781 only** (PIDs recorded in my
scratchpad `vq/server.pids`, all killed; stub on 8781 for the consensus spot-check, killed). Throwaway DB in the scratchpad.
`graphify-out/` untouched (graph is stale for both packages; a graphify-runner must refresh it).

## Verdict

**PASS** on all eight items. No blocker. 1 Medium and 3 Low defects (below), none against an acceptance criterion as written.

| # | Item | Result |
|---|---|---|
| 1 | Ownership | PASS (notes) |
| 2 | Suite / ruff / format / mypy | PASS |
| 3 | WP-ACCOUNTS acceptance (live) | PASS |
| 4 | T-159 / T-162 | PASS |
| 5 | WP-UI §10.9 on real server + stub | PASS (one element cannot exist yet, see 5) |
| 6 | Contract guard | PASS |
| 7 | T-163 | PASS |
| 8 | Adversarial read | done, defects D1-D7 |

## 1. Ownership: PASS
- `git diff --name-only 80d9ec2` + `git status --porcelain`: commit `e3ff3c4` (accounts) touches **no** `src/agentboard/ui/**`, `tests/test_ui*`, `docs/UI.md`;
  commit `20df1f8` (ui) touches **only** `ui/**`, `tests/test_ui*`, `docs/UI.md`, `docs/reviews/ui-18/`, `agent-logs/coder-ui.md` (check: `git show --name-only --format= <sha> | grep -v <allowed>` empty).
- Uncommitted: `README.md`, `examples/demo_agent/README.md`, `tests/test_account_logging.py` (new) are accounts-owned (§18.7); `docs/UI.md`, `tests/test_ui_js/account-{api,lib}.test.mjs`, `tests/test_ui_stub/{accounts,server}.py`, `tests/test_ui_stub_contract.py`, `docs/reviews/ui-18/` are UI-owned; `agent-logs/{coder-accounts,coder-ui,orchestrator,tasks}.md` are logs.
- Notes: (a) `src/agentboard/schemas/money.py` (WP-MONEY's file, not in the §18.7 WP-ACCOUNTS list) was edited for T-162 (drop `max_length=16`); in scope of T-162, fine. (b) `agent-logs/{orchestrator,tasks,release}.md` changed by orchestrator commits. (c) coder-ui admits one unscoped `ruff check --fix tests/`; no UI or logic file depends on it and the tree is green.
- `docs/reviews/ui-18/`: 4.6 MB total (limit 5 MB), 20 files, largest 686 KB (limit 1 MB).

## 2. Suite and linters: PASS
- `uv run pytest -q` run twice: **2498 passed, 19 skipped, 0 failed** (411.6 s) and **2498 passed, 19 skipped, 0 failed** (419.5 s).
- 19 skips (`-rs` on the relevant files): 2 consensus contract checks (reason `WP-CONSENSUS DTOs not landed`) + 17 `DEFERRED security phase: BL-1` in `test_rotation_simulation.py` (pre-existing: baseline had 17).
- `node --test tests/test_ui_js/*.test.mjs`: 184 pass / 0 fail / 0 cancelled.
- `uv run ruff check .`: All checks passed. `uv run ruff format --check .`: 153 files already formatted. `uv run mypy src tests examples`: Success, no issues in 153 source files.

## 3. WP-ACCOUNTS acceptance (live, port 8781, scripts in scratchpad `vq/`): PASS
- Sign-up without key (`201`, `api_key:null`) and with key (`201`, `ab_…`); `email_taken 409`, `invalid_email 422`, `weak_password 422 {reason:too_short|equals_email}`; login `200`; `GET /v1/account` with session has `session.created_at`, with key `session:null`.
- Key: create (password required, wrong -> `401 invalid_credentials`), reveal returns the **same** key and sets `revealed_at`, rotate returns a new key, **old key `401` at once**, new key `200`; reveal after rotate returns the new key; every response `Cache-Control: no-store`.
- Scope: API key on `/v1/account/key`, `/reveal`, `/password`, `/v1/auth/logout` -> `403 session_required`; session on every other mutation -> `403 session_not_allowed`. **Full route table walk from `/openapi.json`** (script `routes.py`): every non-GET `/v1` route except sign-up/login/account/logout/register answers the session `403 session_not_allowed`; GETs and `/v1/account` accept it; HTML `/` and `/queues/{id}` answer a session `401`. `/mcp` tool calls with a session -> `session_not_allowed`; `tools/list` returns 17 names (it is unauthenticated discovery, see D6).
- Agents: user A (default creator-member), `bot-1`/`bot-2` join -> `409 membership_held_by_other_agent`, second user joins `201`, non-holder leave -> same `409`; `deactivate` without header -> `400 agent_header_required`; bad name -> `400 invalid_agent_name {charset}`, reserved prefix -> `{reserved}`.
- **Race:** 8 rounds of two concurrent joins by one user with different agent names: exactly one `201` and one `409` every round (`race.py`).
- Retired routes: `POST /v1/agents/register` -> `410 registration_moved`; `POST /v1/me/keys/rotate` -> `410 use_account_page`.
- MCP: exactly **17 tools** (`browse_queues … whoami`, no register/rotate).
- `/llms.txt`: **13106** characters (<= 13500; `MAX_CHARS = 13500`, assertion now `<=`), describes accounts ("Getting a key", header, one membership per account, 409).
- Login buckets / no enumeration: 12 consecutive wrong logins for a known and an unknown email give identical sequences (10x `401 invalid_credentials`, then `429 rate_limited {bucket:"login_failure"}` with `Retry-After`); identical 401 body; timing 130 ms (known) vs 118 ms (unknown) median over 12 interleaved attempts, same class (one scrypt each).
- Re-entry: wrong passwords on `reveal` -> `401` x10 then `429 {bucket:"password_reentry"}`; user ceiling (30) blocks a fresh session; while the *login* bucket is exhausted a live session still reveals and rotates (login buckets never touched); `key_rotation` 429 after 5 successes with `{bucket:"key_rotation"}`; wrong re-entry never consumed `key_rotation`/`key_reveal`.
- Disabled user (admin CLI): key and session -> `401 invalid_key`, correct-password login -> uniform `401 invalid_credentials`; enable restores the key, old session stays dead.
- Prod config (`Settings` under `ENV=prod`): missing `API_KEY_ENC_KEY` refused; same key as `WEBHOOK_SECRET_ENC_KEY` refused (also inside a list); invalid Fernet refused; valid distinct key accepted; dev without it starts with one `config.warning`.
- Pre-§18 DB: built from a `git worktree` of `80d9ec2` (`create_all`), then `python -m agentboard.main` exits **3** with the drift report and remedy; `admin db-reset-dev` (empty DB) then `--force` produce a fresh schema, server starts, `/healthz` `schema:ok`. Worktree removed.
- scrypt: spy on `hashlib.scrypt`: `n=32768, r=8, p=1, dklen=32, maxmem=67108864`, 16-byte salt, encoding `scrypt$15$8$1$…`, `DUMMY_HASH` same params; 20 parallel hashes -> **max 4 concurrent** (semaphore).
- Log grep of the whole smoke server log (DEBUG level, 8.3 MB incl. the UI run): 0 matches for full keys, `abs_` tokens, `gAAAAA`, `@example` (emails appear only as `[REDACTED]` in SQL params), the passwords used, the Fernet key, the pepper. Events carry `key_prefix` (8-char public handle), `user_id`, `email_hash`. At DEBUG, password hashes and key hashes do appear (D3).

## 4. T-159 / T-162: PASS
- `tests/test_errors.py:71` `"invalid_amount": 422` in `EXPECTED_CODES` (in the diff vs `80d9ec2`).
- Live: currency `"U"*17` -> `422 invalid_currency`; also `"US"` and a 504-char string -> `422 invalid_currency`; `USD` -> `201`.

## 5. WP-UI §10.9: PASS (real server for accounts, stub for consensus)
Headless Chromium (Playwright, `/opt/pw-browsers`), real server on 8781, script `ui1.mjs` (all assertions below passed):
- Sign-up with "Create my API key now" ticked by default -> key shown once in a read-only output; **"I've saved it" -> the key is absent from `document` HTML/text, localStorage, sessionStorage, cookies and every request URL**; same after sign-out and after auto-hide.
- Sign out, sign in with email and password; board lists the queue with Tracking = 3; queue shows "Your goal: Price at or below $250.00"; Account: wrong password -> "Wrong password."; Show key returns the **same key**, auto-hide measured at 59.9 s; Rotate (password) -> new key, old key `401`, new `200`.
- Console errors: the only browser-level "error" is Chrome's `Failed to load resource: 401` for the deliberate wrong-password step; 0 page errors, **0 CSP violations** (`securitypolicyviolation` listener).
- **Limit (not a defect):** "whose turn (name)" cannot show on the real server yet: `WorkerOut` has no `current_assignee_name` (it arrives with WP-CONSENSUS, UI_SPEC §10.9 says the real-server repeat happens after it). The console degrades to the legacy "Agent d33b2008-6…322d (you)". The name rendering was verified on the stub.
- Stub `stub-consensus` spot-check (2 states + board): `q_sony` pending/active round ("Confirming a new result", "Checking now: owl", "Re-checking amazon to confirm mira-bot's result", "Next up (expected): kite", "1 of 2 confirmations needed"), `q_lego` rejected goal ("Not confirmed by other agents"), Board "Verifying" badge and Tracking column; 0 console errors, 0 CSP violations.
- Screenshots (8, 1.1 MB total, each < 150 KB) in `docs/reviews/gate-q/`: `01-signup-key-1280`, `03-board-tracking-1280`, `04-queue-turn-goal-1280`, `05-show-key-1280`, `06-rotated-key-1280`, `07-my-agent-1280`, `08-stub-consensus-q_sony-1280`, `09-stub-consensus-q_lego-1280`.

## 6. Contract: PASS
- Exactly 2 skips in `tests/test_ui_stub_contract.py`, both `pytest.skip(reason)` guarded by `"consensus" not in StatusOut.model_fields` / `not hasattr(schemas, "ConsensusRoundOut")` (the DTOs do not exist in `api/schemas.py`).
- `git diff 80d9ec2 -- tests/test_ui_stub_contract.py`: 174 insertions, **0 deletions**. Removed assertions elsewhere in `tests/` are the register/rotate/19-tool era ones replaced by their §18 counterparts (e.g. 19 -> 17 tools, `config_warnings() == []` now with an enc key and a new test for the dev warning); the llms cap check changed `<` to `<=` with the cap raised as §18.7 decided.

## 7. T-163: PASS
UI_SPEC §4.5 (lines 908-913) states: own `AbortController`, **ref'd** `setTimeout(timeoutMs)` aborting with `DOMException('The operation timed out.','TimeoutError')`, view signal forwarded by an `abort` listener, timer and listener removed in `finally`, not `AbortSignal.timeout`/`.any`. `ui/static/api.js` lines 54-64 and 125-128 do exactly that (default 15000 ms, 5000 ms for logout). §4.1 only lists the file layout (`api.js ... §4.5`), consistent. No other `AbortSignal.timeout` mention remains in spec or code.

## 8. Defects (adversarial read of auth, passwords, key_cipher, identity, account_service, rate limits, logging)

| ID | Sev | Finding | Evidence | Suggested owner |
|---|---|---|---|---|
| D1 | Medium | **Peek-then-record race lets a parallel burst exceed the password limits.** Login and the three re-entry routes `peek` the bucket, verify (scrypt, 100+ ms behind the semaphore), and only then consume. N concurrent requests all pass the peek. Measured: 120 parallel wrong `reveal` guesses with one session -> **34 verified** (`401`) before `429`, against limits 10 (session) / 30 (user); 60 parallel wrong logins -> 29 verified (capped only by the per-IP `login` bucket of 30, not the 10/h failure bucket). | `api/account.py` `create_key`/`reveal_key`/`change_password`/`login`, `security/rate_limit.py` `peek_*`/`record_*` | coder-accounts: reserve (consume) a token before verifying and refund it on success, or serialise per bucket key |
| D2 | Low-Medium | Per-IP buckets (`signup`, `login`, `auth_failure`) key on the full address, so an IPv6 /64 gets unlimited fresh buckets; and `InMemoryBucketStore` hard-cap eviction is LRU over **attacker-creatable keys** (100000), so enough junk buckets evict `login_failure_email:{hash}` / `password_reentry*` of a target. Together they weaken B4's ceilings for a determined distributed attacker. | `security/buckets.py` `resolve_client_ip`, `InMemoryBucketStore.consume` | coder-accounts: aggregate IPv6 to /64 for per-IP keys; evict per-IP junk before user-keyed buckets or keep security buckets in a separate store |
| D3 | Low | At `LOG_LEVEL=DEBUG` the third-party `aiosqlite` logger prints SQL parameters: the email is redacted but **scrypt password hashes (`scrypt$15$8$1$…`), `key_hash` and session `token_hash` (64 hex) are written to the log** (50 and 96 occurrences in my smoke). The §18.7 "no secret/password/email/abs_/ciphertext in logs" list is met (ciphertext/`abs_`/keys/email: 0), but hashes are credential-derived. Default level is clean. | `logging.py` `REDACTION_RULES` | coder-accounts: add a `scrypt\$…` rule (and a long-hex rule) or pin `aiosqlite`/`sqlalchemy` loggers to INFO |
| D4 | Low | Agent get-or-create runs (and commits) in the auth dependency for **every** key request, including reads and requests that later fail body validation, so a key holder (or a leaked key) can fill `MAX_AGENTS_PER_USER` with junk names via `GET` and make real agent names return `409 agent_limit_reached`. Names are attribution, so impact is nuisance only. | `security/auth.py` `_resolve_agent` | coder-accounts (optional): create the agent only on mutating routes, or after validation |
| D5 | Low (UI/API cosmetic) | After sign-up the Account page says "last sign-in never" (`last_login_at` is `null` although a session exists) and the key panel prints a stray "rotated —" line before any rotation. | screenshot `01-signup-key-1280.png` | coder-accounts (set `last_login_at` at sign-up) / coder-ui (hide the rotated line) |
| D6 | Info | `/mcp` `tools/list` is answered without credentials (discovery); only `tools/call` is refused for a session / missing key. §18.1.3 says sessions are "refused on /mcp"; calls are. Likely pre-existing MCP behaviour. | `mcp.py` live run | architect to confirm intent |
| D7 | Info | Login/re-entry bodies have no `max_length` (up to the 64 KiB body cap goes through scrypt's initial PBKDF2). Cost negligible; sign-up validates 12-128. | `api/schemas.py` `LoginBody`, `PasswordBody` | optional |

Positive findings: constant-time compares everywhere (`hmac.compare_digest`), sessions/keys share a peppered sha256, prefix lookup by fixed position, scrypt never inside a transaction (routes commit before verifying), dummy-hash path for unknown/no-password accounts, uniform 401 body, 429s all carry `details.bucket`, Fernet ciphertext only decrypted in reveal and `reencrypt`, a dedicated enc key enforced in prod, email only as keyed hash, `abs_`/Fernet/email regexes added to redaction, session scope enforced by a single `AuthMode` with a route-table test (and reproduced live above).
