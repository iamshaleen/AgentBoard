# coder-t235: WP-A (parallel verification turns) and WP-B (sealed batch answers)

Model: Sonnet 5.5 (`claude-sonnet-5-5`), one coder, no sub-agents, nothing run in parallel with another
agent. Plan: `docs/PLAN_T235_parallel_verification.md` (revision 6 and every review section, the latest
wins). Worktree: `agentboard-capability-assessment-a3119d`. No branch, commit or push. T-236 (the model field)
not started.

gstack: none of the listed skills fits "implement an approved plan" (`/qa-only`, `/review`, `/cso` belong to the
verifier and reviewer). graphify: one `graphify query "_pick_validator _reassign current_assignee_id holds turn"`
(helped: confirmed the `_reassign` / `_try_apply_plan` / `predict_next` neighbourhood; the plan's file:line
anchors and Read did the rest). `graphify-out/cache/last_query_stamp` was restored after the query. **Graph
stale** (code and docs changed; only a graphify-runner refreshes it).

## Red first

WP-A, written against the unchanged code (only the two `Settings` fields added):

| file | red | reason |
|---|---|---|
| `tests/test_policy.py` T-1 (`TestVerificationBatchSize`) | 12 failed | `AttributeError: no attribute 'verification_batch_size'` |
| `tests/test_consensus.py` T-2/T-3 (`TestParallelRounds`) | 4 failed | one assignee instead of two; second publish `NotYourTurn` |
| `tests/test_status_trust.py` T-12 | 2 failed, 1 passed | sibling publish rejected / `_latest_per_platform_rows` returned both tie rows; the replay-before-batch pin passes by design |
| `tests/test_me_worker.py` T-15 | 1 failed, 1 pin passed | `assert 1 == 2` turns |
| `tests/test_wait_for_change.py` T-15 | 1 failed, 1 pin passed | `[True, False, False] == [True, True, False]` |
| total | **20 failed**, 505 passed (these five files) | |

The two statement-count pins (R-6) were measured on the unchanged code: `whoami` 8 statements, one wait
snapshot 7.

WP-B, written against WP-A (only `consensus_seal_batches` added): `tests/test_sealed_batches.py` S-1 (2),
S-2 (2), S-5, S-12: **6 failed**: A's row (`SEALED-REF-...`, its id and its promo text) visible on REST
latest to B, to a second account and to the proposer; the claim's counters showed A's vote and `latest_status`
was A's row; `KeyError 'votes_sealed'`; B's `latest` body differed between the "in stock" and "out of stock"
worlds; the sealed row's `status.published` was fanned out before any reveal; no `sealed_updates` table.

## Work per plan point

