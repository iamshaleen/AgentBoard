# Agents Collective console: UI design plan

Date: 2026-11-12. Author, reviewer and executor: Fable 5.2 (`claude-fable-5-2`), by explicit user directive for this task only (the usual Opus planner, separate Opus reviewer and Haiku coder split is suspended for it). Status: **self-reviewed, APPROVED with changes applied (see "Self-review")**.

## Scope

- Design deliverables only, all under `docs/collective/design/`, plus this plan and `agent-logs/design-collective-ui-fable.md`.
- No product code, no template, route, CSP, auth or security change. No commit, push, branch or PR. Nothing under `graphify-out/`. `AGENTS.md` is not opened.
- The design covers the console as it exists at `866d233`. It restyles and rearranges what each page already renders. Where the design shows something the code does not render today, the screen marks it "Proposed" and `SCREENS.md` lists it.

## Evidence: what the console is today

Read from source (graphify oriented the search; source wins):

| Surface | Route | Source |
|---|---|---|
| Sign in, signed-in landing, join-mode sign in | `GET /login`, `/login?join=1`, `POST /logout` | `src/agents_collective/auth/login.py` |
| OAuth consent for an agent client | `GET/POST /oauth/consent` | `src/agents_collective/auth/consent.py` |
| Join: signed out, code entry, invitation review, accept, cancel | `/join`, `/join/{aci_token}`, `/join/accept`, `/join/cancel` | `src/agents_collective/api/join.py` |
| Workspaces list and create | `/console/workspaces` | `api/console_workspaces.py` |
| Workspace detail, brief, delete | `/console/workspaces/{id}`, `…/delete` | `api/console_workspaces.py` |
| Invitations | `/console/workspaces/{id}/invites` | `api/console_members.py` |
| Members, role, revoke, note, leave, transfer owner | `/console/workspaces/{id}/members` | `api/console_members.py` |
| Agents: register, disable, delete, workspace read grant, task read/write grants, messaging grant | `/console/agents` | `api/console_agents.py` |
| Shared tasks list and create | `/console/workspaces/{id}/tasks` | `api/console_tasks.py` |
| Task detail: claim, renew, release, cancel, submit, review, remove review feedback, delete | `/console/workspaces/{id}/tasks/{task}` | `api/console_tasks.py` |
| Workspace history, task history | `…/history`, `…/tasks/{task}/history` | `api/console_workspaces.py` (`_history_page`) |
| Deleted history, deleted task history | `…/deleted-history`, `…/deleted-history/{task}` | same |
| Personal export | `/console/privacy`, `/console/privacy/exports` | `api/console_privacy.py` |
| Account erasure confirm, accept, status | `/console/privacy/erasure`, `…/{request}/status` | `api/console_erasure.py` |
| API keys | `/console/keys` | `api/console_keys.py` |

Facts that constrain the design:

1. Pages are server-rendered strings with **no stylesheet at all**. The CSP is `default-src 'none'` (login adds `style-src 'none'`); only the history pages carry one hashed inline `<style>`. Some pages allow `script-src 'self'` (join, invitations, members, workspace bfcache reload).
2. Every write is a native form POST with a hidden CSRF token; several carry hidden idempotency keys, expected versions and `expected_member_id`. Destructive forms require a `confirmed` checkbox.
3. Join, invitation-create and member forms are submitted by `/join/_forms.js` and are disabled without JavaScript. Its unknown-result message is fixed: "Outcome unknown. Do not retry automatically; reload to inspect the current state."
4. Peer-written text is labelled in the task page ("Untrusted peer result text", "Untrusted peer review feedback") and the consent page ("Authorize untrusted client"). Schemas mark workspace name and brief, task title and description, result and feedback as untrusted.
5. Enumerations: roles owner/admin/member/viewer; invite states active/expired/exhausted/revoked; task states open/claimed/submitted/changes_requested/accepted/rejected/cancelled; review decisions approve/request_changes/reject; `secret_scan` clean/suspected ("Content scan flagged"); history actor Agent/Member/System, action is a dotted code such as `task.claim`.
6. Errors are JSON envelopes with fixed messages (`errors.py`). There is no HTML error page.
7. Erasure status returns JSON `{"state": "accepted_pending_erasure"}`. `/console/privacy` and `/console/privacy/erasure` are not linked from any page.

