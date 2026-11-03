# P3a4 implementation coder handoff

Parent explicitly assigned implementation role `gpt-6.1-sol`. The host exposes no independent model-selection/verification control; no unsupported model self-attestation. No nested agents or correlated concurrent agents were spawned. Ponytail full principles applied: existing helpers, fixed bounds, no dependency or unrelated feature additions.

Authorization: exact execution plan SHA-256 `cb4049ab1793759d239e59e8490d3fd0dd843629454675baa22db2b84697eaac`; separate Astra APPROVE receipt `/tmp/p3a4-implementation-e35gaqlg/PLAN_REVIEW-r2.md`; both original and revised findings read. Portable planning and review summaries are the sibling planner/reviewer-plan logs. Product planning and progress docs intentionally await the later documentation stage.

Skills: installed gstack `/plan-eng-review` for handoff (not new product planning), `/qa` for focused synthetic test/fix/verify; `/investigate` instructions read for reproduced failures/root causes. `/qa-only` instructions were inspected but the repair-capable `/qa` workflow was selected. Shared preamble read; skill-start update checks failed and held no lease, user advised `/gstack-upgrade`. User constraints override skill commit/clean-tree/browser/network/routing suggestions. Supabase Postgres best-practices skill loaded before DDL. Graphify skill and query reference loaded. Private-copy queries `principal_from_access_token` (before orientation) and `AgentWorkspace` (bounded 1200 tokens) located authority, grants, member callers and the event writer; truncated snapshot results required focused current source reads. No canonical graph writes. Graph stale.

Implemented: four additive models and frozen migration 0013 (no backfill, loss-refusing downgrade, constraints/association and immutable-history guards); explicit task grants bound to actor/family/member generation; atomic invalidation in role/member/disable/OAuth revoke callers; fresh credential callback before domain locks and after final domain locks; Workspace serialization plus task version/attempt/expiry CAS, wall-clock leases, bounded scoped exact receipts and reserved cancellation budget; strict human JSON/forms and six MCP tools; no task-to-execution/A2A dispatch. Existing read and messaging grants remain separate. Reused existing ClaimConflict/StaleAttempt/IdempotencyConflict errors and existing claim default setting, adding its range validation. New task-list wire budget preserves the existing MCP response ceiling. SDK-specific strict metadata prevents unknown fields and JSON-string-to-null coercion.

Focused evidence (synthetic, not operational):
- All seven new slice files: 202 passed, zero skips, both stores; one SQLite datetime-adapter deprecation warning. `/tmp/p3a4-implementation-e35gaqlg/focused-final.txt`.
- Final explicit lock-wait race run before last small boundary additions: 130 passed, zero skips, both stores. PostgreSQL backend PID was observed in pg_stat_activity with wait_event_type Lock; SQLite observed BEGIN IMMEDIATE blocked behind the owned writer. `/tmp/p3a4-implementation-e35gaqlg/races-final-blocking.txt`.
- Affected authority/route/policy/runner/config/limiter/static checks plus strict mounted task MCP recheck: 42 passed, 298 deselected. `/tmp/p3a4-implementation-e35gaqlg/affected-focused-final-r2.txt`.
- Existing agent/invite/workspace/A2A migration regressions: 12 passed, both isolated stores where parametrized. `/tmp/p3a4-implementation-e35gaqlg/migration-regressions.txt`.
- Exact mounted SDK and A2A-enabled/disabled tool inventories: 14 passed, 155 deselected. `/tmp/p3a4-implementation-e35gaqlg/tool-inventories-final.txt`.
- Mypy: success across all 89 Collective modules. Changed Python files linted/formatted with the existing venv tools; final checks recorded below.

Race matrix implemented/executed: grant revoke, viewer downgrade, member revoke, leave, agent disable, family revoke and archive versus claim/renew/exact replay, both serialization orders, both stores (84 cases); live lease with credential alone expiring while blocked for console/bearer fresh mutation/replay/get/list (16); post-wait lease renew refusal/new acquisition/historical replay (6); forced retry with retained/expired console/bearer credential (8); same-key identical human claims, differing-key competing claims and differing-payload/same-key create races (6); rollback after domain/receipt/audit/event flush and precommit (10). Additional final delta adds stale-attempt/reacquire, renew/release, admission-cap race, cursor actor/workspace scope and paired closure fields; actual final result appended below.

