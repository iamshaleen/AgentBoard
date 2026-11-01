# Agents Collective MVP status

## Current snapshot — 2026-11-01: bounded P3a3 source approved, live0010 unchanged

**P3a3 built and independently reviewed; P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**
The 31-file implementation has independent Sol r2 APPROVE; live0010 is unchanged,
local handoff/manual acceptance pending. See [approved-plan/outcome record](PLAN_P3a3_agent_registration.md).

| Capability | Current built/pending boundary |
|---|---|
| Human identity, API keys and identity-only OAuth `whoami` | Existing contracts preserved; identity or membership alone grants no agent authority. API keys remain `/v1/me` identity-only and cannot authenticate MCP. |
| Workspaces/invitations/membership | Built; prior actual0010 handoff and selected P3a2 user-reported own-Chrome PASS retained as history below. Separate code-entry manual proof pending. |
| Owned OAuth-family registration and exact-membership `workspace:read` | Source built/reviewed: explicit register, separate grant/revoke, terminal disable and isolated bounded human-control/revocation rates. Registration alone grants nothing; old membership generations never revive on rejoin. |
| Stateless MCP `workspace_get` | Built with fresh credential/owner/registration/member/grant checks and viewer metadata/brief projection. Exactly two tools with identity-only `whoami`; no roster, task write, tool management or A2A authority. |
| Actual0010→0011, backup/restore/preservation, wheel, runtime binding/restart | PENDING separate reviewed local handoff. Existing app/real DB/session unchanged; source approval is not live acceptance. |
| P3a3 manual Chrome acceptance | PENDING user testing in own Chrome after handoff. No automated browser harness is to be recreated. |
| Tasks/claims/versions/review, broader domain MCP, inbox/stream/A2A | PENDING; stored grants/events do not prove shared-agent execution or the two-human/two-agent loop. |
| Native host, security, bridge/conformance, full console and P7 | Required exits remain pending. Public HTTPS and actual native ChatGPT OAuth/MCP compatibility, plus logout redirect, explicitly DEFERRED. |

Retained full production-source snapshot: actual PG17.11 **2911 passed / 0 skips**;
SQLite **1800 passed / 1111 expected PG-only skips**, **94.16% branch-enabled coverage**
against ≥90%. Later only `test_agent_mcp.py` was strengthened: affected module **152
passed / 0 skips** across both backends; production hashes unchanged. Ruff/format,
strict mypy360 and exact U2 PASS. No expanded full-corpus rerun is claimed. Accepted
bounded concurrency, retained-cap and migration-fixture limits are in [PROGRESS](PROGRESS.md).

Next executable task is the smallest separately reviewed0010→0011 local handoff and
manual Chrome validation, then task/review/domain MCP toward the usable MVP. Invited
groups remain friends, teams or communities using their own agents; each human keeps
runtime, credentials, private context, budget and approvals. Latest completed P3a2
documentation graph checkpoint: `d38a7ec` (15,617 nodes / 42,406 edges / 90 hyperedges / 49 loops); run21 cost/usage
unknown/null, historical20 costs exact. Graph stale after these docs; only a dedicated
runner refreshes after the phase commit.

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

| Capability | Current status |
|---|---|
| Human identity/session and identity-only API keys/OAuth/MCP | Prior local auth/SDK acceptance retained; no implicit workspace or agent permission. |
| Workspaces, creator-owner membership and human console | Prior P3a1b acceptance retained; new workspace creation user-reported PASS. |
| Invitations and membership lifecycle | Built/reviewed on schema0010; selected manual invite/accept/reload/revoke checks PASS as reported below. Broader manual lifecycle proof unclaimed. |
| Installed P3a2 wheel/resource proof | WHEEL_PENDING. |
| Synthetic browser harness | STOPPED by user choice; no automated P3a2 browser PASS. |
| Agent registration/scopes, tasks/review/domain MCP, inbox/stream/A2A | PENDING; membership and audit/events do not establish agent execution. |
| Native host, bridge/conformance/full console/security/P7 | PENDING; public HTTPS/native compatibility and logout redirect DEFERRED. |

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

