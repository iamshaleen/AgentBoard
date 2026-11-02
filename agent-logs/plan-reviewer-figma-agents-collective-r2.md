# Plan re-check: Figma wireframes for Agents Collective, Revision 2

Target: `docs/collective/PLAN_figma_wireframes.md` Revision 2 (1,213 lines), scoped to the five required items in `agent-logs/plan-reviewer-figma-agents-collective.md`, plus assumptions A1-A6.
Date 2026-10-28. HEAD `eca425f`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted.
- Figma: no tool called this round (the figma-use rules were read in round 1).
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify: none run (plan-text check only).
- The `U2_CHECK` failure is a separate, known matter (committed AGENTS.md change and the graphify plan location), not caused by this plan. Per the coordinator, it does not block this review.

## Items

| # | Where checked | Result |
|---|---|---|
| 1 Untrusted rule | §0 (lines 44-51), legend 00.2, §9 per-screen check (line 1083), §11.5 | **Fixed.** Long peer content (brief for non-authors, versions, message bodies, tool results) goes in an UntrustedBlock or the wrapper. Short fields (names, titles, list and event lines) are plain text, never links, marked only via `untrusted_fields`. This matches plan §4.13 and P4.2. |
| 2 Task ids | §6 (lines 322-336), K7, S05 note 8 (603), S06 (611), M05 (827), legend (891), S10 JSON (757-777), A4 | **Fixed.** T1-T8 and I1-I3 are PROPOSED display labels with "short task numbers" notes. S10 tool calls use UUID-shaped `workspace_id`, `task_id`, `item_id` and `from_member` values. |
| 3 figma-use refs and width trap | B0 (lines 1029-1031), §8 rules 8-9 (936-944), PRELUDE `minTextWidth()` (979-985), §9 check, §11.8 | **Fixed.** B0 loads both required references and reads `.d.ts` only in targeted parts. The helper returns the narrowest visible HEIGHT-wrapping text. Below 20 px fails, fixed by giving the hugging ancestor a fixed width and re-checking. |
| 4 Stop rule | §10 R3 (1109-1116), §8 rule 8 (938), B1 (1041), §12 R1 | **Fixed.** Any permission, seat, edit-access, view-only, file-limit, uncovered page-limit, rate-limit or quota error from any tool stops at once and returns the B1 question. No retries, seats, accounts, plan changes or other teams. A read-budget stop is set at 15 before B22. |
| 5 A2A placement | Cover hub row (863), status row (877-878), S04a notes 5-6 (531-532), legend (884, 897), §11.7 (1143) | **Fixed.** P8a (A2A core, bridge member messages) is APPROVED and before the console. Only P8b (external always-on agents, forwarder) is LATER. |

The recommended items were also applied: S01 options are marked "default, pending O1/O6"; the S04b/S04c header choice is explained; `get_figma_skill` calls are counted.

**Assumptions A1-A6** (§12a): teal accent, Inter + JetBrains Mono, light theme only, proposals shown and marked, two mobile frames, static frames. All sane, and all overridable by the user.

**New problems:** none found.
- Minor: the label "R3" names both the §10 stop rule and a §12 risk-table row (page limit). Every cross-reference says "§10 R3", so it is unambiguous for the builder.

## Verdict: **APPROVE**

**Plan approved for the Figma coder: start B0.**

User awareness before B0 (not blocking):
- The Figma seat is View on Starter. The build stops at the first refusal or quota error.
- A1-A6 defaults apply unless the user overrides them.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-check Revision 2 | Approval before the Haiku Figma coder | 2 | clean | Items 1-5 fixed in the cited sections; A1-A6 sane; 0 required |

VERDICT: APPROVE. Plan approved for the Figma coder: start B0.
OUTSIDE COVERAGE / CROSS-MODEL: none.

NO UNRESOLVED DECISIONS
