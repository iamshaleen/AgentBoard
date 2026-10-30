# P2B: credentials first, SDK-backed OAuth next

2026-10-30 Asia/Singapore. **Revision 2: APPROVED for steps 1–8; P2B1 review APPROVE and local handoff VERIFIED.**
Planning dispatch requested `gpt-6.1-sol`; actual runtime independently unverified.
Scope: hosted Collective only. Use gstack `/plan-eng-review` as the planning framework.
No implementation, runtime changes, dependency changes or graph refresh in this planning task.

## Implementation status (2026-10-30)

**P2B1 API credentials and minimal owner UI verified; independent finished-work review APPROVE.**
Independent finished-work review **APPROVE** (zero required changes, zero blocked offline checks); local step 8 handoff **VERIFIED**. SQLite is at head0003; cookie-free/no-follow health/readiness/login/auth/header smoke passed. Owned app http://127.0.0.1:8000: listener PID48117, uv PID48116, exec session15767. Backup retained at `/private/tmp/collective-p2b1-backup-awagdsiv/agents_collective.db` (0700 directory/0600 file, WAL included). Private env/key-material fingerprint unchanged; no real user credential creation or cookie/session access performed. Preservation rests on backup, additive DDL and accepted synthetic tests, not full live table-value proof. Native OAuth/MCP NOT IMPLEMENTED; P2 IN PROGRESS; graph stale. See [independent review](../../agent-logs/reviewer-collective-p2b1.md) and [handoff verifier](../../agent-logs/verifier-collective-p2b1.md).
Revision 2 steps 1-8 approved by `agent-logs/plan-reviewer-collective-p2b-r2.md`;
Amendment 1 separately approved by `agent-logs/plan-reviewer-collective-p2b-amendment1-astra.md`
and implemented as the exact one-entry exhaustive error-registry update. Earlier drafting
remarks below remain historical; review receipts are unchanged. Original approved R2 input
SHA256 was `6c12891fbe938ade56f2edfd79cd1e00485998447ab58ec14b1080f153970e7c`.

SQLite **497 passed / 57 PostgreSQL-only skips / 95.29% coverage**; full owned PostgreSQL 17 **554 passed / zero skips / 95.36% coverage**; focused **334 passed / 46 PostgreSQL-only skips**. Repo-wide frozen Ruff lint/format and strict mypy (287 files), exact canonical CI/main-plan U2 including its untracked guard, import-boundary and actual synthetic DBCLI migration/credential proof pass. Unchanged AgentBoard baseline: **3755 passed / 17 skipped** (existing escalated run collected, not restarted).

Synthetic browser native forms and real CLI migration/issue/revoke proofs passed.
Post-review local handoff completed: consistent backup retained, expected0002 check handled, upgrade/check0003 passed, owned runtime restarted and no-cookie HTTP smoke passed. Earlier coder non-access statements remain historical. Accepted66-file source/test/lock manifest unchanged; no broad tests rerun for handoff.
Native OAuth/MCP steps 9-13 remain unimplemented and not approved for coding; P2 in progress.
Graph stale. Exact command/output/fingerprint handoff: `agent-logs/coder-collective-p2b1.md`.

## Revision 2: response to Astra R1

Review: `agent-logs/plan-reviewer-collective-p2b-r1.md` (REQUIRED CHANGES 1–5).
These are plan remedies awaiting separate re-review, not implemented fixes or self-approval.

| R1 finding | Concrete revision / acceptance |
|---|---|
| 1 Owner console missing | Steps 2–4/6: shared service; cookie-only list/create/revoke API and minimal native forms linked from login; owner/CSRF/isolation regressions. |
| 2 Expiry/retention missing | Steps 1–2/6: nonnull expiry, 30-day default/90-day maximum, 30-day terminal retention, 100 retained rows/user, 50-row cleanup, owner indexes and both-dialect boundaries/races. |
| 3 Demonstrated logging gaps | Steps 2/4–6: named alias/hash/secret redaction, safe SQL/exception boundary, hide_parameters and synthetic endpoint/CLI/log failure tests. |
| 4 Admission/transaction/limiter gaps | Steps 2/5/6: exact configured-Google/UUID/allowlist predicate, atomic mutation+audit, prefix-only retry, monotonic last-use, verified-key-ID limiter and churn tests. |
| 5 Missing executed callers/status paths | Steps 6–8/acceptance: actual _boundary_probe.py caller/lifespan, real 0002-behind-0003 startup, focused commands, fully qualified doc/log updates. |

R2 synthetic no-DB probe reconfirmed R1: malformed api_key/key/token queries, structured
key_hash/full_key and SQL parameter hash were **not redacted**; existing apikey/access_token/
refresh_token query cases passed. No real credential/configuration or database was accessed.

## Confirmed contracts and architecture

- HEAD `127d2f7`; refreshed graph: 13,518 nodes, 36,087 edges, 74 hyperedges, 981 communities.
  Existing graph/Figma work is preserved. These new planning documents make the graph stale.
- P1 is closed. P2A Google login/logout is human-confirmed; latest attributed acceptance is
  376 passed, zero skips, 94.71%. This planner did not rerun it. Logout redirect stays deferred.
