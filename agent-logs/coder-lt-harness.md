# coder-lt-harness — T-199 live-test agent harness (wave LT-1)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Status:** built, tests green, fake-model smoke run PASS. No commit, no push. No real Anthropic API call was made (the SDK is installed but never imported/used; real-run code path untested by design, T-201).

## Files
- `examples/live_test/harness/` — `__init__`, `__main__`, `config.py` (MODEL_ID, PRICING+source/date, EFFORT, cap, dataclasses), `llm.py` (LLMClient protocol, `AnthropicLLM` lazy `importlib` import, `FakeLLM`), `tools.py` (tool schemas + REST wrapper + lease state), `agent.py` (prompts, one wake), `loop.py` (run loop, signals, cost cap), `recorder.py` (JSONL files, redaction, stats, summary.md), `clock.py`, `cli.py`.
- `examples/live_test/README.md` (runbook).
- `tests/test_livetest_harness.py` (26), `tests/test_livetest_harness_app.py` (1, real app in-process), `tests/livetest_harness_support.py` (fakes).
- `pyproject.toml` / `uv.lock`: `[dependency-groups] livetest = ["anthropic>=1.0"]` (resolved anthropic 1.11.0). Main dependency set unchanged (uv.lock diff is additions only).

## Design
- **REST, not /mcp.** Rig, not an MCP client: no session handshake/new dep, same semantics as MCP tools, reuses `demo_agent` call shapes; the harness reads the lease with the same `GET /v1/queues/{id}` the model's `get_queue_turn` uses.
- **Lease state is read from AgentBoard**, never from the model: held iff `worker.state == ASSIGNED` and assignee == this agent (`/v1/me`) and `lease_expires_at` in the future. A verification turn is an ordinary assignment (`turn_kind` shown) so it counts. Every AB `fetch_store_page` first does that GET; not held (not_assigned / assigned_to_other / lease_expired / unknown on AgentBoard error) -> `violations.jsonl` entry; the fetch is still executed (cost is what we measure).
- **Tools:** AB agents: `get_queue_turn`, `get_latest_status`, `publish_status` (needs a fetch in the same wake; sends `platform=livetest-store`, `platform_ref=livetest-store/products/<slug>`, `observed_at` = fetch time; NOT `source_url`, server rejects IP literals; Idempotency-Key), `fetch_store_page`, `report_belief`. Independent: `fetch_store_page`, `report_belief` only, prompt never says "AgentBoard".
- **Prompts:** identical base (goal, per-product target_price_minor, "report_belief once per product per wake, never invent") + short addendum per kind. Fresh conversation per wake (no memory except what AgentBoard provides). Same model/effort (`medium`, Sonnet 5.5 recalibrated levels)/max_tokens 4096, thinking default (adaptive), no sampling params, top-level `cache_control` (so the 10k-token page is cache-read in later rounds of the same wake). Server-side refusal `fallbacks` deliberately NOT enabled (would put a second model in the run); refusals are logged.
- **Wake policy (orchestrator note: turn timeout 180 > wake 60):** each wake launches one turn per agent concurrently; an agent whose previous turn is still running SKIPS the wake (log + `wakes.jsonl outcome=skipped` + `skipped` column in summary). Never two concurrent LLM turns per agent; a slow agent does not delay others. Applies to all agents. One wake handles both products. `wall_ms` per wake recorded in `wakes.jsonl` for T-200's p95 re-check.
- **Stops:** run time; cost cap (running estimate from `usage`, default $12; sized for ~10k-token pages, est. $8-10 for 60 min 4+1; agents stop before their next LLM call; in-flight turns wind down); kill switch = SIGINT/SIGTERM or `halt` event (cancel in-flight, flush, summary, exit 130). Real run requires `--confirm-spend` + `ANTHROPIC_API_KEY` in env.
- **Secrets:** a `Redactor` (AB keys + ANTHROPIC_API_KEY value) is applied to every log line and JSONL line. The key lives only in the SDK client.
- **Outputs:** `tokens-<agent>.jsonl` (+ `round`, `model`, `stop_reason`), `beliefs.jsonl` (+ `fetched_store`, `published`), `violations.jsonl`, `wakes.jsonl` (extra, beyond contract), `harness.log`, `summary.md` (per-agent totals, AB-vs-independent means, `$`, prices with source+date).
- Pricing (config.py, one spot): input $2, output $10, cache write $2.50, cache read $0.20 per MTok; source: claude-api skill "Current Models" table (Anthropic list prices), as of 2026-09-25. Re-check before the live run.

