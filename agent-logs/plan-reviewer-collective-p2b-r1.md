# P2B FIRST BATCH independent engineering review R1

**REQUIRED CHANGES. Not approved for implementation.**

2026-10-30, Asia/Singapore. Target: `docs/collective/PLAN_P2B_auth.md`, revision 1,
steps 1–8; `agent-logs/planner-collective-p2b.md` is supporting evidence.
Requested dispatch model: **gpt-6-astra**. Parent dispatch is user-reported as done;
actual runtime model is independently **UNVERIFIED**. This is the separate reviewer
role, not another planner. No CLI model, paid model call or child agent was launched.

Reviewed HEAD: `127d2f7`. Input SHA-256:

- Plan: `7256098701bf0d74c09e2bf876321a310973988dcb182e6de1997e7bed7ddd74`.
- Planner log: `9d4f6444e46503c4502e648de3bf2e075310a39862f86bb3b2839131d03ac0f4`.

## Workflow, authority and orientation

Read repository `AGENTS.md`; never read `CLAUDE.md`. Applied the installed gstack
`/plan-eng-review` architecture, code-quality, test and performance workflow, plus
graphify orientation and Supabase documentation skill. User restrictions override
skill setup/state writers, interactive scope expansion, additional outside-model
review, plan editing and auxiliary artifacts. In particular, skill-start writes
session/analytics state and can synchronize artifacts; it was not executed under
the one-report write restriction. No healthy startup, runtime model verification,
formal gstack state-log completion or fresh install-health check is claimed.
Planner's degraded-install receipt remains historical; `/gstack-upgrade` is the
reported maintenance action, not a prerequisite to these bounded findings.

Graph report header identifies 2026-10-30, source `127d2f79`, 13,518 nodes and
36,087 edges; usage/cost is marked unknown. Copied graph.json to
`/private/tmp/p2b-r1-review-rnu6ruy1/graphify-out/graph.json`. Selected actual graph
vocabulary `auth session admission csrf token config collective`, then ran:
`<recorded graphify interpreter> -m graphify query "auth session admission csrf token config collective" --budget 1600`
in that scratch directory. It located Collective sessions, CSRF, app, config and
tests, with AgentBoard noise and explicit truncation. Verified relevant hits in
source; no root graph/cache/stamp write or refresh. **Graph stale** after the
planning documents and this report. No graph relationship was treated as proof.

Scope decision: preserve the small hosted credential slice, repairing the requested
console management and security contracts below. Do not pull OAuth or P3 into it.
Five numbered required changes follow; all remain pending planner revision and
separate re-review. No question or new product decision is needed to report them.

## Required changes

1. **[High; high confidence] Restore console owner key management and its CSRF tests.**
   Plan steps 3–4 provide operator CLI commands and only `GET /v1/me`; they do not
   implement the console owner key-management requirement in this review dispatch.
   Neither a bearer identity response nor an operator CLI gives a signed-in owner
   a way to manage their keys. Existing `auth/login.py::login_page` only renders
   logout; `auth/sessions.py::require_console_user` and
   `security/csrf.py::require_csrf` already supply the browser primitives.

   Revise steps 2–6 to name a minimal console router, for example new
   `src/agents_collective/api/console_keys.py`, mounted by `app.py::create_app`, with
   owner metadata listing, issuance and revocation under `/console/api/api-keys`.
   Name the minimal page/form caller and link in `auth/login.py::login_page`;
   this does not authorize a full console redesign. Keep `/v1/me` bearer-only and
   management cookie-only. Derive owner ID from the verified console session, never
   request JSON/path ownership or the bearer principal. Use the shared key service,
   not duplicated persistence. Recheck enabled/admitted ownership in the service.
   Metadata list must never contain plaintext/hash; creation alone returns the new
   secret after commit, under no-store. Define foreign/missing key behavior without
   revealing another owner's metadata; revoke must be owner-scoped and idempotent.

   Name `tests_collective/test_console_keys.py` and page/caller regressions in
   `test_login.py`. Prove successful create/list/revoke with valid session, exact
   configured Origin and bound CSRF; missing/wrong/cross-session CSRF, absent/null/
   foreign Origin, stale/expired/revoked/disabled session, forged owner ID, foreign
   key ID, bearer-only management, and mismatched cookie/bearer owners. Denials
   must leave keys/audits unchanged. Escape names in HTML. Preserve the working
   same-origin form policy and logout 204; redirect remains explicitly DEFERRED.