- `pyproject.toml` requires official `mcp>=2.3,<3`; lock and installed distribution are **2.3.0**,
  matching the current official release, published 2026-10-02. Separate `fastmcp` is absent.
  The roadmap's FastMCP means official `mcp.server.mcpserver.MCPServer`. SDK package version
  and protocol revision are different: preserve 2025-era compatibility and 2026-07-28 behavior.
- Parent decision: **Supabase supplies Google identity only. Recommend the original plan's
  SDK-backed local authorization server/provider for later OAuth.** No new product decision is
  needed for this recommendation; separate Astra approval remains mandatory before coding.
- Ordinary Supabase `aud=authenticated` JWTs, Google tokens, ID tokens and browser cookies
  never authenticate `/mcp` or `/v1`. Never assign an invented MCP resource to one of those JWTs.
- First-batch API keys grant **self-introspection only**, using existing local `User`/`Identity`;
  owner key management uses the separate verified browser cookie and CSRF boundary.
  No Agent, AgentWorkspace, workspace/task/domain models or implied membership authority.
  This is a staged subset of old P2.2/2.7/2.8, not completion of agent attribution or P2.

```
First batch: operator CLI / owner cookie + CSRF page -> key service -> ac_api_keys + audit
            Bearer ac_ -> IP limit -> same key service -> verified-key limit -> GET /v1/me
Later:      chat client -> SDK AS -> P2A login + explicit consent -> scoped opaque aco_
            /mcp -> SDK bearer/resource/scope checks -> local principal -> whoami
```

### Compatibility evidence, checked 2026-10-30

| Boundary | Confirmed fact | Disposition / remaining gate |
|---|---|---|
| SDK 2.3.0 | `AccessToken.resource`; `BearerAuthBackend(resource_server_url=...)`; `RequireAuthMiddleware`; `AuthContextMiddleware` and `get_access_token()` exist | Reuse them. `AuthSettings.validate_token_resource` effectively defaults false with a warning: explicitly enable validation or pass the resource URL to the backend. |
| Supabase OAuth | Beta; authorization-code PKCE, DCR and refresh documented; only `openid email profile phone` scopes supported; default audience `authenticated` | Identity only. A documented audience hook does not establish consented `collective` scope or resource binding. OAuth Server/DCR remain OFF per parent receipt, not reverified live. |
| Supabase resource handling | Current upstream accepts authorization `resource`; inspected form token decoding omits Resource, mismatch check is conditional, default JWT audience comes from `User.Aud` | Do not claim resource is wholly unsupported. Upstream source is not proof of hosted deployment/version or a reproduced exploit. Direct MCP token acceptance remains rejected. |
| MCP authorization | Current 2026-07-28 PRM must identify at least one actual AS; resource goes in authorization and token requests; CIMD recommended, DCR deprecated but available for compatibility | No empty/fake issuer metadata. Public MCP OAuth mounting waits for a working AS; first batch does not mount `/mcp`. |
| ChatGPT, initial hosted target | HTTPS PRM/AS discovery, PKCE S256 metadata, resource-bound tokens; CIMD preferred; DCR or predefined clients supported; custom API keys unsupported | First batch is not ChatGPT native auth. Later SDK-client acceptance precedes real ChatGPT smoke. Copy exact callback from management UI; callback mode depends on RFC9207 issuer-response support. |
| Claude Code / Gemini CLI | Official docs confirm OAuth discovery/DCR; Claude Code also CIMD/pre-registration and fixed callback port; Gemini documents scopes/token management | Later platform tests, not consumer-app proof. Claude consumer help URL returned 404; consumer Claude/Gemini remain UNVERIFIED. |
| Deployment | Existing local P2A origin is loopback; production OAuth requires stable public HTTPS issuer/resource and exact registered callbacks | Domain, certificates, proxy trust, hosted settings and deployment are later concrete gates, not changes now. |

Sources are linked below. The last additional browser read was not executed because automatic
approval review hit a service usage limit; connected official sources completed the bounded research.

## Numbered first implementation batch: P2B1 API credentials

**Astra reviews steps 1–8 as one bounded credential slice.** No AS/MCP transport, new dependencies,
provider enablement, P3 domain, branch, commit, push or PR. Sequential implementation then independent
finished-work review. Tests use synthetic users/keys and owned temporary databases only.
Source paths below are under `src/agents_collective/`; test paths under `tests_collective/`.

1. **Define expiring, bounded user credentials.** Add
   `src/agents_collective/models/api_keys.py::ApiKey`, register in
   `src/agents_collective/models/__init__.py`; add
   `src/agents_collective/migrations/versions/0003_api_keys.py` (0003 -> 0002).
   `ac_api_keys`: UUID-string id, user_id FK -> ac_users ON DELETE CASCADE, name (1–40),
   unique key_prefix (8), unique key_hash, created_at, **nonnull expires_at**, nullable
   last_used_at/revoked_at. Use UTCDateTime; CHECK expires_at > created_at; named constraints
   `uq_ac_api_keys_key_prefix` and `uq_ac_api_keys_key_hash`. Index
   `(user_id,revoked_at,expires_at,id)` for active count/revoked cleanup,
   `(user_id,expires_at,id)` for expired cleanup and `(user_id,created_at,id)` for list/row count.
   No agent/OAuth/domain fields; do not rewrite 0001/0002.

   Engineering defaults in `src/agents_collective/config.py::CollectiveSettings`:
   `api_keys_per_user_max=10` (1–100), `api_key_default_ttl_days=30` and
   `api_key_max_ttl_days=90` (each 1–90; default <= max), `api_key_retention_days=30` (1–90).
   New `CollectiveSettings._check_api_key_limits` validates the TTL cross-field ordering.
   These are **API-key policies, separate from existing OAuth access/refresh TTLs**.
   Fixed hard retained-row cap **100 per user**, cleanup batch **50** per successful mutation;
   these bounds need no additional settings or scheduler. No null/nonexpiring keys.
   CLI/form/JSON accept optional `expires_in_days`: strict integer 1..configured maximum,
   omitted uses default; reject null, bool, fractional/zero/negative/excess input. Compute
   expires_at from one UTC now inside issuance transaction; API expiry is `now >= expires_at`.
   Name validation trims and requires 1–40 characters; schemas reject owner/scope/permission/
   expires_at fields and duplicate form fields without echoing their values.

