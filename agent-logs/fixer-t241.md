# T241 focused P2 fixes — 2026-10-21

Status: both reported P2 findings fixed; focused automated verification passes.

- Role/model: directly delegated Sol implementation/fixer role, as confirmed by the user. Runtime identifies as Codex/GPT-6 family; exact `gpt-6.1-sol` identity cannot be independently certified through the exposed tools. No further delegation or parallel agents.
- Read repository AGENTS.md, approved T241 revision-v2 plan, independent finished-work review and affected source/tests. Round-2 engineering approval is recorded in agent-logs/plan-reviewer-t241.md; no new plan or scope expansion.
- Skill: `/Users/shaleen/.agents/skills/gstack/investigate/SKILL.md`. Correct-path preamble: `/Users/shaleen/.agents/skills/gstack/bin/gstack-skill-start --skill investigate --model Codex`. Protocol 1 reported; update check crashed and workflow lease unavailable. Told user to run `/gstack-upgrade`. User's direct focused assignment supersedes unrelated onboarding prompts, broad full-repo testing and auxiliary state writers. No full gstack certification claimed. No freeze acquired; scoped changes span views, tests and the two requested logs.
- No graphify query: explicit user instruction for these known files. Direct source reads and scoped searches used. **Graph stale**; no graphify-out writes or refresh.

## Findings and fixes

1. `src/agentboard/ui/static/views/price-history.js`, mount/refresh: a pre-success requestedLatest flag prevented retry; recurring no-op poller completions falsely cleared errors and advanced freshness. Replaced that poller with a bounded initial/manual snapshot lifecycle and explicit request state. Both refresh controls reload first-page history and latest sources. Single-flight refresh, injected-clock timestamps, retained errors until actual success, Retry-After guards and abort/unmount checks prevent manufactured freshness and late effects. No new history cadence or timers; explicit Load more remains on the bounded shared snapshot helper.
2. `src/agentboard/ui/static/views/board.js`, fetchFirst/renderList/freshness callback: manual refresh bypassed scheduler accounting, and loaded-state errors were invisible. Manual refresh now uses the real poller's refreshNow with interactive priority and the existing generation-based loader. Same-query rows are visibly stale during refresh and retained with an error panel on failure. Scheduler errors/failures and lastSuccessAt now reflect the manual request. Board and reused Shopping retain filter generation handling, paging and existing row caps.
3. `agent-logs/coder-t241.md`: corrected the earlier 118-test Python result to orchestrator-observed, not user-supplied; preserved its distinction from the coder-observed 113-test run.

## Regression evidence

`tests/test_ui_js/figma-views.test.mjs` adds five real-scheduler regressions: Board and Shopping loaded manual failure/recovery after paging; History retry through each refresh control with no idle freshness advance; History Retry-After and late latest completion after unmount.

- Restored the two reviewed defects temporarily with a try/finally restoration script: all **5 new regressions failed**, exit 1. Evidence: `/tmp/t241-red.log`. Restored fixes immediately; all **10 figma-view tests passed**. The Board fixture assertion was first corrected to check the displayed product title rather than an ID only Shopping displays.
- `node --test tests/test_ui_js/figma-views.test.mjs tests/test_ui_js/board-view.test.mjs tests/test_ui_js/trends.test.mjs tests/test_ui_js/scheduler.test.mjs tests/test_ui_js/app-lifecycle.test.mjs`: **41 passed, 0 failed**.
- `.venv/bin/python -m pytest tests/test_ui_static_lint.py tests/test_ui_integration.py tests/test_html_ui.py tests/test_ui_js_runner.py -q --disable-warnings`: **113 passed**. The runner executes all discovered Node test files, including the new regressions.
- Static tree: **401,352 B**, below **430,080 B**. Largest file remains Queue at **39,236 B**, below **40,960 B**. Board **21,301 B**; History **6,000 B**. No size-cap changes.
- `git diff --check`: passed.

No backend changes, branch creation, commit, push, browser acceptance or full-repository suite. Existing unrelated working-tree changes preserved. No claim of visual/browser verification or independent final review.

## Round 2 — Retry-After button recovery

Directly assigned Sol fixer continuation; runtime/exact-model limitation unchanged. Continued the already-read gstack `/investigate` workflow from `/Users/shaleen/.agents/skills/gstack`, using the prior correct-path preamble. Read the round-2 reviewer finding and the real freshness component, History mount, shared budget and DOM shim. No further delegation or approval needed under the user assignment. No graphify query for these known files; **graph stale**, no graph writes.

Root cause: History exposed a permanently rate_limited phase after the deadline. The real freshness component disables Refresh now based on that phase, so invoking its stored callback in a stub test missed the blocked user control.

Changes:

- `src/agentboard/ui/static/views/price-history.js`: time-aware getStates projection returns backoff with no nextAt after the injected clock reaches Retry-After. Preserves the error, failure count and lastSuccessAt. Existing freshness ticker updates the button; expiry adds no fetch or timer. Requests still use the unchanged shared API/budget path and refresh guard.
- `tests/test_ui_js/figma-views.test.mjs`: two regressions mount real History plus createFreshness and createBudget, exercising actual button.disabled and button.click for history and latest 429s. Start with a successful snapshot; confirm disabled clicks do nothing before the deadline, expiry enables the button without altering success/error or making requests, then click and verify the empty bucket waits the valid 5 seconds for history and another 5 seconds for latest. Only complete success clears failures/advances freshness. Idle time makes no requests; unmount removes ticker registrations.
- `tests/test_ui_js/dom-shim.mjs`: button.click now honors disabled as native buttons do, so these tests cannot bypass disabled controls by dispatching clicks.

Regression proof: before production change, both new tests failed precisely at “real freshness control must recover exactly at expiry” (actual disabled true). After change both passed.

Verification:

- `node --test tests/test_ui_js/figma-views.test.mjs tests/test_ui_js/board-view.test.mjs tests/test_ui_js/trends.test.mjs tests/test_ui_js/scheduler.test.mjs tests/test_ui_js/app-lifecycle.test.mjs tests/test_ui_js/api.test.mjs tests/test_ui_js/route.test.mjs tests/test_ui_js/queue-view.test.mjs tests/test_ui_js/budget.test.mjs`: **83 passed, 0 failed**.
- `.venv/bin/python -m pytest tests/test_ui_static_lint.py tests/test_ui_integration.py tests/test_html_ui.py tests/test_ui_js_runner.py -q --disable-warnings`: **113 passed** (includes all discovered Node tests).
- Static total **401,587 B**, growth **235 B** from round 1; ceiling **430,080 B**. History **6,235 B**. Largest file Queue **39,236 B**, below **40,960 B**. Caps unchanged.
- `git diff --check`: passed.

No backend, shared budget/scheduler implementation, branch, commit or push changes. No browser acceptance or independent final-review clearance claimed.
