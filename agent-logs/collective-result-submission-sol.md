# Task result submission and human review

Parent dispatch selected GPT-6.1 Sol (`gpt-6.1-sol`) and reported Astra approval of
`/private/tmp/collective-result-submission-plan.md` before implementation.
Verified SHA-256 `ab3a0b28bf3a535df0b8cbf459370436244893b1c5dfe66b3252c8439e298f94`
and base HEAD `37fa038`. Implemented sequentially in the assigned checkout.

Private-copy Graphify query `TaskMutation TaskAttempt _mutate task_claim task_get`
located the task service, models, operation adapters, and test entry points.
The canonical dirty query stamp retained SHA-256
`19aa1975082562b8d17d22d1884afa564270f5324bab00a65f0f76e41304ed71`.
Graph stale. The gstack QA and investigate workflows ran. The gstack update
check returned unknown after a local check failure.

## Implementation and exact callers

- Storage and migration: `src/agents_collective/models/work.py`,
  `src/agents_collective/models/__init__.py`, `src/agents_collective/models/task_guards.py`,
  `src/agents_collective/migrations/versions/0014_task_results.py`. Migration and
  metadata creation install the same guards. On SQLite the rebuild parks and
  restores the two coordination child tables inside the transaction with foreign
  keys enabled. Downgrade refuses populated result history before any DDL.
- Services and schemas: `src/agents_collective/services/task_service.py`,
  `src/agents_collective/api/schemas.py`, `src/agents_collective/errors.py`.
  Submit and review share the existing authority, receipt, CAS, audit, and event
  transaction. The attempt closure flush precedes the artifact insert because
  the association guard checks the persisted attempt state. Both writes remain
  in the same transaction. Review replay rechecks current role and independence
  against the requested historical artifact. The reclaim window survives release
  or expiry of a reclaim attempt until the original deadline.
- Console: `src/agents_collective/api/console_tasks.py` adds
  `POST /console/api/workspaces/{workspace_id}/tasks/{task_id}/submit` and
  `POST /console/api/workspaces/{workspace_id}/tasks/{task_id}/review`, routed
  through `run_console_operation` as `task_submit` and `task_review`. Existing
  JSON and HTML detail callers use the shared typed detail; list callers retain
  the existing metadata projection. `src/agents_collective/api/operations.py`
  registers the input models and caller fences.
- MCP: `src/agents_collective/mcp_server/__init__.py` registers `task_submit`,
  allows it through `run_agent_operation`, and extends `task_get`. MCP has no
  review operation. `src/agents_collective/app.py` and
  `src/agents_collective/api/console_workspaces.py` implement the bounded
  envelope accommodation for submit. Other MCP operations retain the existing
  accepted body cap. The bounded larger response path validates typed task detail
  before returning it. Both MCP response representations carry untrusted markers.
- Tests: `tests_collective/test_task_api.py`, `tests_collective/test_task_mcp.py`,
  `tests_collective/test_tasks.py`, `tests_collective/test_task_races.py`,
  `tests_collective/test_models_work.py`, `tests_collective/test_task_migrations.py`.
- Exact inventory and head assertions: `tests_collective/test_a2a_mcp.py`,
  `tests_collective/test_agent_mcp.py`, `tests_collective/test_app_edge.py`,
  `tests_collective/test_errors.py`, `tests_collective/test_mcp_auth.py`,
  `tests_collective/test_oauth_sdk_client.py`, `tests_collective/test_workspace_api.py`,
  `tests_collective/test_a2a_migrations.py`, `tests_collective/test_migrations.py`.

## Verification

- Focused result, reclaim, review, and submission tests passed 39 on file-backed
  SQLite and 39 on owned PostgreSQL 16. Coverage included exact replay,
  invalidation races, precommit rollback, byte bounds, and tombstone suppression.
- Repository Ruff lint and format, strict mypy for 386 files, U2, and
  `git diff --check` passed.
- Full suites use the existing checkout virtualenv. The earlier frozen-sync
  attempt failed during hatchling resolution before installing anything.
- Full-suite logs are under `/private/tmp/collective-0014-{sqlite,postgres17,agentboard}.log`.

## Deferred

Personal export `GET /v1/me/export`, artifact deletion
`DELETE /v1/versions/{id}`, review-note redaction authorization and privacy UI
are deferred. Storage retains acceptance, review decisions, and the original
artifact hash through one-way redaction. Live migration, restart, browser
acceptance, and commit are pending separate authorization or independent review.

## Final test evidence

- SQLite Collective CI coverage run: 2,101 passed, 1,407 skipped, 93.01% coverage.
  Log: `/private/tmp/collective-0014-sqlite.log`.
- Initial PostgreSQL 17-enabled Collective run: 3,503 passed, 5 failed, all
  `metadata-sqlite` variants in `test_models_work.py`. Log:
  `/private/tmp/collective-0014-postgres17.log`.
- Targeted red: 46 passed, then the first mixed SQLite model downgrade failed
  because `fk_ac_tasks_accepted_artifact` was missing. Log:
  `/private/tmp/collective-0014-mixed-models.log`.
- Root cause: SQLAlchemy's PostgreSQL ALTER constraint DDL mutates the shared
  constraint's inline create rule. SQLite's task-table before-create hook now
  resets that rule for the same named composite FK. The regression explicitly
  creates and drops PostgreSQL metadata, then verifies the SQLite FK and its
  referenced columns in the same process.
