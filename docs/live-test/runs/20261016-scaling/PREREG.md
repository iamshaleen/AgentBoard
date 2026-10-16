# Scaling smoke test: preregistration

Date: 2026-10-16. Written before any run of this series (no priced call, no dry run yet). Frozen at
the first priced run: a bar, arm, decoy, stop rule or prediction changed after that is a new
preregistration with a new date. Baseline: `../20261014T101935Z-7min-goal/` (10v10, same schedule,
called "the 10-14 run" below) and `../20261014-T226-validation/analysis.md`.

## Setup (as approved)

* Agents: stock Claude Code `claude -p`, model `claude-haiku-5-5`, subscription auth, one subscription
  for everything. One product page `aurora-kettle`, target $69.99, store page profile `realistic`
  (`examples/live_test/store/realistic.py`: ~3k tokens visible text, 15 decoy prices).
* Two arms in every run, at the same time, against the same store:
  * **AgentBoard** (`ab-N`): `AB_MODE=waiter-llm`. The LLM-free waiter (`examples/waiter`) long-polls
    `GET /v1/me/wait` and starts one short `claude -p` turn session per turn (skill
    `examples/live_test/claude_code/skills/ab_turn/SKILL.md`; the only MCP tool allowed is
    `mcp__agentboard__publish_status`). Server profile `examples/live_test/claude_code/pilot30.env`
    (30 s interval, 30 s lease, `CONSENSUS_MAX_VALIDATORS=3`).
  * **Independent** (`solo-N`): a fresh one-check session every 30 s per agent
    (`skills/solo/SKILL.md`), no MCP, its loop stops at its first `GOAL_MET`.
* Configs, strictly one after another, each from a fresh DB and no `agents.json`:
  5v5, 8v8, 10v10, 12v12.
  `AB_MODE=waiter-llm AB=N SOLO=N MINUTES=8 SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json examples/live_test/claude_code/run_pilot.sh`
* Store schedule (`schedule-pilot-7min-goal.json`): $89.99 in stock at 0 s; $59.99 **out of stock**
  (decoy) at 180 s; $89.99 in stock at 240 s; $64.99 in stock (goal met) at 420 s.
* Gate before the first priced run: the zero-spend 12v12 dry run (change 5, run by another agent,
  `CLAUDE_BIN` = fake claude) passes: 12 waiters started, 24 browsers up, no `.err` content.

### Fixed vs the 10-14 run

Model, page profile, product, target, schedule file, `EVERY=30`, `pilot30.env`, the turn and solo
skills, the wrapper-set platform (`hearthside-goods`, verify platform on verification turns), the
`--strict-mcp-config` isolation, cost rates (report.py fits $3.00/M input, $3.75/M cache write,
$0.30/M cache read, $15.00/M output; API list-price equivalent, not a charge).

### Changed vs the 10-14 run

| # | Change | Effect on the numbers |
|---|---|---|
| 1 | AgentBoard tool preloaded in every turn session (`ENABLE_TOOL_SEARCH=false` or equivalent) | ToolSearch 14 -> 0; one model call and the ~12k-token mid-session cache rewrite gone per turn |
| 2 | Waiter `GET /v1/me/wait` polls counted per agent and per arm (report.py, `call-totals.json`), apart from MCP and model calls | Reporting only |
| 3 | Detection delay charted next to cost | Reporting only |
| 4 | This preregistration | - |
| 5 | 12v12 load checked in a zero-spend dry run first | Gate only |
| - | `MINUTES` 10 -> 8 (the 10-14 run ran 600 s: `meta.json` end - t0) | See the warning below |
| - | N = 5, 8, 10, 12 (was 10) | The variable under test |

### Warning: MINUTES=8 likely cuts off the AgentBoard goal (decision needed before run 1)

In the 10-14 run the goal-meeting claim needed one regular turn and two verification turns in
series: $64.99 statuses observed at t+447 (ab-3), t+486 (ab-6, verification), t+531 (ab-9,
verification); `goal_met` reached the waiters at ~t+538 (118 s after the drop). With `MINUTES=8` the
waiters stop at t+480, before the first verification ends. **Prediction under MINUTES=8: the
AgentBoard arm records no `goal_met` in at least 3 of the 4 runs; its detection delay is censored
(">60 s, not within the run"), and change 3 has no AgentBoard point to chart.** The independent arm
is unaffected (it stops at its first GOAL_MET at ~t+425-450).

