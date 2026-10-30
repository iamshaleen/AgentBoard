# P2B1 checkpoint, graph refresh, progress and MVP snapshot

Status: DRAFT, READY FOR SEPARATE ASTRA REVIEW. 2026-10-30 Asia/Singapore.
Fixed target: this plan, not the full P2B implementation or a new product feature.
Planner assignment requests gpt-6.1-sol; exact runtime independently UNVERIFIED.
No delegation/model-selection interface exposed here; no extra CLI selector or paid call.
Only this file and agent-logs/planner-p2b1-checkpoint-mvp.md may be written now.
All execution below is proposed, subject to separate Astra approval. Local commits are
user-authorized; no push, new branch, PR, merge, deploy, spend or next-feature coding.

## Verified planning baseline

- Checkout: /Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050.
- Branch claude/project-pivot-plan-2afb77; HEAD 127d2f794c8630d421e428bd3584292e8a91f441;
  index EMPTY. P2B1 is still uncommitted. Never assume supplied cwd or old logs prove Git state.
- Fresh SHA256 comparison: all 66 accepted source/test/lock entries MATCH the coder's
  final-source-tests.json, digest 41cfadf9c386c2efd6041c44e504a0d88c9a503163fe05afd8ae25238fdb13e3.
  No source fix or full retest justified by drift. final-handoff.json has 42 paths;
  its six changed documentation hashes are the verifier's subsequent factual sync:
  docs/PLAN_agents_collective.md; docs/collective/{ARCHITECTURE,PLAN_P2B_auth,PROGRESS,README,WORKING_MEMORY}.md.
  Preserve those current versions; do not restore the older handoff documentation.
- Valid gates: plan-reviewer-collective-p2b-r2.md APPROVE steps1-8; separate
  plan-reviewer-collective-p2b-amendment1-astra.md APPROVE the exact error tuple;
  reviewer-collective-p2b1.md APPROVE; verifier-collective-p2b1.md VERIFIED local handoff.
  The plain amendment1 review explicitly ran under a different host model and is history,
  not the required Astra receipt. Preserve all model/runtime caveats and historical headers.
- Attributed acceptance on these unchanged inputs: SQLite497 pass/57 PG skips/95.29%;
  PG554 pass/0 skips/95.36%; root AgentBoard3755 pass/17 skips. Reviewer freshly ran339/46 PG
  skips plus real synthetic DB/error probes. Browser native forms and CLI proof are synthetic;
  local handoff smoke was cookie-free. None proves native OAuth/client collaboration.
- Verifier recorded schema0003, backup /private/tmp/collective-p2b1-backup-awagdsiv/agents_collective.db,
  PID48117/uv48116/session15767. Historical ownership facts, NOT re-probed in this planning stage.
  Preserve runtime, user sessions, private env/DB and backup; no process, migration or credential action.
- Root graph is the P2A snapshot:13518nodes/36087edges/74hyperedges/981communities,
  undirected storage with directional edge attributes;45baseline self-loops.
  Existing valid P1/P2A dirty outputs and deliberate cache invalidations remain intact.

## Numbered execution plan (sequential)

1. **Separate plan review.** Parent dispatches gpt-6-astra with gstack /plan-eng-review;
   only write agent-logs/plan-reviewer-p2b1-checkpoint-mvp.md, recording this plan SHA256,
   approve or required changes, runtime attestation limits and all scope exceptions.
   Planner revises only its two artifacts until approved; no implementation starts earlier.
   This planner does not approve itself. No replacement CLI/model calls if dispatch unavailable.

2. **Freshness and scope preflight.** Sol checkpoint coordinator rereads exact receipts,
   HEAD/branch/index/status and the manifest below using git --no-optional-locks.
   Recompare66 source/test/lock hashes,53 current candidate hashes, the five excluded Figma
   hashes, and retained public graph state. Stop on unexpected index changes, source drift,
   missing files, unreviewed hunks, forbidden paths or hooks requiring broader authority.
   Six status-doc differences above are expected, not source drift. Establish fresh hashes for
   the six future artifacts after their authors/reviewers finish. No blanket staging.

