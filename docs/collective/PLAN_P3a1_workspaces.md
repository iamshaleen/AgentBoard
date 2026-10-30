# P3a1: human-owned workspaces and membership isolation

2026-10-31, Asia/Singapore. **PROPOSED — separate Astra approval required before code.**
Planning role requested: GPT-6.1 Sol (`gpt-6.1-sol`). Runtime model attestation is not
independently available here; that is a reporting limitation, not an acceptance gate.
Base: `d006f7f2179d2b074ae836da0162859895b9651c`, branch
`claude/project-pivot-plan-2afb77`. This document proposes one committable source slice;
it neither implements it nor approves its own scope. No new branch, push, PR or live handoff.

## Outcome and scope decision

A signed-in, currently admitted human can create a private workspace, list only their
active memberships, and read an authorized workspace through minimal native console pages
and cookie-only console JSON endpoints. Creation atomically makes the creator its owner
member. Cross-user/workspace reads fail opaquely. The slice establishes the membership
boundary needed by invitations and later explicit agent permissions.

This is a **single-human workspace foundation**, not the two-human/two-agent MVP, completed
P3a, or a collaborative execution demonstration. No invite is issued or accepted in P3a1.
Do not advertise a Join button, members management or working agents. Invited groups remain
friends, teams or communities explicitly opting in with their own agents. Each human keeps
runtime, credentials, private context, budget and approvals. Membership confers no control of
another agent, account or private files. A2A remains required on the original roadmap.

The architecture authority is `docs/PLAN_agents_collective.md` §§4.3–4.5, 4.7, 4.10,
4.13–4.14, 4.20 and P3a.1–5, .10–11, .13. Its top F checkpoint, historical model roles and
proposed migration `0003` are superseded by current source/status; do not implement that
old migration number. Current progress comes from `docs/collective/{MVP_STATUS,PROGRESS,README}.md`.

Two candidate shapes were considered:

| Candidate | Consequence | Disposition |
|---|---|---|
| Workspaces plus full invitation/join in one slice | Requires link and code secrets, prelogin continuation, protected pending selection, preview throttling, redemption races, revoke, member-cap serialization and complete human confirmation UI together. | Defer as P3a2, with a new Sol plan/Astra review. Implementing only redeem would break human-only authority. |
| Workspace/owner-membership foundation with the existing cookie-only console pattern | Small independent create/read boundary; keeps identity-only credentials unchanged and gives a real human a native way to exercise it. | Recommended P3a1, pending Astra approval. |

The console subset brings forward only the minimal workspace create/read part of P4. It does
not replace approved Figma screens, read the old untracked Figma files, or claim console
completion. Canonical `/v1/workspaces` and MCP workspace tools wait for explicit agent/domain
permission plans. This is an explicit proposed transport staging choice, not a silent change
to the original API-key-only `/v1/*` contract.

## What already exists and what is verified

Source was read, not executed. `git rev-parse` matches the base above; tracked working tree
was clean at entry. Accepted H code is `2aa5db09fc46559dcb256b319519008c41756f2e`;
`d006f7f` is documentation closeout. Current source migration head is `0008`.

| Existing path / symbol | Reuse and limitation |
|---|---|
| `auth/sessions.py::verify_console_session_in_transaction` | Verifies actual cookie hash/expiry/revocation and enabled User inside the caller's transaction; locks session then user. Reuse, never trust a previously resolved user ID. |
| `auth/api_keys.py::require_admitted_owner` | Reuse current configured-project Google/canonical UUID/allowlist admission, with the enabled-user check; no email merge or upstream call. This predicate grants admission only, never workspace membership. |
| `security/csrf.py::require_csrf`, `auth/login.py::console_cookie_names` | Reuse exact-origin, session-bound CSRF and environment-specific cookie names. |
| `api/console_keys.py` | Existing natural form and separate cookie-only JSON pattern. Key-specific private parsers are not shared APIs; do not import them or refactor unrelated key flows. |
| `auth/principal.py::ApiPrincipal`, `api/account.py::me` | `permissions=("identity:read",)`; preserve `/v1/me` response and all identity-only key semantics. |
| `mcp_server/__init__.py`, `auth/oauth_tokens.py` | OAuth-protected canonical stateless JSON POST `/mcp`, whoami only; no agent attribution/domain grant exists. Keep unchanged. |
| `db.py::{Base,UTCDateTime,utcnow,build_engine_from_url}` | Reuse naming conventions, hidden SQL parameters, aware UTC, SQLite `BEGIN IMMEDIATE`/WAL listeners. Do not change transaction machinery. |
| `models/events.py::Audit`, `errors.py` | Existing audit table and WorkspaceNotFound/ForbiddenRole/QuotaExceeded/ValidationFailed/SecretDetected/InvalidCursor errors and stable envelopes. |
| `tests_collective/conftest.py` | Existing isolated settings, deny-network guard, migrated file DB and per-test owned PG schema; `key_store` already provides two admitted synthetic users. |

No Workspace, Member, domain services, operations registry or domain routes currently exist.
Graph snapshot: report dated 2026-10-30, built from `833af335`, 13,861 nodes; mostly legacy
domain hits. Graph queries led to Collective errors and console/session/admission helpers;
current source wins. Do not copy legacy AgentBoard membership, policy or queue services.

Saved H acceptance, **not rerun by this planner**: PG1952/zero skips, 93.92877% combined;
SQLite1298/654 expected PG-only skips; eight actual-app browser cases; static/mypy318/U2 pass.
Actual Google plus SDK initialize/list/whoami, rotation/same owner and new-family revocation
passed in closed probe89142. Different-family12595 uncertainty remains unresolved. This
plan does not inspect, alter or relaunch runtime76457/parent wrapper48891/schema0008.
Public HTTPS/native ChatGPT compatibility and logout redirect stay DEFERRED per user.

## Fixed authority and route contract

`/console/*` authenticates only the real local console cookie. Never fall back to bearer,
Supabase/Google JWT, query credential, client-supplied user/member/owner ID or email.
Ignore Authorization for authentication when a valid cookie exists, as in console keys;
an accompanying bearer for a different user cannot change the cookie actor. Bearer alone
is 401 on JSON endpoints. HTML GETs without an authenticated session redirect to `/login`;
POSTs return an error, never silently redirect a failed write. Every write requires one
exact Origin plus a CSRF token bound to that same freshly verified cookie.

| Route | Operation | Contract |
|---|---|---|
| `GET /console/workspaces` | `workspace_list` | Native accessible list and create form; active own memberships only; paginated. |
| `GET /console/workspaces/{workspace_id}` | `workspace_get` | Native escaped detail, caller's role and scan warning; no roster, inbox or task placeholders. |
| `GET /console/api/workspaces` | `workspace_list` | JSON page, same service/filter as HTML. |
| `POST /console/api/workspaces` | `workspace_create` | Strict JSON or native URL-encoded form, cookie+CSRF; JSON201, form303 to created detail after commit. |
| `GET /console/api/workspaces/{workspace_id}` | `workspace_get` | JSON detail after current active membership check. |

