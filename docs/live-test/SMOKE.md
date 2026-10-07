# Live test: smoke procedure and spend-cap calibration

Status: F-13 (T-207), written against `DESIGN.md` section 3.3 step 4, S-4, S-7 and the LT-2 file
formats. The smoke is the first real-model run of the whole stack. It is an **operational gate**
(is the rig working, what do its numbers look like?), not a result: no pass/fail bar applies to
tokens, dollars or detection (D-4). It needs the owner's go-ahead for the spend and
`ANTHROPIC_API_KEY` in the environment.

## Why a smoke, and why it is the whole stack

A one-call API check cannot show the things that go wrong in practice: lease hand-off between the
agents, `observed_at` acceptance with clock skew 60, MCP publish arguments, a full consensus round,
the real p95 turn time. So the smoke is the real thing, shortened: **5 minutes**, all five agents
(`ab-1`..`ab-4`, `ind-1`), the real AgentBoard (port 8794) and the real store, on
`examples/live_test/schedules/schedule-smoke.json` (kettle price 6499 at t=0: the first claim meets
the goal, so one full verification round fits in the five minutes). Cap **$1.00**; expected cost
**$0.5-0.7** (estimate, to be replaced by the measured value).

## Procedure

Follow [`examples/live_test/README.md`](../../examples/live_test/README.md) sections 0-3: fresh DB
and `agents.json`, AgentBoard server with `livetest.env`, store with `--schedule
.../schedule-smoke.json` and its change log inside `$R`, then `seed` and the harness in one shell
line (gap < 30 s):

```bash
export ANTHROPIC_API_KEY=...
uv run python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json \
&& uv run --group livetest python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json \
  --store-operator-token-file examples/live_test/.secrets/operator.token \
  --out "$R" --minutes 5 --cost-cap-usd 1.00 --agent-cap-usd 1.00 --confirm-spend
uv run python -m examples.live_test.analyze "$R"
```

(A free fake-model rehearsal at the same timings, `--fake-model --minutes 3`, may precede it; it is
followed by the same reset. Its output is watermarked FAKE and `analyze` refuses it without
`--allow-fake`.) Read `$R/analysis.md`, `$R/summary.md` and `$R/harness.log`.

## What to check, and where to find it

These are readings, not bars. Record each one in the smoke notes (copy `summary.md` and
`analysis.md` to `docs/live-test/runs/<ts>-smoke/`).

