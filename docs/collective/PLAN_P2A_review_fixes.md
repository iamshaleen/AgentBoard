# P2A finished-work review fixes

Status: **Independent finished-work APPROVE; F1-F5 closed, zero required findings. Offline acceptance and private local setup/pre-auth smoke passed. Owned server remains at http://127.0.0.1:8000. REAL GOOGLE CALLBACK CONFIRMED by user report and read-only matching server-side audit/Google-identity/active-session evidence. Live authenticated /auth/me, logout and old-session denial remain unverified. P2B gated; graph stale.**
Date: 2026-10-29. Planner role requested as GPT-6.1 Sol (`gpt-6.1-sol`); runtime model
identity is not independently exposed. Original planning and later implementation are distinct; approval is the separate r2 receipt below.

Binding inputs: `agent-logs/reviewer-collective-p2a.md` F1-F5, P2 Supabase Revision 2,
and `agent-logs/plan-reviewer-collective-p2-r2.md`. This plan amends the P2A repair and
verification work only. The reviewed candidate passed **270 tests, zero skips, 93.53% coverage**,
Ruff/format/mypy and fresh SQLite/Postgres migration commands; that evidence predates these fixes.
That pre-fix finished-work verdict was REQUIRED CHANGES; the independent post-fix APPROVE below supersedes it. Real callback is now confirmed as recorded in the current receipt below.

## Approval and implementation receipt

Fresh approval: `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md`, APPROVE, reviewed plan
SHA256 `08e4e0267739fdc3c4303547119b2a72e569810f40ec6f2d87c85ff8a6da4e59`. r1 is not used as
approval. This receipt changes status metadata only; numbered repair contracts below remain as approved.
Tasks 2-11 implemented; task 12 offline checks passed: 366 tests, zero PostgreSQL skips, 94.71%
coverage, Ruff/format/mypy, fresh SQLite/Postgres migration CLI and exact U2. Task 13 evidence
synchronized. Task 12 independent finished-work review APPROVE: `agent-logs/reviewer-collective-p2a-fixes.md`, F1-F5 closed, 216 focused passes. Task 14 private ignored env/local DB/pre-auth server/browser smoke passed. Human reports successful Google sign-in; read-only local success audit, Google identity and active-session evidence confirms the real callback at 2026-10-29 10:27:58 UTC. Owned server session 10470/PID 56074 and user session remain running/preserved. Task 13 statuses synchronized from actual evidence in `agent-logs/verifier-collective-p2a-local.md`. REAL GOOGLE CALLBACK CONFIRMED; live authenticated /auth/me/logout/old-session checks remain unverified, P2B gated.
Evidence and changed paths: `agent-logs/coder-collective-p2a-review-fixes.md`. Graph stale; no graph writes.

## Scope, reuse and engineering assessment

Use gstack `/plan-eng-review` as the planning framework: architecture, code quality, tests,
performance. User named this output and all five remedies; no additional product/scope choice
is needed to draft them. Separate Astra approval is still mandatory before any code/test repair.
This plan is not a completed independent engineering review. No external reviewer was invoked.
Available runtime has no model-selecting delegation interface; model attribution is requested role,
not verified identity. Skill discovery/startup/state-log helpers and auxiliary artifacts are omitted
under the two-file planning write boundary. Existing session preamble and scoped evidence are reused.

Known file/function targets and earlier orientation suffice; no new broad search or normal Graphify
query is needed. Installed query unexpectedly writes `cache/last_query_stamp`; do not rerun it.
Never access `CLAUDE.md`, write `graphify-out/`, refresh the graph, or overwrite preexisting P1/Figma
work. These new documents make the graph stale. Future orientation must use a proven no-write
mechanism or an isolated copy outside the repository; source remains authoritative.

- **Architecture:** retain fixed hosted Auth origin, server `/user` verification, local sessions,
  admission singleton, and separate browser/bearer credentials. No new service/package/public API.
  Design-twice is unnecessary for these existing-boundary repairs. Sensitive transport diagnostics
  stay behind the shared logging boundary; app failure records retain safe event/status information.
