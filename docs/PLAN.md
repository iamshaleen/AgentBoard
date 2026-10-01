# AgentBoard — Implementation Plan

Work packages (WPs) sized for a single Sonnet 5.5 coder sub-agent each. **No two packages own
the same file.** Build against [`ARCHITECTURE.md`](./ARCHITECTURE.md) and
[`CODING_STANDARDS.md`](./CODING_STANDARDS.md). Each coder keeps its own
`agent-logs/coder-<wp>.md`.

## Dependency & parallelism overview

```
WP-A Foundation ──┬─> WP-B Auth/Agents ─┐
                  │                      ├─> WP-D REST + MCP ──┐
                  └─> WP-C Core domain ──┤                     ├─> WP-F HTML UI + demo + docs
                                          └─> WP-E Webhooks ────┘
```

| WP | Depends on | Can run in parallel with |
|----|-----------|---------------------------|
| A Foundation & data layer | — | (none; it is the root) |
| B Auth, agents & rate limiting | A | **C** |
| C Core domain (queues, membership, rotation) | A | **B** |
| D REST API + MCP transport | B, C | **E** (mostly) |
| E Webhooks | B, C | **D** |
| F HTML UI + `/llms.txt` + demo agent + README | C (render); D+E (demo/JSON parity) | finalise last |

Recommended waves: **Wave 1** = A. **Wave 2** = B ∥ C. **Wave 3** = D ∥ E. **Wave 4** = F.

Shared composition rule (R9 — one mechanism, no duplicate app assembly):
- **WP-A owns `app.py`** (`create_app()`: base app, request-id, global request-body-size limit,
  error handlers, `/healthz`) and `main.py`. `create_app()` imports `wiring.py` under a
  **guarded/lazy import** (`try/except ImportError` → base app only) so it boots in WP-A's and
  WP-B/C's isolated tests even before `wiring.py` exists.
- **WP-D owns `wiring.py`**, the single composition root. It registers each feature package's
  `router` and lifespan hook **by a fixed import path** (`agentboard.api.agents:router`,
  `agentboard.api.queues:router`, `agentboard.api.status:router`, `agentboard.api.webhooks:router`,
  `agentboard.mcp_server:mount`, `agentboard.web:router`; lifespans `rotation.tick`,
  `webhooks.delivery_worker`), each wrapped in a guarded/lazy import so a not-yet-built module is
  skipped rather than crashing `create_app()`.
- **WP-D owns `api/__init__.py`** as an **empty namespace package** (R10); WP-B/WP-E add their
  own router modules under `api/` but never edit `api/__init__.py` or `wiring.py`/`app.py`.
- No package edits a file another owns; feature packages only expose `router`/lifespan objects.

---

## WP-A — Foundation & data layer

**Goal**: runnable skeleton, config, DB layer, all ORM models, canonical identity, shared
schemas, logging, and the base app + test harness everything else builds on.

**Files owned**
- `pyproject.toml`, `uv.lock`, `.env.example` (WP-A owns this file outright)
- `src/agentboard/{__init__.py, app.py, main.py, config.py, logging.py, db.py, canonical.py}`
- `src/agentboard/models/**` (all SQLAlchemy models + `Base`; `models/enums.py` holds the shared
  enum members, declared as SQLAlchemy `Enum` so `create_all` emits CHECK/native-enum constraints — S8)
- `src/agentboard/schemas/**` (shared pydantic DTOs used across faces; reuse `models/enums.py`)
- `alembic.ini`, `migrations/**` (optional scaffold)
- `tests/conftest.py`, `tests/factories.py`, `tests/test_canonical.py`, `tests/test_models.py`

**Dependencies**: none. **Parallel with**: none (root).

**Acceptance criteria**
- `app.py:create_app()` returns a FastAPI app with a request-id middleware, a **global
  request-body-size limit** middleware (`MAX_REQUEST_BODY_BYTES` → `413`, S8), global error
  handlers producing the §12.3 error envelope, and `GET /healthz` → 200. It imports `wiring.py`
  under a **guarded/lazy import** (R9) so the app boots before WP-D exists (base app only when
  `wiring.py`/a feature module is absent).
- All tables from ARCHITECTURE §4 exist with the stated columns, FKs, and the two critical
  constraints: `UNIQUE(task_type, product_key)` and `UNIQUE(queue_id, agent_id)`. **Every
  `enum:` column uses a SQLAlchemy `Enum` type from `models/enums.py` so create_all enforces
  allowed values at the DB (S8).**
