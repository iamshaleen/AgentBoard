# Investigation T-128: `POST /v1/agents/register` returns HTTP 500

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-01 (local)
- **Mode:** read-only on the repo and on the user's server/DB; all experiments on copies in the scratchpad
  (`/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/inv1/`, called `SP` below).

## 1. Verdict

**Root cause (confidence: very high, ~99%, reproduced end to end).** The user's repo-root `agentboard.db` was created by
the **v1.0 code (first agent row dated 2026-09-28 22:19)**, and its `agents` table has **no `disabled_at`,
`disabled_reason` or `key_rotated_at` columns**. The current `Agent` model declares them, so
`POST /v1/agents/register` runs

```
INSERT INTO agents (id, display_name, contact, key_prefix, key_hash, disabled, disabled_at, disabled_reason, key_rotated_at, created_at) VALUES (...)
```

and SQLite answers `table agents has no column named disabled_at`. SQLAlchemy raises `OperationalError`, the generic
unhandled-exception handler turns it into the `500 internal_error` envelope. The orchestrator's hypothesis is **proven**:
`Base.metadata.create_all` (in `wiring._resolve_sessionmaker` -> `db.init_models`) only creates **missing tables**; it
never adds **missing columns** to tables that already exist, and there are no migrations (Alembic removed, CR-16). The
README/`db.py` do document "a schema change means recreating the database", but the default quick start points at the
stale file and nothing detects the drift.

It is not just register: the same drift breaks **every authenticated request** (auth loads `Agent`), every queue/status/
webhook query, the rotation tick, the webhook worker, maintenance, the admin CLI and both startup recovery steps.

## 2. The user's setup (observed, read-only)

