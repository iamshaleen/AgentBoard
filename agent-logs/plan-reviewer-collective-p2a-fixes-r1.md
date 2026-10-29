# P2A repair plan review, round 1

Decision: **APPROVE** the technical content of the 14-task repair plan. No required plan changes found.

Target: `docs/collective/PLAN_P2A_review_fixes.md`, SHA256
`08e4e0267739fdc3c4303547119b2a72e569810f40ec6f2d87c85ff8a6da4e59`.
Review date: 2026-10-29. This review approves the proposed repairs and acceptance work; it does not close F1-F5 or certify completed implementation.

## Model, method and boundaries

Requested reviewer: GPT-6 Astra (`gpt-6-astra`), separate from the planner. The initial runtime did not expose independently verifiable model identity. On resumption, host instructions explicitly identify the current runtime as **GPT-6.1 Sol (`gpt-6.1-sol`)**. This log therefore records a technical approval, **not a verified Astra approval**. The mandatory Astra model gate cannot be represented as satisfied by this run. No subagents or other chats were invoked.

Applied installed gstack `/plan-eng-review` at `/Users/shaleen/.codex/skills/gstack-plan-eng-review/SKILL.md`, its shared preamble, Scope Challenge, Architecture, Code Quality, Tests, Performance, failure-mode and approval-readiness sections. Read the Supabase skill security checklist and gstack `/browse` research guidance. The explicit single-log boundary overrides startup/state helpers, telemetry, global review registry, auxiliary artifacts, plan edits, navigation prompts and outside-agent invocation. No claim of a completed shared gstack registry gate is made.

Read `AGENTS.md`; never accessed `CLAUDE.md`. Used known-file reads and scoped searches within the named files. Graphify was unnecessary for this bounded review: the plan and findings already identify owners and callers. The supplied snapshot is stale, and the installed query's stamp side effect was already documented. No Graphify command, stamp write, graph refresh or broad repository orientation was performed. Graph stale for this new review log.

Only this log was authored. No source, tests, configuration, plan, progress document, existing log, branch, commit, push, hosted setting or local credential was changed. No tests, server, database or container were started. Existing work was preserved.

## Evidence and scope challenge

Reviewed all 14 tasks against Revision 2 of `docs/collective/PLAN_P2_supabase.md`, F1-F5 in `agent-logs/reviewer-collective-p2a.md`, and the original r2 approval in `agent-logs/plan-reviewer-collective-p2-r2.md`.

Verified relevant current source and test contracts in:

- `src/agents_collective/logging.py`: shared handler/filter/formatter, secret-field matching, structured values and formatted exception/stack output.
- `src/agents_collective/auth/supabase.py`: exchange, authenticated user lookup, response bounds and transport errors.
- `src/agents_collective/auth/sessions.py`: encryption, atomic consumption, admission lock, cleanup, identity/session issuance, request resolution and revocation.
- `src/agents_collective/auth/login.py`: adapter callers, pending/session cookies, callback refusal, safe failure status, signed-in form, auth/me and logout.
- `src/agents_collective/config.py` and `app.py`: TTL/configuration, application ownership and startup/close behavior.
- `tests_collective/conftest.py`, `test_logging.py`, `test_supabase_auth.py`, `test_sessions.py`, `test_login.py`, `test_config.py` and `test_migrations.py`; scoped test/caller checks in `test_app_edge.py`, `test_csrf.py` and `test_rate_limit.py`.

This is existing-boundary repair, not a new service or architecture. Reuse of MultiFernet, token/CSRF helpers, the singleton lock and migration interfaces is appropriate [Layer 1]. No second architectural shape or shared-library extraction is warranted. The larger file count comes mainly from required regressions and evidence synchronization; reducing it would remove approved acceptance contracts. Scope accepted as-is. Sequential implementation, no parallelization opportunity under the user's directive.

The prior 270-pass, zero-skip, 93.53% result is historical evidence supplied by the finished-work reviewer. It was not rerun here and cannot establish post-repair acceptance. On resumption, all three primary input hashes matched the earlier reads:

| Input | SHA256 |
|---|---|
| Repair plan | `08e4e0267739fdc3c4303547119b2a72e569810f40ec6f2d87c85ff8a6da4e59` |
| P2 Revision 2 | `d0251272e82e89e541a0034008ea703d69b474a85205cfc33defc18a52bc5612` |
| F1-F5 review | `78b7a849eea8ac36d667784ff88266be74adeaadfffe829720aa6e5dbc89de29` |

