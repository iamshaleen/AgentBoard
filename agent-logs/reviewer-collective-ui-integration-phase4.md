# Review log: Collective UI integration, Phase 4 (tasks pages) and the rev 4 `_delete_form` classes

- Date: 2026-11-12. Role: finished-work reviewer and verifier. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, no sub-agents.
- Plan: rev 4. I re-checked the sha256 `a7b4adc8…fcf57`. Scope is Phase 4, the 3.2 delete-form rule and hard rules 1-10.
- Implementer log: `agent-logs/implementation-collective-ui-integration-phase4.md`.
- gstack: I followed the `/review`, `/test-audit` and `/cso` (escaping) workflows by hand. I did not invoke them through the Skill tool, because this is a report-only review.
- graphify: no query; the brief named every file.
- I edited nothing except this log, and made no commit.
- Scratch work: `…/scratchpad/p2/head` (a `git archive HEAD` extract, refreshed for this phase) and `…/scratchpad/p4/p4mut.py` (a throwaway mutation plugin).
- I did not check the pages in a browser myself. The implementer's check F covers open, claimed, submitted, changes-requested, tombstoned, cancelled and hostile-text pages at 375 px and 1280 px, in light and dark.

## (1) Code review

### Escaping
Every value is escaped exactly once in `console_tasks.py`.
- **Tasks list:**
  - Row hrefs go through `row_link`, which escapes with `quote=True`.
  - Titles go through `peer_inline`.
  - State words go through `badge`; the tone comes from a literal map.
  - The workspace name goes through `peer_inline`, in both the crumb and the `<h1>`.
  - The role goes through `badge`.
- **Task page:**
  - The title goes through `peer_inline`, in the `<h1>` and in the sheet text.
  - The description, result and feedback go through `peer_block`.
  - `claimant_member_id` goes through `mono`. `expires_at` goes through `html.escape`.
  - The result and review meta values (author member id, created_at, reviewer member id) go through `peer_block`'s meta escaping.
  - The review decision goes through `badge`.
  - Lifecycle labels are literals, or `state.capitalize()` of a literal `accepted`/`rejected` that has already been checked.
  - Section headings and sheet copy are literals.
  - `_form`'s `button_class` goes through `html.escape`, which defaults to `quote=True`.
- **Identities:** only IDs are rendered for claimant, author and reviewer. No names are shown and nothing new is fetched.
- **Unchanged links:** the "Task history" href is still built from server ids without escaping, exactly as before Phase 4.
- **Page titles:** `<title>` is the literal "Tasks" or "Task".

### Gates, calls and markup
- **Viewer gate:** the "New task" heading, its section and the `Create task` form all sit inside the unchanged `state == "active" and role != "viewer"` gate.
- **Data fetches:** no new `run_console_operation`, `_run` or `_mutate` call. The operation names are still `task_list`, `workspace_get` and `task_get`. The tasks-list header uses the `workspace_get` payload, which was already loaded. The task page crumbs use generic labels built from ids (G3).
- **Form equality:** I copied the current `test_console_form_contract.py` into the HEAD extract.
  - The **7 original 0.4 snapshot tests pass on HEAD and on the current code.**
  - The 4 newer tests fail on HEAD, as they should: the sweep, the chrome test and both the Phase 3 and Phase 4 tests.
  - So for every snapshotted state, the conditions, fields and order of `_task_forms` are unchanged. The order is claim, renew, release, cancel, delete (inside the sheet), submit, redact, review.
- **`_delete_form`:** only `class='check check--danger'` on the label and `class='btn btn--danger'` on the button changed. All other bytes match the rev 4 wording, and it is unit-tested against a full literal string.
- **`console_agents._form`:** with `button_class=None` it produces the old `<button>` byte for byte, and no other caller changed.
- **CSS coverage:** every emitted class exists in `console.css`. This includes `life`, `life--ended`, `done`, `dl`, `btnrow`, `check`, `check--danger`, `btn--danger`, `btn--small`, `btn--danger-outline`, `form--well`, `field`, `pager`, `rows` and the `badge--*` tones. Class coverage is checked by the sweep and by the Phase 4 test.
- **Sheet:** there is one `del-task` sheet per page, and its trigger matches.
- **`_forms.js` DOM contract:** tasks pages do not load `_forms.js`. They still have one `<main>`, and the sweep's S1 check passes.
- **Accessibility:**
  - Heading order is h1 (title), then h2 Description and Result version, then the rail's h2 groups, then the sheet's h2.
  - The lifecycle strip is `<ol class='life' aria-label='Task lifecycle'>`, with `aria-current='step'` and a visually hidden "Current step:" prefix. This matches `screens/task.html` exactly.
  - It is the only `<ol>` on the page (hard rule 9).

## (2) Tests

### Must-keep assertions
These all pass unchanged; `git diff` shows no edits to `test_task_api.py` or `test_lifecycle.py`:
- `test_task_api.py:62` (no `<script>`, no `<img src=x>`)
- `test_task_api.py:81` ("Create task" absent for viewers)
- `test_task_api.py:338` ("Untrusted peer result text", escaped)
- `test_task_api.py:394` ("Untrusted peer review feedback")
- `test_task_api.py:509-510` (removed notices; "peer result" absent once removed)
- `test_lifecycle.py:46`, `:47` and `:141`

