# P3a2 core checkpoint — 2026-10-31

The parent explicitly selected the sole sequential coder role `gpt-6.1-sol`, overriding the repository's default delegation requirement for this assignment. No children or duplicate workers were launched. Independent runtime model attestation is unavailable; no attestation gate was introduced. This is the core checkpoint for numbered steps 2–7 and their owning step 9 tests, not completion of the full P3a2 plan or authorization for live operations.

I read current AGENTS.md and the entire 584-line approved plan. Its SHA256 remains `7f85724af83ccda8ca1022155a609135dbcad4e73631ed783c3bff906373ada9`, matching the latest separate Astra APPROVE in the existing reviewer log. HEAD remains `174f856ca634117f03ed9013951b294265f712b8` on `claude/project-pivot-plan-2afb77`. The index is empty. All implementation is uncommitted.

Applied installed Ponytail full, Graphify, gstack /qa functional contracts, and /investigate for observed failures. Per the parent instruction, no global preamble/state/telemetry/upgrade helpers, outside paid calls, new dependencies, commits or deployment helpers were run. Functional QA used existing guarded fixtures and the installed .venv tools, not dependency resolution. The caller restricts authored evidence to this log; no separate global QA state/report was written.

Graph orientation ran FIRST from `/private/tmp/collective-continue-query-p1bhzgud` using `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'Workspace BrowserPrincipal verify_session OperationSpec' --budget 1500`. It returned mostly legacy nodes and the current sessions/errors locations, so navigation was limited and actual source/callers supplied authority. The report is dated 2026-10-30. Graph stale after these changes; no project graph write, rebuild or stamp modification was performed. The parent also reported a later external query with limited navigation.

Implemented0010, the invitation/member lifecycle services, protected continuation in existing sessions/login, fresh operation dispatch, strict body/domain schemas, reserved raw join-cookie validation, bounded guess protection/configuration, and redaction. No api/join.py, console_members.py, app mounts, static script, workspace-page links or UI forms were implemented. Auth layers import no undefined future join router. Existing bearer/API-key/MCP identities gain no domain authority.

Transfer uses the session-only provisional verifier, both distinct Users locked individually in canonical ID order with populate_existing, then the normal verifier/admission again, then Workspace and ordered Member locks. No second target session or post-workspace target User lock is acquired. The recipient is freshly enabled/admitted, the exact active Member is retained, and its retained ownership quota shares the same User serialization as create. Demotion flushes before promotion; owner FK, roles, audit and event commit together. Leave requires the exact expected membership and an old left-row replay returns only that old member ID, never acting on a later rejoin.

Raw links and codes verify independently and resolve to the same canonical link hash. Selection comes from freshly verified server session rows through a private factory; it is not a public raw/hash union. Anonymous state contains only a candidate hash and an opaque browser-handle hash. No login, GET or preview joins. Confirmation is bound to session/user/selection/role/brief version/original expiry. Acceptance serializes the workspace, guards the uses update and member cap, and commits membership/history/audit/event atomically. Exact-redemption replay and new-invite rejoin retain their separate history semantics.

SQLite appends nullable ConsoleSession columns with the named pair check. SQLAlchemy cannot reflect inline SQLite FK names/delete options, so0010 uses the approved leaf-only batch rebuild of ac_login_pending for its SET NULL FK/exclusivity check. Its old columns, checks, FKs, indexes and data are preserved; no existing migration body or ConsoleSession rebuild was introduced. The new migration is forward-only. Historical tests use old columns and explicit0009 stops where appropriate, preserve exact historical constraints, and separately compare0010 metadata and old data. Full snapshot equality at0010 remains asserted after invalid activity writes.

## Changed-file manifest

New source:

- src/agents_collective/models/invite.py
- src/agents_collective/migrations/versions/0010_invitations_membership.py
- src/agents_collective/services/invite_service.py
- src/agents_collective/services/member_service.py

Modified source:

- src/agents_collective/models/auth.py
- src/agents_collective/models/__init__.py
- src/agents_collective/services/authz.py
- src/agents_collective/services/workspace_service.py
- src/agents_collective/auth/sessions.py
- src/agents_collective/auth/login.py
- src/agents_collective/auth/consent.py
- src/agents_collective/api/operations.py
- src/agents_collective/api/schemas.py
- src/agents_collective/security/workspace_inputs.py
- src/agents_collective/security/rate_limit.py
- src/agents_collective/security/buckets.py
- src/agents_collective/config.py
- src/agents_collective/logging.py

New owning tests:

- tests_collective/test_invite_migrations.py
- tests_collective/test_invites.py
- tests_collective/test_members.py
- tests_collective/test_join_pages.py

Modified owning tests:

- tests_collective/test_migrations.py
- tests_collective/test_workspace_migrations.py
- tests_collective/test_sessions.py
- tests_collective/test_buckets.py
- tests_collective/test_config.py
- tests_collective/test_logging.py

This log is the only other authored file: 28 Python files plus this log. Existing workspace_api/isolation tests were run but not edited. No protected AgentBoard test, CI, U2, dependency pin, pyproject, lockfile, root event contract/writer, db.py, tokens.py, progress/status/README, plan or other agent log was edited.

## Verification and investigation record

The initial import check exposed sessions -> invite_service -> member_service -> api_keys -> sessions. /investigate traced the failure to the new runtime selection-type import. Deferring that import to verified selection construction removed the cycle; subsequent import checks and the actual session/login/consent tests passed.

The first invite-only SQLite run passed25 with16 PG skips, covering credential equivalence/rejection, preview without membership, history/rejoin, rollback and final-use/final-slot races. Its SQL update warning was corrected by explicitly joining the locked workspace to the invitation in the guard. Later tests have no such warning.

Migration failures exposed (a) TextClause object identity in reflected partial indexes, corrected by preserving their SQL text in comparisons; (b) SQLite's unreflected inline FK options, corrected with the approved leaf rebuild; and (c) historical fixtures accidentally selecting/inserting future ORM columns, corrected with precise historical projections/Core inserts. Old constraint assertions remain; they were not disabled. The changed consume_pending tuple required the existing exact test expectation to include None for ordinary login.

A final synthetic callback regression reproduced an unrelated stale OAuth cookie blocking a legitimate join continuation: one passing normal case and one failing stale-cookie case. OAuth nonce parsing now leaves absent proof on that unrelated invalid context; consume_pending still requires valid nonce/expiry for an actual OAuth-bound row. Both cases then passed, with the unchanged OAuth-consent suite. Recheck: `pytest tests_collective/test_join_pages.py tests_collective/test_login.py tests_collective/test_oauth_consent.py -q --tb=short` produced183 passed,138 skipped. No provider network was used.

Final focused command, using the installed `.venv/bin/pytest`:

```text
pytest tests_collective/test_invites.py tests_collective/test_members.py tests_collective/test_invite_migrations.py tests_collective/test_join_pages.py tests_collective/test_migrations.py tests_collective/test_workspace_migrations.py tests_collective/test_sessions.py tests_collective/test_login.py tests_collective/test_oauth_consent.py tests_collective/test_authz.py tests_collective/test_workspace_service.py tests_collective/test_models_workspace.py tests_collective/test_buckets.py tests_collective/test_config.py tests_collective/test_logging.py tests_collective/test_events.py tests_collective/test_event_ordering_pg.py tests_collective/test_workspace_api.py tests_collective/test_isolation_matrix.py -q --tb=short
```

Result: **487 passed, 2 failed, 242 skipped in27.57s**, exit1. No arbitrary deselection. Both failures are intentionally still-open integration expectations in unchanged test_workspace_api.py:

- test_operation_authority_matrix[sqlite], line677: its three mounted workspace cases do not yet cover the14 new OPERATIONS entries.
- test_registry_routes_and_matrix_policy_parity, line805: its original three-operation registry/route map still expects the pre-P3a2 set.

These are step8/9 gates for the next coder to expand with actual mounted callers and the full policy matrix, not assertions to weaken. All selected core storage/service/auth/limiter tests passed. The final run includes the existing default verifier/revoke/disable and old native workspace form/CSRF behavior checks. This is not a full-suite green claim.

