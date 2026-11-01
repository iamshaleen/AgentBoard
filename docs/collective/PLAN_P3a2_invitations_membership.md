# P3a2 — usable human invitations and membership

2026-10-31, Asia/Singapore. **PROPOSED; separate full-SHA Astra approval required.**
Planner explicitly parent-routed `model: gpt-6.1-sol`; independent runtime
attestation unavailable only, nonblocking. Sole sequential planner, no children.
This pass writes this plan and own log only. No implementation or live operations.
Applied installed gstack `/plan-eng-review` functional planning and Ponytail full;
no global preamble/state/telemetry/upgrades, paid calls or global saved-review claim.

## Outcome, source of truth and scope challenge

**Invited groups: friends, teams, or communities using their own agents.** This
slice makes the human foundation usable: an owner creates an invite, a verified
human previews it and explicitly joins, and humans manage their memberships.
Joining grants access only to this shared workspace; it never grants anyone's
private chats, files, tools, credentials, budgets, approvals or runtime. Agents,
their scopes, tasks and A2A remain later slices. No email/message sending is added.

Effective contract: `docs/PLAN_agents_collective.md` §§4.3/4.4/4.7/4.9/4.12–4.14,
P3a.6/P3a.11 and human join portion of P3b.2; current P3a1 plan including its
authoritative R2 corrections wins over historical shorthand. Current source wins
over stale graph and obsolete original migration0003 numbers. Preserve current
cookie-only HumanActor boundary: no domain bearer REST/MCP, machine invite_accept,
agent autojoin, new provider setup, public HTTPS/staging/native ChatGPT or logout fix.

Parent-supplied committed checkpoint `174f856ca634117f03ed9013951b294265f712b8`
is the reviewed nine-doc/log child of P3a1 sourcee189573. Local SQLite0009 handoff,
old-data preservation, human-reported own-Chrome create/owner/reload/list and
read-only exact workspace/owner/audit/event storage proof are accepted history.
Postcommit independent receipt is `/private/tmp/collective-p3a1b-bse80bsn/postcommit-review.json`,
SHA256 `5a48dfe46f378451bf75fe550251ed11c188ad262088051749deb209d87b9657`.
App19752/parent19351/exec84404 are historical launch hints, not current ownership
observations. No handoff rework or live DB read is needed to plan this slice.

Existing primitives solve identity, admission, body bounds, raw cookie/header
ambiguity, CSRF, peer-text scanning, event-tail commits, protected buckets and
file/PG isolation. Extend those exact callers. Minimum new domain modules are
`models/invite.py`, `services/invite_service.py`, `services/member_service.py`
and mounted `api/console_members.py`, `api/join.py`. A small server-side anonymous
join continuation is necessary because no session exists before login; a plaintext
invite cookie/auth return URL is unacceptable. No generalized auth/ops framework,
new dependency, template framework, Figma redesign or new service is warranted.

## Fixed policies to implement after Astra approval

Every human operation freshly verifies the cookie session, current User and exact
configured-project Google admission in its own DB transaction. Workspace operations
then call require_member before domain work: foreign/unknown/left/revoked/deleting
is opaque404, insufficient active role403, archived writes404. Preview/redeem are
the explicit exception to preexisting membership: a valid invite permits only its
narrow preview and explicit human admission. GET/preview/login never join.

| Operation | Actor and target policy |
|---|---|
| Invite create/list/revoke | Active owner/admin; grant role only member/viewer. No owner/admin invite. Creation defaults1 use/7 days, max50 uses/30 days; strict positive integers. |
| Member list | Any active member; active members only, at most50. Opaque workspace-local member IDs and required untrusted labels/notes, never global User/provider IDs or email. |
| Edit participation note | Active member edits own note only, optional on Accept; <=500 normalized characters, bounded raw input, raw+normalized secret scan. |
| Set role | Owner may set an active nonowner to admin/member/viewer. Admin may change only member/viewer targets between member/viewer. No self promotion; no owner role through this operation. |
| Revoke | Owner may revoke active nonowners; admin only member/viewer targets. Self uses Leave. No owner revocation. Repeat on an already revoked same-workspace target is a no-op, not a second event. |
| Leave | Self only, bound to required expected_member_id from the rendered self-membership; owner must transfer first. Mark that exact member left; never delete it or substitute a newer membership. Replay of that left row returns changed=false without fresh workspace access. |
| Transfer ownership | Current owner only, explicit confirmation, active different member target whose existing User is enabled and currently admitted by the configured-project Google rules; atomically demote old owner to admin, promote target and update owner_user_id. Enforce recipient's retained-owned-workspace quota. Exactly one active owner remains. |

The original plan defines role order and owner-before-leave, but not the full
role-edit matrix or demoted-owner role. The table is a **proposed bounded policy
clarification for Astra**, not a claim these details were previously approved.
No owner bypass, implicit transfer, deleted history or arbitrary reactivation.
Existing invites survive their creator leaving/revocation until invite revoke,
expiry/exhaustion or workspace inactivity, as the original invite state machine
specifies; member removal does not silently change stored invite policy.

Acceptance precedence (also a proposed explicit clarification for Astra):

| Current state after secret verification and fresh locks | Result |
|---|---|
| Same invite/user has successful redemption and its exact member row remains active | Return prior minimal success, no use/member/note/role/event change, even if invite later expired/exhausted/revoked. This replays a completed operation; it does not validate that invite for a new join. |
| Same redemption points to left/revoked member | invite_invalid; no resurrection, even if user now has a different active membership. |
| No prior redemption, already active workspace member | Only a currently active invite succeeds; no use, duplicate membership or new redemption/event. Never change their role/note. |
| No active membership and valid unused capacity | Guarded decrement-of-capacity/increment-of-uses plus new Member + Redemption + Audit/Event, all atomic. |
| Invalid secret, expired/revoked/exhausted invite, inactive workspace or full member cap | Same InviteInvalid status/body/code, no domain mutation. Existing successful-replay exception above is the only exception. |

A genuinely new invite can be explicitly accepted after leaving/revocation into
a NEW member row; never clear old left_at/revoked_at or reuse the old redemption.
Owner/admin retains invite revocation control. Preview itself always rejects
nonactive invites with the same opaque error, including after prior redemption.
No extra user decision is needed now: Astra reviews these concrete proposed
policies before a developer acts, and planner revises if required.

## Numbered implementation plan (one task at a time)

1. **Approval and preservation — plan/reviewer logs, no source edits first.**
   Separate `gpt-6-astra` `/plan-eng-review` records full-plan-SHA APPROVE or required
   revisions in `agent-logs/plan-reviewer-collective-p3a2.md`. Re-review every revision.
   Parent routes sequential implementation to `gpt-6-luna` (required installed
   `ponytail:ponytail`, full) or explicitly selected Sol; independent finished-code,
   source/browser/PG and status verification is separate `gpt-6.1-sol` `/review`
   and `/qa-only`. Every role reads current AGENTS, uses Graphify before orientation
   searches and records explicit route/attestation limit and skill use. No children
   or parallel developers in this shared dependency chain. Freeze explicit approved
   protected AgentBoard/U2 inputs, source baseline and initial index/unrelated work;
   exclude CLAUDE.md/private settings/env from reads/hashes. Old5 Figma hash-only,
   existing dirty graph stamp untouched. No branches, pushes, PRs or spend.

2. **Schema0010 and ORM registration — `models/invite.py::{Invite,
   InviteRedemption,JoinPending}`, `models/auth.py::{ConsoleSession,LoginPending}`,
   `models/__init__.py`, new `migrations/versions/0010_invitations_membership.py`.**
   Parent is0009; additive forward-only upgrade, downgrade raises. Use UTCDateTime,
   current naming conventions and explicit FK/index names. Add:

   | Table/columns | Exact persistence boundary |
   |---|---|
   | ac_invites | UUID id/workspace_id/created_by_member FKs; role member/viewer only; token_prefix8, token_hash64 and code_hmac64 each NOT NULL with its own unique constraint/index (token_hash is the indexed canonical link-selector digest); max_uses1..50, uses0..max_uses; expires_at, revoked_at, created_at. Index(workspace_id,id). Workspace CASCADE, creator Member RESTRICT. No plaintext link/code. |
   | ac_invite_redemptions | UUID id, invite_id FK CASCADE, user_id FK RESTRICT, member_id FK RESTRICT, redeemed_at; unique(invite_id,user_id), indexes member_id/user_id. History identifies the exact newly admitted Member. |
   | ac_join_pending | UUID id, unique browser_token_hash64, invite_token_hash64, created_at/expires_at/consumed_at; expiry and consumed indexes. Anonymous browser-bound pointer only; no user, provider data or raw secret. |
   | ConsoleSession additions | nullable pending_join_token_hash64 and pending_join_expires_at, null-pair constraint; existing sessions initialize both NULL. |
   | LoginPending addition | nullable join_pending_id FK ac_join_pending.id SET NULL; mutually exclusive with oauth_pending_id. Existing login/consent rows unchanged with new NULL column. |

   Preserve all existing table values/columns/objects including the retained test
   workspace, owner, auth data and0008 activity. If SQLite must batch-rebuild
   ac_login_pending to add its context constraint, explicitly preserve its existing
   FK/options/checks/indexes and old-column values. New0009 historical fixture
   snapshots must reflect old tables, not new ORM columns. No edit of0009 or old
   migration bodies; no event/model framework expansion or new workspace flags.
   Prefer SQLite append-only nullable columns with named inline checks referencing
   the added fields, preserving referenced auth tables in place; do not introduce
   a ConsoleSession rebuild merely for the new null-pair constraint. Explicitly
   prove dialect DDL/reflected constraints in the0010 migration tests.