2. **Centralize admission, lifecycle, retention and safe DB errors.** Add
   `src/agents_collective/auth/api_keys.py::{require_admitted_owner,issue_api_key,list_api_keys,
   verify_api_key,revoke_api_key,cleanup_api_keys,_is_prefix_conflict,_run_credential_db}`.
   One service owns persistence; CLI/console/bearer adapters never implement parallel policy.
   Common owner predicate: existing enabled User linked by Identity.user_id to at least one
   Identity with issuer exactly `settings.supabase_url + "/auth/v1"`, provider exactly google,
   and canonical lower-case hyphenated UUID subject (`str(UUID(subject)) == subject`).
   Supabase URL must be configured. Empty allowed_principals admits all such identities;
   otherwise exact canonical `{issuer}/{subject}` must be listed. Missing/wrong project,
   provider/UUID/identity, deleted/disabled owner or changed allowlist denies every new service
   operation. No email matching, upstream request or unverified metadata. Browser auth is a
   prerequisite, not a substitute for this predicate: console list/create/revoke also recheck it.
   `issue_api_key` validates name/TTL at the service boundary for both CLI and console callers;
   adapters parse representations only, with no separate permission/admission policy.
   Unadmitted owners receive generic 403 management denial/nonzero CLI status; bearer lookup
   receives 401. Re-admission does not extend expiry or undo explicit revocation.

   Use existing token helpers with scheme ac and >=32-character pepper. Issuance returns a
   repr-suppressed result; neither GeneratedToken, hash nor plaintext may enter logs/audits.
   Each operation owns one session/transaction through `_run_credential_db`. Mutations lock
   AuthAdmission -> owner -> affected keys; SQLite's existing BEGIN IMMEDIATE and Postgres
   FOR UPDATE enforce that order. Issue + audit commit atomically; return secret **after commit**.
   Retry at most three generated prefixes in savepoints **only** for that exact named prefix
   unique constraint (Postgres diagnostics / SQLite exact key_prefix unique-column failure).
   Hash/FK/check/other IntegrityError is not retryable; unknown diagnostics fail closed.
   Revocation transition + one audit are atomic; repeat/unknown/foreign/purged IDs return the
   same successful no-op (console 204) with no metadata and no extra audit or cleanup. Real
   transitions use actor/target UUIDs only, no secret/hash audit fields. Lost creation output
   requires a new key; metadata listing provides the old key ID for revocation.

   `cleanup_api_keys(db,user_id,now)` runs under the mutation lock: delete at most 50 owner
   rows with revoked_at <= now-retention OR expires_at <= now-retention, stable timestamp/id
   order, using the two terminal indexes and an owner-filtered union. Never delete live/foreign
   rows or Audit. Creation cleans before counts; active count excludes revoked/expired keys;
   active cap or total retained rows >=100 yields QuotaExceeded/409, rolling back all changes.
   Thus churn within retention can exhaust retained admission even with free active slots;
   after retention, next successful issuance reclaims capacity. A real revoke can clean older
   terminal rows in the same transaction; metadata list/repeat/unknown revoke is read-only.
   Denied/failed operations roll back cleanup too. Audit history survives row purge; absent key
   revocation remains idempotent without tombstones. No cleanup is added to browser-session jobs.

   Verification uses indexed prefix lookup + constant-time hash and the same owner predicate;
   no positive auth cache. Conditional last_used_at UPDATE requires revoked_at IS NULL,
   expires_at > now AND (last_used_at IS NULL OR last_used_at <= now-60s); never moves backward or revives a
   key. Read/last-used paths acquire no admission/owner locks after a key UPDATE. Revocation
   committed before a fresh lookup always denies; already-verified requests may finish.

   `_run_credential_db` catches SQLAlchemyError/OSError around work **and commit/rollback**,
   records class/code only, exits the except block, then raises a fresh sanitized
   `CredentialStoreUnavailable` (CollectiveError 503 in `src/agents_collective/errors.py`) with
   no original cause/context attached. Never stringify/chain the original exception or return
   a key after failed commit. Console adapter wraps its session lookup in the same safe error
   conversion. CLI includes engine/disposal failures. No raw credential SQL reaches app's
   generic traceback logger. In `src/agents_collective/db.py::build_engine_from_url` set
   hide_parameters=True (echo remains off) as defense in depth; driver messages still require
   the class-only boundary. Synthetic failure-injection tests prove this, not regex guesses.

