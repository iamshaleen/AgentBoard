# Independent P2B1 finished-work review

**VERDICT: APPROVE — P2B1 offline finished work; zero required changes.**

2026-10-30. Review complete. Parent requested gpt-6.1-sol;
actual runtime model independently UNVERIFIED. No model re-invocation or subagents.
Read AGENTS.md; never read CLAUDE.md. Base HEAD 127d2f794c8630d421e428bd3584292e8a91f441.
Scope: approved PLAN_P2B_auth.md Revision 2 steps 1-8, with step 8 live handoff
deferred to a separate verifier; exact Astra Amendment 1 receipt also read.

Applied installed gstack /review (including review/checklist.md) and /qa-only
(scope, exploratory and system-functional sections). User's sole-report write
restriction overrides auxiliary setup, telemetry, snapshots and report-copy writes.
No formal gstack capture receipts are claimed; actual native tool outputs are evidence.
No graph orientation needed: exact source/plan/test files supplied; graph unchanged,
graph stale after review log. No /cso expansion required.

## Charters (before probes)

1. Verify manifest/freshness and approved scope. Entrypoints: fixed final-handoff.json,
   final-source-tests.json, HEAD diff and named files. Expect no source/test drift;
   compare SHA256 before and after review. Risk: attributing prior acceptance to
   different inputs. Exit: identify every mismatch or establish unchanged inputs.
2. Native focused verification of service/HTTP/CLI/secrecy/limit/migration boundaries.
   Use existing pytest in installed project interpreter, no installs, no coverage or
   cache writes in repo; disable bytecode and pytest cache and unset inherited
   COLLECTIVE_* settings. Synthetic settings and per-test owned temporary SQLite,
   deny-all upstream Auth fixtures, no PG/live/private resources. Expect existing
   scoped regressions to pass, including token vectors and actual rollback/commit.
   Finite command timeout 120 seconds; stop at completion/failure, no full root/PG run.
3. Adversarial API/CLI error boundaries using actual invalid SQLite targets, not only
   mocked exceptions. In-memory fixtures or temporary owned directories only,
   explicit settings, deny-all Auth and ASGITransport; no real server startup.
   Expected: valid issuance/list/revocation effects; actual bad DB yields sanitized
   503/CLI exit2 with no SQL/marker/cause/context leakage. Also inspect field validation,
   HTML output, foreign no-op effects and rate-limit ordering. Native commands are
   passed inline; no production tests/files written. Timeout 60 seconds per command.
   Exit: confirm contracts or reproduce concrete defects; no autofixes.

Initial freshness: 66/66 source/test/lock entries and 42/42 final handoff entries match;
manifest digest 41cfadf9c386c2efd6041c44e504a0d88c9a503163fe05afd8ae25238fdb13e3.

## Scope and plan completion

Branch `claude/project-pivot-plan-2afb77`, HEAD unchanged at 127d2f7; implementation
and existing graph work remain dirty/uncommitted. Reviewed all 42 handoff paths:
complete new production modules, changed production hunks with surrounding callers,
all new tests, changed existing test hunks/fixtures, documentation/configuration and
coder evidence. Supplied prior P2A HEAD is the review base; no remote fetch or PR lookup.
Read both actual approval receipts; the plain Sol amendment log is not Astra approval.
No self-approval, plan redesign, optional feature or refactor requested.

