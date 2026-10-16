# PLAN T-230: upgrade the MCP Python SDK from 1.30.0 to 2.3.0 (no behaviour change)

Status: FOR IMPLEMENTATION (architect, Opus 5.5, 2026-10-16). Reviewed with gstack
`/plan-eng-review` (report at the end; log `agent-logs/architect-t230.md`). Roles: coder Sonnet 5.5,
plan reviewer Opus 5.5, code reviewer Opus 5.5, verifier Sonnet 5.5.

**Revision 2 (architect, 2026-10-16), after the plan review (CHANGES REQUIRED, section "Plan review
(plan-reviewer-t230)" at the end; D1-D8 confirmed):**
1. D1 rationale, A9 docstring and R1 now cite the per-message context copy (the SDK's
   `ContextSendStream` and `JSONRPCDispatcher._spawn` on the 2025 path, the inline JSON handler on
   the 2026 path, and the SDK's own `auth_context_var`). The "relies on stateless" claim is dropped;
   the fallback is now "override `_handle_list_tools` and read `ctx.request`".
2. New decision D9: `server/discover` is a new open method. Record it as open in `/llms.txt`
   (length-neutral wording, the guide is 3 characters under its cap), DESIGN_ADDENDUM §7.0, and
   `tests/test_llms_txt.py` (`_OPEN_MCP` plus a 2026-era probe); new step B5 owns these. README lines
   180/640: explicit, logged deferral (D7; the `origin/main` README no longer has those lines).
3. B4 listen test and section 2.3 item 4: HTTP 404 with JSON-RPC `-32601`, through the raw
   `Mcp.rpc` helper.
4. Section 4 step 8: the grep now has an explicit list of expected matches; the live-test test name
   is renamed in WP-C (C3).
5. Section 4 step 7: the smoke server uses the README quick-demo settings; the demo agent runs under
   a 300 s timeout, and exit code 0 is the pass rule.
**Revision 3 (architect, 2026-10-16), after the re-review:** R2-1: B5 now gives the exact rewrap of
`llms_txt.py:50-51` (89 and 62 columns, count unchanged at 13,496) and adds a `ruff check` /
`ruff format --check` step for that file. R2-2: A8's comment no longer contains the old call
syntax; C1 must not name the old class or module, so `docs/CHANGES_vs_main.md` stays inside the step
8 grep (chosen over excluding it), and step 8 states the rule for new comments and docstrings.

Also taken from the optional suggestions (revision 2): the `McpEndpoint` sets the variable for every scope (no
untested branch), the concurrency test checks a plain listing afterwards, A4 lists the packages that
may move, D4 notes the span exception text, and R6 says to merge `origin/main` before WP-C.

User directive (binding, verbatim): "now upgrade to the latest mcp sdk in this worktree and verify
that everytjing works after the upgrade"

Goal: AgentBoard runs on `mcp` 2.3.0 (newest on PyPI, 2026-10-02; 1.x is security-fixes only) and
every client sees the same server as today. "Same" means: the tool set, schemas, results, errors,
auth, profiles, rate limits, instructions and limits are unchanged for a 2025-era client (what
Claude Code and every current client send), and the same contract holds for a 2026-07-28 client,
which v2 serves from the same `/mcp` endpoint. The only intended wire differences are listed in
section 2.3; each is a v2 default we cannot or should not keep, and each is decided in section 0.

Sources used (read this session, not from memory): the v2.3.0 migration guide and what's-new page
(`gh api "repos/modelcontextprotocol/python-sdk/contents/docs/migration.md?ref=v2.3.0"`,
`docs/whats-new.md`), release notes v2.0.0 to v2.3.0, the SDK pages `docs/run/opentelemetry.md` and
`docs/advanced/middleware.md`, and the installed 2.3.0 source (the uv cache from the orchestrator's
trial lock; paths below are relative to the `mcp` package, e.g. `server/mcpserver/server.py:427`).

## 0. Decisions (made by the architect; the user may overrule any of them)

| ID | Question | Decision | Why |
|---|---|---|---|
| D1 | How does `tools/list` keep its per-request `core` / `all` filter, now that `MCPServer.get_context()` is gone and `list_tools()` gets no context (`server/mcpserver/server.py:427-430`: `_handle_list_tools` calls `self.list_tools()` with no arguments)? | **A ContextVar set by our own ASGI endpoint**, read by our public `list_tools()` override. No private or provisional SDK API. | Options weighed: (a) override the private `_handle_list_tools(ctx, params)`; (b) a `MCPServer(middleware=[...])` hook (public but "provisional", and its own guide says "Observe with it; don't build on it", `docs/advanced/middleware.md:138`); (c) a ContextVar holding the HTTP `Request`, set in our endpoint before the request reaches the SDK, read by `list_tools()` (which the migration guide states is still what the protocol handler calls, "so subclass overrides still take effect"). (c) uses only stable surfaces, and the SDK carries ASGI-set context into handlers on purpose, per message: on the 2025 path the transport writes each inbound message through a `ContextSendStream` that snapshots `contextvars.copy_context()` on every `send()` (`shared/_context_streams.py:29-37`), and `JSONRPCDispatcher._spawn` starts the handler with `sender_ctx.run(...)` ("ASGI middleware (auth, OTel) sets contextvars on the task that wrote the message", `shared/jsonrpc_dispatcher.py:692-707`; the runner keeps that context for the opening request, `server/runner.py:655-708`); on the 2026 path with `json_response=True` the handler is awaited inline in the ASGI task (`server/_streamable_http_modern.py:465-471`). The SDK's own public `get_access_token()` depends on the same propagation (`auth_context_var`, a ContextVar set by ASGI middleware, `server/auth/middleware/auth_context.py:10-19`), so this is a maintained contract, not an accident of task spawning; it does not depend on stateless mode (it is tested only in stateless mode, which is all we run). Our code already relies on it (`get_request_id()` is a ContextVar read inside `call_tool`, `server.py:339`). Pinned by new tests in both eras and under concurrency (WP-B). Fallback if a test shows the value does not reach the handler: override the private `_handle_list_tools(ctx, params)` and read `ctx.request` (the channel `_request_of` already uses for auth), and say so in the coder log. Option (b) is not a fallback: it would still need a ContextVar to hand the request to `list_tools()`. |
| D2 | `subscriptions/listen` is served by default and makes 2026-era capabilities advertise `listChanged: true` (`server/lowlevel/server.py:596-598`). | **`MCPServer(..., subscriptions=False)`.** | We never send change notifications. With `False` the 2026 era advertises `listChanged: false`, the same as the 2025 era and as v1 today, and there is no open-ended unauthenticated SSE stream on `/mcp` to hold connections. |
| D3 | v2 reports an empty `serverInfo.version` (v1 reported the `mcp` package version, `1.30.0`). | **Pass `version=agentboard.__version__`** (`"0.1.0"`, `src/agentboard/__init__.py:5`). | Display-only field. An empty string is less useful than either; the SDK's version was never our version. One intended wire change (section 2.3). |
| D4 | OpenTelemetry tracing middleware is on by default (`server/lowlevel/server.py:451`). | **Keep the default.** No code. | Only `opentelemetry-api` is installed (no SDK, no exporter), so every span is a no-op and nothing is added to responses (migration guide, "OpenTelemetry is on by default"). Removing it needs the private `mcp.server._otel` import (`docs/run/opentelemetry.md:84`), which the SDK itself discourages. Span attributes are method, protocol version, request id and tool name; no headers, no Bearer key, no arguments. Verification checks the lock has no `opentelemetry-sdk`. One caveat for whoever later installs an exporter: an unexpected handler exception's text is recorded on the span (`server/_otel.py:57-59`); today our `call_tool` override catches every tool failure, so nothing reaches it (C1 mentions this in one line). |
| D5 | Default 4 MiB SDK body limit vs our `MAX_REQUEST_BODY_BYTES` (65536). | **Pass `max_request_body_size=settings.max_request_body_bytes`**, as today. | Same limit as v1; our own `BodyLimitMiddleware` (`app.py:549`) still answers first with the §12.3 `413 request_too_large`. |
| D6 | The live-test uv project (`examples/live_test/pyproject.toml`) also pins `mcp>=1.30,<2`, though nothing under `examples/` imports `mcp` (grep: 0 hits). | **Bump it to `mcp>=2.3,<3` and re-lock that project.** | The directive is "the latest mcp sdk in this worktree"; leaving a second 1.x lock contradicts it. Dropping the unused dependency is a separate cleanup (section 7, follow-up). |
| D7 | README edits. | **None; deferral logged.** | `README.md` names no SDK version or class. Two README lines do go stale with D9: `README.md:180` and `:640` say MCP `initialize`/`tools/list` are the open MCP methods. `origin/main` has a full README rewrite (`993cfbc`) in which neither line exists any more (`git show origin/main:README.md` has no `initialize` or `tools/list`), so editing them here would only add a merge conflict for text that disappears. Deferral recorded in `agent-logs/architect-t230.md`; if the merge keeps this worktree's README instead, add `server/discover` to both lines then. |
| D8 | Tests import `httpx2` directly (the v2 SDK client only takes `httpx2` clients). | **Declare `httpx2>=2.13,<3` in the dev dependency group.** | Import only what you declare (migration guide, "mcp.types moved"); it is already in the lock as an `mcp` dependency, so no new package. |
| D9 | v2 answers `server/discover` (2026-07-28 era) without credentials. AgentBoard's open-surface contract lists the open MCP methods as exactly `initialize` and `tools/list`: `/llms.txt` ("on /mcp only `initialize` and `tools/list`", `src/agentboard/web/llms_txt.py:49-50`), DESIGN_ADDENDUM §7.0 "complete list" (`docs/DESIGN_ADDENDUM.md:721-729`), README (`:180`, `:640`), and the test `_OPEN_MCP = ("initialize", "tools/list")` (`tests/test_llms_txt.py:282`). | **Record `server/discover` as an open MCP method**: schema and instructions only, the 2026-era twin of `initialize`. Edits in B5 (guide, test) and C2 (ADDENDUM amendment line); README deferred (D7). | It serves no board data (supported versions, capabilities, instructions; `server/lowlevel/server.py:672-687`), exactly like `initialize`. Hiding it would mean replacing the SDK's discover handler and breaking 2026 clients' discovery; leaving the docs as they are would make the "complete list" false. |

## 1. Where the SDK touches AgentBoard (verified against source, 2026-10-16)

| File:line | Today (1.30.0) | Breaks on 2.3.0 because |
|---|---|---|
| `pyproject.toml:17` | `"mcp>=1.30,<2"` | pin |
| `pyproject.toml:68-70` | mypy override `module = ["mcp.*", "aiosqlite.*"]` | v2 adds the `mcp_types` package (both ship `py.typed`; the override is `ignore_missing_imports` only) |
| `uv.lock:449-450` | `mcp 1.30.0` | lock |
| `examples/live_test/pyproject.toml` (dependencies) and its `uv.lock:28, 291-292` | `mcp>=1.30,<2`, `mcp 1.30.0` | D6 |
| `src/agentboard/mcp_server/__init__.py:13` | `from mcp.server.fastmcp import FastMCP` | module removed (`ModuleNotFoundError`) |
| `src/agentboard/mcp_server/__init__.py:20-35` `mount()` | `server.streamable_http_app()` then `app.router.routes.append(starlette_app.routes[0])` | transport options now go to `streamable_http_app(...)`; see WP-A |
| `src/agentboard/mcp_server/server.py:44-48` | imports `Context, FastMCP` (`mcp.server.fastmcp`), `ToolError` (`mcp.server.fastmcp.exceptions`), `TransportSecuritySettings`, `CallToolResult, TextContent, Tool` (`mcp.types`) | first two modules renamed to `mcp.server.mcpserver[.exceptions]`; the others are unchanged paths (`mcp.types` is a permanent alias of `mcp_types`) |
| `server.py:223` | `Ctx = Context[Any, Any, Any]` | `Context` now has two type parameters (`server/mcpserver/context.py:32`): `TypeError` at import |
| `server.py:274-278` `_request_of` | `ctx.request_context.request` | still works: `Context.request_context` (`context.py:102`) returns `ServerRequestContext` whose `request` is the Starlette request on both eras (`server/runner.py:322-336`, `server/_streamable_http_modern.py` `message_metadata=ServerMessageMetadata(request_context=request)`). No change. |
| `server.py:281-286` `_result` | `CallToolResult(content=..., structuredContent=..., isError=...)` | camelCase kwargs still construct (aliases) but the fields are snake_case now; use `structured_content=`, `is_error=` so strict mypy with the pydantic plugin is clean. Wire stays camelCase. |
| `server.py:307-318` `_BoardMCP._listing_request` | `self.get_context().request_context.request` | `get_context()` removed (D1) |
| `server.py:320-325` `list_tools` override | filters by `profile_of(...)` | still called by `_handle_list_tools` (`server/mcpserver/server.py:427-430`); body unchanged |
| `server.py:327-336` `_unknown_arguments` | `self._tool_manager.get_tool(name)`, `tool.fn_metadata.arg_model.model_fields` | still present in 2.3.0 (`server/mcpserver/server.py:200`, `tools/tool_manager.py:31`, `tools/base.py:43`); the arg model still ignores extras (`utilities/func_metadata.py:112` has no `extra="forbid"`), so our check is still needed. Same private attribute as in v1; no change. |
| `server.py:338-366` `call_tool` override | `call_tool(self, name, arguments)` | v2 calls `self.call_tool(params.name, params.arguments or {}, context)` (`server/mcpserver/server.py:440-441`): a 2-argument override raises `TypeError`, which v2 turns into a plain-text `isError` result. Must take `context`. |
| `server.py:416-430` `build_server` | constructor gets `stateless_http`, `json_response`, `streamable_http_path`, `max_request_body_size`, `transport_security` | these moved to `streamable_http_app(...)` (`server/mcpserver/server.py:1288-1300`); the constructor rejects them |
| `server.py:470` | `server._tool_manager.list_tools()` then `tool.parameters = slim_schema(...)` | unchanged in 2.3.0 (`tools/tool_manager.py:35`) |
| `server.py:475, 495, 579, 636, 705, 736` | `server: FastMCP[Any]` annotations | rename |
| `src/agentboard/wiring.py:209-211` | `mcp_server.session_manager.run()` in the lifespan | unchanged API (`server/mcpserver/server.py:314`, `server/streamable_http_manager.py:131`); exists once `streamable_http_app()` has been called |
| `tests/api_harness.py:78-95` `running_mcp` | `app.state.mcp_server.session_manager.run()` | unchanged |
| `tests/test_mcp_tools.py:26-27, 1036-1061` `TestRealMcpClient` | `from mcp import ClientSession`, `streamable_http_client(..., http_client=httpx.AsyncClient)` yielding 3 streams, `init.serverInfo`, `.isError`, `.structuredContent` | v2: `streamable_http_client` takes an `httpx2.AsyncClient` and yields 2 streams; `Client` replaces `ClientSession` + `initialize()`; snake_case fields |
| `tests/test_mcp_agent_view.py:378, 386` | `server._tool_manager.list_tools()`, `tool.parameters` | unchanged |
| `examples/live_test/claude_code/report.py:718`, `examples/live_test/claude_code/README.md:256` | comment/text "FastMCP's own argument-validation error text"; the matched string `"Error executing tool"` | v2 still emits that prefix (`tools/base.py:156, 161`); wording only |
| `docs/DESIGN_ADDENDUM.md:831` | "≥ the release providing `FastMCP` + streamable HTTP" | wording |

Not touched by the SDK (checked): `app.py` (`McpMethodGuardMiddleware` 405 for non-POST `/mcp`,
`BodyLimitMiddleware`), every tool body, `agent_view.py`, `schema_slim.py`, the REST API, the
waiter and demo agent (REST only), `src/agentboard/web/llms_txt.py` (describes `initialize` and
`tools/list` as open, still true). All 18 tools are `async def` (18 `@server.tool`, all `async`),
so v2's "sync handlers run on a worker thread" does not apply. No schema carries `x-mcp-header`
(grep `src`: 0), so the 2.3.0 registration check passes.

## 2. What v2 changes, and what we do about each

### 2.1 Era routing (how the same `/mcp` serves both protocols)

```
POST /mcp ─► AgentBoard ASGI middleware (request id, BodyLimit 413, McpMethodGuard 405, ...)
         ─► McpEndpoint (NEW, WP-A): _LISTING_REQUEST.set(Request(scope))
         ─► session_manager.handle_request ─► RequestBodyLimitMiddleware (same limit)
              │
              ├─ header MCP-Protocol-Version absent, or a handshake version (2024-11-05..2025-11-25)
              │     ─► legacy stateless path (streamable_http_manager.py:206): fresh transport per
              │        POST, "born ready" (no initialize needed), task spawned in the request's
              │        context ─► JSONRPCDispatcher ─► ServerRunner ─► handler
              │
              └─ header = 2026-07-28 (or any non-handshake value)
                    ─► handle_modern_request (_streamable_http_modern.py:404): transport security
                       (Content-Type check; DNS rebinding off), Accept check, body classified
                       (needs params._meta protocolVersion + clientCapabilities, Mcp-Method,
                       Mcp-Name headers), json_response ─► serve_one in the ASGI task ─► handler

handler: tools/list ─► _BoardMCP.list_tools() reads _LISTING_REQUEST ─► profile_of ─► core|all
         tools/call ─► _BoardMCP.call_tool(name, args, context) ─► unknown-arg check ─► super()
                       ─► tool fn ─► run(): auth (Bearer per call) ─► rate limit ─► operation
         server/discover (2026 only) ─► SDK default: supportedVersions, capabilities, instructions
         initialize (2025 only) ─► SDK: serverInfo{name, version}, capabilities, instructions
```

### 2.2 Behaviour we keep, and how

| Contract | 2025 era | 2026-07-28 era | How it holds |
|---|---|---|---|
| `initialize`, `tools/list` open (and `server/discover`, the new 2026 twin of `initialize`, D9); credentials ignored | yes | yes | no auth in those handlers; auth lives in `run()` per tool call |
| Bearer API key per call, `X-AgentBoard-Agent`, session token refused | yes | yes | `_request_of` gets the Starlette request on both paths |
| `core` default, `?tools=all` / `X-AgentBoard-Tools: all` | yes | yes | D1 |
| Every tool callable in every profile | yes | yes | v2 checks `Mcp-Param-*` headers with `_tool_input_schema` (by name, before middleware, `server/mcpserver/server.py:432-435`), not via `tools/list` |
| Unknown arguments -> `invalid_request` / `extra_forbidden` | yes | yes | `_unknown_arguments` unchanged |
| §12.3 envelope as tool error (`isError`), `structuredContent` + JSON text block | yes | yes | our override catches `ToolError` (v2's `UnexpectedToolError` is a subclass, `__cause__` = original exception, `tools/base.py:152-213`) and returns our own `CallToolResult`; v2's generic "Error executing tool" text never reaches the client because nothing escapes our override |
| Y/N booleans, decimal-string money | yes | yes | tool layer unchanged |
| Server `instructions` | in `initialize` | in `server/discover` (`server/lowlevel/server.py:683-687`) | `instructions=_INSTRUCTIONS` kept on the constructor (keyword; v2 inserted `title`/`description` before it positionally) |
| POST-only `/mcp` | 405 by our guard | 405 by our guard | `app.py:305` runs before the SDK |
| Body limit | ours 413 first, SDK same value | same | D5 |
| DNS-rebinding protection off | yes | yes | explicit `TransportSecuritySettings(enable_dns_rebinding_protection=False)` on `streamable_http_app` (without it, v2 auto-enables a localhost-only Host allow-list because the app builder defaults `host="127.0.0.1"`, `server/lowlevel/server.py:752-758`, and every real hostname would get `421`) |
| Stateless, JSON responses, no `Mcp-Session-Id` | yes | yes (2026 has no sessions) | `stateless_http=True, json_response=True` on `streamable_http_app` |
| Rate limits | yes | yes | `require_rate_limit` in `run()` |

### 2.3 Intended wire differences (each decided in section 0, each pinned by a test)

1. `initialize` `serverInfo.version`: `"1.30.0"` -> `"0.1.0"` (D3).
2. `initialize` no longer sends `capabilities.experimental: {}` when empty (2.3.0 release note
   #3614); every other capability key is as before. Clients must treat it as optional; none of ours
   read it.
3. The 2026-07-28 era is new (it did not exist on 1.30.0): `server/discover` and stateless calls
   without `initialize` under `MCP-Protocol-Version: 2026-07-28`. Its results carry the SDK's
   `_meta` server-info stamp and `resultType: "complete"` (`server/runner.py:387-394`), as the spec
   requires.
4. `subscriptions/listen` is NOT served (D2). On the 2026 path the answer is **HTTP 404** with a
   JSON body carrying JSON-RPC error `-32601 Method not found` (`ERROR_CODE_HTTP_STATUS[METHOD_NOT_FOUND]
   = 404`, `shared/inbound.py:308-317`, applied by `_write` in `server/_streamable_http_modern.py`),
   and the response completes (no stream).
5. Unknown JSON-RPC methods now answer `-32601` instead of v1's `-32602` (migration guide,
   "Unknown request methods now return -32601"); on the 2026 path also with HTTP 404, on the 2025
   path with HTTP 200 as before.
6. `server/discover` is a new open method (D9): the open MCP methods are now `initialize`,
   `tools/list` and `server/discover`; `/llms.txt` and DESIGN_ADDENDUM §7.0 say so (B5, C2).

## 3. Work packages

Tree green after each package. WP-A is one package because the dependency bump alone breaks the
import (no green state in between). WP-B and WP-C have disjoint files and may run in parallel after
WP-A. No commits, branches or pushes (the orchestrator commits). Do not touch `graphify-out/`;
every log notes "graph stale". Leave `compass.md`, `compass_artifact_*.md` and the uncommitted
`CLAUDE.md` edit alone.

```
WP-A (deps + server port)  ──┬─► WP-B (tests)  ─┐
       coder Sonnet 5.5      └─► WP-C (docs)   ─┴─► code review (Opus 5.5: /review, /cso) ─► WP-D (verifier Sonnet 5.5: /qa-only)
```

gstack per role: coder: none fits code authoring (say so in the log; `/careful` before the re-lock is
optional); code reviewer: `/review` plus `/cso` (auth and transport-security wiring change);
verifier: `/qa-only` (report only) and `/test-audit` on the new tests; graphify for orientation only.

### WP-A: dependencies and the server port (coder)

Owns: `pyproject.toml`, `uv.lock`, `examples/live_test/pyproject.toml`, `examples/live_test/uv.lock`,
`src/agentboard/mcp_server/server.py`, `src/agentboard/mcp_server/__init__.py`, and
`tests/test_mcp_tools.py` for B1-B2 only (see the note before "Verify WP-A").
Read-only check: `src/agentboard/wiring.py`, `tests/api_harness.py`.

A1. `pyproject.toml` `[project].dependencies`: `"mcp>=1.30,<2"` -> `"mcp>=2.3,<3"`. Keep
    `httpx>=0.27,<0.28` (our own code and tests use it; v2 no longer pulls it in), keep
    `pydantic-settings` (`config.py` uses it; v2 dropped it), keep the `starlette` floor and its
    comment (still a transitive dependency of FastAPI and MCP).
A2. `pyproject.toml` `[dependency-groups].dev`: add `"httpx2>=2.13,<3"` (D8).
A3. `pyproject.toml` `[[tool.mypy.overrides]]`: `module = ["mcp.*", "mcp_types.*", "aiosqlite.*"]`.
A4. Re-lock: `uv lock --upgrade-package mcp`, then `uv sync`. Expected lock diff, and nothing else:
    `mcp` 1.30.0 -> 2.3.0; added `mcp-types` 2.3.0, `httpx2` 2.13.1, `httpcore2`, `httpx2-jsfetch`,
    `opentelemetry-api` 1.45.1, `truststore` (plus their own small dependencies, if any); removed
    `httpx-sse`; `sse-starlette` only if its floor (>=3.0.0) forces it. Anything outside the stop list
    below may move as a transitive dependency (for example `idna`, `certifi`, `httpcore2`,
    `truststore`); record those moves in the log, do not stop for them. If uv wants to move
    `fastapi`, `starlette`, `uvicorn`, `pydantic`, `httpx` or `sqlalchemy`, stop and report (do not
    widen our pins). Never hand-edit a lock. Check `uv lock --check`.
A5. `examples/live_test/pyproject.toml`: `"mcp>=1.30,<2"` -> `"mcp>=2.3,<3"` (D6); then
    `uv lock --project examples/live_test --upgrade-package mcp` and
    `uv lock --project examples/live_test --check`. Its `httpx>=0.28.1` stays (no conflict: v2 does
    not depend on `httpx`).
A6. `server.py` imports (lines 44-48) become:
    `from mcp.server.mcpserver import Context, MCPServer`;
    `from mcp.server.mcpserver.exceptions import ToolError`;
    `from mcp.server.transport_security import TransportSecuritySettings` (unchanged);
    `from mcp.types import CallToolResult, InputRequiredResult, TextContent` and
    `from mcp.types import Tool as MCPTool`; add `from contextvars import ContextVar`,
    `from starlette.types import Receive, Scope, Send` (or the FastAPI re-exports),
    `from mcp.server.streamable_http_manager import StreamableHTTPSessionManager` (type only), and
    `from agentboard import __version__`.
A7. `server.py:223`: `Ctx = Context[Any, Any]`.
A8. `server.py` new module state next to `profile_of` (after line 257):
    `_LISTING_REQUEST: ContextVar[Request | None] = ContextVar("agentboard_mcp_request", default=None)`
    with a comment: set by `McpEndpoint` for the HTTP request in progress, read only by
    `_BoardMCP.list_tools` (D1; v2 has no ambient request context). Do not write the old call
    syntax in the comment: section 4 step 8 greps `src` for it.
A9. `server.py` new class `McpEndpoint` (after A8): a plain ASGI app holding the session manager.
    `__call__(scope, receive, send)`: `token = _LISTING_REQUEST.set(Request(scope))` for every
    scope (a Starlette `Route` only ever passes `http` scopes, so there is no branch to leave
    untested; `Request(scope)` does not take `receive`, so the body is never read here), then
    `await self._manager.handle_request(scope, receive, send)`, and `_LISTING_REQUEST.reset(token)`
    in `finally`. Docstring: why (D1), and how the value reaches the handler: on the 2025 path the
    SDK copies the writer's context per message (`ContextSendStream.send` snapshots
    `contextvars.copy_context()`, `mcp/shared/_context_streams.py:29-37`; `JSONRPCDispatcher._spawn`
    runs the handler in that context, `mcp/shared/jsonrpc_dispatcher.py:692-707`); on the 2026 path
    with `json_response=True` the handler is awaited inline in this task
    (`mcp/server/_streamable_http_modern.py:465-471`). Name the SDK's own reliance on it
    (`auth_context_var` / `get_access_token()`, `mcp/server/auth/middleware/auth_context.py:10-19`).
    Do not write that it depends on stateless mode; it is tested in stateless mode, which is the
    only mode this server runs.
    `profile_of` stays lazy: it runs only on `tools/list`, so the `mcp.tools_profile_unknown` log
    line keeps firing only for listings, as today.
A10. `server.py:281-286` `_result`: `CallToolResult(content=[...], structured_content=payload,
     is_error=is_error)`.
A11. `server.py:307-366` `_BoardMCP(MCPServer[Any])`: docstring "`MCPServer`" instead of
     "`FastMCP`". `_listing_request()` returns `_LISTING_REQUEST.get()` (drop the `get_context()`
     try/except). `list_tools` and `_unknown_arguments`: no change. `call_tool(self, name: str,
     arguments: dict[str, Any], context: Context[Any, Any] | None = None) -> CallToolResult |
     InputRequiredResult`: same body, `return await super().call_tool(name, arguments, context)`.
     The `ToolError` mapping by `__cause__` stays as is (verified against 2.3.0, section 2.2).
A12. `server.py:416-472` `build_server(app) -> MCPServer[Any]`: construct
     `_BoardMCP(name="AgentBoard", instructions=_INSTRUCTIONS, version=__version__,
     subscriptions=False)` (keywords only, D2, D3); keep the registration calls and the schema
     slimming loop; then, last, call `server.streamable_http_app(streamable_http_path="/mcp",
     json_response=True, stateless_http=True,
     max_request_body_size=settings.max_request_body_bytes,
     transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))` and
     discard the returned Starlette app. Comment: this builds `server.session_manager` with the
     transport options (they moved off the constructor in v2); keep the existing DNS-rebinding
     comment and add that passing `transport_security` explicitly also stops v2's localhost
     auto-allow-list. Docstring: "Create the MCP server (stateless streamable HTTP, JSON
     responses) with every tool registered and its session manager built."
A13. `server.py:475, 495, 579, 636, 705, 736`: `server: MCPServer[Any]`.
A14. `mcp_server/__init__.py`: import `MCPServer` from `mcp.server.mcpserver`, `McpEndpoint` from
     `.server`, `Route` from `starlette.routing`. `mount(app) -> MCPServer[Any]`: `server =
     build_server(app)`; `app.router.routes.append(Route("/mcp", endpoint=McpEndpoint(
     server.session_manager)))`; `app.state.mcp_server = server`. The route is still a plain route
     (no `app.mount`, so no trailing-slash redirect); an ASGI-callable endpoint means Starlette
     passes every method through, as with v1's `routes[0]` (the guard answers non-POST). This also
     drops the reach into the SDK's private route list. Update the module docstring (ARCHITECTURE
     §13: "official `mcp` SDK v2 (`MCPServer`), streamable HTTP, both protocol eras").
