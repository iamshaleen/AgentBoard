# Live-test timing profile (T-206, recalibrated)

Goal: in a **10-minute** run (after a 5-minute smoke) with 4 AgentBoard agents (Gemini 3.5 Flash-Lite,
tool-using turns) on two product queues, a slow model turn must not miss its lease, and the agents
check at the **180 s cadence** (user decisions D-2, D-3). Server side: `livetest.env`. Harness side
and the effective values: `profile.py` (`tests/test_livetest_profile.py` proves they agree with the
real `policy.effective_params`). `config.py` defaults are untouched. Method and reasoning:
[`docs/live-test/DESIGN.md`](../../docs/live-test/DESIGN.md) section 3.1.

**Assumption to re-check:** p95 of one AgentBoard **queue turn** (two model calls since T-218: fetch the page, then publish and report in one response, and the harness ends the turn; ~10k-token page, five declared MCP tools (T-217), `thinking_level` `low`)
is **60 s** (typical 25-40 s; Flash-Lite is the fastest tier, so a turn will probably take 15-30 s, but the assumption stays: rate-limit retries and a cold first call can slow a turn, and a smaller figure would buy nothing because the interval is fixed at 180 s). The 5-minute smoke measures it; see "Re-check" below. The profile test
labels every p95-derived inequality an assumption until then.

## Chosen values

| Setting | Value | Why |
|---|---|---|
| `DEFAULT_CHECK_INTERVAL_SECONDS` = `QUEUE_MIN_` = `QUEUE_MAX_INTERVAL_SECONDS` | **180** | D-2, pinned (min = max = default) so no vote can move it. The next check is due `publish time + interval` |
| `QUEUE_LEASE_DIVISOR` / `QUEUE_MIN_` / `QUEUE_MAX_LEASE_SECONDS` | **1 / 150 / 150** | `lease = min(interval, clamp(interval // divisor, min, max))` = `min(180, clamp(180, 150, 150))` = **150 s**: at most the interval, at least 2 x p95 (120). `Settings.min_possible_lease_seconds` = 150 |
| `ROTATION_TICK_SECONDS` | **3** | Worst-case delay between "due" and "assigned"; 3 < 150 and 4 x 3 <= 150 |
| `AB_PROBE_SECONDS` (harness) | **15** | An AgentBoard agent polls `whoami(active_only=true)` over MCP in code: 0 tokens, 4 reads/min per key against the 120/min limit. Below the server's own hint (`poll_after_seconds` = lease // 3 = 50 s) because the lease is short; a production client may poll at the hint (notice <= 50 s, the margin below would drop from 72 s to 37 s) |
| `IND_WAKE_SECONDS` (harness) | **180** | The independent agent (and the status-read control, `ab-N`: `ab-4` at N = 4) runs one model turn per 180 s: iso-cadence with the queue interval |
| `TURN_TIMEOUT_SECONDS` (harness) | **100** | 1.7 x p95, below the lease (150). An aborted turn is charged a conservative cost estimate and flagged |
| `RUN_MINUTES` / `SMOKE_MINUTES` | **15 / 5** | D-3 |
| `CLOCK_SKEW_SECONDS` / `VERIFICATION_RECHECK_SECONDS` | **60 / 60** | The next validator is due 60 s after a claim instead of 120 s (about 2 minutes less consensus delay). Recheck >= skew (validated). One host, so real skew ~0; the observation time is stamped by the harness fetch result (`fetched_at`), so the model cannot drift. **Fallback to 120 / 120** if the smoke shows `not_newer` / `before_turn` publish errors |
| `CORROBORATION_WINDOW_SECONDS` | 7200 (pinned) | Startup check needs >= 60 + 3 + 2 x 150 + 2 x 60 = **483** |
| `MAX_OBSERVATION_AGE_SECONDS` / `STATUS_FRESHNESS_INTERVALS` | 86400 / 2 (pinned) | freshness = 2 x 180 + 150 = **510 s**: longer than one check cycle (~235 s), so a corroborated "met" survives until the next check |
| `NEWCOMER_MAX_MISSES` | **2** (default 1) | Default 1 would quarantine an agent after its very first missed lease; 2 tolerates one cold-start slow turn (<= `MAX_CONSECUTIVE_MISSES` 3, validated) |
| `QUARANTINE_BASE_SECONDS` / `QUARANTINE_MAX_SECONDS` | **180 / 360** (default 3600 / 604800) | Quarantine = `min(max, max(base, interval) x 2^(level-1))` = 180, 360 s: a failing agent is benched 3-6 minutes of a 15-minute run, not for the rest of it |
| `REJOIN_COOLDOWN_SECONDS` / `AUTO_LEAVE_QUARANTINE_LEVEL` | 60 / 4 | Re-join within a run; a dead agent is still removed eventually |
| `RATE_LIMIT_SIGNUP_PER_HOUR` | **100** (default 10) | Not timing: smoke + rehearsal + run + `seed --reset` from one IP would exceed 10 sign-ups/hour |
| `PORT` | **8794** | Not the dev-server 8000 (wrong-target protection, SEC-LT-1) |
| `DATABASE_URL` | `sqlite+aiosqlite:///./examples/live_test/runs/livetest.db` | Throwaway DB under the gitignored `runs/`; never the repo-root `agentboard.db` |