Capacity evidence: R=9500/N=500 refuses noncancel writes, exact create replay succeeds, 500 real credential-validated service cancellations reach R=10000/N=0; R+N=9999 refuses a two-unit create and admits a one-unit claim. Both stores exercised by the 202-check run. Grant workspace cap/removal, stale-generation revoke after regrant and matching removal after membership loss are covered. Human receipt UNIQUE with nullable agent metadata, receipt/key byte bounds, immutable acquisition and single closure, current cancel replay authority after noncreator-admin demotion, same-member two-agent receipt scopes and strict untrusted read/write boundaries are covered.

Observed corrections: Alembic type rendering needed UTCDateTime() and dialect-portable byte casts; SDK ignored unknown arguments/preparsed string null by default; PostgreSQL association trigger needed check-violation SQLSTATE; test refusals may add the existing bounded refusal audit but no success effects; one key cannot be shared across different target cancellations. A formatting helper damaged two owned HTML files; restored their baseline source and reapplied only owned task edits, removed unrelated literal churn, recompiled and reverified. Inspection identified SQL CHECK's NULL behavior; added an explicit negative closure test and non-null close reason alongside close time in model and migration, then ran the final delta below.

Pending for separate verifier/reviewer: complete Collective suite with actual isolated PG and >=90% coverage, zero skipped required PG cases; complete existing CI lint/format/type checks and U2 body; legacy AgentBoard compatibility/85% coverage; independent Sol built-code review and any fixes/reverification; later documentation, dedicated graph runner and reviewed local commit. No full-suite or operational readiness claim. Some broad preexisting auth/member/OAuth suites were not individually rerun here; the new integration matrix exercises their changed invalidation callers. No CI/allowlist/dependency changes.

Private PG handoff: `/tmp/p3a4-implementation-e35gaqlg/PG_VERIFIER_PRIVATE.json` (mode 0600) holds exact owned container ID/name/label, loopback connection environment, venv, schema isolation and exact cleanup command. The coder explicitly retains this owned synthetic container for the separate verifier; verifier must check ownership and remove only that resource when done. No root venv mutation, live configuration read, live DB/app/browser operation, runtime signal/restart, branch, commit, push or provider spend. Running 0012 app untouched.

Canonical graph marker current SHA-256 `1f4283d1a8e771549d67c3d493831e521f90fc6bca4c22118be6cbb61fef0106` matches supplied private baseline. Never restored or staged. All changes uncommitted. Graph stale.

Changed paths (owned, excluding preexisting dirty marker):

- `agent-logs/planner-collective-p3a4-implementation.md`
- `agent-logs/reviewer-collective-p3a4-implementation-plan.md`
- `src/agents_collective/api/console_agents.py`
- `src/agents_collective/api/console_tasks.py`
- `src/agents_collective/api/console_workspaces.py`
- `src/agents_collective/api/operations.py`
- `src/agents_collective/api/schemas.py`
- `src/agents_collective/app.py`
- `src/agents_collective/auth/oauth_tokens.py`
- `src/agents_collective/config.py`
- `src/agents_collective/mcp_server/__init__.py`
- `src/agents_collective/migrations/versions/0013_shared_tasks.py`
- `src/agents_collective/models/__init__.py`
- `src/agents_collective/models/task_grant.py`
- `src/agents_collective/models/work.py`
- `src/agents_collective/security/rate_limit.py`
- `src/agents_collective/services/agent_service.py`
- `src/agents_collective/services/authz.py`
- `src/agents_collective/services/member_service.py`
- `src/agents_collective/services/task_grant_service.py`
- `src/agents_collective/services/task_service.py`
- `tests_collective/test_a2a_mcp.py`
- `tests_collective/test_a2a_migrations.py`
- `tests_collective/test_agent_mcp.py`
- `tests_collective/test_app_edge.py`
- `tests_collective/test_authz.py`
- `tests_collective/test_config.py`
- `tests_collective/test_isolation_matrix.py`
- `tests_collective/test_mcp_auth.py`
- `tests_collective/test_messaging_grants.py`
- `tests_collective/test_migrations.py`
- `tests_collective/test_models_work.py`
- `tests_collective/test_rate_limit.py`
- `tests_collective/test_task_api.py`
- `tests_collective/test_task_grants.py`
- `tests_collective/test_task_mcp.py`
- `tests_collective/test_task_migrations.py`
- `tests_collective/test_task_races.py`
- `tests_collective/test_tasks.py`
- `tests_collective/test_workspace_api.py`


