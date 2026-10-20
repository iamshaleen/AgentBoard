# smoke-t237-5v5 (verifier, Opus 5.5 orchestration of a Haiku 5.5 live run, 2026-10-20)

Task (from the coordinator; the user approved this paid run, about $0.36 token-priced): one 5v5 Haiku 5.5 smoke run on
the T-237 tree, with the settings of `docs/live-test/runs/20261019-t235-5v5` except for the new 5 s recheck in
pilot30.env. Tree: HEAD 7e23667 (T-235 committed) plus uncommitted T-236 and T-237 (`git diff | shasum` 1c372411cd6f).

Model of this verifier: Opus 5.5. Agents: `claude-haiku-5-5`. gstack `/qa-only` (report only), as in the earlier smoke runs.
graphify: `graphify query "observed_at clamp receipt not_newer ai_model seating" --budget 1500`. It pointed at
`status_service.py`, `policy.py` and `rotation/consensus.py`. I then grepped those files for the log fields
(`status.published observed_at_clamped_s`, `StaleObservation("not_newer")`, `Membership.ai_model`).
`last_query_stamp` was restored with git.

## Pre-flight

- `uv sync --locked` (root and examples/live_test): no changes. mcp 2.3.0.
- `cd examples/live_test && uv run pytest -q`: 253 passed.
- pilot30.env through `Settings()`: `verification_recheck_seconds 5`, `clock_skew_seconds 30`, parallel True, seal True.
- Harness: `examples/live_test/seed.py` sends `"ai_model": AI_MODEL` (`claude-haiku-5-5`) on every create and join (lines 106, 663, 705).

## Charters (written before the run)

| # | Contract | Expected |
|---|---|---|
| T1 | Detection | wait before verification about 5 s; median detection about 27 s plus the turn-grid phase |
| T2 | Cost | tokens and $ within the noise of 20261019 5v5 ($0.082) |
| T3 | ai_model | stored for all 10 members; no model-based seating differences (all Haiku) |
| T4 | observed_at | clamps counted (`observed_at_clamped_s` > 0); `not_newer` rejections counted; validator clock margin measured |
| T5 | Sealing / goal | sealed, revealed, decided; goal_met for all 5; 0 wrong readings |
| T6 | Errors | 0 5xx, no IntegrityError, lock or grant lines; idempotency rejections counted |
| T7 | Independent | stops only on full GOAL_MET lines; 0 early stops |

## Verdict

**PASS.** AgentBoard median detection was **44 s**, against 52 s (T-235), 124 s (20261018) and 98 s (20261016). The
wait before verification is now 5.1 s. Without the turn-grid phase, detection is about 22 s, against the plan's ~27 s.
Cost moved within noise. `ai_model` was stored for every member. There were no clamps, no `not_newer` rejections and no
server errors. Sealing and `goal_met` were correct. There was one idempotency-key rejection, recovered in the same turn.

## Run

- `meta.json` equals `docs/live-test/runs/20261019-t235-5v5/run-5v5/meta.json` apart from t0/end (`diff -S`). The only setting change
  is the recheck (5 s from pilot30.env).
- Driver: scratchpad `run_one_t237.sh 5`, a copy of the scaling driver with the tag changed. Server PID 33676 and store PID 33677
  were both stopped by PID; the ports were free afterwards. The previous throwaway DB, `agents.json` and change log were moved to the scratchpad.
- Run folder `~/agentboard-smoke/runs/20261020T032742Z`. Artefacts (uncommitted): `docs/live-test/runs/20261020-t237-5v5/run-5v5/`
  (summary, metrics, call-totals, status-history, events, changes, meta, RUN_FOLDER, server.log; secret scan clean)
  plus the compare.py `metrics.md`, `metrics.csv` and `charts/`. The t+300 spend check was $0.23.

## (1) Detection breakdown

Store drop at 03:34:45.162 (t+420.2). The turn before had published $89.99 at t+410.9, so the drop landed mid-cadence.

| Step | Server time | t+ | Duration |
|---|---|---|---|
| Next regular turn assigned (ab-5) | 03:35:07.007 | 441.8 | 21.8 s phase |
| ab-5 publishes $64.99 (observed_at 03:35:10) | 03:35:13.829 | 448.7 | 6.8 s turn |
| Verification batch assigned (`verify_batch`, size 2: ab-3, ab-4) | 03:35:18.932 | 453.8 | **5.1 s wait** (was 30 s) |
| Validators publish (sealed) | 03:35:26.981 / 03:35:28.042 | 461.8 / 462.9 | 9.1 s batch (hooks overlapped: ab-3 453.8-465, ab-4 454.0-464) |
| Reveal + quorum (2/0, 3 validators, required 2) + `goal_met_left` count 5 | 03:35:28.050-.063 | 462.9 | about 0 s (same commit) |
| Waiters print GOAL_MET | 03:35:29-31 | 464-466 | **median 44 s** |