3. **Locks and lifecycle service — `services/authz.py::require_member`,
   new `services/member_service.py::{list_active,set_note,set_role,revoke,leave,
   transfer_owner,_lock_transfer_users}`, `services/workspace_service.py::create`,
   `auth/sessions.py::verify_console_session_in_transaction`,
   `api/operations.py::run_console_operation`.**
   Add a narrowly scoped workspace-write-lock option to require_member: first lock
   Workspace by canonical id, then re-query active actor membership/policy under
   that lock. Existing reads retain their contract. All new workspace mutations,
   including invite create/revoke, redeem and membership changes, take this same
   workspace row lock; SQLite's existing BEGIN IMMEDIATE remains the writer gate.
   No pre-lock ORM object/cache may supply authority after a wait.
   Preserve PostgreSQL User FOR UPDATE, including workspace.create's explicit lock.
   Add keyword-only lock_user: bool=True to verify_console_session_in_transaction;
   default callers keep their existing session+User locks. ONLY transfer's runner
   calls lock_user=False initially: lock/verify the actor ConsoleSession, read/check
   User/admission provisionally, then decode CSRF/strict transfer input. No domain
   action or trusted actor result can escape this preliminary phase.
   Resolve candidate recipient user_id by target Member id AND workspace_id without
   row locks; this is a locator, not eligibility. _lock_transfer_users locks the
   distinct actor/recipient User rows one at a time in canonical ID ASC order,
   FOR UPDATE, before counting ownership or locking Workspace. Missing candidate
   still requires actor authorization
   before opaque target denial. Re-run the normal verifier with default lock_user=True
   (actor lock already held), fresh expiry and require_admitted_owner; refresh locked
   User reads with populate_existing=True so pre-lock ORM state cannot survive waits.
   Direct transfer service callers obey this same pre-User-lock entry contract;
   they cannot enter with an actor-only User lock and later add the recipient.
   Transfer order: actor session -> BOTH sorted Users -> Workspace -> Member rows
   ASC -> event-tail LAST. Count recipient's retained-owned workspaces under its
   already held User lock. All other operations retain session -> actor User -> Workspace ->
   Invite -> Member rows ASC -> Redemption -> event-tail LAST. workspace.create
   retains its User FOR UPDATE before counting its own retained ownership.
   No explicit target User/session lock is acquired after W. The owner_user_id FK's implicit
   KEY SHARE is covered by the recipient User lock already held by this transaction;
   both ownership writers also serialize quota through this same User lock, so no
   additional quota-advisory helper is needed. A target's concurrent create/other
   workspace operation finishes while transfer waits on its User BEFORE W;
   opposing transfers acquire the same sorted User order. No lock-mode upgrades or
   deadlock/503-as-success workaround. SQLite retains BEGIN IMMEDIATE.
   Under W, recheck target is the SAME active different Member for that locked User,
   User.disabled_at IS NULL and require_admitted_owner(db,settings,target_user_id)
   with lock=False passes. Missing/disabled/unadmitted target is opaque404, no transfer.
   This post-W eligibility check is the admission linearization point; User locks
   keep enabled state stable through commit. A disable committed first rejects;
   disable after the acquired lock waits and may apply AFTER transfer commits.
   No target session, email/deleted_at rule or automatic identity repair is involved.
   Actual identity inputs remain issuer/Google provider/canonical UUID/allowlist;
   no new identity-unlink operation is introduced.
   Affected shared callers: operations runner (transfer special phase; all other
   branches default), sessions.require_console_user and consent.verify_browser_in_transaction
   retain defaults; their existing session/revocation semantics must pass unchanged.
   workspace_service.create and direct test callers retain their signature and
   lock, with fresh locked User reads. No auth/api_keys admission interface change.
   Mutations recheck state/roles after locks and before writes. Transfer explicitly
   demotes/flushed old owner before promoting the target to satisfy the partial
   unique-owner index, all in one transaction with owner_user_id and audit/event.
   Event failure rolls back all three changes. New event kinds member.role_changed,
   member.note_changed and workspace.owner_transferred supplement existing
   member.left/revoked; refs contain workspace/member IDs only, no peer text/User IDs.
   `commit_with_events` remains the sole Event writer; no callbacks after commit.
   leave(db,actor,workspace_id,expected_member_id) locks W, then THAT Member by
   id+workspace_id+actor.user_id; never choose the latest active membership. Revoked,
   foreign or unknown expected row404; exact already-left row returns changed=false
   with only its own member_id, even if newer M2 is active. Only the expected active
   nonowner may leave an active W, emitting one audit/event; owner still refused.
   This narrow replay conveys no workspace data/authority and cannot touch M2.

4. **Invite cryptography and atomic acceptance — new
   `services/invite_service.py::{StagedInviteSelection,create,list_for_workspace,revoke,preview,redeem,
   resolve_raw_link,resolve_raw_code,_resolve_selected,normalize_code,_code_hmac}`
   using existing `errors.InviteInvalid`, token helpers,
   require_member and commit_with_events.**
   Reuse generate_token('aci') and constant-time verification of hashed256-bit
   link secret. Generate unbiased10-character Crockford code (~50 bits), display
   XXXXX-XXXXX, persist only domain-separated HMAC-SHA256 with token_pepper.
   Normalize ASCII upper-case, optional single middle hyphen, edge whitespace;
   Crockford O→0/I,L→1, reject U/other chars/embedded whitespace/overlength. Never
   truncate, reflect or log supplied values. Bounded retry only actual unique
   generated prefix/code collisions via savepoint; other integrity failures503,
   never fake success. Defaults/ranges use existing invite settings bounded to
   the contract caps (validated in config), not unbounded operator overrides.
   List uses bounded keyset20/default,max50 + domain-separated actor/workspace/
   operation/limit-bound signed cursor (same canonical parsing pattern as P3a1);
   never retrieve/return hashes, prefix, code or link. Revoke id scoped to W, not
   an unscoped invitation lookup; already revoked valid owned target is no-op.
   Separate input contracts, no interchangeable raw/hash string parameter:
   resolve_raw_link(db,settings,raw_link: str) -> str bounds/canonically parses aci format and
   uses verify_token(raw_link,stored_hash=invite.token_hash,pepper=...) on a raw
   credential only, returning its verified canonical token_hash.
   resolve_raw_code(db,settings,raw_code: str) -> str normalizes once, looks up
   the domain-separated code_hmac, constant-time verifies it and returns the matched
   invite's canonical token_hash, NEVER hash(code) or code_hmac as link selection.
   api/join.py::_selection_from_session(db,actor,verified_session) alone constructs
   a private repr=False StagedInviteSelection from the freshly verified server row
   (session/user binding, pending hash, original remaining expiry). preview/redeem
   take selection: StagedInviteSelection, not a raw/hash union or HTTP-supplied
   hash; redeem also takes the separately checked confirmation tag and note.
   _resolve_selected uses
   the UNIQUE indexed token_hash and constant-time digest comparison, never
   verify_token(stored_hash,...), double hashing or raw-secret reconstruction.
   Selection is a browser-bound candidate until this lookup and validity checks
   pass, not a freely constructible public proof. Preview then projects only the
   intended active invite/workspace, not workspace_get authority; no uses/events.
   Audit preview/refusal without invite secrets.
   Redeem discovers a candidate workspace from the verified selection, locks W
   FIRST and Invite SECOND, then freshly resolves policy/state/time/member cap
   and redemption history. Acceptance of a new member performs ONE conditional
   UPDATE ac_invites SET uses=uses+1 ... RETURNING id guarded by uses<max_uses,
   revoked_at IS NULL, expires_at>fresh_now, matching W active and active member
   COUNT<50, plus freshly verified selection. A zero-row update is InviteInvalid.
   Then Member + Redemption + Audit + member.joined commit together through
   commit_with_events. Workspace lock serializes different invites sharing the
   final slot; single-row guard protects uses independently. Fresh clock is sampled
   after waiting; no use is spent before idempotence checks. Do not catch arbitrary
   IntegrityError as already-member; own recorded success must be proven.
   Replay/idempotence follows the fixed table above. No plaintext persisted for
   once-only redisplay. Returned link/code exists only in successful create response.

