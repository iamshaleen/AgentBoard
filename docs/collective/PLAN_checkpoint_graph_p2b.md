# Checkpoint commit → graph refresh → P2B planning

Status: DRAFT — READY FOR ASTRA REVIEW; no execution or approval claimed. Date: 2026-10-29.
Planner role requested: GPT-6.1 Sol; host identifies GPT-6, exact runtime model independently unverified.
Baseline: `eca425f0f4c701f1181017aeda66c3dc2e782b51`, branch `claude/project-pivot-plan-2afb77`.
Only this plan and `agent-logs/planner-checkpoint-graph-p2b.md` are writable in this planning stage.
Applied gstack `/plan-eng-review` scope/architecture/quality/test/performance planning checks; separate Astra review remains pending.
Read full installed graphify skill and references/update.md. Known paths suffice; no query/stamp or graph writes.

## Numbered execution plan (future stages; sequential)
1. Separate GPT-6 Astra agent reviews this exact numbered plan with `/plan-eng-review`; record verdict and plan SHA256 in its own approved log. Revise/review until APPROVE. No coding or execution before approval.
2. Commit-only Sol agent rechecks HEAD/branch, `GIT_OPTIONAL_LOCKS=0` status, approved receipts, exact path set and fingerprints below; stop on unexpected index state, drift, missing evidence or new paths. No blanket staging, new branch, push, PR, merge or `/ship`.
3. Stage only the 55 explicit checkpoint paths below after approval, inspect cached name list/diff against that manifest and exclusions, then create one local checkpoint commit. Load caveman-commit for MESSAGE ONLY; it authorizes no Git operation. Record resulting SHA and retained dirty exclusions in a separately authorized stage log.
4. Designated graphify-runner alone executes installed `/graphify . --update` FULL skill pipeline, after commit success; never substitute the AST-only CLI rebuild. Its repository writes are limited to `graphify-out/`, its own authorized log and explicitly approved status metadata paths (none granted here).
5. Before scan or mutations, runner makes full backup outside worktree, captures graph/cache/manifest/cost and safe source SHA256 baselines, reads prior P1 runner audit, and tests ignore filtering before any forbidden contents could be opened. Preserve PID3767/session14492 and private env/DB without reading their contents.
6. Runner detects incremental delta against existing manifest, distinguishes committed sources from excluded pending work, and enumerates selected new/changed/deleted inputs. Reuse valid P1 outputs, prompt-fingerprinted caches and intentional invalidations; never resurrect forbidden/partial caches or stamp unrelated queued work.
7. Run changed-code AST plus full semantic extraction for selected changed docs/logs/config; load extraction-spec.md and follow skill dispatch pipeline. No paid external APIs. Require per-source SHA256/bytes/lines/contiguous EOF coverage; planned P2B concepts remain PLANNED. Never mark a partial read complete.
8. Use matching root/direction/source identities, prompt fingerprint and allowed_source_files in semantic cache read/write. Replace only re-extracted source contributions; prune genuine deletions/exclusions, preserve unaffected nodes, directional edges and valid hyperedges; dedup must not conflate the two products.
9. Stamp only successfully completed outputs, clear failed semantic stamps, keep untouched manifest entries and queue unprocessed inputs. Regenerate clustering, labels, report and HTML from merged graph; honor empty/shrink guards with NO force override. Stop for review if shrinking is refused.
10. Append honest actual-run cost audit preserving history: measured tokens/cost when exposed, otherwise null/unavailable with explicit placeholder flags; zero numeric schema placeholders are not measured free work. No external paid API calls or key lookup.
11. Validate final integrity/counts and diff against backup; report nodes/edges/hyperedges/communities and per-product/source/test counts, retained unaffected identities, endpoint validity, forbidden-source/cache absence, cross-product import/call absence, self-loop delta, manifest/cache freshness and query smoke checks. Use copied graph for any queries that write stamps outside approved runner scope.
12. Runner records committed input SHA, selected source hashes, cache hits/misses, warnings, unprocessed exclusions and final snapshot boundary. Preserve unrelated edits; clean only run-owned intermediates. Stop if ignore changes outside scope are required; obtain a numbered approved correction plan first.
13. Only after successful refresh, separate Sol agent performs current official Supabase/MCP technical research using applicable Supabase and gstack browsing skills, then creates a numbered P2B plan with exact files/callers/tests. Separate Astra `/plan-eng-review` approval precedes coding. No P2B architecture is selected here.

## Exact first product checkpoint manifest (55 paths; no globs)
Each listed path is included as its whole reviewed current file; hashes are recorded in the planner log. Existing committed files outside this list need no staging.

### P1 closeout / reviewed guard and exclusion correction
- `.github/workflows/ci.yml`
- `.graphifyignore`
- `agent-logs/coder-agents-collective-p1-fixes.md`
- `agent-logs/planner-collective-p1-closeout.md`
- `agent-logs/reviewer-collective-p1-closeout.md`
- `agent-logs/verifier-collective-p1-closeout.md`
- `agent-logs/graphify-runner-collective-p1-closeout.md`

