# graphify-runner (T-234..T-237 refresh) log

Date: 2026-10-20. Runner model: Haiku 5.5 (runner session); chunk agents: 2 x general-purpose, `model: "haiku"` set explicitly on each.
gstack: no gstack skill covers graph refresh; used the graphify skill (`. --update`, references/update.md and extraction-spec.md) directly.
Worktree: agentboard-capability-assessment-a3119d. No commits, branches, pushes.

## Commands
1. Read SKILL.md, references/update.md, extraction-spec.md, and the T-232/T-233 runner log (same approach: temp `.graphifyignore`, shrink guard, images skipped and re-queued).
2. Temporary `.graphifyignore` (compass.md, compass_artifact_*.md, agent-logs/release-t234-t237.md); removed afterwards. Graph has 0 nodes with a `compass` source_file.
3. `detect_incremental(.)`: 217 new/changed, 0 deleted (code 131, document 47, image 39, paper 0, video 0). Corpus 762 files. Not a whole-corpus re-extract.
4. AST over 131 changed code files: 5358 nodes, 19461 edges. Note: the code bucket includes some .json run-output files (docs/live-test/*.json), which the AST pass processed.
5. Semantic cache check: 0 hits on 47 docs -> 47 uncached -> 2 chunks (24 + 23), dispatched in one message as 2 Haiku agents. 39 images skipped for cost (manifest semantic rows cleared, so the next --update re-queues them).
6. Chunk merge: 183 semantic nodes, 296 edges, 5 hyperedges; `save_semantic_cache` stored 47 files.
7. `build_merge` (root=., no deletions to prune): replaced 4402 nodes from re-extracted sources; 2 exact dedup. Result 11923 nodes, 32663 edges.
8. Shrink guard: did NOT trigger (11310 -> 11923 nodes). Health check (Step 4.5): 0 dangling, 0 missing, 0 collapsed; 39 self-loop edges (same kind as before).
9. Clustering: 926 communities (previous graph: 819). Auto labels (top-degree member + " group") instead of hand-written labels, as in the last refresh.
10. `graphify export html`: aggregated view, 926 community nodes, 1916 cross edges.
11. Manifest saved (407 stamped, 39 semantic rows cleared for images), `cost.json` run 13 appended, temp `.graphify_*` sidecars removed (`.graphify_old.json` included).

## Counts
- Before: 11310 nodes, 29292 edges (per the last log). After: 11923 nodes, 32663 edges. Header date 2026-10-20.

## Tokens and models
- 2 Haiku chunk agents: 322,130 + 551,235 = 873,365 subagent tokens (total only, no in/out split; cost.json in/out recorded as 0 with the total in the note).
- Chunk 1: 95 nodes, 153 edges, 3 hyperedges (27 files). Chunk 2: 87 nodes, 141 edges, 2 hyperedges (22 files).
- Deviation from the template: the chunk prompt pointed each agent at references/extraction-spec.md to read its prompt block, rather than pasting the block verbatim. Content is the same.

## Sanity query
- `graphify query "verification_leases sealed_updates ai_model observed_at clamp" --budget 1500`: 1367 nodes matched, 46 shown. Hits include `leases()`, `Sealed batch row votes only on its own claim`, `AiModelRequired`, `observed_age_seconds()`, `_clamp()`, `sealed_rows()`, `miss_updates()`. Truncated as the budget is small, as expected.
- Header date 2026-10-20 (today). `graphify-out/cache/last_query_stamp` restored with `git checkout`.

## Notes
- New untracked files under `graphify-out/cache/{ast,semantic}/` are the normal cache entries for this run.
- The graph is a snapshot of the working tree at this commit (90447aa plus the uncommitted agent-log/graphify-out changes). The log file itself is not in the graph.
- Auto-labels are less descriptive than hand-written ones; a later curated label pass would improve the report.
