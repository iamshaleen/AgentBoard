# Plan review: Agents Collective, Revision 7

Target: `docs/PLAN_agents_collective.md` Revision 7 (1,882 lines); planner log `agent-logs/planner-agents-collective.md`.
Scope: the Revision 7 changes (MCP 2.3 stateless everywhere, latest A2A, P1 split into Haiku tasks P1-T01..T12), the five departures from Revision 6, and their knock-on effects.
Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted.
- `graphify-out/`: not touched; graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify: none run. Every check was on a known file or line (`uv.lock`, SDK modules, `src/agentboard/config.py`, `tests/conftest.py`, `src/agentboard/app.py`) or a live probe. CLAUDE.md allows skipping the graph for known-location checks.

### Evidence

- **MCP version.** `uv.lock:478-481` pins `mcp` 2.3.0.
- **Stateless mode.** In `mcp/server/streamable_http_manager.py:200-215`, `stateless=True` goes to `_handle_stateless_request`, which builds a fresh `StreamableHTTPServerTransport(mcp_session_id=None, event_store=None)` per request. So there is no `Mcp-Session-Id` header.
- **Protocol methods.** `mcp_types/methods.py:68-123` has `resources/subscribe` for the 2024-11-05 to 2025-11-25 versions and `subscriptions/listen` for 2026-07-28. The plan states this correctly.
- **Default capabilities.** Live probe of `MCPServer(name="x", subscriptions=False)` with one tool: `get_capabilities` returns `prompts=PromptsCapability(list_changed=False)`, `resources=ResourcesCapability(subscribe=False, list_changed=False)` and `tools=ToolsCapability(list_changed=False)`. So the SDK advertises prompts and resources even when none are registered. Learning `mcp-keyless-methods-beyond-llms-txt` (confidence 9) also records that `resources/list`, `prompts/list` and `resources/templates/list` answer with empty results.
- **A2A version.** github.com/a2aproject/A2A/releases: **v1.0.1 is marked Latest** (28 May 2026). It is a bug-fix release: the HTTP binding prefers `application/a2a+json`, a transcoding error fix, and TaskStatus value fixes. Version negotiation is on Major.Minor, so the header stays `A2A-Version: 1.0`.
- **a2a-sdk.** PyPI shows `a2a-sdk` 1.3.0 uploaded 2026-10-27, not yanked, `requires_python >=3.10`. The exact pin `==1.3.0` is valid.
- **Leftover check.** Grepped for `subscribe|notification|elicit|Mcp-Session-Id|resources/updated|collective://|coalesc|test_resources`. The only hits are:
  - historical revision tables;
  - deliberate negatives (§4.22, P3b.1 "sends no elicitation request", P11.4);
  - unrelated A2A names (`pushNotifications`, `SubscribeToTask`).

  §4.16, §4.18, §4.21 conformance, P11.4, §7 and §9 are reworked to pull-based delivery: `inbox_wait` long poll and the bridge's own `/v1/stream` over HTTP SSE. The approved no-missed-events design (`ac_events` with advisory-lock appends, signed `since` cursors, `Last-Event-ID`) is unchanged.
- **AgentBoard defaults.** `src/agentboard/config.py:105` defaults `allowed_hosts` to `["*"]`. `tests/conftest.py:51-120` holds `_repo_root_db_files`, `_sqlite_target` and `_hermetic_repo_root_db_guard`, matching T02's citation.
- **`U2_CHECK`.** Ran verbatim at HEAD: exit 0. `src/agents_collective/` and `tests_collective/` do not exist yet, so T01 starts from a clean tree.

## (a) Stateless MCP

Correct, with one exception: the bridge capability assertions (required change 1).

- Hub wiring in §4.22 matches AgentBoard's T-230 setup and the SDK.
- `invite_accept confirm=Y` returns `join_url` (`{base}/join`) with `needs_human: Y` and never joins. Human-only accept still holds (§4.8, §4.12, P3b.1).

## (b) A2A

Confirmed. Target A2A 1.0.1, header `1.0`, JSON-RPC binding. Operations, public card, extended-card tenants and the error codes are unchanged and still match the spec. The exact pin is valid; O16 rightly flags that the release is one day old.

## (c) Departures 1-5

All five are justified by the user's stateless instruction or by the Haiku task split.

- None breaks a binding decision:
  - **U1:** hosted inbox per member, with MCP and A2A adapters.
  - **U2:** frozen, and the check passes.
  - **U3:** OAuth for chat apps, keys for everything else.
  - **U4:** new package, no rename, no imports.
- AGENTS.md is untouched.
- Moving the CI edit to T11 is correct; CI never points at a missing tree.

## (d) P1-T01..T12

The ordering is sound: skeleton → test package → settings → errors → DB → migrations → logging → copies → app → probe → CI → docs.

