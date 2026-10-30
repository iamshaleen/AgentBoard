# P2B first-batch plan re-review R2

**APPROVE — Revision 2, first-batch steps 1–8 only.**

2026-10-30, Asia/Singapore. All five R1 findings are resolved at the plan level.
No unresolved required changes. Implementation may proceed from this approved
revision through the already authorized sequential implementation/review workflow.
This is plan approval, not passing implementation acceptance or runtime handoff.

Requested original dispatch model: `gpt-6-astra`; actual runtime independently
**UNVERIFIED**. No new model identity inferred, CLI model selector, paid model call
or subagent launched. Reviewed by the separate reviewer role.

## Fixed target and evidence

- `docs/collective/PLAN_P2B_auth.md`, Revision 2, SHA-256
  `6c12891fbe938ade56f2edfd79cd1e00485998447ab58ec14b1080f153970e7c`.
- Updated `agent-logs/planner-collective-p2b.md`, SHA-256
  `cc13199943ddc980ef785938ddae167a15f3f66e5a65ba721df622d82467fd4b`.
- Historical R1 report preserved, SHA-256
  `fd0fbc966863692f921a4c65b781b1f6a6c9801323c93aebd7513e4a883b4d7c`.

Applied the already-read installed gstack `/plan-eng-review` workflow for a bounded
re-review of R1 findings 1–5. Reused prior source/graph orientation; checked known
source paths directly, with no new graph query or broad search. Current named checks
included `security/csrf.py::require_csrf`, `auth/sessions.py::require_console_user`,
`auth/login.py` cookie helpers/native form policy, `app.py::apply_security_headers`,
`db.py::build_engine_from_url`, the existing real-startup cleanup test in
`tests_collective/test_app_edge.py`, and canonical U2 in the main plan.
No new OAuth/platform research was needed or performed. User's one-report write
restriction continues to override gstack auxiliary state/artifact writes; no formal
gstack saved-state completion is claimed.

## R1 findings and disposition

| R1 | R2 remedy checked | Disposition |
|---|---|---|
| 1. Console owner management and CSRF | Steps 2–4/6 name the shared lifecycle service, minimal `/console/keys` forms, cookie-only metadata/create/revoke routes, login link, public same-policy cookie-name helper and exact test callers. Owner identity comes from the verified cookie; bearer identity never substitutes. Mutations require exact configured Origin plus session-bound CSRF before key mutation/cleanup/audit. Wrong/foreign/missing owner credentials and CSRF have negative tests, alongside successful forms and ownership isolation. | Resolved |
| 2. Expiry and retained lifecycle | Steps 1–2/6 specify nonnull expiry, 30-day default/90-day maximum, strict input/service validation, exact expiry boundary, owner indexes, active cap, 100 retained rows, 30-day terminal retention and at most 50 cleanup deletions. Cleanup is owner-scoped and transactional; live/foreign state and audit survive. Purged/unknown/repeated revocation stays idempotent. Both-dialect boundary/cap/cleanup race tests are named. | Resolved |
| 3. Secret-log gaps | Steps 2/4–6 name shared credential-query aliases, whole-query suppression on credential routes, full_key/key_hash/pepper field handling, safe DB exceptions across work/commit/rollback, console session lookup and CLI resource failures. `hide_parameters=True` is explicitly secondary to class-only handling; formatter avoids rendering SQL exception chains. Repr and one-time output rules plus synthetic logs/response/CLI failure injection cover the demonstrated R1 leaks. | Resolved |
| 4. Admission, transactions and limiters | Steps 2/5/6 specify configured issuer, Google provider, canonical UUID, linked enabled owner and current allowlist, including empty-list semantics. Shared service validates issuance inputs. Mutation locks are admission -> owner -> key, key/audit commits are atomic, retry is confined to the exact prefix constraint, and last-used has explicit AND/OR predicates. Separate preauth/read/console limiter methods and call sites use verified key UUIDs; churn and early-denial tests are named. | Resolved |
| 5. Executed callers, resource cleanup and status paths | Steps 6–8 name `_boundary_probe.py::_check_healthz`, `_probe_env`, successful synthetic bearer execution before the module snapshot, deny-all transport, app lifespan and the negative-control probe. New 0002-behind-0003 startup/readiness/cleanup tests preserve historical migration checks. The 0002/0003 preservation cycle includes the admission singleton. Focused commands, `docs/collective/WORKING_MEMORY.md`, other status sections and all three agent-log paths are explicit. | Resolved |

