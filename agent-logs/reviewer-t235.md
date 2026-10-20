# reviewer-t235: code review of T-235 WP-A (parallel verification) and WP-B (sealing)

Model: Opus 5.5 (`claude-opus-5-5`). Ran alone (no parallel agent). Report only: no source, test, config or doc
change. No commit, no push.

gstack: `/review` (preamble OK, `SESSION_KIND: interactive`, run report-only), with the `/cso` lens on sealing and
authorisation. `/codex` is not installed (`codex not found`), so there is no second opinion. graphify: one query
(`status_service _publish_new lock_queue reveal_batch visible_filter`). It only found the files, so I used Read and
Grep for the rest. `graphify-out/cache/last_query_stamp` was restored with git and `graphify-out/` is clean.

Scope: the uncommitted diff (65 files) plus the untracked `models/verification_lease.py`, `models/sealed_update.py`
and `tests/test_sealed_batches.py`, checked against `docs/PLAN_T235_parallel_verification.md` (Revision 6 and the
review sections).

## Verdict: CHANGES REQUIRED

One blocker (a sealed answer can be read through another claim's counts, reproduced), one major (Postgres grant
race). The rest is minor or nit.

## What I ran

| check | result |
|---|---|
| race tests (`TestParallelRounds` plus `test_sealed_batches` races and s13), 5 runs | 8 passed in every run, no flakes |
| core suites with `CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false` (consensus, debate, api, status, goal-met, rotation, auto-leave, me, wait, webhook, trust, simulation, demo) | 527 passed, 17 skipped, 3 failed. All 3 are new T-235 tests that rely on the default flags. Flag-off parity holds |
| `test_mcp_agent_view`, `test_llms_txt`, `test_skill_md`, `test_schema_check`, `test_admin_db`, `test_parity` | 221 passed |
| reviewer probe (scratchpad `t235-review/test_probe_dispute_leak.py`, copied into `tests/` only for the run and deleted straight after) | **leak reproduced** (B-1) |

## Findings

### BLOCKER

**B-1. A sealed vote on an older claim becomes readable when that claim is disputed (or goes `debated`) mid-batch.**
- Where: `src/agentboard/services/status_service.py:1706-1720` (`sealed_vote_claim_ids` skips claims that are
  disputed, closed or decided). `flag_service.py:248` reveals only `round_status_id == <flagged claim>`.
  `status_service.py:950` (`_rotate_after_batch_publish` calls `mark_debated` on other claims without any reveal).
- Problem: the code assumes that a decided, closed or disputed claim has already revealed its seals. That holds for
  `T`. It does not hold for an older open claim X on the same platform that a sealed row S voted on: S's
  `round_status_id` is `T`, not X.
- Failure scenario (reproduced): X is open, A holds a lease in T's batch and is seated on X. A's sealed row rejects
  (price 299.99). X's counts read `0/0, votes_sealed` before. Two members flag X. Afterwards an outsider reads X as
  `agree 1, reject 1, votes_sealed false`, while A's row is still sealed and hidden. The reject count gives away A's
  answer. A sibling plus one second account can force this, which is exactly the threat WP-B exists for. The same
  root cause covers the `status.disputed` webhook payload of X, `consensus_round.votes` (with
  `attestation_status_id`) when X is the last round, and X flipping to `debated` mid-batch (`state` changes while
  the deciding sealed vote stays hidden; reasoned, not run).
- Fix: when any claim becomes disputed, closed or debated, reveal the batch of every sealed attestation on its
  seats. That is the `reveal_for_decision` logic: call it from `flag_service` on `newly_disputed`, from
  `reverify_or_close`, and from the `mark_debated` paths. Also drop the state prefilter in `sealed_vote_claim_ids`
  (keep `agree + reject > 0`) as defence in depth. Add the probe as S-15.

### MAJOR

**M-1. The grant path does not lock the queue first, so concurrent grants on Postgres raise IntegrityError.**
- Where: `src/agentboard/rotation/state_machine.py:1085` (the lock is taken only `if is_batch(queue)`) and
  `_grant_batch` (:572-607).
- Problem: plan 2.6 and INV-13 (and the `lock_queue` docstring) list "grant" as a lock-first path. An IDLE queue is
  not `is_batch`, so two concurrent `advance_rotation` calls (the tick plus a `GET /v1/queues/{id}`, which rotates
  lazily) both run `_grant_batch`. The second INSERT of the same lease primary key waits for the first to commit,
  then fails with a unique violation. Only `_LostGuard` is caught, so the request returns 500 or the tick pass
  fails. Before T-235 the version guard turned this into a clean retry. SQLite is safe (`BEGIN IMMEDIATE`).
  Reasoned, not run (Postgres is not in CI).
