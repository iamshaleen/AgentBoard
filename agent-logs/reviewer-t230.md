# reviewer-t230 (Opus 5.5, 2026-10-16)

Task: independent code review of the T-230 uncommitted diff (MCP Python SDK 1.30.0 -> 2.3.0)
against `docs/PLAN_T230_mcp_sdk_v2.md` revision 3. Report only; no source, test, config, lock or
docs file was changed.

**Verdict: APPROVE WITH NITS.** No blocker, no major. Four minor and six nit findings, all docs or
test-strength; none changes runtime behaviour.

## Process
- gstack: `/review` (preamble OK, `SESSION_KIND: interactive`, run as a sub-agent). Core checklist
  passes (CRITICAL + INFORMATIONAL) and gate integrity done by hand on the T-230 hunks.
  `gstack-gate-diff main` was run but lists the whole branch against `main` (dozens of earlier
  files), so it is not a usable T-230 inventory; the gate read below covers the T-230 test hunks
  only. Not run: Review Army specialists (no sub-agents spawned, per the session rule), review-log
  persistence, the proactive-prompt onboarding block (a question for the human, not answerable
  from a sub-agent). `/codex` second opinion: not installed, so none.
- graphify: one `graphify query "mcp_server McpEndpoint build_server mount wiring lifespan
  session_manager"`; it confirmed `mount()` -> `wiring.lifespan()` -> `session_manager.run()`, but
  the graph predates T-230 (no `McpEndpoint` node), so the rest came from Read/grep of source and the
  installed SDK. `graphify-out/cache/last_query_stamp` restored with git; `graphify-out/` clean.
  Graph stale (unchanged by me; the coder already logged it).
- Scratch (not committed): `.../scratchpad/t230-review/` holds three mutation plugins and one probe
  test file.

## Evidence (all on the current tree)
| Check | Kind | Result |
|---|---|---|
| `uv run pytest -q tests/test_mcp_tools.py tests/test_llms_txt.py` | unit | 138 passed |
| `uv lock --check`, `uv lock --project examples/live_test --check` | static | consistent (65 / 46 pkgs); root lock records `httpx2>=2.13,<3` in the dev group |
| `uv run ruff check src tests`; `uv run mypy src tests` | static | clean; 185 files, no issues |
| Plan section 4 step 8 leftover grep | static | prints nothing |
| Mutation: ContextVar replaced by process-global state (`mut_global.py`) | unit + mutation | `test_listing_profile_does_not_leak_between_concurrent_requests` FAILS (good: requests really interleave under `gather`) |
| Mutation: `reset` made a no-op (`mut_noreset.py`) | unit + mutation | all profile tests still PASS (see N-1) |
| Mutation: `TransportSecuritySettings(...)` -> `None` (`mut_nosec.py`) | unit + mutation | DNS-rebinding test and transport-options test FAIL (good) |
| Probe: every one of the 18 tools called with no key, 2026 era, schema-valid args | in-process ASGI | all 18 -> `unauthenticated` envelope, HTTP 200 |
| Probe: tool raising `RuntimeError("secret-internal-detail /etc/passwd")`, 2026 era | in-process ASGI | `internal_error` envelope, no detail in body; no `mcp.*` log line, no log record carrying the key |
| Probe: 70 KB 2026-era POST | in-process ASGI | 413 `request_too_large` (our middleware, first) |
| Probe: unauthenticated method inventory, both eras | in-process ASGI | see "Open surface" below |

## Correctness against the installed 2.3.0 SDK (read: `mcp/server/mcpserver/server.py`, `tools/base.py`, `streamable_http_manager.py`, `_streamable_http_modern.py`, `shared/_context_streams.py`, `shared/jsonrpc_dispatcher.py`, `server/_otel.py`, `lowlevel/server.py`)
- **D1 ContextVar.** `McpEndpoint.__call__` (`server.py:334-339`) sets and resets in the same
  coroutine, in `try/finally`, so the reset runs on exceptions and cancellation and cannot raise
  "token created in a different Context". Legacy path: `StreamableHTTPServerTransport` writes
  through `ContextSendStream.send`, which snapshots `copy_context()` per message, and
  `JSONRPCDispatcher._spawn` runs the handler with `sender_ctx.run(...)`. Modern path:
  `serve_one` is awaited inline in the ASGI task (`_streamable_http_modern.py`, `json_response`
  branch). Each ASGI request is its own task, so no cross-request leakage; the global-state mutation
  proves the concurrency test can see a leak.
- **`call_tool` override.** Signature matches `MCPServer.call_tool(name, arguments, context=None)`;
  `_handle_call_tool` passes `context` positionally, so the override is reached (no extensions, so
  `_install_extension_interceptor` does not replace the handler).
