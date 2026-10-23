# T241 independent finished-work review — 2026-10-21

Latest verdict (round 3): **APPROVE** for the focused correctness review — all three reported P2 findings closed, no new findings in the narrow re-review. See round-3 report below. Historical evidence is retained. Full gstack review certification and browser acceptance are not claimed.

## Provenance and scope

- Directly assigned independent reviewer, not the planner or coder. Runtime identifies as Codex/GPT-6 family; exact `gpt-6-astra` model provenance cannot be verified. Tool discovery exposed no subagent delegation/model-selection interface. No other agent was launched and no parallel agent work occurred.
- Read repository `AGENTS.md`, approved revision-v2 `docs/PLAN_T241_figma_eight_ui.md`, round-2 approval in `agent-logs/plan-reviewer-t241.md`, coder report, changed production JS/CSS and index wiring, and relevant scheduler/freshness/test callers.
- Applied installed `/Users/shaleen/.agents/skills/gstack/review/SKILL.md` and its checklist's relevant scope, critical safety, async lifecycle, route completeness, gate-integrity, evidence and sibling checks. User's focused read-only assignment supersedes fix-first edits and the full review pipeline. Did not run preamble/state-writing helpers, telemetry, dashboard/gate-scan artifact writers, fetch, outside review or browser QA; only this requested log is written. No full-suite certification or specialist coverage claimed.
- No graphify queries, per explicit instruction. Used direct known-file reads and scoped searches. **Graph stale**; no graph files modified.
- Evidence correction: coder log describes **118 Python tests** as user-supplied. The correct attribution is **orchestrator-observed**, as specified in this review assignment. This reviewer did not independently execute or inspect that 118-test run. The coder's separately recorded 113-pass run is a different evidence item. Coder log left untouched as required.

## Findings

### P2 — Price history manufactures freshness and cannot retry latest-source failure

Location: `src/agentboard/ui/static/views/price-history.js:50-53` (refresh wiring at line 65); supporting `src/agentboard/ui/static/lib/scheduler.js` task-success handling.

Once history is loaded, `requestedLatest` is set before the latest request succeeds. All subsequent scheduled tasks return without any API request, including after a latest-source server error. The real scheduler treats that return as success, clears the failure and advances `lastSuccessAt`. Thus the page continually reports newly refreshed data without fetching it, and a transient latest-source failure remains unavailable until remount. Neither refresh control retries latest: both call the history snapshot loader only.

Evidence: inline Node probe mounted the real History view with the real scheduler, DOM shim and fixture network. History succeeded and latest failed. After a second poll, request count remained exactly two, failures changed from 1 to 0 and `lastSuccessAt` advanced to 61000 with no network read. Assertions passed.

Recommended fix: use explicit snapshot-fetch timestamps and a bounded initial/manual loading lifecycle consistent with the plan's no-new-history-polling requirement; do not mark no-op tasks as fresh. Mark latest complete only after success and make retry/manual refresh actually retry failed latest data. Add a real-scheduler regression for transient latest failure and no-request freshness.

### P2 — Board/Shopping manual refresh failures bypass scheduler reporting

Location: `src/agentboard/ui/static/views/board.js:424-437`, especially direct `fetchFirst(...).catch(() => {})` at lines 428 and 437; supporting error handling at lines 361-377.

After rows have loaded, clicking Refresh now calls the loader outside the poller and discards its rejection. `fetchFirst` only renders ordinary request errors when `!loaded`; a failed same-query refresh therefore leaves the prior rows with no error/stale indication, while the poller's failures, lastError and success time remain unchanged. Successful manual refreshes likewise do not advance poller freshness. This affects both Board and reused Shopping. Direct snapshot refresh wiring in Trends/History also bypasses poller timestamps, although those snapshots do render their own errors.

Evidence: inline Node probe mounted Board using the real scheduler, completed initial success, switched the API to a server failure and invoked the registered freshness `onRefresh`. DOM text was unchanged; `failures === 0`, `lastError === null`, and `lastSuccessAt` stayed 1000 at clock 61000. Assertions passed. An initial exploratory assertion counted an existing empty form alert as a new error; it was corrected to compare the actual DOM text and scheduler state, then rerun successfully.

Recommended fix: preserve request-generation invalidation while routing manual refresh completion/errors through the same scheduler/freshness accounting, or explicitly expose manual request state and timestamps to the freshness component. Retain old rows with a visible refresh error. Add loaded-state failure and successful manual-refresh regressions for Board and Shopping.

## Checks and limits

