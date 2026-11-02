# A2A implementation, approved Slice A then B

Current status: **COMMITTED + independently Sol/security-reviewed APPROVE; LOCAL A2A ACTIVATED; MANUAL ACCEPTANCE PENDING.** Source `668c36b582629d690145e2b071219a4cde513695` contains the reviewed33-file change; F1 is closed in `/private/tmp/collective-a2a-build/REVIEW-r2.md`. Separate approved activation completed root `.venv` dependency installation and schema0011→0012 with backup only. Owner43144/app43225 are retained in parent native TTY session5178, which must remain open. Manual Chrome/Mac A2A validation remains pending; shared-task work stays gated on explicit user validation. Details and exact backup are in the activation section below. Retained full Collective3131-pass SQLite/PG17.11 evidence predates the Unicode-counter fix; post-fix MCP4 passed/4 PG skips and scoped static checks remain historical source evidence, not fresh activation tests.

## Historical source implementation and review chronology

The following records describe the source implementation before its commit and the separate local activation. Historical uncommitted/no-commit/root-env-untouched/live0011 statements refer to those earlier stages; current status is above and actual activation is recorded below.

Base: 632800bf6fca0477c443de3d7d13021c80714a78. Approved numbered plan: `/private/tmp/collective-a2a-implementation-7ILmLr/PLAN_a2a_implementation.md`; separate plan review `/private/tmp/collective-a2a-implementation-7ILmLr/REVIEW-r3.md`: APPROVE. Existing canonical graph query stamp was dirty at entry and was preserved.

Requested parent model: `gpt-6.1-sol`. This session has no parent-model selection/verification interface; actual parent model is unverified. No model self-attestation, subagents, CLI review agents, commits, pushes or finished-work review claims. Independent Sol finished-work/security APPROVE is attributed to the separate parent review record, not this implementation session.

Skills: installed ponytail full read and applied; graphify read and queried before orientation. No dedicated gstack build skill fits approved implementation. Installed gstack qa-only preparation, scope, functional and evidence workflow for acceptance; no browser surface. Its generic start preamble is omitted because its routing scan reads forbidden CLAUDE.md. User's narrower file-access and private-evidence rules override generic skill bookkeeping, uploads and state copies. No memory changes.

Graph queries: private-copy `agent_service principal_from_access_token run_console_operation` located auth, console dispatch and existing services; private-copy `postgres test` located native database fixtures and prior disposable PG workflow. Source verified against hits. Graph build is dated 2026-11-02, based on be903b39; snapshot predates the base. Canonical graph not queried or written. **Graph stale** after code/docs changes; only the graphify runner refreshes it.

Implementation follows approved steps 1–11: pinned SDK 1.3.0 and HTTPX 0.28.1 in a disposable project environment, two additive tables/0012, explicit independent consent and key binding, native controls and participant discovery, ordered fresh authorization, fixed two-message exchanges, official SDK route/dispatcher/ProtoJSON, six conditional MCP adaptations, limits, auditing without Events, and isolated tests. MCP remains 2.3.0/stateless JSON. No worker/automatic fulfillment/wakeup/provider calls or shared-task product.

SDK preflight inspected installed RequestHandler, protobuf descriptors/optional fields, route helpers, dispatcher, required-field validator, version context and JsonRpcTransport APIs. SDK handler returns Task; its dispatcher wraps SendMessageResponse. Forward only the safe A2A-Version header into SDK context, never all incoming headers. Strict ProtoJSON/required validation at the boundary rejects fields the SDK otherwise ignores. Streaming is explicitly rejected without opening a stream. MCP pages contain one exchange to preserve the existing 64KiB boundary; direct pages allow 20. MCP structured results omit duplicated status reply text when its Artifact is present. Human controls show escaped workspace labels beside messaging revoke forms, with opaque-ID fallback.

Environment: `/private/tmp/collective-a2a-build/venv`, isolated uv cache under the same root; root .venv untouched. Only project dependency downloads authorized by the request. No global package installs/upgrades. All test receipts and fixture stores under private temporary directories. No private env, live DB, backup, credential/profile, CLAUDE.md or .claude/settings.local.json contents accessed. No live app requests, browser automation, server restart or app process signals.

Implementation checks (intermediate; later acceptance supersedes affected inputs): foundation 35 passed/27 PG skips; exchange 11 passed/11 PG skips; expanded B 30 passed/30 skips with a test import failure subsequently corrected; race/import-boundary correction 4 passed/1 skip; focused A2A+grants 37 passed/36 PG skips before streaming/MCP refinements; adapter refinement 4 passed/4 skips; caps/cross-owner checks 3 passed/3 skips. Canonical Ruff and strict mypy passed after corrections (371 Python files). Official JsonRpcTransport roundtrip and MCP tool-call tests use actual stored synthetic replies, not agent cognition or human acceptance.