- **T01 can start now.** `pyjwt` 2.15.0 is already locked; `uv lock` adds `alembic`.
- No task depends on O1-O17. Login-provider and a2a fields exist only as settings.
- **T11 is safe:** the AgentBoard step is unchanged, `fetch-depth: 0` supports `U2_CHECK`, and the new steps target files T02-T10 created.
- **Boundary:** the AST guard arrives in T02 and the `-I` subprocess probe in T10. Copies are read from source, never imported.

Three gaps would make a Haiku coder guess or hit a known trap (required changes 2 and 3; required change 1 also touches P11.4).

## Verdict: **REQUIRED CHANGES** (three small items; T01 and T02 may start now, since they are not affected)

1. **§4.21 conformance "stateless capability set", P11.4 `test_stateless_surface.py`, §4.22 matrix row "Resources".**
   - The problem: the plan asserts that capabilities "advertise tools only" and that `resources/list` is "refused as method-not-found". With the installed SDK both assertions are false. `MCPServer(..., subscriptions=False)` still advertises `prompts` and `resources` (`subscribe=False`, `list_changed=False`) and answers `resources/list`, `prompts/list` and `resources/templates/list` with empty lists.
   - The fix: restate the stateless invariant as:
     - every `listChanged` is false;
     - `resources.subscribe` is false;
     - the list methods return empty;
     - `resources/subscribe` returns a JSON-RPC error (any code);
     - `subscriptions/listen` is not served;
     - no server-initiated messages;
     - no `mcp-session-id`.
   - Apply the same wording to the hub (`test_mcp_auth.py`). Do not override SDK capabilities by hand.
2. **P1-T03 (settings defaults, ambiguous for Haiku).**
   - The problem: `test_defaults` needs exact values, but the plan never states them. T09's manual check (`curl http://127.0.0.1:8765/healthz`) and the httpx test host (`testserver`) must pass the host allow-list.
   - The fix: list every field with its type and dev default. At least:
     - `env="dev"`;
     - `database_url="sqlite+aiosqlite:///./agents_collective.db"`;
     - `public_base_url="http://127.0.0.1:8000"`;
     - `allowed_hosts`: the dev default must accept `127.0.0.1`, `localhost` and `testserver`, e.g. `["*"]` in dev as at AgentBoard `config.py:105`, which the prod validator refuses;
     - `trusted_proxy_cidrs=[]`;
     - `token_pepper=""` and `secret_enc_key=[]` (both required in prod);
     - `max_request_body_bytes=65536`, plus the wait caps, claim TTLs, invite defaults and quotas from §4.14 and §4.8;
     - `dev_login=False` and `a2a_enabled=False`.
3. **P1-T06 (async Alembic trap).**
   - The problem: `upgrade_to_head(url)` is sync, and `env.py` runs `asyncio.run`. Async tests (`asyncio_mode = "auto"`) that call it would fail with "asyncio.run() cannot be called from a running event loop".
   - The fix: specify Alembic's programmatic async pattern:
     - `async def upgrade_to_head_async(engine)` runs `command.upgrade(cfg, "head")` inside `conn.run_sync(...)`, passing the connection through `cfg.attributes["connection"]`;
     - `env.py` uses that connection when present, and otherwise builds its own async engine;
     - the sync `upgrade_to_head(url)` is only for the CLI and the T10 probe;
     - async tests use the async variant.
   - Name this in T06's test list (`test_upgrade_from_async_test`).

### Recommended (non-blocking)

- T09: cite the copy sources, `src/agentboard/app.py:125-270, 405-586` (envelope, `apply_security_headers`, request-id, host-check and body-limit middleware, handlers), and say which AgentBoard-only middleware to leave out (`McpMethodGuardMiddleware` until P2.9).
- T09/T11: cover `main.main()` with `uvicorn.Server.run` patched, so the 90% gate in T11 does not fail on the server-run line.
- T06: tell the coder that `0001_baseline` imports `agents_collective.db.UTCDateTime` (Alembic renders the type path), so drift compares cleanly.

## User decisions still needed

None block P1.

- **Before P2.4:** O1, O6.
- **Before scheduling P8a after P3b:** O14.
- **Before P8.1:** O16.
- **Before P11.3:** O13.
- **Before P5 / P5.3:** O3, O9, O7.
- **Before PyPI:** O11.
- **Explicit answers needed:** O10, O12.
- **Confirm the defaults:** O15, O17.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: review Revision 7 (coding starts) | Approval gate before Haiku coders | 7 | issues_open | Stateless and A2A claims verified; 5 departures OK; 3 required (capability assertions, T03 defaults, T06 async migrations), 3 recommended |
| Outside Voice (`/codex`) | Optional | Scheduled per phase | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6, P8.8 | n/a | 0 | pending | n/a |

VERDICT: REQUIRED CHANGES. T01-T02 may proceed; fix items 1-3 before T03, T06 and P11. Narrow re-check, then approve.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- Planner: items 1-3.
- User: O1, O3, O6, O7, O9, O10, O11, O12, O13, O14, O15, O16, O17 (none block P1).
