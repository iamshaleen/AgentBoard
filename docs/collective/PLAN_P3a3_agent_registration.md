# P3a3 — User-owned agent registration and explicit workspace read permissions

## Status and approved-plan provenance — 2026-11-01

**Implementation/test candidate built and independently Sol r2 APPROVED.**
Live actual0010/app/session are unchanged; local handoff and manual acceptance remain pending.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY.

This is the promoted, condensed implementation record of the original numbered plan:
`/private/tmp/collective-agent-registration-plan-079rvcx5/PLAN.md`, SHA256
`ae509ae1af6a3b29825c044d11fe432eb3190dd8a96298dda41e7bce573fce15`.
Separate Astra `REVIEW-r2.md` in that directory records **APPROVE**. The original
private plan remains unchanged; its planning-only/future-code gates describe that
earlier assignment, not current implementation status. Parent records the required
planning/review workflow as satisfied; this record introduces no new design gate.

Finished-work source approval is `/private/tmp/p3a3-review-0vt_aad8/REVIEW-r2.md`
(SHA256 `1c92748e29c79bc99ebf7777eda2e0ceb8fc4bd27118abf4574f6b94316376b5`),
bound by `REVIEWED-MANIFEST-r2.json` to exactly 31 files. R1 mounted cross-user and
R2 selected-tool guard/profile validation are CLOSED; no required source fix remains.
Source approval is distinct from documentation-stage review and live handoff acceptance.
Private paths identify retained local evidence, not portable deployment artifacts.

## Implemented outcome and authority

An admitted human selects an already authenticated owned active OAuth family, names
its Agent, then separately grants `workspace:read` for a workspace against their
exact current Member id. Registration, human membership or identity alone grants
nothing. Family refresh retains binding; reconnect/different family needs a new
registration and fresh grants. Names/client labels do not prove host provenance.

Only `workspace_get` admits the explicit AgentActor capability. Each call freshly
rechecks bearer/owner/family, enabled registration, exact current membership, grant,
role and workspace state in its transaction. Existing workspace output is reused
with effective viewer role: metadata/brief, not roster/tasks/inbox/tool management.
MCP remains stateless JSON and exposes exactly `whoami` plus `workspace_get`.
Identity-only whoami and API-key `/v1/me` contracts are preserved; API keys cannot
authenticate MCP. No API-key agent binding, automatic consent registration, host
inference, re-enable/rebind, auto-eviction or OAuth scope expansion was added.

Grant revoke or terminal disable blocks later admitted reads. Leave/revoke/rejoin
as M2 never revives M1 grants; stale forms cannot change a newer generation's grant.
Already-authorized reads may complete before a concurrent revoke commits, and
delivered content cannot be recalled. Users own runtime, private context, credentials,
budget and approvals; registering does not start or prove an agent turn.

## Numbered plan and actual disposition

1. **Schema/model registration — built/reviewed.**
   `models/agent.py::{Agent,AgentWorkspace}`, exports in `models/__init__.py` and
   forward-only `migrations/versions/0011_agent_registration.py` add only the two
   authority tables/indexes. Agent binds a unique nullable OAuth family; grants bind
   exact Member id and constrained `workspace:read`. No existing credential gets
   automatic rows/authority; no old-table rewrite/backfill. Dedicated migration
   tests and head/drift callers were updated; real0010 upgrade remains pending.

2. **Single registration/grant service — built/reviewed.**
   `services/agent_service.py::{list_connections,list_for_user,register,disable,
   grant_workspace,revoke_workspace,get_workspace}` owns the bounded policy.
   Names are normalized/scanned; only owned active families can register. Default20
   enabled/owner,100 retained registrations and10 grants/agent; stale grants count
   until removed. No-op retries avoid duplicate domain audit/events. Grant/revoke
   use ids-only events through the sole `commit_with_events` writer; registration/
   disable use transactional audit. `errors.py::AgentNotFound` preserves opaque404.

3. **Trusted actors and transactions — built/reviewed.**
   `auth/oauth_tokens.py::{load_access_in_transaction,active_family_in_transaction}`
   reuses the credential validator; `auth/principal.py::principal_from_access_token`
   locks owner and reloads the authenticated raw bearer. `services/authz.py` fences
   generic membership/visibility to HumanActor and adds exact agent-grant checking;
   `workspace_service.py::get` alone opts into it with viewer projection. Reads/grants/
   revokes use User→Workspace→Agent/grant; registration User→family→Agent; disable
   User→Agent. No authority cache or transaction-spanning network/sleep was added.

4. **Cookie-only forms and operation metadata — built/reviewed.**
   `api/console_agents.py` supplies `/console/agents`, owned connection/agent lists,
   register/disable and workspace grant/revoke routes. `api/{schemas,operations}.py`
   provides strict inputs, fresh cookie/admission/Origin/body-CSRF and exact
   `expected_member_id`. `console_workspaces.py` links Agents; `app.py` mounts routes.
   Escaped native forms include independent connection/agent paging and stale-grant
   removal without hidden workspace names. No new frontend or browser harness.