- **Code quality / reuse [Layer 1]:** reuse `cryptography.fernet.MultiFernet`, current token/CSRF
  helpers, `UTCDateTime`, auth services, rate store and migration entry points. Add small private
  validation/redaction helpers only in the modules owning those contracts. No extraction project.
- **Tests:** add pytest/pytest-asyncio unit and integration regressions in existing Collective files.
  Use realistic synthetic REST fixtures, actual HTTPX/HTTPcore formatting and file SQLite/Postgres.
  Test names or total coverage are not behavioral proof. Preserve root-database guards.
- **Performance:** retain 64 KiB upstream/body caps, explicit HTTP deadlines, bounded cleanup,
  indexes and existing lock order. No remote I/O under admission lock, retries, scheduler, new
  cache or paid dependency. Keep redaction bounded by existing input/depth limits; no regex design
  with catastrophic backtracking, eval, literal_eval or parsing arbitrary log text as executable data.

Flow/coverage map (all new cases below are PROPOSED, not executed):

```text
HTTPcore response -> logging filters/formatter -> secret-free diagnostic [F1]
GET /auth/google -> bounded pending + first-key encryption [F2,F3,F5]
callback -> atomic consume/expiry -> retained-key decrypt [F2,F5]
         -> exchange schema -> authenticated /user policy [F4,F5]
         -> singleton identity/session issuance -> local session
auth/me + rendered form -> stable CSRF -> exact-Origin logout [F5]
file SQLite + PostgreSQL -> caps/cleanup/races/migration preservation [F5]
ordinary test startup -> no ambient/env-file configuration [F5]
```

## Ordered implementation tasks

1. **Obtain independent approval and freeze scope before coding.** A separate GPT-6 Astra
   (`gpt-6-astra`) reviewer uses gstack `/plan-eng-review`, reviews this plan against F1-F5 and
   Revision 2, and records APPROVE or required revisions in
   `agent-logs/plan-reviewer-collective-p2a-review-fixes.md`. Planner revises and reviewer rechecks
   until approved. Do not use the original P2 approval as approval of this repair plan. Parent then
   assigns the approved fixes sequentially to Sol per review-fix role rules; no parallel dependent
   agents. Every agent records requested model/runtime limitations, workflow, approved plan and
   graph-stale status. No branch/commit/push/PR/merge/deploy is authorized.

2. **Establish regression-before-repair evidence, F1-F4.** In
   `tests_collective/test_logging.py`, `test_supabase_auth.py`, `test_sessions.py`, `test_config.py`
   and `test_login.py`, add the cases in tasks 3-6 before their corresponding product changes.
   Run focused commands and record the specific expected-contract assertions failing against
   the original reviewed behavior in `agent-logs/coder-collective-p2a-review-fixes.md`.
   Record red-to-green per finding; do not call an infrastructure/setup exception a reproduced bug.
   Existing reviewer captures 001/002 supply additional prior evidence, not substitutes for durable
   regressions. For F5 missing-coverage cases, add tests first; a correct guard may pass immediately.
   Record that honestly rather than forcing a failure or breaking production code to manufacture red.
   Then repair the owning layer, rerun original + adjacent tests, and retain the original failure evidence.

