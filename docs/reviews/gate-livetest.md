# Gate T-200: live-test tooling (no API spend), verifier-lt2

Date 2026-10-07. Commit `e948a83` plus the uncommitted working-tree changes (README, SMOKE, analyze, test_livetest_analyze). Model that ran this gate: claude-sonnet-5-5. No Anthropic API call was made (`ANTHROPIC_API_KEY` unset for every command; fake model only; `--confirm-spend` never passed).

## Verdict

**PASS** for all 7 checklist items. Seven low/info findings (none blocks the smoke); the two worth fixing before the operator runs the README are L1 and L2.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1a | `uv run --group livetest pytest -q` | PASS | 3380 passed, 17 skipped, 0 failed (181 s) |
| 1b | `uv run pytest -q -rs` (plain) | PASS | 3380 passed, 17 skipped, 0 failed (181 s). All 17 skips are `tests/test_rotation_simulation.py` (lines 827, 847, 863, 873, 894, 1004), reason "DEFERRED security phase: BL-1" (4+3+2+4+2+2) |
| 2 | ruff check / format / mypy | PASS | `All checks passed!`; `212 files already formatted`; `mypy src tests examples`: `Success: no issues found in 212 source files` (livetest group) |
| 3 | lock | PASS | `uv lock --check --offline`: `Resolved 66 packages`, exit 0; pyproject `[dependency-groups] livetest = ["anthropic>=1.11,<2"]` (installed anthropic 1.11.0, mcp 1.30.0) |
| 4 | End-to-end fake dry run, 15 min | PASS | below |
| 5 | Guards | PASS | below |
| 6 | Secrets / hygiene | PASS (L2) | below |
| 7 | Docs match code | PASS (L1) | below |

## 4. Fake-model dry run (15-minute schedule, README steps 0-2 followed literally)

Setup: fresh DB (`livetest.db`), `livetest.env` server on 8794 (nothing listening before), store on 8100 with `schedule-15min.json` and `--change-log "$R/store-changes.jsonl"`, `seed` (4 accounts, 2 queues, 8 memberships) then `harness --fake-model --minutes 15` started 1 s after seed. Run folder `examples/live_test/runs/20261007T060203Z/` (copy kept in the verifier scratch area; repo copy removed after the run). Stop reason `completed`, 900 s, 54 model turns, 0 non-ok outcomes, 0 violations, 0 timeouts, 0 errors, est. cost $1.6059 (synthetic; projected $1.613).

| Sub-check | Result | Evidence |
|---|---|---|
| (a) MCP used by AgentBoard agents; tool list 17 + harness tools | PASS | Live probe of the harness `Toolbox` (scratch `probe.py`) against the running server: model-facing list = 19 tools = 17 server tools (verbatim `tools/list`) + `fetch_store_page` + `report_belief`; server `instructions` 1024 chars. Server access log for the run: 826 `POST /mcp` 200 (+4 202), REST only `GET /v1/queues` x32 (30 s queue samples), `GET /v1/me` x30 (lease check/pre-flight/end snapshots, non-LLM), 2 `GET .../status` (end history), plus seed signups/joins. Every model tool call in `tool-calls.jsonl` is one of get_latest_status, publish_status, fetch_store_page, report_belief (0 errors). First AgentBoard call input 6098 tokens (>= 4k schemas) |
| (b) all 4 AgentBoard agents get leases on both queues, incl. verification | PASS | `wakes.jsonl` kind `turn`: 14 leases (8 regular, 6 verification). ab-1 kettle+lamp at t=0, ab-3 both at 195 s, ab-4 both (kettle verif 345, lamp 390, kettle 540), ab-2 lamp 735 and kettle 885, ab-1/ab-3 verification turns at 270, 465, 540, 615, 690. Goal-met claims opened verification rounds: 2 kettle onset claims corroborated (150 s claim to corroboration), lamp likewise |
| (c) no lease missed | PASS | All 14 lease turns: outcome ok, wall 14-56 ms (fake), fetch + publish inside the lease (lease remaining at turn start 135-149 s). `/v1/me` at the end: `consecutive_misses` 0 and not quarantined for all 4 agents x 2 memberships; pre-flight misses 0; analyze "assignments with no publish before expiry" 0 for both queues; publish counts 5/2/4/3 = the 14 publishes in `summary.md` |
| (d) independent agent | PASS | `ind-1` wakes at t = 0.0, 180.0, 360.0, 540.0, 720.0 s (5 turns, skip-if-running never triggered), each fetches both pages (10 fetches), tools used only `fetch_store_page` x10 + `report_belief` x10. It has no AgentBoard key; no AgentBoard call is attributable to it. `ab-4` status reads at 180.1, 360.1, 540.1, 720.1 s (4, as the README states) |
| (e) per-agent token JSONL, `wake`, `wake_kind`, `queue`, `mode=fake` | PASS | `tokens-ab-1..4.jsonl` (30/36/36/45 rows), `tokens-ind-1.jsonl` (15 rows): every row has the four fields; `mode` = `fake` on all; `queue` is a slug on `turn`/`state_change` rows and null on first/status_read/independent |
| (f) blocked mutating tools refused | PASS (live probe; the fake model never calls them) | The scripted fake model made 0 blocked calls (analyze: blocked 0, flag_status 0). Separate live probe through `Toolbox.execute` on the real server: all 8 (`create_queue, deactivate_agent, join_queue, leave_queue, remove_webhook, set_goal, set_preferences, set_webhook`) stay in the model's tool list, each returns `is_error` "... is disabled in the live test", `tool-calls.jsonl` rows have `blocked: true`, `violations.jsonl` gets 8 `blocked_tool_call` lines. `flag_status` is passed through to the server |
| (g) `summary.md` FAKE watermark | PASS | "Mode: **FAKE MODEL (synthetic usage, not real tokens or dollars)**"; `run.json` mode `fake` |
| (h) analyze `--allow-fake` | PASS | Without the flag: exit 2, "run mode is FAKE: refusing". With it: `analysis-FAKE.md` (308 lines) + `analysis-FAKE.json`, watermark banner, all tables populated (tokens by agent/arm/kind, percentiles, per user-hour, detection per transition and agent, pooled detection, per check/change/correct detection, claim-to-corroboration chain, queue samples, /v1/me, harness events, N*, page-weight sensitivity), every row names its source file. grep for pass/fail/verdict/threshold wording: only the disclaimer "sets no thresholds and draws no conclusion". Detection rows exist for the scheduled transitions C2 (kettle onset), C4 (lamp onset), C5 (kettle loss) for all 5 agents; C1 and C3 (stock-0 / decoy) are listed in "Store changes" and scored only through false positives, as designed |

Store change log: `run_start` marker, 2 reset lines, then the 5 scheduled changes at t0 + 30.0, 90.0, 100.0, 330.0, 600.0 s (+-0.001 s), all `source: schedule`, none with `changed:false`.

### Measured fake-run timings (feeds the p95 assumption: it does NOT)

The fake model has no latency: turn `wall_ms` p50 13 ms, p95 72 ms, max 102 ms (all 54 turns), so nothing here measures the real p95 (`P95_TURN_SECONDS = 60`); only the smoke can. What the run does measure is the lease headroom before any model time is added:

| Quantity | Measured | Reading |
|---|---|---|
| Lease length | 150 s (`lease_expires_at` of the t=0 assignment minus assignment time) | matches profile |
| Time from assignment to the agent starting its turn (15 s probe + rotation tick) | t=0 turns 1 s (lease left 149 s); all later 13-15 s (lease left 135-137 s) | the probe costs up to ~15 s of the 150 s lease |
| Budget left for the model turn | about 135 s; the turn timeout is 100 s; profile assumes p95 60 s | real p95 up to ~100 s still publishes in time; the smoke must show it |
| Verification turn after a claim | 75 s after the claim (recheck 60 s + probe/tick), claim to corroboration 150 s, change to corroboration 210-255 s | |
| First regular check per queue | t=0; second regular lease at 195 s (interval 180 s + notice) | |
| Per-kind LLM calls | 3 per turn (fetch, publish+belief, closing round) | |

## 5. Guards (all run against the live server; nothing was spent)

| Guard | Command / result | Verdict |
|---|---|---|
| seed non-loopback `--base-url http://203.0.113.5:8794` without `--allow-remote` | "seed failed: --base-url must be a loopback address ... pass --allow-remote", exit 1, no file written | PASS |
| seed non-loopback `--store-url` | same message for `--store-url`, exit 1 | PASS |
| harness `--base-url http://203.0.113.5:8794` / `http://localhost:8794` (secrets file has `http://127.0.0.1:8794`) | "error: --base-url differs from base_url in the secrets file: refusing to send the agents' keys to a different server", exit 2 (a textually different loopback name is also refused: strict) | PASS |
| harness non-loopback `--store-url` without `--allow-remote` | "error: --store-url is not loopback (use --allow-remote)", exit 2 | PASS |
| harness real mode without `--confirm-spend` (with and without a bogus key, with a bogus `ANTHROPIC_BASE_URL`) | "a real run spends Anthropic API money: add --confirm-spend ...", exit 2 | PASS |
| harness refuses when `ANTHROPIC_BASE_URL` is set | Not reachable from the CLI without `--confirm-spend` (check order in `cli.py:362-373`: confirm, key, then base URL). Called `_check_real_run` directly with `confirm_spend=True`, fake key and `ANTHROPIC_BASE_URL=https://example.invalid`: `UsageError: ANTHROPIC_BASE_URL is set ... (unset it, or pass --allow-anthropic-base-url)`; with the override flag it passes. Also pinned by `tests/test_livetest_harness_cli.py:239-247` | PASS (see L3) |

## 6. Secrets and hygiene

| Check | Result |
|---|---|
| Keys in run output | grep of the run folder, harness stdout, server and store logs, seed log, probe output and the guard-test run for `ab_[A-Za-z0-9_-]{30,}`, `abs_...`, `sk-ant`: none. Exact-value search for the 4 AgentBoard keys (55 chars, prefix `ab_`) and the operator token in all of them: none. (A naive `ab_` grep hits config names such as `ab_probe_seconds` and `ab_base_url` in `run.json`/analysis: not keys) |
| Modes | `.secrets/` 0700, `agents.json` 0600, `operator.token` 0600, run folder 0700, the 20 harness files 0600. `analysis-FAKE.md/json` are 0644 (L2); `livetest.db*` 0644 (inside `runs/`, no secrets beyond hashed keys) |
| Cleanup | server (PID 4933 + uv wrapper 4926) and store (4932 + 4928) stopped by PID; the earlier first-pass server/store (4533/4532/4526/4528) likewise; ports 8794 and 8100 free; no live-test process left; `examples/live_test/runs` and `.secrets` removed (both gitignored). `git status --short` shows only files modified by others before and during this gate (`agent-logs/orchestrator.md`, `agent-logs/tasks.md`, `docs/live-test/SMOKE.md`, `examples/live_test/README.md`, `examples/live_test/analyze.py`, `tests/test_livetest_analyze.py`) plus my two new files; nothing new from the run |

## 7. Docs vs `--help`

Every flag in README sections 0-5 and SMOKE.md exists in the `--help` of store (`--host --port --operator-token-file --change-log --schedule --page-weight-kb`), seed (`--base-url --store-url --out --allow-remote --allow-any-out --reset`), harness (`--secrets --store-url --base-url --out --independent --minutes --independent-wake-seconds --ab-probe-seconds --turn-timeout-seconds --cost-cap-usd --agent-cap-usd --store-operator-token-file --mcp-tools --fake-model --confirm-spend --allow-remote --allow-mutating-tools --allow-high-cap --allow-anthropic-base-url`) and analyze (`--out-dir --allow-fake --change-log --target --duration-seconds`). Every file the README table lists was produced (except `violations.jsonl`, L4). Documented behaviours confirmed: seed-then-harness 30 s adjacency worked, pre-flight output, `run/start` arming at t0, `ab-4` status reads from 180 s, analyze refusing FAKE without `--allow-fake`.

## Findings (all low or info)