5. **Protected prelogin continuation — `auth/sessions.py::{create_pending,
   consume_pending,issue_session,cleanup_auth_state,revoke_session}` and
   `auth/login.py::{login_page,start_google,google_callback}`; helpers in
   `api/join.py` for staging/selecting the pending invite.**
   Signed-in raw-link selection calls resolve_raw_link and stores the matched
   invite.token_hash +5-minute expiry in its freshly verified ConsoleSession;
   raw-code POST calls resolve_raw_code and stores that SAME link hash. Invalid
   candidates get only the opaque refusal. No GET can alter membership. Anonymous landing creates
   capped JoinPending with a random256-bit opaque browser handle whose hash is
   stored, and HttpOnly/Lax/path=/ cookie `ac_join_pending` (prod __Host- variant,
   Secure); cookie NEVER contains invite/code/hash. Reuse admission singleton,
   login_pending_max bound1000 and bounded100-row cleanup, no new background job.
   Anonymous staging's separate _candidate_link_hash(settings,raw_link) constructor
   bounds/canonically parses then hash_token(raw_link,pepper=...); its result may be
   UNVERIFIED and grants no preview. Store that original candidate only in JoinPending;
   any preview waits for verified login and _resolve_selected. Redirect303 to /join
   immediately; all subsequent URLs token/query-free. Original human-opened raw
   link may exist in browser history: do not promise to erase that history.
   Login uses only fixed `/login?join=1` and `/auth/google?join=1`, no raw token,
   invite id/hash, arbitrary return_to or provider parameter. start_google accepts
   exactly this literal selector OR existing OAuth flow, never both/duplicates.
   Bind JoinPending to this browser's LoginPending, retain its original TTL and
   exclude OAuth context. consume_pending verifies the RAW opaque browser handle
   against browser_token_hash and exact LoginPending.join_pending_id binding, not
   a supplied hash/row id alone, and returns
   an internal continuation id alongside verifier/return_path; update its actual
   login caller and test tuple unpacking. issue_session revalidates/consumes that
   continuation/handle binding under admission AFTER verified user resolution and
   copies the ORIGINAL candidate link hash/remaining expiry into the newly issued
   session, atomically and once; candidate still requires _resolve_selected. No
   browser body/query/path can set or substitute that hash or instantiate a selection.
   Callback redirects exactly /join for this context (no authenticated query),
   clears only owned pending cookie, and never redeems. Failure/cancel/expired/
   replayed/cross-browser pending returns safe login/join retry without authority.
   Existing normal login and OAuth-consent continuation contracts remain intact;
   consent.validate_login_return must not be used as join authorization.
   Join login page uses no-referrer and only Sign in/Continue to join; do not put
   the normal logout form into that context or change ordinary login/logout policy.
   No new provider network call, token cache, identity merge or email-based admission.

6. **One operation boundary and explicit DTOs — `api/operations.py::{OPERATIONS,
   run_console_operation,_query}`, `api/schemas.py`,
   `security/workspace_inputs.py::{WorkspaceSecurityInputs,read_workspace_security_inputs}`,
   `auth/consent.py::read_browser_security_inputs` reserved-name validation only.**
   Register invite_create/list/revoke, invite_preview/select/redeem, join_stage/cancel,
   member_list/note/set_role/revoke, workspace_leave/transfer_owner. Metadata explicitly
   distinguishes membership, admitted-human invite proof, and no-membership GET
   staging; no runner flag makes arbitrary operations anonymous. Existing workspace
   runner branches dispatch to services, sharing strict decoding/CSRF and safe DB
   exception behavior; no second authenticated-principal system or request-wide
   ambient permission. Refactor only the current create-only envelope decoder into
   a neutral strict body decoder used by old and new operations; preserve raw
   strings for service raw+normalized scanning. No prevalidated DTO loses raw text.
   Raw-ASGI reader adds bounded join cookie evidence (repr=False), reserved-cookie
   duplicate/alias/prod-name checks; consent reader must also reject its ambiguity
   during login/callback. No change to token validity or bearer authorization.
   Order: per-net admission/raw headers -> bounded undecoded32KB body with NO DB
   held -> fresh session/User/admission in sole transaction -> per-user limits ->
   decode/CSRF exact-origin/body-only csrf_token -> strict domain fields -> lock /
   policy/service. Header/query CSRF alternatives, unknown/duplicate fields, invalid
   JSON/form encoding, wrong content type and credential queries fail without
   domain writes. Bounded malformed body under revoked cookie still401; oversize
   may413 first per existing contract. Raw tokens/codes are credentials, not peer
   text: format/hash them, do not sanitize them into another valid credential.
   Transfer alone uses step3's preliminary session phase then sorted User locks and
   complete fresh re-verification before domain authority; all other operations
   retain the default locked-User order. WorkspaceLeave is a strict DTO with required
   canonical UUID expected_member_id (plus body-only csrf_token in transport), no
   user_id or optional "latest member" default. MemberPage includes self_member_id
   from the fresh active actor membership; render this value in the Leave form.
   An old form retains M1 even after rejoin creates M2. Existing WorkspaceOut and
   workspace-create DTO/form303 contracts remain unchanged.
   Selection POST/code and accept are authenticated CSRF operations. A session-bound
   HMAC confirmation tag covers selected invite hash, preview role/brief_version
   and expiry; accept submits only that tag + optional note + csrf_token. Changing
   selection or preview version invalidates the old tag, so two tabs cannot accept
   a different invite than shown. Pending selection remains briefly for safe
   own-redemption replay; it expires, clears on cancel/replacement/logout and cannot
   be populated via bearer/MCP/body hash. No hash or secret in the confirmation tag.

   Exhaustive projections (explicit detached dictionaries/DTOs, no ORM serialization):

   | Response | Allowed keys |
   |---|---|
   | Invite metadata | id, role, max_uses, uses, expires_at, revoked_at, created_at, computed state |
   | Invite create | metadata plus link and code, ONLY on successful creation |
   | Invite page | items, next_cursor (nullable), untrusted_fields (empty unless actual text projected) |
   | Preview | name, brief, role, inviter_label, sharing_rules (fixed trusted wording), expected_contribution (fixed prompt), secret_scan, untrusted_fields; CSRF/confirmation fields only in owned form envelope |
   | Member item | id (workspace-local membership), role, label, participation_note, joined_at, secret_scan, untrusted_fields |
   | Member page | items, self_member_id (workspace-local actor Member only), untrusted_fields with exact nested JSON pointers; <=50 active |
   | Mutation success | minimal workspace_id/member_id and changed/already_member as relevant; no User id or unrelated object ids |

   Inviter/member labels use sanitized capped64 display_name or fixed "Workspace
   member", NEVER email fallback. They are peer text; preview's name/brief/label
   and members' labels/notes get exact marker pointers and HTML escaping. Derive
   warning marker for notes/labels when projecting; raw+normalized scans refuse
   new blocked note content and flag warnings without inventing a new profile
   editor. A blocked raw/normalized provider display label is replaced with the
   fixed generic label, never emitted or logged as peer text. Returned link/code
   are credentials for the creator's intended one-time
   sharing, never embedded into unrelated peer content, audit or events.

7. **Guess protection and audit — `security/rate_limit.py::Limiter`,
   `security/buckets.py`, `config.py::CollectiveSettings`, `logging.py`.**
   Reuse one app workspace limiter/store so all join/invite callers share protected
   buckets; no per-route replacement store. Add create30/user/hour, preview30/user /
   60/IP-net per15min, redemption failure5/user per15min then15min user lockout,
   20/IP-net per15min. Preauth staging consumes protected per-net preview capacity;
   code selection and GET preview both count. Check locked-out state before a valid
   secret can bypass it; invalid preview guesses count as failures too. Preserve
   protected-prefix isolation and cap/eviction semantics; implement a bounded
   protected lockout record using existing store primitives, not an unbounded dict
   or progressively refilling five-token bucket mislabeled as15min lockout.
   New limit configuration fields use COLLECTIVE_RL_* bounded positive values;
   existing7/30/50 invite settings and50 member cap cannot be increased past contract
   hard caps; add validators/cross-checks while leaving current valid configs valid.
   Audit successful/refused preview/accept and create/revoke/lifecycle with fixed
   reasons and safe IDs only. Invalid-domain failure rolls back, then a bounded
   sanitized refusal Audit transaction persists the failure; no workspace Event.
   Audit persistence failure is a safe storage failure, not a successful join.
   Saturated requests get429/Retry-After, with bounded flood-audit suppression, no
   secret hash/user/provider fields in log output. Extend existing log redaction
   only for new join context/cookie/encoded path/code variants; never log bodies,
   raw selections, HMACs, rendered headers, raw DB exception params or auth URLs.

