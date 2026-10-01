- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# fixer-3 log - test fallout of fixer-2's BEGIN IMMEDIATE change + a real flag_service bug

Scope: functional only; no security tests, attack scripts, fuzzing or pip-audit. `src/agentboard/db.py` untouched.
Files edited: `tests/test_rotation.py`, `tests/test_status_service.py`, `tests/test_flags.py`,
`tests/test_demo_agent.py`, `src/agentboard/services/flag_service.py`, this log. (`tests/conftest.py`,
`examples/demo_agent/agent.py` NOT touched.)

## Fix 1 - three deterministic `database is locked` failures (test-only)

Root cause: each test held one open transaction (SQLite now takes the write lock with `BEGIN IMMEDIATE` on the
first statement) while a second session wrote and committed in the same task, to force a lost `rotation_version`
guard. With serialised SQLite writes the second session waits 5 s on `busy_timeout` and errors. That interleaving
only exists on a snapshot-isolated DB (Postgres).

Approach chosen (over a legacy-listener engine fixture or same-session simulated bump): **end the first
transaction with `session.commit()` at exactly the point where the old test had the "open, already read"
transaction, keeping the stale ORM objects (the sessionmaker uses `expire_on_commit=False`), then let the
competing session commit for real.** The guard is therefore still lost for real, in a real second session, through
the real `guarded_queue_update`; nothing is stubbed and no engine without the listeners is needed (so the tests
keep exercising the production engine config). A same-session simulated bump would have replaced the real
competing advance/tick with a synthetic UPDATE, and a legacy engine would test a configuration that no longer
ships. Assertions are unchanged (nothing weakened); each spot has a comment explaining why.

- `tests/test_rotation.py::TestRaces::test_stale_plan_lost_guard_rolls_back_miss_and_quarantine`: `await session_b.commit()`
  after `_compute_plan`, before session A advances. `_try_apply_plan` still returns False; the miss/quarantine
  are counted exactly once (member `consecutive_misses == 1`, `quarantine_level == 1`, `rotation_version == 2`).
- `tests/test_status_service.py::TestIdempotency::test_identical_request_finishing_mid_flight_is_a_replay`: the
  `_max_observed_at` hook does `await session.commit()` before the winner publishes in its own session; the
  loser then trips `not_newer`, replays the stored row (`replayed is True`, one row in the table).
- `tests/test_status_service.py::TestTransaction::test_lost_guard_rolls_back_the_insert_no_orphan_row`: same
  `session.commit()` in the hook before the tick's competing UPDATE; `LeaseExpired`, `hits == 1`, no orphan row,
  membership counters 0, `rotation_version == 1` all still hold.

Before: 3 deterministic failures (`sqlite3.OperationalError: database is locked`). After: `pytest
tests/test_rotation.py::TestRaces tests/test_status_service.py` -> 56 passed.

## Fix 2 - `flag_service._flag` reported a racing flag's count (real bug, source fix)

Root cause: after `session.commit()` the function re-read the row (`session.get(..., populate_existing=True)`) and
returned/logged `refreshed.flags_count` and `refreshed.disputed_at is not None`. Between commit and re-read another
flag can commit, so a caller could be handed somebody else's count (`[1, 3, 3, 4]` instead of `[1, 2, 3, 4]`),
and could be told `disputed=True` for an update that only a later flag disputed.

Change (`src/agentboard/services/flag_service.py`): `flags_count` (the `UPDATE ... RETURNING` value) and
`threshold` are used for the result and for both log records; `disputed` is captured INSIDE the same SAVEPOINT
(`newly_disputed`, or a `SELECT disputed_at` in the same unit, so an update disputed earlier by a lower threshold
is still reported disputed). The post-commit refresh is kept only for the returned `status_update` entity, with a
comment. The API (`operations.flag_status`) only consumes `flags_count`/`disputed`/`threshold`/`newly_disputed`.

