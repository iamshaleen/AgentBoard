# Design log: Agents Collective console UI

- Date: 2026-11-12. Role: planner, plan self-reviewer and designer in one, by explicit user directive for this task only. Model: **Fable 5.2 (`claude-fable-5-2`)**. Ran alone; no sub-agents were spawned.
- Scope held: design deliverables under `docs/collective/design/`, the plan, this log. No product code, template, route, header or config change. No commit, push, branch or PR. `AGENTS.md` not opened. Nothing written under `graphify-out/` by hand.

## Process conflict to know about

Two files appeared during this run that this run did not write: `agent-logs/planning-collective-ui-design.md` (Opus 5.5 planner, 13:05) and `agent-logs/reviewer-collective-ui-design-plan.md` (Opus 5.5 reviewer, 13:10, verdict REQUIRED CHANGES).

- At the start of this run neither that log nor `docs/collective/PLAN_collective_ui_design.md` existed (checked). The other planner then wrote a plan to that path (its log gives sha256 `62e662c3…`). **This run's write of its own plan at 13:06 replaced that file without having seen it.** The other plan is not in git and cannot be recovered from this worktree.
- The reviewer's log records the hash of this run's plan (`eeefed44…` at that time) but its findings cite the other plan's sections. Its verdict therefore applies to the other plan. This run's plan has only a self-review.
- The reviewer's findings were read as review input and checked against source. Adopted, already satisfied and not adopted items are listed in the plan's addendum.

## Skills run and how each was adapted

| Skill | Used for | Adaptation |
|---|---|---|
| `apple-design` | Motion, materials, type, reduced-motion rules | Applied as written: press feedback on pointer-down, transitions for interruptibility, damping/response springs shipped as `linear()` tokens, velocity handoff and momentum projection in `motion.js` and `specimen.js`, one translucent material, size-specific tracking, reduced motion/transparency/contrast overrides |
| gstack `/design-consultation` | Design system | Non-interactive: no AskUserQuestion, no outside voices (logged nothing; not opted in), no competitive browsing, no paid mock-ups (`$D` not called). Path B (HTML preview) used: `preview.html`. Fonts verified by fetching their Google Fonts CSS (HTTP 200 for all three). Output written to `docs/collective/design/DESIGN.md` in the open spec format (`gstack-design-md check`: `spec`), not the repo root; `CLAUDE.md` untouched |
| gstack `/design-shotgun` | Variants | HTML fallback path, no image generation (spend not requested). Three directions for the task screen in `variants/`, with a comparison board. The choice was auto-decided (no user at the board); no `approved.json` or taste-profile update was written |
| gstack `/design-html` | Final screens | Freeform mode. Deviations: no Pretext text-layout engine, no `contenteditable`, no `~/.gstack` output path, multi-page in one run. Reason: the product is a strict-CSP, server-rendered console and the brief scoped output to this folder. Craft floor applied (title, description, favicon, skip link, landmarks, `aria-current`, scale-snapped values, motion rules). `gstack-design-lint`: one fix pass, one rerun |
| graphify | Orientation | See below |

No gstack skill fits "write a design log"; done directly. `/plan-eng-review` was not run on the plan: the directive was self-review, and it is recorded as a self-review, not an approval.

## graphify queries

- `graphify query "collective console templates html routes css" --budget 2500`: named `console_workspaces.py` and `CollectiveSettings`; mostly test nodes. Partly useful (confirmed there is no template directory).
- `graphify query "console_page _list_html untrusted peer-written history deleted-history" --budget 1500`: surfaced `deleted_workspace_history_page`, `Untrusted` (`services/untrusted.py`), `run_console_operation`, `console_agents.py`, `console_tasks.py`, `consent.py`, `login.py`. Useful as a file list.
- Everything after that was Read and Grep on `src/agents_collective/` (source wins; hooks reported the graph stale for these files). No `graphify update` was run.
- `graphify-out/cache/last_query_stamp` was already modified at session start; the read-only query CLI touches it.

## Files produced

- `docs/collective/PLAN_collective_ui_design.md`: plan, self-review, addendum.
- `docs/collective/design/DESIGN.md`: design system (tokens in front matter, rationale, do's and don'ts, risks, decisions log).
- `docs/collective/design/SCREENS.md`: screen to route to source map, states, "Proposed" items, CSP and static-asset deltas for security review, verification, open questions.
- `docs/collective/design/tokens.css`, `collective.css`: proposed product CSS.
- `docs/collective/design/motion.js`: proposed optional sheet gesture.
- `docs/collective/design/index.html` (gallery), `preview.html` (specimen), `variants/index.html` plus three variant pages.
- `docs/collective/design/screens/`: `login`, `consent`, `join`, `workspaces`, `workspace`, `invites`, `members`, `agents`, `tasks`, `task`, `history`, `deleted-history`, `privacy`, `erasure`, `keys`, `states` (sixteen `.html` files, each with its other states below the main state).
- Review harness only: `review.css`, `review.js`, `gallery.css`, `gallery.js`, `specimen.js`.
- The sixteen screens were generated by a throwaway Python script kept outside the repository (session scratchpad). The HTML files are the source of truth from here on.

## Verification

- Served the folder on `127.0.0.1:8765` (stopped afterwards by PID) and drove gstack's headless browser (`$B`; Aside is not installed on this machine).
- All sixteen screens at 375px, light and dark: document width equals viewport width; no element past the right edge.
- Screenshots inspected: task (desktop light, phone dark), agents (desktop, phone), members (desktop), workspace with the sheet open (phone light, desktop dark), specimen, gallery, variants board.
- No console messages on the sixteen screens, specimen or gallery.
- Contrast computed for 26 text token pairs: all at or above 4.5:1 (lowest 5.48:1).
- Design lint: blocking findings fixed (focus ring fade, colour literals outside tokens, pure white/black, middle-dot meta strings, `overflow-x`). Accepted with reason: the middle dot inside two `<option>` labels (existing server format), word budgets (review states share the page), 22px checkbox and spinner flagged as control heights.
- Not verified: real phones, screen readers, Safari and Firefox, the drag gesture by touch, self-hosted fonts. Three states (sign-in failure, consent bootstrap, export unavailable) and one corrected error code were added after the screenshot pass and were rebuilt but not re-screenshotted.

## Source facts checked while designing

Ownership transfer makes the old owner an admin; an owner cannot leave; agent conflict and too-large messages; export and erasure are off by default and dev-only (404 `workspace_not_found` when off); export needs a recent interactive session; erasure status is JSON `{"state": "accepted_pending_erasure"}`; history actors are Member, Agent or System only; callback failures redirect to `/login?error=sign_in_failed` with no message.

## Graph

Docs changed (new files under `docs/collective/` and `agent-logs/`). **The graph is stale for these docs.** No code changed. Only a graphify-runner should refresh it.
