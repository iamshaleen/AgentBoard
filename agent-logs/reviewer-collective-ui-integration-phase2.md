# Review log: Collective UI integration, Phase 2 (shared shell, CSP, chrome)

- Date: 2026-11-12. Role: finished-work reviewer and verifier. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, no sub-agents.
- Plan: rev 3 (sha256 `4881b0a3…7f941`). Implementer log: `agent-logs/implementation-collective-ui-integration-phase2.md`. Decisions D1-D12 are the recommended defaults.
- gstack: `/review` (diff against plan 2.1-2.9 and hard rules 1-10), a `/cso`-style lens on CSP and escaping, and `/test-audit` (mutation and vacuity checks). I ran these as a workflow by hand; I did not invoke them through the Skill tool, because this is a report-only review.
- graphify: no query. Every file was named in the brief.
- Nothing edited except this log. Scratch work is in the session scratchpad under `…/scratchpad/p2/`: a `git archive HEAD` extract and the throwaway plugin `mut/p2mut.py`. No commit.

## Change set
- `src/`, edited:
  - `api/console_agents.py`, `console_erasure.py`, `console_keys.py`, `console_members.py`, `console_privacy.py`, `console_tasks.py`, `console_workspaces.py`;
  - `api/join.py`, `auth/login.py`, `app.py`;
  - `services/audit_service.py` (the Phase 1 line only).
- `src/`, new: `api/console_ui.py`, `console_static/`.
- Not touched: services (apart from that line), models, migrations, consent (2.8).
- Tests:
  - `test_login.py` and `test_audit_history.py`, edited;
  - `test_app_edge.py` and `test_join_pages.py` (earlier phases);
  - `test_console_ui.py` and `test_console_form_contract.py` (untracked).
- The Phase 1 CSS fixes are present: `:where(.page) form + form` and the `:where(.nav-item, .row-item, .audit-timeline)` alias.

## 1. Security
- **Escaping happens once at each site.**
  - Changed call sites pass only literal titles and `privacy_href(settings)`, which returns `/console/privacy`, `/console/privacy/erasure` or None. Page bodies are unchanged. The `_history_page` title is a literal ("Audit history" or "Deleted history").
  - `document()` escapes `title` and script srcs. `_chrome` labels are literals and its hrefs go through `escape(quote=True)`.
  - `peer_inline`, `peer_block`, `mono` and `badge` (tone included) escape. `crumbs` escapes its hrefs and inserts `label_html` untouched. `ws_nav` escapes the id with `quote=True`. `sheet` and `sheet_trigger` escape `sheet_id`, `label` and `keep_label`.
  - `login.py` still escapes `label` and `csrf`.
  - No raw f-string injection found. The N3 contract is stated in the module docstring, and no page uses `crumbs`, `sheet` or `row_*` yet.
- **No inline styles or scripts.** The `<style>`, `_HISTORY_STYLE` and its hash are gone. There is no `style=` anywhere, and scripts are only `<script src defer>`. The restore tag is byte-identical; `test_workspace_api` passes.
- **CSP:**
  - `with_styles` appends `; style-src 'self'` and raises if a style-src is already present.
  - `default-src 'none'` is kept everywhere.
  - Login CSP is exactly `default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; style-src 'self'`.
  - In the middleware, both override branches (`/join*`, the invites API, `/console/workspaces/*/invites`) apply `with_styles` only when the response content-type is `text/html`.
  - So `/join/_forms.js`, JSON responses and the 303 redirect (no content-type) keep today's policy. Route-level and middleware strings agree.
- **Headers:** `Cache-Control`, `Referrer-Policy` and the other headers are unchanged. Header dicts are spread, and only CSP is replaced.
- **No new data fetches.** The diff adds no `run_console_operation`, `_run`, `_mutate` or `_history_page` call, and the literal operation names are unchanged. The AST discovery test in `test_workspace_api` passes. `privacy_href` reads settings only.
- **404 and JSON error paths** are unchanged.

