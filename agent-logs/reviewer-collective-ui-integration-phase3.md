# Review log: Collective UI integration, Phase 2 follow-ups, D12 helper, Phase 3 (workspaces)

- Date: 2026-11-12. Role: finished-work reviewer and verifier. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, with no sub-agents.
- Plan: rev 3, Phase 3 (3.1, 3.2) and hard rules 1-10. Implementer log: `agent-logs/implementation-collective-ui-integration-phase3.md`. D1-D12 are set to the recommended defaults (D6 sheets yes; D7 design copy, except for erasure and consent).
- gstack: I followed the `/review`, `/test-audit` and `/cso` escaping-lens workflows by hand. I did not invoke them through the Skill tool, because this is a report-only review.
- graphify: no query. All files were named in the brief.
- Nothing was edited except this log. No commit.
- Scratch work is in the session scratchpad: `…/scratchpad/p2/head` (a `git archive HEAD` extract) and `…/scratchpad/p3/p3mut.py` (a throwaway mutation plugin).
- I did not view pages in a browser myself. The implementer's screenshots cover check F at 375 and 1280 px, light and dark.

## (a) Phase 2 follow-ups S1, S3, S4: accepted
- **S1:** the sweep asserts, on every page that loads `_forms.js`, that the first `role='status'` and every `form[data-kind]` (each with a `<button`) come after `<main`. The Phase 2 `status_in_chrome` mutant that previously survived is now caught by the sweep.
- **S3:** `_assert_timeline` now compares against the literal CSP `…; style-src 'self'`.
- **S4:** the sweep now also covers `/console/privacy`, `/console/privacy/erasure` (flags on, with an interactive session) and the task history page.

## (b) `tests_collective/ui_preview.py` (D12 helper): accepted
- **Not collected by pytest.**
  - `pytest tests_collective --collect-only` does not list it.
  - Collecting the file directly gives "no tests collected".
  - It has no `test_` prefix, and the configured `testpaths` is `tests`.
  - Nothing in `.github`, `src` or `pyproject.toml` references it.
  - The coverage target is `agents_collective`, so the helper does not affect coverage.
- **Type-checked:** mypy and ruff are clean on it.
- **Loopback only:**
  - It binds a socket to `127.0.0.1` (port 0, or the `--port` given) and hands that socket to uvicorn.
  - The scratch SQLite database lives under `tempfile.mkdtemp`, and `rmtree` removes it on exit.
  - It deletes every `COLLECTIVE_*` environment variable before building settings, so it cannot pick up a real database URL.
- **No real secrets:**
  - The Fernet key is generated on each run.
  - The pepper and the suppression key are synthetic.
  - `supabase_url` is a placeholder (S2 below).
- **Sign-in route:** the extra `/__preview/signin/{who}` route is added to the helper's own app instance after `create_app`. It is not in the product router or its route inventory. It sets the seeded user's console cookie (httponly, samesite=lax) and redirects.
- **No product code changes.**

## (c) Phase 3 (`console_workspaces._list_html`, `workspace_page`)

### Escaping
- Each peer value is escaped once.
  - List rows use `row_link(href escaped with quote=True, peer_inline(name), badge(role) [+ badge("Content scan flagged","warn")])`.
  - The workspace page computes `name_html = peer_inline(name)` once and inserts it into the crumbs, the `<h1>` and the sheet's `<strong>`.
  - The brief goes through `peer_block(…)`.
  - `<title>` is a fixed string ("Workspaces").
  - Every `*_html` argument is either helper output or a literal (the N3 contract).
- The new test checks that a `<b>` name and a `<script>` brief stay inert. It asserts the exact `.pi` span, with no raw `<b>` or `<script>`.

### Delete sheet
- `sheet("del-workspace", …)` wraps the unchanged `_delete_form` output.
- The trigger and the sheet ids match, and the Keep button sits after `</form>`.
- Only the owner gets the sheet. A non-owner gets no sheet, no delete text and no `<form>`, which satisfies hard rule 5.

### Markup that must not change
- `<a href='/join'>Join a workspace</a>` is byte-identical.
- The create form's start tag and control tags are byte-identical. The only additions are `class='field'` on the two labels, `class='btn'` on the button, and a wrapper.
- `rel='next'` is still emitted only when there is a cursor (now inside `<div class='pager'>`), and the link markup is unchanged.
- The row keeps the substring `href='/console/workspaces/{id}'`.
- The removed "Your agents" link and "Back to workspaces" link are replaced by the chrome and the crumbs, which the plan allows. No test referenced them.

### Snapshot tests still match HEAD
- The 7 original 0.4 snapshot tests pass both on the current code and on the HEAD product extract (I re-copied the current test file into the extract). Their expectations are unchanged, and the workspaces forms are byte-identical.
- The 3 newer tests fail on HEAD, as they should: the sweep, the chrome test and the new Phase 3 test.

### No new fetches or behaviour changes
- There are no new `run_console_operation`, `_run` or `_mutate` calls, and the literal names are unchanged.
- No behaviour changed, and services are untouched.

