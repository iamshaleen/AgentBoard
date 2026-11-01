# P3a2 independent finished-code review — 2026-10-31

Requested route: `gpt-6.1-sol`; runtime identity/independent attestation unavailable. Sole sequential reviewer; no children or other worker. Read live AGENTS.md. Installed gstack /review (critical then informational checklist) and /qa-only functional method applied within explicit caller restrictions. No global preamble/state/telemetry/upgrades, paid calls, network/browser/Google, actual DB, process control, implementation, staging or commit.

Graphify first: external `/private/tmp/collective-continue-query-p1bhzgud`, `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query invitations --budget 1500`, exit0, no matching nodes. Stale legacy graph is insufficient for current orientation; scoped source/diff/tests are authority. No project graph writes; graph stale after this report.

## Charters (before functional probes)

- R1/R4: sorted Users before Workspace, real owner FK and quota, fresh actor/recipient, exact historical Leave. Inspect current service/runner/default callers and run existing guarded member/session/auth tests. Expected: no partial mutation and no removal of rejoined M2. PG locking proof blocked here, never inferred from SQLite.
- R2/R3/UI: once-only exact JSON201/Accept gate; raw credential versus selected canonical hash; original-expiry/browser/login binding; fresh mounted auth/CSRF; explicit accept only; escaping/privacy/script safety. Inspect all selected source and tests; run existing synthetic mounted/continuation tests with no provider network. Browser execution deferred.
- Schema/security: additive0010, old-data/FK/check/index preservation, protected limits/audits/atomic events and actual-operation policy matrix. Run native focused SQLite migrations/service/route/security suite; inspect required missing tests.
- Static: current final source/test manifest, Ruff/format, scoped diff whitespace and canonical mypy using installed toolchain. No installs. Stop after bounded scoped checks; preserve all failures and pending acceptance gates.

Isolation: existing tests_collective guards, `_env_file=None`, unset ambient COLLECTIVE_TEST_DATABASE_URL for this run, only fresh private tmp_path SQLite stores. Python bytecode/cache redirected or disabled; no root/private/live DB. Finite command timeout 180s per focused test/static capture. No production seams or product tests authored.

Receipt root: `/private/tmp/collective-p3a2-review-th4qfbeq`. Initial manifest: `input-manifest.json` (all candidate changed/new src/agents_collective and tests_collective plus review inputs; old five Figma files and dirty graph stamp hashed only).

Review in progress; no approval or acceptance claim.

## Final disposition: REQUIRES FIXES

Functional evidence verdict **fail** (materialized by the installed /qa-only recorder). This is a bounded finished-code review of approved plan steps2–9, not full source acceptance, staging/commit approval, live0010 readiness or two-account acceptance. Three concrete implementation defects and one required security-test completeness defect remain. No fixes made.

Read full approved plan SHA256 `7f85724af83ccda8ca1022155a609135dbcad4e73631ed783c3bff906373ada9`, full separate plan-review log including its latest full-SHA APPROVE, and full coder log including core, Luna UI and final unvalidated two-line link/assertion handoff. Model routing in those logs is attribution, not independent runtime attestation. Source/test bytes override all log claims. HEAD `174f856ca634117f03ed9013951b294265f712b8`, branch `claude/project-pivot-plan-2afb77`; candidate uncommitted, index empty.

## Required findings

### F1 — [P2] Code-only visitors cannot start the displayed join login (confidence10/10)

Observed: the code-only sign-in path returns401 before provider redirect. Expected: a signed-out human with a code can authenticate, then reach fresh-cookie/CSRF code entry without joining. Evidence: `api/join.py:160` links to `/login?join=1`; `auth/login.py:119` renders `href='/auth/google?join=1'`, but `auth/login.py:184–185` requires `cookies.get(join_cookie_name(settings))` and otherwise raises Unauthorized. A code-only visitor has never staged a link, hence no JoinPending cookie. The displayed links are a dead end. Confirmed twice with existing guarded workspace_app and ASGI, no provider call (captures002/003, each302 expected versus401 actual).

Fix: make that displayed login path support no selected link, retaining the fixed return destination and ordinary admission/session checks; do not fabricate invite proof or autojoin. Reach `GET /join` code entry with fresh CSRF after successful synthetic login. Owning changes: join/login/session continuation only as necessary.

Proposed permanent test: extend `test_join_pages.py` with signed-out `/join` -> displayed login -> auth-start302 -> synthetic callback -> empty selected `/join` -> fresh CSRF code selection; no membership until explicit Accept.
Value: protects=code-only human sign-in; fails_when=join login requires a link cookie; why_new=existing callback case always stages a link; seam=none; no_claim=real Google and Chromium remain separate gates

### F2 — [P2] Cleanup invalidates an in-flight join callback (confidence10/10)

