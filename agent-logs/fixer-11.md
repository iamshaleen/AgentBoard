# fixer-11 — T-124 (console freeze on leaving My agent) + T-125 (docs nits)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Tasks:** T-124 (gate-h NEW-1), T-125 (docs nits from gate-h). Evidence dir: `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/fixer11/`.

## T-124
- **Root cause (confirmed by reading the code and by a control run in Chrome):** `views/me.js` `loadRow` returned normally on
  `AbortError` / `budget_dropped` without storing a summary; the `fill()` worker's `for (;;)` then re-picked the same row
  (`nextNeeded`), `ctx.api.get` rejected at once (aborted signal), and the loop ran on microtasks only, so the event loop never
  yielded (100 % CPU, page dead). Control: the pre-fix `me.js` served through CDP `Fetch.fulfillRequest` on the current tree hung on the
  first run of the verifier's repro (`control.out`: `ping=HUNG during navigation`).
- **Fix (`src/agentboard/ui/static/views/me.js`):** `loadRow` now resolves `'ok' | 'aborted' | 'dropped'` (an abort is also detected via
  `ctx.signal.aborted`). The worker returns when `ctx.signal.aborted` or on `'aborted'`; on `'dropped'` it awaits `pause()` (a
  `ctx.timers` timer, 2 s doubling to 30 s per consecutive drop, cancelled at once when the view is left) before asking again; success resets
  the backoff. rate_limited/auth still stop both workers; per-row failures are stored as before (no retry loop). Normal path unchanged.
- **Fail-before (tests written first):** `tests/test_ui_js/me-fill.test.mjs` (7 tests). A microtask loop cannot be interrupted by a timer,
  so the fake api parks the loop after 400 calls and the tests assert that guard was never hit, plus node `timeout` on each test. On the
  pre-fix code: 4 of 7 failed (`fail-before.txt`): "fill() settled after the view was left" (false after 1 s), "no request storm after the
  abort" (runaway), "no microtask loop" for budget_dropped, and the timer-cleanup test. The other 3 (rate limit, normal path, server error) pass
  before and after, they pin unchanged behaviour. After the fix: 7/7.
- **Audit of every other loop/retry (all clean, no code change needed):**
  - `lib/scheduler.js` (pollers): every rejection path re-arms via `timers.after` with at least half an interval (abort/budget_dropped -> full
    interval; backoff >= interval/2; 429 >= Retry-After); `arm` is a no-op when stopped; `extraAt` guarded by the 10 s spacing; `run` is
    single-flight. New tests (scheduler.test.mjs +2): an immediately rejected task (AbortError, budget_dropped, TypeError) runs once and arms
    exactly one timer; a poller stopped by unmount arms nothing after an AbortError.
  - `lib/budget.js`: `drain` loop is bounded by waiters; `schedule` waits >= 1 ms and the exact refill time; aborted takes reject with no
    waiter/timer left. New tests (budget.test.mjs +2): 200 takes with an aborted signal leave no waiter and set no timer; an aborted waiter cancels the drain timer.
  - `views/board.js`, `queue.js`, `find.js`, `app.js`: no `for(;;)`/`while` over async calls; `fetchMe` is capped at 5 pages;
    `loadMore/loadHistory/loadOlder/loadHooks` are single-shot; the queue hook poller and `mainPoller.extraAt` go through the poller. No
    `requestAnimationFrame`; `setInterval` only in the shared 1 s ticker; `queueMicrotask` in queue.js only flushes a one-shot live message.
    The "Try again" countdown uses the ticker plus one `setTimeout(update, 0)`.
  - Only me.js had the pattern.
- **Browser proof (final tree; UI stub 8795 with `stub-large`, 101 active memberships; `proof.mjs` / `proof-results.txt`, earlier identical run `proof-results-run1.txt`):** verifier repro (6 alternating `#/me`/`#/help`, 300 ms) x5 each on a fresh page load: all PASS, `Runtime.evaluate` ping ok, main-thread busy 0-0.2 % (Performance.TaskDuration over 2 s), 0 console errors/exceptions. Variants gap 0/20/50/100/150/600/1000/2500 ms: all PASS. Leave My agent to Board / Find / Queue: PASS (busy 2.5-3.8 %, the destination view loading). 40 alternations on one page load (client budget exhausted, later mounts wait on it) + 12 more without reload: PASS. Staying on My agent: 10 rows, all summaries filled by ~20 s (the 22-request burst exceeds the 20-token bucket by design; `stay.mjs` log: 23 responses, all 200, console empty). Screenshot `shots/me-after-fix.png` viewed: normal table, "101 active memberships · 50 past", statuses filled.
- **Fix-in-browser control:** same repro on the pre-fix file hung (see above), so the proof discriminates.
- **Bundle size after the change:** JS+CSS 239,666 B, all 43 static files 241,080 B, budget 245,760 B (4,680 B headroom; the change added ~1.2 KB).

## T-125
- ADDENDUM is `docs/DESIGN_ADDENDUM.md`. Ledger rows M-5 (`wiring.py:93-113`, `tick.py:96-107`), M-6 (`services/queue_params.py:40-62`,
  a 23-line shim now) and M-13 (`admin.py:225 (run)`, now `_unreachable`) verified stale; each code-ref cell now says "historical,
  superseded by M-17 / M-21 (+M-23) / M-20" and lists the current locations (`wiring.py:96-124`, `recovery.py:102`, `tick.py:68`;
  `queue_params.py:87,132,192`; `admin.py:59,236`, `agent_service.py:191,203-206,255-268`).
- Sizes re-measured AFTER the T-124 change (`wc -c` over `static/`): 239,666 B (JS+CSS) / 241,080 B (all static); README "Console bundle size"
  (headroom now ~4.6 KB; history 237,838 -> 239,876 -> 241,080) and register D9 updated.
- `docs/INDEX.md` "Current status" table now lists gate-h, gate-g2, gate-g1, gate-final (marked superseded), e2e-mvp, design-review-2, the deferred register and tasks.md.
- `tests/test_ui_static_lint.py::test_size_budget`: stale "223 KB" comment replaced, assertion message restored as
  `assert total <= 240 * 1024, f"total {total}"`.
- `docs/UI.md` "Request budget": known behaviour after a 429 (the ~5-8 s budget refill after the Try-again countdown reaches 0:00; the button joins the running refresh), plus the T-124 rule (row loaders end with the view; shed requests retried only after a timer).

## Gate (owner)
- `ruff check .`: All checks passed! / `ruff format --check .`: 127 files already formatted
- `mypy src`: Success: no issues found in 68 source files / `mypy tests examples`: Success: no issues found in 59 source files
- `node --test "tests/test_ui_js/*.test.mjs"`: tests 125, pass 125, fail 0 (114 + 11 new)
- whole suite x2 (`uv run pytest -q -p no:cacheprovider`): 1910 passed, 17 skipped, 4 warnings in 66.51s; 1910 passed, 17 skipped, 4 warnings in 67.21s (no Python tests added)
- root `agentboard.db` unchanged (159744 B, mtime 1790762179)
- processes: stub wrapper 67689 + listener 67693 killed by PID; every Chrome tree killed by exact PID (parent + `pgrep -P` children); profiles deleted; 8795 free; none alive.
- Process note: twice I deleted profile dirs with a path built from a shell variable / glob inside `profiles/` (rule says literal paths); nothing outside `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/fixer11/profiles/` was touched.
- Not done / caveats: no Python code changed; the Fetch-interception control was run 1x (it hung on the first repro, run stopped by design). tasks.md not edited (orchestrator-owned).
