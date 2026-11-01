# P3a2 full functional plan review

2026-10-31, Asia/Singapore. **REQUIRED REVISIONS R1–R4.**
Target: complete `docs/collective/PLAN_P3a2_invitations_membership.md`, SHA256
`4dc5dcc20a976d6ba807b8ec77f1a7a75758e31806aba2a6665a78cdd8bf760a`.
Read full plan; SHA matches. Only this reviewer log written. Plan bytes unchanged.

## Authority, attribution and limits

Parent supplies original explicit `model: gpt-6-astra` spawn routing. Current host
developer metadata identifies this turn's model as `gpt-6.1-sol`. These are distinct
facts: explicit parent routing is not unavailable, but this turn cannot truthfully
be represented as an attested Astra execution. Independent runtime attestation
remains unavailable and nonblocking. This log records the functional review under
the current host metadata without relabeling the earlier P3a1b review or claiming
that a separate Astra execution occurred in this turn. No model-selection tool
call, child, outside CLI or new model-attestation gate was introduced.

Sole sequential reviewer after planner completion. Read current AGENTS.md and used
already-loaded installed gstack `/plan-eng-review`: scope challenge, architecture,
code-quality/reuse, tests, performance, failure map and dispositions. Known workflow
instructions retained from this conversation; no global preamble/toolkit state,
telemetry, upgrades, saved-review helpers, dashboard, paid/outside calls or external
second-opinion phase. User restricts output to this project log. Ponytail full
principles keep remedies inside the proposed slice; no implementation performed.

Graphify orientation before source searches:
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'workspace Member invite run_console_operation' --budget 1500`
from `/private/tmp/collective-continue-query-p1bhzgud`, exit0. Seven mostly legacy
nodes did not resolve current domain callers, so used exact proposed source paths
and focused source searches. Graph header2026-10-30/built833af335 is stale; source
wins. Graph query ran outside repo; no graph writes or refresh. Large graph corpus
warning is retained as snapshot context; no graph extraction/token spend occurred.

Accepted P3a1b handoff/postcommit history and base174f856 are parent-supplied retained
evidence, not newly probed ownership/readiness here. No live/config/DB/process,
HTTP/browser/provider, Git, protected-file, private settings/env or old5 content
operation. No previous suites rerun. Guessed models/member.py and models/user.py
paths were absent; actual Member is in models/workspace.py and User registration
is models/identity.py. No assumption from those absent files enters findings.

## Required revisions

### R1 [P1] Include implicit User FK locks in the transfer order

High confidence, static source-backed deadlock schedule; not reproduced against a
database in this read-only review. Plan step3 lines137–146 preserves actor User
locking before the recipient quota lock, then says no target User lock is taken.
Existing `auth/sessions.py::verify_console_session_in_transaction` line410 takes
actor User FOR UPDATE. `workspace_service.create` line117 also takes User FOR
UPDATE before its proposed quota helper. `models/workspace.py` lines36–38 declares
owner_user_id as a User FK. Updating that FK on PostgreSQL implicitly needs a
recipient User KEY SHARE row lock, even without an explicit target User SELECT.

Concrete cycle with A transferring a workspace to B while B creates one:

```text
transfer A: owns User A + recipient quota B + Workspace W
create B:   owns User B; waits for quota B
transfer A: UPDATE W.owner_user_id = B; FK check waits for User B
```

FOR UPDATE conflicts with that KEY SHARE. Thus the promised lock order does not
prevent the already-required transfer/create race; opposing transfers can form
the analogous cycle. SQLite's writer serialization cannot establish the PG claim.

Required revision: specify one concrete PG row/advisory-lock protocol including
implicit FK checks, exact User lock modes, acquisition order and actual caller
changes before W. Include the existing workspace-create User lock, not just the
runner. Preserve fresh actor session/User/admission checks and quota atomicity.
Do not fix this by moving an explicit recipient User lock after W, weakening
authority freshness, ignoring FK locking or treating deadlock/503 as a passing
race result. A narrowly changed shared auth locking helper is in scope if needed;
name its affected callers/tests instead of promising the network auth stack is
untouched when the chosen remedy requires that change. No general lock framework.

In the same transfer contract, define recipient eligibility using actual existing
account state and active same-workspace Member, rather than only membership
timestamps. At minimum a missing/disabled User must not become owner from a still
active historical membership. State the freshness/linearization point and how it
fits the chosen lock protocol; no second human's session should be acquired.
Reuse current configured-project admission rules where recipient admission is
checked; do not invent an email/deleted_at authority rule absent from source.
Retain the already-planned PG independent-connection transfer/create and opposing
transfer tests, adding disabled-recipient/no-partial-transfer coverage. This is a
correction to the promised invariant, not another approval or test-suite gate.

Disposition: REQUIRED; planner chooses and documents the minimal complete protocol.

### R2 [P2] Make one-time invite creation's response contract implementable

High confidence, parent-raised contradiction confirmed. Step8 route table promises
create shows link/code once, steps4/6 forbid plaintext persistence or GET retrieval,
and lines339–340 retain a plain-form303 while leaving fetch representation optional.
303 discards the POST body for navigation; its subsequent GET has no secret to
display. No-JS fallback at lines333–334 applies to join only. An enabled native
create form can therefore consume creation capacity and produce an invite whose
credentials the creator never receives.

Required revision: define explicit response selection and exact status/payload for
the fetch create path. Minimal recommended contract: JSON representation selected
by a fixed request Accept contract, successful201 containing the once-only create
DTO, rendered with textContent in the same page; common CSRF/auth/policy/transaction
checks regardless of representation. Disable native/no-JS invite creation with an
accessible explanation and ensure a direct unsupported form request fails BEFORE
domain creation. Limit the blanket303 promise to operations that can truthfully
redirect. A direct once-only HTML POST response is another viable bounded design,
but it must be explicitly chosen and its reload/resubmission semantics resolved.
Do not add secret flash storage, a plaintext cookie, return-URL payload, retry
cache or generic framework. Existing normal console mutation303s can remain.

Specify success/error redirect handling for the small fetch handler: accept only
the chosen representation/content type, follow only validated local next_path when
present, and do not let automatic fetch redirect to a GET silently lose the secret
or create ambiguity about success. Keep no-store/no-referrer and existing strict
Origin/body-CSRF checks. Extend the already-planned real browser proof to no-JS
create and direct-form no-mutation, successful once-only fetch display, GET/reload
nonretrieval and an uncertain-response path without blind creation retry.

Disposition: REQUIRED; bounded UI/wire correction, not a request for a new frontend.

### R3 [P2] Specify raw credential versus staged-hash verification

High confidence, parent-raised gap confirmed. Steps4–6 say preview/redeem verify
link/code but persist only an invite hash through anonymous and signed-in staging.
After the clean303, the raw link is no longer available. Existing
`security/tokens.py::verify_token` lines74–80 hashes its INPUT before comparing; it
cannot verify a persisted hash by feeding that hash back as if it were the link.
Code selection also needs to specify which canonical hash gets stored: code HMAC
and link token hash are different domains. Without an explicit internal contract,
the proposed reuse can break clean-URL preview/accept or accidentally create a
public hash-as-credential path.

Required revision: distinguish within the named invite/join services:

1. Raw bounded aci link handling hashes/verifies only the presented raw link using
   the pepper and correct format. Anonymous staging may retain an unverified
   candidate hash, but grants no preview/authority until a real match is resolved.
2. Raw code handling normalizes once, derives the domain-separated code HMAC,
   verifies the matched invite, then stores that invite's canonical link token
   hash in the server-owned selection. Never store hash(code) as a link selector.
3. Authenticated selected preview/redeem resolve only the fresh, browser-bound
   internal selection by indexed token_hash; use constant-time digest comparison
   where needed, not verify_token(stored_hash,...). State the intended unique/index
   constraint unambiguously in the0010 table. Internal hashes cannot arrive through
   request body/query/path as proof or bypass session/admission/confirmation.
4. Callback transfer proves the JoinPending browser handle and LoginPending binding
   before moving the original hash/remaining expiry into the issued session, once.
   Bind the opaque confirmation MAC to that session's selection plus current
   role/brief_version/expiry, without serializing the hash in the form. Fresh
   validity/history/cap checks under W/Invite remain mandatory at accept.

Name these internal input distinctions/signatures in the existing planned modules;
no new credential store or public endpoint. Extend the existing continuation tests
with real raw-link->cleanURL->login->preview->accept and code-equivalent selection,
plus submitted stored hash/double-hash/substituted-session rejection. Tests must
exercise the hash-only continuation, not retain the raw secret in a test-only
session field. This makes the already-intended secret boundary implementable.

Disposition: REQUIRED; no new product policy or human permission gate.

### R4 [P1] Bind Leave replay to the original self-member row

High confidence, parent-raised lifecycle gap confirmed in the unchanged full plan.
The fixed policy promises ordinary Leave replay returns the prior own leave
outcome; step3 permits an own-left-history fallback only after active require_member
fails. Step8's POST /console/api/workspaces/{wid}/leave has no named expected
membership field. After M1 leaves and the same human explicitly joins a new invite
as M2, replaying M1's old still-valid cookie/CSRF POST finds active M2 first. The
fallback never runs, so the old Leave request can remove the new membership.
Workspace serialization alone cannot distinguish these two human intents.

Required revision: include one canonical workspace-local expected self-member ID
in the Leave form/strict DTO and service input. Under the existing W lock, resolve
THAT member by id + workspace_id + freshly verified actor.user_id; never choose
the latest active row as a substitute. If that exact row already left, return the
existing minimal changed=false replay result without affecting M2 or revealing
workspace data. A revoked/foreign/unknown expected row retains the plan's opaque
denial; an active expected owner still cannot leave. Only the expected active
nonowner row may change, with its one audit/event. Missing/malformed fields fail
strict input validation; a caller cannot supply a different user's member ID.

Extend already-named member/route tests with Leave M1 -> accept genuinely new
invite as M2 -> replay original Leave POST: M2 stays active, uses/history unchanged,
no duplicate leave audit/event. Include wrong-user/wrong-workspace expected ID,
same-row repeat, owner refusal and a serialized leave/rejoin interleave. This is
one precondition for the promised replay semantics, not a general action/intent
framework, idempotency store or transfer-policy expansion.

Disposition: REQUIRED; bounded correction to the existing Leave contract.

## Architecture review

Reviewed effective main-plan sections4.3/4.4/4.7/4.9/4.12–4.14, P3a.6 and P3b.2,
retaining P3a1 authoritative corrections from the earlier full review. The proposed
slice moves the human join console forward while retaining identity-only bearer
interfaces; it does not prematurely expose domain REST/MCP or agent autojoin.
Owner/admin invitation grants only member/viewer, and fresh membership roles apply
per operation. Existing invites retain their specified lifecycle after creator
departure; no unrequested cascade policy. The concrete role matrix and prior-owner
admin demotion are coherent bounded clarifications, subject to R1's recipient and
locking correction. No speculative product question is needed.

One membership/operation boundary plus private anonymous selection is the preferred
shape. Alternative considered: place a raw invite in auth return state/cookie or
reuse OAuth continuation authority. Rejected because it exposes credentials or
confuses consent domains. JoinPending's browser binding and one-use admission
handoff hide that decision behind the existing login/session service. It is
selection, never identity or permission. No separate auth service, operations
framework or parallel source of membership state is justified. New route adapters
must all actually mount and appear in operation metadata as planned.

The revised lock protocol in R1 must reconcile current actor locks and FK effects.
Otherwise Workspace serialization, conditional use update, post-wait clock, member
cap across different invites, redemption uniqueness and event-tail-LAST form the
right transaction boundary. Flush old owner demotion before promotion to satisfy
the existing partial unique index; atomically update owner_user_id and audit/event.
The response projection must remain detached and must not expose account IDs,
emails, provider metadata or ORM objects to authorized invite holders/members.

Failure map:

```text
raw link -> private pending hash -> clean303 -> verified login -> selected preview
  malformed/expired/substituted context -> safe retry, no membership