| Approved item | Disposition and inspected implementation |
|---|---|
| 1 Schema/config/token bounds | DONE: ApiKey registration/model/0003; named unique constraints, nonnull checked expiry, owner FK cascade, three indexes; 30 default/90 maximum TTL, 30 retention, active cap and bounded rates. Existing 0001/0002 untouched. |
| 2 Shared lifecycle/admission/error boundary | DONE: auth/api_keys.py; common configured-project Google/canonical UUID/enabled owner/current allowlist checks across issue/list/revoke/verify; retention100/batch50; service input validation; committed output and atomic audit; narrow three-attempt prefix retry. |
| 3 CLI and cookie-only console | DONE: admin.py, api/console_keys.py, public login cookie helper and all callers; exact Origin/session CSRF, bounded strict JSON/forms, escaped metadata/native forms, one-time output, fixed redirects and owner-scoped no-op revoke. |
| 4 Bearer identity | DONE: auth/principal.py, api/account.py and mounts; one bounded header, duplicate/combined/wrong-kind denial, explicit Bearer challenge, fixed identity:read, query credential rejection and no cookie principal substitution. |
| 5 Secrecy/limits | DONE: logging.py, tokens.py, db.py, rate_limit.py, buckets.py and app composition; SQL exception-chain suppression, class-only service errors, hidden parameters, sensitive query/field aliases; separate login/API/console stores, pre-DB IP and post-verification UUID buckets. |
| 6 Tests/callers + Amendment1 | DONE: new lifecycle/console/principal/account tests; existing fixture, CLI, configuration, logging, DB, buckets, login, migration, edge and isolated import callers updated. test_errors.py has exactly the approved additional tuple, retaining exhaustive assertions. |
| 7 Offline verification/independent review | DONE for this snapshot: fresh focused native results below plus unchanged attributed full/static evidence; this is the independent finished-work review. |
| 8 Docs/status and live handoff | Documentation/status portion DONE and correctly pending review/handoff when authored. Real process ownership/backup/migration/restart intentionally NOT RUN here, per current user instruction; assigned to separate verifier after this approval. |

Scope Check: CLEAN within this approved batch. No undeclared product behavior found.
Steps 9-13/local authorization server/native OAuth/MCP/P3 remain unimplemented and
outside approval. Logout204/redirect-DEFERRED is preserved, not a finding.

## Review conclusions and contract coverage

- SQL/data/races: parameters remain bound; cleanup is an owner-filtered terminal union
  ordered by minimum terminal time/id, limited50, inside the successful mutation
  transaction. Count/cap rejection rolls cleanup back. No key-list/repeat/unknown/foreign
  revoke cleanup; no audit deletion. Admission -> owner -> key mutation lock order
  matches the existing singleton/SQLite BEGIN IMMEDIATE design. Verification adds no
  reverse admission/owner lock after updating key. Last-use predicates require still
  unrevoked/unexpired and old-enough timestamps; they cannot move timestamps backward.
  Fresh verification after completed revocation denies; already-verified work may finish.
- Integrity/secrets: only exact SQLite key_prefix failure or PG23505 with the named
  prefix constraint retries. Hash/FK/check/unknown failures fail closed. GeneratedToken
  and issuance result suppress repr; unchanged helper vectors retain hash/prefix and
  constant-time comparison behavior. Issued metadata/secret return only after the
  transaction context exits successfully; mutation and audit share its commit.
- Actual boundary checks: safe_credential_call catches work/commit/rollback/close errors
  and raises outside the except suite. CLI encloses engine construction/disposal;
  console encloses its session lookup. Fresh existing tests exercise actual transaction
  commit and SessionTransaction.rollback, not an unused AsyncSession.rollback patch.
  Independent actual bad-table/path probes below confirm adapters and formatter.
- HTTP/authority: management user comes only from verified cookie; service rechecks
  admission even after session lookup. Bearer service separately rejects expiry,
  revocation, disabled/deleted/missing/wrong-project/provider/noncanonical identity,
  changed allowlist and wrong pepper. Ordinary upstream JWTs/other credential kinds
  confer no authority. Unknown/foreign revoke remains empty204 (native form fixed303),
  with no foreign metadata/audit. JSON accepts no user/scope/permission/absolute-expiry
  override. Native forms use escaped output, CSP form-action self, same-origin policy
  and no-store; metadata has only six approved fields, no prefix/hash/plaintext.
- Limits/gates: preauth denial precedes DB/session access; only verified database UUIDs
  allocate per-key buckets. Protected unauthenticated churn cannot evict general
  authenticated read buckets or consume the separate login budget. Reviewed test edits
  manually for weakened gates: none found. Existing tests retain all assertions; new
  registry row restores completeness, not a waiver. No CI/threshold/dependency relaxation.
