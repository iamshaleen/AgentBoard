# Planning log: Agents Collective console UI design

- Date: 2026-11-12. Role: planning agent. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, with no parallel sub-agents.
- Output: `docs/collective/PLAN_collective_ui_design.md` (sha256 `62e662c397fa3799d70f6da24a221967d8669b5eb3ab1bddfd3777bfd97046c0` at the time of writing). Status DRAFT. It needs a separate Opus 5.5 `/plan-eng-review` APPROVE before any design work starts.

## gstack skills
- Planning followed the `/plan-eng-review` structure: scope, inventory, numbered dependency-ordered steps, constraints, tests/acceptance, risks, open questions. I did **not** invoke `/autoplan`, because it auto-decides its own reviews and the repo rule requires a separate reviewer agent. The interactive `/plan-eng-review` belongs to that reviewer.
- I read the SKILL.md headers of `/design-consultation`, `/design-shotgun` and `/design-html` (read-only) to find their side effects. design-consultation's Phase 6 writes a root `DESIGN.md`. design-shotgun calls a paid image or vision provider (OpenAI or Gemini). design-html can fall back to an `esm.sh` CDN Pretext import. The plan mitigates all three (§D.3, §D.4/Q2, §D.9).
- The `apple-design` skill is in the session's skill list, but I found no file for it under `~/.claude/skills`. The plan's apple-design mapping (§C) is written from the skill's description. The executor loads the skill itself at step 1.

## graphify
- `graphify query "agents_collective console template route"`: identified `console_workspaces.py`, `login.py` and `CollectiveSettings` as entry points. Mostly test noise.
- `graphify query "console_workspaces console_tasks console_members html render page"`: confirmed that the HTML lives in the `api/console_*.py`, `join.py`, `login.py` and `consent.py` string builders and that there are no templates. This helped orientation.
- I then fell back to Read and Grep (source wins; the graph is stale) for the route list, the page shells, the CSP, the error rendering, task states and `console_actions`.
- I made no writes to `graphify-out/`. `graphify-out/cache/last_query_stamp` was already modified at session start, and the read-only query CLI touches it.

## Changes
- I added only the plan file and this log. No code, tests, config or existing docs were changed. **The graph is not stale because of this task**: only docs were added.
- I did not read or touch `AGENTS.md`. No commit, push, branch or PR.

## Key findings recorded in the plan
- There are six HTML shells with inconsistent titles and CSPs, no CSS other than the history timeline, no dark mode, no shared nav or sign-out, and JSON error envelopes on HTML routes.
- The consent page is a doctype-less fragment. The API key list shows raw JSON. Erasure status is JSON. Logout returns a blank 204.
- Export, erasure and messaging are feature-flagged and off by default, so the designs must show their disabled states.

## Open questions (repeated from the plan)
Q1 executor model ("Fable 5.2" vs the repo's Opus/Sonnet/Haiku rule). Q2 spend approval for design-shotgun image generation. Q3 whether Figma is wanted now. Q4 whether flagged features are in P2 or deferred. Q5 product name: "Agents Collective" vs "Collective".
