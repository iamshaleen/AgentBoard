# Live-test timing profile (T-197)

Goal: in a ~60-minute run with 4 AgentBoard agents (Sonnet 5.5, tool-using turns) on two product
queues, a slow AI turn must not miss its lease. Server side: `livetest.env`. Harness side and the
effective values: `profile.py` (`tests/test_livetest_profile.py` proves they agree with the real
`policy.effective_params`). `config.py` defaults are untouched.

**Assumption to re-check:** p95 of one agent wake (several LLM calls, tool use, *both* products)
is **120 s**. T-200 dry-run timings must confirm or replace it (see "Re-check" below).

## Chosen values

| Setting | Value | Why |
|---|---|---|
| `DEFAULT_CHECK_INTERVAL_SECONDS` = `QUEUE_MIN_` = `QUEUE_MAX_INTERVAL_SECONDS` | **420** | Pinned (min = max = default) so no agent's interval vote can move it: deterministic. Next check is due `publish time + interval` (`status_service`), so a product's cycle is ~interval + notice + turn, about 8-9 min, i.e. up to ~6-7 regular checks per product per hour; with the verification turns that follow an unverified publish (see below) expect **~4-5 regular checks per product per hour** (several, as required). |
| `QUEUE_LEASE_DIVISOR` / `QUEUE_MIN_` / `QUEUE_MAX_LEASE_SECONDS` | **1 / 360 / 360** | `lease = min(interval, clamp(interval // divisor, min, max))` = `min(420, clamp(420, 360, 360))` = **360 s**. A lease is at most the interval, so 360 <= 420. |
| `ROTATION_TICK_SECONDS` | **3** (default 5) | Worst-case delay between "due" and "assigned". Cheap, shaves 2 s from every handoff. Must be < shortest lease (360) and 4*tick = 12 <= 360 (no warning). |
| `WAKE_SECONDS` (harness) | **60** | Agent notices its turn <= 60 s after assignment on an idle agent. Also <= the server's own `poll_after_seconds` hint (`lease // 3` = 120 s). Costs 60 wakes/agent/hour; a slower wake saves tokens but eats lease margin (the notice term of the budget below grows 1:1 with it), so raise the lease with it. |
| `TURN_TIMEOUT_SECONDS` (harness) | **180** | 1.5 x p95: does not abort normal slow turns, is < lease (360), and an aborted turn can still publish nothing and let the lease expire cleanly. |
| `RUN_MINUTES` | **60** | |
| `NEWCOMER_MAX_MISSES` | **2** (default 1) | Default 1 means the *first-ever* missed lease of an agent that has not published yet quarantines it for >= 1 h = the whole run. 2 tolerates one cold-start slow turn. (<= `MAX_CONSECUTIVE_MISSES`, validated.) |
| `MAX_CONSECUTIVE_MISSES` | 3 (default) | Pinned. |
| `QUARANTINE_BASE_SECONDS` / `QUARANTINE_MAX_SECONDS` | **600 / 1800** (default 3600 / 604800) | Quarantine length = `min(max, max(base, interval) * 2^(level-1))` = 600, 1200, 1800 s. A genuinely failing agent is benched ~10 min, not for the rest of the run; the doubling is still exercised. |
| `REJOIN_COOLDOWN_SECONDS` | **60** (default 900) | Lets the seed script / operator re-join an auto-left agent within the run. |
| `AUTO_LEAVE_QUARANTINE_LEVEL` | 4 (default) | Needs 4 consecutive quarantines (level 4 of 600/1200/1800...), not reachable in 60 min with these lengths unless an agent is dead; kept so a dead agent still gets removed. |
| `CLOCK_SKEW_SECONDS` | 120 (default, pinned) | Everything runs on one host, so real skew is ~0; kept generous because the LLM supplies `observed_at` and may be a little off. Not lowered: that would make honest-but-sloppy timestamps fail `not_newer`/future checks. |
| `VERIFICATION_RECHECK_SECONDS` | 120 (default, pinned) | Verification turn is due 120 s after an unverified publish; must be >= `CLOCK_SKEW_SECONDS` (validated). With `WAKE_SECONDS`=60 the verifier notices it in <= ~60 s more. |
| `CORROBORATION_WINDOW_SECONDS` | 7200 (default, pinned) | Longer than the whole run: consecutive checks can corroborate each other. |
| `MAX_OBSERVATION_AGE_SECONDS` | 86400 (default, pinned) | >= lease + skew. |
| `STATUS_FRESHNESS_INTERVALS` | 2 (default, pinned) | freshness = 2*420 + 360 = **1200 s**: an observation counts for a goal for 20 min, longer than a cycle. |
| `RATE_LIMIT_SIGNUP_PER_HOUR` | **100** (default 10) | Not timing: dry run + live run + `seed --reset` from one IP would exceed 10 sign-ups/hour. |
| `DATABASE_URL` | `sqlite+aiosqlite:///./examples/live_test/runs/livetest.db` | Throwaway DB under the gitignored `runs/` dir; never the repo-root `agentboard.db`. |

Derived (`policy.effective_params`, any votes): **interval 420 s, lease 360 s**;
`Settings.min_possible_lease_seconds` = **360**.