## Acceptance chronology (final result below)

Private report/receipts: `/private/tmp/collective-a2a-build/qa/`. Full SQLite Collective coverage run in progress. Docker daemon 29.4.2 and cached PostgreSQL image `sha256:31ba9c94a03ada9988f2bb493a22a75eef3a185884533e5cdbcd498ea835b08f` confirmed through safe metadata; actual PostgreSQL version and test results pending. No production configuration used to discover database settings.

## Remaining handoff

Record final SQLite/PostgreSQL/AgentBoard/static/U2/audit results. Update architecture/progress/readme only after outcomes are known. Independent parent Sol review and targeted security review before commit. No live migration/restart: schema 0011→0012 and a2a_enabled activation require separate runtime authorization. Human A/B must each grant consent, reconnect MCP if needed, discover/send/pull/reply/get, repeat an ID, revoke and confirm denial; direct SDK acceptance uses separately authorized credentials. Manual Chrome/Mac-app validation and deliberate Disable remain unperformed. Stop before shared-task product work until the user validates A2A.

Acceptance delta after capture001: full SQLite returned **3 failed / 1904 passed / 1217 expected PG-only skips / 93.56% coverage**. The three failures were `test_app_edge::test_oauth_integration_adds_only_reviewed_public_surface`, `test_workspace_api::test_operation_authority_matrix`, and `test_workspace_api::test_registry_routes_and_matrix_policy_parity`. Exact additive corrections: the two messaging POST routes enter both route inventories; `messaging_grant=(own membership, member, mutation, agent-configure)` and `messaging_revoke=(owned stored grant, no min role, mutation, agent-revoke)` enter the exact policy inventory; both new operations enter the existing ten-state unauthenticated/unadmitted authority matrix. No fence, comparison, old policy or protected AgentBoard test was relaxed. This is the necessary caller/test expansion authorized by approved steps3/4/11 and the user's explicit parent scope check.

Tagged source preflight: GitHub connector read `a2aproject/A2A` tag `v1.0.1`, `specification/a2a.proto`, blob400cdbad934654e27d7abbae1e145923eb40ac52. Names/numbers/explicit optional presence of14 relevant SDK message descriptors match. The required-card check exposed missing AgentSkill; public/extended cards now declare the bounded manual-text-exchange skill. ListTasks status_timestamp_after now includes equality as the released proto specifies. These ordinary implementation corrections do not expand the approved capability. Focused post-correction capture002: **45 passed / 41 expected PG-only skips**. Full final Collective rerun explicitly requested by parent after these changes; pending. Prior full snapshot is retained as failed evidence, not final acceptance.

Freshness regression (approved step7, installed gstack investigate root-cause/minimal-fix workflow; generic preamble omitted for the same forbidden-file scan): the direct handler's locator can place ApiKey in the SQLAlchemy identity map before sorted owner locks. A later ordinary ORM SELECT returns that same object without refreshing revoked_at. A deterministic test models the stale locator by updating the credential row with synchronize_session=False; **red: 1 failed / 1 PG skip, DID NOT RAISE Unauthorized**. The shared in-transaction verifier now uses populate_existing=True on its SELECT. **Green: 1 passed / 1 PG skip**. Caller search covered the direct handler, existing /v1/me wrapper, and existing key tests. This refresh preserves normal wrapper results and prevents stale credential authorization; no auth policy is weakened. Final Ruff/format/mypy after this actual source fix passed (371 files). The first full PostgreSQL run began before this fix and is intermediate evidence; a final full run is required after it.

AgentBoard restricted capture003: **85 failed / 3614 passed / 17 skipped / 60 errors**. Loopback socket permission errors caused uvicorn SystemExit/fixture teardown cascades (including reused tmp paths); this is not accepted compatibility evidence. The evidence helper marked its raw output sensitive; only safe summary counts are reported. An unchanged native-suite retry with socket-capable execution and a fresh owned basetemp is running; protected AgentBoard source/tests have not been edited.

Final legacy compatibility result (socket-capable retry, no AgentBoard edits): native `python -m pytest --cov=agentboard --cov-fail-under=85 -q -p no:cacheprovider` in the disposable SDK/HTTPX environment: **3755 passed / 17 skipped / 6 warnings / 96.50% coverage**, exit0. Private evidence: `/private/tmp/collective-a2a-build/qa-root-retry/.qa-evidence/001/`; actual child time469.04s. This replaces the restricted setup-failure run for compatibility. No repeat is required because subsequent changes are confined to Collective and its tests/docs.