explicit Accept + fresh cookie/CSRF/confirmation
  -> corrected User/quota/W/Invite lock order -> fresh state/history/cap
  -> conditional uses UPDATE -> new Member + Redemption + Audit
  -> existing event-tail writer -> commit -> safe success
  failure anywhere before commit -> no domain mutation; bounded refusal audit
source QA/review -> source commit -> reviewed0009->0010 local handoff
  failure -> retain storage/stopped state, no automatic restore
ready app -> real two-account flow or truthful HUMAN_PENDING -> reviewed closeout
```

No secret flash store or bearer domain surface should be added to resolve R2/R3.
No additional architecture issue beyond R1–R4 found in the planned slice.

## Code quality and reuse review

Read current operations runner, require_member, workspace create, auth sessions and
login callers, auth ORM, Workspace/Member definitions, token helpers, peer-text/DTO
helpers, limiter/bucket store, admission helper and event writer. Current metadata
contains only three workspace operations; extending the real runner and its strict
decoder is needed, not merely adding metadata unused by routes. Body collection
before the DB transaction, raw ambiguity before lossy cookies, fresh User/admission
and body-only CSRF order are explicitly preserved across proposed callers.

The planner names actual changes to consume_pending tuple consumers, session issue,
cleanup, auth context constraints and reserved cookie readers. Existing login's
ordinary query/logout behavior remains separate from join's fixed return context.
No fake provider, cookie reader/export or credential changes are needed. The
no-referrer native-form Origin conflict is recognized; one small same-origin script
is proportionate once R2 specifies its creation response contract.

Reuse existing scanner, normalization/escape rules, DTO patterns and sole event
writer. Labels are capped peer text with fixed fallback instead of email; blocked
labels must never be rendered/logged. Notes preserve raw+normalized scanning and
exact nested untrusted pointers. Link/code are creator credentials, not peer text.
No code extraction quota or savings estimate: new modules do not exist yet, and
required migrations/tests necessarily add code. Shared quota helper has two real
planned callers, create and transfer; R1 must state their compatible full lock
contracts. No other shared library or generalized SQL parser is warranted.

## Test review

Existing Python/pytest framework and prior full-suite acceptance are retained
context, not rerun by this reviewer. Proposed tests cover both file SQLite and PG,
not in-memory SQLite as a substitute for row-lock evidence. Existing guards,
independent schemas, fault rollback, matrix coverage and combined90% threshold are
retained. R1–R4 revise exact planned regressions, not add a second validation phase.

Migration0010 is current0009's child, with NULL defaults and old-column preservation.
Adding join fields to referenced auth tables needs dialect DDL proof as already
required; named inline checks may avoid unnecessary SQLite rebuilds. If a rebuild
is necessary, preserve its actual old options/FKs/checks/indexes, never assume the
new ORM equals historical storage. Refresh head inventories and pin historical
tests precisely rather than weakening drift tests or editing old migrations.

The idempotence table distinguishes active same-redemption replay, already-member
without use consumption, left/revoked historical redemption and genuinely new
invite/new member rows. Expiry/revoke do not resurrect a prior row. Keep this
explicit policy, own-history Leave's narrow result and role hierarchy tests; no
new reactivation bypass. Preview/GET/login never admit. Current admission and
real-cookie checks reject disabled/removed actors before policy/body work.

Browser proof covers mounted owner create/list/revoke and anonymous login/code/
explicit accept under real app/lifespan/storage in isolated synthetic contexts.
It must actually test no-referrer fetch Origin/CSRF, not forged ASGI headers alone.
Raw join cookie alias/duplicate ambiguity and OAuth/join context collision must
remain visible at real readers. Replays do not emit duplicate domain events;
refusal audits remain sanitized, bounded and separate from rolled-back domain work.

Wheel/resource checks, PG concurrency/full gates and independent finished-work
review are already scoped. They establish synthetic implementation acceptance,
not real Google or native host compatibility. Later human two-account validation
has precise PENDING behavior when an account is unavailable; no preplanning
account request or invented waiver is needed.

## Performance review

Member projection is bounded50, invite list uses keyset paging, secret resolution
must use the explicit indexed fields from R3, request bodies are bounded32KB and
pending cleanup100/cap1000. There is no proposed network await under membership
locks. W serialization and global event tail intentionally constrain beta writes;
no throughput benchmark or speculative cache is needed. Unknown current DB size
and handoff duration are not blockers at planning time.

Existing protected store supports bounded markers and separate protected bucket
space; real five-failure/15-minute lockout needs explicit deadline state as planned,
not a gradually refilling bucket with a misleading name. Reuse shared store across
routes, protected-prefix isolation and bounded flood audit; no unbounded per-user
dictionary. No new performance issue beyond indexed selection/lock corrections.

## Scope, acceptance and disposition

Sequential implementation, no parallelization opportunity: schema, auth continuation,
services, mounted forms and tests share callers/state. Source review and local
handoff are separate receipts. The handoff preserves the real test workspace and
config/cookies, accounts for dynamic on-disk0010 readyz503, verifies old data before
maintenance and uses fresh ownership, WAL backup/clone/restore and guarded restart.
Do not restart merely for a docs-only commit or repeat old-runtime startup proof.
Public/staging/native acceptance, agents/tasks/A2A/domain bearers, frontend redesign,
dependencies, toolkit upgrades, broad cleanup and paid provisioning remain outside.

Four required revisions; no additional critical gap or unanswered human decision
identified. Re-hash the complete revised plan after applying R1–R4. Only this log
is written; there is no plan/source/helper/status/config/Git/process/DB/browser
mutation. Actual locks, DDL, races and browser behavior were not executed. These
are source-based plan findings and proposed regression contracts, not runtime
reproduction claims. Global dashboard NOT RUN by explicit user restriction.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Functional Eng Review | `/plan-eng-review` | Full source/plan boundary review | 1 | ISSUES OPEN | R1 PG transfer lock cycle; R2 creation response; R3 staged-hash verification; R4 Leave replay binding |
| Outside Review | disabled by user | No children/outside CLI/paid calls | 0 | NOT RUN | No external coverage claimed |

Attribution: original Astra routing supplied by parent; current host metadata
identifies Sol, so this report does not claim an independently executed Astra
review. No new runtime-attestation approval gate. Global dashboard/state NOT RUN.

**VERDICT: REQUIRED REVISIONS R1–R4**, full plan SHA256
`4dc5dcc20a976d6ba807b8ec77f1a7a75758e31806aba2a6665a78cdd8bf760a`.
Functional engineering approval is withheld pending the corrected complete plan;
no helper, source or live acceptance is claimed.
NO UNRESOLVED DECISIONS


# Fresh full-plan re-review after R1–R4 — 2026-10-31

**VERDICT: APPROVE** full plan SHA256
`7f85724af83ccda8ca1022155a609135dbcad4e73631ed783c3bff906373ada9`.
Target: `docs/collective/PLAN_P3a2_invitations_membership.md`, all 585 lines.
This chronological entry supersedes the earlier required-revisions verdict for
that earlier SHA only; all prior review history above is preserved.

## Scope, attribution and workflow

Requested route: parent explicitly requests `model: gpt-6-astra` for this fresh
review. Actual runtime model identity: unavailable in explicit runtime metadata
visible to this reviewer. No inference from a generic role, model-name command,
prior worker identity or requested routing. No independent runtime attestation
claim and no new attestation gate. No children; sole sequential reviewer after
planner completion, as supplied in the assignment.

Read current AGENTS.md and freshly read installed gstack `/plan-eng-review`
functional scope, architecture, code-quality, test, performance, confidence and
completion instructions. Applied those checks within the user's bounded review
scope. Global preamble/state/telemetry/dashboard, outside voice and helper writes
are disabled by explicit assignment; no claim of global saved-review completion.
Ponytail full: no new framework, speculative gate or optional expansion.

Read installed Graphify instructions and ran the prescribed external-CWD command:
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'ActorSession' --budget 1500`
from `/private/tmp/collective-continue-query-p1bhzgud`. Exit0, no matching nodes;
used targeted authored source and caller searches afterward. This query did not
establish current graph recency or authority. Prior graph staleness is retained;
source wins. Graph stale after this log append; no graph writes or extraction.
An initial guessed migration filename was absent; actual source is
`src/agents_collective/migrations/versions/0009_workspaces.py`, which was read.