## Architecture and security review

No required changes. Disposition: accept the existing remedies without adding policy or scope.

**F1, tasks 2-3:** the plan fixes the correct shared logging boundary. Actual HTTPcore response traces contain bytes-pair header representations that the current colon pattern misses. Handler-boundary suppression is a practical defensive measure; remaining structured, rendered, exception and stack sinks still receive redaction. The plan expressly covers complete Location values, duplicate/mixed-case headers, bytes, nested extras and unsafe rendered fragments, without evaluating arbitrary text. Capturing serialized configured output through actual HTTPcore, with a positive safe-status assertion, prevents a MockTransport or unformatted-caplog false pass. Narrowing secret-field matching must retain the existing token/code/CSRF secrecy tests, as task 2 requires.

**F2, task 4:** MultiFernet preserves first-key encryption and retained-key decryption at the only pending-verifier encryption/decryption seam. Current `consume_pending` commits consumption before decrypting and before the route exchanges a code. The plan explicitly retains that order, browser binding, expiry, replay refusal and failure consumption. Old-key success, new-key-only writes, removed/corrupt keys and restart/rotation route coverage make the intended change testable without resurrecting flows. Fernet key addition with unchanged pepper is distinct from pepper rotation; the proposed test correctly holds pepper fixed.

**F3, task 5:** the settings bound is the correct owner. Both persisted expiry and pending-cookie Max-Age already use the validated setting. Constructor, environment, persistence and cookie assertions cover the complete propagation path while retaining the 300-second default.

**F4, task 6:** strict validation is placed at the external REST boundary while authenticated GET `/user` remains authoritative. Rejecting boolean expiry, empty/malformed UUID metadata and invalid confirmation timestamps addresses the observed gaps. Type-checking identity providers before set membership avoids the current unhashable-provider failure path. Optional SDK/provider fields remain optional; extra fields and valid 2xx responses remain accepted. No decoded-token authorization or mutable metadata authorization is introduced.

