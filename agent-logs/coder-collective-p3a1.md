# P3a1 implementation checkpoint

Date: 2026-10-31 (Asia/Singapore)

## Authority and process

- Implementer route: GPT-6 Luna, explicitly selected by the user. Runtime model attestation is unavailable; this log records the requested route, not independent runtime proof.
- Scope source: approved `docs/collective/PLAN_P3a1_workspaces.md`, cumulative R2 SHA256 `724b35c3bbdec9f30a35eee3f4310fe188bda5cf6343b3e1f582c405329b79cc`; Astra approval and closed findings are recorded in `agent-logs/plan-reviewer-collective-p3a1.md`.
- Ponytail: read the installed full `ponytail:ponytail` instructions and followed full semantics: smallest complete implementation, reuse existing authority/DB/rate primitives, preserve validation/security, disclose unchecked gates.
- gstack: applied `/qa` system-functional scoping and exploratory test design; its dirty-tree stop was overridden by the user's direct instruction to preserve and continue in this shared worktree. No browser QA was run.
- Graphify: read the graphify skill and queried Collective workspace/service/console boundaries through the authorized external copy. The query helped locate current Collective auth/session/admission primitives; it also surfaced legacy AgentBoard hits, which were excluded. Snapshot is stale (built from `833af335`, report dated 2026-10-30); source was authoritative. Graph was not modified and is now stale relative to this implementation.
- Supabase PostgreSQL best-practices skill was read before schema/migration work. No live service/database, provider, credentials, configuration, runtime, or migration was accessed.

## Implemented source manifest

- Models and schema: `models/workspace.py`, `models/events.py`, `models/__init__.py`, `migrations/versions/0009_workspaces.py`.
- Content handling: `services/untrusted.py`, `api/schemas.py`, `security/secret_scan.py`, canonical `contract/scrubber-{rules,vectors}.v1.json`, packaged copies under `src/agents_collective/contract/`.
- Authority and transaction services: `services/authz.py`, `services/events.py`, `services/workspace_service.py`.
- Console adapters and operation boundary: `api/operations.py`, `api/console_workspaces.py`, `security/workspace_inputs.py`, plus workspace router/limiter hookup in `app.py`, `security/rate_limit.py`, `security/buckets.py`; fixed login link in `auth/login.py`.
- Targeted coverage: workspace model/migration, service, authorization/isolation, event atomicity/static writer/PG lock, strict input, scanner/resource failure/vectors, contract sync, ASGI routes and DTOs, rate limits, login link, migration preservation, and subprocess boundary probe tests. The existing migration test helper was narrowly updated for the new head and historical 0008 roundtrip.
- Tracked source/test diffs remain unstaged. Existing untracked work was preserved; no Git staging or commit was performed.

## Checkpoint evidence

- Focused SQLite/static command: `.venv/bin/pytest tests_collective/test_models_workspace.py tests_collective/test_workspace_migrations.py tests_collective/test_untrusted.py tests_collective/test_secret_scan.py tests_collective/test_contract_sync.py tests_collective/test_workspace_service.py tests_collective/test_authz.py tests_collective/test_isolation_matrix.py tests_collective/test_workspace_api.py tests_collective/test_workspace_inputs.py tests_collective/test_events.py tests_collective/test_event_writes_static.py tests_collective/test_event_ordering_pg.py tests_collective/test_rate_limit.py tests_collective/test_migrations.py::test_upgrade_head_matches_models_sqlite tests_collective/test_migrations.py::test_0008_populated_graph_roundtrip tests_collective/test_login.py tests_collective/test_boundary_subprocess.py -q -rs`
- Result: **56 passed, 10 skipped** in 4.46s. Skips are the isolated PG-backed fixtures/tests because `COLLECTIVE_TEST_DATABASE_URL` is unset, plus the PG advisory-lock test's dialect guard. No test credentials or URLs were printed.
- Changed-path Ruff check passed. Repository-wide `.venv/bin/mypy src tests examples tests_collective` passed: 343 source files checked, no issues.
- `git diff --check` passed. Contract-copy byte comparison is included in `test_contract_sync.py` and passed in the focused run.
- Earlier focused run exposed and fixed parent/child ORM flush ordering in workspace creation. Two later focused failures were test-fixture/assertion issues (existing audit rows and 0008 drift expectations); the corrected tests pass.

