# Design review 2: documentation set vs the BUILT system (T-105)

- **Reviewer:** plan-reviewer-2
- **Model (assigned):** Opus 5.5
- **Model (actually ran):** claude-opus-5-5
- **Date:** 2026-09-30
- **Scope:** functional/design correctness only (user directive: security phase deferred; no attack
  scripts or audits run). Read-only: docs (`README.md`, `docs/ARCHITECTURE.md`, `docs/DESIGN_ADDENDUM.md`,
  `docs/REQUIREMENTS.md`, `docs/UI.md`, headers of `PLAN.md`/`FIX_PLAN.md`/`UI_SPEC.md`/`CODING_STANDARDS.md`),
  `src/agentboard/web/llms_txt.py`, `.env.example`, and targeted source reads under `src/agentboard/**`
  (rotation, status, membership, queue, params, flags, webhooks, maintenance, db, config, admin, wiring, api).
  Verification evidence reused (not re-run): `docs/reviews/gate-final.md`, `docs/reviews/e2e-mvp.md`.
- **Tree state:** as of wave A (fixer-6 was concurrently editing T-104/T-106 files; `api/operations.py:117-133`
  already shows the T-104 retry removal). Line numbers below are from this read.

## Verdict: **significant drift** (in the design docs), **working system**

The code is coherent and matches `DESIGN_ADDENDUM.md` on almost every rule; the product works end to end
(gate-final, e2e). The drift is in the documents a future engineer reads:

1. `ARCHITECTURE.md` still presents itself as "implementable as-is" (line 4) while most of its core
   sections (§4.8, §7, §8, §9, §12-§14, §17, §19) are superseded; the only pointer is §21 at the end.
2. `DESIGN_ADDENDUM.md` (the binding doc) is itself out of date in the rotation core (cursor on
   verification turns, verification-skip branch, join wake-up), describes fair webhook delivery (§6.2)
   and the long-horizon simulation (§1.9) as if done, and never mentions the `BEGIN IMMEDIATE`
   SQLite transaction model that now governs concurrency.
3. One piece of agent-facing guidance is **functionally harmful**: `/llms.txt` tells agents to poll no
   faster than the check interval, which (with a derived lease of interval/3 and 2-minute verification
   turns, and no "your turn" push) makes a compliant agent miss leases and get quarantined (DR-1).

---

## 1. Findings

Severity = impact on the product working correctly for real agents (not security).
Fix type: **doc-only** / **code** / **design decision**.

