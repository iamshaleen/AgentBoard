# Code review: live test (T-196..T-199), T-204 code quality + correctness

- Reviewer: code-reviewer-lt (claude-sonnet-5-5). Commit reviewed: cd33b0d. Read-only review; no fixes made.
- Scope: `examples/live_test/**`, `tests/test_livetest_*.py`, `tests/livetest_harness_support.py`, the `livetest` dependency group (`pyproject.toml`, `uv.lock`).
- Checked against: `src/agentboard/api/operations.py` (`_membership_worker`, `queue_out`, `get_queue`), `api/schemas.py` (`WorkerOut`, `MembershipWorkerOut`, `StatusPublishBody`), `services/status_service.py` (`_check_observation`, platform regex), `schemas/text.py` (`platform_ref`), `mcp_server/server.py`, `config.py` rate limits; `claude-api` skill facts for `claude-sonnet-5-5` (cached 2026-09-25).
- Graphify: `graphify explain "MembershipWorkerOut"` (useful: confirmed `_membership_worker` is the only producer) and one `graphify query` on publish/turn fields (noisy, fell back to Read). Nothing written to `graphify-out/`.
- Ran: `uv run pytest -q tests/test_livetest_*.py` -> all pass (no servers, no API calls). ruff/mypy not run (gate does). The `anthropic` SDK is not installed in the repo venv, so the real-call shape was checked against the skill docs, not the installed 1.11.0 package.

## Summary

| Severity | Count |
|---|---|
| High | 1 |
| Medium | 7 |
| Low | 11 |
| Info | 5 |

What is solid: the lease decision logic matches the server's `is_my_turn` rule (stored `ASSIGNED`, assignee equals caller, lease in the future); verification turns are treated as ordinary assignments; the publish payload (`platform=livetest-store`, `platform_ref=livetest-store/products/<slug>`, `price_minor`+`currency`, `observed_at` = fetch time, `Idempotency-Key` hex) is valid against `StatusPublishBody`, the `platform` and `platform_ref` regexes and the observation rules, and is exercised against the real app in `test_livetest_harness_app.py`; the timing profile builds a real `Settings` (startup cross-checks run) and the policy functions agree with `profile.py`; secrets are redacted on every file write; the SDK is imported lazily; seed is idempotent and writes its file atomically with 0600/0700.

## Findings (most severe first)

### CR-LT-1 (High) Scheduled store changes fire during the rehearsal, not the live run
- `examples/live_test/store/schedule.py:75` (`start = clock()` = store startup, via the lifespan in `store/app.py:132-145`); `examples/live_test/README.md:28-36,68-73,81-88`.
- Problem: schedule offsets are measured from store process start. The runbook starts the store once (step 1), then AgentBoard, seed, a 10-minute fake-model rehearsal (step 4), then the real run (step 5), all against the same store process and the same `$R/store-changes.jsonl`. Seeding plus the rehearsal consume 10+ minutes of the schedule; product state is never reset.
- Failure scenario: with a schedule like "kettle 6500 at t+600 s, lamp 4000 at t+1200 s" the changes land during the rehearsal (or before the live harness even starts). The live run begins on the final post-schedule state, agents have nothing to detect, the "same schedule for everyone" is not what the run sees, and about $8-10 of API spend yields no detection data. The change log has `init` lines only from store start, so the live run's initial state is not in the log either.
- Fix: anchor the schedule to the run (a `POST /operator/schedule/start` trigger, or `--schedule-delay`/start file the harness or operator fires at t0), or require restarting the store (fresh state, fresh change log) immediately before the real run and say so in the README; add a `reset` operator action. Log a `run_start` marker line in the change log. Add a test that the schedule does not begin until triggered.

### CR-LT-2 (Medium) The real-model path has no test at all
- `harness/llm.py:59-108` (`AnthropicLLM`), `tests/test_livetest_harness.py` (only the no-key `RuntimeError` is covered, line ~498).
- Problem: the one class that talks to the API (kwargs, block parsing, `usage` mapping with `None` handling, `stop_reason`) is never executed under test. The coder flagged `output_config={"effort"}` and top-level `cache_control` as untested. Per the claude-api skill both are valid for `claude-sonnet-5-5` (effort is `output_config.effort`; top-level `cache_control` is "automatic caching"; `thinking` omitted = adaptive; no sampling params sent, correct since non-default values 400). So the call shape looks right, but nothing proves it, and the tool schemas (`"type": ["integer","null"]`) are unverified against the API.
- Failure scenario: a wrong kwarg or an SDK block attribute mismatch (for example `block.input` shape, a new `usage` field) fails at the first live wake for all 5 agents.
- Fix: add a stub-module test that injects a fake `anthropic` module via `sys.modules` (the lazy `importlib` import makes this easy) and asserts the kwargs (`model`, `max_tokens`, `output_config`, `cache_control`, `tools`), the block parsing (text/tool_use/thinking), `None` usage fields, and that `assistant_content` round-trips the blocks unchanged. Spend the first real call as a one-agent, one-wake smoke (`--independent 1`, no AB agents) before the full run.

### CR-LT-3 (Medium) No circuit breaker: a systematic API error runs the whole hour
- `harness/agent.py:112-114` (`except Exception` -> outcome `error`), `harness/loop.py:127-137`.
- Problem: any exception from `llm.create` (400 invalid param, 401 bad key, 404 model, 429 exhaustion) is logged and the agent simply wakes again 60 s later, for 60 minutes, for all 5 agents.
- Failure scenario: the first wake returns 400 on `output_config` (or `invalid x-api-key`); the harness produces 300 error lines, zero tokens, zero beliefs, `reason: completed`, exit 0. The operator may not notice for the hour; `summary.md` shows zero calls but "completed".
- Fix: count consecutive LLM-call failures per agent and globally; if every agent's first N wakes fail (or any 4xx other than 429), `stop("llm_error")` with a non-zero exit code and a clear summary line. Treat 401/403/404/400 as fatal immediately.

### CR-LT-4 (Medium) `max_tokens=4096` is shared with adaptive thinking; truncation ends a wake silently
- `harness/config.py:22`, `harness/llm.py:80`, `harness/agent.py:187-192`.
- Problem: Sonnet 5.5 thinks adaptively by default at effort `medium`; thinking tokens count against `max_tokens`. The independent agent reads ~20k tokens of tool results and then emits two `report_belief` calls; a long think can exhaust 4096. On `stop_reason == "max_tokens"` with no complete tool call the wake just ends (a WARN) with no beliefs; a truncated `tool_use` can also surface with malformed input.
- Failure scenario: a few wakes per agent have missing beliefs, which then look like "agent did not detect the change"; the harm lands unevenly on whichever agent has the longest context (the independent one).
- Fix: raise to 8-16k (cost is only incurred for tokens actually generated) and record `max_tokens` stops as a counter in `summary.md`; consider `thinking={"type":"between_tools"}` or effort `low` for this routine task if cost needs trimming (applied identically to all agents).

### CR-LT-5 (Medium) AgentBoard tool results are hand-trimmed, so AB tokens are understated
- `harness/tools.py:353-395` (`_turn`, `_latest`); real shapes in `mcp_server/server.py:281-298,491-505` and `api/schemas.py`.
- Problem: `get_queue_turn` is invented (the real MCP surface has `whoami` and `get_queue`), and `get_latest_status` returns about 8 hand-picked fields instead of the real payload (`status_update` with consensus/publisher objects, `latest_by_platform[]`, `goal_evidence_status_id`, `content_notice`, `untrusted_fields`). A real `whoami` carries email, agents[] and every membership with its goal and webhook state. Tool descriptions are also much shorter than the server's.
- Failure scenario: the AB wake (3-4 rounds, each re-reading the growing context) is billed on perhaps a tenth of the tool-result tokens a real agent would see. The headline conclusion (AB tokens versus independent tokens) is biased in AgentBoard's favour. This is only partially offset because the 10k-token store page dominates.
- Fix: return the server's JSON body (or the real MCP tool outputs) verbatim to the model, and use the real tool names/descriptions; or at minimum record the byte size of each tool result per call so the report can add the delta. See also CR-LT-6.

