# coder-wp-c log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** `claude-sonnet-5` (built before the Sonnet 5.5 directive)

## Session 2026-09-29

### Task received

Implement WP-C (Core domain: queues, membership & worker rotation) only, per
`docs/PLAN.md` §WP-C: transport-agnostic domain services for identity/uniqueness,
browse/search, join/leave/goals, status persistence, and the full worker-rotation
state machine + background tick. Flagged as the schedule long pole and highest-risk
logic (S12) — extra care taken on the rotation state machine and its concurrency
guarantees. Read REQUIREMENTS.md, ARCHITECTURE.md (esp. §5-§9), CODING_STANDARDS.md,
and PLAN.md's WP-C section first, plus WP-A's models/db/config/canonical/schemas and
`tests/conftest.py`/`tests/factories.py` to build against exact existing interfaces.
WP-B (auth/rate-limit) was being built in parallel in `security/**`/`api/agents.py`
— never touched.

### Files created

- `src/agentboard/services/{__init__.py, errors.py, queue_service.py,
  membership_service.py, status_service.py, flag_service.py}`
- `src/agentboard/rotation/{__init__.py, state_machine.py, tick.py}`
- `tests/{test_queue_uniqueness.py, test_queue_concurrency.py, test_rotation.py,
  test_membership.py, test_status_service.py}`

### Key design decisions

**Rotation transaction model (§7.4/§7.5, R3/R4) — SAVEPOINTs, not full
rollback/commit, for the guarded update.** `rotation/state_machine.py`'s
`guarded_queue_update()` is the one `rotation_version`-guarded conditional `UPDATE`
primitive, reused as-is by `status_service.publish()`'s atomic publish+transition
(§7.5) so there is exactly one mechanism for "guard held vs. lost" everywhere.
Critically, `advance_rotation()`'s retry loop applies each attempt's membership
writes + the guarded queue UPDATE inside `session.begin_nested()` (a SAVEPOINT), not
a bare `session.rollback()`. This matters for composability: `membership_service.
leave()` flushes the membership deactivation *before* calling `advance_rotation()`
in the same session/transaction; if a lost guard triggered a *full* rollback, it
would also discard that prior, unrelated flush. A SAVEPOINT rollback only undoes
statements issued after it began, so a losing racer's own attempt unwinds cleanly
without disturbing the caller's other pending work. `advance_rotation()` itself
therefore never calls `session.commit()`/`session.rollback()` on the outer
transaction — only SAVEPOINT begin/rollback-on-exception for its own retries; the
top-level caller (a public service function, or `rotation/tick.py`) owns exactly one
final `commit()`. This is documented at length in `state_machine.py`'s module
docstring since it's the trickiest invariant in the file.

**Two SQLite-specific correctness bugs found and fixed during development (not
obvious from the architecture doc, worth flagging for the other WPs and for
reviewers):**

1. **SQLite round-trips `DateTime(timezone=True)` as *naive* on read-back.**
   Verified empirically: insert a tz-aware `datetime`, `populate_existing=True`
   re-fetch it in a fresh query, and `.tzinfo` is `None`. Comparing that naive value
   against a freshly computed `utcnow()` (aware) raises `TypeError: can't compare
   offset-naive and offset-aware datetimes`. Fixed with a small `to_aware_utc()`
   helper (`rotation/state_machine.py`, exported via `rotation/__init__.py` and
   reused by `status_service.py`) applied at every comparison site (`lease_expires_
   at`, `next_check_due_at`, `last_worked_at`, `joined_at`, and the incoming `now`
   parameter itself, since a caller might legitimately pass through a naive value it
   read back from the DB). **This will bite WP-D/WP-E too** anywhere they compare a
   DB-sourced timestamp against a computed "now" — flagging so they don't rediscover
   it independently.
