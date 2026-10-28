# Plan re-check: graphify refresh for Agents Collective, Revision 2

Target: `docs/PLAN_graphify_agents_collective.md` Revision 2 (282 lines), scoped to the two required items in `agent-logs/plan-reviewer-graphify-agents-collective.md`, plus assumptions A1-A6.
Date 2026-10-28. HEAD `a500653`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted.
- graphify: no write command run; nothing written into `graphify-out/`.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify queries: none. Sources read: `graphify/detect.py` (FileType at lines 27-32), `~/.claude/skills/graphify/references/update.md:28-70`, `SKILL.md` Step 3B (228-262) and Step 9 (620-632).

## Item 1: spend gate (§4.5, §5.4, §5.5)

**Fixed.**
- **Part 1** gates on `sem` = changed `document` + `paper` + `image` + `video` files. These keys match the `FileType` values (`detect.py:27-32`). Code is not counted, so the 38 `.py` files cannot trip it.
- **Part 2** gates on `ceil(uncached / 22)`, read from `.graphify_uncached.txt`. That number is correct for update mode: `update.md` writes the **changed subset** into `.graphify_detect.json['files']`, and Step 3B builds `uncached` from `files['document', 'paper', 'image']` through `check_semantic_cache`. So `uncached ≤ sem`, and it equals the files actually dispatched.
- Any new image or video stops the run (images are one per chunk).
- The checks run before dispatch (§5.5 bullet), which a Haiku runner can follow literally.

## Item 2: tracked cache, commit and rollback (§3.6, §5.9, §7, §8)

**Fixed.**
- §8 commits the new `cache/ast/` and `cache/semantic/` files and the modified tracked files, including `.graphify_analysis.json`.
- §5.1 records an untracked-files baseline. §7 rolls back with `git checkout -- graphify-out/`, then deletes only `comm -13` new untracked paths, one by one by exact path. There is no `git clean`, `git stash` or glob `rm`, and the old glob `rm` of tracked `.graphify_*.json` is gone.
- §5.9 keeps the tracked `.graphify_analysis.json` (an exception to the SKILL Step 9 `rm` list) and stops on any `D` line.
- §3.6 logs the AGENTS.md semantic cache entry as a known limitation, with no lookup.

## Assumptions A1-A6

All sane and consistent with the user's choice:
- A1: the orchestrator tells the user about the unrelated AGENTS.md, CLAUDE.md and `.codex/` changes.
- A2: Option A prune.
- A3: no extra spend confirmation inside the gate.
- A4: extra ignore lines.
- A5: commit only on the user's go-ahead.
- A6: the AGENTS.md cache entry is left in place, unopened.

The recommended notes from review 1 are applied: `IS_DIRECTED=False` is stated, and the AgentBoard baseline count is printed.

## Verdict: **APPROVE**

**Plan approved for the graphify-runner: start step 1.**

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-check Revision 2 | Approval before the runner | 2 | clean | Items 1-2 fixed and matched to skill/source; A1-A6 sane; 0 required |

VERDICT: APPROVE. Plan approved for the graphify-runner: start step 1.
OUTSIDE COVERAGE / CROSS-MODEL: none.

NO UNRESOLVED DECISIONS
