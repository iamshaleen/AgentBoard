# Independent finished-work re-review: P2A repairs

2026-10-29. Verdict: **APPROVE** the final P2A F1-F5 repairs. **No required changes.**
This is finished-work review of the identified offline candidate, not live callback
verification, phase-wide P2 completion, or permission to start P2B.

Requested model/role: **GPT-6.1 Sol (`gpt-6.1-sol`)**. Actual runtime identity is
**independently unverified**; the host identifies GPT-6 without an exact attested
model identifier. No subagents, external model calls or parallel agent tasks.

Read AGENTS.md, never CLAUDE.md. Applied installed gstack `/review` and `/qa-only`
for a report-only final-tree review. The user's explicit one-log-only/no-subagent
boundary overrides auto-fixes, external reviewer dispatch, startup/state/telemetry
helpers and additional repository reports. No shared gstack clearance is claimed.
Known files supplied by the user suffice: no Graphify orientation/query or write.
Graph stale for this log. Preserve preexisting P1/Figma/graph changes.

HEAD: `eca425f0f4c701f1181017aeda66c3dc2e782b51`, branch
`claude/project-pivot-plan-2afb77`; local origin default is main. This is a supplied
uncommitted P2A candidate review, not a request to refresh/push/review unrelated
branch work. All 53 current Collective Python source/test files match the accepted
manifest, including the full path set. Sorted path-to-SHA256 JSON fingerprint:
`7262fb7f5e82b2aa0bd87883fbf75bd4d4cb8d59595be38e7635359f3bf521d5`.
Evidence root: `/private/tmp/p2a-fixes-rereview-8mu7ykdv`; `before.json` fingerprints
existing tracked/nonignored files excluding forbidden/local env files. Local real
`.env.collective` absent (existence only).

## Charters

Functional/API/service/CLI surfaces only. Native frozen Python/pytest, SQLite files
and synthetic in-process Auth/HTTPcore; no listening app/server, live Google or
hosted request. Temporary test/evidence state is owned under /private/tmp. Finite
timeouts: 120 seconds per regression batch, 60 seconds per native/static probe.
Stop after original P2A contracts are proven or concretely blocked.

1. F1-F4: configured serialized logging must hide real HTTPcore/rendered headers and
   retain safe status; retained keys must read old pending flows while first key
   encrypts new flows; TTL above 300 must fail; independently malformed exchange/user
   fields must fail without weakening authenticated `/user` authority. Use original
   reviewer replay inputs with only TTL rejection handling adapted to the fixed
   contract, plus existing durable regressions. Exit: expected successes/refusals
   and persisted effects checked.
2. F5: inspect and run focused expiry/disable/restart/PKCE/cap/cleanup/env-file and
   SQLite migration/startup regressions. Assess deterministic event/transaction
   coordination and durable invariants. PostgreSQL full acceptance is attributed
   from the exact matching final snapshot; its owned container was already removed.
   Do not start another DB/server merely to duplicate unchanged accepted coverage.
3. Static/auth safety and status: read full final P2A product source, relevant tests,
   approved repair plan/r2 receipt, original findings and final documentation. Run
   appropriate static checks and reconcile acceptance artifacts/freshness. No code,
   test, config or docs fixes. Optional extra reviews and live callback remain unrun.

## F1-F5 disposition