2. **`session.expire_all()` is unsafe here — it expires caller-owned objects.**
   `advance_rotation(session, queue, ...)` initially called `session.expire_all()`
   before re-fetching, to guarantee a concurrent *other session's* committed change
   is picked up. But `expire_all()` expires *every* object in the identity map,
   including the `queue`/`membership` objects the *caller* passed in and may still
   hold a reference to. A synchronous attribute access on an expired object outside
   an `await` (e.g. evaluating `queue.id` as a plain function argument) trips
   SQLAlchemy's asyncio "MissingGreenlet" guard — reproduced this exactly via
   `test_rotation.py`'s own test suite before fixing it. Fix: every id needed from a
   caller-owned object is captured into a plain local variable *before* any fetch
   that could disturb it (`queue_id = queue.id` etc., documented inline everywhere
   it matters — `state_machine.py`, `status_service.py`, `flag_service.py`,
   `queue_service.py`'s post-rollback `creator` access), and `expire_all()` is not
   used at all — every fetch that needs guaranteed freshness uses `session.get(...,
   populate_existing=True)` (or `.execution_options(populate_existing=True)` on a
   `select()`) instead, which forces that *specific* fetch to overwrite the identity-
   mapped object's attributes regardless of prior expiration state, without touching
   unrelated objects.
3. **Related: bulk `UPDATE ... execution_options(synchronize_session=False)`
   leaves the ORM identity map silently stale.** Initially used `synchronize_
   session=False` for all the miss-increment/reset/decay bulk updates (to avoid
   relying on ORM auto-sync subtleties). This is fine for `state_machine.py`'s own
   internal logic (it always re-fetches via `populate_existing=True`), but it means
   an *external* caller (including my own tests) doing a plain `session.get(Member
   ship, id)` afterward — without `populate_existing=True` — gets the **stale
   cached Python object**, not the DB's true post-update value (proven empirically:
   `session.get()` returned the pre-update `consecutive_misses` after a committed
   bulk update). Switched every bulk update (`guarded_queue_update` and all
   membership miss/reset/decay updates in `state_machine.py`, `status_service.py`,
   `flag_service.py`) to `synchronize_session="fetch"`, which keeps identity-mapped
   objects correctly synced as a side effect of the UPDATE statement itself —
   verified this also correctly reports `rowcount` and correctly *reverts* the
   in-memory sync on a SAVEPOINT rollback (the touched objects become expired, same
   as any other SAVEPOINT-rolled-back write, which is safe given point 2's fix).
   **Flagging for WP-D/WP-E**: don't reach for `synchronize_session=False` on bulk
   ORM updates without checking whether anything downstream reads the identity-
   mapped object afterward — `"fetch"` (or `"evaluate"` where applicable) is the
   safer default here.

**`FR-4`/S3 concurrency test needed a *different* engine than `tests/conftest.py`
provides.** `conftest.py`'s `db_engine`/`db_sessionmaker` bind to `sqlite+aiosqlite
:///:memory:` behind `StaticPool` — a single physical DBAPI connection handed out
(not blocked) to every checkout. Empirically (throwaway script, kept as reasoning in
`test_queue_concurrency.py`'s module docstring), truly concurrent `asyncio.gather`'d
sessions sharing that one connection can **silently lose a winner's already-
committed row** when a losing racer's `rollback()` fires while the winner's
transaction is still open on the shared connection — i.e. it's not just "won't
exercise the race," it can produce an outright wrong result (zero rows where exactly
one should exist), which would make a *correct* `create_or_get` implementation fail
the test. Root cause: multiple SQLAlchemy `AsyncSession`s checked out from
`StaticPool` are not given independent transactions — they interleave statements on
the literal same underlying SQLite transaction. Fix: `test_queue_concurrency.py` (and
`test_rotation.py`'s `TestConcurrentAdvanceRotation`, which has the same genuine-
concurrency need for R3) build their own temp-file-backed SQLite engine with the
*default* connection pool (real per-checkout connections, WAL + `busy_timeout`, same
pragmas as `agentboard.db.build_engine`) instead of reusing `conftest.py`'s fixtures.
This only affects these two test modules; `conftest.py`/`tests/factories.py` were not
touched (WP-A's files). **Flagging for the orchestrator/WP-D**: any other WP writing
a *genuine* concurrent-writers test (not just "multiple sessions, sequential access")
should use this same temp-file-engine pattern, not `conftest.py`'s `StaticPool`
fixtures.

**Commit ownership convention**: each *public* service entrypoint (`queue_service.
create_or_get`, `membership_service.join`/`leave`/`set_goal`, `status_service.
publish`, `flag_service.flag`) commits exactly once, at the end of its own unit of
work, and is meant to be the *first* substantial DB work in whatever session/request
called it (documented on each function). `advance_rotation()` and the private `join_
within_transaction()` helper are the two exceptions that never commit themselves —
`advance_rotation` per the SAVEPOINT model above, `join_within_transaction` because
`queue_service.create_or_get` needs the auto-joined membership insert to land in the
*same* transaction/commit as the queue insert (R11). `rotation/tick.py` is the one
caller that uses `advance_rotation` as its entire unit of work and so commits (or
rolls back on an unexpected exception) after each queue it processes, in its own
per-queue session.

**R11 auto-join implemented at the `queue_service` layer, not inside `membership_
service.join()`.** The "duplicate create by an already-active member leaves goal
untouched" rule is specific to the *auto-join-on-create* path (ARCHITECTURE §6's
table), not to the general-purpose `join_queue` endpoint's semantics (where the
existing behavior for re-supplying a goal while already active is intentionally to
apply it — not specified either way by the architecture doc, and not contradicted by
any required test, so implemented as "idempotent update" rather than silently
ignored, to keep `set_goal`-via-`join` useful). `create_or_get` therefore special-
cases "existing + active → membership untouched, goal ignored" itself before
delegating to the shared `join_within_transaction` helper for every other case
(new row, reactivate-from-left, non-member joining a duplicate).

