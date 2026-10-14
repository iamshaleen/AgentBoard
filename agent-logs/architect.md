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

## Session 2026-10-01 — T-145 design: decimal goal amounts, consensus verification, console display (Opus 5.5)

- Model assigned: Opus 5.5
- Model actually ran: claude-opus-5-5

### Task received
- From orchestrator (T-145): design addendum section for (A) decimal goal target, (B) console shows tracking count /
  whose turn / evaluator + consensus progress, (C) consensus re-verification (>= 50% of available validators whose
  goal is met). Deliverables: DESIGN_ADDENDUM new section, UI_SPEC/UI.md updates, WP-CONSENSUS/WP-MONEY/WP-UI with
  non-overlapping owned files, INDEX entry. Docs only; no code, no tests, no commit; graph read-only.

### Progress (written incrementally)
- Scope extended by the orchestrator to T-152 (D, B2C accounts) in the same brief; D is designed in the same section.
- Read: CLAUDE.md, tasks.md (T-145..T-152), DESIGN_ADDENDUM (all), UI_SPEC §1-§2, §4.8, §8-§9, UI.md, INDEX.md;
  source: models (agent, membership, queue, status_update, enums, webhook_subscription, status_flag), schemas/money.py,
  ui/static/lib/money.js, api/schemas.py, api/operations.py (queues_out, get_me), security/auth.py, api_keys.py,
  buckets.py, rate_limit.py, services/agent_service.py, membership_service.py, status_service.py, flag_service.py,
  rotation/state_machine.py, policy.py (§3 part), config.py (trust validators), admin.py (parser), web/llms_txt.py,
  mcp_server/server.py (tool list), webhooks/sender.py (payload), tests/factories.py, examples/demo_agent/agent.py.
- graphify CLI not usable in this container (`.graphify_python` points at a macOS path) -> fell back to Read/Grep as
  CLAUDE.md allows. Nothing written into graphify-out/.
- Key findings that change the orchestrator defaults: (1) validators = "members whose goal the claim meets" leaks
  other members' goals (who is asked to verify is public via worker.current_assignee_agent_id) and contradicts §0
  per-reader goal isolation and the user's own "show the evaluator" ask -> goal-agnostic validator set recommended;
  (2) every vote necessarily comes from a NEWER update on the same platform, so a rejected/pending claim is rarely the
  latest-by-platform -> GoalStatus `rejected` is a rare edge, finalisation always rides on a new update's
  status.published event (no new webhook event needed); (3) a shared key cannot cryptographically separate a user's
  agents -> "one agent per user per task" is enforced strongly as one membership per (queue, user), the per-agent
  holder check is advisory; (4) bearer session tokens instead of cookies keep §0 "no cookies" and Amendment U's
  "no CSRF surface".

### Deliverables (2026-10-01)
- `docs/DESIGN_ADDENDUM.md` **§18** (new, before Amendment U): 18.0 decision table (deviations marked ★), 18.1 (D)
  accounts, 18.2 (A) decimal money, 18.3 (C) consensus, 18.4 (B) display fields, 18.5 consolidated config / error codes
  / contract K-23..K-36 / supersession, 18.6 rollout + schema drift, 18.7 work packages, 18.8 open questions. "Amended by
  §18" pointers added to the header, §1.4, §1.6, §3.3, §3.4, §3.6, §7.0, §7.4, §13 and Amendment U.
- `docs/UI_SPEC.md` **§10** (new, before Appendix A) + status line: sign-in with account, sign-up, Account view,
  shell, Board "Tracking"/"Verifying", Queue rotation names + "Next up", Consensus panel, Rejected badge/goal status,
  decimal goal targets, Help copy, client/model/stub/test/acceptance for WP-UI.
- `docs/UI.md`: marked "Coming next … NOT built yet" section (coder-ui folds it in when T-148 ships).
- `docs/INDEX.md`: rows 4 and 6 mention §18 / UI_SPEC §10.

### Decisions vs the orchestrator's defaults
- Adopted: decimal `amount` (string recommended, number accepted) + `amount_minor` back-compat, both in responses;
  exponent table re-introduced and pinned to money.js; quorum `max(1, ceil(v*PCT/100))`, PCT 50; snapshot at publish;
  attestation unique per (claim, principal); agree/reject counters; `rejected` terminal; only snapshotted validators
  vote; verification turns one at a time; verification-turn publish never opens a round; deterministic cap (10);
  principal = user; consensus/flags count users; `db-reset-dev` as the migration path.
