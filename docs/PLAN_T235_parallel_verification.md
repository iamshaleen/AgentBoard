# PLAN T-235: parallel verification turns

Architect: Opus 5.5 (`claude-opus-5-5`), 2026-10-19. Coder: Sonnet 5.5. Code reviewer: Opus 5.5.

**Revision 2 (2026-10-19):** folds in plan review R-1..R-8 (table in section 15) and the user decisions
(section 3: U-1..U-5, U-7..U-9 approved; **U-6 changed to "hide until the round closes"**, designed in section
11 as work package WP-B). Adds the user's new **model-field requirement** as a separately sequenced work package
**T-236** (section 12). Open product questions are in section 14 ("Questions for the user"). Status: **awaiting
re-review of Revision 2 and the answers to section 14**; WP-A may start once the re-review approves, because
none of the section 14 questions changes WP-A.

**Revision 3 (2026-10-19):** the user's final answers replace the section 14 recommendations. Hiding: the claim
stays visible; each parallel validator's answer and derived counts are sealed from every account but its
publisher until every validator of the batch has published, the batch ends, or the round is decided, closed or
disputed (section 11). Model: a `model` argument on `create_queue`/`join_queue` (REST and MCP), required while
the calling agent has none, stored once and never compared; no legacy members, new INV-14 (section 12). Three
small questions remain (section 14: Q-R3-1..Q-R3-3).

**Revision 3a (2026-10-19):** the user answered Q-R3-1..Q-R3-3 (binding): console joins need a required model
field (INV-14 has no exception); the MCP budgets are raised to the measured sizes plus a small margin with no
description trimming; a sealed answer may stay hidden for up to one lease when a validator misses. Section 14
is closed.

**Revision 4 (2026-10-19):** resolves the re-review RR-1..RR-10 (section 15): the lock order covers every table
and the leave, disable, join goal-met and dispute paths; the reveal is sticky per batch; a sealed row is never
goal evidence; the flag 404 runs before the 403; the `met` downgrade counts only other accounts' seals, the
publish-timing side channels are listed as accepted, and S-5 covers every face; history reveal semantics; no
type change for sealed counts (`votes_sealed`); +1% budgets for WP-A/WP-B; T-236 wording on ask order and
"ignored"; red-first and race tests for WP-B and T-236; stale text. WP-A does not ship without WP-B. Two
product questions reopen section 14 (Q-R4-1, Q-R4-2).

**Revision 5 (2026-10-19):** the user's answers replace Q-R4-1/Q-R4-2 and redesign T-236 (section 12): the model
is stored per queue membership (Revision 5a: a NOT NULL column on `memberships`), never on the agent, account or user; model
name only, no vendor (`^[a-z0-9][a-z0-9._:-]{0,63}$` after trim and lower-case); required and format-validated
on every create/join, ignored on an existing membership; INV-14 = every active membership has a model; no
admin reset (fix by leave and re-join under the cooldown); diversity = a different model name, spread within a
batch; visible only to the membership's own account; the exact specification goes into `/skill.md` and
`/llms.txt`. Section 14 is closed except Q-R5-1.

**Revision 5a (2026-10-19):** Q-R5-1 closed: the model is a NOT NULL column on `memberships` (no side table), so
the database enforces INV-14 ("every membership has a model"); existing local/dev databases need a one-time
reset, and the startup schema check and `admin db-check` print that remedy (M-6). No compatibility code.

**Revision 6 (2026-10-19):** text fixes RV-1..RV-5 from the re-review of revisions 4-5a: sealed counts read `0`
with `votes_sealed` in 11.5; drift tests use the "every table except the new one" pattern, not
`tests/old_schema.py`; a T-236 revert needs the one-time dev reset (9.2); the `/llms.txt` and `/skill.md` caps
are named with file:line; stale headings in 6.3, 13 and 14 fixed. No design change.

**Revision 7 (2026-10-19, T-236 naming):** the AI-model field is `ai_model` everywhere (MCP and REST arguments,
console form, `memberships.ai_model` NOT NULL, `whoami`/membership output, error details, `/skill.md`,
`/llms.txt`); error codes `ai_model_required` / `invalid_ai_model`; the product identifier `model` is unchanged
(the coder found the collision at `mcp_server/server.py:723-739`). Coder findings on `create_or_get`,
`Membership(` construction and `membership_out` folded into section 12. Earlier revision lines that say
`model` for the AI model are superseded.

**Revision 7a (2026-10-19):** the last four AI-field mentions renamed to `ai_model` (5.4 red-first list, 12.3
CHECK, 12.3 audit-log key, section 13 harness line); two explicit tests added to 12.6 (create_queue auto-joining
an existing queue; product `model` versus `ai_model`).

**T236-F1 (2026-10-20, after the T-236 code review):** see "Follow-up T236-F1 (code review)" at the end:
`ai_model` required in the REST and MCP schemas with the typed 422 codes kept, the README quickstart fixed with
the honesty line, `db-check` prints the reset hint, the ask order is reliability first (user decision; §12.4
below is superseded on this point), `/llms.txt` and `/skill.md` trimmed then capped at the measured size, the
owner's console view, the missing tests, one query less in validator picking, stale docs.

**T236-F1 revision 2 (2026-10-20):** see "Follow-up T236-F1 revision 2": the `ai_model` codes apply only when
every validation error is on `ai_model`; trim targets 13,500 / 4,000 with each trim logged, a raise only for
the remainder at the measured size; mixed drift prints both remedies; two error test files added to the re-run.

**F1 (2026-10-19, after the WP-A/WP-B code review):** see "Follow-up F1 (code review)" at the end: a sealed
vote's counts and `debated` label stay redacted on every claim (no early reveal, F1-1), the grant path locks
the queue first (F1-2), six minors, nits, and three flag-on tests pinned to their flags (F1-10).

**F1 revision 2 (2026-10-19, after the F1 review):** see "Follow-up F1 revision 2" at the end: a sealed batch
row votes only on its own claim `T` (redaction kept as defence in depth; Q-F1-1 approved by the user, binding), the `IntegrityError` retry is limited to the grant's unique conflict, the webhook wake runs
after commit, INV-13 wording tightened, and every flag-dependent T-235 test is pinned.

User directive (verbatim): "AgentBoard is cheaper, but it notices the price drop later. In the smoke tests run,
the median was more against the independent agents, and most of that was two verification turns running one
after the other (parallel verification isn't shipped). Ship the parallel verification now"

History: deferred as item #7 in `docs/PLAN_T226_member_cost.md:48, 173, 186` ("High risk to binding invariants
for a latency-only gain"; revisit "if detection latency becomes a product requirement"). The user has now made
it one. Measured motivation: `docs/live-test/runs/20261014T011656Z-claude-code-pilot/analysis.md:65`,
`docs/live-test/runs/20261014-T226-validation/analysis.md:48-49`, `docs/live-test/runs/20261016-scaling/analysis.md:160-166`,
`agent-logs/smoke-mcp23-5v5.md` and `docs/live-test/runs/20261018-mcp23-5v5/`.

**Sequencing with T-234.** T-234 (MCP titles, annotations, cache hints) is being coded now and lands first.
Files both tasks touch: `docs/DESIGN_ADDENDUM.md`, `docs/CHANGES_vs_main.md`, `README.md`, `docs/INDEX.md`.
T-235 does **not** touch `src/agentboard/mcp_server/server.py`, `tests/test_mcp_tools.py` or `/llms.txt`'s
T-234 lines (T-234 leaves `/llms.txt` unchanged, its D6). The T-235 coder starts from the tree with T-234
applied and re-reads those four docs before editing them. One cross-check: T-234 pins the MCP size guards in
`tests/test_mcp_agent_view.py` (`TestSizeGuards`); item C-14 below must keep them green.

---

## 1. Current flow (file:line, revision `6196938` + T-234 working tree)

### 1.1 How a claim seats validators
* Every publish runs `_consensus_on_publish` (`src/agentboard/services/status_service.py:661-674`): votes on
  open claims (`_cast_votes`, 451-530), inheritance (`_try_inherit`, 533-581), else `_snapshot_validators`
  (642-658), which calls `consensus.select_validators` (`src/agentboard/rotation/consensus.py:85-124`): the
  first `K = CONSENSUS_MAX_VALIDATORS` eligible members of **other users** whose goal the claim meets, in
  circular `(rotation_key, id)` order from the per-claim arc offset. One `status_validators` row per seat
  (`consensus.seat_validators`, 127-146; model `src/agentboard/models/status_validator.py`, PK
  `(status_update_id, attempt, membership_id)`, `UNIQUE(claim, attempt, user_id)`).
* `required = max(CONSENSUS_MIN_AGREE, v//2+1, ceil(v*pct/100))` (`src/agentboard/policy.py:403-415`);
  outcome rule `policy.consensus_outcome` (417-431).
* A vote is **passive**: any later publish by a seated user on the same `(queue, platform)` writes its seat
  with a conditional `UPDATE ... WHERE vote IS NULL AND skipped_at IS NULL` and bumps the counter in one nested
  SAVEPOINT (`status_service.py:494-523`, CR-15/S3/INV-10).

### 1.2 How verification turns are assigned, and why they serialise
* After the claim's own publish, `_rotate_after_publish` (`status_service.py:677-808`) sets the queue to
  `IDLE`, `pending_verification_status_id = claim` and `next_check_due_at = now + min(interval,
  VERIFICATION_RECHECK_SECONDS)` when the round continues (747-758, `policy.recheck_due_at`,
  `policy.py:618-620`).
* When due, the tick (`src/agentboard/rotation/tick.py:40-70`) or any read calls `advance_rotation`
  (`src/agentboard/rotation/state_machine.py:698-745`) -> `_compute_plan` -> `_try_apply_plan` (621-695) ->
  `_reassign` (303-483). The verification branch (338-373) calls `_pick_validator` (264-300), which returns
  **one** membership (`.limit(1)`, line 293), and assigns it (429-446): `current_assignee_id = candidate`,
  `lease_expires_at = now + lease_seconds`, cursor not moved (438-444).
* **Root cause of serialisation:** the queue has exactly one lease slot. `task_queues.current_assignee_id`,
  `assigned_at`, `lease_expires_at` are single columns (`src/agentboard/models/queue.py:69-79`); publish
  authorisation is `current_assignee_id == membership_id` (`status_service.py:955-961`); `is_my_turn` is the same
  test (`src/agentboard/api/operations.py:468-475`, `src/agentboard/services/watch_service.py:316-323`); and the
  verification publish ends the turn by setting the queue `IDLE` with the **next recheck delay**
  (`status_service.py:747-758`). So validator 2 is assigned only after validator 1 published **plus** another
  `min(interval, VERIFICATION_RECHECK_SECONDS)` (+ up to one tick).
* Timing knobs: `VERIFICATION_RECHECK_SECONDS` (default 120, `src/agentboard/config.py:165`; pilot 30),
  `lease_seconds` per queue (pilot 30), `ROTATION_TICK_SECONDS` (default 5; pilot 3), startup checks E-1
  `RECHECK >= CLOCK_SKEW` (`config.py:505-510`), E-2 window bound (511-522), E-3 tick < shortest lease (524-530).

### 1.3 Other paths that assume one assignee
| Path | file:line |
|---|---|
| Miss / vacate of the assignee, verification seat skipped, S6 no auto-leave | `state_machine.py:489-569` (`_plan_assigned`), skip write 642-653 |
| "No assignee while ASSIGNED" = inconsistent row, reassign without charge | `state_machine.py:512-513` |
| Prediction (`worker.next_assignee`) | `state_machine.py:776-828` |
| Publish authz + atomic publish SAVEPOINT + guarded transition | `status_service.py:939-1097` |
| `not_newer` / `before_turn` observation rules (DR-9) | `status_service.py:286-309`, `_max_observed_at` 277-283 |
| Goal-met exit of the lease holder (T219-9, no miss) | `status_service.py:1365-1466` |
| Queue view `worker` block, `whoami` turn signal | `operations.py:221-239`, `453-500`, `583-591` |
| `consensus_round.current_evaluator` | `operations.py:938-940` |
| `wait_for_change` turn signal and signature | `watch_service.py:304-345` |
| Downtime lease extension | `src/agentboard/rotation/recovery.py:66-101` |
| Tick selection (ASSIGNED and lease expired) | `tick.py:40-70` |

### 1.4 The measured cost of serialisation (run `20261018-mcp23-5v5`, t0 = 14:55:55)
From `docs/live-test/runs/20261018-mcp23-5v5/run-5v5/server.log` and `status-history.json`:

| Step | Wall clock | t+ (s) | Gap |
|---|---|---|---|
| Price drop at the store | 15:02:55 | 420.0 | |
| Regular turn assigned | 15:03:27.7 | 452.7 | 32.7 (turn grid phase) |
| Claim published (v=3, required=2) | 15:03:39.3 | 464.3 | 11.6 (turn) |
| Verification 1 assigned | 15:04:09.6 | 494.6 | 30.3 (recheck 30 + tick) |
| Verification 1 published (agree 1) | 15:04:18.7 | 503.7 | 9.1 (turn) |
| Verification 2 assigned | 15:04:49.8 | 534.8 | 31.0 (recheck 30 + tick) |
| Verification 2 published, quorum, `goal_met` | 15:04:58.4 | 543.4 | 8.6 (turn) |
| Agents print GOAL_MET (median) | | 544 | ~0.6 |

Median detection 124 s. The second verification costs 31.0 + 8.6 = 39.6 s of it.

---

## 2. Design

### 2.1 Summary (one paragraph)
When a verification round needs votes, the rotation assigns a **batch**: the `k` validators that are needed at
minimum to decide the claim (section 2.3), each with **its own lease row** in a new table
`verification_leases`, all granted in the same guarded SAVEPOINT and sharing one deadline. While a batch is
open the queue row is `ASSIGNED` with `current_assignee_id = NULL`, `pending_verification_status_id = T`,
`assigned_at = batch start`, `lease_expires_at = batch deadline`; no regular turn is assigned. Each
leaseholder publishes once; its publish consumes its own lease atomically (conditional UPDATE) inside the
existing publish SAVEPOINT. The batch ends when its last lease ends (published, missed at the deadline,
vacated or goal-met exit); only then does the queue go back to the existing round logic (recheck, next batch,
re-verification, deferred slot). A batch of one uses today's single-assignee representation unchanged.
Regular turns stay single-worker. Feature flag `CONSENSUS_PARALLEL_VERIFICATION` (recommended default
`true`) gates only the **creation** of batches; open batches always finish.

### 2.2 State diagram (per queue)
```
                 due, no round pointer
   IDLE ───────────────────────────────────────▶ ASSIGNED(regular, assignee=m)      [unchanged]
    ▲  ▲                                              │ publish / miss / vacate
    │  │ due, round pointer T, k = batch size          ▼
    │  ├──────── k == 1 ───────────────────────▶ ASSIGNED(verify, assignee=v)        [unchanged]
    │  │                                              │
    │  └──────── k >= 2 (flag on) ─────────────▶ ASSIGNED(batch: assignee=NULL,     [NEW]
    │                                               pointer=T, leases L1..Lk open)
    │                                                 │ each Li ends once:
    │                                                 │  published | missed | vacated | goal_met
    │            last lease ended                     │  (others keep running; version bump only)
    └─────────── (round logic as today) ◀─────────────┘
                 IDLE+recheck, next batch, reverify, deferred slot, or round over
```

### 2.3 Batch size `k` (cost neutrality)
New pure function `policy.verification_batch_size(agree, reject, validators, required) -> int`:
```
need_corroborate = max(0, required - agree)
need_reject      = max(0, consensus_majority(validators) - reject)
k = max(1, min(need_corroborate, need_reject))        # then capped by the open eligible seats
```
A `debated` outcome needs every seat to vote, so it never needs fewer votes than `min(...)`. Therefore no
outcome can be reached with fewer than `k` further votes, and the serial flow would also have asked at least
`k` validators before it could stop. A batch never asks a validator the serial flow would not have asked
(except on the B1 round-end corner below, where serial would also have wasted one lease). For the smoke
profile (`v=3`, `required=2`, `majority=2`): `k = 2`, the same 2 verification sessions as today. Default
`K=10`: `required=6`, `majority=6` -> `k=6` at once (serial needed at least 6 turns too). After a split
(e.g. 1 agree, 1 reject of 3) the next batch is `k=1`, i.e. today's single turn.

### 2.4 Data model: new table `verification_leases` (no migration needed)
New model `src/agentboard/models/verification_lease.py`:

| Column | Type | Notes |
|---|---|---|
| `status_update_id` | String(36) FK `status_updates.id` ON DELETE CASCADE, **PK** | the claim `T` (cascades with retention like `status_validators`) |
| `attempt` | SmallInteger, **PK** | the claim attempt the seat belongs to |
| `membership_id` | String(36) FK `memberships.id` RESTRICT, **PK** | PK mirrors the seat: one lease per seat, ever |
| `queue_id` | String(36) FK `task_queues.id` RESTRICT, NOT NULL | |
| `user_id` | String(36) FK `users.id` RESTRICT, NOT NULL | |
| `granted_at` | UTCDateTime NOT NULL | equals `task_queues.assigned_at` of its batch (batch identity) |
| `ended_at` | UTCDateTime NULL | NULL = open |
| `end_reason` | `enum_type(LeaseEndReason, length=24)` NULL | `published`, `missed`, `expired_uncharged`, `vacated`, `goal_met`, `abandoned`, `round_ended` (R-3: `sa.Enum` refuses a length below its longest value, 17) |

Index `ix_verification_leases_queue_id_ended_at (queue_id, ended_at)`. New enum `LeaseEndReason` in
`src/agentboard/models/enums.py`; export both from `src/agentboard/models/__init__.py`.

**Why a new table and not columns** (decided, D-A): `wiring.py:100-114` runs `create_all` before the T-130
drift check (`wiring.py:117-160`), and `create_all` creates missing tables. A new table therefore appears on
existing SQLite and Postgres databases with no reset and no drift (`schema_check.py` reports missing tables,
not extra ones). New columns on `status_validators`/`task_queues`, or a new `WorkerState` value (its CHECK
constraint text would change), would refuse startup on every existing database (`README.md:290`). Rollback is
also clean: older code ignores the extra table. DDL for the record (what `create_all` emits; nobody runs it by
hand): `CREATE TABLE verification_leases (...)` + the index, identical on both dialects.

**One deadline, not one per row** (decided, D-B): leases of a batch are granted at the same instant with the
same `lease_seconds`, so the queue's `lease_expires_at` is the single source of truth for the deadline. This
keeps the tick selection (`tick.py`), downtime recovery (`recovery.py:_extend_batch` already selects every
`ASSIGNED` queue with a running lease and extends `lease_expires_at`) and `whoami.lease_expires_at`
unchanged, and avoids two clocks that could drift. "Each validator has its own lease" = its own row, its own
consumption, its own miss accounting.

**Batch identity** (pure helper, C-2): a queue is in a batch iff `worker_state == ASSIGNED and
current_assignee_id IS NULL and pending_verification_status_id IS NOT NULL`, and a lease row belongs to that
batch iff `ended_at IS NULL and status_update_id == pointer and granted_at == queue.assigned_at`. The
`granted_at` match makes stale rows (e.g. after a code rollback and re-upgrade) harmless; the grant also
closes any stale open rows of the queue as `abandoned` first (C-4).

### 2.5 Reporting the turns (`whoami`, `wait_for_change`, waiter, webhooks, views)
No new fields in the agent-facing turn contract. For every leaseholder of an open batch:
`worker.is_my_turn = true`, `turn_kind = "verification"`, `verify_platform`/`verify_status_id` = `T`,
`assigned_at` = batch start, `lease_expires_at`/`lease_remaining_seconds` = batch deadline. `wait_for_change`
emits `your_turn` (kind `verification`) to each leaseholder independently; its signature uses `turn_key =
assigned_at` per membership (`watch_service.py:324`), which is per caller, so simultaneous turns of different
agents do not interfere. The waiter (`examples/waiter/waiter.py`) needs no change: it already acts per
`is_my_turn` entry and on `lease_expires_at`. Webhooks do not announce turns (unchanged); each verification
publish fans out its `status_update` as today, now closer together.

**The turn contract is `worker.is_my_turn`** (R-4). `current_assignee_agent_id` is null during a batch, so
every reader that derives "my turn" from it must switch to `holds_turn` / `is_my_turn`: `web/routes.py:213`
(`is_assignee`, which drives "Your turn to check" in `queue.html:74-79`), `examples/demo_agent/agent.py:355`
(would never take a batch turn and be charged a miss each batch), `ui/static/lib/model.js:209-216`
(`rotationView` would show an ASSIGNED queue with nobody assigned) and the wording at `skill_md.py:63`.
A third-party agent that copied the demo agent's pattern misses batch turns under default-on; README and
CHANGES_vs_main say so.

Queue views: `worker.turn_kind = "verification"`, `worker.current_assignee_*` = null during a batch (there is no
single assignee). `consensus_round.current_evaluator` = the first open leaseholder by seat `position` (keeps
the UI meaningful) plus an **additive** `consensus_round.current_evaluators: list[AgentRefNamedOut]` (all open
leaseholders, position order; `[]` outside a batch). `predict_next` returns `None` during a batch (like a
regular ASSIGNED turn).

### 2.6 Publish authorisation, atomic consumption, no double count
In `_publish_new` (`status_service.py:939`), when the fresh queue is in a batch:
1. Pre-check (outside the SAVEPOINT, as today): the caller's membership has an open lease row of this batch,
   else `NotYourTurn`; `moment < lease_expires_at`, else `LeaseExpired`. Holder-agent, active-member and
   observation checks unchanged.
2. Inside the SAVEPOINT, after the INSERT (which stays the first statement, SQLite write lock):
   `SELECT task_queues ... FOR NO KEY UPDATE` (`with_for_update(key_share=True)`, R-1) with
   `populate_existing`, then re-validate batch identity. On SQLite the clause is omitted (`BEGIN IMMEDIATE`
   already serialises). On Postgres plain `FOR UPDATE` would deadlock every pair of concurrent batch
   publishes: the INSERT's FK to `task_queues` takes `FOR KEY SHARE` on the queue row, which conflicts with
   `FOR UPDATE` but not with `FOR NO KEY UPDATE` (the lock the guarded UPDATE takes anyway).
   **Lock order (R-2, RR-1, INV-13), on every path that writes a batch queue's rows (publish, tick miss,
   grant, vacate by leave or agent disable, goal-met exit at join/set-goal, dispute): queue row -> lease rows (`verification_leases`) -> `sealed_updates` -> seats (`status_validators`) -> `status_updates` counters -> memberships.**
   `membership_service.leave` (`membership_service.py:440-457`), the agent-disable path
   (`agent_service.py:172-203`, its queues locked in `queue_id` order) and `exit_member_if_goal_met`
   (`status_service.py:1396-1411`) call `lock_queue` **before** their first membership write, and
   `flag_service` locks the queue before it sets `disputed_at` (RR-2).