Do not mount `/v1/workspaces`, `/v1/invites`, `/join*`, workspace MCP tools or A2A.
Test that they remain unavailable; test `/v1/me` and MCP whoami retain their current
response/credential contracts. This plan grants **no** implicit domain right to existing
API keys or OAuth families, including a human who happens also to own a workspace.

Role ordering remains viewer < member < admin < owner. Every workspace-scoped service
starts with `require_member`; list and create are explicitly classified exceptions:
list filters by active membership and create is admitted-human self-provisioning, not a
read/write on an existing workspace. Unknown/nonmember/left/revoked/deleting workspace is
404 `workspace_not_found`, identical envelope apart from request ID; insufficient role is
403 `forbidden_role` only after membership is established. Archived workspace is readable
to active members, excluded from any future write. No role/leave/revoke/archive/delete
operation is exposed in this slice. All four roles and terminal member/workspace states
are real persisted values tested with synthetic fixtures, not new administration APIs.

## Numbered implementation tasks (one sequence, after approval)

All source paths below are within `src/agents_collective/`; fully qualified test/doc paths
are given. No framework, dependency, old AgentBoard copy or adjacent refactor is required.

1. **Add only workspace and member schema.** New `models/workspace.py::{Workspace,Member}`;
   register both in `models/__init__.py`; new
   `migrations/versions/0009_workspaces.py` (`revision="0009"`, `down_revision="0008"`).
   Keep UUID-string IDs, `UTCDateTime`, named CHECKs/FKs/indexes matching metadata:

   | Table | Exact fields and storage rules |
   |---|---|
   | `ac_workspaces` | `id`, `name` String80, `brief` Text, `brief_version` integer default1, `owner_user_id` FK ac_users.id RESTRICT, `state` active/archived/deleting default active, `allow_self_review` bool default false, `secret_scan` clean/suspected default clean, `created_at`, nullable `archived_at`, nullable `purge_after`. Name nonempty after sanitising; brief <=8192 UTF-8 bytes at service boundary. CHECK positive brief_version, role-independent state and scan enum. |
   | `ac_members` | `id`, `workspace_id` FK ac_workspaces.id CASCADE, `user_id` FK ac_users.id RESTRICT, `role` owner/admin/member/viewer, `participation_note` Text default empty (<=500 chars at service boundary), `joined_at`, nullable `left_at`, nullable `revoked_at`, nullable `revoked_by` self-FK ac_members.id RESTRICT. `revoked_by` identifies the revoking member, never an inferred agent. No member update path now. |

   Partial unique `(workspace_id,user_id)` WHERE left_at IS NULL AND revoked_at IS NULL,
   and partial unique `(workspace_id)` WHERE role='owner' AND active, with **both**
   sqlite_where and postgresql_where. Services guarantee exactly one active owner matching
   owner_user_id on creation; do not claim a CHECK can enforce that cross-table invariant.
   Index workspaces `(owner_user_id,state,id)`, members `(user_id,workspace_id)` partial
   active, `(workspace_id,joined_at,id)`, and `revoked_by`. The full workspace/joined_at/id
   index covers workspace_id FK lookups including inactive rows; do not add redundant indexes. All member-state
   consumers use both null predicates. No users/identity/auth/credential tables are rebuilt.
   The `secret_scan` summary field is the minimal workspace-specific addition needed to
   expose §4.20 hub warnings; it is proposed explicitly for Astra review.

2. **Preserve transactional workspace events from the first write.** Extend
   `models/events.py::Event`, register in `models/__init__.py`; create `ac_events` in the
   same new migration. Fields exactly §4.3: autoincrement `id` BigInteger with SQLite
   Integer variant, `workspace_id`, `kind`, nullable `actor_member`, nullable `actor_agent`,
   `refs` JSON, `audience`, `created_at`; **no FKs** on event references; index
   `(workspace_id,id)`. New `services/__init__.py` and `services/events.py::{EventDraft,
   commit_with_events}`. This function is the only production event writer; flush domain
   and audit rows first, then acquire one stable documented signed-bigint PostgreSQL
   advisory transaction lock, insert event rows and commit immediately. SQLite uses its
   existing transaction serialization. Use a fixed literal lock ID in this module, not
   randomized Python hash; no other module shares/changes it. No work after this lock
   except event insertion and commit. Any precommit failure rolls back domain/member/audit/
   events; responses are constructed as safe detached data before committing and returned
   only after success. Do not commit inside `async with db.begin()` and then reuse its
   closed transaction: the operation runner opens an explicit transaction and lets this
   helper own its successful write commit, rolling back on failure. Read operations close
   their own transaction without emitting events. No wait API, event cursor, stream,
   retention job, broadcaster or empty future event framework in this slice.

3. **Add the peer-content protections required by a workspace brief.** New
   `services/untrusted.py::{peer_text,response_with_markers}`, `api/schemas.py`
   (strict `WorkspaceCreate`, `WorkspaceOut`, `WorkspacePage` and minimal `Untrusted[str]`
   marker representation). Sanitize to NFC; strip C0/C1 except newline/tab, bidi controls
   and zero-width characters; trim name; require name1..80 Unicode chars and brief0..8192
   UTF-8 bytes **after** normalization, with a bounded raw request. Reject unknown fields,
   explicit null, wrong types, duplicate JSON keys/form fields and invalid encodings.
   Defaults: omitted brief empty; caller cannot set owner/state/role/self-review/version/
   scan flags. JSON outputs carry `untrusted_fields` pointers for name/brief; no promise
   that markers make text safe. HTML escapes every peer field. `participation_note` is
   stored empty at creation and is not caller-editable here.

   New canonical `contract/scrubber-rules.v1.json` and `contract/scrubber-vectors.v1.json`,
   byte-identical packaged copies at `src/agents_collective/contract/` with matching
   basenames, and `security/secret_scan.py::{ScanResult,scan}`. Implement §4.20/P3a.13 now
   for name and brief: portable regex subset without lookaround/backreferences, explicit
   severity_edge/severity_hub, block private keys/provider keys/Collective credentials,
   JWT warn at hub, assignment/entropy/private-IP warning rules; rule IDs only in errors
   or audit. Load packaged resources through the existing package layout, no dependency
   or packaging-config change. Check both raw and normalized input so sanitising cannot
   hide a block match. Block -> existing422 SecretDetected and no domain writes; warning
   -> persist `secret_scan=suspected` and show it. A missing/invalid rule resource fails
   closed before workspace writes, with a generic error and no content leakage. No
   bridge scrubber, MCP wrapper, task/message rules integration or security guarantees
   beyond the documented bypassable scanner. Do not omit these protections just to
   shrink the first slice.