- Amended / rejected (with reasons in §18.0): validators goal-agnostic (goal-met basis leaks goals, contradicts §0 and
  "show the evaluator") -> user Q1; votes also from validators' later regular turns; inheritance (root-bounded)
  replaces "agree with an already-corroborated update" fast path (laundering bound); no "old single-agent rule"
  fallback (no legacy rows can exist); no new webhook event (deciding vote is always a new update); `price` decimal on
  publish too (not goals only); bearer session tokens instead of cookies (no CSRF, §0 intact); key shown once + password
  re-auth; agent register and key rotate over REST/MCP removed (410); join by a second agent of a user = typed 409
  (user wording "refused"), holder check advisory, (queue,user) UNIQUE is the real guarantee.
- Feasibility verdict on D: doable and sensible; caveats: shared key cannot distinguish agents cryptographically;
  sybil resistance unchanged until sign-up has a cost (no email sending in v1).

### Verification status
- Docs only. Nothing executed: no tests, no code, no server. All design claims about current behaviour were checked
  against source read in this session (files listed above); quorum table and examples computed by hand (re-checked:
  v-q+1 reject thresholds 1/2/3/5/6; 67 % column 1/2/3/7/7).
- graphify not run (CLI path invalid here); nothing written to graphify-out/. Docs changed -> **graph stale** (T-151).

### Follow-ups for the orchestrator (not in my edit scope)
- tasks.md: T-145 -> IN-VERIFICATION (plan review); T-152 design part done (implementation = WP-ACCOUNTS); add tasks:
  user DB reset after WP-CONSENSUS (like T-129); follow-up email verification / OAuth sign-up (Q4); optional
  `status.verified` webhook event; optional instant membership hand-over between a user's agents (Q8); UI size budget
  check when WP-UI adds views.
- Package order: WP-MONEY -> WP-ACCOUNTS -> WP-CONSENSUS (serial), WP-UI parallel; T-149 gate, T-150 reviews, T-151 graph.

### Revision 2026-10-01 (same session, claude-opus-5-5) — user answers to §18.8 relayed by the orchestrator
- Q1 overrides C-1: validators = available members of other users **whose goal the claim meets**. Added to §18.3.2
  step 3 the per-goal-type "met" table (price_at_or_below: in stock, priced, same currency, price <= target;
  any_promo: in stock + promo; in_stock: in stock; watch_only: never) as `policy.goal_met_filter` with a SQL/Python
  parity test; `v = 0` -> `no_validators`, no round, stays unverified (publisher's own-claim trust unchanged;
  unavailable/capped goal-met members read unverified; never an inheritance prev); snapshot wins over later goal
  changes. Rewrote §18.3.3 table header + worked examples (one-goal-met, no-validators, goal change); abuse table
  gains goal leak (accepted), lie meeting only sybil goals, deal hiding (no recheck when nobody else's goal is met —
  behaviour change from §3.4), seat shopping. §0 amendment 1 recorded in §18.5 + pointer at §0.
- Q6 overrides D-5: API key viewable again. New §18.1.11: `users.key_enc` (Fernet via dedicated `API_KEY_ENC_KEY`,
  MultiFernet list, new `security/key_cipher.py`; not reusing WEBHOOK_SECRET_ENC_KEY or the pepper — reasons given),
  `key_revealed_at`, `POST /v1/account/key/reveal {password}` (session only, `RATE_LIMIT_KEY_REVEAL_PER_HOUR` 10,
  `409 key_not_viewable {no_key|not_stored|undecryptable}`), prod fail-fast, dev without the setting -> not viewable
  + warning, `admin reencrypt-api-keys`, auth never decrypts. Accepted risk (DB + enc key leak) and §0 amendment 2.
- Q2/Q3/Q4/Q5/Q7/Q8/Q9: defaults confirmed; §18.8 turned into a decisions table; ◆ marks user decisions in §18.0.
- UI_SPEC §10: six allowed POST paths, Show key flow (password, 60 s auto-hide, "Last shown", not-viewable copy),
  consensus copy (goal-met checkers, privacy sentence, `no_validators` line), Help privacy sentence, stub + B-ACC-5.
  UI.md planned section updated.
- Package order/ownership unchanged; WP-MONEY scope untouched. WP-ACCOUNTS adds `security/key_cipher.py`, two
  columns, one route, one CLI command (all inside its existing file set); WP-CONSENSUS adds `goal_met_filter`.
