# coder-t219-2: T-221 (T-219 chunk 2) `wait_for_change` (F1)

Status: implemented; the gates are green except for the full-suite numbers still pending (see "Gates"). Scope: docs/PLAN_T219_token_efficiency.md section F (F1), G.1 chunk 2, G.2, G.5 D12, G.6. Not committed, not pushed.

## graphify

- Queries run (read-only): `graphify query "wait status_service evaluate_goal LeftReason goal_met webhook" --budget 3000`. It did not help: the top hits were UI goal badges, the `evaluate_goal()` node in `policy.py`, and an unrelated `wait_for()` in the live-test store. The output was also truncated at 84 of 692 nodes. I fell back to Read and Grep on source for every line-level decision.
- **Graph stale**: this chunk changed code and tests. `graphify-out/` was not written, and `graphify update` was not run. A graphify-runner must refresh the graph.

## What changed (file -> change)

- `src/agentboard/config.py`: `wait_poll_seconds: float = 2.0` (gt 0), `wait_max_seconds: int = 300`, `wait_max_concurrent_per_user: int = 20`. Nothing else in config.
- `.env.example`: `WAIT_POLL_SECONDS`, `WAIT_MAX_SECONDS`, `WAIT_MAX_CONCURRENT_PER_USER` documented.
- `src/agentboard/api/watch_schemas.py` (new): `WaitKind`, `WaitEventName`, `WatchStatusOut` (price as decimal string, currency, in_stock, observed_at, platform), `WatchEventOut`, `WaitOut` (`event`, `events`, `since`, `server_time`).
- `src/agentboard/services/watch_service.py` (new): `wait_for_change(...)`, `encode_cursor`, `decode_cursor`, `request_shutdown()`, `DEFAULT_EVENTS`. Design below.
- `src/agentboard/api/agents.py`: `GET /v1/me/wait` (`ReadAgent`, `Session`, `WatchSessions`). The route calls `session.rollback()` before it calls the service. `_watch_sessionmaker` returns `app.state.sessionmaker` when it is set, otherwise `get_sessionmaker()`, as `wiring._resolve_sessionmaker` does.
- `tests/test_wait_for_change.py` (new): 26 tests.

## Design (as built)

- Snapshot: each read opens its own session from the factory and closes it before the sleep. Queues are advanced with `state_machine.advance_rotation` plus a commit, as `ops.load_queue` does. Goal status is re-evaluated only when a per-queue fingerprint moves (rotation_version, worker_state, assignee, pending verification, interval, lease, newest status id, disputed count, membership goal fields).
- Signature: `sha1("<turn_key>|<goal>|1|-")[:10]` per active membership. Events invert the hash over the known goal values. A `goal_changed` is reported only when the old state can be read back from the hash. A turn that ends with no visible goal change emits nothing.
- Cursor: `base64url(JSON{issued_at, sigs}) "." base64url(HMAC-SHA256[:16] over "<user_id>|<payload>")`. The key is derived from `api_key_pepper`, or from a per-process random key when no pepper is set. Tampered, foreign or malformed cursors raise `InvalidCursor` (400 `invalid_cursor`). Cursors do not survive a restart when there is no pepper.
- Cap: `_WAITERS` per user; beyond the cap the call raises `RateLimited` (429 `rate_limited`). It is taken after cursor validation and released in `finally`.
- Shutdown: `request_shutdown()` sets a flag; waits return `timeout` at their next poll.

## Deviations and decisions

1. `goal_met` and `left` are always reported. The `events` argument controls `your_turn` and `goal_changed` only (`turn`, `goal_changed`, `all`). The `goal_met` token is accepted but adds nothing. Reason: an agent must always learn that it has left. Plan text listed `goal_met` as a filter value; this is a deliberate reading.
2. A wait with `queue_id` tracks only that queue. Other queues keep their cursor signatures, so unfiltered calls still see their changes. A queue that joined after the cursor was issued is tracked only by an unfiltered call.
3. The goal evaluation is gated by the fingerprint, as the plan says. Goal changes that come only from time (freshness aging) are seen at the next fingerprint move, not at once.
4. `wiring.lifespan` is not edited (outside my file list). **Needs one line**: call `watch_service.request_shutdown()` at the start of the shutdown path, before the ticker stops. Without it, a waiting request can hold uvicorn's graceful shutdown for up to `WAIT_MAX_SECONDS`.
5. The state call (no `since`) lists active memberships plus the 20 newest goal-met-left memberships. The goal-met-left rows are display only and are not in the cursor.
6. `GET /v1/me/wait` returns typed JSON (booleans as booleans, decimal string money). Y/N is for chunk 3.

## Tests (tests/test_wait_for_change.py, 26)

- State: state without `since` lists the membership at once with no sleep; state lists every membership of the account and filters by queue; 403 `not_a_member` and 404 `queue_not_found`.
- Wakes: `your_turn` wakes a waiting member; a pending turn returns at once with no sleep; `events=goal_met` suppresses `your_turn`; `goal_met` wakes the exiting member with the corroborated status (`151.00 USD`, from `test_goal_met_exit.corroborate`); a state call after a goal-met exit shows it; a plain leave wakes `left`; `goal_changed` is reported only with `events=all`.
- Timeout and shutdown: no event waits the full timeout, sleeping 3 x 1 s on the fake clock; timeout 0 answers at once; a shutdown ends the wait at its next poll.
- Cursor: tampered variants all give `InvalidCursor`; another account's cursor gives `InvalidCursor`; a validly signed malformed cursor gives `InvalidCursor`; round trip.
- Limits: out-of-bounds timeout and unknown `events` give `InvalidRequest`; the per-account cap gives 429 `rate_limited`, and the slot is released afterwards.
- Connections: `pool_one` is an in-memory shared-cache SQLite with `QueuePool(size=1, overflow=0, timeout=2)` and the production listeners. No connection is checked out during a sleep (service and REST). A waiting caller does not block a writer.
- REST: typed JSON state with a cursor; tampered `since` gives 400 `invalid_cursor`; `timeout_seconds=301` gives 422; anonymous gives 401; unknown queue gives 404.
- Mutation check: removing the route's `session.rollback()` makes `test_rest_wait_holds_no_connection_while_it_sleeps` fail with a pool-timeout 500. The file was restored.

## Gates

- `uv run pytest -q tests/test_wait_for_change.py`: 26 passed (before the final ruff format; behaviour unchanged).
- `uv run ruff check` on my files (`src/agentboard/services/watch_service.py`, `api/agents.py`, `api/watch_schemas.py`, `config.py`, `tests/test_wait_for_change.py`): passed. `ruff format --check` on the same files: passed.
- `uv run ruff check src tests`: **fails outside my files**: `src/agentboard/web/llms_txt.py:159` E501 (chunk 3's in-progress text). Not touched.
- `uv run mypy src`: passed, 91 source files.
- Full suite `uv run pytest -q`: PENDING (see final report).

## Notes for chunk 3

- Service signature: `wait_for_change(sessionmaker: async_sessionmaker[AsyncSession], principal: Principal, *, queue_id: str | None = None, timeout_seconds: int = 50, since: str | None = None, events: str = "turn,goal_met", settings: Settings | None = None, now: datetime | None = None) -> WaitOut` (in `agentboard.services.watch_service`).
- REST: `GET /v1/me/wait?queue_id&timeout_seconds=50&since&events=turn,goal_met`.
- Wire `watch_service.request_shutdown()` into `wiring.lifespan` (see deviation 4).