### CR-LT-6 (Medium) Turn detection polls via the LLM each wake and uses a different endpoint than the server's turn signal
- `harness/tools.py:239` (`GET /v1/queues/{id}`), `harness/agent.py:139-151`, `harness/llm.py:235-243`.
- Problem: the documented turn signal is `GET /v1/me` -> `memberships[].worker` (`is_my_turn`, `turn_kind`, `lease_remaining_seconds`, plus `poll_after_seconds`), read-only and not advancing rotation. The harness instead uses the queue-detail endpoint, which lazily advances rotation (`operations.load_queue`) and builds `next_assignee`/`consensus_round` server-side; and it spends 1 LLM round (`get_queue_turn` x2) on every wake just to learn "not my turn". A real turn-aware loop would poll `/v1/me` in code (no tokens) and invoke the model only when `is_my_turn` is true; this is the actual token saving AgentBoard claims. Here the AB agents also burn tokens on non-turn wakes (about 4 rounds each).
- Failure scenario: the measured AB advantage is smaller than reality for a well-built agent; the lease-read GETs (`lease_state`, called 2x at wake start plus on every tool call) can themselves assign a due lease before the rotation tick, shifting timing slightly. The server's `held_by_me` holder rule is not checked (equality of assignee agent id is used; equivalent only because seed joins as the named agents).
- Fix: decide with the architect (T-203) whether the experiment is "LLM-in-the-loop polling" or "code polling, LLM on turn"; at minimum use `/v1/me` `worker.is_my_turn` for the lease decision and document the choice. Do not change without the DESIGN decision.

### CR-LT-7 (Medium) A fake-model run produces a summary indistinguishable from a real one; `notes` is dead
- `harness/config.py:105-106`, `harness/cli.py:124`, `harness/recorder.py:154-189`.
- Problem: `HarnessConfig.notes` is documented as "copied into the summary" but nothing reads it (`write_summary` never uses it). `summary.md` is the only non-gitignored run artefact (`.gitignore`), yet a `--fake-model` run prints the same header (`Model: claude-sonnet-5-5 (all agents)`) with synthetic dollars.
- Failure scenario: a rehearsal `summary.md` with invented token counts is committed or quoted as a result in the T-202 token report.
- Fix: write `- Mode: FAKE MODEL (synthetic usage, not real tokens)` into `summary.md` (and a `mode` field in each token row) from `cfg.notes`; delete `notes` if unused.

### CR-LT-8 (Medium) Global cost cap: estimate omits nothing it should, but one shared pool ends all agents together, and lost in-flight usage is uncounted
- `harness/loop.py:74`, `harness/recorder.py:79-99`, `harness/agent.py:100-108,153`, `harness/config.py:26-31`.
- Problem (a): the cap is one pool across 5 agents; the independent agent (about $0.06 per wake) plus adaptive-thinking output (about $10/MTok, not in the README estimate) may reach $12 well before 60 minutes, stopping every agent at the same instant; later scheduled changes are then never observed by anyone, and the AB-vs-independent comparison covers a different window than planned. (b): a turn aborted by `wait_for` (or an SDK retry that was billed) loses its `usage` (documented, but it also means the cap is under-checked); calls already in flight when the cap trips (up to 5) still complete.
- Fix: estimate with output at a realistic thinking rate or run a 2-3 minute pilot and set the cap from measured per-wake cost; report cap headroom in the README; consider per-agent caps plus a global kill so the comparison stays symmetric; stream and record the final usage if truncation accounting matters.
- Positive: the cap check happens before every LLM round and stops the wake loop and drains cleanly (tested with cap 0.0015).

### CR-LT-9 (Low) `summary.md` comparison reports `mean input` that excludes cache tokens
- `harness/recorder.py:201-219`.
- Problem: `input_tokens` in the API excludes cache read/write; the comparison table shows mean input, output and cache read but no cache write and no total input. Reading "mean input" alone shows both kinds near zero.
- Fix: add `total input (input + cache write + cache read)` and `mean cache write` columns; the T-202 report must sum all three.

### CR-LT-10 (Low) README fetch-frequency claim is wrong
- `examples/live_test/README.md:97` ("an AgentBoard agent only when it holds a lease (about one wake in four per product)") versus `TIMING.md` (about 4-5 regular checks per product per hour over 4 agents).
- Problem: leases are handed out once per check cycle (about 8-9 minutes incl. verification turns), not once per 4 wakes (4 minutes). Each AB agent fetches in roughly 3-6 wakes per hour, not 15. The $ estimate is conservative, but the stated mechanism is wrong and affects expectations of detection delay (up to about 8 min for non-fetchers versus 1 min for the independent agent).
- Fix: correct the sentence and state the expected AB detection latency.

### CR-LT-11 (Low) Seed: partial sign-up failure orphans accounts and keys
- `examples/live_test/seed.py:289-317,483`.
- Problem: the secrets file is written only after all four sign-ups; the comment at 481 claims keys are saved before queue calls, but a failure on sign-up 3 (rate limit, network) loses the keys of accounts 1-2 (kept in the DB, unusable). A re-run falls back to suffixed emails, so it recovers, but leaves orphan accounts.
- Fix: write the file after each sign-up (atomic), or accept and document; low impact with the 100/h limit.

### CR-LT-12 (Low) CLI argument validation gaps
- `harness/cli.py:119-121`.
- Problem: `args.wake_seconds or ...` treats 0 as unset; negative or zero `--wake-seconds` makes `_wake_loop` dispatch without delay (infinite loop of wakes at negative delay); there is no check `turn_timeout < lease` or `wake_seconds > 0`; `AnthropicLLM()` construction (`cli.py:145`) is outside the `UsageError` handling, so a missing `anthropic` package (run without `--group livetest`) is a bare traceback.
- Fix: validate `wake_seconds > 0`, `turn_timeout > 0`, `minutes >= 0`; use `is not None`; wrap the client construction and print the `uv run --group livetest` hint.

### CR-LT-13 (Low) `execute` maps unrelated `KeyError`/`ValueError` to "bad arguments"
- `harness/tools.py:287-288`, `_latest` at `tools.py:385-394`.
- Problem: a server response missing an expected key (for example `update["publisher"]`) is reported to the model as "bad arguments", and `response.json()` failing on a success body likewise. The model then retries a call that was fine.
- Fix: catch response-shape errors separately and return `AgentBoard returned an unexpected response`; log them as WARN.

### CR-LT-14 (Low) Publish idempotency key is random per tool call
- `harness/tools.py:421`.
- Problem: `uuid.uuid4().hex` is generated per call, so a model-level retry after a lost response is a new key; the server only rejects it as `not_newer` (an error the model sees even though the first publish succeeded). The 429 retry inside `_ab_request` does reuse the key (good).
- Fix: derive the key from `(agent, slug, wake, fetched_at)` so a repeated call replays instead of erroring.

### CR-LT-15 (Low) FakeAgentBoard is more permissive than the server
- `tests/livetest_harness_support.py:152-167`.
- Problem: publishing does not end the turn (the real server returns the queue to IDLE; only the real-app test shows this), there is no `not_newer`/`before_turn` rule, no verification-turn round trip, and `GET /v1/queues/{id}` never advances anything. Most tests in `test_livetest_harness.py` therefore run against assumptions (for example `ab-1 fetches aurora-kettle x3`, which cannot happen on the real server after a successful publish).
- Fix: make the fake clear the assignment on publish and add the `not_newer` rule, or mark those assertions as fake-world only; keep the real-app test as the contract test and extend it to a verification turn.

### CR-LT-16 (Low) Tests that cannot fail or only pin a constant
- `tests/test_livetest_harness.py:511-513` (`"api.anthropic.com" not in path.read_text()`: no code names the host, the SDK does it); `:325-328` and `:331-340` (pin the constants and a regex); `tests/test_livetest_profile.py:~65-70` (`P95_TURN_SECONDS >= 120` and `LEASE >= 2*P95` assert the assumed number against itself, not a measured one).
- Fix: keep the config tests, drop the host-string scan, and make the p95 tests read a measured value (from the T-200 dry-run `wakes.jsonl`) once it exists; label them "assumption" otherwise.

