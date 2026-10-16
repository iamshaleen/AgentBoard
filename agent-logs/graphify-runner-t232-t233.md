# graphify-runner (T-232 / T-233 refresh) log

Date: 2026-10-17. Runner model: Sonnet 5.5; chunk agent: Haiku (`model: "haiku"` set explicitly, general-purpose).
gstack: no gstack skill covers graph refresh; used the graphify skill (`. --update`) directly.

## Commands
1. Read SKILL.md and `references/update.md`. Interpreter from `graphify-out/.graphify_python`.
2. Temporary root `.graphifyignore` (compass.md, compass_artifact_*), removed afterwards. 0 nodes in the final graph have a `compass` source_file.
3. `detect_incremental(.)`: 31 new/changed, 0 deleted (code 4, document 16, image 11, paper 0); corpus 665 files. Not a whole-corpus re-extract.
4. AST on 3 changed .py files (compare.py, test_claude_code_contract.py, test_compare.py): 144 nodes, 374 edges. run_pilot.sh not AST-extracted (non-AST suffix, as before).
5. Semantic cache check: 0 hits, 16 docs uncached -> 1 chunk -> 1 Haiku agent. 11 images (SVG/PNG diagrams and charts) skipped for cost; manifest rows cleared (11), so the next --update re-queues them.
6. `save_semantic_cache` 16 files. `build_merge` replaced 158 nodes from re-extracted sources, 1 exact dedup, no deletions to prune: 11328 nodes, 29325 edges.
7. Cluster + report with auto labels (top-degree member + " group", 819 communities). `to_json` shrink guard did NOT trigger (graph grew from 11310). Health: 0 dangling/missing; 38 self-loop edges.
8. `graphify export html`: aggregated, 819 community nodes, 1713 cross edges.
9. Manifest saved (Step 9 logic), cost.json run 12 appended, temp sidecars removed.

## Counts
- Before: 11310 nodes, 29292 edges, 836 communities. After: 11328 nodes, 29325 edges, 819 communities. Header date 2026-10-17.

## Tokens and models
- 1 Haiku chunk agent: 214,152 tokens total (no in/out split; cost.json in/out recorded as 0 with the total in the note).

## Sanity query
- `graphify query "GOAL_LINE_ERE solo_loop run_pilot" --budget 1500`: found GOAL_LINE_ERE node (docs/PLAN_T233), the solo-loop stop-test node in test_claude_code_contract.py, solo skill node; BFS truncated at 42 of 322 nodes. Header date today.
- `graphify-out/cache/last_query_stamp` restored with `git checkout`.

## Notes
- Graph is a snapshot of the working tree. This log itself and the T-230/T-231 log changes are not in the graph. No commits, branches, pushes.