- **Error envelope.** `Tool.run` raises `ToolError` (validation; deliberate) or
  `UnexpectedToolError` (subclass, crash) with `__cause__` set; "Unknown tool" is a cause-less
  `ToolError`. The override catches `ToolError`, maps the cause or returns `internal_error`, so
  v2's generic `CallToolResult(text=str(exc))` in `_handle_call_tool` is never reached. Only
  `MCPError` passes through (as in v1's `UrlElicitationRequiredError` carve-out); no tool raises it.
- **Unknown arguments.** `_unknown_arguments` still needed (`fn_metadata.arg_model` ignores extras);
  2026-era `extra_forbidden` and `amount_minor` pinned by `test_modern_errors_use_the_envelope`.
- **Transport options.** `streamable_http_app(streamable_http_path="/mcp", json_response=True,
  stateless_http=True, max_request_body_size=..., transport_security=...(False))`
  (`server.py:509-519`) builds `self._session_manager`; explicit `transport_security` skips the
  `host="127.0.0.1"` auto allow-list (`lowlevel/server.py:752-758`). The discarded Starlette app
  only adds `StreamableHTTPASGIApp`, which is a bare `session_manager.asgi_app` call, so
  `McpEndpoint` loses nothing (no auth middleware: `settings.auth` is None).
- **`subscriptions=False`** removes `on_subscriptions_listen`; `listChanged: false` in both eras.
  **`version=__version__`** and **`instructions`** reach `initialize` and `server/discover`
  (pinned).
- **Lifespan.** `wiring.lifespan` enters `mcp_server.session_manager.run()`; `mount()` hands the
  same manager instance to `McpEndpoint`. `session_manager.run()` also enters the low-level default
  lifespan; nothing of ours depends on it.
- **OTel (D4).** Span attributes: method, protocol version, request id, tool/prompt name. No
  headers, no arguments, no key. The exception-text caveat is unreachable while the override
  catches every tool failure (as C1 says).

## Open surface (probe, no key)
Legacy: `initialize`, `tools/list`, `ping`, `resources/list`, `resources/templates/list`,
`prompts/list` answer 200 with results (all empty except `initialize`/`tools/list`);
`resources/read`, `prompts/get` answer JSON-RPC errors; `server/discover`, `subscriptions/listen`,
`completion/complete`, `logging/setLevel`, `tasks/list` -> -32601.
Modern: `server/discover`, `tools/list`, `resources/list`, `resources/templates/list`,
`prompts/list` -> 200 (empty lists); `ping`, `initialize`, `subscriptions/listen`,
`completion/complete`, `logging/setLevel`, `tasks/list` -> 404/-32601.
No board data anywhere. The empty resource/prompt listings and `ping` already answered without a
key on 1.30.0 (FastMCP registered the same handlers); on 2.3.0 they also answer in the 2026 era.
Every tool call needs the key in both eras. See N-4.

## Dependencies
Root lock: mcp 2.3.0, + mcp-types 2.3.0, httpx2 2.13.1, httpcore2 2.13.1, httpx2-jsfetch 1.0
(emscripten only), opentelemetry-api 1.45.1, truststore 0.10.5; - httpx-sse. No stop-list package
moved; `httpx` 0.27 kept; `pydantic-settings` still a direct dependency. Live-test lock: same plus
removal of `pydantic-settings` 2.15.0 and `python-dotenv` 1.2.4; grep of `examples/` for
`pydantic_settings`, `BaseSettings`, `dotenv`, `load_dotenv`, `import mcp`, `from mcp` (`*.py`,
`*.toml`, `*.sh`, `.venv` excluded): 0 hits, so the removal is safe.

## Gate integrity (T-230 test hunks, read by hand)
- `tests/test_llms_txt.py` `_OPEN_MCP` gains `server/discover`: widens the open-surface contract,
  justified by D9 in the plan, plus a new no-key 2026 probe. Not a finding.
- `tests/test_mcp_tools.py` `TestRealMcpClient`: rewritten for the v2 client; every original
  assertion kept (name, core list, create Y, `queue_not_found`), new ones added, parametrized over
  both eras. Not a relaxation (N-2 notes one weak branch).
- `examples/live_test/tests/test_claude_code_chaos.py`: rename only, body unchanged.
No test removed, skipped, loosened or given a longer timeout.
Gate edits: 3 listed, 3 read, 0 findings.

## Findings

### Minor
**M-1 (minor) `docs/CHANGES_vs_main.md:212-215`: the Proof paragraph is stale.**
Problem: it says the verifier results are "pending at the time of writing"; WP-D has finished
(PASS, 3515 passed, 96.67 %, 44-check smoke). Plan C1 asked for the MEASURED numbers here.
Failure scenario: a reader of the branch summary sees no proof and goes hunting in logs.
Fix: replace with the measured numbers from `agent-logs/verifier-t230.md` (suite, coverage, smoke
check count, demo-agent exit 0 / 105 s).

**M-2 (minor) `docs/CHANGES_vs_main.md:191` and `:230`: two sections numbered "## 9."**
Problem: the new section is "## 9." placed before "## 8.", and the existing "## 9. What this change
does NOT do" keeps its number.
Failure scenario: cross-references by section number are ambiguous.
Fix: number the new section 10 and place it after the existing 9, or renumber the tail.

**M-3 (minor) `docs/CHANGES_vs_main.md:205`: "each is pinned by a test" is not true for two items.**
Problem: no test asserts that `initialize` no longer sends `capabilities.experimental`, and no test
pins legacy-era unknown method -> -32601 (only the modern `subscriptions/listen` 404/-32601 is).
Failure scenario: a later SDK change to either goes unnoticed while the doc claims a guard.
Fix: either soften to "pinned by a test where noted", or add two one-line asserts to
`test_server_identity_and_transport_options` (`"experimental" not in result["capabilities"]`) and a
legacy `mcp.rpc("bogus/method", {})` -> `error.code == -32601`.

**M-4 (minor) `agent-logs/verifier-t230.md:5, :33-35`: says the `httpx2` pin (A2) is "Not applied".**
Problem: the coder applied it afterwards (`pyproject.toml:32`, root lock dev group; `uv lock --check`
passes). The verifier's full-suite, coverage and pip-audit run predates the pin; the change is
lock-metadata only (same `httpx2` 2.13.1 already installed), and the coder re-ran the two affected
test files, ruff and mypy after it.
Failure scenario: the gate record contradicts the tree; a later reader thinks A2 is open.
Fix: append a one-line "A2 applied after this run (lock metadata only; affected tests re-run by the
coder)" to the verifier log, or re-run `pytest --cov` once before commit.