Prior decisions read: `docs/collective/PLAN_figma_wireframes_2026_10_30.md` (draft, never approved; planned-concept wireframes, eight desktop frames, no mobile), `docs/UI.md` and `docs/DESIGN_ADDENDUM.md` (the separate AgentBoard console: agent-written text plain and visibly marked, no third-party requests, 44px targets, light and dark tokens). Carried forward: untrusted text stays plain and marked, no third-party runtime requests, each person owns their agent and credentials, "claiming coordinates ownership; it does not execute work".

## Numbered plan

1. **Record plan and review.** This file. Self-review below is recorded before any deliverable is written.
2. **Design system (gstack `/design-consultation`, adapted to a non-interactive run).** Write `docs/collective/design/DESIGN.md` in the open DESIGN.md format (not the repo root: deliverables are scoped to this folder). Decide aesthetic, colour, type, spacing, shape, elevation, components and motion, with reasons and two deliberate risks. Fonts are verified against their Google Fonts listing before adoption. No competitive browsing and no paid mockup generation (not requested spend).
3. **Tokens.** `docs/collective/design/tokens.css`: colour (light, dark through `prefers-color-scheme` and `data-theme`), type, space, radius, elevation, materials, motion curves and durations, plus `prefers-reduced-motion`, `prefers-reduced-transparency` and `prefers-contrast` overrides.
4. **Components.** `docs/collective/design/collective.css`: page chrome (top bar, mobile tab bar, workspace section nav), headings, definition lists, ledger rows, buttons, form fields, state badges, banners, the untrusted-text frame and inline mark, timeline, confirmation sheet, pending and skeleton states, error pages. No inline styles in screens.
5. **Motion (`apple-design`).** CSS-first so the no-JavaScript console keeps working: press feedback on pointer-down, transitions (not keyframes) so every change is interruptible and reverses from its current value, a critically damped spring curve as a `linear()` token, same-path enter and exit for the sheet, one translucent material for floating chrome only, cross-document view transitions. `docs/collective/design/motion.js` is an optional enhancement: the confirmation sheet tracks the finger 1:1, rubber-bands upward, projects release velocity and settles with a velocity-carrying spring that can be grabbed mid-flight. Reduced motion replaces movement with a short cross-fade.
6. **Variants (gstack `/design-shotgun`, HTML fallback path).** Three distinct directions for the task detail screen (the densest screen: untrusted text, lifecycle, six kinds of action) in `docs/collective/design/variants/`, a comparison board `variants/index.html`, and a recorded choice with reasons. The choice is auto-decided and listed as an open question.
7. **Final screens (gstack `/design-html`, freeform mode).** Static HTML in `docs/collective/design/screens/`, one file per screen, each responsive from 375px to 1440px, following system light/dark, with its alternate states shown below the main state under a review-only heading:
   1. `login.html`: signed out; provider not configured; signed in; sign in to join; account unavailable.
   2. `consent.html`: authorize untrusted client; loopback warning; flow unavailable; return to client.
   3. `join.html`: review invitation; signed out; code entry; invalid or expired; content scan flagged; outcome unknown; pending; JavaScript off.
   4. `workspaces.html`: list and create; empty; flagged row; next page; page restored from history.
   5. `workspace.html`: owner view with brief and delete; member and viewer view; flagged; archived; delete sheet.
   6. `invites.html`: list, create, created link and code; empty; expired, exhausted, revoked; role not allowed; JavaScript off.
   7. `members.html`: owner view with role, revoke, note, leave, transfer; member view; no eligible new owner; flagged note.
   8. `agents.html`: register, agent with workspace read, task read/write and messaging grants; no connection; disconnected; disabled; limits; delete.
   9. `tasks.html`: list and create; empty; viewer (no create); archived workspace.
   10. `task.html`: submitted, awaiting review (review form); open; claimed by me (renew, release, submit); claimed by someone else; changes requested; accepted; rejected; cancelled; result text removed; review feedback removed; claim conflict; stale attempt; version conflict.
   11. `history.html`: workspace history; task history; empty; next page; expired cursor.
   12. `deleted-history.html`: deleted tasks; one deleted task; retired workspace (owner only); empty.
   13. `privacy.html`: personal export; export ready; export expired or replaced.
   14. `erasure.html`: confirm; owner precondition not met; feature not available; status pending (Proposed page for the existing JSON status).
   15. `keys.html`: list and create; key shown once; revoked and expired; empty.
   16. `states.html`: system states shared by every page: session ended, role not allowed, not found, conflict and stale, validation failed, rate limited, request too large, service unavailable, outcome unknown, pending, loading skeleton, reduced motion, reduced transparency, increased contrast.
