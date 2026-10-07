# AgentBoard live test: runbook

A **10-minute** run (after a **5-minute smoke test**) that compares **4 AgentBoard agents** with
**1 independent agent**, all on **Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`)**, all watching the same two
products in a test store at the **same 180 s checking cadence**. Question: for the same watch goal,
how many tokens (and dollars) do agents spend when they coordinate through AgentBoard compared with
agents that each check the store themselves, and what does AgentBoard cost in detection delay and
correctness? The test **reports numbers only**: no pass/fail bars (decision D-4). Design, method
and the reasoning for every number: [`docs/live-test/DESIGN.md`](../../docs/live-test/DESIGN.md).

| Piece | Where |
|---|---|
| Test store (2 products, operator control, change log, schedules) | [`store/`](store/), [`schedules/`](schedules/) |
| Timing profile (server env, probe/wake cadence, run length) | [`livetest.env`](livetest.env), [`profile.py`](profile.py), [`TIMING.md`](TIMING.md) |
| Seed (4 accounts, 2 queues, 8 memberships -> `.secrets/agents.json`) | [`seed.py`](seed.py) |
| Agent harness (MCP client, turn-aware loop, recorder) | [`harness/`](harness/) |
| Analysis tool (run folder -> tables) | [`analyze.py`](analyze.py) |
| Smoke procedure and spend-cap calibration | [`docs/live-test/SMOKE.md`](../../docs/live-test/SMOKE.md) |

All commands run from the **repo root**. The live-test AgentBoard uses **port 8794** (not the
dev-server 8000, so a stray dev server is never the default target); the store uses 8100. Everything
a run writes lands under `examples/live_test/runs/` and `examples/live_test/.secrets/` (both
gitignored, see [`.gitignore`](.gitignore)); nothing touches the repo-root `agentboard.db`.

## The one rule: AgentBoard state is never reused

A smoke test, a rehearsal and the real run each need **a fresh database, a fresh seed and a fresh
harness start**, in this order and close together. Why: queues are due at creation and rotation
assigns turns immediately, so agents left idle between `seed` and the harness accrue missed leases
(the lease is 150 s) and can be quarantined before their first turn; and a leftover queue holds
statuses from the earlier run. **Start the harness within about 30 s of `seed`** (run them in one
shell line, below). The pre-flight check refuses a start that finds a quarantined agent, more than
one missed turn per agent, a non-pristine queue or a status already published.

## 0. Prerequisites (once per run)

The test tooling (store, seed, harness, analyze) is its **own uv project**, `examples/live_test/pyproject.toml`
+ `uv.lock`, so the Google SDK never touches the AgentBoard product lock. Run its commands from the
**repository root** as `uv run --project examples/live_test ...`; the AgentBoard server itself keeps
`uv run python -m agentboard.main`.

```bash
uv sync --frozen --project examples/live_test   # the live-test project's own environment (google-genai, mcp, httpx 0.28); the product lock is untouched
mkdir -m 700 -p examples/live_test/.secrets examples/live_test/runs
R=examples/live_test/runs/$(date -u +%Y%m%dT%H%M%SZ)    # one fresh folder per run (smoke, rehearsal, real)
mkdir -m 700 "$R"
```

`mkdir -m 700` matters: the run folder, `.secrets/` (API keys, operator token) must not be readable
by other users. Use a new `$R` for every start below; never reuse one.

## 1. Fresh state, in this order

1. **Stop everything** (a previous harness, store, AgentBoard server).
2. **Delete the throwaway DB and the old key file:**
   `rm -f examples/live_test/runs/livetest.db examples/live_test/runs/livetest.db-wal examples/live_test/runs/livetest.db-shm examples/live_test/.secrets/agents.json`
   (the three DB file names are spelled out on purpose: a `livetest.db*` glob makes zsh abort the whole `rm` when no file matches, and then `agents.json` would survive)
3. **Terminal A, AgentBoard with the live-test profile** (port 8794, DB
   `examples/live_test/runs/livetest.db`):

   ```bash
   set -a; source examples/live_test/livetest.env; set +a
   uv run python -m agentboard.main
   curl -s http://127.0.0.1:8794/healthz
   ```

   Do not start it with plain `uvicorn` (proxy-header trust). Profile values and their reasons:
   [`TIMING.md`](TIMING.md). Interval 180 s and lease 150 s are pinned, so agent votes cannot move
   them.
4. **Terminal B, the store**, with the change log **inside this run folder** and the schedule that
   fits the run (smoke: `schedule-smoke.json`; real run: `schedule-10min.json`):

   ```bash
   uv run --project examples/live_test python -m examples.live_test.store --host 127.0.0.1 --port 8100 \
     --operator-token-file examples/live_test/.secrets/operator.token \
     --change-log "$R/store-changes.jsonl" \
     --schedule examples/live_test/schedules/schedule-10min.json
   curl -s http://127.0.0.1:8100/healthz        # -> ok
   ```

   * The schedule is **idle until `POST /operator/run/start`** (the harness makes that call at its
     t0, step 3). Offsets count from that call, so a rehearsal or a late start cannot consume the
     scripted changes. A second call restarts the clock; do not call it by hand when a harness run
     is coming.
   * The change log is opened in append mode and is the **ground truth** `analyze` scores
     detection against; the line `{"source":"run_start"}` marks t0. A line without a `changed` key
     is a change; `"changed": false` is a scheduled entry that had no effect.
   * The schedule is read at store start, so **restart the store (new `$R`, new change log)
     between the smoke and the real run**.
   * A page is ~40 KiB (~10k tokens): that *is* the cost of one `fetch_store_page`.
     `--page-weight-kb 0` gives a minimal page (cheap dry runs only).
   * Manual changes (not part of a measured run): `GET /operator` serves no form, only a short
     plain-text note (bearer token and a loopback `Host` header required) that points to
     `POST /operator/products/{slug}` and `POST /operator/run/start`. Use curl with the bearer token:

     ```bash
     curl -s -X POST http://127.0.0.1:8100/operator/products/aurora-kettle \
       -H "Authorization: Bearer $(cat examples/live_test/.secrets/operator.token)" \
       -H 'Content-Type: application/json' -d '{"price_minor": 6499}'
     ```

## 2. Seed, then start the harness (one shell line, gap < 30 s)

Free rehearsal with the fake model (no key, no spend, same stack, real store and real AgentBoard;
its `$` and tokens are synthetic and every output says FAKE):

```bash
uv run --project examples/live_test python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json \
&& uv run --project examples/live_test python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json \
  --store-operator-token-file examples/live_test/.secrets/operator.token \
  --out "$R" --fake-model --minutes 3