**`services/errors.py` (per orchestrator decision)**: typed domain exceptions
(`NotAMember`, `NotYourTurn`, `LeaseExpired`, `NoAssignableMember`, `InvalidStatus
Update`, `AlreadyFlagged`, plus `StatusUpdateNotFound`/`QueueNotFound`/`InvalidGoal`/
`InvalidQueueConfig` as needed by what the services actually raise) live in WP-C's
own `services/errors.py`, following the same pattern WP-A used for `WeakIdentity`/
`InvalidGtin` in `canonical.py` (no shared top-level `errors.py` exists in the repo).
`DuplicateQueue` is deliberately **not** an exception — per the orchestrator note,
duplicate create is handled via `create_or_get`'s idempotent `(queue, created)`
return, never an error.

**`pick_next()` kept as a pure function** (no DB access) taking `active: list[
Membership]`, an optional `cursor_key: tuple[datetime, str] | None`, `max_
consecutive_misses`, and an optional `pending_miss_overrides: dict[str, int]` (so a
not-yet-flushed miss increment is honoured when deciding whether the *just-missed*
member is still assignable, without a second DB round-trip). This makes the stable-
cursor logic directly unit-testable without any DB fixture (`test_rotation.py`'s
`TestPickNext`), which is where the wrap-around/skip-over-threshold/override
semantics get their most precise coverage.

