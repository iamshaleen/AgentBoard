# coder-wp-e log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** `claude-sonnet-5-5`

## Session 2026-09-29

### Task received
Implement WP-E (Webhooks) only: `webhooks/{__init__,signer,ssrf_guard,sender,delivery_worker}.py`,
`api/webhooks.py`, and `tests/test_webhook_{signing,delivery}.py` + `tests/test_ssrf_guard.py`.
Security-critical (SSRF, HMAC, secrets). WP-A/B/C complete; WP-D built in parallel (its files
untouched). Read REQUIREMENTS, ARCHITECTURE (§4.4/4.7, §12-14, §17, §18), CODING_STANDARDS, PLAN WP-E,
and the WP-A/B/C logs for interfaces.

### Key decisions (and rejected alternatives)
- **Module split**: `signer` (HMAC, verify, Fernet, `WebhookError` base), `ssrf_guard` (address + URL
  policy, `ValidatedTarget`), `sender` (service API + the pinned POST), `delivery_worker` (claim/deliver/
  backoff loop). `WebhookError` lives in `signer.py` (leaf module) so `ssrf_guard`/`sender` share one base
  without import cycles; no extra files (ownership list is fixed). Every exception has `code` + `status_code`.
- **SSRF address policy**: Python `ipaddress`, not a CIDR deny list. Order: embedded-IPv4 normalisation
  (`ipv4_mapped`, `sixtofour`, `teredo` server+client) -> explicit NAT64 (`64:ff9b::/96`, `64:ff9b:1::/48`)
  and CGNAT -> `is_global`. Empirical findings while writing tests (Python 3.13.5):
  - IPv4 multicast (224/4) reports `is_global == True` -> added explicit category checks
    (multicast/loopback/link-local/unspecified/reserved/private) in addition to `is_global`.
  - `::10.0.0.1` (IPv4-compatible), `::ffff:0:10.0.0.1` (SIIT), `fec0::1` (site-local) report
    `is_global == True` -> added a defence-in-depth requirement that IPv6 must lie in global unicast
    `2000::/3`.
  - Any Teredo/6to4/mapped address is blocked outright if either the embedded or the outer address fails;
    (all of `2001::/23` and `2002::/16` are non-global in Python anyway).
- **URL policy** additionally rejects: credentials (`user:pass@`, `@` in netloc), backslashes, whitespace/
  control chars, non-ASCII (use punycode), non-LDH hostnames, >2048 chars, bad ports. Numeric obfuscation
  (`2130706433`, `0x7f.1`) is judged on the *resolved address*. IP-literal hosts are validated without DNS.
  Fragment is dropped from the stored URL.
- **Error messages never contain resolved addresses** (a caller registering an internal-DNS hostname must not
  learn internal IPs); full detail (host + address) goes to the server log as `webhook.ssrf_blocked`.
- **IP-pinned connect**: URL is rewritten to `scheme://<vetted-IP>:port/path`, `Host` header = original
  hostname (`:port` only if non-default), TLS SNI + certificate verification name = original hostname via
  httpx's `sni_hostname` request extension. Rejected alternative: a custom httpcore network backend (more
  moving parts, depends on httpcore internals). **Verified against a real local TLS server** (ad hoc script,
  not in repo): connect to 127.0.0.1 with SNI/Host = `hooks.example.com` succeeds with a matching cert and
  fails (`ConnectError`) when the served cert is for a different name — hostname verification is bound to the
  registered hostname, not the IP.
- Client hardening: `follow_redirects=False`, `trust_env=False` (env proxies would bypass pinning),
  `Accept-Encoding: identity`, connect/read/write/pool timeouts = `WEBHOOK_TIMEOUT_SECONDS`, overall deadline
  = timeout x 3 (`TOTAL_TIMEOUT_MULTIPLIER`, monkeypatchable), response read via `aiter_raw` and abandoned
  after `WEBHOOK_MAX_RESPONSE_BYTES` (bounds wire bytes; defeats compression bombs; body never stored/logged).
  Dual-stack: on connect error/timeout try the next *validated* address (max 4). 3xx = failed delivery.
- **Guard runs on every attempt** (`post_signed` calls `validate_webhook_url` first). A blocked address at
  send time is a failed attempt that is retried on the normal backoff (DNS may recover) and *never sent*.
- **Signing**: `t=<unix>,v1=<hex>`, message `f"{t}.".encode() + raw_body`. `verify` uses
  `hmac.compare_digest`, symmetric replay window, checks MAC before timestamp, allows several `v1` (rotation).
  Known-answer vector was computed independently with `openssl dgst -sha256 -hmac`.
- **Secrets**: `whsec_` + `token_urlsafe(32)`; stored as Fernet token (`WEBHOOK_SECRET_ENC_KEY`); missing/
  invalid key -> `SecretEncryptionNotConfigured` (503) raised *before* any DNS/DB work; error text never
  echoes key material (`from None`). Re-registering (PUT) generates a **new** secret each time (rotation).