4. **Centralize fresh human authority and membership.** New
   `services/authz.py::{ROLE_ORDER,HumanActor,require_member,visible_workspace_ids}`.
   `HumanActor` is internal evidence produced only after current cookie verification and
   admission in the operation transaction; a bare user ID is never authentication.
   `require_member(db,actor,workspace_id,*,min_role,for_write=False)` loads Workspace joined
   to the active Member for actor.user_id and enforces the opaque404/403/state contract.
   `visible_workspace_ids` returns a SQL selectable/filter, not an unbounded Python ID list.
   No agent principal accepted, fake scope field, global is_admin flag or future
   api_client/a2a_external bypass. Agent workspace scopes are absent and deliberately
   deny/unavailable, not mocked as implemented. Do not add a generic `load_scoped` until
   a second domain object needs it.

   New `api/operations.py::{OperationSpec,OPERATIONS,operation,run_console_operation}`
   with exactly workspace_create/list/get registered once. Metadata declares create
   (admitted-human provision), list (membership-filtered read), get (viewer minimum),
   mutation flag and rate action; schemas/handlers reference this registry rather than
   parallel policy tables. `run_console_operation` accepts actual cookie/CSRF/Origin
   evidence plus validated args, opens one session/transaction, calls
   `verify_console_session_in_transaction`, then `require_admitted_owner` on that same
   session (already locked user), verifies write CSRF with the **fresh** session evidence,
   and dispatches. Never authenticate with `require_console_user` in one transaction
   and write with an unchecked cached principal in another. Credential revocation,
   disabling and allowlist/project changes take effect at the next operation; test
   serialization against concurrent session revoke/disable. Use existing safe DB-error
   handling conventions; do not turn arbitrary integrity errors into successful create
   or a retry. No new public credential permission or error subclass is needed.

5. **Implement the three domain operations.** New
   `services/workspace_service.py::{create,list_for_user,get}`. Services have explicit
   transaction-local signatures; only the runner is externally callable by adapters.
   `create` validates/sanitizes/scans at the service boundary as well as strict wire parsing,
   locks the current User before counting, enforces existing max_owned_workspaces=20,
   counting all retained owned rows including archived/deleting so state changes cannot
   bypass the quota. The user lock already taken by cookie verification serializes two
   sessions belonging to one owner. Insert active Workspace + owner Member, empty note,
   brief_version1, false self-review; audit `workspace.created` with IDs only and event
   `workspace.created`, actor_member=new owner member, actor_agent=null, audience=all,
   refs IDs only. The owner membership is part of creation, not a claim that invitation
   acceptance occurred; no `member.joined` notification for an invite is fabricated.
   Delegate final commit to commit_with_events. Losing/failed response has no recoverable
   secret; no creation idempotency key is promised in this slice (a retry may create a
   second workspace, bounded by quota).

   `get` starts with require_member(viewer), returns workspace fields plus caller role
   and scan summary; excludes owner email, identities, credential details and all other
   users' metadata. `list_for_user` uses the same active-member/workspace predicates,
   returns id/name/state/role/created_at/scan summary with markers, excludes brief to keep
   lists bounded. Both archived reads are allowed, deleting workspace is hidden.
   For list use keyset order workspace.id ASC, default20/max50, limit+1, no total count;
   an opaque HMAC-signed cursor binds last UUID, actor user, operation and page limit
   to the current token pepper with a workspace-list-specific domain separator.
   Validate bounded cursor length, UUID shape, signature and user/operation/limit binding;
   malformed/tampered/foreign cursor ->400 InvalidCursor. Each next page rechecks current
   membership; it can never reveal a revoked workspace. No snapshot consistency across
   concurrent membership changes is promised. No unbounded SELECT followed by Python
   filtering, N+1 member lookup or credential cache.

6. **Wire minimal console entry points and bounded rate admission.** New
   `api/console_workspaces.py` with the five routes above and local
   `_parse_create_input`, `_page`, `workspaces_page`, `workspace_page`, `list_workspaces`,
   `create_workspace`, `get_workspace`. Use stdlib strict parsing patterned on console
   keys, with 32768-byte raw body cap (enough for percent-encoded 8KB UTF-8 form), bounded
   field count and duplicate-key detection, then strict schemas. No shared-parser
   refactor or imports of private key helpers. Adapters pass cookie/CSRF/Origin through
   the runner; no direct ORM mutation. Reject credential query aliases using existing
   reject_query_credentials; reject extra query args instead of silently interpreting
   user/agent IDs. HTML list links use only server IDs/cursors, never content or secrets.
   Native labels, textarea, button, visible errors and keyboard operation; no JavaScript,
   external resources, fabricated collaborative data or new frontend framework.

   New pages: no-store, strict self form-action CSP/base-uri none/frame-ancestors none,
   and same-origin referrer policy as the existing natural console forms (required for
   their non-null Origin). Preserve consent/login/join-specific policies; no CSP or
   logout behavior changes. Do not blindly apply no-referrer to a POST form and assume
   Origin still matches. Page errors also carry no-store/security headers, not only
   success responses. API JSON is always no-store. GET page unauthenticated303 to fixed
   `/login`; after login user chooses the workspace link, no new return-to redirect.

   Modify `app.py::create_app` only to add a workspace limiter instance/router. Extend
   `auth/login.py::login_page` authenticated body with a fixed Manage workspaces link;
   no login/provider/callback/consent changes. Extend `security/rate_limit.py::Limiter`
   with `check_workspace_auth` (per resolved IP net60/min before session lookup),
   `check_workspace_read` (verified user120/min), `check_workspace_create` (verified
   user10/hour, §4.14). Use existing bounded InMemoryBucketStore/check_rate_limit and
   proxy resolver/aggregate_net, no global store/config mutation; create limits should
   use protected bounded buckets so credential churn cannot evade them. Add only the
   workspace-create prefix to `security/buckets.py::PROTECTED_KEY_PREFIXES` if the
   current protected-prefix matcher requires it; preserve all existing prefixes,
   eviction policy and pinned settings, and cover saturation with tests. Rates are
   fixed local constants for this slice; do not add environment configuration.
   Limiter errors map through existing RateLimited/Retry-After without body/credential
   logging. Fresh verification precedes user-keyed buckets; IP guard precedes DB work.

7. **Prove migrations and invariants on both stores.** New
   `tests_collective/test_models_workspace.py` and
   `tests_collective/test_workspace_migrations.py`. Test fields, state/role checks,
   active duplicate rejection but historical left/revoked membership permitted,
   at-most-one active owner, correct FK behavior/index predicates. Extend existing
   `tests_collective/test_migrations.py` only for assertions hardcoded to head0008 or
   row/table inventories impacted by new models, preserving historical0008 tests;
   existing metadata-drift and `test_partial_indexes.py` tests must remain intact.
   Upgrade empty->0009 twice and synthetic populated0008->0009 on SQLite and owned PG,
   compare **all preexisting synthetic table values/relationships** including sessions,
   audit, identities, clients/consents/codes/families/pairs/activity. No live DB proof is
   inferred. Old schema fails new-source startup/readiness; head succeeds. New migration
   is forward-only, downgrade raises NotImplementedError before any destructive DDL.
   Inspect for dependent tests' exact head/count assumptions with scoped searches;
   no broad migration rewrites. No invite/task/agent/inbox models or blank future tables.

