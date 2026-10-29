# P2 hosted Supabase plan: P2A Google login

Status: Revision 2; original P2A plan approved by Astra. P2A F1-F5 repairs have independent finished-work **APPROVE**, with no required changes. Final offline acceptance remains 366 passed, zero skips, 94.71%; independent focused re-review passed 216 tests. Ignored local env is configured privately (0600), local SQLite is at head 0002, and owned server at http://127.0.0.1:8000 passed health/readiness, root/login browser smoke and non-followed Google authorize/cookie checks. Post-env hermetic checks: 39 passed, 1 PG case deselected. **REAL GOOGLE CALLBACK CONFIRMED** from the user’s successful-login report plus read-only server-side audit/Google-identity/active-session evidence at 2026-10-29 10:27:58 UTC. Live authenticated /auth/me, logout and old-session denial remain unverified; the user session is preserved. P1 CLOSED, P2 IN PROGRESS, P2B gated; no phase-wide completion. Evidence: `agent-logs/reviewer-collective-p2a-fixes.md`, `agent-logs/verifier-collective-p2a-local.md`, `agent-logs/coder-collective-p2a-review-fixes.md` and `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md`. Graph stale; no graph writes.
Planner dispatch: parent explicitly selected GPT-6.1 Sol; runtime identity is not exposed.
2026-10-29. Implements only the first meaningful P2 batch. P1 remains CLOSED.

## Decisions and evidence

- Hosted only. Supabase Google Auth replaces the old direct Google/GitHub/OIDC login design for P2A.
- Keep FastAPI and the existing local application database. No Supabase workspace database migration.
- Project `hrergvrsimjmcehxdmon`, name `Agents Colective`, URL `https://hrergvrsimjmcehxdmon.supabase.co`.
- Parent verified public Auth settings with TLS validation: Google enabled, signups enabled. Site URL
  `http://127.0.0.1:8000` and redirect `/auth/callback` are user-reported; exact dashboard allowlist
  still needs live callback confirmation. Parent found port 8000 free. Do not assume it stays free.
- Parent holds a modern publishable key privately. No service-role key, Google client secret,
  or Google credentials belong in the app. Google client secret stays in Supabase.
- Browser identity comes only from a server-verified Supabase user response and stable UUID.
  `user_metadata` supplies optional escaped display text only, never authorization.
- App mapping never joins by email. Supabase itself can link providers by verified email:
  this plan does NOT claim to disable that upstream behavior. P2A accepts Google-backed identities
  only. GitHub remains a future provider extension, gated on an explicit linking policy and tests.
- Ordinary Supabase JWTs, browser cookies, and Google tokens are not MCP hub credentials.
- P1 baseline is historical evidence: 210 tests, zero skips, 95.39% coverage, corrected U2 passed.
  New code needs fresh SQLite/Postgres evidence and >=90% Collective coverage.

## Ordered P2A implementation (Luna only after Astra approval)

1. **Restore the test runtime without changing dependency resolution.** No product change yet.
   Parent diagnosed `.venv/bin/python` targeting a broken temporary CPython installation with missing
   `encodings`; `/usr/local/bin/python3.13` is available. Inspect `uv venv --help`, confirm
   `--allow-existing` preserves installed files, then run
   `uv venv --allow-existing --python /usr/local/bin/python3.13 .venv` and
   `uv sync --frozen --all-extras`. Check `.venv/bin/python -c 'import encodings, ssl'`.
   Do not blindly delete `.venv`, change `uv.lock`, disable TLS, or diagnose this as an auth bug.
   If that exact repair is unsupported, report the help/error and request a revised repair path.