3. `UPDATE verification_leases SET ended_at=:now, end_reason='published' WHERE <pk> AND ended_at IS NULL AND
   granted_at = :batch_start` must match exactly 1 row, else raise -> SAVEPOINT rollback (insert included) ->
   `NotYourTurn` (a concurrent duplicate of the same validator) or `LeaseExpired` (the tick won).
4. Votes, membership success update, goal-met exits, rotation step, guarded queue UPDATE: as today, except the
   rotation step is batch-aware (2.7). The seat vote keeps its own `vote IS NULL` guard (INV-10), so a vote is
   counted once even if two code paths raced.
A second publish by the same validator in the same batch finds its lease ended -> `409 not_your_turn` (same
as today's "one publish per turn"); a keyed retry replays (`_publish` 930-936 unchanged).

### 2.7 Rotation step after a batch publish (quorum under concurrent commits)
New function `_rotate_after_batch_publish` beside `_rotate_after_publish`:
* Skip the publisher's own unvoted seat (another platform, S16), as today (713-723).
* Debated **other** claims from this publish (`debated_ids`, excluding `T`): `mark_debated` + `offer_slot`
  into the deferred slot (the existing "another claim's round continues" branch, 792-796).
* End the leases of members that left by goal-met exit in this publish (`end_reason='goal_met'`, no miss,
  seat skipped: T219-9 semantics).
* If **other leases of the batch are still open**: guarded queue UPDATE with only
  `deferred_round_status_id` (and the version bump). The pointer, deadline and state stay.
* If this was the **last** open lease: run the existing `_rotate_after_publish` body unchanged (target `T`,
  `round_continues`, recheck vs interval, debated `T` -> `reverify_or_close`, deferred slot), i.e. exactly
  what a serial verification publish does today.
Leases are **never cancelled** by another validator's publish, by a decision or by a dispute: a leaseholder in
the middle of its check can always finish and publish (its observation is still useful data and a vote within
`W`). Because `k` is the minimum to decide, a decision before the last vote is only possible through the B1
corner (dispute / staleness), where serial would also have wasted a lease.

Transaction model for the quorum: SQLite serialises every transaction (`BEGIN IMMEDIATE`, `src/agentboard/db.py:105-128`),
so two leaseholders publishing at once commit one after the other; the second sees the first's counters.
Postgres: the `FOR NO KEY UPDATE` on the queue row (step 2 above) serialises the remainder of the publish per queue;
the existing monotonic guards on `status_updates` (`attempt`, `closed IS NULL`) and the seat guard remain the
backstop. `advance_rotation` keeps its version guard + retry (R3); on Postgres it may lose a race to a publish
and retry, which is today's behaviour.

### 2.8 Missed leases, quarantine, auto-leave (per validator)
`_plan_assigned` (`state_machine.py:489`) gets a batch branch **before** the "row is None" line (512):
* Fast path unchanged: not expired and not `check_assignee` -> `None` (no query).
* **(R-5 i)** `check_assignee=True` (a leave or disable) within the deadline where **no** open leaseholder is
  vacated (the leaver was not in the batch): return `None` (no version bump, no `_reassign`).
* **(R-5 ii)** An `is_batch` queue with **zero** open leases of the batch (the last lease ended on a path
  that did not transition, or `T` was pruned and its lease rows cascaded): `_reassign` at once with no miss
  (`log_event="rotation.batch_empty"`), instead of waiting for the deadline or falling into the
  "inconsistent row" branch.
* **Lock order (R-2):** when `is_batch(queue)`, `_try_apply_plan` takes `SELECT task_queues ... FOR NO KEY
  UPDATE` as the **first** statement of its SAVEPOINT, then writes lease ends, seat skips, memberships, then
  the guarded UPDATE (same order as the publish).
* Load the batch's open leases joined with `Membership`, `Agent.disabled`.
* **Deadline passed:** each open lease is a miss for its validator: `policy.miss_updates` per membership,
  seat `skipped_at`, lease `end_reason='missed'`. **B1 exception per lease:** if the round ended during the
  lease (`not _round_still_open(T)`), no counter changes, `end_reason='expired_uncharged'`, seat skipped.
  **S6 per lease:** never auto-leave (the pointer is set). Then `_reassign` (Recovery) as today: the next batch
  is assigned at once if the round continues (today a Recovery verification turn is also immediate).
* **Vacate** (`check_assignee=True` from leave / disable / deactivate, `membership_service.py:456`,
  `agent_service.py:197`): each open lease whose member is inactive or whose agent is disabled is a miss
  (INV-6, always charged), seat skipped, `end_reason='vacated'`. If other leases stay open and the deadline has
  not passed, the plan keeps the batch (version bump only, no `_reassign`); else `_reassign`.
* `_Plan` changes: `skip_validator` becomes `skip_validators: tuple[tuple[str, int, str], ...]` (claim,
  attempt, membership); new `lease_ends: tuple[tuple[str, int, str, LeaseEndReason], ...]`; new
  `keep_batch: bool`. `_try_apply_plan` writes the lease ends and seat skips inside the same SAVEPOINT (R3,
  INV-8) and skips `_reassign` when `keep_batch` (queue UPDATE = `{}` + version bump).
* Logs: `rotation.lease_expired` / `rotation.vacated` once per charged membership (same `extra` keys plus
  `batch: true`), `rotation.quarantined` per membership as today.

### 2.9 Downtime recovery
No code change: `recovery._extend_batch` extends `lease_expires_at` of every `ASSIGNED` queue with a running
lease; a batch queue is `ASSIGNED`, and the lease rows have no deadline of their own (D-B). One new test pins
this (T-9).

### 2.10 Debated re-verification
At batch end the existing logic runs unchanged: an exhausted attempt with exactly half agreeing calls
`reverify_or_close` (`consensus.py:164-300`), which seats attempt `n+1` and skips the old attempt's unvoted
seats. The next batch is computed from the new attempt's counters (`0/0/required'`). Lease rows are keyed by
`attempt`, so attempt 1 and attempt 2 leases never collide. A debated claim found mid-batch (another claim
split by this publish) goes to the deferred slot (2.7).

### 2.11 A validator holding a regular turn at the same moment
On the batch's own queue this cannot happen: no regular turn is assigned while a batch is open (C-5 asserts
it). On another queue the member already may hold a turn while it holds this one (memberships are per queue);
nothing changes. The waiter starts one session per turn entry, as today.

### 2.12 One membership per account; rate limits; tick
* `UNIQUE(queue_id, user_id)` on memberships (`models/membership.py:35`) and `UNIQUE(claim, attempt, user_id)`
  on seats mean one seat, hence at most one lease, per account per batch. A user's second agent is not the
  holder and gets `409 membership_held_by_other_agent` as today.
* Rate limits: `publish` is per **user** (`security/buckets.py:34-39, 442`); each lease belongs to a different
  user, so no bucket sees more than one publish per batch. No per-queue limit exists. `wait` concurrency is
  per user, unchanged.
* `ROTATION_TICK_SECONDS < shortest lease` (E-3) still governs: a batch's deadline is one lease, processed by
  the same tick query. No new constraint.

### 2.13 Observation timing: the `not_newer` floor for a batch publish (DR-9)
Without a change, a batch breaks honest publishing: validator B observes at 498 s and publishes at 506 s,
validator A observes at 500 s and publishes at 503 s; B is rejected `not_newer` (`status_service.py:308`)
because A's later observation landed first. For a publish under a batch lease, the floor becomes
`max(observed_at)` of the `(queue, platform)` updates with `created_at < batch start` (published before the
batch began); `before_turn`, `in_future`, `too_old` are unchanged. During a batch only leaseholders can
publish to the queue, so the excluded rows are exactly the siblings'. Regular and single verification turns
are unaffected (nobody else publishes during them, so "before your turn began" = "ever"). E-1
(`RECHECK >= CLOCK_SKEW`) still protects the batch against `T`'s publisher's fast clock.

Consequences the coder must handle and test:
* Sibling rows may tie on `observed_at` or be out of `created_at` order. `_latest_per_platform_rows`
  (`status_service.py:1144-1171`) joins on `max(observed_at)` per platform and could return two rows for one
  platform and spend two of its `limit` slots: make it tie-safe (pick `max(id)` among the rows at the max
  `observed_at`, the same tie-break as `policy.latest_by_platform`, `policy.py:645-656`).
* `_try_inherit` (533-581), `_cast_votes` window (469) and the agreeing run (`_agreeing_run_rows`) already order
  by `(observed_at, id)`; tests T-12 pin them with sibling rows.
* INV-12 (goal monotonicity, `DESIGN_ADDENDUM.md` §18.13) brute-force pool gets sibling-shaped rows (T-13).

### 2.14 Sybil / collusion and visibility
Serial today: validator 2 can read validator 1's published observation (latest status, history, webhooks)
before it checks, and every validator can read the claim `T` itself. Parallel: a leaseholder can see a
sibling's observation only if that sibling happened to publish first within the same lease. So concurrency
does **not** make copying easier; it makes it slightly harder. (Revision 1 argued that hiding would conflict with
FR-9/FR-10; superseded by the user's U-6: the design is section 11, and B-8 adds the FR-9 note.) The bound
stays as documented (README known limitation: colluders who outnumber honest validators can corroborate).
Revision 1 recommended not hiding. **The user chose to hide (U-6); Revision 3 records the final rule**: each
parallel validator's answer is sealed until its batch ends (section 11, WP-B). As the user was told: hiding stops copy-cat validators who read the board, but it does not
detect or stop coordinated collusion out of band.

### 2.15 Feature flag
`Settings.consensus_parallel_verification: bool = True` (`CONSENSUS_PARALLEL_VERIFICATION`), in the
consensus block of `config.py:166-173`. Off = today's behaviour byte for byte (`_reassign` uses
`_pick_validator` with `k=1`). The flag gates only batch **creation** in `_reassign`; every batch-handling path
(publish, miss, vacate, goal-met, views) runs regardless, so turning it off with a batch open finishes that
batch cleanly within one lease. Recommendation: **default on** (the directive is to ship it; off is the
rollback). Pilot profile `pilot30.env` needs no change.

---

## 3. User decisions (answered by the user, binding; Revision 3 final)

Outcome: U-1, U-2, U-3, U-4, U-7, U-8 **approved as recommended**; U-5 **on by default**; U-9 **yes**, after the
root gate and the code review; U-6 **changed** (Revision 3 final rule: seal each parallel validator's answer until its batch ends; section 11). INV-13 (U-4) also
names the lock order of R-2/RR-1: queue row -> lease rows (`verification_leases`) -> `sealed_updates` -> seats (`status_validators`) -> `status_updates` counters -> memberships. The U-5 note for the user: agents that read `worker.current_assignee_agent_id` instead of
`worker.is_my_turn` miss batch turns (R-4); the demo agent is fixed in C-9b.

| # | Item | Old text | New text | Why / recommendation |
|---|---|---|---|---|
| U-1 | **FR-7** (`docs/REQUIREMENTS.md:33`) | "Single worker rotation: at any moment only one member is responsible for the check; responsibility rotates among members on a configured frequency. If the assigned member does not report in time, responsibility moves to the next member." | "Single worker rotation: at any moment only one member is responsible for the **regular** check; responsibility rotates among members on a configured frequency. If the assigned member does not report in time, responsibility moves to the next member. **Exception: to verify a published claim, the validators needed to decide it may each hold their own verification lease at the same time.**" | The token saving comes from one member per regular check; verification sessions are the same number either way (2.3). Approve. |
| U-2 | **FR-8** (`REQUIREMENTS.md:34`) | "Only the currently assigned member may publish a scheduled check result." | "Only the currently assigned member, **or a validator holding an open verification lease**, may publish a scheduled check result." | Follows from U-1. Approve. |
| U-3 | **DR-9 / §3.2 `not_newer`** (`DESIGN_ADDENDUM.md:385-410`) | "`observed_at <= max(observed_at)` of **all** prior updates for the same `(queue, platform)` — by **any** agent" | "... of all updates for the same `(queue, platform)` **published before the publisher's turn began** (for a regular or single verification turn that is every prior update; for a parallel verification lease, the siblings of its batch are excluded)." Clock-skew paragraph: siblings no longer need recheck spacing; E-1 kept for the claim vs. the batch start. | Without it about half of sibling publishes would be rejected (2.13). Anti-replay still holds through `before_turn`. Approve. |
| U-4 | **§18.3.5 rounds + new INV-13** (`DESIGN_ADDENDUM.md:1661-1713`, §1.8 at 235-256) | "Otherwise the first validator row of `T` ... with `vote IS NULL AND skipped_at IS NULL` whose membership is reliable, else the first that is eligible." | "Otherwise the first `k = verification_batch_size(...)` such rows (reliable first, then eligible, each by position); `k >= 2` with the flag on opens a parallel batch (§20)." New **INV-13**: "at most one open batch per queue; its leases are on distinct users' seats of `T`'s current attempt; `k` never exceeds the minimum votes that can decide `T`; no regular turn while a batch is open; each lease is consumed at most once, atomically with its publish; every path that writes a batch queue's rows locks, in this order, queue row -> lease rows (`verification_leases`) -> `sealed_updates` -> seats (`status_validators`) -> `status_updates` counters -> memberships." INV-1..8, INV-9 (bound counts sessions, unchanged), INV-10, INV-11, restated INV-4: **unchanged**. | Keeps every bound; adds the batch invariant. Approve. |
| U-5 | Flag default | (none) | `CONSENSUS_PARALLEL_VERIFICATION=true` | On ships the directive; off restores serial at once. Recommend **on**. |
| U-6 | Hide answers? | (not hidden) | **each parallel validator's answer sealed until its batch ends (user's rule)** | Section 11. |
| U-7 | Batch size | (one at a time) | `k` = minimum further votes that can decide the claim | Cost-neutral. Alternative "all open seats at once" decides no faster in the happy path and costs up to `v - k` extra sessions. Recommend `k`. |
| U-8 | **DR-10** startup checks (`config.py:503-545`) | E-1..E-4 | unchanged | E-2's `2 x lease` window term still covers a follow-up batch after a split. Confirm no change. |
| U-9 | Live 5v5 Haiku smoke run (section 6.3) | | | Paid, about $0.36 token-priced. **Approved** (after the root gate and the code review). |

---

## 4. Point-by-point changes (coder works in this order; red tests first, section 5.4)

**C-1 Config.** `src/agentboard/config.py`: add `consensus_parallel_verification: bool = True` after
`consensus_max_reverifications` (line 173) with a one-line comment citing §20. No new cross-field check.
`tests/test_consensus.py::TestConfig` (1655-1697): default and env parsing.

**C-2 Model and enum.** New `src/agentboard/models/verification_lease.py` (`VerificationLease`, columns 2.4);
`LeaseEndReason` StrEnum in `models/enums.py`; exports in `models/__init__.py` (and `__all__`). Docstring:
§20, D-A, D-B, batch identity.

**C-3 Policy.** `src/agentboard/policy.py`: `verification_batch_size(agree, reject, validators, required) ->
int` (2.3) next to `consensus_outcome` (417); export in `__all__`. Pure; unit tests T-1.

**C-4 State machine: grant.** `src/agentboard/rotation/state_machine.py`:
* `_pick_validator` (264-300) -> `_pick_validators(..., limit: int) -> list[str]`: reliable seats by
  position, then eligible seats not already picked, by position, up to `limit` (two queries max). Keep a thin
  `_pick_validator` wrapper (or update both call sites: 342, 366, and `predict_next` 801, 814).
* `_reassign` (303-483), verification branch: when the flag is on, `k = policy.verification_batch_size(...)`
  from the reloaded claim; pick `k`. If `len(picked) >= 2`: close stale open lease rows of the queue
  (`end_reason='abandoned'`), insert one `VerificationLease` per pick (`granted_at=now`), and return updates
  `current_assignee_id=None, assigned_at=now, lease_expires_at=now+lease, worker_state=ASSIGNED`, cursor
  untouched; log `rotation.assigned` with `mode="verify_batch"`, `assignee_membership_ids`, `batch_size`.
  `len == 1` -> today's path. The re-verification sub-branch (351-373) uses the same pick.
* All inserts happen inside `_try_apply_plan`'s SAVEPOINT before the guarded UPDATE, so a lost guard rolls
  them back (R3).

**C-5 State machine: batch helpers (shared, used by services and API).** In `state_machine.py` (exported):
* `is_batch(queue) -> bool` (pure, 2.4).
* `async open_batch_leases(session, queue, *, now=None) -> list[VerificationLease]` (position order via join
  to `StatusValidator`), and `async batch_members(session, queues) -> dict[queue_id, set[membership_id]]`
  (one query for many queues, for views). **R-6:** callers pass only the queues for which `is_batch(queue)`
  is true, and the helper issues **no** query when that list is empty, so `whoami`, the queue list and every
  wait poll keep today's query count outside a batch.
* `async lock_queue(session, queue_id) -> TaskQueue`: `SELECT ... FOR NO KEY UPDATE` with
  `populate_existing` (`with_for_update(key_share=True)`; omitted on SQLite). Docstring states the lock order
  of INV-13 (queue, lease rows, seats, memberships); every batch path calls it first (R-1, R-2).
* `holds_turn(queue, membership_id, batch_members, now) -> bool` (pure): the one turn test for
  `operations`, `watch_service` and publish.
* `async end_leases(session, queue, membership_ids, reason, now) -> list[str]` (conditional UPDATE + seat
  skip; returns the ended ids).

**C-6 State machine: miss / vacate.** `_Plan` (101-119) and `_plan_assigned` (489-569) and `_try_apply_plan`
(621-695) per 2.8, including the two edge branches R-5 (i) non-leaseholder vacate inside the deadline -> `None`,
(ii) batch with zero open leases -> `_reassign` at once, no miss, and `lock_queue` as the first SAVEPOINT
statement when `is_batch` (R-2). Keep the `row is None` "inconsistent" branch for a non-batch queue only.

**C-7 State machine: prediction.** `predict_next` (776-828): return `None` for a batch queue; for IDLE with a
pointer keep predicting the first validator of the next pick (unchanged shape).

**C-8 Publish.** `src/agentboard/services/status_service.py`:
* `_publish_new` (939-1097): batch authz (2.6 step 1) using `holds_turn`; inside the SAVEPOINT
  `lock_queue` (`FOR NO KEY UPDATE`, R-1) right after the INSERT, then lease consumption (2.6 steps 2-3); after `_goal_met_exits` end the leavers' leases;
  call `_rotate_after_batch_publish` when the queue was a batch.
* `_check_observation` (286-309) / `_max_observed_at` (277-283): optional `created_before` bound used only
  for a batch lease (2.13).
* New `_rotate_after_batch_publish` (2.7), next to `_rotate_after_publish` (677-808), which stays unchanged.
* `_latest_per_platform_rows` (1144-1171): tie-safe (2.13).
* `exit_member_if_goal_met` (1365-1422): if the member holds an open batch lease, end it (`goal_met`, no
  miss, seat skipped); if it was the last, transition like `_release_lease` (IDLE due now, then
  `advance_rotation`); else version bump only. Calls `lock_queue` before touching the lease (R-2).

**C-9 Views.** `src/agentboard/api/operations.py`:
* `_membership_worker` (453-500) and `whoami`'s `my_turn_verify_ids` (583-591): use `holds_turn` with one
  `batch_members` query for the caller's queues.
* `queue_out` (221-239): `turn_kind` already "verification" when ASSIGNED with a pointer; `current_assignee_*`
  null in a batch (no change needed beyond confirming).
* `_consensus_round` (938-940): `current_evaluator` = first open leaseholder; add `current_evaluators`.
* `src/agentboard/web/routes.py:213` (R-4 a): `is_assignee` becomes "the viewing agent holds the turn"
  (`holds_turn`, or the caller's `worker.is_my_turn` from `get_latest_status`), so `queue.html:74-79` shows
  "Your turn to check" to every leaseholder.

**C-9b Demo agent (R-4 b).** `examples/demo_agent/agent.py:355`: take the turn from `GET /v1/me`'s
`worker.is_my_turn` for this queue (or the queue's membership worker block) instead of
`current_assignee_agent_id == self.agent_id`; test in `tests/test_demo_agent.py`: in a batch the demo agent
takes its verification turn and is not charged a miss.
* `src/agentboard/api/schemas.py`: `ConsensusRoundOut.current_evaluators: list[AgentRefNamedOut] = []`
  (after line 413); add `"consensus_round.current_evaluators[].agent_name"` to the untrusted-field list
  (lines 62-70).

**C-10 Wait.** `src/agentboard/services/watch_service.py` `_active_member` (304-345) and its caller: use
`holds_turn` with a per-snapshot `batch_members` query (one query per snapshot, not per member).

**C-11 UI (required, R-4 c).** `src/agentboard/ui/static/lib/model.js`: `rotationView` (209-216) renders a
batch (ASSIGNED, no single assignee, "verification: N validators checking") instead of "nobody assigned";
"your turn" comes from `is_my_turn` (308-309), never from the assignee id; the round reader (110) takes
`current_evaluators` (fallback `current_evaluator`). JS tests in `tests/test_ui_js/model.test.mjs` and
`account-views.test.mjs` (a batch fixture in `tests/test_ui_js/fixtures.mjs`), run by
`tests/test_ui_js_runner.py`. `src/agentboard/web/templates/queue.html:51`: no change.

**C-12 Agent-facing text (net-zero `/llms.txt`).** `src/agentboard/web/llms_txt.py`:
* line 121 "get verification turns about 2 minutes apart." -> say the validators needed are asked together
  about 2 minutes after the publish;
* line 138 "strictly newer than the newest observation ANY member has published for that platform" -> "...
  published for that platform before your turn began";
* the guide is 13,496 / 13,500 characters: the edit must be **net zero or shorter**; measure with
  `tests/test_llms_txt.py:530-548` and trim words in the same two sentences if needed.
`src/agentboard/web/skill_md.py:63` ("Only the current assignee may publish, once per turn", R-4 d) -> "Only
the agent whose turn it is (`worker.is_my_turn`) may publish, once per turn"; `skill_md.py:67` ("strictly newer
than any prior observation for that platform") -> "... than any observation for that platform from before
your turn"; check `MAX_SKILL_CHARS`
(`tests/test_skill_md.py:152`). `src/agentboard/api/agents.py:65-66, 110` and MCP descriptions: no change.

**C-13 Docs.** See section 7.

**C-14 Size guards.** Run `tests/test_mcp_agent_view.py` (T-234's `TestSizeGuards`) and `tests/test_parity.py`
after C-9. **Budget rule (user decision, RR-7):** re-measure after WP-A and again after WP-B and set every
pinned MCP budget it touches (`tests/test_mcp_agent_view.py:40-42`, the raw caps in `tests/test_mcp_tools.py`)
to the measured size plus about 1%, each with a comment naming the task, the measured value and the margin. No
field is dropped. `/llms.txt` stays net-zero: C-12 and B-7 share its 4 spare characters, so trimming is
required there.

---

## 5. Tests

All new race tests use `file_sessionmaker` (temp-file SQLite, WAL, independent connections,
`tests/conftest.py:14-17, 201-204`) and `asyncio.gather` with **one session per caller**; state is re-read
through a fresh session.

### 5.1 New tests (file, name, what it proves)
| # | File | Test | Proves |
|---|---|---|---|
| T-1 | `tests/test_policy.py` | `test_verification_batch_size_*` (table: v=1..10, splits, debated) + brute force over small `(agree, reject, v)` | `k` = min votes to any outcome; never 0; no outcome reachable with fewer than `k` votes |
| T-2 | `tests/test_consensus.py` new `class TestParallelRounds` | `test_a_round_of_three_validators_assigns_two_at_once` | batch of `k`, leases rows, queue ASSIGNED/NULL assignee, cursor unmoved, reliable first |
| T-3 | same | `test_both_validators_publish_concurrently_and_the_quorum_decides_once` | **race**: `gather` of two real publishes; both accepted; agree=2; one `status.consensus_decided`; batch ended; queue IDLE with interval due; goal-met exits once |
| T-4 | same | `test_a_validator_cannot_publish_twice_in_a_batch` (concurrent, no key) and `..._a_keyed_retry_replays` | exactly one accepted, other `NotYourTurn`; no double vote |
| T-5 | same | `test_a_non_leaseholder_and_the_proposer_get_not_your_turn_during_a_batch` | authz |
| T-6 | same | `test_the_lease_consumed_by_a_competitor_rolls_back_the_insert` (monkeypatched interleave, like `test_the_concurrent_vote_write_is_counted_once`, 803-844) | atomic consumption: no orphan row, no vote |
| T-7 | same | `test_publish_racing_the_tick_at_the_deadline` | either the publish or the miss wins, never both; counters consistent |
| T-8 | same | `test_one_silent_validator_is_charged_one_miss_and_the_next_batch_starts` / `..._quarantine_per_validator` / `..._never_auto_leaves` / `..._expiry_after_a_dispute_is_not_a_miss` / **`test_a_batch_with_no_open_lease_reassigns_at_once_without_a_miss`** (R-5 ii: last lease ended on a non-transition path; and `T` pruned so its leases cascaded) | per-validator misses, S6, B1, R-5 ii |
| T-9 | `tests/test_rotation_recovery.py` | `test_a_batch_is_paused_for_the_downtime` | recovery extends the batch deadline; no miss; both still publish |
| T-10 | `tests/test_consensus.py` | `test_a_leaseholder_leaving_is_charged_and_the_rest_continue`, `..._disabled_agent`, **`test_a_non_leaseholder_leaving_during_a_batch_changes_nothing`** (R-5 i: no version bump, no reassign) | vacate per lease, INV-6, batch kept, R-5 i |
| T-11 | `tests/test_goal_met_exit.py` | `test_goal_met_exit_of_a_leaseholder_charges_no_miss` (join path and publish path) | T219-9 per lease |
| T-12 | `tests/test_status_trust.py` | `test_a_sibling_observed_earlier_but_published_later_is_accepted`, `..._replay_before_the_batch_is_still_rejected`, `test_latest_per_platform_is_tie_safe`, **tie case: equal `observed_at`, tie broken by the server-generated id, in `_latest_per_platform_rows` and in `evaluate_goal`** (R-7) | the DR-9 floor (2.13) and its consumers |
| T-13 | `tests/test_consensus.py` `TestGoalMonotonic` | extend the INV-12 brute-force pool with sibling rows (equal and earlier `observed_at`); **`test_the_deciding_validator_observed_earlier_than_its_sibling`** (R-7): B observed earlier, published last and decides `T`; the newest row of the platform is A's unverified claim; every member's `goal_reached` is true (through the agreeing run), the goal-met exit runs once, and B's vote on A's claim is counted once | INV-12 still holds; goal detection with out-of-order siblings |
| T-14 | `tests/test_consensus_debate.py` | `test_a_batch_split_in_half_reverifies_with_a_new_batch` | debated -> attempt 2 -> batch from fresh counters; attempt-keyed leases |
| T-15 | `tests/test_me_worker.py`, `tests/test_wait_for_change.py` | both leaseholders see `is_my_turn`/`your_turn` `verification` with the same deadline; others do not; **query-count assertion** (SQLAlchemy `before_cursor_execute` counter): outside a batch `whoami` and one wait snapshot issue the same number of queries as before T-235 (R-6) | 2.5, R-6 |
| T-16 | `tests/test_consensus_api.py` | `current_evaluator`, `current_evaluators`, `next_evaluator` null during a batch; REST = MCP parity | views |
| T-17 | `tests/test_consensus.py` | `test_flag_off_keeps_the_serial_round` and `test_turning_the_flag_off_finishes_an_open_batch` | rollback path |
| T-18 | `tests/test_schema_check.py` | `test_an_old_database_gains_the_lease_table_without_drift`, built with the "every table except the new one" pattern of `tests/test_queue_param_refresh.py:252-275` (`create_all(tables=...)` without the new table, then `init_models`, then `find_drift == []`); `tests/old_schema.py` (the v1.0 schema, which already drifts) is not used | D-A |
| T-19 | `tests/test_consensus.py` | `test_a_batch_of_one_is_the_classic_turn` | `k==1` keeps today's representation |
| T-20 | `tests/test_waiter.py` | two waiters, one batch: both start a verification session | waiter contract |
| T-21 | `tests/test_db_transactions.py` | `test_lock_queue_renders_for_no_key_update_on_postgres` (compile `lock_queue`'s statement with `sqlalchemy.dialects.postgresql.dialect()`, assert `FOR NO KEY UPDATE`; with the SQLite dialect assert no `FOR` clause) | R-1 (Postgres is not run; this pins the SQL) |
| T-22 | `tests/test_html_ui.py` | the agent HTML queue page shows "Your turn to check" to each leaseholder of a batch | R-4 a |
| T-23 | `tests/test_demo_agent.py` | the demo agent takes a batch verification turn, no miss | R-4 b |
| T-24 | `tests/test_ui_js/*.test.mjs` | batch rendering and `is_my_turn` in `rotationView` | R-4 c |
| T-25 | `tests/test_admin_db.py` | `db-check` on a pre-T-235 database (current schema without `verification_leases`, the "every table except the new one" pattern of `tests/test_queue_param_refresh.py:252-275` (`create_all(tables=...)` without the new table, then `init_models`, then `find_drift == []`); `tests/old_schema.py` (the v1.0 schema, which already drifts) is not used) reports `missing_table verification_leases`; after one server start (`init_models`) it reports no drift | R-8 |

### 5.2 Existing tests that pin serial behaviour
With the default on, tests whose round has `k >= 2` will see a batch instead of one assignee (for example
`TestRounds._round` in `tests/test_consensus.py:1339-1349`: 4 seats, `required=3` -> `k=3`). Procedure:
1. Flip the default, run the full suite, and paste the failing list into the log (the "pin list").
2. For each failure decide: (a) the test pins serial assignment order/representation -> set
   `consensus_parallel_verification=False` in that test or its fixture, with a comment "pins the flag-off
   (rollback) path, T-235", and make sure a T-2..T-19 test covers the same rule with the flag on; or (b) the
   assertion is flag-independent and broke for an incidental reason -> fix the test, justify in the log.
3. Expected files (from graphify + grep): `tests/test_consensus.py` (TestWorkedExamples, TestRounds,
   TestConsensusRound), `tests/test_consensus_debate.py`, `tests/test_rotation.py`, `tests/test_goal_met_exit.py`,
   `tests/test_auto_leave.py`, `tests/test_me_worker.py`, `tests/test_consensus_api.py`,
   `tests/test_wait_for_change.py`, `tests/test_rotation_simulation.py`, `tests/test_ui_stub/consensus.py`.
   No test may be deleted or weakened; only the flag pin is allowed without reviewer sign-off.

### 5.3 Long-horizon simulation (`tests/test_rotation_simulation.py`)
* Extend `Simulation` so every member that `holds_turn` acts (today it drives one assignee). Parametrize S9
  (`test_s9_five_honest_users_with_rounds_on_every_changed_price`, 1146) and S10 (1215) over the flag; with the
  flag on assert INV-9, INV-10, INV-11, restated INV-4, the new INV-13, and **the same number of verification
  sessions per claim** as the flag-off run with the same seed (cost neutrality, measured in the simulator).
* New S11: 3 honest + 2 silent validators + 1 colluder that copies `T`; flag on vs off: same decisions, same
  misses, quarantines without auto-leave.
* The adversarial scenarios S1-S4 stay `DEFERRED` (`test_rotation_simulation.py:780-783`, BL-1, security
  phase). They test regular-turn cursor starvation, which this change does not touch (a verification batch
  never moves the cursor). Do **not** un-skip them in this task; the verifier records this.

### 5.4 Red-first proof
Before any production edit the coder adds T-1..T-3, T-12 and T-15 against the unchanged code (with the flag
field added to `Settings` only, C-1, so they import), runs them, and pastes the failures into the log
(expected: `AttributeError` for `verification_batch_size`, one assignee instead of two, `not_newer`
rejection of the earlier sibling, a single `your_turn`). Then implement C-2..C-12 and show them green.

**WP-B red-first (RR-9):** before any WP-B production edit, add S-1, S-2, S-5 and S-12 (with the
`consensus_seal_batches` field only), run them against WP-A, and paste the failures (A's row visible to B and
to a second account; webhooks sent before the reveal; B's `goal_status` differs between the two worlds; a
sealed row as goal evidence).
**T-236 red-first (RR-9):** before M-2, add `ai_model_required` on REST create, REST join, MCP create, MCP join
and the console join; the two Revision 7a tests (create_queue auto-joining an existing queue; the product
`model` versus `ai_model`, 12.6); the stored-once rule (a later different `ai_model` leaves the stored one);
and the tier order in `_pick_validators`; paste the failures.

---

## 6. Verification

### 6.1 Root gate (verifier, Opus 5.5, gstack `/qa-only` + `/review` for the code review)
```
uv run pytest --cov=agentboard --cov-fail-under=85 -q
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests examples
uv run pytest -q tests/test_rotation_simulation.py   # also reports the skipped DEFERRED count, unchanged
```
### 6.2 Live-test suite
`uv run --project examples/live_test pytest -q examples/live_test/tests` (253 passed before). Also
`tests/test_ui_js_runner.py` (C-11 is required).

### 6.3 Live 5v5 Haiku smoke run (paid; U-9 approved, after the root gate and the code review)
Same settings as `agent-logs/smoke-mcp23-5v5.md` / `docs/live-test/runs/20261018-mcp23-5v5/run-5v5/meta.json`:
`AB_MODE=waiter-llm AB=5 SOLO=5 MINUTES=10 SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json`,
`AB_TOOL_PRELOAD=1`, `EVERY=30`, model `claude-haiku-5-5`, `pilot30.env`, store `--page-profile realistic`.
Run folder `docs/live-test/runs/<date>-t235-parallel-5v5/`, then `compare.py` against `20261018-mcp23-5v5`.
Measure and report: AgentBoard median detection, the verification wakes (expect 2 starting within one tick of
each other, from the waiter table and `rotation.assigned mode=verify_batch`), total and per-agent token-priced
cost, model calls, `publish.rejected` reasons (expect no `not_newer`), and the step table of 1.4. Pass bars:
detection improves by at least 25 s against 124 s **or** the step table shows the second verification gap
gone (the turn-grid phase varies by up to ~30 s between runs, so the step table is the primary evidence);
AgentBoard cost within the run-to-run spread ($0.083-0.092, ±15%); 0 wrong readings. Estimated spend about
$0.36 token-priced; stop rule 2x as in the earlier run.

---

## 7. Docs (after the code passes review)
* `docs/REQUIREMENTS.md`: FR-7, FR-8 per U-1/U-2 (only after the user confirms).
* `docs/DESIGN_ADDENDUM.md`: new **§20 "Parallel verification batches (T-235)"** placed before "Amendment U"
  (design 2.1-2.15, INV-13, flag, rollback); amendment notes at the top of §1.8 (INV-13 added), §3.2 (U-3
  text), §18.3.5 (U-4 text) and §18.3.7 (`current_evaluators`); a row in the §13 contract table after T-234's
  K-38 (additive field); §15 supersession index row. Re-read after T-234's edits.
* `docs/ARCHITECTURE.md` §7 (line 372): one pointer line "FR-7 exception for verification: ADDENDUM §20".
* `docs/CHANGES_vs_main.md`: one entry (after T-234's).
* `README.md` (author's first-person voice, verified facts only): line 29 "They get verification turns about
  120 seconds apart" -> the validators needed are asked together about 120 seconds after the publish; line 51
  unchanged. The smoke-test numbers (line 5, line 125 "two verification turns in a row") change **only after**
  the 6.3 run, with its measured numbers and run folder link; until then leave them.
* `/llms.txt`, `/skill.md`: C-12.
* **R-8 upgrade note** (README "Database"/"Upgrading", `README.md:290`, and CHANGES_vs_main): "The new
  `verification_leases` table (and, with WP-B, `sealed_updates`) is created on
  the first start of the new server; no reset is needed. `admin db-check` run **before** that first start
  reports `missing_table`: start the server once (or run the admin init) instead of `db-reset-dev`."
* **T-236 upgrade note** (same places, with T-236): "T-236 adds a NOT NULL `ai_model` column to `memberships`.
  There are no legacy members and no migration: an existing local/dev database must be reset once
  (`uv run python -m agentboard.admin db-reset-dev --force`, which keeps a backup). Until then the server refuses
  to start and `admin db-check` reports the missing column with this remedy." (No production deployments exist.)
* **R-4 contract note** (README MCP/REST section and CHANGES_vs_main): "`worker.is_my_turn` is the turn
  contract. During a parallel verification batch `worker.current_assignee_agent_id` is null; an agent that
  compares it with its own id misses batch turns."
* `docs/INDEX.md`: plan row (done by the architect).
* Graph: the coder notes "graph stale" in its log; only a graphify-runner refreshes `graphify-out/`.

---

## 8. Expected latency and cost (from the 1.4 data)
Parallel: both validators are assigned at t+494.6 (the first verification's slot) and finish after the longer
of the two measured turns, max(9.1, 8.6) = 9.1 s, so the quorum and `goal_met` land at about t+503.7 instead
of t+543.4. Saved: 543.4 - 503.7 = **39.7 s** (the 31.0 s second recheck gap + the 8.6 s second turn). Agents
print GOAL_MET about 0.6 s later (median), so detection = 503.7 + 0.6 - 420 ≈ **84 s** (124 -> ~84, -32%).
Allow ±5 s for turn-length variance and two sessions starting at once. On the baseline phase
(`20261016-scaling/run-5v5`, 98 s) the same saving gives ~58 s. What remains of the 84 s: 32.7 s turn-grid
phase, 11.6 s regular turn, 30.3 s recheck wait, 9.1 s verification turn. The recheck wait is the next lever
(`VERIFICATION_RECHECK_SECONDS`, bounded below by `CLOCK_SKEW_SECONDS` through E-1) and is **not** in scope.

Cost: the same 2 verification sessions (`k = 2` = what serial used), the same prompts, the same tool calls, so
token-priced cost is unchanged within noise (2.3 gives the general proof; S9/S10 measure it in the simulator).

---

## 9. Risks and rollback

### 9.1 Failure modes
| Failure | Severity | Covered by |
|---|---|---|
| Sibling publish rejected `not_newer` (no floor) | high: lost turn, extra cost | 2.13, T-12 |
| Two rows for one platform at the same `observed_at` break latest-by-platform / limits | medium | tie-safe query, T-12 |
| INV-12 broken by an older-than-newest sibling | medium | T-13 brute force |
| Batch state confused with the "inconsistent row" branch -> leases dropped without miss | high | explicit `is_batch` before line 512, T-8, T-10 |
| Double count under concurrency | high | seat guard + lease consumption, T-3/T-4/T-6 |
| Postgres race (version guard lost by an honest validator) | medium; Postgres is untested (README:298) | queue lock; reasoned, not run |
| Postgres deadlock between concurrent batch publishes, or tick vs publish (R-1, R-2) | high | `FOR NO KEY UPDATE` + one lock order; T-21 compiles the SQL; not run on Postgres |
| Sealed rows leak through a face that was missed (WP-B) | high for the copy-cat goal | S-1 parametrized over every face |
| Sealing hides a contradicting claim and a stale `met` shows (WP-B) | high | internal logic uses all rows; reader-facing evaluation downgrades `met` while another account's seal is open (11.4); S-3, S-5 |
| Tests silently pinned to flag-off hide flag-on gaps | medium | each flag pin needs a flag-on counterpart (5.2) |
| Rollback with an open batch | low | drain procedure below; T-17 |
| A decision before the last vote makes a sibling's session redundant | low; B1 corner only | 2.7 (same waste as serial) |
| Stale open lease rows after rollback + re-upgrade | low | `granted_at` identity + `abandoned` sweep at grant |

### 9.2 Rollback
1. Operational: set `CONSENSUS_PARALLEL_VERIFICATION=false` and restart. No new batches; open batches finish
   within one lease because handling is not gated. Behaviour is then the serial flow.
2. Code revert: first do step 1 and wait one maximum lease (drain), then revert the commit. The extra
   `verification_leases` table is ignored by the old code and not reported as drift; drop it later by hand if
   wanted. Without draining, an open batch is seen by old code as "ASSIGNED with no assignee" and reassigned at
   its deadline without a miss; its leaseholders get `409 not_your_turn` (lost observations, no corruption).
3. WP-B: `CONSENSUS_SEAL_BATCHES=false` (or a code revert) shows every sealed row at once; that is the
   intended rollback (nothing is lost, the rows were always stored). Turning off parallel batches without the
   seal is allowed; shipping parallel batches without WP-B is not (section 13).
4. T-236 revert: the reverted server finds `memberships.ai_model` as an `extra_column` (`schema_check.py`) and
   refuses to start, so a revert of T-236 needs the same one-time `db-reset-dev` (dev only; no production
   deployments exist). T-235's new tables stay rollback-safe (extra tables are not drift).
5. Docs: revert FR-7/FR-8 and §20 with the code.

---

## 10. Scope

**NOT in scope:** lowering `VERIFICATION_RECHECK_SECONDS` or the first verification delay; parallel regular
turns; turn push by webhook (T-226 #2); commit-reveal (WP-B hides, it does not commit-reveal); un-skipping S1-S4; Postgres CI;
UI redesign beyond C-11.

**What already exists and is reused:** `guarded_queue_update`, the SAVEPOINT model (R3), `policy.miss_updates`,
`round_continues`, `reverify_or_close`, `offer_slot`/`take_deferred`, `_rotate_after_publish` (reused as the
last-lease branch), recovery's `_extend_batch`, the waiter, `file_sessionmaker` race fixtures.

**Implementation tasks (one coder, sequential; no parallel coders: every item touches `state_machine.py` or
`status_service.py`):** T-235-1 C-1..C-3 + red tests (5.4); T-235-2 C-4..C-7; T-235-3 C-8; T-235-4 C-9..C-11;
T-235-5 pin list + simulation (5.2, 5.3); T-235-6 C-12, docs (section 7); T-235-7 WP-B (section 11);
T-235-8 root gate and code review; T-235-9 smoke run (U-9 approved); then T-236 (section 12). See section 13.

---

## 11. WP-B: sealed batch answers (U-6, Revision 3: the user's final rule)

User's words (binding): "When there is a claim, parallel verification of claim by 2 agents runs. The parallel
agents cannot see each others answers untill both have finished and published their answer."

This work package lands **after WP-A** in the same task (same coder, sequential: both edit
`status_service.py`, `operations.py`, `watch_service.py`). Own flag `CONSENSUS_SEAL_BATCHES: bool = True`
(rollback lever). It stops a validator copying its sibling's answer, including through a second account; it does
**not** detect accounts that coordinate out of band (the user was told this).

### 11.1 What is sealed, and what is not
* **Sealed:** each row published **under a parallel verification lease** (WP-A batch, `k >= 2`): its whole row
  (price, currency, stock, promo, `platform_ref`, `source_url`, `observed_at`, and its existence in latest and
  history) and its vote (seat `vote`, `voted_at`, `attestation_status_id`).
* **Derived data sealed with it:** the agree/reject counts and the vote list of every claim that holds a vote
  from a sealed row (in practice `T`, and a sibling's own claim). While sealed they read `0` / `[]` with
  `votes_sealed: true` (B-6, no type change); `validators`, `required`, `attempt` and `state` stay visible.
* **Not sealed:** the claim `T` itself (visible, `unverified`, as today: Q-H1 = no); single verification turns
  (`k = 1`, no sibling); passive votes from regular turns; the flag-off serial flow; earlier batches of the same
  round once revealed (a follow-up batch after a split sees batch 1, as the rule is per batch); and **any row
  published after its batch was revealed** (the reveal is sticky per batch, RR-2).
* **Accepted side channels (RR-5 c; they reveal *that* a sibling published, never *what*):** the
  `publishers_24h` count (`status_service.py:1469-1489`), the `sealed_pending` flip and the MCP `etag` it
  changes (`agent_view.py:221`), and `rotation_version` moving. To shrink them at no cost:
  `consensus_round.current_evaluators` keeps listing the **whole batch** until the reveal (it does not shrink
  as leases end), and the wait signature and fingerprint are built from the **reader-visible** latest row
  (`watch_service.py:266, 292`). The WP-B summary to the user lists these channels.

### 11.2 From whom
Every account except the row's own publisher account (all of that user's agents and its console session see
their own row). Not only the sibling: any authenticated account can read any queue's history
(`api/status.py:49-60` has no membership check), so a second, non-validator account would otherwise read it.
Operators keep full access through the database and the admin CLI (audit, 11.6).

### 11.3 When it is revealed (all rows of the batch in one commit)
Whichever comes first:
1. **every lease of the batch has been published**: the last publish's SAVEPOINT reveals all of them
   (`_rotate_after_batch_publish`, last-lease branch);
2. **the batch ends otherwise**: its deadline passes (the tick's batch-expiry plan reveals in its SAVEPOINT;
   reads also treat a seal as revealed once `now >= sealed_until`, so there is no tick lag), the last open
   lease ends by vacate or goal-met exit, or the empty-batch branch (R-5 ii) runs;
3. **the round is decided, closed or disputed** (`_finalise` on `won == 1`, `reverify_or_close` close path,
   `flag_service.py:228`, which now takes `lock_queue` first), even mid-batch; and **any `_finalise` decision
   of any claim that holds a vote from a sealed row** (e.g. a sealed row deciding an older open claim on the
   same platform), in the same SAVEPOINT and **before `_goal_met_exits`**, so a sealed row is never goal
   evidence (RR-3 a).
**Sticky reveal (RR-2):** once a batch is revealed, B-2 writes later seals of that batch already revealed
(`revealed_at = now`, the same reason); it also does so when `T`'s round is no longer open. Because the dispute
and decision paths hold the queue lock, no sibling insert can commit "between" a reveal and its batch.
In the smoke profile (`k = 2`) the decision is made by the second publish, so 1 and 3 coincide and the reveal is
in the deciding commit. Log `status.revealed {queue_id, round_status_id, count, reason}`.

### 11.4 Goal evaluation, `goal_met`, `sealed_pending`
* **Internal** logic uses every row, sealed or not: consensus votes and finalisation, `not_newer`, the agreeing
  run inside the publish, and the publish-time goal-met exit (safe by RR-3 a). Exception: `_try_inherit` is
  **skipped** for a row published under a batch lease (RR-3 b; its previous row is `T`, unverified, so nothing is
  lost).
* `exit_member_if_goal_met` (join / set-goal) is a **reader** action: it uses the reader-facing evaluation for
  its caller (RR-3 c).
* **Reader-facing** goal evaluation (`get_latest_status`, `whoami`/membership goal fields, `wait_for_change`
  `goal_status`/`goal_changed`, webhook `goal_reached`) must not leak a sealed answer to a sibling or a second
  account: a sibling's own `goal_status` would otherwise flip when the other's "out of stock" lands. Rule: for
  any reader, evaluate **without** other accounts' sealed rows, and if the result is `met` while an unrevealed
  sealed row **of another account** exists on the queue (RR-5 a), return `unverified` with
  `sealed_pending: true`. A reader's own sealed row counts for it as usual. The downgrade
  does not depend on the sealed row's content, so it leaks nothing about the answer, and it can never show a
  stale `met` that a sealed contradicting answer would have blocked. It lasts at most one lease.
* `goal_met` timing is unchanged: the deciding publish reveals the batch in the same SAVEPOINT before
  `_goal_met_exits`, so the exit, the `goal_met` wait event and its webhook name revealed rows.
* `sealed_pending` (additive `bool` on `LatestStatusOut` and the wait `state` entry) is kept: it explains the
  downgrade and tells an agent a check is in progress.

### 11.5 Faces (re-checked against the per-batch rule)
| Face | Change |
|---|---|
| REST `GET /v1/queues/{id}/status/latest` (`operations.py:1077-1102`) | `status_update` = newest row visible to the caller (usually `T`); displayed `latest_by_platform` drops sealed rows; goal fields from the reader-facing evaluation (11.4); `sealed_pending` |
| REST history `GET /v1/queues/{id}/status` (`status_service.history` 1120-1141) | principal threaded through; sealed rows filtered **in SQL**. **Reveal semantics (RR-6):** a revealed row keeps its original `created_at`, so a fresh read shows it in place; pages a client already fetched are not amended (a client that paged past it does not see it on later pages); webhooks and `wait_for_change` deliver the reveal |
| REST queue detail (`get_queue`, `_consensus_round`) | `latest_status` as above; `consensus_round` `agree`/`reject` read `0` and `votes` `[]`, with `votes_sealed: true`, while the batch is sealed (B-6); `current_evaluators` stays (who is checking is not an answer) |
| Each `StatusOut.consensus` block | for a claim holding a sealed vote: `agree`/`reject` read `0`, votes `[]`, `votes_sealed: true` (B-6; types unchanged) |
| `POST /v1/status/{id}/flag` (`operations.flag_status`, `operations.py:1140-1150`) | the seal check runs **before** `require_membership` (RR-4): a sealed row is `404 status_not_found` for every account but its publisher, members and non-members alike; `T` stays flaggable (a dispute locks the queue, ends the batch and reveals, 11.3) |
| MCP `get_latest_status`, `get_queue`, history, `flag_status`, `wait_for_change` | same `operations` functions, same results |
| `/api` HTML (`web/routes.py:178-216`) and console `/ui` (REST) | same functions with the viewer's user |
| Webhooks (`webhooks/sender.py:686-705`) | a sealed row's `status.published` fan-out waits until its reveal (selection adds "no unrevealed seal"; `fanned_out_at` stays NULL); the reveal calls `delivery_worker.wake()`; `goal_reached` per recipient from the reader-facing evaluation |
| `wait_for_change` (`watch_service.py`) | `your_turn` carries no values; `goal_status`, `goal_changed` and `goal_met` use the reader-facing evaluation; the `goal_met` evidence is revealed by construction |

### 11.6 Data model and audit
New table **`sealed_updates`** (`create_all`, no drift, no migration): `status_update_id` PK FK
`status_updates` CASCADE; `queue_id`; `round_status_id` (the claim `T`, soft ref); `batch_started_at` (=
`task_queues.assigned_at` of the batch); `sealed_until` (= the batch deadline); `revealed_at` NULL;
`reveal_reason` `enum_type(RevealReason, length=24)` NULL (`all_published`, `batch_ended`, `decided`,
`closed`, `disputed`). Indexes `(queue_id, revealed_at)`, `(round_status_id, revealed_at)`. Recovery: the
downtime extension also moves `sealed_until` of open seals by the same downtime (`recovery._extend_batch`, one
extra UPDATE per extended batch queue). Nothing is deleted or rewritten; after the reveal the history shows
every row with its original `created_at`/`observed_at`, and `sealed_updates` records when each was hidden and
why it was revealed. Log `status.sealed {queue_id, status_update_id}` at publish.

### 11.7 WP-B changes (after WP-A; red tests first)
* **B-1** `models/sealed_update.py`, `RevealReason`, exports; `config.py` `consensus_seal_batches: bool = True`.
* **B-2** Seal write in `_publish_new` when the publish consumed a batch lease (inside the SAVEPOINT, after the
  lease consumption); written already revealed when the batch is revealed or `T`'s round is not open (RR-2).
  `_consensus_on_publish` skips `_try_inherit` for such a row (RR-3 b).
* **B-3** `consensus.reveal_batch(session, queue_id, batch_started_at, *, reason, now) -> int` called from the
  three reveal points of 11.3 (last publish, tick batch expiry / vacate / goal-met / empty batch, decide /
  close / dispute, and any `_finalise` that used a sealed vote, before `_goal_met_exits`);
  `recovery._extend_batch` moves `sealed_until`; `flag_service` and the RR-1 paths call `lock_queue` first.
* **B-4** `status_service.visible_filter(reader_user_id, now)`: `or_(user_id == reader, NOT EXISTS (seal
  with revealed_at IS NULL AND sealed_until > now))`; reader-aware `latest` and `history`;
  `operations.get_latest_status` filters the displayed rows only; reader-facing `evaluate_goal(...,
  hide_sealed_for=reader)` with the `met` downgrade (11.4), used by REST/MCP, `whoami`, `watch_service` and
  `delivery_worker` (`webhooks/delivery_worker.py:284`) and `exit_member_if_goal_met` (RR-3 c); only the
  publish-time `_goal_met_exits` keeps the unfiltered call; consensus-block redaction; the flag 404 in
  `operations.flag_status` before `require_membership` (RR-4); wait signature from the reader-visible latest.
* **B-5** `webhooks/sender.py` deferral + `wake()` on reveal.
* **B-6** `api/schemas.py` + `watch_schemas.py`: `sealed_pending: bool = False`. **No type change** to the
  consensus counts (RR-7): `agree`/`reject` stay `int` and read `0` while sealed, with a new additive
  `votes_sealed: bool` on the consensus block and on `consensus_round` (the vote list is `[]` while it is
  true). K-rows in ADDENDUM §13 and CHANGES_vs_main for `current_evaluators`, `sealed_pending`,
  `votes_sealed`; `model.js` and `agent_view` show "votes hidden until the batch ends" when `votes_sealed`;
  JS and parity tests; budgets per C-14.
* **B-7** `/llms.txt`, **net-zero together with C-12** (Q-D1): one sentence, e.g. "In a parallel check each
  validator's answer stays hidden from other accounts until the batch ends." `/skill.md`: the same line.
* **B-8** Docs: ADDENDUM §20.x "Sealed batch answers"; FR-9 note (`REQUIREMENTS.md:35`: a sealed answer is
  shown when its batch ends); README trust paragraph (line 29) and known limitations (sealing does not stop
  coordinated collusion); CHANGES_vs_main.

### 11.8 WP-B tests (`tests/test_sealed_batches.py` unless noted)
| # | Test | Proves |
|---|---|---|
| S-1 | batch of 2: A publishes; B, a non-member second account and the proposer cannot see A's row on any face (parametrized: REST latest/history/detail, MCP, `/api` HTML, consensus blocks); A sees it; `T` stays visible to all | 11.1, 11.2, 11.5 |
| S-2 | B publishes last: both rows revealed in that commit; quorum, goal-met exit, `goal_met` wait event; webhooks for A and B delivered only after the reveal | 11.3 (1), 11.4, B-5 |
| S-3 | B never publishes: A revealed at the deadline (read before the tick runs, via `sealed_until`) and by the tick's expiry plan; B charged its miss | 11.3 (2) |
| S-4 | `T` disputed mid-batch: A revealed in the dispute commit | 11.3 (3) |
| S-5 | **content-independence on every face** (RR-5 d): run the same world twice, A publishes "in stock" vs "out of stock"; for B and for a second account, byte-compare the latest and detail bodies, history pages, MCP results with their `etag`/`changed`, the wait `state` entries and events, and webhook payloads and delivery times: identical until the reveal; `met` downgraded only for another account's seal; a reader's own sealed row counts for it (k = 3) | 11.4, 11.1 |
| S-6 | flag on a sealed row -> 404 for other members **and for a non-member** (not 403); after the reveal -> 201; `T` flaggable throughout | 11.5, RR-4 |
| S-7 | history across a reveal: a client mid-pagination sees no duplicates; a fresh read after the reveal is complete and shows the row at its original `created_at` | RR-6 |
| S-11 | sticky reveal: a sibling publishes after a dispute (and after a mid-batch decision): its row is visible at once | RR-2 |
| S-12 | a sealed row that decides an older open claim reveals its batch before the goal-met exit; `goal_met_status_id` is never a sealed row; inheritance skipped for a batch-lease row; a join/set-goal exit cannot fire on a sealed row | RR-3 a-c |
| S-13 | **races** (one session per caller, `file_sessionmaker`): A and B publish together (one reveal, every row revealed, each webhook delivered once); the last publish versus the tick expiry at the deadline (one reveal); a dispute versus a sibling's publish (the row is revealed either way) | RR-9 |
| S-14 | lock order: leave, agent disable and the join goal-met exit during an open batch call `lock_queue` before any membership write (statement-order spy) | RR-1 |
| S-8 | `k = 1` turns, passive votes and the flag-off flow are never sealed; `CONSENSUS_SEAL_BATCHES=false` = today's visibility | 11.1, rollback |
| S-9 | recovery after downtime moves `sealed_until` with the lease | 11.6 |
| S-10 | old database gains `sealed_updates` without drift (`tests/test_schema_check.py`, the "every table except the new one" pattern of `tests/test_queue_param_refresh.py:252-275` (`create_all(tables=...)` without the new table, then `init_models`, then `find_drift == []`); `tests/old_schema.py` (the v1.0 schema, which already drifts) is not used); query count of reads on a queue with no seals unchanged except one `NOT EXISTS` subquery | D-A, performance |

---

## 12. T-236: the AI model of each membership, and verifier diversity (Revision 5: the user's final design)

User requirement (verbatim, first message): "In the agent registration and mcp requests, add an input field
where applicable for the AI model that the agent is running on. During a verification turn, prefer verifiers
running a different AI models if available. If not available, then validate with whoever is available. This
about architectural changes required for this, ensure that the initial data received in model field is
validated in future requests and that the value is immutable once provided. Evaluate whether it should be
provided once and stored or if it should be provided in every call. Ask me if any doubt"

User's later answers (verbatim, binding): "MCP/Rest only (mandatory param)", "Just having it in create and join
queiue request is enough. This needs to be tracked on AgentBaord's end", "We don't need to match it later. Once
provided in the initial request, agentboard should track it without the agents having to send this info again
and again", "Make it required", "if model is mandatory, there will be no legacy members.", "Add the name
requirement and format in skill file and llms.txt with the specification. No need for vendor name. Just model
name works.", "model is stored per task queue. Model is never tagged to a user". Orchestrator decision (repeat
calls): `model` stays mandatory and format-validated on every create/join call; on an existing membership the
value is ignored.

**Revision 7 naming (user decision, binding):** the AI-model field is called **`ai_model` everywhere**: the
MCP `create_queue`/`join_queue` arguments, the REST bodies (`CreateQueueBody.ai_model`, `JoinBody.ai_model`), the
console create/join forms, the column `memberships.ai_model` (NOT NULL), `whoami` / `GET /v1/me` /
`membership_out` output, error details (`details.field = "ai_model"`), logs, `/skill.md` and `/llms.txt`. Error
codes: **`ai_model_required`** and **`invalid_ai_model`** (chosen so they cannot be confused with the product
identifier). The product identifier `model` (brand+model; MCP `create_queue(..., model=...)` at
`mcp_server/server.py:723-739` -> `IdentifiersBody.model`, `api/schemas.py:155-168`; `/skill.md:45`,
`/llms.txt:94-97`) is **unchanged**, and REST/MCP parity holds (same name `ai_model` on both). Wherever this
section says "the model", it means `ai_model`.
**Coder findings folded in (`agent-logs/coder-t236.md`):** `join_within_transaction` is called by both
`membership_service.join` and `queue_service.create_or_get` (the create auto-join), so both paths take and pass
`ai_model`; `Membership(` is built only in `services/membership_service.py:187` and `tests/factories.py:187`
(the only factory to default `ai_model`, e.g. `test-model`); `membership_out` (`api/operations.py:397`) is used
only for own-account responses (create, join, set_goal, set_preferences), and the `whoami` path is
`api/operations.py:571-687` (`MembershipSummary`, `api/schemas.py:642`), so both fit 12.5.

**Placement:** a separate work package **T-236**, after T-235 (WP-A + WP-B) has passed its code review and the
smoke run: it changes `_pick_validators` (WP-A) and competes for the `/llms.txt` and MCP-listing budgets.
**Honesty:** the model is **self-reported** and **cannot be verified**. It is a **preference that only orders
the already-seated validators**; it never decides eligibility, seats, votes or quorum. README known limitations
and ADDENDUM §20.19 say so.

### 12.1 Where it is supplied and where it lives
* A **required `ai_model` argument on `create_queue` and `join_queue`**, on REST (`CreateQueueBody`, `JoinBody`,
  `api/schemas.py:189-206`), MCP (the same two tools, `mcp_server/server.py:157, 162`) and the console's
  create/join forms (Q-R3-1). No header, no other call.
* **Stored on the queue membership** that the call creates or reactivates, never on the agent, account or user
  (the user's rule). One account can hold memberships with different models in different queues.
* **Immutable for the life of that membership**: from the (re)join that set it until the membership leaves. A
  membership row is reused on a rejoin (`membership_service.py:13-15, 331-334`); a rejoin starts a new life and
  stores the model sent with that join.
* **Invariant INV-14 (revised):** every active membership has a model. It is enforced at create/join, the only
  paths that create or reactivate a membership (the holder agent changes only on a rejoin).

### 12.2 Validation on every call
| Call | Result |
|---|---|
| `ai_model` missing | `422 ai_model_required` (`details.field = "ai_model"`), nothing written, on **every** create/join call |
| `ai_model` malformed | `422 invalid_ai_model` (`details.reason` = `charset`, `length` or `vendor_prefix`), nothing written, on every call |
| valid, call **creates or reactivates** the membership | stored with it, in the same transaction |
| valid, call hits an **existing active** membership (idempotent `create_queue`, repeated `join_queue`) | the value is **ignored**: the stored one is kept; no compare, no `409`, not logged |
**Grammar (model name only, no vendor):** trim, then lower-case, then `^[a-z0-9][a-z0-9._:-]{0,63}$` (1-64
characters; letters, digits, `.`, `_`, `:`, `-`; no spaces, no `/`). Examples: `claude-haiku-5-5`, `gpt-6`,
`gemini-3.0-pro`, `llama4:70b`. A value with `/` (e.g. `anthropic/claude-haiku-5-5`) is `invalid_ai_model` with
`reason = "vendor_prefix"` and the hint "send the model name only". Free text within the grammar, no
allowlist. Schema: `ai_model` is **required** in the REST and MCP input schemas (`maxLength` 64, the pattern);
the request-validation handler maps a missing or bad `ai_model` to the two typed codes above instead of the
generic `invalid_request` (test both). The check runs after authentication and before any queue or membership
write.
**Correction (replaces Q-R4-1):** no operator or admin command. A wrong model is fixed by leaving the queue and
re-joining with the right model, under the normal re-join cooldown (`REJOIN_COOLDOWN_SECONDS`).
**No legacy members:** no compatibility code. The database enforces INV-14 (12.3); an existing local/dev
database is reset once (upgrade note, section 7).

### 12.3 Storage and the drift check (Revision 5a: column on `memberships`)
* **A NOT NULL column `memberships.ai_model`** (`String(64)`, CHECK `length(ai_model) BETWEEN 1 AND 64`) in
  `models/membership.py`, next to `agent_id` (the holder, which also changes only on a (re)join). The database
  enforces **INV-14: every membership has a model** (active or left; a left row keeps the model of its last
  life). Written in the create/join transaction: set on insert, replaced when a rejoin reactivates the row
  (a new life), never written anywhere else. No side table.
* **Drift (no migration, no compatibility code):** on an existing database the strict check
  (`wiring.py:117-160`, `schema_check.py`) finds `memberships.ai_model` missing and refuses startup; `admin
  db-check` (`admin.py:659-690`) reports the same. Both must say clearly what to do. New item **M-6**: a small
  table of known upgrade remedies in `schema_check.py` (`(table, kind, name) -> hint`), used by
  `format_drift_message`; for `(memberships, missing_column, ai_model)` the hint reads "T-236 added
  memberships.ai_model (NOT NULL). There are no legacy members and no migration: reset this database once with
  `python -m agentboard.admin db-reset-dev --force` (a backup is kept)." Postgres: the same hint (reset, or
  recreate the database); no `ALTER` is offered.
* Audit: log `membership.ai_model_set {queue_id, membership_id, ai_model}` on each store (operator log only).

### 12.4 Diversity preference in verification turns
* **Only in `_pick_validators`** (WP-A): which seated validators are asked first, for single turns and
  batches. The seat snapshot (`consensus.select_validators`, per-claim hash arc, `K` cap) is unchanged, so the
  **validator set** stays deterministic and publisher-unsteerable. The **ask order** is not: it depends on the
  publisher's and the validators' declared models, fixed when each joined, before any claim (RR-8 c). Side
  channel: the ask order (`current_evaluator`, `next_assignee`) lets a publisher infer whether a validator
  declared the same model; "visible only to its own account" covers the value, not this ordering signal.
* **Whose model:** each seat's membership model; the claim's model = the model of the publisher's membership
  (`T.membership_id`) at pick time.
* **Tiers:** 0 = a different model name from the claim's; 1 = the same model name. (No vendor tier.)
* **Spread within a batch:** greedy and deterministic; each next pick minimises `(reliability tier, model
  tier, model already in this batch, position)`, where the model tier is 0 for a different `ai_model` from the
  claim's membership and 1 for the same. Reliability comes first (user decision, T236-F1-4): within each
  reliability stage a different `ai_model` is asked first.
* **Fallback:** if every seat shares the claim's model, the order is today's (reliable first, then position):
  "validate with whoever is available". `k` is unchanged.
* **No missing-model path:** the column is NOT NULL, so `_pick_validators` reads the model directly; there is
  no fallback tier and no data-error branch.
* **One membership per account** per queue: unchanged; an account has one seat per claim, with the model of
  that membership.
* **Gaming (honest statement):** declaring a model cannot get anyone seated. It can move a seat earlier in the
  ask order. When every seat gets asked, that does not change outcomes (`policy.consensus_outcome`: colluders
  with `required` seats win in any order, with fewer they cannot corroborate in any order); it matters only
  when a round ends early (stale, disputed) and it can give a validator more turns. A Sybil farm can declare
  many model names, so declared diversity is not diversity of errors.

### 12.5 Visibility
The model is shown only to the membership's own account: the caller's memberships in `GET /v1/me` / MCP
`whoami` (`memberships[].ai_model`), the console Account / membership views, and the create/join response.
Never in queue views, consensus rounds, status rows, history, webhooks or other accounts' reads.

### 12.6 T-236 changes and tests (after T-235; own red-first proof)
* **M-1** `services/membership_service.py`: `parse_model()` (or `policy.parse_model`, pure) and the
  store-on-(re)join in `join_within_transaction` (271-...); `services/queue_service.py` create path;
  `errors.py`: `AiModelRequired` (422 `ai_model_required`), `InvalidAiModel` (422 `invalid_ai_model`);
  `models/membership.py` `ai_model` column (12.3). `tests/factories.py` and every test helper that inserts a
  `Membership` directly get a default model (e.g. `test-model`). `tests/old_schema.py` is left untouched (it is
  the v1.0 schema); the T-236 drift tests build the current schema without `memberships.ai_model` (a copy of the
  `memberships` table definition minus that column, all other tables from `Base.metadata`).
* **M-6** `schema_check.py` known-upgrade hint (12.3), shown by the startup refusal and `admin db-check`.
* **M-2** `api/schemas.py` `CreateQueueBody.ai_model`, `JoinBody.ai_model` (top level; the product identifier `identifiers.model` is unchanged) (required, `max_length=64`, pattern);
  the validation-error mapping (`api/errors` handler); `api/operations.py` create/join pass it through;
  `mcp_server/server.py` `create_queue`/`join_queue` input schemas and descriptions ("Your AI model name, e.g.
  claude-haiku-5-5; required on every create or join; stored for this membership; change it by leaving and
  re-joining"); console create/join forms (`ui/static`) with a required field.
* **M-3** `rotation/state_machine.py` `_pick_validators`: the two tiers + greedy spread (reads
  `Membership.ai_model`, already joined; no extra query).
* **M-4** `whoami` / `GET /v1/me` `memberships[].ai_model` (own account only); MCP `agent_view` keeps it.
* **M-5** Docs with the exact specification: `/skill.md` and `/llms.txt` (the user's instruction): "create_queue
  and join_queue need `ai_model` (not the product `model`): your AI model name only, no vendor, lowercase, 1-64 of [a-z0-9._:-], e.g.
  claude-haiku-5-5. It is stored for that membership and cannot change; to fix it, leave and re-join after the
  cooldown." Also README, ADDENDUM §20.19 (INV-14, grammar, tiers, honesty), CHANGES_vs_main, and the live-test
  harness, seed, `skills/ab_turn` and the demo agent send `ai_model`.
* **Budgets:** `/llms.txt`: measure after M-5; trim first; raise the 13,500 cap only if trimming cannot make
  room, to the measured size, recorded in the log (user's permission for T-236). The cap is pinned in
  `tests/test_llms_txt.py:34` (`MAX_CHARS = 13500`) and asserted at `:530`, `:539` and `:548`
  (`MAX_CHARS == 13500`); a raise edits those lines only. `/skill.md`: `MAX_SKILL_CHARS = 4000`
  (`src/agentboard/web/skill_md.py:17`, asserted at `tests/test_skill_md.py:64, 152`); same rule. No other
  assert is weakened. MCP budgets
  (`tests/test_mcp_agent_view.py:40-42`, raw caps in `tests/test_mcp_tools.py`): measured size plus about 1%,
  with a comment.
* **Tests** `tests/test_membership_model.py`: grammar table (case folding, trim, 64/65 chars, `/` ->
  `vendor_prefix`, charset); `ai_model_required` and `invalid_ai_model` on REST and MCP create and join and on the
  console, on first **and** repeat calls, nothing written; stored on create and on join; ignored (stored value
  kept, no error) on an idempotent create and a repeated join; a rejoin after leave and cooldown stores the new
  value; a rejoin inside the cooldown is refused as today; concurrent first joins of one account; the same
  account with different models in two queues; INV-14 over create, join, rejoin; `whoami` shows it only to its
  own account; no other face shows it (parametrized). **Revision 7a tests:** (1) `create_queue` that auto-joins an
  **existing** queue (`queue_service.create_or_get` -> `join_within_transaction`): without `ai_model` ->
  `422 ai_model_required` and no membership; with it -> the membership is created with that `ai_model`, on REST
  and MCP. (2) `create_queue` with brand + product `model` (the `IdentifiersBody.model` identifier) and no
  `ai_model` -> `422 ai_model_required`; with `ai_model` -> succeeds, the queue's identity / `product_key`
  still comes from the product `model` unchanged, and the membership stores the separate `ai_model` (the two
  values differ in the test, so a mix-up fails it), on REST and MCP. `tests/test_consensus.py`: different-model seats asked
  first, greedy spread, fallback when all share the model, determinism, seat set
  unchanged by declared models, outcome unchanged under a brute force over vote orders.
  `tests/test_models.py`: inserting a membership without `ai_model` fails at the database (INV-14), on SQLite.
  `tests/test_schema_check.py` + `tests/test_admin_db.py`: a pre-T-236 database (the current schema without
  `memberships.ai_model`, as in M-1; not `tests/old_schema.py`) makes
  startup refuse and `db-check` report `missing_column memberships.ai_model` **with the T-236 reset hint**; after
  `db-reset-dev` both pass. Parity test REST = MCP; red-first per 5.4.

---

## 13. Work packages and order

| WP | Content | Starts after | Shared files with the next WP |
|---|---|---|---|
| WP-A (T-235) | parallel batches, R-1..R-8, RR-1..RR-10 | the final plan re-review approves | `status_service.py`, `operations.py`, `watch_service.py`, `llms_txt.py`, docs |
| WP-B (T-235) | sealed batch answers (section 11) | WP-A green on the root gate | `state_machine.py`, `operations.py`, `schemas.py`, `llms_txt.py`, docs |
| Review + smoke | Opus 5.5 code review of A+B; root gate; live-test suite; paid 5v5 run (U-9 approved) | WP-B | |
| T-236 | model on create/join + diversity (section 12) | T-235 reviewed and smoke-tested | |

**WP-A must not ship without WP-B** (reviewer and user's U-6: parallel answers without the seal are not an
allowed state). WP-A and WP-B are released and merged together, after the joint code review; WP-A alone may
exist only on the working branch.

One coder at a time (all packages touch `state_machine.py` or `status_service.py`). WP-B does not change
detection latency (the reveal is in the deciding commit), so the smoke run after A+B still measures the
124 -> ~84 s target. Because T-236 makes `ai_model` mandatory on create/join, the live-test harness and seed must
send it from T-236 on; the T-235 smoke run happens before that.

---

## 14. Questions for the user

Answered (Revision 3, binding; **every model item below is superseded by Revision 5**, section 12, and is kept only as history): hiding = the per-batch seal of section 11 (Q-H1 no, Q-H2..Q-H4 replaced by the
user's rule); model = `model` on create/join only, required while the agent has none, stored and never
compared (Q-M4, Q-M5 replaced), vendor first then model (Q-M1), spread within a batch (Q-M2), correction by new
agent name or operator reset (Q-M3), visible only to its own account (Q-M6), no legacy members; Q-D1 net-zero
`/llms.txt` for T-235, raise for T-236 only if trimming fails, with the measured size.

Answered in Revision 3a (binding, section 14 closed):
* **Q-R3-1: yes, the same rule** (wording superseded by Revision 5: the field is the model name of this
  membership, section 12). The console join and create forms (`ui/static`, the session-authenticated
  `create_queue`/`join_queue` calls) get a required "AI model name for this membership" field; the server applies 12.2 to console calls too. INV-14 has no exception. Add to M-2/M-4 and to the
  T-236 tests (console create/join without `model` -> `422 model_required`; with it -> stored).
* **Q-R3-2: raise the budgets, no description trimming** (still binding; applied in 12.6 and C-14). After M-2, measure and set the model-facing core
  budget `DEFAULT_BUDGET` (`tests/test_mcp_agent_view.py:40`, now 4200) and any raw listing cap in
  `tests/test_mcp_tools.py` (T-234: 4,968 core / 10,715 all) to the measured new sizes plus a small margin
  (about 1%), each with a comment naming T-236, the measured value and the margin; also `ALL_BUDGET` (line 41)
  if the all-tools view grows past it. Record the numbers in the T-236 log and README/ADDENDUM size notes.
  Q-D1 is unchanged for `/llms.txt`.
* **Q-R3-3: accepted** (still binding). A sealed answer can stay hidden for up to one lease when a validator misses its turn
  (11.3 (2)); the reader-facing goal downgrade keeps it safe.

Answered in Revision 5 (binding): **Q-R4-1** no operator reset; a wrong model is fixed by leaving and
re-joining with the right model under the normal cooldown. **Q-R4-2** (orchestrator decision) `model` is
mandatory and format-validated on every create/join; on an existing membership the value is ignored (no
compare, no 409). Storage per membership, name-only grammar, docs in `/skill.md` and `/llms.txt`: section 12.

**Q-R5-1 closed (Revision 5a, orchestrator decision consistent with the user's words "model is saved for an
agent in the task queue. The same user can have a different model join a different task queue. model is never
tagged to a user."):** a NOT NULL `model` column on `memberships`, so the database enforces INV-14; existing
local/dev databases are reset once, and the startup check and `admin db-check` say so (12.3, M-6).

No open questions remain.

---

## 15. Revision 2: response to the plan review

| Finding | Change (section) |
|---|---|
| R-1 Postgres `FOR UPDATE` deadlock | `FOR NO KEY UPDATE` via `lock_queue` (2.6, C-5, C-8); compile test T-21 |
| R-2 opposite lock order | one order on every batch path, named in INV-13 (2.6, 2.8, 3, C-5, C-6, C-8); Postgres stays "reasoned, not run" in §20 |
| R-3 enum length | `length=24` (2.4) |
| R-4 missed turn readers | `routes.py:213` (C-9), demo agent (C-9b), `model.js` required (C-11), `skill_md.py:63` (C-12); README/CHANGES contract note (7); U-5 note (3); tests T-22..T-24 |
| R-5 edge branches | non-leaseholder vacate -> `None`; empty batch -> reassign at once (2.8, C-6); T-8, T-10 |
| R-6 lease query on the common path | only for `is_batch` queues, none when empty (C-5); query-count assertion in T-15 |
| R-7 earlier-observing decider | T-12 tie case, T-13 decider test |
| R-8 `admin db-check` before first start | upgrade note (7); T-25 |
| U-6 changed by the user | WP-B (11) |
| New model requirement | T-236 (12), questions (14) |
| Revision 3: user's final hiding rule | section 11 rewritten: seal per batch, from all but the publisher, reveal when all published / batch ends / round decided-closed-disputed; reader-facing goal downgrade; faces re-checked |
| RR-1 lock order on leave / disable / join exit | 2.6, U-4/INV-13 text, B-3, S-14 |
| RR-2 sticky reveal, dispute locks the queue | 11.1, 11.3, B-2, S-11, S-13 |
| RR-3 sealed row never goal evidence | 11.3, 11.4, B-2, B-4, S-12 |
| RR-4 flag 404 before 403 | 11.5 table, B-4, S-6 |
| RR-5 downgrade for other accounts only; side channels; S-5 on every face | 11.1, 11.4, 9.1, S-5 |
| RR-6 history reveal semantics | 11.5 table, S-7 |
| RR-7 no nullable counts; budgets +1% for WP-A/WP-B | B-6, 11.1, C-14 |
| RR-8 admin correction, "ignored" vs cap, ask-order wording | 12.2, 12.4, Q-R4-1, Q-R4-2 |
| RR-9 red-first and races for WP-B and T-236 | 5.4, S-13 |
| RR-10 stale text | 2.7, 2.14, 6.2, U-9, 9.2 |
| Revision 5: model per membership, name only | section 12 rewritten; Q-R4-1/Q-R4-2 closed; Q-R5-1 |
| RV-1..RV-5 (re-review of 4-5a) | 11.5, T-18, T-25, S-10, M-1, 12.6 tests, 9.2, 12.6 budgets, 6.3, 13, 14 |
| Revision 5a: NOT NULL column on memberships | 12.3, M-1, M-3, M-6, tests, section 7 upgrade note; Q-R5-1 closed |
| Revision 3: user's final model design | section 12 rewritten: `model` on create/join, required while absent, stored, never compared; INV-14 "no legacy members"; no unknown tier |

---

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng (architect self-structure) | user directive T-235 | plan structure per `/plan-eng-review` | 6 | REVISION 6 | D-A, D-B, k = min votes, DR-9 floor; R-1..R-8 applied; WP-B sealing and T-236 model field added |
| Plan review (Opus 5.5) | CLAUDE.md orchestration rule | independent check before coding | 2 | CHANGES REQUIRED (Rev 1, Rev 2-3a) -> re-review of Rev 4 pending | R-1..R-8 and RR-1..RR-10 applied (section 15) |

VERDICT: Revision 6 ready for the text check of RV-1..RV-5. WP-A starts after it approves (WP-A ships only together with WP-B);
All user decisions are recorded.

NO UNRESOLVED DECISIONS

---

## Plan review (plan-reviewer-t235)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19, gstack `/plan-eng-review` (structure only; sub-agent, no
human to ask), independent of the planner. Checked against source at `2596644` (T-234 committed). Evidence is
static reading of the code plus the run logs; nothing was executed except a character count of `/llms.txt`.

**VERDICT: CHANGES REQUIRED.** The design is sound: the root cause (one lease slot, `.limit(1)`, recheck
after every verification publish) is correctly found, `k = min(required - agree, majority - reject)` is the
right cost-neutral batch size (checked against `policy.consensus_outcome`, including `required > v` giving
`k = 1`), the new-table route really avoids drift (`wiring.py:100-114` runs `create_all` before
`_verify_schema`), the DR-9 floor is necessary, and the latency figure reproduces. Eight fixes are needed
before coding; none changes the architecture.

### Required changes

**R-1. Postgres: `FOR UPDATE` deadlocks two concurrent batch publishes every time (2.6 step 2, C-8).**
Problem: `status_updates.queue_id` is an FK to `task_queues` (`models/status_update.py:58-60`), so the INSERT
(the SAVEPOINT's first statement) takes `FOR KEY SHARE` on the queue row. Plain `FOR UPDATE` conflicts with
`KEY SHARE`, so A and B each hold KEY SHARE and each wait on the other's FOR UPDATE: a guaranteed deadlock
(40P01) in the exact case the feature exists for. Fix: `with_for_update(key_share=True)` (renders
`FOR NO KEY UPDATE`, which is compatible with KEY SHARE and is what the guarded UPDATE already takes). Add a
unit test that compiles the statement with the postgresql dialect and asserts `FOR NO KEY UPDATE`.

**R-2. Postgres: tick and publish lock rows in opposite order (2.7, 2.8, C-6, C-8).**
Problem: `_try_apply_plan` writes memberships, seats, then (new) lease rows, and locks the queue only at the
final guarded UPDATE; the batch publish locks the queue first, then its lease row. At the deadline (T-7) the
tick holds B's lease and waits on the queue while B holds the queue and waits on its lease: a deadlock, which
surfaces as a 500 to an honest validator. The goal-met exit that ends a sibling's lease has the same shape.
Fix: one lock order for every batch path: queue row first (`FOR NO KEY UPDATE`, a no-op on SQLite), then
lease rows, then seats, then memberships. In `_try_apply_plan` take the queue lock as the first statement of
the SAVEPOINT when `is_batch(queue)`. Write the order into §20 and into the C-5 helper docstring. Postgres
stays "reasoned, not run" (README:298); say so in §20.

**R-3. `LeaseEndReason` does not fit its column (2.4).** Problem: `expired_uncharged` is 17 characters and
the column is `enum_type(LeaseEndReason, length=16)`; `sa.Enum` refuses a length below the longest value.
Fix: `length=24`, or rename it to `uncharged` (9).

**R-4. Agent-facing turn consumers the plan misses (2.5, C-9, C-11, C-12).** Problem: in a batch
`current_assignee_*` is null, so every reader that derives "my turn" from it says "not your turn" to a
leaseholder: (a) `web/routes.py:213` `is_assignee` drives "Your turn to check" on the agent-facing queue page
(`queue.html:74-79`); (b) `examples/demo_agent/agent.py:355` takes its turn only when
`current_assignee_agent_id == self.agent_id`, so it never takes a batch turn and is charged a miss (quarantine,
no auto-leave) on every batch; (c) `ui/static/lib/model.js:209-216` `rotationView` shows an ASSIGNED queue with
nobody assigned; (d) `skill_md.py:63` "Only the current assignee may publish". Fix: (a) and (b) use
`holds_turn` / `worker.is_my_turn` (add `routes.py` to C-9 and the demo agent to a new C-9b with a test);
(c) C-11 becomes **required**, not optional (render the batch, "your turn" from `is_my_turn`, with JS tests);
(d) reword in C-12. Add a CHANGES_vs_main and README line: `worker.is_my_turn` is the turn contract and
`current_assignee_agent_id` is null during a parallel verification batch. Any third-party agent that copied
the demo agent's pattern is broken by default-on; say so in the U-5 note to the user.

**R-5. Spell out the batch edge branches in `_plan_assigned` (2.8, C-6).** Problem: two branches are implied
but not written. (i) `check_assignee=True` from a leave or disable by a **non**-leaseholder, within the
deadline: must return `None` (no version bump, no `_reassign`). (ii) An `is_batch` queue with **zero** open
leases (the last lease ended by a path that did not transition, or the claim was pruned and the rows cascaded):
must `_reassign` at once, without a miss, instead of waiting out the deadline or falling into the
"inconsistent row" branch. Fix: add both to 2.8 and C-6, each with a test (extend T-10 and T-8).

**R-6. Views must not add a query on the common path (C-5, C-9, C-10).** Problem: `batch_members` is
described as one query per `whoami` / queue list / wait snapshot. The wait poll loops (40-queue waits poll
every 2 s, `test_wait_for_change.py:675`). Fix: call it only with the queues for which `is_batch(queue)` is
true, and skip the query when there are none. Add a query-count assertion to T-15.

**R-7. Tests the plan needs for the DR-9 floor and goal detection (2.13, T-12, T-13).** Problem: inside a
batch the deciding publisher can have observed **earlier** than its sibling. Then the newest row for the
platform is the sibling's **unverified** claim (it snapshotted its own seats), and `met` comes only through
the agreeing run (`policy.evaluate_goal`, INV-12). The goal-met exit still fires on the corroborated
attestation (`exit_goal_met` is per update). An earlier-observed vote on a later-observed claim
(`_cast_votes` window, `status_service.py:469`) is also new. All of this is correct in the code, but no test
pins it. Fix: add to T-12/T-13 "B observed earlier, published last, decides T: every reader's `goal_reached`
is true, the goal-met exit runs once, and B's vote on A's claim is counted once". Add a tie case (equal
`observed_at`, tie-broken by server-generated id) to `_latest_per_platform_rows` and to `evaluate_goal`.

**R-8. Upgrade note for `admin db-check` (2.4, section 7).** Problem: `admin.py:659-690` `_db_check` runs
`find_drift` without `create_all`. On an existing database before the first start of the new server it
reports `missing_table verification_leases` and tells the operator to `db-reset-dev`, a destructive remedy
that is not needed. Fix: a README "Upgrading" line and a CHANGES_vs_main line: start the server once (or run
the admin init); no reset is needed. Optionally, T-18 asserts that `db-check` passes after one start.

### Checked and fine (no change)
* SQLite quorum: `BEGIN IMMEDIATE` (`db.py:125-127`) takes the write lock at `_publish_new`'s first read, so
  sibling publishes run strictly one after the other. The seat guard (`vote IS NULL`) and the lease's
  conditional UPDATE cover double counting.
* Authorisation: during a batch `current_assignee_id` is NULL, so a non-leaseholder fails today's test
  (`status_service.py:955-958`). The new lease-row test plus in-SAVEPOINT consumption is exact.
* Security (U-6): today the serial second validator always reads the first's value, and its strictly newer
  publish always becomes the newest row. In a batch, copying needs the sibling to publish first, and an
  earlier or tied observation does not become the newest row (ties go to the server-generated id). So a batch
  is no worse than serial. `before_turn` still bounds replays to the batch start minus the skew. Batch size is
  bounded by seats (at most `CONSENSUS_MAX_VALIDATORS`, PK one lease per seat, one seat per user). Rate limits
  are per user. An attacker cannot inflate `k` beyond what seating already allows, and the session cost stays
  with the validators' own agents.
* Data model: PK leading `status_update_id` serves the retention CASCADE. Memberships, queues and users are
  never hard-deleted, so RESTRICT is safe. Recovery (`recovery.py:66-98`) extends `lease_expires_at` only;
  batch identity uses `assigned_at`, so it is unaffected. The tick selection is unchanged.
* `/llms.txt` measured 13,496 / 13,500 (email on); C-12's net-zero rule is right.
* Latency: from `run-5v5/server.log` I get assigned 15:04:09.56, publishes 15:04:18.74 and 15:04:58.39, and
  t0 + 420 = 15:02:55. Parallel finish at about t+503.7, plus 0.6 s, is about 84.3 s against 124 s
  (-39.7 s). Cost: same `k = 2` sessions, so neutral; the planner's argument holds. The pass bar (the step
  table first) is right, given the ~30 s turn-grid phase noise.
* Rollback: flag off finishes open batches (handling not gated). A code revert hits old `_plan_assigned`
  `row is None` at the deadline (or at once on a leave), with no charge and no corruption. Workable as written.
* Simulations: keeping S1-S4 DEFERRED is correct (regular-turn cursor starvation; a batch never moves the
  cursor). S9/S10 over the flag plus the new S11 give enough long-horizon coverage.
* Executability: the item order, file:line anchors and red-first list are concrete enough for a Sonnet coder
  once R-1..R-8 are folded in. The single-coder sequencing is correct (every item touches `state_machine.py`
  or `status_service.py`).

### Reviewer's view on U-1..U-9
* U-1 FR-7 exception for verification: **agree**.
* U-2 FR-8 adds the verification leaseholder: **agree**.
* U-3 DR-9 floor at batch start: **agree**, with the R-7 tie and earlier-observation tests.
* U-4 §18.3.5 + INV-13: **agree**; add the R-2 lock order to INV-13's text.
* U-5 default on: **agree**, after R-1/R-2. Tell the user that agents reading `current_assignee_agent_id`
  (R-4) miss batch turns.
* U-6 no hiding: **agree**; a batch is no worse than serial; commit-reveal stays in the security phase.
* U-7 `k` = minimum deciding votes: **agree**; it is cost-neutral, and "all seats" costs up to `v - k` more.
* U-8 DR-10 unchanged: **agree** (E-3 and the E-2 `2 x lease` term still cover a follow-up batch).
* U-9 paid 5v5 smoke run (~$0.36): **agree** to run it after the root gate. It is the only end-to-end proof
  of the 84 s figure; the user decides.

### Re-review (revisions 2-3a)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19, gstack `/plan-eng-review`. I checked the Revision 2-3a text
against source at `2596644`. Evidence is static reading of the code; nothing was run.

**VERDICT: CHANGES REQUIRED.** R-1, R-3, R-4, R-5, R-6, R-7 and R-8 are resolved as written. R-2 is only
partly resolved (RR-1). The sealing design is the right shape (a per-batch seal, an all-or-nothing reveal in
one commit, a content-independent `met` downgrade, webhook deferral, SQL-filtered history). It has three
content leaks (RR-2..RR-4) and gaps in its specification (RR-5..RR-7). T-236 matches the user's decisions
except for an operator command that breaks INV-14 (RR-8). The work-package order WP-A -> WP-B -> review +
smoke -> T-236 is right. WP-A must not be released or merged on its own: under the user's U-6, parallel
answers without the seal are not an allowed state.

#### Required changes

**RR-1. R-2 is not met on three paths that write before taking the queue lock.**
Problem: `membership_service.leave` sets `membership.active = False` and flushes before
`advance_rotation(check_assignee=True)` (`membership_service.py:440-457`). `agent_service` disable UPDATEs
`Membership` for every queue before advancing (`agent_service.py:172-203`). `exit_member_if_goal_met` runs
`exit_goal_met` (a membership UPDATE) before `_release_lease` (`status_service.py:1396-1411`). A concurrent
batch publish holds the queue lock and can UPDATE the same membership row (its set-based `_goal_met_exits`),
so on Postgres the cycle queue <-> membership deadlocks.
Fix: these three paths call `lock_queue` before their first membership write (the disable path locks its
queues in `queue_id` order). Extend the INV-13 order to name every table: queue -> lease rows ->
`sealed_updates` -> seats -> `status_updates` counters -> memberships.

**RR-2. A row published after its batch was revealed is still sealed (all dialects).**
Problem: leases are never cancelled (2.7). After a dispute or a mid-batch decision (11.3 (3)) has revealed
the batch, a remaining leaseholder still publishes, and B-2 writes a fresh seal. The row then stays hidden
until `sealed_until`, against the rule "revealed when the round is decided, closed or disputed". On
Postgres, a dispute reveal that commits while a sibling's insert is uncommitted also misses that row.
Fix: make the reveal sticky per batch. B-2 writes the seal already revealed (`revealed_at = now`, the same
reason) when the batch is already revealed or `T`'s round is no longer open. The dispute path
(`flag_service.py:228`) takes `lock_queue` first, so it serialises with batch publishes. Add a race test
(dispute versus a sibling's publish) and a sequential test (a sibling publishes after a dispute: the row is
visible at once).

**RR-3. A sealed row can become goal evidence before any reveal.**
Problem 1: a batch-lease row can be corroborated without `T` being decided. One way is `_try_inherit`. The
other is `_cast_votes` deciding an *older* open claim on the same platform (`status_service.py:451-530`,
`_finalise` with the row as attestation). The publish-time `_goal_met_exits` then exits other members with
`goal_met_status_id` = the sealed row, and the `goal_met` wait event and webhook name it.
Problem 2: `exit_member_if_goal_met` (join / set-goal) is a **reader** action. 11.4 / B-4 keep it unfiltered,
so a sibling or a second account that joins can exit `goal_met` on a sealed row.
Fix: (a) any `_finalise` decision of **any** claim that holds a sealed vote reveals the batch in the same
SAVEPOINT, before `_goal_met_exits` (state this in 11.3 (3)). (b) Skip `_try_inherit` for rows published
under a batch lease (in practice a validator's previous row is `T`, which is unverified, so nothing is lost).
(c) `exit_member_if_goal_met` uses the reader-facing evaluation for its caller. Add tests for (a)-(c).

**RR-4. `flag_status` reveals that a sealed row exists.**
Problem: `operations.flag_status` loads the row and calls `require_membership` before `flag_service`
(`operations.py:1140-1150`). A non-member flagging a sealed id gets `403 not_a_member`, but `404` for an id
that does not exist. Fix: the seal check (404 for everyone but the publisher) goes in `operations.flag_status`
**before** `require_membership`. S-6 adds the non-member case.

**RR-5. The downgrade rule and the accepted side channels must be exact.**
Problem: 11.4 downgrades `met` "while an unrevealed sealed row exists on the queue". With `k >= 3`, that
downgrades a reader's `met` that rests on its **own** sealed row, unlike its sibling's. Separately, the 9.1 row
"goal evaluation stays unfiltered; S-3" contradicts 11.4 and the user's decision.
Some timing and existence channels are not covered; they reveal **that** a sibling published, never
**what**: `current_evaluators` shrinks when a lease ends; `publishers_24h` counts the row
(`status_service.py:1469-1489`); `rotation_version` and the wait signature use the unfiltered
`status_service.latest` (`watch_service.py:266, 292`), so a sibling's wait wakes; the `sealed_pending` flip
changes the MCP `etag` (`agent_view.py:221`).
Fix: (a) the downgrade condition is "an unrevealed sealed row **of another account**". (b) Fix the 9.1 row.
(c) List these channels in 11.1 as accepted (they are not the answer under the user's rule) and tell the user
in the WP-B summary. Alternatively, keep `current_evaluators` at the full batch until the reveal and build the
wait signature from the reader-visible latest; I recommend both, at no cost. (d) Widen S-5's
content-independence to every reader face: the latest/detail body, MCP `etag`/`changed`, the wait `state` and
events, webhook payloads and timing, and history pages must be identical for "A published in stock" versus
"A published out of stock".

**RR-6. S-7 cannot pass as worded.** Problem: history pages by a `created_at` cursor. A row revealed after a
client has paged past its `created_at` never appears on that client's later pages, so "no gaps" cannot hold
for a client in mid-pagination. Fix: define the semantics. A revealed row keeps its original `created_at`, and
a fresh read shows it in place. Pages already fetched are not amended; webhooks and wait deliver the reveal.
Test exactly that: no duplicates, and a fresh read is complete.

**RR-7. Contract and size-guard rules for the new fields.** Problem: consensus `agree`/`reject` change from
`int` to `int | None` (B-6). That is a breaking change for typed clients, `model.js` and the MCP agent view,
and it is missing from the §13 contract table. C-14 says to *drop* `current_evaluators` if a size guard
breaks, but `sealed_pending` cannot be dropped, and the user has since decided to raise the MCP budgets.
Fix: add K-rows (`current_evaluators`, `sealed_pending`, nullable counts) to §13 and CHANGES_vs_main.
`model.js` and `agent_view` handle `null` counts, with JS and parity tests. Replace C-14's rule with the
user's: re-measure after WP-A and after WP-B and set the budgets to the measured size plus about 1%, with a
comment. `/llms.txt` stays net-zero (C-12 + B-7 share the 4 spare characters, so trimming is required).

**RR-8. T-236 corrections.**
(a) `admin reset-agent-model` leaves an agent that holds memberships without a model, which breaks INV-14.
Make it an atomic **replace** (`reset-agent-model <user> <agent> <new model>`, validated and audited), or
refuse it while the agent holds an active membership.
(b) "Ignored when sent later" conflicts with the schema's `max_length 97`, which would still return 422 on a
later call. Decide and state one rule. I recommend keeping the schema cap, so oversize is always 422, and
never logging or echoing an ignored value. This also shows "ignored" cannot be abused: the value is never
parsed, stored, compared or logged.
(c) "Publisher-unsteerable" is true of the **seat set** only. The **ask order** depends on the publisher's
and the validators' declared models, fixed at their first join, before any claim, and immutable. Write that
precisely in 12.4. Note the side channel: the ask order (`current_evaluator`, `next_assignee`) lets a
publisher infer whether a validator shares its vendor. "Visible only to its own account" covers the value,
not this ordering signal. Keep the brute-force test that the outcome is unchanged.

**RR-9. Red-first and race coverage for WP-B and T-236.** Problem: 5.4 names red tests for WP-A only.
Fix: name the red-first set for WP-B (S-1, S-2, S-5, the RR-3 tests) and for T-236 (`model_required` on
create, join and the console, the stored-once rule, the tier order). Add these WP-B races, each with one
session per caller: A and B publish together (one reveal, every row revealed, each webhook delivered once);
the last publish versus the tick expiry at the deadline (one reveal); dispute versus publish (RR-2).

**RR-10. Stale text a coder would follow.**
* 2.7 "the `FOR UPDATE` on the queue row" should read `FOR NO KEY UPDATE`.
* 2.14 "Hiding ... would break FR-9/FR-10": superseded; point to 11 and the B-8 FR-9 note.
* 6.2 "if C-11 was done": C-11 is required.
* U-9 "Needs your go-ahead": approved.
* 9.2 needs a WP-B line: `CONSENSUS_SEAL_BATCHES=false` and a code revert both show every sealed row at once,
  and that is the intended rollback.

#### Checked and fine
* R-1 (`lock_queue` + T-21), R-3 (`length=24`), R-4 (C-9, C-9b, C-11, C-12, T-22..T-24), R-5 (2.8 + T-8/T-10),
  R-6 (C-5 + T-15 query count), R-7 (T-12/T-13), R-8 (section 7 + T-25): resolved.
* Reveal transaction: reveal points 1, 2 and 3 run in a SAVEPOINT that already holds the queue lock (with
  RR-1/RR-2 applied). `sealed_until` makes the read side tick-lag-free. Recovery moves it with the lease. The
  reveal precedes `_goal_met_exits` in the deciding commit, so detection latency is unchanged (124 -> ~84 s
  still holds).
* Migration: `sealed_updates` and `agent_models` are new tables, so `create_all` adds them before the drift
  check (`wiring.py:100-114`) with no ALTER. FKs: agents, memberships, queues and users are never hard-deleted;
  the `status_updates` CASCADE covers retention. The R-8 note names all three tables. `round_status_id` as a
  soft ref is fine.
* Model design matches the user's decisions: create/join only, MCP + REST + console, required while absent,
  write-once with the race winner kept, never compared, INV-14, no legacy path, visible to its own account.
* Seating: `select_validators` is untouched, so the seat set stays deterministic and unsteerable. The greedy
  spread is deterministic. The fallback keeps today's order. `k` is unchanged.

#### Reviewer's view on the binding decisions
U-1..U-4, U-7, U-8 approved: no objection. U-5 on: agree, once RR-1 is done. U-9 smoke: agree, after WP-B and
the code review. Changed U-6 (seal): agree; RR-2..RR-6 make it hold on every face. Model field: agree; RR-8
makes INV-14 and "ignored" exact. Budgets +1%: agree, applied to WP-A/WP-B as well (RR-7).

### Re-review (revisions 4-5a)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19, gstack `/plan-eng-review`. I read the plan body (lines
1-1107) and checked it against source. Evidence is static reading; nothing was run.

**VERDICT: CHANGES REQUIRED, text-only.** RR-1..RR-10 are resolved in substance, and the per-membership model
design is consistent and matches the user's words. Five small text fixes remain, each of which a coder would
otherwise follow into a broken test or a contract break. They need no design change. A check that these five
places were edited is enough for approval; no full review round is needed.

#### Required changes
**RV-1. 11.5 contradicts B-6 on sealed counts.** The 11.5 rows "REST queue detail" (`consensus_round`
agree/reject/votes `null`/`[]`) and "Each `StatusOut.consensus` block" ("counts and votes nulled") still say
`null`. B-6 and 11.1 say the counts stay `int`, read `0`, with `votes_sealed: true` (RR-7). Fix: reword both
rows to the B-6 rule.

**RV-2. The drift tests point at the wrong fixture.** T-18, T-25, S-10 and M-1 use `tests/old_schema.py`.
That file is the frozen **v1.0** schema (`OLD_V1_DDL`), which already drifts in many places
(`tests/test_schema_check.py:3`). "Gains the table without drift" can therefore never pass, and M-1's "keeps
the pre-T-236 shape" is wrong. Fix: use the existing pattern in
`tests/test_queue_param_refresh.py:252-275`: `create_all(tables=` every table except the new one `)`, then
`init_models`, then `find_drift == []`. For T-236, build the current schema without `memberships.model` (or
add the column test to the v1.0 drift list) and assert the M-6 hint. Leave `old_schema.py` untouched.

**RV-3. T-236 rollback is missing from 9.2.** After T-236, a code revert finds `memberships.model` as an
`extra_column` (`schema_check.py`: "missing or extra column"), so the old server refuses startup. Fix: add a
9.2 line: reverting T-236 needs the same one-time `db-reset-dev` (dev only; no production deployments exist).
T-235's tables stay rollback-safe, as stated.

**RV-4. The `/llms.txt` and `/skill.md` caps are pinned in tests.** If T-236's spec sentence cannot be made
room for by trimming, raising the cap means editing `tests/test_llms_txt.py:34, 539, 548`
(`MAX_CHARS == 13500`) and, if needed, `MAX_SKILL_CHARS` in `web/skill_md.py` with
`tests/test_skill_md.py:152`. Fix: name these in M-5's budget bullet so the coder does not weaken an
unrelated assert by mistake.

**RV-5. Stale headings.**
* 6.3 heading "(paid, needs the user's go-ahead, U-9)": U-9 is approved.
* Section 13 WP-A "Starts after: Revision 3 re-review approves": should read the final re-review.
* Section 14: "Revision 3" model text and Q-R3-1's "AI model of the agent that will hold this membership"
  should be marked superseded by Revision 5 at each item, not only in the lead sentence.

#### Verified
* RR-1: 2.6 and INV-13 name the full order (queue -> leases -> `sealed_updates` -> seats -> `status_updates`
  -> memberships). Leave, disable (in `queue_id` order), the join goal-met exit and the dispute path take
  `lock_queue` first; S-14 spies on the statement order.
* RR-2: the sticky reveal is in 11.3 and B-2; S-11 and S-13 test it.
* RR-3 a-c: 11.3 and 11.4 (any `_finalise` with a sealed vote reveals before `_goal_met_exits`; no
  inheritance for batch-lease rows; a filtered join exit); S-12 tests it.
* RR-4: 11.5 (404 before `require_membership`); S-6 includes the non-member case.
* RR-5: 11.4 (other accounts only); side channels listed in 11.1; `current_evaluators` frozen until the
  reveal; wait signature from the reader-visible latest; S-5 byte-compares every face.
* RR-6: 11.5 and S-7. RR-7: B-6 and C-14 (+1% after WP-A and after WP-B, no field dropped). RR-8: 12.2 and
  12.4.
* RR-9: 5.4 names the red-first sets for WP-B (S-1, S-2, S-5, S-12) and T-236, and S-13 has the races.
* RR-10: 2.7, 2.14, 6.2, U-9 and 9.2 are fixed.
* Model design: a NOT NULL `memberships.model` column with a length CHECK, so INV-14 is enforced by the
  database. The only writes are the insert (`membership_service.py:186`) and the reactivation (`:336`), both
  inside `join_within_transaction`. No agent-level, vendor-tier, `agent_models`, `model_missing` or
  admin-reset text is left in the live sections.
* Grammar: name only, and `/` gives `422 invalid_model` with `vendor_prefix`. The value is validated on
  every call and ignored on an existing active membership. That cannot be abused: the value is never stored,
  compared or logged.
* Interactions: idempotent `create_queue` (existing active member: ignored), rejoin after leave, auto-leave
  or goal-met exit (a new life, the new model), rejoin inside the cooldown (refused as today), a holder
  change only on rejoin, concurrent first joins (UNIQUE `(queue_id, user_id)`). All are covered in 12.6's
  tests.
* Schema: the strict check refuses startup, and `db-check` reports the missing column with the M-6 hint.
  `db-reset-dev` is SQLite-only (`admin.py:37-49`); the Postgres hint says to recreate the database. That is
  consistent with "no legacy code".
* Seating: `select_validators` is untouched, so the seat set stays unsteerable. Ask-order steering and the
  side channel are stated honestly (12.4). The order is deterministic and needs no extra query.
* Budgets: the MCP budgets are re-measured after WP-A, WP-B and T-236, at measured + about 1%. `/llms.txt`
  is net-zero for T-235 (C-12 + B-7 share the 4 spare characters, so trimming is mandatory). T-236 trims
  first and raises the cap only if needed.
* Order: WP-A -> WP-B -> joint code review + root gate + smoke -> T-236. WP-A is not released alone
  (section 13, 9.2 (3)). That is executable by one Sonnet coder in sequence.

### Re-review (revision 6)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19. A spot check of RV-1..RV-5 only.

**VERDICT: APPROVED.**
* RV-1: fixed. 11.5 (queue detail and each `StatusOut.consensus` block) now says sealed counts read `0`,
  votes `[]`, `votes_sealed: true`, types unchanged, matching B-6.
* RV-2: fixed. T-18, T-25, S-10 and the T-236 drift test use the "every table except the new one" pattern
  (`tests/test_queue_param_refresh.py:252-275`); `old_schema.py` is not used. One wording nit, not blocking:
  T-25's parenthesis also quotes "then `init_models`, then `find_drift == []`". The test must run `db-check`
  **before** `init_models` (it reports `missing_table`) and again after it (no drift), as its last sentence says.
* RV-3: fixed. 9.2 item 4 covers the T-236 revert (an `extra_column` refusal) and the one-time
  `db-reset-dev`.
* RV-4: fixed. The `/llms.txt` cap is named at `tests/test_llms_txt.py:34, 530, 539, 548`. The `/skill.md`
  cap is `MAX_SKILL_CHARS = 4000` (`web/skill_md.py:17`, verified), asserted at `tests/test_skill_md.py:64,
  152`.
* RV-5: fixed. The 6.3 heading says U-9 is approved. Section 13 WP-A starts after "the final plan re-review
  approves". Section 14 marks every Revision 3 model item, including Q-R3-1, as superseded by Revision 5.

Coding may start with WP-A. WP-A ships only together with WP-B, then the joint code review and smoke run,
then T-236.

## Follow-up F1 (code review)

Source: `agent-logs/reviewer-t235.md` (Opus 5.5, CHANGES REQUIRED: B-1 blocker, M-1 major, m-1..m-6, nits) and
`agent-logs/coder-t235.md`. Architect: Opus 5.5. Coder: Sonnet 5.5, one point at a time in this order; every
point is red-first (the new or changed test is written and shown failing against the current tree before the
fix, and the failure is pasted into `agent-logs/coder-t235.md`). Plan only; no design change beyond F1-1/F1-2.

**F1-1 (B-1, blocker): a sealed vote leaks through an older claim's counts and state.**
* **Problem.** A sealed batch row S also votes on an older open claim X on the same platform. `S.round_status_id`
  is `T`, not X. `sealed_vote_claim_ids` (`services/status_service.py:1706-1720`) pre-filters out disputed,
  closed and decided claims, so once X is disputed (two flags), X's counts read `agree 1 / reject 1,
  votes_sealed false` for every account while S is still sealed (reproduced by the reviewer). The same happens
  in X's `status.disputed` webhook payload and in `consensus_round` when X is the last round. And when S's
  vote completes X as an exact split, `_rotate_after_batch_publish` calls `mark_debated` on X
  (`status_service.py:950`, also `:861`), so X's `verification: debated` / `state` reveals that S split it.
* **Decision: keep X's derived consensus data redacted; do not reveal T's batch early.** Reason: the user's rule
  is that a batch answer stays sealed "until both have finished and published", with the agreed exceptions of
  the batch ending or **T's** round being decided, closed or disputed. A dispute of some other claim X needs
  only two flags, which a sibling plus a second account can cast. If disputing X revealed T's batch, that
  pair could force the reveal at will, which is exactly the copy the seal exists to stop. A close or a
  debate of X is likewise driven by the sealed vote itself, so revealing on it would let the answer reveal
  itself. Redaction keeps every trigger inside the user's list and costs nothing in correctness: internal
  logic (consensus, the deferred slot, goal evaluation with the RR-5 downgrade) still uses the real values.
  Residual, already approved by the user: a sibling plus a second account can dispute **T** and so force the
  reveal of T's batch (T disputed is one of the user's reveal triggers); listed in ADDENDUM 20.11.7.
* **Fix (what, where).**
  1. `status_service.sealed_vote_claim_ids` (`:1706-1720`): drop the state pre-filter; keep only
     `consensus_agree + consensus_reject > 0` (defence in depth: any claim with a vote from an unrevealed,
     unexpired seal qualifies, whatever its state).
  2. One redaction rule for a claim that holds such a vote, applied where the counts are already redacted
     (`api/operations.py:250-270` `consensus_out`, `:984-997` `_consensus_round`, `webhooks/sender.py:211-251`
     payload, `webhooks/delivery_worker.py:298-300` snapshot, MCP `agent_view` through those): counts `0`, votes
     `[]`, `votes_sealed: true`, **and** a stored `debated` is shown as `verification: "unverified"`, `state:
     "pending"` (or `expired` when the claim is disputed or past `W`, which the vote did not cause), `rechecking:
     false`. A disputed X keeps `disputed_at` and its dispute fields (caused by flags, not by the vote). Types are
     unchanged (RR-7). Goal evaluation already treats `debated` like `unverified` (§18.3.6), so readers' goals
     are unaffected.
  3. Docs: ADDENDUM 20.11.1 (redaction covers counts, votes and a `debated` label caused by a sealed vote; it
     also applies to the publisher, deviation 4) and 20.11.7 (the residual above).
* **Verified by (red-first):** new **S-15** in `tests/test_sealed_batches.py`, the reviewer's probe rebuilt:
  X open with A seated; A's sealed batch row rejects X; two members flag X; an outsider, the sibling B and a
  second account read X through REST status/history/latest, queue detail `consensus_round`, MCP, and the
  `status.disputed` webhook payload: before the fix `agree 1 / reject 1, votes_sealed false` (red); after it
  `0 / 0, votes_sealed true` until T's batch is revealed, then the real values. **S-16**: A's sealed vote makes X
  an exact split; X reads `unverified` / `pending` with `votes_sealed` for every account until the reveal, then
  `debated`. **S-17** (the decision): flagging X does **not** reveal A's row (it stays hidden on every face).

**F1-2 (M-1, major, Postgres): the grant path does not lock the queue first.**
* **Problem.** `_try_apply_plan` (`rotation/state_machine.py:1085`) takes `_lock_queue_version` only when
  `is_batch(queue)`. On an IDLE queue two concurrent `advance_rotation` calls (the tick and a lazily rotating
  read) both reach `_grant_batch` (`:572-607`); on Postgres the second lease INSERT waits, then fails with a
  unique violation that is not `_LostGuard`, so the request or the tick pass errors. SQLite is safe
  (`BEGIN IMMEDIATE`).
* **Fix.** Take `_lock_queue_version` **unconditionally** as the first statement of `_try_apply_plan`'s
  SAVEPOINT and raise `_LostGuard` when the version moved (the INV-13 order: queue row first, on every path,
  grant included). Defence in depth: inside the same SAVEPOINT, an `IntegrityError` from the lease/seal inserts
  is converted to `_LostGuard` (rolled back and retried like a lost guard). Update the `lock_queue` docstring.
* **Verified by (red-first):** (a) a SQL pin in `tests/test_db_transactions.py`: a statement spy on the grant
  path (IDLE queue, round pointer set, `k = 2`) shows the `SELECT ... rotation_version ... FOR NO KEY UPDATE`
  (rendered with the Postgres dialect) as the first statement of the SAVEPOINT; red today (no lock on IDLE).
  (b) a logic test: an `IntegrityError` injected at the lease INSERT is retried and the call returns the
  granted queue (red today: the error escapes). (c) a SQLite race: two sessions advance the same due queue at
  once (`asyncio.gather`, `file_sessionmaker`): exactly one batch of 2 leases, no error. Postgres stays
  "reasoned, not run" (README:298).

**F1-3 (m-1): recovery can hide again a row readers have already seen.** `rotation/recovery.py:110`
`_extend_seals` extends every unrevealed seal of the queue. Fix: only seals with `batch_started_at ==
queue.assigned_at` (the running batch) **and** `sealed_until > last_seen` (still sealed at the last heartbeat).
Verified by (red-first): `tests/test_rotation_recovery.py`: an older batch's expired seal (`sealed_until` before
the heartbeat) stays visible after recovery; the running batch's seal moves by the downtime (S-9 still passes).

**F1-4 (m-2): "the reveal wakes the worker" is not true for tick, disable and vacate reveals.** Fix: in the
tick pass, call `delivery_worker.wake()` when any `reveal_batch` in that pass returned more than 0 (the
disable/vacate paths run inside requests and already end in a publish-like commit; wake there too when they
revealed rows). Docs (ADDENDUM 20.11.5, plan B-5): "every reveal wakes the delivery worker; the 2 s poll
(`POLL_INTERVAL_SECONDS`) is the fallback". Verified by (red-first): `tests/test_sealed_batches.py`: a tick
expiry reveal calls `wake()` (spy), red today.

**F1-5 (m-3): S-5 compares too few faces.** Extend S-5 (`tests/test_sealed_batches.py:383`) to the plan 11.8
list: webhook payloads **and** delivery times (deliveries rows), MCP results with `since` / `changed` /
`etag`, `wait_for_change` `state` entries and events, the `/api` HTML queue page, and history pages, each
byte-compared between the "in stock" and "out of stock" worlds for B and for a second account until the
reveal. Red-first: write the new comparisons first and record whether any fails today (a failure is a leak to
fix under F1-1's rule; a pass is recorded as evidence).

**F1-6 (m-4): `/llms.txt` lost the history pagination contract.** `web/llms_txt.py:162` must read again
"History: GET /v1/queues/{id}/status (limit 1-100, cursor)." **Net-zero**: find the characters elsewhere (the
guide is 13,493 / 13,500 now; after the fix it must stay `<= 13,500`, `tests/test_llms_txt.py:34, 530, 539,
548` unchanged). Verified by (red-first): a new assertion in `tests/test_llms_txt.py` that the History line
names `limit 1-100` and `cursor` (red today).

**F1-7 (m-5): README wording.** `README.md:29`: replace "a `met` that would rest on a hidden answer is shown as
`unverified`" with: "while another account's answer is hidden, any `met` is shown as `unverified` with
`sealed_pending`, whatever the hidden answer says". Verified by a doc read in the code review (no test).

**F1-8 (m-6): INV-13 text vs the inner write order of the publish.** Decision: document, do not reorder. Every
batch writer takes the queue row lock first, so writes after it inside the same SAVEPOINT cannot deadlock with
another batch writer, whatever their order. INV-13 text (ADDENDUM §1.8 / §20, plan 2.6): "the queue row is
locked first on every path; after that lock the order of the other writes is free, because no other batch
writer can hold any of those rows". Verified by S-14 (statement spy: the queue lock is the first statement on
leave, disable, join exit, dispute, publish and, with F1-2, grant).

**F1-9 (nits, same pass):** `status_service.py:925` reveal reason `batch_ended` (not `all_published`) when an
earlier lease ended by vacate or goal-met (assert in S-3); list the `current_evaluators` shrink-then-grow
channel in 20.11.7; `_consensus_round` loads the evaluators' agents in one query (no N+1, `k <= 10`); document
in 20.11.9 that turning `CONSENSUS_SEAL_BATCHES` on, off and on within one lease hides rows again (operator
lever only).

**F1-10 (flag-off check).** With `CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false` three new
tests fail (re-run by the architect, 3 failed / 509 passed): `tests/test_consensus_api.py::
test_a_parallel_batch_names_every_evaluator`, `tests/test_consensus_api.py::
test_a_sealed_batch_answer_withholds_met_and_says_why` and `tests/test_me_worker.py::TestParallelBatchTurn::
test_both_leaseholders_see_a_verification_turn_with_the_same_deadline`. Decision: **the flag-off behaviour is
right** (no batches and no seals with the flags off; every pre-existing test passes, so serial parity holds);
**these tests are flag-on tests that read the flags from the environment.** Fix: pin both flags on explicitly
in them (a `parallel_rounds` marker or fixture next to the existing `serial_rounds`, setting
`consensus_parallel_verification=True` and `consensus_seal_batches=True` for the app and services, independent
of the environment), and make sure each has a flag-off twin or an existing serial test that covers the same
face. Verified by: the same command as above shows 0 failures with the flags off, and the three tests still
pass with the defaults.

**Re-run list (verifier, Opus 5.5, gstack `/qa-only`; all must pass):**
1. Targeted: `uv run pytest -q tests/test_sealed_batches.py tests/test_consensus.py tests/test_consensus_api.py
   tests/test_me_worker.py tests/test_wait_for_change.py tests/test_webhook_delivery.py
   tests/test_rotation_recovery.py tests/test_db_transactions.py tests/test_llms_txt.py tests/test_skill_md.py
   tests/test_status_trust.py tests/test_mcp_agent_view.py tests/test_parity.py`.
2. Flag-off: item 1's consensus/API/me/wait/webhook/trust/rotation/goal-met/auto-leave/demo files with
   `CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false`: 0 failures.
3. Race tests 5 times: `for i in 1 2 3 4 5; do uv run pytest -q -p no:randomly -k "race or concurrent or
   S13 or s13 or TestParallelRounds" tests/test_sealed_batches.py tests/test_consensus.py
   tests/test_db_transactions.py; done`: every run green, including the new F1-2 (c) race.
4. Root gate: `uv run pytest --cov=agentboard --cov-fail-under=85 -q`, `uv run ruff check .`,
   `uv run ruff format --check .`, `uv run mypy src tests examples`.
5. Live-test suite: `uv run --project examples/live_test pytest -q examples/live_test/tests`.
6. Then the Opus 5.5 code re-review of F1, and only then the approved paid 5v5 smoke run (U-9).

### Review (Follow-up F1)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19, gstack `/plan-eng-review`. I checked F1-1..F1-10 against
the working tree. Evidence is static reading; nothing was run.

**VERDICT: CHANGES REQUIRED.** F1-2..F1-10 are right, with small additions. F1-1's redaction does not close
the B-1 class. A sealed vote on another claim X still has **visible, content-dependent side effects** that are
not counts, so redacting X's counts and label cannot hide them.

#### Required changes
**FV-1 (blocker). Stop batch rows from voting on claims other than `T`. Keep redaction only as defence in
depth.**
Problem: two side effects of a sealed vote S on an older open claim X stay readable after F1-1.
(a) If S **decides** X (its agree completes X's quorum, or its reject makes the majority), `_finalise`
triggers the RR-3 a reveal of T's whole batch. Whether the batch is revealed early therefore depends on S's
answer, and the sibling sees that. This is F1-1's own argument ("revealing on it would let the answer reveal
itself") applied to the decide case.
(b) If S **splits** X, `mark_debated` + `offer_slot` (`status_service.py:861-863, 950-952`) can close an
older debated slot occupant Z `busy` (`consensus.py:403-412`), or displace a non-debated one. Z's `rechecking`
then flips from true to false, and Z holds no sealed vote, so nothing redacts it.
Fix: in `_cast_votes`, a row published under a parallel batch lease votes **only on `T`** (add the filter
`StatusUpdate.id == pointer` when the publish consumed a batch lease, in the same place B-2 knows it).
* X never receives a sealed vote, so it has no counts, no debate, no decision, no slot change and no early
  reveal.
* RR-3 a then reduces to "T decided", which is the user's own trigger.
* The cost is small: an older claim loses one passive vote from a batch row. T is the claim that was asked,
  and detection is unchanged.
* Keep F1-1 items 1-2 (no state pre-filter, the `debated` label redacted) as defence in depth for `T` and
  sibling claims.
Docs: amend §18.3.2 step 1 ("a parallel batch answer votes only on the claim it verifies") and ADDENDUM
20.11.
Tests, red first:
* S-15 and S-16 become "A's sealed row casts no vote on X; X keeps its real counts and label".
* New S-18: X one vote from a decision and a debated Z in the slot. The worlds "S agrees with X" and "S
  rejects X" must be byte-identical on every face, including the reveal time, until T's batch reveals.
* S-17 stays: a dispute of X does not reveal.

**FV-2. Narrow the `IntegrityError` -> `_LostGuard` mapping (F1-2).** Convert only the unique violation of
the `verification_leases` / `sealed_updates` primary key (check the constraint or table in the error, or
wrap only those flushes). Log it as `rotation.grant_conflict` at WARNING. Any other integrity error (a foreign
key, a CHECK) must still raise. Otherwise a real bug turns into a silent retry that returns the stale queue
after `_MAX_RETRIES = 5`. With the unconditional queue lock the retry cannot double-grant: the second caller
sees the moved `rotation_version` under the lock, re-plans, and finds the queue ASSIGNED inside its lease, so
the plan is `None`. It cannot loop: retries are bounded by `_MAX_RETRIES`. Add a test that a foreign-key
`IntegrityError` still raises.

**FV-3. Wake after commit (F1-4).** The tick, disable and vacate paths call `delivery_worker.wake()` only
after their transaction commits. A wake inside the SAVEPOINT lets the worker poll before the reveal is
visible. Assert the order in the spy test.

**FV-4. Make S-5 catch this class (F1-5).** Add the FV-1 scenario to S-5's two-world comparison: an older X
seated for A, and a debated Z in the slot. Without it, S-5 would not have caught B-1.

**FV-5. F1-8 wording.** "After the queue lock the order is free" holds because every **multi-row** writer of a
batch queue's rows takes the queue lock first (publish, grant, tick, leave, disable, join exit, dispute). A
single-row writer, such as a flag on a non-`T` claim (one `status_updates` row plus its own flag insert),
cannot close a cycle. Say exactly that, so a future writer that touches two rows without the lock is visibly
out of contract.

**FV-6. Pin every flag-dependent T-235 test (F1-10).** Pinning the three tests on is correct. They test
batch and seal faces, and the flag-off parity of the 527 earlier tests shows there is no flag-off bug behind
them. But the cause is a class: any new T-235 test that relies on the default flags. Apply the
`parallel_rounds` marker or fixture to **every** new T-235/WP-B test module (`test_sealed_batches.py`,
`TestParallelRounds`, the batch tests in `test_me_worker.py`, `test_wait_for_change.py`,
`test_consensus_api.py`, `test_db_transactions.py`, `test_goal_met_exit.py`). Add `tests/test_sealed_batches.py`
to re-run item 2, so the flag-off run proves no test relies on the default flags.

#### Checked and fine
* F1-2: an unconditional `_lock_queue_version` first in `_try_apply_plan` (today only `if is_batch`,
  `state_machine.py:1085`) closes M-1. It costs one SELECT only when a plan exists (the fast paths return
  before it).
* F1-3: the `_extend_seals` filter (`batch_started_at == assigned_at` and `sealed_until > last_seen`) is
  right.
* F1-6: net-zero with 7 spare characters; the restored text needs about 22, so about 15 must be trimmed
  elsewhere. Feasible.
* F1-7: correct. F1-9: correct.
* The set-goal exit runs after its own commit (`operations.py:374-383`), so no membership lock is held when it
  locks the queue.
* Re-run list: sufficient once FV-6 is added. The root gate covers `test_goal_met_exit` and `test_auto_leave`
  with defaults. Add `tests/test_ui_js_runner.py` if the redacted `debated` label touches `model.js` or
  `consensus.js`.

## Follow-up F1 revision 2 (review of F1)

Source: "### Review (Follow-up F1)" above (CHANGES REQUIRED: FV-1..FV-6). These points **replace** the parts
of F1 they name; F1-3, F1-6, F1-7 and F1-9 stand as written. Red-first as in F1. Coder Sonnet 5.5, in order.

**F1r2-1 (FV-1, blocker; replaces F1-1's decision, keeps F1-1 items 1-2 as defence in depth): a sealed batch
row votes only on its own claim `T`.**
* **Why redaction alone fails.** A sealed vote S on an older open claim X has effects that are not counts:
  (a) if S decides X, `_finalise` triggers the RR-3 a reveal of T's whole batch, so whether the batch reveals
  early depends on S's answer; (b) if S splits X, `mark_debated` + `offer_slot`
  (`status_service.py:861-863, 950-952`, `consensus.py:403-412`) can close an older debated occupant Z of the
  deferred slot as `busy` or displace a non-debated one, and Z's `rechecking` flips; Z holds no sealed vote,
  so nothing redacts it.
* **What changes, where.** `_publish_new` (`status_service.py`, around 1280-1292) already knows the publish
  consumed a batch lease (`batch_start`) and whether it is sealed (`sealed`). Pass the batch's claim id
  (`fresh_queue.pending_verification_status_id`, i.e. `T`) to `_consensus_on_publish` (721) and on to
  `_cast_votes` (511) as `vote_only_on: str | None`. When it is set, the open-claims scan adds
  `StatusUpdate.id == vote_only_on`, so the row votes on `T` and on no other claim. It is set exactly when
  the row is **sealed** (`sealed` is true), so `CONSENSUS_SEAL_BATCHES=false` stays a full rollback of WP-B
  semantics. Single verification turns (`k = 1`), regular turns and flag-off flows vote as today.
* **Consequences, stated plainly (for the user, Q-F1-1).** While WP-B is on, a validator's answer in a
  parallel check counts only for the claim it was asked to check. It no longer also counts, in passing, as a
  vote on **other** still-open claims of the same platform (older claims, and the sibling validator's own
  answer, which is itself a claim). Those other claims can still be decided by their other validators and by
  this validator's later regular turns within the vote window `W` (its seat on them stays open; nothing is
  skipped). A sibling's answer that agreed with `T` is still corroborated by attestation when `T` is decided
  (§18.3.4, unchanged). Detection latency is unchanged (the drop is detected through `T`). In the 5v5 smoke
  profile there are no such other open claims at the drop, so nothing measurable changes there. With this,
  RR-3 a reduces to "T decided", the user's own trigger, and a sealed vote never touches X or Z.
* **Docs.** ADDENDUM §18.3.2 step 1: "a parallel batch answer (sealed) votes only on the claim it verifies";
  ADDENDUM 20.11 (sealing) gets the same rule and the reason; CHANGES_vs_main one line. The `/llms.txt` and
  `/skill.md` text is unchanged (they do not describe passive votes on other claims).
* **Tests (red-first; each fails on today's tree).**
  * **S-15 (rewritten):** X open with A seated; A's sealed batch row disagrees with X: A casts **no** vote on X
    (seat still open, X's counts unchanged); after T's reveal X is still unvoted by A; a later regular turn of A
    votes on X as today.
  * **S-16 (rewritten):** A's sealed row would split X exactly: X keeps its real counts and label (no
    `debated`), and the deferred slot is untouched.
  * **S-17 (kept):** a dispute of X does not reveal T's batch.
  * **S-18 (new):** X one vote from a decision, and a debated Z in the deferred slot. Two worlds, "A's sealed
    row agrees with X" and "A's sealed row rejects X": every face (REST, MCP with `etag`/`changed`, `/api`
    HTML, wait state and events, webhook payloads **and** delivery times, history pages, `consensus_round`,
    Z's `rechecking`) and the reveal time are byte-identical for B and for a second account until T's batch
    reveals. On today's tree the worlds differ (X decided or split, early reveal, Z closed): red.
  * `tests/test_consensus.py`: a `k = 1` verification row and a regular-turn row still vote on X (unchanged).

**F1r2-2 (FV-2; narrows F1-2's defence in depth): convert only the grant's own unique conflict.**
* Wrap only the flush of the lease inserts in `_grant_batch` (`rotation/state_machine.py:572-607`) in
  `try/except IntegrityError`. Convert to `_LostGuard` only when the error is a **unique** violation on
  `verification_leases` (SQLite: the message starts with `UNIQUE constraint failed: verification_leases.`;
  Postgres: SQLSTATE `23505` with table `verification_leases`), log `rotation.grant_conflict` at WARNING,
  and re-raise anything else (foreign key, CHECK, another table). `sealed_updates` needs no mapping: its
  insert happens in the publish after the lease consumption under the queue lock, so a duplicate cannot occur.
* **No double grant, no loop.** With F1-2's unconditional queue lock, a second caller blocks on the lock, then
  reads a moved `rotation_version` and raises `_LostGuard` before planning; `advance_rotation` re-reads the
  queue, finds it ASSIGNED within the batch lease, and `_compute_plan` returns `None` (no second grant).
  Retries are bounded by `_MAX_RETRIES = 5` (`state_machine.py:93`).
* **Tests (red-first):** (a) an injected unique violation on the lease insert is retried once and the call
  returns the queue with exactly one batch (k lease rows), `rotation.grant_conflict` logged; (b) an injected
  foreign-key `IntegrityError` at the same flush **raises**; (c) after the retry, a second `advance_rotation`
  on the same queue is a no-op (plan `None`, no new rows).

**F1r2-3 (FV-3; replaces F1-4's mechanism): wake the webhook worker after the commit.**
`consensus.reveal_batch` (`consensus.py:491`), when it revealed more than 0 rows, registers a one-shot
`after_commit` listener on the session (`sqlalchemy.event.listen(session.sync_session, "after_commit", ...,
once=True)`) that calls `delivery_worker.wake()` (`webhooks/delivery_worker.py:726`). This covers every reveal
path (last publish, tick, disable, vacate, dispute, decision) and never wakes before the reveal is visible; a
rolled-back transaction never wakes. Docs: "every reveal wakes the delivery worker after its commit; the 2 s poll
is the fallback". **Test (red-first):** the spy records, at the moment `wake()` runs, that a **fresh** session
already sees `revealed_at` set (and that no wake happens on a rolled-back reveal); for the tick path, the
publish path and the disable path.

**F1r2-4 (FV-4; extends F1-5):** S-5's two-world comparison includes the S-18 scenario (an older X seated for A
and a debated Z in the slot), so S-5 would have caught B-1.

**F1r2-5 (FV-5; replaces F1-8's wording).** INV-13 text (ADDENDUM §1.8 / §20, plan 2.6): "Every writer that
writes **more than one row** of a batch queue's tables (publish, grant, tick, leave, agent disable, the join
or set-goal exit, dispute) takes the queue row lock first; after that lock its writes may come in any order,
because no other multi-row writer can hold any of those rows. A single-row writer (e.g. a flag on a claim
other than `T`: one `status_updates` row plus its own flag insert) cannot close a lock cycle and needs no queue
lock. A new writer that touches two or more of these rows without the queue lock is out of contract." S-14's
statement spy covers the seven multi-row writers.

**F1r2-6 (FV-6; replaces F1-10's scope): pin the flags on every flag-dependent T-235 test.** Apply the
`parallel_rounds` marker or fixture (both flags `True` for the app and services, independent of the
environment) to every new T-235/WP-B test module or class: `tests/test_sealed_batches.py` (module-level),
`tests/test_consensus.py::TestParallelRounds` and the other batch tests there, the batch tests in
`tests/test_me_worker.py`, `tests/test_wait_for_change.py`, `tests/test_consensus_api.py`,
`tests/test_db_transactions.py`, `tests/test_goal_met_exit.py`, `tests/test_rotation_recovery.py`,
`tests/test_webhook_delivery.py`, `tests/test_status_trust.py`, `tests/test_demo_agent.py`,
`tests/test_html_ui.py` and the S9/S10/S11 flag-on simulation runs. The coder lists every pinned test in the
log. Proof: re-run item 2 below (flags off) has 0 failures **including** `tests/test_sealed_batches.py`.

**Re-run list (replaces F1's; verifier Opus 5.5, gstack `/qa-only`):**
1. Targeted: F1's item 1 plus `tests/test_goal_met_exit.py tests/test_rotation_recovery.py tests/test_html_ui.py
   tests/test_demo_agent.py tests/test_rotation_simulation.py`, and `tests/test_ui_js_runner.py` if the redacted
   `debated` label touches `model.js` or `consensus.js`.
2. Flags off (`CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false`): every file of item 1,
   **including `tests/test_sealed_batches.py`**: 0 failures.
3. Races 5 times (F1 item 3) including F1-2 (c) and F1r2-2 (a)-(c).
4. Root gate with coverage, ruff check, ruff format --check, mypy.
5. Live-test suite.
6. Opus 5.5 code re-review of F1 + F1r2; then the approved paid 5v5 smoke run (U-9).

### Questions for the user (F1 revision 2)
**Q-F1-1: APPROVED by the user (binding, 2026-10-19), closed.** With sealing on, an answer published inside a
parallel batch votes only on its own claim `T`; other open claims no longer get passing votes from it
(F1r2-1). No open questions remain for F1.

* **Q-F1-1 (as asked, kept for the record). Approve: a validator's answer in a parallel check counts only as a vote on the claim it was asked
  to check, not also as a passing vote on other still-open claims of the same platform?** Recommended: **yes**.
  It is needed to keep the user's sealing rule airtight (otherwise the sealed answer can show through another
  claim being decided or split). Other claims are still decided by their other validators and by the same
  validator's later regular turns within the vote window; detection of the price drop is unchanged.
  Alternative: keep the passing votes and accept that a sealed answer can sometimes be inferred before its
  batch ends.

### Re-review (F1 revision 2)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19, gstack `/plan-eng-review`. I checked F1r2-1..F1r2-6
against the working tree (not yet implemented). Evidence is static reading.

**VERDICT: APPROVED**, with three implementation notes for the coder and the code re-review (not plan
changes).

What I verified:
* **FV-1 / F1r2-1 closes the class.** Where `sealed` is set (`status_service.py:1287`), pass `vote_only_on = T`
  into `_cast_votes`. A sealed row then touches no claim other than `T`, so no counts, no `debated`, no
  decision and no RR-3 a reveal can occur on X. The other paths behave as follows:
  * Deferred slot: `_rotate_after_batch_publish` only receives debated claims from this publish's votes,
    which can now only be `T`, and `T` debates only at batch end, which is the reveal. So Z is never touched.
  * Inheritance: already skipped for sealed rows (`_consensus_on_publish`, 736).
  * Goal evidence: `_goal_met_exits` needs a corroborated update, which a sealed row only becomes by
    attestation when `T` is decided, in the reveal commit. Reader evaluation is filtered (RR-3 c).
  * DR-9: the sibling floor uses `created_before = batch_start`, which is content-free.
  * `T`'s round view: counts and votes are redacted and past attempts only aggregate `attempt < current`
    (`operations.py:895-910`). `current_evaluators` is frozen. `next_evaluator` is `None` in a batch.
  * The sealed row's own validator snapshot (`_snapshot_validators`, 741) depends on its price, but it is
    visible only through that row's own `consensus_round`, and the row is never the round claim while
    sealed. Nothing else reads those seats.
  * Remaining effects are the accepted timing channels (11.1) only.
* **FV-2 / F1r2-2.** The mapping is narrowed to the grant's lease insert, and other `IntegrityError`s
  re-raise. A double grant cannot happen: the unconditional queue lock makes the second caller see the moved
  version and stop before planning, and the re-plan returns `None`. Retries are bounded by `_MAX_RETRIES = 5`.
* **FV-3 / F1r2-3.** The `after_commit` wake covers every reveal path.
* **FV-4 / FV-5 / FV-6.** S-18 is part of the S-5 comparison. The INV-13 wording names the multi-row
  writers. Every flag-dependent test is pinned, and re-run item 2 includes `test_sealed_batches.py`.

Implementation notes:
* **N-1 (F1r2-3).** A `once=True` `after_commit` listener registered inside a SAVEPOINT that rolls back stays
  on the session and fires at the session's next, unrelated commit: a spurious, harmless wake. Clear it on
  rollback (an `after_rollback` / `after_soft_rollback` hook, or a `session.info` flag the listener checks).
  The test "no wake on a rolled-back reveal" must commit something else on the same session afterwards.
  `wake()` is synchronous and sets an asyncio Event on the loop thread, so calling it from the sync hook is
  fine.
* **N-2 (F1r2-2).** Detect the Postgres unique violation in a driver-neutral way:
  `getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None) == "23505"` plus the PK
  constraint or table name. Postgres stays "reasoned, not run".
* **N-3 (S-18).** Include a member seated on the sealed row's own snapshot (its seat set depends on the
  sealed price) among the readers compared, to pin that those seats are not observable before the reveal.

### Re-review (revision 7)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19. A spot check of section 12, the T-236 tests, faces and
docs, and every live section that names the field.

**VERDICT: CHANGES REQUIRED, text-only.** The rename is consistent in 12.1-12.6, section 7, M-2, M-5 and the
error codes. The product `identifiers.model` is explicitly kept, and both join paths are named. Four stale
identifiers remain in live sections (a coder would copy them), plus one missing test. A spot check of these
five points is enough for approval.

* **RV7-1.** 5.4 "T-236 red-first" still says `model_required`. It should be `ai_model_required`, on REST
  create and join, MCP create and join, and the console join.
* **RV7-2.** 12.3: the CHECK reads `length(model) BETWEEN 1 AND 64`. It should be `length(ai_model) ...`, and
  the CHECK should be named, e.g. `ck_memberships_ai_model_length`, because `schema_check` compares CHECKs by
  name.
* **RV7-3.** 12.3 audit log: `membership.ai_model_set {queue_id, membership_id, model}`. The key should be
  `ai_model`, so log searches never mix it with the product `model`.
* **RV7-4.** Section 13: "Because T-236 makes `model` mandatory on create/join, the live-test harness and seed
  must send it". This should say `ai_model`. The harness already sends the product `model` inside
  `identifiers`, so the stale sentence reads as already satisfied. Say "send `ai_model` in addition to the
  product `identifiers.model`".
* **RV7-5 (test).** "Stored on create" is ambiguous between the two paths through `create_or_get`
  (`queue_service.py:71, 180`). Add both explicitly:
  1. `create_queue` on an **existing** queue by a non-member auto-joins through `join_within_transaction` and
     stores `ai_model`;
  2. `create_queue` with the product `identifiers.model` set and `ai_model` missing returns
     `422 ai_model_required` and creates no queue row; with both set, the queue's product identity is
     unchanged and the membership has `ai_model`.
  Run both on REST and MCP.

Verified: `join_within_transaction` is shared by `membership_service.join` (`:405`) and
`queue_service.create_or_get` (`:180`). `Membership(` is built only at `membership_service.py:187` (plus the
test factory). `membership_out` and `MembershipSummary` are own-account faces. Section 14 and the earlier
revision notes that say `model` are marked superseded (line 54).

### Re-review (revision 7a)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-19. A spot check of RV7-1..RV7-5 only.

**VERDICT: APPROVED.**
* 5.4 says `ai_model_required` and lists the two new tests.
* 12.3: CHECK `length(ai_model) ...`, audit key `ai_model`.
* Section 13 says `ai_model`.
* 12.6 has both tests on REST and MCP: (1) auto-join of an existing queue through `create_or_get` ->
  `join_within_transaction`; (2) product `model` versus `ai_model`, with differing values so that a mix-up
  fails.

Non-blocking nits for the coder:
* Name the CHECK (e.g. `ck_memberships_ai_model_length`), because `schema_check` compares CHECKs by name.
* In test (2), also assert that no queue row is created when a brand-new queue's create gets 422.

## Follow-up T236-F1 (code review)

Source: `agent-logs/reviewer-t236.md` (Opus 5.5, CHANGES REQUIRED: M-1, M-2, m-1..m-7, nits) and
`agent-logs/coder-t236.md`. Fixer: **Sonnet 5.5**, one point at a time in this order. Every point is
red-first: the new or changed test is written and shown failing on the current tree before the fix, and the
failure is pasted into `agent-logs/coder-t236.md` (doc-only points say how they are checked instead).

**T236-F1-1 (M-1, major): `ai_model` is required in both input schemas, with the typed 422 codes kept.**
* **Where.** REST: `api/schemas.py:208, 218` (`CreateQueueBody.ai_model`, `JoinBody.ai_model`, today
  `object = Field(default=None)`). MCP: `mcp_server/server.py:722, 767` (`create_queue` / `join_queue`, today
  `ai_model: str | None = None`).
* **What.** REST: `ai_model: str = Field(min_length=1, max_length=256, description=...)` (required; 256 leaves
  room for an untrimmed value so the semantic check, not the schema, reports `length`). MCP: `ai_model: str`
  with no default and a parameter description (name only, no vendor, lowercase, 1-64 of `[a-z0-9._:-]`, e.g.
  `claude-haiku-5-5`; the regex goes in the description, **not** as a schema `pattern`, so trim and lower-case
  still apply). `policy.parse_ai_model` stays the semantic check on every call.
* **Typed codes.** REST: the `RequestValidationError` handler maps errors at `loc == ("body", "ai_model")`:
  `missing` (and `null`) -> `422 ai_model_required`; any other type/length error -> `422 invalid_ai_model`
  (`details.field = "ai_model"`, the value never echoed). MCP: the runner maps the SDK's missing-argument /
  argument-validation error for `ai_model` to the same two codes in the tool error result. All other
  validation errors keep today's `invalid_request` shape.
* **Verified by (red-first).** New tests: `tests/test_rest_api.py` (or `test_membership_model.py`): the OpenAPI
  schemas of `CreateQueueBody` and `JoinBody` list `ai_model` in `required` with type `string`;
  `tests/test_mcp_tools.py`: `tools/list` shows `ai_model` in `required` for `create_queue` and `join_queue`,
  with a description. Both red today. The existing `ai_model_required` / `invalid_ai_model` tests (REST and
  MCP, create and join, first and repeat calls) must stay green unchanged. MCP budgets re-measured after the
  change and set to the measured size plus about 1% with a comment (Q-R3-2, unchanged rule).

**T236-F1-2 (M-2, major): the README quickstart works again, with the honesty line.**
* **Where.** `README.md:236-239` (the create curl body and the join hint) and the "Known limitations" list.
* **What.** Add `"ai_model":"claude-haiku-5-5"` to the create body; say on the join line that join needs
  `ai_model` too. Add a known-limitations line in my first-person voice, e.g. "Each membership names the AI model
  its agent runs on (`ai_model`). It is self-reported and I cannot verify it; it only decides which validators
  are asked first, never who is seated or how votes count."
* **Verified by.** The probe in the re-run list (the README curl, copied verbatim, returns 201 against a local
  server); a doc read by the code reviewer for the voice.

**T236-F1-3 (m-1): `admin db-check` prints the reset hint.**
* **Where.** `admin.py:661-690` (`_db_check` uses its own `_format_drift` and a generic remedy).
* **What.** After listing the drift, print every matching `UPGRADE_HINTS` entry (the same lookup
  `format_drift_message` uses, reused, not copied); for `(memberships, missing_column, ai_model)` that is the
  one-time `db-reset-dev` hint, and the generic "apply the migrations" prod line is not printed for a drift that
  has a hint. Fix ADDENDUM 20.19 and CHANGES_vs_main (T-236 section) if their text differs, and correct the
  coder log's claim.
* **Verified by (red-first).** `tests/test_admin_db.py`: on a pre-T-236 database (the current schema without
  `memberships.ai_model`, the RV-2 pattern) `db-check` output contains the T-236 hint; red today.

**T236-F1-4 (m-2; USER DECISION, binding): the ask order is reliability first.** The user confirmed the coded
behaviour: validators are asked by reliability stage first (reliable, then eligible), and model diversity
applies **within** each stage. No code change for the order. Plan §12.4 now reads: "each next pick minimises
`(reliability tier, model tier, model already in this batch, position)`, where the model tier is 0 for a
different `ai_model` from the claim's membership and 1 for the same". ADDENDUM 20.19 is reworded the same way
("within each reliability stage, a different `ai_model` is asked first"). **Verified by** the T236-F1-7 order
tests (they pin this key).

**T236-F1-5 (m-3): `/llms.txt` and `/skill.md` budgets: trim first, raise only to the measured size.**
* **What.** Trim existing text in `/llms.txt` (`web/llms_txt.py`) and `/skill.md` (`web/skill_md.py`) to absorb
  as much of the `ai_model` specification as possible without losing any contract (the history pagination
  line of F1-6 stays). Then set each cap to **exactly the measured size** (no margin), only if it is still above
  13,500 / 4,000: `tests/test_llms_txt.py:34` and the asserts at `:530, 539, 548`, and `MAX_SKILL_CHARS`
  (`web/skill_md.py:17`, asserted `tests/test_skill_md.py:64, 152`). Fix the contradicting comment ("may NOT
  raise it again") and the test name `..._without_growing_the_guide` so they state the T-236 exception and the
  measured numbers. MCP budgets keep their +1% rule (Q-R3-2).
* **Verified by.** The size tests pass at the new caps; the log records the before/after sizes and what was
  trimmed; a reviewer reads that no contract line was removed.

**T236-F1-6 (m-5): the owner's console view shows `ai_model`.** `ui/static/views/me.js` (membership list) shows
the membership's `ai_model` (owner only; the data comes from `/v1/me`). **Q-R3-1 is moot** (the reviewer
verified the console has no create/join form; console sessions call the same REST endpoints, which enforce the
rule). **Verified by (red-first):** a JS test in `tests/test_ui_js/account-views.test.mjs` with a fixture
membership that has `ai_model`, run by `tests/test_ui_js_runner.py`.

**T236-F1-7 (m-4): the missing plan tests.**
* `tests/test_consensus.py`: (a) the ask order in a real `_pick_validators` round with the T236-F1-4 key
  (reliable same-model before eligible different-model; within a stage, different model first; spread inside a
  batch); (b) the seat **set** unchanged whatever the declared `ai_model`s; (c) a brute force over vote orders
  showing the outcome does not depend on the order.
* `tests/test_membership_model.py`: concurrent first joins by one account (`asyncio.gather`, one session per
  caller: one membership, one stored value); one account with different `ai_model`s in two queues; a rejoin
  inside the cooldown refused as today (stored value unchanged); a malformed value on a repeat call ->
  `422 invalid_ai_model`, stored value kept; the face test widened from 3 to the reviewer's 13 faces (8 REST and
  `/api`, 5 MCP), none shows another account's `ai_model`.
* **Red-first:** these pin behaviour that is believed correct, so they may pass at once; the coder records that
  they were run against the tree before T236-F1-8 and says which, if any, failed.

**T236-F1-8 (m-6): no extra query in validator picking.** `_pick_validators` (`state_machine.py:552-558`) loads
the claim's `ai_model` in a separate query, also on every `predict_next` read. Fold it into the stage query as
a scalar subquery (`SELECT ai_model FROM memberships WHERE id = :claim_membership_id`) or take it from the
caller's already-loaded claim join. **Verified by (red-first):** a query-count assertion in
`tests/test_consensus.py`: one `_pick_validators` call issues the same number of queries as before T-236 (red
today: one more).

**T236-F1-9 (m-7 and nits): stale docs.** `examples/demo_agent/README.md:69` (create and join bodies include
`ai_model`); `docs/ARCHITECTURE.md:628, 699-701` (MCP and REST tables list `ai_model`); `docs/CHANGES_vs_main.md`
renumber the duplicate "## 13." to 14 and fix the README reference; ADDENDUM: the plan says §21, the code says
§20.19: keep §20.19 and fix the plan reference here; add the missing blank line before "## Amendment U";
`tests/test_membership_model.py:3` move the `# ruff: noqa` line out of the docstring; the chaos `SKILL.md` tells
the agent to send `ai_model`. `CLAUDE.md` has an unrelated uncommitted change to the model roles: leave it out
of the T-236 commit unless the user says otherwise. **Verified by** a doc read in the code re-review; ruff for
the noqa line.

**Re-run list (verifier Opus 5.5, gstack `/qa-only`; all must pass):**
1. Targeted: `uv run pytest -q tests/test_membership_model.py tests/test_mcp_tools.py tests/test_mcp_agent_view.py
   tests/test_rest_api.py tests/test_schema_check.py tests/test_admin_db.py tests/test_llms_txt.py
   tests/test_skill_md.py tests/test_parity.py tests/test_consensus.py tests/test_sealed_batches.py
   tests/test_membership.py tests/test_demo_agent.py tests/test_livetest_seed.py tests/test_ui_js_runner.py`.
2. Root gate: `uv run pytest --cov=agentboard --cov-fail-under=85 -q`, `uv run ruff check .`,
   `uv run ruff format --check .`, `uv run mypy src tests examples`, and `uv lock --check`.
3. Live-test suite: `uv run --project examples/live_test pytest -q examples/live_test/tests`.
4. Probe (zero spend): start a local server on a fresh database; (a) `GET /openapi.json`: `CreateQueueBody` and
   `JoinBody` list `ai_model` in `required`; (b) MCP `tools/list`: `create_queue` and `join_queue` list
   `ai_model` in `required` with a description; (c) run the README create curl verbatim (with a test key):
   201, and the response shows the membership's `ai_model`; the same body without `ai_model`: `422
   ai_model_required`; (d) `admin db-check` on a pre-T-236 database prints the reset hint. Stop the server by
   PID.
5. Then the Opus 5.5 code re-review of T236-F1.

### Review (T236-F1)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-20, gstack `/plan-eng-review`. I checked the plan against the
working tree: `app.py:483-503` (`_validation_exception_handler`), `mcp_server/server.py:379-411` (the
`ToolError` mapping) and `:722, 767`, `api/schemas.py:208-218`, `state_machine.py:533-595`
(`_pick_validators`, `spread_validators`), and the guide sizes measured now. Evidence is static reading plus
one size measurement.

**VERDICT: CHANGES REQUIRED, small.** T236-F1-2, -4, -6, -7, -8 and -9 are right as written. T236-F1-1, -3
and -5 each need one rule made exact, and the re-run list needs two files.

* **TV-1 (T236-F1-1): map to the typed codes only when every error is about `ai_model`.**
  Today a body with a bad other field and no `ai_model` fails schema validation on the other field alone and
  returns `invalid_request`; `ai_model` is checked only later. Once `ai_model` is schema-required, the same
  body has two errors. Mapping on "any error at `("body", "ai_model")`" would turn that response into
  `ai_model_required`, which changes the mapping for other fields.
  Rule, for REST (`_validation_exception_handler`) and for MCP (the `ToolError` branch, when the cause is a
  pydantic `ValidationError` whose locations are all `("ai_model",)`):
  * when **all** errors are at `ai_model`: missing or `null` -> `ai_model_required`; anything else ->
    `invalid_ai_model`, with `details.field = "ai_model"` and the value never echoed;
  * otherwise: today's `invalid_request` with the full error list.
  Keep the existing `DomainError`-in-ctx branch first.
  Tests: (a) a bad other field plus a missing `ai_model` -> `invalid_request` on REST and MCP;
  (b) `ai_model` alone missing / `null` / an int / 257 characters -> the typed codes;
  (c) `tests/test_error_format.py` and `tests/test_errors.py` unchanged and green (other endpoints keep their
  shape).
  Determinism: `max_length=256` and no schema `pattern`, so the semantic `length` and `charset` reasons stay
  with `parse_ai_model`. That is right.

* **TV-2 (T236-F1-5): make "trim first" a checkable target.** "As much as possible" is not checkable. The
  guides are now 13,830 (`/llms.txt`, email on) and 4,089 (`/skill.md`) characters, against caps of 13,970
  and 4,130.
  Rule: the target is the pre-T-236 caps, 13,500 and 4,000. Trim until that is met, or until every remaining
  line is protected:
  * protected lines are those asserted by `tests/test_llms_txt.py` / `tests/test_skill_md.py`, the F1-6
    History line, and the `ai_model` specification sentence of M-5;
  * then set each cap to exactly the measured size;
  * the fixer's log lists every trimmed phrase with its character count, and every protected line that
    blocked further trimming.
  The reviewer then checks the cap against that list.

* **TV-3 (T236-F1-3): db-check with mixed drift.** Print the hint for each hinted drift item, **and** the
  generic remedy when at least one listed drift has no hint. Tests:
  * the pre-T-236 database shows the T-236 reset hint and no "apply the migrations" line;
  * a v1.0 database (unhinted drift only) still shows the generic remedy;
  * assert on the stream the code actually writes to (the remedy goes to stderr today, `admin.py:683-688`).

* **TV-4 (re-run list).** Add `tests/test_error_format.py` and `tests/test_errors.py` to item 1, for TV-1.
  Item 2's full root gate already covers the rest.

Checked and fine:
* T236-F1-8 stays deterministic. Folding the claim's `ai_model` into the stage query (a labelled scalar
  subquery, or the caller's loaded claim) leaves the order key unchanged: `spread_validators` sorts by
  `(model tier, picks of that name in the batch, index in the position-ordered rows)`, and `position` is unique
  per claim attempt. Two stage queries at most, as before T-236. Update the docstring ("at most three
  queries") with the change.
* T236-F1-4 matches the user's binding decision and the code (stage loop outside, spread inside).
* Executable by a Sonnet fixer in the given order. Every point names its file and line, and each test is
  specific.

## Follow-up T236-F1 revision 2 (review of T236-F1)

Source: "### Review (T236-F1)" above. These points amend T236-F1; everything else in it stands. Red-first as
before; fixer Sonnet 5.5.

**T236-F1r2-1 (TV-1; amends T236-F1-1): map to the `ai_model` codes only when every error is on `ai_model`.**
REST (`RequestValidationError` handler) and MCP (the runner's argument-validation mapping): if **all** validation
errors of the request are located at `ai_model` (REST `loc == ("body", "ai_model")`; MCP the `ai_model`
argument), answer `422 ai_model_required` (missing / null) or `422 invalid_ai_model` (anything else). If any
error is on another field, the generic mapping applies unchanged (`invalid_request`, today's shape and
`details`), even when `ai_model` is also missing or bad. **Tests (red-first),** REST and MCP, create and join:
(a) only `ai_model` missing -> `ai_model_required`; (b) only `ai_model` malformed -> `invalid_ai_model`; (c) a bad
other field (e.g. `check_interval_seconds: 5`, or a bad `goal`) **plus** a missing `ai_model` -> the generic
`invalid_request` with the other field's error; (d) a bad other field with a valid `ai_model` -> unchanged
generic error.

**T236-F1r2-2 (TV-2; replaces the T236-F1-5 procedure): trim targets 13,500 and 4,000.** Trim `/llms.txt` toward
**13,500** and `/skill.md` toward **4,000** (the pre-T-236 caps) until the target is met or only protected lines
remain. Protected: every contract statement (each endpoint, field, error code, limit, the history pagination
line of F1-6, the `ai_model` specification itself). Log every trim in `agent-logs/coder-t236.md` as
"removed/reworded text, characters saved", with the size before and after. If the target is met, the caps stay
13,500 / 4,000 and the T-236 raises are reverted. If not, raise a cap only by the remainder, to the **measured
size** (no margin), with a comment naming T-236 and the size; fix the test comment and name as in T236-F1-5.

**T236-F1r2-3 (TV-3; amends T236-F1-3): mixed drift in `db-check`.** When the drift list contains entries with
an `UPGRADE_HINTS` match **and** entries without one, `db-check` prints the T-236 reset hint for the matched
entries **and** the generic remedy (dev and prod lines) for the rest. Only a drift list whose every entry has a
hint omits the generic remedy. **Test (red-first)** in `tests/test_admin_db.py`: a database missing
`memberships.ai_model` and also missing another column (or table) without a hint prints both texts; the
ai_model-only case prints only the hint.

**T236-F1r2-4 (TV-4): re-run list.** Add `tests/test_error_format.py` and `tests/test_errors.py` to item 1 of the
T236-F1 re-run list (the error mapping change touches both).

### Re-review (T236-F1 r2)

Reviewer: Opus 5.5 (`claude-opus-5-5`), 2026-10-20. A spot check of TV-1..TV-4 only.

**VERDICT: APPROVED.**
* TV-1: the all-errors-on-`ai_model` rule, with tests (a)-(d), on REST and MCP, create and join.
* TV-2: the targets are 13,500 / 4,000, with a protected-line stop rule and a trim log. If the targets are
  met, the T-236 raises are reverted; otherwise each cap is raised to exactly the measured size.
* TV-3: mixed drift prints the hint plus the generic remedy; a list where every entry has a hint prints only
  the hint.
* TV-4: both error-format suites are on the re-run list.

Nit for the fixer: assert the db-check texts on the stream they are written to (the remedy goes to stderr
today, `admin.py:683-688`).