2. **[High; high confidence] Specify expiry and a bounded retained-key lifecycle.**
   Plan step 1 has no `expires_at`; step 2 verifies revocation but cannot test or
   enforce expiry. Step 6 omits the requested expired-key case. A cap on *active*
   keys also leaves unlimited retained rows through repeated create/revoke cycles.
   Existing `auth/sessions.py::cleanup_auth_state` removes only pending logins and
   console sessions; it does not provide API-key cleanup automatically.

   In `models/api_keys.py`, migration `0003_api_keys.py`, `auth/api_keys.py` and
   settings/CLI/console input definitions, specify the expiry policy and its exact
   validation bounds; add the timestamp needed to enforce it. State whether null
   means intentionally nonexpiring, rather than inventing an OAuth TTL for keys.
   Reject at `now >= expires_at`, and exclude expired keys from the active cap.
   Define bounded retention/admission for revoked/expired rows, cleanup ownership,
   batch size and when it runs. This can be opportunistic in the existing service;
   no new scheduler is requested. Preserve audit history and define idempotent
   revocation after a key row has been purged. Include the owner/filter index used
   by count/list/cleanup; the prefix index alone does not serve those operations.

   Test expiry before/equal/after the boundary, invalid expiry input, cap recovery,
   repeated issuance/revocation, bounded cleanup preserving live/foreign rows and
   audit records, and cleanup/issuance interleavings on both real dialects.
   If nonexpiring-only keys are intended instead, record that as an explicit scope
   conflict with the requested expiry acceptance, not a silently satisfied test.

3. **[High; high confidence] Make demonstrated secret-log gaps concrete work.**
   Step 5 permits redactor changes only for demonstrated uncovered fields. That
   condition is now met. `logging.py:38–40` omits query names `api_key`, `key` and
   `token`; `_SECRET_KEY` at lines 55–57 omits `key_hash` and `full_key`.
   A synthetic, no-DB probe returned all three checks false:
   `query_redacted`, `structured_key_hash_redacted`, `sql_parameter_hash_redacted`.
   Inputs were an invalid synthetic query credential, a synthetic 64-character
   hash extra field, and a synthetic SQL parameter string. Real secrets were not
   read. The latter matters because `app.py::_make_unhandled_exception_handler`
   logs exception tracebacks and SQLAlchemy errors may embed bound parameters;
   an unknown bare hash cannot safely be recognized by a token-pattern regex.

   Name `logging.py::{_SENSITIVE_QUERY,_SECRET_KEY,redact,JsonFormatter}` and the
   new service's DB-error boundary in the plan. Cover the credential query aliases
   actually rejected, including malformed values, and the actual secret/hash field
   names. Prevent new credential DB failures from reaching raw traceback logging
   with parameters or chained secret-bearing exceptions: use safe class/code-only
   diagnostics or a precisely scoped equivalent, without logging DB URLs. Do not
   attempt to redact every arbitrary hexadecimal value globally. Suppress issuance
   result repr including hash as well as plaintext; never log GeneratedToken.

   Add `test_logging.py` cases and endpoint/CLI failure injection that captures
   formatted logs, exception chains, responses and stdout/stderr. Prove no raw
   candidate, stored hash, pepper or synthetic URL password appears after query
   rejection, collision exhaustion, flush/commit failure or unavailable DB. Keep
   deliberate successful one-time credential output as the narrow exception.

