# AgentBoard live test: runbook

A ~60-minute run that compares **4 AgentBoard agents** with **N independent agents** (default 1),
all on **Sonnet 5.5 (`claude-sonnet-5-5`)**, all watching the same two products in a test store.
Question: what does coordination through AgentBoard save in tokens, and what does it cost in
detection delay?

| Piece | Where | Task |
|---|---|---|
| Test store (2 products, operator control, change log) | [`store/`](store/) | T-196 |
| Timing profile (server env, wake cadence, run length) | [`livetest.env`](livetest.env), [`profile.py`](profile.py), [`TIMING.md`](TIMING.md) | T-197 |
| Seed (4 accounts, 2 queues, 8 memberships -> `.secrets/agents.json`) | [`seed.py`](seed.py) | T-198 |
| Agent harness (this runbook's subject) | [`harness/`](harness/) | T-199 |

All commands run from the **repo root**. Use ports 8000 (AgentBoard) and 8100 (store); change them
in `livetest.env` / the flags if they are taken. Everything the run writes lands under
`examples/live_test/runs/` and `.secrets/` (both gitignored, see [`.gitignore`](.gitignore)); nothing
touches the repo-root `agentboard.db`.

## 0. Prerequisites

```bash
uv sync --group livetest          # adds the Anthropic SDK (only a REAL run needs it)
R=examples/live_test/runs/$(date -u +%Y%m%dT%H%M%SZ)   # one fresh folder per run
mkdir -p "$R" examples/live_test/.secrets
```

## 1. Start the store (terminal 1)

```bash
uv run python -m examples.live_test.store --host 127.0.0.1 --port 8100 \
  --operator-token-file examples/live_test/.secrets/operator.token \
  --change-log "$R/store-changes.jsonl" \
  [--schedule examples/live_test/my-schedule.json] [--page-weight-kb 40]
curl -s http://127.0.0.1:8100/healthz        # -> ok
```

* The change log is opened in **append** mode: use a fresh path inside each run folder.
* `--schedule` is a JSON list `[{"at_seconds": 600, "slug": "aurora-kettle", "price_minor": 6500}]`
  (offsets from store start) for scripted price/stock changes; otherwise change things by hand
  with the operator form at `http://127.0.0.1:8100/operator` (loopback only).
* A page is ~40 KiB (~10k tokens) by default: that *is* the cost of one `fetch_store_page`.
  `--page-weight-kb 0` gives a minimal page (cheap dry runs).

## 2. Start AgentBoard with the live-test profile (terminal 2)

```bash
mkdir -p examples/live_test/runs
set -a; source examples/live_test/livetest.env; set +a
uv run python -m agentboard.main
curl -s http://127.0.0.1:8000/healthz
```

The DB is `examples/live_test/runs/livetest.db` (throwaway). Lease 360 s, check interval 420 s,
rotation tick 3 s, 100 sign-ups/hour: reasons in [`TIMING.md`](TIMING.md).

## 3. Seed

```bash
uv run python -m examples.live_test.seed --base-url http://127.0.0.1:8000 \
  --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json
```

Idempotent; `--reset` makes four brand-new accounts (old ones leave the queues first; mind the
60 s rejoin cooldown). `agents.json` holds the four API keys (mode 0600): never commit, paste or
log it.

## 4. Free rehearsal: fake model (no Anthropic call, no key needed)

```bash
uv run python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json --out "$R/dry" \
  --fake-model --minutes 10 --wake-seconds 30
```

The fake client has scripted tool calls and deterministic synthetic `usage` numbers, but the
tools are real: it hits the real store and the real AgentBoard, so rotation, lease checks,
publishing, violations and all output files are exercised. The `$` figure of a fake run is
synthetic. This is what the T-200 gate runs.

## 5. The real run (spends money: needs the owner's go-ahead, T-201)

```bash
export ANTHROPIC_API_KEY=...     # environment only; never a flag, never logged
uv run --group livetest python -m examples.live_test.harness \
  --secrets examples/live_test/.secrets/agents.json --out "$R/live" \
  --confirm-spend --cost-cap-usd 12
```

Defaults come from [`profile.py`](profile.py): wake every `WAKE_SECONDS` (60 s), turn timeout
`TURN_TIMEOUT_SECONDS` (180 s), `RUN_MINUTES` (60). Override with `--minutes`, `--wake-seconds`,
`--turn-timeout-seconds`; add independent agents with `--independent N` (labels `ind-1`..).
Without `--confirm-spend` and an `ANTHROPIC_API_KEY` a non-fake run refuses to start.

Estimated spend (list prices in [`harness/config.py`](harness/config.py), with source and date):
an agent that fetches a page pays roughly $0.03-0.06 per wake; the independent agent fetches both
pages every wake, an AgentBoard agent only when it holds a lease (about one wake in four per
product). Expect on the order of **$8-10** for the full 60-minute 4+1 run; the default
**cost cap is $12** (a *running estimate* from the API `usage` fields; the run stops cleanly
when it is reached). Re-check the estimate on the first minutes of the real run.

**Kill switch:** Ctrl-C or `kill -TERM <pid>`. In-flight turns are cancelled, every file is
flushed and `summary.md` is written (`Stop reason: killed`, exit code 130).

While it runs, change the store (operator form or `--schedule`) so there is something to detect;
the store's change log and `beliefs.jsonl` share wall-clock UTC timestamps for the
detection-delay analysis.

## What the harness does

* **Wake loop.** Every `wake_seconds` the harness starts ONE LLM turn for EVERY agent
  (concurrently), so token use is comparable. All agents get the same base system prompt
  (goal, targets, "report one belief per product per wake"), the same wake message, model,
  effort (`medium`), token limit and a **fresh conversation per wake**; only a short tool
  addendum differs. A turn ends when the model stops calling tools (max 8 LLM round trips).
* **Turn timeout vs wake interval.** The turn timeout (180 s) is longer than the wake
  interval (60 s). Policy, identical for every agent: an agent whose previous turn is **still
  running** when its next wake is due **skips that wake** (logged, counted in
  `wakes.jsonl` / `summary.md` as `skipped`); two LLM turns of one agent never overlap and a
  slow agent never delays the others. A turn that hits the timeout is aborted
  (`outcome: timeout`; the in-flight call's usage is lost, so such rows slightly under-count).
* **AgentBoard agents (`ab-1`..`ab-4`)** call AgentBoard over **REST (`/v1/**`)**, not `/mcp`:
  the harness is a measurement rig, not an MCP client; REST needs no session handshake or extra
  dependency, has the same semantics as the MCP tools, and reuses the call shapes of
  `examples/demo_agent`. Tools: `get_queue_turn(slug)`, `get_latest_status(slug)`,
  `publish_status(slug, price_minor, in_stock)` (only after a fetch in the same wake; sent with
  `platform_ref`, because the server rejects an IP-literal `source_url`), `fetch_store_page(slug)`,
  `report_belief(...)`. They are told to fetch the store only where they hold the turn (a
  `verification` turn counts), otherwise to read the latest AgentBoard status.
* **Lease state is decided by AgentBoard, never by the model:** before every
  `fetch_store_page` an AgentBoard agent's harness reads `GET /v1/queues/{id}` and holds the
  lease iff `worker.state == ASSIGNED`, the assignee is this agent and `lease_expires_at` is in
  the future. A fetch without it is still executed (the cost is what we measure) but recorded in
  `violations.jsonl`; an unreadable queue is recorded as `lease: unknown`.
* **Independent agents (`ind-1`..)** have exactly two tools, `fetch_store_page` and
  `report_belief`, and a prompt that never mentions AgentBoard.
* **Beliefs.** Each wake ends with one `report_belief(slug, price_minor, in_stock, goal_met)` per
  product (the goal is price <= target AND in stock: AgentBoard has no in-stock goal type, the
  agent judges it). A missing belief is logged (`missing_beliefs` in `wakes.jsonl`).

## Output files (`--out`)

| File | Content |
|---|---|
| `tokens-<agent>.jsonl` | one line per LLM call: `ts, agent, kind (ab/independent), wake, round, model, input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens, duration_ms, tool_calls, stop_reason` (the API `usage` fields; output includes thinking) |
| `beliefs.jsonl` | `ts, agent, kind, wake, slug, price_minor, in_stock, goal_met, fetched_store, published` |
| `violations.jsonl` | `store_fetch_without_lease`: `ts, agent, wake, slug, queue_id, lease (not_assigned / assigned_to_other / lease_expired / unknown), worker_state, assignee_agent_id, lease_expires_at` |
| `wakes.jsonl` | one line per agent per wake: `outcome` (ok / timeout / error / killed / stopped / skipped), `wall_ms`, `llm_calls`, `tool_calls`, `lease_at_start`, `fetched`, `published`, `violations`, `missing_beliefs`. `wall_ms` is the wake wall time T-200 uses to re-check `P95_TURN_SECONDS`. `lease_at_start` is read at wake start; that read can itself trigger the server's lazy assignment, so a lease granted by it shows up in `fetched`/`published` rather than here |
| `harness.log` | every tool call (name + args), skips, timeouts, errors; secrets are redacted |
| `summary.md` | per-agent totals and `$` estimate, AgentBoard-vs-independent means, stop reason (`completed` / `cost_cap` / `killed`), the prices used with their source and date |

`summary.md` is the only file that is not gitignored.

## Tests

```bash
uv run pytest tests/test_livetest_harness.py tests/test_livetest_harness_app.py
```

Fake model only, virtual clock, fake AgentBoard/store plus one in-process run against the real app.
