# Implementation log: Collective UI integration, Phase 4 (tasks pages) + rev 4 `_delete_form` classes

- Date: 2026-11-12. Role: implementer. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone; no sub-agents.
- Plan: rev 4, sha256 `a7b4adc873505b94e9af4845491eca304e813334ed99a7c3e9cb3dc7730fcf57` (verified). Phase 4 only; Phase 5 not started. No commit/push/branch. `AGENTS.md`, `graphify-out/`, `docs/collective/design/` untouched. Server stopped by PID.
- gstack: `/verify` by hand; browser pane tools for the visual check. graphify: no query.

## Changes
- `api/console_workspaces.py` `_delete_form` (rev 4 rule, applies to workspace, task and agent callers at once): label gets `class='check check--danger'`, button `class='btn btn--danger'`; form tag, both hidden inputs, the checkbox input, label text and button text byte-identical. Unit-tested with the full literal output.
- `api/console_agents.py` `_form` (4.1): keyword-only `button_class: str | None = None`; `None` gives the old `<button>` byte for byte, otherwise `<button class='{escaped}'>`. No other caller changed.
- `api/console_tasks.py`:
  - `tasks_page` (4.2): breadcrumb (workspace name via `peer_inline`), `<h1>` workspace name and a role badge (from the already-loaded `workspace_get` payload), `ws_nav(..., "tasks")`, "Shared tasks" heading, the fixed sentence, `legend()`, `row_link` rows (`peer_inline(title)` + state badge with a tone), the Next link unchanged (`<a href='?cursor=…&limit=…'>Next</a>`, wrapped in `<div class='pager'>` only when a cursor exists). The create form and its new "New task" heading/section sit inside the unchanged `state == "active" and role != "viewer"` gate; fields unchanged, labels carry `class='field'`, button `btn`. No new data fetch: `task_list` and `workspace_get` only, as before.
  - `task_page` (4.3): generic breadcrumbs from ids, `<h1>` via `peer_inline`, the lifecycle strip `_lifecycle(state)` (`open`/`claimed`/`submitted`; `changes_requested` in the Claimed slot; `accepted`/`rejected` in the final slot; `cancelled` as `life life--ended` with one item), the fixed sentence, `legend()`, left column (description as `peer_block`, `dl` with Claim owner in mono and expiry, result section with meta = author member id, "via agent" when set, created_at; review decision badge and feedback block; "Task history" link) and a right `<aside class='rail'>` with the forms (omitted when there are none).
  - `_task_forms` (4.4): same conditions, forms, hidden fields and document order as before. Forms are grouped under fixed headings emitted only when a group has a form: "Claim" (claim, renew, release), "Other actions" (cancel, delete), "Submit a result", "Review this result" (redact, review). Group order was chosen to equal today's emission order, so the 0.4 raw-tag snapshots pass unchanged. Button classes: `btn` for claim, submit and review; `btn btn--secondary btn--small` for renew, release and cancel; `btn btn--danger-outline btn--small` for redact. The delete form sits inside exactly one `sheet("del-task", …)` with its `sheet_trigger` (D6), placed in the "Other actions" section (the sheet is a popover, so document order of the forms is unchanged). The submit `<textarea>`, review `<select>` and every option/input start tag are untouched; wrapper classes only (`field` on labels, `form--well` div).
- `tests_collective/ui_preview.py`: more seeded states (changes requested, rejected, cancelled, a tombstoned result and feedback, a hostile-text task `<b>Hostile</b> <script>alert(1)</script> & "q" 'tick'` in title, description, result and feedback).