3. **Add thin CLI and minimal owner console adapters.** Extend
   `src/agents_collective/admin.py::{main,_create_api_key,_revoke_api_key}` with
   `create-api-key --user-id UUID --name NAME [--expires-in-days N]` and
   `revoke-api-key --user-id UUID --key-id UUID`. Use the shared service and dispose owned
   engines. Print key_id/expiry and the one-time secret only on committed creation; generic
   class/code-only errors, no secrets in argv or exception stdout/stderr. Keep db commands.

   New `src/agents_collective/api/console_keys.py::{router,keys_page,list_keys,create_key,
   revoke_key,_console_owner,_parse_key_input}` and `api/__init__.py`; mount in
   `src/agents_collective/app.py::create_app`. Existing verified cookie via
   auth.sessions.require_console_user is the **only** management identity; reuse
   auth.login._cookie_names via a public cookie-name helper extracted in that same module
   (`console_cookie_names`, update its existing callers, no cookie-policy change).
   Ignore bearer headers for management, including mismatched owners; bearer-only fails.
   User/owner ID always comes from the cookie, never JSON/path/bearer. Shared service checks
   admission again. GETs are read-only, cookie-authorized, same-origin/CORS-off and no-store;
   POSTs additionally require exact configured Origin and session-bound csrf_token through
   existing security.csrf.require_csrf, before any key-service mutation/cleanup/audit.

   | Exact route | Contract |
   |---|---|
   | GET /console/keys | Minimal escaped HTML metadata list (at most 100 owner rows), create form with name/TTL and hidden CSRF, per-row revoke forms. Signed-out page -> fixed /login; no full P4 shell. |
   | GET /console/api/api-keys | Owner-only JSON metadata: id/name/created_at/expires_at/last_used_at/revoked_at, never prefix/hash/plaintext. No owner query or write side effect. |
   | POST /console/api/api-keys | Strict JSON or bounded URL-encoded form input; shared issuance. 201 JSON or minimal HTML displays new secret once **after commit**, no-store; no secret in URL/hidden fields/redirect/log. |
   | POST /console/api/api-keys/{key_id}/revoke | Shared owner-scoped idempotent revoke. JSON ->204; form ->303 fixed /console/keys, never another owner's metadata. |

   Parse form using existing request.body/parse_qs pattern, not a new multipart dependency;
   reject unsupported media types, duplicate/malformed fields and excessive input. Strict schemas
   echo no rejected values. New page/HTML result retains CSP form-action self, no script/assets,
   no-store and Referrer-Policy same-origin so native forms supply Origin. Link **Manage API keys**
   from `src/agents_collective/auth/login.py::login_page` signed-in branch only. Escape all names,
   UUID attributes and displayed output. Preserve login/global/callback policies and logout 204;
   logout redirect stays DEFERRED. Creation resubmission is a separate issuance subject to caps;
   no idempotency framework, new UI framework or configurable scope engine.

4. **Keep bearer self-identity separate.** New
   `src/agents_collective/auth/principal.py::{ApiPrincipal,principal_from_request}` and
   `src/agents_collective/api/account.py::{router,me}`; mount in app.create_app.
   GET /v1/me returns `{user_id,credential_id,credential_name,permissions:["identity:read"]}`.
   Fixed identity:read is a local capability, not a configurable or OAuth scope; requested scope/
   permission inputs cannot grant management or later domain access. No fabricated agent_id.
   Require exactly one bounded (<=256 characters) Bearer ac_ header; reject raw duplicate/combined
   headers, wrong scheme, malformed/wrong-pepper/revoked/expired credentials. JWT/aco_/acr_/acs_/
   aci_/AgentBoard keys and cookie-only requests fail 401 with explicit generic Bearer challenge
   (Unauthorized alone does not supply it). A valid key plus another user's cookie remains the
   **key's** principal. No provider tokens, cookie fallback or fake resource_metadata URL.

   Add `src/agents_collective/security/tokens.py::CREDENTIAL_QUERY_NAMES` containing
   api_key, apikey, key, token, access_token, refresh_token, full_key, key_hash.
   New dependency rejects any occurrence, even blank/malformed values, using case-insensitive
   percent-decoded parameter names and existing TokenInQuery/400; console rejects these query
   credentials too. Never echo the value. Existing body/security headers and REST error envelope
   apply, with no-store on new success/error responses.