```

`seed` creates `ab-1` first and then checks that the server holds only live-test data; it refuses a
non-loopback URL (without `--allow-remote`) and a server with foreign queues (at worst one account
is created on a wrong server, nothing else). `agents.json` (mode 0600) holds one API key per AgentBoard agent (4 by default, `seed --agents N` for 1..12):
never commit, paste or log it. **Against an existing `agents.json` seed only verifies** (`GET /v1/me`
per key) and changes nothing; if the database was replaced, the old keys are unknown to the server
and seed stops with an error asking for `--reset`. That is why step 1 deletes `agents.json` together
with the DB: start every run from a fresh file (do not rely on `--reset`, which first tries to make
the old accounts leave their queues). After a rehearsal, **go back to step 1** (new `$R`) before the smoke or
the real run.

## 3. Smoke test first (spends money: needs the owner's go-ahead)

Five minutes of the real stack with all five agents, global cap **$0.50** (per-agent **$0.25**), expected **$0.1-0.2**. It shows
what a one-call test cannot: model parameters accepted, lease hand-off, `observed_at` accepted under
skew 60, MCP publish arguments, one full consensus round, the real p95 turn time and the real cost
per turn. Procedure, checks and how the spend caps are derived from it:
[`docs/live-test/SMOKE.md`](../../docs/live-test/SMOKE.md).

```bash
export GEMINI_API_KEY=...        # environment only; never a flag, never logged
# step 1 with  --schedule .../schedule-smoke.json, then, within 30 s of each other:
uv run --project examples/live_test python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json \
&& uv run --project examples/live_test python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json \
  --store-operator-token-file examples/live_test/.secrets/operator.token \
  --out "$R" --minutes 5 --cost-cap-usd 0.50 --agent-cap-usd 0.25 --confirm-spend