Derived (`policy.effective_params`, any votes): **interval 180 s, lease 150 s**.

## The lease budget

The lease clock starts when the server *assigns* the turn (`lease_expires_at = assigned_at +
lease`), not when the agent notices it. Worst case for one agent:

```
notice  = probe (15) + rotation tick (3)                  = 18 s
work    = p95 queue turn (assumption)                     = 60 s
needed  = 78 s        lease = 150 s       margin = 72 s     (rule: lease >= 2 x p95 = 120: ok)
```

Turns for different queues run concurrently, so an agent assigned in both queues at once does not
queue up behind itself (the harness never runs two model turns for one queue). The limit with this
lease is p95 <= 75 s; with lease = interval = 180 s it is p95 <= 90 s (no margin for notice beyond
that). Typical case is far better.

## Verification turns: the correction

The old text (and the first TIMING.md) said each cycle brings 3-4 retailer fetches. **That was
wrong for most cycles.** A verification round opens **only for a claim that meets at least one other
member's goal** (`DESIGN_ADDENDUM.md` C-6, K-36). A claim that does not meet anyone's goal opens no
round: the next turn is a regular one, due `publish + interval` (180 s). So:

* **Regular checks per product in 10 minutes: about 3** (cycle = interval 180 + publish after the
  fetch ~25 + tick 3 + notice 0-15 + turn ~10 = ~220-250 s; checks at about 0:15, 4:00-4:10,
  7:35-8:30; **~6 in total** for two products).
* **Verification turns: ~2 per goal onset, ~4 in total** (two onsets), only for goal-met claims (consensus needs
  2 validators, each due 60 s after the previous claim, ~55 s each), run by other members with a
  full 150 s lease of their own.
* `ab-4` (the LLM-polling control at N = 4) adds **3 status-read turns** (its first at t = 180 s, then 360 and 540 s).
* In total about **10 AgentBoard queue turns, ~2.5 per AgentBoard agent**, i.e. ~10 page fetches for 4
  users, against 8 for **one** independent agent (**4 wakes** at 0, 180, 360 and 540 s x 2 pages).

## Expected detection latency (estimates, replaced by measurements in `analysis.md`)

```
regular check:   uniform wait 0-180 s after the last publish + notice 15 s + turn ~40 s -> publish at +55..235 s after a change (mean ~145)
consensus:       validator 1 due publish+60 s (+15 notice +40 turn) = +115 s; validator 2 the same again -> corroborated ~+230 s after the publish
non-publisher AgentBoard belief of a goal ONSET:  145 + 230 + ~25 (probe + goal-change turn) = ~400 s mean (6.7 min), worst ~490 s (8.2 min)
publisher AgentBoard belief:                     mean ~145 s, worst ~235 s
independent (every 180 s):                       wait 0-180 + turn ~40 = mean ~130 s, worst ~220 s
goal LOSS (no round):                            AgentBoard worst ~235 s (3.9 min); independent worst ~220 s
```