Final Collective acceptance after the verified key refresh fix is running in a second uniquely labeled owned container: PostgreSQL **17.11 (Debian17.11-1.pgdg13+2)** from the same cached immutable image, loopback-only random port, generated ephemeral test credential, no existing database/volume/config reuse. The full native `tests_collective --cov=agents_collective --cov-fail-under=90 -q -p no:cacheprovider` command includes both SQLite and actual PostgreSQL fixture variants and all migration, grant, protocol, MCP and race tests. Containers use distinct stores; their only concurrent operations are read-only suite execution with disjoint fixture/coverage/output paths. No agents or user application processes were started; the native legacy suite owned its ephemeral test servers. Counts and exact owned cleanup pending; no URL/password is recorded here.


Documentation: bounded installed gstack document-release diff-to-doc workflow applied only to the three authorized existing docs; publishing/commit/CLI/subagent-review steps excluded by the current user instruction, and generic forbidden-file scanning omitted. Current implemented overrides, historical evidence, manual handoff and unfinished acceptance are separated. No VERSION/CHANGELOG/AGENTS or extra docs modified. Intermediate PostgreSQL full result:3129 passed/no skips/2 warnings/93.61% coverage,897.42s; exact first CID and its anonymous volumes verified absent in pg-receipt.json. Final post-refresh full run remains pending and is not replaced by that intermediate result.


## Final acceptance and handoff

**Implementation complete, uncommitted; independent parent Sol/security review APPROVE (REVIEW-r2.md); runtime/manual acceptance pending.** Requested parent model remains unverified; no model identity or independent review is self-attested. Current branch `claude/project-pivot-plan-2afb77`, HEAD632800b unchanged. No further code changes occurred after the API-key refresh fix and before/during final acceptance; subsequent edits only finalized authorized docs/logs.

- Final native Collective command: `/private/tmp/collective-a2a-build/venv/bin/python -m pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q -p no:cacheprovider --basetemp=/private/tmp/collective-a2a-build/pytest-final-pg-freshness`, with only the ephemeral owned `COLLECTIVE_TEST_DATABASE_URL` and private `COVERAGE_FILE` in the child environment. **3131 passed, zero skipped,93.65% coverage,914.61s**, exit0. This is the full final corpus, including SQLite and actual PostgreSQL fixtures,0012/historical migration drift, grant controls, protocol/MCP/storage, auth/audience negatives, identity-map refresh regression, and duplicate/reply/cancel/revoke races. Private native output: `/private/tmp/collective-a2a-build/final-pg-freshness.txt`.
- Actual server: **PostgreSQL17.11 (Debian17.11-1.pgdg13+2)**. Cached immutable image is recorded above. The final container was newly created with a unique `codex.a2a.run` ownership label, generated ephemeral password and a random loopback-only port, with no reused database, application settings or volume. Exact CID `8a6ec34b2180f1d32edf6db6730cab5d9fec7a8f5295d8bbae085af923115b19` ownership was checked before cleanup. **Container absent=true; its anonymous volumes absent=true.** First intermediate CID was also removed. Private safe metadata receipt: `/private/tmp/collective-a2a-build/pg-final-receipt.json`. No database URL/password appears in the repository log.
- Legacy AgentBoard: **3755 passed/17 skipped/96.50% coverage**, exit0, under HTTPX0.28.1 using the unchanged native suite and fresh isolated fixtures with socket access. The earlier restricted setup failure is retained as excluded evidence, not hidden by protected-source/test changes.
- Canonical Ruff lint, format and strict mypy passed after the actual source fix,371 Python files. Exact canonical CI U2 exited0; subsequent edits stay in its excluded Collective/docs paths. Frozen dependency audit ran once and reported **No known vulnerabilities found**. Only existing HTTPX changed0.27.2→0.28.1; now-unused sniffio was removed and necessary SDK transitive dependencies were added. MCP stays2.3.0. No global packages or root .venv changes.
- Documentation updated only `docs/collective/ARCHITECTURE.md`, `PROGRESS.md`, `README.md` plus this requested log. Source tests/synthetic replies are transport/storage evidence, not agent cognition, live migration/readiness, browser or native Mac acceptance. **Graph stale**, canonical graph writes excluded; original query-stamp dirt preserved.