Scope accepted as-is: human invitations/membership, existing cookie authority,
minimal server-owned continuation, mounted console/join routes and their necessary
schema/tests/handoff. The concrete role matrix, old-owner admin demotion and
idempotence table are approved as the bounded policy clarifications in this plan.
No unresolved product choice or further user permission is required by this review.
Checkpoint174f856ca634117f03ed9013951b294265f712b8 and its prior handoff/own-Chrome
acceptance remain parent-supplied history, not newly verified Git/live evidence.

## R1 disposition — RESOLVED

Plan step3 (lines136–189), step6 and step9 now specify session-only preliminary
verification for transfer, then distinct actor/recipient User FOR UPDATE locks
one at a time in canonical ascending order BEFORE W, followed by full fresh
actor verification/admission. The unlocked target Member lookup is explicitly a
locator; under W the same target/member/user binding and eligibility are checked
again. No cached pre-lock User object supplies authority: locked reads refresh
with populate_existing=True. Target enabled state and configured-project Google
admission are checked with existing require_admitted_owner(lock=False); no target
session or invented email/deleted_at condition. Missing target still follows actor
authorization before opaque denial. Direct service callers obey the same entry
contract, never actor-only lock followed by recipient acquisition.

Actual source receipts: sessions.py:383–418 currently locks ConsoleSession then
User; operations.py:112–150 verifies/admission-checks before decoding and dispatch;
workspace_service.py:117–131 takes User FOR UPDATE before retained-ownership count;
models/workspace.py:36–38 and migration0009's owner_user_id retain the User FK.
The revised protocol covers its implicit recipient KEY SHARE using the already
held recipient User lock, removes the prior quota-lock inversion, and serializes
create/transfer ownership counts on the same User row. Opposing transfers acquire
the same User order. No new User lock or lock upgrade occurs after W.

Default verifier callers are explicitly retained: sessions.require_console_user
at379, consent.verify_browser_in_transaction at219, and non-transfer operations.
Existing workspace.create signature/lock and direct tests remain protected.
The plan names test_sessions, test_oauth_consent, test_workspace_api's verifier
spy/revoke-disable races, test_workspace_service and test_isolation_matrix.
Actual test_workspace_api:942 onward exercises fresh in-flight authority with
independent transactions and PG blocking observations; the new transfer tests
must preserve it and force real FK updates, target-create/opposing-transfer waits,
disable-before/after ordering and no partial effects. Deadlock/503 is not success.

Raw body collection remains bounded32KB without a DB lock; bounded decode/CSRF
and strict transfer input follow preliminary real-session/user/admission checking.
Full fresh verification after ordered locks precedes all domain authority.
Revoked-cookie versus bounded malformed-body401 and oversized413 precedence are
retained. This is a source-supported plan resolution, not executed race proof.

## R2 disposition — RESOLVED

Steps6/8/9 choose exactly one bounded raw Accept field equal to application/json;
create returns201 JSON with the once-only metadata/link/code DTO. Missing,
wildcard, HTML or duplicate Accept returns406 after fresh auth/CSRF/scoped role
checks but BEFORE creation or create quota consumption. Direct form requests do
not bypass this check. Submit controls are disabled until the handler is installed;
no-JS has an accessible explanation. No secret persistence or GET redisplay.

Fetch uses redirect:error, explicit expected status/content type, textContent and
no-referrer/no-store; unknown outcomes never trigger an automatic retry. Existing
workspace native-create303 stays unchanged (console_workspaces.py::create_workspace).
The new create contract has no next_path/303 secret delivery ambiguity. Planned
real Chromium tests cover no-JS/direct form, JSON201 once-only rendering, reload
nonretrieval, uncertain response and actual Origin/CSRF behavior.

## R3 disposition — RESOLVED

Step4 now separates resolve_raw_link, resolve_raw_code and private
StagedInviteSelection/_resolve_selected. Tokens.py:74–80 hashes its input, so
verify_token is correctly reserved for a RAW credential. Code lookup returns the
matched canonical LINK token_hash. Step2 explicitly uniquely indexes token_hash;
selected preview/redeem resolve that trusted server-held digest without double
hashing, secret reconstruction or treating a submitted body hash as proof.

Anonymous candidate hash is explicitly unverified until selected lookup after
login; raw browser handle, exact LoginPending binding, original remaining TTL and
one-use transfer into the issued session are mandatory. Actual login.py:215 and
sessions.consume_pending tuple contract are named for coordinated updates; ordinary
login/OAuth context stays intact. Confirmation binds the session selection and
preview role/brief version/expiry. Step9 tests discard the raw secret after staging
and reject body hashes, code HMACs, double hashes and substituted handles/sessions.

## R4 disposition — RESOLVED

