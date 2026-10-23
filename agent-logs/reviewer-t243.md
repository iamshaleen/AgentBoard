# T243 independent finished-work review

**Verdict: CHANGES REQUIRED — 3 required findings.** No fixes applied. Browser acceptance is separately owned by the parent.

Date: 2026-10-22. Worktree: `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/figma-wireframes-agentboard-636ff3`. HEAD: `812c0f3`, branch `claude/figma-wireframes-agentboard-636ff3`.

## Required findings

### R1. [P2] Preserve child cancellation signals in the shared ticker wrapper

**Location:** `src/agentboard/ui/static/app.js:438`. Confidence: 10/10.

The new `makeCtx` wrapper accepts only `fn` and always registers against the route signal. It silently discards the second signal supplied by existing consumers. Board/Shopping abort their previous `renderAbort` before each render (`views/board.js:265–267`) and register each replacement list against that signal (`:304`); these aborted registrations now survive until navigation. Every sort or successful refresh retains another list of detached table/card countdown nodes and runs them every second. Queue also passes its rotation render signal to progress and countdown registrations (`views/queue.js:262–275`, `components/countdown.js:22`), so its former render lifetime is lost too.

**Reproduction:** Used the repository's real `app-harness.mjs`, production app, API, ticker and mounts, with its synthetic fetch/DOM services. Loaded the app in memory with absolute import URLs and an appended `export { ticker }` for observation; no on-disk source or test was changed. Sign in with a synthetic key, navigate to Board, record `ticker.size`, then dispatch four `change` events on `#f-sort` alternating `next`/`title`. Repeat on Shopping. Actual current-source callback counts:

```text
#/board:           [2, 3, 4, 5, 6]
#/trends/shopping: [2, 3, 4, 5, 6]
after #/about:     0
```

A separate timer-driven reproduction grew Board callbacks from 2 to 10 across four 61-second advances and failed the bounded-registration assertion (Node exit 1). The minimized sort replay above isolates the issue without request timing. An in-memory control changing only the wrapper to forward the supplied child signal kept both sequences `[2, 2, 2, 2, 2]` (exit 0). This control establishes causality; it is not a shipped repair.

**Required change:** Honor the caller's narrower signal while retaining route ownership, so either render cleanup or route cleanup unregisters the callback. Add real-app regression coverage for repeated Board/Shopping rerenders and Queue rotation refreshes, asserting callback count stays bounded and old detached nodes stop receiving ticks. Existing tests only count interval handles; one interval can hide arbitrarily many leaked callbacks.

**Attribution:** Introduced by the T243 `makeCtx` ticker wrapper, absent from the coder's before-snapshot. The consumers and their cancellation contracts predate T243.

### R2. [P2] Do not treat ordinary navigation as replacement of the session being globally signed out

**Location:** `src/agentboard/ui/static/app.js:330–331`, with navigation invalidation at `:371`. Confidence: 10/10.

`signOutEverywhere` snapshots `authGeneration`, but every `startRoute` increments that generation even when the same credential remains active. If the person leaves Account before a successful `/v1/auth/logout {all:true}` returns, `currentSession()` becomes false and the success returns cancellation instead of clearing the session. The server has ended that session, while the tab keeps its signed-in header, credential and remembered storage until a later authenticated request happens to return 401. A static About/Help page can retain that false state indefinitely.

**Reproduction and replay:** In the existing harness's `t243-signout-everywhere` fixture, email-login with Remember enabled, open Account, click Sign out everywhere and hold its response, navigate to `#/about` without another login or sign-out, then resolve the held logout with 200 `{}`. The production app stays signed in:

```json
{"route":"#/about","signedInAfterSuccessfulGlobalLogout":true,"rememberedCredentialRetained":true}
```

The assertion that the same revoked session clears fails with `true !== false` (Node exit 1). Reproduced twice in fresh processes, with the replay also checking remembered storage. The second reproduction uses the production app imported directly; only the fixture's action sequence was changed in memory. No production code instrumentation is needed for this finding.

**Required change:** Tie this post-await guard to actual credential/session replacement, rather than a generation invalidated by navigation. Clear the same revoked credential after success while continuing to leave a genuinely newer session untouched. Add the navigation-without-replacement case beside the existing newer-session test in `tests/test_ui_js/app-lifecycle.test.mjs` / `app-harness.mjs`. Existing `t243-signout-everywhere` covers replacement by a new key but misses this case.

**Attribution:** Introduced by T243's new generation check. Before T243, successful global logout cleared the local session after its await. This is a frontend state/cleanup defect, not evidence that the server accepts revoked credentials.

### R3. [P2] Dark enabled controls fail the approved normal-text contrast requirement