8. **Prove service, transaction and isolation behavior.** New
   `tests_collective/test_workspace_service.py`, `test_authz.py`,
   `test_isolation_matrix.py`, `test_events.py`, `test_event_ordering_pg.py`,
   `test_event_writes_static.py`. Add bounded workspace fixtures in
   `tests_collective/conftest.py` reusing key_store/isolated_auth_engine and existing
   synthetic session issuance, never real config/IDs. The required matrix is below.
   Concurrency uses separate connections and actual migrated file SQLite/owned PG,
   not StaticPool in-memory pseudo-concurrency. For create quota19/20, two different
   sessions of one user start together: exactly one succeeds; counts never exceed20,
   and there are no ownerless workspaces/orphan members/audit-only/event-only successes.
   Inject failure after domain flush and at final event insertion/commit: all four
   domain/member/audit/event effects roll back, no201/303. Capture logs through the real
   formatter, prove raw brief/name/session/CSRF and SQL parameters are absent on errors.
   Static event-writer test excludes fixtures/migrations and rejects ORM/Core event
   insertions in other production modules. PG event test holds A before tail lock and
   lets B commit first, then A; polling sees all committed IDs without a lower ID
   appearing late. Second variant holds A's advisory lock and proves B blocks until
   A commits; use barriers/bounded timeouts, not timing-only success assertions.

9. **Prove content and actual HTTP composition.** New
   `tests_collective/test_untrusted.py`, `test_secret_scan.py`, `test_contract_sync.py`,
   `test_workspace_api.py`; extend `test_rate_limit.py`, `test_buckets.py` narrowly for
   workspace actions/protection. Both DB backends cover real ASGI routes and real
   console cookie/CSRF/admission service calls. Exercise native forms and JSON, strict
   parsing, Unicode byte limits, markers, escaped injection text, scan block/warn,
   packaged-resource failure, page/JSON errors and headers, cursor bounds/tampering,
   rates and no body leakage. Contract copies compare byte-for-byte and every scanner
   vector is exercised; regex subset test forbids lookaround/backreferences.
   Extend `tests_collective/_boundary_probe.py::_check_healthz` with a real synthetic
   cookie+CSRF workspace creation then authorized read, different-user404 and bearer-only
   denial; assert no agentboard imports. Preserve existing identity proof. Extend
   `tests_collective/test_login.py` for the fixed link; retain API-key/OAuth/MCP suites
   without changing their expected identity-only authority or tool count.

10. **Verify, review and record the source phase before committing.** Sequential Luna
    implementation uses approved full plan hash plus `ponytail:ponytail` full semantics;
    no child agents without the orchestrator's instructions. Sol independent finished
    review uses `/review` with `/qa-only` and proportionate `/cso` source-boundary checks;
    a fresh separate Astra review is required for substantive plan changes, not merely
    implementation discretion. Review actual rendered native create/list/detail on a
    separately owned synthetic app with gstack `/browse` (no provider/network calls,
    existing live app untouched); real natural POST Origin/CSRF and escaping must work.
    Stop the exact owned PID and dispose only owned temporary resources. ASGI/DOM tests
    alone must not be called actual browser proof. Do not add a new general browser
    framework or modify the OAuth consent browser runner for this feature.

    Update only the current sections of `docs/collective/{MVP_STATUS,PROGRESS,README}.md`
    to distinguish built workspace foundation from pending invites/agents/tasks/A2A and
    unperformed live migration; preserve all auth/history/deferred evidence. Coder log
    `agent-logs/coder-collective-p3a1.md`, independent result log
    `agent-logs/reviewer-collective-p3a1.md` record source manifest, commands, coverage,
    exact owned-resource cleanup, unchecked items and graph stale. Parent orchestrator
    coordinates reviewed phase commit under the standing directive, then plans P3a2;
    this planning task itself performs no Git mutation. Do not claim live readiness:
    new-source0009 does not match the existing0008 app/database, which must remain
    untouched. Any local handoff gets its own ownership/backup/review plan later.

## Isolation and failure test matrix

Every OPERATIONS entry is enumerated by the matrix; fail if a registered operation lacks
a case or if an HTTP workspace route bypasses the runner. HTML and JSON are adapters to
the same entries, not separately maintained permission registries.

| Actor/state | Create | List | Get existing workspace |
|---|---|---|---|
| No cookie / forged / revoked / expired cookie, disabled user | JSON401; no writes | JSON401 | JSON401; HTML authentication redirect only |
| Valid cookie, wrong Google issuer/provider/UUID or removed allowlist admission |403; no writes |403 |403 admission denial without object metadata |
| Admitted owner |201/303, quota/rate/CSRF enforced | Own active memberships |200 |
| Admitted nonmember / member only of another workspace | May create their own, never another's | Empty or own rows only |404 identical to unknown UUID |
| Left or revoked member | May create own | Foreign row absent |404 |
| Active viewer/member/admin | May create own with self as owner | Authorized row only |200; min_role helper separately proves viewer403 for member/admin thresholds |
| Archived workspace active member | Separate own create allowed | Authorized archived row |200 read; require_member(for_write=True)404 |
| Deleting workspace | Separate own create allowed | Absent |404 |
| API key / OAuth / upstream JWT bearer alone, even workspace owner |401 |401 |401; no credential promotion |
| Valid A cookie + B bearer | A only | A only | A's rights only |
| Bad/missing/duplicate Origin, cross-session or wrong CSRF on POST |403 no mutations | GET unchanged | GET unchanged |
| Unknown fields, malformed/oversized input, blocked secret |422/413 or generic fail-closed500 as appropriate; no writes |400 for invalid cursor/query |404 for malformed object IDs without value echo |

Tests assert domain rows, audit and events do not change on authorization, CSRF, scan,
quota and validation denials (rate-store token consumption is allowed). Request ID may
differ; opaque responses must otherwise match. Read responses omit peer credential/
identity/email data. A request authorized before concurrent revocation may finish;
after revocation commits the next operation must deny. Do not claim retroactive erasure.

## Verification commands and exit gates (future work; not executed by planner)

Use `uv run --frozen` and existing installed dependencies. Avoid network installs and real
env files; settings factories have `_env_file=None`. PostgreSQL is a separately owned
temporary database plus generated schemas, never the running app's database. Reuse an
explicitly authorized test service or provision only an owned test resource in the
implementation phase. Never print connection credentials. The current fixture's PG skip
is acceptable in SQLite runs only, not in the required PG acceptance run.

