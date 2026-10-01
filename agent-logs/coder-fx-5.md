- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-fx-5 log — FX-5 REST + MCP transport, composition root, operator CLI (T6 Wave 3)

## Milestones
- [x] M1 source rewrite: api/{errors,schemas,operations,deps,agents,queues,status,webhooks,webhook_bridge}.py, mcp_server/server.py (19 tools), wiring.py (static imports), admin.py; services/errors.py deleted
- [ ] M2 tests adapted (test_error_format, test_rest_api, test_mcp_tools, api_harness) + new test_parity, test_admin_cli
- [ ] M3 gate, live run on :8797, final report
- [x] M2 tests: test_error_format (rewritten mapping table, by-type), test_rest_api (adapted + new v1.1 contract classes), test_mcp_tools (19 tools, twins, instructions), NEW test_parity, NEW test_admin_cli; api_harness unchanged
- [x] M3 gate + live run (port 8797, server PID 77277 stopped by PID; uv wrapper 77275)

## Decisions / deviations
- Errors: `api/errors.py` = `error_parts()` mapping by type (DomainError / HTTPException / pydantic ValidationError via `app.render_validation_errors`); `ApiError`, `map_exception`, `translate_errors`, message classification deleted. REST relies on app.py's DomainError handler; MCP renders the same envelope.
- Free-text policy lives only in services; DTOs (`api/schemas.py`) fix shapes/types (no duplicate max_length/pattern) so REST and MCP give identical codes. `lease_seconds` accepted, ignored. `task_type` allow-list, `check_limit` (1..100) and cursor decoding are done in the shared ops (REST no longer uses `Query(ge/le)` for limit).
- Single coupling module `api/webhook_bridge.py` (set/remove/list_deliveries, `wake()`, start_delivery_worker, start_maintenance). Constants `CONTENT_NOTICE`/`*_UNTRUSTED_FIELDS` duplicated in `api/schemas.py`, equality with `webhooks.sender.CONTENT_NOTICE` tested.
- `WebhookNotFound` (404 `webhook_not_found`) defined locally in `api/errors.py`. `DeliveryOut` includes `last_attempt_at`.
- Webhook routes now load the queue first (unknown queue = 404, was 403).
- `/v1/me`: R-1 (goal object + flat goal_type kept, left_at, consecutive_misses, publish_count, quarantined_until, requested_interval_seconds), R-2 (webhook summary + last delivery state/time, no URL/secret), R-3 (queue {title, product_key, archived}), paginated, general_read. R-4: `latest_by_platform` array, `publishers_24h` only.
- MCP: unknown args rejected in `_BoardMCP.call_tool`; strict bools via `StrictBool` params; 19 tools; instructions + read-tool descriptions carry the untrusted-content rule.
- Found by the whole-suite run: SQLite `database is locked` when concurrent requests race to advance a due queue (read->write upgrade, an engine-level issue; FX-3/FX-1 recommended BEGIN IMMEDIATE). Mitigation in `operations.load_queue`: bounded retry (8, rollback + refresh held objects) also used by create_queue. Test: `TestConcurrentAdvanceRetry`. `test_parallel_creates...` looped 60x green.

## DEFERRED (security phase)
- SEC-2 `test_get_mcp_405_immediately_without_auth` / `_delete_mcp_405` (behaviour implemented in app.py by FX-2 and already covered by test_platform).
- SEC-15 `test_webhook_guard_failures_opaque[loopback, private, dns_failure, no_addresses]` (REST-level); opaque code itself works (webhook_error / 422 webhook_url_not_allowed, functional tests kept).
- No attack scripts, hostile corpora, fuzzing, pip-audit or prove-it-fails runs. SEC-19/CR-9f (unknown arg, string bool) were kept as cheap parity tests in test_parity.

## Pending for orchestrator
- `agentboard.ui.router` registered statically in wiring.py (ui/__init__.py exports it; /ui/ returns 200 live). No pyproject package-data change was specified by coder-ui in the log I read; if the wheel must ship `ui/static/**`, that is FX-2's pyproject.
- `services/__init__.py` docstring still mentions `services.errors` (FX-3/FX-1 file; cosmetic).
