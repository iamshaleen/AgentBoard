# P2A finished-work review

Verdict: **REQUIRED CHANGES**. Native review complete with concerns; no fixes applied.
Date: 2026-10-29. Reviewed uncommitted P2A against `docs/collective/PLAN_P2_supabase.md`
Revision 2, its separate Astra approval `agent-logs/plan-reviewer-collective-p2-r2.md`,
and `agent-logs/coder-collective-p2a.md`.

## Scope and provenance

- Requested role/model: separate Sol finished-work reviewer, `gpt-6.1-sol`. This runtime identifies
  itself only as a Codex/GPT-6 agent; independent model identity and a model-selecting delegation
  interface are unavailable. No claim that Sol selection was independently verified. No subagents,
  specialist army, parallel agent tasks or outside-model review were used.
- Read repository `AGENTS.md`; never read or modified `CLAUDE.md`. Applied installed gstack
  `/review`, its shared preamble/checklist and functional QA sections; `/qa-only` for report-only
  verification; Supabase skill security checklist. Native adversarial review substitutes for unavailable
  specialized delegation. Broad base-branch review, shared review registry/gate helpers, automatic
  fixes, routing injection, telemetry/learning-store writes were omitted under the requested scope
  and single-log boundary. No new branch, commit, push, PR or hosted change.
- Base for this review is the uncommitted P2A candidate at HEAD
  `eca425f0f4c701f1181017aeda66c3dc2e782b51`, not unrelated branch history against origin/main.
  Read the entire new auth/session/CSRF/rate/identity/model/migration implementation, full current
  app/config/logging code, all new P2A test files and changed fixture/config/app/logging/migration
  tests. Inspected P2A configuration example and current P2A documentation additions. P1 historical
  guard changes and unrelated graph/Figma work were excluded from substantive review.
- Candidate source/test hash (sorted path-to-SHA256 manifest):
  `252fcfae71f92426dbfd378866fdfeddb3f0595eaf03a9dee6f0abbf9306938f`.
  All snapshotted file bytes remained unchanged before report creation.
- Graphify skill read before source searches. Vocabulary expansion selected actual graph terms
  `collective auth session config logging login`; ran
  `"$(cat graphify-out/.graphify_python)" -m graphify query "collective auth session config logging login" --budget 1800`.
  Result: 349 nodes, truncated to 50, useful pointers to CollectiveSettings/app/db/logging/tests,
  but no Supabase vocabulary or new P2A implementation. Report dated 2026-10-29; manifest contains
  older seen timestamps. Snapshot is stale; source wins. Fell back to named source reads and scoped rg.
  No rebuild/update/save-result/reflect was run. **Boundary exception discovered afterward:** this
  installed CLI calls `_touch_query_stamp` even for query, writing `graphify-out/cache/last_query_stamp`.
  This unintended stamp side effect is disclosed rather than claiming zero graph writes. No attempt
  was made to restore unknown preexisting stamp bytes or modify any other graph artifact. Graph stale.
- Gstack startup reported update-check failure and no workflow lease. User advised to run
  `/gstack-upgrade`; review continued. No upgrade was attempted.

## Required changes

### F1 [P1 / CRITICAL, confidence 10/10] Upstream header logging leaks sensitive values

**Where:** `src/agents_collective/logging.py:29`, `_AUTH_HEADER`, `_REDACTION_RULES`,
`RedactingFilter.filter`, `JsonFormatter.format`; adapter `_transport_request` enables the real
HTTPX/HTTPcore path. Also `_SECRET_KEY` at line 49 and callback's `extra={"status_code": ...}`.

**Observed/expected:** `_AUTH_HEADER` matches `header: value` text, but actual HTTPcore DEBUG
records use `receive_response_headers.complete return_value=(..., [(b'Set-Cookie', b'...'), ...])`.
Two exact-replay probes through real HTTPX AsyncHTTPTransport/HTTPcore, with an in-process synthetic
network backend returning a 302, retained the synthetic upstream cookie and full Location path in
serialized configured JSON logs. Expected plan step 8: no header secrets or upstream redirect Locations
on failures. DEBUG is a supported configuration. This is a log-secrecy failure, not a claim that live
Supabase emitted a particular cookie. The network backend was synthetic; real HTTPcore formatting ran.

