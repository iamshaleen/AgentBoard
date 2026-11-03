# P3a4 independent finished-work verification

Parent explicitly dispatched model `gpt-6.1-sol`; no independent model attestation claimed. No nested delegation. Skills: gstack `/qa-only` and graphify. Ponytail full: no product edits; proportionate existing checks. Known gstack startup degraded; no toolkit repair or extra state writes.

## Charters
1. Validate all 41 owned hashes against coder manifest and exact approved plan hash; preserve CURRENT canonical graph stamp bytes. Private-copy graphify query `task_service --budget 2000` ran successfully, but snapshot is stale and matches were noisy; focused known-file reads verify source. Graph stale, no refresh.
2. Run exact CI full Collective suite with actual owned loopback PostgreSQL enabled, both backend parametrizations, coverage >=90 and no required PG skips. Risks: authority, races, migrations, rollback, quotas, adapters. Existing tests own unique synthetic schemas; no live DB/app/config/provider/browser access. Stop on first real failure; keep fixture for coder reuse.
3. Run exact CI lint, format, strict mypy and canonical U2 body; run complete legacy compatibility suite with HTTPX 0.28.1 and coverage >=85. Existing isolated venv only, caches/coverage/output private. No dependency changes. Sequential stages, no concurrent code agent or test processes.

Expected exit: all required checks pass, or first reproducible failure/blocker returned to parent with evidence. Full command timeout 20 minutes per suite, 10 minutes static; progress updates at most 60 seconds. Browser and operational acceptance user-owned and not tested. Only this log and private receipts may be written.

Private evidence: /private/tmp/p3a4-verifier-o1nlmsd7

Parent authorized concurrent independent commands: Collective alone receives owned synthetic PG URL; legacy uses its own temporary SQLite stores, coverage file, cache and output; static commands use separate caches/output and do not modify source. No concurrent code agent. The already-running Collective invocation retains its original private temp root; legacy uses private legacy/ subdirectory.

## Verdict: FAIL

Branch `claude/project-pivot-plan-2afb77`, HEAD `9d6eedfdcf09996f2e701e0540bfa1e5b38edf4f`; uncommitted owned implementation unchanged throughout verification. Approved plan SHA-256 `cb4049ab1793759d239e59e8490d3fd0dd843629454675baa22db2b84697eaac` verified against separate Astra APPROVE. No independent model attestation required; parent explicitly dispatched Sol.

| Check | Result |
|---|---|
| Full Collective, actual PostgreSQL enabled, both backends | 3368 passed, 12 failed, zero skips, 1 warning; 93.52% coverage; exit 1 |
| Full legacy compatibility, HTTPX 0.28.1 | 3755 passed, 17 skipped, 6 warnings; 96.50% coverage; exit 0 |
| Exact CI Ruff lint | Passed |
| Exact CI Ruff format | Passed, 384 files already formatted |
| Exact CI strict mypy | Failed: 6 errors in 2 owned test files; 384 files checked |
| Canonical U2 | Not run after first real failure, per parent stop instruction; CI body inspected unchanged |

All 238 cases in the seven new task test modules passed, including 119 PostgreSQL cases. This does not override neighboring full-suite failures. Coder focused runs were not repeated.

## Findings

### ISSUE-001: Exact MCP inventories fail in 10 cases
Observed: eight `test_workspace_get_profiles_schema_and_annotations` cases fail at `tests_collective/test_agent_mcp.py:345`; two `test_sdk_discovery_pkce_transport_refresh_revoke` cases fail at `tests_collective/test_oauth_sdk_client.py:87`. Both expect exactly whoami/workspace_get, but the actual inventory also contains all six approved task tools. Expected: exact inventory and existing schema/annotation/SDK checks remain green with approved task tools. Evidence: private collective.stdout and collective-failures.private.json plus collective.xml. Confirmation: observed once across both backends/protocol/header matrices; no independent replay after stop instruction. Parent coder must review/update affected exact inventories without weakening assertions. No test edits here.