### P2A and logout product / tests
- `.env.collective.example`
- `src/agents_collective/app.py`
- `src/agents_collective/config.py`
- `src/agents_collective/logging.py`
- `src/agents_collective/models/__init__.py`
- `src/agents_collective/auth/__init__.py`
- `src/agents_collective/auth/login.py`
- `src/agents_collective/auth/sessions.py`
- `src/agents_collective/auth/supabase.py`
- `src/agents_collective/migrations/versions/0002_hosted_login.py`
- `src/agents_collective/models/auth.py`
- `src/agents_collective/models/identity.py`
- `src/agents_collective/security/csrf.py`
- `src/agents_collective/security/rate_limit.py`
- `tests_collective/conftest.py`
- `tests_collective/test_app_edge.py`
- `tests_collective/test_config.py`
- `tests_collective/test_logging.py`
- `tests_collective/test_migrations.py`
- `tests_collective/test_csrf.py`
- `tests_collective/test_login.py`
- `tests_collective/test_models_identity.py`
- `tests_collective/test_rate_limit.py`
- `tests_collective/test_sessions.py`
- `tests_collective/test_supabase_auth.py`

### Approved product documentation / status
- `docs/PLAN_agents_collective.md`
- `docs/collective/ARCHITECTURE.md`
- `docs/collective/PROGRESS.md`
- `docs/collective/README.md`
- `docs/collective/UPDATE_2026-10-28_1930.md`
- `docs/collective/WORKING_MEMORY.md`
- `docs/collective/PLAN_P2_supabase.md`
- `docs/collective/PLAN_P2A_review_fixes.md`
- `docs/collective/PLAN_logout_csrf_fix.md`

### P2A and logout planning / review / implementation evidence
- `agent-logs/planner-collective-p2.md`
- `agent-logs/plan-reviewer-collective-p2-r1.md`
- `agent-logs/plan-reviewer-collective-p2-r2.md`
- `agent-logs/coder-collective-p2a.md`
- `agent-logs/reviewer-collective-p2a.md`
- `agent-logs/plan-reviewer-collective-p2a-fixes-r1.md`
- `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md`
- `agent-logs/coder-collective-p2a-review-fixes.md`
- `agent-logs/reviewer-collective-p2a-fixes.md`
- `agent-logs/verifier-collective-p2a-local.md`
- `agent-logs/planner-logout-csrf.md`
- `agent-logs/plan-reviewer-logout-csrf.md`
- `agent-logs/implementer-logout-csrf.md`
- `agent-logs/reviewer-logout-csrf.md`

## Exclusions and evidence gates
- Preserve/exclude all `graphify-out/` outputs/cache changes from the first product commit; the P1 runner log is evidence, not permission to stage graph outputs.
- Preserve/exclude `docs/collective/PLAN_figma_wireframes.md`, `agent-logs/coder-figma-agents-collective.md`, `agent-logs/planner-figma-agents-collective.md`, `agent-logs/plan-reviewer-figma-agents-collective.md`, `agent-logs/plan-reviewer-figma-agents-collective-r2.md`.
- Exclude private env/DB, local settings, secrets, scratch/evidence caches, forbidden CLAUDE.md at every depth; never read their contents. `.env.collective.example` is the reviewed public template exception.
- Exclude these two planner artifacts and future checkpoint/Astra/runner logs from the first product manifest unless a separately reviewed exact amendment authorizes them. Do not use directory staging.
- P1 CI/U2 approval: reviewer-collective-p1-closeout.md L43–54; retain default 9f1069e, tracked pin exceptions d18b628/66aa0fe, unchanged untracked guard/full history. `.graphifyignore` only adds forbidden basename, evidenced by P1 runner preparation. No additional CI correction is evidenced or planned.
- P2A F1–F5 approval: reviewer-collective-p2a-fixes.md; logout approval: reviewer-logout-csrf.md. 376 passed/0 skips/94.71% is attributed prior acceptance, not rerun. Three final logout source/test hashes match that review.
- Human Google login/logout confirmation is supplied user evidence; existing logs predate latest human logout confirmation. Logout redirect remains DEFERRED; retain existing 204 behavior. P1 CLOSED; P2 IN PROGRESS; P2B gated.
- P1 graph baseline: 13,116 nodes / 35,157 edges / 77 hyperedges / 983 communities; AgentBoard source 2,705, Collective source 256/tests275; 45 old self-loops, zero forbidden/dangling/cross-product imports. Compare current snapshot before relying on these historical counts.

## Planning checks and stop conditions
Architecture: retain existing checkpoint → refresh → research boundaries; no new service/module or alternative architecture needed. Minimum scope is two planning artifacts now.
Quality: explicit manifest prevents accidental Figma/private/graph staging; fingerprint drift blocks execution. No refactor/dependency/config/source correction is proposed.
Test flow: approved receipts + matching hashes → exact cached manifest proof → checkpoint SHA → full refresh coverage/cache/integrity proof → P2B research/plan → Astra approval → coding.
Performance: incremental extraction/cache reuse limits work; actual elapsed/token/cost unknown until measured. Aggregate HTML above 5,000 nodes per skill; no benchmark/new test suite now.
Failure handling: stop on drift, unsafe scan exclusions, partial coverage, missing provenance, unavailable required pipeline, shrink refusal, integrity regression or unauthorized write requirement; preserve backup and report honestly.
Graph stale: current P2A/logout/status and these planning artifacts are not claimed indexed. Planning does not run tests, commit, refresh, browse, change processes or grant approval.
Approval readiness: PENDING separate Astra review. No shared saved gstack clearance, outside review or approval is claimed.