The earlier public-source check found no contradiction requiring a plan amendment: the official [Auth OpenAPI](https://raw.githubusercontent.com/supabase/auth/master/openapi.yaml) describes integer expiry, UUID user IDs and date-time confirmation fields; the [user serializer](https://raw.githubusercontent.com/supabase/auth/master/internal/models/user.go) emits `is_anonymous` as a boolean and omits absent confirmation timestamps. These support the plan's existing explicit-false and confirmed-Google policy. The [PKCE implementation](https://raw.githubusercontent.com/supabase/auth/master/internal/api/token.go) binds code/verifier and returns the token response. OpenAPI alone does not establish that every property is mandatory. Task 6 correctly requires source/version evidence before validators are finalized and returns real compatibility conflicts for review.

Research limits: Aside was absent from PATH and the named local CLI location; public text research used the plan-eng-review web fallback. The markdown changelog fetch returned unsupported content type, so the [HTML changelog](https://supabase.com/changelog) was read. A guessed token-type source path returned 404 and was not used as evidence. Public master sources are mutable and do not attest the hosted project's deployed version. No live Auth request was made. Existing task 6's precise-version evidence gate remains implementation work.

## Code quality and exact files/callers

No required changes. Disposition: accept the named owner modules and existing test files.

Tasks 3-6 identify each product owner and task 8 permits narrow session-service repairs only if a regression proves a defect. The callback caller is included for safe diagnostic consistency. Configuration consumers, production-cookie tests, app-owned lifespans and the test network-denial fixture are accounted for. Tasks 10-11 name the fixture changes potentially needed for real isolation and disposable migration scenarios. No speculative schema migration or identity-upsert redesign is authorized.

Tasks 12-14 preserve the protected AgentBoard/U2 boundary, distinguish evidence synchronization from product repair, and keep live setup behind clean finished-work review. Task 1's example approval-log filename differs from this invocation's explicitly requested destination; **this log is the review receipt**, and the caller should link this exact path. No duplicate log or plan edit is needed in this review.

## Test review and failure modes

No required changes. Disposition: accept tasks 2-12 as proposed regression and acceptance requirements. Tests were reviewed statically, not executed.

```text
CODE PATH / REQUIRED PROOF                    USER FLOW / FAILURE OUTCOME
logging handler + formatter [PROPOSED]        DEBUG/INFO/error logs disclose no secrets
  actual HTTPcore + rendered exceptions      safe failure status remains observable
pending encryption/consume [PROPOSED]         [->E2E] key-ring restart: valid flow once
  old/new keys + expiry/replay                missing key/binding: generic refusal
settings TTL -> row + cookie [PROPOSED]       no pending lifetime above 300 seconds
exchange -> authenticated user [PROPOSED]     [->E2E] malformed upstream: no local login
  independent invalid fields + valid extras  compatible confirmed Google user accepted
session resolution + CSRF [PROPOSED]          [->E2E] restart/tabs/logout/disable/expiry
admission + cleanup [PROPOSED, BOTH DBs]       cap/429, bounded deletion, live rows survive
env isolation + real pg_engine [PROPOSED]     ordinary tests cannot consume live config
0001 -> head -> 0001 -> head [PROPOSED]       Audit survives; actual stale startup refuses
```

Legend: PROPOSED means required future proof, not passing coverage; ->E2E means integration through the relevant application/service boundaries. No LLM/eval scope exists.

The cases protect distinct failure modes, rather than duplicating test names: expiry at equality; disabled-after-issuance; retained-key failure remaining consumed; cross-browser code/verifier mismatch; safe serialized diagnostics; concurrent admission at cap; cleanup ordering and batch bounds; discoverable hostile configuration with a negative control; factory-before-Postgres fixture use; and Audit preservation starting at a genuine 0001 schema. Events/finite timeouts and real file SQLite/Postgres transactions avoid sleep-based or shared-connection race claims. The plan explicitly avoids lock-dependent barriers that deadlock the test itself.

Task 12 requires final-candidate static checks, >=90% coverage, zero skips with Postgres configured, fresh migration commands, exact current U2 and independent finished-work review. Later source/test edits invalidate affected evidence. Task 14 retains human credential entry and records LIVE CALLBACK NOT VERIFIED when appropriate. No missing test/error-handling combination introduces a silent new failure mode in the plan. Failure modes: **0 critical plan gaps flagged**. Existing implementation F1-F5 remain open until repaired and verified.

Tests made obsolete: none required; task 7 may split misleading broad names while retaining their assertions. Auxiliary QA/test-plan and task JSONL artifacts are not persisted under the single-log boundary; the reviewed tasks already contain the test file, input and acceptance requirements.

## Performance review

No required changes. Disposition: retain current bounds and locking.

The plan retains 64 KiB transport/body limits, deadlines, finite cleanup batches, indexed expiry paths, early limiting and remote calls outside admission transactions. MultiFernet read cost grows linearly with retained keys, appropriate for the existing operator-managed ring and bounded pending lifetime. Redaction must remain bounded and avoid pathological parsing/regex behavior. No throughput or benchmark claim is made. A singleton remains an intentional serialization point; this repair does not claim to remove it or add another cache/scheduler.

## Approval readiness, implementation tasks and limits

The requested review finds all F1-F5 remedies complete enough to implement. There are **zero new implementation tasks or required plan revisions** from this review. Execute the existing 14 tasks sequentially after the required reviewer-model gate is satisfied; preserve task 6's compatibility stop and tasks 12-14's finished-work/live gates. No new remedy or optional verification scope was silently added.

Outside Voice: omitted under the explicit single-task/no-subagent instruction. This is one native review, not cross-model agreement. Shared gstack registry, reality-check helper output, telemetry and readiness dashboard were not persisted or claimed. No new durable learning beyond the already documented Graphify stamp hazard was found.

NOT in scope: implementation, test authoring/execution, P2B, hosted OAuth settings, local credential setup, dependency or schema redesign, graph rebuild, unrelated P1/Figma work, branch/commit/push/deploy.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| plan-eng-review | P2A repair plan, 14 tasks | Correctness, exact owners/callers, security, regressions and practical acceptance | 1 native review, resumed | APPROVE technical plan | 0 required changes; F1-F5 mapped |
| Requested Astra role | Mandatory independent model gate | Prevent claiming the wrong reviewer model | No verified Astra run | NOT ATTESTED | Resumed runtime explicitly identifies as gpt-6.1-sol |

VERDICT: **APPROVE** technical plan. Mandatory Astra-model approval is not attested by this run. Implementation findings remain open; no finished-work or live-callback pass is claimed.

OUTSIDE COVERAGE / CROSS-MODEL: none. Requested Astra; resumed runtime Sol. Only the requested repository review log is persisted; shared gstack review state is not persisted.

**UNRESOLVED DECISIONS:**
- The caller must obtain the required Astra review or explicitly resolve the reviewer-model requirement before treating the mandatory Astra gate as satisfied.
