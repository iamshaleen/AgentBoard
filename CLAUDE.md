## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, do NOT run `graphify update .` (or any other command that writes to `graphify-out/`) yourself. Note in your agent log that the graph is stale; only a graphify-runner agent refreshes it (see the AgentBoard notes below).

### AgentBoard notes for the graphify section above
- The graph is a navigation aid and a SNAPSHOT, not the source of truth: verify hits against source (source wins). It also indexes `docs/` and `agent-logs/`; prefer results whose `src=` is under `src/agentboard/`. Check the build time (`graphify-out/GRAPH_REPORT.md` header, `graphify-out/manifest.json`) before trusting recency.
- Query with identifiers/filenames (matching is case-folded substring on node labels, no synonyms), e.g. `graphify query "status_service publish webhook delivery" --budget 3000`. `graphify path` is directed: add `--undirected` if it finds none.
- One rule: do NOT edit or write into `graphify-out/`, and do NOT run `graphify update .` yourself (an unlogged AST-only rebuild replaces the graph and leaves no cost.json entry, T-142). Only a graphify-runner agent refreshes it via `/graphify update .`; if your task changes code or docs, note in your log that the graph is stale.
- CLI not on PATH? Use `$(cat graphify-out/.graphify_python) -m graphify <args>`. Never block on the graph; fall back to Read/Grep.
