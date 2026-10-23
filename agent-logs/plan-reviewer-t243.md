# T243 independent engineering plan review

**Verdict: CHANGES REQUIRED**

Reviewed 2026-10-22 against HEAD `812c0f3` and the existing dirty T238/T241/T242 worktree. Target: `docs/PLAN_T243_public_landing_account_dark.md`, numbered steps 1–11. This is a plan review, not an implementation acceptance result.

## Role, provenance and process

- Independent reviewer only. Read repository `AGENTS.md`; no delegation, branch, commit or push. No implementation or plan edits.
- The parent reports selecting `gpt-6-astra`. This session cannot independently attest its runtime model identifier. Host is Codex; no verified Astra or cross-model execution claim is made.
- Read installed gstack `/plan-eng-review` and `sections/review-sections.md`. Applied Scope Challenge, Architecture, Code Quality, Tests and Performance reviews. Explicit bounded reviewer instructions override interactive scope selection, plan amendment and further-review delegation.
- Degraded startup: the canonical helper attempt produced no protocol status. The installed `.agents` helper was stopped by a five-second subprocess timeout. No maintenance, onboarding, external review, telemetry or global review-log completion is claimed. Run `/gstack-upgrade`. Findings are persisted in this requested repository log; the full gstack persistence workflow was not completed.
- Used graphify skill/query guidance and `python -m graphify query 'route account shell theme' --budget 1200` through the interpreter recorded in `graphify-out/.graphify_python`. It returned useful app/shell/account/test paths, but was truncated. The graph report is dated 2026-10-17; current source was authoritative. No graph rebuild, reflect or save-result command was run. The graph query uses its existing cache; that cache was already dirty before this review. Graph stale after this log; only the graphify-runner may refresh it.
- Existing tests were inspected. One bounded, in-memory probe exercised the current real `app.js` with existing DOM/network fixtures. No acceptance suite or browser QA was run and no future behavior is reported as tested.

## Numbered required findings

### 1. [P1] Define ownership of in-flight authentication before adding public navigation (confidence: 10/10)

**Plan receipt:** step 3, line 9: “Route transition, auth loss and sign-out must abort children”; step 9, line 26 tests late membership/profile responses, but omits late login/signup/credential-verification responses. Step 3 names `enter` and `signUp`, but not `loginWithPassword` or `verify` as lifecycle callers to change.

**Source receipts:** `src/agentboard/ui/static/app.js:241` calls `res = await api.login(email, password);`; line 254 calls `await api.signup(email, password, createKey);`; line 218 calls `const me = await verify();`. None passes the route signal. `enter` writes the signed-in session at line 220 and reroutes at line 224, while its catch clears the credential/session at lines 228–230. `signOutAll:271` only aborts `viewAbort`. The API already accepts optional signals for login/signup (`api.js:162–164`). Signup also writes `pendingKey` and the Account hash before `enter` (`app.js:260–265`).

**Observed bounded probe:** using the current app and the existing `app-harness.mjs` fixture setup, hold the first email-login response; navigate through Help to Account; complete a second key login; explicitly sign out; then release the first login response. Result: `resurrectedSignedInHeader: true`, `accountPanelsVisible: true`. Only synthetic credentials were used. This is an existing lifecycle defect exposed by the plan's composition/navigation work, not a claim that unimplemented T243 code already regressed.

**Required plan revision:** specify an auth-attempt cancellation/generation contract across `makeCtx`, `loginWithPassword`, `signUp`, `signIn`/`enter`, `verify`, boot restoration and sign-out. An obsolete attempt must not install or clear a newer credential, redirect, or deliver a pending signup key. Use the existing API signal seam where appropriate and guard state commits; aborting requests alone does not define ownership. Preserve the active attempt's private deep link and valid signup-key handoff, plus mail `adoptSession` behavior. No backend contract change is needed.

**Required proof:** extend `app-harness.mjs`/`app-lifecycle.test.mjs` with delayed login, signup and verification across navigation, a replacement attempt and explicit sign-out. Assert current session/header, URL, pending-key output and later private requests remain owned by the current attempt. Also cover a stale failure arriving after a newer success.

### 2. [P1] Apply the Account ticker exemption in the store subscriber as well as routing (confidence: 9/10)

