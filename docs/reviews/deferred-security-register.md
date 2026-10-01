# AgentBoard - consolidated deferred-security register

Written by `verifier-w3` (2026-09-30), read-only consolidation. This is the single list to use when the user
re-opens the **security phase**. Nothing here was executed by the verifier (user directive: functional gate only).

Sources read: `agent-logs/coder-fx-{1..6}.md`, `coder-ui.md`, `fixer-{1,2,3}.md`, `graphify-*.md`, `verifier-w2.md`,
the orchestrator log (`agent-logs/orchestrator.md`, "Deferred-security register" + per-package DEFERRED notes),
`docs/reviews/{code,owasp,logic}-review.md`, `docs/FIX_PLAN.md` (finding -> disposition table), `docs/DESIGN_ADDENDUM.md`
section 14 and Amendment U, and the README "Known limitations". Severities are the sources' own; none is re-judged here.

State of the build at hand-off (verified by verifier-w3, see `gate-w3.md`): 1697 passed / 17 skipped / 0 failed x3;
the code for every fix package (FX-1..FX-6) and the console exists. What is deferred is **proof, re-verification and
adversarial testing**, plus the few design gaps listed in section D.

Legend for "Origin agent": FX-n = `coder-fx-n`; UI = `coder-ui`; ORCH = orchestrator log.

**Update 2026-09-30 (architect Opus 5.5, task T-114, from `docs/reviews/design-review-2.md` section 4):**
added D10 = task **S-007** (Sybil inflation of the dispute threshold); extended D6 (write lock as a DoS
lever) and E15 (in-memory buckets reset on restart); D7 marked "being removed in T-104 — pending
verification"; D1 notes that D-cursor is now documented in `DESIGN_ADDENDUM.md` §1.4.

---

## A. Skipped tests (marked, still in the suite)

All 17 are `pytest.mark.skip(reason="DEFERRED security phase: BL-1")` via the `DEFERRED` marker at
`tests/test_rotation_simulation.py:788` (confirmed with `pytest -rs`). They are kept unweakened.

| # | Item | Finding IDs | What is missing / skipped | Where (file / test) | Origin agent | Suggested reviewer / next step |
|---|---|---|---|---|---|---|
| A1 | S1 ping-pong Sybils cannot starve honest members (4 skips: seeds x profiles) | BL-1 | Adversarial 48 h simulation, 3 honest + 2 ping-pong Sybils, prod and FAST profiles | `tests/test_rotation_simulation.py::test_s1_pingpong_sybils_cannot_starve_honest` (line 833) | FX-3 (`coder-fx-3.md` "Scope change", "DEFERRED") | security-reviewer-logic re-run, after the D1 design decision |
| A2 | S1 reviewer variants at production defaults (3 skips: 10H+2PP, 3H+3PP, 1H+1PP) | BL-1 | Same, larger/smaller honest:Sybil ratios; the 10H+2PP variant is the one that exposed the newcomer-starvation issue (D1) | `test_s1_reviewer_variants_prod_defaults` (line 853) | FX-3 | logic reviewer; expected to fail until D1 is decided |
| A3 | S2 ten silent Sybils bounded (2 skips) | BL-1 | Throughput bound with 10 silent newcomers (observed 0.90-0.91 of baseline before skipping) | `test_s2_ten_silent_sybils_bounded` (line 869) | FX-3 | logic reviewer |
| A4 | S3 thirty silent Sybils bounded (4 skips) | BL-1 | Design target >= 0.8 of baseline; observed 0.789-0.819 (see D2: unreachable by construction) | `test_s3_thirty_silent_sybils_bounded` (line 879) | FX-3 | architect decision on the target (D2), then logic reviewer |
| A5 | S4 abandoners quarantined (2 skips) | BL-1 | Abandoner scenario (observed 304 = 1.0 of baseline before skipping) | `test_s4_abandoners_are_quarantined` (line 900) | FX-3 | logic reviewer |
| A6 | S8 tiny-lease attacker vote is one vote (2 skips) | BL-1, BL-2/SEC-5 | Attacker-vote / tiny-lease scenario | `test_s8_tiny_lease_attacker_vote_is_one_vote` (line 982) | FX-3 | logic reviewer |