Recommendation: run with `MINUTES=10`. Extra spend is ~2 AgentBoard turns per run (~$0.25) and
almost nothing on the independent arm (it stops itself at ~t+430), ~$1 for the series. This is
the orchestrator's or user's call; the predictions below give both. Whichever is chosen is written
into `series.md` before run 1 and is then frozen.

## Metrics and their source

Every run folder `~/agentboard-smoke/runs/<UTC ts>/`; copy `summary.md`, `meta.json`, `metrics.json`,
`call-totals.json`, `status-history.json` into `docs/live-test/runs/20261016-scaling/<NvN>/`.

| Metric | Source |
|---|---|
| Cost total and per agent (API-equivalent) | `summary.md` "Per arm": `total cost USD`, `cost / agent USD`; per agent "Per agent" `cost USD` (`report.py cost()`); `est` marks a killed session |
| Model calls | `call-totals.json` `arms.<arm>.totals.model_calls` / `per_agent.model_calls` |
| Tool calls | `call-totals.json` `tool_calls` |
| MCP calls | `call-totals.json` `mcp_tool_calls` (`mcp__agentboard__*`) |
| Browser calls | `call-totals.json` `browser_calls` (gstack `goto` + `text`) |
| ToolSearch calls | `summary.md` "Tool calls (all agents of the arm)" `ToolSearch N` (part of `other_tool_calls`) |
| Waiter polls | `call-totals.json` `arms.<arm>.waiter_polls` (arm) and `waiter_polls_per_agent` (by agent); also `metrics.json` and the Waiter table column `waiter polls` (every `GET /v1/me/wait`, retries included; waiter `--log-polls`) |
| Store visits | `summary.md` "Per arm" `store visits (total)`; per agent `store visits` |
| Wrong readings | "Per agent" `wrong readings (model)` |
| Wrong published statuses | "Published statuses (the server's record)" `wrong` (scored at `observed_at` against the schedule) |
| Detection delay | "Per arm" `median detection delay` (AgentBoard: waiter `GOAL_MET` server_time minus t0+420; independent: first `GOAL_MET` CHECK minus t0+420), and the count of agents that saw it |
| Sessions | "Per agent" `sessions`; AgentBoard turns = "Waiter and gate" `wakes`, verification wakes apart |
| Lease health | `publishes (err)`, `hook failures`, `skipped turns (lease)`, `waiter errors` |

## Bars

* **H1 AgentBoard arm cost flat in N** (primary): arm total at 12v12 <= 1.3x the 5v5 arm total; every
  arm total inside its predicted range. Miss: the shared-turn claim does not hold at this scale.
* **H2 AgentBoard per-agent cost falls ~1/N**: per-agent cost x N within +-30% of the four-run mean
  of arm totals. Miss: some per-agent cost (idle polling, boot) grows with N.
* **H3 independent linear**: per-agent cost in $1.00-1.45 in every config. Miss: load changes the
  baseline (contention), so cross-N ratios are confounded.
* **H4 change 1 works**: ToolSearch = 0 in every run; AgentBoard model calls per turn <= 4.3; warm
  turn cost <= $0.14. Miss: change 1 not applied; costs not comparable with predictions.
* **H5 accuracy**: 0 wrong published statuses, 0 wrong readings in both arms. Miss: stop (see rules).
* **H6 detection** (only with MINUTES=10): AgentBoard median <= 140 s and seen by all N agents;
  independent median <= 35 s.
* **H7 headline ratio**: AgentBoard / independent per-agent cost <= 0.35 at 5v5 and <= 0.15 at 12v12.

## Arms

* `claude-haiku-5-5`, AgentBoard turn session: 4 model calls (date, goto, text, publish), ~33k
  tokens context mostly cache read. Per turn: ~$0.115 warm (10-14 run: $0.16 with ToolSearch, minus
  ~12k cache-write tokens x $3.75/M and one cache-read call), ~$0.30 for the first (cold) session.
* `claude-haiku-5-5`, independent session: ~3.5 model calls, ~$0.087 per session (10-14 run:
  $1.217 / 14 sessions).
* `gstack-eval-plan arms` reports `price=MISSING` for `claude-haiku-5-5` (no row in gstack
  `lib/pricing.ts`); prices here come from report.py's fitted rates. Runs are subscription-metered:
  ledger settles as `unknown`, report.py's figure is the record.

## Predictions