| point | done |
|---|---|
| C-1 config | `consensus_parallel_verification`, `consensus_seal_batches` (+ `.env.example`, config tests) |
| C-2 model | `models/verification_lease.py`, `LeaseEndReason`, exports |
| C-3 policy | `policy.verification_batch_size` |
| C-4 grant | `_pick_validators(limit=k)`, `_grant_batch` (stale rows `abandoned`, leftover rows of the same seat replaced), flag gate in `_batch_size` |
| C-5 helpers | `is_batch`, `batch_lease_filter`, `open_batch_leases`, `batch_members`, `holds_assignment`, `holds_turn`, `lock_queue` (`FOR NO KEY UPDATE`, none on SQLite), `_lock_queue_version` (locks without refreshing the caller's object, so the rotation guard still works), `end_leases` |
| C-6 miss/vacate | `_plan_batch` (R-5 i and ii, per-lease B1, S6), `_Plan` fields, `_try_apply_plan` in INV-13 order |
| C-7 prediction | `predict_next` returns `None` in a batch |
| C-8 publish | batch authorisation, `_consume_lease`, DR-9 floor (`created_before`), `_rotate_after_batch_publish`, tie-safe `_latest_per_platform_rows`, `exit_member_if_goal_met` ends only its own lease |
| C-9, C-9b, C-10, C-11 | `holds_turn` in `_membership_worker`, `get_me`, the wait snapshot, `routes.py`; `current_evaluators`; demo agent reads `/v1/me`; `rotationView`, round view and strings in the console |
| C-12 | `/llms.txt` 13,496 -> 13,493 (trimmed 3 low-value phrases), `/skill.md` 3,981 of 4,000 |
| C-14 | re-measured after WP-A and after WP-B: raw 4,962 / 10,709, model-facing 4,198 / 8,402, unchanged (no tool description was touched), so no cap was raised |
| RR-1/RR-2 | `lock_queue` first in `leave`, `set_disabled` (queue_id order), `exit_member_if_goal_met`, `flag` |
| B-1..B-8 | `SealedUpdate`, `RevealReason`; seal write (sticky); `reveal_batch` / `reveal_round` / `reveal_for_decision` at the three reveal points + recovery `sealed_until`; `visible_filter`, reader-aware `latest` / `history` / evaluation, `sealed_pending`, `votes_sealed`; flag 404 before 403; webhook deferral and payload; schemas, MCP view, console; docs |
| docs | REQUIREMENTS FR-7/8/9, DESIGN_ADDENDUM section 20 + INV-13 + notes + K-39..K-42 + config rows, ARCHITECTURE pointer, README (first person, no smoke numbers touched), CHANGES_vs_main section 12 |

## Deviations (point, plan, what I did, why)

1. `src/agentboard/mcp_server/server.py` (plan: do not touch, to avoid a clash with T-234). T-234 is already
   committed (`2596644`), and the sealed faces need the reader's id in `get_queue` and `get_status_history`: two
   one-line edits (`viewer=principal.user_id`). No description changed.
2. `tests/old_schema.py` (plan: untouched). Not used as the drift fixture for T-18/T-25/S-10 as planned, but its
   frozen expected-drift sets list every table added since v1.0 as `missing_table`, so the two new tables had to
   be added (`PARALLEL_VERIFICATION_EXPECTED_DRIFT`; counts 79 -> 81, 41 -> 43 in `test_schema_check.py`,
   `test_admin_db.py`).
3. `DemoAgent.leave()` ignores `not_a_member` (it is documented "best effort"): with batches the last agent can
   leave by the goal-met exit before it calls leave; `test_concurrent_run_loops_terminate_with_one_purchase_each`
   exposed it.
4. Signatures: `ops.get_queue` / `ops.get_status_history` and `status_service.latest` / `history` take a required
   keyword `viewer` (a user id, or `status_service.EVERYTHING`), so a face that forgets the reader is a type
   error. Seven existing test calls pass `EVERYTHING`.
5. Counts and vote list are redacted for **every** reader, the sealed row's publisher included (plan 11.1:
   "sealed from every account except its publisher's"): a counter mixes in the siblings' votes, so showing it to
   the publisher would leak them. The answer/row itself is shown to its publisher as planned.
6. `CONSENSUS_SEAL_BATCHES=false` also makes **reads** ignore existing seals (`effective_viewer`, the evaluation,
   the fan-out filter, the flag check), so the flag is the "shows every sealed row at once" rollback of 9.2 (3),
   not only "no new seals".
7. `status.sealed` / `status.revealed` are logged at write time inside the SAVEPOINT, not after the commit.
   Tick-driven reveals (deadline, last lease vacated) rely on the delivery worker's poll for the webhooks (B-5
   says "the reveal calls wake()"): `wake()` is called after publish, dispute, leave from a batch and a join /
   set-goal exit that left. Reads need no wake (`sealed_until`).
8. The `met` downgrade query runs only when the evaluation says `met` (one extra statement only then), and the
   sealed-vote check in `statuses_out` only for open claims that hold a vote, so a queue without seals keeps its
   statement count (S-10 asked for "unchanged except one NOT EXISTS subquery").
