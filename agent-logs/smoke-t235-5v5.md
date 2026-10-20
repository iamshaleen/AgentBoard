# smoke-t235-5v5 (verifier, Opus 5.5 orchestration of a Haiku 5.5 live run, 2026-10-19)

Task (from the coordinator; the user approved this paid run, about $0.36 token-priced): rerun the 5v5 Haiku 5.5
smoke test on the T-235 parallel-verification code (T-234 committed at 2596644, plus uncommitted T-235 WP-A/WP-B + F1),
with exactly the settings of `agent-logs/smoke-mcp23-5v5.md`, and compare against both baselines
(`docs/live-test/runs/20261018-mcp23-5v5/run-5v5`, `docs/live-test/runs/20261016-scaling/run-5v5`).

Model of this verifier: Opus 5.5. Agents in the run: `claude-haiku-5-5`. No other agent was writing to these files.
gstack: `/qa-only` (report only), same approach as the previous smoke run. The evidence is the run folder plus server/store logs.

## Charters (written before the run)

| # | Contract | Expected |
|---|---|---|
| P1 | Pre-flight | mcp 2.3.0, 253 live-test passed, `consensus_parallel_verification` and `consensus_seal_batches` True in the started server |
| Q1 | Parallel verification | the 2 validators of the goal claim are assigned in one batch with overlapping leases; detection about 84 s (plan) vs 124 s / 98 s |
| Q2 | Cost neutral | tokens, token-priced $, verification sessions in the baselines' range (2 verification wakes) |
| Q3 | Sealing live | `status.sealed` then `status.revealed`; no batch answer visible to other accounts before the reveal; goal_met for all 5; 0 wrong readings |
| Q4 | Errors | 0 5xx, no unexpected 4xx, no IntegrityError, grant-conflict or lock retries beyond benign ones; idempotency_key recurrence counted |
| Q5 | Independent arm | same behaviour as before: 5 stop on a full GOAL_MET line after t+420, no early stops |
| C | Cleanup | everything stopped by PID; ports 8794/8100 free |

## Verdict

**PASS.** The two verification validators ran as one parallel batch with overlapping leases. AgentBoard median
detection was **52 s**, down from 124 s (20261018) and 98 s (20261016), at the same cost. Sealing logged
`sealed` then `revealed` (reason `decided`). `goal_met` reached all 5 agents correctly. No server errors.

## Settings and commands

Identical to `agent-logs/smoke-mcp23-5v5.md`: `meta.json` matches the 20261018 run apart from t0/end (checked with `diff`).
- Code: HEAD 2596644 (T-234) + uncommitted T-235 WP-A/WP-B + F1. mcp 2.3.0 (`uv sync --locked`). Live-test suite: 253 passed.
- Flags in the started server's environment (pilot30.env + defaults, read through `agentboard.config.Settings()`):
  `consensus_parallel_verification True`, `consensus_seal_batches True`, `verification_recheck_seconds 30`,
  `consensus_max_validators 3`, `consensus_min_agree 2`.
- Fresh state: my 20261018 `pilot.db*`, `.secrets/agents.json` and `~/agentboard-smoke/changes.jsonl` moved to the scratchpad (`prev-20261018/`).
- Server PID 12743 (`.venv/bin/python -m agentboard.main`, pilot30.env), store PID 12745 (realistic, 7-min schedule), then
  `AB_MODE=waiter-llm AB=5 SOLO=5 MINUTES=10 SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json bash examples/live_test/claude_code/run_pilot.sh`,
  then `compare.py docs/live-test/runs/20261019-t235-5v5`.
- Run folder: `~/agentboard-smoke/runs/20261019T105624Z/`. Copied (uncommitted): `docs/live-test/runs/20261019-t235-5v5/run-5v5/`
  (summary.md, metrics.json, call-totals.json, status-history.json, events.log, changes.jsonl, meta.json, RUN_FOLDER,
  server.log) plus compare.py output (`metrics.md`, `metrics.csv`, `charts/`). Secret scan: 0 hits.

## (1) Parallel verification and detection

Server log (`run-5v5/server.log`): `rotation.assigned mode=verify_batch batch_size=2
assignee_membership_ids=[e6504d7b…, 65badffa…]` at 11:04:10.919. Both validators were assigned in one step, each with its own lease.
Waiter hooks ran **concurrently**: ab-2 t+463.5 to t+475.0 and ab-3 t+465.1 to t+471.8, overlapping for about 6.7 s.
The two answers were published 1.3 s apart (t+470.1, t+471.4). Both waiters' lines are `turn_kind: verification`.

Detection breakdown. The store dropped to $64.99 at 11:03:27.506 (t+420.5):

| Step | Server time | t+ | Duration |
|---|---|---|---|
| First regular turn after the drop assigned (ab-4) | 11:03:34.431 | 427.4 | 6.9 s turn-grid phase |
| ab-4 publishes $64.99 | 11:03:40.902 | 433.9 | 6.5 s turn |
| Verification batch assigned (2 validators) | 11:04:10.919 | 463.9 | 30.0 s recheck wait |
| Validators publish | 11:04:17.093 / 11:04:18.380 | 470.1 / 471.4 | 7.5 s batch (the longer of the two) |
| Reveal, quorum (2/0 of 3, required 2), `goal_met_left` count 5 | 11:04:18.391-.402 | 471.4 | about 0 s (same commit) |
| Waiters print GOAL_MET | 11:04:18-22 | 471-475 | median 52 s |

