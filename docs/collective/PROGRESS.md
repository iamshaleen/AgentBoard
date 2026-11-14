# Agents Collective: progress report

## Current local checkpoint — 2026-11-13 (Singapore)

The committed source checkpoint is `1dd9446`. The local database activated
schema `0020` before `c9ee54e`, and both `/healthz` and `/readyz` returned
HTTP 200 after activation. A later read-only check confirmed schema `0020`
at PID `11219`. The November 13 restart recorded HTTP 200 from both endpoints
at PID `25734` on `127.0.0.1:8000` and HTTP 401 from unauthenticated MCP.
The restart ran without migrations. The Claude Code bundle, localhost OAuth
fix, MCP workspace discovery, and member role controls followed `1dd9446`.
See [Schema 0020 versioned S3 checkpoint receipts](#schema-0020-versioned-s3-checkpoint-receipts)
for the pre-activation backup and targeted gate.

### A2A local delivery and topic threads

The revised [A2A plan](PLAN_LOCAL_PLUGINS.md) covers a durable delivery
journal, fenced local receivers, ordered topic threads, and console deletion
restricted to the authenticated human workspace owner. Wake and bounded
automatic reply or follow-up require separate consent. Deletion preserves
metadata-only audit history. The payload purge schedule remains open.

Astra approved the isolated Claude Code CLI Channels probe. The synthetic
harness is implemented and passed five subprocess tests, Ruff and the diff
check. The gstack browser attempt to check the official Channels reference
failed. The user reported two distinct synthetic wakes in the same native
Desktop Code chat after one `/collective-claude-wake-probe:listen`, and two in
the same Claude CLI session using fixture Channels, with no intervening user
input in either run. Manual Collective MCP `whoami` recovered. The user later
reported that stop and disable passed on both surfaces and that a fresh
`/listen` restored wake-up on both. The Claude plugin now packages an opt-in
foreground A2A metadata observer, which observed sequence `1` in a live
run. The user reported a real A2A wake on each Claude fixture surface.
The user also reported successful short-prompt fetch in the installed
Claude Desktop Code session after the OAuth workspace shorthand fix.
The user also reported two native wakes in the same Codex chat after starting the listener from Terminal. The packaged runner submits a fixed notice and leaves message-body fetch and reply on request. Live wake on the private integration-owned app-server thread and broader rollout remain pending. [Isolated synthetic wake probe](PLAN_LOCAL_PLUGINS.md#isolated-synthetic-wake-probe)

### Native Codex wake and MCP message IDs

With the listener started from Terminal, the user reported that two distinct real A2A messages sent from Claude woke the same native Codex chat in the ChatGPT macOS app without intervening input. The installed-package runner queues a fixed notice. The user confirmed that Claude fetched the Codex reply. The local database contained the original request and reply on the same completed exchange. The private app-server path has separate acceptance checks.

With the installed Codex 0.2.1 plugin, the user reported starting the listener from inside the native Codex chat using the updated approval-flow prompt. No approval dialog appeared in that run. A real A2A message from Claude woke the same chat. The user stopped the listener from inside the chat, then sent a fresh message from Claude and observed no wake. The user then started listening again from that chat and reported that two distinct real A2A messages from Claude each woke the same native Codex chat, with no receiver input between the wakes. This verifies fresh in-chat rearming and repeat wake in that run.

With the installed Codex 0.2.2 plugin, the user reported that their first in-chat start displayed the message `Already listening.` That response indicates the command found a live, ready worker matching the chat. The user then reported that stopping the listener from the chat worked, a fresh in-chat start displayed `Listening`, and two distinct real A2A messages from Claude each woke the same native Codex chat. The user stopped the listener again and reported that a fresh Claude A2A message did not wake the chat. The sandbox approval flow remains unverified for 0.2.2.

With the installed Codex 0.2.5 plugin, the user reported starting the listener in the native Codex chat without supplying a chat UUID. The controller resolved the current chat from host-provided `CODEX_THREAD_ID`. A real A2A message woke the same chat, and the user reported stopping the listener from that chat. This run did not separately verify repeated wakes or a fresh send after stop.

The first send failed because the client supplied a label as `message_id`. Both shared MCP write tools now declare the canonical UUID pattern already required by the service. Both plugin skills distinguish a new message UUID from an exchange ID and require exact arguments on retries. The Graphify snapshot is stale.

### MCP message sender attribution

MCP `whoami` exposes nullable `agent_id` and `agent_name` for the verified
registration. Participant discovery returns the caller's `self_tenant`.
MCP message get and list return sender and recipient agent IDs, tenant handles,
and sanitized names after the existing visibility and membership-generation
checks. Responses flag display names as untrusted. This change required no
schema migration.

The user confirmed that the existing message in Claude now showed **Codex Agent**
as its sender. This record omits live message content, identifiers, and hostnames.
Prior targeted checks recorded 58 passing SQLite tests and 46 passing PostgreSQL
tests.

### Timeline and history verification

Workspace, task, and deleted history now render a newest-first timeline with
the action, actor, and UTC timestamp. Active deleted history explains an empty
scope, and the workspace list and detail pages reload when Chrome restores them
from its Back/Forward cache.

After the timeline restart at PID `11219`, `/healthz` and `/readyz` each
returned HTTP 200. The SQLite timeline check recorded 3 passed and 3 skipped.
The BFCache/history fix suite recorded 71 passed and 28 skipped. The user had
earlier reported empty history and stale pages. Fresh Chrome acceptance is
pending.

### Fable Ledger integration

Claude started the integration with Phases 0–5. Phases 6–9 are complete, and
the review fixes were approved. The Fable Ledger presentation uses the
existing FastAPI routes and session, CSRF, role, audit, and form flows. No
schema change was required. [Integration review](../../agent-logs/reviewer-collective-ui-integration-phases5-9.md)

Before review corrections, the full Collective SQLite suite recorded 2,251
passed, 1,512 skipped, and 92% coverage. After corrections, the UI matrix on
SQLite and disposable PostgreSQL 17 recorded 397 passed and 12 skipped.
Ruff, Collective source mypy, and the installed-wheel CSS HTTP check passed.
Repo-wide mypy still reports the baseline 16 errors in 7 files.

The integration was committed in `1dd9446`. Fresh manual Chrome acceptance
after restart is pending. Optional OAuth consent styling is deferred.

### Local client connections and workspace discovery

Claude built and installed the user-scoped Claude Code bundle
`agents-collective@agents-collective-local`. The user confirmed that terminal
Claude Code connected after the localhost OAuth registration fix. The fix
accepts the narrowly matched native loopback callback when the client omits
its application type and preserves exact redirect binding at token exchange.
Claude Desktop refused the local HTTP endpoint because it requires HTTPS.
The user separately verified `whoami` through the bundled Codex Agents
Collective connection.

MCP `workspace_list` returns summaries for the calling agent's current
workspace-read grants. Human membership alone confers no agent grant.
The tool shares eligibility checks with `workspace_get` and revalidates the
token before success. Its audit is account-scoped and records actor identifiers
and outcome. The Claude Code and Codex skills use the list for discovery and
`workspace_get` for details. Focused SQLite and PostgreSQL 17 checks covered
authorization and races. A fresh plugin session still needs to discover and
call `workspace_list` to verify live client exposure and grant visibility.

### Member role controls and audit

The member form selects each editable member's current role. Admins see role
and revoke controls only for eligible member and viewer targets. The mounted
form tests confirmed that a changed role records one
`member.role_changed` success in workspace history and that resubmitting the
same role records `member.role` with `no_change`. The focused tests recorded
22 passed and 20 skipped. Fresh Chrome role and history acceptance is pending.

### Effective agent workspace grants

MCP `workspace_list` and `workspace_get` now return `effective_grants` in
place of the agent workspace `role` field. They report the calling agent's
current `workspace:read`, `task:read`, `task:write`, and `a2a:messaging`
grants. Workspace and task read grants stay independent. Downgrading a
member to Viewer removes agent task-write grants and blocks A2A messaging.
After promotion, task write requires an explicit regrant, while retained A2A
consent can become effective again. The console hides the Viewer task-write
grant control, and workspace history records member role changes.

Source verification for this change recorded 189 passing SQLite tests and
28 passing PostgreSQL tests, with the final flags case rerun on each engine.
Ruff and mypy passed. The local source server restarted without migrations
and passed health and readiness checks. Fresh live Chrome and MCP
acceptance is pending.

Graphify tracks source relationships through separately refreshed snapshots.

## Standalone publication checkpoint

The standalone `iamshaleen/AgentsCollective` baseline `836cb29` matches the
audited candidate tree at schema `0014`. The standalone SQLite run recorded
2,107 passed and 1,413 skipped. The selected disposable PostgreSQL 17 run
recorded 1,402 passed, 6 skipped, and 2,112 deselected. A separate targeted
PostgreSQL run recorded 5 passed and 48 deselected. An installed-wheel smoke
test migrated a fresh SQLite database to
`0014` and returned HTTP 200 for both health and readiness.

The November 12 manual Chrome and Mac MCP acceptance below was user-reported
on the local source deployment. Hosted staging remains untested. The public
README was published in standalone PR #1. Standalone `main` is at `e46b960`
on schema `0014`. Prepare the newer work and progress update as a candidate
standalone pull request.

[Standalone verification receipt](/private/tmp/collective-publication.zcexO9/final-candidate-receipt.md)

## M2 independent review corrections

The confirmation page now gives the browser the request status URL before erasure acceptance revokes the session. The dev restore gate requires the database audit tail to equal the independent pin and refuses a committed unpublished suffix. PostgreSQL startup and readiness verify the installed audit enqueue trigger and its function. Revisions 0016–0019 use frozen DDL and downgrade probes, with intermediate parity checks through 0020.

The affected SQLite run passed 159 tests with 122 skips. The disposable PostgreSQL 17-backed matrix passed 228 tests with 9 skips. The earlier intermediate catalog and downgrade reruns passed 5 SQLite cases and 10 cases across both engines. Ruff and mypy passed for the changed source.

The final targeted round trip `0020 → 0015 → 0020` passed on disposable SQLite and PostgreSQL 17 (1 passed, 58 deselected on each). At 0015 all four audit integrity tables and the enqueue trigger were absent. After re-upgrade a raw audit insert queued sequence 1.

The runbooks now distinguish persisted checkpoint status from fresh verification and record the pending production maintenance credential and backup/key policy. The local plugin plan names the journal append points for send, reply and cancel. The Graphify snapshot is stale.

## Schema 0020 versioned S3 checkpoint receipts

Implemented the opt-in S3 Object Lock adapter and destination-bound receipts. The worker uses conditional creation, persists the exact version before read-back, and checks the signed bytes and actual COMPLIANCE retention for that version. Ambiguous writes reconcile through bounded discovery. Simulated receipts retain their provenance. The external verifier can validate a published head pin that binds the destination, object key, version and signed digest.

AWS behavior was exercised through offline Stubber contracts. The full SQLite run passed 2,186 tests with 1,486 skips and one SQLite adapter deprecation warning. The final focused SQLite run passed 41 tests with 19 PostgreSQL-only skips. The migration, role, queue and checkpoint matrix with disposable PostgreSQL 17 passed 112 tests, followed by a 13-test focused rerun across both backends. Production provisioning, policy acceptance, activation and production restore are pending. See the [audit integrity runbook](AUDIT_INTEGRITY_RUNBOOK.md). The Graphify snapshot is stale.

The pre-activation SQLite backup at
`/private/tmp/collective-live-0020.RqtjjI/pre0020.sqlite3` was 901,120 bytes
with mode `0600`. SQLite `quick_check` returned `ok`. The local targeted
gate recorded 52 passed and 49 skipped.

## Schema 0019 local erasure acceptance

Implemented default-disabled, dev-only erasure acceptance. It requires a verified recent interactive session and transfer or retirement of every non-retired workspace the subject owns. Acceptance atomically disables the subject, revokes credentials, invalidates exports, and records pending status. A session-bound confirmation mints a capability limited to one request, and that capability remains usable after the session is revoked.

Full SQLite coverage across four disjoint shards and targeted reruns accounted for 2,168 passing cases, 1,486 PostgreSQL-only skips and one SQLite adapter deprecation warning. Three fixture failures from the initial run were corrected and reverified. The disposable PostgreSQL 17 suite passed 230 tests, followed by five additional identity and ownership cases.

Identity suppression checks the verified issuer and subject using a versioned HMAC. Current accounts keep their local UUIDs. New enrollment and permitted re-enrollment after suppression expiry use a fresh local UUID. Destructive scrubbing, provider-backed recent authentication, and independent suppression journal replay are pending. See the [erasure copy matrix and local workflow](ERASURE_COPY_MATRIX.md). The Graphify snapshot is stale.

## Schema 0018 local expiry and restore verification

A2A lazy expiry and the operator sweep share one bounded selector. The operator command also reuses existing export cleanup, with one UTC cutoff and bounded retries. Live A2A replay and generation checks retain their existing behavior.

Disposable verification passed on SQLite (71 passed, 53 deselected) and PostgreSQL 17 (54 passed, 61 deselected). Tests covered exact expiry, sweep/replay concurrency, restore refusal and restart.

The opt-in dev restore gate verifies the independently pinned audit head and digest-pinned suppression journal before OAuth startup or HTTP traffic. It blocks nonempty journals until reviewed suppression replay and identity refusal exist. The [local retention and restore runbook](LOCAL_RETENTION_RESTORE_RUNBOOK.md) describes the disposable workflow. The [erasure copy matrix](ERASURE_COPY_MATRIX.md) records proposed tombstone and reader contracts for further review. Audit-range purge and live activation remain pending. The Graphify snapshot is stale.

## Schema 0017 personal export

Implemented a bounded console-only personal export, encrypted artifact storage, same-session download with current visibility checks, and bounded cleanup. The server-side recent-authentication seam binds verified evidence to the resolved identity and the issued session. The existing Google/Supabase callback supplies no such evidence. Export defaults to disabled and production access is gated.

Focused verification passed on disposable SQLite (117 passed, 70 deselected, one SQLite adapter deprecation warning) and PostgreSQL 17 (70 passed, 94 deselected). Coverage included controlled recent-auth evidence, scope and session binding, CSRF, audit, size limits, revocation and cleanup.

See the [personal export runbook](PERSONAL_EXPORT_RUNBOOK.md). The [erasure copy matrix](ERASURE_COPY_MATRIX.md) proposes controlled re-registration refusal and is pending independent review. No erasure implementation or live activation was performed. The Graphify snapshot is stale.

## Schema 0016 audit queue and simulated checkpoints

Schema `0016` installs transactional audit intents and an exact-value projection that applies to raw audit inserts. The worker freezes bounded signed batches, retries the same bytes under a fenced lease, and verifies simulated object identity, bytes and retention before recording success. The independent verifier can check the simulated sink through a pinned head without database access. Verification with the database also recomputes roots from the approved projection.

Focused verification passed on disposable SQLite (128 tests) and PostgreSQL 17 (55 tests), including managed-role permissions, audit and outbox ordering, restart and retry behavior, and independent pin verification. A separate SQLite OAuth, MCP and lifecycle regression run passed 17 tests.

Checkpoint publication is disabled by default. The filesystem sink is test-only. Production checkpointing and live schema activation are pending. See the [audit integrity runbook](AUDIT_INTEGRITY_RUNBOOK.md). The Graphify snapshot is stale.

## Reviewer feedback redaction and local plugin roadmap

The human console allows a current reviewer to remove their own feedback from a task they can write to. The decision, reviewer and artifact link are preserved. A repeat leaves the original removal timestamp intact. The redaction and its success audit commit together using the existing schema `0015` guard. Task review replay receipts contain identifiers and state metadata. Task detail shows the removal marker after redaction.

Focused tests passed on disposable SQLite and PostgreSQL 17. They cover reviewer-owner and reviewer-admin access, cross-account and cross-task denial, CSRF, concurrent retries, audit-failure rollback, receipt replay and database guard enforcement. Live verification is pending.

The [local plugin plan](PLAN_LOCAL_PLUGINS.md) describes one bundle per host
with the existing Collective MCP connection, a durable delivery prerequisite,
and separate experiments for Claude Code Channels, the local Desktop monitor,
and Codex. The current local checkpoint records the bundle installation and
host connection evidence. In two native Desktop Code pane attempts on
`5.11492.2`, the user observed neither a monitor process nor its trigger
directory. The same embedded Claude Code `2.1.321` executable started the
monitor and woke an idle turn when launched interactively in Terminal. A live
snapshot confirmed that all eight matching Desktop processes used stream-JSON.
The SDK launch path likely explains the difference in this build. In the
separate synthetic `asyncRewake` probe, the user reported native Desktop idle
wake, queued delivery while busy and denial of the exact Bash command tested.
The later [isolated fixture results](PLAN_LOCAL_PLUGINS.md#isolated-synthetic-wake-probe)
record repeated synthetic wake and user-reported stop, disable and fresh-listen recovery on both Claude surfaces. Server schema `0021` adds transactional
delivery journal appends for send, reply and cancel. The local worktree now
implements direct-key [delivery replay and payload fetch](PLAN_LOCAL_PLUGINS.md#direct-key-delivery-api).
The isolated [Codex wake probe](../../examples/collective_host_probe/README.md#codex-app-server-probe) is implemented and verified against a fake app-server. Schema `0022` adds agent-owner listener enrollment and revocation, plus fenced acquire, renew, release, replay and fetch. The Claude bundle now includes a foreground observer. The user reported real A2A wakes with opaque markers on both Claude fixture surfaces. The user reported successful manual Desktop fetch after the OAuth workspace shorthand fix. Installed-plugin rollout, automatic message body delivery, live wake on a Codex integration-owned app-server thread and topic threads remain pending. [Desktop monitor probe](PLAN_LOCAL_PLUGINS.md#desktop-monitor-probe--2026-11-13)

## Historical checkpoint — 2026-11-12 (Singapore) — Milestone #1 owner-only deletion and scoped audit history

**Implemented, independently reviewed, and verified on disposable databases at schema `0015`.** The human console admits deletion only for the stored human owner of each workspace, task, or agent. Agent-created tasks retain their human owner. Workspace deletion retires contained work in place and revokes scoped access. Authority to delete a workspace confers no separate authority to delete another owner's task or agent. Agent deletion revokes credentials and scoped grants and leases while preserving the human member's ability to reclaim a request-changes reservation. Deletion records a tombstone. Physical erasure remains a separate roadmap item.

Lifecycle changes, revocations, audit records, and outbox events commit atomically. Retries preserve a single lifecycle transition, and replay of a task-create receipt for a retired task is refused. Anonymous join staging commits with its success audit. The typed action registry constrains audit transport, actor, outcome, and safe field projection across browser, REST, MCP, A2A, and system paths. Workspace and task history is permission-scoped and uses signed pagination cursors. Deleted workspace history is restricted to its owner. Denied and failed outcomes stay in the private audit view and outside normal history and outbox delivery. Invite refusal auditing has a separate per-user budget.

| Gate | Final evidence |
|---|---|
| SQLite across all 71 Collective test files in four disjoint shards | 2,132 passed, 1,454 skipped, zero failures. Shards recorded 647/462, 289/212, 535/295, and 661/485 passed/skipped. |
| Focused disposable PostgreSQL | 318 passed, 340 deselected, zero failures, including all controlled races. |
| Static checks | Ruff lint and format over 170 files, strict mypy over 95 source files, and `git diff --check` passed. |

[Verification receipts](/private/tmp/collective-m1-verified-shards.EJ65oY/) · [Implementation and review log](../../agent-logs/collective-m1-implementation-sol.md)

At this checkpoint the last verified local schema was `0014`. The live upgrade to `0015`, manual two-account ownership and history checks, and hosted checks were pending at the time. Roadmap §2 tracks external signed WORM checkpoints with durable retry and PostgreSQL role restrictions, including the limits on protection from privileged database actors. The Graphify snapshot is stale.

## Historical checkpoint — 2026-11-12 (Singapore) — Result submission and human review

**Implemented, independently reviewed, and synthetically verified.** Migration `0014` adds bounded task results and independent human review. Claimants can submit through the console or MCP with a live attempt and matching brief version. Authorized humans can approve, request changes, or reject through the console. Results and review notes retain their history and metadata through one-way text redaction. Detail responses mark surviving peer text as untrusted.

Independent review identified two SQLite storage gaps. The shared insert guards now reject replacement collisions on artifact and review identities, and both migrated and metadata-created schemas require SQLite text storage for present result and feedback. Mixed-backend testing also caught an accepted-artifact foreign key omitted when SQLite metadata creation followed PostgreSQL DDL in the same process. The correction and regression preserve the same composite foreign key.

| Gate | Recorded evidence |
|---|---|
| Historical full mixed Collective run | 3,513 passed, 1 failed, 6 expected skips, 93.65% coverage. The sole failure was the PostgreSQL parity test expecting two SQLite-only check names. |
| Independent verification after the test-only amendment | 129 passed, 6 expected skips, zero failures. All 3,520 collected node IDs and their order matched the historical run. Production code, migration `0014`, and all other tests matched their prior hashes. The corrected parity test passed on both databases. |
| Static gates | Ruff lint and formatting, strict mypy, canonical U2, and `git diff --check` passed. |
| Accepted prior legacy run | 3,755 passed, 17 skipped, 96.51% coverage. |

The 93.65% coverage belongs to the historical full run. The amended snapshot has targeted synthetic evidence from file-backed SQLite and isolated PostgreSQL 17.11. The PostgreSQL fixture was removed after verification. [Independent final receipt](/private/tmp/collective-0014-parity-final.fyYCst/FINAL-RECEIPT.md) · [Implementation evidence](../../agent-logs/collective-result-submission-sol.md)

**Verified local activation.** The live local database migrated from schema `0013` to `0014`. The pre-migration backup at `/private/tmp/collective-live-0014.PLxQiC/pre0014.sqlite3` had mode `0600` and SQLite `quick_check` returned `ok`. Both `/healthz` and `/readyz` returned HTTP 200.

**User-reported manual verification.** On 2026-11-12 (Singapore), the user reported that all four manual Chrome/Mac MCP tests passed: approval, self-review blocked, request changes and resubmit, and rejection.

The privacy export and deletion routes, reviewer-note redaction authorization and UI, and dependency audit remain pending.

### Planned next work at the schema `0014` checkpoint

The Astra-reviewed roadmap proposes human-console deletion for the human owner
of each workspace, task, or agent. Preserve the human owner on agent-created
tasks. Workspace deletion retires contained work. Workspace owners and admins
have no separate delete authority over another human's task or agent.

Gate the first milestone on two-account ownership checks, atomic PostgreSQL
mutation, audit and outbox writes, lease and grant revocation, retry and
rollback tests, registry coverage, and scoped history with denied-action
isolation. Follow with retention and erasure, signed external WORM checkpoints
with durable retry, then opt-in replay and long polling. Hosted client
acceptance depends on HTTPS staging, dependency and privacy checks, and
per-client verification. These are planned milestones.

## Historical checkpoint — 2026-11-11 (Singapore): P3a4 schema 0013 active locally

Source reference `a338651`. Graph reference `4ed1f05`. This checkpoint supersedes the previous entry’s current-state statements about uncommitted source, schema 0012 remaining live, and guide checks pending. The dated entries below record the status at the time.

- **Verified local activation.** Schema 0013 was verified on the local application at `127.0.0.1:8000`, PID `66316`. The pre-migration backup was `pre0013.20261111T040713.908390Z.sqlite3` with permissions `0600`.
- **Manual guide checks.** The user reported that all guide tests worked.
- **Historical synthetic verification.** The recorded result remains 3,428 passed, zero skips and 93.58% coverage.
- **Plan at that date.** A dedicated incremental graph refresh was to follow the checkpoint commit. Result submission and human review were in planning scope.
- **Review provenance.** The parent dispatched the plan to GPT-6.1 Sol and the independent plan review to GPT-6 Astra using gstack `/plan-eng-review`. Astra approved the plan with no required changes. The parent assigned the checkpoint edit to the Sol writer.

## Current checkpoint — 2026-11-03: P3a4 first coordination slice built and synthetically verified

**BUILT + SYNTHETICALLY VERIFIED + CODE REVIEWED; NOT OPERATIONALLY MIGRATED OR CHROME ACCEPTED. P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.** Source is still uncommitted at this checkpoint. This dated entry supersedes the earlier planning-only/not-authorized labels below for this first slice; those entries remain dated history, including the separate user-reported A2A gate.

### Delivered scope and authority

The first shared-task coordination slice implements create/list/get/claim, renewal through claim with the current attempt ID, release and cancel, plus separate explicit human-controlled `task:read` and `task:write` grants and basic console/MCP adapters. A claim records responsibility; it proves no execution, completion, correctness or acceptance. Write consent does not imply read consent. Existing workspace-read and A2A messaging authority remain independent. No automatic agent execution, provider/browser dispatch, submit/review/acceptance or task dependencies are included; full P3a.7 remains incomplete.

Migration `0013_shared_tasks.py` and its synthetic migration tests are ready in source. The local live application remains at **0012, untouched**. No operational backup, migration, restart, Chrome or Mac-app task acceptance was performed by this documentation stage. A later operational change needs its own concrete plan and separate Astra review; it is not authorized by these test results.

### Current evidence and corrective history

| Gate | Attributed result |
|---|---|
| Full Collective, file-backed SQLite and actual isolated PostgreSQL | **3428 passed; zero failures/errors/skips; 93.58% coverage** |
| Exact CI lint / format / strict mypy | **PASS**; format and mypy cover **385 files**, unchanged target sets |
| Canonical U2 | **PASS**, unchanged fences/pins |
| Legacy compatibility, retained evidence | **3755 passed / 17 deferred BL-1 skips / 96.50% coverage**; not rerun; 339 frozen legacy/dependency paths unchanged |
| Independent corrective code review | Sol **APPROVE**; all four corrective groups closed |
| Formal CSO helper | **Unavailable: INVALID_SCHEMA**; bounded manual security review performed, no formal certification or completed formal CSO claim |

Evidence: [corrective verifier handoff](/private/tmp/p3a4-reverify-p5lf21bt/HANDOFF.md), [machine-readable receipt](/private/tmp/p3a4-reverify-p5lf21bt/FINAL_RECEIPT.json), [Sol corrective review](/tmp/p3a4-implementation-e35gaqlg/CODE_REVIEW-r2.md), and repository [verifier log](../../agent-logs/verifier-collective-p3a4-implementation.md) / [reviewer log](../../agent-logs/reviewer-collective-p3a4-implementation.md). Private paths are local provenance, not portable dependencies. This writer read those receipts; it did not rerun their checks. Review approval bound the corrected code; the later independent PASS closes the verification/U2 gates that were still pending when that review was written.

The original **3368 passed / 12 failed / 93.52% coverage** run and **six strict mypy errors** remain preserved in [the original verifier handoff](/private/tmp/p3a4-verifier-o1nlmsd7/HANDOFF_TO_CODER.md). Corrections protected retained Task/TaskAttempt/TaskMutation history against SQL DELETE on both stores through shared migration/model-create_all guards, preserving durable idempotent replay, empty schema DROP/recycle and populated downgrade refusal. AgentTaskGrant remains deletable for consent removal. The agents page again spends two normal control-read tokens per load by attaching task controls to its existing authorized list; the 120/minute budget and 60-load regression were preserved. Two missed exact MCP inventories gained the six approved task tools; six test typing errors were fixed without weakening CI targets/assertions. The fresh PASS supersedes these failures, not their historical record.

Implementation followed the separately Astra-approved numbered [implementation plan](/tmp/p3a4-implementation-e35gaqlg/IMPLEMENTATION_PLAN.md), SHA-256 `cb4049ab1793759d239e59e8490d3fd0dd843629454675baa22db2b84697eaac`, and [fix amendment](/tmp/p3a4-implementation-e35gaqlg/FIX_PLAN.md), SHA-256 `33f0a058ab1be0236bba3f17dfec41982c35de1eef31b35e7c6d2f96df0b626c`. Parent-dispatched Sol planning/finished-code review and separate Astra plan review are recorded provenance, without independent model self-attestation.

### Pending user-owned Chrome and Mac-app checks — only after future approved migration

1. After the separately planned backup/migration/restart, verify the intended local application/schema and sign in with two independent human accounts. In Chrome, inspect separate read/write task controls on each owned agent; verify viewer controls are read-only and write-only consent cannot read task text.
2. Create and read a shared task from Chrome and the Mac-app MCP clients, checking title/description rendering and explicit workspace scope. Confirm discovery exposes task_create/list/get/claim/release/cancel alongside the existing independently authorized tools.
3. Race the two agents' claims; observe one owner. Renew with the current attempt ID, release/reclaim with a fresh attempt, and check stale attempts cannot change the new claim. Retry an identical mutation and confirm the original receipt without duplicate work.
4. Cancel as creator/admin; revoke task consent and retry; verify generation-fenced stale controls, downgrade/re-promotion requiring explicit write regrant, and archived read-only behavior. Confirm existing workspace-read/A2A flows still behave independently and no automatic execution occurs.
5. Record actual results and user-approved screenshots/direct URLs without credentials; report failures explicitly. None of these task acceptance items is claimed complete now.

Documentation receipt: approved IMPLEMENTATION_PLAN step 10; gstack `/document-release` applied proportionately to these two status/evidence documents only. Existing degraded-toolkit condition retained without repair. Reference/explanation and future manual how-to are covered here and in the task plan; no new tutorial, phase scope or diagram change is claimed. Separate Sol finished-document review, commit and dedicated graph-runner refresh remain later stages. **Graph stale**; no graph writes or runtime operations in this stage.

---

The following checkpoints are preserved historical text; current P3a4 implementation status is above.

## Current checkpoint — 2026-11-03: user-reported manual A2A gate complete; shared-task planning unblocked

The user accepted the manual A2A gate as complete after the two-account Mac-app
MCP checks below. **Shared-task planning is unblocked; shared-task product
implementation is not authorized by this checkpoint.**
**P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**

This checkpoint supersedes earlier pending-manual-A2A-gate and next-work ordering
language retained below. Those sections describe earlier checkpoints; their
activation, review and test history remains unchanged.

### User-reported manual two-account Mac-app MCP results

- Through `collective-a` (formerly `collective_local`) and `collective_b`, the user
  reports that “What is 7 × 8?” was delivered to B, B replied **56**, and the
  transport task completed. Retrying the **exact original message** returned the
  **same task** with the completed result **56**.
- After B revoked messaging, a fresh A `a2a_get` and B `a2a_inbox` each returned
  the generic error **“MCP tool call failed”**. These failures are consistent
  with denial but do **not** prove the exact permission-denial reason.
- A `workspace_get` initially failed generically. Then `whoami` worked, and
  `workspace_get` with an explicit `workspace_id` succeeded with role **viewer**
  and state **active**. No root cause is proven for the initial failure.

These are user-reported manual results dated 2026-11-03, Asia/Calcutta, not fresh
observations by this writer. Raw task/workspace IDs, the workspace name, codes and
credentials are omitted.

### Evidence limits and retained safeguards

The report completes the user-accepted manual A2A gate only. It does not establish
public HTTPS/native-host compatibility, automatic wake-up, broad permission-denial
proof, shared-task product execution, P2 completion or MVP readiness. A2A protocol
`Task` state remains transport state, separate from product task claims, outputs,
reviews and acceptance. Each human retains their own runtime, credentials,
private context, budget and approval authority.

Source `668c36b`, documentation `3074f40` and graph checkpoint `9551703` remain
retained commit evidence. Local schema **0012**, app PID **43225**, owner PID
**43144** and retained TTY session **5178** are historical parent-reported,
last-checked facts, not fresh runtime probes. **Keep the app/session running.**
This writer performed no app, process, database or browser operation.

Historical full Collective **3131 passed / no skips / 93.65% coverage** and legacy
AgentBoard **3755 passed / 17 skipped / 96.50% coverage** predate the Unicode-counter
correction. Only the retained targeted patch checks followed those full suites;
no full-suite rerun is claimed. The detailed historical results below are retained.
Public HTTPS/native-host compatibility and logout redirect remain **DEFERRED**;
other unfinished host/security/bridge/conformance/roadmap/P7 gates remain pending.
No browser harness is recreated.

Current graph evidence: the report is dated **2026-11-02**, built from `3074f40b`,
and records **16,243 nodes / 43,656 edges / 1,199 communities**. Semantic token cost
is **UNKNOWN**, and historical totals are incomplete. **Graph stale** for this
new documentation checkpoint; no graph refresh is claimed. The existing dirty
query timestamp is preserved as it stood at the start of this writing step.

### Next concrete work

1. Checkpoint documentation was reviewed and committed at
   `5571454194f45cc293e846ef9a63c87df5b8a953`. The separate shared-task
   [P3a4 coordination plan](PLAN_P3a4_shared_tasks.md) received independent Astra
   approval for docs-only publication. **PLANNING ONLY / NOT BUILT**; product
   implementation remains unauthorized. The plan retains separate task grants,
   post-lock lease checks, a 10,000-unit receipt budget with reserved cancellation
   capacity, and deferred submit/review/acceptance contracts.
2. Obtain separate Sol finished-documentation review of the published plan,
   [planning log](../../agent-logs/planning-collective-shared-tasks-2026-11-03.md)
   and this section before an exact-path docs-only commit. This writer does not
   stage or commit. Proposed synthetic SQLite/PostgreSQL tests and user-owned
   manual Chrome acceptance remain future work, not test evidence.
3. After reviewed documentation commits, a dedicated graphify runner refreshes
   the graph under existing exclusion, integrity and cost-history safeguards;
   independent review precedes a separate graph-only commit. Preserve and exclude
   the dirty query timestamp. No graph operation is performed in this step.

## Previous checkpoint — 2026-11-02: local A2A activated; manual validation pending

Source is committed at `668c36b582629d690145e2b071219a4cde513695`; independent
finished-work/security source review remains **APPROVE**, F1 closed. The parent
reports successful execution of the separately Astra-approved local activation
program. Its private receipt is
`/private/tmp/collective-a2a-activation-cu1m2b8f/runtime.json`.

Root `.venv` now has A2A SDK **1.3.0**, HTTPX **0.28.1** and MCP **2.3.0**.
Normal admin migration completed **0011→0012**, confirmed by one post-upgrade
`alembic_version` read. Exactly one WAL-consistent backup was retained:
`/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/private-backups/agents_collective.db.pre0012.20261102T095959.297701Z.sqlite3`.
This was backup-only: no DB clone/restore proof, HTTP probe or functional test.
The earlier pre0011 backup remains untouched.

Normal `agents_collective.main` restarted with the same private configuration plus
explicit `COLLECTIVE_A2A_ENABLED=true`; the program observed the child-owned
`127.0.0.1:8000` listener. Owner PID **43144**, app PID **43225**; parent-reported
native TTY session **5178 must remain open**. The owner waits on that single child
without respawn. These are activation-time receipt/parent facts, not fresh runtime
probes by this documentation writer.

**Manual Chrome/Mac A2A validation remains pending. Shared-task product work stays
gated on explicit user A2A validation. P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**
No new browser automation or acceptance tests were run. Existing source/test
results below remain historical evidence, separate from local activation.

### Retained source review and test evidence — before local activation

Independent Sol finished-work/security review is **APPROVE** for the33-file source
candidate (`/private/tmp/collective-a2a-build/REVIEW-r2.md`); F1 is closed.
The initial review found one P2 in the MCP byte counter: default ASCII
JSON escaping falsely rejected accepted8KiB Unicode exchanges after reply commit.
The single production predicate now measures `ensure_ascii=False` JSON encoded as
UTF-8, preserving the60KiB adapter allowance and64KiB final wire cap. No auth,
validation, storage, migration or architecture changed.

Focused MCP regression: maximal8KiB non-ASCII send/recipient reply/inbox/default get
and same-ID retries succeed as actual SDK tool results; encoded wire sizes fit the
existing cap and durable counts show no duplicate tasks/Audits or new Events.
Genuinely oversized SDK results still reject. **Affected MCP module:4 passed/4 PG
parameter skips**; scoped Ruff/format/strict mypy on2 files pass. Broader3131-pass
SQLite/actualPG17.11 and3755-pass legacy runs below are retained pre-counter-delta
source evidence, not fresh reruns. No full suites, live operations, commit or graph
refresh were performed for this correction. That correction preceded the committed
source and local activation recorded above; manual A2A acceptance remains pending.
Shared-task product work stays gated on explicit user A2A validation. Exact commands
and receipts: [implementation log](../../agent-logs/implementation-collective-a2a.md).


Approved numbered plan and separate Astra REVIEW-r3 APPROVE were consumed. Slice A
(explicit consent/discovery) preceded Slice B (SDK request/pull/reply/get/cancel and
six MCP adaptations). The source was subsequently committed at668c36b; independent
finished-work Sol/security review is APPROVE. Source implementation itself performed
no live app operation, browser automation or shared-task product work. The separate
local activation is recorded above; manual A/B A2A acceptance remains pending.
**P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**

The bounded implementation and manual instructions are in [README](README.md) and
the current [architecture override](ARCHITECTURE.md). MCP remains2.3/stateless JSON;
read consent and messaging consent are independent. Opted-in registered agents use
agent tenants, not member inboxes. Protocol Task is storage/transport progress, not
agent cognition or shared-task execution. No messaging Events/schema changes occur.
Human controls show escaped workspace labels next to messaging revoke forms.

| Actual evidence | Result/status |
|---|---|
| Full initial SQLite Collective | 1904 passed/1217 expected PG skips/3 exact inventory failures;93.56% coverage. Failures corrected by adding approved routes/policies, without relaxing fences. |
| Affected revalidation after inventory/card/timestamp fixes | 45 passed/41 expected PG skips. |
| Key-verifier stale locator regression | Reproduced failure, then passes after forced ORM refresh. |
| Intermediate full actual PostgreSQL17.11 | 3129 passed/no skips,93.61% coverage; owned container/volumes removed. Started before the refresh fix; not final source acceptance. |
| Retained full Collective before Unicode-counter fix, both backend variants | **3131 passed/no skips/93.65% coverage**,914.61s; actual PostgreSQL17.11; exact owned container and anonymous volumes verified removed. |
| Unchanged AgentBoard under HTTPX0.28.1 | 3755 passed/17 skipped,96.50% coverage,6 warnings. Initial restricted socket/setup-failure run retained separately and excluded. |
| Static/protection/dependencies | Canonical Ruff/format/strict mypy371 pass; exact canonical U2 exit0; frozen dependency audit: no known vulnerabilities. |

All fixtures/credentials are synthetic or ephemeral and privately isolated. Actual
PostgreSQL17.11, ownership labels, loopback-only binding and exact owned cleanup are
recorded without database URLs/passwords in the
[implementation log](../../agent-logs/implementation-collective-a2a.md). No parent model
identity is self-attested; this session could not select/verify the requested parent
model. No subagents/CLI reviewers were spawned. Graph stale; dedicated runner only.

## Previous checkpoint — 2026-11-02: live0011 manual checks recorded; A2A first

**Live0011 migration is parent-reported completed with backup only; selected
cross-account and shared-grant checks are user-reported manual verification.
Disable remains manually UNTESTED.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**

Current source is already committed at `7d5c9d0a589d5b7c3200a112c832d3f14769ef5d`.
The parent reports the live schema0011 migration completed with backup only.
No clone or disposable restore proof was performed for this handoff. Earlier
migration clone/restore receipts below are historical and are not0011 evidence;
retained source migration tests are separate evidence.

### User-reported manual verification

- Accounts A and B returned distinct owner user IDs through MCP `whoami`.
  Private identities are omitted.
- Private cross-account workspace reads were denied in both directions. Each
  account's own explicitly granted workspace reads passed.
- Shared workspace human invitation and B's human acceptance worked. B's agent
  was denied before its own explicit grant, allowed after that grant, and denied
  after revoke. A remained unaffected.
- **Disable remains manually UNTESTED**, even though retained source tests cover
  disable. No agent is disabled for this documentation checkpoint.

These are user-reported manual checks, not fresh observations by this writer,
automated browser acceptance, native-host compatibility, or proof that an agent
executed a peer request. They do not complete the MVP or establish A2A readiness.
Each human retains their own runtime, credentials, private context, budget and
approvals. The current process/session and database are untouched by this change.

### Historical P3a3 source review and tests — retained evidence

P3a3 registration and explicit workspace read were built and independently
reviewed. The following source behavior and accepted test results are retained
historical evidence, not newly executed tests or live/manual disable proof.

An admitted human can register an owned active OAuth family at `/console/agents`,
then separately grant `workspace:read` against their exact current membership id.
Registration, identity and human membership alone grant no agent access. Refresh
within that family retains binding; another family requires a new registration and
explicit grants. Leave/revoke/rejoin does not carry an old membership grant forward.
Revoke and terminal disable block subsequent authorized reads; delivered content
cannot be recalled. Dedicated bounded human-control/revocation rates remain usable
when agent-read or registration/grant budgets are exhausted.

Stateless JSON MCP exposes exactly `whoami` and `workspace_get`. The latter freshly
rechecks credential, owner, enabled registration, exact membership generation and
grant in its transaction, returning workspace metadata/brief with effective viewer
role. It grants no roster, task write, tool management or A2A capability. Existing
identity-only `whoami` and API-key `/v1/me` contracts remain intact; API keys cannot
authenticate MCP. Each user retains runtime, credentials, private context, budget
and approvals; registration does not start or prove an agent turn.

The [P3a3 implementation record](PLAN_P3a3_agent_registration.md) binds the original
approved private plan and separate Astra r2 approval to the actual outcome.
Independent Sol finished-work review r2 **APPROVE** covers the exact 31-file amended
candidate; both required validation findings are closed. Historical acceptance, not
rerun for this documentation checkpoint:

| Evidence | Accepted scope/result |
|---|---|
| Last full production-source snapshot, actual PG17.11 | **2911 passed, 0 skips**. |
| Same production snapshot, SQLite | **1800 passed / 1111 expected PG-only skips**; **94.16% branch-enabled coverage**, unchanged ≥90% gate. |
| Later test-only amendment | Only `test_agent_mcp.py` strengthened; affected module **152 passed / 0 skips** across SQLite and actual PG17.11. Production hashes unchanged; the expanded full corpus was not rerun. |
| Static/protection | Canonical Ruff, format and strict mypy (**360 files**), exact U2 and whitespace PASS in retained receipts. |

Historical source-test limits: concurrency races and post-commit invariants do not exhaust
both serialization orders or deadlocks; retained100 count/denial used a lowered
threshold, not a literal100-row race. Dedicated0010→0011 preservation covers User/Audit
plus empty new tables/drift; broader historical populated tests traverse0011, but a
fully populated0010-only live snapshot was not proved by those source tests.
The reported live0011 backup-only migration does not fill that evidence gap.

### Historical P3a2 graph checkpoint — retained prior record

The latest completed P3a2 documentation graph checkpoint is `d38a7ec`:
**15,617 nodes / 42,406 edges /
90 hyperedges / 49 loops**. Run21 semantic usage/cost is unknown/null; historical20
cost entries remain exact, so totals are incomplete. This documentation change makes
the graph stale; only a dedicated runner refreshes it after the phase commit.

The preceding latest-checkpoint and stale-graph wording is historical; the current
graph state below supersedes it.

### Historical graph state — superseded by current checkpoint

The graph report is dated 2026-11-01 and declares build commit `1678af18`;
it is stale relative to current source `7d5c9d0`. **Graph stale** for this checkpoint.
No refresh or new graph counts are claimed; only a dedicated runner refreshes it.

### Historical next concrete work — superseded by current checkpoint

1. Checkpoint current committed source and these corrected facts. After separate
   finished-work review, commit only the documentation checkpoint; then have a
   dedicated graph runner refresh, independently review, and separately commit
   the graph. This writer does not commit or run graph operations.
2. **A2A is the next code priority.** Separately plan, review and build the smallest
   complete A2A vertical slice using the existing architecture: discovery, explicit
   authorization, request, recipient pull/reply and sender result. Verify released
   protocol/SDK contracts in that planning stage; this checkpoint approves no A2A
   implementation, credential design, dependency change or migration.
3. **No shared task product implementation until the user validates A2A.** A2A
   protocol `Task` resources needed by the selected asynchronous exchange are
   transport state, separate from the deferred application product: shared task
   board, claim/lease, submit/version/review/acceptance and dependencies. Protocol
   transport state does not authorize that product. Stored activity or an echo-only
   demo does not prove recipient-agent execution or satisfy user A2A validation.
4. Public HTTPS/native-host compatibility and logout redirect remain **DEFERRED**.
   Other unfinished host/security/bridge/conformance/roadmap/P7 gates remain
   pending. No automated browser harness is to be recreated. A2A validation does
   not automatically establish native-host compatibility or MVP readiness.

This checkpoint supersedes older next-work ordering and pending-handoff language
in the retained historical sections below; those records are unchanged.

### Historical P3a2 local0010 and reported Chrome checks PASS

**P3a2 source built/reviewed; local0010 handoff accepted; selected own-Chrome
checks user-reported PASS. P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**

Reviewed P3a2 source/status is committed at
`61b2b1232e766dad004b3d44d3aeb6be76b8436c` (44 reviewed paths, normal hooks).
The historical first code graph checkpoint for that source is
`fb8ddc731c1e6f6cd8096b89c428e3fbc4095bf6` (10 graph files, normal hooks):
15,632 nodes, 42,417 edges and 90 hyperedges; 873 new semantic claims independently
supported, with one unsupported claim removed from the original 874. Cost history
retains the original 19 runs exactly within 20 runs; semantic usage is UNKNOWN and
totals are incomplete. This identifies the first graph checkpoint, not the latest
graph after subsequent documentation refreshes. Code/graph receipts remain external
to the indexed corpus.

Parent completed the reviewed actual0009→0010 handoff: WAL-consistent backup,
disposable clone0010/restore0009 equality, old-column/schema/FK/integrity/metadata
preservation, then a single actual upgrade/db-check and normal same-private-config
restart. New nullable fields and empty new tables were verified before startup and
maintenance. Old workspace/owner/auth sessions/keys/activity, backups and history
were retained. Parent records independent Nietzsche approval of the actual result.
The private receipt at `/private/tmp/collective-p3a2-stopfix-_w_h3oeu/receipt.json`
records ACTUAL_MIGRATION_PASS, anonymous smoke, FRESH_RUNTIME_PASS and OWNED_READY.
Accepted launch: app93347/parent92545 in retained session48509 at
`http://127.0.0.1:8000`. **Keep the app/session running.** These are accepted parent
execution receipts; this documentation pass makes no new live observation.

The user reports **“All checks passed”** for a new workspace, a one-use member
invitation, second-account acceptance, membership after reload and revocation.
Record this as **user-reported manual PASS in the user's own Chrome**. Separate
code entry, no-JavaScript, lost-response, leave/transfer and preview-only nonjoining
were not separately reported as manually tested. Code entry exists at `/join`;
invitation links skip typing. No automated-browser, screenshot or fresh storage
proof is inferred from the human report. The retained P3a1b workspace is kept.

Retained corrected-source evidence, not rerun here: SQLite **1733 passed / 1045
expected PG skips**, **94.1565%** combined coverage; actual PG17.11 **1529 focused /
2778 full passed**, zero skips/failures/errors/deselections, **94.23751686909581%**
combined; Ruff35, canonical mypy353 and exact U2 **PASS**. Earlier failing checkpoints
remain historical. Actual P3a2 installed-wheel/resource proof is **WHEEL_PENDING**.
The synthetic browser harness is **STOPPED at the user's choice**; manual acceptance
does not supply wheel or automated-browser proof.

Next product work: a separate Sol plan for agent registration and workspace
permission scopes, Astra review, then build in approved dependency order before
tasks/review/domain MCP and inbox/stream/A2A. This three-document closeout requires
independent review and a local docs commit, followed by a dedicated postcommit graph
refresh under item20 and precise external commit/runtime binding; neither that
future graph commit nor final runtime proof is claimed here. Public HTTPS/native-host
compatibility and logout redirect remain DEFERRED; security/bridge/conformance/
roadmap/P7 exits remain required. Human membership does not prove shared-agent execution.

See [P3a2 plan](PLAN_P3a2_invitations_membership.md) and
[recorded closeout](../../agent-logs/reviewer-collective-p3a2.md).

### Prior P3a1b next-work checklist — superseded historical checkpoint


1. Route a separate Sol P3a2 invitations/acceptance/membership plan, Astra review
   and build through the existing sequential review process. The P3a1b handoff and
   real-user/storage result are verified; closeout follows the proof protocol above.
2. Add agent registration/workspace scoping with explicit permissions after the
   membership slice and its acceptance gates.
3. Build task claim/submit/version/review, domain MCP and A2A/inbox/event-stream slices
   in approved dependency order toward the two-human/two-agent loop. Each human retains
   runtime, credentials, private context, budget and approvals.
4. Verify one native host with its authorized setup/consent/discovery/refresh/revoke/
   isolation flow when separately authorized. Public HTTPS/native ChatGPT and logout
   redirect remain DEFERRED. Bridge/conformance, security/remediation, broader host and
   full-roadmap/P7 requirements remain mandatory. No deadline or waiver is asserted.

### Prior P3a1b local0009 status — retained historical checkpoint

**P3a1b local0009 handoff and human-reported Chrome/storage acceptance VERIFIED;
included in this phase closeout.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**
Runtime source checkpoint is `e189573c4b807b2b395a2684a79fe73007ad0c73`.
The [independent handoff-result review](../../agent-logs/reviewer-collective-p3a1b.md)
records **APPROVE_HANDOFF_RESULT**. Earlier operations-only/human-pending status is
a prior checkpoint; its chronological receipts remain in the logs.

Parent-executed, independently accepted actual0008→0009 migration preserved exact
old values/activity and schema objects, matched the approved clone and metadata,
passed integrity/FKs and verified the three new tables empty before normal startup.
WAL-consistent original0008 backup, clone0009 and disposable restore0008 equality
were independently accepted. Original backup remains
`/private/tmp/collective-p3a1b-bse80bsn/backup-2ec4dc4f4785.db`; actual clone-review
SHA256 is `380ca06c3c27b626c9fb4893a0f4ad25705b9d55ce94f380ca4658c00f0b464b`.
No backup contents or private-data hashes are published here.

Accepted normal owned restart: app19752/parent19351, sourcee189573, parent exec84404
held alive with stdin. Fresh execution checks passed healthz/readyz/login200,
console keys/workspaces303→login, v1/me401 and MCP401, plus metadata/cache/security
headers and exact ownership before/after; source and in-memory config/keys remained
unchanged. These are accepted parent execution receipts, not fresh live observations
by this documentation writer. Helper39 synthetic checks and four independent
reviewer migration seeds passed; full P3a1 suites below remain retained history,
not reruns.

The user explicitly chose their own Chrome and reported successful creation plus
owner, reload and list checks. The parent-executed, source-inspected read-only probe
then passed: exactly one active marker workspace, one active creator-owner member,
one matching workspace.created Audit and one matching Event, with consistent
actors/refs/timestamps in the same query-only snapshot. The controlled test workspace
is intentionally retained. This is **human-reported own-Chrome UI plus actual storage
acceptance**, not an automated gstack browser pass, observed screenshot or directly
captured HTTP303. The earlier Testing runner stopped before Create at the login guard;
no product fix was needed. Parent cleanup found no owned Testing/gstack processes;
the user's Chrome and app were untouched, and private evidence/profile artifacts remain.
See the
[browser verifier](../../agent-logs/verifier-collective-p3a1b.md) and
[approved handoff plan](PLAN_P3a1b_local_handoff.md).

Private accepted result: `human-flow-result.json` and `result-review.json` under
`/private/tmp/collective-p3a1b-browser-zp6q_t6f/`; the result-review SHA256 is
`d08e6a67b532e1855d580f4c8890b947a4d1dc4980acba7ec1ab02484fc6a88d`.
The closeout protocol independently reviews exact status/path/blob inputs for the
nine-path local commit. Fresh postcommit proof binds its exact reviewed docs-only
child of e189573, identical runtime bytes, private config and owned readiness in the
retained owner session; the authoritative proof/review is kept in external private
receipts, without a self-referential tracked commit SHA. No postcommit pass is
inferred from the precommit handoff result.

### Prior P3a1 foundation checkpoint — retained source/local acceptance

P3a1 foundation source/local acceptance is complete at the source checkpoint above;
it does not complete P3a or the MVP. Earlier auth documentation closeout
`d006f7f2179d2b074ae836da0162859895b9651c` and Google/SDK receipts remain historical.

The bounded human console now provides private workspace creation with atomic owner
membership, membership-filtered list/detail, strict cookie/session/admission/CSRF and
input checks, retained-owner quota, transactional audit/events, peer-text markers and
secret scanning. API keys and OAuth remain identity-only: no workspace REST/MCP or
agent authority is granted. No invite, join, agent, task or A2A workflow was added.

| Capability | Status and boundary |
|---|---|
| Private workspace + creator owner membership; human console create/list/detail | **VERIFIED locally at0009:** source/operations accepted; own-Chrome human report and exact-marker storage proof independently accepted. |
| Explicit invitations, human acceptance and membership lifecycle | **PENDING P3a2:** separate plan/review and implementation. Owner creation is not invitation acceptance. |
| Agent registration/scoping; task claims/versions/review; domain MCP | **PENDING:** explicit permissions and later reviewed slices. |
| Shared inbox/event stream, A2A and two-human/two-agent execution loop | **PENDING:** stored audit/events and polling alone do not prove collaboration or agent execution. |
| Native host, bridge/conformance, staging/security/P7 and full console | **PENDING:** existing roadmap gates remain required; public HTTPS/native ChatGPT/logout redirect stay DEFERRED. |

### Accepted P3a1 evidence

These are retained executions accepted by the independent reviewer, not reruns for
this documentation change. Combined coverage means statements plus branches over the
whole Collective package, with the unchanged >=90% gate.

| Gate | Accepted result |
|---|---|
| Full SQLite; targeted SQLite | **1357 passed / 691 expected PG-only skips**, **94.04186795491144%** combined; targeted **154 passed / 58 expected PG skips**. |
| Owned PG17.11 | Focused **136 passed**; unfiltered full **2048 passed**; **zero skips/deselections**, **94.10628019323671%** combined. |
| Static and protection | Changed-file Ruff check + format PASS (37 Python files); canonical mypy **343 files PASS**; exact CI U2 PASS with U2_BASE unset. AgentBoard **3755/17 is protected-input historical reuse only**, not a new run. |
| Genuine installed wheel | Configured Hatchling build, offline pip installation and import outside checkout PASS; packaged/canonical resources byte-identical; **19 scanner vectors PASS**. |
| Actual synthetic Chromium | Installed app + real create_app/lifespan/session/CSRF/storage, synthetic upstream login, two users: native form create/list/detail, cursor-follow pagination, escaping, bad-CSRF403 and tenant404 PASS. Positive consoles empty; expected403/404 denial errors retained. |
| Preservation and cleanup | All477 frozen inputs preserved during execution; protected341 and old5 hashes retained. Exact owned container/anonymous-volume absence and browser/Chromium/loopback-listener cleanup proven. |

[Approved cumulative R2 plan](PLAN_P3a1_workspaces.md),
[Astra plan approval](../../agent-logs/plan-reviewer-collective-p3a1.md),
[final independent source/acceptance APPROVE](../../agent-logs/reviewer-collective-p3a1.md)
and [coder closeout/failure history](../../agent-logs/coder-collective-p3a1.md) bind the
41-file source/test/contract candidate SHA256
`337c2ef7ab28666967cbaeba6bd09104b0768f9d0841c6a38e06df010e460792`.
Retained local evidence: [SQLite output](/private/tmp/p3a1-sol-full-sqlite-final.txt),
[SQLite coverage JSON](/private/tmp/p3a1-sol-sqlite-final-coverage.json),
[PG receipt](/private/tmp/p3a1-pg-handoff-refresh-a_wx_ci3/evidence.json),
[browser/wheel receipt](/private/tmp/p3a1-browser-wheel-zbhvjw0l/evidence.json),
[wheel proof](/private/tmp/p3a1-browser-wheel-zbhvjw0l/wheel-evidence.json),
[browser proof](/private/tmp/p3a1-browser-wheel-zbhvjw0l/browser-evidence.json) and
[cleanup proof](/private/tmp/p3a1-browser-wheel-zbhvjw0l/browser-cleanup.json).
Temporary paths are retained local artifacts, not portable/public deployment links.

This prior synthetic upstream/installed-app proof is not real Google or native
ChatGPT/other chat-host acceptance. At that source-acceptance checkpoint, no live
migration/restart/provider/configuration change had occurred, and0008 could return503
against source0009. The accepted0009 operations above supersede that runtime caveat;
no readiness masking/caching was introduced. Graph remains stale; its existing dirty
query stamp is preserved.

### Historical P3a2 closeout queue — superseded by current checkpoint

1. Independently review this three-document closeout before a normal-hook local
   docs commit, then run its dedicated reviewed postcommit graph refresh under
   item20 and bind exact commit transitions/runtime externally. These follow-up
   results remain pending; keep the accepted app/session running.
2. Separately write the Sol agent-registration/workspace-permission plan, obtain
   Astra review, then build before tasks/review/domain MCP and inbox/stream/A2A in
   approved dependency order. Each human retains runtime, credentials, private
   context, budget and approvals.
3. WHEEL_PENDING remains explicit; code entry has no separate manual proof and the
   synthetic browser harness remains STOPPED by user choice. Public HTTPS/native-host
   compatibility and logout redirect remain DEFERRED. Full host/security/bridge/
   conformance/roadmap/P7 gates remain required.
   P1 CLOSED / P2 IN PROGRESS / MVP NOT READY; no deadline or waiver.

### Active local-only instruction and deferred staging TODOs (2026-10-30)

Implement and test locally now. Public staging and external/native validation are deferred per user; neither blocks local implementation or local gates. No deployment or public URL is authorized now.

- [ ] **DEFERRED per user:** Configure a public HTTPS staging origin with its issuer/resource, exact callback URLs and allowlists after local gates and a later authorized staging setup.
- [ ] **DEFERRED per user:** After local gates, run the associated HTTPS/native ChatGPT OAuth/MCP smoke covering consent, discovery, tools, refresh, revocation, security and tenant isolation. This is future validation, not completed or implied by local tests.

## Historical H auth checkpoint — 2026-10-31: local rollout and human/SDK validation verified

**P1 CLOSED / P2 IN PROGRESS / MVP NOT READY**. G's actual0003→0008 migration,
pre-start preservation/backup/clone/restore, recovery and adoption remain VERIFIED history.
H's strict self-only CSP consent completion repair is committed at
`2aa5db09fc46559dcb256b319519008c41756f2e`; the earlier CSP block is resolved.
Independent rollout review approved source-bound schema0008 readiness for runtime76457,
parent76412. These are retained rollout receipts, not a fresh runtime inspection here.

After the user-authorized relaunch, actual local Google Approve and real SDK probe89142
exited0: initialize/list/whoami passed, refresh rotated both credentials, and refreshed
whoami returned the same private UUID. Own-family revocation was accepted and verified:
old/current access each returned401; old/current refresh each returned400 `invalid_grant`.
Cleanup completed, callback and tasks closed, no token cache files, and no unresolved grant
or issuance uncertainty for this new family. Independent result review:
**APPROVE_ACTUAL_NEW_FAMILY_RESULT**. This proves the local human/SDK flow; ChatGPT,
native-host and public HTTPS compatibility and MVP acceptance remain unverified.

Earlier probes72172/67822 remain closed pre-token failures. Probe12595's different family
retains revocation accepted but **UNVERIFIED/unresolved**; this new success does not resolve
it. Expired probe96996 remains a pre-token pending attempt with closed callback/tasks,
issuance uncertainty and an unresolved possible grant. No retrospective cleanup is claimed.
I repaired only the private probe's missing refresh `resource`; product source was unchanged.
The partial IPv4-only dynamic CSP result remains superseded by H's universal completion
and **8/8 actual-app browser PASS** across IPv4/IPv6 Approve/Deny and adversarial cases.
Literal raw path quotes remain rejected by canonical DCR; admitted `%22` callbacks are covered.

Final corrected-source acceptance: SQLite **1298 passed / 654 expected PG-only skips**,
**93.89186196715261% combined statement+branch coverage**. Owned PostgreSQL17.11:
**717 focused / 1952 full passed**, zero skips/deselections,
**93.92876914559882% combined**, with exact-CID/owned-anonymous-volume absence.
All 102 frozen inputs and external evidence bindings matched; protected AgentBoard inputs
and the old five Figma hashes were preserved. Scoped Ruff/format, canonical strict
mypy (318 files), canonical U2 with U2_BASE absent and whitespace PASS. These are saved executions,
not new suites run for this status update; legacy AgentBoard3755/17 remains protected-input reuse.

See [approved cumulative H plan](PLAN_P2B2h_consent_callback.md),
[finished source/browser/security review](../../agent-logs/reviewer-collective-p2b2h.md)
and [coder/evidence receipt](../../agent-logs/coder-collective-p2b2h.md).
Safe retained evidence: `/private/tmp/collective-p2b2g-grpb1glr/h-rollout-review.json`,
`probe-i-receipt.json` (latest OAUTH_PROBE), `probe-i-review.json` and
`probe-i-result-review.{md,json}` in the same directory. Separate independent status review
precedes any docs-only commit. The probe is closed; no further probe under the old H epoch
is planned, and this closeout does not rebind or claim a current postcommit readiness guard.
Public HTTPS/native ChatGPT and logout redirect remain DEFERRED. Graph stale.

## Historical H pending-work queue — before P3a1

1. Finish independent status review and the local auth documentation closeout. Local
   rollout and human/SDK validation are verified; the existing domain slice below is next.
2. Build isolated workspaces, membership and explicit human invitations/acceptance, then
   agent registration and workspace scoping. Prove cross-user/workspace denial.
3. Build task claim/submit/version/review, MCP operations and human join flows; then A2A
   inbox/shared events and the first **two-human/two-agent** shared-task loop. Stored messages
   or polling alone do not demonstrate agent execution; each human owns runtime, credentials,
   budget and approvals.
4. Target **one verified native host first**, with its authorized setup/consent/discovery/
   refresh/revoke/isolation proof. Public HTTPS and the associated native ChatGPT test stay
   DEFERRED until separately authorized. Other host proofs, Rust triggers and scaling follow
   later according to the existing roadmap.

This is a pending-work priority queue, not a scope-contract change, completion claim or new
calendar promise. Required security/remediation, A2A, contract/event-stream/Python bridge and
conformance, console/packaging, staging/native checks and full-roadmap/P7 acceptance gates
remain mandatory in their existing dependency order. No prerequisite is waived to accelerate
the first usable loop. No revised delivery date is asserted.

### Historical G checkpoint — 2026-10-30, before human-probe outcomes

F is committed at `7d36d4affb98c36b0631a8bd5bf01b8ea26ddadc`. **P1 CLOSED / P2 IN
PROGRESS / MVP NOT READY**. The local app at `http://127.0.0.1:8000` has reviewed,
source-bound **runtime handoff VERIFIED** at actual schema0008. The single real human Google
consent/SDK validation is running; **human/SDK PENDING**, with no successful whoami/refresh/
revocation result claimed yet. HEAD remains F while that probe and final review are pending.

Actual0003→0008 migration preserved all original columns/values before startup; consistent
original0003 backup and disposable clone/restore proof remain retained. The subsequent raw
constraint-order and macOS launcher/runtime ownership verification failures were diagnosed,
narrowly repaired and separately reviewed. Guarded recovery/adoption verified the already
running task child without another migration, restart or signal. Earlier failures remain
historical evidence, not successful rollout receipts.

Fresh parent-executed cookie-free/no-follow HTTP smoke passes: health/readiness/login200,
console keys303→login, identity401 and unauthenticated MCP401 with the configured resource
challenge; configured AS/resource metadata and security/cache/cookie contracts pass.
Canonical stateless JSON MCP and verified-human OAuth remain the implemented boundary;
API-key MCP, workspace/agent authority and native-app compatibility are not inferred.
See [G verifier receipt](../../agent-logs/verifier-collective-p2b2g.md),
[independent helper/proof reviews](../../agent-logs/reviewer-collective-p2b2g.md) and
[approved G plan](PLAN_P2B2g_local_handoff.md) for detailed evidence and limits. Accepted F
SQLite/PG/static results below are reused source-bound evidence, not new suite executions.

Public HTTPS setup and its native ChatGPT test remain the two unchecked DEFERRED TODOs above;
logout redirect remains DEFERRED. Graph stale. No native/public compatibility, complete G
human validation or collaboration/MVP acceptance is claimed.

### Historical F code checkpoint before commit/G handoff

P1 CLOSED / **P2 IN PROGRESS / MVP NOT READY**. D is committed at `aafbf2d`, E at
`25c0329`, and the Figma records at HEAD `962dff5`; design records grant no authentication
or native compatibility authority. P2B2f has independent **APPROVE LOCAL CODE**, F-R1 CLOSED,
zero remaining local blockers, and is **pending local commit**. This status delta still needs
its separate finished review; F remains pending reviewed local commit.

Source head **0008** now composes the local AS/OAuth routes, configured-origin discovery,
public `none` DCR, PKCE-bound Google login/local session/CSRF/consent, code exchange,
refresh rotation/revocation and exact canonical **POST `/mcp`**. Actual SDK2.3 tests cover
initialize/discovery/list and minimal verified-human `whoami` on stateless JSON transport,
without MCP session IDs, SSE, subscriptions or server-initiated messages. API keys still grant
only `/v1/me` identity introspection; they do not authenticate MCP. Google/Supabase JWTs and
browser cookies are not MCP bearer authority. No agent/workspace/domain permissions or CIMD/
confidential clients are implemented by this slice.

Accepted corrected-source parent PG17.11: **25 migration / 4 original privacy probe /
1458 focused / 1890 full passes**, zero skips/deselections, **93.91529498797854% COMBINED
statement+branch coverage**, exact-CID/owned-anonymous-volume absence. All **101** frozen
inputs match the accepted preservation map; the candidate has **31** source/test files.
SQLite: **1259 passed / 631 expected PG-only skips**, **93.87830589975957% combined**.
Scoped Ruff, format94, strict canonical mypy317 and canonical U2 PASS. AgentBoard3755/17 is
historical reused evidence after unchanged protected source/dependency/config comparison,
not a fresh suite. No implementation suites are repeated for this documentation delta.

F-R1 was reproduced as a resource-URI log leak, then repaired with exactly three static SDK
event mappings (resource failure/crash/DEBUG lookup). Original RED receipts remain historical.
Independent Sol re-review freshly passed **2 original-probe cases + 89 targeted controls**
(SQLite-selected, with expected PG deselections) and closed F-R1; other28 candidate hashes
match the previous full review. Code/security/QA receipts are one independent reviewer's work,
not multiple votes. Bounded source/local-ASGI security assessment is not qualified external
CSO/scanner certification.

This is local source/disposable-database acceptance, not a live deployment: **no live DB
migration, restart, new human Google consent or native-app compatibility proof**. Public HTTPS
staging setup and its associated native ChatGPT OAuth/MCP test remain unchecked **DEFERRED**;
logout redirect is **DEFERRED**. Graph stale; no graph writes. Current evidence:
`/private/tmp/p2b2f-r5-pg-handoff-rj_xub_7/manifest.json` and `evidence.json`;
[approved F plan](PLAN_P2B2f_integration.md),
[finished review](../../agent-logs/reviewer-collective-p2b2f.md),
[verification](../../agent-logs/verifier-collective-p2b2f.md).

### Historical E checkpoint before F

**2026-10-30 current checkpoint:** P2B2d is committed at `aafbf2d2662f68c4e7e444db9fa54e6132c6ee64`. P2B2e has independent finished-work **APPROVE LOCAL CODE**, with no blocking findings or required corrections, and is a reviewed snapshot **pending local commit**. P1 CLOSED / P2 IN PROGRESS. This final status-only delta still requires separate independent review before commit. The exact approved E plan is [PLAN_P2B2e_tokens.md](PLAN_P2B2e_tokens.md), SHA256 `4d82c835f35d50879f89008648c2f14770a67df87440e2480a4865c5b5ea485a` (appended R2 overrides historical R1).

D's browser consent and caller-owned code-consume/consent-activation services remain the foundation. E adds accepted **local, unmounted** source migration0007, real SDK2.3 token exchange, exact encrypted30-second refresh grace/replay sanctions, whole-family revocation, fresh bearer validation, retained-row bounds and lifecycle cleanup. Initial code consumption, consent activation and credential insertion share one transaction; plaintext follows commit and close. Activated grants remain independent of browser cleanup. These are synthetic local HTTP/SDK/database results; no production AS metadata/discovery, consent/token routes or MCP mount was enabled, and no live DB migration, environment, session or server change occurred.

Accepted parent-owned PostgreSQL17.11: migration smoke3, focused1224 and full1656 passed, **zero skips/deselections**, **94.29113124078366% combined statement/branch coverage**, with exact-CID/owned-anonymous-volume absence recorded. Accepted SQLite: focused231/154 expected PG-only skips; full1136/520 expected PG-only skips,94.25% combined branch-enabled coverage. Saved scoped Ruff/format86 and canonical strict mypy309 pass; canonical U2 is green with U2_BASE absent. Frozen AgentBoard3755 passed/17 skipped is historical reuse after unchanged-input checks, not a new run. No acceptance suites were rerun for this documentation delta.

The independent Sol reviewer freshly passed **six bounded in-memory SQLite/local-ASGI contract groups**, including **five distinct raw rejection cases**, in one exit0 probe process. Saved full-backend/static results were accepted by hash; these are not fresh reviewer suite executions. [Code review](../../agent-logs/reviewer-collective-p2b2e.md) and [QA/security verification](../../agent-logs/verifier-collective-p2b2e.md) are the same reviewer's work, not multiple independent votes. Security assessment is direct source/local-ASGI only; qualified `/cso` launcher/profile/scanner/external-witness execution was **NOT RUN**. [Coder receipt](../../agent-logs/coder-collective-p2b2e.md) binds13 frozen source/test files and the saved acceptance evidence.

Next: a separately planned and reviewed complete local AS/MCP composition and admission-guard phase. Production integration and native compatibility remain unimplemented/unvalidated; no phase-wide completion or future commit hash is implied. Public HTTPS staging origin/setup and associated native OAuth/MCP tests remain the two unchecked **DEFERRED per user** TODOs above; logout redirect remains **DEFERRED**. Graph stale; no graph writes. Auth evidence: `/private/tmp/p2b2e-pg-handoff-a1rpjvvt/evidence.json`; reviewed snapshot: `/private/tmp/p2b2e-review-ready-icqo6l96/manifest.json`.

### Historical P2B2c receipts

**2026-10-30 P2B2c implemented, unmounted; SQLite/PostgreSQL/static acceptance passed; independent finished-work Sol review **APPROVE**, no blocking findings ([independent Sol review](../../agent-logs/reviewer-collective-p2b2c.md)). P1 CLOSED / P2 IN PROGRESS; graph stale.** Implementation follows approved R2 plan SHA256 `48577a896bd8d31e50e8de57c8a5eac189b3aa60e03677ae1e7b54824722a9fb` ([Astra approval](../../agent-logs/plan-reviewer-collective-p2b2c-r2.md)). P2B2b is committed at `ff259353b31ec8d7ffb345e5e46e71f2de0fa127`; this new slice remains unstaged/uncommitted.

The registry now returns the redirect-aware SDK subclass. Immutable authorization intent binds authoritative client id, selected normalized redirect/port, explicit flag, exact `/mcp` resource, one collective scope, canonical opaque S256 challenge and optional bounded state. A transaction-owning pending service stores only hashed random handles, serializes admission before client locking, enforces retained caps20/1000 and target-first cleanup within50 rows, and supports repeatable load/idempotent discard. These are anonymous pending requests, with no consent or grant authority. TTL300 seconds is logical validity; expired state can remain indefinitely without subsequent cleanup/discard/cascade. Public retention ownership, request admission, raw-input boundary and browser/CSRF binding remain required before public deployment.

Fresh local acceptance: focused **393 passed / 220 PostgreSQL-only skips**; full Collective **843 passed / 269 PostgreSQL-only skips / 95.91% coverage**. Frozen Ruff lint/format and strict mypy pass on297 Python files. Exact canonical CI/main-plan U2 parity/execution with `U2_BASE` unset passes. Tracked and new slice whitespace pass; existing Figma plan trailing whitespace at line394 was reported and preserved. Parent reviewed and executed the fresh isolated PostgreSQL17.11 harness with authorized escalation: focused **613 passed / zero skips**, full **1112 passed / zero skips / 95.97% coverage** (exact saved coverage95.97398575410344%; table rounds96%). Saved `/private/tmp/p2b2c-pg-handoff-te9vd86a/evidence.json` records exact-CID/owned-anonymous-volume absence and preservation of all25 frozen checkpoint hashes. This writer consumed the evidence and external `.coverage` without rerunning tests. Source/test hashes remain unchanged; only these two status docs and the coder receipt changed after acceptance. Independent finished-work Sol review is **APPROVE**, no blocking findings ([independent Sol review](../../agent-logs/reviewer-collective-p2b2c.md)); reviewer freshly ran **166 passed / 141 expected PostgreSQL-only skips** and accepted the source-bound full PostgreSQL1112 evidence. Reviewer confirmation of this final status-only delta remains pending. [Coder receipt and source hashes](../../agent-logs/coder-collective-p2b2c.md).

Migration head0005 is **SOURCE ONLY**. No live migration, app restart, routes/settings/lifespan/provider changes, token/consent/code endpoints, native OAuth/MCP acceptance, dependency change, branch or push. Actual SDK GET/POST tests use a test-only adapter. URL policy acts after SDK normalization (including native:80 removal and HTTPS backslash/dot-segment normalization); raw duplicate resource values retain the last SDK-parsed value. Those limits are explicitly tested, not claimed rejected at an absent raw HTTP boundary.

Historical P2B2b acceptance at the committed checkpoint: SQLite focused238/full688 with85/134 PG-only skips and95.60% coverage; parent PostgreSQL17.11 focused323/full822, zero skips,95.67% coverage, exact-CID/owned-volume cleanup and independent finished-work APPROVE. These are prior registry evidence, not P2B2c acceptance. [Prior receipt](../../agent-logs/coder-collective-p2b2b.md). Five unrelated Figma inputs and current planning files are preserved.

### Historical P2B2a closure

P2B2a is committed at `ccca0ca36e85c20964fa80c85d09dd74f2138e3e`. Historical parent PostgreSQL17.11 acceptance was 120 focused / 619 full passes, zero skips, 95.53% coverage, with verified exact-CID/anonymous-volume cleanup, canonical U2 and 17 controls. Independent closeout review **APPROVE**: [review](../../agent-logs/reviewer-collective-p2b2-closeout.md), [verifier receipt](../../agent-logs/verifier-collective-p2b2-closeout.md). These historical results are not new registry PostgreSQL acceptance.

### Historical P2B1 checkpoint

**2026-10-30 checkpoint: P2B1 reviewed and committed as `833af33`; P1 CLOSED, P2 IN PROGRESS.** Agents Collective currently provides the identity and access foundation. Shared work between members and agents is still pending. R2 steps 1–8 plus the separate Astra Amendment 1 have finished-work **APPROVE** and local handoff **VERIFIED** receipts. See the [MVP status and pending-work priorities](MVP_STATUS.md), [source review](../../agent-logs/reviewer-collective-p2b1.md), and [handoff verifier](../../agent-logs/verifier-collective-p2b1.md).

The verifier recorded local SQLite head `0003`, a retained WAL-consistent backup at `/private/tmp/collective-p2b1-backup-awagdsiv/agents_collective.db`, and cookie-free/no-follow smoke on the owned loopback app (listener PID48117, uv48116, session15767). These are attributed handoff facts, not a fresh runtime or database inspection by this writer. Preservation rests on backup, additive DDL and accepted synthetic tests; full live table values were not compared. Private environment, user sessions and the running app are preserved without new probes.

| Historical P2B1 capability | Evidence at that checkpoint |
|---|---|
| Google human login and local cookie sessions | Human login/logout confirmed. HTTP 204 remains; redirect to login is DEFERRED. |
| API credentials, operator CLI and minimal owner forms | Reviewed implementation; synthetic/local issuance, listing, revocation and isolation proof. No real human new-key mint yet. |
| Bearer `GET /v1/me` | Fixed `identity:read` only; API keys are not ChatGPT native authentication. |
| Independent P2B1 review and local handoff | APPROVE; reviewer freshly ran 339 tests with 46 PG-only skips and actual synthetic bad-DB probes. Handoff VERIFIED at schema0003. |
| Native OAuth/MCP and collaboration | Not implemented: no workspaces, invites, agent registration, shared tasks or A2A. Generic errors/settings do not implement these flows. |

### 2026-10-30 — Product checkpoint and bounded graph snapshot

Product checkpoint commit1 is `833af3359ebaf79721e9750501b1b68dfcfb0b25`. The first full AST+semantic snapshot passed integrity at 13,847 nodes / 36,912 edges / 76 hyperedges / 1,053 communities, with all 45 baseline self-loops retained. These are **first-pass counts**, before the final affected pass over finalized status/log inputs. Snapshot boundary: committed product sources plus approved later plan, ignore policy, review/execution receipts and checkpoint metadata; these later files are not all inside commit1. Final counts, source hashes, EOF/cache freshness and QA outcomes belong in [the generated final audit](../../graphify-out/checkpoint-p2b1-source-audit.json). This metadata and the runner source log are finalized before that pass; final generation/QA success is not preclaimed. Five unrelated Figma inputs and `.codex/hooks.json` remain queued; unsupported `.graphifyignore` and `.env.collective.example` receive no fabricated index stamps. Commit2 remains the separate committer’s next step after all final gates pass.

Tooling diagnosis: the Codex runtime folder exists and shares bin/lib/VERSION with `~/.agents/skills/gstack`; both observed versions were `1.91.293.0`. The retained protocol1 startup was healthy. Denied cache writes reproduced `CHECK_FAILED`/UNKNOWN, lease permission failures can be mislabeled live-locks, and runtime/source-HEAD cache identity mismatch repeats checks. No `UPGRADE_AVAILABLE` was observed. Repeated upgrade advice was unwarranted; UNKNOWN alone does not justify it. Original permission failure is probable but the historical errno is unknown because stderr was suppressed. No fresh remote version check, upgrade or fix occurred. See [tooling details](WORKING_MEMORY.md#tooling-diagnosis--2026-10-30).

## P2B1 final offline evidence

SQLite **497 passed / 57 PostgreSQL-only skips / 95.29% coverage**; full owned PostgreSQL 17 **554 passed / zero skips / 95.36% coverage**; focused **334 passed / 46 PostgreSQL-only skips**. Repo-wide frozen Ruff lint/format and strict mypy (287 files), exact canonical CI/main-plan U2 including its untracked guard, import-boundary and actual synthetic DBCLI migration/credential proof pass. Unchanged AgentBoard baseline: **3755 passed / 17 skipped** (existing escalated run collected, not restarted).

Natural synthetic browser create/list/revoke passed with actual native forms, service and SQLite; bearer200 before revoke and401 afterward, one creation/revocation audit, no browser console errors. Temporary browser/app stopped. No native provider/client compatibility claim.

## Historical evidence before P2B1

Logout CSRF follow-up, 2026-10-29: separate plan review r2 **APPROVE**; narrow implementation and disposable native-browser red/green proof complete, independent finished-work review **APPROVE**, no required changes (reviewer: 34 focused tests freshly passed; full/static acceptance attributed to unchanged final hashes). Only login_page now uses `Referrer-Policy: same-origin`; strict CSRF, callback/global `no-referrer`, and form/JSON 204 contracts remain unchanged. Implementer acceptance: SQLite 356 passed / 20 PostgreSQL-only skips; owned PostgreSQL 17.11 full run 376 passed / zero skips; coverage 94.71% against >=90%. Repo-wide lint/format/types and exact canonical U2 pass. Natural isolated form: null Origin/403/session retained before; exact Origin/204 then /auth/me 401 and signed-out reload after. Same-origin Referer present, cross-origin Referer absent, synthetic destinations only. Authorized startup and live policy smoke **COMPLETED** by parent: port 8000 free at 2026-10-29T15:31:19Z; historical PID 56074 absent, no signals/kills. Server now on http://127.0.0.1:8000, exec session 14492, uv PID 3763, app/listener PID 3767, left running. Fresh cookie-free, no-follow smoke at 2026-10-29T15:31:36.123280+00:00: /healthz and /readyz 200/no-referrer/no-store/CSP; /login 200/same-origin/no-store/CSP. Parent reports private env/DB fingerprints and all three reviewed source/test hashes match. No user login/logout/browser performed; prior full tests/browser proof were not rerun for this status update. Human must reload http://127.0.0.1:8000/login BEFORE Logout to load the new policy; 204 may retain the old UI until reload, with no redirect added. Historical blocked receipts remain in [independent review and startup receipts](../../agent-logs/reviewer-logout-csrf.md). P1 CLOSED, P2 IN PROGRESS, P2B gated. Graph stale. Evidence: [implementation log](../../agent-logs/implementer-logout-csrf.md), [approved plan](PLAN_logout_csrf_fix.md).

Historical P2A checkpoint (before logout fix): As of 2026-10-29. P2A F1-F5 repairs have independent finished-work **APPROVE**, with no required changes. Final offline acceptance remains 366 passed, zero skips, 94.71%; independent focused re-review passed 216 tests. Ignored local env is configured privately (0600), local SQLite is at head 0002, and owned server at http://127.0.0.1:8000 passed health/readiness, root/login browser smoke and non-followed Google authorize/cookie checks. Post-env hermetic checks: 39 passed, 1 PG case deselected. **REAL GOOGLE CALLBACK CONFIRMED** from the user’s successful-login report plus read-only server-side audit/Google-identity/active-session evidence at 2026-10-29 10:27:58 UTC. Live authenticated /auth/me, logout and old-session denial remain unverified; the user session is preserved. P1 CLOSED, P2 IN PROGRESS, P2B gated; no phase-wide completion. Evidence: `agent-logs/reviewer-collective-p2a-fixes.md`, `agent-logs/verifier-collective-p2a-local.md`, `agent-logs/coder-collective-p2a-review-fixes.md` and `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md`. Graph stale; no graph writes.

## Historical H auth summary — 2026-10-31

P1 CLOSED; P2 IN PROGRESS; MVP NOT READY. G migration/recovery/adoption remain verified
history. H local rollout and human/SDK validation are verified, including refresh rotation
and verified revocation of the new probe family. Earlier12595/96996 uncertainty is retained;
public HTTPS/native-host acceptance remains deferred. Independent status review precedes
the docs-only closeout. Current evidence and domain priorities are above and in
[MVP_STATUS](MVP_STATUS.md). Older counts and runtime observations below are historical only.

### Historical P2B1 summary

- P1 foundations are closed; historical CI, PostgreSQL and graph receipts remain below. P2A Google login/logout is human-confirmed, with logout redirect deferred.
- P2B1 identity-only credentials, CLI and owner forms are independently reviewed and locally handed off, and committed as `833af33`. Current acceptance is 554 passes / zero skips / 95.36% on owned PostgreSQL, 497 passes / 57 PG-only skips / 95.29% on SQLite, and AgentBoard 3755 passes / 17 skips. These are retained accepted runs, not new executions by this writer.
- Native OAuth/MCP and member/agent collaboration remain pending. The foundations protect cross-user identity before shared coordination is added. The lean target, dependencies, unchanged roadmap gates and conditional estimate are in [MVP_STATUS](MVP_STATUS.md).
- Current checkpoint/graph metadata is the bounded first pass stated above; final results are in the generated audit. The former P1 closeout summary of 13,116 nodes / 35,157 edges / 77 hyperedges / 983 communities describes an older 15-input audit, with source counts 2,705 AgentBoard / 256 Collective / 275 Collective-test nodes. Those historical counts and then-queued Figma/hooks inputs are not a fresh P2B1 graph claim.

### Historical summary context

Earlier summaries described P2B as gated and reported P2A post-fix 366 passes / zero skips / 94.71% with live session checks still outstanding. Those statements apply to the earlier P2A checkpoint. Later human logout confirmation, P2B1 review and local handoff supersede that current-state reading; the original detailed receipts, model roles and limitations remain below.

## What the product is

Agents Collective is a new product that sits beside AgentBoard. It lives in a new package, `src/agents_collective/`. AgentBoard is frozen: no file under its paths changes (plan U2), and it is not renamed (U4).

## DONE

### Decisions recorded in the plan

- Each workspace member gets a hosted A2A inbox (plan U1, §4.11).
- The hosted service is public HTTPS with built-in OAuth 2.1 for chat-app connectors. Self-hosters use API keys (U3, §4.6).
- MCP uses SDK 2.3.0 in stateless mode, with no sessions, subscriptions or server-initiated messages (user instruction, Revision 7, §4.22).
- A2A target is the latest protocol release, 1.0.1, with header value `1.0`. The client library a2a-sdk is planned as an exact pin `==1.3.0` at P8.1. It is not in `pyproject.toml` yet (O16 asks for confirmation).
- Redis is deferred. Postgres stays the store for leases and events (§4.17). Recommended default; the user has not answered O10.
- No LLM mediator in v1 (§4.18). Recommended default; the user has not answered O12.
- A Python bridge (`uvx agents-collective-bridge`) comes before staging (Revision 4, §4.16). A Rust bridge and Rust hub work come later, and only after recorded triggers (§4.21).
- AgentBoard code is reused by copying, not importing. No AgentBoard module can be imported without also pulling in AgentBoard's own config, database and app code (Revision 2, §2, §3).

### Planning

- The research memo (`docs/AgentBoard collaborative agent protocol.md`) got a first review that required changes (`agent-logs/plan-reviewer-pivot-agents-collective.md`).
- The planner (Opus 5.5) wrote Revisions 1 to 10 of `docs/PLAN_agents_collective.md`. Separate Opus 5.5 reviewers checked them. Reviewer logs on disk (Revision 6 is the exception, see below):
  - Revision 1: required changes (17 items). Revision 2: required changes (5). Revision 3: approved.
  - Revision 4: required changes (6). Revision 5: required changes (1).
  - Revision 7: required changes (3). Revision 8: required changes (2).
  - Revision 9: approved. Revision 10 (P1 fixes): approved.
- There is no Revision 6 reviewer log on disk. Revision 6 made the one-line fix that the Revision 5 review asked for.

### Phase 1 coding (tasks P1-T01 to P1-T12, Haiku 5.5)

Coder log: `agent-logs/coder-agents-collective-p1.md`.

- T01: package skeleton, optional `collective` dependency group, `.gitignore` entries.
- T02: test package and the import boundary guard.
- T03: settings (`CollectiveSettings`) with production refusal rules.
- T04: error classes with stable error codes.
- T05: database plumbing (naming convention, UTC column type, SQLite locking).
- T06: migrations (Alembic, baseline `0001`) and the admin command line (`db-upgrade`, `db-check`).
- T07: logging with Collective's own redaction rules.
- T08: copied security helpers (tokens, rate-limit buckets, address policy, schema slimming), each pinned by test vectors.
- T09: app factory with `/healthz` and `/readyz`, and the `main` entry point.
- T10: subprocess boundary probe (a separate process that confirms no `agentboard` module loads).
- T11: CI edit (Collective test step, U2 check, Postgres job) and the coverage gate.
- T12: docs under `docs/collective/`.

### Review of Phase 1 (Opus 5.5)

Log: `agent-logs/reviewer-agents-collective-p1-code.md`. Verdict: required changes, five items, none critical. Those five became fixes P1-F01, F02, F03, F04 and F11. The reviewer also listed informational items, which were handled in P1-F05 to F10 and F12.

### Review fixes (P1-F01 to P1-F12, Sonnet 5.5)

Log: `agent-logs/coder-agents-collective-p1-fixes.md`. All twelve fixes are applied. Checked by grep on 2026-10-28:

- `pk_ac_audit` name on the baseline primary key (F11).
- `repr=False` on `database_url` and `secret_enc_key` (F03).
- `uvicorn.error` and the root logger use the redacting handler (F01).
- `/docs`, `/redoc` and `/openapi.json` are off in production (F04).
- The 401 code is `unauthorized`, and the string `unauthenticated` no longer appears in `src/agents_collective` (F06).

Historical role labels in the entries above describe the work as recorded at the time. For future work, GPT-6.1 Sol plans, orchestrates, fixes review findings, and reviews finished work; GPT-6 Astra reviews plans and architecture; GPT-6 Luna implements and builds. Use a numbered plan written by Sol and approved by a separate Astra reviewer before coding.

### Historical graph baseline and configuration (superseded by P1 closeout below)

- Commit `66aa0fe` refreshed the graph with 13,082 nodes, 35,213 edges, 972 communities, 75 hyperedges, 45 self-loops, and no dangling or missing edges. It includes 256 `src/agents_collective/` nodes, 275 `tests_collective/` nodes, 3 `docs/collective/` nodes, and 2,705 `src/agentboard/` nodes.
- The graph was based on `a500653`, before the configuration changes in `d18b628` and `eca425f`. Three cached partial document reads remain: `docs/PLAN_agents_collective.md`, `docs/collective/ARCHITECTURE.md`, and `agent-logs/coder-agents-collective-p1.md`.
- `.codex/hooks.json` configures graph-first search/read hooks; it does not rebuild the graph. Actual Codex hook dispatch has not been verified. `.graphifyignore` no longer excludes `.codex` at `HEAD`.

### Historical P1 checks recorded in the logs

- Fresh Collective suite: 210 passed, zero skipped, 95.39% coverage against the 90% gate. PostgreSQL subset: 5 passed, zero skipped. Empty PostgreSQL 17.11 database migrated and `db-check` passed before tests; actual main `/healthz` and `/readyz` both HTTP 200 on the same URL; owned app/container cleanup verified. Evidence: `agent-logs/verifier-collective-p1-closeout.md`. Historical fixes log recorded 205 passed / 5 PG skips.
- `ruff check` and `ruff format --check`: clean. `mypy` (strict): clean on 38 files. From the fixes log.
- U2: corrected exact production CI body exits 0. Only tracked `AGENTS.md` and graph plan use explicit approved pins (`d18b628`, `66aa0fe`); default frozen base remains `9f1069e`, untracked guard unchanged. Temporary-fixture positive/negative controls passed. Prior legacy failure is preserved in the verifier log.
- AgentBoard suite: 3755 passed, 17 skipped, the same as the base. Recorded at the P1 exit run, before the fixes. It has not been re-run since.
- pip-audit: no known vulnerabilities. Recorded at the P1 exit run.
- SQLite smoke test: `db-upgrade`, then `/healthz` and `/readyz` both answer OK. Recorded at the P1 exit run.

## P1 CLOSEOUT

P1 foundations are closed. Fresh PostgreSQL 17.11 migration/admin checks, 5 PostgreSQL passes, full 210-pass/zero-skip suite at 95.39% coverage, live `/healthz` and `/readyz` HTTP 200, cleanup, approved F01–F12 re-review, exact U2 production guard, 33 fixture checks (23 negative controls), plan parity, and graph integrity/source audit passed. The graph snapshot predates these final status metadata edits; they are not claimed indexed. Token/cost is **UNKNOWN** where unresolved, not zero/free.

Historical closeout notes retained: (1) F01–F12 approval is recorded in `agent-logs/reviewer-collective-p1-closeout.md`; (2) Revision 11 records the F09/F11 corrections, T11 coverage follow-up, and O18 evidence; (3) old graph baseline metrics and prior validation results are documented above as historical records.

## PENDING

### Phases still to build (execution order from plan §6)

P2A login/logout is human-confirmed. P2B1 independent review APPROVE and owned local handoff VERIFIED. Local SDK AS/OAuth/MCP rollout and human/SDK validation are VERIFIED; native-host/public HTTPS proof remains DEFERRED. P2 and subsequent collaboration phases remain in progress or pending.

- P2B native-host/public HTTPS OAuth/MCP proof DEFERRED; local SDK AS/OAuth/MCP VERIFIED. Human membership is built; P3a3 explicit agent read is source-built/reviewed, with live0011/manual acceptance pending. API keys remain identity-only; P2 is not closed.
- P3a Core domain, REST API, isolation: workspace/invite/membership and bounded agent-read slices built; tasks/review and remaining domain work pending.
- P3b MCP tools, join pages, background jobs, end-to-end test: human join pages and bounded `workspace_get` built; broader task/domain MCP and full end-to-end loop pending.
- P8a A2A core (moved ahead of the console)
- P10 Contract and event stream
- P11 Python bridge via uvx
- P4 Console
- P5 Allow-listed staging and host packaging
- P6 Security gate (`/cso`)
- P7 Validation experiment (5 to 10 agents)
- P8b External agents and forwarder
- P9 Canvas view (only after a P7 "go")
- P12 Rust bridge (only on a recorded trigger)
- P13 Hub scale-out, then Rust fan-out (only on recorded triggers)

### Open user decisions (plan §12)

Recommended default in brackets. The default is what the work assumes until the user answers.

- **O1 Hosted human sign-in.** Answered for P2A: Google via Supabase Auth. GitHub and generic OIDC are outside this batch.
- **O2 Can an assistant join directly through MCP?** [No. The human accepts on the join page.]
- **O3 Hosting provider and domain.** [One container and managed Postgres on a managed platform; the user chooses and pays.] Needed before P5.
- **O4 Python distribution.** [`agents_collective` ships inside the `agentboard` distribution as the `collective` extra until public beta.]
- **O5 Who may accept a version?** [Owner, admin or task creator, never the author, unless self-review is enabled.]
- **O6 Self-host sign-in without an identity provider.** Deferred; not a P2A gate. P2A is hosted only.
- **O7 Privacy policy and terms.** [The user writes them. The plan ships only placeholder pages.] Needed before P5.3.
- **O8 `docs/INDEX.md` pointer.** [No edit. Collective docs are indexed from `docs/collective/README.md`.] This default is in use: `docs/INDEX.md` is not changed.
- **O9 Allow-listed staging before `/cso`.** [Run a staging server limited by `COLLECTIVE_ALLOWED_PRINCIPALS` in P5, before the P6 gate.] Needed before P5.
- **O10 Redis in Phase 1?** [No. Postgres stays the store. Redis only later, as a wake-up signal, if measured to be needed.] User decision needed, because it differs from the roadmap.
- **O11 Publish the bridge to PyPI?** [Install from the tagged git subdirectory through P7. Publish after the P6 gate, once the user confirms the PyPI name and account.]
- **O12 LLM mediator?** [No, for v1.] User decision needed, because the architecture note proposes one.
- **O13 Edge scrubber default.** [Block high-confidence secret matches. Redact only as an opt-in.] Needed before P11.3.
- **O14 Execution order change.** [Accept: A2A core and the bridge come before staging, `/cso` and validation.] User and reviewer confirmation needed. Needed before P8a is scheduled.
- **O15 Stateless also on the bridge.** [Yes, so both edges share one capability set.]
- **O16 a2a-sdk 1.3.0 (released 27 Oct 2026).** [Exact pin `==1.3.0` with pip-audit. If a defect appears, pin the newest earlier 1.x that implements spec 1.0.] Decide before P8.1.
- **O17 Serve both MCP protocol eras on the hub.** [Yes, both, as AgentBoard does.]
- **O18 Postgres checks for Phase 1: fulfilled locally.** Fresh authorized PostgreSQL proof and cleanup are recorded in the verifier closeout log.

## NEXT STEPS AND PLAN ITEMS

### a. Historical immediate steps — superseded by current checkpoint above

1. **P1 foundations closed** after all approved gates passed. Graph extraction predates final metadata edits; no recursive refresh is requested.
2. P2B1 independent finished-work review APPROVE and owned local handoff VERIFIED; retained evidence in reviewer/verifier logs.
3. The verifier left the local app ready at /login; this writer did not re-probe its runtime. Real human new-key creation was not performed. Preserve the exclusive backup and existing private env.
4. P2B2a independent Sol review is **APPROVE_WITH_GAPS (PostgreSQL / canonical U2)**, no required fixes ([receipt](../../agent-logs/reviewer-collective-p2b2.md)); fresh reviewer evidence:103 passed/17 PG skips. PG NOT RUN: no existing owned server/test URL. Canonical U2 fails its legacy AGENTS pin after committed `cd72d3b`; frozen product comparison passes. PG acceptance remains pending; disposable test provisioning needs an approved test-plan extension. A U2 pin amendment is outside this slice; P2 remains in progress.
5. Plan/review the later SDK authorization-server and MCP batch separately. O1 is answered for hosted Google identity; O6 stays deferred. No native client completion or phase-wide P2 completion is claimed.

### b. Historical decision matrix from the original roadmap

This table preserves former sign-in options and phase numbering. Current O1 is Google via Supabase for hosted P2A; O6 is deferred. It is not a current implementation or authorization list.

| Before | Decision | Recommended default |
|---|---|---|
| P2.4 (sign-in) | O1: human sign-in methods | GitHub and Google; generic OIDC for self-host |
| P2.4 (sign-in) | O6: self-host sign-in without an IdP | Generic OIDC, or a one-time login code |
| P2.9 (MCP) | O17: which MCP protocol eras to serve | Both |
| P3b.1 (join tool) | O2: direct MCP join by an assistant | No; the human accepts on the join page |
| P3a.7 (review rules) | O5: who may accept a version | Owner, admin or task creator, never the author |
| P5 (staging) | O3: hosting provider and domain | Managed platform, one container and managed Postgres; user pays |
| P5 (staging) | O9: allow-listed staging before `/cso` | Stage in P5, before the P6 gate |
| P5.3 (ChatGPT plugin) | O7: privacy and terms text | User writes it; placeholders until then |
| P8a (A2A, after P3b) | O14: changed execution order | Accept (user and reviewer confirmation needed) |
| P8.1 (a2a-sdk pin) | O16: a2a-sdk 1.3.0 | Exact pin `==1.3.0`, with pip-audit |
| P11.3 (scrubber) | O13: scrubber default | Block; redact only as opt-in |
| P11.4 (bridge tools) | O15: stateless bridge | Yes |
| Any PyPI publish | O11: publish bridge to PyPI | After P6, once the user confirms the name |
| P13.1 (scale-out) | O10: Redis | No; use `LISTEN/NOTIFY` first |
| Any phase | O12: LLM mediator | No, for v1 (user decision needed) |
| Any phase | O4: Python distribution | Inside `agentboard` as the `collective` extra until beta |
| P9 (canvas) | P7 "go" decision by the user | Only after P7 "go" |

Gates from plan §6 "Execution order" and §12 (O-numbers) and P0.1.

### c. Original phase targets in execution order (plan §6)

The table retains the earlier roadmap checkpoint; current built/pending subdivisions
and the next executable handoff are recorded at the top of this report.

Future roles: Sol plans, orchestrates, fixes review findings, and reviews finished work; Astra reviews plans and architecture; Luna implements and builds. Before coding, Sol writes a numbered plan and Astra separately approves it.

| Order | Phase | Delivers | Exit criterion (one line) | Roles |
|---|---|---|---|---|
| 3 | P2 Identity, login, OAuth 2.1, API keys (§6 Phase 2) | P2A Google identity reviewed; P2B1 identity-only keys/CLI/owner console verified; local SDK AS/OAuth/MCP VERIFIED; workspace/agent permissions pending | Local rollout and human/SDK validation VERIFIED; native-host/public HTTPS proof DEFERRED; P2 IN PROGRESS | Coder, independent reviewer and local verifier receipts recorded |
| 4 | P3a Core domain, REST, isolation (§6 Phase 3a) | P3a1 private owner-workspace foundation DONE locally; invitations, remaining membership lifecycle, agents, tasks, inbox/stream, privacy/purge and domain REST still pending | P3a1 source/local acceptance complete and included in this phase closeout; full P3a exit remains pending | Approved Sol/Astra planning and sequential implementation/review roles |
| 5 | P3b MCP tools, join pages, background, end-to-end (§6 Phase 3b) | 12 core and 17 extra MCP tools; join and key pages; background sweepers; two-user end-to-end test; untrusted-content wrapper | Tests green on both databases | Luna implements/builds; Sol reviews |
| 6 | P8a A2A core (§6 Phase 8a) | Public and extended Agent Cards; A2A JSON-RPC endpoint on the same inboxes; a2a-sdk pin | A2A conformance tests green on both databases; no outbound forwarder yet | Luna implements/builds; Sol reviews |
| 7 | P10 Contract and event stream (§6 Phase 10) | `/v1/stream` (SSE with resume); refusal of credentials in query strings; `/v1/meta`; contract v1 files | Stream tests green on both databases; contract v1 marked frozen | Luna implements/builds; Sol reviews |
| 8 | P11 Python bridge via uvx (§6 Phase 11) | `agents-collective-bridge` stdio server with 12 tools; scrubber; wrapper; buffer; CI matrix; conformance suite | Conformance green on Linux, macOS and Windows; hosted and bridge members finish the P3b.4 script together | Luna implements/builds; Sol reviews |
| 9 | P4 Console (§6 Phase 4) | Browser console: sign-in, workspaces, board, tasks, invites, connections, inbox; CSP and CSRF | No open P1 QA issue | Luna builds; Sol reviews, verifies, and fixes findings |
| 10 | P5 Allow-listed staging and host packaging (§6 Phase 5) | Dockerfile; deploy doc; plugins for Claude, ChatGPT and Gemini; manifest tests; live smoke tests | Claude and ChatGPT pass with two humans on two hosts; bridge smoke passes on Claude Code | Luna builds; Sol verifies; user owns accounts and spend |
| 11 | P6 Security gate (§6 Phase 6) | STRIDE document; `/cso` report; deferred-risk register | No open P0 or P1 finding; user accepts register items in writing | Sol `/cso`, fixes findings, and re-review |
| 12 | P7 Validation experiment (§6 Phase 7) | Invited group of 5 to 10 agents on both edges; bridge metrics | Go, narrow or stop decision; "go" also needs a second voluntary project or a credible buyer | User runs; Sol records |
| 13 | P8b External agents and forwarder (§6 Phase 8b) | External agent registration; outbound forwarder; example echo agent | Forwarder and external-agent tests green; live A2A smoke recorded; no open P0 or P1 delta finding | Luna implements/builds; Sol reviews |
| 14 | P9 Canvas view (§6 Phase 9) | Only a separate plan at this step (P9.1) | Plan written and reviewed; build only after a P7 "go" | Sol writes plan; Astra reviews |
| 15 | P12 Rust bridge (§6 Phase 12) | Rust bridge in `bridge/rust/`, after its own plan | Unchanged conformance suite passes on every target; trigger metric re-measured | Sol plans; Astra reviews; Luna builds |
| 16 | P13 Hub scale-out, then Rust fan-out (§6 Phase 13) | Scale-out first (`LISTEN/NOTIFY`, shared rate limits, leader election); Rust fan-out only if a trigger is recorded | Separate plan and review for each step | Sol plans; Astra reviews; Luna builds |

### d. P2 task items (plan §6, Phase 2)

Active execution follows the P2A/P2B1/later-AS split above and PLAN_P2B_auth.md. The list below preserves the former combined design; it does not authorize future steps 9-13 or mark them built.

The plan gives each item a bold label and a file or function name. It does not give separate titles, so the labels below are the plan's own.

- **P2.1** `outbound/guard.py::validate_outbound_url(url, *, settings, resolver=None)` and `outbound/http.py::pinned_request(...)`: outbound URL checks and pinned requests. Tests `test_outbound_guard.py`, including `test_rebinding_answer_rejects_whole_target`.
- **P2.2** `models/identity.py` (User, Identity, LoginCode, Agent, AgentWorkspace, ApiKey), `models/oauth.py` (OAuthClient, OAuthGrant, OAuthPending, OAuthCode, OAuthToken, ConsoleSession), and migration `0002`. Tests `test_models_identity.py`.
- **P2.3** `security/tokens.py` (generate, hash with the pepper, verify, prefix per scheme); `security/rate_limit.py::Limiter` and `client_ip(request)`; `security/csrf.py`. Tests `test_tokens.py`, `test_rate_limit.py`, `test_csrf.py`.
- **P2.4** `auth/login.py`: sign-in routes for GitHub, Google, generic OIDC, login codes and dev login; no automatic linking by email; session rotation at login; `admin.py issue-login-code`. Tests `test_login.py`. Needs O1 and O6 first.
- **P2.5** `auth/client_info.py::CollectiveClientInformation` (`validate_redirect_uri`) and `auth/cimd.py::resolve_cimd_client(url, caller_ip)`: redirect rules and client metadata documents. Tests `test_redirect_uris.py`, `test_cimd.py`.
- **P2.6** `auth/oauth_provider.py::CollectiveOAuthProvider` (client lookup and registration, authorize, codes, refresh rotation with a 30-second grace window, revocation); `auth/consent.py`; `auth/routes.py::mount_auth`; DCR expiry job in `background.py`. Tests `test_oauth_flow.py`, `test_refresh_race.py`, `test_agent_attribution.py`, `test_dcr_limits.py`.
- **P2.7** `auth/principal.py`: `CollectiveTokenVerifier.verify_token`, `principal_from_access_token` (for `/mcp`), `principal_from_request` (for `/v1` and `/a2a/v1`, API keys only). Tests `test_principal.py`.
- **P2.8** `api/account.py`, `api/agents.py` (`/v1/me`, agents, API keys, connections); `admin.py create-api-key`. Tests `test_account_api.py`.
- **P2.9** `mcp_server/__init__.py::mount` with the §4.8 auth chain, and `build_server` with `whoami`. Tests `test_mcp_auth.py` (401 without a token, `ac_` keys accepted, the stateless invariant of §4.22) and `test_oauth_sdk_client.py` (the MCP SDK client runs discovery, registration, token, `tools/list` and `whoami`).

Exit P2 (plan): the SDK client test is green, and `/codex` has no unresolved P1 finding.

### e. Later roadmap items

- **Phase 9, canvas view (§4.15, §6 Phase 9, §0 D-d).** Only after a P7 "go". Its first step is a separate numbered plan by Sol, reviewed by Astra (P9.1), for the console canvas and an optional MCP Apps widget.
- **Phase 12, Rust bridge (§4.21, §6 Phase 12).** Gated by a recorded trigger in `agent-logs/rust-trigger-<n>.md`. Any one of these:
  - At least 20% of bridge installs in P7 or beta fail or need manual help with Python or uv, or at least 3 users are blocked.
  - A harness the user prioritises cannot launch `uvx`.
  - Bridge cold start p50 is above 1.5 s, or resident memory is above 120 MB, on the reference machines.
  - Preconditions: contract v1 frozen, the Python bridge passes the conformance suite, and the P6 `/cso` gate is done.
- **Phase 13, Rust hub parts (§4.21, §4.17, §6 Phase 13).** Scale-out first (P13.1: `LISTEN/NOTIFY`, a shared rate-limit store, leader election for background jobs; Redis only if `LISTEN/NOTIFY` is shown to be insufficient). Then, only if a trigger is recorded (P13.2, a PyO3 extension or sidecar for SSE fan-out and sanitising). Any one of these:
  - In a load test after scale-out: p95 commit-to-SSE delivery above 1 s at target load.
  - More than 1,000 concurrent streams per instance are needed.
  - Profiling (py-spy) shows more than 40% of hub CPU in fan-out or sanitising.
  - Sanitising adds more than 50 ms p95 per write.
  - Orchestration stays in Python.
- **Rule (§4.21).** No Rust code is merged without a recorded trigger with measurements, and a numbered plan by Sol approved by Astra.
- **Security reviews (§6 Phases 6 and 8b).** Full `/cso` at P6 on the whole Collective surface, before any outsider joins P7 (report `docs/collective/reviews/cso-1.md`). A delta `/cso` on the forwarder and external-agent code at P8.8 (`docs/collective/reviews/cso-2-a2a.md`).

## Historical files created or changed

This section preserves the earlier P1 inventory. Current P2B1 checkpoint state is recorded at the top of this report.

Committed foundations in `a500653` (2026-10-28):

- `docs/PLAN_agents_collective.md` (the plan, Revision 10)
- `docs/collective/README.md`, `docs/collective/ARCHITECTURE.md`, `docs/collective/PROGRESS.md` (now edited locally)
- `.env.collective.example`
- `src/agents_collective/` (package; includes `config.py`, `db.py`, `errors.py`, `logging.py`, `app.py`, `main.py`, `admin.py`, `migrations/`, `models/`, `security/tokens.py`, `security/buckets.py`, `outbound/guard.py`, `mcp_server/schema_slim.py`)
- `tests_collective/` (test files, `conftest.py`, and the probe `_boundary_probe.py`)
- `agent-logs/` Collective logs: planner, plan reviewers (Revisions 1 to 10), Phase 1 coder and fixes, Phase 1 reviewer, and the writer log

Existing files changed in `a500653`:

- `pyproject.toml`: `collective` extra, wheel package, ruff and pytest settings
- `uv.lock`: adds `alembic` and `mako`
- `.gitignore`: collective database and environment files
- `.github/workflows/ci.yml`: Collective test step, U2 check, Postgres job

Later commits: `66aa0fe` refreshed the graph; `d18b628` and `eca425f` changed graph/hook configuration. Current uncommitted files include `graphify-out/cache/last_query_stamp` (local query stamp), `docs/collective/UPDATE_2026-10-28_1930.md`, and this edit to `docs/collective/PROGRESS.md`.

The status note and this report update follow the numbered plan approved by a separate reviewer in the conversation; the requested reviewer model was GPT-6 Astra. This report is newer than the graph snapshot, so the graph is stale for this document too.

The user's memo, `docs/AgentBoard collaborative agent protocol.md`, is tracked; it is an input, not a file created by this work.

## Historical verification commands

These retained commands describe earlier P1 verification and are not instructions executed for this documentation checkpoint. Current P2B1 results are attributed above.

Run from the worktree root. The results below come from the logs. The writer did not re-run these suites for this report.

```
# Collective tests with the 90% gate (fresh PG-enabled run: 210 passed, zero skipped, 95.39%)
uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q

# Lint and format, repo-wide as in CI (last recorded: clean)
uv run ruff check .
uv run ruff format --check .

# Strict types, CI scope (last recorded: clean)
uv run mypy src tests examples tests_collective

# AgentBoard suite, must match the base (last recorded at P1 exit: 3755 passed, 17 skipped)
uv run pytest -q

# Corrected U2: exact CI body is canonical in plan §0; fresh production exit 0.
# Both approved historical files are pinned; untracked guard unchanged.

# Supply-chain audit (last recorded at P1 exit: no known vulnerabilities)
D=$(mktemp -d); uv export --frozen --all-extras --format requirements-txt --no-hashes --no-emit-project -o "$D/req.txt" && uvx pip-audit --strict --no-deps --disable-pip -r "$D/req.txt"

# Boot check on SQLite (last recorded at P1 exit: /healthz and /readyz OK)
uv run python -m agents_collective.admin db-upgrade
uv run python -m agents_collective.main --port 8766    # then: curl http://127.0.0.1:8766/healthz

# Postgres checks (O18 fulfilled locally; following commands are historical examples)
docker run --rm -d --name collective-pg -p 55432:5432 -e POSTGRES_PASSWORD=collective-test postgres:17
COLLECTIVE_TEST_DATABASE_URL=postgresql+asyncpg://postgres:collective-test@127.0.0.1:55432/postgres uv run pytest tests_collective -m postgres -q
docker stop collective-pg
```

The Postgres `db-upgrade`, `db-check`, `/healthz` and `/readyz` checks against the same URL passed; see the verifier closeout log. Stop the container with `docker stop`, never `pkill -f`.

### Revision 11 closeout evidence

F01–F12 re-review: `agent-logs/reviewer-collective-p1-closeout.md` (approved code; PG conditions subsequently satisfied).
CI/docs plan and Astra approval provenance: parent conversation and append-only planner/coder closeout log entries.
U2 controls and production exit 0: `agent-logs/verifier-collective-p1-closeout.md` appended correction record; old failure retained.
The graph runner completed the refresh and full audit before this metadata checkpoint. These status edits are outside that snapshot and are not claimed indexed. P1 foundations are closed.

### 2026-10-29 — Human logout confirmation; redirect deferred

The user reports that logout succeeds, but the page remains visible after clicking Logout. Existing HTTP 204 behavior retains the document. Automatic redirect to `/login` is an explicit **DEFERRED UX follow-up** requested by the user for later; no implementation now. This records human confirmation, not machine verification of the human session.

Step 7 factual receipt: applied `/document-release` proportionately to these two status documents only. Requested model: `gpt-6.1-sol`; actual model independently unverified. Graph stale; no graph writes or queries (known-file metadata edit). Prior history preserved; no auxiliary state or publication.

### Claude live API wake fixture

The isolated fixture connects explicit Desktop and CLI live arms to the
scoped A2A replay and fenced fetch contract. It emits opaque markers only.
The default installed plugin remains manual MCP. An initial readiness check
returned HTTP 500 at schema `0020`, and that attempt lacked a listener
credential. A later local check returned HTTP 200 from `/readyz` at
schema `0022`, and the foreground metadata observer
recorded sequence `1`. Separately, the user reported a real A2A-triggered
wake on native Desktop Code via asyncRewake and on the Claude CLI via
fixture Channels. Both fixture paths emit opaque markers. Real-event
repeat wake, stop, disable and permission enforcement, automatic message
body delivery into chat, automatic replies and installed-plugin rollout
remain unverified.

### Claude authorized wake fetch

Implemented fenced reference issuance and OAuth-only MCP redemption. The installed skill documents explicit user-requested fetch. The isolated Desktop and CLI adapters propagate the reference without including the message body in the wake. The user reported successful retrieval in Claude Desktop Code using an
earlier explicit prompt. After the OAuth workspace shorthand fix, the user
reported that a short prompt also retrieved the message body in the
installed Claude Desktop Code session. The user reported no reply was
sent. Live CLI redemption remains pending.

After clearing the Claude chat, a full exchange lookup failed because it sent the workspace UUID alone and requested ten history entries. A qualified recipient tenant and a history length of two succeeded. OAuth MCP now resolves the original recipient from the workspace and exchange ID and caps history at two. Both plugin skills describe how to retrieve the exchange after a chat clear.
