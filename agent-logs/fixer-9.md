# fixer-9 log — T-120 (docs + /llms.txt), T-121 (code nits), T-122 (UI polish)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## T-120 — docs + /llms.txt DONE (gate pending; README console size + register D9 refreshed at the very end)
- ADDENDUM: §2 removed validator sentence; line refs refreshed (§1.4 250-251/273-279, §1.5 389-548, 284-290, 623-625, §3.3 policy.py:305-327, §6.2 config.py:126-127, §16.5 flag_service.py:204, ledger M-1/2/8/9/10/13); §16.3 "was removed"; §16.4 T-118 table; clock-skew paragraph (E-1 now exists); M-20 note.
- README: "Capacity (single process, SQLite)" section (conditions stated), auto-leave wording. ARCHITECTURE:27,612 + FIX_PLAN:285 -> 19 `/v1` operations (+ /healthz). Register D10/S-007 rewritten; SPECS_T115 header + INDEX moved to Historical.
- /llms.txt: L-1..L-6 done; 10960 chars; tests/test_llms_txt.py: cap 12000 (comment), 4 tests replaced/added (auto-leave wording, rate limits == Settings defaults, end-of-turn/900 s/verification_skipped, MCP tool list == TOOL_NAMES).

## T-121 DONE (gate pending)
- (a) `admin.run`: `OSError` / `DBAPIError` (non-"no such table") -> one line `error: cannot use the database <url, password hidden>: <reason>`, exit 1, no traceback (`_unreachable`). Tests (unreachable postgresql+asyncpg URL to a closed port): process-level (stderr = `database:` line + ONE error line, no "Traceback", no password) + in-process `main`. Fail-before: with the except clause disabled both tests fail (2 failed / 24 passed).
- (b) `rotation.downtime_recovered`: WARNING only when `leases_extended > 0`, else INFO. Test `test_the_log_is_a_warning_only_when_a_lease_was_extended` (downtime 0 and idle-queue outage -> INFO; real pause -> WARNING). Fail-before: always-WARNING -> test fails.

## T-122 — code done, JS/static tests written; browser verification pending
- D-1: examples/demo_agent/README.md (table 15 min / 35 min / 90 s + measured), `--check-interval` help in agent.py, README demo paragraph.
- A-1: `#notice-slot`, `#freshness-slot` and a new `#view` container now sit INSIDE `<main id="main">` (index.html); app.js mounts views into `#view` (`main` var) and focuses `mainLandmark`; CSS moved (no slot padding; `main` padding-top 0, `#view` padding 4).
- A-2: `model.platformSnapshot/platformChanges`, `queue.platformAnnouncement`; `say()` buffers goal + assignee + platform live text into ONE `ctx.announce` per tick; generic strings only (no agent text).
- A-3: `<h2>Memberships</h2>` above the My agent controls/table (`S.me.membershipsHeading`).
- D-3: first-load error hides `.queue-grid` (no skeletons), removes aria-busy; grid returns on first success; `errorBlock` rate_limited body = `S.errors.rate_limited.panelBody` (does not repeat the bar's sentence).
- L-2 console: why-skipped list has an "removed automatically" item (4th pause by default, configurable).
- Tests: tests/test_ui_js/queue-view.test.mjs (11), tests/test_ui_static_lint.py::TestLandmarks (2).
- README console size: 236,424 B JS+CSS (237,838 B all static files); register D9 updated.
- Browser evidence (UI stub :8795, headless Chrome/CDP, scripts in $SP/fixer9/*.mjs, screenshots in $SP/fixer9/shots/, all LOOKED at):
  A-2 `a2.mjs` (a2-results.txt): first load and no-change refreshes -> live region empty; new update -> "A new result was published." once; dispute -> "A result was disputed." once; platform stale -> "A platform has no fresh result now." once; identical refreshes silent. shots a2-phase3.png (layout intact: notice + freshness bar above content, Disputed/Stale badges).
  D-3 `d3.mjs`/`d3r.mjs`: 375 dark + 1280 light first-load 429: 0 visible skeletons, grid hidden, "Slow down" panel with new body, sentence shown once in the bar (+ once in the live region), no h-scroll, 0 console errors; after the automatic retry (66 s) grid and content return, panel gone. shots d3-429-375-dark.png, d3-429-1280-light.png, d3-recovered-1280-light.png.
  A-1/A-3 `ax2.mjs` (ax2-*.txt): AX tree of Queue/My agent/Board: `main` now contains "Why?" (notice), "Refresh now"/"Pause updates" (freshness), h1; DOM `.notice`/`.freshness` closest('main') true; My agent headings h1 My agent, h2 Memberships, h2 Why might my agent be skipped?.

## Gate (final, tree after T-120..T-122)
ruff check: All checks passed! | ruff format --check: 127 files already formatted | mypy src: no issues (68) | mypy tests examples: no issues (59) |
node --test: 110 pass / 0 fail | suite x2: 1904 passed / 17 skipped / 0 failed (63.29 s; second run with --cov 124.24 s) | coverage TOTAL 97.27 % (fail_under 85 met) |
/llms.txt: 10,960 chars (cap 12,000 in the test) | root agentboard.db untouched (159744 B before/after) | stub (8795) stopped by PID, all Chrome PIDs exited, 8 profile dirs deleted; none of my processes alive.