Without the phase: 44 - 21.8 = about 22 s, against the plan's ~27 s. Compare 45 s for T-235 5v5 (30 s recheck) and about 85 s
for 20261016. The phase now dominates. It is 0-40 s depending on where the drop lands in the turn grid.

## (2) Cost and tokens (token-priced)

| Run | AB tokens | AB $ | AB model calls | Indep tokens | Indep $ | AB share | Visits AB / indep |
|---|---|---|---|---|---|---|---|
| 20261020 T-237 | 3.71M | 0.087 | 67 | 9.10M | 0.267 | 32.6% | 14 / 74 |
| 20261019 T-235 | 3.33M | 0.082 | 60 | 9.16M | 0.265 | 31.1% | 14 / 74 |
| 20261018 mcp23 | 3.93M | 0.092 | 71 | 9.26M | 0.267 | 34.5% | 15 / 74 |
| 20261016 | 3.33M | 0.083 | 60 | 8.11M | 0.238 | 34.9% | 14 / 66 |

There were 14 AgentBoard turns, 2 of them verification, the same as every earlier run. The +6% on AgentBoard comes partly from
the idempotency retry (ab-5: 4 calls for 3 turns) and is inside the 20261016-20261018 spread.

## (3) ai_model

Read-only query of the run DB (`memberships`): all 10 memberships store `ai_model = claude-haiku-5-5`. The 5 on the kettle
queue are inactive because they left on `goal_met`; the 5 on the lamp queue are active. Every member has the same model, so
seating had nothing to prefer: the batch took ab-3 and ab-4 from the four non-publishers. Model-diverse seating was not exercised.

## (4) observed_at clamp, not_newer, clock margin

- `status.published observed_at_clamped_s` was 0.0 on all 14 publishes, so there were no clamps. All agents share the host clock, and the stored
  observed_at was 3-6 s before receipt.
- `not_newer`: 0 rejections (0 matches in the server log; the only `publish.rejected` is the idempotency key).
- Slow-clock margin of the real validators. `not_newer` compares against the newest status created before the batch started,
  which leaves out the sibling validator (`_max_observed_at(created_before=batch_start)`). Here that is the claim's 03:35:10. The validators stamped
  03:35:22 (ab-4) and 03:35:23 (ab-3): **12 s and 13 s of margin**. A validator clock more than about 12 s slow would be
  rejected as `not_newer`. That margin is now about the recheck (5 s) plus a turn's startup time; with the old 30 s recheck it was about 40 s.
  The `before_turn` margin was 33-34 s (assigned 03:35:18.9 minus 30 s skew), and the `in_future` margin was 30 s.

## (5) Sealing, goal, readings

`status.sealed {revealed:false}` was logged at both validator publishes. `status.revealed {count:2, reason:decided}` followed in the deciding
commit. All 5 waiters printed GOAL_MET (t+464-466). There were 0 wrong readings and 0 wrong statuses in both groups (compare.py: 0/0).
Both decoy statuses were published `in_stock:false`, and no goal fired on them. Limit, as before: no other account read the queue during
the 1.1 s sealed window.

## (6) Errors and anomalies

- HTTP: POST /mcp 71x 200 + 14x 202; GET /mcp 14x 405 (expected); REST all 2xx. 0 5xx.
- 0 tracebacks, IntegrityError, lock or OperationalError lines; 0 grant conflicts; 0 kettle lease expiries.
- One idempotency-key rejection (ab-5 at t+228, `invalid_request`), retried without the key in the same turn. It is the only WARNING. No turn
  was lost.
- SDK INFO "Terminating session: None" noise, as before. There is no harness or skill change visible to the agents apart from `ai_model` in the seed.

## (7) Independent agents

All 5 stopped on a full GOAL_MET line at t+420-445 (price forms 64.99 and 6499), with 0 early stops. solo-4 wrote GOAL_MET in prose on the
decoy and kept going. 74 sessions, $0.053 per agent, the same as before.

## Process

No source, test, config or lock file was modified, and no commits were made. **Graph stale:** new docs under
`docs/live-test/runs/20261020-t237-5v5/` and this log. Spend: $0.354 token-priced.
