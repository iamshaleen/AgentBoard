# coder-t230 (Sonnet 5.5, 2026-10-16)

Task: implement WP-A, WP-B, WP-C of `docs/PLAN_T230_mcp_sdk_v2.md` (revision 3, approved). WP-D (live smoke) is the verifier's.

gstack: none fit code authoring (plan section 3). graphify: one `graphify query` attempt was blocked by the sandbox classifier together with a batch command; not retried. The plan gave exact file:line targets, so orientation came from Read/grep. `graphify-out/` untouched. **Graph stale** (src/, tests/, docs/ changed).

## Work per plan point
- A1/A3/A5: `pyproject.toml` `mcp>=2.3,<3`; mypy override adds `mcp_types.*`; `examples/live_test/pyproject.toml` `mcp>=2.3,<3`.
- A2 (httpx2 dev dependency, D8): NOT DONE. The permission classifier denied the edit adding `"httpx2>=2.13,<3"` to `[dependency-groups].dev` ("Untrusted Code Integration"). `httpx2` is still installed as an `mcp` dependency, so tests run. The line needs adding by the orchestrator/user, then `uv lock` (lock-only change: it only records the dev group).
- A4: `uv lock --upgrade-package mcp` + `uv sync`. Lock diff: mcp 1.30.0 -> 2.3.0; added httpcore2 2.13.1, httpx2 2.13.1, httpx2-jsfetch 1.0, mcp-types 2.3.0, opentelemetry-api 1.45.1, truststore 0.10.5; removed httpx-sse 0.4.3. No stop-list package moved.
- A5: `uv lock --project examples/live_test --upgrade-package mcp`: same set, plus removed pydantic-settings 2.15.0 and python-dotenv 1.2.4 (transitives of old mcp; nothing in live_test imports them).
- A6-A14: `server.py` and `mcp_server/__init__.py` ported exactly as written (`MCPServer`, `Ctx = Context[Any, Any]`, `structured_content`/`is_error`, `_LISTING_REQUEST` ContextVar, `McpEndpoint`, `call_tool(name, arguments, context)`, `version=__version__, subscriptions=False`, `streamable_http_app(...)` for the transport options, `Route("/mcp", endpoint=McpEndpoint(server.session_manager))`).
- A15: `wiring.py`, `tests/api_harness.py` unchanged; suite green.
- B1/B2: `TestRealMcpClient` rewritten with `httpx2` + `mcp.Client(streamable_http_client(...), mode=...)`, parametrized `legacy` / `auto`. `Client` accepts the transport directly (no `client.session` needed). Added a `server_info is not None` assert for mypy.
- B3: `Mcp.rpc(..., era="legacy"|"modern")`; default unchanged.
- B4: new class `TestProtocolEras` appended to `tests/test_mcp_tools.py` (chosen over a new file: it shares the fixtures and `Mcp` helper). 10 tests, all plan items incl. concurrency + post-gather plain listing, 404/-32601 listen, modern GET 405, transport options. Mutation-checked: `subscriptions=True` makes the discover and listen tests fail.
- B5: `llms_txt.py` wording + rewrap exactly as planned (13,496 chars; ruff check/format clean); `_OPEN_MCP` + modern `server/discover` probe in `tests/test_llms_txt.py`.
- C1-C3: CHANGES section "9. Changed: MCP Python SDK 1.30.0 -> 2.3.0 (T-230)" (inserted before section 8, numbered 9; no old names), ADDENDUM two edits, report.py comment, live-test README line, test renamed to `..._sdk_text_is_not`.

## Deviations
1. A2 not done (above).
2. `subscriptions/listen` test sends `{"notifications": {"toolsListChanged": true}}`: with empty params the SDK answers 400 `-32602` (params validated before method lookup), not 404. The 404/-32601 expectation holds with valid params.
3. Legacy-header test compares `whoami` results ignoring `server_time` (differs per call by microseconds).
4. Test edits justification: only `TestRealMcpClient` rewritten (v2 client API, same intent); `_OPEN_MCP` / probe per B5. No other existing test touched.

## Commands and results (final tree)
- `uv run pytest -q`: 3515 passed, 17 skipped (3532 collected = 3521 baseline + 11 new), 0 failures, ~219 s. After that run only a `# type: ignore` removal and formatting were changed in the test file; `tests/test_mcp_tools.py tests/test_llms_txt.py` re-run green.
- `uv run ruff check .`: All checks passed. `uv run ruff format --check .`: 214 files already formatted.
- `uv run mypy src`: no issues, 92 files. `uv run mypy src tests examples`: no issues, 214 files.
- `uv lock --check` and the live_test `--check`: consistent.
- `uv run --project examples/live_test pytest -q examples/live_test/tests`: 186 passed.
- Step 8 leftover grep: prints nothing; DESIGN_ADDENDUM FastMCP count: 1.
- Not run (verifier's): coverage gate, pip-audit, live smoke.

## Update: A2 applied
User approved the pin in chat. Added `"httpx2>=2.13,<3"` to `[dependency-groups].dev`; `uv lock` (65 packages, only the dev group recorded), `uv sync`, `uv lock --check` ok; tests/test_mcp_tools.py + tests/test_llms_txt.py 138 passed; ruff check clean; mypy src clean (92 files). Deviation 1 is void.

## F1 (follow-up)
See `agent-logs/coder-t230-f1.md`: 5 review fixes applied, full run 3517 passed / 17 skipped / 96.67 % coverage.