8. **Mount usable minimal HTML surfaces — `api/console_members.py`, `api/join.py`,
   `api/console_workspaces.py::{workspace_page,_list_html}`, `app.py::create_app`.**
   No unmounted backend-only checkpoint is completion. Register routers and add
   visible Workspaces→workspace→Invitations/Members links and Join workspace entry.

   | Route | Human interaction |
   |---|---|
   | GET /console/workspaces/{wid}/invites | Owner/admin list, paging, role/uses/days form and per-row Revoke. |
   | POST /console/api/workspaces/{wid}/invites | Fetch-only create with fixed Accept: application/json;201 application/json InviteCreateOut (metadata + link + code, no next_path), rendered once on the current page. GET/reload/list never retrieves secrets. Unsupported native/form representation406 before create. |
   | POST /console/api/workspaces/{wid}/invites/{iid}/revoke | Scoped Revoke form; safe return to list. |
   | GET /console/workspaces/{wid}/members | Active member list, own participation note and Leave; authorized role/revoke/transfer forms. |
   | GET /console/api/workspaces/{wid}/members | Same projected member list for console, not bearer REST. |
   | POST /console/api/workspaces/{wid}/members/{mid}/role or /revoke | Explicit target role/removal; server policy wins over hidden controls. |
   | POST /console/api/workspaces/{wid}/members/me/note | Self note only. |
   | POST /console/api/workspaces/{wid}/leave or /transfer-owner | Human confirmation; Leave requires expected_member_id from self_member_id, transfer its target member ID. No owner leave shortcut or substitution of a new self member. |
   | GET /join/{aci_token} | Bounded/hash-only staging then303 /join; last route after static /join routes. |
   | GET /join | Signed out: Sign in to join; signed in: code entry or selected preview, sharing boundary, role, note and explicit Accept/Cancel. |
   | POST /join | Strict CSRF code selection→preview; never join. |
   | POST /join/accept or /join/cancel | Fresh verified cookie + CSRF + current confirmation; accept redirects to owned workspace detail, cancel clears only pending selection. |

   Use semantic labels/buttons, keyboard/focus support, escaped text and role=status
   error region; no unsolicited tabs/toasts/design system. All join/one-time secret
   responses including errors/redirects are no-store/no-referrer, self form-action,
   base-uri none, frame-ancestors none. Existing defaults cover errors; explicit
   HTML CSP must retain those properties. Do not weaken strict CSRF to accept
   Origin:null: native no-referrer POST can produce it. Add ONE small same-origin
   script served at fixed `/join/_forms.js` from `api/join.py` (static constant,
   no framework/eval), CSP script-src self. It handles join POSTs using same-origin
   fetch, credentials same-origin, referrerPolicy no-referrer, existing body CSRF
   and redirect:'error', never automatic redirect following. All script requests
   send exactly Accept: application/json. Create succeeds ONLY on201 with JSON
   content type and the exact once-only DTO; no303/GET can deliver its credentials.
   Other handled mutations return200 application/json {next_path} on success;
   only fixed/canonical same-origin local paths are navigated. Non-success responses
   use existing JSON error envelopes (including401, not login redirects); unexpected
   status/content type/redirect is an uncertain outcome, not success or auto-retry.
   Errors use textContent/status region, no innerHTML, raw response logging or
   localStorage/sessionStorage. Join and invite-create submit controls render disabled;
   enable only after their handler is installed. No-JS shows an accessible explanation
   and Cancel/back link; no enabled native invite creation can strand an undisclosed
   invite. New console_members._require_create_json checks bounded raw Accept: exactly
   one field whose trimmed value is application/json; missing/wildcard/HTML/duplicates
   get fixed406 after common fresh auth/CSRF/scoped owner-admin checks but BEFORE
   calling create or consuming create quota. This applies even to a direct forged form POST; response
   selection never bypasses identity, policy or transaction checks.
   Create fetch renders link/code with textContent only, in current DOM memory;
   reload is GET with no secret retrieval or resubmit. Disable duplicate submission
   while in flight. If response is lost/invalid, show "outcome unknown" and inspect
   the metadata list before an explicit revoke/new-create choice; no blind retry or
   claim that lost credentials can be recovered. No secret flash/cache/cookie or
   clipboard permission request. Ordinary nonsecret native console mutations keep
   their303 pattern, and EXISTING workspace form create retains303 unchanged.
   Browser tests must demonstrate
   this exact no-referrer/Origin behavior; ASGI forged headers alone are insufficient.
   Fetch-only invitation creation never has a native303 success representation.

9. **Security/behavior tests at real boundaries — exact affected test scope.**
   New `tests_collective/test_invite_migrations.py`, `test_invites.py`,
   `test_members.py`, `test_join_pages.py` hold storage/service/route coverage.
   Extend existing `test_isolation_matrix.py`, `test_workspace_api.py`,
   `test_workspace_service.py`, `test_authz.py`, `test_migrations.py`,
   `test_workspace_migrations.py`, `test_models_workspace.py`, `test_sessions.py`,
   `test_login.py`, `test_oauth_consent.py`, `test_buckets.py`, `test_config.py`, `test_logging.py`,
   `test_events.py`, `test_event_ordering_pg.py`, `test_boundary_subprocess.py`,
   `_boundary_probe.py`, and `conftest.py` ONLY necessary shared synthetic fixtures.
   Preserve repository-root DB/network guards; no fixture can read real env/DB.
   All service/API fixture changes run both dialects using owned isolated schemas.
   R1 exact shared regression callers: test_sessions default verifier/require_console_user,
   test_oauth_consent default verify_browser_in_transaction, test_workspace_api's
   existing verifier spy and revoke/disable races, test_workspace_service direct
   create callers; keep safe default interfaces. New transfer tests enter with
   session-only preliminary locks, then both ordered Users, never actor-only first.

   | Contract | Required proof and credible failure |
   |---|---|
   | 0009→0010 | Fresh/upgrade, drift empty, exact old-column values/constraints/FKs/indexes/auth/test workspace preserved, nullable defaults, forward-only refusal without mutation. Pin old0009 historical tests to0009 via Alembic; head assertions become0010 and chain includes0009. Older0006/0008 reflection/drift tests exclude ONLY precisely new metadata, never weaken past invariants or replace drift with unconditional pass. |
   | Invite secrets/response (R2) | Keep crypto/collision/projection checks. Exact Accept application/json→201 JSON once-only DTO; missing/wildcard/HTML/duplicate Accept→406 with no invite/quota/event creation, including a direct form POST. No-JS creation disabled with explanation; JS renders once, GET/reload cannot retrieve it; lost/invalid/redirected response never automatically retries. Existing workspace native form303 unchanged. |
   | Idempotence/history | Fixed table: active same redemption replay, already-member different invite, left/revoked same redemption, genuinely new invite after departure, expired/exhausted/revoked each; no lost use/duplicate/restored row/role/note or duplicate audit/event. |
   | Races on file SQLite + PG (R1) | Keep one-use/final-slot/revoke/expiry/state/membership races. Transfer vs target create and another target workspace operation, plus opposing transfers, execute real owner_user_id FK updates on independent PG connections: force B actor User lock held while transfer waits BEFORE W/count, then both valid outcomes or quota refusal, never deadlock/503 accepted. Default session revoke/disable still serialize; transfer recheck rejects actor disabled between preliminary read and ordered lock. Target disabled/missing/unadmitted or no longer the expected active member fails with unchanged owner/roles/quota/audit/events; test disable-before versus disable-blocked-until-after-transfer. Barriers/lock observations, not sleeps or mocked FK SQL. |
   | Atomicity | Fault at guarded UPDATE/member/redemption/audit/event flush or commit rolls back all domain effects; correct-member/event actor/refs, event tail ordering preserved, no duplicate events for replays. |
   | Continuation/proof types (R3) | Real raw link→candidate hash only→clean303→login/callback handle binding→selected preview→accept; code resolves to the identical canonical LINK hash and equivalent result. Tests discard raw credential after staging, never retain it in a test-only session field. Submitted token_hash/code_hmac, hash as raw link/code, double-hashed candidate, foreign session/handle/id and stale confirmation fail; no reconstruction/body-hash authority. Keep expiry/replay/capacity/revoked-user/OAuth-context/CSRF/raw-alias/two-tab/brief-version tests and no URL/cookie digest exposure. |
   | Policy/privacy | EVERY OPERATIONS entry and actual mounted caller under own/peer/foreign/left/revoked/member/viewer/admin/owner, role targets and malformed IDs; API-key/OAuth bearer cannot call any domain mutation/accept; no User UUID/email/provider metadata even for authorized peers, exact nested markers/cursor privacy and scan/XSS/Unicode/control vectors. |
   | Guess protection | Actual5-fail lockout and timed15min recovery, per-net aggregation/trusted proxy rules, previews protected from ordinary bucket churn, preauth capacity, shared route store,429 Retry-After, bounded audit/store memory. |
   | Lifecycle/Leave precondition (R4) | Leave M1→new invite explicitly admits M2→replay ORIGINAL POST expected_member_id=M1: M2 stays active, invite uses/redemption history unchanged, no duplicate leave audit/event. Include serialized leave/rejoin interleave, same-row replay, missing/malformed/foreign-user/foreign-workspace expected ID, revoked row404 and owner refusal. Keep unique owner/owner_user_id, quota, target freshness, self-note boundaries and immediate access loss. |

   These are owning-boundary regressions for new security branches, not mirror tests
   or tests requiring new public seams. No obsolete tests retired. Malformed transport
   and auth/CSRF failures retain their distinct statuses; only invite validity failures
   share InviteInvalid. Capture exact no-domain-write assertions, not merely HTTP codes.