Final handoff evidence:
- `/tmp/p3a4-implementation-e35gaqlg/final-delta.txt`: 82 passed, 106 deselected, both isolated stores, one SQLite datetime-adapter deprecation warning. Covers final paired closure constraint/model parity, mounted strict MCP, cursor isolation, stale attempt/reacquisition, renew/release and receipt-admission races, plus unaffected selected new tests. No skips.
- Final changed-file Ruff lint and format checks passed for 38 Python files; mypy passed all 89 Collective modules; git diff --check passed. No further broad runs requested or performed.
- Complete race matrix and precise remaining proof gaps are in the private HANDOFF.md. The final private changed-path manifest includes all three provenance/coder logs.

Remaining focused proof gaps (do not describe the approved acceptance matrix as complete): explicit grant removal at saturated task-receipt budget; grant-workspace cap concurrent admissions; failure rollback specifically during lazy expiry closure and during create/reservation allocation; broader exhaustive actor/family/foreign-task/forged-cursor/hostile-text matrix beyond covered cases. Separate verifier/reviewer owns these and full suites. No stubbed production entry points are intentionally left. Independent review may identify further fixes.


Required-gap follow-up, completed on the existing approved plan (steps 8-9):
- User requested only saturated task-budget revoke, concurrent task-grant cap admission, and create/lazy-expiry rollback evidence. Same implementation role and existing gstack /qa workflow; ponytail full principles. Known-file edits reused established fixtures, real SQL observers, assert_blocked and existing fault injection. No new orientation needed, no new graph query, no canonical graph writes; graph stale.
- Only tests_collective/test_task_grants.py and tests_collective/test_task_races.py changed as tests. Production files match the saved follow-up SHA-256 baseline exactly; no production bug or fix was needed. No nested agents or model self-attestation.
- required-gaps-tests.txt: 24 passed, 154 deselected, zero skips, 8.66 seconds. Both isolated SQLite and actual PostgreSQL.
- Saturation (2 cases): R=9500/N=500 rejects a fresh claim, but the real cookie/CSRF grant-revoke endpoint removes both explicit permissions. Receipt/task counts remain unchanged; exactly one revoke event; exact repeated revoke adds nothing.
- Concurrent grant cap (2 cases): nine task-granted workspaces; first independent request inserts both permissions for workspace ten and holds its transaction before commit. The second request for another workspace blocks (actual backend PID Lock wait on PG; BEGIN IMMEDIATE on SQLite). After release only the first succeeds; second gets quota_exceeded; persisted cap remains ten distinct workspaces/twenty permission rows, with ten grant success audits/events and no losing workspace rows.
- Rollback (20 cases): create and lazy-expiry reacquisition, each after domain/receipt/audit/event SQL effects and precommit, both backends. Exact stored Task/TaskAttempt/TaskMutation/Audit/Event snapshots equal their prefailure state. Failed creation leaves no task/reservation or receipt. Expired old attempt retains its original open closure metadata and claim binding after failure. Same-key retry executes once, restores expected capacity arithmetic, closes only the old attempt once where applicable, and exact replay adds nothing.
- Scoped Ruff lint and format check passed for the two changed test files; git diff --check passed. No other tests/full suites rerun. Existing broader verifier/reviewer work remains pending.
- These results supersede the three previously listed focused proof gaps. Broader exhaustive adversarial variants, full suites/coverage thresholds, independent built-code review and operational/browser acceptance remain pending as previously stated.
- Retained PG container ownership/running status checked against the exact private config ID and label before tests. Connection data was consumed privately, not printed. PG_VERIFIER_PRIVATE.json remains the retained verifier fixture handoff, unchanged. Root venv/runtime/graph marker untouched; no commit.


## Approved corrective pass: focused GREEN, independent re-review pending

Authorization: FIX_PLAN.md SHA-256 `33f0a058ab1be0236bba3f17dfec41982c35de1eef31b35e7c6d2f96df0b626c`, separate Astra APPROVE in FIX_PLAN_REVIEW.md. Base execution plan stays cb4049ab1793759d239e59e8490d3fd0dd843629454675baa22db2b84697eaac. CODE_REVIEW.md and /private/tmp/p3a4-verifier-o1nlmsd7/HANDOFF_TO_CODER.md were read in full. Parent assigned the same Sol implementation role; no independent model attestation or nested agents.