uv run --project examples/live_test python -m examples.live_test.analyze "$R"
```

### 3b. N = 10 AgentBoard agents vs 1 independent (T-224; recommended pending the owner's choice)

`seed --agents 10` makes `ab-1`..`ab-10` (20 memberships); the harness reads N from `agents.json`
(`--agents 10` only checks it) and makes **`ab-10` the LLM-polling control** (`--control-agent
last`, the default; `none` or an explicit `ab-K` also work). With 10 members a claim seats 9
validators and needs **5 agrees**; validators answer one at a time (about 75 s per step), so
corroboration comes about **375 s** after the claim (range 315-440 s): **a 5-minute smoke ends one
vote short, run 8 minutes** (about $0.14 estimated, caps unchanged except the per-agent one). The
harness warns at start when the run is too short for one round (`run.json` `expected_consensus`).
Step 1 as for the smoke (store with `schedule-smoke.json`, fresh DB, delete `agents.json`), then:

```bash
export GEMINI_API_KEY=...
uv run --project examples/live_test python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json --agents 10 --reset \
&& uv run --project examples/live_test python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json --agents 10 --independent 1 \
  --store-operator-token-file examples/live_test/.secrets/operator.token \
  --out "$R" --minutes 8 --cost-cap-usd 0.5 --agent-cap-usd 0.10 --confirm-spend
uv run --project examples/live_test python -m examples.live_test.analyze "$R"
```

The consensus settings (`CONSENSUS_QUORUM_PCT=50`, `CONSENSUS_MAX_VALIDATORS=10`,
`CONSENSUS_MIN_AGREE=2`) are pinned in `livetest.env` at the server defaults. Alternative (a
non-default product setting, hides the extra verification turns): `CONSENSUS_MAX_VALIDATORS=3` gives
3 validators / 2 agrees and a 5-minute smoke is enough. Reasoning: `docs/live-test/DESIGN.md` 11,
`TIMING.md` "N = 10". The 10-minute real-run schedule is fitted to N = 4 and does not fit N = 10.

## 4. The real run (spends money: needs the owner's go-ahead)

After the smoke gate is met (SMOKE.md) and the caps are set from it: **repeat step 1 completely**
(stop, delete DB and `agents.json`, new `$R`, server, store with `schedule-10min.json`), then:

```bash
export GEMINI_API_KEY=...
uv run --project examples/live_test python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json \
&& uv run --project examples/live_test python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json \
  --store-operator-token-file examples/live_test/.secrets/operator.token \
  --out "$R" --minutes 10 --cost-cap-usd 2.00 --agent-cap-usd 0.50 --confirm-spend