Remaining authorized handoff: parent checks this docs-only finalization and commits only the exact33 reviewed paths; independent Sol/security review is already APPROVE in REVIEW-r2.md. Separately authorize0011→0012 migration/config/restart; humans A/B each grant messaging and manually discover/send/pull/reply/get/retry/revoke, with deliberate Disable still manually untested. Direct SDK human acceptance uses its own explicitly bound credentials. No further shared-task product work until explicit user validation of A2A. No commit, push, branch creation, user-app restart, production DB access, browser automation, automatic wake/fulfillment or provider spend performed.

## Changed files (33; excludes pre-existing graph query stamp)

- `agent-logs/implementation-collective-a2a.md`
- `docs/collective/ARCHITECTURE.md`
- `docs/collective/PROGRESS.md`
- `docs/collective/README.md`
- `pyproject.toml`
- `src/agents_collective/a2a/__init__.py`
- `src/agents_collective/a2a/card.py`
- `src/agents_collective/a2a/handler.py`
- `src/agents_collective/api/console_agents.py`
- `src/agents_collective/api/operations.py`
- `src/agents_collective/api/schemas.py`
- `src/agents_collective/app.py`
- `src/agents_collective/auth/api_keys.py`
- `src/agents_collective/logging.py`
- `src/agents_collective/mcp_server/__init__.py`
- `src/agents_collective/migrations/versions/0012_a2a_messaging.py`
- `src/agents_collective/models/__init__.py`
- `src/agents_collective/models/messaging.py`
- `src/agents_collective/security/rate_limit.py`
- `src/agents_collective/services/messaging_service.py`
- `tests_collective/_boundary_probe.py`
- `tests_collective/test_a2a_mcp.py`
- `tests_collective/test_a2a_migrations.py`
- `tests_collective/test_a2a_protocol.py`
- `tests_collective/test_a2a_service.py`
- `tests_collective/test_agent_migrations.py`
- `tests_collective/test_app_edge.py`
- `tests_collective/test_boundary_subprocess.py`
- `tests_collective/test_invite_migrations.py`
- `tests_collective/test_messaging_grants.py`
- `tests_collective/test_migrations.py`
- `tests_collective/test_workspace_api.py`
- `uv.lock`


## Independent review F1 — UTF-8 MCP response counter correction

Parent-authorized narrow correction to the same approved UTF-8/response-bound scope, following the one P2 in `/private/tmp/collective-a2a-build/REVIEW.md`. Independent review is not self-attested; REVIEW-r2.md closes F1 and records APPROVE for the reviewed source candidate. No new planning/model gate, architecture, adapter, dependency, permission or migration change.

Precise production delta: only `_add_a2a_tools.call` in `src/agents_collective/mcp_server/__init__.py` changes the size predicate from `json.dumps(adapted).encode()` to `json.dumps(adapted, ensure_ascii=False).encode("utf-8")`. The60KiB adapter allowance,64KiB final `_SdkResponseBoundary`, all content validation, auth, state/storage, idempotency and commit ordering remain unchanged. All six A2A tools share this responsible boundary; no caller-specific workaround, truncation or cap increase.

Regression delta: extend the existing real SDK MCP tool-call exchange test in `tests_collective/test_a2a_mcp.py` with ASCII and maximal accepted `"é" *4096` request/reply cases (8192 UTF-8 bytes each). Exercise sender send, recipient pull/reply, completed inbox/default get and same-ID send/reply retries. Every actual CallToolResult is successful; its SDK JSONRPCResponse.model_dump_json UTF-8 encoding fits the unchanged64KiB wire bound. Complete request/reply content is preserved. Durable counts prove exactly one protocol task and two messaging Audit rows, unchanged Events and no duplicate writes after retries. Add an isolated fault-injected oversized SDK-result case to prove genuine UTF-8 oversize still raises the existing MCP response-limit ToolError. This negative boundary fixture does not claim auth/input acceptance for oversized domain content.

Actual focused checks (existing disposable project environment; no PostgreSQL/container/live operation):
- Reproduction before production fix: `python -m pytest tests_collective/test_a2a_mcp.py -k max-utf8 -q -p no:cacheprovider` → **1 failed/1 PG skip/6 deselected**, actual `a2a_reply` ToolError `MCP response limit`. Private receipt `review-f1-red-2.txt`. An initial test-helper async-generator typo was corrected before this product reproduction; it is not counted as evidence of F1.
- After the one-line fix: `/private/tmp/collective-a2a-build/venv/bin/python -m pytest tests_collective/test_a2a_mcp.py -q -p no:cacheprovider --basetemp=/private/tmp/collective-a2a-build/pytest-review-f1-green` → **4 passed/4 PostgreSQL parameter skips**,1.80s,exit0. Private receipt `/private/tmp/collective-a2a-build/review-f1-green.txt`.
- Scoped Ruff lint and format check on the two Python files PASS; strict mypy on those same files PASS (`2 source files`). Receipts `review-f1-lint-final.txt`, `review-f1-format.txt`, `review-f1-mypy.txt`, all under the private build directory. No new full static, backend, legacy, U2 or dependency-audit reruns.

