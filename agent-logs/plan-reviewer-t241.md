# T241 independent plan review

Date: 2026-10-21
Target: `docs/PLAN_T241_figma_eight_ui.md`
Source revision: `812c0f3`, including the current uncommitted plan.
Role: independent reviewer; this session did not author the plan.
Model: Codex, GPT-6 family per host instructions. Exact model ID is unavailable; GPT-6 Astra execution cannot be certified. No delegation/model-selection interface was exposed. No parallel agents launched.
Result: **CHANGES REQUIRED**.

Read `AGENTS.md`, the requested `/plan-eng-review` skill and its review sections. Startup command `~/.Codex/skills/gstack/bin/gstack-skill-start --skill plan-eng-review --model Codex` failed with exit 127 (file missing). Degraded review; run `/gstack-upgrade`. Per the user's timebox, no exhaustive workflow, outside review, telemetry or auxiliary review artifacts were attempted. This file is the persisted review; no gstack dashboard clearance is claimed.

No graphify queries ran: the user explicitly prohibited them for these known paths because of stamp side effects. Used direct reads and scoped searches instead. Graph stale: this review log is new; graphify-out was not touched.

## Scope and conclusion

Keep all eight screens, the replacement theme, and the no-backend-change constraint. The vanilla DOM approach, authenticated routes, honest unavailable Finance/Asset panels, plain-text source URLs, and Board/Queue reuse are feasible. No scope reduction is requested. The following corrections are required before implementation; the plan and app files were not edited.

## Top correctness blockers

### 1. Specify Shopping's route and task-type behavior in the reused Board mount

Plan steps 2 and 7 propose a presentation option, but `views/board.js:224` (`syncHash`) always builds `board`, `:302` (`clearBtn`) clears the task type, and `:316` (`params`) allows an unrestricted task type. Reusing this mount unchanged makes a Shopping filter edit rewrite the address to `#/`; refresh then opens Board. Shopping also has no guaranteed `price_watch` constraint.

Required plan change: name `syncHash`, `currentQuery`, `params`, `clearBtn`, title/card links and task-type controls as affected functions. Define a narrow presentation option with the route destination and mandatory Shopping task type. Keep Shopping filters and Clear on `#/trends/shopping`, constrain every Shopping list request to `price_watch`, and explicitly handle conflicting `task_type` query input. Preserve unrestricted Board behavior and links to operational Queue details. Add regression cases for filter edit, Clear, reload/back and conflicting task type.

### 2. Make abort safety cover the existing asynchronous paths being reused

Step 13 says to ignore late results, but this is not an existing guarantee that reuse supplies. `views/board.js:321` (`fetchFirst`) awaits `getMe` after the list response and then renders/announces without checking the route signal. `views/queue.js:687` has a `getMe(...).then(...)` continuation that can create a webhook poller after leaving the route. `app.js:431` (`makePoller`) installs an abort listener without checking whether its captured signal is already aborted; that event will not replay. `api.js` checks abort before fetch but does not check it after parsing a successful body.

Required plan change: explicitly include the reused Board/Queue async continuations in the lifecycle work. Check the captured route signal/mount generation after awaits and before DOM writes, shared notices, announcements or poller creation. Ensure an already-aborted context cannot register/start a new poller. State the exact existing context contract: `ctx.api.get(path, query, {signal, priority})` returns `{body, ...}`; `ctx.makePoller({task, intervalMs})` returns the poller; tasks use `ctx.signal`, not an injected task argument. Add a deferred-response regression: navigate/sign out before membership/body completion, resolve it, and assert no stale UI writes, notices, announcements or new poller. Keep this frontend-only and narrow.

### 3. Define a timestamp-preserving history summary contract

Step 11 references `sparkSeries`, but `lib/model.js:676` takes the first 30 matching rows by default, reverses their input order, and returns only price/trust fields. It neither sorts by observation time nor retains timestamps. Using this output for ranges or a 30-day change can silently exclude loaded extrema and cannot establish the claimed interval. `components/sparkline.js` renders those points; it does not compute a dated percentage.

