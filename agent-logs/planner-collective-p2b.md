# P2B technical planner

2026-10-30 Asia/Singapore. Current status: REVISION 2 READY FOR SEPARATE ASTRA RE-REVIEW;
R1 REQUIRED CHANGES, implementation NOT APPROVED. Earlier research/handoff entries are history.
Dispatch requested `gpt-6.1-sol`; actual runtime model independently UNVERIFIED.
This is the delegated planning role. No second opinion or CLI model dispatch attempted.
Only this log and `docs/collective/PLAN_P2B_auth.md` are authorized repository writes.

Applied gstack `/plan-eng-review` as architecture-planning checklist (not independent approval),
graphify orientation and Supabase skill. `/browse` for public official documentation.
Read AGENTS.md; never accessed forbidden CLAUDE.md, private environment or database content.
gstack startup reports update-check crash/update UNKNOWN and no workflow lease; upgrade advised.
Its routing injection conflicts with the explicit forbidden-file rule and was not followed.

Graph orientation: read completed checkpoint log; source HEAD `127d2f7`, graph 13518 nodes,
36087 edges, 74 hyperedges, 981 communities. Selected actual vocabulary
`auth mcp config login session collective supabase token api key`.
Copied graph.json into `/private/tmp/p2b-plan-qs10n65u/graphify-out` and ran native
`graphify query "auth mcp config login session collective" --budget 1800` and
`graphify query "supabase token api key" --budget 1800` there. Both succeed but contain
AgentBoard noise/truncation; Collective hits correctly locate config/app/auth/session/token helpers.
Verified these hits against named sources. Root graph/cache/stamp untouched.

Incremental findings:
- Installed and locked official `mcp==2.3.0`; manifest range `mcp>=2.3,<3`.
  `fastmcp` and `supabase` distributions absent; PyJWT 2.15.0, httpx 0.27.2 installed.
  Roadmap explicitly identifies official SDK MCPServer as intended "FastMCP".
- Supabase connected search_docs currently says OAuth Server is beta, PKCE/DCR supported,
  custom scopes NOT supported, default access-token audience `authenticated`.
  Custom Access Token Hook can change audience but does not prove resource parameter binding,
  consented custom permissions or safe multi-resource behavior. Direct acceptance is not approved.
- P2A ordinary Supabase/Google tokens and browser cookies must not become MCP credentials.
- P1 closed; P2A real human login/logout confirmed per caller. Latest 376/0 skips/94.71%
  is attributed historical validation, not rerun by planner. Logout redirect explicitly deferred.

No source/config/dependency/test/branch/index/commit/push/PR changes. Existing server/session,
Figma work and graph dirty output preserved. Graph stale after these new planning docs.

## Resumed official evidence

User explicitly requested continuation, preserving checkpoint. No commit/graph rerun.
Connected GitHub confirms latest official Python SDK release v2.3.0; tag source matches installed
BearerAuthBackend and AccessToken resource contract. Protocol revision is separately 2026-07-28,
with 2025 compatibility retained; no dependency/pin change proposed. SDK AuthSettings defaults
validate_token_resource to effectively false with a warning, so integration must opt in explicitly
or pass resource_server_url directly to the official BearerAuthBackend.

Supabase current master DOES parse/validate an authorization-request resource. This corrects any
inference from documentation silence that resource indicators are wholly unsupported. However,
oauthserver/handlers.go blob bd93f7801f0088b6e53fd8ec9190c24ea4f56960 L278-291 omits
Resource from form decoding; L356-358 checks mismatch only when params.Resource is nonempty;
L390-418 does not propagate authorization.Resource to grantParams. Refresh L506-509 passes
refresh token/client ID, no resource. tokens/service.go blob 6cf445cf119011a036cf8e3166329918aa91cceb
L716 sets JWT audience from User.Aud. This is current upstream source evidence, NOT proof of the
project's deployed revision or a complete vulnerability reproduction. No live OAuth issuance.
Current connected docs still explicitly reject custom scopes and default to authenticated audience.
An audience hook is documented but does not establish consented collective scope/resource binding.

Current MCP 2026-07-28 official discovery specification requires at least one actual AS in PRM.
Therefore do not advertise an empty AS list or disabled Supabase AS as working OAuth discovery.
Recommended first batch is provider-independent API-key lifecycle/principal plus REST identity;
public MCP OAuth mounting stays gated. This fits the user's no new agent/workspace domain rule:
existing User is sufficient for self-introspection; no invented agent_id or domain permission.