Steps3/6/8 require WorkspaceLeave.expected_member_id and render it from fresh
MemberPage.self_member_id. Under W, leave resolves exactly id+workspace+actor user.
Already-left M1 returns only its own minimal no-op result, even when M2 exists;
M2 cannot be selected as a substitute. Revoked/foreign/unknown row404 and active
owner refusal remain. This narrow history replay is not fresh workspace access.
Step9 explicitly covers original M1 POST after new-invite rejoin to M2, serialized
interleaving, missing/malformed/foreign IDs and unchanged M2/use/history/events.
Existing partial active-membership/owner indexes in models/workspace.py and0009
support distinct historical rows; the plan does not resurrect M1.

## Architecture review

No residual required changes. Effective main-plan sections4.3/4.4/4.7/4.12–4.14,
P3a.6/P3a.11 and P3a1's next-slice/R2 corrections align with this human-only slice.
The existing operation runner is the policy boundary; all new mounted callers
must enter its declared policies/isolation matrix. Invite selection grants narrow
preview/admission only. Domain bearer REST/MCP, agent autojoin/tasks/A2A, native
HTTPS and logout repair remain deferred. Retained invite lifecycle after creator
exit and the precise successful-redemption replay exception are explicit.

Chosen shape: existing identity/operation services plus private pending selection.
Alternative raw-secret cookie/return URL or OAuth-authority reuse is rejected for
credential disclosure/context confusion. No separate auth or generic ops service.
Workspace/Invite guards, historical Redemption, old-owner demotion flush and sole
commit_with_events writer preserve atomicity and owner uniqueness. events.py:29–39
flushes domain writes before event-tail acquisition and commits once; no new writer
or postcommit callback. Refusal audit is bounded and separate after rollback.

## Code quality and reuse review

No residual required changes. Existing strict envelope parsing, raw security
reader, scanner/normalization, explicit projection, limiter/store and token helpers
are reused at named callers. Source workspace_inputs.py rejects ambiguous security
headers/cookies before lossy access; step6 extends reserved join-cookie handling
in that reader and consent's reader without replacing identity policy. All ordinary
caller defaults remain. Labels/notes retain raw+normalized scanning, blocked-label
fallback, no email fallback, exact nested untrusted pointers and escaped rendering.
No ORM serialization or secret/hash/provider identifiers enter peer DTOs/events.

The change map names models/registration/0010, shared sessions/login/operations,
new invite/member services and join/console routes, config/limiter/log redaction,
existing workspace links/app mounting and owning tests. No dependency, protected
AgentBoard, event-writer, db.py or contract-file rewrite is needed. No invented
line-count savings: new security behavior and meaningful tests necessarily grow
code. Sequential implementation, no parallelization opportunity.

## Test review and failure map

No residual coverage-contract gap found; all entries below are REQUIRED FUTURE
proof, not existing executed P3a2 coverage. Python pytest/async fixtures are present.

```text
0010 + old0009 data -> test_invite_migrations / workspace_migrations / migrations
  DDL or rebuild failure -> rollback/preservation checks; exact drift, no blanket skips
transfer -> test_members + workspace_service/API + sessions/consent [integration]
  stale actor/target or lock cycle -> real PG barriers/FKs; no partial role/quota/event
create JSON201 -> test_invites / test_join_pages -> real Chromium [E2E]
  native submit/lost response -> no creation406 or uncertain outcome, never blind retry
raw link/code -> pending/login -> preview -> explicit Accept [E2E]
  forged hash/context/CSRF/expiry -> denial; no membership/use; sanitized refusal audit
Leave M1 -> rejoin M2 -> original POST -> test_members / test_join_pages [integration]
  replay -> M2 unchanged; no duplicate leave audit/event
all mounted operations -> test_isolation_matrix + workspace_api [integration]
  foreign/bearer/terminal/role failure -> scoped404/403, no domain effects or disclosure
```

Both file SQLite and isolated PostgreSQL are required for services/routes/races;
SQLite alone is not PG lock evidence. Existing conftest.py:216–245 isolates PG
schemas; its missing-URL skips are explicitly unacceptable for full PG acceptance.
Whole-package combined statement+branch coverage>=90%, unchanged exclusions,
PG ZERO skips/deselections, U2 exact body, canonical mypy, Ruff/format, installed
wheel/resources and independent finished-code QA/review remain. No tests retired.

Migration0009 source is forward-only and has owner/user FKs and both-dialect partial
indexes.0010 must preserve old auth/workspace/activity data, named constraints,
FKs/indexes and NULL defaults, prove dialect DDL and reject downgrade without
mutation. test_migrations.py:696 onward explicitly compares historical drift and
reflected checks; the plan correctly requires precise updates rather than disabling
these assertions. New ORM fields must not contaminate historical0009 fixtures.

Browser proof remains actual installed app/lifespan/storage with synthetic humans
and synthetic upstream auth, never real Google/own-Chrome acceptance by inference.
Later real two-human validation is separately attributed or HUMAN_PENDING. No LLM
call/prompt change, so no eval scope. No additional test-plan/JSONL artifact written;
step9 and this log carry the review map under the sole-file write restriction.

## Performance and bounded handoff review

No residual required changes. Unique indexed token_hash/code_hmac, keyset invitation
paging20/max50, member cap50, body32KB, pending cap1000/cleanup100, shared bounded
protected buckets and a real lockout deadline constrain work. Existing buckets
mark/is_marked and separate protected region are reuse points, not a claim a
refilling five-token bucket implements lockout. No unbounded cache or provider
network await under membership locks. W/event serialization is an explicit beta
tradeoff; no throughput or latency measurements are claimed.

Implementation remains planning-only now. Step11 acknowledges on-disk0010 can
make live0009 readyz503 during edits; it does not promise uninterrupted200. Only
after source QA/review does the narrowly reviewed preservation handoff occur.
Preserve real workspace/config/auth history, verify ownership afresh, prove clone
upgrade/restore and old data before maintenance, retain storage on failure with no
automatic destructive recovery. No generic ops framework, old-runtime startup
exercise, provider/Chrome impersonation or premature account request is added.

## Completion and decision disposition

Scope accepted as-is; R1/R2/R3/R4 resolved by the concrete revised plan and approved
regression map. Architecture/code-quality/test/performance: zero residual required
changes. No speculative findings, deferred remedy or unanswered decision. Existing
steps2–12 remain the implementation sequence; no extra task or TODO introduced.
No global reality/helper/dashboard attestation is claimed; outside voice disabled
by user (no own children/outside paid calls). Lake Score N/A; no option scoring.

Actual tests NOT RUN. No source/plan/status/config/helper edits, Git, live DB,
process control, browser/provider operations or forbidden-file reads performed.
Only this assigned log appended; prior history preserved. Approval is for this
full plan's implementation contract, not implemented0010 or live/human readiness.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Fresh functional Eng re-review | /plan-eng-review | Full revised plan plus targeted current source/callers | 1 | APPROVE | R1–R4 resolved; no residual required changes |
| Outside review | disabled by user | No children/outside calls | 0 | NOT RUN | No external model coverage claimed |
| Runtime tests/live acceptance | planning-only scope | Reserved for implementation and handoff | 0 | NOT RUN | No execution/readiness claim |

**VERDICT: APPROVE** full plan SHA256
`7f85724af83ccda8ca1022155a609135dbcad4e73631ed783c3bff906373ada9`.
Requested route `gpt-6-astra`; actual runtime identity unavailable in explicit
metadata. No new attestation gate. Global saved-review helpers not run by request.
NO UNRESOLVED DECISIONS


## Corrective addendum architecture review — 2026-10-31

**VERDICT: APPROVE** the complete cumulative
`docs/collective/PLAN_P3a2_invitations_membership.md`, SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`.
No required amendments. This approves the corrective implementation contract,
not the existing implementation, test execution, release or live handoff.

Requested model: `gpt-6-astra`. Independent runtime model attestation is unavailable;
no actual-model identity claim is made. Sole sequential architecture reviewer,
no children. Read current AGENTS.md and installed gstack `/plan-eng-review` and
graphify instructions. Applied functional scope, architecture, code-quality, test
and performance review only, per the explicit caller restrictions. No global
preamble/state/telemetry/upgrade helpers, outside reviewer, paid call or network.
Ponytail full: retain existing boundaries and require only concrete corrections.

### Scope, input binding and navigation

Read the complete cumulative plan, all F1–F4 findings and missing step9 proof in
`agent-logs/reviewer-collective-p3a2.md`, the prior full-SHA approval disposition,
and relevant current source/callers/tests. Independently verified the original
49,737-byte prefix SHA256
`7f85724af83ccda8ca1022155a609135dbcad4e73631ed783c3bff906373ada9`
and appended 12,399 bytes SHA256
`2833bbb9db76ab7b5c726f348ae230913164411bd6aa70c2f7becd1abe2ba9d1`.
The appended bytes include the separating newline and corrective heading;
items13–18 are the only corrective work. Full file: 62,136 bytes. HEAD observed
`174f856ca634117f03ed9013951b294265f712b8`.

Graph first, before source searches: from external
`/private/tmp/collective-continue-query-p1bhzgud`, ran
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'invitations membership join_return' --budget 1500`.
Exit0, 702 matches, 48 shown within the budget, predominantly legacy
`src/agentboard` membership nodes. The project report is dated2026-10-30,
built from833af335; its reported extraction cost is0 input/output tokens, not
independent accounting of this review. The query did not resolve the current
continuation paths; used the plan's named `src/agents_collective` files and scoped
caller searches instead. Source wins. No graph update/reflection/save-result or
project graph write. Graph stale after this log append; stamp left untouched.

