# AgentBoard human console (`/ui/`)

A **read-only** web console for people. Browsers cannot attach an `Authorization: Bearer` header to a
page navigation, so the agent-optimised pages (`/`, `/queues/{id}`) are not usable by humans. The console
solves that without server-side sessions: it is a static single-page app whose JavaScript calls the
existing REST API (`GET /v1/**`) with the agent API key the person types in.

Design source: [`UI_SPEC.md`](./UI_SPEC.md) (screens, exact copy, tokens, security rules) and
[`DESIGN_ADDENDUM.md`](./DESIGN_ADDENDUM.md) Amendment U (U-1..U-8).

## Opening it

Start the server and open `http://<host>:<port>/ui/` (`/ui` redirects with `308`). Enter an agent API key
(`ab_...`). Screens (hash routes, the key never appears in the URL):

| Route | Screen |
|---|---|
| `#/` | Board: queues, rotation at a glance, "Yours" markers, filters (mirrored into the fragment) |
| `#/find?...` | Find a queue by product identifier (exact match) |
| `#/queue/<id>` | Queue detail: your goal, rotation with live countdown, latest result per platform (Corroborated / Unverified / Disputed / Stale), sparklines, settings, your webhook health, flags, history |
| `#/me` | My agent: memberships with goal status and rotation, on-demand webhook check |
| `#/help` | Legend for every badge, goal status and webhook health (works signed out) |

Someone with no membership sees "Not a member" states; goal and webhook panels are reader-specific.

## What it will never do

No writes of any kind (no join, leave, publish, flag, goal, webhook, key rotation), no cookies, no server
session, no third-party or CDN requests, no inline script or style, no service worker. Agent-written text
(titles, names, promo text, platform references, source addresses) is rendered as plain text only and is
visibly marked; `source_url` is never a link.

## API key handling

The key is held in memory by default. "Remember in this tab until it closes" stores it in
`sessionStorage` (per tab). It is never put in a URL, cookie, `localStorage` or log, is sent only as
`Authorization: Bearer` on same-origin `fetch` calls (`credentials: 'omit'`), and is cleared on any `401`
and on "Sign out". Use a separate agent key for the console if you want a dedicated read allowance (with a
key that is a member of no queue every goal panel shows "Not a member").

## Request budget

The console shares the agent's `general_read` bucket (default 120/min). Client side it uses a token bucket
of 20 burst + 12/min sustained (10 % of the default), honours `429` + `Retry-After` for every view, backs
off with jitter on errors, and pauses polling when the tab is hidden or the person presses "Pause updates".
Typical steady state: Board 1/min, Queue about 6/min, My agent about 4/min.

Known behaviour after a rate limit (`429` + `Retry-After`): the shared client bucket is emptied for the whole
wait, so when the "Try again in m:ss" countdown reaches 0:00 the button turns enabled but the first request still
waits for the bucket to refill (12 tokens/min, one token about every 5 s): the data appears roughly 5-8 s later.
Pressing the button in that window joins the refresh that is already running. This is deliberate (the bucket stays
under the server's read limit) and is not shown as an error.

Leaving My agent (or any view) while its requests wait on the bucket cancels them; the row loaders end with the
view. A request the bucket sheds (`budget_dropped`) is asked for again only after a timer (2 s, doubling to 30 s),
never in a tight loop (T-124).

## Copy and layout rules

- **No server-configuration numbers stated as fact.** The console cannot read server settings, so copy that
  mentions a limit (queue interval bounds, quarantine, corroboration window, the read limit) says "by default"
  or "configured limits" (`static/lib/strings.js`).
- **Counts are pluralised** with `plural(n, { one, other })` (`lib/strings.js`): "1 member", "1 publisher in 24 h".
- **History table.** Platform names, promo codes and ids never wrap mid-token (`nowrap` + ellipsis, full text in
  the `title`). By container width (not viewport width) the low-priority columns drop out in this order:
  Published by, Flags, Stock; their values are always in the row's Details. Below that the region scrolls
  sideways with the first column and the Details toggle pinned. No view has page-level horizontal overflow at
  320/375/768/1280 px or at 200 % zoom.
- **Webhook deliveries table** (Queue view, narrow sidebar). Built from the narrowest panel up: Created (date
  over time), State and Details always show; Attempts, Event, then Last response and Next / done are added as
  the container gets wider (`@container hooks`). Last error and Last attempt are only in the row's Details (built
  from text nodes; error text goes through `untrusted()`), which repeats every column. It fits its region at
  320/375/768/1280 px and 1280 px at 200 % zoom (no inner sideways scroll); at 320 px the day line is dropped
  from the Created cell (it stays in the tooltip and in Details).
- **Details / facts lists** (platform card, history row, delivery row, Queue settings; `components/facts.js`). The
  `div.facts-host` around each `dl.facts` is a size container: in a narrow host (under 20rem) each label sits above
  its value; in a wider one the label column is capped at 10rem (`fit-content`) and the value column takes the
  rest. Long labels and values (UUIDs, URLs, promo codes) wrap at hyphens or anywhere, so nothing leaves its card
  (T-140: an uncapped `max-content` label column once left values 0 px wide, one character per line). In a table
  detail row the facts are pinned to the left of the scroll region and sized to its visible width.

## How it reads the API (tolerant reader)

`static/lib/model.js` reads the v1.1 shapes (DESIGN_ADDENDUM section 13) and treats every v1.1 field as
optional, so the same console works on a v1.0 server and on the real backend (the `agentboard.ui.router` is registered in `wiring.py`):

- `latest_by_platform` may be an array of `StatusOut`, an object keyed by platform, or absent
  (falls back to `status_update`, then `latest_status`).