- Executed `node --test tests/test_ui_js/app-lifecycle.test.mjs tests/test_ui_js/api.test.mjs tests/test_ui_js/route.test.mjs tests/test_ui_js/trends.test.mjs tests/test_ui_js/figma-views.test.mjs`: **36 passed, 0 failed, 0 skipped**.
- App lifecycle scenarios passed: navigation through the eight destinations, auth loss, signup Account exception, mail on/off, late membership, late membership after sign-out and late body. Route tests cover eight-screen round trips, legacy routes, safe chooser states and secret stripping. Auth dispatch remains behind the sign-in gate in `app.js:344`; API signal checks after body parsing are present in `api.js:127-130`.
- Focused tests verified forced Shopping task type/filter/Clear and actual-ID links without per-card detail fan-out; inert Product source URLs and trust labels; honest Landing/Finance/Travel/Asset capability states; dated history extrema before sampling, currency separation, zero/invalid prices, deterministic ties; bounded snapshot deduplication, repeated/no-progress cursor stops, retained-data failures, page/refresh races and abort suppression. No new defect was established in these tested behaviors.
- Reviewed new CSS and shared token changes, local stylesheet linkage, responsive rules and reduced-motion rule. No browser layout, contrast, keyboard or mobile rendering proof is claimed.
- Manually inspected relevant changed test gates: shell expected nav destinations reflect the new routes; CSS security audit expands to all CSS; total budget increases to the plan-approved 420 KiB while retaining the per-file limit. Automated gate inventory not run; no full gate-integrity certificate claimed.
- `git diff --check` passed. No full repository suite, Python suite, browser/server run, commits, source edits or graph refresh. Only this reviewer log changed.

The existing focused suite passing does not cover the two reproduced scheduler defects. Browser acceptance and exact requested model provenance remain separate outstanding limitations. Durable review lesson: a resolved no-op poller task advances freshness, and direct loader calls bypass poller error accounting; neither is evidence of a successful fetch.

## Round 2 final review — 2026-10-21

**Verdict: CHANGES REQUIRED.** Both original P2 findings are closed for their reproduced scenarios. One new P2 remains. This supersedes the round-1 verdict, not its historical evidence.

Continued the already-read gstack `/review` workflow for changed-source correctness, affected callers, regression evidence and focused verification. Reviewed fixer log and corrected coder log. Same model provenance limitation: exact Astra selection is unavailable and unverified; no delegation or parallel agents. No graphify queries, application edits, commits, full suite or browser run. Only this reviewer log updated; graph stale.

### Original findings closed

1. History now uses an initial/manual request lifecycle rather than a recurring no-op poller. A successful history-plus-latest fetch alone advances its success timestamp; latest errors persist and both refresh callbacks retry both reads. Single-flight and abort guards retained. The server-error/no-request freshness scenarios pass.
2. Board and Shopping freshness-bar Refresh now use the production poller with interactive priority. Loaded rows remain visibly stale with an error on failure, and recovery updates scheduler freshness. Both new real-scheduler regressions pass, including refresh after paging. Filter reload still uses a separate generation-aware loader, but the original manual-refresh defect is closed.

### New P2 — History's freshness refresh remains disabled after Retry-After expires

Location: `src/agentboard/ui/static/views/price-history.js:80-89` (phase assignment and `getStates`); consumer: `src/agentboard/ui/static/components/freshness.js:75-78`.

A history or latest 429 stores `phase: 'rate_limited'`. No timer or time-aware state getter ever leaves this phase when `nextAt` passes. The production freshness component disables Refresh now whenever that phase is reported, regardless of the deadline. After the wait, the button therefore remains disabled and the bar says “Next refresh in 0:00” indefinitely. The separate “Refresh from first page” control is a workaround; the normal freshness control does not recover as claimed.

Reproduced with the real History mount, real `createFreshness`, DOM shim and injected clock: history succeeded, latest returned `rate_limited` with 60000 ms; at time 121000 after an initial clock of 1000, executing ticker callbacks left Refresh now's disabled attribute present and the request count at two. Assertions passed. No app files were written for this probe.

The new `History: latest Retry-After blocks both refresh controls and late response after unmount is inert` regression uses a stub freshness component and directly calls `t.freshness.onRefresh()` after advancing time. That bypasses the disabled DOM button and cannot establish user-visible recovery. Recommended fix: expire the rate-limited phase through the injected clock/state projection without clearing the failure or advancing success, then add a regression using the actual freshness component that verifies disabled-before/enabled-after and successful retry. Preserve the no-recurring-history-fetch contract.

### Verification and eight-screen scope