Scope challenge: corrective source remains only existing `auth/sessions.py`,
`auth/login.py`, `api/console_members.py`, with owning tests in the already approved
scope. No new module or public boundary needs a second architecture shape.
Retaining one cleanup owner and the existing operation runner is the smallest
complete approach. No schema, migration, credential format, provider admission,
lock-order, event-writer, dependency, CI/U2 or AgentBoard expansion is authorized.

### Architecture and caller review

- **F1 resolved by item13.** Current `start_google` requires a join cookie;
  `create_pending` derives `/join` solely from a selected row; `consume_pending`
  otherwise permits only ordinary login; callback chooses its clean redirect by
  continuation presence. The plan names all four changes. Fixed `join_return`
  records only `/join` with NULL join/OAuth context, returning no continuation and
  issuing an empty-selection session. It neither invents a candidate nor trusts a
  late cookie. Supplied staged proof still must validate, with original TTL and
  no fallback to return-only on failure. Exact selector/duplicate/OAuth exclusion
  and ordinary defaults remain. `consent.validate_login_return` currently acts
  only on `/oauth/consent?flow=`; it cannot authorize `/join`, and needs no edit.
  Mounted no-cookie start/callback/code/Accept proof closes the actual dead end.
- **F2 resolved by item14.** Current cleanup at sessions.py:78–109 removes every
  consumed LoginPending, while issue_session:355–368 freshly reloads that row
  after callback's provider awaits. Retaining consumed but unexpired login rows
  while their bound JoinPending is live protects exactly this interval. Expired
  login rows remain removable; consumed nonjoin rows retain ordinary cleanup.
  Excluding every referenced JoinPending from deletion is essential because the
  existing ORM and0010 FK use SET NULL: even when a bounded login deletion batch
  leaves an unconsumed reference to a terminal join, cleanup cannot turn that row
  into the new empty `/join` context. Fresh handle/id/expiry/admission checks and
  once-only consumption remain. Central cleanup reaches create/consume/staging,
  normal issuance, require_console_user and revoke_session; those callers already
  serialize cleanup under admission. No caller bypass or schema change is needed.
  Capacity includes retained login rows, batches stay100, expiry never extends.
- **F3 resolved by item15.** members_page already has active local IDs, escaped
  labels/roles and self_member_id. A required owner-only select can use those
  projections without another endpoint or User identity exposure. Empty-choice
  handling, duplicate/escaped labels and stale-target rejection are explicit.
  Mounted selection/submission must prove both roles, owner_user_id and exactly
  one Audit/Event; browser keyboard/focus proof remains separate. Server-side
  target admission, sorted User locks, quota and confirmation remain authoritative.
- **F4 resolved by item16.** Its operation rows cover the actual OPERATIONS
  registry and require real mounted HTML/JSON aliases, existing foreign fixtures,
  valid fields/CSRF and applicable actor/target role and state classes. This
  replaces malformed-body/zero-ID evidence as policy proof without discarding
  existing auth-order tests. The genuine bearer requirement is feasible through
  existing issue_api_key/verify_api_key and OAuthTokenStore.exchange_code/load_access
  synthetic patterns (`test_api_keys.py`, `test_oauth_tokens.py`); /v1/me is not
  substituted for OAuth verification. Cookie-free bearer mutations/Accept must
  fail without durable effects. join_stage's anonymous GET exception is retained,
  not promoted to bearer authority. Explicit state/audit/privacy assertions,
  mounted cancel and the identical Leave M1 POST after M2 admission close the
  reported omissions. Original deleting-state and replay policies remain binding.

No concrete correctness, missed-caller, feasibility or authority issue remains in
these remedies. Existing source defects are not declared fixed by this approval.

### Code quality, test and failure review

Reuse is concrete: one fixed keyword on create_pending, existing tuple shape and
callback, shared cleanup predicates, existing projected member data and existing
isolated fixtures. No generic continuation/lifecycle framework, new production
seam or alternate permission path. Public/error/projection behavior, raw-input
validation, CSRF, escaping and provider admission are preserved. The additive
migration stays unchanged; no old-data or FK invariant is relaxed.

Required future evidence (none executed in this review):

```text
sessions/login fixed return -> mounted no-cookie login -> empty selection -> code -> Accept
  invalid/stale/foreign selected proof -> fail, no fabricated selection or autojoin
cleanup under admission -> paused callback + separate committed cleanup -> issue once
  expiry/replay/terminal reference/batch/cap -> refusal or retention, never SET NULL downgrade
members_page select -> rendered target + CSRF + confirmation -> atomic transfer [E2E]
  empty/stale/disabled target -> no partial owner/role/audit/event change
actual mounted operation matrix -> valid actor/target/body + real bearer isolation
  denied policy -> exact durable-state snapshot, only allowed bounded refusal audits
Leave M1 -> admit M2 using new invite -> identical original POST -> M2/history unchanged
real two-connection storage schedules -> both orders + fresh readers
  revoke/expiry/W state/membership/replay -> winner-consistent use/history/roles/events
  guard-zero/guard execution/pre-COMMIT fault -> all domain writes roll back
```

Item17 is concrete and fits the existing service/test boundaries. Current
`test_invites.py:232–295` has flush faults and gather-based final-use/final-slot
races; the addendum retains them and requires the missing controlled schedules.
It names revoke-before/after, expiry after a writer wait, committed archive/deleting
state, and acceptance/replay against Leave/revoke/role/transfer, with both serialized
orders and no resurrection/privilege overwrite. Independent file-SQLite and PG
connections and bounded barriers are required. SQLite's writer gate is BEGIN
IMMEDIATE; its serialization cannot substitute for PG row/FK lock observations.
Existing PG transfer/create/opposing-transfer/disable schedules stay mandatory.

Guard-zero is feasible by advancing the existing clock between the active check
and the guard's fresh timestamp in redeem; guard execution failure can use a
scoped SQLAlchemy hook. `commit_with_events` explicitly flushes domain rows and
Events before `db.commit()` (events.py:27–35), allowing a pre-COMMIT hook after
those flushes without a production seam. Item17 explicitly requires fresh-reader
rollback assertions for uses, Member, Redemption, Audit and Event, removes hooks
in finally, and rejects after-successful-commit failures as rollback evidence.
No sleeps, mocked FK/locks, deadlock/503-as-success or coverage-only substitute.

All this is required proof, not newly executed coverage. No tests are retired or
weakened. No LLM changes, eval or benchmark task is added. Auxiliary test-plan,
JSONL, global saved-review and TODO outputs are intentionally not persisted under
the caller's sole-log write restriction; the approved plan and this map specify
implementation and acceptance work.

### Performance, exit gates and disposition

No new unbounded workload: cleanup retains bounded batches and counts preserved
rows toward existing capacity; correlated reference checks operate on capped
pending state. Selection renders at most50 existing members; no additional data
fetch, cache or lookup endpoint. No new provider call or network await under
membership locks. No measured performance claim is made.

Architecture, code quality, tests and performance: no required amendments.
F1–F4 and the missing step9 proof are addressed as planning contracts; disposition
APPROVE for the full hash above. No unresolved decision or extra implementation
scope. Required sequence remains13→14→15→16→17, then independent finished-code
review. Any new discovered policy defect requires the scoped follow-up in item18.

