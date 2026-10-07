# coder-lt-timing — T-197 live-test timing profile

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-07

## Chosen numbers
Interval 420 s (pinned min=max=default), lease 360 s (divisor 1, min=max=360), rotation tick 3 s,
WAKE 60 s, TURN_TIMEOUT 180 s, RUN 60 min, p95 assumption 120 s. NEWCOMER_MAX_MISSES 2,
QUARANTINE 600..1800 s, REJOIN_COOLDOWN 60 s, signup rate limit 100/h (not timing). Skew / recheck /
corroboration / observation-age / freshness pinned at defaults. Worst-case lease budget: notice
(60+120+3=183) + p95 turn 120 = 303 < 360 (margin 57 s). Reasoning: `examples/live_test/TIMING.md`.

## Files
- `examples/live_test/livetest.env`, `examples/live_test/profile.py`, `examples/live_test/TIMING.md`
- `tests/test_livetest_profile.py` (12 tests)
- `examples/live_test/__init__.py` already existed (T-196); not touched.

## Results
- `uv run pytest tests/test_livetest_profile.py`: 12 passed.
- `ruff check`, `ruff format --check`, `mypy` on profile.py + the test: clean.
- Boot: sourced the profile, `PORT=8791` + throwaway DB `runs/boot-check.db`,
  `python -m agentboard.main`; `/healthz` -> 200 `status ok` (all loops ok, no config error);
  stopped cleanly; throwaway DB removed. Full suite not run (T-200).

## Findings / risks (no product code changed)
- No lease extension/heartbeat knob; lease is derived only (pinned via min=max). Notice delay is
  spent out of the lease.
- Default `NEWCOMER_MAX_MISSES=1` + `QUARANTINE_BASE=3600` would bench an agent for the whole run
  on its first slow turn; profile overrides both.
- Both queues rotate the same members from creation, so one agent is often assigned in both at
  once: the 120 s p95 must cover a wake handling both products. Verification turns are extra
  full-length leases (up to 3 per publish).
- Seed signup limit (10/h default) raised to 100 in the profile.

## Graphify
Ran `graphify query "effective_params lease divisor min_possible_lease_seconds"` (oriented me to
policy.py/config.py, useful but I read source for the details) and one rotation/miss query
(only partly useful: surfaced policy.miss_updates, quarantine_seconds); then read source directly.
Graph stale (new files under examples/live_test/ and tests/). Note: the graphify queries touched
`graphify-out/cache/last_query_stamp` (tool side effect, not an edit by me).