The focused tests prove SQLite old-data preservation, empty migration drift, named/null-pair/exclusive constraints, forward-only refusal, static PostgreSQL0010 DDL order, actual credential/hash/code separation, safe detached DTOs/markers, once-only create Accept refusal before quota/domain effects, browser-handle binding/expiry/capacity/replay, confirmation replacement/brief-version refusal, atomic event/flush rollback, membership policy and exact Leave history, one-use/final-slot competition, five-failure runner lockout including rejection of a valid code until its deadline, network aggregation, protected bucket churn isolation and bounded refusal audits.

PG-specific tests were authored on the existing isolated fixture rather than unconditional availability skips. They exercise recipient-held User locks while transfer waits BEFORE Workspace for concurrent create/note, opposing transfers, actor disablement between provisional admission and ordered locks, and recipient disablement blocked until after transfer. Missing COLLECTIVE_TEST_DATABASE_URL caused the fixture skips; no PG locking/race execution is claimed. Other selected existing tests have their own PG-only skips.

Final `.venv/bin/ruff check` over all28 changed/new Python files passed. `.venv/bin/ruff format --check` reports28 already formatted. Canonical `.venv/bin/mypy src tests examples tests_collective` passed across351 files. Scoped `git diff --check` passed. No new dependency or resolver/install was used.

## Exact UI adapter handoff

All DB arguments below are AsyncSession; settings is CollectiveSettings; actor is the existing HumanActor. Service dictionaries are detached explicit projections. Services do not authenticate arbitrary caller-supplied identities: HTTP adapters must use the one runner. Service mutation methods that emit events commit through commit_with_events. The runner commits non-event changes and no-op results and rolls back before fixed, bounded refusal auditing.

```python
run_console_operation(request: Request, name: str, security: WorkspaceSecurityInputs,
    *, raw_body: bytes | None = None, path_id: str | None = None,
    target_id: str | None = None) -> tuple[dict[str, Any], str]
```

The tuple is `(internal_adapter_data, csrf_token)`. path_id is the workspace ID for workspace/member/invite management, but ONLY for join_stage it is the raw aci credential from the landing path. target_id is the invite or target member ID for revoke/role operations. Transfer's member_id and Leave's expected_member_id are strict body fields instead. Reads accept only the existing limit/cursor grammar for workspace_list/invite_list; credential/unknown/duplicate queries are refused.

The14 added names are invite_create/list/revoke/preview/select/redeem, join_stage/cancel, member_list/note/set_role/revoke, workspace_leave, workspace_transfer_owner. There is no caller-controlled anonymous flag. Only the named join_stage operation can stage without a cookie; it grants no membership. All other operations freshly verify real cookie/User/admission in their transaction. The transfer branch alone starts with lock_user=False and repeats normal verification after ordered User locks.

Reuse the existing route `_security` raw/per-net boundary and `_body` 32KB undecoded/no-DB reader before calling the runner. decode_body(raw, media, media_valid) is a neutral runner decoder delegating to the existing envelope parser; parsing remains after fresh auth and before strict domain checks with body-only CSRF/exact Origin. Do not create a second principal or deserialize a submitted hash/selection. `WorkspaceSecurityInputs.join_browser_token` is repr-hidden and filled only by the bounded raw-cookie reader, including duplicate/alias/prod-name rejection.

The invite_create runner checks raw Accept: exactly one trimmed application/json field, max128 bytes, AFTER fresh auth/CSRF/scoped admin checks but BEFORE quota/create. `require_create_json(request)` is available in operations.py; enforcement is already inside the runner. Return the result as201 application/json with the exact InviteCreateOut, link/code shown only in that response. No native/form303 representation, flash, persisted redisplay, blind retry or GET retrieval is supported. Existing native workspace create stays303. Other nonsecret UI mutations can follow the plan's200 JSON `{next_path}` or ordinary native303 adapter behavior; the runner does not fabricate redirect paths.

invite_preview runner data is the INTERNAL owned-form envelope `{"preview": exact_preview_dto, "confirmation": tag}`. Do not merge confirmation into the peer DTO schema. invite_select stages a raw body code and returns `{"changed": True}`; it never joins. invite_redeem accepts only confirmation, optional note and body csrf_token. member_list returns MemberPage including exact self_member_id for the Leave form. workspace_leave requires that expected_member_id; never substitute a later active membership. join_cancel clears only session selection.

For anonymous join_stage, runner data `{"browser_token": raw_handle}` is an INTERNAL cookie-setting result, never a public JSON/page DTO. The UI adapter must set join_cookie_name(settings), HttpOnly/Lax/path=/, Secure in prod, with at most the original five-minute TTL, then303 immediately to clean /join. The cookie never contains a token, code, candidate hash, invite ID or user ID. Signed-in join_stage verifies the raw link, stores only its canonical hash/expiry in the real session and returns changed=true. All join/once-only outputs and errors/redirects need the plan's no-store/no-referrer/CSP headers.

Exact session contracts:

```python
verify_console_session_in_transaction(db, settings, credential: str | None,
    *, lock_user: bool = True) -> tuple[ConsolePrincipal, ConsoleSession]
stage_anonymous_join(sessionmaker, settings, raw_link: str,
    *, old_browser_token: str | None = None) -> str  # opaque raw browser handle
stage_session_join(db, settings, principal: ConsolePrincipal, row: ConsoleSession,
    *, raw_link: str | None = None, raw_code: str | None = None) -> None
selection_from_session(settings, principal: ConsolePrincipal,
    row: ConsoleSession) -> StagedInviteSelection
clear_join_selection(row: ConsoleSession) -> None
join_cookie_name(settings) -> str
create_pending(sessionmaker, settings, *, old_browser_token=None,
    oauth_pending_id=None, oauth_browser_nonce=None, oauth_browser_expires_at=None,
    join_browser_token: str | None = None) -> PendingLogin
consume_pending(sessionmaker, settings, browser_token: str | None,
    *, oauth_browser_nonce=None, oauth_browser_expires_at=None, consent_enabled=False,
    join_browser_token: str | None = None) -> tuple[str, str, JoinContinuation | None]
issue_session(sessionmaker, settings, user_id: str, *, replaced_credential=None,
    join_continuation: JoinContinuation | None = None,
    join_browser_token: str | None = None) -> ConsolePrincipal
```

consume_pending returns `(verifier, return_path, internal_continuation)`; existing login.py is updated. JoinContinuation is repr-hidden with login_pending_id and join_pending_id, not authority from HTTP. issue_session revalidates the consumed login/exact raw handle under admission and consumes the join once, copying ORIGINAL candidate/remaining expiry. A candidate still needs selection resolution. Fixed login selectors are `/login?join=1` and `/auth/google?join=1`. Callback redirects exactly /join with no authenticated query and clears its owned pending cookie; it never redeems. No future api.join import is needed. A future api/join._selection_from_session should reuse the existing verified helper/runner rather than create another proof system.

Exact invite service contracts:

```python
create(db, actor, settings, workspace_id, role="member", max_uses=1,
    expiry_days: int | None = None) -> dict
list_for_workspace(db, actor, settings, workspace_id, *, limit=20, cursor=None) -> dict
revoke(db, actor, workspace_id, invite_id) -> dict
resolve_raw_link(db, settings, raw_link: str) -> str  # verified canonical LINK hash
resolve_raw_code(db, settings, raw_code: str) -> str  # that same canonical LINK hash
preview(db, actor, settings, selection: StagedInviteSelection) -> tuple[dict, str]
redeem(db, actor, settings, selection: StagedInviteSelection,
    confirmation: str, note: str = "") -> dict
```

preview returns `(exact_preview_dto, confirmation_tag)`. StagedInviteSelection is repr-hidden, has no public positional constructor and is populated from a verified ConsoleSession through the private factory. Raw resolvers verify raw credentials only; `_resolve_selected` compares the UNIQUE indexed stored hash without double hashing or reconstructing raw credentials. No route can supply its own digest as proof.

Exact member service contracts:

```python
list_active(db, actor, workspace_id) -> dict
set_note(db, actor, workspace_id, note: str) -> dict
set_role(db, actor, workspace_id, member_id, role: str) -> dict
revoke(db, actor, workspace_id, member_id) -> dict
leave(db, actor, workspace_id, expected_member_id: str) -> dict
_lock_transfer_users(db, actor, workspace_id, member_id) -> tuple[str, ...]
transfer_owner(db, actor, settings, workspace_id, member_id, confirmed: bool,
    *, locked_users: tuple[str, ...] | None = None) -> dict
```