### CR-LT-17 (Low) `anthropic>=1.0` pulls `httpx2` alongside `httpx` into the dev venv
- `pyproject.toml:32-34`, `uv.lock` (anthropic 1.11.0, httpx2, httpcore2, jiter, truststore, docstring-parser).
- Problem: the lock adds `httpx2`; the current suite already warns that Starlette's `TestClient` prefers `httpx2` when installed. Installing the group could change `TestClient`/`ASGITransport` behaviour for the rest of the suite (`tests/test_livetest_store.py:29` already emits the deprecation warning). I could not install the group to check.
- Fix: the gate should run the full suite once inside `uv sync --group livetest`, and `uv.lock` change should be reviewed separately (supply-chain: 6 new transitive packages).

### CR-LT-18 (Low) Store: no-op schedule/operator entries are invisible; store start timestamp is the only anchor
- `store/state.py:122-123`, `store/schedule.py:80-86`.
- Problem: an entry that sets the current values is silently dropped from the change log (documented), and `updated_at` shown on the page for unchanged states is the process start. Analysis scripts cannot distinguish "schedule entry applied, no change" from "schedule skipped".
- Fix: log a `no_op` line (or `source`+`changed:false`) for schedule entries; add a `run_start` marker (see CR-LT-1).

### CR-LT-19 (Low) Unused/duplicated pieces
- `harness/tools.py:292` (ternary used as a statement; `_known` duplicates the check in `_queue_id`), `store/app.py:75` (`request` unused in `index`/`healthz`), `harness/recorder.py:55-58` (`beliefs`, `violations` counters are never read except the table). No functional issue; trim during the fix pass.

### CR-LT-20 (Info) Shared prompt-cache prefix across the four AB agents
- `harness/agent.py:63-64`.
- The 4 AB agents have an identical tools+system prefix, so one agent's cache write can serve another's read; the independent agent's prefix differs. Cache read/write per agent therefore depends on timing; compare sums, not single agents, and say so in the report.

### CR-LT-21 (Info) The closing "done" round is billed for every wake
- `harness/agent.py:152-192`, `harness/llm.py:244-247`.
- Every wake ends with one extra LLM round after the last `report_belief` (re-reading the whole context from cache). It is symmetric across agents, so fair, but it inflates tokens for all; consider ending the wake when every product has a belief.

### CR-LT-22 (Info) Refusal fallbacks are deliberately not enabled
- `harness/llm.py:78-88`. Per the claude-api skill, `claude-sonnet-5-5` code normally includes `fallbacks: "default"`; the coder chose not to so a second model never joins the run. Reasonable; refusals are logged but not counted in the summary (add a counter).

### CR-LT-23 (Info) Timing profile verified; the p95 turn time is still an assumption
- `examples/live_test/livetest.env`, `profile.py`, `TIMING.md`, `tests/test_livetest_profile.py`.
- The profile builds a real `Settings` (startup cross-checks run), has no `config_warnings` beyond the unrelated one, and `effective_params` equals 420/360 for any votes. The lease budget (notice 183 s + p95 120 s = 303 s < 360 s) holds only if the real p95 wake is at most 120 s; with 3-4 sequential adaptive-thinking rounds reading two 10k-token pages this is plausible but unmeasured, and the fake-model dry run cannot measure LLM latency. Mitigations are in place (`NEWCOMER_MAX_MISSES=2`, 600 s quarantine). Run a short real pilot and re-check before the 60-minute run.

### CR-LT-24 (Info) Verified correct
- Publish payload and `observed_at` rules: fetch-time stamp satisfies `before_turn`/`in_future`; `platform_ref` charset ok; `source_url` correctly omitted (IP literal rejected, `schemas/text.py:181`). Rate limits (120 reads/min/key, 30 publishes/min) are far above the harness's roughly 10 requests per wake per agent. Operator auth: loopback check precedes the token check, constant-time compare, `proxy_headers=False`, token file 0600 and not logged. Token JSONL carries all four `usage` fields per call with `round`, `duration_ms`, `tool_calls`; `cost_usd` weights all four correctly ($2/$10/$2.50/$0.20); the cap stops further calls.

## Not found
No defects in: wake scheduling arithmetic (absolute deadlines, no drift), skip-while-running policy (never two concurrent turns per agent, tested), kill switch and signal-handler cleanup, redaction, seed file permissions, store catalog/contract conformance.

---

# Re-check (after T-205 / T-206 / T-207), code-reviewer-lt (claude-sonnet-5-5)

- Tree reviewed: uncommitted changes on top of e6f355a (harness rework, store/seed/profile, analyze + docs).
- Ran: `uv run --group livetest pytest -q tests/test_livetest_*.py` -> 276 passed; the whole project suite inside the livetest group (analyze tests excluded from that second run, they passed in the first) -> 3308 passed, 17 skipped. One ad hoc script (scratchpad, not in the repo) to confirm CR-LT-25. No servers, no API calls. ruff/mypy not run.
- Reviewed new/reworked code: `harness/mcp_client.py`, `probe.py`, `evidence.py`, `loop.py`, `agent.py`, `tools.py`, `llm.py`, `recorder.py`, `cli.py`; store `run/start` (`app.py`, `state.py`, `schedule.py`, `operator_auth.py`); `seed.py`; `analyze.py` (loaders, joins, transitions, detection, break-even); `profile.py`/`livetest.env` via their tests.

## Closure of CR-LT-1..24

| Finding | Status | Evidence / residual |
|---|---|---|
| CR-LT-1 (High) schedule anchored to store start | CLOSED | `POST /operator/run/start` (`store/app.py` `run_start`) resets state, writes the `run_start` marker and starts the schedule clock (`_ScheduleRunner.start`, `schedule.py` `start=`); the harness arms it after pre-flight and before t0 (`evidence.arm_store`, `loop.py:407-414`); `analyze` anchors t0 to the last `run_start`. A second call restarts cleanly. |
| CR-LT-2 real client untested | CLOSED | `tests/test_livetest_harness_llm.py` (stub SDK: kwargs, blocks, `None` usage, SDK signature test that skips without the group). The real API call itself is still unproven until the smoke (see CR-LT-37). |
| CR-LT-3 no circuit breaker | CLOSED | Fatal 400/401/403/404 stop at once, 5 consecutive error/timeout turns stop, zero calls never `completed` (`loop.py:168-180,419`). New brittleness in CR-LT-26. |
| CR-LT-4 `max_tokens` 4096 | CLOSED | 16000, `max_tokens` stop never executes a truncated tool call, counters in the summary (`agent.py:348-360`). |
| CR-LT-5 trimmed/invented tools | CLOSED | Server `tools/list` and `instructions` passed verbatim, results verbatim over MCP (`mcp_client.py`, `tools.py:186-199,331-335`); per-call `tool_result_chars` recorded. |
| CR-LT-6 LLM-polled turn, rotation-advancing endpoint | CLOSED (with an Info note) | Code probe `whoami(active_only=true)` every 15 s (`probe.py`), model turn only on `is_my_turn`/goal change; lease check is read-only `/v1/me`; `GET /v1/queues/{id}` is gone from the harness. See CR-LT-34 for the one remaining lazily-advancing read. |
| CR-LT-7 fake summary / dead `notes` | CLOSED | `mode` watermark in `summary.md`, token rows, `run.json`; `analyze` refuses fake/unknown runs without `--allow-fake`; `notes` removed. |
| CR-LT-8 one cost pool, lost usage | CLOSED | Pre-call reserve counting in-flight calls, per-agent sub-cap, aborted calls charged `input estimate + max_tokens` and flagged (`recorder.CostTracker`, `agent._call`). Residual softness in CR-LT-31. |
| CR-LT-9 summary lacks total input / cache write | CLOSED | `total input`, `cache write` columns in `summary.md`; analyze reports total/fresh/raw. |
| CR-LT-10 README fetch-frequency claim | CLOSED | Sentence removed (grep clean); README/TIMING rewritten to the 180 s design. |
| CR-LT-11 partial sign-up orphans keys | CLOSED | `_complete_agents` writes the file after every sign-up and resumes a partial file (`seed.py`). |
| CR-LT-12 CLI validation | CLOSED | `_positive` (finite, > 0), turn timeout < lease, SDK-missing message, top-level handler with redaction (`cli.py`). |
| CR-LT-13 KeyError mapped to "bad arguments" | CLOSED | REST wrapper removed from the model path; `execute` separates `ToolError`/`McpError`/network/internal. |
| CR-LT-14 random idempotency key | ACCEPTED | The model now supplies `idempotency_key` through the real MCP tool. |
| CR-LT-15 permissive FakeAgentBoard | CLOSED | Fake speaks MCP JSON-RPC, a publish ends the turn, `not_newer`/`not_your_turn` modelled; two real-app tests through `/mcp` (publish under skew 60, a verification turn dispatched and answered). |
| CR-LT-16 tests that cannot fail | CLOSED | Host-string scan removed, p95 tests relabelled as assumption. One new instance of the pattern found: `test_tool_fan_out_is_limited` passes only because the mock transport never yields (CR-LT-25). |
| CR-LT-17 `httpx2` / dependency | CLOSED | `anthropic>=1.11,<2`; the full project suite inside the group passes (3308). |
| CR-LT-18 no-op entries / no run anchor | CLOSED | `changed:false` lines, `run_start` + `reset` markers. |
| CR-LT-19 unused/duplicated code | CLOSED | Cleaned in harness and store; one new dead item in CR-LT-33. |
| CR-LT-20 shared cache prefix | ACCEPTED | Report caveat. |
| CR-LT-21 closing round billed | ACCEPTED | Symmetric across arms. |
| CR-LT-22 refusal fallbacks off | ACCEPTED | Refusals counted and flagged. |
| CR-LT-23 p95 turn time unmeasured | OPEN by design | Recalibrated (p95 60 s est., lease 150 s, timeout 100 s); validated only by the smoke (SMOKE.md reading 2). |
| CR-LT-24 verified correct | n/a | |