Observed: consume_pending -> ordinary cleanup -> issue_session raises Unauthorized at `auth/sessions.py:363` despite an unexpired matching browser handle. Expected: cleanup preserves the bound continuation until issuance or its original expiry. `auth/sessions.py:355` newly reloads the LoginPending row; `cleanup_auth_state:83/93` deletes every consumed row. `consume_pending:255` marks it consumed before returning. `auth/login.py:245–260` then awaits provider exchange/get_user and resolve_user before issue_session, leaving an unlocked interval. Any concurrent create_pending/consume_pending/stage_anonymous_join or normal issue_session cleanup can delete that required row; require_console_user/revoke_session also call periodic cleanup. The same cleanup predicate applies to all these ingress paths. Confirmed twice using existing guarded key_store (captures002/003); no test seam or timing sleep.

Fix: preserve consumed, unexpired join-bound login rows while their exact JoinPending continuation remains unconsumed; keep original expiry, browser binding, consumed-login replay rejection, admission lock and once-only JoinPending consumption. Do not remove the fresh revalidation in issue_session. Add this interleave to existing continuation tests; verify issuance succeeds once, subsequent issuance/consume fails, original expiry never extends, and membership remains unchanged.
Value: protects=in-flight join login across cleanup; fails_when=cleanup deletes the required consumed login; why_new=cleanup tests stop at consume and do not issue join session; seam=none; no_claim=PostgreSQL concurrency execution remains pending

### F3 — [P2] Ownership transfer requires an undiscoverable member ID (confidence9/10; source-confirmed)

Observed: transfer's form asks for a Member ID without displaying IDs or offering a member selector. Expected: the owner can select the intended active member from the rendered Members page. `api/console_members.py:211` is `"<label>Member ID <input name='member_id' required></label>"`; rows at162–170 display only escaped label/role/note. IDs occur in hidden/action attributes, so completing the normal flow requires developer tools or a manual API request. There is no successful mounted transfer test; service transfer green does not prove this UI is usable. Browser execution not claimed.

Fix: use the already-projected active, nonself workspace-local member IDs as option values with escaped labels, or render per-member transfer controls; retain explicit confirmation and server-side eligibility checks. Extend the existing mounted Members test to choose a target using rendered controls, POST it, and assert owner_user_id, both roles and one event/audit; actual keyboard/focus/browser journey remains required.
Value: protects=owner can transfer using rendered controls; fails_when=target cannot be selected from page; why_new=mounted tests never complete transfer; seam=none; no_claim=ASGI does not prove browser interaction

### F4 — [P2] Complete the required operation-level isolation matrix (confidence10/10; test/source gap)

Observed: the expanded authority test proves auth rejection, not the approved full policy matrix. `test_workspace_api.py:603–614` loops invalid/missing/admission states; all POSTs use `b"{malformed"` at714 and zero workspace/target IDs. The bearer case at647 is only `Bearer synthetic-upstream-JWT`, not a valid issued API key/OAuth bearer. Lines731/735 and registry test945 assert set equality; that cannot prove valid-cookie membership/role/target authority for each operation. `test_isolation_matrix.py:53–162` adds useful samples but does not exercise a successful mounted transfer, mounted Leave M1 -> rejoin M2 -> replay ORIGINAL POST, mounted cancel, or every mutation across foreign/left/revoked/archived and owner/admin/member/viewer target combinations. Its foreign example uses an unknown ID, rather than an existing foreign workspace. Default auth/session tests remain useful and passing, but do not fill those operation-policy cells.

Fix/test: extend the existing table-driven mounted tests with real fixture workspaces/targets, valid bodies and CSRF, each allowed/denied actor and target policy, and genuine fixture-issued API-key/OAuth bearer-only requests for every mutation/accept. Assert durable invite/use/redemption/member/note/role/owner/event/selection state, permitting only specified bounded refusal audits. Cover R4 through the original HTTP request after M2 is created. Bind each actual mounted caller to its operation; an AST union is only inventory. Retain both-dialect parametrization and no production seam. This is required step9 work, not a waived future feature or evidence that an exploit has been demonstrated.
Value: protects=mounted operation tenant and role isolation; fails_when=any route authorizes a forbidden real target; why_new=auth matrix uses invalid identity/body/IDs; seam=none; no_claim=fixture bearer isolation is not live client acceptance

## Checks executed on current final bytes

Native toolchain only; all commands/exit codes/stdout/stderr and safe decoded observations retained under the private receipt root. Guarded command time total40860ms; per-command limit180000ms; total session elapsed unmeasured. No command timed out. Stop reason: bounded review complete, required defects identified, broader gates unavailable/outside authorization.