Required plan change: compute summaries from deduplicated normalized `readHistory(...).items`, preserving `observedAt`, status ID, platform, currency and trust flags. Calculate loaded min/max over all eligible loaded observations before any chart sampling. Explicitly define the observation ordering and tie rule, missing/invalid-date treatment, valid currency and safe nonnegative minor-unit rules, and percentage baseline selection. A zero baseline must produce an undefined/insufficient percentage, never infinity. A 30-day label requires an explicitly supported dated comparison; otherwise show the actual observed interval. Use `sparkSeries` only as a chart adapter with its ordering/cap made explicit. Test an extremum beyond row 30, out-of-order observation times, missing dates, mixed currencies and zero baseline. Preserve unverified/disputed context in the new prominent price/history displays.

### 4. Assign auth/navigation verification to a harness that executes the console

Step 16 says to extend the existing integration harness for eight-view navigation and restored deep links. `tests/test_ui_integration.py:28` is a FastAPI TestClient headers/auth check; it does not execute JavaScript or hash navigation. `tests/test_html_ui.py` tests the separate server-rendered HTML interface. Existing `board-view.test.mjs` and `queue-view.test.mjs` mount isolated views with fake contexts and pollers. They do not exercise `app.js` dispatch/auth teardown.

Required plan change: name a concrete app-level test harness/file that runs `app.js` with the required browser globals, or a repeatable browser scenario against the existing test server using `/browse`. Assert signed-out new deep link -> sign-in -> same route/ID, 401 -> gate and teardown, mail feature flags/token stripping, all eight destinations, browser back/forward and the late-response case above. Retain Python header/static checks, but do not count them as route/auth lifecycle proof. Record browser evidence separately from Node fixtures.

### 5. Preserve the per-file static cap and bound paginated state

Measured full static tree: **361,380 B**. Current total cap: **368,640 B**. Proposed total cap: **430,080 B**. `tests/test_ui_static_lint.py:249` also enforces **40,960 B per file**. `views/queue.js` is already **38,318 B** (2,642 B headroom); `styles.css` is **32,748 B** (8,212 B headroom). Raising only the total cap does not make unrestricted additions to these files viable. Steps 6 and 11 bound each request but do not bound accumulated rows or define refresh/cursor-reset behavior for new paged views.

Required plan change: retain the 40 KiB per-file cap explicitly, budget additions to Queue/CSS, and extract new summary/rendering work into the already proposed modules before those files cross the cap. If CSS must split, name the new stylesheet and `index.html` link; keep strict CSP and all files in the size measurement. Specify finite retained-row limits for Trends/history (reuse the existing 500-row convention), status-ID/queue-ID deduplication, one in-flight Load more operation, invalid-cursor recovery, and whether refresh resets the loaded snapshot. Preserve loaded data with a visible paging error. Keep refresh intervals and the shared request budget unchanged; explicit paging alone does not bound memory. The 420 KiB total is a reasonable proposed ceiling, conditional on these limits and measured implementation size; no higher allowance is approved.

## Contracts and constraints checked

- `api/queues.py:53`: list is `/v1/queues` with `task_type`, `q`, `state`, `include_archived`, `limit`, `cursor`. UI `archived=1` must map to API `include_archived=true`.
- `api/schemas.py:354`: list items have queue identity, worker and membership counts, no price/image. `QueueDetailOut` adds `latest_status` and `consensus_round`.
- `api/status.py`: latest is `/v1/queues/{id}/status/latest`; history is `/v1/queues/{id}/status`, returning `items` and `next_cursor`. No `/history` endpoint.
- Normalizers expose camelCase fields (`membersCount`, `latestByPlatform`, `priceMinor`, `observedAt`, `consensusRound`), not raw snake_case names. Shared summaries should receive normalized values.
- `app.js:314` retains the hash through the sign-in gate; signup with a newly created key intentionally redirects to Account for one-time display. Preserve that exception when defining deep-link acceptance tests.
- `ui/routes.py` serves local HTML/JS/CSS/SVG with strict CSP. `dom.js` rejects image/aside tags and unsupported SVG attributes. Use supported `section`/`div`, CSS hatch placeholders and allowed SVG line/path attributes; do not directly copy prototype JSX, `preserveAspectRatio`, inline styles, fonts or raster assets. No backend/CSP edit is needed.
- Existing operational Queue, consensus/evidence, membership-dependent webhook details, mail/account flows and theme preference remain required. New Product rendering should compose with those existing loaders and panels.

