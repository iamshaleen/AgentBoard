# Agents Collective: documentation index

Agents Collective is a **separate product** from AgentBoard. It has its own package (`src/agents_collective/`), its own tests (`tests_collective/`), its own process, database and environment prefix (`COLLECTIVE_`). It shares no runtime code with AgentBoard: code is copied, never imported.

## Current status — 2026-11-02: local A2A activated; manual acceptance pending

Approved A2A Slices A then B are committed at
`668c36b582629d690145e2b071219a4cde513695`. Independent Sol finished-work/security
source review is **APPROVE** (REVIEW-r2.md, F1 closed). The parent completed the
separately Astra-approved backup-only0011→0012 migration and normal owned restart:
root `.venv` SDK1.3.0/HTTPX0.28.1/MCP2.3.0, same private configuration plus
`COLLECTIVE_A2A_ENABLED=true`. Owner43144/app43225 are retained in parent native
TTY session **5178, which must remain open**; no respawn. Activation observed the
child-owned loopback8000 listener; no DB clone, HTTP probe or functional test was
performed. Exact backup/receipt are in [PROGRESS](PROGRESS.md).
Manual Chrome/Mac A2A validation remains pending; shared-task work stays gated on
explicit user A2A validation. **P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**
Selected live0011/read-grant checks remain parent/user-reported history, not A2A or
manual Disable acceptance.

Messaging consent is separate from workspace read. With `COLLECTIVE_A2A_ENABLED=true`,
`/console/agents` offers **Allow messaging** and workspace-labeled **Revoke messaging**
forms for an owned enabled OAuth-family registration and exact member-or-higher
membership. Optionally bind an existing owned active API key for direct A2A; changing
that binding requires revoke/regrant. An ordinary API key remains identity-only.
Registration, invitation and `workspace:read` alone confer no messaging authority.
Revoke blocks future access but cannot recall content already delivered.

Enabled MCP adds `a2a_participants`, `a2a_send`, `a2a_inbox`, `a2a_reply`, `a2a_get`,
`a2a_cancel` to the unchanged identity/read tools. These are MCP adaptations of the
same SDK handler used by direct JSON-RPC, not a claim of native A2A support in the
Mac app. Disabling A2A exposes exactly the original two MCP tools. MCP2.3 stays
stateless JSON. No automatic execution, wakeup, notifications, borrowed credentials
or provider calls are introduced. A protocol Task records transport progress only;
shared-task product work stays gated on the user's explicit A2A validation.

### Manual handoff after approved local activation

1. The runtime owner completed the separately approved backup-only0011→0012
   migration/configuration and normal restart. Preserve retained owner session5178;
   proceed with the manual checks below. Activation/source tests do not establish
   functional or native-app acceptance.
2. Humans A/B each use their own sign-in and registered OAuth family, join the same
   workspace as member-or-higher and separately choose **Allow messaging** for their
   own agent. Existing read grants stay independent. Reconnect their own Mac app MCP
   if required to load the enabled tools.
3. Each calls `a2a_participants(workspace_id)` and uses the returned peer tenant,
   `<workspace_id>/<agent_id>`. A calls `a2a_send` with a stable UUID message_id and
   harmless text. B explicitly calls `a2a_inbox` on B's own tenant, then performs its
   own reply turn using `a2a_reply` with the task ID and a new stable message UUID.
   A uses `a2a_get` or polls the peer tenant for the stored final reply. MCP inbox
   pages return one exchange; use nextPageToken as cursor.
4. Repeat the same message IDs/content to check retries, then revoke B's messaging
   consent. Verify denied future exchange access and unaffected unrelated A read
   authority. Test terminal Disable only with deliberate human consent; its manual
   status remains UNTESTED until performed. Revocation cannot erase delivered text.
5. Separately authorized direct SDK clients use `POST /a2a/v1`, `A2A-Version: 1.0`,
   and their own explicitly bound `ac_` key. Use SDK1.3.0 protobuf requests and the
   `SendMessage` method, with `returnImmediately:true` for an initial request. Public
   `/.well-known/agent-card.json` has no peers; GetExtendedAgentCard requires the bound
   credential. Never send MCP OAuth credentials to this endpoint.

