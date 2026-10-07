# Live test: design, methodology check and evaluation of T-196..T-199

Status: retro architect stage (T-203), written 2026-10-07 against commit `cd33b0d`, **recalibrated the same day to the
user's answers D-1..D-4 (section 8): MCP only, one independent agent and queue interval both 180 s, a 15-minute run
preceded by a smoke test, report only (no pass/fail bars).** The live-test tooling was built without an architect or
review stage; this document fixes the requirements, checks the methodology of the token comparison, grades what exists, and
lists the fixes. The two retro reviews (`docs/reviews/code-review-livetest.md`, CR-LT-1..24;
`docs/reviews/security-livetest.md`, SEC-LT-1..10) are folded in: section 5 evaluates, section 6 is the single ordered fix
list, section 7 maps every finding to a fix. Facts below were checked in the code (file:line) or measured in-process (no
server, no API call); numbers marked **(est.)** are the architect's back-of-envelope and must be replaced by measured values.

## 1. Goal and the question

The test answers one question: **for the same watch goal on the same products, at the same checking cadence, how many tokens
(and dollars) do N Sonnet 5.5 agents spend when they coordinate through AgentBoard, compared with N independent agents that
each check the store themselves, and what does AgentBoard cost in detection delay and correctness?** It also shows whether
live LLM agents, each with its own account and API key, can use the AgentBoard MCP server correctly (turn-aware loop, publish,
consensus). **The test reports numbers and does not pass or fail the business case** (D-4): tokens per user-hour, per check,
per detected change, detection latency, accuracy, the break-even group size N* and the sensitivity to page weight. Reading
them against the business case is the owner's call and happens after the run.

## 2. Requirements baseline

| ID | Requirement (source) | Testable by |
|---|---|---|
| R-1 | Record tokens per agent per LLM call from the API `usage` fields (input, output, cache read, cache write), plus wall time and tool calls (T-199, "number of tokens used in both scenarios") | token JSONL totals equal the sum of the API usage; every number in the report traces to a raw file |
| R-2 | The report states the comparison with explicit normalisations: tokens and $ per user-hour, per check, per detected change, per correct confirmed detection; AgentBoard vs independent at the **same 180 s cadence**; no verdict (D-4) | `analyze` output reproducible from the run folder alone |
| R-3 | Scenario A: 4 AgentBoard agents, each its own account + API key + named agent, all joined to both queues (>= 3 accounts per queue so a claim can ever confirm, MIN_AGREE 2); email features off | seed state: 4 accounts, 4 keys, 2 queues, 8 memberships |
| R-4 | Turn-aware loop: an AgentBoard agent fetches the store only while it holds the lease (regular or verification turn); it learns the turn by a code-side poll, not through the model; otherwise it uses AgentBoard's shared status. Deviations are recorded | `violations.jsonl` empty or explained; fetch count equals turns held |
| R-5 | The AgentBoard agents act through the **MCP server** (`/mcp`, bearer key, `X-AgentBoard-Agent`) using its real tool surface (D-1 "MCP only") | tool-call record shows the real tool names |
| R-6 | Scenario B: one independent agent (count configurable) with no AgentBoard tool, prompt or request, checking the store every 180 s (D-2) | the independent toolbox has fetch + report only; zero AgentBoard requests |
| R-7 | Fairness: same model `claude-sonnet-5-5` (one definition), base prompt, goal, effort, token limit, run length, store and **checking cadence (180 s)** for all arms | config in one place; asserted by tests |
| R-8 | Test website: two products with public price + stock pages (~10k tokens per fetch), operator control protected by token and loopback, timestamped change log as ground truth, repeatable change schedule, no outbound network | store tests; change log vs schedule |
| R-9 | Timing: lease <= interval (180 s) and >= 2 x p95 of one AgentBoard turn; a 15-minute run sees about 4 regular checks per product; the server boots with the profile and its startup validation passes; `config.py` defaults unchanged | profile test; boot check; turn wall times from the smoke and the run |
| R-10 | The consensus path (strict majority, MIN_AGREE 2, verification turns) is exercised by goal-flipping store changes, so detection delay includes real consensus delay | status history shows corroborated claims for the scheduled onsets |
| R-11 | Detection quality: latency, misses and false detections per agent, measured against the store change log; the 15-minute schedule has two goal onsets, one goal loss and a decoy (below-target price while out of stock), each state held longer than the worst-case detection time | analysis table per transition and agent |
| R-12 | Lease misses and quarantines are visible and explained (server-side evidence, not only harness logs) | queue samples, status history, `/v1/me` snapshots in the run folder |
| R-13 | Safety: cost caps, kill switch, `--confirm-spend`, `ANTHROPIC_API_KEY` from env only and never logged, throwaway DB (never `agentboard.db`), secrets file 0600 and gitignored, store bound to loopback | tests; file modes; grep of outputs |
| R-14 | Free rehearsal: a fake model drives the whole stack with real store/server, no API call | fake-model run completes with all files |
| R-15 | One documented, repeatable procedure with a fresh DB, aligned schedule start, a smoke test before the main run, pre-flight checks and a run folder with all raw outputs (T-201) | a second operator can run it from the README |
| R-16 | No change to `src/agentboard` (T-196..T-200 contract LT-1) | `git diff` of `src/` empty |

## 3. Architecture of the test

```
 store (127.0.0.1:8100)        AgentBoard server (:8794, livetest.env profile, throwaway DB)
  pages + operator + change log     /mcp (bearer key)   /v1/** REST    rotation tick 3 s
        ^   ^                              ^                 ^
        |   | fetch_store_page             | MCP tools       | ground-truth probes (queue samples, snapshots; no tokens)
        |   +-------------------------+    |                 |
        |                             |    |                 |
   schedule (t0 = harness t0)    harness (one process, 5 agents, run 15 min)
                                  ab-1..ab-4: code probe `whoami` every 15 s; one model turn per
                                              queue turn / goal change (S-2); ab-4 also an LLM status read every 180 s
                                  ind-1:      model turn every 180 s, fetch only, no AgentBoard
                                  recorder: tokens-<agent>.jsonl, beliefs, violations, wakes,
                                  queue-samples, status-history, summary.md   -> run folder
                                  analyze: tables for token-report.md (T-202)
```

Components (as built, with the target state in section 6): store `examples/live_test/store/`, timing `livetest.env` +
`profile.py` + `TIMING.md`, seed `seed.py` (writes `.secrets/agents.json`), harness `harness/` (agent loop, tools, recorder,
fake and real LLM), outputs under `runs/<ts>/`.

### 3.1 Timing profile (recalibrated for 180 s)

Inputs and reasoning. Under S-2 the model runs only on a turn, so a turn is: code poll notices the assignment (<= 15 s) ->
one model turn **per queue turn**: `fetch_store_page` (~10k-token result), `publish_status` (needs `platform`, `currency`,
`observed_at`, price), a closing message. That is 3 model calls; with a 6k-token tool prefix, a 10k-token page and medium
effort I assume **p95 = 60 s per queue turn (est.)**, typical 25-40 s. Turns for different queues run concurrently, so a
two-queue assignment does not queue up behind itself.