The original full SQLite gate and actual isolated PG gate remain mandatory with
whole-package combined statement/branch coverage>=90%, unchanged exclusions and
thresholds. Original step10 distinguishes expected SQLite PG-only skips from
ZERO skips/deselections on the full real-PG run; item18 does not waive that policy.
Wheel/resources/import boundary, exact U2, canonical static checks, actual installed
Chromium journeys, independent acceptance/path/blob review and separately reviewed
backup/clone/restore/live handoff remain required. Real two-account acceptance is
separately attributed or HUMAN_PENDING. This review executes or waives none of them.

Only this review section appended; prior log bytes preserved. Plan, source, tests,
config, migrations and other docs untouched. No old Figma WIP contents accessed;
no CLAUDE.md, .claude/settings.local.json, .env/private config or actual DB access.
No app/process/Google/localhost/network/migration/staging/commit operation. Live
app19752/parent19351/exec84404 untouched. No runtime health claim. Graph/index/HEAD
not mutated. No independent runtime model attestation or global helper approval.

Skipped: all runtime/test/browser/live execution, as required by review scope.
Risk: the approved fixes and missing security/race proof still require implementation
and the unchanged acceptance gates before source or live readiness can be claimed.


## Cumulative items19–20 architecture review — 2026-10-31

**VERDICT: REQUIRED CHANGES** for complete cumulative
`docs/collective/PLAN_P3a2_invitations_membership.md`, reviewed SHA256
`0cc3f033ea6ca501812c30d758e51ba9fb780f3aef501fa05884aca77a4ed2e2`.
Item19 needs no amendment. Three bounded item20 amendments below are required
before a new full-hash approval; this is not partial implementation authorization.

Requested reviewer model: `gpt-6-astra`. This interface supplies no self-model
selection or independent runtime attestation; no actual-model identity claim is
made. Sole sequential architecture reviewer, no children. Read current AGENTS.md,
installed gstack `/plan-eng-review` functional scope/architecture/code-quality/
test/performance workflow, Graphify SKILL.md and references/update.md. Explicit
caller restrictions override global preamble/state/telemetry/upgrade helpers,
Outside Voice spawning and auxiliary writes. Ponytail full: only concrete missing
contracts below, no new framework, product edits or expanded acceptance program.

### Binding, scope and evidence

Read the complete 881-line cumulative plan. Full file is72466 bytes. Independently
verified its first62136 bytes retain the prior approved prefix SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`;
the remaining10330 bytes hash to
`b7e88ab611f72f9605b8f189514ec9bb47ac91d6e9578f7997b1e0af817301da`.
Prior APPROVE applies to that prefix, not acceptance of the built F1–F4/item17 work.

Graph query FIRST, before source searches, from external
`/private/tmp/collective-continue-query-p1bhzgud`:
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'invitations membership' --budget 1500`.
Exit0;575 matches,49 shown; predominantly legacy src/agentboard Membership nodes.
It did not orient the current continuation or graph runner, so the named source,
verifier checkpoint and installed APIs were used. Project report2026-10-30,
built833af335 is stale; metadata shows13861 nodes,892 nonempty relative node-source
identities and955 relative manifest keys. Source wins. No project graph query,
detect/extract/update, cache helper invocation or graph output write occurred.

Scope challenge: one existing exact-inventory test plus an isolated postcommit
graph handoff is the minimum requested change. No production route/policy change,
new generalized graph framework or second architecture shape is needed. Existing
APIs cover the core runner; the shortcomings are in calling and reporting them.

Read `agent-logs/verifier-collective-p3a2.md`, including the bounded FAIL checkpoint.
Its evidence remains1732 passed/1 failed/1045 PG skips; combined6977/7410 =
94.15654520917678%, Ruff/format34 paths, mypy353 files and exact U2 pass. These are
attributed existing receipts, not tests rerun by this reviewer. Coverage passing
does not make the failed full run accepted. The incomplete private PG helper
remains UNREVIEWED / NOT EXECUTABLE; neither read nor invoked in this review.
Fresh candidate/helper/input bindings and independent acceptance remain necessary.

Current sessions.py has fixed join_return and retained live-join cleanup;
login.py uses the fixed return and console_members.py renders the nonself select.
Named mounted matrix/continuation/race/fault tests now exist. This source inventory
supports the stated implemented checkpoint, not independent finished-code acceptance.

### Architecture and exact required amendments

**R1 — item20 lines825–828: make host semantic execution mean sequential delegated
extraction explicitly. Severity P2; confidence high.** Installed Graphify
SKILL.md:216 and259–275 requires Agent-tool extraction when available and gives
Codex spawn/wait/close equivalents. The cumulative plan's item1 says no children;
item20's "Host runner performs" does not resolve whether a runner may delegate or
instead read/extract documents inline. A compliant sequence is available without
parallel work or provider calls. Amend item20 to require host-managed semantic
chunk delegation, one chunk at a time, explicit `gpt-6-luna` extraction role (or
another explicitly authorized role), installed extraction-spec and approved
snapshot paths only, structured result/usage collection, then close before the
next chunk. Clarify the narrow future graph-stage exception to item1's no-children
wording, or have the parent serially dispatch chunks while the runner is suspended.
Only the dedicated runner publishes graph outputs. No inline one-by-one extraction
when delegation is available; unavailable delegation must be reported and leave
semantic publication pending, not trigger external-provider/key/install fallback.
This review itself still has no children. This is a scheduling clarification,
not authorization for a new runtime or agent framework.

**R2 — item20 lines842–845: specify the bounded UNKNOWN accounting adapter.
Severity P2; confidence high.** Installed `graphify/report.py:189` formats both
counts with `:,`; neither None nor 'UNKNOWN' can be passed there. Installed
SKILL.md:603–623 adds counts to numeric totals and formats them numerically;
null totals/counts cannot be fed through that block unchanged. Current cost.json
already has historical numeric0 fields plus totals_incomplete/!totals_complete
and a note that zeros exclude unmeasured work. Preserve its19 historical runs and
that disclosure. Amend the plan to name a private runner-only adapter: append
nullable unknown semantic counts/status separately from measured structural work;
retain numeric historical fields only as explicitly incomplete recorded subtotals,
never as measured complete totals; bypass the stock numeric accumulation for
unknown values. Generate the report in memory with supported numeric structural
inputs, then replace exactly the generated Token cost line with structural cost
plus semantic UNKNOWN/total incomplete before publication (assert one match and
fail closed on format drift), or specify an equally small compatible rendering.
Do not publish an intermediate fabricated0 claim or modify installed toolkit code.
Require a bounded future adapter check/read-back for JSON null/status, historical
preservation, no null arithmetic and final report wording. No extraction/provider
call is needed to check this formatting contract. Merely asking report.generate
for UNKNOWN or following Step9 literally is not executable as written.

**R3 — item20 lines825–833: retain unchanged AST resolver context during changed-file
extraction. Severity P2; confidence high.** Installed `graphify/extract.py:7168–7220`
accepts `resolution_context_nodes` and `resolution_context_edges`. Installed
`graphify/cli.py:3809–3945` explains and implements their use because a changed
caller otherwise loses calls to an unchanged callee on merge. build_merge's AST
replacement does not reconstruct those missing edges; node-count/shrink and source
identity checks can still pass. Amend the existing extract call contract to supply
read-only AST-tier nodes and structural resolver edges from the safe, live,
UNCHANGED baseline corpus, filtered against the approved input list and incremental
unchanged_files; exclude changed/deleted/excluded/unknown sources. Keep the bounded
resolver metadata and canonical identities as in the installed CLI, with root and
cache_root explicitly set to snapshot. Pass explicit ast_sources/extracted_sources
to build_merge as already planned. Check representative changed-to-unchanged call
relationships in the staged result, not only label hits or node counts. Invalid
baseline/context must stop this handoff rather than adopt the CLI's fail-open
empty-context fallback. This reuses two existing API parameters and metadata
filtering, not a new graph engine, full rebuild or product change.

Disposition: R1–R3 pending planner amendment and separate full-hash re-review.
No other required scope expansion. In particular, no plan to rewrite invitations,
relax old assertions, implement an archive feature or change live guards is needed.

### Verified feasibility and boundaries retained

- Item19's16 literal tuples exactly match10 console_members decorators and6 join
  decorators, unconditionally mounted by app.py:605–606. The existing owning test
  at test_app_edge.py:634–707 retains its recursive inventory, exact equality and
  following OAuth/MCP/status/cache assertions. Adding only those literals/comment
  is sufficient for the reported stale oracle; no actual-derived expectation or
  production fix is justified. Its explicit path-allowlist addition closes the
  missed-file issue. Fresh full verification remains required after the edit.