- SQLite pragmas applied (`foreign_keys=ON`, WAL, busy_timeout); async engine + per-request
  session dependency; `DATABASE_URL` swap to Postgres does not change model code.
- `canonical.py`: `canonical_key(task_type, identifiers)` implements §5/§5.1 — GTIN-14 with
  check-digit validation **including GTIN-8/EAN-8 zero-padded to 14 (S5)**; brand `norm` (keeps
  spaces) vs MPN/model `code_norm` (**strips all non-alphanumerics**, R6); weak input → typed error.
- Money helpers (minor-units + ISO-4217 exponent table) available for reuse.
- `next_check_due_at` defaults to `created_at` on queue create (S4).

**Required tests**
- `test_canonical.py`: GTIN/UPC/EAN/**GTIN-8/EAN-8 (S5)** normalise to the identical GTIN-14
  key; bad check digit rejected; **`ABC-123`, `ABC 123`, `abc123` collapse to one MPN/model key
  (R6)**; brand normalisation (case/whitespace/punctuation); ASIN/SKU do **not** produce
  identity; weak input raises.
- `test_models.py`: create_all succeeds; unique constraints raise `IntegrityError` on duplicate
  `(task_type, product_key)` and `(queue_id, agent_id)`; **an out-of-range enum value is
  rejected by the DB CHECK/native enum (S8)**; global body-size limit returns `413` for an
  oversize request against `create_app()`.

**Definition of done**: `uv run pytest tests/test_canonical.py tests/test_models.py` green;
`ruff` + `mypy` clean; app boots (`healthz` 200); no other package's files touched.

---

## WP-B — Auth, agents & rate limiting

**Goal**: API-key generation/hashing, the auth dependency, per-agent + per-IP rate limiting,
and the agent-registration REST route. (No MCP wiring here — `mcp_server/**` is WP-D's; B only
exposes `api/agents.py:router`.)

**Files owned**
- `src/agentboard/security/{__init__.py, api_keys.py, auth.py, rate_limit.py}`
- `src/agentboard/api/agents.py` (register, `/v1/me`) — exposes a `router`; B does **not** touch
  `api/__init__.py` (empty namespace owned by WP-D) or `wiring.py`/`app.py`.
- `tests/test_auth.py`, `tests/test_rate_limit.py`

**Dependencies**: A. **Parallel with**: C.

**Acceptance criteria**
- Key format `ab_<prefix>_<secret>` (§10); store `key_prefix` (unique) + `sha256` hash
  (+optional pepper); plaintext returned once, never logged.
- `auth.py` FastAPI dependency: resolves `Authorization: Bearer` → `Agent` via prefix lookup +
  **constant-time** hash compare; rejects disabled/unknown/missing → 401. Provides exactly
  **`require_agent`** (used by every read and mutation — R1, no optional-auth/public-read
  variant) and **`require_member(queue_id)`** (member-only mutations). Auth is required
  everywhere except `POST /v1/agents/register` and `GET /healthz`.
- `rate_limit.py`: per-**agent** token buckets per action class (config-driven), 429 +
  `Retry-After`; **`register` is the only per-IP limit** with trusted-proxy `X-Forwarded-For`
  handling via `TRUSTED_PROXY_CIDRS` (S9); in-process store behind a clean interface (single-
  process v1, S2; swap point noted for future shared store).
- `POST /v1/agents/register` and `GET /v1/me` behave per §12.

**Testing method (R10)**: because B does not own `wiring.py`/`app.py`, its tests build a
**local `FastAPI()` in the test module and `include_router(agents.router)`** (plus the auth
dep) rather than the composed app.

**Required tests**: valid/invalid/malformed/missing key → 401; disabled agent; constant-time
compare used; per-agent bucket exhaustion → 429 then recovery; **register per-IP limit** and
that a spoofed `X-Forwarded-For` from an untrusted peer is ignored (S9); register returns key
once.

**Definition of done**: tests green; ruff+mypy clean; no key/secret appears in logs (asserted).

---

## WP-C — Core domain: queues, membership & worker rotation

**Goal**: transport-agnostic domain services for identity/uniqueness, browse/search,
join/leave/goals, status persistence, and the full worker-rotation state machine + background
tick.

> **Critical-path / long pole (S12).** WP-C is the schedule long pole and the highest-risk
> logic (rotation, atomic publish, concurrency). Keep the rotation state machine in
> `rotation/state_machine.py` cleanly separated from I/O, and flag WP-C for **extra scrutiny in
> the business-logic review**. Start it in Wave 2 alongside B and do not let it slip.

**Files owned**
- `src/agentboard/services/{__init__.py, queue_service.py, membership_service.py, status_service.py, flag_service.py}`
- `src/agentboard/rotation/{__init__.py, state_machine.py, tick.py}`
- `tests/test_queue_uniqueness.py`, `tests/test_queue_concurrency.py`,
  `tests/test_rotation.py`, `tests/test_membership.py`, `tests/test_status_service.py`

**Dependencies**: A. **Parallel with**: B. (Uses only `Agent`/`Membership` objects passed in
by the transport layer, so it does not import B.)

**Acceptance criteria**
- `queue_service.create_or_get()` implements §6 idempotent get-or-create (INSERT →
  IntegrityError → SELECT; returns `(queue, created)`), safe under concurrency, sets
  `next_check_due_at=created_at` (S4), and **auto-joins the creator applying supplied
  goal/webhook; idempotent when the caller is already a member (R11)**.
- `search()` and `browse()` per §5.2 / §12; `join/leave/set_goal` per §4.3 (re-join
  reactivates; leave marks `active=false` then advances rotation — vacate, no miss, R2).
- `rotation/state_machine.advance_rotation()` implements §7.2 exactly: IDLE/ASSIGNED; **vacated
  assignee (left/inactive) → reassign immediately with NO miss (R2)**; lease expiry → miss +
  reassign; success → IDLE + next_due; stable `(joined_at, id)` cursor skipping
  inactive/over-threshold; the optimistic `rotation_version` conditional UPDATE with **all
  membership writes (miss ±, last_worked_at, reset) in the same guarded transaction, rolled back
  together if rowcount==0 (R3)**; and the **§7.6 recovery/all-skipped fallback (R5)** (miss
  decay + reset-and-assign-least-recently-tried, or IDLE + `no_assignable_member` log).
- `tick.py`: asyncio background loop (start/stop lifespan callables) advancing due/expired
  queues every `ROTATION_TICK_SECONDS`.
- `status_service.publish()`: validates §8 sanity, sets `is_scheduled=true` **server-side (never
  from client, R12)**, and performs authz + insert + IDLE transition as **one
  `rotation_version`-guarded transaction (§7.5, R4)** — non-assignee/expired → `not_your_turn`/
  `lease_expired` with **no row written**; a lost guard rolls back the insert. `latest/history`
  reads; `goal_reached` derived per membership (§8).
- `flag_service`: one flag per member per update; bumps `flags_count`; `disputed` threshold.

**Required tests**
- `test_queue_uniqueness.py`: duplicate create returns same id, `created=false`; **creator is
  auto-joined; duplicate create by a non-member joins them; duplicate by an existing member
  leaves their goal/webhook unchanged (R11)**.
- `test_queue_concurrency.py` (**FR-4, strengthened S3**): N concurrent `create_or_get` for one
  identity issued from **independent async sessions/connections via `asyncio.gather`** → assert
  **exactly one row** and **exactly one caller saw `created=true`**; all callers resolve to the
  same id.
- `test_rotation.py`: round-robin order on stable cursor; **assignee leaving → reassign as
  vacate with NO miss increment (R2)**; lease expiry reassigns + increments miss; successful
  publish resets misses + sets next_due + returns to IDLE; **no double-assign AND misses not
  double-incremented under a simulated tick+request race (version guard, R3)**; **all-members-
  over-threshold fallback assigns least-recently-tried after reset, and no-active-members → IDLE
  + logged (R5)**.
- `test_status_service.py`: stale/future `observed_at` rejected; currency/price coherence;
  non-assignee/expired-lease publish rejected **with no row persisted**; client-supplied
  `is_scheduled` ignored (always server-set true, R12); **guarded-UPDATE failure rolls back the
  status insert (R4)**; `goal_reached` derived correctly per goal type.
- `test_membership.py`: join/leave/re-join; set_goal validation.

**Definition of done**: all above green; ruff+mypy clean; services contain **no** FastAPI/HTTP
imports (pure domain).

---

## WP-D — REST API + MCP transport

**Goal**: expose every operation over REST and MCP with identical behaviour; own the
composition root that assembles the app.

**Files owned**
- `src/agentboard/api/{__init__.py, queues.py, status.py}` — `api/__init__.py` is the **empty
  namespace package** (R10); `queues.py`/`status.py` hold routers for queues, membership, goals,
  status, flags, search, browse.
- `src/agentboard/mcp_server/**` (tools + streamable-HTTP mount)
- `src/agentboard/wiring.py` (the single composition root — R9; **guarded/lazy** registration of
  every feature `router`/lifespan by fixed import path; the only file that references all faces)
- `tests/test_rest_api.py`, `tests/test_mcp_tools.py`, `tests/test_error_format.py`

**Dependencies**: B, C. **Parallel with**: E (D lists E's `api/webhooks:router` +
`webhooks.delivery_worker` lifespan in `wiring.py` by fixed path under a guarded import; E ships
those objects; neither edits the other's files).

**Acceptance criteria**
- All §12 REST endpoints implemented, delegating to C's services and using B's `require_agent`/
  `require_member` + rate-limit deps; **auth required on all endpoints except register/healthz,
  incl. all GET reads (R1)**; idempotent create returns 201/200 and auto-joins per §6/R11; error
  envelope per §12.3 for every failure.
- MCP tools (§13) mounted at `/mcp` (streamable HTTP) in the same app; auth via Bearer resolved
  per call; each tool wraps the same service as its REST twin. **Full REST/MCP parity incl.
  `remove_webhook` and `get_webhook_deliveries` (S7).**
- `wiring.py` registers B, C(tick), D, E, F routers/lifespans via guarded/lazy imports; `app.py`
  + `main.py` (owned by A) still boot with any subset present.

**Required tests**: happy-path + authz-failure for each REST endpoint via `httpx.ASGITransport`;
**every read endpoint returns 401 without a key (R1)**; MCP tool call parity for at least
create/join/publish/search/get_latest **plus remove_webhook + get_webhook_deliveries (S7)**;
error format shape; assignee-only publish returns 409 over HTTP.

**Definition of done**: tests green; ruff+mypy clean; OpenAPI generates; every REST op has a
matching MCP tool and vice-versa (parity), giving equivalent results.

---

## WP-E — Webhooks

**Goal**: signed, SSRF-safe, retrying webhook fan-out with a delivery log and subscription
management.

**Files owned**
- `src/agentboard/webhooks/{__init__.py, signer.py, ssrf_guard.py, sender.py, delivery_worker.py}`
- `src/agentboard/api/webhooks.py` (set/replace/delete webhook, delivery log endpoints)
- `tests/test_webhook_signing.py`, `tests/test_ssrf_guard.py`, `tests/test_webhook_delivery.py`

**Dependencies**: B, C. **Parallel with**: D.

**Acceptance criteria**
- `signer.py`: HMAC-SHA256 `t=..,v1=..` header over `f"{t}.{body}"` (§14.1); helper to verify.
- `ssrf_guard.py` (§14.4, R8): scheme allowlist (https-only in prod); DNS resolve **all**
  records; decide each with Python `ipaddress` — **reject unless `ip.is_global`** (not a hand
  CIDR list); **normalise IPv4-mapped IPv6 `::ffff:a.b.c.d`, 6to4, and Teredo to IPv4 and
  re-check**; additionally block **CGNAT `100.64.0.0/10`** and **NAT64 `64:ff9b::/96`**;
  IP-pinned connect (defeats rebinding), no redirects, connect/read timeouts, response-size cap,
  port allowlist. Runs at registration **and** per send attempt.
- `sender.py` + `delivery_worker.py`: fan-out one delivery row per active subscription
  (`UNIQUE(subscription_id, status_update_id)`), exponential backoff + jitter, `max_attempts`,
  states PENDING/DELIVERING/DELIVERED/FAILED; **signing secrets encrypted at rest with Fernet
  (S10)** via `WEBHOOK_SECRET_ENC_KEY`; no secrets in logs.
- Subscription secret returned once on `set_webhook`; `api/webhooks.py` also serves the
  delete-webhook and delivery-log endpoints (REST side of the S7 MCP tools).

**Required tests**: signature matches a known vector + verify roundtrip; SSRF guard blocks each
private/loopback/link-local/metadata range **plus an IPv4-mapped-IPv6 private literal
(`::ffff:10.0.0.1`) and CGNAT `100.64.0.0/10` and NAT64 (R8)**, rejects redirects and
non-https-in-prod, and allows a public host (mocked resolver); delivery retry/backoff +
idempotent single-delivery-per-update; delivery log records attempts; **Fernet encrypt/decrypt
roundtrip of the stored secret (S10)**; error/secret redaction.

**Definition of done**: tests green; ruff+mypy clean; no outbound request can reach a
non-global IP (asserted); no secret in logs.

---

## WP-F — Agent-optimised HTML UI, `/llms.txt`, demo agent & docs

**Goal**: read-only HTML board with JSON alternates, the `/llms.txt` usage page, the
mock-only reference agent, and finalised README/.env docs.

**Files owned**
- `src/agentboard/web/**` (routes, Jinja templates, `/llms.txt` view)
- `examples/demo_agent/**` (`agent.py`, `mock_retailer.py`, `README.md`)
- `README.md` (project root README, owned outright by WP-F; documents env by pointing at the
  `.env.example` that WP-A owns — WP-F does not edit `.env.example`)
- `tests/test_html_ui.py`, `tests/test_llms_txt.py`, `tests/test_demo_agent.py`

**Dependencies**: C (data to render); D + E (demo agent uses REST/webhooks; JSON parity).
**Parallel with**: finalised last.

**Acceptance criteria**
- **All HTML routes require `Authorization: Bearer` and 401 without a key (R1)**; HTML stays
  read-only. `GET /` and `GET /queues/{id}`: semantic HTML, stable `id` + `data-*` attributes
  (§15), Jinja **autoescape on**, no JS/external assets; each page has a JSON alternate `<link>`
  and serves JSON via `Accept: application/json` / `?format=json`, mirroring the REST resource.
- `GET /llms.txt` (auth required): covers description, base URLs, registration + Bearer auth,
  **auth-required-on-everything (R1)**, canonical identity **incl. "always supply the strongest
  identifier — prefer GTIN — different tiers make different queues" (R7)**, one-queue-per-task
  norm, rotation/publish etiquette (assignee-only; disputes via flag), webhook verification,
  rate limits, scope boundary.
- `examples/demo_agent`: uses `MockRetailerAdapter` only (no real traffic); demonstrates
  register → search/create/join → set goal+webhook → publish when assigned → evaluate goal →
  mock "purchase" (log line); **always supplies the strongest identifier (GTIN) per R7**.
  Deterministic under a seed for tests.

**Required tests**: **unauthenticated `GET /`, `GET /queues/{id}`, and the browse/search/latest
reads all return 401 (R1)**; with a key, HTML contains expected stable ids/`data-*`; autoescape
prevents injection of a crafted `title`/`promo_description`; JSON alternate matches REST JSON;
`/llms.txt` served as text and mentions the scope boundary and the strongest-identifier rule
(R7); demo agent runs end-to-end against the ASGI app with the mock adapter and never calls a
non-mock network.

**Definition of done**: tests green; ruff+mypy clean; demo agent runnable via `uv run`;
README documents setup/run/test.

---

## Out of scope (v1)

- AgentBoard browsing retailer sites, comparing prices, or purchasing (coordination only).
- Real payment/purchase integrations; the demo agent's "purchase" is a mock log line.
- Any client-side JavaScript / SPA / CSS framework.
- Distributed/shared rate limiting or multi-node/multi-worker coordination. **v1 runs a single
  uvicorn worker (`UVICORN_WORKERS=1`, S2)**; rate-limit buckets, the rotation tick, and the
  webhook worker are in-process. Redis/shared store + single-owner background tasks are future.
- Cross-tier product-identity alias resolution (a GTIN mapped to a brand+model), and a rejoin
  cooldown to fully block miss-shedding — both noted as future hardening (§5.1a, §7.6).
- OAuth/SSO, multi-tenant orgs, per-scope permissions beyond membership/assignee.
- Email/SMS/push notifications (webhooks are the only fan-out channel).
- HTML write forms / interactive UI (HTML is read-only; mutations via REST/MCP).
- Mandatory Alembic migrations (scaffold provided; `create_all` acceptable for SQLite v1).

## Review gates (every WP must pass all three before "accepted")

| Gate | Focus | Applies |
|------|-------|---------|
| **Code review** (code-reviewer) | Standards in CODING_STANDARDS.md: typing, structure, tests present & meaningful, no dead code, parameterised queries, error handling. | **All** WPs. |
| **OWASP Top 10 review** (security-reviewer-owasp) | ARCHITECTURE §18.2 controls realised in code: access control, injection, crypto/secret handling, SSRF, logging/redaction, config. | All WPs; **must-pass focus** B, D, E (and A for schema/constraints). |
| **Business-logic review** (security-reviewer-logic) | Abuse cases: duplicate-queue race + `created` truthfulness, non-assignee/expired-lease publish + atomic-rollback (no orphan row), server-set `is_scheduled`, forged attribution, goal-reached spoofing, flag spam, rotation starvation / all-skipped fallback, vacate-vs-miss, rejoin miss-shedding, miss double-increment under race, webhook replay/SSRF. | All WPs; **must-pass focus** C (long pole, S12), D, E. |

No WP is "done" until: its required tests pass, ruff + mypy are clean, and all three gates
report no open High/Critical findings (per orchestrator T6 loop).
