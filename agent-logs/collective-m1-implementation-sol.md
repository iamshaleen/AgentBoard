# Collective Milestone 1 implementation

- Baseline e31beca. Direct implementation delegation for GPT-6.1 Sol.
  The parent reported separate GPT-6 Astra high review and approval of
  the amended plan at /private/tmp/collective-m1-plan.md. No nested agents.
- Used gstack QA-only for focused verification and the migration skill for
  compatibility, populated upgrade, and guarded rollback. Queried a private
  Graphify copy for Task, _install_task_guards, commit_with_events, _mutate,
  and require_member. It located the task guards and event writer. Source
  checks governed the changes. The repository graph is stale.
- Implemented 0015, human-console lifecycle, scoped history and audit
  registration. The private handoff and test receipts are tracked at
  /private/tmp/collective-m1-implementation-status.md.
- No staging, commit, browser automation, live database, deployment, or
  publication. Run the independent isolated SQLite/PostgreSQL verifier
  before updating the private progress checkpoint with acceptance evidence.

Focused handoff results were 11 passed for lifecycle and audit acceptance,
15 passed for task fault rollback, and 35 passed for the A2A/MCP and lifecycle
selection. Strict mypy, Ruff, and git diff --check passed. PostgreSQL tests are
defined and await the independent verifier. Denied and failed audit records
are excluded from member-facing histories and outbox. The private operator
boundary is a read-only audit query filtered by outcome.

## Corrective review and implementation

The parent reported an independent Sol implementation review and separate
Astra high approval of the complete numbered amendment at
/private/tmp/collective-m1-fix-plan.md. The corrective pass fenced task-create
receipt replay, made anonymous join staging and success audit atomic, bound
typed audit writes to transport/actor/outcome/projection policy, and recorded
no-change and replay attempts separately from transitions. Added controlled
PostgreSQL grant, rotation, redemption, and task-replay races for both orders.
Graph stale after these code edits. The repository graph was untouched.

Focused corrective receipt: /private/tmp/collective-m1-corrective-final.log
(13 passed, 8 skipped, 236 deselected). Ruff, strict mypy and git diff --check
passed. The corrective PostgreSQL tests await the independent verifier.


## Final verification and private progress checkpoint — 2026-11-12 (Singapore)

The parent explicitly dispatched separate GPT-6 Astra high reviews and
confirmed approval of the Milestone #1 implementation plan and subsequent
amendments. The parent also confirmed independent Sol approval of the full
implementation and subsequent deltas. Final verification supersedes the
pending and preliminary test entries above.

- All 71 Collective test files ran in four disjoint SQLite groups. Shards
  0–3 recorded 647 passed and 462 skipped, 289 passed and 212 skipped,
  535 passed and 295 skipped, and 661 passed and 485 skipped. Total
  2,132 passed, 1,454 skipped, zero failures.
- The focused disposable PostgreSQL run recorded 318 passed, 340 deselected,
  and zero failures, including all controlled races.
- Ruff lint and format passed over 170 files. Strict mypy passed over 95
  source files. The final implementation diff passed `git diff --check`.

[SQLite shard and PostgreSQL logs](/private/tmp/collective-m1-verified-shards.EJ65oY/)

The gstack document-release pass updated only the private progress and agent
log. It checked the receipt summaries and the disjoint file inventories.
The read-only Graphify query surfaced audit and workspace references from the
existing snapshot. Graph stale. Last verified live schema remains `0014`.
The `0015` live upgrade, manual two-account checks, and hosted checks are
pending.