3. **F1: close actual transport and rendered-header logging leaks, preserving safe status.**
   Change `src/agents_collective/logging.py::{redact,_is_secret_field,_redact_value,
   RedactingFilter.filter,JsonFormatter.format,configure_logging}`; change
   `auth/login.py::google_callback` only if needed to keep safe status/error diagnostics consistent.
   Add small private header-name/value helpers in logging.py if needed.
   At the configured handler boundary, suppress sensitive HTTPcore transport header trace records
   defensively, rather than relying on upstream log-level defaults or colon-only regexes. Continue
   redacting all log sinks that remain enabled. Recognize header maps and `(name,value)` lists/tuples,
   including bytes keys/values, nested extras, mixed case, duplicate headers and Location.
   Already formatted tuple/dict representations, exception chains and stack text must also be safe:
   redact the full sensitive header value/Location; conservatively omit an unsafe complex header
   fragment/message when its boundaries cannot be safely determined. Never deserialize arbitrary
   text with eval/literal_eval. Retain redaction of callback query/code/state/flow/verifier/tokens,
   cookies, apikey and Authorization; do not start logging bodies or request headers.
   Replace the overbroad secret-field treatment of benign numeric `status_code`/safe error diagnostics
   with an explicit narrow distinction; secret names such as auth_code/code_verifier remain redacted.
   Tests in `test_logging.py` cover formatted `%s`/`%r`, structured extras with bytes-pair headers,
   dicts, nested sequences, actual formatted exceptions/stack info and safe status 400 retained.
   Tests in `test_supabase_auth.py` drive real AsyncHTTPTransport/HTTPcore over a synthetic in-process
   network backend returning redirect/error headers; MockTransport alone is insufficient. Capture
   configured serialized output at DEBUG and INFO, not only caplog's unformatted records. Assert no
   synthetic cookie/apikey/Authorization/Location values survive and a safe failure diagnostic does.
   Include app middleware/uvicorn.access callback formatting and failure/exception vectors in
   `test_login.py`/`test_logging.py`. This is a synthetic protocol replay, not a live TLS/Auth claim.

4. **F2: implement retained-key reads with first-key writes.** In
   `src/agents_collective/auth/sessions.py::_fernet`, return a MultiFernet constructed from the
   configured Fernet keys in order; `create_pending` encrypts with its first key and
   `consume_pending` decrypts with all retained keys. Preserve atomic consume-before-exchange,
   expiry/browser binding checks and fail-closed behavior. Do not try decryption before verifying
   binding, catch-and-recreate pending state, revive expired rows or re-encrypt/renew consumed flows.
   `tests_collective/test_sessions.py` creates a flow with `[old]`, consumes with `[new,old]`
   under unchanged pepper and proves the original verifier; a new flow under `[new,old]` decrypts
   with new alone and not old alone. Cover single-key operation, unavailable old key/corrupt ciphertext,
   expired binding at the boundary despite decryptable ciphertext, wrong/missing binding, replay,
   concurrent consume and replaced-flow refusal. Assert failed decrypt remains consumed and cannot
   later be replayed merely by adding a key back. In `test_login.py`, cover a flow spanning an
   app restart/key-ring update; at most one callback succeeds and only successful valid binding
   reaches token exchange. No token/PKCE plaintext is persisted or emitted in test output.

5. **F3: enforce pending TTL <=300 seconds.** Change
   `src/agents_collective/config.py::CollectiveSettings.login_pending_ttl_seconds` upper bound
   from 900 to 300; keep default 300 and existing lower bound. Preserve
   `auth/sessions.py::create_pending` and `auth/login.py::start_google` use of the validated value.
   In `test_config.py`, test 300 accepted, 301/900 rejected and existing lower bound; test explicit
   env-file/env-var configuration as well as constructor values. In `test_sessions.py`, freeze the
   service clock and assert expires_at-created_at exactly configured <=300. In `test_login.py`,
   assert pending cookie Max-Age follows the same lifetime with dev/prod flags and fixed callback.

