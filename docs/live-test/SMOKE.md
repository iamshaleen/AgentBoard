# Live test: smoke procedure and spend-cap calibration

Status: F-13 (T-207), written against `DESIGN.md` section 3.3 step 4, S-4, S-7 and the LT-2 file
formats. The smoke is the first real-model run of the whole stack. It is an **operational gate**
(is the rig working, what do its numbers look like?), not a result: no pass/fail bar applies to
tokens, dollars or detection (D-4). It needs the owner's go-ahead for the spend and
`GEMINI_API_KEY` in the environment (a key of a billing-enabled project; the harness reads only that variable and refuses `GOOGLE_API_KEY`, Vertex, base-URL and proxy variables).

## Why a smoke, and why it is the whole stack

A one-call API check cannot show the things that go wrong in practice: lease hand-off between the
agents, `observed_at` acceptance with clock skew 60, MCP publish arguments, a full consensus round,
the real p95 turn time. So the smoke is the real thing, shortened: **5 minutes**, all five agents
(`ab-1`..`ab-4`, `ind-1`; `ab-1`..`ab-N` with `seed --agents N`), the real AgentBoard (port 8794) and the real store, on
`examples/live_test/schedules/schedule-smoke.json` (kettle price 6499 at t=0: the first claim meets
the goal, so one full verification round fits in the five minutes). Global cap **$0.50**, per-agent cap **$0.25**; expected cost
**$0.1-0.2** (estimate, to be replaced by the measured value).

## Procedure

Follow [`examples/live_test/README.md`](../../examples/live_test/README.md) sections 0-3: fresh DB
and `agents.json`, AgentBoard server with `livetest.env`, store with `--schedule
.../schedule-smoke.json` and its change log inside `$R`, then `seed` and the harness in one shell
line (gap < 30 s):

```bash
export GEMINI_API_KEY=...
uv run --project examples/live_test python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json \
&& uv run --project examples/live_test python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json \
  --store-operator-token-file examples/live_test/.secrets/operator.token \
  --out "$R" --minutes 5 --cost-cap-usd 0.50 --agent-cap-usd 0.25 --confirm-spend
uv run --project examples/live_test python -m examples.live_test.analyze "$R"
```

