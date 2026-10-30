# P2B2d independent R2 engineering plan review

VERDICT: APPROVE

Reviewed 2026-10-30: `docs/collective/PLAN_P2B2d_oauth.md`, SHA-256 `f865c55dd7d5b4bde4c19522890913f867ef69b0f2e85a06824cbfa05c398a79`. Approval applies to this exact plan and retained D scope only. Compared against all five required corrections in `agent-logs/plan-reviewer-collective-p2b2d.md`. No unresolved required corrections remain from R1.

Role: independent reviewer, with parent-explicit requested model `gpt-6-astra`. Independent runtime model attestation is unavailable; actual model identity is not independently verified here. This is a disclosure, not an additional approval gate. No child agents invoked or concurrent reviewer work dispatched.

Read AGENTS.md. Applied installed gstack `/plan-eng-review` framework: scope, architecture, code quality, tests, performance. User's narrow assignment overrides auxiliary startup/global helpers, telemetry, outside-agent invocation, plan edits and additional artifacts. Those were not run; no install-freshness claim. No network, dependency changes, private configuration, application runtime, database or acceptance execution. No whole-AS expansion.

## Scope and evidence

Retained the unmounted consent/code slice, existing SDK/source contract, and future caller-owned redemption transaction. No production authorization/token/discovery/MCP mount is approved by this receipt. The existing alternatives remain settled: real browser boundary and internal atomic helpers rather than identity-only approval or a whole-AS implementation.

Graphify: ran `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -B -m graphify query oauth --budget 1800` from external `/private/tmp/collective-continue-query-p1bhzgud` before scoped source grep. It returned 33 older documentation/log nodes rather than current Collective auth implementations. External interpreter marker, manifest and report were absent; build recency could not be established. Used the interpreter path recorded in R1. Query was not sufficient evidence for current behavior; fell back to named current source reads and scoped migration-caller search. No graph writes. Graph stale, including this new report.

Current source checks: `auth/login.py::start_google,google_callback` still use one pending cookie, consume before upstream exchange and clear pending on failure; `auth/sessions.py::cleanup_auth_state` deletes expired/revoked sessions. Scoped `tests_collective/test_migrations.py` inspection confirms the named historical LoginPending seeds/snapshots, 0005 upgrade-to-head and zero-drift/head checks, and OAuthPendingAuthorization insertion/count callers. Plan claims are future requirements, not evidence of implemented behavior. No historical acceptance receipts were relabeled as fresh validation.

## Architecture review — R1, R2 and R3 resolved

1. **R1 durable consent: resolved (high confidence).** Steps 1/4/6/8 make consent the durable grant upon activation, use nullable originating-session FK `ON DELETE SET NULL`, preserve immutable UUID provenance, and retain session liveness only for pending approval and initial unredeemed exchange. Session cleanup cannot cascade away activated consent or be blocked by its FK. Both-dialect tests expressly cover logout/expiry/deletion, SET NULL and provenance survival, and initial exchange refusal after session invalidation. Future refresh/access callers must not reapply browser-session lifetime.

2. **R2 lifecycle and cap recovery: resolved (high confidence).** Steps 1/5/6 define issued/active/abandoned/revoked states, activation and terminal timestamps, and token ownership release. Abandonment requires issuance expiry, no activation and no live unconsumed code. Abandoned and never-activated revoked rows require a 300-second terminal grace; formerly-active revoked rows additionally require future owner release and grace after the later terminal/release time. Active rows never qualify, even after code/session deletion. Future token FKs must restrict grant deletion until detachment/release. Target-first cleanup processes at most 50 codes and 50 distinct consent rows per call, with at most 20 target rows first; transition plus deletion of one consent counts once. Retained counts include active and terminal rows; grace/live saturation fails closed and subsequent requests recover eligible batches. The plan explicitly tests foreign backlog, more than one batch, terminal cutoff, active retention and token-owner FK safety. No inference of terminality from code absence remains.

   Redemption conditionally consumes the code and changes issued consent to active in the caller-owned transaction, with future access/refresh insertion in that same transaction. Test-only receipt insertion failure must roll back both changes and permit retry. No production activation-only/token stub is introduced. Shared admission ordering and post-lock time checks resolve activation-versus-cleanup races at the contract level.

3. **R3 overlapping login: resolved (high confidence).** Step 3 and the failure table now match the source: callback A can consume cookie B, fail PKCE and clear B; a fresh start may be required. B-first may succeed, but later A fails. Provider denial clears current pending state. Neither order approves consent. Recovery is bounded by original pending and signed nonce expiry; step 4 still forbids rebinding a session-pinned intent. Required tests use actual code/verifier association, both orders, denial positions and fresh-login recovery, rather than a mock that accepts mismatched PKCE.

