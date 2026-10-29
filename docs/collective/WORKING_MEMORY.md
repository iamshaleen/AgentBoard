# Collective work memory

Logout CSRF follow-up, 2026-10-29: separate plan review r2 **APPROVE**; narrow implementation and disposable native-browser red/green proof complete, independent finished-work review **APPROVE**, no required changes (reviewer: 34 focused tests freshly passed; full/static acceptance attributed to unchanged final hashes). Only login_page now uses `Referrer-Policy: same-origin`; strict CSRF, callback/global `no-referrer`, and form/JSON 204 contracts remain unchanged. Implementer acceptance: SQLite 356 passed / 20 PostgreSQL-only skips; owned PostgreSQL 17.11 full run 376 passed / zero skips; coverage 94.71% against >=90%. Repo-wide lint/format/types and exact canonical U2 pass. Natural isolated form: null Origin/403/session retained before; exact Origin/204 then /auth/me 401 and signed-out reload after. Same-origin Referer present, cross-origin Referer absent, synthetic destinations only. Authorized startup and live policy smoke **COMPLETED** by parent: port 8000 free at 2026-10-29T15:31:19Z; historical PID 56074 absent, no signals/kills. Server now on http://127.0.0.1:8000, exec session 14492, uv PID 3763, app/listener PID 3767, left running. Fresh cookie-free, no-follow smoke at 2026-10-29T15:31:36.123280+00:00: /healthz and /readyz 200/no-referrer/no-store/CSP; /login 200/same-origin/no-store/CSP. Parent reports private env/DB fingerprints and all three reviewed source/test hashes match. No user login/logout/browser performed; prior full tests/browser proof were not rerun for this status update. Human must reload http://127.0.0.1:8000/login BEFORE Logout to load the new policy; 204 may retain the old UI until reload, with no redirect added. Historical blocked receipts remain in [independent review and startup receipts](../../agent-logs/reviewer-logout-csrf.md). P1 CLOSED, P2 IN PROGRESS, P2B gated. Graph stale. Evidence: [implementation log](../../agent-logs/implementer-logout-csrf.md), [approved plan](PLAN_logout_csrf_fix.md).

Historical P2A checkpoint (before logout fix): Updated 2026-10-29. P2A F1-F5 repairs have independent finished-work **APPROVE**, with no required changes. Final offline acceptance remains 366 passed, zero skips, 94.71%; independent focused re-review passed 216 tests. Ignored local env is configured privately (0600), local SQLite is at head 0002, and owned server at http://127.0.0.1:8000 passed health/readiness, root/login browser smoke and non-followed Google authorize/cookie checks. Post-env hermetic checks: 39 passed, 1 PG case deselected. **REAL GOOGLE CALLBACK CONFIRMED** from the user’s successful-login report plus read-only server-side audit/Google-identity/active-session evidence at 2026-10-29 10:27:58 UTC. Live authenticated /auth/me, logout and old-session denial remain unverified; the user session is preserved. P1 CLOSED, P2 IN PROGRESS, P2B gated; no phase-wide completion. Evidence: `agent-logs/reviewer-collective-p2a-fixes.md`, `agent-logs/verifier-collective-p2a-local.md`, `agent-logs/coder-collective-p2a-review-fixes.md` and `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md`. Graph stale; no graph writes.

## Authority and provenance

- Latest AGENTS.md change: `d18b628` adds the explicit prohibition on reading,
  writing, modifying, or deleting `CLAUDE.md`. No newer AGENTS.md diff is reported.
  Never access that file, including through scans or cache rebuilding.
- Baseline HEAD: `eca425f`; P1 foundations: `a500653`; graph snapshot: `66aa0fe`;
  subsequent configuration: `d18b628` / `eca425f`.
- Historical validation only: 205 passed, 5 PostgreSQL skips, 95.39% coverage.
  These numbers do not establish the fresh PostgreSQL closeout gate.
- Completed: F01–F12 re-review approved; fresh PostgreSQL 17.11 empty-database migration/check before tests; 5 PG passes, full 210 passes, zero skips, 95.39% coverage; health/readiness both 200 and owned cleanup verified. Revision 11 and corrected U2 now saved.
- Closed: exact U2 production guard and fixture controls; graph audit/refresh and integrity verification. The graph snapshot predates the final status metadata edits; those edits are not claimed indexed.
- Docker is now running. Parent reports approved daemon access verified server
  version 29.4.2. Local isolated P1 tests are authorized; this writer did not rerun them.
- Preserve pending local `docs/collective/PROGRESS.md`,
  `docs/collective/UPDATE_2026-10-28_1930.md`, and
  `graphify-out/cache/last_query_stamp` work.

## Roles and execution constraints

- Sol plans, orchestrates, fixes, and reviews finished work; Astra reviews plans
  and architecture; Luna implements/builds. Use explicit `gpt-6.1-sol` when
  available despite the contradictory `gpt-6-sol` text in AGENTS.md.
- Model selection is dispatch provenance, not a claim of exposed runtime identity.
  Separate reviewer approval is recorded in the conversation: Astra was requested;
  reviewer runtime identity was not exposed. See the linked agent log.