**Related diagnostic regression:** `_SECRET_KEY` contains unanchored `code`, so benign `status_code=400`
becomes `[REDACTED]`. Safe status diagnostics promised by step 9 disappear.

**Required remedy/test:** suppress sensitive HTTP transport header traces or redact their actual
representations, preserving safe status diagnostics. Test configured JSON output using the real
HTTPcore header/error path at DEBUG, plus INFO/app/uvicorn output. The added
`test_redacts_callback_exception_and_redirect_location_details` manually emits colon-formatted
text; it does not execute HTTPX redirect handling. Existing MockTransport cases bypass HTTPcore.
Sideways sweep checked formatted messages, structured extras, exception/stack formatting and
app callback logging; field-name redaction alone cannot protect secrets embedded in messages.

### F2 [P2 / CRITICAL, confidence 10/10] Retained Fernet keys cannot decrypt pending flows

**Where:** `src/agents_collective/auth/sessions.py:61-62::_fernet`,
`create_pending:139`, `consume_pending:171`.

Motivating code: `return Fernet(settings.secret_enc_key[0].encode())`.
Plan step 6 explicitly requires first key writes, all configured keys read. A fresh SQLite flow
created under `[old]`, then consumed under `[new, old]` with unchanged pepper, failed Unauthorized
in both probes. Its pending row was already consumed, preventing retry. This unnecessarily breaks
in-flight sign-ins during additive key rotation. Use all configured keys for reads while preserving
first-key encryption; add a service/route regression. Scoped search found no other P2A decrypt path.

### F3 [P2 / CRITICAL, confidence 10/10] Pending lifetime exceeds the approved security cap

**Where:** `src/agents_collective/config.py:88::CollectiveSettings.login_pending_ttl_seconds`,
`auth/sessions.py:142::create_pending`, `auth/login.py::start_google` cookie Max-Age.

Motivating code: `Field(default=300, ge=60, le=900)`. Plan step 6 caps pending flows at five minutes.
Both probes accepted 900 and persisted a 900-second expiry; the route also uses this value for the
binding cookie. Reject values above 300 and test 300/301 boundaries, persisted expiry and cookie age.
Default remains 300; finding concerns allowed configured behavior, not the default.

### F4 [P2 / INFORMATIONAL requirement gap, confidence 10/10] Strict upstream schema validation is incomplete

**Where:** `src/agents_collective/auth/supabase.py:98-114::exchange_code`,
`get_user:127-139`; `tests_collective/test_supabase_auth.py:165-178`.

`isinstance(expires_in, int)` accepts JSON `true`; `isinstance(data.get("user"), dict)` accepts `{}`.
The named valid-schema test explicitly uses an empty user object. Both probes accepted this malformed
exchange response, and get_user accepted `email_confirmed_at="not-a-date"` as confirmation. Expected
step 5 is strict token/user response schema validation. Reject wrong primitive types and malformed
required user/confirmation fields, with independently invalid negative cases and realistic valid fixtures.
Continue to authorize only from the authenticated `/user` lookup. **No authentication bypass is claimed:**
callback still performs that server lookup; empty exchange metadata is not currently used for authorization.

### F5 [P2 / INFORMATIONAL requirement gap, confidence 10/10] Required security regressions are absent or ineffective

**Where:** `tests_collective/test_sessions.py:86-104,120-140`,
`test_config.py:284-297`, `test_login.py`, `test_supabase_auth.py`, `test_migrations.py`.

- `test_session_rotation_expiry_and_logout_revoke` never expires a session or advances time.
  `test_pending_expiry_cap_cleanup_and_live_row_preservation` never expires a pending row.
  Add expiry-boundary refusals and disabled-after-issuance request checks with no forbidden durable effect.