### Re-runs
- `ruff check`, `ruff format --check` and `mypy` on the 6 touched files: clean.
- I ran `test_task_api`, `test_lifecycle`, `test_console_ui`, `test_console_form_contract`, `test_audit_history`, `test_workspace_api`, `test_join_pages`, `test_login`, `test_isolation_matrix` and `test_agents`: **465 passed, 420 skipped.**
- I did not re-run the full suite. I accept the implementer's figures: 2246 passed, 1509 skipped, 91.51% coverage.

### Mutation experiment
I ran each mutant against `test_console_form_contract`, `test_console_ui`, `test_task_api` and `test_lifecycle`. The baseline was 75 passed. Every mutant was caught:

| Mutant | Caught by |
|---|---|
| title not escaped | Phase 4 hostile test, `test_task_api::test_forms_escaping_viewer_and_csrf` |
| description not escaped | the same 2 tests |
| result not escaped | Phase 4 test, `test_native_submit_review_forms_and_tombstones` ×2 |
| feedback not escaped | the same 3 tests |
| "Untrusted peer result text" caption on a removed result | 3 failures: the Phase 4 test plus the `test_task_api` tombstone assertions (the output line was truncated, so the third name is not shown) |
| "Create task" text shown to viewers | 0.4 `test_tasks_pages_and_every_task_state`, `test_task_api:81` |
| `class` added to `<textarea name='result'>` | 0.4 task-state snapshot |
| class missing from the CSS (`life-x`) | sweep, Phase 4 test, 6 `_lifecycle` unit cases |
| lifecycle strip shows the wrong state (claimed → Open) | Phase 4 test, `_lifecycle` unit case |
| attribute added to the delete checkbox | 0.4 snapshot, sweep, Phase 4 test |

The status-element misplacement mutant was already covered in Phase 3 by the sweep's S1 check, and these pages do not load `_forms.js`.

I found no always-true assertions. The Phase 4 test asserts 200 and HTML through `_html`, checks exact markup per state, and runs class coverage over every page it fetches.

## Rulings

### (1) Result and feedback captions when the text is removed
The implementer's resolution is correct and should become the plan text.
- **Security:** "Untrusted peer result text" labels the peer text being shown. Printing it when no peer text is shown would claim content that isn't there. A neutral caption plus the existing removal notice is accurate.
- **Test integrity:** `test_task_api.py:510` is an existing negative assertion. Section 4 says negative assertions must not become vacuous, and today's source prints the caption only when `result is not None`. The four exact strings are still emitted whenever their text is shown.
- **Replacement wording for 4.3, result and review bullets:**
  > "the result section: `<h2>Result version {n}</h2>` plus `peer_block(label, artifact.result, meta=(author_member_id, "via agent" if author_agent_id else skipped, created_at), removed="Result text removed." if artifact.tombstoned else None)`, where `label` is "Untrusted peer result text" when `artifact.result is not None` and "Result" otherwise;
  > the review decision badge plus `peer_block(label, review.feedback, meta=(reviewer_member_id, created_at), removed="Review feedback removed." if review.tombstoned else None)`, where `label` is "Untrusted peer review feedback" when `review.feedback is not None` and "Review feedback" otherwise. The 'Untrusted peer …' captions appear only while peer text is shown, as in the source. `test_task_api.py:510` (`"peer result" not in` the page once the text is removed) stays unchanged."

  Also add `test_task_api.py:510` to the section 4 must-keep list, and change "Other tests" in 4.4 to read `:62,81,338,394,509,510`.

### (2) Rail group order follows today's emission order
Acceptable, and it is in fact required. The 0.4 snapshots compare forms in document order, and 4.4 itself demands "the same order of evaluation". Amend the 4.4 headings bullet to:
> "The headings, in emission order, are 'Claim' (claim, renew, release), 'Other actions' (cancel, delete sheet), 'Submit a result' and 'Review this result' (redact, review)."

### (3) State badges show raw state words (e.g. `changes_requested`)
Acceptable. The source already prints the raw state word, so this is not new copy. The lifecycle strip already shows "Changes requested" for readability. A label map (a literal dict of state to label, under D7) can come later. If it does, first grep the tests for state words asserted on pages.

### (4) Field hints omitted
Acceptable. D7 approves the design's copy but does not require every optional hint.

## Verdict: APPROVE

## Suggestions (optional)
- S1: Update the plan text for 4.3 and 4.4 with the wording in rulings (1) and (2), before Phase 5 starts.
- S2: The tombstoned case shows a neutral `<figure class='peer'>` frame. It may be worth a design glance to confirm the hatched frame reads correctly when it holds only a removal notice.

## Phase 5 readiness
Phase 5 (members and invites) may start once the rulings (1) and (2) wording is in the plan.

## Graph
Graph stale, per the implementer log. Only a graphify-runner refreshes it.