- **Redaction**: `sender.redact()` (URL userinfo, `whsec_`, `v1=` hex, API keys, Bearer, `?token=` style
  query params, 200-char cap). The delivery log stores only an error *class token* (`ConnectError`,
  `NonSuccessStatus`, `RedirectNotFollowed`, `UnsafeWebhookUrl: private`, ...), never exception text or
  response bodies. URLs are not logged at all (they may carry tokens).
- **Claiming (no double-send)**: conditional `UPDATE ... WHERE id=? AND state IN (PENDING,DELIVERING) AND
  (next_retry_at IS NULL OR next_retry_at <= now)` setting `state=DELIVERING, attempts=attempts+1,
  next_retry_at=lease_end`; only `rowcount==1` wins (DB-agnostic, same pattern as the rotation guard).
  Lease = timeout x 3 + 30s, which also gives crash recovery (a stale DELIVERING row becomes due again).
  Attempts are counted at claim time so a poison row cannot loop forever; `attempts > max_attempts` ->
  FAILED `MaxAttemptsExceeded` without sending. Outcome writes are guarded by
  `state='DELIVERING' AND attempts=<claimed>` so a stale worker cannot clobber a newer claim. No DB session is
  held open across the network call. Delivery is **at-least-once** (documented); `delivery_id` is the nonce.
- **Polling fan-out**: `enqueue_missing_deliveries` (called each worker pass) creates rows for updates that
  have none, restricted to `status.created_at >= subscription.created_at` (**no backfill of history** to a new
  webhook) and a 2-day lookback, active subs of active members, batch-limited. Inline `enqueue_deliveries`
  and the poller both rely on `UNIQUE(subscription_id, status_update_id)` inside a SAVEPOINT per insert, so
  races skip rather than duplicate.
- **remove_webhook** hard-deletes deliveries then the subscription (explicit deletes; do not rely on FK
  cascade — conftest's engine has no `PRAGMA foreign_keys`). Rationale: "remove" should drop the encrypted
  secret. `DELETE` returns 404 `webhook_not_found` if none existed.
- **Member checks**: fan-out and send both require an active membership + active subscription; a member who
  left gets no deliveries (row -> FAILED `SubscriptionInactive`).
- **Router**: `Annotated[..., Depends]` everywhere (B008); rate limit via route `dependencies=[Depends(...)]`
  (`membership` bucket for PUT/DELETE, `general_read` for the log) plus `require_member`; own errors raised as
  `HTTPException(detail={"code","message","details"})`.

### Deviations / limitations to flag
1. **Delivery log has no per-attempt timestamp column** (WP-A model: `last_status_code`, `last_error`,
   `attempts`, `next_retry_at`, `delivered_at`, `created_at` only) and I may not change models. Attempt times
   are recoverable from `delivered_at` (success) and `next_retry_at` (= attempt time + backoff); each attempt
   is also emitted as a structured INFO/WARNING log line. A `last_attempt_at` column would be a WP-A follow-up.
2. `delivery_worker.start()` takes an extra optional `poll_interval` kwarg (default 2s; there is no config
   field and config.py is WP-A's). Contract-compatible.
3. Extra optional kwargs beyond the contract: `set_webhook(..., resolver=None)`,
   `enqueue_deliveries(..., settings=None, now=None)` (test hooks; contract call shapes unchanged).
4. Even in dev mode (`ALLOW_INSECURE_WEBHOOKS=true`) loopback/private targets stay blocked (DoD: "no outbound
   request can reach a non-global IP"); dev only relaxes scheme (http) and port (80). The WP-F demo agent
   therefore cannot receive webhooks on localhost through this service.
5. Third-party DEBUG loggers (aiosqlite) print SQL params (incl. the Fernet *ciphertext* and URL) if the root
   logger is set to DEBUG. The plaintext secret is never passed to the DB, and our own loggers never emit
   secrets/URLs; recommend `LOG_LEVEL=INFO` in prod (noted for WP-F docs).
6. `tests/test_mcp_tools.py` (WP-D) currently trips `ruff check .` (RUF012) — not mine, not touched.

### Verification (exact output)
```
$ uv run ruff check src/agentboard/webhooks src/agentboard/api/webhooks.py tests/test_webhook_signing.py tests/test_ssrf_guard.py tests/test_webhook_delivery.py
All checks passed!
$ uv run ruff format --check .
68 files already formatted
$ uv run mypy src
Success: no issues found in 49 source files
$ uv run pytest tests/test_webhook_signing.py tests/test_ssrf_guard.py tests/test_webhook_delivery.py -q
329 passed in 2.44s
$ uv run pytest -q          (includes WP-D's in-progress tests)
654 passed, 1 warning in 10.35s
```
(`uv run mypy tests/test_webhook_*.py tests/test_ssrf_guard.py` also clean.)
