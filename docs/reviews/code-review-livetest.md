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
