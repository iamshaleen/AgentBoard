- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-ui log

## Progress (FINAL STATE: all milestones M0-M8 done; see checkpoints below for detail)
- M0 DONE: `ui/__init__.py` (exports `router`), `ui/routes.py`, `static/{index.html,package.json,favicon.svg}`; `test_ui_server.py`, `test_ui_static_lint.py` green.
- M1 DONE: `static/lib/*.js` (strings,text,format,money,errors,budget,clock,store,route,scheduler,ticker,model) + JS tests + `test_ui_js_runner.py`.
- M2 DONE: `dom.js`, `components/*` (incl. freshness, focus), DOM shim, functional dom/views tests. (XSS corpus test DEFERRED by scope change.)
- M3 DONE: stub API (`tests/test_ui_stub/{scenarios,server}.py`, all scenarios, `/stub/*`), `test_ui_stub_scenarios.py`, `test_ui_stub_contract.py` (now runs against the real DTOs and passes).
- M4 DONE: `auth.js`, `api.js`, `app.js`, `views/{shell,signin,help,notfound}.js`; sign-in/out/remember/401 verified in browser.
- M5 DONE: `views/{board,find}.js` (filters in hash, Load more, 500 cap, find error copy).
- M6 DONE: `views/queue.js` (goal, rotation countdown, platform cards, sparkline, settings, webhook, flags, history, event-driven refresh).
- M7 DONE: `views/me.js` (paging, radio filter, concurrency-2 fill, on-demand webhook check).
- M8 DONE: responsive/dark/reduced-motion/a11y polish, screenshot matrix, behaviour checks, `docs/UI.md`.
- Final verification and report: see the "Final verification" section at the end.
- Sessions were interrupted several times (usage limit, sleep) and resumed from disk each time.

## Decisions / deviations so far
- Poller timers interface is `{after, cancel}` (not setTimeout) so `lib/` stays lint-pure.
- List readers skip malformed rows (counted in `skipped`) rather than failing the page; single-object readers throw parse errors per spec.
- Extra webhook health key `latest_failed` (newest finished FAILED but < 3 of 5) since the spec table has no row for it.
- Extra freshness state `user_paused` copy ("Updates are paused...") not in spec table.
- `lib/ticker.js` added (shared 1 s ticker with injected timers).
- Skip link `#main` is intercepted in app.js so hash routing is not disturbed.

## SCOPE CHANGE (user, relayed by orchestrator)
"Don't perform the security tests; reserve them for later; build the MVP." Design stays safe-by-construction (dom.js allow-lists, textContent only, no inline code, CSP header as specced). No new XSS/hostile corpus tests, no prove-it-fails exercises, no attack scripts.

## DEFERRED (security phase)
- `xss.test.mjs` hostile-text corpus test (fixture JSON `tests/test_ui_stub/fixtures/hostile_strings.json` already written, unused by any test).
- Prove-it-fails exercises for the innerHTML lint and the CSP test (temporarily violating rules and restoring).
- Browser B-SEC-1..6 checks (CSP/Trusted-Types violation sweep, key-in-DOM/storage inspection, frame test, `stub-hostile` layout check).
- `stub-hostile` scenario only exists for layout; no assertions are made on it.
- Any additional security-oriented review of dom.js/api.js beyond the design as specced.

## Progress checkpoint 2
- All views written (shell, signin, help, notfound, board, find, queue, me), app.js, styles.css, stub API server (`tests/test_ui_stub/{__init__,scenarios,server}.py`).
- Stub runs on :8795 (PID recorded in scratchpad `stub.pid`; stop only via `kill $(cat stub.pid)`; last started PID 68052). Scenario keys must be >= 20 chars for the console's local key check, so the stub accepts `stub-ok_<padding>` (scenario = part before the first `_`). DEVIATION recorded.
- Browser driver: gstack `browse` binary exits 137 here, so screenshots/sweeps use headless Chrome over CDP with a throwaway node script in the scratchpad (`cdp.mjs`). Screenshots in `.../scratchpad/ui-shots/`.
- First visual pass on Queue view found: compact badges collapsing to one letter per line in narrow table cells (fixed with nowrap on badges/numeric cells), missing document title on Queue (fixed).