- Independently executed `node --test tests/test_ui_js/figma-views.test.mjs tests/test_ui_js/board-view.test.mjs tests/test_ui_js/trends.test.mjs tests/test_ui_js/scheduler.test.mjs tests/test_ui_js/app-lifecycle.test.mjs tests/test_ui_js/api.test.mjs tests/test_ui_js/route.test.mjs tests/test_ui_js/queue-view.test.mjs`: **73 passed, 0 failed, 0 skipped**. This includes all five new regressions and the fixer's reported 41-test subset.
- Inspected `/tmp/t241-red.log`: it records all five new regressions failing (0 pass, 5 fail), consistent with the fixer report. This is inspected prior-run evidence; this reviewer did not revert app code or independently rerun the red version. Current green results were independently run.
- The real-app navigation harness explicitly exercises Landing, Trends, Shopping, Finance, Asset, Product, Price history and Task, plus history back/forward; all passed. Related API/auth-loss, sign-in/signup exception, mail flags, delayed membership/body, safe-source text, truthful capability states, Shopping fixed task type, history summary/currency/trust and bounded paging tests passed. No screen scope was removed by the fixes. These are focused automated checks, not proof of no possible regressions or browser/visual acceptance.
- Coder log now correctly states the 118-test Python run was **orchestrator-observed**, not user-supplied, and keeps it distinct from coder-observed 113. Fixer's Python 113-pass claim was not independently rerun in this review; no Python/full-repository pass is claimed here.
- `git diff --check` passed. Full browser accessibility/layout, mobile/dark theme acceptance, and exact model provenance remain unverified as before.

Durable lesson: retry tests must exercise the real enabled/disabled control; invoking a stored callback directly bypasses the UI state that can prevent recovery.

## Round 3 narrow final review — 2026-10-21

**Verdict: APPROVE.** Retry-After button recovery is fixed; the original two P2 findings remain closed. No new concrete correctness finding in this narrow review.

Continued the already-read gstack `/review` workflow for the changed History state projection, actual-button regressions and DOM shim. Read the fixer's round-2 report and rechecked Board manual-refresh wiring. Model provenance remains limited: exact Astra runtime selection is unverified; no subagent or parallel agent work. No graphify query, app edit, commit or full repository suite. Only this reviewer log updated; graph stale.

### Closure evidence

- `views/price-history.js` now projects an expired `rate_limited` state as `backoff` with `nextAt: null` using the injected clock. The real freshness component therefore enables Refresh now on its next ticker update at/after expiry. The projection retains `lastError`, `failures` and `lastSuccessAt`; it neither sends a request nor clears errors. The original refresh guard still enforces the deadline and single-flight behavior.
- Both new tests, `History: real Refresh now enables at history Retry-After expiry and obeys budget refill` and its `latest` variant, mount the production History view, freshness component and shared budget. They click the actual button and assert disabled before expiry, enabled at expiry, unchanged requests/error/failure count/success timestamp at expiry, shared-budget refill waits, and success only after both history and latest complete. Both passed independently in this review. Idle time creates no new requests; unmount removes ticker/timer registrations.
- DOM shim `Element.click()` now ignores disabled buttons, matching the browser behavior relevant to this regression. Existing test assertions were not weakened. Its document support additions predate this narrow fix and support the existing real-app harness.
- Original History retry/no-false-freshness and Board/Shopping manual-refresh error/recovery regressions remain passing. Board's freshness callback still uses `poller.refreshNow()` and interactive priority. Eight-route real-app navigation, back/forward, auth-loss, mail/signup exceptions, abort, safe-text, history summary and paging checks also pass in the focused set.

### Independently observed checks

- `node --test tests/test_ui_js/figma-views.test.mjs tests/test_ui_js/board-view.test.mjs tests/test_ui_js/trends.test.mjs tests/test_ui_js/scheduler.test.mjs tests/test_ui_js/app-lifecycle.test.mjs tests/test_ui_js/api.test.mjs tests/test_ui_js/route.test.mjs tests/test_ui_js/queue-view.test.mjs tests/test_ui_js/budget.test.mjs`: **83 passed, 0 failed, 0 skipped**.
- Measured every file in the static tree: **401,587 B total**, below **430,080 B**; largest `views/queue.js` **39,236 B**, below **40,960 B** per file; History **6,235 B**. All files satisfy the per-file cap. Matches fixer measurements.
- `git diff --check`: passed.
- Fixer's Python **113 passed** and pre-fix failure of the two newest tests remain fixer-reported evidence; neither was independently rerun here. Earlier **118 passed** remains correctly attributed to the orchestrator, not the user. No additional broad testing was needed for this narrow state projection.

Approval covers the focused source and automated correctness review. Browser/visual/mobile/accessibility acceptance and exact model provenance remain unverified; this is not a full gstack pipeline or release clearance. No additional durable learning beyond the actual-button testing lesson recorded in round 2.