- Run dependent agents sequentially. Orchestrator delegates all changes.
  Use the matching gstack process skill for every applicable stage.
- Use graphify queries for code orientation when needed; source remains authoritative.
  Only a graphify-runner may write `graphify-out/`.
- No unrequested branch, push, PR, merge, or commit. No P2 scope.

## P1 evidence summary

- F01–F12 finished-work re-review approved: `agent-logs/reviewer-collective-p1-closeout.md`.
- Fresh PostgreSQL 17.11 empty-database migration/admin checks; 5 PostgreSQL passes, full 210 passes/0 skips, 95.39% coverage; `/healthz` and `/readyz` HTTP 200; owned app/container cleanup verified: `agent-logs/verifier-collective-p1-closeout.md`.
- Corrected exact production U2 guard passes, 33 fixture checks including 23 negative controls, and canonical plan parity verified. The earlier failure remains preserved as historical evidence.
- Graph runner completed the 15-source full audit: 13,116 nodes, 35,157 edges, 77 hyperedges, 983 communities; source counts AgentBoard 2,705, Collective 256, tests 275. Zero forbidden/dangling/cross-product-import findings; 45 pre-existing self-loops unchanged. Five Figma docs and `.codex/hooks.json` remain queued outside P1 scope. Token/cost is UNKNOWN where unavailable, not zero/free.
- Graph extraction happened before this final status metadata update. This closure text is not claimed indexed; no recursive graph refresh is requested.

## Current step

Logout fix independently APPROVED; reviewer focused 34 passed. Authorized startup and live policy smoke COMPLETED by parent at 2026-10-29T15:31:36.123280+00:00; session 14492, uv PID 3763, app/listener PID 3767 left running on http://127.0.0.1:8000. Earlier sandbox-blocked handoff is historical and superseded by the appended parent receipts. On 2026-10-29, the human confirmed logout succeeds but the page does not redirect. Existing HTTP 204 retains the visible document; automatic redirect to `/login` is an explicit **DEFERRED UX follow-up** requested by the user for later, with no implementation now. This is human-reported success, not machine verification of the human session. Graph stale; no graph writes. The following paragraph preserves the earlier P2A checkpoint, including its historical PID/session.

Initial P2A review required F1-F5 repairs. Fresh separate Astra r2 approved the repair plan; final offline acceptance was 366 passed, zero skips, 94.71%, with static/fresh SQLite/Postgres migration/U2 checks. Independent finished-work re-review APPROVE: 216 focused passes, original native defects fixed, exact accepted source manifest unchanged. Task 14 private ignored env (0600), local DB migration/check at 0002, and owned server/browser/authorize smoke passed. Server session 10470, PID 56074 at http://127.0.0.1:8000 is intentionally left ready. Human reports successful Google login. Read-only evidence confirms matching auth.login/session-issued audits at 2026-10-29 10:27:58 UTC, one linked Google identity and one active session, zero duplicate/orphan state. REAL GOOGLE CALLBACK CONFIRMED with user-report/server-data provenance; live authenticated /auth/me, logout and old-session denial remain unverified. User session and running server preserved; no hosted changes. See `agent-logs/reviewer-collective-p2a-fixes.md` and `agent-logs/verifier-collective-p2a-local.md`. P1 CLOSED, P2 IN PROGRESS, P2B gated; graph stale, no graph writes.

## Scope constraints and provenance

- Never access `PROJECTCLAUDE.md` (and continue to honor the repository prohibition on `CLAUDE.md`); do not edit AGENTS files. This task is limited to the approved plan header/current status, progress, this memory, and the appended closeout log.
- No product tests, rebuild, commit, push, or P2 work were performed for this status update. Existing user Figma/log edits are preserved.
- Codex gstack repair verified: actual Codex runtime startup reported `SKILL_START_PROTO=1`, `MODEL_OVERLAY=gpt`; version `1.91.293.0`, HEAD `9e3308f65adf547b7e4776e5ed22467a2649d2ee`, 61 links/76 sections resolving. A fresh explicit `gstack-update-check --force` with authorized state access exited 0 and reported source identity/cache `UP_TO_DATE` at `1.91.293.0`. Separate Claude global `1.91.266` remains unchanged. Hooks have an advisory host limitation; the local generated router clarification may be overwritten by regeneration, while canonical upstream Capy routing is already correct. The original bad routing patch was saved, not reapplied; intentional connect-chrome deletion remains preserved. Recovery: `/private/tmp/gstack-codex-backup-20261028-210226`, stash `4c859b2286d1c9e2900806a97a3412ed51056453`, log `/private/tmp/gstack-codex-repair.log`.

Related: [approval and execution log](../../agent-logs/planner-collective-p1-closeout.md).

CI correction provenance: parent supplied a numbered Sol plan and separate Astra APPROVED review in conversation before implementation. Coder reports parent Sol selection; runtime model identity is not independently exposed. The stable Claude gstack document-release source was used unchanged. Global Codex repair/investigation runs separately read-only/disjoint from these repo files. See append-only planner/coder/verifier closeout entries. No product tests rerun for CI/docs-only correction.