10. **Source/build/browser acceptance, review, then bounded local source commit.**
    Reuse existing installed/frozen toolchain with network disabled and _env_file=None.
    Run focused tests, changed-file Ruff/format, canonical
    `uv run --frozen mypy src tests examples tests_collective`, exact CI U2 shell body
    with U2_BASE unset, and full
    `uv run --frozen pytest tests_collective --cov=agents_collective --cov-branch --cov-fail-under=90 -q`
    on SQLite and again against an owned PG17 test service. Whole-package combined
    statements+branches >=90%, unchanged exclusions/thresholds; SQLite PG-only skips
    expected, full PG ZERO skips/deselections. No paid provisioning/dependency/pin/CI
    changes; reuse authorized local PG tooling and exact-ID cleanup, never broad kill.
    Rebuild/install real wheel outside checkout and verify new migration/module/script
    resource availability, scanner resources and import boundary. No app-owned browser.
    Sol `/qa-only` + gstack `/browse` uses disposable synthetic two-human contexts,
    actual installed app/lifespan/storage and synthetic upstream auth. Exercise owner
    JSON201 create→shown-once/reload/list/revoke, no-JS disabled create/direct-form
    refusal without mutation, lost-response warning/no automatic retry, anonymous
    hash-only link/login, code→preview→explicit
    accept→role/note/member list, revoke/leave/transfer and immediate access loss;
    no-referrer/fetch/CSRF actual Chromium, happy consoles clean, expected denials
    attributed. Synthetic proof does not claim real Google or own-Chrome acceptance.
    Save safe private receipts/screenshots without invite secrets; no raw HAR/cookies.
    Independent Sol `/review`/`qa-only` checks full plan parity, all operations matrix,
    PG/race/coverage/browser/wheel/protected manifest, with no unresolved required fix.
    Update current status sections only in `docs/collective/{PROGRESS,MVP_STATUS,README}.md`
    to built/reviewed source0010 with live0009/human invitation validation still pending.
    Code/log/status review precedes normal-hook local commit; exact approved paths/blobs
    only (scope below), no directory staging, /ship push/PR or skipped hooks.

11. **Make it usable locally after source acceptance — reviewed minimal0010 handoff.**
    Adding0010 on disk can already make current0009 readyz503 before any restart;
    record this honestly from execution-time evidence. No readiness caching/masking,
    source rollback or claim current0009 remained healthy during implementation.
    After reviewed source commit, adapt only the existing private P3a1b helper
    preservation contract to0009→0010/new nullable auth columns and any precisely
    reviewed SQLite rebuild. New private0700 root/0600 helper+receipt; preserve all
    old helper/backup/receipts. Separate Sol helper/self-check review and separate
    clone-result review BEFORE actual upgrade, with current full plan/Astra/helper/
    committed runtime-manifest bindings. No new general ops framework or auth config.
    Freshly revalidate exact currently owned listener/parent/wrapper/start/UID/SID/
    executable/cwd/loopback/config-in-memory/DB identity; old PIDs alone authorize
    nothing. Guarded exact-owned graceful stop, no respawn/DB writer, WAL-consistent
    backup, disposable upgrade0010 and restore0009 equality, exact old data and new
    schema/FK/integrity/metadata proof; then single actual db-upgrade/db-check, old
    data proof BEFORE maintenance, normal same-private-config app startup and fresh
    cookie-free smoke/owned ready binding. Settings/env read only inside reviewed
    process, never shown or hashed by agent. Preserve the current workspace/owner,
    auth sessions/keys/activity, private config and test history.
    Forward-only recovery: on failure retain DB/WAL/backups and stopped/unresolved
    state; no automatic restore, downgrade, old-source start or lost-write discard.
    Actual restore needs separate concrete recovery review accounting for new writes.
    A restored0009 equality proof + retained historical source-bound0009 runtime
    evidence suffices now; do not create an old-runtime startup exercise.
    When ready, offer the user the new owner Invitations/Members pages and arrange
    REAL TWO-ACCOUNT validation then (not while planning): user prefers own Chrome;
    humans keep raw invitation/link/code and Google/account approval themselves.
    Owner creates one benign invite, second verified human previews and explicitly
    accepts, both check membership/role and reload; controlled revoke/access-loss
    only for that test member if humans agree at the concrete test. Human reports
    and optional narrow read-only storage evidence are attributed separately from
    automation, screenshots or HTTP303. No user cookie reading/export, impersonation,
    provider allowlist change or automated real Google approval. If second account
    is unavailable, record HUMAN_PENDING with app/source proof complete; do not
    claim real invitation acceptance or silently waive admission. Preserve existing
    test workspace; do not remove its owner or use real data for destructive races.

12. **Reviewed progress/log closeout and postcommit binding.**
    Execution artifacts stay private; project logs are
    `agent-logs/{planner,plan-reviewer,coder,verifier,reviewer}-collective-p3a2.md`
    (explicit role models/skills, chronological failed and passed results, graph stale).
    Delegate updates to the three current status sections named in10 with actual
    source commit, exact live0010/backup/readiness and real two-account outcome
    (PASS/PENDING/FAILED), remaining agent/task/domain MCP/A2A work. Separate Sol
    status/path/blob APPROVE precedes final normal-hook docs/log local commit.
    First source commit allowlist: ONLY source/test paths named in tasks2–10 plus
    this plan, five P3a2 logs and three status docs. `errors.py` is read-only reuse
    (InviteInvalid exists); db.py, events writer, tokens, contract files, dependency
    pins, CI and protected AgentBoard are unchanged. Final docs-only commit allowlist:
    those five P3a2 logs, this plan only if separately re-approved, and three status
    docs; no source/helper/private evidence/DB/graph/old5/settings. Review actual
    touched paths and exact blobs, no guessed/unbounded staging.
    External receipt holds resulting commit hashes, approved source manifest and
    docs-only descendant transition. Fresh source/config/owned-runtime/schema/readyz
    verification binds final HEAD without weakening old guards or restarting merely
    for documentation; independent Sol checks postcommit receipt. No self-referential
    tracked SHA. If human pending, completion says so; don't relabel source/local
    ops acceptance as two-human/MVP completion. P1 CLOSED/P2 IN PROGRESS/MVP NOT READY.
    Next separate plan/review is explicit agent registration/workspace scopes and
    credentials-to-permissions binding, then tasks in original dependency order.

## Proof map, failure handling and review disposition

```text
Astra full-plan approval -> minimal schema/services + fresh operation boundary
  -> mounted owner invite/member console + secret-free browser continuation
  -> preview (no membership) -> explicit cookie+CSRF human Accept
       -> actor User/W/Invite locks -> history/cap/expiry recheck -> guarded UPDATE
       -> Member+Redemption+Audit -> commit_with_events (tail lock last)
       invalid/expired/locked/CSRF/foreign -> no domain writes; safe error/audit
  transfer -> actor session -> sorted actor+recipient Users -> W/quota count -> fresh
       enabled/admitted recipient+same active Member -> owner FK update (no new wait)
  Leave(expected_member_id=M1) -> exact own row only; never newer M2
  -> both-store security/race/full gates + installed synthetic browser [integration/E2E]
  -> independent Sol acceptance -> source/status local commit
  -> reviewed backup/clone/restore + local0010 migration/owned restart
       failure -> preserve storage, report stopped/unresolved; no auto-restore
  -> real two-account own-Chrome test when ready (or explicit HUMAN_PENDING)
  -> reviewed factual docs/log commit -> fresh postcommit binding
```

Architecture: no second principal/auth service; anonymous pending is only browser
selection, never permission. Quality: strict DTOs, central real caller metadata,
small reuse at proven boundaries. Tests protect disclosure, authority, historical
data and atomicity; green synthetic tests do not prove real Google/human acceptance.
Performance: indexed secret lookups, at-most50 member projection, keyset invite list,
bounded body/pending/buckets; no network await under membership locks, one worker
in-memory limits explicitly retained. Workspace and event-tail locks serialize beta
writes; no unmeasured throughput claim. No new eval/benchmark or repeated full suite
without changed inputs/failure. No tests/implementation/live checks run by planner.