Flow assessed: raw guard -> immutable pending -> signed browser lifetime plus explicit continuation -> existing login -> live cookie/session and owner checks -> Origin/CSRF decision -> atomic consent/code -> caller-owned consume/activation/receipt transaction. No new architecture blocker within the five corrections.

## Code quality review — R4 and R5 resolved

4. **R4 historical migration callers: resolved (high confidence).** Step 8 names all three historical preservation tests and their local seed/snapshot/drift/constraint callers. It explicitly replaces both historical ORM INSERTs and SELECTs with historical Core projections/reflection, keeps migrations pinned to their named revision, and confines head/zero-drift success to 0006. The 0005 current-model constraint comparison, upgrade-to-head call, pending insert/count and post-downgrade checks are covered. Nested Alembic normalization retains meaningful column/type/nullability/FK/index deltas; reflected named checks cover Alembic omissions. Separate 0005->0006->0005->0006 preservation proof and dynamic metadata fixtures remain required. No wholesale revision replacement or weakened historical assertion is authorized.

5. **R5 browser input boundary: resolved (high confidence at plan level).** Step 2 names shared `read_browser_security_inputs` for consent and consent-aware login before dictionary access: 8192 Cookie value bytes, four fields, 32 pairs, 256 bytes per security value; canonical ASCII nonce, duplicate security-name/alias rejection across fields, and duplicate Origin rejection regardless of order or identical values. Origin has its own 256-byte bound. Controls, malformed pairs/quoting, empty values and invalid encodings fail closed. The nonce is canonical 43-character base64url for 32 bytes. Its signed issued-at stamp has a 64-byte bound and domain-separated HMAC over nonce and time; every continuation/callback checks server time `issued_at <= now < issued_at + 300`. Max-Age is not the authority. No sliding renewal, partial-pair repair or rebinding of bound flows is allowed; invalid/expired pairs refuse locally and require fresh clean bootstrap. Valid multi-tab flows share the stable pair; conflicting initial cookies fail closed. Tests cover tampering, future/expired stamps, raw duplicates, exact bounds, cross-tab conflicts and no revival. Existing Origin plus session-derived CSRF remains mandatory for approve and deny.

Shared verifier extraction and raw input reader have named proposed callers and preserve ordinary login contracts. No unrelated extraction or SDK/provider redesign is needed. No unresolved code-quality correction in retained scope.

## Test review

Required coverage map (planned, not executed):

| Changed contract | Required regression proof in approved plan |
|---|---|
| Durable grant vs session | Active grant survives code/session cleanup; initial exchange still refuses invalid session |
| Terminal cleanup and quota | Exact cutoff, >50 eligible rows, target backlog recovery, live/grace refusal, release/FK protection |
| Atomic redemption | Concurrent consumers; code/activation/receipt rollback and retry on both dialects |
| Overlapping login | Both callback orders, provider denial positions, PKCE-associated transport, fresh recovery |
| Historical schema | Old-column INSERT/SELECT, precise drift inventories, downgrade preservation and 0006 reupgrade |
| Raw browser boundary | Actual ASGI duplicate Cookie/Origin fields, limits, signed lifetime, tamper/cross-tab/no-rebinding |

Existing pytest suite and named composed ASGI/native-form tests are appropriate. Both SQLite and PostgreSQL transaction proofs remain implementation acceptance requirements. No test gaps requiring another plan revision were found among R1–R5. This review does not certify native browser/Google compatibility or passing implementation tests.

## Performance review

Cleanup work and retained state have explicit bounds: 50 code rows plus 50 consent rows per call, 1000 global and 20 owner/client retained rows per table. Target-first selection prevents foreign-backlog starvation; indexes cover the declared lifecycle/expiry/terminal owner-client predicates. Active saturation intentionally rejects new approvals; it is not recoverable by eviction. Multiple requests may be needed for global recovery. Physical retention is opportunistic, not a time guarantee; scheduled retention/admission remains a mount gate. No throughput or benchmark claim. No unresolved performance correction in retained scope.

Disposition: APPROVE this exact hash for the existing implementation process. Finished-work review, security/QA evidence and final source-snapshot acceptance are still required by the plan. Only `agent-logs/plan-reviewer-collective-p2b2d-r2.md` was written; plan, source, tests, configuration and unrelated files were preserved.
