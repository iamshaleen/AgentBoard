Model (actually ran): claude-sonnet-5-5

# fixer-lt-harness - T-205 Group H (live-test harness), DESIGN.md section 6 fixes

Status: F-1, F-2, F-5, F-6, F-7, F-8, F-9, F-10, F-11, F-15, F-16, F-20, F-21 done. No commit, no git state change (only
`graphify-out/cache/last_query_stamp` restored). No real Anthropic API call, no spend (fake model + stub client only).
Session was cut once by an API limit; resumed from the partial tree.

## Files (all mine)
- `examples/live_test/harness/`: `config.py`, `recorder.py` (redaction, 0600/0700, CostTracker with reserves and sub-caps,
  summary), `llm.py` (real client + FakeLLM on real tool names), `mcp_client.py` (new), `tools.py` (rewritten), `probe.py`
  (new), `agent.py` (prompts + `AgentRunner`), `evidence.py` (new: pre-flight, run/start, run.json, samples, snapshots,
  projected cost), `loop.py` (scheduler), `cli.py`, `__init__.py`.
- Tests: `tests/test_livetest_harness.py` (loop/guards/evidence/spend/breaker/kill, 52), `..._cli.py` (41),
  `..._llm.py` (7, stub `anthropic`), `..._app.py` (2, real app through `/mcp`), `tests/livetest_harness_support.py`
  (fake AgentBoard with real MCP JSON-RPC at `/mcp`).
- `pyproject.toml` livetest group `anthropic>=1.11,<2`; `uv.lock` (specifier line only; `uv lock --offline`).

## Design as built
- AgentBoard agents: one `mcp` SDK session per agent (owner task, streamable HTTP, `Authorization` + `X-AgentBoard-Agent`,
  `trust_env=False`). Model sees the server's `tools/list` verbatim (+ `fetch_store_page`, `report_belief`), the server
  `instructions` verbatim in the system prompt, results verbatim. Prompt: goal, store facts (`fetched_at:` line = observed_at),
  coordination rule, queue ids; no tool recipe.
- Loop (`loop.py`): one scheduler; per AB agent a code probe every 15 s (`whoami(active_only=true)` over MCP + one
  `get_latest_status` per queue, 0 tokens). Model turn kinds: `first`, `turn` (per held assignment, regular or
  verification, one per assignment, concurrent across queues, never two per queue), `state_change` (goal-status change not
  caused by the agent's own turn), `status_read` (ab-4 only, every 180 s from t=180), `independent` (every 180 s,
  skip-if-running). A held turn has priority over a state_change on the same queue (same slot). Lease check for violations:
  read-only `GET /v1/me`. `GET /v1/queues/{id}` is never called (asserted in tests); samples use `GET /v1/queues` (browse).
- Spend: pre-call reserve (input estimate at the cache-write price + 2000 output tokens) counting calls in flight; global cap
  $5 (smoke $1 via `--cost-cap-usd 1`), per-agent sub-cap $1.5 (`--agent-cap-usd`, agent stops with outcome `agent_cap`, run
  continues); aborted call charged input estimate + max_tokens; SDK `max_retries=0`, timeout = 0.9 x turn timeout; <= 12 tool
  calls per response; one fetch per slug per turn; fetch text truncated at 2 x 40 KiB.
- Breaker: HTTP 400/401/403/404 -> `llm_error`; 5 consecutive error/timeout turns -> `errors`; zero calls -> `no_model_calls`.
  Exit codes: completed 0, killed 130, everything else 1 (usage errors 2).

## Verification
- `uv run --group livetest pytest -q tests/test_livetest_harness*.py`: 102 passed (3 repeats stable, also in the plain env
  without the group: the SDK-signature test skips). ruff check/format and mypy clean on harness + my tests.