Four approved groups only:
1. Shared models/task_guards.py installer now enforces retained Task/TaskAttempt/TaskMutation DELETE refusal, preserving existing UPDATE and association guards. PostgreSQL checks DELETE before NEW-field expressions. Migration 0013 and normal Base.metadata create_all use the same installer; metadata hooks run only when all four task tables are created/dropped. Empty DROP/downgrade and PostgreSQL function cleanup/recreation remain supported. Grant deletion remains permitted. No TRUNCATE/admin-proof retention claim.
2. task_grant_service.attach_controls reuses the authorized paginated agent list and revalidates the original session in the same transaction. agent_list attaches task controls once; agents_page no longer dispatches a third control read. Page still pays two normal tokens, direct routes share the existing 120/minute bucket, and revoke remains independently metered. No budget constants or privileged bypasses changed.
3. Both missed exact MCP inventories now include exactly the six approved task tools; all existing profile/schema/annotation/SDK assertions remain.
4. Six strict typing errors fixed using explicit response cast, the defining services.events import while monkeypatching consuming bindings, and explicit SQLAlchemy Table casts for complete snapshots. No suppressions, production re-export or mypy target/config changes.

Red evidence, preserved:
- fix-history-red.txt: 12 intended invariant failures, both stores and both migration/metadata constructors (attempt DELETE, create-receipt DELETE, childless Task DELETE accepted before fix).
- fix-budget-red.txt: 4 intended failures, both stores (missing composed task controls and original-session freshness failure).
- Original verifier FAIL and CODE_REVIEW required changes remain unchanged. Their 12 test failures and six mypy diagnostics provide RED for inventory/budget/type corrections; no invented pre-fix replay.

Green evidence:
| Command scope | Result | Private evidence |
|---|---|---|
| Retained history DELETE/replay/parent retention/grant removal across both stores and constructors, empty metadata drop/recreate/function cleanup, empty 0013 downgrade/reupgrade, composed pagination/freshness/direct budgets | 34 passed, 42 deselected, zero skips; one existing datetime-adapter warning | fix-focused-green-r1.txt |
| Exactly the verifier's 8 workspace profile +2 agents budget +2 OAuth SDK failed cases | 12 passed, zero skips | fix-exact-12-green.txt |
| Populated downgrade with task/attempt/receipt/consent across both constructors/stores, immutable UPDATE/schema constraints, original-writer held-lock and rollback hooks, existing A2A on/off inventories | 138 passed, 90 deselected, zero skips | fix-controls-and-hooks-green.txt |
| Exact CI `ruff check .` | passed | fix-lint-final.txt |
| Exact CI `ruff format --check .` | 385 files already formatted | fix-format-final.txt |
| Exact CI `mypy src tests examples tests_collective` | success, 385 source files | fix-mypy-final.txt |
| git diff --check | passed | coder tool result |

The count is 385 rather than the previous 384 because this approved amendment adds the shared task_guards.py file. Targets/configuration were not weakened. The unchanged existing 60-page budget test now passes on both stores. New controls tests also verify one list fetch per composed operation, matching current-page agent IDs, foreign-account exclusion, malformed/paginated cursors, expired original session refusal, shared direct-route exhaustion and grant revoke after read exhaustion. History tests verify exact retry result/count preservation, immutable acquisition/closure, childless Task retention, parent workspace/member/agent refusal, and normal consent removal. Both empty schema constructors recycle without orphan PG functions; populated refusal leaves revision/data/guards intact. Race-hook tests prove origin imports still intercept consuming service calls under actual serialization.

Resources and provenance:
- PG_VERIFIER_PRIVATE.json is unchanged, mode 0600, retained explicitly for reviewer/verifier; exact container ID/label/running ownership checked before corrective test execution. Connection values consumed privately and never printed.
- FIX_CHANGED_PATHS.txt names only this correction's 13 source/test files plus existing coder log; CHANGED_PATHS.txt and CHANGED_PATH_HASHES.json refresh all 43 coder-owned paths, excluding the canonical dirty marker and other agents' review/verifier logs.
- Previous handoff/owned manifests preserved as *.pre-fix.*. Original FAIL logs/receipts were not changed.
- Private-copy graphify `agents_page --budget 700` ran before orientation; stale/truncated results located page/runner, followed by known-file source reads. Existing installed gstack /plan-eng-review handoff, /qa repair and /investigate root-cause workflows reused; no gstack repair, new planning, new dependency or nested agent. Graph stale. CURRENT canonical marker hash unchanged at 1f4283d1a8e771549d67c3d493831e521f90fc6bca4c22118be6cbb61fef0106.

Next gate: independent built-code RE-review, then separate verifier full Collective+PG/coverage and canonical U2 as directed by parent. No full-suite rerun during this correction. Prior verifier FAIL remains the last full Collective result (3368 passed/12 failed/93.52%); prior legacy PASS (3755/17 skips/96.50%) is historical evidence only. No fresh readiness, formal CSO, operational migration or Chrome acceptance claim. No further discovered out-of-plan defect is claimed. Root venv/live app/config/browser/processes, dependency files, graph, branch and commits untouched.