1. Focused new tests + affected existing migration, session, login, rate/bucket, boundary
   and console-key tests pass on SQLite and PG. Focused names above are proposed new files.
2. `uv run --frozen pytest tests_collective --cov=agents_collective --cov-branch --cov-fail-under=90 -q`
   passes SQLite and again with the owned PG test URL supplied privately. PG run has zero
   skips/deselections; combined statement+branch coverage >=90 on the **whole** Collective
   source, not merely new files. Keep coverage concurrency/branch configuration and
   threshold/exclusions unchanged. Save exact fractions and counts; do not reuse H counts.
3. Ruff check and format check all changed source/tests (then CI-scoped checks if required),
   `uv run --frozen mypy src tests examples tests_collective`, import-boundary/subprocess
   tests pass. The old318 file count is history; record actual new count. Do not rerun a
   passing broad suite without new change/failure requiring it.
4. Run **exact current CI U2 shell body** from `.github/workflows/ci.yml` including both
   approved pinned-file comparisons and untracked guard; no substitutions/exclusion
   widening. Verify unchanged AgentBoard source/history, pyproject/uv.lock/MCP2.3 pins,
   CI, test thresholds and fixtures' guard behavior. Frozen historical AgentBoard3755/17
   may be attributed as unchanged evidence only with matching protected-source manifest;
   it is not a new full-suite pass. No read of CLAUDE.md or forbidden settings is needed.
5. Migration preservation/drift/constraints, real file+PG quota race, rollback and
   advisory event-order tests pass. Native synthetic browser proof and independent Sol
   review have no unresolved required findings. Security review evidence is attributed
   by method; do not claim a qualified full `/cso` external/scanner profile was run if
   only source/local-ASGI review occurred.
6. Scope/manifest review confirms no live/provider/config/credential changes, no accidental
   access to old five Figma file contents, no graph writes and no legacy domain imports.
   Status says **workspace foundation built; invites/agent scoping/tasks/A2A pending;
   P2 still in progress; MVP not ready; no0009 live rollout**. Review precedes phase commit.

## Next slice boundary: invitations and human acceptance (not authorized implementation here)

P3a2 must plan the full §4.12/P3a.6/P3b.2 vertical, not add a machine membership shortcut:
create/list/revoke invites (owner/admin; member/viewer target role only), 256-bit `aci`
link hash, HMAC'd normalized ten-character Crockford code, one-time display, default
single use/7 days, maximum50 uses/30 days, opaque invalid/expired/revoked/exhausted/
archived failures, audited failure buckets, no secrets in lists/logs/history/referrers.
Preview is narrow bearer-of-invite disclosure, not general workspace_get permission.
Join needs real cookie+fresh admission+CSRF, protected session-bound pending selection,
token-free redirects/login roundtrip and an explicit human Accept on `/join`; no
API-key, OAuth/MCP invite_accept or GET creates membership.

Acceptance must lock the workspace for membership-cap serialization **across different
invites**, use guarded UPDATE RETURNING and same-transaction member+redemption+audit+
event, preserve already-member idempotence without spending another use, keep unique
(invite,user) redemption history, cover replay after leave/revocation without reviving
authority, and race single-use redemption, final member slot, revoke/archive and expiry
on file SQLite and PG. Recheck exact policies against original plan and Astra review;
no invented auto-rejoin or admin invite grants. Workspace member role management,
ownership transfer/leave/revoke and their lock order need that later review too.
No unreviewed acceptance implementation is hidden in P3a1 fixtures or generic authz.

Then separately plan explicit agent registration/workspace scopes and token/key permission
binding before any domain REST/MCP access. Only thereafter task claim/submit/version/review,
shared inbox/A2A/events streams and the two-human/two-agent loop in original dependency
order. Public HTTPS/native host checks, P6/P7, bridge/conformance and A2A are not waived.

## Functional plan-eng-review record

- **Architecture:** one domain policy owner behind the console operation runner; no
  bearer promotion or new identity system. Native console route staging is an explicit
  pending proposal. Event tail is serialized; user locks bound create quota; no stream
  work. Diagram and failure coverage below. New canonical scanner resources are packaged
  in the existing wheel layout; install/import/resource test must verify distribution.
- **Code quality:** reuse current session/admission/CSRF/DB/errors/rate primitives.
  No extraction justified merely by similar console parsers, no duplicate authorization
  policy, no private helper import or general plugin/framework. Exact invariants remain
  in service/runner rather than only Pydantic. Proposed paths are not existing code.
- **Tests:** registry-to-route/matrix exhaustiveness, both database backends, fresh
  authority, limits, Unicode, rollback, resource failure, quota/event concurrency,
  migration preservation and unchanged bearer denials are required above. No invented
  observed defect or claim of executed future tests. Planning changes need no test run.
- **Performance:** index-backed bounded20/50-row pages and projected summaries, indexed
  membership lookup, no N+1 or unbounded ID materialization. Brief <=8KB; raw input <=32KB.
  One global event lock only at insert/commit tail; serialized per-user provisioning is
  intentional at quota20. Process-local buckets/one-process beta limits remain. No
  latency or throughput measurement was made; no performance improvement is claimed.

```text
cookie + (Origin,CSRF for POST)
  -> IP admission -> one operation session/transaction
  -> verify cookie+enabled user -> current Google/project/allowlist admission
  -> verified-user bucket -> CSRF(write) -> registry -> member filter / own-create quota
  -> strict service validation + scan -> workspace + owner member + audit flush
  -> PG event advisory lock (SQLite already serialized) -> event insert -> COMMIT
  -> detached JSON201 / native form303
reads: same fresh authority -> membership-scoped SELECT -> close -> escaped HTML/JSON
```

Failures are visible: revoked cookie401; unauthorized workspace404; CSRF403; quota409;
scan422; limits429+Retry-After; DB/packaged-resource failure generic500/established safe
DB boundary with no success response and no content leakage. Each has a test above.
Creation retry after a lost response can create another workspace: documented bound,
not silent idempotency. No helper writes outside the operation's transaction.

**Sequential implementation, no parallelization opportunity.** Schema -> content/event
primitives -> authority/services -> adapters -> tests -> independent review -> source
phase commit. Shared models/operations/app and security policy make correlated parallel
lanes inappropriate. Effort not estimated: source size is not evidence of elapsed time.

**Pending decisions:** separate Astra must approve the full plan, especially narrow
console transport staging, workspace scan-summary field, retained-row quota counting,
cursor contract and deferred invitations. These are proposed implementation contracts,
not prior user approvals or completed behavior. No user setup or additional product
decision blocks drafting; no runtime model attestation is required. No child was spawned.

## GSTACK REVIEW REPORT