Kept and running (functional, NOT deferred): S0 baseline, S5 lone silent member, S6 slow honest never quarantined,
S7 operator disables mid-turn (8 tests in the same file).

Conditional skips (inactive now, listed for completeness; not security items): `tests/test_ui_integration.py:22`
(`skipif(not _wired())`), `tests/test_ui_stub_contract.py:14,16` (`pytest.skip` if DTOs not importable / not v1.1),
`tests/test_ui_js_runner.py:14` (`skipif(node missing)`). All carry reasons; none skipped in the verified run.

## B. Tests that were planned but never written (or written only functionally)

| # | Item | Finding IDs | What is missing | Where (file / test) | Origin agent | Suggested reviewer / next step |
|---|---|---|---|---|---|---|
| B1 | Webhook fairness suite | BL-7, SEC-4 | Whole file not created: `test_tarpit_host_cannot_starve_other_hosts` (199 tarpit subs + 1 honest), `..._per_host_inflight_cap`, `..._host_rate_limit_defers_without_consuming_attempts`. (Per-agent/per-host subscription caps, circuit breaker and "slow attempt does not block others" ARE covered functionally in `tests/test_webhook_delivery.py`, e.g. `TestWake::test_a_slow_attempt_does_not_block_other_deliveries`.) | `tests/test_webhook_fairness.py` (absent) - `docs/FIX_PLAN.md` FX-6 table | FX-6 (`coder-fx-6.md` "DEFERRED") | write after D3 (fair delivery) is implemented |
| B2 | MCP `GET`/`DELETE /mcp` 405 without auth | SEC-2 | Two planned tests absent; behaviour lives in `app.py` and is covered by FX-2's `tests/test_platform.py` | `tests/test_mcp_tools.py::test_get_mcp_405_immediately_without_auth`, `::test_delete_mcp_405` (absent) | FX-5 (`coder-fx-5.md` "DEFERRED") | OWASP reviewer; add prove-it-fails |
| B3 | REST-level opaque webhook guard failures | SEC-15 | Parametrised test absent: `[loopback, private, dns_failure, no_addresses]`; opaque code (`webhook_url_not_allowed`, 422) works and has functional tests in `test_ssrf_guard.py` / `test_webhook_delivery.py` | `tests/test_rest_api.py::test_webhook_guard_failures_opaque` (absent) | FX-5 | OWASP reviewer |
| B4 | XSS / hostile-text corpus (console) | BL-8, SEC-6, U-6 | Corpus test never written; fixture exists and is unused | `tests/test_ui_js/xss.test.mjs` (absent); fixture `tests/test_ui_stub/fixtures/hostile_strings.json` | UI (`coder-ui.md` "DEFERRED") | UI security review (AM-4) |
| B5 | Prove-it-fails exercises | UI U-5/U-6; FX-2 headers | Banned-token / innerHTML lint and CSP header test were written and pass but never proven by temporarily breaking the rule | `tests/test_ui_static_lint.py`, `tests/test_ui_server.py` (CSP), `tests/test_ui_integration.py::test_integration_headers_not_overwritten` | UI; also FX-2 ("no pre/post-fix evidence runs") | verifier/OWASP reviewer: mutate, expect red, restore |
| B6 | Raw-ASGI path-traversal tests for `/ui/**` static server | U-4 | Not written | (would be in `tests/test_ui_server.py`) | UI | OWASP reviewer |
| B7 | `dom.js` rejection tests + `api.js` key-never-in-error/URL negative tests | U-3, U-6 | `on*`, `style`, `src`, `href` allow-list rejections; key not present in errors/URLs | `tests/test_ui_js/dom.test.mjs` (functional only), `tests/test_ui_js/api.test.mjs`, `auth.test.mjs` | UI | UI security review |
| B8 | Browser sweeps B-SEC-1..6 | U-3, U-5, U-6 | CSP / Trusted-Types violation sweep, key-in-DOM/storage inspection, frame-blocking check, `stub-hostile` layout+assertions | `docs/UI_SPEC.md` (browser test plan); `coder-ui.md` | UI | headless-browser session by a security reviewer |
| B9 | Prove-it-fails / pre-fix evidence for all FX regression tests | all FIX_PLAN "fail before fix" rows | FX-2, FX-5, FX-6 recorded no pre-fix failure evidence after the scope change (FX-3 states pre-fix numbers were not re-run; FX-4 ran mutation checks) | whole `tests/` | FX-2, FX-3, FX-5, FX-6 | logic/code reviewers, re-verification step in `docs/FIX_PLAN.md` |
| B10 | Hostile-input tests for SEC-1/SEC-3 written before the scope change | SEC-1, SEC-3 | Code + tests exist (`test_platform`, `test_main`, `test_rate_limit::TestSpoofedForwardedForThroughRealUvicorn`); the orchestrator register lists "hostile-input tests deferred" - i.e. their re-execution/independent verification is deferred, not their existence | `tests/test_platform.py::test_chunked_*`, `tests/test_rate_limit.py` | FX-2 (`coder-fx-2.md` "DEFERRED") | OWASP reviewer |
| B11 | Abuse-oriented webhook tests: SSRF fuzzing, hostile corpora | SEC-4, SEC-15, BL-11 | None written beyond the pre-existing SSRF suite (241 tests in `test_ssrf_guard.py` kept) | `tests/test_ssrf_guard.py` | FX-6 | OWASP reviewer |
| B12 | FX-1 / FX-4 logs have no DEFERRED section | - | Process gap noted by verifier-w2 (both built their tests before the scope change; nothing deferred) | `agent-logs/coder-fx-1.md`, `coder-fx-4.md` | ORCH (verifier-w2 note) | none needed unless reviewers want an explicit "nothing deferred" line |