## Validation and coverage limits

Ran:

`node --test tests/test_ui_js/route.test.mjs tests/test_ui_js/board-view.test.mjs tests/test_ui_js/queue-view.test.mjs`

Result: **26 passed, 0 failed, 0 skipped**. This is baseline unit/fixture evidence only. No new UI exists to validate; no browser, visual, Python suite or end-to-end implementation pass is claimed. Static size was measured directly from every file in the static tree.

Required coverage flow:

```text
hash -> parse/build -> app auth gate -> selected mount
        old tests       GAP app test    Board/Queue fixture tests
                           |            |
                      login / 401   deferred response after abort
                           |            |
                    preserved ID    no writes / no new poller

history pages -> normalize -> dedupe/sort -> dated summary -> chart/text
                 existing      GAP           GAP          existing spark

Shopping filter/Clear -> same Shopping hash + price_watch request [GAP]
static tree -> total <= 420 KiB AND every file <= 40 KiB [existing gate]
```

Sequential implementation, no parallelization opportunity across shared routes/theme/loaders. Planner should revise these points, then obtain an independent review before coding. No plan/app changes, branch, commit or push were made. Only this requested review log was written.

## Previous review report (historical)

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review | User-requested `/plan-eng-review` | Independent implementation feasibility | 1 local review | CHANGES REQUIRED | Five correctness blockers; log saved, gstack dashboard not persisted |
| Outside Review | Skill outside voice | Additional independent challenge | 0 | UNAVAILABLE | No delegation; timeboxed degraded workflow |

**OUTSIDE COVERAGE:** No additional reviewer executed. Exact Astra model identity is unverified.
**VERDICT:** CHANGES REQUIRED; eng review required after revision.
**UNRESOLVED DECISIONS:**
- Planner must resolve findings 1–5 and obtain independent approval before implementation.


## Independent follow-up review — 2026-10-21

Result: **CHANGES REQUIRED**. Target: `docs/PLAN_T241_figma_eight_ui.md`, current draft. Reviewed directly before reading the historical review above; independently checked its findings against source afterward. Exact runtime model ID is unavailable; no Astra claim or model-gate clearance. No delegation interface is exposed. User explicitly assigned this reviewer and authorized this log; only this file was edited. No graphify query, branch, commit, push, plan or app edit. Graph stale.

Skill: read `/Users/shaleen/.agents/skills/gstack/plan-eng-review/SKILL.md` and applicable review sections. Ran that install's startup successfully (protocol 1); it reported a live-process lease conflict, so this session has no workflow lease. This supersedes the historical claim that the requested install lacks the executable. No upgrade or lock removal attempted. Applied scope challenge, architecture/security, code quality, tests and performance review. User's explicit report-only remit takes precedence over interactive preference menus, plan edits, extra artifact writes and review chaining. Auxiliary gstack dashboard persistence and outside review were not performed; this is a saved repository report, not full workflow certification. No web research needed for existing local contracts or new external architecture; none is proposed.

Scope accepted: all eight Figma screens, console-wide theme replacement, no backend. Existing Board/Queue mounts, route parser, safe DOM builder, API budget and normalizers provide the needed infrastructure. Sequential implementation is appropriate because routes, theme and loaders overlap. No feature cuts or extra PRs proposed. No new framework, dependency, service or backend contract needed. Future modules are proposals, not tested implementations.

### Numbered required changes

1. **[P1] (confidence: 9/10) Plan line 19 — specify route-preserving Shopping reuse.** The proposal says “Add an explicit presentation option to the existing board mount”; current `views/board.js:225` says `ctx.replaceHash(buildHash('board', {}, currentQuery()));`, while `:317` permits `task_type: ttSel.value || f.taskType || undefined`. Name `syncHash`, `currentQuery`, `params`, Clear and task-type controls in the plan. Shopping must retain its own hash through filter/Clear/reload and consistently request `price_watch`, including conflicting incoming task_type input; Board retains its existing generic behavior. Extend board-view/route tests with those observable cases. Disposition: required planner revision, not applied.