Against the baselines: 20261018 had a 37 s phase (first turn at t+457), then two serial verification turns (t+498, t+537),
for 124 s. 20261016 had a 16 s phase and 98 s. Removing the phase gives 87 s (20261018) and 82 s (20261016) against
**45 s here, a saving of about 40 s, as the plan predicted (39.7 s)**. With the plan's 32.7 s phase, this run would have
come in at about 78 s, against the plan's figure of about 84 s. This run was faster than 84 s partly because of a lucky
phase (7 s). The rest of the 52 s is the 30 s recheck wait, which is out of scope for T-235.

## (2) Cost

| Group | Run | Tokens | Cost USD (token-priced) | Model calls | Wakes (verification) | Store visits | Median detection |
|---|---|---|---|---|---|---|---|
| AgentBoard | 20261016 | 3.33M | 0.083 | 60 | 14 (2) | 14 | 98 s |
| AgentBoard | 20261018 | 3.93M | 0.092 | 71 | 15 (2) | 15 | 124 s |
| AgentBoard | **20261019 T-235** | **3.33M** | **0.082** | 60 | 14 (2) | 14 | **52 s** |
| Independent | 20261016 | 8.11M | 0.238 | 228 | - | 66 | 13 s (4/5) |
| Independent | 20261018 | 9.26M | 0.267 | 261 | - | 74 | 15 s |
| Independent | **20261019** | **9.16M** | **0.265** | 258 | - | 74 | 11 s |

Cost is neutral: there were 2 verification sessions, as in both baselines. AgentBoard cost 31.1% of the independent
group (34.5% and 34.9% in the baselines). The 20261018 run was dearer because of its idempotency-key retries (see Q4).

## (3) Sealing

- `status.sealed {revealed: false}` was logged at the first validator's publish (11:04:17.093, status e9b246c2). The second
  validator's publish (11:04:18.380, 20008f96) logged `status.sealed`. The same commit logged `status.revealed {round_status_id: 378be048, count: 2, reason: decided}`,
  then `status.consensus_decided` (quorum) and `membership.goal_met_left` (count 5).
- After the reveal, `status-history.json` (read after the run with a member key) shows both batch rows visible and
  `corroborated` by attestation, with `votes_sealed: false` and `sealed_pending: null`. The root shows agree 2, reject 0,
  validators 3, required 2.
- Limit: the sealed window lasted only 1.3 s, and no other account read the queue during it. The access log shows
  only the publisher's own POST between the two lines, so the hiding was not tested by a live reader. The live run
  shows the seal and reveal happening in the right order with the right reason. The reader-side behaviour is covered
  by `tests/test_sealed_batches.py` (I did not run it).
- `goal_met` was correct for all 5 agents, after the drop only, and not on the out-of-stock decoy (t+200 and t+236 were published
  `in_stock: false`). There were 0 wrong readings and 0 wrong statuses in the AgentBoard group.

## (4) Errors and anomalies

- HTTP: POST /mcp 70x 200 + 14x 202; GET /mcp 14x 405 (the expected SSE refusal from the stateless server); REST all 2xx.
  No 5xx, and no 4xx other than the 405s.
- Server log: 0 tracebacks; 0 `IntegrityError`, `database is locked` or `OperationalError`; 0 `rotation.grant_conflict`; and **0 WARNING lines**.
  All 18 `rotation.lease_expired` are on the nimbus-lamp queue, which the seed creates with no agents (expected). The kettle queue had 0.
  There were 84 INFO "Terminating session: None" lines from the SDK (one per stateless POST, the same noise as before).
- Tool results: 0 `is_error` across 14 AgentBoard and 74 independent sessions. All 14 turn sessions showed `agentboard` connected with
  `publish_status` loaded.
- **The idempotency-key problem did not recur:** 0 of 14 publishes sent a key. It depends on what the model chooses to do, and the cause
  (a schema with no pattern) is still there, so it may come back.
- Harness scoring quirk (not caused by T-235): compare.py reports the independent group's readings as "1 / 0" (wrong / boundary).
  The reading is solo-5's `CHECK 59.99 N` stamped 11:00:27. The store really changed to $89.99 at 11:00:27.506, so the reading was right.
  report.py scores it against the schedule clock (`t0` + 240 s = 11:00:27.000, with `t0` truncated to the second), which is 0.5 s early.
  The boundary rule then does not match, because the reading was stamped after the schedule time. It is not a real wrong reading.
  Diagnosed with a scratchpad script that calls compare.py's own functions.

## (5) Independent agents

Same as before. All 5 stopped on a full `GOAL_MET aurora-kettle <price> <ISO>` line at t+420-445. The price forms were
64.99, $64.99 and 6499, and all matched `GOAL_LINE_ERE`. There were 0 early stops. solo-1 again wrote "No GOAL_MET line."
in prose on the decoy and carried on. 74 sessions, $0.053 per agent (the same as 20261018).

## Cleanup and process

- run_pilot stopped its waiters, solo loops and browsers and removed its 12 secret files. Server 12743 and store 12745 were
  stopped by PID, and the server shut down cleanly. Nothing is listening on 8794 or 8100. `pkill` was not used.
- No source, test, config or lock file was modified. No commits. graphify was not queried this time: the harness and the
  T-235 log names came from my earlier run and a targeted grep. **Graph stale:** new docs under `docs/live-test/runs/20261019-t235-5v5/` and this log.
- Spend: $0.35 token-priced in total (AgentBoard $0.082 + independent $0.265), within the approved figure of about $0.36.