**§7.6 fallback (no-assignable-member) resets *every* active member's misses to 0
unconditionally** rather than only the ones actually over threshold — logically
equivalent (the spec's own wording: "reset `consecutive_misses=0` for all active
members") and simpler than computing a per-member conditional reset.

### Public interface for WP-D / WP-E

**`agentboard.services.queue_service`**
- `async def create_or_get(session, *, task_type, title, identifiers, creator: Agent, check_interval_seconds=None, lease_seconds=None, goal: GoalInput|None=None, settings=None, now=None) -> tuple[TaskQueue, bool, Membership, bool]`
  — `(queue, created, membership, membership_created)`. Raises `WeakIdentity`/
  `InvalidGtin` (from `agentboard.canonical`) or `InvalidQueueConfig` (own
  `services.errors`) before writing anything. Commits internally.
- `async def search(session, *, task_type, identifiers) -> TaskQueue | None`
  — raises `WeakIdentity`/`InvalidGtin` same as create.
- `async def browse(session, *, task_type=None, q=None, state: WorkerState|None=None, limit=50, cursor=None) -> BrowsePage` (`.items`, `.next_cursor`).

**`agentboard.services.membership_service`**
- `GoalInput(goal_type: GoalType, target_price_minor: int|None=None, target_currency: str|None=None)` — the plain-dataclass goal DTO used across `join`/`set_goal`/`create_or_get`.
- `async def get_membership(session, *, queue_id, agent_id) -> Membership | None`
- `async def join(session, *, queue, agent, goal=None, now=None) -> tuple[Membership, bool]` — raises `InvalidGoal`. Commits.
- `async def leave(session, *, queue, membership, settings=None, now=None) -> TaskQueue` — commits; drives rotation as a vacate (R2, no miss) if `membership` was the assignee.
- `async def set_goal(session, *, membership, goal: GoalInput) -> Membership` — raises `InvalidGoal`. Commits.

**`agentboard.services.status_service`**
- `StatusPublishInput(platform, in_stock, observed_at, price_minor=None, currency=None, promo_code=None, promo_description=None, platform_ref=None, source_url=None)` — no `is_scheduled` field, by design (R12).
- `async def publish(session, *, queue, membership, payload: StatusPublishInput, settings=None, now=None) -> StatusUpdate` — raises `NotYourTurn`, `LeaseExpired` (also on a lost `rotation_version` guard, R4), `InvalidStatusUpdate` (§8 sanity). No row is ever persisted on any of these. Commits on success.
- `async def latest(session, *, queue_id) -> StatusUpdate | None`
- `async def history(session, *, queue_id, limit=50, cursor=None) -> HistoryPage`
- `def goal_reached(status_update: StatusUpdate | None, membership: Membership) -> bool | None` — pure function, per-reader derivation (§8).

**`agentboard.services.flag_service`**
- `async def flag(session, *, status_update_id, membership, reason: FlagReason, note=None) -> tuple[StatusUpdate, int]` — raises `StatusUpdateNotFound`, `NotAMember`, `AlreadyFlagged`. Commits.
- `FLAG_DISPUTE_THRESHOLD = 2`; `def is_disputed(flags_count: int) -> bool`.

**`agentboard.rotation` / `agentboard.rotation.state_machine`**
- `async def advance_rotation(session, queue: TaskQueue, *, settings=None, now=None) -> TaskQueue` — the lazy-call entrypoint (§7.3): call this at the start of any queue-touching request. Never raises for normal operation; does not commit unless it applied a change (see transaction-model note above — callers using it as their whole unit of work must commit afterward themselves).
- `async def guarded_queue_update(session, queue, updates: dict) -> bool` — the raw `rotation_version`-guarded UPDATE primitive, reused by `status_service.publish()`.
- `def pick_next(active, cursor_key, max_consecutive_misses, pending_miss_overrides=None) -> Membership | None` — pure function.
- `def to_aware_utc(dt: datetime) -> datetime` — normalises a possibly-SQLite-naive datetime to UTC-aware; needed by any code (WP-D included) comparing a DB-sourced timestamp against a computed `now`.

**`agentboard.rotation.tick`**
- `async def due_queue_ids(session, *, now=None) -> list[str]`
- `async def run_tick_once(sessionmaker, *, settings=None) -> int` — one full pass.
- `def start(sessionmaker, *, settings=None) -> RotationTicker` / `await RotationTicker.stop()` — background `asyncio.Task` loop, wakes every `settings.rotation_tick_seconds`. **WP-D**: wire `start()`/`stop()` into `create_app`'s lifespan via `wiring.py`'s guarded import, passing the process-wide `agentboard.db.get_sessionmaker()`.

### Deviations from the plan

None from the required file list or acceptance criteria. Two implementation
decisions beyond what PLAN/ARCHITECTURE spell out explicitly, both covered above:
(1) the SAVEPOINT-based transaction model for `advance_rotation`'s retries (§7.4
describes "roll back the whole transaction" — implemented as a SAVEPOINT-scoped
rollback specifically so composing `advance_rotation` inside a larger unit of work,
e.g. `leave()`, stays safe; the net effect for a standalone call is identical); (2)
`test_queue_concurrency.py`/`test_rotation.py`'s concurrent test build their own
temp-file SQLite engine rather than reusing `conftest.py`'s `StaticPool`/`:memory:`
fixtures, for the correctness reason detailed above — no `conftest.py`/`factories.py`
changes were made or needed.

### Verification (final clean state)

```
$ uv run ruff check .
All checks passed!

$ uv run ruff format --check .
46 files already formatted

$ uv run mypy src
Success: no issues found in 33 source files

$ uv run pytest tests/test_queue_uniqueness.py tests/test_queue_concurrency.py tests/test_rotation.py tests/test_membership.py tests/test_status_service.py -q
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 0.67s
```

Re-ran the required-tests command 5x in a row (concurrency tests are inherently
timing-sensitive) — 77 passed every time, no flakes observed.

Full-repo `uv run pytest -q` (includes WP-A's and WP-B's completed test files,
running in the same working tree in parallel with this session): **169 passed**, no
collisions with WP-B's `security/**`/`api/agents.py`/`test_auth.py`/`test_rate_
limit.py` (none of which were read for anything beyond confirming they exist and
weren't touched).

### Status

All WP-C required tests green (including 3 extra light `rotation/tick.py` tests
beyond the literal required list, since tick.py is an owned file with zero coverage
otherwise); ruff + mypy clean; `services/**` and `rotation/**` contain no FastAPI/
HTTP imports (grep-verified). No files outside WP-C's ownership were created or
modified.
