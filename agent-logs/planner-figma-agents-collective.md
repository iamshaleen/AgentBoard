# Planner log: Figma wireframes for Agents Collective

- Date: 2026-10-28. Worktree `plugin-idea-pivot-d74050`, branch `claude/project-pivot-plan-2afb77`, HEAD `eca425f`.
- Role and model: planning agent, Opus 5.5 (`claude-opus-5-5`). Ran alone (no parallel agents).
- Deliverable: `docs/collective/PLAN_figma_wireframes.md` (draft v1; first written at `docs/PLAN_figma_agents_collective.md`, moved on the coordinator's instruction). Not self-approved; needs a separate Opus 5.5 `/plan-eng-review`.
- Files written: only the plan and this log. No branch, commit or push. AGENTS.md not read or touched.

## gstack

- `/plan-design-review` loaded through the Skill tool; preamble ran (`SESSION_KIND: interactive`, proto 1).
  Its interactive gates (scope question, per-issue AskUserQuestion, mockup board, outside voices) do not
  fit a non-interactive planning sub-agent; I auto-decided with the recommended defaults and recorded each
  one in plan §12 and the GSTACK REVIEW REPORT. The 7 design passes were applied while writing (hierarchy,
  states, journey, specificity, responsive, accessibility, trust). gstack designer mockups not generated:
  the Figma build itself is the visual, and generation would spend credits.
- `/plan-eng-review` conventions used for the numbered, file-and-step plan shape.

## graphify

- `graphify query "agents collective console canvas figma wireframe" --budget 2000`: partly useful (pointed
  at `docs/wireframes/figma-make/src/data.ts`, the T-238 conflicts node and the nodeterm reviewer note);
  the rest came from Read and grep on the plan and logs. The CLI touches
  `graphify-out/cache/last_query_stamp` (already modified in the worktree before this task); nothing else
  written under `graphify-out/`. Graph stale: no (no code changed).

## Figma tools consulted (read-only)

- `whoami`: one plan, "Shaleen Apple's team", `team::1694348867754254520`, tier starter, seat **View**, role admin.
- `get_figma_skill`: `skill://index.json`, `figma-use/SKILL.md`, `figma-create-new-file/SKILL.md`, `figma-generate-design/SKILL.md`.
- No `create_new_file`, `create_session`, `use_figma` or other write tool called. No file-read tools
  (`get_screenshot`, `get_metadata`, `get_libraries`) called, so no read quota used.
- Web: Figma MCP rate-limit page (View/Collab: up to 20 read calls per month; write tools exempt, `use_figma`
  not named) and the Figma plans page (Starter: 3 files).

## Key findings for the orchestrator

1. U2_CHECK failed on the first plan path (`docs/` outside `docs/collective/`). Resolved: the plan was
   moved to `docs/collective/PLAN_figma_wireframes.md`, which U2_CHECK excludes.
2. The Figma seat is View on a Starter team: file creation may be refused, and the 20-per-month read limit
   may also cover `use_figma`. The plan tries once, stops on refusal or quota error, and asks the user.
3. Prior AgentBoard Figma work (T-238) was a read-only Figma Make import; no write-side pitfalls existed to reuse.

## Revision 2 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-figma-agents-collective.md`, verdict REQUIRED CHANGES (5 items), relayed
  by the coordinator. Model: Opus 5.5, ran alone. gstack: `/plan-eng-review` conventions for the revision
  (no preamble rerun). graphify: none (plan-text edit only). Figma tools: none called in this revision.
- Changes to `docs/collective/PLAN_figma_wireframes.md` (a "Revision 2 changes" table at the top lists them):
  1. Untrusted rule split: long peer content in UntrustedBlock or the wrapper; short peer fields plain
     text, never links (§0, legend, per-screen check, §11.5).
  2. T1-T8 and I1-I3 marked PROPOSED display labels (§6 note, K7, S05 key row and notes, S06 title row,
     M05 notes, legend); sample UUIDs added in §6; every S10 tool-call argument and result now uses
     id-shaped values (no name as `workspace_id`).
  3. B0 loads `plugin-api-standalone.index.md` and `working-with-design-systems/wwds.md`; §8 rule 7
     explains the fixed-width ancestor requirement; new rule 9 and PRELUDE `minTextWidth()`; a result
     under 20 px fails and is fixed on the nearest hugging ancestor; §11.8 updated.
  4. §10 R3 stops on any permission, seat, edit-access, file-limit, rate-limit or quota error from any
     tool at any step; B1, §8 rule 8 and §12 R1 point to it.
  5. Cover hub row, status row, S04a bridge card and notes, and the legend now show the A2A core and the
     bridge's A2A member messages (P8a) as Approved and only external always-on agents (P8b) as Later.
  - Recommended items also applied: S01 options labelled "defaults, pending O1/O6"; S04b/S04c header
    choice explained; `get_figma_skill` counted in `readCallsUsed` (stop at 15 before B22; at most 18 in all).
  - Q1-Q6 defaults kept and listed as assumptions A1-A6 (§12a).
- Not changed: the pre-existing `U2_CHECK` failure the reviewer found (AGENTS.md `d18b628`, graphify plan
  `66aa0fe`) is outside this plan; recorded as an unresolved decision for the user. AGENTS.md not read,
  written or deleted. Graph stale: no.