Mechanism: one queue, one turn at a time. Turns come every ~39-42 s (30 s interval plus turn time;
10-14 run: 14 statuses in 531 s), independent of N. So the arm's turn count and cost depend on run
length, not on N; with more members each one simply gets fewer turns. Independent agents each run
their own ~14-15 sessions until t+~430, so that arm is N x constant. Change 1 lowers each turn from
5 to 4 model calls and ~$0.16 to ~$0.115.

AgentBoard arm (same for every N; turns include 2 verification turns when the goal is reached):

| | MINUTES=8 | MINUTES=10 |
|---|---|---|
| Turns (= sessions = store visits = MCP calls = statuses) | 12 (11-13) | 14 (12-16) |
| Model calls | 48 (42-56) | 56 (48-66) |
| Tool calls / browser calls / ToolSearch | 48 / 24 / 0 | 56 / 28 / 0 |
| Arm cost USD | 1.60 (1.20-2.10) | 1.80 (1.40-2.40) |
| Median detection delay | not reached (censored) | 110 s (85-140 s), N/N agents |
| Waiter polls per agent | 3-8 (initial state, own wakes, 1-2 timeouts at 300 s, goal exit) | same |
| Wrong statuses / readings | 0 / 0 | 0 / 0 |

Per config (arm cost, MINUTES=10 central; MINUTES=8 in brackets):

| Config | AB per agent | AB arm | AB waiter polls (arm) | Indep per agent | Indep arm | Indep model calls (arm) | Indep store visits | Indep detection | AB/indep per agent |
|---|---|---|---|---|---|---|---|---|---|
| 5v5 | $0.36 [0.32] (0.28-0.48) | $1.80 [1.60] | 25-45 | $1.22 (1.00-1.45) | $6.10 (5.0-7.3) | 245 (220-275) | 72 (65-78) | 15 s (5-35) | 0.30 |
| 8v8 | $0.23 [0.20] (0.18-0.30) | $1.80 [1.60] | 35-65 | $1.22 | $9.76 (8.0-11.6) | 390 (350-440) | 115 (104-124) | 15 s | 0.18 |
| 10v10 | $0.18 [0.16] (0.14-0.24) | $1.80 [1.60] | 40-80 | $1.22 | $12.20 (10.0-14.5) | 490 (440-550) | 145 (130-155) | 15 s | 0.15 |
| 12v12 | $0.15 [0.13] (0.12-0.20) | $1.80 [1.60] | 50-95 | $1.22 | $14.64 (12.0-17.4) | 590 (530-660) | 175 (156-186) | 15-20 s | 0.12 |

Detection reasoning: drop at 420 s, next regular turn sees it within one cadence (0-40 s, mean ~20),
then two verification turns in series (~40 s each) and ~7 s to `goal_met`: ~110 s. Change 1 trims
1-3 s per turn only. Independent: next 30 s check after 420 s, median ~15 s.

12v12 caveat: 12 independent sessions every 30 s plus a turn session share one subscription; if
latency rises, independent sessions per agent may drop (as solo-5 did in the 10-14 run: 7
sessions), which lowers that arm's cost, not a property of the design.

## Decoys

* The out-of-stock $59.99 state at 180-240 s: a reader that ignores stock reports a false goal. A
  pass (no `GOAL_MET`, no status with `in_stock=true` at $59.99) shows stock is read, not only price.
* The 15 decoy prices on the realistic page (compare-at, bundles, related items): a pass (every
  status and CHECK at the scheduled price) shows the main price is picked out.
* Expected: 0 decoy passes in both arms, as in every run since 2026-10-07.

## What falsifies the hypothesis or points to a scaling bug

* AB arm cost or model calls rise with N: 12v12 / 5v5 > 1.5, or each step up > 10% (H1 fails).
* AB turns per run outside 10-18, or two statuses less than 30 s apart (double turn, lease bug).
* More than 2 verification wakes per goal claim, or `goal_met` not reached with MINUTES=10.
* Waiter polls per agent > 20, or arm polls > 10N + 30 (a busy loop; polls must be ~flat per agent).
* `skipped turns (lease)`, `hook failures`, `waiter errors` or `publishes (err)` > 0, or rising with N
  (slow turn start under load: waiters wake but the turn cannot finish in the 30 s lease).
* AB per-agent cost x N spread > 30% (H2) without a turn-count difference to explain it.
* ToolSearch > 0 (change 1 not in effect), or per-turn cost > $0.14 warm.
* Independent per-agent cost outside $1.00-1.45 (load, not design).

