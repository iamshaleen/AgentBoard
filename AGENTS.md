## File to Strictly avoid reading, writing, modifying and deleting
- Do not read/write/modify/delete `CLAUDE.md`

## Orchestration — NON-NEGOTIABLE (USER DIRECTIVE 2026-10-16, binding)
- **The orchestrator only orchestrates and delegates.** It does not write or edit code, docs or config itself; every change is handed to a sub-agent. Its own work is limited to scoping the task, briefing agents, checking their results and reporting to the user.
- **Every change starts with a point-by-point plan, made by the planning agent.** Before any code or docs change, a planning agent on **GPT-6.1 Sol (`gpt-6.1-sol`)** writes a numbered plan listing each change and exactly where it goes (file, and function or section). The orchestrator delegates this; it never writes the plan itself. Coders work from that plan and do not start before it exists.
- **Every plan is reviewed before any coding starts.** A separate reviewer agent (not the planner; GPT-6 Astra (`gpt-6-astra`), gstack `/plan-eng-review`) checks the plan for correctness, completeness, missed files and callers, test coverage and risk, and returns approve or a list of required changes. The planner revises and the plan is reviewed again until it is approved. Coders start only from an approved plan, and the review outcome is recorded in the agent log.
- These rules override any skill step or convenience shortcut. If a task seems too small to delegate, it is still delegated.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, do NOT run `graphify update .` (or any other command that writes to `graphify-out/`) yourself. Note in your agent log that the graph is stale; only a graphify-runner agent refreshes it (see the Graph snapshot and query safeguards below).

### Graphify skill — every agent (USER DIRECTIVE 2026-10-05, binding)
- Applies to the orchestrator AND every sub-agent it spawns (coder, fixer, verifier, reviewer, architect, investigator, janitor, release, …).
- Use the installed graphify skill (`/graphify`, `~/.codex/skills/graphify/SKILL.md`) whenever the task needs codebase orientation: finding where something lives, who calls/imports what, the blast radius of a change, or how two modules relate. Read-only subcommands: `/graphify query "<q>"`, `/graphify path "A" "B"`, `/graphify explain "X"` (CLI: `graphify query|path|explain|affected`). Do this BEFORE broad grep/glob sweeps; skip it for a known file/line edit.
- Only a graphify-runner agent runs the write subcommand `/graphify . --update` (see the one rule below). Every other agent that changes code or docs notes "graph stale" in its log.
- Say in your log which graphify queries you ran and whether they helped (or why you fell back to Read/Grep).

### Graph snapshot and query safeguards
- The graph is a navigation aid and a SNAPSHOT, not the source of truth: verify hits against source (source wins). It also indexes `docs/` and `agent-logs/`; prefer results whose `src=` is under `src/agents_collective/`. Check the build time (`graphify-out/GRAPH_REPORT.md` header, `graphify-out/manifest.json`) before trusting recency.
- Query with identifiers/filenames (matching is case-folded substring on node labels, no synonyms), e.g. `graphify query "_SafeArgumentParser" --budget 3000`. `graphify path` is directed: add `--undirected` if it finds none.
- One rule: do NOT edit or write into `graphify-out/`, and do NOT run `graphify update .` yourself. Do not run unlogged AST-only rebuilds that replace the graph without a cost record. Only a graphify-runner agent refreshes it via `/graphify . --update`; if your task changes code or docs, note in your log that the graph is stale.
- CLI not on PATH? Use `$(cat graphify-out/.graphify_python) -m graphify <args>`. Never block on the graph; fall back to Read/Grep.

## gstack — every process (USER DIRECTIVE 2026-10-07, binding)
- The orchestrator AND every sub-agent use gstack skills for each stage of work they cover; the process-to-skill table is in the global `~/.codex/AGENTS.md` ("Use gstack for every process"). In this repo the usual mapping is: planning/architect `/autoplan` or `/plan-eng-review`; investigator `/investigate`; reviewer `/review` (+ `/codex` second opinion); security `/cso`; verifier/QA `/qa-only` or `/qa`, `/test-audit`; perf `/benchmark`; docs `/document-release`, `/diagram`; browsing `/browse` only; push/PR `/ship` only when the user asked.
- The installed gstack entrypoint is `~/.codex/skills/gstack/SKILL.md`; resolve stage skills from the current session catalog (for example, planning/review uses `~/.codex/skills/gstack-plan-eng-review/SKILL.md`). The orchestrator names the gstack skill to use in every sub-agent prompt. Each agent says in its log which gstack skill it ran, or why none fit. Luna developer briefs also name ponytail as required below.
- gstack and graphify work together: graphify for codebase orientation, gstack for the workflow. Repo rules (no new branches, no push/PR/merge unless asked, graphify-out only via a graphify-runner, never `pkill -f`) override any skill step.

## Model roles and concurrency (USER DIRECTIVE 2026-10-16, binding, NON-NEGOTIABLE)
- Applies to every task, the orchestrator AND every sub-agent it spawns. Use the available Codex delegation interface and set the model explicitly on each subagent invocation when supported (`model: "gpt-6-astra" | "gpt-6.1-sol" | "gpt-6-luna"`); never silently rely on the inherited default. If delegation or explicit model selection is unavailable, report that limitation rather than claiming the requested model was used. This section supersedes any earlier model split (e.g. "code = GPT-6 Luna, review = GPT-6.1 Sol").
- **GPT-6 Astra (`gpt-6-astra`, `model: "gpt-6-astra"`):** plan review and architecture review.
- **GPT-6.1 Sol (`gpt-6.1-sol`, `model: "gpt-6.1-sol"`):** planning, architecture creation, implementation/code fixes only, orchestration/task delegation, and review of shipped or built items (code review, release review, verification of finished work)
- **GPT-6 Luna (`gpt-6-luna`, `model: "gpt-6-luna"`):** implementation, code builds, quick answers, summaries, simple extraction; anything that should be done instantly. For Luna agents assigned implementation, code fixes, or builds, resolve `ponytail:ponytail` from the current session skill catalog and read its installed instructions before work. Use default full semantics unless the user selects a level, and identify ponytail in the agent log. If the catalog entry and fallback `/Users/shaleen/.codex/plugins/cache/ponytail/ponytail/5.3.3/skills/ponytail/SKILL.md` are unavailable, report the missing skill and stop developer work. Ponytail requires the smallest complete change, reuse of existing code, preserved validation/error handling/security/accessibility, proportionate checks, and disclosure of unchecked work and risks. It supplements gstack and the approved plan and cannot bypass delegation, separate Astra review, scope, or other safeguards; it is not required for quick answers or extraction alone.
- **One task at a time.** No parallel sub-agents working on multiple tasks, unless the tasks have no correlation or dependency on each other AND the files they ship or modify are fully disjoint. When in doubt, run them sequentially.
- Each agent states in its log which model it ran as and, if it ran alongside another agent, why the tasks were independent.