- Installed detect_incremental supports explicit manifest_path, follow_symlinks,
  google_workspace, extra_excludes, gitignore and cache_root, but no file-list
  parameter (detect.py:2553). The filtered committed-public snapshot is therefore
  a real read boundary. Relative manifest keys and root=snapshot are supported;
  gitignore=False and no .git prevent parent ignore drift. Safe-public classification
  precedes blob reads; tracked status alone is insufficient.
- cache.py:429–524 keys approved content PLUS canonical lower-case relative path,
  stripping Markdown frontmatter; a raw blob SHA alone is not its cache key.
  cache.py:933–1015 uses version/schema AST directories and prompt-fingerprinted
  semantic namespaces with a legacy fallback. Use these installed identities only
  on approved snapshot inputs, retain only provenance-approved cache entries, and
  never bulk-open unknown legacy entries. Portable source/ID reanchoring and
  relative stat-index persistence exist. The plan's no-private-path publication
  check and per-concrete-cache-file allowlist remain necessary.
- build_merge(root, directed, ast_sources, dedup_llm_backend=None) is supported
  (build.py:1921); it preserves layers/hyperedges. save_manifest supports full
  scan_corpus and clear_semantic (detect.py:2294); the installed stamped-output
  filter must still be used before stamping semantic results. Failure stays
  unstamped and stops publication under the plan's stricter gate.
- export.to_json supports force=False and built_at_commit (export.py:272).
  Its oversize-baseline branch can overwrite without comparing size, so item20's
  explicit pre-export parse/size/integrity gate is material and must remain.
  The output allowlist covers the named persistent products and actual AST/semantic
  cache layouts; intermediates stay private. Never mirror cache deletions or add
  previously untracked cache directories. Existing dirty query stamp is excluded.
- Unsafe/unknown cached-source resolution is a bounded metadata/exclusion review,
  not permission to read originals or silently prune them. If provenance cannot
  be resolved from approved metadata, stop and return the exact unresolved set;
  do not publish partial corpus or build a generalized classifier/framework.
  Proven deletions and exclusion changes must not be conflated by detect results.
- Graph-only child commits need exact individual parent/path/blob/runtime-manifest
  review, not generic ancestor permission. Comparing indexed-input digest prevents
  recursive refresh. Later source/docs changes queue another runner; source/config/
  app ownership/start guards and normal hooks remain intact. No graph-only child
  proves current runtime health or two-human invitation success.

### Code quality, tests, performance and exit gates

Quality: use existing source contracts and installed graph primitives; only three
small execution contracts need amendment. No additional module/dependency or
product seam. Fail closed on unknown source provenance, extraction failure,
format drift or lost context rather than laundering partial evidence.

Required future proof map (nothing executed here):

```text
literal inventory amendment -> owning test -> freshly bound full SQLite/static/U2
  unexpected extra/missing tuple -> exact equality still fails
stable public commit -> positive snapshot -> incremental AST + delegated semantics
  unchanged resolver context -> changed-to-unchanged edges retained
  unknown provenance/failed chunk -> stop, no publication or successful stamp
  UNKNOWN ledger adapter -> parseable cost + honest final report, history retained
staged graph -> integrity/coverage/query review -> exact graph-only normal-hook commit
  unchanged indexed-input digest -> no recursive refresh; later docs -> next runner
```

No tests retired. No new benchmark/eval suite warranted. Existing full real-PG
zero-skip/deselection gate and combined statement/branch coverage>=90%, installed
wheel/resources/import boundary, actual Chromium journeys, independent Sol source
acceptance, separately reviewed local backup/clone/migration/start handoff and real
two-human acceptance (or explicit HUMAN_PENDING) remain mandatory. Graph freshness
and the1732 SQLite passes do not replace any gate. F1–F4/item17 are not independently
accepted by this review.

Performance: changed files plus eligible caches and unchanged metadata avoid a
whole-corpus re-extraction. Sequential semantic chunks respect repository concurrency;
no elapsed-time or token savings claimed. UNKNOWN accounting is a reporting contract,
not permission to spend. Unknown-source handling remains a finite pending list.

Only this log appended; prior49959 bytes preserved. Plan/source/tests/config/other
docs not edited. No forbidden files, real env/config/DB, or old5 Figma contents
accessed. No browser/Google/localhost/network, process probes, migrations, staging,
commit, graph run or app action. HEAD174f856ca634117f03ed9013951b294265f712b8 and index
untouched; app19752/parent19351/exec84404 untouched/unprobed. Dirty graph query stamp
SHA88d36b5a4023ff5990b46a9f92c574cf70d428385417cf6d6d790edd9d4e52b2 preserved.
Graph stale after this log append. No global gstack saved-review claim.

Skipped: all test/runtime/browser/graph execution and model runtime attestation.
Risk: cumulative approval is pending the three item20 amendments; source, PG,
wheel/browser/live and two-human acceptance remain independently gated.


## Fresh cumulative R1–R3 re-review — 2026-10-31

**VERDICT: APPROVE** the complete cumulative
`docs/collective/PLAN_P3a2_invitations_membership.md`, full SHA256
`2f05ee8fde5781d84c42f0e48e5f4f2d5fa1ed155303a145a2da52d18b9be01b`.
R1–R3 are CLOSED. No remaining required amendment or introduced concrete defect
found. Item19 needs no change. This is full cumulative plan approval, not partial
coding authority, finished-source acceptance or permission to execute the PG helper.

Requested review role/model: explicit `gpt-6-astra`. This interface has no self-model
selection control or independent runtime attestation; no actual-model identity
claim is made. Sole reviewer, no children or parallel agents. Read live AGENTS.md,
installed gstack `/plan-eng-review` functional scope/architecture/code-quality/
test/performance instructions, Graphify skill/query/update instructions and the
latest planner closure map. Caller restrictions override global preamble/state/
telemetry/upgrade calls, Outside Voice spawning and other artifact writes. Ponytail
full: bounded closure review, no new framework or acceptance-program expansion.

### Input binding and scope

Read the cumulative plan and exact current item20 clauses. The first62,136 bytes
retain approved prefix SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`
(the approval at this log's lines601–603). The region after that prefix and before
item20, including its heading/separator and literal item19, retains SHA256
`0313d67a5f49e11a31880bec87cb11402f1c6a4c3e5cda3bca72193c940641a7`.
The complete suffix after byte62,136 hashes to
`190aa5c6d0d3f23893ed78ee702c88c152671a2212a776be3230326bce1c146f`.
All match the latest planner binding; the prior rejected full SHA0cc3f033 remains
historical evidence. Prefix length is bytes, not321 lines; 3220f086 is the approved
hash identifier. Unchanged product policy and items1–19 were not reopened.

Graphify orientation preceded raw source searches. External CWD
`/private/tmp/collective-continue-query-p1bhzgud`, command:
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -B -m graphify query 'test_app_edge' --budget 1800`.
Exit0,405 matches/56 shown; found tests_collective/test_app_edge.py and
src/agents_collective/app.py. Legacy neighbors and truncated results did not
resolve installed runner APIs, so used the named current files and installed
Graphify code. The project report dated2026-10-30 is stale, with13861 nodes;
its large-corpus warning remains applicable to future semantic work. No source
claims rely on graph recency. No project query/detect/extract/update/cache write.

Scope challenge: one literal test inventory correction plus a future isolated
postcommit graph handoff. Existing Graphify APIs cover extraction/context/merge/
cache/export; one private accounting adapter covers the numeric renderer boundary.
No new public component needs a second architecture shape. No toolkit/config,
product behavior, dependency, schema, migration or unrelated test expansion.

### Concrete closure map

**R1 CLOSED — plan786–794 and843–865.** The future graph stage explicitly excepts
item1's no-children rule only for semantic chunks. Uncached approved snapshot
files are grouped20–25 per chunk (one image per chunk), with one explicit
`model:gpt-6-luna` agent, structured result/usage validation and wait/collect/close
before the next dispatch. Only the dedicated runner caches/merges/publishes;
unavailable delegation/model selection leaves publication pending, with no inline,
provider/key/install fallback. Installed Graphify Part B requires delegation;
the repository's sequential constraint controls scheduling. The named installed
`/Users/shaleen/.agents/skills/graphify/references/extraction-spec.md` exists and
supports CHUNK_PATH. Its SHA256 is
`f72a6d2dfa67446f06f27a8f0053af1adc8d53b02e393c8472045f6740c6183e`.
The .codex compact prompt is a different installed variant; this is not a defect:
the plan explicitly pins the same .agents prompt for both cache operations and
chunk instructions. Do not silently substitute variants during execution.
Installed cache.py:1233/1379 supports root, cache_root and prompt_file on both
check_semantic_cache/save_semantic_cache. No semantic agent was dispatched here.