6. **F4: validate a compatibility-safe, explicit REST contract.** Change
   `src/agents_collective/auth/supabase.py::{SupabaseAuthClient.exchange_code,get_user}` with
   private validators in that module; update realistic success factories in
   `tests_collective/test_supabase_auth.py` and `test_login.py`.
   Before finalizing validators, inspect the current official Supabase Auth OpenAPI/GoTrue exchange
   and user serializer contracts already cited in Revision 2. Use installed Supabase security skill
   and gstack `/browse` for any necessary current public source lookup. Record precise source/version
   and required-versus-optional fields in coder log. No real Auth call or credentials are needed.
   Do not turn every OpenAPI optional field or SDK-only property into a required REST field.
   If official behavior conflicts with these proposed required fields, report it for a narrow plan
   revision/Astra review rather than silently widening policy or rejecting valid users.
   Exchange contract: JSON object, nonempty bounded access/refresh strings, Bearer token type,
   positive integer expires_in excluding bool, and user object with valid UUID id; reject missing,
   null/wrong-type required fields. Do not require refresh_token_expires_in, expires_at, provider
   tokens, identities or arbitrary user metadata in the exchange object when the REST contract does
   not require them. Accept extra fields, documented nullable/optional values and valid 2xx success
   statuses including 200/201. Access tokens remain opaque; do not require JWT shape or use decoded
   claims/exchange user metadata for authorization. Preserve authenticated GET /user as the authority.
   User contract: canonical UUID, anonymous refusal, Google-backed app metadata and a nonempty
   identities list containing only approved Google identities, with type-safe provider checking.
   Require a real nonempty RFC3339 email_confirmed_at timestamp, accepting documented fractional
   seconds and Z/numeric timezone offsets, not only one literal timestamp format. Preserve optional
   display email/name semantics; do not add email uniqueness or authorization by mutable metadata.
   Keep the existing explicit is_anonymous=false/Google policy unless official valid REST evidence
   requires a reviewed compatibility clarification. Unknown extra fields are tolerated.
   Test each malformed field independently with every other field valid; include true/false expiry,
   missing/empty/malformed user id, bad confirmation timestamp, anonymous/mixed/non-Google identity,
   unhashable/malformed provider shapes, valid optional omissions/nulls, realistic extra fields and
   both successful statuses. All failures raise generic AuthFailure without secret response details;
   route integration proves failed exchange OR user verification cannot create a local session/user.

7. **F5: cover real session/pending expiry, disable and CSRF restart behavior.** Extend
   `tests_collective/test_sessions.py::{test_session_rotation_expiry_and_logout_revoke,
   test_pending_expiry_cap_cleanup_and_live_row_preservation}` or split their misleading broad names
   into focused cases; extend `test_csrf.py` and `test_login.py`.
   Inject/freeze service utcnow and monotonic time without sleeps. Check just-before, equal-to and
   after expiry; no sliding extension on repeated reads. Disable a user AFTER session issuance and
   assert subsequent /auth/me and logout/session resolution are denied without privileged effect.
   Create a second app/client against the same disposable database and keys, carrying only the
   simulated browser cookie; prove restart reconstruction, same token across tabs and rendered
   escaped signed-in logout form, correct no-store/CSP, cross-session token mismatch, missing/foreign
   Origin, session rotation changing CSRF, old session denial and logout revocation. Exercise keys,
   cookies, stored hashes and response disclosure assertions separately. Use original app lifespans
   and close clients/engines; no unrelated global sessionmaker fallback.

8. **F5: prove persistent caps and cleanup interleavings on both dialects.** Extend
   `tests_collective/test_sessions.py` with shared scenario helpers run against file_engine and
   pg_engine; keep the root-DB guard and avoid concurrent shared-connection in-memory SQLite.
   Cover pending count at cap-1 with competing admissions, full-cap refusal and Retry-After:60,
   replacement at cap, and conservative counts including unreclaimed expired rows. Assert durable
   count never exceeds cap after committed operations; refusals create no extra pending state.
   Seed >100 expired/consumed pending rows and >100 expired/revoked sessions plus live rows; verify
   each cleanup invocation deletes at most 100 of each, advances on later calls and preserves live
   rows. Exercise consume-versus-cleanup in both orders: a live flow remains usable once, while a
   consumed/expired flow cannot resurrect; cleanup-versus-issuance preserves session/pending caps.
   Coordinate with asyncio events and actual database transactions/locks, use finite timeouts and
   assert final rows and returned outcomes. Do not use timing-only sleeps or barriers that require
   a second task to acquire a lock held by the waiting first task. Retain existing first-login,
   session-issuance and consume races with exactly one User/Identity and no orphan.
   Verify cleanup cadence with injected monotonic time for auth/me/logout and every issuance.
   Only if a new regression exposes a defect, adjust the narrow existing owning function in
   `auth/sessions.py::{create_pending,consume_pending,cleanup_auth_state,_maybe_cleanup,
   issue_session,require_console_user,revoke_session}` under the same singleton-before-row lock
   order. Preserve the current serialized resolve_user design; missing savepoint alone is not a bug.
   Any lock/model/schema redesign requires revised planning/Astra review; no speculative migration.