```

Harness flags (`--help` has the full text): `--secrets`, `--store-operator-token-file`, `--out`,
`--minutes`, `--agents` (must equal the agents in the secrets file), `--control-agent` (`last` (default) | `none` | `ab-K`), `--cost-cap-usd` (global; at most $10 unless `--allow-high-cap`), `--agent-cap-usd`
(per-agent runaway sub-cap; default min($0.50, global x 0.5), so a $0.50 smoke gets $0.25 per agent;
pass it explicitly anyway), `--confirm-spend`, `--fake-model`, `--independent`,
`--independent-wake-seconds`, `--ab-probe-seconds`, `--turn-timeout-seconds` (working time only: model and tool time, not the pacer wait), `--start-stagger-seconds` (default 30: the first model wakes are spread over this window), `--max-concurrent-llm-calls` (default 4: the starting and maximum limit of the adaptive pacing), `--min-llm-call-spacing-ms` (default 250), `--mcp-tools` (narrows the
declared tools; a reported sensitivity only), `--declare-all-mcp-tools` (declare all 17 server tools, the run-1 surface: a reported sensitivity only), `--schema-fallback` (see SMOKE.md: simplified tool schemas for **all**
agents if the API rejects the verbatim MCP schemas), `--store-url`, `--base-url` (must equal the
value in the secrets file), and the guard overrides `--allow-remote`, `--allow-high-cap`,
`--allow-proxy` and `--allow-mutating-tools` (leave them off).

Pacing (T-212): every model call of both arms goes through one shared pacer, so the five agents no
longer fire together. First model wakes are staggered (5 agents: 0 / 7.5 / 15 / 22.5 / 30 s; the
code probe and a held lease are never delayed by it), at most 4 calls are in flight with at least
250 ms between call starts, and the order is the same for both arms. A **429** honours `retry-after`,
else is retried up to 3 times after 2 / 4 / 8 s plus up to 1 s jitter (inside the working-time
budget), and starts a cool-down for every agent; 503 and connection errors keep one retry. Waiting
at the pacer is not model time (`pacer_wait_ms`; turn percentiles exclude it).

Adaptive pacing and queue guards (T-215): the turn timeout counts working time only (model and tool
time, retry back-offs), never the wait at the pacer. When calls queue, the order is: the AgentBoard
held `turn` and the independent agent's cadence wake share the top priority (FIFO between them),
then `first`, `state_change`, `status_read` (also in `run.json.pacing.priority_order`). A queued
`state_change` is coalesced: at most one is pending per agent, a newer one replaces the older (log
`coalesced`). The concurrency limit is AIMD: it starts at `--max-concurrent-llm-calls`, is halved
on a 429 (never below 1, on top of the cool-down) and raised by 1 after 60 s without a 429, up to
the starting value; every change is a `pacing_adjusted` line in `harness.log`, `rate-limits.jsonl`
and the activity log. Two outcomes are not failures: `lease_expired_waiting` (a held turn that could
no longer be served before its lease expired was abandoned at the pacer) and `skipped_backlog` (any
other wake queued longer than 120 s was dropped). Together with `coalesced` they never count toward
the circuit breaker, which sees only real API failures (fatal, transient after retries, malformed,
empty).

Tool guard (T-217): the model is declared exactly five AgentBoard MCP tools, `whoami`, `get_queue`,
`get_latest_status`, `get_status_history` and `publish_status` (the server's own `tools/list`
entries, verbatim, in the server's order), plus the harness's `fetch_store_page` and
`report_belief`: about 6.4k characters of declarations instead of 20.8k for all 17 (an independent
agent: the two harness tools, 1.1k). The other twelve are not declared and, if a model calls one
anyway, are refused at dispatch and recorded as `blocked_tool_call` (`--allow-mutating-tools` lifts
this and declares them; `--declare-all-mcp-tools` declares them again but still refuses them).
`run.json` `declared_tools` records the names and the size per arm; **runs before T-217 declared
all 17 tools and are not comparable in AgentBoard input tokens.**

One model turn per agent at a time (T-216): every agent of both arms has one turn gate
(`harness/gate.py`). Held turns are admitted first (earliest lease expiry first), then `first`,
`state_change`, `status_read`. A `first` / `state_change` / `status_read` wake that finds, in a
code `whoami` at admission, a lease nobody has started defers behind the held turn (at most twice)
and its message forbids fetching store pages; a held turn re-checks its lease (`superseded`: an
earlier turn used it, no model call); a waiting held turn whose lease has less than 60 s left
cancels a non-held turn that still holds the gate (`preempted`). Neither outcome nor the waits count
toward the circuit breaker; `wakes.jsonl` has `gate_wait_ms` and `admission_deferrals`, `summary.md`
a "turn gate:" line, the activity log `QUEUED` / `DEFERRED` / `SUPERSEDED` / `PREEMPTED`.

Fewer rounds per turn (T-218), identical for both arms: the shared prompt asks the model to put
every tool call it can make into one response and to report each product once; `report_belief` is
accepted only for a product observed in an **earlier round** of the turn (a fetched page, or an
AgentBoard `get_latest_status` / `get_queue` / `get_status_history` read; not `whoami`, not
`publish_status`), once per observation, and not with a null price when the observation had one.
Refusals are returned to the model, recorded as `belief_refused` in `violations.jsonl` (reason
`not_observed`, `duplicate`, `null_price`) and never written to `beliefs.jsonl`. The harness ends a
turn as soon as every product in scope has a belief (and, for a held turn, the publish was
accepted): no closing model call (`wakes.jsonl` `ended_by` = `harness`). Reports of one response are processed after its other calls, so a belief that shares a response with its publish says `published`. `--mcp-tools` may only narrow the five declared tools (a name outside them is refused at start).
Environment guard: the harness reads only `GEMINI_API_KEY` and refuses to start for a real run if
any of `cli.FORBIDDEN_ENV` is set (`GOOGLE_GEMINI_BASE_URL`, `GOOGLE_VERTEX_BASE_URL`,
`GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_CLOUD_PROJECT`,
`GOOGLE_CLOUD_LOCATION`, and the SDK replay modes `GOOGLE_GENAI_CLIENT_MODE`,
`GOOGLE_GENAI_REPLAYS_DIRECTORY`, `GOOGLE_GENAI_REPLAY_ID`, and the other SDK clients' `GOOGLE_GENAI_DEBUG`,
`GOOGLE_GENAI_API_KEY`, `GOOGLE_GENAI_ACCESS_TOKEN`, `GOOGLE_GENAI_DEFAULT_HEADERS`) or a proxy variable (`cli.PROXY_ENV`:
`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and their lower-case forms) unless `--allow-proxy`. Defaults come
from [`profile.py`](profile.py): AgentBoard probe every `AB_PROBE_SECONDS` (15 s),
independent wake every `IND_WAKE_SECONDS` (180 s), turn timeout `TURN_TIMEOUT_SECONDS` (100 s), run
`RUN_MINUTES` (10). Without `--confirm-spend` and a `GEMINI_API_KEY` a non-fake run refuses to
start. The harness: pre-flight (4 agents active and unquarantined, at most one missed turn each,
both queues pristine, no status yet, the server is the live-test one) -> `POST /operator/run/start`
on the store -> the run -> end-of-run evidence files -> `summary.md` with a REAL or FAKE watermark.

