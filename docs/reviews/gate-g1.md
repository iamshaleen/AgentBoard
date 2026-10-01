# Gate G1 — whole-tree functional gate + per-task acceptance checks

Verifier: verifier-g1 (assigned Sonnet 5.5, ran `claude-sonnet-5-5`), 2026-09-30, tree after fixer-8 (T-116/T-117/T-119).
Scope: functional only (security phase deferred: no attack scripts, fuzzing or pip-audit). Repo read-only except the
root `agentboard.db`, renamed for T-119 and restored (159744 bytes, mtime 1790762179, identical before and after).
Scratch/evidence: `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/g1/`
(`static.txt`, `suite{1,2,3}.txt`, `cov.txt`, `targeted.txt`, `t116.out`, `t115*.py`, `t70.py`, `load_*.txt`, `t118.out`).
Live checks used port 8781 only, temp DBs, each server started as the venv `python` (exact PID) and stopped by that PID.

## Part 1 — whole-tree gate: PASS

| Check | Result |
|---|---|
| `ruff check .` | All checks passed |
| `ruff format --check .` | 127 files already formatted |
| `mypy src` / `mypy tests examples` | 0 errors (68 / 59 files) |
| `node --test "tests/test_ui_js/*.test.mjs"` | 99 pass / 0 fail |
| Fresh-interpreter import of every `agentboard` module | 68 modules, 0 failures |
| Whole suite x3 (`uv run pytest -q -p no:cacheprovider`) | 1896 passed / 17 skipped / 0 failed, three times (65.97 s, 64.91 s, 68.02 s) |
| Skips | exactly 17, all `DEFERRED security phase: BL-1`, all in `tests/test_rotation_simulation.py` |
| Coverage (project config) | TOTAL 97.28 % (`fail_under = 85` met), 1896 passed / 17 skipped; no module < 85 % (lowest: `schemas/money` 86, `rotation/tick` 88, `services/agent_service` 90, `main` 91, `security/buckets` 91) |
| Wheel | builds (`uv build --wheel` in scratch copy); 43 `ui/static` files in the wheel = 43 in `src`, templates included |
| Hygiene | `TODO|FIXME` in src/tests/examples/README/docs (excl. gate reports quoting the grep): 0; `except ImportError` in `src`: 0; `innerHTML|insertAdjacentHTML|outerHTML` in `ui/static`: 0; zero-byte files: only `examples/__init__.py`, `tests/__init__.py`, `src/agentboard/py.typed`, `src/agentboard/api/__init__.py` (legitimate markers) |
| `.env.example` vs `Settings` | all 67 fields covered, 0 extras (`ENABLE_API_DOCS`, `WEBHOOK_HOST_MAX_INFLIGHT`, `WEBHOOK_HOST_RATE_PER_MINUTE` are intentionally commented out) |
| Root DB untouched by the suite | mtime/size unchanged after all runs |

## Part 2 — per-task verdicts