## C. Activities never run (security reviewer / tooling work)

| # | Item | Finding IDs | What is missing | Where | Origin agent | Suggested reviewer / next step |
|---|---|---|---|---|---|---|
| C1 | Security re-verification of every finding by ID | BL-1..17, SEC-1..23, CR-1..25 | The three reviewers' "Re-verification" section (Closed / Partially closed / Open / Accepted, with evidence) and re-check of their "Tested and held" lists; gate = no open High/Critical and no regression | append to `docs/reviews/{logic,owasp,code}-review.md`; procedure in `docs/FIX_PLAN.md` "Re-verification" | ORCH (deferred register) | security-reviewer-logic, security-reviewer-owasp, code-reviewer (same three) |
| C2 | Re-run of reviewer attack scripts | BL-1..BL-17, SEC-* | `live_starve.py`, `sim_rotation.py`, `sim2.py`, `sim_misc.py`, `live_limits.py`, `live_status.py`, `live_obs.py` (+23:30 laundering), `live_inject.py`, `dup_live.py`, `canon.py`, `sim_webhook.py` W1-W4, `sim_scale.py 1000 300`, `sim_tick.py 3000`, `sim_disabled.py`; OWASP `t7_mem.py` (chunked 300 MB), `t3_sse.py`/`t3d.py`, `t8_rate.py`, `t6b_http.py`, `t4_ssrf.py`, `t5_sender.py`, `t9_inj.py`, `t10_wh.py`, `t11_db.py`; each twice (prod defaults; `QUEUE_MIN_INTERVAL_SECONDS=30 QUEUE_MIN_LEASE_SECONDS=10 REJOIN_COOLDOWN_SECONDS=0`) | `docs/FIX_PLAN.md` "Re-verification" list | ORCH | the same reviewers, adapting scripts to the v1.1 contract (409 `rejoin_cooldown`, interval floors) |
| C3 | Dependency audit re-run | SEC-9, CR-16 | `pip-audit` on the locked set (`uv export --frozen --format requirements-txt --no-hashes -o /tmp/req.txt && uvx pip-audit --strict -r /tmp/req.txt`; the export command was confirmed to work by verifier-w3, pip-audit itself was not run). Last clean run was before the scope change (fastapi 0.141.1 / starlette 1.7.0 / cryptography 50 / pytest 9, `coder-fx-2.md`) | `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml` (audit step) | FX-2 | OWASP reviewer / CI |
| C4 | UI security review | U-3, U-5, U-6, AM-4 | XSS / `textContent`-only rendering, CSP correctness, API-key handling in the browser, polling/rate-limit behaviour, against the REAL backend | `src/agentboard/ui/**`, `docs/UI.md`, `docs/UI_SPEC.md` | UI, ORCH (AM-4) | security-reviewer-owasp + a browser session |
| C5 | Adversarial rotation simulations | BL-1 | See section A (skipped) - execution, plus the pre-fix vs post-fix comparison | `tests/test_rotation_simulation.py` | FX-3 | logic reviewer |
| C6 | SSRF fuzzing / abuse run against the sender | SEC-4, SEC-15, BL-7 | Not run against this build | `src/agentboard/webhooks/ssrf_guard.py`, `sender.py` | FX-6 | OWASP reviewer |
| C7 | Spoofed-XFF / chunked-flood / header-matrix / penetration-style probes | SEC-1, SEC-3, SEC-10, SEC-16, SEC-17 | Live probes not re-run (unit tests exist) | `app.py`, `main.py`, `security/**` | FX-2 | OWASP reviewer |
| C8 | Key-rotation / deactivation hardening extras | SEC-8 | Beyond the implemented immediate-invalidation; see C9 | `services/agent_service.py`, `api/agents.py`, `admin.py` | ORCH register | OWASP reviewer |
| C9 | Console un-run functional/a11y sweeps (not security, but pending) | - | Screen-reader pass B-SR; 60 s `stub-expire` sweep; `stub-slow` / `stub-flaky` / `stub-hostile` screenshots; dark-theme states beyond error/404/legacy | `coder-ui.md` "Not run" | UI | E2E/gate verifier if cheap |
| C10 | Console exercised only against the stub API | UI | Stub-contract test passes against real DTOs; a real-backend browser run is owned by `verifier-e2e` (not this gate) | `tests/test_ui_stub_contract.py` | UI (ORCH) | verifier-e2e |

