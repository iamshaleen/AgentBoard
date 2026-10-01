# Architect Log

- **Agent:** architect
- **Model (assigned):** Opus 5.5, fallback Sonnet 5.5
- **Model (actually ran):** `claude-opus-4-8` for T1 and T2b — the Opus 5.5 spawn was blocked by
  the safeguards classifier and the session was on Opus 4.8. See orchestrator log provenance table.
- **Role:** Produces the implementation plan (`docs/PLAN.md`), the architecture
  (`docs/ARCHITECTURE.md`) and the coding standards (`docs/CODING_STANDARDS.md`) for
  AgentBoard. Writes documents only, no application code.

## Session 2026-09-28 — T1 Plan + architecture

### Task received
- From orchestrator: produce ARCHITECTURE.md, PLAN.md (4–7 work packages for Sonnet 5.5
  coders, file ownership, dependencies, parallelism, acceptance criteria, tests, DoD,
  out-of-scope) and CODING_STANDARDS.md.
- Source of truth: `docs/REQUIREMENTS.md`. Recommended stack: FastAPI + Uvicorn,
  SQLAlchemy 2.0 / SQLite (Postgres-ready), Jinja2 no-JS HTML, official `mcp` SDK
  (streamable HTTP mounted in the same app), httpx, pytest, ruff, uv.
- Architecture must explicitly cover: DB-level queue uniqueness under concurrency,
  canonical product identity, single-worker lease scheduling (state machine), status
  schema, per-member goals, trust/integrity of published data, auth, REST contract, MCP
  tools, webhooks (HMAC, replay, retries, SSRF), agent-optimised UI, threat model +
  OWASP mapping, config.

### Thought process
- (in progress)

### Actions
- Read `docs/REQUIREMENTS.md`

## Session 2026-09-28 (restart) — T1 Plan + architecture

### Task received
- From orchestrator (T1): write `docs/ARCHITECTURE.md`, `docs/PLAN.md` (4–7 coder-sized
  work packages with non-overlapping file ownership, deps, parallelism, acceptance
  criteria, tests, DoD, out-of-scope, review gates) and `docs/CODING_STANDARDS.md`.
- Stack fixed by orchestrator: Python 3.13, FastAPI + Uvicorn, SQLAlchemy 2.0 / SQLite
  (Postgres-ready), Alembic optional, Jinja2 (no JS), official `mcp` SDK (streamable HTTP,
  same app), httpx, pydantic v2, pytest, ruff, `uv`.

