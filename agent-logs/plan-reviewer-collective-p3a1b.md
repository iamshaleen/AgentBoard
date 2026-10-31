# P3a1b independent plan review

2026-10-31, Asia/Singapore. **REQUIRED REVISIONS R1–R2**, limited below.
Reviewed complete `docs/collective/PLAN_P3a1b_local_handoff.md`, SHA256
`a9cfedf7ea85c2b51184edee687ff118015f88d69ba4f0ac24303395c77938b2`.
Verified current HEAD `e189573c4b807b2b395a2684a79fe73007ad0c73`.
No helper coding or live action approved by this review of the unrevised plan.

## Authority and method

Separate Astra reviewer; invocation explicitly routed `model: gpt-6-astra` as
supplied by parent. Independent runtime attestation unavailable and nonblocking.
Parent also confirms planner invocation explicitly set `model: gpt-6.1-sol`.
Sole sequential reviewer, no children, outside CLI, paid calls or concurrent work.
Read current AGENTS.md; did not access CLAUDE.md. Applied installed gstack
`/plan-eng-review` functional scope, architecture, code-quality, tests, performance,
failure-mode and completion review. Applied Graphify read-only orientation.
Ponytail full principles constrain scope; this pass implements no helper or product.

Per explicit user restriction, global preamble/toolkit state, telemetry, upgrades,
saved reviews, task JSONL, dashboard and outside-agent phase were NOT run. Project
report only; their absence is not a persistence or approval blocker. No human
authorization question: local migration/restart, real workspace validation and
reviewed local commit are already authorized, subject to reviewed implementation.