- Targeted green after the fix: 123 passed across `test_models_work.py`,
  `test_task_migrations.py`, `test_migrations.py`, and
  `test_a2a_migrations.py` with PostgreSQL 17 enabled. Includes all five
  originally failed variants. Log: `/private/tmp/collective-0014-mixed-fixed.log`.
- Initial sandboxed AgentBoard run: 3,614 passed, 17 skipped, 85 failed,
  60 errors. The log captures loopback bind permission failures:
  `/private/tmp/collective-0014-agentboard.log`.
- Full AgentBoard rerun with loopback access: 3,755 passed, 17 skipped,
  96.51% coverage. Log: `/private/tmp/collective-0014-agentboard-full-loopback.log`.
  No source changes were made for the sandbox failures.
- After the metadata fix, repository Ruff lint and formatting, strict mypy
  for 386 files, and `git diff --check` passed again. No full suite was
  rerun after that targeted fix. One full PostgreSQL-enabled Collective CI
  rerun is warranted before landing because the hook affects shared production
  metadata construction across dialects. No AgentBoard rerun is needed.
- Dependency audit and live browser acceptance were unrun. No dependency was
  installed, no live database migrated, no service restarted, and no commit made.

## Independent review corrections

Reviewed `/private/tmp/collective-0014-code-review.md` (SHA-256
`62dfaa22b14308ca447889012ff721872a6ee5a72feb5158d0e5876502a095c5`).
The two required corrections are SQLite storage protections. The shared
before-insert guards now reject collisions on every artifact and review
identity before SQLite applies its REPLACE policy. Migration 0014 and metadata
creation both require SQLite's text storage class for present result and
feedback values. Existing NULL, tombstone, byte-bound and foreign-key rules
remain enforced. PostgreSQL model DDL compilation confirmed the SQLite-only
checks are excluded.

Touched `models/task_guards.py`, `models/work.py`,
`migrations/versions/0014_task_results.py` under `src/agents_collective`,
and `tests_collective/test_models_work.py`. The replacement regression exercises
all five collision keys before and after redaction and checks the original
hash, review decision, tombstones and acceptance binding.

- Targeted red: six failures reproduced across migrated and metadata-created
  stores. Log: `/private/tmp/collective-0014-review-red.log`.
- Targeted green: 42 passed, 42 deselected in the SQLite model and migration
  suites. Log: `/private/tmp/collective-0014-review-green.log`.
- Repository Ruff lint, Ruff format, strict mypy (386 files) and
  `git diff --check` passed. No PostgreSQL runtime or full-suite rerun in
  this correction pass. Parent owns re-review and final verification.
- Graph stale. Canonical query stamp SHA-256 remains
  `19aa1975082562b8d17d22d1884afa564270f5324bab00a65f0f76e41304ed71`.

## Independent final verification

The parent recorded Astra approval of the amended closeout plan and the independent Sol **APPROVE** receipt for the exact test-only amendment. The historical full mixed Collective run finished with 3,513 passed, 1 failed, 6 expected skips and 93.65% coverage. The only failed node was PostgreSQL constraint-name parity. Its expectation included two SQLite-only text-storage checks.

The approved amendment in `tests_collective/test_migrations.py` requires both check names on SQLite and explicitly checks their absence on PostgreSQL. It preserves the remaining constraint and index assertions. The reviewer reversed the patch in a private copy to match the pre-amendment tracked diff, verified unchanged production code, migration and all other tests, and matched all 3,520 collected node IDs and their order.

The targeted mixed run passed 129 tests with 6 expected skips, zero failures and 1 warning in 46.43s. It covered both constraint-name checks, migration-to-model parity, mixed metadata recreation with the composite accepted-artifact foreign key, and the review regressions for SQLite replacement collisions and binary values in result and feedback. The skips were PostgreSQL variants of SQLite-specific guard tests for both schema constructors. Ruff lint, formatting, strict mypy with CI targets, canonical U2 and `git diff --check` passed. The isolated PostgreSQL 17.11 fixture container and its anonymous volume were removed. The accepted legacy result remains 3,755 passed, 17 skipped and 96.51% coverage.

| Snapshot evidence | Hash |
|---|---|
| Base HEAD | `37fa038109d14671e7344096484ed06efbde3d8a` |
| Approved test-only patch SHA-256 | `b4029d776185778c780a3563f9cae49cf7182b2e8f5525709c983ee5e823de76` |
| Historical tracked source/test diff SHA-256 | `e7bd1f2bae5842ea7f6993b414e62973ddf07193539261c979247b0fdc5731b7` |
| Amended tracked source/test diff SHA-256 | `28c00f7d6a4138c8bcfccaa6a173e4e30b7269162b16903db49dae5a73f609a9` |
| Migration 0014 SHA-256 | `e140fb6abbbf6617a183002c36a4351162c4a10501b9c7a34b6799047dfd2008` |

The 93.65% coverage is historical. Post-amendment verification was targeted and synthetic. Schema 0013 on source `a338651` remains the last verified local activation. Live `0014` migration, restart, Chrome acceptance, privacy routes and the dependency audit remain pending. Graph stale.

[Amended closeout plan](/private/tmp/collective-0014-final.He49zq/CLOSEOUT-PLAN.md) · [Independent final receipt and fixture evidence](/private/tmp/collective-0014-parity-final.fyYCst/FINAL-RECEIPT.md)