9. **F5: fill route failure and early-limiter coverage.** Extend
   `tests_collective/test_login.py` and `test_rate_limit.py` against existing
   `auth/login.py::{start_google,google_callback,auth_me,logout}` and `security/rate_limit.py::Limiter`.
   Cover provider denial, absent/empty/oversized code, absent/wrong/expired/replaced binding, wrong
   PKCE, foreign-browser code injection, replay/concurrent callbacks and failed /user verification.
   Bind valid authorization codes to their corresponding PKCE verifier in the fake provider; do not
   let the fake accept any code/verifier pair. Two independent cookie jars must reject one another's
   code even when each has its own pending flow; legitimate matching flow succeeds once.
   Confirm failure clears binding where specified and creates no forbidden session/identity;
   distinguish expected consumption from session creation. Confirm generic error, safe audit reason
   and no secret echo/logs. Cookie-less login bursts must hit the persistent cap; per-IP login and
   callback limits must produce actual 429/Retry-After before DB admission/consumption or upstream
   calls. Assert protected bucket behavior, spoofed XFF refusal and trusted-proxy behavior, not merely
   helper invocation. Keep production cookie tests and configured-origin Host/Forwarded tests.
   Add explicit malformed public/Supabase origins, partial config pairs and old-provider-only prod
   refusal to `test_config.py` where absent. Session cookies/Google tokens are not bearer credentials;
   test token-kind rejection at available boundaries. No P2B bearer endpoint is to be added for tests.

10. **F5: make environment-isolation tests discover an actual hostile file.** In
    `tests_collective/test_config.py::test_settings_factory_ignores_hostile_environment_and_env_file`,
    replace the unused hostile.env setup with a hostile `.env.collective` in an owned temporary cwd.
    Prove ordinary `CollectiveSettings()`/`get_settings()` construction under the real autouse
    isolation ignores it and ambient COLLECTIVE_* settings, and explicit temporary `_env_file`
    remains supported. A default-enabled negative control in a controlled subprocess/settings
    context must actually read/reject the hostile file, proving discovery is meaningful. Prefer a
    fresh child pytest run loading the real isolation fixtures if needed to test pre-fixture startup;
    use only synthetic env values and scrub all ambient COLLECTIVE_* names except the owned test DB
    URL. Do not read the repository's ignored file or copy arbitrary repo instructions/configuration.
    Add a PG-marked integration case in `test_config.py` that invokes collective_settings.make then
    actually obtains/uses pg_engine on the preserved owned URL (request.getfixturevalue or a dependent
    fixture enforces order); a string environment assertion alone is insufficient. Test caches clear
    across tests/overrides. Change
    `tests_collective/conftest.py::{_isolate_collective_configuration,collective_settings,
    _deny_unexpected_auth_network}` only if these regressions expose a fixture defect; retain
    explicit env-file tests, root DB guard, fake transport injection and unexpected-network refusal.