- Not executed (docs only); graph still stale (T-151).

### Revision T-160 (2026-10-01, claude-opus-5-5) — plan review REVISE (`docs/reviews/design-review-18.md`) + gate-o D-4/D-5
- Read the review in full and gate-o. All seven blocking items resolved in §18 / UI_SPEC §10; the record is the new
  **§18.9** (B-table with § locations, S1..S16 decisions, gate-o decisions).
- B1 `policy.round_continues` at 3 call sites, assignment-time end with `verification_skipped {reason}`, no miss after a
  round ends, INV-4 restated, INV-11 (§18.3.5). B2 `task_queues.last_round_status_id`, `consensus_round` semantics
  (`active`, `state`, `current_evaluator`, `next_evaluator`, `round_ends_at`, `votes_until`) + UI state table (§18.3.7,
  UI §10.6). B3 scrypt `maxmem=64 MiB`, `PASSWORD_HASH_CONCURRENCY` semaphore, commit before hashing (§18.1.4).
  B4 failure buckets by (email_hash, IP) + per-email ceiling, per-user re-entry bucket on session routes (§18.1.6).
  B5 undisputed root for inheritance + S2 disputed-root updates `unverified` for goals, `root_disputed` (§18.3.2/6/7).
  B6 + orchestrator decisions: both backend packages own `tests/**` except `tests/test_ui*`, never `ui/**`;
  WP-CONSENSUS owns `examples/demo_agent/**` with `--dissent N`; DTO handoff rule; T-149 needs contract guard green
  (§18.7). B7 simulation must call the real `status_service.publish`; S9 specified (§18.3.11).
