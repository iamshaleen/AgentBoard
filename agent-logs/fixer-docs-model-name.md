# Fixer: removed-model name in docs (T-229 follow-up)

Agent: docs fixer (Haiku 5.5). Scope: docs and diagrams only. No commits, branches, pushes. graphify-out/ not touched; graph is stale for these files (only a graphify-runner refreshes it). No graphify query run (not needed for a known-file edit). Server on 127.0.0.1:8781 not touched.

## Files changed
- `docs/CHANGES_vs_main.md`: 11 hits reworded neutrally (section 5 heading and body, items 3, the removed-model CLI folder note, the dependency and completeness rows, the history row, section 8). All facts and numbers kept. The user's quoted instruction is now paraphrased. The only remaining hit is the plan file name on line 153 (allowed).
- `agent-logs/verifier-final-gate.md`: line 12 label naming the removed model changed to "Removed-model grep". Result unchanged.
- `agent-logs/coder-readme-results.md`: NOT in the list given in the task, but it contained 5 hits that failed the plan grep (lines 5, 74, 75, 77, 81). Reworded neutrally, same way. Flagged for the user because it is outside the named list.
- `docs/diagrams/agentboard-architecture.mmd`: removed box label is now `Old live-test harness<br/>(removed in T-229)`.
- `docs/diagrams/agentboard-test-tooling.mmd`: removed box label is now `Old live-test harness (removed in T-229)<br/>harness/, analyze.py, ...` (remaining detail lines unchanged).
- Regenerated (same file names): `docs/diagrams/agentboard-architecture.{svg,png,excalidraw}`, `docs/diagrams/agentboard-test-tooling.{svg,png,excalidraw}`.

## How the diagrams were regenerated
gstack `/diagram` skill (Skill tool), offline bundle, same method as `agent-logs/architect-changes-vs-main.md`:
- Bundle staged at `$TMPDIR/gstack-render/gstack-diagram-render-ec759ca41239ff88.html`.
- `gstack-render.ts` with `--wait-selector '#done'` and three `--eval`/`--out` pairs per diagram (mermaid SVG, 1950px PNG, mermaid-to-excalidraw). Source passed as base64.
- Output: `ENGINE=browse`, all six artifacts `OK`. PAGE_ERRORS on both: `Error processing Mermaid diagram: Error: SubGraph element not found`, the known subgraph limitation already recorded in the architect log (excalidraw is a single image element, same as before).
- Visual check: both PNGs read with the Read tool. Removed box text reads correctly in both, no model name, layout legible, edges and legend unchanged.

## Verification
Plan section 6 item 8 grep, run exactly as written:
```
(no output)  rc=1
```
Second grep (removed-model terms, same pattern as item 8, over `docs/diagrams docs/CHANGES_vs_main.md README.md`):
```
docs/CHANGES_vs_main.md:153:`docs/PLAN_T229_remove_gemini.md`; review: `docs/reviews/T229-review.md`.
```
Only the plan's own file name, which the plan's grep also allows (line whose only hit is the plan file name). Literal case-insensitive grep for the removed-model terms over `docs/diagrams` (mmd, svg, png, excalidraw) and `README.md` returns nothing except that same line in CHANGES_vs_main.md.

## gstack
`/diagram` skill ran (preamble healthy, `SKILL_START_PROTO: 1`). Its proactive-prompt instruction was not answered (sub-agent, cannot ask). Telemetry off.

## Graph
Graph stale for: docs/CHANGES_vs_main.md, docs/diagrams/*, agent-logs/verifier-final-gate.md, agent-logs/coder-readme-results.md.