## 2. Navigation and chrome
- `privacy_links` matches `privacy_service.require_enabled` and `erasure_service.require_enabled` exactly (flag AND `env == "dev"`). The helper is named `privacy_href` rather than the plan's `_privacy_href` because other modules import it; this is a justified deviation. All named callers pass it: `_html_list`, `workspace_page`, `_history_page` (both branches), `tasks_page`, `task_page`, `agents_page`, `privacy_page`, `confirm_erasure`, members/invites, `keys_page`, and the form branch of `create_key`.
- When the flags are off there is no Privacy entry. There is no sign-out, account label, `<input>`, `<option>` or `<ol>` in the chrome.
- The chrome matches `screens/workspaces.html`, minus `.acct` (D5).
- The skip link, `has-tabbar` only when there is a nav, `page--narrow`, and `aria-current` on both bars are all present.
- **`_forms.js` contract:** one `<main>`; the chrome has no `[role=status]` and no buttons; join has no chrome. The restore script still hides `main`.
- **Tab bar placement:** it is emitted before `<main>` (the plan's order), while the design puts it after `</main>`. It is `position: fixed`, and `body.has-tabbar` pads the bottom, so there is no visual difference. On phones, though, focus and reading order reach the four tab links before the content; the skip link mitigates this. See suggestion S2.

## 3. Hard rules
- **Forms are byte-identical.** `git archive HEAD` gave me the untouched product code. Against it, I ran the current `test_console_form_contract.py` (plus the Phase 1 `console_ui.py` and CSS, which only add the stylesheet route):
  - **all 7 original snapshot tests pass on HEAD**, and they also pass on Phase 2;
  - the 2 new tests (sweep, chrome) fail on HEAD, as they should.

  This proves every snapshotted form is identical before and after Phase 2. The file is untracked, so git cannot diff it, but the run above is stronger evidence. The masks were tightened to `[^']+` and the `_html` helper was added, which are the Phase 0 follow-ups.
- **Removed `history` parameter:** no caller remains (`grep "history="` finds none). The old `<main class='audit-history'>` wrapper is gone with it.
- **Hard rule 9:** no `<ol>` in the chrome, no action codes, `rel='next'` unaffected. "Create task" and `<script>` absence still pass.

## 4. Test quality: mutation experiment
I used a throwaway pytest plugin that patches module globals, then ran `test_console_ui`, `test_console_form_contract`, `test_login`, `test_audit_history`, `test_join_pages` and `test_workspace_api`.

| Mutant | Caught by |
|---|---|
| none | 167 passed |
| `with_styles` drops `style-src` | sweep, `test_login` ×2, `test_audit_history` ×2 |
| `style-src 'self' 'unsafe-inline'` | the same 5 |
| unknown class `bogus-x` on `<main>` | sweep (class coverage) |
| `console_ui.escape` disabled (title, peer helpers, crumbs, ws_nav, sheet) | 5 `test_console_ui` unit tests |
| workspace page stops escaping the peer name and brief | 2 `test_workspace_api` tests (existing coverage) |
| chrome added to `/join` | sweep |
| a second `<main>` | sweep |
| `privacy_links` ignores `env` | 3 parametrised `privacy_links` cases |
| **`<p role='status'>` in the chrome** | **survives: nothing pins hard rule 8's "first `[role=status]`" on members and invites** |

Notes:
- **Class coverage** uses `\.token(?![\w-])`, so `.page` cannot match `.page--narrow`.
- **Sweep** asserts 200 and text/html, so the empty-page vacuity problem from Phase 0 does not apply here.
- **`test_audit_history`** compares against the imported `with_styles(...)`. That is semi-circular: it would not catch a change made inside `with_styles` itself. The literal check in `test_login` and the sweep do catch such a change.
- **No always-true assertions found.**

## 5. Gates
I re-ran:
- `ruff check` and `ruff format --check` on the 15 touched files: pass.
- mypy on the same 15 files: no issues.
- `test_console_ui`, `test_console_form_contract`, `test_login`, `test_audit_history`, `test_join_pages`, `test_app_edge`: 179 passed, 88 skipped.
- `test_workspace_api`, `test_task_api`, `test_console_keys`, `test_audit_registry`, `test_privacy_exports`, `test_erasure_acceptance`: 99 passed, 54 skipped.

I did not re-run the full suite. The implementer reports 2235 passed, 1507 skipped and 91.52% coverage.

## Against the plan's Phase 2 list
- 2.1-2.9 are implemented as specified. There is no `.grab` handle (S5, no `motion.js`). The S8 row helpers are present and unit-tested but not yet used by any page.
- Gate 2's manual check F was done only for `/login` and `/join`. The stylesheet loading there also proves the asset route under CSP.
- Signed-in pages, and the tab bar at 375 px, have not been checked in a browser. That needs the D12 preview helper (`tests_collective/ui_preview.py`). D12 is approved but the helper is not built yet.

## Verdict: APPROVE

## Suggestions (optional; S1 recommended before Phase 5)
- S1: Add one assertion to the sweep for the pages that load `_forms.js` (members, invites, join): the first `role='status'` and the first `<button` inside each `form[data-kind]` both come after `<main`. This pins hard rule 8 against chrome changes; the `status_in_chrome` mutant currently survives. The plan's test 5.3 covers this later.
- S2: Emit the tab bar after `</main>`, before the scripts, to match the design and phone reading order. Do this only with a plan amendment, since the plan specifies the order.
- S3: In `test_audit_history._assert_timeline`, compare the CSP against a literal string instead of `with_styles(...)`.
- S4: Extend the sweep to `/console/privacy`, `/console/privacy/erasure` and the task history page, with flags on.
- S5: Build the D12 helper as the next task, run sequentially before Phase 3. Then check F can cover signed-in pages and the 375 px tab bar from Phase 3 on.

## Phase 3 readiness
Phase 3 may start. I recommend building the D12 visual-QA helper first, so each page phase gets a browser check.

## Graph
No code changed by this reviewer. Per the implementer log, the graph is stale for the Phase 2 files. Only a graphify-runner refreshes it.