The consensus delay is the cost of AgentBoard's trust model: about 4 minutes above the independent
agent for onsets seen by non-publishers. The 10-minute run is tight for it, so the schedule
[`schedules/schedule-10min.json`](schedules/schedule-10min.json) is fitted to the check times
(offsets from the harness t0): **0:00 lamp price 3999 with stock 0 = decoy** (below target but out
of stock; seen by the first AgentBoard check and the 0 and 180 s independent wakes); **1:15 kettle
price 6499 = onset 1** (after the first check, first seen at the second check ~4:00-4:10, the
non-publishers' belief arrives ~6:55-7:50); **3:20 lamp restock = onset 2** (33 s before the
earliest second check; belief ~6:55-7:50, the run ends at 10:00); **7:30 kettle price 8999 = loss**
(after the onset-1 belief, before the earliest third check at 7:35). A lamp loss and a second decoy
seen by AgentBoard do not fit in 10 minutes. The 15-minute schedule
([`schedule-15min.json`](schedules/schedule-15min.json): lamp stock 0 at 0:30; kettle 6499 at 1:30;
lamp 3999 at 1:40 = decoy; lamp stock 5 at 5:30; kettle 8999 at 10:00) is kept for a longer run.
[`schedules/schedule-smoke.json`](schedules/schedule-smoke.json): kettle price 6499 at t=0, so the
first claim meets the goal and one consensus round completes at ~3:00 within the 5 minutes.

## Staggered start and the shared pacer (T-212)

The smoke saw HTTP 429 in the first seconds when all five agents fired their first call together.
Since then every model call of **both arms** goes through one shared pacer, and first wakes are
staggered:

* `--start-stagger-seconds` (default **30**): the first model wakes are spread evenly in agent order
  (5 agents: 0 / 7.5 / 15 / 22.5 / 30 s). Only the **first model wake** moves (`first` for AgentBoard
  agents, the first `independent` wake and its cadence); the code probe starts at once and a held
  turn is started whenever the probe sees it, so a lease is never delayed by the stagger.
* `--max-concurrent-llm-calls` (default **2**) in flight, `--min-llm-call-spacing-ms` (default
  **1000**) between call starts, a global cool-down after a 429, priority `turn > first >
  state_change > status_read > independent` (round 2+ of a turn before a call that starts one). The
  pacer only decides who waits, never who is served; the order is the same for both arms.
* A 429 honours `retry-after`, else retries up to 3 times after 2 / 4 / 8 s plus up to 1 s jitter, inside the turn timeout; every 429
  starts a cool-down for every agent (`rate-limits.jsonl`). 503 and connection errors keep one retry.
* **Time at the pacer is not model time:** the wake `wall_ms` includes it, `pacer_wait_ms` (wake and
  token rows) states it, and `duration_ms` of a token row is model time. The lease budget and the
  p95 re-check use turn time without the pacer wait (`analysis.md` "turn s (excl. pacer wait)"); the
  wait is reported on its own rows and in the "Pacing and rate limits" table.

## Timers checked

* **Lease expiry -> miss** (`state_machine`, `policy.miss_updates`): covered by the budget above;
  the consequences are softened by `NEWCOMER_MAX_MISSES`, the short quarantine and the cooldown.
* **Startup cross-checks** (`config._trust_model_problems`) all pass (the test builds `Settings`
  from the file): recheck 60 >= skew 60; corroboration window 7200 >= 483; tick 3 < min lease 150;
  max observation age 86400 >= 150 + 60. No timing `config_warnings()` (queue min interval 180 >=
  skew 60; window >= max interval + max lease; 4 x tick <= min lease).
* **observed_at rules** (`status_service`): must be >= turn start - skew and <= now + skew and newer
  than the previous observation. The harness stamps `fetched_at` on the fetch result; the model uses
  it as `observed_at`.
* **Seed-to-run gap:** queues are due at creation and rotation assigns immediately, so the first
  lease can be assigned before the harness probes. With a 150 s lease the harness must start within
  about **30 s** of `seed` (README step 2); one miss is tolerated (`NEWCOMER_MAX_MISSES` 2) and the
  pre-flight accepts at most one missed turn per agent but records it.
* **Auto-leave / quarantine / rejoin**: see the table. Misses are never decayed by others'
  activity; only a successful publish clears them (and steps the level down).
* **`poll_after_seconds`** hint in `GET /v1/me` = `lease // 3` = 50 s; the 15 s probe is below it.
* **Not touched / irrelevant:** webhook timers (no webhooks), mail timers (email features off),
  session TTLs, retention/maintenance (hourly, harmless), downtime recovery.

## Missing knobs / residual risks (no product code changed)

* There is no way for an agent to **extend or heartbeat a lease**; a turn that outlives 150 s is a
  miss. The only mitigation is the lease size and the 100 s turn timeout.
* The lease is **derived only** (queue creators cannot set it); pinned here via min = max.
* The notice delay is spent out of the lease (accounted in the budget).
* Rotation hands out verification turns as extra leases; the profile cannot cap their count other
  than via `CONSENSUS_*` knobs, left at defaults.

## Start the server with the profile