- Suggestions: all 16 adopted (S6 decided: verification-turn misses count as misses/quarantine but never auto-leave;
  S9 UI-only; S15 assigned to WP-CONSENSUS so WP-MONEY's scope is untouched). Pointers added at §1.3 auto-leave and
  §1.8 INV-4.
- Gate-o: D-4 keep (currency code trimmed, amount number never trimmed; §18.2.2). D-5: WP-ACCOUNTS raises
  `MAX_CHARS` once to 13500; WP-CONSENSUS trims to fit, no further raise (§18.7).
- Package order unchanged (WP-MONEY done → WP-ACCOUNTS → WP-CONSENSUS; WP-UI §10 parallel after this revision).
- Docs only; no git stash/checkout/reset used; graph still stale (T-151).

### Re-check text fixes (2026-10-01, claude-opus-5-5) — plan-reviewer APPROVE conditional on R1/R2
- R1 §18.1.10 reveal test line + §18.5 `invalid_credentials` row; R2 §18.3.5 lease-expiry-only exemption, vacate
  always a miss (INV-6 unchanged); R3 §18.3.7 `active` + `expired` window; R4 §18.3.5 auto-leave test =
  `pending_verification_status_id IS NULL` at expiry, levels from verification misses still count.
- S-a §18.1.6 "block" wording (accepted risk); S-b §18.1.6 + §18.5 re-entry per session 10/h + per user 30/h; S-c
  §18.1.6 `details.bucket` on 429s + UI_SPEC §10.4 per-bucket copy; S-d §18.1.4 `GET /v1/account` `session.created_at`
  + UI_SPEC §10.4 emphasis rule.
- T-163: UI_SPEC §4.1 (~L785) and §4.5 (~L908) now describe the ref'd setTimeout + own AbortController with
  `DOMException('The operation timed out.', 'TimeoutError')` (checked against `ui/static/api.js:51-61`).
- §18.9 gains a "Re-check text fixes" paragraph. Docs only; no stash/checkout/reset.

## Session 2026-10-05 — T-155 email verification + reset-by-email, T-170 D6, T-169 copy (Opus 5.5)
Model (actually ran): claude-opus-5-5

- Graphify: `graphify explain "account_service.py"` (useful: imports/callers incl. admin.py, api/account.py, agent_service),
  `graphify query "sign_up login console_session User last_login_at" --budget 3000` (useful: located login/signup in
  api/account.py + services, ConsoleSession, auth.resolve_session, factories), `graphify query "mcp tools/list auth"
  --budget 2000` (partly useful: pointed at tests/test_mcp_tools.py and test_llms_txt.py; the open-path facts came from
  Read of §7.0/§7.2/§14 and `_OPEN_MCP`). Verified everything against source (account_service, api/account.py,
  security/auth.py, rate_limit.py, config.py, mcp_server/server.py, models/user.py, tests/api_harness.py). Note: the
  query CLI touched `graphify-out/cache/last_query_stamp` (tool's own cache; nothing else written there).
- **DESIGN_ADDENDUM §18.10** (after §18.9): decisions E-1..E-14; data model (`users.email_verified_at`, new
  `email_tokens`); sign-up/verify/resend; reset request (no enumeration: identical 202, no DB on the request path, mail
  worker does the lookup) and confirm (B3 order, one-use conditional spend, revoke all sessions, verify email, keep key
  if verified / clear key if unverified); errors `email_not_verified` 403, `invalid_email_token` 400
  {invalid|expired|used}, `email_already_verified` 409; routes + DTOs; mail package (outbox/SMTP, async dispatcher,
  templates, redaction); four buckets; config + prod refusals; MCP/llms.txt (≤ 300 chars net)/admin/demo/maintenance
  impact; back-compat (factory verified by default, outbox test helper, demo `--mail-outbox`); abuse table; D6
  decision (allow, pin with one test); OAuth not built + what it takes; WP-EMAIL owned files, named tests, acceptance.
- Pointers: §18 status line, D-4 superseded, §18.8 Q4 reopened, §18.1.3 `/mcp` wording (tool calls), §18.1.4 email
  "not verified" amended, §18.1.9 Sybil row, §7.0 banner (3 new open routes), §18.6 reset moved after WP-EMAIL.
- **UI_SPEC §10.10** (new; old open questions renumbered §10.11): banner, confirm-email view (interstitial, token
  stripped from the fragment before render), forgot form (identical 202 copy), reset view (both `api_key_cleared`
  variants), Account panel state, stub `stub-email`, B-MAIL-1..5; §10.1 allowed non-GET list → ten paths.
  **T-169 / gate-q D5 copy in §10.4**: "last sign-in" clause only when `last_login_at` non-null; "rotated" only when
  `rotated_at` non-null (never "rotated —"); "Last shown: not yet"; mockup updated.
- INDEX.md rows 4 and 6 updated. Docs only; no code, no tasks.md/orchestrator.md edits, no stash/checkout/reset.
  Graph stale for docs (graphify-runner refresh later).

### Revision 2026-10-05 (claude-opus-5-5) — plan review REVISE (`docs/reviews/design-review-18-10.md`)
- B-1 §18.10.3a (hash + session re-check in the write transaction of login / key create / reveal / password change;
  conditional UPDATE; 4 race tests); B-2 §18.10.3b revocation table + `spend_tokens`; B-3 dispatcher built in
  `wiring.configure_app`, lifespan starts/stops only, CLI drains (E-9, §18.10.6); B-4 §18.1.9 row reason + E-6 +
  §18.10.11 + UI §10.2 409 copy; B-5 ten-model delta with defaulted fields (§18.10.5).
- S-1..S-12 all adopted (S-5 as opt-in `revoke_api_key` = clear, not rotate). Record: new §18.10.15.
- WP-EMAIL set grows: `api/{operations,queues,agents,webhooks}.py`, `services/agent_service.py`,
  `mcp_server/server.py` (T-183 `read_only` for 7 read tools + `unverified_ok` for 3 back-outs), `.gitignore`,
  named tests in `test_rest_api.py`, `test_platform.py`, `test_rate_limit.py`, `test_parity.py`, `api_harness.py`.
- UI_SPEC deltas: §10.2 409 copy; §10.10.1 banner source (`/v1/me`); §10.10.2 200 copy (S-11); §10.10.4 checkbox +
  three 200 rows + credential re-check; §10.10.6 stub (`revoke_api_key`, `/v1/me` fields), contract-guard text,
  B-MAIL-4; `confirmPasswordReset(token, newPassword, revokeApiKey)`. Docs only.

### Re-check fixes 2026-10-05 (claude-opus-5-5) — plan-reviewer-3 R-1/R-2 (+ N-1..N-5)
- R-1 deactivate gated again (E-2, E-3, §18.10.4, §18.10.9, tests, S-2 row); R-2 `read_only` only on plain
  `authenticate`/`_principal_for_token`/`_resolve_agent`, MCP `run()` calls `authenticate` (§18.10.9, owned list,
  `test_read_only_is_not_a_query_parameter`). N-1 guard UPDATE first (§18.10.3a); N-2 (E-3); N-3/N-4 UI copy +
  `503 mail_unavailable` (§18.10.4, §18.10.6); N-5 (§18.10.2). Recorded in §18.10.15 "Re-check". Docs only.

### Doc drift 2026-10-05 (claude-opus-5-5) — from coder-consensus-2 (T-146)
- §18.3.8 and the §18.3.11 test line: "config_warnings() stays empty" → "no consensus-related warning" (dev has the
  `API_KEY_ENC_KEY is not set` warning since WP-ACCOUNTS). §18.5 had no such sentence (its "No new startup check"
  line is still true).
- §18.3.4: multi-claim rule stated as built — newest claim first, the first corroboration roots `P`, later ones leave
  it unchanged; reason (longest inheritance window, closest observation); test name given. No code change requested.

## Session 2026-10-05 — T-185 (T-150 review resolutions)
Model (actually ran): claude-opus-5-5
- Graphify: one `graphify query "consensus_required can_inherit _snapshot_validators eligible_filter"` — not useful
  (graph predates the §18 build, hits were tests/docs); fell back to reading `policy.py`, `status_service.py`,
  `webhooks/sender.py`, `delivery_worker.py`, `email_service.py`, `buckets.py`, `config.py` directly. Graph stale for
  docs (graphify-runner refresh later).
- New **§18.11** in `docs/DESIGN_ADDENDUM.md`: SL-1 → user decision T-187 (relayed mid-task, replaces the two
  variants I was drafting): strict majority, `CONSENSUS_MIN_AGREE` 2 (applies to every v; only changes v = 1),
  exactly half → `debated` + one re-verification attempt (fresh snapshot, earlier voters not excluded,
  `CONSENSUS_MAX_REVERIFICATIONS` 1), never met; data/rotation/read-model/llms.txt/tests specified (§18.11.1).
  SL-2 arc pinning, no strike; SL-3 root agreement; SL-8 verified-only eligibility (required keyword); SO-2/SL-9
  credential-required confirm; SO-3 `email-token/inspect` + masked email; SL-6 /48 net bucket (factor 8); CR-7 warning
  + no token when disabled; CR-10 documented; T-184 drift (§18.11.10).
- In place: §18.0 C-2, §18 status, §18.3.2 steps 1–3, §18.3.3 rewritten (formula, table, examples), notes on
  §18.3.4–18.3.7/18.3.9, §18.3.8 webhooks, §18.3.10 rows, §18.3.11, §18.5 config, §18.8 Q3; §18.1.4 email/password
  rules, E-4, §18.10.2 step 3, §18.10.3b, §18.10.4, §18.10.5, §18.10.6, §18.10.7, §18.10.8, §18.10.11.
- `docs/UI_SPEC.md` new **§10.12** (debated copy, sign-in to confirm, reset masked email, eleven calls, stub, checks)
  + pointers in §10.6, §10.7, §10.10, §10.10.2, §10.10.4. INDEX rows 4 and 6. Docs only.
- Note for FC3: `/llms.txt` is at 13487/13500 — the new quorum sentence needs a trim elsewhere.

### Re-check fixes 2026-10-06 (claude-opus-5-5) — plan-reviewer-4 REVISE (`docs/reviews/design-review-18-11.md`)
- B-1 SL-2 pin: same queue / any platform, rejected or final-debated, `policy.same_value` (promo ignored), residual
  price-step drift documented (§18.3.2 step 3, §18.3.10, §18.11.2). B-2 attempt-carrying guarded writes (§18.3.2 step
  1, §18.11.1). B-3 proposer excluded, offset `#attempt+1`, step-1 debates decided after rotation, `busy` redefined.
  B-4 bodies of §18.3.2/18.3.4/18.3.5/18.3.7/18.3.9/18.3.10 fixed. B-5 UI §10.12.1 card row re-keyed; four `debated`
  rows in the §10.6 panel table (+ `consensus_round.rechecking`, default false, so the panel can pick its row).
- Suggestions per the orchestrator: S-1 (`agree·2 >= v`, `v ≥ 2`), S-2/S-3 documented, S-4 `rechecking` to
  `votes_until`, S-5 full email from inspect (mask dropped), S-6 `already_confirmed` + one inspect per view, S-7 UI
  stale-credential 401, S-8 `*_net` follow their per-IP bucket, S-9 `count_other_eligible`. Record: §18.11.11. Docs only.
- 2026-10-06: §18.10.2 step 3 (token errors before credential), §18.10.4 (5th code), §18.10.5 (12 models), §18.10.8 (IPv6 net factor row) aligned with the built §18.11.5–.8. Docs only.

### T-189 2026-10-06 (claude-opus-5-5) — closure re-check resolutions
- New §18.11.12: per-proposer arc pin (SQL band, no cap); flood mode for global caps (+ /32 tier, all-or-nothing tiers, recent-success marker, WARNING + /healthz flags); deferred-round slot so a debated claim is not closed busy; reset-mail budgets (verified reserve, unverified → verify budget, 6/day per user); outbox subdirectory; CR-15 nested savepoint; CR-16 stop drains due retries; CR-17 copy. In place: §18.3.2 step 3, §18.3.10, §18.10.6, §18.10.7, §18.10.11, §18.11.1 item 1, §18.11.2 banner; UI_SPEC §10.12.1 + new §10.12.5. Docs only; graph stale.

### §18.12 MVP scope 2026-10-06 (claude-opus-5-5)
- User decisions recorded: EMAIL_FEATURES_ENABLED (default false; gate, email routes, mail, llms.txt email text off; §18.10/§18.11 email = when-on spec); console at / with /static/**, /ui → 404; agent HTML board at /api, /api/queues/{id}. Pointers: §18 status, §7.0, §18.10 banner, Amendment U, ARCHITECTURE HTML route lines, UI_SPEC §6.2/§10.1 + new §10.13, INDEX. Dev DB reset after landing. Docs only.
- 2026-10-06: §18.12.1/UI_SPEC §10.13 aligned to built names `FEATURES.email` (`lib/features.js`) and `api.js` `EMAIL_POSTS`.
- 2026-10-06: §10.13 test name → tests/test_ui_js/features-off.test.mjs.

## Session 2026-10-07 — T-219 (architect-t219): goal_status monotonicity
Model (actually ran): claude-opus-5-5
- Input: `agent-logs/investigator-t219.md` (+ task brief summary), repro `/tmp/claude-inv-t219/test_repro_t219.py`,
  live run `docs/live-test/runs/20261007T095108Z-real10/analysis.md`.
- Graphify (CLI via `$(cat graphify-out/.graphify_python) -m graphify`): `explain "_classify"` (ambiguous, two nodes),
  `affected "latest_by_platform"` and `affected src_agentboard_policy_classify` — useful, small blast radius
  (only `evaluate_goal` + test_policy helpers + docs); `affected "evaluate_goal"` found no unique node, so callers
  were confirmed by grep (status_service, api/operations L1055, webhooks/delivery_worker L260, test_policy). Graph
  dated 2026-10-06; verified against source.
- gstack `/plan-eng-review` run on the decision (preamble ran, SESSION_KIND interactive; repo rules overrode its
  interactive questions, onboarding prompts, report-file/review-log persistence and Outside Voice — none run).
  Applied: scope challenge (5 prod files, 0 new classes → no complexity gate), architecture (S2 bypass via unloaded
  roots → explicit `disputed_roots |=` step), code quality (rule kept in pure `policy`, new required `settings`
  keyword, one public predicate `needs_agreeing_run`), tests (coverage map below), performance (one window query +
  one PK batch, only while a platform's newest row reads unverified).
- Decision: new **§18.13** in `docs/DESIGN_ADDENDUM.md` — read-side "agreeing run": if the newest fresh row of a
  platform reads `unverified`, the newest row of the contiguous, pairwise-agreeing, undisputed run that `_classify`
  already trusts (own or corroborated, not on a disputed root) gives `met` and is the evidence. INV-12 (adding an
  agreeing observation never lowers `met`). Generalises investigator option 1; option 2 rejected; option 3 deferred
  (no goal effect, removes a liveness path); 5 rejected. Also covers the same-account re-publish of a corroborated
  value. Scratch prototype (scratchpad `proto.py`, not in repo): ~1.5 M extensions, 0 monotonicity / trust violations.
- In place: §18.3.6 note + last sentence, §18.3.7 note; `docs/UI_SPEC.md` §2.5 evidence-card sentence. `/llms.txt`
  bullet text specified (+22 chars, 13476 ≤ 13500).
- Docs only; no src/tests edits. Graph stale for docs (graphify-runner refresh later).