5. **Credential-bound MCP and rate isolation — built/reviewed.**
   `mcp_server/__init__.py` adds only `workspace_get`; `api/operations.py::run_agent_operation`
   accepts only that literal name regardless of registry viewer/read metadata.
   `security/rate_limit.py` separates agent owner/family read, human control auth/read,
   configure and revoke/disable buckets. Control/revocation adapters and runner
   avoid both earlier shared workspace gates while retaining bounded security checks.

6. **Acceptance tests and caller parity — built/reviewed.**
   New `tests_collective/{test_agents,test_agent_mcp,test_agent_migrations}.py`
   covers registration/grants, generation/revoke/disable/isolation, quota/control,
   migration and mounted MCP. Authz, OAuth, rate, SDK, exact route/registry/tool/error/
   head inventories and `_boundary_probe.py` callers retain their strict contracts.
   Necessary extra inventory callers `test_app_edge.py`, `test_errors.py` and
   `test_invite_migrations.py` are included in the reviewed31, not additional scope.
   Later test-only amendment closes R1/R2 without production edits or weaker gates.

7. **Documentation and completion evidence — authored in this docs-only step.**
   `ARCHITECTURE.md` current boundary and §§4.3/4.6–4.9/4.14–4.15, `PROGRESS.md`,
   `MVP_STATUS.md`, `README.md`, this plan record and
   `agent-logs/p3a3-agent-registration.md` describe implemented/reviewed versus pending.
   Historical milestones and the original roadmap are retained. This documentation
   stage has parent-owned review/commit handling; it performs no live handoff.

8. **Verification and stop boundary — source evidence accepted; live handoff pending.**
   Last full production snapshot: actual PG17.11 **2911 passed / 0 skips**; SQLite
   **1800 passed / 1111 expected PG-only skips**, **94.16% branch-enabled coverage**
   against unchanged ≥90%. Later only `test_agent_mcp.py` was strengthened; full
   affected module **152 passed / 0 skips** across SQLite and actual PG17.11.
   Production hashes remain identical. Ruff/format, strict mypy360, exact U2 and
   whitespace PASS in retained receipts. The expanded full corpus was not rerun;
   this documentation pass performs no test/runtime/browser execution.

Source paths above are relative to `src/agents_collective/` unless prefixed otherwise.
Original implementation evidence: `/private/tmp/p3a3-impl-1xy1s7vh/{HANDOFF.md,
HANDOFF-MANIFEST.json,IMPLEMENTATION.md}`. Test-only amendment:
`/private/tmp/p3a3-validation-xvlyv9lw/{HANDOFF.md,AMENDED-MANIFEST.json,VALIDATION-LOG.md}`.
The later independent r2 approval supersedes their then-pending R1/R2 review status.

## Accepted proof limits and next executable phase

Independent review accepts bounded PG races/post-commit invariants, not exhaustive
both-order/deadlock/stress proof; retained100 count/denial uses a lowered threshold,
not literal100-row fill/race. Dedicated0010→0011 preservation seeds User/Audit and
checks new empty authority tables/drift; broader populated historical tests traverse
0011. A fully populated0010-only actual snapshot is not claimed. No benchmark or
new legacy AgentBoard suite execution is claimed; protected-input/U2 evidence is retained.

Next is the smallest separately reviewed actual0010→0011 local backup/restore,
data-preservation, installed-wheel/resource, runtime-binding and owned-restart handoff.
Keep existing app/session/data unchanged until that reviewed operation. Then the user
tests in their own Chrome: register an owned connection, grant one W, deny another,
revoke/disable and two-account privacy. P3a3 human acceptance is pending; P3a2's reported
PASS is historical, separate `/join` code-entry proof pending. No automated browser
harness is to be recreated. Public HTTPS and actual native ChatGPT OAuth/MCP
compatibility, plus logout redirect, remain explicitly deferred.

After local handoff/manual validation, plan/review tasks, claims, versions, review
and broader domain MCP toward a usable MVP; inbox/stream/A2A follow their dependencies.
No P2/P3a/P3b/P7 closeout, MVP readiness or shared-agent execution is established.
Existing host/security/bridge/conformance/full-roadmap exits remain required.

Latest completed P3a2 documentation graph checkpoint: `d38a7ec`;
15,617 nodes,42,406 edges,90 hyperedges,49 loops;
run21 usage/cost unknown/null and historical20 costs exact, totals incomplete.
Graph stale after this documentation change; only a dedicated runner refreshes after
the phase commit. No source, runtime, graph, staging or commit operation belongs to step7.
