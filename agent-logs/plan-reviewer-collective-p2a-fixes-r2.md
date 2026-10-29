# Independent review: P2A finished-work review fixes, round 2

Verdict: **APPROVE**. No required plan changes found. This approves the proposed
F1-F5 repair and verification plan, not the current implementation or completed P2A.

Date: 2026-10-29. Target: `docs/collective/PLAN_P2A_review_fixes.md`.
Reviewed target SHA256:
`08e4e0267739fdc3c4303547119b2a72e569810f40ec6f2d87c85ff8a6da4e59`.
Repository HEAD: `eca425f0f4c701f1181017aeda66c3dc2e782b51`; the target and P2A
implementation are uncommitted, so HEAD alone does not identify this review's inputs.

## Dispatch model provenance and independence

- Explicit dispatch model: **`gpt-6-astra`**, from the current instruction:
  "You are explicitly dispatched with model gpt-6-astra for independent plan review".
- Actual runtime model: **independently unverified**. Available host/developer context
  identifies Codex based on GPT-6, but exposes no exact runtime model identifier or
  independently inspectable dispatch receipt. No explicit different runtime model was
  reported. I do not infer Astra execution from the requested role, nor Sol execution
  from earlier reviewer prose. This log is not runtime-model attestation.
- This is a fresh substantive review. I did not read or reuse the prior repair-plan
  review in `agent-logs/plan-reviewer-collective-p2a-fixes-r1.md` as evidence or approval.
  The original P2 Revision 2 approval was read only to check inherited scope/contracts.
- No subagents, other-chat messages, external model calls or parallel agent tasks.
  The requested output path supersedes task 1's proposed review-log filename; no copy
  is written at that older filename. The parent should link this actual artifact.

## Method, evidence and boundaries

Read `AGENTS.md`, the complete repair plan, F1-F5 in
`agent-logs/reviewer-collective-p2a.md`, the original
`docs/collective/PLAN_P2_supabase.md` Revision 2 and its original r2 approval log.
Applied installed gstack `/plan-eng-review`, including its shared preamble, scope,
architecture, code quality, regression/test, performance, approval and report sections.
Also read and applied the Supabase skill's relevant auth security checklist.

Verified named interfaces against current `src/agents_collective/logging.py`,
`auth/supabase.py`, `auth/sessions.py`, `auth/login.py`, relevant config declarations
and `app.py::_lifespan`. Inspected existing fixture isolation, file/PG engines,
session tests, hostile-file test, migration preservation test and startup-refusal
test. Scoped searches in the named tests established their current coverage targets.
This was static plan/source/test inspection; no tests, probes, hosted requests or
current official REST research were executed. Prior 270-pass/zero-skip/93.53% results
are attributed historical evidence, not results of this review or post-fix acceptance.

Known files sufficed; no Graphify query was run. The stale snapshot and documented
query-stamp side effect make named source reads appropriate within the no-write rule.
Graph stale for this new log. Never read or modified `CLAUDE.md`.

The explicit one-log-only/no-subagents instruction overrides skill startup side
effects, auxiliary artifacts, copied-plan output, registry/telemetry/learning writes,
outside-review dispatch and navigation prompts. No shared gstack saved-review gate
or dashboard clearance is claimed. Only this requested review artifact is persisted.
No code, plan, configuration, other documentation, graph, branch, commit or push changes.

## Scope and architecture review

Scope accepted as-is. The four direct repair owners are logging, pending encryption,
TTL configuration and Auth response validation. Conditional session/fixture changes
are limited to demonstrated regressions. Additional files are tests and evidence/setup
documentation already required by P2A; no new service, package, public API or schema
redesign is introduced. Design-twice adds no value for these existing-boundary repairs.

The plan preserves fixed-origin hosted Auth, authenticated `/user` authority, UUID
mapping without email merging, local opaque sessions, reconstructible CSRF and separate
browser/bearer credentials. Single-use pending consumption remains committed before
remote exchange. Singleton-before-row locking and no remote I/O under admission lock
remain explicit. P2B, OAuth server/DCR, arbitrary outbound work, P4, Figma, shared
AgentBoard code/dependencies and historical P1/U2 changes remain excluded.

## F1-F5 remedy assessment

1. **F1, logging: adequate.** Task 3 targets the real owning filter/formatter boundary
   and all existing output paths, not just the colon regex. It covers bytes header
   pairs, maps, nested extras, formatted `%s`/`%r`, exceptions/stack text and complete
   Location values. Conservative suppression when complex text cannot be safely
   delimited avoids a fragile parser or executable deserialization. Real HTTPcore
   formatting through a synthetic network backend tests the path MockTransport misses.
   Configured serialized DEBUG/INFO and app/uvicorn output assertions make leaks
   observable. The narrowly typed safe-status distinction must preserve status 400
   without exempting arbitrary secret-bearing `code` fields. This is already explicit
   in the plan; no new logging policy or dependency is needed.

2. **F2, key ring: adequate.** `_fernet` currently selects only index zero, and both
   pending creation and consumption call it. MultiFernet is the appropriate existing
   dependency primitive for first-key writes and retained-key reads. Task 4 checks
   old-to-new additive rotation with unchanged pepper, new-key encryption, unavailable
   keys/corruption, expiry/binding/refusal, restart and replay. The existing consume
   transaction commits before decrypt; preserving that order and proving failed
   decrypt stays consumed prevents an accidental recovery/replay loophole.

3. **F3, TTL: adequate.** Config currently permits 900 seconds; both persistence and
   cookie Max-Age read the validated setting. Changing the upper bound to 300 while
   preserving default/lower bound repairs the contract at its owner. Constructor,
   explicit env/file, persisted duration and dev/prod cookie assertions cover callers.

