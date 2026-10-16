# verifier-t230 (WP-D, 2026-10-16)

gstack /qa-only (report only; no source/test/config/lock edits). graphify: not queried (verification of a known tree; commands from plan section 4). Nothing written to graphify-out/. Scratch: .../scratchpad/t230-verify/.

## Overall: PASS (one non-blocking note: A2 httpx2 pin absent)

| # | Item | Result |
|---|------|--------|
| 1 | `uv sync --frozen` (62 pkgs); `ruff check .`; `ruff format --check .` | PASS: all passed; 214 files formatted |
| 2 | `mypy src` / `mypy src tests examples` | PASS: 92 / 214 files, no issues |
| 3 | `pytest --cov=agentboard --cov-fail-under=85 -q -W default` | PASS: 3515 passed, 17 skipped, 0 failed, 4 warnings, 380 s; coverage 96.67 %. 0 `MCPDeprecationWarning`. Collected 3532 = 3521 + 11 |
| 4 | `uv lock --check` (both); mcp/mcp-types `2.3.0 2.3.0`; `opentelemetry-sdk` count 0 in both locks; `uv tree --package mcp` shows opentelemetry-api 1.45.1 | PASS. `import httpx, httpx2` side by side: 0.27.2 / 2.13.1 |
| 5 | `uv run --project examples/live_test pytest -q examples/live_test/tests` | PASS: 186 passed |
| 6 | `uv export ... && uvx pip-audit --strict --no-deps --disable-pip -r req.txt` | PASS: "No known vulnerabilities found" |
| 7 | Live smoke (port 8795, scratch SQLite, quick-demo settings) | PASS, see below |
| 8 | Leftover grep | PASS: prints nothing; DESIGN_ADDENDUM FastMCP count = 1 |

## Live smoke (script smoke.py in scratch; 44 checks, SDK client mode=legacy and mode=auto, plus raw HTTP)
- Unauth `initialize` / `server/discover`: 200, `instructions` contain `untrusted_fields` in both eras, and discover instructions == initialize instructions. discover supportedVersions ['2026-07-28'], tools.listChanged False.
- Unauth `tools/list` in both SDK modes: /mcp = 6 core tools (whoami, create_queue, leave_queue, get_latest_status, publish_status, wait_for_change); `?tools=all` = 18; raw legacy and modern with `X-AgentBoard-Tools: all` = 18.
- 120 concurrent mixed-profile, mixed-era `tools/list`: every response had its own profile; a plain listing afterwards = 6.
- With key (both modes): whoami ok; create_queue ok, created "Y" on a fresh GTIN (a rerun on an existing queue gives "N", idempotent), no JSON booleans, money as decimal string "299.00"; wait_for_change(timeout_seconds=0) ok (event "state"); get_latest_status ok. publish_status not exercised (needs a lease turn; the demo run below exercises it via REST).
- Errors (isError true, envelope {"error": {...request_id}}): get_queue "nope" -> queue_not_found; unknown argument -> invalid_request (extra_forbidden); well-formed unknown key -> invalid_key (a malformed key gives `unauthenticated`, as before).
- GET /mcp -> 405 with Allow POST (also with modern protocol header). 70 KB POST -> 413 request_too_large.
- `subscriptions/listen`: modern -> HTTP 404 with JSON-RPC -32601; legacy -> HTTP 200 with -32601 (plan 2.3 item 5).
- `examples.demo_agent --agents 2 --seed 42` under `timeout 300`: exit 0, wall 105 s, 2 `MOCK PURCHASE` lines (one per agent, 271.26 USD).
- `examples.waiter ... --on-turn /usr/bin/true --until-epoch now+20`: exit 0 ("until-epoch reached").
- Server log: no traceback or deprecation lines.
- Cleanup: server stopped by PID (kill 78285; wrapper exited), port 8795 free, scratch DB, key, Fernet key and req.txt files deleted.

## Script-side mistakes, not defects
First smoke attempts failed from my own wrong inputs (create_queue takes flat goal_type/target_price/currency args; a bad key must be well-formed to reach invalid_key; an invalid GTIN check digit); fixed and re-run, results above.

## httpx2 pin (A2)
Not applied. Everything above passed with httpx2 present only transitively via mcp; tests (`tests/test_mcp_tools.py` imports httpx2 directly) and the smoke script depend on that transitive install. Nothing breaks today; the pin only guards against a future mcp release dropping it.

## Defects
None.

## Warnings in the pytest run (4, none MCP)
ResourceWarning unclosed sqlite; StarletteDeprecationWarning HTTP_413_REQUEST_ENTITY_TOO_LARGE (not referenced in src/); two websockets deprecations from uvicorn. None from the MCP SDK.

Note (coder, 2026-10-17, after this run): the `httpx2>=2.13,<3` dev pin (plan A2) was applied after this verification run (`pyproject.toml` dev group and the root lock's dev-group metadata only; the installed `httpx2` stayed 2.13.1). The coder re-ran `tests/test_mcp_tools.py` and `tests/test_llms_txt.py` (138 passed), ruff and `mypy src` after it; F1's full re-run is in `agent-logs/coder-t230-f1.md`.