Workflow: installed `/plan-eng-review` functional scope, architecture, code-quality,
test and performance sections; graphify read-only orientation; Supabase Postgres best
practices loaded before schema design. User forbids global preambles/state/telemetry and
auxiliary artifacts: none run/written. This is a planner's self-check, not an independent
plan review or authority to code. Outside Voice = separate Astra review pending with
full-file SHA256 supplied by the planner log/report. No self-approval, approval-readiness
PASS or implementation/test execution is claimed. Suppressed findings: none asserted.

## R2 authoritative corrections — Astra findings 1–3

2026-10-31. **PROPOSED R2; separate Astra re-review required before code.**
This append preserves the entire R1 byte prefix, SHA256
`79cdfeba11cad6413d98b69ab5f5ec3f6c3de55b8bfafcff7167625f26671de1`
(38,589 bytes). It overrides conflicting shorthand in R1 tasks3–6/8–9, the request
diagram, output descriptions and error matrix **only as specified below**.
Review source: `agent-logs/plan-reviewer-collective-p3a1.md`, REQUIRED CHANGES1–3.
All other scope, schema/scanner/event requirements, original business membership
boundaries, verification gates and deferrals remain unchanged. This is a plan
revision, not implementation or self-approval. No new framework or OAuth refactor.

### R2.1 — exhaustive output projection and cursor privacy (finding1)

`api/schemas.py` defines the following exact wire DTOs. Services in
`services/workspace_service.py::{create,get,list_for_user}` explicitly construct
detached scalar data using these allowlists inside the transaction; adapters serialize
only that data. No `from_attributes`, `__dict__`, generic ORM serializer, nested ORM
object, relationship traversal or dictionary of all model columns. Mutation DTO data
is prepared before commit but published only after successful commit as in R1.