2. **[P1] (confidence: 9/10) Plan line 31 — include reused async continuations in lifecycle work.** “ignore late results after abort” is not supplied by reuse alone. `views/queue.js:687` begins `ctx.getMe(ctx.signal).then((m) => {`; its continuation creates and starts `hookPoller` without an abort check. `app.js:431` makePoller registers an abort listener but does not reject an already-aborted signal. Board fetchFirst also awaits membership after list completion before rendering. Explicitly cover these sites with signal/generation checks before side effects and prohibit poller registration/start for a dead context. Add a deferred membership response test: leave Product/Shopping or sign out, resolve the response, assert no stale notice/announcement/render or newly running poller. Disposition: required narrow frontend revision.

3. **[P2] (confidence: 8/10) Plan line 27 — separate full-history summaries from sampled sparkline data.** The plan names `sparkSeries` alongside loaded min/max and 30-day comparison. `lib/model.js:676` defaults `max = 30`; `:680` pushes only `{ priceMinor, verification, disputed }`, dropping timestamps, and `:681` stops at max. Clarify that summarizePriceHistory consumes deduplicated normalized records, computes extrema over all loaded eligible rows before sampling, retains observedAt for ordering/intervals and defines the comparison baseline. Zero baseline must never produce an infinite percentage; missing dates cannot establish 30 days. Preserve trust/dispute context alongside prominent price claims. Extend trends tests with >30 rows containing a late extremum, out-of-order/missing dates, mixed currencies and zero baseline. This is a plan ambiguity, not an observed future implementation bug. Disposition: required clarification.

4. **[P2] (confidence: 9/10) Plan line 37 — assign route/auth proof to a JavaScript-executing harness.** “Extend the existing integration harness for eight-view navigation” currently points to `tests/test_ui_integration.py`; its `test_integration_headers_not_overwritten` uses FastAPI TestClient and checks HTTP responses, not browser JS. Name a concrete app-level Node fixture harness and/or browser journey for eight-screen navigation, signed-out deep-link restoration, 401 teardown, back/forward and mail flags. Preserve signup's existing Account redirect for one-time key display as an explicit exception. Keep Python coverage for serving/CSP rather than claiming it proves hash routing. Disposition: required test ownership correction.

5. **[P2] (confidence: 9/10) Plan lines 17, 27, 33 — retain per-file limits and define bounded paging state.** The total cap proposal is reasonable at 420 KiB, subject to measured implementation, but `tests/test_ui_static_lint.py:251` also enforces `assert p.stat().st_size <= 40 * 1024, p`. Remeasured all static files: 361,380 B total; queue.js 38,318 B (2,642 B headroom), styles.css 32,748 B (8,212 B headroom). Explicitly retain 40 KiB/file and place additions in the proposed helpers; if splitting CSS becomes necessary, name the stylesheet and index link. Define retained-row caps, identity deduplication, one in-flight Load more, invalid-cursor recovery, retained-data paging errors and refresh/reset semantics for new Trends/history mounts, using the existing 500-row convention where suitable. The unchanged request budget limits request rate, not accumulated memory. Disposition: required plan revision; no higher total or per-file cap approved.

### Architecture, security and distribution checks

Verified API list parameters in `api/queues.py:53` and latest/history in `api/status.py`; all use existing authenticated read dependencies. QueueOut has no price/image, QueueDetailOut adds latest_status/consensus_round. Normalizers expose camelCase. Unsupported Finance/Asset panels need no requests. `ui/routes.py:28` CSP remains compatible with local styles and allowed SVG; `dom.js:24` accepts proposed hash links and blocks external source links. No DOM allow-list or backend relaxation is needed. Its static file map recursively includes new local JS/CSS at server startup. Product can preserve Queue's operational panels. Existing auth/mail paths remain required.

### Test review and actionable coverage map

```text
hash -> parse/build -> app auth gate -> mount dispatch -> abort/unmount
  |         |              |                 |              |
 old tests  new routes   deep-link/401     all 8 views    late getMe [R2]
             proposed   JS harness [R4]     proposed
Shopping filters/Clear -> same hash + price_watch [R1]
Trends/history pages -> dedupe/caps/cursor/error/refresh [R5]
History normalized rows -> dated full summary -> sampled chart [R3]
DOM text + CSP + API budget -> retain existing security tests
Theme -> browser desktop/mobile/dark/focus/contrast verification
```