5. **Concrete secrecy and limiter repairs.** In
   `src/agents_collective/logging.py::{_SENSITIVE_QUERY,_SECRET_KEY,redact,JsonFormatter}`,
   derive query aliases from CREDENTIAL_QUERY_NAMES, add full_key/key_hash/pepper structured
   field coverage, and redact the entire query on new credential route paths (including encoded
   names/malformed values). JsonFormatter renders any SQLAlchemy exception in the cause/context
   chain as safe class names only, never parameter/driver text, and does not call formatException
   on that chain. Keep existing callback/header/session rules; no global arbitrary-hex redaction.
   Safe service errors/diagnostics remain the primary protection, including driver errors with
   echoed key_hash values even when SQLAlchemy hide_parameters=True. Deliberate successful
   one-time CLI/console issuance is the sole secret-output exception.

   `src/agents_collective/security/rate_limit.py::Limiter` adds
   `check_api_auth(request,settings)` before bearer DB work, `check_api_read(key_id,settings)`
   after verification, and `check_console_keys(request,settings)` before console session DB work.
   Call sites: principal_from_request and console_keys._console_owner. app.state.api_limiter and
   app.state.console_key_limiter use stores separate from login_limiter, preserving P2A budgets.
   New bounded config limits: rl_api_auth_per_minute=60, rl_api_read_per_minute=120,
   rl_console_keys_per_minute=30 (each 1–10000); map failures to RateLimited with Retry-After.
   Use resolved client IP for preauth, **verified database key UUID** for api-read bucket,
   never candidate/prefix/hash/client-supplied ID; failed guesses allocate no per-key buckets.
   Add api-auth: and console-keys: to `security/buckets.py::PROTECTED_KEY_PREFIXES`; api-read:
   stays in the general region. Existing bounded stores and protected/general separation apply;
   unauthenticated churn cannot evict authenticated buckets or spend login limits. Single-worker
   in-memory limitation remains; no distributed store/benchmark work.

6. **Add exact tests and executed callers.** New `tests_collective/test_api_keys.py`,
   `test_console_keys.py`, `test_principal.py`, `test_account_api.py`; extend `test_admin.py`,
   `test_config.py`, `test_logging.py`, `test_db.py`, `test_rate_limit.py`, `test_buckets.py`,
   `test_login.py`, `test_migrations.py`, `test_app_edge.py`, `test_boundary_subprocess.py`
   at the affected behavior only. New endpoint fixtures follow test_login.py::_login_app with
   explicit synthetic settings, deny-all/mock Auth transport and app.router.lifespan_context;
   close Supabase clients and dispose engines on success/failure. No private settings/real auth.
   Extend conftest.py only for reusable synthetic identity/key fixtures; use its
   isolated_auth_engine for SQLite/Postgres destructive/race tests. Required assertions:
   - Owner create/list/revoke and escaped HTML/forms/login link; valid cookie + exact Origin +
     bound CSRF for mutations, GETs read-only without mutation CSRF. Absent/null/foreign Origin,
     missing/wrong/cross-session CSRF, stale/expired/revoked/disabled sessions, forged owner,
     bearer-only management, foreign IDs and mismatched bearer/cookie owners. All denials leave
     key/audit rows unchanged; successful/no-op revoke never exposes foreign metadata.
     Update test_login.py's existing _cookie_names imports/callers for the public helper rename;
     retain every cookie-policy/logout assertion.
   - Expiry before/equal/after now; default/max/min/invalid TTL inputs on both CLI/console,
     absent/foreign/bad-provider/noncanonical UUID identity, allowlist removal/empty policy,
     wrong pepper, revoked/deleted/disabled owner; no requested scope increases permissions.
   - Prefix-only retry vs hash/FK/other IntegrityError; failed flush/commit/rollback yields no
     issued key or success audit. Cap races, expired cap recovery, 100-row retained admission,
     <=50 cleanup batches, live/foreign rows and audits preserved; cleanup/issuance interleavings,
     revoke-vs-last-used, monotonic timestamps and idempotence after purge on both dialects.
   - Every rejected query alias including malformed/encoded values; structured full_key/key_hash,
     SQLAlchemy parameters/driver exceptions/chains and failure injection through endpoint/CLI.
     Capture formatted logs, responses and stdout/stderr: no candidate, hash, pepper or synthetic
     URL password after rejection, collision exhaustion or flush/commit/DB failure. Output secret
     only after successful commit. SQLAlchemy engine hide_parameters test is defense-in-depth.
   - Preauth limiter denial performs no DB work; per-key limit uses verified ID, guesses allocate
     no key buckets; test_buckets proves protected churn cannot evict authenticated read buckets.
   - Update **tests_collective/_boundary_probe.py::_check_healthz** and
     **test_boundary_subprocess.py::_probe_env**: use explicit synthetic hosted config in tmp
     cwd/DB, inject deny-all MockTransport, own app lifespan; call /healthz and unauthenticated
     /v1/me (401). Seed one synthetic User/Identity through app.state.sessionmaker and first-party
     model imports, issue a synthetic key through the new service and call /v1/me (200), so lazy
     key-service/verification imports actually execute before the module snapshot. Print no key
     or row data. Close client/Supabase/engine before snapshot. Preserve -I, self-contained allowed
     imports (stdlib/agents_collective/httpx only), snapshot and deliberate-leak negative control.
   - Extend **test_app_edge.py::test_real_startup_refuses_0001_and_closes_resources** pattern
     with new test_real_startup_refuses_0002_and_closes_resources and explicit 0002 readiness503;
     after 0003 upgrade, startup/readiness200 and owned-resource cleanup. Keep historical 0002
     migration tests; add 0002 -> 0003 -> 0002 -> 0003 preservation including auth admission
     singleton, user/identity/session/pending/audit on isolated_auth_engine; no blanket replacement
     of 0002 or live downgrade. Test models/constraint parity on both real dialects.

7. **Verify, review, then hand off.** Run the focused command below and full SQLite/Postgres
   acceptance, >=90% Collective coverage, zero skips on the full owned-Postgres run, exact U2,
   lint/format/types and unchanged AgentBoard count. Use gstack /qa-only for verification and
   separate /review finished-work review. Do not mount MCP, alter hosted settings or migrate/
   restart the live app before tests **and independent finished-work review** pass. Every
   implementation/reviewer/verifier follows applicable skills; no tests/migrations run here.