3. **Factual documentation writer, after step1 APPROVE.** Dispatch gpt-6.1-sol with
   /document-release (status reconciliation) and /document-generate for the new snapshot.
   Write only docs/collective/PROGRESS.md, docs/collective/WORKING_MEMORY.md,
   docs/collective/MVP_STATUS.md and agent-logs/writer-p2b1-checkpoint-mvp.md.
   PROGRESS: replace current opening/P2 table and add a short dated checkpoint/MVP link;
   make the Summary current, explicitly label old remaining-work and graph counts historical
   rather than allowing contradictory P2B-gated/P1 graph prose to read as current.
   WORKING_MEMORY: update opening, Current step and a dated Tooling diagnosis section;
   preserve historical evidence, role limits and logout204/redirect DEFERRED.
   MVP_STATUS: sections Snapshot and evidence; Built/what it does/why; Still pending;
   Dependency order and acceptance; Demo/private pilot/public beta; Effort/calendar;
   Tooling and uncertainty. Use the factual capability assessment below, not old roadmap
   text as implementation proof. No change to the roadmap's approved feature contracts.
   Before commit1 status is reviewed/uncommitted and graph stale; do not preclaim a SHA or refresh.

4. **Independent documentation verification.** Dispatch a separate gpt-6.1-sol reviewer
   with /review plus /document-release; only write agent-logs/reviewer-p2b1-checkpoint-mvp.md.
   Check all changed doc sections, exact source receipts, links, evidence attribution,
   conditional dates and tooling nuance; inspect git diff --check for those paths.
   Require fact corrections before commit. Reuse66 matching accepted hashes; do not rerun
   full product/browser/PG suites, access user DB or create tests for prose-only changes.

5. **Local product checkpoint commit1.** Sol commit-only agent loads caveman-commit for
   MESSAGE ONLY; no gstack /ship workflow fits a local-commit-only request.
   Stage the explicit59-path union below via literal paths (or an external NUL-delimited
   pathspec file), inspect cached names and complete staged diff against approvals, exclusions
   and accepted hashes. Include only paths actually dirty/untracked; already committed identical
   files need no staging. Run normal configured hooks; never bypass with --no-verify or
   silently alter hooks. A hook that would read forbidden files, write graph as a non-runner,
   create a branch/push/deploy/spend requires stop/report, not a blind bypass.
   Suggested message: feat(collective): checkpoint reviewed API credentials.
   After success write agent-logs/checkpointer-p2b1-checkpoint-mvp.md with actual commit1 SHA,
   accepted manifest digest and exclusions. That receipt belongs in commit2; avoid claiming its
   own future commit SHA or mutating the log after final indexing. If commit1 is already present
   at execution, verify tree/receipt equivalence and skip duplicate commit.

