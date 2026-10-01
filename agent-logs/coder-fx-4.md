- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-fx-4 log — FX-4 Status trust & flags (T6 Wave 2)

## Task
Implement only FX-4 of `docs/FIX_PLAN.md` (binding: `docs/DESIGN_ADDENDUM.md` §3). Owned files:
`src/agentboard/services/status_service.py`, `src/agentboard/services/flag_service.py`,
`tests/test_status_service.py`, `tests/test_status_trust.py`, `tests/test_flags.py`.

## Status: implementation + tests DONE (milestone 1). Remaining: final verification output + report.

## Decisions
- `publish` returns `PublishResult(status_update, replayed)`; order: normalise/validate payload shape ->
  idempotency lookup -> queue/assignee/lease authz -> membership active + agent not disabled -> observation
  rules (`in_future`, `too_old`, `before_turn`, `not_newer`) -> ONE SAVEPOINT (INSERT first, corroboration
  scan, `policy.publish_success_updates` on the publisher, guarded queue transition) -> commit.
- INSERT is deliberately the SAVEPOINT's first statement (takes SQLite's write lock before any read in the unit).
- Idempotency: replay found before authz; a concurrent identical request that finishes mid-flight is resolved
  as a replay on `NotYourTurn`/`LeaseExpired`/`StaleObservation` (real race found by a 150-iteration loop,
  fixed, deterministic regression `test_identical_request_finishing_mid_flight_is_a_replay`) and on the
  UNIQUE `IntegrityError`.
- Goal evaluation only via `policy.evaluate_goal`; service loads latest-per-platform rows (cap
  `LATEST_BY_PLATFORM_MAX`), returns `GoalEvaluation(reached, status, evidence_status_id, latest_by_platform)`
  where `latest_by_platform` = fresh rows only.
- Flags: own-update / joined_after_update / window / duplicate; threshold from `policy.dispute_threshold(E)`;
  `disputed_at` set once by `UPDATE ... WHERE disputed_at IS NULL` (`FlagResult.newly_disputed`).
- Denied publishes/flags log `publish.rejected` / `flag.rejected` (WARNING, structured extras `code`, `reason`,
  ids; no secrets); `status.published`, `status.corroborated`, `publish.replayed`, `flag.created`,
  `status.disputed`, `status.pruned`.

## Assumed FX-3 interface (ONE function: `status_service._rotate_after_publish`)
- `rotation.state_machine.count_other_eligible(session, queue_id, *, exclude_agent_id, now) -> int` (present now).
- `rotation.state_machine.guarded_queue_update(session, queue, updates) -> bool` (unchanged).
- Publish writes queue columns `current_assignee_id=None, lease_expires_at=None, assigned_at=None,
  worker_state=IDLE, next_check_due_at, pending_verification_status_id`; FX-3's `advance_rotation` treats a
  non-null `pending_verification_status_id` as a Verification turn (confirmed in state_machine.py).
- Publisher membership success update comes from `policy.publish_success_updates` applied by FX-4.
- Module imports `agentboard.rotation.state_machine` as a module (no name imports).

## Deviations
1. Disputed candidates are skipped in the corroboration scan (§3.5 spirit: a disputed claim must not vouch).
2. `before_turn` uses `assigned_at`, falling back to `lease_expires_at - lease_seconds` if NULL.
3. `FlagResult` gains `newly_disputed`; `publishers_24h` returns every requested id (0 default).
4. Corroboration scan `limit` applies after the different-agent / window / not-disputed filters.
5. Old `goal_reached(update, membership)`, `FLAG_DISPUTE_THRESHOLD`, `is_disputed` removed (no shims).

## Pre-fix evidence (original tree snapshot, `$SP/fx4/prefix_fx4.py`, PYTHONPATH=orig/src)
```
BL-3  lone assignee price=1: victim goal_reached = True
BL-9  publisher flags its OWN update -> 1 flag counted (no error); one more flag -> disputed = True
BL-3  after dispute, victim goal_reached still = True
BL-9  60-member queue, TWO Sybil flags -> disputed = True
BL-9  member who joined AFTER the update can flag it -> flags_count 3
BL-4  23h30-old observation sent as +23:30 ACCEPTED, stored instant shifted
CR-2  +05:30 instant -> read back 2026-09-29T04:37 vs sent 23:07Z: same instant? False
BL-12 price=1 OUT OF STOCK -> goal_reached = True ; 23h-old observation -> True
BL-17 retry of the same publish -> NotYourTurn
BL-4  replay of a 20 h old observation for the same platform ACCEPTED
BL-11 publish with 4 members = 10 statements, 31 members = 74 statements
```
New tests exercise the same sequences (they cannot run on the old API). Mutation checks (each killed by the
intended test): removing before_turn, not_newer, different-agent filter, disputed-candidate skip, verification-turn
guard, key-reuse hash check, self-flag, joined_after, flag window, sticky disputed_at, replay-on-StaleObservation,
corroborated_by pointer, lease-expiry check.

## Files
Changed: `src/agentboard/services/status_service.py`, `flag_service.py`, `tests/test_status_service.py`.
Created: `tests/test_status_trust.py`, `tests/test_flags.py`.

## Verification
(see final report / appended below)

### Owned-file gate (final)
```
$ uv run ruff check <5 owned paths>            -> All checks passed!
$ uv run ruff format --check <5 owned paths>   -> 5 files already formatted
$ uv run mypy status_service.py flag_service.py -> Success: no issues found in 2 source files
$ uv run mypy tests/test_status_service.py tests/test_status_trust.py tests/test_flags.py
                                                -> Success: no issues found in 3 source files
$ uv run pytest tests/test_status_service.py tests/test_status_trust.py tests/test_flags.py -q  (x3)
                                                -> 102 passed (x3, ~2.6 s)
concurrency subset (-k "concurrent or race or mid_flight") looped 100x: all green
$ python -c "from agentboard.app import create_app; create_app()" -> ok
```

### Expected failures in files I do not own
- `tests/test_rotation.py`: collection ImportError (`pick_next` removed) — FX-3 (not caused by FX-4).
- `src/agentboard/api/operations.py` still calls removed `status_service.goal_reached(...)`,
  `flag_service.is_disputed(...)`, tuple-unpacks `flag()` and `publish()` results: every REST/MCP publish, flag and
  latest test (`test_rest_api.py`, `test_mcp_tools.py`, `test_html_ui.py`, `test_error_format.py`,
  `test_demo_agent.py`) that touches those paths fails until FX-5 (DTOs, `PublishOut.replayed`, `goal_status`).
  Also `webhooks/sender.py` inline fan-out expectations (FX-6).
