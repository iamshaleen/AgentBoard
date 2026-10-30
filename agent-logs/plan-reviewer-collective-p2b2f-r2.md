# Independent P2B2f R2 plan review

2026-10-30. **REQUIRED CHANGES — one remaining material privacy amendment.**

Decision bound to full plan SHA256 `15f6a66fae60bbd57274d5ea47c13616cec570fb1a99b73e7ff3e9338eb118b6`, `docs/collective/PLAN_P2B2f_integration.md` (182 lines). Read full plan across bounded reads and updated planner log. Verified first 144 lines hash to original R1 `8e0e0bb4125bb1d9cf2aaa0f7fbe1d41adb628cbd41543cbd56ddde657b9c661`; HEAD remains `962dff5c75d36d8a603f36f56d858b051aa11f1f`.

Direct independent reviewer assignment: parent explicitly selected gpt-6-astra; runtime independently unattestable, accepted/nonblocking, no attestation invented. Applied already-loaded installed gstack /plan-eng-review and ponytail full. No child agents. Global startup/helpers/telemetry/ledger/outside voices prohibited and not run; this local report does not claim global ledger credit.

Repeated graphify-first query `mcp auth --budget 1000` with supplied interpreter in `/private/tmp/collective-continue-query-p1bhzgud`; same legacy-heavy snapshot (405 hits, 34 shown), insufficient for current interfaces. Targeted source wins. No graph writes; graph stale after docs. No new memory-derived facts.

## Disposition of original findings

1. **GET/SSE control: resolved at plan level.** Item21 puts POST-only method rejection after RequireAuth but before SDK dispatch/task creation, covering both legacy and modern routes independently of protocol headers. Missing/invalid bearer retains401/challenge and insufficient scope403; authenticated unsupported methods405/Allow. Actual legacy `_validate_accept_header` and modern `handle_modern_request` permit JSON+SSE dual Accept in JSON mode; item21 explicitly preserves this and tests JSON-only/dual success versus SSE-only406. Bounded completion/no-orphan tests are explicit, not inferred from stateless flags.
2. **Idle-client revoke: resolved at plan level.** Item22 threads trusted endpoint purpose into `_raw`, both validators and provider lookup. Current `_raw` really precedes SDK ClientAuthenticator, so this repairs the missed caller. Explicit unknown registration400 invalid_client versus known retained client unknown/foreign token200 matches the intended raw-validator/SDK split. Existing internal nullable secret adaptation remains, user-selected purpose is rejected, store re-resolves ownership under mutation locks and issuance retains active lookup. Here removal without admission means no eligibility veto for idle/disabled identities; it does not remove the AuthAdmission serialization lock required elsewhere in the plan.
3. **Pending cleanup: resolved at plan level.** Item23 names existing `_cleanup` semantics and an admission-owned wrapper, at most50 expiry-ordered rows per pass before eligible client selection, on startup/ticks and registration. Existing source deletes only pending rows by selected IDs; no held client/grant cascade is authorized. Fairness behind >50 held clients, no-new-authorize reclamation, live ownership, rollback and independent-connection concurrency tests are specified. Keep its wrapper tiny; no new sweeper is needed.
4. **Privacy: substantially improved, not complete.** Item24 correctly names boundary ownership, detached verifier failures503 versus invalid bearer401, raw Host/Origin preguards, narrow fixed-record logging and cancellation. The original specific emitters are addressed. The additional HTTP200 response and tool/dispatcher emitters below remain outside its explicit contract.

## Required amendment R2-P1 — semantic errors and actual SDK tool/dispatcher logs

Extend item24 and its named mounted tests; no new feature or dependency is needed. “SDK HTTP error responses” must explicitly include JSON-RPC error envelopes and tools/call error results carried with HTTP200. The source demonstrates reachable cases, not a speculative requirement:

- `.venv/lib/python3.13/site-packages/mcp/shared/jsonrpc_dispatcher.py:770–779`: an unmapped handler exception logs `handler for %r raised` with traceback and constructs `ErrorData(code=0, message=str(e))`. Legacy `server/streamable_http.py:669–671` forwards this through `_create_json_response`; a handler fault is not necessarily an HTTP>=400 response, nor an exception escaping the outer boundary. Inject a sentinel-bearing failure in an actual mounted list/dispatch operation to exercise this path.
- `server/mcpserver/tools/tool_manager.py::call_tool` raises `ToolError(f"Unknown tool: {name}")` for an arbitrary caller-supplied name. `server/mcpserver/server.py:443–456` logs that name/error and returns `CallToolResult(content=[TextContent(text=str(exc))], is_error=True)`. An authenticated call to a nonexistent sentinel name reaches this path even though whoami is the only registered tool; no extra domain tool is needed. Tool errors are result envelopes, commonly HTTP200, not top-level JSON-RPC errors.
- `server/mcpserver/tools/base.py::Tool.run` wraps argument ValidationError text in ToolError, so schema-rejected arguments can be echoed in isError content. Do not claim every malformed whoami argument reaches this path: a zero-argument schema may ignore extras. Choose an actually schema-rejected shape or demonstrate its earlier SDK rejection. Unexpected ordinary tool crashes are already generic **on the wire**, but preserve the original cause, which `MCPServer._handle_call_tool` logs with `logger.exception`. No claim that every opaque tool exception reaches response text.
- `server/runner.py::modern_error_data` uses generic wire text for unmapped modern faults but logs `modern request handler raised` with the original exception. The current item24 static emitter list omits this and the MCPServer/legacy dispatcher events above. The modern method guard does not intercept internal POST logs.