- Migration/boundary: 0003 is additive. Existing tests compare full P2A state including
  admission singleton through 0002->0003->0002->0003; real readiness/startup refuses0002
  and releases resources, then succeeds0003. Isolated -I subprocess now executes actual
  synthetic bearer verification before snapshot; deliberate import-leak negative control
  remains. No missing renamed-cookie or error-registry caller found in targeted search.

## Fresh native evidence

Installed interpreter `.venv/bin/python`: Python3.13.5, SQLAlchemy2.0.54,
FastAPI0.141.1, Starlette1.7.0, pytest9.1.1, official mcp2.3.0. No dependency sync.
Total session elapsed: unmeasured. No helper-generated QA receipts, checkpoint JSON,
browser score, enforced aggregate deadline or guarded-time total claimed. User's
single-log rule overrides auxiliary artifacts. Actual commands/results are retained
in this review's tool transcript and summarized here; no fabricated QA artifacts.

Focused command executed by a stdlib subprocess wrapper that removes every inherited
COLLECTIVE_* variable, sets PYTHONDONTWRITEBYTECODE=1 and enforces timeout120s:

```text
.venv/bin/python -B -m pytest -p no:cacheprovider -q tests_collective/test_api_keys.py tests_collective/test_console_keys.py tests_collective/test_principal.py tests_collective/test_account_api.py tests_collective/test_admin.py tests_collective/test_logging.py tests_collective/test_db.py tests_collective/test_buckets.py tests_collective/test_migrations.py tests_collective/test_app_edge.py tests_collective/test_boundary_subprocess.py tests_collective/test_tokens.py tests_collective/test_errors.py tests_collective/test_config.py tests_collective/test_login.py
339 passed, 46 skipped in 6.49s
NATIVE_FOCUSED_EXIT 0
```

All46 skips are PG fixture cases with COLLECTIVE_TEST_DATABASE_URL intentionally unset.
This is a selected15-file rerun, not the coder's334-test focused command or full suite.