**Plan receipt:** step 3, line 9: “Include both Account aliases in the paused-update ticker exemption”; step 6, line 15 preserves account actions and embeds membership polling. The named entrypoints omit the top-level store subscription that also controls the ticker.

**Source receipts:** `app.js:339` exempts Account during `startRoute`, but `app.js:187–195` subscribes to online, hidden and pause changes and unconditionally calls `ticker.setActive(!s.hidden && !s.updatesPaused);` at line 194. Membership freshness supplies a Pause button that executes `store.set({ updatesPaused: p });` (`components/freshness.js:29–32`). `views/signin.js:27–40` implements form lockouts using this ticker, and Account passes that same ticker to its rate-limit handling (`views/account.js:189`).

**Failure:** the combined Account gains a Pause button on the same page as password/key actions. Pausing immediately overrides the route exemption, so a 429 retry button can remain disabled after its deadline. Hide/show or offline/online can also reapply the wrong policy. Adding `me` only at line 339 does not fix this. The separate 60-second key timer is not this ticker; do not claim this finding disables key expiry.

**Required plan revision:** explicitly include `app.js`'s `store.subscribe` callback and use one consistent ticker-activation policy for route entry and state changes. Membership pollers must still pause; visible Account action countdowns must continue for both aliases, with the intended hidden-tab behavior preserved.

**Required proof:** on `#/account` and `#/me`, trigger an account 429, pause memberships, advance beyond Retry-After, and verify the form re-enables while automatic membership refresh stays paused. Repeat after hide/show and offline/online. The current app harness makes `setInterval` a no-op (`app-harness.mjs:29`); add deterministic interval execution/tracking so these assertions and timer-leak assertions exercise actual time rather than only settling promises.

### 3. [P2] Remove the unrequested light-theme palette change (confidence: 9/10)

**Plan receipt:** step 8, line 19 explicitly says “Normalize the base light tokens too”; step 11, line 32 broadens the stopping condition to “neutral accessible themes.” The review request specifically calls out dark black/white/orange and light-theme over-scope.

**Source receipts:** `styles.css:2–16` defines the independent light palette; dark overrides begin at line 30 and line 49. Both dark blocks can be neutralized without changing base light colors. `views/shell.js:14–16` already exposes system/light/dark preferences. `docs/UI.md:240` records the prior paper/sheet/ink/orange theme and preservation of those preferences.

**Required plan revision:** constrain palette replacement and new neutral-channel assertions to explicit/system dark. Preserve explicit-light selection and verify it still overrides system dark, without using that compatibility check to authorize a light-theme redesign. Shared responsive layout, heading scoping, focus and semantic-label fixes remain in scope. Keep dark success/neutral states free of green and preserve readable text/icons for semantic differences.

## Scope Challenge and source reconciliation

The minimum viable arrangement is the existing router/app/shell plus embedded sign-in and Me mounts, with one new static About view. It spans more than eight files but requires no service, framework, feed endpoint or new state store. Keep implementation sequential because app, route, view composition and lifecycle tests overlap. No scope reduction was applied by this reviewer; finding 3 is a pending required plan correction.

Existing solutions to reuse:

- `lib/route.js:31–43`: query-name case folding, allow-list, trim/cap, fixed Shopping task type. `parseHash:62` currently maps root to Board; `buildHash:105` currently builds Board as root. The proposed legacy-filter migration preserves useful bookmarks and excludes raw secret/unknown parameters. Route-name case folding is not an existing guarantee; the plan's “preserve case folding” should mean query keys.
- `views/signin.js:337–438`: existing login/signup/key/recovery composition, tab semantics and focus target. Embedded mode must avoid forwarding that initial focus target over Landing's h1 and must pass auth-error/prefill options through the app mount, not just direct view tests.
- `views/trends.js:43–63`: Shopping delegates to Board; overview creates a private queue snapshot/poller. An early non-signed-in public branch is the correct seam. Test both `signed_out` and transient `verifying` as non-authorized states. No private loader, membership request, freshness registration or poller should be created on that branch.
- `views/account.js:72–79,362–394` and `views/me.js:24–45,308–331`: sibling membership composition avoids replacing the key/password grid and isolates errors. Me currently hides freshness but does not explicitly stop its pollers on unmount; the plan correctly requires both stops. Retain the route abort, one-time pending key, two workers, five-page cursor bound, filters, row detail/webhook handling and untrusted labels.
- Literal Board-return inventory in Find, queue breadcrumb/not-found, Me empty state, notfound and both `M.toBoard` mail results matches step 7. Keep product breadcrumbs on Shopping and mail Login/Cancel links on root. Board filter/Clear uses `buildHash(routeName, {}, currentQuery())`, so the canonical builder change covers it.