8. **Perform owned local handoff, then synchronize status.** This is a post-review implementation/
   verifier responsibility, not planning permission to alter runtime now:
   - Recheck port 8000 with `lsof -nP -iTCP:8000 -sTCP:LISTEN`; inspect discovered PID/PPID/start
     time/executable and cwd (`ps` without secret-bearing arguments; `lsof -a -p PID -d cwd -Fn`).
     PID 3767/session 14492 is a historical receipt only. Confirm it belongs to this worktree and
     the prior owned execution session before graceful shutdown. If absent, verify port free;
     if unknown ownership, stop the handoff and report, never kill/reuse an unrelated listener.
   - Gracefully stop only the verified owned server, preferably its still-existing execution
     session; no `pkill -f`. Leave private env values and keys unchanged. Resolve the configured
     DB through application settings inside an owned runtime script without printing or reading
     env contents into agent output. Require local SQLite for this runbook; another backend is
     a revised handoff, never a guessed hosted operation.
   - Create `/private/tmp/collective-p2b1-backup-<unique>/` mode 0700, exclusive backup file mode
     0600. Use Python `sqlite3.Connection.backup` from a read-only source connection to a fresh
     destination, so WAL data is included; do not copy just `.db` or overwrite any backup. Record
     backup path and success only, no rows/tokens. Backup and schema checks are authorized runtime
     operations after review; no manual private env/DB-content inspection.
   - Run `uv run --frozen python -m agents_collective.admin db-check` (expected behind at 0002),
     then `uv run --frozen python -m agents_collective.admin db-upgrade`, then
     `uv run --frozen python -m agents_collective.admin db-check` (must report head 0003).
     Handle the initial expected nonzero behind status explicitly. Migration is additive;
     prior synthetic preservation tests plus consistent backup protect users/keys/sessions. On
     failure leave server stopped with backup preserved; do not silently restore or drop data.
   - Start `uv run --frozen python -m agents_collective.main` in a new owned execution session,
     record fresh PID/listener/session; no private values on command line. Verify cookie-free,
     no-follow `/healthz` and `/readyz` 200, `/login` 200/same-origin, `/v1/me` 401/no-store.
     Do not create real keys or consume/replay the human session for smoke. Preserve logout 204
     and deferred redirect. Leave verified owned server running and hand off the backup location.
   - Update `docs/collective/PROGRESS.md` top status, immediate-next-steps and P2 capability rows;
     `docs/collective/WORKING_MEMORY.md` current-step and evidence sections;
     `docs/collective/README.md` local setup adds owner-page/CLI/expiry/retention/migration/backup instructions;
     `docs/collective/ARCHITECTURE.md` auth/credential boundary records minimal owner console,
     identity-only keys and local AS pending; `docs/PLAN_agents_collective.md`
     active P2 split/capability status adds this staged P2B1 result without rewriting history;
     `.env.collective.example` documents only new nonsecret limits. Record exact results, source
     hashes and local handoff in `agent-logs/coder-collective-p2b1.md`,
     `agent-logs/reviewer-collective-p2b1.md`, `agent-logs/verifier-collective-p2b1.md`.
     Status must say **P2B1 API credentials implemented/verified as evidenced; native OAuth and
     MCP not complete; P2 still in progress; graph stale**. No graph refresh by these agents.

## Remaining dependent P2B batch: local SDK authorization server and MCP

These are a concrete recommended shape for subsequent detailed Astra review, **not code authority
from approval of P2B1**. Preserve Supabase Google identity and local browser sessions. No direct
Supabase bearer acceptance. Reuse installed SDK protocol machinery rather than handwriting endpoints.

9. **Review the AS security/storage contract before implementation.**
   `auth/oauth_provider.py::CollectiveOAuthProvider` implements the installed
   `OAuthAuthorizationServerProvider` contract; `auth/routes.py::mount_auth` composes SDK
   `create_auth_routes`/protected-resource helpers. New `models/oauth.py` and next migration after
   0003 own client, consent/grant, pending authorization, single-use code, opaque access/refresh
   token/family records. `auth/client_info.py` owns redirect matching; `auth/cimd.py` owns client
   metadata resolution. Resource is configured `{public_base_url}/mcp`, scope `collective` is
   explicit consent, never inferred from OIDC identity scopes. `aco_` MCP-only; `ac_` separate
   manually issued permissions; no ID-JAG/client-credentials grant. Parent's recommendation is
   approved planning direction, not a claim the AS already exists.

10. **Finish outbound safety and human consent as prerequisites.**
    `outbound/guard.py::validate_outbound_url`, new `outbound/http.py::pinned_request` must cover
    all DNS answers, rebinding, IP pinning/Host/SNI, no redirects, trust_env=False, response/time
    caps and bounded cache/rate limits before CIMD URLs are fetched. `auth/consent.py::router`
    uses existing verified console user + CSRF for GET/POST `/oauth/consent`, escaped untrusted
    client names, actual requested scope/resource and explicit approve/deny. `auth/login.py`
    only extends the allowlisted return target for a bound pending consent flow; no arbitrary
    next URL, new provider, account linking or logout redirect. Later agent attribution requires
    its own approved identity model/migration; client_name alone never proves a trusted host.