## Tests
- `test_console_ui.py` (+11): `_lifecycle` for all seven states (current step, done steps, `life--ended`, class coverage); `_form` button class opt-in/escaping and byte-identical default; `_delete_form` full literal output.
- `test_console_form_contract.py` (+1): `test_task_pages_render_hostile_text_inert_in_every_state`: hostile title/description/result/feedback in open, claimed, submitted (reviewer), accepted and tombstoned states: no raw `<b>`/`<script>`, escaped inside `.pi` and `<pre>`, lifecycle current step per state, group headings per state, one sheet with two matching `popovertarget` references, row link and badge on the list, exact captions ("Untrusted peer result text", "Untrusted peer review feedback", "Result text removed.", "Review feedback removed."), class coverage over every page.
- The seven original 0.4 snapshot tests pass UNCHANGED. `test_task_api.py` (62, 81, 338, 394, 509, 510), `test_isolation_matrix.py`, `test_workspace_api.py` (AST operation-name test), `test_agents.py` pass unchanged.

## Gate 4
| Check | Result |
|---|---|
| `ruff check .` / `ruff format --check .` | pass / pass (426 files) |
| mypy `src tests examples tests_collective` | 16 errors in 7 files (426 checked), identical to the 866d233 baseline; none in touched files |
| Targeted (form contract, task api, tasks, lifecycle, isolation matrix, agents, workspace api, messaging, task mcp, task grants) | 351 passed, 373 skipped (Postgres variants), 1 warning |
| C: full Collective suite + coverage gate | pass: **2246 passed, 1509 skipped, 1 warning, 18m03s; coverage 91.51%** (gate 90%). Phase 3: 2236 passed, 1508 skipped; delta +10 passed, +1 skipped |
| D: U2 boundary (full CI command incl. untracked-files check) | pass (rc 0) |
| F: browser via `ui_preview.py` | see below |

### Browser check (built-in pane, helper app, owner session)
- 375 px light: tasks list (rows with state badges, hostile title inert, "New task" form), task pages open/claimed (Claim group with Renew and Release, Other actions with Cancel task and Delete task, Submit a result form), submitted (Review this result form with select and textarea), changes requested (lifecycle shows "Changes requested" current), tombstoned (neutral captions "Result"/"Review feedback" with italic removed notices), cancelled (single dark "Cancelled" chip, no description of forms except delete), hostile task (title, description, result and feedback all literal text, h1 `textContent` is the raw string). The delete sheet opens as a bottom sheet with a styled checkbox and a red "Delete task" button plus "Keep task". Tab bar never covers content.
- 1280 px light and dark: submitted task (two-column layout, rail with Other actions and Review form), accepted task, tasks list with the New task form; 375 px dark: submitted task. All render correctly; zero console messages.
- Not screenshotted: rejected task page, 375 px dark for list/tombstoned.

## Deviations / decisions needed
- **Needs sign-off (plan vs existing test):** plan 4.3 says `peer_block("Untrusted peer result text", …, removed=…)` also in the removed-only case, which would print "Untrusted peer result text" in the caption after the text is removed. `test_task_api.py:510` (`"peer result" not in rendered` after tombstoning, a line next to the 509 assertion the plan lists as unchanged) forbids that. Today's code prints those captions only when peer text is present. I kept that behaviour: when the text is absent the caption is the neutral "Result" (and "Review feedback" for feedback). The four exact strings are all still emitted when their text is shown. If the plan owner prefers the literal 4.3 reading, test line 510 would have to change.
- The task list page shows the workspace name as `<h1>` and "Shared tasks" as an `<h2>` (the design's structure); the plan says header from the loaded workspace, so this follows it. Task-list "Your role" label is design copy (D7).
- The group order inside the rail follows today's emission order (Claim, Other actions, Submit, Review) rather than the order the plan lists the headings in; this is what keeps the 0.4 snapshots unchanged, as the plan requires.
- State badges show the raw state word (for example `changes_requested`), as the source does; a prettier label would be new copy.
- Form field hints (design) not added.

## Graph
Graph stale: `api/console_tasks.py`, `console_agents.py`, `console_workspaces.py`, `ui_preview.py`, tests. Only a graphify-runner agent should refresh `graphify-out/`.
