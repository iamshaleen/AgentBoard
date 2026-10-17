# writer-t232 (Sonnet 5.5) log

gstack: /document-generate (README; its commit/push steps skipped, repo rule), /diagram (architecture triplet). dataviz skill read; no palette or mark change, existing line_chart reused.
graphify: not queried (known files, no orientation needed). Graph stale (README, diagrams, compare.py, test_compare.py, analysis.md changed).

## Work per plan point
- T1: red-first test `test_the_store_visits_chart_plots_store_visits` + "store-visits.svg" in the chart-name set; ran before the edit: 2 failed, 11 passed. Added the `build_charts` entry; then live-test suite 222 passed, test_compare.py 13 passed.
- Regenerated with `python3 -I examples/live_test/claude_code/compare.py`: only new `charts/store-visits.svg` (git status), all other charts, metrics.csv and metrics.md byte-identical. Added one chart entry to analysis.md.
- T2: edited agentboard-architecture.mmd (header comment, MCP node, address guard, shorter edge labels), rendered svg/png/excalidraw with /diagram (ENGINE=browse). PNG read: no overlaps; "seats" and "markers" labels sit near each other but do not overlap. Node order not rearranged.
- T3: README rewritten per section 1, U1 and U2 included.

## Verification
- Scratch server (scratch dir, port 8791, Quickstart steps): /healthz 200 ok; signup returns api_key.api_key; REST search, create, wait, publish, latest, join, goal all ran; MCP tools/list 6 / 18 in both eras; keyless set exactly as F12 (2026-07-28: ping and initialize 404); keyless tools/call -> unauthenticated; skill installer install/list (up to date) into scratch --dir; waiter --help flags match. Server stopped by PID (kill 5172 5170).
- Console: `/` 200; strings "Show key", "My agent", "Find a queue", "Help", Email and API key tab found in src/agentboard/ui/static. Not opened in /browse (static check only).
- Number check (script over whole README minus code fences): only expected non-listed tokens (token totals, which equal sum of metrics.json tokens, 100%/15%/35%, URLs, dates, era names, 279.99 example, 32, 409, 200, 90, 5.5).
- Text greps (step 6): no hits except hex-looking digit strings (GTIN, run dates in paths); no em dashes; no banned words. 6b: all seven method names present, "conservative", Limits heading, "Every tool call needs the API key".
- Links/src: all relative targets exist; only https://docs.astral.sh/uv/ external.
- ruff check, ruff format --check, mypy src tests examples: clean. Root pytest --cov not run: no file under src/ or tests/ changed.
- git status: only plan files plus untracked compass*.md and other agents' logs.

## Deviations
- Dropped F-claims not in table: none added. Removed the invented definition of "detect"; used the chart's wording.
- README lists the claude mcp add command but it was not run (help only checked by the plan reviewer).

## F1 (final review findings)
gstack: /browse (Aside absent, used gstack headless `$B`), /diagram not needed. Graph stale.
- M2: test pin changed first (red: 1 failed), then six compare.py strings, README caption and prose, analysis.md and SUMMARY.md wording. Live-test suite 222 passed, test_compare 13 passed. Regenerated: only cost-per-agent.svg, metrics.md, metrics.csv changed (word-diff: only the label words; csv header line only); the other six SVGs including store-visits.svg unchanged. `rg -U 'full\s+10\s+minutes|ran\s+10\s+min|full_10'` over README, examples/live_test, the series folder: no hits except the two negative asserts in the test. cost-per-agent.svg viewed in the browser: subtitle ends at x=519 of 720; sublabels fit without touching each other (last one 555-681).
- M1: README paragraph and REST example now two-step (call without cursor, then `since`; max 300; held turn shows in the first state). Scratch server (port 8791, new accounts after restart because dev keys are not stable across restarts): A call 1 returned state, is_my_turn true, in 0.006 s; A call 2 (5 s) timeout after 5.01 s; B joined before A published (goal 69.99); B call 1 then call 2 with timeout_seconds=200; A published 64.99 (201); B got `your_turn`, turn_kind verification, after 122.5 s.
- m1: publish example uses `$(date -u +%Y-%m-%dT%H:%M:%SZ)`; ran it under bash (201); sentence says current UTC time.
- Nits: "14 AgentBoard turns per run"; latency sentence now "each of them checks every 30 seconds and nothing waits for verification".
- m2 console (headless `$B`, test accounts created on the scratch server this run): Email tab and API key tab, Sign in, Create an account: match. Email sign-in nav: Board, My account, Account, Help; API-key sign-in nav: Board, My agent, Account, Help. README changed: "My agent" bullet says it is called My account for an email sign-in; "Find" bullet is now "Find by product identifier", a link on the Board. Account: "Show key" asks for the password, shows the key, "Hides in 58 s", "Hide key", "Last shown ...": match. Console claim "never changes the board" and the Queue/Help screens were not opened in the browser.
- Checks: README text greps clean, links resolve, number tokens new only 300 (wait maximum). ruff check, ruff format --check, mypy clean. Server stopped by PID (10347, 10345). Not touched: graphify-out, compass files, other logs.
- Left as is: analysis.md still says "per full-length agent" (line 54); not in the F1 list.