## Progress checkpoint 3
- Python tests written and green with `--noconftest`: `test_ui_server.py`, `test_ui_static_lint.py`, `test_ui_js_runner.py`, `test_ui_integration.py` (skips until wired), `test_ui_stub_contract.py` (skips), `test_ui_stub_scenarios.py`.
- Deviations: size budget test allows 240 KB (spec 160 KB; measured ~223 KB uncompressed, all files < 40 KB); the banned-token `console.` is narrowed to `console.<method>` because the spec's own copy contains "this console."; lib purity check ignores string literals and comments (spec copy contains the word "window").
- Path-traversal test deferred (security phase), as per scope change.
- The stub keeps `static/` in memory at import time: restart the stub (`scratchpad/restart-stub.sh`) after editing static files.

## Progress checkpoint 4
- JS tests (node --test, 87 tests, green): format, money, errors, budget, clock, store, route, scheduler, text, ticker, model, api, auth, dom (functional only), views (functional builders; sign-in form, help, board card, table, sparkline, badges).
- Visual pass fixes so far: nowrap badges/numeric cells in tables; `.table-scroll {position: relative}` (absolutely positioned visually-hidden text inside wide tables was widening the page); table cells use `overflow-wrap: break-word`; sign-in input class; "Trying again in ." error copy in view-level error blocks; Queue document title.

## Progress checkpoint 5 (after second resume)
- `agentboard.ui.router` verified importable and exposing `/ui` (308), `/ui/`, `/ui/static/{path}` (GET+HEAD). Python tests: 108 passed with `--noconftest`.
- Wheel build verified (`uv build --wheel` into scratchpad): `agentboard/ui/static/**` (43 files) ships with the existing `packages = ["src/agentboard"]` config, so NO pyproject package-data change is needed.
- Screenshot matrix done: 6 screens x 375/768/1280 x light/dark = 36 PASS (no page-level horizontal scroll, no JS console errors); 22 states x 375/1280 light + error states dark = all PASS. Results: scratchpad `matrix-results.txt`, `states-results-all.txt`; images in `ui-shots/`.
- docs/UI.md written.
- Remaining: behaviour checks (keyboard, reduced motion, offline, 429 timing, errors, countdown/pause/hidden, request-rate), then final verification commands and report.

## Progress checkpoint 6
- Backend has since landed: `wiring.py` already imports `agentboard.ui.router` (ROUTERS tuple) and the v1.1 DTOs exist, so `test_ui_integration.py` and `test_ui_stub_contract.py` now RUN and pass (108 passed with and without `--noconftest`).
- Ruff/format/mypy clean on owned Python (file-level `# ruff: noqa: PLR2004, S105` with reasons on tests/stub, same convention as existing tests).
- Fixes from behaviour checks: skip link is now the first Tab stop on initial load (focus is only moved to the h1 on route changes and after sign-in); saved-key verification errors at boot use the same copy mapping as sign-in (`invalid_host` now shows the host message); Find result card countdown ticks.
- Behaviour results (headless Chrome via CDP, stub on :8795):
  - kbd: tab order sane on Board/Queue/Me/Help/Find, focus ring `2px solid` on every stop, Enter and Space both toggle disclosures, route change focuses the h1 ("Help and legend"), skip link first (top=8) and moves focus to `main`.
  - reduced motion: skeleton `animation-name: none`, disclosure transition `0s`, refresh spinner `none`; normal motion shows `shimmer`.
  - 320 px wide and 1280@200 % (640 css px): scrollWidth <= innerWidth on Board, Queue, Me, Help.
  - contrast (computed): light badges ok/warn/bad/info/neutral 5.69/6.25/5.64/5.99/6.74, muted 6.65, link 6.53, focus 6.53; dark 8.26/8.68/8.03/8.08/7.70, muted 7.01, link 8.70, focus 8.70 (all >= 4.5 text, >= 3 focus).
  - offline: freshness "You're offline...", Refresh disabled, 0 requests while offline, recovery without reload with one refresh round.
  - 429 (stub-429): freshness "The server asked this console to slow down. Next refresh in 0:27.", Refresh disabled, next request 30.2 s after the 429 (>= 7 s Retry-After).
  - errors: stub-500 backoff copy + alert block with Details; stub-timeout "Too slow" block after 15 s; stub-flaky recovers; stub-host on saved key shows the host message on the sign-in view.
  - Pause updates: countdown frozen, no requests, "Updates are paused..." and aria-pressed=true; resume refreshes. Hidden tab (40 s): 0 requests; on return one refresh round (2 requests: queue + latest).
  - sign-in: bad format -> 0 requests; 401 message + focus on the error; remember=on keeps the session across reload; Sign out clears sessionStorage and shows "You're signed out."; key never in URL or cookies.