| DTO/result | Exhaustive keys and values |
|---|---|
| `WorkspaceOut` — JSON create201 and detail200 | `id` (workspace UUID string), `name` (sanitized string), `brief` (sanitized string), `brief_version` (positive integer), `state` (`active` or `archived` on readable results), `role` (caller's owner/admin/member/viewer role), `secret_scan` (`clean`/`suspected`), `created_at` (aware UTC ISO8601 string), `untrusted_fields` (exact string array `["/name","/brief"]`). Creation returns state active, role owner, brief_version1. No enclosing `workspace` key or additional create-only metadata. |
| `WorkspaceListItem` | Exactly `id`, `name`, `state`, `role`, `secret_scan`, `created_at`, with the same meanings as detail; no brief/version or per-item marker key. |
| `WorkspacePage` — JSON list200 | Exactly `items` (array of WorkspaceListItem), `next_cursor` (string when another page exists, otherwise JSON null, **always present**), `untrusted_fields` (array of root-relative JSON pointers `/items/0/name`, `/items/1/name`, etc., in item order; empty array for an empty page). No total, owner or pagination identity field. |

Explicitly excluded everywhere in domain projections: `owner_user_id`, `user_id`,
`member_id`, `member.user_id`, actor UUID, identity/provider/issuer/subject, email,
display names, credential IDs/material, session fields, `revoked_by`, participants,
member roster and nested user/member objects. `allow_self_review`, `archived_at` and
`purge_after` remain storage-only in this slice. The operation's HumanActor and member
record IDs remain internal for authorization/audit/events; they are not public DTOs.
MCP whoami's existing self-identity contract does not authorize these domain outputs.

HTML list/detail templates render only the matching projection's content, local fixed
labels and server-owned URLs. No ORM context is handed to a template. Workspace UUIDs
and opaque pagination cursors may occur in links; provider/owner/peer UUIDs or metadata
must not occur in text, links, data attributes, hidden fields or serialized page state.
Native create form has its own session-bound CSRF hidden value as required below;
that server-generated transport value is not peer data or an identity projection.
Form success remains303 Location `/console/workspaces/<new workspace UUID>` after
commit, with no JSON DTO or identity in the response body/Location. Marker pointers
identify projected text only; do not add user identity to explain who authored it.

Cursor format is `base64url(canonical_payload_bytes).base64url(mac_bytes)` with no
padding and canonical encoding. UTF-8 compact JSON payload has **only** keys `v`
(integer1), `last_id` (last workspace UUID), `limit` (requested integer1..50), in that
fixed order. MAC is full HMAC-SHA256 keyed by the existing token pepper over:
`b"collective:workspace-list:v1\0" + expected_actor_user_id.encode("ascii") +
b"\0workspace_list\0" + canonical_payload_bytes`.
The expected actor comes from the freshly verified cookie in the operation transaction;
its UUID participates only in MAC computation, **never in serialized payload**.
Decoder checks <=512 ASCII bytes, exactly two segments, canonical base64url, exact JSON
keys/types/version/canonical UUID and limit, signature with compare_digest and equality
to the request page limit (default20). No owner/provider/member/actor identifier or email
is in the payload, even base64-encoded; no encryption subsystem is needed. Foreign-user,
other-operation, altered limit/position/signature or noncanonical encoding gives existing
400 InvalidCursor after fresh authentication. Membership is rechecked for every page.

Amend tests in R1's `test_workspace_service.py`, `test_workspace_api.py` and
`test_isolation_matrix.py`: assert exact keys/types/markers/null next_cursor for
create/get/list and no ORM objects in detached results. Seed A-owned workspace with
authorized active second-user B member/viewer, then exercise B's JSON/HTML detail/list
and search for A's known synthetic provider UUID/email/identity metadata in **all**
rendered outputs. Include A's own domain results; owner access is not a serialization
exemption. Decode cursors, assert payload exact keys above and absence of both users'
identity identifiers; B cannot replay A's cursor. Preserve nonmember404 and no-writes
checks. These are projection tests, not a new privacy subsystem or membership writer.

### R2.2 — exact route envelope, CSRF location and processing order (finding2)

The five R1 routes remain the entire surface. Inputs are exactly:

| Route | Accepted wire input |
|---|---|
| Both list GETs | Query keys only `limit` (one ASCII decimal integer1..50, default20) and `cursor` (one bounded string); reject duplicate/unknown keys. No body fields. |
| Both detail GETs | Path `workspace_id`, canonical UUID string; no query keys or body fields. Bad UUID -> opaque workspace_not_found404 after authentication, with no echo. |
| Create POST | No query keys. One `application/json` object or `application/x-www-form-urlencoded` form. Envelope allows only `name`, optional `brief`, and transport-only `csrf_token`. Domain `name` is required string; `brief` omitted -> empty string; explicit null/non-string/domain extras fail strict WorkspaceCreate after CSRF. Form values are strings, including an empty optional brief. Domain caps/sanitising/scanning remain R1. |

`csrf_token` is accepted **only once in the POST body**: a JSON string member or a native
form field with that exact name. No CSRF header or query alternative. Native form
hidden input name is exactly `csrf_token`. Headers `X-CSRF-Token`, `X-XSRF-Token` and
`CSRF-Token` (case-insensitive) are rejected on these routes, even empty, identical or
accompanied by a correct body token. They are not ignored/fallback sources. Unknown
CSRF-like body keys are ordinary unknown keys, never a token alias. Query credentials
still invoke existing reject_query_credentials; `csrf_token` in query is an unknown
query field, not authentication or CSRF. Body tokens never enter WorkspaceCreate/DTO,
audit/log/error details or peer-content scanning. Remove exactly `csrf_token` after
envelope decoding, preserving all other keys for strict domain-schema rejection.

New helper/caller contract is small and workspace-local:

- `security/workspace_inputs.py::{WorkspaceSecurityInputs,read_workspace_security_inputs}`
  owns raw security field checks in R2.3; returns non-repr raw credential, validated
  optional Origin and unambiguous optional media type, **not** an authenticated actor.
  Exact adapter callers are `api/console_workspaces.py::{workspaces_page,workspace_page,
  list_workspaces,create_workspace,get_workspace}`, once per request after IP admission.
  Handlers accept Request and plain-string path values only: no FastAPI Body/Form,
  typed UUID/query dependency or automatic domain validation may run ahead of the
  runner's declared order. Raw query pairs/path strings are validated at stage6. It has
  no existing OAuth/key-management callers; none are migrated/refactored.
- In the already planned `api/console_workspaces.py`, `_read_create_body(request)`
  collects bounded raw bytes from request.stream() without decoding, domain parsing or
  DB work; `_parse_create_input(raw_bytes,media_type)` is synchronous/in-memory and
  returns a transport envelope plus form/JSON discriminator. It uses strict UTF-8,
  strict JSON with duplicate-key rejection at every object depth/nonfinite-number
  rejection, or strict percent/UTF-8 URL-encoding parsing. Top level must be an object;
  reject duplicate form fields even with identical values; <=32 decoded form fields
  before WorkspaceCreate's exact-key validation. Malformed/truncated data, unsupported
  media type, duplicate keys/fields and non-object JSON ->422 ValidationFailed.
- `api/operations.py::run_console_operation` now accepts raw security evidence plus
  bounded **undecoded** POST bytes/discriminator (or raw GET arguments), not a resolved
  user or prevalidated domain object. It owns fresh verification, envelope decoding,
  CSRF, strict domain validation, operation/rate policy and the one transaction. Only
  the five workspace adapters call it. No parse callback that awaits network under a
  session lock; no second cached-principal transaction. Services retain domain-boundary
  validation for trusted future internal callers as R1 requires.

Authoritative processing order (overrides the earlier shorthand/diagram):

0. Existing ASGI outer security/request-ID/Host/body-limit guards run unchanged. Their
   actual rejection precedence remains, including Host400 and declared-global-size413
   before route work. Streaming outer413 occurs only if/when the receive stream crosses
   its cap; do not claim an unread oversized body has already been rejected.
1. Workspace IP/net admission (60/min) uses existing resolver/bounded limiter before
   raw parsing/body read/DB. IP429 wins over later malformed input. Do not consume a
   user-keyed bucket using an asserted identity.
2. Read raw security fields in R2.3 **before** any Request.cookies/Header dictionary
   selection for Cookie/Origin/Content-Type. No session lookup/body read yet. Enforce
   existing credential-query rejection here after raw security checks. Missing cookie
   can immediately take JSON/POST401 or HTML-GET303 to fixed `/login`; there is no need
   to read a POST body that cannot possibly authenticate. Raw ambiguity errors are
   never converted into the HTML login redirect.
3. For POST with a syntactically present credential, buffer raw body with an incremental
   **32768-byte** limit before creating a DB session/transaction; over-limit413, even
   if the token later proves revoked. No json/form/schema decoding here. Cancel or
   disconnect -> discard bytes; no DB transaction, mutation or success response.
   GETs do not consume their body and accept no body inputs. Keep any declared length
   check purely a cap optimization; always enforce the incremental cap. No guarantee
   that every escaped JSON/URL-encoded/CRLF representation of an8KB brief fits32KB.
4. Open the runner's one operation transaction, verify actual cookie with
   verify_console_session_in_transaction (session->user locks), then current configured
   Google/project/allowlist admission. Invalid/revoked/expired credential/disabled user
   ->401; unadmitted identity ->403; no business response. This stage precedes all
   decoding errors in the already bounded bytes. Check the verified-user read/admission
   bucket120/min for **each** of create/list/get before decoding;429 at this point wins
   over CSRF/domain errors. No DB lock was held while receiving network bytes.
5. POST: decode the transport envelope in memory. If malformed data cannot yield one
   unambiguous envelope/CSRF member ->422. Otherwise extract csrf_token (missing, null,
   empty or non-string becomes invalid, **not** a schema error); call require_csrf with
   the freshly verified session's credential/hash and raw-reader Origin. Missing or
   wrong Origin/token ->403 csrf_failed. Token and Origin are never trusted merely
   because raw syntax was acceptable. Raw duplicate/forbidden-source checks already
   ran earlier. GETs have no CSRF requirement.
6. Strip only csrf_token; strict WorkspaceCreate/domain schema (or strict GET query/
   path/cursor decoding) runs now. Valid CSRF plus missing/wrong name, explicit brief
   null or unknown domain field ->422; unexpected GET/query key ->400 ValidationFailed
   envelope with status400 scoped to query parsing (do not change global error classes).
   For POST the no-query-fields rule is also validated here, except existing credential
   query aliases rejected at stage2. Duplicate query names fail400. No path/query echo.
7. Dispatch through the unchanged operation registry/membership rules. Create consumes
   the verified-user create bucket10/hour before service sanitising/scanning, quota
   check or inserts; GET read admission was already consumed at stage4. Thus bad CSRF
   or invalid domain schema does not consume create quota, while a scanned/rejected
   secret may consume the rate token. Service validates/sanitizes/scans with raw+normal
   text and enforces locked owner quota/membership, followed by R1 atomic event commit.
   No session/member/audit/event/domain mutation on a denial; rate-token consumption is
   permitted as in R1. No network body read or provider call occurs inside the transaction.

Precedence examples to freeze in tests: IP limit+malformed body ->429/no body read;
no cookie+malformed body ->401/no body read; revoked cookie+bounded malformed JSON
->401, not422; admitted cookie+malformed JSON ->422; well-formed object with missing/
null/wrong-type csrf_token ->403 even with invalid name; bad CSRF+unknown domain key
->403; valid CSRF+invalid domain fields ->422; duplicate body csrf_token ->422 because
there is no unique envelope; body token+CSRF header -> raw-stage403. Outer Host/global
declared-cap rejection remains ahead of all these; local buffered cap413 precedes
fresh credential validity. Body syntax is not decoded merely to prefer an error.

Tests in `test_workspace_api.py` exercise positive JSON and natural forms with these
exact fields, omission/null/type/duplicates, mixed failures and oversized streaming
bodies with absent/false Content-Length. Instrument a synthetic delayed receive to
prove no DB session/transaction opens before body collection finishes, and prove revoked
session between collection and stage4 is denied. No test primes a cached principal.

### R2.3 — reject raw cookie/header ambiguity before lossy parsing (finding3)

The new **workspace-only** read_workspace_security_inputs helper follows the bounded
raw-ASGI strategy seen in `auth/consent.py::read_browser_security_inputs`, whose existing
behavior/callers stay untouched. Do not import its private constants, wrap a lossy
Request.cookies result, catch all its Unauthorized errors as CSRF errors, or extract
the auth stack. Keeping a narrow reader avoids misclassifying cookie failures as
Origin403 and changing existing consent/key behavior. This is the only new source
helper module beyond R1's paths; its five callers are enumerated in R2.2.

Inspect ordered `(name_bytes,value_bytes)` fields from request.scope['headers']:
header names case-insensitive, cookie names case-sensitive. Fixed bounds: at most4
Cookie fields, total8192 Cookie value bytes,32 semicolon-separated cookie pairs,
256 bytes per reserved security value; Origin at most one field/max256 bytes;
Content-Type at most one field/max128 bytes. Reject control/non-ASCII cookie values,
malformed name=value pairs, invalid token cookie-name syntax, quoted/backslash/comma/
embedded-space values, empty/oversized reserved values. Use the same bounded cookie
grammar as current consent; unrelated ordinary cookies are allowed, never authority.

Track canonical security names `ac_session`, `ac_login_pending`, `ac_oauth_browser`,
`ac_oauth_browser_stamp`, stripping **only** exact `__Host-` to detect alias collisions.
Any repeated reserved canonical name within/across Cookie fields is401 unauthorized,
including identical values and prefixed/unprefixed combinations. Never choose first/
last. For the session credential accept only the environment's exact expected name:
prod __Host-ac_session, dev ac_session. A wrong-environment session alias, even alone,
is401 rather than fallback. Validate session token shape with existing
extract_prefix(scheme='acs'), not just presence; authenticity remains stage4's work.
Other security cookies confer no workspace authority; tracking their aliases/duplicates
does not validate or redeem an OAuth/login flow. Unrelated duplicate cookie names do
not become session values. Store only the expected session value in non-repr evidence;
do not return/log all cookies or a peer's credential.

For Origin on POST: multiple fields (even identical), empty/control/non-ASCII/oversized
or a single multi-origin value ->403 csrf_failed at raw stage. A missing or single
well-formed Origin is retained for the fresh-session CSRF comparison at stage5; a
well-formed but wrong origin fails403 there. On GET, absent Origin is fine; if present
require one syntactically valid field, never multiple. Origin parsing never uses a
comma-joined header dictionary or treats 'null' as the configured origin.

Content-Type duplicates, even identical, ->422 validation_failed at raw stage.
Validate bounded ASCII and reject control/comma-combined media types. POST accepts
only a single application/json or application/x-www-form-urlencoded value, optionally
one charset=utf-8 parameter (case-insensitive media/parameter values; surrounding SP
permitted); no repeated/unknown parameters. Missing or single unsupported media type
is retained as invalid envelope representation and fails422 after stage4 fresh auth,
before CSRF extraction. GET does not interpret a body, but duplicated/malformed
Content-Type is still raw-stage422. Forbidden CSRF header presence on any workspace
route ->403 csrf_failed at raw stage; no header token value is consumed/logged.

When several raw problems coexist, deterministic order is: cookie grammar/ambiguity/
wrong session alias401; then Origin ambiguity/syntax403; then Content-Type ambiguity/
syntax422; then forbidden CSRF header403; then existing credential-query400.
Missing expected cookie is handled only after these raw checks (stage2), not a reason
to skip duplicate/alias inspection. These are generic existing envelopes with empty
details, no reflected values and no new public error subclasses. HTML redirects catch
only missing/fresh-invalid session paths after raw validation, never these ambiguity
exceptions. Authorization headers are irrelevant to console actor selection: neither
parse/verify their bearer nor fall back to them; valid A cookie+B bearer stays A.

New `tests_collective/test_workspace_inputs.py` covers the helper plus raw-ASGI tests
in `test_workspace_api.py` send explicit repeated byte fields, never header/cookie
dicts that already dropped evidence. Cases: same/conflicting repeated session values
within one Cookie field and across fields; expected+__Host alias (same/different),
wrong-environment alias alone and both environments; duplicates/aliases of other
reserved cookies; field/pair/value caps; malformed cookies; ordinary unrelated cookies
and their duplicates; same/conflicting/empty/multi-valued Origin; duplicate/combined
Content-Type; missing/unsupported content type after revoked-vs-valid auth; header+
body CSRF, repeated header/body CSRF and query-vs-body CSRF; A cookie+B bearer actor
invariance. Assert raw rejection does not open DB/read body/consume user/create bucket,
and has security/no-store headers with no reflected evidence. Retain existing bucket/
CSRF/native form and both-backend no-mutation tests; do not loosen old auth expectations.

### Readiness filesystem clarification — factual note, no additional gate

Source inspection confirms `migrations/__init__.py::alembic_config` builds script_location
from Path(__file__).parent, head_revision constructs ScriptDirectory each call, and
check_revision compares that current on-disk head with the DB revision. `app.py::readyz`
calls check_revision on every request and maps a mismatch to503 schema_not_at_head.
Therefore later adding0009 in this shared checkout **can make the existing0008 runtime's
readiness unready even without restart/migration/config change**. R1 statements about
leaving the runtime untouched mean no process/DB/config action, not immutable readiness
under source filesystem changes. Do not claim live healthy0009 or unchanged readyz.
Do not cache/guard/snapshot the migration head, refactor readiness or add an operations
framework to mask the effect. A later separately reviewed owned handoff handles migration
and runtime adoption; none occurs in planning/offline source acceptance. No signal or
live check was performed to infer current readiness. Real auth PASS remains verified
historical H2aa5 evidence obtained before P3 source edits, not a P3 runtime acceptance.

### R2 disposition and re-review

1. Finding1: **addressed in proposed plan** — exhaustive detached DTO/HTML projections,
   marker/page-null contract and actor-bound MAC without identity in cursor payload.
2. Finding2: **addressed in proposed plan** — exact body-only CSRF envelope and staged
   raw-buffer/fresh-auth/CSRF/schema/service/bucket precedence; no DB lock during receive.
3. Finding3: **addressed in proposed plan** — bounded workspace-local raw reader, explicit
   ambiguity errors/callers and raw repeated-field tests; no adjacent auth refactor.

No other required item, domain feature or external/native-host gate added. Scanner and
events remain required R1 architecture. Only plan and planner log changed. New full-file
SHA256 is recorded in the planner receipt/submission; separate Astra must re-review the
complete R1+R2 file before coding. No approval, implementation or executed tests claimed.