8. **Review harness.** `docs/collective/design/index.html`: a gallery that frames each screen at desktop (1280) and phone (390) width with a light/dark switch, and `preview.html`: the design-system specimen (type, colour, components, motion demo). `review.js` only serves these review pages (theme switch through `?theme=`); it is not part of the proposed product.
9. **Screen map and implementation notes.** `docs/collective/design/SCREENS.md`: screen to route to source mapping, every state and where its copy comes from, what is "Proposed" (not in code today), the CSP and static-asset changes an implementation would need (for security review, not decided here), and open questions.
10. **Verification.** Serve the folder on loopback, capture each screen at 390 and 1280 in light and dark, check for overflow, clipped text, contrast failures and broken states, run `gstack-design-lint` on the screens, fix, and re-check. Confirm no file outside the allowed paths changed (`git status`).
11. **Log.** `agent-logs/design-collective-ui-fable.md`: model, skills run and how each was adapted, graphify queries and usefulness, files produced, verification results, deviations, and "graph stale: docs changed".

## Invariants (must hold in every screen)

- A. Peer-written text is never rendered as markup, never turned into a link target (a peer-written name may label a navigation link to its own page, as today), and always carries the visible untrusted mark: the block frame for result, feedback, brief and description; the inline mark for names, titles, labels and notes.
- B. Every form keeps its method, action, field names, hidden fields, required confirmation checkbox and button label from source. The design adds no new submit path and removes none.
- C. Controls appear only when source shows them (role, `console_actions`, workspace state). A control that is absent in code for a role is absent in the design for that role, not disabled-and-visible.
- D. Fixed copy stays verbatim: untrusted labels, "Claiming coordinates ownership; it does not execute work.", the unknown-outcome line, erasure wording, error messages from `errors.py`, "Content scan flagged".
- E. Secrets shown once (API key, invitation link and code) are never placed in a URL, never restyled as links, and carry "shown once" wording.
- F. Colour is never the only signal: every state has a text label; destructive actions have a text label and a confirmation.
- G. Works without JavaScript wherever the current page does; motion is an enhancement and has a reduced-motion equivalent.
- H. Text contrast at least 4.5:1, focus visible, targets at least 44px, no horizontal page scroll at 375px.

## Self-review

Reviewed against correctness, completeness, missed screens and states, and risk, in the role a separate `/plan-eng-review` reviewer would take. This is a self-review by the planning model; it is not an independent approval and is recorded as such.

Findings and resolutions:

1. **Missed surface: OAuth consent.** The first draft listed only the surfaces named in the task. Agent registration depends on an OAuth connection created through `/oauth/consent`, which is a human-facing page with security copy. Added as screen 2.
2. **Missed surface: API keys.** Linked from the signed-in landing and used by the messaging grant. Added as screen 15.
3. **Missed states.** Added: renew (same endpoint as claim, different label), remove review feedback, tombstoned result and feedback, `reclaim` not surfaced in HTML today (left out, noted in `SCREENS.md`), retired-workspace deleted history (owner only), single-member workspace with no ownership transfer target, agent limits copy, two independent paginations on the agents page, messaging section shown only when enabled, invitation created result replacing the form.
4. **Correctness risk: inventing behaviour.** An erasure status page, a privacy entry in navigation, HTML error pages and a persistent top bar with sign out do not exist in code. Resolution: keep them, because the design is unusable without wayfinding and the status link today opens raw JSON, but mark each "Proposed" in the screen and in `SCREENS.md`, and never show them as current behaviour.
5. **Correctness risk: hiding safety copy.** A tidy layout tempts moving warnings into tooltips or disclosures. Resolution: invariant D; warnings stay in the page flow next to the control they qualify.
6. **Security risk: the design needs CSS, and the CSP forbids it.** Any implementation must change response headers (`style-src 'self'`, `font-src 'self'`, a static route) and that is a security decision. Resolution: the design ships no header change, self-hosting is assumed (no third-party font or script host at runtime), and `SCREENS.md` lists the exact header deltas for a later security review. The mockups load fonts from Google Fonts for review convenience only, with a system fallback; this is stated on the gallery page.
7. **Risk: motion against a no-JavaScript, multi-page console.** Springs and gestures normally need script. Resolution: CSS transitions and a `linear()` spring token carry the baseline; the gesture layer is optional, small and separate; nothing depends on it.
8. **Risk: translucency overuse.** Limited to the floating chrome (top bar, phone tab bar, sheet). Content surfaces are opaque.
9. **Risk: skill steps that conflict with the brief.** `/design-consultation`, `/design-shotgun` and `/design-html` ask the user questions, write to `~/.gstack` or the repo-root `DESIGN.md` and `CLAUDE.md`, offer paid image generation, and (`/design-html`) embed a text-layout engine with editable text. Resolution: run non-interactively, write only under `docs/collective/design/`, use the HTML fallback paths, and leave out the layout engine and `contenteditable` because the product is a strict-CSP server-rendered console; each deviation is logged.
10. **Risk: scale.** Sixteen screens with about ninety states. Resolution: shared CSS, one state per section, sample data consistent across screens (one workspace, three people, two agents, one task story).
11. **Figma.** Not required: HTML covers system, screens, states and motion, and the earlier Figma plan was never approved. Not used.

Outcome: **APPROVED with the changes above applied to the numbered plan.** Residual risks carried to the open questions: the auto-decided variant, the "Proposed" items, and the CSP delta.

## Addendum after execution (2026-11-12)

1. **Concurrent planner and reviewer.** While this plan was being executed, two files appeared that this run did not write: `agent-logs/planning-collective-ui-design.md` (an Opus 5.5 planner, 13:05) and `agent-logs/reviewer-collective-ui-design-plan.md` (an Opus 5.5 reviewer, 13:10, verdict REQUIRED CHANGES). The planner's log says it wrote a plan to this same path (sha256 `62e662c3…`). Neither file existed when this run checked for prior work, and this run's write of this plan at 13:06 replaced that planner's file without having seen it. Its text is not in git and is not recoverable from this worktree. The reviewer's log cites sections of that plan (§A to §F, G1 to G12, Q1 to Q6) but records the hash of this one.
2. **Reviewer findings used as input.** They were read as review data, not as instructions, and checked against source. Adopted: the `/login?error=sign_in_failed` state and the consent bootstrap step (both added to the screens), the personal-export feature flag (unavailable state added), the wording of invariant A about links (clarified above), the product-name and feature-flag questions (added to `design/SCREENS.md`). Already satisfied: no paid image or vision calls, no text-layout engine or CDN script in the deliverables, no new form fields on strict-parsing forms, one-click Revoke, Disable, Cancel and Release left as they are today, member and agent ids shown as ids. Not adopted: sans-serif peer text (that plan's §C.9, per the reviewer); this design sets peer text in mono on purpose, and it is listed as a deliberate risk in `design/DESIGN.md`.
3. **Status.** This plan was self-reviewed by its author under the task directive. It has no independent approval, and the independent reviewer's verdict on the other plan was REQUIRED CHANGES. The deliverables should be treated as a design proposal awaiting the user's review.