11. **F5: migration preservation from 0001 and real startup refusal.** In
    `tests_collective/test_migrations.py`, run the same isolated scenario on SQLite and Postgres:
    start empty, upgrade explicitly to 0001, insert an Audit row THERE, upgrade to current head,
    downgrade to 0001, re-upgrade; row content survives throughout. Assert auth tables/seed/indexes/
    constraints/FK cascades on re-upgrade, no model drift, deterministic names and dynamic head use.
    PG tests must start from their own clean schema/database; never downgrade a shared populated
    pg_engine fixture used by another test. Add disposable per-scenario fixture isolation in
    conftest.py only if needed, with ownership checks and cleanup. In `test_app_edge.py`, instantiate
    the real app on a database actually at 0001 and enter `_lifespan`; it must refuse startup with
    SchemaNotAtHead and release owned resources. Preserve empty-DB refusal, production callers,
    synchronous migration and existing drift tests. No edits to 0001 or 0002 are presumed necessary;
    an unexpected migration defect requiring schema changes returns for a reviewed plan amendment.

12. **Final offline acceptance and independent finished-work review.** After all repairs and new
    tests, run the following against the FINAL candidate (not the pre-last-test snapshot):

    ```sh
    uv run --frozen ruff check src/agents_collective tests_collective
    uv run --frozen ruff format --check src/agents_collective tests_collective
    uv run --frozen mypy src/agents_collective tests_collective
    COLLECTIVE_TEST_DATABASE_URL=<owned-loopback-postgres17-url> uv run --frozen pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q
    ```

    Use an owned disposable Postgres 17 container, unique name/ownership label, loopback-only unused
    port, no persistent developer volume; escalate for local Docker/loopback if required. Record
    exact safe commands/counts and >=90% coverage, **zero skips with PG URL**. Check no conditional
    skip weakened a new test. Run fresh command-scoped COLLECTIVE_DATABASE_URL `db-upgrade` then
    `db-check` on separate empty SQLite and Postgres databases. Run exact current production U2
    body from `.github/workflows/ci.yml` and the unchanged protected source/tests/examples/lockfile
    invariant; do not re-review/change P1 guard history or expand its exceptions. AgentBoard full
    tests are required only if shared dependencies/runtime were actually changed; none are planned.
    Record source/test fingerprints, original red assertions and final green results. Revalidate
    affected checks if later test/source changes invalidate evidence. Separate Sol finished-work
    reviewer uses `/review` and `/qa-only`, checks F1-F5 dispositions plus current source/tests,
    and records results in its own log, with no auto-fixes. New findings return through a Sol
    fix-plan/Astra approval loop. A passing suite alone cannot close review findings.

13. **Synchronize current evidence/status, preserving historical provenance.** Planned future
    documentation edits, after implementation evidence is available: update
    `docs/collective/PROGRESS.md` header/current P2A summary and
    `docs/collective/WORKING_MEMORY.md` header/Current step with the actual reviewed result, test
    counts/skips/coverage/static/migration results, F1-F5 resolution or remaining blockers and live
    callback status. Link reviewer/coder/repair-plan/Astra approval logs. Remove stale claims that
    the 270-test rerun or initial finished-work review is still pending: they completed with REQUIRED
    CHANGES. Preserve the original 269/270-pass evidence as dated history; do not substitute those
    numbers for post-fix acceptance. Keep P1 CLOSED, P2 IN PROGRESS and P2B gated. State graph stale
    with no graph refresh. For matching active handoff summaries, update only the status paragraphs
    in `docs/collective/PLAN_P2_supabase.md` and `docs/PLAN_agents_collective.md` Revision 12; do not
    revisit historical P1/U2 sections. Update `docs/collective/README.md` P2A setup/key-rotation/TTL
    guidance only where behavior now needs clarification. Use gstack `/document-release` for this
    evidence synchronization. Current planning turn writes none of those progress/setup documents.