Backend compatibility checked directly: `ui/routes.py:132–136` already serves `/` without an authentication dependency and discovers static JS through the file map; About needs no new backend route. `/v1/queues` uses `ReadAgent` (`api/queues.py:53–56`); `/v1/account` also uses `ReadAgent` (`api/account.py:246`), while sensitive account mutations require sessions. Public capability copy is sufficient; do not weaken those dependencies or add private requests to anonymous pages. No backend/auth-policy modification is proposed or required by these findings.

One nonblocking missed documentation caller: `README.md:186–197` still presents My agent/My account and Account as separate screens. Add that console section to step 10's documentation inventory alongside the three already named docs. Do not rewrite historical plans.

## Test review and failure coverage

Detected Node `node:test` view/lifecycle tests and pytest static/server/stub suites. The planned test files exist; `views/about.js` is correctly a future file. Existing account tests cover key creation/reveal/rotation, password change, expiry, wrong passwords/429s and failed sign-out-everywhere. Me worker tests cover abort, budget drops, rate limits and normal/error rows. These should be extended, not replaced.

```text
Entry / user flow                     Existing seam -> T243 proof
root + Landing alias -> auth slot     route + account/figma views -> new composition tests
legacy filters -> canonical Board     route + real app -> sanitize, login, back/forward
public Trends categories              figma views + real app -> zero private calls/pollers
both Account URLs -> profile + Me     account views + me-fill -> independent failures/actions
leave/logout/auth loss                real app + API abort -> late profile/Me bodies, no secrets
old auth attempt -> newer session     GAP -> finding 1: deferred auth success AND failure
Pause -> account Retry-After ends     GAP -> finding 2: real ticker advancement + visibility
explicit/system dark + light override static lint + browser -> dark contrast, labels, reflow
```

Findings 1–2 require integration proof at the real app boundary; direct view mocks cannot establish session ownership or global ticker policy. Value of the auth tests: prevent obsolete responses changing the current session or exposing a signup key; existing late tests defer membership/body reads only. Value of the ticker tests: preserve usable account actions while polling is paused; current lifecycle intervals do not execute. Neither mocked proof establishes browser focus, contrast or real backend acceptance.

Step 9 otherwise covers the main changed behaviors, including both credential kinds, alias routing, public request isolation, account actions, row controls, error isolation and late responses. Ensure public/signed-in fixtures explicitly set `session.status`; the existing figma view helper currently uses `session: {}`. Advance timers after cleanup when asserting no surviving polls; a static request count after promise settlement is insufficient. Keep email-feature on/off and saved-credential failure cases. Browser reflow/keyboard/zoom/forced-color checks in step 10 remain implementation-stage obligations.

## Performance review

Measured all files under `src/agentboard/ui/static` using the same inclusion rule as `tests/test_ui_static_lint.py:245–252`:

| Limit | Current bytes | Ceiling bytes | Headroom bytes |
| --- | ---: | ---: | ---: |
| Entire static tree | 401,585 | 430,080 (420 KiB) | 28,495 |
| Largest file: `views/queue.js` | 39,236 | 40,960 (40 KiB) | 1,724 |
| `styles.css` | 32,730 | 40,960 | 8,230 |

No existing budget violation found. The small About/public renderers and composition are feasible within current headroom, but future sizes remain unverified. Preserve both gates; keep queue edits limited to link replacements/imports. Me retains up to five 100-row pages, ten visible rows, two summary workers and 300,000 ms polling. Composition adds an initial account request to the existing membership work; do not mount the child again during profile/action refreshes. No unbounded fan-out or new cache is warranted.

## Disposition and requested revisions

- R1 / finding 1: pending planner revision defining auth-attempt ownership and deferred-response tests.
- R2 / finding 2: pending planner revision naming the store subscriber and executable timer regressions.
- R3 / finding 3: pending planner revision restricting palette changes to dark.
- Documentation note: include the README console screen list in the existing documentation task.
- No remedies were applied or approved on the user's behalf. No implementation tasks, QA artifacts or global gstack records were written outside this log. Re-review the revised plan before coding as required by `AGENTS.md`.