9. The pytest marker `serial_rounds` is registered in `pyproject.toml`; 16 existing tests that pin the serial
   assignment carry it (flag off), each with a batch twin.
10. S-12 uses six members (five left a scenario with no non-leaseholder voter in some orderings).

## Pin list (existing tests that changed, all justified; none deleted or weakened)

Flag pinned off (`@pytest.mark.serial_rounds`, comment "flag-off path, T-235"): `test_consensus.py` 12
(`TestWorkedExamples` 5, `TestRounds` 7), `test_consensus_debate.py` 4, and by `monkeypatch` of the setting
`test_consensus_api.py::test_status_consensus_and_round_shape_then_the_outcome` and
`...::test_latest_keeps_the_proposers_evidence_after_a_non_deciding_vote` (twin:
`test_a_sealed_batch_answer_withholds_met_and_says_why`). Incidental: `current_evaluators` / `votes_sealed` added
to expected key sets and untrusted-field lists (`test_html_ui`, `test_rest_api`, `test_ui_stub`,
`test_consensus_api`), `viewer=` arguments (`test_status_service`, `test_consensus`, `test_consensus_debate`),
drift counts (deviation 2).

## Commands and results (final tree)

| command | result |
|---|---|
| `uv run pytest --cov=agentboard --cov-fail-under=85 -q` | **3,657 passed, 17 skipped, 0 failed**, coverage **96.53 %** (gate 85 %), 422 s |
| `uv run ruff check .`, `ruff format --check .`, `mypy src tests examples` | clean (221 files) |
| `uv lock --check` (root and `examples/live_test`) | clean |
| `cd examples/live_test && uv run pytest -q` | **253 passed** (253 before) |
| `uv run pytest -q tests/test_rotation_simulation.py` | 18 passed, **17 skipped** (the DEFERRED S1-S4 family, unchanged, not un-skipped) |
| `node --test tests/test_ui_js/*.test.mjs` | 239 pass (also run by `tests/test_ui_js_runner.py`) |
| the whole suite with `CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false` | 3,645 passed, 12 failed: all 12 are new T-235 tests that need a batch (11) or the added batch assertion in the demo-agent test (made conditional on the flag afterwards). Every pre-existing test passes with the flags off: behaviour parity. |
| scratch server probe (not in the plan; my own check) | `python -m agentboard.main` on port 8765, throw-away DB, `QUEUE_MIN_INTERVAL_SECONDS=30`, `VERIFICATION_RECHECK_SECONDS=30`, 3 demo agents: exit 0; server log shows `rotation.assigned mode=verify_batch batch_size=2`, two `status.sealed`, `status.revealed count=2 reason=decided`, `status.consensus_decided corroborated agree=2`, no miss. Stopped by its exact PID (76007), DB removed. |

Green counts by area (new tests): policy 12, `TestParallelRounds` 21, batch observation floor 3, INV-12 brute
force x3 positions, 2 out-of-order decider tests, `test_sealed_batches.py` 24 (S-1..S-14), recovery 1, goal-met
exit 2, debate 1, API 2, HTML 1, waiter 1, me/wait 4, schema/admin 2, SQL render 1, JS 4, agent view 3,
skill/llms 2, webhook payload 1, simulation S9/S10 x2 flags + S9c + S11 x2.

Baseline note: one run of the unchanged tree (before my edits to `src`) failed once in
`tests/test_webhook_delivery.py::TestDeliverySuccess::test_payload_carries_no_secret_material_or_internal_ids`
(`IndexError` on an empty recorder; a time-of-day dependent flake near 00:57 UTC); it passed in 3 isolated
runs and in every later full run.

## For the code reviewer (look closely)