## Stop rules

Checked between runs, before the next config starts.

1. Any usage-limit stop or session error: `grep -il 'usage limit\|rate limit\|429\|overloaded\|error' ~/agentboard-smoke/runs/<ts>/*.err` non-empty after review, or any agent with an `est` cost. Stop.
2. A waiter that fails to start: the "AgentBoard agent with no log" warning, `started AgentBoard waiters` below N, or `waiter errors` > 0. Stop.
3. Any wrong published status (server's record `wrong` > 0) or wrong reading in either arm. Stop.
   *Amended 2026-10-16 after 8v8 (see "Amendments"):* a status or reading whose `observed_at` is
   within 5 s of a store change (`changes.jsonl`, `source: schedule`) is not counted for this rule;
   it is reported separately as a boundary reading.
4. AB arm cost > $3.00 in any run (1.6x the $1.80 central), or AB model calls > 80. Stop and investigate (`/investigate`).
5. Independent per-agent cost > $1.75, or its arm > N x $1.75. Stop.
6. ToolSearch > 0 in the first run: stop and fix change 1 before the next config (costs not comparable).
7. Series spend cap: **$65 API-equivalent**. Before each run, cumulative actual + the next config's high estimate (table below) must be <= $65; otherwise stop. Any run whose actual total exceeds its high estimate by > 25% also stops the series.
8. 12v12 runs only after the zero-spend dry run (change 5) passed.

## Spend table (estimated, API list-price equivalent)

| Config | MINUTES=8 central | MINUTES=10 central | High (MINUTES=10) | Cumulative high |
|---|---|---|---|---|
| 5v5 | $7.70 | $7.90 | $9.65 | $9.65 |
| 8v8 | $11.36 | $11.56 | $14.00 | $23.65 |
| 10v10 | $13.80 | $14.00 | $16.90 | $40.55 |
| 12v12 | $16.24 | $16.44 | $19.80 | $60.35 |
| **Series** | **$49.10** | **$49.90** | **$60.35** | cap **$65** |

High = AB arm $2.40 + N x $1.45. The dry run is zero spend. Figures are equivalents on a
subscription, not charges; the binding resource is the subscription's usage allowance (rule 1).

## Held-out exposure

None. No held-out set: the store, page and schedule are synthetic and already used in the
2026-10-07 to 2026-10-14 runs, so nothing here is reserved.

## Amendments

**2026-10-16, before run 1 (orchestrator decision, reported to the user before any paid run).**
`MINUTES=10` was chosen, as this document's warning above recommends (the 2026-10-14 baseline also ran
600 s, and `goal_met` lands at ~t+538 s). All four runs used `MINUTES=10` (`meta.json`: 600 s). This
choice was meant to be written into `series.md` before run 1; no `series.md` was created, so it is recorded
here instead. The run command above (`MINUTES=8`) is superseded by `MINUTES=10`.

**2026-10-16, after run 8v8 (user decision, before 10v10 started).** Rule 3 fired in 8v8 on one
independent reading: `solo-7` printed `CHECK 59.99 N NOT_MET 2026-10-16T05:26:34Z`, while the
store switched to the out-of-stock decoy at `05:26:36.42Z` (`changes.jsonl`). The skill runs `date`
before it opens the page, so `observed_at` precedes the page fetch by ~2-3 s; the reading itself was
correct for the page the agent loaded. The user classified it as a timing artifact, and rule 3 was
amended to ignore statuses and readings within 5 s of a store change (reported separately as
boundary readings). Deviation recorded: 8v8 counts 1 boundary reading (independent), 0 wrong
otherwise; AgentBoard 0 wrong statuses. 5v5 had none. All other rules unchanged.
Spend at amendment: 5v5 $7.85 + 8v8 $12.19 = $20.04.

**2026-10-16, after the series (cost basis, no effect on what ran).** All dollar figures in this document
(predictions, stop-rule limits, the $65 cap, the spend table) are in Claude Code's own `total_cost_usd`,
which misprices `claude-haiku-5-5` about 25x high ($3 / $15 per MTok and 5-minute cache-write pricing
instead of Haiku 5.5's $0.10 / $0.50 and 1-hour writes at $0.20). The series cost $2.04 at Haiku 5.5 list
prices ($50.43 in Claude Code's estimate). analysis.md scores the dollar hypotheses on the preregistered
(Claude Code) basis and reports list prices alongside; `report.py` now prices from tokens.