### Classes and copy
- Every emitted class exists in `console.css`; the sweep's class-coverage check passes. That covers `split`, `col`, `rail`, `section`, `form--well`, `field`, `btn`, `rows`, `row`, `main`, `end`, `badge`, `badge--warn`, `pi`, `vh`, `legend`, `empty`, `pager`, `title`, `meta`, `crumbs`, `wsnav`, `peer`, `sheet`, `btn--danger-outline`, `btn--secondary` and `note`.
- **D7 copy:** every new sentence appears verbatim in the design screens:
  - the empty state;
  - "Only the owner can delete…";
  - "Everyone loses access to…";
  - "…read-only deleted history" (accurate: `audit_history_service.py:79-83` lets the owner read the retired workspace's deleted view);
  - "Untrusted peer text · workspace brief".
- The source wording "Content scan flagged" stays, with `role='status'`.

### Accessibility
- Heading order: h1, then h2 sections, then the sheet's h2 (`aria-labelledby`).
- The crumbs are a `nav` with `aria-current`; the workspace sections nav is labelled.
- Inputs keep their wrapping labels. The `<header class='title'>` inside `main` is not a banner landmark.

### Mutation experiment
I ran each mutant against `test_console_form_contract`, `test_workspace_api` and `test_isolation_matrix` (baseline: 262 passed).

| Mutant | Caught by |
|---|---|
| name not escaped (`peer_inline` returns raw text) | the Phase 3 test and 2 `test_workspace_api` tests |
| brief not escaped | the Phase 3 test |
| `role='status'` in the chrome | the sweep (S1) |
| Keep button moved inside the form | the 0.4 `test_workspace_pages` |
| `rel='next'` always emitted | the Phase 3 test and `test_workspace_api` pagination |
| class added to the Join link | the Phase 3 test |

No mutant survived.
- Minor: `page.count(pi) >= 3` could be `== 3`. The index check proves the form comes before Keep, but not that the form is inside the sheet. See S1.

## Gates (re-run)
- ruff check, ruff format --check and mypy on the 4 touched files: clean.
- `test_console_form_contract`, `test_console_ui`, `test_workspace_api`, `test_audit_history`, `test_login`, `test_join_pages` and `test_isolation_matrix`: **397 passed, 337 skipped**, with no warnings in this run.
- I did not re-run the full suite. I accept the implementer's figures: 2236 passed, 1508 skipped, 91.52% coverage.
- **The 3-vs-1 warnings:**
  - The two extra warnings did not reproduce, either in the implementer's re-run or in my targeted run.
  - No touched file emits warnings, and the only new module (`ui_preview`) is never imported by tests.
  - The likely cause is nondeterministic resource or deprecation warnings from aiosqlite/asyncio teardown under coverage timing.
  - It does not matter for the gate, since pytest is not run with `-W error`. Keep an eye on it: if it recurs, capture the warnings summary (`-rw`).

## Decisions
**(1) `class='btn btn--danger'` on the `_delete_form` button: yes, allow it.**
- Checks against source and tests:
  - No test outside `test_console_form_contract.py` references "Delete workspace/task/agent" or the delete button markup. I grepped all of `tests_collective`.
  - The 0.4 snapshots record button text and `disabled` only, not classes.
  - The delete forms have no `data-kind`, so `_forms.js` never touches them; the `data-confirm` contract does not apply.
  - The button has no name and is not a submitted field, so the strict parsers are unaffected.
  - Hard rule 1 already permits classes on buttons and labels.
- Required plan wording (amend 3.2's owner-delete bullet, and reference it from 4.4 and 6.1):
  > "`_delete_form` output is unchanged except for presentation classes: its `<button>` carries `class='btn btn--danger'` and its `<label>` may carry `class='check check--danger'`. The form start tag, both hidden inputs, the checkbox `<input type='checkbox' name='confirmed' value='true' required>`, the label text 'Confirm {resource} deletion' and the button text 'Delete {resource}' stay byte-identical. The change applies to all three callers (workspace, task, agent) at once, and the 0.4 snapshot tests must pass unchanged."

  This briefly styles the inline delete forms on the agents and task pages before Phases 4 and 6, which is harmless.

**(2) The create form styled with `label.field` and a wrapper `div.form--well`: acceptable.** The design's `form form--well` on `<form>` and its input classes are forbidden by hard rule 1 (no new attributes on form or control tags). `.form--well` is a standalone rule, and `.field` styles its descendant inputs and textareas, so the result is close to the design. Optional polish: wrap the label text in `<span class='label'>` to get the bold `.field > .label` caption. Label inner structure may change, and no test asserts that structure.

**(3) Field hints and the "Your agents here" rail left out: acceptable under D7.**
- The hints are optional design copy; D7 approves new copy but does not require it.
- The "Your agents here" rail would need agents data on the workspaces pages. That would be a new data fetch, forbidden by hard rule 2 (the G3/G4 omissions). It must stay out.

## Verdict: APPROVE

## Suggestions (optional)
- S1: In the Phase 3 test, use `page.count(pi) == 3`, and assert that the delete `<form` index falls between `id='del-workspace'` and the Keep button.
- S2: `ui_preview` uses a real-looking `*.supabase.co` placeholder host. If the settings validator allows it, use a reserved name (`*.invalid`). Otherwise, document that the Google button on `/login` must not be used in preview.
- S3: Apply decision (1) through the plan amendment above, before Phase 4.

## Phase 4 readiness
Phase 4 (tasks) may start. Record decision (1) in the plan first, so that 4.4 can style the task delete button the same way.

## Graph
Graph stale, per the implementer log. Only a graphify-runner refreshes it.