## Source compatibility and safety conclusions

Architecture/code quality: the same service owns CLI and console issuance/revocation
and bearer verification. Cookie management and bearer-only `/v1/me` remain distinct;
keys grant only fixed `identity:read`. No agent/domain authority is fabricated.
Supabase remains Google identity only; ordinary Supabase/Google tokens and cookies
are not MCP or REST bearer credentials. No new dependency is needed for form parsing.

HTML/security: the existing CSRF helper rejects missing, null or foreign Origin and
verifies the session binding. Planned HTML uses `Referrer-Policy: same-origin`, as
the working login/logout page already does, plus no-store, escaped content and CSP
form-action self. Existing global headers use setdefault, so they do not overwrite
the page policy. Successful native forms and negative CSRF/session/owner cases are
part of implementation acceptance. Logout remains 204; redirect stays DEFERRED.
Cookie session lookup retains its existing housekeeping behavior; the new GET/no-op
contracts concern key lifecycle state, not a claim that P2A performs no housekeeping.

Transactions/concurrency: the specified mutation lock order is compatible with the
existing admission singleton and SQLite BEGIN IMMEDIATE. Verification does not
acquire admission/owner locks after updating a key, avoiding an inverted lock order.
Conditional last-used writes cannot clear revocation, revive expired credentials
or move time backward. A request verified before revocation may finish; a fresh
lookup after committed revocation must fail. Same-transaction cleanup rolls back
with failed admission/issuance; reclaiming up to 50 eligible rows before counting
can release retained capacity after the retention period. The retained cap may
intentionally reject churn before then. These are coherent, testable contracts.

Secrecy: raising a fresh sanitized error outside the original except block, without
original cause/context, is an implementable boundary. Parameter hiding alone is
not credited as protection against driver text. The plan explicitly tests the full
formatted exception/output path and permits plaintext only in committed one-time
issuance output. Existing generic error handling and security headers can support
the new sanitized CollectiveError response without exposing raw SQL.

Performance: prefix and owner indexes match lookup/count/list/cleanup needs; retained
rows, cleanup batches and in-memory bucket regions are bounded. SQLite still
serializes read transactions, and no throughput improvement is claimed. No new
scheduler, distributed limiter, benchmark or configurable scope engine is required.

## Acceptance and handoff gate retained

The focused command includes all new tests and affected callers. The approved plan
retains frozen lint/format/type checks, full Collective SQLite acceptance and a full
owned PostgreSQL 17 run with **zero skips and coverage >=90%**, unchanged AgentBoard
test count, import-boundary verification and exact main-plan §0 U2. U2 bases remain
9f1069e / AGENTS d18b628 / graph-plan 66aa0fe, including the untracked guard. No
coverage threshold was raised and no live/private database is a test target.

Only after implementation tests and independent finished-work review pass may the
planned owned local handoff occur: verify actual process/session ownership, stop
only that server, create the exclusive 0600 SQLite backup in a 0700 directory using
the backup API, handle expected-behind db-check explicitly, upgrade/check 0003,
restart in an owned session and run cookie-free/no-follow smoke. Unknown ownership
or failure stops handoff with backup preserved. No real key creation or human
session replay is part of smoke. Status updates must retain P2 in progress and
native OAuth/MCP incomplete.

No product tests, migration, runtime action or new logging probe was run in this
re-review. Historical P2A 376 passed / zero skips / 94.71% remains attributed
historical evidence, not fresh R2 validation. Future SDK-backed AS/MCP steps 9–13
are **not approved here**; no native chat-client compatibility claim is made.
Installed/locked official mcp 2.3.0 remains the confirmed baseline, with no change.

## GSTACK REVIEW REPORT

- Disposition: **APPROVE**, Revision 2 steps 1–8 only.
- R1 findings 1–5: resolved at plan level. Unresolved required changes: **0**.
- Architecture, code quality, tests and performance: checked within the five findings.
- No optional feature, broader research or additional acceptance gate added.
- Original requested model: `gpt-6-astra`; actual runtime independently unverified.
- Only this new report written; R1 and both planning inputs preserved.
- No CLAUDE.md/private env/DB-content reads; no source/config/plan/runtime/index/
  branch/commit/push/PR/root graph changes. Existing Figma and graph work preserved.
- Graph stale after documentation changes; refresh remains graphify-runner-only.
- Next authorized stage: implement approved first batch, then verify and obtain
  independent finished-work review before local runtime handoff.