### ISSUE-002: Agents page exhausts control budget early in 2 cases
Observed: `test_control_and_revocation_budgets_remain_bounded[sqlite|postgres]` fails at `tests_collective/test_agents.py:224`: GET `/console/agents` returns 429 within the expected 60 successful page loads after the synthetic clock advance. Expected: bounded existing control/read/revoke contract stays compatible. Evidence: full private trace and XML. Confirmation: observed on both backends once, no replay. Hypothesis, not established root cause: the added task-control read increases reads/page beyond the existing two-read budget assumption. Parent coder owns diagnosis and correction; do not silently raise budgets or exclude the case.

### ISSUE-003: Exact CI strict mypy fails
Observed/expected: exit 1 instead of 0 on exact CI target set. Confirmation: one complete invocation, no replay. Exact errors:

```text
tests_collective/test_tasks.py:33: error: Returning Any from function declared to return "dict[str, Any]"  [no-any-return]
tests_collective/test_task_races.py:299: error: Module "agents_collective.services.task_service" does not explicitly export attribute "commit_with_events"  [attr-defined]
tests_collective/test_task_races.py:300: error: Module "agents_collective.services.member_service" does not explicitly export attribute "commit_with_events"  [attr-defined]
tests_collective/test_task_races.py:301: error: Module "agents_collective.services.task_grant_service" does not explicitly export attribute "commit_with_events"  [attr-defined]
tests_collective/test_task_races.py:616: error: Module "agents_collective.services.task_grant_service" does not explicitly export attribute "commit_with_events"  [attr-defined]
tests_collective/test_task_races.py:732: error: "Iterable[NamedColumn[Any]]" has no attribute "columns"  [attr-defined]
Found 6 errors in 2 files (checked 384 source files)
```

## Exact executed commands and evidence

Commands use the existing isolated venv, no sync/install. `COLLECTIVE_TEST_DATABASE_URL` is loaded from the mode-0600 private credential receipt; its value is intentionally omitted. Cache/temp/coverage redirects, `-rs` and JUnit output preserve the complete selection and do not exclude cases. Full environment setup and process timeouts are in private run_check.py.

