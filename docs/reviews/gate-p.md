# Gate P: T-147 (WP-MONEY close-out), T-161, T-158

- Verifier: verifier-p. Model assigned/ran: Sonnet 5.5 (`claude-sonnet-5-5`). Node v22.22.0 (`/opt/node22/bin/node`).
- Date 2026-10-01. Branch `claude/fervent-tesla-lpumyv`, HEAD `06086eb` + uncommitted working tree. Read-only on source/tests/docs; scratch in the session scratchpad (`p/`, `t158.mjs`, `stubcheck.py`, `head/` = `git archive HEAD` copy of `ui/static`).
- Inputs: `docs/reviews/gate-o.md`, `agent-logs/coder-ui.md` (session 2026-10-01), DESIGN_ADDENDUM §18.2.

## Verdict: PASS on all 7 items. T-147 (WP-MONEY) closes: the only two gate-o suite failures are gone and nothing else moved.

| # | Item | Result |
|---|---|---|
| 1 | Ownership | PASS |
| 2 | Full suite x2 | PASS (2266 passed, 17 skipped, 0 failed, both runs) |
| 3 | node --test x3 | PASS (132/132, 0 fail, 0 cancelled, all 3) |
| 4 | ruff / format / mypy | PASS |
| 5 | T-158 api.js behaviour | PASS (equivalence demonstrated against HEAD) |
| 6 | T-161 stub vs money DTOs | PASS |
| 7 | Console smoke on 8781 | PASS ($250.00 shown, 0 console errors) |

## 1. Ownership: PASS
`git status --porcelain` / `git diff HEAD --name-only` (33 modified + 5 untracked), compared with gate-o's list (27 modified + 2 untracked).
New since gate-o, all expected:
- coder-ui set: `src/agentboard/ui/static/api.js`, `tests/test_ui_stub/scenarios.py`, `tests/test_ui_stub/server.py`, `tests/test_ui_stub_contract.py`, `agent-logs/coder-ui.md`. Nothing else under `src/agentboard/ui/`, `tests/test_ui_js/`, `tests/test_ui_stub/` changed.
- docs/logs from other roles: `agent-logs/plan-reviewer.md`, `docs/reviews/gate-o.md`, `agent-logs/verifier-o.md` (and my own `docs/reviews/gate-p*`, `agent-logs/verifier-p.md`).
The WP-MONEY src/test/example set is byte-identical in name to gate-o's list. `git diff HEAD --name-only -- src/agentboard/models graphify-out tests/test_ui_js` is empty. `git worktree list` shows only the main tree (I created none).

## 2. Full suite: PASS
`uv run pytest -q` run twice (concurrently with my other checks):
- Run 1: `2266 passed, 17 skipped, 4 warnings in 294.47s`
- Run 2: `2266 passed, 17 skipped, 4 warnings in 288.49s`
Gate-o had `2 failed, 2263 passed`; the two (`test_node_suite_passes`, `test_stub_status_matches_dto`) now pass; +1 test (`test_stub_goal_target_matches_dto`) = 2266.

## 3. Node suite: PASS
`node --test tests/test_ui_js/*.test.mjs` x3, each: `# tests 132 / # pass 132 / # fail 0 / # cancelled 0 / # skipped 0`. (Gate-o on the same Node 22.22.0: 130 pass, 2 cancelled.)

## 4. Lint/types: PASS
- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `137 files already formatted`
- `uv run mypy src tests examples` -> `Success: no issues found in 137 source files`

## 5. T-158 (api.js timeout): PASS
Diff read (`git diff HEAD -- src/agentboard/ui/static/api.js`): `AbortSignal.timeout(timeoutMs)` + `AbortSignal.any([...])` replaced by a ref'd `setTimeout` + own `AbortController`;
timeout sets `timedOut=true` then `ctl.abort(new DOMException('The operation timed out.','TimeoutError'))`; view signal forwarded by a `{once:true}` listener
(`ctl.abort(signal?.reason)`); whole request wrapped in `try { ... } finally { clearTimeout(timer); signal?.removeEventListener('abort', onViewAbort) }`. The rest of the body is the old code re-indented.
Reasoning:
- Timeout: fetch gets `ctl.signal`; on timer it rejects with the TimeoutError reason; catch -> `signal` not aborted -> `fromException(e,{timedOut})` -> `timeout` kind (old: `timeout.aborted`, same predicate).
- View abort: `ctl.abort(signal.reason)` -> fetch rejects with it; catch sees `signal.aborted` and rethrows the raw error (AbortError), same line as before. Pre-aborted view signal still throws before any timer/listener exists (no leak path). The check-then-listen window is synchronous, so no missed abort.
- Cleanup: `finally` covers success, HTTP error, parse errors, fetch throw, timeout and abort. Timer spans the body read (`res.json()` is inside the try), as the old signal did. Fixes a latent defect too: the old fallback (no `AbortSignal.any`) dropped the timeout.
- Prior behaviour for a body-read abort/timeout is unchanged (swallowed to `parse`, same as HEAD; shown below).
Empirical: `$SCRATCH/t158.mjs <api.js path>` runs 19 cases against HEAD's api.js (from `git archive HEAD`) and the working-tree api.js with identical stubs. Output kinds are identical in every case:
success (with/without view signal) ok; HTTP 500 `server`; 401 `auth`; not-json/bad-json/array `parse`; fetch throw `network`; timeout (20 ms, with and without view) `timeout`;
view abort mid-flight `AbortError` (DOMException) and a custom reason is rethrown as that Error; pre-aborted `AbortError`; timeout during body read and abort during body read both `parse` (same as HEAD).
New code only: view listener count `add=1 rem=1` after success, network failure and timeout (no leak; HEAD had no listener). Active-timer delta 0 after every case, and `-1` (the request's own timer) on mid-flight abort, i.e. cleared on abort.
Process-liveness: with no keepalive, HEAD's script dies at the first timeout case (`Warning: Detected unsettled top-level await` at the `timeout (20ms)` case; this is the T-158 root cause, the unref'd `AbortSignal.timeout`), while the new api.js runs all 19 cases to the end and the process exits in 0.22 s even with the default `timeoutMs: 60000`, so no timer is left holding the process after any case. `tests/test_ui_js/api.test.mjs` unchanged (`git diff` empty) and now green.
Note (doc, low, architect): `docs/UI_SPEC.md` ~lines 785/908 still say `AbortSignal.timeout`/`AbortSignal.any` (coder-ui flagged it).

