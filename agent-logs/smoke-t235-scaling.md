# smoke-t235-scaling (verifier, Opus 5.5 orchestration of Haiku 5.5 live runs, 2026-10-19)

User request (verbatim, relayed by the coordinator): "run the test with 8 vs 8, 10 vs 10 and 12 vs 12 as well".
These are paid runs on the same T-235 tree as `agent-logs/smoke-t235-5v5.md`: HEAD 2596644 plus the uncommitted
T-235 changes (`git diff | shasum` 52f16ab8c06d). They ran one after another, compared with
`docs/live-test/runs/20261016-scaling/run-{8,10,12}v*` and with the 20261019 5v5 run.
Spend guard: stop if a run looks like costing more than 2x its 20261016 counterpart ($0.49 / $0.55 / $0.68).

Model of this verifier: Opus 5.5. Agents: `claude-haiku-5-5`. gstack `/qa-only` (report only), as in the earlier smoke runs.

## Charters (written before the runs)

| # | Contract | Expected |
|---|---|---|
| S1 | Settings | `meta.json` equal to the 20261016 counterpart apart from t0/end (waiter-llm, 10 min, 7-min schedule, pilot30.env, preload on); both T-235 flags True |
| S2 | Parallel batch | one `rotation.assigned mode=verify_batch` with 2 validators and overlapping verification hooks; detection about 40 s below the phase-adjusted 20261016 figure |
| S3 | Cost | AgentBoard cost flat in N (about $0.08); independent cost linear in N; AgentBoard share falls with N |
| S4 | Sealing | `status.sealed` then `status.revealed`; `goal_met` for all N; 0 wrong readings/statuses |
| S5 | Errors | 0 5xx, 0 IntegrityError, lock or grant-conflict lines, idempotency rejections counted |
| S6 | Independent | every stop on a full GOAL_MET line after t+420; 0 early stops |
| S7 | Cleanup | server/store stopped by PID after each run; ports 8794/8100 free before the next run |

Driver (scratchpad `run_one.sh N`): moves the previous throwaway DB, `agents.json` and change log to the scratchpad,
starts the server (pilot30.env) and store (realistic, 7-min schedule) by exact PID, runs
`AB_MODE=waiter-llm AB=N SOLO=N MINUTES=10 SCHEDULE=…7min-goal.json run_pilot.sh`, then stops both by PID and checks the ports.

## Verdict

**PASS at every N.** Each run had one concurrent verification batch of 2 validators. Sealing logged sealed, then
revealed, then decided. `goal_met` reached all N agents. There were no 5xx, IntegrityError, lock or grant-conflict
lines. AgentBoard cost stayed flat (about $0.08). With the first-turn gap taken out, detection is about 37-40 s faster
than 20261016 at every N.

## Runs (sequential; each `meta.json` equals its 20261016 counterpart apart from t0/end, checked with `diff -S`)

| N | Run folder | Server / store PIDs | Artefacts |
|---|---|---|---|
| 8 | `~/agentboard-smoke/runs/20261019T122948Z` | 23923 / 23924 | `docs/live-test/runs/20261019-t235-scaling/run-8v8/` |
| 10 | `~/agentboard-smoke/runs/20261019T123809Z` | 34704 / 34705 | `…/run-10v10/` |
| 12 | `~/agentboard-smoke/runs/20261019T124631Z` | 47752 / 47753 | `…/run-12v12/` |

Each folder holds summary.md, metrics.json, call-totals.json, status-history.json, events.log, changes.jsonl, meta.json,
RUN_FOLDER and server.log. The secret scan found 0 hits. `run-5v5/` is a copy of `docs/live-test/runs/20261019-t235-5v5/run-5v5/`,
so the new series has the same four configs as 20261016. `compare.py docs/live-test/runs/20261019-t235-scaling` wrote
`metrics.md`, `metrics.csv` and `charts/*.svg` (7 charts). Both flags printed True before every run. After every run, both
PIDs were stopped, the ports were free, and run_pilot had removed its secret files. Spend guard: the t+300 checks were
$0.33, $0.38 and $0.44, and every run finished within 1.03x its 20261016 counterpart.

## (1) Verification batch and detection

| N | Batch (server log) | Verification hooks (waiter, t+) | First turn after drop: phase | Publish | Wait | Batch | Corroboration | Median detection | 20261016 |
|---|---|---|---|---|---|---|---|---|---|
| 5 | verify_batch size 2 at 11:04:10.919 | ab-2 463.6-475.0, ab-3 465.3-472.0 | 6.9 s | 6.5 s | 30.0 s | 7.5 s | same commit | **52 s** | 98 s |
| 8 | size 2 at 12:37:39.736 | ab-3 469.5-480.0, ab-6 469.9-483.0 | 9.8 s | 7.6 s | 30.3 s | 11.1 s | same commit | **60 s** | 86 s |
| 10 | size 2 at 12:46:02.861 | ab-1 469.4-480.0, ab-10 471.1-480.0 | 10.3 s | 8.8 s | 30.0 s | 7.5 s (the two publishes were 25 ms apart) | same commit | **58 s** | 89 s |
| 12 | size 2 at 12:54:44.631 | ab-1 488.5-500.0, ab-3 489.0-502.0 | 27.8 s | 10.1 s | 30.1 s | 8.8 s | same commit | **78 s** | 98 s |

Phase is the time from the store change (`changes.jsonl`) to the next `rotation.assigned mode=regular`. At 12v12 a turn
published $89.99 2.3 s before the drop, so the next turn came almost a full cadence later.

