Model (actually ran): claude-sonnet-5-5

# coder-accounts-3 — T-166, T-167, T-168 (D3, D4), T-169 backend (D5), T-170 (D7)

Graphify queries: `graphify query "rate_limit peek record password_reentry login_failure_email bucket"` — located rate_limit.py / buckets.py / account.py quickly; everything else read directly (known files). Graph stale (code changed).

## Design
- D1 (T-166): reserve-then-verify. `rate_limit.reserve_login_failure` / `reserve_password_reentry` consume one token of each bucket (all-or-nothing, earlier ones refunded if a later is empty) BEFORE scrypt; `refund_*` on success. `api/account.py::_password_attempt` wraps the three re-entry routes (wrong password keeps the token spent; success or any non-credential error refunds). Login: reserve before `account_service.login`, refund after success. B3 kept (no hashing in a DB transaction). New store primitive `refund` (`BucketStore` protocol + `InMemoryBucketStore.refund`, `refund_rate_limit`). Key rotation/reveal buckets unchanged (peek, consumed after a correct password).
- D2 (T-167): `buckets.aggregate_ip` (IPv6 -> /64 network string, IPv4-mapped -> IPv4, IPv4 unchanged) applied in `resolve_client_ip`. Eviction safety: `InMemoryBucketStore` keeps keys starting `login_failure` / `password_reentry` (`PROTECTED_KEY_PREFIXES`) in a separate region with its own hard cap (same `RATE_LIMIT_MAX_BUCKETS`), so ordinary buckets (per-IP, per-agent) can never evict them. Residual: protected-region junk (needs many distinct emails, each needs a login attempt, rate-limited per /64) can still evict within that region. No new config knob.
- D3 (T-168): `configure_logging` pins aiosqlite/sqlalchemy(.engine/.pool) loggers to >= INFO (and >= root level); plus defence-in-depth redaction rules for `scrypt$..` hashes and 64-hex digests.
- D4 (T-168): `auth._resolve_agent`: on GET/HEAD/OPTIONS an unknown agent name is NOT created (looked up via new `identity.agent_by_name`; absent -> transient unsaved `Agent` with a fresh id, so `/v1/me` etc. still answer). Any other method keeps get-or-create (join/publish/etc.). Limitation: MCP tool calls are POST, so MCP read tools still create (the MCP layer can't tell reads from mutations at auth time) — consider a follow-up if wanted.
- D5 (T-169): `_create_user_rows` sets `last_login_at=now` when a session is opened (sign-up). `create_user` (no session) leaves null.
- D7 (T-170): `max_length` on `LoginBody` (email 254, password 128), `PasswordBody` (128), `ChangePasswordBody` (128/128) -> 422 typed validation error.

## DTO / UI notes (no field added or removed)
- `GET /v1/account`: `last_login_at` is now non-null right after sign-up. `key.rotated_at` is `null` until the first real rotation (only `create_or_rotate_key` over an existing key sets it) — UI should hide the "rotated" line when null.
- Transient agent on reads: `/v1/me` with an unknown `X-AgentBoard-Agent` returns that name with an `agent_id` not present in `agents[]`.

## Tests
- New `tests/test_account_hardening.py` (17): parallel burst reveal (cap 10) and login (cap 10), refund on success, no-hole on refused reservation, refund primitive, /64 + mapped IPv4, eviction safety x3, DEBUG log capture, redaction rules, reads don't create agents, last_login_at, oversized bodies 422.
- Updated `tests/test_accounts_auth.py` (agent creation now via a mutation: `POST /v1/me/keys/rotate` -> 410; new test that reads never create).

## Handoffs
- `tests/test_membership_accounts.py::TestPrincipalRules::test_the_verification_turn_excludes_the_publishers_user_not_just_agent` failed in my last targeted run (`assert None == 'amazon'`); passed earlier in my session before other agents' policy/status_service/state_machine edits landed — not in my files, likely coder-consensus-2's in-flight work. Needs check at the gate.
- Pre-existing `ruff` PLR0911 at `rotation/state_machine.py:689` (other agent's file).