Functional `/plan-eng-review` scope/architecture/code-quality/test/performance checks
are planner assessment only; Outside Voice is the REQUIRED separate Astra review,
not yet claimed. Policies explicitly clarified above need that reviewer, not a
speculative user approval prompt. No global dashboard/saved-review/test-plan JSONL.
Graph query from supplied external CWD returned three legacy nodes; source fallback
was necessary. Graph report2026-10-30/built833af335 is stale; no graph writes.

## Corrective addendum — F1–F4 and remaining step9 proof (proposed)

2026-10-31. Preserve the complete approved prefix SHA256
`7f85724af83ccda8ca1022155a609135dbcad4e73631ed783c3bff906373ada9`.
This addendum governs conflicting step5/8/9 details only; no replacement plan.
Current uncommitted core/UI and independent Sol REQUIRES FIXES are checkpoints,
not acceptance. Parent-requested planner `gpt-6.1-sol`; no runtime attestation claim.
Fresh separate Astra full-plan approval precedes all corrective coding.

13. **F1: code-only fixed login return — `auth/login.py::{start_google,
    google_callback}`, `auth/sessions.py::{create_pending,consume_pending}`.**
    Add only keyword `join_return: bool=False` to create_pending. The exact existing
    `?join=1` selector sets it; no arbitrary path/string input. Without a staged
    cookie, persist LoginPending.return_path='/join', join_pending_id=NULL and no
    OAuth context, using ordinary login state/cap/TTL and verified identity/session
    issuance. Never create JoinPending, candidate hash or JoinContinuation for this
    return-only case. consume_pending permits this exact empty join context and
    returns continuation=None; callback uses return_path=='/join' for its clean303,
    not presence of invite proof. A late/unrelated join cookie cannot become a
    selection. With a staged cookie, retain existing handle validation, bound
    JoinContinuation and min(original join expiry, login TTL); invalid supplied
    proof fails, never silently downgrades to code-only. Join mode and OAuth flow
    remain mutually exclusive; ordinary /login and consent behavior unchanged.
    Extend test_join_pages.py's synthetic callback test with NO staged cookie:
    follow rendered /join→login→auth-start302→callback303 /join, verify empty
    selection/fresh CSRF, then code preview and explicit Accept; no member/use/event
    before Accept. Keep existing raw-link, stale OAuth-cookie and expiry cases.

14. **F2: retain the in-flight proof — `auth/sessions.py::cleanup_auth_state`;
    keep consume_pending/issue_session's fresh checks.**
    Under existing admission lock, delete LoginPending when expired OR consumed
    AND NOT bound to an existing unconsumed, unexpired JoinPending. Thus a consumed,
    unexpired link-bound login survives provider exchange/user resolution until
    issuance consumes its JoinPending or ORIGINAL expiry. No TTL extension/new state.
    Keep batch100 and capacity limits; retained rows count toward the existing cap.
    Delete expired/consumed JoinPending only when NO LoginPending still references
    it (bounded batches may leave references). This prevents SET NULL cleanup from
    turning an invalid selected-link flow into F1's return-only context. Once the
    last reference is removed, normal bounded cleanup reclaims the join row.
    Do not remove issue_session's reload/consumed-login/handle/id/admission/expiry
    revalidation or consume_pending's replay rejection. No schema change.
    In test_join_pages.py/test_sessions.py: stage link→create/consume login→run
    ordinary cleanup in another committed fixture transaction during the provider
    await interval→resolve admitted user→issue once. Assert original expiries/hash
    binding, no membership and successful selection; second consume/issuance fails.
    Parameterize cleanup before issuance versus original expiry and after issuance;
    prove ordinary consumed nonjoin cleanup, batch/cap bounds and referenced-row
    protection remain correct. Use existing fixtures/events, no timing sleeps or
    new lifecycle helper. A paused synthetic exchange callback covers the mounted
    interleave; failed/expired proof still cannot issue a selected session.

15. **F3: discoverable ownership target — `api/console_members.py::members_page`.**
    Replace free-text Member ID input with a required labeled select populated
    from already-projected active members except self: value=escaped local id,
    text=escaped label/role. Owner-only control, explicit existing confirmation;
    no candidates means explanatory text/disabled action, not an unusable submit.
    Server transfer eligibility/ordered User locks/quota remain authoritative;
    stale, disabled or departed options still refuse atomically. No User IDs or
    new DTO/profile/lookup endpoint. test_join_pages.py chooses an actual rendered
    option and submits its form/CSRF/confirmation: assert owner_user_id, one active
    owner, old-owner admin, and exactly one transfer Audit/Event. Include escaped
    duplicate labels/nonself choices and empty/stale target; service tests alone
    do not prove this mounted journey. Keyboard/focus proof remains Chromium work.

16. **F4: operation-by-policy mounted coverage — `test_isolation_matrix.py`,
    `test_workspace_api.py`, `test_join_pages.py`; conftest only if shared fixtures
    actually need it.**
    Use real existing own AND foreign workspaces, actors/targets in each, valid
    operation-specific bodies/CSRF/confirmation and current cookie. An unknown UUID
    or malformed body is not a membership-policy case. Cover these policy rows
    using minimal applicable role/state classes, not an unrelated Cartesian product:

    | Actual OPERATIONS names | Required policy cases on mounted callers |
    |---|---|
    | workspace_create | Every admitted actor may provision; role in another workspace is irrelevant; quota refusal atomic. |
    | workspace_list | Only active own memberships in active/archived W; foreign/left/revoked/deleting entries absent. |
    | workspace_get | O/A/M/V own active or archived allowed; existing foreign/left/revoked/deleting404. |
    | invite_create, invite_revoke | O/A allowed on active W; M/V403; foreign/left/revoked/archived404. Revoke target in another real W404; existing own revoke replay no duplicate event. |
    | invite_list | O/A active/archived read allowed; M/V403, foreign/left/revoked/deleting404; no secret retrieval. |
    | member_list | O/A/M/V active/archived read allowed; foreign/left/revoked/deleting404; exact private projections. |
    | member_note | O/A/M/V own active note only; foreign/left/revoked/archived404, no way to edit another member. |
    | member_set_role, member_revoke | Owner manages nonowners, including admins; admin manages only member/viewer targets and cannot grant admin. Acting on self/owner, or admin acting on admin,403; actual foreign targets404. M/V403; left/revoked/foreign/archived404. |
    | workspace_leave | Exact active self M/V/A allowed, owner403; expected row foreign/revoked/unknown404; exact own left-row replay minimal no-op, even after M2 rejoin. Active archived leave404. |
    | workspace_transfer_owner | Only active owner to eligible nonself active same-W member; A/M/V403, foreign/left/revoked/archived404; confirmation/disabled/admission/quota failures leave all state intact. |
    | invite_select, invite_preview | Any admitted human including a nonmember may select a matching raw credential; no membership grant. Empty preview is empty; selected preview requires active invite/W. Terminal candidate staging conveys no preview right; bad/terminal preview is InviteInvalid. |
    | invite_redeem | Any admitted human WITH selected proof+confirmation; new joins/idempotence/old left-or-revoked redemption/new-invite rejoin follow original table. Inactive W/invalid proof refuse; active role never rewritten. |
    | join_cancel | Fresh admitted cookie+CSRF clears only own selection, independent of W role/state; repeat safe. Test mounted POST, not runner only. |
    | join_stage | Anonymous raw-link hash staging is the explicit bounded GET exception; signed-in staging changes only its own selection. No GET joins or bearer-derived human authority. |

    Exercise O/A/M/V and left/revoked/foreign/archive states wherever that row's
    decision depends on them; each mounted HTML/JSON alias gets an actual authority
    case, not AST/registry set equality alone. Existing auth/raw-input tests stay.
    Add genuine fixture-issued API-key AND OAuth access-bearer-only requests to
    EVERY mutation/Accept (no cookie):401 and unchanged domain/selection. Reuse
    issue_api_key and existing synthetic OAuth issuance patterns; independently
    prove each credential valid at its own identity/verifier boundary. A fake JWT
    is not this test; /v1/me is not an OAuth-validation endpoint. join_stage remains
    anonymous even with a bearer, conferring no bearer membership authority.
    Snapshot durable W/member/note/role/owner/invite/use/redemption/Event and session
    selection values on denied requests; permit only specified sanitized refusal
    Audits, never ignore all Audit changes. Assert exact DTO/marker keys and no
    email/global-user/provider/foreign IDs. Add representative mixed failures:
    revoked cookie+bounded malformed body401, valid cookie+bad CSRF403 before
    domain policy, foreign target+valid input404; preserve approved oversize/error
    ordering and Accept rules. Capture ORIGINAL mounted Leave M1 request, join via
    a new invite as M2, replay identical request: M2/use/history unchanged and no
    second leave Audit/Event. Positive transfer and mounted cancel live here too.