**R2 CLOSED — plan874–895.** The private in-memory accounting_adapter preserves
all19 historical cost runs and their exact values/disclosure/incomplete flags,
keeps historical numeric subtotals explicitly incomplete, and appends nullable
unknown semantic counts/status separately from structural counts. It bypasses
stock Step9 null arithmetic and numeric formatting. Installed report.py:189 is
exactly the numeric `- Token cost: ... input · ... output` line described in the
plan. report.generate receives supported numeric structural inputs, then exactly
one full matching line is replaced in memory before any publication. Zero/multiple
matches or format drift stop publication. UNKNOWN semantic/total-incomplete wording
is explicit; the measured-usage branch still discloses incomplete historical totals.
The planned bounded legacy-ledger/unknown-sample self-check covers preserved history,
JSON null/status/flags, arithmetic avoidance and the final single cost line.
Current cost.json independently has19 runs, numeric0 historical totals,
totals_incomplete=true/totals_complete=false and the unmeasured-cost disclosure.
No renderer, adapter, ledger mutation or self-check was executed by this reviewer.

**R3 CLOSED — plan827–841 and860–865.** Installed extract.py:7168–7220 accepts
resolution_context_nodes/edges and documents changed-to-unchanged direct/member/
callback resolution. Plan context is AST-tier baseline only, intersected with
approved public inputs and incremental unchanged_files, excluding changed/deleted/
excluded/unknown sources, normalized to snapshot with root/cache_root explicit.
The bounded identity, callable/class/language/resolver fields and structural
contains/method/inherits edges match installed cli.py:3809–3945. Endpoint and
metadata validation fail closed instead of adopting the CLI's catch-and-empty
fallback. Context is resolution-only; build_merge receives explicit ast_sources
and chunk extracted_sources, including empty successful code extraction, matching
build.py:1921 onward. Representative changed-caller→unchanged-callee relationships,
including applicable member/callback cases, must be checked against approved source
and staged graph before publication. Node counts/label hits alone cannot pass.

Disposition: R1–R3 fully addressed as planning contracts. No unresolved choice,
required follow-up amendment or additional implementation task from this review.

### Architecture, quality, test and performance disposition

Architecture — no issues found. Safe committed-public selection precedes content
reads; tracked status alone is insufficient. Snapshot is the actual read boundary
because detect_incremental has no input-list argument. Unsafe/unknown provenance
stops for bounded resolution; no partial publication, forced shrink or failed
semantic stamping. Narrow tracked-output publication, independent Sol review,
normal-hook graph-only commit and exact descendant/runtime/input-digest guards
remain intact. Subsequent source/docs commits hand off again; unchanged indexed
inputs prevent graph-refresh recursion. No generic HEAD/ownership bypass.

Code quality — no issues found. Existing installed parameters and cache/merge
contracts are reused. The accounting exception is private, bounded and checked;
it adds no helper file, framework or toolkit patch. Spec mismatch, lost resolver
context, unsafe baseline, missing chunk or report-format drift fails closed.

Test review — no issues found in the plan's required proof. Current owning test
at test_app_edge.py:634–707 still has the old literal set and exact equality plus
OAuth/MCP/status/cache assertions. Item19's16 literal pairs match the10
console_members and6 join decorators, mounted at app.py:605–606. Its authorized
edit changes only that test's literals/comment; expected routes are not derived
from actual runtime routes. Existing assertions and the old set remain intact.

```text
item19 literals -> owning test -> fresh input binding -> full SQLite/static/mypy/U2
  unexpected extra/missing route -> exact equality continues to fail
safe commit snapshot -> sequential semantic chunks -> validated results/usage
  unavailable delegation/invalid chunk -> pending/stop, no publication
changed AST + safe unchanged resolver context -> retained cross-file call checks
legacy cost ledger + unknown usage -> null/status/history/one-line renderer check
staged outputs -> independent Sol review -> exact graph-only normal-hook commit
  unchanged input digest -> no recursive refresh; next source/docs -> new handoff
```

These are future required checks, not executed proof. No tests retired or new
benchmark/eval suite added. Saved verifier evidence remains1732 passed/1 failed/
1045 PG skips, combined6977/7410 =94.15654520917678%, static34/mypy353/U2 pass.
The stale route oracle is the recorded full-SQLite failure; passing coverage does
not make that run accepted. The incomplete old private PG helper remains
UNREVIEWED / NOT EXECUTABLE and was neither read nor invoked. Fresh input/helper/
candidate binding and independent finished-source review remain required.

Performance — no issues found. Changed-file extraction, eligible cache reuse and
bounded unchanged resolver metadata avoid an unauthorized full re-extraction;
semantic work is sequential and scoped. No measured cost, speed or savings claim.
The corpus warning and UNKNOWN accounting do not authorize external spending.

Approval readiness: PASS for the complete bound plan; R1–R3 closed. Full real-PG
zero-skips/deselections and combined coverage>=90%, wheel/resources/import-boundary,
actual Chromium, independent Sol source acceptance, separately reviewed local
backup/clone/migration/start and real two-human acceptance (or HUMAN_PENDING)
remain mandatory. Plan approval accepts or waives none of these execution gates.

### Preservation and limits

Only this reviewer log appended; its prior64,096 bytes/SHA256
`73d2c3b0a3e4650992c928193773da2ea1434c51588c5b647dcd1a71081be362`
preserved. Plan/source/tests/config/other docs unchanged by this review. HEAD
`174f856ca634117f03ed9013951b294265f712b8` and index SHA256
`6e276c0c4b1c4c64bc0f0644161758fe434abcc46b29f726413fcba2361dea61`
were read only. Dirty graph query stamp SHA256
`88d36b5a4023ff5990b46a9f92c574cf70d428385417cf6d6d790edd9d4e52b2`
preserved. No forbidden/private/settings/real-env/config/DB/old5 Figma content
access; no tests, browser/Google/network, process probe, migration, staging, commit
or project graph action. App19752/parent19351/exec84404 untouched/unprobed.
Graph stale after this log append. No global saved-review or runtime-health claim.

Skipped: execution, acceptance tests, graph refresh and runtime model attestation.
Risk: implementation and every unchanged PG/wheel/browser/source/live/two-human
gate still require their own successful evidence; this review approves only the plan.


## 2026-11-01 — Factual local0010/manual-Chrome closeout

Existing separate Astra APPROVE of the private manual PLAN.md SHA
87e3006c547bbb699451362be1f1d98d9a930bf6134f8bd94acd1dc80b891065
(REVIEW.json SHAf9a209f517124eb231a63d0f9fb95c73d467070e0d2c7fe5fdf10aa55ab8aa58)
authorizes this item9 factual closeout. No new Astra verdict is claimed. The
appended items10–12 steering changes browser/commit ordering only; exact source/
status path/blob review before commit remains pending. Prior checkpoints remain.

Parent-accepted operational receipt: /private/tmp/collective-p3a2-stopfix-_w_h3oeu/receipt.json;
ACTUAL_MIGRATION_PASS, anonymous smoke, FRESH_RUNTIME_PASS, OWNED_READY. Accepted
app93347/parent92545 in retained session48509; keep app/session running. Parent
records independent Nietzsche result approval. No fresh runtime probe occurs here.
User-reported manual PASS: new workspace, one-use member invite, second-account
acceptance, reload membership, revocation ("All checks passed"). /join code entry
exists but was not separately reported, nor were no-JavaScript, lost-response,
leave/transfer or preview-only gating. No automated browser/screenshot/storage
proof is inferred. WHEEL_PENDING; synthetic browser harness STOPPED by user choice.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY. Agent registration/scopes, tasks/review/
domain MCP/A2A pending; public HTTPS/native compatibility and logout redirect deferred.
Documentation author: original parent-selected gpt-6.1-sol, sole worker/no children;
installed gstack /document-release functional factual/coverage/consistency workflow,
Ponytail full. No global preamble/state/telemetry/network/upgrades. Known-section
edit; no graph query. Graph stale; no graph write. No test/runtime/config/env/DB/
process action, staging or commit in this pass. Earlier history/failures preserved.