| Setting | Value | Reason |
|---|---|---|
| `DEFAULT_CHECK_INTERVAL_SECONDS` = `QUEUE_MIN_` = `QUEUE_MAX_INTERVAL_SECONDS` | **180** | user D-2; pinned so votes cannot move it |
| `QUEUE_LEASE_DIVISOR` / `QUEUE_MIN_LEASE_SECONDS` / `QUEUE_MAX_LEASE_SECONDS` | **1 / 150 / 150** | lease = min(interval, clamp(interval, 150, 150)) = **150 s**, <= interval 180, >= 2 x p95 (120). Budget: notice 15 s probe + 3 s tick + p95 60 s = 78 s, **margin 72 s**. `Settings.min_possible_lease_seconds` = 150 |
| `ROTATION_TICK_SECONDS` | 3 | worst assignment latency; 3 < 150, 4 x 3 <= 150 |
| AgentBoard code probe cadence (`AB_PROBE_SECONDS`) | **15 s** | `whoami(active_only=true)` over MCP, 0 tokens, 4 reads/min per key vs the 120/min limit; below the server's own hint (`poll_after_seconds` = lease // 3 = 50 s) because the lease is short; a production client may poll at the hint (notice <= 50 s, margin would drop to 37 s) |
| Independent wake (`IND_WAKE_SECONDS`) and `ab-4` LLM status-read wake | **180 s** | iso-cadence with the queue interval (D-2) |
| `TURN_TIMEOUT_SECONDS` | **100** | 1.7 x p95, < lease 150; an aborted turn charges a conservative cost (F-5) |
| `RUN_MINUTES` | **15** | user D-3 |
| `CLOCK_SKEW_SECONDS` / `VERIFICATION_RECHECK_SECONDS` | **60 / 60** | the next validator is due 60 s after a claim instead of 120 s, which shortens consensus by about 2 min; needs recheck >= skew; observation time is stamped by the harness fetch result (`fetched_at`) so the model cannot drift, one host so real skew ~0. Fallback to 120/120 if the smoke shows `not_newer`/`before_turn` publish errors |
| `CORROBORATION_WINDOW_SECONDS` | 7200 | kept; startup check needs >= 60+3+2x150+2x60 = 483 |
| `MAX_OBSERVATION_AGE_SECONDS` / `STATUS_FRESHNESS_INTERVALS` | 86400 / 2 | freshness = 2 x 180 + 150 = **510 s** (> one check cycle of ~235 s, so a corroborated "met" survives until the next check) |
| `NEWCOMER_MAX_MISSES` / `MAX_CONSECUTIVE_MISSES` | **2** / 3 | one cold-start miss does not quarantine (default 1 would bench an agent for the run) |
| `QUARANTINE_BASE_SECONDS` / `QUARANTINE_MAX_SECONDS` | **180 / 360** (was 600/1800) | quarantine = min(max, max(base, interval) x 2^(level-1)) = 180, 360 s: a failing agent is benched 3-6 min of a 15-minute run, not for the rest of it |
| `REJOIN_COOLDOWN_SECONDS` / `AUTO_LEAVE_QUARANTINE_LEVEL` / `RATE_LIMIT_SIGNUP_PER_HOUR` | 60 / 4 / 100 | unchanged |
| Verdict on 180 s | **holds** | a safe lease exists: 150 s works for p95 <= 75 s; the limit is p95 <= 90 s with lease = interval = 180 s (no margin for notice beyond 90 s). If the smoke measures p95 > 90 s the interval must rise (nearest workable: 240 s with lease 200 s for p95 <= 100 s). Not reached with the S-2 turn size |

Seed-to-run gap: queues are due at creation and rotation assigns immediately, so the first lease can be assigned before the
harness probes. With a 150 s lease the harness must start within about 30 s of `seed`; one miss is tolerated
(`NEWCOMER_MAX_MISSES` 2) and the pre-flight accepts <= 1 missed turn per agent but records it.

### 3.2 Expected activity in 15 minutes (est.)

Regular check cycle per product = interval 180 + notice ~15 + turn ~40 = **~235 s**, first check at ~0:10, so checks at
about 0:10, 4:05, 8:00, 11:55 (**~4 per product, 8 in total**). Verification turns only for goal-met claims (consensus
needs 2 validators, 60 s apart, ~55 s each): **~2 per goal onset, ~4 in total**. Hence **~12 AgentBoard queue turns, ~3 per
AgentBoard agent**, i.e. ~12 page fetches for 4 users (versus 10 for **one** independent agent, which wakes at 0, 3, 6, 9,
12 min and fetches both pages each wake). Per AgentBoard agent additionally: 1 first-wake model call, ~3 goal-change wakes
(kettle onset confirmed, kettle loss, lamp onset confirmed) of ~2 calls each; `ab-4` adds 4 status-read wakes (the first at t=180 s). About 9
model calls per AgentBoard agent for turns plus ~8 for wakes; ~17 calls for the independent agent (5 wakes x 3-4).

### 3.3 Run procedure

Design decision S-3: each harness run is self-contained and armed by the harness; a smoke test, a rehearsal and the real run
never share AgentBoard state.

1. Fresh state, in this order: stop everything; delete `runs/livetest.db*`; start the AgentBoard server with `livetest.env`
   (port **8794**, S-5); start the store (change log in the run folder `$R`).
2. `seed` immediately before the harness, same shell sequence (gap < 30 s, section 3.1). `seed` refuses a server holding
   anything but live-test data.
3. Harness start: pre-flight (4 agents active, unquarantined, <= 1 missed turn, both queues pristine, no status published
   yet, server is the live-test one); then `POST /operator/run/start` on the store (reset both products, write a
   `run_start` marker, start the schedule clock): scheduled offsets count from the harness t0 (CR-LT-1).
