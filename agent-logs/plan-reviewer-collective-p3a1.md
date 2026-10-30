# P3a1 independent plan review

2026-10-31, Asia/Singapore. **REQUIRED CHANGES — not approved for implementation.**

Target: `docs/collective/PLAN_P3a1_workspaces.md`.
Reviewed full-file SHA256:
`79cdfeba11cad6413d98b69ab5f5ec3f6c3de55b8bfafcff7167625f26671de1`.
Verified HEAD: `d006f7f2179d2b074ae836da0162859895b9651c`.
Verified branch: `claude/project-pivot-plan-2afb77`.

Requested role: separate GPT-6 Astra (`gpt-6-astra`) plan reviewer. This interface
does not independently attest the actual runtime model or expose a model selector;
no verified model-selection claim is made. This reporting limit is not a gate.
Sole active reviewer; no children or parallel agents launched. Planner artifacts
were read, not edited. This receipt is the only file written.

## Scope and workflow

Applied the installed gstack `/plan-eng-review` functional workflow: scope challenge,
architecture, code quality, tests and performance. Also read graphify and its query
reference, Ponytail full, and Supabase PostgreSQL best-practices instructions plus
partial-index and deadlock-prevention references before reviewing schema design.
User restrictions override global preambles, state/telemetry, auxiliary reports,
Outside Voice child dispatch and interactive approval questions; none performed.
This is the separate challenge to Sol's plan, not another self-review vote.

