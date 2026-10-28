# Plan review: graphify refresh for Agents Collective (AGENTS.md excluded)

Target: `docs/PLAN_graphify_agents_collective.md` (255 lines); planner log `agent-logs/planner-graphify-agents-collective.md`.
Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `a500653`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted. A scratch repo used its own dummy `AGENTS.md`.
- graphify: no write command run; nothing written into `graphify-out/`.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify queries: none. The review target is the graphify package itself, read from source at `/Users/shaleen/.local/share/uv/tools/graphifyy/lib/python3.13/site-packages/graphify/` (`graphifyy` 0.9.71).

## Verification against source and live probes

| Plan claim | Evidence | Verdict |
|---|---|---|
| §1.2 `.graphifyignore` applies to tracked files (`detect.py:1600-1623`) | `_is_scan_ignored`: explicit `.graphifyignore`/`--exclude` patterns return True even for tracked files | Correct |
| §2.2 `/AGENTS.md` excludes the root file only | **Live probe** in a scratch git repo (tracked root `AGENTS.md`, nested `docs/AGENTS.md`, `.codex/hooks.json`, `.claude/settings{,.local}.json`): `detect()` kept `/.claude/settings.json`, `/README.md`, `/docs/AGENTS.md` and dropped root `AGENTS.md`, `.codex/`, `settings.local.json` | Correct |
| §1.3 the AGENTS.md row lands in `excluded_files` | `detect.py:2675-2699`. `load_manifest(root=...)` re-anchors relative keys to absolute paths (`detect.py:2268-2290`), so `excluded_files` holds absolute paths, as §3.2 says. The existence check is a stat, not a read | Correct |
| §1.4 / §1.6 the stock runbook keeps the nodes as orphans | `update.md:102` `prune = list(deleted) or None`; `save_manifest(scan_corpus=...)` drops the excluded-but-alive row (`detect.py:2420-2440`) | Correct |
| §3.1 Option A matches the headless CLI | `cli.py:4474-4481`: `_prune_sources = deleted_files + excluded_files + graph_stale_sources` (#1908/#1909) | Correct and safe: it uses the public `build_merge(prune_sources=, root=)`; the §3.2 guard limits it to AGENTS.md and `settings.local.json`; nobody reads AGENTS.md (nodes are dropped by `source_file` match; checks print counts only) |
| §0 / §2.4 `.claude/settings.local.json` in "manifest and graph" | Manifest has the row; **graph has 0 nodes** with that source_file (checked) | Wording off, harmless (recommended note 1) |
| §4.4 / §4.6 cost and cost.json | Earlier rows (2026-10-20, 2026-10-26) carry `subagent_total_tokens_reported` and `note`; 350k-600k for about 24 docs fits 214k/16 and 873k/47 | Reasonable |
| §4.5 spend gate "`new_total` semantic files exceed 35" | `new_total` counts **all** types, code included (`detect.py:2689`; `update.md:16-26`). The 38 changed `.py` alone exceed 35 | **Defect** (item 1) |
| §8 "`graphify-out/cache/` unless the repo already tracks it" | `git ls-files graphify-out/cache`: **684 ast, 517 semantic, `stat-index.json`, `last_query_stamp` are tracked** | **Incomplete** (item 2) |
| §5.5 `IS_DIRECTED` | `graph.json` `directed` is `False` | OK (state the value; recommended note 3) |
| Acceptance §6 (boundary edges, `status_service`, Collective `src=`) | Commands in §5.6-5.8 compute exactly these | Sound |

## Verdict: **REQUIRED CHANGES** (two small edits; no re-research needed)

1. **§4.5 and §5.4 spend gate.**
   - The problem: the gate is written against `new_total`, which includes code. A Haiku runner would stop at once (38 `.py` > 35), or read the gate wrongly.
   - The fix: define the gated number as `sem = sum(len(r['new_files'].get(k, [])) for k in ('document', 'paper', 'image', 'video'))`. Print it in §5.4 and gate on `sem > 35`, more than 3 doc chunks (`ceil(sem / 22)`), or any image or video.
2. **§7 rollback and §8 commit set: `graphify-out/cache/` is tracked.**
   - **Commit set:** the run adds new `cache/ast/...` and `cache/semantic/...` files and updates `cache/stat-index.json`. Either include them in the §8 candidate commit, or state they are excluded and accept a re-extract next time. Default: include them, as earlier graph commits did.
   - **Rollback:** after `git checkout -- graphify-out/`, remove the run's new untracked cache files by exact path from `git ls-files --others --exclude-standard graphify-out/`. No `git clean`; no `git stash`.
   - **AGENTS.md's tracked semantic cache entry:** it stays committed, which is derived AGENTS.md content. Add it to §3.6 as a known limitation, alongside git history. Add **Q6** for the user: optionally remove that one cache file through a filename-only lookup (`grep -l` on the cache directory, printing names only, never content) and `git rm` it in the same commit. Default: leave it and document. The runner must not open the file.

### Recommended (non-blocking)

1. §0/§2.4: say `settings.local.json` has a manifest row but no graph nodes, so acceptance 3 is already 0 before the run.
2. §5.1: also print the `src/agentboard/` node count before the run, so acceptance 5 (within 1%) has its baseline without consulting the backup.
3. §5.5: write `IS_DIRECTED=False` (`graph.json` `directed: false`) instead of "match".
4. §2.5: no further ignore rules are needed. `.DS_Store`, `uv.lock`, `.env*`, worktrees and the DBs are not graphable or are already default-excluded.

## User decisions

- **Q1:** uncommitted AGENTS.md, CLAUDE.md and `.codex/` changes. Ask before the run.
- **Q2:** Option A (endorsed).
- **Q4:** extra ignore lines (endorsed).
- **Q5:** commit `.graphifyignore`.
- **New Q6:** AGENTS.md semantic cache file (default: leave it and document).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: review graphify refresh plan | CLAUDE.md requires review before the runner | 1 | issues_open | Ignore semantics verified by live probe; Option A verified against `cli.py:4478`; 2 required (spend-gate count, tracked cache in commit and rollback), 4 recommended |
| Outside Voice (`/codex`) | Optional | n/a | 0 | skipped | n/a |

VERDICT: REQUIRED CHANGES. Narrow re-check of items 1-2, then approve.
OUTSIDE COVERAGE / CROSS-MODEL: none.

**UNRESOLVED DECISIONS:**
- Planner: items 1-2.
- User: Q1 (uncommitted AGENTS.md, CLAUDE.md and `.codex/` changes), Q5 (commit), new Q6 (AGENTS.md cache file).