17. **Fill only inventoried race/fault gaps — `test_invites.py`, test_members.py.**
    Source inventory: existing invite tests cover final-use/final-slot gather,
    Member/Redemption/Audit/Event flush faults, history/idempotence/brief/scan;
    member tests cover service transfer/revoke/Leave, demotion-event rollback and
    authored PG transfer/create/other-operation/opposing-transfer/disable schedules.
    These remain; PG execution is pending. Existing mounted tests cover link login,
    code accept, once-only201/paging and samples, not F1/F2/F3 or the F4 matrix.
    Extend the existing two-connection race family with revoke-before/after redeem,
    expiry after waiting for W (controlled existing clock, not sleep), committed
    archive/deleting state before the waiting acceptance recheck, and acceptance/
    prior-redemption replay versus Leave/revoke/role/transfer. Use actual service
    mutations where present; fixture-only locked W state update needs no archive
    feature. Assert winner-consistent final state/use/history and no resurrection,
    privilege overwrite or duplicate events in both serialized orders. Extend
    final-use/slot tests with deterministic lock/barrier observation as needed;
    keep two different invites for final-slot coverage.
    Existing flush faults do not cover guarded UPDATE or commit: add guard-zero
    (expiry crosses before UPDATE), guard execution failure and pre-COMMIT failure
    after rows/events flushed. Use test-owned SQLAlchemy session/engine event
    hooks, removed in finally; no production seam or mocked FK/lock. Fresh separate
    readers prove exact rollback of uses/member/redemption/Audit/Event. A failure
    injected AFTER a real successful commit must not be mislabeled rollback proof.
    All storage cases use both existing file-SQLite/real-PG fixtures, independent
    connections and bounded barriers; no sleeps, SQLite-only inference or expected
    deadlock/503 pass. Reuse existing tests instead of duplicating covered branches.

18. **Review and unchanged exit gates.**
    Sequential coder fixes13→14→15, adds owning tests16→17, then independent Sol
    finished-code re-review. Source edits limited to the named existing sessions,
    login and console_members files; tests to the owning already-approved files
    above plus test_login.py if needed. New policy defects need a scoped follow-up,
    not an open authorization to refactor services. No schema/migration/dependency/
    CI/U2/db.py/token/event-writer/AgentBoard change or old-test weakening.
    Full SQLite and real PG zero-skips/deselections with whole-source combined90%,
    wheel, actual installed Chromium, U2 and independent acceptance remain mandatory;
    focused green is not acceptance. SQLite is the current local prototype, while
    production requires PostgreSQL; neither fact authorizes moving the local DB.
    This pass changes only plan/planner log. No runtime/config/DB/process/browser/
    provider/network/staging/Git action; retain app19752/parent19351/exec84404.
    On-disk0010 may make0009 readyz503; no masking or fresh healthy-runtime claim.

## Scoped addendum — exact route inventory and queued graph handoffs (proposed)

2026-10-31, Asia/Kolkata (Asia/Calcutta). Preserve complete approved prefix SHA256
`3220f086a200015e8b299b8545033d1cf241965590125d6d3ccd378a5d3df2f5`.
Sole sequential Sol planner; original explicit route retained, resume cannot choose
a new model, no runtime-attestation claim. Fresh Astra approval required first.

19. **Repair only the stale exact inventory —
    `tests_collective/test_app_edge.py::test_oauth_integration_adds_only_reviewed_public_surface`.**
    Keep its old literal allowlist, inventory recursion, equality and all following
    auth/status/cache assertions. Update the comment and add exactly this literal
    set, independently checked against console_members/join decorators and their
    unconditional mounts in create_app; no actual-route-derived expected oracle,
    broad superset, added feature flag or production fix:

    ```python
    expected |= {
        ("/console/workspaces/{workspace_id}/invites", ("GET",)),
        ("/console/workspaces/{workspace_id}/members", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/invites", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/invites/{invite_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/members/{member_id}/role", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members/{member_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members/me/note", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/leave", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/transfer-owner", ("POST",)),
        ("/join/_forms.js", ("GET",)),
        ("/join", ("GET",)),
        ("/join", ("POST",)),
        ("/join/accept", ("POST",)),
        ("/join/cancel", ("POST",)),
        ("/join/{aci_token}", ("GET",)),
    }
    ```

    _migrated_app still uses synthetic dev settings (including docs); production's
    existing docs-disable policy and auth/MCP mounts remain unchanged. Add only
    this test function to the step9/source-commit path allowlist; no other test
    assertion/function or caller edit is authorized by this amendment. Coder runs
    the owning node, then verifier freshly binds the corrected candidate and runs
    full SQLite, final static/mypy and exact U2; retain failed full/focused receipts.
    The earlier1732pass/1fail/1045PGskip,6977/7410 coverage is failed acceptance
    with passing coverage, not a baseline to relabel green. Real PG zero skips/
    deselections and combined90%, wheel/Chromium and independent acceptance remain.
    `/private/tmp/collective-p3a2-verifier-pxm2xtiv/pg-prepared/run_pg_acceptance.py`
    is incomplete UNREVIEWED/NOT EXECUTABLE. Do not invoke it or patch away guards;
    any future helper requires fresh exact candidate/input/helper bindings, complete
    self-checks, independent Sol source/helper review and inspected invocation.