**Location:** dark `--thumb` declarations in `src/agentboard/ui/static/styles.css:37` and `:54`; consuming normal-button rule at `:162`. Confidence: 10/10.

Both dark blocks set `--text: #fafafa` and `--thumb: #808080`. `.btn` uses those as foreground/background, at 0.875rem / weight 500. Their WCAG contrast is **3.7838:1**, below the approved **4.5:1** for normal text. Parent browser QA independently observed computed `rgb(250,250,250)` over `rgb(128,128,128)` on enabled Pause updates, Show key and Change password controls. I confirmed the CSS wiring and independently calculated the ratio; I did not run a browser.

The same source pairing also styles selected membership filters (`.segmented .radio:has(input:checked)`, `:183`) and selected auth tabs (`.tab[aria-selected="true"]`, `:372`). The later Figma stylesheet changes normal-button border/font but does not replace this background. Primary/quiet/hover rules differ; they do not repair enabled normal buttons at rest.

**Required change:** Correct the pair in both dark blocks, preserve base Light, and add the actual `text`/`thumb` combination to `TestThemeTokens.test_t243_dark_text_controls_focus_and_semantic_pairs_have_contrast`. Its current matrix tests text on bg/surface/surface-2 but omits thumb, which explains the passing gate. Parent's suggested dark `--thumb: #666666` gives **5.5011:1** with `#fafafa` and **3.2887:1** against `--track: #111111`; it is a viable candidate for the named text/track pairs. Recheck final computed normal/selected control states in the parent's browser QA. These measurements do not assert a 3:1 boundary against every other surface.

**Attribution:** This is an unmet T243 dark accessibility acceptance condition in the palette values T243 owns. The preceding dirty dark palette also had an inadequate analogous pairing; this review does not claim T243 originated that older contrast problem. No light redesign is required.

## Scope and plan reconciliation

Read `AGENTS.md`, the complete revised `docs/PLAN_T243_public_landing_account_dark.md`, the latest **Round 2 APPROVE** in `agent-logs/plan-reviewer-t243.md`, and `agent-logs/coder-t243-core.md`. The approval is for the plan only.

| Approved area | Current-source evidence / outcome |
| --- | --- |
| Root Landing, embedded auth, standalone gates | `lib/route.js:62–66`, `app.js:396–403`, `views/landing.js`, `views/signin.js:342–445`; dedicated public/view/lifecycle cases pass. |
| Canonical Board and sanitized legacy filters | `app.js:379–380`, route allow-list/builders and route tests; legacy migration retains only sanitized filters through login. Operational Board-return callers in Find/Queue/Me/Notfound/Mail were inspected. |
| Public Trends/About and logout privacy | `views/trends.js:36–52` returns before private loaders/pollers; About is static. Signed-out/verifying category tests and real-app no-private-call/logout cases pass. |
| Unified Account, both aliases and credential kinds | `app.js:412`, sibling membership composition in `views/account.js:75–85`, Me embedded/lifetime support; profile/membership error isolation, forms, key lifetime, filters/pages/details/webhook and late-response tests pass. Global sign-out navigation cleanup needs R2. |
| Auth-attempt ownership | Read app attempt begin/invalidate/enter/passwordAuth/boot/mail and API auth-loss guards directly. Deferred success/failure/replacement/sign-out/restore/mail tests pass. No additional credential replacement defect found. |
| Shared ticker policy | One visible/hidden/paused policy is used on routing and store events (`app.js:189–205,390`); Account and Me 429/Pause/network/visibility tests pass. Registration ownership needs R1. |
| Dark-only palette/layout | Both dark blocks match; base Light root is byte-identical to before-snapshot. Static neutral/semantic/focus checks pass; actual normal/selected control pairing needs R3. Browser reflow, zoom, keyboard and computed states remain parent's work. |
| Documentation and boundaries | README/UI/UI_SPEC/INDEX reflect public routes, canonical Board and Account composition. No backend/API/auth-policy edits are attributable to this review. No branch/commit/push/deploy. |

## Exploratory QA and Verification Results

Functional-only scope: synthetic DOM/storage/fetch and deterministic timers in repository-native Node fixtures, plus read-only pytest static checks. No server was launched, no real account/network mutations were performed, and no browser acceptance is claimed.

Executed on current source:

```text
node --test tests/test_ui_js/public-core.test.mjs tests/test_ui_js/account-composition.test.mjs tests/test_ui_js/account-views.test.mjs tests/test_ui_js/app-lifecycle.test.mjs tests/test_ui_js/api.test.mjs tests/test_ui_js/route.test.mjs tests/test_ui_js/me-fill.test.mjs
103 passed; 0 failed/cancelled/skipped

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_ui_static_lint.py --noconftest -p no:cacheprovider -q
91 passed in 0.11s

git diff --check
passed
```