Independent inline `.venv/bin/python -B -` native probe (tool returned exit0 in0.85s):
remove inherited COLLECTIVE_* before imports; TemporaryDirectory(prefix=
`p2b1-review-native-`), explicit `_env_file=None` synthetic hosted settings/pepper/Fernet,
SQLite review.db under that directory; migrate only that store, own app lifespan,
deny-all Supabase MockTransport, ASGITransport(base_url=http://localhost). Seed two
synthetic users/sessions through resolve_user/issue_session. No real listener/browser.

| Probe/input and expected contract | Actual observed result |
|---|---|
| POST /console/api/api-keys, valid owner cookie, Origin http://localhost, bound csrf_token, name containing quotes/HTML metacharacters; GET /v1/me with resulting bearer; inspect HTML/JSON listing |201,200/identity:read; six-field metadata/escaped HTML/no-store; secret absent from both listings; durable one key. |
| Independently invalid name values empty/whitespace/41chars/null/int; TTL null/true/false/0/-1/91/1.5/string30, with other fields/Origin/CSRF valid |13 field cases422; still exactly one key. |
| JSON bodies truncated `{`, duplicate expires_in_days with otherwise valid fields/CSRF,1500 nested arrays, invalid UTF8 |4 body cases422; no unexpected500, still exactly one key. |
| Revoke foreign UUID, unknown UUID and SQL-looking target `' OR 1=1 --`, valid CSRF; verify foreign bearer afterward |All204/empty; foreign bearer still verifies as foreign user. |
| Revoke own key then fresh bearer GET |204 then401; exactly one api_key.revoked audit. |
| Actually DROP TABLE ac_api_keys in isolated store; call list_api_keys |Fresh CredentialStoreUnavailable; __cause__ and __context__ both None. |
| Same actual missing table through console GET, console createPOST and valid foreign bearer GET |All503/credential_store_unavailable/no-store; no SQL/candidate in response. |
| Actually DROP TABLE ac_console_sessions, then console metadata GET |503, proving actual session-lookup DB boundary rather than test-name inference. |
| JsonFormatter on real driver-error records |OperationalError class present; candidate keys, SELECT text and key-hash SQL absent. |
| Actual -B -I module CLI create-api-key and revoke-api-key against owned nonexistent-parent SQLite path containing synthetic marker, explicit synthetic env, cwd=owned tempdir, timeout20s each |Both exit2; stdout exactly `credential operation failed (credential_store_unavailable)\n`; stderr exactly `credential_store_failed\n`; no marker/traceback. |

No failing observation, proposed fix, permanent test creation or replay-confirmed defect.
Native temporary directory cleaned by context manager; app lifespan/engines closed.
Pytest-owned temporary fixture artifacts may remain under its normal temp root; none
is a live/private store. No new listener/container/background work was started.

## Unchanged attributed acceptance and limits

Read the actual retained result logs under `/private/tmp/p2b1-tn_eaevz/`, not just
test names/coder summaries. These are coder-run acceptance on identical manifest
inputs, not this reviewer's fresh full-suite executions:

| Evidence | Retained result |
|---|---|
| sqlite-final.txt |497 passed/57 PG-only skips/95.29% coverage,13.62s |
| pg-final.txt |554 passed/zero skips/95.36% coverage,23.16s; full owned PG17 run includes SQLite/PG parameter cases |
| focused-final.txt |334 passed/46 PG-only skips,6.42s |
| root-baseline-escalated.txt |3755 passed/17 skips/5 warnings,271.46s; permission-capable root baseline, supersedes initial sandbox failures |
| lint-final.txt / format-final.txt / mypy-final.txt |All lint checks passed/287 files formatted/287 strict mypy files clean |
| cli_proof.py / cli-proof.json, coder/QA receipts |Attributed actual-process synthetic migration0002-check1 ->upgrade/check0003-0, issue/default+min, verify/revoke/deny |
| browser-final.txt and coder/QA receipts |Attributed natural synthetic native create201/list200/revoke303/empty console errors; actual bearer200 before and401 after; cleanup recorded |

This reviewer did not rerun full SQLite coverage, root, PostgreSQL, actual browser or
the coder's migration CLI proof. No changed inputs/new unresolved risk justified
repeating them; PostgreSQL container/browser resources were already cleaned. Race
tests cover concurrent final-state invariants, not exhaustive scheduler/interleaving
proof. Static lock/conditional-update review corroborates them. No new throughput,
production/provider acceptance or native chat-client compatibility claim.

Fresh read-only `GIT_OPTIONAL_LOCKS=0 bash /private/tmp/p2b1-tn_eaevz/U2_CHECK.sh`
returned exit0/stdout empty/stderr empty, retaining canonical9f1069e/d18b628/66aa0fe
checks and untracked guard. Scoped `git diff --check HEAD` returned exit0 with empty
stdout/stderr. Final SHA256 checks:66/66 source/test/lock and42/42 handoff paths match,
digest still41cfadf9c386c2efd6041c44e504a0d88c9a503163fe05afd8ae25238fdb13e3.
Review-start versus review-end inventory:142 pre-existing dirty/untracked paths,
zero added/removed/modified outside this reviewer log. This covers existing Figma,
graph, planner/review inputs and coder output; no private env/DB reads needed.

## Disposition and next boundary

**APPROVE. Required changes:0. Required offline checks blocked:0.** No code/test/doc
autofixes, branch/index/commit/push/PR changes, dependency/paid calls, live credential/
session/database reads, or real app migration/restart. Only this reviewer log written
as a persistent review artifact; graph stale, root graph untouched.

The separate verifier may now begin the already approved step8 handoff, first freshly
establishing process and database ownership, preserving the exclusive SQLite backup,
and stopping on unknown ownership/failure. This approval does not itself certify or
perform that handoff. P2 stays in progress; later OAuth/AS/MCP remains unimplemented.