A15. `wiring.py:209-211` and `tests/api_harness.py:78-95`: no change; confirm by running the suite.

`tests/test_mcp_tools.py` imports the removed `ClientSession` API at module level (line 26), so the
whole file fails to collect on 2.3.0. WP-A's coder therefore also applies B1 and B2 (the import lines
and `TestRealMcpClient`) in the same pass; the rest of WP-B follows.

Verify WP-A: section 4 commands 1-6. Every existing test passes with its assertions unchanged
(only `TestRealMcpClient` is rewritten, B2).

### WP-B: tests (coder; B1-B2 in the WP-A pass)

Owns: `tests/test_mcp_tools.py` (new tests may go in a NEW `tests/test_mcp_protocol_eras.py` to keep
the 1,200-line file from growing; the coder picks one and says which), and for B5 (D9)
`src/agentboard/web/llms_txt.py` (the auth paragraph only) and `tests/test_llms_txt.py` (the guide
wording and its test change together). No other test file changes.
Every existing test keeps its assertions; the only rewrite is B2 (same intent, v2 client API).

B1. `tests/test_mcp_tools.py:26-27`: replace `from mcp import ClientSession` and the old
    `streamable_http_client` import with `import httpx2`, `from mcp import Client`,
    `from mcp.client.streamable_http import streamable_http_client`. Module docstring line 5-6:
    "one test drives the real `mcp` SDK v2 client end to end, in both protocol eras".
