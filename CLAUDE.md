## File to Strictly avoid reading, writing and deleting
- Do not read/write/delete `AGENTS.md`

## Orchestration — NON-NEGOTIABLE (USER DIRECTIVE 2026-10-16, binding)
- **The orchestrator only orchestrates and delegates.** It does not write or edit code, docs or config itself; every change is handed to a sub-agent. Its own work is limited to scoping the task, briefing agents, checking their results and reporting to the user. A **Sonnet 5.5 (`claude-sonnet-5-5`)** agent takes the orchestrator role.

## Task Planning
- **Every change starts with a point-by-point plan, made by the planning agent.** Before any code or docs change, a planning agent on **Opus 5.5 (`claude-opus-5-5`)** writes a numbered plan listing each change and exactly where it goes (file, and function or section). The orchestrator delegates this; it never writes the plan itself. Coders work from that plan and do not start before it exists.
- **Every plan is reviewed before any coding starts.** A separate reviewer agent (not the planner; Opus 5.5, gstack `/plan-eng-review`) checks the plan for correctness, completeness, missed files and callers, test coverage and risk, and returns approve or a list of required changes. The planner revises and the plan is reviewed again until it is approved. Coders start only from an approved plan, and the review outcome is recorded in the agent log.
- These rules override any skill step or convenience shortcut. If a task seems too small to delegate, it is still delegated.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, do NOT run `graphify update .` (or any other command that writes to `graphify-out/`) yourself. Note in your agent log that the graph is stale; only a graphify-runner agent refreshes it (see the AgentBoard notes below).

### Graphify skill — every agent (USER DIRECTIVE 2026-10-05, binding)
- Applies to the orchestrator AND every sub-agent it spawns (coder, fixer, verifier, reviewer, architect, investigator, janitor, release, …).
- Use the installed graphify skill (`/graphify`, `~/.claude/skills/graphify/SKILL.md`) whenever the task needs codebase orientation: finding where something lives, who calls/imports what, the blast radius of a change, or how two modules relate. Read-only subcommands: `/graphify query "<q>"`, `/graphify path "A" "B"`, `/graphify explain "X"` (CLI: `graphify query|path|explain|affected`). Do this BEFORE broad grep/glob sweeps; skip it for a known file/line edit.
- Only a graphify-runner agent runs the write subcommand `/graphify . --update` (see the one rule below). Every other agent that changes code or docs notes "graph stale" in its log.
- Say in your log which graphify queries you ran and whether they helped (or why you fell back to Read/Grep).

### AgentBoard notes for the graphify section above
- The graph is a navigation aid and a SNAPSHOT, not the source of truth: verify hits against source (source wins). It also indexes `docs/` and `agent-logs/`; prefer results whose `src=` is under `src/agentboard/`. Check the build time (`graphify-out/GRAPH_REPORT.md` header, `graphify-out/manifest.json`) before trusting recency.
- Query with identifiers/filenames (matching is case-folded substring on node labels, no synonyms), e.g. `graphify query "status_service publish webhook delivery" --budget 3000`. `graphify path` is directed: add `--undirected` if it finds none.
- One rule: do NOT edit or write into `graphify-out/`, and do NOT run `graphify update .` yourself (an unlogged AST-only rebuild replaces the graph and leaves no cost.json entry, T-142). Only a graphify-runner agent refreshes it via `/graphify . --update`; if your task changes code or docs, note in your log that the graph is stale.
- CLI not on PATH? Use `$(cat graphify-out/.graphify_python) -m graphify <args>`. Never block on the graph; fall back to Read/Grep.

## gstack — every process (USER DIRECTIVE 2026-10-07, binding)
- The orchestrator AND every sub-agent use gstack skills for each stage of work they cover; the process-to-skill table is in the global `~/.claude/CLAUDE.md` ("Use gstack for every process"). In this repo the usual mapping is: planning/architect `/autoplan` or `/plan-eng-review`; investigator `/investigate`; reviewer `/review` (+ `/codex` second opinion); security `/cso`; verifier/QA `/qa-only` or `/qa`, `/test-audit`; perf `/benchmark`; docs `/document-release`, `/diagram`; browsing `/browse` only; push/PR `/ship` only when the user asked.
- The orchestrator names the gstack skill to use in every sub-agent prompt. Each agent says in its log which gstack skill it ran, or why none fit.
- gstack and graphify work together: graphify for codebase orientation, gstack for the workflow. Repo rules (no new branches, no push/PR/merge unless asked, graphify-out only via a graphify-runner, never `pkill -f`) override any skill step.

## Model roles and concurrency (USER DIRECTIVE 2026-10-16, binding, NON-NEGOTIABLE)
- Applies to every task, the orchestrator AND every sub-agent it spawns. Set the model explicitly on every Agent call (`model: "opus" | "sonnet" | "haiku"`); never rely on the inherited default. This section supersedes any earlier model split (e.g. "code = Haiku, review = Sonnet").
- **Opus 5.5 (`claude-opus-5-5`, `model: "opus"`):** planning, plan review, architecture creation and architecture review, and review of shipped or built items (code review, release review, verification of finished work).
- **Sonnet 5.5 (`claude-sonnet-5-5`, `model: "sonnet"`):** strictly perform only code/implementation fixes and orchestration/task delegation.
- **Haiku 5.5 (`claude-haiku-5-5`, `model: "haiku"`):** code implementation, code builds, quick answers, summaries, simple extraction; anything that should be done instantly.
- **One task at a time.** No parallel sub-agents working on multiple tasks, unless the tasks have no correlation or dependency on each other AND the files they ship or modify are fully disjoint. When in doubt, run them sequentially.
- Each agent states in its log which model it ran as and, if it ran alongside another agent, why the tasks were independent.
- If multiple tasks are to be performed, plan, arrange and execute the tasks in a logical order in which they should be performed to avoid re-work and have the latest available information at any point in time.
