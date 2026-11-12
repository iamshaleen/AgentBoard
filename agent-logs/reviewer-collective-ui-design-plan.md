# Plan review: Agents Collective console UI design

- Date: 2026-11-12. Role: plan reviewer (not the planner). Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, no parallel agents.
- Reviewed: `docs/collective/PLAN_collective_ui_design.md`, sha256 `eeefed44eca06cd4f12a9946b97e88f54135828a0a83697cae3dc87538802bd8`. The planner log still records `62e662c3…`, so the plan changed after the log was written.
- **VERDICT: REQUIRED CHANGES.** Re-review needed after the planner revises the plan.

## gstack / graphify
- `/plan-eng-review` is not in this session's available-skills list. It exists only at `~/.claude/skills/gstack/plan-eng-review`. I followed its structure by hand, adapted to a design plan: scope, inventory against source, dependencies, failure modes, tests/acceptance, risks.
- I read the `/design-consultation`, `/design-html`, `/design-review`, `/plan-design-review` and `/design-motion` SKILL.md files read-only to check their side effects.
- `graphify query "agents_collective HTMLResponse page route console"` returned mostly noise (tests, figma-make data). The graph is stale, so I used Read and Grep on `src/agents_collective/`. Source wins.
- No writes except this log. I did not touch `graphify-out/` or `AGENTS.md`, and made no commit or push.

## Verified against source (correct in the plan)
login.py login_page (3 variants, CSP `style-src 'none'`, no lang/viewport); logout returns 204; consent show_consent fragment with no doctype, plus completion and `_local_failure` copy; console_keys raw JSON `<pre>` list, one-time reveal, no lang/viewport; console_workspaces `_page` title "Workspaces", history style hash, restore script; list, overview and nav; the three history empty-state copies; tasks list and detail, `_task_forms`, the 7 task states (models/work.py) and the `TaskConsoleActions` fields; agents page copy, limits, messaging gate and two "Next" cursors; members and invites `_page` CSP and `_forms.js`; join code regex, "No-JavaScript submission is disabled.", "Joining grants access only…" and "Outcome unknown…"; privacy JSON attachment; erasure confirm copy, JSON status. Gaps G1–G12 are real.

## Findings that drive required changes
1. **Unapproved design files already exist.** `docs/collective/design/tokens.css` (13:07) and `collective.css` (13:09) are untracked and were created after the plan (13:06), before any approval. They describe a "Ledger" system, name non-default fonts first (Bricolage Grotesque, Source Sans 3, JetBrains Mono), put peer text in mono (against plan §C.9), and use `collective.css`, while §E expects `components.css`.
2. Q1–Q6 orchestrator decisions are not reflected. The plan still lists them as open questions.
3. Paid/outside-provider calls go beyond `/design-shotgun`. `/design-consultation` Phase 5, `/design-html` (`$D prompt`, `$D generate`, `$D check`) and `/design-review` all call `$D` (OpenAI/Gemini). `$D extract` auto-writes DESIGN.md. `/design-html` offers an "impeccable" engine download. `/plan-design-review` offers Codex "outside voices".
4. `/design-html` always emits Pretext JS, either as an inline module or from `esm.sh`. A committed `*.pretext.html` would carry CDN JS into the repo.
5. Missed states: `/login?error=sign_in_failed` (google_callback 303) shows the plain sign-in page and no error. The consent bootstrap `GET /oauth/consent?pending=…` (bootstrap_consent) is a bare "Continue" form fragment. §A.1 says "Five" shells but lists six.
6. TaskDetail exposes member and agent IDs only, with no names. The page prints the raw `claimant_member_id`.
7. "No one-click destructive actions" conflicts with today's one-click Revoke, Disable, Cancel and Release. `_parse_key_input` rejects extra fields, so adding a checkbox field would break the forms.
8. "Never a link" for peer text conflicts with S5/S10, where peer names and titles are labels on navigation links.
9. §F.5 allows `img-src 'self'/data:`, but console CSPs are `default-src 'none'` (no img or style). 404 non-disclosure appears only in step 7, not in §F.
10. Scope is too large for one run: about 16 screens × many states × 2 widths × 2 themes, plus a TRACE matrix, a contrast table and an a11y pass.

The required change list is in the reviewer's hand-off report to the orchestrator.

## Graph
This task changed no code or docs, so the graph is not stale from this review.