Existing route and DOM tests were read; Python integration and Node runner were inspected. New tests remain proposed; no claim of implementation coverage. No tests were rerun in this follow-up (the 26-pass result above belongs to the previous review). No obsolete test removal recommended. No LLM/eval scope. Required tests target public behavior and need no production-only test seam. Browser evidence remains necessary for visual/a11y claims; mocked Node tests cannot establish those.

### Performance and completion

420 KiB equals 430,080 B, a 61,440 B / 16.7% increase over the 360 KiB cap. Current headroom is 7,260 B; proposed headroom is 68,700 B. The draft says six new view modules but names five (landing, trends, asset, price-history, task); board and queue are reused, and helpers are separate. Correct that factual budget rationale during revision. No per-card detail fan-out or exhaustive paging is needed. Keep capacity/refill/poll cadence unchanged.

Architecture: 2 findings; code quality: 1; tests: 1; performance: 1. Scope unchanged. All five remedies remain pending planner revision; no implementation approval. Outside voice unavailable; this reviewer did not spawn another agent. No additional durable learnings beyond the recorded findings. Only the requested report is persisted; auxiliary QA/task/dashboard artifacts are not persisted.

## Round 1 follow-up report (historical)

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review | User-requested `/plan-eng-review` | Independent source/contract review | 1 follow-up, historical report retained | CHANGES REQUIRED | 5 confirmed plan corrections; repository report persisted, auxiliary dashboard not persisted |
| Outside Review | Skill outside voice | Additional independent challenge | 0 this invocation | UNAVAILABLE | No delegation interface; exact Astra model unverified |

**OUTSIDE COVERAGE:** No additional reviewer executed in this invocation.
**VERDICT:** CHANGES REQUIRED. All eight screens and theme replacement retained; eng review required after revision.
**UNRESOLVED DECISIONS:**
- Planner must address R1–R5, then obtain the required independently verified model review before implementation.


## Round 2 independent review — 2026-10-21

**Result: APPROVE (engineering plan).** Reviewed revision v2 of `docs/PLAN_T241_figma_eight_ui.md` and the matching revision entry in `agent-logs/architect-t241.md`. No new blocking correctness findings. All five round-1 findings are closed at the planning level; implementation is not yet verified.

Plan SHA-256: `2be5e98c3a79a6c728a48b0079e291b6a748c0151adbdd23dce443ba0faa19d3`.

Role/model: independent reviewer in the same review conversation, not the planner. Exact runtime model selection is unavailable; no claim of verified `gpt-6-astra` execution. This technical approval does not waive the repository's separately required model provenance. No parallel agents or delegation executed.

Workflow: continued the already-loaded installed `.agents/skills/gstack/plan-eng-review` process at late-change recovery: reviewed affected architecture, code quality, test and performance decisions without restarting setup. Scope remains all eight screens and console-wide Figma theme replacement with no backend changes. No graphify queries (explicit user exemption); direct known-file reads only. Only this report was edited. No app/plan/architect-log edits or commit. Graph stale. Auxiliary gstack dashboard persistence/outside review are not claimed.

### Required-finding verification

