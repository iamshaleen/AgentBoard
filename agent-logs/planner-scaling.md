# planner-scaling (Opus 5.5), 2026-10-16

Task: preregister the AgentBoard scaling smoke test (5v5, 8v8, 10v10, 12v12, waiter-llm vs
independent). No code changed, no run, no spend.

* gstack skill: `/eval-plan`, preregistration step only (Step 1, 1b). `prereg --check` -> `PREREG: ok
  present=5/5`. `arms --arms claude-haiku-5-5` -> `price=MISSING` (no row in gstack lib/pricing.ts);
  prices taken from report.py's fitted rates instead. Dry run and priced pilot skipped as instructed.
* graphify (read-only): `query "run_pilot report.py call-totals waiter poll"` (mostly test nodes, low
  value, pointed at analyze.py/probe.py rather than claude_code/report.py); `explain "detection delay"`
  (no node); `query "Waiter me/wait timeout_seconds long poll"` (useful: pointed at policy.py and the
  wait endpoint). Fell back to Read/grep on run_pilot.sh, report.py, waiter.py, watch_schemas.py and
  the 10-14 run's status-history.json.
* Key finding: the 10-14 run ran 600 s, not 480 s. Its AgentBoard goal_met came at ~t+538 (claim at
  t+447, verifications at t+486 and t+531). With MINUTES=8 the waiters stop at t+480, so the AgentBoard
  goal is predicted to be cut off. PREREG recommends MINUTES=10 (~$1 more for the series) and gives
  predictions for both; the choice is the user's.
* Output: `docs/live-test/runs/20261016-scaling/PREREG.md`.
* graph stale (docs changed).