Expected spend (list prices in `analyze.py` `PRICES`, source and date there: $0.30 input, $2.50
output including thinking, $0.03 cached input per million tokens): about **$0.2-0.4** for the
10-minute run, about twice the smoke cost (an estimate; the smoke replaces it). Caps: a global cap (**$2.00**, lowered after
the smoke, see SMOKE.md) stops every agent; per-agent runaway sub-caps (**$0.50**) stop one agent
and flag `agent_cap`. The cap is a *running estimate* from the API `usage` fields.

**Kill switch:** Ctrl-C or `kill -TERM <pid>`. In-flight turns are cancelled, files are flushed and
`summary.md` is written (`Stop reason: killed`, exit code 130); a second Ctrl-C exits at once.

## 5. After the run: analyse and archive

```bash
uv run --project examples/live_test python -m examples.live_test.analyze "$R"        # writes $R/analysis.md and $R/analysis.json
```

`analyze` is deterministic and offline (no LLM, no network). It refuses a fake run unless
`--allow-fake` (then the output is named `analysis-FAKE.*` and watermarked). Every table row names
its source file; the report has no thresholds and no verdict (see "Analysis" below).

**`runs/` is ignored by git completely**, so nothing from a run is tracked unless you copy it:

```bash
D=docs/live-test/runs/$(basename "$R"); mkdir -p "$D"
cp "$R"/summary.md "$R"/analysis.md "$R"/analysis.json "$R"/run.json "$D"/
tar -C "$(dirname "$R")" -czf ~/livetest-$(basename "$R").tgz "$(basename "$R")"   # raw folder: keep outside the repo
```

Then write `docs/live-test/token-report.md` (T-202) from `analysis.md`. Stop the store and the
server, and delete `.secrets/agents.json` if you will not seed again.

## What the harness does

* **AgentBoard agents (`ab-1`..`ab-N`, N = 4 by default) use the real MCP server** (`/mcp`, bearer key,
  `X-AgentBoard-Agent`) through the `mcp` client SDK: the model sees the server's own tool list,
  descriptions, `instructions` and tool results unchanged. REST (`/v1/**`) is used only by non-LLM
  probes (queue samples, end snapshots), which cost no tokens.