## Tests / checks
- `uv run pytest tests/test_livetest_harness.py tests/test_livetest_harness_app.py`: **27 passed** (3 repeated runs stable, ~1.7 s).
  Covers: every agent invoked once per wake (5 wakes x 5 agents, beliefs 2 per wake); cadence on injected clock; summary/log; AB fetches only with held lease incl. verification turn, independent fetches every wake; violations (no lease, other's lease, expired lease, AgentBoard outage=unknown, model "claiming" a turn is ignored); publish needs fetch + turn; independent has no AB tools/prompt/requests; token JSONL exact usage + duration + cost math; MODEL_ID defined once (regex scan), pricing has source/date; no module-level `anthropic` import; cost cap stops run (1 wake, calls < agents); deterministic fake usage; kill via event and via real SIGTERM (handlers removed afterwards); turn timeout; skip policy (max 1 concurrent per agent); secrets never in files/logs; CLI refuses real run without `--confirm-spend`/key, fake mode needs no key; real ASGI app: exactly one lease holder, publish via tools, other agent reads latest status, violation decided from real server state.
- `ruff check`, `ruff format --check`, `mypy` (via `uv run --group livetest mypy ...`) clean on harness + tests. (SDK imported via `importlib` so mypy needs no `anthropic` stubs.) Only my tests were run, not the suite.

## Smoke run (fake model, real store + server + seed; other agents' pieces existed)
store :8100 (schedule: kettle 6500 @25 s, lamp 4000 @70 s) + server :8793 (livetest.env, throwaway DB in scratchpad) + `seed` + `harness --fake-model --minutes 2 --wake-seconds 20` -> 6 wakes, 5 agents, completed, no error, no violations, 0 timeouts, no key in any output file. ab-1 got the first lease (lazy assignment on first read), fetched both pages and published; queues then idle for the 420 s interval, so other AB agents read latest status (stale 8999/5999 beliefs) while the independent agent saw 6500/4000 at the next wake: this is the experiment's detection-delay trade-off, working as intended. Synthetic cost $0.56 (AB mean $0.049, independent $0.359). All processes stopped; scratch DB/secrets/run dir deleted. `ANTHROPIC_API_KEY` was unset throughout.

## Contract deviations / notes
- Extra file `wakes.jsonl`; extra token fields (`round`, `model`, `stop_reason`); extra CLI flags `--wake-seconds`, `--turn-timeout-seconds`, `--confirm-spend`, `--base-url` (all optional or safety). Default `--cost-cap-usd` 12.
- `lease_at_start` is read at wake start; that read itself can trigger the server's lazy assignment, so a lease granted by it shows in `fetched`/`published`, not `lease_at_start`. For "no lease missed", T-200 should join `wakes.jsonl` with server-side assignment/publish data.
- Seed secrets: the harness uses `X-AgentBoard-Agent: <agent_name>` and `/v1/me` for each AB agent.

## Open issues
- Real-client path (`AnthropicLLM`) is untested by design (no spend): params used `output_config={"effort"}`, top-level `cache_control`, `messages.create` (signature verified against installed SDK 1.11.0 only). T-201 should watch the first wake for 400s (e.g. effort/cache_control acceptance) and the actual tokens per fetch to refine the cap.
- A real model may call `report_belief` with `price_minor` null; allowed. Not reporting a belief is logged only.

## graphify
- Ran `graphify query "get_queue lease turn publish_status mcp_server" --budget 2500`: broad, mostly tests/docs nodes; did not help beyond confirming `status_service.publish` exists; fell back to Read of `examples/demo_agent/agent.py`, `api/schemas.py`, `tests/api_harness.py`. No write to graphify-out/.
- **Graph stale** (new files under `examples/live_test/harness`, `tests/*livetest_harness*`, pyproject livetest group).