Graph query ran before source searches, outside the repository:
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'migrations admin' --budget 1200`
at `/private/tmp/collective-continue-query-p1bhzgud`. Exit0; 253 nodes, bounded
output36. It located migrations/admin/app/db entrypoints; source reads verified
the relevant behavior. Repository graph header is2026-10-30/built833af335;
**graph stale**, source wins. No repo graph write. Memory registry quick lookup
returned no relevant P3a1b evidence; no memory-derived substantive claim used.

## Exact required revisions to planner

**R1 — routing metadata; high confidence; parent-raised correction.**
Plan Authority lines11–14 incorrectly say explicit Sol selection was unavailable.
Replace with: parent explicitly routed the planner to `gpt-6.1-sol`; independent
runtime attestation is unavailable and nonblocking; separate Astra plan review
remains required. Correct the corresponding opening attribution in
`agent-logs/planner-collective-p3a1b.md` as part of the planner's revision receipt.
Do not introduce a model-verification or permission gate. This reviewer does not
edit either artifact. Disposition: required factual correction, not new scope.

**R2 — remove new0008 runtime startup proof; high confidence; parent-confirmed scope.**
Step4 lines98–99 requires compatible0008 startup on the disposable restore. Remove
that startup requirement. Require exact restored0008 revision/schema/value equality
and bind historical proven0008 source/runtime provenance from the existing H
receipt; no new old-runtime operation is required. Current checkout has on-disk
head0009: its migrations.check_revision rejects a0008 DB and app startup checks
that revision. Starting it is not a valid0008 compatibility proof. Do not create
another checkout/runtime launcher or use old guards with relaxed source checks to
satisfy this sentence. Retain the separate concrete recovery review if an actual
restore ever becomes necessary; that is not an instruction to execute recovery
now. Disposition: required removal of unnecessary operational work, not an added
gate. The plan's other preservation/clone/live-start checks remain sufficient.

Re-hash the full revised plan and return it for bounded Astra re-review of these
changes. There are no additional required revisions or unresolved human choices.
No missing fact currently blocks revision: live process/config/session facts are
properly resolved during execution preflight, not guessed in this review.

## Architecture review

The one private adaptation is proportionate. Reuse existing migration, settings
launcher, ownership and backup functions; no new public module/service/boundary
calls for design-twice. No operations framework, public provider changes or app
readiness workaround is warranted. Source0009.upgrade creates exactly workspaces,
members and events with indexes; its downgrade is forward-only. It does not run
the older batch rebuild or reconstruct existing activity. Source app.readyz checks
the on-disk migration head on every request, supporting honest503 pre-migration.

The source/config/helper/review bindings, private data comparisons, quiescence,
WAL backup and separate clone proof protect the actual trust boundaries. Historical
PIDs are hints only. Step5 independently verifies current listener, lineage and
wrapper behavior; it explicitly distinguishes exec session48891 from a PID.
Step7 fresh-child-only cleanup avoids killing a reused or unproven process.
Steps9–10 correctly keep docs-only commit and runtime byte identity separate;
no restart is needed merely because documentation HEAD changes.

R2 is the only architecture/proof-scope correction. All other architecture findings:
none. Preserve the current no-automatic-restore/downgrade rule and factual partial
state reporting, including unknown state after migration interruption.

## Code quality and reuse review

Read selected existing G `handoff.py` implementations: snapshot/preserved,
copy_backup, migrate, head_shape, backup_and_prove, serve_owned and smoke. Their
backup API, WAL-visible comparisons, bounded copy deadline, calibrated owned child
startup and cookie-free HTTP contracts are reusable. G head_shape targets0008 and
contains historical activity assumptions, so the plan correctly replaces only
that boundary with strict additive0009 preservation. Existing backup_and_prove
already restores a distinct disposable file and checks snapshot equality; R2
returns the plan to this proven pattern. No generic SQL parser is justified.

Read H restart helper bindings and historical h-rollout-review.md: they bind2aa5
and0008, not current source. Fresh adaptation/review is necessary; relabeling the
old epoch is not. Plan step2's explicit source allowlist is appropriate; do not
expand it into whole-tree secret/config hashing. No shared-library extraction or
code savings claim is made. New helper line count is unknown until implementation;
copy/adapt only necessary functions and retain existing controls. R1 is the only
document-quality correction. No additional code-quality finding.

## Test and acceptance review

Python/pytest framework is present in pyproject.toml. Read approved P3a1 plan and
source/status approval sections in its reviewer log. SQLite, PG, synthetic browser
and wheel gates are retained reviewed evidence, not rerun or fresh live assurance.
Proposed focused helper self-checks cover WAL inclusion, loss/change detection,
exact new schema, failed clone, wrong/reused identities and owned-child cleanup.
Keep them local to the adaptation; no extra full-suite or generalized deployment
test harness. Remove only R2's new old-runtime startup assertion.

Read console_workspaces handlers and workspace_service.create: native POST returns
303 to detail, which renders name/brief/role; creation writes workspace, owner,
audit and transactional event. Step8 tests that actual flow with at most one
benign workspace and real human identity. No synthetic provider, impersonation,
cookie read or cross-user write is allowed. Auth/session availability remains
execution-time evidence; request human login only at the concrete ready app.
Synthetic isolation/race evidence need not be recreated in the real DB.

Failure map:

```text
approved plan -> reviewed adapted helper -> fresh ownership -> owned stop
  -> WAL backup -> clone0009 + restore0008 equality -> result review
  -> actual0009 preservation -> same-config startup -> unauthenticated smoke
  -> real human workspace create/list/detail -> reviewed docs commit
  -> unchanged-runtime postcommit binding -> separate P3a2 plan/review