4. **[Medium; high confidence] Finish service admission, transaction and limiter contracts.**
   Steps 2/5 have the right mechanisms but leave important predicates and callers
   implicit. `Identity` permits arbitrary issuer/provider/subject strings; P2A's
   verified issuer construction is in `auth/supabase.py:139–170`.
   `require_console_user` checks session and disabled user, but does not re-evaluate
   allowed principals. Copying that result alone is insufficient for new issuance.

   Name the common admitted-owner predicate in `auth/api_keys.py`: configured
   hosted project issuer, Google provider, canonical subject UUID linked to the
   local user, current allowlist semantics (including empty-list behavior), missing
   identity and disabled/deleted user. Apply it consistently to issuance and bearer
   verification; state list/revoke behavior when admission changes. No upstream
   network validation, ordinary Supabase bearer or email-based lookup is added.

   Specify one transaction owner per operation, issuance+audit in the same commit,
   revocation transition+audit atomically, lock order admission -> owner -> key,
   and savepoint rollback for **prefix uniqueness only**. Do not retry arbitrary
   IntegrityError or return a key after failed commit. Define repeat-revoke audit
   behavior and the conditional last-used predicate (`revoked_at IS NULL`, active
   expiry, elapsed interval), so updates cannot revive keys or move timestamps
   backward. Verify revocation committed before a fresh request always denies;
   a request already verified may finish, as the plan correctly states.

   Name both limiter methods/call sites, not only `check_api_auth`: the per-key
   read limiter must use verified key ID, not presented key/hash/prefix. Preserve
   pre-DB IP admission, protected/general separation and independent login store.
   In `test_api_keys.py`, `test_principal.py`, `test_account_api.py` and
   `test_rate_limit.py`, explicitly cover wrong project/provider/UUID, allowlist
   removal, no identity, wrong pepper, atomic audit rollback, narrow retry,
   revoke-vs-last-used, and early limiter denial without DB work. In
   `test_buckets.py`, prove unauthenticated churn cannot evict authenticated buckets.
   Clarify that the fixed `identity:read` capability is not configurable scope:
   attempted requested scopes never grant extra permission, and these credentials
   cannot authorize management or any later domain action. No scope engine needed.

5. **[Medium; high confidence] Name the actual endpoint probes, cleanup and status paths.**
   Step 6 names `test_boundary_subprocess.py`, but its executed caller is
   `tests_collective/_boundary_probe.py::_check_healthz` (lines 24–33), which only
   requests `/healthz` and disposes the engine. Add that file explicitly to the
   change plan, preserving isolated `-I`, synthetic settings and allowed imports.
   Exercise the new bearer route through ASGI and ensure lazy auth imports are
   included in the boundary snapshot; retain the intentional-leak negative control.
   Own app lifespan/client cleanup rather than leaving the Supabase client open.
   New endpoint fixtures should follow `test_login.py::_login_app` and its lifespan
   pattern, with deny-all/mock transport, not default private settings or real auth.

   Name `test_app_edge.py::test_real_startup_refuses_0001_and_closes_resources` as
   the existing pattern and add **0002-behind-0003** startup/readiness and cleanup
   assertions. Existing checks mostly use dynamic `head_revision()`; do not perform
   an unnecessary blanket replacement of `0002`. Keep the historical 0002 migration
   test, and add the planned 0002 -> 0003 -> 0002 -> 0003 preservation test on
   `conftest.py::isolated_auth_engine`, including the admission singleton. Do not
   downgrade the live DB. Keep both SQLite and owned PostgreSQL acceptance.

   Correct step 8's ambiguous `WORKING_MEMORY.md` to the existing
   `docs/collective/WORKING_MEMORY.md`. Fully qualify all three future agent-log
   paths and state the changed status sections in PROGRESS/memory/setup/architecture/
   main plan. Include the new console/expiry tests in the focused command; preserve
   the full-run gate, exact U2 and post-review handoff sequence already specified.

## Architecture and scope assessment

The credential-first choice is useful and proportionate once owners can manage
credentials. Shape A (recommended): CLI and cookie console adapt into one local key
service; bearer identity adapts out of it. Shape B: separate CLI/console persistence
and bearer verification modules independently implement admission/revocation. Reject
B because policy and transaction ownership diverge. Use existing token/hash, CSRF,
audit, SQLAlchemy, migration and bucket helpers; no new framework or dependency.

```text
P2A cookie + exact Origin + bound CSRF -> owner console --+
operator CLI ------------------------------------------+-> key service -> key + audit commit
                                                        -> plaintext once
Bearer ac_ -> bounded IP admission -> key/owner validation -> per-key limit -> /v1/me
ordinary provider token / cookie on /v1 -> deny
```

Each path has an explicit failure test in the findings: forged management owner,
issuance commit failure, revoked/expired bearer and DB-unavailable response. Existing
plan already handles lost one-time output, bounded prefix retries and no positive
auth cache. Keep those guarantees. No premature OAuth implementation is required.

