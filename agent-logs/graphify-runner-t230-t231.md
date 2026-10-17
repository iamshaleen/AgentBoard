# graphify-runner (T-230 / T-231 refresh) log

Date: 2026-10-17. Worktree: `.claude/worktrees/agentboard-capability-assessment-a3119d`. Runner model: Sonnet 5.5; chunk agents: Haiku (`model: "haiku"` set explicitly, general-purpose).

gstack: no gstack skill covers graph refresh; used the graphify skill (`. --update`) directly.

## Commands
1. Skill `graphify` with `. --update`; read `references/update.md`. Interpreter from `graphify-out/.graphify_python`.
2. Exclusion of `compass.md` and `compass_artifact_*`: wrote a temporary root `.graphifyignore` (the skill's detect honours it), ran detection, then deleted the file after the build. Verified: no changed file matched `compass`, and 0 nodes in the final graph have a `compass` source_file.
3. `detect_incremental(.)`: 99 new/changed, 0 deleted (code 41 incl. json/sh/toml, document 48, image 10, paper 0). Not a whole-corpus re-extract (corpus 654 files).
4. AST on the 19 changed .py files: 1290 nodes, 3958 edges. Non-AST code suffixes (.json, .sh, .toml) not extracted, as in T-229.
5. Semantic cache check: 0 hits, 48 docs uncached. 3 chunks of 16 -> 3 Haiku agents. 10 images (SVG charts and diagrams, 2 PNG) were skipped deliberately for cost; their manifest rows were left unstamped (10 cleared), so the next --update will re-queue them.
6. `save_semantic_cache` for 48 files. `build_merge` (replaced 1008 nodes from re-extracted sources, no deletions to prune): 11310 nodes, 29292 edges, 57 hyperedges. Dedup notes on orchestrator.md and docs/DESIGN_ADDENDUM.md label clashes (kept first label).
7. Cluster + report with auto labels (top-degree member + " group", 836 communities; not hand-written, same as T-229). `to_json` shrink guard did NOT trigger (graph grew from 10908 nodes), no force needed.
8. `graphify export html`: aggregated view (836 community nodes, 1602 cross edges).
9. Manifest saved (Step 9 logic), cost.json run 11 appended, temp sidecars removed, `.graphifyignore` removed.

## Counts
- Before: 10908 nodes, 28748 edges, 783 communities. After: 11310 nodes, 29292 edges, 836 communities. Header date 2026-10-17.
- Health: no dangling or missing endpoints reported.

## Tokens and models
- Chunk agents (all Haiku): 245,502 + 343,247 + 240,844 = 829,593 total (no in/out split available). cost.json run 11 records in/out as 0 with the total in the note (same convention as earlier runs; all-time in/out remain 0).

## Sanity query
- `graphify query "MCPServer streamable_http_app list_tools profile" --budget 1500`: BFS truncated at 47 of 458 nodes; mostly tests plus `StreamableHTTPSessionManager`, `McpEndpoint`, `Mcp`. It did not list server.py nodes inside the budget. Direct check on graph.json: 83 nodes from `src/agentboard/mcp_server/server.py` including `McpEndpoint`, `_BoardMCP`, `.list_tools()`, `._listing_request()`, `profile_of()`, `_request_of()`. `MCPServer` and `http` appear as source-less external nodes. So v2 names are present but the query itself is noisy.
- `graphify-out/cache/last_query_stamp` restored with `git checkout`.

## Notes
- Graph is a snapshot of the working tree at this time. No commits, branches, pushes.