- Hostile-env test creates `tmp_path/hostile.env` but never makes it a discoverable `.env.collective`
  or the settings default. It proves the factory ignores ambient variables, not automatic env-file
  isolation. Exercise ordinary settings construction with a hostile discoverable file and autouse
  isolation, retain explicit-file support, and test actual factory-then-pg_engine preservation.
- Pending cap is tested sequentially on shared in-memory SQLite only. No file-SQLite/Postgres
  concurrent admission-at-cap or consume-versus-cleanup/batch-limit test exists. Existing PG cases
  test consume-versus-consume, first identity creation and concurrent session issuance; these are useful
  but do not prove the distinct admission/cleanup contracts. Add competing operations with controlled
  order and durable row/cap/live-state assertions on both dialects, including cookie-less route bursts
  and real route 429/Retry-After.
- Missing explicit route cases include provider denial, missing/malformed/expired/wrong binding,
  foreign-browser callback injection, and verification failure preventing local user/session creation.
  Two cookie jars currently prove independent successful logins, not cross-browser callback rejection.
  Add restart/new-app CSRF reconstruction and rendered signed-in form coverage; repeated service calls
  in one process are not restart coverage. F1-F4 need their own regression cases.
- Audit preservation/downgrade/re-upgrade is SQLite-only and inserts the Audit row after upgrading to
  0002. Add preservation from a real 0001 database on both dialects and actual app startup refusal at
  0001; the existing startup test uses an empty database, and the downgrade test calls the guard directly.

These are acceptance-test deliverables explicitly required by plan steps 2/9, not a demand for broad
P1 retesting or an inference that every untested guard is broken. Overall coverage does not replace them.

## Native review conclusions without new findings

Fixed configured callback/issuer, mandatory server `/user` lookup, Google-only identity provider set,
anonymous/unconfirmed refusal, escaped display text, UUID mapping without email merging, hashed local
credentials, exact Origin CSRF, one-use pending consumption before network I/O, production cookie flags,
request body middleware and protected per-IP buckets are present. Existing tests exercise these partly.
No unsigned-JWT authorization or direct bearer-to-console fallback was found.

The singleton is acquired before per-row locks in normal admission/consume/session/revoke paths.
SQLite uses existing BEGIN IMMEDIATE; PostgreSQL uses SELECT FOR UPDATE. `resolve_user` omits the
planned savepoint, but all P2A identity writers share the singleton, so its serialized implementation
passes real SQLite/Postgres same-identity races without an orphan. Missing savepoint alone is not a
finding. Cleanup uses LIMIT 100 subqueries and expiration/revocation/consumption indexes; caps count
persistent rows conservatively. Concurrent pending-cap and cleanup invariants remain unproven by the suite.
No reusable-library extraction proposal was justified in this batch.

## Exploratory QA and verification results

Charter: inspect approved P2A auth security contracts and run existing acceptance without fixes.
Functional/API/CLI surfaces only; synthetic users/Auth transports; disposable SQLite files and owned
Postgres 17 container `collective-p2a-review-pg17-34176`, label `codex.owner=p2a-review-34176`,
bound only to `127.0.0.1:55434`. No hosted requests, credentials, real environment wiring or live login.
Native Python 3.13.5 and frozen existing dependencies. Probe capture limits 60 seconds (defect/replay)
and 180 seconds (four migration commands, each with 40-second subprocess timeout).
Captured probe spans total 1,963 ms; total session elapsed unmeasured.

