# Plan: refresh the knowledge graph for Agents Collective, with AGENTS.md excluded

- Author: planning agent, Opus 5.5 (`claude-opus-5-5`), gstack `/plan-eng-review` workflow
- Date: 2026-10-28
- Worktree: `.claude/worktrees/plugin-idea-pivot-d74050`, branch `claude/project-pivot-plan-2afb77`, HEAD `a500653`
- Status: Revision 2, awaiting narrow re-check of review items 1-2 (`agent-logs/plan-reviewer-graphify-agents-collective.md`). No runner work starts before approval.

## Revision 2 changes (2026-10-28)

- R2.1 (review item 1): the spend gate no longer uses `new_total`, which counts code (`detect.py:2693`). §4.5 and §5.4 now gate on `sem` = changed document + paper + image + video files from `.graphify_incremental.json`, plus the post-cache count of `.graphify_uncached.txt` (`SKILL.md:218`, `:248`).
- R2.2 (review item 2): `graphify-out/cache/` is tracked (684 `ast/`, 517 `semantic/`, `stat-index.json`, `last_query_stamp`). §8 now commits the new cache files. §7 rollback removes only new untracked files by exact path; no `git clean`, no `git stash`, and no glob `rm` (the old `rm -f graphify-out/.graphify_*.json` would have deleted tracked `.graphify_analysis.json`, `.graphify_labels.json`, `.graphify_learning.json`).
- R2.3: §3.6 adds the committed AGENTS.md semantic cache entry as a known limitation (A6, left in place).
- R2.4 (recommended notes): `settings.local.json` has a manifest row but 0 graph nodes (§0, §2.4); §5.1 prints the `src/agentboard/` baseline; §5.5 states `IS_DIRECTED=False`; §5.9 keeps tracked `.graphify_analysis.json`.
- R2.5: user questions resolved with defaults and listed as assumptions in §10.
- Executor: graphify-runner agent, Haiku 5.5 (`model: "haiku"`). It is the only agent that writes `graphify-out/` or `.graphifyignore`.
- Installed graphify: package `graphifyy` 0.9.71, interpreter `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python` (from `graphify-out/.graphify_python`). Paths below abbreviate the package dir `.../site-packages/graphify/` as `graphify/`.

## 0. Starting state (measured, read-only)

| Item | Value |
|---|---|
| graph.json | 12316 nodes, 33382 links, 69 hyperedges, built 2026-10-26 (commit 9f1069e) |
| manifest.json | 824 rows (docs 275, agent-logs 209, src 153, tests 131, examples 47, rest 9) |
| AGENTS.md in graph | 5 nodes with `source_file == "AGENTS.md"`, 6 links with that source_file, 10 links touching those nodes, 0 hyperedges; manifest row `AGENTS.md` with ast_hash and semantic_hash set |
| Collective in graph | 0 nodes with "collective" in source_file |
| Changed since 9f1069e (git) | 38 `.py`, 1 `.mako`, 20 `.md` (about 71k words), `pyproject.toml`, `.github/workflows/ci.yml`, `.gitignore`, `uv.lock`, `.env.collective.example`, `py.typed` |
| Uncommitted, not from this task | ` M AGENTS.md` (+3 lines, mtime 19:06), ` M CLAUDE.md` (+9/-4, mtime 19:06), `?? .codex/hooks.json` (mtime 18:54), `?? agent-logs/graphify-runner-agents-collective.md`, ` M graphify-out/cache/last_query_stamp` |
| `.graphifyignore` | does not exist |

The AGENTS.md / CLAUDE.md / `.codex/` changes appeared during the session and were not made by this plan. Their pattern (AGENTS.md + `.codex/hooks.json` + CLAUDE.md) matches what `graphify codex install` / `graphify claude install` write (`python -m graphify --help`, lines "codex uninstall: remove graphify section from AGENTS.md", "claude uninstall: remove graphify section from CLAUDE.md + PreToolUse hook"). This is an inference from file names and timing only; AGENTS.md was not read. See assumption A1 (§10).

## 1. What the installed graphify does with a root `.graphifyignore` (verified in source)