2. **Make tests hermetic before adding real configuration.** In `tests_collective/conftest.py`,
   isolate ambient `COLLECTIVE_*` settings and `.env.collective` for every test while preserving
   `COLLECTIVE_TEST_DATABASE_URL` for the existing Postgres fixture. Use an autouse monkeypatch
   of the settings class env-file default to `None`, and clear settings/engine caches before/after.
   Tests can still explicitly set their own environment or pass an explicit temporary `_env_file`.
   Update `collective_settings.make` to exclude `COLLECTIVE_TEST_DATABASE_URL` from its own
   environment deletion loop too; test factory invocation followed by pg_engine retains the URL.
   Retain the root-database guard and subprocess probe isolation. Add a fake auth
   transport fixture; default tests must fail on unexpected external Auth requests.
   In `test_config.py`, prove a deliberately hostile temporary env file and ambient Supabase
   variables cannot influence normal fixtures; prove explicit env/config tests still work.
   Existing `.env.collective` must never be read by ordinary tests, even after local wiring.

3. **Replace obsolete login configuration in `src/agents_collective/config.py::CollectiveSettings`.**
   Add `supabase_url`, `supabase_publishable_key` (SecretStr/repr suppressed),
   `console_session_ttl_seconds=28800`, `login_pending_ttl_seconds=300`,
   `rl_login_per_minute=10`, `rl_callback_per_minute=20`, `login_pending_max=1000`,
   `console_sessions_per_user_max=10` (positive bounded integers). Parse `public_base_url` as
   an origin: reject userinfo/query/fragment/non-root path, malformed host/port; normalize scheme,
   hostname, default port and optional trailing root slash. Require HTTPS in prod; dev HTTP only
   for explicit loopback (127.0.0.1, ::1, localhost), never arbitrary hosts. CSRF uses that origin.
   Callback is exactly normalized origin + `/auth/callback`, NO extra query/state/flow identifier,
   wildcard allowlist or Host/Forwarded-derived origin. PKCE/binding cookie supplies flow binding.
   Permit no Supabase config in dev (login returns a clear unavailable state); reject partial pairs.
   Validate configured URL as a hosted `https://<project-ref>.supabase.co` origin, no credentials,
   port override, query, fragment or path. Production requires the Supabase pair and existing
   HTTPS/pepper/Fernet/host restrictions; old provider IDs cannot satisfy `_check_prod`.
   Retire direct provider-secret/OIDC/login-code fields from active documented configuration;
   keep only compatibility fields needed by existing tests, explicitly inactive in hosted mode.
   Whenever hosted login is configured, require >=32-character token_pepper and valid nonempty
   Fernet key ring in dev as well as prod. No dev-login bypass. Update production fixtures in
   `test_config.py` and `test_app_edge.py::test_hsts_is_set_in_prod` /
   `test_openapi_and_docs_404_in_prod`; old GitHub IDs/login codes no longer enable sign-in.

4. **Add only P2A local models and migration.** New `models/identity.py::User, Identity`:
   `ac_users` has UUID-string id, nullable nonunique display email/name, created_at, disabled_at;
   `ac_identities` has id, user_id FK, issuer, subject UUID-string, provider, created_at,
   unique `(issuer, subject)`. No email uniqueness or lookup for identity resolution.
   New `models/auth.py::ConsoleSession, LoginPending`: `ac_console_sessions` has id, user_id FK,
   token_prefix/index, token_hash unique, csrf_hash, created_at, expires_at/index, revoked_at;
   `ac_login_pending` has id, browser_token_hash unique, verifier_enc, return_path,
   created_at, expires_at/index, consumed_at. Add `models/auth.py::AuthAdmission` /
   `ac_auth_admission` with singleton integer PK id=1 and CHECK(id=1), seeded by migration; this
   serializes bounded auth admission on Postgres (SELECT FOR UPDATE) and SQLite (BEGIN IMMEDIATE).
   All identity/session user FKs use ON DELETE CASCADE consistently in ORM and migration; Audit
   nullable actor strings remain unchanged. Use `UTCDateTime` and deterministic constraints.
   Register imports in `models/__init__.py`. New
   `migrations/versions/0002_hosted_login.py`, revision `0002`, down_revision `0001`;
   upgrade creates these five tables, downgrade drops children first. Do not rewrite `0001`.
   No LoginCode, custom OAuth tables, AgentWorkspace or workspace FK before their domain exists.