**N = 10 variant (T-224, recommended pending the owner's choice; DESIGN 11.2):** `seed --agents 10 --reset`,
harness `--agents 10 --independent 1 --minutes 8 --cost-cap-usd 0.5 --agent-cap-usd 0.10
--confirm-spend` (same store schedule). A claim then seats 9 validators and needs 5 agrees, about
375 s after the claim, so a 5-minute run would end one vote short; the control agent is `ab-10`.
Extra readings: the claims table (`validators`, `required`, vote times), `rotation.verification_skipped
reason=stale` in the server log (freshness slack ~135 s), `database is locked`, pacer waits above 10 s.

(A free fake-model rehearsal at the same timings, `--fake-model --minutes 3`, may precede it; it is
followed by the same reset. Its output is watermarked FAKE and `analyze` refuses it without
`--allow-fake`.) Read `$R/analysis.md`, `$R/summary.md` and `$R/harness.log`.

## What to check, and where to find it

These are readings, not bars. Record each one in the smoke notes (copy `summary.md` and
`analysis.md` to `docs/live-test/runs/<ts>-smoke/`).

| # | Check | Where | A reading that stops the 10-minute run until resolved |
|---|---|---|---|
| 1 | The API accepted every request parameter (`model`, `max_output_tokens`, `thinking_config` level `low`, tools, system instruction) | `summary.md` stop reason; `harness.log`; every `tokens-<agent>.jsonl` has rows; `run.json` records provider, model and thinking level | stop reason `llm_error` (HTTP 400/401/403/404 stops the run at once), an agent with zero model calls, a safety, blocked or malformed-function-call finish reason (see "Harness events") |
| 2 | **p95 queue-turn time** | `analysis.md` "Per-turn percentiles", arm `ab`, kind `turn`, `turn s (excl. pacer wait)` (n is small: read the max; time waiting at the shared pacer is not model time and has its own rows); `wakes.jsonl` `wall_ms` and `pacer_wait_ms` | measured p95 above 75 s: re-derive the profile (TIMING.md "Re-check"); above 90 s the interval must rise |
| 3 | **Cost per turn** by kind (`first`, `turn`, `state_change`, `status_read`, `independent`) | `analysis.md` "Tokens by arm and turn kind", `$ per turn`; `summary.md` total | feeds the caps below |
| 4 | MCP publish accepted (no `not_newer`, `before_turn`, `not_your_turn`, `lease_expired`, argument-validation errors) | `harness.log` tool errors; `status-history-<slug>.json` has the claims; `violations.jsonl` `published_mismatch` | repeated `not_newer` / `before_turn`: fall back to `CLOCK_SKEW_SECONDS` / `VERIFICATION_RECHECK_SECONDS` = 120 / 120 (TIMING.md), re-seed and repeat the smoke |
| 4b | **No throttling or overload**: counts of 429 and 503 (retried once by the harness), 500/504 (the turn fails) versus fatal 400/401/403/404; and the **rate limits**: read the per-model RPM/TPM/RPD for `gemini-3.5-flash-lite` in the Google AI Studio rate-limit dashboard **before** the smoke (the public page does not list them) and check that the project is billing-enabled (the free tier may be too low: about 7 calls/min, bursts of 5, bursts of ~100k tokens/min) | `analysis.md` "Pacing and rate limits" (429 responses, cool-downs, calls delayed by the shared pacer) and "Harness events" (transient errors, API attempts beyond the first, fatal API errors, timeouts); `rate-limits.jsonl`; `harness.log`; the dashboard. With the staggered start (first wakes 0 / 7.5 / 15 / 22.5 / 30 s) and the pacer the first seconds should show no 429 burst | any fatal error; any 429; transient errors in more than a few turns (the real run would be slowed or its cost mis-stated) |
| 4c | **MCP tool schemas accepted verbatim on the first wake**: the 17 tools' `inputSchema` (incl. `anyOf` with null and `$defs`/`$ref`) pass the API's validation as `parameters_json_schema`; the first AgentBoard call carries >= 4k tokens of declarations (record the count: Gemini's tokenizer differs); `anyOf`/null arguments (`observed_at`, decimal price string, `platform`) come out right (no argument-validation errors in `harness.log`); **parallel function calls** in one response are all answered in one turn | the first row of each `tokens-ab-*.jsonl` (`prompt_tokens_total`) and no 400 in `harness.log`; MCP tool errors in `harness.log`; `analysis.md` "Tool-call errors" in "Harness events" | a 400 on the first AgentBoard call: **fallback step** - restart from fresh state (README step 1) with `--schema-fallback`, which sends simplified tool schemas (`$defs` inlined, `title`/`default` dropped, `anyOf` kept) to **all** agents identically, and repeat the smoke; `run.json` records `schema_fallback: true` and `tool_schema_chars` in the token rows gives the size actually sent, a first call far below ~4k prompt tokens (tools not sent), repeated argument errors |
| 5 | **At least one corroborated claim** | `analysis.md` "Status claims in the store history", consensus state `corroborated`; "Change to first matching claim to corroboration" for the kettle onset | none: the consensus path did not run; find out why before spending $2 on the real run |
| 6 | No unexplained missed lease | `analysis.md` "Queue samples" (candidate misses), "/v1/me at the end" (consecutive misses, quarantine); `violations.jsonl`; `outcomes_and_violations` (timeouts) | a missed lease or quarantine with no cause in `harness.log` |
| 7 | Fetch discipline and harness guards: blocked tool calls, free-text publishes, truncated MCP results, any `ARM DAMAGED` marker (all in "Harness events" and the warnings) | `analysis.md` "Turn outcomes, skipped wakes and violations": AgentBoard agents fetch only on `turn` kind turns; `store_fetch_without_lease` count | fetches outside lease-holding turns, or any `ARM DAMAGED` marker |
| 8 | **Usage accounting and caching**: `usage mismatches` is 0 for every agent (total = prompt + output + thinking + tool-use prompt, prompt = uncached + cached); the **cached share** of the prompt per arm and the **thinking tokens** per arm are reported (implicit caching is not controlled: the independent agent's ~1.4k-token prefix is below the documented 4,096-token minimum, so its cached share may be 0 while the AgentBoard agents hit) | `analysis.md` "Tokens by agent" and "Tokens by arm": `usage mismatches`, `cached share of prompt`, `thinking` | any mismatch (the usage mapping or the SDK field names are wrong: stop, fix the harness, repeat); otherwise informational (it affects dollars, not tokens) |
| 9 | Page weight | `analysis.md` "Page-weight sensitivity" note: measured tokens per page | far from ~10k: note it, the sensitivity table covers 2k/10k/30k |
| 10 | Redaction | `grep -rE "AIza[0-9A-Za-z_-]{20,}" "$R"` and a grep for the AgentBoard key prefix print nothing | any hit: stop, rotate the key |
| 11 | **Smoke cost matches usage**: the harness's cost estimate (`summary.md`) is within 20% of the cost recomputed from the token rows (`analysis.md` "Tokens by arm" `$`) and, if you have it, of the project's billing/usage page | `summary.md` vs `analysis.md` | a larger gap (unbilled retries, a wrong price): stop and find out before the real run |

## Cap calibration (S-4)

Inputs: **S** = the smoke's total cost (`summary.md`, also the `$` total in `analysis.md`), **s_max**
= the dearest agent's smoke cost (`analysis.md` "Tokens by agent").

* **Global cap** for the 10-minute run = **min($2.00, 2 x S x 10 / 5) = min($2.00, 4 x S)**. The
  factor 10/5 scales the smoke to the run length; the factor 2 is headroom for variance. Examples:
  S = $0.10 -> $0.40; S = $0.15 -> $0.60; S = $0.25 -> $1.00; S >= $0.50 -> $2.00 (the ceiling
  stays; also read the next point).
* **Cross-check against the design estimate** (about $0.2-0.4 for the 10-minute run, about 2 x S):
  if 2 x S is above $0.4, the real run costs more than designed; tell the owner the new estimate
  (2 x S) before asking for the go-ahead.
* **Per-agent runaway sub-cap** (`agent_cap`, default for the run **$0.50**, about 3x the design
  estimate of the dearest agent): keep it at $0.50 while 3 x (2 x s_max) <= $0.50 (i.e. s_max <=
  $0.083). If the scaled dearest agent is dearer, set the sub-cap to about 3 x (2 x s_max) and never
  above the global cap. The independent agent is usually the dearest (two pages every wake).
* The smoke over-weights consensus work (a goal onset at t=0), so the scaling is crude on purpose:
  the caps are runaway protection, the estimate is not a forecast. A cap trip is a stop, not a
  result; `summary.md` says so (`cost_cap`, `agent_cap`).

Worked example (illustrative numbers, not measured): S = $0.14, s_max = $0.04 (`ind-1`). Global cap
= min($2.00, 4 x 0.14) = **$0.56**. Scaled estimate 2 x S = $0.28 (inside $0.2-0.4, no re-approval
needed). Dearest agent scaled: 2 x 0.04 = $0.08, 3x that = $0.24 <= $0.50, so the sub-cap stays
**$0.50**.

## Decisions the smoke feeds

1. **`P95_TURN_SECONDS`** in `profile.py` -> the measured value; re-derive lease, turn timeout and
   interval by the table in TIMING.md "Re-check" (nearest workable fallback: interval 240 / lease 200
   for p95 <= 100 s; that changes both arms' cadence and the schedule arithmetic, so re-read
   DESIGN.md 4d first). The profile test's p95 inequalities stay labelled "assumption" until then.
2. **Skew / recheck**: 60 / 60 stays unless check 4 shows timestamp errors (then 120 / 120).
3. **Caps** by the formula above; pass both explicitly, `--cost-cap-usd` and `--agent-cap-usd` (the harness defaults: global $5.00, at most $10 without `--allow-high-cap`; sub-cap min($0.50, global x 0.5)). Leave `--allow-mutating-tools` off: the smoke checks the guarded configuration. The smoke command above sets $0.50 / $0.25 explicitly, whatever the harness derives by default.
4. **Go / no-go for the real run** is the owner's call, with the smoke numbers and the new cost
   estimate in front of them. After any profile or schedule change: new fresh state (README step 1),
   and repeat the smoke if the profile changed.

## After the smoke

Never reuse the smoke's AgentBoard state for the real run: stop the server and store, delete the
DB and `agents.json`, make a new `$R`, restart the store with `schedule-10min.json` (README step 1).
The smoke run folder stays as evidence (raw folder archived outside the repo; `summary.md` and
`analysis.md` copied to `docs/live-test/runs/<ts>-smoke/`); its numbers are **not** merged into the
real run's report.