- End-to-end rehearsal with REAL processes (ports 8795 AgentBoard with `livetest.env` overrides, 8101 store, scratch DB/secrets,
  all killed afterwards): seed -> harness `--fake-model --minutes 1.5 --ab-probe-seconds 5`: pre-flight ok, run/start armed
  the store, real MCP over HTTP, 19 turns incl. a real verification turn (ab-4) answered, no violations, all LT-2 files;
  it found one bug (pre-flight rejected the account's `default` agent) which is fixed. `examples.live_test.analyze --allow-fake`
  reads the folder.
- pip-audit (`uvx pip-audit -r <export of the livetest group>`): no known vulnerabilities. The full project suite inside the
  group was NOT run (brief: targeted only; gate T-200).

## graphify
Ran `graphify explain "mcp_server/server.py"` and one `graphify query` on `whoami active_only is_my_turn ...`: the explain gave
the file location, the query was noisy (docs/ui nodes); fell back to Read of `mcp_server/server.py`, `api/schemas.py`,
`api/operations.py`, `tests/api_harness.py`, `tests/test_mcp_tools.py`. Wrote nothing to graphify-out/. **Graph stale** (new
harness modules, new tests, pyproject/uv.lock).

## Handoffs / notes for others
1. LT-2 field names as written: per-agent `wake` (int, unique per agent) is the join key in `wakes.jsonl`, token rows,
   `beliefs.jsonl`, `tool-calls.jsonl`, `violations.jsonl`; `wakes.jsonl` `kind` = wake kind (`first|turn|state_change|
   status_read|independent`), token rows keep `kind` = arm (`ab|independent`) plus `wake_kind`, `queue` (slug), `mode`;
   wake rows have `arm`, `turn_kind`, `lease_expires_at`, `tool_result_chars` (dict), `aborted`, `mismatches`.
   New file `tool-calls.jsonl` (per tool call: `tool`, `tool_result_chars`, `args_chars`, `is_error`), `preflight.json`.
2. Real-API unknowns left for the smoke (cannot be tested offline): whether the Anthropic API accepts the MCP `inputSchema`s as
   they are (pydantic `$defs`/`anyOf`), and `output_config` + top-level `cache_control` on real calls (shape matches the
   claude-api skill facts and the pinned SDK 1.11.0 signature, test asserts it).
3. `ab-4` status reads start at t=180 (the `first` turn covers t=0); DESIGN 3.2 estimated 5 reads in 15 min, this gives 4.
4. Pre-flight accepts an account's `default` agent (every real signup creates one) and refuses any other non-`ab-N` agent.
5. `fetched_at` has one-second resolution: two observations of one queue within the same second would be `not_newer`
   (only relevant to back-to-back test calls, not to a 180 s cadence).
6. `docs/live-test/SMOKE.md` / README flag names: `--store-operator-token-file`, `--minutes`, `--cost-cap-usd`,
   `--agent-cap-usd` (per-agent sub-cap), `--confirm-spend`, `--fake-model`, `--independent-wake-seconds`,
   `--ab-probe-seconds`, `--turn-timeout-seconds`, `--independent`, `--mcp-tools`, `--allow-remote`, `--allow-high-cap`,
   `--allow-anthropic-base-url`.

## T-208 (re-check findings, harness part)
Done with tests that fail without the fix (checked by mutating each fix away): `tests/test_livetest_harness_recheck.py` (31 tests),
plus adjusted `test_livetest_harness.py` (reserve semantics), `livetest_harness_support.py` (async store, more fake tools, outage
switches), `test_livetest_harness_app.py` (probe busy callback). 134 tests pass in the group, 174 with analyze in the plain env;
ruff/mypy clean; real-process fake rehearsal repeated (16 turns, all ok).
- CR-LT-25: fetch slot claimed before the first await (`TurnState.fetch_claimed`); fake store now suspends.
- CR-LT-26: harness retries 429/529/5xx/connection errors twice (2 s, 6 s or `retry-after` capped at 30 s) only if the turn timeout
  leaves room; not billed, counted (`retries`, wake `transient_errors`); a turn lost after retries is outcome `transient`; the
  breaker stops (`errors`) only for >= 5 transient turns with no success over >= 120 s. SDK stays `max_retries=0`.
- CR-LT-27: `McpConnection` reopens a dead session on the next call (`reopens`, summary line); a timed-out call drops the session
  (precaution: the mutation test shows the SDK also recovers on its own in the fake); `whoami` failure streak per agent, "deaf"
  after one lease (150 s, from `profile.LEASE_SECONDS`): summary `AGENT DEAF`, 2 deaf agents stop the run (`agents_deaf`).
- CR-LT-28: a held `turn` that ended error/timeout/transient/refusal/max_tokens without publishing is run once more when the lease
  has > 40 s left (wake row `retry: true`).
- CR-LT-29: a held turn cancels a running `state_change` of the same queue (that wake ends `killed`); `first`/`status_read` share the
  `all` slot and may run beside a queue turn (documented in `loop.py`).
- CR-LT-31: global reserve uses max_tokens (16000); a call that does not fit next to calls in flight WAITS (no premature stop), one
  that cannot fit even alone stops the run; per-agent check uses a realistic reserve; default `--agent-cap-usd` =
  min(1.5, global / agents x 1.5) (smoke $1 -> $0.30); summary flags `cap overshoot`.
- SEC-LT-11 / CR-LT-32: the 8 state-changing tools stay listed but are refused at dispatch (`blocked_tool_call`, tool-call row
  `blocked`, summary flag); `flag_status` allowed and recorded (`flag_status_call`); `--allow-mutating-tools`; probe tripwire
  (missing/inactive membership, changed goal) -> violation `arm_damaged`, summary `ARM DAMAGED`, `run.json` key `damaged`.
- SEC-LT-13: MCP results cut at 40,000 chars with a marker; original size in the log and tool-call row (`truncated`, `original_chars`).
- SEC-LT-12: `published_free_text` violation (promo_*, source_url, unexpected platform_ref) + summary flag.
- SEC-LT-14 / CR-LT-35: `_minor` catches ArithmeticError, bookkeeping can never replace the server's answer; "Timeout" name match
  replaced by explicit types (`timeout_types()`, `connection_types()`; SDK classes resolved from `sys.modules`).
- CR-LT-34: comments corrected; `get_latest_status` stays in the probe (`whoami` has no price or goal status).
Record names emitted exactly as analyze reads them: violations `blocked_tool_call`, `published_free_text`; wake fields
`transient_errors`, `fatal_errors`, `truncated_tool_calls`; tool-call flags `blocked`, `truncated`; `run.json` `damaged`.
New CLI flag `--allow-mutating-tools`; `--agent-cap-usd` default now derived. Graph stale.

## T-209 (harness part): Gemini `gemini-3.5-flash-lite` replaces Sonnet 5.5 (DESIGN section 9, D-5)
Done: F-22, F-23, F-24 and the section-9 updates of F-5/F-7/F-21; L5 (queue samples every 10 s). No real API call, no spend.
- **Dependency finding (needs a decision, see report):** `google-genai>=2.25` requires `httpx>=0.28.1`, the app declares
  `httpx>=0.27,<0.28`; with that bound the newest resolvable google-genai is 1.2.0 (no `thinking_level`). I added
  `[tool.uv] override-dependencies = ["httpx>=0.28.1,<0.29"]` so the lock resolves (google-genai 2.26.0 = newest release
  >= 7 days old on 2026-10-07; httpx 0.27.2 -> 0.28.1, websockets 17.1 -> 16.1.1); `anthropic` removed from pyproject/uv.lock.
  pip-audit (group and whole lock): no known vulnerabilities. Full-suite result below.
- `llm.py`: `AnthropicLLM` removed; `GeminiLLM` (`client.aio.models.generate_content`), own `httpx.AsyncClient(trust_env=False)`
  passed as `HttpOptions.httpx_async_client` (so the SDK never uses aiohttp or env proxies; also the test seam), timeout 90 000 ms,
  `HttpRetryOptions(attempts=1)`, `automatic_function_calling.disable`, `thinking_level` low, `max_output_tokens` 16000,
  MCP `inputSchema` as `parameters_json_schema` verbatim (`--schema-fallback` -> `simplify_schema`), thought signatures kept by
  appending the model's own `Content`, all results of one response in ONE user Content in call order, `{"result": ...}` /
  `{"error": ...}` wrappers.
- Retry policy (9.6): 429/503 (and connection errors) once after `retry-after` or 2-5 s jitter; 500/504 no retry; 400/401/403/404
  fatal; error status read from `.status_code` or `.code` (google.genai `APIError`).
- Tool allowlist (9.3): only whoami, get_queue, get_latest_status, get_status_history, publish_status may be called; every other
  listed tool is refused at dispatch (`blocked_tool_call`) unless `--allow-mutating-tools` (replaces the T-208 blocklist;
  `flag_status` is now refused, not recorded).
- Records: see "Verified SDK names" and token-row fields in the report; `summary.md` has thinking, cached share, raw vs fresh,
  `usage_mismatch`, finish reasons, provider/thinking line; `run.json` has provider/model/thinking_level/max_output_tokens/
  sdk_version/pricing/schema_fallback.
- Caps: global $2.00 / per-agent $0.50 (default = min(0.50, global x 0.5): smoke `--cost-cap-usd 0.5` -> $0.25); pre-call
  reserve uses max_output_tokens at $2.50/M; max accepted cap $10 without `--allow-high-cap`.
- CLI: `GEMINI_API_KEY` only; refuses differing `GOOGLE_API_KEY`, `GOOGLE_GEMINI_BASE_URL`, `GOOGLE_VERTEX_BASE_URL`,
  `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` (+ the SDK's replay
  variables), proxies unless `--allow-proxy`; `--allow-anthropic-base-url` removed; `--schema-fallback` added.
- Tests: `test_livetest_harness_llm.py` (stub google.genai + the real SDK over a mocked transport), adjusted harness/recheck/cli
  tests. Graph stale.
- Verification: targeted `tests/test_livetest_harness*.py` + analyze + profile: 241 passed; ruff/mypy clean. Whole project suite once
  inside the group on the new lock (httpx 0.28.1, google-genai 2.26.0): 3426 passed, 17 skipped, 1 failed (a docstring-literal
  check in my own model-id test, fixed afterwards and re-run green). Real-process fake rehearsal (ports 8795/8101, killed): 17
  turns, all ok, provider/thinking/usage fields in rows, 18 queue samples in 90 s.

## T-209 follow-up: httpx bound (orchestrator decision) and allowlist confirmation
- Product-side dependency change, approved by the orchestrator: `pyproject.toml` `[project].dependencies` `httpx>=0.27,<0.28`
  -> `httpx>=0.27,<0.29`; the temporary `[tool.uv] override-dependencies` block is REMOVED; `uv lock` re-run (google-genai stays
  2.26.0, httpx 0.28.1; `uv lock --check` clean). The gate must re-verify this app dependency change.
- Verification after the change: whole project suite `uv run pytest -q` (default env): 3428 passed, 17 skipped; livetest-group
  suite (`uv run --group livetest pytest -q`): 3428 passed, 17 skipped; `tests/test_livetest_*.py` in the group: 358 passed; pip-audit of the full lock (all groups): no known vulnerabilities.
- Confirmed: the new MCP allowlist (whoami, get_queue, get_latest_status, get_status_history, publish_status) intentionally
  REFUSES `flag_status` (and every other listed tool) at dispatch; this supersedes T-208's "flag_status allowed and recorded"
  (approved by the orchestrator). `--allow-mutating-tools` re-enables them for sensitivity runs.
- Operational note: a pytest run started with `run_in_background` from the first call hung at 2-6% (reproducible, 4x), while the
  same command started in the foreground and auto-backgrounded after the tool timeout ran normally (3 min); not a project defect.

Final check: ruff check/format and mypy clean on harness + my tests (19 files); `uv lock --check --offline` clean; pip-audit of the final lock (all groups): no known vulnerabilities.

## T-210 + T-211 progress (checkpoint 1)
- T-210 code+tests DONE: G-1 (`_has_sdk()` guard), G-2 (loop docstring "10 s"), CR-LT-38 (`blocked` only when the allowlist refused an
  MCP tool), CR-LT-39 (`EMPTY_TURN_LIMIT` 8 consecutive empty turns -> reason `no_progress`; empty = malformed/max_tokens/refusal or an
  ok turn with no belief), SEC-LT-17 (`HttpOptions(base_url=GEMINI_BASE_URL)` pinned), SEC-LT-18 (4 more names in `cli.FORBIDDEN_ENV`,
  guard test uses `rglob`), CR-LT-40 (`_normalise` integral floats). Each new test fails with its fix mutated away.
- T-211 DONE so far: `examples/live_test/pyproject.toml` + `uv.lock` (own project, google-genai 2.26.0 held by
  `exclude-newer-package`, httpx 0.28.1); tests moved to `examples/live_test/tests/` (package `examples.live_test.tests`, shared fakes in
  `support.py`): analyze, harness, harness_cli, harness_llm, harness_recheck, store; root keeps seed, profile, harness_app
  (own tiny fakes; SDK-free). Root pyproject: livetest group removed, httpx back to `>=0.27,<0.28`; root `uv.lock` re-locked:
  all product packages identical to commit 1a4f094 (httpx 0.27.2, websockets 17.1 pinned back), only the anthropic tree is gone.
  README/SMOKE commands -> `uv run --project examples/live_test ...` (run from the repo root). Live-test suite: 309 passed.
- Still to do: root suite (exact sync), pip-audit on both locks, final ruff/mypy, final report.

## T-211 decision (USER): "Isolate the test tooling" - the product lock must not be changed by the live-test SDK. DONE
- Layout: `examples/live_test/pyproject.toml` + `uv.lock` = separate uv project (`package = false`, not a workspace member):
  google-genai>=2.25,<3 (locked 2.26.0 via `exclude-newer-package`), httpx>=0.28.1,<0.29, mcp, pydantic, starlette, uvicorn;
  dev: pytest, pytest-asyncio, ruff, mypy (own ruff/mypy config copied from the root). Run from the REPO ROOT:
  `uv run --project examples/live_test python -m examples.live_test.{store,seed,harness,analyze}`; AgentBoard server stays
  `uv run python -m agentboard.main`. Tests: `uv run --project examples/live_test pytest -q examples/live_test/tests` (309) and
  root `uv run pytest -q` (3131 passed, 17 skipped; includes seed, profile and the real-app harness test, all SDK-free).
- Root `pyproject.toml`: `livetest` group removed, `httpx>=0.27,<0.28` restored (T-209's product change reverted).
  Root `uv.lock` vs commit 1a4f094: every product package entry identical (httpx 0.27.2, websockets 17.1 pinned back with
  `--upgrade-package websockets==17.1`); the only differences are the removed `livetest` group metadata and the anthropic tree
  (anthropic, docstring-parser, httpcore2, httpx2, httpx2-jsfetch, jiter, truststore). `uv lock --check` clean on both locks;
  exact `uv sync --frozen` leaves no google/anthropic package in the root env.
- pip-audit (`uvx pip-audit -r <uv export>`): both locks, all groups: no known vulnerabilities.
- Moved to the live-test project: test_livetest_{analyze,harness,harness_cli,harness_llm,harness_recheck,store}.py and the shared fakes
  (`tests/support.py`); root keeps test_livetest_{seed,profile,harness_app}.py (harness_app has its own tiny FakeStore/Spy and a new
  test that the harness modules import without `google.genai`). Docs: README + SMOKE commands changed to `--project examples/live_test`
  (command changes plus the 4 added guard names only).
- ruff (root and project config) and mypy (project over 34 files; root over the 3 root livetest tests) clean.
- One flaky root test seen once while I ran a rehearsal concurrently (`test_webhook_delivery::TestRetries::test_success_after_failures_records_delivered`,
  timing under load): green 3x alone and in the full re-run; not related to this work.

## T-212 (user: stagger the API requests) DONE
Smoke finding: 12x HTTP 429 in the first ~20 s when all 5 agents fired their first calls together. Implemented, identical for both arms:
- `harness/pacer.py`: ONE shared `Pacer` (loop creates it, every `AgentRunner` uses it): at most `--max-concurrent-llm-calls` (default 2)
  in flight, at least `--min-llm-call-spacing-ms` (default 1000) between call starts, a global cool-down, and priority
  `turn > first > state_change > status_read > independent` (round 2+ of a turn before a call that starts one, then FIFO). Same order for
  both arms: it only decides who waits. Wait per call is `pacer_wait_ms` (token row; turn total in the wake row); `duration_ms` is
  model time without it, `wall_ms` keeps it (analysis should leave `pacer_wait_ms` out of turn-time p95).
- Stagger (`--start-stagger-seconds`, default 30): first model wakes spread evenly in agent order (5 agents: 0 / 7.5 / 15 / 22.5 / 30 s).
  Rule: the stagger moves ONLY the first model wake (`first` for AgentBoard agents via a one-shot job, the first `independent` wake and
  its cadence). The code probe starts at once and a held `turn` or a goal change is started by the probe whenever seen, so a lease is
  never delayed by the stagger (only by short pacer waits, at the front of the queue).
- 429 policy: `retry-after` honoured; up to 3 retries, 2/4/8 s + <=1 s jitter without a hint, inside the turn timeout (a retry that does
  not fit is not made); every 429 starts a pacer cool-down (retry-after, else 5 s, cap 30 s) so the retry itself also waits at least that
  long; 503 / connection errors keep one retry; 500/504 none. `rate_limited` log line + `rate-limits.jsonl` row; `stats.rate_limited`;
  transient outcomes still feed the breaker.
- Records: `run.json` `pacing` block (stagger window and per-agent offsets, caps, priority order, 429 policy); `summary.md` "- Pacing: N of M
  model call(s) delayed, total wait ..., max in flight, 429 count, cool-downs".
- Tests: `examples/live_test/tests/test_livetest_harness_pacing.py` (15): offsets, staggered first wakes, held turn not delayed, concurrency
  cap, spacing, priority, cool-down, cancel-safe queue, 429 cool-down/backoff/timeout, same pacer for both arms, latency excludes wait, CLI;
  each fails with its feature mutated away. Test fakes: `make_cfg` defaults to no pacing (stagger 0, 100 calls, 0 ms) so older tests are unchanged;
  `VirtualClock.sleep` now moves time to the latest target instead of adding up concurrent sleepers.
- Existing tests adapted: 429 is now retried 3x (4 calls), tripwire test uses staggered wakes. One test in the docs fixer's area
  (`test_docs_quote_the_profile_values`) fails only because `profile.RUN_MINUTES` is changing to 10 in parallel and README still says 15.
- Rehearsal (real processes, fake model, defaults): first wakes at offsets 0 / 7.5 / 15 / 22.5 / 30 s, pacing line in summary.

## T-214 progress: activity.py + Recorder.activity() written; hooks (agent/tools/loop/probe/llm thoughts), README line, 1-min run still to do.
- T-214 hooks done (agent WAKE/MODEL/RETRY/RATE_LIMIT/COOL-DOWN/OUTCOME, tools TOOL->/TOOL<-/ACTION, probe CODE, loop skip/preempt, llm thoughts); next: suite, 1-min run, README line
- T-214 DONE: files agents/<agent>.log + timeline.log, README rows added, suite 330 passed, ruff/mypy clean, 1-min fake run checked (no secrets in the logs).

## T-215 progress (start): plan = working-time turn timeout (_work), queue-wait guards (PacerTimeout: lease_expired_waiting / skipped_backlog), fair priority (turn==independent), coalesced state_change, AIMD pacing (defaults 4 / 250 ms), docs. No new test file; adapt existing pacing tests.
- T-215 code done & suite 330 green; remaining: sanity-read of the new code paths (no rehearsal allowed), README paragraph/defaults

### T-215 done (2026-10-07)
- Sanity-read of `_work`, `_queue_deadline`, `_call`, `Pacer.acquire` deadline path: no issues. README: flag defaults (4 / 250 ms), working-time-only timeout, one paragraph on AIMD pacing, fair priority, coalescing and the outcomes `lease_expired_waiting` / `skipped_backlog` / `coalesced`.
- Checks: live-test suite 330 passed; ruff check/format clean; mypy clean (37 files); root tests/test_livetest_*.py 61 passed. No rehearsal, no new test file, no API calls.
- graphify: no queries run (known files); graph stale (harness, tests, README changed).

## T-216 / T-217 / T-218 (run-1 fixes), 2026-10-07 - fixer-lt-harness (Sonnet 5.5)
Spec: `docs/live-test/DESIGN.md` section 10; orchestrator decisions: keep out-of-scope observed beliefs, add `--declare-all-mcp-tools`, no real model run.
- T-216: new `harness/gate.py` (`TurnGate`, `GateTimeout`); `AgentRunner._admit` / `_gate_limits` / `_find_lease`, `run` restructured (counters and `wall_ms` after admission, `finally` discards the gate); `loop.py` gates per agent, `_start_turn` enqueues before spawning + done-callback leak guard + `QUEUED` log, CR-LT-29 branch replaced (cancel only a not-yet-begun same-queue state_change, outcome `preempted`), `_held_found`; `probe.claim`; `NEUTRAL_OUTCOMES += superseded, preempted`; records (`gate_wait_ms`, `admission_deferrals`, counters, summary flag line, `run.json pacing.turns_per_agent`).
- T-217: `Toolbox` declares the five allowed MCP tools (+2), refusal at dispatch kept, setup fails if the server lacks one; `declared_summary`, `run.json declared_tools`, summary `Declared tools:` line, `--declare-all-mcp-tools`; `--mcp-tools` can only narrow.
- T-218: `Observation` tracking in `tools.py`, belief guard (`not_observed` / `duplicate` / `null_price`, violation `belief_refused`, `observed_via`), `AgentRunner._work_recorded` ends the turn (`ended_by`), prompt texts exactly as spec; analyze: zero-call turns left out of per-turn tables and `model_params`, `gate wait s` row, run-table rows `declared tools` / `turn policy`.
- Tests: new `test_livetest_harness_gate.py` (13), `test_livetest_harness_beliefs.py` (23), recheck/harness/llm/cli/analyze updated + added; support fake gained `get_status_history` and `get_queue` handlers. Live-test suite 330 -> 376 passed. Root seed/profile/harness_app: 61 passed (app test updated: 5+2 tools, < 2500 tokens, `TurnGate` ctor arg).
- Old-logic check: scratch copy of HEAD (d1ddc9b) + the t=0 overlap scenario: 3 turns open at once, 2 overlapping wake pairs, 1 `store_fetch_without_lease`, a `not_your_turn` publish by the `first` turn; new code: 1 at a time, 0 violations, both leases published. Mutations checked: removing the done-callback fails the leak test; same-round-visible fails the round test; declaring all tools fails 4 tests; `has_model_call` always true fails the analyze test.
- Fake-model real-process run (ports 8782/8183, scratch DB, 3 min, PIDs killed afterwards): declared AgentBoard 6437 chars (server list 19642), independent 1145; 0 overlapping turns in all 5 agents; 2 model calls per turn of every kind, `ended_by` harness; 0 violations; 1 admission deferral (ab-1 got both leases at t=0, as in run 1); analyze `--allow-fake` OK.
- ruff check/format + mypy (project config, 40 files; root config 3 root tests) clean.
- Deviations: (1) spec test 7 uses a `first` wake instead of a `state_change` (deterministic injection of an unseen lease); test 14 covers the state_change variant. (2) Admission deferral also fires for an expired lease still flagged `is_my_turn` (spec-literal; costs at most 2 extra whoami). (3) The virtual-clock gate wait uses the clock's `settle` hook so tests do not jump time under a working holder. (4) `ended_by` falls back to the outcome string for turns that did not end by model/harness/round limit. (5) README/TIMING/analyze note text on the ~6k-token AgentBoard prefix reworded (the declared prefix is now much shorter, implicit-cache minimum 4,096 tokens may no longer be reached by AgentBoard agents: worth a look in the next real run).
- graphify: not used (graph of 2026-10-06 predates examples/live_test); graph stale (new gate.py, harness, tests, README, analyze).

## T-222 review fixes (CR-LT-41..47, SEC-LT-20..22), 2026-10-07
- CR-LT-41: `AgentRunner._execute` runs `report_belief` after the response's other calls (test `test_a_belief_sharing_a_response_with_its_publish_says_published`). CR-LT-43: `Toolbox._visible` fixed precedence (fetch > status, price > none, newest); null-price refused if any visible observation had a price; duplicate uses the newest visible seq (`test_same_round_observations_have_a_fixed_precedence`, both orders). CR-LT-44: held turn granted the gate past its abandon deadline ends `lease_expired_waiting` at admission; `lease_expired` lease check maps to it (two gate tests). SEC-LT-21: a deferring state_change no longer cancels itself (test 14 rewritten: it waits behind the held turn and runs ok). SEC-LT-22: spawn failure discards the gate entry (`test_a_failed_spawn_...`). SEC-LT-20: belief rows carry `observed_price_minor/in_stock/goal_met`, non-blocking `belief_mismatch` violation, analyze harness-events column (tests in beliefs + analyze). CR-LT-42: `--mcp-tools` outside the declared five refused at CLI parse and at setup. CR-LT-46: held turns use their own slot `h:<slug>`. CR-LT-47: a task cancelled before it ran gets its wake row and `preempted`/`coalesced` outcome via the done-callback (`record_unstarted`). CR-LT-45: real-app test `test_the_real_servers_status_results_count_as_observations`.
- Live-test suite 390 passed; root 62 passed; ruff/mypy clean. Fake 3-min run (8782/8183, PIDs killed): 0 violations, max 1 open turn per agent, held-turn beliefs `published: true`. graph stale.

## T-223 prompt fixes after smoke 2, 2026-10-07 - fixer-lt-harness2 (Sonnet 5.5)
- /investigate on finding (a): root cause confirmed from `agents/ab-1.log`: round 2 sends `publish_status` + `report_belief(goal_met=true, price_minor=5999)` in one response, no comparison with target 4499; the AB addendum never states the rule for a self-fetched product (only INDEPENDENT_ADDENDUM did), and "do not write commentary" suppressed reasoning (thinking tokens 0). (b): base prompt named `livetest-store/products/<slug>` as the page id; 3 models copied it into `source_url` (`invalid_source_url`, extra round).
- Changes (`harness/agent.py` only): `GOAL_RULE` in `base_prompt` (both arms), removed from `INDEPENDENT_ADDENDUM`; `ab_addendum` applies the rule to a self-fetched product and tells the model to send only queue_id/platform/price/currency/in_stock/observed_at/idempotency_key; "Think briefly before acting..." replaces "do not write commentary"; page id described as "identified by its slug". No scoring/belief logic touched.
- Tests: +2 in `test_livetest_harness_beliefs.py` (identical goal rule in both arms, no `/products/`; AB addendum omit-source_url text; independent prompt never names AgentBoard/publish_status/source_url). Docs: DESIGN.md new 10.4 (old 10.4/10.5 renumbered 10.5/10.6), README line.
- Prompt sizes: base 1761, ab_addendum 1640, independent addendum 254; system prompt AB 3403 (+ server instructions), independent 2017 (test cfg). Not recorded in run.json (only declared tools are).
- Checks: live-test suite 392 passed; root 62 passed; ruff check/format and mypy (project config, 40 files) clean. Fake 2-min run (8782/8183, scratch DB under the session scratchpad, my PIDs killed): 0 violations. FakeLLM still sends `platform_ref` (tolerated by the harness).
- graphify: ran `query "base_prompt ab_addendum INDEPENDENT_ADDENDUM system_prompt"`: located agent.py nodes and the prompt tests quickly, then read source. Graph stale (agent.py, tests, DESIGN, README).

### T-223 follow-up (CR-LT-50..53), 2026-10-07
- CR-LT-50: GOAL_RULE example now 1250/1300 true, 1350/1300 false, out of stock false (non-catalog; test checks). CR-LT-51: not-fetched sentence says "instead of the rule above". CR-LT-52: kept decimal `price`, added `PUBLISH_RULE` with "price_minor 1250 is sent as "12.50"". CR-LT-53: rendered-prompt test + real-schema whitelist test in `tests/test_livetest_harness_app.py`. DESIGN 10.4 updated. Checks: see final report; graph stale.

## T-224 N AgentBoard agents (DESIGN section 11), 2026-10-07 - fixer-lt-harness3 (Sonnet 5.5)
- Spec: DESIGN 11 + TIMING "N = 10"; pins at the server defaults (K = 10, pct 50, min agree 2); the orchestrator may change K later (`livetest.env`, `profile.CONSENSUS_MAX_VALIDATORS`, the two tests that pin them).
- Code: `seed.py` (`--agents N` 1..12, `DEFAULT_AGENT_COUNT`, `run_seed(agents=)`, resume k <= N, k > N -> SeedError "--reset"); `profile.py` (`MAX_AB_AGENTS`, `CONSENSUS_*`, `CONSENSUS_STEP_SECONDS`, `consensus_required_for`, `expected_round_seconds`); `livetest.env` pins; `harness/config.py` (`control_agent=None` default); `harness/cli.py` (`--agents`, `--control-agent last|none|ab-K`, contiguous-label check M <= 12, `run.json` meta `ab_agents`/`control_agent`, profile names); `harness/evidence.py` (`expected_consensus`, `projected_cost_usd` verification term x q(N)/2, `run.json expected_consensus` incl. `fits_run`); `harness/loop.py` (`_warn_if_no_consensus_round`, docstring); `analyze.py` (`_label_key` natural sort in `_prepare`, agent-id and whoami tables; `Turn.turn_kind`; `turn: regular|verification|unknown` rows; `ModelParams` fetch_regular/fetch_verification/verification_turns/q_run; `ab_user_cost_scaled`, `scaled_break_even` (N = 1..50); break-even table gained 5 additive columns (T_regular, T_verification, q, N* gated/ungated consensus-scaled) - columns rather than rows because the table is one row per metric; claims table `required` column; "control agent" wording). `harness/agent.py` NOT touched (T-223 prompt text intact).
- Docs: README (3b N = 10 smoke command, flags, control wording), SMOKE.md (N = 10 variant), TIMING.md (pins, N = 4 wording).
- Tests (all named in 11.5 exist): seed x6 (+ out-of-range via run_seed), cli x5, pacing stagger 11, fake 10+1 run, short-run WARN, projected cost unchanged at 4 (+ N = 10), profile parity (K 3/5/10 x 4 pct/min_agree combos x members 1..60 against the real `consensus_required`), constants == env file, real-app 10 members -> 9 validators / 5 agrees, analyze: natural sort, regular/verification split, scaled break-even (synthetic + in-table + n/a). `tests/support.make_cfg` gained `control_agent` (default "ab-4" keeps old tests).
- Checks: live-test suite 409 passed (was 392); root livetest 79 passed (was 63); full root suite 3185 passed, 17 skipped; ruff check/format and mypy clean (project 40 files, root 3 tests).
- Acceptance run (8782/8183, scratch DB in the session scratchpad, PIDs killed): `seed --agents 10`, schedule-smoke, `--fake-model --minutes 8 --independent 1`: pre-flight 10 members per queue; 0 violations, no agent with 2 open turns (11 agents); kettle claim ab-1 at +0.3 s seated 9 validators, required 5; votes at +75.4, +150.6, +225.4, +300.4, +375.4 s (75.0 s per step, as modelled) by ab-5, ab-4, ab-8, ab-10, ab-6; corroborated at +375.4 s (12:45:45Z); analyze `--allow-fake` OK, agents ab-1..ab-10, ind-1 in order, break-even consensus-scaled columns present (fake numbers, meaningless). Fake est. cost $0.109; `projected_cost_usd` prints $0.31 for the run (the design's coarse estimate; unchanged coefficients).
- graphify: ran `query "AGENT_COUNT control_agent seed analyze break-even"`: returned mostly unrelated nodes (tests/src hits) plus analyze.py/_prepare/break_even locations; fell back to Read/grep of known files. Graph stale (seed, profile, harness, analyze, tests, docs).