```

Identity ambiguity stops before signaling. Backup/clone failure prevents live
upgrade and records downtime. Upgrade/start failure retains actual storage and
records stopped/unresolved state rather than silently restoring. Browser expiry
records HUMAN_PENDING; uncertain submission checks the unique marker before retry.
Postcommit drift records NOT_VERIFIED. These failures are visible, with proposed
checks/error handling; no silent unhandled critical gap found.

## Performance review

No new per-request path, N+1 query or cache is proposed. Full private snapshots and
backup/clone/restore consume memory, disk and quiesced downtime proportional to the
local DB size, which is unobserved here. Existing bounded backup/HTTP/start/stop
patterns and fail-closed resource handling are suitable. Do not claim timings or
build streaming comparison infrastructure without a concrete preflight limitation.
No additional performance revision required.

## Scope, completion and limitations

Sequential implementation, no parallelization opportunity. Future tasks remain
the plan's existing approved-helper, guarded handoff, actual-human verification,
result/status review and nine-path commit sequence. R1–R2 are planner-only changes
before that sequence. P3a2 gets its own later plan/review; no implementation here.
Public HTTPS/native-host acceptance, provider changes, credentials, broad cleanup,
graph refresh and repeated source suites are outside scope.

Only this reviewer log written. Protected graph stamp and five old Figma files
were hash-only checked and match the planner's recorded values. No private settings
or env was read/hashed, no old rows/secrets/cookies were read/output, and no DB,
process, HTTP, browser, config, source, helper, status or Git mutation performed.
Live ownership/readiness/storage/session facts remain unobserved; that is expected
for plan review, not a speculative blocker. Report read-back and plan-SHA check
are the only completion checks; no execution acceptance is claimed.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review | `/plan-eng-review` | Independent full functional review | 1 this invocation | ISSUES OPEN | R1 metadata; R2 unnecessary old startup |
| Outside Review | disabled by user | No children/outside CLI | 0 | NOT RUN | No external coverage claimed |
| CEO / Design / DX | not invoked | No new product/UI scope | 0 | NOT RUN | No approval claimed |

Global dashboard/toolkit persistence NOT RUN by user instruction; this report is
persisted only in the project reviewer log. Independent runtime attestation unavailable,
nonblocking; explicit requested Astra route supplied. Zero new human decisions,
zero additional critical gaps; two bounded planner revisions remain.

**VERDICT:** REQUIRED REVISIONS R1–R2 for full plan SHA256
`a9cfedf7ea85c2b51184edee687ff118015f88d69ba4f0ac24303395c77938b2`;
eng review approval awaits corrected full plan SHA. No live-action acceptance.
NO UNRESOLVED DECISIONS

## Bounded R1–R2 re-review — APPROVE

2026-10-31. Same original explicit `model: gpt-6-astra` reviewer route;
independent runtime attestation unavailable and nonblocking. Sole sequential
reviewer, no children. Applied already-loaded gstack `/plan-eng-review` bounded
recheck; prior full functional review remains applicable.

Verified revised full plan SHA256:
`b735b8000d9b27a2a9d418948cac036b077941461e72b52623aae16fa7d2aa36`.
Read the revised complete plan and planner log. Independently reversed exactly
R1's authority paragraph and R2's step4 sentence in memory; resulting bytes hash
to original reviewed SHA256
`a9cfedf7ea85c2b51184edee687ff118015f88d69ba4f0ac24303395c77938b2`.
This proves no other plan bytes changed; no reliance on the planner's assertion
alone. Planner opening attribution now correctly records explicit Sol routing,
with only independent runtime attestation unavailable; revision receipt agrees.

R1 CLOSED. R2 CLOSED: disposable0008 restore equality and existing H historical
source-bound runtime provenance replace the unnecessary new0008 startup. All
other preservation, ownership, helper/result review and execution boundaries are
unchanged. Zero remaining required revisions; no new independent gates or human
permission questions. This approves the full revised plan for its existing
implementation/execution sequence, not unperformed helper or live acceptance.

Only this log appended; prior review bytes preserved. No source/helper/status,
live/config/DB/process/browser, Git, graph or global toolkit operation. No renewed
orientation needed for these known paragraphs; prior graph remains stale, no
query or refresh. No suites rerun. Global dashboard/preamble/state/telemetry and
outside CLI NOT RUN as instructed; no global persistence blocker.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review | `/plan-eng-review` bounded recheck | Close exact R1–R2 | 1 full + 1 recheck | CLEAR | R1 and R2 closed; zero remaining |

**VERDICT: APPROVE** full plan SHA256
`b735b8000d9b27a2a9d418948cac036b077941461e72b52623aae16fa7d2aa36`.
Global dashboard NOT RUN. Live facts remain for the approved execution preflight;
no new implementation or runtime validation claimed.
NO UNRESOLVED DECISIONS
