# fixer-7 log — T-115 (DR-1, DR-2, DR-10, DR-11, coverage, stale text)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## Session notes
- 2026-09-30 17:32 SGT: resumed after usage-limit cut-off. No fixer-7 log and no source edits existed at resume
  (verified: nothing under src/ tests/ examples/ README/.env.example newer than fixer-6's log) -> starting from scratch.
  No processes of mine alive (checked ps for 8797/8795).
- ADDENDUM §17 "Amendments after the MVP build" verified present with rows M-1..M-16 (complete; no reconstruction needed).


## DR-10 (config) — DONE (code+tests; README/docs text pending)
- `config.py`: removed `min_lease <= min_interval`; added E-1..E-4 (exact spec messages) via `_trust_model_problems()`, `min_possible_lease_seconds`
  property, `config_warnings()` (W-1..W-4), `get_settings()` logs one `config.warning` each; `rotation_downtime_recovery` field added (DR-2).
- `.env.example`: notes for the new checks, `ROTATION_DOWNTIME_RECOVERY=true`, `WEBHOOK_HOST_*` COMMENTED OUT (otherwise copying the file to `.env`
  would trigger W-4 with defaults; `test_documents_every_setting` regex accepts commented keys, `test_example_values_equal_the_defaults` still green).
- tests: `tests/test_config.py` (+TestTrustModelValidators, TestConfigWarnings; the 400/600 case moved from the reject table to a valid-case test). 115 passed.
## DR-11 (admin CLI) — DONE
- `admin.py`: recompute notice only for `disable-agent`; no `init_models`; `_check_database` (in-memory / missing file / other backend masked URL),
  `database: <abs path>` on stderr, `OperationalError "no such table"` -> "not an AgentBoard database (no agents table)" exit 1; `_execute()` split out (PLR0911).
- tests: `tests/test_admin_cli.py` (+TestDatabaseSafety; fixer-6's "first run creates the schema" test replaced by an existing-empty-schema test,
  other in-process/subprocess tests now create the DB first). Fail-first: with the old `init_models`/notice restored 8 of the new tests FAIL, 26/26 pass fixed.
## DR-2 (startup lease recovery) — DONE
- New: `models/server_heartbeat.py` (+export, `ROTATION_HEARTBEAT`), `rotation/recovery.py` (`recover_after_downtime`, `write_heartbeat`, `read_heartbeat`,
  `RecoveryResult`), `tick.py` (heartbeat at end of every `run_tick_once` in its own session, failure logged not raised; `RotationTicker.stop()` writes it after
  the loop exits), `wiring.lifespan` (recovery after `_resolve_sessionmaker`, before `tick.start`), config `rotation_downtime_recovery`.
- tests: `tests/test_rotation_recovery.py` (15): heartbeat writer, pause + no miss + tick charges none, control (no recovery -> newcomer quarantined = the DR-2
  defect), REST publish after recovery, lease expired before heartbeat untouched, no row/future row/switch off, idle+archived untouched + 3 batches, bound
  <= now+tick+lease, create_all upgrade of an old-schema file DB (existing data kept), lifespan ordering + fresh DB no-op.
- Deviation: spec test 2/3 "fail before" is represented by the control test (`without_recovery_...`) since recovery is new code (no pre-existing function to fail).
  The REST pre-check "publish refused without recovery" was dropped: the request path itself lazily advances the queue and charges the miss (DR-2 applies there
  too), so the test would mutate state; recovery-before-serving is guaranteed by lifespan ordering (tested).
## DR-1 (turn signal) — code+tests DONE; llms.txt/README/demo agent/console pending
- `policy.poll_after_seconds` + `PollInput` (pure); `api/schemas.py` `MembershipWorkerOut`, `MembershipSummary.worker`, `MeResponse.server_time`/`poll_after_seconds`;
  `ops.get_me(active_only, now, settings)` -> `_membership_worker` (constant query count: one TaskQueue select for the page, +1 StatusUpdate select only when the caller
  holds a queue with a pending verification); `agent_service.memberships_page(active_only)`; REST `/v1/me?active_only`; MCP `whoami(active_only: StrictBool)`.
- `/v1/me` does NOT advance rotation (tested: rotation_version unchanged) -> stored state, <= 1 tick lag (documented in field docs/route description/llms.txt).
- tests: `tests/test_me_worker.py` (27). Existing parity tests `test_reads_return_byte_identical_results` and `test_whoami_is_paginated_with_the_rest_shape`
  (tests/test_mcp_tools.py) compare REST vs MCP /v1/me byte for byte; `server_time`/`*_seconds` tick between two calls, so they now freeze `agentboard.api.operations.utcnow`
  via monkeypatch before the two calls (comparison stays byte-identical; not weakened).
- DR-1 docs: `/llms.txt` polling guidance replaced with the spec text (TAKING TURNS etc.), "ANY member" not_newer wording, status/latest poll line, webhook-events note
  (0.3); cap: 10000 -> now 9968 chars (had to trim ~400 chars elsewhere: removed marketing tail of the intro, the Scope-boundary `source_url ... never fetched`
  sentence (the Security paragraph still says never fetch source_url), "If you are NOT the assignee" bullet, shortened browse/history/error-code lists, `Read the
  effective ... on the queue` sentence). New test `test_turn_taking_guidance_matches_the_turn_signal`. README: Taking turns paragraph, webhook events note (0.3),
  Postgres wording (0.1), open paths (0.2), fast demo 3 vars, CLI section, restart-safe production bullet, startup-check note. Demo agent code NOT changed (spec has
  no demo-agent change; it polls the queue every 5 s against a 30 s lease and works); demo README notes the production pattern. docs/UI.md:124 and
  operations.py comment (`retried on a lost race`) fixed.
- Console: `lib/model.js` tolerant reader for `memberships[].worker` (state/isMyTurn/turnKind/leaseExpiresAt/leaseRemainingSeconds/verifyPlatform/nextCheckDue*) and
  `me.serverTime`/`pollAfterSeconds` + JS test (node 99/99). NO view change: My agent already gets rotation per queue from queue detail, and there is no me-view test harness.
## Fast demo (live) — DONE
- Server: `DATABASE_URL=sqlite+aiosqlite:///<scratchpad>/demo.db PORT=8797 QUEUE_MIN_INTERVAL_SECONDS=30 DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30 uv run python -m agentboard.main`
  (PIDs 47999 uv + 48001 python; both stopped by literal PID; graceful shutdown wrote the heartbeat). No `config.warning` in the server log (3 vars = silent).
- `uv run python -m examples.demo_agent --base-url http://127.0.0.1:8797 --agents 2 --seed 42` -> exit=0: "queue interval=30s lease=30s (server-derived)", 4 mock retailer visits,
  creator check, verification turn by agent-2 (corroborated), price drop, both agents MOCK PURCHASE once (goal_status=met), both left. Output kept in the final report.
## Startup-robustness finding
- `tests/test_ui_integration.py::test_integration_headers_not_overwritten` boots `create_app()` on the default `./agentboard.db` (stale pre-`archived_at` schema at the repo root). A crashing
  recovery made it fail at lifespan, so recovery reads only 3 columns and `wiring` runs it best-effort (`rotation.recovery_failed` logged, server still starts). Side effect: the
  stale repo-root `agentboard.db` gained a `server_heartbeats` table from create_all (dev artifact; not deleted).
## Gate (final)
ruff check: All checks passed! | ruff format --check: 123 files already formatted | mypy src: no issues (66) | mypy tests examples: no issues (57) | node 99/99 |
coverage (project config, greenlet+thread): operations 100 %, queues 100 %, status 100 %, admin 97 % (TOTAL 97 %), 1862 passed/17 skipped | suite x2: 1862 passed, 17 skipped, 0 failed (both).
Processes started and still alive: none (server 47999/48001 stopped).