1.1 **Root `.graphifyignore` is read on every scan, gitignore syntax.** `graphify/detect.py:1281` `_load_graphifyignore(root)` walks from the VCS root (`_find_vcs_root`, `detect.py:1084`; markers `.git` file or dir, `detect.py:1041`) down to the scan root and loads each dir's `.gitignore` then `.graphifyignore` (`detect.py:1255-1271`, `.graphifyignore` loaded last so it wins). Lines are parsed per gitignore spec (`_parse_gitignore_line`, `detect.py:1060`), matched with last-match-wins and `!` negation (`_is_ignored`, `detect.py:1461`). In this worktree `.git` is a file, so the worktree root is the ceiling and its `.graphifyignore` is the one that counts.

1.2 **It applies to Git-tracked files too.** `detect.py:1600-1623` `_is_scan_ignored`: `.gitignore` rules do NOT drop tracked files (#2759), but "explicit_patterns contains only .graphifyignore/--exclude rules, which remain authoritative even for tracked files". AGENTS.md is tracked, so a `.gitignore` rule would not work; a `.graphifyignore` rule does. `detect()` uses this predicate (`detect.py:1790-1814`).

1.3 **`detect_incremental` splits manifest rows that left the corpus.** `detect.py:2675-2699`: a manifest row whose file is not in the new scan goes to `deleted_files` if the file is gone from disk, else to `excluded_files` (#1908). AGENTS.md exists on disk, so after the ignore rule it lands in **`excluded_files`, not `deleted_files`**. It is not in `new_files`, so no semantic subagent ever receives or reads it.

1.4 **The skill's `--update` runbook prunes only `deleted_files`.** `~/.claude/skills/graphify/references/update.md:95-102`: `prune = list(deleted) or None` passed to `build_merge(..., prune_sources=prune, root=...)`. `build_merge` (`graphify/build.py:1921-1950`) carries every existing node forward unless its source_file is re-extracted in the new chunks or matches `prune_sources`. So **the 5 AGENTS.md nodes (and their 10 links) are KEPT**.

1.5 **The manifest row is dropped.** Both the runbook (`update.md:160-163`) and SKILL.md Step 9 (`SKILL.md:598-602`) call `save_manifest(..., scan_corpus=_scan)`. `detect.py:2424-2440`: an in-root row not in `scan_corpus` whose file still exists is dropped ("excluded-but-alive: drop the stale row (#1908)").

1.6 **Net effect with the stock runbook: the AGENTS.md nodes become permanent orphans.** They stay in graph.json while their manifest row is gone, so every later skill `--update` sees AGENTS.md in neither `deleted_files` nor `excluded_files` and never prunes them. Graphify's own headless CLI fixes exactly this case: `graphify/cli.py:221-245` `_stale_graph_sources` (#1909) and `cli.py:4478-4481` build the prune list as `deleted_files + excluded_files + graph_stale_sources`. The skill runbook does not.

## 2. `.graphifyignore` content

2.1 Create `.graphifyignore` at the worktree root with exactly:

```gitignore
# Graphify scan exclusions (gitignore syntax). Unlike .gitignore, these rules
# also apply to Git-tracked files (graphify detect.py _is_scan_ignored).

# Repo rule: no agent reads AGENTS.md, so graphify must not index it.
/AGENTS.md

# Machine-local tool config, not project source (untracked).
/.codex/
/.claude/settings.local.json
```

2.2 `/AGENTS.md` is anchored with a leading slash so only the root file matches; no other AGENTS.md exists in the corpus today (manifest check), and anchoring avoids hiding a future nested file by accident. **Required.**

2.3 `/.codex/` (**recommended, default include**): untracked, created today, a hook config for another tool. JSON is indexed by graphify here (manifest already holds `.claude/settings.json`), so without the rule it enters a committed graph.

2.4 `/.claude/settings.local.json` (**recommended, default include**): it has a row in the current manifest but 0 nodes in graph.json (reviewer check), so acceptance 3 for this file already holds before the run; the rule keeps it out and lets `save_manifest` drop the row. It is machine-local and ignored only by the user's global `~/.config/git/ignore` (`git check-ignore -v`), which graphify does not read (it reads `.gitignore` and `$GIT_DIR/info/exclude` only, `detect.py:1155-1180`). It holds local permission allowlists. Its manifest row lands in `excluded_files` with AGENTS.md; pruning it in step 3 is a no-op on nodes.

2.5 Not needed, already excluded by graphify defaults or absent from the corpus (no rule added, keeps the file minimal):
- `.env`, `.env.*`, `.envrc`: `_SENSITIVE_PATTERNS` (`detect.py:131-133`); the two `.env*.example` templates are not graphable types (no manifest rows today).
- `uv.lock`: not a graphable extension (no manifest row); other lockfiles are in `_SKIP_FILES` (`detect.py:865`).
- `*.db`, `*.sqlite*`, `agents_collective.db*`: not graphable extensions, and `.gitignore` drops untracked ones.
- `.claude/worktrees/`: pruned by `_is_noise_dir` ("worktrees/ nested inside a dotted dir", in `_is_noise_dir`, `detect.py:992-1039`) and by `$GIT_DIR/info/exclude` (#1810).
- `node_modules`, `.venv`, caches: `_SKIP_DIRS` / `.gitignore`.
- `docs/collective/ARCHITECTURE.md` (about 10k words, about 13k tokens): keep it. It is the main design doc for the new code, and it costs well under one chunk. The larger file is `docs/PLAN_agents_collective.md` (about 27k words, about 36k tokens); keep it too, it is the source of the plan and review history (see section 4).

## 3. Removing the existing AGENTS.md nodes

3.1 **Recommended (Option A): prune excluded files in the runbook's merge step.** In the `update.md:85-118` merge snippet, replace line 102

```python
prune = list(deleted) or None
```

with

```python
excluded = list(incremental.get('excluded_files', []))
prune = list(dict.fromkeys([*deleted, *excluded])) or None
print(f'[graphify update] pruning {len(deleted)} deleted + {len(excluded)} excluded source(s): {excluded}')
```

This is a documented graphify operation, not a hand filter: `build_merge(prune_sources=...)` is the public merge API the runbook already uses, `excluded_files` is a documented output of `detect_incremental` (`detect.py:2675-2699`), and feeding excluded files into the prune list is exactly what graphify's own CLI does (`cli.py:4478-4481`, comment "excluded-but-alive manifest rows (#1908)"). `root=` is already passed, so absolute paths from detect are relativized to match `source_file == "AGENTS.md"` (`build.py` `_eff_root`, `update.md:104-108`). The runner applies the change only in the command it runs; it does not edit `~/.claude/skills/graphify/`.

3.2 Guard: before the merge, the runner prints `excluded_files` and stops if it contains anything other than the absolute paths of `AGENTS.md`, `.claude/settings.local.json` (and nothing under `.codex/`, which was never in the manifest). An unexpected entry means an ignore rule matched more than intended.

3.3 **Option B (fallback if the reviewer or user rejects A):** run the stock runbook. The 5 nodes and 10 links stay as permanent orphans (section 1.6). Record the limitation in the runner log and in GRAPH_REPORT notes. Do not filter graph.json by hand.

3.4 **Option C (rejected):** `graphify extract . --backend claude` (headless CLI) prunes excluded and stale sources natively, but needs an API key and spends API money outside the skill, and replaces the skill's Haiku-subagent pipeline. A full `/graphify .` rebuild would re-extract about 1.55M words and costs far more. Neither is worth it for 5 nodes.

3.5 Only the graphify-runner writes `graphify-out/`. The orchestrator, planner and reviewer do not.

3.6 Known limitations either way (no action in this plan):
- Earlier commits of `graphify-out/graph.json` keep the AGENTS.md nodes in git history. Rewriting history is out of scope.
- `graphify-out/cache/semantic/` is tracked and holds a committed cache entry derived from AGENTS.md (the 2026-10-26 run stamped AGENTS.md semantically, manifest `semantic_hash` set). Graphify only adds cache entries; neither `--update` nor `save_manifest` deletes them, so the entry stays in the tree after this run. Per assumption A6 it is left in place. No agent opens, greps or prints that file; locating it would need a content or hash lookup, which this plan does not do. The runner records this limitation in its log.

## 4. Cost expectation

4.1 Semantic input (docs whose content changed or are new, after the ignore): about 24 files: 20 committed `.md` (about 71k words), `CLAUDE.md` if still modified (see A1), this plan, `agent-logs/graphify-runner-agents-collective.md`, `agent-logs/planner-graphify-agents-collective.md`, and possibly `.github/workflows/ci.yml` if graphify classes it as a doc. About 100k tokens of raw content.

4.2 Dispatch: SKILL.md Step 3B splits uncached files into chunks of 20-25 (`SKILL.md:257`) and dispatches `subagent_type="general-purpose"` subagents (`SKILL.md:263`). The skill does not pin a model; the repo rule does: the runner sets `model: "haiku"` on every chunk subagent. No images changed, so no vision chunks. Expect 2 doc chunks.

4.3 Code: 38 `.py` files go through AST only (no LLM, `update.md:64`).

4.4 Tokens: previous runs in `graphify-out/cost.json` reported 214k subagent tokens for 16 docs, 873k for 47 docs, 880k for 43 docs + 40 images. Estimate for this run: **350k to 600k subagent total tokens** on Haiku 5.5. At the list prices in the user's memory note (Haiku 5.5 about $0.10/MTok in, $0.50/MTok out under 100k prompts; verify against current pricing), that is well under $1. Claude Code's own `total_cost_usd` misprices Haiku 5.5 about 25x high; price from tokens.

4.5 Spend gate (assumption A3): the user already approved running `/graphify . --update`, so no extra confirmation inside the estimate. `new_total` is NOT used: it sums every type including code (`detect.py:2693`), and the 38 changed `.py` files alone would trip any doc threshold. Only semantic types cost LLM tokens (code goes to AST, `update.md:64`). The runner reads two counts:
- **`sem`** (at §5.4, from `graphify-out/.graphify_incremental.json`): `sem = sum(len(r['new_files'].get(k, [])) for k in ('document', 'paper', 'image', 'video'))`. Type keys are the `FileType` values in `detect.py:27-32`.
- **`uncached`** (after the SKILL.md Step 3B cache check, `SKILL.md:231-249`): the number of non-empty lines in `graphify-out/.graphify_uncached.txt`, i.e. files that will actually be sent to subagents. Doc chunks = `ceil(uncached / 22)`, the skill's own estimate (`SKILL.md:218`, chunk size 20-25 at `SKILL.md:257`).

The runner stops and asks the orchestrator, before any subagent dispatch, if `sem > 35`, or `ceil(uncached / 22) > 3`, or `new_files['image']` or `new_files['video']` is non-empty (each image is its own chunk, `SKILL.md:257`). Expected values: `sem` about 24, `uncached` about 24, 2 chunks, 0 images, 0 video.

4.6 cost.json: Step 9 appends a run row (`SKILL.md:604-622`). Subagent token totals are not captured there (input/output stay 0, as in earlier runs), so the runner appends the `subagent_total_tokens_reported` and `note` fields in the same Step 9 write, matching the format of the 2026-10-20 and 2026-10-26 rows. A run without a cost.json row fails acceptance (T-142).

## 5. Runner commands, in order (graphify-runner, Haiku 5.5, gstack: none fits the graph build itself; `/graphify` skill drives it)

All commands run from the worktree root. `PY=$(cat graphify-out/.graphify_python)`. Never run `graphify update .`, never `pkill -f`, no branch, commit or push.

5.1 Preflight (read-only):
```bash
git status --short
git rev-parse HEAD                     # expect a500653
test ! -e .graphifyignore && echo "no ignore yet"
$PY -c "import json;g=json.load(open('graphify-out/graph.json'));ns=g['nodes'];print(len(ns),len(g['links']),sum(n.get('source_file')=='AGENTS.md' for n in ns),sum(str(n.get('source_file') or '').startswith('src/agentboard/') for n in ns),g['directed'])"
# expect: 12316 33382 5 <agentboard baseline, record it> False
git ls-files --others --exclude-standard graphify-out/ > "$SCRATCH/graphify-untracked-before.txt"   # baseline for rollback
```
Stop if HEAD differs, if `graphify-out/` has changes other than `cache/last_query_stamp`, or if the orchestrator has not yet told the user about the unrelated changes (A1).

5.2 Back up for rollback:
```bash
mkdir -p "$SCRATCH/graphify-backup" && cp -p graphify-out/graph.json graphify-out/manifest.json graphify-out/cost.json graphify-out/GRAPH_REPORT.md graphify-out/graph.html "$SCRATCH/graphify-backup/"
```
(`$SCRATCH` = the runner's session scratchpad.)

5.3 Write `.graphifyignore` with the exact content of section 2.1.

5.4 Dry detect (writes only `graphify-out/.graphify_incremental.json` and the stat cache, both runbook-owned): run the `update.md:10-27` snippet with `INPUT_PATH=.`. Then check:
```bash
$PY -c "
import json;r=json.load(open('graphify-out/.graphify_incremental.json'))
allf=[f for v in r['new_files'].values() for f in v]
sem=sum(len(r['new_files'].get(k,[])) for k in ('document','paper','image','video'))
print('new_total (all types, info only)',r['new_total'],{k:len(v) for k,v in r['new_files'].items() if v})
print('sem (gated)',sem,'images',len(r['new_files'].get('image',[])),'video',len(r['new_files'].get('video',[])))
print('deleted',r['deleted_files']);print('excluded',r['excluded_files'])
assert not any(f.endswith('/AGENTS.md') for v in r['files'].values() for f in v), 'AGENTS.md still in corpus'
assert not any('/.codex/' in f for f in allf)
print('collective new', sum('collective' in f for f in allf))"
```
Gates: AGENTS.md absent from `files`; `excluded_files` per section 3.2; `deleted_files` expected empty; spend gate part 1 per 4.5 (`sem > 35`, or any image or video, means stop). Spend gate part 2 (`ceil(uncached / 22) > 3`) is checked in §5.5 right after `.graphify_uncached.txt` is written and before Step B2 dispatch.

5.5 Run `/graphify . --update` per `references/update.md` and SKILL.md Steps 3A-9, with these run-specific settings:
- every chunk subagent: `subagent_type="general-purpose"`, `model: "haiku"`;
- merge step: the Option A prune line from section 3.1 (or stock line if Option B was chosen);
- spend gate part 2: after Step 3B writes `.graphify_uncached.txt`, print `uncached` and `ceil(uncached / 22)`; stop and ask if the chunk count is above 3;
- `IS_DIRECTED=False` (`graph.json` has `"directed": false`; §5.1 prints it, stop if it is not False);
- `cp graphify-out/graph.json graphify-out/.graphify_old.json` before merge (`update.md:197`), remove after;
- Step 9 cost.json row with `subagent_total_tokens_reported` and a `note` naming this plan, the ignore file, the pruned sources and the chunk count;
- community labels: auto (top-degree member), as in the last two runs.

5.6 After counts:
```bash
$PY -c "
import json;g=json.load(open('graphify-out/graph.json'));m=json.load(open('graphify-out/manifest.json'))
ns=g['nodes'];sf=lambda n:str(n.get('source_file') or '')
print('nodes',len(ns),'links',len(g['links']),'manifest',len(m))
print('AGENTS.md nodes',sum(sf(n)=='AGENTS.md' for n in ns),'row' ,'AGENTS.md' in m)
print('settings.local nodes',sum(sf(n).endswith('settings.local.json') for n in ns))
print('collective src',sum(sf(n).startswith('src/agents_collective/') for n in ns),'tests',sum(sf(n).startswith('tests_collective/') for n in ns),'docs',sum(sf(n).startswith('docs/collective/') for n in ns))
print('agentboard src',sum(sf(n).startswith('src/agentboard/') for n in ns))"
```

5.7 Cross-boundary edge check (code-to-code):
```bash
$PY -c "
import json,collections;g=json.load(open('graphify-out/graph.json'))
src={n['id']:str(n.get('source_file') or '') for n in g['nodes']}
c=collections.Counter()
for e in g['links']:
  a,b=src.get(e['source'],''),src.get(e['target'],'')
  if {a.split('/')[1] if a.startswith('src/') else '', b.split('/')[1] if b.startswith('src/') else ''}=={'agents_collective','agentboard'}:
    c[(e.get('relation'),e.get('confidence'))]+=1
print(dict(c))"
```

5.8 Verification queries (read-only; record the first result lines and the `src=` of the hit):
```bash
$PY -m graphify query "agents_collective config CollectiveSettings get_settings" --budget 1500
$PY -m graphify explain "CollectiveError"
$PY -m graphify query "test_import_boundary" --budget 1000
$PY -m graphify path "test_copied_helpers.py" "address_block_reason()" --undirected
$PY -m graphify query "status_service publish webhook delivery" --budget 1500
```
For the path query, confirm the target node's `src=` is `src/agents_collective/outbound/guard.py` (a same-named AgentBoard symbol may exist; if the label resolves to it, retry with `"guard.py"` as target).

5.9 Diff summary (`update.md:170-195`), then clean the runbook temp files (SKILL.md Step 9 `rm -f` list, `SKILL.md:627-629`), except `graphify-out/.graphify_analysis.json`: it is tracked (committed in 9f1069e) and is rewritten by this run's analysis step (`SKILL.md:453`), so keep the new version. Also remove `.graphify_incremental.json`, `.graphify_uncached.txt` and `.graphify_old.json` if present (all untracked). Then `git status --short graphify-out/` must show only modified tracked files and new untracked files under `cache/ast/` and `cache/semantic/`; any `D` line is a stop-and-report.

5.10 Write `agent-logs/graphify-runner-agents-collective.md` (replace the blocked-run content with a new section, keep the old one under "Earlier attempt"): model, gstack/graphify skill used, every command, before/after counts, gates, cost row, query results.

## 6. Acceptance criteria

1. `.graphifyignore` exists with the section 2.1 content (or the reviewer-approved variant).
2. No subagent prompt or chunk file lists AGENTS.md (check `.graphify_uncached.txt` / chunk file lists before cleanup).
3. `graph.json`: 0 nodes with `source_file == "AGENTS.md"` (Option A) or exactly the original 5 with the limitation logged (Option B); manifest has no `AGENTS.md` row; 0 nodes from `.codex/` and (with 2.4) `.claude/settings.local.json`.
4. Collective coverage: > 0 nodes under each of `src/agents_collective/`, `tests_collective/`, `docs/collective/`; `CollectiveSettings`, `get_settings`, `CollectiveError` and `test_import_boundary.py` resolve to nodes whose `src=` is in the Collective tree.
5. AgentBoard intact: `src/agentboard/` node count within 1% of before (only `pyproject.toml`, `CLAUDE.md`, CI and `.gitignore` changed on that side), `status_service` query returns `src/agentboard/services/status_service.py` nodes.
6. Boundary: 0 EXTRACTED `imports`/`imports_from`/`calls` links between `src/agents_collective/` and `src/agentboard/` nodes in 5.7. INFERRED or similarity links are listed in the log, not a failure (copied helpers have the same names on purpose).
7. Path query in 5.8 returns a path from `test_copied_helpers.py` to the Collective `address_block_reason()`.
8. Node total rises (shrink guard `SKILL.md:435-442` passes without `--force`); edges rise.
9. `cost.json` has one new row for this run with `subagent_total_tokens_reported` and a note.
10. `git status` shows changes only in `graphify-out/`, `.graphifyignore`, the runner log, plus the pre-existing unrelated changes listed in section 0.

## 7. Rollback

`graphify-out/` is tracked, including `cache/` (684 `ast/`, 517 `semantic/`, `stat-index.json`, `last_query_stamp`) and `.graphify_analysis.json`, `.graphify_labels.json`, `.graphify_labels.json.sig`, `.graphify_learning.json`. Rollback restores tracked files and removes only files this run created, by exact path:

```bash
git checkout -- graphify-out/          # restores every tracked file, incl. cache/ and any tracked file the run deleted
git ls-files --others --exclude-standard graphify-out/ > "$SCRATCH/graphify-untracked-after.txt"
comm -13 <(sort "$SCRATCH/graphify-untracked-before.txt") <(sort "$SCRATCH/graphify-untracked-after.txt") > "$SCRATCH/graphify-new-untracked.txt"
cat "$SCRATCH/graphify-new-untracked.txt"                      # review the list first
while IFS= read -r f; do rm -f -- "$f"; done < "$SCRATCH/graphify-new-untracked.txt"
rm -f .graphifyignore                  # new untracked file
```

No `git clean`, no `git stash`, no glob `rm` in `graphify-out/`. The list holds only new `cache/ast/`, `cache/semantic/` entries and runbook temp files. `git checkout -- graphify-out/` also reverts `cache/last_query_stamp`, which was modified before this task; it is a query timestamp, so reverting it is harmless. If `graphify-out/` was staged, `git restore --staged graphify-out/` first; the scratchpad backup from 5.2 is the last resort.

## 8. What gets committed afterwards (user decides)

Candidate set for one commit, only on the user's go-ahead:
- `.graphifyignore` (new tracked config; future runs depend on it, so it should be committed with the graph);
- every modified tracked file under `graphify-out/`: `graph.json`, `manifest.json`, `cost.json`, `GRAPH_REPORT.md`, `graph.html`, `.graphify_analysis.json`, `.graphify_labels.json`, `.graphify_labels.json.sig`, `.graphify_learning.json` if changed, `cache/stat-index.json`, `cache/last_query_stamp`;
- the new cache files the run created under `graphify-out/cache/ast/` and `graphify-out/cache/semantic/`, as 9f1069e did (`git ls-files --others --exclude-standard graphify-out/cache/` lists them). Leaving them out would make the next `--update` re-extract those files;
- `docs/PLAN_graphify_agents_collective.md`, `agent-logs/planner-graphify-agents-collective.md`, `agent-logs/graphify-runner-agents-collective.md`, `agent-logs/plan-reviewer-graphify-agents-collective.md`.

Not in that commit: `AGENTS.md`, `CLAUDE.md`, `.codex/` (unrelated changes, A1), `graphify-out/2026-10-01/` (old snapshot, untouched). The existing AGENTS.md semantic cache entry stays tracked and unchanged (A6, §3.6).

## 9. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Stock runbook keeps AGENTS.md nodes | 5 permanent orphan nodes | Option A prune (3.1); acceptance 3 |
| Ignore pattern too broad | real files vanish from graph | anchored patterns; 5.4 prints `excluded_files`; gate 3.2 |
| Uncommitted CLAUDE.md edit gets indexed | graph describes text that is not in any commit | A1: user told before the run; CLAUDE.md stays out of the graph commit |
| Haiku chunk agent omits a file | file left unstamped and re-queued next run (#2015) | runner logs any `_cleared` files |
| Name collisions between copied helpers and AgentBoard originals | false cross-tree edges | 5.7 splits by relation and confidence; acceptance 6 counts only EXTRACTED import/call |
| Merge flips directedness | reciprocal edges collapse | pass `directed` matching the graph |
| cost.json row missing | violates T-142 | acceptance 9 |

## 10. Assumptions (user questions resolved with defaults, Revision 2)

The coordinator chose defaults for every open question. The user can override any of them before the runner starts.

- **A1 (was Q1).** AGENTS.md, CLAUDE.md and `.codex/hooks.json` changed in the worktree during this session, not by this task. Assumed: the orchestrator tells the user before dispatching the runner. AGENTS.md is excluded either way. The CLAUDE.md content indexed is whatever is on disk. None of the three files goes into the graph commit.
- **A2 (was Q2).** Option A: prune `deleted_files + excluded_files` (§3.1). The reviewer endorsed it.
- **A3 (was Q3).** No extra spend confirmation inside the §4.5 gate (`sem <= 35`, at most 3 doc chunks, no images or video). Above it, stop and ask.
- **A4 (was Q4).** `.graphifyignore` also holds `/.codex/` and `/.claude/settings.local.json` (§2.1).
- **A5 (was Q5).** `.graphifyignore` is committed with the refreshed graph and its cache files (§8), only when the user asks for a commit.
- **A6 (new Q6).** The tracked AGENTS.md semantic cache entry stays in place. Nobody removes, opens or searches for it. It is logged as a known limitation (§3.6).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng plan (planner self-check) | `/plan-eng-review` by planner | write the plan with source-cited graphify behaviour | 1 | DRAFT | stock `--update` keeps excluded-file nodes as orphans (update.md:102 vs cli.py:4478); fix proposed as Option A |
| Eng plan review | required by CLAUDE.md | independent Opus 5.5 reviewer | 1 | issues_open | 2 required (spend gate on `new_total`; tracked `graphify-out/cache/` in commit and rollback), 4 recommended |
| Planner revision 2 | reviewer items 1-2 | apply required and recommended changes | 1 | DONE | R2.1-R2.5 above; also removed a glob `rm` that would have deleted tracked `.graphify_*.json` files |

VERDICT: Revision 2 is ready for the reviewer's narrow re-check of items 1-2; the runner must not start before approval.

**UNRESOLVED DECISIONS:**
- Reviewer re-check of Revision 2 items 1-2 (user questions resolved as assumptions A1-A6 in §10)