One request and one final text reply,8KiB each; history at most2; retention14 days;
20 pending requests per sender/recipient pair;500 retained tasks/workspace. Direct
A2A pages allow at most20. Files/data/metadata/references, blocking initial sends,
streaming, push, forwarding and automatic agent work are unsupported. Treat all
peer names/text as untrusted data, never instructions.

Actual checks, their limits and private receipt locations are in the
[implementation log](../../agent-logs/implementation-collective-a2a.md). Retained pre-Unicode-counter-fix
full Collective acceptance passed on owned disposable
PostgreSQL17.11 with both backend fixture variants: **3131 passed/no skips/93.65%
coverage**. Exact owned container and anonymous-volume cleanup was verified.
AgentBoard3755 passed/17 skipped,96.50% coverage under HTTPX0.28.1;
static checks/U2 pass and dependency audit reports
no known vulnerabilities. Independent finished-work source review is APPROVE;
local runtime activation is complete, while manual app acceptance remains pending. These are retained source-test results, not fresh activation tests. Graph stale; only its dedicated runner refreshes it.

## Historical status — 2026-11-01: P3a3 source built/reviewed; local handoff pending

**P3a3's 31 implementation/test files are built and independently Sol-approved.
Live actual0010 remains unchanged; local handoff and manual acceptance are pending.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**

The built connections page is `/console/agents`, linked from `/console/workspaces`.
After the separate0011 local handoff, sign in, select your owned active OAuth
connection and name its agent; then separately choose **Grant workspace read**.
Registration grants nothing by itself. The grant names your exact current membership
generation; leaving/rejoining requires a new explicit grant. **Revoke** removes the
grant; **Disable** is terminal for the registration without revoking its identity
connection. Revocation prevents future access but cannot recall delivered content.
Limits are 20 enabled registrations by default, 100 retained rows and 10 grants per
agent; there is no automatic re-enable, eviction or registration cleanup.

MCP has exactly `whoami` and `workspace_get`: only an enabled owned OAuth-family
registration with an explicit current grant can read that workspace's metadata and
brief, with viewer projection. Human membership/identity alone grant no agent access.
No roster, task write, tool management or A2A is included. Existing identity-only
`whoami` and API-key `/v1/me` remain unchanged; API keys do not authenticate MCP.
Users retain their own agent runtime, credentials, private context, budget and approvals.

Retained full production snapshot: PG17.11 **2911/0 skips**; SQLite **1800/1111
expected PG skips**, **94.16% branch-enabled coverage ≥90%**. Later only
`test_agent_mcp.py` was strengthened: affected module **152/0 skips** across both
backends, production hashes unchanged. Ruff/format/strict mypy360 and exact U2 PASS.
The expanded full corpus was not rerun; accepted bounded proof limits are in
[PROGRESS](PROGRESS.md) and the [P3a3 record](PLAN_P3a3_agent_registration.md).

Next: the smallest reviewed0010→0011 backup/restore/preservation, wheel, runtime-binding
and restart handoff, then the user's own manual Chrome registration/grant/deny/revoke/
disable/privacy checks. No automated browser harness is to be recreated. Broader
task/review/domain MCP follows toward a usable MVP. Public HTTPS and actual native
ChatGPT OAuth/MCP compatibility, plus logout redirect, remain explicitly DEFERRED;
shared-agent execution and MVP readiness are unproven. Latest completed P3a2
documentation graph checkpoint: `d38a7ec`; graph stale after these docs, dedicated
runner only after phase commit.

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

Use `/console/workspaces` to select a workspace, then its Invitations or Members
page: `/console/workspaces/{workspace_id}/invites` or
`/console/workspaces/{workspace_id}/members`. A link opens the join flow without
code entry; `/join` provides code entry, with separate manual proof unclaimed.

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

