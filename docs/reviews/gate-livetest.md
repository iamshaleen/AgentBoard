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