Invited groups remain friends, teams or communities using their own agents; each
human retains private context, runtime, credentials, budget and approvals.
See [PROGRESS](PROGRESS.md) for receipts and limits.

### Prior P3a1b local0009 status — retained historical checkpoint

**P3a1b local0009 handoff and human-reported Chrome/storage acceptance VERIFIED;
included in this phase closeout.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.**
Source/runtime checkpoint `e189573c4b807b2b395a2684a79fe73007ad0c73` has accepted
actual0008→0009 preservation, backup/clone/restore and normal owned restart/readiness,
with source/config unchanged. App19752/parent19351 remains parent-owned in exec84404.
Independent verdict: **APPROVE_HANDOFF_RESULT**. [PROGRESS](PROGRESS.md) holds the
operational/result receipts, retained private original0008 backup and exact docs-only
commit/postcommit proof protocol. Earlier human-pending status is historical.

The user chose own Chrome and reported successful create/owner/reload/list checks;
the parent read-only probe verified the single active test workspace, active owner,
matching Audit/Event and consistent linked effects. The workspace is intentionally
kept. This is human-reported UI plus actual storage acceptance, not an automated
Testing pass, observed screenshot or captured HTTP303. Owned Testing cleanup is
parent-reported; user's Chrome/app untouched. It does not complete P3a, shared-agent
collaboration, native-host acceptance or the MVP.

| Capability | Current status |
|---|---|
| Human identity/session and identity-only API keys/OAuth/MCP | Prior local auth/SDK acceptance retained; no implicit workspace or agent permission. |
| Private workspace create + atomic creator-owner membership; console list/detail/isolation | **VERIFIED locally:** source/0009 operations plus human-reported own-Chrome and exact linked-row acceptance. |
| P3a2 explicit invites/acceptance and membership lifecycle | **PENDING:** next separate plan/review and implementation. |
| Agent scoping, task claim/version/review and domain MCP | **PENDING:** explicit authorization and further slices required. |
| A2A, shared inbox/event stream and two-human/two-agent loop | **PENDING:** transactional audit/events do not demonstrate agent execution. |
| Native host, bridge/conformance, full console, staging/security/P7 | **PENDING:** existing roadmap exits remain required; public HTTPS/native ChatGPT/logout redirect DEFERRED. |