Required concrete disposition:

1. In the named local MCP boundary (or an equally small SDK handler wrapper before SDK logging), distinguish trusted auth/method/transport errors from SDK JSON-RPC error envelopes and tools/call `isError` results **irrespective of HTTP status**. Define fixed messages and removal of arbitrary error data/content, including error-result structured content if present. Keep valid response ID, JSON-RPC version, appropriate error code/status, isError shape and required protocol headers. Keep successful whoami data, initialization/discovery/results and202 notification acknowledgement untouched. Do not turn the whole HTTP200 success path into blanket redaction.
2. Preserve trusted OAuth-style401/403 response bodies and their WWW-Authenticate resource-metadata challenges; do not rewrite these into malformed JSON-RPC envelopes merely because their HTTP status is an error. Valid string/integer correlation IDs must round-trip exactly even if an ID contains the sentinel. Only an unvalidated/unparseable ID becomes null. Privacy assertions must exempt intentional validated correlation-ID echo rather than demanding an impossible global substring absence. Recompute framing/content length after any bounded response replacement, and retain no-store/request ID/Allow/Retry-After as applicable.
3. Extend the narrow local Filter AND Formatter policy (or prevent the exact upstream logging) for confirmed `mcp.server.mcpserver.server` tool failure/rejected-argument/unexpected-exception events, `mcp.shared.jsonrpc_dispatcher` handler-failure event and `mcp.server.runner` modern handler-failure event. No broad mcp.* suppression, per-request logger mutation or dependency patch. Preserve fixed useful event identity, level/time and trusted request ID, clear exception graphs/cached text/opaque extras before rendering. Avoid touching otherwise safe logs.
4. Add real mounted 2025 and supported2026 probes: unknown-tool sentinel; actual invalid-input dispatch; injected ordinary handler/tool exception with chained sentinel; HTTP200 top-level error and isError result; retained valid IDs; unchanged trusted401/403 challenge bodies; unchanged successful whoami result. Capture actual emitter records and formatted output, not fabricated records alone. Verify fixed failure data, no unintended sentinel leakage, bounded response memory/completion and no orphan request task. No tests run during this review.

This is one bounded completion of the existing privacy requirement. Items21–23 need no redesign. Source confirms some validation errors are already safe: `handler_exception_to_error_data` maps ordinary pydantic ValidationError to fixed `Invalid request parameters`, and modern generic faults use fixed `Internal server error`; retain those behaviors rather than indiscriminately rewriting all output.

## Architecture, quality, tests and performance

Scope remains complete LOCAL AS/MCP composition with verified human identity only, configured canonical resource, public-none clients, request-private authority and no API-key/domain expansion. Explicit parent exact route plus owned SDK lifespan remains preferable to unguarded SDK auth mounting. Existing D/E cleanup, registry and logging infrastructure are reused. R2's bounded cleanup and static emitter map avoid a generic framework; semantic error handling must also stay bounded and local. Full SQLite/owned PG zero-skip >=90% combined statement/branch coverage, static checks, canonical U2 and separate finished Sol/security/status review remain implementation acceptance gates. No measured performance or runtime acceptance claimed.

Public HTTPS/native ChatGPT validation remains unchecked DEFERRED and does not block local coding once this plan amendment is reviewed. Live handoff, user database migration/server restart and logout redirect remain outside F. No URL or human-validation question is needed now.

Wrote only this new review log. No code/tests/plan/source/config changes, private environment/settings/CLAUDE reads, graph write, global helpers, paid calls, commits or app operations. This is source-based plan review, not execution proof.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Independent R2 /plan-eng-review + ponytail | Exact full R2 SHA | Architecture, quality, tests, performance | 1 | REQUIRED CHANGES | One remaining semantic-error/logging privacy amendment; first three findings resolved |
| Finished implementation/security/QA | After coding | Actual mounted acceptance | 0 | NOT RUN | Existing gates retained |

VERDICT: REQUIRED CHANGES for `15f6a66fae60bbd57274d5ea47c13616cec570fb1a99b73e7ff3e9338eb118b6`. OUTSIDE COVERAGE: no additional agents; runtime model unattestable/nonblocking.

**UNRESOLVED DECISIONS:**
- Planner must resolve R2-P1 and obtain independent review of the new full hash before coding; no public-origin prerequisite or human product decision.
