# Planner: graphify refresh for Agents Collective (AGENTS.md excluded)

- Agent: planning agent
- Model: Opus 5.5 (`claude-opus-5-5`); ran alone, no parallel agents
- gstack skill: `/plan-eng-review` (preamble ran; SESSION_KIND interactive). Its one-time routing-injection prompt (add routing rules to CLAUDE.md) was skipped: this agent may edit only the plan file and this log. Scope target was the plan named in the brief. No formal review log written (`gstack-review-log`); the independent Opus 5.5 reviewer owns that.
- Output: `docs/PLAN_graphify_agents_collective.md` (status DRAFT, awaiting review)
- Run note: the first attempt stopped on a rate limit before any file was written; this run checked that neither output existed, then wrote both once.

## Graphify use

- `graphify query "agents_collective CollectiveError" --budget 800`: matched unrelated "agents" nodes (wireframes, tests); confirms 0 Collective nodes in the current graph. Useful as a before-state check only.
- `graphify query "status_service publish" --budget 500`: not reached (the shell chain stopped on a prior command's error); AgentBoard presence was confirmed from graph.json counts instead.
- Most of the work was reading the installed graphify package source (`graphifyy` 0.9.71: `detect.py`, `build.py`, `cli.py`) and the skill (`~/.claude/skills/graphify/SKILL.md`, `references/update.md`), since the question was about graphify's own behaviour, which the repo graph does not index.
- Counts came from read-only Python over `graphify-out/graph.json` and `manifest.json` (counts only, no AGENTS.md node labels printed).
- Graph not modified; no graphify write command run. `graphify query` touches `graphify-out/cache/last_query_stamp`, which was already modified before this session.

## Key findings

1. A root `.graphifyignore` is authoritative even for Git-tracked files (`detect.py:1600-1623`), so `/AGENTS.md` there keeps AGENTS.md out of the scan.
2. `detect_incremental` reports AGENTS.md as `excluded_files`, not `deleted_files` (`detect.py:2675-2699`).
3. The skill's `--update` runbook prunes only `deleted_files` (`update.md:102`), so the 5 AGENTS.md nodes would be kept while `save_manifest(scan_corpus=...)` drops their manifest row (`detect.py:2424-2440`): permanent orphans. Graphify's CLI prunes excluded files (`cli.py:4478-4481`); the plan proposes the same via `build_merge(prune_sources=deleted+excluded)`.
4. `.claude/settings.local.json` is in the graph (global git excludes are not read by graphify); `.codex/hooks.json` is new and untracked. Plan recommends ignoring both.
5. AGENTS.md (+3 lines), CLAUDE.md and `.codex/` changed in the worktree during the session, not by this agent; AGENTS.md was not read. Flagged as Q1.

## AGENTS.md

Not read, written or deleted. Checked only with `ls -la`, `git ls-files`, `git status --short` and `git diff --numstat` (line counts).

## Revision 2 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-graphify-agents-collective.md`, verdict REQUIRED CHANGES. Model Opus 5.5, same gstack skill (`/plan-eng-review`), ran alone. No graphify queries this round; checks were `git ls-files graphify-out`, `git show --stat 9f1069e`, and reads of `detect.py:27-32` and `SKILL.md:218,248,257,453,627`.
- Item 1: the spend gate now reads `sem` (document + paper + image + video in `new_files` of `.graphify_incremental.json`) and `ceil(uncached / 22)` from `.graphify_uncached.txt`, not `new_total`, which includes code (§4.5, §5.4, §5.5).
- Item 2: `graphify-out/cache/` is tracked (684 ast, 517 semantic, stat-index, last_query_stamp). §8 commits the new cache files. §7 rollback runs `git checkout -- graphify-out/` and then removes only new untracked files: it diffs `git ls-files --others` against a §5.1 baseline. No `git clean` or `git stash`.
- Extra finding: the Revision 1 rollback ran `rm -f graphify-out/.graphify_*.json`, which would have deleted tracked `.graphify_analysis.json`, `.graphify_labels.json` and `.graphify_learning.json`. It is removed. §5.9 now keeps tracked `.graphify_analysis.json` during Step 9 cleanup and stops on any `D` in `git status`.
- AGENTS.md semantic cache entry: logged as a known limitation and left in place (A6, §3.6). Nobody locates or opens it.
- Recommended notes applied: `settings.local.json` has a manifest row but 0 graph nodes; §5.1 prints the agentboard baseline and `directed`; `IS_DIRECTED=False`.
- Open questions Q1-Q6 are now assumptions A1-A6 with the coordinator's defaults (§10).
- AGENTS.md was not read, written or deleted in this round either.

## Graph status

Unchanged by this agent. Still stale for Agents Collective until the graphify-runner executes the approved plan.