20. **Dedicated graphify-runner after EACH stable reviewed source/docs phase commit.**
    Parent acknowledged missing the post174 runner; queue the missed refresh into
    the next reviewed source-commit handoff, then another after final docs closeout.
    Only a separate sequential graphify-runner writes project graph outputs. Sole
    future exception to item1's no-children rule: this graph stage delegates semantic
    chunks sequentially as specified below; no children for this plan revision or
    other stages. Runner reads installed Graphify/update runbook; independent Sol reviews results before
    a normal-hook graph-only commit. No update/detect/extraction now; no toolkit,
    AGENTS, .graphifyignore/.gitignore or arbitrary source/config change is authorized.

    - **Safe input boundary:** use a fresh0700
      `/private/tmp/collective-p3a2-graph-<unique>/` with `snapshot/`, `runner.md`,
      `review.md`, `inputs.json`, `receipt.json`; files0600 where applicable. Build
      an exact public-input list from the stable commit's tree metadata BEFORE
      fetching any blob content. Materialize ONLY approved regular public blobs
      at original repo-relative paths, no symlinks, worktree copy, .git or live scan.
      Reject forbidden basenames CLAUDE.md/PROJECTCLAUDE.md, AGENTS.md per existing
      graph ignore, private tool/config/env/credential/DB/WAL/backup/output paths,
      and all untracked/unrelated files. Explicitly exclude old5:
      `agent-logs/{coder,planner}-figma-agents-collective.md`,
      `agent-logs/plan-reviewer-figma-agents-collective{,-r2}.md`,
      `docs/collective/PLAN_figma_wireframes.md`; no content inspection/indexing.
      Only hash-only preservation checks against their prior receipt are permitted.
      Do not bulk git-archive/show a tree before filtering or treat tracked as
      sufficient evidence of public safety. No real .env/settings/config/DB blob
      may be read even if tracked. Bind selected path/blob IDs+hashes and exclusions
      to the exact source commit. Public source config.py is code, not runtime config.

    - **Incremental, not AST replacement:** preserve existing graph/manifest and
      eligible caches in the private stage, after checking source-path metadata
      against the safe public list. Baseline unsafe/unknown sources require a
      bounded reviewed exclusion resolution, not silent pruning or reading them.
      Select cache entries by hashes of approved public inputs/provenance only;
      never bulk-open opaque cache entries from unknown/private sources.
      Existing committed public corpus must not disappear because of snapshot root
      or ignore changes. Installed detect_incremental has no input-list parameter;
      snapshot is therefore the positive read boundary. Run it ONLY there with
      explicit manifest path, root/cache_root=snapshot, follow_symlinks=False,
      google_workspace=False and explicit exclusions winning over ignore rules.
      Use gitignore=False for already-reviewed committed-public selection, retaining
      .graphifyignore and safety exclusions; no parent-directory ignore drift.
      For changed code, call installed extract with root=snapshot AND
      cache_root=snapshot, plus resolution_context_nodes/resolution_context_edges.
      Build these read-only lists from validated baseline AST-tier contributions
      (_is_ast_tier), intersecting approved public inputs with incremental
      unchanged_files; normalize identities against snapshot and exclude every
      changed/deleted/excluded/unknown source. Retain canonical IDs and the installed
      CLI's bounded resolver fields: id/label/source_file/file_type/type, callable,
      class and language markers and its allowlisted resolver metadata. Edges are
      AST-tier contains/method/inherits from that same unchanged set, with valid
      context endpoints and the CLI's bounded inheritance metadata. Invalid source,
      metadata, endpoint or baseline stops the handoff; no catch-and-empty fallback.
      Context is resolution-only, not fresh extraction or a replacement contribution.
      Before publication verify representative changed-caller→unchanged-callee calls
      against the approved source and staged graph, including applicable member or
      callback resolution; node counts/label hits alone do not prove retention.

      Reuse prompt-fingerprinted check_semantic_cache/save_semantic_cache for changed
      noncode, with root/cache_root=snapshot and the same installed prompt_file
      `/Users/shaleen/.agents/skills/graphify/references/extraction-spec.md`.
      Delegate ONLY uncached approved snapshot files in directory-grouped chunks
      of20–25 (one image per chunk), one explicit model:gpt-6-luna agent at a time.
      Give each the installed extraction-spec verbatim with its substitutions,
      absolute safe snapshot FILE_LIST and private absolute CHUNK_PATH under
      `/private/tmp/collective-p3a2-graph-<unique>/chunks/chunk-NN.json` (0600),
      plus the graphify/safety restrictions. Collect structured nodes/edges/
      hyperedges, validate schema/source coverage/IDs, and record actual returned
      usage and requested model in receipt.json; placeholder0 is not measurement,
      missing usage becomes nullable unknown under the adapter below. Wait, collect
      and close each agent BEFORE dispatching the next; runner alone caches/merges/
      publishes. No inline one-by-one extraction; unavailable delegation/model
      selection leaves semantic publication pending and is reported. No provider/
      key lookup/calls, paid service, install or fallback extraction framework.
      Unchanged contributions/cache remain; failed semantic chunks stay unstamped
      and block publication. Merge via build_merge(root=snapshot, original directed
      flag, ast_sources set to actual AST extracted_sources, retaining chunk-level
      extracted_sources including successfully extracted empty code files,
      dedup_llm_backend=None); prune ONLY proven approved deletions,
      retain semantic/hyperedge layers and canonical relative identities. Use
      save_manifest with full scan_corpus and cleared failed semantic stamps.

    - **Proof and accounting before publication:** stage graph/report/manifest/HTML,
      check nonempty parseable baseline/result, exact input coverage and unchanged
      source identities, directed edges, endpoints/duplicates/hyperedges and graph
      diagnostics. No force/shrink/oversize fail-open overwrite; unexplained losses
      or failed semantic work stop publication. Export with built_at_commit=source
      commit and force=False; stamp report/input binding to that same commit and
      digest, never claim snapshot path or graph-only child is re-extracted source.
      Use a small private runner-only in-memory accounting_adapter (no new helper
      file/toolkit modification). Preserve all19 legacy cost.json runs, their exact
      values, incomplete-subtotal fields/flags and disclosure; existing numeric
      totals remain recorded INCOMPLETE historical subtotals, not complete costs.
      Append one run with measured structural counts separately, semantic input/
      output counts null where host usage is unavailable, status unknown (or partial
      with observed usage separately), totals_incomplete=true/totals_complete=false.
      Never add nulls to numeric totals or execute stock Step9 accumulation/formatting
      on them; retain legacy subtotals rather than imply unknown work costs0.
      Generate report.generate's text IN MEMORY with supported numeric structural
      token_cost inputs only. Assert exactly ONE full line equals the installed
      `- Token cost: {input:,} input · {output:,} output` rendering for those inputs,
      then replace it with structural input/output counts plus explicit
      `semantic UNKNOWN; total incomplete` when any semantic usage is missing
      (otherwise report measured semantic counts and still-incomplete historical
      totals). Fail closed on zero/multiple matches or format drift. Only publish
      the replaced text; never write an intermediate fabricated-total report.
      Before publication perform a bounded adapter self-check/readback using the
      copied legacy ledger and an unknown-usage sample: all19 history entries and
      disclosures unchanged, new JSON null/status and incomplete flags preserved,
      no null arithmetic, and exactly one honest final Token cost line. This checks
      serialization/formatting only, no extraction/provider call or new test suite.
      Smoke-query known labels (create_pending, members_page and the owning
      public-surface test) in a private staged query
      copy; verify useful source locations and graph/report/manifest recency. Never
      publish its query stamp or overwrite existing dirty cache/last_query_stamp.

    - **Exact publication/commit boundary:** runner may update only
      `graphify-out/{graph.json,GRAPH_REPORT.md,graph.html,manifest.json,cost.json,
      .graphify_analysis.json,.graphify_labels.json,.graphify_labels.json.sig,
      .graphify_root}` and new `graphify-out/checkpoint-p3a2-source-audit.json`;
      reusable generated cache entries only under `graphify-out/cache/ast/`,
      `graphify-out/cache/semantic/` and `graphify-out/cache/stat-index.json`.
      Record EACH concrete cache file
      in the review allowlist, not a directory-wide staging command; no wholesale
      cache deletion/mirroring. Preserve interpreter pointer, learning/checkpoint
      history, old5 WIP and dirty query stamp. Runtime path metadata must remain
      canonical, not private snapshot paths. Keep temporary/intermediate/private
      runner/reviewer receipts outside the indexed corpus; no new indexed logs
      that recursively demand another refresh. Independent Sol checks input/output
      hashes, cost/diagnostics/queries, exact allowed blobs and preservation before
      committing only changed tracked graph outputs (plus explicitly approved new
      audit output). Do not auto-add previously untracked caches/outputs. If none
      changed, record no graph commit; no broad staging/hooks bypass/push/PR.

    - **Phase and runtime binding:** record source commit, input-list digest and
      resulting graph-only commit in private receipts. A graph-only commit changes
      no indexed public inputs: compare that digest and do NOT refresh recursively.
      Any subsequent reviewed source/docs commit, including final closeout, queues
      a fresh runner on its new stable inputs. Existing frozen app/source/config
      guards may admit ONLY individually reviewed exact graph-only descendants,
      matching parent, explicit graph path/blob allowlist and unchanged runtime
      manifest; no generic descendant/HEAD bypass or restart merely for graph/docs.
      Future native ownership checks use numeric start identity or proven fixed
      TZ/locale equivalence (SG versus Asia/Calcutta), never discard the start guard.
      Current app19752/parent19351/exec84404 is untouched/unprobed; no healthy-runtime
      assertion. Original PG/wheel/browser/live/two-human gates and forward-only
      recovery rules stay mandatory; graph freshness cannot substitute for them.


## Execution steering amendment — items10–12 (2026-11-01)

Execution of existing private manual handoff plan item9, full SHA256
`87e3006c547bbb699451362be1f1d98d9a930bf6134f8bd94acd1dc80b891065`,
separately Astra APPROVED (REVIEW.json SHA256
`f9a209f517124eb231a63d0f9fb95c73d467070e0d2c7fe5fdf10aa55ab8aa58`).
This factual amendment records the user's steering; earlier plan/review/failure
checkpoints remain chronological evidence. Product policy and item20 are unchanged.

10. **Own-Chrome manual acceptance replaces the automated-browser requirement.**
    The synthetic browser harness is STOPPED by user choice. The user's “All checks
    passed” report covers a new workspace, one-use member invitation, second-account
    acceptance, membership after reload and revocation. Attribute user-reported
    manual PASS only. Code entry exists at /join; invitation links skip typing.
    Separate code entry, no-JavaScript, lost-response, leave/transfer and preview-only
    nonjoining were not separately reported as manually tested. No automated-browser,
    screenshot or fresh storage proof is inferred. Actual P3a2 installed-wheel/resource
    proof remains WHEEL_PENDING; manual acceptance does not supply it. Retained
    SQLite/PG/static/U2 evidence is not rerun for this documentation closeout.

11. **The reviewed uncommitted candidate runs before its source commit.**
    This supersedes item11's commit-first ordering. The reviewed actual0009→0010
    backup/clone/restore and premaintenance preservation, single upgrade/db-check,
    same-private-config restart and anonymous smoke passed. Parent records separate
    independent Nietzsche approval of the actual result. Receipt:
    /private/tmp/collective-p3a2-stopfix-_w_h3oeu/receipt.json, with
    ACTUAL_MIGRATION_PASS/FRESH_RUNTIME_PASS/OWNED_READY. Accepted app93347/parent92545
    remains retained in session48509: never stop it for docs. Old workspace/owner/
    auth/keys/activity/backups and earlier failed receipts remain retained. Exact
    ownership, separate helper/clone-result review and forward-only recovery were
    not waived. This docs pass performs no fresh runtime revalidation.

12. **Factual progress/log closeout precedes exact review and local commit.**
    Only the three current status regions, this amendment and five existing P3a2
    logs are updated under private item9. Independent exact path/blob review still
    precedes a normal-hook local source/status commit; no staging/commit occurs here.
    The proposed first commit is exactly the approved35 source/test paths plus these
    nine public docs/log paths. Exclude private evidence, graph, old5 and unrelated
    files. Item20's dedicated reviewed graph phase still follows each stable
    source/docs phase commit, with exact external postcommit binding. Graph stale;
    no graph write or postcommit pass is claimed. P1 CLOSED / P2 IN PROGRESS / MVP
    NOT READY. Agent registration/scopes, tasks/review/domain MCP and A2A remain
    pending; public HTTPS/native compatibility and logout redirect stay deferred.