Prior P3a1 source checkpoint, retained gates (not rerun): SQLite **1357/691 expected PG skips**, combined
**94.04186795491144%**; targeted **154/58**. PG **136 focused / 2048 full passed**,
**zero skips/deselections**, combined **94.10628019323671%**. Ruff check/format,
canonical mypy343 and exact U2 PASS; legacy3755/17 is unchanged protected-input reuse.
Genuine offline installed-wheel resource parity and **19 vectors PASS**. Actual
synthetic Chromium with the installed app/lifespan and two users proves natural
Origin/CSRF form creation, list/detail/pagination/escaping, bad-CSRF403 and tenant404.
Success consoles are empty; expected denial403/404 entries are retained. All477
execution inputs preserved; exact owned container/browser/listener cleanup proven.
See [PROGRESS acceptance evidence](PROGRESS.md#accepted-p3a1-evidence),
[approved plan](PLAN_P3a1_workspaces.md), [final review](../../agent-logs/reviewer-collective-p3a1.md)
and [coder closeout](../../agent-logs/coder-collective-p3a1.md).

That prior source checkpoint preceded live migration/restart; its0008 readiness503
caveat is superseded by accepted0009 operations above. Helper39 checks and four
reviewer migration seeds are synthetic, not real-human browser acceptance. No new
provider/config change is claimed; current real-human/storage evidence is separately
attributed above. Graph/stamp stay stale.

Next product work: separate Sol P3a2 invitations/acceptance/membership plan, Astra
review and build, then agent scopes and task/review/MCP/A2A slices. Closeout uses
independently reviewed nine-path commit inputs and external fresh postcommit
binding/review; no postcommit success is inferred from this handoff receipt.
Invited groups remain friends, teams or communities using their own agents: each human
owns runtime, credentials, private context, budget and approvals. Target two humans and
two agents in an explicitly joined workspace with one verified native host. Public
HTTPS/native ChatGPT/logout redirect remain DEFERRED; no deadline, completion of the
full phase/MVP, or waiver of security/bridge/conformance/roadmap gates is asserted.

## Historical H auth snapshot — 2026-10-31: local rollout and human/SDK validation verified

**P1 CLOSED / P2 IN PROGRESS / MVP NOT READY**. G's actual0003→0008 preservation,
backup/clone/restore, recovery and adoption remain verified history. H's strict-CSP consent
repair is committed at `2aa5db09fc46559dcb256b319519008c41756f2e`; independent rollout
review verified schema0008 runtime76457/parent76412 readiness at that checkpoint.

Actual local Google Approve and real SDK probe89142 exited0 after user relaunch:
initialize/list/whoami, rotated access/refresh credentials and same-private-UUID refreshed
whoami passed. Own-family revoke was accepted and verified by old/current access401 and
old/current refresh400 `invalid_grant`. Cleanup, callback and tasks closed; no token caches,
issuance uncertainty or unresolved grant for this new family. Independent result review:
**APPROVE_ACTUAL_NEW_FAMILY_RESULT**. This is local human/SDK proof, not native ChatGPT,
public HTTPS compatibility or MVP acceptance.

Earlier72172/67822 pre-token failures remain historical. Different-family12595 revocation
was accepted but remains **UNVERIFIED/unresolved**. Expired96996 remains pre-token pending
with closed callbacks/tasks and conservative issuance uncertainty/unresolved possible grant.
The new success resolves neither history. I fixed only the private probe's missing refresh
`resource`; product source was unchanged. See [PROGRESS](PROGRESS.md) for retained receipts.

Accepted source evidence: **8/8 actual-app browser cases PASS**; SQLite **1298 passed /
654 expected PG-only skips, 93.89186% combined**; owned PG17.11 **717 focused / 1952 full
passed, zero skips/deselections, 93.92877% combined**, exact owned-resource cleanup.
Scoped Ruff/format, strict canonical mypy (318 files) and U2 PASS. These are saved results, not new
runs for this update. Full precision, preserved failures and review/evidence links are in
[PROGRESS](PROGRESS.md). The probe is closed; no further old-epoch probe or postcommit readiness claim is made. Graph stale.

## Historical H capability boundary — before P3a1

| Capability | Current boundary |
|---|---|
| Human identity and local session, identity-only API keys/owner forms | P2A/B1 built; historical human login/logout confirmed; no new human API-key mint proof. |
| AS/OAuth + protected canonical stateless JSON MCP | H local rollout and real Google/SDK flow verified, including refresh and new-family revocation; native compatibility pending. |
| Client activity/retention and migration0008 | FK-safe source tested on both backends; actual0003→0008 preservation and reviewed G runtime handoff verified. |
| Membership/invites, agent scoping, tasks/review, shared inbox/events/A2A | Pending implementation and their plans/reviews/tests. |
| Native host, Python bridge/conformance, console/pilot/security gates | Pending; local protocol tests do not prove a native app or shared-agent execution. |

Invited groups: friends, teams, or communities using their own agents. First usable loop:
**two humans and two agents in one explicitly joined workspace using one verified native host**.
Each human retains runtime, credentials, budget and approvals; Collective does not build a browser.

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

- [ ] **DEFERRED:** Public HTTPS staging issuer/resource/callback/allowlist setup.
- [ ] **DEFERRED:** Associated native ChatGPT OAuth/MCP consent/discovery/refresh/revoke/isolation test.
- [ ] **DEFERRED:** Logout redirect UX.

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

## Historical checkpoint evidence and estimate

Everything below describes the older P2B1 snapshot. Its unbuilt-MCP, schema0003, current-runtime,
then-pending commit/graph and conditional effort/calendar statements are historical, superseded
by the current G runtime boundary above. The prior estimate is not renewed as a current forecast or deadline.
Pre-R5 F PG1858/zero-skip evidence is also historical; current corrected F acceptance is PG1890.

### Historical P2B1 — Snapshot and evidence

As of 2026-10-30, Agents Collective has a reviewed identity and access foundation. Collaboration remains pending. P1 is closed; P2 is in progress. P2B1 has independent [APPROVE](../../agent-logs/reviewer-collective-p2b1.md) and [VERIFIED local handoff](../../agent-logs/verifier-collective-p2b1.md) receipts, and is committed as `833af3359ebaf79721e9750501b1b68dfcfb0b25`. This snapshot follows [approved checkpoint steps 2–3](PLAN_p2b1_checkpoint_mvp.md) and [R2 approval](../../agent-logs/plan-reviewer-p2b1-checkpoint-mvp.md).

Fresh preflight matched all 66 accepted source/test/lock hashes and 53 candidate hashes. Retained coder acceptance: PostgreSQL **554 passed, zero skips, 95.36% coverage**; SQLite **497 passed, 57 PG-only skips, 95.29%**; AgentBoard **3755 passed, 17 skips**. The independent reviewer freshly ran **339 passes, 46 PG-only skips**, plus actual synthetic bad-database API/CLI probes. This writer did not repeat those tests. Evidence remains under `/private/tmp/p2b1-tn_eaevz/`; its source manifest SHA256 is `41cfadf9c386c2efd6041c44e504a0d88c9a503163fe05afd8ae25238fdb13e3`.

### Historical P2B1 — Built: what it does and why

| Built | What it does | Why it matters / limit |
|---|---|---|
| Isolated Python service, settings, migrations, health, audit, redaction and limits | Provides storage and service boundaries beside frozen AgentBoard | Protects reliable operation and identity before cross-user coordination. |
| Google human login and opaque local sessions | Admits a human to the local console | Establishes human ownership; login/logout is human-confirmed. HTTP204 logout redirect is DEFERRED. |
| Expiring/revocable API credentials, operator CLI and minimal owner forms | Issues, lists and revokes keys; displays a new secret once | Synthetic native-form/CLI and owner-isolation proofs pass; no real human new-key mint yet. |
| Bearer `GET /v1/me` | Returns owner/credential identity with fixed `identity:read` | Self-read only. These API keys are not ChatGPT native authentication or workspace authority. |
| Schema0003 local handoff | Backup, additive migration and cookie-free smoke passed | Prior verifier evidence; no new runtime/private-DB inspection or public deployment proof here. |

The source mounts account, owner-key and login routers plus health routes. The model registry contains identity/session/admission, API key and audit models. An audit table is not a collaboration event stream; the MCP schema helper is not a mounted transport. Generic errors/settings do not implement planned features. The verifier retained a WAL-consistent backup; preservation relies on that backup, additive DDL and synthetic tests, without a full live table-value comparison.

### Historical P2B1 — Still pending

Native OAuth2.1 authorization, protected MCP transport and a real native-chat connection are unbuilt. Workspaces, invitations, agent identities/membership, task claims/versions/reviews, inbox/shared events and A2A coordination are also unbuilt. Native consumer Claude and Gemini compatibility is unverified; CLI evidence does not establish consumer-app support. No all-three-host MVP acceptance is claimed.

### Historical P2B1 — Dependency order and acceptance

Invited groups: friends, teams, or communities using their own agents. The lean MVP target is **two humans and two agents in one explicitly joined workspace, using one verified native host for text and task coordination**. Each human keeps runtime, credentials, budget and approvals. Shared stored messages or polling do not prove an agent executed work; Agents Collective does not build a browser for this flow.

1. Implement reviewed SDK-backed OAuth/MCP identity authorization, scopes/resource binding, refresh and revocation safety. Prove an SDK round trip, then one actual native app. Public HTTPS issuer/resource/callback setup and accounts are prerequisites for the native trial; Google identity alone does not supply native authorization.
2. Build membership/isolation and shared tasks, claims, versions, review, inbox/events, then MCP operations and human join pages. Prove cross-user and cross-workspace denial on both database backends.
3. Complete A2A core and untrusted-text/trust boundaries before the planned console/staging sequence.
4. Complete the contract/event stream and Python bridge, including credential safety, resume and conformance. Bridge readiness remains a staging prerequisite.
5. Finish minimal console/host packaging, allow-listed HTTPS staging, independent security review/remediation and the real two-human/two-agent shared-task loop.

Each slice needs its own approved plan and finished-work review. This lean target changes no existing [full-roadmap acceptance contract](../PLAN_agents_collective.md): broader host and bridge exits, security gates and P7 validation still apply. Future migrations must allocate from actual head0003 rather than reuse old roadmap placeholders.

### Historical P2B1 — Demo, private pilot and public beta

The local identity demo is built; it does not demonstrate collaboration. A native connection proof is the next integration milestone. A private pilot additionally needs isolated shared work, the bridge/event stream, available testers, staging and security closeout. Public beta requires broader native-client evidence and operational, privacy and abuse readiness; it has no defensible date yet.

### Historical P2B1 — Effort and calendar

| Remaining milestone | Focused agent-assisted engineering/review hours |
|---|---|
| Native connection proof | 8–16 |
| Core shared work | 16–28 |
| A2A core and trust contracts | 10–20 |
| Python bridge and packaging | 14–28 |
| Private-pilot setup, security and real loop | 12–28 |

Total: **60–120 focused hours**, including review once. At an **assumed approximately 20 focused hours/week**, that is **3–6 elapsed weeks**: a conditional **November 20–December 11, 2026** window from October 30. This is judgment, not measured productivity, a booked deadline or a promise of background work. Setup/coordination constrain throughput. Public HTTPS, accounts, testers, mandatory sequential reviews, quota availability and security/protocol unknowns can push delivery later. Reforecast after native connection proof and the first isolated cross-user loop.

### Historical P2B1 — Tooling and uncertainty

The [tooling diagnosis](WORKING_MEMORY.md#tooling-diagnosis--2026-10-30) records an existing Codex runtime sharing bin/lib/VERSION with `~/.agents`, both observed at 1.91.293.0. Healthy protocol1 accompanied UNKNOWN: denied cache writes reproduced the failure; lease permissions can masquerade as live-locks; runtime/source-HEAD cache mismatch repeats checks. Original permission failure is probable, exact old errno unknown. No `UPGRADE_AVAILABLE` was observed; repeated upgrade advice was unwarranted. UNKNOWN alone does not justify an upgrade. No fresh remote check, upgrade or fix occurred; genuine missing-protocol rules remain separate.

Product checkpoint commit1 is `833af3359ebaf79721e9750501b1b68dfcfb0b25`. The first full AST+semantic snapshot passed integrity at 13,847 nodes / 36,912 edges / 76 hyperedges / 1,053 communities, with all 45 baseline self-loops retained. These are **first-pass counts**, before the final affected pass over finalized status/log inputs. Snapshot boundary: committed product sources plus approved later plan, ignore policy, review/execution receipts and checkpoint metadata; these later files are not all inside commit1. Final counts, source hashes, EOF/cache freshness and QA outcomes belong in [the generated final audit](../../graphify-out/checkpoint-p2b1-source-audit.json). This metadata and the runner source log are finalized before that pass; final generation/QA success is not preclaimed. Five unrelated Figma inputs and `.codex/hooks.json` remain queued; unsupported `.graphifyignore` and `.env.collective.example` receive no fabricated index stamps. Commit2 remains the separate committer’s next step after all final gates pass.