5. **Add the isolated hosted Auth adapter.** New `auth/__init__.py` and
   `auth/supabase.py::SupabaseAuthClient.authorize_url, exchange_code, get_user` using existing
   `httpx.AsyncClient`, injected transport, explicit timeout, `trust_env=False`, redirects disabled,
   and bounded response reads (64 KiB). Only the configured fixed Supabase origin is reachable.
   Build Google authorize URL with SHA-256 PKCE, wire `code_challenge_method=s256`,
   `provider=google`, `code_challenge`, fixed `redirect_to`, no apikey query or flow-ID option.
   POST `/auth/v1/token?grant_type=pkce` JSON `{auth_code, code_verifier}` using parent-verified
   official contract; accept valid 2xx only with strictly validated token/user response schema,
   never assume a particular 200/201 status. Use `apikey: <publishable key>`; verify identity with
   `GET /auth/v1/user`, `Authorization: Bearer <exchanged access token>` and the publishable key.
   Fail closed on timeout, redirect, invalid JSON, oversize, invalid UUID, anonymous user,
   unconfirmed email, absent Google identity, or identities containing an unapproved provider.
   Match issuer to the configured project, not a field accepted from the browser.
   Do not trust exchange-response user metadata or unsigned decoded JWTs. Discard access/refresh
   tokens after user verification; P2A app sessions have their own fixed expiry and no refresh.
   No new Supabase SDK dependency is needed. Use verified TLS and a valid certifi CA bundle
   if the repaired runtime requires it; never disable verification or lower cipher security.

6. **Add browser flow/session services.** New `auth/sessions.py::create_pending, consume_pending,
   resolve_user, issue_session, require_console_user, revoke_session` and
   `security/csrf.py::issue_csrf, require_csrf`. Reuse `security/tokens.py` `acs` generation,
   hashing, prefix parsing and constant-time verification; encrypt PKCE verifier with existing
   Fernet key-ring configuration (first key writes, all configured keys read).
   Pending flow uses random >=256-bit browser token, HttpOnly SameSite=Lax binding cookie,
   stored hash, SHA-256 verifier and configured expiry capped at 5 minutes. Callback has no
   app-added query/state. Never depend on upstream state echo. Browser binding + PKCE mandatory.
   Single active pending flow per browser; starting again invalidates the prior flow.
   Atomically consume pending row before exchange; no DB transaction held during network I/O.
   A failed exchange requires a new login; replay or concurrent callbacks cannot create sessions.
   `resolve_user` unique issuer/subject upsert handles concurrent first logins using a savepoint;
   savepoint includes BOTH new User and Identity so the losing race leaves no orphan User;
   duplicate emails do not merge users. Enforce disabled users and configured allowed_principals
   using canonical issuer/UUID entries, not mutable metadata. Document this setting's new semantics.
   Create fresh session on login, revoke replaced session, store only token/CSRF hashes.
   Expiry uses configured console_session_ttl_seconds (default 8h), checked with local disabled/
   revoked state on EVERY request; no sliding renewal. Upstream logout/account changes do not
   automatically revoke this local session; document this trust boundary in Collective docs.
   Prod cookies use `__Host-` names, Secure, HttpOnly, Path=/, no Domain; dev loopback uses
   explicit unprefixed names and Secure=false. Never trust forwarded scheme to lower security.
   CSRF is reconstructible: base64url HMAC-SHA256(token_pepper, UTF8("collective:csrf:v1:" +
   presented full opaque session credential)). Store SHA256(CSRF token) in csrf_hash at issuance;
   reconstruct only after session credential verification. require_csrf constant-time compares
   submitted token hash and stored hash and requires exact normalized configured Origin. Never
   return bearer credential or stored hashes. /auth/me and server-rendered logout form get the
   same derived token after restart/across tabs. Missing/foreign Origin/token fails; rotation
   changes CSRF. Callback is the narrow GET exception. Secret rotation invalidates old sessions.
   Add `auth/sessions.py::cleanup_auth_state`: in each admission transaction under singleton
   lock, delete up to 100 expired/consumed pending rows and 100 expired/revoked sessions, ordered
   by indexed expiry/revocation/consumption times (add corresponding indexes), then apply caps.
   Run on EVERY pending/session issuance, plus at most once per minute per process on auth/me
   and logout; bounded work, no new scheduler. Check total pending rows after cleanup against
   login_pending_max; cap includes unreclaimed expired rows, conservatively return 429 +
   Retry-After:60 if full. Lock + count + replacement/insertion are one transaction; enforce
   <=10 (configured) active sessions per user, revoke oldest before insert, then bounded cleanup.
   Admission lock is acquired before row locks by create/consume/cleanup/issue to avoid inversion;
   release before remote I/O. IP limiter runs BEFORE DB writes/admission, with no await between
   bucket check/consume in single worker. Cookie-less requests cannot bypass persistent cap.

