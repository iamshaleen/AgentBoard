# graphify-runner log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## What ran
- `/graphify update .` on the repo root. The existing graph.json was present, so the `--update` flow (references/update.md) ran.
- `detect_incremental` reported all 181 files as new/changed (the tree is a moving snapshot, and the semantic cache had 0 hits). All were re-extracted: 143 code (AST, 3271 nodes / 10088 edges), 37 docs + 1 svg (38 semantic files, 5 general-purpose subagents, no API key needed).
- Merged via `build_merge` (1 deleted file pruned: migrations/env.py), re-clustered, labelled the top 45 communities by hand (the rest auto-labelled by dominant file), exported graph.html.
- Result: 4107 nodes, 11113 edges, 194 communities. Diff vs the old graph: +495 nodes, +856 edges, -35 nodes, -43 edges. Health: no dangling, missing or collapsed edges; 16 self-loops.
- Cleaned up the temp files. Wrote only under graphify-out/ and this log.

## Caveats
- The UI_SPEC.md chunk-1 subagent read only lines 1-1132 of 1606, so UI_SPEC sections 5-7 tail are not extracted. coder-fx-1.md was read to line 430 of 543.
- cost.json records 0 tokens because the subagent usage was not itemised.

# graphify-runner (T-216..T-222 wave refresh) 2026-10-07

Model: Sonnet 5.5 (claude-sonnet-5-5). HEAD f124355 + working tree.

- Invoked the installed graphify skill via Skill tool (`. --update`, references/update.md); no bare `graphify update .`. No gstack skill covers graph refresh (none used). No model API key -> host-agent subagents for semantic extraction.
- Secret hygiene: detect_incremental covered 530 files; none under `examples/live_test/.secrets/`, `examples/live_test/runs/`, `*.env`, `*.token`, `agents.json`, `.venv`, `*.db` (checked all 530 manifest keys, 0 hits). skipped_sensitive was empty. No ignore file needed. (docs/live-test/runs/*/analysis.md|summary.md are committed summaries and ARE indexed, by design.)
- detect_incremental: 198 changed (114 code, 58 docs, 26 PNG), 0 deleted. AST 114 files -> 4819 nodes / 15520 edges. Semantic: 84 cache misses (prompt-file stamp change), 22 general-purpose chunk agents (big docs split by line range, 4 vision chunks of 5-7 PNGs). All 84 cached. Caveat: chunk 13 agent (3 big review docs) reported headings scan + targeted excerpts, not line-by-line.
- build_merge: 11369 nodes / 30194 edges / 617 communities (prior 9166 / 24545 / 578). Dedup 20 (19 exact, 1 fuzzy). 59 chunk edges with cross-chunk targets (chunks 7, 17) dropped as dangling by the merge; health: 0 dangling/missing/collapsed in the merged extraction, 34 self-loop edges (warning, was 24).
- Labels: reused from prior graph by member overlap where possible; others "<top node> group". Title "AgentBoard".
- cost.json entry added: input/output 0, subagent_total_tokens_reported=2233998 (22/22 agents reported usage, total only). Manifest saved, 0 unstamped semantic files. graph.html regenerated (aggregated, 617 community nodes). Temp/chunk files cleaned.
- Sanity: `graphify query "TurnGate gate.py live_test harness"` -> TurnGate (examples/live_test/harness/gate.py L58), test_livetest_harness_gate.py, loop.py, agent.py (AgentRunner), pacer-related nodes. `graphify explain "_agreeing_run"` -> src/agentboard/policy.py L766 (degree 8; calls corroborates, _ends_run; called by _platform_outcome). Both helped; no Read/Grep fallback needed.
- Graph is now a snapshot of f124355 + working tree docs at run time; later edits make it stale again.
