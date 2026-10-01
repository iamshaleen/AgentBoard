# coder-wp-d log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** `claude-sonnet-5-5`

## Session 2026-09-29

### Task received
Implement WP-D only: REST routers for queues/membership/status/flags, MCP transport (official
`mcp` SDK, streamable HTTP at `/mcp`), and the composition root `wiring.py`, plus
`tests/test_rest_api.py`, `tests/test_mcp_tools.py`, `tests/test_error_format.py`. WP-A/B/C
are frozen; WP-E (webhooks) is built in parallel and only consumed through its service
contract (`agentboard.webhooks.sender`, `api.webhooks:router`, `delivery_worker.start`).

### Key decisions
- **One operations layer for both faces.** `api/operations.py` holds every operation as
  `async def op(session, agent/queue/membership, body) -> pydantic response`; the REST
  routes and the MCP tools both call it, so parity is structural, not hand-maintained.
  Auth/rate-limit/membership resolution stays with the caller: REST uses WP-B's
  `require_rate_limit(...)`/`require_member` as dependencies; MCP calls the *same* WP-B
  callables directly (`require_agent(request, session)`, `require_rate_limit(action)(agent)`,
  `enforce_register_rate_limit(request)`, and WP-B's own `register_agent`/`get_me` functions),
  so no auth logic is re-implemented.
- **Errors.** `ApiError` subclasses `fastapi.HTTPException` with `detail={"code","message",
  "details"}` so WP-A's existing handler renders the §12.3 envelope with `request_id`; no new
  handler needed. `translate_errors` decorates every operation and maps known domain
  exceptions -> `ApiError` (table below). MCP catches `HTTPException` and renders the same
  triple as an `isError` tool result. Rejected: registering separate exception handlers per
  domain type (would not help MCP, and would hide the mapping from the ops layer).
- **`InvalidStatusUpdate` classification by message** (WP-C raises one type). `observed_at is
  too ...` -> `stale_observation`; `... both be present or both absent` -> `currency_mismatch`;
  else `invalid_request`. Fragile by nature, so `test_real_wp_c_messages_classify_as_documented`
  pins it against WP-C's real messages.
- **Idempotent create**: `201` new / `200` existing, `created` flag, flat response
  (queue fields + `created`, `membership`, `membership_created`, `webhook_secret`,
  `webhook_error`) matching §12.2's example; MCP returns the identical JSON. After
  `create_or_get` I call `advance_rotation` so the response reflects the (due-immediately)
  first assignment, as in §12.2's example (`state: ASSIGNED`).
- **Webhook on create/join is best-effort and reported, not fatal.** `create_or_get` commits the
  queue/membership before the webhook can be validated (SSRF guard), so a bad URL would
  otherwise leave a created queue behind an error response. The queue call succeeds and the
  refusal appears as `webhook_error {code, message}`; the caller retries via `PUT …/webhook`.
  R11: webhook (like goal) is ignored when the caller was already an active member.
- **404 before 403.** Membership-scoped routes list a queue-loading dependency
  (`deps.py`, does `load_queue` = 404 + lazy `advance_rotation` + commit) *before* WP-B's
  `require_member`, so unknown queue -> `queue_not_found`, known queue/non-member ->
  `not_a_member`, and always 401 first. `Annotated[..., Depends(require_rate_limit(x))]` aliases
  are built once at import so one request consumes one token (tested).
- **Publish.** `StatusPublishBody` has `extra="forbid"`: a client-sent `is_scheduled` is
  refused (422, nothing written) rather than silently ignored (CODING_STANDARDS §7 wins over
  the ARCH "ignored" wording; either way the value can never reach the service).
  `platform` is lowercased/stripped, `currency` upper-cased, `observed_at` must be
  timezone-aware. Fan-out (`sender.enqueue_deliveries`) runs after commit, wrapped in
  try/except; the response is built *before* the call because a failed fan-out rolls the
  session back (expiring loaded objects -> MissingGreenlet).
- **MCP transport.** `FastMCP` subclass, `stateless_http=True, json_response=True`, so each
  POST is self-contained and the Bearer key is resolved per call (no session can outlive a
  key). Registered as a plain Starlette `Route("/mcp")` taken from `streamable_http_app()`
  rather than `app.mount("/mcp", ...)`, so `POST /mcp` works without Starlette's trailing-slash
  307. `wiring.lifespan` enters `session_manager.run()`. Tool results are `CallToolResult`
  (structuredContent + JSON text); the subclass overrides `call_tool` so argument-validation
  failures, unknown tools and unexpected exceptions also use the §12.3 envelope
  (`invalid_request` / `internal_error`, details logged server-side only). DNS-rebinding
  protection is off deliberately (Bearer header auth, no cookies).
  MCP DB sessions come from `app.dependency_overrides.get(get_session, get_session)` so the
  same override that swaps the DB for REST tests applies to MCP.
- **wiring.py**: fixed-path guarded lazy imports (`_load`) for 5 routers + MCP mount +
  tick + delivery worker; ImportError/missing attribute is logged and skipped. `lifespan`
  (reverse-order shutdown via `AsyncExitStack`): MCP session manager, then session factory
  (`app.state.sessionmaker` if set, else `init_models()` + `get_sessionmaker()` so a fresh
  SQLite file works on first boot), then tick, then worker (`start` may be sync or async).
- **Header propagation workaround**: WP-A's `_http_exception_handler` renders the envelope but
  drops `exc.headers`, so `Retry-After` on 429 (ARCH §11) never reached clients. I cannot edit
  `app.py`; `wiring.configure_app` wraps the registered `HTTPException` handler to copy
  `exc.headers` onto its response (tested).
- **Test harness detail**: `session_manager.run()` holds an anyio task group that must be
  entered/exited in one task, which pytest-asyncio generator fixtures are not; `running_mcp` in
  `tests/api_harness.py` runs it in a dedicated owner task.

### Exception -> HTTP mapping
| Exception | HTTP | code |
|---|---|---|
| `WeakIdentity` | 422 | `weak_identity` |
| `InvalidGtin` | 422 | `invalid_gtin` |
| `InvalidQueueConfig`, `InvalidGoal` | 422 | `invalid_request` |
| `InvalidStatusUpdate` (`observed_at is too ...`) | 422 | `stale_observation` |
| `InvalidStatusUpdate` (price/currency pairing) | 422 | `currency_mismatch` |
| `InvalidStatusUpdate` (other) | 422 | `invalid_request` |
| pydantic `ValidationError` (MCP args/body) | 422 | `invalid_request` (+ `details.errors`) |
| FastAPI `RequestValidationError` (REST, WP-A handler) | 422 | `invalid_request` |
| bad pagination cursor | 400 | `invalid_request` |
| `services.errors.NotAMember` / `security.auth.NotAMember` | 403 | `not_a_member` |
| `QueueNotFound` | 404 | `queue_not_found` |
| `StatusUpdateNotFound` | 404 | `status_not_found` |
| missing webhook on delete | 404 | `webhook_not_found` (mirrors WP-E's REST route) |
| `NotYourTurn` | 409 | `not_your_turn` (`details.queue_id`) |
| `LeaseExpired` | 409 | `lease_expired` (`details.queue_id`) |
| `AlreadyFlagged` | 409 | `already_flagged` |
| `AlreadyAMember` | 409 | `already_a_member` |
| `NoAssignableMember` | 409 | `no_assignable_member` |
| rate limit (WP-B) | 429 | `rate_limited` + `Retry-After` |
| WP-B `AuthError`s, WP-E webhook errors | their own `status_code` | their own `code` (+ `details.reason`) |
| anything else | 500 | `internal_error` (generic message) |

### Files created
`src/agentboard/api/{__init__,errors,schemas,operations,deps,queues,status}.py`,
`src/agentboard/mcp_server/{__init__,server}.py`, `src/agentboard/wiring.py`,
`tests/{test_rest_api,test_mcp_tools,test_error_format,api_harness}.py`.
No WP-A/B/C/E file and no pyproject/uv.lock change (the `mcp` dependency was already there).

### Verification (final run)
```
$ uv run ruff check .
All checks passed!
$ uv run ruff format --check .
69 files already formatted
$ uv run mypy src
Success: no issues found in 49 source files
$ uv run pytest tests/test_rest_api.py tests/test_mcp_tools.py tests/test_error_format.py -q
194 passed in 7.15s
$ uv run pytest -q
692 passed in 10.91s
```