- `/private/tmp/collective-a2a-build/venv/bin/python -m pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q -rs --junitxml=/private/tmp/p3a4-verifier-o1nlmsd7/collective.xml -o cache_dir=/private/tmp/p3a4-verifier-o1nlmsd7/pytest-collective` — exit 1, 1166.50 seconds; [collective stdout](/private/tmp/p3a4-verifier-o1nlmsd7/collective.stdout), [collective stderr](/private/tmp/p3a4-verifier-o1nlmsd7/collective.stderr), [collective command receipt](/private/tmp/p3a4-verifier-o1nlmsd7/collective.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/python -m pytest --cov=agentboard --cov-fail-under=85 -q -rs --junitxml=/private/tmp/p3a4-verifier-o1nlmsd7/legacy.xml -o cache_dir=/private/tmp/p3a4-verifier-o1nlmsd7/pytest-legacy` — exit 0, 480.83 seconds; [legacy stdout](/private/tmp/p3a4-verifier-o1nlmsd7/legacy.stdout), [legacy stderr](/private/tmp/p3a4-verifier-o1nlmsd7/legacy.stderr), [legacy command receipt](/private/tmp/p3a4-verifier-o1nlmsd7/legacy.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/ruff check .` — exit 0, 0.12 seconds; [lint stdout](/private/tmp/p3a4-verifier-o1nlmsd7/lint.stdout), [lint stderr](/private/tmp/p3a4-verifier-o1nlmsd7/lint.stderr), [lint command receipt](/private/tmp/p3a4-verifier-o1nlmsd7/lint.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/ruff format --check .` — exit 0, 0.08 seconds; [format stdout](/private/tmp/p3a4-verifier-o1nlmsd7/format.stdout), [format stderr](/private/tmp/p3a4-verifier-o1nlmsd7/format.stderr), [format command receipt](/private/tmp/p3a4-verifier-o1nlmsd7/format.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/mypy src tests examples tests_collective` — exit 1, 8.34 seconds; [mypy stdout](/private/tmp/p3a4-verifier-o1nlmsd7/mypy.stdout), [mypy stderr](/private/tmp/p3a4-verifier-o1nlmsd7/mypy.stderr), [mypy command receipt](/private/tmp/p3a4-verifier-o1nlmsd7/mypy.command.json).

QA evidence materialized: Collective FAIL, legacy PASS, static FAIL; all captures annotated. [checkpoint 002](/private/tmp/p3a4-verifier-o1nlmsd7/evidence-static/exploration-002.json) and [checkpoint 003](/private/tmp/p3a4-verifier-o1nlmsd7/evidence-static/exploration-003.json). Initial capture attempts for two not-yet-created private evidence directories failed before child launch; directories were created and commands then ran once successfully. No product setup changes.

## Warnings, timing and limits

Collective: one sqlite3 default datetime-adapter deprecation warning in test_task_migrations SQLite case. Legacy: datetime-adapter deprecations (2), unclosed SQLite ResourceWarning (1), Starlette 413 deprecation (1), websockets legacy/server deprecations (2). Legacy skips: 17 existing BL-1 deferred-security rotation cases at test_rotation_simulation.py lines 889/909/925/935/956/1066. Collective has zero skips, including required PostgreSQL cases.

Full-suite command timeout was 1200 seconds each, wrapper guard 1230 seconds; static timeout 600/guard 630 seconds. Collective completed naturally in 1145.86 pytest seconds (full child command receipt includes coverage/report overhead); legacy pytest 471.29 seconds. No signal sent: exact-PID lookup was empty after natural test completion. Total session elapsed: unmeasured. Concurrent independent runs used different stores, coverage/output/cache/temp environments; only Collective had the exact owned PG URL. All tests are synthetic. Browser, live app/DB, operational migration, config/root venv, provider acceptance and built-code review were not performed. U2 remains required at fresh verification; dependency audit/install was not run, per no-dependency/no-external-provider boundary. No claim of readiness.

## Source provenance and retained resources

All 41 owned changed paths match coder CHANGED_PATH_HASHES.json before and after. [Before manifest](/private/tmp/p3a4-verifier-o1nlmsd7/SOURCE_HASHES.before.json), [after manifest](/private/tmp/p3a4-verifier-o1nlmsd7/SOURCE_HASHES.after.json). After-manifest file SHA-256 `45db6f2e2d5a381cf1b11eb4e4003ae8d47bdafd679df4d52caa82995f123716`. Current canonical graph marker SHA-256 `1f4283d1a8e771549d67c3d493831e521f90fc6bca4c22118be6cbb61fef0106`, preserved CURRENT bytes, no restore/stage. Graph stale; query ran only in private copy, no refresh. Reviewed task service/grant/adapters/model/migration implementations are present, not stub bodies; this is not a substitute for separate built-code review.

Exact retained PG container ID/name/label/running state/loopback port were verified against private receipt before testing. Sandbox Docker access failed; socket-capable approved execution succeeded, so it is not counted as a regression. PostgreSQL is explicitly RETAINED for coder fix/review/reverification; no cleanup or broad signals. Private config and original PG_VERIFIER_PRIVATE.json remain mode 0600; no URL/secret printed. No code, source, tests, configuration, dependency, root venv, live app, branch, commit, push or graph changes. Only the approved verifier log and private receipts were written.

## Exact failing test identities

- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[sqlite-application/json-2025-11-25]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[sqlite-application/json-2026-07-28]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[sqlite-application/json, text/event-stream-2025-11-25]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[sqlite-application/json, text/event-stream-2026-07-28]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[postgres-application/json-2025-11-25]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[postgres-application/json-2026-07-28]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[postgres-application/json, text/event-stream-2025-11-25]`
- `tests_collective.test_agent_mcp::test_workspace_get_profiles_schema_and_annotations[postgres-application/json, text/event-stream-2026-07-28]`
- `tests_collective.test_agents::test_control_and_revocation_budgets_remain_bounded[sqlite]`
- `tests_collective.test_agents::test_control_and_revocation_budgets_remain_bounded[postgres]`
- `tests_collective.test_oauth_sdk_client::test_sdk_discovery_pkce_transport_refresh_revoke[sqlite]`
- `tests_collective.test_oauth_sdk_client::test_sdk_discovery_pkce_transport_refresh_revoke[postgres]`


# Corrective re-verification — pending

Parent explicitly dispatches inherited Sol. gstack /qa-only reused; no nested delegation or CSO helper. Original FAIL record above and private receipts preserved. CODE_REVIEW-r2.md APPROVE binds all 43 paths; all match at entry.

## Re-verification charters
1. Full exact Collective CI suite, actual exact-owned loopback PG enabled with both backends; expect all pass, coverage >=90, zero required skips. 2400-second child timeout, 2430-second guard. Unique private outputs/caches/coverage, no source edits.
2. Exact CI Ruff lint/format/strict mypy and canonical U2 body unchanged; expect exit 0. Report pin issues, never change fences. Static processes independent of tests: no DB, disjoint output/cache; no code agent active.
3. Preserve accepted legacy result (3755 passed, 17 BL-1 skips, 96.50%); frozen src/agentboard/tests/examples and dependency files match unchanged HEAD with no untracked files. No legacy rerun.
4. Compare all 43 owned hashes and CURRENT canonical graph stamp after checks. Retain PG for closeout synthetic migration tests. No live app/DB/config/root venv/browser, forbidden files, dependencies, migration, commit/branch/push or broad signals. Artifact-only checks need no new source orientation; no graph query/refresh needed. Graph stale.

Private output: /private/tmp/p3a4-reverify-p5lf21bt


# P3a4 corrective re-verification: PASS

Parent explicitly dispatched inherited Sol (`gpt-6.1-sol`), no independent model attestation or nested agents. gstack `/qa-only` reused. Approved corrective CODE_REVIEW-r2.md binds the consumed 43-path coder manifest (SHA-256 5c822a6391e963ee54f3a52874a55e312c166feb2d72af663835348f7c7105a3). All 43 bytes/hash entries match before/after. Original FAIL report/log/receipts preserved; this result supersedes their open verification outcomes for the reviewed corrected bytes.

## Contract outcomes

| Check | Current result |
|---|---|
| Full Collective + exact-owned actual PG, both backends | **3428 passed, zero failures/errors/skips, 1 warning; 93.58% coverage; exit 0** |
| Exact CI lint | PASS |
| Exact CI format | PASS, 385 files already formatted |
| Exact CI strict mypy `src tests examples tests_collective` | PASS, no issues in 385 source files |
| Canonical U2 body, unchanged fences/pins | PASS, exit 0, empty stdout/stderr |
| Accepted legacy compatibility | Carried forward: 3755 passed, 17 BL-1 skips, 6 warnings; 96.50% coverage; not rerun |
| Source integrity | All 43 owned paths and all 339 frozen legacy/dependency paths unchanged during this run |
| Canonical graph marker | CURRENT bytes unchanged; never restored/staged/refreshed |

No current required verification failure remains. Former full-suite failures and six typing errors are green in this full/current run. Approved focused receipts were not repeated separately. This is a synthetic verification result, not operational or browser acceptance.

## Charters and isolation

Entry charters were appended to the approved verifier log before probes: full Collective CI selection with actual exact-owned loopback PG, both backends and >=90 coverage/no required skips; exact static CI targets/U2 unchanged; retain accepted legacy only after frozen/dependency checks; validate 43 owned hashes and current graph stamp after completion. No source/test/config/dependency edits by this verifier, no active code agent during the run. Static checks ran independently alongside tests with no DB access, separate output/cache/temp state. Only Collective receives COLLECTIVE_TEST_DATABASE_URL from private mode-0600 config. No credential values are included in this report.

Synthetic container ownership preflight checked exact ID, name, ownership label, running state and loopback host/port against the assigned receipt. Fixture uses isolated per-test synthetic PostgreSQL schemas; no live application/database or operational migration. Application remains at 0012, untouched. Existing isolated venv only; no root venv change or dependency install. No graph orientation needed for known artifact/command checks; no new source discovery or graph query/refresh. Graph remains stale.

## Executed commands and retained evidence

Existing isolated venv binaries implement the exact CI commands without uv sync/install. Additional `-rs`, JUnit and cache/coverage redirects preserve the full selected suite and thresholds. Private runner contains exact environment setup; only the secret URL value is intentionally not reproduced.

- `/private/tmp/collective-a2a-build/venv/bin/python -m pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q -rs --junitxml=/private/tmp/p3a4-reverify-p5lf21bt/collective.xml -o cache_dir=/private/tmp/p3a4-reverify-p5lf21bt/pytest-collective` — exit 0; command duration 1184.26s. [collective stdout](/private/tmp/p3a4-reverify-p5lf21bt/collective.stdout), [collective stderr](/private/tmp/p3a4-reverify-p5lf21bt/collective.stderr), [exact receipt](/private/tmp/p3a4-reverify-p5lf21bt/collective.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/ruff check .` — exit 0; command duration 0.08s. [lint stdout](/private/tmp/p3a4-reverify-p5lf21bt/lint.stdout), [lint stderr](/private/tmp/p3a4-reverify-p5lf21bt/lint.stderr), [exact receipt](/private/tmp/p3a4-reverify-p5lf21bt/lint.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/ruff format --check .` — exit 0; command duration 0.05s. [format stdout](/private/tmp/p3a4-reverify-p5lf21bt/format.stdout), [format stderr](/private/tmp/p3a4-reverify-p5lf21bt/format.stderr), [exact receipt](/private/tmp/p3a4-reverify-p5lf21bt/format.command.json).
- `/private/tmp/collective-a2a-build/venv/bin/mypy src tests examples tests_collective` — exit 0; command duration 7.98s. [mypy stdout](/private/tmp/p3a4-reverify-p5lf21bt/mypy.stdout), [mypy stderr](/private/tmp/p3a4-reverify-p5lf21bt/mypy.stderr), [exact receipt](/private/tmp/p3a4-reverify-p5lf21bt/mypy.command.json).
- `bash /private/tmp/p3a4-reverify-p5lf21bt/u2-exact.sh` — exit 0; command duration 0.08s. [u2 stdout](/private/tmp/p3a4-reverify-p5lf21bt/u2.stdout), [u2 stderr](/private/tmp/p3a4-reverify-p5lf21bt/u2.stderr), [exact receipt](/private/tmp/p3a4-reverify-p5lf21bt/u2.command.json).

Canonical U2 body was extracted from `.github/workflows/ci.yml` without edits and executed by bash:

```bash
git diff --exit-code --stat "${U2_BASE:-9f1069e}" -- \
  src/agentboard tests examples docs AGENTS.md README.md \
  ':(exclude)docs/collective' ':(exclude)docs/PLAN_agents_collective.md' \
  ':(exclude)docs/AgentBoard collaborative agent protocol.md' \
  ':(exclude)AGENTS.md' ':(exclude)docs/PLAN_graphify_agents_collective.md' \
&& git diff --exit-code --stat cd72d3b2e772da793a9b3d34efc69e153dac8665 -- AGENTS.md \
&& git diff --exit-code --stat 66aa0fe -- docs/PLAN_graphify_agents_collective.md \
&& test -z "$(git ls-files --others --exclude-standard -- src/agentboard tests examples docs AGENTS.md README.md \
  ':(exclude)docs/collective' ':(exclude)docs/PLAN_agents_collective.md' \
  ':(exclude)docs/AgentBoard collaborative agent protocol.md')"
```

[checkpoint 002](/private/tmp/p3a4-reverify-p5lf21bt/evidence-static/exploration-002.json), [checkpoint 003](/private/tmp/p3a4-reverify-p5lf21bt/evidence-static/exploration-003.json), [checkpoint 004](/private/tmp/p3a4-reverify-p5lf21bt/evidence-static/exploration-004.json). All captures annotated and materialized PASS, no withheld/incomplete captures. [Full JUnit inventory](/private/tmp/p3a4-reverify-p5lf21bt/collective.xml). JUnit confirms 3428 tests, zero failures/errors/skips; 1335 names carry the PostgreSQL backend, 1332 SQLite. These backend-name counts describe recorded parametrizations, not every test's storage behavior.

## Source and legacy provenance

[43-path before manifest](/private/tmp/p3a4-reverify-p5lf21bt/SOURCE_HASHES.before.json), [43-path after manifest](/private/tmp/p3a4-reverify-p5lf21bt/SOURCE_HASHES.after.json), after-manifest SHA-256 `fd57c3f4f31ab8f7f14589fc7afb5c7c2c987963559bbfd7c4f23e2837b5f422`. [339 frozen legacy/dependency before](/private/tmp/p3a4-reverify-p5lf21bt/LEGACY_FROZEN_HASHES.before.json), [after](/private/tmp/p3a4-reverify-p5lf21bt/LEGACY_FROZEN_HASHES.after.json). Frozen src/agentboard/tests/examples, pyproject.toml and uv.lock match unchanged HEAD 9d6eedfdcf09996f2e701e0540bfa1e5b38edf4f, no untracked files in those fences, before and after. Prior accepted legacy result was produced on that same HEAD with no changes in those paths; per parent, it is retained rather than rerun. Earlier report remains at /private/tmp/p3a4-verifier-o1nlmsd7/REPORT.md and is copied read-only as historical evidence in this private run.

Canonical graph marker SHA-256 `1f4283d1a8e771549d67c3d493831e521f90fc6bca4c22118be6cbb61fef0106`. All historical FAIL/private artifacts remain unchanged. Only appended approved verifier log and new private output/receipt files written. No commit, branch, push, fences/pin alteration, dependency work, CSO helper attempt, forbidden-file access, application/config/root venv/browser operation or signal.

## Timing, warning and remaining boundaries

Child full-suite timeout 2400 seconds, guard 2430 seconds; suite completed naturally. Pytest reports 1163.83 seconds (19:23), full command receipt includes coverage/output overhead. Static child timeout 600 seconds, guard 630. Total session elapsed: unmeasured. One existing sqlite3 default datetime-adapter deprecation warning in test_task_migrations.py::test_0012_preserved_empty_downgrade_and_parity[sqlite]. No required PG skips or other skips.

Legacy skips remain the accepted 17 DEFERRED security phase BL-1 rotation tests; not new results. No paid/external-provider checks, dependency audit/install, operational migration or live Chrome acceptance performed. Runtime/browser acceptance stays user-owned; synthetic PASS does not establish operational deployment or full product readiness. No new formal CSO helper attempt.

**Retained:** exact-owned synthetic PostgreSQL fixture and private config for closeout migration tests and any review follow-up. No cleanup requested here; cleanup may be delegated later with exact ownership verification. [Machine-readable final receipt](/private/tmp/p3a4-reverify-p5lf21bt/FINAL_RECEIPT.json).