Direct transfer callers must enter BEFORE any User/W locks and either let transfer_owner acquire the ordered pair or use the runner's provisional-session -> ordered-users -> normal-verifier path and pass its locked_users tuple. Do not lock actor User first and add recipient later. No UI adapter should call these services to bypass fresh-cookie runner authority.

Parent-provided browser research, not my own browsing or execution: [Fetch specification: append a request Origin header](https://fetch.spec.whatwg.org/#append-a-request-origin-header). The parent reports no-referrer POST Origin becomes null only when mode is not cors. The sequential UI coder must explicitly keep `mode: 'cors'`, same-origin URL, `credentials: 'same-origin'`, `referrerPolicy: 'no-referrer'`, fixed Accept application/json and redirect:error. Strict server Origin is unchanged. Actual Chromium proof remains required; this attribution supplies no browser acceptance evidence.

## Preservation and remaining gates

No remaining assigned core stub is known. Core validation still needs real isolated PostgreSQL execution (including the authored barrier/FK/disable races) and independent finished-code review. The next sequential coder owns step8 routers/forms/script/mounts/links and full mounted-operation policy/isolation/route parity tests. Native no-JS creation refusal, actual201 transport, lost-response handling, no-referrer/cors Origin behavior, accessible rendering and complete browser journeys are still unverified UI work.

Whole-package>=90% statement/branch coverage, full SQLite/PG with zero PG skips/deselections, exact U2 body, installed wheel/resources, synthetic installed-app Chromium, independent Sol QA/review, source commit, and the separately reviewed live0010 backup/clone/restore/migration/restart/two-account handoff remain later gates. No source-only test result is presented as live0009 readiness or real human/Google acceptance.

The parent retains live app19752/parent19351/exec84404. I performed no localhost HTTP/browser, actual DB migration/read, process control, runtime restart, Google operation or private configuration read. On-disk0010 can make the existing0009 application's readyz report503 if queried; I did not query it or mask readiness. Existing real workspace/auth data are outside these fixtures and untouched.

The five old Figma WIP files were hash-only throughout and retain initial hashes: coder e31a79da82ec906a0f6782295b8d7ae74d3de1b726dd4ba96e916cd57f1c5b70; reviewer-r2 63b6d92d183e872f4aee85474d6ea779345319a859acd3e8f4d535a787b0d1bd; reviewer 8dca17a1340093cbb6c57ead59a644a5a5a9cae1e081f39d787c9a9c0b915e29; planner 5f4666cfffb21b7fdce88e35bea50db0bcfd6acde74d3a65215db4493dad5070; plan60bb0541c85f1b0a3e37a68245928b62360109765846152706166c84003224be. Existing dirty graph stamp SHA256 remains88d36b5a4023ff5990b46a9f92c574cf70d428385417cf6d6d790edd9d4e52b2; it was not restored. Forbidden private files and CLAUDE.md were not read, hashed or modified.

## STEP8 and mounted-route/UI-owned STEP9 continuation — 2026-10-31

Attribution: requested implementation route `gpt-6-luna`; explicit runtime model
attestation is unavailable in this interface, so no model identity is claimed.
Sole coder; no child or parallel agent. Read Ponytail full (full mode), gstack
`/qa` functional workflow and `/investigate` workflow, and graphify skill. Applied
Ponytail's smallest-complete-change checks and `/qa`'s functional target/isolation
contract. No global gstack preamble/state/telemetry/upgrades, network, browser,
process control or paid call. Read-only external-CWD graph query:
`P3a2 STEP8 STEP9 mounted console invite join membership routes tests`;
it surfaced `console_workspaces`, the operation runner, and the existing join
core/UI boundary, then source was checked directly. Graph snapshot was stale/legacy
and only a navigation aid. Graph is stale after this source change; no graph update
was run. No changes to the approved plan or reviewer log.

Implemented the approved STEP8 surfaces: new `api/console_members.py` and
`api/join.py`; mounted both in `app.py`; added workspace detail navigation for
Invitations and Members. The members adapter uses only `run_console_operation`,
including invite creation's exact raw Accept gate and fresh cookie/CSRF boundary.
Management JSON mutations return 200 `{next_path}` only for exactly one
`Accept: application/json`; ordinary nonsecret HTML form submissions retain 303.
Invite create remains fetch-only, disabled until the local handler is installed,
returns201 with the validated `InviteCreateOut` exactly once, and cannot redisplay
credentials from GET/list/reload. The fixed `/join/_forms.js` uses explicit CORS
mode, same-origin credentials, no-referrer, redirect:error and exact Accept;
validates the exact invite DTO and the fixed canonical local navigation paths;
uses textContent; disables duplicate submission; and leaves uncertain outcomes
blocked with an outcome-unknown message. Valid JSON 4xx denials remain visible
and retryable as a new explicit submit. Join pages render only a clean URL after
staging, an opaque HttpOnly browser handle for anonymous staging, signed-in code
entry or the selected preview, escaped workspace brief/peer fields, scan warning,
sharing boundary, and explicit CSRF-bound accept/cancel. No GET/preview/login
accepts an invite. Join/one-time responses and errors carry no-store,
no-referrer and CSP; CSP permits only self script/connect/form, forbids base URI
and framing. Management page form policy remains same-origin so native nonsecret
POSTs retain the strict Origin check and existing 303 behavior; no Origin:null
exception was introduced.

Narrow integration correction in `api/operations.py`: `invite_preview` returns an
empty selection envelope with fresh runner CSRF when the verified session has no
staged selection. A present-but-expired/invalid selection still follows the invite
failure path. The page does not query ConsoleSession or call the session verifier
outside the runner. This was required for signed-in `/join` code entry without
turning an empty visit into an invite guess.

Mounted test ownership: `test_join_pages.py` proves once-only response shape,
unsupported create representation, list/reload non-retrieval, 21-row pagination,
script contract constraints, anonymous staging cookie, and mounted code→preview→
explicit accept→member list. `test_workspace_api.py` now proves every registered
operation has a route caller and includes the new router paths in the real surface
parity test and auth-state matrix. `test_isolation_matrix.py` covers mounted owner,
member/viewer/admin, foreign/left/revoked, role controls, CSRF, unauthorized
cookie-less access, and JSON versus native 303 behavior. Existing core matrix
assertions were extended; none were weakened.

Final focused command (SQLite fixtures; no PG service started):
`pytest tests_collective/test_invites.py tests_collective/test_members.py tests_collective/test_invite_migrations.py tests_collective/test_join_pages.py tests_collective/test_migrations.py tests_collective/test_workspace_migrations.py tests_collective/test_sessions.py tests_collective/test_login.py tests_collective/test_oauth_consent.py tests_collective/test_authz.py tests_collective/test_workspace_service.py tests_collective/test_models_workspace.py tests_collective/test_buckets.py tests_collective/test_config.py tests_collective/test_logging.py tests_collective/test_events.py tests_collective/test_event_ordering_pg.py tests_collective/test_workspace_api.py tests_collective/test_isolation_matrix.py -q --tb=short`
Result: **493 passed, 246 skipped, 0 failed** (exit0). Prior two integration failures
for missing operation authority coverage and registry/route parity now pass. The
focused mounted-only subset also passed **37 passed, 33 skipped**. Canonical
`.venv/bin/mypy src tests examples tests_collective`: **353 files, no issues**.
Changed-file Ruff check passed; all seven checked files were formatted. Scoped
`git diff --check` passed. No full package coverage run or 90% coverage claim.

Remaining gates, not implied by ASGI/static checks: actual Chromium verification
of no-referrer/CORS Origin behavior, JS execution/unknown response behavior and
native form Origin behavior; PostgreSQL lock/race suite (parent reports cached
image but no test resources were started); full SQLite/PG suite and coverage gate;
wheel/U2/independent review and separately approved local migration handoff.
The browser and PG checks remain unrun by instruction. No source commit/staging,
DB migration, process action or live app request was performed. Existing HEAD remains
`174f856ca634117f03ed9013951b294265f712b8`; the checkout retains the pre-existing
core migration/service/auth edits and other untracked plan/Figma work alongside this
UI slice. No claim that those broader worktree changes are mine.

UI STEP8/STEP9 paths authored/modified in this continuation:
- New `src/agents_collective/api/console_members.py` and `src/agents_collective/api/join.py`.
- Modified `src/agents_collective/app.py`, `src/agents_collective/api/console_workspaces.py`, and narrow `src/agents_collective/api/operations.py` integration above.
- Modified `tests_collective/test_join_pages.py`, `tests_collective/test_workspace_api.py`, and `tests_collective/test_isolation_matrix.py`.
- This attributed section appended; prior core log preserved.

## Bounded UI handoff checkpoint — 2026-10-31

Parent requested immediate handoff and no further source edits/tests. The UI scope
is left uncommitted and unaccepted for independent Sol review. No child agent,
PG service, browser, migration, process action, or commit was started. Model route
was requested as `gpt-6-luna`; runtime attestation is unavailable here and is not
claimed.

Exact checks already run against the UI implementation before the final two-line
Join workspace entry/assertion addition:

- Focused mounted subset: **37 passed, 33 skipped**.
- Scoped 19-file P3a2 integration command recorded above: **493 passed, 246 skipped,
  0 failed**, exit0, 28.73s. This includes route registry/auth-policy parity and
  the earlier two registry/authority failures; both passed in this run.
- Canonical `.venv/bin/mypy src tests examples tests_collective`: **353 files, no
  issues**.
- Ruff check passed for all seven UI-touched Python files; format check passed.
- Scoped `git diff --check` passed before the final Join workspace link/assertion.

After those checks, `_list_html` gained the visible Join a workspace link and its
mounted page assertion. Per parent instruction, no command/test was run after that
small final edit. Thus the preceding exact results do not validate those last two
lines. No claim of browser execution or final acceptance is made.

Changed-file list for this bounded UI continuation (operations.py and
`test_join_pages.py` also contain the preceding core coder's uncommitted work):

- New: `src/agents_collective/api/console_members.py`,
  `src/agents_collective/api/join.py`.
- Modified: `src/agents_collective/app.py`,
  `src/agents_collective/api/console_workspaces.py`,
  `src/agents_collective/api/operations.py` (only the empty-selection
  `invite_preview` runner integration in this continuation).
- Modified owning tests: `tests_collective/test_join_pages.py`,
  `tests_collective/test_workspace_api.py`,
  `tests_collective/test_isolation_matrix.py`.
- This coder log section appended. No plan/reviewer log changed.

Known review/verification gaps for the next routed reviewer: actual Chromium must
verify fetch `mode:'cors'` + `no-referrer` Origin behavior, exact once-only DTO
handling, response-loss/invalid-response UX and native form Origin/303 behavior;
script behavior has source-contract assertions only, not browser execution. The
mounted tests do not exercise a successful transfer-owner UI journey or a mounted
cancel POST separately (runner/service contracts are covered in the prior core
suite). PostgreSQL lock/race tests remain skipped because no test service was
started. The full package coverage >=90% gate, full SQLite/PG package runs, wheel,
U2 and independent Sol review remain unrun. No real two-account/Google acceptance,
live migration, source commit or readiness claim.

## Corrective items13–15 / F1–F3 checkpoint — 2026-10-31

Requested developer model: `gpt-6.1-sol`. No independent runtime/model attestation
is claimed. Sole sequential developer, no children or parallel runner. The user's
explicit assignment overrides default orchestration/delegation for this pass.
Read current AGENTS.md, installed Ponytail full, gstack `/investigate` and `/qa`
functional workflows and their functional scope/exploration instructions, and
Graphify instructions. Applied root-cause tracing, permanent red regressions,
minimal owning repairs, durable-state assertions and final revalidation. Caller
restrictions override global preamble/state/telemetry/upgrades, external calls,
commits and other toolkit output. No global helper/state or lock was acquired.

Read the complete cumulative plan, SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`,
the newest separate Astra-requested full-SHA APPROVE in the plan-reviewer log,
F1–F3 in the finished-code reviewer log, and the full previous coder checkpoint.
Approval is the implementation contract, not attested runtime model identity or
finished-code acceptance. Only approved corrective13→14→15 and owning regressions
were implemented. F4/item16 and item17 remain the next sequential developer's work.
No new out-of-scope production fix was found or attempted.

Graph first, before source orientation: external CWD
`/private/tmp/collective-continue-query-p1bhzgud`, command
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'LoginPending create_pending cleanup console_members' --budget 1500`.
Exit0,13861-node snapshot;428 matches,49 displayed within budget. It located
sessions/login/model symbols but mostly legacy neighbors, so exact current source
and focused caller searches supplied authority. Project report header2026-10-30,
built833af335, large961-file corpus warning; reported historical extraction cost0,
no graph extraction/paid call here. The external query copy has no GRAPH_REPORT.md
(a read-only header attempt returned missing file); the project header was read
instead. Graph remains stale; no project graph writes, refresh, stamp repair or
parallel graphify runner. Later user steering explicitly preserves this boundary.

### Scope and implemented repairs

Only these five Python paths changed in this pass, plus this appended log section:

- `src/agents_collective/auth/login.py`: exact `?join=1` sets internal join_return;
  no staged cookie is required. Callback clean303 is based on fixed `/join`
  return_path, independent of whether a selection exists.
- `src/agents_collective/auth/sessions.py`: keyword-only `join_return: bool=False`
  records only fixed `/join` with empty proof/context for code-only login. Supplied
  staged handle still must validate; all join/OAuth context mixtures are rejected.
  consume_pending admits only the fixed empty join return and supplies no
  continuation. Late unrelated cookie never supplies a session selection.
  Shared cleanup retains consumed unexpired LoginPending only while its exact
  JoinPending exists, is unconsumed and unexpired. Expired login rows remain
  removable. Terminal join rows are not deleted while ANY login reference remains,
  preventing FK SET NULL from silently converting selected proof to return-only.
  Existing100-row batches, caps, admission locks, original expiries, consume replay
  denial and issue_session's fresh revalidation remain in place.
- `src/agents_collective/api/console_members.py`: owner-only required labeled
  New owner select uses already-projected active nonself local member IDs and
  escaped label/role text. Existing confirmation stays. Empty candidate explanation
  and disabled control sit outside a submitting form, so the existing script's
  form-button enabling cannot enable it. No new query/DTO/permission mechanism;
  server eligibility, sorted User locks and quota remain authoritative.
- `tests_collective/test_join_pages.py`: expanded rendered anonymous login journey
  for link/code/late cookie, with/without stale unrelated OAuth cookie; fresh CSRF,
  selected preview and explicit Accept. Before Accept: no Member/use/Redemption/
  Event delta. Mounted invalid/expired/foreign/missing proof and exact-selector
  cases reject without provider exchange or session/domain writes; return-only
  join refuses each OAuth context field. Mounted provider exchange pauses on
  bounded Events while a separate committed transaction performs admission-locked
  cleanup, then resumes: live proof issues once with original hash/expiry, expired
  proof refuses, replay fails, post-issuance cleanup reclaims both rows. Mounted
  transfer selects an actual rendered option, submits rendered CSRF/confirmation,
  proves owner FK, old-owner admin, target owner, unique owner and exactly one
  Audit/Event. Duplicate escaped labels, owner-only visibility, empty candidates,
  stale departed target and disabled target are covered; refusals permit only the
  specific bounded refusal Audit and preserve owner/roles/events.
- `tests_collective/test_sessions.py`: original login-versus-join expiry, in-flight
  retention/capacity, ordinary consumed login cleanup, after-issuance cleanup and
  replay;101 login references to expired/consumed join rows prove100-row batching
  never nulls a remaining reference and eventually reclaims the join row.

Test value: F1 protects code-only verified login without creating invite authority;
fails when a link cookie is mandatory or late cookie attaches proof; previous
callback coverage always staged a link. F2 protects the actual provider-await
interval and original lifetime; fails when cleanup discards proof or nulls a live
reference; prior cleanup tests never completed join issuance across cleanup.
F3 protects a discoverable mounted transfer and atomic result; fails when the page
requires an undisplayed ID; prior tests exercised service transfer only. All use
existing real storage/ASGI boundaries, no production test seam, sleeps or new
lifecycle framework. Mocked provider does not prove Google or Chromium acceptance;
SQLite execution does not prove PostgreSQL locks.

### Actual command receipts, including failures

Private retained receipt root: `/private/tmp/collective-f123-pthuyf6h`.
No prior receipt overwritten. Native installed toolchain only; synthetic guarded
`_env_file=None` fixtures, PG URL explicitly unset for tests, no unexpected provider
network, pytest cache disabled and bytecode disabled. Tests use owned private
SQLite stores; no actual/local app DB, provider, browser or localhost request.
All test assertions/barriers have bounded waits; no timing sleep was introduced.

- `f1-red.txt`, replay `f1-red-replay.txt`:4 failed,2 passed,29 deselected. Both
  reproduce code/late-cookie auth-start401 versus required302. Initial shell's cat
  masked its wrapper exit; replay with pipefail retained actual exit1.
- `f1-green.txt`:189 passed,1 failed,141 skipped. Failure was the existing expiry
  regression: cleanup SET NULL downgraded the invalid bound flow after F1. This
  established why F2 reference protection is necessary; test was not weakened.
- `f2-red.txt`:1 failed,1 passed,2 skipped,35 deselected; mounted live proof was
  deleted while callback waited. `f2-red-extended.txt`:6 failed,4 passed,10 skipped,
  73 deselected; four failures were fixture digest-length mistakes, retained as
  failed receipts. Corrected only synthetic digests to valid64-character values.
  `f2-red-corrected.txt`:same6/4/10/73, now all six failures are actual retention/
  reference defects. No production guard/constraint was relaxed.
- `f12-green.txt`:227 passed,162 skipped, exit0 across join/session/login/consent.
- `f3-red.txt`:4 failed,4 skipped,39 deselected, missing selector/empty explanation.
  `f3-green.txt`:4 passed,4 skipped,39 deselected, exit0.
- `ruff-before-format.txt`:initial formatting/import findings (25 remaining after
  adding explicit ordered-journey complexity annotations). Earlier first check
  also flagged those four long ordered tests and a synthetic constant; corrected
  test formatting/imports and the synthetic computed hash input, not assertions.
- `final-focused.txt`:522 passed,271 skipped in31.86s, exit0. First canonical mypy
  receipt `mypy-final.txt`:exit1, one test context-map annotation error,353 files
  checked. Annotated the dict-of-dicts, preserving all values and assertions.
- **Final current Python bytes** `final-current.txt`: **522 passed,271 skipped
  in31.49s**, exit0, no test deselections. Command:

```text
PYTHONDONTWRITEBYTECODE=1 env -u COLLECTIVE_TEST_DATABASE_URL .venv/bin/pytest tests_collective/test_invites.py tests_collective/test_members.py tests_collective/test_invite_migrations.py tests_collective/test_join_pages.py tests_collective/test_migrations.py tests_collective/test_workspace_migrations.py tests_collective/test_sessions.py tests_collective/test_login.py tests_collective/test_oauth_consent.py tests_collective/test_authz.py tests_collective/test_workspace_service.py tests_collective/test_models_workspace.py tests_collective/test_buckets.py tests_collective/test_config.py tests_collective/test_logging.py tests_collective/test_events.py tests_collective/test_event_ordering_pg.py tests_collective/test_workspace_api.py tests_collective/test_isolation_matrix.py -q --tb=short -p no:cacheprovider --basetemp=/private/tmp/collective-f123-pthuyf6h/final-current
```

- `mypy-pass.txt`: `.venv/bin/mypy src tests examples tests_collective --cache-dir
  /private/tmp/collective-f123-pthuyf6h/mypy-cache`, **353 files pass**, exit0.
  `ruff-pass.txt` / `format-pass.txt`:five changed Python files pass check and format
  (all5 already formatted), exit0. Scoped tracked `git diff --check` passed;
  untracked source/test paths were also covered by Ruff/format. No install/resolver.

### Preservation and checkpoint limits

Before/after hash manifest covers existing selected project source/tests, plan/
review logs, old five Figma files (hash-only), graph files/stamp, AGENTS and pins.
Before this append only the five allowed Python paths differ;2177 other recorded
paths match, index unchanged. Final preservation receipt checks this log begins
with the entire previous log bytes and only the six authorized paths changed.
HEAD remains `174f856ca634117f03ed9013951b294265f712b8`, branch
`claude/project-pivot-plan-2afb77`. No stage, commit, branch or other Git mutation.
Existing unrelated edits and all prior log sections retained. Plan and reviewer
logs unchanged. No CLAUDE.md or .claude/settings.local.json access, private config/
env read, actual DB/migration/start/stop or process ownership claim. Live app19752,
parent19351 and held exec84404 untouched. On-disk0010 may make0009 readyz503;
no query, masking or new live-health claim.

No known F1–F3 implementation gap remains after scoped SQLite/ASGI checks. This is
a corrective checkpoint, not source acceptance or a self-issued independent review.
F4/item16 and item17 race/fault work remain assigned to the next sequential coder.
Full SQLite and real PG zero-skips/deselections, unchanged combined90% coverage,
U2, rebuilt installed wheel/resources, actual installed Chromium/keyboard/focus,
independent finished-code/acceptance review, separately reviewed live handoff and
real two-human acceptance remain mandatory future gates, not waived.

Skipped: F4/item16, item17, full-suite coverage, real PG, U2/wheel, Chromium,
independent review, live handoff and two-human gates by this checkpoint's scope.
Risk: focused synthetic green does not establish full source or live acceptance;
graph remains stale until a later dedicated runner handoff.

## Item16 / F4 mounted policy matrix checkpoint — 2026-10-31

**Bounded test-only checkpoint complete. Valid policy cases exposed no production
 defect requiring a plan amendment.** No production repair, expected-policy
 relaxation, xfail, new skip condition or item17 race/fault work was introduced.
 PostgreSQL execution and all original acceptance gates remain pending.

Original explicitly requested route: `gpt-6.1-sol`. Human pause/resume preserved
this assignment; the resume/send-input interface did not select a model, and no
new override or runtime model attestation is claimed. Sole sequential developer,
no children/other worker. During the pause I made no writes; the already-started
test command had completed166 passed/166 skipped before the stop check. Human
explicitly resumed. Live AGENTS.md was reread and full-plan SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`
and newest separate Astra-requested APPROVE rechecked. Relevant item16/F4/current
source govern, rather than historical green inventories. Previously read installed
Ponytail full and gstack `/qa` functional and `/investigate` workflows continued:
real valid requests, isolated initial states, durable results, exact audit effects,
failure investigation and revalidation. No global preamble/state/telemetry/upgrade
helper, paid call, install or separate global saved-review claim.

External Graphify orientation before source searches, same interpreter
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python`, CWD
`/private/tmp/collective-continue-query-p1bhzgud`, budget1500:
- Before pause: query `run_console_operation test_isolation_matrix workspace_transfer_owner`, exit0,1091 matches/51 displayed.
- After resume: query `run_console_operation test_isolation_matrix OAuthTokenStore`, exit0,975 matches/52 displayed.
Both surfaced mostly legacy source; exact current collective source/callers were
read instead. Snapshot13861 nodes, report2026-10-30/built833af335, historical
extraction-cost report0 input/output; no new graph extraction/cost claim. Graph
remains stale. No graph write/update, stamp repair or parallel runner. Parent
acknowledged missed runner handoff after174; dedicated runner refresh is queued
after each reviewed phase commit, not assigned to this developer.

### Exact authored manifest and policy evidence

Only these three existing tests and this appended coder-log section changed.
No conftest change or new test module/production seam was necessary.

- `tests_collective/test_isolation_matrix.py`: shared synthetic tenant setup,
  explicit valid request bodies and whole-domain snapshots; mounted read aliases,
  workspace-list filters, role/state mutations, foreign invite/member targets,
  transfer recipient eligibility/quota/confirmation and exact Leave target cases.
- `tests_collective/test_workspace_api.py`: genuine API-key and OAuth access-bearer
  isolation for all11 mutation callers, anonymous-only raw-link staging, bearer +
  different member-cookie authority, and durable mixed-error precedence cases.
- `tests_collective/test_join_pages.py`: both raw-link and code selection, preview,
  explicit redeem/no-op/history across applicable actors/states; mounted cancel;
  original rendered Leave M1 HTTP request -> explicit new-invite M2 admission ->
  identical method/URL/headers/body replay; revoked-history/new-invite rejoin and
  submitted proof failures. Existing rendered successful F3 transfer tests rerun.
- `agent-logs/coder-collective-p3a2.md`: this attributed append only; prior sections
  retained. Final binding verifies old top-level test function ASTs unchanged.

| Actual operation / caller | Executed policy cases |
|---|---|
| workspace_create JSON + native form | O/A/M/V and unrelated historical/tenant/state contexts may provision; actual retained-owned quota refusal leaves all state intact. |
| workspace_list HTML + JSON | O/A/M/V see own active/archived membership only; existing foreign W and left/revoked/deleting rows absent; exact page/item keys, markers and privacy. |
| workspace_get HTML + JSON | O/A/M/V active/archived reads; existing foreign/left/revoked/deleting404; exact detached JSON keys/markers and no User/provider/foreign disclosure. |
| invite_create / revoke / list | O/A allowed; M/V403; left/revoked/foreign/archived writes404, deleting404; archived O/A list allowed. Actual existing foreign invite under own W404 for O and A. Revoke replay has no extra Audit/Event. Create retains exact once-only DTO. HTML list reveals no stored digest/prefix/link/code. |
| member_list HTML + JSON | All active roles and archived reads; foreign/left/revoked/deleting404. Exact item/page keys and nested marker pointers; historical members omitted; no global IDs/emails. |
| member_note | O/A/M/V edits only own note; other member unchanged. Foreign/left/revoked/archived/deleting404; supplied target member field422 with no write. |
| member_set_role / revoke | Owner manages admin/member/viewer nonowners; admin member/viewer changes/revokes, no admin grant or admin target. Self/owner403, M/V403, existing foreign targets404, departed targets404. Revoked target role404; scoped revoke replay no-op. Owner/admin denial snapshots include exact fixed refusal audit only. |
| workspace_leave | Exact own A/M/V succeeds; owner403; foreign/revoked/wrong-user/unknown expected row404; archived/deleting refusal, exact left row replay no-op. Original rendered M1 request after new M2 admission preserves M2, both redemptions/uses and all Audit/Event rows. |
| workspace_transfer_owner | Only current owner succeeds; eligible member/admin/viewer targets; admin/member/viewer callers403. Foreign/left/revoked/archive/deleting404. Nonself target, disabled/unadmitted/departed/foreign recipient, retained quota and confirmation failures preserve all state. Existing rendered F3 option journey proves owner FK, roles and one Audit/Event. |
| invite_select / join_stage / invite_preview | Real code POST and raw-link GET for O/A/M/V, nonmember with existing other W, and left/revoked humans. Only own server selection changes; preview has only its specified Audit. Terminal invite/W can be staged but yields no valid preview/accept. Empty and code-only entry remains covered by preserved F1 tests. |
| invite_redeem | Existing active roles/notes never overwritten or use/history spent. Nonmember/left/revoked new admission uses a new row and one use/redemption/Audit/Event. Same completed active redemption replays after invite expiry/exhaustion/revoke; left/revoked redemption refuses even after new-invite M2 admission. Invalid code/tag/other-session tag/expired selection leave exact state intact. |
| join_cancel | O/A/M/V, outsider and left/revoked/archive/deleting contexts clear only their own selection; other session selections stay; repeat no-op, no domain/Audit/Event delta. |

Bodies/targets are real and valid for the tested policy decision; no zero UUID,
malformed envelope or registry equality substitutes for those cells. The explicit
unknown Leave target is an intentional unknown-target case, not tenant proof.
Cases follow actual decision classes, not an irrelevant Cartesian product. Each
actual HTML/JSON read alias and mutation caller is exercised. Existing malformed
transport/auth-order inventories remain as separate tests and were not weakened.

Every denied domain request compares all columns of Workspace, Member, Invite,
InviteRedemption, Event, ConsoleSession (including selection), JoinPending and
all previous Audit rows. Only the exact one specified refusal Audit is allowed:
fixed action, fixed reason, current verified actor or NULL before auth, NULL
actor_agent/target/ip_net. No wholesale Audit exemption. Preview additionally
proves every previous Audit is unchanged before admitting its one fixed preview
Audit. Selection/cancel comparisons retain session identity/other columns/other
users and assert session row IDs are unchanged. Positive state changes are checked
against expected owner/role/note/member/use/history/Event/Audit invariants.

OAuth credentials are minted by existing synthetic consent/authorization-code
fixtures and the real OAuthTokenStore.exchange_code, then accepted by load_access
with expected subject/resource/scope. API keys are issued by issue_api_key and
accepted by verify_api_key before and after probes. Both real credentials alone
receive401 on each of the11 mutations with valid body/CSRF/confirmation and no
Cookie; no domain/selection change. Join-only refusals permit only their exact
unauthorized Audit; console adapters refuse before runner/audit. A valid bearer
plus a different member's cookie cannot gain the bearer's owner role. Raw-link
GET with bearer alone creates only an opaque, hash-bound anonymous JoinPending,
never a session or membership/preview. /v1/me is not used as OAuth validation.

Representative mixed failures use real foreign target IDs: valid cookie + invalid
CSRF403 before target policy; revoked cookie + bounded malformed JSON401; oversize
revoked input413 before runner; valid body/CSRF + existing foreign target404.
Full durable snapshots and narrowly specified audit effects accompany each result.
Existing strict Origin/Accept/oversize and raw-security guards are unchanged.

### Actual receipts and current verification

Retained private root `/private/tmp/collective-f4-_v4cy37e`; no receipt overwritten.
Installed native tools only; existing `_env_file=None` configuration isolation,
repo DB/network guards, per-test private SQLite storage, PG test URL explicitly
unset. No real environment/config/DB access or external provider call. Both
backend fixture parameters remain; no PG fixture/guard was altered.

- `matrix-first.txt`: **166 passed,166 skipped in19.44s**, exit0 (completed before
  pause). Initial valid read/mutation matrix only, not F4 completion.
- `matrix-second.txt`: **300 passed,2 failed,294 skipped in36.29s**, exit1. Both
  failures were my test's audit-reason assumption for foreign invite revocation:
  expected invite_invalid, actual fixed workspace_not_found. Source's scoped
  lookup explicitly raises WorkspaceNotFound and plan requires opaque404 here;
  corrected test reason only, preserving status/no-write/privacy assertions.
  This was not a production defect or plan amendment.
- `static-initial.txt`:132 formatting/import/complexity/test-literal findings,
  exit1; `static-after-format.txt`:6 remaining import/unused-noqa/style findings.
  Corrected only test formatting/imports and precise ordered-journey annotations.
- `mypy-first.txt`:exit1, three test typing errors: SQLAlchemy __table__'s static
  FromClause type, primary-key column typing, optional cookie passed to verifier.
  Used a precise Table type cast and asserted the generated cookie exists. No
  fixture constraint, policy assertion or security boundary relaxed.
- `matrix-final.txt`: **306 passed,298 skipped in36.67s**, exit0. Then added admin/
  viewer transfer positives and strengthened revoked-history/new-invite proof.
- `final-current.txt`:three owning files, **308 passed,300 skipped in37.02s**,
  exit0. Command:

```text
PYTHONDONTWRITEBYTECODE=1 env -u COLLECTIVE_TEST_DATABASE_URL .venv/bin/pytest tests_collective/test_isolation_matrix.py tests_collective/test_workspace_api.py tests_collective/test_join_pages.py -q --tb=short -p no:cacheprovider --basetemp=/private/tmp/collective-f4-_v4cy37e/final-current
```

- After the sole final strengthening of preview's existing-Audit preservation
  assertion, `join-final-audit.txt`: **80 passed,73 skipped in9.61s**, exit0 on
  final test_join_pages bytes. Other two owning files unchanged from308/300 run.
- `ruff-current.txt`:all3 changed Python files pass; `format-current.txt`:all3
  already formatted, exit0. Earlier failed static receipts remain retained,
  including `ruff-final-2.txt`'s one ordered-test complexity finding, subsequently
  annotated specifically rather than weakening the assertions.
- `mypy-current.txt`:canonical `.venv/bin/mypy src tests examples tests_collective
  --cache-dir /private/tmp/collective-f4-_v4cy37e/mypy-cache`, **353 files pass**,
  exit0. No added dependency or broad package coverage run.

No remaining known unauthored minimum item16 policy cell or reproduced production
defect in this bounded matrix. This is not exhaustive arbitrary cross-product,
real PG/browser execution, independent review or source acceptance. The300 skipped
three-file backend cases still require actual owned PG execution; authored tests
cannot prove PG locking/constraints. All original full SQLite/real-PG zero-skip
and combined90% gates, U2, installed wheel/resources, actual installed Chromium,
independent finished-code re-review, reviewed live0010 handoff and two-human
acceptance remain mandatory. Item17 independent storage schedules/fault proof is
next and was not started here.

### Preservation

Pre-pass manifests and final binding preserve F1–F3 source/tests, all preexisting
work, previous coder-log bytes, approved plan/reviewer logs, protected selected
source/tests/pins, old five Figma files (hash-only) and dirty graph stamp SHA256
`88d36b5a4023ff5990b46a9f92c574cf70d428385417cf6d6d790edd9d4e52b2`.
Only three allowed tests plus this append differ. No conftest, production,
plan/reviewer/status, AgentBoard, CI/dependency/U2/contracts/db.py/tokens/Event
writer or migration edit. No CLAUDE.md or .claude/settings.local.json read/hash/
write. HEAD remains174f856ca634117f03ed9013951b294265f712b8 on
claude/project-pivot-plan-2afb77; index unchanged. No stage/commit/Git mutation.
No browser/Google/localhost/local app request, process start/stop/live migration;
app19752/parent19351/held exec84404 untouched. On-disk0010 may make0009 readyz503;
no health probe, masking or live-readiness assertion.

Skipped: item17, actual PG, full coverage/U2/wheel/Chromium, independent review,
live handoff and two-human gates, all still mandatory.
Risk: scoped synthetic green does not establish complete acceptance; graph stale,
with dedicated refresh queued only after reviewed phase commits.

## Item17 storage schedule/fault checkpoint — 2026-10-31

**Bounded item17 test-only work complete; no production defect requiring a plan
amendment surfaced in the executed SQLite cases.** Actual PostgreSQL execution,
independent review and all original acceptance gates remain pending. No source
repair, new skip/xfail, relaxed expectation or production testing seam was added.

Original explicit requested route: `gpt-6.1-sol`. Resume did not select a new model;
no new model override or runtime attestation is claimed. Sole sequential developer,
no children/other worker. Human explicitly resumed after the prior pause. Rechecked
current AGENTS.md, full plan SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`
and its newest separate Astra-requested APPROVE. Relevant item17/current owning
tests and service boundaries supplied scope. Continued installed Ponytail full,
gstack `/qa` functional contracts and `/investigate` root-cause/trace/verification
workflows already read in this session. No global preamble/state/telemetry/upgrade
helpers, paid calls, installs, outside agents or global review claims.

Graph first before orientation: from external
`/private/tmp/collective-continue-query-p1bhzgud`, ran
`/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'redeem transfer_owner test_invites' --budget 1500`.
Exit0,108 matches/54 displayed in13861-node snapshot. Mostly legacy AgentBoard
neighbors, so exact collective source/callers were verified instead. Report remains
2026-10-30/built833af335; historical extraction report0 tokens is not accounting for
this run. No graph extraction/update/output/stamp write. Graph stale; dedicated
runner refresh remains queued after reviewed phase commits.

### Existing inventory and changes

Before editing, inventoried existing tests and actual service/commit boundaries:
- Invite code/projection/history/confirmation/collision/cursor tests; four Member/
  Redemption/Audit/Event flush-fault cases; two gather-only final-use/final-slot
  cases (the latter already used different invites).
- Member policy/Leave/role/transfer/quota/recipient tests and transfer Event-flush
  failure after demotion; five PG-only cases covering recipient-held User lock vs
  create/note (two cases), opposing transfers, actor disable after provisional
  verification, and recipient disable after locked transfer. Those PG schedules
  are preserved, not replaced or claimed executed.

Only authored paths:
1. `tests_collective/test_invites.py`.
2. `tests_collective/test_members.py`.
3. `agent-logs/coder-collective-p3a2.md`, this append only.

No new fixture/module or test-infrastructure production seam. Tests reuse the
existing migrated file-SQLite/isolated PG fixtures and authentic service methods,
selection/session helpers, configured-project admission and sole event writer.
The shared test-only ordering helper uses SQLAlchemy engine events around real
statements; it does not replace SQL, locks, FK checks, service functions or commits.

### Executed/authored schedule map

| Owning test | Controlled schedule and asserted result |
|---|---|
| strengthened `test_independent_connections_serialize_last_use_or_final_member_slot` | Both possible first applicants, last-use and last-member-slot cases. Real holder W acquisition -> real contender wait -> release. Exactly one successful applicant and one InviteInvalid, winning user's one redemption/use/Member/Audit/Event. Final-slot case retains two DIFFERENT invites and checks each individual use count. No arbitrary exception/deadlock/503 counts as refusal success. |
| `test_revoke_and_redeem_real_lock_orders` | Invite revoke before/after first redemption AND before/after completed own-redemption replay. Revoke first prevents new admission/use; admission first commits then revoke. Completed active history replays without duplicate use/Member/history/Audit/Event in either order despite revocation. Exact revoke and join Event order and Audit action counts. |
| `test_waiting_accept_rechecks_committed_workspace_and_fresh_expiry` | Writer owns W while contender is actually waiting; controlled existing invite clock reaches the stored original expiry before release, still strictly before selection expiry. Waiting accept refuses without any domain/Audit/Event change. Committed archived/deleting W before waiting accept likewise refuses. Reverse orders prove accepted admission commits first, then the serialized fixture state update, with one use/member/redemption/accept Audit/join Event. No archive feature introduced: only a fixture-owned locked state update, as item17 specifies. |
| `test_admission_and_exact_membership_mutation_serialized_orders` | Sixteen cases: fresh-invite acceptance versus prior-history replay, each against actual Leave/revoke/role/transfer, both first-writer orders. Real cookie-session verification and configured-project admission; transfer uses provisional session-only phase -> sorted Users -> normal verifier before service. Leave/revoke first permits a genuinely new-invite NEW row, never restores the old row; old-redemption replay instead rejects. Admission first while already active is a no-op, then exact membership mutation wins. Role/transfer in either order preserves resulting admin/owner privileges and original note, owner FK and unique active owner. Per-invite uses, exact old redemption rows, Membership history, old Audits/Events and new Event refs/actors/counts checked; no duplicate/resurrected/overwritten state. |

The ordering helper leases two distinct real physical driver connections, pauses
first only AFTER its actual W SELECT/lock has executed, and releases it only after
the competing operation attempts its real DB lock. On SQLite, that observed lock
is BEGIN IMMEDIATE, not a fictitious row lock. Both tasks are asserted pending
before release. In PostgreSQL the authored branch additionally obtains distinct
real backend PIDs and polls pg_blocking_pids under a finite timeout until the
first backend is the actual blocker. Depending on correct caller lock order,
member operations can block at ConsoleSession/User before W; expiry/state/capacity/
invite-revoke schedules explicitly require W or SQLite's writer gate. No sleep,
mock SQL/FK, extra lock protocol or expected deadlock. All waits are bounded and
owned tasks are drained/cancelled in finally; engine hooks are removed in finally.
PG observation code is authored but **not executed** in this assignment.

### Fault map and rollback proof

`test_guard_and_precommit_faults_rollback_all_flushed_rows` has three cases on both
backend fixtures:
- **Guard-zero expiry crossing:** real active-member lookup after the valid invite
  check advances the existing invite clock to its stored expiry, before guard's
  fresh timestamp. Selection remains unexpired. Actual guarded UPDATE executes
  once and returns no admission; InviteInvalid is the real service outcome.
- **Guard execution boundary failure:** SQLAlchemy after_cursor_execute hook fires
  only for the real Invite UPDATE; a same-transaction SELECT proves uses actually
  incremented to1, then the hook raises a synthetic RuntimeError before the caller
  receives the UPDATE result. This is injected execution-boundary failure after
  actual SQL, not a mocked guard, natural DB outage claim or later flush fault.
- **Pre-COMMIT failure:** Session.before_commit is attached to this exact writer
  session. It verifies no pending new/dirty objects and SELECTs the actual flushed
  use increment, new Member, Redemption, Audit and member.joined Event inside the
  transaction, then raises BEFORE the DBAPI COMMIT. No failure after successful
  commit is labeled rollback evidence.

Hooks are removed in finally; writer is explicitly rolled back. Its physical
connection stays leased while a fresh reader obtains a DIFFERENT physical
connection and compares all columns of Workspace, Invite, Member, Redemption,
Audit and Event against the exact pre-fault snapshot. Thus the test does not trust
an ORM identity map or only count selected rows. Each real guard executes once;
only the before-commit arm reaches that commit hook. Existing four invite flush
fault tests and transfer Event-flush/demotion rollback test also gained complete
fresh-reader snapshot equality while preserving every previous assertion.

### Actual checks and retained receipts

Private receipt root: `/private/tmp/collective-item17-z57k5t_5`. All output receipts
preserved. Native installed toolchain, guarded synthetic `_env_file=None` fixtures,
PG URL explicitly unset, private per-test SQLite stores, bytecode and pytest cache
disabled. No real configuration/environment/DB/provider/network access or owned
PG service. No fixture skips or guards changed.

- `invites-first.txt`: **38 passed,29 skipped in2.51s**, exit0, initial schedules/
  faults plus deterministic capacity tests.
- `members-first.txt`: **24 passed,29 skipped in2.43s**, exit0, existing member
  tests plus the16 new membership/admission schedules.
- `ruff-initial.txt`:exit1,33 import/format/ordered-helper complexity findings;
  `ruff-after-format.txt`:one helper statement-count finding. Formatted imports/
  lines and specifically annotated the ordered probe/cleanup helper; no assertion
  removed to meet lint.
- `mypy-first.txt`:exit1, five test typing findings for SQLAlchemy FromClause/Table
  metadata and asyncio.gather's return annotation. Precise Table casts and
  Sequence annotation corrected typing without changing SQL or runtime outcomes.
- `owning-current.txt`: **66 passed,62 skipped in4.96s**, exit0 after adding reverse
  workspace-state orders and historical invite-revocation replay.
- `owning-final.txt`: **66 passed,62 skipped in5.10s**, exit0 after typing fixes.
- **Final bytes** `final-current.txt`: **66 passed,62 skipped in5.11s**, exit0,
  including final transfer Event-failure snapshot equality. Exact command:

```text
PYTHONDONTWRITEBYTECODE=1 env -u COLLECTIVE_TEST_DATABASE_URL .venv/bin/pytest tests_collective/test_invites.py tests_collective/test_members.py -q --tb=short -p no:cacheprovider --basetemp=/private/tmp/collective-item17-z57k5t_5/final-current
```

- `ruff-pass.txt`:both changed Python files pass; `format-pass.txt`:both already
  formatted, exit0. `mypy-current.txt`:canonical `.venv/bin/mypy src tests examples
  tests_collective --cache-dir /private/tmp/collective-item17-z57k5t_5/mypy-cache`,
  **353 source files pass**, exit0. No package/dependency resolution or install.

No native pytest case failed; the deliberate injected fault arms passed by proving
refusal/rollback. Failed static receipts above are retained. No production repair
or plan amendment is currently required by these executed cases. No known
remaining unauthored item17 schedule/fault gap after this inventory; actual PG
execution of all62 skipped cases (including the five original PG-only User/FK/
transfer schedules) remains required, not waived or inferred from SQLite.

### Preservation and next gates

Before/final manifests bind all selected existing source/tests, F1–F4, approved
plan/reviewer logs, pins, graph outputs/stamp and old five Figma files (hash-only).
Only the two owning tests and this appended log differ. Prior test assertions and
log prefix preserved; existing capacity tests strengthened, not retired. No
CLAUDE.md or .claude/settings.local.json read/hash/write. No production, AgentBoard,
CI/dependency/U2/contracts/db.py/tokens/Event writer/old migration/status edits.
HEAD174f856ca634117f03ed9013951b294265f712b8 and branch
claude/project-pivot-plan-2afb77 remain unchanged; index untouched, no staging,
commit or Git mutation. Graph stamp remains
88d36b5a4023ff5990b46a9f92c574cf70d428385417cf6d6d790edd9d4e52b2.
No browser/Google/localhost/local app/private DB or app/service start/stop/live
migration. App19752/parent19351/held exec84404 untouched. Source0010 may make old0009
ready503; no probe, masking or healthy-runtime claim.

Independent review, full SQLite and actual PG zero-skip combined90% coverage,
U2, wheel/resources, actual installed Chromium, reviewed source/status commit,
dedicated graphify-runner update after commit, reviewed live handoff and real
two-account acceptance remain mandatory next gates; this is not full acceptance.

Skipped: real PG, full coverage/U2/wheel/Chromium, independent review, reviewed
commit/graph refresh/live handoff and two-human gates, all pending.
Risk: SQLite green does not prove PostgreSQL locks/FKs or complete acceptance;
graph remains stale until its separately queued runner handoff.

## Item19 exact route-inventory correction — 2026-10-31

Requested developer selection: `gpt-6-luna`; the current execution interface provides no independent runtime-model attestation, so no runtime identity claim is made. Sole sequential developer; no child or parallel worker. Read current `AGENTS.md` and the installed Ponytail full instructions. Applied Ponytail full and the installed gstack `/qa` functional-regression workflow within the caller's scope; intentionally omitted global preamble/state/telemetry/upgrades and broad QA phases as explicitly excluded. No production defect was identified and no behavior fix was made.

Verified `docs/collective/PLAN_P3a2_invitations_membership.md` SHA256 `2f05ee8fde5781d84c42f0e48e5f4f2d5fa1ed155303a145a2da52d18b9be01b` and the latest separate Astra `APPROVE` record for that exact full hash in `agent-logs/plan-reviewer-collective-p3a2.md`. Implemented item19 only in `tests_collective/test_app_edge.py::test_oauth_integration_adds_only_reviewed_public_surface`: updated its captured-surface comment and added exactly the approved16 literal method/path tuples. Preserved all old literal entries, recursive inventory, exact equality and every following OAuth/MCP/cache/status assertion. No source, plan, reviewer/verifier/status, config, fixture or other test changed.

Graphify: read the installed skill and ran the exact identifier query from `/private/tmp/collective-continue-query-p1bhzgud` with `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'test_oauth_integration_adds_only_reviewed_public_surface' --budget 1000`. It returned noisy/truncated legacy-oriented results; it did not materially guide the named-file edit, so source and the approved item19 were authoritative. No project graph output or query stamp was written. Graph is stale after this source edit; refresh remains for the dedicated graphify runner.

Scoped functional check used guarded synthetic settings, explicitly unset `COLLECTIVE_TEST_DATABASE_URL`, disabled bytecode/pytest cache and retained output under `/private/tmp/collective-item19-coder-20261031/`:

```text
PYTHONDONTWRITEBYTECODE=1 env -u COLLECTIVE_TEST_DATABASE_URL .venv/bin/pytest tests_collective/test_app_edge.py::test_oauth_integration_adds_only_reviewed_public_surface -q --tb=short -p no:cacheprovider --basetemp=/private/tmp/collective-item19-coder-20261031/pytest-tmp
1 passed in 0.55s
```

`.venv/bin/ruff check tests_collective/test_app_edge.py`: passed. `.venv/bin/ruff format --check tests_collective/test_app_edge.py`: passed, already formatted. `git diff --check -- tests_collective/test_app_edge.py`: passed. These scoped checks do not replace the verifier's fresh full SQLite/static/mypy/U2 gates. The recorded legacy full result (1732 passed,1 failed,1045 PG skips;94.1565% coverage) remains FAILED, not relabeled.

No commit, staging, graph refresh, DB/provider/browser/network/process action, install, migration or acceptance-status edit. Existing unrelated worktree changes were preserved. No runtime model attestation claim.

Skipped: full SQLite/static/mypy/U2, PostgreSQL, wheel, browser and live/two-human gates, all reserved for the verifier. Risk: this single-node green result does not establish whole-suite acceptance; the legacy full failure remains open.


## 2026-11-01 — Factual local0010/manual-Chrome closeout

No product code was edited in this closeout; reviewed P3a2 schema0010 source
remains uncommitted on HEAD174f856ca634117f03ed9013951b294265f712b8.
Earlier native stop/prove and frozen-tail failures remain retained. The narrowly
reviewed tail correction kept the exact historical PID/start/intent and pre-stop
historical prefix;76 named helper checks passed before fresh helper review and
parent execution. Parent then completed the actual0010 preservation/backup/clone/
restore, single upgrade/check and same-config startup. Old workspace/owner/auth/
keys/activity/backups were retained; no failed checkpoint is relabeled PASS.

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