| Task | Verdict | Evidence |
|---|---|---|
| T-104 | **PASS** | `api/operations.py::load_queue` (lines 121-136) has no retry (only a docstring sentence "no retry is needed here"); no `TestConcurrentAdvanceRetry` / `_ADVANCE_ATTEMPTS` anywhere in `src`/`tests`; `TestConcurrentAdvance` (tests/test_rest_api.py:1292) run 20 times in 20 separate pytest processes: 20/20 green. `pyproject.toml` `[tool.coverage.run] concurrency = ["greenlet", "thread"]` present. Project-config coverage: operations 100 %, queues 100 %, status 100 %, admin 96 % (owner reported 97-98; all >= 85). README Known limitations lists the unused `WEBHOOK_HOST_*` settings, console size and the CLI/S-007 bullets; `strings.js:116` help copy now says "at most 12 requests a minute (about 10 % of the default read limit of 120 a minute)". Console size now measures 231,897 bytes JS+CSS (README says "about 225 KB": still "about", drifting). |
| T-106 | **PASS (code/docs); visual UNVERIFIED by me** | `views/queue.js:431` `tableClass: 'hooks'`; `styles.css:251` `.table-scroll--hooks { container-type: inline-size; container-name: hooks }`, `@container hooks` rules at 259-262 (17/26/34/48 rem); Details via `deliveryDetails` (queue.js:91) with text nodes/`facts()` only; `innerHTML|insertAdjacentHTML|outerHTML` in `ui/static` = 0; JS tests 99/99 incl. hooks class + hostile error text; `tests/test_ui_static_lint.py::TestDeliveriesTableLayout` in the green suite. I did not run a browser (functional gate); fixer-6's CDP width measurements at 320/375/768/1280 remain owner-reported. |
| T-110 | **PASS** | README "Operator CLI" section matches post-T-116 behaviour and I confirmed it live: CLI does not recompute, only `disable-agent` enqueues a `queue_param_refresh` row, tick applies the server's rule, `enable-agent` touches no queue, no notice on stderr, CLI refuses missing/in-memory/non-AgentBoard DB. |
| T-114 | **PASS with doc errors** (routed, see list below) | 15 claims spot-checked (below), `docs/INDEX.md` 24 links + ARCHITECTURE 7 links + ADDENDUM 3 links all resolve; ARCHITECTURE banner table present and its factual claims hold except "20 operations". Line-number references in ADDENDUM/§17 are stale after T-115..T-117 edits (behaviour is right). One stale factual sentence (§2 validators). |
| T-115 | **PASS** | Live (8781, `t115.db`): `GET /v1/me?active_only=true` returns per-membership `worker` (state, is_my_turn, turn_kind, assigned_at, lease_expires_at, lease_remaining_seconds, verify_*, next_check_*, check_interval_seconds, lease_seconds), top-level `server_time` and `poll_after_seconds` = 100 (= lease 300 // 3); creator has `is_my_turn: true` immediately; second member `false`; after leave: excluded by `active_only`, `worker: null` in the default listing; `active_only=maybe` -> 422; MCP `whoami(active_only=true)` (real MCP client, 19 tools) equals REST field for field except the time-derived ones. Heartbeat row written by the tick and again at graceful stop. Downtime recovery live: stopped, waited 25 s, restarted -> running lease moved 10:37:40.61 -> 10:38:16.12 (+35.5 s = measured downtime), `assigned_at` unchanged, `rotation.downtime_recovered downtime_seconds=35 leases_extended=1`. Targeted tests (test_rotation_recovery, test_me_worker, test_admin_cli, test_config, test_parity, test_mcp_tools, ...): 347 passed. Validators: env with `VERIFICATION_RECHECK_SECONDS=60 CLOCK_SKEW_SECONDS=120` / `CORROBORATION_WINDOW_SECONDS=1000` / `ROTATION_TICK_SECONDS=100` / `MAX_OBSERVATION_AGE_SECONDS=100` each fail Settings with exactly the E-1..E-4 messages of SPECS_T115 §3 (E-2 shows "(= 1565)", E-3 "100 s at QUEUE_MIN_INTERVAL_SECONDS=300"); `QUEUE_MIN_LEASE_SECONDS=400 QUEUE_MAX_LEASE_SECONDS=800` (min_lease > min_interval) is accepted (old rule removed); W-4 warning fires for `WEBHOOK_HOST_MAX_INFLIGHT`; defaults: no warnings. Admin CLI: nonexistent path -> `error: database file not found: ...` rc 1, file NOT created; `sqlite+aiosqlite://` and `:memory:` -> "in-memory database; nothing to administer" rc 1; a SQLite file without AgentBoard tables -> "is not an AgentBoard database (no agents table)" rc 1 and no table added. `/llms.txt` = 9990/10000 chars, coherent after the trimming (turn-taking section, create response `worker` claim is true: `CreateQueueOut(QueueOut)` has `worker`). |
| T-116 | **PASS** | Live (8781, `t116.db`, PIDs 53701, 53702 stopped): defaults -> 900/300; restart with `DEFAULT_CHECK_INTERVAL_SECONDS=1200 QUEUE_LEASE_DIVISOR=2` -> queue detail 1200/600 (log `queue.params_recomputed_at_startup queues=1 changed=1`); `python -m agentboard.admin disable-agent` with a different env (`DEFAULT=300 QUEUE_MAX_INTERVAL=600 DIVISOR=3`, would give 600/200): stored params stayed 1200/600, exactly 1 `queue_param_refresh` row, no `QUEUE_` text or notice on stderr; after one tick (`ROTATION_TICK_SECONDS=60`) stored 3600/600 (server rule: remaining vote 3600, lease min(3600, clamp(1800, 60, 600))), refresh table empty. |
| T-117 | **PASS** | `tests/test_auto_leave.py` + `tests/test_flags.py` green (in the 347). `flag_service._eligible_flaggers` (flag_service.py:69-99) counts memberships that are active, agent not disabled, not quarantined (`policy.eligible_filter`), `joined_at <= update.created_at`, excluding the publisher's own membership; the flagging member is always counted (documented deviation); `policy.dispute_threshold` = `max(1, min(E, max(2, ceil(E*25/100))))`. `config.py:77` `auto_leave_quarantine_level` default 4 (`ge=0`), `.env.example:63` `AUTO_LEAVE_QUARANTINE_LEVEL=4`, `state_machine.py:373` `if limit and level >= limit` (0 disables); tests `test_the_fourth_consecutive_quarantine_removes_the_member`, `test_zero_disables_auto_leave`, `test_config` default==4 and 0 accepted. |
| T-119 | **PASS** | With the repo-root `agentboard.db` renamed to `agentboard.db.g1away`: `tests/test_ui_integration.py` 1 passed; no `agentboard.db` recreated (listing before/after); renamed back (159744 bytes, mtime unchanged). `grep agentboard.db tests`: only tmp_path files. The whole suite x3 and the coverage run also left the root DB untouched. |
| T-109 (partial) | **PASS** (`claude mcp add` not run, stays OPEN-USER) | Scratch copy (excl. `.venv`, `graphify-out`, `*.db`): `uv sync` OK, `cp .env.example .env` OK, Fernet key generated with the documented command and pasted, `python -m agentboard.main --help` starts nothing and prints usage, launch with `PORT=8781` -> `/healthz` 200, `/llms.txt` 9990 chars; stopped by PID. No README error found in these steps (README lists `uv sync` before `cp`; both orders work). Minor UX note: the admin CLI against an unreachable Postgres URL prints a raw `OSError` traceback. |
| T-118 | **MEASURED (numbers below); documentation part NOT done** | The README has no capacity-envelope/ops note yet (acceptance: "documented in README ops notes") -> needs a docs task; DESIGN_ADDENDUM §16.4 still says "Real-scale numbers are not measured (T-118)". |

### T-118 numbers (SQLite, `BEGIN IMMEDIATE`, one uvicorn process, temp DB per run, 127.0.0.1)

Method: `load.py` (httpx asyncio). Each of N agents registers, get-or-creates one of N/5 queues (5 members per queue), then loops:
`GET /v1/me?active_only=true`, sleeps `poll_after_seconds` (+-10 % jitter), `GET /v1/queues/{id}/status/latest` every poll;
when `worker.is_my_turn`: `GET /v1/queues/{id}` + `POST /v1/queues/{id}/status` (with Idempotency-Key). Window = 120 s of load (~130 s wall,
the last sleep finishes). "fast" profile = the documented demo vars (`QUEUE_MIN_INTERVAL_SECONDS=30 DEFAULT_CHECK_INTERVAL_SECONDS=30
CLOCK_SKEW_SECONDS=30` -> lease 30 s -> `poll_after_seconds` 10 s); "default" = shipped defaults (lease 300 -> poll 100 s).
`RATE_LIMIT_REGISTER_PER_HOUR=100000` on every run (register from one IP); the stress run also set `RATE_LIMIT_GENERAL_READ_PER_MINUTE=1000000`
and `RATE_LIMIT_PUBLISH_PER_MINUTE=1000000` (otherwise 1 s polling would hit the 120/min read limit); no other overrides.

| Run | Agents | Poll cadence | Steady requests | req/s | p50 | p95 | p99 | max | non-2xx / locked / 5xx |
|---|---|---|---|---|---|---|---|---|---|
| fast, N=10 | 10 | 10 s | 262 | 2.0 | 9.5 ms | 15.9 ms | 87 ms | 147 ms | 0 / 0 / 0 |
| fast, N=50 | 50 | 10 s | 1318 | 10.1 | 7.1 ms | 66.2 ms | 194 ms | 540 ms | 0 / 0 / 0 |
| fast, N=100 | 100 | 10 s | 2622 | 20.0 | 5.9 ms | 111.2 ms | 247 ms | 737 ms | 0 / 0 / 0 |
| default, N=100 | 100 | 100 s | 440 | 2.0 | 43.3 ms | 266.9 ms | 553 ms | 661 ms | 0 / 0 / 0 |
| stress, N=100 | 100 | ~1 s (poll x0.1) | 23804 | 196.6 | 3.3 ms | 28.1 ms | 124 ms | 688 ms | 0 / 0 / 0 |

Per endpoint (fast N=100): `me` p50 5.8 / p95 139 ms, `latest` 5.8 / 106 ms, publish (78) 9.0 / 94 ms, queue detail (78) 5.4 / 113 ms. Stress: `me` 2.9 / 33 ms, `latest` 3.4 / 27 ms.
Server logs of every run: 0 occurrences of "locked", 0 HTTP 500, 0 `ERROR` lines. Server after the stress run: RSS 118 MB, 45.7 s CPU over ~140 s (about 1/3 of one core).
Interpretation and caveats:
- With agents following the documented polling rule the load is tiny (N=100 fast profile = 20 req/s; N=100 at defaults = 2 req/s). Sustained 197 req/s (100 agents polling every second, i.e. 10x more often than documented) still gave p95 28 ms and zero errors: the single-writer lock is not the bottleneck at these sizes; the ceiling was not reached.
- The p95/p99 tails at low rates (and the odd 43 ms p50 of the default N=100 run) come from the synchronised start: all agents begin polling in the same instant, so the first cycle is a burst of ~2N requests serialised behind the write lock (max 0.5-0.7 s). In the default run the window contains only about 1.3 poll cycles, so the burst dominates the statistics. It is a worst case, not a steady-state number.
- verifier-g2 ran a live demo on 8782 concurrently on the same machine, so absolute latencies include some CPU contention.
- Not tested: multiple hosts/processes (out of scope), webhook fan-out under load, a large database (retention/archive batches > 5 s would still cause `database is locked`, ADDENDUM §16.4).

## Doc errors found (route to T-120)

1. `docs/DESIGN_ADDENDUM.md:362` (§2 Knobs): "Settings validators: ... `min_lease <= min_interval` ..." is stale; T-115 removed that validator (M-19 says so; verified live: min_lease 400 > min_interval 300 is accepted).
2. Line-number references stale after T-115..T-117 edits (behaviour described is correct): `state_machine.py:228-232` (pruned-pointer clear, now ~251), `:254-260` (D-cursor, now ~273-279), `:264-271` (verification_skipped, now ~285-290), `:313-464` (`advance_rotation`, now `_compute_plan`/`advance_rotation` at 389-548), `api/operations.py:519` (creator advance, now ~623), `config.py:121-122` (`WEBHOOK_HOST_*`, now 126-127), `policy.py:263-284` (`corroborates`, now ~305), `flag_service.py:180-186` RETURNING (now ~204) and `:66-80` (`_eligible_flaggers`, now 69-99), `admin.py:61, 222-227`. Sections/rows affected: §1.4, §1.5 (create bullet), §6.2, §16.5, §17 M-1, M-2, M-6, M-8, M-9, M-10, M-13. `membership_service.py:164-189`, `db.py:92-144`, `ui/routes.py:134-147`, `app.py:572-573`, `mcp_server/server.py:251-254` are still right.
3. `docs/DESIGN_ADDENDUM.md` §16.3(2): "the request-level retry in `load_queue` ... is being removed (T-104, register D7)" - it is removed (tense); §16.4 "Real-scale numbers are **not measured** (task T-118)" needs the T-118 table once documented.
4. `docs/ARCHITECTURE.md:27,612` and `docs/FIX_PLAN.md:285` say "20 operations"/"20 REST": the live OpenAPI has 19 `/v1` operations (23 with `/healthz`, `/`, `/queues/{id}`, `/llms.txt`), MCP 19 tools.
5. `/llms.txt` "Auth (required on every endpoint except register, /healthz, /llms.txt)" omits `/ui/**`, `/openapi.json`, `/docs`/`/redoc` (dev), MCP `initialize`/`tools/list` that ADDENDUM §7.0 and README correctly list (harmless: none serves board data; verified live: `/`, `/queues/x`, `/v1/*` -> 401, `/mcp` GET/DELETE -> 405, `/docs` 200 in dev and 404 in prod).
6. README Known limitations: "about 225 KB" console size; current JS+CSS is 231,897 bytes (233,158 with html/svg).
7. README has no T-118 capacity-envelope note (see T-118 row).
8. Low: `rotation.downtime_recovered` is logged at WARNING with `downtime_seconds: 0` after an immediate graceful restart (noise, no defect).

### T-114 claims spot-checked (all hold unless noted)
1 §1.4 pruned pending update -> pointer cleared, Regular turn (`state_machine.py:250-251`); 2 §1.4 verification turn does not move the cursor (`:273-279`); 3 §1.5 `rotation.verification_skipped` branch (`:290`); 4 §1.5 `rotation.no_members`/`no_eligible_member` (`:307`, `:324`); 5 §1.5 join wake-up rule `_wake_and_advance` (`membership_service.py:164-189`, exact); 6 §1.5 creator assigned at once (live: `is_my_turn true` in the create response; line refs stale); 7 §1.11 heartbeat table, recovery, `ROTATION_DOWNTIME_RECOVERY` (live); 8 §2 startup recompute + refresh table + CLI no-recompute (live); 9 §2 validators sentence (**stale, doc error 1**); 10 §3.5 threshold formula and live-member rule (`policy.py:339-348`, `flag_service.py:69-99`); 11 §7.0 open-path list (live, prod and dev); 12 §16.1 `BEGIN IMMEDIATE`, `busy_timeout=5000`, WAL, listeners only for SQLite (`db.py:92-144`); 13 §6.2/M-10 `WEBHOOK_HOST_*` read nowhere except the W-4 warning (`config.py:309`); 14 §16.5 `asyncpg` at `pyproject.toml:12`; 15 §1.9 sim partly implemented: 17 skipped, all BL-1 (suite output); 16 ARCHITECTURE banner: 19 MCP tools (live), "20 operations" (**doc error 4**), §20 A-1 exists (`ARCHITECTURE.md:931`).

## Processes
At the end of the run no process of mine is alive and 8781 is free. Stray-process scan (`ps` + `lsof`, before/during the load runs): only verifier-g2's processes (PIDs 51065/51067 `agentboard.main` on 8782; `g2/runB.sh` 51249, `demo_wrap.py` 51253/51254, `g2/poll1.py` 51337). No headless Chrome, node, pytest or stub processes from anyone else. My PIDs (all stopped): quickstart server 51378/51382; t116 53701, 53702; t115 53994 + restart; t70 55422, 55423; load runs 54151, 54391, 54545, 54700, 54918.
Files written by tooling in the repo tree: `.coverage` (coverage run) and `.mypy_cache/` (mypy); both are tool output, not source.

## Overall verdict
Part 1 PASS. T-104, T-110, T-115, T-116, T-117, T-119, T-109 (partial) PASS; T-106 PASS on code/docs (visual layout not re-measured by me); T-114 PASS with the doc errors above (all documentation, none in code); T-118 measured, documentation of the envelope outstanding. No functional failure found.