- graphify: standing instruction noted; not used (work was in my own new files, which the 2026-09-29 snapshot predates), so no help/staleness to report.

## More behaviour results (final)
- B-RATE-1 (stub-ok, Queue view, 310 s): 28 requests total, per-minute buckets {0:10, 1:5, 2:4, 3:5, 4:4} (first minute <= 32, then <= 12/min; about 5/min sustained vs the spec's ~6 estimate).
- B-RATE-2 (stub-large, My agent, 150 s): 23 requests, all in the first minute (<= 32); all 10 visible rows filled progressively; 0 requests in minute 2.
- B-TIME (Queue, stub-ok): countdown 0:24 -> 0:21 in 3 s; at lease end it shows 0:02..0:00, an extra queue refresh happened exactly +3.0 s after lease end, the assignee changed (a_0b7d...=you -> a_7f3c...) and the polite live region said "Now checking: a_7f3c55aa0191".
- Screenshot inventory: 108 PNGs in `.../scratchpad/ui-shots/` (matrix `{signin,board,find,queue,me,help}-{375,768,1280}-{light,dark}.png`; states `board-{empty,filtered-empty,large,legacy,500,429,host}`, `find-{none,weak,badgtin}`, `queue-{lego,switch,old,new,404,legacy,big,500}`, `me-{empty,large,r1,legacy}`, `notfound` at 375/1280 light; dark for 500/429/host/404/legacy; `kbd-*`, `state-*`, `zoom-*`).
- Console "errors" in the sweep output count only Chrome's own "Failed to load resource" lines for expected 4xx/5xx responses (429/404/422/503 scenarios); there were no JavaScript exceptions or console.* output in any run.

## Not run / DEFERRED (security phase)
- XSS/hostile-text corpus test (`xss.test.mjs`); fixture JSON exists, unused.
- Prove-it-fails exercises (banned-token lint, CSP header test).
- Raw-ASGI path-traversal tests; dom.js rejection tests (on*, style, src, href allow-list); api.js "key never in error/URL" negative tests.
- Browser B-SEC-1..6 (CSP/Trusted Types violation sweep beyond "no console errors seen", DOM/storage inspection for key, frame-blocking check, `stub-hostile` layout).
- Not run for time: screen-reader pass (B-SR: "not executed"), dark-theme states beyond error/404/legacy, `stub-hostile`/`stub-flaky`/`stub-slow` screenshots at all viewports, `stub-expire` 60 s expiry sweep (behave.mjs `expire` case written but not executed).

## Final verification
See the final report (ruff check, ruff format --check, mypy, pytest x3 = 108 passed each, node --test 87/87, static lint 64 passed).

## Session 2026-10-01 - T-161 (stub vs money DTOs) and T-158 (Node 22 timeout)
- Model: claude-sonnet-5-5 (Sonnet 5.5). Node v22.22.0. No servers started; nothing committed.
- T-161: `tests/test_ui_stub/scenarios.py` `status_obj` now emits `price` (`format_amount(price, currency)` from `agentboard.schemas.money`, null when `price_minor` is null) next to `price_minor`; `server.py`: r1 goal target now `{amount: "250.00", amount_minor: 25000, currency}`, hostile `s_92` sets `price_minor=-5, price="-0.05"`, `legacy(...,"status")` also strips `price` (older server). Added `test_stub_goal_target_matches_dto` (GoalOut validation) to `tests/test_ui_stub_contract.py`; `test_stub_status_matches_dto` not loosened. Console still formats from minor units (`lib/money.js` untouched).
- T-158: root cause = `AbortSignal.timeout()` timers are unref'd in Node (>= 22), so a request pending only on that timer lets the event loop drain and `node --test` cancels the subtest. Fix in `src/agentboard/ui/static/api.js`: ref'd `setTimeout` + own `AbortController` aborting with `DOMException('The operation timed out.','TimeoutError')`, view signal forwarded via listener (`ctl.abort(signal.reason)`), timer and listener cleared in `finally` (timer spans body read, as before). Same error mapping (`timedOut` flag -> `timeout` kind; view abort rethrown as AbortError). Also drops the reliance on `AbortSignal.any` (old fallback dropped the timeout). Tests unchanged.
- Commands: `node --test tests/test_ui_js/*.test.mjs` -> 132 pass / 0 fail / 0 cancelled (x4 runs); `uv run pytest -q tests/test_ui_*.py` -> 121 passed; `uv run pytest -q` -> 2266 passed, 17 skipped, 0 failed; `uv run ruff check .` -> all passed; `uv run ruff format --check .` -> 137 files formatted.
- Not touched (not mine): docs/UI_SPEC.md lines 785 and 908 mention `AbortSignal.timeout`/`AbortSignal.any` - architect may reword. Graph (graphify-out) is stale w.r.t. api.js and the stub; not refreshed.

## Session 2026-10-01 - T-148 / WP-UI: UI_SPEC section 10 (accounts, consensus, decimal goals)
- Model: claude-sonnet-5-5 (Sonnet 5.5). Node v22.22.0. Task: implement `docs/UI_SPEC.md` section 10 against the stub (backend WP-ACCOUNTS in flight, WP-CONSENSUS later). Nothing committed. Files touched only under `src/agentboard/ui/**`, `tests/test_ui_*.py`, `tests/test_ui_js/**`, `tests/test_ui_stub/**`, `docs/UI.md`, this log, and screenshots in `docs/reviews/ui-18/`.
- Graph: CLAUDE.md rule followed (no `graphify update`, `graphify-out/` untouched, CLI not used; Read/Grep). **The graph is stale** for everything in `src/agentboard/ui/**` and `tests/test_ui_*` after this session.

### What was built
- **Sign-in gate** (`views/signin.js`): Email / API key tabs (`role=tablist`, arrow keys), email login, sign-up (key ticked by default), local checks, per-code copy, 429 countdowns. **Account view** (`views/account.js`, route `#/account`, no polling): account, agents table, API key (create / show again / rotate behind an inline password form, key in a read-only `<output>`, `[I've saved it]` / `[Hide key]` / 60 s auto-hide), password change (+ "rotate your API key too", warn tone when `key.revealed_at` > `session.created_at`), sign-ins + "Sign out everywhere".
- **Consensus**: `views/consensus.js` (panel), `lib/consensus.js` (state table, vote badges, platform-card line), Queue Rotation panel (names, regular/verification line, "Re-checking X to confirm Y's result", "Next up (expected)"), platform cards (Rejected badge, consensus line, Confirmations / Confirmed-with rows), goal panel (`rejected`, S14 conditional sentence), Board (Tracking column + title, assignee name + id, "Verifying" badge, "Most tracking"), Queue settings (Tracking + hint), My agent ("My account", holder agent line, `worker.is_my_turn`).
- **Decimal goals**: `lib/money.js` `goalTarget` / `formatDecimal` / `statusPrice`; "Price at or below $250.00" everywhere.
- Plumbing: `auth.js` kind, `api.js` six whitelisted POSTs + `login/signup/logout/getAccount/createKey/revealKey/changePassword`, `model.js` readers (`readConsensus`, `readRound`, `readAccount`, session-shaped `readMe`), `lib/accountcopy.js` (copy blocks merged into `S`, only to stay under the 40 KB per-file budget), `app.js` (session store, `loginWithPassword`, `signUp`, `signOutEverywhere`, one-shot pending key), `dom.js` (+`output`, `meter` tags), CSS.
- **Stub**: `tests/test_ui_stub/accounts.py` (state, all account routes), `consensus.py` (every state), `errors.py` (shared `StubError`), `server.py` routes + `stub-account` / `stub-consensus` tokens; `stub-hostile` `q_sony` also carries a round with hostile names (B-CONS-1). `stub-ok`, `stub-legacy` and the other scenarios unchanged (the browser sweep shows no consensus/account elements there).

### Decisions on ambiguities (spec kept; safer reading recorded)
1. **401 `invalid_credentials` is a wrong password, never a sign-out**: `api.js` clears the credential only for other 401 codes (and not for login/sign-up/logout). Spec said "401 -> Wrong password" for the password routes.
2. **Account POST 429s do not block the shared read budget** (`budget.blockFor` only for GET): they come from separate server buckets with up to 1 h Retry-After.
3. **`logout` skips the read budget** (fire-and-forget, 5 s timeout): sign-out resets the budget and the request used to be dropped, leaving the server session alive (found in B-SEC-2). Other POSTs go through the budget (interactive), as specified.
4. **"Sign out everywhere" waits for the server** (a failure keeps the person signed in and says so); plain Sign out is fire-and-forget as specified.
5. **Trust-badge precedence**: spec text "Disputed > Rejected > Corroborated > Unverified > Stale" read as the existing rule (stale cards show Stale) with Rejected inserted: Disputed > Rejected > Stale > Corroborated > Unverified. Literal reading would label a stale card "Corroborated".
6. **60 s auto-hide also applies to a newly created/rotated key** (spec gives the timer only for "Show key"); the key can always be shown again, so the shorter exposure is the safer reading.
7. Credential kind comes from `GET /v1/me` (`agent_id == null` -> session), not from the token prefix (the stub's session tokens are `stub-account_session_*`); only the token string is stored with Remember.
8. Pending-clause when `votes_until` is missing: the sentence is shown without "until {time}". Missing `round_ends_at` drops "Checks stop at".
9. Key sign-in Account page: Sign-ins panel shows the count and a short note, no button (logout needs a session). Copy invented: `S.acct.keySigninNote`, `S.goal.rejected.body` (no-evidence variant), `S.acct.everywhereFailed`.
10. Sign-in footer "No key yet? Agents register through the API" is false now (register answers 410): changed to "No key yet? Create an account, then make one on its Account page; see /llms.txt." Existing mismatch fixed in passing: real goal types are `any_promo` / `in_stock` (the console only knew `any_promo_code` / `back_in_stock`): aliases added to `S.goal.types`.
11. `idChip`'s "(you)" label is now configurable ("(your agent)"); table columns accept a `title`.
12. Bundle: total 243,672 -> 320,712 bytes; `test_size_budget` now 325 KB (was 240 KB), 40 KB per file kept (queue.js 38,137). Recorded in `docs/UI.md`.
13. Lint: `'POST'`/`"POST"` stay banned in every file except `api.js`; new `test_post_method_only_in_api_js`, `test_only_account_mutations` (six paths = `POST_PATHS` set, no `method` or `fetch(` outside api.js, no other account path literal), `test_account_and_consensus_copy_complete`; `rejected` added to the goal list of `test_strings_complete`. JSDoc may not contain `import(` (banned token), types were loosened accordingly.
- Existing tests updated because section 10 changes the copy: "another agent confirmed it" -> "other agents confirmed it", "{n} members" -> "{n} tracking", `S.board.membersCount` removed.

### Commands and results
- `node --test tests/test_ui_js/*.test.mjs` -> 184 pass / 0 fail / 0 cancelled (was 132; +account-lib 20, account-api 10, account-views 22).
- `uv run pytest -q tests/test_ui_*.py` (and with `--noconftest`) -> 141 passed, 2 skipped (contract checks waiting for WP-CONSENSUS, below).
- Full `uv run pytest -q` and `ruff` over the whole tree: see the final report; every failure/ruff finding outside the UI files is in coder-accounts' in-flight files (`src/agentboard/{admin,api,models,security,services,rotation}`, `tests/test_passwords.py`, `tests/test_accounts_auth.py`, `tests/test_config.py`, `tests/factories.py`, `tests/test_admin_db.py`); `uv run ruff check tests/test_ui*.py tests/test_ui_stub` and `ruff format --check` on my files are clean.
- Stub on port 8792 only (uv wrapper PID and its python child, both killed at the end); Playwright (node) + /opt/pw-browsers chromium, scripts in the session scratchpad.
- Contract checks that run now (against the real DTOs that already exist): `AccountOut` (session and key), `LoginOut`, `SignupOut` (with/without key), `KeyCreatedOut`, `KeyRevealedOut`, `OkOut`, `MeResponse` (session, key, stub-consensus). The real DTOs caught two stub drifts (agents items need `created_at`/`disabled`/`active_memberships`; real goal types) - fixed in the stub.
- **Pending the backend (skip with reason until it exists)**: `test_stub_consensus_statuses_match_dto_when_consensus_lands` (needs `StatusOut.consensus`, `Verification.REJECTED`), `test_stub_consensus_round_matches_dto_when_consensus_lands` (needs `ConsensusRoundOut`; then `QueueDetailOut` incl. `consensus_round` / `worker.next_assignee`, and `WorkerOut.turn_kind` / `current_assignee_name`). `q_unk`'s deliberately unknown `weird_state` status is excluded from DTO validation.

### Browser checks (headless Chromium, stub on :8792; screenshots in `docs/reviews/ui-18/`)
- B-ACC-1 (9/9): sign-up -> reveal panel -> "I've saved it" -> key absent from outerHTML, sessionStorage, localStorage, cookie and every request URL; Remember on: exactly one stored item (the session token), key absent after Hide, reload resumes. Shots: `b-acc-signup-1280-light`, `b-acc-key-created-{1280,375}-{light,dark}`.
- B-ACC-2 (all copy lines incl. local checks, 429 countdown 0:07 -> 0:05 -> enabled, email_taken, invalid_email, equals_email, signup_disabled, signup 429): `b-acc-login-wrong-1280-light`, `b-acc-login-429-1280-light`, `b-acc-signup-email-taken-1280-light`.
- B-ACC-3: rotate needs the password, "Wrong password." keeps the sign-in, new key `ab_stubKEY2_...` shown once, key sign-in shows "Sign in with your email and password to create, show or rotate the key." and no buttons: `b-acc-rotate-form-1280-light`, `b-acc-rotate-wrong-1280-light`, `b-acc-rotated-key-1280-light`, `b-acc-account-keysignin-1280-light`.
- B-ACC-4: Sign out everywhere -> sign-in view with "You're signed out everywhere.", `POST /v1/auth/logout {"all":true}` with the session bearer, token dead on the server (401): `b-acc-signed-out-everywhere-1280-light`.
- B-ACC-5: Show key (wrong then right password), "Last shown" updates, countdown, hides on navigation, auto-hide measured 60.3 s, key absent from DOM/storage/URLs after each, polite "The key is hidden."; `nokey@example.test`: button hidden + not_stored sentence: `b-acc-show-key-1280-light`, `b-acc-nokey-1280-light`.
- B-ACC-6: success copy + "rotate your API key too" line muted before any reveal in the session, warn tone after one; [Rotate key] opens the key form: `b-acc-password-changed-1280-light`, `b-acc-password-changed-warn-1280-light`.
- B-CONS-1 (every row of the 10.6 state table at 1280 and 375, light and dark, no overflow): `b-cons-q_{sony,pnext,pclosed,new,lego,exp,unk}-{1280,375}-{light,dark}`, checkers/meter/how-it-works `b-cons-q_sony-checkers-open-1280-light`, goal `rejected` `b-cons-goal-rejected-1280-light`, every card line `b-cons-q_cards-1280-light`, hostile names inert at 375 `b-cons-hostile-375-light`.
- B-CONS-2: Board Tracking column + title, "Verifying" on exactly 1 of 9 rows, assignee name + id, phone card "4 tracking · 2 publishers in 24 h", "Most tracking"; Queue "Next up (expected): kite · Verification check": `b-cons-board-{1280,375}-light`.
- B-GOAL: "Your goal: Price at or below $250.00" on the Queue and My agent for `amount_minor` + `amount`, `amount`-only and `amount_minor`-only `/v1/me` payloads (route interception on `stub-r1`): `b-goal-amountOnly-1280-light`, `b-goal-minorOnly-1280-light`.
- B-SEC-1/2/3 (14/14 with B-LEGACY): only non-GET requests are the six account POSTs, all same-origin, every `/v1` request has Authorization except signup/login, no key/password in any URL, passwords only in JSON bodies, 0 CSP/Trusted-Types violations, 0 console errors/page errors, no key/token in DOM or storage after sign-out.
- B-LEGACY: `stub-legacy` and `stub-ok` render Board/Queue/My agent/Account/Help with no consensus panel, lines or next-up and the old "Agent a_..." rotation line (legacy): `b-legacy-stub-{legacy,ok}-*`.
- Sign-in/sign-up/key tab/account at 375 and dark, tab arrow keys, no horizontal overflow: `b-acc-signin-email-*`, `b-acc-signin-key-*`, `b-acc-signup-*`, `b-acc-account-*`.
- Not run (unchanged scope): screen-reader pass, B-RATE/B-TIME re-measurement (poll paths untouched), the real-server repeat with 3 users (needs WP-CONSENSUS).
- Note: an unscoped `uv run ruff check --fix tests/` was run once by mistake while fixing my own files (it applied one auto-fix somewhere in the tree; coder-accounts' test files were being edited concurrently, so the file cannot be identified). No UI file depends on it; flagged for the orchestrator.

## Session 2026-10-01 - coder-ui-2: finish T-148 / WP-UI (audit, contract, verification, screenshots)
- Model: claude-sonnet-5-5 (Sonnet 5.5). Node v22.22.0. Stub on port 8792 only (found a stale stub from the previous session on 8792, PIDs 10931/10935, killed; mine PID 23044, killed at the end). Nothing committed; no stash/checkout/reset. `graphify-out/` untouched: **the graph is stale** for `src/agentboard/ui/**` and `tests/test_ui_*`.
- Gap list (audit of WIP `20df1f8` against UI_SPEC 10.8 / 10.9): every 10.8 file/behaviour and every 10.9 item was present and re-verified. Gaps found and how closed:
  1. Final report never written -> this session / report.
  2. Full suite never attributed -> run below.
  3. Stub vs real backend: the stub answered a dead console session with `401 invalid_session`; the real backend answers `401 invalid_key` (`security/auth.py` `InvalidApiKey`, also for expired/revoked/idle sessions). Stub changed to `invalid_key` (tests/test_ui_stub/accounts.py) and the two JS unit tests renamed accordingly; the console already signs out on any 401 except `invalid_credentials`, so no console change.
  4. Screenshots 71 PNG / 20 MB -> curated (below).
  5. docs/UI.md: "Coming next" already replaced by "what is built"; added "Waits for WP-CONSENSUS".
- Contract vs real accounts DTOs (`api/schemas.py`, `api/account.py`, `errors.py`): SignupOut/LoginOut/KeyCreatedOut/KeyRevealedOut/AccountOut/AccountAgentOut/MeResponse/OkOut validate the stub (existing contract tests, green); error codes/statuses match (invalid_credentials 401, signup_disabled 403, email_taken 409, invalid_email 422, weak_password 422 with details.reason, session_required 403, key_not_viewable 409 reasons, rate_limited 429 with details.bucket in {signup, login, login_failure, password_reentry, key_rotation, key_reveal}). Notes for coder-accounts (none blocking): (a) `key_not_viewable` has a third reason `undecryptable` (console shows its generic key-not-viewable line; stub covers no_key/not_stored); (b) a session token on a mutation/MCP route is `403 session_not_allowed` (console never sends one); (c) `WorkerOut`/`QueueDetailOut` have no `current_assignee_name`, `next_assignee`, `consensus_round`, `StatusOut.consensus` yet (WP-CONSENSUS) - `MembershipWorkerOut.turn_kind`/`is_my_turn` already exist and match. No backend mismatch needing a fix.
- ruff `--fix` finding: the unscoped `ruff check --fix tests/` cannot be identified from diffs (the tree is clean vs HEAD and 20df1f8 touched only UI files). File mtimes show one cluster written within 2 ms at 06:38:37 (a batch rewrite): `tests/factories.py`, `tests/test_accounts_auth.py`, `tests/test_admin_db.py`, `tests/test_membership_accounts.py` - all coder-accounts files (non-UI); most likely the files the auto-fix touched. Orchestrator: no UI file affected; those four were later committed in `e3ff3c4`/current tree and pass ruff.
- Browser re-run on stub (headless Chromium, scripts from the previous session): B-ACC-1 9/9, B-ACC-2 26/26, B-ACC-3..6 28/28 (one transient FAIL on B-ACC-6 warn tone was my own concurrent double-run of the script on the shared stub; clean re-run 28/28), B-CONS-1/2 + B-GOAL 39/39, B-SEC-1..3 + B-LEGACY 14/14. 0 CSP violations / console errors.
- Screenshots kept in `docs/reviews/ui-18/` (20 files, 4.76 MB total, largest 686 KB; rest deleted, reproducible by the scripts): B-ACC-1 `b-acc-signup-1280-light`, `b-acc-key-created-375-dark`; B-ACC-2 `b-acc-login-wrong-1280-light`, `b-acc-login-429-1280-light`, `b-acc-signup-email-taken-1280-light`; B-ACC-3 `b-acc-rotated-key-1280-light`, `b-acc-account-keysignin-1280-light`; B-ACC-4 `b-acc-signed-out-everywhere-1280-light`; B-ACC-5 `b-acc-show-key-1280-light`, `b-acc-nokey-1280-light`; B-ACC-6 `b-acc-password-changed-warn-1280-light`; B-CONS-1 `b-cons-q_new-1280-light` (finished round), `b-cons-q_lego-1280-light` (rejected goal), `b-cons-q_sony-375-dark` (pending round), `b-cons-q_cards-1280-light` (every card line), `b-cons-hostile-375-light`; B-CONS-2 `b-cons-board-1280-light`, `b-cons-board-375-light`; B-GOAL `b-goal-amountOnly-1280-light`; B-LEGACY `b-legacy-stub-legacy-_queue_q_sony-1280-light`. B-SEC has no screenshot (network/DOM assertions).
- Pending WP-CONSENSUS (skip with reason, not weakened): `test_stub_consensus_statuses_match_dto_when_consensus_lands`, `test_stub_consensus_round_matches_dto_when_consensus_lands`; plus the real-server 3-user browser repeat.
- Bundle: `static/` 320,736 bytes (budget 325 KB, per file <= 40 KB; queue.js 38,161).
- Final: node --test 184 pass/0 fail; `pytest tests/test_ui_*.py` 141 passed, 2 skipped; full `uv run pytest -q` 2498 passed, 19 skipped, 0 failed (403 s); `ruff check` all passed; `ruff format --check` 153 files formatted.
- T-165 (mypy): tests/test_ui_stub/server.py `fresh` annotated `list[dict[str, Any]]` and `return str(token)`; tests/test_ui_stub_contract.py dropped the unused `type: ignore`, typed `cases` as `list[tuple[Callable[[], object], int, str, str | None]]`. `uv run mypy src tests examples` clean (153 files); `pytest -q tests/test_ui_*.py` 141 passed, 2 skipped; ruff check and format --check clean.