Evidence: `tests/test_flags.py::TestDisputeThreshold::test_concurrent_flags_dispute_exactly_once` now passes
unchanged. Added regression `test_result_reports_this_flags_own_count_not_a_later_racers` (deterministic: the
session's `commit` is wrapped so a second flag, which disputes the update, lands right after the first flag's
commit; the first caller must see `flags_count == 1`, not disputed, not newly disputed; the racer sees 2 /
disputed / newly disputed; persisted state is (2, disputed, 2 rows)). Verified it FAILS on the old return
expressions and passes on the fix. This adds 1 test: expected whole-suite total is therefore 1697 (1696 + this).

## Fix 3 - `test_concurrent_run_loops_terminate_with_one_purchase_each` flake (test design)

Diagnosis (instrumented a copy, ~50 % failure locally): the fake `sleep` was instant, so a step budget
(`max_steps=60`) measured how many polls an agent got through in real time. While one agent was blocked on SQLite
I/O for a check + publish, the other two spun through all 60 polls and left before their turn / before the goal
status was verifiable (e.g. `agent-2 steps=60` while agent-1 was still on its first publish; final failure = `len(purchases) != 1`
for the early leavers). The 429s seen in some runs are the same artifact: 60 steps x 2 GETs plus setup exceeds
the default 120 reads/minute in a few milliseconds, the demo honoured `Retry-After` 3 times (instant sleep) and
then raised; once that ended a run (`AgentBoardError: 429 rate_limited`). No defect in
`examples/demo_agent/agent.py` (it correctly waits on Retry-After and loops); not modified.

Fix (`tests/test_demo_agent.py` only):
- new `Lockstep` round barrier used as the agents' fake `sleep`: nobody begins step N+1 until every
  still-running agent finished step N (requests within a round stay concurrent), an `on_round` callback does the
  former `force_due` + price drop every 2nd round (same cadence as before: every 6th sleep of 3 agents). Agents
  that are done call `lockstep.leave()` (in a `finally`) so nobody waits for them. `max_steps=60` is now a
  round budget that a fast agent cannot burn.
- `rate_limit_general_read_per_minute` lifted via `monkeypatch.setattr(get_settings(), ...)` (existing precedent
  in `tests/test_mcp_tools.py`): the test compresses minutes of polling into ms; a real agent sleeps between
  polls and honours `Retry-After`.
- the whole `gather` is wrapped in `asyncio.wait_for(..., 60)` (real time) so a genuine deadlock fails instead of
  hanging. All assertions unchanged.

Before: 5 failed of 12 (and 5 of 10 in the instrumented copy). After: 60/60 consecutive single-test runs with
the final file (acceptance was 40), plus 15/15 in the whole `tests/test_demo_agent.py` module.

## Gate

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `118 files already formatted`
- `uv run mypy src` -> `Success: no issues found in 64 source files`
- `uv run mypy tests/test_rotation.py tests/test_status_service.py tests/test_flags.py tests/test_demo_agent.py`
  -> `Success: no issues found in 4 source files`
- demo test, 60 consecutive single-test runs: `pass=60 fail=0` (script `loop_demo.sh` in the scratchpad)
- named 5 tests x3: `5 passed` x3
- whole suite x3: see results below.

## Whole-suite results (`uv run pytest -q -p no:cacheprovider`, three consecutive runs; logs `fixer3_full{1,2,3}.log`)
```
1697 passed, 17 skipped, 5 warnings in 55.65s
1697 passed, 17 skipped, 5 warnings in 57.11s
1697 passed, 17 skipped, 5 warnings in 58.64s
```
0 failed in all three. 1697 = the expected 1696 + the one regression test added in Fix 2 (17 skipped unchanged).

## Residual notes
- No residual flake observed. The three lock-related tests now model the "concurrent writer" by ending the first
  transaction (documented in comments); if the project ever wants the true overlap it needs Postgres.
- Post-commit `session.get(..., populate_existing=True)` in `flag_service._flag` is kept for the returned
  `status_update` entity only; that entity may reflect a racing flag (the numeric fields no longer do).