7. **Add minimal real login UI/routes.** New `auth/login.py::router` provides `GET /`
   (303 redirect to `/login`, fixed local target) and `GET /login`
   (escaped server-rendered HTML, real Continue with Google link), `GET /auth/google`,
   `GET /auth/callback`, `GET /auth/me`, `POST /logout`; optional `GET /logout` must be 405.
   Successful callback sets session, deletes pending cookie and redirects to `/login` signed-in
   state; accept only an allowlisted local return path (`/login` initially), never arbitrary `next`.
   `/auth/me` returns local user id/display and session CSRF token, never provider/session tokens;
   unauthenticated/expired/disabled gives existing 401 envelope. `/logout` verifies CSRF,
   revokes local session atomically, clears cookie and returns 204. This is app logout;
   do not promise Google/Supabase global logout. Pending failures clear binding cookie.
   Reuse existing error envelope/security headers. HTML gets strict CSP with no inline script,
   no-store/no-referrer; no external avatars/scripts. Add templates under
   `web/templates/login.html` only if using existing Jinja dependency; preserve Figma work.
   `app.py::create_app` mounts router, constructs adapter and limiter in app.state;
   `_lifespan` closes the owned HTTP client while preserving engine disposal/revision check.
   Requests use app.state.sessionmaker, not unrelated global settings/session factories.

8. **Rate limits and callback secrecy are part of this batch.** New
   `security/rate_limit.py::Limiter` wraps existing `InMemoryBucketStore` and `resolve_client_ip`;
   apply per-IP login/callback limits with protected `login:` bucket prefix, bounded protected
   region and Retry-After on 429, before admitting/consuming persistent state.
   Single-worker in-memory limitation remains explicit; full API-key limits are P2B.
   In `logging.py`, extend redaction for actual callback query `code`, `state`, flow identifiers,
   auth_code, code_verifier, tokens and Cookie/Authorization headers, including formatted text,
   exception tracebacks and structured extras. Ensure uvicorn.access callback request targets
   have query removed/redacted before output; own application log statements alone are insufficient.
   Do not log upstream response bodies, redirect Location URLs or HTTP request headers on failure.
   Add audit success/logout/refusal records through existing Audit model with local IDs only.