4. **F4, schema: adequate with the plan's existing compatibility gate retained.**
   Boolean expiry, empty exchange user and non-date confirmation are directly visible
   in current code. Task 6 specifies independent malformed-field tests, valid UUID,
   non-boolean positive integer expiry, RFC3339 timestamps, type-safe provider checks
   and generic failure. It keeps access tokens opaque and `/user` authoritative;
   optional display metadata cannot authorize. It preserves valid 2xx/extra/optional
   fields and does not require SDK-only properties. Official REST/OpenAPI/serializer
   verification with recorded source/version is required before finalizing validators;
   a contradiction returns for narrow revised planning/review. This review does not
   independently certify those external contracts or waive that step.

5. **F5, ineffective/missing regressions: adequate.** Tasks 7-11 cover every reported
   gap: real expiry boundaries and disabled-after-issuance refusal; second-app CSRF
   and rendered form; real `.env.collective` discovery with a negative control;
   actual factory-before-pg_engine execution; file-SQLite/PG cap admissions and cleanup
   interleavings/batch limits; cookie-less bursts and route limiter ordering; provider,
   binding, PKCE and verification failures; and Audit insertion at 0001 before the
   upgrade/downgrade/re-upgrade cycle on both dialects. Current pg_engine does not
   isolate schemas, so task 11's owned per-scenario isolation is necessary and correctly
   stated. Startup-at-0001 tests can exercise the existing real lifespan and its finally
   cleanup. No unsupported inference that every uncovered guard is broken is needed.

## Code quality, blast radius and test review

Reuse is appropriate: existing token/CSRF helpers, UTCDateTime, admission services,
rate store, migration entry points and cryptography. Private validators stay at the
Auth boundary; header handling stays at the logging boundary. No justified cross-package
extraction or new dependency. The logging changes have the widest local blast radius,
so existing logger behavior, callback secrecy and safe diagnostics must remain in the
adjacent regression run, as tasks 2/3/12 require.

Coverage map, all proposed rather than executed in this review:

```text
HTTPcore header/error -> configured serialized logs -> no secrets + safe status [F1]
pending create -> first-key encrypt -> persisted TTL + cookie <=300             [F2,F3]
callback -> atomic consume -> retained-key decrypt -> exchange -> /user
         -> local user/session only after successful verification               [F2,F4,F5]
browser restart/tabs -> /auth/me + rendered logout -> same CSRF; rotate/revoke   [F5]
file SQLite + PG -> competing admissions/cleanup -> durable caps/live rows      [F5]
ordinary test startup -> hostile env/file ignored; explicit file still usable  [F5]
owned DB at 0001 -> audit survives migration cycle; app startup refused         [F5]
```

The integration tests are warranted because mocks alone hide transport formatting,
database locking, fixture ordering and browser-cookie binding. The two-cookie-jar
provider fake must bind code to verifier; task 9 explicitly prevents false positive
injection coverage. Deterministic clocks/events, finite timeouts and no lock-dependent
barrier prevent flaky race proofs. F1-F4 need actual expected-contract red assertions;
F5 guards may already pass. Tasks 2/12 correctly distinguish these cases.

No tests need retirement beyond splitting misleading broad names into focused cases.
No LLM/eval scope. Full final-candidate lint/format/types, >=90% Collective coverage,
zero PG skips, fresh migration CLI checks, exact current U2 and protected-file invariant
are explicit. The original numbers cannot close any finding. A separate finished-work
review follows repairs; newly exposed defects return through the stated plan/review loop.

## Performance and failure handling

No new unbounded remote work, retries, scheduler or cache. Preserve 64 KiB caps,
timeouts, bounded redaction depth, cleanup batches and indexes. MultiFernet reads
scale with retained key count; the plan adds no unbounded automatic key accumulation.
Admission remains intentionally serialized for P2A. Race tests establish invariants,
not throughput; no benchmark or scalability claim is made.

Failure modes are covered in the proposed acceptance: unsafe logs are suppressed,
missing keys/corrupt flows fail closed without resurrection, excessive TTL is rejected,
malformed upstream data fails before local identity/session creation, and cap pressure
returns 429/Retry-After. No unaddressed critical plan gap found. Live readiness remains
an explicit separate gate, never implied by synthetic transport or offline tests.

## Disposition and handoff

Implement tasks 2-11 sequentially from this exact approved plan, retaining task 6's
external-contract check. Task 12 supplies final offline proof and independent review;
tasks 13/14 synchronize evidence and perform the previously authorized local/human
handoff only in their stated order. This log supplies no new authorization for hosted
changes, credential entry, branch/commit/push or deployment.

Required revisions: **none**. Implementation/test evidence and live callback are still
pending work, not unresolved plan-design choices. Model provenance remains limited as
stated above; the parent must not describe it as independently attested Astra execution.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Independent plan-eng-review | Explicit fresh Astra dispatch for repair-plan review | Check F1-F5 against original P2A and current named interfaces | 1 fresh pass | APPROVE; shared registry not persisted | 5 remedy groups adequately planned; 0 required revisions |

OUTSIDE COVERAGE: No additional reviewer invoked, per no-subagents scope. Prior repair
review was not reused. Exact requested dispatch model is gpt-6-astra; actual runtime
model independently unverified. Cross-model agreement is not claimed.

VERDICT: APPROVE the identified repair-plan content. Current implementation remains
subject to F1-F5 repair, final acceptance and independent finished-work review.

NO UNRESOLVED DECISIONS
