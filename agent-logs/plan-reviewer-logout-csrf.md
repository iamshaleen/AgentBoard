# Logout CSRF plan review

Date: 2026-10-29. Verdict: REQUIRED CHANGES.
Target: `docs/collective/PLAN_logout_csrf_fix.md` and `agent-logs/planner-logout-csrf.md`.
Requested dispatch model: `gpt-6-astra`; runtime model independently unverified. No subagents spawned. This is a separate review, not implementation.

## Scope and workflow

Read AGENTS.md; never read CLAUDE.md. Applied the relevant gstack `/plan-eng-review` architecture, code quality, test and performance review sections. User's one-file write restriction overrides auxiliary skill state, telemetry, plan, task and dashboard writes; those were not performed and no full saved gstack gate is claimed. No startup helper was run because it can write outside the authorized review log. No browser, tests, restart, dependency installation, branch, commit or push was performed.

Known-file orientation only: no graph queries needed, no graph writes. Graph stale from this review-document addition. Global Codex memory was not consulted or changed. Read the two named source/test pairs, the global security header helper, and narrowly searched the existing Collective progress documents to resolve acceptance and paths.

## Architecture and privacy

The proposed one-route fix is sound on the supplied Fetch explanation. `login_page` explicitly supplies `no-referrer`; `apply_security_headers` uses setdefault, so an explicit `same-origin` survives middleware. `require_csrf` compares Origin exactly to configured public_base_url and binds the supplied token to the current credential. Keep that implementation unchanged.

Flow: GET /login -> HTML policy + bound hidden token -> native POST /logout -> principal lookup -> parse form/JSON -> exact Origin and bound token -> revoke selected session -> clear cookie -> 204. Invalid Origin/token must exit before revocation. A retained document after 204 is expected to require reload for the signed-out view; the plan appropriately preserves this contract.

Privacy tradeoff: same-origin permits the /login URL, including its query, as a same-origin Referer, while suppressing cross-origin referrers. Current callback redirects to the local return path with authenticated=1; login failure uses a fixed error marker. The proposed change does not put the hidden CSRF token into the URL. Preserve callback/global no-referrer and never print credentials while collecting evidence. No new module or boundary: a second architectural shape is unnecessary.

Historical browser causation and synthetic receipts were supplied, not reproduced here. This review validates the proposed repair against source, not a successful browser experiment.

## Code quality

No implementation design defect found. Keep the only production edit in `src/agents_collective/auth/login.py::login_page`. Reuse existing `_login_app` and mock-provider fixtures; do not extract new shared infrastructure for a header fix. Source paths for regression work are correct.

## Required changes to the plan

1. **Step 6 — make acceptance explicit.** Replace generic “full P2A acceptance” with the full Collective SQLite suite and owned disposable PostgreSQL acceptance, original coverage gate >=90%, zero PostgreSQL skips, and the exact existing U2 check. Reference the existing accepted U2 command/source without rewriting it. Record each fresh result separately from the historical 366/94.71% receipt. Current wording “no skipped regression” does not prohibit skipped PostgreSQL coverage and never names U2.
2. **Steps 2, 4 and 5 — specify the regression and privacy oracles.** In `tests_collective/test_login.py`, assert `/login` returns `Referrer-Policy: same-origin` for signed-in and signed-out pages, while callback/global representative responses retain `no-referrer`. Use the token parsed from actual rendered HTML for the successful form regression. In the isolated native-browser before/after check, require natural null-Origin/403 before and exact-Origin/204 followed by `/auth/me` 401 after, plus signed-out reload; do not inject an Origin to prove the happy path. Verify same-origin Referer and absence of cross-origin Referer using only synthetic isolated destinations. Keep null/missing/foreign Origin and wrong/empty/missing token cases as explicit server tests; do not imply every case can be produced by manipulating a natural browser's forbidden headers. Specify bounded retries through the already authorized existing gstack fallback, no new dependencies, and truthful incomplete status if browser proof remains unavailable.
3. **Step 7 — resolve exact documentation destinations.** Name `docs/collective/PROGRESS.md` and `docs/collective/WORKING_MEMORY.md`; the root-level names do not exist. Retain the plan-status and implementation-log updates, graph-stale note, and ownership-reverified PID 56074/session 10470 restart restriction with existing environment, keys, DB and sessions preserved. No restart is part of this review.

