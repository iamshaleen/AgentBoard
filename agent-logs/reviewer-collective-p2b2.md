# P2B2a independent finished-work review

2026-10-30. Verdict: **APPROVE_WITH_GAPS (PostgreSQL / canonical U2)**. No required implementation changes found in this bounded independent review. This approves the dormant persistence slice with the stated gaps; it does not close both-dialect acceptance or authorize runtime handoff.

## Authority, role and method

Directly assigned independent finished-work reviewer by the user/parent, not implementation or orchestration. Requested model: `gpt-6.1-sol`; independent runtime model attestation is unavailable. No assertion that a different model was selected, and no invented attestation gate. No children or concurrent correlated agents.

Read repository AGENTS.md, exact approved plan `docs/collective/PLAN_P2B2_oauth.md`, separate R2 APPROVE `agent-logs/plan-reviewer-collective-p2b2-r2.md`, and coder receipt `agent-logs/coder-collective-p2b2.md`. Plan SHA256 verified: `ce16ef5f03c0e5c2403bd0ebaf2f65cebf80d25762f80c59aca10b6677fbbe98`. The stale NOT APPROVED text in the plan is superseded by the separate exact-hash R2 receipt.

Applied installed Codex gstack `/review` (including the shared preamble and the actual `gstack/review/checklist.md`, critical then informational passes), `/qa-only` functional scope/exploratory/native-tool guidance, and Supabase PostgreSQL best-practices primary-key/index guidance. Initial checklist lookup beside the generated alias was absent; resolved and read the real checklist under `gstack/review/` before concluding review. User restrictions override stateful skill startup, global telemetry, network/fetch, additional artifacts, agents, fixes and publication. No fresh install-health claim. Only this receipt may be written; native test fixture temporary state is isolated. No product edits or self approval.

Graph orientation before raw repository searches: repo `.graphify_python` interpreter, `-m graphify query "OAuthClient" --budget 2500`, cwd `/private/tmp/agents-rules-query-408mfmbb`. Exit0, `No matching nodes found.` Named current source and narrow caller searches were therefore required. Repo report dated 2026-10-30, built from `833af335`; manifest is per-file metadata. Snapshot is stale and source wins. No graph writes, rebuild or save-result; **graph stale**. Memory registry lookup had no relevant P2B2/OAuthClient hits; no memory-derived facts used.

## Pre-probe charter

Surface: offline Python functional/fixture checks only. Inputs: exact seven implementation/test files and two status documents in the coder manifest, full installed SDK model, actual model-registration/migration/startup callers and isolated fixture definitions. All nine manifest hashes and all five Figma preservation hashes match before probing. HEAD `cd72d3b2e772da793a9b3d34efc69e153dac8665`.

Contracts: accepted full SDK JSON dumps survive conversion and SQLite reload; raw malformed/cyclic/coercive/secret metadata fails with fixed ValueError and no cause/context; detached nested trees; actual constraints and rollback; additive 0003→0004→0003→0004 preserves all seven prior tables; correct names/single head/drift; unchanged routes and absent OAuth/discovery/MCP paths; import/subprocess boundaries. Risk: silent metadata loss, unsanitized errors or prior-state damage. Expect focused pytest exit0 with explicit PG skips, never PG acceptance. Entrypoint: existing `.venv/bin/python -B -m pytest` with test URL removed, bytecode/cache writes disabled, native isolated fixtures. Timeout: 60 seconds for this finite five-file command; stop on completion or timeout. No full Collective/frozen AgentBoard rerun. Prior full/static checks are attributed coder evidence bound to matching source hashes, not independently rerun claims.

Additional static contracts: exact migration naming/parent, no runtime converter callers, product-freeze/graph-pin/untracked checks and expected canonical U2 legacy instruction-pin failure. No live DB, env-file/session/key/server inspection or mutation; no network, dependency operations, new service, Docker lifecycle operation, CI/pin edit, branch, commit or push. PostgreSQL NOT RUN under current authority.

## Finished-work findings and scope audit

**No concrete product defects or required changes found.** All seven source/test files and both status documents were read in full for new files or full changed hunks for existing files. Scope is clean against the exact approved plan. All six numbered deliverables are present; PostgreSQL execution remains partial and canonical U2 remains failed as disclosed, not silently waived.

