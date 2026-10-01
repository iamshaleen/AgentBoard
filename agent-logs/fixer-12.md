# fixer-12 (T-126)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## Changes
- N-1 `views/board.js` renderStatus: `!loaded` shows "" when `firstError` is set (else "Loading queues…").
- N-2 `nextText(row, t, refreshing=false)`; Board rows/cards pass `true` and show `S.board.leaseRefreshing` ("lease ending, refreshing…"); one `poller.extraAt(lease+3000)` per render for rows whose assignee is the viewer (same +3 s as Queue view). Default `nextText` keeps "lease ended" (existing test unchanged).
- N-3 `views/help.js` uses `S.help.exampleTime` ("14:32") / `exampleRel` ("5 minutes ago") instead of "…".
- Tests: new `tests/test_ui_js/board-view.test.mjs` (5 tests).
- Docs: INDEX.md gate-j + gate-i rows; README MCP section (KEY definition, scope, remove/re-point); bundle 240,282 B JS+CSS / 241,696 B all static (budget 245,760): README, D9, lint comment updated.
- Browser proof (stub :8795, Fetch interception): shots in scratchpad fixer12/shots. Stub and Chrome stopped by PID, profiles deleted.
