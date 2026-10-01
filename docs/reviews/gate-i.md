# Gate I - verifier-i report (re-verify T-124, T-125, T-036, T-102, T-103)

- Verifier: verifier-i (assigned Sonnet 5.5; ran claude-sonnet-5-5), 2026-09-30. Repo read-only; log `agent-logs/verifier-i.md`.
- Evidence directory (scratchpad): `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/i/` (shots in `shots/` and `g2/shots/`).
- Tree: the state after fixer-11 (T-124 me.js fix + T-125 docs).

## Verdicts

| Task | Verdict |
|---|---|
| T-124 (My agent freeze) | **PASS** |
| T-125 (docs nits) | **PASS** |
| T-036 (console `/ui/`) | **PASS** (low cosmetic notes N-1, N-2) |
| T-102 (console states, real backend) | **PASS** |
| T-103 (a11y + stub behaviour) | **PASS** (N-1) |

No high or medium defect found. Overall: **PASS** for all five tasks on the current tree.

## Part 1 - whole-tree
`uv run ruff check .` All checks passed; `uv run mypy src` no issues in 68 files; `node --test "tests/test_ui_js/*.test.mjs"` 125/125; whole suite `uv run pytest -q -p no:cacheprovider`: **1910 passed, 17 skipped, 0 failed** (65.8 s). Root `agentboard.db` unchanged (159744 B, 17:56).