## Historical initial-checkpoint outstanding gates

- Parent-owned PostgreSQL run: full Collective suite with zero skips/deselections, >=90% combined coverage, including actual two-session quota race, failure injection/rollback, populated 0008 preservation, and event tail commit ordering. Not run here.
- Actual synthetic native-browser review through the required gstack `/browse` flow with real form Origin/CSRF and escaped content. Not run here; ASGI tests are not browser proof.
- Exact CI U2 shell body and pinned-file/untracked guards. Not run here.
- Independent Sol implementation review with `/review`, `/qa-only`, and proportionate source-boundary review. Not run here.
- The approved status-doc updates and phase commit remain parent-coordinated after those gates. No live 0009 rollout/readiness claim is made.

No new plan scope or security policy was introduced. No legacy AgentBoard imports, invite/join/agent/task/MCP/A2A endpoints, external browser bridge, or database setup were added.

## Sol implementation-fix correction checkpoint — 2026-10-31

Requested implementation-fix route: GPT-6.1 Sol (`gpt-6.1-sol`), sole worker,
no children. Runtime model identity cannot independently be attested by this
interface. Provenance correction to the first receipt: the parent orchestrator
selected Luna under the user's model-role rules; “explicitly selected by the user”
was not an accurate description of that dispatch.

Read the complete approved R1+R2 plan and the complete independent reviewer log.
Plan SHA256 remains
`724b35c3bbdec9f30a35eee3f4310fe188bda5cf6343b3e1f582c405329b79cc`;
separate Astra R2 APPROVE applies. These are implementation-compliance fixes within
that scope. Applied Ponytail full, installed gstack `/investigate` root-cause and
`/qa` functional API/isolation/negative-control methods, and Supabase Postgres
best-practices guidance. The explicit user restrictions superseded skill global
preambles, telemetry, downloads, children, browser workflows and commit steps.
Read-only graphify query `workspace --root /private/tmp/collective-continue-query-p1bhzgud
--budget 2400` using the supplied interpreter oriented errors/session/app boundaries;
stale legacy-heavy results required known-source reads. Graph stale; no graph writes.
Memory registry search supplied no relevant P3 implementation evidence.

### F1–F9 implementation dispositions (SQLite checkpoint, not final acceptance)

1. **F1:** Strict wire validation still runs in the prescribed order, but the runner
   now forwards original name/brief strings to the service's raw-plus-normalized
   scanner. JSON, native form and direct-service combining-mark regressions pass;
   scanner denials preserve workspace/member/audit/event counts.
2. **F2:** Canonical and packaged token rules include `acs`; portable vectors cover
   every current `security.tokens.SCHEMES` entry. Both contract copies remain
   byte-identical. Every scheme reaches scanner denial through JSON and form.
3. **F3:** Raw Origin and Content-Type controls are rejected before normalization;
   ordinary cookie values receive the same prohibited-character grammar. Narrow
   optional UTF-8 charset grammar accepts allowed spacing/case. Raw-ASGI cases cover
   both environments, duplicate/alias/field/pair/value bounds, malformed cookies,
   ordered mixed failures and forbidden headers. They fail on any body, DB or
   verified-user/create-bucket access and check generic nonreflecting security headers.