| # | Check | Where | A reading that stops the 15-minute run until resolved |
|---|---|---|---|
| 1 | The API accepted every request parameter (`model`, `max_tokens`, `output_config`, `cache_control`, tools) | `summary.md` stop reason; `harness.log`; every `tokens-<agent>.jsonl` has rows | stop reason `llm_error` (HTTP 400/401/403/404 stops the run at once), an agent with zero model calls, a refusal or `max_tokens` stop counted in `summary.md` |
| 2 | **p95 queue-turn time** | `analysis.md` "Per-turn percentiles", arm `ab`, kind `turn`, `wall s` (n is small: read the max); `wakes.jsonl` `wall_ms` | measured p95 above 75 s: re-derive the profile (TIMING.md "Re-check"); above 90 s the interval must rise |
| 3 | **Cost per turn** by kind (`first`, `turn`, `state_change`, `status_read`, `independent`) | `analysis.md` "Tokens by arm and turn kind", `$ per turn`; `summary.md` total | feeds the caps below |
| 4 | MCP publish accepted (no `not_newer`, `before_turn`, `not_your_turn`, `lease_expired`, argument-validation errors) | `harness.log` tool errors; `status-history-<slug>.json` has the claims; `violations.jsonl` `published_mismatch` | repeated `not_newer` / `before_turn`: fall back to `CLOCK_SKEW_SECONDS` / `VERIFICATION_RECHECK_SECONDS` = 120 / 120 (TIMING.md), re-seed and repeat the smoke |
| 4b | **No API throttling or overload**: counts of 429, 529 and 5xx responses (transient, retried) versus fatal 400/401/403/404 | `analysis.md` "Harness events" (transient errors, fatal API errors, timeouts); `harness.log`; `summary.md` | any fatal error; transient errors in more than a few turns (the real run would be slowed or its cost mis-stated) |
| 4c | **MCP tool schemas accepted by the API on the first wake** (every `inputSchema` of the server's 17 tools passes request validation; the first AgentBoard call carries >= 4k tokens of schemas) | the first row of each `tokens-ab-*.jsonl` (`input_tokens` + cache fields) and no 400 in `harness.log` | a 400 on the first AgentBoard call, or a first call far below ~4k input tokens (tools not sent) |
| 5 | **At least one corroborated claim** | `analysis.md` "Status claims in the store history", consensus state `corroborated`; "Change to first matching claim to corroboration" for the kettle onset | none: the consensus path did not run; find out why before spending $2 on the real run |
| 6 | No unexplained missed lease | `analysis.md` "Queue samples" (candidate misses), "/v1/me at the end" (consecutive misses, quarantine); `violations.jsonl`; `outcomes_and_violations` (timeouts) | a missed lease or quarantine with no cause in `harness.log` |
| 7 | Fetch discipline and harness guards: blocked tool calls, free-text publishes, truncated MCP results, any `ARM DAMAGED` marker (all in "Harness events" and the warnings) | `analysis.md` "Turn outcomes, skipped wakes and violations": AgentBoard agents fetch only on `turn` kind turns; `store_fetch_without_lease` count | fetches outside lease-holding turns, or any `ARM DAMAGED` marker |
| 8 | Caching actually engaged | `analysis.md` "Tokens by arm": cache write and cache read non-zero; the independent agent's prefix (~1.4k tokens) may be below the minimum cacheable size, which shows as `cache write` 0 for its first call | informational (affects dollars, not tokens) |
| 9 | Page weight | `analysis.md` "Page-weight sensitivity" note: measured tokens per page | far from ~10k: note it, the sensitivity table covers 2k/10k/30k |
| 10 | Redaction | `grep -r "sk-ant" "$R"` and a grep for the AgentBoard key prefix print nothing | any hit: stop, rotate the key |

## Cap calibration (S-4)

Inputs: **S** = the smoke's total cost (`summary.md`, also the `$` total in `analysis.md`), **s_max**
= the dearest agent's smoke cost (`analysis.md` "Tokens by agent").

* **Global cap** for the 15-minute run = **min($5.00, 2 x S x 15 / 5) = min($5.00, 6 x S)**. The
  factor 15/5 scales the smoke to the run length; the factor 2 is headroom for variance. Examples:
  S = $0.50 -> $3.00; S = $0.60 -> $3.60; S = $0.70 -> $4.20; S >= $0.84 -> $5.00 (the ceiling stays;
  also read the next point).
* **Cross-check against the design estimate** ($1.5-2.5 for the 15-minute run): if 3 x S is above
  $2.5, the real run costs more than designed; tell the owner the new estimate (3 x S) before asking
  for the go-ahead.
* **Per-agent runaway sub-cap** (`agent_cap`, default **$1.50**, about 3x the design estimate of the
  dearest agent): keep it at $1.50 while 3 x s_max x 3 <= $1.50 (i.e. s_max <= $0.17). If the
  scaled dearest agent is dearer, set the sub-cap to about 3 x (3 x s_max) and never above the global
  cap. The independent agent is usually the dearest (two pages every wake).
* The smoke over-weights consensus work (a goal onset at t=0), so the scaling is crude on purpose:
  the caps are runaway protection, the estimate is not a forecast. A cap trip is a stop, not a
  result; `summary.md` says so (`cost_cap`, `agent_cap`).

Worked example (illustrative numbers, not measured): S = $0.62, s_max = $0.20 (`ind-1`). Global cap
= min($5.00, 6 x 0.62) = **$3.72**. Scaled estimate 3 x S = $1.86 (inside $1.5-2.5, no re-approval
needed). Dearest agent scaled: 3 x 0.20 = $0.60, 3x that = $1.80 > $1.50, so the sub-cap becomes
**$1.80** (below the global cap).

## Decisions the smoke feeds

1. **`P95_TURN_SECONDS`** in `profile.py` -> the measured value; re-derive lease, turn timeout and
   interval by the table in TIMING.md "Re-check" (nearest workable fallback: interval 240 / lease 200
   for p95 <= 100 s; that changes both arms' cadence and the schedule arithmetic, so re-read
   DESIGN.md 4d first). The profile test's p95 inequalities stay labelled "assumption" until then.
2. **Skew / recheck**: 60 / 60 stays unless check 4 shows timestamp errors (then 120 / 120).
3. **Caps** by the formula above; pass both explicitly, `--cost-cap-usd` and `--agent-cap-usd` (defaults $5.00 and min($1.50, global / agents x 1.5)). Leave `--allow-mutating-tools` off: the smoke checks the guarded configuration. The smoke command above sets the sub-cap to the $1.00 smoke cap so it can never exceed the global cap, whatever the harness derives by default.
4. **Go / no-go for the real run** is the owner's call, with the smoke numbers and the new cost
   estimate in front of them. After any profile or schedule change: new fresh state (README step 1),
   and repeat the smoke if the profile changed.

## After the smoke

Never reuse the smoke's AgentBoard state for the real run: stop the server and store, delete the
DB and `agents.json`, make a new `$R`, restart the store with `schedule-15min.json` (README step 1).
The smoke run folder stays as evidence (raw folder archived outside the repo; `summary.md` and
`analysis.md` copied to `docs/live-test/runs/<ts>-smoke/`); its numbers are **not** merged into the
real run's report.