| Check | Evidence / observed outcome |
|---|---|
| Final full SQLite + PG suite | `UV_CACHE_DIR=/private/tmp/collective-p2-uv COLLECTIVE_TEST_DATABASE_URL=postgresql+asyncpg://collective_test@127.0.0.1:55434/collective_test COVERAGE_FILE=/private/tmp/collective-p2a-review-34176/.coverage uv run --frozen pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q -p no:cacheprovider` exited 0: **270 passed, zero skips, 5.16s, 93.53% coverage**. Includes final production cookie addition. |
| Ruff | `uv run --frozen ruff check src/agents_collective tests_collective`: pass. |
| Format | `uv run --frozen ruff format --check src/agents_collective tests_collective`: pass, 53 files. |
| Mypy | `uv run --frozen mypy --cache-dir=/private/tmp/collective-p2a-review-34176/mypy src/agents_collective tests_collective`: pass, 53 source files. Static commands used the same UV_CACHE_DIR. |
| F1-F4 synthetic native probes | Captures 001/002: same defective observations twice; no product modification. Exact code/argv and output retained under evidence root below. |
| Fresh migration CLI | Capture 003: command-scoped COLLECTIVE_DATABASE_URL and `uv run --frozen python -m agents_collective.admin db-upgrade` / `db-check` on owned fresh SQLite and separate fresh PG DB: all four exit 0, head 0002. |
| Protected source invariant | Fresh `git diff --stat -- pyproject.toml uv.lock src/agentboard tests examples README.md` empty. Parent-reported `sh /private/tmp/p1-u2-production.sh` exit 0 accepted as supplied evidence; historical U2 body not re-reviewed or rerun. |

Probe evidence: [materialized evidence](/private/tmp/collective-p2a-review-34176/evidence.json),
[replay checkpoint 002](/private/tmp/collective-p2a-review-34176/exploration-002.json),
[migration checkpoint 003](/private/tmp/collective-p2a-review-34176/exploration-003.json).
Materialized functional verdict **fail**, no unclassified captures. No permanent tests were created.

Initial Docker access hit the sandbox boundary; authorized escalation started only the owned container.
After verification its ownership label was checked, that exact container removed, and exact-name inspect
confirmed `no such object`. No other containers were touched. Temporary evidence/coverage/fresh SQLite
remain at `/private/tmp/collective-p2a-review-34176`; per-test probe SQLite directories self-cleaned.

## Limits and disposition

**LIVE CALLBACK NOT VERIFIED.** `.env.collective` absent (existence check only); no local key installed,
live Google/Supabase flow, browser startup or hosted settings change. Parent's resolved official REST/
changelog evidence is attributed, not independently repeated. P2B arbitrary outbound/OAuth/MCP/bearer
work remains gated; no mounted bearer endpoint exists for an end-to-end cookie rejection probe in P2A.
Optional outside review, independent specialized security/concurrency review and browser visual audit
were not run. F5 names missing required tests separately from those optional limits.

Next step: **Sol fix-plan, separate Astra plan review, then implementation and fresh verification**.
This reviewer made no source/config/docs fixes. Only this repository log was intentionally authored;
the Graphify query-stamp side effect is disclosed above. Preserve all preexisting P1/Figma/graph changes.
Durable learning retained here only: this Graphify CLI's nominal read query writes a freshness stamp;
future strict-read-only use must disable that side effect or traverse a copied graph outside the repo.

## Sol planning handoff, 2026-10-29

At the user's explicit next-role instruction, drafted
`docs/collective/PLAN_P2A_review_fixes.md` using the gstack `/plan-eng-review` planning framework.
The numbered plan covers F1-F5, regression-before-repair, real HTTPcore bytes-header and formatted/
structured/exception logging, MultiFernet retained reads/first-key writes with expiry/replay preserved,
TTL <=300, compatibility-safe official REST validation, missing expiry/admission/cleanup/env-file/
restart/migration tests, final offline acceptance, evidence synchronization and the previously approved
ignored-env/owned-server/human callback sequence after clean review.

This is **planning only; separate Astra review/approval remains pending before fixes**. Requested role
is Sol; runtime model identity remains unverified and no model-selecting subagent interface is available.
No independent approval is claimed. Original REQUIRED CHANGES and 270-pass/zero-skip/93.53% evidence
remain unchanged; no code/test/config/progress/memory repair, new test run, live setup or other-agent
dispatch occurred. Only the new requested plan and this append-only handoff were authored. No
CLAUDE access or Graphify command/write was performed in this planning turn. Graph stale for new docs.