Official OpenAI auth guide now lives at developers.openai.com/plugins/build/auth (old apps-sdk
URL redirects). Read via /browse, saved public text in scratch. It requires resource propagation,
PKCE S256 discovery; CIMD preferred, DCR and predefined clients supported; ChatGPT cannot present
custom API keys. Active registered client credentials should remain valid. Callback mode depends
on RFC9207 support; copy exact URI from connection management, never hardcode a historical one.
Claude Code official docs confirm DCR/CIMD/pre-registered credentials and fixed-loopback-port option.
Google's official gemini-cli docs confirm discovery/DCR/scopes/token management; consumer Gemini
remains unverified and out of scope. One outdated Claude consumer help URL returned 404; no claim
of consumer compatibility based on Claude Code/API docs. Browser fallback initially failed sandbox
bind EPERM; approved escalation then read public docs successfully. Last additional read was NOT
executed: automatic approval review could not complete because its service hit a usage limit, not
because the action was judged unsafe. No retry/bypass; connected official APIs finish the research.
Changelog.md was read: relevant 2026-10-12 TLS CBC retirement scheduled 2026-11-10; modern verified
TLS remains required. Specific follow-up article was in the unexecuted read, so no new article claim.

Remaining architecture decision for parent: preserve collective scope with a separately approved
SDK-backed local AS provider (explicit custom AS ownership), or choose a maintained external AS;
Supabase-only requires demonstrated resource binding and an explicit custom-scope contract change.
At that checkpoint no option was selected or enabled. First credential batch does not depend on it.

## Parent resolution and final handoff

Parent explicitly resolves the architecture recommendation: keep Supabase for Google identity
only; recommend the original SDK-backed local AS/provider. This is an engineering planning
decision already in authorized scope; no extra human product approval requested. Prior unresolved
choice above is historical and superseded by this direction. Astra approval still required.

Created `docs/collective/PLAN_P2B_auth.md` Revision 1. Steps 1–8 are the recommended first batch:
user-owned API-key lifecycle, 0003 additive migration, operator CLI, bearer-only `/v1/me`,
identity-only permission, rate limits/secrecy and synthetic SQLite/Postgres/U2 acceptance.
No Agent/domain model or MCP endpoint is introduced in that batch. API keys are explicitly not
ChatGPT native auth. Steps 9–13 define the recommended later local SDK AS/MCP architecture and
its own detailed review gate. Actual issuer/resource/scopes/PKCE/refresh/revocation/consent/CIMD,
ChatGPT HTTPS staging and unverified consumer-platform gates are named, not claimed completed.

Parent's concrete runtime requirement is included in step 8: only after tests and independent
finished-work review, recheck actual listener/PID/session ownership, stop only owned server,
consistent SQLite online backup in exclusive 0600 file/0700 directory, upgrade/check 0003,
new owned server and cookie-free smoke. Preserve real users/keys/sessions/private configuration
and deferred logout redirect. No current runtime inspection or alteration was performed.
Progress/memory/setup/architecture/main-plan/coder-reviewer-verifier updates are exact future
implementation responsibilities; P2B1 must not be labeled native OAuth or phase-wide complete.

Final planning checks: read back full plan; correct bucket-prefix caller explicitly named
`security/buckets.py::PROTECTED_KEY_PREFIXES` and distinguish source/test/doc roots. No additional
broad research or paid API. Only the two authorized planning artifacts were written; no source,
tests, configuration, dependencies, runtime, private environment/DB inspection, index, new branch,
commit, push, PR or root graph writes. Graph stale after these documents; do not refresh here.
No product tests executed. Native actual model remains unverified. No independent Astra review
has run in this planner; disposition PENDING. No child delegation interface exposed here, and
no extra CLI/model-selection workaround attempted. Parent owns separate Astra dispatch.

**READY FOR ASTRA REVIEW.** No critical question blocks the proposed first batch. Stop planning
here and await the separate reviewer. Durable findings are recorded in this log only, with no
global memory/skill edits. Browser follow-up automatic approval failure remains disclosed above.

## Revision 2 after separate Astra R1 required changes

Read `agent-logs/plan-reviewer-collective-p2b-r1.md` fully. Parent accepts minimal owner console
management in this hosted credential slice and authorizes pragmatic expiry/retention choices.
Used already-read gstack /plan-eng-review revision workflow: preserve accepted boundaries, record
each remedy, verify named callers, revise the fixed target, return for separate review. No extra
skill-start/state writes, outside-model calls, CLI selector or broad research. Graph orientation
from R1 remains useful; this is known-file caller verification, so no new graph query/write.