| ID | Sev | Area | Doc ref | Code ref | Finding | Recommendation | Fix type |
|---|---|---|---|---|---|---|---|
| DR-1 | **High** | Rotation / agent guidance | `web/llms_txt.py:112` ("Poll no faster than the queue's `check_interval_seconds`, or use a webhook"); `llms_txt.py:76-80`; README:103-108; ADDENDUM §6.3 (events) | `policy.py:249-256` (lease = interval//3, 60..600 s); `status_service.py:337-356` (verification turn due 120 s after an unverified publish); `models/enums.py:90-91` (only `status.published`/`status.disputed` events); `api/schemas.py:411-426` (`/v1/me` memberships carry no worker/assignee state); `policy.py:185-195` + `config.py:71` (newcomer quarantined after **1** miss) | There is **no turn-assignment signal**: webhooks fire only for status events, and `/v1/me` does not say "you are assigned". An agent learns it holds the lease only by polling `GET /v1/queues/{id}` per queue. Default lease is 300 s (interval 900), minimum 60 s; verification turns arrive ~120 s after a publish. An agent that follows `/llms.txt` literally (poll every 900 s, or rely on webhooks) misses most turns; a newcomer is quarantined for >= 1 h on its first miss (the creator is assigned *immediately* at create, `operations.py:519`); `llms_txt.py:80` says "repeated misses quarantine you", but for a newcomer one miss does. The demo only works because it polls every 5 s (`examples/demo_agent/agent.py:306`). The read budget (120/min/agent) caps how many queues an agent can follow this way (~1 poll per queue per lease/2). | (a) **doc now:** replace llms.txt:112 with explicit guidance: while a member, poll `GET /v1/queues/{id}` at most every `lease_seconds/2` (and right after any `status.published` webhook, since a verification turn follows); state that a newcomer's first miss quarantines. (b) **design:** expose per-membership `worker` state (`assigned_to_you`, `lease_expires_at`, `verify_platform`) in `GET /v1/me` so one call covers all queues, and/or add a `turn.assigned` webhook event. New task. | doc-only (a) + design decision/code (b) |
| DR-2 | Medium | Rotation / restart recovery | ADDENDUM §1.5, §1.8 INV-1 (silent on downtime) | `wiring.py:93-113` (no startup recovery step); `rotation/tick.py:25-63,66-93` (first pass runs at startup, picks every expired lease); `state_machine.py:313-357` (expiry = miss) | Leases and due times are persisted. After any server downtime longer than a lease (min 60 s), the first tick charges a **miss** to every assignee whose lease expired while the server was down (they could not publish), quarantining newcomers (threshold 1) for >= 1 h, and every due IDLE queue is assigned at once (bounded by `ROTATION_TICK_MAX_QUEUES`). Not covered by any doc or test. | On startup, before starting the tick: for ASSIGNED queues whose lease expired before process start, re-grant the lease from now (or vacate without a miss). Document the rule in the addendum. New task. | code + doc |
| DR-3 | Medium | Queue parameters / operations (T-110) | README:196-219; ADDENDUM §2 ("recomputed ... on every join, rejoin, leave, preference change and deactivation") | `agent_service.py:242-248` (disable recomputes with the *caller's* settings); `queue_params.py:65-99`; `admin.py:220-223`; `wiring.py` (no recompute on startup) | `task_queues.check_interval_seconds/lease_seconds` are a persisted cache of `f(votes, settings)`. Two consequences: (1) the operator CLI persists values computed from ITS environment (T-110, verified 30/30 -> 900/300 in gate-final); (2) after the server is restarted with different `QUEUE_*` settings, every queue keeps its old effective values until its next membership/preference event, so config changes do not take effect. | Decide T-110 as option (c) generalised: settings are the single source. Either recompute all non-archived queues' effective params at server startup and have the CLI **not** recompute (mark queues `params_dirty`; the tick recomputes), or store nothing derived. Until then keep the README notice. | design decision + code |
| DR-4 | Medium | Rotation doc drift (binding doc wrong) | ADDENDUM §1.4 (`assign(m)`: "`last_assigned_membership_id=m.id`" for every mode), §1.5 pseudocode (no verification-skip branch; "join calls `advance_rotation`, which treats NULL as due when an eligible member exists"), §1.8 INV-2 | `state_machine.py:254-260` (a Verification turn does **not** move the cursor, "D-cursor"); `state_machine.py:264-271` (`rotation.verification_skipped`: no independent verifier -> IDLE, due `interval - recheck`, pending cleared); `state_machine.py:374-378` (NULL due = dormant, never advanced); `membership_service.py:164-189` (`_wake_and_advance`: join sets due=now if the joiner is eligible and **no other agent's member is eligible**, incl. when all others are quarantined) | Three behaviours of the built rotation are undocumented or contradicted in the binding doc. D-cursor is recorded only as "ACCEPTED pending architect review" (register D1, `coder-fx-3.md`); INV-2 is now asserted only over non-verification turns. A reader implementing from §1.4/§1.5 would re-introduce the newcomer-starvation parity bug. | Amend ADDENDUM §1.4/§1.5/§1.8 to the code (D-cursor, verification-skip, join wake-up rule incl. the quarantine case). Keep register D1 open for the remaining starvation analysis. | doc-only |
| DR-5 | Medium | Concurrency model undocumented | ARCH §4.8 (lines 213-230: "SQLite uses INSERT-first under WAL"); ADDENDUM (no mention); README production checklist | `db.py:92-128` (`isolation_level=None` + `BEGIN IMMEDIATE` on **every** transaction, reads included); `status_service.py:552-553` (insert-first ordering relies on it) | The SQLite concurrency model changed (fixer-2) to serialise every transaction, including read-only request sessions, with a 5 s `busy_timeout`. No design doc says so; ARCH §4.8 describes the old model. Consequences: throughput ceiling (register D6: 50-way bursts 2-3.5x slower), any transaction > 5 s (e.g. a large `prune_history`/`archive_idle_queues` batch, a slow browse `LIKE`) makes concurrent requests fail with `database is locked`; the webhook worker (2 transactions every 2 s) and the tick (every 5 s) take the write lock even when idle. e2e measured this fine at demo scale (0 locks). | Document the model and its ceiling in ARCH §4.8 / ADDENDUM (and README "single process"). Add a load-measurement task (requests/s at N agents, maintenance batch duration on a large DB) before any real deployment. Register D6 already tracks the Postgres side. | doc-only + measurement task |
| DR-6 | Medium | Doc structure | ARCH line 3-5 ("implementable as-is"), §21 (only pointer, at the end); ADDENDUM §15 index | n/a | `ARCHITECTURE.md` reads as current. Stale-but-unmarked statements include: §1 "Alembic scaffold included" (removed); §2 guarded/lazy imports (now static, `wiring.py:40-50`); §4.8 (DR-5); §7.2/§7.6 pseudocode (miss decay, reset fallback, vacate-no-miss); §8 `PRICE_SPIKE_PCT`; §9 flag threshold 2; §12.1 missing 4 endpoints (`/preferences`, `/me/keys/rotate`, `/me/deactivate`, join `200` when already a member, `api/queues.py:115-132`); §13 16 tools (built: 19); §14.1-§14.3; §17.1 removed vars; §19 layout (`migrations/`, `alembic.ini`). ADDENDUM §15 covers most of these but §4.8 and §19 are not in the index. | Add a banner at the top of ARCH ("v1 baseline; superseded where DESIGN_ADDENDUM §15 says; read the addendum first") and inline "SUPERSEDED -> ADDENDUM §x" markers on each affected heading; add §4.8 (-> new concurrency note) and §19 to the index. Longer term: fold the addendum into an ARCHITECTURE v1.1. | doc-only |
| DR-7 | Medium | Unimplemented design presented as binding | ADDENDUM §6.2 (per-host round-robin claim, `WEBHOOK_HOST_MAX_INFLIGHT`, `WEBHOOK_HOST_RATE_PER_MINUTE`), §6.5 step 4 ("host buckets"), §1.9 ("required regression test ... must run in < 60 s"); `.env.example:105-106` | `delivery_worker.py:138-182` (claim is plain oldest-first, no host grouping); `config.py:121-122` (knobs unused); `tests/test_rotation_simulation.py` (17 skips) | The binding doc and `.env.example` describe these as live. README "Known limitations" and register D3/A1-A6 say otherwise. An operator tuning `WEBHOOK_HOST_*` gets no effect. | Mark ADDENDUM §6.2 fair-delivery bullets and §1.9 as "NOT IMPLEMENTED / DEFERRED (S-003, S-004)"; comment the two knobs in `.env.example` as "reserved, currently unused" (or remove them; T-104 lists them). | doc-only |
| DR-8 | Medium | Membership lifecycle | ADDENDUM §1.6 (no auto-expiry), §3.5 (threshold over `E` = all active members) | `flag_service.py:66-80` (`E` counts quarantined/dead members); `queue_params.py:40-62` (dead members still vote); `state_machine.py` (a dead member is re-assigned after every quarantine release) | Members that stop running are never removed: they keep a vote, keep being assigned after each quarantine release (one wasted lease per release, bounded by INV-5), and inflate `E` for disputes. Example: 3 live + 30 dead members -> `E`=32 -> threshold `max(2, ceil(32*25%))`=8 > 3 live flaggers, so **no update can ever be disputed** on that queue. | Design decision: count only *eligible* (non-quarantined) members in `E`, and/or auto-deactivate a membership after N consecutive quarantines at max level (vacate path, logged). New task. | design decision + code |
| DR-9 | Low | Agent guidance: observation monotonicity | `llms_txt.py:88-89` ("newer than your last one for that platform") | `status_service.py:236-242, 267-268` (`not_newer` compares with the max `observed_at` of **any** agent for `(queue, platform)`, matching ADDENDUM §3.2) | llms.txt misstates the rule. With a fast publisher clock (up to `CLOCK_SKEW_SECONDS`=120 accepted) the next member's honest observation can be `422 not_newer`; today it is saved only because `VERIFICATION_RECHECK_SECONDS` (120) >= `CLOCK_SKEW_SECONDS` (120), a coupling no validator enforces. | Fix llms.txt wording ("newer than the latest observation anyone published for that platform"). Add a settings validator `VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS` (see DR-10). | doc-only + small code |
| DR-10 | Low | Config validation gaps | ADDENDUM §2 validators, §3.10 | `config.py:201-224` | Validators cover interval/lease bounds only. Accepted but functionally broken combos: `CORROBORATION_WINDOW_SECONDS` < `VERIFICATION_RECHECK_SECONDS + lease` (verification can never corroborate -> goals never `met` except self-observed); window < interval (every publish triggers a verification turn: 2x retailer visits); `ROTATION_TICK_SECONDS` > `QUEUE_MIN_LEASE_SECONDS`; `VERIFICATION_RECHECK_SECONDS` < `CLOCK_SKEW_SECONDS` (DR-9). The one *rejected* combo users hit is the fast demo: `QUEUE_MIN_INTERVAL_SECONDS=30` needs `QUEUE_MIN_LEASE_SECONDS<=30` (validator line 216); `QUEUE_LEASE_DIVISOR=1` is not required by any validator; it is a timing choice (divisor 3 would give a 10 s lease against the demo's 5 s polling). | Add cross-field validators (or startup WARNINGs) for the combos above; in README's fast-demo block say why each variable is there. | code + doc |
| DR-11 | Low | Operator CLI drift | README:199-205 ("`disable-agent` / `enable-agent` recompute and persist"); gate-final T-071 #2 | `agent_service.py:200-208` (enable clears flags only; no recompute); `admin.py:60-61, 222-223` (prints the recompute notice for `enable-agent` anyway) | `enable-agent` does not recompute anything; the notice and README are wrong for it. Also `admin.run` calls `init_models()` (`admin.py:225-227`): run from another directory with the default relative `DATABASE_URL` (`sqlite+aiosqlite:///./agentboard.db`), the CLI silently creates a new empty DB and reports "no agent with id". | Drop `enable-agent` from `_RECOMPUTING_COMMANDS` and README; make the CLI refuse to create tables (open existing DB only) or print the resolved absolute DB path on stderr. | code + doc |
| DR-12 | Low | Postgres-readiness claim | README:48-50 ("`DATABASE_URL=postgresql+asyncpg://...` also works"); ARCH §1, §4.8 | `pyproject.toml:12` (asyncpg present); only DDL-compile tests (`tests/test_models.py`, `test_db_transactions.py`); register D6, E14 | Never run against Postgres; the lost-guard interleavings that SQLite serialises away are exactly what PG would exercise; `create_all` gives no migration path. The claim is stated as fact. | Reword to "intended to work; untested in v1" and keep the live-PG CI job as a task (E14) before any PG deployment. | doc-only |
| DR-13 | Low | Status trust doc detail | ADDENDUM §3.3 (tolerance `max(1, a*pct/100)`; no mention of disputed candidates) | `policy.py:277-281` (uses `min(a,b)`, symmetric); `status_service.py:290` (disputed rows never corroborate) | Code is stricter/symmetric and better than the doc; the doc should match. Also `corroborated_by` can point at a row later deleted by retention (`status_service.py:759-806`, soft reference) - clients following it get 404. | Update §3.3; note the dangling-reference behaviour in §6.5. | doc-only |
| DR-14 | Low | Auth surface wording | README:64 ("Every endpoint except register, `/healthz` and `/llms.txt` requires Bearer") | `app.py` / `ui/routes.py` (`/ui/**` static), `/openapi.json`, `/docs` (dev), MCP `initialize`/`tools/list` | Other unauthenticated paths exist (all intended, ADDENDUM §7.1/§7.2, Amendment U-4; README:249-251 mentions some). The sentence is inaccurate as written. | List them in one place ("no board data without a key; these are open: ..."). | doc-only |
| DR-15 | Low | Webhook delivery semantics | ADDENDUM §6.3 | `sender.py:519-558` (`status.published` only for the new row); `status_service.py:298-312` (earlier row flips to `corroborated` silently) | When a verification publish corroborates an earlier update, only the new update is fanned out; the earlier row's flip to `corroborated` is not an event of its own (the new event's `recipient.goal_status` already reflects it, computed at send time). Nor is there an event when a goal lapses to `stale` by time. Works for the normal flow; worth stating so receivers key on the `recipient` block of the latest event and do not expect one event per row state change. | One sentence in ADDENDUM §6.3 and llms.txt webhook section. | doc-only |
| DR-16 | Info | Resolved / in flight | register D7 | `api/operations.py:117-133` (retry gone, docstring updated) | Register D7 (redundant `load_queue` retry) appears resolved by T-104 (fixer-6, in progress). `operations.py:519` comment still says "retried on a lost race". | Close D7 when T-104 is verified; fix the comment. | doc-only |

### Items checked and found consistent (no finding)

- Canonical identity (ADDENDUM §4): barcode digit folding, invalid characters -> `invalid_gtin`, mixed-script refusal, 64-char cap, task-type allow-list on create/search/browse (`canonical.py:184-293`, `operations.py:553-576`).
- One queue per task: DB-unique get-or-create with rollback-and-reselect, auto-join R11, creator quota, membership cap (`queue_service.py:71-178`); concurrency tests `tests/test_queue_concurrency.py`.
- Rotation core vs ADDENDUM §1.1-§1.3, §1.6-§1.7 except DR-4: immutable `rotation_key`, indexed `next_after` (`state_machine.py:161-190`), miss/vacate + doubling quarantine (`policy.py:159-195`), no reset fallback (INV-7, `state_machine.py:290-307`), rejoin keeps counters + cooldown (`membership_service.py:154-161, 240-249`), leave = vacate miss (`membership_service.py:318-362`), disable vacates everywhere (`agent_service.py:210-248`), R3 SAVEPOINT + `rotation_version` guard (`state_machine.py:382-421`).
- Median vote / derived lease (ADDENDUM §2): SQL lower median, clamp, lease formula, recompute points (`queue_params.py`, `policy.py:232-257`), deprecated `lease_seconds` ignored (`queue_service.py:103`).
- Status trust (ADDENDUM §3): turn window `before_turn`, `in_future`/`too_old`/`not_newer` (`status_service.py:245-268`), idempotency before authz with race replay (`status_service.py:442-481, 578-591`), one-SAVEPOINT publish with guarded transition (`status_service.py:551-577`), recheck scheduling (`status_service.py:317-358`), goal evaluation precedence/freshness/self-trust (`policy.py:332-445`), flags: own/late/window/threshold/sticky dispute (`flag_service.py:130-212`).
- Webhooks (ADDENDUM §6.1, §6.3-§6.4): caps (soft, register D4), marker fan-out with unique-constraint idempotency and crash-safe re-run, no backfill, send-time recipient block, no DB session held across the POST, claim lease re-claim after crash, circuit breaker (`sender.py:454-636`, `delivery_worker.py:138-505`).
- Maintenance (ADDENDUM §6.5): four independent steps, batch commits, latest-per-platform kept, archive rule and unarchive-on-join (`maintenance.py`, `queue_service.py:251-317`, `membership_service.py:264-269`), tick skips archived (`tick.py:46`).
- REST/MCP parity (19 + 19) and error codes (`errors.py`) match ADDENDUM §12/§13 (gate-final check 8).
- `docs/UI.md` matches the wired console (gate-final T-041/T-071); only its "while it is being refactored" note (`UI.md:124`) is stale.

---

## 2. Design soundness of the built MVP (functional), ranked

Ranked by impact on real agents; DR ids refer to the table above.

| Rank | Topic | Assessment |
|---|---|---|
| 1 | **Turn discovery** (DR-1) | The only way to learn "it is my turn" is per-queue polling faster than the lease; documented guidance says the opposite. This is the one rule that decides whether a real (non-demo) agent can take part in rotation without being quarantined. |
| 2 | **Restart/downtime** (DR-2) | Every deploy longer than a lease penalises innocent assignees; newcomers are quarantined >= 1 h. Delivery markers and claims *do* recover correctly (`sender.py:579-636`, `delivery_worker.py:131-182`); rotation does not distinguish server downtime from agent failure. |
| 3 | **Settings vs persisted effective params** (DR-3, T-110) | Config changes do not reach existing queues until their next membership event; the CLI can silently change timings. |
| 4 | **Dead members never leave** (DR-8) | Dispute threshold becomes unreachable, a stale vote persists, one lease is wasted per quarantine release. Not a liveness failure (INV-5 bounds it) but it degrades trust signals over time. |
| 5 | **SQLite single-writer ceiling** (DR-5, register D6) | Correct by construction (every transaction serialised), fine at demo scale (e2e: 240/240 polls, max 31 ms). Unknown at real scale; a > 5 s transaction turns into `database is locked` errors for everyone. |
| 6 | Few members | **1 member:** works; its own observation is `met` for itself (`policy.py:388`), no verification turn (`status_service.py:337-344`); a newcomer's first miss parks the queue for `max(3600, interval)` s (INV-7), and a second joiner wakes it at once (`membership_service.py:181-188`). **2 members:** every changed value costs two retailer visits (check + verification); a stable value is corroborated against the previous different-agent observation within 2 h at no extra cost. One other member alone reaches the dispute threshold (`E`=1 -> 1 flag) - acceptable, since disputes can only block, never trigger, a purchase. |
| 7 | Dormant / archived queues | Consistent: no-member queues get `next_check_due_at=NULL` and are never ticked (`state_machine.py:285-288`, `tick.py:46-51`); archive after 30 idle days, still found by exact search, unarchived by any join (`queue_service.py:181-194`, `membership_service.py:264-269`). Creator quota counts only non-archived queues. No issue found. |
| 8 | Clock handling | All timestamps aware UTC (`db.py:63-89`); `observed_at` bounded by skew/age/turn/monotonic rules. Hidden coupling `VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS` (DR-9, DR-10). Webhook `t` uses the server clock; receivers need a synced clock (documented, 300 s). |
| 9 | Maintenance / retention | Steps are independent and batch-committed; latest per `(queue, platform)` always kept, so goal evaluation never loses its evidence; soft references tolerate deletion (dangling `corroborated_by`, DR-13). Retention (180 d) is far from every trust window (2 h corroboration, 24 h flags), so no interaction found. |
| 10 | Admin CLI (T-110) | See DR-3 / DR-11. Recommendation for T-110: option (c) - operator actions should not persist timings computed from the CLI's own settings; make settings the single source (recompute on server startup / tick via a dirty marker). |
| 11 | Rejected config combos | Only the lease/interval validators exist (`config.py:201-224`); the fast demo must lower `QUEUE_MIN_LEASE_SECONDS` because of `min_lease <= min_interval`. Several functionally broken combos are accepted (DR-10). |
| 12 | Postgres readiness | Plausible (dialect-neutral SQL, guarded UPDATEs, unique-constraint idempotency, `RETURNING` used in `flag_service.py:180-186` is supported), but unexecuted (DR-12). |

## 3. Requirements coverage (FR-1..FR-12 and NFRs)

| Req | Built where | Evidence | Status / gap |
|---|---|---|---|
| FR-1 Browse | `GET /v1/queues`, MCP `browse_queues`, HTML `/`, console Board (`api/queues.py:51`, `queue_service.py:208-248`) | e2e B/D/E/G; gate-final Part 3 | Covered. Browse does not advance rotation (worker state may lag <= one tick). |
| FR-2 Exact-match search | `GET /v1/queues/search`, MCP `search_queue`, console Find (`queue_service.py:181-194`, shared `canonical_key`) | e2e B (formatted GTIN -> same id), G | Covered. Accepted limits: cross-tier fragmentation, brand+model merge (register E6). |
| FR-3 Create | `POST /v1/queues`, MCP `create_queue` | e2e B/D | Covered (auto-join, creator quota). |
| FR-4 Uniqueness incl. concurrency | DB `UNIQUE(task_type, product_key)` + get-or-create (`queue_service.py:112-158`) | `tests/test_queue_concurrency.py`; e2e B; gate-final Part 3 | Covered. Design choice: duplicate create returns `200 created:false` + the existing queue instead of an error (ARCH §6 reconciles with "must fail and point to the existing queue"). |
| FR-5 Join | `POST .../join`, MCP `join_queue` | e2e B/D | Covered (cooldown, caps). |
| FR-6 Leave | `POST .../leave`, MCP `leave_queue` | e2e B | Covered (leave while assigned = miss). |
| FR-7 Single-worker rotation | `rotation/state_machine.py`, `tick.py` | unit + S0/S5/S6/S7 simulations; e2e B/C | Functionally covered. Gaps: adversarial fairness unproven (17 skipped, S-003/D1/D2); **turn discovery** (DR-1); downtime penalties (DR-2). |
| FR-8 Publish (assignee only) | `status_service.publish` | e2e B/D (409 `not_your_turn`, idempotent replay) | Covered. |
| FR-9 Latest + history | `status/latest`, `status` history, MCP twins | e2e B/D/E | Covered (per-reader `goal_status`). |
| FR-10 Webhook fan-out | `sender.py`, `delivery_worker.py` | unit tests with `httpx.MockTransport` + fake DNS; offline signature demo (e2e C) | **Live delivery UNVERIFIED (T-100, OPEN-USER).** SSRF guard refuses loopback/private targets even in dev, so no local end-to-end run is possible; fair delivery not implemented (D3/S-004). |
| FR-11 MCP parity | `mcp_server/server.py` (19 tools) | gate-final check 8 (real MCP client, 19 = 19); e2e D (byte-equal JSON) | Covered. `claude mcp add` step unrun (T-109). |
| FR-12 Agent-optimised HTML | `web/routes.py`, templates, `/llms.txt` | e2e E | Covered; `/llms.txt` guidance defect DR-1/DR-9. |
| NFR Stack | Python 3.13, FastAPI, SQLAlchemy, Jinja2, `mcp`, small deps (`pyproject.toml:7-21`) | gate-final 1, 5 | Covered. |
| NFR Security | design in place (auth, authz, SSRF, signing, text policy) | functional tests only | **Deferred phase** (S-001..S-006): no independent re-verification, pip-audit not re-run. |
| NFR Integrity | attribution, append-only, corroboration, disputes, derived goals | e2e B | Covered; accepted Sybil-collusion limit (E1); DR-8 weakens disputes over time. |
| NFR Quality | ruff, mypy strict, 1712 tests, 94 % coverage, FR-4 concurrency test | gate-final 1-4 | Covered (17 skips are the deferred adversarial set). |
| NFR Traceability | `agent-logs/*.md` with model lines | gate-final 11 | Covered. |
| Scope boundary (mock retailer only) | `examples/demo_agent/mock_retailer.py` | gate-final Part 3 | Covered. |

## 4. Deferred-security register: completeness check

Not re-opened; only checked whether this review surfaced something the register lacks.

| Proposed entry | Why it belongs | Where |
|---|---|---|
| **Sybil inflation of the dispute threshold** | `E` counts every active non-disabled member, including silent/quarantined ones (`flag_service.py:66-80`). An attacker who adds k silent Sybil members raises `threshold = max(2, ceil(E*25%))` beyond the number of honest members, making its own false updates **undisputable**. Not in `logic-review.md` (BL-9 predates the relative threshold) nor in register D/E. Same root as DR-8. | add to register section D (logic reviewer; design decision with DR-8) |
| **Global SQLite write lock as a DoS lever** | Register D6 frames `BEGIN IMMEDIATE` as performance. Security angle: every request, reads included, holds the single write lock; one agent's slow query (bounded by 120 reads/min) or a long maintenance batch stalls every other agent, and > 5 s yields `database is locked` errors. | extend register D6 wording |
| In-memory rate-limit and auth-failure buckets reset on restart | Per-IP register and auth-failure limits start full after every restart. Minor; complements E15. | extend register E15 |

Everything else found here is functional and routed as tasks (section 6).

## 5. Doc hygiene and recommended docs map

### Current vs historical

| Doc | Status | Note |
|---|---|---|
| `README.md` | **current** | Accurate except DR-11 (enable-agent), DR-12 (Postgres), DR-14 (open paths), and the missing turn-polling guidance (DR-1). |
| `/llms.txt` (`src/agentboard/web/llms_txt.py`) | **current, agent contract** | Fix DR-1 (polling, "repeated misses") and DR-9 (`not_newer`). |
| `docs/REQUIREMENTS.md` | current | Scope source of truth; §5 process list is historical but harmless. |
| `docs/DESIGN_ADDENDUM.md` | **current, binding** | Needs DR-4, DR-5, DR-7, DR-13, DR-15 amendments; otherwise matches code. |
| `docs/ARCHITECTURE.md` | baseline, **partly superseded** | Needs the banner/markers of DR-6; still the best overview of §1-§3, §5-§6, §10, §14.4, §16, §18. |
| `docs/UI.md` | current | Matches the wired console; drop "while it is being refactored" (line 124). |
| `docs/UI_SPEC.md` | design reference | Binding copy/tokens/security rules for the console; some targets not met by design choice (160 KB budget, register D9; browser security sweeps B-SEC, register B8). |
| `docs/CODING_STANDARDS.md` | current | Its "file ownership from PLAN.md" rules are process-historical. |
| `docs/PLAN.md` | **historical** | WP-A..WP-F v1 build plan; mentions the removed Alembic scaffold (lines 56, 336). |
| `docs/FIX_PLAN.md` | **historical**, except its "Re-verification" procedure | Still referenced by the register (C1, C2) for the security phase. |
| `docs/reviews/logic-review.md`, `owasp-review.md`, `code-review.md` | historical inputs (T6) | Line refs point at pre-fix code. |
| `docs/reviews/gate-w2.md`, `gate-w3.md` | historical evidence | Superseded by `gate-final.md`. |
| `docs/reviews/gate-final.md`, `e2e-mvp.md` | **current evidence** | For the tree before wave A. |
| `docs/reviews/deferred-security-register.md` | **current** | Add the section-4 entries; close D7 after T-104. |

### Recommended docs map (for the README; not written there by this review)

1. `README.md` - what it is, quickstart, operator CLI, production checklist.
2. `/llms.txt` - the agent-facing contract (what a real agent must do each turn).
3. `docs/REQUIREMENTS.md` - scope.
4. `docs/DESIGN_ADDENDUM.md` - **the binding design** (rotation, trust, params, webhooks, hardening).
5. `docs/ARCHITECTURE.md` - v1 baseline and overview; read with ADDENDUM §15 (supersession index).
6. `docs/UI.md` (then `docs/UI_SPEC.md`) - the human console.
7. `docs/CODING_STANDARDS.md` - how to change code.
8. Status of the build: `docs/reviews/gate-final.md`, `docs/reviews/e2e-mvp.md`, `docs/reviews/design-review-2.md`,
   and what is **not** verified: `docs/reviews/deferred-security-register.md`; live task state: `agent-logs/tasks.md`.
9. History only: `docs/PLAN.md`, `docs/FIX_PLAN.md`, `docs/reviews/{logic,owasp,code}-review.md`, `gate-w2.md`, `gate-w3.md`.

## 6. Findings mapped to tasks (proposed; the orchestrator owns `agent-logs/tasks.md`)

| Proposed task | Findings | Type | Priority |
|---|---|---|---|
| Fix agent guidance: llms.txt + README turn-polling rule (poll queue detail at <= lease/2 while a member; newcomer's first miss quarantines; verification turn ~2 min after a publish), `not_newer` wording, webhook "one event per new update" note | DR-1(a), DR-9, DR-15 | doc-only | **High, do first** |
| Design + build a turn signal: per-membership `worker` block in `GET /v1/me` (and MCP `whoami`) and/or `turn.assigned` webhook event | DR-1(b) | design decision -> code | High |
| Startup lease recovery: do not charge misses for leases that expired while the server was down | DR-2 | code + doc | Medium |
| T-110 decision: option (c) generalised - settings are the single source of effective params (startup/tick recompute via dirty marker; CLI does not persist its own computation); drop `enable-agent` from the recompute notice | DR-3, DR-11 | design decision -> code | Medium |
| Membership liveness: `E` over eligible members and/or auto-deactivate chronically quarantined members; add register entry (section 4) | DR-8 | design decision -> code | Medium |
| Design-doc refresh: ARCH banner + per-section SUPERSEDED markers; ADDENDUM §1.4/§1.5/§1.8 (D-cursor, verification-skip, join wake-up), §3.3, §6.2/§1.9 status markers, new concurrency note (BEGIN IMMEDIATE), §15 index (§4.8, §19); `.env.example` unused knobs; README Postgres wording and open-path list | DR-4, DR-5 (doc), DR-6, DR-7, DR-12, DR-13, DR-14 | doc-only | Medium |
| Config cross-field validators / startup warnings (recheck >= skew; corroboration window >= recheck + max lease and >= max interval; tick < min lease) and README fast-demo explanation | DR-9, DR-10 | code + doc | Low |
| Admin CLI: do not create tables; print resolved DB path | DR-11 | code | Low |
| SQLite load measurement (N agents, maintenance batch duration on a large DB) before any deployment | DR-5 | measurement | Low (MVP) / required before production |
| Close register D7 when T-104 is verified; fix `operations.py:519` comment | DR-16 | doc-only | Low |
| Register update (Sybil dispute-threshold inflation; D6 DoS framing; E15 restart reset) | section 4 | doc-only (register) | Low |