## 6. T-161 (stub vs money DTOs): PASS
- Diff: `scenarios.status_obj` adds `"price": None if price is None else format_amount(price, currency)` (`agentboard.schemas.money.format_amount`, the server's own formatter); `server.py` r1 goal target `{"amount":"250.00","amount_minor":25000,"currency":...}`; hostile `s_92` sets `price_minor=-5, price="-0.05"` (negative never emitted by the real DTO); `legacy(..., "status")` also pops `price`.
- `$SCRATCH/stubcheck.py` (TestClient over the stub app, all 13 scenario tokens, endpoints `/v1/me`, `/v1/queues`, `/v1/queues/q_sony`, `.../status/latest`, `.../status`, `/v1/search`): every status has `price == format_amount(price_minor, currency)` (0 mismatches; 54 statuses on stub-ok/r1/hostile/large/...), `stub-legacy`: 52 statuses all without `price` (deliberate), stub-r1 goal target `amount == format_amount(amount_minor, currency)`.
- Contract tests not loosened: `git diff HEAD -- tests/test_ui_stub_contract.py` is purely additive (`+test_stub_goal_target_matches_dto`, 10 lines); `test_stub_status_matches_dto` and `test_stub_queue_matches_dto` untouched; the new test validates the stub goal against `GoalOut` and asserts `("250.00", 25000)`.
- UI never reads `price`: `grep` over `src/agentboard/ui/static` finds no read of a status/target `price` or `amount` (only `price_minor` / `amount_minor`: `lib/model.js:61,208`); the console formats from minor units (`lib/money.js`). Runtime confirmation: `stub-legacy` run in headless Chromium (below) renders `$279.99`, `$290.89` etc. on the Queue page and the board/me pages with no console errors.

## 7. Console smoke: PASS
- Real server: `DATABASE_URL=sqlite+aiosqlite:///$SCRATCH/p/p.sqlite .venv/bin/python -m uvicorn --factory agentboard.app:create_app --no-proxy-headers --port 8781`, PID 23037 (confirmed via `ps` as that command), killed by that PID; afterwards `curl http://127.0.0.1:8781/ui/` -> `000`. Nothing bound to 8000.
- Seeded via REST (`p/seed.py`): registered `smoke-agent`, created queue with goal `{"amount":"250.00","currency":"USD"}` -> 201, `goal.target = {"amount":"250.00","amount_minor":25000,"currency":"USD"}`; second agent joined with `"180.5"`; published `price:"299.00"` -> 201 `price_minor:29900` (two further publishes returned 409 because of rotation, irrelevant).
- Playwright (node, `/opt/node-tools`, Chromium `/opt/pw-browsers/chromium-1194/chrome-linux/chrome`, 1280x900), signed in at `/ui/` with the key, pages Board, Queue, My agent. Collected `console` error/warning, `pageerror`, `requestfailed`, HTTP >= 400: `"errors": []`.
  - Queue: `Your goal: Price at or below target, target $250.00`; latest `$299.00`; history row `$299.00`.
  - My agent: `Price at or below target: $250.00 | Not met yet`.
  - Board lists the queue ("Yours", 2 members).
- Also (stub on 8781, PID 23600, killed; `curl` -> `000`): `stub-legacy` Board/Queue/My agent render, `$279.99`/`$290.89`, 0 errors; `stub-r1` Queue "Goal met ... target $250.00", My agent `$250.00`, 0 errors.
- Screenshots in `docs/reviews/gate-p/`: `real-{board,queue,me}.png` (real server), `stub-legacy-{board,queue,me}.png`, `stub-r1-{board,queue,me}.png`.

## Defects / notes
- None blocking. (Low, architect) `docs/UI_SPEC.md` ~785/908 mention `AbortSignal.timeout`/`AbortSignal.any`; reword to the ref'd-timer approach.
- (Info, coder-ui) the stub's `legacy()` models "older server" but keeps the new goal-target `amount`; harmless because the console reads only `amount_minor`.
- From gate-o, still open for WP-CONSENSUS/WP-ACCOUNTS: `/llms.txt` has ~59 characters of headroom (12000 cap), D-3/D-4 (low) are unchanged by this gate.
- Process note: the scratchpad directory was shared with verifier-o's files (`pytest2.txt` pre-existed with gate-o results; I confirmed run 2's output is fresh by mtime and content).
- graphify-out untouched; the graph is stale w.r.t. api.js and the stub (not refreshed, per instructions).