* `status_service._publish_new` batch path (`_consume_lease`, `_seal_row`, `_rotate_after_batch_publish`) and
  `state_machine._plan_batch` / `_try_apply_plan` ordering and the `_lock_queue_version` comparison (it must
  not refresh the caller's `TaskQueue`, or the rotation guard would pass on stale plans).
* The reveal points: `_finalise` (all decided claims), `reverify_or_close` (closed), flag (disputed), last
  publish, tick plan, goal-met exit of the last lease, recovery `sealed_until`.
* Reader faces: every read passes a `viewer`; deviation 5 (counts redacted for everyone) and 6 (the flag also
  governs reads).
* Postgres is reasoned, not run: only the SQL text of the lock is pinned.


## F1 follow-up (code review): F1-1..F1-10, revision 2, N-1..N-3

Model: Sonnet 5.5 (`claude-sonnet-5-5`), one task at a time, no parallel agents. gstack: none fit (implementation
from an approved plan). graphify: not used for orientation (known files); **graph stale** (code and docs changed,
`graphify-out/` untouched).

**Changes.** FV-1/B-1: a sealed row votes only on its own claim `T` (`_cast_votes(vote_only_on)`), plus defence in
depth (`debated` reads `pending`/`unverified` while `votes_sealed`, in `consensus_out`, `statuses_out`,
`webhooks.sender.build_event`). FV-2/M-1: `_try_apply_plan` takes the queue lock unconditionally; the grant's lease
flush catches only a unique violation of `verification_leases` (SQLite message or SQLSTATE 23505, driver
independent, N-2), logs `rotation.grant_conflict` and retries through `_LostGuard` (at most 5). FV-3/N-1: reveals
wake the delivery worker after the outermost commit via `consensus.register_reveal_waker` (a SAVEPOINT release is
skipped; a rolled-back reveal never wakes). F1-3: recovery extends only the running batch's seals that were still
sealed at the last heartbeat. F1-6: History line restored "(limit 1-100, cursor)", guide 13,494 <= 13,500. F1-7
README reworded. F1-9: reveal reason `batch_ended` when an earlier lease was vacated or goal-met; evaluators in one
query; docs 20.11.1/7/9, 20.16 and ADDENDUM 1.8 (INV-13 wording, FV-5), 18.3.2 note, CHANGES_vs_main. N-3: S-18
includes a member seated on the sealed row's own snapshot.

**Red first (before the fix).** S-15, S-16, S-18: 3 failed (S-17 pin passed); M-1 unique-retry test failed (FK-raise
and SQLite race passed as pins; SQL-text pin errored at collection); wake tests 4 failed; F1-3 recovery test failed;
History line test failed; vacated-reveal-reason test failed. All green after.

**FV-6 pinning.** New marker `parallel_rounds` (pyproject) with autouse fixture `_pin_parallel_rounds` in
`tests/conftest.py` (sets both env flags true and clears `get_settings` cache). Pinned: `tests/test_sealed_batches.py`
(module), `tests/test_consensus.py::TestParallelRounds`, `tests/test_me_worker.py::TestParallelBatchTurn`,
`tests/test_consensus_api.py::test_a_parallel_batch_names_every_evaluator` and
`::test_a_sealed_batch_answer_withholds_met_and_says_why`,
`tests/test_html_ui.py::test_every_leaseholder_of_a_parallel_batch_is_told_it_is_its_turn_to_check`,
`tests/test_waiter.py::test_two_waiters_of_one_parallel_batch_each_start_a_verification_session`. Flags-off full
run (`CONSENSUS_PARALLEL_VERIFICATION=false CONSENSUS_SEAL_BATCHES=false`) found exactly these 5 env-dependent
tests; after pinning, those files re-run flags off: 291 passed, 0 failed. Other T-235 tests use `settings_factory`
(defaults, env cleared) or explicit flags, so they do not read the environment.

**Deviation.** The wake hook had to ignore SAVEPOINT commits (`after_commit` also fires for them); not a change of
any binding decision. Final gate numbers: see the report to the caller.