## D. Open design issues (need a decision before the related tests can pass)

| # | Item | Finding IDs | What is missing | Where | Origin agent | Suggested reviewer / next step |
|---|---|---|---|---|---|---|
| D1 | **Verification / Recovery-turn starvation of honest newcomers.** Verification and Recovery turns move the cursor to the next *reliable* member; with >= 2 reliable members the picks can lock into a parity that never reaches unproven members. Applied fix D-cursor (a Verification turn does not move `last_assigned_membership_id`; INV-2 asserted over non-verification turns) only partly helps: post-fix, 10H+2PP prod: honest-1 unassigned 4:59:15 vs window 3:40; S3/S2 FAST honest-0 unassigned 2:54:55; S3 prod honest-2 unassigned 1 d 22 h. Remaining cause not analysed (Recovery jumps over unproven non-delinquent members behind a delinquent one; INV-3 only protects reliable members). Suggested (by FX-3/ORCH): Recovery must not skip unproven non-delinquent members, or give newcomers a guaranteed turn per lap. Honest-only baseline (S0) is fine, so it does not block the MVP. | BL-1 | Architect decision + implementation + un-skip A1/A2 | `src/agentboard/rotation/state_machine.py` (`_next_after`, cursor handling), DESIGN_ADDENDUM section 1; D-cursor deviation "ACCEPTED pending architect review" — **2026-09-30 (T-114): D-cursor is now the documented rule (ADDENDUM §1.4, §1.8 INV-2); the residual starvation analysis above stays OPEN here** | FX-3 (`coder-fx-3.md` "Open issues" 2; `orchestrator.md`) | architect (Opus 5.5) then logic reviewer |
| D2 | **S3 target 0.8 unreachable by construction:** 30 silent newcomers each entitled to ~6 probation turns in 48 h waste ~one lease per check cycle: 1140/1440 ~ 0.79 (measured 0.789-0.819). | BL-1 | Decide: lower target / change probation rule; then re-enable A4 | design target in DESIGN_ADDENDUM section 1.9 (INV list) / `test_s3_thirty_silent_sybils_bounded` | FX-3 | architect |
| D3 | **Fair webhook delivery not implemented:** per-destination-host round-robin claiming, `WEBHOOK_HOST_MAX_INFLIGHT`, `WEBHOOK_HOST_RATE_PER_MINUTE` in-process token bucket. The two settings exist but are unused (verified: referenced nowhere in `src/` outside `config.py`). Implemented: subscription caps at registration, circuit breaker, continuous worker pool with per-attempt isolation. | BL-7, SEC-4 | Implement + write B1 | `src/agentboard/webhooks/delivery_worker.py` (`claim_due`), `config.py` (`webhook_host_max_inflight`, `webhook_host_rate_per_minute`) | FX-6 | architect / OWASP reviewer |
| D4 | **Cap races:** per-agent / per-host webhook subscription caps are read-then-write and can overshoot under concurrency ("hard, race-proof enforcement is deferred"). | BL-7, SEC-4, BL-11 | Race-proof enforcement + a concurrent test | `src/agentboard/webhooks/sender.py` (~lines 286-302, `_check_caps`-style logic) | FX-6 | OWASP reviewer |
| D5 | **Delivery poisoned-row handling / fan-out ceilings under adversarial load:** bounded only by `FANOUT_BATCH=200`; host-bucket pruning n/a (no host buckets exist). | BL-11 | Poisoned-row policy, per-pass ceilings | `src/agentboard/webhooks/sender.py` (`fan_out_pending`), `maintenance.py` | FX-6 | logic reviewer |
| D6 | **SQLite write serialisation consequences of the fixer-2 engine change** (`BEGIN IMMEDIATE`): reads ~9 % slower sequentially, 50-way bursts 2-3.5x wall time; any code holding one session open while awaiting a second session on the same DB waits 5 s (`busy_timeout`) then fails. True overlapping-writer interleavings are reachable only on Postgres and are modelled in tests by ending the first transaction. **Security angle (added 2026-09-30, design-review-2 section 4 / DR-5): the single write lock is a DoS lever.** Every transaction, read-only request sessions included, holds the one lock (`src/agentboard/db.py:92-128`; model in DESIGN_ADDENDUM §16). One agent's slow query (its rate is bounded by 120 reads/min, its *duration* is not), a long maintenance batch, or an operator CLI run stalls every other agent, and any wait over 5 s turns into `database is locked` (500) for them. Not measured at scale (T-118). | CR-11, CR-3, DR-5 | Postgres run of the lost-guard tests; performance re-measure (T-118); for the security phase: worst-case transaction duration per endpoint (browse `LIKE` on a large DB, maintenance batches), per-request statement timeout or read path outside `BEGIN IMMEDIATE`, and whether one agent can hold the lock long enough to starve others | `src/agentboard/db.py` (`_install_sqlite_listeners`), `tests/test_db_transactions.py`, `tests/test_rotation.py::TestRaces`, `tests/test_status_service.py` | fixer-2, fixer-3 | code-reviewer |
| D7 | **Redundant SQLite retry in `api/operations.py::load_queue`** (FX-5's bounded retry + `TestConcurrentAdvanceRetry`) is now redundant after the engine fix; may mask lock errors in a security run. **Status 2026-09-30: being removed in T-104 (fixer-6) — pending verification.** In the current tree the retry loop is gone (`api/operations.py:116-133`) and `TestConcurrentAdvanceRetry` is replaced by `TestConcurrentAdvance` (`tests/test_rest_api.py:1292`); close this row when T-104 is verified; the stale comment "retried on a lost race" at `api/operations.py:519` should go with it (DR-16). | CR-11, DR-16 | Removal / re-evaluation → verify T-104 | `src/agentboard/api/operations.py`, `tests/test_rest_api.py` | FX-5, fixer-2 | code-reviewer (cleanup) |
| D8 | **FastAPI 0.141 nests routers (`_IncludedRouter`)**: `app.routes` sweeps see 0 routes; auth-coverage sweeps must walk `app.openapi()["paths"]` (the existing test was adapted). Reviewer scripts that enumerated `app.routes` need adapting. | SEC-1..SEC-21 tooling | Adapt any route-sweep scripts | `tests/test_rest_api.py::TestAuthRequiredEverywhere` | FX-2 | OWASP reviewer |
| D9 | **Console size budget 240 KB vs spec 160 KB** (no build/minify step; measured 241,497 bytes of JS+CSS, 242,911 bytes for all static files, after T-140; budget 245,760) accepted for MVP. | (UI spec) | Revisit | `tests/test_ui_static_lint.py` | UI | designer / UI reviewer |
| D10 (**S-007**) | **Deliberate Sybil inflation of the dispute threshold (remaining part).** The threshold base was decided by T-117 (DR-8): `E` now counts only LIVE eligible flaggers (active, agent not disabled, not quarantined, joined before the update, not the publisher's own membership; the flagging member always counts; `src/agentboard/services/flag_service.py:69-99`, `threshold = max(1, min(E, max(2, ceil(E*25%))))`, `policy.py:339-348`), and a member that keeps being quarantined is removed automatically (`AUTO_LEAVE_QUARANTINE_LEVEL`, default 4, `0` = off). So silent or dead members no longer block disputes (3 live + 30 dead -> threshold 2). **Still deferred:** the deliberate form, Sybil accounts that stay "live" by publishing now and then (keeping `E` high, or occasionally lowering their quarantine level) so that the attacker's own false updates from another account remain undisputable, e.g. 3 honest + 30 Sybils that stay eligible -> threshold 8 > 3. Mitigating today: a disputed update only blocks, never triggers, a purchase, and `goal_reached` still needs corroboration by a different agent (DESIGN_ADDENDUM §3.6). | DR-8 (design-review-2 section 4), BL-9, SEC-20; base decided by T-117 | Adversarial test: k Sybils that publish just often enough to stay eligible + 1 lying Sybil vs n honest flaggers; decide whether `E` should count only recent publishers, or cap Sybils per creator/IP | `src/agentboard/services/flag_service.py` (`_eligible_flaggers`), `src/agentboard/policy.py` (`dispute_threshold`), DESIGN_ADDENDUM §3.5 | design-review-2 (plan-reviewer-2), added by architect T-114, narrowed by T-117 / T-120 | security-reviewer-logic (security phase) |

## E. Accepted limitations and deferred features (documented; not failures)

Source: `docs/DESIGN_ADDENDUM.md` section 14, `docs/FIX_PLAN.md` disposition table, README "Known limitations".

| # | Item | Finding IDs | Disposition | Origin |
|---|---|---|---|---|
| E1 | Colluding Sybils corroborating each other's false data | BL-3 | accepted (agents must re-verify at the retailer); N-of-M / reputation is v2 | DESIGN_ADDENDUM 14 |
| E2 | No rotation penalty for disputed publishers | BL-3 #4, BL-9 | not adopted (would let a Sybil quorum quarantine honest publishers) | DESIGN_ADDENDUM 14 |
| E3 | A Sybil majority can move the effective interval within [300, 3600] s | BL-2/SEC-5 | accepted (median vote, bounded by floors) | DESIGN_ADDENDUM 14 |
| E4 | Per-queue member cap | BL-7, BL-11 | not adopted (lock-out DoS) | DESIGN_ADDENDUM 14 |
| E5 | Webhook ownership echo challenge | BL-7, SEC-4 | deferred (v2) | DESIGN_ADDENDUM 14 |
| E6 | Cross-tier identity fragmentation, whole-script confusables, `&` != `and`, brand+model merge | BL-6(d) | accepted | DESIGN_ADDENDUM 14 |
| E7 | ISBN-10 input | - | deferred (usability) | DESIGN_ADDENDUM 14 |
| E8 | Open registration / Sybil economics | BL-13 residual | accepted (product decision) | DESIGN_ADDENDUM 14 |
| E9 | Any registered agent reads all queue data | BL-16, SEC-22 | accepted (documented) | DESIGN_ADDENDUM 14, README |
| E10 | MCP `initialize` / `tools/list` and `/openapi.json` unauthenticated (schema only) | SEC-19, SEC-11 | accepted | DESIGN_ADDENDUM 14 |
| E11 | 300 s replay window, receiver-side dedupe | BL-15 | accepted | DESIGN_ADDENDUM 14 |
| E12 | API key expiry / rotation grace window | SEC-8 | deferred | DESIGN_ADDENDUM 14 |
| E13 | Admin HTTP role | BL-10 | not adopted (operator CLI) | DESIGN_ADDENDUM 14 |
| E14 | Live Postgres CI job | CR-7 | deferred (DDL compile test instead) | DESIGN_ADDENDUM 14 |
| E15 | Shared rate-limit store / multi-worker. **Also (added 2026-09-30, design-review-2 section 4):** all buckets live in process memory (`src/agentboard/security/buckets.py:120-188`, `InMemoryBucketStore`), so every restart resets them to full — including the per-IP `register` limit and the per-IP auth-failure limit (`buckets.py:36-40, 264`). A client that can trigger or wait for restarts gets a fresh budget each time. Minor; the same shared/persistent store that multi-worker needs would fix it. | SEC-13, SEC-3 | accepted (v1, `UVICORN_WORKERS=1` enforced); restart reset noted | DESIGN_ADDENDUM 14, design-review-2 |
| E16 | Per-platform `source_url` host allow-list | BL-8 | deferred (no reliable platform->host map) | DESIGN_ADDENDUM 14 |
| E17 | Queue title moderation beyond sanitising | BL-8 | accepted | DESIGN_ADDENDUM 14 |
| E18 | Reputation weighting of flags | SEC-20 | deferred (v2) | FIX_PLAN |
| E19 | `ENV` defaults to `dev` | SEC-18 | accepted (prod fail-fast mitigates) | FIX_PLAN |
| E20 | Non-unique display names | BL-14 | accepted (attribution is `agent_id`) | FIX_PLAN |
| E21 | Stub key format `stub-<scenario>_<padding>`; lint narrowing (`console.<method>`, purity check ignores strings/comments) | - | accepted deviations | `coder-ui.md`, ORCH |

## F. Tooling / scope notes for the security phase

- `graphify-out/` is a snapshot built 2026-09-29 19:09 (before FX-5, FX-6 part 2, fixers, most UI work); use it for
  orientation only. A refresh (`/graphify update .`) is scheduled by the orchestrator after the gates.
- Test-suite security-flavoured tests that already exist and pass (written before the scope change): `tests/test_platform.py`
  (chunked body, headers, host allow-list, request id), `tests/test_rate_limit.py` (spoofed XFF through the real uvicorn
  config), `tests/test_ssrf_guard.py` (241), `tests/test_webhook_signing.py`, `tests/test_text_policy.py` (208),
  `tests/test_ui_static_lint.py` (64). They are regression tests, not proof of closure (see C1).