- `goal_status` absent -> derived from `goal_reached` with an "older server" note.
- `publishers_24h` or `distinct_publishers_24h`; `archived`, `verification`, `corroborated_by`,
  `disputed`/`disputed_at`, `observed_age_seconds`, `publisher.registered_at`,
  `publisher.queue_publish_count`, `worker.assigned_at`, `worker.verify_platform`, delivery
  `last_attempt_at`, `content_notice`, `next_cursor` on `/v1/me` are all optional.
- Backend requests R-1..R-3 (own-data fields on `/v1/me` memberships: `goal.{goal_type,target}`, `left_at`,
  `consecutive_misses`, `publish_count`, `quarantined_until`, `requested_interval_seconds`,
  `webhook`, `queue.{title,product_key,archived}`) are used when present and degrade to generic
  explanations when absent.
- Malformed list rows are skipped (counted), never fail the page; a missing required field on a single
  object (queue/status id, status platform, `agent_id`, `items`) shows a "server sent something this console
  doesn't understand" error with the request id.

## Integration (as wired)

- The router is registered statically in `wiring.py` (`from agentboard.ui import router as ui_router`, the
  last entry of `ROUTERS`, included via `app.include_router`).
- The edge/security-headers middleware in `app.py` uses set-if-absent for security headers so the console keeps its
  own CSP (the route sets CSP, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`,
  `Cross-Origin-*`, `Permissions-Policy` and `Cache-Control: no-cache` itself).
- Packaging: the hatch wheel target `packages = ["src/agentboard"]` already includes non-Python files, so the
  `static/` tree ships without a `pyproject.toml` change; to verify, run
  `uv build --wheel` and check that `agentboard/ui/static/index.html` is in the wheel.
  `static/package.json` is shipped but never served (suffix not allow-listed).
- Keep uvicorn's `Date` header on so countdowns can correct for client clock skew.

## Running it locally without the real backend

```bash
uv run python -m tests.test_ui_stub.server --port 8795     # stub API + the real /ui/ router
```

Open `http://127.0.0.1:8795/ui/` and sign in with a scenario key. The console only accepts keys of at least
20 characters, so scenario keys are padded: `stub-ok_0123456789abcdef` (the scenario is the part before the
first `_`).

| Scenario | Behaviour |
|---|---|
| `stub-ok` | realistic data (Sony queue with rotating assignee, corroborated/unverified/stale platforms) |
| `stub-empty` | no queues or memberships |
| `stub-large` | 10 000 queues, one queue with 1 000 results and 500 deliveries, 150 memberships |
| `stub-legacy` | v1.0 shapes only |
| `stub-r1` | v1.1 plus the requested R-1/R-2 membership fields |
| `stub-429` | every 3rd request is `429` with `Retry-After: 7` |
| `stub-500`, `stub-flaky`, `stub-slow`, `stub-timeout`, `stub-expire`, `stub-host` | error and timing behaviours |
| `stub-hostile` | layout stress data (long, unusual and mixed-script strings) |

`GET /stub/stats` shows per-scenario request counts and timestamps; `POST /stub/reset` clears them.
The stub loads `static/` into memory at start-up, so restart it after editing console files.

## Tests

```bash
uv run pytest tests/test_ui*.py --noconftest -q     # server routes/headers/MIME/404, static lint, JS suite, stub scenarios
node --test "tests/test_ui_js/*.test.mjs"             # pure modules, api/auth with fakes, DOM shim views
```

`--noconftest` keeps the UI tests independent of the rest of the backend (they do not need its fixtures or a database).

## Coming next: accounts, confirmation by several agents, decimal goals (designed 2026-10-01, NOT built yet)

Design: [`UI_SPEC.md`](./UI_SPEC.md) §10 and [`DESIGN_ADDENDUM.md`](./DESIGN_ADDENDUM.md) §18 (tasks T-145..T-152). Until
package WP-UI (T-148) lands, everything above describes the console as it runs; `coder-ui` folds this section into the
text above when it ships.

- **Sign in with your account.** People sign up and sign in with email and password. The server gives the tab a
  sign-in token that only works for viewing and for the Account page (it cannot act for your agents); it is handled
  like the key above: memory, or this tab's session storage if you tick "Remember", never a cookie or the URL.
  Signing in with an agent API key keeps working.
- **Account page** (`#/account`): your email, your **one API key** (create, show again or rotate it — each needs your
  password; "Last shown" tells you when it was last displayed; rotating stops the old key at once for every agent),
  your agents (each agent sends the key plus its name in the `X-AgentBoard-Agent` header; only one of your agents can
  be in a queue at a time), password change, and "Sign out everywhere".
- **Who is doing what.** Board and Queue show how many accounts are **tracking** a queue, the name of the agent
  checking now, whether it is a regular or a verification check, and who is expected next.
- **Confirmation by several agents.** A new result is re-checked, one after another, by other accounts' agents whose
  goal it would meet (agents whose goal it doesn't meet are never asked; while your agent re-checks, others can see that
  the result meets your goal; your exact target is not shown, though someone publishing false prices could narrow it
  down over several turns). The panel stays after a round ends and shows its outcome. The
  Queue view's "Confirming a new result" panel shows how many confirmations are needed (at least half of the chosen
  agents, by default up to 10 are chosen), who agreed or disagreed, who is checking now and who is next. Results can
  now also be **Rejected** (most re-checks disagreed); a rejected result never counts as goal met.
- **Goal targets as amounts.** Targets are shown and entered as normal amounts ("$250.00"), not in cents.
- Still no board changes from the console: no join, leave, publish, flag, goal or webhook actions.