4. **F4:** Actual production create through two real console sessions races at the
   retained-row quota19/20, including archived/deleting rows. It verifies exactly one
   success, all four effect families and matching owner memberships. Post-domain-flush,
   event-insertion and commit faults through JSON/form deny success and roll back all
   four families. Existing JSON-serialization failure now must raise StatementError.
   Real JsonFormatter SQL-exception checks and response/log checks exclude synthetic
   content, session/CSRF and SQL values. Static guard rejects ORM, Core insert and
   aliased negative controls. Production commit_with_events ordering tests implement
   both tail barriers and committed-ID polling; PG uses actual pg_blocking_pids
   evidence. SQLite variants execute rather than skipping, removing the unconditional
   SQLite skip in full PG runs. **PG execution remains unperformed here.**
5. **F5:** Added workspace-only both-backend ASGI fixture without altering old
   key_app/key_store/engine guards. Tests cover all registered operations against
   absent/forged/expired/revoked/disabled/unadmitted actors and identity drift;
   bearer isolation; active roles/thresholds, left/revoked and workspace states;
   unknown/nonmember equivalence; own/peer JSON+HTML identity exclusion; cursor
   privacy/canonical parsing/tampering/limit/revocation; strict envelope and CSRF
   precedence; absent/false-length stream caps and no DB/session during body receive;
   revocation between receive and verification; actual in-flight revoke/disable
   serialization with DB lock probes and next-request denial; HTTP IP/read/create
   limits and protected saturation. Registry metadata now explicitly classifies
   provision/filtered-read/viewer policy; route/registry/matrix inventories guard
   parity. Rate testing additionally found the IPv6 aggregate helper collapsed IPv4
   callers to `unknown`; workspace admission now retains the resolved IPv4 address.
6. **F6:** Historical drift includes new tables at every historical revision. 0008
   fault tests pin0008 and preserve forward-only0009. Older audit and0006 roundtrips
   also pin their reversible intermediate0008 before final upgrade. All affected
   historical migration tests pass on SQLite. The full suite revealed a separately
   hardcoded app surface inventory; updated exactly the five approved console routes,
   retaining its exact equality guard and every old route.
7. **F7:** Native list renders a fixed server-owned escaped next-page URL with cursor
   and current limit. Actual limit1 follow reaches the second page; terminal pages
   omit the link and peer text remains escaped.
8. **F8:** ASCII page limits are length-bounded before int conversion. Routed5000-digit
   limit returns400; normal1/20/50 and invalid controls pass their expected statuses.
9. **F9:** Runner forwards original path spelling to the service's canonical UUID
   guard. Uppercase/unhyphenated/malformed IDs return opaque404 in JSON and HTML;
   canonical authorized detail succeeds.

### Completed checks and frozen evidence

- Final targeted command: `.venv/bin/pytest` against the new workspace/authz/input/
  scanner/contract/model/service/isolation/event suites; all historical migration tests;
  rate/bucket/login/boundary-subprocess tests; and the affected app-edge exact public
  surface test. **154 passed, 58 skipped in9.32s**. Skips require the unset owned PG URL.
  Output: `/private/tmp/p3a1-sol-checkpoint-final.txt`.
- Ruff check all41 changed/new source/test/contract paths'37 Python files: PASS.
  Ruff format check: PASS. Canonical `.venv/bin/mypy src tests examples tests_collective`:
  **PASS,343 source files**. Outputs `/private/tmp/p3a1-sol-{ruff,formatcheck,mypy}-final.txt`.
- Exact CI U2 body extracted unchanged, run with U2_BASE unset: PASS. Body SHA256
  `0c19823a8434c9164abebc88a6bb283f827d929ee299677e3cc392383c7cac05`.
  No pinned-file comparisons or untracked guard exclusions were changed.
- All341 tracked protected AgentBoard/test/example/CI/AGENTS/dependency files compare
  byte-for-byte with HEAD. Aggregate SHA256
  `7ddbc05d3a1cc0d1b5ffd3c2ada78330474e108234bb63c38613d1fcd3f3ca5e`.
  Reviewer log unchanged, SHA256
  `6d354d8dcb04feff7afa12fd46056c26f79c1641df9f12d2580981abac8a05e5`.