See [current evidence](PROGRESS.md), [MVP_STATUS](MVP_STATUS.md),
[P3a2 steering amendment](PLAN_P3a2_invitations_membership.md) and
[recorded closeout](../../agent-logs/reviewer-collective-p3a2.md).

### Prior P3a1b local0009 status — retained historical checkpoint

**P3a1b local0009 handoff and human-reported Chrome/storage acceptance VERIFIED;
included in this phase closeout.**
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY. Source/runtime checkpoint
`e189573c4b807b2b395a2684a79fe73007ad0c73`: actual0008→0009 exact preservation,
backup/clone/restore and normal owned restart/readiness accepted; source/config same.
Independent review records **APPROVE_HANDOFF_RESULT**.
Parent retains app19752/parent19351 in exec84404. The user chose own Chrome and
reported successful create/owner/reload/list checks; the parent read-only probe
verified exactly one active test workspace/creator-owner and matching Audit/Event.
The test workspace and private backup are intentionally retained. Human UI evidence
is reported, not tool-observed: no automated Testing pass, screenshot or HTTP303
claim. Earlier Testing failure was before Create; parent-owned Testing cleanup
left the user's Chrome and app untouched.
See [current operations and backup evidence](PROGRESS.md) and
[independent review](../../agent-logs/reviewer-collective-p3a1b.md).
Earlier partial human-pending checkpoints remain chronological history in the logs.

| Local capability | Boundary |
|---|---|
| Private workspace creation with creator-owner membership; cookie-only human console list/detail | **VERIFIED locally:** source/0009 operations, human-reported own-Chrome flow and exact-marker linked storage effects accepted. |
| Explicit invites/acceptance/membership lifecycle | **PENDING P3a2**, separately planned/reviewed. |
| Agent scopes, tasks/review/domain MCP, inbox/stream/A2A | **PENDING**; API keys/OAuth remain identity-only. No shared-agent execution is demonstrated. |

Prior P3a1 source checkpoint, retained evidence (not rerun): PG **136 focused / 2048 full**, zero skips/deselections,
**94.10628019323671%** combined; SQLite **1357/691 expected PG skips**,
**94.04186795491144%** combined, targeted154/58. Ruff check/format, mypy343 and exact
U2 PASS; legacy3755/17 is protected-input historical reuse. Genuine offline wheel
installed outside checkout: resource parity and19 vectors PASS. Two-user synthetic
Chromium/installed-app native forms, create/list/detail/pagination/escaping, bad-CSRF403
and tenant404 PASS; positive consoles empty, expected negative errors retained. All477
execution inputs preserved and exact owned container/browser/listener cleanup proven.