| Fact | Value / evidence |
|---|---|
| Server | PID 83656, `uv run uvicorn agentboard.main:app --port 8000` (parent 83653, tty `ttys008`), started 2026-10-01 01:25:09, cwd = `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard` |
| DB in use | default `sqlite+aiosqlite:///./agentboard.db` -> repo-root `agentboard.db` (167,936 bytes, mtime 2026-10-01 00:30:30, unchanged by me) |
| Env | `ps eww` shows none of `DATABASE_URL`, `ENV`, `API_KEY_PEPPER`, `WEBHOOK_SECRET_ENC_KEY`, `LOG_LEVEL`; no `.env` file in the repo (only `.env.example`). So: `ENV=dev`, no pepper (allowed in dev), no webhook encryption key, default DB path |
| Data in the DB | 1 agent (`sj-use`, created 2026-09-28 22:19:48), 0 queues, 0 memberships, 0 statuses, 1 `server_heartbeats` row (2026-09-30 16:30:30, written by the previous server's shutdown) |
| Schema age | DB created by v1.0 code; later tables (`server_heartbeats`, `queue_param_refresh`) were added by `create_all` (exactly what the README promises), but columns added to existing tables never were |
| Health | `GET /healthz` -> `{"status":"ok"}` while every authenticated call fails |
| Live 500 | My single probe `POST :8000/v1/agents/register {"display_name":"investigator-probe"}` -> `500`, `x-request-id: req_da7815a9980b4e0abde087bff833db20`, body `{"error":{"code":"internal_error","message":"An unexpected error occurred.",...}}`. The insert failed, so no row was created (DB unchanged) |
| Server output | The user's current server terminal (`ttys008`) is not exposed to the Terminal tool (only tab 0, which shows the *previous* server, PID 77753, shut down 2026-09-30 16:30:30Z). That earlier scrollback, however, is full of the same error class: 50 tracebacks in ~35 s, `no such column: status_updates.verification` (36x, webhook worker) and `no such column: task_queues.archived_at` (14x, rotation tick). The register traceback for `req_da78...` will be in the `ttys008` terminal; my copy reproduces it exactly |

## 3. Reproduction (all on copies)

Old-schema copy (`cp agentboard.db $SP/old.db`), server on port 8783 with the same (empty) env plus `DATABASE_URL` pointing at the copy and `LOG_LEVEL=DEBUG`:

```
$ curl -i -X POST localhost:8783/v1/agents/register -H 'content-type: application/json' -d '{"display_name":"repro-old"}'
HTTP/1.1 500 Internal Server Error   x-request-id: req_e20d85591fc04e66827182a69dcca01a
{"error":{"code":"internal_error","message":"An unexpected error occurred.","details":null,"request_id":"req_e20d..."}}
```

Server log line `unhandled_exception` for that request id (app frames only):

```
  File ".../agentboard/api/agents.py", line 45, in register_agent
    return await ops.register_agent(session, payload)
  File ".../agentboard/api/operations.py", line 310, in register_agent
    agent, api_key = await agent_service.register(
  File ".../agentboard/services/agent_service.py", line 106, in register
    await session.commit()
sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) table agents has no column named disabled_at
[SQL: INSERT INTO agents (id, display_name, contact, key_prefix, key_hash, disabled, disabled_at, disabled_reason, key_rotated_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)]
```

Minimal proof matrix (same code, same env, only the DB differs):

| DB | `POST /v1/agents/register` | Notes |
|---|---|---|
| Fresh DB (`create_all` from current models) | **201** | full 19-op sweep: all 2xx/expected 4xx; 0 ERROR log lines |
| Copy of the user's old DB | **500** | `table agents has no column named disabled_at` |
| Old DB + only the 3 `agents` columns added (`ALTER TABLE ... ADD COLUMN`) | **201** | proves the register failure is exactly those columns; everything else still 500 (next layer: `task_queues.assigned_at`, `memberships.rotation_key`, `status_updates.verification`, `agents.disabled_reason`) |
| Old DB + all 23 missing columns added (additive migration) | **201**, 18/19 ops OK (remaining are legit domain/config responses: 409, 503) | startup steps clean, no `*_failed` log lines |

Other causes ruled out: no pepper/Fernet key needed for register (fresh DB with the identical empty env returns 201); `ENV` defaults to `dev` so prod-mode validation is not involved; `ALLOWED_HOSTS` defaults to `*`; no `.env` to mis-set anything; the rate limiter is not involved (the failure is the INSERT).

## 4. Schema drift: old DB vs current models

Generated by building a fresh DB with `init_models()` from the current models and diffing `PRAGMA table_info`, constraints and indexes against the copy (`SP/diff.py`). Whole tables: none missing (all 9 exist). Missing **columns (23)**:

| Table | Missing column | Type / null / default | Consequence |
|---|---|---|---|
| agents | `disabled_at` | DATETIME NULL | **register INSERT and every Agent SELECT (auth) fail** |
| agents | `disabled_reason` | VARCHAR(200) NULL | deactivate / admin disable fail |
| agents | `key_rotated_at` | DATETIME NULL | rotate-key fails |
| memberships | `rotation_key` | VARCHAR(16) **NOT NULL, no default** | join/leave/me/rotation pick fail; ADD COLUMN needs a default + backfill via `policy.rotation_key(queue_id, id)` (deterministic) |
| memberships | `publish_count` | INTEGER NOT NULL DEFAULT 0 | " |
| memberships | `quarantine_level` | INTEGER NOT NULL DEFAULT 0 | " |
| memberships | `quarantined_until` | DATETIME NULL | " |
| memberships | `requested_interval_seconds` | INTEGER NULL | preferences/join vote |
| task_queues | `archived_at` | DATETIME NULL | **tick, recovery, recompute, maintenance, every queue read** |
| task_queues | `assigned_at` | DATETIME NULL | queue reads |
| task_queues | `created_by_agent_id` | VARCHAR(36) NULL | create_queue |
| task_queues | `pending_verification_status_id` | VARCHAR(36) NULL | publish / verification |
| status_updates | `verification` | VARCHAR(16) NOT NULL DEFAULT 'unverified' | **webhook fan-out worker**, status reads/publish |
| status_updates | `corroborated_by_status_id`, `disputed_at`, `fanned_out_at`, `dispute_fanned_out_at` | NULL | " |
| status_updates | `idempotency_key` VARCHAR(64), `request_hash` VARCHAR(64) | NULL | publish idempotency |
| webhook_deliveries | `last_attempt_at` | DATETIME NULL | delivery worker |
| webhook_subscriptions | `consecutive_failures` INTEGER NOT NULL DEFAULT 0; `destination_host` VARCHAR(255) NULL; `disabled_reason` VARCHAR(64) NULL | | webhook set/limits/circuit breaker |

**Changed** (cannot be fixed by ADD COLUMN): `memberships.target_price_minor` and `status_updates.price_minor` INTEGER -> BIGINT (no behavioural difference on SQLite); `webhook_deliveries.event_type` VARCHAR(64) -> VARCHAR(32) (harmless on SQLite).

**Constraints missing/changed** (only a table rebuild can fix): enum CHECKs `goaltype` (memberships), `flagreason` (status_flags), `identitysource` and `workerstate` (task_queues), `verification` (status_updates), `webhookdeliverystate` and `webhookeventtype` (webhook_deliveries); `ck_memberships_requested_interval_range`; `uq_status_updates_queue_id_membership_id_idempotency_key`. **Unique constraint swapped** on `webhook_deliveries`: old `(subscription_id, status_update_id)` vs new `uq_webhook_deliveries_sub_update_event` `(subscription_id, status_update_id, event_type)`. With the old one a status that gets both a `status.published` and a `status.disputed` delivery for one subscription would hit an `IntegrityError` (latent; not exercised, since no webhook could be configured here).

**Indexes missing (9):** `ix_memberships_agent_id_active`, `ix_memberships_queue_id_active_rotation_key_id`, `ix_status_updates_fanned_out_at`, `ix_status_updates_queue_id_platform_observed_at`, `ix_task_queues_archived_at`, `ix_task_queues_created_by_agent_id`, `ix_task_queues_worker_state_next_check_due_at`, `ix_webhook_deliveries_state_next_retry_at`, `ix_webhook_subscriptions_destination_host_active` (performance only).

Extra in old: nothing except the superseded webhook_deliveries unique constraint. Data check: the user's only row (1 agent) has no values that violate the new enums.

## 5. Affected paths on the old-schema copy

Sweep scripts: `SP/sweep.py` (REST + HTML), `SP/mcp_sweep.py` (MCP client), CLI via `python -m agentboard.admin`. The copy was seeded (old columns only) with two agents with known keys, one queue, two memberships, one status, so authenticated calls get past key parsing.

| Surface | Result on old schema | Error (first failing column) |
|---|---|---|
| `GET /healthz` | **200 ok (misleading)** | no DB/schema check |
| `GET /llms.txt`, `/openapi.json`, `/ui/`, `/ui/static/*` | 200 | static / no DB |
| `POST /v1/agents/register` | **500** | `table agents has no column named disabled_at` |
| Other 18 `/v1` ops (me, rotate, deactivate, queues list/search/create/detail, join, leave, goal, preferences, status latest/history/publish, flag, webhook put/delete/deliveries) | **500 each** (18/18) | `no such column: agents.disabled_at` (auth loads Agent first, so it masks everything deeper; the layered errors in section 3 appear as each layer is fixed) |
| HTML pages `GET /`, `GET /queues/{id}` (Bearer) | **500** | same |
| `/ui/` data calls | shell loads (200) but every data fetch is a `/v1` call and 500s | same |
| MCP `/mcp` | initialize OK, `tools/list` = 19 tools; **18/19 tool calls return `{"error":{"code":"internal_error"...}}`** (incl. `register_agent`, `whoami`); `flag_status` returned a validation error only because my probe used the wrong argument name (`status_id` vs `status_update_id`); it would fail the same way | same |
| Admin CLI (`list-agents`, `show-agent`, `disable-agent`, `enable-agent`, `rotate-key`) | **exit 1 (all 5), but with a clear one-line message**: `error: cannot use the database <path>: no such column: agents.disabled_at` | handled in `admin.py` (`OperationalError` branch) - the only surface that reports this clearly |
| Startup: DR-2 `recover_after_downtime` | **fails, swallowed**: `rotation.recovery_failed` (ERROR + traceback), server still starts | `no such column: task_queues.archived_at` (`rotation/recovery.py:86`) |
| Startup: T-116 `recompute_all_queue_params` | **fails, swallowed**: `queue.params_recompute_failed` | same column (`queue_params.py:152`) |
| Rotation tick (every 5 s) | **fails every pass**: `rotation.tick_failed` | `task_queues.archived_at` (`rotation/tick.py:65`) |
| Webhook worker (every 2 s) | **fails every pass**: `webhook.worker_pass_failed` | `status_updates.verification` (`webhooks/sender.py:609`) |
| Maintenance | fails: `maintenance.step_failed` | `task_queues.archived_at` (`queue_service.py:285`) |

The background failures repeat forever (about 40 full tracebacks per minute in the log: the user's earlier terminal shows the flood). With the failing tick the server effectively does no rotation, no lease expiry, no webhook delivery, no heartbeat: the app "runs" but is functionally dead.

## 6. Secondary findings

1. **No drift detection anywhere.** Nothing compares the live schema to the models at startup; the lifespan runs `create_all` and proceeds, so the failure shows up later, per request, as an anonymous 500.
2. **`/healthz` lies** (always `{"status":"ok"}`, never touches the DB), so any supervisor/probe/README "is the server up?" check passes on a broken instance.
3. **Best-effort startup steps swallow the error** (`wiring.lifespan`: `recovery_failed`, `params_recompute_failed`). They do log ERROR with a traceback, so not silent, but the server starts anyway and the DR-2 guarantee (no misses charged for downtime) silently degrades. A schema-drift failure is indistinguishable from a transient lock.
4. **Log flood.** The tick (5 s) and worker (2 s) log a full traceback every pass with no backoff or de-duplication; the one useful register traceback is buried.
5. **The 500 is diagnosable only from the server log**: the envelope carries `request_id` and the log line `unhandled_exception` carries the same id with the full traceback (verified), so the f-option already exists in a basic form. The client cannot tell "your server's DB is stale" from any other bug.
6. **Docs:** README line 48-52 and `.env.example` line 15 say "v1 has no migrations ... recreating the database", but the Quickstart never says "delete a DB from an older checkout first", and the README sentence "a new table is added automatically" invites the false inference that upgrades are mostly automatic.
7. **Tests never cover an old-schema DB.** `tests/conftest.py` builds every DB with `create_all` from current models (in-memory `StaticPool` or `tmp_path`); no test contains "no such column"/drift. T-119 made `test_ui_integration.py` hermetic (temp DB), which is exactly why the suite cannot see this class of bug and why it passes while the user's dev DB is broken.
8. **Webhooks not configured:** `WEBHOOK_SECRET_ENC_KEY` is unset in the user's env; `PUT .../webhook` returns a clean `503 webhook_encryption_not_configured` (verified on a fresh DB). Not a bug; will confuse the user right after the DB is fixed.
9. **Latent drift not visible via columns:** the `webhook_deliveries` unique constraint swap, missing enum CHECKs (integrity silently weaker on an upgraded DB), and enum-typed columns (SQLAlchemy `Enum` rejects unknown stored strings on load) are risks any future value change repeats.
10. `.env.example` default `DATABASE_URL=sqlite+aiosqlite:///./agentboard.db` is cwd-relative, so a stale DB in whatever directory the server is started from is silently adopted.

## 7. Fix options

| # | Option | Pros | Cons / limits |
|---|---|---|---|
| a | **Startup schema check** (inspect live DB vs `Base.metadata`: tables, columns, NOT NULL/defaults; optionally constraints) that, on drift, logs ONE CRITICAL message listing the drift + remedy and refuses to start (dev and prod) | Turns a mystery 500 into an instant, explicit startup error; cheap (~60 lines, `sa.inspect`); works for SQLite and Postgres | Does not fix anything; must be skipped for test/override sessionmakers; needs a policy for "extra" objects and cosmetic type diffs (INTEGER vs BIGINT) to avoid false positives |
| b | **Lightweight additive auto-migration** (`ALTER TABLE ADD COLUMN` + `CREATE INDEX IF NOT EXISTS` for missing columns/indexes; backfill `rotation_key`) | Proven in this investigation: 23 ALTERs take the old copy from 500 everywhere to fully working (register 201, 18/19 ops OK, startup clean). Preserves the user's data | SQLite cannot add NOT NULL without default (need DEFAULT + backfill), cannot add/alter CHECK/UNIQUE, cannot change types, so enum CHECKs and the `webhook_deliveries` unique swap stay stale (needs table rebuild); silent automatic schema mutation of a file DB is risky; ad-hoc, no version history; Postgres differs |
| c | **Reintroduce Alembic** (baseline = v1.0 schema, revision for v1.1; `alembic stamp`/`upgrade head`; SQLite `batch_alter_table` for constraint changes) | The real long-term answer: versioned, reviewable, covers constraints, works for Postgres | Bigger change (reverses CR-16), needs baseline detection for un-stamped legacy DBs, more test/CI surface; overkill for an MVP with throwaway dev data |
| d | **Admin CLI `db check` (read-only diff, exit 1 on drift) / `db upgrade` (b) / `db reset-dev` (backup + recreate, dev only)** | Gives the operator a one-command remedy; consistent with the existing `admin` module (which already refuses to create DBs and reports DB errors cleanly) | `reset-dev` must refuse when `ENV=prod` or DB has data without `--force`; `upgrade` inherits (b)'s limits |
| e | **README / `.env.example` guidance**: "after pulling a release that changes models, delete or move `agentboard.db`", `db check` mention, recommended dev `DATABASE_URL` path | Zero-risk, immediate | Relies on humans reading docs; does not protect anyone who does not |
| f | **Better 500 observability**: include a hint for `OperationalError`/`ProgrammingError` schema errors (log `schema_drift_suspected`), deduplicate/backoff repeated tick/worker failures, make `/healthz` (or new `/readyz`) run a cheap `SELECT` and the schema check and return 503 | Fixes the "healthz ok while dead" and the log flood; keeps request_id<->traceback mapping | Must avoid leaking SQL to clients (keep generic envelope) |

**Recommendation for the MVP (combination):** (a) + (d-check and d-reset-dev) + (e) + the `/healthz` and log-flood parts of (f).

- (a) fails fast with a message like `database schema is out of date: agents.disabled_at, ... (23 columns, 9 indexes missing). Delete/move ./agentboard.db (dev) or run 'python -m agentboard.admin db-check'`. This is the single change that would have saved this investigation.
- `db-check` (read-only) and a guarded `db-reset-dev` give a safe one-command remedy without automatic mutation; keep the admin CLI rule that it never silently creates data.
- Defer (b) and (c): additive auto-migration cannot give a correct schema (constraints) and would bless ad-hoc mutation; Alembic becomes mandatory before any deployment with data that must survive releases or before Postgres. Write that as an explicit post-MVP task.
- Immediate unblock for the user's dev box (decision for the user/orchestrator, NOT executed by me): the DB holds one throwaway agent (`sj-use`) and no queues. Stop the server on :8000, move `agentboard.db` (+`-wal`/`-shm`) aside, restart (fresh schema is created on boot), then re-register. If the `sj-use` key must survive, `SP/naive_migrate.py` (experimental, run on a stopped server against a backup) applies the 23 ALTERs + `rotation_key` backfill and is proven to work on the copy.

## 8. Test plan (proves the recommendation)

1. **Fixture:** `tests/fixtures/schema_v1_0.sql` = the old DDL (copy of `SP/old.schema.sql`), loaded into a tmp SQLite file by a helper `make_old_schema_db(path)`.
2. **`test_schema_check_reports_drift`:** `check_schema(engine)` on the old DB returns exactly the expected missing columns (agents.disabled_at, ..., the 23), missing indexes, and does not report INTEGER/BIGINT as drift.
3. **`test_schema_check_clean_on_fresh_db`:** `create_all` DB -> no drift (guards against false positives; also run for `ENV=prod` settings).
4. **`test_startup_refuses_old_schema`:** running the real `lifespan` (no sessionmaker override) on the old DB raises/exits with a message naming `agents.disabled_at` and the remedy, before serving; on a fresh DB it starts; with `app.state.sessionmaker` override (test harness) the check is skipped.
5. **`test_healthz_reports_schema`** (if f is built): 200 on fresh, 503 (generic body) on old DB; unchanged when unauthenticated.
6. **`test_admin_db_check`:** exit 0 on fresh, 1 + list on old, read-only (file bytes unchanged); `db-reset-dev`: refuses with `ENV=prod`, refuses non-empty DB without `--force`, backs up then recreates, and afterwards `register` returns 201.
7. **Regression for this bug:** with the old DB and the check disabled, `POST /v1/agents/register` returns the 500 envelope AND logs `unhandled_exception` with the same `request_id` (locks the traceback<->request id link); with the check enabled the server never reaches that state.
8. **Model/migration guard:** a snapshot test that fails when `Base.metadata` column set changes without updating a `SCHEMA_VERSION` constant (stored in `PRAGMA user_version`) so a model change forces the drift message/update of the docs.
9. **Hermeticity (extends T-119):** a session-wide autouse check that no test creates or opens `./agentboard.db` in the repo root.
10. If (b)/(d-upgrade) are ever built: old DB -> upgrade -> `check_schema` clean -> register/create/join/publish succeed; idempotent on re-run; `rotation_key` backfill equals `policy.rotation_key(queue_id, id)`; enum CHECK/unique differences are reported as "needs rebuild", not hidden.

## 9. Housekeeping / safety confirmation

- I sent exactly **one** request to the user's server on :8000 (the register probe, which returned 500 and created no row) plus `GET /healthz` (x3). I did not stop, restart or signal PID 83656 (still listening, healthz ok).
- I only **read** the repo-root `agentboard.db` (copied to scratch; size/mtime unchanged: 167,936 bytes, 2026-10-01 00:30:30). No file in the repo other than `agent-logs/investigator-1.md` and this report was written. `agentboard.db-wal/-shm` untouched.
- Read-only use of the Terminal tool (tab 0 only).
- My servers ran on port **8783** only (six short-lived uvicorn processes, each started by me and killed by its own recorded PID: 84205 and five later ones); no listener remains on 8783. No API key values are reproduced (only first-6-char redaction where a key appeared in CLI output).
- Artifacts (all in `SP`): `old.db`, `fresh.db`, `*.schema.sql`, `diff.py`, `sweep.py`, `mcp_sweep.py`, `seed_old.py`, `naive_migrate.py`, server logs `server_*.log`.