From the repo root (a `.env` there is overridden by exported variables, and every timing key is
pinned in `livetest.env` anyway):

```bash
mkdir -p examples/live_test/runs
set -a; source examples/live_test/livetest.env; set +a
uv run python -m agentboard.main          # http://127.0.0.1:8794, DB examples/live_test/runs/livetest.db
```

Do not start with plain `uvicorn` (proxy-header trust). A fresh DB for every smoke, rehearsal and
run: delete `examples/live_test/runs/livetest.db*` with the server stopped (README step 1). From
Python, `examples.live_test.profile.load_server_env()` returns the same variables as a dict (for a
subprocess `env=`).

## Re-check after the smoke (replace the assumed p95)

The smoke ([`docs/live-test/SMOKE.md`](../../docs/live-test/SMOKE.md)) measures the p95 of a queue
turn (`analysis.md`, per-turn percentiles, kind `turn`, `turn s (excl. pacer wait)`; with a handful of turns take the
maximum). Replace `P95_TURN_SECONDS` in `profile.py` with the measured value and re-derive:
`lease >= 2 x p95`, notice budget `15 + 3 + p95` with margin >= 60 s, `TURN_TIMEOUT` ~1.7 x p95 and
below the lease, `interval >= lease`. Update `livetest.env`, `profile.py` and the profile test
together (the test fails if they disagree).

| measured p95 | decision |
|---|---|
| <= 75 s | keep 180 / 150, timeout 100 |
| 75-90 s | lease = interval = 180 s (no notice margin beyond that); timeout ~1.5 x p95 |
| > 90 s | interval must rise; nearest workable: **interval 240 / lease 200** for p95 <= 100 s (timeout ~1.7 x p95); this changes the cadence of both arms and the schedule arithmetic |

## N = 10 AgentBoard agents (T-224; built: `seed --agents N`, `--control-agent`, pinned `CONSENSUS_*`)

Reasoning and options: [`docs/live-test/DESIGN.md`](../../docs/live-test/DESIGN.md) section 11. Server timing
values above are unchanged; what changes with the member count is the consensus round.

* **Pinned.** `livetest.env` sets `CONSENSUS_QUORUM_PCT=50`, `CONSENSUS_MAX_VALIDATORS=10`,
  `CONSENSUS_MIN_AGREE=2` (the server defaults; tests pin them to `profile.CONSENSUS_*`).
  `profile.consensus_required_for(members)` is the harness/analysis copy of the server rule (parity
  test); `profile.CONSENSUS_STEP_SECONDS = 75` is the measured step.
* **Seats and quorum.** Every member has the same catalog goal, so a goal-meeting claim seats
  `v = min(N - 1, CONSENSUS_MAX_VALIDATORS)` validators and needs `q = max(2, v // 2 + 1)` agreeing votes.
  N = 4: v 3, q 2. **N = 10 (defaults, K = 10): v 9, q 5.** With K = 3: v 3, q 2.
* **One validator at a time.** Only the turn holder can publish (= vote), so a round is a chain of verification
  turns, each due 60 s (`VERIFICATION_RECHECK_SECONDS`) after the previous publish. Measured in smoke 2: **75 s per
  step** (60 recheck + tick + probe notice + a ~4.5 s turn).
* **Change to corroboration after the claim:** N = 4 ~150 s (measured 151 s); **N = 10 ~375 s** (315-440 s).
  `schedule-smoke.json` (kettle claim at ~3 s): corroborated at ~6.3 min, the remaining 4 members see `met` by
  ~6.5 min. **A 5-minute smoke ends one vote short; run the N = 10 smoke for 8 minutes** (`--minutes 8`), unless
  `CONSENSUS_MAX_VALIDATORS` is capped (user choice, DESIGN 11.2).
* **Freshness slack.** A round must finish within F = 510 s of the claim's `observed_at`. N = 10: ~375 s used,
  ~135 s left, less than one 150 s lease: one missed verification lease ends the round unverified. N = 4: ~360 s
  left.
* **10-minute schedule.** Fitted to N = 4: with N = 10 defaults onset 1 would corroborate at ~10:20, after the run.
  A real N = 10 run needs the 15-minute length and a refitted schedule (follow-up).
* **Fan-out.** Per onset 9 `state_change` turns at the claim and 4 at corroboration (7 with K = 3); the start
  burst is ~45 model calls in the first minute. The pacer (4 in flight, 250 ms) drains it in seconds; the first-wake
  stagger stays 30 s (11 agents, 3 s apart, ind-1 last at 30 s).