* **Turn-aware loop in code (S-2).** Each AgentBoard agent polls `whoami(active_only=true)` over MCP
  every 15 s (0 tokens) and starts a model turn (i) on the first probe, (ii) **per queue** when it
  holds a turn (regular or verification), (iii) when its goal status for a queue changes. Otherwise
  code records the belief from `get_latest_status` (`beliefs.jsonl` `source: code`). It fetches the
  store **only while it holds the lease**; a fetch without one is recorded as
  `store_fetch_without_lease` in `violations.jsonl`.
* **The last AgentBoard agent (`ab-N`, `--control-agent`) is the LLM-polling control:** besides the same turns it runs a model turn every 180 s that
  reads `get_latest_status` for both queues (the always-LLM policy at the independent agent's
  cadence; its first status read is at t = 180 s, so three in 10 minutes). It bounds the cost of an un-gated AgentBoard agent and is reported on its own line.
* **The independent agent (`ind-1`)** has exactly two tools, `fetch_store_page` and `report_belief`,
  a prompt that never mentions AgentBoard, and runs one model turn every 180 s (skipped if the
  previous one is still running). `--independent N` adds more (default 1); they do not interact.
* **Same for every agent:** model, base prompt (the goal and the coordination rule, not a tool
  recipe), `thinking_level` `low`, `max_output_tokens` 16000, a fresh conversation per turn. The fetch tool result
  starts with a `fetched_at: <UTC ISO>` line and the prompt tells the model to use it as
  `observed_at`.
* **Beliefs.** Each turn ends with the agent's belief per product (price, in stock, `goal_met`); the
  goal is *price <= target AND in stock*.
  Both arms' base prompt states this rule in the same words (T-223, DESIGN.md 10.4); the harness
  never computes `goal_met` for the model.

## Output files (the run folder `$R`)