Named-source verification only: login_page/logout/native form policy; require_console_user,
CSRF API; configured Supabase verified issuer and resolve_user's canonical allowlist format;
logging redactor/formatter; actual _boundary_probe.py and subprocess environment/negative control;
_login_app and 0001 startup cleanup pattern; bucket regions; DB engine/listeners and status/setup
sections. Source supports the reviewer findings; no private settings/data read.

Repeated a bounded synthetic no-DB logging probe using existing redactor/JsonFormatter and a
synthetic SQLAlchemy StatementError. Boolean results: query_api_key_redacted=false,
query_key_redacted=false, query_token_redacted=false; structured_key_hash_redacted=false,
structured_full_key_redacted=false, sql_parameter_hash_redacted=false. Existing apikey,
access_token and refresh_token query checks=true. Only booleans were printed; no real key/hash,
pepper, DB connection or env file was involved. This establishes work to fix, not passing tests.

| Required finding | Revision 2 mapping |
|---|---|
| 1 | Steps 2–4/6: common service, cookie-only /console/keys forms and /console/api/api-keys list/create/revoke; login link, explicit owner/CSRF/admission/isolation tests. |
| 2 | Steps 1–2/6: nonnull expires_at; 30-day API-key default, 90-day max (not OAuth TTL); 30-day terminal retention; 100 retained rows/user, <=50 owner rows cleaned per successful mutation; indexed bounded admission/list/cleanup; audit survives purge/idempotent no-op revoke. |
| 3 | Steps 2/4–6: demonstrated aliases/full_key/key_hash/pepper, complete credential-route query redaction, safe class-only DB errors and SQL chains; parameter hiding as defense in depth; repr/output/flush/commit/rollback injection tests. |
| 4 | Steps 2/5/6: canonical configured issuer/google/UUID/current allowlist owner predicate; atomic key/audit transactions; exact prefix-conflict-only retries; conditional monotonic last use; verified UUID per-key limiter, no guess-created key buckets and churn tests. |
| 5 | Steps 6–8/acceptance: actual _boundary_probe.py::_check_healthz + _probe_env, mock transport/lifespan and successful synthetic bearer path before module snapshot; 0002 startup/readiness/cleanup; preserved historical migrations; exact focused command and fully qualified doc/log sections. |

Key policy decisions: empty allowlist admits every enabled user with a valid configured Google
identity; all service operations recheck admission. Removed admission blocks new management and
bearer requests; restoring admission does not undo explicit revocation or expiry. List exposes
only <=100 metadata rows; no secret/hash/prefix. Unknown/foreign/repeated/purged revoke is same
successful no-op with no audit/cleanup. Failed/denied mutations roll back cleanup. No scheduler,
scope engine, P4 shell, OAuth, P3 models or additional provider is added. Stored rows within
retention may block issuance at the hard cap even when active slots are free; documented tradeoff.

Service DB boundary wraps commit/rollback and session lookup errors for new management routes;
safe error is raised outside the original except block, without original cause/context. No raw
SQLAlchemy exception reaches generic app traceback logging. hide_parameters alone cannot hide
driver text, so formatter chain handling and service/error-injection acceptance are required.
Existing P2A cookie/CSRF/security policies remain, with a public same-policy cookie-name helper
used by its current callers and new owner page. Logout redirect remains DEFERRED.

All previous runtime safety gates remain: live app/env/DB untouched now; after code tests and
independent finished-work review, confirm actual listener ownership, consistent private backup,
0003 upgrade/check and fresh owned server/smoke. Fully qualified progress/memory/setup/backend
capability/log edits remain future implementation responsibilities. API credentials are not
ChatGPT native auth; SDK-backed local AS remains a future separately reviewed batch.

Only PLAN_P2B_auth.md and this planner log were edited. R1 report unchanged. No source/test/config/
dependency/runtime/index/branch/commit/push/PR or root graph writes; graph stale. No product
tests executed. Original requested Sol dispatch retained; actual model independently unverified.
All five remedies are proposed and ready for the same separate Astra re-review, not self-approved.

Final R2 readback: full revised plan reviewed, including all five mapping rows, source/test callers,
console/expiry/secrecy/race acceptance and unchanged post-review handoff. Clarified explicit AND/
OR grouping for last-used updates and SQLite read serialization; distinguished key self-identity
from cookie owner-management authority. One patch failed context verification without applying
changes; the narrow corrected patch succeeded. No implementation or passing product-test claim.