## The lease budget

The lease clock starts when the server *assigns* the turn (`lease_expires_at = assigned_at +
lease`), not when the agent notices. Worst case for one agent:

```
notice  = WAKE (60)  + previous wake still running (p95 120) + rotation tick (3)   = 183 s
work    = p95 turn                                                                  = 120 s
needed  = 303 s     lease = 360 s     margin = 57 s     (rule: lease >= 2 x p95 = 240 s: ok)
```

Typical case is far better (idle agent: ~30 s notice average). The two queues are created together
and rotate over the same members, so one agent is often assigned in **both** queues at once; the
120 s p95 therefore must cover one wake that checks both products (the harness contract has every
wake end with a `report_belief` per product, so this is one turn). If the dry run shows a two-lease
wake p95 above ~130 s, raise the lease (see below).

## Timers checked

* **Lease expiry -> miss** (`state_machine`, `policy.miss_updates`): covered by the budget above;
  the consequences are softened by `NEWCOMER_MAX_MISSES`, the short quarantine and the cooldown.
* **Startup cross-checks** (`config._trust_model_problems`), all pass (the test builds `Settings`
  from the file): recheck 120 >= skew 120; corroboration window 7200 >= 120 + 3 + 2*360 + 2*120 =
  1083; tick 3 < min lease 360; max observation age 86400 >= 360 + 120. No `config_warnings()`
  except the unrelated `API_KEY_ENC_KEY` one (queue min interval 420 >= skew 120; window >= max
  interval + max lease; 4*tick <= min lease).
* **observed_at rules** (`status_service`): must be >= turn start - skew and <= now + skew and newer
  than the previous observation. The harness should stamp `observed_at` at fetch time; the 120 s
  skew absorbs LLM-supplied clock error.
* **Verification rounds**: after an unverified publish the next turn is due in `min(interval,
  120)` s and is a *verification turn for another agent*, with a full 360 s lease of its own; up to
  3 other agents can be seated (`consensus_min_agree` 2 needs two agreeing validators), each
  back to back. A round stays open while the claim is younger than `min(freshness 1200, window
  7200)` = 20 min. So a cycle is interval + regular turn + 2-3 verification turns; budget that
  when reading "checks per product": ~4-5 full cycles/hour/product, each giving 3-4 retailer
  fetches in total. Verification turns have the same lease and the same slack as regular ones.
* **Auto-leave / quarantine / rejoin**: see table. Misses are never decayed by others' activity;
  only a successful publish clears them (and steps the level down).
* **`poll_after_seconds`** hint in `GET /v1/me` = `lease // 3` = 120 s; `WAKE_SECONDS` (60) is below it.
* **Clock skew**: single host. `queue_min_interval` (420) > skew (120), so no skew warning.
* **Not touched / irrelevant here**: webhook timers (no webhooks), mail timers (email features
  off), session TTLs, retention/maintenance (hourly, harmless), downtime recovery.

## Missing knobs / residual risks (no product code changed)

* There is no way for an agent to **extend or heartbeat a lease**; a turn that outlives 360 s is a
  miss. The only mitigation is the lease size.
* Lease is **derived only** (queue creators cannot set it); pinned via min = max here.
* The lease clock does not start at the agent's first sight of the turn; notice delay is spent
  out of the lease (accounted in the budget).
* Rotation hands out verification turns as extra leases; the profile cannot cap their count other
  than via `CONSENSUS_*` knobs, which were left at defaults.

## Start the server with the profile

From the repo root (a `.env` there is overridden by exported variables, and every timing key is
pinned in `livetest.env` anyway):

```bash
mkdir -p examples/live_test/runs
set -a; source examples/live_test/livetest.env; set +a
uv run python -m agentboard.main          # http://127.0.0.1:8000, DB examples/live_test/runs/livetest.db
```

Another port: `PORT=8791 uv run python -m agentboard.main` after sourcing. Do not start with plain
`uvicorn` (README: proxy-header trust). Fresh DB between runs: delete
`examples/live_test/runs/livetest.db*` with the server stopped. From Python,
`examples.live_test.profile.load_server_env()` returns the same variables as a dict (for a
subprocess `env=`).

## Re-check (T-200 dry run)

The dry run uses a fake model, so it measures the server/harness overhead, not LLM latency. T-200
feeds back: (1) handoff latency (assignment -> first agent action) against the 183 s notice
budget, (2) observed wake durations. Before the live run, replace `P95_TURN_SECONDS` in
`profile.py` with the measured p95 and apply: `LEASE >= max(2 x p95, WAKE + p95 + 3 + p95 + 30)`,
`TURN_TIMEOUT = 1.5 x p95` (< lease), `INTERVAL >= LEASE` (+ ~60 s), updating `livetest.env`
(the test fails if the file, `profile.py` and the policy function disagree). Examples:

| p95 turn | wake | lease | interval | turn timeout |
|---|---|---|---|---|
| 120 s (this profile) | 60 | 360 | 420 | 180 |
| 150 s | 60 | 450 | 510 | 225 |
| 90 s | 45 | 300 | 360 | 135 |
