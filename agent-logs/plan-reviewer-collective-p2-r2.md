# P2A separate plan review, round 2

Verdict: APPROVE. **P2A approved for coding.**

2026-10-29. Reviewed Revision 2 of `docs/collective/PLAN_P2_supabase.md` against all five required changes in `agent-logs/plan-reviewer-collective-p2-r1.md`. No new blocking issues found in this focused plan recheck. This approves implementation of P2A, not completed implementation, deployment, or phase-wide P2 completion.

## Provenance and method

Separate reviewer from the Sol planner; parent explicitly requested GPT-6 Astra (`gpt-6-astra`). Runtime model identity is not exposed for independent attestation; no claim of verified model selection is made. No agents were spawned or run in parallel.

Used gstack `/plan-eng-review` proportionately across architecture, code quality, tests and performance, and read the Supabase skill security checklist. Read only the two named review inputs and installed skill instructions. No source re-audit or external research was performed; source observations and parent official REST/changelog evidence are attributed to the prior review and revised plan. Their resolved research gates are not reopened.

The explicit write-only-this-log and known-files-only instructions override skill startup side effects, telemetry, auxiliary reports, discovery and delegation. No project CLAUDE access, product/config edits, environment repair, tests, hosted changes, branch/commit or graph writes occurred. Graphify queries were unnecessary for this known-document revision check; no codebase orientation was attempted. Graph stale for this new review document.

## Five prior findings: resolved

1. **Reconstructible CSRF and usable keys — resolved.** Steps 3/6 specify domain-separated HMAC-SHA256 from the verified opaque session credential and pepper, stored verification hash, constant-time comparison, exact Origin enforcement and no credential/hash disclosure. Hosted login requires strong-length pepper and a valid nonempty Fernet ring even in dev. Steps 6/9 cover repeat reads, restart, tabs, mismatch, rotation and logout. The token can now be reproduced without plaintext persistence.

2. **Callback and origin contract — resolved.** Steps 3/5/6 require parsed normalized origins, reject userinfo/query/fragment/non-root paths and malformed hosts/ports, restrict dev HTTP to loopback, and fix the callback to origin plus `/auth/callback`. No app-added state/flow query or wildcard allowlist; lowercase wire `s256` is explicit. PKCE and single-active browser binding remain mandatory. Step 9 covers forged Host/Forwarded, foreign-browser injection and stale-code replacement cases.

3. **Bounded persistent auth state — resolved.** Steps 4/6 introduce the seeded singleton admission lock, PostgreSQL row locking and SQLite BEGIN IMMEDIATE, consistent lock ordering, atomic count/replacement/insertion, a global pending cap and per-user active-session cap. Indexed cleanup deletes at most 100 pending and 100 session rows per pass, runs at issuance and at a limited auth/me/logout cadence, preserves live rows, and conservatively refuses admission with 429/Retry-After when unreclaimed rows fill the cap. Remote I/O occurs outside the transaction. Steps 6/9 include cookie-less bursts and SQLite/Postgres admission, consumption and cleanup races. The singleton is a deliberate small-batch serialization point, not an unexplained scalability promise.

4. **Existing callers, fixture isolation and log evidence — resolved.** Step 2 preserves the disposable Postgres URL in BOTH the autouse isolation and `collective_settings.make`, and explicitly tests factory-then-pg_engine. Step 3 names both old production app-edge callers and config tests. Step 9 captures actual HTTPX redirect/error logging, secret Location/header values and exception paths alongside uvicorn/application vectors. Step 5 accepts valid 2xx only with strict schema. Parent REST and changelog proof is incorporated with attribution and marked resolved.

5. **README/U2 boundary — resolved.** Step 11 targets `docs/collective/README.md`, not the protected root README. Step 10 retains the exact existing U2 body and separate unchanged AgentBoard invariant; no baseline or exception expansion is authorized.

## Review disposition and remaining acceptance

- **Architecture:** no new blocking issue. Fixed-origin hosted authentication, verified UUID identity, local sessions and separate bearer credentials remain coherent. The fifth migration table is the explicitly specified admission singleton. `GET /` returning 303 to `/login` is a functional auth entry point with an explicit test, not P4 console scope.
- **Code quality:** no new blocking issue. Named modules/callers, app-owned HTTP lifecycle, existing token/Fernet/bucket helpers and precise Collective documentation targets make the revised changes actionable.
- **Tests:** no new blocking gap in the plan. Regression cases cover the five remedies, both database dialects, migration preservation, session/identity races and sensitive-log output. Actual tests have not run in this review.
- **Performance:** no new blocking issue at the stated P2A scope. Cleanup batches, indexes, caps, early IP limiting, bounded network responses and transactions released before network calls address the identified resource risks. No benchmark claim is made.

No full P2B compatibility spike is required before starting P2A. P2B OAuth/MCP/resource/scopes/consent decisions remain explicitly separate. Historical P1 results are not fresh acceptance evidence. Runtime repair, fresh lint/types/SQLite/Postgres/coverage/U2 verification, finished-work review and human live callback confirmation remain implementation acceptance work; they do not block starting approved P2A coding.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| plan-eng-review | Revision 2 recheck | Verify five r1 remedies and new blocking risks | 1 focused recheck | APPROVE | 5 resolved; 0 new blockers |

VERDICT: P2A approved for coding.

OUTSIDE COVERAGE / CROSS-MODEL: Separate reviewer role requested as Astra; runtime model unverified. No additional outside reviewer invoked, per the explicit scope. Only this review log is persisted; shared gstack telemetry/review registry was not written.

NO UNRESOLVED DECISIONS