| ID | Sev | Where | Finding and root cause | Suggested fix |
|---|---|---|---|---|
| L1 | Low | `examples/live_test/README.md:51` | `rm -f examples/live_test/runs/livetest.db* examples/live_test/.secrets/agents.json` fails under zsh (the owner's shell, `nomatch`) when no `livetest.db*` file exists: "no matches found", exit 1, and the whole `rm` is skipped, so `agents.json` is NOT deleted (seed then only verifies stale keys and stops). Reproduced at the start of this gate. Only the first-ever run (no DB yet) or a manually cleaned DB hits it | Spell out `livetest.db livetest.db-wal livetest.db-shm` (rm -f is silent for missing files) or add `setopt nonomatch` |
| L2 | Low | `examples/live_test/analyze.py:2435-2436` | `write_text` honours the default umask: `analysis*.md/json` are 0644 while every harness file is 0600 and the checklist says run files 0600. The 0700 folder still blocks other users and no secret is in the files | `os.umask(0o077)` in analyze `main`, or chmod 0o600 after writing |
| L3 | Info | `examples/live_test/harness/cli.py:362-373` | The `ANTHROPIC_BASE_URL` guard runs only in real mode and only after `--confirm-spend` and the key check; fake mode with it set runs normally (no key is sent, so harmless). This shell has `ANTHROPIC_BASE_URL=https://api.anthropic.com` set, so the owner's real run will refuse until it is unset or `--allow-anthropic-base-url` is passed, even though the value is the default endpoint | Mention in README section 3 ("unset ANTHROPIC_BASE_URL") or accept the exact default URL |
| L4 | Info | `README.md` Output table | `violations.jsonl` is created only when a violation occurs (absent in the clean run); analyze handles it ("none") | Say "present only if non-empty" |
| L5 | Info | analyze "Queue samples" | A 30 s sample misses short leases (publish releases the lease within seconds): 7 assignments seen against 14 real lease turns; ab-2 shows 0 samples as assignee although it held 2 leases. The lease-miss evidence therefore rests on `wakes.jsonl`, `/v1/me` and the status history, not the samples | Caption: samples undercount assignments; real run uses real turn lengths (longer leases), so counts will rise |
| L6 | Info | analyze "Detection" | Kettle loss C5: ab-1/ab-2/ab-3 are scored "no, already_believed_before" and counted in `missed` / `false negatives` (ab-3 false negatives 4) although they never believed the goal met at that time (a claim at 540 s was rejected by validators after the 600 s change; see claim `bbf50e0c`). Numbers only, no verdict, but the report reader should know a "missed" can mean "was already right" | Exclude `already_believed_before` from the missed count or label the column |
| L7 | Info | schedule x lease arithmetic | A claim published at 540 s on the pre-600 s state was verified after the change and rejected (validators saw 8999): expected consequence of the claim/verify delay (75-150 s) around a scheduled change; it makes AgentBoard report a loss ~15-45 s after the store changes in this run. Not a defect | Note in the token report caveats |

Other observations for the T-202 report: 27 of 49 AgentBoard turns were `state_change` turns (every agent re-reads when a queue's status changes, including claim-rejected flips), 14 were lease turns, 4 `first`, 4 `status_read`; fake cost split AgentBoard fleet $1.30 vs independent $0.30 (synthetic).

---

# Re-run (Gemini): commit d00acf6 (T-209 Gemini switch, app httpx bound `<0.29`)

Date 2026-10-07, verifier-lt2 (claude-sonnet-5-5). `GEMINI_API_KEY`, `GOOGLE_API_KEY` and `ANTHROPIC_API_KEY` unset for every command; fake model only; no Gemini or Anthropic request was made (a dummy `AIza...` key was used only for the in-process guard test, with sockets blocked). pytest ran in the foreground.

## Verdict: FAIL on item 1 (one default-env collection error, trivial fix); PASS on items 2-7

| # | Item | Result | Evidence |
|---|---|---|---|
| 1a | Whole suite, livetest group (`uv sync --frozen --group livetest`, `uv run --group livetest pytest -q -rs`) | PASS | 3428 passed, 17 skipped (same 17: `test_rotation_simulation.py`, "DEFERRED security phase: BL-1"), 0 failed, 186 s |
| 1b | Whole suite, default env (`uv sync --frozen`, google-genai absent, `uv run pytest -q`) | **FAIL** | Collection error, run interrupted: `tests/test_livetest_harness_llm.py:51` `HAS_SDK = importlib.util.find_spec("google.genai") is not None` raises `ModuleNotFoundError: No module named 'google'` (find_spec on a dotted name imports the parent package, and `google` is not installed without the group). With that one file ignored: 3407 passed, 17 skipped, 0 failed. Root cause: the previous gate's "plain env" still had the SDK because `uv run` does not remove it; an exact default sync exposes it. Also hits README line 271 (`uv run pytest tests/test_livetest_*.py -q`). Fix: wrap the call (`try: ... except ModuleNotFoundError: HAS_SDK = False`) or test `importlib.util.find_spec("google")` first |
| 2 | ruff / format / mypy | PASS | `All checks passed!`; `212 files already formatted`; `uv run --group livetest mypy src tests examples`: `Success: no issues found in 212 source files` |
| 3 | Lock and deps | PASS | `uv lock --check --offline`: Resolved 68 packages, exit 0; livetest group = `google-genai>=2.25,<3` (installed 2.26.0); `grep -ci anthropic pyproject.toml uv.lock` = 0 and 0; app httpx `"httpx>=0.27,<0.29"` (pyproject:16; resolved 0.28.1) |
| 4 | README-exact 15-min fake dry run | PASS | below |
| 5 | Guards | PASS | below |
| 6 | Secrets / hygiene | PASS | below |
| 7 | Docs vs help | PASS | below |

## 4. Dry run (fresh DB, server 8794 with `livetest.env`, store 8100 with `schedule-15min.json`, seed, then harness `--fake-model --minutes 15` one shell line)

Run `20261007T072621Z`: stop reason `completed`, 900 s, 49 model turns, all outcomes ok, 0 violations/timeouts/errors, est. cost $0.2132 (synthetic, projected $0.3226). Pre-flight ok, run/start anchored (5 scheduled changes at t0 +30, 90, 100, 330, 600 s).

| Sub-check | Result | Evidence |
|---|---|---|
| (a) MCP for AgentBoard agents | PASS | Server log: 816 `POST /mcp` 200; REST only the non-LLM probes (`GET /v1/queues?limit=100` 91, now sampled every 10 s, `GET /v1/me` 28, 2 history reads, seed calls). Model tool calls in `tool-calls.jsonl`: only get_latest_status, publish_status, fetch_store_page and report_belief, 0 errors. Live `Toolbox` probe: model-facing list 19 = 17 server tools + 2 harness tools; **only the 5 allowlisted (`whoami, get_queue, get_latest_status, get_status_history, publish_status`) reach the server; the other 12 (`browse_queues, create_queue, deactivate_agent, flag_status, get_webhook_deliveries, join_queue, leave_queue, remove_webhook, search_queue, set_goal, set_preferences, set_webhook`) return "disabled in the live test"** |
| (b) 4 agents, both queues, verification | PASS | 12 lease turns (8 regular, 4 verification): ab-1 both queues at t=0; ab-4 both at 195 s; ab-1 kettle verif 270; ab-3 kettle verif 345; ab-2 lamp 390 and kettle 540; ab-4 lamp verif 465; ab-1 lamp verif 540; ab-3 both 735. All four agents on both queues |
| (c) no lease missed | PASS | All 12 lease turns ok, lease left 135-149 s at turn start, each published; `/v1/me` at end 0 consecutive misses, none quarantined (8 memberships) |
| (d) independent agent | PASS | wakes at 0.0, 180.0, 360.0, 540.0, 720.0 s, both pages each (10 fetches), tools only fetch_store_page + report_belief; no AgentBoard call. ab-4 status reads at 180.1, 360.2, 540.1, 720.1 s |
| (e) token JSONL | PASS | All 5 files; every row has `wake, wake_kind, queue, mode=fake` and the Gemini fields `provider=google, thinking_tokens, prompt_tokens_total, usage_mismatch (false everywhere), finish_reason (STOP), attempt (1)` (also `tool_use_prompt_tokens, total_tokens, tool_schema_chars, thinking_level`) |
| (f) mutating tools refused | PASS | The fake model never calls them; the probe above shows refusal of all 12 non-allowlisted tools |
| (g) FAKE watermark | PASS | `summary.md`: "Mode: **FAKE MODEL (synthetic usage...)**; Model: `gemini-3.5-flash-lite` (all agents), provider `google`, thinking level `low`, max output tokens 16000" |
| (h) analyze | PASS | Refuses without `--allow-fake` (exit 2); with it `analysis-FAKE.md/json` written (now 0600), 20 populated tables incl. usage consistency and thinking columns, no pass/fail wording (only the "no thresholds" disclaimer); detection rows for C2, C4, C5 for all agents; C1/C3 listed in store changes |
| `run.json` | PASS | `provider: google`, `model: gemini-3.5-flash-lite`, `thinking_level: low`, `pricing` {input 0.3, output 2.5 incl. thinking, cache_read 0.03, source https://ai.google.dev/gemini-api/docs/pricing, as_of 2026-10-07}, `schema_fallback: false`, `mode: fake`, caps $2.00 / $0.50 |

Fake timings: turn wall p50 14 ms, p95 121 ms, max 161 ms (no model latency, so nothing about the real p95; `P95_TURN_SECONDS` stays an assumption until the smoke). Lease headroom as before: assignment noticed 1 s (t=0) or 13-15 s later, 135-149 s of the 150 s lease left; verification 75 s after the claim.

## 5. Guards (no network)

| Guard | Result |
|---|---|
| Real mode without `--confirm-spend` | PASS: "a real run spends Google Gemini API money (gemini-3.5-flash-lite; global cap $2): add --confirm-spend ...", exit 2 |
| `--confirm-spend`, no key | PASS: "GEMINI_API_KEY is not set in the environment", exit 2 |
| Dummy `GEMINI_API_KEY` + `GOOGLE_API_KEY` set to a different value | PASS: refused, rc 2 |
| Dummy key + each of the 9 `cli.FORBIDDEN_ENV` and 6 `cli.PROXY_ENV` variables | PASS: all 15 refused, rc 2, each message names the variable. Test ran `cli.main` in-process with `socket.connect` patched to raise and spies on `_make_llm` and `google.genai.Client.__init__`: **0 outbound connects, 0 clients constructed** in all 16 refusals. Control (same-valued `GOOGLE_API_KEY`) passed the guard and constructed the client, and only the (blocked) loopback AgentBoard connect was attempted before the run stopped: the guard is the thing that stopped the 16 |

## 6. Secrets and hygiene: PASS

grep (regex `AIza[...]{10,}`, `ab_[...]{30,}`, `abs_`, `sk-ant`, `Bearer <token>`, the dummy key, plus exact search for the 4 AgentBoard keys and the operator token) over the run folder, harness stdout, server/store/seed logs, probe and guard outputs (50 files): no hits. `.secrets/` 0700, `agents.json` and `operator.token` 0600, run folder 0700, all 22 run files 0600 including `analysis-FAKE.*` (previous finding L2 fixed); `livetest.db*` 0644 as before. Server (PIDs 18159 + wrapper 18153) and store (18160 + 18155) stopped by PID, plus the first-pass pair (18060, 18059, 18053, 18055); ports 8794/8100 free; no live-test process left; `runs/` and `.secrets/` removed; `git status --short` shows only files others modified (`agent-logs/orchestrator.md`, `agent-logs/security-reviewer-lt.md`, `agent-logs/tasks.md`, `docs/reviews/security-livetest.md`) and this file.

## 7. Docs vs help: PASS

The 34 flags named in README/SMOKE.md all appear in the `--help` of store/seed/harness/analyze, except `--frozen`/`--group` which are `uv` flags; the reverse check lists only `--allow-any-out` (seed) as undocumented in README (not a defect). The flag-vs-help doc tests in `tests/test_livetest_analyze.py` (8 selected) pass; SMOKE.md commands (seed, harness `--confirm-spend --cost-cap-usd ...`, analyze) read correctly against the new `--help` (`--schema-fallback`, `--allow-proxy` exist; `--allow-anthropic-base-url` is gone).

## Previous findings status

L1 fixed (README:50-52 spells out the three DB names). L2 fixed (analysis files 0600). L4 fixed (README:248). L5 addressed (samples every 10 s, README:249; 180 samples per run), though `examples/live_test/harness/loop.py:13` still says "(30 s)" (stale comment). L3 moot (ANTHROPIC_BASE_URL guard replaced by the FORBIDDEN_ENV/PROXY_ENV guards). L6/L7 unchanged (info).

## New finding

| ID | Sev | Where | Finding | Fix |
|---|---|---|---|---|
| G-1 | Medium (blocks "whole suite in the default env") | `tests/test_livetest_harness_llm.py:51` | see 1b: `find_spec("google.genai")` raises when the `google` namespace is absent; the default-env suite cannot even be collected, and the README tests line (271) fails the same way | guard the call with `try/except ModuleNotFoundError` |
| G-2 | Info | `examples/live_test/harness/loop.py:13` | stale "(30 s)" in the sampler docstring; code and README say 10 s | edit comment |

---

# Re-run 2 (isolated): commit 01a4833 (T-210 fixes + T-211: live-test tooling as its own uv project)

Date 2026-10-07, verifier-lt2 (claude-sonnet-5-5). `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `ANTHROPIC_API_KEY` unset (the shell's `ANTHROPIC_BASE_URL` was unset for the run commands too); fake model only; no network call to any model API; pytest in the foreground.

## Verdict: PASS on all 7 items (no failures; one info note)

| # | Item | Result | Evidence |
|---|---|---|---|
| 1a | Root: exact `uv sync --frozen`, `uv run pytest -q -rs` | PASS | `Checked 57 packages`; `uv pip list` shows no `google*`, `genai`, `anthropic` (httpx 0.27.2, websockets 17.1); **3131 passed, 17 skipped, 0 failed** (170 s); the 17 skips are the same `test_rotation_simulation.py` BL-1 ones. The G-1 collection error of the previous re-run is gone (the SDK-dependent tests moved into the live-test project) |
| 1b | Live-test project: `uv sync --frozen --project examples/live_test`, `uv run --project examples/live_test pytest -q examples/live_test/tests` | PASS | `Checked 51 packages`; **309 passed, 0 failed** (12 s), separate venv `examples/live_test/.venv` (gitignored by `.venv/`). Also `uv run pytest -q tests/test_livetest_*.py` (README line 278, product project: app, profile, seed): 61 passed |
| 2 | ruff / format / mypy | PASS | Root: `ruff check .` all passed; `ruff format --check .` 213 files formatted; `mypy src tests` no issues in 174 files. Live-test project: `uv run --project examples/live_test ruff check examples/live_test` all passed; `ruff format --check` 34 files formatted; `mypy --config-file examples/live_test/pyproject.toml examples/live_test` no issues in 34 files (root mypy over `examples` reports 2 missing-import errors for `google.genai`, as expected: not part of the product check) |
| 3 | Locks | PASS | `uv lock --check` root (59 packages) and `uv lock --check --project examples/live_test` (54 packages): exit 0, root also `--offline`. **Root `uv.lock` vs 1a4f094: 100 lines deleted, 0 added, 0 version changes**: removed only `anthropic, docstring-parser, httpcore2, httpx2, httpx2-jsfetch, jiter, truststore` and the `livetest` group entries; the other 59 packages are identical (httpx 0.27.2, websockets 17.1, every other runtime and dev package). **Root `pyproject.toml` vs 1a4f094: only the removed `livetest = ["anthropic>=1.11,<2"]` group.** pip-audit (`uvx pip-audit --disable-pip --no-deps -r` on `uv export --frozen --no-hashes`) of the root lock (about 160 requirement lines) and of the live-test lock (about 145): "No known vulnerabilities found" for both. Live-test project pins `google-genai>=2.25,<3` (held to releases <= 2026-09-30 via `exclude-newer-package`), `httpx>=0.28.1,<0.29`, `mcp>=1.30,<2`; no `anthropic` and no `import agentboard` under `examples/live_test` |
| 4 | README-exact fake dry run with the new commands, 5-min smoke schedule | PASS | below |
| 5 | Guards spot-check | PASS | below |
| 6 | Hygiene and secrets | PASS | below |
| 7 | Docs vs help | PASS | below |

## 4. Dry run (5-minute smoke schedule, `schedule-smoke.json`; why not 15 min: the 15-minute run was verified on d00acf6 and nothing in the run path changed except packaging, as agreed)

Commands exactly as README sections 0-2 with `uv run --project examples/live_test` for store, seed, harness, analyze and `uv run python -m agentboard.main` (root) for the server on 8794. Run `20261007T081710Z`: seed then harness within 1 s, stop reason `completed`, 300 s, 21 model turns all ok, 0 violations, 0 timeouts, est. $0.09 (synthetic).

- **Gemini fields:** `run.json` mode `fake`, `provider: google`, `model: gemini-3.5-flash-lite`, `thinking_level: low`, `schema_fallback: false`, `pricing` with source https://ai.google.dev/gemini-api/docs/pricing. Every row of the 5 token JSONL files carries `wake, wake_kind, queue, mode=fake, provider=google, thinking_tokens, prompt_tokens_total, usage_mismatch (false), finish_reason (STOP), attempt`.
- **MCP:** server log 286 `POST /mcp` 200; REST only non-LLM probes (32 queue samples at 10 s, 21 `/v1/me`). Live `Toolbox` probe: 19 model-facing tools = 17 server + 2 harness; exactly the 5 allowlisted (`whoami, get_queue, get_latest_status, get_status_history, publish_status`) reach the server, the other 12 are refused at dispatch ("disabled in the live test", incl. `flag_status`).
- **Leases in time:** 5 lease turns, all ok, lease left 135-149 s at turn start, each published: t=0 ab-1 kettle and lamp (regular), 75 s ab-4 kettle (verification), 150 s ab-2 kettle (verification), 195 s ab-4 lamp (regular). `/v1/me` at the end: 0 consecutive misses, none quarantined. In 5 minutes ab-3 holds no lease yet (rotation has not reached it); the 4-agent rotation over both queues was shown on the 15-minute run.
- **Independent agent:** wakes at 0 and 180 s, both pages each, tools only `fetch_store_page` and `report_belief`, no AgentBoard call. ab-4 status read at 180.1 s.
- **Watermark/analyze:** `summary.md` "Mode: **FAKE MODEL (synthetic usage...)**"; `analyze` without the flag exits 2 ("refusing"); with `--allow-fake` writes `analysis-FAKE.md/json` (0600), 21 tables, detection rows for C1 (kettle onset) for all 5 agents, no pass/fail wording.
- Fake wall times: p50 16 ms, max 66 ms (no model latency, says nothing about the real p95).

## 5. Guards

| Guard | Result |
|---|---|
| Real mode without `--confirm-spend` | PASS: refused, exit 2 |
| All 13 `cli.FORBIDDEN_ENV` variables, including the 4 new `GOOGLE_GENAI_DEBUG`, `GOOGLE_GENAI_API_KEY`, `GOOGLE_GENAI_ACCESS_TOKEN`, `GOOGLE_GENAI_DEFAULT_HEADERS`; a differing `GOOGLE_API_KEY`; the 6 proxy variables | PASS: 20 of 20 refused, rc 2, in-process `cli.main` with a dummy `AIza...` key, `socket.connect` patched to raise, and spies on `_make_llm` / `genai.Client`: 0 outbound connects, 0 clients constructed. The control (same-valued `GOOGLE_API_KEY`) passed the guards and only then reached the (blocked) loopback connect |
| Explicit `base_url` wins over `GOOGLE_GEMINI_BASE_URL` | PASS, by inspection of a really constructed client (no network): with `GOOGLE_GEMINI_BASE_URL=https://evil.example/` set, `GeminiLLM(timeout_seconds=10)` builds `genai.Client` whose `_api_client._http_options.base_url` is `https://generativelanguage.googleapis.com/` (the pinned `GEMINI_BASE_URL`); 0 outbound connects during construction. The CLI additionally refuses the variable before any client exists. Pinned by `examples/live_test/tests/test_livetest_harness_llm.py` (~lines 203, 588) |

## 6. Hygiene and secrets: PASS

32 files (run folder, harness stdout, server/store/seed logs, probe and guard outputs) scanned for `AIza[...]`, `ab_[...]{30,}`, `abs_`, `sk-ant`, bearer tokens, the dummy key, plus exact match of the 4 AgentBoard keys and the operator token: no hits. `.secrets/` 0700, `agents.json` and `operator.token` 0600, run folder 0700, all 22 run files 0600 (including `analysis-FAKE.*`), `livetest.db` 0644 (as before). My server and store PIDs (23620, 23627, 23622, 23626 and the guard-pass set 23459, 23466, 23461, 23465) stopped; ports 8794 and 8100 free; no live-test process left; `runs/` and `.secrets/` removed; `git status --short` shows only `agent-logs/tasks.md` (not mine) plus this file and the verifier log. `examples/live_test/.venv` is ignored by git.

## 7. Docs vs help: PASS

The 34 flags named in README and SMOKE.md are all in the `--help` of store, seed, harness and analyze, except `--frozen` and `--project`, which are `uv` flags. No command still uses `--group livetest`; every `examples.live_test.*` command carries `--project examples/live_test`. SMOKE.md commands (seed, harness `--confirm-spend`, analyze) and README test commands (lines 277-278) run as written. `--allow-any-out` (seed) remains the one help flag the README does not mention (not a defect).

## Notes

- Info: the root mypy command is now `mypy src tests`; `examples` needs the live-test project's own config (`--config-file examples/live_test/pyproject.toml`), as README states.
- Open info from earlier rounds, unchanged: L6/L7 (analyze counts "already believed" as missed; claim verified after a scheduled change is rejected).

---

# Re-run 3 (pacing, 10 min): HEAD c8f22f4 (T-212 stagger + shared pacer + 429 cool-down; T-213 10-minute run, `schedule-10min.json`)

Date 2026-10-07, verifier-lt2 (claude-sonnet-5-5). Ports 8794/8100 free before the run; `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL` unset; fake model only; foreground pytest; only my PIDs killed (29913, 29915, 29919, 29920).

## Verdict: PASS on all 5 items (two info notes on start-up behaviour, S-1 and S-2)

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Suites, lint, types | PASS | Root (exact `uv sync --frozen`): `uv run pytest -q -rs` **3131 passed, 17 skipped, 0 failed** (169 s); ruff clean, `215 files already formatted`, `mypy src tests` no issues (174 files). Live-test project: **330 passed, 0 failed** (12 s); ruff clean, 36 files formatted, mypy (project config) no issues in 36 files. `uv lock --check` both exit 0 (59 / 54 packages) |
| 2 | README-exact 10-minute fake run | PASS | below |
| 3 | analyze `--allow-fake` | PASS | below |
| 4 | 429 behaviour | PASS | below |
| 5 | Docs vs help | PASS | below |

## 2. 10-minute fake run (`schedule-10min.json`, `--fake-model --minutes 10`, default pacing 30 s stagger / 2 in flight / 1000 ms spacing)

Run `20261007T090839Z`: seed then harness within 2 s; stop reason `completed`, 600 s, 42 model turns (126 model calls), all outcomes ok, 0 violations, 0 timeouts, est. $0.18 (synthetic).

| Check | Result | Evidence |
|---|---|---|
| First model wakes at about 0 / 7.5 / 15 / 22.5 / 30 s | PASS (wake starts); first model *calls* land later because of the pacer | Wake start times (wake `ts` minus `wall_ms`): ab-1 0.0, ab-2 7.5, ab-3 15.0, ab-4 22.5, ind-1 30.0. First call actually sent (token rows): ab-1 0.0 s (wait 0 ms), ab-2 9.0 (1507 ms behind ab-1's calls), ab-3 15.0 (0), ab-4 23.0 (508), ind-1 39.0 (9027). `run.json.pacing.stagger_offsets_seconds` = {ab-1 0, ab-2 7.5, ab-3 15, ab-4 22.5, ind-1 30} |
| Never more than 2 in flight; at least 1 s between starts | PASS | `summary.md`: "Pacing: 111 of 126 model call(s) delayed, total wait 270.4s (max 20.9s), max 1 in flight, 0 HTTP 429, 0 cool-down(s)". Max 1 in flight because fake calls take 0-2 ms, so the 1 s spacing is the binding limit: the minimum gap between consecutive call starts is 0.999 s (one gap, timestamp rounding), none shorter; in the start-up burst the calls start exactly 1.0 s apart. The cap of 2 under concurrency is covered by `test_the_concurrency_cap_holds_with_many_agents` (passes) |
| Held turns not delayed by the stagger | PASS | ab-1 held both queues at t=0 and its turn calls started at 1.0-6.0 s (priority `turn`), before ab-2..ind-1 had their first wake; the turn on the first queue waited 0.95 s per call (spacing), the second 3.9 s for the first call (queue behind other turn calls). Priority order in `run.json`: turn, first, state_change, status_read, independent |
| Leases published in time (headroom with pacer waits) | PASS | 10 lease turns (6 regular, 4 verification), all ok and published. Turn wall 2.0-6.0 s, of which pacer wait 1.9-5.9 s (max 5.9 s total per turn, max 3.9 s for one call); lease left at the end of the turn 132-146 s of 150 s. `/v1/me` at the end: 0 consecutive misses, none quarantined; every agent held at least one lease (ab-1 both queues, ab-2 both, ab-4 both, ab-3 kettle) |
| 4 independent wakes fetching both pages | PASS (cadence shifted by the stagger) | ind-1 wakes began at 30.0, 210.0, 390.0 and 570.0 s (= wake `ts` 41.0, 221.0, 395.0, 572.1 minus wall 11.0, 11.0, 5.0, 2.1 s); 4 wakes, each fetched both products (8 fetches), tools only `fetch_store_page` and `report_belief`, no AgentBoard call. The cadence is 180 s from the staggered first wake, not 0/180/360/540 (see S-2). `ab-4` status reads at 182.0, 368.0, 548.0 s (3 in 10 min, after its own first wake) |
| Store change log | PASS | After `run_start` (09:08:41.505579): decoy lamp 3999 stock 0 at +0.000 s, kettle 6499 at +75.0 s, lamp restock at +200.0 s, kettle 8999 at +450.0 s (exactly the 4 entries of `schedule-10min.json`) |
| `summary.md` Pacing line, `run.json.pacing` | PASS | Both present (`run.json.pacing`: stagger, offsets, `max_concurrent_llm_calls` 2, `min_llm_call_spacing_ms` 1000, priority order, 429 retries 3, backoff 2/4/8 s, cool-down 5 s) |
| `rate-limits.jsonl` | PASS | Absent (fake never returns 429), 0 cool-downs |
| Token rows | PASS | All 5 files, every row has `pacer_wait_ms` plus the Gemini fields and `mode=fake` |

Measured pacer waits (fake model, instant calls, so the pacer serialises everything to about one call per second): 111 of 126 calls delayed; total 270.4 s; mean 2146 ms, p50 993 ms, p95 9027 ms, max 20896 ms; by wake kind (mean / max): turn 1101 / 3949 ms (30 calls), first 1318 / 6986 ms (12), state_change 2772 / 20896 ms (63), status_read 1985 / 6972 ms (9), independent 2421 / 9997 ms (12). Per agent, total wait / max: ab-1 51.5 s / 12.0 s, ab-2 67.9 / 14.9, ab-3 58.5 / 20.9, ab-4 63.5 / 7.0, ind-1 29.0 / 10.0 (all of them at start-up, when 5 agents queue 21-24 state_change/first calls). With real latency (seconds per call, 2 in flight) the waits will differ; these are the spacing-bound upper figures. Model latency does not include them: the analyze "turn s (excl. pacer wait)" is 0.0-0.1 s here while "wall s (incl. pacer wait)" is 2.5-8.0 s.

Fake timings for the p95 assumption: still none (turn time excl. pacer wait p95 0.1 s); only the smoke gives the real p95.

### Notes (info, no action needed for the gate)

- **S-1:** ab-4's first model call was a `state_change` turn started at 15.0 s, before its staggered `first` wake (22.5 s): its status probe at the first 15 s tick saw the claims ab-1 had already published, which counts as a goal-status change, and the stagger only holds the `first` wake. The call is still paced and counted, but "first model wake" for ab-4 is 15 s, not 22.5 s.
- **S-2:** the independent agent's whole cadence is anchored to its staggered start (30, 210, 390, 570 s), while AgentBoard leases run from t=0. The two arms therefore sample at phases 30 s apart; keep this in mind when reading detection latencies (kettle onset at 75 s is seen by ind-1 at the 210 s wake, lamp restock at 200 s at the same wake after 10 s).
- ab-4 shows one false-positive-like row in the fake run: after the 450 s loss it still read the 6499 claim at 540 s (AgentBoard's shared status was stale until a new regular check); this is data, not a harness fault.

## 3. analyze `--allow-fake`

Without the flag: exit 2, "refusing". With it: `analysis-FAKE.md/json` (0600), 21 tables incl. the new **"Pacing and rate limits"** table (per agent: calls, delayed calls, total and max pacer wait s, 429s, cool-downs, cool-down s; "all agents" row 126 / 111 / 270.4 / 20.9 / 0 / 0 / 0) and `run.json pacing` echo. **Per-turn percentiles** now have separate rows "turn s (excl. pacer wait)", "pacer wait s", "wall s (incl. pacer wait)" and "model call s" per kind (e.g. `turn` kind: turn s 0.1 vs pacer wait 5.9 vs wall 6.0 at p95), so the P95_TURN_SECONDS comparison excludes the wait. Store changes table: C1 decoy (lamp 3999, stock 0, "decoy (price at or below target, out of stock)"), C2 kettle onset at 75 s, C3 lamp onset at 200 s, C4 kettle loss at 450 s. "Detection per transition and agent" has rows for the 3 scored transitions (C2, C3, C4) for all 5 agents (15 rows, all detected, latencies 20-355 s); the decoy is scored through false positives only (ab-4: 1, see note above). No pass/fail wording (only the "no thresholds" disclaimer).

## 4. 429 behaviour: PASS

- `examples/live_test/harness/pacer.py`: `Pacer.cooldown(seconds)` sets `_cooldown_until`; `_earliest_start()` returns `max(last_start + spacing, cooldown_until)`, and `acquire()` sleeps until then for the head of the queue, so **no agent of either arm starts a new call during a cool-down**; cool-downs do not stack (the later end wins); `note_rate_limited()` counts 429s.
- `harness/agent.py` `_on_rate_limited` (lines 337-362): on HTTP 429 calls `pacer.note_rate_limited()` and `pacer.cooldown(min(retry-after, 30 s))` (default `RATE_LIMIT_COOLDOWN_SECONDS` 5 s when no hint), logs "cool-down ... for every agent" and writes a `rate-limits.jsonl` row; `_retry_delay` retries a 429 up to 3 times after `retry-after` or 2/4/8 s plus jitter, never beyond the turn timeout.
- The 25 pacing/429 tests (`examples/live_test/tests/test_livetest_harness_pacing.py`, run with `-k "pacer or pacing or 429 or cooldown or cool or stagger or rate"`) pass; the key ones: `test_a_cooldown_blocks_every_new_call_for_its_duration`, `test_a_429_starts_a_global_cooldown_and_is_logged`, `test_without_retry_after_a_429_backs_off_2_4_8_seconds_then_gives_up`, `test_the_retries_stay_inside_the_turn_timeout`, `test_a_held_turn_is_not_delayed_by_the_stagger`, `test_the_model_latency_excludes_the_pacer_wait`.

## 5. Docs vs help: PASS

The 37 flags named in README, SMOKE.md and TIMING.md are all in the `--help` output of store, seed, harness and analyze, except `--frozen` and `--project` (uv flags). The 3 new flags `--start-stagger-seconds` (default 30), `--max-concurrent-llm-calls` (2) and `--min-llm-call-spacing-ms` (1000) are in both README and `--help` with matching defaults. No stale `--group livetest`; the only `schedule-15min`/15-minute mentions are the explicit "kept for a longer run" notes in README and TIMING.md. `--allow-any-out` stays the one undocumented help flag (not a defect).

## Hygiene

27 files (run folder, harness stdout, logs) scanned for `AIza`, `ab_` keys, `abs_`, `sk-ant`, bearer tokens and exact key/token values: none. Run files and secrets 0600, `.secrets/` and the run folder 0700. Server and store stopped by PID, ports 8794/8100 free, no live-test process left, `runs/` and `.secrets/` removed; `git status --short` shows only `agent-logs/orchestrator.md` and `agent-logs/tasks.md` (not mine) plus this file and the verifier log.

# Gate T-220 (run-1 fixes + T-219 agreeing run), 2026-10-07

Verifier: verifier-lt3 (claude-sonnet-5-5), report-only (`/qa-only` discipline). HEAD `d1ddc9b` plus the uncommitted working tree (T-216..T-219, T-221, T-222). Fake model only, no API key, no spend. No source/test edit, no commit. Scratch state under `/tmp/claude-gate-t220/` (throwaway DB, AgentBoard on 8781, store on 8181; both stopped by PID, ports free).

## Verdict: PASS (items 1-9); item 10 no doc mismatch; one ownership note (N-1)

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | `uv run pytest -q` | PASS | 3168 passed, 17 skipped, 4 warnings, 0 failed (177 s) |
| 2 | `uv run --project examples/live_test pytest examples/live_test/tests -q` | PASS | 390 passed, 1 warning (13.9 s) |
| 3 | `node --test tests/test_ui_js/*.test.mjs` | PASS | 235 pass, 0 fail |
| 4 | Lint / types | PASS | root: `ruff check` clean, `ruff format --check` 219 files formatted, `mypy src tests` no issues in 174 files. Live-test project (run inside `examples/live_test`, its own config): `ruff check` clean, `ruff format --check` 40 files formatted; `mypy --config-file examples/live_test/pyproject.toml examples/live_test` (from the repo root) no issues in 40 files |
| 5 | Lock hygiene | PASS | `git diff --stat -- uv.lock examples/live_test/uv.lock pyproject.toml examples/live_test/pyproject.toml` empty |
| 6 | `/llms.txt` length | PASS | 13121 characters (bytes = chars, ASCII) from the live server, limit 13,500 |
| 7 | Ownership | PASS with N-1 | 56 changed paths (46 modified, 10 untracked), all inside the allowed set except `graphify-out/cache/last_query_stamp` (N-1). Source files touched: `policy.py`, `services/status_service.py`, `mcp_server/server.py`, `web/llms_txt.py`, `ui/static/lib/model.js`, `ui/static/views/queue.js` only. No lock/pyproject change |
| 8 | T-219 behaviour | PASS | `tests/test_consensus.py::TestGoalMonotonic` 9 passed (real SQLite file via the service layer, not HTTP). The investigator's repro (`/tmp/claude-inv-t219/test_repro_t219.py`, run from a temporary copy inside `tests/`, removed afterwards) prints: after claim T by `a` and after a non-deciding agree vote V1, reader `a` stays `met` (evidence T); readers b, c(for T), d read `unverified` (c reads `met` on its own V1 row); after the deciding vote all four read `met`. SEC-T219-1 (corroborated, honest within-tolerance not-met row, attacker row at the target) is `test_an_intermediate_shortfall_row_blocks_the_standing_row`: every other reader reads `unverified`, evidence the newest row |
| 9 | Harness fake run | PASS | below |

## 9. Fake run (`schedule-smoke.json`, `--fake-model --minutes 3`, seed + harness on 8781/8181, then `analyze --allow-fake`)

Run ended `completed`, est. $0.0397 (synthetic); `analysis-FAKE.md/json` written.

- (a) `run.json declared_tools`: agentboard arm mcp = `whoami, get_queue, get_latest_status, get_status_history, publish_status` + local `fetch_store_page, report_belief`, 6494 chars (server has 17 tools, 19699 chars); independent arm 2 local tools, 1145 chars. PASS.
- (b) Per-agent turn intervals `[ts - wall_ms, ts]` from `wakes.jsonl` (16 rows: ab-1 3, ab-2 4, ab-3 4, ab-4 4, ind-1 1): 0 overlaps. Gate waits 290 / 795 / 517 ms; one admission deferral (ab-1 `first`). PASS.
- (c) No `violations.jsonl` written; every wakes row `violations: 0`; analyze table "violations: none" for all 5 agents; no `store_fetch_without_lease`. PASS.
- (d) The 4 held-turn wakes (ab-1 x2, ab-3, ab-4) with a publish in the turn: their beliefs rows all `published: true`, `fetched_store: true`, `observed_via: fetch`. PASS.
- (e) Model calls per turn: 13 turns with calls, mean 2.0, max 2 (3 coalesced turns made 0). PASS.
- (f) All 21 model (`source: llm`) belief rows carry `observed_price_minor`, `observed_in_stock`, `observed_goal_met`, `observed_via` (`fetch` / `status`); the 19 `code` rows carry the `goal_status` shape. PASS.
- (g) `AIza[0-9A-Za-z_-]{20,}` 0 hits; the 4 AgentBoard keys (`ab_` prefix, 55 chars), the operator token and any `ab_[A-Za-z0-9_-]{16,}` string: 0 hits over the whole run dir. PASS.

## 10. Docs consistency (no finding)

- DESIGN.md §10.1: the SEC-LT-21 "Built (T-222)" notes (a deferring `state_change` waits behind the held turn it started, never self-cancels; a held turn has its own `h:<slug>` slot; a `state_change` is not started beside a held turn) match `harness/loop.py` (`_start_turn`, `_preempt_state_change`: only a not-yet-`began` state_change on that queue is cancelled, never the current task). Every T-222 test named in §10.1 exists (`test_livetest_harness_gate.py` / `_recheck.py`). The original bullet text (item 3 "cancels ... if not began", test 8 "replaces ...") is explicitly marked as superseded where it matters; README "preempted" wording (cancels a non-held holder when the lease has < 60 s left) is correct.
- DESIGN_ADDENDUM §18.13.2/18.13.3 vs `policy.py`: `_ends_run` (disputed / rejected / `_candidate_shortfall`), pairwise `corroborates`, the run stopping at the first ending row (kept as the last row), the disputed-quorum-root rule (only the reader's own older rows stand across it), `needs_agreeing_run`, and `evaluate_goal(..., settings=)` as a required keyword all match; `status_service._agreeing_run_rows` loads `corroboration_scan_limit + 1` rows per platform only for platforms that need it.

## Notes

- **N-1 (ownership, info):** `graphify-out/cache/last_query_stamp` is modified (it was already modified before this gate; every read-only `graphify query` rewrites it). It is a tracked cache stamp, not graph data; whoever owns graphify-out may restore it before the commit. `graph.json` itself is unchanged and stale (2026-10-06, predates `examples/live_test`); the graph found nothing useful for this gate, so verification was done from source, logs and runs.
- Item 8 was done at the service layer (SQLite file, same code path as the API) rather than over HTTP; the HTTP-level path was exercised by the fake run (seed, publish, goal reads through the real MCP server).

---

# Gate T-225 (T-223 prompt + T-224 N agents), 2026-10-07

Verifier verifier-lt4 (claude-sonnet-5-5, /qa-only, report-only). HEAD `cb71f33` plus the uncommitted working tree. No source or test edit, no commit, no API call (`--fake-model`).

## Verdict: PASS (items 1-9); item 10 has three doc wording findings (G-1..G-3), no code mismatch

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | `uv run pytest -q` | PASS | 3185 passed, 17 skipped, 4 warnings (178 s) |
| 2 | `uv run --project examples/live_test pytest examples/live_test/tests -q` | PASS | 409 passed, 1 warning (14.5 s) |
| 3 | `node --test tests/test_ui_js/*.test.mjs` | PASS | 235 pass, 0 fail |
| 4 | Lint / types | PASS | root: `ruff check .` clean, `ruff format --check .` 219 files formatted, `mypy src tests` no issues in 174 files. Live-test project (own config, run in `examples/live_test`): `ruff check .` clean, `ruff format --check .` 40 files formatted; `mypy --config-file examples/live_test/pyproject.toml examples/live_test` (from the repo root, project env) no issues in 40 files |
| 5 | Locks | PASS | `git diff --stat -- uv.lock examples/live_test/uv.lock pyproject.toml examples/live_test/pyproject.toml` empty |
| 6 | Ownership | PASS | 31 changed paths (30 modified, 1 untracked `docs/live-test/runs/20261007T113608Z-smoke2/`), all under `examples/live_test/**`, `tests/test_livetest_*.py`, `docs/**`, `agent-logs/**` plus `graphify-out/cache/last_query_stamp`. 0 paths under `src/` |
| 7 | CONSENSUS_* | PASS | `livetest.env`: QUORUM_PCT 50, MAX_VALIDATORS 10, MIN_AGREE 2 = `src/agentboard/config.py` defaults (50 / 10 / 2); `profile.py` constants equal them |
| 8 | Prompts (T-223) | PASS | see below |
| 9 | Acceptance fake run N=10+1 | PASS | see below |

## 8. Rendered prompts (`system_prompt()` for an `ab` and an `independent` spec, real catalog, 2 products)

- `GOAL_RULE` appears exactly once in each arm's prompt, character-identical (`count == 1` for both), in the shared base prompt.
- Example numbers 1250 / 1300 / 1350 are in no catalog row (initial 8999 / 5999, targets 6999 / 4499) and no schedule file (3999 / 6499 / 8999); `grep -E "\b(1250|1300|1350)\b"` over `schedules/` and `store/` is empty. The example has a true, a false and an out-of-stock case.
- The independent prompt contains none of `AgentBoard`, `publish_status`, `source_url` (all False); its addendum is the 254-char "You work alone..." text.
- The AgentBoard addendum has the whitelist ("In publish_status send only queue_id, platform (`livetest-store`), price (a decimal string in whole units: price_minor 1250 is sent as "12.50"), currency, in_stock, observed_at and idempotency_key; leave every other field out (no source_url, promo or platform_ref)"), the conversion example, and "For a product you did not fetch, instead of the rule above: ...". Thinking is allowed ("Think briefly before acting ...").

## 9. Acceptance fake run (8781 / 8181, fresh DB `/tmp/claude-gate-t225/gate.db`, `seed --agents 10 --reset`, `schedule-smoke.json`, harness `--agents 10 --independent 1 --minutes 8 --cost-cap-usd 0.5 --agent-cap-usd 0.10 --confirm-spend --fake-model`, then `analyze --allow-fake`)

Run `3ceb730fdab1`, stop reason `completed`, 480 s, est. $0.1093 (synthetic), 37 model turns + 9 coalesced = 46 wake rows; `analysis-FAKE.md/json` written; `projected_cost_usd` banner 0.3102.

- Pre-flight (`preflight.json`): `members_count` 10 on both queues, `problems: []`.
- Overlap: 0 overlapping turns per agent, computed two ways (intervals `[ts - wall_ms, ts]` of the 46 `wakes.jsonl` rows over 11 agents; WAKE/OUTCOME pairs in `timeline.log`: max 1 open turn for every agent).
- Violations: no `violations.jsonl` written; every wake row `violations: 0`, `mismatches: 0`, `belief_mismatches: 0`; analyze table "violations: none" for all 11 agents; 0 `store_fetch_without_lease`; 0 violations of any other kind. Server and store logs: 0 error / locked / traceback lines.
- Kettle claim (`d3aecde6`, ab-1, t0 + 0.4 s): validators 9, required 5. Votes (verification claims by the validators) at t0 + 75.5 s (ab-7), 150.4 (ab-9), 225.4 (ab-6), 300.4 (ab-2), 375.5 (ab-3), i.e. 75.0 s per step; corroborated 375.1 s after the claim (375.5 s after the change), consensus state `corroborated`, agree 5. Lamp never opens a round (5999 > 4499): 3 regular turns, `no_validators`. Queue samples: kettle 6 assignments (1 regular, 5 verification), lamp 3 regular; 0 assignments without a publish.
- Agent order: summary.md per-agent table, analysis "Tokens by agent", "Detection quality per agent", and the `/v1/me` tables all list ab-1..ab-10, ind-1 (natural sort). `run.json`: `ab_agents` 10, `control_agent` and `arms.llm_polling_control` = `ab-10`. (The control was not seated as a validator in this run; in the coder's run ab-10 was, which only changes its turn mix.)
- Declared tools (`run.json`): AgentBoard 5 MCP (`whoami, get_queue, get_latest_status, get_status_history, publish_status`) + 2 harness (6494 chars); independent 0 MCP + 2 harness (1145 chars).
- Model calls per turn (37 ok turns): mean 2.0, max 2 (AB mean 2.0 over 34, independent 2.0 over 3; the fake model, so this is not evidence about a real model).
- Break-even table: 3 rows (raw / fresh / $) with the added columns T_regular, T_verification, q = 5, N* gated / ungated consensus-scaled (raw 2 / 3). Fake numbers, meaningless.
- `run.json` `expected_consensus`: members 10, validators 9, required 5, round_seconds_est 375, step_seconds_est 75, fits_run true.
- Secrets: 0 hits for `AIza[0-9A-Za-z_-]{10,}`; 0 hits for each of the 10 seeded AgentBoard keys (full value and 12-char prefix) and the operator token prefix, over the 51 files of the run dir plus the server, store, seed, harness and analyze logs.
- Servers: AgentBoard PID 75217 (wrapper 75213), store PID 75216 (wrapper 75214); killed by PID; ports 8781 / 8181 verified free.

## 10. Docs spot-check

- README 3b command (and SMOKE.md N = 10 variant, DESIGN 11.4 smoke line) matches the user's choice: `--agents 10 --independent 1 --minutes 8 --cost-cap-usd 0.5 --agent-cap-usd 0.10 --confirm-spend`, store with `schedule-smoke.json`, consensus at the server defaults. PASS.
- DESIGN 10.4 matches the prompt text (rule wording, whitelist, decimal conversion, "instead of the rule above", test names). PASS apart from G-3.
- DESIGN 11 matches the code (`MAX_AB_AGENTS` 12, `CONSENSUS_*` 50/10/2, `CONSENSUS_STEP_SECONDS` 75, `consensus_required_for`, `--agents`, `--control-agent last|none|ab-K`, `ab_agents` / `control_agent` / `expected_consensus` in `run.json`, natural sort, scaled break-even, 8-min run measured 375.1 s vs modelled 375 s). PASS.

### Findings (documentation only, no code impact)

- **G-1:** README 3b heading ("recommended pending the owner's choice"), `docs/live-test/SMOKE.md` line 37 ("recommended pending the owner's choice") and the README 3b text still read as undecided; the user has chosen the defaults and the 8-minute smoke. Reword to "chosen by the owner, 2026-10-07".
- **G-2:** DESIGN 11.2 ends with "This needs the user's choice (question in the T-224 report)" and the section intro says "Design only; implementation starts after T-223 lands". Both are stale (decided, implemented).
- **G-3:** DESIGN 10.4 "Prompt sizes" (base 1761, `ab_addendum` 1640, independent addendum 254, AB system 3403, independent system 2017) predates CR-LT-51/52. With the same 2-product test config (`tests/support.PRODUCTS`, `QUEUES`) the code now renders base 1828, `ab_addendum` 1721, independent addendum 254, AB system 3551, independent system 2084. Update the numbers.

### Observation (not a finding)

- The start-up banner prints `projected~$0.31` for the 8-minute N = 10 run while DESIGN 11.2 and README 3b quote about $0.14 (fake estimate $0.109). The coder's log already notes the projection is the coarse, conservative estimate; both are far under the $0.50 cap.