| Capture | Command scope | Result |
|---|---|---|
|001|Installed pytest, exact19-file P3a2 focused integration list from coder handoff; PG URL explicitly unset, bytecode and cache disabled, fresh private basetemp|exit0; **493 passed,246 skipped in28.39s**. Includes final Join link/assertion.|
|002|Private `test_review_receipts.py` using existing tests_collective.conftest guards and native fixtures; no product test edits|exit1; **2 failed,2 skipped**; F1/F2 reproduced.|
|003|Exact same private command/inputs, fresh re-created owned fixtures|exit1; **2 failed,2 skipped**; same F1/F2 failures confirmed.|
|004|`static_checks.py`: Ruff check/format all34 candidate Python files; canonical mypy src tests examples tests_collective with private cache; scoped git diff --check|all exit0; Ruff pass,34 already formatted, mypy **353 source files** pass, whitespace pass.|

- [checkpoint002](/private/tmp/collective-p3a2-review-th4qfbeq/exploration-002.json): focused green led to missing continuation contracts.
- [checkpoint003](/private/tmp/collective-p3a2-review-th4qfbeq/exploration-003.json): both failures led to exact replay.
- [checkpoint004](/private/tmp/collective-p3a2-review-th4qfbeq/exploration-004.json): confirmed failures retained before final static checks.
- [Materialized evidence](/private/tmp/collective-p3a2-review-th4qfbeq/evidence.json), [annotations](/private/tmp/collective-p3a2-review-th4qfbeq/annotations.json); every capture annotated, none withheld/superseded.
- [Private reproduction helper](/private/tmp/collective-p3a2-review-th4qfbeq/test_review_receipts.py); proposal only for permanent repository tests. No source/test repair attempted.

## Plan parity and evidence limits

Reviewed all34 changed/new source/tests listed in manifest, full tracked candidate diff and untracked files, against plan2–9, plus narrowly relevant existing callers/guards. Manual gate-integrity review read every changed test hunk: historical0009 pinning and precisely new metadata exclusions have separate0010 drift/object/data checks; no blanket drift pass. Automated global gate/review helpers were not run under caller restrictions; no saved-review or exhaustive automated gate claim. No outside reviewer or child agent.

- R1 source: runner254 uses provisional lock_user=False only for transfer; member_service250–257 takes distinct sorted Users with refreshed reads before279–280 Workspace; runner286 repeats normal verifier/admission; target295 checks existing admission without a new User lock;310 performs the real owner FK update after308–309 demotion flush. Default verifier455 remains lock_user=True; consent231 and require_console_user446 preserve defaults. workspace_service.create retains User FOR UPDATE. Existing targeted verifier/disable/revoke tests pass on SQLite. Real PG barriers/FK schedules remain **PENDING**, not proven by syntax/SQLite.
- R2 source/focused: runner owner/admin+CSRF then exact bounded Accept then create quota/service;201 validated exact metadata/link/code response; list selects public fields only. JS has explicit cors/same-origin credentials/no-referrer/redirect:error/Accept JSON, exact key set and bounded canonical navigation; textContent, unknown outcome/no auto retry and disabled creation controls. Script strings do not prove execution, Origin or focus. Real Chromium **PENDING**.
- R3 source/focused: raw link and code use distinct verification domains and converge on indexed canonical link hash. Private staged type comes from verified server session, original pending expiry copied once, confirmation includes session/user/hash/role/brief version/expiry. GET/login/preview do not join. F1/F2 prevent continuation completeness. Existing tests cover replacement/brief binding, raw hash denial, handle/expiry/replay and code accept; full real-boundary/PG/browser proof is not claimed.
- R4 source/focused: leave resolves id+workspace+actor.user_id, old left row returns only member_id/changed=false; does not select newer membership. Service M1/M2 history test passes. Original mounted POST and serialized rejoin race required by step9 remain missing (F4).
- Privacy/atomicity/schema: explicit projections omit global User IDs/emails; exact peer markers, label scan/fallback and HTML escaping inspected. Workspace/Invite lock+conditional uses/cap, redemption history, bounded guess lockout/refusal audit and sole commit_with_events tail writer inspected. Focused SQLite migration preservation/drift/check/FK/index and rollback/use/slot tests pass; PG DDL compilation is static only. No new Event writer, tokens.py/db.py/contracts/AgentBoard/CI/dependency/U2 edits.

Additional planned race/fault proof must be inventoried and completed before acceptance: required revoke/expiry/workspace-state/membership interleavings and guarded-update/commit failure boundaries are not all present in the two simple final-use/final-slot races and flush fault cases. No missing coverage waived; no new production test seam proposed. Full-suite coverage will quantify rather than replace those required contracts.

## Reviewed input manifest and preservation