- Frozen candidate41 files, sorted path+NUL+SHA256-digest recipe from reviewer:
  `337c2ef7ab28666967cbaeba6bd09104b0768f9d0841c6a38e06df010e460792`.
  Paths: `/private/tmp/p3a1-sol-paths.json`. Source formatted before coverage freeze.
- Five protected old Figma files were hashed only; every hash matches the independent
  reviewer receipt. No contents read. No CLAUDE.md/private settings/ambient config read.
- First full SQLite coverage run: **1356 passed,691 expected PG skips,1 failure**
  (the subsequently corrected exact route inventory),129.46s; whole-package combined
  coverage **94.04%**. This is NOT a green full run. Private output:
  `/private/tmp/p3a1-sol-full-sqlite.txt` and `p3a1-sol-sqlite-coverage.json`.
- After the inventory correction and final targeted/static green, a fresh unchanged-
  threshold full SQLite run was started. **Still running at checkpoint handoff; no
  result claimed.** Private output `/private/tmp/p3a1-sol-full-sqlite-final.txt`,
  coverage `/private/tmp/p3a1-sol-sqlite-final-coverage.json`, exec session7683.

Initial diagnostic failures were corrected, not hidden: test fixture app components
initially retained an old OAuth-store engine, and the existing DB guard rejected its
repo-root connection before any DB was opened; fixture injection now supplies the
isolated engine to all components at creation. Other intermediate assertion failures
were the genuine logout audit increment, nested request-ID comparison, existing safe
DB503 status, historical head assumptions and the exact surface inventory. No old
assertion/gate was weakened. No skipped PG execution is represented as test coverage.

### Handoff / remaining gates

Prepared, **not executed**, private parent-inspection PG17 harness:
`/private/tmp/p3a1-sol-pg17-harness.py`, SHA256
`26a957d202c9fdf4639ec4f5ca21cc5ab0b9797862661087efdb15801d98e0f6`.
Syntax checked only. It freezes the candidate, verifies the user-specified cached
image ID, uses --pull=never, an owned temporary read-only/tmpfs container with loopback
publication, private outputs, focused actual-production tests then unfiltered full
coverage/zero-skips checks, and exact-container-ID cleanup. No Docker command ran here.
Parent must inspect and separately execute under its authority. No download/live DB
or app/process/provider/browser operation, Git stage/commit/branch/push or graph write.

Outstanding: finish the already-running full SQLite result; actual owned PG execution
(including real advisory/user-lock behavior, zero skips and whole-package coverage);
installed-wheel resource proof and any remaining release checks; actual synthetic
native-browser fixture/source proof; independent finished implementation review; parent
status-doc/commit coordination. This receipt is the requested **first correction
checkpoint**, not P3a1 acceptance or completion. No live0009 rollout/readiness claim;
existing0008 runtime remains untouched and its on-disk-head readiness may be503.


## Final local source acceptance and step10 docs closeout — 2026-10-31

Original requested `gpt-6.1-sol` route continued, sole worker/no children; no new
runtime-attestation gate. Existing approved R2 step10 governs these four known-file
docs/log changes. Applied gstack `/document-release` factual coverage/scope/consistency
workflow, with no global preamble/state/telemetry, publication or product edits.
Coverage map: console/reference and boundaries in README; acceptance/explanation and
next-work order in PROGRESS/MVP_STATUS; plan/approval/failure evidence in existing
receipts. A live human tutorial remains gated by the separately reviewed owned0009
handoff; no new documentation framework or roadmap requirement was introduced.

Final independent [source/acceptance review](reviewer-collective-p3a1.md): **APPROVE**;
F1–F9 closed for unchanged41-file candidate
`337c2ef7ab28666967cbaeba6bd09104b0768f9d0841c6a38e06df010e460792`.
Approved plan hash remains724b35c3bbdec9f30a35eee3f4310fe188bda5cf6343b3e1f582c405329b79cc.
Earlier “running”/unchecked entries above are historical; final saved results now read:

- SQLite full **1357 passed/691 expected PG skips**,126.01s; exact combined
  **94.04186795491144%** (4770+1070)/(4984+1226). Targeted **154/58**,9.32s.
  [Full output](/private/tmp/p3a1-sol-full-sqlite-final.txt),
  [coverage JSON](/private/tmp/p3a1-sol-sqlite-final-coverage.json).
- Owned PG17.11 focused **136 passed**, full **2048 passed**, zero skips/deselections;
  exact combined **94.10628019323671%**. [Accepted receipt](/private/tmp/p3a1-pg-handoff-refresh-a_wx_ci3/evidence.json)
  proves exact-CID/owned-anonymous-volume absence and all477 execution-input preservation.
- Saved Ruff check and format37 PASS; canonical mypy343 PASS; exact CI U2 PASS with
  U2_BASE absent. Prior protected341/old5 preservation supports accepted legacy3755/17
  reuse only. No full tests/static/U2 were rerun for this documentation-only delta.
- [Actual browser/wheel execution](/private/tmp/p3a1-browser-wheel-zbhvjw0l/evidence.json)
  PASS: configured Hatchling build, genuine offline pip wheel install and import outside
  checkout; [resource parity/all19 vectors](/private/tmp/p3a1-browser-wheel-zbhvjw0l/wheel-evidence.json).
  Wheel SHA256 c1ad4a95ba8efc6d5d341c82f31aac8af5b3a25f26fd1d2e9dae8411abae536f.
- [Chromium receipt](/private/tmp/p3a1-browser-wheel-zbhvjw0l/browser-evidence.json): two
  synthetic users through real installed create_app/lifespan/login/PKCE/session, natural
  exact-Origin/CSRF form303, four-family effects, list/detail/pagination/escaping,
  bad-CSRF403 and tenant404 PASS. Positive consoles empty; expected403/404 negative
  resource errors retained. [Cleanup](/private/tmp/p3a1-browser-wheel-zbhvjw0l/browser-cleanup.json)
  proves owned browser/Chromium and loopback listeners absent. This is synthetic upstream
  browser evidence, not real Google/native host proof or additional server-log coverage.

Failure history remains above: initial red suites were repaired; the first unsafe PG
runner draft was **never executed** and superseded. The first reviewed H-pattern handoff
at `/private/tmp/p3a1-pg-handoff-o9ep2sl2` failed **before Docker create** because the
expected reviewer-log re-review append changed one frozen hash; tests[] and
no-owned-container-found were retained. Its history was not overwritten. The fresh
reviewer-hash-bound handoff then passed as recorded above. Prior graph “no writes”
wording is corrected: the earlier query unexpectedly changed last_query_stamp because
it ran from the repo with --root rather than the external copy as cwd. This docs task
leaves that existing stamp untouched; graph stale, no graph query/write/restore now.

Only PROGRESS.md, MVP_STATUS.md, README.md and this coder log changed for closeout.
Current status: private workspace FOUNDATION source built/reviewed/local gates PASS,
pending reviewed local commit. Auth closeout is already d006f7f2179d2b074ae836da0162859895b9651c.
No complete P3a/MVP/collaboration/native-host/live0009 claim. Before human workspace
validation: separately reviewed owned0009 handoff; then separately planned/reviewed
P3a2 invitations/human acceptance/membership, agent scoping, task/review/domain MCP/A2A
and two-human/two-agent loop. Public HTTPS/native ChatGPT/logout redirect stay DEFERRED;
no deadline or waived roadmap/bridge/conformance/security requirement.

No live DB/process/provider/configuration change or forbidden-file access. Source0009
can change existing0008 dynamic readiness to503 without restart; no live health claim.
Known-file metadata work needed no new graph orientation. Source41, protected341, old5,
approved plan and existing graph stamp are checked unchanged; whitespace checked.
Status-delta independent review remains next. No stage/commit/branch/push occurred.