B2. `TestRealMcpClient.test_official_sdk_client_can_use_the_server` (`:1036-1061`): parametrize
    `mode` over `"legacy"` (2025 handshake) and `"auto"` (probes `server/discover`, so 2026-07-28
    against our server). Build `httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
    base_url="http://test", headers=alice.headers)`, pass it to `streamable_http_client(
    "http://test/mcp", http_client=http)` and that transport to `Client(transport, mode=mode)`.
    Assert: `client.protocol_version` is `"2026-07-28"` for auto and a handshake version for legacy;
    `client.server_info.name == "AgentBoard"`; `"untrusted_fields" in client.instructions`;
    `[t.name for t in (await client.list_tools()).tools] == list(CORE)`; `create_queue` ->
    `not result.is_error`, `result.structured_content["created"] == "Y"`; `get_queue("nope")` ->
    `is_error` and `structured_content["error"]["code"] == "queue_not_found"`. If `Client` does not
    accept the transport context manager directly in 2.3.0, use `client.session` per the migration
    guide and say so in the log.
B3. Raw 2026-era helper: extend `Mcp.rpc` with a keyword `era: Literal["legacy", "modern"] =
    "legacy"`. For `"modern"`: headers `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method: <method>`,
    `Mcp-Name: <params["name"]>` for `tools/call`; params get `_meta` with
    `io.modelcontextprotocol/protocolVersion: "2026-07-28"` and
    `io.modelcontextprotocol/clientCapabilities: {}` (`mcp_types/_types.py:53, 62`). Existing callers
    are unchanged (default `legacy`, no header, exactly today's requests).
B4. New tests, each against the in-process app (`running_mcp`), each with its regression:
    * `test_discover_is_open_and_carries_the_instructions`: modern `server/discover` with no key,
      with a bad key and with a session token -> 200; `result.instructions` equals the legacy
      `initialize` instructions byte for byte; `"2026-07-28" in result.supportedVersions`;
      `result.capabilities.tools.listChanged is False` (D2). Fails if instructions move off the
      constructor or subscriptions get re-enabled.
    * `test_modern_listing_profiles`: modern `tools/list` default -> `CORE`; `?tools=all` ->
      `TOOL_NAMES`; header `X-AgentBoard-Tools: all` -> `TOOL_NAMES`; `?tools=everything` -> `CORE`;
      credentials (none, key, session token, bad key) change nothing. Mirrors the legacy tests at
      `:256` and `:1151` for the new era. Fails if D1 breaks on the inline (modern) path.
    * `test_listing_profile_does_not_leak_between_concurrent_requests`: `asyncio.gather` of 10
      `tools/list` calls alternating `core` / `all`, mixed eras; each answer matches its own request.
      Then one more `tools/list` with no profile, after the gather, must return `CORE` (catches a
      lost `reset`, which the gather alone may not). Fails if the ContextVar is replaced by shared
      state or the reset is lost.
    * `test_modern_tools_call_without_initialize`: with alice's key, modern `whoami`,
      `create_queue`, `wait_for_change(timeout_seconds=0)`, `get_latest_status` succeed; the
      `structuredContent` of `get_queue` and `get_latest_status` equals the legacy-era result for the
      same queue (same server state), and `content[0].text` is `json.dumps` of it. Fails on any
      era-specific result shaping.
    * `test_modern_errors_use_the_envelope`: modern `get_queue("nope")` -> `isError`, envelope
      `queue_not_found` with `request_id`; missing key -> `unauthenticated`; unknown argument ->
      `invalid_request` with `errors[0].type == "extra_forbidden"`; `amount_minor` on `set_goal` ->
      refused as unknown (mirrors `test_money.py:438`). HTTP status 200 in each case.
    * `test_legacy_client_with_a_protocol_header`: `MCP-Protocol-Version: 2025-06-18` (what a
      2025 client sends after `initialize`) on `tools/list` and a `whoami` call -> same results as
      header-less. Fails if era routing misclassifies handshake versions.
    * `test_subscriptions_listen_is_not_served`: modern `subscriptions/listen` with
      `Accept: application/json, text/event-stream`, sent through the raw `Mcp.rpc(...,
      era="modern")` helper (NOT `Mcp.tools` / `Mcp.call`, which assert HTTP 200,
      `tests/test_mcp_tools.py:147, 155`) -> **HTTP 404**, `Content-Type: application/json`, body
      `error.code == -32601`, and the response completes (no open stream; section 2.3 item 4).
      Fails if D2 is dropped (the method would then be served as an SSE stream).
    * `test_no_session_and_no_dns_rebinding_check`: legacy and modern POSTs with `Host: evil.example`
      and `Origin: http://evil.example` -> 200 (protection off, today's behaviour) and no
      `mcp-session-id` response header. Fails if `transport_security` is dropped (v2 would then 421).
    * `test_server_identity_and_transport_options`: legacy `initialize` -> `serverInfo ==
      {"name": "AgentBoard", "version": agentboard.__version__}` (D3, intended change 2.3.1);
      and `app.state.mcp_server.session_manager` has `stateless is True`, `json_response is True`,
      `max_request_body_size == get_settings().max_request_body_bytes`,
      `security_settings.enable_dns_rebinding_protection is False`. These four moved from the
      constructor to `streamable_http_app` in v2; a dropped keyword silently changes behaviour, and
      this is the cheapest test that catches it (public attributes per the migration guide,
      "session manager ... unchanged").
    * Modern-era `GET /mcp` (with the 2026 header) -> 405 from our guard: add one parametrized row
      to the existing check at `tests/test_llms_txt.py:390` only if that file is free; otherwise add
      it to the new eras test file.
B5. D9, the open-method contract (`server/discover`):
    * `src/agentboard/web/llms_txt.py:49-50`: "on /mcp only\n`initialize` and `tools/list`." becomes
      "on /mcp only\ninitialize, server/discover, tools/list." The guide (email-on variant,
      `LLMS_TXT`) is **13,497 characters against a 13,500 cap** (`tests/test_llms_txt.py:34, 159`)
      [measured 2026-10-16], so the edit must be length-neutral. This change is +10 characters;
      take them back elsewhere in the guide: "every other /v1 route" -> "other /v1 routes" (-5, line 50)
      and, in the MCP profiles bullet, "Tools are callable by name." -> "All callable by name." (-6,
      line 40), net -1 (13,496). Any other trim is fine if both variants stay <= 13,500 and every
      phrase a test pins stays (checked: `"/api/queues/{id}"`, `"none of them serves board data"`,
      `"only when the server enables API docs"`, `"every MCP tool call"`, `"Getting a key: a PERSON
      signs up at /"`, `"always 410"` in `tests/test_auth.py`; run `tests/test_llms_txt.py`,
      `tests/test_skill_md.py`, `tests/test_auth.py`). No test pins the guide's hash or full body.
    * Rewrap (ruff E501, `line-length = 100` applies inside the template string too): after the
      edits, line 50 would be 104 columns. Move "the HTML pages" to the next line, so lines 50-51
      read exactly
      `initialize, server/discover, tools/list. Everything else needs the key: other /v1 routes,`
      (89 columns) and `the HTML pages /api and /api/queues/{id}, every MCP tool call.` (62).
      A line break only swaps a space for a newline, so the count stays 13,496. Lines 46-49 are
      unchanged. Check: `uv run ruff check src/agentboard/web/llms_txt.py` and
      `uv run ruff format --check src/agentboard/web/llms_txt.py` pass.
    * `tests/test_llms_txt.py:282`: `_OPEN_MCP = ("initialize", "tools/list", "server/discover")`
      (the loop at `:320` then checks the guide names it).
    * `tests/test_llms_txt.py:397` `test_open_mcp_methods_are_exactly_the_ones_in_the_guide`: add a
      2026-era `server/discover` probe with no key (headers `MCP-Protocol-Version: 2026-07-28`,
      `Mcp-Method: server/discover`; params `_meta` with the two envelope keys as in B3) -> HTTP 200
      and `result.instructions` present. The rest of the test (every tool call without a key ->
      `unauthenticated`) stays as is.
B6. No change expected in `tests/test_mcp_agent_view.py`, `test_parity.py`, `test_money.py`,
    `test_error_format.py`, `test_accounts_auth.py`, `test_chaos_offline.py` and the other raw JSON-RPC
    users (they speak the wire format, which is unchanged). If one fails, the failure is a
    behaviour change to report, not a test to edit; any edit needs a one-line justification in the
    coder log.

### WP-C: docs and wording (coder; parallel with WP-B)

Owns: `docs/CHANGES_vs_main.md`, `docs/DESIGN_ADDENDUM.md` (the §7.0 amendment line and line 831
only), `examples/live_test/claude_code/report.py` (line 718 comment only),
`examples/live_test/claude_code/README.md` (line 256 only),
`examples/live_test/tests/test_claude_code_chaos.py` (the test name at line 481 only).

C1. `docs/CHANGES_vs_main.md` (write the class rename as "the SDK's server class is now
    `MCPServer`"; do not write the old class or module name, so the step 8 grep needs no exclusion
    for this file): add a section "Changed: MCP Python SDK 1.30.0 -> 2.3.0 (T-230)" for a
    reader who does not know the code: why (1.x maintenance only), what stays the same (section 2.2
    as a short list), the intended differences (section 2.3), the 2026-07-28 era now served, D2, D4
    in one line each, D9 (the new open `server/discover`), one line on D4's span caveat
    (`server/_otel.py:57-59` records an unexpected exception's text if an exporter is ever
    installed), and the proof labels (MEASURED: suite and smoke numbers from WP-D). Its header
    rows compare against `e27b746`, which is stale (`origin/main` is now `f36d623`); say that in one
    line under the new section rather than rewriting the header.
C2. `docs/DESIGN_ADDENDUM.md`, two edits, nothing else (decision record):
    * §7.0 (`:721-729`): add one amendment line after the existing `> **Amended by §18.10.5 ...**`
      line, in the same style: `> **Amended by T-230 (2026-10-16): MCP `server/discover` (the
      2026-07-28 protocol's twin of `initialize`: supported versions, capabilities, instructions;
      no board data) is open too; `subscriptions/listen` is not served.**`
    * `:831`: after "(≥ the release providing `FastMCP` + streamable HTTP)" add "; T-230: `mcp` 2.x,
      where the class is `MCPServer`, lower bound 2.3".
C3. `report.py:718` comment and `claude_code/README.md:256`: "FastMCP's own" -> "the MCP SDK's own".
    The constant `"Error executing tool"` (and its name `FASTMCP_ERROR`) stays (v2 still emits the
    text). Rename the test `test_f5_an_error_without_the_envelope_is_low_but_fastmcp_text_is_not`
    (`examples/live_test/tests/test_claude_code_chaos.py:481`) to
    `test_f5_an_error_without_the_envelope_is_low_but_sdk_text_is_not`; body unchanged. Verify with
    `uv run --project examples/live_test pytest -q examples/live_test/tests/test_claude_code_chaos.py`.
C4. No change: `README.md` (D7: lines 180 and 640 go stale with D9, deferral logged because the
    `origin/main` README rewrite removed both lines), `docs/ARCHITECTURE.md:56` ("official `mcp`
    Python SDK, streamable HTTP, mounted in the same app at `/mcp`" is still true), `/skill.md`.
    `/llms.txt` changes in B5 (WP-B), not here.
C5. `docs/INDEX.md`: the T-230 row was added by the architect; no further edit.

### WP-D: verification (verifier)

Runs section 4 in full, on the final tree, and records numbers (counts, timings, versions) in
`agent-logs/verifier-t230.md`. Report only (`/qa-only`); a failure goes back to the coder.

## 4. Verification

Run from the worktree root. Baseline before WP-A [measured 2026-10-16]: `mcp` 1.30.0 installed;
`uv run pytest --collect-only -q` collects 3,521 tests; `tests/test_mcp_tools.py` +
`tests/test_mcp_agent_view.py` collect 183.

1. `uv run ruff check . && uv run ruff format --check .`
2. `uv run mypy src tests examples` (the CI command; README lists `mypy src`, run both)
3. `uv run pytest -q`, then once at the end the CI gate `uv run pytest --cov=agentboard --cov-fail-under=85 -q`.
   Expect 3,521 + the new tests, 0 failures, 0 errors, no test deleted (only `TestRealMcpClient`
   rewritten and parametrized). Also check the run prints no `MCPDeprecationWarning`.
4. `uv lock --check && uv lock --project examples/live_test --check`;
   `uv run python -c "import importlib.metadata as m; print(m.version('mcp'), m.version('mcp-types'))"`
   prints `2.3.0 2.3.0`; `uv tree --package mcp --depth 1` shows `opentelemetry-api` and no
   `opentelemetry-sdk` anywhere in `uv.lock` (`grep -c 'name = "opentelemetry-sdk"' uv.lock` = 0, D4).
5. `uv run --project examples/live_test pytest -q examples/live_test/tests` (D6; that project must
   still pass).
6. Dependency audit, the CI form: `uv export --frozen --format requirements-txt --no-hashes
   --no-emit-project -o /tmp/req.txt && uvx pip-audit --strict --no-deps --disable-pip -r /tmp/req.txt`
   (the new packages `httpx2`, `httpcore2`, `httpx2-jsfetch`, `mcp-types`, `opentelemetry-api`,
   `truststore` must be clean).
7. **Live smoke test** (real server, real v2 SDK client; no model calls, no Claude Code pilot):
   * Scratch: a new folder under the session scratchpad; never the repo's `agentboard.db`.
   * Start per README Quickstart, in the background, on a free port, with the README quick-demo
     queue clock (README "Demo", about 90 s per run instead of 15 to 35 minutes):
     `DATABASE_URL=sqlite+aiosqlite:///<scratch>/t230.db PORT=8795 API_KEY_ENC_KEY=<fresh Fernet>
     WEBHOOK_SECRET_ENC_KEY=<another fresh Fernet> QUEUE_MIN_INTERVAL_SECONDS=30
     DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30 uv run python -m agentboard.main`
     (keys from `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`,
     kept in the scratch folder, never printed into logs). Wait for `GET /healthz` = 200.
   * Sign up one account with `create_api_key: true` (README "REST example"); key to a 0600 file.
   * A scratch script (not committed) using `mcp.Client` + `streamable_http_client` +
     `httpx2.AsyncClient(headers={"Authorization": "Bearer ...", "X-AgentBoard-Agent": "smoke"})`,
     run twice, `mode="legacy"` and `mode="auto"` (2026-07-28), and assert in each:
     a. without the Authorization header: `list_tools()` on `/mcp` = the 6 core tools in order, on
        `/mcp?tools=all` = all 18; `client.instructions` contains `untrusted_fields`;
     b. with the key: `whoami` ok; `create_queue` (task `price_watch`, a GTIN, goal
        `price_at_or_below` 299.00 USD) ok with `created == "Y"`, booleans `Y`/`N`, money as decimal
        strings; `wait_for_change(timeout_seconds=0)` ok; `get_latest_status(queue_id)` ok;
     c. errors: `get_queue("nope")` -> `is_error`, `queue_not_found`; an unknown argument ->
        `invalid_request`; a bad key -> `invalid_key`.
   * Raw checks with `curl`: `GET /mcp` -> 405 with `Allow: POST`; a 70 KB POST -> 413
     `request_too_large`; a modern `server/discover` -> 200 with `instructions`.
   * REST regression on the same server: `timeout 300 uv run python -m examples.demo_agent
     --base-url http://127.0.0.1:8795 --agents 2 --seed 42` (mock retailer, REST only; on macOS
     without GNU `timeout`, use `gtimeout` or the bounded `perl -e 'alarm 300; exec @ARGV'` form).
     **Pass rule: exit code 0** (124 or 142 = timed out = fail), plus one mock-purchase line per
     agent in its output. Record the wall time. The waiter
     `uv run python -m examples.waiter --base-url http://127.0.0.1:8795 --agent smoke-w --key-file
     <file> --on-turn /usr/bin/true --until-epoch <now+20>` exits 0 (check its exact flags with
     `--help` first).
   * Stop the server by its own PID (never `pkill -f`); delete the scratch DB and key files.
   Record each step's result in the verifier log.
8. Leftover grep. Expected matches after WP-A..WP-C, and nothing else: this plan; four historical
   records that must not be edited (`docs/PLAN_T219_token_efficiency.md:163-164`,
   `docs/PLAN_T227_T228_skill_and_chaos.md:415`, `docs/reviews/code-review.md:42, 52`,
   `docs/reviews/t219-review.md:171`); and the one DESIGN_ADDENDUM line that keeps "the release
   providing `FastMCP`" (C2). The live-test test name is renamed in C3, so it must not match. Pass
   rule: this prints nothing. `docs/CHANGES_vs_main.md` is deliberately NOT excluded (C1 avoids
   the old names), and the same rule holds for every new comment or docstring in WP-A/WP-B (no
   `ClientSession`, `FastMCP`, `fastmcp` or the old `get_context()` call outside the excluded files):
   ```
   grep -rnE "fastmcp|FastMCP|ClientSession|get_context\(\)" src tests examples docs README.md \
     --exclude-dir=__pycache__ \
   | grep -vE '^docs/(PLAN_T230_mcp_sdk_v2|PLAN_T219_token_efficiency|PLAN_T227_T228_skill_and_chaos)\.md:' \
   | grep -vE '^docs/reviews/(code-review|t219-review)\.md:' \
   | grep -vE '^docs/DESIGN_ADDENDUM\.md:[0-9]+:.*the release providing .FastMCP'
   ```
   and `grep -rnE "fastmcp|FastMCP" docs/DESIGN_ADDENDUM.md | wc -l` prints 1.

## 5. Risks

* R1 (D1): the ContextVar depends on the SDK running the handler in a context copied from our
  endpoint. In 2.3.0 that is a deliberate, per-message mechanism: on the 2025 path
  `ContextSendStream` snapshots the writer's context on every `send()`
  (`mcp/shared/_context_streams.py:29-37`) and `JSONRPCDispatcher._spawn` runs the handler in it
  (`mcp/shared/jsonrpc_dispatcher.py:692-707`; `server/runner.py:655-708` keeps it for the opening
  request); on the 2026 path the JSON handler runs inline (`_streamable_http_modern.py:465-471`).
  The SDK's own `get_access_token()` needs the same propagation (`auth_context_var`), so a release
  that dropped it would break its own auth API. If it ever breaks, the listing would fall back to
  `core` silently; the era and concurrency tests in B4 fail loudly. Fallback: override the private
  `_handle_list_tools(ctx, params)` and read `ctx.request` (the channel `_request_of` uses for
  auth). Not tied to stateless mode (tested in it only).
* R2: `_tool_manager` and `fn_metadata` are private SDK internals (same as on 1.30.0). They are
  still there in 2.3.0 and the migration guide lists `Tool`/`FuncMetadata` as "keep their v1
  shapes". Pinned by `test_mcp_agent_view.py:376` (slim schemas) and the unknown-argument tests.
* R3: `pyproject` allows `<3`. The lock pins 2.3.0; a later `uv lock --upgrade` to 2.4+ could change
  provisional surfaces. Any upgrade reruns this suite (CI uses `--frozen`).
* R4: TLS: `httpx2` verifies against the OS trust store (`truststore`) instead of certifi. Server
  side is unaffected (it makes no MCP client calls); outbound webhooks use our own `httpx` 0.27.
  Only the tests and the smoke client use `httpx2`, both on plain HTTP.
* R5: stricter result validation (results are checked against the negotiated protocol schema
  before they leave). Our slimmed schemas keep `"type": "object"` (asserted at
  `test_mcp_tools.py:254`); any failure shows up as `-32603` in the existing suite, not silently.
* R6: `origin/main` moved (`f36d623`: README rewrite, live-test scaling). No overlap with WP-A/B
  files; `examples/live_test/uv.lock` and `docs/CHANGES_vs_main.md` may conflict at merge time. The
  orchestrator should merge `origin/main` before WP-C (and before WP-A's live-test re-lock if
  possible), so the CHANGES and live-test lock edits are made once against current files.
* R7: the lock needs network for the re-lock (the orchestrator's trial resolved). If offline, stop
  and report; never hand-edit.
* R8: logging: `MCPServer.__init__` calls `configure_logging(log_level)` as v1 did; check the app's
  JSON log format is unchanged in the live smoke (a log line from the server shows the usual shape).

## 6. NOT in scope

* Using any new v2 feature (resolvers, `Resolve`, extensions, cache hints, `x-mcp-header`): the
  directive is an upgrade with no behaviour change.
* Removing the unused `mcp` dependency from the live-test project (follow-up, section 7).
* Refreshing `docs/CHANGES_vs_main.md`'s header against current `origin/main` (one stale-note line
  only, C1).
* The Claude Code live pilot and any paid model run.
* Refreshing `graphify-out/` (a graphify-runner does it after the gate).

## 7. Follow-ups (for the orchestrator to offer, not part of T-230)

* Drop `mcp` from `examples/live_test/pyproject.toml` (nothing there imports it; it dates from the
  removed harness's MCP client).
* Optionally advertise 2026-07-28 support in `/llms.txt` once a real 2026-era client (Claude Code or
  another) is seen in the field.

## Engineering review (gstack `/plan-eng-review`, 2026-10-16)

Run by the T-230 architect sub-agent (Opus 5.5). The preamble reported `SESSION_KIND: interactive`,
but no human answers inside a sub-agent and no AskUserQuestion tool exists here, so every decision
point took the recommended option, recorded in section 0 (same practice as T-227 and T-229). The
one-time proactive-suggestions consent prompt from the preamble was left unanswered (deferred to the
next interactive run); the cross-project-learnings question was not asked (config unset, deferred).

Scope challenge. What already exists: the SDK's own app builder and session manager (kept), our
`profile_of` (kept, D1 only changes where the request comes from), `running_mcp`, the raw `Mcp`
JSON-RPC test client (extended with an era switch, B3), `McpMethodGuardMiddleware` and
`BodyLimitMiddleware` (unchanged). Minimum change: imports, one alias, one constructor/app-builder
split, one override signature, one ContextVar plus a 15-line ASGI endpoint, the lock. Complexity:
changed files 11 (pyproject, uv.lock, live-test pyproject and lock, server.py, `__init__.py`, one or
two test files, three docs) [measured: section 3 owners], new classes 1 (`McpEndpoint`). Gate
tripped on file count (8+); auto-decided **original arrangement**: four of the files are locks and
one-line doc edits, and no smaller arrangement keeps "latest SDK in this worktree" (D6) and the
both-eras tests. Result: scope accepted as-is (MODE FULL_REVIEW). Search check: Aside not probed
from the sub-agent; the SDK's own docs (middleware, OpenTelemetry, migration) were read directly
instead [Layer 1: SDK built-ins preferred; D1 departs from the SDK's middleware hook because the SDK
marks it provisional]. No `TODOS.md` in the repo.

Reality rows:
* Row premise-table (pass) (unverified=0): every orchestrator premise checked against source:
  pin `pyproject.toml:17`; lock `uv.lock:449-450`; `get_context()` removed (no such method in
  `server/mcpserver/server.py`); `_handle_list_tools` calls `list_tools()` without context
  (`server/mcpserver/server.py:427-430`); `_handle_call_tool` passes `context` and turns other
  exceptions into a plain `is_error` result (`:437-456`); transport kwargs on
  `streamable_http_app` (`:1288-1300`); `middleware=` exists (`:185`); `subscriptions=False`
  (`:184, 229`); OTel middleware default (`server/lowlevel/server.py:451`); 4 MiB default
  (`streamable_http_manager.py:25, 95`). One premise corrected: the live-test project also pins
  `mcp<2` (`examples/live_test/pyproject.toml`), so the upgrade touches two locks (D6).
* Row already-done (pass): `git fetch origin main`; `git log origin/main --since=2026-10-14 --
  pyproject.toml uv.lock src/agentboard/mcp_server` shows no SDK change (only the T-226..T-229
  merges and the README/live-test commits `993cfbc`, `7a92b4b`, which do not touch these files).
* Row surface-check (pass): `streamable_http_client(url, *, http_client, terminate_on_close,
  max_sse_event_size)` (`client/streamable_http.py:713`); `Client(server, *, mode=...)` with
  `ConnectMode = Literal["legacy", "auto"] | str` (`client/client.py:79, 267-335`);
  `httpx2.ASGITransport` exported (`httpx2/__init__.py:93`); `MCPServer.session_manager`
  (`server/mcpserver/server.py:314`); `StreamableHTTPSessionManager.handle_request` (`:176`);
  `HANDSHAKE_PROTOCOL_VERSIONS` starts `2024-11-05` and `MODERN_PROTOCOL_VERSIONS = ("2026-07-28",)`
  (`mcp_types/version.py:33-41`); the CLI flags in section 4 come from README and `main.py:66-67`
  (waiter flags to be re-checked with `--help`, as written).
* Row binding-decisions (pass): the user directive is quoted in the header; repo rules (no
  branch/commit/push, graphify-out read-only, never `pkill -f`, no paid runs) are in section 3/4;
  `gstack-decision-search --scope branch` returned nothing; the upstream CLAUDE.md model-role rule
  (Opus plans/reviews, Sonnet codes/verifies) matches the roles line.
* Row numbers (pass): 3,521 collected tests and 183 MCP tests [measured: `pytest --collect-only`
  2026-10-16]; 18 tools [measured: 18 `@server.tool`]; body limit 65536 [measured:
  `config.py:111`]; package versions in A4 [measured: orchestrator trial, re-measure at WP-A].
* Row deferred-asks (pass): the orchestrator's list (OTel, empty version, body limit, stricter
  validation, snake_case, subscriptions, sync handlers, x-mcp-header, both eras, v2 client, docs,
  live smoke) is each mapped to section 0, 2 or 4; nothing dropped. The live-test lock and README
  conflict were added.
* Row pr-count (n/a): no PR is opened by this work (repo rule; the orchestrator commits).
* Row prior-art (pass): no vendored or patched SDK copy in the repo (`grep -rn "fastmcp" src`
  only our imports); adopt upstream as released.
* Row contract-assumptions (pass): one row per assumed SDK default, each re-read in 2.3.0 source
  (section 1 and 2.2 tables).
* Row dependency-fallback (pass): if the re-lock cannot resolve, nothing ships and 1.30.0 stays
  (R7); WP-B/C wait on WP-A.
* Row obligation-tiers (pass): must-ship = WP-A, B1-B4, C1-C3, WP-D; follow-ups = section 7.

Reality summary (one line per row, receipts):

REALITY: premise-table pass unverified=0, one premise corrected (second lock) pyproject.toml:17
REALITY: already-done pass no SDK change on origin/main since 2026-10-14 (commits 993cfbc, 7a92b4b touch other files) src/agentboard/mcp_server/__init__.py:13
REALITY: surface-check pass v2 Client, streamable_http_client, session_manager.handle_request read in 2.3.0 source src/agentboard/mcp_server/__init__.py:32
REALITY: binding-decisions pass user directive quoted; repo rules applied; no branch decisions logged CLAUDE.md:1
REALITY: numbers pass 3,521 tests and 183 MCP tests collected, 18 tools, 65536-byte limit src/agentboard/config.py:111
REALITY: deferred-asks pass every orchestrator item mapped to section 0, 2 or 4 docs/PLAN_T230_mcp_sdk_v2.md:1
REALITY: pr-count pass no ship policy file, default one PR per wave; this task opens none (repo rule) .github/workflows/ci.yml:27
REALITY: prior-art pass no vendored SDK copy; adopt upstream 2.3.0 src/agentboard/mcp_server/server.py:44
REALITY: contract-assumptions pass each assumed SDK default re-read in 2.3.0 source src/agentboard/mcp_server/server.py:416
REALITY: dependency-fallback pass re-lock failure keeps 1.30.0, nothing ships uv.lock:450
REALITY: obligation-tiers pass must-ship WP-A..WP-D, follow-ups section 7 examples/live_test/pyproject.toml:19

PLAN_REALITY: phase=eng rows=11/11 missing=none unverified=0 verdict=complete

### Section 1: Architecture

* [P1] (confidence 9) `src/agentboard/mcp_server/server.py:315`
  `request = self.get_context().request_context.request` — removed in v2; without a replacement the
  listing loses its profile (silently `core`, since the `except ValueError` branch returns None).
  Fixed by D1 (A8, A9, A11), pinned by B4.
* [P1] (confidence 9) `server.py:338` `async def call_tool(self, name: str, arguments: dict[str,
  Any]) -> Any:` — v2 calls it with a third `context` argument (`server/mcpserver/server.py:441`
  `await self.call_tool(params.name, params.arguments or {}, context)`); the `TypeError` would be
  caught and sent as text, so every call would fail with a non-envelope error. A11.
* [P1] (confidence 9) `server.py:422-429` transport kwargs on the constructor — rejected in v2;
  and if moved without `transport_security`, v2's localhost auto-allow-list would 421 every
  deployment behind a real hostname (`server/lowlevel/server.py:752-758`). A12, pinned by B4
  `test_no_session_and_no_dns_rebinding_check` and `test_server_identity_and_transport_options`.
* [P2] (confidence 8) `server/lowlevel/server.py:596-598` 2026-era `listChanged` derives from
  serving `subscriptions/listen`: default would advertise `true` and open an unauthenticated
  long-lived stream. D2.
* [P2] (confidence 8) `src/agentboard/mcp_server/__init__.py:32-33` `starlette_app =
  server.streamable_http_app()` / `routes[0]` — relies on the SDK's private route order; replaced
  by our `Route` around the public `session_manager.handle_request` (A14).
* [P3] (confidence 7) `examples/live_test/pyproject.toml` `"mcp>=1.30,<2"` — second 1.x lock in
  the worktree. D6.
Security: auth unchanged (per call, in `run()`); open methods unchanged; no new unauthenticated
surface (D2 removes the one v2 adds); DNS-rebinding stays off by explicit choice with its existing
rationale; OTel records no headers or arguments (D4). Distribution: none (no new artifact).
Failure per new path: the ContextVar not reaching the handler -> listing degrades to core (R1, B4
catches); a 2026 request missing `_meta` -> SDK answers `-32602` / header mismatch `-32020` with
HTTP 400 (SDK behaviour, covered by the SDK; our test sends a valid envelope).
Dispositions: all accepted (auto-decided, section 0 and WP-A).

### Section 2: Code quality

* [P2] (confidence 8) `server.py:281-286` camelCase constructor kwargs (`structuredContent=`,
  `isError=`) — accepted at runtime via aliases, but the snake_case fields are the v2 API; strict
  mypy with the pydantic plugin may flag the aliases. A10.
* [P3] (confidence 7) `server.py:223` `Context[Any, Any, Any]` — import-time `TypeError`. A7.
No shared-code extraction proposed: the one new helper (`McpEndpoint`) has a single caller
(`mount`), so the rubric's two-caller bar is not met; it lives in `server.py` next to `profile_of`
because it exists only to feed `list_tools`. Error handling: the `ToolError`-by-`__cause__` mapping
is unchanged and verified against 2.3.0's raise sites. Diagram in section 2.1 is new; no existing
diagram names the SDK (ARCHITECTURE §13 stays accurate).
Dispositions: accepted.

### Section 3: Tests

Framework: pytest + pytest-asyncio (`pyproject.toml` `[tool.pytest.ini_options] asyncio_mode =
"auto"`), 3,521 tests [measured].

```
CODE PATHS                                              USER FLOWS
[+] mcp_server/__init__.py mount()                      [+] 2025 client (Claude Code today)
  └── Route("/mcp", McpEndpoint)                          ├── [★★★ TESTED] initialize/list/call (existing raw tests)
      ├── [GAP→B4] sets the request for every scope       ├── [GAP→B2] real SDK client, legacy mode
      └── [★★ TESTED] GET -> 405 (test_llms_txt:390)       └── [GAP→B4] with MCP-Protocol-Version 2025-06-18
[+] server.py McpEndpoint.__call__                      [+] 2026-07-28 client
  ├── [GAP→B4] legacy: per-message context copy         ├── [GAP→B2] real SDK client, auto mode
  ├── [GAP→B4] sets request for modern (inline)           ├── [GAP→B4] server/discover open + instructions
  └── [GAP→B4] reset under concurrency                    ├── [GAP→B4] tools/call without initialize
[+] _BoardMCP.list_tools / _listing_request               └── [GAP→B4] errors as envelope
  ├── [★★★ TESTED] core/all/header/unknown (legacy :256)  [+] Error states
  └── [GAP→B4] same, modern era                           ├── [★★★ TESTED] missing/bad key, session token (:344-360)
[+] _BoardMCP.call_tool(name, args, context)              ├── [★★★ TESTED] 413 envelope (test_error_format:331)
  ├── [★★★ TESTED] unknown args (test_money:438, chaos)   ├── [GAP→B4] subscriptions/listen -32601
  ├── [★★★ TESTED] ToolError cause mapping (:888 parity)  └── [GAP→B4] foreign Host/Origin accepted
  └── [GAP→B4] modern era same envelope
[+] build_server transport options
  └── [GAP→B4] session_manager attributes + serverInfo.version
COVERAGE before WP-B: 9/21 paths (43%) | after WP-B: 21/21 planned
QUALITY: ★★★:7 ★★:1 | GAPS: 12, all mapped to B2/B4 (2 E2E-style via the real SDK client)
```

Value cards (one per B4 test; seam=none for all, the tests run at the HTTP boundary):
* discover: protects=open server/discover with instructions and listChanged false; fails_when=instructions or subscriptions config change; why_new=no 2026-era test exists; no_claim=a real 2026 client in the field
* modern profiles: protects=core/all listing on the 2026 path; fails_when=ContextVar not set on the inline path; why_new=legacy-only tests; no_claim=none beyond protects
* concurrency: protects=per-request listing isolation; fails_when=shared state or lost reset; why_new=no concurrent listing test; no_claim=other ASGI servers than the in-process transport
* modern call: protects=identical results across eras; fails_when=era-specific shaping; why_new=no 2026 call test; no_claim=network transport (ASGI in-process)
* modern errors: protects=§12.3 envelope on 2026; fails_when=errors escape the override; why_new=legacy-only; no_claim=none beyond protects
* legacy header: protects=2025 clients that send the version header; fails_when=handshake versions routed to the modern path; why_new=existing raw tests send no header; no_claim=none beyond protects
* listen: protects=no unserved stream; fails_when=subscriptions re-enabled; why_new=new v2 method; no_claim=none beyond protects
* host/session: protects=DNS-rebinding off and stateless; fails_when=transport_security or stateless dropped; why_new=untested today; no_claim=a real reverse proxy
* identity/options: protects=moved transport keywords and serverInfo.version; fails_when=a keyword is dropped in the port; why_new=v1 set them on the constructor, untested; no_claim=behaviour (covered by the rows above)

Regression rule: the existing 3,521 tests are the regression contract, unchanged in intent; the
only rewrite is `TestRealMcpClient` (API change, same assertions plus eras). Tests made obsolete:
none. Test plan artifact: written to the gstack project dir (path in `agent-logs/architect-t230.md`).
Dispositions: all gaps accepted into WP-B.

### Section 4: Performance

* No issues found. Per request the port adds one `Request(scope)` object and a ContextVar set/reset
  (no body read). OTel spans are no-ops without an SDK. The legacy path still builds one transport
  per POST as on 1.30.0 (`stateless`), and the 2026 json path is cheaper (no transport task). The
  long-poll `wait_for_change` still holds no DB connection (unchanged code; covered by
  `test_mcp_wait_holds_no_connection_while_it_sleeps`). Scale: unchanged
  (`UVICORN_LIMIT_CONCURRENCY=200`, README "Capacity").

### Outside voice

Unavailable: `codex` is not installed (`command -v codex` empty), and the native fallback needs
TaskOutput/TaskStop, which this sub-agent does not have; no general-purpose replacement was
started (skill rule). The Opus 5.5 plan reviewer is the independent check. Recorded as
`outside_status: unavailable`.

### Failure modes

| New path | Realistic failure | Test / handling | User sees |
|---|---|---|---|
| McpEndpoint ContextVar | context not copied into handler | B4 era + concurrency tests | (if untested) core list on `?tools=all`: silent, so tested |
| 2026 envelope | client omits `_meta` | SDK rejects, HTTP 400 JSON-RPC error | clear error |
| moved transport options | keyword dropped | B4 options test | 421 / sessions / 4 MiB: caught by test |
| subscriptions off | 2026 client opens listen | B4 listen test | `-32601`, clear |
| re-lock | resolver moves a pinned package | A4 stop rule | n/a (build time) |

Critical gaps: 0 (the one silent failure has a planned test).

### Worktree parallelization

| Step | Modules touched | Depends on |
|---|---|---|
| WP-A | `pyproject`/locks, `src/agentboard/mcp_server/`, `tests/test_mcp_tools.py` (B1-B2 only) | — |
| WP-B rest | `tests/` | WP-A |
| WP-C | `docs/`, `examples/live_test/claude_code/` | WP-A (wording depends on final code) |
| WP-D | none (runs) | WP-B, WP-C, code review |

Lane A: WP-A -> WP-B. Lane B: WP-C (after WP-A). Launch A; when it is green, launch B and C
together; then code review; then WP-D. Conflict flags: none (disjoint files). One coder at a time
is also fine (the repo's one-task-at-a-time rule wins if it applies).

## Implementation Tasks

- [ ] **T1 (P1, human: ~3h / CC: ~25min)** — mcp_server — port to `MCPServer` (A6-A14)
  - Surfaced by: Architecture P1 x3, Code quality P2/P3
  - Files: `src/agentboard/mcp_server/server.py`, `src/agentboard/mcp_server/__init__.py`
  - Verify: section 4 commands 1-3
- [ ] **T2 (P1, human: ~30min / CC: ~5min)** — deps — bump pins, re-lock both projects (A1-A5)
  - Surfaced by: premise table, D6, D8
  - Files: `pyproject.toml`, `uv.lock`, `examples/live_test/pyproject.toml`, `examples/live_test/uv.lock`
  - Verify: section 4 commands 4-6
- [ ] **T3 (P1, human: ~4h / CC: ~30min)** — tests — v2 client and both-era tests (B1-B4)
  - Surfaced by: Test review gaps (12)
  - Files: `tests/test_mcp_tools.py` and/or new `tests/test_mcp_protocol_eras.py`; B5: `src/agentboard/web/llms_txt.py`, `tests/test_llms_txt.py`
  - Verify: `uv run pytest -q tests/test_mcp_tools.py tests/test_mcp_protocol_eras.py tests/test_llms_txt.py tests/test_skill_md.py tests/test_auth.py`, then section 4 command 3
- [ ] **T4 (P2, human: ~1h / CC: ~10min)** — docs — CHANGES, ADDENDUM note, report wording (C1-C3)
  - Surfaced by: Code quality (stale wording), deferred-asks row
  - Files: `docs/CHANGES_vs_main.md`, `docs/DESIGN_ADDENDUM.md`, `examples/live_test/claude_code/report.py`, `examples/live_test/claude_code/README.md`, `examples/live_test/tests/test_claude_code_chaos.py` (test name)
  - Verify: section 4 command 8
- [ ] **T5 (P1, human: ~2h / CC: ~20min)** — verification — full gate and live smoke (WP-D)
  - Surfaced by: user directive "verify that everything works"
  - Files: none (logs only)
  - Verify: section 4 commands 1-8

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | not run | - |
| Outside Review | codex (`/plan-eng-review` outside voice) | Independent 2nd opinion | 0 | unavailable (codex not installed; no native fallback tools in sub-agent) | - |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN (all mapped to WPs) | 9 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a (no UI) | - |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | not run | - |

- **OUTSIDE COVERAGE:** codex, plan-review phase, unavailable (not installed); native fallback not run (TaskOutput/TaskStop absent in this sub-agent). The Opus 5.5 plan reviewer is the independent check.
- **VERDICT:** ENG reviewed once, every finding folded into WP-A/WP-B/WP-C; eng review required to clear after the plan reviewer's pass (status stays ISSUES OPEN until implemented).

NO UNRESOLVED DECISIONS

## Plan review (plan-reviewer-t230)

Reviewer: plan-reviewer-t230 (Opus 5.5), 2026-10-16, gstack `/plan-eng-review` (sub-agent run, every
decision point took the recommended option). Evidence kind: static read of the released `mcp` 2.3.0
and `mcp-types` 2.3.0 wheels (`pip download --no-deps` into the session scratchpad, unzipped; the
worktree lock was not touched), `docs/migration.md` at `v2.3.0`, the v2.1.0/v2.2.0/v2.3.0 release
notes (`gh api .../releases/tags/...`), and the worktree source. No code was run against v2; SDK paths
below are relative to the wheel root.

**Verdict: CHANGES REQUIRED.** The port itself is right: every planned API change (A6-A14, B1-B3)
matches 2.3.0, and D1-D8 hold. Five gaps must be fixed in the plan before a Sonnet coder runs it:
one wrong rationale for D1 (the decision stands), one missed contract change (a new open MCP
method), one wrong test expectation, one verification step that cannot pass as written, and one
smoke step that takes 15 to 35 minutes as written.

### What was checked and holds

* **Imports and types.** `mcp.server.fastmcp` is a stub that raises `ModuleNotFoundError`
  (`mcp/server/fastmcp.py:16`); `MCPServer`, `Context` are exported from `mcp.server.mcpserver`
  (`mcp/server/mcpserver/__init__.py`); `Context` takes two type parameters
  (`mcp/server/mcpserver/context.py:32`); `mcp.types` mirrors `mcp_types` and exports
  `CallToolResult`, `InputRequiredResult`, `TextContent`, `Tool`; `CallToolResult` fields are
  `structured_content` / `is_error` (`mcp_types/_types.py:1474, 1480`).
* **Constructor / app builder split.** `MCPServer.__init__` takes `name, title, description,
  instructions, website_url, icons, version` positionally, then keyword-only `subscriptions`,
  `middleware` (`mcp/server/mcpserver/server.py:157-185`); transport options are on
  `streamable_http_app` (`:1288-1300`); passing `transport_security` explicitly stops the localhost
  auto allow-list (`mcp/server/lowlevel/server.py:752-758`). `McpEndpoint` calling
  `session_manager.handle_request` is exactly what the SDK's own route does
  (`StreamableHTTPASGIApp.__call__` -> `session_manager.asgi_app`, `streamable_http_manager.py:420-427`;
  `handle_request` is the same call, `:176-181`), so A14 drops the private `routes[0]` reach with no
  loss.
* **`call_tool` override and error envelope.** `_handle_call_tool` calls
  `self.call_tool(params.name, params.arguments or {}, context)` (`server.py:442`) and converts any
  escaping non-`MCPError` exception into a plain-text `is_error` result. Unknown tool -> `ToolError`
  with no cause (`tools/tool_manager.py:85`); argument validation -> `ToolError` from
  `ValidationError`; any other exception -> `UnexpectedToolError` (a `ToolError` subclass) from the
  original (`tools/base.py:150-213`). The 2.1.0 change (#3314, generic `Error executing tool <name>`)
  only affects that SDK text, which our override never lets out because it maps every `ToolError` by
  `__cause__`. The envelope and `isError` therefore stay as today on both eras.
* **Unknown-argument rejection.** `ArgModelBase` is `ConfigDict(arbitrary_types_allowed=True)`
  with no `extra="forbid"` (`utilities/func_metadata.py:96-112`), so `_unknown_arguments` is still
  needed; `_tool_manager`, `fn_metadata.arg_model`, `Tool.parameters` (mutable) are present
  (`tools/base.py:35-58`). 2.3.0 checks `Mcp-Param-*` against the registered (slimmed) schema by name
  (`server.py:432-435`), not the filtered listing.
* **D2.** `subscriptions=False` leaves `subscriptions/listen` unregistered
  (`server.py:229`), and the 2026 capability derivation then reports `listChanged: false`
  (`lowlevel/server.py:596-598, 617-618`).
* **D3.** `serverInfo.version` is the constructor `version` (default `""`, `server.py:166`;
  `lowlevel/server.py:640-652`).
* **D4.** Span attributes are `mcp.method.name`, `mcp.protocol.version`, `jsonrpc.request.id`,
  `gen_ai.operation.name`, `gen_ai.tool.name` / `gen_ai.prompt.name`, `error.type`,
  `rpc.response.status_code` (`mcp/server/_otel.py:22-69`). No HTTP header, no `Authorization`, no
  tool arguments. `opentelemetry-api` 1.45.1 depends only on `typing-extensions`, so the lock gains no
  SDK or exporter.
* **D5, DNS rebinding, POST-only.** `max_request_body_size` reaches `RequestBodyLimitMiddleware`
  (`streamable_http_manager.py:114`); the modern path applies the same `security_settings`
  (`_streamable_http_modern.py:391-396`); our `McpMethodGuardMiddleware` (`app.py:305-326`) runs
  before the SDK, so the SDK's own modern 405 (`_streamable_http_modern.py:399-403`) is never reached.
* **`instructions`.** `initialize` (legacy) and `server/discover` (`lowlevel/server.py:671-687`)
  both carry the constructor `instructions`.
* **Dependencies.** `mcp` 2.3.0 needs `pydantic>=2.12` (lock 2.13.5), `anyio>=4.9` (4.15.1),
  `starlette>=0.27` (1.7.0), `uvicorn>=0.31.1` (0.32.1), `sse-starlette>=3.0.0` (3.0.3), `httpx2>=2.10`;
  `httpx2` 2.13.1 needs `idna>=3.18` (lock 3.20) and ships `py.typed`. Nothing in the A4 stop list
  has to move.
* **Client side (B2, smoke).** `Client(server: ... | Transport | str, mode="legacy"|"auto")`
  (`mcp/client/client.py:79, 288, 335`) accepts the `streamable_http_client(...)` context manager
  (`client.py:403`); `streamable_http_client` takes `http_client: httpx2.AsyncClient`
  (`client/streamable_http.py:713-719`) and only sends `DELETE` when a session id exists (`:790`), so
  the guard's 405 never fires in stateless mode.

### D1 judged against the alternatives

The ContextVar works on both eras, and it is the most stable of the three options, but for a
different reason than the plan gives:

* **Legacy (2025) path.** The transport writes each inbound message from the ASGI request task
  (`streamable_http.py:654`, json mode) through a `ContextSendStream` that snapshots
  `contextvars.copy_context()` on every `send()` (`mcp/shared/_context_streams.py:29-37`). The runner's
  opening-request replay keeps that per-message context (`server/runner.py:655-708`), and
  `JSONRPCDispatcher._spawn` starts each handler with `sender_ctx.run(self._tg.start_soon, run)`
  (`mcp/shared/jsonrpc_dispatcher.py:692-707`; its docstring: ASGI middleware sets contextvars on the
  task that wrote the message, and the handler inherits them). The task-group `start()` at
  `streamable_http_manager.py:255` is not what carries the value.
* **Modern (2026-07-28) path, `json_response=True`.** `serve_one` is awaited inline in the ASGI task
  (`_streamable_http_modern.py:465-471`).
* **The SDK depends on this itself.** Its public `get_access_token()` reads `auth_context_var`, a
  ContextVar set by ASGI middleware (`mcp/server/auth/middleware/auth_context.py:10-19`). A future SDK
  that dropped the propagation would break its own auth API, so D1 rests on a maintained contract,
  not on an accident of task spawning.
* **Alternatives.** (a) Overriding the private `_handle_list_tools(ctx, params)` and reading
  `ctx.request` also works on both eras: the request is threaded as `ServerMessageMetadata.request_context`
  (`streamable_http.py:234-255`; `_streamable_http_modern.py` `message_metadata=ServerMessageMetadata(request_context=request)`;
  `runner.py:315-340`). It is the same channel `_request_of` already uses for auth, but it overrides a
  private name, which the migration guide tells subclassers not to do. (b) The `middleware=` hook is
  provisional, and it would still need a ContextVar to hand the request to `list_tools()`, so it adds
  a layer and no robustness. Ranking: (c) ContextVar, then (a), then (b). Keep D1.

### Required changes

1. **D1 rationale, A9 docstring, R1 (plan lines 27, 184-191, 387-392).** Problem: the plan says the
   value reaches the legacy handler because "anyio `create_task` copies the caller's context"
   (`streamable_http_manager.py:254`), that the design "relies on `stateless_http=True` (a stateful
   session would reuse the first request's context)", and that the fallback is the middleware hook.
   All three are wrong: propagation is per message (above), so it would also hold in stateful mode,
   and the middleware hook still needs the ContextVar. A coder would write a misleading docstring and
   a maintainer would reach for the wrong fallback. Required fix: rewrite the A9 docstring text and R1
   to cite `mcp/shared/_context_streams.py:29-37`, `mcp/shared/jsonrpc_dispatcher.py:692-707`,
   `server/runner.py:655-708`, `_streamable_http_modern.py:465-471` and the SDK's own
   `auth_context_var` / `get_access_token()`; drop the "relies on stateless" sentence (or reword it to
   "tested only in stateless mode"); name the fallback as overriding `_handle_list_tools(ctx, params)`
   and reading `ctx.request` (the auth channel), with the middleware hook not an option.
2. **New open MCP method not recorded (plan sections 2.2, C4, D7).** Problem: v2 serves
   `server/discover` without credentials on `/mcp` (2026-07-28 header). AgentBoard's open-surface
   contract says the opposite: `/llms.txt` tells agents "on /mcp only `initialize` and `tools/list`"
   (`src/agentboard/web/llms_txt.py:49-50`); DESIGN_ADDENDUM §7.0 is the "complete list" of
   unauthenticated paths (`docs/DESIGN_ADDENDUM.md:721-729`); README repeats it
   (`README.md:177-180`, `:640`); `tests/test_llms_txt.py:282` pins `_OPEN_MCP = ("initialize",
   "tools/list")`. C4's "still true" is wrong for the word "only". Required fix: add a decision D9
   (recommended: record `server/discover` as open, schema and instructions only, the 2026-era twin of
   `initialize`) and assign the edits: `llms_txt.py:50` wording, one amendment line under ADDENDUM
   §7.0, `_OPEN_MCP` plus a modern-era `server/discover` probe in
   `test_open_mcp_methods_are_exactly_the_ones_in_the_guide` (`tests/test_llms_txt.py:397`), and either
   the two README lines or an explicit, logged deferral because of the `origin/main` README rewrite
   (D7). Check whether any test pins the `/llms.txt` body or hash before editing it.
3. **B4 `test_subscriptions_listen_is_not_served` and section 2.3 item 4 (plan lines 126, 285-287).**
   Problem: on the modern path a `-32601` answer is sent with HTTP **404**, not 200
   (`ERROR_CODE_HTTP_STATUS[METHOD_NOT_FOUND] = 404`, `mcp/shared/inbound.py:308-317`, applied at
   `_streamable_http_modern.py:191`; `listen` takes the non-JSON branch, `:465`, and the handler
   result is written by `_write` at `:510`). A coder reusing `Mcp.tools`/`Mcp.call`, which assert
   `200` (`tests/test_mcp_tools.py:147, 155`), or writing "200" by analogy with the other B4 tests,
   gets a red test. Required fix: state the expected status (404, JSON body, error code `-32601`, the
   response completes) in B4 and in section 2.3 item 4, and note that the raw `Mcp.rpc` helper (not
   `tools`/`call`) must be used for it.
4. **Section 4 step 8, leftover grep (plan lines 382-383).** Problem: the grep cannot be empty
   outside the three listed exceptions. It also hits historical records that must not be edited
   (`docs/reviews/code-review.md`, `docs/reviews/t219-review.md`,
   `docs/PLAN_T219_token_efficiency.md`, `docs/PLAN_T227_T228_skill_and_chaos.md`) and the live-test
   test name `test_f5_an_error_without_the_envelope_is_low_but_fastmcp_text_is_not`
   (`examples/live_test/tests/test_claude_code_chaos.py:481`), which no work package owns. Required
   fix: list the historical docs as expected hits (or restrict the grep to `src tests examples` plus
   the files WP-C edits), and either add the test rename (to `..._but_sdk_text_is_not`) to WP-C's
   owned files with C3, or list it as an expected hit.
5. **Section 4 step 7, demo-agent regression (plan lines 375-376).** Problem: with the default
   queue clock a 2-agent `examples.demo_agent` run takes about 15 minutes with `--check-interval 300`
   and about 35 minutes without (README "Demo", `README.md:428-436`); the smoke server is started
   with defaults, so "completes" has no bound and the verifier would have to guess. Required fix:
   start the smoke server with the README quick-demo settings `QUEUE_MIN_INTERVAL_SECONDS=30
   DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30` (about 90 s per README), wrap the demo
   run in a stated timeout (for example 300 s), and define "completes" as exit code 0 plus each
   agent's mock purchase line.

### Optional suggestions (not blocking)

* The section 3 test diagram lists "[GAP->B4] non-http scope passthrough" for `McpEndpoint`, but B4
  has no such test, and a Starlette `Route` only ever passes `http` scopes. Either drop the
  `scope["type"] == "http"` branch (always set the var) or add a one-line test; say which, so the
  coder does not guess and branch coverage stays clean.
* B4 concurrency test: also assert a `tools/list` made right after the gather, with no profile,
  returns `CORE` (catches a lost `reset`, which `gather` alone may not).
* D4: `_otel.py:57-59` records an unexpected handler exception's text on the span. Harmless now
  (no OTel SDK; our `call_tool` catches tool failures), but worth one line in C1 so whoever later
  installs an exporter checks it.
* A4: expect `idna`, `httpcore2`, `truststore` and possibly `certifi` movement in the lock; say
  "anything outside the stop list may move" so the coder does not stop on them.
* R6: merge `origin/main` before WP-C, not after, so the CHANGES and live-test lock edits are made
  once against the current files.

### Answers to the brief

* Correctness: matches 2.3.0 except the D1 rationale (change 1). Completeness: one missed contract
  surface (change 2) and one missed file for the leftover grep (change 4); no missed import or
  caller in `src`, `tests`, `examples`, `pyproject.toml` (mypy override fine; `httpx2` is typed).
* Tests: enough to pin both eras once change 3 is applied; the live smoke is runnable with no paid
  model calls once change 5 is applied.
* Sequencing: WP-A including B1-B2 in one pass is right (the test module fails to collect otherwise);
  WP-B and WP-C are disjoint after change 2 assigns `llms_txt.py` and `tests/test_llms_txt.py`
  (suggest WP-B for both, since the `/llms.txt` wording and its test change together).

### Re-review (revision 2)

Reviewer: plan-reviewer-t230, 2026-10-16, same evidence base (2.3.0 wheels) plus fresh checks of
the worktree. **Verdict: CHANGES REQUIRED** (two small fixes; both make the plan's own section 4
fail if a coder follows the text exactly). The five original required changes are resolved:

1. D1 / A9 / R1 (plan lines 47, 207-221, 478-488): cite the per-message copy
   (`_context_streams.py:29-37`, `jsonrpc_dispatcher.py:692-707`, `runner.py:655-708`), the inline 2026
   JSON handler, and `auth_context_var`; the stateless claim is gone; the fallback is
   `_handle_list_tools` + `ctx.request`; option (b) is ruled out. Resolved.
2. D9 / B5 / C2 / D7: `server/discover` is recorded as open; `_OPEN_MCP` and a modern probe are
   added. I checked the size budget: `build_llms_txt(email_features=True)` is 13,497 characters and
   the email-off variant is 13,147 (measured with `uv run`), against `MAX_CHARS = 13500`
   (`tests/test_llms_txt.py:34`, asserted at `:159, 509, 518, 527`). The planned edit is +10, -5,
   -6 = net -1, which gives 13,496. Nothing in `tests/` pins "Tools are callable by name", "every
   other /v1 route", the backticked "`initialize` and `tools/list`", or a hash or the full body of
   the guide (grep of `tests/`; `tests/test_skill_md.py:162-163` only checks `/skill.md` mentions).
   I also checked the D7 deferral: `git show origin/main:README.md` (`f36d623`) has no `initialize`
   or `tools/list`. Resolved, except new item R2-1 below.
3. Listen test and section 2.3 items 4-5: HTTP 404, `-32601`, raw `Mcp.rpc`. Resolved.
4. Step 8: I dry-ran the exact pipeline on the current tree. What remains is only the lines
   WP-A and WP-C rewrite (`server.py`, `__init__.py`, `test_mcp_tools.py:26, 1043`,
   `report.py:718`, `claude_code/README.md:256`, `test_claude_code_chaos.py:481`). `FASTMCP_ERROR`
   does not match (the grep is case-sensitive), and the DESIGN_ADDENDUM count is 1. Resolved,
   except new item R2-2 below.
5. Smoke: the quick-demo settings, `timeout 300`, and exit 0 plus a purchase line per agent all
   check out. `timeout`, `gtimeout` and `perl` are on PATH here; the agent prints
   `MOCK PURCHASE (no real transaction)` (`examples/demo_agent/agent.py:424`). Resolved.

Remaining required changes:

* **R2-1. B5 wording breaks `ruff check` (section 4 step 1).** Problem: as written, B5 makes
  `llms_txt.py` line 50 read "initialize, server/discover, tools/list. Everything else needs the
  key: other /v1 routes, the HTML pages". That line is 104 characters. The repo lints E501 at 100
  columns (`pyproject.toml` `line-length = 100`, `select` includes `E`), and E501 also applies to
  lines inside the template string: ruff reported `E501 Line too long (104 > 100)` on a scratch
  copy of that exact line, while the current file is clean. Required fix: tell the coder to rewrap
  `llms_txt.py:47-51` so that every line is at most 100 columns. Moving a line break swaps a space
  for a newline, so the character count is unchanged (still 13,496). Also add
  `uv run ruff check src/agentboard/web/llms_txt.py` to B5's checks.
* **R2-2. The plan's own text would trip the step 8 grep.** Problem: A8 tells the coder to write a
  `src` comment that ends "(D1; v2 removed `get_context()`)" (plan line 212). The step 8 pattern
  `get_context\(\)` matches that, and nothing excludes `src`. C1 also has the coder write a new
  `docs/CHANGES_vs_main.md` section about the SDK rename, which will almost certainly name
  `FastMCP`, and the filter does not exclude that file. Required fix: change the A8 comment to
  wording without the call syntax (for example "v2 has no ambient request context"). Then either
  tell C1 to describe the rename without the strings `FastMCP` and `fastmcp`, or add
  `docs/CHANGES_vs_main.md` to the step 8 exclusions with a one-line reason. The same rule applies
  to any new test docstring or comment (B1-B5): no `ClientSession`, `FastMCP` or `get_context()`
  outside the excluded files.

Optional: B5's "All callable by name." reads a little abruptly after "lists all.", but any
clearer wording costs characters ("Any tool is callable by name." is +2 against today's line, net
+7, giving 13,504, over the cap). Keep the planned wording unless a trim elsewhere pays for it.

### Re-review (revision 3)

Reviewer: plan-reviewer-t230, 2026-10-16. **Verdict: APPROVED.** No required changes remain.

* **R2-1 resolved.** I applied B5's three edits exactly as written to a scratch copy of
  `src/agentboard/web/llms_txt.py`: the line 40 trim, the line 50 wording, and moving "the HTML
  pages" onto line 51. The diff touches only lines 40, 50 and 51; lines 46-49 are unchanged.
  Results:
  * Line lengths are 60, 89 and 62 columns (longest line in 38-52: 96).
  * `ruff check --select E501 --line-length 100` passes, and `ruff format --check` reports the file
    already formatted.
  * `build_llms_txt` gives 13,496 characters with email on and 13,146 with email off, both under the
    13,500 cap.
  * The Auth section still contains every phrase the tests pin, plus `server/discover`.
* **R2-2 resolved.** A8's comment now reads "v2 has no ambient request context" and tells the
  coder not to write the old call syntax (plan lines 218-219). C1 writes the rename as "the SDK's
  server class is now `MCPServer`" and keeps the old names out (lines 391-393). Step 8 keeps
  `docs/CHANGES_vs_main.md` in the grep and applies the same rule to every new comment and
  docstring in WP-A and WP-B (lines 482-485). The remaining `get_context()` mentions in the plan
  are instructions inside the excluded plan file, not text the coder writes into `src`.

## Follow-up F1 (code-review minors)

Architect, Opus 5.5, 2026-10-16. The port is implemented and verified (`agent-logs/coder-t230.md`,
`verifier-t230.md`); the code review (`agent-logs/reviewer-t230.md`) approved it with four minor
findings (M-1 to M-4) and one test nit that matters (N-1). User directive (verbatim): "have a coder
fix the reviewer's 4 minor findings (CHANGES_vs_main numbers, duplicate section 9, the two unpinned
claims, verifier log note) and the always-passing reset check; then re-run the affected tests."
Roles: coder Sonnet 5.5; the coordinator decides on a re-review.

**F1 revision 2 (architect, 2026-10-16), after "### Review (Follow-up F1)":** (1) F1.2 now inserts
T-230 as "## 10" before "Loose ends", renumbered "## 11", so "Nothing above reaches GitHub" stays
true; (2) F1.3(a) also asserts the 2025-era `tools.listChanged is False`; (3) F1.5 now contains the
mutation plugin's exact code. gstack: none fits the edit work
(coder says so in the log); graphify not needed (known file and line edits). No product code
(`src/`) changes, no config or lock changes; nits N-2..N-6 stay out of scope. Graph stale note in
the coder log. Order: F1.5 and F1.3 (tests) first, then F1.1, F1.2 (docs, one file), then F1.4,
then the re-run, then fill the F1 numbers into F1.1.

F1.1 (M-1) `docs/CHANGES_vs_main.md`, T-230 section, paragraph "**Proof.**" (today lines 212-215,
"pending at the time of writing").
* What: replace the paragraph with the verifier's MEASURED numbers from `agent-logs/verifier-t230.md`:
  full suite with the coverage gate 3,515 passed, 17 skipped, 0 failed, coverage 96.67 % (gate 85 %),
  380 s, 0 `MCPDeprecationWarning`; ruff, format and mypy (`src tests examples`, 214 files) clean;
  both locks consistent, `mcp` and `mcp-types` 2.3.0, no `opentelemetry-sdk`; pip-audit "No known
  vulnerabilities found"; live-test project 186 passed; live smoke 44 checks pass with the v2 SDK
  client in both eras (legacy and auto), including 120 concurrent mixed listings; demo agent
  (2 agents, quick-demo clock) exit 0 in 105 s with one mock purchase each; waiter exit 0. Keep the
  label **MEASURED** and name the log. Add one sentence: the `httpx2` dev pin (A2) was applied after
  that run (lock metadata only), and the F1 re-run below is the latest full run, with its pass,
  skip and coverage numbers filled in by the coder after step F1.6 (with the log name
  `agent-logs/coder-t230-f1.md`).
* Check: `grep -n "pending" docs/CHANGES_vs_main.md` prints nothing in the T-230 section; every number
  matches the verifier log (read both side by side).

F1.2 (M-2) `docs/CHANGES_vs_main.md`, section numbering.
* What (F1 revision 2): the T-230 section is "## 9." and sits between "## 7." and "## 8.", while
  "## 9. What this change does NOT do" also exists. Move the whole T-230 section (heading through
  its "Note: ... header ... not rewritten." line) to just before "## 10. Loose ends worth knowing",
  number it "## 10. Changed: MCP Python SDK 1.30.0 -> 2.3.0 (T-230)", and renumber "Loose ends" to
  "## 11. Loose ends worth knowing". Chosen over moving T-230 to the very end because "Loose ends"
  item 5 says "Nothing above reaches GitHub until someone commits and pushes"; with "Loose ends"
  last, that sentence still covers T-230 and needs no rewording. Sections 8 and 9 keep their numbers;
  no document cites "section 10" or "section 11" of this file (plan review, checked), and the in-text
  references (lines 34, 136, 177, 222, 239, 240) and `agent-logs/fixer-docs-model-name.md:6`
  ("section 8") stay valid. No other text moves.
* Check: `grep -n "^## " docs/CHANGES_vs_main.md` prints 1..11 in order, each number once, with
  "## 10. Changed: MCP Python SDK" and "## 11. Loose ends worth knowing" last; the "Nothing above
  reaches GitHub" sentence is in the last section.

F1.3 (M-3) the two claims no test pins. Decision: **add a test for each** (both behaviours are
real, observed live by the verifier, and each check is one assertion in an existing test), and
narrow the heading wording only for the one item that a test cannot pin.
* (a) Dropped empty `experimental` capability, and `listChanged: false` in the 2025 era (F1
  revision 2: the CHANGES bullet says "in both eras", and only the 2026 value is asserted today, at
  `tests/test_mcp_tools.py:1280`). Where: `tests/test_mcp_tools.py`
  `TestProtocolEras.test_server_identity_and_transport_options` (the legacy `initialize` it already
  sends). What: add `capabilities = response.json()["result"]["capabilities"]`, then
  `assert "experimental" not in capabilities` and
  `assert capabilities["tools"]["listChanged"] is False` (both true today, plan-review probe).
  Regression they catch: an SDK or code change that sends `experimental: {}` again, or advertises
  tool-list notifications to 2025 clients, unnoticed. Same inversion check as below.
* (b) Unknown method -> `-32601` on the 2025 path, and `subscriptions/listen` there. Where: same
  class, `test_subscriptions_listen_is_not_served`. What: after the existing 2026-era assertions,
  send the same request (same params) with the default legacy era and assert HTTP 200 and
  `error.code == METHOD_NOT_FOUND`. The general claim ("unknown methods answer -32601 instead of
  -32602") gets a new small test in the same class,
  `test_unknown_method_answers_method_not_found`: `mcp.rpc("bogus/method", {})` legacy -> HTTP 200
  and `error.code == METHOD_NOT_FOUND`; the same with `era="modern"` -> HTTP 404 and the same code
  (a non-spec method skips the SDK's params validation, `server/runner.py` `_inner`, so `{}` is
  fine here, unlike `subscriptions/listen`). If either answer differs, stop and report it rather
  than asserting whatever comes back.
* Doc wording, `docs/CHANGES_vs_main.md` T-230 section: the `subscriptions/listen` bullet gets "(HTTP
  404 on the 2026 path, HTTP 200 on the 2025 path, JSON-RPC `-32601` on both)". The heading
  "**Intended differences (each is pinned by a test):**" becomes "(each is pinned by a test except
  the OpenTelemetry note, which is checked on the lock files)": the OTel bullet is the one claim in
  that list no test can pin (verified by `grep -c 'name = "opentelemetry-sdk"' uv.lock` = 0).
* Check: the two edited tests pass; with the assertion inverted on a scratch copy each one fails
  (the coder runs the inversion once and reverts; the scratch copy is never committed).

F1.4 (M-4) `agent-logs/verifier-t230.md`.
* What: do not rewrite the verifier's text. Append at the end a dated note, for example:
  "Note (coder, 2026-10-16, after this run): the `httpx2>=2.13,<3` dev pin (plan A2) was applied
  after this verification run (`pyproject.toml` dev group and the root lock's dev-group metadata
  only; the installed `httpx2` stayed 2.13.1). The coder re-ran `tests/test_mcp_tools.py` and
  `tests/test_llms_txt.py` (138 passed), ruff and mypy after it; F1's full re-run is in
  `agent-logs/coder-t230-f1.md`." The sections "Overall" and "httpx2 pin (A2)" stay as written.
* Check: `git diff agent-logs/verifier-t230.md` shows additions only, at the end.

F1.5 (N-1) the "lost reset" check that cannot fail.
* Problem: `test_listing_profile_does_not_leak_between_concurrent_requests`
  (`tests/test_mcp_tools.py:1307`) ends with a plain listing "a lost reset would stick to 'all'",
  but each request sets the variable before anything reads it and runs in its own task, so a no-op
  `reset` cannot change that answer (reviewer mutation `mut_noreset.py`: the test still passes).
* What: (i) keep that last assertion (it still checks a plain listing after the gather) but change
  its comment to "a plain listing after the gather is still core"; (ii) add a direct unit test in
  `TestProtocolEras`, e.g. `test_endpoint_clears_the_listing_request_even_on_error`, that calls
  `McpEndpoint` in the test's own task, where a missing reset is visible: a stub manager (small
  class with `async def handle_request(self, scope, receive, send)`) records
  `server_module._LISTING_REQUEST.get()` and raises `RuntimeError`; build
  `McpEndpoint(cast(StreamableHTTPSessionManager, stub))`, call it with a minimal http scope
  (`{"type": "http", "method": "POST", "path": "/mcp", "query_string": b"tools=all", "headers": []}`)
  under `pytest.raises(RuntimeError)`, then assert the recorded value was a `Request` whose
  `query_params["tools"] == "all"` and that `server_module._LISTING_REQUEST.get() is None` afterwards.
  Add a second call where the stub returns normally and assert `get() is None` again. Read the
  variable through the module (`import agentboard.mcp_server.server as server_module`), not a
  `from` import, so a patched module attribute is the one the test sees. No production seam is
  added (`McpEndpoint` and `_LISTING_REQUEST` already exist).
* Check (mutation, scratch only, nothing committed): with the reviewer's plugin
  `PYTHONPATH=<scratchpad>/t230-review uv run pytest -q -p mut_noreset tests/test_mcp_tools.py -k
  "clears_the_listing_request"` the new test FAILS; without `-p mut_noreset` it passes. Record both
  outputs in the coder log. (Plugin path: the session scratchpad's `t230-review/mut_noreset.py`. If
  it is gone, create it in a new scratch folder outside the repo with exactly this content, the
  reviewer's plugin as it was on disk, and point `PYTHONPATH` at that folder:
  ```python
  """pytest plugin: drop the reset (mutation check)."""
  import agentboard.mcp_server.server as s
  from contextvars import ContextVar
  class _NoReset:
      def __init__(self): self.cv = ContextVar("x", default=None)
      def set(self, v): return self.cv.set(v)
      def get(self): return self.cv.get()
      def reset(self, tok): pass
  s._LISTING_REQUEST = _NoReset()
  ```
  It replaces the module attribute that `McpEndpoint.__call__` reads at call time, which is why the
  test must read `_LISTING_REQUEST` through the module. Never put this file under `tests/`.)

F1.6 Re-run list (coder, then record counts in `agent-logs/coder-t230-f1.md`):
1. `uv run pytest -q tests/test_mcp_tools.py tests/test_llms_txt.py` (the edited and neighbouring
   MCP tests; expect 138 + the new tests, 0 failed).
2. The F1.3 inversions and the F1.5 mutation run, as described (expected to fail, then reverted).
3. `uv run ruff check . && uv run ruff format --check .`
4. `uv run mypy src tests examples`
5. Full suite with the CI gate, once, at the end: `uv run pytest --cov=agentboard
   --cov-fail-under=85 -q`. Judged needed: the verifier's full run predates the A2 pin, this is the
   last change before the commit, and the run is about 6 minutes. Expect 3,515 + the new tests
   passed, 17 skipped, coverage >= 96 %.
6. `uv lock --check` (no lock change expected; confirms F1 touched none).
7. Section 4 step 8 leftover grep still prints nothing (F1 adds test text; it must not name the old
   class, module or the client class it replaced).
Not re-run: the live smoke, pip-audit and the live-test project (no runtime, dependency or
`examples/` change in F1).

### Review (Follow-up F1)

Reviewer: plan-reviewer-t230, 2026-10-16. Evidence: the current tree (port implemented),
`agent-logs/reviewer-t230.md`, `agent-logs/verifier-t230.md`, and scratch probes run against the
implemented server. The probes lived in the session scratchpad (`f1probe/`), used the repo's
fixtures through a copied `conftest` import, and changed nothing in the worktree (`git status`
unchanged).

**Verdict: CHANGES REQUIRED** (three small fixes; everything else checks out).

What holds:
* **F1.1 numbers.** Every number matches `agent-logs/verifier-t230.md`: 3,515 passed, 17 skipped,
  96.67 %, 380 s, 0 `MCPDeprecationWarning`, 214 files, live-test 186 passed, 44 smoke checks,
  120 concurrent listings, demo exit 0 in 105 s, pip-audit clean (`verifier-t230.md:9-26`).
* **F1.3 expectations.** I probed them on the implemented server:
  * legacy `subscriptions/listen` gives HTTP 200 with `-32601`;
  * legacy `bogus/method` gives 200 with `-32601`;
  * modern `bogus/method` gives 404 with `-32601`;
  * the legacy `initialize` capabilities have no `experimental` key.

  So every new assertion passes on today's code, and each one fails if inverted.
* **F1.5 reset test.** I wrote the planned test as a scratch probe (stub manager that raises, then
  one that returns; reads through `server_module`). It passes on the current code. Under the
  reviewer's `mut_noreset` plugin it FAILS (`assert <Request> is None`, the variable keeps the
  request after the call). It therefore detects both a dropped `reset` and a reset outside
  `finally`. The plugin replaces the module attribute that `McpEndpoint.__call__` reads at call time
  (`server.py:335, 339`), so the mutation reaches the code under test.
* **F1.2 cross-references.** None of the in-text "section N" references in `CHANGES_vs_main.md`
  (lines 34, 136, 177, 222, 239, 240; 171, 208 and 234 point to other documents) names 8, 9 or 10.
  `agent-logs/fixer-docs-model-name.md:6` ("section 8") and `agent-logs/coder-readme-results.md:48`
  ("section 4") stay valid. No other repo document cites a CHANGES section number.
* **OpenTelemetry wording, the re-run list and scope.**
  * The narrowed heading is accurate: "on by default", "no-op without an SDK" (lock check) and the
    `_otel.py` caveat are source facts, not test facts.
  * The re-run list covers every touched file (tests, docs and the log only; no `src`, lock or
    `examples` change).
  * Scope stays inside the user's request; N-2..N-6 are rightly excluded.

Required changes:
1. **F1.2: a positional reference breaks.**
   * Problem: `docs/CHANGES_vs_main.md:252` (section 10, item 5) says "All of this is uncommitted.
     Nothing above reaches GitHub until someone commits and pushes." Once the T-230 section moves
     to the end as "## 11", it sits *below* that sentence.
   * Required fix: either reword it to "Nothing in this document reaches GitHub until ..." (one
     phrase, same item), or insert T-230 as "## 10" before "Loose ends" and renumber that section
     to "## 11". No document cites "section 10" of this file (checked), so both options are safe.
     Add the choice to F1.2's check.
2. **F1.3: one more claim under the "pinned by a test" heading is unpinned.**
   * Problem: the `subscriptions/listen` bullet says "the capabilities say `listChanged: false` in
     **both eras**". Only the 2026 era is asserted (`tests/test_mcp_tools.py:1280`); no test checks
     the legacy `initialize` value. It is `False` today (probe output:
     `{'prompts': {'listChanged': False}, 'resources': {'listChanged': False, 'subscribe': False},
     'tools': {'listChanged': False}}`).
   * After F1, the narrowed heading ("pinned by a test except the OpenTelemetry note") would still
     overclaim.
   * Required fix: in F1.3(a), add
     `assert response.json()["result"]["capabilities"]["tools"]["listChanged"] is False` next to the
     `experimental` assertion in `test_server_identity_and_transport_options`, with the same
     inversion check. If the coordinator prefers no extra assertion, narrow the bullet's wording
     instead.
3. **F1.5: the fallback for the mutation plugin points at text that does not exist.**
   * Problem: the plan says "if it is gone, recreate the 9-line plugin from
     `agent-logs/reviewer-t230.md` N-1". N-1 names `mut_noreset.py` but does not contain its code
     (`reviewer-t230.md:140-145`), so a coder without the scratchpad file would have to guess.
   * Required fix: paste the plugin into F1.5 verbatim. It currently lives at
     `<session scratchpad>/t230-review/mut_noreset.py`:
     ```python
     """pytest plugin: drop the reset (mutation check)."""
     import agentboard.mcp_server.server as s
     from contextvars import ContextVar
     class _NoReset:
         def __init__(self): self.cv = ContextVar("x", default=None)
         def set(self, v): return self.cv.set(v)
         def get(self): return self.cv.get()
         def reset(self, tok): pass
     s._LISTING_REQUEST = _NoReset()
     ```
   * Also note that the run needs the worktree root on `PYTHONPATH`, next to the plugin folder
     (`PYTHONPATH=<worktree>:<plugin dir>`), when pytest is started with a plugin from outside the
     repo.

Optional (not blocking, outside the user's list):
* "The short version" item 5 of `CHANGES_vs_main.md` ("The only server change is the new open
  `/skill.md` page ...") is stale since T-230 changed the MCP transport. Offer it to the user as a
  follow-up rather than widening F1.
* F1.4's suggested note says the coder re-ran "ruff and mypy". The coder log shows
  `mypy src` (92 files), not `src tests examples`, so write "mypy src" to stay exact.

### Re-review (Follow-up F1, revision 2)

Reviewer: plan-reviewer-t230, 2026-10-17. **Verdict: APPROVED.** All three items are resolved:

1. **Section placement.** T-230 becomes "## 10" just before "Loose ends", which becomes "## 11"
   and stays last, so "Nothing above reaches GitHub" (`CHANGES_vs_main.md:252`) still covers
   T-230. Cross-references hold:
   * No in-file reference names 8 to 11 (lines 34, 136, 177, 222, 239 and 240 cite 1, 3, 4, 5
     and 7).
   * The only external citation of a CHANGES section number is
     `agent-logs/fixer-docs-model-name.md:6` ("section 8"), which is unchanged (grep of `docs/`,
     `agent-logs/`, `README.md` and `CLAUDE.md`).
2. **2025-era `listChanged`.** F1.3(a) now asserts `capabilities["tools"]["listChanged"] is False`
   on the legacy `initialize` (probe: False today), under the same inversion check.
3. **Mutation plugin.** F1.5's embedded plugin is byte-identical to the reviewer's
   `t230-review/mut_noreset.py` (`diff` after stripping the 2-space indent: no output). The
   "never under `tests/`" note is there. The run targets `tests/test_mcp_tools.py` inside the
   repo, so `PYTHONPATH` needs only the plugin folder (`agentboard` is installed in the venv).