9. **Tests and migration acceptance.** New `test_models_identity.py`, `test_login.py`,
   `test_sessions.py`, `test_csrf.py`, `test_rate_limit.py`, `test_supabase_auth.py`;
   extend `test_migrations.py`, `test_logging.py`, `test_config.py`, `test_app_edge.py`.
   Cover success, provider denial, missing/malformed code, absent/wrong/expired binding,
   wrong PKCE, pending replay/concurrency, timeout/redirect/oversize/non-JSON, user-verification
   failure, mixed/non-Google provider, anonymous/unconfirmed/malformed identity, disabled user,
   allowed_principals refusal, same UUID reuse, same email/different UUID isolation, first-login
   race, session rotation/expiry/revocation, cookie flags, CSRF/Origin failures, 405 logout GET,
   auth/me disclosure, 429 limits and spoofed XFF. Assert `GET /` returns 303 with Location
   `/login`, and following it renders the login view without authentication. This is an auth
   entry point only, not P4 console work. Test two independent browser cookie jars.
   Capture real uvicorn.access formatting and app middleware/exception handling using callback
   URLs with synthetic code/state plus secret headers; assert none survive serialized output.
   Capture actual HTTPX redirect/error logging with synthetic secret Location, apikey, Cookie
   and Authorization values, including exception paths; retain safe status/error diagnostics.
   Test repeat auth/me, restart reconstruction, parallel tabs, CSRF cross-session mismatch and
   rotation/logout; malformed origins/Host/Forwarded injection, foreign-browser injection and
   an old code arriving after replacement pending flow. Test cookie-less bursts, admission cap
   429, cleanup preserving live rows and consume/cleanup races on file SQLite and PostgreSQL.
   Identity race leaves exactly one User and Identity. Test FK rejection on both dialects.
   Exercise 0001->0002, fresh head, downgrade/re-upgrade, schema constraints on SQLite and
   isolated PostgreSQL; session/pending races on file SQLite and PostgreSQL. Preserve dynamic
   head_revision(), drift/constraint-name and synchronous migration coverage; startup refuses a
   real database left at 0001; an existing Audit row survives upgrade/downgrade/re-upgrade. Assert bearer routes cannot use console cookies.

10. **Acceptance commands and live readiness.** Run with a repaired frozen environment:
    `uv run ruff check src/agents_collective tests_collective`;
    `uv run ruff format --check src/agents_collective tests_collective`;
    `uv run mypy src/agents_collective tests_collective`;
    `uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`.
    Set only `COLLECTIVE_TEST_DATABASE_URL` to an owned disposable Postgres 17 database for
    the full test command: zero Postgres skips required. No developer/root database is touched.
    Separately migrate/check a fresh disposable SQLite and Postgres database using command-scoped
    `COLLECTIVE_DATABASE_URL=... uv run python -m agents_collective.admin db-upgrade` / `db-check`.
    Run the exact current U2 body from `.github/workflows/ci.yml` and the separate unchanged
    AgentBoard source/tests/examples invariant. Run existing full AgentBoard tests if shared
    runtime/dependency changes affect them; no baseline edits. Record actual counts and failures.
    After tests, parent supplies key privately for ignored `.env.collective`; verify ignore with
    `git check-ignore .env.collective`, never print its contents. `.env.collective.example` lists
    Supabase origin/key placeholder and existing app DB/pepper/Fernet settings, removes active
    direct Google secrets/OIDC/login-code instructions. Keep port/public URL 8000.
    Start only an owned app process, verify health/readiness and login redirect using `/browse`.
    Human completes Google sign-in; agent never enters credentials. Verify callback, /auth/me,
    logout and denied old session without printing secrets. If human action is pending, record
    LIVE CALLBACK NOT VERIFIED, not pass. Never change hosted OAuth Server/DCR settings here.

11. **Progress and Rev12 synchronization after reviewed implementation.** Coder updates
    `docs/PLAN_agents_collective.md` header/new Revision 12 section and §4 login/config/security,
    §6 P2 tasks, §7 tests, §8 security, §11 assumptions and O1/O6 answers; replace active custom
    OAuth assumptions with this P2A/P2B split while preserving historical provenance.
    `docs/collective/PROGRESS.md` and `WORKING_MEMORY.md` state P2 STARTED, P2A implemented or
    verification pending according to evidence, P2B gated, P1 historical counts unchanged.
    Update `docs/collective/ARCHITECTURE.md` auth/session boundary and `docs/collective/README.md` local login
    setup. Record coder/finished-work reviewer/verifier evidence in their own `agent-logs/`.
    These are future approved edits, not changes by this planner. No phase-wide P2 completion.

## Explicit remaining P2 work and gates