The waiter hooks overlap at every N, so the verification turns ran at the same time. Detection minus phase:
T-235 45 / 50 / 48 / 50 s, against 20261016 about 85 / 86 / 84 / 87 s (phases there were about 13 / 0 / 5 / 11 s,
from the waiter turn starts). That is **about 37-40 s saved at every N**, as the plan predicted (39.7 s). What remains
is the phase, one regular turn (7-10 s), the 30 s recheck wait and one verification turn (7-11 s). None of these grow with N.

## (2)-(3) Cost, share and store visits (token-priced, report.py / compare.py)

| N | AB tokens | AB $ | Indep tokens | Indep $ | AB share | AB visits | Indep visits | 20261016: AB $ / indep $ / share / indep visits |
|---|---|---|---|---|---|---|---|---|
| 5 | 3.33M | 0.082 | 9.16M | 0.265 | 31.1% | 14 | 74 | 0.083 / 0.238 / 34.9% / 66 |
| 8 | 3.54M | 0.085 | 14.34M | 0.418 | 20.3% | 14 | 119 | 0.076 / 0.417 / 18.2% / 119 |
| 10 | 3.34M | 0.074 | 17.99M | 0.513 | 14.5% | 14 | 148 | 0.074 / 0.480 / 15.4% / 137 |
| 12 | 3.43M | 0.075 | 21.72M | 0.618 | 12.1% | 14 | 178 | 0.076 / 0.599 / 12.7% / 171 |

Every run had 14 AgentBoard turns (2 of them verification) and 14 store visits, the same as 20261016. The independent
group cost about $0.051-0.053 per agent at every N. It ran a few more sessions than in 20261016 because no agent stopped
early (T-233; 20261016 had early stops at 5, 10 and 12).

## (4) Sealing

At every N the server logged `status.sealed {revealed:false}` at each validator publish, then
`status.revealed {count:2, reason:decided}`, `status.consensus_decided` (quorum: agree 2, reject 0, 3 validators,
required 2) and `membership.goal_met_left {count:N}`, all in the deciding commit. All N waiters printed GOAL_MET
(8: t+479-483; 10: t+477-480; 12: t+497-502). There were 0 wrong readings and 0 wrong published statuses in the AgentBoard
group. Limit: the sealed windows lasted 3.5 s, 25 ms and 0.3 s, and no other account read the queue during them (only
the publisher's own POST appears in the access log), so the hiding was not tested by a live reader. The order and the
reveal reason are confirmed.

## (5) Errors and anomalies

- HTTP: POST /mcp only 200/202; GET /mcp 14x 405 per run (the expected SSE refusal); REST all 2xx. 0 5xx.
- 0 tracebacks, 0 IntegrityError, `database is locked` or `OperationalError` lines, 0 `rotation.grant_conflict`, and 0 lease expiries on
  the kettle queue at every N. All lease expiries are on the nimbus-lamp queue, which has no agents.
- **Idempotency-key rejections came back at small scale:** one in 8v8 (ab-1 at t+11; it retried without the key in the same turn
  and the publish succeeded) and one in 10v10 (ab-10 at t+440, also recovered). None in 12v12. These are the only WARNING lines in
  any log (`publish.rejected`). No turn was lost. The cause is unchanged: `idempotency_key` is a bare string in the schema.
- Independent-group scoring: compare.py lists 12v12 as "0 / 2" (0 wrong, 2 boundary readings), which is normal. The 5v5 "1 / 0" is the scoring quirk explained in
  `smoke-t235-5v5.md` (the schedule clock is 0.5 s ahead of the store's real change), not a real wrong reading.
- SDK noise: one INFO "Terminating session: None" line per stateless POST, as before.

## (6) Independent agents

All 8, 10 and 12 independent agents stopped on a full `GOAL_MET aurora-kettle <price> <ISO>` line (price forms 64.99, $64.99 and 6499),
after the drop. `events.log` stops equal N, with 0 early stops. Several agents (solo-3 at 8v8, solo-6 and solo-9 at 12v12) wrote
GOAL_MET in prose during the decoy, and the T-233 check did not stop them.

## Series summary (T-235 against 20261016)

- **Detection** is now set by the turn grid, not by N. Without the first-turn gap it is about 45-50 s at every N, against
  about 84-87 s before. Raw medians: 52 / 60 / 58 / 78 s against 98 / 86 / 89 / 98 s. The 78 s at 12v12 comes from a bad
  phase (27.8 s), not from scale.
- **AgentBoard cost** stays flat in N ($0.074-0.085; 3.3-3.5M tokens), as in 20261016. Parallel verification adds no
  sessions.
- **Cost share** falls with N: 31% / 20% / 14.5% / 12% (before: 35% / 18% / 15% / 13%). The independent group grows linearly
  (about $0.052 per agent).
- **Store visits:** AgentBoard 14 at every N; the independent group 74 to 178, linear in N.

## Process notes

- No source, test, config or lock file was modified, and no commits were made. The earlier runs' throwaway DBs, `agents.json` and change logs were
  moved into the scratchpad (`prev-before-20261019-t235-*`), not deleted. `pkill` was not used; everything was stopped by PID.
- graphify was not queried (the harness was already known from the earlier runs). **Graph stale:** new docs under
  `docs/live-test/runs/20261019-t235-scaling/` and this log.
- Total spend for the three runs: $0.503 + $0.588 + $0.693 = $1.78, token-priced.