Read-only graph orientation ran BEFORE repository source searches:
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'workspace' --budget 2500`
from `/private/tmp/collective-continue-query-p1bhzgud`. It surfaced
WorkspaceNotFound, app, session, console-key, admission and migration callers.
The CLI exceeded the requested output budget; relevant source was then checked
directly. Project report header confirms 2026-10-30, build833af335,13861 nodes,
0/0 recorded extraction tokens: stale against this HEAD. No graph/vocabulary/cache
write or refresh. **Graph stale** after this documentation receipt.

Memory was consulted only for the invited-group/independent-owner framing;
the current architecture and three current status documents govern. Their local
Google/SDK/new-family revocation success is accepted saved evidence, not rerun.
No renewed auth gate, staging URL question, native-host demand or logout change.

Scope disposition: keep the proposed human-only create/list/get vertical. Compared
full invitation/join with the smaller workspace foundation and selected the latter.
The single operation runner hides authentication/transaction policy from both HTML
and JSON adapters. Scanner, membership guards and transactional events are required
by the original architecture, not optional complexity to discard. Invites, member
mutation, agents/scopes, domain REST/MCP, tasks, inbox, streams and A2A remain later
slices. P3a1 does not complete P3a or the MVP. No framework or dependency is needed.

## Numbered required changes

These are plan-contract gaps, not claims that unimplemented code has an exploit.
The planner must revise the named sections, then submit the new full hash for review.

1. **[P1, high confidence] Freeze output allowlists, particularly owner identity.**
   Tasks3/5 name strict WorkspaceOut/Page but define detail as “workspace fields
   plus caller role” while task1 includes owner_user_id. The exclusion of identities
   and other users' metadata points in the right direction but does not resolve
   this conflicting shorthand. Actual `auth/sessions.py::resolve_user` assigns
   User.id=upstream subject (lines252–268), so serializing owner_user_id can disclose
   the provider UUID to a synthetic viewer now and an invited member later.
   Specify exhaustive create/detail/list-item/page-envelope fields, marker pointer
   shape and nullable next-cursor representation in tasks3/5. Explicitly omit
   owner_user_id, member.user_id, provider identifiers, email and nested ORM objects;
   retain only the caller's role unless another field is explicitly justified.
   Require exact-key assertions for create/get/list and HTML using an authorized
   second-user member fixture, not only foreign-nonmember404. This is a DTO
   projection clarification, not a new privacy subsystem.

2. **[P2, high confidence] Make the POST envelope and admission/validation order
   executable without guessing.** Tasks3/6 require unknown-field rejection and
   WorkspaceCreate; task4 accepts “validated args” before opening fresh auth, whereas
   the diagram puts validation after fresh authority/CSRF. The transport field
   carrying CSRF and its removal before domain-schema validation are not specified.
   Current `api/console_keys.py::_parse_key_input` explicitly allows csrf_token in
   JSON and form; `_csrf` consumes that body field separately. State the same exact
   envelope policy for the new routes (including types, missing/null behavior and
   whether any CSRF header is accepted), stripping only the transport field before
   strict WorkspaceCreate validation. Pin the order: existing outer middleware
   guards; IP admission; raw security evidence; fresh cookie/admission and verified
   user rate check; bounded body decoding/CSRF extraction; exact Origin/session-CSRF;
   domain validation/scan and operation. A bounded parser callback inside the one
   runner is sufficient; do not introduce a second cached-principal transaction.
   Document precedence when malformed JSON cannot yield a CSRF field, and preserve
   outer413/host-denial precedence. Add mixed-failure tests (no/revoked cookie plus
   malformed body, bad CSRF plus invalid domain fields, IP limit plus malformed
   body), and positive natural form/JSON requests with the declared CSRF field.
   This resolves the matrix's401/403/422 expectations without new product decisions.

3. **[P1, high confidence] Preserve raw security-input ambiguity until rejection.**
   Tasks4/6 say actual cookie/Origin and reuse the console pattern, but that pattern
   currently reads `request.cookies.get(cookie)` (`api/console_keys.py:45–48`).
   It cannot establish uniqueness after dictionary parsing. By contrast,
   `auth/consent.py::read_browser_security_inputs` (lines103–150) explicitly reads
   raw ASGI Cookie/Origin fields and rejects duplicate security names, including
   conflicting __Host-/unprefixed aliases. The app's special raw OAuth Host/Origin
   guard does not cover `/console/*` (`app.py:286–292`). Make the workspace policy
   explicit: inspect bounded raw fields before lossy conversion; reject repeated
   session cookies within/across Cookie fields and security-name aliases; retain
   the existing exactly-one exact Origin requirement for writes; choose a single
   unambiguous Content-Type and reject duplicates instead of silently selecting one.
   Reuse the public raw-input helper where its behavior fits, or write a narrowly
   scoped workspace reader with the same required checks; do not extract/refactor
   the whole auth stack. If reusing the helper, map its Unauthorized on invalid
   Origin to the plan's write403 contract deliberately rather than accidentally
   changing that contract. Raw ASGI tests must cover repeated identical and
   conflicting cookies/Origin/Content-Type, aliases, ordinary unrelated cookies,
   and valid A-cookie+B-bearer remaining A. Authorization remains irrelevant to
   console authority; do not turn this into bearer authentication.

## Architecture review

Disposition: required changes1–3; otherwise the architecture is coherent for scope.
Fresh verification locks ConsoleSession then User in the operation transaction
(`sessions.py:383–422`); `require_admitted_owner` checks configured issuer/provider,
canonical UUID and allowlist (`api_keys.py:101–132`). Its admission is not membership.
The plan correctly adds active-member joins, opaque foreign/absent404, role checks
after membership, archived reads and deleting invisibility. Fixed login link and
fixed unauthenticated /login redirect preserve the current continuation guards.

User lock before retained-owner count makes the quota race serializable; SQLite's
BEGIN IMMEDIATE and PG row locks are accounted for. Both dialect predicates are
specified for active-member and active-owner unique indexes. Exactly-one matching
owner is a service invariant of atomic creation, not falsely advertised as a CHECK.
The scalar revoked_by FK does not enforce same-workspace revocation: acceptable
here only because it is always null and no revocation writer exists. Later member
mutation must review scoped/composite revoker integrity and purge lock order.
Do not introduce that future subsystem into P3a1.

Event-tail ownership is sufficiently explicit in task2: domain/audit flush first,
fixed PG transaction advisory lock, event insertion then immediate commit, detached
response prepared before commit, no closed-begin-context reuse. Reads close their
own transaction without events. Task8's single-writer static check and rollback/
ordering proofs cover the new boundary; verify read paths never invoke the tail
helper as part of those tests. No event transport exists to expose audience data;
IDs-only refs and absence of peer text match original §§4.3/4.10.

No separate architecture finding for packaging: pyproject.toml:41–46 selects both
src packages for the Hatchling wheel; no exclusion of the proposed contract JSON
was found in the current root ignore rules. Files placed under agents_collective
fit that package layout without a pin/config change. Actual resources do not exist
yet, so installed-wheel inclusion is NOT verified. The plan already requires a
distribution install/import/resource test; execute it from outside the source
checkout so source-path fallback cannot falsely pass. Missing/invalid resource
must remain fail-closed as planned.

Red-flag screen: no competing domain writer, duplicate policy registry, speculative
load_scoped, agent authority shim or general plugin framework proposed. Strict
transport parsing and service validation have distinct boundaries, not redundant
business policy. Canonical/packaged rules are intentionally duplicated with byte
equality tests. The DTO and security-envelope ambiguities above are the remaining
information leaks between those boundaries.

## Code-quality review

Disposition: required changes1–3. Reuse verified session/admission/CSRF/error/DB/
bucket primitives; avoid importing private console-key parsers. Proposed operation
registry serves both actual adapters and matrix coverage, as original §4.7 requires.
No standalone generic authorization framework or second identity model is justified.
Raw+normalized scanning, UTF-8 service limits, escaping and markers are necessary;
none claims to make shared text trusted. Generic error handling must retain no-body/
no-credential logging and must never translate arbitrary integrity failure to success.

Cleanup/caller review found no existing production user-delete/purge path requiring
new workspace cleanup now. Session cleanup deletes expired sessions/pending rows;
API-key cleanup deletes keys, not Users. key_store relies on per-test DB disposal
or owned-schema CASCADE cleanup, so no hardcoded user-first teardown was found.
Existing test_migrations user deletion uses a separate user without new workspaces.
Migration head and historical inventory assertions do need the task7 scoped update;
the plan names that obligation and preserves historical0008 tests. Registry/env
imports register new models without a migration-environment rewrite.

## Test review

Disposition: add the concrete contract cases in changes1–3; retain the planned
positive/cross-tenant, both-backend matrix and concurrency/rollback/resource checks.
Existing pytest/pytest-asyncio, httpx ASGI and migration fixtures are adequate.
File SQLite and separately owned PG are correctly required for races, not a shared
in-memory connection. No suite or new test was run during this review.
Raw-header/cookie ambiguity must use raw repeated fields, not a dict that removes
the evidence before the route sees it. DTO non-disclosure needs an authorized peer
fixture as well as foreign denial. Native browser proof remains future synthetic
verification, not a new provider/staging/native-app gate. Frozen AgentBoard/U2,
dependency pins and coverage thresholds remain unchanged acceptance constraints.

## Performance review

No additional required finding. Bound20/max50 SQL keyset pages, projected summaries,
indexed active-member filtering and no Python ID materialization avoid N+1/unbounded
list work. Retained quota20 bounds provisioning; body cap32KB bounds scanner work.
Fresh session/user locks serialize same-user activity and the event-tail lock
serializes global event commits; this is intentional at the single-process beta
scope, not a measured throughput claim. Raw-body limits are representation limits:
do not claim every possible escaped JSON or browser CRLF representation of a
normalized8KB brief fits32KB. Document/test boundary behavior using the existing
limit rather than adding an unrequested parser framework.

## Final disposition and limits

**REQUIRED CHANGES: 1, 2, 3.** Console-only staging, scan summary, retained-row quota,
signed cursor and deferred invitations are otherwise acceptable design choices.
No implementation authority is issued for this hash. A revised plan and new full
SHA256 must receive separate approval before coding. No new human approval flow.

Source inspection and Git/hash reads only; no tests/build, browser, live database,
provider, app configuration, process operations, Git mutation or forbidden file
reads. Existing live schema0008 and runtime remain untouched. No global telemetry,
learning writes or graph writes. External skill QA/JSONL/global review artifacts
were not persisted under the user's write-only restriction. No qualified scanner/
external security certification or runtime proof is claimed.

## GSTACK REVIEW REPORT

Target SHA256: `79cdfeba11cad6413d98b69ab5f5ec3f6c3de55b8bfafcff7167625f26671de1`.
Scope: P3a1 plan only. Architecture:3 contract findings. Code quality: same3,
not duplicate findings. Tests: specified additions; NOT RUN. Performance: no new
finding, unmeasured. Outside Voice: this separate reviewer; no children.
Outcome: REQUIRED CHANGES. Suppressed confirmed findings: none. Follow-up owner:
Sol planner revises; separate Astra re-review of new hash. Only persisted artifact:
`agent-logs/plan-reviewer-collective-p3a1.md`.

## R2 independent re-review — APPROVE

2026-10-31, Asia/Singapore. **APPROVE** the complete R1+R2 plan at full SHA256:
`724b35c3bbdec9f30a35eee3f4310fe188bda5cf6343b3e1f582c405329b79cc`.

This supersedes the R1 required-changes disposition for this exact new hash only.
The original review above remains historical. Verified by reading bytes: the first
38,589 bytes hash to R1's full
`79cdfeba11cad6413d98b69ab5f5ec3f6c3de55b8bfafcff7167625f26671de1`.
HEAD remains `d006f7f2179d2b074ae836da0162859895b9651c`; tracked diff is empty.
The R2 override paragraph resolves the older shorthand rather than silently changing
the unchanged scanner, event, membership, migration or verification requirements.

Requested separate reviewer role remains GPT-6 Astra (`gpt-6-astra`); runtime model
selection remains independently unattested, not an approval gate. No children or
parallel agents. Applied the already loaded gstack /plan-eng-review functional
architecture/code-quality/test/performance checks to the three dispositions and
their interactions with the complete plan, with Ponytail full scope discipline.
No new codebase orientation was necessary: only known helper/caller sections were
read. The prior read-only graph orientation remains applicable; no graph query or
write repeated. No global preamble/state/telemetry or auxiliary artifact.

### Findings closed

1. **R1 finding1 CLOSED.** R2.1 defines exhaustive WorkspaceOut, WorkspaceListItem
   and WorkspacePage keys, exact marker pointers and always-present nullable
   next_cursor. Explicit detached projection prohibits ORM/relationship leakage;
   both own and authorized-peer JSON/HTML tests cover provider UUID/email exposure.
   Cursor payload contains only version, last workspace ID and limit. The freshly
   verified actor participates in the domain-separated HMAC input, not serialized
   payload; canonical parsing and cross-user replay tests preserve privacy and
   binding. No identity field is needed in either domain DTOs or page cursors.

2. **R1 finding2 CLOSED.** R2.2 pins body-only csrf_token, rejection of header/query
   alternatives, duplicate-envelope failure and removal of only that transport
   field before strict domain schema validation. Explicit stage ordering supersedes
   the earlier prevalidated-args diagram. IP admission and raw checks precede
   bounded undecoded body collection; fresh session/admission checks then occur in
   the sole operation transaction before decoding/CSRF/domain validation. Buffering
   first is acceptable: it avoids DB locks during client receive without caching
   authority. Local413-before-revoked401 is explicitly documented, while bounded
   malformed input still loses to revoked401. Mixed-failure and delayed-receive/
   revocation tests specify the intended behavior. Plain-string Request/path
   adapters prevent framework validation from changing that ordering.

3. **R1 finding3 CLOSED.** R2.3 defines the bounded workspace-local raw reader,
   exact reserved names and environment alias policy, repeated-field checks,
   deterministic error precedence and non-reflecting errors. Its five adapter
   callers are enumerated; it returns security evidence, not authenticated authority.
   Known-source checks of consent.read_browser_security_inputs and tokens.extract_prefix
   confirm the cited raw strategy and token-prefix helper are compatible. The
   prefix helper supplies shape/prefix extraction only; fresh verification still
   supplies authenticity as explicitly required. No existing consent/key caller is
   changed, no private constant import is required, and no blanket conversion of
   Unauthorized into CSRF errors is proposed. Raw-ASGI tests retain duplicate
   evidence; A-cookie+B-bearer remains A. No bearer/domain permission is introduced.

### Consistency and remaining implementation verification

Architecture/code quality: no remaining required finding. The new input helper is
local to the five workspace adapters; raw collection, pure in-memory parsing and
the existing planned operation runner have defined responsibilities. This requires
no auth-stack extraction, generic operations framework or adjacent refactor.
WorkspaceSecurityInputs is non-repr evidence, not a new principal. R1 atomic owner
membership, fresh transaction-local authority, opaque404 and event-tail commit
contracts remain intact. Reads still cannot emit events; no closed transaction is
reused. Packaged scanner rules and their distribution verification remain required.

Tests: the three formerly missing contract groups are now explicit, including exact
output keys, decoded cursor privacy, mixed-failure precedence, no DB lock during
receive, raw duplicates and both-backend no-mutation checks. These are future
acceptance requirements, not executed evidence. Performance: incremental32KB body
collection and bounded raw fields preserve bounded work; no network receive under
session/user locks. No new performance finding or measured improvement claim.

Readiness clarification accepted. Known sections of migrations.check_revision and
app.readyz confirm fresh on-disk head comparison. Adding0009 can therefore cause
the existing0008 runtime's readyz to return503 without a restart. Approval does not
promise unchanged live readiness, authorize a live migration/handoff, or authorize
caching/masking/refactoring that comparison. Saved H auth success remains historical
verified evidence. Public HTTPS/native host and logout deferrals remain unchanged.

**Remaining required plan changes: none.** This is approval to implement the bounded
plan under its existing sequencing and review gates, not built-code acceptance,
test success, deployment authority or MVP completion. No code or tests were changed
or executed; no browser, provider, live DB, process/configuration or Git mutation.
Only this reviewer log was appended. Graph stale; no graph/global-state writes.