- Old P2.1: finish `outbound/guard.py::validate_outbound_url` and `outbound/http.py::pinned_request`
  for arbitrary CIMD/card targets: all DNS answers, rebinding/IP pinning, Host/SNI, caps, no redirects,
  trusted-environment isolation. P2A fixed-origin Auth adapter does not close this requirement.
- Old P2.2/2.3/2.7/2.8: separate reviewed batch adds Agent/ApiKey/AgentWorkspace only when
  workspace model exists, local identity disable/revoke behavior, API key issue/show-once/hash,
  scoped principal lookup, `/v1/me`, agent/key APIs and admin command, API limits/last-seen tests.
  Session, API key and OAuth token kinds remain distinct. Existing U2 boundary stays intact.
- Old P2.5/2.6/2.9: compatibility spike/report before architecture selection, not a custom OAuth
  server rewrite. Inspect official installed `mcp==2.3.0` source (lock confirmed) and Supabase
  official discovery/DCR/CIMD/resource/audience/custom scopes/JWKS/refresh/revocation contracts.
  SDK `AccessToken.resource`/AuthSettings enforce the protected resource; never bypass by assigning
  an arbitrary resource to an ordinary `aud=authenticated` token. Supabase docs currently describe
  standard scopes only and show authenticated audience: hub audience/scopes need demonstrated
  secure support. CIMD support and SDK end-to-end client behavior remain unverified.
- Prefer Supabase OAuth server if compatibility is proven. No hosted OAuth Server/DCR enablement
  until an approved human consent UI and compatible resource/scopes/agent-attribution design exist.
  If incompatible, bring a narrow reviewed architecture decision to parent; do not silently drop
  CIMD, GitHub, resource validation, consent, or revocation/refresh requirements.
- Future `mcp_server/__init__.py::mount/build_server` uses official `mcp.server.mcpserver.MCPServer`,
  stateless_http/json_response, request-scoped verified principal and whoami. Test unauthenticated
  initialize/list/call/discover, metadata challenge, wrong audience, insufficient scope, cookie
  rejection, API key revocation, SDK OAuth discovery-to-tool flow, no mcp-session-id and disabled
  subscriptions. Preserve actual SDK empty resource/prompt capabilities; not a community FastMCP.

## Review and scope record

Planner used gstack `/plan-eng-review` architecture/security/testing/performance checklist as a
planning framework. Separate r1 review required five changes; this r2 addresses them. The separate
Astra reviewer approved Revision 2 before coding (see the review log). No self-approval; U2/root README unchanged.
No branch, commit, push, P3, hosted configuration change, dependency expansion or graph refresh.
Only planner plan/log are written now. Preserve all pre-existing user/Figma/graph edits.

Official evidence: [PKCE](https://supabase.com/docs/guides/auth/sessions/pkce-flow),
[Python code exchange](https://supabase.com/docs/reference/python/auth-exchangecodeforsession),
[server get_user](https://supabase.com/docs/reference/python/auth-getuser),
[OAuth flows](https://supabase.com/docs/guides/auth/oauth-server/oauth-flows),
[MCP integration](https://supabase.com/docs/guides/auth/oauth-server/mcp-authentication).
Parent verified [official Auth OpenAPI](https://github.com/supabase/auth/blob/master/openapi.yaml)
and [auth-js GoTrueClient](https://github.com/supabase/supabase-js/blob/master/packages/core/auth-js/src/GoTrueClient.ts)
`_exchangeCodeForSession` / `_getUrlForProvider`: JSON exchange, GET user apikey+Bearer, lowercase
s256, no default flow query, query-inclusive redirect matching. REST research gate RESOLVED.
Parent fetched [official changelog](https://supabase.com/changelog) on 29 Oct: 12 Oct TLS notice
removes old CBC suites earliest 10 Nov; modern Python/OpenSSL with verified TLS is appropriate.
Changelog gate RESOLVED; planner did not independently repeat those fetches. Live human callback
and new implementation/test evidence remain pending.