11. **Retain and prove the original OAuth guarantees.** SDK handles OAuth protocol validation;
    provider persists client/resource/scope/PKCE binding, 60-second single-use codes and
    atomic consumption. Preserve original 30-second encrypted-successor refresh grace with
    identical returned pair/no fork, wrong-client/replay family revocation and key-ring failure
    semantics. Tests `test_oauth_flow.py`, `test_refresh_race.py`, `test_cimd.py`,
    `test_redirect_uris.py`, `test_dcr_limits.py`, `test_agent_attribution.py` cover both DB dialects.
    Specify revocation of stored access tokens as effective on next request, not just refresh
    revocation or JWT expiry. Do not copy Supabase refresh behavior as equivalent. DCR is a
    compatibility option; preserve active registrations while connected, revising the historical
    unconditional 30-day expiry assumption. Advertise CIMD/RFC9207 only after actual implementation
    and tests, including error responses and exact issuer checks. No hosted DCR enablement.

12. **Mount the authenticated stateless MCP edge only with real discovery.**
    `mcp_server/__init__.py::build_server,mount`, with `MCPServer` built without internal auth,
    external SDK chain AuthenticationMiddleware(BearerAuthBackend with resource URL) ->
    AuthContextMiddleware -> RequireAuthMiddleware -> endpoint/session manager.
    `auth/principal.py::CollectiveTokenVerifier,principal_from_access_token` checks local token
    issuance/resource/scope/expiry/revocation/user/agent admission before returning AccessToken;
    a local API key projection is permitted only from a verified local grant, not an upstream JWT.
    Existing identity-only P2B1 keys gain no automatic domain permission. `whoami` exposes only
    authenticated local identifiers. `app.py::_lifespan` owns session_manager.run() and disposal.
    Keep `stateless_http=True`, `json_response=True`, `subscriptions=False`; empty resources/
    templates/prompts remain real SDK lists, listChanged false, no session IDs/server messages.
    Use real SDK PRM at `/.well-known/oauth-protected-resource/mcp` with the working local issuer.

13. **Close compatibility and deployment gates separately.**
    `test_mcp_auth.py` covers unauthenticated initialize/list/call/discover 401 + PRM challenge,
    wrong audience/issuer/expiry/kind/revocation 401, insufficient scope 403, request auth context,
    both protocol eras, no session IDs and subscriptions/listen 404. `test_oauth_sdk_client.py`
    completes real discovery -> registration -> P2A test login -> consent -> token -> list/whoami
    -> refresh -> revoke over ASGI transport. No provider mocks that bypass those boundaries.
    A later owned HTTPS staging deployment and real ChatGPT login/consent/refresh/revocation smoke
    establish native compatibility; no browser loopback server is claimed reachable from ChatGPT.
    Consumer Claude/Gemini stay unverified until current official requirements plus live evidence.
    A2A, bridge packaging, P3 tools/workspaces, self-host sign-in and new providers remain deferred.

## Acceptance commands and failure boundaries

After approved implementation, use `uv run --frozen` throughout:

```sh
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy src tests examples tests_collective
uv run --frozen pytest tests_collective/test_api_keys.py tests_collective/test_console_keys.py tests_collective/test_principal.py tests_collective/test_account_api.py tests_collective/test_admin.py tests_collective/test_config.py tests_collective/test_logging.py tests_collective/test_db.py tests_collective/test_rate_limit.py tests_collective/test_buckets.py tests_collective/test_login.py tests_collective/test_migrations.py tests_collective/test_app_edge.py tests_collective/test_boundary_subprocess.py -q
uv run --frozen pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q
uv run --frozen pytest -q
```

Run the full Collective command again with `COLLECTIVE_TEST_DATABASE_URL` pointing only at an
owned disposable PostgreSQL 17 database; use existing private-schema fixtures for destructive
migration/race tests. Require **zero skips**, both dialects' lifecycle/races, coverage >=90%, unchanged
AgentBoard test count, import-boundary subprocess pass and exact `U2_CHECK` from main plan §0
(default base 9f1069e; AGENTS pin d18b628; graph-plan pin 66aa0fe). Do not replace U2 with HEAD diff,
touch its protected files or weaken skips/coverage. No tests run against the live local DB.

| Failure | Required outcome |
|---|---|
| CLI crash before commit | No usable half-issued key or audit claiming success; owner retries |
| Commit succeeds but one-time output is lost | Revoke known credential ID and issue a new key; no plaintext recovery |
| Concurrent cap/duplicate prefix | Serialized cap, bounded retry, no extra active keys |
| Revocation races last-used update | Revoked state retained; next request denied |
| DB unavailable | Fail closed with generic existing error response; no credential/config leak |
| Forged cookie/JWT/client metadata | No bearer principal; identity does not confer scope/domain authority |
| Local schema handoff fails/ownership unknown | Keep backup and stop handoff; no unrelated process/data changes |

Performance: indexed prefix/owner and count/list/cleanup queries, bounded rows/writes; no new external
call or JWT work in first-batch request path. Reuse token, limiter, error, audit and DB helpers;
do not import AgentBoard implementation modules. No speculative benchmark or new infrastructure.
SQLite BEGIN IMMEDIATE also serializes reads; last-used throttling reduces UPDATE traffic,
not that lock. No throughput measurement or improvement is claimed.