These are required clarifications of the user's acceptance scope, not requests for broader features or additional permission. Planner should revise and return for review before coding.

## Test and performance assessment

Existing pytest/httpx tests explicitly inject Origin, so they cannot establish natural browser behavior. Existing tests cover session binding, missing/foreign Origin, form success and restart/key behavior; planned negative matrix and two-session isolation are appropriate. The new header assertion supplies a deterministic red/green regression, and the browser probe validates the underlying mechanism. Rejection must leave the same session usable; success must leave a second independent session usable. No new queries, loops, caches or allocations beyond a header value change; no benchmark justified.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Engineering plan | Named seven-step plan | Correctness, privacy, exact files and acceptance | 1 static review | REQUIRED CHANGES | Explicit backend/U2 acceptance; regression/privacy oracles and bounded fallback; exact documentation paths |

VERDICT: REQUIRED CHANGES. Production approach accepted in principle; plan approval pending the three changes above.
OUTSIDE COVERAGE: No outside agent invoked, as requested. Runtime model unverified. Full gstack auxiliary persistence not performed under the one-file restriction.

**UNRESOLVED DECISIONS:**
- Revise steps 2/4/5/6/7 as specified and obtain re-review approval before implementation.

## R2 recheck — 2026-10-29

Verdict: APPROVE. This entry supersedes the initial REQUIRED CHANGES verdict and its unresolved item above.

Used the already-loaded gstack `/plan-eng-review` workflow for a bounded recheck of the amended seven steps against this review's three required changes only. Requested model remains `gpt-6-astra`; runtime independently unverified. No new source inspection, research, tests, browser execution or delegation.

1. CLOSED: Step 6 explicitly requires full Collective SQLite and owned disposable PostgreSQL 17 acceptance, >=90% coverage, zero PostgreSQL skips and the exact existing U2 body. Canonical CI is the authority; the temporary runner must match it before execution. Fresh results are separated from historical receipts. Commands and runner parity are implementation verification obligations, not freshly attested by this recheck.
2. CLOSED: Steps 2/4/5 specify signed-in/out policy assertions, callback/global policy preservation, actual-HTML token extraction, natural native-form red/green evidence, session preservation/isolation, signed-out reload and synthetic referrer privacy checks. Server negative matrices are distinguished from natural browser behavior. Existing-tool fallback is bounded, no dependencies are added, and unavailable browser proof must remain explicitly incomplete.
3. CLOSED: Step 7 names the exact Collective progress and memory paths and the plan/agent evidence destinations. Graph-stale reporting and the ownership-reverified PID 56074/session 10470 restart constraint retain existing keys, environment, DB and sessions.

The sole production change remains login_page's Referrer-Policy value. Exact-Origin and bound-token CSRF enforcement, callback/global policy and form/JSON 204 contracts remain unchanged. Implementation may proceed from this reviewed plan; approval is not a claim that tests/browser acceptance or restart have completed. No outstanding required changes from this review.

Only this review log was appended. No source/config/plan edits or restart. Known-file orientation; no graph query/write. Graph stale. Auxiliary gstack persistence remains omitted under the user's one-file restriction.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Engineering plan r2 | Amended seven-step plan | Recheck three prior required changes | 2 static review passes | APPROVE | All three closed; no outstanding required changes |

VERDICT: APPROVE — implementation may proceed within the amended plan.
OUTSIDE COVERAGE: No subagents; runtime model unverified. No fresh execution evidence claimed.

NO UNRESOLVED DECISIONS