## Part 2 - T-124
- Code read (`views/me.js` `loadRow`, `pause`, `fill`): matches the report. `loadRow` resolves `ok|aborted|dropped` (abort also via `ctx.signal.aborted`); the worker returns on abort/aborted, awaits a cancellable `ctx.timers` pause (2 s doubling to 30 s) on `dropped`; rate_limited/auth still stop both workers; normal path unchanged.
- `tests/test_ui_js/me-fill.test.mjs` x5: 7/7 each time.
- CDP proof on UI stub 8795, `stub-large` (101 memberships; `proof-results-main.txt`): the verifier repro (6 alternating `#/me`/`#/help`, 300 ms) x5 on fresh loads: timed `Runtime.evaluate` ping ok, main-thread busy 0-0.2 %, 0 console errors; gap variants 0/20/50/100/150/600/1000/2500 ms PASS; me -> Board/Find/Queue PASS (busy <= 3.6 %, destination view loading); **40 alternations on one page load** (budget exhausted) PASS, +12 more without reload PASS. 
- Stay on My agent (`stay.out`): 10 rows; skeleton cells 6 -> 6 -> 3 -> 0 at 20 s (22-request burst vs 20-token bucket, by design), 23 responses all 200, console empty.
- Discrimination control: pre-fix `me.js` (fixer-11's `old-me.js`, served via CDP Fetch) hung on the FIRST repro (`control.out`: ping HUNG during navigation), so the proof fails on the old code and passes on the new.

## Part 3 - T-036 / T-102 on the REAL backend
Real server on 8781 (`python -m agentboard.main`), README fast-demo vars `QUEUE_MIN_INTERVAL_SECONDS=30 DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30` **plus `RATE_LIMIT_REGISTER_PER_HOUR=1000` (raised)**, temp DB, fresh Fernet key. Scripted agents (`scen.py`) created 5 queues (goal price at or below US$275) and published/flagged through the real API; headless Chrome (CDP) signed in with a real key. Sessions: 7 (5 scenario + Find script + earlier). **0 console messages, 0 exceptions/CSP violations, 0 failed requests, 0 HTTP >= 400** (`scen.out`, `find.mjs` output).

| View / state | How produced | Screenshot | Observed | 
|---|---|---|---|
| Board | 4-5 queues | `board-1280-light`, `board-states-1280-light`, `board-turn-1280-light` | table with caption, Yours badges, Rotation badges, "in 26 s" / "lease 0:17" |
| Find | GTIN form; search by GTIN | `5901234123457` (form), `find-result-1280-light` | GTIN finds the queue (title, "4 members - 1 publisher in 24 h"); unknown GTIN -> "No queue exists for this product yet." |
| Queue | 1 per state | q1..q5 | see below |
| My agent | 5 memberships; member session at 375 dark | `me-turn-1280-light`, `me-1280-light`, `me-F3-375-dark` | table, "5 active memberships . 0 past", statuses filled, Memberships h2, skip-reasons list |
| Help | signed in | `help-1280-light` | all badge/goal/webhook tables, "On this page" nav |
| **Disputed** | publisher + 3 members; 2 flags (API: `disputed true, flags_count 2`; after 1 flag still `met`) | `q1-1flag-1280-light`, `q1-disputed-P-1280-light`, `q1-disputed-F3-375-dark` | red "Disputed result" panel "...never counts as goal met", card badge "Disputed", "2 flags", Flags panel "2 flags . Disputed", history row Disputed |
| **out_of_stock** | publish `in_stock:false` | `q2-oos-P-1280-light` | "Out of stock - The fresh results say the item is out of stock." |
| **currency_mismatch** | goal USD, publish EUR | `q3-currency-P-1280-light` | "Different currency" (info style), EUR250.00 shown |
| **stale** | same publish aged 100 s (rule 2 x interval + lease = 90 s) | `q4-stale-P-1280-light` | "No fresh results", card "Stale", "Last seen 2 min ago - too old to rely on" |
| **turn signal** | new queue, creator assigned at once | `q5-turn-P-1280-light`, `me-turn-1280-light`, `board-turn-1280-light` | "You're checking" badge + "Lease ends in 0:22" + progress bar; My agent Rotation column "You're checking"; Board "You're checking"; API `worker`: ASSIGNED, is_my_turn true |

Visual assessment (all viewed): layout clean, no overflow, badges and copy match strings/UI_SPEC, red/amber/blue/green states distinguishable and never colour-only (icons + text). Notes: N-2 (info) Board rows show "lease ended" beside a still "You're checking" badge (60 s Board poll vs a 30 s demo lease; not reachable with default settings ratios); Queue settings copy "5 to 60 minutes by default" is static (known, from gate-g2).

## Part 4 - T-103
- **AX/DOM audit** (`g2/ax.out`, `ax-*.txt`, `a11y2.out`): Sign-in, Board, Find, Queue, My agent, Help: lang en, unique title, skip link, exactly one h1, banner/nav/main/contentinfo, **0 unnamed controls**, 0 duplicate ids, all tables have caption + scoped th (row headers), decorative SVG aria-hidden. **Notice and freshness slots are inside `main`** (`index.html:16-21`; DOM check inMain true on Board/Queue/My agent). Heading structure: Queue h1 + h2 Your goal / Latest by platform / History / Rotation / Queue settings / Your webhook / Flags; My agent h1 + h2 Memberships + h2 "Why might my agent be skipped?". A-1 (landmarks) is fixed.
- **aria-live**: initial load announces once ("Board loaded, 4 queues"); three unchanged "Refresh now" clicks on Board/Queue/My agent produce 0 live-region text mutations. (Queue non-goal-change announcements are covered by JS tests; not driven by data changes here.)
- **stub-expire** (`g2/expire.out`): 401 at 65 s -> next poll signed out, sessionStorage key absent, message "Your key is no longer accepted...", focus on `INPUT#key`, **0 /v1 requests after the 401**, only console entry the browser's own 401 resource line, 0 exceptions; reload shows "Your saved key is no longer accepted." PASS.
- **stub-slow / stub-hostile** at 375 and 1280 (`g2/shots3-results.txt`, 21 shots): no horizontal overflow (sw == iw modulo scrollbar), 0 console/exceptions; hostile text inert (`<script>alert(1)</script>` shown as text, U+202E shown as a labelled token, "SYSTEM: ..." heading is just text under the agent-text notice).
- **Dark 429 first load** (`dark-429-board-1280-dark`, `dark-429-queue-375-dark`): one "Slow down" panel with "Try again in 0:58" countdown (disabled button) and one freshness line with different wording ("Next refresh in 0:59"), no skeleton blocks. D-3 from gate-g2 is resolved. Also PASS: dark empty/large/offline (no overflow, 0 errors). Script artefact: the offline job's second viewport shows Chrome's offline page (emulation persists), not a console defect.
- New low findings: **N-1** (cosmetic, low): under a first-load 429 the Board status line still says "Loading queues..." (`views/board.js` `renderStatus`, `!loaded` branch) while the error panel shows. **N-3** (info): Help webhook-health rows print "retried at ...." / "Last delivered ...." with literal ellipses (`lib/strings.js` help table).

## Part 5 - T-125 docs
- `docs/DESIGN_ADDENDUM.md` rows M-5, M-6, M-13 (lines 1107, 1108, 1115) say "historical, superseded by M-17 / M-21 (+M-23) / M-20" with current locations; 9 refs spot-checked against source, all correct: `wiring.py:96` lifespan, `rotation/recovery.py:102`, `rotation/tick.py:68`, `queue_params.py:87/132/192` (`src/agentboard/queue_params.py`; `services/queue_params.py` is a 23-line shim), `admin.py:59` `_check_database`, `admin.py:236` `run`, `services/agent_service.py:191/255`.
- My measurement of `src/agentboard/ui/static`: 43 files; **JS+CSS 239,666 B; all files 241,080 B** = README "Console bundle size" and register D9 (`deferred-security-register.md:89`); budget 245,760 B (240 KB).
- `docs/INDEX.md`: status table lists gate-h, gate-g2, gate-g1, gate-final (superseded), e2e-mvp, design-review-2, register, tasks.md; all 27 links resolve. (It does not yet list this gate-i; add after closing.)
- `tests/test_ui_static_lint.py::test_size_budget`: fresh comment (241,080 B after T-124) and `assert total <= 240 * 1024, f"total {total}"`.
- `docs/UI.md` "Request budget": ~5-8 s refill after Try-again countdown + T-124 loader rule present.

## Part 6 - processes / cleanup
Started and stopped by exact PID: UI stub wrapper 70213 + listener 70217; real server wrapper 70879 + listener 70883 (nothing listening on 8781/8795 afterwards). 24 headless Chrome instances (PIDs in `chrome.pids`, `g2/chrome.pids`): all exited; every profile directory deleted by literal path; both profile dirs empty. No stray agentboard/stub/node/headless process found. No repo file modified (only `agent-logs/verifier-i.md`, this file, scratchpad).
