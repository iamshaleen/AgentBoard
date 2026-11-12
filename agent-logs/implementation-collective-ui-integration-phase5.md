# Implementation log: Collective UI integration, Phase 5 (members and invitations)

- Date: 2026-11-12. Role: implementer. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone; no sub-agents.
- Plan: rev 5, sha256 `524e4d6a146070da7fd713aa42ea12fd9838394cb6e8b0db90de1a76b9d2c03a` (verified). Phase 5 only; Phase 6 not started. No commit/push/branch. `AGENTS.md`, `graphify-out/`, `docs/collective/design/` untouched. Server stopped by PID.
- gstack: `/verify` by hand; browser pane tools for the visual check. graphify: no query.

## Changes
- `api/console_members.py`:
  - `_form` gets optional `button_class` (default output byte-identical; with a class and `kind='invite-create'` the button is `<button class='…' disabled>`).
  - `members_page` (5.1): breadcrumb (generic "Workspace", G3), `<h1>Members</h1>` with the own-role badge, `ws_nav(…, "members")`, `legend()`, rows via `row_item(…, stack=True)` (`peer_inline(label)`, role badge, "You" badge from `self_member_id`, warn badge when flagged, note via `peer_inline`, or "No participation note" when empty (D7 copy), then role/revoke forms under `.actions`), a rail with "Your note" (textarea keeps the user's text unaltered), "Leave workspace" and (owners) "Transfer ownership" in `<details class='disc'>`. Everything evaluated as before; no new data fetch; `member_list` call unchanged.
  - Mandatory markup untouched: `<label>New owner <select name='member_id' required>…</select></label>`, `<input type='hidden' name='confirmed' value='true'>`, both `<input type='checkbox' data-confirm required>` confirmation labels (no class added), `<option value='{id}'>{label · role}</option>`, bare `<option>admin</option>` role options. The "no candidates" branch keeps its sentence and a disabled button (now `<button class='btn btn--secondary' disabled>`), with no `name='member_id'` and no `<option value=`.
  - Only status/result elements: `<p role='status'></p>` then `<section data-result hidden aria-live='polite'></section>`, both after `<main` and before any other status element (the flagged notice is a badge, not a `role='status'`).
  - `invites_page` (5.2): breadcrumb, `<h1>Invitations</h1>`, `ws_nav(…, "invites")`, rows (role badge, `uses/max uses` in mono, state badge with tone, the relevant date as mono `YYYY-MM-DD` with a state label: Expires / Expired / Created / Revoked, and the unchanged revoke form for every row), the create form unchanged apart from `class='field'` on labels and `class='btn'` on the (still disabled) button, the JS note with identical text (now `<p class='note'>`), `rel='next'` link wrapped in `<div class='pager'>`.
- `api/console_ui.py`: `row_item(..., stack=False)` keyword for the design's `row--stack`; unit-tested.
- `tests_collective/test_join_pages.py`: `:143` and `:911` (the plan's `:907`) now use `<button\b[^>]*>…</button>` regexes (the `disabled` check kept for the transfer button). `:820-833`, `:908-909`, `:1326-1330` unchanged.
- `tests_collective/test_console_form_contract.py` (+2): 5.3 test (`_FirstStatus` parser: on members, invites, `/join` code entry and `/join` preview the first `[role=status]` is an empty `<p>`), and a hostile-text test (display name and notes with `<b>`, `<script>`, quotes and a newline: inert in `.pi`, the own-note textarea keeps `\n` and text unaltered, transfer option label escaped, invites row structure, dates, tones, JS note verbatim, result block, class coverage).
- `tests_collective/ui_preview.py`: more users and states: member (Ines Carvalho), a hostile-named member with a markup note containing a newline, plus invitations in several states (active, exhausted, revoked).

## Phase 0.4 snapshots
The first run showed my first rail order (note, transfer, leave) failing the unchanged members snapshot; I reordered to note, leave, transfer (today's document order) and all seven original snapshot tests then pass unchanged.

## Gate 5
| Check | Result |
|---|---|
| `ruff check .` / `ruff format --check .` | pass / pass (426 files) |
| mypy `src tests examples tests_collective` | Later verification found the same repo-wide baseline of 16 errors in 7 files. Collective source mypy passed. |
| Targeted (form contract, join pages, members, invites, console ui) | 199 passed, 149 skipped, run before the last two test additions; form-contract module then 13 passed, 12 skipped |
| C: full Collective suite + coverage gate | Later verification recorded an initial 168 passing tests and 144 passing targeted Phase 5 PostgreSQL tests. The subsequent full Collective SQLite run before review corrections recorded 2,251 passed, 1,512 skipped, and 92% coverage. The corrected UI matrix on SQLite and disposable PostgreSQL 17 recorded 397 passed and 12 skipped. |
| D: U2 boundary (full CI command incl. untracked-files check) | pass (rc 0) |
| F: browser via `ui_preview.py` | see below |

### Browser check (built-in pane, helper app)
- Owner at 375 px light: members page (title, role badge, wsnav, legend, rows with You/role badges, role select + Save role + Revoke per row, hostile member name and note shown as literal text with the note's newline wrapped, "Your note" form, "Leave workspace" and "Transfer ownership" disclosures; opened: select "Dev Patel · admin", confirm checkboxes, buttons); invites page (rows: member/viewer badges, mono counts, state badges exhausted/active/revoked, Revoke buttons, "New invitation" form).
- JS on: Create invitation showed the link and code in the two secret-style blocks and removed the form; saving the owner note redirected (page reloaded) and the new note showed in the owner row, inert (`<b>x</b>` literal). JS off: the served HTML has the Create invitation button `disabled`.
- Roles: admin sees Role and Revoke for non-owner others (role options member/viewer), Leave only (no transfer); viewer sees note and Leave only and the "viewer" role badge.
- 1280 px light (members), 1280 px dark (invites), 375 px dark (members): correct two-column layout, tab bar only on phone. No console messages. Not screenshotted: 1280 px dark members, 375 px light for plain member role.

## Observations / deviations / decisions needed
- Plan 5.2 names the nav key `"invitations"`; the Phase 2 helper's key is `"invites"` (used here).
- Invite dates in mono wrap at the hyphens on a 375 px row ("Created 2026-" / "11-12"). Cosmetic. A `white-space: nowrap` rule on `.mono` inside `.sub` would fix it but is outside the closed CSS list; not changed.
- The transfer and leave confirmation labels cannot carry `check`/`check--danger` (their markup is mandatory byte for byte), so the checkbox sits inline next to its button; usable, less polished than the design. Decision: leave as is, or allow wrapper-only styling in a later polish phase.
- The role `<select>` has bare options (hard rule 1) and so shows "admin" first for every row regardless of the member's current role (existing behaviour, not changed).
- Rail order is note, leave, transfer (today's order, required by the unchanged snapshot) rather than the design's transfer-before-leave.
- No `Content scan flagged` `role='status'` in these pages, so the 5.3 invariant holds for members/invites; the join preview still has the D11 defect (Phase 9.3).

## Graph
Graph stale: `api/console_members.py`, `api/console_ui.py`, `ui_preview.py`, tests. Only a graphify-runner agent should refresh `graphify-out/`.