[Input manifest](/private/tmp/collective-p3a2-review-th4qfbeq/input-manifest.json) SHA256 `3f08a21a1154995510197c972eee1d3171e7c58caca40f60cb9031a30464bfa2`:34 candidate source/test paths plus AGENTS, approved plan, separate reviewer and full coder log, with SHA256 per file. [Final binding](/private/tmp/collective-p3a2-review-th4qfbeq/final-binding.json) confirms every reviewed input and every hash-only protected file unchanged after checks; HEAD/branch/index unchanged. This report is intentionally outside that input manifest.

Old five Figma WIP files were hashed only, no contents read; all initial hashes retained. Existing dirty graph stamp still `88d36b5a4023ff5990b46a9f92c574cf70d428385417cf6d6d790edd9d4e52b2`. Forbidden CLAUDE.md and .claude/settings.local.json were neither read nor hashed. No env/private config/actual DB read. Only this log and private scoped review receipts authored; synthetic test DBs/private caches retained under the receipt root, no process started for an app/PG service. Parent live app19752/parent19351/exec84404 untouched; no localhost request, restart, migration, readyz probe or masking.

## Exact next gates

1. Sequential approved-plan implementation fixes F1–F4 and fills required step9 race/fault/history proof; independent finished-code re-review of changed bytes. No approval to stage/commit here.
2. Full SQLite package run with combined statements+branches>=90%, unchanged exclusions/threshold; real isolated PG17 focused+full package and barrier/FK/disable/transfer/create/opposing-transfer/race execution, **zero PG skips/deselections** and same coverage gate. Missing PG here is pending, never a waived requirement. Exact CI U2 shell body with U2_BASE unset; canonical mypy/Ruff/format on final candidate.
3. Rebuilt/installed wheel outside checkout, migration/module/script/scanner-resource/import-boundary verification; actual installed-app/lifespan/storage Chromium synthetic two-human journeys, once-only201/no-JS/direct form/lost or malformed response/no retry, cors+no-referrer actual Origin/strict CSRF, canonical navigation, duplicate-flight/focus/keyboard/accessibility and ordinary nonsecret native303. Include invite paging, code and raw-link login, preview/cancel/accept, role/note/revoke/Leave/transfer and immediate access loss.
4. Independent acceptance/path/blob review and reviewed source/status local commit only after those gates; separately reviewed private0009->0010 helper/self-check and clone-upgrade/restore proof before any authorized live migration/restart. Preserve old workspace/auth/activity, fresh process/storage ownership, backups and postcommit binding; do not mask possible0009 readyz503.
5. Real two-account own-Chrome invitation/membership/access-loss validation after local handoff, or explicit HUMAN_PENDING; reviewed factual closeout. No automated result here substitutes for Google/human acceptance.

Skipped: full suites/coverage, real PG, U2/wheel, Chromium and live/human gates by checkpoint scope. Risk: required fixes and incomplete security/race proof prevent acceptance; no full APPROVE.


## 2026-11-01 — Factual local0010/manual-Chrome closeout

Parent records Nietzsche's separate independent approval of the actual local0010
handoff result, following helper/delta and clone-result reviews. This entry records
that accepted parent result and receipt evidence; it is not a new independent
review verdict. Earlier F1–F4/failed checkpoints and unsuccessful native attempts
remain chronological history. Later corrected-source/PG/static/U2 and operational
results are attributed by scope, with wheel proof still pending. Exact source/
status path/blob review before commit and external postcommit binding remain due.

Parent-accepted operational receipt: /private/tmp/collective-p3a2-stopfix-_w_h3oeu/receipt.json;
ACTUAL_MIGRATION_PASS, anonymous smoke, FRESH_RUNTIME_PASS, OWNED_READY. Accepted
app93347/parent92545 in retained session48509; keep app/session running. Parent
records independent Nietzsche result approval. No fresh runtime probe occurs here.
User-reported manual PASS: new workspace, one-use member invite, second-account
acceptance, reload membership, revocation ("All checks passed"). /join code entry
exists but was not separately reported, nor were no-JavaScript, lost-response,
leave/transfer or preview-only gating. No automated browser/screenshot/storage
proof is inferred. WHEEL_PENDING; synthetic browser harness STOPPED by user choice.
P1 CLOSED / P2 IN PROGRESS / MVP NOT READY. Agent registration/scopes, tasks/review/
domain MCP/A2A pending; public HTTPS/native compatibility and logout redirect deferred.
Documentation author: original parent-selected gpt-6.1-sol, sole worker/no children;
installed gstack /document-release functional factual/coverage/consistency workflow,
Ponytail full. No global preamble/state/telemetry/network/upgrades. Known-section
edit; no graph query. Graph stale; no graph write. No test/runtime/config/env/DB/
process action, staging or commit in this pass. Earlier history/failures preserved.
