# fixer-10 — T-123 (last polish)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Task:** T-123 (a) honest "Try again" after a first-load 429, (b) `/llms.txt` Auth line, (c) README bundle-size line.

## (a) Console "Try again" during a pending Retry-After
- **Change:** `views/board.js` `errorBlock(err, ctx, onRetry, role, wait)` gets an optional `wait` (a getter for the local epoch
  ms of the next attempt). For a `rate_limited` error the retry button registers on the shared 1 s ticker (`ctx.ticker`, one live
  registration at a time), is disabled and reads "Try again in m:ss" (`S.app.tryAgainIn`, `lib/strings.js`) while the wait is
  pending, and is enabled with "Try again" when it ends. `pollerWait(poller)` (exported) reads `poller.state()` (`phase ===
  'rate_limited'` -> `nextAt`). Wired in the queue view (`mainPoller`), board (`poller`) and me (`mePoller`). The automatic retry
  is unchanged. The block is built inside the poller task before the poller arms its timer, so a `setTimeout(update, 0)` re-reads
  the state right after. Other errors and `onRetry === null` blocks are untouched.
- **Tests (JS, `tests/test_ui_js/queue-view.test.mjs`, +4):** countdown 1:00 -> 0:42 -> 0:01 -> enabled and the click calls
  onRetry; enabled when no Retry-After is pending and for non-rate-limit errors (no registration); re-rendering does not leak
  ticker registrations; the queue view mounted with a poller that reports its armed timer only after the failed load.
- **Browser (CDP, stub on 8795, first-load 429 with Retry-After 60 on the queue call):** `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/fixer10/fixer10/d10.mjs`, results
  `d10-results.txt` / `d10-run1.out` / `d10-run2.out`. 1280 light: "Try again in 0:58" disabled at 3 s; a click on the disabled
  button issued no request (hits stayed 1); counted down to 0:01; at 60 s the button turned into "Try again", enabled (bar
  "Refreshing…"); the page loaded (panel gone, h1 "Sony WH-1000XM5") 8 s later, hits 2, console empty, 0 exceptions. 375 dark run:
  same, plus a click on the enabled button (no error, coalesced into the running refresh).
  Note: the ~5-8 s between "0:00" and the data is the existing budget refill after `blockFor` (`tokens = 0`, 12 tokens/min), not
  changed here; in that window the button is enabled and clicking it joins the refresh already running.
- **Screenshots:** `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/fixer10/fixer10/shots/d10-1280-light-waiting.png`, `d10-375-dark-waiting.png`, `d10-1280-light-recovered.png`.
  Assessment: the panel button is visibly disabled with the countdown (matches the freshness bar within 1 s), no overflow at 375,
  dark theme readable; recovered view loads normally.

## (b) `/llms.txt` Auth section
- **Change:** `web/llms_txt.py` "## Auth" now lists the open paths: GET /healthz; POST /v1/agents/register; GET /llms.txt; GET
  /openapi.json; GET /docs and /redoc (only when the server enables API docs; off in production by default); GET /ui/ and
  /ui/static/**; on /mcp only `initialize`, `tools/list` and the `register_agent` tool; says none serves board data and that
  everything else (other /v1 routes, / and /queues/{id}, other MCP calls) needs the key. Verified against the code: openapi
  operations without `security` are exactly the first three REST paths; routes in `ui/routes.py`, `create_app` docs flags,
  MCP `run_public`. 11,480 chars (cap 12,000). (`/docs/oauth2-redirect` also exists in dev, a static Swagger helper page; not listed.)
- **Tests (`tests/test_llms_txt.py`, +6):** every path/MCP method appears in the Auth section; the open operations derived from
  `/openapi.json` equal the documented set; every secured operation in the schema (and `/`, `/queues/x`) answers 401 with no key;
  each listed open path answers (200, `/ui` 308, unknown static 404, `GET /mcp` 405, register 201); over MCP `initialize`,
  `tools/list`, `register_agent` work and EVERY other tool returns `unauthenticated`; with `ENABLE_API_DOCS=false` /docs and
  /redoc are 404 and the guide says "only when the server enables API docs".

## (c) README
- Known limitations "Console bundle size" bullet updated. The brief said 237,838 B; after (a) the total with every static file is
  **239,876 B** (JS+CSS 238,462), so the README states these real numbers, the 245,760 B lint budget (`test_size_budget`) and
  ~5.9 KB headroom, and mentions 237,838 B as the pre-change value. No other code change.

## Gate
See the report; suite x2 1910 passed / 17 skipped / 0 failed; JS 114/114; ruff, format, mypy src, mypy tests examples clean.
Processes: stub (PIDs 59731/59735) and both Chrome instances stopped; profiles removed; port 8795 free.
