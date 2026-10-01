# graphify-runner-2 log (T-073)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## What ran
- `/graphify update .` via the graphify skill's `--update` flow (references/update.md), repo root. Incremental, not a full rebuild.
- `detect_incremental`: 235 files (178 code, 56 docs, 1 image, ~279,784 words). 109 changed/new (79 code, 30 docs), 126 unchanged (99 code, 26 docs, 1 image), 1 deleted (`services/errors.py`).
- AST on the 79 changed code files: 2288 nodes / 7085 edges (1.5 s). Semantic cache: 0 hits / 30 docs. 4 general-purpose subagents (chunks: orchestrator.md alone; 10 agent logs; 13 reviews/UI.md/small logs; 6 README/CLAUDE/templates). The first dispatch was killed by a session rate limit (HTTP 429) before writing any chunk; all 4 were re-dispatched and all completed with early partial writes then final files. Every file reported read fully (line counts matched wc -l, orchestrator.md 1131/1131). No chunk failed on the second run.
- `build_merge` (prune deleted, replace-on-re-extract: 1378 old nodes replaced, 27 pruned, 6 dedup) then cluster, analyze, report, labels, `graphify export html`. Manifest saved; cost.json appended; temp files removed.

## Result
- graph.json: 5188 nodes, 13626 edges, 260 communities (199 shown, 61 thin omitted). Was 4107 / 11113 / 194. Diff: +1467 nodes, +4356 edges, -386 nodes, -1843 edges. 90% EXTRACTED, 9% INFERRED (avg 0.91).
- Step 4.5 health: 0 dangling, 0 missing, 0 collapsed, 20 self-loop edges (`GRAPH HEALTH WARNING: 20 self-loop edges`). All are AST `calls` edges (e.g. `*_init`, `dom-shim.mjs`); probably `__init__`/recursion or same-name resolution artifacts. Not fixed (graphify not modified).
- graph.html is the aggregated community view (5188 nodes > 5000 limit; 260 community nodes), so no node-level HTML.
- Build time: ~1.5 s AST + merge/cluster/export a few seconds; wall clock dominated by subagent extraction (~3.3 min longest chunk), plus the rate-limit interruption.

## Manifest behaviour (the "everything changed" question)
- Worked correctly this time: detect_incremental flagged 109 of 235 (126 skipped as unchanged; ast_hash/semantic_hash + mtime in `manifest.json`). The 109 were genuinely new/edited (79 code, 30 docs, many logs/tests edited since last run). The earlier "all changed" is likely because the previous manifest was stamped while the corpus was actively being edited or written by the previous run itself; not reproducible here. After the run, a second `detect_incremental` shows 1 new file (`agent-logs/verifier-final.md`, created concurrently by verifier-final after my detect), 235 unchanged, 0 deleted. Manifest has 235 entries.

## Acceptance checks
- New files present: admin.py, maintenance.py, api/webhook_bridge.py, tests/test_db_transactions.py, docs/UI.md, docs/reviews/{code-review,deferred-security-register,e2e-mvp,gate-w2,gate-w3,logic-review,owasp-review}.md, 44 `src/agentboard/ui/**` files.
- Deleted: `services/errors.py` absent from graph.json source files; `api/ebhooks.py` and a `migrations/` path never appear (the earlier "ebhooks" hits were the substring of `webhooks`).
- `graphify query "status_service publish webhook delivery" --budget 1200`: start nodes include current `publish()` (status_service.py L361), `delivery_worker.py`, `status_service.py`, `_publish()`; `webhook_bridge` did NOT appear in the query output even at budget 6000 (truncated BFS of 550 nodes); `graphify explain "webhook_bridge.py"` works (imports delivery_worker, maintenance, sender; imported by operations.py, wiring.py).
- `graphify explain "maintenance.py"`: community "Maintenance Loop", degree 31, contained `run_once()`, imported by webhook_bridge.py.

## Coverage gaps / notes
- `agent-logs/verifier-final.md` and this log were created after detection, not in the graph (next update will pick them up).
- Community labels: 70 largest hand-named; remaining 190 auto-named from top-degree nodes ("X / Y cluster"). `.graphify_labels.json.sig` is a stale signature file from an earlier run.
- Token cost recorded as 0 (subagent tokens not split into in/out; ~125k tokens each for chunks 1-3 approx, ~85k chunk 4).
- Edges from docs to code-module ids not emitted by chunks were resolved/dropped by build (0 dangling in final graph).
- `graphify reflect` / `save-result` not run; no `reflections/` dir.

## Output paths
`/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/graphify-out/{graph.json,graph.html,GRAPH_REPORT.md,manifest.json,cost.json,cache/}`