Fresh connected official Supabase docs confirm standard-only OAuth scopes and the
default authenticated audience example:
[OAuth flows](https://supabase.com/docs/guides/auth/oauth-server/oauth-flows).
[Getting started](https://supabase.com/docs/guides/auth/oauth-server/getting-started)
documents audience customization via hooks. Inference: customization alone does
not prove the requested consented scope/resource contract. Keeping Supabase for
Google identity and deferring the SDK-backed local AS remains reasonable.
No hosted version, deployed exploit or OAuth setting was inspected or asserted.
The planner's more detailed upstream-handler and client-research claims are not
independently revalidated here and are not approval premises for P2B1. Its future
SDK/real-HTTPS-client gates are adequate as deferred gates, not implementation
approval or evidence of native consumer compatibility. Official mcp 2.3.0 is the
user-confirmed installed/locked baseline; no dependency or protocol change requested.

## Code quality, tests and performance assessment

One lifecycle owner is the correct boundary; thin HTTP/CLI adapters are appropriate.
The missing caller and redaction coverage above are concrete gaps, not a request
for broad refactoring. Existing query-error class is only a class: the new dependency
must actually reject every specified alias. Unauthorized does not itself set a Bearer
challenge; test the route's explicit header on every relevant 401 path. Duplicate
raw ASGI headers, combined values, overlength input, wrong schemes and cookie/key
owner isolation remain required as already planned.

Global AuthAdmission serialization is consistent with current P2A lock order, but
also contends with login. Keep transactions short, with no network I/O or log
formatting of secrets while locked. SQLite BEGIN IMMEDIATE serializes even reads;
last-used throttling reduces UPDATE traffic, not that transaction lock. No measured
throughput claim is made. Owner-indexed bounded count/list/cleanup addresses the
actual growth path; distributed rate limits and new performance infrastructure stay
deferred. Single-worker limit remains explicit.

No product tests, migrations, private env reads, DB-content reads, listener changes
or real credential operations were run. Only the synthetic logging probe was run;
its three false results are evidence of gaps, not passing acceptance. Historical
P2A 376 passed / zero skips / 94.71% is attributed to the caller, not rerun. Retain
>=90% full Collective coverage, owned PostgreSQL full run with zero skips, SQLite,
lint/format/types, unchanged AgentBoard tests and canonical U2 from main-plan §0.
No raised coverage gate or extra SDK research suite is necessary for this slice.

The local backup/migrate/restart sequence in step 8 is acceptable as a **later**
post-tests/post-finished-review action: revalidate actual ownership, stop only the
owned server, exclusive 0600 SQLite backup in 0700 directory using backup API,
explicit expected-behind db-check, additive upgrade/check, owned restart and
cookie-free smoke. Preserve keys/users/sessions/private config; unknown ownership
or migration failure stops handoff. None of that is authorized for this reviewer.

## Disposition and handoff

Required changes 1–5 are pending; revise the plan and return for separate Astra
review before coding. No implementation tasks are approved. Execute dependent
planner/reviewer/coder/verifier roles sequentially; this reviewer spawned none.
No optional work, new domain, hosted change, self-host flow, OAuth transport, graph
refresh, index, branch, commit, push or PR is requested or performed.

Only this report was written in the repository. Scratch graph query artifacts are
outside it. Root graph and existing dirty work remain untouched. Global memories
were searched for boundary context and not modified; current source/user instructions
control the findings. Auxiliary gstack logs/test-plan/task JSONL were not persisted
because only this report is authorized. This is a report-back review disposition,
not a claim that gstack's separate saved-state approval gate passed.

## GSTACK REVIEW REPORT

- Status: **REQUIRED CHANGES**, items 1–5; approval readiness FAIL.
- Architecture: credential-first direction accepted in principle; console/expiry gaps.
- Code quality: concrete admission/transaction contracts and demonstrated secret handling gaps.
- Tests: missing console/adversarial cases and exact endpoint/lifecycle callers identified.
- Performance: bounded row retention and owner index required; no speculative benchmark.
- Future OAuth/native clients: deferred, unapproved for implementation, compatibility unclaimed.
- Requested model: `gpt-6-astra`; actual runtime independently unverified.
- Product acceptance: not executed; historical evidence not relabeled current.
- Graph: stale; no root graph writes. Planned PRs: zero.
