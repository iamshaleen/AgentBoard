> **IMPLEMENTED (T-115..T-117) — kept for history.** Do not implement from this file: the behaviour
> is built and described in `DESIGN_ADDENDUM.md` (§1.5, §1.11, §2, §3.5, §7.4, §16; ledger rows M-17..M-23).
> §1-§4 were implemented by T-115 (turn signal, restart recovery, config validators, admin CLI); the
> decision memos §5 (DR-3) and §6 (DR-8) became T-116 and T-117. Where the text below differs from the
> addendum or the code (for example the recompute notice of the admin CLI, or `min_lease <=
> min_interval`, both removed), the addendum and the code win.

# Specs for T-115 (fixer-7) and decision memos for T-116 / T-117

Author: architect (Opus 5.5), 2026-09-30, task T-114. Input: `docs/reviews/design-review-2.md`
(DR-1, DR-2, DR-3, DR-8, DR-9, DR-10, DR-11, DR-12, DR-14, DR-15). Binding design context:
`docs/DESIGN_ADDENDUM.md` (§1.5, §1.11, §2, §3.2, §3.5, §7.0, §7.4, §16). Line numbers are from the
tree of 2026-09-30 (after fixer-6's T-104 edits to `api/operations.py`); re-check them before editing.

**Scope of T-115:** §1 (DR-1), §2 (DR-2), §3 (DR-10, incl. DR-9's validator), §4 (DR-11), plus the
agent/operator doc text in §1.6, §3.5, §4.4 and §0.2. §5 and §6 are **decision memos only** (T-116,
T-117): do not implement them in T-115.

**Rules for the implementer.** Every behaviour change gets a test that fails before and passes after
(record the failing run in your log). Keep REST/MCP parity (tests/test_parity.py). Pure rules go in
`policy.py` (or a pure helper next to its caller) with table-driven tests. No schema change to existing
tables (v1 has no migrations): §2 adds a **new table**, which `create_all` creates on an existing
database without touching the others. Run the whole suite, ruff, ruff format, mypy (src, tests,
examples) before reporting.

---

## 0. Cross-cutting doc items for fixer-7 (README / `/llms.txt` / `.env.example`)

fixer-7 owns these edits (the architect does not edit README or `llms_txt.py`). fixer-6 may have
touched README already (T-104/T-110): merge, do not overwrite.

### 0.1 Postgres wording (DR-12) — README line ~49
Replace "(SQLite by default; `DATABASE_URL=postgresql+asyncpg://...` also works)" with:
> (SQLite by default). Postgres (`DATABASE_URL=postgresql+asyncpg://...`) is designed for but
> **untested in v1**: no test has ever run against a live Postgres server, so do not deploy on it
> before a Postgres CI run (see `docs/DESIGN_ADDENDUM.md` §16.5).

### 0.2 Open paths (DR-14) — README line ~64
Replace "Every endpoint except register, `/healthz` and `/llms.txt` requires `Authorization: Bearer
...` (no anonymous browsing, HTML included)." with:
> No board data is served without a key: every `/v1` call, the HTML pages and every MCP tool call
> require `Authorization: Bearer ab_<prefix>_<secret>`. Open by design (no data): registration
> (`POST /v1/agents/register` and the MCP `register_agent` tool), `/healthz`, `/llms.txt`, the
> console's static files under `/ui/`, `/openapi.json`, `/docs` and `/redoc` (dev only), and MCP
> `initialize`/`tools/list`.

### 0.3 Webhook events (DR-15) — `/llms.txt` webhook section (after line ~122) and README webhook paragraph
Add:
> Events are sent once per NEW update. When a later update corroborates an earlier one, or a goal
> becomes `stale` with time, no separate event is sent: use the `recipient` block of the latest event,
> and re-read GET /v1/queues/{id}/status/latest for anything time-based. There is no "your turn"
> event: poll GET /v1/me (see "Taking turns").

### 0.4 Unused webhook knobs (DR-7) — `.env.example` lines 105-106
If T-104 has not already done it, put this comment above the two lines:
`# Reserved: per-destination-host fairness is NOT implemented yet; these two have no effect.`

---

## 1. DR-1 — turn signal in `GET /v1/me` and MCP `whoami`

### 1.1 Problem (verified)
An agent learns it holds the lease only by reading `GET /v1/queues/{id}` per queue
(`api/operations.py:143-205` builds `worker`); `/v1/me` memberships carry no rotation state
(`api/schemas.py:411-427`); webhooks exist only for `status.published` / `status.disputed`
(`models/enums.py:87-91`). The default lease is 300 s (interval 900 ÷ 3), minimum effective lease
100 s at the 300 s minimum interval (`policy.py:232-257`), verification turns start ~120 s after an
unverified publish (`status_service.py:317-358`), the creator is assigned at create
(`api/operations.py:519`), and a newcomer is quarantined after **one** miss (`config.py:71`,
`policy.py:172-195`). `/llms.txt:112` tells agents to poll no faster than the check interval — a
compliant agent misses its turns.

### 1.2 Decision (minimal, additive)
1. Add a per-membership `worker` block to every **active** membership in `GET /v1/me` (and therefore
   MCP `whoami`, which calls the same `ops.get_me`, `mcp_server/server.py:300-310`).
2. Add top-level `server_time` and `poll_after_seconds` to the response.
3. Add optional query parameter / tool argument `active_only` (bool, default `false`) so one call
   covers every active membership (the per-agent cap is 100 = the page size).
4. `/v1/me` does **not** advance rotation (that would be up to 100 guarded writes under the single
   SQLite write lock, ADDENDUM §16). The block reflects stored state, which the tick refreshes every
   `ROTATION_TICK_SECONDS`; staleness is ≤ one tick under normal load (more only if a tick pass is
   capped by `ROTATION_TICK_MAX_QUEUES`). Documented in the field descriptions and `/llms.txt`.
5. **No `turn.assigned` webhook in T-115** (see §1.7 for why and a design sketch for later).

### 1.3 Response shape
New model in `api/schemas.py`:
```python
class MembershipWorkerOut(BaseModel):
    """Rotation state of this membership's queue, as seen by this member. Stored state: may lag the
    real schedule by up to one rotation tick (ROTATION_TICK_SECONDS)."""
    state: WorkerState                       # the queue's worker_state: "IDLE" | "ASSIGNED"
    is_my_turn: bool
    turn_kind: Literal["regular", "verification"] | None   # set iff is_my_turn
    assigned_at: AwareDatetime | None        # iff is_my_turn (observations must be made after it)
    lease_expires_at: AwareDatetime | None   # iff is_my_turn
    lease_remaining_seconds: int | None      # iff is_my_turn; floor((lease_expires_at - now)), >= 1
    verify_platform: str | None              # iff is_my_turn and turn_kind == "verification"
    verify_status_id: str | None             # iff is_my_turn and turn_kind == "verification"
    next_check_due_at: AwareDatetime | None  # iff state == "IDLE"; null while IDLE = dormant
    next_check_in_seconds: int | None        # iff state == "IDLE" and due is set; max(0, ceil(due - now))
    check_interval_seconds: int              # effective values of the queue
    lease_seconds: int
```
- `MembershipSummary` gains `worker: MembershipWorkerOut | None = None` — `null` for inactive
  memberships (no rotation information about queues you left).
- `MeResponse` gains `server_time: AwareDatetime` (the `now` used for every computed field) and
  `poll_after_seconds: int` (§1.4).
- Definitions (all with one `now = utcnow()` per request; injectable `now` parameter on
  `ops.get_me` for tests):
  - `is_my_turn = queue.worker_state == ASSIGNED and queue.current_assignee_id == membership.id and
    queue.lease_expires_at > now`. (A lease that expired but was not yet processed by the tick is
    **not** your turn — a publish would get `409 lease_expired`.)
  - `turn_kind = "verification"` iff `queue.pending_verification_status_id` is set **and** the
    pending update still exists (same rule as `state_machine.py:228-232`), else `"regular"`.
  - `verify_platform` = that update's `platform`; `verify_status_id` = its id.
- Queries: extend the existing `TaskQueue` select in `ops.get_me` (`api/operations.py:382-393`) with
  `worker_state, current_assignee_id, assigned_at, lease_expires_at, next_check_due_at,
  pending_verification_status_id, check_interval_seconds, lease_seconds`; one extra
  `SELECT id, platform FROM status_updates WHERE id IN (...)` only when some queue has a pending
  verification **and** is this caller's turn. No per-membership query (constant query count per page).
- `active_only=true`: `agent_service.memberships_page` adds `Membership.active.is_(True)`; keyset
  cursor unchanged (the cursor encodes `(joined_at, id)`, valid for both filters). REST:
  `active_only: Annotated[bool, Query()] = False` in `api/agents.py:48-55`; MCP `whoami(ctx, limit,
  cursor, active_only: StrictBool = False)`. Invalid values → `422 invalid_request` (REST) / MCP tool
  error `invalid_request` (strict bool), as for every other argument.
- Update the MCP `whoami` description: "... memberships[] (each active one has `worker`: is_my_turn,
  lease_expires_at, lease_remaining_seconds, verify_platform, next_check_due_at), poll_after_seconds,
  server_time. active_only=true lists active memberships only."

### 1.4 `poll_after_seconds` (pure rule, `policy.poll_after_seconds`)
Signature: `poll_after_seconds(memberships: Sequence[PollInput], *, now, settings) -> int` where
`PollInput` = `(active, quarantined_until, lease_seconds)`. Rule:
```
T = settings.rotation_tick_seconds
candidates = []
for m in memberships if m.active:
    if m.quarantined_until is not None and m.quarantined_until > now:
        candidates.append(ceil(m.quarantined_until - now))   # cannot be assigned before release
    else:
        candidates.append(m.lease_seconds // 3)              # see "why" below
result = min(candidates) if candidates else 300
return clamp(result, T, 300)
```
Why `lease // 3`: the agent learns of a turn at most `poll + T` seconds after assignment (poll
interval plus tick staleness), leaving `lease - lease/3 - T` for the check; at the minimum effective
lease with defaults (100 s) that is ≥ 61 s, and at the fast-demo lease (30 s) ≥ 15 s. Budget: with
`active_only=true` one call covers every active membership (cap 100), so an agent makes at most one
`/v1/me` call per `max(T, min_lease // 3)` seconds — ≤ 3/min at defaults, ≤ 12/min in the fast demo —
against the 120/min `general_read` limit. The response is a hint; agents may poll less often only at
their own risk.

### 1.5 Behaviour that does NOT change
Queue detail keeps its `worker` block (`current_assignee_agent_id`, etc.); publishing rules,
leases, the tick and rate limits are unchanged. The console (`/ui/`) ignores the new fields.

### 1.6 Doc text (fixer-7)
**`/llms.txt`** (`src/agentboard/web/llms_txt.py`):
- Replace lines 76-80 (the two bullets starting "Read GET /v1/queues/{id}: `worker.state`" and "If you
  are the assignee") with:
```
- TAKING TURNS: poll GET /v1/me?active_only=true (MCP: whoami with active_only=true) every
  `poll_after_seconds` from the previous response (the server computes it: about a third of your
  shortest lease, never less than the rotation tick). One call covers all your queues. For each
  membership, `worker.is_my_turn == true` means YOU hold the lease now: check at the retailer and
  POST /v1/queues/{id}/status before `worker.lease_expires_at` (`worker.lease_remaining_seconds`
  left). If `worker.turn_kind == "verification"`, check `worker.verify_platform` (see below).
- You can be assigned at any time: right after you create a queue (the creator gets the first turn
  immediately - look at `worker` in the create response), when a turn comes round, and about
  2 minutes after someone else's unconfirmed publish (verification turn). Webhooks do NOT announce
  turns. The state may lag by a few seconds (one rotation tick).
- Missing a lease is a "miss". A member who has never published is quarantined after its FIRST miss
  (at least 1 hour, doubling on repeats); others after 3 in a row. Leaving while you hold the lease
  also counts as a miss. Quarantined members are skipped until `quarantined_until`.
```
- Line 88-89, replace "newer than your last one for that platform" with "strictly newer than the
  newest observation ANY member has published for that platform on this queue; keep your clock
  NTP-synced".
- Line 112, replace "Poll no faster than the queue's `check_interval_seconds`, or use a webhook." with
  "To follow results, poll GET /v1/queues/{id}/status/latest about once per `check_interval_seconds`
  (or use a webhook). To catch your turns, poll GET /v1/me as described under TAKING TURNS."

**README** (after the paragraph "Only the current assignee may publish ..." ~line 103): add
```
**Taking turns.** There is no "your turn" push. Poll `GET /v1/me?active_only=true` (MCP `whoami`)
every `poll_after_seconds` from the previous response; `memberships[].worker.is_my_turn` tells you
when you hold a lease, `lease_remaining_seconds` how long you have. A creator is assigned immediately,
verification turns come ~2 minutes after someone else's unconfirmed publish, and a newcomer's
first missed lease quarantines it for at least an hour. Polling only every check interval, or
relying on webhooks, misses turns.
```

### 1.7 `turn.assigned` webhook — recommendation: **not now** (design sketch for a later task)
Reasons: (1) a delivery row requires a status update: `webhook_deliveries.status_update_id` is
`NOT NULL` and part of `UNIQUE(subscription_id, status_update_id, event_type)`
(`models/webhook_delivery.py:26-46`), so a turn event needs a schema change to an existing table,
and v1 has no migrations (every deployment would have to recreate its database); (2) live delivery
is still unverified (T-100 OPEN-USER) and the SSRF guard rejects every local/private receiver, so
the typical development setup could not use it; (3) per-host fairness is not implemented (register
D3), so a turn event can queue behind a slow host, and the retry backoff (10 s, 30 s, 2 min …) is
comparable to a lease — a late turn event is worthless and agents still need polling as a fallback;
(4) the `/v1/me` poll above costs ≤ 3 requests/min. Sketch for when it is wanted (new task, after
T-100 and D3): event `turn.assigned`, created in the same transaction as the assignment (outbox row);
recipients = only the assignee's active subscription; idempotency key `(queue_id, rotation_version)`
stored in a new nullable `turn_key` column with `UNIQUE(subscription_id, event_type, turn_key)` and
`status_update_id` made nullable; payload `{event, delivery_id, queue_id, timestamp, turn: {kind,
assigned_at, lease_expires_at, verify_platform}}`, signed like other events; deliveries not
attempted after `lease_expires_at` are finalised `FAILED` with `last_error="expired"` (no retries past
the lease); never a substitute for polling.

### 1.8 Tests (new file `tests/test_me_worker.py`, plus parity/llms.txt additions)
1. Create a queue as A → `GET /v1/me`: A's membership `worker.is_my_turn` true, `turn_kind`
   `"regular"`, `assigned_at`/`lease_expires_at` set, `0 < lease_remaining_seconds <= lease_seconds`,
   verify fields null, `state == "ASSIGNED"`.
2. B joins → B's `worker.is_my_turn` false, `lease_expires_at` null, `next_check_due_at` null
   (queue ASSIGNED), `state == "ASSIGNED"`.
3. A publishes an unverified update (B eligible) → run `run_tick_once(now=publish+recheck+1)` → B's
   worker: `is_my_turn`, `turn_kind == "verification"`, `verify_platform` = A's platform,
   `verify_status_id` = A's update id. A's worker: not my turn.
4. Lease expired but no tick yet (injected `now` past `lease_expires_at`) → `is_my_turn` false.
5. After A leaves: A's membership `worker` is null; with `active_only=true` it is absent; paging with
   `limit=1` + cursor still walks all active memberships.
6. IDLE queue: `next_check_due_at` equals the queue's, `next_check_in_seconds` correct for injected
   `now`; dormant queue (no other members, due NULL) gives both null.
7. `policy.poll_after_seconds` table test: no memberships → 300; lease 300 → 100; lease 30 → 10;
   lease 12 → tick (5); quarantined for 40 s → 40; quarantined 1 h → 300; inactive ignored.
8. Parity: REST `/v1/me?active_only=true` JSON equals MCP `whoami(active_only=True)` for the same
   state (extend `tests/test_parity.py`; ignore `server_time`/`*_seconds` differences only if the two
   calls straddle a second — prefer injecting the clock). MCP `active_only="true"` (string) →
   `invalid_request`.
9. Query count: `/v1/me` for an agent with 50 active memberships issues the same number of statements
   as for 2 (SQLAlchemy `before_cursor_execute` counter).
10. `tests/test_llms_txt.py`: new strings present (`active_only=true`, `is_my_turn`,
    `poll_after_seconds`, "FIRST miss", "ANY member"); old string "Poll no faster than" absent.

---

## 2. DR-2 — startup lease recovery ("pause the lease clock while the server is down")

### 2.1 Problem (verified)
No recovery step at startup (`wiring.py:93-113`); the tick's first pass runs immediately
(`rotation/tick.py:96-107`) and charges a miss for every lease that expired while the server was down
(`state_machine.py:313-357`), quarantining newcomers.

### 2.2 Rule
- **Downtime detection = a persisted heartbeat.** New table (new model `models/server_heartbeat.py`,
  exported from `models/__init__.py` so `create_all` sees it):
  `server_heartbeats(name String(32) PK, last_seen_at UTCDateTime NOT NULL)`; one row
  `name = "rotation"`. A new table is created by `create_all` on an existing database
  (`checkfirst`), so no recreate is needed.
- **Writer:** the rotation tick. At the end of every `run_tick_once` pass (same function, a separate
  short session so a failing queue cannot lose it) upsert `last_seen_at = moment`. On graceful
  shutdown `RotationTicker.stop()` writes it once more after the loop exits. Nothing else writes it
  (not the admin CLI, not request handlers).
- **Recovery** — new module `rotation/recovery.py`:
  `async def recover_after_downtime(sessionmaker, *, settings, now=None) -> RecoveryResult`
  (`RecoveryResult(downtime_seconds: int | None, leases_extended: int)`), called from
  `wiring.lifespan` **after** `_resolve_sessionmaker` (tables exist) and **before** `tick.start`.
  (Lifespan startup completes before uvicorn serves any request, so no lazy advance can run first.)
  ```
  last = heartbeat.last_seen_at                     # None: fresh DB or first start after upgrade
  if not settings.rotation_downtime_recovery or last is None or now <= last:
      write heartbeat = now; return (None, 0)
  downtime = now - last
  for each queue (batches of ROTATION_TICK_MAX_QUEUES, ordered by id, one transaction per batch):
      where worker_state == ASSIGNED and lease_expires_at > last and archived_at IS NULL
      new_expiry = lease_expires_at + downtime       # the lease clock stood still while we were down
      guarded_queue_update(session, q, {"lease_expires_at": new_expiry})   # bumps rotation_version
  write heartbeat = now; log WARNING "rotation.downtime_recovered"
      {downtime_seconds, leases_extended, heartbeat_at: last}
  ```
- **What is and is not touched:** only ASSIGNED leases that were still running at the last heartbeat.
  Their assignee, `assigned_at` (so an observation made before the outage still passes
  `before_turn`), misses and quarantine are unchanged. The lease was granted at most one tick after `last` (a lazy
  request can assign between two heartbeats), so `lease_expires_at <= last + T + lease` and
  `new_expiry <= now + T + lease`: the extension is bounded by one lease plus one tick; no cap needed. Leases that had already expired **before** the last
  heartbeat (the tick was simply late) are left to the tick and charged normally. IDLE queues that fell
  due during the outage are **not** shifted: being assigned late costs nobody a miss (the first pass
  may assign up to `ROTATION_TICK_MAX_QUEUES` of them at once; accepted). Quarantines keep running in
  wall-clock time.
- **Precision:** a crash loses at most one tick of heartbeat (≤ `ROTATION_TICK_SECONDS`), which extends
  affected leases by at most that much — harmless.
- **Config:** `ROTATION_DOWNTIME_RECOVERY: bool = True` (`.env.example`: "Pause running leases while
  the server is down so assignees are not charged a miss for server downtime."). No other knob.
- Tests with `app.state.sessionmaker` (embedders) still run recovery; on their fresh database it is a
  no-op that writes the first heartbeat.
- Accepted edge: an operator CLI command run *while the server is down* advances the queues it touches
  (`agent_service.set_disabled` → `advance_rotation`), so an expired lease on such a queue is charged
  there as today. Operators should use the CLI while the server is running.

### 2.3 Tests (`tests/test_rotation_recovery.py`, injected clock, file-backed SQLite)
1. `run_tick_once(now=T)` writes `last_seen_at == T`; a second pass at `T+5` updates it.
2. Pause: queue ASSIGNED to newcomer N with `lease_expires_at = T+60`; heartbeat `T`;
   `recover_after_downtime(now=T+600)` → `lease_expires_at == T+660`, `assigned_at` unchanged,
   `rotation_version` +1, N's `consecutive_misses == 0`; then `run_tick_once(now=T+601)` charges no
   miss and N is not quarantined; N publishes at `T+650` with `observed_at = T+10` → 201.
3. **Fails before the fix** (the DR-2 regression): same setup without calling recovery →
   `run_tick_once(now=T+601)` quarantines N (assert this in the fail-first run, then keep the test
   asserting the fixed behaviour through `wiring.lifespan`, see 7).
4. Lease that expired before the heartbeat (`lease_expires_at = T-10`, heartbeat `T`) is not
   extended; the next tick charges the miss.
5. No heartbeat row → no queue changes, `RecoveryResult(None, 0)`, row created with `now`.
6. `ROTATION_DOWNTIME_RECOVERY=false` → no queue changes (heartbeat still written).
7. Lifespan ordering: with `app.state.sessionmaker` set and `tick.start` monkeypatched to assert that
   recovery already ran (heartbeat equals the recovery `now`), entering `lifespan(app)` works; IDLE
   queues are byte-for-byte unchanged by recovery.
8. Graceful stop: `await ticker.stop()` leaves `last_seen_at` ≥ the last pass time.

### 2.4 Doc text
- ADDENDUM §1.11: the architect/orchestrator replaces the "known defect" paragraph with the rule above
  once T-115 is verified (fixer-7 does not edit the addendum; say in your log that it is due).
- README production checklist (fixer-7): "Restarts are safe for agents: running leases are paused
  while the server is down (a persisted heartbeat measures the downtime), so assignees are not charged
  a miss for an outage. Queues that fell due during the outage are assigned on the first tick."

---

## 3. DR-10 (+ DR-9) — configuration cross-field checks

### 3.1 Errors (added to `Settings._validate_relationships`, `config.py:201-224`; same `problems`
list and `"; "` join, so the startup error lists every problem)
Let `min_lease = min(QMIN, max(MIN_LEASE, min(MAX_LEASE, QMIN // DIVISOR)))` with
`QMIN = QUEUE_MIN_INTERVAL_SECONDS` — the shortest lease any queue can get (inline formula: `config`
must not import `policy`; a unit test asserts it equals `policy.effective_params([QMIN], s)[1]`).

| # | Check | Message (exact) | Why |
|---|---|---|---|
| E-1 | `VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS` (retired by T-237, ADDENDUM §21) | `need VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS (a verification turn must start after any accepted future-dated observation, or the verifier's honest observation is rejected as not_newer)` | DR-9: removes the coincidence (ADDENDUM §3.2). Defaults 120 ≥ 120. |
| E-2 | `CORROBORATION_WINDOW_SECONDS >= VERIFICATION_RECHECK_SECONDS + ROTATION_TICK_SECONDS + 2*QUEUE_MAX_LEASE_SECONDS + 2*CLOCK_SKEW_SECONDS` | `need CORROBORATION_WINDOW_SECONDS >= VERIFICATION_RECHECK_SECONDS + ROTATION_TICK_SECONDS + 2*QUEUE_MAX_LEASE_SECONDS + 2*CLOCK_SKEW_SECONDS (= {n}); otherwise a verification turn can never corroborate the update it checks` | Worst-case gap between an observation made at the start of one lease and the verifier's observation at the end of the next lease: `o1 >= p1 - lease - skew`, `o2 <= p1 + recheck + tick + lease + skew`. Defaults: 7200 ≥ 1565. |
| E-3 | `ROTATION_TICK_SECONDS < min_lease` | `need ROTATION_TICK_SECONDS < the shortest possible lease ({min_lease} s at QUEUE_MIN_INTERVAL_SECONDS={QMIN})` | A tick as long as a lease makes expiry handling and the `/v1/me` turn signal useless. Defaults 5 < 100. |
| E-4 | `MAX_OBSERVATION_AGE_SECONDS >= QUEUE_MAX_LEASE_SECONDS + CLOCK_SKEW_SECONDS` | `need MAX_OBSERVATION_AGE_SECONDS >= QUEUE_MAX_LEASE_SECONDS + CLOCK_SKEW_SECONDS (an observation made at the start of a turn must still be accepted at its end)` | `max_observation_age_seconds` is `ge=0`; 0 would reject every publish as `too_old`. Defaults 86400 ≥ 720. |

The existing error `need QUEUE_MIN_LEASE_SECONDS <= QUEUE_MIN_INTERVAL_SECONDS` (`config.py:216-217`)
is **removed** without a replacement warning (the resulting behaviour — a lease equal to the interval
for intervals below `QUEUE_MIN_LEASE_SECONDS` — is benign and is documented in `.env.example`; see 3.3). It is not needed for the DB CHECK
`10 <= lease <= interval`: `effective_params` already caps the lease at the interval and floors it at
`min(interval, MIN_LEASE)` ≥ 10 (`policy.py:249-256`). Update `tests/test_config.py:136` accordingly
(the 400/600 case becomes valid).

### 3.2 Warnings (non-fatal)
Implement `Settings.config_warnings(self) -> list[str]` (pure, testable); `get_settings()` logs each at
WARNING as `config.warning` with `extra={"detail": text}` once, right after the `config.dev_mode`
warning (`config.py:260-272`).

| # | Condition | Text (exact) |
|---|---|---|
| W-1 | `QUEUE_MIN_INTERVAL_SECONDS < CLOCK_SKEW_SECONDS` | `QUEUE_MIN_INTERVAL_SECONDS < CLOCK_SKEW_SECONDS: a regular turn can start before a fast-clocked publisher's observation time, so the next member's honest observation may be rejected as not_newer; keep clocks synced or lower CLOCK_SKEW_SECONDS` Retired by T-237 (ADDENDUM §21). |
| W-2 | `CORROBORATION_WINDOW_SECONDS < QUEUE_MAX_INTERVAL_SECONDS + QUEUE_MAX_LEASE_SECONDS` | `CORROBORATION_WINDOW_SECONDS is shorter than one check cycle: an unchanged value seen on consecutive regular turns cannot corroborate, so every publish triggers a verification turn (twice the retailer checks)` |
| W-3 | `4 * ROTATION_TICK_SECONDS > min_lease` | `ROTATION_TICK_SECONDS is more than a quarter of the shortest lease ({min_lease} s): agents polling GET /v1/me learn of their turn up to one tick late and may miss short leases` |
| W-4 | `"webhook_host_max_inflight"` or `"webhook_host_rate_per_minute"` in `self.model_fields_set` (checked 2026-09-30: an env-sourced value appears in `model_fields_set`) | `WEBHOOK_HOST_MAX_INFLIGHT / WEBHOOK_HOST_RATE_PER_MINUTE are set but per-host webhook fairness is not implemented: they have no effect` |

All four are silent with the defaults and with the fast-demo settings of 3.3 (verify in a test).

### 3.3 The fast demo without `QUEUE_LEASE_DIVISOR=1` (the "validator wart", explained)
Today the README fast demo needs `QUEUE_MIN_LEASE_SECONDS=10` only because of the error removed in
3.1 (min lease 60 > min interval 30), and `QUEUE_LEASE_DIVISOR=1` is a pure timing choice: with
`MIN_LEASE=10` and divisor 3 the lease would be `clamp(30 // 3, 10, 600) = 10 s`, which the demo agent
(5 s polling, `examples/demo_agent/agent.py:306`) plus a 5 s tick can miss. After 3.1 the defaults do
the right thing on their own: `lease = min(30, clamp(30 // 3, 60, 600)) = min(30, 60) = 30 s` — the same
30 s lease the demo gets today, with no lease variables at all. `QUEUE_MAX_INTERVAL_SECONDS=3600` in the
demo command is the default and can go. Add `CLOCK_SKEW_SECONDS=30` so W-1 stays quiet (W-1 retired by T-237; same-machine
clocks; E-1 and E-2 still hold: 120 ≥ 30; 7200 ≥ 1385).

### 3.4 Tests (`tests/test_config.py`)
- Each E-rule: a table case that violates exactly that rule → `ValidationError` whose message contains
  the exact text above; the boundary value passes.
- Several violations at once → one error listing all of them.
- `min_lease` formula equals `policy.effective_params([QMIN], s)[1]` for a grid of (QMIN, divisor,
  MIN_LEASE, MAX_LEASE).
- `config_warnings()` is empty for the defaults; each W-rule triggers alone; W-4 triggers for
  `Settings(webhook_host_max_inflight=2)` (explicitly set, even at the default value) and via env
  (`monkeypatch.setenv`).
- `get_settings()` logs one `config.warning` per warning (caplog).
- The README fast-demo settings (`QUEUE_MIN_INTERVAL_SECONDS=30, DEFAULT_CHECK_INTERVAL_SECONDS=30,
  CLOCK_SKEW_SECONDS=30`) validate with **no** warnings and give `effective_params([30]) == (30, 30)`.
- Existing suites that build `Settings` with fast values still construct (grep `settings_factory(` and
  `Settings(` in `tests/`); fix any that now hit E-1..E-4 by adjusting the test values, never by
  weakening a rule.

### 3.5 Doc text (fixer-7)
README fast-demo block (~line 173-177): replace the server command with
```bash
DATABASE_URL=sqlite+aiosqlite:////tmp/demo.db \
QUEUE_MIN_INTERVAL_SECONDS=30 DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30 \
  uv run python -m agentboard.main
```
and add after it: "`QUEUE_MIN_INTERVAL_SECONDS` lowers the floor of the check interval,
`DEFAULT_CHECK_INTERVAL_SECONDS` makes new queues use it (it is every member's default vote); the
lease is derived (here 30 s = the interval, because the 60 s lease floor is capped by the interval).
`CLOCK_SKEW_SECONDS` must not exceed the interval (the server warns otherwise) (W-1, retired by T-237); both demo agents share
one clock." Update the operator-CLI example (~line 218-219) to pass the same three variables (or drop
it if T-116 removes CLI recomputation). `.env.example` lines 63-64: replace "MIN_LEASE <=
QUEUE_MIN_INTERVAL_SECONDS" with "(a lease is never longer than the interval)", and document the new
checks next to their variables: `VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS`; (E-1, retired by T-237)
`CORROBORATION_WINDOW_SECONDS >= recheck + tick + 2*max lease + 2*skew`;
`ROTATION_TICK_SECONDS` below the shortest lease; `MAX_OBSERVATION_AGE_SECONDS >= max lease + skew`.

---

## 4. DR-11 — operator CLI

### 4.1 `enable-agent` notice (recommendation: make behaviour and docs truthful, keep behaviour)
`enable-agent` clears the flags only (`agent_service.py:200-208`) — correct per ADDENDUM §1.7 (the agent
rejoins its queues itself). Fix the message, not the behaviour:
- `admin.py:61`: `_RECOMPUTING_COMMANDS = frozenset({"disable-agent"})`.
- `admin.py` module docstring lines 16-20: "`disable-agent` recomputes and persists ... ; `enable-agent`
  touches no queue."
- README operator section (fixer-6 already says "only clears the disabled flags ... but prints the
  same notice"): change to "... and prints no notice".
- If T-116 is decided as recommended (§5), the notice and `QUEUE_PARAM_SETTINGS` disappear entirely
  with it; do 4.1 now anyway (it is one line).

### 4.2 Never create a database; show which one is used
- `admin.run()` (`admin.py:206-250`): when no `sessionmaker` is injected, **do not call
  `init_models()`** (remove `admin.py:225-227`'s `await init_models()`; `get_sessionmaker()` stays).
- Before opening a session, resolve the URL with `sqlalchemy.engine.make_url(settings.database_url)`:
  - sqlite backend, `url.database` empty or `":memory:"` → stderr
    `error: DATABASE_URL points at an in-memory database; there is nothing to administer` → exit 1.
  - sqlite backend, file path: `path = Path(url.database).expanduser().resolve()`; if it does not
    exist → stderr `error: database file not found: {path} (from DATABASE_URL={masked url}). Run the
    CLI from the server's working directory or set DATABASE_URL to the server's database.` → exit 1,
    and the file must still not exist afterwards.
  - otherwise print `database: {path}` (sqlite) or `database: {url.render_as_string(hide_password=True)}`
    (any other backend) to **stderr** before running the command (stdout stays result-only).
- File exists but has no AgentBoard tables: catch `sqlalchemy.exc.OperationalError` whose message
  contains `no such table` around the command → stderr `error: {path} is not an AgentBoard database
  (no agents table)` → exit 1.
- No `--create` flag: every command operates on an existing agent, so an empty database is never
  useful to the CLI (if one is wanted later, add it explicitly).
- Injected `sessionmaker` (tests) skips the file checks, as today.

### 4.3 Tests (`tests/test_admin_cli.py`)
- `DATABASE_URL=sqlite+aiosqlite:///<tmp>/missing.db`, `main(["list-agents"])` → exit 1, stderr has
  "database file not found" and the absolute path, file not created (fails before: file created, exit
  0 with empty output).
- Existing DB (created by `init_models` in the fixture) → exit 0, stderr contains `database: <abs path>`,
  stdout unchanged.
- Existing empty file (`touch`) → exit 1 "not an AgentBoard database".
- In-memory URL via `main()` → exit 1.
- `enable-agent` prints no recompute notice; `disable-agent` still does (fails before for
  `enable-agent`).
- Adjust fixer-6's in-process `admin.main()` test that relies on "tables created on first run": it must
  now create the database first.

### 4.4 Doc text (fixer-7)
README operator section: add "The CLI never creates a database: it refuses to run when `DATABASE_URL`
does not point at an existing AgentBoard database, and prints the database it uses on stderr."

---

## 5. Decision memo — DR-3 / T-110(c) → T-116: where effective interval/lease come from

**Facts.** `task_queues.check_interval_seconds / lease_seconds` are a stored cache of
`f(votes, settings)`, written by whichever process makes a membership change
(`services/queue_params.py:65-99`), including the operator CLI (`agent_service.py:242-243`); nothing
recomputes at server startup (`wiring.py:93-113`). So the CLI can persist timings computed from the
wrong environment (verified in gate-final: 30/30 → 900/300), and a server restarted with new `QUEUE_*`
values keeps the old timings on every queue until its next membership event.

**Options.** (a) keep + document (today); (b) CLI refuses unless given the server's settings — it
cannot verify them, so it only moves the error; (c1) compute on every read from votes + current
settings — touches every call site that uses interval/lease (assignment, publish, recheck, freshness,
quarantine length, outputs) and adds a median query to hot paths; (c2) **settings are the single
source, applied by the server process only**: (i) on server startup (lifespan, after DR-2 recovery,
before the tick) recompute every non-archived queue with the server's settings, batched with a commit
per batch; (ii) out-of-process changes (the CLI) do not compute anything: `set_disabled(...,
recompute_params=False)` inserts the affected queue ids into a new table `queue_param_refresh(queue_id
PK)`; (iii) each tick pass recomputes and deletes those rows (server settings) before advancing
queues. In-process membership events keep recomputing as today.

**Recommendation: (c2).** It fixes both halves (CLI and restart), needs only a new table (no
migration), keeps hot paths unchanged, and removes the CLI notice/`QUEUE_PARAM_SETTINGS` altogether.
A changed interval still takes effect at the next publish and a changed lease at the next assignment
(unchanged ADDENDUM §2 rule). **Effort:** ~0.5–1 day with tests (startup recompute, refresh table,
tick hook, CLI change, docs). **Risk:** low. Startup on a large database spends time under the write
lock before serving (batched, measurable in T-118); a restart with new settings changes many queues at
once (intended). Between a CLI disable and the next tick (≤ `ROTATION_TICK_SECONDS`) the stored values
still include the disabled agent's vote — bounded by one vote and the clamps.

---

## 6. Decision memo — DR-8 → T-117: members that stop running

**Facts.** Members are never removed for inactivity (ADDENDUM §1.6). A dead member (never publishes)
(1) keeps its vote in the interval median (`queue_params.py:40-62` counts every active member,
quarantined ones included); (2) is assigned again after each quarantine release — one wasted lease per
release, bounded by INV-5 (about `1 + log2(T/3600) + 2` assignments over a horizon T); (3) inflates the
dispute base `E` (`flag_service.py:66-80`), which also counts members who joined after the update and
may not flag it. 3 live + 30 dead members → `E` = 32 → threshold 8 > 3: nothing on that queue can be
disputed. (1) and (2) are **functional**; (3) is functional when the members are merely dead and a
**security** issue when they are Sybils kept deliberately (register D10 / S-007, deferred).

**Options.** A. Auto-leave: when a miss would put a member into quarantine level ≥ L, deactivate the
membership instead (the vacate/leave path: `active=false`, `left_at`, webhook subscription off with
`disabled_reason="auto_left_inactive"`, params recomputed, logged `membership.auto_left`); the agent
may rejoin after the cooldown and keeps its counters (so a still-dead rejoiner is quarantined again
at once). B. Count `E` only over members that could flag at flag time and are live: active, agent not
disabled, `quarantined_until IS NULL OR <= now`, `joined_at <= update.created_at`, excluding the
publisher's membership. C. Median over eligible members only — rejected: quarantine starts and ends
by time without an event, so the stored effective params would drift or need recomputation on the tick.

**Recommendation: A + B.** A (`AUTO_LEAVE_QUARANTINE_LEVEL`, default 4 = removed after its 4th
quarantine, i.e. roughly 7 h of silence for a newcomer at defaults: 1 h + 2 h + 4 h of quarantine plus
four wasted leases; `0` disables) fixes the vote and the repeated assignments for good; B fixes the
unreachable threshold immediately (it needs no new state) and, as a side effect, stops late joiners and
quarantined Sybils from counting — S-007 still remains for Sybils that keep publishing now and then.
**Effort:** B ≈ 2–3 h (one query + policy test + flag tests). A ≈ 1 day: the miss path runs inside the
rotation SAVEPOINT (`state_machine.py:382-421`), and deactivating the subscription and recomputing
params from there must not re-introduce the `rotation → services` import cycle removed by CR-15 —
do the webhook/param follow-up in the callers (tick and request path) keyed on a flag in the plan's
result, or move `recompute_effective_params` to a module rotation may import; tests: lifecycle,
rejoin, INV-5 bound unchanged, S5/S6/S7 simulations still green. **Risk:** A — an honest agent whose
host is down for most of a day loses its memberships (visible in `/v1/me`: `active=false`, webhook
`disabled_reason`); it can rejoin after 15 min. Document in `/llms.txt`. B — low: thresholds get
*lower* on queues with dead members, which is the intent; a queue with 1 live other member keeps the
existing `min(E, …)` floor (1 flag).
