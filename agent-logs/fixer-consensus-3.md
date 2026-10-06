Model (actually ran): claude-sonnet-5-5

# fixer-consensus-3 - T-186 (backend consensus, §18.11 + plan-review B-1..B-3, S-1, S-4) and T-189 (§18.11.12)

Graphify: `graphify query "consensus quorum status_service" --budget 1500` returned test-fixture noise (the graph
predates §18); I fell back to Read/Grep for everything. No other graphify queries. Graph stale for: policy.py,
rotation/{consensus,state_machine}.py, services/{status,flag,membership}_service.py, models/*, api/{schemas,operations}.py,
webhooks/sender.py, web/{llms_txt.py,templates/queue.html}.

## T-186
| Item | Change | Tests |
|---|---|---|
| SL-1 strict majority, debated, one re-verification | config knobs `consensus_min_agree` (2, 1..10), `consensus_max_reverifications` (1, 0..2); policy: `consensus_majority/required/outcome/outcome_at_end/rechecking`, `consensus_state` debated, `round_continues` open debated; new `rotation/consensus.py` (`select_validators`, `reverify_or_close`, `LogRecord`); `_rotate_after_publish` + `_reassign` apply re-verification; models: `consensus_attempt/debated_at/closed_at`, `status_validators.attempt` in PK + UNIQUEs; `Verification/ConsensusState.DEBATED`; DTOs; `/llms.txt` sentence | test_policy.py tables; test_consensus.py (rewritten §18.3.3 examples); tests/test_consensus_debate.py (tie, second debate final, skipped reasons, sybil split both orders, min_agree 1, attempt-2 flip scope, concurrency) |
| SL-2 / B-1 arc pin | `status_service._arc_offset`, `policy.same_value` (promo ignored) | TestArcPinning |
| SL-3 | `can_inherit` also needs `corroborates(new, root)` | test_policy (policy level only; no service-level chain test) |
| SL-8 | `eligible_filter/reliable_filter(now, *, verified_only)` required; `is_eligible/is_reliable(..., verified_only, user_verified)`; all callers pass `settings.email_verification_required` (status_service, rotation, flag_service, membership_service) | TestVerifiedOnly; 96-row SQL/Python parity |
| CR-10 | `build_event` docstring | `test_webhook_retry_reports_consensus_at_send_time` |
| B-2 | every write carries the attempt; re-verification flips attempt first | late-vote and concurrent-debate tests |
| B-3, S-1, S-4 | proposer excluded, offset `#attempt+1`, debates decided after rotation; S-1 `agree*2 >= v` when `required <= v`; `rechecking` from claim age (not `active`) | covered by the debate tests (no dedicated B-3 / S-4 tests) |
Schema: status_updates + 3 columns, CHECK widened; status_validators + attempt (PK, UNIQUEs). DTO: `ConsensusOut.attempt/rechecking`; `ConsensusRoundOut.attempt/rechecking/earlier_attempts`, `ConsensusAttemptOut`, state literal + `debated`; webhook consensus block same.

## T-189
| Item | Change | Tests |
|---|---|---|
| 1 arc pin per proposer | `_arc_offset` filters same proposer, SQL value band (`_value_band`), exact `same_value` in Python, oldest first, no cap | test_arc_pin_is_per_proposer, ..._finds_own_refusal_behind_many_older_refusals, test_stock_only_claims_of_different_users_are_not_coalesced, test_arc_pin_band_matches_same_value (bases 10000/400/50/3/1: superset, `lo`/`hi` pin, `lo-1`/`hi+1` do not); retry test inverted to same account |
| 3 NEW-3 deferred slot | `task_queues.deferred_round_status_id`; `offer_slot`, `take_deferred`, `mark_debated`, `has_open_validator` in rotation/consensus.py; debated claim takes the pointer, own new round deferred; waiting debated claim uses the slot; taken when the pointer clears (publish and `_reassign`); `rotation.deferred_round_dropped` log | TestDeferredRound (5 named + displacement test); DDL test in test_models.py |
| 6 CR-15 | per-vote nested SAVEPOINT, rolled back unless both rowcounts are 1 | test_vote_row_and_counter_are_atomic |
| CR-17 | `/llms.txt` sentence (file 13443 chars, other wording trimmed) | test_llms_txt.py |
Schema delta: `task_queues.deferred_round_status_id` String(36) NULL; drift counts 76 (old v1) / 37 (pre-18); needs `db-reset-dev --force`.

## Known gaps
- A waiting claim dropped as `stale` from the slot stays `debated` and open, so `consensus.rechecking` stays true until W.
- No service-level test for SL-3 chain drift, or dedicated B-3 / S-4 tests.
- Healthz-shape assertions in test_schema_check.py / test_models.py were red from fixer-accounts-5's parallel `/healthz` fields (not my files).