The passing tests do not override the three supported findings. Additional reviewer probes above deliberately expose uncovered contracts; no permanent tests or fixes were added. Coder's reported full 310-JS/172-pytest results were read but not independently rerun or counted as this review's execution.

Static tree: **411,136 bytes**, within 430,080 total; static per-file/security/mutation gates passed. No test/budget relaxation was found in the inspected T243 snapshot diffs: Account assertions were scoped to the profile grid because added membership prose/radios legitimately broaden the page; route/nav expectations changed to the approved contract. The gstack gate helper/persistence pipeline was not run; this is direct diff inspection, not a claimed machine gate receipt.

Review snapshot SHA-256 prefixes:

```text
d16923ce1dea6c71  src/agentboard/ui/static/app.js
56469497ade4b6d6  src/agentboard/ui/static/styles.css
2c2f2b88110cc351  tests/test_ui_js/app-harness.mjs
890919556edf1fb9  tests/test_ui_js/app-lifecycle.test.mjs
ba549f336bc7e2b3  tests/test_ui_static_lint.py
```

## Process, attribution and limitations

- Delegated finished-work reviewer, not orchestrator. Model: Codex, GPT-6 family per system; this session cannot independently verify an exact Sol runtime selection. No other agents were launched or messaged; no outside/independent specialist pass is claimed.
- Used installed gstack `/review` (`/Users/shaleen/.agents/skills/gstack/review/SKILL.md`) with its checklist, plan-completion, exploratory/scope/functional methods and adversarial guidance. Per explicit report-only/no-delegation scope, fixes, specialist dispatch, external reviewer processes, global records and auxiliary report artifacts were omitted. Thus this is a substantive independent review, not certification that the complete gstack helper pipeline converged.
- Bounded preamble: canonical `/Users/shaleen/.Codex/skills/gstack/bin/gstack-skill-start` is missing; the installed `.agents` startup exceeded a five-second subprocess timeout with no protocol status. User was told to run `/gstack-upgrade`; review continued without onboarding/telemetry/global helper claims.
- Graphify skipped as explicitly allowed: all target source/test paths were known from the plan/handoff; no codebase orientation or broad discovery was needed. Direct source and snapshot diffs were authoritative. No graph queries/cache writes/updates were performed. **Graph stale** after this review-log addition; only a graphify-runner may refresh it.
- Compared T243 source/test diffs against `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/t243-core-before-_p79e06t`, and inspected the existing dirty status. Preexisting T238/T241/T242 changes, index/Board/DOM-shim/wireframe work and graph cache were not attributed wholesale to T243 or edited.
- The only requested worktree write is this report, performed with explicit sandbox escalation because the target repo is outside current writable roots. No source/tests/backend/docs edits, permanent probe files, commits or pushes were made by this reviewer. Parent separately owns browser QA; its reported button observation was incorporated with independent source/math confirmation, not represented as this reviewer's browser execution.

**Final disposition:** fix R1–R3, add the focused missing regressions, and obtain re-review of the resulting source. Approval is withheld.


## Round 2 — finished-work re-review, 2026-10-22

**Verdict: APPROVE — R1, R2 and R3 closed on the reviewed source. Zero remaining required findings in this bounded repair review.** This supersedes the first-pass CHANGES REQUIRED disposition for those three findings; the original report remains historical evidence. Final browser CSS acceptance is independently owned by the parent and is not certified by this source/native-test verdict.

Read `agent-logs/fixer-t243.md`, `agent-logs/qa-t243.md`, and the full actual five-file repair diff against `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/t243-fixer-before-h502811w`. Rechecked the real Board/Shopping/Queue/countdown callers and shared ticker implementation, rather than accepting the fixer log as proof. HEAD remains `812c0f3` on the same dirty branch. No unrelated implementation changes were brought into this review.

### R1 closed: child and route ticker cancellation

`app.js:439–451` now accepts `childSignal`, rejects an already-aborted route or child, unregisters when either signal aborts, removes listeners from both owners on explicit/abort cleanup, and returns idempotent cleanup. Its callback also checks both signals before invoking the caller, so a callback already copied into the shared tick snapshot becomes inert after either owner aborts.

The actual narrower caller signals remain intact: Board/Shopping abort `renderAbort` on every list render (`views/board.js:265–267`) and pass the replacement signal at `:304`; Queue aborts/replaces its rotation controller (`views/queue.js:240–244`) and passes it to progress/countdown updates (`:262–275`, `components/countdown.js:22`). The wrapper now honors these lifetimes as well as the route lifetime.