1. `models/oauth.py` and `models/__init__.py`: Text sole identity/PK, nonempty named check, JSON `none_as_null=True`, nonnull UTC timestamp with Python default. Payload avoids DeclarativeBase.metadata collision. Default repr reveals no metadata. No extra FK/index/credential storage.
2. `auth/oauth_clients.py`: raw original JWKS validated before SDK dump; exact built-in JSON types/string keys, finite floats, ancestor-cycle rejection, shared-child detachment, recursive private-key rejection. Reads walk the entire raw row before SDK validation; embedded identity, nonnull secret, unknown/discarded/noncanonical fields are rejected. Full JSON dump comparison preserves types/defaults/URL spelling for accepted records. Raises occur after handlers, detaching caught SDK/payload exception cause/context; no logging, URL fetch, transaction or principal side effects. Installed full SDK model, rather than narrower request metadata, was checked directly.
3. `0004_oauth_clients.py`: explicit revision0004/parent0003, no branches/dependencies; table/type/constraint names match ORM convention (`pk_ac_oauth_clients`, `ck_ac_oauth_clients_client_id_nonempty`). Upgrade only creates this table; downgrade only drops it. Existing 0001–0003 unchanged. No prior-table updates, seed, upsert or migration-time repair. Sole PK serves the only planned lookup; no speculative indexes needed.
4. `test_oauth_clients.py`: accepted SDK fields/defaults/redirect variants roundtrip through a migrated SQLite reload; raw malformed/coercive/cyclic/deep/shared data, private JWKS/secrets, normalization, detachment, repr, constraints, failed-transaction recovery and explicit rollback are covered. Conversion sanitization is not falsely extended to raw driver exceptions.
5. `test_migrations.py` and `test_app_edge.py`: seven-table full-column preservation across upgrade/downgrade/re-upgrade, idempotence, head/parent/names/drift; historic0003 test still exercises0003 and now expects exactly the one additive missing table. The sole startup diagnostic wording change does not weaken its guard. Fixed route/method inventory includes non-OpenAPI routes; real synthetic ASGI requests exercise absent OAuth/discovery/MCP GET/POST paths and404/no-store errors. No live app/browser acceptance claim.
6. Status docs accurately describe the persistence-only capability, prior attributed runtime facts, pending independent review at coder handoff, PG gap and known U2 failure. Parent owns subsequent status updates. No broader phase completion claimed.

Caller audit: narrow searches for `OAuthClient`, `oauth_clients`, `ac_oauth_clients` found only model registration, the pure module, migration and named tests; no app/provider/routes/CLI converter consumer exists. Read actual model-registration/migration env, `migrations/__init__.py`, `db.py`, app `_lifespan`/`create_app`/`readyz`, admin `db-check`/`db-upgrade`, and the subprocess boundary probe. Head discovery is dynamic; startup/readiness rejects0003 after new head0004 without automatic migration. The unchanged admin upgrade remains explicit. Synthetic preservation evidence is not proof of live table values or live health.

## Fresh finite verification

Functional scope only; Python3.13 existing venv; synthetic temporary SQLite stores and in-process ASGI/mock auth transport. No browser. Total session elapsed: unmeasured. One five-file pytest invocation, guarded by `subprocess.run(..., timeout=60)`, completed normally; reported test duration2.48s (not a measured total session or guard duration). No exploratory follow-up test chain or fixes; no second suite run.

Exact child command, worktree cwd:

```sh
env -u COLLECTIVE_TEST_DATABASE_URL PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest tests_collective/test_oauth_clients.py tests_collective/test_migrations.py tests_collective/test_app_edge.py tests_collective/test_import_boundary.py tests_collective/test_boundary_subprocess.py -q -p no:cacheprovider
```

Environment removal/assignment above was performed in the Python subprocess environment, not the user's shell or private config. Captured stdout:

```text
....ssss...............................................s..ss.s..s.s...ss [ 60%]
....s.s..............................s.s.s......                         [100%]
103 passed, 17 skipped in 2.48s
```

Exit0; stderr empty. SQLite conversion/storage/constraints/rollback/migration/public-boundary/import/subprocess contracts pass. All17 skips are PostgreSQL-dependent coverage; **PG NOT RUN**. No server inspection or provisioning attempted. Parent's reported unavailable service/URL and cached image are availability context only, not fresh DB evidence.

Prior accepted coder checks: focused103/17, full553/66 with95.46% coverage, Ruff check/format and strict mypy pass on291 files. Verified their manifest still matches consumed source/status bytes; the receipt is the evidence source for those prior results. Full coverage/static results were not independently rerun or claimed as fresh execution. No full frozen AgentBoard or whole Collective suite repeated.

## Canonical U2 and preservation

Read `.github/workflows/ci.yml` and extracted its exact canonical body for fresh read-only execution, with U2_BASE removed from the child environment so the unchanged default applies:

```sh
git diff --exit-code --stat "${U2_BASE:-9f1069e}" -- \
  src/agentboard tests examples docs AGENTS.md README.md \
  ':(exclude)docs/collective' ':(exclude)docs/PLAN_agents_collective.md' \
  ':(exclude)docs/AgentBoard collaborative agent protocol.md' \
  ':(exclude)AGENTS.md' ':(exclude)docs/PLAN_graphify_agents_collective.md' \
&& git diff --exit-code --stat d18b628 -- AGENTS.md \
&& git diff --exit-code --stat 66aa0fe -- docs/PLAN_graphify_agents_collective.md \
&& test -z "$(git ls-files --others --exclude-standard -- src/agentboard tests examples docs AGENTS.md README.md \
  ':(exclude)docs/collective' ':(exclude)docs/PLAN_agents_collective.md' \
  ':(exclude)docs/AgentBoard collaborative agent protocol.md')"
```