| Finding | Revised plan receipt | Verification and disposition |
|---|---|---|
| R1 Shopping route/task type | Steps 2/7 and R1 detail, lines 9, 19–21 | CLOSED. Explicit routeName/fixedTaskType/detailRoute options, generic Board defaults, Shopping price_watch enforcement on every request, route-preserving Clear/filter handling, operational Queue links and conflict/back/reload tests address the hardcoded Board syncHash/params behavior. |
| R2 Late async completion | Step 13 and R2 details, lines 37–41 | CLOSED. Names Board fetchFirst, Queue membership continuation, app makePoller and successful API body parsing; guards signal/generation before effects, handles already-aborted context, and requires deferred-response tests. Source scheduler start resets stopped=false, so the explicit start guard is necessary and correctly retained. The inert poller must preserve the existing caller interface; this is implementation verification, not a new architecture requirement. |
| R3 Dated history summary | Step 11 and R3 details, lines 29–33 | CLOSED. Full eligible retained records feed extrema before sampling, with identity/timestamp ties, undated disclosure, currency isolation, trust flags, finite percentages and explicit zero baseline. Existing readStatus uses parseIso, which rejects unqualified/invalid timestamp strings and produces milliseconds/null; use those normalized values without reparsing them as strings. The exact 30-elapsed-day rule is conservative but truthful, and actual-interval fallback preserves usefulness. Direct sampled points fit sparkline's existing price/trust input contract. |
| R4 Executable app/auth tests | Step 16 and R4 detail, lines 51–53 | CLOSED. Names real-app Node harness and lifecycle tests, isolates module state per process, forbids mocking the important production layers, and assigns separate browser evidence. Signup Account exception is explicit. Existing JS runner discovers *.test.mjs, so app-lifecycle.test.mjs is included while app-harness.mjs is not executed as a test. Python HTTP coverage is correctly distinguished. |
| R5 Static/paging bounds | R5 paging and file limits, lines 43–47 | CLOSED. Specifies 500 unique rows, single-flight paging, cursor/no-progress recovery, identity deduplication, refresh generations and retained-data errors. Preserves 40,960 B/file, names figma.css plus index link, delegates product markup to queue-summary.js and corrects five new views. Approve 430,080 B total as the bounded engineering ceiling; measured implementation must satisfy both caps without further increases. |

### New-error and scope checks

Architecture/security: no new blocking findings. Routes remain behind existing auth; no invented finance API, credentials storage, external source links, CSP relaxation or backend edit. Existing API envelopes and camelCase normalizers match the revised contracts. Keep API auth-loss semantics and existing mail exceptions during implementation.

Code quality: no new blocking findings. Board's presentation options remain bounded to real callers; shared participant rendering has Product/Task callers. Summary computation is separate from chart sampling. Existing Queue sparkSeries behavior remains intact. New app harness is test-only and must emulate required browser globals; no production injection seam is required by the plan.

Tests: no new blocking gaps in the plan. Proposed assertions now target all five reported regressions. No test suite was executed in this document-only review and no visual/implementation pass is claimed. The browser and Node evidence obligations remain part of acceptance.

Performance: no new blocking findings. Total/per-file caps, bounded rows, no list-detail fan-out, no automatic exhaustive paging, unchanged shared request budget and no new history polling cadence are specified. The actual added bytes are unknown until implementation; approval is of the ceiling and measurement gate, not an estimate of completed size.

```text
Shopping route/filter/Clear -> fixed price_watch + Shopping hash [R1 planned tests]
route exit/sign-out -> deferred completion -> no effects/pollers [R2 planned tests]
history -> normalize/dedupe -> full extrema/dates -> sample [R3 planned tests]
real app.js -> login/signup/401/hash/back -> browser cross-check [R4 planned tests]
pages/refresh -> bounded snapshot; static files -> both byte caps [R5 planned tests]
```

No scope cuts, new backend work or additional PRs proposed. Sequential implementation remains appropriate because routes/theme/loaders are shared. No new durable learnings beyond the findings already recorded. All R1–R5 remedies are accepted as specified; zero new engineering findings and zero unresolved engineering decisions. Model provenance remains a procedural limitation, not a defect in v2.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review | Round 2 `/plan-eng-review` continuation | Verify revised R1–R5 and new contract errors | 1 round-2 review | APPROVE | 5 prior findings closed at plan level; 0 new blockers; repository report saved, auxiliary dashboard not persisted |
| Outside Review | Additional outside voice | Independent additional challenge | 0 this round | UNAVAILABLE | No delegation/model selector; no external coverage claimed |

**OUTSIDE COVERAGE:** No additional reviewer executed. Exact Astra provenance is unverified.
**VERDICT:** APPROVE revision v2 as an engineering plan, including the bounded 420 KiB total/40 KiB per-file budget. This does not certify implementation or waive the required model-provenance gate.
**UNRESOLVED DECISIONS:**
- No engineering decisions remain open; required Astra model provenance is still unverified and must be resolved under the repository's execution policy.