Summary: 19 CLOSED, 4 ACCEPTED (14, 20, 21, 22), 1 OPEN by design (23), 24 informational.

## New findings

### CR-LT-25 (Medium) The one-fetch-per-product-per-turn guard is bypassed by parallel tool calls
- `harness/tools.py:345-364` (`_fetch`: the `slug in turn.fetches` check runs before the first `await`; the entry is written after the store GET), `harness/agent.py:392-408` (`asyncio.gather` over the response's calls), `tests/test_livetest_harness.py:436-453`.
- Problem: concurrent calls for the same slug all pass the check. Confirmed with a store transport that yields once: 12 `fetch_store_page` calls in one response made 12 store hits and 0 errors. The existing test passes only because `httpx.MockTransport` completes without suspending.
- Failure scenario: a model that fires 12 parallel fetches (or a prompt-injected page) puts 12 x ~10k tokens into the next round and each fetch of an AgentBoard agent is a lease check plus store hit; spend is bounded only by the 12-call cap and the caps ($0.5-1.5 per such turn). The AgentBoard-vs-independent fetch counts would also be wrong.
- Fix: reserve the slot before the first await (`turn.fetches[slug] = pending` or a per-turn `asyncio.Lock`), and give the fake store transport an `await asyncio.sleep(0)` so the test can fail.

### CR-LT-26 (Medium) `max_retries=0` plus the breaker makes the run brittle to transient API errors
- `harness/llm.py:64-72` (`max_retries=0`), `harness/agent.py:216-226`, `harness/loop.py:172-180`.
- Problem: the stated reason ("an SDK retry would bill calls the tracker never sees") does not hold for 429/5xx/529/connection errors: a failed request is not billed. With no retry, a transient 429/529 fails the turn (`error`), the assignment is never retried (CR-LT-28), and 5 consecutive failures across the 5 concurrent agents stop the whole run (`reason: errors`). A new API key on a low tier is likely to hit 429 (input tokens per minute) when five agents start their first calls together.
- Failure scenario: smoke or 15-minute run ends at minute 1 with `errors`, or an agent misses a lease on a one-off 529, after spending part of the budget.
- Fix: `max_retries=2` (SDK backoff honours `retry-after`) with the existing 0.9 x turn timeout as a hard bound, or one harness retry for 429/5xx; count 429/5xx separately in the breaker (stop on a sustained streak, not 5 simultaneous failures); log `retry-after`.

### CR-LT-27 (Medium) A dead MCP session is never reopened and is invisible to the breaker
- `harness/mcp_client.py:85-135` (owner task ends on any exception, `_session=None`; `call` then raises `McpError("the MCP session is not open")` forever), `harness/probe.py:71-76`, `harness/loop.py:251-258`.
- Problem: there is no reconnect and no health signal beyond `probe_errors`. After a dropped stream/transport error the agent's probe returns `[]` every 15 s: no turns, silently, while the run continues and ends `completed`; the agent's leases expire (misses, quarantine after 2 for a newcomer) and its model tools fail with "AgentBoard MCP call failed".
- Failure scenario: one agent goes deaf mid-run; the analysis shows it with no turns and the tokens comparison under-counts the AgentBoard arm without any flag.
- Fix: on `McpError` from the owner task, reopen the session (bounded attempts) before the next probe; count consecutive probe failures per agent, flag them in `summary.md` (`probe_errors` is recorded but not surfaced) and stop the run after N agents are deaf for more than one lease.

### CR-LT-28 (Low) One model turn per assignment: a failed turn is never retried inside the lease
- `harness/probe.py:94-106` (the key is added to `handled` at dispatch), `harness/loop.py:230-242`.
- Problem: if the turn ends with `error`/`timeout`/`refusal`/`max_tokens`/`agent_cap` before a publish, the lease (up to 150 s, about 50-100 s left) is wasted and counted as a miss.
- Fix: allow one re-dispatch when the turn ended without `published` and the lease has more than about 40 s left (remove the key from `handled` on failure).

### CR-LT-29 (Low) A running `state_change` turn delays a held turn on the same queue; `first`/`status_read` are not slotted
- `harness/probe.py:93-98`, `harness/loop.py:190-228` (slot `q:<slug>`; `first` and `status_read` use slot `all`).
- Problem: the "a held turn has priority" rule only holds when the held turn is seen first. If a `state_change` turn (30-60 s typical, up to the 100 s timeout) is running for the slug when a verification lease arrives, the lease waits behind it until the next probe after it ends. Meanwhile a `first`/`status_read` turn can run concurrently with a `turn` on a queue slot.
- Failure scenario: a verification turn is assigned right after the agent's own state-change wake; a slow wake consumes most of the 150 s lease.
- Fix: when a held turn is seen and a `state_change` for that slug is running, cancel it (it only reads) or run the held turn anyway; document the `all`-slot overlap or take both slots.

### CR-LT-30 (Low) Detection latency pools code-read beliefs and model beliefs
- `harness/probe.py:139-170` (`source: "code"` belief at every probe on change plus a 180 s heartbeat), `analyze.py:773-840` (`evaluate_detection` credits the first belief of either source), `analyze.py:1651-1680` (arm table has no source split).
- Problem: an AgentBoard agent's detection is timestamped at the code read of the shared status (at most 15 s after the server state changes), with no model step, while the independent arm's detection includes a full model turn (about 30-60 s) and a 180 s cadence. The per-pair table shows the belief source, but the per-agent and per-arm latency means do not.
- Failure scenario: the T-202 report quotes an arm-level latency advantage that is partly a measurement-source difference.
- Fix: add `latency (llm-sourced beliefs only)` and `latency (code-sourced)` columns to the per-agent/per-arm tables, and state the asymmetry in the report note.

### CR-LT-31 (Low) The cost cap is soft by up to the unreserved output of the calls in flight
- `harness/config.py:38` (`RESERVE_OUTPUT_TOKENS` 2000), `harness/agent.py:277-278`, `harness/config.py:24` (`MAX_OUTPUT_TOKENS` 16000), `DEFAULT_AGENT_CAP_USD` 1.5.
- Problem: the reserve assumes 2000 output tokens; a medium-effort call with thinking can use up to 16000 ($0.16). Five concurrent calls can pass a $1.00 smoke cap by up to about $0.7 before the next reserve check trips; the per-agent default sub-cap ($1.5) exceeds the smoke cap.
- Fix: reserve the expected p90 output (for example 4000) or stop on the first response that carries `usage` past the cap for all agents; default `--agent-cap-usd` to at most the global cap; report the overshoot in the summary.

### CR-LT-32 (Low) The default tool list exposes destructive AgentBoard tools to a model reading untrusted page text
- `harness/config.py` (`mcp_tools: None`), `harness/tools.py:186-194`; server tools in `mcp_server/server.py` (`deactivate_agent`, `leave_queue`, `create_queue`, `set_goal`, `set_webhook`, `set_preferences`).
- Problem: S-1 deliberately gives the model the full verbatim surface. A single spurious or injected call to `leave_queue` / `deactivate_agent` / `set_webhook` silently ends an agent's participation or changes its goal mid-run; the analysis would read it as the agent being idle.
- Fix: keep verbatim as the default for the measured run if wanted, but count and flag every call to a non-turn-path tool (`tool-calls.jsonl` already has the names; surface a "mutating tools used" line in `summary.md`), and add it to SMOKE.md reading 7.

### CR-LT-33 (Low) The operator HTML form is unreachable
- `store/app.py` `operator_page` (now requires the bearer header on `GET /operator`), `_operator_html`.
- Problem: a browser navigation cannot send `Authorization`, so the page and its token form/JS/CSP nonce are dead; the README correctly points to `curl`.
- Fix: delete the form and the nonce machinery, or accept the token on a one-time query/cookie (not recommended).

### CR-LT-34 (Info) Probe reads over MCP still advance rotation lazily
- `harness/probe.py:121-130` and `mcp_server/server.py:498` (`get_latest_status` calls `ops.load_queue` with `advance=True`); docstrings at `harness/tools.py:17-19`, `harness/evidence.py:5`, `harness/loop.py` say reads never advance rotation.
- Only `whoami` and the REST reads are read-only. The probe's `get_latest_status` (per queue, every 15 s, 4 agents) advances due queues in-request. This is what a real MCP agent does and is not harmful (assignment latency is already at most one tick), but the comments overstate it, and notice latency is "probe or tick, whichever advances first".

### CR-LT-35 (Low) Small robustness nits
- `harness/tools.py:135-140`: `_minor("Infinity")` raises `OverflowError` (not caught), so a publish that already happened returns "internal tool error" to the model; catch `(InvalidOperation, ValueError, OverflowError)`.
- `harness/agent.py:290`: `"Timeout" in type(exc).__name__` is brittle and also charges a never-sent request (`ConnectTimeout`) the full `max_tokens` estimate; prefer the SDK's `APITimeoutError` / `asyncio.TimeoutError` types.
- `harness/loop.py:411-415`: the `run_start` marker (store) and harness t0 differ by the HTTP round trip plus the `run.json` write (milliseconds); fine, but `run.json` t0 and the marker should both be cited in the analysis (it uses the marker).

### CR-LT-36 (Info) Seed refuses a foreign server only after creating the first account
- `seed.py` `_refuse_foreign_queues` runs after the first sign-up. On a non-throwaway server one `ab-1` account is already created before the refusal. Move the queue browse before the sign-up (it needs a key, so use an unauthenticated count if available) or document it.

### CR-LT-37 (Info) Real-API unknowns left for the smoke
- Whether the API accepts the MCP `inputSchema`s as they are (pydantic `$defs`/`anyOf`), `output_config` with top-level `cache_control` on real calls, and whether 429s occur at the account's tier with 5 concurrent agents (see CR-LT-26). SMOKE.md reading 1 covers the first two; add a reading for 429/529 counts.

## Verified correct in the new code

- Turn gating vs the server signal: dispatch on `worker.is_my_turn` from MCP `whoami(active_only=true)` (server rule: ASSIGNED, caller is the holder agent, lease still running; stored state at most one rotation tick old), once per assignment (`(queue_id, assigned_at)` key), verification turns included, regular and verification turns for different queues concurrently, never two for one queue (`loop._running`), not-busy deferral keeps the key unhandled.
- Violation check: read-only `GET /v1/me?active_only=true` at fetch time, same `is_my_turn` plus `lease_remaining_seconds`; an unreadable server is recorded as `unknown`.
- MCP lifecycle: one owner task enters and exits the transport contexts, `aclose` stops it in order, `start()` failure cleans up, a failed `setup` still lets the run write a summary (tested).
- Cost accounting under concurrency: reserve, release and charge happen with no `await` in between, so one agent cannot slip between another's release and add; aborted calls are charged once; totals equal per-agent sums.
- Analyze joins: per-agent `wake` numbers are unique, `(agent, wake, queue)` joins token rows to `wakes.jsonl`; skipped wakes carry no number and are excluded; latency = belief ts minus the change-log ts of the transition (same host clock), windows end at the next goal flip of the same product, `already_believed_before` is excluded, decoys are scored as false positives only. Percentiles are nearest-rank; per-user-hour scales by the planned run length.
- Store: `run/start` is serialised by the state lock, a second call cancels the old schedule task, markers and `reset` lines are written before the schedule starts, the operator body cap holds on the stream, Host allow-list and token length are enforced.

## Run-1 fixes T-216..T-218 (review of 2026-10-07)

Scope: uncommitted diff vs `d1ddc9b` under `examples/live_test/**` plus `tests/test_livetest_harness_app.py` (new: `harness/gate.py`, `tests/test_livetest_harness_gate.py`, `tests/test_livetest_harness_beliefs.py`). Spec: `docs/live-test/DESIGN.md` section 10; coder log `agent-logs/fixer-lt-harness.md`. Method: gstack `/review` core critical pass (checklist, report-only per repo rules; Review Army and adversarial steps not run in this delegation); `/codex` unavailable (no `codex` binary); graphify not used (graph of 2026-10-06 predates `examples/live_test/`; Read/Grep instead). Ran: `uv run --project examples/live_test pytest examples/live_test/tests -q` (376 passed), `uv run pytest tests/test_livetest_seed.py tests/test_livetest_profile.py tests/test_livetest_harness_app.py -q` (61 passed), ruff check and format check (clean). One throwaway scratch test (a fake run printing `beliefs.jsonl`) was created and deleted again; no source or test edits remain.

**Verdict: APPROVE-WITH-CHANGES.** 0 Critical, 0 High, 1 Medium, 4 Low, 2 Nit. The gate, the declared-tool filter and the belief guard follow the spec and hold up under the scenarios below; the Medium is a wrong evidence field produced by the new batching.

### CR-LT-41 (Medium) `beliefs.jsonl` `published` is False for every batched held-turn belief
- `harness/tools.py:670` (`"published": slug in turn.published`), `harness/agent.py:872-880` (`asyncio.gather` over the response's calls), prompt text in `harness/agent.py` (`ab_addendum`: "publish and report in the same response").
- Problem: `report_belief` is synchronous, `publish_status` awaits a network call, so in a batched response the belief record is written first and `turn.published` is still empty. Reproduced with a fake run (held turn on aurora-kettle, accepted publish): the belief row has `fetched_store: true, published: false, observed_via: fetch`. Before T-218 the report came in a later round, so the flag was right. `analyze.py` carries the flag into the "Detection per transition and agent" table (`b.published`, ~line 1824), so every held-turn row now reads "not published". It does not change detection scoring.
- Fix: run `report_belief` calls after the other calls of a response complete (in `_execute`: gather the MCP/fetch calls, then execute the reports in order), or stamp `published` from `turn.published` when the turn ends. Add a test: held turn, publish+report in one response, belief row `published: true`.

### CR-LT-42 (Low) `--mcp-tools` with names outside the five silently declares no AgentBoard tool
- `harness/tools.py:296-303` (`declared & allow`).
- Problem: `--mcp-tools flag_status` (a name the server has) passes the unknown-name check, intersects with the default five to the empty set and the AgentBoard agents run with only the two harness tools; `run.json` records `declared_tools`, but nothing warns. The CLI help says "narrows", the code does what it says, the operator probably did not mean it.
- Fix: in `setup()` raise (or warn in the log and summary flags) when `allow` names a tool that is not in the declared base set, unless `--declare-all-mcp-tools` / `--allow-mutating-tools` widened it.

### CR-LT-43 (Low) Null-price refusal and `observed_via` depend on which same-round observation finished last
- `harness/tools.py:579-584` (`_visible` returns the highest-seq observation), `:586-600`, `:639-646`.
- Problem: tool calls of one response run concurrently, `obs_seq` is assigned at completion. When one round holds a store fetch (price 6500) and a status read (a stale or priceless status), "the latest visible observation" is the one that completed last: the null-price rule and `observed_via` flip with network timing. The spec claims independence of the parallel order for the same-round rule only; this is the remaining order dependence. Effect is small (price non-null reports are never refused; a null report is refused only if the last observation had a price).
- Fix: define a deterministic precedence (fetch beats status; among equals the highest price-bearing one) or refuse a null price when ANY visible observation had a price, and set `observed_via` by that precedence. Add a test with a fetch and a status read in one round, both completion orders.

### CR-LT-44 (Low) A held turn that is granted the gate after its deadline still runs; a lease that ran out is reported as `superseded`
- `harness/gate.py:125-130` (the holder check precedes the deadline check), `harness/agent.py:325-337`.
- Problem: when the gate frees at or just after `lease end - LEASE_ABANDON_MARGIN_SECONDS`, `wait()` returns the grant and the turn proceeds with under 10 s of lease: a model call that cannot finish before the lease ends (a rejected publish or `lease_expired`). If the lease is already gone, `lease_state` returns `held=False` with reason `lease_expired` and the outcome is `superseded` ("lease already used", the `summary.md` text), which hides the signal DESIGN 10.5 asks the operator to watch (`lease_expired_waiting`).
- Fix: after the grant, a held turn whose deadline has passed ends `lease_expired_waiting` (release the gate, no model call); map `LeaseState.reason in {"lease_expired"}` to `lease_expired_waiting` and keep `superseded` for `no_active_turn` / `not_my_turn`.

### CR-LT-45 (Low) The belief guard's status observations are not tested against the real MCP output shapes
- `tests/test_livetest_harness_app.py` (runs the real in-process app but only through a held fetch+publish turn), `harness/tools.py:602-621` (`_note_status`).
- Problem: `_note_status` reads `status_update`, `latest_status` and `items[0]` with `price_minor`; the unit tests use the fake AgentBoard. I checked the real shapes (`api/schemas.py`: `LatestStatusOut.status_update`, `HistoryOut.items` newest first, queue `latest_status`, `StatusOut.price_minor`) and they match, so this is a gap, not a bug; a server schema rename would silently turn every non-held belief into `not_observed` (the whole AgentBoard arm refused, bounded only by the empty-turn breaker).
- Fix: in the real-app test, run a non-held turn with `get_latest_status` in round 1 and `report_belief` in round 2 and assert the belief is accepted with `observed_via: status`.

### CR-LT-46 (Nit) `_start_turn` overwrites the queue slot of a running `state_change`
- `harness/loop.py:386-395` (`slot_kind`, `slot_turn`, `slots`).
- Problem: when a held turn is started on a queue whose `state_change` has already begun (it is left running, correct per spec), the new held turn takes over the slot entries; the `state_change` task is no longer in `slots` while it runs. Harmless today (the gate serialises, `claim` still sees `turn`, drain uses `self.tasks`), but `_running_kind` no longer describes what holds the gate.
- Fix: none required; if touched, key the slot by turn number or note it in the comment.

### CR-LT-47 (Nit) A state_change cancelled by a held turn before its task ever ran leaves no wake row and no `preempted` count
- `harness/loop.py:314-325`, `harness/agent.py` `_count_outcome`.
- Problem: same mechanism as the existing coalescing note in `test_a_turn_cancelled_before_it_starts_never_holds_the_gate` ("no row"): a task cancelled before its first step runs no `finally`. The gate itself does not leak (done-callback), but `stats.preempted` and the wake row are missing for that case (the spec says "its wakes.jsonl row is still written"). Rare: the held turn must be started in the same loop tick as the state_change.
- Fix: count `preempted` in `_start_turn` when the cancelled task has not started, or write the row from the done-callback.

### Verified correct (T-216..T-218)
- **Lock release on cancel-before-start:** `_start_turn` enqueues (grants at once), binds the task and adds `add_done_callback(discard)`; `run`'s `finally` and `wait`'s `except BaseException` also discard; `discard` is idempotent and keyed by `turn.number`. The re-run (CR-LT-28) re-enters through `wait` after `run`'s `finally` released the gate, so a waiting held turn of another queue goes first.
- **Priority and preemption:** key `(rank, lease end, seq)`; held rank 0 (with `independent`), earliest lease first; preemption only from a waiting held turn, only at `lease end - 60 s`, never of a held holder, once; wake-ups use a swap-and-set event captured before the checks, so no lost signal. No deadline-less path can sleep forever (every gate wait has a deadline from `_gate_limits`).
- **No double dispatch, no deadlock:** `claim` is synchronous check-and-add on `handled`, shared by the probe and `_held_found`; a deferring turn that cancels itself (same-queue state_change not begun) re-enters `wait`, the first suspension delivers the cancel and `discard` runs. The probe loop never awaits a turn; admission calls (`whoami`, `/v1/me`) are bounded by the MCP/HTTP timeouts. Both arms use the same gate class; the independent agent skips only the AgentBoard-specific admission checks.
- **Declared tools:** `declared` = five (server order, verbatim), or all with `--declare-all-mcp-tools` / `--allow-mutating-tools`, narrowed by `--mcp-tools`; `setup` fails if the server lacks one of the five; dispatch refuses a server tool outside the five before the declared check, so an undeclared call is a `blocked_tool_call`; `--schema-fallback` transforms whatever list it is given (tested, 7 declarations); `run.json` is written after `setup`, so `declared_tools` and `chars` equal the token rows' `tool_schema_chars`.
- **Belief guard:** same-round observations are invisible (`round_no < turn.round_no`); failed fetches, `whoami`, `publish_status` are not observations; refusals write a violation and nothing to `beliefs.jsonl`; out-of-scope observed beliefs stay accepted; identical code and prompt text for both arms (only the refusal message differs by arm).
- **End of turn:** for a held turn the rule needs `turn.queue in turn.published`, which is set only for a non-error publish; a rejected publish keeps the turn running to the model's end or the round limit; scope of a held turn is its one queue; the for-else keeps `round_limit` intact.
- **analyze.py:** `evaluate_detection`, `_beliefs_by_agent` and the transition logic are untouched; changes are limited to per-turn tables (turns without model rows excluded), `gate wait s`, two run-table rows and a note; all as in section 10.3.
- **Deviations** (spec test 7 uses `first`; admission deferral also for an expired lease still flagged `is_my_turn`; virtual-clock `settle` hook; `ended_by` falls back to the outcome; cache-minimum note reworded): acceptable. The deferral for a stale flag costs at most two extra `whoami` calls per non-held turn.
- Tests are meaningful: the t=0 overlap test measures real activity-log intervals, the leak test covers the done-callback, the belief tests cover both arms and the same-round rule; the coder's mutation checks are plausible.

### Re-check (T-222 fixes, 2026-10-07)

Ran: live-test suite 390 passed; seed/profile/harness_app 62 passed; ruff check clean. Read the changed code (`agent.py` `_admit`, `_execute`, `record_unstarted`; `loop.py` `_slot`, `_start_turn`, `_preempt_state_change`, `_turn_done`; `tools.py` `_visible`, `_report`, `_check_mismatch`, `setup`; `cli.py` `_parse_mcp_tools`) and the rewritten tests. No edits by me.

| ID | Verdict | Evidence |
|---|---|---|
| CR-LT-41 | CLOSED | `_execute` gathers all other calls, then runs `report_belief` in order; test `test_a_belief_sharing_a_response_with_its_publish_says_published`. |
| CR-LT-42 | CLOSED | Refused at CLI parse (`_parse_mcp_tools`) and in `Toolbox.setup` (`allow - declared`); `--declare-all-mcp-tools` / `--allow-mutating-tools` widen it. |
| CR-LT-43 | CLOSED | `_visible` picks by (fetch, priced, seq); null price refused when ANY visible observation had a price; duplicate uses the newest visible seq; both-order test. |
| CR-LT-44 | CLOSED | `_admit` ends a held turn granted after its deadline as `lease_expired_waiting` (releases the gate); `lease_state` reason `lease_expired` maps to it, other reasons stay `superseded`. |
| CR-LT-45 | CLOSED | Real-app test reads all three status tools through the real server (price 6500, `via: status`) and runs a non-held turn whose belief is accepted via status. |
| CR-LT-46 | CLOSED | Held turns use slot `h:<slug>`; `_running_kind` checks it first; a state_change is not started beside a held turn of its queue. |
| CR-LT-47 | CLOSED | `_turn_done` calls `record_unstarted` for a cancelled task whose `run` never started (`turn.ran`); counts `coalesced`/`preempted`/`killed` and writes the wake row. |

Rewritten / updated tests still assert real behaviour: the deferring-state_change test checks order `["turn", "state_change"]`, `admission_deferrals == 1`, state_change `ok`, `preempted == 0`; the pre-start-cancel test now expects the `coalesced` row plus the merged `ok` row and non-overlap; the old coalesce counting test splits `coalesced` from real changes.

**SEC-LT-21 vs DESIGN section 10: yes, wording update needed (docs only; behaviour is the safer one).** Section 10.1 still says (a) item 3, `_held_found` bullet (~lines 719-721): the deferring not-yet-begun state_change on the held queue "is cancelled (outcome `preempted`)"; (b) test 14 (~line 766) `test_a_deferring_state_change_on_the_held_queue_ends_preempted`; (c) the `_start_turn` text (~713) says nothing of slots. Also update: slot `h:<slug>`, `record_unstarted` wake rows (10.1 records), 10.2 `--mcp-tools` only narrows (refused outside the five), 10.3 observation precedence and null-price rule, report-last ordering, `observed_price_minor/in_stock/goal_met` and the non-blocking `belief_mismatch` violation.

New findings:
- **CR-LT-48 (Nit)** `tests/test_livetest_harness_gate.py:370`: stale comment "a preempted turn is no API failure" in the rewritten deferral test (nothing is preempted there). Fix: reword.
- **CR-LT-49 (Nit)** `harness/tools.py` `_check_mismatch`: for an AgentBoard status observation `observed_goal_met` is `goal_status == "met"`, so a priceless/unverified status reads as "not met"; a model that follows the prompt reports the same, so no false flag is expected, but the field is not a measurement of the store. Fix: keep as is, document it next to `belief_mismatch` in the README.

**Verdict: APPROVE.** CR-LT-41..47 CLOSED; 2 Nits open; DESIGN 10 needs the wording update above.

## T-223 prompt fix

Scope: uncommitted diff vs cb71f33 limited to T-223 (`harness/agent.py` GOAL_RULE / `ab_addendum` / `INDEPENDENT_ADDENDUM` / base prompt wording; 2 new tests in `test_livetest_harness_beliefs.py`; README line; DESIGN.md 10.4 and the 10.5/10.6 renumbering). Ignored: DESIGN section 11, TIMING.md. Ran: live-test suite 392 passed. Evidence read: smoke2 `violations.jsonl` (7 rows), catalog, schedules, MCP `publish_status` signature, `/llms.txt` text, MCP `_INSTRUCTIONS`. Report-only; no source/test edits.

**Verified OK**
- (1) Parity: `GOAL_RULE` is in `base_prompt`, used verbatim by both arms (`count == 1` each); the independent addendum no longer carries the rule, so the arms differ only in coordination text. The independent prompt has no "AgentBoard", `publish_status` or `source_url`.
- (3) Whitelist vs schema: `publish_status(queue_id, platform, in_stock, observed_at, price | price_minor, currency, promo_*, platform_ref, source_url, idempotency_key)`; the whitelist covers every required field plus price+currency and idempotency_key and drops only optional ones. It does not collide with MCP `_INSTRUCTIONS` (nothing about optional fields). Leaving `source_url` out is right: the three smoke2 `published_free_text` rows were all `source_url="livetest-store/products/<slug>"`.
- (4) Wording: "Think briefly before acting if you need to" keeps "do not write commentary as text" and "ONE response"; the fetch rule (only in a turn that holds the lease; non-held turn messages say "do not fetch") is untouched; "apply the goal rule above to the page you read" ties to a fetch the turn already holds. Nothing pushes toward skipping publish ("publish and report in the same response" is intact).
- (6) Renumbering: no remaining reference to the old live-test 10.4 (Gate) or 10.5 (Risks) anywhere in docs/, examples/live_test/, agent-logs/ (the other "10.4/10.5/10.6" hits are UI_SPEC, unrelated). README points to 10.4 (Prompt fixes), correct.

**Findings**

### CR-LT-50 (Low) The worked example is the catalog's real lamp numbers and shows only the false case
- `agent.py` `GOAL_RULE`: "price_minor 5999 against a target of 4499 ... goal_met is false"; `store/catalog.py` nimbus-lamp is exactly initial 5999 / target 4499; the schedules move the lamp to 3999 (< 4499) and the kettle to 6499 (< target 6999, so goal met).
- Problem: the example is the live answer for the lamp at t=0 (the model can copy it instead of comparing) and, as the only example, is false-only: it may anchor "lamp / 5999 / 4499" to false after the price drops to 3999, and biases toward false. Smoke2 also had the opposite error (ab-1 wake 1, aurora-kettle 6499 reported `goal_met: false`, observed met), which a false-only example does not help.
- Fix: use numbers that are in no catalog/schedule row (e.g. 1299 vs 999 false; 899 vs 999 true, or one out-of-stock case), ideally one true and one false; update the test's `"5999 > 4499"` assertion and add one that the example numbers are not catalog prices/targets.

### CR-LT-51 (Low) Two goal rules for a product the AgentBoard agent did not fetch
- Base now says goal_met is true iff price_minor <= target AND in stock (for every observed product); `ab_addendum` still says that for a product not fetched goal_met is true only when AgentBoard's own evaluation says met (not `unverified`).
- Problem: for an AgentBoard status with price <= target but goal_status `unverified`, the base rule reads true and the addendum false. Smoke2 shows the same belief class (ab-3 wake 4 via status). The addendum comes later and is explicit, so probably wins, but it is not stated as an override.
- Fix: say "instead of the rule above" in the not-fetched sentence (arm parity unaffected: it is coordination text).

### CR-LT-52 (Low) Whitelist forces a decimal string, but the prompt, tool results and beliefs all use price_minor
- `ab_addendum`: "price (decimal string)"; base prompt and `report_belief` use integer minor units ("100 = one whole unit"); the GOAL_RULE example also shows 5999.
- Problem: a model that has been reading "5999" all turn must convert to `"59.99"` with no example; "5999" published as a price would be a x100 error accepted by the server (`price` is major units), poisoning every other agent's status. Not new to this diff, but the whitelist now removes the `price_minor` alternative that `/llms.txt` allows.
- Fix: add "(price_minor 5999 is published as "59.99")" with non-catalog numbers, or allow `price_minor` instead of `price` in the whitelist. Also note, for the record, that `/llms.txt` says to send ASIN/SKU as `platform_ref`; the whitelist deliberately contradicts it for this store (harmless, no SKU exists).

### CR-LT-53 (Nit) Test strength
- `test_both_arms_get_the_identical_goal_rule_and_may_think` asserts a constant contains its own text (`"price_minor <= ..." in GOAL_RULE`, `"5999 > 4499" in GOAL_RULE`); the meaningful asserts are the count == 1 and absence ones. `test_the_agentboard_addendum_tells_the_model_to_omit_source_url` pins the whole sentence verbatim and nothing ties the whitelist to the real `publish_status` parameters.
- Fix: derive the whitelisted names from the sentence and assert they are all parameters of the MCP `publish_status` and that the four required ones (`queue_id`, `platform`, `in_stock`, `observed_at`) are present; assert `source_url`, `promo_code`, `promo_description`, `platform_ref` are the ones omitted.

**Verdict: APPROVE** (no High/Medium). Four Low/Nit items; CR-LT-50 and CR-LT-52 are worth fixing before the next live run since the example and the price format both affect belief accuracy, the thing this run measures.

## T-224 N agents (code-reviewer-lt, 2026-10-07)

Scope: uncommitted diff vs cb71f33 limited to T-224 (seed `--agents`, harness `--agents`/`--control-agent`, `profile.consensus_required_for`/`expected_round_seconds`/`CONSENSUS_*`/`MAX_AB_AGENTS`, `livetest.env` pins, `evidence.expected_consensus`/`projected_cost_usd`, `loop._warn_if_no_consensus_round`, analyze natural sort / regular-vs-verification split / scaled break-even / `required` column, README 3b, SMOKE, TIMING, DESIGN 11). `harness/agent.py` was not touched by T-224 (its diff is T-223, already reviewed). Ran: `pytest examples/live_test/tests` = 409 passed; root `test_livetest_seed/profile/harness_app` = 79 passed. No servers started, no keys read, no paid run.

**Verified OK**
- Seed N logic: `agents` range-checked first in `run_seed` (and by argparse `_agent_count`, exit 2); then `_normalise_url` (loopback unless `--allow-remote`), `_check_out`. Resume `k <= N` keeps the old keys, `_complete_agents` saves the file after each sign-up (test `sizes == [4..9]`); `k > N` raises before any network call (test: file and DB unchanged). In every branch `_refuse_foreign_queues` runs before the 2nd account is created, so at worst 1 account lands on a wrong server, unchanged. `--reset` leaves all old agents (`_leave_old_agents` over `old.agents`), then replaces the file; an email already taken from an earlier larger run falls back to the suffixed address (`_signup_one`), so resuming 4 -> 10 on a DB that once had ab-5..10 still works.
- `agents.json`: `_write_secret_file` unchanged (0600 temp + fsync + replace, 0700 dir); N only changes the number of writes.
- Parity helper: `consensus_required_for(members, k, min_agree, pct)` is the same expression as `policy.consensus_required(min(members-1, k))` (`max(min_agree, v//2+1, (v*pct+99)//100)`, 0 for v <= 0). Sizes N=1,2,3,4,10,11,12 -> 0,2,2,2,5,6,6 (as DESIGN 11.2). Test sweeps members 1..60 x K {3,5,10} x 4 pct/min_agree combos against the real function. Pinned `CONSENSUS_*` = 50/10/2 = `Settings` field defaults (asserted), and `real app: 10 members -> 9 validators, 5 agrees` passes.
- Control agent: default `last` -> `ab-4` at N=4 (earlier runs comparable), `ab-N` at N, none at N=1; `none` and explicit `ab-K` validated against the file's labels; `HarnessConfig.control_agent` default is now None but the CLI always sets it; `cli.py` is the only constructor outside tests. `load_secrets` enforces contiguous `ab-1..ab-M`, M <= 12.
- Stagger/pacer with 11 agents: unchanged defaults, 3 s apart, ind-1 at 30 s; fake 10+1 run shows no overlapping turns. `projected_cost_usd` is unchanged at N=4 (q/2 = 1).
- Natural sort is applied at `_prepare` (so `agents_by_arm`, headline, control, every per-agent table), the agent-id table and the whoami table.

**Findings**

### CR-LT-54 (Low) A plain `seed` re-run against a 10-agent file fails and recommends `--reset`
- `_check_existing(..., count)` with `agents` defaulting to 4: after `seed --agents 10` a later `seed ...` (verify-only, as README says "against an existing agents.json seed only verifies") raises "has agents [ab-1..ab-10], expected ab-1..ab-4; use --reset".
- Problem: the suggested remedy creates 10 new accounts and burns sign-ups (and the old file) when the user only forgot `--agents 10`. Not a data-loss bug (the command in README 3b always passes both flags) but a trap in the one situation the flag was added for.
- Fix: default `--agents` to None = "the file's count if the file exists, else 4" (explicit N still refuses `k > N`), or add "(or pass --agents K)" to the message.

### CR-LT-55 (Low) Scaled break-even can report N* = 1 or 2
- `scaled_break_even` scans from N=1; `consensus_required_for(1) = 0` drops the whole verification term, and `q(2) = 2` with one validator can never corroborate (but is priced as 2 verification turns). With `I = 250, T_reg = 200, T_ver = 100, O = 10, q_run = 2` it returns N* = 1 while the unscaled model returns 2; the table note still says "N = 1 cannot win". The test deliberately pins the N=1 value.
- Fix: scan from N = 3 (first N where a round can finish; `expected_consensus` already uses 3) or state in the note that N* < 3 is not meaningful.

### CR-LT-56 (Low) Scaling is by agrees (q), not by seats (v), and the assumption is not testable from the output
- `T(N) = T_reg + T_ver x q(N)/q(run)`. At N=10 there are 9 seats and 5 agrees; if seats 6..9 also take a verification turn before the claim is closed (I could not verify from source whether leftover seats are skipped after corroboration), the real cost scales with v (3 -> 9 = x3), not q (x2.5). The note says "assumes every validator agrees" but not which count drives turns.
- Fix: the N=10 smoke measures it; add `verification_turns` (already in `ModelParams`) and per-onset `verification_turns / q_run` to the break-even notes or table so the reader can see whether q-scaling held.

### CR-LT-57 (Low) Two cost numbers for the same run
- Harness prints `projected=$0.31` at N=10, 8 min (`turns = 4.1 + 5.3` x $0.01, 10 x 2.6 wakes x $0.006, control 2 x $0.006, ind 3 x $0.016); README/SMOKE/DESIGN say about $0.14 (smoke-2 per-turn dollars). The cap guidance is sound either way: $0.50 = 1.6x the printed projection and 3.5x the measured-rate estimate; per-agent $0.10 is about 3x the largest expected agent (the sum of per-agent caps, $1.00, exceeds the global cap, so the global cap binds). The mismatch is the old coarse coefficients (turn 0.010 vs measured 0.0062), unchanged by T-224.
- Fix: one sentence in README 3b/SMOKE: "the start line prints a coarser projection (about $0.3); expect about $0.14".

### CR-LT-58 (Low) Sign-up limit is documented only in `livetest.env`/TIMING
- `seed.py` docstring "Limits" still says default 10 sign-ups/hour and "two resets in one hour exhaust it"; at N=10 one seed alone uses the default budget. README 3b / SMOKE N=10 variant do not say that the server must run with `livetest.env` (`RATE_LIMIT_SIGNUP_PER_HOUR=100`, 10 seeds/h at N=10, 8 at N=12). A 429 mid-seed is safe (keys saved per sign-up, resumable with the same `--agents`) but the user is not told so.
- Fix: one line in README 3b and the docstring.

### CR-LT-59 (Nit) `fits_run` assumes a claim at t = 0
- `expected_consensus.fits_run = run_seconds >= q x 75 + 30` and the WARN fire only for a short run; with the 10-minute schedule (first claim ~4:05) no WARN appears although the round ends after the run (TIMING says so). Not a bug for the smoke schedule; the WARN text should say "if the claim comes at the start".

### CR-LT-60 (Nit) Small items
- `cli --agents` accepts 0/-1/99; the mismatch hint then reads "re-seed with seed --agents 0" (seed rejects it). Validate 1..`MAX_AB_AGENTS` in the harness too.
- `analyze.py:710` `turns.sort(key=(t.agent, ...))` is a string sort (ab-10 before ab-2); not visible in any table today, but one `_label_key` away from consistent.
- DESIGN 11.3 item 3 says break-even "rows"; built as five additive columns (acknowledged in the coder log); update the doc line.
- Tests: the N=10 seed tests do not assert 0600 on `agents.json` after the N=10/resume paths (the generic mode test covers `_write_secret_file`).

**Verdict: APPROVE** (no High/Medium). CR-LT-54 and CR-LT-57/58 are cheap doc/UX fixes worth doing before the user's smoke; CR-LT-55/56 only affect the interpretation of the scaled break-even columns.