| File | Content |
|---|---|
| `run.json` | `run_id, mode (real/fake), t0, cadences, arms (keys `agentboard`, `independent`, `llm_polling_control`), caps (global and per-agent), `pricing` (rates, source, date), `schema_fallback`, `declared_tools` (per arm: `mcp` / `local` tool names, `chars` of the declaration, `server_tool_count`), `declare_all_mcp_tools`, `pacing` (stagger window and per-agent offsets, caps, priority order, 429 policy, `turns_per_agent`, `held_preempt_lease_seconds`), projected cost, queues, git commit, profile values` |
| `preflight.json` | the pre-flight report (agents active and unquarantined, missed turns, queues pristine, live-test server) |
| `tokens-<agent>.jsonl` | one line per model call: `ts, agent, kind (arm: ab/independent), wake_kind, queue (slug), mode, provider, model, wake, round, attempt, finish_reason, prompt_tokens_total, input_tokens (uncached), cache_read_input_tokens (cached), cache_creation_input_tokens (always 0), output_tokens, thinking_tokens, tool_use_prompt_tokens, total_tokens, usage_mismatch`, `provider, thinking_level, tool_schema_chars`, plus timing fields (the SDK's `GenerateContentResponseUsageMetadata` mapped as in DESIGN.md 9.4: `prompt_token_count` minus `cached_content_token_count` -> `input_tokens`, `candidates_token_count` -> `output_tokens`, `thoughts_token_count` -> `thinking_tokens`; thinking is billed at the output rate) |
| `wakes.jsonl` | one line **per model turn** (`wake` is an integer unique per agent: the join key across wakes, tokens, beliefs, tool calls and violations): `kind` (`first`, `turn`, `state_change`, `status_read`, `independent`), `queue` (for `turn`), `llm_calls`, `wall_ms`, `outcome` (ok/timeout/error/killed/stopped/skipped, plus `superseded`, `preempted`, `coalesced`, `skipped_backlog`, `lease_expired_waiting`), `gate_wait_ms` (wait for the agent's previous turn; `wall_ms` starts at admission), `admission_deferrals`, `ended_by` (`harness`, `model`, `round_limit`, else the outcome), `beliefs_refused`, fetched/published |
| `beliefs.jsonl` | `ts, agent, kind, wake, slug, price_minor, in_stock, goal_met, fetched_store, published, source (llm/code)` |
| `tool-calls.jsonl` | one line per tool call: `ts, agent, wake, wake_kind, queue, tool, is_error, args_chars, tool_result_chars` (page weight per fetch) |
| `violations.jsonl` | **present only when there is at least one violation** (absent in a clean run): `store_fetch_without_lease`, `published_mismatch`, `blocked_tool_call`, `flag_status_call`, `published_free_text`, `arm_damaged`, `belief_refused` (`reason`, `slug`), `belief_mismatch` (an accepted report whose price, stock or goal contradicts what the model observed: `fields`, `reported`, `observed`; counted in analyze's harness events, never in detection scoring; for an AgentBoard status read `observed_goal_met` is `goal_status == "met"`, so an `unverified` or priceless status counts as not met) |
| `rate-limits.jsonl` | one row per 429 response: `ts, agent, wake, wake_kind, attempt, retry_after, cooldown_seconds` (present only if a 429 occurred) |
| `queue-samples.jsonl` | every 10 s per queue: `ts, slug, worker_state, assignee_agent_id, turn_kind, lease_expires_at` (server-side lease evidence) |
| `status-history-<slug>.json` | end-of-run status history of each queue (claims, consensus state and times) |
| `whoami-<agent>-end.json` | end-of-run `/v1/me` per agent (misses, quarantine, publish count) |
| `store-changes.jsonl` | the store change log (ground truth); you pass its path to the store (step 1) |
| `agents/<agent>.log` | **live activity log**, one per agent (`ab-1`..`ab-N`, `ind-1`): per line UTC time, `t+` seconds from run start, agent, tag and text: `WAKE` (why a model turn started), `MODEL` (round, the model's text, thought summary if the API returns one, tokens, pacer wait), `TOOL->` / `TOOL<-` (tool, arguments, result summary, `BLOCKED` when refused), `ACTION` (store fetch, publish and the server's verdict, belief), `CODE` (token-free probe beliefs), `RETRY` / `RATE_LIMIT` / `COOL-DOWN`, `QUEUED` / `DEFERRED` / `SUPERSEDED` / `PREEMPTED` (the turn gate), `OUTCOME`. Redacted, flushed per line (`tail -f` it during a run) |
| `timeline.log` | the same lines of all agents merged in time order |
| `harness.log` | every tool call (name + args), skips, timeouts, errors; secrets are redacted |
| `summary.md` | per-agent totals, `$` estimate, a `Pacing:` line (calls delayed, total wait, max in flight, 429 count, cool-downs), probe counters, stop reason (`completed` / `cost_cap` / `killed` / ...), prices with source and date; carries the **REAL or FAKE MODEL watermark** |
| `analysis.md`, `analysis.json` | written by `analyze` |

## Analysis (`analyze`)

`uv run --project examples/live_test python -m examples.live_test.analyze <run folder>`: tokens by agent, arm and turn kind (raw,
fresh, `$`), per user-hour (extrapolated from the run length and labelled so), per product check,
per detected change and per correct detection; detection latency, false and missed detections per
agent and store change (t0 = the change log `run_start`), with model (`llm`) and code-read beliefs in separate latency columns and compared like with like per arm; the change -> claim -> corroboration chain
from the status history; queue-sample and `/v1/me` evidence of lease misses; per-turn percentiles (turn time excludes the pacer wait, which has its own rows), a pacing and rate-limits table (calls delayed, total and max wait, 429s, cool-downs);
harness events (transient vs fatal errors, blocked tool calls, free-text publishes, truncations, ARM DAMAGED markers); the un-gated bound from the control agent; consensus-scaled break-even (`T` split into regular / verification turns); break-even group size N*; page-weight sensitivity (2k/10k/30k
tokens per page). Prices: `gemini-3.5-flash-lite` list prices with source and date in `analyze.py`; tokens are reported as raw (prompt total + output + thinking), fresh (uncached input + output + thinking) and cached input, with thinking tokens in their own column and a per-agent `usage_mismatch` count. Options:
`--out-dir`, `--allow-fake`, `--change-log`, `--target SLUG=MINOR`, `--duration-seconds`.

## Tests

```bash
uv run --project examples/live_test pytest -q examples/live_test/tests   # store, harness, analyze (own project)
uv run pytest -q tests/test_livetest_*.py                                # seed, profile, real-app harness test (product project)
```

Fake model only, virtual clock, fake AgentBoard/store plus in-process runs against the real app.