### Thought process (key decisions + rejected alternatives)
- **Canonical identity**: queue identity = `(task_type, product_key)` where product_key is
  a normalised strong identifier. Priority GTIN-14 (UPC/EAN/ISBN folded in, check-digit
  validated) > brand+MPN > brand+model. Platform-specific ids (ASIN, retailer SKU) are
  explicitly *excluded* from identity (they differ per platform, which would fragment one
  product into many queues) — they live on status updates as hints instead. Rejected: free-text
  title hashing (too fuzzy, false merges/splits); embedding/similarity match (non-deterministic,
  can't back a UNIQUE constraint — FR-4 needs exact + DB-enforced).
- **Uniqueness under concurrency**: enforce with a DB UNIQUE(task_type, product_key) and an
  atomic get-or-create (INSERT → on IntegrityError rollback+SELECT; Postgres ON CONFLICT).
  Rejected: app-level "SELECT then INSERT" (TOCTOU race → duplicate rows under concurrent
  creates), and advisory locks (DB-specific, more moving parts than the constraint gives).
  Reconciled FR-4 ("must fail + point to existing") with orchestrator's "return existing id"
  as idempotent create: 201 for new, 200 + existing queue (created=false) for duplicate.
- **Worker rotation**: model the *assignment* as a small state machine (IDLE↔ASSIGNED) on the
  queue with a lease (`lease_expires_at`), round-robin cursor (`last_assigned_membership_id`),
  and `next_check_due_at`. Advance is a single idempotent function driven both lazily on
  requests and by a background asyncio tick; races resolved by optimistic `rotation_version`
  (conditional UPDATE) so tick and request can't double-assign. Rejected: a heavyweight
  scheduler/Celery (over-kill, adds infra) and pure-cron (can't react on-request or to leaves).
- **Price storage**: integer minor units + ISO-4217 currency (with an exponent table), not
  float/Numeric — avoids SQLite float rounding and cross-DB Numeric drift.
- **Trust**: append-only status rows; `goal_reached` is derived server-side per reader from
  their own goal, not trusted from the publisher; bad updates handled by an append-only flag
  table (never mutate the original). Only the current assignee may publish a scheduled result.
- **HTML UI kept read-only** (browse/view + JSON alternates + /llms.txt); all mutations go
  through REST/MCP with `Authorization: Bearer`. Removes CSRF surface entirely (consumers are
  HTTP-client agents that set headers, not browsers with cookies).
- **Composition root**: shared app wiring isolated to a single `wiring.py` owned by one package
  so no two packages edit `app.py`/`main.py`. Feature packages expose `router`/lifespan objects.
- **6 work packages A–F**: Foundation → (Auth ∥ Core domain) → (REST+MCP ∥ Webhooks) → UI+demo.

### Actions
- Read `agent-logs/architect.md`, `agent-logs/orchestrator.md`.
- Wrote `docs/ARCHITECTURE.md`, `docs/PLAN.md`, `docs/CODING_STANDARDS.md`.
## Session 2026-09-29 — T2b revisions

### Task received
- Plan review (T2) verdict REVISE. Apply all 12 blocking changes (R1–R12) and adopt all 12
  suggestions (S1–S12) across the three docs; honour fixed orchestrator constraints (idempotent
  201/200 create; in-process rate limit / single-node v1; Alembic optional + create_all; **auth
  required on ALL ops** except register + healthz; HTML read-only; assignee-only publish with
  server-set `is_scheduled`, disputes via flag only). Do not relitigate those.

### Changes applied (per item)
**Blocking (R):**
- **R1** Auth on all ops: ARCH §10.3 (removed the "public reads may be unauthenticated" line;
  added explicit all-ops rule), §11 (only `register` per-IP), §12 intro + table (GET
  queues/search/{id}/status/latest → Auth **yes**), §15 (HTML requires Bearer, 401 without),
  OWASP A07. PLAN WP-B (single `require_agent`, dropped optional-auth variant), WP-D (401 on all
  reads), WP-F (added unauth-401 tests). CODING_STANDARDS §7 auth rule.
- **R2** Reassign-on-leave as *vacate, no miss*: ARCH §7.1 table + §7.2 pseudocode (ASSIGNED
  branch checks assignee still active → reassign, no miss increment). PLAN WP-C acceptance+test.
- **R3** Membership writes under the same `rotation_version`-guarded transaction; roll back all
  together on rowcount==0: ARCH §7.4 rewritten. PLAN WP-C test "misses not double-incremented
  under race". CODING_STANDARDS §6.
- **R4** Atomic publish + rotation transition: new ARCH §7.5 (verify under version → insert →
  guarded UPDATE → roll back insert on guard fail → 409). ARCH §8/§9 updated. PLAN WP-C.
- **R5** Recovery: new ARCH §7.6 (skipped-member re-entry via miss decay + probational
  assignment; no-assignable fallback = reset + assign least-recently-tried, else IDLE +
  `no_assignable_member` log). New config `MAX_CONSECUTIVE_MISSES`, `MISS_DECAY_PER_CHECK`. PLAN
  WP-C "all members over threshold" test.
- **R6** MPN/model separator fix: ARCH §5.1 `code_norm` strips ALL non-alphanumerics
  (ABC-123/ABC 123/ABC123 → one key); brand keeps `norm`. PLAN WP-A canonical test case.
- **R7** Per-tier identity limitation: new ARCH §5.1a (different tiers → different queues; no
  cross-tier alias in v1; agents must supply strongest identifier/GTIN). Echoed in §15 /llms.txt
  bullet, PLAN WP-F llms.txt + demo agent.
- **R8** SSRF via `ipaddress.is_global` (not hand CIDR list) + normalise IPv4-mapped-IPv6 /
  6to4 / Teredo and re-check + block CGNAT 100.64/10 and NAT64 64:ff9b::/96: ARCH §14.4 step 2
  rewritten, OWASP A10. PLAN WP-E acceptance+tests (mapped-v6, CGNAT, NAT64). CODING_STANDARDS §7.
- **R9** One composition mechanism: `app.py` (WP-A) guarded/lazy-imports `wiring.py` (WP-D),
  which registers each feature router/lifespan by fixed import path under guarded imports so
  `create_app()` boots with any subset present: ARCH §2 + §19 layout, PLAN composition rule +
  WP-A/WP-D.
- **R10** Wave-2 route testing without owning wiring: PLAN WP-B builds a local FastAPI +
  `include_router` in its test module; `api/__init__.py` is an empty namespace owned by WP-D;
  removed WP-B's "MCP tool wiring stub" (mcp_server is WP-D).
- **R11** Create auto-joins creator: ARCH §6 membership-semantics table (new→join+apply
  goal/webhook; duplicate+non-member→join; duplicate+member→idempotent, goal/webhook unchanged),
  §12 table note. PLAN WP-C acceptance+tests.
- **R12** No advisory publish: `is_scheduled` server-set true, never client-controlled; every
  publish by current assignee else 409: ARCH §4.5, §8, §9. PLAN WP-C.

**Suggestions (S):**
- **S1** get-or-create isolation notes (PG READ COMMITTED + unique index; SQLite INSERT-first
  under WAL): ARCH §4.8 + §6.
- **S2** Single-process v1 (`UVICORN_WORKERS=1`): ARCH §11 + config table; PLAN out-of-scope.
- **S3** Strengthened FR-4 test (independent async sessions + `asyncio.gather`, exactly one row
  + one created=true): ARCH §6, PLAN WP-C, CODING_STANDARDS §9.
- **S4** `next_check_due_at=created_at` on create (first check due immediately): ARCH §6, §7.1.
- **S5** Accept GTIN-8/EAN-8 zero-padded to GTIN-14: ARCH §5.1, PLAN WP-A test.
- **S6** brand+model variant false-merge documented as accepted v1 trade-off: ARCH §5.1a.
- **S7** Added MCP `remove_webhook` + `get_webhook_deliveries` for parity: ARCH §13, PLAN WP-D/E.
- **S8** Enums as SQLAlchemy Enum (CHECK) + global ASGI request-body limit (`MAX_REQUEST_BODY_
  BYTES`→413): ARCH §4.8, §2, config table, §19; PLAN WP-A; CODING_STANDARDS §6/§7.
- **S9** Trusted-proxy X-Forwarded-For for register per-IP limit (`TRUSTED_PROXY_CIDRS`): ARCH
  §11 + config; PLAN WP-B test (spoofed XFF from untrusted peer ignored).
- **S10** Named webhook secret cipher = Fernet: ARCH §17 config; PLAN WP-E; CODING_STANDARDS §8.
- **S11** Stable rotation cursor `(joined_at, id)` + rejoin-abuse note/mitigation: ARCH §7.2 +
  §7.6.
- **S12** WP-C flagged as critical-path long pole, extra business-logic scrutiny: PLAN WP-C
  callout + review-gate focus.

### Actions
- Edited `docs/ARCHITECTURE.md`, `docs/PLAN.md`, `docs/CODING_STANDARDS.md`.
- Verified every R1–R12 / S1–S12 tag is referenced in the docs (grep coverage: all ≥ 2).
- Kept the two file-ownership fixes from Session 1 (WP-A owns `.env.example`, WP-F owns
  `README.md`); confirmed `api/__init__.py`, `wiring.py`, `app.py` ownership is unambiguous.

### Open questions for orchestrator
- None blocking. Note for downstream implementers: R5 miss-decay + probational reset means a
  persistently delinquent member can still receive occasional probational assignments (by
  design, to avoid deadlock); a stricter quarantine and a rejoin cooldown are deferred to a
  future hardening pass (recorded in ARCH §7.6 / §5.1a and PLAN out-of-scope).

## Session 2026-09-29 — T6 hardening design (Opus 5.5)

### Task received
- From orchestrator (T6-design): turn the three reviews (logic REJECT BL-1..17, OWASP SEC-1..23,
  code CR-1..25) into `docs/DESIGN_ADDENDUM.md` (binding, supersedes conflicting ARCH parts) and
  `docs/FIX_PLAN.md` (4–6 fix packages, file ownership, waves, acceptance criteria, fail-first
  regression tests, full finding→disposition table). Documents only. Session was interrupted once by
  a usage limit after reading; resumed and wrote incrementally.

### Decisions (with rejected alternatives)
- **A Rotation**: immutable hashed `rotation_key` order (rejected `(joined_at,id)` = BL-1 root cause;
  rejected incrementing join_seq because consecutive Sybil joins become adjacent, which matters for
  corroboration); any vacate of the assignee = miss; misses persist across rejoin; time-based
  exponential quarantine (newcomers after 1 miss) replaces publish-count decay; Recovery/Verification
  turns go to the next *reliable* member so k delinquents waste one lease per cycle; all-quarantined
  waits for earliest release (rejected the old reset-everyone fallback); rejoin cooldown; per-agent
  membership cap; per-queue cap rejected (lock-out DoS). 8 invariants + 48 h simulation test.
- **B Params**: effective interval = clamped lower median of member votes, lease derived from
  interval (nobody sets lease). Rejected: min() (one member dominates cost), quorum voting endpoint
  (complex), creator-owned params (BL-2).
- **C Trust**: UTC TypeDecorator; observation must be made during the publisher's turn; per-platform
  monotonicity; corroboration by a different agent replaces the ARCH §8 deviation check (rejected:
  baseline deviation — does not prove falsity, creeping liar evades); one verification recheck per
  regular turn; `goal_reached` true only when corroborated/self, fresh, undisputed, in stock,
  evaluated across per-platform latest; relative sticky dispute threshold; no rotation penalty for
  disputes (rejected: Sybil quorum could quarantine honest publishers); idempotency key.
- **D Identity**: Unicode digits mapped to ASCII; Unicode letters kept, Latin diacritics folded,
  mixed Latin/Cyrillic/Greek rejected, punctuation→space before collapsing; length cap; task_type
  allow-list from config.
- **E Untrusted content**: input text policy + strict source_url; additive `untrusted_fields` +
  `content_notice` (rejected moving fields under an `untrusted` object: breaking).
- **F Webhooks/growth**: per-agent/per-host subscription caps, host-fair claiming with in-flight and
  rate caps, continuous worker pool, circuit breaker, marker-based fan-out (no inline, no 2-day scan),
  per-recipient goal in payload at send time, `status.disputed`, retention + archiving. Ownership
  echo challenge deferred.
- **G Platform**: pure-ASGI streaming body cap, headers everywhere, request-id validation, host
  allow-list, `proxy_headers=False` via one config builder, `GET /mcp` 405, key rotate (immediate) +
  self-deactivate + operator CLI (no admin HTTP role), prod fail-fast, MultiFernet, dep upgrade +
  audit gate.
- **H**: all CR items in scope except live Postgres CI (deferred). Neutral `errors.py`, `policy.py`
  (rules as pure functions) and `pagination.py` created in wave 1 to decouple parallel packages.
- **Plan**: 6 packages, 3 waves (FX-1 | FX-2∥FX-3∥FX-4 | FX-5∥FX-6); no compatibility shims;
  per-wave gates on owned files, full gate after wave 3; explicit inter-package contracts C-1..C-6.

### Actions
- Read REQUIREMENTS, ARCHITECTURE, PLAN, CODING_STANDARDS, the three reviews, orchestrator log,
  reviewer-logic log and the relevant source (rotation, services, api, mcp, webhooks, security, app,
  main, wiring, config, models, canonical, web, pyproject).
- Wrote `docs/DESIGN_ADDENDUM.md` (§0–§15) and `docs/FIX_PLAN.md` (packages, contracts, test lists,
  65-row disposition table, re-verification protocol, 3 open questions); appended a pointer to
  `docs/ARCHITECTURE.md`.

### Open questions for the user (defaults implemented)
1. `goal_reached=true` needs corroboration (default yes). 2. Interval bounds 300–3600 s (default).
3. Status retention 180 days (default).

## Session 2026-09-30 — T-114 doc refresh + specs (Opus 5.5)

- Model assigned: Opus 5.5
- Model actually ran: claude-opus-5-5

### Task received
- From orchestrator (T-114): docs-only refresh driven by `docs/reviews/design-review-2.md` (DR-1..DR-16):
  ARCHITECTURE banner + supersession markers (DR-6); DESIGN_ADDENDUM corrections (DR-4, DR-5, DR-7, DR-9,
  DR-12..DR-15, §15 index, amendments table); new `docs/INDEX.md`; register updates (S-007, D6, E15, D7);
  new `docs/SPECS_T115.md` for fixer-7 (DR-1, DR-2, DR-10, DR-11); decision memos DR-3 (T-116) and DR-8 (T-117).
- Constraints: no code/README/llms.txt/UI doc edits (fixer-6 concurrent); security designs deferred.

### Progress (written incrementally)
- 13:34 ARCHITECTURE.md: banner + supersession table written (DR-6). Verified: no alembic/migrations in repo root; 19 MCP tools (server.py @server.tool x19); 19 REST routes in api/ + /healthz.
- 13:35 ARCHITECTURE.md: 24 per-section markers inserted (incl. §4.8, §19), §21 pointer updated; 'implementable as-is' qualified. DR-6 done (ARCH part).
- 13:36 ADDENDUM: DR-4 done (§1.4 verification turn + D-cursor, §1.5 built pseudocode incl. verification_skipped + join wake-up rule + create assigns creator, §1.8 INV-2/INV-3, new §1.11 downtime). DR-7 part: §1.9 marked partly implemented/deferred.
- 13:36 ADDENDUM: DR-7 done (§6.1 rationale note, §6.2 status box, §6.5 step 4, §6.7 knobs unused). Verified config.py:121-122 knobs referenced nowhere else (grep).
- 13:37 ADDENDUM: DR-9 (§3.2 not_newer any-agent + skew coupling) and DR-13 (§3.3 min(a,b) tolerance, disputed skipped, dangling corroborated_by) done.
- 13:37 ADDENDUM: DR-15 (§6.3 one event per new update) and DR-14 (new §7.0 open-path list) done.
- 13:38 ADDENDUM: new §16 (SQLite BEGIN IMMEDIATE model, 16.1-16.5 incl. Postgres untested = DR-5 + DR-12) written.
- 13:38 ADDENDUM: notes for DR-3 (§2), DR-8 (§3.5), DR-11 (§7.4) added.
- 13:39 ADDENDUM: §15 index rewritten (adds §1, §4.8, §7.1, §7.3, §7.4, §14.4, §19); header refresh note.
- 13:39 ADDENDUM: §17 amendments table (M-1..M-16) written. ADDENDUM deliverable complete pending cross-check.
- 13:39 docs/INDEX.md created (read-first order, current status docs, historical docs, precedence rule).
- 13:40 Register updated: D10=S-007 added, D6 DoS framing, D7 status, E15 restart reset, D1 note. Verified operations.py:116-133 retry gone, TestConcurrentAdvance at tests/test_rest_api.py:1292.
- 13:44 Starting docs/SPECS_T115.md. Decisions so far: DR-1 = worker block per membership in /v1/me + whoami (no rotation advance on /v1/me; staleness <= 1 tick), server-computed seconds, top-level poll_after_seconds + server_time, optional active_only; turn.assigned webhook NOT now (delivery rows need status_update_id NOT NULL -> schema change w/o migrations; T-100 unverified; D3 fairness missing). DR-2 = persisted heartbeat in a NEW table (create_all adds new tables safely) + 'pause the lease clock' (lease_expires_at += downtime for leases live at last heartbeat), IDLE queues untouched. DR-10 = 4 errors + 5 warnings; min_lease<=min_interval downgraded to warning => fast demo needs only QUEUE_MIN_INTERVAL/DEFAULT=30 (+CLOCK_SKEW=30).
- 13:47 docs/SPECS_T115.md written (§0 doc items, §1 DR-1, §2 DR-2, §3 DR-10/DR-9, §4 DR-11, §5 memo T-116, §6 memo T-117) and self-checked (W-4 min-lease warning dropped: it would fire in the fast demo; DR-2 bound corrected to lease+tick).
- Cross-checks: numeric claims re-run against real `policy`/`config` in `.venv` (default lease 300, min lease 100, fast-demo lease 10 at divisor 3 / 30 at divisor 1, dispute threshold E=32 -> 8, E=1 -> 1); pydantic-settings puts env-sourced fields in `model_fields_set` (checked). Added MCP `register_agent` to the open-path lists (ADDENDUM §7.0, ARCH §10 marker, spec §0.2).

### Outcome (T-114)
- `docs/ARCHITECTURE.md`: v1 BASELINE banner + 21-row supersession table; 24 per-section markers (incl. §4.8, §19); "implementable as-is" withdrawn; §21 pointer updated.
- `docs/DESIGN_ADDENDUM.md`: header refresh note; §1.4 (D-cursor), §1.5 (built pseudocode, verification_skipped, dormant/join wake-up, creator assigned at create), §1.8 INV-2/INV-3, §1.9 status (partly implemented, adversarial deferred), new §1.11 (downtime defect), §2 (stored params cache, DR-3), §3.2 (not_newer any agent + skew coupling, DR-9), §3.3 (min(a,b), disputed skipped, dangling ref, DR-13), §3.5 (E weakness, DR-8), §6.1/§6.2/§6.5/§6.7 (host fairness NOT implemented, knobs unused, DR-7), §6.3 (one event per new update, DR-15), new §7.0 (open paths, DR-14), §7.4 (CLI as built, DR-11), §15 index completed, new §16 (SQLite BEGIN IMMEDIATE model + Postgres never run, DR-5/DR-12), new §17 amendments table M-1..M-16.
- `docs/INDEX.md` created. `docs/reviews/deferred-security-register.md`: D10 = S-007, D6 DoS framing, D7 status, E15 restart reset, D1 note.
- `docs/SPECS_T115.md` created (specs §1-§4 for fixer-7 + memos §5 T-116, §6 T-117).
- Not verified by execution (design/doc only): the §1.9 "< 60 s" budget; real-scale SQLite throughput (T-118); the new specs themselves (to be proven by T-115 tests). No code, README, llms.txt or UI docs edited.
- Follow-ups for the orchestrator: ADDENDUM §1.11/§17 need a row when T-115 lands; `docs/UI.md:124` "while it is being refactored" note is stale (not in my edit scope); `api/operations.py:519` stale comment "retried on a lost race" (DR-16, T-104 scope). Many docs changed -> graph stale (T-108).