### Nits
**N-1 (nit) `tests/test_mcp_tools.py:1307`: the "lost reset" check cannot fail.**
Problem: the comment says "a lost reset would stick to 'all'", but every request sets the variable
before anything reads it, so a no-op `reset` changes nothing (mutation `mut_noreset.py`: test passes).
No runtime impact: each ASGI request is its own task. Fix: drop the comment's claim, or replace
with a direct test that calls `McpEndpoint` with a stub manager that raises and then asserts
`_LISTING_REQUEST.get() is None`.

**N-2 (nit) `tests/test_mcp_tools.py:1074`: legacy branch asserts only `!= MODERN_VERSION`.**
Plan B2 asked for "a handshake version". Fix: `assert client.protocol_version in
HANDSHAKE_PROTOCOL_VERSIONS` (`mcp_types/version.py:33`) or in an explicit tuple.

**N-3 (nit) `tests/test_mcp_tools.py` `test_server_identity_and_transport_options`: exact
`serverInfo == {"name", "version"}`.** A future SDK that emits an optional field (`title`,
`websiteUrl`) breaks it. Fine while the lock pins 2.3.0; consider asserting the two keys instead.

**N-4 (nit, pre-existing) `src/agentboard/web/llms_txt.py:49-50`: "on /mcp only initialize,
server/discover, tools/list".** `ping`, `resources/list`, `resources/templates/list` and
`prompts/list` also answer without a key (empty lists, no board data), as they did on 1.30.0 in the
2025 era. The test named `test_open_mcp_methods_are_exactly_the_ones_in_the_guide` only probes
tool calls, so it does not enforce "exactly". Fix (follow-up, length cap permitting): say "plus
empty resource/prompt listings and ping", or leave as is and rename the test's claim.

**N-5 (nit) `docs/DESIGN_ADDENDUM.md:990` (SEC-19 accepted-risk row) and `:776-777`:** still name
only `initialize`/`tools/list` as accepted open MCP methods. The §7.0 amendment line covers the
contract; add `server/discover` to the SEC-19 row for consistency. Plan C2 limited the ADDENDUM to two
edits, so this is a plan gap, not a coder deviation.

**N-6 (nit) `README.md:180, :640`:** still list only `initialize`/`tools/list` as open. This is the
logged D7 deferral (the `origin/main` README rewrite drops both lines); recheck at merge time.

## Plan conformance
A1-A15, B1-B5, C1-C5 implemented as written. Coder deviations: (1) A2 initially blocked, then
applied with the user's approval: resolved. (2) listen test sends valid params because empty params
give 400/-32602 before method lookup: justified (the SDK validates params first), and the 404/-32601
expectation still holds. (3) `server_time` ignored in the legacy-header comparison: justified
(per-call timestamp). (4) Only `TestRealMcpClient` and B5 test edits: confirmed by diff.
New tests went into `tests/test_mcp_tools.py` (`TestProtocolEras`, 10 tests), which the plan allowed.

No durable learnings beyond those already in the gstack learnings store (v2 per-request listing,
modern-era HTTP status mapping, graphify stamp restore).