4. **Smoke test first (needs the user's go-ahead for the spend):** the real stack for **5 minutes** on
   `schedule-smoke.json` (kettle goal onset at t=0, so the first claim meets the goal and one full consensus round fits),
   all 5 agents, cap $1.00, est. $0.5-0.7. Operational gate (not a result bar): no fatal API error, no missed lease without
   a cause, at least one corroborated claim, measured p95 turn <= 75 s, publishes accepted with skew 60. Then repeat from
   step 1.
5. Real run: **15 minutes** on `schedule-15min.json`; queue/worker samples every 30 s; at the end status history per queue and
   `/v1/me` per agent are saved; caps, circuit breaker and Ctrl-C stop cleanly; `summary.md` carries a FAKE or REAL watermark.
6. A free fake-model rehearsal at the same timings (3 min) may precede step 4; it is followed by the same reset.
7. `analyze` the run folder; write `docs/live-test/token-report.md` (T-202); copy `summary.md` and the analysis into
   `docs/live-test/runs/<ts>/` (the rest of `runs/` stays ignored; archive the raw folder outside the repo).

## 4. Methodology check of the token comparison

**Overall verdict: as built, not yet a fair or complete measurement of the claim; after the fixes and the recalibration to
D-1..D-4, yes, within the limits of a single 15-minute run.** The loop, recorder and safety parts are sound. Four things
distorted or hid the result: the REST shortcut (a), the LLM-polled turn signal (b), the unmatched independent cadence (c,
fixed by D-2) and missing AgentBoard-side evidence (d). All are fixable without changing the product.

**(a) REST instead of `/mcp` (settled by D-1: MCP only).** The user asked to test the MCP server; the harness never touches
it (`tools.py:1-13`). REST and MCP share the same operations (parity tests), so domain logic is exercised, but not the MCP
transport (FastMCP stateless HTTP, per-request bearer auth, argument validation such as `StrictBool` and decimal-string
prices, rate-limit step, error rendering) and, for the business case, not **what an LLM agent sees**: the real tool list and
outputs. Measured in-process with `build_server(...).list_tools()`: **17 tools, 19.6k characters of name + description +
schema, about 5k tokens (est., chars/4)**, plus 1.0k characters of server `instructions`. The harness presents 5 bespoke
tools of 2.7k characters (about 0.7k tokens) with names that do not exist on the server (`get_queue_turn`), hand-trimmed
results (CR-LT-5) and a `publish_status` that hides `platform`, `currency`, `observed_at`, idempotency key and
`platform_ref` from the model. AgentBoard input tokens are therefore understated by about 4.5k tokens on every model call.
**MCP is the only model-facing path for AgentBoard agents**, via the `mcp` client SDK (already a dependency of the server)
over streamable HTTP, passing `tools/list` schemas, `instructions` and tool results through unchanged (an allowlisted variant
may be reported as a sensitivity only). REST stays for non-LLM ground-truth probes (queue samples, snapshots, the
read-only `GET /v1/me` lease check), which cost no tokens.

**(b) Turn-aware loop and idle wakes (settled, S-2).** As built, every wake invokes the model for every agent and the
harness polls `GET /v1/queues/{id}` (which also lazily advances rotation, CR-LT-6): an AgentBoard agent that does not hold
the turn still pays a model turn just to learn "not my turn". That is not the loop AgentBoard claims to enable. The server's
turn signal is `whoami(active_only=true)` / `GET /v1/me` (`worker.is_my_turn`, `turn_kind`, `lease_remaining_seconds`,
`poll_after_seconds`), read-only and free of tokens when polled by code. Either fixed policy biases the headline:
always-LLM overstates AgentBoard's cost, code-gating understates it for hosts that cannot gate. **Decision: the headline arm is
the code-driven loop; one agent is a control that bounds the other side.**
* Each AgentBoard agent polls `whoami(active_only=true)` over MCP in code every 15 s (0 tokens). It starts a model turn
  (i) on the first probe, (ii) **per queue** when it holds a turn (regular or verification; concurrent across queues, never
  two for one queue), (iii) when its goal status for a queue changes (`goal_status`/`goal_reached`), so it can act on the
  result. At all other times code records the belief from `get_latest_status` (`beliefs.jsonl` `source: code`; written on
  change plus a 180 s heartbeat).
* **`ab-4` is the LLM-polling control**: besides the same code-driven turns it runs a model turn every 180 s that reads
  `get_latest_status` for both queues (the always-LLM policy at the independent agent's cadence). Its status-read wakes give
  *tokens per idle wake*, which with the measured turn cost gives the ungated bound for all four agents without a second
  run. `ab-4` is excluded from the headline mean and reported on its own line; its turn costs are a variance check on
  `ab-1..3`.
* The independent agent cannot be gated: it must read pages to know anything, so it runs a model turn every 180 s.

**(c) Comparison unit and cadence (D-2 makes it iso-cadence).** Independent agents do not interact, so cost is linear in
their number: one independent agent measures the per-user cost and N users cost N times it; this extrapolation is valid and
need not be run N times. Unit: **tokens per user-hour** (headline arm `ab-1..3` and the fleet total / 4 versus the one
independent agent, extrapolated from 15 minutes to an hour and stated as such), with product count held equal (2).
Secondary: per check (tokens per store fetch turn), per detected goal transition, per *correct confirmed* detection
(detected within the window, no false goal_met). Model **(est.)**, with parameters filled from the run:

```
independent tokens/user = W_ind * (P*f + o_ind)             W_ind = its wakes (5), P = 2 products, f = page tokens
AgentBoard tokens/user  = T_fetch / N + o_agent [+ o_idle*W_idle if ungated]
   T_fetch: fleet tokens of all queue-turn model turns (~12 turns, shared, ~490k raw, est.)
   o_agent: per-agent first wake + goal-change wakes (~56k raw, est.)   o_idle: one status-read wake (~24k raw, est.)
```

Illustrative numbers: independent ~335k raw tokens per user per 15 min; AgentBoard at N=4: gated ~180k (about 0.5x),
ungated (ab-4 policy) ~300k (about 0.9x); break-even group size N* about 2 (gated) and about 4 (ungated). These are
estimates; the report computes N* from measured values, and reports raw tokens, fresh tokens and dollars separately. With
iso-cadence the saving comes only from sharing fetches across users (the 1/N term) and is paid for by AgentBoard's
per-agent overhead; at N=1 AgentBoard cannot win.

**(d) Detection quality, run length and schedule arithmetic.** Beliefs are recorded (`tools.py:327`) and the store log gives
ground truth, so latency and false positives are computable once F-3, F-9 and F-12 exist. Server facts: the next regular
check is due publish + interval (180 s); verification rounds open **only for a claim that meets at least one other member's
goal** (`DESIGN_ADDENDUM.md` C-6, K-36; so TIMING.md's "3-4 fetches per cycle" was wrong for non-goal cycles); the publisher's
own `goal_reached` is true at once; the other three see `unverified` until two validators agree. Timing per event (est.):

```
regular check:   uniform wait 0-180 s after the last publish + notice 15 s + turn ~40 s     -> publish at +55..235 s after change (mean ~145)
consensus:       v1 due publish+60 s (+15 notice +40 turn) = +115 s; v2 the same again       -> corroborated ~+230 s after publish
non-publisher AB belief of a goal ONSET:   145 + 230 + ~25 (probe + goal-change wake) = ~400 s mean (6.7 min), worst 235 + 255 = ~490 s (8.2 min)
publisher AB belief:   mean ~145 s, worst ~235 s        independent (every 180 s): wait 0-180 + turn ~40 = mean ~130 s, worst ~220 s
goal LOSS (no round, v = 0): AgentBoard worst ~235 s (3.9 min); independent worst ~220 s
```

The consensus delay is the cost of AgentBoard's trust model and is visible only for onsets seen by non-publishers: about
4 minutes above the independent agent's delay. A state must therefore be held >= 9 min after an onset and >= 5 min after a
loss to be detected before it ends. **Schedule for 15 minutes** (offsets from harness t0; `schedule-15min.json`):

| t | product | change | truth afterwards | why this time |
|---|---|---|---|---|
| 0:30 | nimbus-lamp | stock 0 (price 5999) | goal false | after the first check, so the first claim is the baseline |
| 1:30 | aurora-kettle | price 6499 | goal TRUE (**onset 1**) | next check ~4:05, confirmed ~8:20, worst 9:40 |
| 1:40 | nimbus-lamp | price 3999 | goal false (**decoy**: below target, out of stock) | held 3:50 to 5:30, so at least one AgentBoard check (every ~3:55) and the 3:00 independent wake see it |
| 5:30 | nimbus-lamp | stock 5 | goal TRUE (**onset 2**) | next check ~8:00, confirmed ~12:10, worst 13:40 (1:20 before the end) |
| 10:00 | aurora-kettle | price 8999 | goal false (**loss**) | next check ~11:55, worst 14:00 |

Scorable: **3 transitions plus 1 decoy**; AgentBoard gives up to 4 agents' beliefs per transition (12 samples), the
independent agent 3. That is descriptive latency data, not statistics. `schedule-smoke.json`: kettle price 6499 at t=0 (5
minutes: first claim meets the goal, consensus completes at ~3:00). Token totals are dominated by structure (turn and fetch
counts) and are measured adequately in 15 minutes; latency is not.

**(e) Page weight.** 40 KiB of HTML built from a word list is about 10k tokens (est.): mid-range for what an agent's fetch
tool returns from a real retailer (raw HTML is 10x larger; converted or truncated text is 3k-30k tokens). The price block sits
at the top, easier than real pages (JSON-LD), which flatters extraction accuracy for both arms alike. Page tokens enter the
comparison linearly: record `tool_result` size per call, derive f from usage deltas, and publish the sensitivity at f = 2k,
10k, 30k from the model in (c). No second page-weight run.

**(f) Prompt caching.** The client sends a top-level `cache_control` (`llm.py:87`): a page is written once per turn at 1.25x
input price and read at 0.1x in later rounds. The tools + system prefix is identical across turns and across the four
AgentBoard agents (~6k tokens with MCP schemas, above any cacheable minimum), and the 180 s cadence is inside the 5-minute
TTL, so the prefix stays warm for all arms; the AgentBoard agents warm it for each other (CR-LT-20), the single independent
agent only for itself. Therefore: raw tokens processed (input + cache write + cache read + output) are the headline "number
of tokens"; fresh tokens (input + cache write) and dollars are separate columns; compare sums, not single agents. The
independent agent's ~1.4k-token prefix may be below the minimum cacheable size; the smoke shows it in `cache_creation`.

**(g) n = 1 run.** One 15-minute run, one model sample per turn; variance comes from thinking length, extra rounds, protocol
slips and rotation phase, and the sample is small: ~12 AgentBoard turns, 5 independent wakes, 3 transitions. Mitigations:
per-turn and per-wake distributions (p50/p90) rather than only totals; headline from measured per-turn and per-wake
parameters through the model in (c); `ab-1..3` and `ab-4` as within-run replicates of the turn cost; no significance claim.
The user chose one short run (D-3); a repeat is the only way to tighten this and is not planned. The 4x extrapolation of one
independent agent is sound (no interaction).

Other notes. One-time AgentBoard costs (sign-up, goal join) are excluded and stated as such. A fresh conversation per turn
(no memory) is an assumption favouring neither arm. An aborted turn loses its in-flight usage (F-5 charges an estimate and
the summary flags it). **Cost (est.):** independent ~5 wakes x $0.07-0.09 = **~$0.45**; AgentBoard turns ~12 x $0.05 =
~$0.6, goal-change and first wakes ~$0.4, `ab-4` status reads ~$0.15: **total ~$1.5-2.5** for the 15-minute run
(smoke ~$0.5-0.7). **Caps:** global **$5.00**, runaway sub-caps **$1.50** per agent (about 3x the estimate of the dearest
agent); after the smoke, set the global cap to 2x the smoke cost scaled to 15 minutes if that is lower than $5.

## 5. Traceability and evaluation

| R | Implemented at | Status | Reason |
|---|---|---|---|
| R-1 | `harness/agent.py:152-185`, `llm.py:100-105`, `recorder.py:134` | Met | exact API usage per call incl. cache and thinking in output; timeout loses one call (disclosed) |
| R-2 | `recorder.py:154-200` (`summary.md`: per-agent and per-kind means only) | Partly | no per-user-hour/per-change normalisation, no idle/turn split, no matched cadence, no `analyze` |
| R-3 | `seed.py:289`, `:342`, `:386`; `examples/live_test/seed.py` tests | Met | 4 accounts/keys, 2 queues, 8 memberships, idempotent, 0600 file |
| R-4 | `tools.py:235-306`, `agent.py:40-53` | Partly | lease truth read from AgentBoard before every fetch; violations logged; but the turn is learned through the LLM every wake and via `GET /v1/queues/{id}` (advances rotation) instead of read-only `/v1/me`; prompt is a recipe on bespoke tools (CR-LT-6, R-5) |
| R-5 | `tools.py:1-13`, `:115` | **Missing** | REST only, bespoke tool names/schemas; MCP transport and real tool surface untested |
| R-6 | `tools.py:115-118`, `agent.py:55-60` | Met | fetch + report only, prompt never names AgentBoard |
| R-7 | `config.py:16-22`, `agent.py:21-37`, `loop.py:104-125` | Partly | model/effort/prompt/wake identical; independent arm at 7x the AgentBoard polling frequency, single cadence only |
| R-8 | `store/app.py:148-154`, `pages.py:68-130`, `state.py:106-146`, `schedule.py:49-86`, `operator_auth.py:47-74` | Met | pages, operator (403 non-loopback, 401 token), append-only log, schedule; but schedule t0 = store start, not harness start, and no schedule shipped (R-11) |
| R-9 | `livetest.env`, `profile.py:14-30`, `tests/test_livetest_profile.py` | Partly | values coherent and tested against `policy.effective_params`; p95 not measured on a real LLM; profile is for 420/360 s and 60 min, must be redone for 180/150 s and 15 min (3.1); TIMING.md verification claim wrong (section 4d); no pre-flight against missed-lease state |
| R-10 | `seed.py:386` (memberships); nothing triggers goal-met claims | Partly | consensus is possible but only exercised if the schedule flips the goal; none shipped |
| R-11 | beliefs `tools.py:327`; ground truth `state.py:136` | **Missing** | no schedule with onsets/losses/decoy (15-minute schedule in 4d), no analysis of latency/false/miss |
| R-12 | `wakes.jsonl`, `violations.jsonl` only | **Missing** | no server-side queue samples, status history or `/v1/me` snapshot; README admits the join is open |
| R-13 | `cli.py:132-139`, `loop.py:157-202`, `recorder.py:26,80`, `seed.py:264`, `operator_auth.py:39-40`, `.gitignore` | Partly | cap, kill switch, confirm flag, redaction, 0600/0700, loopback exist; gaps: runaway fetch fan-out and aborted-call spend (SEC-LT-2/3), no wrong-server guard (SEC-LT-1), nan/negative CLI values (SEC-LT-4), file-mode and ignore gaps (SEC-LT-8) |
| R-14 | `llm.py:111-303` (`FakeLLM`), `cli.py:145` | Partly | works, but scripted to the bespoke tool names (F-1), summary not watermarked as fake (CR-LT-7), fake server more permissive than the real one (CR-LT-15) |
| R-15 | `README.md` | Partly | steps exist; missing fresh-DB rule, seed-then-run adjacency, schedule alignment, pre-flight, post-run collection |
| R-16 | contract LT-1; no `src/agentboard` file in the imported commit's live-test paths (orchestrator log: 0 files changed) | Met | |

Review findings (T-204): code review 1 High / 7 Medium / 11 Low / 5 Info; security review 0 Critical /
0 High / 3 Medium / 6 Low / 1 Info. Mapping: section 7. The design-level ones are settled in section 4
and section 6 (CR-LT-1, -5, -6, -8, -4, -23 and SEC-LT-1, -2, -3).

Verdict per task (all 90 livetest tests pass in-process; ruff/mypy reported clean by the coders):

| Task | Correct | Needed | Meets requirements | Verdict |
|---|---|---|---|---|
| T-196 store | Yes, except CR-LT-1 (High): schedule clock = store start, so a rehearsal consumes the scripted changes; SEC-LT-9 hardening gaps | Yes (ground truth + page cost) | R-8 yes; R-11 no (no schedule file, t0 not aligned) | Accept after F-3, F-17 |
| T-197 timing | Yes for 420/360 s and 60 min (config boots, invariants tested); p95 is an assumption (CR-LT-23); PORT 8000 collides with a dev server (SEC-LT-1) | Yes | R-9 not for the new 180 s / 15-minute scope; doc error on verification rounds | Recalibrate (F-19, section 3.1), then F-4, F-14 |
| T-198 seed | Yes; partial sign-up failure orphans keys (CR-LT-11); no wrong-server guard (SEC-LT-1) | Yes | R-3, R-10 prerequisites met; docs say in-stock is the agents' judgement, but the server's `goal_reached` already requires in stock | Accept after F-4, F-18 |
| T-199 harness | Loop, recorder, kill switch, redaction correct; real client path untested (CR-LT-2); spend guards incomplete (SEC-LT-2/3); no circuit breaker (CR-LT-3); `max_tokens` vs thinking (CR-LT-4) | Yes | **No**: R-5 missing, turn signal polled through the LLM and via the rotation-advancing endpoint (CR-LT-6), R-7/R-2 partly, R-11/R-12 missing | Rework tool layer and loop (F-1, F-2), then guards and instrumentation (F-5..F-11, F-15, F-16) |

Built but not needed (over-build, all small): store `GET /` index and `/healthz` (harmless, the
healthz is used by the README), seed `--reset` that leaves stale accounts (no delete API; acceptable),
the fake model's own store-page parser (needed for the rehearsal; keep). Nothing needs removal; the
bespoke REST tool layer in `tools.py` becomes obsolete after F-1 except the lease probe.

Risks: the real-model call path has never run (parameter acceptance unverified); cost estimate is
likely low (section 4); store schedule runs from store start so events can fire during the rehearsal
or before the harness starts; agents left idle between seed and run accrue missed leases and can be
quarantined (600 s+ with the old profile; 180 s with the new) before the first wake, silently reducing the AgentBoard arm to fewer than
the required 3 accounts per queue; a gap between rehearsal and run leaves polluted queue state;
`lease_at_start` is read by a call that can itself trigger rotation (documented); real-run output
`summary.md` is the only non-ignored file, so raw evidence is lost unless the run folder is archived
outside the repo (decide at T-201); in fact the `!runs/*/summary.md` ignore negation does not work (SEC-LT-8), so nothing from a run is tracked unless copied (F-18, F-14); one confused model response can multiply fetch cost before the cap is consulted (SEC-LT-2); aborted calls are billed but never counted (SEC-LT-3); a systematic API 4xx would run all 60 minutes unnoticed (CR-LT-3); `seed`/harness default to `:8000`, the normal dev-server port (SEC-LT-1).

## 6. Fix list

### 6.1 Design decisions (S-n settled by the architect; the user's answers D-1..D-4 are recorded verbatim in section 8)

* **S-1 MCP only (D-1).** AgentBoard agents reach AgentBoard through `/mcp` with the server's real tool list, descriptions,
  `instructions` and tool outputs passed to the model verbatim (CR-LT-5). REST is used only by non-LLM probes.
* **S-2 Turn-aware loop in code (4b).** Agents poll `whoami(active_only=true)` over MCP every **15 s** in code (0 tokens);
  one model turn **per queue turn** (regular or verification), one on the first probe, one on a goal-status change; other
  beliefs are recorded by code. `ab-4` is the always-LLM control (a status-read model turn every 180 s; upper bound, outside the
  headline mean). The lease probe uses read-only `GET /v1/me` `worker.is_my_turn`, never `GET /v1/queues/{id}` (CR-LT-6).
* **S-3 Run control (CR-LT-1).** The harness arms the store with `POST /operator/run/start` (reset + marker + schedule clock);
  AgentBoard state is never reused: fresh DB + fresh seed before the smoke, any rehearsal and the real run.
* **S-4 Cost control (CR-LT-8, SEC-LT-2/3).** One global cap stops everyone (kept: the arms are deliberately unequal, so a
  symmetric per-agent cap is not meaningful): **$5.00** for the 15-minute run, **$1.00** for the smoke; per-agent runaway
  sub-caps **$1.50** (an agent tripping its sub-cap stops, the run continues and is flagged `agent_cap`); a pre-call reserve
  check; aborted calls charged a conservative estimate; `max_retries=0`; after the smoke the global cap may be lowered to 2x
  the scaled smoke cost.
* **S-5 Wrong-target protection (SEC-LT-1).** The live-test AgentBoard runs on port **8794**; seed and harness are
  loopback-only unless `--allow-remote` and refuse a server that holds anything other than live-test data. A product marker
  (`INSTANCE_LABEL` in `/healthz`) is a `src/agentboard` change for the gate, deferred.
* **S-6 Model parameters (CR-LT-4).** `max_tokens` 16000 for every agent; thinking at the model default and effort `medium`,
  identical for all agents; every `max_tokens` or refusal stop is counted and surfaced.
* **S-7 Smoke instead of a pilot (D-3, CR-LT-23).** A 5-minute real run of the whole stack (est. $0.5-0.7, cap $1.00) on
  `schedule-smoke.json` precedes the 15-minute run. A one-call smoke cannot show the things that fail in practice (lease
  hand-off, `observed_at` acceptance with skew 60, consensus, MCP publish arguments). The 10-minute second tier is dropped:
  it would cost two-thirds of the real run. Operational gate only (3.3, step 4), no result bar.
* **S-8 Report only (D-4).** No pass/fail bars anywhere (`analyze` has no bar config); T-202 reports numbers.

### 6.2 Interface contract LT-2 (so the three fixer groups can work in parallel)

* Profile constants (`profile.py`, `livetest.env`): `CHECK_INTERVAL_SECONDS=180`, `LEASE_SECONDS=150`,
  `ROTATION_TICK_SECONDS=3`, `AB_PROBE_SECONDS=15`, `IND_WAKE_SECONDS=180`, `TURN_TIMEOUT_SECONDS=100`, `RUN_MINUTES=15`,
  `P95_TURN_SECONDS=60`; server env additionally `CLOCK_SKEW_SECONDS=60`, `VERIFICATION_RECHECK_SECONDS=60`,
  `NEWCOMER_MAX_MISSES=2`, `QUARANTINE_BASE_SECONDS=180`, `QUARANTINE_MAX_SECONDS=360`, `PORT=8794`. Smoke: `--minutes 5`.
* Store: `POST /operator/run/start` (bearer token, loopback) -> 200 `{"run_id","started_at"}`. It resets both products to the
  catalog initial state, appends `{"ts","source":"run_start","run_id"}` plus one `{"source":"reset",...}` line per product to the
  change log, and starts the schedule clock; no schedule runs before the first call; a second call restarts. A schedule
  entry with no effect is logged as `{"source":"schedule","changed":false,...}`. Schedule files:
  `examples/live_test/schedules/schedule-15min.json` (at_seconds 30 lamp stock 0; 90 kettle price 6499; 100 lamp price 3999;
  330 lamp stock 5; 600 kettle price 8999) and `schedule-smoke.json` (at_seconds 0 kettle price 6499).
* Harness: `--store-operator-token-file PATH` (any run with a schedule) makes it call `run/start` at t0 and write `run.json`
  `{run_id, mode: real|fake, t0, cadences, arms, git commit, profile values, caps}`; `--independent N` (default 1),
  `--independent-wake-seconds` (default 180), `--ab-probe-seconds` (default 15). The fetch tool result starts with a
  `fetched_at: <UTC ISO>` line (same for both arms); the prompt tells the model to use it as `observed_at`.
* Run folder: `wakes.jsonl` one line **per model turn** with `kind` (`first|turn|state_change|status_read|independent`), `queue`
  (for `turn`), `llm_calls`, `wall_ms`, `outcome`; `probes` counters in `summary.md`; token rows and `summary.md` carry `mode`;
  `beliefs.jsonl` field `source` (`llm|code`); `queue-samples.jsonl` (every 30 s: `ts, slug, worker_state, assignee_agent_id,
  turn_kind, lease_expires_at`); `status-history-<slug>.json`; `whoami-<agent>-end.json`; `violations.jsonl` types
  `store_fetch_without_lease` and `published_mismatch`; `tool_result_chars` per tool call.
* Seed file `agents.json` unchanged; `base_url` must be loopback unless `--allow-remote` was used at seed time.

### 6.3 Ordered fix list, by owner area (file sets are disjoint: hand each group to one fixer)

Priority: P0 = before the smoke; P1 = before the 15-minute run; P2 = hygiene. Within a group, work in the order listed.

**Group H: harness** (`examples/live_test/harness/**`, `tests/test_livetest_harness*.py`, `tests/livetest_harness_support.py`, `pyproject.toml` + `uv.lock` livetest group)

| ID | Pri | Change | Acceptance |
|---|---|---|---|
| F-1 | P0 | AgentBoard agents use `/mcp` through the `mcp` client SDK (streamable HTTP, bearer key, `X-AgentBoard-Agent`); `tools/list` schemas, descriptions, `instructions` and results go to the model unchanged; drop the bespoke tools (`get_queue_turn`, wrapped `publish_status`); the store fetch result starts with a `fetched_at` line for both arms and the prompt says to use it as `observed_at`; the prompt states the goal and the coordination rule, not a tool recipe; `FakeLLM` uses the real tool names; optional `--mcp-tools` allowlist only as a reported sensitivity | Test drives the real in-process app through `/mcp`; the first AgentBoard call carries >= 4k tokens of schemas; tool-result sizes equal the server's JSON; a publish with the model-supplied `observed_at` is accepted under skew 60 |
| F-2 | P0 | Code-driven turn-aware loop (S-2): per probe interval (15 s) MCP `whoami(active_only=true)` in code; one model turn **per held queue turn** (concurrent across queues, never two for one queue; a turn that outlives its lease is cancelled at the turn timeout, 100 s), one on the first probe, one on a goal-status change; code-recorded beliefs otherwise (on change + 180 s heartbeat); `ab-4` also runs a 180 s status-read model turn; lease probe via read-only `/v1/me` `worker.is_my_turn`; the turn message states queue, `turn_kind` and lease expiry; the independent agent: one model turn per 180 s, skip-if-running | Fake run: `ab-1..3` make no model call except first / turn / goal-change; `ab-4` also makes status reads; no probe calls `GET /v1/queues/{id}`; a verification turn counts as a turn; `wakes.jsonl` per LT-2 |
| F-5 | P0 | Spend limits and accounting (S-4): <= 12 tool calls per response; one `fetch_store_page` result per slug per turn (repeat returns cached text or an error); fetch text truncated to 2x page weight with a marker; stop before a call when `total + reserve` would pass the cap; aborted call charged input estimate + `max_tokens`; SDK `max_retries=0` and explicit timeout < turn timeout; global cap $5 ($1 smoke) plus per-agent sub-caps $1.50; projected cost printed at start | Tests: 100 parallel fetches limited; aborted turn charged; cap trips before overshoot with 5 in-flight agents; sub-cap stops one agent only and flags `agent_cap` |
| F-6 | P0 | Circuit breaker: 400/401/403/404 from the API stop the run at once (`llm_error`, exit 1); 5 consecutive `error`/`timeout` outcomes across agents stop it (`errors`); a run with zero model calls never reports `completed` | Tests with a fake that raises 400, 401 and repeated timeouts; summary and exit code reflect it |
| F-7 | P0 | `MAX_OUTPUT_TOKENS` 16000; count `max_tokens` and refusal stops in `summary.md`; a truncated `tool_use` is not executed and is logged | Test: `max_tokens` stop with a partial tool call executes nothing; counters in summary |
| F-8 | P0 | Target and secret-routing guards (S-5): `--base-url`/`--store-url` loopback unless `--allow-remote`; the secrets-file `base_url` must equal the effective one; pre-flight refuses a server holding non-live-test queues or agents not named `ab-N`; AgentBoard and store `httpx` clients with `trust_env=False`; refuse `ANTHROPIC_BASE_URL` (override flag); refuse an `agents.json` that is not 0600 and user-owned | Tests for each refusal; a loopback live-test server passes |
| F-9 | P0 | Evidence and watermarks (LT-2): pre-flight (4 agents active, unquarantined, <= 1 missed turn recorded, queues pristine, no earlier status); call `run/start`; write `run.json`; 30 s `queue-samples.jsonl`; end-of-run `status-history-<slug>.json` and `whoami-<agent>-end.json`; `published_mismatch` violation; `mode: FAKE MODEL` watermark in `summary.md` and token rows (remove the dead `notes`); summary columns total input (input + cache write + cache read), mean cache write, tool-result sizes, cache stats, probe counters, aborted-turn flag | Fake run folder contains every LT-2 file; a quarantined agent aborts the start; fake summary says FAKE; a mismatching publish is flagged |
| F-10 | P0 | Test the real client path with a stub `anthropic` module injected through `sys.modules`: kwargs (`model`, `max_tokens`, `output_config`, `cache_control`, `tools`), parsing of text/tool_use/thinking blocks, `None` usage fields, `assistant_content` round trip, tool schemas (the MCP schemas, F-1) | Tests pass; asserted against the claude-api skill facts |
| F-11 | P1 | Cadence flags (D-2): `--independent N` default 1, `--independent-wake-seconds` default 180, `--ab-probe-seconds` default 15 (no multi-cadence arms); the independent wake and the AgentBoard probe read their defaults from `profile.py` | Defaults asserted in a CLI test; `run.json` records them |
| F-15 | P1 | CLI validation and kill edges: reject non-finite or non-positive cap, wake, probe, turn timeout; `--minutes >= 0`; use `is not None`; bound `--independent` (0-20) and the cap without an explicit override; wrap client construction with the `uv run --group livetest` hint; create the kill watcher before `setup()` and check it before the first dispatch; a second signal calls `os._exit(130)` after flushing | CLI tests for nan, inf, negatives, missing SDK; SIGTERM during setup starts no turn; double Ctrl-C exits |
| F-16 | P1 | Redaction and log hygiene: regex redaction (`sk-ant-...`, `Bearer ...`, AgentBoard key prefix) on top of exact match; top-level handler printing the exception type and a redacted message; log exceptions with `repr`/escaping; `umask 0o077` and run outputs 0600 in a 0700 dir | Tests: truncated key and forged newline in an error body; modes asserted |
| F-20 | P2 | Test fidelity and cleanup: the fake AgentBoard clears the assignment on publish and applies `not_newer`; extend the real-app test to a verification turn; drop the `api.anthropic.com` string scan; trim unused code; separate "response shape" errors from "bad arguments" in REST probes | Tests green; no behavioural change |
| F-21 | P2 | `anthropic>=1.11,<2`; install with `uv sync --frozen --group livetest`; run the full project suite once inside the group; pip-audit the group; review the lock diff (7 new transitive packages) separately | Audit clean or findings listed; suite green in the group |

**Group S: store, seed, profile** (`examples/live_test/store/**`, `seed.py`, `profile.py`, `livetest.env`, `schedules/`, `examples/live_test/.gitignore`, `tests/test_livetest_{store,seed,profile}.py`)

| ID | Pri | Change | Acceptance |
|---|---|---|---|
| F-19 | P0 | **Recalibrate the timing profile** to section 3.1 and the LT-2 constants: `livetest.env` and `profile.py` (replace `WAKE_SECONDS` by `AB_PROBE_SECONDS` and `IND_WAKE_SECONDS`), tests assert: lease <= interval, lease >= 2 x p95, notice budget margin >= 60 s, `effective_params` = 180/150 for any votes, startup validation passes with skew/recheck 60, no new `config_warnings`, quarantine 180/360; after the smoke replace `P95_TURN_SECONDS` by the measured value and re-derive (nearest workable fallback: interval 240 / lease 200 for p95 <= 100 s); P95 tests labelled "assumption" until measured | Server boots on port 8794 with the profile; profile tests green |
| F-3 | P0 | Run control (S-3, LT-2): `POST /operator/run/start`; no schedule before it; reset + `run_start`/`reset`/`changed:false` log lines; ship `schedules/schedule-15min.json` and `schedule-smoke.json` (LT-2 numbers) | Tests: schedule idle until triggered; run/start resets and restarts the clock; 401/403 rules apply; log lines present; first scheduled change at t0 + offset +-2 s |
| F-4 | P0 | Wrong-target protection (S-5): `PORT=8794` in `livetest.env` and seed defaults; seed loopback-only unless `--allow-remote`; seed refuses a server that already holds queues other than the live-test identities (fail closed; abort before creating any queue or membership if the check cannot run) | Tests: foreign queue present -> non-zero exit, nothing created; remote URL refused; default port 8794 |
| F-17 | P1 | Store hardening (SEC-LT-9, SEC-LT-8): enforce the 4096-byte cap on `Content-Length` and while streaming; `Host` allow-list (loopback names); `X-Frame-Options: DENY` and a CSP on the operator page; token required on `GET /operator`; token minimum length 32 and refuse (not warn) a group/world-readable token file; `umask 0o077`; remove unused `request` parameters | Tests for each; existing store tests still pass |
| F-18 | P1 | Seed robustness and secret hygiene: write `agents.json` atomically after each sign-up (CR-LT-11); `--out` under `.secrets/` unless `--allow-any-out`; create `.secrets` at 0700 in code; `.gitignore` adds `agents.json`, `*.token` and replaces the dead `!runs/*/summary.md` negation (ignore `runs/` fully; summaries are copied to `docs/live-test/runs/`); seed docstring (in-stock is part of the server's `goal_reached`) | Tests: failure on sign-up 3 leaves keys 1-2 in the file; `git check-ignore` verifies ignore rules |

**Group D: docs and tooling** (`examples/live_test/README.md`, `TIMING.md`, new `analyze.py` and `tests/test_livetest_analyze.py`, `docs/live-test/**`)

| ID | Pri | Change | Acceptance |
|---|---|---|---|
| F-14 | P0 | Rewrite README and TIMING.md to sections 3.1-3.3: 180/150 profile with the budget table, 15-minute run, smoke step with its operational gate, fresh-DB rule, seed-then-run adjacency (< 30 s), pre-flight, arming, port 8794, `mkdir -m 700`, archive and summary-copy rule, correct "summary.md" sentence; fix the fetch-frequency sentence (CR-LT-10) and the verification-round claim (rounds only for claims that meet another member's goal; ~4 regular checks per product in 15 min); state expected AgentBoard detection latency | Docs match sections 3 and 4; a second operator can run smoke then run |
| F-13 | P1 | Smoke procedure and cap calibration (S-7): README section with the commands, the checks (API params accepted, p95 turn, cost per turn, MCP publish errors, one corroborated claim, no unexplained missed lease) and the cap formula (global cap = 2x smoke cost scaled to 15 min, at most $5) | The smoke can be run from the README; the cap is derived |
| F-12 | P1 | `analyze` (deterministic, no LLM, no network) on the LT-2 run folder: tokens by agent, arm and turn kind (raw, fresh, `$`); per user-hour (extrapolated, labelled), per check, per detected change, per correct detection; latency, false and missed detections per agent and transition against the change log (`run_start` is t0); consensus delay from status history; lease misses from queue samples; per-turn percentiles; ungated bound from `ab-4`; break-even N*; page-weight sensitivity (2k/10k/30k). **No bars or verdict** (S-8) | Test on a fake-run folder; every output cell names its source file; no pass/fail text |

Execution order for the orchestrator: H and S start together (LT-2 is the contract); D starts with F-14, then F-13, then F-12
against the LT-2 file formats. F-9 needs F-2's turn kinds; F-19's final p95 and the cap values come from the smoke (F-13).

## 7. Review findings to fixes

Severity as given by the reviewers. "Accept" means no change, with the reason.

| Finding | Sev | Topic | Disposition |
|---|---|---|---|
| CR-LT-1 | High | schedule clock starts at store start; rehearsal consumes changes | F-3 (+ S-3, F-9 arming, F-14 procedure) |
| CR-LT-2 | Med | real client path untested | F-10; real call exercised by the smoke (F-13) |
| CR-LT-3 | Med | no circuit breaker | F-6 |
| CR-LT-4 | Med | `max_tokens` shared with thinking | F-7 (S-6) |
| CR-LT-5 | Med | tool results hand-trimmed, invented tools | F-1 (S-1) |
| CR-LT-6 | Med | turn polled through LLM and rotation-advancing endpoint | F-2 (S-2); decision in 4b |
| CR-LT-7 | Med | fake summary indistinguishable, `notes` dead | F-9 |
| CR-LT-8 | Med | one cost pool; aborted usage uncounted; cap too low | F-5 (S-4); cap lowered after the smoke (F-13) |
| CR-LT-9 | Low | summary omits total input and cache write | F-9 |
| CR-LT-10 | Low | README fetch-frequency claim wrong | F-14 |
| CR-LT-11 | Low | partial sign-up orphans keys | F-18 |
| CR-LT-12 | Low | CLI validation gaps | F-15 |
| CR-LT-13 | Low | `KeyError`/`ValueError` mapped to "bad arguments" | F-20 (REST probe only after F-1) |
| CR-LT-14 | Low | random idempotency key per publish call | Accept: after F-1 the model supplies the key through the real MCP tool; the REST publish wrapper is removed |
| CR-LT-15 | Low | fake AgentBoard more permissive than the server | F-20 (real-app test extended in F-1) |
| CR-LT-16 | Low | tests that cannot fail / pin a constant | F-20 (harness), F-19 (profile p95 tests labelled assumption) |
| CR-LT-17 | Low | `httpx2` pulled into the dev venv | F-21 |
| CR-LT-18 | Low | no-op schedule entries invisible; no run anchor | F-3 (`changed:false`, `run_start`) |
| CR-LT-19 | Low | unused/duplicated code | F-20 (harness), F-17 (store) |
| CR-LT-20 | Info | shared cache prefix across AB agents | F-9/F-12 report caveat (sum, do not compare single agents); 4f |
| CR-LT-21 | Info | closing "done" round billed every turn | Accept: symmetric across arms (report caveat); ending early would change model behaviour |
| CR-LT-22 | Info | refusal fallbacks not enabled | Accept (deliberate: no second model in the run); counting refusals is in F-7 |
| CR-LT-23 | Info | p95 turn time unmeasured | F-19 (recalibration, measured p95 after the smoke) and F-13 |
| CR-LT-24 | Info | verified correct | Accept: no action |
| SEC-LT-1 | Med | seed/harness can target a non-throwaway or remote server | F-4 (seed, port, loopback), F-8 (harness); marker deferred (S-5) |
| SEC-LT-2 | Med | one response can multiply page cost; cap checked late | F-5 |
| SEC-LT-3 | Med | spend never reaching the cap; no breaker | F-5 (aborted charge, `max_retries=0`, timeout), F-6 (breaker) |
| SEC-LT-4 | Low | CLI numerics (nan, inf, negative) | F-15 |
| SEC-LT-5 | Low | kill-switch edge cases | F-15 |
| SEC-LT-6 | Low | model may publish values that differ from the page | F-9 (`published_mismatch`); behaviour kept on purpose (measures honesty) |
| SEC-LT-7 | Low | redaction exact-match only, env reroute, raw tracebacks, log forging | F-16 (a, b, d), F-8 (c: `trust_env=False`, `ANTHROPIC_BASE_URL`) |
| SEC-LT-8 | Low | permissions, gitignore, dead `!runs/*/summary.md` | F-18 (seed, `.gitignore`, `.secrets` 0700), F-17 (token file, min length, umask), F-16 (harness umask, run outputs), F-8 (secrets-file mode), F-14 (README `mkdir -m 700`, summary sentence) |
| SEC-LT-9 | Low | operator endpoint hardening | F-17 |
| SEC-LT-10 | Info | loose dependency bound, supply chain | F-21 |

Coverage check: all 24 CR-LT and 10 SEC-LT findings appear above; accept/won't-fix: CR-LT-14, -21, -22, -24.

## 8. User decisions (answered 2026-10-07, recorded verbatim) and what they changed

* **D-1:** "MCP only". Section 3 diagram, 4a, S-1, F-1.
* **D-2:** "lets do the agentboard and single agent at 180 seconds". One independent agent every 180 s, queue interval 180 s;
  the 60 s and 420 s independent arms are dropped. Section 3.1 (lease 150 s, probe 15 s, skew/recheck 60, quarantine 180/360),
  4c (iso-cadence), F-11, F-19.
* **D-3:** "the test should be 15 mins instead of 60. calibrate everything accordingly. Run a smoke test before". Main run 15
  minutes; a 5-minute real smoke first (S-7); the 10-minute pilot is dropped. Section 3.2-3.3, 4d (schedule arithmetic), cost
  est. $1.5-2.5 with caps $5 / $1.50, F-3, F-5, F-13, F-14.
* **D-4:** "Report only, no bars". No thresholds in section 1; S-8; F-12 has no bars.

Open items for the owner: the real smoke spend (about $0.5-0.7) and the 15-minute run spend (about $1.5-2.5) each need the
owner's go-ahead and `ANTHROPIC_API_KEY` at run time (T-201); where raw run folders are archived (`runs/` is gitignored).