| Finding | Disposition and independently checked evidence |
|---|---|
| F1 logging disclosure | **CLOSED.** `logging.py::RedactingFilter.filter` suppresses low-level HTTPcore traces at the handler; `redact` conservatively omits rendered sensitive header mappings/pairs; recursive structured handling covers bytes names and header pairs. The formatter also redacts exception/stack text. `status_code` exempts only integers 100-599, not arbitrary secret strings. Original real AsyncHTTPTransport/HTTPcore synthetic replay leaks neither cookie nor Location and retains status 400. Durable tests cover DEBUG/INFO, 302/502, formatted `%s`/`%r`, duplicate mixed-case bytes headers, structured extras, exception/stack text, uvicorn.access callback formatting and app transport failure. |
| F2 retained keys | **CLOSED.** `auth/sessions.py::_fernet` uses ordered MultiFernet: first-key encryption, all-key decryption. Original old-to-new retained-ring flow now returns the original verifier. Tests independently prove new ciphertext decrypts with new key and fails with old alone, replay refusal, removed-key/corrupt failure remaining consumed after key restoration, expiry/binding/replacement refusal and callback after app restart/key update. The consume transaction still commits before decrypt/network exchange. |
| F3 pending lifetime | **CLOSED.** `config.py::CollectiveSettings.login_pending_ttl_seconds` is 60..300, default 300. Original TTL-900 input now raises ValidationError; native replay persists a 300-second pending lifetime. Constructor/env/file tests cover allowed boundaries and 301/900 refusal; service tests freeze time and test before/at/after expiry. Route/helper tests check pending Max-Age and dev/prod cookie flags. |
| F4 response schema | **CLOSED.** `auth/supabase.py::exchange_code` requires nonempty bounded-response token strings, Bearer type, positive exact-int expiry and a UUID exchange-user id. `get_user` requires valid UUID, explicit nonanonymous status, real timezone-bearing RFC3339 confirmation and Google-only metadata/identities, using type-safe equality rather than hashing untrusted provider values. Original boolean-expiry/empty-user and malformed-confirmation probes now fail. Table cases break fields independently, alongside valid 200/201, opaque tokens, optional/null/extra fields and fractional/offset timestamps. Authorization still comes exclusively from authenticated GET /user. |
| F5 missing/ineffective regressions | **CLOSED.** Required regression bodies now perform actual expiry/disable checks, new-app restart/CSRF/form/tab/rotation checks, bound-code-to-PKCE foreign-browser and concurrent/replay refusals, real route 429/Retry-After and early-limiter no-provider/no-session effects, discoverable hostile `.env.collective` with negative control and child pytest autouse isolation, explicit-file support and factory-then-real-PG use. Admission/cleanup tests use separate file SQLite/PG stores, real transactions, events before contender lock acquisition and finite waits, with committed counts/refusals and live-row preservation. Migration tests insert Audit at actual 0001, preserve it across upgrade/downgrade/re-upgrade, check drift/seed/FK cascades, and enter real app lifespan at 0001 to prove refusal and HTTP-client/engine cleanup. SQLite/native cases passed here; PostgreSQL variants passed in attributed unchanged final acceptance. |

The original combined schema probe is supplemented by the independently malformed
field regressions; its combined refusal alone is not treated as proving each guard.
The replay's inherited `rotation_failure_consumed_flow` key now describes a successfully
consumed rotated flow; the explicit `retained_old_key_flow_succeeded=true` is its outcome.
The actual HTTPcore trace count is zero because of intended handler suppression, not
because MockTransport bypassed HTTPcore. The original network backend is retained.

## Final-tree source and auth-safety review

Read the complete final P2A product modules `auth/login.py`, `auth/sessions.py`,
`auth/supabase.py`, `models/auth.py`, `models/identity.py`, `security/csrf.py`,
`security/rate_limit.py`, migration 0002 and model registration, plus current config,
logging, changed app factory/lifespan integration and adjacent SQLite transaction/token
helpers. Reviewed the named regression bodies and fixture/migration changes against
`PLAN_P2A_review_fixes.md`, its independent r2 receipt and the original P2 Revision 2
contract. Applied gstack critical/informational checklists and the installed Supabase
skill's auth-security checklist. No new scope, optional enhancement or speculative
savepoint/schema redesign is requested.

Fixed configured-origin PKCE exchange and authenticated /user remain authoritative;
mutable user metadata is display-only, escaped on rendering. No email linking,
unsigned JWT authorization, direct browser bearer fallback, provider token persistence,
remote I/O under admission lock or redirect following was introduced. Singleton-before-row
ordering and SQLite BEGIN IMMEDIATE remain intact. Pending consumption, active-session
caps, local disabled/revoked/expiry checks and exact-Origin session-bound CSRF remain
enforced. The simultaneous-writer tests inspect final committed rows rather than only
task launch; cleanup tests prove four bounded batches of 100/100/100/5 and preservation
of live state. HTTPcore signature lint exceptions are local to protocol fakes. Fixture
network denial/root-DB guard and frozen dependency/coverage gates remain present.

Manual gate review of the scoped tests/fixtures found no unjustified relaxation.
Automated branch-wide gate scan/shared review binding and additional adversarial
subagents were not run under the explicit single-log/no-subagent boundary; this log
does not claim a registered gstack ship gate or whole-branch review. This is a fresh
native review of the supplied final P2A candidate, separate from implementation.

## Exploratory QA and verification results

Functional regression scope only, Python **3.13.5**, installed frozen uv/pytest,
synthetic Auth/HTTPcore and owned SQLite state. No browser visual score applies.
Configured command limits were 120 seconds for focused pytest and 60 seconds for each
other capture; all captures finished without timeout. Total session elapsed: unmeasured.
No product changes or permanent tests were authored by this reviewer.