Independently reran `t243-r1-board`, `t243-r1-shopping`, and `t243-r1-queue`: all pass. Inspected the regression implementation in `app-harness.mjs:101–179`: it exposes the real app closure only in memory, observes the real callback-set size and executions, performs four Board/Shopping sorts plus four scheduled/manual refresh cycles, exercises Queue rotation refreshes, and instruments detached countdown/progress nodes to reject further writes. It asserts callback count stays at entry baseline and falls to zero on leave. It additionally proves already-aborted child rejection, immediate child cancellation, route-only cleanup, route cleanup with a still-live child, repeated explicit cleanup, and rejection through an obsolete route context. This closes the original callback leak, beyond merely counting interval handles.

### R2 closed: successful global logout follows the same credential across navigation

`app.js:329–340` now captures the bearer and checks that the same non-null credential is current after success/failure. It no longer uses the view-invalidated `authGeneration` for this action. Ordinary About/Help navigation therefore cannot suppress clearing the successfully revoked credential; a distinct replacement credential remains protected. Auth-attempt generation guards elsewhere were not changed by the repair.

Independently reran both navigation cases: a remembered session's held logout-all succeeds after navigation to About or Help; each test verifies signed-in UI and remembered storage clear, the destination hash remains, and a five-minute advance performs no later private work. Reran both replacement cases: the existing newer-key test and the new distinct remembered email-session test preserve the newer session; the latter also verifies the replacement bearer on subsequent Account requests. All four pass. Real production app imports are used for these scenarios, with synthetic fetch responses.

### R3 closed: consumed dark control pair meets contrast; Light unchanged

The complete source repair in `styles.css` consists of replacing `--thumb: #808080` with `#666666` in both dark blocks (`:37`, `:54`). Normal `.btn`, selected membership radio, and selected auth tab still consume the `--text`/`--thumb` pair (`:162`, `:183`, `:372`). The Figma normal-button rule does not override that pair.

Independent calculation: `#fafafa` on `#666666` = **5.501080:1**, meeting 4.5:1 for normal text; `#666666` against track `#111111` = **3.288680:1**, meeting the named 3:1 track requirement. The entire base Light `:root` block is byte-identical both to the pre-fix snapshot and to the pre-T243 snapshot. Both dark blocks remain identical and explicit Light remains excluded from system-dark selection.

All ten `TestThemeTokens` cases pass, including the extended text/thumb and thumb/track matrix plus the three parameterized tests that extract the foreground/background references actually consumed by normal buttons, selected membership filters, and selected auth tabs. The former omitted pair is now covered. These are source/token checks; no final browser-computed result is inferred from them.

### Independently executed round-2 checks

```text
node --test --test-name-pattern='t243-r1|t243-signout-everywhere|t243-ticker-' tests/test_ui_js/app-lifecycle.test.mjs
9 passed; 0 failed/cancelled/skipped; exit 0

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_ui_static_lint.py::TestThemeTokens --noconftest -p no:cacheprovider -q
10 passed in 0.02s; exit 0

git diff --check
passed; exit 0
```

The two existing Account/Me 429/Pause/visibility/network scenarios are included in the nine lifecycle passes, checking the ticker wrapper repair preserves the intended action countdown policy. The fixer's full-suite **316 JS / 175 pytest** results were read as supplied evidence, not independently rerun or counted as this review's execution. No test or budget gate was weakened in the five-file repair diff.

Reviewed SHA-256 prefixes, verified unchanged immediately before this append:

```text
a6c50e8a14ab03ba  src/agentboard/ui/static/app.js
d467879d74ef2887  src/agentboard/ui/static/styles.css
b162d904a57fea92  tests/test_ui_js/app-harness.mjs
5a939b83c9548303  tests/test_ui_js/app-lifecycle.test.mjs
35bcd20766349efb  tests/test_ui_static_lint.py
```

Process/limits: applied installed gstack `/review` to the three concrete remaining findings, retaining the first pass's read-only/no-delegation scope. The bounded startup helper again timed out after five seconds with no protocol status; `/gstack-upgrade` remains needed. No global helper pipeline or external/specialist review completion is claimed. Graphify orientation was unnecessary at these known paths and no graph writes occurred. Model identity remains as disclosed in the first pass. Only this existing review log was appended, using explicit sandbox escalation; no source/test/backend edits, branches, commits or pushes. **Graph stale** after the log append; refresh remains with the designated runner. Parent is rechecking final browser CSS; system-dark/forced-colors/native-zoom limits recorded in `qa-t243.md` remain separate from this bounded source review.

**Final round-2 disposition: APPROVE. R1–R3 are resolved; no new required change found within the requested repair scope.**