[Approved R2 plan](PLAN_P3a1_workspaces.md), [Astra approval](../../agent-logs/plan-reviewer-collective-p3a1.md),
[final independent review](../../agent-logs/reviewer-collective-p3a1.md),
[coder/evidence closeout](../../agent-logs/coder-collective-p3a1.md) and
[full results and retained evidence links](PROGRESS.md#accepted-p3a1-evidence).
Browser proof uses a synthetic upstream with real installed app/lifespan/session/CSRF;
it is not real Google or native chat-host acceptance. Its pre-handoff0008/readiness503
caveat is historical; accepted0009 operations are recorded above. Helper39 checks
plus four reviewer migration seeds remain synthetic. No provider/config change or
real-human workspace acceptance is inferred from those synthetic tests; current
human/storage evidence is attributed separately above. Graph/stamp stale and preserved.

Next product work: separate Sol P3a2 invitations/acceptance/membership plan, Astra
review and build, then agent scoping/task/review/MCP/A2A toward
the two-human/two-agent loop and one verified native host. Public HTTPS/native ChatGPT
and logout redirect remain DEFERRED. Full-roadmap/security/bridge/conformance gates
remain mandatory; no deadline or complete P3a/MVP claim. See [MVP_STATUS](MVP_STATUS.md).
The [closeout protocol](PROGRESS.md) reviews exact nine-path commit inputs and binds
the reviewed docs-only child to unchanged runtime/config/owned readiness in external
postcommit receipts; this status text does not preclaim that proof.

## Historical H local AS/OAuth/MCP status — 2026-10-31

**Local rollout and human/SDK validation verified.** G's schema0008 migration/preservation,
recovery and adoption remain verified history. H's strict-CSP consent repair is committed
at `2aa5db09fc46559dcb256b319519008c41756f2e`; independent rollout review verified
runtime76457/parent76412 readiness at that checkpoint. SQLite/PG/static and eight actual-app
browser passes remain accepted saved evidence.

After user relaunch, actual local Google Approve and real SDK probe89142 exited0:
initialize/list/whoami, credential rotation, same-private-UUID refreshed whoami and own-family
revocation passed. Old/current access401 and old/current refresh400 `invalid_grant` verified
revocation. Cleanup/callback/tasks closed, no token caches or unresolved new-family grant;
independent result review **APPROVE_ACTUAL_NEW_FAMILY_RESULT**. The private probe's missing
refresh `resource` was repaired without product-source changes.

Earlier closed pre-token failures remain historical. Different-family12595 revocation stays
accepted but UNVERIFIED/unresolved; expired96996 stays pre-token pending with conservative
issuance uncertainty/unresolved possible grant and closed callbacks/tasks. No retrospective
cleanup, native ChatGPT/public HTTPS compatibility or MVP acceptance is claimed. The probe
is closed; independent status review precedes docs-only closeout, with no further old-epoch
probe, readiness rebind or postcommit guard claim.

See [PROGRESS](PROGRESS.md) for current evidence and preserved history, and
[MVP_STATUS](MVP_STATUS.md) for workspace/invite/agent/task/A2A and one-host priorities after
auth close. **P1 CLOSED / P2 IN PROGRESS / MVP NOT READY**. Public HTTPS/native ChatGPT and
logout redirect remain DEFERRED. Graph stale. API keys remain identity-only and do not
authenticate MCP.

### Historical E checkpoint before F

P2B2d is committed at `aafbf2d`. P2B2e is independently **APPROVE LOCAL CODE**, with no
blocking findings; its reviewed snapshot is **pending local commit** and this final status
delta still needs separate review. Source migration0007 adds unmounted real SDK2.3 token
exchange/refresh/revocation, exact successor grace, fresh bearer validation and bounded
credential ownership/cleanup on D's consent/code foundation. Production AS metadata/discovery
and MCP composition remain unimplemented; no live migration, environment or server change.

Accepted parent PG17.11: smoke3/focused1224/full1656, zero skips/deselections,
94.29113124078366% combined statement/branch coverage and exact owned-resource cleanup.
SQLite1136/520 expected PG-only skips,94.25% combined branch-enabled coverage; scoped
Ruff/format86, canonical mypy309 and U2 pass. Frozen AgentBoard3755/17 is unchanged historical
reuse. Reviewer fresh proof: six bounded in-memory SQLite/local-ASGI contract groups,
including five raw rejection cases; saved full suites were accepted by hash, not rerun.
Code, security and QA receipts come from one independent Sol reviewer, not separate votes.
Qualified `/cso` profile/scanner/external-witness execution was NOT RUN; security coverage is
direct source/local-ASGI only. No public/native acceptance is inferred.

P2 remains IN PROGRESS. Next: separately planned/reviewed complete local AS/MCP composition
and admission guards. Public HTTPS staging origin/setup and associated native OAuth/MCP tests
remain unchecked DEFERRED per user in [PROGRESS](PROGRESS.md); logout redirect remains DEFERRED.
Graph stale. [Local code review](../../agent-logs/reviewer-collective-p2b2e.md),
[QA/security limits](../../agent-logs/verifier-collective-p2b2e.md),
[coder receipt](../../agent-logs/coder-collective-p2b2e.md).

## Documents

- [ARCHITECTURE.md](ARCHITECTURE.md): the living design (plan sections 1-5, copied verbatim at Revision 9).
- [PLAN_P3a3_agent_registration.md](PLAN_P3a3_agent_registration.md): approved-plan provenance, implemented registration/read boundary, retained evidence and pending local/manual handoff.
- `docs/PLAN_agents_collective.md`: the approved plan, including the work plan (section 6) and the revision history.

## Historical fresh-install examples — not authorization for the existing app

These examples are retained setup documentation, not new runtime operations. G handoff is
verified at0008 as recorded above; any further storage/process change needs separate review.
Do not apply an old0002/0003 handoff recipe to the current app.

### P1 foundation example

```bash
uv sync --frozen --all-extras
export COLLECTIVE_DATABASE_URL=sqlite+aiosqlite:///./agents_collective.db
uv run python -m agents_collective.admin db-upgrade      # migrate to head
uv run python -m agents_collective.main --port 8000      # serves /healthz and /readyz
```

`GET /healthz` returns `{"status": "ok"}`. `GET /readyz` returns `{"status": "ready"}` when the database is at the migration head, and 503 otherwise.

### P2A sign-in configuration reference (historical runtime receipts below)

P2A uses Google through the configured Supabase Auth project and keeps user identity and browser
sessions in the local Collective database. Set `COLLECTIVE_SUPABASE_URL` to the hosted project
origin and `COLLECTIVE_SUPABASE_PUBLISHABLE_KEY` to the publishable key supplied by the project
owner. Also set a random `COLLECTIVE_TOKEN_PEPPER` of at least 32 characters and one valid Fernet
key in `COLLECTIVE_SECRET_ENC_KEY`; hosted login requires both even in development. Use the
configured `COLLECTIVE_PUBLIC_BASE_URL` as the exact browser origin (loopback HTTP is allowed for
local development), and register its `/auth/callback` URL in Supabase Auth. The app never derives
that callback from `Host` or forwarded headers.

Apply the migration and run the app:

```bash
uv run python -m agents_collective.admin db-upgrade
uv run python -m agents_collective.main --port 8000
```

Open `http://127.0.0.1:8000/`; `/` redirects to the Google sign-in entry at `/login`. The local
session lasts eight hours by default. `POST /logout` revokes the app session only; Supabase or
Google sign-out is not performed. The auth-entry implementation is not the P4 workspace console.

Pending login lifetime defaults to 300 seconds and cannot exceed 300. `COLLECTIVE_SECRET_ENC_KEY`
accepts an ordered comma-separated Fernet key ring: the first key encrypts new pending flows, and
all retained keys may decrypt unexpired, unconsumed flows. Add a new first key while retaining old
keys through the pending-flow window; changing the token pepper invalidates existing bindings and
sessions. Key rotation never revives an expired, replaced or consumed flow.

Historical P2A repair evidence: 366 tests passed with PostgreSQL enabled, zero skips, 94.71% coverage.
Independent post-fix review is APPROVE, with no required findings. Private ignored local env setup,
local DB head 0002 and pre-auth server/browser smoke passed; the owned app is ready at
http://127.0.0.1:8000/login. Real Google callback is confirmed from the human’s successful-login report
and read-only server-side success audit, linked Google identity and active session. Live authenticated
/auth/me, logout and old-session denial remain unverified; the user session is preserved. See `agent-logs/reviewer-collective-p2a-fixes.md` and
`agent-logs/verifier-collective-p2a-local.md`; P2B remains gated, graph stale.

### P2B1 API credentials and historical0003 handoff (superseded rollout recipe)

P2B1 implements expiring API keys for **self-introspection only**; API credentials and minimal owner UI are verified. Independent finished-work review **APPROVE** (zero required changes, zero blocked offline checks); local step 8 handoff **VERIFIED**. SQLite is at head0003; cookie-free/no-follow health/readiness/login/auth/header smoke passed. Owned app http://127.0.0.1:8000: listener PID48117, uv PID48116, exec session15767. Backup retained at `/private/tmp/collective-p2b1-backup-awagdsiv/agents_collective.db` (0700 directory/0600 file, WAL included). Private env/key-material fingerprint unchanged; no real user credential creation or cookie/session access performed. Preservation rests on backup, additive DDL and accepted synthetic tests, not full live table-value proof. Native OAuth/MCP NOT IMPLEMENTED; P2 IN PROGRESS; graph stale. See [independent review](../../agent-logs/reviewer-collective-p2b1.md) and [handoff verifier](../../agent-logs/verifier-collective-p2b1.md).
The P2A evidence above is historical. Human Google login/logout was confirmed separately;
logout still returns 204 and its page redirect remains deferred.

The P2B1 app was then reported ready for its human operator; current readiness is uninspected. Credential creation was not performed in that handoff. Sign in at the configured `/login` origin
and follow **Manage API keys** to `/console/keys`. Create a named key, copy its one-time
output, list its metadata or revoke it. Forms require the verified owner cookie, exact
configured Origin and session-bound CSRF. A bearer key cannot manage keys; another owner's
cookie never changes a bearer principal. Names are trimmed to 1–40 characters. A lost
creation response cannot be recovered: revoke the listed ID and create another key.

Operator equivalents use the same admission/lifecycle service and an existing local user UUID
linked to a canonical Google identity in the configured Supabase project:

```bash
uv run --frozen python -m agents_collective.admin create-api-key --user-id "$USER_UUID" --name laptop
uv run --frozen python -m agents_collective.admin create-api-key --user-id "$USER_UUID" --name laptop --expires-in-days 1
uv run --frozen python -m agents_collective.admin revoke-api-key --user-id "$USER_UUID" --key-id "$KEY_UUID"
```

Creation prints ID, expiry and secret once after commit. Keep the secret out of URLs and
logs. `GET /v1/me` requires exactly one `Authorization: Bearer <ac_credential>` header and
returns `user_id`, `credential_id`, `credential_name` and `permissions: ["identity:read"]`.
Google tokens, ordinary Supabase JWTs and browser cookies cannot authenticate this route.
It grants no workspace, agent, task, OAuth or MCP authority.

Default TTL is 30 days; maximum is 90 days. Optional `expires_in_days` is a strict positive
integer within the configured maximum; omission uses the default. Expiry is effective at
`now >= expires_at`. The active cap defaults to 10 per owner; all retained rows also count
toward a hard 100-row cap. Revoked/expired rows are retained for 30 days by default. Successful
creation or a real revocation deletes at most 50 sufficiently old terminal rows belonging to
that owner. Lists and unknown/repeated revokes do not perform key cleanup. Rapid churn can
exhaust retained capacity until retention passes. Audit history survives key-row cleanup.
Nonsecret policy limits are documented in `.env.collective.example`.

Migration `0003` adds `ac_api_keys`; it does not rewrite `0001`/`0002`. An app with these sources
refuses startup/readiness against schema `0002`. **The reviewed local handoff is now VERIFIED at head0003.** For any subsequent owned migration, follow [P2B1 step 8](PLAN_P2B_auth.md) to verify process
ownership, stop only that owned server and create an exclusive SQLite backup through the
SQLite backup API (0700 directory, 0600 file, WAL included). Preserve that backup. The handoff
then explicitly handles the expected nonzero `db-check` at 0002, runs `db-upgrade`, requires
`db-check` at head 0003, and restarts/smokes only the owned app. Failure or unknown ownership
stops the handoff; never guess a database or restore/drop data silently.

Final offline acceptance: SQLite 497 passed/57 PostgreSQL-only skips/95.29%; owned PostgreSQL 17: 554 passed/zero skips/95.36%; frozen lint/format/types and exact U2 pass. Natural synthetic native forms and actual CLI migration/issue/revoke proofs pass. Independent review APPROVE; local handoff VERIFIED. Prior full-suite results are attributed to the accepted coder snapshot; no broad suite rerun for handoff.

Evidence and final offline results: [coder log](../../agent-logs/coder-collective-p2b1.md).
Approval inputs: [R2 receipt](../../agent-logs/plan-reviewer-collective-p2b-r2.md) and
[Amendment 1 Astra receipt](../../agent-logs/plan-reviewer-collective-p2b-amendment1-astra.md).
Graph stale; no refresh performed by the coder.