| Check | Result / provenance |
|---|---|
| Focused regressions and adjacent tests | **216 passed, 18 deselected, zero skips, 2.12s**, exit 0. Nine selected files, PostgreSQL marks deliberately excluded. Capture 001. |
| Original native F1-F4 synthetic repro inputs | Exit 0; retained-key success true, cookie/Location leak false, malformed exchange/user acceptance false, TTL 900 rejected true, persisted TTL 300, numeric status 400. Capture 002. |
| Ruff / format / mypy | All exit 0: all checks passed, 53 files formatted, no issues in 53 source files. Capture 003. |
| Fresh SQLite migration CLI | `db-upgrade` then `db-check`, both exit 0, head 0002. Capture 003. |
| Exact current U2 / protected invariant | Extracted current production CI body equals accepted body; executed it with U2_BASE unset, exit 0. `git diff --exit-code --stat -- pyproject.toml uv.lock src/agentboard tests examples README.md` exit 0, empty output. Capture 003. |
| Final freshness | All 53 Python source/test paths and hashes equal accepted manifest; no preexisting repository file changed; only requested reviewer log added; real env absent. Capture 004. |
| Final full suite / PG migration | **Attributed**, not rerun: final 366 passed, zero skips, 94.71%, 8.21s; fresh PostgreSQL upgrade/check exit 0 at 0002. Accepted-source manifest matches current tree exactly. |

Focused command, executed with ambient COLLECTIVE_* removed, frozen existing dependencies,
PYTHONDONTWRITEBYTECODE=1 and owned UV_CACHE_DIR:

```sh
uv run --frozen pytest tests_collective/test_logging.py tests_collective/test_supabase_auth.py tests_collective/test_sessions.py tests_collective/test_login.py tests_collective/test_config.py tests_collective/test_migrations.py tests_collective/test_app_edge.py tests_collective/test_csrf.py tests_collective/test_rate_limit.py -m 'not postgres' -q -p no:cacheprovider --basetemp=/private/tmp/p2a-fixes-rereview-8mu7ykdv/pytest
```

Exact outer commands, argv, separate stdout/stderr and exit receipts are retained in
`.qa-evidence/001` through `004` under the evidence root. Capture 002 runs
`original-repros-adapted.py`: original synthetic replay inputs retained, TTL path adapted
to assert the fixed rejection rather than abort, explicit expected-contract assertions
added. Capture 003 runs `static-migration.py`: frozen Ruff check/format, mypy with owned
cache, command-scoped fresh SQLite admin commands and current U2/invariant. Capture 004
runs `freshness.py`. Scripts and receipts retain the exact invocations for reproduction.

- [Native materialized QA evidence](/private/tmp/p2a-fixes-rereview-8mu7ykdv/evidence.json), verdict **pass**, no open captures.
- [Checkpoint 002](/private/tmp/p2a-fixes-rereview-8mu7ykdv/exploration-002.json): focused regressions to original repro inputs.
- [Checkpoint 003](/private/tmp/p2a-fixes-rereview-8mu7ykdv/exploration-003.json): original repro outcomes to static/CLI verification.
- [Checkpoint 004](/private/tmp/p2a-fixes-rereview-8mu7ykdv/exploration-004.json): static/CLI results to final freshness.
- [Attributed final full suite](/private/tmp/collective-p2a-fixes/full-final.txt).
- [Attributed static/SQLite/PG/U2 acceptance](/private/tmp/collective-p2a-fixes/acceptance-final.txt).
- [Accepted source manifest](/private/tmp/collective-p2a-fixes/accepted-source.json).
- [Attributed final QA evidence](/private/tmp/collective-p2a-fixes/final-qa/evidence.json).

The evidence materializer initially rejected annotation `command` arrays because it
requires strings; corrected report metadata to shell-quoted display strings and
materialization succeeded. No test/product failure or probe rerun resulted.

## Documentation accuracy, limits and handoff

Final active status in repair plan, P2 plan, main Revision 12 header/progress row,
PROGRESS, WORKING_MEMORY and Collective README accurately records repairs/offline
acceptance, pending independent review and **LIVE CALLBACK NOT VERIFIED**, with P2B
gated. The current independent verdict is supplied by this new log; status documents
were deliberately not edited here. Earlier 269/270/P1 figures remain historical;
Revision 12 explicitly supersedes earlier planning status. README correctly describes
300-second pending maximum, ordered retained key ring and local-only logout/revocation
boundary. No live auth or phase-wide completion is implied.

No new PostgreSQL fixture/container was started: its previous owned container was
removed, and the unchanged final-suite manifest/evidence is sufficient attributed
coverage per the user's direction. No broad full-suite rerun, independent PG repro,
external/model-specialist security review, browser visual audit or live Google/Supabase
callback was performed. External REST/schema compatibility research is attributed to
the coder's recorded pinned official Auth source/serializer evidence, not independently
re-fetched here. These limits do not reopen original F1-F5 or add requirements.

No app server, real env/key, hosted configuration, branch, commit, push, PR or graph
write. Temporary owned evidence/SQLite/pytest/cache files remain under the evidence
root; original repro fixture directories self-cleaned. All preexisting repository
bytes were preserved. Only this requested log was intentionally added.

**Final disposition: APPROVE. F1-F5 CLOSED; zero required findings.** Parent may consume
this finished-work verdict for its separately authorized next handoff. Live callback
remains unverified; this reviewer did not perform task 14 or open P2B.