14. **After clean review: ignored local setup, owned server smoke, human Google handoff.** Carry
    forward Revision 2 step 10's approved sequence. Parent supplies publishable key privately;
    confirm `git check-ignore .env.collective` before writing the ignored local file. Retain the
    correct project origin, fixed public loopback origin/port 8000, strong pepper and valid Fernet
    ring, and a deliberate local application DB. Never print file contents, keys, cookie/code/PKCE
    values or copy a live file into tests/logs. No service-role/secret key or Google credential.
    Migrate/check the intended local DB explicitly, check port ownership/free status, start only
    an owned app process. Using gstack `/browse`, verify /healthz, /readyz, root/login, fixed Google
    redirect/cookie flags and failure handling without recording secret URL/cookie material.
    Human completes real Google credentials/consent; agent never enters them. Then verify callback,
    /auth/me, app logout and replay/old-session denial with safe status-only evidence. If human action
    or live readiness is pending, record LIVE CALLBACK NOT VERIFIED and exact next handoff, not pass
    or full P2 completion. Do not change Supabase OAuth Server/DCR settings. Stop only owned app
    processes and owned disposable containers after evidence capture; retain an intentionally
    configured local env/database without deleting user data. Update progress/memory with observed
    live results through task 13, or leave an explicit pending gate.

## Failure handling and acceptance matrix

| Risk / finding | Regression before repair | Final requirement |
|---|---|---|
| F1 header representation changes / exceptions | Actual HTTPcore bytes-pair redirect/error logs plus structured/formatted extras/tracebacks; status_code positive control | No sensitive values at DEBUG/INFO or exception sinks; safe status retained |
| F2 key rotation breaks callback or revives flow | Old-key flow consumed under retained ring; first-key write; expiry/replay/failed-decrypt controls | Valid flow works once; expired/wrong/replaced/consumed cannot authenticate |
| F3 security cap | 300/301/900 constructor/env regressions and persistence/cookie assertions | TTL <=300 everywhere |
| F4 rejecting valid REST or accepting malformed data | Realistic official-contract success fixtures plus one-invalid-field matrix | Real 2xx/optional fields accepted; malformed required fields fail closed; /user authoritative |
| F5 tests overstate coverage | Deterministic expiry, dialect races, env discovery, restart and 0001 migration cases | Durable invariants proven, not test-name inference; no PG skips |
| Local/live readiness unavailable | Offline review and local status smoke kept distinct | Pending human callback explicitly recorded; no secret capture |

## NOT in scope

P2B/OAuth server/DCR/CIMD/resource/scopes/API keys/arbitrary outbound guard work, P4 console,
new providers/linking policies, database migration to Supabase, new dependencies, performance
benchmarks, unrelated P1/CI historical cleanup, broad repo review, graph rebuild, Figma edits,
branch/commit/push/PR/merge/deploy. No actual repair, test authoring or live setup in this planning turn.

## Planning decisions and handoff

All F1-F5 remedies and regression coverage derive from the user's current explicit instruction and
the original approved P2A contract; this is authorization to PLAN them. No additional product choices
are introduced. Approval readiness for implementation: **PASS, fresh Astra r2 approval receipt above**.
Auxiliary task JSONL/test-plan artifacts and global skill registry/learning/telemetry writes are not
persisted; tasks and test plan are contained here as requested. No new tests/commands were executed
in this planning turn. Parent owns sequential reviewer dispatch; no other chat was messaged.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Sol planning with plan-eng-review framework | User's P2A F1-F5 planning request | Architecture, code quality, tests, performance and acceptance handoff | 1 planning pass | DRAFT, NOT APPROVAL | All five finding groups mapped to numbered work |
| Separate Astra plan review | Required before repairs | Independent correctness/completeness/risk check | 1 fresh r2 | APPROVE | Actual receipt: `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md` |
| Sol finished-work review | Required after repairs | Final source/tests, original native repros and F1-F5 regressions | 1 post-fix | APPROVE | Zero required findings; `agent-logs/reviewer-collective-p2a-fixes.md` |

OUTSIDE COVERAGE: none newly performed; requested model identity not independently exposed.
VERDICT: Fresh Astra plan approval, final offline acceptance and independent finished-work APPROVE recorded. Task 14 local setup/pre-auth smoke passed; REAL GOOGLE CALLBACK CONFIRMED with user-report plus read-only server-side provenance. Live authenticated /auth/me/logout/old-session denial remain unverified. P2B gated; graph stale. See `agent-logs/verifier-collective-p2a-local.md`.
NO UNRESOLVED DECISIONS
