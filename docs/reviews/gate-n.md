# Gate N - verifier-n (T-140, T-129, T-141 graph check)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-01 (local, UTC+8). Scratch: `.../scratchpad/n/`. Read-only on the repo.

## Verdict

| Task | Result |
|---|---|
| T-140 Details/facts layout | **PASS** |
| styles.css integrity | **PASS** (one unexplained 368 B bookkeeping gap, see below; nothing found missing) |
| T-129 user's server | **PASS-with-note**: :8000 is healthy on a fresh schema now (user already reset/restarted) |
| Gate | **PASS** (suite re-run after the last edit: 2025/17/0 x2) |

## Gate
- `ruff check` + `ruff format --check` (src tests examples): clean, 136 files formatted. `mypy src` 71 files OK; `mypy tests examples` 65 files OK.
- `node --test tests/test_ui_js/*.test.mjs`: **132 pass**, 0 fail.
- Whole suite twice: **2025 passed, 17 skipped, 0 failed** (72.5 s, 74.7 s).
- Repo-root `agentboard.db*`: size/mtime of db, -shm, backup files identical before/after; only the live `-wal` mtime moved (the user's running server writing), not by me.

## styles.css integrity
- 26,087 B; all static files **242,911 B** (`find static -type f | xargs cat | wc -c`) = reported figure.
- Loaded in headless Chrome: CSSOM holds **276 rules/blocks = 276 `{` in the comment-stripped source** (nothing dropped by the parser); braces/parens balanced
  (276/276, 359/359); `@container facts` and `.facts-host` present in CSSOM. 0 console errors/warnings/exceptions on 18 page loads (queue, board, my agent, help, queue with no deliveries).
- Diff vs the fixer's saved pre-change copy (`fixer16/old-styles.css`, `old-facts.js`): only the intended facts/details hunks (dl.facts block, `@container facts`, sticky detail-row rule, `facts()` wrapping in `div.facts-host`).
- Caveat: the pre-change copy itself was saved after the corruption/restore, and no earlier gate copy survives in the scratchpad. Byte bookkeeping: gate-k/fixer-12 baseline 241,696 B + diff (+847 B) = 242,543, but the actual is 242,911 (+368 B). So the saved "old" copy is 368 B larger than the
  true original; the current file is not smaller than expected, i.e. no sign of lost rules (a loss would show as a deficit), but the extra 368 B is not explained by evidence available to me. Class audit: 142 classes used by the JS, 22 have no rule
  (`badge-label, banner-actions, board-list, btn--icon, c-check, c-created, c-platform, c-promo, countdown-wrap, dt-time, help-theme, me, me-head, me-list, notice-text, queue, radios, spark-empty, spark-text, sparkline, tone-, ut-empty`),
  all look like hook/semantic/dynamic classes; every view renders correctly (screenshots viewed: board, my agent, help, queue, light + dark).

## T-140 reproduction (own stub with UUID ids, long promo/ref/URL, port 8795, queue/q_sony, all Details opened; own measurement script, headless Chrome)
Min value-cell (dd) width px / overflow of dl past the visible region (negative = inside); doc overflow 0 in all 12 runs (dark and light identical).

| viewport | card dd (layout) | hist dd | hooks dd | queue settings dd | card/hist/hooks right overflow |
|---|---|---|---|---|---|
| 1750x1300 | 274 (stacked, card 340) | 489 (side) | 295 (stacked) | 174 (side) | -23 / -11 / -11 |
| 1280 | 274 | 489 | 295 | 174 | same |
| 768 | 287 (stacked) | 484 (side) | 553 (side) | 539 (side) | -15 / -11 / -11 |
| 375 | 259 (stacked) | 283 (stacked) | 283 | 309 | -15 / -11 / -11 |
| 320 | 204 (stacked) | 228 | 228 | 254 | -15 / -11 / -11 |
| 1280 @200 % | 223 | 356 (side) | 425 (side) | 411 | -15 / -11 / -11 |

Every side-by-side value cell is >= 174 px, every stacked one >= 204 px. "One char per line" detector: 0 hits (the only hit, "Checked every", is a dt stretched to the dd's grid-row height in Queue settings, pre-existing and not a layout fault).
No element escapes its card. Screenshots viewed: 1750 dark (full + crop), 320 light, 1280@200 % dark, 375 dark (history/cards), 768 light. The user's failure (UUID one char per line past the card border) is gone: UUIDs wrap
at hyphens on two lines inside the card; URL/ref wrap at sensible points inside the dotted source-address block. History row Details and webhook-deliveries Details open inside their scroll regions at every size.
Not tested: real :8000 data (not touched); stub-hostile data (fixer-16 covered it).

## T-129 (read-only GET only)
`curl http://127.0.0.1:8000/healthz` -> `status: ok, db: ok, schema: ok`; all 6 loops (rotation_tick x4, webhook_worker, maintenance) `ok`, 0 consecutive failures. Server is `uv run python -m agentboard.main` PID 1933/1934, started 07:42 (after the fix);
repo-root `agentboard.db` is the fresh DB (212,992 B, a `.bak-20260930T181906Z` backup of the old v1.0 file sits beside it), so the user did the reset-dev + restart. Nothing registered or written by me.

## T-141 (graph) - read-only
- `graphify-out/GRAPH_REPORT.md` header: 6215 nodes, 17601 edges, 341 communities. `graph.json`: 6215 nodes, 17601 links, 341 distinct communities. Match.
- `graph.json` nodes with `source_file = src/agentboard/ui/static/components/facts.js`: 2 (`src_agentboard_ui_static_components_facts_facts`, `..._components_facts`). `manifest.json` entry for facts.js has mtime 1790815461 = file mtime (08:44:21), seen 09:14:22: current. styles.css is not in the graph (CSS not extracted).
- `cost.json` runs (UTC): 2026-09-29T11:10:08 (181 files), 2026-09-30T04:37:04 (109), 2026-09-30T11:37:22 (79), 2026-09-30T16:36:55 (29), 2026-10-01T01:14:49 (300 files). So 5 rebuilds recorded in total: 1 on 09-29, 3 on 09-30, 1 on 10-01 (UTC dates; the 10-01 run was a 300-file pass).