Retained broader source evidence remains the pre-counter-delta full Collective3131-pass SQLite/actualPG17.11 run and unchanged legacy AgentBoard3755-pass run, as reviewed; those runs are not relabeled as fresh executions of this presentation-only byte-counter revision. New regression coverage and source-specific static checks above cover this delta; no new concrete concern required a broad rerun.

Skills: installed ponytail full and surgical-patch; installed gstack investigate root-cause/minimal-fix/regression workflow and qa-only native functional checks, already read in this implementation session. Generic startup/snapshot/reviewer/telemetry steps remain excluded under the user's narrower no-forbidden-file/no-CLI-agent scope. The exact file/function was supplied by independent review, so no codebase orientation or graph query was needed. Requested original Sol route retained without model self-attestation or a new gate; no agents spawned. **Graph stale**; no graph writes, live ops, commits, package/env changes or provider calls. Only this log, PROGRESS, the shared counter and its MCP tests changed in this correction.


## Docs-only approval finalization

Parent supplied `/private/tmp/collective-a2a-build/REVIEW-r2.md`: APPROVE, F1 closed, exact33-file source candidate. Current progress/log status now records that independent source review approval; stale current review-pending statements in README/ARCHITECTURE were corrected without changing capabilities or acceptance claims. Retained3131-pass full backend evidence remains explicitly pre-Unicode-counter; post-fix4-pass/4-PG-skip MCP and scoped static evidence remain distinct. No code, dependencies, tests or private review manifests changed; no tests rerun. Runtime0011→0012/manual human A2A acceptance remain pending, shared-task work stays gated. Parent retains docs-delta check and exact33-path commit; no commit/live operation/graph write here.


## Local A2A activation — 2026-11-02, backup only; manual acceptance pending

Approved operational plan step8 docs update after the parent reports successful execution of the exact separately Astra-approved `activate.py`. Receipt read: `/private/tmp/collective-a2a-activation-cu1m2b8f/runtime.json`; committed source `668c36b582629d690145e2b071219a4cde513695`. This documentation writer read receipt metadata only and performed no runtime probe.

- Root `.venv` dependencies installed: A2A SDK **1.3.0**, HTTPX **0.28.1**, MCP **2.3.0**. Dependency-only offline staging preceded shutdown; root installation followed verified shutdown and backup.
- Exactly one exclusive WAL-consistent0600 backup in the0700 `private-backups` folder: `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/private-backups/agents_collective.db.pre0012.20261102T095959.297701Z.sqlite3`. The earlier `agents_collective.db.pre0011.20261102T042724.669503Z.sqlite3` remains untouched. **Backup only: no database clone, restore proof, HTTP probe or functional tests.**
- Normal admin `db-upgrade` completed0011→**0012**, with one post-upgrade `alembic_version` confirmation. Normal `agents_collective.main` restarted once with the same private configuration and explicit **COLLECTIVE_A2A_ENABLED=true**; no private values are recorded.
- The activation program observed the child-owned `127.0.0.1:8000` listener. Actual receipt owner PID **43144**, app PID **43225**. Parent reports retained native TTY tool session **5178 — MUST REMAIN OPEN**. Controller retains the single normal child without respawn; session is not introspectable from the receipt and was supplied by the parent. No signal, restart or session interaction was performed for this docs update.
- **Manual validation in the user's own Chrome and Mac A2A/native-app validation remain pending.** No browser automation/harness or automatic acceptance run. A2A exchange/consent/revocation acceptance and deliberate Disable remain manual work; source/test evidence above stays historical. Shared-task product work remains gated on explicit user A2A validation; **P1 CLOSED / P2 IN PROGRESS / MVP NOT READY**.

Docs scope: current PROGRESS checkpoint, this log's current status/activation entry, README current intro/manual handoff step1 and ARCHITECTURE current intro. The parent extended status parity under already-approved source plan step12; operational step8 remains the activation record. Installed gstack document-release factual evidence-to-doc workflow applied within those four existing paths; broader discovery, telemetry and publishing are excluded by that scope. Known document edits need no codebase orientation or graph query. **Graph stale**; no graph writes, source edits, runtime probes, tests, commit, push or new logs. Requested Sol route continues with the parent for review/commit; no model identity or independent review is self-attested here.