Not in scope: backend APIs/auth policy/DTO changes, fabricated public totals, new dependencies, light palette redesign, additional reviewers, branches, shipping or deployment. Durable source observation retained here: Account ticker activation has two owners; route-only exemptions are overwritten by pause/visibility/network events.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
| --- | --- | --- | --- | --- | --- |
| Eng review | `/plan-eng-review` | T243 plan correctness and compatibility | 1 this invocation | CHANGES REQUIRED; degraded helper workflow | 3 required findings; 1 nonblocking docs note |
| Outside review | Explicit no-delegation instruction | Additional challenge | 0 | SKIPPED | No external or cross-model coverage claimed |

**OUTSIDE COVERAGE:** skipped by reviewer scope; no additional reviewer launched.

**VERDICT:** CHANGES REQUIRED — revise findings 1–3 and obtain another independent plan review before implementation. The requested review artifact is saved; global gstack review-log/telemetry state is not verified.

**UNRESOLVED DECISIONS:**
- R1: auth-attempt lifecycle contract and regression coverage.
- R2: shared ticker activation policy and executable timer regressions.
- R3: removal of light-theme palette expansion.

## Round 2 — revised plan review, 2026-10-22

**Verdict: APPROVE (plan only).** The earlier CHANGES REQUIRED result above is historical; this is the latest verdict for the revised `docs/PLAN_T243_public_landing_account_dark.md`. No implementation acceptance or passing test result is implied.

1. **R1 resolved.** Plan lines 9–13 now name `loginWithPassword`, `signUp`, key `signIn`, `verify`, boot restore, `endSession`, mail `adoptSession`, and `signOutEverywhere`. One attempt generation and abort signal cover POST, verification, state commits, URL/pending-key handoff and stale success/failure. The plan also checks the bearer in `api.js:createApi.call` before its existing 401 clear (`api.js:111–116`), preserving current-session auth loss. Lines 32–33 require deferred login, signup, key/session verification, restore, mail adoption, stale failure/401 and newer-attempt/sign-out assertions. This addresses the prior bounded stale-login probe; code and tests remain to be implemented.
2. **R2 resolved.** Plan line 15 uses one `shouldRunTicker`/`syncTicker` rule in both `startRoute` and `store.subscribe`, the two current owners (`app.js:187–195,322–340`), while membership pollers retain pause/hidden/online flags. Plan line 33 replaces the lifecycle harness's no-op intervals with tracked deterministic ticks and tests Account 429 recovery on both aliases across Pause, visibility, network and route leave. The separate key-expiry timer remains independently covered.
3. **R3 resolved.** Plan line 25 expressly limits recoloring to the two identical dark token blocks and forbids edits to base light palette values. Lines 34–37 require dark contrast/token checks, explicit-light override and browser checks without treating light recoloring as in scope.
4. **README note resolved.** Plan line 37 names `README.md`'s “Using the console (people)” screen list and the exact route/account content to update.

The rest of the plan still preserves legacy Board filters and `#/me`, avoids anonymous private API calls, composes Account without replacing live forms, and retains the 420 KiB total/40 KiB per-file gates. No new blocker appeared in this bounded second pass. Source remains the dirty worktree reviewed above; the revised artifact is a plan, so future tests and browser checks are requirements, not evidence of working behavior.

The `/plan-eng-review` startup helper again exceeded the five-second bound; this is a degraded, substantive review. Run `/gstack-upgrade` to repair the helper. No outside reviewer, global gstack review log, telemetry, code/plan edit, branch, commit or push is claimed. The parent-selected model remains unverified from this session.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
| --- | --- | --- | --- | --- | --- |
| Eng review, round 2 | `/plan-eng-review` | Revised T243 plan and R1–R3 | 2 in this log | APPROVE; degraded helper workflow | R1–R3 resolved; README note resolved; 0 new required findings |
| Outside review | Explicit no-delegation instruction | Additional challenge | 0 | SKIPPED | No external or cross-model coverage claimed |

**OUTSIDE COVERAGE:** skipped by reviewer scope; no additional reviewer launched.

**VERDICT:** APPROVE — revised T243 plan is ready for implementation under its stated gates. This does not certify implementation or execution of planned tests.

NO UNRESOLVED DECISIONS