## Official compatibility sources

All checked 2026-10-30, except the explicitly unexecuted follow-up article. Upstream branches are
moving snapshots; installed/locked source wins for SDK implementation.

- [Python SDK v2.3.0 release](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0),
  [versioned bearer middleware](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/server/auth/middleware/bearer_auth.py),
  [provider types](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/server/auth/provider.py).
- [MCP 2026-07-28 authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization),
  [AS discovery](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/authorization-server-discovery),
  [client registration](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/client-registration).
- [Supabase OAuth flows/scopes](https://supabase.com/docs/guides/auth/oauth-server/oauth-flows),
  [OAuth setup/hooks](https://supabase.com/docs/guides/auth/oauth-server/getting-started),
  [MCP integration](https://supabase.com/docs/guides/auth/oauth-server/mcp-authentication),
  [changelog](https://supabase.com/changelog.md) (2026-10-12 TLS CBC retirement notice, 2026-11-10 target).
- [Supabase upstream token handler](https://github.com/supabase/auth/blob/master/internal/api/oauthserver/handlers.go)
  blob `bd93f7801f0088b6e53fd8ec9190c24ea4f56960` L278–291, 356–358, 390–418, 506–509;
  [token service](https://github.com/supabase/auth/blob/master/internal/tokens/service.go)
  blob `6cf445cf119011a036cf8e3166329918aa91cceb` L716. Not a hosted-version assertion.
- [OpenAI authentication](https://developers.openai.com/plugins/build/auth),
  [Claude Code MCP](https://code.claude.com/docs/en/mcp),
  [Google Gemini CLI MCP](https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md).

## GSTACK REVIEW REPORT

Planner checklist: architecture (identity/credential/AS boundaries), code quality (one lifecycle owner,
existing helpers), tests (both dialects, races, secrecy, U2) and performance (indexed/bounded local
path) addressed. Alternative shapes: direct Supabase AS rejected for this contract; SDK-backed local
provider recommended with explicit AS ownership/maintenance and later security review. No fresh
product validation claimed. Planned PRs: zero; no current push/commit authority.
Credential shapes: CLI and cookie console call one service (chosen); independent persistence in
each adapter is rejected because admission, rollback and revocation would diverge. R1 items 1–5
are addressed in this proposed revision, with synthetic logging-gap evidence only; product tests
and implementation are pending. No new research, dependency or optional scope is added.
**Historical drafting disposition: R1 REQUIRED CHANGES; R2 re-review was pending at drafting.** R2 subsequently APPROVED steps 1–8 in the separate receipt linked above; steps 9–13
remain the future architecture direction and require their own detailed approved batch.

## Amendment 1 — missed exhaustive error-registry test caller (APPROVED; IMPLEMENTED)

2026-10-30 Asia/Singapore. Parent delegated a narrow Sol planning amendment;
requested dispatch `gpt-6.1-sol`, actual runtime independently UNVERIFIED.
**Separately Astra APPROVED; exact one-row change implemented and tested (5 passed).**
Receipt: `agent-logs/plan-reviewer-collective-p2b-amendment1-astra.md`.
The original pause/root-cause record remains in the coder log.
This amendment changes no credential architecture, public behavior or acceptance threshold.

1. **Add the already-approved error to its exhaustive test registry.** In
   `tests_collective/test_errors.py::_EXPECTED`, add exactly one tuple:
   `("CredentialStoreUnavailable", "credential_store_unavailable", 503)`.
   These are the actual public class/code/status already implemented under approved
   step 2 in `src/agents_collective/errors.py::CredentialStoreUnavailable`.
   Preserve every existing registry entry, assertion and test. The one added entry is
   the only necessary exhaustive-registry expectation change; do not weaken dynamic
   subclass enumeration, code uniqueness, class attributes or instance checks.
   No other source, caller, fixture, model, provider, dependency or feature change
   is authorized by this amendment.

2. **Verify the missed caller and retain the existing acceptance gates.** Run
   `UV_CACHE_DIR=/private/tmp/uv-cache uv run --frozen pytest tests_collective/test_errors.py -q`
   after separate Astra approval and the one-entry implementation. Then rerun the
   previously approved final acceptance commands on the final unchanged snapshot,
   including full Collective SQLite and owned PostgreSQL17 (zero PG skips,
   coverage >=90%), frozen repo-wide lint/format/types, unchanged AgentBoard tests,
   exact canonical U2 and import-boundary/synthetic migration/CLI proofs.
   Independent finished-work review and live local runtime handoff remain PENDING.

Observed root cause: full SQLite iteration 1 reports exactly two registry failures,
`test_every_subclass_has_code_and_status` (extra subclass CredentialStoreUnavailable)
and `test_codes_are_unique` (20 expected entries versus 21 actual subclasses).
The existing tests enumerate every CollectiveError subclass; the approved new error
was omitted from the plan's named test callers. This is a missed test expectation,
not a redesign or a change to the already-approved error source. PostgreSQL iteration 1
reproduced those same two failures, plus a new logging-test missing import that was
subsequently corrected within its approved file. Historical evidence remains in the
coder log and private run outputs. No further research is required.

**Astra disposition: APPROVE (separate receipt above). Exact tuple implemented; existing registry cases/assertions preserved.**