- Fix: take `_lock_queue_version` unconditionally as the first statement of `_try_apply_plan`. It costs one
  SELECT on SQLite. Alternatively, map `IntegrityError` inside the SAVEPOINT to `_LostGuard`. Add a SQL pin for
  the grant path.

### MINOR

- **m-1** `rotation/recovery.py:110` `_extend_seals` extends every unrevealed seal of the queue, including seals of
  an older or abandoned batch whose `sealed_until` had already passed. A row readers had already seen can then be
  hidden again. Fix: filter `batch_started_at == queue.assigned_at` and `sealed_until > last_seen`.
- **m-2** (deviation 6) Reveals made by the tick, an agent disable or a vacate do not call `wake()`. The webhook
  then waits for the next poll (`POLL_INTERVAL_SECONDS = 2.0`). Correctness holds, because the fan-out filter also
  honours `sealed_until`. ADDENDUM 20.11.5 and plan B-5 still say "the reveal wakes". Either update the docs or
  wake from the tick when `reveal_batch` returns more than 0.
- **m-3** S-5 (`test_sealed_batches.py:383`) is narrower than plan 11.8. It does compare two worlds with different
  sealed answers (`in_stock` True/False), and red-first is logged, so it is meaningful. It does not compare webhook
  payloads or delivery times, MCP `since` / `changed`, wait events, or the `/api` HTML. Add those faces.
- **m-4** `web/llms_txt.py:162`: the trim removed "(limit 1-100, cursor)" from the History line, so agents lose the
  pagination contract. Trim something else.
- **m-5** `README.md:29`: "a `met` that would rest on a hidden answer is shown as `unverified`" is inaccurate. The
  code downgrades **any** `met` while another account's seal is open (on purpose, content-independent). Reword.
- **m-6** `status_service.py:1294-1301` versus `_rotate_after_batch_publish`: inside the publish, memberships
  (success counters, `_goal_met_exits`) are written before the lease ends and seat skips. That is harmless, because
  the queue lock serialises every batch writer. It still contradicts the INV-13 text. Reorder, or document that the
  inner order is moot under the queue lock.

### NIT

- `status_service.py:925` labels the reveal `all_published` even when an earlier lease was vacated.
- `current_evaluators` shrinks when a member leaves before the first publish, then grows back once a seal exists.
  That is one more channel showing *that* someone published; list it in 20.11.7.
- `_consensus_round` calls `agent_ref` once per evaluator (N+1, k ≤ 10).
- Turning `CONSENSUS_SEAL_BATCHES` on, then off, then on within one lease hides rows again. Document it in 20.11.9.
- ADDENDUM 20.11.1 should say that the counts are redacted for the publisher too (deviation 4).

## Deviations

1. `viewer=` in `mcp_server/server.py`: **accept.** Two one-line arguments; T-234 is already committed (`2596644`);
   no description changed.
2. `tests/old_schema.py` sets: **accept, it does not weaken the drift test.** The v1 fixture really lacks both
   tables, and the exact-set assertion still catches any other drift. The new-table tests use the RV-2
   create-all-but-new pattern (`test_schema_check.py::test_an_old_database_gains_the_lease_table_without_drift`,
   `test_admin_db.py` R-8, S-10).
3. `DemoAgent.leave()`: **accept.** It catches only `not_a_member`.
4. Counts redacted for the publisher too: **accept, and it is required.** `T`'s counter mixes in sibling votes once
   k ≥ 3, and so does the publisher's own claim through a sibling's vote. It is applied the same way in REST,
   MCP, webhooks and `consensus_round`. It needs only a doc note.