Exit1, stderr empty. Exact stdout:

```text
 AGENTS.md | 20 ++++++++++----------
 1 file changed, 10 insertions(+), 10 deletions(-)
```

Expected known failure at legacy d18b628 after user-approved cd72d3b instruction change. Canonical U2 is **NOT GREEN**. Separately executed the exact first product diff, graph-plan comparison and final untracked guard: each exit0, stdout/stderr empty. `git diff --exit-code --stat HEAD -- graphify-out` and `git diff --check`: each exit0, stdout/stderr empty. No CI, pin or main-plan edit.

Final preservation verification recomputed all nine implementation/status and all five Figma hashes: all match the pre-review/coder values below. Git status differs from initial inventory only by this new reviewer receipt. HEAD/branch unchanged: `cd72d3b2e772da793a9b3d34efc69e153dac8665`, `claude/project-pivot-plan-2afb77`.

```text
c0ac2c4b140836cb5ea809f892d4f722a4467d7457fa661d7b3fa429000fbf15  src/agents_collective/models/oauth.py
06f9d9293ea69298a6e64c9b0a2542f743ce7156f0a0a09a02a9c58c02696d38  src/agents_collective/models/__init__.py
dddaa5a2a7a08534ae82da8a354d86defde1b248125427a8461ce3b22a7538d2  src/agents_collective/auth/oauth_clients.py
d24d193d4077cf44e3d340086d6716d56b3451c72a1cd4796600ed66a5a086c9  src/agents_collective/migrations/versions/0004_oauth_clients.py
4f7d5f35c9514a5578154b4de738a44b8d63fb18d8f26a65fb0a85c165e5fee9  tests_collective/test_oauth_clients.py
cd7f6e397149a0ed29fa7157caa422300029720724f5b6e55bf20e0274ae907c  tests_collective/test_migrations.py
ce31fd2d2ea35c868665179daab5b6d5d2af44610e1fd28cd1c20bf172560ca3  tests_collective/test_app_edge.py
77b8045cc31d91faa6a310247c376a44f675bfc200c9760720ebec201c75841a  docs/collective/PROGRESS.md
fed05d0f7749bcb02763b06653efd1a6647c51d76c6b405d41c4bae580132a7d  docs/collective/WORKING_MEMORY.md
e31a79da82ec906a0f6782295b8d7ae74d3de1b726dd4ba96e916cd57f1c5b70  agent-logs/coder-figma-agents-collective.md
63b6d92d183e872f4aee85474d6ea779345319a859acd3e8f4d535a787b0d1bd  agent-logs/plan-reviewer-figma-agents-collective-r2.md
8dca17a1340093cbb6c57ead59a644a5a5a9cae1e081f39d787c9a9c0b915e29  agent-logs/plan-reviewer-figma-agents-collective.md
5f4666cfffb21b7fdce88e35bea50db0bcfd6acde74d3a65215db4493dad5070  agent-logs/planner-figma-agents-collective.md
60bb0541c85f1b0a3e37a68245928b62360109765846152706166c84003224be  docs/collective/PLAN_figma_wireframes.md
```

Additional evidence SHA256:

```text
67e311e29dc172b29d8dfaf41873736ecf65de6d7d40d2e0a848227b57b0f1d3  AGENTS.md
6e5c26d1555266ae51162e4dc9bc58e3a5ce3bd0c9b89808cc827f599ceac485  agent-logs/coder-collective-p2b2.md
0fd27b69b9674cbdcb0ba9b320f577edc6d9864916388c12b19d628224b4f08f  agent-logs/plan-reviewer-collective-p2b2-r2.md
899afdfa4f368e89d6672141431b6a32f839f9e38a7f0b3a6e6654cda25200e2  .venv/lib/python3.13/site-packages/mcp/shared/auth.py
```

## Remaining gates and cleanup

- PostgreSQL: separately authorize an owned disposable service/URL, then run the approved focused/full Collective commands with zero PG skips. No both-dialect verification claim.
- Canonical U2: remains failed on its known legacy instruction pin. Any pin/CI amendment belongs to the parent and separate approval; protected product freeze passes independently.
- Runtime migration/restart/native OAuth acceptance are outside this dormant slice. Existing runtime, DB, sessions and keys were not accessed or mutated. Future provider/routes/consent/token/refresh/MCP work remains unimplemented.

Only this reviewer receipt written. Pytest process completed; fixture engines disposed by existing fixtures. Native pytest temporary fixture artifacts may remain in the system temp area; no user state cleanup attempted. No product fixes/tests were created or proposed. No memory/global learning writes; no additional durable learnings beyond the recorded graph staleness and verification limits.

**DONE_WITH_CONCERNS / APPROVE_WITH_GAPS (PG/U2).** Independent review complete; no required implementation amendments identified. Parent may make final status factual from this receipt without implying PG acceptance, canonical U2 success or live handoff.