6. **Dedicated graphify-runner preflight.** Only designated gpt-6.1-sol runner may mutate
   graphify-out; load full graphify skill, references/update.md and extraction-spec.md,
   prior agent-logs/graphify-runner-collective-p2a-checkpoint.md and its durable audit.
   Its writable repo paths: graphify-out/**, agent-logs/graphify-runner-p2b1-checkpoint-mvp.md,
   and ONLY checkpoint/graph metadata in the three step3 status documents.
   Back up complete graph/cache/manifest/cost outside repo before mutation, not the whole
   worktree. Test scanner ignores before detect: root/nested CLAUDE.md and PROJECTCLAUDE.md,
   private env/config/keys/DB/WAL/SHM/backup/evidence files must never be opened/indexed.
   Public .env.collective.example is allowed but currently scanner-unclassified; do not claim
   it indexed or modify ignore/config solely to index it. No extra paid API/key lookup/install.

7. **Full incremental AST + semantic refresh.** Detect new/changed/deleted inputs safely;
   select committed checkpoint sources/docs/logs plus explicitly allowed finalized receipts/status
   delta. Exclude exact five Figma inputs and .codex/hooks.json; the previous P2A runner log is now
   an intentional selected input if safe/full, not permanently queued. Enumerate pending inputs.
   Reuse valid prompt-fingerprinted caches, preserving deliberate invalidations. Read every selected
   source completely; retain SHA256/bytes/lines/contiguous1-EOF coverage externally. Run changed-code
   AST and semantic extraction of changed docs/logs via full skill pipeline; never substitute
   AST-only graphify update CLI. Keep future OAuth/MCP/workspace concepts PLANNED.
   Serial agents by repo directive; if no dispatch available use only the graphify skill's
   native in-session semantic fallback with explicit provenance. No unapproved provider calls.

8. **Merge, export, manifest and cost.** Use same root and directed=False, preserve _src/_tgt
   semantics, source-tier replacement, and dedup=False where needed to prevent product conflation.
   Retain all unaffected node IDs, directional triples and full hyperedge records, including
   baseline duplicate hyperedge IDs (compare full-record multisets). Prune only genuine deletions;
   never prune changed paths after replacement. Honor empty/shrink guards, NO blind force.
   Explain any source-owned removal against coverage. Recluster/label/export graph.json,
   GRAPH_REPORT.md and graph.html; warn >5000nodes and use community HTML aggregation.
   Save prompt-scoped complete caches; stamp only successful outputs; leave failures queued.
   Preserve prior cost rows; append actual runs, tokens/cost measured if exposed, otherwise
   null/UNMEASURED with explicitly flagged numeric placeholders, never measured zero/free.
   Keep existing durable sidecars until proven superseded; clean only run-owned scratch.

9. **Finalize source inputs before latest generation.** After first successful integrity pass,
   runner updates the three status documents' checkpoint/graph metadata with commit1 and the
   completed bounded snapshot; writer/reviewer receipts are immutable. Finalize checkpointer
   receipt and runner log before a final incremental semantic pass over any late log/doc changes.
   The runner log distinguishes earlier-pass results from final outputs and points to
   graphify-out/checkpoint-p2b1-source-audit.json for final counts/hashes/gates; never preclaim final
   pass success. Final QA outcomes go only in generated audit or external scratch after input freeze.
   Do not edit source logs/status again after final generation. If edits are needed, repeat the
   affected pass and final freshness gates. This avoids falsely fresh late logs and recursive
   self-referential commit receipts. Unprocessed unrelated inputs remain explicitly queued.

10. **Final graph/preservation verification.** Runner uses /qa-only functional-artifact scope:
    compare13518/36087/74/981 baseline and per-product/source/test counts; verify unaffected IDs,
    directional edges/full hyperedge records; zero new dangling/missing/collapsed edges or
    cross-product import/call edges; forbidden source/cache metadata absent; cache readback and
    exact selected-input manifest freshness pass. Disclose45old self-loops; investigate source-proven
    new phantom edges in fresh derived output only, never silently change product/extractor.
    Query-smoke P2B credential symbols and PLANNED OAuth/MCP, plus unchanged AgentBoard source.
    Include all query cache writes before final output hashes. Durable audit records commit1,
    frozen source hash ledger, final output digests/counts, excluded/pending inputs, EOF/cache/cost
    provenance and warnings. Compare public-file preservation baselines, five Figma hashes and
    66 accepted source/test/lock hashes again. Stop on partial coverage, shrink refusal, provenance
    gaps or integrity regression; preserve backup rather than claiming completion.

11. **Local graph/status checkpoint commit2.** Sol commit agent stages only exact path-level
    output delta from runner's audited manifest, including valid pre-existing P1/P2A graph changes
    and invalidations, plus the three status documents and two new execution receipts:
    agent-logs/checkpointer-p2b1-checkpoint-mvp.md and
    agent-logs/graphify-runner-p2b1-checkpoint-mvp.md.
    Expected graph family: graph.json,graph.html,GRAPH_REPORT.md,.graphify_analysis.json,
    .graphify_labels.json,manifest.json,cost.json,cache/stat-index.json,cache/last_query_stamp,
    selected enumerated AST/semantic cache additions/changes/deletions,
    checkpoint-p2a-source-audit.json and new checkpoint-p2b1-source-audit.json.
    This is an output allowlist family, NOT permission to git add graphify-out wholesale.
    Inspect exact cached paths/diff and receipt hashes; no source/test/template/Figma/private
    path may appear. Preserve correct generated caches deleted intentionally; no blanket reset.
    Suggested message: chore(collective): checkpoint graph and MVP status.
    Normal hooks as in step5; after commit no source/log/status writes. Commits identify the
    consumed source snapshot rather than attempting to store their own hash in their own tree.

12. **Report and stop.** Read-only postcommit HEAD/branch/index/status, both commit stats,
    tracked graph hash and source hashes prove committed outputs match checked artifacts.
    Expected residual status is exactly five known unrelated untracked Figma paths, empty index,
    no leftover checkpoint source/docs/log/graph work. Return both actual SHAs, capability/MVP
    explanation and conditional estimate. No new feature work, background promise, native-client
    compatibility claim or deployment. If second stage fails, report commit1 and remaining dirt
    precisely; never report the full request complete or discard the first valid checkpoint.

## Exact commit1 manifest

53 existing current paths below plus exactly six future artifacts (59 paths maximum).
Hashes of existing files are in the planner log; source/test edits after these hashes invalidate
reuse. Planned authorized doc edits receive new writer/reviewer fingerprints before staging.

```text
.env.collective.example
agent-logs/coder-collective-p2b1.md
agent-logs/graphify-runner-collective-p2a-checkpoint.md
agent-logs/plan-reviewer-checkpoint-graph-p2b.md
agent-logs/plan-reviewer-collective-p2b-amendment1-astra.md
agent-logs/plan-reviewer-collective-p2b-amendment1.md
agent-logs/plan-reviewer-collective-p2b-r1.md
agent-logs/plan-reviewer-collective-p2b-r2.md
agent-logs/planner-checkpoint-graph-p2b.md
agent-logs/planner-collective-p2b.md
agent-logs/reviewer-collective-p2b1.md
agent-logs/verifier-collective-p2b1.md
docs/PLAN_agents_collective.md
docs/collective/ARCHITECTURE.md
docs/collective/PLAN_P2B_auth.md
docs/collective/PLAN_checkpoint_graph_p2b.md
docs/collective/PROGRESS.md
docs/collective/README.md
docs/collective/WORKING_MEMORY.md
src/agents_collective/admin.py
src/agents_collective/api/__init__.py
src/agents_collective/api/account.py
src/agents_collective/api/console_keys.py
src/agents_collective/app.py
src/agents_collective/auth/api_keys.py
src/agents_collective/auth/login.py
src/agents_collective/auth/principal.py
src/agents_collective/config.py
src/agents_collective/db.py
src/agents_collective/errors.py
src/agents_collective/logging.py
src/agents_collective/migrations/versions/0003_api_keys.py
src/agents_collective/models/__init__.py
src/agents_collective/models/api_keys.py
src/agents_collective/security/buckets.py
src/agents_collective/security/rate_limit.py
src/agents_collective/security/tokens.py
tests_collective/_boundary_probe.py
tests_collective/conftest.py
tests_collective/test_account_api.py
tests_collective/test_admin.py
tests_collective/test_api_keys.py
tests_collective/test_app_edge.py
tests_collective/test_boundary_subprocess.py
tests_collective/test_buckets.py
tests_collective/test_config.py
tests_collective/test_console_keys.py
tests_collective/test_db.py
tests_collective/test_errors.py
tests_collective/test_logging.py
tests_collective/test_login.py
tests_collective/test_migrations.py
tests_collective/test_principal.py
```

Six future artifacts:

```text
docs/collective/PLAN_p2b1_checkpoint_mvp.md
agent-logs/planner-p2b1-checkpoint-mvp.md
agent-logs/plan-reviewer-p2b1-checkpoint-mvp.md
docs/collective/MVP_STATUS.md
agent-logs/writer-p2b1-checkpoint-mvp.md
agent-logs/reviewer-p2b1-checkpoint-mvp.md
```

## Exclusions and preservation

Five unrelated Figma inputs (preserve byte-for-byte, untracked, unstaged):

```text
agent-logs/coder-figma-agents-collective.md
agent-logs/plan-reviewer-figma-agents-collective-r2.md
agent-logs/plan-reviewer-figma-agents-collective.md
agent-logs/planner-figma-agents-collective.md
docs/collective/PLAN_figma_wireframes.md
```

Never access forbidden instruction files; never stage private env/keys/DB/backups or temporary
acceptance/browser evidence. .env.collective.example is the reviewed public template exception.
Do not stage pyproject.toml/uv.lock just because they occur in the unchanged66-file fingerprint set.
No AgentBoard source/tests, AGENTS, global toolkit or .codex/hooks.json changes authorized.
Graph output dirt is retained for commit2, not discarded or accidentally bundled into commit1.

## Proposed factual MVP assessment (for step3, not implementation authority)

Invited groups: friends, teams, or communities using their own agents. Two humans explicitly
join one workspace and their agents coordinate shared tasks and text while each person keeps
runtime, credentials, approvals and budget. The service stores shared state; it does not run
members' agents or build a browser. Polling/inbox state does not prove work is executing.

| Built now | What it does | Why it exists / evidence limit |
|---|---|---|
| Isolated Python service, settings, DB/migrations, health, audit, redaction and limits | Safe foundation beside frozen AgentBoard | Reliable storage/security boundaries; not a collaboration product yet |
| Google identity and opaque local cookie sessions | Admitted human signs in to local console | Human ownership/admission; P2A login/logout human-confirmed, redirect deferred |
| Expiring/revocable API credentials, shared CLI and minimal owner forms | Owner issues/lists/revokes keys, one-time secret output | Service credential lifecycle; browser acceptance used synthetic identities |
| Bearer GET /v1/me | Valid key returns owner/credential plus fixed identity:read | Self-identity only; no workspace permission, agent identity or native chat connection |
| Reviewed migrations and loopback handoff0003 | Existing local app was made ready after backup | Operational checkpoint, not public HTTPS deployment or multiuser/native-client proof |

Source crosscheck: app.py::create_app mounts only account/console_keys/login routers and health;
api/account.py::me uses auth/principal.py::ApiPrincipal.permissions=(identity:read,).
models/__init__.py registers User,Identity,login/session/admission,ApiKey,Audit only;
models/events.py has Audit, no collaboration Event. mcp_server currently contains schema helper,
not a mounted transport. Generic errors/settings or roadmap model names are not implemented flows.

Pending critical path, dependency ordered (future approved feature plans required):

1. SDK-backed local OAuth2.1 authorization server and stateless MCP, resource/scope/refresh/
   revocation safety; one SDK-client round trip, then one chosen actual native chat app.
   Public HTTPS issuer/resource/callback setup is a prerequisite for the real native trial.
   Supabase stays Google identity only. Reuse already checked SDK2.3.0/Supabase research;
   current Claude/Gemini consumer-app compatibility UNVERIFIED; CLI evidence is not app evidence.
2. Workspaces, explicit human invites/acceptance, membership/roles/revocation, agent ownership and
   workspace scopes, member-only authorization. Never promote today's self-read key implicitly.
3. Tasks/claims with expiry/attempt IDs, submit/review of exact versions, text artifacts;
   shared inbox/messages/reply/polling/events and isolation/race tests. Honest offline/last activity.
4. MCP domain tools and untrusted peer-text handling; A2A core adapter/conformance if reporting
   actual A2A protocol support. An inbox exposed by MCP alone is not wire-level A2A acceptance.
   Contract/event stream and Python bridge remain P10/P11 dependencies before existing P5 staging;
   do not silently drop that binding prerequisite while describing a lean pilot.
5. Minimal host/plugin setup, public HTTPS allowed-user deployment, two humans/two agents on
   separate accounts exercising invite->join->claim->submit->message/reply->accept plus
   revocation and cross-workspace denial. Security review/remediation before opening participation;
   local unit tests and a single user's login cannot close this pilot gate.

Lean recommendation: one verified native client first, text/task coordination, minimal management
pages and the existing Python-bridge prerequisite; defer polished full console/canvas, Rust,
LLM mediator, external-agent forwarding, broad harness matrix and scale-out. This is a proposed
pilot milestone, not a rewrite of the full roadmap's P5/P6 exit gates. Those currently require
broader host/bridge acceptance; scope relaxation requires an explicit future approved plan.

| Milestone | Completion means | Remaining effort estimate |
|---|---|---|
| Local identity demo | Existing login/key self-read, reviewed and operational locally | Already built; requested checkpoint/graph bookkeeping remains |
| Native connection proof | One actual native app completes OAuth and invokes a protected MCP identity tool | 8-16 focused agent-assisted engineering/review hours, contingent on HTTPS/setup |
| Core shared work | Two members/agents, membership isolation, tasks, versions, inbox/events and MCP operations pass both DB gates | 16-28 additional focused hours |
| A2A core and trust contracts | Core adapter, untrusted-text handling and negative protocol/isolation cases verified | 10-20 additional focused hours |
| Python bridge and packaging | Contract/event stream, bridge credential safety/resume/conformance, minimal selected host setup | 14-28 additional focused hours |
| Private pilot ready | Allowed-user HTTPS setup, independent security remediation and real two-human/two-agent loop | 12-28 additional focused hours |

Total private-pilot forecast: **60-120 focused agent-assisted engineering/review hours**, roughly
**3-6 elapsed calendar weeks at approximately20 focused engineering/review hours per week**
(four focused hours on five weekdays):60/20=3 and120/20=6. Focused review time is already included
in the effort estimate. Setup, coordination and availability constrain focused throughput.
The estimate is a judgment range, not measured productivity or a commitment. The old roadmap's fixed gstack multipliers are
not used as evidence for a delivery date. Native proof alone is not the collaborative MVP.

Conditional calendar window from **2026-10-30: 2026-11-20 through 2026-12-11** for the private pilot,
assuming approximately20 focused hours per week, sufficient usage quota, approved sequential feature slices,
HTTPS/account/setup access and available testers, and no major protocol/security redesign.
Additional approval, provider/setup, quota, tester or native-client delays can extend the window;
no background work or booked deadline implied. Re-estimate after native-connection proof and first
cross-user isolated shared-task round trip. Public beta has no defensible date yet: wider native
client acceptance, operations/privacy/abuse readiness and security closeout remain additional gates.

## Tooling finding to persist after approval

Independent read-only diagnosis: /private/tmp/gstack-codex-diagnosis-nah82k3q/report.md.
Codex runtime is a distinct ~/.codex/skills/gstack folder, but bin/lib/VERSION symlink to
~/.agents/skills/gstack; both observed versions1.91.293.0. Denied temporary cache write reproduced
CHECK_FAILED line129/rc1; writable-state control succeeded. Lease permission failure exit3 was
mislabelled live-lock. Startup emitted upgrade-flow for any checker output, but actual instructions
require UPGRADE_AVAILABLE before upgrade advice. Repeated upgrade advice was unwarranted on the
recorded UNKNOWN result; restricted state writes are a plausible historical cause, exact old errno
unknown because stderr was suppressed. No fresh remote-version verification, install, upgrade or
fix occurred. Do not recommend upgrade from UNKNOWN alone; genuine missing-protocol/degraded or
proved-stale cases still follow their specific instructions. Keep this clear finding in current
PROGRESS tooling note, WORKING_MEMORY Tooling diagnosis and MVP_STATUS tooling/uncertainty.
No toolkit repair, generic upgrade recommendation or remote freshness claim in this task.

## Engineering planning checks and stop conditions

Architecture: two commits separate product source from generated graph; no new service or module.
Quality: exact hashes/paths, immutable approvals, known model caveats, no blind staging/hook bypass.
Tests: reuse matched accepted evidence; writer/reviewer diff/link checks then graph artifact integrity
and final Git/source preservation. No new tests, product retest or live session replay for bookkeeping.
Performance: changed-source extraction/cache reuse; preserve full semantic coverage, warn/aggregate
large HTML; actual usage unmeasured unless tools expose it, no invented cost/speedup.
Critical failure flow: drift -> stop/review; commit1 failure -> no graph execution; graph failure ->
preserve commit1+backup and dirty outputs; commit2 failure -> report partial checkpoint, no cleanup
that loses work. New migration numbering is NOT planned from the stale roadmap's old0003 placeholder:
0003 now belongs to API keys; future feature planners allocate from the actual migration head.
Graph remains stale after this planning-only stage. Separate Astra approval is pending.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| plan-eng-review planning framework | User plan-only dispatch | Bound commits, graph provenance and factual MVP estimate | 1 planner pass | READY FOR ASTRA REVIEW, NOT APPROVED | No independent review or saved gstack clearance claimed |

VERDICT: PLANNER DRAFT READY FOR SEPARATE ASTRA REVIEW.
OUTSIDE COVERAGE: none; no extra CLI/model/paid calls authorized.
**UNRESOLVED DECISIONS:**
- Separate Astra review of this exact plan; later feature scope, deployment and compatibility gates remain future work.


## Amendment 1 — pending Astra review: protected basename exclusion

Status: PENDING SEPARATE ASTRA APPROVAL; planning only, 2026-10-30 Asia/Singapore.
This appended amendment changes only the step6 ignore safety remedy and the related
step11 exact-path allowlist. Original plan/history above remain intact; its R2 approval
bound SHA256 ee61f76463fb66c35e79788aaca62725eefb6ab940f2c8f101fa2af8e58ec02f,
not this newly amended plan. Requested planning role gpt-6.1-sol; actual runtime
independently UNVERIFIED. No independent review/self-approval is claimed.

ISSUE-001 checkpoint: product commit833af3359ebaf79721e9750501b1b68dfcfb0b25
remains valid. Runner stopped before detect: effective exclusion accepts the protected
PROJECTCLAUDE.md basename at root/nested/deep paths, while CLAUDE.md is excluded.
No forbidden contents were opened. All1337 graph files matched the external backup;
66accepted source/test/lock hashes and59product-commit files matched. Graph generation,
metadata updates and final freshness gates have NOT run. Retained evidence:
/private/tmp/graphify-p2b1-checkpoint-vfufakn9/{ignore-probes.json,preservation.json,qa/evidence.json}.
The blocked inventory there is NOT a stage2-ready manifest.

1. **Separate bounded review before execution.** Parent dispatches the requested
   gpt-6-astra reviewer with gstack /plan-eng-review, scoped to this amendment and
   its effects on original steps6–11. Reviewer writes ONLY
   agent-logs/plan-reviewer-p2b1-checkpoint-mvp-amendment1.md with the full current
   amended-plan SHA256, actual model attestation limits, APPROVE or required changes,
   and explicit findings on preservation, scanner safety and final commit coverage.
   Planner revises only this appended section and own runner-log planning entry until
   approved. No extra CLI model selection, provider call, subagent or self-approval.
   The parent handles the separate reviewer delegation; this planning invocation stops
   after returning the amendment. No ignore edit or graph generation before fresh APPROVE.

2. **Extend runner write authority by exactly one persistent policy line, after approval.**
   In root .graphifyignore, existing section `# Forbidden instruction basename, at every depth.`,
   append exactly the literal basename pattern `PROJECTCLAUDE.md` immediately after
   the existing `CLAUDE.md` line. Preserve every existing byte/rule, including /AGENTS.md
   and /.claude/settings.local.json; add only `PROJECTCLAUDE.md` plus its newline.
   No leading slash, glob broadening, negation, removal, weakening or unrelated formatting.
   This approved step explicitly authorizes the designated graphify-runner to write that
   one line as part of step6 preflight. Use the persistent policy, without a hidden
   per-run extra_excludes override. No other config, product source/test, private state,
   runtime, dependency or toolkit repair is authorized.

3. **Preservation and backup before the policy edit or scanning.** Verify actual HEAD833af33,
   empty index, approved amended-plan/reviewer hashes, accepted66 and five Figma hashes.
   Retain complete /private/tmp/graphify-p2b1-checkpoint-vfufakn9/graphify-out backup and
   initial status/deletion inventory. It may be reused only after exact current-to-backup
   graph file-set and SHA256 equivalence; otherwise preserve it and create a fresh external
   full graph/cache/manifest/cost backup, documenting drift and stopping on unexplained changes.
   Record pre/post .graphifyignore bytes and SHA256, prove the sole line addition, and keep
   original plan prefix unchanged. Rebaseline authorized deltas explicitly: this appended
   plan amendment, the separate review receipt, the one policy line and own runner log;
   preserve original status-metadata allowances and all other public/private/Figma boundaries.
   Do not excuse unrelated drift through a blanket new baseline. Record provenance in own
   runner log and final generated checkpoint-p2b1-source-audit.json.

4. **Re-run pathname-only preflight BEFORE detect or word counts.** Use installed
   graphify.detect._load_graphifyignore and _is_scan_ignored, with actual root, effective
   nested rules and explicit-ignore handling for both tracked and untracked paths.
   Test CLAUDE.md and PROJECTCLAUDE.md individually at root, nested/ and a/b/;
   require each to be excluded before any classification/content/word-count read.
   Inventory actual filenames through Git path listings and safe directory entries,
   without opening forbidden contents, following symlinks, or entering private/credential/
   DB/runtime trees. Check every encountered protected basename against effective rules;
   report actual pathnames or zero matches honestly, plus excluded/unreachable subtree
   limits. An incomplete safety gate is not PASS. Retain private env/config/key/DB/WAL/SHM/
   backup/temp exclusions and public.env.collective.example exception; supported public
   source positive controls must remain admissible. Any failure stops again for review.

5. **Resume the full previously approved steps7–10 unchanged after gates pass.**
   No AST-only shortcut, force/shrink bypass, global extractor fix or new paid call.
   Select the latest amended PLAN_p2b1_checkpoint_mvp.md, finalized amendment-review
   receipt and finalized checkpoint logs/status versions for full semantic indexing.
   Include .graphifyignore in policy provenance and classify it through the actual
   scanner: if supported, process with its real type; if unclassified/unsupported,
   record its exact policy hash and classification outside the indexed-input set.
   Never invent a semantic/AST cache result or manifest stamp for unsupported config.
   Preserve PLANNED future features, source-tier ownership, unaffected directional triples
   and full hyperedge-record multisets, existing valid graph dirt/cache invalidations,
   privacy exclusions, pending queue, cost honesty and all original functional QA gates.

6. **Keep the original step9 source-finalization order.** First successful integrity
   pass permits checkpoint/graph metadata updates to the original three status docs;
   preserve MVP capabilities/table and conditional60–120hours/20h-week/Nov20–Dec11 forecast.
   Finalize own runner source log and all selected receipts before the final affected
   semantic pass. Checkpointer receipt remains immutable. Amended plan and review receipt
   must be their latest finalized versions in the same EOF/hash/cache/manifest freshness
   audit. No source/log/status/policy/plan/review edits after final generation; a necessary
   later edit requires repeating its affected pass and freshness gates. Final results go
   only in generated audit/external evidence, avoiding self-reference and preclaimed success.

7. **Extend step11 commit2 exact-path allowlist; no staging in this invocation.**
   In addition to all original exact audited graph outputs/deletions, the three status
   documents and both checkpointer/runner execution receipts, explicitly include:
   `.graphifyignore`, `docs/collective/PLAN_p2b1_checkpoint_mvp.md`, and
   `agent-logs/plan-reviewer-p2b1-checkpoint-mvp-amendment1.md`.
   The runner's eventual external FINAL path-level manifest must enumerate these actual
   deltas with SHA256 or deletion markers alongside all valid pre-existing graph deltas.
   No blanket stage; no source/tests/Figma/private inputs in commit2. Commit2 consumes
   product833af33 plus approved later working policy/plan/receipt/status metadata; do not
   claim these later changes were inside833af33. These additions close the dirty-plan/
   policy/review-receipt gap after commit2. Parent's separate authorized committer handles
   step11, normal hooks and exact cached-diff checks; runner never stages or commits.

8. **Acceptance and stopping point.** Amendment approval authorizes only this necessary
   safety correction and original pipeline, not product features or toolkit changes.
   Require exact one-line policy diff, root/nested/deep predicate and actual-name inventory
   evidence, preservation exceptions limited as above, unchanged full extraction/freeze/
   final QA contracts, and stage2 manifest coverage of all three newly allowed paths.
   Missing/stale Astra approval, wider policy diff, unexpected source/index drift or failed
   safety/integrity gate stops execution, preserving valid product commit and backups.
   Current planning deliverable is ready for review only; graph remains stale/blocked.

### Amendment 1 planning checks

Architecture: reuse existing scanner policy, no new classes/services or infrastructure.
Quality: one persistent basename line, append-only plan/history, independent fresh review.
Tests: existing predicate probes and pathname inventory; no product tests or new dependencies.
Performance: full incremental pipeline/cache reuse unchanged; no new scan before safety PASS.
Only this plan and agent-logs/graphify-runner-p2b1-checkpoint-mvp.md change in this planning step.
Applied gstack /plan-eng-review framework for bounded planning, not independent review.
Stateful startup/telemetry/logging and extra voices omitted under explicit caller limits.
No graphify orientation query needed for these known files; no query cache stamp written.

VERDICT: AMENDMENT 1 READY FOR SEPARATE ASTRA REVIEW; NOT APPROVED OR EXECUTED.
**UNRESOLVED DECISIONS:**
- Separate gpt-6-astra approval of this exact amended-plan digest before the one-line policy edit.