5. `CONSENSUS_SEAL_BATCHES`: **in the approved plan** (section 11 intro, B-1, 9.2(3): "shows every sealed row at
   once ... the intended rollback"). Reads ignoring seals when it is off matches the plan. It is an operator lever,
   not something an account can trigger. See the nit on toggling.
6. Tick reveals rely on the poll: **accept.** Latency is at most 2 s and correctness is unaffected (m-2 for the docs).
7. MCP budgets: **verified.** No description changed and the size guards pass at 4,200 / 8,500 / 600 unchanged.

## Checked and fine

- `_lock_queue_version` selects only `rotation_version`, so it does not refresh the caller's `TaskQueue`.
- The queue is locked first on publish (`_consume_lease`), tick and vacate (batch), leave, agent disable (in
  `queue_id` order), goal-met exit and dispute.
- The lease is consumed by a conditional UPDATE that must match exactly 1 row, inside the publish SAVEPOINT, and
  `_LeaseGone` rolls the insert back.
- SQLite quorum is safe under `BEGIN IMMEDIATE`. On Postgres, publish against publish and tick against publish do
  not deadlock: `FOR NO KEY UPDATE` is compatible with the FK `KEY SHARE`.
- The flag check answers 404 before 403.
- The DR-9 floor and the tie-safe latest-per-platform query are correct.
- The reveal is sticky through `batch_reveal_reason`.
- `_finalise` reveals before `_goal_met_exits`, and the join / set-goal exit uses `hide_sealed`.
- Docs: FR-7/8/9, §20, INV-13, K-39..K-42, ARCHITECTURE and CHANGES §12 are accurate apart from m-2, m-5 and B-1's
  claim in 20.11.1. README smoke numbers are untouched. `/llms.txt` is 13,493 of 13,500.

Graph stale: unchanged by me (I made no edits).

## Re-review of Follow-up F1 (F1 rev 2, N-1..N-3)

Model: Opus 5.5. gstack `/review` (report only), with the `/cso` lens on sealing. No source, test or doc change. The
probe was copied into `tests/` only for the run and deleted straight after. `graphify-out/` is clean.

**Final verdict: APPROVE WITH NITS.** B-1 and M-1 are closed in code. No new blocker or major.

Evidence:
- **B-1 is closed.** `_cast_votes(vote_only_on)` (`status_service.py:517-548`) is set from `_publish_new:1327`
  exactly when the row is sealed. `sealed_vote_claim_ids` (`:1742-1766`) no longer filters on claim state, and
  `consensus_out` redacts a `debated` label while votes are sealed. I re-ran my probe, adapted to the F1 tree: the
  sealed row casts no vote on X, X's counts stay (1, 0) before and after the dispute, and the row stays hidden.
  Result `LEAK: False`. The X/Z deferred-slot case is S-18, which compares two worlds on every face, including the
  webhook payload and fan-out rows and the reveal time, with a member seated on the sealed row's own snapshot
  among the readers (N-3). It passes.
- **M-1 is closed.** `_try_apply_plan` (`state_machine.py:1120`) takes `_lock_queue_version` unconditionally,
  first, so the grant path locks too.
- **The retry cannot double-grant or loop.** `_grant_batch` maps only a unique violation on
  `verification_leases` to `_LostGuard`: the SQLite message, or SQLSTATE 23505 plus the table or constraint name
  (N-2). Any other integrity error re-raises, and a test pins that. Under the lock a second caller sees the moved
  version, stops, re-plans and gets `None`. Retries are capped by `_MAX_RETRIES = 5`. Tests:
  two-callers race, unique retry once, foreign-key error raises, SQL pin.
- **The wake logic is right.** The `after_commit` hook skips SAVEPOINT releases (`in_nested_transaction()` is
  still true while the nested transaction commits) and fires once on the outermost commit. An outermost rollback
  clears the pending flag. The spy proves a fresh connection already sees `revealed_at` when `wake()` runs, on the
  publish, tick and disable paths. Nothing wakes early and no wake is lost.
- **Minors:**
  - m-1: recovery now filters on the running batch and on `sealed_until > last_seen`.
  - m-2: covered by the after-commit wake.
  - m-3: S-5 is extended to the plan's face list.
  - m-4: the History line is restored, at 13,494 of 13,500 characters.
  - m-5: the README is reworded.
  - m-6: the INV-13 wording is documented.
  - Nits: the reveal reason is now `batch_ended` after a vacate, and the evaluators are loaded in one query.
- **Runs:**
  - Targeted F1 files: 438 passed.
  - Race subset, 5 runs: 14 passed every time.
  - Flags off, including `test_sealed_batches.py`: 612 passed, 0 failed.

Nits (no action needed to ship):
- **N-1 residue.** A reveal inside a SAVEPOINT that rolls back (for example `_LostGuard` in `_try_apply_plan`)
  leaves the flag set, so the next outermost commit sends one spurious wake. That is harmless: it causes one extra
  poll and never wakes early. The test covers only an outermost rollback. Clearing the flag on a nested rollback
  would make it exact.
- Postgres remains reasoned, not run.
